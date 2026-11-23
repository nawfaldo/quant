"""rvol: one strategy (group `flow`)."""
from new_sandbox.cfd_symbol_window_tf import (  # noqa: F401
    C,
    O,
)
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    _late,
)


def rvol_signal(index, bars, ctx, params, _state):
    """A directional bar on volume that is unusual FOR THAT TIME OF DAY.

    Intraday volume is U-shaped, so a rolling mean calls every session open and
    every close unusual -- which is why `volume_thrust` and `climax` pile their
    entries onto the edges of the day and end up measuring the open. Comparing a
    bar only with the same clock minute on earlier days removes the shape and
    leaves the surprise, so this fires in the middle of the day where those two
    almost never do.
    """
    bar = bars[index]
    relative = ctx["rvol"]
    if relative is None:
        return None
    value = relative[index]
    atr = ctx["atr"][index]
    if value is None or not atr:
        return None
    if _late(ctx, bar, params):
        return None
    if value < params["rvol"]:
        return None
    move = bar[C] - bar[O]
    if abs(move) < params["threshold_atr"] * atr:
        return None
    side = 1 if move > 0 else -1
    return -side if params["direction"] == "fade" else side


GROUP = 'flow'
FAMILY = Family(rvol_signal, lambda p, g: {
        "direction": ("breakout", "fade"), "rvol": (1.5, 2.5),
        "threshold_atr": (.5, 1.0), "last_entry_minute": g["last"],
        **g["common"]}, scope="intraday", reads=("rvol",))
