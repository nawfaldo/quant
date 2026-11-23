"""fracdiff: one strategy (group `filter`)."""
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    _late,
    present,
)


def fracdiff_signal(index, bars, ctx, params, _state):
    """A stationary series that KEEPS its memory, z-scored.

    `zscore` is the family to hold this against and the difference is structural
    rather than parametric. A z-score subtracts a rolling mean, which is a full
    difference of a smoothed series: beyond the window it has forgotten
    everything. A fractional difference of order d in (0, 1) is the continuum
    between a price and a return -- stationary enough to threshold, with weights
    that decay as a POWER LAW rather than being truncated, so the reading still
    carries information from hundreds of bars back.

    So they disagree in one specific and very common situation: after a long
    slow drift. The z-score's mean has followed the drift and reports no
    deviation at all, and the fractional difference has not forgotten where the
    series started and reports a large one. Every slow trend in the sample is a
    bar on which `zscore` is silent and this is not.

    Verified numerically: at d -> 1 the series converges on the one-bar log
    return, and at d -> 0 it keeps the level -- so the axis really is the
    continuum it claims to be and not two arbitrary transforms.
    """
    order = params["order"]
    value = ctx["fracdiff"][order][index]
    mean = ctx["fracdiff_mean"][order][index]
    sigma = ctx["fracdiff_sigma"][order][index]
    if not present(value) or not present(mean) or not present(sigma):
        return None
    if sigma <= 0:
        return None
    if _late(ctx, bars[index], params):
        return None
    z = (value - mean) / sigma
    threshold = params["threshold_z"]
    side = -1 if z >= threshold else 1 if z <= -threshold else None
    if side is None:
        return None
    return -side if params["direction"] == "follow" else side


GROUP = 'filter'
FAMILY = Family(fracdiff_signal, lambda p, g: {
        "direction": ("fade", "follow"), "order": p["fracdiff"],
        "threshold_z": (1.5, 2.5), "last_entry_minute": g["last"],
        **g["common"]}, reads=("fracdiff",))
