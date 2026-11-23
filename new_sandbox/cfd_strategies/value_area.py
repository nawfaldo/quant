"""value_area: one strategy (group `fusion`)."""
from new_sandbox.cfd_symbol_window_tf import (  # noqa: F401
    C,
    H,
    L,
    TS,
)
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    _late,
)


def value_area_signal(index, bars, ctx, params, _state):
    """A reaction at the previous session's VALUE AREA -- a volume-set level.

    A LEVEL SOURCE THE STUDY DID NOT HAVE, and that is the whole admission
    argument. `pdr` reads yesterday's high and low, which are the two prices at
    which trade STOPPED. `floor_pivot` is an arithmetic function of those same
    three numbers. Both are extremes, and both were among the better performers
    -- `floor_pivot` passed 9 of 19 symbols with +60% on DE40 -- so the question
    of whether a level set by VOLUME rather than by extremes does better is
    worth a family.

    The two answers separate on exactly the day a level rule cares about: a
    session with one spike and an otherwise tight auction has a high far above
    everything and a value area that never went near it, so `pdr`'s resistance
    and this family's are a long way apart and only one of them has any trade
    behind it. On a balanced day the two nearly coincide, which is the control.

    `level` picks which of the three the rule reads. The point of control is a
    single price and behaves like a magnet; the two edges behave like barriers,
    so they cannot share a branch -- the same separation `floor_pivot` makes
    between its central pivot and its R/S levels, and for the same reason.
    """
    bar = bars[index]
    areas = ctx.get("value_area")
    if not areas:
        return None
    levels = areas.get(bar[TS] // 86_400)
    atr = ctx["atr"][index]
    if levels is None or not atr or atr != atr:
        return None
    if _late(ctx, bar, params):
        return None
    high, low, poc = levels
    edge = params["buffer_atr"] * atr
    side = None
    if params["level"] == "poc":
        # A POSITION, not a barrier: above the point of control the auction is
        # accepting higher prices. Reading a rejection at the POC would be a
        # different hypothesis smuggled in under the same axis value.
        side = 1 if bar[C] > poc + edge else -1 if bar[C] < poc - edge else None
    else:
        if bar[H] >= high - edge and bar[C] < high:
            side = -1
        elif bar[L] <= low + edge and bar[C] > low:
            side = 1
    return -side if side and params["direction"] == "follow" else side


GROUP = 'fusion'
FAMILY = Family(value_area_signal, lambda p, g: {
        "direction": ("fade", "follow"), "level": ("poc", "edge"),
        "buffer_atr": (.1, .25), "last_entry_minute": g["last"],
        **g["common"]}, scope="intraday", reads=("value_area",))
