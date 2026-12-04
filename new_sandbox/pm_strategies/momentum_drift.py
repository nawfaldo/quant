"""Probability momentum drift: enter when midpoint breaks away from 0.50 over a
lookback window, with optional early take-profit / stop-loss or hold to expiry.
"""
from __future__ import annotations

from new_sandbox.pm_data import Market
from new_sandbox.pm_engine import PMFamily, PMSignal


def generate(market: Market, params: dict) -> list[PMSignal]:
    lb = int(params["lookback"])
    thresh = float(params["move_thresh"])
    tp_delta = params["tp_delta"]
    sl_delta = params["sl_delta"]
    min_tte = float(params["min_tte_sec"])

    n = len(market.mid)
    if n <= lb + 1:
        return []

    for i in range(lb, n - 1):
        if market.tte[i] < min_tte:
            break
        diff = float(market.mid[i] - market.mid[i - lb])
        p = float(market.mid[i])
        if diff >= thresh and 0.15 <= p <= 0.85:
            return [PMSignal(bar=i, side=1, tp_delta=tp_delta, sl_delta=sl_delta, tag="mom_yes")]
        if diff <= -thresh and 0.15 <= p <= 0.85:
            return [PMSignal(bar=i, side=-1, tp_delta=tp_delta, sl_delta=sl_delta, tag="mom_no")]
    return []


FAMILY = PMFamily(
    name="momentum_drift",
    group="momentum",
    scope="market",
    generate=generate,
    defaults={
        "lookback": 3,
        "move_thresh": 0.08,
        "tp_delta": None,
        "sl_delta": None,
        "min_tte_sec": 120.0,
    },
    grid={
        "lookback": (2, 3, 5),
        "move_thresh": (0.05, 0.08, 0.12),
        "tp_delta": (None, 0.10),
    },
    description="Probability drift: follow sharp midpoint moves with optional TP/SL or hold to expiry",
)
