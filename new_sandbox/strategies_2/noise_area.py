"""noise_area: intraday momentum outside the noise area (group `intraday_momentum`).

PAPER. Zarattini, Aziz & Barbon (2024), "Beat the Market: An Effective Intraday
Momentum Strategy for S&P500 ETF (SPY)", SSRN 4824172. Around the session open
there is a NOISE AREA: open x (1 +- sigma_t), where sigma_t is the average
absolute move from the open to the same time of day over the last 14 sessions
(the upper edge is measured from max(open, prior close), the lower from the
min, so a gap is not counted as a move). A close outside it is a demand/supply
imbalance; go with it, trail the position on max(upper edge, VWAP), flat at the
close. SPY 2007-2024: Sharpe 1.33 net.

IMPROVEMENT. Maroy (2025), "Improvements to Intraday Momentum Strategies Using
Parameter Optimization and Different Exit Strategies", SSRN 5095349: the
look-back and the band multiplier are searched (2-14 days works better than the
fixed 14) and the exit is replaced -- VWAP and "ladder" exits beat the band
exit. Here: `lookback` and `width` are axes, and `mode` is the exit:

  band    close back inside the noise area (the 2024 baseline)
  vwap    close through max(upper edge, session VWAP) (the 2024 trailing stop)
  ladder  rungs at 1, 2, 3 ... band-widths from the open; once the day's best
          close has reached rung n the exit sits at rung n-1, so a fresh break
          gets one band of room and a runner is trailed a band behind
          (ASSUMED: the paper's PDF was not readable; this is the ladder as its
          abstract describes it, anchored on the day rather than on the entry
          so the exit is a pure function of the bar).

`check` is how often the rule looks, in minutes. The 2024 paper acts only at
HH:00 and HH:30, so that one-minute noise outside the area is not traded; Maroy
searches the frequency. On a bar finer than 30 minutes both are run: every bar,
or only on a bar that closes at HH:00 or HH:30 (entry and exit alike; the
protective stop is always live).

Sizing follows the paper's volatility target: the stop is `stop_dr` x the
average daily range, so lots shrink as the range grows.
"""
from __future__ import annotations

import numpy

from new_sandbox import cfd_symbol_window_tf as tf
from new_sandbox.cfd_context import (  # noqa: F401
    base,
    cached,
    creator_family,
)

NAN = float("nan")


class _Events:
    """`{bar: (side, distance, None)}` held as three arrays. This rule can fire
    on most bars of a day, and a dict of tuples is ~200 bytes a bar -- GBs at
    1m across a grid. The engine only iterates the bars and calls `.get`."""
    __slots__ = ("index", "side", "dist")

    def __init__(self, index, side, dist):
        self.index, self.side, self.dist = index, side, dist

    def __iter__(self):
        return iter(self.index.tolist())

    def __len__(self):
        return len(self.index)

    def get(self, bar, default=None):
        k = int(numpy.searchsorted(self.index, bar))
        if k < len(self.index) and self.index[k] == bar:
            return int(self.side[k]), float(self.dist[k]), None
        return default


def _risk(ctx):
    return cached(ctx, "s2_risk", lambda: numpy.array(
        [NAN if r is None else r for r in ctx["risk"]], dtype=float))


