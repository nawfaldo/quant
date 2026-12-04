"""In-Play Information Drift (Hold to Expiry): learned from Round 1 where fading
in-play sports/esports shocks bled out OOS and early TP/SL paid double fees.

Follows confirmed multi-bar repricing into the favorite zone (`min_fav..0.90`)
with tight spread and holds to settlement (zero exit fee/spread).
"""
from __future__ import annotations

from new_sandbox.pm_data import Market
from new_sandbox.pm_engine import PMFamily, PMSignal


def generate(market: Market, params: dict) -> list[PMSignal]:
    lb = int(params["lookback"])
    move = float(params["move_cents"]) / 100.0
    min_fav = float(params["min_fav_cents"]) / 100.0
    max_spread = float(params["max_spread_cents"]) / 100.0
    min_tte = float(params["min_tte_sec"])

    n = len(market.mid)
    if n <= lb + 1:
        return []

    for i in range(lb, n - 1):
        if market.tte[i] < min_tte:
            break
        if (market.ask[i] - market.bid[i]) > max_spread:
            continue
        p = float(market.mid[i])
        p_prev = float(market.mid[i - 1])
        dp = p - float(market.mid[i - lb])
        # Confirmed drift into favorite territory, held to settlement
        if dp >= move and p >= p_prev and min_fav <= p <= 0.90:
            return [PMSignal(bar=i, side=1, tag="drift_yes")]
        if dp <= -move and p <= p_prev and 0.10 <= p <= (1.0 - min_fav):
            return [PMSignal(bar=i, side=-1, tag="drift_no")]
    return []


FAMILY = PMFamily(
    name="inplay_drift",
    group="momentum",
    scope="market",
    generate=generate,
    defaults={
        "lookback": 5,
        "move_cents": 12,
        "min_fav_cents": 65,
        "max_spread_cents": 4,
        "min_tte_sec": 300.0,
    },
    grid={
        "move_cents": (10, 15, 20),
        "min_fav_cents": (65, 75),
    },
    description="Follow confirmed multi-bar information repricing into favorite zone, hold to expiry",
)
