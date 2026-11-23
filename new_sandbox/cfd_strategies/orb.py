"""orb: one strategy (group `core`)."""
from new_sandbox.cfd_symbol_window_tf import (  # noqa: F401
    C,
    H,
    L,
    TS,
)
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
)


def orb_signal(index, bars, ctx, params, state):
    bar, opened = bars[index], ctx["cfg"]["session"][0]
    day, minute = bar[TS] // 86_400, bar[TS] % 86_400 // 60
    if state.get("day") != day:
        state.clear()
        state.update(day=day, high=None, low=None)
    end = opened + 30 * params["range_bars"]
    if minute < end:
        state["high"] = bar[H] if state["high"] is None else max(state["high"], bar[H])
        state["low"] = bar[L] if state["low"] is None else min(state["low"], bar[L])
        return None
    if minute > params["last_entry_minute"] or state["high"] is None:
        return None
    atr = ctx["atr"][index]
    if not atr:
        return None
    upper = state["high"] + params["breakout_atr"] * atr
    lower = state["low"] - params["breakout_atr"] * atr
    side = 1 if bar[C] > upper else (-1 if bar[C] < lower else None)
    return -side if side and params["direction"] == "fade" else side


GROUP = 'core'
FAMILY = Family(orb_signal, lambda p, g: {
        "direction": ("breakout", "fade"), "range_bars": (1, 2),
        "breakout_atr": (0.0, .25), "last_entry_minute": g["last"], **g["common"]},
        scope="intraday")
