"""qc_ema_cross: creator strategy (`quantcrawler`), from `sandbox/research/tt_quantcrawler.py`."""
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
    if i not in out:
        out[i] = (side, dist, target)
    return True


def ema_cross(bars, ctx, p):
    """#4, #9, #10, #14, #21 (2026-09-24..10-01), the example every Strategy
    Architect promo builds: the 9 EMA crosses the 21 -> enter that way, a
    20-tick stop and a 40-tick target. Ticks mean nothing across CFDs, so
    the stop is `stop` ATR and the target its 2R (`rr_2`); `signal` exits on
    the opposite cross. `side` "long" or "both"."""
    b, o, h, l, c = _lists(bars, ctx)
    a = _atr(bars, ctx)
    f = ema_array(bars, ctx, p["fast"]).tolist()
    s = ema_array(bars, ctx, 21).tolist()
    mult = float(p["stop"][4:])
    out = {}
    for i in range(1, len(c)):
        if not (fin(f[i - 1]) and fin(s[i - 1])) or not _ok(b, i, p):
            continue
        if f[i - 1] <= s[i - 1] and f[i] > s[i]:
            _emit(out, i, 1, mult * a[i], None)
        elif p["side"] == "both" and f[i - 1] >= s[i - 1] and f[i] < s[i]:
            _emit(out, i, -1, mult * a[i], None)
    return out


def ema_cross_exit(index, bars, ctx, params, side):
    f = ema_array(bars, ctx, params["fast"])
    s = ema_array(bars, ctx, 21)
    return (side == 1 and f[index] < s[index]) or (side == -1 and f[index] > s[index])


GROUP = 'quantcrawler'
FAMILY = creator_family('qc_ema_cross', *(ema_cross, lambda g: {
        "fast": (5, 9), "side": ("long", "both"), "stop": ("atr_1", "atr_2"),
        "exit_mode": ("rr_2", "signal", "days_1"),
        "last_entry_minute": g["last"]}, False, ema_cross_exit))
