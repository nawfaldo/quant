"""level_confluence: one strategy (group `combo`)."""
from new_sandbox.cfd_symbol_window_tf import (  # noqa: F401
    C,
    H,
    L,
)
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    _late,
    present,
)


#: The level systems `level_confluence` looks for agreement between. Three
#: pairings rather than every pair, because the question is whether AGREEMENT
#: between independently derived systems matters -- and the two that both come
#: out of yesterday's bar are not independent enough to ask it with.
LEVEL_PAIRS = {"pivot_pdr": ("pivot", "pdr"),
               "pivot_vwap": ("pivot", "vwap"),
               "pdr_vwap": ("pdr", "vwap")}


def _level_pair(name, index, bars, ctx):
    """`(resistance, support)` from one level system, or `(None, None)`."""
    if name == "pivot":
        levels = ctx["floor_pivots"].get(ctx["day"][index])
        if levels is None:
            return None, None
        _pivot, r1, s1, _r2, _s2 = levels
        return r1, s1
    if name == "pdr":
        window = ctx["prior_range"].get(ctx["day"][index])
        return window if window else (None, None)
    line = ctx["vwap"]
    if line is None or not present(line[index]):
        return None, None
    # VWAP is one price acting as both sides: above it, the level price has to
    # hold; below it, the one it has to reclaim.
    return line[index], line[index]


def level_confluence_signal(index, bars, ctx, params, _state):
    """Two independent level systems landing on the same price.

    `floor_pivot` and `pdr` each trade their own level, and each is a
    single-source claim: R1 matters because floor traders used it, yesterday's
    high matters because it traded. This family only fires where two systems that
    were derived DIFFERENTLY agree to within a fraction of ATR -- a coincidence,
    and one that says nothing about either system's own merit. That is the
    hypothesis: a level several methods find is a level more people are watching,
    and confluence is the only thing here that can test it.

    It is also a natural rarity filter. Two systems agreeing within half an ATR
    happens on a minority of days, so this trades a fraction of what
    `floor_pivot` does -- which is the point, and also the reason its trade count
    has to be checked against the gate before its return is read at all.

    `direction` decides which claim about the cluster is being tested: `fade`
    says price turns there, `follow` says the level breaking is the event. They
    are mutually exclusive on the same bar, so the pair is a built-in control.
    """
    bar = bars[index]
    if ctx["daily"] or _late(ctx, bar, params):
        return None
    atr = ctx["atr"][index]
    if not atr or not present(atr):
        return None
    first, second = LEVEL_PAIRS[params["pair"]]
    up_a, down_a = _level_pair(first, index, bars, ctx)
    up_b, down_b = _level_pair(second, index, bars, ctx)
    if (not present(up_a) or not present(down_a)
            or not present(up_b) or not present(down_b)):
        return None
    edge = params["tolerance"] * atr
    follow = params["direction"] == "follow"
    if abs(up_a - up_b) <= edge:
        cluster = 0.5 * (up_a + up_b)
        if bar[H] >= cluster - edge:
            if follow and bar[C] > cluster:
                return 1
            if not follow and bar[C] < cluster:
                return -1
    if abs(down_a - down_b) <= edge:
        cluster = 0.5 * (down_a + down_b)
        if bar[L] <= cluster + edge:
            if follow and bar[C] < cluster:
                return -1
            if not follow and bar[C] > cluster:
                return 1
    return None


GROUP = 'combo'
FAMILY = Family(level_confluence_signal, lambda p, g: {
        "pair": tuple(LEVEL_PAIRS), "tolerance": (.25, .5),
        "direction": ("fade", "follow"),
        "last_entry_minute": g["last"], **g["common"]},
        scope="intraday", reads=("floor_pivots",))
