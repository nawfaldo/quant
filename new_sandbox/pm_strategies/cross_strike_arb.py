"""Event-Level Cross-Strike Arbitrage & Multi-Bucket Overround (`scope="event"`).

Handles two prediction-market event structures automatically:
  1. Monotonic threshold ladders (`greater` / `greater_or_equal` strikes K1 < K2,
     e.g. `KXINX`, `KXNASDAQ100`, `KXBTCD`): if P(X > K2) trades above P(X > K1)
     by >= `min_edge_cents`, buys YES on K1 and NO on K2.
  2. Mutually exclusive bucket events (e.g. daily weather temperature buckets):
     when `sum(YES mids) >= 1.0 + min_overround`, buys NO on the most overpriced
     tight-spread buckets (excluding ultra-cheap/99c books).
"""
from __future__ import annotations

import numpy as np

from new_sandbox.pm_data import Event
from new_sandbox.pm_engine import PMFamily, PMSignal


def generate(event: Event, params: dict) -> list[PMSignal]:
    if len(event.markets) < 3:
        return []
    min_overround = float(params["min_overround"])
    min_edge = float(params["min_edge_cents"]) / 100.0
    max_spread = float(params["max_spread_cents"]) / 100.0
    max_tte = float(params["max_tte_sec"])
    min_tte = float(params["min_tte_sec"])

    # Check if this event is a monotonic threshold ladder
    thresh_mkts = [
        (idx, float(m.meta["floor_strike"]), m)
        for idx, m in enumerate(event.markets)
        if m.meta.get("strike_type") in ("greater", "greater_or_equal")
        and m.meta.get("floor_strike") is not None
    ]
    if len(thresh_mkts) >= 3:
        thresh_mkts.sort(key=lambda x: x[1])
        ref = thresh_mkts[0][2]
        in_win = (ref.tte <= max_tte) & (ref.tte >= min_tte)
        for i in np.flatnonzero(in_win):
            t = int(ref.ts[i])
            snap = []
            for mi, k_val, m in thresh_mkts:
                j = int(np.searchsorted(m.ts, t, side="right")) - 1
                if j < 0 or (t - int(m.ts[j])) > 180:
                    continue
                if (m.ask[j] - m.bid[j]) > max_spread:
                    continue
                snap.append((mi, k_val, j, float(m.bid[j]), float(m.ask[j])))
            # Adjacent strike monotonicity check: K1 < K2 should have P(K1) >= P(K2)
            for a, b in zip(snap, snap[1:]):
                mi1, _k1, j1, _b1, a1 = a
                mi2, _k2, j2, b2, _a2 = b
                if b2 - a1 >= min_edge and a1 <= 0.94 and b2 >= 0.06:
                    return [
                        PMSignal(bar=j1, side=1, market_idx=mi1, tag="mono_yes"),
                        PMSignal(bar=j2, side=-1, market_idx=mi2, tag="mono_no"),
                    ]
        return []

    # Mutually exclusive bucket event (e.g. weather temperature brackets)
    ref = event.markets[0]
    in_win = (ref.tte <= max_tte) & (ref.tte >= min_tte)
    for i in np.flatnonzero(in_win):
        t = int(ref.ts[i])
        mids = []
        bars = []
        valid_idxs = []
        for mi, m in enumerate(event.markets):
            j = int(np.searchsorted(m.ts, t, side="right")) - 1
            if j < 0 or (t - int(m.ts[j])) > 600:
                continue
            mids.append(float(m.mid[j]))
            bars.append((mi, j, float(m.mid[j]), float(m.ask[j] - m.bid[j])))
            valid_idxs.append(mi)
        if len(valid_idxs) < 3:
            continue
        if sum(mids) >= 1.0 + min_overround:
            sigs = []
            for mi, bj, p, sp in bars:
                if 0.15 <= p <= 0.75 and sp <= max_spread:
                    sigs.append(PMSignal(bar=bj, side=-1, market_idx=mi, tag="bucket_no"))
            if sigs:
                return sigs
    return []


FAMILY = PMFamily(
    name="cross_strike_arb",
    group="structural",
    scope="event",
    generate=generate,
    defaults={
        "min_overround": 0.08,
        "min_edge_cents": 4,
        "max_spread_cents": 5,
        "max_tte_sec": 14400.0,
        "min_tte_sec": 300.0,
    },
    grid={
        "min_overround": (0.06, 0.10),
        "min_edge_cents": (3, 5),
    },
    description="Event-level strike monotonicity arb (indices) & multi-bucket overround fade (weather)",
)
