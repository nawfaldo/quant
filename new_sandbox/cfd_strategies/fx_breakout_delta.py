"""fx_breakout_delta: creator strategy (`fluxchart`), from `sandbox/research/tt_fluxchart.py`."""
from __future__ import annotations

import math
import numpy

from new_sandbox.cfd_context import (  # noqa: F401
    atr,
    base,
    cached,
    creator_family,
    pivots,
    sma_array,
    stop_dist,
    structure,
)


NAN = float("nan")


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


def _vol_avg(bars, ctx, n=20):
    b = base(bars, ctx)
    return cached(ctx, ("fx_vavg", n), lambda: numpy.concatenate(
        ([NAN], sma_array(b["v"], n)[:-1])).tolist())


def breakout_delta(bars, ctx, p):
    """#34 (2026-08-07). A close through the last `k` swing high (low) counts
    only when the breakout candle's delta agrees: the close-location proxy
    (2c-h-l)/(h-l) >= `dmin` and tick volume above its 20-bar mean (their
    "if bullish volume is weak, it's a fake-out"). Stop at the last opposite
    swing (floored)."""
    b, o, h, l, c = _lists(bars, ctx)
    a = _atr(bars, ctx)
    v = b["L"]["v"]
    va = _vol_avg(bars, ctx)
    st = structure(bars, ctx, p["k"])
    up, dn = st["up"].tolist(), st["dn"].tolist()
    pv = pivots(bars, ctx, p["k"])
    PL, PH = pv["l"].tolist(), pv["h"].tolist()
    out = {}
    for i in range(len(c)):
        A = a[i]
        if not (up[i] or dn[i]) or not (A > 0) or not fin(va[i]) or not _ok(b, i, p):
            continue
        rng = h[i] - l[i]
        if rng <= 0 or v[i] <= va[i]:
            continue
        loc = (2 * c[i] - h[i] - l[i]) / rng
        if up[i] and loc >= p["dmin"] and fin(PL[i]):
            _emit(out, i, 1, stop_dist(1, c[i], PL[i], A), None)
        elif dn[i] and -loc >= p["dmin"] and fin(PH[i]):
            _emit(out, i, -1, stop_dist(-1, c[i], PH[i], A), None)
    return out


GROUP = 'fluxchart'
FAMILY = creator_family('fx_breakout_delta', *(breakout_delta, lambda g: {
        "k": (3, 5), "dmin": (0.3, 0.6),
        "exit_mode": ("rr_1", "rr_2", "days_1"),
        "last_entry_minute": g["last"]}, False, None))
