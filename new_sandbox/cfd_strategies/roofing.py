"""roofing: one strategy (group `filter`)."""
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    _late,
    present,
)


def roofing_signal(index, bars, ctx, params, _state):
    """A zero crossing of Ehlers' BANDPASS -- one time scale, isolated.

    EVERY OTHER FILTER IN THIS MODULE IS A LOWPASS. Six moving averages span a
    lag spectrum and all six answer one question: what is left when the fast
    wiggles are removed. None can remove the SLOW component, so no cell of
    `xma_cross`, `ma_cross` or `linreg_trend` can state "price is high relative
    to the last two days, and that has nothing to do with the six-month trend".
    Subtracting a moving average is the naive detrend and it leaks: an SMA has a
    ragged frequency response, so the difference still carries trend energy.

    The roofing filter removes both ends properly -- a two-pole Butterworth
    highpass at the slow edge, Ehlers' SuperSmoother at the fast one -- and what
    is left has zero mean by construction. Verified: fed a pure linear ramp, the
    output is 0.0000 to four decimals, which is what "the trend is genuinely
    gone" looks like and is not true of any average-difference in this module.

    So the disagreement is concrete: during a strong uptrend with a shallow
    pullback, `ma_cross` and `xma_cross` are long and stay long, and this crosses
    below zero and goes short -- because the pullback IS the signal at the band
    it is tuned to, and the trend it is being measured against has been filtered
    out rather than subtracted approximately.
    """
    pair = params["band"]
    line = ctx["roofing"][pair]
    value = line[index]
    if not present(value) or index < 1:
        return None
    previous = line[index - 1]
    if not present(previous):
        return None
    if _late(ctx, bars[index], params):
        return None
    # A CROSSING, not a level. The filter's amplitude is in price units and
    # therefore symbol-specific and regime-specific; its sign change is not, and
    # it is the only event in the series that means the same thing everywhere.
    side = (1 if previous <= 0.0 < value
            else -1 if previous >= 0.0 > value else None)
    if side is None:
        return None
    # The band's own amplitude has to be worth trading. Scaled by ATR so the
    # gate means the same thing at every timeframe and on every symbol -- the
    # same convention every threshold in the module uses.
    atr = ctx["atr"][index]
    if not atr or not present(atr):
        return None
    recent = [abs(v) for v in line[max(0, index - 20):index + 1] if present(v)]
    if not recent or max(recent) < params["amplitude_atr"] * atr:
        return None
    return -side if params["direction"] == "fade" else side


GROUP = 'filter'
FAMILY = Family(roofing_signal, lambda p, g: {
        "direction": ("breakout", "fade"), "band": p["roof"],
        "amplitude_atr": (.25, .75), "last_entry_minute": g["last"],
        **g["common"]}, reads=("roofing",))
