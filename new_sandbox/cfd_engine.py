"""The engine: backtest, fills, selection and the command line.

    py -m new_sandbox.cfd_engine families
    py -m new_sandbox.cfd_engine select --broker fundednext --symbols xauusd
"""
from __future__ import annotations


import subprocess
import sys

# ONE MODULE, NOT TWO. Run as `py -m new_sandbox.cfd_engine`, this file is
# `__main__` (and `__mp_main__` in spawned workers) while `fill_models` imports
# `new_sandbox.cfd_engine`; registering it under that name makes them one module.
if __name__ in ("__main__", "__mp_main__"):
    sys.modules.setdefault("new_sandbox.cfd_engine", sys.modules[__name__])

from new_sandbox import cfd_symbol_window_tf as tf
from new_sandbox import twohost
from sandbox import data
import argparse
import bisect
import gc
import hashlib
import itertools
import json
import math
import multiprocessing
import numpy
import os
import glob
import random
import statistics
import time
import traceback

from datetime import datetime
from datetime import timezone
from new_sandbox.cfd_brokers import (  # noqa: F401
    BRIDGE_QUEUE_SECONDS,
    BROKER,
    BROKERS,
    MIN_SPREAD_SAMPLES,
    PROFILE,
    PROP_FIRMS,
    SLIPPAGE_BP,
    SPEC_PATH,
    _is_fx_pair,
    _mt5,
    broker_closed,
    broker_symbol,
    cost_bp,
    cost_price,
    financing_nights,
    financing_price,
    load_specs,
    read_specs,
    read_swaps,
    rollover_charges,
    sample_spreads,
    save_specs,
    tick_spreads,
    watch_spreads,
)
from new_sandbox.cfd_symbol_window_tf import (  # noqa: F401
    BAR_CHOICES,
    BAR_LOOKBACKS,
    BENCHMARK,
    C,
    CLASS,
    DAILY,
    ENTRY_DAYS,
    FULL_DAY,
    H,
    INSTRUMENTS,
    IS_END,
    L,
    NAMED_WINDOWS,
    O,
    OOS_END,
    SESSION,
    SESSION_ONLY,
    SHIFT_HOURS,
    SWAP_FREE,
    TS,
    UNIVERSE,
    VIX_FACTOR,
    WINDOW,
    WINDOW_ALIASES,
    _is_end_date,
    _model_tag,
    all_bars,
    broker_minute_table,
    coverage,
    derive_session,
    entry_days_tag,
    weekend_shut,
    expand_windows,
    has_broker_minutes,
    have_vix,
    is_daily,
    is_start,
    is_years,
    min_positive_years,
    modelled_cost,
    periods,
    register_series,
    report_profile,
    resolve,
    window_clock,
    window_of,
)
from new_sandbox.cfd_context import (  # noqa: F401
    ANNUAL_DD,
    CATEGORICAL,
    COST_SWEEP_BP,
    DAILY_RANGE_BARS,
    EXIT_MODES,
    INITIAL_BALANCE,
    MARGIN_FRACTION,
    MAX_DD,
    MIN_FILL_RATE,
    MIN_PROFIT_FACTOR,
    NEIGHBOUR_DD,
    NIGHT_BAR_MAX,
    PROTOCOL,
    RESULTS_OUT,
    RUN_KIND,
    RESULT_PREFIX,
    RISK_FRACTION,
    STOP_DAY,
    STRATEGIES,
    SWING_EXIT_MODES,
    SOCIAL_CATEGORICAL,
    _events,
    _widen,
    annual_detail,
    context,
    exit_plan,
    fade_choices,
    frozen,
    gate_choices,
    present,
    random_side,
    summarize,
    valid,
)
import importlib

#: The strategy package (`cfd_strategies`, or CFD_STRATEGIES=strategies_2).
_REGISTRY = importlib.import_module(f"new_sandbox.{STRATEGIES}")
FAMILIES, GROUPS, ALIASES, CREATOR = (_REGISTRY.FAMILIES, _REGISTRY.GROUPS,
                                      _REGISTRY.ALIASES, _REGISTRY.CREATOR)
#: Axes a family's module declares categorical itself (`CATEGORICAL`).
FAMILY_CATEGORICAL = {
    n: tuple(getattr(sys.modules.get(f"{_REGISTRY.__name__}.{n}"), "CATEGORICAL", ()))
    for n in _REGISTRY.FAMILIES
    if getattr(sys.modules.get(f"{_REGISTRY.__name__}.{n}"), "CATEGORICAL", None)}
EVENT_FAMILIES, VECTOR_FIRES, SOCIAL_EXIT_SIGNALS = (
    _REGISTRY.EVENT_FAMILIES, _REGISTRY.VECTOR_FIRES, _REGISTRY.SOCIAL_EXIT_SIGNALS)
#: A package of clock rules sets `WHY_CLOCK_SHIFT`: the shift test then moves
#: the signal's clock time as well as its day (see `_shifted`). Off for
#: `cfd_strategies`, whose test is unchanged.
CLOCK_SHIFT = bool(getattr(_REGISTRY, "WHY_CLOCK_SHIFT", False))



def expand_families(argument, groups=None):
    """`--families` and `--groups` resolved to a set of names, or `None`.

    `None` means "every family", which is what both flags default to. Unknown
    names raise rather than being dropped: a typo that silently narrows a sweep
    to nothing is indistinguishable from a study that found nothing.
    """
    # Whitespace is stripped before splitting, so a name that arrived through
    # a file or a shell pipe on Windows is not rejected for carrying a trailing
    # carriage return. That cost a `why` launch: every one of twenty-nine
    # commands died with "unknown family" on a name that was spelled correctly,
    # and the whole run finished in fourteen seconds looking complete.
    def tokens(argument):
        return [t for t in "".join((argument or "").split()).split(",") if t]

    wanted = set()
    for token in tokens(groups):
        if not token:
            continue
        if token in ALIASES:
            wanted.update(ALIASES[token])
            continue
        if token not in GROUPS:
            raise SystemExit(f"unknown group {token!r}; have "
                             f"{sorted(GROUPS)} or {sorted(ALIASES)}")
        wanted.update(GROUPS[token])
    for token in tokens(argument):
        if token not in FAMILIES:
            raise SystemExit(f"unknown family {token!r}")
        wanted.add(token)
    return wanted or None


def family_hold(family):
    """Which of the three holding regimes a family runs in.

    `session`   flattened at the close, at most one entry a day. What every
                family did before the swing regime existed, and what sixty-three
                of the seventy-five still do.
    `swing`     holds through the close and exits only on its stop, target,
                trail or DAY count.
    `overnight` enters on the last bar from which a fill can still reach the
                close and exits at an OPEN, one to three sessions later. The
                exposure is the gap, so the holding period is counted in nights
                and the stop is checked against the out-of-session extreme --
                see `backtest`, which is the only place the difference lives.
    """
    entry = FAMILIES.get(family)
    return entry.hold if entry else "session"


SIGNALS = {name: entry.signal for name, entry in FAMILIES.items()}


