"""qp_ma_cross: creator strategy (`quantpad`), from `sandbox/research/tt_quantpad.py`."""
from __future__ import annotations

import math

from new_sandbox.cfd_context import (  # noqa: F401
    atr,
    base,
    cached,
    creator_family,
    ema_array,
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


def ma_cross(bars, ctx, p):
    """#49 (2026-08-21), #44. Fast EMA crossing the slow EMA -> go that way;
    `side` "long" is the long-only version their viewers defend. Exit on the
    opposite cross (`signal`), a multiple of the stop, or the close. Their
    result: 0 of 129 pairs profitable after costs; best long-only $112k vs
    $329k buy-and-hold. Stop `stop` ATR."""
    b, o, h, l, c = _lists(bars, ctx)
    a = _atr(bars, ctx)
    f = ema_array(bars, ctx, p["fast"]).tolist()
    s = ema_array(bars, ctx, p["slow"]).tolist()
    out = {}
    for i in range(1, len(c)):
        if not (fin(f[i - 1]) and fin(s[i - 1])) or not _ok(b, i, p):
            continue
        if f[i - 1] <= s[i - 1] and f[i] > s[i]:
            _emit(out, i, 1, float(p["stop"][4:]) * a[i], None)
        elif p["side"] == "both" and f[i - 1] >= s[i - 1] and f[i] < s[i]:
            _emit(out, i, -1, float(p["stop"][4:]) * a[i], None)
    return out


def ma_cross_exit(index, bars, ctx, params, side):
    f = ema_array(bars, ctx, params["fast"])
    s = ema_array(bars, ctx, params["slow"])
    return (side == 1 and f[index] < s[index]) or (side == -1 and f[index] > s[index])


GROUP = 'quantpad'
FAMILY = creator_family('qp_ma_cross', *(ma_cross, lambda g: {
        "fast": (5, 10, 20), "slow": (50, 100), "side": ("long", "both"),
        "stop": ("atr_1", "atr_2"), "exit_mode": ("signal", "rr_2", "days_1"),
        "last_entry_minute": g["last"]}, False, ma_cross_exit))
