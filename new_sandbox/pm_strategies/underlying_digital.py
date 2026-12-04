"""Basis-free Cross-Market Black-Scholes Digital Fair Value.

Prices crypto/index binary contracts from the underlying 1m spot table in
`data/parquet/`:
  - For up/down interval contracts (`KXBTC15M`, `KXETH15M`, `btc-up-or-down-5m`,
    `eth-up-or-down-5m`), the strike IS the underlying price at contract open
    `open_ts`, so `ln(spot(t) / spot(open_ts))` cancels the exchange-vs-index
    basis completely (zero lookahead).
  - For fixed-strike contracts (`KXINX`, `KXNASDAQ100`, `KXBTCD`, `KXETHD`),
    prices against `floor_strike` using rolling realized variance `N(d2)`.
"""
from __future__ import annotations

import math

import numpy as np

from new_sandbox.pm_data import Market, load_underlying
from new_sandbox.pm_engine import PMFamily, PMSignal

SERIES_UNDERLYING = {
    "KXBTC15M": ("btc_1m", 900),
    "KXETH15M": ("ethusd_1m", 900),
    "btc-up-or-down-5m": ("btc_1m", 300),
    "eth-up-or-down-5m": ("ethusd_1m", 300),
    "KXBTCD": ("btc_1m", None),
    "KXETHD": ("ethusd_1m", None),
    "KXINX": ("us500_1m", None),
    "KXINXU": ("us500_1m", None),
    "KXNASDAQ100": ("ustec_1m", None),
    "KXNASDAQ100U": ("ustec_1m", None),
}

_UNDERLYING_CACHE: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]] = {}


def _get_underlying(table: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    hit = _UNDERLYING_CACHE.get(table)
    if hit is not None:
        return hit
    ts, close = load_underlying(table)
    if len(ts) < 2:
        out = (np.empty(0, dtype=np.int64), np.empty(0, dtype=np.float64), np.empty(0, dtype=np.float64))
    else:
        lr = np.zeros(len(close), dtype=np.float64)
        good = (close[1:] > 0) & (close[:-1] > 0)
        lr[1:][good] = np.log(close[1:][good] / close[:-1][good])
        cs = np.cumsum(lr * lr)
        out = (ts, close, cs)
    _UNDERLYING_CACHE[table] = out
    return out


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def generate(market: Market, params: dict) -> list[PMSignal]:
    spec = SERIES_UNDERLYING.get(market.series)
    if not spec:
        return []
    table, interval_sec = spec
    u_ts, u_close, u_cs = _get_underlying(table)
    if len(u_ts) < 200:
        return []

    vol_win = int(params["vol_bars"])
    edge = float(params["edge_cents"]) / 100.0
    vol_mult = float(params["vol_mult"])
    max_spread = float(params["max_spread_cents"]) / 100.0
    min_tte = float(params["min_tte_sec"])
    max_tte = float(params["max_tte_sec"])

    # Determine basis-free reference price `ref_spot`
    if interval_sec is not None:
        open_ts = market.close_ts - interval_sec
        j0 = int(np.searchsorted(u_ts, open_ts, side="right")) - 1
        if j0 < vol_win or abs(open_ts - int(u_ts[j0])) > 120:
            return []
        ref_spot = float(u_close[j0])
    else:
        strike = market.meta.get("floor_strike")
        stype = market.meta.get("strike_type") or ""
        if strike is None or strike <= 0.0 or stype not in ("greater", "greater_or_equal"):
            return []
        ref_spot = float(strike)

    if ref_spot <= 0.0:
        return []

    n = len(market.ts)
    for i in range(n - 1):
        tte = float(market.tte[i])
        if tte > max_tte or tte < min_tte:
            continue
        if (market.ask[i] - market.bid[i]) > max_spread:
            continue
        t = int(market.ts[i])
        j = int(np.searchsorted(u_ts, t, side="right")) - 1
        if j < vol_win or (t - int(u_ts[j])) > 120:
            continue
        spot = float(u_close[j])
        if spot <= 0.0:
            continue

        var_per_min = float(u_cs[j] - u_cs[j - vol_win]) / vol_win
        if var_per_min <= 1e-12:
            continue
        tte_min = tte / 60.0
        sigma_t = vol_mult * math.sqrt(var_per_min * tte_min)
        if sigma_t <= 1e-8:
            continue

        d2 = (math.log(spot / ref_spot) - 0.5 * (sigma_t * sigma_t)) / sigma_t
        p_fair = _norm_cdf(d2)

        ask = float(market.ask[i])
        bid = float(market.bid[i])
        if p_fair - ask >= edge and 0.06 <= ask <= 0.94:
            return [PMSignal(bar=i, side=1, p_fair=p_fair, tag="bs_yes")]
        if bid - p_fair >= edge and 0.06 <= bid <= 0.94:
            return [PMSignal(bar=i, side=-1, p_fair=p_fair, tag="bs_no")]
    return []


FAMILY = PMFamily(
    name="underlying_digital",
    group="cross_market",
    scope="market",
    generate=generate,
    defaults={
        "vol_bars": 60,
        "vol_mult": 1.0,
        "edge_cents": 10,
        "max_spread_cents": 4,
        "max_tte_sec": 780.0,
        "min_tte_sec": 120.0,
    },
    grid={
        "vol_bars": (30, 120),
        "edge_cents": (8, 12, 16),
    },
    description="Basis-free Black-Scholes digital fair value from underlying 1m spot vs binary quote",
)
