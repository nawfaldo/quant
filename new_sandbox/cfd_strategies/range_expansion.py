"""range_expansion: one strategy (group `structure`)."""
from new_sandbox.cfd_symbol_window_tf import (  # noqa: F401
    C,
    TS,
)
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    _late,
)


def range_expansion_signal(index, bars, ctx, params, _state):
    """The session has already travelled more than a normal day's range.

    Reads the day's accumulated movement rather than any single bar, so it is
    the one intraday family whose trigger is a path property. It takes that path
    from `session_running` rather than accumulating it itself -- the engine skips
    signal calls on bars where the volatility filter rejects, so a self-built
    range would come up short exactly on the `calm` cells.
    """
    bar = bars[index]
    if bar[TS] % 86_400 // 60 < params["signal_minute"] or _late(ctx, bar, params):
        return None
    risk = ctx["risk"][index]
    travelled = ctx["session_high"][index] - ctx["session_low"][index]
    if not risk or travelled < params["expansion"] * risk:
        return None
    side = 1 if bar[C] > ctx["session_open"][index] else -1
    return -side if params["direction"] == "fade" else side


GROUP = 'structure'
FAMILY = Family(range_expansion_signal, lambda p, g: {
        "direction": ("breakout", "fade"), "signal_minute": g["signal"],
        "expansion": (.75, 1.0, 1.5), "last_entry_minute": g["last"],
        **g["common"]}, scope="intraday")
