"""climax: one strategy (group `reversal`)."""
from new_sandbox.cfd_symbol_window_tf import (  # noqa: F401
    C,
    H,
    L,
    V,
)
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    _late,
)


def climax_signal(index, bars, ctx, params, _state):
    """Heavy volume, a wide bar, and a close pinned at one end.

    The only family that requires all three of volume, range and close location
    to agree. That conjunction is what "someone was forced" looks like in OHLCV,
    and it is the nearest thing to the order-flow absorption idea that bars can
    express.
    """
    bar = bars[index]
    if _late(ctx, bar, params):
        return None
    average = ctx["volume_mean"][params["volume_period"]][index]
    atr = ctx["atr"][index]
    span = bar[H] - bar[L]
    if not average or not atr or span <= 0:
        return None
    if bar[V] < params["volume_mult"] * average:
        return None
    if span < params["range_mult"] * atr:
        return None
    at = (bar[C] - bar[L]) / span
    side = (-1 if at > params["location"]
            else 1 if at < 1.0 - params["location"] else None)
    return -side if side and params["direction"] == "follow" else side


GROUP = 'reversal'
FAMILY = Family(climax_signal, lambda p, g: {
        "direction": ("fade", "follow"), "volume_period": p["volume"],
        "volume_mult": (2.0, 3.0), "range_mult": (1.0, 1.5),
        "location": (.7, .85), "last_entry_minute": g["last"], **g["common"]})
