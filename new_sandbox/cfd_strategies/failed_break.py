"""failed_break: one strategy (group `structure`)."""
from new_sandbox.cfd_symbol_window_tf import (  # noqa: F401
    C,
    H,
    L,
    TS,
)
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    _late,
)


def failed_break_signal(index, bars, ctx, params, _state):
    """Trades through yesterday's extreme and closes back inside it.

    The thesis is the opposite of `pdr`: the level held. `pdr` cannot express
    this, because it reads only where the close sits and a failed break closes
    on the wrong side of its own trigger.
    """
    bar = bars[index]
    if _late(ctx, bar, params):
        return None
    window = ctx["prior_range"].get(bar[TS] // 86_400)
    atr = ctx["atr"][index]
    if window is None or not atr:
        return None
    high, low = window
    edge = params["buffer_atr"] * atr
    side = None
    if bar[H] > high + edge and bar[C] < high:
        side = -1
    elif bar[L] < low - edge and bar[C] > low:
        side = 1
    return -side if side and params["direction"] == "follow" else side


GROUP = 'structure'
FAMILY = Family(failed_break_signal, lambda p, g: {
        "direction": ("fade", "follow"), "buffer_atr": (0.0, .25, .5),
        "last_entry_minute": g["last"], **g["common"]})
