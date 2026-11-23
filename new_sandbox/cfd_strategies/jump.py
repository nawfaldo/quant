"""jump: one strategy (group `micro`)."""
from new_sandbox.cfd_symbol_window_tf import (  # noqa: F401
    C,
)
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    _late,
    present,
)


def jump_signal(index, bars, ctx, params, _state):
    """Trade the move only when the variance was, or was not, a JUMP.

    Realised variance cannot tell a violent diffusion from a single gap;
    bipower variation is robust to jumps and their difference is therefore the
    jump part. Nothing else in the module can make that separation --
    `trailing_volatility` adds the two together by construction and so does ATR,
    which means `vol_mode` is a filter on their SUM and admits both states
    identically.

    The bar where this and `climax` disagree is the interesting one. `climax`
    looks for one big bar and finds a jump at bar resolution; this reads the
    regime, so it fires on an ordinary-sized bar sitting inside a jumpy fortnight
    and refuses the biggest bar of a smoothly trending one. Whether continuation
    pays after a jump-dominated stretch or only after a diffusive one is a real
    question with a large literature and no answer this study could reach.
    """
    period = params["period"]
    value = ctx["jump"][period][index]
    if not present(value):
        return None
    if _late(ctx, bars[index], params):
        return None
    jumpy = value >= params["share"]
    if jumpy != (params["state"] == "jumpy"):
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
FAMILY = Family(jump_signal, lambda p, g: {
        "direction": ("breakout", "fade"), "period": p["jump"],
        "share": (.2, .4), "state": ("jumpy", "diffusive"),
        "last_entry_minute": g["last"], **g["common"]}, reads=("jump",))
