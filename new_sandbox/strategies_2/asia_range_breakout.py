"""asia_range_breakout: the London break of the Asian range (group `fx_clock`).

PAPERS. Ito & Hashimoto (2006), "Intraday Seasonality in Activities of the
Foreign Exchange Markets: Evidence from the Electronic Broking System", JJIE
20(4): activity and volatility are lowest in the Asian afternoon and jump at
the London open. Andersen & Bollerslev (1998), "Deutsche Mark-Dollar
Volatility", JF 53(1): the same daily volatility cycle. The break of the quiet
Asian range at the European open is the oldest rule built on that cycle.

RULE. The Asian range is the high and low from 19:00 to 02:00 New York. For
`span` minutes after 02:00, a close beyond it opens a position that way.

IMPROVEMENTS.
  entry   `squeeze`: the range must be no wider than this multiple of its own
          20-day average -- a wide Asian range has already spent the move.
  stop    `mid` = the middle of the Asian range, `far` = its other side.
  exit    twice the risk, a 1-range trail, or 4 hours (the London morning).
Currency pairs and metals.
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

def _day(bars, ctx):
    """Session bookkeeping. Per session: `starts`, `ends`, open/high/low/close
    (`d_*`). Per bar: `idx` (session ordinal), the prior session's high, low and
    close (`pdh`, `pdl`, `pdc`), today's `open`, the day's range through the bar
    (`run_hi`, `run_lo`) and before it (`prev_hi`, `prev_lo`), and the real New
    York minute `ny`."""
    def build():
        b = base(bars, ctx)
        n, h, l, c, o = b["n"], b["h"], b["l"], b["c"], b["o"]
        starts = numpy.flatnonzero(b["first"])
        ends = numpy.append(starts[1:], n)
        idx = numpy.cumsum(b["first"]) - 1
        run_hi, run_lo = numpy.empty(n), numpy.empty(n)
        for s, e in zip(starts.tolist(), ends.tolist()):
            run_hi[s:e] = numpy.maximum.accumulate(h[s:e])
            run_lo[s:e] = numpy.minimum.accumulate(l[s:e])
        d_high, d_low = run_hi[ends - 1], run_lo[ends - 1]
        d_open, d_close = o[starts], c[ends - 1]
        prev_hi, prev_lo = numpy.full(n, NAN), numpy.full(n, NAN)
        later = ~b["first"]
        prev_hi[later], prev_lo[later] = run_hi[numpy.flatnonzero(later) - 1], run_lo[numpy.flatnonzero(later) - 1]

        def lag(per_day, k=1):
            out = numpy.full(n, NAN)
            ok = idx >= k
            out[ok] = per_day[idx[ok] - k]
            return out
        return {"idx": idx, "starts": starts, "ends": ends, "d_open": d_open, "d_high": d_high,
                "d_low": d_low, "d_close": d_close, "pdh": lag(d_high), "pdl": lag(d_low),
                "pdc": lag(d_close), "open": d_open[idx], "run_hi": run_hi, "run_lo": run_lo,
                "prev_hi": prev_hi, "prev_lo": prev_lo, "lag": lag,
                "ny": ((b["ts"] - b["shift"] * 3600) // 60) % 1440}
    return cached(ctx, "s2_day", build)

def _hold(minutes):
    """The engine's `time_N` exit for a hold of `minutes` at this bar size."""
    return f"time_{max(1, minutes // tf.BAR_MINUTES)}"


def _asia(bars, ctx):
    """Per bar: the high, the low and the relative width of the Asian range
    (19:00-02:00 New York) of the night that ended before it."""
    def build():
        b, full = base(bars, ctx), ctx["social_full"]
        ny = full["ts"] - b["shift"] * 3600
        minute = (ny // 60) % 1440
        at = numpy.flatnonzero((minute >= 19 * 60) | (minute < 2 * 60))
        empty = numpy.full(b["n"], NAN)
        if len(at) < 2:
            return empty, empty, empty
        keys, first = numpy.unique((ny[at] + 5 * 3600) // 86400, return_index=True)
        high = numpy.maximum.reduceat(full["h"][at], first)
        low = numpy.minimum.reduceat(full["l"][at], first)
        width = high - low
        total = numpy.concatenate([[0.0], numpy.cumsum(width)])
        k = numpy.arange(len(width))
        usual = numpy.full(len(width), NAN)
        usual[20:] = (total[k[20:]] - total[k[20:] - 20]) / 20.0
        mine = (b["ts"] - b["shift"] * 3600 + 5 * 3600) // 86400
        j = numpy.minimum(numpy.searchsorted(keys, mine), len(keys) - 1)
        ok = keys[j] == mine
        with numpy.errstate(invalid="ignore", divide="ignore"):
            return (numpy.where(ok, high[j], NAN), numpy.where(ok, low[j], NAN),
                    numpy.where(ok, (width / usual)[j], NAN))
    return cached(ctx, "s2_asia", build)


def asia_range_breakout(bars, ctx, p):
    b, d, risk = base(bars, ctx), _day(bars, ctx), _risk(ctx)
    c = b["c"]
    high, low, ratio = _asia(bars, ctx)
    with numpy.errstate(invalid="ignore"):
        fire = (d["ny"] >= 120) & (d["ny"] < 120 + p["span"]) & (ratio <= p["squeeze"])
        side = numpy.where(c > high + 0.05 * risk, 1, numpy.where(c < low - 0.05 * risk, -1, 0))
        far = numpy.where(side == 1, c - low, high - c)
        dist = numpy.maximum(far if p["stop"] == "far" else far - (high - low) / 2.0, 0.2 * risk)
    return _events(fire, side, dist)


GROUP = 'fx_clock'
FAMILY = creator_family('asia_range_breakout', asia_range_breakout, (lambda g: {
        "span": (180, 300), "squeeze": (0.8, 1.2), "stop": ("mid", "far"),
        "exit_mode": ("rr_2", "trail_1.0", _hold(240)), "last_entry_minute": (1440,)}))
FAMILY.symbols = ("eurusd", "gbpusd", "audusd", "nzdusd", "usdjpy", "usdcad", "usdchf",
                  "audjpy", "cadjpy", "chfjpy", "eurjpy", "gbpjpy", "euraud", "gbpaud",
                  "xauusd", "xagusd")
