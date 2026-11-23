"""range_expansion_2: a trend day, joined once it has shown itself (group `improved`).

OLD STRATEGY. `range_expansion` -- the best of the original 98 on unseen data
(+3.0 bp a trade gross in 2025, +1.4 in 2026): once the session's range reaches
a multiple of the average daily range, trade the side of the open the price is
on. Its stop and exit were the shared ones (0.4-0.7 of the daily range, a
1.5-range trail), and a gross edge that size did not cover its cost.

PAPER. The day-type idea is the same one behind Zarattini, Aziz & Barbon
(2024): a day that has left its usual noise range tends to keep going.

IMPROVEMENTS.
  entry   the close must sit in the top (or bottom) `loc` of the day's range --
          a one-way day -- not merely on one side of the open; and not before
          the first hour is done.
  stop    `mid` = the day's midpoint: a trend day that gives back half its
          range is over. It is a wide stop, so the position is small and the
          spread is a small part of the risk. `range` = half the daily range.
  exit    hold to the close, or a 1-range trail.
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

def _day(bars, ctx):
    """Session bookkeeping. Per session: `starts`, `ends`, open/high/low/close
    (`d_*`). Per bar: `idx` (session ordinal), the prior session's high, low and
    close (`pdh`, `pdl`, `pdc`), today's `open`, the day's range through the bar
    (`run_hi`, `run_lo`) and before it (`prev_hi`, `prev_lo`), and the real New
    York minute `ny`."""
    def build():
        b = base(bars, ctx)
        n, h, l, c, o = b["n"], b["h"], b["l"], b["c"], b["o"]
        starts = numpy.flatnonzero(b["first"])
        ends = numpy.append(starts[1:], n)
        idx = numpy.cumsum(b["first"]) - 1
        run_hi, run_lo = numpy.empty(n), numpy.empty(n)
        for s, e in zip(starts.tolist(), ends.tolist()):
            run_hi[s:e] = numpy.maximum.accumulate(h[s:e])
            run_lo[s:e] = numpy.minimum.accumulate(l[s:e])
        d_high, d_low = run_hi[ends - 1], run_lo[ends - 1]
        d_open, d_close = o[starts], c[ends - 1]
        prev_hi, prev_lo = numpy.full(n, NAN), numpy.full(n, NAN)
        later = ~b["first"]
        prev_hi[later], prev_lo[later] = run_hi[numpy.flatnonzero(later) - 1], run_lo[numpy.flatnonzero(later) - 1]

        def lag(per_day, k=1):
            out = numpy.full(n, NAN)
            ok = idx >= k
            out[ok] = per_day[idx[ok] - k]
            return out
        return {"idx": idx, "starts": starts, "ends": ends, "d_open": d_open, "d_high": d_high,
                "d_low": d_low, "d_close": d_close, "pdh": lag(d_high), "pdl": lag(d_low),
                "pdc": lag(d_close), "open": d_open[idx], "run_hi": run_hi, "run_lo": run_lo,
                "prev_hi": prev_hi, "prev_lo": prev_lo, "lag": lag,
                "ny": ((b["ts"] - b["shift"] * 3600) // 60) % 1440}
    return cached(ctx, "s2_day", build)


def range_expansion_2(bars, ctx, p):
    b, d, risk = base(bars, ctx), _day(bars, ctx), _risk(ctx)
    c = b["c"]
    span = d["run_hi"] - d["run_lo"]
    with numpy.errstate(invalid="ignore", divide="ignore"):
        loc = (c - d["run_lo"]) / span
        side = numpy.where(loc >= p["loc"], 1, numpy.where(loc <= 1.0 - p["loc"], -1, 0))
        fire = (span >= p["expansion"] * risk) & (b["since"] + b["bar"] >= 60)
        if p["stop"] == "mid":
            dist = numpy.maximum(numpy.abs(c - (d["run_hi"] + d["run_lo"]) / 2.0), 0.2 * risk)
        else:
            dist = 0.5 * risk
    return _events(fire, side, dist)


GROUP = 'improved'
FAMILY = creator_family('range_expansion_2', range_expansion_2, (lambda g: {
        "expansion": (0.75, 1.0, 1.25), "loc": (0.75, 0.9), "stop": ("mid", "range"),
        "exit_mode": ("signal", "trail_1.0"), "last_entry_minute": g["last"][:1]}))
