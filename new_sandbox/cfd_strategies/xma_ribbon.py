"""xma_ribbon: one strategy (group `xma`)."""
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    XMA_SHAPE_KINDS,
    _late,
)


def xma_ribbon_signal(index, bars, ctx, params, _state):
    """Five averages of the same type, and whether they are STACKED and TIGHT.

    A ribbon is not a slower cross. A cross says the fast one is above the slow
    one; a ribbon asks whether ALL FIVE are in order -- which is a statement
    about every horizon at once and is false through most of a chop that a
    single cross would call a trend. Its width, scaled by the daily range, is
    trend MATURITY: a fan that has just opened is early, one at maximum spread
    is late, and no other family here can tell those apart.
    """
    table = ctx["xma"][params["kind"]]
    ladder = [table[n][index] for n in ctx["periods"]["ribbon"]]
    if any(value is None for value in ladder):
        return None
    risk = ctx["risk"][index]
    if not risk or _late(ctx, bars[index], params):
        return None
    rising = all(a > b for a, b in zip(ladder, ladder[1:]))
    falling = all(a < b for a, b in zip(ladder, ladder[1:]))
    if not rising and not falling:
        return None
    if (max(ladder) - min(ladder)) / risk > params["width"]:
        return None
    side = 1 if rising else -1
    return -side if params["direction"] == "fade" else side


GROUP = 'xma'
FAMILY = Family(xma_ribbon_signal, lambda p, g: {
        "direction": ("breakout", "fade"), "kind": XMA_SHAPE_KINDS,
        "width": (1.0, 2.0), "last_entry_minute": g["last"], **g["common"]}, reads=("xma",))
