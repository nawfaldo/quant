"""td_halftrend: creator strategy (`tradingdata2`), from `sandbox/research/tt_tradingdata2.py`."""
from __future__ import annotations

import math

from new_sandbox.cfd_context import (  # noqa: F401
    atr,
    base,
    cached,
    creator_family,
    halftrend as halftrend_line,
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


def halftrend(bars, ctx, p):
    """#12 (2026-08-05). BigBeluga's HalfTrend signal engine: the HalfTrend
    (amplitude 2) turns up -> long on that candle's close, down -> short.
    The indicator draws an ATR-based stop; here `stop` ATR. They exit at the
    second target, 1:2; `rr_3` is the table's 1:3."""
    b, o, h, l, c = _lists(bars, ctx)
    a = _atr(bars, ctx)
    ht = halftrend_line(bars, ctx, p["amp"], 2)["flip"].tolist()
    mult = float(p["stop"][4:])
    out = {}
    for i in range(len(c)):
        if ht[i] and _ok(b, i, p):
            _emit(out, i, int(ht[i]), mult * a[i], None)
    return out


GROUP = 'tradingdata2'
FAMILY = creator_family('td_halftrend', *(halftrend, lambda g: {
        "amp": (2, 3, 5), "stop": ("atr_1", "atr_2"),
        "exit_mode": ("rr_1", "rr_2", "rr_3"),
        "last_entry_minute": g["last"]}, False, None))
