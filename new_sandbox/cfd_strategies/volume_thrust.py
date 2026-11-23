"""volume_thrust: one strategy (group `reversal`)."""
from new_sandbox.cfd_symbol_window_tf import (  # noqa: F401
    C,
    O,
    V,
)
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    _late,
)


def volume_thrust_signal(index, bars, ctx, params, _state):
    """A directional bar on unusual volume.

    `climax` reads the same volume as exhaustion; this reads it as
    participation. They fire on overlapping bars and disagree about the sign,
    which is the point -- run both and let the holdout separate them.
    """
    bar = bars[index]
    if _late(ctx, bar, params):
        return None
    average = ctx["volume_mean"][params["volume_period"]][index]
    atr = ctx["atr"][index]
    if not average or not atr or bar[V] < params["volume_mult"] * average:
        return None
    move = bar[C] - bar[O]
    if abs(move) < params["threshold_atr"] * atr:
        return None
    side = 1 if move > 0 else -1
    return -side if params["direction"] == "fade" else side


GROUP = 'reversal'
FAMILY = Family(volume_thrust_signal, lambda p, g: {
        "direction": ("breakout", "fade"), "volume_period": p["volume"],
        "volume_mult": (2.0, 3.0), "threshold_atr": (.5, 1.0),
        "last_entry_minute": g["last"], **g["common"]})
