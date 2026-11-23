"""cci: one strategy (group `oscillator`)."""
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    _late,
)


def cci_signal(index, bars, ctx, params, _state):
    """CCI past a threshold: a z-score with a MEAN-ABSOLUTE denominator.

    The distinction is not cosmetic on a fat-tailed series. A squared
    denominator is dominated by the single largest move in its window, so for
    the whole window after a shock `zscore` reads "nothing is extreme any more"
    while `cci` keeps its scale and keeps firing. Those are different days, and
    which of the two is right about them is precisely the question.
    """
    value = ctx["cci"][params["period"]][index]
    if value is None:
        return None
    if _late(ctx, bars[index], params):
        return None
    threshold = params["threshold"]
    side = -1 if value > threshold else 1 if value < -threshold else None
    return -side if side and params["direction"] == "follow" else side


GROUP = 'oscillator'
FAMILY = Family(cci_signal, lambda p, g: {
        "direction": ("fade", "follow"), "period": p["cci"],
        "threshold": (100.0, 150.0, 200.0),
        "last_entry_minute": g["last"], **g["common"]}, reads=("cci",))
