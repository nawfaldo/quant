"""Context: the indicator arrays strategies read, run settings, `Family`.

Imports nothing from `cfd_engine` or `cfd_strategies`, so a strategy file
can import it on its own.
"""
from __future__ import annotations

import sys


import argparse
import bisect
import gc
import traceback
import hashlib
import itertools
import json
import math
import multiprocessing
import os
import statistics
import time
from datetime import datetime, timezone

import numpy
from collections import deque

from sandbox import data
from sandbox import parquet_store as store

#: Where this sandbox writes its results (never `sandbox/results`).
#: Raw search output: new_sandbox/results/<broker>/[...]/<protocol>/<broker>_raw/ (user,
#: 2026-11-10 and 11-16). The broker is read the way cfd_brokers reads it.
def _raw_broker():
    if os.environ.get("CFD_BROKER"):
        return os.environ["CFD_BROKER"]
    argv = sys.argv[1:]
    for i, arg in enumerate(argv):
        if arg == "--broker" and i + 1 < len(argv):
            return argv[i + 1]
        if arg.startswith("--broker="):
            return arg.split("=", 1)[1]
    return "exness"


#: The protocol a run uses (user, 2026-11-16: results/ = wf/ and ss/):
#: `wf` = the walk-forward (`cfd_engine walkforward`, every fold in the
#: broker's "folds"), `ss` = the simple split (`cfd_engine simplesplit`, one
#: in-sample stretch and one out-of-sample stretch, the broker's "simple_split").
#: Read from CFD_PROTOCOL, else from the command on the command line.
def _protocol():
    if os.environ.get("CFD_PROTOCOL"):
        return os.environ["CFD_PROTOCOL"]
    return "ss" if "simplesplit" in sys.argv[1:] else "wf"


PROTOCOL = _protocol()
if PROTOCOL not in ("wf", "ss"):
    raise SystemExit(f"CFD_PROTOCOL={PROTOCOL!r}: must be wf or ss")
#: What a protocol's job summaries are called: `<broker>_<RUN_KIND>_<symbol>_...json`.
RUN_KIND = {"wf": "walkforward", "ss": "simplesplit"}[PROTOCOL]
#: new_sandbox/results/<broker>/<protocol>/ (FundedNext: see below).
#: FundedNext results split by exit model, then signal source, then protocol
#: (user 2026-11-17): results/fundednext/<broker-stop|non-broker-stop>/<broker-signal|vendor-signal>/<wf|ss>/.
#: broker-stop = CFD_BROKER_STOPS=1 (stop/target held at the broker, filled at the
#: level intrabar); broker-signal = CFD_BROKER_SIGNALS=1 (signals off FN's own bars).
def _stop_dir():
    return "broker-stop" if os.environ.get("CFD_BROKER_STOPS") == "1" else "non-broker-stop"
def _signal_dir():
    return "broker-signal" if os.environ.get("CFD_BROKER_SIGNALS") == "1" else "vendor-signal"
_RESULTS_BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
#: Broker is the top folder (user 2026-11-17): results/<broker>/...
#: The5ers follows the same layout since 2026-11-20 (user: "make the5ers result like fundednext").
RESULTS_ROOT = (os.path.join(_RESULTS_BASE, _raw_broker(), _stop_dir(), _signal_dir(), PROTOCOL)
                if _raw_broker() in ("fundednext", "the5ers")
                else os.path.join(_RESULTS_BASE, _raw_broker(), PROTOCOL))
RESULTS = os.environ.get("CFD_SEARCH_DIR") or os.path.join(RESULTS_ROOT, f"{_raw_broker()}_raw")
#: The strategy package a run searches: `cfd_strategies` (the original 98, the
#: default) or, with CFD_STRATEGIES=strategies_2, `new_sandbox/strategies_2/`.
STRATEGIES = os.environ.get("CFD_STRATEGIES") or "cfd_strategies"
#: Where `select` writes its result files. Another package never writes into
#: the original search's folder (same file names): its output goes to
#: `<RESULTS_ROOT>/<package>/<broker>_raw`.
RESULTS_OUT = os.environ.get("CFD_RESULTS_DIR") or (
    RESULTS if STRATEGIES == "cfd_strategies" else os.path.join(
        RESULTS_ROOT, STRATEGIES, f"{_raw_broker()}_raw"))
os.makedirs(RESULTS_OUT, exist_ok=True)





#: Broker profiles live in `cfd_brokers` (exness, fundednext, the5ers).
from new_sandbox.cfd_brokers import (  # noqa: F401
    BROKER,
)
from new_sandbox.cfd_symbol_window_tf import (  # noqa: F401
    BENCHMARK,
    C,
    CLASS,
    FULL_DAY,
    H,
    INSTRUMENTS,
    IS_END,
    L,
    O,
    SHIFT_HOURS,
    SPLIT_TAG,
    TS,
    V,
    all_bars,
    benchmark_closes,
    in_session,
    is_daily,
    is_start,
    periods,
    rth_flags,
    window_of,
)
from new_sandbox import cfd_symbol_window_tf as tf


# --------------------------------------------------------------------------- #
# compiled loops (new_sandbox/fast_indicators: `cargo build --release` there)
#
# The slowest per-bar indicator loops run in Rust when the library is built,
# BIT-IDENTICAL to the Python code they sit in front of (same operations in the
# same order; Python's compensated float `sum` reproduced). Without the
# library, or with CFD_NO_RUST=1, the Python code runs. An input holding a
# real NaN (not a missing value) always takes the Python path: there NaN and
# None behave differently.
# --------------------------------------------------------------------------- #

def _load_rust():
    if os.environ.get("CFD_NO_RUST") == "1":
        return None
    import ctypes      # noqa: PLC0415
    name = {"win32": "cfd_fast.dll", "darwin": "libcfd_fast.dylib"}.get(
        sys.platform, "libcfd_fast.so")
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fast_indicators", "target",
                        "release", name)
    if not os.path.exists(path):
        return None
    try:
        lib = ctypes.CDLL(path)
    except OSError:
        return None
    d, u, z, f = (ctypes.POINTER(ctypes.c_double), ctypes.POINTER(ctypes.c_uint8),
                  ctypes.c_size_t, ctypes.c_double)
    lib.cci.argtypes = [d, d, z, z, d]
    lib.quantile_channel.argtypes = [d, z, z, f, d, d, u]
    lib.frac_diff.argtypes = [d, z, d, z, d]
    lib.mann_kendall_z.argtypes = [d, z, z, f, d]
    lib.rolling_min.argtypes = [d, z, z, d]
    lib.rolling_extreme.argtypes = [d, z, z, ctypes.c_uint8, d, u]
    for fn in (lib.cci, lib.quantile_channel, lib.frac_diff, lib.mann_kendall_z,
               lib.rolling_min, lib.rolling_extreme):
        fn.restype = None
    return lib


_RUST = _load_rust()


def _rs_in(values, allow_none=True):
    """`values` as float64 with None -> NaN, or None when the Python path must
    run: a real NaN, a non-number, or a None where none is allowed."""
    nones = values.count(None) if isinstance(values, list) else sum(v is None for v in values)
    if nones and not allow_none:
        return None
    try:
        out = numpy.fromiter((math.nan if v is None else v for v in values),
                             dtype=numpy.float64, count=len(values))
    except (TypeError, ValueError):
        return None
    if int(numpy.isnan(out).sum()) != nones:      # a real NaN among the values
        return None
    return out


def _rs_out(n):
    return numpy.empty(n, dtype=numpy.float64)


def _rs_p(a):
    import ctypes      # noqa: PLC0415
    return a.ctypes.data_as(ctypes.POINTER(
        ctypes.c_uint8 if a.dtype == numpy.uint8 else ctypes.c_double))


def _rs_list(a):
    """NaN -> None; every other value comes back as the same Python float."""
    return [None if x != x else x for x in a.tolist()]


RESULT_PREFIX = f"{BROKER}_families" + SPLIT_TAG

# --------------------------------------------------------------------------- #
# protocol
# --------------------------------------------------------------------------- #

INITIAL_BALANCE = float(os.environ.get("CFD_BALANCE", "1000"))  # CFD_BALANCE: FundedNext runs use 6000
RISK_FRACTION = 0.015
MARGIN_FRACTION = 0.25          # self-imposed 4x notional ceiling


#: Selection gates. Deliberately identical across asset classes: the eight old
#: scripts used four different sets, which made their winners incomparable.
MIN_PROFIT_FACTOR = 1.05
MAX_DD = 20.0
ANNUAL_DD = 22.0
NEIGHBOUR_DD = 24.0
MIN_FILL_RATE = 70.0

#: Cost sweep in basis points of notional -- the one unit every asset class
#: shares. A fixed absolute spread ranks price level rather than edge: 0.2 points
#: is 80 bp on silver and 0.008 bp on DE40.
COST_SWEEP_BP = (0.0, 1.0, 3.0, 5.0, 10.0, 20.0, 30.0)




#: RISK IS MEASURED ON THE DAY, NOT ON THE BAR, and this is the whole reason a
#: timeframe sweep here means anything.
#:
#: Stops used to be `stop_atr * ATR(bar)`. ATR of a 5-minute bar is a fraction of
#: ATR of a 4-hour bar, so moving to a finer timeframe silently tightened every
#: stop -- and a "resolution test" then compared two different strategies and
#: reported the difference as an effect of resolution
#: ([[bar-size-confound-is-stop-distance]]).
#:
#: So stop distance is now a fraction of the AVERAGE DAILY RANGE, which does not
#: know what bar size it is being asked about. Signal thresholds stay in bar-ATR
#: on purpose: reacting to smaller moves is what a finer timeframe is FOR, and
#: that is the effect being measured. Risk is held constant so it cannot be
#: mistaken for that effect.
#:
#: THE SHARED GRID WAS CUT 2026-11-09 (`new_sandbox/_grid_study.py`, engine-exact
#: replay of `choose` on 48 FundedNext jobs): stop 0.2 was dropped, the exits
#: below are one trailing stop each, the filter is none or ema_50d + calm, and
#: core strategies search one entry cut-off. 4.9% of the cells; the picks'
#: out-of-sample edge t rose (-0.09 -> +0.06 on 2025, +0.03 -> +0.08 on 2026).
#: Two stop values stay so every core strategy keeps an ordered axis for the
#: neighbour test.
STOP_DAY = (0.4, 0.7)
DAILY_RANGE_BARS = 14

#: The two edges `quantile_channel` is built at, as an axis value.
#:
#: 0.98 is very nearly the Donchian extreme and exists as the control: if the
#: robust channel only works at 0.98, what it found is `donchian` and the
#: robustness was not the reason. 0.90 discards a tenth of the window, which on
#: a 20-session channel is two full sessions of the most extreme prints.
QUANTILE_EDGES = (0.90, 0.98)

#: Bands for `supertrend`, precomputed because the construct is STATEFUL --
#: its band ratchets, so it cannot be derived inside a signal from an ATR
#: reading at one index. Two multiples: one that flips on a normal pullback and
#: one that only flips on a real reversal.
SUPERTREND_MULTIPLES = (2.0, 3.0)

#: The averages `xma_slope` and `xma_ribbon` sweep -- the two ends of the lag
#: spectrum plus the adaptive one. Named here rather than written into each
#: family, because `extra_context` has to build exactly this set and no more:
#: when the two lists drifted apart it built six kinds over every period either
#: family could ask for, a third of them unreachable by any cell.
XMA_SHAPE_KINDS = ("sma", "hma", "kama")

#: Wilder's own defaults for the parabolic SAR. Not swept: the acceleration is
#: the construct rather than a knob, and sweeping it would turn one hypothesis
#: into a grid over how fast to chase -- which is what the trailing exit modes
#: already measure, on a shared axis, for every family at once.
SAR_STEP = 0.02
SAR_CAP = 0.2

#: One exit per regime: the grid study found the exit choice was noise
#: (fixing it moved the picks' out-of-sample t by +-0.01), and a trailing
#: stop is never worse. Session strategies trail 1.5x the stop risk, swing
#: ones (held through the close) 2.5x.
EXIT_MODES = ("trail_1.5",)
SWING_EXIT_MODES = ("trail_2.5",)

#: Coarsest bar an overnight family may run on.
#:
#: The engine fills at the NEXT bar's open and refuses a fill once the clock has
#: passed the session close, so the latest entry any rule can reach is the open
#: of the session's last-but-one bar. At 30m that is half an hour of daylight
#: before the night being traded; at 240m it is most of the afternoon, and a
#: "close-to-open" study would then be measuring the afternoon. So the regime is
#: refused above 60m rather than being allowed to mean something different at
#: each timeframe.
NIGHT_BAR_MAX = 60


#: Axes whose values are labels rather than points on a scale, so the
#: neighbour-robustness test steps over them instead of treating "fade" as
#: adjacent to "follow".
#:
#: A NUMERIC-LOOKING AXIS THAT IS NOT ORDERED BELONGS HERE TOO. `macd_set` is a
#: `(fast, slow, signal)` triple and `ribbon` is a ladder of periods; stepping
#: "one along" either of them is not a small perturbation of anything, so the
#: robustness test would be measuring a different strategy and calling the
#: original fragile.
CATEGORICAL = ("direction", "vol_mode", "trend", "exit_mode", "fast", "slow",
               "side", "location", "reference", "anchor",
               "kind", "fast_kind", "slow_kind", "macd_set", "regime", "level",
               "zone", "mode", "wick", "against",
               # The combination axes. Every one of these names a CHOICE OF
               # CONSTRUCT rather than a point on a scale -- `adx` is not
               # adjacent to `obv`, and `confirm` is the negation of `oppose`
               # rather than one step from it -- so the neighbour test steps over
               # them. `window`, `votes`, `tolerance` and `channel` are genuine
               # scales and are deliberately NOT here.
               "gate", "polarity", "trigger", "pool", "coil", "retest",
               "strictness", "construct", "agreement", "pair",
               # The fourth wave. `weekday` mixes `"any"` with integers on
               # purpose and is not a scale either way -- Tuesday is not one
               # step from Monday in any sense a robustness test could read.
               # `nights`, `count`, `depth`, `age` and `threshold` ARE scales
               # and are deliberately absent.
               # `season` is a label; `window` was one too until the fifth
               # wave needed it as a VIX lookback in sessions, so the almanac
               # axis was renamed rather than left to mean two things.
               "weekday", "season", "unit", "when", "check", "state", "zone",
               "bias",
               # The sixth wave. `band` is a `(highpass, lowpass)` PAIR and
               # `estimator` and `evidence` name constructs -- Parkinson is not
               # one step from Garman-Klass. Everything else the wave adds is a
               # genuine scale and is deliberately absent: `threshold`, `share`,
               # `ratio`, `depth`, `response`, `multiple`, `dispersion`,
               # `amplitude_atr`, `order`, `lag`, `wick_ratio` and `band`'s
               # numeric cousins are all points on a line, and the neighbour
               # test has to be able to step along them or the whole wave
               # reports `1/1` and has never been perturbed.
               "band", "estimator", "evidence")


# --------------------------------------------------------------------------- #
# context
# --------------------------------------------------------------------------- #




def trailing_volatility(bars, n, annual_periods):
    returns = [0.0] + [math.log(b[C] / a[C]) if a[C] > 0 and b[C] > 0 else 0.0
                       for a, b in zip(bars, bars[1:])]
    out, total, total_sq = [None] * len(bars), 0.0, 0.0
    for index, value in enumerate(returns):
        total += value
        total_sq += value * value
        if index >= n:
            old = returns[index - n]
            total -= old
            total_sq -= old * old
        if index >= n - 1:
            mean = total / n
            out[index] = math.sqrt(
                max(0.0, total_sq / n - mean * mean) * annual_periods)
    return out


def rolling_mean(values, period):
    """Causal mean of the `period` values ending at each index, inclusive."""
    out, total = [None] * len(values), 0.0
    for index, value in enumerate(values):
        total += value
        if index >= period:
            total -= values[index - period]
        if index >= period - 1:
            out[index] = total / period
    return out


def rolling_min(values, period):
    if _RUST is not None and period >= 1:
        v = _rs_in(values, allow_none=False)
        if v is not None:
            res = _rs_out(len(values))
            _RUST.rolling_min(_rs_p(v), len(values), period, _rs_p(res))
            return _rs_list(res)
    out = [None] * len(values)
    for index in range(len(values)):
        if index >= period - 1:
            out[index] = min(values[index - period + 1:index + 1])
    return out


def wilder_rsi(closes, period):
    """Wilder's RSI. Non-linear in a way a z-score is not: it saturates, so an
    extreme reading means "one-sided for a while" rather than "far from the
    mean", which is a different claim about the same price path."""
    out = [None] * len(closes)
    if len(closes) <= period:
        return out
    gains = losses = 0.0
    for index in range(1, period + 1):
        change = closes[index] - closes[index - 1]
        gains += max(change, 0.0)
        losses += max(-change, 0.0)
    gains /= period
    losses /= period
    out[period] = 100.0 - 100.0 / (1.0 + gains / losses) if losses else 100.0
    for index in range(period + 1, len(closes)):
        change = closes[index] - closes[index - 1]
        gains = (gains * (period - 1) + max(change, 0.0)) / period
        losses = (losses * (period - 1) + max(-change, 0.0)) / period
        out[index] = 100.0 - 100.0 / (1.0 + gains / losses) if losses else 100.0
    return out


