"""floor_pivot: one strategy (group `geometry`)."""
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


def floor_pivot_signal(index, bars, ctx, params, _state):
    """A reaction at yesterday's floor-trader pivot, R1/S1 or R2/S2.

    A different ANCHOR from `pdr`, not a different rule on the same one. `pdr`
    reads yesterday's high and low, two prices that actually traded; the pivot
    is `(H+L+C)/3` and R/S are reflections of the range around it -- levels
    almost nobody transacted at. Whether such a level works is a question about
    self-fulfilment, and it can only be asked with a price that has no trade
    behind it.
    """
    bar = bars[index]
    levels = ctx["floor_pivots"].get(bar[TS] // 86_400)
    atr = ctx["atr"][index]
    if levels is None or not atr:
        return None
    if _late(ctx, bar, params):
        return None
    pivot, r1, s1, r2, s2 = levels
    edge = params["buffer_atr"] * atr
    side = None
    if params["level"] == "pivot":
        # The central pivot is a POSITION rather than a barrier -- price above
        # it was the floor's definition of a bid day. The R/S levels are the
        # opposite claim, that a level turns price back, so the two cannot share
        # a branch: reading a touch-and-reject at the pivot would be a third
        # hypothesis smuggled in under the same axis value.
        side = 1 if bar[C] > pivot + edge else -1 if bar[C] < pivot - edge else None
    else:
        resistance, support = (r1, s1) if params["level"] == "first" else (r2, s2)
        if bar[H] >= resistance - edge and bar[C] < resistance:
            side = -1
        elif bar[L] <= support + edge and bar[C] > support:
            side = 1
    return -side if side and params["direction"] == "follow" else side


GROUP = 'geometry'
FAMILY = Family(floor_pivot_signal, lambda p, g: {
        "direction": ("fade", "follow"), "level": ("pivot", "first", "second"),
        "buffer_atr": (0.0, .25), "last_entry_minute": g["last"], **g["common"]}, reads=("floor_pivots",))
