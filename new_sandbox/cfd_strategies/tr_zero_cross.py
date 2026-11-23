"""tr_zero_cross: creator strategy (`tradingrush`), from `sandbox/research/tt_tradingrush.py`."""
from __future__ import annotations

import math
import numpy

from new_sandbox.cfd_context import (  # noqa: F401
    _ema_arr,
    atr,
    base,
    cached,
    creator_family,
    ema_array,
    rolling_max,
    rolling_min_array,
    sma_array,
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


def _ema(x, n):
    return _ema_arr(numpy.asarray(x, dtype=float), n)


def _cross_dn(a, b):
    a, b = numpy.asarray(a, dtype=float), numpy.broadcast_to(numpy.asarray(b, dtype=float), (len(a),))
    out = numpy.zeros(len(a), dtype=bool)
    with numpy.errstate(invalid="ignore"):
        out[1:] = (a[:-1] >= b[:-1]) & (a[1:] < b[1:])
    return out


def zero_cross(bars, ctx, p):
    """#121/#122 (PPO), #127/#128 (TRIX 18), #130 (CMO 9), #158 (Awesome
    Oscillator), #153 (Chaikin oscillator 3/10), #166 (Chaikin Money Flow
    20). The oscillator crosses its ZERO line in the 200 EMA's direction ->
    enter; swing stop. His: PPO late signals, TRIX ~MACD-like, CMO tested,
    AO zero-line below 45%, Chaikin osc 47%, CMF 43%."""
    b = _base(bars, ctx)
    o, h, l, c, v = b["o"], b["h"], b["l"], b["c"], b["v"]
    osc = p["osc"]

    def build():
        if osc == "ppo":
            e1, e2 = _ema(c, 12), _ema(c, 26)
            return 100 * (e1 - e2) / e2
        if osc == "trix":
            t = _ema(_ema(_ema(numpy.log(c), 18), 18), 18)
            return 10000 * numpy.diff(t, prepend=NAN)
        if osc == "cmo":
            d = numpy.diff(c, prepend=c[0])
            su, sd = sma_array(numpy.maximum(d, 0), 9) * 9, sma_array(numpy.maximum(-d, 0), 9) * 9
            with numpy.errstate(invalid="ignore", divide="ignore"):
                return 100 * (su - sd) / (su + sd)
        if osc == "ao":
            hl2 = (h + l) / 2
            return sma_array(hl2, 5) - sma_array(hl2, 34)
        rng = h - l
        with numpy.errstate(invalid="ignore", divide="ignore"):
            mfm = numpy.where(rng > 0, ((c - l) - (h - c)) / rng, 0.0)
        if osc == "chaikin":
            adl = numpy.cumsum(mfm * v)
            return _ema(adl, 3) - _ema(adl, 10)
        return sma_array(mfm * v, 20) / sma_array(v, 20)                    # cmf
    x = cached(ctx, ("tr_osc", osc), build)
    return _trend_events(bars, ctx, p, _cross_up(x, 0.0), _cross_dn(x, 0.0))


RR = ("rr_1", "rr_1.5", "rr_2")


def _spec(extra):
    return lambda g: {**extra, "ema": (100, 200), "exit_mode": RR,
                      "last_entry_minute": g["last"]}


GROUP = 'tradingrush'
FAMILY = creator_family('tr_zero_cross', *(zero_cross, _spec({"osc": ("ppo", "trix", "cmo", "ao", "chaikin", "cmf")}), False, None))
