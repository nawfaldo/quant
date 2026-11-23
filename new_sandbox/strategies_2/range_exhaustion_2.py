"""range_exhaustion_2: fade the bar that ends an overextended day (group `improved`).

OLD STRATEGIES. `climax` and `key_reversal`: a wide bar at a new extreme that
closes against its own direction is faded. Both used the shared stop and exit
and lost their small gross edge to cost.

PAPER. Grant, Wolf & Yu (2005), "Intraday Price Reversals in the US Stock
Index Futures Market: A 15-Year Study", JBF 29(5): large intraday moves are
followed by significant reversals.

IMPROVEMENTS.
  entry   only when the DAY is already stretched (range >= `expansion` x the
          average daily range) and the bar that makes the new extreme gives
          back at least `reject` of its own range and closes against the move.
  stop    just beyond the extreme the bar made (a tenth of the daily range
          past it): if that prints again the read was wrong.
  exit    `level` = the session VWAP (where a stretched day returns to),
          or twice the risk.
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


def range_exhaustion_2(bars, ctx, p):
    b, d, risk = base(bars, ctx), _day(bars, ctx), _risk(ctx)
    o, h, l, c = b["o"], b["h"], b["l"], b["c"]
    span, bar = d["run_hi"] - d["run_lo"], h - l
    vwap = _vwap(bars, ctx)
    with numpy.errstate(invalid="ignore"):
        stretched = span >= p["expansion"] * risk
        top = (h >= d["run_hi"]) & (c <= h - p["reject"] * bar) & (c < o)
        bottom = (l <= d["run_lo"]) & (c >= l + p["reject"] * bar) & (c > o)
        side = numpy.where(top, -1, numpy.where(bottom, 1, 0))
        dist = numpy.where(top, h - c, c - l) + 0.1 * risk
        target = numpy.where(side * (vwap - c) > 0, side * (vwap - c), NAN)
    return _events(stretched & (bar > 0), side, dist, target)


GROUP = 'improved'
FAMILY = creator_family('range_exhaustion_2', range_exhaustion_2, (lambda g: {
        "expansion": (0.75, 1.0, 1.5), "reject": (0.4, 0.6),
        "exit_mode": ("level", "rr_2"), "last_entry_minute": g["last"][:1]}))
