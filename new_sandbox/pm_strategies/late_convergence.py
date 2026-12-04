"""Late-stage convergence: in the final window before close, buy a strong
favorite (>= p_min cents) once its recent price range has settled (<= max_range_cents),
capturing the remaining convergence to $1.00 where P*(1-P) fees are minimal.
"""
from __future__ import annotations

import numpy as np

from new_sandbox.pm_data import Market
from new_sandbox.pm_engine import PMFamily, PMSignal


def generate(market: Market, params: dict) -> list[PMSignal]:
    p_min = float(params["p_cents"]) / 100.0
    max_rng = float(params["max_range_cents"]) / 100.0
    max_tte = float(params["max_tte_sec"])
    min_tte = float(params["min_tte_sec"])
    win = int(params["calm_bars"])

    n = len(market.mid)
    if n <= win + 1:
        return []

    in_win = (market.tte <= max_tte) & (market.tte >= min_tte)
    idxs = np.flatnonzero(in_win)
    for i in idxs:
        ii = int(i)
        if ii < win:
            continue
        seg = market.mid[ii - win:ii + 1]
        if float(seg.max() - seg.min()) > max_rng:
            continue
        p = float(market.mid[ii])
        if p_min <= p <= 0.97:
            return [PMSignal(bar=ii, side=1, tag="conv_yes")]
        if (1.0 - 0.97) <= p <= (1.0 - p_min):
            return [PMSignal(bar=ii, side=-1, tag="conv_no")]
    return []


FAMILY = PMFamily(
    name="late_convergence",
    group="structural",
    scope="market",
    generate=generate,
    defaults={
        "p_cents": 88,
        "max_range_cents": 4,
        "calm_bars": 3,
        "max_tte_sec": 600.0,
        "min_tte_sec": 120.0,
    },
    grid={
        "p_cents": (85, 88, 92),
        "max_range_cents": (3, 6),
    },
    description="Buy calm late-stage favorites (85-92c) near expiry where fees are tiny",
)
