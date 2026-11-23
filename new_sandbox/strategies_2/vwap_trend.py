"""vwap_trend: with the side of the session VWAP the price is on (group
`intraday_momentum`).

PAPER. Zarattini & Aziz (2023), "Volume Weighted Average Price (VWAP) The Holy
Grail for Day Trading Systems", SSRN 4631351: long while the price is above
the session VWAP, short while below, flat at the close (QQQ/TQQQ 1-minute,
2018-2023). The VWAP is the day's average traded price, so the side of it the
price sits on says who is in profit and who is forced to act.

RULE. Enter on the first bar that closes away from the VWAP, in that
direction; exit when a bar closes back through the VWAP, or at the session
close.

IMPROVEMENT. The paper's rule flips on every cross and pays the spread each
time; near the VWAP that is most of the day. Here:
  `thr`   the close must be at least `thr` x the average daily range away from
          the VWAP -- a move, not a touch
  `skip`  bars after the open before a signal counts: 30 or 90 minutes'
          worth (the VWAP of the first minutes is those minutes)
and the engine allows one entry a day, so a chop day costs one spread.
"""
from __future__ import annotations

import numpy

from new_sandbox import cfd_symbol_window_tf as tf
from new_sandbox.cfd_context import (  # noqa: F401
    base,
    cached,
    creator_family,
)

NAN = float("nan")


class _Events:
    """`{bar: (side, distance, None)}` held as three arrays. This rule can fire
    on most bars of a day, and a dict of tuples is ~200 bytes a bar -- GBs at
    1m across a grid. The engine only iterates the bars and calls `.get`."""
    __slots__ = ("index", "side", "dist")

    def __init__(self, index, side, dist):
        self.index, self.side, self.dist = index, side, dist

    def __iter__(self):
        return iter(self.index.tolist())

    def __len__(self):
        return len(self.index)

    def get(self, bar, default=None):
        k = int(numpy.searchsorted(self.index, bar))
        if k < len(self.index) and self.index[k] == bar:
            return int(self.side[k]), float(self.dist[k]), None
        return default


def _risk(ctx):
    return cached(ctx, "s2_risk", lambda: numpy.array(
        [NAN if r is None else r for r in ctx["risk"]], dtype=float))


def _vwap(bars, ctx):
    """Session VWAP through each bar (typical price, the table's volume)."""
    def build():
        b = base(bars, ctx)
        typical = (b["h"] + b["l"] + b["c"]) / 3.0
        pv, vv = numpy.cumsum(typical * b["v"]), numpy.cumsum(b["v"])
        start = b["dstart"]
        pv0 = numpy.where(start > 0, pv[start - 1], 0.0)
        vv0 = numpy.where(start > 0, vv[start - 1], 0.0)
        vwap = (pv - pv0) / (vv - vv0)
        return {"vwap": vwap, "gap": b["c"] - vwap}
    return cached(ctx, "s2_vwap", build)


def vwap_trend(bars, ctx, p):
    b = base(bars, ctx)
    v = _vwap(bars, ctx)
    risk = _risk(ctx)
    gap = v["gap"]
    with numpy.errstate(invalid="ignore"):
        dist = p["stop_dr"] * risk
        fire = numpy.flatnonzero(
            (b["pos"] >= p["skip"]) & (numpy.abs(gap) >= p["thr"] * risk) & (gap != 0)
            & (dist > 0) & numpy.isfinite(dist))
    return _Events(fire, numpy.where(gap[fire] > 0, 1, -1).astype(numpy.int8), dist[fire])


def vwap_trend_exit(index, bars, ctx, params, side):
    gap = _vwap(bars, ctx)["gap"][index]
    return bool(gap < 0 if side == 1 else gap > 0)


GROUP = 'intraday_momentum'
FAMILY = creator_family('vwap_trend', vwap_trend, (lambda g: {
        "thr": (0.1, 0.2, 0.3),
        "skip": tuple(sorted({max(1, 30 // tf.BAR_MINUTES), max(1, 90 // tf.BAR_MINUTES)})),
        "stop_dr": (0.5, 1.0),
        "exit_mode": ("signal",), "last_entry_minute": g["last"][:1]}),
                        False, vwap_trend_exit)
