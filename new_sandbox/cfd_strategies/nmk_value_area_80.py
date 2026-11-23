"""nmk_value_area_80: creator strategy (`nomanskii`), from `sandbox/research/tt_nomanskii.py`."""
from __future__ import annotations

import math

from new_sandbox.cfd_context import (  # noqa: F401
    atr,
    base,
    cached,
    creator_family,
    day_profile,
    days,
    prev_day,
    stop_dist,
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
    return b["L"]["minute"][i] <= p.get("last_entry_minute", 10 ** 6)


def _emit(out, i, side, dist, target=None):
    if not (dist > 0) or not fin(dist):
        return False
    if isinstance(target, dict) and any(not (v > 0) or not fin(v) for v in target.values()):
        return False
    if i not in out:
        out[i] = (side, dist, target)
    return True


def value_area_80(bars, ctx, p):
    """"I backtested the 80% rule using the FRVP on SPY and QQQ over 239
    trades." Yesterday's value area (70% of volume). Open ABOVE it; a bar
    closes back inside -> short at the close; stop slightly above the high
    of day; target the other side of the value area. Mirror. His filters
    (`filt` 1): the close back inside must come by 11:00 NY, and the target
    must be closer than the stop (else skip); target then extended by
    `ext` x the value-area width. Raw 62% win but lost in 2026; filtered:
    116 trades, 76% win, 29.3R."""
    b, o, h, l, c = _lists(bars, ctx)
    a = _atr(bars, ctx)
    d = days(bars, ctx)
    prof = day_profile(bars, ctx)
    idx = d["day_idx"].tolist()
    real = b["L"]["real"]
    first = b["first"].tolist()
    vah = prev_day(bars, ctx, prof["vah"]).tolist()
    val = prev_day(bars, ctx, prof["val"]).tolist()
    day_open = d["open"].tolist()
    rh, rl = d["run_h"].tolist(), d["run_l"].tolist()
    done = None
    out = {}
    for i in range(len(c)):
        A = a[i]
        j = idx[i]
        if not (A > 0 and fin(vah[i]) and fin(val[i])) or j == done:
            continue
        if not _ok(b, i, p):
            continue
        if p["filt"] and real[i] > 11 * 60:
            continue
        width = vah[i] - val[i]
        op = day_open[i]
        if op > vah[i] and c[i] < vah[i]:
            side, stop_lvl = -1, rh[i] + 0.05 * A
            level = val[i] - p["ext"] * width
        elif op < val[i] and c[i] > val[i]:
            side, stop_lvl = 1, rl[i] - 0.05 * A
            level = vah[i] + p["ext"] * width
        else:
            continue
        sd = stop_dist(side, c[i], stop_lvl, A)
        td = tgt(side, c[i], level)
        if p["filt"] and not (fin(td) and abs(side * (c[i] - (val[i] if side == -1 else vah[i]))) < sd):
            done = j
            continue
        _emit(out, i, side, sd, {"far": td})
        done = j
    return out


GROUP = 'nomanskii'
FAMILY = creator_family('nmk_value_area_80', *(value_area_80, lambda g: {
        "filt": (0, 1), "ext": (0.0, 0.25), "exit_mode": ("level", "rr_1", "days_1"),
        "last_entry_minute": g["last"]}, True, None))
