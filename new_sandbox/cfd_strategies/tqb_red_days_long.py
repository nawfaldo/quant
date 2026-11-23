"""tqb_red_days_long: creator strategy (`thequantbuilder`), from `sandbox/research/tt_thequantbuilder.py`."""
from __future__ import annotations

import math
import numpy

from new_sandbox.cfd_context import (  # noqa: F401
    atr,
    base,
    cached,
    creator_family,
    days,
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


def _emit(out, i, side, dist, target):
    if not (dist > 0) or not fin(dist):
        return False
    if i not in out:
        out[i] = (side, dist, target)
    return True


def red_days_long(bars, ctx, p):
    """#5 (2026-09-23). After `n_red` red sessions in a row -> long on the
    next session's first candle; `side` "both" adds the mirror short after as
    many green sessions. Their result: next day green 58.4% vs 54.9% on any
    day, not significant, and gone outside crisis periods. Stop `stop` ATR."""
    b, o, h, l, c = _lists(bars, ctx)
    a = _atr(bars, ctx)
    d = days(bars, ctx)
    red = (d["d_close"] < d["d_open"]).astype(int)
    green = (d["d_close"] > d["d_open"]).astype(int)
    n = p["n_red"]
    k = numpy.ones(n, dtype=int)
    runs_r = numpy.convolve(red, k, "full")[:len(red)] >= n     # days j-n+1..j red
    runs_g = numpy.convolve(green, k, "full")[:len(green)] >= n
    idx = d["day_idx"].tolist()
    first = b["first"].tolist()
    mult = float(p["stop"][4:])
    out = {}
    for i in range(len(c)):
        j = idx[i] - 1                        # yesterday
        if not first[i] or j < n - 1 or not _ok(b, i, p):
            continue
        if runs_r[j]:
            _emit(out, i, 1, mult * a[i], None)
        elif p["side"] == "both" and runs_g[j]:
            _emit(out, i, -1, mult * a[i], None)
    return out


GROUP = 'thequantbuilder'
FAMILY = creator_family('tqb_red_days_long', *(red_days_long, lambda g: {
        "n_red": (2, 3, 4), "side": ("long", "both"), "stop": ("atr_1", "atr_2"),
        "exit_mode": ("days_1", "rr_1", "rr_2"),
        "last_entry_minute": g["last"]}, False, None))
