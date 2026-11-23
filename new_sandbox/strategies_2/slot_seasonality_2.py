"""slot_seasonality_2: the half hour that kept paying keeps paying, when the
home-hours flow says which way (group `seasonality`).

PAPERS. Heston, Korajczyk & Sadka (2010), "Intraday Patterns in the
Cross-Section of Stock Returns", Journal of Finance 65(4): a return in a given
half-hour interval is followed by a return of the same sign in the SAME
interval on each of the next 40 trading days -- investors who trade at a fixed
time of day keep trading at it. Bogousslavsky (2016), "Infrequent Rebalancing,
Return Autocorrelation, and Seasonality", JF 71(6), gives the mechanism.
Ranaldo (2009), JBF 33(11), and Breedon & Ranaldo (2013), JMCB 45(5): a
currency depreciates during its own country's business hours.

RULE. As `slot_seasonality`: the session is cut into half-hour slots, each has a
t-statistic of its open-to-close return over the last `span` sessions, and
before the session starts the slot with the largest absolute t is traded in its
sign if that t reaches `thr`; in at its open, out one or two slots later.

IMPROVEMENT 1 (economic prior). The mined slot is traded only if its sign
agrees with the home-hours prediction at the slot's start time: base currency
inside its home hours and the quote not -> -1; quote inside and base not -> +1;
both or neither -> skip.
IMPROVEMENT 2 (stability). A longer look-back (`span` 60 or 120 sessions) and a
higher bar (`thr` 2.0 or 2.5).
FX pairs only.

AXES (categorical: size). span 60 | 120; thr 2.0 | 2.5; stop_dr 0.25 | 0.5;
exit_mode one slot, two slots, or "trail_1.0"; size "flat" | "t".

IMPROVEMENTS (Maroy's list: entry, stop, exit, sizing).
  entry   the home-hours prior (IMPROVEMENT 1) and the longer, stricter t test.
  stop    a tight daily-range stop (0.25 / 0.5).
  exit    a trailing stop (`trail_1.0`) lets a slot whose flow runs on keep
          going, against the paper's fixed one or two slots.
  sizing  `size` = "t": risk scaled by clip(|t| / thr, 1, 2) from the slot's own
          t-statistic (the engine's `size`), "flat" = 1.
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
#: currency -> (zone, local home open minute, local home close minute)
HOME = {"JPY": ("Asia/Tokyo", 9 * 60, 15 * 60),
        "AUD": ("Australia/Sydney", 9 * 60, 16 * 60),
        "NZD": ("Pacific/Auckland", 9 * 60, 16 * 60),
        "EUR": ("Europe/Berlin", 8 * 60, 17 * 60),
        "CHF": ("Europe/Zurich", 8 * 60, 17 * 60),
        "GBP": ("Europe/London", 8 * 60, 16 * 60),
        "USD": ("America/New_York", 8 * 60, 16 * 60),
        "CAD": ("America/Toronto", 8 * 60, 16 * 60)}
#: Every FundedNext FX pair whose two currencies are both in HOME.
PAIRS = ("audcad", "audchf", "audjpy", "audnzd", "audusd", "cadchf", "cadjpy",
         "chfjpy", "euraud", "eurcad", "eurchf", "eurgbp", "eurjpy", "eurnzd",
         "eurusd", "gbpaud", "gbpcad", "gbpchf", "gbpjpy", "gbpnzd", "gbpusd",
         "nzdcad", "nzdchf", "nzdjpy", "nzdusd", "usdcad", "usdchf", "usdjpy")


def _slot_minutes(bar):
    return max(30, bar)


def _hold(slots):
    """The engine's `time_N` exit for a hold of `slots` slots at this bar size."""
    return f"time_{slots * _slot_minutes(tf.BAR_MINUTES) // tf.BAR_MINUTES}"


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


