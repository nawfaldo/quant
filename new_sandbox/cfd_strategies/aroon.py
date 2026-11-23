"""aroon: one strategy (group `oscillator`)."""
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    _late,
)


def aroon_signal(index, bars, ctx, params, _state):
    """Aroon-up crossing Aroon-down: which extreme is more RECENT.

    Denominated in time, not price. A market that keeps setting new highs scores
    100 whether it has doubled or crept up a fraction, and one that has stalled
    decays towards zero without falling at all. `donchian` fires on the bar an
    extreme is exceeded and then says nothing; this measures how long ago that
    was, every bar, and so can report a trend going stale -- a state no level
    based family can name.
    """
    if index == 0:
        return None
    period = params["period"]
    up, down = ctx["aroon_up"][period], ctx["aroon_down"][period]
    if (up[index] is None or down[index] is None
            or up[index - 1] is None or down[index - 1] is None):
        return None
    if _late(ctx, bars[index], params):
        return None
    if max(up[index], down[index]) < params["min_strength"]:
        return None
    now = up[index] - down[index]
    before = up[index - 1] - down[index - 1]
    side = 1 if before <= 0 < now else -1 if before >= 0 > now else None
    return -side if side and params["direction"] == "fade" else side


GROUP = 'oscillator'
FAMILY = Family(aroon_signal, lambda p, g: {
        "direction": ("breakout", "fade"), "period": p["aroon"],
        "min_strength": (70.0, 90.0),
        "last_entry_minute": g["last"], **g["common"]}, reads=("aroon",))
