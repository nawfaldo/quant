"""Prediction-market venue layer (Kalshi and Polymarket): fees, spreads, slippage,
collateralized sizing, and binary contract settlement.

Self-contained for prediction markets; does not modify `brokers.py`,
`cfd_brokers.py`, or `futures_brokers.py`.

All contract prices are expressed in YES / outcome0 dollars in (0.0, 1.0):
  - side = +1  -> BUY YES (outcome0): collateral per contract = p_eff
  - side = -1  -> BUY NO  (outcome1): collateral per contract = 1.0 - p_eff
  - Payout at expiry = 1.0 if the held side wins, else 0.0 (zero exit fee/spread).
  - Early exit crosses the opposite side of the book and pays exit fee + slippage.
"""
from __future__ import annotations

import math
import os


# --------------------------------------------------------------------------- #
# Venue & series classification
# --------------------------------------------------------------------------- #

KALSHI_SERIES_CATEGORY = {
    # Crypto 15m up/down
    "KXBTC15M": "crypto_15m",
    "KXETH15M": "crypto_15m",
    "KXSOL15M": "crypto_15m",
    "KXXRP15M": "crypto_15m",
    "KXDOGE15M": "crypto_15m",
    # Commodity 15m up/down
    "KXGOLD15M": "commodity_15m",
    "KXSILVER15M": "commodity_15m",
    # Crypto hourly/daily strikes
    "KXBTCD": "crypto_daily",
    "KXETHD": "crypto_daily",
    # Equity indices
    "KXINX": "index",
    "KXINXU": "index",
    "KXNASDAQ100": "index",
    "KXNASDAQ100U": "index",
    # Weather (daily high temp)
    "KXHIGHNY": "weather",
    "KXHIGHCHI": "weather",
    "KXHIGHMIA": "weather",
    "KXHIGHAUS": "weather",
    "KXHIGHLAX": "weather",
    "KXHIGHDEN": "weather",
    "KXHIGHPHIL": "weather",
    # Sports
    "KXNCAAMBGAME": "sports",
}

POLYMARKET_SPORTS = frozenset({
    "atp", "wta", "counter-strike", "dota-2", "league-of-legends", "valorant",
})

POLYMARKET_CRYPTO_SHORT = frozenset({
    "btc-up-or-down-5m", "eth-up-or-down-5m",
    "btc-up-or-down-15m", "eth-up-or-down-15m",
})


def series_category(venue: str, series: str) -> str:
    """Classify a series into a fee/spread category."""
    v = venue.lower()
    if v == "kalshi":
        if series in KALSHI_SERIES_CATEGORY:
            return KALSHI_SERIES_CATEGORY[series]
        up = series.upper()
        if "HIGH" in up or "TEMP" in up or "RAIN" in up:
            return "weather"
        if "INX" in up or "NASDAQ" in up or "SPX" in up:
            return "index"
        if up.endswith("15M"):
            return "crypto_15m"
        if "GAME" in up or "NBA" in up or "NFL" in up or "MLB" in up:
            return "sports"
        return "general"
    if v == "polymarket":
        low = series.lower()
        if low in POLYMARKET_CRYPTO_SHORT or "up-or-down" in low:
            return "crypto_5m"
        if low in POLYMARKET_SPORTS:
            return "sports"
        if "weather" in low:
            return "weather"
        if any(k in low for k in ("btc", "eth", "sol", "crypto")):
            return "crypto_other"
        return "general"
    raise ValueError(f"unknown venue {venue!r}; expected 'kalshi' or 'polymarket'")


# --------------------------------------------------------------------------- #
# Fee schedules
# --------------------------------------------------------------------------- #

