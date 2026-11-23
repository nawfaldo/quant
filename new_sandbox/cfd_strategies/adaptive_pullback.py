"""adaptive_pullback: one strategy (group `fusion`)."""
from new_sandbox.cfd_symbol_window_tf import (  # noqa: F401
    C,
)
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    _late,
    present,
)


def adaptive_pullback_signal(index, bars, ctx, params, _state):
    """`pullback`, with the acceptable retrace depth set by the PERSISTENCE.

    `pullback` passed 6 of 10 symbols and is the only family in the study that
    requires a trend and then waits to be paid a worse price. Its weakness is
    that `depth` is a constant: the same retracement is a buying opportunity in
    a persistent market and the start of a reversal in an antipersistent one,
    and one number has to serve both.

    Here the depth is scaled by the Hurst exponent. Above 0.5 the series is
    persistent and a deeper retrace is still inside the trend, so the family
    waits for more; below 0.5 it is antipersistent and a shallow dip is already
    as much as the move will give back, so it takes less. That moves the entry
    bar in both directions relative to the parent -- deeper in one regime,
    shallower in the other -- so its trades are not a subset.

    The scaling is bounded to [0.5x, 2x] of the base depth for the same reason
    `regime_breakout`'s is: an unbounded multiplier turns a regime reading into
    an on/off switch and the family stops being a pullback rule.
    """
    bar = bars[index]
    if _late(ctx, bar, params):
        return None
    channel = params["channel"]
    top, bottom = ctx["high"][channel][index], ctx["low"][channel][index]
    reference = ctx["ema"][ctx["periods"]["trend"][params["reference"]]][index]
    risk = ctx["risk"][index]
    if (not present(top) or not present(bottom) or not present(reference)
            or not risk or risk != risk):
        return None
    exponent = ctx["hurst"][params["period"]][index]
    if not present(exponent):
        return None
    scale = min(2.0, max(0.5, 1.0 + params["response"] * (exponent - 0.5) * 2.0))
    depth = params["depth"] * scale
    side = None
    if bar[C] > reference and 0 < (top - bar[C]) / risk <= depth:
        side = 1
    elif bar[C] < reference and 0 < (bar[C] - bottom) / risk <= depth:
        side = -1
    return -side if side and params["direction"] == "fade" else side


GROUP = 'fusion'
FAMILY = Family(adaptive_pullback_signal, lambda p, g: {
        "direction": ("breakout", "fade"),
        "channel": (4 * p["unit"], 20 * p["unit"]), "depth": (.5, 1.0),
        "reference": ("ema_20d", "ema_50d"), "period": p["hurst"],
        "response": (.5, 1.0), "last_entry_minute": g["last"],
        **g["common"]}, reads=("hurst",))
