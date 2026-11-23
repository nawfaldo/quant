"""sar: one strategy (group `geometry`)."""
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    _late,
)


def sar_signal(index, bars, ctx, params, _state):
    """The bar a parabolic SAR flips.

    The only construct here whose speed depends on how many NEW EXTREMES a move
    has made rather than on elapsed bars or on volatility. A move that keeps
    extending is chased hard and flips on a shallow pullback; one that stalls at
    the same high is given room. Neither `supertrend`, which is volatility
    paced, nor a bar-count exit, which is clock paced, can express that.
    """
    flip = ctx["sar_flip"][index]
    if not flip:
        return None
    if _late(ctx, bars[index], params):
        return None
    return -flip if params["direction"] == "fade" else flip


GROUP = 'geometry'
FAMILY = Family(sar_signal, lambda p, g: {
        "direction": ("breakout", "fade"),
        "last_entry_minute": g["last"], **g["common"]}, reads=("sar",))
