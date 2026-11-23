"""qtt_ema_macd: creator strategy (`quanttactic`), from `sandbox/research/tt_quanttactic.py`."""
from __future__ import annotations

import math

from new_sandbox.cfd_context import (  # noqa: F401
    atr,
    base,
    cached,
    creator_family,
    ema_array,
    macd_array,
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


def _macd(bars, ctx):
    def build():
        m = macd_array(bars, ctx)
        return m["macd"].tolist(), m["signal"].tolist()
    return cached(ctx, "qtt_macd", build)


def _xup(a, b, i):
    return fin(a[i - 1]) and fin(b[i - 1]) and a[i] > b[i] and a[i - 1] <= b[i - 1]


SIG = ("signal", "trail_0.5")


def ema_macd(bars, ctx, p):
    """"EMA + MACD for 6 years: 2311%" (long only). Price above EMA200; the
    MACD crossed above its signal within the last 3 bars and is above zero
    -> long. Exit: MACD crosses back below the signal, or a close below
    EMA200 (`signal`). Stop 1.5 ATR."""
    b, o, h, l, c = _lists(bars, ctx)
    a = _atr(bars, ctx)
    m, s = _macd(bars, ctx)
    e200 = _ema(bars, ctx, 200)
    last_x = -10 ** 9
    out = {}
    for i in range(1, len(c)):
        if _xup(m, s, i):
            last_x = i
        A = a[i]
        if not (A > 0 and fin(e200[i]) and fin(m[i])) or not _ok(b, i, p):
            continue
        if i - last_x <= p["within"] and m[i] > 0 and m[i] > s[i] and c[i] > e200[i]:
            _emit(out, i, 1, 1.5 * A)
            last_x = -10 ** 9
    return out


def ema_macd_exit(index, bars, ctx, params, side):
    m, s = _macd(bars, ctx)
    e200 = _ema(bars, ctx, 200)
    c = base(bars, ctx)["c"][index]
    return (fin(m[index]) and m[index] < s[index]) or (fin(e200[index]) and c < e200[index])


GROUP = 'quanttactic'
FAMILY = creator_family('qtt_ema_macd', *(ema_macd, lambda g: {
        "within": (1, 3), "exit_mode": SIG, "last_entry_minute": g["last"]},
        False, ema_macd_exit))
