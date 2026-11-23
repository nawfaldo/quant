"""fix_reversal: sell the dollar after a currency fixing (group `fx_clock`).

PAPERS. Krohn, Mueller & Whelan (2024), "Foreign Exchange Fixings and Returns
Around the Clock", Journal of Finance 79(1): the dollar gives back after each
fixing (Tokyo 09:55 JST, ECB 14:15 CET, London 4 pm) what it gained before it.
Evans (2018), "Forex Trading and the WMR Fix", JBF, and Melvin & Prins (2015),
"Equity Hedging and Exchange Rates at the London 4 p.m. Fix", JFM: the price
path into the London fix reverses in the hour after it, and the reversal is
larger the larger the pre-fix move.

RULE. On the bar that closes at (or first after) the fix, go short the dollar:
long XXXUSD, short USDXXX; a yen cross is sold after the Tokyo fix only (the
yen selling into it is over). Hold 60 or 120 minutes (the engine's `time_N`).

IMPROVEMENT. `thr` makes the reversal conditional on the run-up it is supposed
to reverse: the pair must have moved the dollar's way over the two hours into
the fix by at least `thr` x the average daily range. -1 is the unconditional
paper rule, 0 asks for any dollar run-up, 0.1 and 0.2 for a clear one.
"""
from __future__ import annotations

import datetime
import math
import zoneinfo

import numpy

from new_sandbox import cfd_symbol_window_tf as tf
from new_sandbox.cfd_context import (  # noqa: F401
    base,
    cached,
    creator_family,
)

NAN = float("nan")
#: fix -> (zone, local minute of day)
FIXES = {"tokyo": ("Asia/Tokyo", 9 * 60 + 55),
         "ecb": ("Europe/Berlin", 14 * 60 + 15),
         "london": ("Europe/London", 16 * 60)}
#: +1 when a stronger dollar lifts the pair, -1 when it lowers it.
USD_SIDE = {"eurusd": -1, "gbpusd": -1, "audusd": -1, "nzdusd": -1,
            "usdjpy": 1, "usdcad": 1, "usdchf": 1}
YEN_CROSSES = ("audjpy", "cadjpy", "chfjpy", "eurjpy", "gbpjpy")
#: Minutes of pre-fix move the condition reads.
LOOK = 120


def _hold(minutes):
    """The engine's `time_N` exit for a hold of `minutes` at this bar size."""
    return f"time_{max(1, minutes // tf.BAR_MINUTES)}"


def _risk(ctx):
    return cached(ctx, "s2_risk", lambda: numpy.array(
        [NAN if r is None else r for r in ctx["risk"]], dtype=float))


def _offset(zone, day):
    """UTC offset in seconds of `zone` at noon of epoch-day `day`."""
    d = datetime.datetime(1970, 1, 1) + datetime.timedelta(days=int(day), hours=12)
    return int(d.replace(tzinfo=zone).utcoffset().total_seconds())


def _utc(bars, ctx):
    """UTC seconds of each bar's start. Bars carry New York wall clock plus
    the window's shift (`shift_hours`)."""
    def build():
        b = base(bars, ctx)
        ny = b["ts"] - b["shift"] * 3600
        days, inv = numpy.unique(ny // 86400, return_inverse=True)
        zone = zoneinfo.ZoneInfo("America/New_York")
        off = numpy.array([_offset(zone, d) for d in days], dtype=numpy.int64)
        return ny - off[inv]
    return cached(ctx, "s2_utc", build)


def _fix_bars(bars, ctx, name):
    """Index of the bar whose span holds the moment just before the fix: its
    close is the first bar boundary at or after the fix."""
    def build():
        zone_name, minute = FIXES[name]
        zone = zoneinfo.ZoneInfo(zone_name)
        utc = _utc(bars, ctx)
        days, inv = numpy.unique(utc // 86400, return_inverse=True)
        off = numpy.array([_offset(zone, d) for d in days], dtype=numpy.int64)
        local = utc + off[inv]
        at = (local // 60) % 1440
        bar = base(bars, ctx)["bar"]
        hit = numpy.flatnonzero((at < minute) & (at + bar >= minute))
        return hit, (local[hit] // 86400)
    return cached(ctx, ("s2_fix", name), build)


def fix_reversal(bars, ctx, p):
    symbol = ctx["symbol"]
    dollar = USD_SIDE.get(symbol)
    if dollar is None:
        if symbol not in YEN_CROSSES or p["session"] != "tokyo":
            return {}
        dollar = 1                            # the pre-fix flow lifts the cross
    b = base(bars, ctx)
    day, c = b["day"], b["c"]
    risk = _risk(ctx)
    hit, _ = _fix_bars(bars, ctx, p["session"])
    out = {}
    for f in hit.tolist():
        r = risk[f]
        if not (r > 0) or not math.isfinite(r):
            continue
        if p["thr"] >= 0:
            j = f - max(1, LOOK // b["bar"])
            if j < 0 or day[j] != day[f]:
                continue
            if dollar * (c[f] - c[j]) < p["thr"] * r or c[f] == c[j]:
                continue
        out[f] = (-dollar, float(p["stop_dr"] * r), None)
    return out


GROUP = 'fx_clock'
FAMILY = creator_family('fix_reversal', fix_reversal, (lambda g: {
        "session": ("tokyo", "ecb", "london"), "thr": (-1.0, 0.0, 0.1, 0.2),
        "stop_dr": (0.25, 0.5), "exit_mode": (_hold(60), _hold(120)),
        "last_entry_minute": (1440,)}))
FAMILY.symbols = tuple(USD_SIDE) + YEN_CROSSES
