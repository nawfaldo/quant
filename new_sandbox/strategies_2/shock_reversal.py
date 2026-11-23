"""shock_reversal: fade a bar far larger than its time of day warrants, when no
release explains it (group `reversal`).

PAPERS. Zawadowski, Andor & Kertesz (2006), "Short-Term Market Reaction after
Extreme Price Changes of Liquid Stocks", Quantitative Finance 6(4): extreme
intraday moves are followed by a significant reversal within the hour,
tradeable after the spread on the most liquid names. Grant, Wolf & Yu (2005),
JBF: the same on index futures. A move with no news is liquidity demand, and
liquidity demand is paid back.

RULE. A bar whose open-to-close move is at least `jump` x the average absolute
move of that clock slot over 20 sessions, and at least a fifth of the daily
range, is faded at the next open.

IMPROVEMENTS.
  entry   bars holding or just after 08:30, 10:00 or 14:00 New York are
          skipped -- that is `news_drift`'s trade, in the opposite direction.
  stop    `bar` = a tenth of the daily range beyond the shock bar's extreme;
          `range` = half the daily range.
  exit    `level` = half the shock bar retraced (the papers' typical
          reversal), or 60 minutes.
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

def _hold(minutes):
    """The engine's `time_N` exit for a hold of `minutes` at this bar size."""
    return f"time_{max(1, minutes // tf.BAR_MINUTES)}"


RELEASES = (8 * 60 + 30, 10 * 60, 14 * 60)             # New York


def shock_reversal(bars, ctx, p):
    b, d, risk = base(bars, ctx), _day(bars, ctx), _risk(ctx)
    o, h, l, c = b["o"], b["h"], b["l"], b["c"]
    move = c - o
    usual = cached(ctx, "s2_usual_move", lambda: _slot_mean(numpy.abs(move), bars, ctx))
    ny = d["ny"]
    news = numpy.zeros(b["n"], dtype=bool)
    for minute in RELEASES:
        news |= (ny + b["bar"] > minute) & (ny < minute + 30)
    with numpy.errstate(invalid="ignore"):
        fire = ~news & (numpy.abs(move) >= p["jump"] * usual) & (numpy.abs(move) >= 0.2 * risk)
        side = -numpy.sign(move).astype(numpy.int64)
        if p["stop"] == "bar":
            dist = numpy.where(side == -1, h - c, c - l) + 0.1 * risk
        else:
            dist = 0.5 * risk
    return _events(fire, side, dist, numpy.abs(move) / 2.0)


GROUP = 'reversal'
FAMILY = creator_family('shock_reversal', shock_reversal, (lambda g: {
        "jump": (2.5, 3.5), "stop": ("bar", "range"),
        "exit_mode": ("level", _hold(60)), "last_entry_minute": g["last"][:1]}))
