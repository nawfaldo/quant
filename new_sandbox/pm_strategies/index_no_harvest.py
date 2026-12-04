"""Intraday Index Longshot-NO Seller (Kalshi `KXINX`, `KXNASDAQ100`, `KXBTCD`).

Scans the active intraday session (hours before close, not just the last 10m)
with real bar volume and tight spreads, selling overpriced YES longshots
(`yes_mid` in `[yes_min, yes_max]`, i.e., buying NO at 65-92c) and holding to
settlement.
"""
from __future__ import annotations

import numpy as np

from new_sandbox.pm_data import Market
from new_sandbox.pm_engine import PMFamily, PMSignal


def generate(market: Market, params: dict) -> list[PMSignal]:
    yes_min = float(params["yes_min_cents"]) / 100.0
    yes_max = float(params["yes_max_cents"]) / 100.0
    max_spread = float(params["max_spread_cents"]) / 100.0
    min_vol = float(params["min_bar_vol"])
    max_tte = float(params["max_tte_hr"]) * 3600.0
    min_tte = float(params["min_tte_sec"])

    has_vol = not np.all(np.isnan(market.volume))
    in_win = (market.tte <= max_tte) & (market.tte >= min_tte)
    for i in np.flatnonzero(in_win):
        ii = int(i)
        if ii >= len(market.ts) - 1:
            break
        if (market.ask[ii] - market.bid[ii]) > max_spread:
            continue
        if has_vol and (not np.isfinite(market.volume[ii]) or market.volume[ii] < min_vol):
            continue
        p = float(market.mid[ii])
        if yes_min <= p <= yes_max:
            return [PMSignal(bar=ii, side=-1, tag="idx_longshot_no")]
    return []


FAMILY = PMFamily(
    name="index_no_harvest",
    group="structural",
    scope="market",
    generate=generate,
    defaults={
        "yes_min_cents": 8,
        "yes_max_cents": 30,
        "max_spread_cents": 4,
        "min_bar_vol": 10.0,
        "max_tte_hr": 4.0,
        "min_tte_sec": 300.0,
    },
    grid={
        "yes_max_cents": (22, 30, 38),
        "max_tte_hr": (2.0, 6.0),
    },
    description="Intraday longshot-NO seller on active-volume index/daily strikes, held to settlement",
)
