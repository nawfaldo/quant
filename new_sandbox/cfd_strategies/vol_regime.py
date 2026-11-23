"""vol_regime: one strategy (group `regime`)."""
from new_sandbox.cfd_symbol_window_tf import (  # noqa: F401
    C,
)
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    _late,
)


def vol_regime_signal(index, bars, ctx, params, _state):
    """Short-horizon volatility crossing a multiple of its own long baseline.

    `vol_mode` uses the same two readings as a FILTER -- it asks whether a cell
    only works in the quiet half. This asks the opposite question: is the
    TRANSITION itself tradeable, and in which direction. A filter can never
    answer that, because it never fires on anything; it only removes bars.
    """
    short = ctx["volatility"][index]
    long = ctx["long_volatility"][index]
    if short is None or long is None or long <= 0:
        return None
    if _late(ctx, bars[index], params):
        return None
    ratio = short / long
    expanding = ratio >= params["ratio"]
    if expanding != (params["regime"] == "expanding"):
        return None
    lookback = ctx["periods"]["unit"]
    if index < lookback:
        return None
    move = bars[index][C] - bars[index - lookback][C]
    if move == 0:
        return None
    side = 1 if move > 0 else -1
    return -side if params["direction"] == "fade" else side


GROUP = 'regime'
FAMILY = Family(vol_regime_signal, lambda p, g: {
        "direction": ("breakout", "fade"), "ratio": (1.3, 1.8),
        "regime": ("expanding", "contracting"),
        "last_entry_minute": g["last"], **g["common"]})
