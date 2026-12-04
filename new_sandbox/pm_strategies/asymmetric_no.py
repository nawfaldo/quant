"""Asymmetric NO (Longshot Seller): retail disproportionately buys cheap YES
lottery tickets (6-28c) rather than cheap NO tickets. Buys NO only when YES is
a liquid, tight-spread longshot inside `[yes_min, yes_max]`, held to settlement.
"""
from __future__ import annotations

import numpy as np

from new_sandbox.pm_data import Market
from new_sandbox.pm_engine import PMFamily, PMSignal


def generate(market: Market, params: dict) -> list[PMSignal]:
    yes_min = float(params["yes_min_cents"]) / 100.0
    yes_max = float(params["yes_max_cents"]) / 100.0
    max_spread = float(params["max_spread_cents"]) / 100.0
    max_tte = float(params["max_tte_sec"])
    min_tte = float(params["min_tte_sec"])

    in_win = (market.tte <= max_tte) & (market.tte >= min_tte)
    for i in np.flatnonzero(in_win):
        ii = int(i)
        if (market.ask[ii] - market.bid[ii]) > max_spread:
            continue
        p = float(market.mid[ii])
        if yes_min <= p <= yes_max:
            return [PMSignal(bar=ii, side=-1, tag="sell_longshot_yes")]
    return []


FAMILY = PMFamily(
    name="asymmetric_no",
    group="structural",
    scope="market",
    generate=generate,
    defaults={
        "yes_min_cents": 6,
        "yes_max_cents": 20,
        "max_spread_cents": 4,
        "max_tte_sec": 3600.0,
        "min_tte_sec": 120.0,
    },
    grid={
        "yes_max_cents": (12, 18, 25),
        "max_tte_sec": (600.0, 3600.0),
    },
    description="Sell overpriced YES longshots (buy NO at 75-94c) with spread filter, hold to expiry",
)
