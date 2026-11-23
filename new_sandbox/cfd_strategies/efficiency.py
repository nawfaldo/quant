"""efficiency: one strategy (group `regime`)."""
from new_sandbox.cfd_symbol_window_tf import (  # noqa: F401
    C,
)
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    _late,
)


def efficiency_signal(index, bars, ctx, params, _state):
    """Kaufman's efficiency ratio: trade the move only when the PATH was clean.

    Direction comes from the move, so this is `momentum` with a shape test
    bolted on -- and the shape test is what makes it a different family. Two
    moves of identical size, one a straight line and one a sawtooth, are the
    same signal to `momentum` and opposite signals here. Which of the two pays
    is a real question, and nothing already in the study asks it.
    """
    period = params["period"]
    ratio = ctx["er"][period][index]
    if ratio is None or index < period:
        return None
    if _late(ctx, bars[index], params):
        return None
    clean = ratio >= params["min_er"]
    if clean != (params["regime"] == "clean"):
        return None
    move = bars[index][C] - bars[index - period][C]
    if move == 0:
        return None
    side = 1 if move > 0 else -1
    return -side if params["direction"] == "fade" else side


GROUP = 'regime'
FAMILY = Family(efficiency_signal, lambda p, g: {
        "direction": ("breakout", "fade"), "period": p["er"],
        "min_er": (.3, .5), "regime": ("clean", "noisy"),
        "last_entry_minute": g["last"], **g["common"]}, reads=("er",))
