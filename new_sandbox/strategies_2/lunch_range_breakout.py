"""lunch_range_breakout: the afternoon break of the midday range (group
`intraday_momentum`).

PAPERS. Admati & Pfleiderer (1988), "A Theory of Intraday Patterns: Volume and
Price Variability", RFS 1(1), and Jain & Joh (1988), JFQA: volume and
volatility are U-shaped over the US session -- trading concentrates at the
open and the close and dries up at midday. Baltussen et al. (2021), JFE: the
afternoon then trends into the close as hedgers rebalance. The quiet midday
range is the base that afternoon flow breaks out of.

RULE. The lunch range is the high and low from 11:30 to 13:30 New York. From
13:30 to 15:00, a close beyond it opens a position that way.

IMPROVEMENTS.
  entry   `tight`: the lunch range must be no wider than this multiple of its
          own 20-day average (a real lull, not a trending midday).
  stop    `mid` = the middle of the lunch range, `far` = its other side.
  exit    the cash close, or a 1-range trail.
US indices.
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

def _day_extreme(mask, values, idx, days, highest):
    """Per session: the highest (or lowest) of `values` over the bars in
    `mask`; NaN for a session with none."""
    out = numpy.full(days, -numpy.inf if highest else numpy.inf)
    (numpy.maximum if highest else numpy.minimum).at(out, idx[mask], values[mask])
    out[~numpy.isfinite(out)] = NAN
    return out


def _lunch(bars, ctx):
    """Per bar: the high, the low and the relative width of today's 11:30-13:30
    New York range."""
    def build():
        b, d = base(bars, ctx), _day(bars, ctx)
        ny, idx, days = d["ny"], d["idx"], len(d["starts"])
        inside = (ny >= 11 * 60 + 30) & (ny + b["bar"] <= 13 * 60 + 30)
        high = _day_extreme(inside, b["h"], idx, days, True)
        low = _day_extreme(inside, b["l"], idx, days, False)
        width = high - low
        ok = numpy.isfinite(width)
        total = numpy.concatenate([[0.0], numpy.cumsum(numpy.where(ok, width, 0.0))])
        count = numpy.concatenate([[0.0], numpy.cumsum(ok)])
        k = numpy.arange(days)
        lo = numpy.maximum(k - 20, 0)
        with numpy.errstate(invalid="ignore", divide="ignore"):
            usual = (total[k] - total[lo]) / (count[k] - count[lo])
            usual[count[k] - count[lo] < 10] = NAN
            return high[idx], low[idx], (width / usual)[idx]
    return cached(ctx, "s2_lunch", build)


def lunch_range_breakout(bars, ctx, p):
    b, d, risk = base(bars, ctx), _day(bars, ctx), _risk(ctx)
    c = b["c"]
    high, low, ratio = _lunch(bars, ctx)
    with numpy.errstate(invalid="ignore"):
        fire = (d["ny"] >= 13 * 60 + 30) & (d["ny"] < 15 * 60) & (ratio <= p["tight"])
        side = numpy.where(c > high, 1, numpy.where(c < low, -1, 0))
        far = numpy.where(side == 1, c - low, high - c)
        dist = numpy.maximum(far if p["stop"] == "far" else far - (high - low) / 2.0, 0.15 * risk)
    return _events(fire, side, dist)


GROUP = 'intraday_momentum'
FAMILY = creator_family('lunch_range_breakout', lunch_range_breakout, (lambda g: {
        "tight": (0.8, 1.2), "stop": ("mid", "far"),
        "exit_mode": ("signal", "trail_1.0"), "last_entry_minute": (1440,)}))
FAMILY.symbols = ("us500", "ustec", "us30", "us2000")
