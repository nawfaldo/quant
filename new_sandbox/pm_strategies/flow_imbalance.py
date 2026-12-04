"""Taker order-flow imbalance (Polymarket `--source trades`): trades when rolling
buy/sell taker volume is strongly one-sided (`|imbalance| >= imb_thresh`) with
sufficient total volume, either following or fading the flow.
"""
from __future__ import annotations

import numpy as np

from new_sandbox.pm_data import Market
from new_sandbox.pm_engine import PMFamily, PMSignal


def generate(market: Market, params: dict) -> list[PMSignal]:
    if np.all(np.isnan(market.buy_volume)):
        return []
    win = int(params["win_bars"])
    imb_thresh = float(params["imb_thresh"])
    min_vol = float(params["min_vol"])
    fade = bool(params["fade"])
    min_tte = float(params["min_tte_sec"])

    n = len(market.ts)
    if n <= win + 1:
        return []

    bv = np.nan_to_num(market.buy_volume, nan=0.0)
    sv = np.nan_to_num(market.sell_volume, nan=0.0)
    b_cs = np.concatenate(([0.0], np.cumsum(bv)))
    s_cs = np.concatenate(([0.0], np.cumsum(sv)))

    for i in range(win - 1, n - 1):
        if market.tte[i] < min_tte:
            break
        p = float(market.mid[i])
        if not (0.12 <= p <= 0.88):
            continue
        b_sum = float(b_cs[i + 1] - b_cs[i + 1 - win])
        s_sum = float(s_cs[i + 1] - s_cs[i + 1 - win])
        tot = b_sum + s_sum
        if tot < min_vol:
            continue
        imb = (b_sum - s_sum) / tot  # in [-1, +1]
        if imb >= imb_thresh:
            return [PMSignal(bar=i, side=(-1 if fade else 1), tag="flow_buy")]
        if imb <= -imb_thresh:
            return [PMSignal(bar=i, side=(1 if fade else -1), tag="flow_sell")]
    return []


FAMILY = PMFamily(
    name="flow_imbalance",
    group="orderflow",
    scope="market",
    venues=("polymarket",),
    generate=generate,
    defaults={
        "win_bars": 5,
        "imb_thresh": 0.65,
        "min_vol": 200.0,
        "fade": False,
        "min_tte_sec": 180.0,
    },
    grid={
        "imb_thresh": (0.60, 0.75),
        "fade": (False, True),
    },
    description="Polymarket taker buy/sell volume imbalance (follow or fade informed flow)",
)
