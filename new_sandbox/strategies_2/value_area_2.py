"""value_area_2: the 80% rule, with room to pay for itself (group `improved`).

OLD STRATEGY. `nmk_value_area_80`: when a session opens outside yesterday's
value area and trades back into it, it tends to cross to the other side.
Unseen gross +1.1 bp in 2025 and +5.6 bp in 2026, the highest of the old set.

BOOK. Dalton, Jones & Dalton (1990), "Mind Over Markets" (the 80% rule of the
Market Profile): acceptance back inside value is two consecutive half-hour
periods, not one bar.

IMPROVEMENTS.
  entry   `confirm` minutes of consecutive closes inside the value area after
          an open outside it (the old rule took the first close back inside).
  filter  `room`: the value area must be at least this many daily ranges wide.
          A narrow one leaves a target smaller than the cost of the trade.
  stop    a seventh of the daily range back outside the edge it came in by.
  exit    `level` = the far edge, `level_poc` = the point of control (half
          the trip, reached far more often).
"""
from __future__ import annotations

import math

import numpy

from new_sandbox import cfd_symbol_window_tf as tf
from new_sandbox.cfd_context import (  # noqa: F401
    base,
    cached,
    creator_family,
    day_profile,
    prev_day,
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


def value_area_2(bars, ctx, p):
    b, d, risk = base(bars, ctx), _day(bars, ctx), _risk(ctx)
    c = b["c"]
    profile = day_profile(bars, ctx)
    vah, val, poc = (prev_day(bars, ctx, profile[k]) for k in ("vah", "val", "poc"))
    need = max(1, p["confirm"] // b["bar"])
    with numpy.errstate(invalid="ignore"):
        inside = (c < vah) & (c > val)
        total = numpy.cumsum(inside)
        run = total.copy()
        run[need:] = total[need:] - total[:-need]
        held = (run >= need) & (b["pos"] >= need - 1)
        side = numpy.where(d["open"] > vah, -1, numpy.where(d["open"] < val, 1, 0))
        dist = numpy.where(side == -1, vah - c, c - val) + 0.15 * risk
        far = numpy.where(side == -1, c - val, vah - c)
        half = side * (poc - c)
        target = {"far": numpy.where(far > 0, far, NAN), "poc": numpy.where(half > 0, half, NAN)}
        roomy = (vah - val) >= p["room"] * risk
    return _events(held & roomy, side, dist, target)


GROUP = 'improved'
FAMILY = creator_family('value_area_2', value_area_2, (lambda g: {
        "confirm": (30, 60), "room": (0.3, 0.5),
        "exit_mode": ("level", "level_poc"), "last_entry_minute": g["last"][:1]}))
