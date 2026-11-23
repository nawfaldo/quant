"""Brokers: who prices the run (Exness, FundedNext, The5ers) and what a trade costs.

Cost functions take a symbol's resolved spec (`cfd_context.INSTRUMENTS[symbol]`).
"""
import json
import os
import statistics
import sys
import time
from datetime import datetime, timezone
import datetime as dt
import numpy as np


#: The specs JSONs stay where the research files keep them: sandbox/results.
RESULTS = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       "..", "sandbox", "results")


#: Everything that differs between the brokers this study can price.
#:
#: COMMISSION, per asset class (`CLASS`), charged ONCE per trade -- both brokers
#: bill at the open and nothing at the close. `("usd_per_lot", x)` is x USD per
#: lot; `("notional_pct", x)` is x percent of lots * contract * open price.
#: Exness Pro: none, measured (see THE COST MODEL below). FundedNext: from its
#: help centre, read 2026-09-24 -- forex $7 per lot, commodities 0.0016%,
#: crypto 0.04%, stocks 0.004%, indices free, "charged only at trade opening".
#: FundedNext names metals as commodities; the oils are ASSUMED to be too, which
#: the help centre does not spell out.
#:
#: `tick_clock` is what a terminal tick's `time` means: `utc` on Exness,
#: FundedNext server time (New York + 7h) on FundedNext.
BROKERS = {
    "exness": {
        "account": "Exness Pro 416209807",
        "balance": 1000,
        "folds": {"A": ("2020-2023", "2025-01-01"), "B": ("2020-2024", "2026-01-01"),
                  "C": ("2020-2025", None)},
        #: Simple split (`cfd_engine simplesplit`): (in-sample years, out-of-sample
        #: end or None = today), out of sample from the 1 January after.
        "simple_split": ("2020-2025", None),
        "terminal": r"C:\Program Files\MetaTrader 5 EXNESS\terminal64.exe",
        "spec_path": os.path.join(RESULTS, "exness_pro_specs.json"),
        "table_prefix": "exness_",
        "tick_clock": "utc",
        "commission": {},
        "cost_model": "spread only; commission measured at 0.0000",
    },
    "fundednext": {
        "account": "FundedNext 35018676 (FundedNext-Server 3)",
        "balance": 6000,
        #: Walk-forward folds: fold -> (in-sample years, out-of-sample end or
        #: None = today). Out of sample starts the 1 January after in-sample.
        "folds": {"A": ("2024", "2026-01-01"), "B": ("2024-2025", None)},
        #: Simple split (`cfd_engine simplesplit`): in sample 2024-2025, out of
        #: sample 2026 to today (the FundedNext years, user 2026-11-07/11-16).
        "simple_split": ("2024-2025", None),
        "terminal": r"C:\Program Files\FundedNext MT5 Terminal\terminal64.exe",
        "spec_path": os.path.join(RESULTS, "fundednext_specs.json"),
        "table_prefix": "fundednext_",
        "tick_clock": "ny_plus_7",
        "commission": {"forex": ("usd_per_lot", 3.0),
                       "commodity": ("usd_per_lot", 3.0),
                       "crypto": ("notional_pct", 0.04),
                       "stock": ("notional_pct", 0.004)},
        "cost_model": "spread + commission once per trade: forex and commodities "
                      "$3/lot (measured on demo 2026-10-14, billed at the close), "
                      "crypto 0.04%, stocks 0.004% of notional (help centre, "
                      "unmeasured), indices 0",
    },
    #: The5ers High Stakes, FivePercentOnline-Real (account 26823080, $5K step 1,
    #: 1:100), probed 2026-11-07. See THE5ERS below for what each field rests on.
    "the5ers": {
        "account": "The5ers High Stakes 26823080 (FivePercentOnline-Real)",
        "balance": 5000,
        #: Anchored walk-forward, one out-of-sample year per fold (2023..2026).
        "folds": {"A": ("2020-2022", "2024-01-01"), "B": ("2020-2023", "2025-01-01"),
                  "C": ("2020-2024", "2026-01-01"), "D": ("2020-2025", None)},
        #: Simple split: the FundedNext years (user 2026-11-07: "the simple split
        #: one"), in sample 2024-2025, out of sample 2026.
        "simple_split": ("2024-2025", None),
        "terminal": r"C:\Program Files\Five Percent Online MetaTrader 5\terminal64.exe",
        "spec_path": os.path.join(RESULTS, "the5ers_specs.json"),
        "table_prefix": "the5ers_",
        "tick_clock": "ny_plus_7",
        #: UNMEASURED -- no trade on the account yet. Forex $4 per lot round
        #: turn (Propvator / cTrader listing, consistent across sources);
        #: indices 0; metals 0.0008% of notional (cTrader listing; other
        #: reviews say 0.0001-0.002%). Oil and crypto are "percentage based"
        #: with no published figure, so oil is ASSUMED to pay the metals rate.
        #: Replace with `deals` off the first closed trades.
        "commission": {"forex": ("usd_per_lot", 4.0),
                       "commodity": ("notional_pct", 0.0008),
                       "crypto": ("notional_pct", 0.04)},
        "cost_model": "spread + commission once per trade: forex $4/lot round "
                      "turn, metals/oil 0.0008% of notional, indices 0 "
                      "(published figures, unmeasured)",
        #: EURUSD / GBPUSD / USDJPY quote bid == ask most of the day (ticks
        #: 2026-11-06 08:00-12:00 NY: p10/median/p90 all 0.0 points), so a
        #: zero in the M1 `spread` column is a real quote here, not a hole.
        "zero_spread_quotes": True,
        #: Effective leverage per asset class, MEASURED 2026-11-07 with
        #: `order_calc_margin` on 0.01 lot: FX 1:100 (EURUSD $11.14 on $1,114),
        #: metals 1:25 (XAUUSD $162.68 on $4,067), indices ~1:25 (NAS100,
        #: SP500, US30, DAX40, UK100, F40EUR, ESXEUR, ASXAUD, HSIHKD), oil 1:5
        #: (XTIUSD $18.18 on $90.89). All looser than the 4x self-imposed cap.
        #: Keyed by asset class, or by study symbol where one differs from its
        #: class (the oils are `commodity` but 1:5).
        #: Crypto 1:2, all eight MEASURED 2026-11-07 with `order_check` on the
        #: minimum lot (server-accepted, retcode 0): BTCUSD $379 on $758,
        #: ETHUSD $11.21, SOLUSD $44.97, LTCUSD $26.18, XRPUSD $0.58 -- each
        #: half the notional.
        "leverage": {"forex": 100, "commodity": 25, "index": 25,
                     "ukoil": 5, "usoil": 5, "crypto": 2},
        #: The M1 `spread` column is the MINUTE'S MINIMUM tick spread on this
        #: server (tick-min minus M1 = 0 on all 12 symbols checked), not the
        #: median as on Exness ([[exness-1m-spread-column-is-the-tick-median]]).
        #: Points added to it to reach the tick median: median over every
        #: minute of 2026-11-02..06 (server) of tick-median minus M1, all 44
        #: research symbols; absent symbols measured 0.
        #: `fill_models.the5ers.measure_m1_spread_lift` re-reads it.
        "m1_spread_lift_points": {"cadjpy": 1.0, "dax40": 1.0, "eurjpy": 1.0,
                                  "eurnzd": 1.0, "gbpjpy": 1.0, "nas100": 1.0,
                                  "xagusd": 2.0, "xaueur": 1.0, "xauusd": 1.0,
                                  "xbrusd": 1.0, "xpdusd": 60.0, "xptusd": 23.0,
                                  "xtiusd": 1.0,
                                  # crypto, same week, same method
                                  "btcusd": 43.0, "btceur": 293.0, "ltcusd": 430.0,
                                  "xrpusd": 12.0, "dogusd": 1.0},
    },
}

#: Brokers whose day ends in a broker-side break around 17:00 New York (no
#: quotes or no orders), so a session ending at the rollover is flattened on
#: the clock just before it (`FLATTEN_LEAD_SECONDS`).
PROP_FIRMS = ("fundednext", "the5ers")


def _argv_option(flag):
    """`flag X` from the command line, so a switch is right at import."""
    if flag in sys.argv:
        position = sys.argv.index(flag)
        if position + 1 < len(sys.argv):
            return sys.argv[position + 1]
    for token in sys.argv:
        if token.startswith(flag + "="):
            return token.split("=", 1)[1]
    return None


def _argv_broker():
    """`--broker X` from the command line, so the profile is right at import."""
    return _argv_option("--broker")


#: Which broker this process prices. Read from the environment first so a
#: spawned worker inherits its parent's choice.
BROKER = os.environ.get("CFD_BROKER") or _argv_broker() or "exness"
if BROKER not in BROKERS:
    raise SystemExit(f"unknown broker {BROKER!r}; known: {sorted(BROKERS)}")
PROFILE = BROKERS[BROKER]
#: A cost model from outside this file (`new_cfd_families.COST_MODELS`), as JSON, so a
#: spawned worker inherits it from the environment like `CFD_BROKER`.
if os.environ.get("CFD_COMMISSION"):
    PROFILE = dict(PROFILE, commission={
        k: tuple(v) for k, v in json.loads(os.environ["CFD_COMMISSION"]).items()})