def axes(symbol, bar=None, only=None):
    """The parameter grid for every family that means something here.

    A family is dropped rather than degraded when its scope does not fit the
    timeframe, and `last_entry_minute` collapses to a single inert value on daily
    bars so the shared signals keep working without carrying a dead axis that
    would multiply the grid for nothing.

    `needs` is the same idea applied to data instead of to the clock: a
    relative-strength family without a benchmark would emit no signal on every
    cell, and `select` would print that as "no cell passed" -- which reads like
    a result about the strategy and is a fact about the inputs.

    `only` restricts the grid to a set of names, from `--families`/`--groups`.
    It is applied LAST so a requested family that this symbol or timeframe
    genuinely cannot run still disappears, rather than being forced in.
    """
    p = periods(symbol, bar)
    daily = is_daily(bar)
    opened, closed = INSTRUMENTS[symbol]["session"]
    if daily:
        last, signal, entry = (DAILY,), (0,), (0,)
    else:
        last = tuple(sorted({closed - 120, closed - 60}))
        signal = tuple(m for m in (opened + 60, opened + 150) if m <= closed - 60)
        step = max(60, (closed - opened) // 3)
        entry = tuple(range(opened, closed - 30, step)) or (opened,)
    # THE SHARED GRID (cut 2026-11-09, see `STOP_DAY`). The trend filter is
    # none or ema_50d; on session strategies it comes paired with the calm
    # filter -- (none, none) or (ema_50d, calm), see `candidates` -- and
    # (none, none) is always there because `choose` refuses a winner whose bare
    # cell is not in the grid.
    common = {"exit_mode": EXIT_MODES, "stop_day": STOP_DAY,
              "trend": ("none", "ema_50d"), "vol_mode": ("none", "calm")}
    swing = {"exit_mode": SWING_EXIT_MODES, "stop_day": STOP_DAY,
             "trend": ("none", "ema_50d"), "vol_mode": ("none",)}
    # `gates` and `fades` are the only axes in the study whose VALUES depend on
    # the symbol and the timeframe rather than on periods. A gate that cannot be
    # read here -- session VWAP on a daily bar, a benchmark this symbol does not
    # have -- is dropped from the axis rather than left in to return `None`
    # forever, because a dead axis value is not a negative result about the gate:
    # it is budget spent on a cell that could never fire, and a neighbour the
    # robustness test counts as a failure for the wrong reason.
    grid = {"last": last, "signal": signal, "entry": entry,
            "common": common, "swing": swing,
            "gates": gate_choices(symbol, daily), "fades": fade_choices(daily)}

    out = {}
    for name, family in FAMILIES.items():
        if only is not None and name not in only:
            continue
        if family.scope == "intraday" and daily:
            continue
        if family.scope == "daily" and not daily:
            continue
        # The overnight regime needs a session to end and a bar fine enough that
        # the last fill before it is still the evening. `NIGHT_BAR_MAX` says
        # where that stops being true; above it the same rule would be buying
        # the afternoon and reporting the result as a gap study.
        if family.scope == "night" and (daily or (bar or tf.BAR_MINUTES) > NIGHT_BAR_MAX):
            continue
        if family.symbols and symbol not in family.symbols:
            continue
        if family.needs == "benchmark" and symbol not in BENCHMARK:
            continue
        # VIX is the US equity risk premium, not a universal fear index. Against
        # XAUAUD it is a loosely correlated macro series, and a family reading it
        # there would be testing a different and much weaker claim under the
        # same name.
        if family.needs == "vix" and (symbol not in VIX_FACTOR or not have_vix()):
            continue
        # A cost-aware family without the broker's minute table would read NaN
        # on every bar and fire never, which `select` would print as "no cell
        # passed" -- a sentence about the market that would be a fact about the
        # inputs. `resolve` already refuses such a symbol outright, so this is
        # the second lock rather than the first.
        if family.needs == "spread" and not has_broker_minutes(symbol):
            continue
        spec = family.build(p, grid)
        # Core strategies search ONE entry cut-off (the earlier); the choice was
        # noise. Creators keep both: it is their only ordered axis, and without
        # one the neighbour test refuses every cell.
        if name not in CREATOR and len(spec.get("last_entry_minute", ())) > 1:
            spec["last_entry_minute"] = spec["last_entry_minute"][:1]
        if any(len(values) == 0 for values in spec.values()):
            continue
        out[name] = spec
    return out


def exit_plan_for(mode, stop_distance, per_session):
    """`(target_distance, max_bars, trail_multiple)`, with day counts resolved.

    `days_N` is converted to bars here rather than in the axes, so "hold fifteen
    days" is fifteen days at every timeframe instead of fifteen bars that mean
    something different at each one.

    `nights_N` RESOLVES TO NOTHING, and that is not an oversight. An overnight
    position has no target, no trail and no bar count: it leaves at an open,
    which is an event in the session calendar rather than a price or a distance,
    so `backtest` carries it separately. Guarding the prefix here is what stops
    `exit_plan` falling through to its trailing-stop branch and reading
    `"nights_1"[6:]` as a 1.0 multiple -- which is a valid float, a plausible
    number, and completely wrong.
    """
    if mode.startswith("nights_"):
        return None, None, None
    if mode.startswith("days_"):
        return None, int(mode[5:]) * per_session, None
    return exit_plan(mode, stop_distance)


def nights_for(mode):
    """How many opens an overnight cell sleeps through, or `None`."""
    return int(mode[7:]) if mode.startswith("nights_") else None


def candidates(spec):
    cells = [dict(zip(spec, values))
             for values in itertools.product(*spec.values())]
    paired = "calm" in spec.get("vol_mode", ())
    return [cell for cell in cells if valid(cell)
            and not (paired and (cell["trend"] == "none") != (cell["vol_mode"] == "none"))]


# --------------------------------------------------------------------------- #
# engine
# --------------------------------------------------------------------------- #

def quantity(equity, price, stop_distance, realized, ctx, size=1.0):
    """MT5 lots for a `RISK_FRACTION` stop risk, volatility-throttled.

    Money per point is `multiplier` alone -- already USD, see `read_specs` --
    so a cross whose profit currency is not USD is sized in the same units as
    its P&L. `fx_to_usd` belongs on `margin_lot` below, where `price` really is
    quoted in the profit currency, and nowhere else. Returns 0.0 when
    the request lands under the broker's `volume_min`, which is a refusal rather
    than a rounding: that is what `fill_rate` measures, and on a small account it
    is the binding constraint rather than the edge.
    """
    spec = ctx["cfg"]
    money_per_point = spec["multiplier"]
    if money_per_point <= 0 or stop_distance <= 0:
        return 0.0
    risk = equity * RISK_FRACTION * size
    if realized and realized > 0:
        risk *= min(1.0, ctx["vol_target"] / realized)
    raw = risk / (stop_distance * money_per_point)
    margin_lot = (price * spec["contract_size"] * spec["fx_to_usd"]
                  * margin_fraction(spec.get("asset_class", "other"), spec.get("symbol")))
    ceiling = min(spec["volume_max"], equity / margin_lot) if margin_lot > 0 else 0.0
    step = spec["volume_step"]
    lots = math.floor(min(raw, ceiling) / step + 1e-10) * step
    return round(lots, 8) if lots + 1e-10 >= spec["volume_min"] else 0.0


def margin_fraction(asset_class, symbol=None):
    """Margin per unit of notional: the self-imposed `MARGIN_FRACTION` (a 4x
    ceiling) or the broker's own (`PROFILE['leverage']`, by symbol first, then
    class), whichever is larger. Every broker modelled so far is looser than 4x
    on every class, so this is `MARGIN_FRACTION` today; the broker term guards
    a tighter one."""
    table = PROFILE.get("leverage") or {}
    leverage = table.get(symbol) or table.get(asset_class)
    return max(MARGIN_FRACTION, 1.0 / leverage) if leverage else MARGIN_FRACTION


#: Bars between a signal being READ and the entry it produces being fillable.
#:
#: ZERO IS AN ASSUMPTION, NOT A NEUTRAL DEFAULT. Every sealed result in this
#: repository was measured at 0, which says bar `i` is in hand the instant it
#: closes and its entry goes on at bar `i+1`'s open. Live that is false: the
#: canon sleeves decide on VENDOR tables and Dukascopy's own publish lag is
#: about 1.3 minutes, so a 1m sleeve is still waiting for bar `i` when bar
#: `i+1` opens and cannot possibly trade it.
#:
#: `exness_latency` measures the real per-feed lag and re-runs the book across
#: this setting. Left at 0 the loop is byte-for-byte what it always was.
#:
#: SETTABLE FROM THE ENVIRONMENT because the book is re-run one SUBPROCESS per
#: lag. `exness_combined_strategies` memoises every sleeve's trades in process
#: and caches the imported ones on disk, and neither key mentions the lag; a
#: fresh process is the only way to be sure a run at lag 2 is not being served
#: lag 0's answer. Unset, this is 0 and nothing changes.
DECISION_LAG_BARS = int(os.environ.get("EXNESS_DECISION_LAG_BARS", "0"))

#: `{symbol: {bar_ts: spread_bp}}`, consulted at ENTRY instead of the symbol's
#: one constant. Filled by `install_fills` from the broker's own minute
#: bars, which every command here does before it scores anything.
#:
#: WHY A CONSTANT WAS EVER ACCEPTABLE, AND WHY IT IS NOT. A constant charges one
#: median spread per symbol, sampled over seven days of terminal history, at
#: every hour of every day a family trades. That is fine if a family's entries
#: are spread evenly through the session and pathological if they are not -- a
#: breakout family that fires on the open pays the open's spread, which is not
#: the median of the day. The constant cannot see the difference; this can.
TICK_SPREAD_BP = {}

#: `{symbol: {bar_ts: price}}` -- what the account actually got in, and out.
#:
#: Same fall-back rule as the spread map and the same reason: a bar the broker's
#: minute table does not reach keeps the bar's own open rather than being
#: skipped or zeroed. Filled by `install_fills`.
ENTRY_PRICE = {}
EXIT_PRICE = {}
#: `{bar_ts: price}` for a FundedNext rollover flatten before 17:00 (see
#: `FLATTEN_LEAD_SECONDS`).
FLATTEN_PRICE = {}

#: FUNDEDNEXT CLOSES BEFORE ITS 17:00 BREAK. A session window that ends at the
#: 17:00 rollover (`closed == 1439`, 16:59 New York) has no candle at its close,
#: so it flattened on its last candle once that CLOSED -- 17:00:05, inside
#: FundedNext's daily break: FX keeps quoting but refuses every order
#: 17:00-~17:15, and live logged `[Market closed]` until 17:20 (2026-10-21).
#: The runtime now closes every such FundedNext position on the clock just
#: before 17:00 (`flatten_lead_seconds`), all at once
#: (`live::portfolio::flatten_before_rollover`), and the backtest prices it at that minute plus the bridge queue -- no feed lag, the
#: close waits on no bar. A last candle the clock cannot see (a feed that stops
#: early) keeps the ordinary exit.
FLATTEN_LEAD_SECONDS = 120
#: As late as each market takes an order (`FUNDEDNEXT_CLOSED`): FX stops at
#: 16:55, so 16:54:00; gold and ustec trade to 17:00 and quote through 16:59,
#: so 16:58:00; us500 stops quoting at ~16:57 (16:56 on some Fridays), so
#: 16:56:00.
FLATTEN_LEAD_BY_SYMBOL = {"us500": 240}
FLATTEN_LEAD_FX_SECONDS = 360
#: THE5ERS: FX quotes to 16:54 (last M1 bar 23:54 server), so 16:54:00 like
#: FundedNext; metals, indices and oil stop quoting at 16:49 (last bar 23:49
#: server), so 16:49:00 -- 660 s before 17:00. Read off its M1 2026-10-19..11-06.
THE5ERS_FLATTEN_LEAD_SECONDS = 660
THE5ERS_FLATTEN_LEAD_FX_SECONDS = 360


def flatten_lead_seconds(symbol):
    if BROKER == "the5ers":
        return (THE5ERS_FLATTEN_LEAD_FX_SECONDS if _is_fx_pair(symbol)
                else THE5ERS_FLATTEN_LEAD_SECONDS)
    if symbol in FLATTEN_LEAD_BY_SYMBOL:
        return FLATTEN_LEAD_BY_SYMBOL[symbol]
    return FLATTEN_LEAD_FX_SECONDS if _is_fx_pair(symbol) else FLATTEN_LEAD_SECONDS
















#: Refuse an entry whose own minute's spread sits above this percentile of its
#: recent range, or `None` to take every entry. An OVERLAY on any family, set
#: by the study that asks whether skipping the dear bars helps a rule that
#: already has an edge -- see `backtest`.
ENTRY_MAX_SPREAD_RANK = None

#: STRICT LIVE MODEL. Off, a bar the broker's minute table does not reach is
#: filled at the vendor open with the constant spread -- the idealised fill --
#: which is 15% of ETHUSD's in-sample bars at 5m. On, a signal whose fill bar
#: has no live entry price is not taken at all, so every trade the run books
#: was priced the way the account fills. It is not counted as a signal either,
#: so `fill_rate` still measures lot granularity alone. Off is every sealed
#: result; set from the environment so spawned workers see it.
FILLS_ONLY = os.environ.get("EXNESS_FILLS_ONLY") == "1"
#: Broker-side SL/TP: `stop`/`target` fill at the level intrabar, not one bar late.
BROKER_STOPS = os.environ.get("CFD_BROKER_STOPS") == "1"

#: Which broker's fill path prices the run -- a module name under
#: `sandbox/research/fill_models/`. Set from the environment so spawned workers
#: see it; `exness` is every sealed result.
FILL_MODEL = os.environ.get("EXNESS_FILL_MODEL", BROKER)

#: A `multiday` position's open profit counts toward the PEAK its drawdown is
#: measured from, not only toward the trough.
#:
#: Off, the peak moved only when a trade CLOSED, so a hold that ran up and gave
#: most of it back before its trail hit booked no drawdown for the give-back:
#: marked 1,100 then closed at 1,010 read as 0% where the account was 8.2% off
#: its high. That is the one number the `MAX_DD` gate reads, and it read low on
#: exactly the trailing exits the swing grid is built on. Measured 2026-09-25
#: over the 412 sealed swing winners (jp225 and hk50 aside): in-sample drawdown
#: +1.3 points on average and up to +5.7, and 49 of them fail the 20% gate once
#: it is measured this way.
#:
#: ON BY DEFAULT because it is a measurement fix, not a design choice.
#: `EXNESS_MTM_PEAK=0` reproduces every swing seal written before it, which is
#: the only thing the old behaviour is still for. Set from the environment so
#: spawned workers see it, and recorded in the seal.
MTM_PEAK = os.environ.get("EXNESS_MTM_PEAK", "1") == "1"


def fill_model():
    """The `fill_models` module `FILL_MODEL` names."""
    import importlib  # noqa: PLC0415

    return importlib.import_module("new_sandbox.cfd_brokers")






#: Seconds from a bar closing to the runtime seeing it, per vendor, and which
#: vendor decides each symbol (copied from `sandbox/research/exness_latency`).
MEASURED_LAG_SECONDS = {"dukascopy": 0.6, "binance": 2.0, "exness": 5.0,
                        "databento": 1.0}
FEED = {
    "audusd": "dukascopy", "eurjpy": "dukascopy", "gbpjpy": "dukascopy",
    "gbpusd": "dukascopy", "usdjpy": "dukascopy", "jp225": "dukascopy",
    "uk100": "dukascopy", "ukoil": "dukascopy",
    "ethusd": "binance", "btc": "binance",
    "xalusd": "exness",
    "nq": "databento",
}


def feed_lag_seconds(symbol):
    """Seconds between a bar CLOSING and the runtime being able to act on it.

    Per vendor, never one number for all: the deciding table is Dukascopy for
    the FX and index names, Binance for the crypto, Exness's own feed for
    `xalusd`. `exness_latency` measures them and is the single place they are
    written down; a symbol it does not name is on the Dukascopy path, which is
    where every unlisted name in this universe actually sits.
    """
    return MEASURED_LAG_SECONDS[FEED.get(symbol, "dukascopy")]


def fill_maps(symbol, bar=None):
    """`(spread_bp, entry, exit)` by bar stamp -- the account's own fill path.

    THE THREE THINGS A BACKTEST FILL GETS WRONG, MEASURED RATHER THAN ASSUMED.
    Built with `cfd_brokers` fill readers off `exness_<broker>_1m`, which
    is the broker's own minute series and carries its own per-minute spread:

        spread   the quote in the minute the entry happened. MT5's M1 `spread`
                 column IS the median of the ticks inside that minute -- ratio
                 1.00x and correlation 0.956-1.000 over 105,000 matched minutes
                 -- so nothing is given up by reading it instead of the tick
                 tables, while the minute bars cover 2020-2026 and the tick
                 tables start 2026-01 with daily holes.
        entry    the bar's own open moved by the RATIO the broker's price
                 travelled over `feed_lag_seconds` plus `BRIDGE_QUEUE_SECONDS`.
                 A ratio and never the broker's absolute price: the family
                 DECIDES on a vendor table and is FILLED at Exness, and on
                 `ukoil` those are Dukascopy Brent against Exness UKOIL. Pasting
                 the broker's level in put the entry at one price level while
                 the stop and target stayed at another and read one sleeve at
                 +69.6% against a sealed +28.6%. The ratio cancels the level and
                 leaves the delay, which is the one thing being charged.
        exit     the same ratio at a longer delay: one WHOLE BAR plus that lag
                 and queue after the bar the exit fired on. There is no
                 broker-side stop on this account -- the MT5 payload has nowhere
                 to put one -- so the stop is a level the runtime watches and
                 can act on only when its candle rolls, and the order then
                 travels the same path an entry does.

    KEYED ON THE RUN'S OWN BAR SIZE, because the exit delay IS a bar. At 30m the
    exit lands half an hour after the level was breached; on `--bar-minutes
    1440` it lands the next day. A map built at one size is wrong at every
    other, so the cache key carries it.

    ON THE FULL SERIES, not the phase's. The map is a price lookup and not a
    result, so building it once at `validate` scope lets `select` read the same
    file rather than reducing two and a half million minute bars twice.

    Reduced once and cached on disk -- reading one symbol's minute table is
    about eight seconds, and fifteen spawned workers would otherwise each pay
    it.
    """
    bar = tf.BAR_MINUTES if bar is None else bar
    spec = INSTRUMENTS[symbol]
    table = broker_minute_table(symbol)
    lag = feed_lag_seconds(symbol)
    # v2: v1 read a shifted market's broker table six hours away
    #      (`fill_models.exness.clock_offset`), so every jp225, hk50
    #      and aus200 map in the cache is wrong and must not be reused.
    # v3: under `python -m` the fill model read a second, empty copy of this
    #      module (see the top of the file) and applied NO clock offset, so a
    #      map built by a command-line sweep could be six hours away again.
    # v4: a fourth map, the early session flatten (`FLATTEN_LEAD_SECONDS`).
    # v5: FundedNext minutes outside its trade session are not fills
    #      (`FUNDEDNEXT_CLOSED`).
    # The maps are built from `all_bars`, which is FundedNext's own series under
    # CFD_BROKER_SIGNALS=1 and the vendor's otherwise: the two modes never share.
    tag = "broker" if os.environ.get("CFD_BROKER_SIGNALS") == "1" else "vendor"
    key = (f"fills:{FILL_MODEL}:v7:lead{flatten_lead_seconds(symbol)}:{table}:{spec['table']}:{bar}m:{spec['warmup']}:"
           f"{spec['shift_hours']}:{lag}:{BRIDGE_QUEUE_SECONDS}:"
           f"{data._table_fingerprint([table, spec['table']])}"
           f"{':modelled-' + _model_tag(symbol) if modelled_cost(symbol) else ''}"
           f"{':24x5' if weekend_shut(symbol) else ''}"
           f":sig-{tag}")

    def build():
        lx = fill_model()
        bars = all_bars(symbol, "validate", bar)
        stamps = [row[TS] for row in bars]
        opens = {row[TS]: row[O] for row in bars}
        spreads = lx.spread_by_bar_1m(symbol, stamps)
        # Vendor signals: the fill is the BROKER's price (x the vendor/broker
        # basis of the previous NY day). Broker signals: the vendor IS the
        # broker, basis 1, the original ratio reader.
        price = (lx.price_by_bar_1m if tag == "broker" else lx.fn_price_by_bar_1m)
        entries = price(symbol, opens, lag + BRIDGE_QUEUE_SECONDS)
        exits = price(
            symbol, opens,
            lx.exit_delay_seconds(bars, lag, BRIDGE_QUEUE_SECONDS))
        flattens = price(
            symbol, opens,
            max(0, bar * 60 - flatten_lead_seconds(symbol)) + BRIDGE_QUEUE_SECONDS)
        lx.release_minutes()
        return spreads, entries, exits, flattens

    return data._cached(f"fills_{FILL_MODEL}_{symbol}_{label_bar(bar)}_{tag}", key,
                        build)


def install_fills(symbol, bar=None, quiet=False):
    """Put `symbol`'s fill maps where `backtest` reads them.

    CALLED BY EVERY COMMAND THAT SCORES SOMETHING, in the parent and again in
    each spawned worker -- the worker hits the same disk cache, so it costs a
    read rather than a reduction.

    The coverage line is printed rather than counted silently: a bar the broker
    table does not reach keeps the vendor open and the constant spread, so a
    figure below 100% means part of the window is still on the idealised fill
    and the study is that much kinder there than the account.

    COUNTED FROM THE FIRST SELECTION YEAR, NOT FROM THE FIRST BAR. The series
    carries warm-up years the study never trades in -- on `usdjpy` that is 2011
    onward against a broker table starting 2020 -- and counting those reported
    57% for a symbol whose holdout trades are 100% priced. The window that can
    contain a trade is the only one this question is about
    ([[trade-coverage-not-bar-coverage-decides-live-validity]]).
    """
    spreads, entries, exits, flattens = fill_maps(symbol, bar)
    TICK_SPREAD_BP[symbol] = spreads
    ENTRY_PRICE[symbol] = entries
    EXIT_PRICE[symbol] = exits
    FLATTEN_PRICE[symbol] = flattens
    # THE SELECTION WINDOW CANNOT START BEFORE THE COST DOES, and until this
    # was enforced the gate was asking the impossible. Every fill in this study
    # is now priced from `exness_<broker>_1m`, which starts 2020 on FX and
    # 2022-07-31 on the index CFDs -- while `first_full_year` was still 2018.
    # `passes` then required a cell to be profitable in six of seven years, four
    # of which HAVE NO MEASURED COST AT ALL and were scored on the idealised
    # fill. Cells were being refused on consistency across a seam in the cost
    # model rather than on their own record: sixteen cells at profit factor 1.2
    # or better over a hundred-plus trades, every one refused by
    # `positive_years`, on eight symbols.
    #
    # A YEAR COUNTS ONLY IF THE COST DATA STARTS BEFORE IT DOES, which is the
    # rule `coverage` already applies to the price table -- so a table opening
    # 2022-07-31 yields 2023 and a partial 2022 is warm-up, exactly as a partial
    # first price year is. Raised and never lowered: a symbol whose cost history
    # is longer than its price history keeps the price bound.
    if entries:
        first = datetime.fromtimestamp(min(entries), tz=timezone.utc)
        year = first.year + (0 if (first.month, first.day) <= (1, 7) else 1)
        spec = INSTRUMENTS[symbol]
        if year > spec["first_full_year"]:
            spec["first_full_year"] = year
    if not quiet:
        first = is_start(symbol)
        total = sum(1 for row in all_bars(symbol, "validate",
                                          tf.BAR_MINUTES if bar is None else bar)
                    if row[TS] >= first)
        priced = sum(1 for ts in entries if ts >= first)
        share = 100.0 * priced / total if total else 0.0
        print(f"{symbol} {label_bar(bar)}: {FILL_MODEL} fills from "
              f"{broker_minute_table(symbol)} -- {priced:,} of {total:,} "
              f"scoreable bars priced ({share:.0f}%), feed lag "
              f"{feed_lag_seconds(symbol):g}s + {BRIDGE_QUEUE_SECONDS:g}s "
              f"queue, exit one bar later", flush=True)
        if modelled_cost(symbol):
            print(f"  MODELLED COST: {broker_minute_table(symbol)} is too short, "
                  f"so the spreads before its first minute come from "
                  f"cfd_brokers modelled minutes -- screening only", flush=True)
        if share < 99.0:
            print(f"  {100 - share:.0f}% of the window predates "
                  f"{broker_minute_table(symbol)} and keeps the vendor open "
                  f"and the constant spread -- that part is still the "
                  f"idealised fill", flush=True)
    return spreads, entries, exits


#: Family name -> `fn(index, bars, ctx, params, side)`, True when an open
#: position should close at the next bar's open. Read only by cells whose
#: `exit_mode` is "signal"; no family in this module registers one.
EXIT_SIGNALS = dict(SOCIAL_EXIT_SIGNALS)

#: Off restores the plain bar-by-bar walk everywhere; see `_fire_table`.
FIRE_SKIP = os.environ.get("EXNESS_FIRE_SKIP", "1") == "1"
#: Signal settings whose firing bars a worker keeps. Cells arrive grouped by
#: signal setting (the exit/stop/filter axes vary fastest), so a small cache
#: is hit ~60 times per entry; the bound keeps memory flat across a family.
FIRE_CACHE_SIZE = 64
_FIRE_EXIT_AXES = frozenset(("exit_mode", "stop_day", "trend", "vol_mode",
                             "stop_multiple"))


#: Off keeps the skip to the `fb_`/`sb_` waves, as every seal before
#: 2026-09-27 was scored; on extends it to every pure signal (`pure_signals`).
FIRE_SKIP_ALL = os.environ.get("EXNESS_FIRE_SKIP_ALL", "1") == "1"
#: The holding skip (`_hold_scan`). Off until verified against the plain walk.
HOLD_SKIP = os.environ.get("EXNESS_HOLD_SKIP", "0") == "1"
_PURE = None


def _uses_state(fn):
    """True when a signal reads or writes its fifth argument, the state dict.

    Read off the bytecode, so a signal that hands `state` on to a helper counts
    as stateful too. Measured 2026-09-27: 114 of the 116 families in the window
    study never touch it; `orb` and `ib` build their opening range in it."""
    import dis        # noqa: PLC0415
    import inspect    # noqa: PLC0415
    names = list(inspect.signature(fn).parameters)
    if len(names) < 5:
        return False
    state = names[4]
    for op in dis.get_instructions(fn):
        value = op.argval
        if "FAST" in op.opname or "DEREF" in op.opname or "CLOSURE" in op.opname:
            if value == state or (isinstance(value, tuple) and state in value):
                return True
    return False


def pure_signals():
    """Families whose signal is a pure function of the bar index and the cell's
    SIGNAL axes, so the flat-account skip is exact for them.

    THE SKIP WAS SAFE BEYOND THE BAR-COUNT WAVES ALL ALONG. What it needs is a
    signal that keeps no state: then a bar the loop skips is a bar on which the
    signal would have returned `None` and changed nothing. A stateful one --
    `orb` accumulates its range only on the bars it is CALLED on, and the loop
    does not call it while a position is open or on a non-calm bar -- would
    see a different history under the skip, so it keeps the plain walk. The
    window study is ~190M cells; this is what made it fit in a day.
    """
    global _PURE
    if _PURE is None:
        _PURE = frozenset(
            name for name, entry in FAMILIES.items()
            if name.startswith(("fb_", "sb_"))
            or (FIRE_SKIP_ALL and not _uses_state(entry.signal)))
    return _PURE


def _hold_arrays(bars, ctx, closed):
    """`(highs, lows, closes, flat_at)` for `_hold_scan`, cached on `ctx`.

    `flat_at[i]` is the session-flatten test the exit block applies --
    `minute >= closed` or the last bar of its day -- precomputed once."""
    key = ("_hold", closed)
    hit = ctx.get(key)
    if hit is not None:
        return hit
    day_of, minute_of = ctx["day"], ctx["minute"]
    n = len(bars)
    flat_at = [minute_of[i] >= closed or i + 1 >= n or day_of[i + 1] != day_of[i]
               for i in range(n)]
    hit = ([b[H] for b in bars], [b[L] for b in bars], [b[C] for b in bars],
           flat_at)
    ctx[key] = hit
    return hit


def _hold_scan(index, position, arrays, risk_of, limit):
    """The first bar from `index` on which the exit block would act.

    MIRRORS THE EXIT BLOCK TEST FOR TEST. A bar is passed over only when the
    flatten, the stop, the target and the clock exit would all decline on it;
    on such a bar the block's one other effect is the trailing update, which
    is applied here with the same expressions in the same order. The bar that
    stops the scan is handed back untouched, so the ordinary code decides the
    exit and its precedence exactly as before. `limit` is the first bar at or
    past `hi`, where the loop stops anyway.
    """
    highs, lows, closes, flat_at = arrays
    side, stop, target = position["side"], position["stop"], position["target"]
    max_bars, opened, trail = (position["max_bars"], position["index"],
                               position["trail"])
    best = position["best"]
    j = index
    while j < limit:
        if flat_at[j]:
            break
        if side == 1:
            if lows[j] <= stop or (target is not None and highs[j] >= target):
                break
        elif highs[j] >= stop or (target is not None and lows[j] <= target):
            break
        if max_bars is not None and j - opened >= max_bars:
            break
        if trail is not None:
            risk = risk_of[j]
            if risk and present(risk):
                if side == 1:
                    best = max(best, closes[j])
                    stop = max(stop, best - trail * risk)
                else:
                    best = min(best, closes[j])
                    stop = min(stop, best + trail * risk)
        j += 1
    position["best"], position["stop"] = best, stop
    return j


def _fire_table(family, bars, ctx, params, signal_fn, start=0):
    """Sorted bar indices from `start` where `family`'s signal is not `None`,
    cached on `ctx`. Bars before `start` can never be traded, so they are not
    asked; `start` is part of the key."""
    if family in EVENT_FAMILIES:
        cut = params.get("last_entry_minute", 10 ** 6)
        minute = ctx["minute"]
        return sorted(i for i in _events(family, EVENT_FAMILIES[family], bars, ctx, params)
                      if i >= start and minute[i] <= cut)
    axes = (_FIRE_EXIT_AXES | {"stop", "stop_widen"} if family in CREATOR
            else _FIRE_EXIT_AXES)
    fast = VECTOR_FIRES.get(family)
    key = ((("social", family, start) if fast else (family, start))
           + (tuple(sorted((k, repr(v)) for k, v in params.items()
                           if k not in axes)),))
    cache = ctx.setdefault("_fire_cache", {})
    hit = cache.get(key)
    if hit is not None:
        return hit
    if fast is not None:
        if len(cache) >= FIRE_CACHE_SIZE:
            cache.pop(next(iter(cache)))
        hit = cache[key] = fast(bars, ctx, params, start)
        return hit
    state = {}
    fires = [i for i in range(start, len(bars))
             if signal_fn(i, bars, ctx, params, state) is not None]
    if len(cache) >= FIRE_CACHE_SIZE:
        cache.pop(next(iter(cache)))
    cache[key] = fires
    return fires


def backtest(family, bars, ctx, params, lo=None, hi=IS_END,
             initial=INITIAL_BALANCE, spread_bp=None, null_seed=None,
             include_trades=False, fill_bars=None, decision_lag=None,
             tick_spreads=None, entry_prices=None, exit_prices=None,
             broker_stops=None, signal_override=None):
    """Signals to sized trades over `[lo, hi)`.

    `signal_override` replaces the family's signal (the shift test in `why`);
    everything else -- filters, sizing, exits, fills -- stays the family's.

    TWO FEEDS, ONE CLOCK. `fill_bars` splits the series that DECIDES from the
    series that FILLS. Omitted, it is the ordinary single-feed backtest and
    every sealed result reproduces byte for byte. Supplied, it must be a list
    the same length as `bars` and on the same timestamps
    (`exness_broker_fills.aligned_fills` builds one), and then every price the
    loop pays or receives -- the entry open, the stop and target tests and
    their fills, the session and time-stop opens, the trailing close -- is read
    from it, while the signal, the context, the volatility and the stop
    DISTANCE stay on `bars`.

    That split is the whole point: the canon book signals off vendor tables
    (Dukascopy, Binance, Databento) and is executed at Exness, and those are
    not the same price series. Running the identical decisions against the
    broker's own bars measures what that difference costs instead of assuming
    it away.

    Ordering matches the Rust engine and every earlier pass: session flatten
    first, then stop, then target, then the time stop. A signal read on bar `i`
    fills at bar `i+1`'s open, enforced through `pending` -- consuming the same
    bar's close manufactures the fake edge recorded in
    [[entry-must-be-next-bar-open]]. At most one position at a time and one new
    entry per day.

    `decision_lag` pushes that fill further out, to bar `i+1+lag`'s open, which
    is what a feed that publishes late actually does to a sleeve. It defaults to
    `DECISION_LAG_BARS` (0, the sealed behaviour). The signal is still READ on
    bar `i` -- a late feed delays when a decision can be acted on, it does not
    change what the decision was -- and a pending entry still blocks a newer
    signal, because during the lag the strategy has not seen the newer bar
    either.

THREE HOLDING REGIMES. A `session` family is flattened at the close, as every
    family here always was. A `swing` family is not: it survives the close and
    exits only on its stop, target, trail or day count. That is a real difference
    in what is being tested rather than a setting -- a session family can capture
    at most one day of a move however right it is, so comparing `donchian` with
    `swing_donchian` reads whether an edge lives in the entry or in the holding.

    An `overnight` family holds NOTHING BUT the close-to-open leg. It enters at
    the open of the session's last fillable bar and leaves at the open one, two
    or three sessions later, counted in `session_index` so a Friday entry sleeps
    through the weekend as ONE night rather than three.

    THE NIGHT IS INVISIBLE TO THIS LOOP AND THE STOP IS CHECKED ANYWAY. `context`
    filters the bar list down to in-session rows, so between one close and the
    next open there are no bars for the stop test to see -- an overnight stop
    would be inert, and a regime whose entire exposure is unstopped would report
    gap risk as free. So at the first bar of every session an overnight position
    slept into, the stop is tested against `ctx["overnight"]`, the high and low
    of the out-of-session buckets, using the same
    `min(open, stop)`/`max(open, stop)` fill convention the intrabar test uses.
    That can only ever make a result worse.

    THE ASYMMETRY WITH `swing` IS DELIBERATE. Swing families have the same
    blindness and do NOT get this check, because they hold for days and their
    stop is live through every session in between -- and changing them would
    move every published swing result for the sake of a leg that is a small part
    of their exposure. For an overnight family it is the whole of it.

    On daily bars there is no session to flatten against, so every family holds
    by construction and the clock tests are skipped.

    RISK IS DAY-ANCHORED. `stop_day` is a fraction of the average true daily
    range, not a multiple of bar ATR, so the same cell means the same risk at
    every timeframe ([[bar-size-confound-is-stop-distance]]).

    THE FILL IS THE LIVE ONE UNLESS A CALLER SAYS OTHERWISE. `tick_spreads`,
    `entry_prices` and `exit_prices` each fall back to the module-level map
    `install_fills` filled for this symbol, so the spread charged is the
    broker's quote in the entry minute, the entry is the open moved by the
    feed's publish lag and the bridge queue, and the exit is a market order one
    whole bar later. Pass a map to override one, or `{}` to ask for the
    idealised bar fill back -- which is what `validate`'s cost sweep does, since
    a swept constant cannot move a bar whose real spread is already known.
    """
    spec = ctx["cfg"]
    symbol = ctx["symbol"]
    daily = ctx["daily"]
    hold = family_hold(family)
    # SESSION_ONLY collapses the three holding regimes into one: enter and exit
    # inside a single RTH, every family, every symbol. Set by operator
    # instruction 2026-08-29 -- "one day, one rth".
    #
    # THIS CHANGES WHAT THE SWING AND OVERNIGHT FAMILIES ARE, IT DOES NOT TUNE
    # THEM. `swing_donchian` exists to test whether an edge lives in the entry
    # or in the HOLDING, and an overnight family's entire exposure is the
    # close-to-open leg -- flattened at the close it has no position at all.
    # Their sealed parameters were selected while they could hold, so every one
    # of them is now an unselected cell and has to be re-tested before it is
    # trusted. On daily bars there is no session to flatten against, so the
    # switch cannot apply there and does not pretend to.
    overnight = not daily and hold == "overnight" and not SESSION_ONLY
    swing = daily or (hold in ("swing", "overnight") and not SESSION_ONLY)
    # `multiday` IS EXEMPT FROM SESSION_ONLY BY DECLARATION. That flag took the
    # holding away from every older swing family; this regime exists to hold,
    # and is priced with the rollover schedule and marked to market below.
    multiday = hold == "multiday"
    swing = swing or multiday
    per_session = ctx["periods"]["session"]
    lo = is_start(symbol) if lo is None else lo
    opened, closed = spec["session"]
    money_per_point = spec["multiplier"]
    # Hoisted like every other per-cell lookup. Both sides are resolved up front
    # because a family with a `side` axis takes both across the grid.
    financing = (financing_price(INSTRUMENTS[symbol], 1), financing_price(INSTRUMENTS[symbol], -1))
    equity = peak = initial
    maximum_dd = 0.0
    trades = []
    position = pending = None
    traded_day = None
    state = {}
    signals = fills = 0

    # Hoisted out of the loop. Each of these was a dict lookup per bar per cell,
    # and the profiler put 60% of a run inside this loop rather than in the
    # signals it calls, so the lookups themselves were the cost.
    atr_of = ctx["atr"]
    risk_of = ctx["risk"]
    realized_of = ctx["volatility"]
    calm_of = ctx["calm"]
    day_of = ctx["day"]
    minute_of = ctx["minute"]
    in_rth = ctx.get("in_rth")
    signal_fn = SIGNALS[family] if signal_override is None else signal_override
    lag = DECISION_LAG_BARS if decision_lag is None else int(decision_lag)
    if lag < 0:
        raise ValueError(f"decision_lag must not be negative: {lag}")
    # `None` unless a tick table has been loaded for this symbol, and then the
    # single lookup the entry block does. A bar with no tick coverage falls back
    # to the constant rather than to zero: the tick history starts 2026-01-01
    # and most of the study window is before it, so a missing quote is the
    # normal case and must not read as a free trade.
    by_ts = (tick_spreads if tick_spreads is not None
             else TICK_SPREAD_BP.get(symbol))
    spread_at = None if not by_ts else by_ts.get
    # AN OVERLAY, NOT A SIGNAL, and the distinction is the whole experiment.
    # Five families that read the spread as EVIDENCE were tested on twelve
    # symbols and two timeframes and none beat chance: 30/60 holdout wins at
    # 30m, and on daily not one could clear eight of twelve even in sample. So
    # the question changes from "does the spread predict returns" -- answered,
    # no -- to "does refusing the dear bars improve a rule that already works".
    # `ENTRY_MAX_SPREAD_RANK` refuses an entry whose own minute sits above that
    # percentile of its recent range, and leaves everything else alone. `None`
    # is every sealed result.
    rank_of = ctx.get("spread_rank") if ENTRY_MAX_SPREAD_RANK is not None else None
    # Same fall-back rule and the same reason: a bar the broker's minute table
    # does not reach keeps the bar's own open rather than being skipped or
    # zeroed. `ENTRY_PRICE` is what `install_fills` puts there, so every
    # command in this module fills the way the account does without threading
    # three maps through every call site; a caller that passes its own -- the
    # combined book does -- overrides it, and `{}` asks for the bar open back.
    by_entry = (entry_prices if entry_prices is not None
                else ENTRY_PRICE.get(symbol))
    entry_at = None if not by_entry else by_entry.get
    # THE EXIT IS A MARKET ORDER LIVE AND THIS IS THE ONLY PLACE THAT SHOWS IT.
    # There is no broker-side stop or target on this account: the MT5 order
    # payload carries no SL and no TP (`live_trade/src/live/mt5/bridge.rs` sends
    # `ORDER|id|action|symbol|volume|magic|deviation|ticket|created_at`), so a
    # stop is a price the RUNTIME watches and then acts on. It can only act
    # once the bar it is watching has COMPLETED, and the order then travels the
    # same publish lag and bridge queue an entry does.
    #
    # This loop, like the live runtime's own `family.rs`, books the idealised
    # `min(open, stop)`. That price is real in neither place -- it is what the
    # bar says, not what the account received. `exit_prices` says instead "the
    # market was HERE when the close actually landed", keyed by the bar the
    # exit fired on, and replaces the idealised fill wherever the tick tables
    # reach that moment. Absent -- and it is absent for every sealed result --
    # nothing moves.
    by_exit = (exit_prices if exit_prices is not None
               else EXIT_PRICE.get(symbol))
    exit_at = None if not by_exit else by_exit.get
    # A FundedNext session ending at the 17:00 rollover is closed just before 17:00 on
    # the clock, as the runtime sends it (`FLATTEN_LEAD_SECONDS`), so it never
    # lands in the break. Only on the installed maps: a caller passing its own
    # `exit_prices` keeps its own exit path.
    by_flatten = (FLATTEN_PRICE.get(symbol)
                  if exit_prices is None and BROKER in PROP_FIRMS else None)
    flatten_at = None if not by_flatten else by_flatten.get
    bar_span = tf.BAR_MINUTES
    # WHAT AN `sl`/`tp` ON THE ORDER WOULD BUY, and nothing else.
    #
    # `exit_prices` charges every exit as a late market order because that is
    # what this account does today -- the MT5 payload carries no stop, so the
    # runtime holds the level and can only act when its candle rolls. Set a
    # broker-side stop and that stops being true for the two exits that ARE
    # price levels: the broker triggers them intrabar, at the level, with no
    # reference to any bar clock or feed lag. Which is exactly the fill this
    # loop already books.
    #
    # So `broker_stops` exempts `stop` and `target` from the late fill and
    # leaves everything else on it. `session`, `time` and `night` are NOT price
    # levels -- they are the runtime deciding on a clock -- so they stay market
    # orders and stay late, which is why this is a partial recovery and never a
    # return to the sealed number.
    #
    # A TRAILING EXIT COUNTS AS A STOP AND THAT IS DELIBERATE. The trail is
    # recomputed at each bar's close and would live at the broker as a modify
    # on the position, so intrabar it sits at the level the last close set --
    # which is the level this loop tests against.
    # None = CFD_BROKER_STOPS (results/broker-stop/ vs non-broker-stop/ follow it too).
    if broker_stops is None:
        broker_stops = BROKER_STOPS
    broker_exits = frozenset(("stop", "target")) if broker_stops else frozenset()
    exit_mode = params["exit_mode"]
    nights = nights_for(exit_mode) if overnight else None
    # The regime is defined by the exit mode as much as by the declaration, so a
    # cell without one falls back to plain `swing` rather than comparing a
    # session count against `None` five thousand bars in.
    overnight = overnight and nights is not None
    session_of = ctx["session_index"]
    outside = ctx["overnight"]
    stop_day = params["stop_day"]
    # `accepts_vol` and `accepts_trend` resolved once instead of 1.4M times.
    vol_mode = params["vol_mode"]
    want_calm = None if vol_mode == "none" else (vol_mode == "calm")
    trend_mode = params["trend"]
    trend_of = (None if trend_mode == "none"
                else ctx["ema"][ctx["periods"]["trend"][trend_mode]])

    # Start at the first in-window bar instead of walking the warm-up years and
    # discarding them one `continue` at a time.
    # Against the PRECOMPUTED timestamp list. Building `[b[TS] for b in bars]`
    # here instead cost a fresh 37k-element list on every one of a job's 29,736
    # calls -- about a billion element copies to avoid a `continue` that was
    # nearly free, and it made the whole job 5% slower rather than faster.
    start = bisect.bisect_left(ctx["ts"], lo) if bars else 0
    if fill_bars is not None and len(fill_bars) != len(bars):
        raise ValueError("fill_bars must be aligned one-to-one with bars "
                         f"({len(fill_bars)} against {len(bars)})")
    # THE FLAT-ACCOUNT SKIP, for the bar-count waves only. While nothing is held
    # and nothing is pending, the only thing a bar can do is fire an entry, and
    # an `fb_`/`sb_` signal is a pure function of the bar index and the cell's
    # SIGNAL axes -- it reads `ctx["fb"]` and nothing else, keeps no state, and
    # ignores the exit, stop, trend and volatility axes. So the bars where it
    # fires are computed once per signal setting and shared by the ~60 cells
    # that differ only in how they exit, and the loop jumps from one firing
    # bar to the next instead of walking every bar of the day. Every bar it
    # skips is one on which the loop would have called the signal, got `None`
    # and done nothing else, so the statistics are identical to the plain walk.
    # Extended 2026-09-27 to every pure signal (`pure_signals`); the argument
    # above holds for any signal that keeps no state.
    fires = (_fire_table(family, bars, ctx, params, signal_fn, start)
             if FIRE_SKIP and signal_override is None and family in pure_signals()
             # An override may name its own firing bars (`_shifted`, for a
             # package with `WHY_CLOCK_SHIFT`); no other override does.
             else getattr(signal_override, "fires", None))
    n_bars = len(bars)
    # THE HOLDING SKIP, the same idea on the other side of the trade. While a
    # session position is open and nothing is pending, a bar can only exit it
    # or move its trailing stop, so `_hold_scan` walks the held bars in a tight
    # loop and stops on the first one where the exit block would act; that bar
    # then runs through the ordinary code. Off for every regime that holds
    # past the close or reads a second feed, where more happens per bar.
    # `exit_mode == "signal"`: the family's own exit rule (`EXIT_SIGNALS`),
    # read on each held bar's close and acted on at the next open. The holding
    # skip cannot see it, so it is off for those cells.
    exit_signal = EXIT_SIGNALS.get(family) if exit_mode == "signal" else None
    hold = None
    if (HOLD_SKIP and not swing and not overnight and fill_bars is None
            and exit_signal is None):
        hold = _hold_arrays(bars, ctx, closed)
        hold_limit = min(n_bars, bisect.bisect_left(ctx["ts"], hi))
    index = start - 1
    while True:
        index += 1
        if fires is not None and position is None and pending is None:
            at = bisect.bisect_left(fires, index)
            while at < len(fires) and day_of[fires[at]] == traded_day:
                at += 1
            if at >= len(fires):
                break
            index = fires[at]
        elif hold is not None and position is not None and pending is None:
            index = _hold_scan(index, position, hold, risk_of, hold_limit)
        if index >= n_bars:
            break
        bar = bars[index]
        # The execution feed. `bar` decides, `fbar` pays -- the same object when
        # no alternate feed was handed in, so the single-feed path is untouched.
        fbar = bar if fill_bars is None else fill_bars[index]
        ts = bar[TS]
        if ts >= hi:
            break
        day, minute = day_of[index], minute_of[index]
        # A `multiday` family watching the whole day may also DECIDE on any bar
        # the market prints: at 240m only one bar a day sits inside a US cash
        # session, and its fill bar is always past the bell.
        tradeable = (daily or (multiday and FULL_DAY)
                     or opened <= minute < closed)
        # 1970-01-01, day 0, was a Thursday.
        if ENTRY_DAYS is not None and (day + 3) % 7 not in ENTRY_DAYS:
            tradeable = False
        # The `off` window: no new position while the cash session is open.
        if in_rth is not None and in_rth[index]:
            tradeable = False

        if position is not None:
            side, price, reason = position["side"], None, None
            # FIRES ON THE LAST IN-SESSION BAR, NOT ON A FIXED MINUTE. The old
            # test was `minute >= closed`, which needs a bar to actually PRINT
            # at or after the configured close. On xalusd and xniusd the 30m
            # series stops at 13:30 while `INSTRUMENTS` closes them at 14:00, so
            # that bar existed on 34 of 411 days -- and on the other 92% the
            # flatten never fired at all. A session family then ran on its
            # trailing stop instead, holding a median of 20 hours and a maximum
            # of 35 days: 104 of xalusd:gated_fade's 120 exits were `stop` and
            # only 16 were `session`.
            #
            # Where the close bar does print -- uk100 99.8% of days, usdjpy
            # 99.8%, ukoil 97.4% -- the last in-session bar IS the bar at
            # `closed`, so those results are unchanged by construction. This can
            # only add flattens that were meant to happen, never move one.
            last_of_day = (index + 1 >= n_bars
                           or day_of[index + 1] != day)
            if not swing and (minute >= closed or last_of_day):
                price, reason = fbar[O], "session"
                # Only a window ending at the 17:00 rollover (`closed` 1439):
                # live closes it at 16:59:00 on the clock. `in_session` keeps
                # the bar AT any other close, which flattens there as before.
                if (flatten_at is not None and closed == 1439 and last_of_day
                        and minute < closed and minute + bar_span > closed):
                    reason = "session_early"
            else:
                stop = position["stop"]
                if overnight and session_of[index] != position["seen"]:
                    # First bar of a session this position slept into. The night
                    # it just came through has no rows in `bars`, so its extreme
                    # is read from the out-of-session buckets or the stop never
                    # gets a chance to fire at all.
                    position["seen"] = session_of[index]
                    window = outside.get(day)
                    breached = window is not None and (
                        window[1] <= stop if side == 1 else window[0] >= stop)
                    if breached:
                        price = min(fbar[O], stop) if side == 1 else max(fbar[O], stop)
                        reason = "stop"
                    elif position["seen"] - position["session"] >= position["nights"]:
                        price, reason = fbar[O], "night"
                if price is None and (
                        (side == 1 and fbar[L] <= stop)
                        or (side == -1 and fbar[H] >= stop)):
                    price = min(fbar[O], stop) if side == 1 else max(fbar[O], stop)
                    reason = "stop"
                elif price is None and position["target"] is not None:
                    target = position["target"]
                    if (side == 1 and fbar[H] >= target) or (side == -1 and fbar[L] <= target):
                        price = max(fbar[O], target) if side == 1 else min(fbar[O], target)
                        reason = "target"
                if (price is None and position["max_bars"] is not None
                        and index - position["index"] >= position["max_bars"]):
                    price, reason = fbar[O], "time"
                if (price is None and exit_signal is not None
                        and index - 1 >= position["index"]
                        and exit_signal(index - 1, bars, ctx, params, side)):
                    price, reason = fbar[O], "signal"
            trail_risk = risk_of[index]
            if (price is None and position["trail"] is not None
                    and trail_risk and present(trail_risk)):
                # Trailed on the daily range for the same reason the stop is:
                # a trail in bar-ATR would tighten every time the bar got finer.
                risk = trail_risk
                if side == 1:
                    position["best"] = max(position["best"], fbar[C])
                    position["stop"] = max(position["stop"],
                                           position["best"] - position["trail"] * risk)
                else:
                    position["best"] = min(position["best"], fbar[C])
                    position["stop"] = min(position["stop"],
                                           position["best"] + position["trail"] * risk)
            elif price is not None:
                # Applied to every reason the account sends as a market order.
                # With `broker_stops` the price levels are held at the broker
                # and keep the idealised fill; the clock-driven exits do not.
                if reason == "session_early":
                    price, reason = flatten_at(ts, price), "session"
                elif exit_at is not None and reason not in broker_exits:
                    price = exit_at(ts, price)
                gross = side * (price - position["entry"])
                # Two legs now: the spread, once, and financing for every
                # calendar night the position was actually open. A session
                # family spans no date boundary and so pays nothing here, which
                # is why every result sealed before this change is unaffected.
                nights = (rollover_charges(INSTRUMENTS[symbol], position["ts"], ts) if multiday
                          else financing_nights(position["ts"], ts))
                carried = (0.0 if multiday and SWAP_FREE
                           else nights * financing[0 if side == 1 else 1])
                points = (gross - cost_price(INSTRUMENTS[symbol], position["entry"],
                                             position["spread_bp"])
                          - carried)
                pnl = points * position["lots"] * money_per_point
                equity += pnl
                peak = max(peak, equity)
                maximum_dd = max(maximum_dd, (peak - equity) / peak if peak > 0 else 1.0)
                trades.append({
                    "entry_ts": position["ts"], "exit_ts": ts, "side": side,
                    "points": points, "gross": gross, "pnl": pnl,
                    "atr": position["atr"], "entry": position["entry"],
                    "bars": index - position["index"], "quantity": position["lots"],
                    "reason": reason, "nights": nights, "financing": carried,
                    # Carried so a portfolio can re-size this trade against a
                    # DIFFERENT equity than the one it was taken on. Without the
                    # stop distance and the volatility reading, a combined book
                    # can only sum standalone P&L streams, which hides half the
                    # drawdown ([[blend-model-understates-portfolio-drawdown]]).
                    "distance": position["distance"],
                    "realized": position["realized"]})
                position = None

        # MARKED TO MARKET, for the regime that holds for days. Every other
        # family books drawdown on closed trades alone, which is close enough
        # for a position that lives inside one session and badly wrong for one
        # that sits through a week ([[engine-drawdown-is-mark-to-market]]). The
        # open position is marked at the bar's close net of its entry cost.
        if multiday and position is not None:
            if "mtm_cost" not in position:
                position["mtm_cost"] = cost_price(INSTRUMENTS[symbol], position["entry"],
                                                  position["spread_bp"])
            open_points = (position["side"] * (fbar[C] - position["entry"])
                           - position["mtm_cost"])
            marked = equity + open_points * position["lots"] * money_per_point
            if MTM_PEAK:
                peak = max(peak, marked)
            if peak > 0:
                maximum_dd = max(maximum_dd, (peak - marked) / peak)

        if position is None and pending is not None and index >= pending["ready"]:
            # Fill at the next bar's open, or `lag` bars later than that when a
            # feed publishes late. Intraday that bar must still be in the SAME
            # session, so a signal on the last bar of the day is dropped rather
            # than filled at tomorrow's open -- and under a lag that drop is
            # itself part of the answer, because a late feed pushes some
            # entries off the end of their own session. On daily bars the next
            # bar is by definition the next day, so the same-day test would
            # reject every entry -- which it silently did until this was fixed.
            # Under `off` the FILL must land outside the session too, or a
            # signal on the last pre-open bar buys the opening print.
            # Outside `rth` the day's last bar is not fillable either: the broker
            # day's close (16:59) never prints as a bar, so the flatten fires
            # on the LAST bar -- and a fill landing on that same bar would be
            # carried through the rollover. Every sealed `rth` result keeps its
            # own rule.
            if ((in_rth is None or not in_rth[index])
                    and (daily or multiday
                         or (day == pending["day"] and minute < closed
                             and (window_of(spec) == "rth" or swing
                                  or (index + 1 < n_bars
                                      and day_of[index + 1] == day))))):
                # THE ONE PRICE A LATE FEED ACTUALLY CHANGES. `decision_lag`
                # can only move an entry by whole bars, which at the 30m canon
                # bar is a 30-minute quantum for a delay measured in seconds.
                # `entry_prices` says instead "you got in at THIS price", read
                # from the tick table at the open plus the real publish lag, and
                # is the only way to charge 78 seconds rather than 30 minutes.
                # Absent -- and it is absent for every sealed result -- this is
                # `fbar[O]` and nothing moves.
                fill_price = (fbar[O] if entry_at is None
                              else entry_at(ts, fbar[O]))
                lots = quantity(equity, fill_price, pending["distance"],
                                pending["realized"], ctx, pending["size"])
                # THE STOP AND THE RISK UNIT ARE THE SAME NUMBER UNLESS A CELL
                # SAYS OTHERWISE, and that identity is what made the late-exit
                # bleed unavoidable. Measured on jp225 over 1,660 matched
                # trades, a stop exit costs 5.61 points a trade under the live
                # fill model against 1.58 for a clock exit and 0.000 for the
                # session flatten -- because the account holds no broker-side
                # stop, so the runtime watches the level and sends a market
                # order a whole bar later.
                #
                # The obvious answer, widening the stop, does not work while
                # `quantity` derives lots from that same distance: the position
                # shrinks until the broker's lot floor refuses it, measured at
                # 100% fill collapsing to 12% across stop_day 0.2 to 2.0.
                #
                # `stop_multiple` separates them. Lots stay sized on
                # `distance`, and the stop is placed `stop_multiple` times
                # further out, so the cell trades fewer stop-outs at a larger
                # loss each. THAT IS MORE RISK PER TRADE, NOT LESS -- a 2.0
                # cell risks twice `RISK_FRACTION` when the stop is actually
                # reached -- and it is in the grid to be measured rather than
                # because it is safe. Absent, it is 1.0 and every sealed result
                # is untouched.
                stop_distance = pending["distance"] * params.get(
                    "stop_multiple", 1.0)
                if lots > 0:
                    # The TARGET still keys on the risk unit, not on the
                    # widened stop: `rr_2` means twice what the trade risked by
                    # its own sizing, which is what every other family in the
                    # study means by it and what keeps the axis comparable.
                    if exit_mode.startswith("level"):
                        # A price level the signal named: a number, or a dict
                        # keyed by the suffix (`level_mid` -> "mid").
                        own = pending.get("target")
                        if isinstance(own, dict):
                            own = own.get(exit_mode[6:] or "far")
                        target = (own if own is not None and present(own)
                                  and own > 0 else None)
                        max_bars = trail = None
                    elif exit_mode == "signal":
                        target = max_bars = trail = None
                    else:
                        target, max_bars, trail = exit_plan_for(
                            exit_mode, pending["distance"], per_session)
                    side = pending["side"]
                    position = {
                        "side": side, "entry": fill_price, "ts": ts,
                        "index": index,
                        "lots": lots, "atr": pending["atr"],
                        "stop": fill_price - side * stop_distance,
                        "target": (None if target is None
                                   else fill_price + side * target),
                        "max_bars": max_bars, "trail": trail,
                        "best": fill_price,
                        "distance": pending["distance"],
                        "realized": pending["realized"],
                        # RESOLVED AT ENTRY, NOT AT EXIT. The cost is the
                        # spread this position actually crossed when it opened;
                        # reading the tick table at exit time would charge it a
                        # quote from hours later, on the wrong side of whatever
                        # move it just traded.
                        "spread_bp": (spread_bp if spread_at is None
                                      else spread_at(ts, spread_bp)),
                        # Both stay `None` outside the overnight regime; the
                        # exit block only reads them when `overnight` is set.
                        "session": session_of[index] if overnight else None,
                        "seen": session_of[index] if overnight else None,
                        "nights": nights}
                    traded_day = day
                    fills += 1
            pending = None

        if (position is None and pending is None and traded_day != day
                and tradeable
                and (rank_of is None or (present(rank_of[index])
                                         and rank_of[index] <= ENTRY_MAX_SPREAD_RANK))
                and (want_calm is None or calm_of[index] == want_calm)):
            side = signal_fn(index, bars, ctx, params, state)
            # A signal may return `(side, distance)` to place its own stop --
            # a structural level such as a candle's extreme -- instead of the
            # day-anchored `stop_day * risk`. Lots are then sized on that
            # distance, so the trade still risks `RISK_FRACTION`. Every family
            # in this module returns a bare side; `cfd_tt_families` uses it.
            # A third element names a target distance (or a dict of them) for
            # `level*` exit modes; see the fill block.
            # A fourth element is a `size`: a multiple of the risk `quantity`
            # sizes for (None = 1.0); the stop stays at the distance.
            own_distance = own_target = own_size = None
            if isinstance(side, tuple):
                side, own_distance, own_target, own_size = (side + (None, None, None))[:4]
            if side is not None and null_seed is not None:
                side = random_side(ts, null_seed)
            atr, realized = atr_of[index], realized_of[index]
            risk = risk_of[index]
            # `present` on every one of these. NaN is TRUTHY, so `atr and risk`
            # alone lets a missing reading through -- and it then flows into
            # `distance`, `quantity` and the stop, where it stops being
            # recoverable. This is the guard that matters most in the module.
            if (side is not None and atr and present(atr)
                    and risk and present(risk) and present(realized)):
                if trend_of is None:
                    accepted = True
                else:
                    reference = trend_of[index]
                    accepted = reference is not None and (
                        bar[C] > reference if side == 1 else bar[C] < reference)
                if accepted and FILLS_ONLY and by_entry is not None:
                    ready = index + 1 + lag
                    accepted = (ready < len(bars)
                                and bars[ready][TS] in by_entry)
                if accepted:
                    # Counted only after every strategy filter has accepted, so a
                    # failure from here to entry is lot granularity alone -- which
                    # is exactly what fill_rate is meant to expose.
                    signals += 1
                    distance = (own_distance if own_distance is not None
                                and present(own_distance) and own_distance > 0
                                else stop_day * risk)
                    pending = {"side": side, "day": day, "atr": atr,
                               "distance": distance, "target": own_target,
                               "size": (own_size if own_size is not None
                                        and present(own_size) and own_size > 0
                                        else 1.0),
                               "realized": realized,
                               "ready": index + 1 + lag}

    result = summarize(trades, maximum_dd, equity, initial)
    result["annual"] = annual_detail(trades, initial)
    result["signals"] = signals
    result["fills"] = fills
    result["fill_rate"] = round(100 * fills / signals, 1) if signals else 0.0
    if trades:
        bp = [1e4 * t["gross"] / t["entry"] for t in trades if t["entry"]]
        result["gross_bp_per_trade"] = round(statistics.fmean(bp), 4)
        result["breakeven_bp"] = round(statistics.fmean(bp), 4)
        result["long_share"] = round(sum(t["side"] == 1 for t in trades) / len(trades), 3)
        # Strip the return a mechanical rule with the same long/short mix and
        # holding period would earn from unconditional session drift.
        # The same for every cell over one window, so computed once per
        # context: it walked the whole series per cell, which on 5m FX was a
        # third of each backtest.
        drift_key = ("_drift", lo, hi, len(bars))
        mu = ctx.get(drift_key)
        if mu is None:
            window = [bar for bar in bars if lo <= bar[TS] < hi]
            moves = [1e4 * (b[C] - a[C]) / a[C]
                     for a, b in zip(window, window[1:]) if a[C] > 0]
            mu = statistics.fmean(moves) if moves else 0.0
            ctx[drift_key] = mu
        drift = statistics.fmean([t["side"] * t["bars"] * mu for t in trades])
        excess = [value - t["side"] * t["bars"] * mu for value, t in zip(bp, trades)]
        result["drift_bp_per_trade"] = round(drift, 4)
        result["edge_vs_drift_bp"] = round(statistics.fmean(excess), 4)
        if len(excess) > 1:
            sd = statistics.stdev(excess)
            result["edge_vs_drift_t_stat"] = (
                round(statistics.fmean(excess) / (sd / math.sqrt(len(excess))), 2)
                if sd else 0.0)
    if include_trades:
        result["trade_log"] = trades
    return result


# --------------------------------------------------------------------------- #
# selection
# --------------------------------------------------------------------------- #

#: How `choose` ranks the cells that clear every gate.
#:
#:   tstat    the per-trade t-statistic of the edge over drift
#:            (`edge_vs_drift_t_stat`), `quality` breaking ties
#:   growth   `quality` alone -- compounded growth -- which is how every seal
#:            before 2026-09-25 was chosen
#:
#: GROWTH PICKS THE LUCKIEST CELL, AND THE LUCKIEST CELL IS THE NOISIEST ONE.
#: `selection_study` scored every cell of 53 swing families on seven markets
#: at 240m, both windows, and a winner's in-sample growth ranked its holdout
#: return at Spearman -0.12 -- the more it made, the less it kept. Ranked on
#: the t-statistic instead, the SAME 185 families did +1.7 points better on the
#: holdout (t 2.47) at 15.1% mean drawdown against 18.3%, better on five of the
#: seven markets. The two it lost on are the two with an edge to lose (ethusd
#: -4.5 over 7 families, de40 -0.7 over 13), neither significant.
#:
#: IT DOES NOT MAKE A MARKET TRADEABLE. Five of the seven lost money on the
#: holdout under every rule tried, the whole grid included; that is a fact
#: about the market, and no ranking rescues it.
#:
#: Recorded in the seal, and `why` reads it back from there, so a coin-flip
#: null is always chosen by the rule its real winner was.
SELECT_RANKS = ("tstat", "growth", "plateau")
SELECT_RANK = os.environ.get("EXNESS_SELECT_RANK", "tstat")

#: THE WALK-FORWARD FILTER. A cell needs an edge t-stat of at least
#: `WF_MIN_TSTAT` and at least `WF_MIN_TRADES` trades: in sample to be picked
#: (`choose`), and out of sample in EVERY fold to survive (`walkforward`).
WF_MIN_TSTAT = 1.0
WF_MIN_TRADES = 30


def wf_passes(stat):
    """True when `stat` clears the walk-forward filter."""
    return bool(stat) and (stat.get("trades") or 0) >= WF_MIN_TRADES and (
        stat.get("edge_vs_drift_t_stat") or 0.0) >= WF_MIN_TSTAT
if SELECT_RANK not in SELECT_RANKS:
    raise SystemExit(f"EXNESS_SELECT_RANK={SELECT_RANK!r}; known: "
                     f"{', '.join(SELECT_RANKS)}")


def passes(symbol, stat, dd=MAX_DD):
    years = is_years(symbol)
    annual = stat["annual"]
    positive = sum(annual.get(str(y), {}).get("pnl", 0) > 0 for y in years)
    worst = max((annual.get(str(y), {}).get("max_dd_pct", 100) for y in years),
                default=100)
    return (stat["trades"] >= max(50, 25 * len(years))
            and stat["pf"] >= MIN_PROFIT_FACTOR
            and stat["max_dd_pct"] <= dd
            and positive >= min_positive_years(symbol)
            and worst <= ANNUAL_DD
            and stat.get("fill_rate", 0) >= MIN_FILL_RATE)


def quality(symbol, stat):
    if not passes(symbol, stat):
        return -math.inf
    returns = [stat["annual"].get(str(y), {}).get("return_pct", 0)
               for y in is_years(symbol)]
    return (100 * math.log(stat["final"] / INITIAL_BALANCE) + min(returns)
            + .25 * statistics.median(returns) - .5 * statistics.pstdev(returns))


def gate_report(symbol, results, spec, dd=MAX_DD):
    """Which clause of `passes` eliminated the grid, and what the best cell was.

    WHY THIS EXISTS. `select` prints `-` when no cell passes, and this module's
    own docstring already complains that such a line "reads like a finding about
    the market and is a fact about the code". It is worse than that under the
    live fill model: a family can be refused for a reason that has nothing to
    do with its thesis -- too few trades because the broker's minute table does
    not reach the early years, or one losing year in seven -- and the printed
    output cannot tell that apart from a rule with no edge.

    So every clause is counted separately over the whole grid, and the best
    cell by return is carried with its stats. A clause whose count equals the
    grid size is the binding one: it refused everything on its own.

    Counted independently rather than in sequence. A cascade would attribute
    every cell to whichever clause happens to be tested first, which is an
    artefact of the code's order and would point at the wrong constraint.
    """
    years = is_years(symbol)
    need_trades = max(50, 25 * len(years))
    need_years = min_positive_years(symbol)
    counts = dict.fromkeys(
        ("trades", "profit_factor", "max_dd", "positive_years", "annual_dd",
         "fill_rate"), 0)
    total = 0
    best = None
    for params in candidates(spec):
        stat = results.get(frozen(params))
        if stat is None:
            continue
        total += 1
        annual = stat["annual"]
        positive = sum(annual.get(str(y), {}).get("pnl", 0) > 0 for y in years)
        worst = max((annual.get(str(y), {}).get("max_dd_pct", 100)
                     for y in years), default=100)
        counts["trades"] += stat["trades"] < need_trades
        counts["profit_factor"] += stat["pf"] < MIN_PROFIT_FACTOR
        counts["max_dd"] += stat["max_dd_pct"] > dd
        counts["positive_years"] += positive < need_years
        counts["annual_dd"] += worst > ANNUAL_DD
        counts["fill_rate"] += stat.get("fill_rate", 0) < MIN_FILL_RATE
        if best is None or stat["return_pct"] > best[1]["return_pct"]:
            best = (params, stat, positive)
    if not total:
        return None
    report = {
        "cells": total,
        "requires": {"trades": need_trades, "positive_years": need_years,
                     "of_years": len(years), "max_dd_pct": dd,
                     "profit_factor": MIN_PROFIT_FACTOR},
        "refused_by": {k: v for k, v in sorted(counts.items(),
                                               key=lambda kv: -kv[1])},
        "binding": [k for k, v in counts.items() if v == total],
    }
    if best is not None:
        params, stat, positive = best
        report["best_by_return"] = {
            "params": params,
            "return_pct": stat["return_pct"], "max_dd_pct": stat["max_dd_pct"],
            "trades": stat["trades"], "pf": stat["pf"],
            "positive_years": positive,
            "fill_rate": stat.get("fill_rate"),
        }
    return report


def neighbours(params, spec, family=None):
    out = []
    for key, values in spec.items():
        if (key in CATEGORICAL or (family in CREATOR and key in SOCIAL_CATEGORICAL)
                or key in FAMILY_CATEGORICAL.get(family, ())):
            continue
        at = values.index(params[key])
        for j in (at - 1, at + 1):
            if 0 <= j < len(values):
                item = {**params, key: values[j]}
                if valid(item):
                    out.append(item)
    return out


def choose(symbol, family, results, bar=None, rank=None):
    """The winning cell of `family`, or `None`. `rank` is one of
    `SELECT_RANKS` and defaults to `SELECT_RANK`."""
    rank = SELECT_RANK if rank is None else rank
    spec = axes(symbol, bar)[family]
    ranked = []
    for params in candidates(spec):
        stat = results[frozen(params)]
        own = quality(symbol, stat)
        if not math.isfinite(own) or not wf_passes(stat):
            continue
        # The same cell with its discretionary filters switched off. A family
        # that only works once a trend and a volatility mask are applied has not
        # shown an entry edge, it has shown a filter. Swing cells carry a single
        # vol_mode, so `bare` is the cell itself and the test is vacuous there.
        bare = results.get(frozen({**params, "trend": "none",
                                      "vol_mode": spec["vol_mode"][0]}))
        if bare is None or bare["pnl"] <= 0 or bare["pf"] < 1:
            continue
        near = [results[frozen(p)] for p in neighbours(params, spec, family)]
        robust = [s for s in near if passes(symbol, s, NEIGHBOUR_DD)]
        if not near or len(robust) < math.ceil(.6 * len(near)):
            continue
        ranked.append((own, params, stat, len(robust), len(near)))
    if not ranked:
        return None
    if rank == "tstat":
        def key(item):
            return item[2].get("edge_vs_drift_t_stat") or 0.0, item[0]
    elif rank == "plateau":
        # The middle of a good plateau, not its luckiest spike: the MEDIAN
        # edge-over-drift t-stat of the cell and every valid neighbour (a
        # neighbour that failed to trade counts as 0), `quality` breaking ties.
        def key(item):
            params = item[1]
            values = [item[2].get("edge_vs_drift_t_stat") or 0.0]
            for p in neighbours(params, spec, family):
                s = results.get(frozen(p))
                values.append((s or {}).get("edge_vs_drift_t_stat") or 0.0)
            return statistics.median(values), item[0]
    else:
        def key(item):
            return item[0]
    score, params, stat, robust, total = max(ranked, key=key)
    return {"params": params, "in_sample": stat, "score": round(score, 6),
            "robust_neighbours": f"{robust}/{total}"}


_WORKER = {}


def worker_specs(symbol):
    """The resolved entries a worker needs: the symbol, and its benchmark if any.

    Resolved HERE, in the parent, so that a missing benchmark table fails once
    with a clear message before a pool starts rather than sixteen times inside
    spawned children whose tracebacks interleave.
    """
    out = {symbol: INSTRUMENTS[symbol]}
    reference = BENCHMARK.get(symbol)
    if reference is not None:
        out[reference] = register_series(reference, window_of(out[symbol]))
    return out


#: Memory a run may commit to worker processes, as `available - MEMORY_RESERVE`.
#:
#: THIS WAS A FLAT 35% OF AVAILABLE AND THAT WAS THE WRONG SHAPE. A fraction
#: throttles hardest exactly when the context is biggest, because a bigger
#: context means fewer workers AND those workers are the ones with the most bars
#: to walk. The FX pairs paid it twice: 60,000 bars against a stock's 11,000,
#: and 4 workers against a stock's 15. They took 19 minutes each where a stock
#: took 1.4 -- a 13x spread from a 5x difference in work.
#:
#: A fixed reserve is the honest model of the constraint. What the machine needs
#: is the OS and whatever the user has open; that is roughly constant,
#: not proportional to how big this study's arrays happen to be. Everything
#: above it is genuinely spare.
#:
#: 4 GB, because the store's own page cache runs to hundreds of megabytes and the box
#: has to stay usable -- the point of the guard is that a research job never
#: again takes the machine down ([[check-before-running-heavy-jobs]]).
MEMORY_RESERVE = float(os.environ.get("EXNESS_MEMORY_RESERVE_GB", "2.5")) * 1e9


def process_rss():
    """This process's working set in bytes, or `None` off Windows.

    Measured with `GetProcessMemoryInfo` rather than `tracemalloc`, and the
    difference is not academic: `tracemalloc` counts only Python-level
    allocations and put the second-wave context at 222 MB when the process was
    actually holding 317 MB. Sizing a worker pool off the smaller number is how
    fifteen workers came to need 4.8 GB while the estimate said 3.3.
    """
    try:
        import ctypes
        import ctypes.wintypes as wintypes

        psapi = ctypes.WinDLL("psapi", use_last_error=True)

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD),
                        ("PageFaultCount", wintypes.DWORD),
                        ("PeakWorkingSetSize", ctypes.c_size_t),
                        ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t),
                        ("PeakPagefileUsage", ctypes.c_size_t)]

        # The signatures are declared rather than left to ctypes' defaults. A
        # bare `windll` call returns `c_int`, which truncates the 64-bit process
        # pseudo-handle, and the call then fails silently -- returning `None`
        # here, which disables the cap and is exactly the failure this guard
        # exists to prevent.
        psapi.GetProcessMemoryInfo.argtypes = [
            wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE

        counters = Counters()
        counters.cb = ctypes.sizeof(Counters)
        if not psapi.GetProcessMemoryInfo(
                kernel32.GetCurrentProcess(),
                ctypes.byref(counters), counters.cb):
            return None
        return int(counters.WorkingSetSize)
    except Exception:                                   # pragma: no cover
        return None


def available_memory():
    """Bytes of physical memory currently free, or `None` if it cannot be read.

    Windows-only through `GlobalMemoryStatusEx`; anywhere else this returns
    `None` and the cap simply does not engage, which is the right failure --
    guessing a number would be worse than leaving the existing default alone.
    """
    try:
        import ctypes

        class Status(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong),
                        ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong),
                        ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong),
                        ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong),
                        ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

        status = Status()
        status.dwLength = ctypes.sizeof(Status)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return None
        return int(status.ullAvailPhys)
    except Exception:                                   # pragma: no cover
        return None


