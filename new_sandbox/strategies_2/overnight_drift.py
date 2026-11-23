"""overnight_drift: buy US index futures into the European open, after a
sell-off (group `flow`).

PAPER. Boyarchenko, Larsen & Whelan (2023), "The Overnight Drift", Review of
Financial Studies 36(9) (SSRN 3546173): S&P 500 futures earn their overnight
return in the hour around the European open, 02:00-03:00 New York. Dealers who
absorbed selling at the US close carry the inventory overnight and are paid
for it when European buyers arrive, so the drift is LARGER after a day that
ended with selling, and close to nothing after a day of buying. The New York
Fed's 2026 follow-up ("The Disappearing Overnight Drift") finds the
unconditional drift flat in 2021-25 -- which is why the plain rule is the
control here, not the strategy.

RULE. Long, opened on the bar that closes at `start` minutes past midnight New
York (60 = 01:00, 120 = 02:00), held 60 or 120 minutes (the engine's `time_N`).

IMPROVEMENT. `drop` is the paper's own conditioning made into the entry: the
last US cash session (09:30-16:00) must have fallen by at least `drop` x its
own average absolute move over the last 20 sessions. -9 is the unconditional
(dead) rule, 0 any down day, 0.5 a clear sell-off.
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
CASH = (9 * 60 + 30, 16 * 60)             # New York
AVERAGE = 20


def _hold(minutes):
    """The engine's `time_N` exit for a hold of `minutes` at this bar size."""
    return f"time_{max(1, minutes // tf.BAR_MINUTES)}"


def _risk(ctx):
    return cached(ctx, "s2_risk", lambda: numpy.array(
        [NAN if r is None else r for r in ctx["risk"]], dtype=float))


def _cash_moves(bars, ctx):
    """`{New York epoch-day: z}`: each cash session's open-to-close move over
    the average absolute move of the 20 sessions before it."""
    def build():
        full = ctx.get("social_full")
        if full is None or not len(full["ts"]):
            return {}
        b = base(bars, ctx)
        ny = full["ts"] - b["shift"] * 3600
        day, minute = ny // 86400, (ny // 60) % 1440
        inside = (minute >= CASH[0]) & (minute < CASH[1])
        days, moves = [], []
        o, c = full["o"], full["c"]
        where = numpy.flatnonzero(inside)
        if not len(where):
            return {}
        cut = numpy.flatnonzero(numpy.diff(day[where])) + 1
        for chunk in numpy.split(where, cut):
            first, last = int(chunk[0]), int(chunk[-1])
            if o[first] > 0:
                days.append(int(day[first]))
                moves.append(c[last] / o[first] - 1.0)
        out = {}
        for k in range(AVERAGE, len(days)):
            scale = float(numpy.mean(numpy.abs(moves[k - AVERAGE:k])))
            if scale > 0:
                out[days[k]] = moves[k] / scale
        return out
    return cached(ctx, "s2_cash_moves", build)


def overnight_drift(bars, ctx, p):
    b = base(bars, ctx)
    ny = b["ts"] - b["shift"] * 3600
    minute = (ny // 60) % 1440
    at = numpy.flatnonzero((minute < p["start"]) & (minute + b["bar"] >= p["start"]))
    moves = _cash_moves(bars, ctx)
    risk = _risk(ctx)
    out = {}
    for i in at.tolist():
        # the last cash session that had closed by this bar
        day = int((ny[i] - CASH[1] * 60) // 86400)
        z = None
        for back in range(5):
            z = moves.get(day - back)
            if z is not None:
                break
        if z is None or z > -p["drop"]:
            continue
        dist = p["stop_dr"] * risk[i]
        if dist > 0 and math.isfinite(dist):
            out[i] = (1, float(dist), None)
    return out


GROUP = 'flow'
FAMILY = creator_family('overnight_drift', overnight_drift, (lambda g: {
        "start": (60, 120), "drop": (-9.0, 0.0, 0.5),
        "stop_dr": (0.5, 1.0), "exit_mode": (_hold(60), _hold(120)),
        "last_entry_minute": (1440,)}))
FAMILY.symbols = ("us500", "ustec", "us30", "us2000")
