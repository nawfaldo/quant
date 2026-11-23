"""tbd_multi_span: creator strategy (`tradebydata`, TikTok posts #29, #40), from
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
    base,
    cached,
    creator_family,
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


def _wide_stop(ctx, p):
    return lambda i, _side: _wide(ctx, i, p)


def multi_span(bars, ctx, p):
    """#29 / #40 (gold daily; Safari & Schmidt-Hieber 2025). Trend strength
    s over spans 2, 4, 8 ... 2^m days (move / (daily sd x sqrt(span))), each
    scored by the paper's response, positive below ~1.44 and turning against
    the trend above it. The video's two points pin a cubic: phi(s) = 1.333 s
    - 0.633 s^3 (phi(1)=+0.7, phi(2)=-2.4, zero at 1.45). Sum the spans; long
    if positive, short if negative, held. No stop: `stop_dr`. ASSUMED: daily
    sd over the last 100 days; spans capped at 2^m by the data's length."""
    h = _htf(bars, ctx, 1440)
    lc = numpy.log(h["c"])
    ret = numpy.diff(lc, prepend=lc[0])
    n = len(lc)
    sd = numpy.full(n, NAN)
    for q in range(100, n):
        sd[q] = numpy.std(ret[q - 99:q + 1], ddof=1)
    total = numpy.zeros(n)
    ok = numpy.zeros(n, dtype=bool)
    for e in range(1, p["m"] + 1):
        T = 2 ** e
        s = numpy.full(n, NAN)
        s[T:] = (lc[T:] - lc[:-T]) / (sd[T:] * math.sqrt(T))
        good = numpy.isfinite(s)
        total[good] += 1.333 * s[good] - 0.633 * s[good] ** 3
        ok = good if e == 1 else (ok & good)
    state = numpy.where(ok, numpy.sign(total), 0).astype(int)
    r = _htf_regime_bars(h, state)
    return _regime("tbd_multi_span", bars, ctx, p, r, _wide_stop(ctx, p))


SIG = ("signal",)
NOCUT = (1440,)
STOP_DR = (1.0, 2.0)


GROUP = 'tradebydata'
FAMILY = creator_family('tbd_multi_span', multi_span, (lambda g: {**(lambda g: {
        "m": (6, 8), "stop_dr": STOP_DR})(g), "exit_mode": SIG, "last_entry_minute": NOCUT}),
                        False, _exit_for('tbd_multi_span', multi_span), hold="multiday")
