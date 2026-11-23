"""tsmom_session: each session traded in the direction of the market's own past
return (group `trend`).

PAPERS. Moskowitz, Ooi & Pedersen (2012), "Time Series Momentum", JFE (SSRN
2089463): across 58 futures, the sign of an instrument's own past 1-12 month
return predicts its next return; positions are scaled to constant volatility.
Barroso & Santa-Clara (2015), "Momentum Has Its Moments", JFE, and Moreira &
Muir (2017), "Volatility-Managed Portfolios", JF: momentum's losses come in
high-volatility states, so cutting exposure when volatility is high raises
its Sharpe ratio.

RULE. After the session's first bar, go long if the close `look` sessions ago
is below the last close, short if above; flat at the session close. A prop
account cannot carry a 12-month position, so the trend is harvested one
session at a time (in the `offhour` window that is nearly the whole day).

IMPROVEMENT. `confirm` = `calm` trades only while short-run volatility is below
its long-run level (the volatility-managed version); `none` is the plain rule.
The stop is `stop_dr` x the average daily range, so size is already scaled to
constant volatility as in the paper.
"""
from __future__ import annotations

import math

import numpy

from new_sandbox.cfd_context import (  # noqa: F401
    base,
    cached,
    creator_family,
)

NAN = float("nan")


def _risk(ctx):
    return cached(ctx, "s2_risk", lambda: numpy.array(
        [NAN if r is None else r for r in ctx["risk"]], dtype=float))


def tsmom_session(bars, ctx, p):
    b = base(bars, ctx)
    c = b["c"]
    starts = numpy.flatnonzero(b["first"])
    ends = numpy.append(starts[1:], b["n"])
    close = c[ends - 1]                       # each session's last close
    risk, calm = _risk(ctx), ctx["calm"]
    look = p["look"]
    out = {}
    for d in range(look + 1, len(starts)):
        i = int(starts[d])
        past, last = close[d - 1 - look], close[d - 1]
        if not (past > 0) or last == past:
            continue
        if p["confirm"] == "calm" and calm[i] is not True:
            continue
        dist = p["stop_dr"] * risk[i]
        if dist > 0 and math.isfinite(dist):
            out[i] = (1 if last > past else -1, float(dist), None)
    return out


GROUP = 'trend'
FAMILY = creator_family('tsmom_session', tsmom_session, (lambda g: {
        "look": (21, 63, 252), "confirm": ("none", "calm"),
        "stop_dr": (1.0, 2.0),
        "exit_mode": ("signal",), "last_entry_minute": (1440,)}))
