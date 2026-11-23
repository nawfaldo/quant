"""half_life: one strategy (group `adaptive`)."""
import math
from new_sandbox.cfd_symbol_window_tf import (  # noqa: F401
    C,
)
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    _late,
    present,
)


def half_life_signal(index, bars, ctx, params, _state):
    """A z-score whose lookback is the ESTIMATED mean-reversion half-life.

    `zscore` takes its period from a fixed tuple and the search picks whichever
    of three paid. This regresses the one-bar change on the level -- the
    Ornstein-Uhlenbeck fit -- and uses the half-life that comes out as its own
    lookback, re-measured every bar. On the same series it therefore uses a
    twelve-bar window in a fast-reverting stretch and a two-hundred-bar window
    in a slow one, and no single cell of `zscore` does both.

    IT ALSO REFUSES WHERE `zscore` CANNOT. When the fitted coefficient is not
    negative the series is not reverting at all, and the reading is `None` --
    so this family is silent through every trending stretch by construction,
    where `zscore` computes a perfectly well-defined deviation from a mean the
    price is walking away from and trades it. That is the single largest
    behavioural difference between them and it is not a tuning choice.

    Served from prefix sums, so the adaptive window costs two subtractions
    rather than a loop -- the `prefix` block exists for this family alone.
    """
    life = ctx["halflife"][params["period"]][index]
    if not present(life):
        return None
    if _late(ctx, bars[index], params):
        return None
    span = max(2, int(round(life * params["multiple"])))
    if index < span:
        return None
    total = ctx["prefix_sum"]
    square = ctx["prefix_square"]
    start = index + 1 - span
    mean = (total[index + 1] - total[start]) / span
    variance = (square[index + 1] - square[start]) / span - mean * mean
    if variance <= 1e-12:
        return None
    sigma = math.sqrt(variance)
    z = (bars[index][C] - mean) / sigma
    threshold = params["threshold_z"]
    side = -1 if z >= threshold else 1 if z <= -threshold else None
    if side is None:
        return None
    return -side if params["direction"] == "follow" else side


GROUP = 'adaptive'
FAMILY = Family(half_life_signal, lambda p, g: {
        "direction": ("fade", "follow"), "period": p["halflife"],
        "multiple": (1.0, 2.0), "threshold_z": (1.5, 2.5),
        "last_entry_minute": g["last"], **g["common"]},
        reads=("halflife", "prefix"))
