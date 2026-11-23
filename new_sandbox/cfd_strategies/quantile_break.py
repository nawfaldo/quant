"""quantile_break: one strategy (group `adaptive`)."""
from new_sandbox.cfd_symbol_window_tf import (  # noqa: F401
    C,
)
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    QUANTILE_EDGES,
    _late,
    present,
)


def quantile_break_signal(index, bars, ctx, params, _state):
    """A break of a ROBUST channel -- an order statistic, not an extreme.

    `donchian` compares the close against the single most extreme print in the
    window, so one bad tick or one news spike sets the level for the whole
    lookback. The 90th percentile of the same window is set by a tenth of the
    bars, so it moves when the DISTRIBUTION moves and not when one bar does.

    The two disagree in a specific and common situation, and it is the reason
    this family exists: after a spike that is not revisited, the Donchian
    channel stays wide and refuses every entry until the spike rolls off the
    window, while the quantile channel narrows back within a few bars and takes
    the continuation. Over a 20-session channel that is up to a month of
    refusals bought with one print.

    `share = 0.98` IS THE CONTROL, INSIDE THE GRID. At 0.98 the level is very
    nearly the extreme, so if the family only works there, what it found is
    `donchian` and the robustness was not the reason. That comparison is free
    and is the honest way to price the claim.
    """
    key = (params["channel"], params["share"])
    top = ctx["quantile_high"][key][index]
    bottom = ctx["quantile_low"][key][index]
    if not present(top) or not present(bottom):
        return None
    if _late(ctx, bars[index], params):
        return None
    atr = ctx["atr"][index]
    if not atr or not present(atr):
        return None
    buffer_ = params["buffer_atr"] * atr
    close = bars[index][C]
    side = (1 if close > top + buffer_
            else -1 if close < bottom - buffer_ else None)
    if side is None:
        return None
    return -side if params["direction"] == "fade" else side


GROUP = 'adaptive'
FAMILY = Family(quantile_break_signal, lambda p, g: {
        "direction": ("breakout", "fade"), "channel": p["quantile"],
        "share": QUANTILE_EDGES, "buffer_atr": (0.0, .25),
        "last_entry_minute": g["last"], **g["common"]}, reads=("quantile",))