#: `CFD_CTX_SHARE=1` (default): the context `fit_workers` builds in the parent
#: anyway is pickled to a temp file and every pool worker loads it, instead of
#: each of ten workers spending ~65 s rebuilding the identical object (about a
#: quarter of a 15m cfd job's CPU, 2026-10-31). A pickle round trip is exact.
CTX_SHARE = os.environ.get("CFD_CTX_SHARE", "1") == "1"
_SHARED_CTX = {"path": None}
import atexit  # noqa: E402
atexit.register(lambda: _drop_shared_context())


def _share_context(held):
    """Write `held` (bars, ctx) for the next pool; drops any earlier file."""
    _drop_shared_context()
    if not CTX_SHARE:
        return
    import pickle      # noqa: PLC0415
    import tempfile    # noqa: PLC0415
    fd, path = tempfile.mkstemp(prefix="cfd_ctx_", suffix=".pkl")
    try:
        with os.fdopen(fd, "wb") as handle:
            pickle.dump(held, handle, protocol=pickle.HIGHEST_PROTOCOL)
    except Exception as exc:   # noqa: BLE001  (unpicklable -> workers rebuild)
        print(f"context share off: {exc!r}", flush=True)
        os.remove(path)
        return
    _SHARED_CTX["path"] = path


def _dump_worker_context(path):
    """Pool task: pickle this worker's freshly built (bars, ctx) to `path`."""
    if "error" in _WORKER:
        return False
    import pickle      # noqa: PLC0415
    with open(path, "wb") as handle:
        pickle.dump((_WORKER["bars"], _WORKER["ctx"]), handle,
                    protocol=pickle.HIGHEST_PROTOCOL)
    return True


