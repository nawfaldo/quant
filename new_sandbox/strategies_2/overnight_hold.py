"""overnight_hold: own the index from the close to the next open (group `swing`).

PAPERS. Cooper, Cliff & Gulen (2008), "Return Differences between Trading and
Non-Trading Hours: Like Night and Day" (SSRN 1004081); Kelly & Clark (2011),
"Returns in Trading versus Non-Trading Hours: The Difference Is Day and
Night", JAM: the whole US equity premium is earned between the close and the
next open; the cash session earns nothing. Lou, Polk & Skouras (2019), "A Tug
of War: Overnight versus Intraday Expected Returns", JFE: the overnight leg is
larger after a weak day session.

RULE. Long on the last bar that can still be filled before the cash close,
out at the open of the next session's first bar. Cash session only; the night's
swap is charged.

IMPROVEMENT. `drop`: the day session must have fallen by at least `drop` x its
own 20-session average absolute move (Lou et al.). -9 = every night, 0 = any
down day, 0.5 = a clear sell-off. A CFD pays a swap every night, so the plain
rule gives most of the premium to the broker; the conditional nights are where
it is large enough to keep.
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


def _session_moves(bars, ctx):
    """Per bar of the entry slot: the day's move so far over its own 20-session
    average absolute size (NaN elsewhere)."""
    def build():
        b, d = base(bars, ctx), _day(bars, ctx)
        closed = 1440 if b["close_min"] == 1439 else b["close_min"]
        # The bar BEFORE the session's last fillable one (a fill needs a bar
        # that starts before the close), wherever the bars sit on the clock.
        fillable = b["minute"] < closed
        final = fillable.copy()
        final[:-1] &= b["first"][1:] | ~fillable[1:]
        at = numpy.flatnonzero(final & ~b["first"]) - 1
        move = b["c"][at] / d["open"][at] - 1.0
        total = numpy.concatenate([[0.0], numpy.cumsum(numpy.abs(move))])
        k = numpy.arange(len(at))
        z = numpy.full(len(at), NAN)
        with numpy.errstate(invalid="ignore", divide="ignore"):
            z[20:] = move[20:] / ((total[k[20:]] - total[k[20:] - 20]) / 20.0)
        out = numpy.full(b["n"], NAN)
        out[at] = z
        last = numpy.ones(b["n"], dtype=bool)          # the session's last bar
        last[:-1] = b["first"][1:]
        return out, last
    return cached(ctx, "s2_session_moves", build)


def overnight_hold(bars, ctx, p):
    b, risk = base(bars, ctx), _risk(ctx)
    if ctx["cfg"].get("window", "rth") != "rth":
        return _events(numpy.zeros(b["n"], dtype=bool), numpy.zeros(b["n"], dtype=numpy.int64), risk)
    z, _ = _session_moves(bars, ctx)
    with numpy.errstate(invalid="ignore"):
        fire = z <= -p["drop"]
    return _events(fire, numpy.ones(b["n"], dtype=numpy.int64), p["stop_dr"] * risk)


def overnight_hold_exit(index, bars, ctx, params, side):
    """True on a session's last bar: the engine then closes at the next bar's
    open, which is the next session's first."""
    return bool(_session_moves(bars, ctx)[1][index])


GROUP = 'swing'
FAMILY = creator_family('overnight_hold', overnight_hold, (lambda g: {
        "drop": (-9.0, 0.0, 0.5), "stop_dr": (1.0, 2.0),
        "exit_mode": ("signal",), "last_entry_minute": (1440,)}),
                        False, overnight_hold_exit, hold="multiday")
FAMILY.symbols = ("us500", "ustec", "us30", "us2000", "de40", "fr40", "stoxx50", "uk100",
                  "swi20", "nth25", "aus200", "hk50")
