"""kendall: one strategy (group `pathstat`)."""
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    _late,
    present,
)


def kendall_signal(index, bars, ctx, params, _state):
    """A monotone trend test one outlier cannot move.

    `linreg_trend` reads a least-squares slope, which is a weighted mean, and a
    weighted mean is dominated by its largest term. Mann-Kendall counts only the
    SIGN of every pairwise comparison in the window, so a violent bar
    contributes at most its share of the count.

    Measured on a 300-bar series that ground steadily upward and then gapped 20%
    down on the last bar: this fell from z = 21.03 to 20.61, a 2.0% loss, while
    the least-squares slope over the same window lost 6.9% -- three times as
    much of its value from one bar. The gap is stated at its measured size
    rather than at the size the argument would prefer: a first draft of this
    docstring said "unchanged", and the test written to pin it failed. One
    outlier at the END of a 200-bar regression has only moderate leverage, so
    three times is what a single event buys. It widens with the number of
    outliers, which is what a contaminated month actually looks like.

    The z-score is also directly interpretable as significance, which no other
    trend reading here is -- so `threshold` is stated in sigma and 2.0 means the
    conventional thing rather than being a number found by search.
    """
    period = params["period"]
    value = ctx["kendall"][period][index]
    if not present(value):
        return None
    if _late(ctx, bars[index], params):
        return None
    threshold = params["threshold"]
    side = 1 if value >= threshold else -1 if value <= -threshold else None
    if side is None:
        return None
    return -side if params["direction"] == "fade" else side


GROUP = 'pathstat'
FAMILY = Family(kendall_signal, lambda p, g: {
        "direction": ("breakout", "fade"), "period": p["kendall"],
        "threshold": (2.0, 3.5), "last_entry_minute": g["last"],
        **g["common"]}, reads=("kendall",))
