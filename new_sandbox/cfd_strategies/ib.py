"""ib: one strategy (group `structure`)."""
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


def ib_signal(index, bars, ctx, params, state):
    """Initial balance: the first `ib_minutes` of the session, broken by a
    fraction of ITS OWN width.

    Not a duplicate of `orb`. `orb` measures the first one or two bars and
    extends by ATR, so at 5 minutes it is reading ten minutes of trade; `ib`
    holds a fixed wall-clock window whatever the bar size, and normalises the
    breakout by the balance's own width, so a wide balance demands a wide break.
    """
    bar, opened = bars[index], ctx["cfg"]["session"][0]
    day, minute = bar[TS] // 86_400, bar[TS] % 86_400 // 60
    if state.get("day") != day:
        state.clear()
        state.update(day=day, high=None, low=None)
    if minute < opened + params["ib_minutes"]:
        state["high"] = bar[H] if state["high"] is None else max(state["high"], bar[H])
        state["low"] = bar[L] if state["low"] is None else min(state["low"], bar[L])
        return None
    if _late(ctx, bar, params) or state["high"] is None:
        return None
    width = state["high"] - state["low"]
    if width <= 0:
        return None
    edge = params["extension"] * width
    side = (1 if bar[C] > state["high"] + edge
            else -1 if bar[C] < state["low"] - edge else None)
    return -side if side and params["direction"] == "fade" else side


GROUP = 'structure'
FAMILY = Family(ib_signal, lambda p, g: {
        "direction": ("breakout", "fade"), "ib_minutes": (60, 120),
        "extension": (0.0, .25), "last_entry_minute": g["last"], **g["common"]},
        scope="intraday")
