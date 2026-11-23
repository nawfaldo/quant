"""linreg_trend: one strategy (group `regime`)."""
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    _late,
)


def linreg_trend_signal(index, bars, ctx, params, _state):
    """A least-squares slope that is BOTH steep enough and well fitted enough.

    The only family that separates direction from conviction. `momentum` reads
    net displacement, so a violent chop that ends higher passes it; this one
    demands that the path was close to a straight line as well, which is a
    different set of days entirely. Requiring both is the point -- either half
    alone is already covered.
    """
    period = params["period"]
    slope = ctx["slope"][period][index]
    fit = ctx["fit"][period][index]
    risk = ctx["risk"][index]
    if slope is None or fit is None or not risk:
        return None
    if _late(ctx, bars[index], params):
        return None
    if fit < params["min_fit"]:
        return None
    move = slope * period / risk
    threshold = params["slope"]
    side = 1 if move > threshold else -1 if move < -threshold else None
    return -side if side and params["direction"] == "fade" else side


GROUP = 'regime'
FAMILY = Family(linreg_trend_signal, lambda p, g: {
        "direction": ("breakout", "fade"), "period": p["linreg"],
        "slope": (.5, 1.5), "min_fit": (.3, .6),
        "last_entry_minute": g["last"], **g["common"]}, reads=("linreg",))