def _fit_shared(symbol, phase, bar, only, workers):
    """`fit_workers` with a shared context: one throwaway worker builds the
    context exactly as every worker would and writes it to a temp file (so the
    parent never holds a fragmented copy for the whole stage), then a second
    one loads it and reports its own working set, which sizes the pool.
    None -> fall back to the parent-built path."""
    import tempfile    # noqa: PLC0415
    _drop_shared_context()
    fd, path = tempfile.mkstemp(prefix="cfd_ctx_", suffix=".pkl")
    os.close(fd)
    args = (symbol, phase, worker_specs(symbol), bar, only, None)
    try:
        with multiprocessing.Pool(1, _init_worker, (*args, None)) as builder:
            ok = builder.apply(_dump_worker_context, (path,))
        if not ok:
            raise RuntimeError("context build failed in the builder worker")
        _SHARED_CTX["path"] = path
        with multiprocessing.Pool(1, _init_worker, (*args, path)) as probe:
            measured = probe.apply(process_rss)
    except Exception as exc:   # noqa: BLE001
        print(f"context share off: {exc!r}", flush=True)
        _drop_shared_context()
        if os.path.exists(path):
            os.remove(path)
        return None
    free = available_memory()
    if not measured or free is None:
        return workers, None
    footprint = int(measured * 1.15)   # headroom for growth while scoring
    room = max(1, int((free - MEMORY_RESERVE) / footprint))
    return min(workers, room), footprint


