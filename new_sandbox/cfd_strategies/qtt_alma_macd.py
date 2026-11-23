"""qtt_alma_macd: creator strategy (`quanttactic`), from `sandbox/research/tt_quanttactic.py`."""
from __future__ import annotations

import math
import numpy

from new_sandbox.cfd_context import (  # noqa: F401
    atr,
    base,
    cached,
    creator_family,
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


def _macd(bars, ctx):
    def build():
        m = macd_array(bars, ctx)
        return m["macd"].tolist(), m["signal"].tolist()
    return cached(ctx, "qtt_macd", build)


def _xup(a, b, i):
    return fin(a[i - 1]) and fin(b[i - 1]) and a[i] > b[i] and a[i - 1] <= b[i - 1]


def _xdn(a, b, i):
    return fin(a[i - 1]) and fin(b[i - 1]) and a[i] < b[i] and a[i - 1] >= b[i - 1]


NAN = float("nan")


def _alma(c, n=9, offset=0.85, sigma=6.0):
    m = offset * (n - 1)
    s = n / sigma
    w = numpy.exp(-((numpy.arange(n) - m) ** 2) / (2 * s * s))
    w /= w.sum()
    out = numpy.full(len(c), NAN)
    if len(c) >= n:
        from numpy.lib.stride_tricks import sliding_window_view
        out[n - 1:] = sliding_window_view(c, n) @ w
    return out


def alma_macd(bars, ctx, p):
    """"ALMA + MACD strategy" (BCH 1h, walk-forward). A close above the ALMA
    (`n`, 0.85, 6) and the MACD crossing above its signal -> long; mirror
    short. Stop 3 x ATR; 2.5:1."""
    b, o, h, l, c = _lists(bars, ctx)
    a = _atr(bars, ctx)
    al = cached(ctx, ("qtt_alma", p["n"]), lambda: _alma(b["c"], p["n"]).tolist())
    m, s = _macd(bars, ctx)
    out = {}
    for i in range(1, len(c)):
        A = a[i]
        if not (A > 0 and fin(al[i])) or not _ok(b, i, p):
            continue
        if c[i] > al[i] and _xup(m, s, i):
            _emit(out, i, 1, 3.0 * A)
        elif c[i] < al[i] and _xdn(m, s, i):
            _emit(out, i, -1, 3.0 * A)
    return out


GROUP = 'quanttactic'
FAMILY = creator_family('qtt_alma_macd', *(alma_macd, lambda g: {
        "n": (9, 21), "exit_mode": ("rr_2.5", "rr_1.5", "trail_0.25"),
        "last_entry_minute": g["last"]}, False, None))
