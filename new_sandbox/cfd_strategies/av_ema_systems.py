"""av_ema_systems: creator strategy (`algovibes`), from `sandbox/research/tt_algovibes.py`."""
from __future__ import annotations

import math
import numpy

from new_sandbox.cfd_context import (  # noqa: F401
    atr,
    base,
    cached,
    creator_family,
    ema_array,
    stop_dist,
    tgt,
)


fin = math.isfinite


def _base(bars, ctx):
    return base(bars, ctx)


def _atr(bars, ctx):
    return cached(ctx, "social_atr_list", lambda: atr(bars, ctx, 14).tolist())


def _ok(b, i, p):
    return b["L"]["minute"][i] <= p.get("last_entry_minute", 10 ** 6)


def _cross_up(a, b):
    a = numpy.asarray(a, dtype=float)
    b = numpy.broadcast_to(numpy.asarray(b, dtype=float), (len(a),))
    out = numpy.zeros(len(a), dtype=bool)
    with numpy.errstate(invalid="ignore"):
        out[1:] = (a[:-1] <= b[:-1]) & (a[1:] > b[1:])
    return out


def _cross_dn(a, b):
    a = numpy.asarray(a, dtype=float)
    b = numpy.broadcast_to(numpy.asarray(b, dtype=float), (len(a),))
    out = numpy.zeros(len(a), dtype=bool)
    with numpy.errstate(invalid="ignore"):
        out[1:] = (a[:-1] >= b[:-1]) & (a[1:] < b[1:])
    return out


def _signals_to_events(bars, ctx, p, lu, ld, mult=None, stop_l=None, stop_s=None, target=None):
    b = _base(bars, ctx)
    c = b["L"]["c"]
    a = _atr(bars, ctx)
    mult = mult if mult is not None else float(p.get("stop", "atr_1")[4:])
    out = {}
    for i in numpy.flatnonzero(numpy.asarray(lu) | numpy.asarray(ld)):
        i = int(i)
        A = a[i]
        if not (A > 0) or not _ok(b, i, p) or i in out:
            continue
        side = 1 if lu[i] else -1
        lvl = (stop_l if side == 1 else stop_s)
        d = stop_dist(side, c[i], lvl[i], A) if lvl is not None else mult * A
        if not (d > 0 and fin(d)):
            continue
        tg = None
        if target is not None:
            t = tgt(side, c[i], target[side][i])
            if not (t > 0 and fin(t)):
                continue
            tg = {"far": t}
        out[i] = (side, d, tg)
    return out


def ema_systems(bars, ctx, p):
    """#3 (2026-09). Two of his ten NQ classics. `system` "13_48": the 13 EMA
    crosses the 48 -> enter (+2.14 pts/trade OOS); "pullback": 9 EMA above
    the 20, a candle dips to the 20 and closes back above -> long (normal
    -5.47 pts OOS); "pullback_flip": the same signal traded AGAINST the trend
    (his +0.48, PF 1.02). 1 ATR stop, 2 ATR target."""
    b = _base(bars, ctx)
    c, l, h = b["c"], b["l"], b["h"]
    s = p["system"]
    if s == "13_48":
        f, sl = ema_array(bars, ctx, 13), ema_array(bars, ctx, 48)
        lu, ld = _cross_up(f, sl), _cross_dn(f, sl)
    else:
        e9, e20 = ema_array(bars, ctx, 9), ema_array(bars, ctx, 20)
        with numpy.errstate(invalid="ignore"):
            lu = (e9 > e20) & (l <= e20) & (c > e20)
            ld = (e9 < e20) & (h >= e20) & (c < e20)
        if s == "pullback_flip":
            lu, ld = ld, lu
    return _signals_to_events(bars, ctx, p, lu, ld, mult=p["atr"])


NQ = ("rr_2", "rr_1", "days_1")


GROUP = 'algovibes'
FAMILY = creator_family('av_ema_systems', *(ema_systems, lambda g: {
        "system": ("13_48", "pullback", "pullback_flip"), "atr": (1.0, 1.5),
        "exit_mode": NQ, "last_entry_minute": g["last"]}, False, None))
