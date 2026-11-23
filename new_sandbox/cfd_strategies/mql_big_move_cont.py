"""mql_big_move_cont: creator strategy (`marlon_quantlab`), from `sandbox/research/tt_marlon_quantlab.py`."""
from __future__ import annotations

import numpy

from new_sandbox.cfd_context import (  # noqa: F401
    atr,
    base,
    creator_family,
    sma_array,
)


NAN = float("nan")


def big_move_cont(bars, ctx, p):
    """"Does a big move tend to keep going or reverse?" / "I tested trading
    AGAINST the trend": a bar whose close-to-close move exceeds `big` x ATR
    (he found continuation past 1.5 ATR, stronger with size) and, with
    `vol` 1, volume above 2x its 20-bar average (+0.34R over the next 30
    minutes in-sample, weaker out of sample) -> trade WITH the move, out
    after ~30 minutes (`time_`)."""
    b = base(bars, ctx)
    c, v = b["c"], b["v"]
    a = atr(bars, ctx, 14)
    a_prev = numpy.concatenate(([NAN], a[:-1]))
    mv = numpy.concatenate(([0.0], numpy.diff(c)))
    va = numpy.concatenate(([NAN], sma_array(v, 20)[:-1]))
    big = numpy.abs(mv) > p["big"] * a_prev
    if p["vol"]:
        big &= v > 2.0 * va
    sig = numpy.where(big, numpy.sign(mv), 0).astype(numpy.int8)
    mins = b["L"]["minute"]
    last = p.get("last_entry_minute", 10 ** 6)
    out = {}
    for i in numpy.flatnonzero(sig).tolist():
        A = a[i]
        if A > 0 and mins[i] <= last:
            out[i] = (int(sig[i]), p["stop_atr"] * A, None)
    return out


GROUP = 'marlon_quantlab'
FAMILY = creator_family('mql_big_move_cont', *(big_move_cont, lambda g: {
        "big": (1.5, 2.5), "vol": (1, 0), "stop_atr": (1.0, 1.5),
        "exit_mode": ("time_6", "time_2", "rr_1"),
        "last_entry_minute": g["last"]}, False, None))
