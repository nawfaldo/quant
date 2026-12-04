"""Favorite-Longshot Bias (FLB): buy liquid high-probability favorites (or fade
overpriced longshots) within a time-to-expiry window, capped below `p_max` so
we never buy 99c for sub-cent upside, and hold to settlement.
"""
from __future__ import annotations

import numpy as np

from new_sandbox.pm_data import Market
from new_sandbox.pm_engine import PMFamily, PMSignal


def generate(market: Market, params: dict) -> list[PMSignal]:
    p_high = float(params["p_high"])
    p_max = float(params["p_max"])
    p_low = 1.0 - p_high
    p_min = 1.0 - p_max
    max_spread = float(params["max_spread_cents"]) / 100.0
    max_tte = float(params["max_tte_sec"])
    min_tte = float(params["min_tte_sec"])

    in_win = (market.tte <= max_tte) & (market.tte >= min_tte)
    idxs = np.flatnonzero(in_win)
    if not len(idxs):
        return []

    for i in idxs:
        ii = int(i)
        if (market.ask[ii] - market.bid[ii]) > max_spread:
            continue
        p = float(market.mid[ii])
        if p_high <= p <= p_max:
            return [PMSignal(bar=ii, side=1, tag="flb_yes")]
        if p_min <= p <= p_low:
            return [PMSignal(bar=ii, side=-1, tag="flb_no")]
    return []


FAMILY = PMFamily(
    name="flb_fade",
    group="structural",
    scope="market",
    generate=generate,
    defaults={
        "p_high": 0.80,
        "p_max": 0.95,
        "max_spread_cents": 5,
        "max_tte_sec": 600.0,
        "min_tte_sec": 120.0,
    },
    grid={
        "p_high": (0.75, 0.82, 0.88),
        "max_tte_sec": (300.0, 900.0, 1800.0),
    },
    description="Spread-filtered favorite-longshot bias (capped <=95c), held to settlement",
)
