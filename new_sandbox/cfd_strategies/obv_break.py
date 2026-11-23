"""obv_break: one strategy (group `flow`)."""
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    _late,
)


def obv_break_signal(index, bars, ctx, params, _state):
    """On-balance volume breaking its own channel, price ignored.

    `climax` and `volume_thrust` read ONE bar's volume, so they see events. This
    accumulates, so it sees whether the events have been one-sided over a
    stretch -- and it can break out while price has not, which is the whole
    reason to run it. The channel is on the OBV line itself, so no price level
    enters the trigger at all.
    """
    channel = params["channel"]
    top, bottom = ctx["obv_high"][channel][index], ctx["obv_low"][channel][index]
    if top is None or bottom is None:
        return None
    if _late(ctx, bars[index], params):
        return None
    value = ctx["obv"][index]
    side = 1 if value > top else -1 if value < bottom else None
    return -side if side and params["direction"] == "fade" else side


GROUP = 'flow'
FAMILY = Family(obv_break_signal, lambda p, g: {
        "direction": ("breakout", "fade"), "channel": p["obv"],
        "last_entry_minute": g["last"], **g["common"]}, reads=("obv",))
