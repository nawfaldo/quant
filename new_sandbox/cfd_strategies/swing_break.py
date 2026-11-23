"""swing_break: one strategy (group `geometry`)."""
from new_sandbox.cfd_symbol_window_tf import (  # noqa: F401
    C,
)
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    _late,
)


def swing_break_signal(index, bars, ctx, params, _state):
    """A close through the last CONFIRMED fractal pivot.

    Not `donchian`. A rolling extreme updates the instant a new high prints, so
    its level is always the most recent one; a swing high is a level the market
    turned away from and then failed to reclaim for `wing` bars, so it can sit
    well BELOW the running high and be broken while no new channel high is made.
    Those bars are the entire difference, and they are the ones where price is
    reclaiming ground rather than extending.
    """
    bar = bars[index]
    wing = params["wing"]
    top, bottom = ctx["pivot_high"][wing][index], ctx["pivot_low"][wing][index]
    if top is None or bottom is None:
        return None
    if _late(ctx, bar, params):
        return None
    side = 1 if bar[C] > top else -1 if bar[C] < bottom else None
    return -side if side and params["direction"] == "fade" else side


GROUP = 'geometry'
FAMILY = Family(swing_break_signal, lambda p, g: {
        "direction": ("breakout", "fade"), "wing": p["wing"],
        "last_entry_minute": g["last"], **g["common"]}, reads=("pivots",))
