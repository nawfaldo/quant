"""lux_htf_manipulation: creator strategy (`luxalgo`), from `sandbox/research/tt_luxalgo.py`."""
from __future__ import annotations

import math

from new_sandbox.cfd_context import (  # noqa: F401
    atr,
    base,
    cached,
    creator_family,
    ema_array,
    htf,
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
    """Inside the cell's entry cutoff."""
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


def htf_manipulation(bars, ctx, p):
    """#40 (2026-07-03). The manipulation candle (#28) on a higher timeframe:
    an `htf_m`-bar candle trades below the previous one's low and closes above
    its high (`close_above` high) or close (`close_above` close) -> long at the
    next bar; mirror. `prior`: the previous HTF candle closed the same way.
    `ema` 200 filter (#28's LuxAlgo version). Stop under the HTF candle or 2 ATR."""
    b, o, h, l, c = _lists(bars, ctx)
    a = _atr(bars, ctx)
    x = htf(bars, ctx, p["htf_m"])
    closed = x["closed"].tolist()
    po, ph_, pl_, pc = (x["po"].tolist(), x["ph"].tolist(), x["pl"].tolist(), x["pc"].tolist())
    qo, qh, ql, qc = (x["qo"].tolist(), x["qh"].tolist(), x["ql"].tolist(), x["qc"].tolist())
    ema = ema_array(bars, ctx, p["ema"]).tolist() if p["ema"] else None
    out = {}
    for i in range(len(c)):
        if not closed[i] or not fin(qh[i]) or not _ok(b, i, p):
            continue
        ref_up = qh[i] if p["close_above"] == "high" else qc[i]
        ref_dn = ql[i] if p["close_above"] == "high" else qc[i]
        bull = pl_[i] < ql[i] and pc[i] > ref_up and pc[i] > po[i]
        bear = ph_[i] > qh[i] and pc[i] < ref_dn and pc[i] < po[i]
        if p["prior"]:
            bull = bull and qc[i] > qo[i]
            bear = bear and qc[i] < qo[i]
        if ema is not None:
            bull = bull and fin(ema[i]) and c[i] > ema[i]
            bear = bear and fin(ema[i]) and c[i] < ema[i]
        if bull:
            stop = stop_dist(1, c[i], pl_[i], a[i]) if p["stop"] == "candle" else 2 * a[i]
            _emit(out, i, 1, stop, None)
        elif bear:
            stop = stop_dist(-1, c[i], ph_[i], a[i]) if p["stop"] == "candle" else 2 * a[i]
            _emit(out, i, -1, stop, None)
    return out


RR = ("rr_1", "rr_2", "rr_3")


GROUP = 'luxalgo'
FAMILY = creator_family('lux_htf_manipulation', *(htf_manipulation, lambda g: {
        "htf_m": (2, 4, 8), "close_above": ("high", "close"), "prior": (0, 1),
        "ema": (0, 200), "stop": ("candle", "atr_2"), "exit_mode": RR,
        "last_entry_minute": g["last"]}, False, None))
