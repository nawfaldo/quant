"""cusum: one strategy (group `adaptive`)."""
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    _late,
)


def cusum_signal(index, bars, ctx, params, _state):
    """A threshold on ACCUMULATED deviation, which resets after every event.

    Every breakout family in this module fires when one reading crosses one
    level, so a move made of twenty small steps in the same direction is
    invisible to all of them until it happens to clear a channel. The CUSUM
    filter accumulates the returns since its last event and fires when the
    running sum exceeds a volatility-scaled threshold -- so it fires on that
    move, at the point where it became a move, on a bar which by construction is
    not an extreme of anything.

    THE RESET IS WHAT MAKES IT AN EVENT SAMPLER RATHER THAN ANOTHER OSCILLATOR.
    The same drift cannot fire it twice without an intervening retracement, so
    its trades are spaced by market structure instead of by a bar count -- which
    is precisely the property `donchian`, `zscore` and every threshold rule here
    lack, and the reason Lopez de Prado uses it to sample events rather than to
    generate them.

    The disagreement with `donchian` is easy to name: on the twentieth small
    step of a grind, `donchian` is silent because no channel broke and this
    fires. On the bar where a spike clears a 20-session high, `donchian` fires
    and this has already fired, ten bars earlier and forty basis points better.
    """
    events = ctx["cusum"][params["multiple"]]
    side = events[index]
    if not side:
        return None
    if _late(ctx, bars[index], params):
        return None
    return -side if params["direction"] == "fade" else side


GROUP = 'adaptive'
FAMILY = Family(cusum_signal, lambda p, g: {
        "direction": ("breakout", "fade"), "multiple": p["cusum"],
        "last_entry_minute": g["last"], **g["common"]}, reads=("cusum",))