#: Kalshi quadratic fee rates:
#:   taker: ceil_cent(M * 0.07 * C * P * (1 - P))
#:   maker: ceil_cent(M * 0.0175 * C * P * (1 - P))
#: Multiplier M defaults to 1.0 (override per category if needed).
#: Verified 2026-12-04 against the public API (`GET /trade-api/v2/series/<ticker>`):
#: every series in KALSHI_SERIES_CATEGORY has `fee_multiplier = 1` (INX/NASDAQ100
#: no longer get the old 0.035 half rate) and `fee_type = "quadratic"`, i.e. NO
#: maker fee, except those in KALSHI_MAKER_FEE_SERIES (`quadratic_with_maker_fees`).
#: Unknown series are charged the maker fee (conservative).
KALSHI_TAKER_RATE = 0.07
KALSHI_MAKER_RATE = 0.0175
KALSHI_MAKER_FEE_SERIES = frozenset({"KXNCAAMBGAME"})
KALSHI_CATEGORY_MULTIPLIER = {
    "crypto_15m": 1.0,
    "commodity_15m": 1.0,
    "crypto_daily": 1.0,
    "index": 1.0,
    "weather": 1.0,
    "sports": 1.0,
    "general": 1.0,
}

#: Polymarket taker fee rates, verified 2026-12-04 against docs.polymarket.com/trading/fees:
#:   taker: C * rate * P * (1 - P), rounded to 5 decimals (min 0.00001 USDC)
#:   maker: 0.0 always (maker rebates and taker-tier rebates -- 0% below $200k
#:   30-day weighted volume -- are not modelled, which is conservative)
#: BTC 5m/15m up/down = 0.05; ALL other crypto (incl. ETH up/down) = 0.01;
#: sports 0.05; weather 0.01; geopolitics 0; other/general 0.05.
#: This is the CURRENT schedule; older months in the data may have traded under
#: a different (lower) schedule, so backtests on them are conservative on fees.
POLYMARKET_TAKER_RATE = {
    "crypto_5m": 0.05,
    "sports": 0.05,
    "general": 0.05,
    "crypto_other": 0.01,
    "weather": 0.01,
    "geopolitics": 0.00,
}

#: Default FULL bid-ask spread in dollars when real bid/ask is absent (e.g.
#: Polymarket `prices` midpoint mode). Measured 2026-12-04 on `trades` tape:
#: btc-up-or-down-5m 0.010, atp 0.010, counter-strike 0.010, weather 0.013.
DEFAULT_SPREAD = {
    "kalshi": {
        "crypto_15m": 0.010,
        "commodity_15m": 0.015,
        "crypto_daily": 0.020,
        "index": 0.020,
        "weather": 0.030,
        "sports": 0.020,
        "general": 0.020,
    },
    "polymarket": {
        "crypto_5m": 0.010,
        "sports": 0.010,
        "weather": 0.013,
        "crypto_other": 0.015,
        "general": 0.015,
        "geopolitics": 0.015,
    },
}

#: Default execution slippage per leg in dollars (on top of quoted spread).
#: With 1-cent tick rounding, 0.005 rounds conservatively to +1c adverse on exact-cent quotes.
DEFAULT_SLIPPAGE = {
    "kalshi": {"taker": 0.005, "maker": 0.0},
    "polymarket": {"taker": 0.005, "maker": 0.0},
}

