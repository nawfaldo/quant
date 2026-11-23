"""cf_runner_red_flip: creator strategy (`chartfanatics`), from `sandbox/research/tt_chartfanatics.py`."""
from __future__ import annotations

import math
import numpy

from new_sandbox.cfd_context import (  # noqa: F401
    atr,
    base,
    cached,
    creator_family,
    days,
    stop_dist,
)


fin = math.isfinite


def _lists(bars, ctx):
    b = base(bars, ctx)
    Lb = b["L"]
    return b, Lb["o"], Lb["h"], Lb["l"], Lb["c"]


def _atr(bars, ctx):
    return cached(ctx, "social_atr_list", lambda: atr(bars, ctx, 14).tolist())


def _ok(b, i, p):
    return b["L"]["minute"][i] <= p.get("last_entry_minute", 10 ** 6)


def _emit(out, i, side, dist, target=None):
    if not (dist > 0) or not fin(dist):
        return False
    if isinstance(target, dict) and any(not (v > 0) or not fin(v) for v in target.values()):
        return False
    if i not in out:
        out[i] = (side, dist, target)
    return True


def _up_days(bars, ctx):
    """Per session: the run of consecutive up closes ending at it."""
    def build():
        d = days(bars, ctx)
        dc = numpy.asarray(d["d_close"], dtype=float)
        run = numpy.zeros(len(dc), dtype=int)
        for j in range(1, len(dc)):
            run[j] = run[j - 1] + 1 if dc[j] > dc[j - 1] else 0
        return run.tolist()
    return cached(ctx, "cf_updays", build)


def runner_red_flip(bars, ctx, p):
    """"THIS 98% win rate strategy PRINTS" / "THIS daily setup signals the
    DUMP" (small-cap runners): after `days` consecutive up days, mark
    yesterday's close. Either the day runs up and then FLIPS RED (a close
    back below yesterday's close after trading above it) -> short; or it
    gaps down, bounces to yesterday's close and fails (a high at/above it,
    close back below) -> short. Stop above the day's high so far; out by the
    close or the bracket. One a day."""
    b, o, h, l, c = _lists(bars, ctx)
    a = _atr(bars, ctx)
    d = days(bars, ctx)
    run = _up_days(bars, ctx)
    idx = d["day_idx"].tolist()
    pdc, rh = d["pdc"].tolist(), d["run_h"].tolist()
    day = b["L"]["day"]
    above = {}
    done = None
    out = {}
    for i in range(1, len(c)):
        A = a[i]
        j = idx[i] - 1
        if not (A > 0 and j >= 0 and fin(pdc[i])) or day[i] == done or run[j] < p["days"]:
            continue
        if h[i] > pdc[i]:
            above[day[i]] = True
        if not _ok(b, i, p):
            continue
        if above.get(day[i]) and c[i] < pdc[i] and c[i - 1] >= pdc[i - 1] if day[i - 1] == day[i] else False:
            _emit(out, i, -1, stop_dist(-1, c[i], rh[i], A))
            done = day[i]
        elif h[i] >= pdc[i] and c[i] < pdc[i] and c[i] < o[i]:
            _emit(out, i, -1, stop_dist(-1, c[i], rh[i], A))
            done = day[i]
    return out


GROUP = 'chartfanatics'
FAMILY = creator_family('cf_runner_red_flip', *(runner_red_flip, lambda g: {
        "days": (2, 3), "exit_mode": ("days_1", "rr_2", "rr_1"),
        "last_entry_minute": g["last"]}, False, None))
