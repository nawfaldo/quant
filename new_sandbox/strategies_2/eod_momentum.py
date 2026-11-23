"""eod_momentum: the last stretch of the session follows the rest of the day
(group `intraday_momentum`).

PAPERS. Gao, Han, Li & Zhou (2018), "Market Intraday Momentum", JFE (SSRN
2440866): the first half-hour return of the S&P 500, measured from the prior
close, predicts the last half hour. Baltussen, Da, Lammers & Martens (2021),
"Hedging Demand and Market Intraday Momentum", JFE (SSRN 3760365): on 60+
futures in equities, bonds, commodities and currencies, 1974-2020, the return
from the prior close to the last half hour predicts the last half hour. The
cause is hedging that must be done before the close (option gamma, leveraged
ETFs), so it is stronger the bigger the day's move.

IMPROVEMENT over the papers' "always trade the sign":
  `thr`     only days whose move so far is at least `thr` x the average daily
            range (the hedging flow scales with the move)
  `filter`  `first` also asks the opening half hour to agree (Gao et al.: both
            legs agreeing is the stronger signal)
  `mode`    the anchor of "the day so far": the prior session's `close` (the
            papers) or today's session `open` (a 24-hour market has no close)
  `lead`    minutes before the close the position is opened (30 or 60; one
            or two bars at 60m)

Exit: the session close (the engine's flatten). Stop `stop_dr` x daily range.
"""
from __future__ import annotations

import math

import numpy

from new_sandbox import cfd_symbol_window_tf as tf
from new_sandbox.cfd_context import (  # noqa: F401
    base,
    cached,
    creator_family,
)

NAN = float("nan")


def _risk(ctx):
    return cached(ctx, "s2_risk", lambda: numpy.array(
        [NAN if r is None else r for r in ctx["risk"]], dtype=float))


def eod_momentum(bars, ctx, p):
    b = base(bars, ctx)
    n, c, o, bar = b["n"], b["c"], b["o"], b["bar"]
    first = b["first"]
    idx = numpy.cumsum(first) - 1
    starts = numpy.flatnonzero(first)
    ends = numpy.append(starts[1:], n)
    if p["mode"] == "close":
        last_close = c[ends - 1]
        anchor = numpy.full(n, NAN)
        anchor[idx >= 1] = last_close[idx[idx >= 1] - 1]
    else:
        anchor = o[b["dstart"]]
    # the opening half hour: the close of the bar that ends 30 minutes in
    opening = numpy.full(len(starts), NAN)
    half = max(1, 30 // bar)
    for d, (s, e) in enumerate(zip(starts, ends)):
        if e - s >= half:
            opening[d] = c[s + half - 1]
    closed = 1440 if b["close_min"] == 1439 else b["close_min"]
    # the bar that ENDS `lead` minutes before the close; it fills at that moment
    at = numpy.flatnonzero(b["minute"] == closed - p["lead"] - bar)
    risk = _risk(ctx)
    out = {}
    for i in at.tolist():
        a, r = anchor[i], risk[i]
        if not (a > 0) or not (r > 0) or not math.isfinite(r):
            continue
        move = c[i] - a
        if move == 0 or abs(move) < p["thr"] * r:
            continue
        side = 1 if move > 0 else -1
        if p["filter"] == "first":
            early = opening[idx[i]] - a
            if not math.isfinite(early) or early * side <= 0:
                continue
        out[i] = (side, float(p["stop_dr"] * r), None)
    return out


GROUP = 'intraday_momentum'
FAMILY = creator_family('eod_momentum', eod_momentum, (lambda g: {
        "lead": (max(30, tf.BAR_MINUTES), max(60, 2 * tf.BAR_MINUTES)),
        "thr": (0.0, 0.25, 0.5),
        "mode": ("close", "open"), "filter": ("none", "first"),
        "stop_dr": (0.5,), "exit_mode": ("signal",),
        "last_entry_minute": (1440,)}))