#: Execution allowance on top of the quoted spread, in bp, charged once at entry
#: with it. The BTCUSD probe filled 0.31 better than the ask going in and 0.59
#: better than the bid coming out, so this is a conservative allowance rather
#: than an observation. It is swept, so its influence is always visible.
SLIPPAGE_BP = 0.2


# --------------------------------------------------------------------------- #
# cost
# --------------------------------------------------------------------------- #

def commission_rule(spec):
    """`(kind, value)` for `symbol` at this broker, or None when it is free."""
    return PROFILE["commission"].get(spec.get("asset_class", "other"))


def commission_price(spec, entry):
    """The broker's commission for one trade, in PRICE units per lot.

    Charged once -- both brokers bill at the open only -- and in price units so
    it rides the same `lots * multiplier` the gross move does. A dollar amount
    per lot divides by `multiplier`, which is already USD per unit of price per
    lot; a percentage of notional is that percentage of the entry price.
    Exness Pro has no rule and returns 0, so its results are unchanged.
    """
    rule = commission_rule(spec)
    if not rule:
        return 0.0
    kind, value = rule
    if kind == "usd_per_lot":
        multiplier = spec["multiplier"]
        return value / multiplier if multiplier else 0.0
    if kind == "notional_pct":
        return entry * value / 100.0
    raise SystemExit(f"{spec['symbol']}: unknown commission kind {kind!r}")


def commission_bp(spec, price=None):
    """`commission_price` in basis points of notional, at `price`.

    For REPORTING only -- a dollar-per-lot charge is a different number of basis
    points at every price, so the engine charges `commission_price` and this is
    the figure at the snapshot's reference price.
    """
    price = price or spec.get("reference_price") or 0.0
    return 1e4 * commission_price(spec, price) / price if price else 0.0


def cost_bp(spec, spread_bp=None):
    """Everything charged, once at entry, in basis points of notional.

    The quoted spread, a slippage allowance and the broker's commission
    (`commission_bp`, zero on Exness Pro -- measured, see the module docstring).
    Basis points because that is the only unit that compares a $2.83 gas
    contract with a $30,000 index without ranking them by price level.
    """
    spread = (spec["spread_bp"] if spread_bp is None else spread_bp)
    return (spread or 0.0) + SLIPPAGE_BP + commission_bp(spec)


def cost_price(spec, entry, spread_bp=None):
    """Everything charged at entry, in price units at this entry price."""
    spread = (spec["spread_bp"] if spread_bp is None else spread_bp)
    return (entry * ((spread or 0.0) + SLIPPAGE_BP) / 1e4
            + commission_price(spec, entry))


def financing_price(spec, side):
    """Overnight financing for one night, per lot, in PRICE units. Always >= 0.

    THE SECOND COST LEG, AND FOR A MULTI-DAY FAMILY IT IS THE LARGER ONE. Until
    this existed the study charged the spread once at entry and nothing else, so
    a position held sixty days was priced exactly like a thirty-minute scalp.
    Measured on this account 2026-08-22, per night against the quoted spread:

        de40    1.838 bp/night against a 0.189 bp spread     9.7x, per night
        nq      1.949 bp/night against 0.299 bp              6.5x
        es      1.851 bp/night against 0.463 bp              4.0x
        orcl    5.043 bp/night short, against 14.019 bp      0.4x

    At `days_60` that is 127-424 bp of cost the study was not charging, which is
    larger than almost any edge it has ever found -- so the `horizon` group could
    not have been read honestly without it.

    UNITS FALL OUT FOR FREE. `swap_mode == 1` is SYMBOL_SWAP_MODE_POINTS, so the
    charge is points per lot per night and `points * point` is a price distance,
    exactly like `cost_price`. The engine then multiplies by lots and
    `multiplier` the same way it does for the gross move, and no basis-point
    round trip is involved.

    A POSITIVE SWAP IS TREATED AS ZERO. Every reading on this account is
    negative or zero -- the broker's markup exceeds the rate differential on
    every symbol and both sides -- but a credit is not something to bank in a
    backtest, because it is the first number a broker changes.

    Returns 0.0 for any symbol whose `swap_mode` is not points, which is a
    refusal to guess rather than a claim that financing is free; `report_cost`
    prints the mode so a symbol that starts quoting in percent is visible.
    """
    mode = spec.get("swap_mode")
    rate = spec.get("swap_long") if side == 1 else spec.get("swap_short")
    if mode == 1:                     # SYMBOL_SWAP_MODE_POINTS
        return abs(min(0.0, rate or 0.0)) * spec["point"]
    if mode == 4:
        # SYMBOL_SWAP_MODE_CURRENCY_DEPOSIT: the rate is ACCOUNT currency (USD)
        # per lot per night -- The5ers' crypto (BTCUSD -68.8, ETHUSD -4.1,
        # read 2026-11-07). Dividing by `multiplier` (USD per unit of price per
        # lot) turns it into a price distance like every other cost leg.
        # UNVERIFIED against a held position's deal history.
        multiplier = spec.get("multiplier") or 0.0
        return abs(min(0.0, rate or 0.0)) / multiplier if multiplier else 0.0
    return 0.0


