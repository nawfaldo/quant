"""Causal Live Favorite-Longshot Bias (FLB) without settlement-clock bias.

Unlike `flb_fade` (which relied on `tte <= max_tte_sec` and missed live
Polymarket sports matches where `end` is UMA oracle settlement hours later),
this strategy triggers purely causally once live trading is underway
(`ts >= start_ts + warmup_min*60`, active bar volume, tight spread) when price
enters the favorite (`[p_fav, 0.94]`) or longshot (`[0.06, 1 - p_fav]`) zone,
and holds to settlement.
"""
from __future__ import annotations

import numpy as np

from new_sandbox.pm_data import Market
from new_sandbox.pm_engine import PMFamily, PMSignal


def generate(market: Market, params: dict) -> list[PMSignal]:
    p_fav = float(params["p_fav"])
    p_max = float(params["p_max"])
    p_low = 1.0 - p_fav
    p_min = 1.0 - p_max
    warmup_sec = float(params["warmup_min"]) * 60.0
    max_spread = float(params["max_spread_cents"]) / 100.0
    min_vol = float(params["min_bar_vol"])
    min_tte = float(params["min_tte_sec"])

    t_start = (market.start_ts if market.start_ts is not None else int(market.ts[0])) + int(warmup_sec)
    has_vol = not np.all(np.isnan(market.volume))

    n = len(market.ts)
    for i in range(n - 1):
        if int(market.ts[i]) < t_start:
            continue
        if market.tte[i] < min_tte:
            break
        if (market.ask[i] - market.bid[i]) > max_spread:
            continue
        if has_vol and (not np.isfinite(market.volume[i]) or market.volume[i] < min_vol):
            continue
        p = float(market.mid[i])
        if p_fav <= p <= p_max:
            return [PMSignal(bar=i, side=1, tag="live_flb_yes")]
        if p_min <= p <= p_low:
            return [PMSignal(bar=i, side=-1, tag="live_flb_no")]
    return []


FAMILY = PMFamily(
    name="live_flb",
    group="structural",
    scope="market",
    generate=generate,
    defaults={
        "p_fav": 0.78,
        "p_max": 0.94,
        "warmup_min": 20.0,
        "max_spread_cents": 4,
        "min_bar_vol": 20.0,
        "min_tte_sec": 120.0,
    },
    grid={
        "p_fav": (0.72, 0.80, 0.88),
        "warmup_min": (10.0, 30.0),
    },
    description="Causal live favorite-longshot bias (post-start warmup, real volume, tight spread, hold to expiry)",
)
