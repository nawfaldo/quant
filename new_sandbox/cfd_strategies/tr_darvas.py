"""tr_darvas: creator strategy (`tradingrush`), from `sandbox/research/tt_tradingrush.py`."""
from __future__ import annotations

import math
import numpy

from new_sandbox.cfd_context import (  # noqa: F401
    atr,
    base,
    cached,
    creator_family,
    ema_array,
    rolling_max,
    rolling_min_array,
    stop_dist,
)


NAN = float("nan")


fin = math.isfinite


SWING = 10            # bars back for "the pullback" / "the swing low"


def _base(bars, ctx):
    return base(bars, ctx)


def _atr(bars, ctx):
    return cached(ctx, "social_atr_list", lambda: atr(bars, ctx, 14).tolist())


def _ok(b, i, p):
    return b["L"]["minute"][i] <= p.get("last_entry_minute", 10 ** 6)


def _cross_up(a, b):
    """True at i where a crosses above b (a[i-1] <= b[i-1], a[i] > b[i])."""
    a, b = numpy.asarray(a, dtype=float), numpy.broadcast_to(numpy.asarray(b, dtype=float), (len(a),))
    out = numpy.zeros(len(a), dtype=bool)
    with numpy.errstate(invalid="ignore"):
        out[1:] = (a[:-1] <= b[:-1]) & (a[1:] > b[1:])
    return out


def _trend_events(bars, ctx, p, long_sig, short_sig, stop_long=None, stop_short=None,
                  extra_long=None, extra_short=None):
    """Long where `long_sig` fires above the `ema` EMA, short where
    `short_sig` fires below it. Stop: the given level arrays, else the swing
    extreme of the last `SWING` bars; floored at 0.2 ATR."""
    b = _base(bars, ctx)
    c, h, l = b["L"]["c"], b["L"]["h"], b["L"]["l"]
    a = _atr(bars, ctx)
    e = ema_array(bars, ctx, p["ema"]).tolist()
    sw_lo = rolling_min_array(b["l"], SWING).tolist()
    sw_hi = rolling_max(b["h"], SWING).tolist()
    out = {}
    for i in numpy.flatnonzero(numpy.asarray(long_sig) | numpy.asarray(short_sig)):
        i = int(i)
        A = a[i]
        if not (A > 0) or not fin(e[i]) or not _ok(b, i, p) or i in out:
            continue
        if long_sig[i] and c[i] > e[i] and (extra_long is None or extra_long[i]):
            lvl = stop_long[i] if stop_long is not None else sw_lo[i]
            d = stop_dist(1, c[i], lvl, A)
            if d > 0 and fin(d):
                out[i] = (1, d, None)
        elif short_sig[i] and c[i] < e[i] and (extra_short is None or extra_short[i]):
            lvl = stop_short[i] if stop_short is not None else sw_hi[i]
            d = stop_dist(-1, c[i], lvl, A)
            if d > 0 and fin(d):
                out[i] = (-1, d, None)
    return out


def darvas(bars, ctx, p):
    """#85 (2023). Nicolas Darvas' box: a new `n`-bar high that then holds
    for 3 bars (the box top) while the low of those bars sets the box bottom;
    a close above the box top -> long (with the 200 EMA); stop at the box
    bottom. His: 45% at 5:1 on closes (73% at 1.5:1), 27% with highs/lows."""
    b = _base(bars, ctx)
    h, l, c = b["h"], b["l"], b["c"]
    n = p["n"]
    hh = rolling_max(h, n)
    top = numpy.full(len(c), NAN)
    bot = numpy.full(len(c), NAN)
    t = bb_ = NAN
    for i in range(n + 3, len(c)):
        j = i - 3
        if h[j] >= hh[j] and h[j + 1:i + 1].max() <= h[j]:
            t, bb_ = h[j], l[j:i + 1].min()
        top[i], bot[i] = t, bb_
    lu = _cross_up(c, top)
    no = numpy.zeros(len(c), dtype=bool)
    return _trend_events(bars, ctx, p, lu, no, bot, None)


GROUP = 'tradingrush'
FAMILY = creator_family('tr_darvas', *(darvas, lambda g: {"n": (20, 50), "ema": (100, 200),
                                     "exit_mode": ("rr_1.5", "rr_3", "rr_5"),
                                     "last_entry_minute": g["last"]}, False, None))
