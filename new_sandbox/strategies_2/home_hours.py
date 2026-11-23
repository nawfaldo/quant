"""home_hours: a currency weakens during its own country's business hours (group
`fx_clock`).

PAPERS. Ranaldo (2009), "Segmentation and time-of-day patterns in foreign
exchange markets", Journal of Banking & Finance 33(11); Breedon & Ranaldo
(2013), "Intraday patterns in FX returns and order flow", Journal of Money,
Credit and Banking 45(5): a currency systematically DEPRECIATES during its own
country's business hours (local customers buy foreign currency) and recovers in
foreign hours. Krohn, Mueller & Whelan (2024), Journal of Finance 79(1), report
such clock flows decaying once they are known.

RULE. The pair is BASE+QUOTE. `leg` = "base": at the base currency's home open
(plus the entry delay) go SHORT, the base weakens. `leg` = "quote": at the quote
currency's home open go LONG. Hold `exit_mode` (the engine's `time_N`). The side
is fixed by the paper and never a parameter.

AXES (categorical: leg, entry, mode).
  leg    base | quote.
  entry  "open" (home open) | "open60_confirm" (open + 60 min, and only if the
         price has already moved in the predicted direction since the home open,
         i.e. the flow is present today).
  mode   "plain" | "alive" | "alive_sized".
  exit_mode  hold 120 / 240 minutes, or "trail_1.0" (a 1 x risk trailing stop).
  stop_dr    the initial stop, a fraction of the average daily range.

IMPROVEMENTS (Maroy's list: entry, stop, exit, sizing).
  entry   the confirmed entry (`open60_confirm`): wait an hour for the flow.
  stop    a tight daily-range stop (0.25 / 0.5) so a wrong-way day is cut early.
  exit    a trailing stop (`trail_1.0`) lets a day with strong flow run, against
          the fixed two or four hour hold of the paper.
  sizing  `alive`: trade only when the trailing 60-session mean return of the
          SAME clock window (entry to entry + hold; + 240 min for a trail) has
          the predicted sign, i.e. switch the flow off when it has died.
          `alive_sized`: the same, sized by clip(t / 2, 0.5, 1.5) with t the
          trailing mean over its standard error (the engine's `size`). Only
          sessions strictly before the signal day are read.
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
#: currency -> (zone, local minute of day of the home open)
HOME = {"JPY": ("Asia/Tokyo", 9 * 60), "AUD": ("Australia/Sydney", 9 * 60),
        "NZD": ("Pacific/Auckland", 9 * 60), "EUR": ("Europe/Berlin", 8 * 60),
        "CHF": ("Europe/Zurich", 8 * 60), "GBP": ("Europe/London", 8 * 60),
        "USD": ("America/New_York", 8 * 60), "CAD": ("America/Toronto", 8 * 60)}
#: Every FundedNext FX pair whose two currencies are both in HOME.
PAIRS = ("audcad", "audchf", "audjpy", "audnzd", "audusd", "cadchf", "cadjpy",
         "chfjpy", "euraud", "eurcad", "eurchf", "eurgbp", "eurjpy", "eurnzd",
         "eurusd", "gbpaud", "gbpcad", "gbpchf", "gbpjpy", "gbpnzd", "gbpusd",
         "nzdcad", "nzdchf", "nzdjpy", "nzdusd", "usdcad", "usdchf", "usdjpy")
#: entry -> (delay in minutes, needs the flow confirmed)
ENTRY = {"open": (0, False), "open60_confirm": (60, True)}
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


def _local(bars, ctx, zone_name):
    """Wall-clock seconds of each bar's start in `zone_name` (the offset is read
    per UTC hour, so a DST change lands on the right bar)."""
    def build():
        zone = zoneinfo.ZoneInfo(zone_name)
        utc = _utc(bars, ctx)
        hours, inv = numpy.unique(utc // 3600, return_inverse=True)
        off = numpy.array([int(datetime.datetime.fromtimestamp(
            int(h) * 3600, tz=zone).utcoffset().total_seconds()) for h in hours],
            dtype=numpy.int64)
        return utc + off[inv]
    return cached(ctx, ("s2b3_local", zone_name), build)


def _clock_bars(bars, ctx, zone_name, minute):
    """Index of the bar whose span holds the moment just before local `minute`:
    its close is the first bar boundary at or after it. Returns (bars, local day)."""
    def build():
        local = _local(bars, ctx, zone_name)
        at = (local // 60) % 1440
        bar = base(bars, ctx)["bar"]
        hit = numpy.flatnonzero((at < minute) & (at + bar >= minute))
        return hit, (local[hit] // 86400)
    return cached(ctx, ("s2b3_clock", zone_name, minute), build)


def _hold_bars(p):
    """Bars the trade is held: the `time_N` exit, or 240 minutes for a trail."""
    mode = p["exit_mode"]
    if mode.startswith("time_"):
        return int(mode[5:])
    return max(1, 240 // tf.BAR_MINUTES)


def _alive(bars, ctx, key, ent, side, hold):
    """Per entry bar in `ent`: None while fewer than ALIVE_MIN earlier sessions
    exist, else `(mean, t)` of the same-clock window return (in the predicted
    direction) over the ALIVE_DAYS entries before it. No lookahead."""
    def build():
        b = base(bars, ctx)
        day, c, n = b["day"], b["c"], b["n"]
        r = numpy.full(len(ent), NAN)
        for k, e in enumerate(ent):
            x = e + hold
            if x < n and day[x] == day[e] and c[e] > 0:
                r[k] = side * (c[x] / c[e] - 1.0)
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
    return cached(ctx, ("s2b3_alive",) + key + (side, hold), build)


def home_hours(bars, ctx, p):
    symbol = ctx["symbol"]
    if len(symbol) != 6 or symbol[:3].upper() not in HOME or symbol[3:].upper() not in HOME:
        return {}
    short = p["leg"] == "base"
    side = -1 if short else 1
    zone, opened = HOME[(symbol[:3] if short else symbol[3:]).upper()]
    delay, confirm = ENTRY[p["entry"]]
    b = base(bars, ctx)
    day, c, n = b["day"], b["c"], b["n"]
    risk = _risk(ctx)
    home, hdays = _clock_bars(bars, ctx, zone, opened)
    enter, edays = _clock_bars(bars, ctx, zone, opened + delay)
    at = dict(zip(edays.tolist(), enter.tolist()))
    pairs = []
    for h, d in zip(home.tolist(), hdays.tolist()):
        e = at.get(d)
        if e is None or e < h or e + 1 >= n or day[e] != day[h]:
            continue
        pairs.append((e, h))
    mode = p["mode"]
    state = None
    if mode != "plain":
        state = _alive(bars, ctx, (zone, opened, delay), [e for e, _ in pairs],
                       side, _hold_bars(p))
    out = {}
    for k, (e, h) in enumerate(pairs):
        if confirm and not side * (c[e] - c[h]) > 0:
            continue
        r = risk[e]
        if not (r > 0) or not math.isfinite(r):
            continue
        size = None
        if state is not None:
            if state[k] is None or not state[k][0] > 0:
                continue
            if mode == "alive_sized":
                size = float(min(1.5, max(0.5, state[k][1] / 2.0)))
        out[e] = (side, float(p["stop_dr"] * r), None, size)
    return out


#: The `exit_mode` axis changes which sessions are alive, so the event cache
#: must be keyed on it for this family.
home_hours.exit_keyed = True

GROUP = 'fx_clock'
FAMILY = creator_family('home_hours', home_hours, (lambda g: {
        "leg": ("base", "quote"), "entry": ("open", "open60_confirm"),
        "mode": ("plain", "alive", "alive_sized"),
        "exit_mode": (_hold(120), _hold(240), "trail_1.0"),
        "stop_dr": (0.25, 0.5), "last_entry_minute": (1440,)}))
FAMILY.symbols = PAIRS
CATEGORICAL = ("leg", "entry", "mode")
