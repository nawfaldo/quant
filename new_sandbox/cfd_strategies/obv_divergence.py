"""obv_divergence: one strategy (group `flow`)."""
from new_sandbox.cfd_symbol_window_tf import (  # noqa: F401
    C,
)
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    _late,
)


def obv_divergence_signal(index, bars, ctx, params, _state):
    """Price makes a new channel extreme; cumulative volume does not follow.

    The only way an OHLCV series can say "this move is not being paid for". It
    fires on exactly `donchian`'s trigger bars and takes the other side of a
    subset of them -- the subset where the flow disagreed -- so it is not merely
    uncorrelated with the breakout family, it is a partition of it.
    """
    bar = bars[index]
    channel = params["channel"]
    top, bottom = ctx["high"][channel][index], ctx["low"][channel][index]
    obv_top = ctx["obv_high"][channel][index]
    obv_bottom = ctx["obv_low"][channel][index]
    if None in (top, bottom, obv_top, obv_bottom):
        return None
    if _late(ctx, bar, params):
        return None
    value = ctx["obv"][index]
    side = None
    if bar[C] > top and value < obv_top:
        side = -1
    elif bar[C] < bottom and value > obv_bottom:
        side = 1
    return -side if side and params["direction"] == "follow" else side


GROUP = 'flow'
FAMILY = Family(obv_divergence_signal, lambda p, g: {
        "direction": ("fade", "follow"),
        "channel": (4 * p["unit"], 20 * p["unit"]),
        "last_entry_minute": g["last"], **g["common"]}, reads=("obv",))