def financing_nights(entry_ts, exit_ts):
    """Calendar nights a position spanned -- date boundaries crossed.

    COUNTING CALENDAR NIGHTS IS THE TRIPLE-SWAP RULE, NOT AN APPROXIMATION OF IT.
    A broker charges one swap per trading night and three on one weekday
    (`swap_rollover3days`) to cover Saturday and Sunday. Over a full week that is
    3 + 1 + 1 + 1 + 1 = 7 charges, and a week has 7 calendar nights. The two
    conventions agree exactly, so counting date boundaries gets the weekend right
    by construction and needs no weekday table -- which is why the rollover day
    is recorded in the spec and never read.
    """
    return max(0, exit_ts // 86_400 - entry_ts // 86_400)


#: New York wall-clock minute of the daily swap rollover. Exness, like most
#: brokers, rolls at 17:00 New York (21:00 or 22:00 GMT with DST). ASSUMED, not
#: yet measured on this account: no position here has been held through enough
#: rollovers to read the time off the deal history.
ROLLOVER_MINUTE = 17 * 60


def rollover_charges(spec, entry_ts, exit_ts):
    """Swap charges a position incurs between two bar stamps, in nights.

    THE BROKER'S RULE, WHERE `financing_nights` COUNTS CALENDAR DATES. Over a
    whole week the two agree (7), but not per trade: a Thursday-to-Monday FX
    hold pays 2 rollovers, not 4 calendar nights, and a Tuesday-to-Thursday one
    pays 1 + 3 = 4, not 2. A `multiday` family's entries cluster by weekday
    often enough for that to matter, so it is billed this way; every older
    family keeps `financing_nights` and its sealed numbers.

    One charge at each 17:00 New York rollover the position is open through,
    tripled on `swap_rollover3days` (MT5 numbering, 0 = Sunday) and zero on a
    Saturday or Sunday rollover -- except on a 365-day market, where the broker
    charges every night and there is no triple. Read on the REAL clock: the
    shifted Asian markets have their stamps moved back first
    ([[shifted-markets-need-the-shifted-clock-everywhere]]).
    """
    shift = (spec.get("shift_hours") or 0) * 3_600
    start, end = entry_ts - shift, exit_ts - shift
    offset = ROLLOVER_MINUTE * 60
    first = (start - offset) // 86_400 + 1
    last = (end - offset) // 86_400
    if last < first:
        return 0
    if spec.get("calendar", 252.0) >= 365.0:
        return last - first + 1
    triple = spec.get("swap_rollover3days")
    triple = 2 if triple is None else (int(triple) - 1) % 7   # Python weekday
    total = 0
    for day in range(first, last + 1):
        weekday = (day + 3) % 7                               # 1970-01-01 = Thu
        if weekday >= 5:
            continue
        total += 3 if weekday == triple else 1
    return total
SPEC_PATH = PROFILE["spec_path"]

#: Broker symbol where it differs from the Parquet table name.
#: `es` has no Exness symbol at all -- the account quotes the S&P as the US500
#: cash CFD, not the future. Pricing es_1m bars off US500's spread assumes the
#: two cost the same to trade, which is the closest available approximation and
#: not a measurement.
BROKER_ALIAS = {"de40": "DE30", "btc": "BTCUSD", "nq": "USTEC", "es": "US500"}
#: FundedNext's names where they differ from `symbol.upper()`. Probed 2026-09-24
#: from `symbols_get`: it quotes no crypto, no XAL/XNI and no gold crosses, and
#: its index and oil names follow neither the repository nor Exness.
FUNDEDNEXT_ALIAS = {"ustec": "NDX100", "nq": "NDX100", "es": "SPX500",
                    "us500": "SPX500", "de40": "GER30", "fr40": "FRA40",
                    "stoxx50": "EUSTX50", "ukoil": "UKOUSD", "usoil": "USOUSD",
                    #: `vix` is already a block name in `periods`.
                    "vixcfd": "VIX"}
#: The5ers' names where they differ from `symbol.upper()`. Probed 2026-11-07
#: from `symbols_get` on FivePercentOnline-Real (64 symbols); the same map as
#: `tools/exness_import_1m.THE5ERS`. No NTH25 / SWI20 / US2000 / VIX.
THE5ERS_ALIAS = {"ustec": "NAS100", "nq": "NAS100", "us500": "SP500",
                 "es": "SP500", "de40": "DAX40", "fr40": "F40EUR",
                 "stoxx50": "ESXEUR", "aus200": "ASXAUD", "hk50": "HSIHKD",
                 "jp225": "JPN225", "ukoil": "XBRUSD", "usoil": "XTIUSD",
                 "btc": "BTCUSD", "dogeusd": "DOGUSD"}


def _symbols():
    """`cfd_symbol_window_tf`, imported at call time (it imports this module)."""
    from new_sandbox import cfd_symbol_window_tf  # noqa: PLC0415
    return cfd_symbol_window_tf


# --------------------------------------------------------------------------- #
# terminal: contract specs and spreads
# --------------------------------------------------------------------------- #

def _mt5():
    """The MetaTrader5 module, connected, or a clear failure.

    Imported lazily so that selection and validation runs -- which read only the
    sealed spec snapshot -- work on a machine with no terminal attached.
    """
    try:
        import MetaTrader5 as mt5
    except ImportError as error:            # pragma: no cover - environment
        raise SystemExit("MetaTrader5 is not installed; run `specs` on the "
                         "machine running the terminal") from error
    # THE BROKER'S OWN TERMINAL, BY PATH. With two terminals open a bare
    # `initialize()` attaches to whichever one MetaTrader picks, so a FundedNext
    # spec read could silently come back from Exness. A machine without the
    # installed path falls back to the bare call.
    terminal = PROFILE["terminal"]
    started = (mt5.initialize(path=terminal) if os.path.exists(terminal)
               else mt5.initialize())
    if not started:
        raise SystemExit(f"cannot reach the {BROKER} MT5 terminal: "
                         f"{mt5.last_error()}")
    return mt5


def broker_symbol(symbol):
    if BROKER == "fundednext":
        return FUNDEDNEXT_ALIAS.get(symbol, symbol.upper())
    if BROKER == "the5ers":
        return THE5ERS_ALIAS.get(symbol, symbol.upper())
    return BROKER_ALIAS.get(symbol, symbol.upper())


def read_specs(symbols=None, path=SPEC_PATH):
    """Contract metadata and a spot spread per symbol, straight off the terminal.

    `multiplier` is ACCOUNT currency -- USD on this account -- per unit of price
    per lot, i.e. `tick_value / tick_size`; it is what turns a price move into
    money. MT5 reports `trade_tick_value` already converted into the account
    currency, so `multiplier` needs no FX conversion and must never be multiplied
    by `fx_to_usd`: doing so converts twice and is a 159x error on a JPY cross.
    Verify against `contract_size * tick_size`, which is the tick in
    `currency_profit`: for XAUAUD that is 0.1 AUD while `tick_value` stores
    0.070841, the USD figure.

    `fx_to_usd` is still needed where a value really is in the profit currency --
    `quantity` uses it on `price * contract_size` to get notional in USD.

    The spread is tagged `session` or `weekend_close` from the age of the tick
    that produced it. A quote that has not moved for hours is the last one before
    the close, and for the index CFDs that is several times the tradeable spread.
    """
    if symbols is None:
        symbols = _symbols().UNIVERSE
    mt5 = _mt5()
    account = mt5.account_info()
    now = int(time.time())
    for symbol in symbols:
        mt5.symbol_select(broker_symbol(symbol), True)
    time.sleep(2)               # let the server push a first tick for each

    out = {}
    for symbol in symbols:
        name = broker_symbol(symbol)
        info = mt5.symbol_info(name)
        if info is None:
            out[symbol] = {"broker": name, "error": "not quoted on this account"}
            continue
        tick = mt5.symbol_info_tick(name)
        bid, ask = (tick.bid, tick.ask) if tick else (0.0, 0.0)
        mid = (bid + ask) / 2.0 if bid and ask else 0.0
        age = now - tick.time if tick and tick.time else None
        multiplier = (info.trade_tick_value / info.trade_tick_size
                      if info.trade_tick_size else 0.0)
        # A PROFIT-CURRENCY == ACCOUNT-CURRENCY symbol moves `contract_size`
        # dollars per unit of price per lot, by definition. The5ers' LTCUSD /
        # XRPUSD / DOGUSD reported tick_value 1e-08 on tick_size 1e-05 with
        # the market shut (2026-11-07) -- 1000x short -- which would have
        # sized and booked them 1000x wrong. The contract wins, and the
        # disagreement is recorded rather than silently replaced.
        suspect = None
        if (BROKER == "the5ers" and info.currency_profit == account.currency
                and info.trade_contract_size
                and abs(multiplier / info.trade_contract_size - 1.0) > 0.01):
            suspect = multiplier
            multiplier = info.trade_contract_size
        out[symbol] = {
            "broker": name,
            "digits": info.digits,
            "point": info.point,
            "tick_size": info.trade_tick_size,
            "tick_value": info.trade_tick_value,
            "multiplier": multiplier,
            "multiplier_reported": suspect,
            "contract_size": info.trade_contract_size,
            "volume_min": info.volume_min,
            "volume_step": info.volume_step,
            "volume_max": info.volume_max,
            "currency_profit": info.currency_profit,
            #: OVERNIGHT FINANCING, WHICH THE STUDY IGNORED ENTIRELY UNTIL THE
            #: FOURTH WAVE. `swap_mode` 1 is SYMBOL_SWAP_MODE_POINTS, which is
            #: what this account uses on every symbol: the charge is a number of
            #: POINTS per lot per night, so `swap_long * point` is a price
            #: distance and slots into the engine beside `cost_price` with no
            #: unit conversion at all.
            #:
            #: `swap_rollover3days` is the weekday charged triple. It is
            #: recorded and deliberately NOT used -- see `financing_price`.
            "swap_mode": info.swap_mode,
            "swap_long": info.swap_long,
            "swap_short": info.swap_short,
            "swap_rollover3days": info.swap_rollover3days,
            "price": mid,
            "spread_bp": round(1e4 * (ask - bid) / mid, 4) if mid else None,
            "spread_price": round(ask - bid, 10) if mid else None,
            "tick_age_s": age,
            "quoted_at": ("session" if age is not None and age < 900
                          else "weekend_close"),
        }
    #: Merged into whatever is already on disk rather than replacing it, so
    #: reading one symbol during its session does not discard the other
    #: twenty-four -- which would silently throw away every in-session spread
    #: sampled on an earlier day.
    existing = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as handle:
            existing = json.load(handle)
    symbols = dict(existing.get("symbols") or {})
    symbols.update(out)
    rates = dict(existing.get("fx_to_usd") or {})
    rates.update(_read_fx(mt5, out))
    return {
        "read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "account": {"login": account.login, "name": account.name,
                    "server": account.server, "currency": account.currency,
                    "balance": account.balance},
        "cost_model": PROFILE["cost_model"],
        "fx_to_usd": rates,
        "symbols": symbols,
    }


def _read_fx(mt5, specs):
    """USD per unit of every profit currency the universe quotes in.

    A snapshot, not a series. The rate cancels between risk sizing and P&L --
    both scale with it -- and survives only in lot rounding and the margin
    ceiling, which is why one reading is enough and why a cross's `multiplier`
    is a convenience rather than a constant.
    """
    wanted = {row.get("currency_profit") for row in specs.values()}
    rates = {"USD": 1.0}
    for currency in sorted(c for c in wanted if c and c != "USD"):
        for name, invert in ((f"{currency}USD", False), (f"USD{currency}", True)):
            mt5.symbol_select(name, True)
            tick = mt5.symbol_info_tick(name)
            # A symbol selected a moment ago has no tick yet; FundedNext's
            # USDHKD came back empty on the first read and HKD went unpriced.
            for _ in range(3):
                if tick and tick.bid:
                    break
                time.sleep(1)
                tick = mt5.symbol_info_tick(name)
            if tick and tick.bid:
                rates[currency] = 1.0 / tick.bid if invert else tick.bid
                break
        else:
            rates[currency] = None
    return rates


