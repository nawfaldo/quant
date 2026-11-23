"""entropy: one strategy (group `pathstat`)."""
from new_sandbox.cfd_symbol_window_tf import (  # noqa: F401
    C,
)
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    _late,
    present,
)


def entropy_signal(index, bars, ctx, params, _state):
    """Trade only when the ORDER of recent returns is unusually predictable.

    THE ONE READING IN THE STUDY THAT IS BLIND TO MAGNITUDE. Permutation entropy
    counts which of three consecutive returns was largest and nothing else, so
    doubling every return in the window leaves it unchanged. `efficiency` is its
    exact complement -- pure magnitude, blind to order -- and the two therefore
    disagree constantly: a stretch of alternating tiny moves has a near-zero
    efficiency ratio and a LOW entropy, because up-down-up-down is one pattern
    repeating and repetition is structure. `efficiency` calls that bar noise and
    refuses; this calls it the most structured bar of the week.

    `state` carries both sides because "low entropy is tradeable" is a
    hypothesis and not a fact. The published claim is that predictability is
    exploitable; the opposite cell -- trade only when the sequence looks random
    -- is the control for it, inside the same grid and at the same budget.
    """
    period = params["period"]
    value = ctx["entropy"][period][index]
    if not present(value):
        return None
    if _late(ctx, bars[index], params):
        return None
    ordered = value <= params["threshold"]
    if ordered != (params["state"] == "ordered"):
        return None
    lookback = ctx["periods"]["unit"]
    if index < lookback:
        return None
    move = bars[index][C] - bars[index - lookback][C]
    if move == 0:
        return None
    side = 1 if move > 0 else -1
    return -side if params["direction"] == "fade" else side


GROUP = 'pathstat'
FAMILY = Family(entropy_signal, lambda p, g: {
        "direction": ("breakout", "fade"), "period": p["entropy"],
        "threshold": (.85, .92), "state": ("ordered", "random"),
        "last_entry_minute": g["last"], **g["common"]}, reads=("entropy",))