def _shared_context_path():
    return _SHARED_CTX["path"]


def _drop_shared_context():
    path, _SHARED_CTX["path"] = _SHARED_CTX["path"], None
    if path and os.path.exists(path):
        os.remove(path)


def fit_workers(symbol, phase, bar, only, workers):
    """`workers`, reduced until the pool's contexts fit in memory.

    THIS EXISTS BECAUSE A SWEEP CRASHED A MACHINE. Windows `multiprocessing`
    spawns rather than forks, so there is no copy-on-write and every worker
    holds a complete private copy of the context. At fifteen workers and the
    full sixty-two-family context that is 3 GB resident and 3.6 GB at peak, and
    the box went down partway through the second symbol.

    The context is measured rather than estimated -- it is built once here in
    the parent anyway, since `prewarm` has to touch the same bars -- so the cap
    responds to the actual symbol, the actual timeframe and the actual family
    selection instead of to a constant somebody guessed once and never revisited.

    A machine with room keeps every worker it asked for. The cap only ever
    reduces.
    """
    free = available_memory()
    if free is None or process_rss() is None:
        return workers, None
    if CTX_SHARE:
        shared = _fit_shared(symbol, phase, bar, only, workers)
        if shared is not None:
            return shared
    # The context has to be ALIVE when the working set is read. Building it and
    # measuring after the call returns reports 65 MB for a context that really
    # costs 317, because CPython has already handed the arenas back -- and a cap
    # computed from that is no cap at all.
    held = context(symbol, phase, bar, only)
    footprint = process_rss()
    _share_context(held)
    del held
    gc.collect()
    if not footprint:
        return workers, None
    # WITH A SHARED CONTEXT a worker only unpickles the (trimmed) context, so
    # the parent's working set -- the full build, fragmented -- overstates it
    # 2-3x. One real worker is started and asked for its own working set.
    path = _shared_context_path()
    if path:
        with multiprocessing.Pool(1, _init_worker, (symbol, phase, worker_specs(symbol),
                                                    bar, only, None, path)) as probe:
            measured = probe.apply(process_rss)
        if measured:
            footprint = int(measured * 1.15)   # headroom for growth while scoring
        free = available_memory() or free
    # A spawned worker pays the whole working set, not a delta: it starts a
    # fresh interpreter, re-imports this module, and then builds its own copy.
    # The parent is holding one context of its own while this runs, so its
    # working set is already counted in what is no longer `free`.
    room = max(1, int((free - MEMORY_RESERVE) / footprint))
    return min(workers, room), footprint


def prewarm(symbol, phase, bar):
    """Pull every series this job needs ONCE, in the parent, before the pool.

    `_cached` is safe against fifteen workers cold-starting on the same entry --
    each stages its own temp file and swaps it in atomically -- but safe is not
    the same as cheap. Without this, every worker issues the same minute
    rollup over eleven years of one-minute bars and decodes the same row groups,
    so a cold symbol pays its load fifteen times over and the store serves
    fifteen identical scans. Warmed here, the children all hit the file.
    """
    all_bars(symbol, phase, bar)
    # The fill maps too, and for the same reason: reducing one symbol's minute
    # table is about eight seconds, and fifteen spawned workers would each pay
    # it cold. Built here, the children read the cache.
    #
    # BEFORE `fit_workers`, WHICH IS WHY THIS IS NOT AFTER THE BENCHMARK. That
    # function measures the parent's working set with a context alive and sizes
    # the pool from it, and each worker carries its own copy of these maps --
    # so they have to be resident when it reads, or the cap is computed against
    # a footprint the workers do not actually have.
    install_fills(symbol, bar)
    reference = BENCHMARK.get(symbol)
    if reference is not None:
        # RESOLVE IT FIRST. `all_bars` reads the spec out of `INSTRUMENTS`, and
        # a benchmark only lands there when something registers it. The full
        # sweep never noticed because `nq`, `es` and `btc` were themselves in
        # the symbol list and had already been resolved by `main`; running one
        # symbol on its own -- which is exactly what a scoped `why` does -- left
        # the benchmark unregistered and every command died with `KeyError:
        # 'nq'`. Registering here makes `prewarm` self-sufficient rather than
        # dependent on what else happens to be in the run.
        register_series(reference, window_of(INSTRUMENTS[symbol]))
        all_bars(reference, phase, bar)


def _init_worker(symbol, phase, specs, bar, only=None, window=None, ctx_file=None):
    """A spawned worker re-imports this module, so the resolved instruments AND
    the bar size have to be handed over explicitly. Without the bar the child
    would rebuild its context at the 30m default and quietly score a different
    timeframe from the one the parent asked for.

    `specs` is a dict rather than one spec because a `relative` family needs its
    benchmark resolved too, and letting each of sixteen workers re-derive that
    from the store would mean thirty-two extra table scans per job to reproduce
    something the parent already knows.

    `only` travels for the same reason the bar size does: without it the child
    builds the context for ALL sixty-two families, which is 201 MB against the
    60 MB a scoped run needs -- and fifteen of those is the difference between
    0.9 GB and 3.0 GB of resident memory.
    """
    tf.BAR_MINUTES = bar
    INSTRUMENTS.update(specs)
    # THE WINDOW HAS TO CROSS THE SPAWN OR IT IS NOT SET AT ALL. Windows
    # spawns rather than forks, so a child re-imports this module and gets
    # `IS_END` back at its declared value -- a parent that rebound it would be
    # scoring one window while every worker scored another, silently. Passed
    # explicitly and stored per worker instead.
    _WORKER["window"] = window
    # A spawned child re-imports this module, so `TICK_SPREAD_BP`, `ENTRY_PRICE`
    # and `EXIT_PRICE` come back EMPTY -- and empty means the idealised bar
    # fill, silently, in every worker while the parent scored the live one.
    # Re-installed here off the cache the parent's `prewarm` wrote.
    install_fills(symbol, bar, quiet=True)
    _WORKER["symbol"] = symbol
    # A raising pool initializer is respawned forever (a window with no bars
    # looped 6,541 workers for an hour): park the error and fail the first job.
    try:
        if ctx_file and os.path.exists(ctx_file):
            import pickle      # noqa: PLC0415
            with open(ctx_file, "rb") as handle:
                _WORKER["bars"], _WORKER["ctx"] = pickle.load(handle)
        else:
            _WORKER["bars"], _WORKER["ctx"] = context(symbol, phase, bar, only)
    except Exception as exc:   # noqa: BLE001
        _WORKER["error"] = f"{symbol} {bar}m context failed: {exc!r}"


#: `CFD_TRIAL_STREAMS=1`: every trial `select` scores also carries its weekly
#: return stream, and `select` writes them all to `<result>_trials.npz` -- the
#: trials x weeks matrix the overfit statistics need (CSCV / PBO, the deflated
#: Sharpe's trial variance; `new_cfd_families export`). Off: nothing changes.
TRIAL_STREAMS = os.environ.get("CFD_TRIAL_STREAMS") == "1"
WEEK = 7 * 86_400
#: Week buckets are counted from this Monday (UTC), so every file's columns line up.
WEEK_ORIGIN = int(datetime(2018, 1, 1, tzinfo=timezone.utc).timestamp())


def weekly_returns(trades, initial):
    """`{week index: sum of pnl / equity before the trade}` by exit week --
    compounding-neutral, so any sub-window of it reads the same whatever came
    before."""
    equity, out = initial, {}
    for t in sorted(trades, key=lambda t: t["exit_ts"]):
        week = (t["exit_ts"] - WEEK_ORIGIN) // WEEK
        out[week] = out.get(week, 0.0) + (t["pnl"] / equity if equity > 0 else 0.0)
        equity += t["pnl"]
    return out


