"""confluence: one strategy (group `combo`)."""
from new_sandbox.cfd_symbol_window_tf import (  # noqa: F401
    C,
)
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    _late,
    fade_side,
    gate_opinion,
    present,
)


#: The two ballots `confluence` counts. Each pool is five readings that answer
#: the SAME question in five different ways, which is what makes a vote over it
#: meaningful -- a vote over five unrelated questions is just a noisier version
#: of whichever one dominates.
CONFLUENCE_POOLS = {
    "trend": ("rsi", "macd", "supertrend", "obv", "higher_tf"),
    "exhaustion": ("rsi_extreme", "zscore", "vwap_dev", "wick_rej", "range_pos"),
}


def pool_view(name, index, bars, ctx):
    """One ballot: 1, -1, 0 for no view, `None` for unreadable.

    Trend members are signed as a BIAS and exhaustion members as the side the
    fade would take, so both pools count in the same direction and `net` means
    the same thing in either.
    """
    if name in ("rsi", "macd", "supertrend", "obv"):
        return gate_opinion(name, index, bars, ctx)
    p = ctx["periods"]
    if name == "higher_tf":
        # A five-session return: the coarsest reading in the study that does not
        # require a second bar table, and the only pool member that can disagree
        # with all four oscillators at once because it does not smooth.
        span = 5 * p["unit"]
        if index < span:
            return None
        before = bars[index - span][C]
        if before <= 0:
            return None
        move = bars[index][C] / before - 1.0
        return 1 if move > 0 else -1 if move < 0 else 0
    if name == "range_pos":
        top, bottom = ctx["session_high"][index], ctx["session_low"][index]
        if not present(top) or not present(bottom) or top <= bottom:
            return None
        where = (bars[index][C] - bottom) / (top - bottom)
        return -1 if where > 0.8 else 1 if where < 0.2 else 0
    if name == "wick_rej":
        upper, lower = ctx["wick_upper"][index], ctx["wick_lower"][index]
        if not present(upper) or not present(lower):
            return None
        if upper >= 0.5 and upper > lower:
            return -1
        if lower >= 0.5 and lower > upper:
            return 1
        return 0
    value = fade_side(name, index, bars, ctx)
    return 0 if value is None else value


def confluence_signal(index, bars, ctx, params, _state):
    """Five readings vote; trade the margin when it is wide enough.

    THE ONE FAMILY HERE THAT CANNOT BE WRITTEN AS A FILTER. Every gated family is
    `A and B`, so its trades are a subset of A's. A vote of two out of five fires
    on bars where NO single member is at an extreme -- three mild agreements,
    none of which any standalone family would have traded -- and it also refuses
    bars where one member is screaming and the other four are flat, which is
    exactly where `rsi`, `zscore` and `wick` all enter. The overlap with any one
    of them is small by construction rather than by tuning.

    `mode` is the crowding question, and it is worth its two cells: when every
    reading agrees, is that a trend to join or a trade everybody is already in?
    The study has no other family that can even ask. `regime_switch` picks
    between momentum and reversion from the variance ratio, which is a statement
    about the price path, not about how many indicators point the same way.

    Three readable ballots are required, so a pool that has half degraded --
    `vwap_dev` on a daily bar, `range_pos` where a session barely exists -- fails
    to a refusal rather than to a two-member vote wearing a five-member name.
    """
    if _late(ctx, bars[index], params):
        return None
    views = [pool_view(name, index, bars, ctx)
             for name in CONFLUENCE_POOLS[params["pool"]]]
    counted = [v for v in views if v is not None]
    if len(counted) < 3:
        return None
    net = sum(counted)
    if abs(net) < params["votes"]:
        return None
    side = 1 if net > 0 else -1
    return side if params["mode"] == "follow" else -side


GROUP = 'combo'
FAMILY = Family(confluence_signal, lambda p, g: {
        "pool": tuple(CONFLUENCE_POOLS), "votes": (2, 3),
        "mode": ("follow", "fade"),
        "last_entry_minute": g["last"], **g["common"]},
        reads=("macd", "supertrend", "obv", "wick"))