def daily_risk(bars, days=DAILY_RANGE_BARS):
    """Average true DAILY range, carried onto every bar, causal.

    The unit every stop, target and trail is quoted in. It is computed from whole
    days no matter what bar size is being traded, which is what makes a stop mean
    the same thing at 5 minutes and at 4 hours
    ([[bar-size-confound-is-stop-distance]]).

    Only days strictly BEFORE a bar's own day contribute, so nothing leaks from
    the day being traded into the size of the risk taken on it.
    """
    order, highs, lows, closes = [], {}, {}, {}
    for bar in bars:
        day = bar[TS] // 86_400
        if day not in highs:
            order.append(day)
            highs[day], lows[day] = bar[H], bar[L]
        else:
            highs[day] = max(highs[day], bar[H])
            lows[day] = min(lows[day], bar[L])
        closes[day] = bar[C]

    ranges = []
    for index, day in enumerate(order):
        span = highs[day] - lows[day]
        if index:
            previous = closes[order[index - 1]]
            span = max(span, abs(highs[day] - previous), abs(lows[day] - previous))
        ranges.append(span)

    averages, total = {}, 0.0
    for index, day in enumerate(order):
        total += ranges[index]
        if index >= days:
            total -= ranges[index - days]
        # Recorded against the NEXT day, so a bar only ever reads completed days.
        if index >= days - 1 and index + 1 < len(order):
            averages[order[index + 1]] = total / days
    return [averages.get(bar[TS] // 86_400) for bar in bars]


def month_position(bars):
    """`(from_start, from_end)` trading-day position within each bar's month.

    1-based from the start and -1-based from the end, so "the last two sessions
    of the month" is `from_end >= -2` regardless of holidays or month length.
    """
    days, seen = [], set()
    for bar in bars:
        day = bar[TS] // 86_400
        if day not in seen:
            seen.add(day)
            days.append(day)
    months = {}
    for day in days:
        moment = datetime.fromtimestamp(day * 86_400, tz=timezone.utc)
        months.setdefault((moment.year, moment.month), []).append(day)
    start, end = {}, {}
    for member in months.values():
        for index, day in enumerate(member):
            start[day] = index + 1
            end[day] = index - len(member)
    return ([start.get(bar[TS] // 86_400) for bar in bars],
            [end.get(bar[TS] // 86_400) for bar in bars])


def anchors(full, symbol, daily=False):
    """Per day: the out-of-session high/low, and the prior in-session close.

    On daily bars there is no "outside the session" to measure, so the overnight
    window degenerates to the previous day's own range and the families that read
    it are excluded at that timeframe rather than fed a duplicate of `pdr`.
    """
    if daily:
        closes = {bar[TS] // 86_400: bar[C] for bar in full}
        ordered = sorted(closes)
        prior = {day: closes[ordered[i - 1]] for i, day in enumerate(ordered) if i}
        return {}, prior
    opened, closed = INSTRUMENTS[symbol]["session"]
    outside, closes = {}, {}
    for bar in full:
        minute, day = bar[TS] % 86_400 // 60, bar[TS] // 86_400
        if minute >= closed:
            day += 1
        if minute < opened or minute >= closed:
            item = outside.setdefault(day, [bar[H], bar[L]])
            item[0], item[1] = max(item[0], bar[H]), min(item[1], bar[L])
        else:
            closes[bar[TS] // 86_400] = bar[C]
    ordered = sorted(closes)
    prior = {day: closes[ordered[i - 1]] for i, day in enumerate(ordered) if i}
    return {day: tuple(value) for day, value in outside.items()}, prior


def prior_ranges(bars):
    got = {}
    for bar in bars:
        item = got.setdefault(bar[TS] // 86_400, [bar[H], bar[L]])
        item[0], item[1] = max(item[0], bar[H]), min(item[1], bar[L])
    days = sorted(got)
    return {day: tuple(got[days[i - 1]]) for i, day in enumerate(days) if i}


def opening_ranges(bars, counts=(1,)):
    """`(high, low)` of the first `n` bars of each session, day-keyed.

    Precomputed for the same reason `session_running` is, and the docstring
    there states it: the engine calls a signal only on bars where no position is
    open, so a rule accumulating its own opening range measures a SHORT range on
    exactly the days it was already busy. `orb` still accumulates and carries
    that flaw; `gated_orb` reads this instead, which is also why the two do not
    produce identical trade sets on a symbol that trades early.
    """
    out = {n: {} for n in counts}
    day = seen = None
    for bar in bars:
        current = bar[TS] // 86_400
        if current != day:
            day, seen = current, 0
        seen += 1
        for n in counts:
            if seen > n:
                continue
            window = out[n].get(day)
            out[n][day] = ((bar[H], bar[L]) if window is None
                           else (max(window[0], bar[H]), min(window[1], bar[L])))
    return out


#: How many bins a session's volume profile is cut into.
#:
#: A COUNT RATHER THAN A PRICE STEP, deliberately. A fixed tick-size bin makes
#: the profile's resolution a function of how expensive the instrument is: fifty
#: cents is a fine bin on DE40 and one bin for the whole session on EURUSD. A
#: fixed count of bins spanning the session's own range gives every symbol and
#: every day the same resolution in units of that day's activity, which is the
#: only thing a value area is comparable across.
PROFILE_BINS = 50

#: Share of a session's volume the value area covers. Steidlmayer's 70% -- the
#: one number in market-profile practice that was fixed before this study and
#: is not swept here for exactly that reason.
VALUE_AREA_SHARE = 0.70


def session_value_areas(bars):
    """Per session day: the PRIOR session's `(value_high, value_low, poc)`.

    A LEVEL SOURCE THE STUDY DID NOT HAVE, and the distinction from the two it
    does have is the admission argument. `prior_ranges` gives yesterday's high
    and low, which are the two prices at which trade STOPPED; `floor_pivots` are
    an arithmetic function of the same three numbers. Both are extremes. The
    value area is where the business was actually done -- it is set by volume,
    not by the two most extreme prints, and on a day with one spike and an
    otherwise tight auction the two answers are far apart and point in opposite
    directions about where support is.

    Built from the previous session because the current one is not finished, and
    that is not a convenience: a value area computed from bars the rule has not
    yet lived through is the purest form of lookahead this module could commit.

    Minute-resolution volume is spread evenly across the bins a bar's range
    touches, which `volume_profile` documents as the only honest reconstruction
    available without a volume-at-price feed. It is enough here: a value area is
    a wide object and the reconstruction error is a fraction of one bin.
    """
    from sandbox import volume_profile as vp

    rows = {}
    for bar in bars:
        rows.setdefault(bar[TS] // 86_400, []).append(bar)
    out = {}
    days = sorted(rows)
    for index, day in enumerate(days):
        if not index:
            continue
        session = rows[days[index - 1]]
        top = max(bar[H] for bar in session)
        bottom = min(bar[L] for bar in session)
        if top <= bottom:
            continue
        size = (top - bottom) / PROFILE_BINS
        if size <= 0:
            continue
        bins = vp.profile([(bar, bar[V]) for bar in session], size)
        area = vp.value_area(bins, VALUE_AREA_SHARE, size)
        poc = vp.point_of_control(bins, size)
        if area is None or poc is None:
            continue
        out[day] = (area[1], area[0], poc)
    return out


def session_running(bars):
    """Running `(high, low, open)` within each day, inclusive of the bar.

    Precomputed rather than accumulated in signal state, because the engine only
    calls a signal on bars where no position is open and the volatility filter
    accepts -- so a rule that built its own running range would silently skip
    bars and measure a short day. Anything reading the day's path so far must
    read it from here.
    """
    highs, lows, opens = [], [], []
    day = high = low = opened = None
    for bar in bars:
        current = bar[TS] // 86_400
        if current != day:
            day, high, low, opened = current, bar[H], bar[L], bar[O]
        else:
            high, low = max(high, bar[H]), min(low, bar[L])
        highs.append(high)
        lows.append(low)
        opens.append(opened)
    return highs, lows, opens


def session_vwap(bars):
    out, day, notional, volume = [], None, 0.0, 0.0
    for bar in bars:
        current = bar[TS] // 86_400
        if current != day:
            day, notional, volume = current, 0.0, 0.0
        notional += (bar[H] + bar[L] + bar[C]) / 3 * bar[V]
        volume += bar[V]
        out.append(notional / volume if volume > 0 else None)
    return out


def session_ordinals(bars, closed, daily):
    """`(ordinal, last_entry)` per bar: which session it is in, and where that
    session's last fillable bar sits.

    THE OVERNIGHT REGIME NEEDS BOTH AND NEITHER IS DERIVABLE IN A SIGNAL.

    `ordinal` counts sessions rather than calendar days, so "one night later" is
    one step even across a weekend or a holiday -- which is the whole point:
    Friday's night IS the weekend, and a rule that counted calendar days would
    call it three nights and price it as three.

    `last_entry` is the LAST bar of the session whose minute is still inside the
    entry window. The engine reads a signal on bar `i` and fills at bar `i + 1`'s
    open, and refuses a fill once the clock has reached the close -- so a night
    family has to fire on the bar BEFORE this one, and no signal can work out
    which bar that is from its own index alone.
    """
    if daily:
        return list(range(len(bars))), list(range(len(bars)))
    days = [bar[TS] // 86_400 for bar in bars]
    seen, ordinal = {}, []
    for day in days:
        if day not in seen:
            seen[day] = len(seen)
        ordinal.append(seen[day])
    latest = {}
    for index, bar in enumerate(bars):
        if bar[TS] % 86_400 // 60 < closed:
            latest[days[index]] = index
    return ordinal, [latest.get(day) for day in days]


def context(symbol, phase, bar=None, only=None, full_bars=None):
    spec, p = INSTRUMENTS[symbol], periods(symbol, bar)
    daily = is_daily(bar)
    # ``full_bars`` lets a caller run the frozen family logic on an alternate
    # feed without registering a fake instrument/table.  The normal
    # research path remains byte-for-byte the same when it is omitted.  This is
    # used by the combined NQ book after the real L2 feed begins: the pre-L2
    # segment stays on nq_1m and the post-boundary segment builds an independent
    # context from L2-derived bars, avoiding a manufactured price gap between
    # the two differently based series.
    full = all_bars(symbol, phase, bar) if full_bars is None else full_bars
    bars = (full if daily or FULL_DAY
            else [b for b in full if in_session(symbol, b[TS])])
    if STRATEGIES != "cfd_strategies" and all(
            name in _registry().CREATOR for name in (only or _registry().FAMILIES)):
        return bars, _event_context(symbol, spec, p, daily, bar, full, bars)
    closes = [b[C] for b in bars]
    highs = [b[H] for b in bars]
    lows = [b[L] for b in bars]
    volumes = [b[V] for b in bars]
    spans = [b[H] - b[L] for b in bars]
    outside, prior = anchors(full, symbol, daily)
    annual = spec["calendar"] * p["session"]
    means, sigmas = {}, {}
    for n in p["zscore"]:
        means[n], sigmas[n] = rolling_mean_sigma(closes, n)
    short = trailing_volatility(bars, p["vol"], annual)
    long = trailing_volatility(bars, p["long_vol"], annual)
    # `long_channel` breaks 100 and 200 sessions and `p["channels"]` jumps from
    # 55 to 252, so those two are added HERE rather than to `p["channels"]`
    # itself -- `obv_divergence` takes the union of that tuple to build its own
    # channels, so widening it would widen a published family's grid for a
    # family that does not run at its timeframe. Daily only, because that is the
    # only scope `long_channel` has: at 30m the same numbers would be 1,400 and
    # 2,800-bar extremes that no cell can reach.
    channels = (sorted({*p["channels"], *p["long_channel"]}) if daily
                else p["channels"])
    #: Bollinger bandwidth, and how compressed it is against its own recent
    #: history. A squeeze is a low reading, not a low absolute width, so it has
    #: to be scaled by price or it just reports which symbol is expensive.
    width = [None if m is None or s is None or m <= 0 else s / m
             for m, s in zip(means[p["unit"]], sigmas[p["unit"]])]
    from_start, from_end = month_position(bars)
    # `ts // 86400` and `ts % 86400 // 60` were recomputed for every bar of every
    # cell -- roughly a billion divmods across a 29,736-cell job. They depend
    # only on the bar, so they are computed once here.
    stamps = [b[TS] for b in bars]
    day_of = [t // 86_400 for t in stamps]
    minute_of = [t % 86_400 // 60 for t in stamps]
    running_high, running_low, running_open = session_running(bars)
    # Cheap enough to carry unconditionally -- two integer lists -- and the
    # overnight regime in `backtest` needs `session_index` for EVERY family it
    # runs, so it cannot live behind a `reads` declaration the way the heavy
    # blocks do.
    session_index, session_last = session_ordinals(bars, spec["session"][1], daily)
    ctx = {
        # `None` outside the `off` window, which is every sealed result.
        "in_rth": (rth_flags(bars, spec) if window_of(spec) == "off" and not daily
                   else None),
        "session_high": running_high, "session_low": running_low,
        "session_open": running_open,
        "atr": average_true_range(bars, periods=p["atr"]),
        "risk": daily_risk(bars),
        "ema": {n: ema(closes, n) for n in p["trend"].values()},
        "fast": {n: ema(closes, n) for n in p["fast"]},
        "slow": {n: ema(closes, n) for n in p["slow"]},
        "high": {n: rolling_extreme(highs, n, True) for n in channels},
        "low": {n: rolling_extreme(lows, n, False) for n in channels},
        "mean": means, "sigma": sigmas,
        "vwap": None if daily else session_vwap(bars),
        "overnight": outside, "prior_close": prior,
        "prior_range": prior_ranges(bars), "volatility": short,
        # Kept as well as `calm`, which is only its sign. `vol_regime` reads the
        # RATIO -- how far volatility has moved against its own baseline -- and
        # a boolean cannot express "twice normal" or say when it crossed.
        "long_volatility": long,
        "calm": [None if s is None or l is None or l <= 0 else s < l
                 for s, l in zip(short, long)],
        "rsi": {n: wilder_rsi(closes, n) for n in p["rsi"]},
        "volume_mean": {n: rolling_mean(volumes, n) for n in p["volume"]},
        "span_min": {n: rolling_min(spans, n) for n in p["compress"]},
        "width": width,
        "width_min": {n: rolling_min([w if w is not None else math.inf
                                      for w in width], n)
                      for n in p["compress"]},
        "month_start": from_start, "month_end": from_end,
        "day": day_of, "minute": minute_of, "ts": stamps,
        "session_index": session_index, "session_last": session_last,
        "cfg": spec, "periods": p, "symbol": symbol, "daily": daily,
        "bar_minutes": bar or tf.BAR_MINUTES,
    }
    ctx.update(extra_context(symbol, phase, bars, ctx, p, daily, bar,
                             context_blocks(only)))
    lo = is_start(symbol)
    sample = [v for v, b in zip(short, bars)
              if v is not None and lo <= b[TS] < IS_END]
    ctx["vol_target"] = statistics.median(sample) if sample else 0.3
    # A RUN OF ONLY THE BAR-COUNT WAVES READS ALMOST NONE OF THE ABOVE. Their
    # signals read `ctx["fb"]` and nothing else, and `backtest` reads the short
    # list in `BAR_WAVE_KEEPS`; the other forty-odd arrays were 0.5-1 GB per
    # worker at 5m, and memory is what caps the pool. Dropped only when EVERY
    # requested family is `fb_`/`sb_`, so no other run is touched.
    # Creator strategies read the whole series (overnight range, New York
    # clock windows) as five arrays.
    creators = _registry().CREATOR
    if only is None or set(only) & creators:
        fa = numpy.asarray(full, dtype=float) if full else numpy.zeros((0, 6))
        ctx["social_full"] = {"ts": fa[:, TS].astype(numpy.int64), "o": fa[:, O].copy(),
                          "h": fa[:, H].copy(), "l": fa[:, L].copy(),
                          "c": fa[:, C].copy()}
        del fa
    if only and all(name in creators for name in only):
        for key in [k for k in ctx if k not in BAR_WAVE_KEEPS | {"social_full"}]:
            del ctx[key]
        gc.collect()
    if only and all(name.startswith(("fb_", "sb_")) for name in only):
        for key in [k for k in ctx if k not in BAR_WAVE_KEEPS]:
            del ctx[key]
        gc.collect()
    if TRIM_WARMUP:
        _trim_warmup(bars, ctx, lo, p)
    return bars, compact(ctx)


def _event_context(symbol, spec, p, daily, bar, full, bars):
    """The context of a run of event strategies only, for a package other than
    `cfd_strategies`: the readings `backtest` itself needs (`BAR_WAVE_KEEPS`)
    and the full series, each built exactly as `context` builds it. `context`
    builds some sixty arrays and then drops all but these; at 1m that peak is
    several GB a process."""
    closes = [b[C] for b in bars]
    outside, _ = anchors(full, symbol, daily)
    annual = spec["calendar"] * p["session"]
    short = trailing_volatility(bars, p["vol"], annual)
    long = trailing_volatility(bars, p["long_vol"], annual)
    stamps = [b[TS] for b in bars]
    session_index, session_last = session_ordinals(bars, spec["session"][1], daily)
    ctx = {
        "in_rth": (rth_flags(bars, spec) if window_of(spec) == "off" and not daily
                   else None),
        "atr": average_true_range(bars, periods=p["atr"]),
        "risk": daily_risk(bars),
        "ema": {n: ema(closes, n) for n in p["trend"].values()},
        "overnight": outside, "volatility": short,
        "calm": [None if s is None or l is None or l <= 0 else s < l
                 for s, l in zip(short, long)],
        "day": [t // 86_400 for t in stamps],
        "minute": [t % 86_400 // 60 for t in stamps], "ts": stamps,
        "session_index": session_index, "session_last": session_last,
        "cfg": spec, "periods": p, "symbol": symbol, "daily": daily,
        "bar_minutes": bar or tf.BAR_MINUTES,
    }
    lo = is_start(symbol)
    sample = [v for v, b in zip(short, bars)
              if v is not None and lo <= b[TS] < IS_END]
    ctx["vol_target"] = statistics.median(sample) if sample else 0.3
    fa = numpy.asarray(full, dtype=float) if full else numpy.zeros((0, 6))
    ctx["social_full"] = {"ts": fa[:, TS].astype(numpy.int64), "o": fa[:, O].copy(),
                          "h": fa[:, H].copy(), "l": fa[:, L].copy(),
                          "c": fa[:, C].copy()}
    if TRIM_WARMUP:
        _trim_warmup(bars, ctx, lo, p)
    return compact(ctx)


#: `CFD_TRIM_WARMUP=1`: after the context is built on the FULL history (so every
#: value kept is bit-identical), each per-bar float series forgets the values
#: older than it can ever be read: 2x its own lookback + 2 sessions before the
#: first scored bar (`is_start`); a series with no lookback of its own keeps the
#: longest one in `periods` (252 sessions). Those slots become `None` -- the
#: missing sentinel every guard already handles -- and the floats are freed.
#: About 3/4 of a 15m context was warm-up floats from 2011-2014 (2026-10-31).
TRIM_WARMUP = os.environ.get("CFD_TRIM_WARMUP") == "1"


_FLOAT_OR_NONE = {float, type(None)}


def _trim_warmup(bars, ctx, lo, p):
    first = bisect.bisect_left([b[TS] for b in bars], lo)
    slack = 2 * p["session"]
    longest = []

    def walk(v):
        if isinstance(v, dict):
            for x in v.values():
                walk(x)
        elif isinstance(v, (list, tuple)):
            for x in v:
                walk(x)
        elif isinstance(v, int) and not isinstance(v, bool):
            longest.append(v)
    walk({k: v for k, v in p.items() if k not in ("session",)})
    default_need = max(longest) + slack
    size = len(bars)

    def cut(series, need):
        end = first - need
        if not isinstance(series, list) or len(series) != size or end <= 0:
            return
        head = series[:end]
        if not set(map(type, head)) <= _FLOAT_OR_NONE:
            return                  # ints, bools, timestamps: never touched
        series[:end] = [None] * end

    def visit(value, need):
        if isinstance(value, list):
            cut(value, need)
        elif isinstance(value, dict):
            for key, inner in value.items():
                own = (2 * key + slack if isinstance(key, int)
                       and not isinstance(key, bool) and key > 0 else need)
                visit(inner, max(own, slack) if own != need else need)
    for key, value in ctx.items():
        if key in ("cfg", "periods"):
            continue
        visit(value, default_need)

BAR_WAVE_KEEPS = frozenset((
    "atr", "calm", "cfg", "daily", "day", "minute", "ema", "overnight",
    "periods", "risk", "session_index", "session_last", "symbol", "ts",
    "volatility", "vol_target", "bar_minutes", "fb", "spread_rank",
    # `backtest` refuses `off`-window entries on it; dropping it let a
    # creators-only run enter inside the cash session.
    "in_rth"))


#: Missing reading. Replaces `None` in every float array the context carries.
#:
#: THE WHOLE POINT IS MEMORY. A Python list of 59,701 floats costs 32 bytes an
#: element -- 8 for the list slot and 24 for the boxed float -- and the context
#: holds about 172 such arrays, which is 328 MB on the FX pairs. The same data
#: as float64 is 8 bytes an element, 82 MB. Since Windows spawns rather than
#: forks, every worker holds a private copy, so that difference is the
#: difference between four workers on EURUSD and fifteen.
#:
#: THE PRICE IS THAT NaN IS SILENT WHERE `None` WAS LOUD. `None + 1` raises;
#: `nan + 1` is `nan`. Three idioms had to change everywhere they appear:
#:
#:     value is None        ->  value != value        (NaN is not equal to itself)
#:     if not risk          ->  if not risk or risk != risk   (NaN is TRUTHY)
#:     min(a, b) with a NaN ->  guard first; min is order-dependent on NaN
#:
#: Comparisons are the one place NaN behaves well: `nan > x` is False and
#: `nan < x` is False, so a threshold test on a missing reading declines to
#: trade all by itself. That is why the conversion is survivable at all.
#:
#: `exness_regression` exists to prove it changed nothing -- it scores a fixed
#: sample of every family before and after and compares the statistic dicts
#: exactly. Do not trust this conversion on inspection; run it.
MISSING = float("nan")

#: THE CONVERSION IS OFF UNTIL EVERY GUARD IS DONE, and this flag is why.
#:
#: `compact` is finished and correct; the sixty-four signal functions that read
#: its output are not. `regression verify` caught the failure mode on the first
#: attempt: `regime_switch` guards its variance ratio with `if ratio is None`,
#: which NaN passes, and then ends `return side if ratio >= 1.0 + band else
#: -side` -- where `nan >= x` is False, so the else branch fires and the family
#: TRADES ON A MISSING READING. It went from no trades at all to 82 trades on
#: TSLA, silently.
#:
#: Half-converted is the one state that must not ship: the arrays would be NaN
#: and the guards would still be looking for `None`. So the switch stays off,
#: the module keeps its list-and-`None` behaviour exactly as the 44 sealed
#: results were produced with, and turning it on is a single deliberate change
#: once `exness_regression verify` reports IDENTICAL.
COMPACT_CONTEXT = False


#: NOT named `valid`. `valid(params)` is imported from
#: `usoil_families_research` and decides whether a grid cell is legal
#: (`fast < slow`); defining a second `valid` here shadowed it and would have
#: silently accepted every impossible `ma_cross` corner.
def present(value):
    """True when a float reading is there -- against BOTH sentinels.

    `value == value` alone is wrong and cost a verify cycle to find: it detects
    NaN, but `None == None` is True, so a `None` reading sailed through the
    hot-path guard that `realized is not None` had been rejecting. Both
    sentinels have to be tested for as long as the conversion is staged, because
    an array is a list of `None` before the switch and float64 with NaN after,
    and the same guard has to be correct in both worlds.
    """
    return value is not None and value == value


#: Context keys holding one float per bar, or a dict of them. Converted to
#: float64 after the context is built rather than at each builder, so the
#: indicator code stays readable list-of-float Python and there is exactly one
#: place where the representation is decided.
FLOAT_ARRAYS = (
    "session_high", "session_low", "session_open", "atr", "risk", "vwap",
    "volatility", "long_volatility", "width", "obv", "rvol",
    "wick_upper", "wick_lower", "body",
    # The execution series. Float64 like every other reading, so a bar the
    # broker table never covered arrives at a signal as NaN and is refused by
    # `present` rather than raising on a `None` comparison.
    "spread", "spread_rank", "spread_ratio", "cover", "cover_rank",
)
#: NOT converted, deliberately: `sar_flip` and the `supertrend` direction hold
#: -1, 0 and 1, which CPython interns -- a list of them already costs 8 bytes an
#: element, so there is nothing to win, and float64 would turn an integer side
#: into 1.0 and quietly change the type flowing into the trade record.
FLOAT_TABLES = (
    "ema", "fast", "slow", "high", "low", "mean", "sigma", "rsi",
    "volume_mean", "span_min", "width_min", "plus_di", "minus_di", "adx",
    "aroon_up", "aroon_down", "stoch_fast", "stoch_slow", "cci", "macd_hist",
    "macd_line", "slope", "fit", "er", "vr", "skew", "mfi", "cmf",
    "obv_high", "obv_low", "supertrend_band", "pivot_high",
    "pivot_low", "prior_pivot_high", "prior_pivot_low", "avwap",
)
#: `xma` is a dict of dicts, and `relative` is a dict mixing arrays and tables.
#: Both are handled explicitly rather than by walking the structure, so a new
#: context key cannot be silently missed by a generic recursion.


def _floats(values):
    return numpy.array([MISSING if v is None else v for v in values],
                       dtype=numpy.float64)


def compact(ctx):
    """Convert every per-bar float array in `ctx` to float64 in place.

    Deliberately explicit about which keys it touches. A generic "convert
    anything that looks like a list of numbers" walk would also convert `day`,
    `minute` and `ts` -- which are integers read by `bisect` and by dict lookups
    where a float64 would silently change behaviour -- and `calm`, which is
    three-valued and whose `None` genuinely means "unknown" rather than
    "missing number".
    """
    if not COMPACT_CONTEXT:
        return ctx
    for key in FLOAT_ARRAYS:
        if isinstance(ctx.get(key), list):
            ctx[key] = _floats(ctx[key])
    for key in FLOAT_TABLES:
        table = ctx.get(key)
        if isinstance(table, dict):
            ctx[key] = {k: _floats(v) if isinstance(v, list) else v
                        for k, v in table.items()}
    if isinstance(ctx.get("xma"), dict):
        ctx["xma"] = {kind: {n: _floats(v) for n, v in table.items()}
                      for kind, table in ctx["xma"].items()}
    relative = ctx.get("relative")
    if relative:
        relative["line"] = _floats(relative["line"])
        for key in ("mean", "sigma", "high", "low", "own_high", "own_low",
                    "bench_high", "bench_low"):
            relative[key] = {n: _floats(v) for n, v in relative[key].items()}
    return ctx


def _registry():
    """The strategy package, imported at call time: core never imports it at
    load, so a strategy file can import core on its own."""
    import importlib  # noqa: PLC0415
    return importlib.import_module(f"new_sandbox.{STRATEGIES}")


def context_blocks(only=None):
    """The optional context blocks the requested families need, as a set.

    `None` for `only` means every family, which is what an unrestricted run asks
    for and what costs 201 MB a worker. Anything narrower pays only for what it
    reads.
    """
    families = _registry().FAMILIES
    wanted = families if only is None else only
    return {block for name in wanted for block in families[name].reads}


def extra_context(symbol, phase, bars, ctx, p, daily, bar, blocks=None):
    """The second wave's readings -- BUILT ONLY WHERE ASKED FOR.

    KEPT SEPARATE FROM `context` ON PURPOSE. The block above is the original
    study and every result already published was produced by it; folding a
    hundred new arrays into the same dict literal would make it impossible to
    see, in a diff, that none of the old readings changed. Nothing here is
    referenced by any of the first twenty-nine families.

    BUILDING ALL OF IT UNCONDITIONALLY CRASHED A MACHINE, and that is the whole
    reason for `blocks`. The full set is 116 full-length arrays on top of the
    original 56 -- on ES, 201 MB per worker against 60 -- and Windows
    `multiprocessing` spawns rather than forks, so fifteen workers each build a
    complete private copy. That is 3.6 GB at peak against the original study's
    1.4 GB, before counting fifteen interpreters. Cell count only went up 1.5x;
    memory went up 3.3x, and memory is what fell over.

    So each family declares what it `reads` and this builds the union. A
    `--groups original` run now allocates nothing here at all, and `--groups
    xma` builds the average zoo and none of the other twenty blocks.

    THE COST IS STILL PAID ONCE. A worker builds this at start-up and then runs
    hundreds of thousands of cells against it, so an O(n*p) construction --
    `cci`, `swing_pivots` -- is a few seconds at launch rather than a multiplier
    on the search. What is NOT acceptable is a signal that computes anything
    windowed itself, and none of them do.
    """
    if blocks is None:
        blocks = context_blocks()
    closes = [b[C] for b in bars]
    out = {}


    if "xma" in blocks:
        # Only the (kind, period) pairs any cell can actually reach. All six
        # averages are crossed against the fast/slow periods by `xma_cross`, but
        # `xma_slope` and `xma_ribbon` read only the three ends of the lag
        # spectrum -- so building six kinds over the union of every period set
        # allocated a third more arrays than any cell could ever index.
        cross = sorted({*p["xma_fast"], *p["xma_slow"]})
        shape = sorted({*p["xma_slow"], *p["ribbon"]})
        both = sorted({*cross, *shape})
        out["xma"] = {
            kind: {n: moving_average(kind, closes, n)
                   for n in (both if kind in XMA_SHAPE_KINDS else cross)}
            for kind in MA_KINDS}

    if "wick" in blocks:
        upper, lower, body = wick_ratios(bars)
        out.update(wick_upper=upper, wick_lower=lower, body=body)

    if "adx" in blocks:
        plus, minus, adx = {}, {}, {}
        for n in p["adx"]:
            plus[n], minus[n], adx[n] = adx_dmi(bars, n)
        out.update(plus_di=plus, minus_di=minus, adx=adx)

    if "aroon" in blocks:
        up, down = {}, {}
        for n in p["aroon"]:
            up[n], down[n] = aroon(bars, n)
        out.update(aroon_up=up, aroon_down=down)

    if "stoch" in blocks:
        fast, slow = {}, {}
        for n in p["stoch"]:
            fast[n], slow[n] = stochastic(bars, n, p["stoch_smooth"])
        out.update(stoch_fast=fast, stoch_slow=slow)

    if "cci" in blocks:
        out["cci"] = {n: cci(bars, n) for n in p["cci"]}

    if "macd" in blocks:
        line, histogram = {}, {}
        for setting in p["macd"]:
            values, _trigger, gap = macd(closes, *setting)
            line[setting], histogram[setting] = values, gap
        out.update(macd_line=line, macd_hist=histogram)

    if "linreg" in blocks:
        slope, fit = {}, {}
        for n in p["linreg"]:
            slope[n], fit[n] = linreg(closes, n)
        out.update(slope=slope, fit=fit)

    if "er" in blocks:
        out["er"] = {n: efficiency_ratio(closes, n) for n in p["er"]}


    if "skew" in blocks:
        out["skew"] = {n: rolling_skew(closes, n) for n in p["skew"]}


    if "obv" in blocks:
        # `obv_divergence` compares the OBV channel with the PRICE channel at
        # the same lookback, so the two have to exist over the same period set:
        # a channel the family can ask for and the OBV cannot is a KeyError, not
        # a missing reading.
        obv = on_balance_volume(bars)
        channels = sorted({*p["obv"], *p["channels"]})
        out.update(
            obv=obv,
            obv_high={n: rolling_extreme(obv, n, True) for n in channels},
            obv_low={n: rolling_extreme(obv, n, False) for n in channels})

    if "rvol" in blocks:
        # `relative_volume` compares a bar with the same clock minute on earlier
        # days, which has no meaning when there is one bar a day -- every day
        # would be its own minute. The family is intraday-scoped for that
        # reason; the `None` keeps its guard honest if that ever changes.
        out["rvol"] = None if daily else relative_volume(bars)

    if "supertrend" in blocks:
        trend, band = {}, {}
        for multiple in SUPERTREND_MULTIPLES:
            trend[multiple], band[multiple] = supertrend(
                bars, ctx["atr"], multiple)
        out.update(supertrend=trend, supertrend_band=band)

    if "sar" in blocks:
        out["sar_flip"] = parabolic_sar(bars, SAR_STEP, SAR_CAP)[1]

    if "pivots" in blocks:
        high, prior_high, low, prior_low = {}, {}, {}, {}
        for wing in p["wing"]:
            (high[wing], prior_high[wing],
             low[wing], prior_low[wing]) = swing_pivots(bars, wing)
        out.update(pivot_high=high, pivot_low=low,
                   prior_pivot_high=prior_high, prior_pivot_low=prior_low)


    if "floor_pivots" in blocks:
        out["floor_pivots"] = floor_pivots(bars)


    if "opening" in blocks:
        # One bar, because `gated_orb` fixes the opening window and sweeps the
        # gate instead -- asking "how long is the range" and "which confirmer"
        # in the same grid would answer neither.
        out["opening"] = None if daily else opening_ranges(bars, (1,))

    if "relative" in blocks:
        reference = benchmark_closes(symbol, phase, bars, bar)
        if reference is None:
            out["relative"] = None
        else:
            line = relative_line(closes, reference)
            # The ratio is a price series, so it gets exactly the machinery a
            # price gets -- channels and a z-score -- and nothing bespoke.
            #
            # The leading `None`s, from before the benchmark's own first row,
            # are CUT rather than filled. Substituting a placeholder and running
            # the rolling statistics over the whole array would leave every mean
            # and every channel wrong for a further `n` bars past the join, in a
            # way no signal-side `is None` test could catch -- the numbers would
            # be present, finite and meaningless.
            first = next((i for i, v in enumerate(line) if v is not None),
                         len(line))
            tail = line[first:]
            pad = [None] * first

            def carry(values):
                return pad + list(values)

            means, sigmas = {}, {}
            for n in p["rel"]:
                mean, sigma = rolling_mean_sigma(tail, n)
                means[n], sigmas[n] = carry(mean), carry(sigma)
            # The two series' OWN channels, at the ratio's own periods.
            # `idio_break` compares "did the name break out" with "did the
            # benchmark break out", which is a pair of absolute statements the
            # ratio line cannot make: a ratio extreme happens when the name
            # merely falls less, and nothing broke out at all.
            benchmark_tail = reference[first:]
            out["relative"] = {
                "line": line, "mean": means, "sigma": sigmas,
                "high": {n: carry(rolling_extreme(tail, n, True))
                         for n in p["rel"]},
                "low": {n: carry(rolling_extreme(tail, n, False))
                        for n in p["rel"]},
                "own_high": {n: rolling_extreme(closes, n, True)
                             for n in p["rel"]},
                "own_low": {n: rolling_extreme(closes, n, False)
                            for n in p["rel"]},
                "bench_high": {n: carry(rolling_extreme(benchmark_tail, n, True))
                               for n in p["rel"]},
                "bench_low": {n: carry(rolling_extreme(benchmark_tail, n, False))
                              for n in p["rel"]},
                "benchmark": reference, "name": BENCHMARK[symbol],
            }

    # ---- the fourth wave -------------------------------------------------- #


    # ---- the sixth wave ---------------------------------------------------- #
    #
    # TWENTY MORE BLOCKS, AND THE `reads` DISCIPLINE IS WHY THAT IS SAFE. Built
    # end to end on a 60,000-bar series -- which is what a 30m table holds over
    # the full window -- the whole wave costs 7.9 seconds and about forty
    # arrays. That is only paid by a run that asks for all of it; `--groups
    # pathstat` builds six blocks and none of the other fourteen.
    #
    # NOTHING HERE IS WINDOWED INSIDE A SIGNAL, with one deliberate exception:
    # `adaptive` reads a z-score at a period the bar itself chooses, which
    # cannot be tabulated in advance. It is served from prefix sums instead, so
    # the signal still does O(1) work -- see the `prefix` block.

    if "hurst" in blocks:
        out["hurst"] = {n: hurst_exponent(closes, n) for n in p["hurst"]}

    if "entropy" in blocks:
        out["entropy"] = {n: permutation_entropy(closes, n)
                          for n in p["entropy"]}


    if "kendall" in blocks:
        out["kendall"] = {n: mann_kendall_z(closes, n) for n in p["kendall"]}


    if "jump" in blocks:
        out["jump"] = {n: bipower_jump(closes, n) for n in p["jump"]}


    if "amihud" in blocks:
        out["amihud"] = {n: amihud(bars, n) for n in p["amihud"]}

    if "estimators" in blocks:
        parkinson, garman, close_var = {}, {}, {}
        for n in p["estimator"]:
            parkinson[n], garman[n], close_var[n] = variance_estimators(
                bars, n)
        out.update(parkinson=parkinson, garman_klass=garman,
                   close_var=close_var)


    if "roofing" in blocks:
        out["roofing"] = {pair: roofing_filter(closes, pair[0], pair[1])
                          for pair in p["roof"]}


    if "kalman" in blocks:
        level, slope = kalman_trend(closes)
        out.update(kalman_level=level, kalman_slope=slope)

    if "fracdiff" in blocks:
        # The differenced series is not zero-mean and its scale depends on the
        # order, so a raw threshold on it would mean a different thing at each
        # `d`. It is standardised against its OWN trailing statistics, and the
        # leading `None`s are CUT before the rolling window rather than filled
        # -- the same treatment, and for the same reason, as the `relative`
        # block above: a substituted placeholder would leave every mean wrong
        # for a further `n` bars in a way no signal-side guard could catch.
        series, means, sigmas = {}, {}, {}
        window = 20 * p["unit"]
        for order in p["fracdiff"]:
            line = frac_diff(closes, order)
            series[order] = line
            first = next((i for i, v in enumerate(line) if v is not None),
                         len(line))
            tail = line[first:]
            pad = [None] * first
            mean, sigma = rolling_mean_sigma(tail, window)
            means[order] = pad + list(mean)
            sigmas[order] = pad + list(sigma)
        out.update(fracdiff=series, fracdiff_mean=means, fracdiff_sigma=sigmas)


    if "halflife" in blocks:
        out["halflife"] = {n: ou_half_life(closes, n)
                           for n in p["halflife"]}

    if "prefix" in blocks:
        # PREFIX SUMS OF THE CLOSES AND THEIR SQUARES, so a mean and a standard
        # deviation over ANY window ending at any bar are two subtractions.
        #
        # This exists for exactly one family. `half_life` measures its own
        # lookback every bar and then wants a z-score over that many bars, and
        # the lookback is a different integer at every bar -- so there is no
        # finite set of periods to tabulate, and the alternative was a signal
        # that summed a window itself, which is the one thing `extra_context`'s
        # contract forbids. With these it is O(1) per bar like everything else.
        total = [0.0] * (len(closes) + 1)
        square = [0.0] * (len(closes) + 1)
        for index, value in enumerate(closes):
            total[index + 1] = total[index] + value
            square[index + 1] = square[index] + value * value
        out.update(prefix_sum=total, prefix_square=square)

    if "cusum" in blocks:
        # One event series per threshold multiple. The filter is STATEFUL --
        # it resets after every event -- so it cannot be evaluated at a
        # threshold the signal picks; each multiple is its own precomputed run.
        # PER BAR, NOT ANNUALISED. `ctx["volatility"]` is an annualised
        # fraction and `cusum_events` accumulates one-bar log returns, so
        # thresholding one with the other is out by sqrt(annual_periods) --
        # about 90 at 30m -- and the filter fires a couple of dozen times in
        # seven years instead of a few hundred. ATR over the close is the bar's
        # own typical log move and is the unit every other threshold in this
        # module is expressed in.
        unit = [None if not present(a) or not present(c) or c <= 0
                else a / c
                for a, c in zip(ctx["atr"], closes)]
        out["cusum"] = {
            multiple: cusum_events(
                closes, [None if v is None else multiple * v for v in unit])
            for multiple in p["cusum"]}

    if "quantile" in blocks:
        upper, lower = {}, {}
        for n in p["quantile"]:
            for share in QUANTILE_EDGES:
                upper[(n, share)], lower[(n, share)] = quantile_channel(
                    closes, n, share)
        out.update(quantile_high=upper, quantile_low=lower)

    if "value_area" in blocks:
        out["value_area"] = None if daily else session_value_areas(bars)

    return out


# --------------------------------------------------------------------------- #
# signals
#
# The symbol-agnostic ones are imported from `usoil_families_research`, which is
# their single implementation. Only the three that need this symbol's session or
# period table are defined here.
# --------------------------------------------------------------------------- #


# --------------------------------------------------------------------------- #
# additional families
#
# Every one returns +1, -1 or None and is called only on an in-session bar with
# no position and no pending entry. `rolling_extreme` already excludes the
# current bar, so a close CAN exceed a channel it is being compared against.
#
# The point of a family is to be a distinct THESIS, not a distinct formula. Two
# rules that fire on the same bars for the same reason are one hypothesis wearing
# two hats, and they double the search budget while adding nothing -- so each of
# these is here because it reads something the others cannot see.
# --------------------------------------------------------------------------- #

def _late(ctx, bar, params):
    """True once the session is past this cell's entry cutoff."""
    return (not ctx["daily"]
            and bar[TS] % 86_400 // 60 > params["last_entry_minute"])


# --------------------------------------------------------------------------- #
# second wave
#
# Thirty-three more theses. The bar for adding one was not "is this a known
# indicator" -- it was: NAME A BAR ON WHICH THIS FIRES AND NO EXISTING FAMILY
# DOES, AND SAY WHY THE TWO DISAGREE. Every docstring below answers that
# question against the family it is closest to, because a rule that fires on the
# same bars for the same reason as an existing one is not a new hypothesis; it
# is the same hypothesis charged twice to the search budget.
#
# Three things were deliberately NOT added, and it is worth recording why:
#
#   * Williams %R -- an inverted stochastic, identical bars, identical sign.
#   * A Bollinger %B family -- `zscore` with the axis renamed.
#   * A gap-fill family -- `gap` already reads the same event; whether it fills
#     is the exit question, and exits are a shared axis.
#
# WHAT THIS COSTS. The budget roughly triples. That is the price of covering
# ground the first twenty-nine could not see, and it is only defensible because
# `--groups` lets a run take one thesis group at a time and because `why` prices
# the whole grid against coin flips. Read `budget` before starting, and do not
# read a winner out of a 60-family sweep without the null beside it.
# --------------------------------------------------------------------------- #

# ---- the moving-average zoo ------------------------------------------------ #


# ---- trend quality and regime ---------------------------------------------- #


# ---- oscillators ----------------------------------------------------------- #


# ---- price geometry -------------------------------------------------------- #


# ---- volume, read cumulatively --------------------------------------------- #


# ---- relative to a benchmark ----------------------------------------------- #


# ---- the calendar, once more ----------------------------------------------- #


# --------------------------------------------------------------------------- #
# COMBINATIONS
#
# Thirteen families whose thesis is not a reading but a PAIRING of readings, and
# the reason they are a section rather than thirteen more entries in the list
# above is that every one of them had to survive the same objection first:
#
#   THE SHARED GRID ALREADY GATES EVERY FAMILY, TWICE.
#
# `common` hands every one of the sixty-two an `ema_20d`/`ema_50d` trend filter
# and a `calm` volatility filter. So "ORB plus a moving average" and "VWAP plus
# a volatility regime" are not new strategies -- they are cells the study has
# been scoring since the first run, and adding them as families would be a way
# of counting the same hypothesis twice while calling the duplicate a discovery.
#
# What is genuinely absent is everything a combination can mean BEYOND
# `price > EMA`:
#
#   a confirmer that is not a moving average    `gate_opinion`
#   a confirmer read the WRONG way round        `polarity`
#   many weak readings voting                   `confluence`
#   one reading choosing which RULE runs        `regime_router`
#   a setup and a trigger on DIFFERENT bars     `two_stage`, `break_retest`
#   a trigger that fired and then FAILED        `trap`
#   the same construct at two horizons          `nested`
#   two constructs turning at the same time     `cross_timing`
#   two independent LEVELS at the same price    `level_confluence`
#   a move the benchmark did not make           `idio_break`
#
# The last six matter most, because they fire on bars where no existing family
# fires AT ALL rather than on a subset of some family's bars. A gate can only
# ever refuse trades an ungated family already took, so its result is bounded by
# that family's; a two-stage rule enters on the breakout bar while `squeeze`
# entered on the compression bar three bars earlier, at a different price and
# often on the other side.
#
# WHY NONE OF THESE ACCUMULATE STATE. `session_running` says it plainly: the
# engine calls a signal only on bars with no open position, so a rule that built
# its own running window would silently skip bars and measure a short day.
# Everything here therefore reads precomputed arrays or scans BACKWARDS over a
# bounded window -- at most eight bars -- and `gated_orb` reads the `opening`
# block rather than accumulating the range the way `orb` still does.
#
# WHAT THIS COSTS. Roughly a third more search budget on top of the 76,356 cells
# the other sixty-two spend at 30m, and a combination study is exactly the kind
# that inflates a budget quietly: a pairing multiplies two axis sets and then
# multiplies the 72-cell `common` grid on top of that. `budget --groups
# gate,combo` prints the number, and nothing here should be read before `why`
# has priced it -- a coin flip picking the best of 28,000 draws is not obviously
# worse than a thesis picking the best of 28,000.
# --------------------------------------------------------------------------- #

#: The confirmers a gated family can consult, and the context block each needs.
#:
#: DELIBERATELY NOT A MOVING AVERAGE. `common` already supplies two of those to
#: every family in the study, so a moving-average gate here would measure a cell
#: the original grid has scored since the first run. Each of these says
#: something an EMA cannot: `adx` separates "trending" from "up", `obv` reads
#: participation rather than price, `rvol` asks whether anybody was there, and
#: `relative` asks whether the move belongs to the name or to its index.
GATE_READS = {
    "rsi": (),
    "vwap": (),
    "adx": ("adx",),
    "macd": ("macd",),
    "supertrend": ("supertrend",),
    "obv": ("obv",),
    "rvol": ("rvol",),
    "relative": ("relative",),
}
GATES = tuple(GATE_READS)


def gate_reads():
    """Every block the gate vocabulary can reach, as a tuple for `Family.reads`.

    The union rather than the per-cell requirement, because a worker builds its
    context once for the whole grid and the grid sweeps every gate. That is six
    blocks -- `adx`, `macd`, `supertrend`, `obv`, `rvol`, `relative` -- and it is
    why `--groups gate` is not a cheap run.
    """
    return tuple(sorted({block for blocks in GATE_READS.values()
                         for block in blocks}))


def gate_choices(symbol, daily):
    """The gates that can actually be READ here, as an axis.

    Dropped rather than left in to return `None` forever: an axis value that
    never produces a signal is not a negative result about the gate, it is a
    dead cell that still costs budget and still dilutes the neighbour test.

      * `vwap` and `rvol` need a session -- a daily bar has one VWAP point and no
        same-clock-minute comparison to make -- so they go on daily bars.
      * `relative` needs a benchmark, which only the US names, JPM and ETHUSD
        have.
    """
    return tuple(name for name in GATES
                 if not (daily and name in ("vwap", "rvol"))
                 and not (name == "relative" and symbol not in BENCHMARK))


def gate_opinion(name, index, bars, ctx):
    """One confirmer's view at `index`: 1 long, -1 short, 0 none, `None` unreadable.

    THE THREE-VALUED RETURN IS THE POINT. A gate that is merely readable is not
    the same as a gate that has something to say, and collapsing the two would
    turn `adx` -- which is explicitly silent below 20, because a direction read
    off a flat DMI is noise -- into a coin flip on exactly the bars it was built
    to sit out. `0` refuses the trade under either polarity; `None` refuses it
    too, but for a different reason and without claiming the market was
    undecided.
    """
    bar, p = bars[index], ctx["periods"]
    if name == "rsi":
        # The SLOW RSI, at 50. `rsi` the family trades the fast one at an
        # extreme; this reads the same construct as a standing bias, which is
        # the opposite use of it and is why the two do not collide.
        value = ctx["rsi"][p["rsi"][1]][index]
        if not present(value):
            return None
        return 1 if value > 50.0 else -1 if value < 50.0 else 0
    if name == "vwap":
        line = ctx["vwap"]
        if line is None:
            return None
        value = line[index]
        if not present(value):
            return None
        return 1 if bar[C] > value else -1 if bar[C] < value else 0
    if name == "adx":
        period = p["adx"][1]
        strength = ctx["adx"][period][index]
        plus, minus = ctx["plus_di"][period][index], ctx["minus_di"][period][index]
        if not present(strength) or not present(plus) or not present(minus):
            return None
        # Wilder's own threshold, and the only gate in the vocabulary that can
        # decline to have a view while being perfectly readable.
        if strength < 20.0:
            return 0
        return 1 if plus > minus else -1
    if name == "macd":
        value = ctx["macd_hist"][p["macd"][1]][index]
        if not present(value):
            return None
        return 1 if value > 0 else -1 if value < 0 else 0
    if name == "supertrend":
        # The wide band. The narrow one flips on ordinary pullbacks, which makes
        # it a trigger rather than a state, and a gate wants the state.
        value = ctx["supertrend"][SUPERTREND_MULTIPLES[-1]][index]
        if value is None:
            return None
        return value if value in (1, -1) else 0
    if name == "obv":
        channel = p["obv"][0]
        line = ctx["obv"][index]
        top, bottom = ctx["obv_high"][channel][index], ctx["obv_low"][channel][index]
        if (not present(line) or not present(top) or not present(bottom)
                or top <= bottom):
            return None
        middle = 0.5 * (top + bottom)
        return 1 if line > middle else -1 if line < middle else 0
    if name == "rvol":
        # PARTICIPATION, GIVEN A SIGN. Relative volume has no direction of its
        # own, so a bare "volume is high" gate would refuse nothing on one side
        # and everything on the other. Signing it by this bar's own body makes it
        # the only gate in the set that asks whether the move being entered was
        # one anybody actually traded.
        table = ctx["rvol"]
        if table is None:
            return None
        value = table[index]
        if not present(value):
            return None
        if value < 1.5:
            return 0
        move = bar[C] - bar[O]
        return 1 if move > 0 else -1 if move < 0 else 0
    if name == "relative":
        relative = ctx.get("relative")
        if not relative:
            return None
        period = p["rel"][1]
        line = relative["line"][index]
        mean, sigma = relative["mean"][period][index], relative["sigma"][period][index]
        if (not present(line) or not present(mean) or not present(sigma)
                or sigma <= 0):
            return None
        z = (line - mean) / sigma
        return 1 if z > 0.5 else -1 if z < -0.5 else 0
    raise KeyError(f"unknown gate {name!r}")


def gate_accepts(name, index, bars, ctx, side, polarity):
    """Whether the gate lets `side` through.

    `polarity` IS A HYPOTHESIS, NOT A CONTROL. `oppose` is not the null of
    `confirm` -- it is the claim that the confirmer is a contrary indicator, and
    on a breakout it names a specific and well-known setup: break the range while
    the slow oscillator is still on the other side of its midline, which is the
    first leg out of a base rather than the fifth bar of a trend. If both
    polarities pass the gates, the gate is reading noise, and the thing to look
    at is the neighbour count rather than the return.
    """
    view = gate_opinion(name, index, bars, ctx)
    if view is None or view == 0:
        return False
    return view == side if polarity == "confirm" else view == -side


#: The mean-reversion entries `gated_fade` chooses between, at FIXED thresholds.
#:
#: Fixed on purpose. Each of these already exists as a family with its own swept
#: threshold, and re-sweeping them here would ask two questions at once -- "does
#: the gate help" and "was the threshold wrong" -- and answer neither. The values
#: are the middle of each family's own published sweep, so a gated result is
#: comparable with the ungated one cell for cell.
FADE_TRIGGERS = ("zscore", "vwap_dev", "rsi_extreme", "keltner")


def fade_choices(daily):
    """`vwap_dev` needs a session VWAP, which a daily bar does not have."""
    return tuple(n for n in FADE_TRIGGERS if not (daily and n == "vwap_dev"))


def fade_side(name, index, bars, ctx):
    """The side a mean-reversion construct would take, or `None` for no extreme.

    `None` here means "nothing is stretched", which is the ordinary state of the
    market and not a missing reading. `confluence` maps it to a zero vote for
    that reason; a gated family simply does not fire.
    """
    bar, p = bars[index], ctx["periods"]
    atr = ctx["atr"][index]
    if not atr or not present(atr):
        return None
    if name == "zscore":
        period = p["zscore"][1]
        mean, sigma = ctx["mean"][period][index], ctx["sigma"][period][index]
        if not present(mean) or not present(sigma) or sigma <= 0:
            return None
        z = (bar[C] - mean) / sigma
        return -1 if z > 2.0 else 1 if z < -2.0 else None
    if name == "vwap_dev":
        line = ctx["vwap"]
        if line is None:
            return None
        value = line[index]
        if not present(value):
            return None
        distance = (bar[C] - value) / atr
        return -1 if distance > 1.0 else 1 if distance < -1.0 else None
    if name == "rsi_extreme":
        value = ctx["rsi"][p["rsi"][0]][index]
        if not present(value):
            return None
        return -1 if value > 75.0 else 1 if value < 25.0 else None
    if name == "keltner":
        reference = ctx["ema"][p["trend"]["ema_20d"]][index]
        if not present(reference):
            return None
        distance = (bar[C] - reference) / atr
        return -1 if distance > 2.0 else 1 if distance < -2.0 else None
    raise KeyError(f"unknown fade trigger {name!r}")


def _breakout_levels(name, index, bars, ctx):
    """`(upper, lower)` for a level construct AT `index`, or `(None, None)`.

    Evaluated at the index asked for rather than at the current bar, because
    `trap` and `break_retest` both need the level AS IT STOOD when it broke. A
    Donchian channel that has since expanded past the failed break would make
    every trap look like a level that is still holding.
    """
    p = ctx["periods"]
    if name == "pdr":
        window = ctx["prior_range"].get(ctx["day"][index])
        return window if window else (None, None)
    if name == "donchian":
        channel = 4 * p["unit"]
        return ctx["high"][channel][index], ctx["low"][channel][index]
    if name == "swing":
        wing = p["wing"][1]
        return ctx["pivot_high"][wing][index], ctx["pivot_low"][wing][index]
    raise KeyError(f"unknown level {name!r}")


# ---- gated entries: one thesis, one independent confirmer ------------------ #


# ---- fused theses: neither reading is a filter of the other ---------------- #


# --------------------------------------------------------------------------- #
# THE FOURTH WAVE: THE NIGHT, THE ALMANAC, THE HORIZON, AND THE PAIR
#
# The first sixty-two families read a price against a window, an oscillator or a
# date. The thirteen combination families pair two of those readings. All
# seventy-five share one property that nobody wrote down until the study was
# asked for daily strategies: SIXTY-THREE OF THEM ARE FLATTENED AT THE SESSION
# CLOSE, and the twelve that are not were written as intraday rules that happen
# to be allowed to hold. Run at `--bar-minutes 1440` the same seventy-five
# become "the same rules on a coarser bar" rather than daily strategies, because
# not one of them was designed around anything a day contains.
#
# THE FOUR THINGS A DAY CONTAINS THAT NO EXISTING FAMILY READS:
#
#   the night        A session return is the sum of two exposures with different
#                    signs, different variances and different mechanisms -- the
#                    gap taken with the market shut, and the daytime move every
#                    other family here trades. The close series has already
#                    added them together, so no rolling window on it can
#                    separate them, and nothing in the study holds a position
#                    from one close to the next open. `night` is seven families
#                    whose entire exposure is the leg the module has never
#                    priced, in a THIRD holding regime the engine did not have.
#
#   the almanac      `seasonality` bets on a month and `turn_of_month` on a month
#                    boundary. Neither can express an expiry, a closure, a
#                    quarter boundary, or any window that was named in print
#                    before this study existed. `almanac` is four families over
#                    a FIXED list of such dates -- fixed because a family that
#                    swept start/end pairs would be `seasonality`'s twenty-four
#                    coin flips raised to a power.
#
#   the horizon      The longest lookback in the study is 252 sessions and the
#                    longest hold is fifteen. So a rule can look back a year and
#                    must act on the next three weeks, which excludes every
#                    published construct about the next quarter. `horizon` is
#                    seven families at position scale, on a grid whose exits run
#                    to sixty sessions, reading three things no window reads at
#                    all: the AGE of a state, a return with its most recent
#                    month CUT OUT, and a level fixed by the calendar rather
#                    than recomputed every bar.
#
#   the pair         The `relative` group divides the name by its benchmark, and
#                    a ratio answers exactly one question: which went up more.
#                    It cannot tell "index +2%, name +0.4%" from "index -0.4%,
#                    name -2%", and it cannot see a beta that is not one.
#                    `crossasset` is three families on the regression instead of
#                    the ratio -- correlation, beta and the residual.
#
# EVERY ONE STILL HAD TO ANSWER THE ADMISSION TEST the third wave introduced:
# name a bar on which this fires and no existing family does, and say why the
# two disagree. One candidate failed it and was dropped rather than shipped: a
# `weekend` family holding Friday's close to Monday's open is exactly
# `night_drift` with `weekday=4` and `nights_1`, because the context's bar list
# has no weekend rows and "one session later" is already Monday.
# --------------------------------------------------------------------------- #


# ---- the night ------------------------------------------------------------- #


# ---- the almanac ----------------------------------------------------------- #


# ---- the horizon ----------------------------------------------------------- #


# ---- the pair, on the regression rather than the ratio --------------------- #


# --------------------------------------------------------------------------- #
# THE FIFTH WAVE: WHAT "HOLD IT FOR MONTHS" ACTUALLY NEEDED
#
# The fourth wave added a `horizon` group and it passed once in 168 slots. That
# was read as "position scale does not work here" and it was the wrong reading,
# for two reasons found afterwards.
#
# THE FIRST IS THAT THE COST MODEL WAS INCOMPLETE, and at this horizon it was
# incomplete by more than the entire edge. `cost_bp` charged the spread once at
# entry and nothing else, so a sixty-day hold was priced exactly like a scalp.
# Financing on this account runs 1.5-5 bp of notional PER NIGHT -- 9.6x the
# whole round-trip spread per night on DE40, 6.4x on NQ -- which is 97-294 bp
# over sixty days. `financing_price` now charges it, and every months-scale
# result in this module before that change was overstated by more than any edge
# it ever found.
#
# THE SECOND IS THAT THE ENTRIES WERE MISSING RATHER THAN FAILING. `horizon`
# held for up to sixty days but nothing in it looked back further than a year,
# and three constructs that define the literature had no expression at all:
#
#   long_channel         `swing_donchian` stops at 55 sessions, so turtle-scale
#                        breakout -- what most people mean by trend following --
#                        was unreachable at every timeframe the study offers.
#   multi_horizon_trend  `tsmom` votes on ONE lookback. The published rule is an
#                        ensemble over three, and an ensemble is not a filter:
#                        it fires where all three agree, which is a bar set
#                        neither of the singles produces.
#   long_reversal        the longest lookback anywhere was 252 sessions, so the
#                        three-to-five year reversal could not be stated.
#
# AND ONE FACTOR THE MODULE HAD NEVER TOUCHED. `vix_1d` covers 2017-2026 and was
# read by nothing: every exogenous series in the study was a PRICE of the same
# asset class, reached through `BENCHMARK`. Implied volatility is a different
# kind of input -- a forward-looking risk premium rather than a return -- and
# the two families that read it (`vix_regime`, `vol_risk_premium`) are the only
# ones here whose signal is not derived from the traded series at all.
#
# WHAT CARRY TURNED OUT TO BE. It was requested as a signal and it cannot be one
# here: MT5 exposes only TODAY's swap and the store has no rate history, so the
# sign of the carry is a single number known at the end of the sample. What is
# testable is the asymmetry it creates -- on NQ, ES, DE40 and BTC the short side
# is financed at zero and the long side at 1.8-2.1 bp a night -- and
# `swap_side_bias` tests exactly that and nothing more. Read its docstring
# before reading its result; it is the most compromised family in the module.
# --------------------------------------------------------------------------- #


# --------------------------------------------------------------------------- #
# THE SIXTH WAVE
#
# WHERE IT CAME FROM. The first five waves were scored on 39 symbols at 30m and
# the result is legible: what passed its holdout AND its own coin-flip null
# clusters into five archetypes and nothing else.
#
#   volatility_breakout  14/20 symbols   an ATR-scaled break of the day's open
#   vol_regime            5/7            the volatility TRANSITION, not a filter
#   swing_ma              9/13           a slow cross, held past the close
#   pullback              6/10           a retrace inside an established trend
#   floor_pivot           9/19           a level the market did not trade at
#   rvol / mfi            8/12           participation, not price
#   level_confluence      8/18           two independent levels at one price
#   confluence            4/13           a vote, and the winners all FADE
#   nested                2/14           but +108% on BTC and +43% on ETHUSD
#
# and the shared axes agree with each other across all of it: `trail_1.5` won
# 187 of 298 passing cells against 54 for the next best exit, and `breakout`
# beat `fade` and `follow` combined. What lost is equally legible -- `xma_slope`
# 1/14, `cross_timing` 1/12, `cmf` 0/4, `rsi` 0/3 -- and those are the families
# that read a SMOOTHED PRICE and nothing else.
#
# So the wave is built on the reading that the winners have in common: they are
# statements about the STATE OF THE PROCESS -- is it trending, is it expanding,
# is anybody there, is this level real -- rather than about the level of a
# smoothed price. Every family below is a different way of asking that, using a
# statistic the module could not previously compute.
#
# THE ADMISSION TEST IS UNCHANGED AND WAS APPLIED TO EVERY ONE: name a bar on
# which this fires and no existing family does, and say why the two disagree.
# Three candidates were rejected by it and are recorded rather than quietly
# dropped -- a Katz fractal dimension (a monotone transform of `efficiency`, see
# `exness_indicators`), a Bollinger %B (`zscore` with a different constant), and
# a Chande momentum oscillator (`rsi` rescaled).
#
# WHAT IT COSTS. Twenty context blocks, 7.9 seconds to build all of them on a
# 60,000-bar series, and roughly forty arrays -- against `gate`'s six blocks.
# The budget is what needs watching, not the memory: run `budget --groups
# pathstat,micro,filter,adaptive,fusion` before a sweep and read
# [[coin-flip-control-beats-real-signals]] before reading any winner.
# --------------------------------------------------------------------------- #

# ---- pathstat: what KIND of process is this ------------------------------- #


# ---- micro: what the bar says about liquidity and jumps ------------------- #


# ---- filter: the things a moving average is not --------------------------- #


# ---- adaptive: the rule sizes its own horizon ----------------------------- #


# ---- fusion: the winners, fused ------------------------------------------- #
#
# THE ADMISSION BAR IS HIGHER HERE THAN ANYWHERE ELSE IN THE MODULE, and the
# `gate` group's own docstring says why: a gated family's trades are always a
# SUBSET of the ungated family's, so its result is bounded by it and adding one
# is a way of counting one hypothesis twice. The shared `common` grid already
# gates every family in the study with an `ema_20d`/`ema_50d` trend filter and a
# `calm` volatility filter, so "volatility_breakout plus a moving average" is a
# cell that has been scored since the first run.
#
# So each of these six had to fire on a bar where NEITHER parent fires, and the
# reason is stated in each docstring. Two of them -- `regime_breakout` and
# `adaptive_pullback` -- change a parent's THRESHOLD from a constant into a
# function of a state, which moves the entry bar rather than removing it; the
# other four read a construct neither parent contains.


# --------------------------------------------------------------------------- #
# live: the families that read the execution itself
#
# EVERY OTHER FAMILY IN THIS MODULE TREATS COST AS A CONSTANT IT PAYS AND
# CANNOT SEE. Since `install_fills`, the spread the account crossed in
# each bar's own minute is on hand -- the same number `backtest` now charges --
# and these six read it as a READING rather than as a bill.
#
# Two separate claims, and they are tested separately so a result can be
# attributed:
#
#   COST. The measured spread is 4-12x the per-symbol constant on the index
#   CFDs and the gold crosses (de40 11.6x, jp225 7.6x, ustec 6.6x) and about
#   1.0x on FX. A rule that only trades where its own recent spread is cheap
#   keeps more of whatever gross edge it has, and `max_rank` carries a value
#   near 1.0 so the gate is measured against its own absence.
#
#   INFORMATION. A spread is what the market makers charge to be on the other
#   side, so a spread SPIKE is a statement about who is willing to trade -- a
#   move made while the book is three times its usual width was made without
#   them. `spread_shock` and `liquidity_router` are the two shapes of that
#   claim, fade and follow, which cannot both be right.
#
# AND ONE STRUCTURAL CLAIM ABOUT THE EXIT, which is where the live model
# actually bites. A stop or a target is booked by this backtest at the level
# and filled live one WHOLE BAR later, because the account holds no
# broker-side stop and the runtime can only act when its candle rolls -- 3.73
# bp median and 12.49 bp at p90 on usdjpy. A CLOCK exit does not have that
# error: the backtest already prices it at a bar's open and live it is the
# same open plus a lag that lands in the same minute. `clock_momentum` is the
# family built entirely out of that asymmetry, and its `stop_day` is a
# disaster brake rather than the exit.
# --------------------------------------------------------------------------- #


class Family:
    """One entry thesis, plus where it is allowed to run.

    `scope` is the honest part. A family that reads a session -- an opening
    range, a VWAP, a clock time -- has nothing to read on a daily bar, and a
    family that reads a calendar needs more than one day of history. Rather than
    let either degenerate quietly, each declares where it means something and is
    skipped everywhere else.

    `needs` extends the same principle to data rather than to timeframe. A
    relative-strength family is meaningless without a benchmark series, and a
    volume family is meaningless on a table whose volume column is a tick count
    of zero. Declaring the requirement means the family disappears from the grid
    for a symbol that cannot support it, instead of producing a run of `None`
    signals that `select` would then report as "no cell passed" -- which reads
    as a finding and is not one.

    `group` is the thesis group, and it exists because the budget does. Sixty-two
    families across seven timeframes is a search a person cannot hold in their
    head, so `--groups` runs one line of enquiry at a time and `budget` prices it
    before it starts.

    `reads` names the OPTIONAL context blocks this family needs, and it exists
    because building all of them cost a crashed machine. `extra_context` used to
    build every block unconditionally: 116 full-length arrays on top of the
    original 56, which on ES is 201 MB per worker against the original 60. Under
    Windows `multiprocessing` there is no fork and no copy-on-write, so fifteen
    workers each built their own complete copy -- 3.6 GB at peak against 1.4 GB
    for the original study. Declaring the requirement means a run only pays for
    the blocks its families actually read, so `--groups original` is back to
    60 MB and `--groups xma` builds the average zoo and nothing else.
    """

    __slots__ = ("signal", "build", "scope", "hold", "symbols", "group", "needs",
                 "reads", "creator", "compute", "exit_signal", "fires")

    def __init__(self, signal, build, scope="any", hold="session", symbols=None,
                 group="core", needs=None, reads=(), creator=False, compute=None,
                 exit_signal=None, fires=None):
        #: Creator strategies only: `compute` makes the event table, `fires`
        #: is a vectorised firing table, `exit_signal` their own exit rule.
        self.creator = creator
        self.compute = compute
        self.exit_signal = exit_signal
        self.fires = fires
        self.signal = signal
        self.build = build
        self.scope = scope
        self.hold = hold
        self.symbols = symbols
        self.group = group
        self.needs = needs
        self.reads = reads


# --------------------------------------------------------------------------- #
# creator strategies (from `sandbox/research/cfd_tt_families`)
#
# A creator strategy's `compute(bars, ctx, params)` returns `{bar: (side, stop,
# target)}` for one setting of its signal axes, cached per worker; the
# engine's signal is a lookup. They run on their own exits and with the
# engine's trend/vol filters off. Everything here applies to them only.
# --------------------------------------------------------------------------- #

SOCIAL_EXIT_MODES = ("rr_1", "rr_2", "rr_3", "trail_0.25")
_ENGINE = {"trend": ("none",), "vol_mode": ("none",), "stop_day": (0.2,)}
#: `EXNESS_SOCIAL_STOP_WIDEN=1,2,4` adds a `stop_widen` axis: the stop distance a
#: signal returns is multiplied by it (lots shrink, risk stays the same).
STOP_WIDEN = tuple(float(v) for v in os.environ.get(
    "EXNESS_SOCIAL_STOP_WIDEN", "").replace(" ", "").split(",") if v) or None
if STOP_WIDEN:
    _ENGINE["stop_widen"] = STOP_WIDEN
#: Their label axes (the neighbour test does not step along these).
SOCIAL_CATEGORICAL = frozenset(('engulf', 'stop', 'window', 'confirm', 'entry', 'mode', 'regime', 'variant', 'close_above', 'level', 'src', 'killzone', 'direction', 'bias', 'side', 'signal', 'trend_f', 'keys', 'ma', 'ob', 'poc', 'liq', 'vol', 'div', 'sweep', 'pattern', 'skip_big', 'macd', 'filter', 'session', 'osc', 'channel', 'zone', 'after', 'days', 'system', 'pda', 'win'))
#: Axes that change the exit or the filters, never which bars fire.
EVENT_EXIT_KEYS = frozenset(("exit_mode", "stop_day", "trend", "vol_mode",
                             "last_entry_minute", "stop_widen"))
EVENT_CACHE_SIZE = 64
#: Markets on New York wall clock: everything but the shifted Asian indices.
NY_CLOCK_SYMBOLS = tuple(s for s in CLASS if s not in SHIFT_HOURS)


def _widen(side, params):
    """Apply `stop_widen` to a signal's `(side, distance, target)`."""
    k = params.get("stop_widen", 1.0)
    if k == 1.0 or not isinstance(side, tuple) or side[1] is None:
        return side
    return (side[0], side[1] * k) + tuple(side[2:])


def _events(family, compute, bars, ctx, params):
    key = (family, tuple(sorted((k, repr(v)) for k, v in params.items()
                                if k not in EVENT_EXIT_KEYS)))
    if getattr(compute, "exit_keyed", False):
        # The exit decides which sessions the family trades (`home_hours`).
        key = key + (repr(params.get("exit_mode")),)
    cache = ctx.setdefault("social_events", {})
    hit = cache.get(key)
    if hit is None:
        if len(cache) >= EVENT_CACHE_SIZE:
            cache.pop(next(iter(cache)))
        core = {k: v for k, v in params.items() if k != "last_entry_minute"}
        try:
            hit = compute(bars, ctx, core)
        except (ValueError, IndexError, KeyError, ZeroDivisionError):
            # Outside RTH a rule written around the cash session can find an
            # empty slice; it never fires there. In RTH the error surfaces.
            if window_of(ctx["cfg"]) == "rth":
                raise
            hit = {}
        cache[key] = hit
    return hit


def _event_signal(family, compute):
    def signal(index, bars, ctx, params, _state):
        if ctx["minute"][index] > params.get("last_entry_minute", 10 ** 6):
            return None
        return _widen(_events(family, compute, bars, ctx, params).get(index), params)
    signal.__name__ = f"{family}_signal"
    return signal


def creator_family(name, compute, axes, ny_clock=False, exit_signal=None,
                   hold="session"):
    """One creator strategy's `Family` (no registration: the package does it).
    `hold="multiday"` (the tradebydata clock/always-in rules) holds through
    closes; every older creator keeps the session hold."""
    return Family(_event_signal(name, compute),
                  (lambda p, g, _a=axes: {**_a(g), **_ENGINE}),
                  scope="intraday", hold=hold,
                  symbols=NY_CLOCK_SYMBOLS if ny_clock else None,
                  creator=True, compute=compute, exit_signal=exit_signal)


# --------------------------------------------------------------------------- #
# indicator math
# --------------------------------------------------------------------------- #

def rolling_extreme_inclusive(values, period, maximum):
    """Extreme of the `period` values ENDING AT each index, the bar included.

    The counterpart to `ind.rolling_extreme`, which excludes the current bar
    because it exists for breakout tests. Anything that asks "where does this
    close sit inside its own recent range" -- a stochastic, an Aroon, a channel
    position -- has to include the bar, or the answer can exceed 100%.
    """
    out = [None] * len(values)
    queue = deque()
    for index, value in enumerate(values):
        while queue and queue[0] <= index - period:
            queue.popleft()
        while queue and ((values[queue[-1]] <= value) if maximum
                         else (values[queue[-1]] >= value)):
            queue.pop()
        queue.append(index)
        if index >= period - 1:
            out[index] = values[queue[0]]
    return out


def rolling_argextreme(values, period, maximum):
    """How many bars back the `period`-window extreme sits; 0 is this bar.

    Aroon is the only thing that reads this, and it is why Aroon is worth
    carrying: it measures the AGE of an extreme rather than its level, and
    nothing else in the study reads recency at all.
    """
    out = [None] * len(values)
    queue = deque()
    for index, value in enumerate(values):
        while queue and queue[0] <= index - period:
            queue.popleft()
        while queue and ((values[queue[-1]] <= value) if maximum
                         else (values[queue[-1]] >= value)):
            queue.pop()
        queue.append(index)
        if index >= period - 1:
            out[index] = index - queue[0]
    return out


def sma(values, period):
    out = [None] * len(values)
    running = 0.0
    for index, value in enumerate(values):
        running += value
        if index >= period:
            running -= values[index - period]
        if index >= period - 1:
            out[index] = running / period
    return out


def wma(values, period):
    """Linear-weighted mean in O(n).

    `weight` holds `p*v[t] + (p-1)*v[t-1] + ... + 1*v[t-p+1]`, maintained by
    `W[t] = W[t-1] + p*v[t] - S[t-1]` where `S` is the plain trailing sum. The
    naive form rescans the window every bar, which at a 280-bar slow period and
    40k bars is 11M multiplications per call and was measurable at start-up.
    """
    out = [None] * len(values)
    denominator = period * (period + 1) / 2.0
    running = weight = 0.0
    for index, value in enumerate(values):
        weight += period * value - running
        running += value
        if index >= period:
            running -= values[index - period]
        if index >= period - 1:
            out[index] = weight / denominator
    return out


def hma(values, period):
    """Hull: `wma(2*wma(p/2) - wma(p), sqrt(p))`.

    The inner difference cancels most of the lag and leaves an average that
    turns almost with price -- and rings afterwards, which is the trade. Both
    halves must be defined before the outer average means anything, so the
    warm-up is `period + sqrt(period)` rather than `period`.
    """
    half = max(1, period // 2)
    root = max(1, int(round(math.sqrt(period))))
    fast, slow = wma(values, half), wma(values, period)
    blend = [None if a is None or b is None else 2.0 * a - b
             for a, b in zip(fast, slow)]
    first = next((i for i, v in enumerate(blend) if v is not None), len(blend))
    inner = wma(blend[first:], root) if first < len(blend) else []
    return ([None] * first + list(inner))[:len(values)]


def _ema_raw(values, period):
    alpha = 2.0 / (period + 1.0)
    out = []
    level = None
    for value in values:
        level = value if level is None else level + alpha * (value - level)
        out.append(level)
    return out


def tema(values, period):
    """`3*e1 - 3*e2 + e3`: an EMA with two rounds of its own error added back.

    Low lag bought with overshoot, and the overshoot is the point -- it is the
    member of the zoo that reliably crosses BEFORE `sma` does, so a cross that
    fires on `tema` and not on `sma` is early rather than different.
    """
    e1 = _ema_raw(values, period)
    e2 = _ema_raw(e1, period)
    e3 = _ema_raw(e2, period)
    out = [3.0 * a - 3.0 * b + c for a, b, c in zip(e1, e2, e3)]
    for index in range(min(len(values), 3 * period)):
        out[index] = None
    return out


def lsma(values, period):
    """Endpoint of the least-squares line through the last `period` values.

    The only average here that EXTRAPOLATES: it reports where the fitted line
    is now, not where the data was on average, so in a steady trend it sits
    ahead of price instead of behind it. Recovered from the same two running
    sums `wma` keeps, because `sum(i * v_i)` over the window is exactly
    `weight - running`.
    """
    out = [None] * len(values)
    x_sum = period * (period - 1) / 2.0
    xx_sum = (period - 1) * period * (2 * period - 1) / 6.0
    denominator = period * xx_sum - x_sum * x_sum
    if denominator == 0:
        return out
    running = weight = 0.0
    for index, value in enumerate(values):
        weight += period * value - running
        running += value
        if index >= period:
            running -= values[index - period]
        if index >= period - 1:
            slope = (period * (weight - running) - x_sum * running) / denominator
            out[index] = running / period + slope * (period - 1) / 2.0
    return out


def efficiency_ratio(values, period):
    """Kaufman's ER: net travel over gross travel, in [0, 1].

    A pure PATH-SHAPE statistic -- it says nothing about direction and nothing
    about size. 1.0 is a straight line; 0.0 is a walk that ends where it began.
    Everything else in the study reads a level or a displacement; this reads how
    the displacement was achieved.
    """
    out = [None] * len(values)
    steps = [0.0] + [abs(b - a) for a, b in zip(values, values[1:])]
    running = 0.0
    for index in range(len(values)):
        running += steps[index]
        if index > period:
            running -= steps[index - period]
        if index >= period:
            net = abs(values[index] - values[index - period])
            out[index] = net / running if running > 0 else 0.0
    return out


def kama(values, period, fast=2, slow=30):
    """Kaufman adaptive: the smoothing constant is driven by `efficiency_ratio`.

    The only average whose effective period changes bar to bar. In chop the ER
    collapses and it goes nearly flat -- so a cross against it needs a real move
    rather than a wide one -- and in a clean trend it converges on a `fast`-bar
    EMA. That makes it the natural partner for `sma` in a cross: the two
    disagree exactly when the market is noisy, which is the case worth
    separating.
    """
    ratio = efficiency_ratio(values, period)
    quick, slack = 2.0 / (fast + 1.0), 2.0 / (slow + 1.0)
    out = [None] * len(values)
    level = None
    for index, value in enumerate(values):
        er = ratio[index]
        if er is None:
            continue
        if level is None:
            level = values[index - 1] if index else value
        level += (er * (quick - slack) + slack) ** 2 * (value - level)
        out[index] = level
    return out


#: Name to builder. `xma_cross`, `xma_slope` and `xma_ribbon` take their `kind`
#: axis straight from here, so adding an average is the whole change.
MA_KINDS = {"sma": sma, "wma": wma, "hma": hma, "tema": tema, "lsma": lsma,
            "kama": kama}


def moving_average(kind, values, period):
    return MA_KINDS[kind](values, period)


def linreg(values, period):
    """`(slope_per_bar, r_squared)` of the least-squares line, both causal.

    Slope and fit are a PAIR, and that is the whole idea. A slope alone cannot
    separate a clean drift from a violent chop that happens to end higher, and
    R^2 alone has no direction. Nothing else here splits "which way" from "how
    convincingly", so this is the only family that can demand both at once.
    """
    n = len(values)
    slopes, fits = [None] * n, [None] * n
    x_sum = period * (period - 1) / 2.0
    xx_sum = (period - 1) * period * (2 * period - 1) / 6.0
    denominator = period * xx_sum - x_sum * x_sum
    if denominator == 0:
        return slopes, fits
    running = weight = squares = 0.0
    for index, value in enumerate(values):
        weight += period * value - running
        running += value
        squares += value * value
        if index >= period:
            old = values[index - period]
            running -= old
            squares -= old * old
        if index >= period - 1:
            slope = (period * (weight - running) - x_sum * running) / denominator
            variance = squares - running * running / period
            explained = slope * slope * (xx_sum - x_sum * x_sum / period)
            slopes[index] = slope
            fits[index] = (max(0.0, min(1.0, explained / variance))
                           if variance > 1e-15 else None)
    return slopes, fits


def rolling_skew(values, period):
    """Skewness of the last `period` one-bar log returns.

    A distribution SHAPE, and the third of those in the study after volatility
    and the variance ratio. Persistent negative skew is the signature of a
    market that grinds up and breaks down; it is not a directional forecast by
    itself, which is why the family reading it has to pick a side explicitly and
    be judged on that.
    """
    n = len(values)
    out = [None] * n
    returns = [0.0] * n
    for index in range(1, n):
        a, b = values[index - 1], values[index]
        returns[index] = math.log(b / a) if a > 0 and b > 0 else 0.0
    s1 = s2 = s3 = 0.0
    for index in range(n):
        r = returns[index]
        s1 += r
        s2 += r * r
        s3 += r * r * r
        if index >= period:
            old = returns[index - period]
            s1 -= old
            s2 -= old * old
            s3 -= old * old * old
        if index >= period:
            mean = s1 / period
            variance = s2 / period - mean * mean
            if variance <= 1e-18:
                continue
            third = s3 / period - 3 * mean * (s2 / period) + 2 * mean ** 3
            out[index] = third / variance ** 1.5
    return out


def stochastic(bars, period, smooth):
    """`(%K, %D)` -- where the close sits inside the `period`-bar RANGE.

    Not a slower RSI and not a rescaled z-score. A z-score divides by
    dispersion, so one violent bar widens the denominator and every later
    reading shrinks; %K divides by the range, so the same bar MOVES THE
    BOUNDARY and every later close is measured against the new extreme. They
    disagree hardest on exactly the days that matter.
    """
    highs = rolling_extreme_inclusive([b[H] for b in bars], period, True)
    lows = rolling_extreme_inclusive([b[L] for b in bars], period, False)
    fast = []
    for bar, top, bottom in zip(bars, highs, lows):
        fast.append(None if top is None or bottom is None or top - bottom <= 0
                    else 100.0 * (bar[C] - bottom) / (top - bottom))
    # A window whose whole range is one price leaves a hole in the middle of an
    # otherwise defined series -- rare, but it happens on a halted or pegged
    # bar, and `sma` would raise on it. The smoothing input carries the last
    # reading across the hole; the raw %K keeps its `None`, so the signal still
    # refuses to trade a bar it could not measure.
    first = next((i for i, v in enumerate(fast) if v is not None), len(fast))
    filled, carried = [], 50.0
    for value in fast[first:]:
        carried = value if value is not None else carried
        filled.append(carried)
    slow = [None] * first + list(sma(filled, smooth))
    return fast, slow[:len(bars)]


def cci(bars, period):
    """Typical-price deviation over MEAN ABSOLUTE deviation, not standard.

    The whole difference from `zscore` is the denominator, and it is not
    cosmetic: a squared denominator is dominated by the largest move in the
    window, so after one shock a z-score reads "nothing is extreme any more"
    for the rest of the window while a CCI keeps its scale. On a series with fat
    tails -- every series here -- that is a different signal, not a rescaling of
    the same one.
    """
    typical = [(b[H] + b[L] + b[C]) / 3.0 for b in bars]
    means = sma(typical, period)
    if _RUST is not None and period >= 1:
        t, mu = _rs_in(typical), _rs_in(means)
        if t is not None and mu is not None:
            res = _rs_out(len(bars))
            _RUST.cci(_rs_p(t), _rs_p(mu), len(bars), period, _rs_p(res))
            return _rs_list(res)
    out = [None] * len(bars)
    for index in range(period - 1, len(bars)):
        mean = means[index]
        deviation = sum(abs(value - mean)
                        for value in typical[index - period + 1:index + 1]) / period
        out[index] = ((typical[index] - mean) / (0.015 * deviation)
                      if deviation > 1e-15 else None)
    return out


def macd(closes, fast, slow, signal):
    """`(line, trigger, histogram)`.

    The histogram is the part worth having. A cross of two averages says the
    faster one has overtaken the slower; the histogram's own turn says the GAP
    between them has stopped widening, which happens first and is a claim about
    acceleration rather than position. `ma_cross` cannot express it.
    """
    quick, slack = _ema_raw(closes, fast), _ema_raw(closes, slow)
    line = [a - b for a, b in zip(quick, slack)]
    trigger = _ema_raw(line, signal)
    histogram = [a - b for a, b in zip(line, trigger)]
    for index in range(min(len(closes), slow + signal)):
        line[index] = trigger[index] = histogram[index] = None
    return line, trigger, histogram


def adx_dmi(bars, period):
    """Wilder's `(+DI, -DI, ADX)`.

    Built from DIRECTIONAL MOVEMENT -- how far each bar extended past the
    previous bar's high or low -- and so from the one part of a bar nothing else
    here reads. A close-based momentum measure cannot separate a bar that ran up
    and closed flat from a bar that never moved; +DM can. ADX is strength with
    no sign, which makes it a gate rather than a signal, and the DI cross is the
    signal it gates.
    """
    n = len(bars)
    plus, minus, adx = [None] * n, [None] * n, [None] * n
    if n < 2 * period + 1:
        return plus, minus, adx
    tr_sum = up_sum = down_sum = 0.0
    dx = []
    smoothed = None
    for index in range(1, n):
        bar, previous = bars[index], bars[index - 1]
        up, down = bar[H] - previous[H], previous[L] - bar[L]
        up_move = up if up > down and up > 0 else 0.0
        down_move = down if down > up and down > 0 else 0.0
        true = max(bar[H] - bar[L], abs(bar[H] - previous[C]),
                   abs(bar[L] - previous[C]))
        if index <= period:
            tr_sum += true
            up_sum += up_move
            down_sum += down_move
            if index < period:
                continue
        else:
            tr_sum += true - tr_sum / period
            up_sum += up_move - up_sum / period
            down_sum += down_move - down_sum / period
        if tr_sum <= 0:
            continue
        pdi, mdi = 100.0 * up_sum / tr_sum, 100.0 * down_sum / tr_sum
        plus[index], minus[index] = pdi, mdi
        total = pdi + mdi
        dx.append(100.0 * abs(pdi - mdi) / total if total > 0 else 0.0)
        if len(dx) == period:
            smoothed = sum(dx) / period
            adx[index] = smoothed
        elif len(dx) > period:
            smoothed = (smoothed * (period - 1) + dx[-1]) / period
            adx[index] = smoothed
    return plus, minus, adx


def aroon(bars, period):
    """`(up, down)` in [0, 100]: how RECENTLY the window's extreme was set.

    100 means the high is this bar; 0 means it is `period` bars old. It is the
    only reading in the study denominated in TIME rather than price -- a market
    that keeps making new highs scores 100 whether it has doubled or crept, and
    one that has stalled decays towards 0 without falling at all. Nothing built
    from levels can say that.
    """
    ups = rolling_argextreme([b[H] for b in bars], period, True)
    downs = rolling_argextreme([b[L] for b in bars], period, False)
    return ([None if a is None else 100.0 * (period - a) / period for a in ups],
            [None if a is None else 100.0 * (period - a) / period for a in downs])


def on_balance_volume(bars):
    """Cumulative signed volume. The level is meaningless; the SHAPE is the point.

    `climax` and `volume_thrust` read one bar's volume, so they see events. This
    accumulates, so it sees whether the events have been one-sided over a
    stretch -- and, crucially, it can make a lower high while price makes a
    higher one, which is the only way an OHLCV series can say "this move is not
    being paid for".
    """
    out, total = [], 0.0
    for index, bar in enumerate(bars):
        if index:
            previous = bars[index - 1][C]
            total += (bar[V] if bar[C] > previous
                      else -bar[V] if bar[C] < previous else 0.0)
        out.append(total)
    return out


def relative_volume(bars, days=20):
    """This bar's volume against the average for its OWN clock minute.

    Intraday volume is U-shaped: the first and last bars of a session carry
    several times the middle of the day. A rolling 20-bar mean therefore calls
    every open and every close unusual, which is why `volume_thrust` and
    `climax` cluster their entries at the session edges. Comparing a bar only
    with the same minute on earlier days removes the shape and leaves the
    surprise.

    Causal by construction -- a minute's average is built from strictly earlier
    days, and the current bar is appended only after it has been scored.
    """
    out = [None] * len(bars)
    history = {}
    for index, bar in enumerate(bars):
        window = history.setdefault(bar[TS] % 86_400 // 60, deque(maxlen=days))
        if len(window) >= max(5, days // 4):
            average = sum(window) / len(window)
            out[index] = bar[V] / average if average > 0 else None
        window.append(bar[V])
    return out


def supertrend(bars, atr, multiple):
    """`(direction, band)`: an ATR envelope that RATCHETS and then flips.

    `keltner` re-reads its band every bar, so the same price can be inside it
    and outside it on consecutive bars as the ATR breathes. This one only ever
    moves its band towards price while the trend is intact, so the level that
    finally breaks is the tightest one the move ever produced. That memory is
    the difference, and it is why the two disagree in a widening range.
    """
    n = len(bars)
    direction, band = [None] * n, [None] * n
    state, upper, lower = 1, None, None
    for index, bar in enumerate(bars):
        width = atr[index]
        if not width:
            continue
        middle = (bar[H] + bar[L]) / 2.0
        top, bottom = middle + multiple * width, middle - multiple * width
        if upper is None:
            upper, lower = top, bottom
            direction[index], band[index] = state, lower
            continue
        previous = bars[index - 1][C]
        upper = top if top < upper or previous > upper else upper
        lower = bottom if bottom > lower or previous < lower else lower
        if state == 1 and bar[C] < lower:
            state = -1
        elif state == -1 and bar[C] > upper:
            state = 1
        direction[index] = state
        band[index] = lower if state == 1 else upper
    return direction, band


def parabolic_sar(bars, step, cap):
    """Wilder's SAR: a stop that accelerates towards price and flips on touch.

    The only trailing construct here whose speed depends on how many NEW
    EXTREMES the move has made rather than on elapsed time or on volatility. A
    move that keeps extending gets chased hard; one that stalls at the same high
    is given room. Neither `supertrend` nor a bar-count exit can express that.

    `flip[i]` is the side the trend turned to on bar `i`, and 0 otherwise.
    """
    n = len(bars)
    out, flip = [None] * n, [0] * n
    if n < 2:
        return out, flip
    state = 1 if bars[1][C] >= bars[0][C] else -1
    sar = bars[0][L] if state == 1 else bars[0][H]
    extreme = bars[0][H] if state == 1 else bars[0][L]
    speed = step
    for index in range(1, n):
        bar = bars[index]
        sar += speed * (extreme - sar)
        # Wilder clamps the SAR to the PREVIOUS TWO bars' extremes. Including
        # the current bar's low here instead makes `sar <= bar[L]` true by
        # construction, so the flip test can never fire and the whole family
        # emits zero signals -- which is what it did, and which reads as "no
        # edge" rather than as the arithmetic error it is.
        floor_low = min(bars[index - 1][L], bars[index - 2][L]) if index > 1 \
            else bars[index - 1][L]
        ceiling_high = max(bars[index - 1][H], bars[index - 2][H]) if index > 1 \
            else bars[index - 1][H]
        if state == 1:
            sar = min(sar, floor_low)
            if bar[L] < sar:
                state, sar, extreme, speed = -1, extreme, bar[L], step
                flip[index] = -1
            elif bar[H] > extreme:
                extreme, speed = bar[H], min(cap, speed + step)
        else:
            sar = max(sar, ceiling_high)
            if bar[H] > sar:
                state, sar, extreme, speed = 1, extreme, bar[H], step
                flip[index] = 1
            elif bar[L] < extreme:
                extreme, speed = bar[L], min(cap, speed + step)
        out[index] = sar
    return out, flip


def swing_pivots(bars, wing):
    """`(high, previous_high, low, previous_low)` -- the last two CONFIRMED
    fractal pivots of each kind available at every bar.

    A fractal pivot needs `wing` bars on both sides, so a pivot at bar `i` is
    not knowable until bar `i + wing`. That lag is the entire reason this is not
    a `donchian` channel: a rolling extreme updates the moment a new high
    prints, while a swing high is a level the market has already turned away
    from and then failed to reclaim for `wing` bars.

    Recording a pivot against bar `i` instead of `i + wing` would be lookahead,
    and a cheap one -- it would put the level in place exactly in time to trade
    the break of it.

    TWO of each are returned because one pivot is a level and two are a
    STRUCTURE. Whether the last swing high is above the one before it is the
    only way this series can state "higher high", and that is a claim no single
    extreme, channel or average can make.
    """
    n = len(bars)
    highs, previous_highs = [None] * n, [None] * n
    lows, previous_lows = [None] * n, [None] * n
    last_high = prior_high = last_low = prior_low = None
    for index in range(n):
        centre = index - wing
        if centre - wing >= 0:
            window = range(centre - wing, centre + wing + 1)
            top, bottom = bars[centre][H], bars[centre][L]
            if all(bars[j][H] <= top for j in window):
                prior_high, last_high = last_high, top
            if all(bars[j][L] >= bottom for j in window):
                prior_low, last_low = last_low, bottom
        highs[index], previous_highs[index] = last_high, prior_high
        lows[index], previous_lows[index] = last_low, prior_low
    return highs, previous_highs, lows, previous_lows


def floor_pivots(bars):
    """Prior-day `(pivot, r1, s1, r2, s2)` from the classic floor formula.

    A different ANCHOR from `pdr`, not a different rule on the same one. `pdr`
    reads yesterday's high and low, two prices that actually traded; the pivot
    is `(H+L+C)/3` and the R/S levels are reflections of the range around it --
    prices that mostly did NOT trade yesterday. Whether such a level works is a
    question about self-fulfilment, and it can only be asked with a level nobody
    transacted at.
    """
    got, order = {}, []
    for bar in bars:
        day = bar[TS] // 86_400
        if day not in got:
            order.append(day)
            got[day] = [bar[H], bar[L], bar[C]]
        else:
            got[day][0] = max(got[day][0], bar[H])
            got[day][1] = min(got[day][1], bar[L])
            got[day][2] = bar[C]
    out = {}
    for index, day in enumerate(order):
        if not index:
            continue
        high, low, close = got[order[index - 1]]
        pivot, span = (high + low + close) / 3.0, high - low
        out[day] = (pivot, 2 * pivot - low, 2 * pivot - high,
                    pivot + span, pivot - span)
    return out


def wick_ratios(bars):
    """`(upper, lower, body)` as fractions of each bar's own range.

    Bar ANATOMY, which nothing else reads: `climax` will only look at the
    close's location once volume and range have already agreed, and every other
    family throws the wicks away entirely. A long lower wick on an otherwise
    ordinary bar is a price the market visited and rejected inside one bar, and
    whether that rejection means anything is a question in its own right.
    """
    uppers, lowers, bodies = [], [], []
    for bar in bars:
        span = bar[H] - bar[L]
        if span <= 0:
            uppers.append(None)
            lowers.append(None)
            bodies.append(None)
            continue
        top, bottom = max(bar[O], bar[C]), min(bar[O], bar[C])
        uppers.append((bar[H] - top) / span)
        lowers.append((bottom - bar[L]) / span)
        bodies.append(abs(bar[C] - bar[O]) / span)
    return uppers, lowers, bodies




def relative_line(values, reference):
    """`values / reference`, the ratio series, `None` wherever either is missing.

    Every relative family reads this one line, and reading it rather than a
    difference of returns is deliberate: a ratio is itself a price series, so a
    channel, a z-score or a moving average computed on it means exactly what it
    means on a price, and the same well-understood machinery applies with no new
    statistics to justify.
    """
    return [None if v is None or r is None or r <= 0 else v / r
            for v, r in zip(values, reference)]


def _log_returns(values):
    """One-bar log returns, `0.0` where the ratio is not defined.

    ZERO RATHER THAN `None`, and only here. Every statistic below consumes the
    whole return window as a block, so a `None` in the middle would have to be
    handled identically by nine functions or produce nine different answers to
    the same missing bar. A zero return is the honest reading for a bar the
    series did not move through, and the warm-up `None`s that matter -- the ones
    before a window is full -- are emitted by the callers, not by this.
    """
    out = [0.0] * len(values)
    for index in range(1, len(values)):
        a, b = values[index - 1], values[index]
        if a is not None and b is not None and a > 0 and b > 0:
            out[index] = math.log(b / a)
    return out


def hurst_exponent(values, period, lags=(1, 2, 4, 8, 16)):
    """The scaling exponent of dispersion against horizon, over a trailing window.

    NOT A LONGER VARIANCE RATIO, and the distinction is the reason this exists
    next to one. `variance_ratio` compares dispersion at exactly two horizons --
    one bar and `step` bars -- so it is a single point on a curve. This fits the
    line log(sd of k-bar moves) = H*log(k) + c across five horizons and returns
    its SLOPE, which is a statement about the whole curve. A series that trends
    at 16 bars and reverts at 2 has a variance ratio above one at whichever step
    it is asked about and an H near 0.5; the two readings disagree by
    construction rather than by noise.

    H > 0.5 is persistent, H < 0.5 antipersistent, H = 0.5 a random walk. The
    aggregated-dispersion estimator rather than R/S: R/S is badly biased at the
    window lengths a trading rule can afford, and its bias is a function of the
    window, which would make the reading incomparable across timeframes.

    `lags` are BAR counts and are fixed, not swept. The construct is the slope
    across a fixed ladder of horizons; sweeping which horizons would turn one
    hypothesis into a search over which scaling to believe.
    """
    n = len(values)
    out = [None] * n
    if period < 4 * max(lags):
        return out
    returns = _log_returns(values)
    # Prefix sums of one-bar returns let a k-bar move be read in O(1), so the
    # whole thing is O(n * len(lags)) rather than O(n * period).
    prefix = [0.0] * (n + 1)
    for index, value in enumerate(returns):
        prefix[index + 1] = prefix[index] + value
    sums = {k: [0.0, 0.0] for k in lags}
    xs = [math.log(k) for k in lags]
    mean_x = sum(xs) / len(xs)
    denominator = sum((x - mean_x) ** 2 for x in xs)
    if denominator <= 0:
        return out

    def move(k, index):
        """The k-bar log move ENDING at `index`."""
        return prefix[index + 1] - prefix[index + 1 - k]

    for index in range(n):
        for k in lags:
            if index + 1 - k < 0:
                continue
            value = move(k, index)
            state = sums[k]
            state[0] += value
            state[1] += value * value
            gone = index - period
            if gone >= 0 and gone + 1 - k >= 0:
                old = move(k, gone)
                state[0] -= old
                state[1] -= old * old
        if index < period + max(lags):
            continue
        ys, ok = [], True
        for k in lags:
            total, square = sums[k]
            variance = square / period - (total / period) ** 2
            if variance <= 1e-24:
                ok = False
                break
            ys.append(0.5 * math.log(variance))
        if not ok:
            continue
        mean_y = sum(ys) / len(ys)
        covariance = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
        out[index] = covariance / denominator
    return out


def permutation_entropy(values, period, order=3):
    """Bandt-Pompe entropy of the ORDINAL patterns in the return sequence.

    THE ONLY READING IN THE STUDY THAT IS BLIND TO MAGNITUDE. Every other
    statistic here changes if you double one return; this one does not, because
    it reads only which of three consecutive returns was largest. That makes it
    the complement of `efficiency_ratio`, which is pure magnitude and blind to
    order: a clean straight-line move and a sawtooth of identical net
    displacement have very different efficiency ratios, and a stretch of tiny
    alternating moves has a LOW entropy -- up-down-up-down is one pattern
    repeating -- while its efficiency ratio says only that it went nowhere.

    Normalised by log(order!) so the reading is in [0, 1] whatever the
    embedding: 1 is "every ordering equally likely", which is what a random walk
    produces, and low is a repeating structure.

    `order=3` fixes six patterns, and it is fixed rather than swept for a
    concrete reason: at order 4 there are 24 patterns and a usable histogram
    needs several hundred bars, which at 30m is a fortnight -- the reading would
    then be about a fortnight ago and not about now. Six patterns are estimable
    from one session's worth of bars.
    """
    n = len(values)
    out = [None] * n
    if period < 20 or order < 2:
        return out
    returns = _log_returns(values)
    # The ordinal pattern of the `order` returns ENDING at each index, encoded
    # as a rank permutation. Ties break by index, the standard convention, which
    # matters only on a flat series.
    patterns = [None] * n
    for index in range(order - 1, n):
        window = returns[index - order + 1:index + 1]
        ranking = sorted(range(order), key=lambda i: (window[i], i))
        code = 0
        for item in ranking:
            code = code * order + item
        patterns[index] = code
    counts = {}
    live = 0
    scale = math.log(math.factorial(order))
    for index in range(n):
        code = patterns[index]
        if code is not None:
            counts[code] = counts.get(code, 0) + 1
            live += 1
        gone = index - period
        if gone >= 0 and patterns[gone] is not None:
            counts[patterns[gone]] -= 1
            live -= 1
        if live < period:
            continue
        total = 0.0
        for count in counts.values():
            if count > 0:
                share = count / live
                total -= share * math.log(share)
        out[index] = total / scale if scale > 0 else None
    return out


def mann_kendall_z(values, period):
    """The nonparametric monotone-trend test, standardised, over `period` closes.

    ROBUST WHERE `linreg` IS NOT, and that is the whole reason to carry both. A
    least-squares slope is a weighted mean and one violent bar moves it; the
    Mann-Kendall statistic counts only the SIGN of every pairwise comparison, so
    that bar contributes at most its share of the count. On a series that ground
    steadily upward and then gapped down once, the regression says "flat" and
    this still says "up" -- and which of the two a trader should believe is a
    question the study could not previously ask.

    COMPUTED BY SLIDING, NOT BY RECOMPUTING. The naive form is O(period^2) per
    bar, which at 30m is a minute of worker start-up for one lookback. S is a
    sum over pairs, so when the window advances by one bar the only pairs that
    change are those involving the departing and the arriving element: subtract
    the departing bar's comparisons against the window, add the arriving bar's.
    That is O(period) a bar and gives the EXACT statistic -- no subsampling, and
    no reading that jitters because the thinning grid moved under it.
    """
    n = len(values)
    out = [None] * n
    if period < 10:
        return out
    # A window of values with no gaps in it. A `None` resets the accumulator
    # rather than being skipped: S is defined over a contiguous ordering, and
    # bridging a hole would compare across it as though nothing were missing.
    window = []
    score = 0
    variance = period * (period - 1) * (2 * period + 5) / 18.0
    if variance <= 0:
        return out
    root = math.sqrt(variance)
    if _RUST is not None:
        v = _rs_in(values)
        if v is not None:
            res = _rs_out(n)
            _RUST.mann_kendall_z(_rs_p(v), n, period, root, _rs_p(res))
            return _rs_list(res)
    for index in range(n):
        value = values[index]
        if value is None:
            window = []
            score = 0
            continue
        for other in window:
            score += 1 if value > other else -1 if value < other else 0
        window.append(value)
        if len(window) > period:
            gone = window.pop(0)
            for other in window:
                score -= 1 if other > gone else -1 if other < gone else 0
        if len(window) < period:
            continue
        if score > 0:
            out[index] = (score - 1) / root
        elif score < 0:
            out[index] = (score + 1) / root
        else:
            out[index] = 0.0
    return out


def bipower_jump(values, period):
    """The share of realised variance that was a JUMP, after Barndorff-Nielsen.

    Realised variance sums squared returns and cannot tell a violent diffusion
    from a single gap. Bipower variation sums the product of ADJACENT absolute
    returns, and because a jump lands in only one of the two factors it is
    robust to jumps while realised variance is not. Their difference is
    therefore the jump part, and this returns it as a SHARE of total variance so
    the reading is comparable across symbols and volatility regimes.

    Nothing else in the study can separate the two. `trailing_volatility` adds
    them together by construction, ATR adds them together, and `climax` looks
    for one big bar -- which is a jump detector at bar resolution and says
    nothing about whether the REGIME is jumpy. A window of eight ordinary bars
    and one gap has the same volatility as nine energetic bars and a completely
    different jump share.

    The scaling constant is pi/2, which is 1/E|Z|^2 for a standard normal; it
    makes bipower variation an unbiased estimator of integrated variance in the
    absence of jumps, so a jumpless window reads near zero rather than near some
    symbol-specific offset.
    """
    n = len(values)
    out = [None] * n
    if period < 10:
        return out
    returns = _log_returns(values)
    absolute = [abs(r) for r in returns]
    squares = [r * r for r in returns]
    products = [0.0] * n
    for index in range(1, n):
        products[index] = absolute[index] * absolute[index - 1]
    mu = math.pi / 2.0
    rv = bv = 0.0
    for index in range(n):
        rv += squares[index]
        bv += products[index]
        if index >= period:
            rv -= squares[index - period]
            bv -= products[index - period]
        if index < period or rv <= 1e-24:
            continue
        out[index] = max(0.0, rv - mu * bv) / rv
    return out


def amihud(bars, period):
    """Amihud illiquidity: absolute return per unit of volume, averaged.

    PRICE IMPACT, WHICH IS A RATIO AND NOT EITHER OF ITS PARTS. `rvol` reads
    volume against its own history and is silent about what the volume achieved;
    every return-based reading in the study is silent about what it cost. The
    ratio is the only one of the three that can say "today's move was bought
    cheaply", and that statement is the whole illiquidity-premium literature.

    Scaled by 1e6 so the numbers are readable rather than 1e-9, and meant to be
    read as a RATIO against its own trailing mean rather than as a level -- the
    raw magnitude depends on the volume units the table happens to carry, which
    differ between a tick-count feed and a contract-count one.
    """
    n = len(bars)
    out = [None] * n
    if period < 5:
        return out
    ratios = [None] * n
    for index in range(1, n):
        previous, close = bars[index - 1][C], bars[index][C]
        volume = bars[index][V]
        if previous > 0 and close > 0 and volume > 0:
            ratios[index] = abs(math.log(close / previous)) / volume * 1e6
    total, live = 0.0, 0
    for index in range(n):
        if ratios[index] is not None:
            total += ratios[index]
            live += 1
        gone = index - period
        if gone >= 0 and ratios[gone] is not None:
            total -= ratios[gone]
            live -= 1
        if live >= max(5, period // 2):
            out[index] = total / live
    return out


def variance_estimators(bars, period):
    """`(parkinson, garman_klass, close_to_close)` variances over `period` bars.

    THREE ESTIMATORS OF ONE QUANTITY, AND THEIR DISAGREEMENT IS THE SIGNAL.
    Close-to-close uses only closes and therefore counts a bar that travelled
    two percent and came back as zero. Parkinson uses the high-low range and
    counts it in full. Garman-Klass uses the range AND the open-close body, so
    it separates the two.

    The ratio Parkinson/close-to-close is consequently a measure of how much
    movement was retraced WITHIN bars rather than carried between them: high
    when the market is trading a range violently, low when it is gapping and
    trending. Neither ATR nor `trailing_volatility` can express that, because
    each is only one of the two numbers.

    Returned as variances, not standard deviations, and unannualised: every
    consumer here takes ratios, and a shared scaling factor cancels in a ratio
    while costing a square root per bar.
    """
    n = len(bars)
    park = [None] * n
    gk = [None] * n
    cc = [None] * n
    if period < 5:
        return park, gk, cc
    log4 = 4.0 * math.log(2.0)
    body_scale = 2.0 * math.log(2.0) - 1.0
    range_terms = [0.0] * n
    body_terms = [0.0] * n
    return_terms = [0.0] * n
    for index, bar in enumerate(bars):
        high, low, open_, close = bar[H], bar[L], bar[O], bar[C]
        if high > 0 and low > 0 and high >= low:
            span = math.log(high / low)
            range_terms[index] = span * span
        if open_ > 0 and close > 0:
            body = math.log(close / open_)
            body_terms[index] = body * body
        if index and bars[index - 1][C] > 0 and close > 0:
            move = math.log(close / bars[index - 1][C])
            return_terms[index] = move * move
    sr = sb = sc = 0.0
    for index in range(n):
        sr += range_terms[index]
        sb += body_terms[index]
        sc += return_terms[index]
        if index >= period:
            sr -= range_terms[index - period]
            sb -= body_terms[index - period]
            sc -= return_terms[index - period]
        if index < period:
            continue
        park[index] = sr / period / log4
        gk[index] = max(0.0, 0.5 * sr / period - body_scale * sb / period)
        cc[index] = sc / period
    return park, gk, cc


def roofing_filter(closes, high_period=48, low_period=10):
    """Ehlers' roofing filter: a two-pole highpass, then the SuperSmoother.

    A BANDPASS, AND EVERY OTHER FILTER IN THIS MODULE IS A LOWPASS. Six moving
    averages span a lag spectrum and all six answer the same question -- what is
    left when the fast wiggles are removed. None can remove the SLOW component,
    so none can say "price is high relative to the last two days, and that has
    nothing to do with the six-month trend". Detrending by subtracting a moving
    average is the naive version and it leaks: an SMA has a ragged frequency
    response with sidelobes, so the difference still carries trend energy at
    some periods.

    The highpass is Ehlers' two-pole Butterworth at `high_period`, which removes
    everything slower than that; the SuperSmoother is his two-pole lowpass at
    `low_period`, which removes everything faster. What is left is genuinely a
    band, its mean is zero by construction, and a zero crossing of it is a
    statement about ONE time scale rather than about the sum of all of them.

    The defaults are Ehlers' own -- 48 bars and 10 bars -- and they are BAR
    counts; the caller converts if it wants them in sessions.
    """
    n = len(closes)
    out = [None] * n
    if n < 8 or high_period < 4 or low_period < 3:
        return out
    radians = 0.707 * 2.0 * math.pi / high_period
    alpha = (math.cos(radians) + math.sin(radians) - 1.0) / math.cos(radians)
    gain = (1.0 - alpha / 2.0) ** 2
    highpass = [0.0] * n
    for index in range(2, n):
        a, b, c = closes[index], closes[index - 1], closes[index - 2]
        if a is None or b is None or c is None:
            continue
        highpass[index] = (gain * (a - 2.0 * b + c)
                           + 2.0 * (1.0 - alpha) * highpass[index - 1]
                           - (1.0 - alpha) ** 2 * highpass[index - 2])
    a1 = math.exp(-1.414 * math.pi / low_period)
    b1 = 2.0 * a1 * math.cos(1.414 * math.pi / low_period)
    c2, c3 = b1, -a1 * a1
    c1 = 1.0 - c2 - c3
    smooth = [0.0] * n
    for index in range(2, n):
        smooth[index] = (c1 * (highpass[index] + highpass[index - 1]) / 2.0
                         + c2 * smooth[index - 1] + c3 * smooth[index - 2])
    # The recursion's transient has to die before the reading means anything;
    # three periods of the slower pole is the usual allowance and is cheap at
    # any window this module uses.
    warm = min(n, 3 * high_period)
    for index in range(warm, n):
        out[index] = smooth[index]
    return out


def kalman_trend(closes, process=1e-4, measurement=1e-2):
    """`(level, slope)` from a local-linear-trend Kalman filter on log price.

    THE ONLY FILTER HERE WHOSE WEIGHTING IS NOT FIXED IN ADVANCE. Every moving
    average applies the same kernel to every bar forever; `kama` adapts its
    period from the efficiency ratio, which is a heuristic bolted onto a fixed
    filter. This solves the estimation problem directly: it carries a covariance,
    and the gain it applies to each new bar is the optimal one GIVEN how noisy
    the series has actually been. In a quiet stretch it trusts its own state and
    barely moves; after a violent bar the covariance opens and it re-anchors
    fast. No fixed kernel does both.

    It also returns a SLOPE as a state rather than as a difference of two
    smoothed points, which is what `linreg` and `xma_slope` both do. A
    differenced slope is the slope of the past window; this is the filter's
    current estimate of the rate, and after a turn the two have opposite signs
    for as long as the window is wide.

    The two variances matter only through their RATIO, and they are fixed rather
    than swept: sweeping them would be sweeping how much to smooth, which the
    `trend` axis and the moving-average zoo already ask, and would turn one
    estimator into a grid.
    """
    n = len(closes)
    level_out = [None] * n
    slope_out = [None] * n
    level = slope = None
    # State covariance, symmetric 2x2 as (p00, p01, p11).
    p00 = p01 = p11 = 1.0
    for index in range(n):
        close = closes[index]
        if close is None or close <= 0:
            continue
        observed = math.log(close)
        if level is None:
            level, slope = observed, 0.0
            continue
        # Predict: level advances by the slope, the slope persists, covariance
        # grows by the process noise.
        level += slope
        p00 = p00 + 2.0 * p01 + p11 + process
        p01 = p01 + p11
        p11 = p11 + process
        innovation = observed - level
        s = p00 + measurement
        k0, k1 = p00 / s, p01 / s
        level += k0 * innovation
        slope += k1 * innovation
        # `p01` is read twice on the right, so the update order matters: p11
        # must consume the PRE-update p01.
        new_p00 = p00 - k0 * p00
        new_p01 = p01 - k0 * p01
        p11 = p11 - k1 * p01
        p00, p01 = new_p00, new_p01
        level_out[index] = math.exp(level)
        slope_out[index] = slope
    return level_out, slope_out


def frac_diff(closes, order, width=64, threshold=1e-4):
    """Fractionally differenced log price -- Lopez de Prado's memory trick.

    THE POINT IS WHAT IT KEEPS. A price is non-stationary and a return is
    stationary but has thrown away every level; a z-score splits the difference
    by subtracting a rolling mean, which is a full difference of a smoothed
    series and destroys memory beyond the window. A fractional difference of
    order d in (0, 1) is the continuum between the two: it is stationary at a
    high enough d while its weights decay as a POWER LAW rather than being
    truncated, so the reading at bar i still carries information from hundreds
    of bars ago in a way `zscore` structurally cannot.

    So this and `zscore` disagree exactly where it matters -- after a long slow
    drift. The z-score's mean has followed the drift and reports no deviation;
    the fractional difference has not forgotten where the series started and
    reports a large one.

    Fixed-width window, weights truncated once one falls below `threshold`,
    which is the standard construction: it keeps the reading's memory the same
    length at every bar rather than growing it, so early and late readings are
    comparable.
    """
    n = len(closes)
    out = [None] * n
    if n < 8 or not 0.0 < order < 1.0:
        return out
    weights = [1.0]
    for k in range(1, width):
        weight = -weights[-1] * (order - k + 1.0) / k
        if abs(weight) < threshold:
            break
        weights.append(weight)
    span = len(weights)
    logs = [None if c is None or c <= 0 else math.log(c) for c in closes]
    if _RUST is not None:
        lg = _rs_in(logs)
        if lg is not None:
            w = numpy.array(weights, dtype=numpy.float64)
            res = _rs_out(n)
            _RUST.frac_diff(_rs_p(lg), n, _rs_p(w), span, _rs_p(res))
            return _rs_list(res)
    for index in range(span - 1, n):
        window = logs[index - span + 1:index + 1]
        if any(v is None for v in window):
            continue
        # `weights[0]` multiplies the MOST RECENT observation, so the window is
        # consumed backwards. Getting this the wrong way round produces a
        # perfectly plausible series that is a smoothing rather than a
        # differencing.
        out[index] = sum(w * window[-1 - k] for k, w in enumerate(weights))
    return out


def ou_half_life(closes, period, floor=2, ceiling=None):
    """The Ornstein-Uhlenbeck half-life of mean reversion, in BARS.

    THE HORIZON, ESTIMATED RATHER THAN CHOSEN. `zscore` takes a period from
    `p["zscore"]` and the search picks whichever of three worked; this regresses
    the one-bar change on the level -- dp = lambda*p + c -- and converts the
    fitted lambda into the time a deviation takes to decay by half. When the
    fitted lambda is not negative the series is not reverting at all and the
    reading is `None`, which is a refusal rather than a large number.

    So the family built on it re-measures its own lookback every bar, and it is
    genuinely a different rule from any fixed-period z-score: on the same series
    it uses a 12-bar window in a fast-reverting stretch and a 200-bar window in
    a slow one, and no cell of `zscore` does both.

    `ceiling` defaults to `period`, because a half-life longer than the sample
    it was estimated from is an extrapolation and not a measurement.
    """
    n = len(closes)
    out = [None] * n
    if period < 20:
        return out
    limit = ceiling or period
    logs = [None if c is None or c <= 0 else math.log(c) for c in closes]
    diffs = [0.0] * n
    for index in range(1, n):
        if logs[index] is not None and logs[index - 1] is not None:
            diffs[index] = logs[index] - logs[index - 1]
    sx = sy = sxy = sxx = 0.0
    for index in range(n):
        if index and logs[index - 1] is not None:
            x, y = logs[index - 1], diffs[index]
            sx += x
            sy += y
            sxy += x * y
            sxx += x * x
        gone = index - period
        if gone >= 1 and logs[gone - 1] is not None:
            x, y = logs[gone - 1], diffs[gone]
            sx -= x
            sy -= y
            sxy -= x * y
            sxx -= x * x
        if index < period + 1:
            continue
        count = period
        variance = sxx / count - (sx / count) ** 2
        if variance <= 1e-24:
            continue
        slope = (sxy / count - (sx / count) * (sy / count)) / variance
        if slope >= -1e-9:
            continue
        life = math.log(2.0) / -slope
        # REFUSED RATHER THAN CLAMPED. Clamping to `limit` would report the
        # ceiling as a measurement, and the ceiling is the one value that means
        # "this series is not reverting on any timescale I can see" -- on a
        # trending series the fitted lambda is a hair below zero by chance, the
        # implied half-life is thousands of bars, and a clamp turns that into a
        # confident reading indistinguishable from a genuine slow reverter.
        if life > limit:
            continue
        out[index] = max(floor, life)
    return out


def cusum_events(closes, threshold_series):
    """Lopez de Prado's symmetric CUSUM filter: `1`, `-1` or `0` at each bar.

    A THRESHOLD ON ACCUMULATED DEVIATION, WHICH IS NOT A THRESHOLD ON A BAR.
    Every breakout family here fires when one reading crosses one level, so a
    move made of twenty small steps in the same direction is invisible to all of
    them until it happens to clear a channel. This accumulates the returns since
    the last event and fires when the running sum -- floored at zero on the long
    side and capped at zero on the short -- exceeds the threshold, then RESETS.
    So it fires once per move, on a bar which by construction is not an extreme
    of anything, and it fires on the twenty-small-steps move at the point where
    it has become a move.

    The reset is what makes it an event sampler rather than another oscillator:
    the same drift cannot fire it twice without an intervening retracement,
    which is precisely the property a fixed threshold lacks.

    `threshold_series` is per bar -- the family passes a volatility so the
    filter is scale-free -- and a bar with no threshold reading passes through
    without accumulating, rather than accumulating against a stale level.
    """
    n = len(closes)
    out = [0] * n
    positive = negative = 0.0
    for index in range(1, n):
        a, b = closes[index - 1], closes[index]
        threshold = (threshold_series[index]
                     if index < len(threshold_series) else None)
        if (a is None or b is None or a <= 0 or b <= 0 or threshold is None
                or threshold != threshold or threshold <= 0):
            continue
        move = math.log(b / a)
        positive = max(0.0, positive + move)
        negative = min(0.0, negative + move)
        if positive > threshold:
            out[index] = 1
            positive = negative = 0.0
        elif negative < -threshold:
            out[index] = -1
            positive = negative = 0.0
    return out


def quantile_channel(values, period, quantile):
    """`(upper, lower)` at `quantile` and `1 - quantile`, from ONE sort per bar.

    A channel needs both edges, and calling `rolling_quantile` twice sorts the
    same window twice. That is the whole reason this exists next to it: the
    sort is the entire cost of the reading, and a channel family sweeping two
    lookbacks would otherwise pay for four passes over the series where two
    will do.
    """
    n = len(values)
    upper = [None] * n
    lower = [None] * n
    if period < 5 or not 0.5 < quantile < 1.0:
        return upper, lower
    if _RUST is not None:
        v = _rs_in(values)
        if v is not None:
            up, lo, has = _rs_out(n), _rs_out(n), numpy.zeros(n, dtype=numpy.uint8)
            _RUST.quantile_channel(_rs_p(v), n, period, quantile, _rs_p(up), _rs_p(lo),
                                   _rs_p(has))
            ok = has.tolist()
            return ([x if k else None for x, k in zip(up.tolist(), ok)],
                    [x if k else None for x, k in zip(lo.tolist(), ok)])

    def pick(window, share):
        position = share * (len(window) - 1)
        low = int(math.floor(position))
        high = min(len(window) - 1, low + 1)
        weight = position - low
        return window[low] * (1.0 - weight) + window[high] * weight

    for index in range(period - 1, n):
        window = [v for v in values[index - period + 1:index + 1]
                  if v is not None and v == v]
        if len(window) < period:
            continue
        window.sort()
        upper[index] = pick(window, quantile)
        lower[index] = pick(window, 1.0 - quantile)
    return upper, lower


BARS_PER_SESSION = 13          # 30-minute buckets from 08:30 through 14:30


ATR_BARS = 2 * BARS_PER_SESSION


def weekday(ts):
    """0 = Monday. Unix day zero was a Thursday."""
    return (ts // 86_400 + 3) % 7


def ema(values, period):
    alpha = 2.0 / (period + 1.0)
    out = [values[0]]
    for value in values[1:]:
        out.append(out[-1] + alpha * (value - out[-1]))
    return out


def average_true_range(bars, periods=ATR_BARS):
    closes = [bar[C] for bar in bars]
    true_ranges = []
    for index, bar in enumerate(bars):
        previous = closes[index - 1] if index else bar[O]
        true_ranges.append(max(
            bar[H] - bar[L],
            abs(bar[H] - previous),
            abs(bar[L] - previous),
        ))
    out = [None] * len(bars)
    total = 0.0
    for index, value in enumerate(true_ranges):
        total += value
        if index >= periods:
            total -= true_ranges[index - periods]
        if index >= periods - 1:
            out[index] = total / periods
    return out


def rolling_extreme(values, period, maximum):
    """Extreme of the `period` bars *before* each index; the bar itself is out.

    Excluding the current bar is what makes a breakout test meaningful: a close
    can never exceed a channel that already counted it.
    """
    if _RUST is not None:
        v = _rs_in(values, allow_none=False)
        if v is not None:
            n = len(values)
            res, has = _rs_out(n), numpy.zeros(n, dtype=numpy.uint8)
            _RUST.rolling_extreme(_rs_p(v), n, period, 1 if maximum else 0, _rs_p(res),
                                  _rs_p(has))
            return [x if k else None for x, k in zip(res.tolist(), has.tolist())]
    from collections import deque

    out = [None] * len(values)
    queue = deque()
    for index, value in enumerate(values):
        while queue and queue[0] <= index - 1 - period:
            queue.popleft()
        out[index] = values[queue[0]] if queue else None
        while queue and ((value >= values[queue[-1]]) if maximum
                         else (value <= values[queue[-1]])):
            queue.pop()
        queue.append(index)
    return out


def frozen(params):
    return tuple(sorted((key, str(value)) for key, value in params.items()))


# --------------------------------------------------------------------------- #
# array features (numpy)
# --------------------------------------------------------------------------- #

NAN = float("nan")


def cached(ctx, key, build):
    hit = ctx.get(key)
    if hit is None:
        hit = build()
        ctx[key] = hit
    return hit


class _Base(dict):
    """`base`'s result. `["L"]`, the list copies of its arrays, is built on
    first use (same values): at 1m it is ~0.4 GB a worker, and a strategy that
    reads only the arrays never pays for it."""
    __slots__ = ()
    _LISTS = ("o", "h", "l", "c", "v", "day", "minute", "real", "since", "pos",
              "dstart")

    def __missing__(self, key):
        if key != "L":
            raise KeyError(key)
        value = self["L"] = {k: self[k].tolist() for k in self._LISTS}
        return value


def base(bars, ctx):
    """OHLCV, clocks and day bookkeeping as numpy arrays, plus list copies
    (`L`) for the loop-heavy families -- list indexing is several times faster
    than numpy scalar indexing inside a Python loop."""
    def build():
        a = numpy.asarray(bars, dtype=float)
        n = len(a)
        spec = ctx["cfg"]
        shift = int(spec["shift_hours"])
        opened, closed = spec["session"]
        ts = a[:, TS].astype(numpy.int64)
        day = numpy.asarray(ctx["day"], dtype=numpy.int64)
        minute = numpy.asarray(ctx["minute"], dtype=numpy.int64)
        real = (minute - shift * 60) % 1440
        first = numpy.ones(n, dtype=bool)
        first[1:] = day[1:] != day[:-1]
        starts = numpy.flatnonzero(first)
        dstart = numpy.repeat(starts, numpy.diff(numpy.append(starts, n)))
        pos = numpy.arange(n) - dstart
        since = (minute - opened) % 1440
        vol = a[:, V].copy()
        if not numpy.isfinite(vol).any() or numpy.nanmax(vol) <= 0:
            vol[:] = 1.0
        vol[~numpy.isfinite(vol) | (vol <= 0)] = 1.0
        out = {"o": a[:, O], "h": a[:, H], "l": a[:, L], "c": a[:, C],
               "v": vol, "ts": ts, "day": day, "minute": minute, "real": real,
               "first": first, "dstart": dstart, "pos": pos, "since": since,
               "n": n, "shift": shift, "open_min": opened,
               "close_min": closed,
               "bar": int(ctx.get("bar_minutes") or 30)}
        return _Base(out)
    return cached(ctx, "social_feat_base", build)


def atr(bars, ctx, n=14):
    def build():
        b = base(bars, ctx)
        h, l, c = b["h"], b["l"], b["c"]
        prev = numpy.empty_like(c)
        prev[0] = c[0]
        prev[1:] = c[:-1]
        tr = numpy.maximum(h - l, numpy.maximum(abs(h - prev), abs(l - prev)))
        out = numpy.full(len(c), NAN)
        if len(c) >= n:
            alpha = 1.0 / n
            acc = tr[:n].mean()
            out[n - 1] = acc
            for i in range(n, len(c)):
                acc += alpha * (tr[i] - acc)
                out[i] = acc
        return out
    return cached(ctx, ("social_feat_atr", n), build)


def ema_array(bars, ctx, n, src="c"):
    def build():
        x = base(bars, ctx)[src]
        out = numpy.empty_like(x)
        alpha = 2.0 / (n + 1.0)
        acc = x[0]
        for i in range(len(x)):
            acc += alpha * (x[i] - acc)
            out[i] = acc
        out[:min(n, len(x))] = NAN
        return out
    return cached(ctx, ("social_feat_ema", n, src), build)


def sma_array(values, n):
    out = numpy.full(len(values), NAN)
    if len(values) >= n:
        csum = numpy.cumsum(numpy.insert(values, 0, 0.0))
        out[n - 1:] = (csum[n:] - csum[:-n]) / n
    return out


def rsi(bars, ctx, n=14):
    def build():
        c = base(bars, ctx)["c"]
        d = numpy.diff(c, prepend=c[0])
        up, dn = numpy.maximum(d, 0), numpy.maximum(-d, 0)
        out = numpy.full(len(c), NAN)
        if len(c) <= n:
            return out
        au, ad = up[1:n + 1].mean(), dn[1:n + 1].mean()
        for i in range(n + 1, len(c)):
            au += (up[i] - au) / n
            ad += (dn[i] - ad) / n
            out[i] = 100.0 if ad == 0 else 100.0 - 100.0 / (1.0 + au / ad)
        return out
    return cached(ctx, ("social_feat_rsi", n), build)


def rolling_max(x, n):
    from numpy.lib.stride_tricks import sliding_window_view
    out = numpy.full(len(x), NAN)
    if len(x) >= n:
        out[n - 1:] = sliding_window_view(x, n).max(axis=1)
    return out


def rolling_min_array(x, n):
    from numpy.lib.stride_tricks import sliding_window_view
    out = numpy.full(len(x), NAN)
    if len(x) >= n:
        out[n - 1:] = sliding_window_view(x, n).min(axis=1)
    return out


def _ema_arr(x, n):
    """EMA of an array, NaN-tolerant: starts at the first finite value."""
    out = numpy.full(len(x), NAN)
    alpha = 2.0 / (n + 1.0)
    acc = NAN
    for i in range(len(x)):
        v = x[i]
        if not math.isfinite(v):
            continue
        acc = v if not math.isfinite(acc) else acc + alpha * (v - acc)
        out[i] = acc
    return out


def halftrend(bars, ctx, amplitude=2, deviation=2):
    """The HalfTrend indicator (everget's, which BigBeluga's engine wraps).

    `trend[i]` is 0 up / 1 down; `flip[i]` is +1 on the bar it turns up, -1
    on the bar it turns down; `line[i]` is the HalfTrend line (the stop the
    indicator draws). Uses bars `0..i` only."""
    def build():
        b = base(bars, ctx)
        h, l, c, n = b["h"], b["l"], b["c"], b["n"]
        hp = rolling_max(h, amplitude)
        lp = rolling_min_array(l, amplitude)
        hma = sma_array(h, amplitude)
        lma = sma_array(l, amplitude)
        trend = numpy.zeros(n, dtype=numpy.int8)
        flip = numpy.zeros(n, dtype=numpy.int8)
        line = numpy.full(n, NAN)
        t, nxt = 0, 0
        max_low = l[0]
        min_high = h[0]
        up = dn = NAN
        for i in range(1, n):
            if not (math.isfinite(hp[i]) and math.isfinite(hma[i])):
                trend[i] = t
                continue
            if nxt == 1:
                max_low = max(lp[i], max_low)
                if hma[i] < max_low and c[i] < l[i - 1]:
                    t, nxt, min_high = 1, 0, hp[i]
            else:
                min_high = min(hp[i], min_high)
                if lma[i] > min_high and c[i] > h[i - 1]:
                    t, nxt, max_low = 0, 1, lp[i]
            prev = trend[i - 1]
            if t == 0:
                up = (dn if math.isfinite(dn) else max_low) if prev != 0 else max(max_low, up if math.isfinite(up) else max_low)
                line[i] = up
                if prev == 1:
                    flip[i] = 1
            else:
                dn = (up if math.isfinite(up) else min_high) if prev != 1 else min(min_high, dn if math.isfinite(dn) else min_high)
                line[i] = dn
                if prev == 0:
                    flip[i] = -1
            trend[i] = t
        return {"trend": trend, "flip": flip, "line": line}
    return cached(ctx, ("social_feat_ht", amplitude, deviation), build)


def macd_array(bars, ctx, fast=12, slow=26, sig=9):
    """MACD line, signal line and histogram on the close."""
    def build():
        c = base(bars, ctx)["c"]
        line = _ema_arr(c, fast) - _ema_arr(c, slow)
        line[:slow] = NAN
        signal = _ema_arr(line, sig)
        return {"macd": line, "signal": signal, "hist": line - signal}
    return cached(ctx, ("social_feat_macd", fast, slow, sig), build)


def pivots(bars, ctx, k):
    """Most recent CONFIRMED swing high/low as of each bar.

    A pivot high at `j` is the strict maximum of `h[j-k .. j+k]` (ties on the
    left allowed); it is known from bar `j + k`. Returns arrays of the latest
    and the one-before-latest pivot price and index, for highs and lows.
    """
    def build():
        b = base(bars, ctx)
        h, l, n = b["h"], b["l"], b["n"]
        from numpy.lib.stride_tricks import sliding_window_view
        is_ph = numpy.zeros(n, dtype=bool)
        is_pl = numpy.zeros(n, dtype=bool)
        if n > 2 * k:
            wh = sliding_window_view(h, 2 * k + 1)
            wl = sliding_window_view(l, 2 * k + 1)
            centre_h = h[k:n - k]
            centre_l = l[k:n - k]
            right_h = wh[:, k + 1:].max(axis=1)
            right_l = wl[:, k + 1:].min(axis=1)
            left_h = wh[:, :k].max(axis=1)
            left_l = wl[:, :k].min(axis=1)
            is_ph[k:n - k] = (centre_h > right_h) & (centre_h >= left_h)
            is_pl[k:n - k] = (centre_l < right_l) & (centre_l <= left_l)
        out = {}
        for name, flags, px in (("h", is_ph, h), ("l", is_pl, l)):
            last = numpy.full(n, NAN)
            last_i = numpy.full(n, -1, dtype=numpy.int64)
            prev = numpy.full(n, NAN)
            prev_i = numpy.full(n, -1, dtype=numpy.int64)
            cur, cur_i, pv, pv_i = NAN, -1, NAN, -1
            conf = numpy.flatnonzero(flags) + k
            ptr = 0
            for i in range(n):
                while ptr < len(conf) and conf[ptr] <= i:
                    pv, pv_i = cur, cur_i
                    cur_i = conf[ptr] - k
                    cur = px[cur_i]
                    ptr += 1
                last[i], last_i[i], prev[i], prev_i[i] = cur, cur_i, pv, pv_i
            out[name] = last
            out[name + "_i"] = last_i
            out[name + "_prev"] = prev
            out[name + "_prev_i"] = prev_i
        return out
    return cached(ctx, ("social_feat_piv", k), build)


def structure(bars, ctx, k):
    """Break-of-structure events and trend state on `k`-bar swings.

    `up[i]` is True on the first close above the latest confirmed swing high
    (each swing breaks once), `dn[i]` likewise below the latest swing low.
    `trend[i]` is +1/-1 after the most recent break, 0 before any.
    `choch_up[i]` is an up-break while the trend was -1 (a change of
    character); `n_up[i]` counts consecutive same-direction up-breaks.
    """
    def build():
        b = base(bars, ctx)
        p = pivots(bars, ctx, k)
        c = b["c"]
        n = b["n"]
        up = numpy.zeros(n, dtype=bool)
        dn = numpy.zeros(n, dtype=bool)
        chu = numpy.zeros(n, dtype=bool)
        chd = numpy.zeros(n, dtype=bool)
        trend = numpy.zeros(n, dtype=numpy.int8)
        run = numpy.zeros(n, dtype=numpy.int16)
        broken_h = broken_l = -1
        t = 0
        r = 0
        ph, ph_i, pl, pl_i = p["h"], p["h_i"], p["l"], p["l_i"]
        for i in range(n):
            if ph_i[i] >= 0 and ph_i[i] != broken_h and c[i] > ph[i]:
                up[i] = True
                broken_h = ph_i[i]
                chu[i] = t == -1
                r = r + 1 if t == 1 else 1
                t = 1
            elif pl_i[i] >= 0 and pl_i[i] != broken_l and c[i] < pl[i]:
                dn[i] = True
                broken_l = pl_i[i]
                chd[i] = t == 1
                r = r + 1 if t == -1 else 1
                t = -1
            trend[i] = t
            run[i] = r
        return {"up": up, "dn": dn, "choch_up": chu, "choch_dn": chd,
                "trend": trend, "run": run}
    return cached(ctx, ("social_feat_struct", k), build)


def days(bars, ctx):
    """Per bar: previous session's OHLC, today's open, today's running
    high/low through the bar, and the overnight (between-session) range."""
    def build():
        b = base(bars, ctx)
        n = b["n"]
        day, first = b["day"], b["first"]
        o, h, l, c = b["o"], b["h"], b["l"], b["c"]
        starts = numpy.flatnonzero(first)
        ends = numpy.append(starts[1:], n)
        dh = numpy.array([h[s:e].max() for s, e in zip(starts, ends)])
        dl = numpy.array([l[s:e].min() for s, e in zip(starts, ends)])
        do = o[starts]
        dc = c[ends - 1]
        idx = numpy.cumsum(first) - 1          # day ordinal per bar
        prev = idx - 1
        ok = prev >= 0
        out = {name: numpy.full(n, NAN) for name in
               ("pdh", "pdl", "pdo", "pdc", "ppdh", "ppdl", "on_h", "on_l")}
        out["pdh"][ok] = dh[prev[ok]]
        out["pdl"][ok] = dl[prev[ok]]
        out["pdo"][ok] = do[prev[ok]]
        out["pdc"][ok] = dc[prev[ok]]
        ok2 = prev >= 1
        out["ppdh"][ok2] = dh[prev[ok2] - 1]
        out["ppdl"][ok2] = dl[prev[ok2] - 1]
        out["open"] = do[idx]
        # running high/low of the day through each bar
        rh = numpy.empty(n)
        rl = numpy.empty(n)
        for s, e in zip(starts, ends):
            rh[s:e] = numpy.maximum.accumulate(h[s:e])
            rl[s:e] = numpy.minimum.accumulate(l[s:e])
        out["run_h"], out["run_l"] = rh, rl
        # the overnight range: every full-series bar strictly between the
        # previous session's last bar and this session's first bar
        full = ctx.get("social_full")
        if full is not None and len(full["ts"]):
            fts = full["ts"]
            ts = b["ts"]
            on_h = numpy.full(len(starts), NAN)
            on_l = numpy.full(len(starts), NAN)
            for d in range(1, len(starts)):
                a0 = numpy.searchsorted(fts, ts[ends[d - 1] - 1], side="right")
                a1 = numpy.searchsorted(fts, ts[starts[d]], side="left")
                if a1 > a0:
                    on_h[d] = full["h"][a0:a1].max()
                    on_l[d] = full["l"][a0:a1].min()
            out["on_h"] = on_h[idx]
            out["on_l"] = on_l[idx]
        # weekday of the session (0 = Monday), from the first bar's NY date
        wd = numpy.array([datetime.fromtimestamp(int(b["ts"][s]) - b["shift"] * 3600,
                                                 tz=timezone.utc).weekday()
                          for s in starts])
        out["weekday"] = wd[idx]
        out["day_idx"] = idx
        out["d_hi"], out["d_lo"], out["d_open"], out["d_close"] = dh, dl, do, dc
        out["d_start"], out["d_end"] = starts, ends
        return out
    return cached(ctx, "social_feat_days", build)


def day_profile(bars, ctx, bins=30, share=0.70):
    """Per day: volume profile POC, VAH, VAL of the session's own bars
    (typical price, volume-weighted). Arrays over days, not bars."""
    def build():
        b = base(bars, ctx)
        d = days(bars, ctx)
        h, l, c, v = b["h"], b["l"], b["c"], b["v"]
        nd = len(d["d_start"])
        poc = numpy.full(nd, NAN)
        vah = numpy.full(nd, NAN)
        val = numpy.full(nd, NAN)
        for j, (s, e) in enumerate(zip(d["d_start"], d["d_end"])):
            lo, hi = l[s:e].min(), h[s:e].max()
            if not hi > lo:
                continue
            tp = (h[s:e] + l[s:e] + c[s:e]) / 3.0
            hist, edges = numpy.histogram(tp, bins=bins, range=(lo, hi),
                                          weights=v[s:e])
            top = int(hist.argmax())
            total = hist.sum()
            a, z, acc = top, top, hist[top]
            while acc < share * total and (a > 0 or z < bins - 1):
                left = hist[a - 1] if a > 0 else -1
                right = hist[z + 1] if z < bins - 1 else -1
                if right >= left:
                    z += 1
                    acc += hist[z]
                else:
                    a -= 1
                    acc += hist[a]
            poc[j] = (edges[top] + edges[top + 1]) / 2
            val[j], vah[j] = edges[a], edges[z + 1]
        return {"poc": poc, "vah": vah, "val": val}
    return cached(ctx, ("social_feat_prof", bins, share), build)


def prev_day(bars, ctx, arr, lag=1):
    """Map a per-day array onto bars as the value `lag` sessions back."""
    d = days(bars, ctx)
    idx = d["day_idx"] - lag
    out = numpy.full(len(idx), NAN)
    ok = idx >= 0
    out[ok] = arr[idx[ok]]
    return out


def htf(bars, ctx, m):
    """Session-aligned higher-timeframe candles of `m` bars.

    `group[i]` is the HTF candle bar `i` belongs to; `closed[i]` is True on
    the last bar of each HTF candle, where its OHLC (`ho`, `hh`, `hl`, `hc`)
    becomes known. `prev_*[i]` is the most recent CLOSED HTF candle at bar
    `i` (inclusive of a candle closing on `i`)."""
    def build():
        b = base(bars, ctx)
        n = b["n"]
        pos, o, h, l, c = b["pos"], b["o"], b["h"], b["l"], b["c"]
        group = b["dstart"] * 0 + (numpy.cumsum(b["first"]) * 100000 + pos // m)
        closed = numpy.zeros(n, dtype=bool)
        closed[:-1] = group[1:] != group[:-1]
        closed[-1] = True
        keys = {k: numpy.full(n, NAN) for k in
                ("po", "ph", "pl", "pc", "qo", "qh", "ql", "qc")}
        cur_o = cur_h = cur_l = None
        last = prev2 = None
        for i in range(n):
            if i == 0 or group[i] != group[i - 1]:
                cur_o, cur_h, cur_l = o[i], h[i], l[i]
            else:
                cur_h = max(cur_h, h[i])
                cur_l = min(cur_l, l[i])
            if closed[i]:
                prev2 = last
                last = (cur_o, cur_h, cur_l, c[i])
            if last is not None:
                keys["po"][i], keys["ph"][i], keys["pl"][i], keys["pc"][i] = last
            if prev2 is not None:
                keys["qo"][i], keys["qh"][i], keys["ql"][i], keys["qc"][i] = prev2
        keys["closed"] = closed
        keys["group"] = group
        return keys
    return cached(ctx, ("social_feat_htf", m), build)


def stop_dist(side, price, level, atr_v, floor=0.2):
    """Distance from `price` to a structural stop `level` on the losing side,
    floored at `floor` x ATR so a sweep that closed at its own extreme does
    not produce a stop of nothing (and a position sized to the margin cap)."""
    if not (atr_v > 0) or not math.isfinite(level):
        return NAN
    d = side * (price - level)
    return max(d, floor * atr_v)


def tgt(side, price, level):
    """Distance to a target level in the trade's direction, or NaN."""
    if not math.isfinite(level):
        return NAN
    d = side * (level - price)
    return d if d > 0 else NAN


# --------------------------------------------------------------------------- #
# shared signals and stats
# --------------------------------------------------------------------------- #

def rolling_mean_sigma(values, period):
    """`(mean, sigma)` of the `period` values ending at each index, inclusive."""
    means = [None] * len(values)
    sigmas = [None] * len(values)
    total = total_sq = 0.0
    for index, value in enumerate(values):
        total += value
        total_sq += value * value
        if index >= period:
            old = values[index - period]
            total -= old
            total_sq -= old * old
        if index >= period - 1:
            mean = total / period
            means[index] = mean
            sigmas[index] = math.sqrt(max(0.0, total_sq / period - mean * mean))
    return means, sigmas


def valid(params):
    """Reject impossible corners. Only `ma_cross` has one: fast must be faster."""
    if "fast" in params and "slow" in params:
        return params["fast"] < params["slow"]
    return True


def exit_plan(mode, stop_distance):
    """`(target_distance, max_bars, trail_multiple)`; unused legs are None."""
    if mode.startswith("rr_"):
        return float(mode[3:]) * stop_distance, None, None
    if mode.startswith("time_"):
        return None, int(mode[5:]), None
    return None, None, float(mode[6:])


def overnight_signal(index, bars, ctx, params, _state):
    bar = bars[index]
    if bar[TS] % 86_400 // 60 > params["last_entry_minute"]:
        return None
    window = ctx["overnight"].get(bar[TS] // 86_400)
    atr = ctx["atr"][index]
    if window is None or atr is None or atr <= 0.0:
        return None
    upper = window[0] + params["buffer_atr"] * atr
    lower = window[1] - params["buffer_atr"] * atr
    side = 1 if bar[C] > upper else -1 if bar[C] < lower else None
    if side is None:
        return None
    return -side if params["direction"] == "fade" else side


def pdr_signal(index, bars, ctx, params, _state):
    bar = bars[index]
    if bar[TS] % 86_400 // 60 > params["last_entry_minute"]:
        return None
    window = ctx["prior_range"].get(bar[TS] // 86_400)
    atr = ctx["atr"][index]
    if window is None or atr is None or atr <= 0.0:
        return None
    upper = window[0] + params["buffer_atr"] * atr
    lower = window[1] - params["buffer_atr"] * atr
    side = 1 if bar[C] > upper else -1 if bar[C] < lower else None
    if side is None:
        return None
    return -side if params["direction"] == "fade" else side


def momentum_signal(index, bars, ctx, params, _state):
    bar = bars[index]
    if bar[TS] % 86_400 // 60 != params["signal_minute"] or index < params["lookback"]:
        return None
    atr = ctx["atr"][index]
    if atr is None or atr <= 0.0:
        return None
    move = bar[C] - bars[index - params["lookback"]][C]
    threshold = params["threshold_atr"] * atr
    side = 1 if move > threshold else -1 if move < -threshold else None
    if side is None:
        return None
    return -side if params["direction"] == "fade" else side


def vwap_signal(index, bars, ctx, params, _state):
    bar = bars[index]
    if bar[TS] % 86_400 // 60 > params["last_entry_minute"]:
        return None
    vwap, atr = ctx["vwap"][index], ctx["atr"][index]
    if vwap is None or atr is None or atr <= 0.0:
        return None
    deviation = (bar[C] - vwap) / atr
    threshold = params["threshold_atr"]
    side = -1 if deviation > threshold else 1 if deviation < -threshold else None
    if side is None:
        return None
    return -side if params["direction"] == "follow" else side


def random_side(ts, seed):
    """A deterministic coin flip for `ts`, for the null control.

    Deterministic rather than drawn from an RNG so it is identical across
    worker processes and reproducible between runs, and derived from the bar
    timestamp so two different cells that fire on the same bar agree — which is
    what preserves the real signals' correlation structure across the grid.
    """
    digest = hashlib.md5(f"{seed}:{ts}".encode()).digest()
    return 1 if digest[0] & 1 else -1


def summarize(trades, maximum_drawdown, final_equity, initial):
    wins = sum(t["pnl"] for t in trades if t["pnl"] > 0)
    losses = -sum(t["pnl"] for t in trades if t["pnl"] < 0)
    months = {}
    for trade in trades:
        moment = datetime.fromtimestamp(trade["entry_ts"], tz=timezone.utc)
        key = f"{moment.year}-{moment.month:02d}"
        months[key] = months.get(key, 0.0) + trade["pnl"]
    monthly = list(months.values())
    mean = statistics.fmean(monthly) if monthly else 0.0
    deviation = statistics.pstdev(monthly) if len(monthly) > 1 else 0.0
    return {
        "pnl": round(final_equity - initial, 2),
        "final": round(final_equity, 2),
        "return_pct": round(100.0 * (final_equity - initial) / initial, 2),
        "trades": len(trades),
        "pf": round(wins / losses, 3) if losses else (999.0 if wins else 0.0),
        "win_rate": round(sum(t["pnl"] > 0 for t in trades) / len(trades), 3)
                    if trades else 0.0,
        "max_dd_pct": round(100.0 * maximum_drawdown, 2),
        "monthly_sharpe": round(mean / deviation, 3) if deviation else 0.0,
        "positive_months": sum(1 for value in monthly if value > 0),
        "n_months": len(monthly),
    }


def annual_detail(trades, initial):
    by_year = {}
    for trade in sorted(trades, key=lambda item: item["exit_ts"]):
        year = datetime.fromtimestamp(trade["exit_ts"], tz=timezone.utc).year
        by_year.setdefault(year, []).append(trade["pnl"])
    equity = initial
    detail = {}
    if not by_year:
        return detail
    for year in range(min(by_year), max(by_year) + 1):
        start = peak = equity
        maximum_drawdown = 0.0
        pnl = 0.0
        for value in by_year.get(year, ()):
            pnl += value
            equity += value
            peak = max(peak, equity)
            maximum_drawdown = max(maximum_drawdown,
                                   (peak - equity) / peak if peak > 0 else 1.0)
        detail[str(year)] = {
            "pnl": round(pnl, 2),
            "return_pct": round(100.0 * pnl / start, 2) if start > 0 else -100.0,
            "max_dd_pct": round(100.0 * maximum_drawdown, 2),
            "trades": len(by_year.get(year, ())),
        }
    return detail
