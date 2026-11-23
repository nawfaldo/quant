"""gated_swing: one strategy (group `gate`)."""
from new_sandbox.cfd_symbol_window_tf import (  # noqa: F401
    C,
)
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    gate_accepts,
    gate_reads,
    present,
)


def gated_swing_signal(index, bars, ctx, params, _state):
    """A gated entry that is HELD PAST THE CLOSE.

    The same question `swing_donchian` asks of `donchian` -- does the edge live
    in the entry or in the holding -- asked of the gate instead. A confirmer that
    only pays inside the session is a statement about intraday follow-through;
    one that pays over five days is a statement about the move it selected. The
    two are routinely confused, and running the identical gate vocabulary under
    both holding regimes is the only way to tell them apart here.

    No `last_entry_minute`: swing cells do not carry one, so `_late` is not
    called and must not be.
    """
    p = ctx["periods"]
    close = bars[index][C]
    if params["trigger"] == "donchian":
        channel = 20 * p["unit"]
        top, bottom = ctx["high"][channel][index], ctx["low"][channel][index]
        if not present(top) or not present(bottom):
            return None
        side = 1 if close > top else -1 if close < bottom else None
    else:
        if index == 0:
            return None
        fast, slow = ctx["fast"][p["fast"][0]], ctx["slow"][p["slow"][1]]
        if (not present(fast[index]) or not present(slow[index])
                or not present(fast[index - 1]) or not present(slow[index - 1])):
            return None
        now, before = fast[index] - slow[index], fast[index - 1] - slow[index - 1]
        side = 1 if before <= 0 < now else -1 if before >= 0 > now else None
    if side is None:
        return None
    if not gate_accepts(params["gate"], index, bars, ctx, side, params["polarity"]):
        return None
    return side


GROUP = 'gate'
FAMILY = Family(gated_swing_signal, lambda p, g: {
        "trigger": ("donchian", "ma"), "gate": g["gates"],
        "polarity": ("confirm", "oppose"), **g["swing"]},
        hold="swing", reads=gate_reads())
