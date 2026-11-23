"""regime_breakout: one strategy (group `fusion`)."""
from new_sandbox.cfd_symbol_window_tf import (  # noqa: F401
    C,
    TS,
)
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    _late,
    present,
)


def regime_breakout_signal(index, bars, ctx, params, _state):
    """Williams' breakout, with the trigger distance set by the vol REGIME.

    THE TWO BEST-SCORING FAMILIES IN THE STUDY, AND NOT AS A FILTER.
    `volatility_breakout` passed 14 of 20 symbols and `vol_regime` 5 of 7, and
    the obvious combination -- take the breakout only while volatility is
    expanding -- is a subset of the breakout's trades and therefore bounded by
    it. This is not that.

    The breakout's trigger is `fraction * yesterday's range` from today's open,
    a CONSTANT distance. Here the fraction is scaled by the short-against-long
    volatility ratio, so in an expanding regime the trigger moves further away
    and in a contracting one it moves closer. That changes which bar fires:
    on a quiet morning this triggers at a price the fixed rule has not reached
    yet, and in a violent one it refuses a break the fixed rule takes. The two
    families' entry bars are neither a subset nor a superset of each other.

    `response` is how hard the scaling bites, and it is the axis that makes the
    claim falsifiable: at 0.0 this IS `volatility_breakout`, which is the
    control sitting inside the grid at no extra cost.
    """
    bar = bars[index]
    if ctx["daily"] or _late(ctx, bar, params):
        return None
    day = bar[TS] // 86_400
    window = ctx["prior_range"].get(day)
    opening = ctx["session_open"][index]
    if window is None or not present(opening):
        return None
    span = window[0] - window[1]
    if span <= 0:
        return None
    short = ctx["volatility"][index]
    long = ctx["long_volatility"][index]
    if not present(short) or not present(long) or long <= 0:
        return None
    ratio = short / long
    # A bounded scaling. An unbounded one would let a single volatile fortnight
    # push the trigger outside the day's whole range and silently stop the
    # family trading, which reads as "no edge" and is an arithmetic accident.
    scale = 1.0 + params["response"] * (min(3.0, max(0.33, ratio)) - 1.0)
    edge = params["fraction"] * span * scale
    side = (1 if bar[C] > opening + edge
            else -1 if bar[C] < opening - edge else None)
    return -side if side and params["direction"] == "fade" else side


GROUP = 'fusion'
FAMILY = Family(regime_breakout_signal, lambda p, g: {
        "direction": ("breakout", "fade"), "fraction": (.3, .5),
        "response": (0.0, .5, 1.0), "last_entry_minute": g["last"],
        **g["common"]}, scope="intraday")
