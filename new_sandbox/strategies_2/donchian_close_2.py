"""donchian_close_2: a close-only channel breakout, with the trend (group `improved`).

OLD STRATEGY. `nt_donchian_close` (second best of the old set on unseen data):
a close above the highest CLOSE of the last n bars is bought, below the lowest
is sold. Its channel was a bar count, so it meant 6 hours at 30m and 1 hour at
5m, and it traded both directions in every regime.

PAPER. Hurst, Ooi & Pedersen (2017), "A Century of Evidence on
Trend-Following Investing", JPM 44(1): breakouts earn their return in the
direction of the longer trend.

IMPROVEMENTS.
  entry   the channel is `span` MINUTES of closes at any bar size; `filter` =
          `trend` takes only breakouts on the side of the 20-session average
          close.
  stop    `stop_dr` x the daily range.
  exit    a 1-range trail, or hold to the close.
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

def _closes(bars, ctx):
    """`(starts, close, high, low)` per session."""
    def build():
        b = base(bars, ctx)
        starts = numpy.flatnonzero(b["first"])
        ends = numpy.append(starts[1:], b["n"])
        high = numpy.array([b["h"][s:e].max() for s, e in zip(starts.tolist(), ends.tolist())])
        low = numpy.array([b["l"][s:e].min() for s, e in zip(starts.tolist(), ends.tolist())])
        return starts, b["c"][ends - 1], high, low
    return cached(ctx, "s2_closes", build)


def _channel(bars, ctx, minutes):
    """Highest and lowest close of the `minutes` before each bar."""
    def build():
        b = base(bars, ctx)
        m = max(2, minutes // b["bar"])
        top, bottom = numpy.full(b["n"], NAN), numpy.full(b["n"], NAN)
        top[1:], bottom[1:] = _rollmax(b["c"], m)[:-1], _rollmin(b["c"], m)[:-1]
        return top, bottom
    return cached(ctx, ("s2_close_channel", minutes), build)


def _trend(bars, ctx):
    """Per bar: the mean close of the 20 sessions before its own."""
    def build():
        b = base(bars, ctx)
        starts, close, _, _ = _closes(bars, ctx)
        total = numpy.concatenate([[0.0], numpy.cumsum(close)])
        d = numpy.arange(len(close))
        mean = numpy.full(len(close), NAN)
        mean[20:] = (total[d[20:]] - total[d[20:] - 20]) / 20.0
        return mean[numpy.cumsum(b["first"]) - 1]
    return cached(ctx, "s2_trend20", build)


def donchian_close_2(bars, ctx, p):
    b, risk = base(bars, ctx), _risk(ctx)
    c = b["c"]
    top, bottom = _channel(bars, ctx, p["span"])
    with numpy.errstate(invalid="ignore"):
        side = numpy.where(c > top, 1, numpy.where(c < bottom, -1, 0))
        if p["filter"] == "trend":
            side = numpy.where(side * (c - _trend(bars, ctx)) > 0, side, 0)
    return _events(side != 0, side, p["stop_dr"] * risk)


GROUP = 'improved'
FAMILY = creator_family('donchian_close_2', donchian_close_2, (lambda g: {
        "span": (240, 480), "filter": ("none", "trend"), "stop_dr": (0.5, 1.0),
        "exit_mode": ("trail_1.0", "signal"), "last_entry_minute": g["last"][:1]}))
