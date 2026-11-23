"""donchian_swing_2: a multi-day channel breakout, held for days (group `swing`).

OLD STRATEGIES. `nt_donchian_close`, `gated_donchian`, `swing_break`: channel
breakouts flattened at the close. A breakout of a 20-day range is a multi-day
event; cut off at the close it keeps a few hours of it.

PAPERS. Hurst, Ooi & Pedersen (2017), "A Century of Evidence on
Trend-Following Investing", JPM; Clare, Seaton, Smith & Thomas (2016), "The
Trend is Our Friend", JAM: channel breakouts and momentum are the same trade,
and it is a holding strategy.

RULE. The channel is the highest and lowest session CLOSE of the last `span`
sessions. A bar that closes beyond it opens a position in that direction.

IMPROVEMENTS.
  hold    through the close (swap charged, drawdown marked every bar).
  exit    `days_3` / `days_5`, or `trail_2.0` -- a two-daily-range
          chandelier that lets a trend run for weeks.
  size    `vol` as in `tsmom_swing`: `fast` shrinks the position after wild
          days. The stop is `stop_dr` x the daily range.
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

def _fast_ratio(bars, ctx):
    """Per session: the mean range of the 3 sessions before it over the mean of
    the 14 before it, held to 0.7-1.6 -- above 1 after wild days."""
    def build():
        _, _, high, low = _closes(bars, ctx)
        span = high - low
        total = numpy.concatenate([[0.0], numpy.cumsum(span)])
        d = numpy.arange(len(span))
        out = numpy.ones(len(span))
        ok = d >= 14
        fast = (total[d[ok]] - total[d[ok] - 3]) / 3.0
        slow = (total[d[ok]] - total[d[ok] - 14]) / 14.0
        with numpy.errstate(invalid="ignore", divide="ignore"):
            out[ok] = numpy.clip(numpy.where(slow > 0, fast / slow, 1.0), 0.7, 1.6)
        return out
    return cached(ctx, "s2_fast_ratio", build)


def donchian_swing_2(bars, ctx, p):
    b, risk = base(bars, ctx), _risk(ctx)
    _, close, _, _ = _closes(bars, ctx)
    span, n = p["span"], len(close)
    top, bottom = numpy.full(n, NAN), numpy.full(n, NAN)
    for d in range(span, n):                  # sessions are few; a plain loop is fine
        top[d], bottom[d] = close[d - span:d].max(), close[d - span:d].min()
    idx = numpy.cumsum(b["first"]) - 1
    c = b["c"]
    with numpy.errstate(invalid="ignore"):
        side = numpy.where(c > top[idx], 1, numpy.where(c < bottom[idx], -1, 0))
    dist = p["stop_dr"] * risk
    if p["vol"] == "fast":
        dist = dist * _fast_ratio(bars, ctx)[idx]
    return _events(side != 0, side, dist)


GROUP = 'swing'
FAMILY = creator_family('donchian_swing_2', donchian_swing_2, (lambda g: {
        "span": (10, 20, 55), "vol": ("slow", "fast"), "stop_dr": (1.0, 2.0),
        "exit_mode": ("days_3", "days_5", "trail_2.0"), "last_entry_minute": (1440,)}),
                        hold="multiday")
