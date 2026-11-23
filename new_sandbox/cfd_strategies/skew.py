"""skew: one strategy (group `regime`)."""
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
)


def skew_signal(index, bars, ctx, params, _state):
    """Rolling return skewness past a threshold, traded in a fixed direction.

    The third distribution moment, after level and dispersion, and the only
    family reading it. Sustained negative skew -- many small ups, occasional
    violent downs -- is a regime, not an event, so this fires on a state rather
    than on a bar. Direction has to be declared rather than derived, because
    skew has no sign convention that maps onto a trade, and declaring it is what
    makes the result readable.
    """
    period = ctx["periods"]["skew"][0]
    value = ctx["skew"][period][index]
    if value is None:
        return None
    threshold = params["threshold"]
    if params["mode"] == "negative" and value > -threshold:
        return None
    if params["mode"] == "positive" and value < threshold:
        return None
    return 1 if params["side"] == "long" else -1


GROUP = 'regime'
FAMILY = Family(skew_signal, lambda p, g: {
        "side": ("long", "short"), "mode": ("negative", "positive"),
        "threshold": (.3, .8), **g["swing"]}, hold="swing", reads=("skew",))
