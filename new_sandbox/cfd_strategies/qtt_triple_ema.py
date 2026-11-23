"""qtt_triple_ema: creator strategy (`quanttactic`), from `sandbox/research/tt_quanttactic.py`."""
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


def _emit(out, i, side, dist, target=None):
    if not (dist > 0) or not fin(dist):
        return False
    if i not in out:
        out[i] = (side, dist, target)
    return True


def _ema(bars, ctx, n):
    return cached(ctx, ("qtt_ema", n), lambda: ema_array(bars, ctx, n).tolist())


def _xup(a, b, i):
    return fin(a[i - 1]) and fin(b[i - 1]) and a[i] > b[i] and a[i - 1] <= b[i - 1]


def _xdn(a, b, i):
    return fin(a[i - 1]) and fin(b[i - 1]) and a[i] < b[i] and a[i - 1] >= b[i - 1]


SIG = ("signal", "trail_0.5")


def triple_ema(bars, ctx, p):
    """"I tested a triple EMA strategy for 6 years... 3714%" (4h best).
    Price above EMA200 and EMA55; EMA34 crosses above EMA55 -> long (mirror
    short). Exit: the 34 crosses back (`signal`). ATR stop `stop` x ATR."""
    b, o, h, l, c = _lists(bars, ctx)
    a = _atr(bars, ctx)
    e34, e55, e200 = _ema(bars, ctx, 34), _ema(bars, ctx, 55), _ema(bars, ctx, 200)
    out = {}
    for i in range(1, len(c)):
        A = a[i]
        if not (A > 0 and fin(e200[i])) or not _ok(b, i, p):
            continue
        if _xup(e34, e55, i) and c[i] > e55[i] and c[i] > e200[i]:
            _emit(out, i, 1, p["stop"] * A)
        elif _xdn(e34, e55, i) and c[i] < e55[i] and c[i] < e200[i]:
            _emit(out, i, -1, p["stop"] * A)
    return out


def triple_ema_exit(index, bars, ctx, params, side):
    e34, e55 = _ema(bars, ctx, 34), _ema(bars, ctx, 55)
    return fin(e55[index]) and side * (e34[index] - e55[index]) < 0


GROUP = 'quanttactic'
FAMILY = creator_family('qtt_triple_ema', *(triple_ema, lambda g: {
        "stop": (2.0, 3.0), "exit_mode": SIG, "last_entry_minute": g["last"]},
        False, triple_ema_exit))
