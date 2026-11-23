"""nt_donchian_close: creator strategy (`neurotrader`), from `sandbox/research/tt_neurotrader.py`."""
from __future__ import annotations

import math
import numpy

from new_sandbox.cfd_context import (  # noqa: F401
    atr,
    base,
    cached,
    creator_family,
    rolling_max,
    rolling_min_array,
)


NAN = float("nan")


fin = math.isfinite


def _base(bars, ctx):
    return base(bars, ctx)


def _atr(bars, ctx):
    return cached(ctx, "social_atr_list", lambda: atr(bars, ctx, 14).tolist())


def _ok(b, i, p):
    return b["L"]["minute"][i] <= p.get("last_entry_minute", 10 ** 6)


def _lagged_channel(bars, ctx, n):
    """Highest / lowest CLOSE of the previous `n` bars (his close-only
    Donchian, lagged one bar)."""
    def build():
        c = _base(bars, ctx)["c"]
        hh = numpy.concatenate(([NAN], rolling_max(c, n)[:-1]))
        ll = numpy.concatenate(([NAN], rolling_min_array(c, n)[:-1]))
        return hh, ll
    return cached(ctx, ("nt_ch", n), build)


def donchian_close(bars, ctx, p):
    """#22, #1, #4 (2022-2025). Close-only Donchian: a close above the
    highest close of the previous `n` bars -> long, below the lowest -> short
    (stop-and-reverse in his version; here the reverse breakout is the
    `signal` exit). `after` "loss" (#4, the Turtles' rule): take a breakout
    only if the previous breakout's trade -- from its close to this one --
    LOST; his runs test found winners follow losers. Stop `stop` ATR. His
    BTC 1h: profitable at nearly every look-back (PF ~1.05-1.08, before
    costs); the loss filter improved it."""
    b = _base(bars, ctx)
    c = b["L"]["c"]
    a = _atr(bars, ctx)
    hh, ll = _lagged_channel(bars, ctx, p["n"])
    hh, ll = hh.tolist(), ll.tolist()
    mult = float(p["stop"][4:])
    out = {}
    pos, entry = 0, NAN
    for i in range(len(c)):
        if not fin(hh[i]):
            continue
        side = 1 if c[i] > hh[i] else (-1 if c[i] < ll[i] else 0)
        if not side or side == pos:
            continue
        lost = pos != 0 and fin(entry) and pos * (c[i] - entry) < 0
        pos, entry = side, c[i]
        if p["after"] == "loss" and not lost:
            continue
        if a[i] > 0 and _ok(b, i, p) and i not in out:
            out[i] = (side, mult * a[i], None)
    return out


def donchian_close_exit(index, bars, ctx, params, side):
    hh, ll = _lagged_channel(bars, ctx, params["n"])
    c = _base(bars, ctx)["c"][index]
    return (side == 1 and c < ll[index]) or (side == -1 and c > hh[index])


ATR_STOPS = ("atr_2", "atr_3")


GROUP = 'neurotrader'
FAMILY = creator_family('nt_donchian_close', *(donchian_close, lambda g: {
        "n": (12, 24, 48), "after": ("any", "loss"), "stop": ATR_STOPS,
        "exit_mode": ("signal", "rr_1", "days_1"),
        "last_entry_minute": g["last"]}, False, donchian_close_exit))
