"""stochastic: one strategy (group `oscillator`)."""
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    _late,
)


def stochastic_signal(index, bars, ctx, params, _state):
    """%K crossing %D while both sit in the outer band of the RANGE.

    Where a z-score divides by dispersion, this divides by the range, and the
    two come apart hardest after a shock: one violent bar inflates a z-score's
    denominator so nothing reads extreme for a whole window, while the same bar
    MOVES a stochastic's boundary so every later close is measured against the
    new extreme. `rsi` has the same problem from the other side -- it saturates
    on a grind and never on a gap.
    """
    if index == 0:
        return None
    period = params["period"]
    fast, slow = ctx["stoch_fast"][period], ctx["stoch_slow"][period]
    if (fast[index] is None or slow[index] is None
            or fast[index - 1] is None or slow[index - 1] is None):
        return None
    if _late(ctx, bars[index], params):
        return None
    edge = params["threshold"]
    now = fast[index] - slow[index]
    before = fast[index - 1] - slow[index - 1]
    side = None
    if before <= 0 < now and fast[index] < 100.0 - edge:
        side = 1
    elif before >= 0 > now and fast[index] > edge:
        side = -1
    return -side if side and params["direction"] == "follow" else side


GROUP = 'oscillator'
FAMILY = Family(stochastic_signal, lambda p, g: {
        "direction": ("fade", "follow"), "period": p["stoch"],
        "threshold": (20.0, 30.0), "last_entry_minute": g["last"], **g["common"]}, reads=("stoch",))
