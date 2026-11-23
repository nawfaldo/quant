"""gated_donchian: one strategy (group `gate`)."""
from new_sandbox.cfd_symbol_window_tf import (  # noqa: F401
    C,
)
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    _late,
    gate_accepts,
    gate_reads,
    present,
)


def gated_donchian_signal(index, bars, ctx, params, _state):
    """The channel break, taken only when a second reading agrees.

    The multi-day counterpart to `gated_orb`, and the pair is the point: if
    gating helps one and not the other, the gate is timing the SESSION rather
    than the move, which is a different claim and a much weaker one.
    """
    channel = params["channel"]
    top, bottom = ctx["high"][channel][index], ctx["low"][channel][index]
    if not present(top) or not present(bottom) or _late(ctx, bars[index], params):
        return None
    close = bars[index][C]
    side = 1 if close > top else -1 if close < bottom else None
    if side is None:
        return None
    if not gate_accepts(params["gate"], index, bars, ctx, side, params["polarity"]):
        return None
    return side


GROUP = 'gate'
FAMILY = Family(gated_donchian_signal, lambda p, g: {
        "gate": g["gates"], "polarity": ("confirm", "oppose"),
        "channel": (4 * p["unit"], 20 * p["unit"]),
        "last_entry_minute": g["last"], **g["common"]}, reads=gate_reads())
