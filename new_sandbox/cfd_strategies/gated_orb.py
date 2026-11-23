"""gated_orb: one strategy (group `gate`)."""
from new_sandbox.cfd_symbol_window_tf import (  # noqa: F401
    C,
)
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    _late,
    gate_accepts,
    gate_reads,
)


def gated_orb_signal(index, bars, ctx, params, _state):
    """The opening-range break, taken only when a second reading agrees.

    NOT `orb` WITH THE `trend` AXIS SET. That axis is `price > EMA`, which on a
    breakout bar is very nearly implied by the breakout itself -- a close above
    the opening range on a normal day is usually a close above a slow average --
    so the filter refuses almost nothing and the two cells are close to the same
    trade. Every gate here is orthogonal to price level by construction: `adx`
    reads how ORDERED the move has been, `obv` whether volume went with it,
    `rvol` whether the session was busy at all, `relative` whether the index did
    it too. Those disagree with the breakout constantly, and the bars they refuse
    are the whole experiment.

    The range comes from the `opening` block rather than from signal state. `orb`
    accumulates its own and is therefore wrong on any day where a position was
    still open during the first bars -- the engine does not call a signal then,
    so the range it measures is a short one.
    """
    day, minute = ctx["day"][index], ctx["minute"][index]
    window = ctx["opening"][1].get(day)
    if window is None or _late(ctx, bars[index], params):
        return None
    if minute < ctx["cfg"]["session"][0] + ctx["bar_minutes"]:
        return None
    top, bottom = window
    close = bars[index][C]
    side = 1 if close > top else -1 if close < bottom else None
    if side is None:
        return None
    if not gate_accepts(params["gate"], index, bars, ctx, side, params["polarity"]):
        return None
    return side


GROUP = 'gate'
FAMILY = Family(gated_orb_signal, lambda p, g: {
        "gate": g["gates"], "polarity": ("confirm", "oppose"),
        "last_entry_minute": g["last"], **g["common"]},
        scope="intraday", reads=gate_reads() + ("opening",))
