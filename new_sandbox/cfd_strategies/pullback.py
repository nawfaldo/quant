"""pullback: one strategy (group `geometry`)."""
from new_sandbox.cfd_symbol_window_tf import (  # noqa: F401
    C,
)
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    _late,
)


def pullback_signal(index, bars, ctx, params, _state):
    """A retracement from a recent extreme, measured in daily range, inside a
    trend that is still intact.

    The one family that requires a trend and then waits to be paid a WORSE
    price. Everything else here fires at the edge of a move -- a channel break,
    a new extreme, a thrust bar -- so its entries cluster on the bars this one
    is explicitly sitting out. That makes them close to mutually exclusive by
    construction, which is exactly the property being looked for.
    """
    bar = bars[index]
    if _late(ctx, bar, params):
        return None
    channel = params["channel"]
    top, bottom = ctx["high"][channel][index], ctx["low"][channel][index]
    reference = ctx["ema"][ctx["periods"]["trend"][params["reference"]]][index]
    risk = ctx["risk"][index]
    if top is None or bottom is None or reference is None or not risk:
        return None
    depth = params["depth"]
    side = None
    if bar[C] > reference and 0 < (top - bar[C]) / risk <= depth:
        side = 1
    elif bar[C] < reference and 0 < (bar[C] - bottom) / risk <= depth:
        side = -1
    return -side if side and params["direction"] == "fade" else side


GROUP = 'geometry'
FAMILY = Family(pullback_signal, lambda p, g: {
        "direction": ("breakout", "fade"),
        "channel": (4 * p["unit"], 20 * p["unit"]), "depth": (.5, 1.0),
        "reference": ("ema_20d", "ema_50d"),
        "last_entry_minute": g["last"], **g["common"]})