#: Venue profiles (mirroring `BROKERS` in `brokers.py`).
VENUES = {
    "kalshi": {
        "name": "Kalshi",
        "currency": "USD",
        "tick_size": 0.01,
        "min_contracts": 1.0,
        "contract_step": 1.0,
        "balance": float(os.environ.get("PM_BALANCE") or 100.0),
        "taker_rate": KALSHI_TAKER_RATE,
        "maker_rate": KALSHI_MAKER_RATE,
        "round_fee_up_cent": True,
        "cost_model": (
            "Kalshi quadratic fee: ceil_cent(M * 0.07 * C * P * (1-P)) taker, "
            "ceil_cent(M * 0.0175 * C * P * (1-P)) maker only on maker-fee series "
            "(KXNCAAMBGAME; 0 elsewhere); exact 1c tick fills "
            "from real yes_bid/yes_ask + adverse cent slippage; zero exit fee "
            "or spread when held to settlement"
        ),
    },
    "polymarket": {
        "name": "Polymarket",
        "currency": "USDC",
        "tick_size": 0.01,
        "min_contracts": 1.0,
        "contract_step": 0.01,
        "balance": float(os.environ.get("PM_BALANCE") or 100.0),
        "taker_rates": dict(POLYMARKET_TAKER_RATE),
        "maker_rate": 0.0,
        "round_fee_up_cent": False,
        "cost_model": (
            "Polymarket dynamic taker fee: C * rate(cat) * P * (1-P) "
            "(5% BTC 5m/15m up-down/sports/general, 1% other crypto incl. ETH "
            "up-down/weather, 0% geopolitics), 0% maker, rounded to 5 decimals; "
            "exact 1c tick fills from trades bid/ask (or calibrated spread on "
            "prices) + adverse cent slippage; zero exit fee or spread at settlement"
        ),
    },
}


def _ceil_cent(dollars: float) -> float:
    """Round a positive dollar fee up to the nearest cent (Kalshi rule)."""
    if dollars <= 0.0:
        return 0.0
    return math.ceil(dollars * 100.0 - 1e-12) / 100.0


def kalshi_charges_maker_fee(series: str) -> bool:
    """True if resting (maker) fills on this Kalshi series pay the 0.0175 fee."""
    if series in KALSHI_MAKER_FEE_SERIES:
        return True
    return series not in KALSHI_SERIES_CATEGORY   # unknown series: assume yes


def polymarket_taker_rate(series: str) -> float:
    """Polymarket taker feeRate for `series` (see POLYMARKET_TAKER_RATE notes)."""
    low = series.lower()
    if "up-or-down" in low and not low.startswith("btc-"):
        return POLYMARKET_TAKER_RATE["crypto_other"]   # only BTC 5m/15m carry 0.05
    return POLYMARKET_TAKER_RATE.get(series_category("polymarket", series), 0.05)


def fee_usd(
    venue: str,
    series: str,
    price: float,
    contracts: float,
    execution: str = "taker",
    fee_mult: float = 1.0,
) -> float:
    """Trading fee in USD for one leg (entry or early exit) of `contracts` at `price`.

    `price` is the YES price in (0, 1); P * (1 - P) is symmetric between YES and NO.
    Settlement pays $0 fee (do not call this for expiry settlement).
    """
    if contracts <= 0.0 or price <= 0.0 or price >= 1.0 or fee_mult <= 0.0:
        return 0.0
    v = venue.lower()
    cat = series_category(v, series)
    ex = execution.lower()
    if ex not in ("taker", "maker"):
        raise ValueError(f"unknown execution mode {execution!r}; expected 'taker' or 'maker'")

    p_var = price * (1.0 - price)
    if v == "kalshi":
        if ex == "maker" and not kalshi_charges_maker_fee(series):
            return 0.0
        base_rate = KALSHI_TAKER_RATE if ex == "taker" else KALSHI_MAKER_RATE
        m = KALSHI_CATEGORY_MULTIPLIER.get(cat, 1.0) * fee_mult
        raw = m * base_rate * contracts * p_var
        return _ceil_cent(raw)
    if v == "polymarket":
        if ex == "maker":
            return 0.0
        rate = polymarket_taker_rate(series) * fee_mult
        return round(rate * contracts * p_var, 5)
    raise ValueError(f"unknown venue {venue!r}")


def fee_per_contract(
    venue: str,
    series: str,
    price: float,
    contracts: float = 100.0,
    execution: str = "taker",
    fee_mult: float = 1.0,
) -> float:
    """Effective fee per contract in USD for a reference order size."""
    if contracts <= 0.0:
        return 0.0
    return fee_usd(venue, series, price, contracts, execution=execution, fee_mult=fee_mult) / contracts