def read_swaps(symbols=None, path=SPEC_PATH):
    """Merge ONLY the financing fields into the snapshot on disk.

    SEPARATE FROM `read_specs` BECAUSE `read_specs` IS DESTRUCTIVE OUT OF HOURS.
    It replaces each symbol's whole entry, including the spread and its
    `quoted_at` tag -- so running it on a Saturday to pick up a swap number
    would overwrite twenty-five in-session spreads with weekend quotes, and
    `resolve` would then refuse every symbol until they were all re-sampled.
    Swaps are contract terms rather than quotes: they do not go stale over a
    weekend, so they can be read at any time and merged on their own.

    Returns `(snapshot, missing)` where `missing` names symbols the terminal
    would not quote.
    """
    if symbols is None:
        symbols = _symbols().UNIVERSE
    mt5 = _mt5()
    snapshot = load_specs()
    symbols_out = dict(snapshot.get("symbols") or {})
    missing = []
    for symbol in symbols:
        name = broker_symbol(symbol)
        mt5.symbol_select(name, True)
        info = mt5.symbol_info(name)
        entry = symbols_out.get(symbol)
        if info is None or entry is None or "error" in entry:
            missing.append(symbol)
            continue
        entry.update({
            "swap_mode": info.swap_mode,
            "swap_long": info.swap_long,
            "swap_short": info.swap_short,
            "swap_rollover3days": info.swap_rollover3days,
            # `point` was never carried before and `financing_price` needs it to
            # turn a points quote into a price distance.
            "point": info.point,
        })
        symbols_out[symbol] = entry
    snapshot["symbols"] = symbols_out
    snapshot["swaps_read_at"] = datetime.now(timezone.utc).isoformat(
        timespec="seconds")
    return snapshot, missing


def save_specs(snapshot, path=SPEC_PATH):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(snapshot, handle, indent=2, sort_keys=True)
        handle.write("\n")
    return path


_SPECS = None


def load_specs(path=SPEC_PATH):
    """The sealed snapshot, read once per process."""
    global _SPECS
    if _SPECS is None:
        if not os.path.exists(path):
            raise SystemExit(
                f"no spec snapshot at {path}; run `specs` against the terminal "
                "before selecting")
        with open(path, encoding="utf-8") as handle:
            _SPECS = json.load(handle)
    return _SPECS


