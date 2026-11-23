"""tbd_fib_dynamic: creator strategy (`tradebydata`, TikTok posts #19), from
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
    rolling_max,
    rolling_min_array,
    stop_dist,
)

NAN = float("nan")
fin = math.isfinite
TS, O, H, L, C, V = range(6)
BIG = 10 ** 6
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


def _regime_exit(r):
    return lambda j, side: r[j] != side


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


def _roll_max(x, n):
    return numpy.asarray(rolling_max(numpy.asarray(x, dtype=float), n))


def _roll_min(x, n):
    return numpy.asarray(rolling_min_array(numpy.asarray(x, dtype=float), n))


def _regime(name, bars, ctx, p, r, stop_at):
    """Emit `r`'s side on the first `fresh` bars of every regime run.

    `r[i]` is +1/-1/0, known at bar i's close; `stop_at(i, side)` is the stop
    distance at bar i (NaN skips). Exit: the regime leaves the trade's side."""
    r = [int(x) for x in r]
    fresh = p.get("fresh", BIG)
    out = {}
    since = BIG
    for i in range(len(r)):
        since = 0 if (i == 0 or r[i] != r[i - 1]) else since + 1
        if r[i] and since < fresh:
            _emit(out, i, r[i], stop_at(i, r[i]))
    _store_exit(ctx, name, p, _regime_exit(r))
    return out


def _htf_regime_bars(h, r_candle):
    """Candle regime read at every bar (0 before the first candle)."""
    comp = h["comp"]
    r = numpy.asarray(r_candle, dtype=int)
    out = numpy.zeros(len(comp), dtype=int)
    ok = comp >= 0
    out[ok] = r[comp[ok]]
    return out


def _hold_state(enter_long, enter_short):
    """+1 from a long trigger until a short trigger, and back (0 before any)."""
    r = numpy.zeros(len(enter_long), dtype=int)
    s = 0
    for i in range(len(r)):
        if enter_long[i] and not enter_short[i]:
            s = 1
        elif enter_short[i] and not enter_long[i]:
            s = -1
        r[i] = s
    return r


def _ext_stop(bars, ctx, h, n):
    """Stop at the extreme of the last `n` completed candles."""
    lo = _to_bars(h, _roll_min(h["l"], n))
    hi = _to_bars(h, _roll_max(h["h"], n))
    cl = base(bars, ctx)["c"]
    a = _atr(bars, ctx)

    def stop(i, side):
        lvl = lo[i] if side == 1 else hi[i]
        return stop_dist(side, cl[i], lvl, a[i]) if fin(lvl) else NAN
    return stop


def fib_dynamic(bars, ctx, p):
    """#19 (2026-11-04, gold 1h; Willig 2009). A Fibonacci redrawn every
    candle over the last `n`: a close above the 38.2% line buys, a close below
    the 61.8% line sells, flipping. ASSUMED: lines measured down from the
    high (38.2 = high - 0.382 range). Stop (theirs): the window's low/high."""
    h = _htf(bars, ctx, p["tf"])
    hi, lo = _roll_max(h["h"], p["n"]), _roll_min(h["l"], p["n"])
    rng = hi - lo
    up = h["c"] > hi - 0.382 * rng
    dn = h["c"] < hi - 0.618 * rng
    r = _htf_regime_bars(h, _hold_state(up, dn))
    return _regime("tbd_fib_dynamic", bars, ctx, p, r, _ext_stop(bars, ctx, h, p["n"]))


SIG = ("signal",)
NOCUT = (1440,)
FRESH = (2, BIG)


GROUP = 'tradebydata'
FAMILY = creator_family('tbd_fib_dynamic', fib_dynamic, (lambda g: {**(lambda g: {
        "tf": (60,), "n": (20, 40), "fresh": FRESH})(g), "exit_mode": SIG, "last_entry_minute": NOCUT}),
                        False, _exit_for('tbd_fib_dynamic', fib_dynamic), hold="multiday")
