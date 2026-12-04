"""Favorite-Longshot Bias (FLB): buy high-probability favorites (or fade
extreme longshots) near expiry and hold to settlement.
"""
from __future__ import annotations

import numpy as np

from new_sandbox.pm_data import Market
from new_sandbox.pm_engine import PMFamily, PMSignal


def generate(market: Market, params: dict) -> list[PMSignal]:
    p_high = float(params["p_high"])          # buy YES when mid >= p_high
    p_low = 1.0 - p_high                      # buy NO  when mid <= p_low
    max_tte = float(params["max_tte_sec"])    # only enter within max_tte_sec of close
    min_tte = float(params["min_tte_sec"])    # leave room for fill_delay_bars

    in_win = (market.tte <= max_tte) & (market.tte >= min_tte)
    idxs = np.flatnonzero(in_win)
    if not len(idxs):
        return []

    for i in idxs:
        p = float(market.mid[i])
        if p >= p_high and p < 0.99:
            return [PMSignal(bar=int(i), side=1, tag="flb_yes")]
        if p <= p_low and p > 0.01:
            return [PMSignal(bar=int(i), side=-1, tag="flb_no")]
    return []


FAMILY = PMFamily(
    name="flb_fade",
    group="structural",
    scope="market",
    generate=generate,
    defaults={"p_high": 0.80, "max_tte_sec": 600.0, "min_tte_sec": 120.0},
    grid={
        "p_high": (0.70, 0.75, 0.80, 0.85, 0.90),
        "max_tte_sec": (300.0, 600.0, 1800.0),
    },
    description="Favorite-longshot bias: buy favorite / fade longshot near expiry, hold to settlement",
)