def default_half_spread(venue: str, series: str) -> float:
    """Fallback half-spread in dollars when a bar lacks quoted bid/ask."""
    v = venue.lower()
    cat = series_category(v, series)
    return 0.5 * DEFAULT_SPREAD[v].get(cat, 0.02)


def default_slippage(venue: str, execution: str = "taker") -> float:
    """Default per-leg execution slippage in dollars."""
    return DEFAULT_SLIPPAGE[venue.lower()][execution.lower()]


# --------------------------------------------------------------------------- #
# Execution pricing (bid/ask + slippage + optional volume impact)
# --------------------------------------------------------------------------- #

def clamp_price(p: float, eps: float = 0.01) -> float:
    """Keep an executable binary price strictly inside [0.01, 0.99] (1-cent grid)."""
    return min(1.0 - eps, max(eps, float(p)))


def snap_cent(p: float, side: int) -> float:
    """Snap a YES price conservatively to the 1-cent tick grid [0.01, 0.99].

    Buying YES (side=+1) rounds UP to the next cent; selling YES / buying NO
    (side=-1) rounds DOWN to the previous cent.
    """
    if side == 1:
        cents = math.ceil(float(p) * 100.0 - 1e-12)
    else:
        cents = math.floor(float(p) * 100.0 + 1e-12)
    return min(99, max(1, cents)) / 100.0


def snap_cent_strict(p: float, side: int) -> float | None:
    """Snap a YES price conservatively to [0.01, 0.99], returning None if unfillable.

    Unlike `snap_cent`, this NEVER clamps an empty book (`ask >= 1.0` when buying
    YES, or `bid <= 0.0` when buying NO) into a phantom 99c/1c fill.
    """
    if not math.isfinite(p):
        return None
    if side == 1:
        cents = math.ceil(float(p) * 100.0 - 1e-12)
        if cents >= 100 or cents < 1:
            return None
        return cents / 100.0
    cents = math.floor(float(p) * 100.0 + 1e-12)
    if cents <= 0 or cents > 99:
        return None
    return cents / 100.0


def entry_fill_price(
    side: int,
    mid: float,
    bid: float | None,
    ask: float | None,
    venue: str,
    series: str,
    execution: str = "taker",
    slippage: float | None = None,
    extra_cost: float = 0.0,
) -> tuple[float | None, float]:
    """Return `(yes_fill_price, half_spread_plus_slip)` for entering `side` (+1 YES, -1 NO).

    All executable fills are snapped conservatively to 1-cent ticks (`0.01..0.99`):
      - Buying YES (+1) as taker pays `ceil_cent(ask + slip + extra_cost)`
      - Buying NO  (-1) as taker sells YES at `floor_cent(bid - slip - extra_cost)`
      - Returns `(None, 0.0)` if the book is empty on our side (`ask >= 1.0` for
        +1 or `bid <= 0.0` for -1, or after adding slippage).
    """
    hs = default_half_spread(venue, series)
    has_b = bid is not None and math.isfinite(bid)
    has_a = ask is not None and math.isfinite(ask)
    b = float(bid) if has_b else clamp_price(mid - hs)
    a = float(ask) if has_a else clamp_price(mid + hs)
    if a < b:
        b, a = min(b, a), max(b, a)
    slip = default_slippage(venue, execution) if slippage is None else float(slippage)
    total_extra = max(0.0, slip) + max(0.0, float(extra_cost))

    if execution == "taker":
        if side == 1:
            if a >= 1.0 - 1e-9:
                return None, 0.0
            fill = snap_cent_strict(a + total_extra, 1)
            if fill is None:
                return None, 0.0
            cost_vs_mid = max(0.0, fill - mid)
        else:
            if b <= 1e-9:
                return None, 0.0
            fill = snap_cent_strict(b - total_extra, -1)
            if fill is None:
                return None, 0.0
            cost_vs_mid = max(0.0, mid - fill)
    else:  # maker
        if side == 1:
            fill = snap_cent_strict(b + total_extra, -1)
            if fill is None:
                return None, 0.0
            cost_vs_mid = fill - mid
        else:
            fill = snap_cent_strict(a - total_extra, 1)
            if fill is None:
                return None, 0.0
            cost_vs_mid = mid - fill
    return fill, cost_vs_mid


