"""squeeze_2: the break of an unusually tight range (group `improved`).

OLD STRATEGY. `squeeze`: while the Bollinger band width is at a multi-session
low, trade the side of the mean the price is on. It entered INSIDE the squeeze,
before anything had happened; 6% of its cells were profitable in 2025.

PAPER / BOOK. Volatility clusters and mean-reverts (Engle 1982; Bollerslev
1986), so a compressed range is followed by expansion; Bollinger (2001),
"Bollinger on Bollinger Bands", trades the break of the squeeze, not the
squeeze itself.

IMPROVEMENTS.
  entry   the box is the high-low range of the last `box` minutes; it is tight
          when its width is under `tight` x its own 20-session average for
          that time of day. Enter on the first CLOSE outside a tight box.
  stop    `box` = the far side of the box, `mid` = its middle: the squeeze
          sets the risk, so a tight box gives a large position.
  exit    twice the risk, or a 1-range trail.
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

def _rollmax(x, n):
    """Max of the `n` values ending at each index (NaN for the first n - 1)."""
    n, size = int(n), len(x)
    out = numpy.full(size, NAN)
    if n <= 1:
        return numpy.asarray(x, dtype=float).copy()
    if size < n:
        return out
    k, m = 1, numpy.asarray(x, dtype=float)
    while k * 2 <= n:                        # m[i] = max of x[i : i + k]
        m = numpy.maximum(m[:-k], m[k:])
        k *= 2
    out[n - 1:] = numpy.maximum(m[:size - n + 1], m[n - k:n - k + size - n + 1])
    return out


def _rollmin(x, n):
    return -_rollmax(-numpy.asarray(x, dtype=float), n)

def _slot_mean(values, bars, ctx, sessions=20):
    """Per bar: the mean of `values` at the same clock slot over the previous
    `sessions` sessions (NaN until half of them exist)."""
    b = base(bars, ctx)
    idx = numpy.cumsum(b["first"]) - 1
    slot = (b["since"] // b["bar"]).astype(numpy.int64)
    days, slots = int(idx[-1]) + 1, int(slot.max()) + 1
    grid = numpy.full((days, slots), NAN)
    grid[idx, slot] = values
    ok = numpy.isfinite(grid)
    zero = numpy.zeros((1, slots))
    total = numpy.vstack([zero, numpy.cumsum(numpy.where(ok, grid, 0.0), axis=0)])
    count = numpy.vstack([zero, numpy.cumsum(ok, axis=0)])
    d = numpy.arange(days)
    lo = numpy.maximum(d - sessions, 0)
    have = count[d] - count[lo]
    with numpy.errstate(invalid="ignore", divide="ignore"):
        mean = (total[d] - total[lo]) / have
    mean[have < sessions // 2] = NAN
    return mean[idx, slot]


def _box(bars, ctx, minutes):
    """`(high, low, tight ratio)` of the box ending at each bar."""
    def build():
        b = base(bars, ctx)
        m = max(2, minutes // b["bar"])
        high, low = _rollmax(b["h"], m), _rollmin(b["l"], m)
        whole = b["pos"] >= m - 1                      # the box sits inside the session
        width = numpy.where(whole, high - low, NAN)
        with numpy.errstate(invalid="ignore", divide="ignore"):
            ratio = width / _slot_mean(width, bars, ctx)
        return high, low, ratio
    return cached(ctx, ("s2_box", minutes), build)


def squeeze_2(bars, ctx, p):
    b, risk = base(bars, ctx), _risk(ctx)
    c = b["c"]
    high, low, ratio = _box(bars, ctx, p["box"])
    was = numpy.full(b["n"], False)
    top, bottom = numpy.full(b["n"], NAN), numpy.full(b["n"], NAN)
    later = ~b["first"]
    with numpy.errstate(invalid="ignore"):
        was[1:] = (ratio[:-1] <= p["tight"]) & later[1:]
    top[1:], bottom[1:] = high[:-1], low[:-1]
    with numpy.errstate(invalid="ignore"):
        side = numpy.where(c > top, 1, numpy.where(c < bottom, -1, 0))
        far = numpy.where(side == 1, c - bottom, top - c)
        dist = numpy.maximum(far if p["stop"] == "box" else far - (top - bottom) / 2.0, 0.15 * risk)
    return _events(was, side, dist)


GROUP = 'improved'
FAMILY = creator_family('squeeze_2', squeeze_2, (lambda g: {
        "box": (120, 240), "tight": (0.6, 0.8), "stop": ("box", "mid"),
        "exit_mode": ("rr_2", "trail_1.0"), "last_entry_minute": g["last"][:1]}))
