"""turn_of_month: long an equity index around the month end (group
`seasonality`).

PAPERS. Lakonishok & Smidt (1988), "Are Seasonal Anomalies Real? A Ninety-Year
Perspective", RFS 1(4), and McConnell & Xu (2008), "Equity Returns at the Turn
of the Month", FAJ 64(2): the whole equity premium is earned from the last
trading day of a month through the third of the next -- in the US since 1926
and in 31 of 35 other countries. Etula, Rinne, Suominen & Vaittinen (2020),
"Dash for Cash: Monthly Market Impact of Institutional Liquidity Needs", RFS
33(1): the cause is month-end payment cycles -- institutions sell before the
month end to raise cash (T-8 to T-4) and the money comes back around the turn.

RULE. Long each session that falls in the last `pre` or first `post` business
days of a calendar month; in after the first bar, flat at the session close
(in the `offhour` window that is the evening before to the next afternoon).

IMPROVEMENT. The papers hold the block of days; a prop account's daily loss
limit makes one session at a time, each with its own stop of `stop_dr` x the
daily range, the tradeable form. `pre`/`post` widen the block: 2+3 is the
classic window, 3+4 takes in the day the Dash-for-Cash selling ends.
"""
from __future__ import annotations

import datetime
import math

import numpy

from new_sandbox.cfd_context import (  # noqa: F401
    base,
    cached,
    creator_family,
)

NAN = float("nan")
EPOCH = datetime.date(1970, 1, 1)


def _risk(ctx):
    return cached(ctx, "s2_risk", lambda: numpy.array(
        [NAN if r is None else r for r in ctx["risk"]], dtype=float))


def _month_position(day):
    """`(from_start, from_end)` of epoch-day `day` among its month's weekdays,
    both 1-based; from the calendar alone, so nothing is read from the data."""
    date = EPOCH + datetime.timedelta(days=int(day))
    first = date.replace(day=1)
    last = (first.replace(day=28) + datetime.timedelta(days=4)).replace(day=1) \
        - datetime.timedelta(days=1)
    before = sum((first + datetime.timedelta(days=k)).weekday() < 5
                 for k in range((date - first).days + 1))
    after = sum((date + datetime.timedelta(days=k)).weekday() < 5
                for k in range((last - date).days + 1))
    return before, after


def turn_of_month(bars, ctx, p):
    b = base(bars, ctx)
    starts = numpy.flatnonzero(b["first"])
    risk = _risk(ctx)
    out = {}
    for i in starts.tolist():
        from_start, from_end = _month_position(b["day"][i])
        if from_end > p["pre"] and from_start > p["post"]:
            continue
        dist = p["stop_dr"] * risk[i]
        if dist > 0 and math.isfinite(dist):
            out[i] = (1, float(dist), None)
    return out


GROUP = 'seasonality'
FAMILY = creator_family('turn_of_month', turn_of_month, (lambda g: {
        "pre": (2, 3), "post": (3, 4), "stop_dr": (1.0, 2.0),
        "exit_mode": ("signal",), "last_entry_minute": (1440,)}))
FAMILY.symbols = ("us500", "ustec", "us30", "us2000", "de40", "fr40", "stoxx50",
                  "uk100", "swi20", "nth25", "aus200", "hk50")
