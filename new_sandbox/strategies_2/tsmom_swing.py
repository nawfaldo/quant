"""tsmom_swing: time-series momentum held for days (group `swing`).

PAPERS. Moskowitz, Ooi & Pedersen (2012), "Time Series Momentum", JFE (SSRN
2089463): the sign of an instrument's own past 1-12 month return predicts its
next month, on all 58 futures tested; positions are scaled to constant
volatility. Moreira & Muir (2017), "Volatility-Managed Portfolios", JF: cut
size when recent volatility is high.

RULE. At a session's first bar, go with the sign of the last `look` sessions'
return and hold `days_N` sessions; a new position is opened when the last one
ends. Held through the close (swap is charged, drawdown is marked every bar).

WHY THIS ONE HOLDS. `tsmom_session` (the same signal, flat every close) pays
the spread every day for a one-day slice of a month-long effect. Three to five
days per round trip divides that cost by three to five.

IMPROVEMENT. `vol` is the sizing: `slow` = stop and size from the 14-day
range (the paper's constant-volatility position); `fast` widens the stop --
and so shrinks the position -- when the last three days ranged more than the
last fourteen (volatility-managed).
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


def tsmom_swing(bars, ctx, p):
    b, risk = base(bars, ctx), _risk(ctx)
    starts, close, _, _ = _closes(bars, ctx)
    look = p["look"]
    side = numpy.zeros(b["n"], dtype=numpy.int64)
    dist = p["stop_dr"] * risk
    d = numpy.arange(look + 1, len(starts))
    with numpy.errstate(invalid="ignore"):
        side[starts[d]] = numpy.sign(close[d - 1] - close[d - 1 - look]).astype(numpy.int64)
    if p["vol"] == "fast":
        dist = dist * _fast_ratio(bars, ctx)[numpy.cumsum(b["first"]) - 1]
    return _events(b["first"], side, dist)


GROUP = 'swing'
FAMILY = creator_family('tsmom_swing', tsmom_swing, (lambda g: {
        "look": (21, 63, 252), "vol": ("slow", "fast"), "stop_dr": (1.0, 2.0),
        "exit_mode": ("days_3", "days_5"), "last_entry_minute": (1440,)}),
                        hold="multiday")
