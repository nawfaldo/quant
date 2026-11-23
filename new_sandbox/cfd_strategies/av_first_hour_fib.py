"""av_first_hour_fib: creator strategy (`algovibes`), from `sandbox/research/tt_algovibes.py`."""
from __future__ import annotations

import math
import numpy

from new_sandbox.cfd_context import (  # noqa: F401
    atr,
    base,
    cached,
    creator_family,
    tgt,
)


fin = math.isfinite


def _base(bars, ctx):
    return base(bars, ctx)


def _atr(bars, ctx):
    return cached(ctx, "social_atr_list", lambda: atr(bars, ctx, 14).tolist())


def _ok(b, i, p):
    return b["L"]["minute"][i] <= p.get("last_entry_minute", 10 ** 6)


NAN = float("nan")


def first_hour_fib(bars, ctx, p):
    """#163/#164. From the first hour's candle: D = its high - low; levels =
    the first hour's close + D x {-0.618 stop, +0.618 entry, +1.618 target}
    (he moved the anchor from the high to the close; `entry` 0.5 a nearer
    trigger); the first breach of the entry level -> long, stop/target at the levels. Long only in his test;
    `side` "both" adds the mirror."""
    b = _base(bars, ctx)
    c = b["L"]["c"]
    since = b["L"]["since"]
    day = b["L"]["day"]
    hh, ll, cc = base(bars, ctx)["h"], base(bars, ctx)["l"], base(bars, ctx)["c"]
    a = _atr(bars, ctx)
    out = {}
    cur = None
    lv = None
    hi = lo = NAN
    for i in range(len(c)):
        if day[i] != cur:
            cur, lv, hi, lo, fired = day[i], None, -numpy.inf, numpy.inf, False
        if since[i] < 60:
            hi, lo = max(hi, hh[i]), min(lo, ll[i])
            last_c = cc[i]
            continue
        if lv is None:
            D = hi - lo
            if not (D > 0):
                lv = ()
                continue
            lv = (last_c, D)
        if not lv or fired or not (a[i] > 0) or not _ok(b, i, p):
            continue
        anchor, D = lv
        en = p["entry"]
        up_e, dn_e = anchor + en * D, anchor - en * D
        if c[i] > up_e:
            fired = True
            out[i] = (1, max(c[i] - (anchor - en * D), 0.2 * a[i]), {"far": tgt(1, c[i], anchor + 1.618 * D)})
        elif p["side"] == "both" and c[i] < dn_e:
            fired = True
            out[i] = (-1, max((anchor + en * D) - c[i], 0.2 * a[i]), {"far": tgt(-1, c[i], anchor - 1.618 * D)})
    return {k: v for k, v in out.items() if v[2] is None or v[2]["far"] > 0 and fin(v[2]["far"])}


GROUP = 'algovibes'
FAMILY = creator_family('av_first_hour_fib', *(first_hour_fib, lambda g: {
        "side": ("long", "both"), "entry": (0.5, 0.618),
        "exit_mode": ("level", "rr_1", "days_1"), "last_entry_minute": g["last"]}, False, None))
