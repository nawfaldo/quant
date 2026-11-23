"""atp_alligator_ema200: creator strategy (`algotradepro0`), from `sandbox/research/tt_algotradepro0.py`."""
from __future__ import annotations

import numpy

import math
from new_sandbox.cfd_context import (  # noqa: F401
    atr,
    base,
    cached,
    creator_family,
    ema_array,
)


NAN = float("nan")


fin = math.isfinite


def _base(bars, ctx):
    return base(bars, ctx)


def _rma(x, n):
    x = numpy.asarray(x, dtype=float)
    out = numpy.full(len(x), NAN)
    acc = NAN
    k = 0
    for i, v in enumerate(x):
        if not fin(v):
            continue
        if not fin(acc):
            k += 1
            if k == n:
                acc = numpy.nanmean(x[max(0, i - n + 1):i + 1])
                out[i] = acc
            continue
        acc += (v - acc) / n
        out[i] = acc
    return out


def _shift(x, k):
    out = numpy.full(len(x), NAN)
    if k < len(x):
        out[k:] = x[:len(x) - k]
    return out


def _alligator(bars, ctx):
    """Bill Williams' Alligator on hl2: jaw SMMA(13)>>8, teeth SMMA(8)>>5,
    lips SMMA(5)>>3 (the forward shifts read past values only)."""
    def build():
        b = _base(bars, ctx)
        hl2 = (b["h"] + b["l"]) / 2.0
        return (_shift(_rma(hl2, 13), 8), _shift(_rma(hl2, 8), 5), _shift(_rma(hl2, 5), 3))
    return cached(ctx, "tr_gator", build)


def _signals(bars, ctx, p, sig):
    """Entries on `sig` (+1/-1) with his ATR-band stop."""
    b = base(bars, ctx)
    a = cached(ctx, "social_atr_list", lambda: atr(bars, ctx, 14).tolist())
    mins = b["L"]["minute"]
    last = p.get("last_entry_minute", 10 ** 6)
    out = {}
    for i in numpy.flatnonzero(sig).tolist():
        A = a[i]
        if A > 0 and mins[i] <= last:
            out[i] = (int(sig[i]), p["stop_atr"] * A, None)
    return out


def alligator_ema200(bars, ctx, p):
    """"Williams Alligator EXPOSED | 4,000+ trades": lips cross above BOTH
    teeth and jaw with the close above all three lines, and the close above
    the 200 EMA -> long; mirror short. Stop 2 x ATR band, 1:1.5."""
    jaw, teeth, lips = _alligator(bars, ctx)
    c = base(bars, ctx)["c"]
    e = ema_array(bars, ctx, 200)
    top = numpy.fmax(teeth, jaw)
    bot = numpy.fmin(teeth, jaw)
    ok = numpy.isfinite(jaw) & numpy.isfinite(e)
    up = ok & (lips > top) & (c > numpy.fmax(top, lips))
    dn = ok & (lips < bot) & (c < numpy.fmin(bot, lips))
    lu = numpy.zeros(len(c), dtype=bool)
    ld = numpy.zeros(len(c), dtype=bool)
    lu[1:] = (lips[1:] > top[1:]) & ~(lips[:-1] > top[:-1])
    ld[1:] = (lips[1:] < bot[1:]) & ~(lips[:-1] < bot[:-1])
    sig = numpy.where(up & lu & (c > e), 1, numpy.where(dn & ld & (c < e), -1, 0)).astype(numpy.int8)
    return _signals(bars, ctx, p, sig)


GROUP = 'algotradepro0'
FAMILY = creator_family('atp_alligator_ema200', *(alligator_ema200, lambda g: {
        "stop_atr": (2.0, 3.0), "exit_mode": ("rr_1.5", "rr_1", "trail_0.25"),
        "last_entry_minute": g["last"]}, False, None))
