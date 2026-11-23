"""round_number: clustered orders at round prices (group `flow`).

PAPERS. Osler (2003), "Currency Orders and Exchange Rate Dynamics: An
Explanation for the Predictive Success of Technical Analysis", Journal of
Finance 58(5): in a bank's order book, take-profit orders cluster AT round
numbers and stop-loss orders just BEYOND them. So a price tends to reverse at
a round number, and to accelerate once it has crossed one (the stops fire in a
cascade). Aggarwal & Lucey (2007), "Psychological Barriers in Gold Prices?",
RFE 16(2): the same barriers in gold. Osler (2005), "Stop-Loss Orders and
Price Cascades in Currency Markets", JIMF.

RULE. The round unit is 1, 2.5 or 5 x a power of ten, the one nearest to
`scale` x the average daily range (so a level comes up about once a day or
once every two days, on any instrument).
  `bounce`   a bar that reaches a level and closes back off it is faded
             (take-profit clustering); stop a fifth of a range beyond the level.
  `cascade`  a close through a level is followed (stop-loss cascade); stop a
             seventh of a range back across the level.

IMPROVEMENT over the papers' statistics: each mode gets the stop its own
mechanism implies -- right behind the level -- so the risk is small against a
target of twice it (or a 1-range trail).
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


def _unit(size):
    """The round unit (1, 2.5 or 5 x a power of ten) nearest each `size`."""
    with numpy.errstate(invalid="ignore", divide="ignore"):
        power = 10.0 ** numpy.floor(numpy.log10(size))
        m = size / power
        return numpy.select([m < 1.58, m < 3.54, m < 7.07], [1.0, 2.5, 5.0], 10.0) * power


def round_number(bars, ctx, p):
    b, risk = base(bars, ctx), _risk(ctx)
    o, h, l, c = b["o"], b["h"], b["l"], b["c"]
    step = _unit(p["scale"] * risk)
    prev = numpy.full(b["n"], NAN)
    prev[1:] = c[:-1]
    prev[b["first"]] = NAN
    with numpy.errstate(invalid="ignore", divide="ignore"):
        cell, was = numpy.floor(c / step), numpy.floor(prev / step)
        if p["mode"] == "cascade":
            up = (cell > was) & (c > prev)
            down = (cell < was) & (c < prev)
            level = numpy.where(up, cell * step, (cell + 1.0) * step)
            away = numpy.abs(c - level)
            side = numpy.where(up, 1, numpy.where(down, -1, 0))
            fire = (up | down) & (away >= 0.05 * risk)
            dist = away + 0.15 * risk
        else:
            above, below = (was + 1.0) * step, was * step
            top = (h >= above - 0.02 * risk) & (c <= above - 0.1 * risk) & (c < o)
            bottom = (l <= below + 0.02 * risk) & (c >= below + 0.1 * risk) & (c > o)
            side = numpy.where(top, -1, numpy.where(bottom, 1, 0))
            fire = top | bottom
            dist = numpy.where(top, above - c, c - below) + 0.2 * risk
    return _events(fire, side, dist)


GROUP = 'flow'
FAMILY = creator_family('round_number', round_number, (lambda g: {
        "mode": ("bounce", "cascade"), "scale": (1.0, 2.0),
        "exit_mode": ("rr_2", "trail_1.0"), "last_entry_minute": g["last"][:1]}))
