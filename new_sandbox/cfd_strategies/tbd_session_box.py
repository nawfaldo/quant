"""tbd_session_box: creator strategy (`tradebydata`, TikTok posts id 2026-11-13, #3), from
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


def _atr(bars, ctx):
    return cached(ctx, "social_atr_list", lambda: atr(bars, ctx, 14).tolist())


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


def _next_at(mask_idx, e):
    """First bar index in sorted `mask_idx` strictly after `e`, or None."""
    k = bisect.bisect_right(mask_idx, e)
    return int(mask_idx[k]) if k < len(mask_idx) else None


def session_box(bars, ctx, p):
    """id 7707464542355328277 (2026-11-13, gold) + #3 (2026-11-11, USDJPY).
    Mark the high/low of a night box -- `19_24`: 19:00-24:00 NY (#3), `19_03`:
    19:00-03:00 NY (= 07:00-15:00 WIB in winter, the .id post) -- then follow
    the first break: `touch` = a buy/sell stop at the edge (#3), `close` = the
    first close outside (.id, on 5m). Stop: the other side (`box`, #3) or none
    (`wide`, .id). Close at `exit_at` NY (#3: 13:30; .id: 04:00 WIB = 16:00).
    ASSUMED: the stop order fills at the next bar's open, not at the edge."""
    k = _clock(bars, ctx)
    b = base(bars, ctx)
    a = _atr(bars, ctx)
    m, B = k["min"].tolist(), k["bar"]
    hh, ll, cc = b["L"]["h"], b["L"]["l"], b["L"]["c"]
    end = 1440 if p["box"] == "19_24" else 180

    def in_box(x):
        return x >= 1140 or (end == 180 and x < 180)

    exit_idx = numpy.flatnonzero(_at(k["min"], B, p["exit_at"])).tolist()
    out, plan = {}, {}
    bh = bl = None
    armed = False
    for i in range(len(m)):
        if in_box(m[i]):
            if m[i] >= 1140 and (i == 0 or not in_box(m[i - 1])
                                 or k["ts"][i] - k["ts"][i - 1] > 6 * 3600):
                bh, bl, armed = hh[i], ll[i], False
            elif bh is not None:
                bh, bl = max(bh, hh[i]), min(bl, ll[i])
            if bh is not None and (m[i] + B) % 1440 == end % 1440:
                armed = True
            continue
        if not armed:
            continue
        if m[i] >= p["exit_at"]:
            armed = False
            continue
        if p["trigger"] == "touch":
            up, dn = hh[i] > bh, ll[i] < bl
        else:
            up, dn = cc[i] > bh, cc[i] < bl
        if up == dn:
            continue
        side = 1 if up else -1
        if p["stop"] == "box":
            dist = stop_dist(side, cc[i], bl if side == 1 else bh, a[i])
        else:
            dist = _wide(ctx, i, p)
        armed = False
        x = _next_at(exit_idx, i)
        if _emit(out, i, side, dist):
            _plan(plan, i, x)
    _store_exit(ctx, "tbd_session_box", p, _plan_exit(plan))
    return out


SIG = ("signal",)
NOCUT = (1440,)


GROUP = 'tradebydata'
FAMILY = creator_family('tbd_session_box', session_box, (lambda g: {**(lambda g: {
        "box": ("19_24", "19_03"), "trigger": ("touch", "close"),
        "stop": ("box", "wide"), "exit_at": (810, 960), "stop_dr": (1.5,)})(g), "exit_mode": SIG, "last_entry_minute": NOCUT}),
                        False, _exit_for('tbd_session_box', session_box), hold="multiday")
