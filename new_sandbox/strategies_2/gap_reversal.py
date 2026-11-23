"""gap_reversal: a large opening gap, faded once the first bar fails (group `reversal`).

PAPERS. Fung, Mok & Lam (2000), "Intraday Price Reversals for Index Futures in
the US and Hong Kong", JBF 24(7); Grant, Wolf & Yu (2005), "Intraday Price
Reversals in the US Stock Index Futures Market: A 15-Year Study", JBF 29(5):
after a large opening gap the price reverses during the day, the more so the
larger the gap -- an overreaction at the open.

RULE. The gap is today's session open against the prior session's close, at
least `gap` x the average daily range.

IMPROVEMENTS.
  entry   `fade`: only if the FIRST BAR closes back toward the fill (the open
          drive failed); `go` is the opposite read -- the first bar extends
          the gap -- kept as the control the papers imply (a gap that holds
          its first bar is a trend day, not an overreaction).
  stop    a tenth of the daily range beyond the first bar's extreme.
  exit    `level` = the full fill (the prior close; for `go`, one gap further),
          `level_half` = half of it.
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


def gap_reversal(bars, ctx, p):
    b, d, risk = base(bars, ctx), _day(bars, ctx), _risk(ctx)
    o, h, l, c = b["o"], b["h"], b["l"], b["c"]
    gap = d["open"] - d["pdc"]
    with numpy.errstate(invalid="ignore"):
        big = b["first"] & (numpy.abs(gap) >= p["gap"] * risk)
        up = gap > 0
        if p["direction"] == "fade":
            side = numpy.where(up & (c < o), -1, numpy.where(~up & (c > o), 1, 0))
            far = side * (d["pdc"] - c)
        else:
            side = numpy.where(up & (c > o), 1, numpy.where(~up & (c < o), -1, 0))
            far = numpy.abs(gap)
        dist = numpy.maximum(numpy.where(side == -1, h - c, c - l) + 0.1 * risk, 0.15 * risk)
        far = numpy.where(far > 0, far, NAN)
    return _events(big, side, dist, {"far": far, "half": far / 2.0})


GROUP = 'reversal'
FAMILY = creator_family('gap_reversal', gap_reversal, (lambda g: {
        "direction": ("fade", "go"), "gap": (0.3, 0.6),
        "exit_mode": ("level", "level_half"), "last_entry_minute": (1440,)}))
