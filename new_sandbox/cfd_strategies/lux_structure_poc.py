"""lux_structure_poc: creator strategy (`luxalgo`), from `sandbox/research/tt_luxalgo.py`."""
from __future__ import annotations

import math
import numpy

from new_sandbox.cfd_context import (  # noqa: F401
    atr,
    base,
    cached,
    creator_family,
    pivots,
    stop_dist,
    structure,
    tgt,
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


def structure_poc(bars, ctx, p):
    """#6 (2026-09-15). After `n_bos` same-direction breaks of structure, take
    the leg from the last swing low to the running high, find its volume POC,
    and buy the first retrace into the POC (continuation). Mirror for downs.
    Video stop/target: 2 ATR / 4 ATR. ASSUMED: the leg is armed at the break
    (the video arms it at the opposing CHoCH, which it never pins down)."""
    b, o, h, l, c = _lists(bars, ctx)
    s = structure(bars, ctx, p["k"])
    pv = pivots(bars, ctx, p["k"])
    a = _atr(bars, ctx)
    up, dn, run = s["up"].tolist(), s["dn"].tolist(), s["run"].tolist()
    plo, plo_i = pv["l"].tolist(), pv["l_i"].tolist()
    phi, phi_i = pv["h"].tolist(), pv["h_i"].tolist()
    v, hh, ll, cc = b["v"], b["h"], b["l"], b["c"]

    def leg(side, j, k0):
        seg = slice(j, k0 + 1)
        lo, hi = ll[seg].min(), hh[seg].max()
        if not hi > lo:
            return None
        tp = (hh[seg] + ll[seg] + cc[seg]) / 3
        hist, edges = numpy.histogram(tp, bins=20, range=(lo, hi), weights=v[seg])
        t = int(hist.argmax())
        return (side, k0, (edges[t] + edges[t + 1]) / 2, lo, hi)

    out = {}
    arm = None
    for i in range(len(c)):
        if up[i] and run[i] >= p["n_bos"] and plo_i[i] >= 0:
            arm = leg(1, plo_i[i], i)
        elif dn[i] and run[i] >= p["n_bos"] and phi_i[i] >= 0:
            arm = leg(-1, phi_i[i], i)
        elif arm is not None and ((up[i] and arm[0] == -1) or (dn[i] and arm[0] == 1)):
            arm = None
        if arm is None or i == arm[1] or not _ok(b, i, p):
            continue
        side, _k0, poc, lo, hi = arm
        if side == 1 and l[i] <= poc < c[i] and l[i] > lo:
            stop = 2 * a[i] if p["stop"] == "atr_2" else stop_dist(1, c[i], lo, a[i])
            if _emit(out, i, 1, stop, tgt(1, c[i], hi)):
                arm = None
        elif side == -1 and h[i] >= poc > c[i] and h[i] < hi:
            stop = 2 * a[i] if p["stop"] == "atr_2" else stop_dist(-1, c[i], hi, a[i])
            if _emit(out, i, -1, stop, tgt(-1, c[i], lo)):
                arm = None
    return out


RR_LVL = ("rr_1", "rr_2", "rr_3", "level")


GROUP = 'luxalgo'
FAMILY = creator_family('lux_structure_poc', *(structure_poc, lambda g: {
        "k": (3, 5), "n_bos": (2, 3), "stop": ("atr_2", "swing"),
        "exit_mode": RR_LVL, "last_entry_minute": g["last"]}, False, None))
