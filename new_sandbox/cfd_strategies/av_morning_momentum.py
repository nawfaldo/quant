"""av_morning_momentum: creator strategy (`algovibes`), from `sandbox/research/tt_algovibes.py`."""
from __future__ import annotations

import math

import numpy
from new_sandbox.cfd_context import (  # noqa: F401
    atr,
    base,
    cached,
    creator_family,
    days,
    sma_array,
)


fin = math.isfinite


def _base(bars, ctx):
    return base(bars, ctx)


def _atr(bars, ctx):
    return cached(ctx, "social_atr_list", lambda: atr(bars, ctx, 14).tolist())


def _ok(b, i, p):
    return b["L"]["minute"][i] <= p.get("last_entry_minute", 10 ** 6)


def _daily(bars, ctx):
    """Per-session OHLC arrays (completed sessions) and the bar->session map."""
    d = days(bars, ctx)
    return d, d["d_open"], d["d_hi"], d["d_lo"], d["d_close"]


def _first_bar_events(bars, ctx, p, ok_long, ok_short=None):
    """Enter on the first bar of session j+1 where `ok_*[j]` is True (j is the
    completed session). Stop `stop` x the 14-bar ATR."""
    b = base(bars, ctx)
    a = cached(ctx, "social_atr_list", lambda: atr(bars, ctx, 14).tolist())
    d = days(bars, ctx)
    idx = d["day_idx"].tolist()
    first = b["first"].tolist()
    mult = float(p["stop"][4:])
    out = {}
    for i in range(len(first)):
        if not first[i] or not (a[i] > 0):
            continue
        if b["L"]["minute"][i] > p.get("last_entry_minute", 10 ** 6):
            continue
        j = idx[i] - 1
        if j < 0:
            continue
        if ok_long[j]:
            out[i] = (1, mult * a[i], None)
        elif ok_short is not None and ok_short[j]:
            out[i] = (-1, mult * a[i], None)
    return out


def _sma(x, n):
    return sma_array(numpy.asarray(x, dtype=float), n)


def morning_momentum(bars, ctx, p):
    """#2 (2026-10). "This strategy made $267,715": yesterday was volatile
    (its range at least `vol` x the 20-day mean range) and by 60 minutes
    after the open (his 10:30 NY) price sits at least `thr` x yesterday's
    range away from today's open -> trade that way at that bar, out at the
    close (his 15:55). His NQ: 962 trades, Sharpe 1.22, PF 1.3 in discovery
    + validation; the FROZEN forward test lost (Sharpe -0.56)."""
    b = _base(bars, ctx)
    c = b["L"]["c"]
    since = b["L"]["since"]
    d, o, h, l, cl = _daily(bars, ctx)
    rng = h - l
    mean_r = _sma(rng, 20)
    idx = d["day_idx"].tolist()
    dop = d["open"].tolist()
    a = _atr(bars, ctx)
    out = {}
    done = set()
    for i in range(len(c)):
        j = idx[i] - 1
        if j < 20 or idx[i] in done or since[i] < 60:
            continue
        done.add(idx[i])
        if not (fin(mean_r[j]) and rng[j] >= p["vol"] * mean_r[j]):
            continue
        move = c[i] - dop[i]
        if abs(move) < p["thr"] * rng[j] or not (a[i] > 0) or not _ok(b, i, p):
            continue
        side = 1 if move > 0 else -1
        out[i] = (side, float(p["stop"][4:]) * a[i], None)
    return out


GROUP = 'algovibes'
FAMILY = creator_family('av_morning_momentum', *(morning_momentum, lambda g: {
        "vol": (1.0, 1.25), "thr": (0.15, 0.25), "stop": ("atr_2", "atr_4"),
        "exit_mode": ("days_1", "rr_1"), "last_entry_minute": g["last"]}, False, None))
