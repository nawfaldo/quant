"""Crypto upside-lottery NO (Kalshi KXBTCD / KXETHD daily strike ladders, scope="event").

Behavioural edge: hours before the daily close, retail overpays for out-of-the-
money "BTC/ETH above K" YES tickets (6-30c). The mirror trade (buying 70-95c YES
favourites) has no edge, so the bias is an upside-lottery premium, not plain FLB.

Per event (one ladder = one settlement time) the strategy scans the ladder,
causally, inside `[min_tte_hr, max_tte_hr]` before close and picks ONE strike:
the highest-priced "greater" strike whose YES mid is inside `[yes_lo, yes_hi]`
with a tight quoted spread. It buys NO on that strike and holds to settlement.
One leg per event keeps sibling strikes (which lose together on a rally) from
stacking into one large correlated loss. The order is re-signalled on the
following bars while the strike still qualifies, so a zero-volume fill bar does
not drop the trade. `min_tte_hr` 1.5 leaves out the 1-hour ladders (they open
1h before close), so in practice it trades the daily 5pm ladder.

Run as a resting maker order (Kalshi charges no maker fee on these series) with
fixed-fraction risk (max loss per trade = 2% of equity):
    py -m new_sandbox.pm_engine simplesplit --venue kalshi --series KXBTCD \
        --strategy upside_lottery_no --execution maker --sizing risk_frac --risk 0.02

Simple split 2025-09-01 (IS 2024-03..2025-08, OOS 2025-09..2026-09), $100:
  KXBTCD maker  OOS n=244 +35.1%  dd_mtm 6.1%  pf 2.10  t_cl 4.50  (+19.7% at +3c cost)
  KXETHD maker  OOS n=163 +12.0%  dd_mtm 5.1%  pf 1.38  t_cl 1.24  (+2.3% at +3c cost)
  BTC+ETH       OOS n=407 +53.6%  dd_mtm 8.5%  pf 1.76  t_cl 3.62  (risk 0.01: +23.1%, dd 3.9%)
  taker (same signal) is ~break-even OOS (+1.8% / +2.9%): the edge needs the maker fill.

v2 (`upside_lottery_no_v2`, --risk 0.01, picked on IS Sharpe before its OOS run):
  KXBTCD maker  OOS n=543 +31.4%  dd_mtm 4.3%  pf 1.95  t_cl 4.24  (+15.2% at +3c cost)
  KXETHD maker  OOS n=364 +11.1%  dd_mtm 5.1%  pf 1.29  t_cl 1.49  (+0.2% at +3c cost)
  BTC+ETH       OOS n=907 +41.9%  dd_mtm 7.6%  pf 1.58  t_cl 3.54  sharpe 3.52 (v1: 3.41)
  v2 = 2.2x the trades, lower drawdown, same Sharpe; lower return per trade than v1.
Maker-fill caveat: only fills on bars with real volume count (engine require_volume);
without that guard, zero-volume bars with stale prices create fake maker fills.
"""
from __future__ import annotations

import numpy as np

from new_sandbox.pm_data import Event
from new_sandbox.pm_engine import PMFamily, PMSignal


def generate(event: Event, params: dict) -> list[PMSignal]:
    lo = float(params["yes_lo"])
    hi = float(params["yes_hi"])
    max_sp = float(params["max_spread_cents"]) / 100.0
    t_min = float(params["min_tte_hr"]) * 3600.0
    t_max = float(params["max_tte_hr"]) * 3600.0
    retries = int(params["retry_bars"])

    ladder = [
        (mi, m) for mi, m in enumerate(event.markets)
        if m.meta.get("strike_type") in ("greater", "greater_or_equal") and len(m.ts) > 2
    ]
    if len(ladder) < 3:
        return []

    grid = np.unique(np.concatenate([m.ts for _, m in ladder]))
    grid = grid[(event.close_ts - grid <= t_max) & (event.close_ts - grid >= t_min)]

    def ok(m, j):
        p = float(m.mid[j])
        return (lo <= p <= hi and np.isfinite(m.bid[j]) and np.isfinite(m.ask[j])
                and (m.ask[j] - m.bid[j]) <= max_sp)

    for t in grid:
        t = int(t)
        best = None
        for mi, m in ladder:
            j = int(np.searchsorted(m.ts, t, side="right")) - 1
            if j < 0 or j >= len(m.ts) - 1 or t - int(m.ts[j]) > 120:
                continue
            if ok(m, j) and (best is None or m.mid[j] > best[2]):
                best = (mi, j, float(m.mid[j]))
        if best is None:
            continue
        mi, j, _ = best
        m = event.markets[mi]
        sigs = []
        for k in range(j, min(len(m.ts) - 1, j + retries)):
            if m.close_ts - int(m.ts[k]) < t_min:
                break
            if ok(m, k):
                sigs.append(PMSignal(bar=k, side=-1, market_idx=mi, tag="upside_lottery_no"))
        return sigs
    return []


