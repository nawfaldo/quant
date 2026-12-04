"""Event-Level Normalized Probability-Sum Arbitrage (`scope="event"`).

For mutually exclusive multi-bucket events (daily weather temperature brackets):
  1. Operates strictly in the pre-peak window (`tte >= min_tte_hr * 3600`) so we
     never sell NO after the daily high temperature is already known.
  2. At each active timestamp where >= 4 buckets have recent quotes, computes
     total implied probability `S = sum(mids)` and normalized fair probability
     `p_fair_k = mid_k / S`.
  3. Buys NO (`side=-1`) ONLY on liquid, tight-spread buckets where
     `bid_k - p_fair_k >= min_edge_cents`, emitting `p_fair_k` for Kelly/Brier.
"""
from __future__ import annotations

import numpy as np

from new_sandbox.pm_data import Event
from new_sandbox.pm_engine import PMFamily, PMSignal


def generate(event: Event, params: dict) -> list[PMSignal]:
    if len(event.markets) < 4:
        return []
    min_edge = float(params["min_edge_cents"]) / 100.0
    min_sum = 1.0 + float(params["min_overround"])
    max_spread = float(params["max_spread_cents"]) / 100.0
    min_vol = float(params["min_bar_vol"])
    min_tte = float(params["min_tte_hr"]) * 3600.0
    max_tte = float(params["max_tte_hr"]) * 3600.0

    # Collect a coarse evaluation timeline (every 15 min) from all markets in the event
    all_ts = np.unique(np.concatenate([m.ts for m in event.markets]))
    if not len(all_ts):
        return []
    eval_ts = all_ts[::max(1, len(all_ts) // 60)]

    for t_raw in eval_ts:
        t = int(t_raw)
        tte = event.close_ts - t
        if tte < min_tte or tte > max_tte:
            continue

        snap = []
        total_p = 0.0
        for mi, m in enumerate(event.markets):
            j = int(np.searchsorted(m.ts, t, side="right")) - 1
            if j < 0 or j >= len(m.ts) - 1 or (t - int(m.ts[j])) > 1800:
                continue
            p = float(m.mid[j])
            total_p += p
            snap.append((mi, j, p, float(m.bid[j]), float(m.ask[j] - m.bid[j]), m))

        if len(snap) < 4 or total_p < min_sum:
            continue

        sigs = []
        for mi, bj, p, bid, sp, m in snap:
            if sp > max_spread:
                continue
            if not np.all(np.isnan(m.volume)):
                if not np.isfinite(m.volume[bj]) or m.volume[bj] < min_vol:
                    continue
            p_fair = p / total_p
            if (bid - p_fair) >= min_edge and 0.15 <= bid <= 0.80:
                sigs.append(PMSignal(bar=bj, side=-1, p_fair=p_fair, market_idx=mi, tag="norm_no"))
        if sigs:
            return sigs
    return []


FAMILY = PMFamily(
    name="event_norm_arb",
    group="structural",
    scope="event",
    generate=generate,
    defaults={
        "min_overround": 0.05,
        "min_edge_cents": 3,
        "max_spread_cents": 4,
        "min_bar_vol": 15.0,
        "min_tte_hr": 6.0,
        "max_tte_hr": 36.0,
    },
    grid={
        "min_overround": (0.04, 0.08),
        "min_edge_cents": (2, 4),
    },
    description="Pre-peak normalized sum-of-probabilities NO-arb on multi-bucket weather events",
)
