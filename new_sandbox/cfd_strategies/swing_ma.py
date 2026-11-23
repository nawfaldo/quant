"""swing_ma: one strategy (group `swing`)."""
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
)


def swing_ma_signal(index, bars, ctx, params, _state):
    """A multi-day moving-average cross, held through the close."""
    if index == 0:
        return None
    fast, slow = ctx["fast"][params["fast"]], ctx["slow"][params["slow"]]
    if fast[index] is None or slow[index] is None or fast[index - 1] is None \
            or slow[index - 1] is None:
        return None
    now = fast[index] - slow[index]
    before = fast[index - 1] - slow[index - 1]
    side = 1 if before <= 0 < now else -1 if before >= 0 > now else None
    return -side if side and params["direction"] == "fade" else side


GROUP = 'swing'
FAMILY = Family(swing_ma_signal, lambda p, g: {
        "direction": ("breakout", "fade"), "fast": p["fast"], "slow": p["slow"],
        **g["swing"]}, hold="swing")
