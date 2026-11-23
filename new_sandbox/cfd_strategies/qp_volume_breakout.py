"""qp_volume_breakout: creator strategy (`quantpad`), from `sandbox/research/tt_quantpad.py`."""
from __future__ import annotations

import math
import numpy

from new_sandbox.cfd_context import (  # noqa: F401
    atr,
    base,
    cached,
    creator_family,
    days,
    sma_array,
    stop_dist,
)


fin = math.isfinite


def _lists(bars, ctx):
    b = base(bars, ctx)
    Lb = b["L"]
    return b, Lb["o"], Lb["h"], Lb["l"], Lb["c"]


def _atr(bars, ctx):
    return cached(ctx, "social_atr_list", lambda: atr(bars, ctx, 14).tolist())


def _ok(b, i, p):
    return b["L"]["minute"][i] <= p.get("last_entry_minute", 10 ** 6)


def _emit(out, i, side, dist, target):
    if not (dist > 0) or not fin(dist):
        return False
    if isinstance(target, dict):
        if not target or any(not (v > 0) or not fin(v) for v in target.values()):
            return False
    elif target is not None and (not (target > 0) or not fin(target)):
        return False
    if i not in out:
        out[i] = (side, dist, target)
    return True


NAN = float("nan")


def _stop(side, price, level, atr_v, mode):
    """`atr_N` -> N ATR; anything else -> the structural `level`."""
    if mode.startswith("atr_"):
        return float(mode[4:]) * atr_v if atr_v > 0 else NAN
    return stop_dist(side, price, level, atr_v)


def volume_breakout(bars, ctx, p):
    """#33 (2026-09-04). The first close above yesterday's high on a bar whose
    volume is at least `vol_mult` x its 20-bar mean -> long, held 30 minutes
    (`time_N`). `side` "both" adds the mirror at yesterday's low. Their
    result: +0.47 pt at 30 min against 1.23 for an ordinary bar. Stop 1 ATR
    (`atr_1`) or the breakout bar's low (`candle`). Tick volume on Exness."""
    b, o, h, l, c = _lists(bars, ctx)
    a = _atr(bars, ctx)
    d = days(bars, ctx)
    pdh, pdl = d["pdh"].tolist(), d["pdl"].tolist()
    vm = sma_array(b["v"], 20)
    vm = numpy.concatenate(([NAN], vm[:-1])).tolist()
    v = b["L"]["v"]
    day = b["L"]["day"]
    out = {}
    cur = up = dn = None
    for i in range(len(c)):
        if day[i] != cur:
            cur, up, dn = day[i], False, False
        if not fin(pdh[i]) or not (a[i] > 0):
            continue
        side = 0
        if not up and c[i] > pdh[i]:
            up, side = True, 1
        elif not dn and p["side"] == "both" and c[i] < pdl[i]:
            dn, side = True, -1
        if not side or not _ok(b, i, p):
            continue
        if not (fin(vm[i]) and v[i] >= p["vol_mult"] * vm[i]):
            continue
        ref = l[i] if side == 1 else h[i]
        _emit(out, i, side, _stop(side, c[i], ref, a[i], p["stop"]), None)
    return out


GROUP = 'quantpad'
FAMILY = creator_family('qp_volume_breakout', *(volume_breakout, lambda g: {
        "vol_mult": (1.0, 1.5, 2.0), "side": ("long", "both"),
        "stop": ("atr_1", "candle"), "exit_mode": ("time_2", "rr_2", "days_1"),
        "last_entry_minute": g["last"]}, False, None))