FAMILY = PMFamily(
    name="upside_lottery_no",
    group="behavioral",
    scope="event",
    venues=("kalshi",),
    generate=generate,
    defaults={
        "yes_lo": 0.06,
        "yes_hi": 0.30,
        "max_spread_cents": 5,
        "min_tte_hr": 1.5,
        "max_tte_hr": 6.0,
        "retry_bars": 30,
    },
    grid={
        "yes_hi": (0.20, 0.30),
        "max_tte_hr": (4.0, 6.0),
    },
    description="Buy NO on one OTM 'above K' crypto strike (YES 6-30c) 1.5-6h before the daily close",
)


def generate_v2(event: Event, params: dict) -> list[PMSignal]:
    """v2: same edge, more fills. Maker fills on these strikes are rare (~5% of
    3-bar quotes), so instead of quoting one strike for 30 bars, keep quoting
    the whole `[min_tte_hr, max_tte_hr]` window, on up to `max_legs` strikes
    (the highest-priced qualifying ones, fixed once chosen). Run with half the
    per-leg risk of v1 (`--risk 0.01`) so the day's total risk is unchanged.
    """
    lo = float(params["yes_lo"])
    hi = float(params["yes_hi"])
    max_sp = float(params["max_spread_cents"]) / 100.0
    t_min = float(params["min_tte_hr"]) * 3600.0
    t_max = float(params["max_tte_hr"]) * 3600.0
    legs = int(params["max_legs"])

    ladder = [
        (mi, m) for mi, m in enumerate(event.markets)
        if m.meta.get("strike_type") in ("greater", "greater_or_equal") and len(m.ts) > 2
    ]
    if len(ladder) < 3:
        return []
    grid = np.unique(np.concatenate([m.ts for _, m in ladder]))
    grid = grid[(event.close_ts - grid <= t_max) & (event.close_ts - grid >= t_min)]

    def ok(m, j):
        p = float(m.mid[j])
        return (lo <= p <= hi and np.isfinite(m.bid[j]) and np.isfinite(m.ask[j])
                and (m.ask[j] - m.bid[j]) <= max_sp)

    chosen: list[int] = []
    sigs: list[PMSignal] = []
    for t in grid:
        t = int(t)
        cands = []
        for mi, m in ladder:
            j = int(np.searchsorted(m.ts, t, side="right")) - 1
            if j < 0 or j >= len(m.ts) - 1 or int(m.ts[j]) != t:
                continue
            if ok(m, j):
                cands.append((float(m.mid[j]), mi, j))
        cands.sort(reverse=True)
        for _, mi, j in cands:
            if mi in chosen or len(chosen) < legs:
                if mi not in chosen:
                    chosen.append(mi)
                sigs.append(PMSignal(bar=j, side=-1, market_idx=mi, tag="upside_lottery_no_v2"))
    return sigs


FAMILY_V2 = PMFamily(
    name="upside_lottery_no_v2",
    group="behavioral",
    scope="event",
    venues=("kalshi",),
    generate=generate_v2,
    defaults={
        "yes_lo": 0.06,
        "yes_hi": 0.30,
        "max_spread_cents": 5,
        "min_tte_hr": 1.5,
        "max_tte_hr": 6.0,
        "max_legs": 2,
    },
    grid={
        "yes_hi": (0.20, 0.30),
        "max_tte_hr": (4.0, 6.0),
    },
    description="v2 of upside_lottery_no: quote the whole window on up to 2 strikes (run --risk 0.01)",
)

FAMILIES = [FAMILY, FAMILY_V2]
