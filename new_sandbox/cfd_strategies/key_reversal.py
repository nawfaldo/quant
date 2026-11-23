"""key_reversal: one strategy (group `reversal`)."""
from new_sandbox.cfd_symbol_window_tf import (  # noqa: F401
    C,
    H,
    L,
)
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    _late,
)


def key_reversal_signal(index, bars, ctx, params, _state):
    """A new `channel`-bar extreme that closes back through the prior close.

    Rejection at the edge of a range, which is `donchian`'s trigger read as a
    failure rather than a confirmation.
    """
    if index == 0:
        return None
    bar, previous = bars[index], bars[index - 1]
    if _late(ctx, bar, params):
        return None
    top = ctx["high"][params["channel"]][index]
    bottom = ctx["low"][params["channel"]][index]
    if top is None or bottom is None:
        return None
    side = None
    if bar[H] > top and bar[C] < previous[C]:
        side = -1
    elif bar[L] < bottom and bar[C] > previous[C]:
        side = 1
    return -side if side and params["direction"] == "follow" else side


GROUP = 'reversal'
FAMILY = Family(key_reversal_signal, lambda p, g: {
        "direction": ("fade", "follow"),
        "channel": (p["unit"], 4 * p["unit"], 20 * p["unit"]),
        "last_entry_minute": g["last"], **g["common"]})
