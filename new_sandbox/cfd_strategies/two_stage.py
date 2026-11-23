"""two_stage: one strategy (group `combo`)."""
from new_sandbox.cfd_symbol_window_tf import (  # noqa: F401
    C,
    H,
    L,
)
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    _late,
    present,
)


def two_stage_signal(index, bars, ctx, params, _state):
    """A coil arms the trade; the break of the coil's own range takes it.

    `squeeze` and `nr` both enter ON the compression bar, because the engine
    fills at the next open and cannot rest a stop order on a level. That means
    they trade the pause and guess the direction from where price came from. This
    one waits: the coil is a setup that expires, the entry is the close beyond
    the range built since the coil, and the direction is whichever side actually
    broke. On a coil that breaks downward after an uptrend the two families take
    OPPOSITE sides of the same setup, which is as clean a disagreement as this
    study contains.

    The window is bars, not sessions, and is allowed to span the overnight gap
    for the same reason a Donchian channel is: the coil is a shape in the bar
    series, and cutting it at the close would make the family's meaning depend on
    where in the day the compression happened.
    """
    if _late(ctx, bars[index], params):
        return None
    window = params["window"]
    if index < window + 1:
        return None
    compress = ctx["periods"]["compress"][0]
    armed = None
    for j in range(index - window, index):
        if params["coil"] == "squeeze":
            width, floor = ctx["width"][j], ctx["width_min"][compress][j]
            if present(width) and present(floor) and width <= 1.1 * floor:
                armed = j
                break
        else:
            floor = ctx["span_min"][compress][j]
            if present(floor) and bars[j][H] - bars[j][L] <= floor + 1e-12:
                armed = j
                break
    if armed is None:
        return None
    top = max(bars[k][H] for k in range(armed, index))
    bottom = min(bars[k][L] for k in range(armed, index))
    close = bars[index][C]
    side = 1 if close > top else -1 if close < bottom else None
    if side is None:
        return None
    return -side if params["direction"] == "fade" else side


GROUP = 'combo'
FAMILY = Family(two_stage_signal, lambda p, g: {
        "coil": ("squeeze", "nr"), "window": (3, 6),
        "direction": ("breakout", "fade"),
        "last_entry_minute": g["last"], **g["common"]})
