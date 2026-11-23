"""slot_seasonality: the same half hour that kept paying keeps paying (group
`seasonality`).

PAPERS. Heston, Korajczyk & Sadka (2010), "Intraday Patterns in the
Cross-Section of Stock Returns", Journal of Finance 65(4): a return in a given
half-hour interval is followed by a return of the same sign in the SAME
interval on each of the next 40 trading days -- investors who trade at a fixed
time of day keep trading at it. Bogousslavsky (2016), "Infrequent Rebalancing,
Return Autocorrelation, and Seasonality", JF 71(6), gives the mechanism:
rebalancing that recurs at a fixed clock time.

RULE. The session is cut into half-hour slots (one bar each at 30m, six bars at
5m; a 60m bar is its own slot). Each slot has a t-statistic: the mean of its
open-to-close return over the last `span` sessions over its standard error.
Before the session starts, pick the slot with the largest absolute t; if it
reaches `thr`, trade that slot in its sign: in at its open, out one or two
slots later (the engine's `time_N`).

IMPROVEMENT over the paper's "every interval": one trade a day, in the single
strongest slot, and only when its own history is significant -- so the spread
is paid once, where the recurring flow is largest. The fixing and open/close
effects of the other papers are found by this rule without naming their times.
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


def _slot_minutes(bar):
    return max(30, bar)


def _hold(slots):
    """The engine's `time_N` exit for a hold of `slots` slots at this bar size."""
    return f"time_{slots * _slot_minutes(tf.BAR_MINUTES) // tf.BAR_MINUTES}"


def _risk(ctx):
    return cached(ctx, "s2_risk", lambda: numpy.array(
        [NAN if r is None else r for r in ctx["risk"]], dtype=float))


def _slots(bars, ctx):
    """`(returns[day, slot], first[day, slot])`: each slot's open-to-close
    return and the index of its first bar (-1 where the slot has no bar)."""
    def build():
        b = base(bars, ctx)
        idx = numpy.cumsum(b["first"]) - 1
        slot = (b["since"] // _slot_minutes(b["bar"])).astype(numpy.int64)
        days, slots = int(idx[-1]) + 1, int(slot.max()) + 1
        key = idx * slots + slot
        head = numpy.flatnonzero(numpy.diff(key, prepend=key[0] - 1))
        tail = numpy.append(head[1:], b["n"]) - 1
        ret = numpy.full((days, slots), NAN)
        first = numpy.full((days, slots), -1, dtype=numpy.int64)
        with numpy.errstate(invalid="ignore", divide="ignore"):
            ret[idx[head], slot[head]] = b["c"][tail] / b["o"][head] - 1.0
        first[idx[head], slot[head]] = head
        return ret, first
    return cached(ctx, "s2_slots", build)


def _tstat(bars, ctx, span):
    """Per day and slot: the t-statistic of the slot's return over the `span`
    sessions BEFORE that day."""
    def build():
        ret, _ = _slots(bars, ctx)
        ok = numpy.isfinite(ret)
        zero = numpy.zeros((1, ret.shape[1]))
        s1 = numpy.vstack([zero, numpy.cumsum(numpy.where(ok, ret, 0.0), axis=0)])
        s2 = numpy.vstack([zero, numpy.cumsum(numpy.where(ok, ret * ret, 0.0), axis=0)])
        n = numpy.vstack([zero, numpy.cumsum(ok, axis=0)])
        d = numpy.arange(ret.shape[0])
        lo = numpy.maximum(d - span, 0)
        count = n[d] - n[lo]
        with numpy.errstate(invalid="ignore", divide="ignore"):
            mean = (s1[d] - s1[lo]) / count
            var = (s2[d] - s2[lo]) / count - mean * mean
            t = mean / numpy.sqrt(var / (count - 1.0))
        t[(count < 0.8 * span) | ~numpy.isfinite(t)] = 0.0
        t[:span] = 0.0
        return t
    return cached(ctx, ("s2_slot_t", span), build)


def slot_seasonality(bars, ctx, p):
    _, first = _slots(bars, ctx)
    b = base(bars, ctx)
    day = b["day"]
    t = _tstat(bars, ctx, p["span"]).copy()
    t[:, 0] = 0.0                             # the first slot has no bar before it
    # A slot at or past the session close cannot be entered: the engine fills
    # inside the session only.
    closed = 1440 if b["close_min"] == 1439 else b["close_min"]
    t[:, max(1, (closed - b["open_min"]) // _slot_minutes(b["bar"])):] = 0.0
    risk = _risk(ctx)
    best = numpy.abs(t).argmax(axis=1)
    out = {}
    for d in numpy.flatnonzero(numpy.abs(t).max(axis=1) >= p["thr"]).tolist():
        s = int(best[d])
        i = int(first[d, s]) - 1              # the bar before the slot: fills at its open
        if i < 0 or first[d, s] < 0 or day[i] != day[i + 1]:
            continue
        dist = p["stop_dr"] * risk[i]
        if dist > 0 and math.isfinite(dist):
            out[i] = (1 if t[d, s] > 0 else -1, float(dist), None)
    return out


GROUP = 'seasonality'
FAMILY = creator_family('slot_seasonality', slot_seasonality, (lambda g: {
        "span": (20, 40), "thr": (2.0, 3.0), "stop_dr": (0.25, 0.5),
        "exit_mode": (_hold(1), _hold(2)), "last_entry_minute": (1440,)}))
