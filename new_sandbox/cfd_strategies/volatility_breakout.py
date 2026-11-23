"""volatility_breakout: one strategy (group `geometry`)."""
from new_sandbox.cfd_symbol_window_tf import (  # noqa: F401
    C,
    TS,
)
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    _late,
)


def volatility_breakout_signal(index, bars, ctx, params, _state):
    """Today's OPEN plus or minus a fraction of yesterday's range.

    Larry Williams' construction, and it is not `orb` and not `pdr`. `orb`
    measures the first bars of today and extends by ATR; `pdr` uses yesterday's
    actual high and low as levels. This one anchors on today's open -- a price
    from this session -- and scales by yesterday's range, so its trigger moves
    with the gap. On a day that opens beyond yesterday's high, `pdr` is already
    triggered at the bell and this one still requires a further push.
    """
    bar = bars[index]
    if ctx["daily"] or _late(ctx, bar, params):
        return None
    day = bar[TS] // 86_400
    window = ctx["prior_range"].get(day)
    opening = ctx["session_open"][index]
    if window is None or opening is None:
        return None
    span = window[0] - window[1]
    if span <= 0:
        return None
    edge = params["fraction"] * span
    side = (1 if bar[C] > opening + edge
            else -1 if bar[C] < opening - edge else None)
    return -side if side and params["direction"] == "fade" else side


GROUP = 'geometry'
FAMILY = Family(volatility_breakout_signal, lambda p, g: {
        "direction": ("breakout", "fade"), "fraction": (.3, .5, .8),
        "last_entry_minute": g["last"], **g["common"]}, scope="intraday")
