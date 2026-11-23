"""volatility_breakout_2: Williams' breakout, taken after a quiet day (group `improved`).

OLD STRATEGY. `volatility_breakout`: a close beyond the open by a fraction of
yesterday's range is followed (or faded). Unseen: +0.5 / +1.8 bp a trade gross.

BOOK. Crabel (1990), "Day Trading with Short Term Price Patterns and Opening
Range Breakout": the breakout from the open pays after range CONTRACTION --
the narrowest day of the last four (NR4), or an inside day -- because a quiet
day is followed by an expansion day.

IMPROVEMENTS.
  entry   `filter`: `nr4` = yesterday had the smallest range of the last four
          sessions, `inside` = yesterday sat inside the day before, `none` =
          the old rule. Follow only (the old fade side is dropped).
  stop    `open` = back at today's open, where the breakout started (wide,
          structural); `range` = half the daily range.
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


def volatility_breakout_2(bars, ctx, p):
    b, d, risk = base(bars, ctx), _day(bars, ctx), _risk(ctx)
    c, lag = b["c"], d["lag"]
    span = d["d_high"] - d["d_low"]
    prior = lag(span)
    if p["filter"] == "nr4":
        quiet = (prior <= lag(span, 2)) & (prior <= lag(span, 3)) & (prior <= lag(span, 4))
    elif p["filter"] == "inside":
        quiet = (d["pdh"] <= lag(d["d_high"], 2)) & (d["pdl"] >= lag(d["d_low"], 2))
    else:
        quiet = numpy.isfinite(prior)
    edge = p["fraction"] * prior
    with numpy.errstate(invalid="ignore"):
        side = numpy.where(c > d["open"] + edge, 1, numpy.where(c < d["open"] - edge, -1, 0))
        if p["stop"] == "open":
            dist = numpy.maximum(numpy.abs(c - d["open"]), 0.25 * risk)
        else:
            dist = 0.5 * risk
    return _events(quiet & (prior > 0), side, dist)


GROUP = 'improved'
FAMILY = creator_family('volatility_breakout_2', volatility_breakout_2, (lambda g: {
        "fraction": (0.3, 0.5, 0.8), "filter": ("none", "nr4", "inside"),
        "stop": ("open", "range"), "exit_mode": ("signal", "trail_1.0"),
        "last_entry_minute": g["last"][:1]}))
