"""squeeze: one strategy (group `structure`)."""
import math
from new_sandbox.cfd_symbol_window_tf import (  # noqa: F401
    C,
)
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    _late,
)


def squeeze_signal(index, bars, ctx, params, _state):
    """Bollinger bandwidth at a `compress`-bar low.

    Bandwidth is scaled by price, so this reports compression rather than which
    symbol happens to be cheap. Where `nr` sees one narrow bar, this sees a
    stretch of narrow ones -- a different kind of quiet.
    """
    bar = bars[index]
    if _late(ctx, bar, params):
        return None
    width = ctx["width"][index]
    floor = ctx["width_min"][params["compress"]][index]
    session = ctx["periods"]["unit"]
    middle = ctx["mean"][session][index]
    if width is None or floor is None or middle is None or not math.isfinite(floor):
        return None
    if width > floor * params["tolerance"]:
        return None
    side = 1 if bar[C] > middle else -1
    return -side if params["direction"] == "fade" else side


GROUP = 'structure'
FAMILY = Family(squeeze_signal, lambda p, g: {
        "direction": ("breakout", "fade"), "compress": p["compress"],
        "tolerance": (1.0, 1.25), "last_entry_minute": g["last"], **g["common"]})
