"""break_retest: one strategy (group `combo`)."""
from new_sandbox.cfd_symbol_window_tf import (  # noqa: F401
    C,
    H,
    L,
)
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    _breakout_levels,
    _late,
    present,
)


def break_retest_signal(index, bars, ctx, params, _state):
    """A level breaks, price comes back to it, and it holds.

    The entry every breakout family is structurally unable to take. `pdr` and
    `donchian` fire on the bar that closes through the level and are then in a
    position, so the pullback that follows is something they sit through rather
    than something they can act on -- and the engine allows one entry a day, so
    even a flat rule could not re-enter. This family DECLINES the break itself
    and waits for the retest, which is a strictly later bar and, on any break
    that pulls back at all, a better price.

    `retest` names what price has to come back TO. The broken level is the
    textbook version. Session VWAP is the version an intraday desk actually
    watches, and it is a genuinely different location: after a wide break the
    VWAP can sit a long way under the level, so the two ask for different
    pullback depths on the same day and disagree about whether one happened.

    Tolerance is fixed at a quarter of ATR rather than swept. The axis that
    matters is how long the break is allowed to take to come back; sweeping both
    would turn one hypothesis into a grid over what the word "retest" means.
    """
    bar = bars[index]
    if ctx["daily"] or _late(ctx, bar, params):
        return None
    atr = ctx["atr"][index]
    if not atr or not present(atr):
        return None
    day, window = ctx["day"][index], params["window"]
    broke, level = 0, None
    for j in range(max(1, index - window), index):
        if ctx["day"][j] != day:
            continue
        top, bottom = _breakout_levels(params["level"], j, bars, ctx)
        if not present(top) or not present(bottom):
            continue
        if bars[j][C] > top:
            broke, level = 1, top
            break
        if bars[j][C] < bottom:
            broke, level = -1, bottom
            break
    if not broke:
        return None
    if params["retest"] == "vwap":
        line = ctx["vwap"]
        if line is None or not present(line[index]):
            return None
        reference = line[index]
    else:
        reference = level
    edge = 0.25 * atr
    if broke == 1:
        return 1 if bar[L] <= reference + edge and bar[C] > reference else None
    return -1 if bar[H] >= reference - edge and bar[C] < reference else None


GROUP = 'combo'
FAMILY = Family(break_retest_signal, lambda p, g: {
        "level": ("pdr", "donchian"), "retest": ("level", "vwap"),
        "window": (3, 8), "last_entry_minute": g["last"], **g["common"]},
        scope="intraday")
