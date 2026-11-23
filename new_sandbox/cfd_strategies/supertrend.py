"""supertrend: one strategy (group `geometry`)."""
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    SUPERTREND_MULTIPLES,
    _late,
)


def supertrend_signal(index, bars, ctx, params, _state):
    """The bar a ratcheting ATR band flips side.

    `keltner` recomputes its band every bar, so a breathing ATR can put the same
    price inside and outside it on consecutive bars. This band only ever moves
    TOWARDS price while the trend holds, so the level that finally breaks is the
    tightest one the whole move produced -- and in a widening range the two
    disagree on almost every bar.
    """
    if index == 0:
        return None
    trend = ctx["supertrend"][params["mult"]]
    if trend[index] is None or trend[index - 1] is None:
        return None
    if _late(ctx, bars[index], params):
        return None
    if trend[index] == trend[index - 1]:
        return None
    side = trend[index]
    return -side if params["direction"] == "fade" else side


GROUP = 'geometry'
FAMILY = Family(supertrend_signal, lambda p, g: {
        "direction": ("breakout", "fade"), "mult": SUPERTREND_MULTIPLES,
        "last_entry_minute": g["last"], **g["common"]}, reads=("supertrend",))
