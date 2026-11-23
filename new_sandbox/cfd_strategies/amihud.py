"""amihud: one strategy (group `micro`)."""
from new_sandbox.cfd_symbol_window_tf import (  # noqa: F401
    C,
)
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    _late,
    present,
)


def amihud_signal(index, bars, ctx, params, _state):
    """Price impact per unit of volume, short window against long.

    THE RATIO, WHICH IS NEITHER OF ITS PARTS. `rvol` reads volume against its
    own history and is silent about what the volume achieved; every return-based
    family here is silent about what the move cost. Amihud is the quotient, and
    it is the only reading in the study that can say "today's move was bought
    cheaply" -- a two percent day on enormous volume and a two percent day on
    nothing are the same bar to `momentum`, the same bar to `climax`, opposite
    bars to `rvol`, and opposite bars here for a different reason: `rvol` says
    which had more participation and this says which had more slippage.

    Read as a ratio of the short window to the long one rather than as a level,
    because the level is in whatever volume unit the table carries -- a tick
    count on one feed and a contract count on another -- so a threshold on it
    would rank feeds instead of markets.
    """
    short, long = ctx["periods"]["amihud"]
    fast = ctx["amihud"][short][index]
    slow = ctx["amihud"][long][index]
    if not present(fast) or not present(slow) or slow <= 0:
        return None
    if _late(ctx, bars[index], params):
        return None
    ratio = fast / slow
    illiquid = ratio >= params["ratio"]
    if illiquid != (params["state"] == "illiquid"):
        return None
    lookback = ctx["periods"]["unit"]
    if index < lookback:
        return None
    move = bars[index][C] - bars[index - lookback][C]
    if move == 0:
        return None
    side = 1 if move > 0 else -1
    return -side if params["direction"] == "fade" else side


GROUP = 'micro'
FAMILY = Family(amihud_signal, lambda p, g: {
        "direction": ("breakout", "fade"), "ratio": (1.3, 2.0),
        "state": ("illiquid", "liquid"), "last_entry_minute": g["last"],
        **g["common"]}, reads=("amihud",))