def tick_spreads(symbols, days=7.0, path=SPEC_PATH, quiet=False):
    """Median in-session spread per symbol, from the terminal's TICK HISTORY.

    This replaces both `spreads` (polls live ticks, useless when the market is
    shut) and `watch` (blocks for hours waiting for one to open).
    `copy_ticks_range` serves stored bid/ask on a Sunday, so the study can be
    priced correctly at any time
    ([[mt5-tick-history-gives-spreads-without-waiting]]).

    It is also a better measurement than either. A live poll samples whatever
    ten minutes happened to be running; this spans days and is restricted to the
    hours the strategy actually trades, which matters because an overnight quote
    on a CFD is several times the in-session one and would drag the median the
    same way the weekend reading did.

    TIMEZONES. `tick.time` is a UTC epoch on this server -- verified against
    `time.time()`, which agreed to within seconds. `SESSION` is in New York
    wall-clock minutes, and `SHIFT_HOURS` is added the same way `all_bars` adds
    it, so a tick is tested against exactly the window `in_session` would use.
    DST is handled by `zoneinfo` rather than a fixed offset, because a window
    sampled across a transition would otherwise move by an hour.
    """
    from zoneinfo import ZoneInfo

    mt5 = _mt5()
    new_york = ZoneInfo("America/New_York")
    stop = datetime.now(timezone.utc)
    start = stop - __import__("datetime").timedelta(days=days)

    snapshot = load_specs(path)
    for symbol in symbols:
        mt5.symbol_select(broker_symbol(symbol), True)
    time.sleep(1)

    if not quiet:
        print(f"{'symbol':9}{'session bp':>12}{'all-hours bp':>14}"
              f"{'ticks':>10}{'in-session':>12}  window")
    for symbol in symbols:
        row = snapshot["symbols"].get(symbol)
        if row is None:
            continue
        ticks = mt5.copy_ticks_range(broker_symbol(symbol), start, stop,
                                     mt5.COPY_TICKS_INFO)
        if ticks is None or not len(ticks):
            if not quiet:
                print(f"{symbol:9}{'no tick history':>12}  {mt5.last_error()}")
            continue

        opened, closed = _symbols().SESSION.get(symbol, (0, 1440))
        shift = _symbols().SHIFT_HOURS.get(symbol, 0) * 60
        every, inside = [], []
        for tick in ticks:
            bid, ask = float(tick["bid"]), float(tick["ask"])
            if bid <= 0 or ask <= 0 or ask < bid:
                continue
            mid = (bid + ask) / 2.0
            spread = 1e4 * (ask - bid) / mid
            every.append(spread)
            if PROFILE["tick_clock"] == "ny_plus_7":
                # Server time sits seven hours ahead of New York all year
                # (`tools/exness_import_1m.py`, FUNDEDNEXT CLOCK), so the New
                # York minute is plain arithmetic, no zone lookup.
                minute = ((int(tick["time"]) - 7 * 3600) % 86400 // 60
                          + shift) % 1440
            else:
                moment = datetime.fromtimestamp(int(tick["time"]),
                                                tz=timezone.utc)
                local = moment.astimezone(new_york)
                minute = (local.hour * 60 + local.minute + shift) % 1440
            if opened <= minute <= closed:
                inside.append(spread)
        if not every:
            continue

        # The session median where there is one, else the all-hours median.
        # Falling back rather than skipping keeps a symbol priced; the count is
        # printed so a thin session is visible rather than implied.
        chosen = inside if len(inside) >= 100 else every
        row["spread_bp"] = round(statistics.median(chosen), 4)
        row["spread_samples"] = len(chosen)
        row["spread_all_hours_bp"] = round(statistics.median(every), 4)
        row["quoted_at"] = "session"
        row["spread_source"] = (
            f"tick history {start:%Y-%m-%d}..{stop:%Y-%m-%d}, "
            + ("session-filtered" if chosen is inside else "all hours"))
        row["sampled_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        if not quiet:
            print(f"{symbol:9}{row['spread_bp']:>12.4f}"
                  f"{row['spread_all_hours_bp']:>14.4f}{len(every):>10,}"
                  f"{len(inside):>12,}  "
                  f"{opened//60:02d}:{opened%60:02d}-{closed//60:02d}:{closed%60:02d}"
                  + ("" if chosen is inside else "  (all-hours fallback)"))
    save_specs(snapshot, path)
    return snapshot


#: A tick older than this is the last quote before a close, not a live market.
#: 900s is generous for an illiquid CFD mid-session and still an order of
#: magnitude below the ~35 hours a weekend produces.
FRESH_TICK_SECONDS = 900

#: Ticks a symbol needs before its median is trusted. Below this the median is
#: one or two prints and no better than the spot reading it replaces.
MIN_SPREAD_SAMPLES = 30


def watch_spreads(symbols, hours=18.0, min_samples=MIN_SPREAD_SAMPLES,
                  interval=5.0, path=SPEC_PATH, quiet=False):
    """Wait for each market to OPEN, then record its median in-session spread.

    `sample_spreads` polls for a fixed window and reports whatever it saw, which
    works only if every symbol is already trading. The universe here is not:
    crypto runs continuously, the European indices open around 07:00 UTC, the
    US metals later, and energy reopens Sunday evening. A single ten-minute
    window catches whichever markets happen to be live and silently leaves the
    rest on their weekend quote -- which is how a whole study came to be priced
    on spreads 1.4-6x too wide.

    So each symbol is tracked INDEPENDENTLY and to its own sample count: the
    loop keeps running until every symbol has `min_samples` live ticks or the
    deadline passes. A symbol whose market never opens is reported as still
    stale rather than being averaged from nothing.

    Only ticks whose timestamp actually MOVED are counted. A shut market
    re-serves its last quote forever, and counting those would manufacture a
    confident median from a single dead print.
    """
    mt5 = _mt5()
    for symbol in symbols:
        mt5.symbol_select(broker_symbol(symbol), True)
    readings = {symbol: [] for symbol in symbols}
    seen = {}
    deadline = time.time() + hours * 3600.0
    announced = set()

    while time.time() < deadline:
        if all(len(readings[s]) >= min_samples for s in symbols):
            break
        now = int(time.time())
        for symbol in symbols:
            if len(readings[symbol]) >= min_samples:
                continue
            tick = mt5.symbol_info_tick(broker_symbol(symbol))
            if not tick or not tick.bid or not tick.ask:
                continue
            # Two independent staleness tests. `time_msc` not moving catches a
            # market that is shut now; the age test catches one that was shut
            # when this started and whose first served quote is Friday's.
            if seen.get(symbol) == tick.time_msc:
                continue
            seen[symbol] = tick.time_msc
            if tick.time and now - tick.time > FRESH_TICK_SECONDS:
                continue
            mid = (tick.bid + tick.ask) / 2.0
            if mid > 0:
                readings[symbol].append(1e4 * (tick.ask - tick.bid) / mid)
                if symbol not in announced and not quiet:
                    announced.add(symbol)
                    print(f"{symbol:9} opened, collecting", flush=True)
        time.sleep(interval)

    snapshot = load_specs(path)
    fresh = stale = 0
    for symbol in symbols:
        values = readings[symbol]
        row = snapshot["symbols"].get(symbol)
        if row is None:
            continue
        if len(values) < min_samples:
            stale += 1
            if not quiet:
                print(f"{symbol:9} only {len(values)} live ticks -- left as "
                      f"{row.get('quoted_at')} at {row.get('spread_bp')} bp")
            continue
        fresh += 1
        row["spread_bp"] = round(statistics.median(values), 4)
        row["spread_samples"] = len(values)
        row["quoted_at"] = "session"
        row["sampled_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        if not quiet:
            print(f"{symbol:9} {row['spread_bp']:8.3f} bp  "
                  f"median of {len(values)}", flush=True)
    save_specs(snapshot, path)
    print(f"\n{fresh} symbols now in-session, {stale} still stale")
    return snapshot


def sample_spreads(symbols, minutes=10.0, interval=2.0, path=SPEC_PATH):
    """Poll the book and record the MEDIAN spread per symbol, in bp.

    This is the honest way to price the study and the only way to get an
    in-session number for a market that is shut when `specs` runs. Run it while
    the symbols are trading; the median is taken over live ticks only, so a
    symbol whose quote never moves is reported as stale rather than averaged in.
    """
    mt5 = _mt5()
    for symbol in symbols:
        mt5.symbol_select(broker_symbol(symbol), True)
    readings = {symbol: [] for symbol in symbols}
    deadline = time.time() + minutes * 60.0
    seen = {}
    while time.time() < deadline:
        for symbol in symbols:
            tick = mt5.symbol_info_tick(broker_symbol(symbol))
            if not tick or not tick.bid or not tick.ask:
                continue
            stamp = tick.time_msc
            if seen.get(symbol) == stamp:
                continue            # quote has not moved; not a new observation
            seen[symbol] = stamp
            mid = (tick.bid + tick.ask) / 2.0
            if mid > 0:
                readings[symbol].append(1e4 * (tick.ask - tick.bid) / mid)
        time.sleep(interval)

    snapshot = load_specs(path)
    for symbol, values in readings.items():
        row = snapshot["symbols"].get(symbol)
        if row is None or not values:
            print(f"{symbol:9} no live ticks -- left as "
                  f"{row and row.get('quoted_at')}")
            continue
        row["spread_bp"] = round(statistics.median(values), 4)
        row["spread_samples"] = len(values)
        row["quoted_at"] = "session"
        row["sampled_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        print(f"{symbol:9} {row['spread_bp']:8.3f} bp  median of {len(values)}")
    save_specs(snapshot, path)
    return snapshot


# --------------------------------------------------------------------------- #
# trading hours: when each broker takes no orders
# --------------------------------------------------------------------------- #

#: FUNDEDNEXT REFUSES ORDERS IN THESE NEW YORK MINUTES THOUGH IT QUOTES.
#: `[start, end)` minutes of the NY day (`end` < `start` wraps midnight), read
#: 2026-10-26 off the broker's own trade sessions (`SymbolInfoSessionTrade`,
#: server clock NY+7): FX 00:15-23:55, gold and the US indices 01:15-24:00,
#: UK100 02:15-24:00, FRA40 11:15-24:00. Its FX quotes keep printing through
#: 16:55-17:15 and the index/gold quotes return at 18:00, so a quoted minute
#: was not a tradeable one: 215 of the canon book's 11,913 entries filled in
#: them (us500 day_of_week@5m-evening 117 of 145). Keyed by the broker symbol.
FUNDEDNEXT_CLOSED = {
    "xauusd": (17 * 60, 18 * 60 + 15),
    "ndx100": (17 * 60, 18 * 60 + 15),
    "spx500": (17 * 60, 18 * 60 + 15),
    "us30": (17 * 60, 18 * 60 + 15),
    "us2000": (17 * 60, 18 * 60 + 15),
    "uk100": (17 * 60, 19 * 60 + 15),
    "fra40": (17 * 60, 4 * 60 + 15),
}


FUNDEDNEXT_CLOSED_FX = (16 * 60 + 55, 17 * 60 + 15)


#: Crypto names, study and broker, that a six-letter test would call FX.
CRYPTO_NAMES = frozenset(("btcusd", "ethusd", "ltcusd", "solusd", "xrpusd", "dogusd",
                          "dogeusd", "btceur", "etheur", "ethbtc"))


def _is_fx_pair(symbol):
    return (len(symbol) == 6 and symbol.isalpha() and symbol not in ("xauusd", "xagusd")
            and symbol not in CRYPTO_NAMES and _symbols().CLASS.get(symbol) != "crypto")


def fundednext_closed(broker_symbol):
    """`(start, end)` NY minutes FundedNext refuses orders on `broker_symbol`
    (lower case), or None."""
    broker_symbol = broker_symbol.lower()
    if broker_symbol in FUNDEDNEXT_CLOSED:
        return FUNDEDNEXT_CLOSED[broker_symbol]
    return FUNDEDNEXT_CLOSED_FX if _is_fx_pair(broker_symbol) else None


#: THE5ERS' DAILY BREAK, NY minutes `[start, end)`, read 2026-11-07 off its
#: own M1 (2026-10-19..11-06, every weekday alike): FX has no quote
#: 16:55-17:05, metals / indices / oil none 16:50-18:05. These are QUOTE gaps;
#: whether it refuses orders in quoted minutes either side (as FundedNext
#: does) is unmeasured -- the first live `[Market closed]` would say.
THE5ERS_CLOSED_FX = (16 * 60 + 55, 17 * 60 + 5)


THE5ERS_CLOSED_OTHER = (16 * 60 + 50, 18 * 60 + 5)


#: Crypto quotes 7 days: weekdays 16:55-17:05 NY, Sunday 16:50-17:05, Saturday
#: 16:50-18:00 (M1 2026-10-24..11-07). One window covers the daily part; the
#: Saturday tail has no quotes at all, so no fill can land in it anyway.
THE5ERS_CLOSED_CRYPTO = (16 * 60 + 50, 17 * 60 + 5)


def the5ers_closed(broker_symbol):
    """`(start, end)` NY minutes The5ers takes no order on `broker_symbol`."""
    name = broker_symbol.lower()
    if name in CRYPTO_NAMES:
        return THE5ERS_CLOSED_CRYPTO
    return THE5ERS_CLOSED_FX if _is_fx_pair(name) else THE5ERS_CLOSED_OTHER


def broker_closed(table):
    """The no-order NY minutes for a broker minute table, by its prefix, or None."""
    for prefix, closed in (("fundednext_", fundednext_closed),
                           ("the5ers_", the5ers_closed)):
        if table.startswith(prefix):
            return closed(table[len(prefix):-len("_1m")])
    return None


# --------------------------------------------------------------------------- #
# fills: the account's own spread and fill price per bar (broker 1m table)
# --------------------------------------------------------------------------- #

#: Symbol -> the peers its level is read from, and the first month to model.
#: The index peers' Exness tables start 2022-07-31; ethusd's 2020 spreads read
#: 174 bp and are not a regime anyone traded, so crypto starts in 2021.
MODELLED = {
    "fr40": (("de40", "uk100", "jp225", "hk50"), "2022-08"),
    "stoxx50": (("de40", "uk100", "jp225", "hk50"), "2022-08"),
    "aus200": (("de40", "uk100", "jp225", "hk50"), "2022-08"),
    "ethbtc": (("ethusd", "btc"), "2021-01"),
    # Exness tables from 2026-06-17 only; the FX peers all start 2020-01.
    "audjpy": (("audusd", "eurjpy", "gbpjpy", "gbpusd", "usdjpy"), "2020-01"),
    "eurusd": (("audusd", "eurjpy", "gbpjpy", "gbpusd", "usdjpy"), "2020-01"),
    "usdcad": (("audusd", "eurjpy", "gbpjpy", "gbpusd", "usdjpy"), "2020-01"),
}


#: Which calibration a modelled symbol takes.
KIND = {"fr40": "index", "stoxx50": "index", "aus200": "index",
        "ethbtc": "crypto", "audjpy": "forex", "eurusd": "forex",
        "usdcad": "forex"}


CRYPTO = frozenset(("ethbtc", "ethusd", "btc"))


#: v3 (mean level per in/out-of-session bucket). `validate` pooled the raw
#: model at 1.00/0.95 (index in/out), 1.04/1.02 (forex), 1.00/1.00 (crypto);
#: the level is DIVIDED by the class figure below.
#:
#: WHAT `modelled_cost_check` FOUND, 2026-09-27 -- a sibling with full real
#: history rebuilt from its last 92 days, the same cells scored on real and on
#: modelled fills; cost per trade modelled/real, rank correlation of returns:
#:
#:   index   de40 0.96/1.00, uk100 0.99/1.00, jp225 0.73/0.97 (rth);
#:           0.63-1.10 and 0.94-0.98 in the `day` window. Good enough to screen.
#:   forex   audusd 0.95/0.73, gbpusd 0.58/0.75, usdjpy 0.31/0.93 -- each pair
#:           had its own wide-spread spells (usdjpy ~4 bp through 2021-23) that
#:           no peer shares, so a modelled pair can be priced 1-3x too cheap.
#:   crypto  ethusd 2.57/0.69 from btc alone: too expensive and loosely ranked.
#:
#: v1 (medians) and v2 (one all-day level) charged 0.26-0.81x the real cost per
#: trade on indices and FX; see `monthly_levels`.
#: FOREX CARRIES A SAFETY MARGIN, by operator choice 2026-09-27. Its spread
#: calibration (1.03) is right on monthly means, but the trade-cost check put
#: modelled FX at 0.31-0.95x the real cost per trade, median 0.58 across
#: audusd/gbpusd/usdjpy in rth and day. 1.03 x 0.58 = 0.60 divides the level
#: by that measured shortfall, i.e. FX spreads x1.7 -- which makes a modelled
#: pair about right on the median sibling and still cheap on usdjpy's.
CALIBRATION = {"index": 0.98, "crypto": 1.00, "forex": 0.60}


MODEL_VERSION = "v3"


#: Real months needed before a symbol's ratio to a peer is trusted.
MIN_OVERLAP_MONTHS = 2


def _month(stamps):
    return np.array([dt.datetime.fromtimestamp(int(t), dt.timezone.utc)
                     .strftime("%Y-%m") for t in stamps])


def _slot(stamps, crypto):
    minute = (stamps // 60) % 1440
    slot = minute // 30
    if crypto:
        weekend = ((stamps // 86_400 + 3) % 7) >= 5
        slot = slot + 48 * weekend
    return slot


def rth_of(symbol):
    """The symbol's cash session in real New York minutes (may wrap)."""
    session = _symbols().SESSION.get(symbol)
    if session is None:
        have = _symbols().coverage(symbol)
        session = _symbols().derive_session(symbol, have["table"], have["source"])
    return _symbols().window_clock(session, _symbols().SHIFT_HOURS.get(symbol, 0), "rth")[2]


def in_rth(stamps, rth):
    """0/1 per broker-table stamp (New York wall clock): inside the session."""
    minute = (stamps // 60) % 1440
    opened, closed = rth
    if opened < closed:
        return ((minute >= opened) & (minute < closed)).astype(np.int8)
    return ((minute >= opened) | (minute < closed)).astype(np.int8)


def monthly_levels(stamps, spreads, rth):
    """`{bucket: {YYYY-MM: mean spread bp}}`, bucket 1 inside the cash session
    and 0 outside it; each month clipped at its own 99.5th percentile so one
    glitched print cannot move it.

    THE MEAN, NOT THE MEDIAN (v2): a trade pays the average spread of its
    minute, and the average carries the wide spells a median flattens away.

    TWO BUCKETS (v3): the sibling check (`modelled_cost_check`) found v2 still
    charging 0.29-0.65x the real cost per trade in RTH. Under the old pricing an
    index CFD's spread was roughly flat through the day; today's is tight in
    session and wide at night. One all-day level times today's intraday shape
    carried "the session is cheap" back into years when it was not, and most
    trades are in session. Each bucket now follows its own peer history.
    """
    stamps, spreads = stamps[::5], spreads[::5]
    months = _month(stamps)
    buckets = in_rth(stamps, rth)
    out = {0: {}, 1: {}}
    for bucket in (0, 1):
        for m in np.unique(months[buckets == bucket]):
            month = spreads[(months == m) & (buckets == bucket)]
            if len(month) >= 20:
                out[bucket][m] = float(
                    np.minimum(month, np.percentile(month, 99.5)).mean())
    return out


def level_series(symbol, own, peers):
    """`{month: modelled level}` for ONE bucket, from the peers' months and the
    symbol's own overlap. `own` and each of `peers` are `{month: mean}`. A
    month where the symbol has real data keeps it."""
    ratios = {}
    for name, months in peers.items():
        overlap = [m for m in own if m in months and months[m] > 0]
        if len(overlap) >= MIN_OVERLAP_MONTHS:
            ratios[name] = float(np.median([own[m] / months[m] for m in overlap]))
    if not ratios:
        return {}
    out = {}
    for month in sorted({m for months in peers.values() for m in months}):
        guesses = [ratios[n] * peers[n][month] for n in ratios
                   if month in peers[n]]
        if guesses:
            out[month] = float(np.median(guesses))
    out.update(own)
    return out


def levels(symbol, own, peers):
    """`{bucket: {month: level}}`; a bucket no peer can price falls back to
    the other bucket's level times the symbol's own bucket ratio."""
    out = {b: level_series(symbol, own[b], {p: v[b] for p, v in peers.items()})
           for b in (0, 1)}
    if not out[0] and not out[1]:
        raise SystemExit(f"{symbol}: no peer overlaps its real months")
    for b in (0, 1):
        if not out[b] and own[b] and own[1 - b]:
            ratio = float(np.median([own[b][m] / own[1 - b][m]
                                     for m in own[b] if m in own[1 - b]]))
            out[b] = {m: v * ratio for m, v in out[1 - b].items()}
    return out


def shape(symbol, stamps, spreads, rth):
    """`{(bucket, slot): mean spread / the bucket's mean}` from real minutes."""
    slots = _slot(stamps, symbol in CRYPTO)
    buckets = in_rth(stamps, rth)
    out = {}
    for bucket in (0, 1):
        inside = buckets == bucket
        if not inside.any():
            continue
        middle = float(spreads[inside].mean())
        for slot in np.unique(slots[inside]):
            values = spreads[inside & (slots == slot)]
            if len(values) >= 20:
                out[(bucket, int(slot))] = float(values.mean()) / middle
    return out


def modelled_spreads(symbol, stamps, level, profile, rth):
    """Spread bp per stamp; a slot the real data never saw gets 1.0 x level."""
    months = _month(stamps)
    slots = _slot(stamps, symbol in CRYPTO)
    buckets = in_rth(stamps, rth)
    return np.array([level[b].get(m, np.nan) * profile.get((b, int(s)), 1.0)
                     for m, s, b in zip(months, slots, buckets)])


def validate(real_minutes, peers, keep_months=3):
    """Leave-one-out on a peer class: hide all but the last `keep_months` of
    each, model the rest from the others, compare monthly MEAN spreads per
    bucket. `real_minutes` maps symbol -> (stamps, spreads). Rows are
    `(symbol, month, bucket, modelled, real)`, before any calibration."""
    rths = {s: rth_of(s) for s in peers}
    means = {s: monthly_levels(*real_minutes[s], rths[s]) for s in peers}
    rows = []
    for target in peers:
        stamps, spreads = real_minutes[target]
        months = _month(stamps)
        recent = sorted(set(months))[-keep_months:]
        seen = np.isin(months, recent)
        own = {b: {m: v for m, v in means[target][b].items() if m in recent}
               for b in (0, 1)}
        level = levels(target, own,
                       {p: means[p] for p in peers if p != target})
        profile = shape(target, stamps[seen], spreads[seen], rths[target])
        hidden_stamps = stamps[~seen][::10]
        model = modelled_spreads(target, hidden_stamps, level, profile,
                                 rths[target])
        truth = spreads[~seen][::10]
        hidden = months[~seen][::10]
        buckets = in_rth(hidden_stamps, rths[target])
        for m in np.unique(hidden):
            for b in (0, 1):
                sel = (hidden == m) & (buckets == b) & np.isfinite(model)
                if sel.sum() >= 20:
                    rows.append((target, m, b, float(model[sel].mean()),
                                 float(truth[sel].mean())))
    return rows


def synthetic_minutes(symbol, real_stamps, real_spreads, vendor, peer_levels):
    """`(stamps, opens, spreads)` for every vendor minute from the model's start
    month up to the first real broker minute.

    `vendor` is `(stamps, opens)` from the vendor's 1m table -- same New York
    wall clock as the broker table, so no clock conversion is needed.
    `peer_levels` is `{peer: monthly_levels(...)}`.
    """
    _peers, start = MODELLED[symbol]
    rth = rth_of(symbol)
    own = monthly_levels(real_stamps, real_spreads, rth)
    level = levels(symbol, own, peer_levels)
    factor = CALIBRATION[KIND[symbol]]
    level = {b: {m: v / factor for m, v in series.items() if m not in own[b]}
             for b, series in level.items()}
    profile = shape(symbol, real_stamps, real_spreads, rth)
    stamps, opens = vendor
    first = int(dt.datetime.strptime(start, "%Y-%m")
                .replace(tzinfo=dt.timezone.utc).timestamp())
    keep = (stamps >= first) & (stamps < real_stamps[0]) & (opens > 0)
    stamps, opens = stamps[keep], opens[keep]
    spreads = modelled_spreads(symbol, stamps, level, profile, rth)
    good = np.isfinite(spreads)
    return stamps[good], opens[good], spreads[good]


#: Everything between the runtime deciding and MT5 executing, in seconds.
#:
#: NOT MEASURED -- ADDED UP FROM THE CODE THAT DOES IT, and stated here so a
#: later reader can check the arithmetic rather than the number:
#:
#:     0.25s  the Rust runtime polls the store on a 500ms interval
#:            (`live_trade/src/live/portfolio/mod.rs`), so a bar waits half of one
#:     0.13s  `mt5/bridge.py` polls `/bridge/poll` every 0.25s by default, so a
#:            queued command waits half of one
#:     ~0.6s  two HTTP round trips to the backend plus `order_send` itself
#:
#: It is small next to every feed lag here and it is included anyway, because
#: leaving it out is a claim that the queue is free and this is the cheapest
#: possible way to stop making it.
BRIDGE_QUEUE_SECONDS = 1.0


def _writer():
    """`tools/parquet_writer` on the path, whatever the caller's cwd is."""
    # new_sandbox -> repository root.
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    tools = os.path.join(root, "tools")
    if tools not in sys.path:
        sys.path.insert(0, tools)
    import parquet_writer  # noqa: PLC0415

    return parquet_writer


def clock_offset(symbol):
    """Seconds to SUBTRACT from a bar stamp to reach the broker's own clock.

    THE ASIAN MARKETS ARE STORED ON TWO CLOCKS AND THE MAPS READ BOTH. `all_bars`
    applies `SHIFT_HOURS` to jp225, hk50 and aus200 so that one cash session
    lands inside one calendar day instead of being cut in half by New York
    midnight -- their bar stamps are therefore six hours AHEAD of New York.
    Every broker table is written in plain New York wall clock, like every other
    table in the store ([[questdb-stores-ny-wall-clock]]).

    KEYED ON ONE AND READ FROM THE OTHER, EVERY LOOKUP LANDED SIX HOURS AWAY
    AND STILL SUCCEEDED, because these CFDs quote around the clock -- so there
    was no missing row, no gap, and no error. Measured 2026-09-20 by correlating
    each vendor 30m open-to-open return against the broker's return over the
    same instants: jp225 read -0.007 as keyed and +0.228 at -6h, hk50 +0.015 as
    keyed and +0.991 at -6h, while unshifted uk100 read +0.734 at zero and
    nothing anywhere else. The offset scan picks out exactly `SHIFT_HOURS` on
    every shifted symbol and exactly zero on every other.

    WHAT IT COST BEFORE IT WAS FOUND: a jp225 cell scored +348% in sample and
    +93% out of it with the live model BEATING the sealed one by 246 points,
    which is backwards -- a late market exit cannot pay. That was a
    six-hour-displaced price series behaving like a random one that happened to
    flatter the sample.
    """
    return int(_symbols().INSTRUMENTS.get(symbol, {}).get("shift_hours", 0) or 0) * 3600


def bar_seconds(bars):
    """The sleeve's bar length, read off the bars rather than configured.

    The exit delay below is `one whole bar` plus the lag, so this number is
    load-bearing and a wrong constant would be silent. Taken as the SHORTEST
    positive step in the series: every longer gap is a session break, a weekend
    or a holiday, and a mean or a median over those would report a 30-minute bar
    as an hour and a half.
    """
    steps = {b[_symbols().TS] - a[_symbols().TS] for a, b in zip(bars, bars[1:])}
    steps = [step for step in steps if step > 0]
    return min(steps) if steps else 0


def exit_delay_seconds(bars, feed_lag, queue=BRIDGE_QUEUE_SECONDS):
    """How long after a bar OPENS the live account is actually out of it.

    THE WHOLE BAR IS THE FIRST TERM AND IT IS THE BIGGEST ONE. A backtest sees
    `low <= stop` and books the stop price during the bar. The live runtime
    accumulates minutes into `self.building` and evaluates the exit only when
    the slot ROLLS (`family.rs`), so on a 30-minute sleeve the stop that was
    breached at 09:31 is not acted on until 10:00 -- and then it is a market
    order, so the feed lag and the bridge queue follow it.

    The exit is therefore priced `bar + lag + queue` after the bar's own open,
    which is where `price_by_bar` puts it. There is no argument for a shorter
    delay while the account carries no broker-side stop.
    """
    return bar_seconds(bars) + feed_lag + queue


#: One symbol's minute bars, kept between calls, for the same reason
#: `_QUOTE_CACHE` holds one symbol's quotes.
_MINUTE_CACHE = {"symbol": None, "stamps": None, "opens": None, "spreads": None}


def _point_size(symbol):
    """The broker's point for `symbol`, which the M1 spread column is counted in.

    `spread` is an INTEGER COUNT OF POINTS, not a price and not basis points, so
    it means nothing without this. Read from the terminal rather than derived
    from the quote's decimal places: a 3-digit JPY cross and a 5-digit major
    both exist here and guessing from `close` gets one of them wrong.

    OFF THE SPEC SNAPSHOT FIRST. `resolve` already carries `point` from
    `exness_pro_specs.json`, where `swaps` recorded it, and reading it there
    means a map can be built on a machine with no terminal running -- which is
    what `cfd_families.fill_maps` does on every sweep. The terminal is
    opened only for a symbol the snapshot predates.

    Cached on the instrument spec so the terminal is opened once per process
    rather than once per symbol.
    """
    spec = _symbols().INSTRUMENTS.get(symbol) or {}
    if spec.get("_point"):
        return spec["_point"]
    if spec.get("point"):
        return float(spec["point"])
    # A peer read for `modelled_minutes` is never resolved; the snapshot has it.
    snapshot = (load_specs().get("symbols") or {}).get(symbol) or {}
    if snapshot.get("point"):
        return float(snapshot["point"])
    # The broker's own terminal by path (`_mt5`): a bare `initialize()`
    # launched the default -- Exness -- terminal during a FundedNext run.
    mt5 = _mt5()
    started = True
    try:
        info = mt5.symbol_info(broker_symbol(symbol))
        if info is None:
            raise SystemExit(
                f"{symbol}: the terminal does not quote "
                f"{broker_symbol(symbol)}, so its M1 spread cannot be scaled")
        point = float(info.point)
    finally:
        if started:
            mt5.shutdown()
    if spec:
        spec["_point"] = point
    return point


def minute_table(symbol):
    # One definition, in `cfd_families`, because `resolve` refuses a symbol
    # this table does not cover and the two names must be the same string.
    return _symbols().broker_minute_table(symbol)


def _closed_window(symbol):
    """A prop firm's no-order NY minutes for `symbol`'s broker table, or None
    (`cfd_families.broker_closed`: FundedNext and The5ers)."""
    return broker_closed(minute_table(symbol))


def _spread_lift_points(symbol):
    """Points added to the M1 `spread` column to reach the tick median --
    The5ers stores the minute's MINIMUM (`BROKERS['the5ers']`); 0 elsewhere."""
    lifts = PROFILE.get("m1_spread_lift_points") or {}
    return float(lifts.get(broker_symbol(symbol).lower(), 0.0))


def has_minutes(symbol):
    return bool(_writer().table_files(minute_table(symbol)))


def _read_minutes(symbol):
    """`(stamps, open, spread_bp)` off the broker's own one-minute bars.

    THE STAMPS NEED NO CONVERSION AND THAT IS NOT LUCK. `exness_import_1m`
    writes New York wall clock relabelled UTC, exactly as every other bar table
    in the store does ([[questdb-stores-ny-wall-clock]]), so these line up with
    `bar[_symbols().TS]` directly. A tick table is on the same convention, which is why
    both feeds can share every caller below.

    `spread` is converted to basis points here and nowhere else, so no caller
    has to know it was stored in points.
    """
    import numpy as np
    import pyarrow as pa
    import pyarrow.parquet as pq

    files = _writer().table_files(minute_table(symbol))
    if not files:
        return [], [], []
    point = _point_size(symbol)
    lift = _spread_lift_points(symbol)
    # A zero spread is a hole on Exness / FundedNext but a real bid == ask quote
    # on The5ers' raw majors (`zero_spread_quotes`).
    zero_ok = bool(PROFILE.get("zero_spread_quotes"))
    stamps, opens, spreads = [], [], []
    for path in files:
        block = pq.read_table(str(path),
                              columns=["timestamp", "open", "close", "spread"])
        op = block.column("open").to_numpy()
        close = block.column("close").to_numpy()
        raw = block.column("spread").to_numpy().astype("float64")
        good = (op > 0) & (close > 0) & ((raw >= 0) if zero_ok else (raw > 0))
        raw = raw + lift
        closed = _closed_window(symbol)
        # Parsed inside Arrow for the reason `_read_quotes` gives, but NOT the
        # same cast. Two traps, both hit on 2026-08-31:
        #
        #   `strptime` returns null for every row on this build, at every unit
        #   and every format string. It fails silently, so the maps came out
        #   with zero priced bars and no error.
        #
        #   These strings carry a trailing `Z` where the tick tables' do not,
        #   and a bare `timestamp("us")` cast rejects them with "expected no
        #   zone offset". It must be `timestamp("us", tz="UTC")`.
        when = block.column("timestamp").cast(pa.timestamp("us", tz="UTC"))
        when = when.cast(pa.int64()).to_numpy(zero_copy_only=False) // 1_000_000
        if closed is not None:
            # A minute the broker quoted but takes no order in is no fill
            # (`cfd_families.FUNDEDNEXT_CLOSED`).
            start, end = closed
            minute = (when // 60) % 1_440
            shut = ((minute >= start) & (minute < end) if start < end
                    else (minute >= start) | (minute < end))
            good = good & ~shut
        fresh = good
        stamps.append(when[fresh])
        opens.append(op[fresh])
        # Against the bar's own close, so a spread is expressed relative to the
        # level it was quoted at rather than to some later one.
        spreads.append(1e4 * raw[fresh] * point / close[fresh])
    if not stamps:
        return [], [], []
    order = np.argsort(np.concatenate(stamps), kind="stable")
    out = (np.concatenate(stamps)[order], np.concatenate(opens)[order],
           np.concatenate(spreads)[order])
    if _symbols().modelled_cost(symbol):
        out = _with_modelled_history(symbol, *out)
    return out


def _with_modelled_history(symbol, stamps, opens, spreads):
    """The real minutes with `modelled_minutes`' years in front of them."""
    import numpy as np
    from sandbox import data
    from sandbox import parquet_store as store

    peers, start = MODELLED[symbol]
    tables = [minute_table(p) for p in peers]
    key = (f"peer-medians:{MODEL_VERSION}:{','.join(peers)}:"
           f"{data._table_fingerprint(tables)}")

    def build():
        medians = {}
        for peer in peers:
            peer_stamps, _opens, peer_spreads = _read_minutes(peer)
            if len(peer_stamps):
                medians[peer] = monthly_levels(peer_stamps, peer_spreads,
                                                   rth_of(peer))
        return medians

    medians = data._cached(f"modelled_peers_{MODEL_VERSION}_{'_'.join(peers)}",
                           key, build)
    vendor = _symbols().INSTRUMENTS[symbol]["table"]
    rows = np.array([row[:2] for row in store.read_bars(
        vendor, bar_minutes=1, start=f"{start}-01")], dtype="float64")
    synthetic = synthetic_minutes(
        symbol, stamps, spreads,
        (rows[:, 0].astype("int64"), rows[:, 1]), medians)
    return tuple(np.concatenate((a, b)) for a, b in zip(synthetic,
                                                          (stamps, opens, spreads)))


def _minutes(symbol):
    if _MINUTE_CACHE["symbol"] != symbol:
        stamps, opens, spreads = _read_minutes(symbol)
        _MINUTE_CACHE.update(symbol=symbol, stamps=stamps, opens=opens,
                             spreads=spreads)
    return (_MINUTE_CACHE["stamps"], _MINUTE_CACHE["opens"],
            _MINUTE_CACHE["spreads"])


def release_minutes():
    _MINUTE_CACHE.update(symbol=None, stamps=None, opens=None, spreads=None)


def spread_by_bar_1m(symbol, bar_stamps):
    """`{bar_ts: spread_bp}` from the M1 bar the entry opens in.

    ONE BAR, NOT A MEDIAN OVER A WINDOW. The tick path takes the median of the
    quotes in the entry minute because a single print can be crossed or stale.
    The M1 column already IS that median -- that is what the 1.00x/0.956-1.000
    validation established -- so taking a further median over neighbouring
    minutes would smooth a number that is not noisy and would reach across the
    minute the entry actually happened in.
    """
    import numpy as np

    stamps, _opens, spreads = _minutes(symbol)
    if not len(stamps):
        return {}
    offset = clock_offset(symbol)        # see `clock_offset`
    out = {}
    for ts in bar_stamps:
        at = int(ts) - offset
        index = np.searchsorted(stamps, at, side="right") - 1
        # The bar must BE the entry minute, not merely the last one before it.
        # A stale bar means the market was not quoting and the entry did not
        # happen at that spread.
        if index < 0 or at - stamps[index] >= 60:
            continue
        out[int(ts)] = float(spreads[index])
    return out


def price_by_bar_1m(symbol, bar_opens, delay_seconds):
    """`{bar_ts: entry}` -- the vendor open moved by what the BROKER did.

    A RATIO, FOR THE REASON `price_by_bar` GIVES AT LENGTH, and it is not
    optional just because these are the broker's own bars. The sleeve decides on
    a vendor table and is filled at Exness; on ukoil those are Dukascopy Brent
    against Exness UKOIL and on the index CFDs a future against a cash CFD.
    Substituting the broker's absolute price put the fill at one level while the
    stop and target stayed at another, which read `ukoil:xma_cross` at +69.6%
    against a sealed +28.6%. The ratio cancels the level and leaves the delay.

    NEVER LOOKS AHEAD. Both ends read the OPEN of the minute CONTAINING the
    moment, which is the price at or before it -- the same rule
    [[entry-must-be-next-bar-open]] records. The cost is that the delay is
    rounded down to a whole minute: 79s is charged as 60s and 1,879s as 1,860s.
    That is ~24% of the entry delay and ~1% of the exit delay, and the exit is
    where the effect lives.
    """
    import numpy as np

    stamps, opens, _spreads = _minutes(symbol)
    if not len(stamps):
        return {}
    delay_seconds = int(round(delay_seconds))
    offset = clock_offset(symbol)        # see `clock_offset`
    out = {}
    for ts, open_price in bar_opens.items():
        if not open_price:
            continue
        at = int(ts) - offset
        anchor = np.searchsorted(stamps, at, side="right") - 1
        moved = np.searchsorted(stamps, at + delay_seconds, side="right") - 1
        if anchor < 0 or moved < 0:
            continue
        # BOTH ends must be the minute itself. A stale one is the previous
        # session's last bar and a ratio against it is a gap, not a delay.
        if (at - stamps[anchor] >= 60
                or at + delay_seconds - stamps[moved] >= 60):
            continue
        base = opens[anchor]
        if base <= 0:
            continue
        out[int(ts)] = float(open_price * opens[moved] / base)
    return out


_BASIS_CACHE = {}


def _basis_by_day(symbol):
    """`(day ids, median vendor/broker minute-open ratio)` per NY day, in
    ascending day order; days with fewer than 120 matched minutes are left out.

    The ratio is the level difference between the DECIDING table (the vendor's
    1m bars) and the broker's own minutes, taken minute by minute where both
    exist. It converts a broker price into vendor units, so the stop and the
    target (vendor units) sit on the right level for a symbol whose levels
    differ (ukoil: Brent vs UKOIL) while the P&L follows the broker's path."""
    if _BASIS_CACHE.get("symbol") == symbol:
        return _BASIS_CACHE["days"], _BASIS_CACHE["median"]
    from sandbox import parquet_store as store

    stamps, opens, _spreads = _minutes(symbol)
    offset = clock_offset(symbol)
    vendor = _symbols().INSTRUMENTS[symbol]["table"]
    start = dt.datetime.fromtimestamp(int(stamps[0]) - 10 * 86400,
                                      tz=timezone.utc).strftime("%Y-%m-%d")
    rows = store.read_bars(vendor, bar_minutes=1, start=start)
    if not rows:
        return np.array([], dtype="int64"), np.array([])
    rows = np.asarray(rows, dtype="float64")
    vts, vopen = rows[:, 0].astype("int64"), rows[:, 1]
    # The vendor's 1m bars and the broker's minutes share the New York clock; a
    # window's shift (`offset`) only moves the BAR stamps, so it must not enter
    # the minute match -- only the day id, which is read off a bar stamp.
    query = stamps.astype("int64")
    at = np.searchsorted(vts, query)
    at = np.minimum(at, len(vts) - 1)
    hit = (vts[at] == query) & (opens > 0) & (vopen[at] > 0)
    ratio = vopen[at][hit] / opens[hit]
    day = (query[hit] + offset) // 86400
    order = np.argsort(day, kind="stable")
    day, ratio = day[order], ratio[order]
    ids, first = np.unique(day, return_index=True)
    groups = np.split(ratio, first[1:])
    keep = [i for i, g in enumerate(groups) if len(g) >= 120]
    days = ids[keep]
    median = np.array([float(np.median(groups[i])) for i in keep])
    _BASIS_CACHE.update(symbol=symbol, days=days, median=median)
    return days, median


def fn_price_by_bar_1m(symbol, bar_opens, delay_seconds):
    """`{bar_ts: fill}` -- the BROKER's own price at the fill moment, in vendor
    units: broker minute open at (bar open + delay) times `basis`, the median
    vendor/broker minute ratio of the previous completed NY day (the latest
    earlier day available). No instantaneous vendor level enters a fill, so a
    vendor-broker gap at one moment is not booked as profit. Same minute and
    staleness rules as `price_by_bar_1m`."""
    stamps, opens, _spreads = _minutes(symbol)
    if not len(stamps):
        return {}
    days, median = _basis_by_day(symbol)
    if not len(days):
        return {}
    delay_seconds = int(round(delay_seconds))
    offset = clock_offset(symbol)
    out = {}
    for ts, open_price in bar_opens.items():
        if not open_price:
            continue
        at = int(ts) - offset
        moved = np.searchsorted(stamps, at + delay_seconds, side="right") - 1
        if moved < 0 or at + delay_seconds - stamps[moved] >= 60:
            continue
        anchor = np.searchsorted(stamps, at, side="right") - 1
        if anchor < 0 or at - stamps[anchor] >= 60:
            continue
        if opens[moved] <= 0:
            continue
        k = np.searchsorted(days, int(ts) // 86400, side="left") - 1
        if k < 0:
            continue
        out[int(ts)] = float(opens[moved] * median[k])
    return out