def exit_fill_price(
    side: int,
    mid: float,
    bid: float | None,
    ask: float | None,
    venue: str,
    series: str,
    execution: str = "taker",
    slippage: float | None = None,
    extra_cost: float = 0.0,
) -> tuple[float, float]:
    """Return `(yes_exit_price, half_spread_plus_slip)` for an EARLY exit of `side`."""
    # Exiting a +1 (long YES) position is selling YES (same direction as entering -1).
    return entry_fill_price(
        -side, mid, bid, ask, venue, series,
        execution=execution, slippage=slippage, extra_cost=extra_cost,
    )


#: Square-root impact coefficient in CENTS at 100% of the bar's traded volume.
#: There is no order-book depth in the data, so a taker sweeping `Q` contracts
#: against a bar that traded `V` is charged `IMPACT_CENTS * sqrt(Q / V)` cents
#: beyond top of book (2c at 100%, ~0.9c at 20%, ~0.3c at 2%).
DEFAULT_IMPACT_CENTS = 2.0


def volume_impact(contracts: float, bar_volume: float | None,
                  impact_cents: float = DEFAULT_IMPACT_CENTS) -> float:
    """Square-root market impact in dollars for a taker order of `contracts`."""
    if (impact_cents <= 0.0 or bar_volume is None or not math.isfinite(bar_volume)
            or bar_volume <= 0.0 or contracts <= 0.0):
        return 0.0
    return float(impact_cents) * math.sqrt(contracts / float(bar_volume)) / 100.0


def fit_contracts_to_cash(
    venue: str,
    series: str,
    side: int,
    yes_fill: float,
    contracts: float,
    available_cash: float,
    execution: str = "taker",
    fee_mult: float = 1.0,
) -> float:
    """Shrink `contracts` until collateral + exact entry fee fits `available_cash`."""
    col = collateral_per_contract(side, yes_fill)
    if col <= 0.0 or col >= 1.0:
        return 0.0
    prof = VENUES[venue.lower()]
    step, min_c = prof["contract_step"], prof["min_contracts"]
    c = math.floor(contracts / step + 1e-9) * step
    for _ in range(4):
        if c < min_c:
            return 0.0
        fee = fee_usd(venue, series, yes_fill, c, execution=execution, fee_mult=fee_mult)
        if c * col + fee <= available_cash + 1e-9:
            return round(c, 6)
        c = math.floor(max(0.0, available_cash - fee) / col / step) * step
    return round(c, 6) if c >= min_c else 0.0


# --------------------------------------------------------------------------- #
# Collateral & position sizing
# --------------------------------------------------------------------------- #

def collateral_per_contract(side: int, yes_fill: float) -> float:
    """Cash locked per contract at entry (binary contract, 100% collateralized)."""
    return yes_fill if side == 1 else (1.0 - yes_fill)


def bernoulli_std(yes_price: float) -> float:
    """Per-contract binary settlement standard deviation `sqrt(p * (1 - p))`."""
    p = min(0.99, max(0.01, float(yes_price)))
    return math.sqrt(p * (1.0 - p))


