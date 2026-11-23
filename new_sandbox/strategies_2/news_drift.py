"""news_drift: follow a jump on a scheduled US release (group `flow`).

PAPERS. Evans & Lyons (2005), "Do Currency Markets Absorb News Quickly?", JIMF
24(2): after a macro announcement the order flow it triggers keeps arriving
for hours to days, so the first move is not the whole move. Elaut, Froemmel &
Lampaert (2018), "Intraday Momentum in FX Markets: Disentangling Informed
Trading from Liquidity Provision", JFM 37: intraday momentum in currencies is
strongest on days with scheduled announcements. Gao et al. (2018) find the
same for equity index momentum on release days.

RULE. The bar that holds 08:30 New York (payrolls, CPI, GDP, claims, retail
sales) or 10:00 (ISM, sentiment, home sales) is the news bar. If it moved,
enter in its direction at the next bar's open and hold 60 or 120 minutes
(the engine's `time_N`). A finer bar reacts sooner: the news bar is one bar.

IMPROVEMENT. No calendar is needed and a quiet release is skipped: the bar
must be a JUMP -- its open-to-close move at least `jump` x the average
absolute move of that same clock bar over the last 20 sessions, and at least
a tenth of the average daily range. Days without a release rarely qualify, so
the rule selects announcement days from the tape.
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
RELEASES = {"0830": 8 * 60 + 30, "1000": 10 * 60}
AVERAGE = 20
MIN_MOVE = 0.10                            # of the average daily range


def _hold(minutes):
    """The engine's `time_N` exit for a hold of `minutes` at this bar size."""
    return f"time_{max(1, minutes // tf.BAR_MINUTES)}"


def _risk(ctx):
    return cached(ctx, "s2_risk", lambda: numpy.array(
        [NAN if r is None else r for r in ctx["risk"]], dtype=float))


def _release_bars(bars, ctx, name):
    """`(index, move, usual)`: the bar holding the release minute each day, its
    open-to-close move and that clock bar's average absolute move before."""
    def build():
        b = base(bars, ctx)
        minute = ((b["ts"] - b["shift"] * 3600) // 60) % 1440
        at = RELEASES[name]
        hit = numpy.flatnonzero((minute <= at) & (minute + b["bar"] > at))
        move = (b["c"] - b["o"])[hit]
        size = numpy.abs(move)
        total = numpy.concatenate([[0.0], numpy.cumsum(size)])
        usual = numpy.full(len(hit), NAN)
        k = numpy.arange(AVERAGE, len(hit))
        usual[k] = (total[k] - total[k - AVERAGE]) / AVERAGE
        return hit, move, usual
    return cached(ctx, ("s2_release", name), build)


def news_drift(bars, ctx, p):
    hit, move, usual = _release_bars(bars, ctx, p["session"])
    risk = _risk(ctx)
    out = {}
    for i, m, u in zip(hit.tolist(), move.tolist(), usual.tolist()):
        r = risk[i]
        if not (r > 0) or not math.isfinite(r) or not (u > 0):
            continue
        if abs(m) < p["jump"] * u or abs(m) < MIN_MOVE * r:
            continue
        out[i] = (1 if m > 0 else -1, float(p["stop_dr"] * r), None)
    return out


GROUP = 'flow'
FAMILY = creator_family('news_drift', news_drift, (lambda g: {
        "session": ("0830", "1000"), "jump": (1.0, 1.5, 2.0),
        "stop_dr": (0.25, 0.5), "exit_mode": (_hold(60), _hold(120)),
        "last_entry_minute": (1440,)}))