def write_trial_streams(path, results):
    """`results` {family: {frozen params: stat}} -> one compressed npz:
    `<family>__keys` (params as JSON strings), `<family>__weeks` (week indexes),
    `<family>__r` (trials x weeks float32)."""
    arrays = {}
    for family, cells in results.items():
        keys = sorted(cells, key=repr)
        weeks = sorted({w for k in keys for w in (cells[k].get("weekly") or {})})
        col = {w: i for i, w in enumerate(weeks)}
        matrix = numpy.zeros((len(keys), len(weeks)), dtype=numpy.float32)
        for i, k in enumerate(keys):
            for w, r in (cells[k].get("weekly") or {}).items():
                matrix[i, col[w]] = r
        arrays[f"{family}__keys"] = numpy.array(
            [json.dumps(dict(k) if not isinstance(k, dict) else k, sort_keys=True,
                        default=_json_default) for k in keys])
        arrays[f"{family}__weeks"] = numpy.array(weeks, dtype=numpy.int32)
        arrays[f"{family}__r"] = matrix
    numpy.savez_compressed(path, **arrays)


def _evaluate(job):
    family, params, spread_bp, null_seed = job
    if "error" in _WORKER:
        raise RuntimeError(_WORKER["error"])
    # `(lo, hi)` when the caller asked for a window other than the selection
    # one -- `persistence_screen` scores the whole grid on the HOLDOUT, which
    # is the same cells over the other side of `IS_END`.
    window = _WORKER.get("window") or (None, IS_END)
    stat = backtest(family, _WORKER["bars"], _WORKER["ctx"], params,
                    lo=window[0], hi=window[1],
                    spread_bp=spread_bp, null_seed=null_seed,
                    include_trades=TRIAL_STREAMS)
    if TRIAL_STREAMS:
        stat["weekly"] = weekly_returns(stat.pop("trade_log"), INITIAL_BALANCE)
    # The family travels back with the result because every family's cells are
    # now dispatched in ONE pass; `frozen(params)` alone is not unique across
    # families, and `donchian` and `swing_donchian` really do produce identical
    # parameter dicts.
    return family, frozen(params), stat


def _dispatch(pool, jobs, workers, note=""):
    """Every cell of every family in a single pass, grouped by family on return.

    Dispatching family by family drained and refilled the pool 27 times a job.
    A 432-cell family at chunksize 32 is 13 chunks across 16 workers, so three
    workers sat idle through it and every family paid a ragged tail. One queue
    keeps all of them fed until the work is genuinely gone.

    The chunk size is derived from the queue rather than fixed: big enough to
    amortise dispatch, small enough that the final chunks cannot leave workers
    idle while one straggler finishes.
    """
    grouped = {}
    chunk = max(1, min(64, len(jobs) // (workers * 8) or 1))
    done = step = max(1, len(jobs) // 10)
    for index, (family, key, stat) in enumerate(
            pool.imap_unordered(_evaluate, jobs, chunksize=chunk), start=1):
        grouped.setdefault(family, {})[key] = stat
        if index >= done:
            done += step
            print(f"      {note}{100 * index // len(jobs):>3}% "
                  f"({index:,}/{len(jobs):,})", flush=True)
    return grouped


def label_bar(bar=None):
    bar = tf.BAR_MINUTES if bar is None else bar
    return ("1d" if is_daily(bar) else f"{bar}m") + (
        "-barlb" if BAR_LOOKBACKS else "")


def scope_tag(only):
    """A filename fragment naming the restriction, or `None` for a full sweep.

    A partial run MUST NOT overwrite a full one. `select` seals its output and
    `validate` reads that seal back, so a sweep restricted to one group writing
    to the unrestricted path would quietly replace a complete study with a
    ten-family slice that still looks sealed and complete. A group named on its
    own gets its own name; anything else is spelled out.
    """
    if only is None:
        return None
    for table in (ALIASES, GROUPS):
        for name, members in table.items():
            if set(members) == set(only):
                return name
    return "+".join(sorted(only))[:60]


def output_path(symbol, bar=None, only=None):
    tag = scope_tag(only)
    days = entry_days_tag()
    window = window_of(INSTRUMENTS[symbol])
    return os.path.join(
        RESULTS_OUT, f"{RESULT_PREFIX}_{symbol}_{label_bar(bar)}"
                 f"{'_' + tag if tag else ''}"
                 f"{'_days-' + days if days else ''}"
                 f"{'_win-' + window if window != 'rth' else ''}.json")


def _json_default(value):
    """NumPy scalars (an int64 trade count, a float64 level) as plain Python
    numbers, so a result file never fails to write at the end of a job."""
    if hasattr(value, "item"):
        return value.item()
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def seal(payload, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=_json_default)
    payload["seal_sha256"] = hashlib.sha256(canonical.encode()).hexdigest()
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, sort_keys=True, default=_json_default)
        handle.write("\n")


def select(symbol, workers, spread_bp=None, bar=None, only=None):
    bar = tf.BAR_MINUTES if bar is None else bar
    spec = INSTRUMENTS[symbol]
    specs = axes(symbol, bar, only)
    if not specs:
        print(f"{symbol} {label_bar(bar)}: no requested family runs here")
        return
    jobs = [(family, params, spread_bp, None)
            for family, axis in specs.items() for params in candidates(axis)]
    prewarm(symbol, "select", bar)
    workers, footprint = fit_workers(symbol, "select", bar, only, workers)
    print(f"{symbol} {label_bar(bar)}: {len(jobs):,} cells over "
          f"{len(specs)} families, {workers} workers"
          + (f", {footprint / 1e6:.0f} MB context each "
             f"({workers * footprint / 1e9:.1f} GB)" if footprint else ""),
          flush=True)
    with multiprocessing.Pool(
            workers, _init_worker,
            (symbol, "select", worker_specs(symbol), bar, only, None,
             _shared_context_path())) as pool:
        results = _dispatch(pool, jobs, workers)
    _drop_shared_context()
    if TRIAL_STREAMS:
        streams = output_path(symbol, bar, only)[:-len(".json")] + "_trials.npz"
        write_trial_streams(streams, results)
        print(f"trial streams -> {streams}", flush=True)
    family_rows = {}
    refusals = {}
    for family in specs:
        winner = choose(symbol, family, results.get(family, {}), bar)
        if winner is not None:
            winner["in_sample"] = {k: v for k, v in winner["in_sample"].items()
                                   if k != "weekly"}
        family_rows[family] = winner
        if winner is None:
            # WHY, not just that. See `gate_report`: a refused family is not a
            # result until the clause that refused it is named.
            report = gate_report(symbol, results.get(family, {}), specs[family])
            refusals[family] = report
            note = "-"
            if report:
                binding = ", ".join(report["binding"]) or min(
                    report["refused_by"], key=lambda k: -report["refused_by"][k])
                best = report.get("best_by_return") or {}
                note = (f"-  refused by {binding}; best cell "
                        f"{best.get('return_pct', float('nan')):+.1f}% "
                        f"dd {best.get('max_dd_pct', float('nan')):.1f}% "
                        f"n={best.get('trades', 0)} "
                        f"pf={best.get('pf', float('nan')):.2f}")
            print(f"{symbol:<8} {label_bar(bar):<4} {family:<16} {note}",
                  flush=True)
            continue
        print(f"{symbol:<8} {label_bar(bar):<4} {family:<16} "
              + (f"{winner['in_sample']['return_pct']:+.1f}% "
                 f"dd {winner['in_sample']['max_dd_pct']:.1f}% "
                 f"n={winner['in_sample']['trades']}"), flush=True)
    payload = {
        "sealed": True, "symbol": symbol, "asset_class": spec["asset_class"],
        "bar_minutes": bar, "timeframe": label_bar(bar),
        "scope": scope_tag(only) or "all",
        "protocol": {
            "family_groups": {f: FAMILIES[f].group for f in specs},
            "benchmark": BENCHMARK.get(symbol),
            "risk_unit": f"stop_day x average true daily range over "
                         f"{DAILY_RANGE_BARS} days -- timeframe invariant",
            "holding": {f: family_hold(f) for f in specs},
            # Absent from every older seal, all of which ranked on `growth`.
            "select_rank": SELECT_RANK,
            "account": PROFILE["account"],
            "broker": BROKER,
            "cost_model": PROFILE["cost_model"],
            # NAMED IN THE SEAL because a number scored on the idealised bar
            # fill and one scored on the account's own path are not comparable,
            # and an older sealed file carries neither of these keys.
            "execution": {
                "model": "live",
                "spread_at_entry": broker_minute_table(symbol),
                "bars_priced": len(ENTRY_PRICE.get(symbol) or {}),
                "feed_lag_seconds": feed_lag_seconds(symbol),
                "bridge_queue_seconds": BRIDGE_QUEUE_SECONDS,
                # True when unpriced bars were refused rather than filled
                # at the vendor open; absent from every older seal.
                "fills_only": FILLS_ONLY, "fill_model": FILL_MODEL,
                # Absent from every older seal. When set, fills before the
                # broker table's first minute are priced by
                # `fill_models.modelled_minutes`, not by real Exness data.
                "modelled_cost": (_model_tag(symbol) if modelled_cost(symbol)
                                  else None),
                "full_day": FULL_DAY,
                "swap_free": SWAP_FREE,
                # Absent from every older seal, all of which entered any day.
                "entry_days": entry_days_tag(),
                # Absent from every older seal, all of which traded `rth`.
                "window": window_of(spec),
                # Absent from every older seal, which measured a multiday
                # drawdown from closed-trade peaks only.
                "mtm_peak": MTM_PEAK,
                "financing": "multiday: 17:00 New York rollover schedule; "
                             "current swap rates for every year",
                "exit": "market order one whole bar + lag + queue after the "
                        "bar it fired on; no broker-side stop on this account",
            },
            "spread_bp": spec["spread_bp"] if spread_bp is None else spread_bp,
            "spread_quoted_at": spec["spread_quoted_at"],
            "slippage_bp": SLIPPAGE_BP,
            "total_cost_bp": cost_bp(INSTRUMENTS[symbol], spread_bp),
            "in_sample_years": list(is_years(symbol)),
            "holdout": f"{_is_end_date()} through "
                       f"{datetime.fromtimestamp(OOS_END, tz=timezone.utc).date()}",
            "initial_balance": INITIAL_BALANCE,
            "sizing": "1.5% volatility-throttled stop risk, MT5 lots, "
                      "4x notional ceiling",
            "contract": {k: spec[k] for k in (
                "broker", "multiplier", "contract_size", "tick_size",
                "tick_value", "volume_min", "volume_step", "volume_max",
                "currency_profit", "fx_to_usd")},
            "data": {k: spec[k] for k in ("table", "source", "first_row",
                                          "last_row", "warmup")},
            "session_minutes": list(spec["session"]),
            "shift_hours": spec["shift_hours"], "calendar": spec["calendar"],
            "candidate_counts": {f: len(candidates(a)) for f, a in specs.items()},
            "warning": spec["warning"],
        },
        "families": family_rows,
        #: Present only for families that selected nothing. A reader who sees
        #: `null` above needs the clause that did it, or the file says a family
        #: failed and cannot say at what.
        "refused": {k: v for k, v in refusals.items() if v},
    }
    seal(payload, output_path(symbol, bar, only))
    print(f"sealed {output_path(symbol, bar, only)}")


def rehydrate(params):
    """Restore the types a JSON round-trip flattens.

    JSON has no tuples, so `macd_set` -- a `(fast, slow, signal)` triple that
    indexes the precomputed histogram table -- comes back from a sealed file as
    a LIST, and a list cannot be a dict key. `validate` is the only path that
    reads params back off disk rather than holding the ones it searched, so it
    was the only place this fired, and it fired on every symbol.

    Converting every list back to a tuple is safe because no axis in the study
    is legitimately list-valued: the grid is built from tuples throughout.
    """
    return {key: tuple(value) if isinstance(value, list) else value
            for key, value in params.items()}


def validate(symbol, spread_bp=None, bar=None, only=None, held=None):
    bar = tf.BAR_MINUTES if bar is None else bar
    path = output_path(symbol, bar, only)
    with open(path, encoding="utf-8") as handle:
        payload = json.load(handle)
    expected = payload.pop("seal_sha256")
    payload.pop("validation", None)
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=_json_default)
    if hashlib.sha256(canonical.encode()).hexdigest() != expected:
        raise SystemExit("selection seal mismatch")
    install_fills(symbol, bar)
    bars, ctx = held or context(symbol, "validate", bar, only)
    validation = {}
    for family, winner in payload["families"].items():
        if winner is None:
            continue
        params = rehydrate(winner["params"])
        base = backtest(family, bars, ctx, params, lo=IS_END, hi=OOS_END,
                        spread_bp=spread_bp)
        # THE SWEEP SUPPRESSES THE MEASURED SPREAD AND NOTHING ELSE. A swept
        # constant cannot move a bar whose real spread is already known -- with
        # the map in place `COST_SWEEP_BP` would only reach the handful of bars
        # the broker table misses, and would print seven near-identical numbers
        # that read as robustness. `tick_spreads={}` asks for the constant back,
        # so the sweep is still the question it was: what a flat cost of `v` bp
        # would do. The lagged entry and the late market exit STAY, because they
        # are not a cost assumption.
        sweep = {str(v): backtest(family, bars, ctx, params, lo=IS_END,
                                  hi=OOS_END, spread_bp=v, tick_spreads={})
                 for v in COST_SWEEP_BP}
        validation[family] = {"oos": base, "cost_sweep_bp": sweep}
        print(f"{symbol} {label_bar(bar)} {family:<16} OOS {base['return_pct']:+.1f}% "
              f"dd {base['max_dd_pct']:.1f}% n={base['trades']} "
              f"PF={base['pf']:.2f} BE={base.get('breakeven_bp', 0):.2f} bp")
    payload["seal_sha256"] = expected
    payload["validation"] = validation
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, sort_keys=True, default=_json_default)
        handle.write("\n")






#: THE SHIFT TEST. Every survivor's own signal history, moved to other days.
#:
#: For each fold's out of sample the signal's decisions (side, own stop and
#: target) are read once on every bar, then the whole history is shifted by k
#: SESSIONS, wrapping round inside the same out-of-sample stretch, and run
#: through the engine again: same filters, sizing, exits and broker fills.
#: A shift keeps everything the signal is -- how often it fires, its long/short
#: mix, its runs of one side, its time of day -- and breaks only its alignment
#: with what the price did next. Because the shifted trades sit in the same
#: market with the same mix, drift and trend exposure are in the null as well,
#: with no model of them: what survives is timing and direction skill.
#:
#: Every shift from `WHY_MIN_SHIFT` to n - `WHY_MIN_SHIFT` sessions is run (a
#: nearer one would still share the signal's own trend), so each fold's null
#: is exact. Folds combine as the mean of their t-stats, the null as the mean
#: of one random shift per fold (`WHY_DRAWS` draws).
WHY_MIN_SHIFT = int(os.environ.get("CFD_WHY_MIN_SHIFT", "20"))
#: Benjamini-Hochberg false-discovery rate over the whole run (`run_summary`).
WHY_FDR = float(os.environ.get("CFD_WHY_FDR", "0.05"))
#: Above this many fold combinations the null is sampled instead of counted.
WHY_EXACT_MAX = 5_000_000


def why_p(real_by_fold, shifts_by_fold, seed):
    """p of the real mean OOS t-stat over folds against EVERY combination of
    one shift per fold (~48k with two folds, ~10M with three): p = (1 + combos
    whose mean >= real) / (1 + combos). Exact, so p reaches ~1/combos and a run
    of hundreds of tests can still clear `run_summary`'s correction."""
    folds = [sorted(f) for f in shifts_by_fold]
    target = sum(real_by_fold) - 1e-12
    total = math.prod(len(f) for f in folds)
    if total <= WHY_EXACT_MAX:
        last, rest = folds[-1], folds[:-1]
        hits = 0
        for combo in itertools.product(*rest):
            need = target - sum(combo)
            hits += len(last) - bisect.bisect_left(last, need)
        return (1 + hits) / (1 + total)
    rng = random.Random(seed)
    draws = WHY_EXACT_MAX
    hits = sum(sum(rng.choice(f) for f in folds) >= target for _ in range(draws))
    return (1 + hits) / (1 + draws)


def _decisions(family, bars, ctx, params, first):
    """`{bar index: signal value}` from `first` on: the signal asked on every
    bar with one running state, as `_fire_table` asks it."""
    if CLOCK_SHIFT and family in EVENT_FAMILIES:
        # An event strategy's signal IS a lookup in its event table
        # (`_event_signal`), so the table is read instead of asking every bar.
        cut, minute = params.get("last_entry_minute", 10 ** 6), ctx["minute"]
        events = _events(family, EVENT_FAMILIES[family], bars, ctx, params)
        return {i: _widen(events.get(i), params) for i in events
                if i >= first and minute[i] <= cut}
    signal_fn, state, out = SIGNALS[family], {}, {}
    for index in range(first, len(bars)):
        value = signal_fn(index, bars, ctx, params, state)
        if value is not None:
            out[index] = value
    return out


def _shifted(table, sessions, where, k, grid=None, q=0, days=None, minutes=None):
    """A signal that returns, on session j at minute m, what the real signal
    said on session j - k (wrapped) at the same minute.

    `q` (with `grid`, the session's bar minutes in order) also moves the clock:
    the decision comes from `q` bars earlier in the session, wrapped. A rule
    that fires at the same clock time every day is its own day-shifted copy, so
    the day shift alone could never reject it; the joint shift breaks both the
    day and the time of day. `q` = 0 is the original test."""
    position = {day: j for j, day in enumerate(sessions)}
    n = len(sessions)
    slot = {minute: g for g, minute in enumerate(grid)} if q else None

    def signal(index, bars, ctx, params, state):
        j = position.get(ctx["day"][index])
        if j is None:
            return None
        minute = ctx["minute"][index]
        if slot is not None:
            g = slot.get(minute)
            if g is None:
                return None
            minute = grid[(g - q) % len(grid)]
        source = where.get((sessions[(j - k) % n], minute))
        return None if source is None else table.get(source)
    if days is not None:
        # The bars this signal fires on, from the same mapping run forwards:
        # the decision of session s at slot g lands on session s + k at slot
        # g + q. It keeps no state, so `backtest` may jump between them
        # exactly as it does for a pure signal (`_fire_table`).
        fires = []
        for source in table:
            s = position.get(days[source])
            if s is None:
                continue
            minute = minutes[source]
            if slot is not None:
                g = slot.get(minute)
                if g is None:
                    continue
                minute = grid[(g + q) % len(grid)]
            target = where.get((sessions[(s + k) % n], minute))
            if target is not None:
                fires.append(target)
        signal.fires = sorted(fires)
    return signal




