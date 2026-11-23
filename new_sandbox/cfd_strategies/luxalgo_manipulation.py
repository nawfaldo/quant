"""luxalgo_manipulation: creator strategy (`luxalgo`), from `sandbox/research/cfd_tt_families.py`."""
from __future__ import annotations


import numpy
from new_sandbox.cfd_symbol_window_tf import (  # noqa: F401
    C,
    H,
    L,
    O,
)
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    SOCIAL_EXIT_MODES,
    _ENGINE,
    _late,
    _widen,
    average_true_range,
    ema,
)


def _bar_ema(bars, ctx, period):
    key = ("social_ema", period)
    out = ctx.get(key)
    if out is None:
        out = ema([b[C] for b in bars], period)
        ctx[key] = out
    return out


def _bar_atr(bars, ctx, period):
    key = ("social_atr", period)
    out = ctx.get(key)
    if out is None:
        out = average_true_range(bars, periods=period)
        ctx[key] = out
    return out


def luxalgo_manipulation_signal(index, bars, ctx, params, _state):
    """LuxAlgo, "Market Candle Strategy" (TikTok, video 7663213906797595935).

    The video's rules. A candle trades beyond the previous candle's low, then
    closes back above it and engulfs it: price "manipulated" lower before going
    higher. Buy, stop under the sweep low, target 2R, only above the 200 EMA.
    Shorts are the mirror. They also tried a 5x ATR stop at 3R, requiring the
    prior candles to point the same way, and on 5m fading the whole signal.

    Axes:
      engulf       `range`: the close clears the previous candle's high (low);
                   `body`: it only clears the previous candle's body
      prior_bars   0 = any; N = the N candles before the setup all closed in
                   the trade's direction (the video's "all bullish" option)
      ema          bar EMA the close must be on the trade's side of; 0 = off
      stop         `sweep`: the setup candle's far extreme; `atr_K`: K x
                   ATR(14) bars
      direction    `follow` trades the pattern; `fade` takes the other side
                   (the video's 5m flip). A faded `sweep` stop is the whole
                   setup candle's range, since the near extreme sits at the
                   close and would be a stop of almost nothing.

    The previous candle must be from the same session: under RTH-only bars
    the bar before the open is yesterday's close, and a "sweep" of it is the
    overnight gap, not the pattern.
    """
    n = params["prior_bars"]
    if index < max(1, n):
        return None
    day_of = ctx["day"]
    if day_of[index - max(1, n)] != day_of[index]:
        return None
    bar, prev = bars[index], bars[index - 1]
    if _late(ctx, bar, params):
        return None
    if params["engulf"] == "range":
        top, bottom = prev[H], prev[L]
    else:
        top, bottom = max(prev[O], prev[C]), min(prev[O], prev[C])
    if bar[L] < prev[L] and bar[C] > top and bar[C] > bar[O]:
        side = 1
    elif bar[H] > prev[H] and bar[C] < bottom and bar[C] < bar[O]:
        side = -1
    else:
        return None
    for k in range(1, n + 1):
        before = bars[index - k]
        if side * (before[C] - before[O]) <= 0:
            return None
    if params["ema"]:
        reference = _bar_ema(bars, ctx, params["ema"])[index]
        if side * (bar[C] - reference) <= 0:
            return None
    stop = params["stop"]
    if stop == "sweep":
        if params["direction"] == "follow":
            distance = bar[C] - bar[L] if side == 1 else bar[H] - bar[C]
        else:
            distance = bar[H] - bar[L]
    else:
        atr = _bar_atr(bars, ctx, 14)[index]
        if atr is None:
            return None
        distance = float(stop[4:]) * atr
    if not distance > 0:
        return None
    return (-side if params["direction"] == "fade" else side), distance


def _arrays(bars, ctx):
    """OHLC and the day as numpy arrays, cached on the context."""
    out = ctx.get("social_arrays")
    if out is None:
        a = numpy.asarray(bars, dtype=float)
        out = {"o": a[:, O], "h": a[:, H], "l": a[:, L], "c": a[:, C],
               "day": numpy.asarray(ctx["day"], dtype=numpy.int64),
               "minute": numpy.asarray(ctx["minute"], dtype=numpy.int64)}
        ctx["social_arrays"] = out
    return out


def luxalgo_manipulation_fires(bars, ctx, params, start):
    """Every bar from `start` where `luxalgo_manipulation_signal` can fire,
    computed in one numpy pass instead of one Python call per bar.

    A SUPERSET, never a subset: it skips the stop-distance test (which needs
    `stop`, an axis the firing cache is shared across). That is safe because
    `backtest` calls the real signal again on every bar listed here and acts
    only on what it returns; the list only tells it which bars to skip.
    """
    a = _arrays(bars, ctx)
    o, h, lo, c, day = a["o"], a["h"], a["l"], a["c"], a["day"]
    size = len(c)
    n = params["prior_bars"]
    back = max(1, n)
    ok = numpy.zeros(size, dtype=bool)
    if size <= back:
        return []
    i = numpy.arange(back, size)
    ok[back:] = day[i - back] == day[i]
    if not ctx["daily"]:
        ok &= a["minute"] <= params["last_entry_minute"]
    ph, pl = numpy.empty(size), numpy.empty(size)
    po, pc = numpy.empty(size), numpy.empty(size)
    ph[0] = pl[0] = po[0] = pc[0] = numpy.nan
    ph[1:], pl[1:], po[1:], pc[1:] = h[:-1], lo[:-1], o[:-1], c[:-1]
    if params["engulf"] == "range":
        top, bottom = ph, pl
    else:
        top, bottom = numpy.maximum(po, pc), numpy.minimum(po, pc)
    long = (lo < pl) & (c > top) & (c > o)
    short = ~long & (h > ph) & (c < bottom) & (c < o)
    side = numpy.where(long, 1.0, numpy.where(short, -1.0, 0.0))
    body = c - o
    for k in range(1, n + 1):
        shifted = numpy.zeros(size)
        shifted[k:] = body[:-k]
        ok &= side * shifted > 0
    if params["ema"]:
        ema = numpy.asarray(_bar_ema(bars, ctx, params["ema"]), dtype=float)
        ok &= side * (c - ema) > 0
    ok &= side != 0
    ok[:start] = False
    return numpy.flatnonzero(ok).tolist()


GROUP = 'luxalgo'
FAMILY = Family(
    (lambda i, b, c, p, _st: _widen(luxalgo_manipulation_signal(i, b, c, p, None), p)),
    lambda p, g: {
        "direction": ("follow", "fade"),
        "engulf": ("range", "body"),
        "prior_bars": (0, 1, 2),
        "ema": (0, 100, 200),
        "stop": ("sweep", "atr_2", "atr_5"),
        "exit_mode": SOCIAL_EXIT_MODES,
        "last_entry_minute": g["last"],
        **_ENGINE},
    scope="intraday", creator=True, fires=luxalgo_manipulation_fires)
