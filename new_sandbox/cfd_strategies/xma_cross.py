"""xma_cross: one strategy (group `xma`)."""
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    MA_KINDS,
    _late,
)


def xma_cross_signal(index, bars, ctx, params, _state):
    """A fast average crossing a slow one, where the AVERAGE TYPE is the axis.

    Not `ma_cross` with more settings. `ma_cross` fires when an EMA pair crosses
    and that is one statement about lag; `lsma` extrapolates and turns before
    price does, `kama` freezes when the path gets noisy and refuses to cross at
    all, `hma` crosses early and then crosses back. On the same periods these
    produce genuinely different entry SETS, not the same entries shifted -- so
    which type wins is itself the finding, and the answer "none of them" is the
    most likely and most useful one.

    EMA is excluded from the axis because `ma_cross` already is that cell.
    """
    if index == 0:
        return None
    table = ctx["xma"][params["kind"]]
    fast, slow = table[params["fast"]], table[params["slow"]]
    if (fast[index] is None or slow[index] is None
            or fast[index - 1] is None or slow[index - 1] is None):
        return None
    if _late(ctx, bars[index], params):
        return None
    now = fast[index] - slow[index]
    before = fast[index - 1] - slow[index - 1]
    side = 1 if before <= 0 < now else -1 if before >= 0 > now else None
    return -side if side and params["direction"] == "fade" else side


GROUP = 'xma'
FAMILY = Family(xma_cross_signal, lambda p, g: {
        "direction": ("breakout", "fade"), "kind": tuple(MA_KINDS),
        "fast": p["xma_fast"], "slow": p["xma_slow"],
        "last_entry_minute": g["last"], **g["common"]}, reads=("xma",))
