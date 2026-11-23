"""prior_window_momentum: one trading session hands its direction to the next
(group `intraday_momentum`).

PAPERS. Gao, Han, Li & Zhou (2018), "Market Intraday Momentum", JFE: an early
part of the day predicts a later one. Elaut, Froemmel & Lampaert (2018),
"Intraday Momentum in FX Markets", JFM 37: in currencies too, with informed
traders in one session followed by liquidity traders in the next. Lou, Polk &
Skouras (2019), JFE: for equities the overnight and the day session pull in
OPPOSITE directions -- which is why both signs are run.

RULE. At a session's first bar, measure the move over the `look` minutes
before the session opened (the prior session, read off the full series). If
it is at least `thr` x the average daily range, `follow` it or `fade` it.

IMPROVEMENT. The papers' leg is the last half hour only; here the position is
held 2 hours or to the session close, with a stop of half the daily range, so
the one spread paid covers a move worth having.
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

def _hold(minutes):
    """The engine's `time_N` exit for a hold of `minutes` at this bar size."""
    return f"time_{max(1, minutes // tf.BAR_MINUTES)}"


def _handed(bars, ctx, look):
    """Per session: its open minus the price `look` minutes earlier (NaN when
    the full series has no bar near that time, as across a weekend)."""
    def build():
        b, d, full = base(bars, ctx), _day(bars, ctx), ctx["social_full"]
        opened = b["ts"][d["starts"]]
        j = numpy.searchsorted(full["ts"], opened - look * 60, side="right") - 1
        ok = (j >= 0) & (opened - full["ts"][numpy.maximum(j, 0)] <= (look + 3 * b["bar"]) * 60)
        return numpy.where(ok, d["d_open"] - full["o"][numpy.maximum(j, 0)], NAN)
    return cached(ctx, ("s2_handed", look), build)


def prior_window_momentum(bars, ctx, p):
    b, d, risk = base(bars, ctx), _day(bars, ctx), _risk(ctx)
    move = _handed(bars, ctx, p["look"])[d["idx"]]
    sign = 1 if p["direction"] == "follow" else -1
    with numpy.errstate(invalid="ignore"):
        fire = b["first"] & (numpy.abs(move) >= p["thr"] * risk)
        side = numpy.where(move > 0, sign, numpy.where(move < 0, -sign, 0))
    return _events(fire, side, 0.5 * risk)


GROUP = 'intraday_momentum'
FAMILY = creator_family('prior_window_momentum', prior_window_momentum, (lambda g: {
        "direction": ("follow", "fade"), "look": (180, 360), "thr": (0.25, 0.5),
        "exit_mode": (_hold(120), "signal"), "last_entry_minute": (1440,)}))
