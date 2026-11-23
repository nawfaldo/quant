"""tbd_fractal3: creator strategy (`tradebydata`, TikTok posts #18), from
`sandbox/research/tt_tradebydata.py` (notes: sandbox/results/tiktok/
tradebydata_strategy_notes.md). Kept 2026-11-13: a FundedNext simple-split
survivor (OOS winner, `why` PASS/PASS*). Hold: multiday.
"""
from __future__ import annotations

import datetime
import math
import zoneinfo

import numpy

from new_sandbox.cfd_context import (  # noqa: F401
    atr,
    base,
    cached,
    creator_family,
    stop_dist,
)

NAN = float("nan")
fin = math.isfinite
TS, O, H, L, C, V = range(6)
EXIT_KEYS = frozenset(("exit_mode", "stop_day", "trend", "vol_mode",
                       "last_entry_minute", "stop_widen"))


def _key(name, p):
    return (name,) + tuple(sorted((k, repr(v)) for k, v in p.items()
                                  if k not in EXIT_KEYS))


def _store_exit(ctx, name, p, fn):
    ctx.setdefault("tbd_exit", {})[_key(name, p)] = fn


def _exit_for(name, compute):
    """The engine's exit hook for `name`: the plan `compute` stored."""
    def exit_signal(index, bars, ctx, params, side):
        key = _key(name, params)
        fn = ctx.get("tbd_exit", {}).get(key)
        if fn is None:
            compute(bars, ctx, dict(params))
            fn = ctx["tbd_exit"][key]
        return fn(index, side)
    exit_signal.__name__ = f"{name}_exit"
    return exit_signal


def _emit(out, i, side, dist, target=None):
    if not (dist > 0) or not fin(dist):
        return False
    if i not in out:
        out[i] = (side, dist, target)
    return True


def _atr(bars, ctx):
    return cached(ctx, "social_atr_list", lambda: atr(bars, ctx, 14).tolist())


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


def _htf(bars, ctx, tf):
    """`tf`-minute candles aligned to the 17:00 New York rollover.

    `comp[i]` is the latest candle COMPLETE at bar i's close: bar i's own
    candle if bar i ends exactly on its boundary, else the one before. Decided
    from bar i's clock alone, so a truncated series gives the same answer."""
    def build():
        k = _clock(bars, ctx)
        b = base(bars, ctx)
        shifted = k["ts"] + 7 * 3600
        bucket = shifted // (tf * 60)
        aligned = (shifted + k["bar"] * 60) % (tf * 60) == 0
        _, starts, inv = numpy.unique(bucket, return_index=True, return_inverse=True)
        n = len(bars)
        ends = numpy.append(starts[1:], n) - 1
        o = b["o"][starts]
        c = b["c"][ends]
        h = numpy.maximum.reduceat(b["h"], starts)
        lo = numpy.minimum.reduceat(b["l"], starts)
        v = numpy.add.reduceat(b["v"], starts)
        comp = numpy.where(aligned, inv, inv - 1).astype(numpy.int64)
        new = numpy.zeros(n, dtype=bool)
        new[1:] = comp[1:] != comp[:-1]
        new[0] = comp[0] >= 0
        return {"o": o, "h": h, "l": lo, "c": c, "v": v, "comp": comp,
                "new": new, "end_bar": ends}
    return cached(ctx, f"tbd_htf_{tf}", build)


def _to_bars(h, series):
    """Per-candle `series` read at every bar (NaN before the first candle)."""
    comp = h["comp"]
    out = numpy.full(len(comp), NAN)
    ok = comp >= 0
    out[ok] = numpy.asarray(series, dtype=float)[comp[ok]]
    return out


def fractal3(bars, ctx, p):
    """#18 (2026-11-04, gold 4h; Masteika & Rutkauskas 2012). Three candles,
    the middle one with the highest high: buy stop above the third's high,
    stop under its low, the stop trailed to each closed candle's low. Filters:
    third low over the low `look` candles back; middle close over the close
    two candles before it. The video states the long side; `side=both`
    mirrors it. ASSUMED: the order lives until the next fractal; the trail
    exits a bar late (a market order after the breach)."""
    h = _htf(bars, ctx, p["tf"])
    hh, ll, cc = h["h"], h["l"], h["c"]
    b = base(bars, ctx)
    a = _atr(bars, ctx)
    comp, new = h["comp"], h["new"]
    look = p["look"]
    out = {}
    order = None
    for i in range(len(bars)):
        if order is not None:
            side, lvl, stop = order
            if (side == 1 and b["h"][i] > lvl) or (side == -1 and b["l"][i] < lvl):
                _emit(out, i, side, stop_dist(side, b["c"][i], stop, a[i]))
                order = None
        if new[i]:
            q = comp[i]
            if q >= max(3, look):
                if hh[q - 1] > hh[q - 2] and hh[q - 1] > hh[q] and \
                        ll[q] > ll[q - look] and cc[q - 1] > cc[q - 3]:
                    order = (1, hh[q], ll[q])
                elif p["side"] == "both" and ll[q - 1] < ll[q - 2] and \
                        ll[q - 1] < ll[q] and hh[q] < hh[q - look] and cc[q - 1] < cc[q - 3]:
                    order = (-1, ll[q], hh[q])
    low_c = _to_bars(h, ll)
    high_c = _to_bars(h, hh)
    bl, bh = b["l"], b["h"]

    def trail(j, side):
        if side == 1:
            return fin(low_c[j]) and bl[j] < low_c[j]
        return fin(high_c[j]) and bh[j] > high_c[j]
    _store_exit(ctx, "tbd_fractal3", p, trail)
    return out


SIG = ("signal",)
NOCUT = (1440,)


GROUP = 'tradebydata'
FAMILY = creator_family('tbd_fractal3', fractal3, (lambda g: {**(lambda g: {
        "tf": (240, 60), "look": (20, 40), "side": ("long", "both")})(g), "exit_mode": SIG, "last_entry_minute": NOCUT}),
                        False, _exit_for('tbd_fractal3', fractal3), hold="multiday")
