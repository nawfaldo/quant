"""Pre-Peak Weather Modal-Bucket NO Fade (Polymarket 1%-fee weather & Kalshi weather).

Domain logic:
  - Only trades while `tte >= min_tte_hr * 3600` (morning / pre-afternoon peak)
    so we NEVER sell NO after the day's high temperature is already observed.
  - Sells overpriced YES modal temperature buckets (`yes_min..yes_max`, 30-75c)
    on real-volume, tight-spread bars and holds to settlement (zero exit cost;
    only 1% taker / 0% maker fee on Polymarket weather).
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
    warmup_bars = int(params["warmup_bars"])
    min_tte = float(params["min_tte_hr"]) * 3600.0
    max_tte = float(params["max_tte_hr"]) * 3600.0

    n = len(market.ts)
    if n <= warmup_bars + 2:
        return []
    has_vol = not np.all(np.isnan(market.volume))

    for i in range(warmup_bars, n - 1):
        tte = float(market.tte[i])
        if tte > max_tte:
            continue
        if tte < min_tte:
            break
        if (market.ask[i] - market.bid[i]) > max_spread:
            continue
        if has_vol and (not np.isfinite(market.volume[i]) or market.volume[i] < min_vol):
            continue
        p = float(market.mid[i])
        if yes_min <= p <= yes_max:
            return [PMSignal(bar=i, side=-1, tag="prepeak_weather_no")]
    return []


FAMILY = PMFamily(
    name="weather_modal_fade",
    group="structural",
    scope="market",
    generate=generate,
    defaults={
        "yes_min_cents": 35,
        "yes_max_cents": 70,
        "max_spread_cents": 4,
        "min_bar_vol": 20.0,
        "warmup_bars": 5,
        "min_tte_hr": 6.0,
        "max_tte_hr": 36.0,
    },
    grid={
        "yes_min_cents": (30, 45),
        "min_tte_hr": (4.0, 8.0, 12.0),
    },
    description="Pre-peak NO fade on overpriced 30-70c weather buckets (avoids post-high lock-in)",
)
