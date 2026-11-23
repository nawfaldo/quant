"""trap: one strategy (group `combo`)."""
from new_sandbox.cfd_symbol_window_tf import (  # noqa: F401
    C,
)
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    _breakout_levels,
    _late,
    present,
)


def trap_signal(index, bars, ctx, params, _state):
    """A breakout that CLOSED through its level and then closed back inside.

    `failed_break` is the one-bar version and this is not it. There, price pokes
    through yesterday's extreme and closes back inside WITHIN THE SAME BAR, so no
    breakout family ever entered -- it is a rejection wick with a level attached.
    Here the market actually closed beyond the level, which means `pdr`,
    `donchian` or `swing_break` took the trade and is now positioned, and the
    fade is taken against a position the study's own families are holding. That
    is a materially stronger claim and a much rarer bar.

    The level is read AT THE BREAK BAR, so a channel that has since widened past
    the failure cannot make the trap look like a level still holding.

    No `direction` axis: the thesis IS the fade. A `follow` cell would be "buy a
    breakout that has already failed", which is `donchian` entered late and
    worse, and the search would be free to find it and call it a trap.
    """
    if _late(ctx, bars[index], params):
        return None
    for j in range(max(1, index - params["window"]), index):
        top, bottom = _breakout_levels(params["level"], j, bars, ctx)
        if not present(top) or not present(bottom):
            continue
        if bars[j][C] > top:
            return -1 if bars[index][C] < top else None
        if bars[j][C] < bottom:
            return 1 if bars[index][C] > bottom else None
    return None


GROUP = 'combo'
FAMILY = Family(trap_signal, lambda p, g: {
        "level": ("pdr", "donchian", "swing"), "window": (3, 8),
        "last_entry_minute": g["last"], **g["common"]}, reads=("pivots",))
