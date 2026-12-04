"""Pre-Match Anchor Dip Buyer (Polymarket Sports & Esports: ATP, WTA, CS2, LoL, Dota2, Valorant).

Domain logic (100% causal):
  1. Reads the sharp pre-match closing probability `p_pre` from the last active
     bars strictly BEFORE `market.start_ts`.
  2. Early in live play (`start_ts <= ts <= start_ts + max_live_min*60`), when
     retail overreacts to early match noise (an early break of serve or pistol
     round) and pushes a pre-match favorite (`p_pre >= min_pre_fav`) down by
     `>= dip_cents`, buys the pre-match favorite at the discounted live price
     and holds to settlement (zero exit spread/fee).
"""
from __future__ import annotations

import numpy as np

from new_sandbox.pm_data import Market
from new_sandbox.pm_engine import PMFamily, PMSignal


def generate(market: Market, params: dict) -> list[PMSignal]:
    if market.start_ts is None:
        return []
    min_pre = float(params["min_pre_fav"])
    dip = float(params["dip_cents"]) / 100.0
    max_live_sec = float(params["max_live_min"]) * 60.0
    max_spread = float(params["max_spread_cents"]) / 100.0
    min_vol = float(params["min_bar_vol"])

    t0 = int(market.start_ts)
    pre_mask = market.ts < t0
    pre_idxs = np.flatnonzero(pre_mask)
    if len(pre_idxs) < 2:
        return []

    # Pre-match closing anchor: median of last up to 5 pre-match bars
    p_pre = float(np.median(market.mid[pre_idxs[-5:]]))
    if p_pre >= min_pre:
        fav_side = 1
        fav_pre = p_pre
    elif p_pre <= (1.0 - min_pre):
        fav_side = -1
        fav_pre = 1.0 - p_pre
    else:
        return []

    has_vol = not np.all(np.isnan(market.volume))
    live_end = t0 + int(max_live_sec)

    n = len(market.ts)
    for i in range(int(pre_idxs[-1]) + 1, n - 1):
        ts_i = int(market.ts[i])
        if ts_i < t0:
            continue
        if ts_i > live_end:
            break
        if (market.ask[i] - market.bid[i]) > max_spread:
            continue
        if has_vol and (not np.isfinite(market.volume[i]) or market.volume[i] < min_vol):
            continue

        p_yes = float(market.mid[i])
        fav_now = p_yes if fav_side == 1 else (1.0 - p_yes)
        # Favorite dipped meaningfully vs sharp pre-match close, but not completely dead
        if (fav_pre - fav_now) >= dip and 0.25 <= fav_now <= 0.85:
            return [PMSignal(bar=i, side=fav_side, p_fair=p_pre, tag="prematch_dip")]
    return []


FAMILY = PMFamily(
    name="prematch_anchor",
    group="behavioral",
    scope="market",
    venues=("polymarket",),
    generate=generate,
    defaults={
        "min_pre_fav": 0.65,
        "dip_cents": 12,
        "max_live_min": 45.0,
        "max_spread_cents": 4,
        "min_bar_vol": 20.0,
    },
    grid={
        "min_pre_fav": (0.62, 0.70),
        "dip_cents": (10, 15, 20),
    },
    description="Back sharp pre-match favorites on early in-play dips (10-20c), hold to settlement",
)
