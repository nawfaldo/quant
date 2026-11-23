"""trap_2: a breakout that closed outside and came back (group `improved`).

OLD STRATEGY. `trap`: a close beyond a level, followed within a few bars by a
close back inside, is faded -- breakout buyers are caught. Its 2026 unseen
result was the best of the old library (+2.7% mean, 64% of cells profitable),
after a poor 2025.

IMPROVEMENTS.
  entry   two levels with a reason to hold stops: `pdr` = yesterday's high and
          low, `or` = today's first-hour range. The failure must come within
          `window` MINUTES of the breakout close (the old rule counted bars).
  stop    `trap` = a tenth of the daily range beyond the day's extreme, the
          price the trapped side needs; `range` = half the daily range.
  exit    twice the risk, or a 1-range trail.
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


def trap_2(bars, ctx, p):
    b, d, risk = base(bars, ctx), _day(bars, ctx), _risk(ctx)
    c = b["c"]
    top, bottom = _levels(bars, ctx, p["level"])
    reach = max(1, p["window"] // b["bar"])
    with numpy.errstate(invalid="ignore"):
        above, below = c > top, c < bottom
    side = numpy.zeros(b["n"], dtype=numpy.int64)
    for flag, level, sign in ((above, top, -1), (below, bottom, 1)):
        seen = _before(flag, bars, ctx)
        old = numpy.zeros(b["n"], dtype=seen.dtype)          # ... of them, older than `reach` bars
        far = reach + 1
        old[far:] = numpy.where(b["pos"][far:] >= far, (seen + flag)[:-far], 0)
        with numpy.errstate(invalid="ignore"):
            back = (c < level) if sign == -1 else (c > level)
        side[(seen - old > 0) & back] = sign
    with numpy.errstate(invalid="ignore"):
        if p["stop"] == "trap":
            dist = numpy.where(side == -1, d["run_hi"] - c, c - d["run_lo"]) + 0.1 * risk
        else:
            dist = 0.5 * risk
    return _events(side != 0, side, dist)


GROUP = 'improved'
FAMILY = creator_family('trap_2', trap_2, (lambda g: {
        "level": ("pdr", "or"), "window": (60, 120), "stop": ("trap", "range"),
        "exit_mode": ("rr_2", "trail_1.0"), "last_entry_minute": g["last"][:1]}))
