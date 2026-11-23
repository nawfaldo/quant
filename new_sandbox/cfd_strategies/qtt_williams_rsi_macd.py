"""qtt_williams_rsi_macd: creator strategy (`quanttactic`), from `sandbox/research/tt_quanttactic.py`."""
from __future__ import annotations

import math

from new_sandbox.cfd_context import (  # noqa: F401
    atr,
    base,
    cached,
    creator_family,
    macd_array,
    rolling_max,
    rolling_min_array,
    rsi,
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


def _emit(out, i, side, dist, target=None):
    if not (dist > 0) or not fin(dist):
        return False
    if i not in out:
        out[i] = (side, dist, target)
    return True


def _rsi(bars, ctx, n=14):
    return cached(ctx, ("qtt_rsi", n), lambda: rsi(bars, ctx, n).tolist())


def _macd(bars, ctx):
    def build():
        m = macd_array(bars, ctx)
        return m["macd"].tolist(), m["signal"].tolist()
    return cached(ctx, "qtt_macd", build)


def williams_rsi_macd(bars, ctx, p):
    """"Williams %R indicator made 305%". %R(14) drops below -80 then rises
    back above -`up_to` (their -40), with RSI above 55 and MACD above its
    signal -> long; mirror (above -20 then back below -60, RSI < 45, MACD
    below) short. Stop below the signal candle (floored)."""
    b, o, h, l, c = _lists(bars, ctx)
    a = _atr(bars, ctx)
    hh = rolling_max(b["h"], 14).tolist()
    ll = rolling_min_array(b["l"], 14).tolist()
    r = _rsi(bars, ctx)
    m, s = _macd(bars, ctx)
    armed = {1: False, -1: False}
    out = {}
    for i in range(len(c)):
        if not (fin(hh[i]) and hh[i] > ll[i]):
            continue
        wr = -100.0 * (hh[i] - c[i]) / (hh[i] - ll[i])
        if wr < -80:
            armed[1] = True
        if wr > -20:
            armed[-1] = True
        A = a[i]
        if not (A > 0 and fin(r[i]) and fin(m[i])) or not _ok(b, i, p):
            continue
        if armed[1] and wr > -p["up_to"] and r[i] > 55 and m[i] > s[i]:
            _emit(out, i, 1, stop_dist(1, c[i], l[i], A))
            armed[1] = False
        elif armed[-1] and wr < -(100 - p["up_to"]) and r[i] < 45 and m[i] < s[i]:
            _emit(out, i, -1, stop_dist(-1, c[i], h[i], A))
            armed[-1] = False
    return out


GROUP = 'quanttactic'
FAMILY = creator_family('qtt_williams_rsi_macd', *(williams_rsi_macd, lambda g: {
        "up_to": (40, 50), "exit_mode": ("rr_1.5", "rr_2", "trail_0.25"),
        "last_entry_minute": g["last"]}, False, None))