def size_contracts(
    venue: str,
    series: str,
    side: int,
    yes_fill: float,
    equity: float,
    available_cash: float,
    execution: str = "taker",
    sizing: str = "volume_vol",
    risk_fraction: float = 0.02,
    target_vol: float = 0.03,
    ref_volume: float = 100.0,
    volume_participation: float = 0.05,
    realized_vol_ratio: float = 1.0,
    fixed_contracts: float = 10.0,
    max_collateral_frac: float = 0.25,
    p_fair: float | None = None,
    kelly_fraction: float = 0.25,
    bar_volume: float | None = None,
    max_volume_frac: float = 0.20,
    fee_mult: float = 1.0,
) -> float:
    """Compute contract quantity respecting volatility target, volume liquidity, and collateral.

    Sizing modes:
      - `vol_target`: targets constant per-trade std-dev `target_vol * equity`
        using binary contract std `sqrt(p*(1-p))`, throttled by `realized_vol_ratio`.
      - `volume_vol`: volatility-targeted base size scaled by live liquidity
        `clip(sqrt(bar_volume / ref_volume), 0.25, 1.5)` and capped by `max_volume_frac`.
      - `volume`: direct volume-participation sizer (`bar_volume * volume_participation`),
        bounded by `max_collateral_frac` and available cash.
      - `risk_frac`: fixed fraction of equity as max loss (`risk_fraction * equity / unit_cash`).
      - `kelly`: fractional Kelly when strategy supplies `p_fair`.
      - `fixed_contracts`: constant contract count.
    """
    if equity <= 0.0 or available_cash <= 0.0:
        return 0.0
    col = collateral_per_contract(side, yes_fill)
    if col <= 0.0 or col >= 1.0:
        return 0.0

    # Approximate fee per contract for budget sizing
    est_fee = fee_per_contract(venue, series, yes_fill, contracts=100.0,
                               execution=execution, fee_mult=fee_mult)
    unit_cash = col + est_fee
    if unit_cash <= 0.0:
        return 0.0

    has_vol = bar_volume is not None and math.isfinite(bar_volume)
    # Reject 0-volume bars when volume is tracked
    if max_volume_frac is not None and max_volume_frac > 0.0 and has_vol and bar_volume <= 0.0:
        return 0.0

    # Portfolio realized-vol throttle: never scale UP past 1.25x, scale DOWN smoothly in high vol
    vol_throttle = 1.0 / max(0.8, min(3.0, float(realized_vol_ratio)))

    if sizing == "fixed_contracts":
        raw_c = float(fixed_contracts)
    elif sizing == "vol_target":
        sigma_c = bernoulli_std(yes_fill)
        raw_c = (equity * float(target_vol) * vol_throttle) / sigma_c
    elif sizing == "volume_vol":
        sigma_c = bernoulli_std(yes_fill)
        base_c = (equity * float(target_vol) * vol_throttle) / sigma_c
        if has_vol and ref_volume > 0.0:
            liq_scale = min(1.5, max(0.25, math.sqrt(float(bar_volume) / float(ref_volume))))
        else:
            liq_scale = 1.0
        raw_c = base_c * liq_scale
    elif sizing == "volume":
        if has_vol:
            raw_c = float(bar_volume) * float(volume_participation)
        else:
            raw_c = (equity * float(target_vol)) / bernoulli_std(yes_fill)
    elif sizing == "kelly":
        if p_fair is None or not (0.0 < p_fair < 1.0):
            return 0.0
        p_win = p_fair if side == 1 else (1.0 - p_fair)
        if unit_cash >= 1.0:
            return 0.0
        b = (1.0 - unit_cash) / unit_cash
        f_star = (p_win * (b + 1.0) - 1.0) / b
        if f_star <= 0.0:
            return 0.0
        budget = equity * min(max_collateral_frac, f_star * kelly_fraction)
        raw_c = budget / unit_cash
    else:  # "risk_frac"
        budget = equity * min(risk_fraction, max_collateral_frac)
        raw_c = budget / unit_cash

    # Cap by max_collateral_frac of equity and available cash
    max_cash = min(available_cash, equity * max_collateral_frac)
    raw_c = min(raw_c, max_cash / unit_cash)

    # Hard liquidity participation cap against bar volume
    if max_volume_frac is not None and max_volume_frac > 0.0 and has_vol:
        raw_c = min(raw_c, float(bar_volume) * max_volume_frac)

    prof = VENUES[venue.lower()]
    step = prof["contract_step"]
    min_c = prof["min_contracts"]
    contracts = math.floor(raw_c / step) * step
    if contracts < min_c:
        return 0.0

    # Final exact fee check against available cash
    exact_fee = fee_usd(venue, series, yes_fill, contracts, execution=execution, fee_mult=fee_mult)
    if contracts * col + exact_fee > available_cash:
        contracts = math.floor((available_cash - exact_fee) / col / step) * step
        if contracts < min_c:
            return 0.0
    return round(contracts, 6)


