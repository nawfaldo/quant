"""fix_runup: buy the dollar into a currency fixing (group `fx_clock`).

PAPERS. Krohn, Mueller & Whelan (2024), "Foreign Exchange Fixings and Returns
Around the Clock", Journal of Finance 79(1): the dollar APPRECIATES in the
hours before each of the three big fixings -- Tokyo 09:55 JST, the ECB
reference rate 14:15 CET, the WM/Reuters London 4 pm -- and depreciates after
them, a W shape over the day, because customers buy dollars at the fix and
dealers hedge ahead of it. Ito & Yamada (2017), "Puzzles in the Tokyo Fixing in
the Forex Market", and Bessho et al. on the Gotobi anomaly: the Tokyo run-up is
dollar buying by Japanese importers, heaviest on Gotobi days (the 5th, 10th,
15th, 20th, 25th and the month end, when settlements fall due).

RULE. `lead` minutes before the fix (60 or 120), go long the dollar: short
XXXUSD, long USDXXX. A yen cross (no dollar leg) is bought into the Tokyo fix
only -- the flow there is yen selling. Hold 60 or 120 minutes (the engine's
`time_N`, N bars), so a 60-minute lead held 60 minutes ends at the first bar
boundary at or after the fix. Every length is in minutes, so the rule is the
same at any bar size.

IMPROVEMENT. `mode`: `gotobi` trades the Tokyo fix on Gotobi days only (moved
to the business day before when one falls on a weekend), where the paper flow
is concentrated; `all` is the plain daily rule. `session` picks the fix.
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
    """`(index, local day)` of the bar whose span holds the moment just before
    the fix: its close is the first bar boundary at or after the fix."""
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


def _gotobi(day):
    """True when local epoch-day `day` is a Gotobi settlement day: the 5th,
    10th, ... or the month's last day, moved back to Friday off a weekend."""
    date = datetime.date(1970, 1, 1) + datetime.timedelta(days=int(day))
    for ahead in range(3):                    # this day, or a weekend it covers
        d = date + datetime.timedelta(days=ahead)
        if ahead and (date.weekday() != 4 or d.weekday() < 5):
            break
        last = (d.replace(day=28) + datetime.timedelta(days=4)).replace(day=1) \
            - datetime.timedelta(days=1)
        if d.day % 5 == 0 or d == last:
            return True
    return False


def fix_runup(bars, ctx, p):
    symbol = ctx["symbol"]
    side = USD_SIDE.get(symbol)
    if side is None:
        if symbol not in YEN_CROSSES or p["session"] != "tokyo":
            return {}
        side = 1                              # yen is sold into the Tokyo fix
    if p["mode"] == "gotobi" and p["session"] != "tokyo":
        return {}
    b = base(bars, ctx)
    day = b["day"]
    risk = _risk(ctx)
    hit, local_day = _fix_bars(bars, ctx, p["session"])
    out = {}
    for f, d in zip(hit.tolist(), local_day.tolist()):
        i = f - p["lead"] // b["bar"]
        if i < 0 or day[i] != day[f]:         # the run-up starts before the session
            continue
        if p["mode"] == "gotobi" and not _gotobi(d):
            continue
        dist = p["stop_dr"] * risk[i]
        if dist > 0 and math.isfinite(dist):
            out[i] = (side, float(dist), None)
    return out


GROUP = 'fx_clock'
FAMILY = creator_family('fix_runup', fix_runup, (lambda g: {
        "session": ("tokyo", "ecb", "london"), "mode": ("all", "gotobi"),
        "lead": (60, 120), "stop_dr": (0.25, 0.5),
        "exit_mode": (_hold(60), _hold(120)), "last_entry_minute": (1440,)}))
FAMILY.symbols = tuple(USD_SIDE) + YEN_CROSSES
