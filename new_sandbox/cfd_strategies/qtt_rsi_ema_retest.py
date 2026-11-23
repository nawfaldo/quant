"""qtt_rsi_ema_retest: creator strategy (`quanttactic`), from `sandbox/research/tt_quanttactic.py`."""
from __future__ import annotations

import math
import numpy

from new_sandbox.cfd_context import (  # noqa: F401
    atr,
    base,
    cached,
    _ema_arr as ema_line,
    creator_family,
    ema_array,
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


def _emit(out, i, side, dist, target=None):
    if not (dist > 0) or not fin(dist):
        return False
    if i not in out:
        out[i] = (side, dist, target)
    return True


def _ema(bars, ctx, n):
    return cached(ctx, ("qtt_ema", n), lambda: ema_array(bars, ctx, n).tolist())


def _rsi(bars, ctx, n=14):
    return cached(ctx, ("qtt_rsi", n), lambda: rsi(bars, ctx, n).tolist())


def _xup(a, b, i):
    return fin(a[i - 1]) and fin(b[i - 1]) and a[i] > b[i] and a[i - 1] <= b[i - 1]


SIG = ("signal", "trail_0.5")


def _ema_arr(x, n):
    return ema_line(numpy.asarray(x, dtype=float), n)


def rsi_ema_retest(bars, ctx, p):
    """"I backtested RSI for 6 years (6,047%)". RSI(14) with a 9-EMA of RSI.
    Entry A: RSI crosses above its EMA while the EMA is above 50. Entry B
    (the retest): RSI pulls back into 44-55 while its EMA holds above 50.
    Price above EMA200. Exit: EMA20 crosses below EMA50 (`signal`). Stop
    1.5 ATR. Long only."""
    b, o, h, l, c = _lists(bars, ctx)
    a = _atr(bars, ctx)
    r = _rsi(bars, ctx)
    re = cached(ctx, "qtt_rsi_ema9", lambda: _ema_arr(r, 9).tolist())
    e200 = _ema(bars, ctx, 200)
    out = {}
    for i in range(1, len(c)):
        A = a[i]
        if not (A > 0 and fin(re[i]) and fin(e200[i])) or not _ok(b, i, p) or c[i] <= e200[i]:
            continue
        cross = _xup(r, re, i) and re[i] > 50
        retest = p["retest"] and 44 <= r[i] <= 55 and not (44 <= r[i - 1] <= 55) and re[i] > 50
        if cross or retest:
            _emit(out, i, 1, 1.5 * A)
    return out


def ema20_50_exit(index, bars, ctx, params, side):
    e20, e50 = _ema(bars, ctx, 20), _ema(bars, ctx, 50)
    return fin(e50[index]) and side * (e20[index] - e50[index]) < 0


GROUP = 'quanttactic'
FAMILY = creator_family('qtt_rsi_ema_retest', *(rsi_ema_retest, lambda g: {
        "retest": (0, 1), "exit_mode": SIG, "last_entry_minute": g["last"]},
        False, ema20_50_exit))
