"""gated_fade: one strategy (group `gate`)."""
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    _late,
    fade_side,
    gate_accepts,
    gate_reads,
)


def gated_fade_signal(index, bars, ctx, params, _state):
    """A mean-reversion entry, taken only when a second reading agrees.

    THE ASYMMETRY WITH THE BREAKOUT FAMILIES IS THE HYPOTHESIS. A confirmer that
    helps a breakout is saying "this move is real"; the same confirmer on a fade
    is saying "this move is real, so do not fade it" -- which means `confirm` and
    `oppose` should swap sign between `gated_donchian` and this family if the
    gates are reading anything at all. They are the same eight readings and the
    same two polarities on purpose, so that swap is directly checkable rather
    than a story told afterwards.
    """
    side = fade_side(params["trigger"], index, bars, ctx)
    if side is None or _late(ctx, bars[index], params):
        return None
    if not gate_accepts(params["gate"], index, bars, ctx, side, params["polarity"]):
        return None
    return side


GROUP = 'gate'
FAMILY = Family(gated_fade_signal, lambda p, g: {
        "trigger": g["fades"], "gate": g["gates"],
        "polarity": ("confirm", "oppose"),
        "last_entry_minute": g["last"], **g["common"]}, reads=gate_reads())
