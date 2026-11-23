"""orb_in_play: the opening candle's direction, on days the market is in play
(group `intraday_momentum`).

PAPERS. Zarattini & Aziz (2023), "Can Day Trading Really Be Profitable?
Evidence of Sustainable Long-term Profits from Opening Range Breakout (ORB)
Day Trading Strategy", SSRN 4416622: trade the direction of the first candle
of the session (QQQ, 5 minutes), stop at the candle's other end, out at the
close. Zarattini, Barbon & Aziz (2024), "A Profitable Day Trading Strategy For
The U.S. Equity Market", SSRN 4729284: the same rule earns nothing on the
average stock and almost all of its profit on STOCKS IN PLAY -- the names whose
opening-candle volume is far above their own 14-day average for that candle --
with a stop of 10% of the daily ATR.

RULE. The opening candle is the session's first `candle` minutes (5, 15 or 30,
never less than one bar). When it completes: long if it closed above its open,
short if below; flat at the session close.

IMPROVEMENT. The in-play screen moved from "which stock" to "which day":
  `rv`    the opening candle's volume over its own 14-session average must be
          at least this (0 = every day, the 2023 rule). Where the table has no
          usable volume the candle's range is used instead.
  `body`  the candle's body over its range (0.5 = a decided candle, not a doji)
  `stop`  `candle` = the candle's other end (2023), `atr10` = 10% of the daily
          range (2024)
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
AVERAGE = 14


def _risk(ctx):
    return cached(ctx, "s2_risk", lambda: numpy.array(
        [NAN if r is None else r for r in ctx["risk"]], dtype=float))


def _opening(bars, ctx, minutes):
    """Each session's opening candle of `minutes`: `(bar that completes it,
    open, high, low, close, activity over its own 14-session average)`. A
    session with no bar closing exactly `minutes` after its first bar has none."""
    def build():
        b = base(bars, ctx)
        o, h, l, c, v = b["o"], b["h"], b["l"], b["c"], b["v"]
        first = b["dstart"]
        # Counted from the session's first bar (a 60m bar starts on the hour,
        # not on a 09:30 open), which must itself be the opening bar.
        last = numpy.flatnonzero((b["minute"] - b["minute"][first] + b["bar"] == minutes)
                                 & (b["since"][first] < b["bar"]))
        first = first[last]
        rows = numpy.empty((len(last), 5))
        volume = numpy.empty(len(last))
        for k, (s, e) in enumerate(zip(first.tolist(), last.tolist())):
            rows[k] = (o[s], h[s:e + 1].max(), l[s:e + 1].min(), c[e], 0.0)
            volume[k] = v[s:e + 1].sum()
        if len(volume) < 2 or float(numpy.std(volume)) == 0.0:
            volume = rows[:, 1] - rows[:, 2]             # no usable volume
        total = numpy.concatenate([[0.0], numpy.cumsum(volume)])
        rel = numpy.full(len(last), NAN)
        k = numpy.arange(AVERAGE, len(last))
        mean = (total[k] - total[k - AVERAGE]) / AVERAGE
        with numpy.errstate(invalid="ignore", divide="ignore"):
            rel[k] = numpy.where(mean > 0, volume[k] / mean, NAN)
        rows[:, 4] = rel
        return last.tolist(), rows.tolist()
    return cached(ctx, ("s2_opening", minutes), build)


def orb_in_play(bars, ctx, p):
    last, rows = _opening(bars, ctx, p["candle"])
    risk = _risk(ctx)
    out = {}
    for i, (o, h, l, c, activity) in zip(last, rows):
        r, span = risk[i], h - l
        if not (r > 0) or not math.isfinite(r) or not span > 0 or c == o:
            continue
        if p["rv"] > 0 and not activity >= p["rv"]:
            continue
        if abs(c - o) < p["body"] * span:
            continue
        side = 1 if c > o else -1
        if p["stop"] == "candle":
            dist = max(c - l if side == 1 else h - c, 0.05 * r)
        else:
            dist = 0.10 * r
        out[i] = (side, float(dist), None)
    return out


GROUP = 'intraday_momentum'
FAMILY = creator_family('orb_in_play', orb_in_play, (lambda g: {
        "candle": tuple(sorted({max(m, tf.BAR_MINUTES) for m in (5, 15, 30)})),
        "rv": (0.0, 1.0, 1.5), "body": (0.0, 0.5),
        "stop": ("candle", "atr10"),
        "exit_mode": ("signal",), "last_entry_minute": (1440,)}))
