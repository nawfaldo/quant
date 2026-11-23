"""vwap_pullback: the first pullback to the VWAP on a trending day (group
`intraday_momentum`).

PAPER. Zarattini & Aziz (2023), "Volume Weighted Average Price (VWAP) The Holy
Grail for Day Trading Systems", SSRN 4631351: long above the session VWAP,
short below.

IMPROVEMENT (the entry). `vwap_trend` buys as the price LEAVES the VWAP -- the
worst price of the move, with a stop a long way back. This waits: the day must
first have traded at least `reach` daily ranges away from the VWAP (the trend
exists), then come back to touch it and close on the trend's side again with a
bar in the trend's direction. The entry is at the VWAP instead of far from it.
  stop    a tenth of the daily range beyond the pullback bar's extreme -- the
          other side of the VWAP, where the day's average buyer is losing.
  exit    twice the risk, a 1-range trail, or the close.
"""
from __future__ import annotations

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

def _before(flag, bars, ctx):
    """Per bar: how many EARLIER bars of the same session had `flag` set."""
    b = base(bars, ctx)
    total = numpy.cumsum(flag)
    start = b["dstart"]
    return total - flag - numpy.where(start > 0, total[start - 1], 0)

def _vwap(bars, ctx):
    """Session VWAP through each bar (typical price, the table's volume)."""
    def build():
        b = base(bars, ctx)
        typical = (b["h"] + b["l"] + b["c"]) / 3.0
        pv, vv = numpy.cumsum(typical * b["v"]), numpy.cumsum(b["v"])
        start = b["dstart"]
        pv0 = numpy.where(start > 0, pv[start - 1], 0.0)
        vv0 = numpy.where(start > 0, vv[start - 1], 0.0)
        return (pv - pv0) / (vv - vv0)
    return cached(ctx, "s2_vwap_line", build)


def vwap_pullback(bars, ctx, p):
    b, risk = base(bars, ctx), _risk(ctx)
    o, h, l, c = b["o"], b["h"], b["l"], b["c"]
    vwap = _vwap(bars, ctx)
    with numpy.errstate(invalid="ignore"):
        was_up = _before(c - vwap >= p["reach"] * risk, bars, ctx) > 0
        was_down = _before(vwap - c >= p["reach"] * risk, bars, ctx) > 0
        long = was_up & (l <= vwap + 0.05 * risk) & (c > vwap) & (c > o)
        short = was_down & (h >= vwap - 0.05 * risk) & (c < vwap) & (c < o)
        side = numpy.where(long, 1, numpy.where(short, -1, 0))
        dist = numpy.maximum(numpy.where(long, c - l, h - c) + 0.1 * risk, 0.15 * risk)
    return _events(long | short, side, dist)


GROUP = 'intraday_momentum'
FAMILY = creator_family('vwap_pullback', vwap_pullback, (lambda g: {
        "reach": (0.2, 0.4), "exit_mode": ("rr_2", "trail_1.0", "signal"),
        "last_entry_minute": g["last"][:1]}))