def _why_state():
    """This worker's out-of-sample session map, built once off its context."""
    state = _WORKER.get("why")
    if state is None:
        bars, ctx = _WORKER["bars"], _WORKER["ctx"]
        inside = [i for i, b in enumerate(bars) if IS_END <= b[TS] < OOS_END]
        state = _WORKER["why"] = {
            "sessions": sorted({ctx["day"][i] for i in inside}),
            "where": {(ctx["day"][i], ctx["minute"][i]): i for i in inside},
            "grid": sorted({ctx["minute"][i] for i in inside}),
            "first": max(0, inside[0] - 2_000),     # warm any running state first
            "tables": {}}
    return state


def _why_sessions():
    """How many out-of-sample sessions this worker's context holds."""
    if "error" in _WORKER:
        raise RuntimeError(_WORKER["error"])
    return len(_why_state()["sessions"])


def _why_eval(job):
    """One shifted out-of-sample run: `(family, k, edge t-stat over drift)`.
    The family's decisions are read once per worker and reused for every k."""
    family, params, k, spread_bp = job
    if "error" in _WORKER:
        raise RuntimeError(_WORKER["error"])
    bars, ctx, state = _WORKER["bars"], _WORKER["ctx"], _why_state()
    key = (family, frozen(params))
    table = state["tables"].get(key)
    if table is None:
        table = state["tables"][key] = _decisions(family, bars, ctx, params, state["first"])
    grid = state["grid"]
    # Every shifted run moves the clock by 1..len(grid)-1 bars, cycling with k.
    q = 1 + k % (len(grid) - 1) if CLOCK_SHIFT and k and len(grid) > 1 else 0
    stat = backtest(family, bars, ctx, params, lo=IS_END, hi=OOS_END, spread_bp=spread_bp,
                    signal_override=_shifted(
                        table, state["sessions"], state["where"], k, grid, q,
                        *((ctx["day"], ctx["minute"]) if CLOCK_SHIFT else ())))
    return family, k, stat.get("edge_vs_drift_t_stat") or 0.0


def check(symbol, workers, spread_bp=None, bar=None, only=None):
    """One fold's out of sample: `validate` the seals, then the shift test on
    `CFD_WF_TESTED` -- one context build and one worker sizing for both."""
    bar = tf.BAR_MINUTES if bar is None else bar
    tested = [f for f in os.environ.get("CFD_WF_TESTED", "").split(",") if f]
    prewarm(symbol, "validate", bar)
    workers, _ = fit_workers(symbol, "validate", bar, only, workers)
    path = _shared_context_path()
    if path:
        import pickle      # noqa: PLC0415
        with open(path, "rb") as handle:
            held = pickle.load(handle)
    else:
        held = context(symbol, "validate", bar, only)
    validate(symbol, spread_bp, bar, only, held=held)
    del held
    if tested:
        why(symbol, workers, spread_bp, tested, bar, only=only, fitted=True)
    _drop_shared_context()


