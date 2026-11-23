"""gold_fix_momentum: the first minutes of the London gold auction (group `flow`).

PAPER. Caminschi & Heaney (2014), "Fixing a Leaky Fixing: Short-Term Market
Reactions to the London PM Gold Price Fixing", Journal of Futures Markets
34(11): the direction of the fixing leaks into the market in the minutes after
the auction starts; trading the first move earned abnormal returns until the
result was published. The auction is electronic since 2015 (LBMA Gold Price,
10:30 and 15:00 London; silver 12:00) but it still concentrates the day's
physical order flow at one minute.

RULE. `lead` minutes after the auction starts, go with the move made since it
started, if that move is at least `thr` x the average daily range.

IMPROVEMENT. The paper's trade ends when the fixing is published (minutes);
here the hold is 30 or 60 minutes, the time the hedging of an auction
imbalance takes, and small first moves are skipped (`thr`). 1m-15m bars only:
on a coarser bar the first minutes do not exist. Gold and silver.
"""
from __future__ import annotations

import datetime
import zoneinfo
import math

import numpy

from new_sandbox import cfd_symbol_window_tf as tf
from new_sandbox.cfd_context import (  # noqa: F401
    base,
    cached,
    creator_family,
)

NAN = float("nan")

class _Events:
    """`{bar: (side, stop distance, target)}` held as arrays; the engine only
    iterates the bars and calls `.get`. A dict of tuples is ~200 bytes a bar."""
    __slots__ = ("index", "side", "dist", "target")

    def __init__(self, index, side, dist, target=None):
        self.index, self.side, self.dist, self.target = index, side, dist, target

    def __iter__(self):
        return iter(self.index.tolist())

    def __len__(self):
        return len(self.index)

    def get(self, bar, default=None):
        k = int(numpy.searchsorted(self.index, bar))
        if k >= len(self.index) or self.index[k] != bar:
            return default
        target = self.target
        if isinstance(target, dict):
            target = {name: float(v[k]) for name, v in target.items()}
        elif target is not None:
            target = float(target[k])
        return int(self.side[k]), float(self.dist[k]), target


def _events(fire, side, dist, target=None):
    """Events on the bars where `fire` holds, the side is set and the stop
    distance is a positive number. `target` is a distance (or a dict of them)."""
    with numpy.errstate(invalid="ignore"):
        at = numpy.flatnonzero(fire & (side != 0) & (dist > 0) & numpy.isfinite(dist))
    if isinstance(target, dict):
        target = {name: v[at] for name, v in target.items()}
    elif target is not None:
        target = target[at]
    return _Events(at, side[at].astype(numpy.int8), dist[at].astype(float), target)

def _risk(ctx):
    """Average daily range per bar (the engine's risk unit), NaN where missing."""
    return cached(ctx, "s2_risk", lambda: numpy.array(
        [NAN if r is None else r for r in ctx["risk"]], dtype=float))

def _hold(minutes):
    """The engine's `time_N` exit for a hold of `minutes` at this bar size."""
    return f"time_{max(1, minutes // tf.BAR_MINUTES)}"

def _offset(zone, day):
    """UTC offset in seconds of `zone` at noon of epoch-day `day`."""
    d = datetime.datetime(1970, 1, 1) + datetime.timedelta(days=int(day), hours=12)
    return int(d.replace(tzinfo=zone).utcoffset().total_seconds())


def _local_minute(bars, ctx, zone_name):
    """Each bar's start as a minute of the day on `zone_name`'s clock. Bars
    carry New York wall clock plus the window's shift (`shift_hours`)."""
    def build():
        b = base(bars, ctx)
        ny = b["ts"] - b["shift"] * 3600
        days, inv = numpy.unique(ny // 86400, return_inverse=True)
        york, zone = zoneinfo.ZoneInfo("America/New_York"), zoneinfo.ZoneInfo(zone_name)
        utc = ny - numpy.array([_offset(york, d) for d in days], dtype=numpy.int64)[inv]
        days, inv = numpy.unique(utc // 86400, return_inverse=True)
        local = utc + numpy.array([_offset(zone, d) for d in days], dtype=numpy.int64)[inv]
        return (local // 60) % 1440
    return cached(ctx, ("s2_local_minute", zone_name), build)


AUCTIONS = {("xauusd", "am"): 10 * 60 + 30, ("xauusd", "pm"): 15 * 60, ("xagusd", "pm"): 12 * 60}


def gold_fix_momentum(bars, ctx, p):
    b, risk = base(bars, ctx), _risk(ctx)
    start = AUCTIONS.get((ctx["symbol"], p["session"]))
    side = numpy.zeros(b["n"], dtype=numpy.int64)
    if start is None or b["bar"] > 15 or p["lead"] % b["bar"]:
        return _events(side != 0, side, risk)
    london = _local_minute(bars, ctx, "Europe/London")
    k = p["lead"] // b["bar"]
    at = numpy.flatnonzero(london == start + p["lead"] - b["bar"])
    at = at[(at >= k - 1) & (london[at - (k - 1)] == start)]
    move = b["c"][at] - b["o"][at - (k - 1)]
    with numpy.errstate(invalid="ignore"):
        keep = numpy.abs(move) >= p["thr"] * risk[at]
    side[at[keep]] = numpy.sign(move[keep]).astype(numpy.int64)
    return _events(side != 0, side, 0.3 * risk)


GROUP = 'flow'
FAMILY = creator_family('gold_fix_momentum', gold_fix_momentum, (lambda g: {
        "session": ("am", "pm"), "lead": tuple(sorted({max(5, tf.BAR_MINUTES), 15})),
        "thr": (0.03, 0.06), "exit_mode": (_hold(30), _hold(60)),
        "last_entry_minute": (1440,)}))
FAMILY.symbols = ("xauusd", "xagusd")
