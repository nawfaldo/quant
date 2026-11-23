"""kalman: one strategy (group `filter`)."""
from new_sandbox.cfd_symbol_window_tf import (  # noqa: F401
    C,
)
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    _late,
    present,
)


def kalman_signal(index, bars, ctx, params, _state):
    """The state-space SLOPE, from a filter whose gain adapts to the noise.

    THE ONLY FILTER HERE WHOSE WEIGHTING IS NOT FIXED IN ADVANCE. Every moving
    average applies the same kernel to every bar forever; `kama` adapts its
    period from the efficiency ratio, which is a heuristic bolted onto a fixed
    filter. This carries a covariance and applies the gain that is optimal given
    how noisy the series has actually been -- trusting its own state through a
    quiet stretch and re-anchoring fast after a violent bar. No fixed kernel
    does both.

    And the slope is a STATE, not a difference of two smoothed points, which is
    what `linreg` and `xma_slope` both compute. A differenced slope is the slope
    of the past window, so after a turn it keeps the old sign for as long as the
    window is wide; this is the filter's current estimate of the rate and turns
    with the data. That is the bar where they disagree, and it is every turn.

    `mode` separates the two claims the state makes: `slope` trades the rate's
    sign, `residual` trades the price's distance from the filtered level, which
    is a mean-reversion statement about a line no other family here computes.
    """
    level = ctx["kalman_level"][index]
    slope = ctx["kalman_slope"][index]
    if not present(level) or not present(slope):
        return None
    if _late(ctx, bars[index], params):
        return None
    atr = ctx["atr"][index]
    if not atr or not present(atr):
        return None
    if params["mode"] == "slope":
        # The slope is a per-bar log return, so it is compared against a
        # threshold expressed the same way -- ATR over price is the bar's own
        # typical log move, and the multiple says how many of those a bar must
        # be trending by.
        close = bars[index][C]
        if close <= 0:
            return None
        unit = atr / close
        if unit <= 0:
            return None
        strength = slope / unit
        side = (1 if strength >= params["threshold"]
                else -1 if strength <= -params["threshold"] else None)
    else:
        gap = (bars[index][C] - level) / atr
        side = (1 if gap <= -params["threshold"]
                else -1 if gap >= params["threshold"] else None)
    if side is None:
        return None
    return -side if params["direction"] == "fade" else side


GROUP = 'filter'
FAMILY = Family(kalman_signal, lambda p, g: {
        "direction": ("breakout", "fade"), "mode": ("slope", "residual"),
        "threshold": (.5, 1.5), "last_entry_minute": g["last"],
        **g["common"]}, reads=("kalman",))
