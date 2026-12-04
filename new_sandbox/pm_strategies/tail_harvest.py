"""Tail Harvest: spread-filtered, calm-range favorite convergence inside a bounded
cent band `[p_min, p_max]` (never paying 99c), requiring active liquidity and
low recent volatility, held to settlement where exit fees and spread are $0.
"""
from __future__ import annotations

import numpy as np

from new_sandbox.pm_data import Market
from new_sandbox.pm_engine import PMFamily, PMSignal


def generate(market: Market, params: dict) -> list[PMSignal]:
    p_min = float(params["p_min_cents"]) / 100.0
    p_max = float(params["p_max_cents"]) / 100.0
    max_rng = float(params["max_range_cents"]) / 100.0
    max_spread = float(params["max_spread_cents"]) / 100.0
    max_tte = float(params["max_tte_sec"])
    min_tte = float(params["min_tte_sec"])
    win = int(params["calm_bars"])

    n = len(market.mid)
    if n <= win + 1:
        return []

    in_win = (market.tte <= max_tte) & (market.tte >= min_tte)
    for i in np.flatnonzero(in_win):
        ii = int(i)
        if ii < win:
            continue
        if (market.ask[ii] - market.bid[ii]) > max_spread:
            continue
        seg = market.mid[ii - win:ii + 1]
        if float(seg.max() - seg.min()) > max_rng:
            continue
        # Require non-retreating favorite (not actively collapsing)
        p = float(market.mid[ii])
        if p_min <= p <= p_max and p >= float(market.mid[ii - 1]) - 0.01:
            return [PMSignal(bar=ii, side=1, tag="tail_yes")]
        if (1.0 - p_max) <= p <= (1.0 - p_min) and p <= float(market.mid[ii - 1]) + 0.01:
            return [PMSignal(bar=ii, side=-1, tag="tail_no")]
    return []


FAMILY = PMFamily(
    name="tail_harvest",
    group="structural",
    scope="market",
    generate=generate,
    defaults={
        "p_min_cents": 86,
        "p_max_cents": 95,
        "max_range_cents": 4,
        "max_spread_cents": 3,
        "calm_bars": 3,
        "max_tte_sec": 600.0,
        "min_tte_sec": 120.0,
    },
    grid={
        "p_min_cents": (82, 87, 91),
        "max_tte_sec": (360.0, 900.0),
    },
    description="Spread- and calm-filtered tail convergence (82-95c) held to $1 settlement",
)
