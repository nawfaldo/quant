"""yf_alphatrend: creator strategy (`yoforex3`), from `sandbox/research/tt_yoforex3.py`."""
from __future__ import annotations

import math
import numpy

from new_sandbox.cfd_context import (  # noqa: F401
    atr,
    base,
    cached,
    creator_family,
    rsi,
    sma_array,
    stop_dist,
)


NAN = float("nan")


fin = math.isfinite


def _emit_signals(bars, ctx, p, sig, stop_line):
    """Entries on `sig` (+1/-1), stop at `stop_line` (floored at 0.2 ATR,
    or `stop_atr` x ATR when the line is missing)."""
    b = base(bars, ctx)
    c = b["L"]["c"]
    a = cached(ctx, "social_atr_list", lambda: atr(bars, ctx, 14).tolist())
    mins = b["L"]["minute"]
    last = p.get("last_entry_minute", 10 ** 6)
    out = {}
    for i in numpy.flatnonzero(sig).tolist():
        A = a[i]
        if not (A > 0) or mins[i] > last:
            continue
        side = int(sig[i])
        lvl = stop_line[i] if stop_line is not None else NAN
        dist = stop_dist(side, c[i], lvl, A) if fin(lvl) and side * (c[i] - lvl) > 0 else p.get("stop_atr", 1.5) * A
        if dist > 0 and fin(dist):
            out[i] = (side, dist, None)
    return out


def _alphatrend(bars, ctx, coeff, use_rsi, n=14):
    def build():
        b = base(bars, ctx)
        h, l, c, v = b["h"], b["l"], b["c"], b["v"]
        m = len(c)
        prev = numpy.concatenate(([c[0]], c[:-1]))
        tr = numpy.maximum(h - l, numpy.maximum(abs(h - prev), abs(l - prev)))
        atr = sma_array(tr, n)
        if use_rsi:
            osc = rsi(bars, ctx, n)
        else:
            tp = (h + l + c) / 3.0
            dtp = numpy.diff(tp, prepend=tp[0])
            pos = numpy.convolve(numpy.where(dtp > 0, tp * v, 0.0), numpy.ones(n))[:m]
            neg = numpy.convolve(numpy.where(dtp < 0, tp * v, 0.0), numpy.ones(n))[:m]
            osc = numpy.where(neg > 0, 100 - 100 / (1 + pos / numpy.where(neg > 0, neg, 1)), 100.0)
            osc[:n] = NAN
        at = numpy.full(m, NAN)
        acc = 0.0
        for i in range(m):
            if not (fin(atr[i]) and fin(osc[i])):
                continue
            upt, dnt = l[i] - atr[i] * coeff, h[i] + atr[i] * coeff
            if osc[i] >= 50:
                acc = acc if (acc and upt < acc) else upt
            else:
                acc = acc if (acc and dnt > acc) else dnt
            at[i] = acc
        ref = numpy.concatenate(([NAN, NAN], at[:-2]))
        sig = numpy.zeros(m, dtype=numpy.int8)
        last = 0
        for i in range(1, m):
            if not (fin(at[i]) and fin(ref[i]) and fin(at[i - 1]) and fin(ref[i - 1])):
                continue
            # the script's filtered signals alternate buy / sell
            if at[i] > ref[i] and at[i - 1] <= ref[i - 1] and last != 1:
                sig[i] = last = 1
            elif at[i] < ref[i] and at[i - 1] >= ref[i - 1] and last != -1:
                sig[i] = last = -1
        return {"sig": sig, "line": ref}
    return cached(ctx, ("yf_at", coeff, use_rsi), build)


def alphatrend(bars, ctx, p):
    """"AlphaTrend Indicator Test": AlphaTrend (ATR 14 x `coeff` off the
    bar's low/high, ratcheting while MFI(14) >= 50 -- `rsi` 1 = the script's
    no-volume-data option, RSI(14)); buy when AlphaTrend crosses above its
    2-bar lag, sell below (alternating); stop at the lagged line (floored)."""
    o = _alphatrend(bars, ctx, p["coeff"], p["rsi"])
    return _emit_signals(bars, ctx, p, o["sig"], o["line"])


def alphatrend_exit(index, bars, ctx, params, side):
    return int(_alphatrend(bars, ctx, params["coeff"], params["rsi"])["sig"][index]) == -side


GROUP = 'yoforex3'
FAMILY = creator_family('yf_alphatrend', *(alphatrend, lambda g: {
        "coeff": (1.0, 1.5), "rsi": (0, 1), "exit_mode": ("signal", "rr_2", "rr_1"),
        "last_entry_minute": g["last"]}, False, alphatrend_exit))