def _inside(bars, ctx, code):
    """Per bar: True while the bar starts inside `code`'s home hours (the zone's
    offset is read per UTC hour, so DST lands on the right bar)."""
    def build():
        zone_name, opened, closed = HOME[code]
        zone = zoneinfo.ZoneInfo(zone_name)
        utc = _utc(bars, ctx)
        hours, inv = numpy.unique(utc // 3600, return_inverse=True)
        off = numpy.array([int(datetime.datetime.fromtimestamp(
            int(h) * 3600, tz=zone).utcoffset().total_seconds()) for h in hours],
            dtype=numpy.int64)
        at = ((utc + off[inv]) // 60) % 1440
        return (at >= opened) & (at < closed)
    return cached(ctx, ("s2b3_inside", code), build)


def _predicted(bars, ctx):
    """Per bar: -1 when only the base is in its home hours, +1 when only the
    quote is, 0 otherwise."""
    def build():
        symbol = ctx["symbol"].upper()
        a, q = _inside(bars, ctx, symbol[:3]), _inside(bars, ctx, symbol[3:])
        return numpy.where(a & ~q, -1, numpy.where(q & ~a, 1, 0))
    return cached(ctx, "s2b3_predicted", build)


def _slots(bars, ctx):
    """`(returns[day, slot], first[day, slot])`: each slot's open-to-close
    return and the index of its first bar (-1 where the slot has no bar)."""
    def build():
        b = base(bars, ctx)
        idx = numpy.cumsum(b["first"]) - 1
        slot = (b["since"] // _slot_minutes(b["bar"])).astype(numpy.int64)
        days, slots = int(idx[-1]) + 1, int(slot.max()) + 1
        key = idx * slots + slot
        head = numpy.flatnonzero(numpy.diff(key, prepend=key[0] - 1))
        tail = numpy.append(head[1:], b["n"]) - 1
        ret = numpy.full((days, slots), NAN)
        first = numpy.full((days, slots), -1, dtype=numpy.int64)
        with numpy.errstate(invalid="ignore", divide="ignore"):
            ret[idx[head], slot[head]] = b["c"][tail] / b["o"][head] - 1.0
        first[idx[head], slot[head]] = head
        return ret, first
    return cached(ctx, "s2b3_slots", build)


def _tstat(bars, ctx, span):
    """Per day and slot: the t-statistic of the slot's return over the `span`
    sessions BEFORE that day."""
    def build():
        ret, _ = _slots(bars, ctx)
        ok = numpy.isfinite(ret)
        zero = numpy.zeros((1, ret.shape[1]))
        s1 = numpy.vstack([zero, numpy.cumsum(numpy.where(ok, ret, 0.0), axis=0)])
        s2 = numpy.vstack([zero, numpy.cumsum(numpy.where(ok, ret * ret, 0.0), axis=0)])
        n = numpy.vstack([zero, numpy.cumsum(ok, axis=0)])
        d = numpy.arange(ret.shape[0])
        lo = numpy.maximum(d - span, 0)
        count = n[d] - n[lo]
        with numpy.errstate(invalid="ignore", divide="ignore"):
            mean = (s1[d] - s1[lo]) / count
            var = (s2[d] - s2[lo]) / count - mean * mean
            t = mean / numpy.sqrt(var / (count - 1.0))
        t[(count < 0.8 * span) | ~numpy.isfinite(t)] = 0.0
        t[:span] = 0.0
        return t
    return cached(ctx, ("s2b3_slot_t", span), build)


def slot_seasonality_2(bars, ctx, p):
    symbol = ctx["symbol"].upper()
    if len(symbol) != 6 or symbol[:3] not in HOME or symbol[3:] not in HOME:
        return {}
    _, first = _slots(bars, ctx)
    b = base(bars, ctx)
    day = b["day"]
    predicted = _predicted(bars, ctx)
    t = _tstat(bars, ctx, p["span"]).copy()
    t[:, 0] = 0.0                             # the first slot has no bar before it
    # A slot at or past the session close cannot be entered: the engine fills
    # inside the session only.
    closed = 1440 if b["close_min"] == 1439 else b["close_min"]
    t[:, max(1, (closed - b["open_min"]) // _slot_minutes(b["bar"])):] = 0.0
    risk = _risk(ctx)
    best = numpy.abs(t).argmax(axis=1)
    out = {}
    for d in numpy.flatnonzero(numpy.abs(t).max(axis=1) >= p["thr"]).tolist():
        s = int(best[d])
        i = int(first[d, s]) - 1              # the bar before the slot: fills at its open
        if i < 0 or first[d, s] < 0 or day[i] != day[i + 1]:
            continue
        side = 1 if t[d, s] > 0 else -1
        if predicted[i + 1] != side:          # the slot's start bar, its own clock
            continue
        dist = p["stop_dr"] * risk[i]
        if dist > 0 and math.isfinite(dist):
            size = (float(min(2.0, max(1.0, abs(t[d, s]) / p["thr"])))
                    if p["size"] == "t" else None)
            out[i] = (side, float(dist), None, size)
    return out


GROUP = 'seasonality'
FAMILY = creator_family('slot_seasonality_2', slot_seasonality_2, (lambda g: {
        "span": (60, 120), "thr": (2.0, 2.5), "size": ("flat", "t"),
        "stop_dr": (0.25, 0.5), "exit_mode": (_hold(1), _hold(2), "trail_1.0"),
        "last_entry_minute": (1440,)}))
FAMILY.symbols = PAIRS
CATEGORICAL = ("size",)
