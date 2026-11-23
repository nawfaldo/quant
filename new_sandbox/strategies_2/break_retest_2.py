"""break_retest_2: buy the first pullback to a level that broke (group `improved`).

OLD STRATEGIES. `break_retest`, `pdr` and `gated_orb`: a breakout of
yesterday's range or of the opening range. Entered on the breakout bar they
pay the worst price of the move and need a stop a long way off.

IMPROVEMENTS.
  entry   the level (`pdr` = yesterday's high/low, `or` = today's first-hour
          range) must first be broken on a close; the trade is the first bar
          after that which dips back to within `tol` daily ranges of the level
          and closes beyond it again, in the breakout's direction.
  stop    a tenth of the daily range under that bar's low (above its high for
          a short): close to the entry, because the level is right there.
  exit    two or three times the risk, or a 1-range trail.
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

def _before(flag, bars, ctx):
    """Per bar: how many EARLIER bars of the same session had `flag` set."""
    b = base(bars, ctx)
    total = numpy.cumsum(flag)
    start = b["dstart"]
    return total - flag - numpy.where(start > 0, total[start - 1], 0)

def _day_extreme(mask, values, idx, days, highest):
    """Per session: the highest (or lowest) of `values` over the bars in
    `mask`; NaN for a session with none."""
    out = numpy.full(days, -numpy.inf if highest else numpy.inf)
    (numpy.maximum if highest else numpy.minimum).at(out, idx[mask], values[mask])
    out[~numpy.isfinite(out)] = NAN
    return out


def _levels(bars, ctx, kind):
    """`(top, bottom)` per bar: yesterday's range, or today's first hour (known
    once that hour is over)."""
    b, d = base(bars, ctx), _day(bars, ctx)
    if kind == "pdr":
        return d["pdh"], d["pdl"]

    def build():
        early = b["since"] + b["bar"] <= 60
        days = len(d["starts"])
        top = _day_extreme(early, b["h"], d["idx"], days, True)[d["idx"]]
        bottom = _day_extreme(early, b["l"], d["idx"], days, False)[d["idx"]]
        top[early], bottom[early] = NAN, NAN
        return top, bottom
    return cached(ctx, "s2_first_hour", build)


def break_retest_2(bars, ctx, p):
    b, risk = base(bars, ctx), _risk(ctx)
    o, h, l, c = b["o"], b["h"], b["l"], b["c"]
    top, bottom = _levels(bars, ctx, p["level"])
    with numpy.errstate(invalid="ignore"):
        broke_up = _before(c > top + 0.05 * risk, bars, ctx) > 0
        broke_down = _before(c < bottom - 0.05 * risk, bars, ctx) > 0
        long = broke_up & (l <= top + p["tol"] * risk) & (c > top) & (c > o)
        short = broke_down & (h >= bottom - p["tol"] * risk) & (c < bottom) & (c < o)
        side = numpy.where(long, 1, numpy.where(short, -1, 0))
        dist = numpy.maximum(numpy.where(long, c - l, h - c) + 0.1 * risk, 0.15 * risk)
    return _events(long | short, side, dist)


GROUP = 'improved'
FAMILY = creator_family('break_retest_2', break_retest_2, (lambda g: {
        "level": ("pdr", "or"), "tol": (0.05, 0.15),
        "exit_mode": ("rr_2", "rr_3", "trail_1.0"), "last_entry_minute": g["last"][:1]}))