# --------------------------------------------------------------------------- #
# Trade settlement
# --------------------------------------------------------------------------- #

def settle_pm_trade(
    venue: str,
    series: str,
    side: int,
    contracts: float,
    entry_mid: float,
    entry_fill: float,
    exit_mid: float,
    exit_fill: float,
    held_to_expiry: bool,
    execution: str = "taker",
    exit_execution: str | None = None,
    fee_mult: float = 1.0,
) -> dict:
    """Settle a closed or expired binary contract trade.

    When `held_to_expiry=True`, `exit_mid` and `exit_fill` are the binary
    settlement value in YES terms (`1.0` if YES won, `0.0` if NO won) and
    no exit fee or exit spread is charged.
    """
    col = contracts * collateral_per_contract(side, entry_fill)
    entry_fee = fee_usd(venue, series, entry_fill, contracts,
                        execution=execution, fee_mult=fee_mult)
    if held_to_expiry:
        exit_fee = 0.0
        # Mid-to-settlement gross vs actual fill-to-settlement
        gross_mid_usd = side * (exit_mid - entry_mid) * contracts
        spread_slip_usd = side * (entry_fill - entry_mid) * contracts
    else:
        ex_mode = exit_execution or execution
        exit_fee = fee_usd(venue, series, exit_fill, contracts,
                           execution=ex_mode, fee_mult=fee_mult)
        gross_mid_usd = side * (exit_mid - entry_mid) * contracts
        spread_slip_usd = (side * (entry_fill - entry_mid)
                           + side * (exit_mid - exit_fill)) * contracts

    gross_fill_usd = side * (exit_fill - entry_fill) * contracts
    total_fee = entry_fee + exit_fee
    net_usd = gross_fill_usd - total_fee
    cash_risked = col + entry_fee
    roi = net_usd / cash_risked if cash_risked > 0.0 else 0.0

    return {
        "contracts": contracts,
        "collateral_usd": col,
        "cash_risked_usd": cash_risked,
        "gross_mid_usd": gross_mid_usd,
        "gross_fill_usd": gross_fill_usd,
        "spread_slip_usd": spread_slip_usd,
        "entry_fee_usd": entry_fee,
        "exit_fee_usd": exit_fee,
        "total_fee_usd": total_fee,
        "net_usd": net_usd,
        "roi": roi,
        "held_to_expiry": held_to_expiry,
    }


def cost_table(venue: str, series: str | None = None, contracts: float = 100.0) -> list[dict]:
    """Summary of taker/maker fees and default spread across prices 0.05..0.95."""
    v = venue.lower()
    s = series or ("KXBTC15M" if v == "kalshi" else "btc-up-or-down-5m")
    rows = []
    hs = default_half_spread(v, s)
    slip = default_slippage(v, "taker")
    for p in (0.05, 0.10, 0.20, 0.30, 0.40, 0.50, 0.60, 0.70, 0.80, 0.90, 0.95):
        tf = fee_usd(v, s, p, contracts, "taker")
        mf = fee_usd(v, s, p, contracts, "maker")
        rows.append({
            "price": p,
            "contracts": contracts,
            "taker_fee_usd": tf,
            "taker_fee_cents": 100.0 * tf / contracts,
            "maker_fee_usd": mf,
            "maker_fee_cents": 100.0 * mf / contracts,
            "half_spread_cents": 100.0 * hs,
            "slippage_cents": 100.0 * slip,
            "total_entry_taker_cents": 100.0 * (tf / contracts + hs + slip),
        })
    return rows
