"""In-play shock mean reversion: fade sharp probability spikes in the middle
of the book (e.g. emotional overreactions in sports/esports or sudden prints),
exiting at a cent target/stop or holding to settlement.
"""
from __future__ import annotations

from new_sandbox.pm_data import Market
from new_sandbox.pm_engine import PMFamily, PMSignal


def generate(market: Market, params: dict) -> list[PMSignal]:
    lb = int(params["lookback"])
    shock = float(params["shock_cents"]) / 100.0
    tp = params["tp_cents"] / 100.0 if params["tp_cents"] is not None else None
    sl = params["sl_cents"] / 100.0 if params["sl_cents"] is not None else None
    min_tte = float(params["min_tte_sec"])

    n = len(market.mid)
    if n <= lb + 2:
        return []

    for i in range(lb, n - 1):
        if market.tte[i] < min_tte:
            break
        p = float(market.mid[i])
        if not (0.15 <= p <= 0.85):
            continue
        jump = p - float(market.mid[i - lb])
        # Fade upward spike -> buy NO (-1); fade downward spike -> buy YES (+1)
        if jump >= shock:
            return [PMSignal(bar=i, side=-1, tp_delta=tp, sl_delta=sl, tag="fade_up")]
        if jump <= -shock:
            return [PMSignal(bar=i, side=1, tp_delta=tp, sl_delta=sl, tag="fade_dn")]
    return []


FAMILY = PMFamily(
    name="shock_reversion",
    group="mean_reversion",
    scope="market",
    generate=generate,
    defaults={
        "lookback": 3,
        "shock_cents": 15,
        "tp_cents": 8,
        "sl_cents": 12,
        "min_tte_sec": 300.0,
    },
    grid={
        "shock_cents": (12, 16, 20),
        "tp_cents": (None, 8),
    },
    description="Fade sharp probability spikes (12-20c) in mid-book; cent TP/SL or hold to expiry",
)
