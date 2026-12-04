"""50-cent regime flip / conviction breakout: enter when a contract crosses
decisively across the 50c coin-flip line (from <= 50-band to >= 50+band or vice
versa) and hold to settlement.
"""
from __future__ import annotations

from new_sandbox.pm_data import Market
from new_sandbox.pm_engine import PMFamily, PMSignal


def generate(market: Market, params: dict) -> list[PMSignal]:
    lb = int(params["lookback"])
    band = float(params["band_cents"]) / 100.0
    min_tte = float(params["min_tte_sec"])

    n = len(market.mid)
    if n <= lb + 1:
        return []

    lo = 0.50 - band
    hi = 0.50 + band
    for i in range(lb, n - 1):
        if market.tte[i] < min_tte:
            break
        prev = float(market.mid[i - lb])
        curr = float(market.mid[i])
        if prev <= lo and curr >= hi and curr <= 0.88:
            return [PMSignal(bar=i, side=1, tag="flip_yes")]
        if prev >= hi and curr <= lo and curr >= 0.12:
            return [PMSignal(bar=i, side=-1, tag="flip_no")]
    return []


FAMILY = PMFamily(
    name="mid_breakout",
    group="momentum",
    scope="market",
    generate=generate,
    defaults={"lookback": 5, "band_cents": 10, "min_tte_sec": 180.0},
    grid={
        "lookback": (3, 6),
        "band_cents": (8, 12, 16),
    },
    description="50c regime flip: follow decisive probability breaks across 50c, hold to settlement",
)
