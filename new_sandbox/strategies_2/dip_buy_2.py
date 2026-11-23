"""dip_buy_2: buy the session after a washed-out close (group `improved`).

OLD STRATEGIES. `tqb_red_days_long` (long after n red days) and `tbd_ibs`
(long when the day closed in the bottom of its range).

PAPERS. Lehmann (1990), "Fads, Martingales, and Market Efficiency", QJE, and
Jegadeesh (1990), JF: short-horizon returns reverse. Pagonidis (2014), "The
IBS Effect: Mean Reversion in Equity ETFs": a close in the bottom fifth of the
day's range is followed by a positive day. Connors & Alvarez (2008), "Short
Term Trading Strategies That Work": RSI(2) under 10, above the long average.

IMPROVEMENTS. One strategy with the three published triggers side by side:
  `mode`    `streak` = `depth` down closes in a row, `ibs` = close in the
            bottom 25% / 15% of the day's range, `rsi2` = RSI(2) under 15 / 5
            (`depth` 2 / 3: how washed out).
  `filter`  `trend` = only above the 100-session average close (Connors'
            condition; reversal in a downtrend is catching a knife).
  stop      `stop_dr` x the daily range -- wide, so one bad day is not the
            whole risk budget.
Long only, in after the first bar, out at the session close. Indices and gold.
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

class _Events:
    """`{bar: (side, stop distance, target)}` held as arrays; the engine only
    iterates the bars and calls `.get`. A dict of tuples is ~200 bytes a bar."""
    __slots__ = ("index", "side", "dist", "target")

    def __init__(self, index, side, dist, target=None):
        self.index, self.side, self.dist, self.target = index, side, dist, target

    def __iter__(self):
        return iter(self.index.tolist())

    def __len__(self):
        return len(self.index)

    def get(self, bar, default=None):
        k = int(numpy.searchsorted(self.index, bar))
        if k >= len(self.index) or self.index[k] != bar:
            return default
        target = self.target
        if isinstance(target, dict):
            target = {name: float(v[k]) for name, v in target.items()}
        elif target is not None:
            target = float(target[k])
        return int(self.side[k]), float(self.dist[k]), target


def _events(fire, side, dist, target=None):
    """Events on the bars where `fire` holds, the side is set and the stop
    distance is a positive number. `target` is a distance (or a dict of them)."""
    with numpy.errstate(invalid="ignore"):
        at = numpy.flatnonzero(fire & (side != 0) & (dist > 0) & numpy.isfinite(dist))
    if isinstance(target, dict):
        target = {name: v[at] for name, v in target.items()}
    elif target is not None:
        target = target[at]
    return _Events(at, side[at].astype(numpy.int8), dist[at].astype(float), target)

def _risk(ctx):
    """Average daily range per bar (the engine's risk unit), NaN where missing."""
    return cached(ctx, "s2_risk", lambda: numpy.array(
        [NAN if r is None else r for r in ctx["risk"]], dtype=float))

def _closes(bars, ctx):
    """`(starts, close, high, low)` per session."""
    def build():
        b = base(bars, ctx)
        starts = numpy.flatnonzero(b["first"])
        ends = numpy.append(starts[1:], b["n"])
        high = numpy.array([b["h"][s:e].max() for s, e in zip(starts.tolist(), ends.tolist())])
        low = numpy.array([b["l"][s:e].min() for s, e in zip(starts.tolist(), ends.tolist())])
        return starts, b["c"][ends - 1], high, low
    return cached(ctx, "s2_closes", build)


def _washed(bars, ctx, mode, depth):
    """Per session: True when the session BEFORE it closed washed out."""
    def build():
        _, close, high, low = _closes(bars, ctx)
        n = len(close)
        down = numpy.zeros(n, dtype=bool)
        down[1:] = close[1:] < close[:-1]
        if mode == "streak":
            flag = down.copy()
            for k in range(1, depth):
                flag[k:] &= down[:-k]
                flag[:k] = False
        elif mode == "ibs":
            with numpy.errstate(invalid="ignore", divide="ignore"):
                flag = (close - low) / (high - low) <= {2: 0.25, 3: 0.15}[depth]
        else:                                             # rsi2, Wilder's smoothing
            change = numpy.diff(close, prepend=close[0])
            up, dn = numpy.maximum(change, 0.0), numpy.maximum(-change, 0.0)
            au = ad = 0.0
            rsi = numpy.full(n, 50.0)
            for i in range(1, n):
                au, ad = (au + up[i]) / 2.0, (ad + dn[i]) / 2.0
                rsi[i] = 100.0 if ad == 0 else 100.0 - 100.0 / (1.0 + au / ad)
            flag = rsi <= {2: 15.0, 3: 5.0}[depth]
            flag[:5] = False
        total = numpy.concatenate([[0.0], numpy.cumsum(close)])
        d = numpy.arange(n)
        above = numpy.zeros(n, dtype=bool)
        above[100:] = close[100:] > (total[d[100:] + 1] - total[d[100:] - 99]) / 100.0
        out = numpy.zeros((2, n), dtype=bool)
        out[0, 1:], out[1, 1:] = flag[:-1], (flag & above)[:-1]
        return out
    return cached(ctx, ("s2_washed", mode, depth), build)


def dip_buy_2(bars, ctx, p):
    b, risk = base(bars, ctx), _risk(ctx)
    starts = _closes(bars, ctx)[0]
    flag = _washed(bars, ctx, p["mode"], p["depth"])[1 if p["filter"] == "trend" else 0]
    fire = numpy.zeros(b["n"], dtype=bool)
    fire[starts[flag]] = True
    return _events(fire, numpy.ones(b["n"], dtype=numpy.int64), p["stop_dr"] * risk)


GROUP = 'improved'
FAMILY = creator_family('dip_buy_2', dip_buy_2, (lambda g: {
        "mode": ("streak", "ibs", "rsi2"), "depth": (2, 3), "filter": ("none", "trend"),
        "stop_dr": (1.0, 2.0), "exit_mode": ("signal",), "last_entry_minute": (1440,)}))
FAMILY.symbols = ("us500", "ustec", "us30", "us2000", "de40", "fr40", "stoxx50", "uk100",
                  "swi20", "nth25", "aus200", "hk50", "xauusd")
