"""Maker FLB: designed for strict trade-through passive limit execution
(`--execution maker`) on high-volume binary contracts (e.g. `KXBTC15M`,
`KXETH15M`, Polymarket `counter-strike`/`atp`), capturing the 2-3c favorite-
longshot bias + spread without paying taker fees.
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
    max_spread = float(params["max_spread_cents"]) / 100.0
    min_vol = float(params["min_bar_vol"])
    min_tte = float(params["min_tte_sec"])
    max_tte = float(params["max_tte_sec"])

    has_vol = not np.all(np.isnan(market.volume))
    n = len(market.ts)
    for i in range(n - 2):
        tte = float(market.tte[i])
        if tte > max_tte or tte < min_tte:
            continue
        if (market.ask[i] - market.bid[i]) > max_spread:
            continue
        if has_vol and (not np.isfinite(market.volume[i]) or market.volume[i] < min_vol):
            continue
        p = float(market.mid[i])
        if p_fav <= p <= p_max:
            return [PMSignal(bar=i, side=1, tag="maker_flb_yes")]
        if p_min <= p <= p_low:
            return [PMSignal(bar=i, side=-1, tag="maker_flb_no")]
    return []


FAMILY = PMFamily(
    name="maker_flb",
    group="structural",
    scope="market",
    generate=generate,
    defaults={
        "p_fav": 0.72,
        "p_max": 0.92,
        "max_spread_cents": 3,
        "min_bar_vol": 100.0,
        "max_tte_sec": 780.0,
        "min_tte_sec": 180.0,
    },
    grid={
        "p_fav": (0.68, 0.76, 0.84),
        "min_tte_sec": (180.0, 360.0),
    },
    description="Passive maker FLB on liquid favorites/longshots (run with --execution maker)",
)
