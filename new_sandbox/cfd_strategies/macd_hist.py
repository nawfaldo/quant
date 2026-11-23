"""macd_hist: one strategy (group `oscillator`)."""
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    _late,
)


def macd_hist_signal(index, bars, ctx, params, _state):
    """The MACD HISTOGRAM turning, not the lines crossing.

    A line cross is `ma_cross` at different periods. The histogram is the gap
    between the two averages, so its turn says that gap has stopped widening --
    an acceleration reading that necessarily comes BEFORE the cross and is
    frequently followed by no cross at all. Those bars, where momentum rolled
    over without the averages ever changing places, are the ones no existing
    family sees.
    """
    if index < 2:
        return None
    histogram = ctx["macd_hist"][params["macd_set"]]
    now, before = histogram[index], histogram[index - 1]
    if now is None or before is None:
        return None
    if _late(ctx, bars[index], params):
        return None
    line = ctx["macd_line"][params["macd_set"]][index]
    if line is None:
        return None
    side = None
    if params["level"] == "zero":
        side = 1 if before <= 0 < now else -1 if before >= 0 > now else None
    else:
        earlier = histogram[index - 2]
        if earlier is None:
            return None
        # A turn in the histogram while it is still on one side of zero: the
        # gap has peaked. This is the reading a cross cannot reach.
        if earlier < before > now and line > 0:
            side = -1
        elif earlier > before < now and line < 0:
            side = 1
    return -side if side and params["direction"] == "fade" else side


GROUP = 'oscillator'
FAMILY = Family(macd_hist_signal, lambda p, g: {
        "direction": ("breakout", "fade"), "macd_set": p["macd"],
        "level": ("zero", "turn"), "last_entry_minute": g["last"], **g["common"]}, reads=("macd",))
