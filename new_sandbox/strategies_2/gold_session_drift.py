"""gold_session_drift: gold gains in the Asian and early-London hours (group
`seasonality`).

PAPERS. Ranaldo (2009) and Breedon & Ranaldo (2013), time-of-day flows in
currency markets (JBF 33(11); JMCB 45(5)); Caminschi & Heaney (2014), "Fixing a
Leaky Fixing: Short-Term Market Reactions to the London PM Gold Price Fixing",
Journal of Futures Markets 34(11); and the intraday pattern that gold rises in
Asian / early-London hours (physical demand from Shanghai and India) rather
than in New York hours.

RULE. LONG only. At the start of the session `start` -- "shanghai" 09:00
Asia/Shanghai, "tokyo" 09:00 Asia/Tokyo, "london" 08:00 Europe/London, "comex"
08:20 America/New_York -- go long and hold `exit_mode` (the engine's `time_N`).

AXES (categorical: start, ma, mode).
  start  shanghai | tokyo | london | comex.
  ma     "none" | "ma50". (Named `ma`, not `trend`: the engine reserves `trend`
         for its own filter and pins it to "none".)
  mode   "plain" | "alive" | "alive_sized".
  exit_mode  hold 240 / 480 minutes, or "trail_1.0" (a 1 x risk trailing stop).
  stop_dr    the initial stop, a fraction of the average daily range (0.5).

IMPROVEMENTS (Maroy's list: entry, stop, exit, sizing).
  entry   `ma` = "ma50" trades only when the previous session's close is above
          the mean of the last 50 daily closes (gold's persistent bull trend is
          the market property that held out of sample); completed days only.
  stop    a half-range daily stop instead of none.
  exit    a trailing stop (`trail_1.0`) lets a strong Asian session run, against
          the fixed four or eight hour hold.
  sizing  `alive`: trade only when the trailing 60-session mean return of the
          same clock window (start to start + hold; + 240 min for a trail) is
          positive, i.e. switch the drift off when it has died. `alive_sized`:
          the same, sized by clip(t / 2, 0.5, 1.5) with t the trailing mean over
          its standard error (the engine's `size`). Only earlier sessions are read.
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
#: start -> (zone, local minute of day)
STARTS = {"shanghai": ("Asia/Shanghai", 9 * 60), "tokyo": ("Asia/Tokyo", 9 * 60),
          "london": ("Europe/London", 8 * 60),
          "comex": ("America/New_York", 8 * 60 + 20)}
#: Daily closes the trend mean reads.
MA_DAYS = 50
#: Sessions the `alive` mean reads, and the fewest it needs.
ALIVE_DAYS, ALIVE_MIN = 60, 30


def _hold(minutes):
    """The engine's `time_N` exit for a hold of `minutes` at this bar size."""
    return f"time_{max(1, minutes // tf.BAR_MINUTES)}"


def _risk(ctx):
    return cached(ctx, "s2b3_risk", lambda: numpy.array(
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
    return cached(ctx, "s2b3_utc", build)


def _start_bars(bars, ctx, name):
    """Index of the bar whose span holds the moment just before the session
    start: its close is the first bar boundary at or after it."""
    def build():
        zone_name, minute = STARTS[name]
        zone = zoneinfo.ZoneInfo(zone_name)
        utc = _utc(bars, ctx)
        hours, inv = numpy.unique(utc // 3600, return_inverse=True)
        off = numpy.array([int(datetime.datetime.fromtimestamp(
            int(h) * 3600, tz=zone).utcoffset().total_seconds()) for h in hours],
            dtype=numpy.int64)
        local = utc + off[inv]
        at = (local // 60) % 1440
        bar = base(bars, ctx)["bar"]
        return numpy.flatnonzero((at < minute) & (at + bar >= minute))
    return cached(ctx, ("s2b3_start", name), build)


def _uptrend(bars, ctx):
    """Per bar: True when the previous session's close is above the mean of the
    `MA_DAYS` daily closes ending with it."""
    def build():
        b = base(bars, ctx)
        day, c, n = b["day"], b["c"], b["n"]
        last = numpy.append(numpy.flatnonzero(day[1:] != day[:-1]), n - 1)
        close = c[last]
        cs = numpy.concatenate([[0.0], numpy.cumsum(close)])
        ok = numpy.zeros(len(close), dtype=bool)   # session s reads sessions < s
        for s in range(MA_DAYS, len(close)):
            ok[s] = close[s - 1] > (cs[s] - cs[s - MA_DAYS]) / MA_DAYS
        return ok[numpy.cumsum(b["first"]) - 1]
    return cached(ctx, "s2b3_uptrend", build)


def _hold_bars(p):
    """Bars the trade is held: the `time_N` exit, or 240 minutes for a trail."""
    mode = p["exit_mode"]
    if mode.startswith("time_"):
        return int(mode[5:])
    return max(1, 240 // tf.BAR_MINUTES)


def _alive(bars, ctx, key, ent, hold):
    """Per entry bar in `ent`: None while fewer than ALIVE_MIN earlier sessions
    exist, else `(mean, t)` of the same-clock window return (long) over the
    ALIVE_DAYS entries before it. No lookahead."""
    def build():
        b = base(bars, ctx)
        day, c, n = b["day"], b["c"], b["n"]
        r = numpy.full(len(ent), NAN)
        for k, e in enumerate(ent):
            x = e + hold
            if x < n and day[x] == day[e] and c[e] > 0:
                r[k] = c[x] / c[e] - 1.0
        out = []
        for k in range(len(ent)):
            w = r[max(0, k - ALIVE_DAYS):k]
            w = w[numpy.isfinite(w)]
            if len(w) < ALIVE_MIN:
                out.append(None)
                continue
            m, s = float(w.mean()), float(w.std(ddof=1))
            out.append((m, m / (s / math.sqrt(len(w))) if s > 0 else 0.0))
        return out
    return cached(ctx, ("s2b3_alive",) + key + (hold,), build)


def gold_session_drift(bars, ctx, p):
    b = base(bars, ctx)
    day, n = b["day"], b["n"]
    risk = _risk(ctx)
    up = _uptrend(bars, ctx) if p["ma"] == "ma50" else None
    ent = [f for f in _start_bars(bars, ctx, p["start"]).tolist()
           if f + 1 < n and day[f + 1] == day[f]]
    mode = p["mode"]
    state = (_alive(bars, ctx, (p["start"],), ent, _hold_bars(p))
             if mode != "plain" else None)
    out = {}
    for k, f in enumerate(ent):
        r = risk[f]
        if not (r > 0) or not math.isfinite(r):
            continue
        if up is not None and not up[f]:
            continue
        size = None
        if state is not None:
            if state[k] is None or not state[k][0] > 0:
                continue
            if mode == "alive_sized":
                size = float(min(1.5, max(0.5, state[k][1] / 2.0)))
        out[f] = (1, float(p["stop_dr"] * r), None, size)
    return out


#: The `exit_mode` axis changes which sessions are alive, so the event cache
#: must be keyed on it for this family.
gold_session_drift.exit_keyed = True

GROUP = 'seasonality'
FAMILY = creator_family('gold_session_drift', gold_session_drift, (lambda g: {
        "start": ("shanghai", "tokyo", "london", "comex"),
        "ma": ("none", "ma50"), "mode": ("plain", "alive", "alive_sized"),
        "exit_mode": (_hold(240), _hold(480), "trail_1.0"),
        "stop_dr": (0.5,), "last_entry_minute": (1440,)}))
FAMILY.symbols = ("xauusd", "xagusd", "xptusd")
CATEGORICAL = ("start", "ma", "mode")
