"""tbd_volatile_red: creator strategy (`tradebydata`, TikTok posts #38), from
`sandbox/research/tt_tradebydata.py` (notes: sandbox/results/tiktok/
tradebydata_strategy_notes.md). Kept 2026-11-13: a FundedNext simple-split
survivor (OOS winner, `why` PASS/PASS*). Hold: session.
"""
from __future__ import annotations

import bisect
import datetime
import math
import zoneinfo

import numpy

from new_sandbox.cfd_context import (  # noqa: F401
    base,
    cached,
    creator_family,
)

NAN = float("nan")
fin = math.isfinite
TS, O, H, L, C, V = range(6)


def _emit(out, i, side, dist, target=None):
    if not (dist > 0) or not fin(dist):
        return False
    if i not in out:
        out[i] = (side, dist, target)
    return True


def _dr(ctx):
    """Average daily range per bar (the engine's own risk unit)."""
    return ctx["risk"]


def _wide(ctx, i, p):
    r = _dr(ctx)[i]
    return p["stop_dr"] * r if r and fin(r) else NAN


_NY = zoneinfo.ZoneInfo("America/New_York")


def _offset(zone, day):
    """UTC offset in seconds of `zone` at noon of epoch-day `day`."""
    d = datetime.datetime(1970, 1, 1) + datetime.timedelta(days=int(day), hours=12)
    return int(d.replace(tzinfo=zone).utcoffset().total_seconds())


def _clock(bars, ctx):
    """New York clock, the 17:00 trading day, and UTC, per bar."""
    def build():
        # Bars carry the market's own clock: New York plus `shift_hours`
        # (the Asian indices, and every non-rth `--window`, which runs +7h).
        shift = int(ctx["cfg"]["shift_hours"]) * 3600
        ts = numpy.fromiter((b[TS] for b in bars), dtype=numpy.int64,
                            count=len(bars)) - shift
        day = ts // 86400
        uniq, inv = numpy.unique(day, return_inverse=True)
        off = numpy.array([_offset(_NY, d) for d in uniq], dtype=numpy.int64)
        td = (ts + 7 * 3600) // 86400
        return {"ts": ts, "min": (ts // 60) % 1440, "day": day,
                "wd": (day + 3) % 7, "td": td, "td_wd": (td + 3) % 7,
                "utc": ts - off[inv],
                "bar": int(base(bars, ctx)["bar"])}
    return cached(ctx, "tbd_clock", build)


def _rth_candles(bars, ctx, start=570, end=960):
    """Per NY weekday, the cash-session candle built from bars inside
    [start, end): {day: (o, h, l, c, last_bar)} -- complete only once its last
    bar has closed, which is when callers read it."""
    def build():
        k = _clock(bars, ctx)
        b = base(bars, ctx)
        m, B = k["min"], k["bar"]
        inside = (m + B > start) & (m < end)
        out = {}
        for i in numpy.flatnonzero(inside):
            d = int(k["day"][i])
            if d not in out:
                out[d] = [b["o"][i], b["h"][i], b["l"][i], b["c"][i], int(i)]
            else:
                row = out[d]
                row[1] = max(row[1], b["h"][i])
                row[2] = min(row[2], b["l"][i])
                row[3] = b["c"][i]
                row[4] = int(i)
        return out
    return cached(ctx, f"tbd_rth_{start}_{end}", build)


def volatile_red(bars, ctx, p):
    """#38 (2026-10-31, NASDAQ; Sentana & Wadhwani 1992). Yesterday's cash
    session closed red and its `vol_n`-day volatility ranks in the top `q`
    of the past year: buy the open, sell before the close (the session
    flatten). No stop: `stop_dr`. The creator's own rule from the paper."""
    k = _clock(bars, ctx)
    rth = _rth_candles(bars, ctx)
    days = sorted(rth)
    closes = numpy.array([rth[d][3] for d in days])
    ret = numpy.diff(numpy.log(closes), prepend=numpy.log(closes[0])) if len(days) else numpy.array([])
    vol = {}
    for j in range(p["vol_n"], len(days)):
        vol[days[j]] = float(numpy.std(ret[j - p["vol_n"] + 1:j + 1]))
    m, B = k["min"], k["bar"]
    first = numpy.flatnonzero((m >= 570) & (m - B < 570) & (k["wd"] < 5)).tolist()
    out = {}
    for i in first:
        d = int(k["day"][i])
        j = bisect.bisect_left(days, d) - 1
        if j < 252:
            continue
        y = days[j]
        o, _, _, c, _ = rth[y]
        past = [vol[x] for x in days[j - 251:j + 1] if x in vol]
        if not (c < o) or y not in vol or len(past) < 200:
            continue
        if vol[y] >= sorted(past)[int(p["q"] * len(past)) - 1]:
            _emit(out, i, 1, _wide(ctx, i, p))
    return out


STOP_DR = (1.0, 2.0)


GROUP = 'tradebydata'
FAMILY = creator_family('tbd_volatile_red', volatile_red, lambda g: {
        "vol_n": (20,), "q": (0.75, 0.5), "stop_dr": STOP_DR,
        "exit_mode": ("days_1",), "last_entry_minute": g["last"]},
                        False, None)