def why(symbol, workers, spread_bp=None, requested=None, bar=None, only=None, fitted=False):
    """THE SHIFT TEST on this fold, for every sealed cell in `requested`.

    Every (strategy, shift) run is one job on the worker pool -- shift 0 is
    the real signal -- so the stage uses every core instead of one.
    Writes `{family: {"real": t, "shifts": {k: t}}}` (edge t-stat over drift,
    out of sample) to `CFD_WF_NULL`; `walkforward` combines the folds.
    """
    bar = tf.BAR_MINUTES if bar is None else bar
    with open(os.environ["CFD_WF_SEALED"], encoding="utf-8") as handle:
        sealed = json.load(handle)["families"]
    tested = {f: rehydrate(sealed[f]["params"]) for f in sorted(requested or sealed)
              if sealed.get(f)}
    scope = only if fitted else requested     # the context the workers hold
    if not fitted:
        prewarm(symbol, "validate", bar)
        workers, _ = fit_workers(symbol, "validate", bar, scope, workers)
    got = {f: {} for f in tested}
    with multiprocessing.Pool(
            workers, _init_worker,
            (symbol, "validate", worker_specs(symbol), bar, scope, None,
             _shared_context_path())) as pool:
        n_sessions = pool.apply(_why_sessions)
        shifts = list(range(WHY_MIN_SHIFT, n_sessions - WHY_MIN_SHIFT + 1))
        if not shifts:
            raise SystemExit(f"{symbol}: {n_sessions} out-of-sample sessions, "
                             f"too few to shift by {WHY_MIN_SHIFT}")
        jobs = [(f, params, k, spread_bp) for f, params in tested.items()
                for k in [0] + shifts]
        print(f"{symbol} {label_bar(bar)}: shift test, {len(tested)} strategies x "
              f"{len(shifts) + 1} runs = {len(jobs):,} backtests, {workers} workers", flush=True)
        chunk = max(1, min(32, len(jobs) // (workers * 8) or 1))
        for family, k, t in pool.imap_unordered(_why_eval, jobs, chunksize=chunk):
            got[family][k] = t
    if not fitted:
        _drop_shared_context()
    out = {}
    for family in tested:
        real = got[family][0]
        null = {k: got[family][k] for k in shifts}
        values = sorted(null.values())
        out[family] = {"real": real, "shifts": null}
        print(f"{symbol} {label_bar(bar)} {family:<16} real OOS t {real:+.2f}; "
              f"{len(values)} shifts: median {statistics.median(values):+.2f}, "
              f"95th {values[int(.95 * (len(values) - 1))]:+.2f}", flush=True)
    with open(os.environ["CFD_WF_NULL"], "w", encoding="utf-8") as handle:
        json.dump({"symbol": symbol, "bar_minutes": bar, "sessions": n_sessions,
                   "min_shift": WHY_MIN_SHIFT, "null": out}, handle, indent=2, sort_keys=True)
        handle.write("\n")


# --------------------------------------------------------------------------- #
# walk-forward
#
# The only search. Per (symbol, bar, window): for every fold of this broker
# (`BROKERS[...]["folds"]`), `select` on its in-sample years and `validate` on
# its out-of-sample stretch -- each a child process, because the split is read
# at import (`CFD_SPLIT`, `CFD_OOS_END`). A strategy SURVIVES when every fold
# picked a cell (t-stat >= 1, >= 30 trades in sample) and every fold's out of
# sample clears the same filter. `why` (coin flip) then runs on the survivors
# on every fold: their own signal history shifted to other days (`why`), for
# every candidate with a sealed cell in every fold. `run_summary` then applies
# Benjamini-Hochberg across the whole run; SURVIVOR = filter + significant.
# --------------------------------------------------------------------------- #

#: The folds this run uses: the walk-forward's (`walkforward`, results/wf/) or
#: the simple split's single fold "S" (`simplesplit`, results/ss/). Everything
#: below -- select, validate, filter, shift test, run summary -- is the same
#: code for both; a simple split is a walk-forward with one fold.
FOLDS = PROFILE["folds"] if PROTOCOL == "wf" else {"S": PROFILE["simple_split"]}

#: The protocol every walk-forward stage runs under (the live rules).
WF_ENV = {"CFD_BROKER_HOURS": "1", "EXNESS_FILLS_ONLY": "1",
          "EXNESS_HOLD_SKIP": "1", "CFD_TRIM_WARMUP": "1",
          "CFD_BALANCE": str(PROFILE.get("balance", 1000)),
          "PYTHONIOENCODING": "utf-8"}
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _fold_file(kind, symbol, bar, window, families, fold):
    """Where a fold's `select` (kind "") or `why` (kind "null_") writes."""
    first, _, last = FOLDS[fold][0].partition("-")
    tag = scope_tag(families)
    days = entry_days_tag()
    return os.path.join(
        RESULTS_OUT, f"{BROKER}_families_is{first}-{last or first}_{kind}{symbol}_{label_bar(bar)}"
                     f"{'_' + tag if tag else ''}{'_days-' + days if days else ''}"
                     f"{'_win-' + window if window != 'rth' else ''}.json")


def _wf_stage(stage, symbol, bar, window, families, fold, workers, sealed=None, null=None,
              tested=None):
    split, oos_end = FOLDS[fold]
    env = dict(os.environ)
    env.pop("TWOHOST_RUN", None)      # the whole walk-forward job is the shared unit
    for key, value in WF_ENV.items():
        env.setdefault(key, value)
    env.update(CFD_BROKER=BROKER, CFD_SPLIT=split, CFD_OOS_END=oos_end or "",
               CFD_RESULTS_DIR=RESULTS_OUT)
    env["CFD_WF_STAGE"] = stage
    if sealed:
        env.update(CFD_WF_SEALED=sealed, CFD_WF_NULL=null, CFD_WF_TESTED=",".join(tested or ()))
    cmd = [sys.executable, "-m", "new_sandbox.cfd_engine", "_stage", "--broker", BROKER,
           "--symbols", symbol, "--bar-minutes", str(bar), "--window", window,
           "--workers", str(workers)]
    if families is not None:
        cmd += ["--families", ",".join(sorted(families))]
    print(f"== {symbol} {label_bar(bar)} {window} fold {fold} ({split}) {stage}", flush=True)
    done = subprocess.run(cmd, cwd=_ROOT, env=env)
    if done.returncode != 0:
        raise RuntimeError(f"fold {fold} {stage} exited {done.returncode}")


def _cell(stat, oos):
    if not stat:
        return "-"
    text = f"{stat['return_pct']:+.1f}% {stat['max_dd_pct']:.1f}% {stat['trades']}"
    return text + (f" t{stat.get('edge_vs_drift_t_stat') or 0:+.1f}" if oos else "")


def walkforward(symbol, bar, window, only, workers):
    """Every fold, the filter, `why` on the survivors; writes and prints a summary.

    A fold whose in-sample years all predate the symbol's data (its first full
    year) is skipped: the symbol is judged on the folds it has (The5ers: five
    tables start in 2023, so they run folds B-D, out of sample 2024-2026)."""
    # The fill table can raise `first_full_year` (`install_fills`: a year counts
    # only once the cost data starts). Read that bound HERE, before choosing the
    # folds, or a fold whose years all predate the priced fills runs and its
    # stage dies in `is_years` (The5ers oil, 2026-11-20: fills priced from 2022+).
    install_fills(symbol, bar, quiet=True)
    first_year = INSTRUMENTS[symbol]["first_full_year"]
    folds = [k for k, (split, _) in FOLDS.items()
             if int(split.split("-")[-1]) >= first_year]
    for fold in folds:
        _wf_stage("select", symbol, bar, window, only, fold, workers)
    # Who gets shift-tested depends on the selections alone, so each fold's
    # validate and shift test run in one process on one context and one pool.
    sealed_in = {}
    for fold in folds:
        with open(_fold_file("", symbol, bar, window, only, fold), encoding="utf-8") as handle:
            for family, winner in (json.load(handle).get("families") or {}).items():
                sealed_in.setdefault(family, set()).add(fold) if winner else None
    tested = sorted(f for f, have in sealed_in.items() if have == set(folds))
    # CFD_WF_SKIP_SHIFT=1: no shift test in the search (a later screen runs its
    # own, e.g. `fundednext_combined screen`); `run_summary` then has nothing
    # from this job to correct.
    skip_shift = os.environ.get("CFD_WF_SKIP_SHIFT") == "1"
    for fold in folds:
        _wf_stage("validate", symbol, bar, window, only, fold, workers,
                  sealed=_fold_file("", symbol, bar, window, only, fold),
                  null=_fold_file("null_", symbol, bar, window, only, fold),
                  tested=[] if skip_shift else tested)
    rows = {}
    for fold in folds:
        with open(_fold_file("", symbol, bar, window, only, fold), encoding="utf-8") as handle:
            payload = json.load(handle)
        validation = payload.get("validation") or {}
        for family, winner in (payload.get("families") or {}).items():
            rows.setdefault(family, {})[fold] = {
                "params": winner and winner["params"],
                "in_sample": winner and winner["in_sample"],
                "out_of_sample": (validation.get(family) or {}).get("oos")}
    # EVERY candidate with a sealed cell in every fold is shift-tested, not
    # only those the filter keeps: the filter reads the same out-of-sample
    # data, so testing only its passers would bias the run-level correction.
    assert tested == sorted(f for f, by in rows.items()
                            if all((by.get(k) or {}).get("in_sample") for k in folds))
    filtered = {f for f in tested if all(wf_passes(rows[f][k]["out_of_sample"]) for k in folds)}
    tests = {}
    if tested and not skip_shift:
        nulls = {}
        for fold in folds:
            null_path = _fold_file("null_", symbol, bar, window, only, fold)
            with open(null_path, encoding="utf-8") as handle:
                nulls[fold] = json.load(handle)["null"]
        for family in tested:
            real = [nulls[k][family]["real"] for k in folds]
            shifts = [list(nulls[k][family]["shifts"].values()) for k in folds]
            tests[family] = {
                "p": why_p(real, shifts, f"{symbol}|{bar}|{window}|{family}"),
                "real_mean_t": round(statistics.fmean(real), 3),
                "shifts_per_fold": [len(x) for x in shifts]}
    summary = {
        "symbol": symbol, "bar_minutes": bar, "window": window, "broker": BROKER,
        "folds": {k: FOLDS[k] for k in folds},
        "filter": {"min_tstat": WF_MIN_TSTAT, "min_trades": WF_MIN_TRADES},
        "families": {f: {"folds": by, "filter_pass": f in filtered,
                         "shift_test": tests.get(f)}
                     for f, by in rows.items()}}
    tag = scope_tag(only)
    path = os.path.join(RESULTS_OUT, f"{BROKER}_{RUN_KIND}_{symbol}_{label_bar(bar)}"
                                     f"{'_' + tag if tag else ''}"
                                     f"{'_win-' + window if window != 'rth' else ''}.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(summary, handle, indent=2, sort_keys=True, default=_json_default)
        handle.write("\n")
    head = f"{'symbol':8} {'tf':4} {'family':22}"
    for k in folds:
        head += f" {'IS ' + k + ' ret dd n':>22} {'OOS ' + k + ' ret dd n t':>27}"
    print("\n" + head + "  result")
    for family, by in sorted(rows.items()):
        line = f"{symbol:8} {label_bar(bar):4} {family:22}"
        for k in folds:
            cell = by.get(k) or {}
            line += f" {_cell(cell.get('in_sample'), False):>22} {_cell(cell.get('out_of_sample'), True):>27}"
        test = tests.get(family)
        result = ((("filter ok" if family in filtered else "filter no")
                   + f", shift p={test['p']:.5f}") if test else "-")
        print(line + "  " + result)
    print(f"{RUN_KIND} -> {path}", flush=True)


def run_summary():
    """THE RUN-LEVEL VERDICT. Benjamini-Hochberg over every shift-tested
    candidate in `RESULTS_OUT` for this broker (all symbols, timeframes and
    windows): with m tests, rank p ascending and keep rank i while
    p <= i/m * `WHY_FDR`. A SURVIVOR clears the filter in every fold AND is
    significant here, so at most ~5% of survivors are expected to be flukes,
    however many jobs the run had. Writes `<broker>_<walkforward or simplesplit>_SURVIVORS.json`."""
    rows = []
    for path in sorted(glob.glob(os.path.join(RESULTS_OUT, f"{BROKER}_{RUN_KIND}_*.json"))):
        if path.endswith("_SURVIVORS.json"):
            continue
        with open(path, encoding="utf-8") as handle:
            job = json.load(handle)
        for family, entry in (job.get("families") or {}).items():
            if entry.get("shift_test"):
                rows.append({"symbol": job["symbol"], "bar_minutes": job["bar_minutes"],
                             "window": job["window"], "family": family,
                             "filter_pass": entry["filter_pass"],
                             "p": entry["shift_test"]["p"],
                             "real_mean_t": entry["shift_test"]["real_mean_t"],
                             "folds": entry["folds"]})
    m = len(rows)
    if not m:
        print("run summary: nothing was shift-tested")
        return
    rows.sort(key=lambda r: r["p"])
    q = 1.0
    for i in range(m - 1, -1, -1):          # BH q-values, monotone from the top
        q = min(q, rows[i]["p"] * m / (i + 1))
        rows[i]["q"] = round(q, 6)
    for r in rows:
        r["significant"] = r["q"] <= WHY_FDR
        r["survivor"] = r["significant"] and r["filter_pass"]
    survivors = [r for r in rows if r["survivor"]]
    out = os.path.join(RESULTS_OUT, f"{BROKER}_{RUN_KIND}_SURVIVORS.json")
    with open(out, "w", encoding="utf-8") as handle:
        json.dump({"broker": BROKER, "tests": m, "fdr": WHY_FDR,
                   "filter": {"min_tstat": WF_MIN_TSTAT, "min_trades": WF_MIN_TRADES},
                   "survivors": survivors, "all": rows},
                  handle, indent=2, sort_keys=True, default=_json_default)
        handle.write("\n")
    folds = list(FOLDS)
    print(f"\nRUN: {m} candidates shift-tested, {sum(r['significant'] for r in rows)} "
          f"significant at FDR {WHY_FDR}, {len(survivors)} survivors (also pass the filter)")
    head = f"{'symbol':8} {'tf':4} {'window':8} {'family':22}"
    for k in folds:
        head += f" {'IS ' + k + ' ret dd n':>22} {'OOS ' + k + ' ret dd n t':>27}"
    print(head + f" {'p':>9} {'q':>9}")
    for r in survivors:
        line = f"{r['symbol']:8} {label_bar(r['bar_minutes']):4} {r['window']:8} {r['family']:22}"
        for k in folds:
            cell = r["folds"].get(k) or {}
            line += (f" {_cell(cell.get('in_sample'), False):>22}"
                     f" {_cell(cell.get('out_of_sample'), True):>27}")
        print(line + f" {r['p']:9.5f} {r['q']:9.5f}")
    print(f"survivors -> {out}", flush=True)


# --------------------------------------------------------------------------- #
# cli
# --------------------------------------------------------------------------- #

def expand(argument):
    """`--symbols` accepts names, asset classes, or `all`."""
    if not argument or argument == "all":
        return list(UNIVERSE)
    out = []
    for token in argument.replace(" ", "").split(","):
        if not token:
            continue
        members = [s for s in UNIVERSE if CLASS.get(s) == token]
        out.extend(members or [token])
    return list(dict.fromkeys(out))


def report_coverage(symbols):
    """Which symbols can be studied, and the broker column is now the gate.

    A DECIDING TABLE IS NO LONGER ENOUGH. Every fill here is priced off
    `exness_<broker>_1m`, so a symbol without one is refused in `resolve`
    rather than scored on the idealised bar fill -- and this is the command
    that says so before a sweep spends an hour finding out.
    """
    specs = load_specs() if os.path.exists(SPEC_PATH) else {"symbols": {}}
    print(f"{'symbol':9}{'class':11}{'table':13}{'broker':9}"
          f"{'spread':>9}{'quoted':>14}{'fills':>7}  data")
    studyable = 0
    for symbol in symbols:
        have = coverage(symbol)
        spec = specs["symbols"].get(symbol, {})
        table = have.get("table") or "-"
        spread = spec.get("spread_bp")
        fills = has_broker_minutes(symbol)
        studyable += bool(fills and have["runnable"])
        print(f"{symbol:9}{CLASS.get(symbol,'?'):11}{table:13}"
              f"{spec.get('broker','-'):9}"
              f"{(f'{spread:.3f}' if spread is not None else '-'):>9}"
              f"{spec.get('quoted_at','-'):>14}{('yes' if fills else 'NO'):>7}  "
              + (f"{have['first_row']}..{have['last_row']} "
                 f"IS from {have['first_full_year']}" if have["runnable"]
                 else have["reason"]))
    print(f"\n{studyable} of {len(symbols)} can be studied. `fills` is "
          f"whether the broker's own\n  minute table is in the store; without "
          f"it there is nothing to price the\n  entry spread, the feed lag or "
          f"the late market exit against, and `resolve`\n  refuses the symbol "
          f"rather than scoring it on the bar's own open.")


def report_families(bars, only=None):
    """Every family, its thesis group, how it holds, and where it runs.

    Grouped by thesis rather than alphabetically, because the taxonomy is the
    thing worth reading: sixty-two rules sorted by name look like a pile of
    indicators, and sorted by question they look like ten lines of enquiry.
    """
    print(f"{'family':22}{'holds':11}{'runs on':16}{'needs':11}{'only for':12}")
    for group, members in GROUPS.items():
        print(f"\n-- {group}")
        for name in sorted(members):
            if only is not None and name not in only:
                continue
            family = FAMILIES[name]
            where = ("intraday only" if family.scope == "intraday"
                     else "daily only" if family.scope == "daily"
                     else f"<={NIGHT_BAR_MAX}m only" if family.scope == "night"
                     else "any")
            print(f"{name:22}{family.hold:11}{where:16}"
                  f"{family.needs or '-':11}"
                  f"{','.join(family.symbols) if family.symbols else '-':12}")
    for bar in bars:
        allowed = [n for n, f in FAMILIES.items()
                   if not (f.scope == "intraday" and is_daily(bar))
                   and not (f.scope == "daily" and not is_daily(bar))
                   and not (f.scope == "night"
                            and (is_daily(bar) or bar > NIGHT_BAR_MAX))]
        print(f"\n{label_bar(bar):>5}: {len(allowed)} families available "
              "(before the per-symbol benchmark test)")


def report_budget(symbols, bars, only=None):
    """How many cells a run would score, and how many hypotheses that is.

    Printed rather than buried because the number is the argument against
    reading any single result. Every cell is a draw, the best of N draws is
    selected by construction, and this study now spans four asset classes, seven
    timeframes and twenty-nine families. A coin-flip search on this data has
    returned +622% at t=4.19 ([[coin-flip-control-beats-real-signals]]); the
    budget below is what makes that possible, and `why` is what prices it.
    """
    total = 0
    by_group = {}
    print(f"{'symbol':9}{'bar':>6}{'families':>10}{'cells':>12}")
    for symbol in symbols:
        for bar in bars:
            spec = INSTRUMENTS.get(symbol)
            if spec is None:
                continue
            if spec["source"] == "30m" and not is_daily(bar) and bar < 30:
                continue
            grid = axes(symbol, bar, only)
            cells = sum(len(candidates(a)) for a in grid.values())
            for family, axis in grid.items():
                by_group[FAMILIES[family].group] = (
                    by_group.get(FAMILIES[family].group, 0) + len(candidates(axis)))
            total += cells
            print(f"{symbol:9}{label_bar(bar):>6}{len(grid):>10}{cells:>12,}")
    print(f"\n{'TOTAL':9}{'':>6}{'':>10}{total:>12,} cells")
    print(f"{'':9}{'':>6}{'':>10}{'':>12}  one winner per family is the "
          "hypothesis count; the cells are the search budget behind each")
    if by_group:
        print(f"\n{'group':12}{'cells':>12}{'share':>8}")
        for group in GROUPS:
            cells = by_group.get(group, 0)
            if cells:
                print(f"{group:12}{cells:>12,}{100 * cells / total:>7.1f}%")
        print("\n  --groups takes one of these at a time. A sweep over all of "
              "them\n  produces a winner whose selection budget nobody can "
              "state, which is\n  the condition `why` exists to price.")


def report_cost(symbols, bar=None):
    """Cost against the RISK ACTUALLY TAKEN, which is what decides a family study.

    WHY THIS COMMAND EXISTS. The stock sweep passed 17 of 27 families on TSLA
    and 0 on ORCL, and reading that as "TSLA is the tradeable stock" is the
    wrong conclusion. Risk per trade is fixed at `RISK_FRACTION` of equity, so a
    result is scored in units of the stop -- and the stop is a fraction of the
    average daily range. What matters is therefore not the spread and not the
    volatility but the RATIO between them, because that is the fraction of every
    unit of risk that is paid to the broker before the strategy has done
    anything.

    Measured on 30m bars over the in-sample years, at `stop_day = 0.4`:

        tsla   2.41 bp spread, 485 bp daily range  ->  1.3% of the stop
        nvda   4.94 / 398                          ->  3.2%
        amzn   4.09 / 264                          ->  4.1%
        aapl   3.91 / 220                          ->  4.7%
        msft   4.43 / 209                          ->  5.5%
        googl  6.36 / 237                          ->  6.9%
        jpm    6.07 / 217                          ->  7.2%
        amd   13.48 / 416                          ->  8.2%
        orcl  14.02 / 233                          -> 15.2%

    TSLA has the CHEAPEST spread on the account and the WIDEST range, and the
    two compound: it keeps twelve times more of its gross edge than ORCL does.
    Across the eleven, this share and the number of families that passed rank
    against each other at Spearman -0.79 -- cheaper risk, more passes. The three
    cheapest took 40 of the 61 passes and the three dearest took 6. The study is
    ranking the broker's pricing, not the rules.

    Two things follow, and both are done rather than argued about. The gates are
    NOT loosened per symbol -- a threshold that moves with the instrument stops
    being a comparison. Instead the `relative` group divides each name by its
    benchmark, which removes the market factor the eleven stocks share and
    leaves the part that can actually differ between them; and this table is
    printed so that "only TSLA" is read as a cost fact, which it is.
    """
    bar = tf.BAR_MINUTES if bar is None else bar
    print(f"{'symbol':9}{'spread':>8}{'cost':>7}{'daily range':>13}"
          f"{'bar atr':>9}{'cost/stop':>11}")
    print(f"{'':9}{'bp':>8}{'bp':>7}{'bp':>13}{'bp':>9}{'@0.4':>11}")
    rows = []
    for symbol in symbols:
        # `cost` reads only the daily range and the bar ATR, both of which the
        # base context carries, so it asks for no optional block at all.
        bars, ctx = context(symbol, "select", bar, set())
        ranges = [value for value in ctx["risk"] if value]
        spans = [value for value in ctx["atr"] if value]
        closes = [row[C] for row in bars]
        if not ranges or not closes:
            print(f"{symbol:9}  no bars")
            continue
        price = statistics.fmean(closes)
        daily = 1e4 * statistics.fmean(ranges) / price
        span = 1e4 * statistics.fmean(spans) / price
        cost = cost_bp(INSTRUMENTS[symbol])
        share = cost / (0.4 * daily)
        rows.append((share, symbol))
        print(f"{symbol:9}{INSTRUMENTS[symbol]['spread_bp']:>8.2f}{cost:>7.2f}"
              f"{daily:>13.0f}{span:>9.1f}{100 * share:>10.1f}%")
    if len(rows) > 1:
        rows.sort()
        print("\n  cheapest risk first: "
              + ", ".join(f"{s} {100 * v:.1f}%" for v, s in rows))
        print("  a family study compares these numbers before it compares any "
              "strategy;\n  the symbol keeping the most of its gross edge wins "
              "a fixed-gate sweep\n  whatever the rules are.")


def main():
    twohost.low_priority()
    parser = argparse.ArgumentParser(
        description="Family study for any CFD symbol at Exness or FundedNext, "
                    "at any timeframe.")
    parser.add_argument("--broker", choices=sorted(BROKERS), default=BROKER,
                        help="whose costs and fills price the study "
                             "(default: $CFD_BROKER or exness)")
    parser.add_argument("command", choices=("specs", "spreads", "swaps",
                                            "ticks",
                                            "watch", "coverage", "profile",
                                            "families", "budget", "cost",
                                            "walkforward", "simplesplit", "survivors",
                                            # internal: one walk-forward stage
                                            "_stage"))
    parser.add_argument("--symbols", default="all",
                        help="comma-separated names, an asset class "
                             "(commodity/index/crypto/stock/forex/future), "
                             "or 'all'")
    parser.add_argument("--bar-minutes", default="30",
                        help="bar size: 5, 15, 30, 60, 120, 240, or 1440 for "
                             "daily. Comma-separated runs each in turn.")
    parser.add_argument("--families", default=None,
                        help="restrict the run to these families, by name")
    parser.add_argument("--groups", default=None,
                        help="restrict the run to these thesis groups; "
                             f"one or more of {','.join(GROUPS)}. A restricted "
                             "`select` writes to its own file so it cannot "
                             "overwrite a full sweep.")
    parser.add_argument("--window", default=WINDOW,
                        help="hours a run may trade, comma-separated, each "
                             "run in turn: rth (the cash session, default), "
                             "offhour (entries only while the cash session is "
                             "shut), night 17-23, earlymorning 23-05, morning "
                             "05-11, afternoon 11-17 (New York), or all; also "
                             "$EXNESS_WINDOW")
    parser.add_argument("--spread-bp", type=float, default=None,
                        help="override the measured spread, in bp")
    parser.add_argument("--stale-spreads", action="store_true",
                        help="accept a spread quoted outside session hours")
    parser.add_argument("--minutes", type=float, default=10.0,
                        help="`spreads` sampling window")
    parser.add_argument("--hours", type=float, default=18.0,
                        help="`watch` deadline: how long to wait for markets "
                             "to open before giving up on the stragglers")
    parser.add_argument("--min-samples", type=int, default=MIN_SPREAD_SAMPLES,
                        help="`watch` live ticks required per symbol")
    parser.add_argument("--days", type=float, default=7.0,
                        help="`ticks` history window, in days")
    parser.add_argument("--workers", type=int,
                        default=max(1, (os.cpu_count() or 2) - 1))
    args = parser.parse_args()
    if args.command == "_stage" and not (os.environ.get("CFD_WF_STAGE") and os.environ.get("CFD_SPLIT")):
        raise SystemExit("`_stage` is run by `walkforward` / `simplesplit` only")
    if args.command == "survivors":
        run_summary()          # recompute the run-level verdict from disk
        return
    # The profile was bound at import from the same flag; exporting it makes
    # every spawned worker bind the same one.
    os.environ["CFD_BROKER"] = args.broker
    os.environ["CFD_PROTOCOL"] = PROTOCOL
    if args.command in ("walkforward", "simplesplit") and RUN_KIND != args.command:
        raise SystemExit(f"CFD_PROTOCOL={PROTOCOL} contradicts `{args.command}`")
    windows = expand_windows(args.window)
    symbols = expand(args.symbols)
    only = expand_families(args.families, args.groups)
    bars = [int(value) for value in str(args.bar_minutes).replace(" ", "").split(",")
            if value]
    for bar in bars:
        if bar not in BAR_CHOICES:
            raise SystemExit(f"--bar-minutes {bar} is not one of {BAR_CHOICES}")

    if args.command == "specs":
        path = save_specs(read_specs(symbols))
        print(f"wrote {path}")
        return
    if args.command == "spreads":
        sample_spreads(symbols, minutes=args.minutes)
        return
    if args.command == "swaps":
        snapshot, missing = read_swaps(symbols)
        path = save_specs(snapshot)
        print(f"wrote {path}")
        if missing:
            print(f"not quoted, financing left unset: {', '.join(missing)}")
        return
    if args.command == "ticks":
        tick_spreads(symbols, days=args.days)
        return
    if args.command == "watch":
        watch_spreads(symbols, hours=args.hours, min_samples=args.min_samples)
        return
    if args.command == "coverage":
        report_coverage(symbols)
        return
    if args.command == "profile":
        for symbol in symbols:
            report_profile(symbol)
        return
    if args.command == "families":
        report_families(bars, only)
        return

    # A REFUSAL DROPS ONE SYMBOL, IT DOES NOT END THE SWEEP. `resolve` now
    # refuses any symbol the broker's minute table does not cover, and on
    # `--symbols all` that is twenty-seven of the forty-eight -- so raising
    # here would mean the first stock CFD in the list killed a run that could
    # have scored the other twenty-one. Named at the end for the same reason
    # the per-symbol failures below are: a skipped symbol the operator cannot
    # see is a study with a hole in it.
    #
    # ONE WINDOW AT A TIME, EVERY SYMBOL RE-RESOLVED FOR IT. The window lives
    # on the spec, so resolving again is all it takes to move a symbol's bars,
    # clock and session -- and the spec is what spawned workers are handed.
    refused = []
    failures = []
    requested = symbols
    for window in windows:
        # For any helper that reads the environment rather than the spec.
        os.environ["EXNESS_WINDOW"] = window
        if len(windows) > 1:
            print(f"\n==== window {window} ====", flush=True)
        symbols = []
        for symbol in requested:
            try:
                resolve(symbol, allow_stale=args.stale_spreads, window=window)
            except SystemExit as error:
                if str(error) not in refused:
                    refused.append(str(error))
                    print(f"SKIPPED {error}", flush=True)
                continue
            symbols.append(symbol)
        if not symbols:
            raise SystemExit(f"none of the requested symbols can be studied "
                             f"({len(refused)} refused)")
        if args.command == "budget":
            report_budget(symbols, bars, only)
            continue
        _run_window(args, window, symbols, bars, only, failures)
    _twohost_collect()
    # The lead host (or a lone one) closes the run once every job is in.
    if args.command in ("walkforward", "simplesplit") and not (twohost.enabled() and twohost.IS_MAC):
        run_summary()

    if refused:
        print(f"\n{len(refused)} symbol(s) refused before the sweep -- no "
              f"broker minute table, so no fill to price:")
        for line in refused:
            print(f"  {line}")
    if failures:
        print(f"\n{len(failures)} symbol(s) failed and were skipped:")
        for line in failures:
            print(f"  {line}")


#: Every two-host unit this run met, claimed here or not (the lead collects them).
_TWOHOST_UNITS = []


def _written_since(started):
    """{file name: bytes} of every result file this unit wrote."""
    out = {}
    for name in os.listdir(RESULTS_OUT):
        path = os.path.join(RESULTS_OUT, name)
        if os.path.isfile(path) and os.path.getmtime(path) >= started - 1:
            with open(path, "rb") as handle:
                out[name] = handle.read()
    return out


def _twohost_collect():
    """Lead host (the PC): wait for the Mac's units, then write their result
    files here. A file this host already has is left alone."""
    if not twohost.enabled() or twohost.IS_MAC or not _TWOHOST_UNITS:
        return
    for files in twohost.collect(_TWOHOST_UNITS).values():
        for name, data in (files or {}).items():
            path = os.path.join(RESULTS_OUT, name)
            if not os.path.exists(path):
                with open(path, "wb") as handle:
                    handle.write(data)


def _run_window(args, window, symbols, bars, only, failures):
    """Every bar size and symbol of one window; a failure is recorded in
    `failures` rather than raised."""
    for bar in bars:
        tf.BAR_MINUTES = bar
        if window == "off" and is_daily(bar):
            print(f"window off skipped at {label_bar(bar)}: a daily bar has "
                  "no hours to be outside of")
            continue
        if args.command == "cost":
            report_cost(symbols, bar)
            continue
        for symbol in symbols:
            spec = INSTRUMENTS[symbol]
            if spec["source"] == "30m" and not is_daily(bar) and bar < 30:
                print(f"{symbol}: skipped at {label_bar(bar)} -- "
                      f"{spec['table']} is native 30m")
                continue
            # ONE BAD SYMBOL MUST NOT COST THE OTHER FORTY-THREE. A sweep of
            # this size runs unattended for hours, and every symbol seals
            # independently the moment it finishes -- so a failure on symbol
            # thirty is worth a line of output and nothing more. Letting it
            # propagate discards thirteen completed hours of work that were
            # already safely on disk.
            # PC + MAC (`new_sandbox/twohost.py`, `TWOHOST_RUN` set): each
            # (command, symbol, bar, window) is claimed by one host only.
            unit = None
            if twohost.enabled():
                unit = twohost.unit_id("cfd_engine", args.command, symbol,
                                       label_bar(bar), window,
                                       ",".join(sorted(only or ())))
                _TWOHOST_UNITS.append(unit)
                if not twohost.claim(unit):
                    print(f"{symbol} {label_bar(bar)} {window}: taken by the "
                          "other host", flush=True)
                    continue
            started = time.time()
            failed = False
            try:
                stage = os.environ.get("CFD_WF_STAGE") if args.command == "_stage" else None
                if args.command in ("walkforward", "simplesplit"):
                    walkforward(symbol, bar, window, only, args.workers)
                elif stage == "select":
                    select(symbol, args.workers, args.spread_bp, bar, only)
                elif stage == "validate":
                    check(symbol, args.workers, args.spread_bp, bar, only)
            except KeyboardInterrupt:
                raise
            except Exception as error:                  # noqa: BLE001
                failed = True
                failures.append(f"{symbol} {label_bar(bar)} {window}: "
                                f"{type(error).__name__}: {error}")
                print(f"FAILED {symbol} {label_bar(bar)} {window}: "
                      f"{type(error).__name__}: {error}", flush=True)
                traceback.print_exc()
            if unit is not None and failed:
                twohost.release(unit)
                _TWOHOST_UNITS.remove(unit)   # not this instance's to collect
            elif unit is not None:
                twohost.finish(unit, _written_since(started))


if __name__ == "__main__":
    main()
