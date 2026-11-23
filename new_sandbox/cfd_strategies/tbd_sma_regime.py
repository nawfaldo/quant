"""tbd_sma_regime: creator strategy (`tradebydata`, TikTok posts #48), from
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


def _first_of(arr):
    first = numpy.ones(len(arr), dtype=bool)
    first[1:] = arr[1:] != arr[:-1]
    return first


def _sma(x, n):
    x = numpy.asarray(x, dtype=float)
    out = numpy.full(len(x), NAN)
    if n <= 0 or len(x) < n:
        return out
    cs = numpy.cumsum(numpy.insert(x, 0, 0.0))
    out[n - 1:] = (cs[n:] - cs[:-n]) / n
    return out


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


def sma_regime(bars, ctx, p):
    """#48 (2026-10-23, gold 5m; a 2018 HF gold study). SMA44 over SMA332 on
    5m bars: long, under: short. Stop (theirs): yesterday's low/high; stopped
    out -> wait for the next cross. Lengths are kept in MINUTES (220 / 1,660)
    so other bar sizes read the same span; `scale` moves both (their 20
    neighbouring pairs were all profitable)."""
    k = _clock(bars, ctx)
    b = base(bars, ctx)
    a = _atr(bars, ctx)
    B = k["bar"]
    nf = max(2, round(220 * p["scale"] / B))
    ns = max(nf + 1, round(1660 * p["scale"] / B))
    r = numpy.nan_to_num(numpy.sign(_sma(b["c"], nf) - _sma(b["c"], ns))).astype(int)
    td = k["td"]
    first = numpy.flatnonzero(_first_of(td))
    ph = numpy.full(len(bars), NAN)
    pl = numpy.full(len(bars), NAN)
    ends = numpy.append(first[1:], len(bars))
    for a0, a1, b1 in zip(first, ends, numpy.append(ends[1:], len(bars))):
        ph[a1:b1] = b["h"][a0:a1].max()
        pl[a1:b1] = b["l"][a0:a1].min()
    cl = b["c"]
    return _regime("tbd_sma_regime", bars, ctx, p, r,
                   lambda i, s: stop_dist(s, cl[i], pl[i] if s == 1 else ph[i], a[i])
                   if fin(pl[i]) else NAN)


SIG = ("signal",)
NOCUT = (1440,)


GROUP = 'tradebydata'
FAMILY = creator_family('tbd_sma_regime', sma_regime, (lambda g: {**(lambda g: {
        "scale": (0.75, 1.0, 1.25), "fresh": (2,)})(g), "exit_mode": SIG, "last_entry_minute": NOCUT}),
                        False, _exit_for('tbd_sma_regime', sma_regime), hold="multiday")
