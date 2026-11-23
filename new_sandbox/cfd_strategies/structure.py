"""structure: one strategy (group `geometry`)."""
from new_sandbox.cfd_symbol_window_tf import (  # noqa: F401
    C,
)
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    _late,
)


def structure_signal(index, bars, ctx, params, _state):
    """A break of the pivot sequence: higher-high/higher-low, then a failure.

    The only family that reads a SEQUENCE of swing points rather than a level.
    `swing_break` fires on any close through the last pivot; this one first
    requires the last two pivots to establish a direction and then fires when
    price closes through the OPPOSITE side -- an uptrend's low giving way. That
    is a first break, and by construction it happens on bars where a
    continuation rule has just been proved wrong, so the two take opposite sides
    of the same structure.
    """
    bar = bars[index]
    wing = params["wing"]
    high = ctx["pivot_high"][wing][index]
    low = ctx["pivot_low"][wing][index]
    previous_high = ctx["prior_pivot_high"][wing][index]
    previous_low = ctx["prior_pivot_low"][wing][index]
    if None in (high, low, previous_high, previous_low):
        return None
    if _late(ctx, bar, params):
        return None
    up = high > previous_high and low > previous_low
    down = high < previous_high and low < previous_low
    side = None
    if params["mode"] == "continuation":
        if up and bar[C] > high:
            side = 1
        elif down and bar[C] < low:
            side = -1
    else:
        if up and bar[C] < low:
            side = -1
        elif down and bar[C] > high:
            side = 1
    return -side if side and params["direction"] == "fade" else side


GROUP = 'geometry'
FAMILY = Family(structure_signal, lambda p, g: {
        "direction": ("breakout", "fade"), "wing": p["wing"],
        "mode": ("continuation", "reversal"),
        "last_entry_minute": g["last"], **g["common"]}, reads=("pivots",))