def _levels(bars, ctx, lookback, width, mode, check):
    """Per bar: the entry edges and the exit levels for one setting."""
    def build():
        b = base(bars, ctx)
        n, c, o = b["n"], b["c"], b["o"]
        first = b["first"]
        idx = numpy.cumsum(first) - 1                    # session ordinal
        starts = numpy.flatnonzero(first)
        ends = numpy.append(starts[1:], n)
        slot = (b["since"] // b["bar"]).astype(numpy.int64)
        day_open = o[b["dstart"]]
        last_close = c[ends - 1]
        prior = numpy.full(n, NAN)
        prior[idx >= 1] = last_close[idx[idx >= 1] - 1]
        # sigma_t: mean |close / open - 1| at this slot over the last sessions
        days, slots = len(starts), int(slot.max()) + 1 if n else 0
        move = numpy.full((days, slots), NAN)
        move[idx, slot] = numpy.abs(c / day_open - 1.0)
        ok = numpy.isfinite(move)
        total = numpy.cumsum(numpy.where(ok, move, 0.0), axis=0)
        count = numpy.cumsum(ok, axis=0)
        total = numpy.vstack([numpy.zeros((1, slots)), total])
        count = numpy.vstack([numpy.zeros((1, slots), dtype=count.dtype), count])
        d = numpy.arange(days)
        lo = numpy.maximum(d - lookback, 0)
        have = count[d] - count[lo]                      # sessions before today
        with numpy.errstate(invalid="ignore", divide="ignore"):
            sigma_day = (total[d] - total[lo]) / have
        sigma_day[have < max(2, lookback // 2)] = NAN
        sigma = sigma_day[idx, slot] * width
        up_base = numpy.fmax(day_open, prior)
        dn_base = numpy.fmin(day_open, prior)
        upper, lower = up_base * (1.0 + sigma), dn_base * (1.0 - sigma)
        if mode == "band":
            exit_long, exit_short = upper, lower
        elif mode == "vwap":
            vol = b["v"]
            typical = (b["h"] + b["l"] + c) / 3.0
            pv, vv = numpy.cumsum(typical * vol), numpy.cumsum(vol)
            pv0 = numpy.where(b["dstart"] > 0, pv[b["dstart"] - 1], 0.0)
            vv0 = numpy.where(b["dstart"] > 0, vv[b["dstart"] - 1], 0.0)
            vwap = (pv - pv0) / (vv - vv0)
            exit_long, exit_short = numpy.fmax(upper, vwap), numpy.fmin(lower, vwap)
        else:                                            # ladder
            best_hi, best_lo = numpy.empty(n), numpy.empty(n)
            for s, e in zip(starts, ends):
                best_hi[s:e] = numpy.maximum.accumulate(c[s:e])
                best_lo[s:e] = numpy.minimum.accumulate(c[s:e])
            with numpy.errstate(invalid="ignore", divide="ignore"):
                rung_hi = numpy.floor((best_hi / up_base - 1.0) / sigma)
                rung_lo = numpy.floor((1.0 - best_lo / dn_base) / sigma)
            exit_long = up_base * (1.0 + numpy.maximum(rung_hi - 1.0, 0.0) * sigma)
            exit_short = dn_base * (1.0 - numpy.maximum(rung_lo - 1.0, 0.0) * sigma)
        return {"upper": upper, "lower": lower, "c": c,
                "exit_long": exit_long, "exit_short": exit_short,
                # a bar that closes on the clock at a multiple of `check`
                "on": (b["minute"] + b["bar"]) % check == 0}
    # One setting at a time (cells arrive grouped by it): at 1m each is ~50 MB.
    key = (lookback, width, mode, check)
    hit = ctx.get("s2_noise_area")
    if hit is None or hit[0] != key:
        hit = ctx["s2_noise_area"] = (key, build())
    return hit[1]


def noise_area(bars, ctx, p):
    lv = _levels(bars, ctx, p["lookback"], p["width"], p["mode"], p["check"])
    risk = _risk(ctx)
    c = lv["c"]
    with numpy.errstate(invalid="ignore"):
        side = numpy.where(c > lv["upper"], 1, numpy.where(c < lv["lower"], -1, 0))
        dist = p["stop_dr"] * risk
        fire = numpy.flatnonzero((side != 0) & lv["on"] & (dist > 0)
                                 & numpy.isfinite(dist))
    return _Events(fire, side[fire].astype(numpy.int8), dist[fire])


def noise_area_exit(index, bars, ctx, params, side):
    lv = _levels(bars, ctx, params["lookback"], params["width"], params["mode"],
                 params["check"])
    if not lv["on"][index]:
        return False
    level = lv["exit_long"][index] if side == 1 else lv["exit_short"][index]
    if level != level:                                   # no reading: hold
        return False
    return bool(lv["c"][index] < level if side == 1 else lv["c"][index] > level)


GROUP = 'intraday_momentum'
FAMILY = creator_family('noise_area', noise_area, (lambda g: {
        "lookback": (7, 14), "width": (1.0, 1.4),
        "mode": ("band", "vwap", "ladder"),
        "check": tuple(sorted({tf.BAR_MINUTES, max(30, tf.BAR_MINUTES)})),
        "stop_dr": (0.5, 1.0),
        "exit_mode": ("signal",), "last_entry_minute": g["last"][:1]}),
                        False, noise_area_exit)
