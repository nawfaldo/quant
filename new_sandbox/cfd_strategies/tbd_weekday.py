"""tbd_weekday: creator strategy (`tradebydata`, TikTok posts #1, #15), from
`sandbox/research/tt_tradebydata.py` (notes: sandbox/results/tiktok/
tradebydata_strategy_notes.md). Kept 2026-11-13: a FundedNext simple-split
survivor (OOS winner, `why` PASS/PASS*). Hold: multiday.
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


def _plan(plan, i, x):
    """Record event `i`'s exit bar; a missing one (the data ends first) holds."""
    plan[i] = BIG if x is None else x


def _plan_exit(plan):
    """Exit at the bar a time plan names for the latest entry event.

    `plan` maps event bar -> exit bar X; the entry filled at event+1, and the
    hook is asked about bar j (it exits at j+1's open), so it fires once j
    reaches X -- the bar ending at the rule's exit time."""
    keys = sorted(plan)

    def fn(j, _side):
        k = bisect.bisect_right(keys, j - 1) - 1
        return k >= 0 and j >= plan[keys[k]]
    return fn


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


def _at(minute, bar, t):
    """Bars whose span holds the moment just before clock minute `t`."""
    t = 1440 if t == 0 else t
    return (minute < t) & (minute + bar >= t)


def _first_of(arr):
    first = numpy.ones(len(arr), dtype=bool)
    first[1:] = arr[1:] != arr[:-1]
    return first


def weekday(bars, ctx, p):
    """#1 (2026-11-12, USDJPY), #15 (2026-11-05, GBPJPY). Buy at Monday's
    open, close at Tuesday's close; sell at Wednesday's open, close at Friday's
    close (FX days roll at 17:00 NY). No stop: `stop_dr` daily ranges.
    `leg` keeps one half for the creator's own "is it the start of the week"
    check. Entry is one bar after the open (signals read a closed bar)."""
    k = _clock(bars, ctx)
    first = _first_of(k["td"])
    end_idx = numpy.flatnonzero(_at(k["min"], k["bar"], 1020)).tolist()
    td_wd = k["td_wd"]
    out, plan = {}, {}
    for i in numpy.flatnonzero(first).tolist():
        w = int(td_wd[i])
        if w == 0 and p["leg"] in ("both", "buy"):
            side, until = 1, 1
        elif w == 2 and p["leg"] in ("both", "sell"):
            side, until = -1, 4
        else:
            continue
        x = next((j for j in end_idx[bisect.bisect_right(end_idx, i):]
                  if td_wd[j] == until), None)
        if _emit(out, i, side, _wide(ctx, i, p)):
            _plan(plan, i, x)
    _store_exit(ctx, "tbd_weekday", p, _plan_exit(plan))
    return out


SIG = ("signal",)
NOCUT = (1440,)
STOP_DR = (1.0, 2.0)


GROUP = 'tradebydata'
FAMILY = creator_family('tbd_weekday', weekday, (lambda g: {**(lambda g: {
        "leg": ("both", "buy", "sell"), "stop_dr": STOP_DR})(g), "exit_mode": SIG, "last_entry_minute": NOCUT}),
                        False, _exit_for('tbd_weekday', weekday), hold="multiday")
