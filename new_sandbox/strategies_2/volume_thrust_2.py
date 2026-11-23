"""volume_thrust_2: a heavy-volume bar that breaks the day's range (group `improved`).

OLD STRATEGIES. `volume_thrust` and `rvol`: a bar with a multiple of normal
volume and a real move is followed. Unseen gross +1.3 to +2.2 bp a trade.

PAPER. Gervais, Kaniel & Mingelgrin (2001), "The High-Volume Return Premium",
JF 56(3): unusually high volume is followed by returns in the direction of the
move; Zarattini, Barbon & Aziz (2024) use the same idea intraday (relative
volume picks the stocks "in play").

IMPROVEMENTS.
  entry   volume is measured against the SAME CLOCK SLOT over 20 sessions (the
          open is always busy; the old rolling average called every open a
          thrust), the bar must be wide and close near its end, and it must
          CLOSE BEYOND the day's range so far -- a thrust inside the range is
          noise.
  stop    `bar` = the middle of the thrust bar (the thrust is void if half of
          it is given back); `range` = half the daily range.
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

def _rel_volume(bars, ctx):
    """Each bar's volume over its own 20-session average for that clock slot;
    all ones where the table has no usable volume."""
    def build():
        v = base(bars, ctx)["v"]
        if float(numpy.std(v)) == 0.0:
            return numpy.ones(len(v))
        with numpy.errstate(invalid="ignore", divide="ignore"):
            return v / _slot_mean(v, bars, ctx)
    return cached(ctx, "s2_rel_volume", build)


def volume_thrust_2(bars, ctx, p):
    b, d, risk = base(bars, ctx), _day(bars, ctx), _risk(ctx)
    o, h, l, c = b["o"], b["h"], b["l"], b["c"]
    span = h - l
    usual = cached(ctx, "s2_usual_span", lambda: _slot_mean(span, bars, ctx))
    with numpy.errstate(invalid="ignore"):
        thrust = ((_rel_volume(bars, ctx) >= p["rv"]) & (span >= 1.5 * usual)
                  & (numpy.abs(c - o) >= 0.6 * span))
        side = numpy.where(c > d["prev_hi"], 1, numpy.where(c < d["prev_lo"], -1, 0))
        side = numpy.where(side * (c - o) > 0, side, 0)
        if p["stop"] == "bar":
            dist = numpy.maximum(numpy.abs(c - (h + l) / 2.0), 0.15 * risk)
        else:
            dist = 0.5 * risk
    return _events(thrust, side, dist)


GROUP = 'improved'
FAMILY = creator_family('volume_thrust_2', volume_thrust_2, (lambda g: {
        "rv": (1.5, 2.5), "stop": ("bar", "range"),
        "exit_mode": ("trail_1.0", "signal"), "last_entry_minute": g["last"][:1]}))
