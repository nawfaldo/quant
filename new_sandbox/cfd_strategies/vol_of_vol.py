"""vol_of_vol: one strategy (group `adaptive`)."""
import numpy
from new_sandbox.cfd_symbol_window_tf import (  # noqa: F401
    C,
)
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    MISSING,
    _late,
)


def _vol_of_vol_series(ctx, period):
    """The coefficient of variation of the short/long volatility ratio over the
    trailing `period` bars, per bar; NaN where `vol_of_vol` declines.

    BUILT ONCE PER CONTEXT, NOT ONCE PER CALL. The signal used to sum its
    window on every call, and the window is `periods["vol"]` -- twenty SESSIONS,
    not twenty bars: 540 bars on an RTH usdjpy, 960 on a broker day. Measured
    2026-09-27 at ~4 s per cell on a `day` window, a third of a whole job.

    BIT-IDENTICAL TO THE LOOP IT REPLACES. The sums are accumulated one offset
    at a time, oldest first, exactly as the loop added them -- the same IEEE
    additions, just done for every bar at once -- so no threshold can flip on a
    rounding difference and every sealed `vol_of_vol` result reproduces.
    """
    short = numpy.array([MISSING if v is None else v for v in ctx["volatility"]],
                        dtype=numpy.float64)
    long = numpy.array([MISSING if v is None else v
                        for v in ctx["long_volatility"]], dtype=numpy.float64)
    n = len(short)
    out = numpy.full(n, numpy.nan)
    if n < period or period < 2:
        return out
    bad = numpy.isnan(short) | numpy.isnan(long) | ~(long > 0)
    with numpy.errstate(divide="ignore", invalid="ignore"):
        ratio = numpy.where(bad, 0.0, short / numpy.where(bad, 1.0, long))
    ends = numpy.arange(period - 1, n)
    total = numpy.zeros(len(ends))
    squares = numpy.zeros(len(ends))
    for offset in range(period):
        values = ratio[ends - period + 1 + offset]
        total += values
        squares += values * values
    window_bad = numpy.convolve(bad.astype(numpy.int64),
                                numpy.ones(period, dtype=numpy.int64),
                                "valid") > 0
    count = float(period)
    mean = total / count
    variance = squares / count - mean * mean
    keep = ~window_bad & (variance > 1e-18) & (mean > 0)
    with numpy.errstate(invalid="ignore", divide="ignore"):
        cv = numpy.sqrt(numpy.where(keep, variance, 1.0)) / mean
    out[ends] = numpy.where(keep, cv, numpy.nan)
    return out.tolist()


def vol_of_vol_signal(index, bars, ctx, params, _state):
    """How UNSTABLE the volatility itself is -- the second-order reading.

    `vol_regime` reads the level of volatility against its own baseline and
    fires on the transition. This reads the dispersion OF that ratio: whether
    volatility has been steady at whatever level it holds, or lurching. Those
    are different states and the module could not previously distinguish them --
    a fortnight at a steady twice-normal volatility and a fortnight alternating
    between half and four times normal have the same mean ratio, so `vol_regime`
    and `vol_mode` treat them identically, and one of them is a market with a
    settled opinion while the other is a market that has none.

    Computed from the volatility ratio series that `vol_regime` already reads,
    so it costs no new block -- the second moment of a reading the context
    carries, taken over a window with an O(1) sliding form.
    """
    period = ctx["periods"]["vol"]
    if index < period:
        return None
    if _late(ctx, bars[index], params):
        return None
    # Coefficient of variation, so the reading is scale-free in the ratio and a
    # threshold means the same thing whether volatility is high or low.
    cv = ctx.get("_vol_of_vol")
    if cv is None:
        cv = ctx["_vol_of_vol"] = _vol_of_vol_series(ctx, period)
    value = cv[index]
    if value != value:
        return None
    unsteady = value >= params["dispersion"]
    if unsteady != (params["state"] == "unsteady"):
        return None
    lookback = ctx["periods"]["unit"]
    if index < lookback:
        return None
    move = bars[index][C] - bars[index - lookback][C]
    if move == 0:
        return None
    side = 1 if move > 0 else -1
    return -side if params["direction"] == "fade" else side


GROUP = 'adaptive'
FAMILY = Family(vol_of_vol_signal, lambda p, g: {
        "direction": ("breakout", "fade"), "state": ("unsteady", "steady"),
        "dispersion": (.2, .35), "last_entry_minute": g["last"],
        **g["common"]})
