"""qp_rsi_extreme: creator strategy (`quantpad`), from `sandbox/research/tt_quantpad.py`."""
from __future__ import annotations

import math

from new_sandbox.cfd_context import (  # noqa: F401
    atr,
    base,
    cached,
    creator_family,
    rsi,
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


def rsi_extreme(bars, ctx, p):
    """Early-September RSI posts. RSI(14) crossing above `level` -> LONG
    (momentum: their RSI>70 short lost, buying RSI>80 was marginally
    positive); `side` "both" adds the mirror below 100-`level`. Stop `stop`
    ATR; held a few bars (`time_N`) or to the close (`days_1`)."""
    b, o, h, l, c = _lists(bars, ctx)
    a = _atr(bars, ctx)
    r = rsi(bars, ctx, 14).tolist()
    lv = p["level"]
    out = {}
    for i in range(1, len(c)):
        if not fin(r[i - 1]) or not _ok(b, i, p):
            continue
        if r[i - 1] < lv <= r[i]:
            _emit(out, i, 1, float(p["stop"][4:]) * a[i], None)
        elif p["side"] == "both" and r[i - 1] > 100 - lv >= r[i]:
            _emit(out, i, -1, float(p["stop"][4:]) * a[i], None)
    return out


CLOCK = ("time_2", "time_4", "days_1")


GROUP = 'quantpad'
FAMILY = creator_family('qp_rsi_extreme', *(rsi_extreme, lambda g: {
        "level": (70, 80), "side": ("long", "both"), "stop": ("atr_1", "atr_2"),
        "exit_mode": CLOCK, "last_entry_minute": g["last"]}, False, None))
