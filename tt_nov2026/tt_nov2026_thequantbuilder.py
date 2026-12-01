"""thequantbuilder: 6 new rules posted 2026-09-28 .. 2026-11-25, split out of `tt_nov2026.py`.


Source: the refresh of every creator in `results/tiktok/` on 2026-11-25 --
932 new posts listed with yt-dlp (TikTok/YouTube) and RSS (Substack), 564 with
English text; 167 passed the rule-word screen and were read. Most repeat a
family already built (`td_*` UT Bot / Zero Lag / divergence-CHoCH, ORB-15,
first-candle-vs-EMA, VWAP x EMA) or state no mechanical rule (SMC lessons,
course funnels, AI tools, meta-tests of exits and sample size). Of the 15
NEW mechanical rules (all creators), this file holds this creator's. Post = `<creator> <date> <video id tail>`.

Conventions are `tt_quantpad`'s: `compute(bars, ctx, p)` returns
`{bar: (side, stop_distance, target)}`, entry at the next bar's open, one
trade a day, flat by the window close, structural stops floored at 0.2 ATR,
`level` exits target the dict key "far". ASSUMED = the video left it open.
"""
from __future__ import annotations

import math

import numpy

from sandbox.research import tt_features as F

NAN = float("nan")
fin = math.isfinite


def _lists(bars, ctx):
    b = F.base(bars, ctx)
    Lb = b["L"]
    return b, Lb["o"], Lb["h"], Lb["l"], Lb["c"]


def _atr(bars, ctx):
    return F.cached(ctx, "tt_atr_list", lambda: F.atr(bars, ctx, 14).tolist())


def _emit(out, i, side, dist, target):
    if not (dist > 0) or not fin(dist):
        return False
    if isinstance(target, dict):
        if not target or any(not (v > 0) or not fin(v) for v in target.values()):
            return False
    elif target is not None and (not (target > 0) or not fin(target)):
        return False
    if i not in out:
        out[i] = (side, dist, target)
    return True


def _sides(p):
    return (1, -1) if p.get("side", "both") == "both" else (
        (1,) if p["side"] == "long" else (-1,))


# --------------------------------------------------------------------------- #
# thequantbuilder
# --------------------------------------------------------------------------- #

def close_volume_breakout(bars, ctx, p):
    """The research-paper breakout. thequantbuilder 2026-11-15 ..361888: the
    close above the highest close of the last `n` bars on volume at least
    `vol_mult` x normal -> buy, stop 2 ATR. ("normal" ASSUMED: 20-bar average.)
    `side` "both" adds the mirror."""
    b, o, h, l, c = _lists(bars, ctx)
    a = _atr(bars, ctx)
    v = b["L"]["v"]
    n = p["n"]
    cs = b["c"]
    hc = numpy.concatenate(([NAN], F.rolling_max(cs, n)[:-1])).tolist()
    lc = numpy.concatenate(([NAN], F.rolling_min(cs, n)[:-1])).tolist()
    vm = numpy.concatenate(([NAN], F.sma(b["v"], 20)[:-1])).tolist()
    out = {}
    for i in range(len(c)):
        if not (a[i] > 0) or not fin(hc[i]) or not fin(vm[i]):
            continue
        if v[i] < p["vol_mult"] * vm[i]:
            continue
        if c[i] > hc[i] and 1 in _sides(p):
            _emit(out, i, 1, 2.0 * a[i], None)
        elif c[i] < lc[i] and -1 in _sides(p):
            _emit(out, i, -1, 2.0 * a[i], None)
    return out


def double_top(bars, ctx, p):
    """Double top / bottom as a rule. thequantbuilder 2026-10-07 ..231073: two
    swing highs within `tol_pct` % of each other, a close below the neckline
    (the lowest low between them) -> short, stop above the second high, target
    the pattern height below the neckline (`level`). Mirror for bottoms."""
    b, o, h, l, c = _lists(bars, ctx)
    a = _atr(bars, ctx)
    piv = F.pivots(bars, ctx, p["k"])
    H, Hp, Hi, Hpi = (piv[x].tolist() for x in ("h", "h_prev", "h_i", "h_prev_i"))
    Lw, Lp, Li, Lpi = (piv[x].tolist() for x in ("l", "l_prev", "l_i", "l_prev_i"))
    tol = p["tol_pct"] / 100
    used = set()
    out = {}
    for i in range(len(c)):
        if not (a[i] > 0):
            continue
        if fin(H[i]) and fin(Hp[i]) and Hpi[i] >= 0 and abs(H[i] - Hp[i]) <= tol * H[i]:
            key = ("t", Hi[i])
            if key not in used:
                neck = min(l[Hpi[i]:Hi[i] + 1])
                if c[i] < neck and c[i - 1] >= neck:
                    used.add(key)
                    top = max(H[i], Hp[i])
                    _emit(out, i, -1, F.stop_dist(-1, c[i], top, a[i]),
                          {"far": F.tgt(-1, c[i], neck - (top - neck))})
                    continue
        if fin(Lw[i]) and fin(Lp[i]) and Lpi[i] >= 0 and abs(Lw[i] - Lp[i]) <= tol * Lw[i]:
            key = ("b", Li[i])
            if key not in used:
                neck = max(h[Lpi[i]:Li[i] + 1])
                if c[i] > neck and c[i - 1] <= neck:
                    used.add(key)
                    bot = min(Lw[i], Lp[i])
                    _emit(out, i, 1, F.stop_dist(1, c[i], bot, a[i]),
                          {"far": F.tgt(1, c[i], neck + (neck - bot))})
    return out


def _bands(b, n, k):
    cs = b["c"]
    mid = F.sma(cs, n)
    sd = numpy.full(len(cs), NAN)
    if len(cs) >= n:
        from numpy.lib.stride_tricks import sliding_window_view
        sd[n - 1:] = sliding_window_view(cs, n).std(axis=1)
    return (mid - k * sd).tolist(), mid.tolist(), (mid + k * sd).tolist()


def bb_close_fade(bars, ctx, p):
    """A close outside the Bollinger Band. thequantbuilder 2026-10-14
    ..891425: above the upper band short, below the lower long, out after two
    hours, no stop, no target (stop here `stop` ATR as a catastrophe stop)."""
    b, o, h, l, c = _lists(bars, ctx)
    a = _atr(bars, ctx)
    lo, _, hi = F.cached(ctx, ("nov_bb", 20, 2.0), lambda: _bands(b, 20, 2.0))
    out = {}
    for i in range(1, len(c)):
        if not (a[i] > 0) or not fin(hi[i]):
            continue
        if c[i] > hi[i] and c[i - 1] <= hi[i - 1]:
            _emit(out, i, -1, float(p["stop"][4:]) * a[i], None)
        elif c[i] < lo[i] and c[i - 1] >= lo[i - 1]:
            _emit(out, i, 1, float(p["stop"][4:]) * a[i], None)
    return out


def vwap_trend_or_fade(bars, ctx, p):
    """Ride the trend or fade the panic. thequantbuilder 2026-10-14 ..702112:
    `mode` "trend": price breaks its 12-candle high while above VWAP -> long
    (mirror short); "fade": price stretched `stretch` ATR from VWAP -> bet on
    the way back, target VWAP (`level`). One trade a day, same stop.
    ASSUMED: the trend side's `level` target is 3x the stop (the video says
    "same stop, same target" without the number)."""
    b, o, h, l, c = _lists(bars, ctx)
    a = _atr(bars, ctx)
    vw = F.vwap(bars, ctx).tolist()
    hh = numpy.concatenate(([NAN], F.rolling_max(b["h"], 12)[:-1])).tolist()
    ll = numpy.concatenate(([NAN], F.rolling_min(b["l"], 12)[:-1])).tolist()
    stop = float(p["stop"][4:])
    out = {}
    for i in range(len(c)):
        if not (a[i] > 0) or not fin(vw[i]) or not fin(hh[i]):
            continue
        if p["mode"] == "trend":
            if c[i] > hh[i] and c[i] > vw[i]:
                _emit(out, i, 1, stop * a[i], {"far": 3 * stop * a[i]})
            elif c[i] < ll[i] and c[i] < vw[i]:
                _emit(out, i, -1, stop * a[i], {"far": 3 * stop * a[i]})
        else:
            gap = c[i] - vw[i]
            if abs(gap) >= p["stretch"] * a[i]:
                side = -1 if gap > 0 else 1
                _emit(out, i, side, stop * a[i], {"far": F.tgt(side, c[i], vw[i])})
    return out


def panic_band_rsi(bars, ctx, p):
    """The UK100/FTSE bot's panic setup. thequantbuilder 2026-10-27 ..232161
    and 2026-10-19 ..146209: price closes below a 2-SD band around the 40-bar
    average with RSI under 35 -> buy the snap back; stop 2.5 ATR, target 2R,
    out after 24 hours (here: by the window close, or a clock exit). `monday`
    "on" adds their rule 1: on Mondays, RSI under 40 alone is enough."""
    b, o, h, l, c = _lists(bars, ctx)
    a = _atr(bars, ctx)
    lo, _, _ = F.cached(ctx, ("nov_bb", 40, 2.0), lambda: _bands(b, 40, 2.0))
    r = F.rsi(bars, ctx).tolist()
    wd = F.days(bars, ctx)["weekday"].tolist()
    out = {}
    for i in range(len(c)):
        if not (a[i] > 0) or not fin(lo[i]) or not fin(r[i]):
            continue
        hit = c[i] < lo[i] and r[i] < 35
        if p["monday"] == "on" and wd[i] == 0 and r[i] < 40:
            hit = True
        if hit:
            _emit(out, i, 1, 2.5 * a[i], None)
    return out


def first_break_volume(bars, ctx, p):
    """Breakout volume, tested. thequantbuilder 2026-10-26 ..786656: the
    day's FIRST break of the 20-candle high or low; that candle's volume
    against the 20 before it, loudest third vs quietest third. `vol` "loud"
    takes only loud breaks (the claim), "quiet" only quiet ones, "any" both."""
    b, o, h, l, c = _lists(bars, ctx)
    a = _atr(bars, ctx)
    v = b["v"]
    hh = numpy.concatenate(([NAN], F.rolling_max(b["h"], 20)[:-1])).tolist()
    ll = numpy.concatenate(([NAN], F.rolling_min(b["l"], 20)[:-1])).tolist()
    from numpy.lib.stride_tricks import sliding_window_view
    rank = numpy.full(len(v), NAN)
    if len(v) > 21:
        w = sliding_window_view(v, 21)
        rank[20:] = (w[:, :20] < w[:, 20:21]).mean(axis=1)
    rank = rank.tolist()
    day = b["L"]["day"]
    cur = None
    out = {}
    for i in range(len(c)):
        if day[i] != cur:
            cur, done = day[i], False
        if done or not (a[i] > 0) or not fin(hh[i]) or not fin(rank[i]):
            continue
        side = 1 if c[i] > hh[i] else (-1 if c[i] < ll[i] else 0)
        if not side:
            continue
        done = True
        loud = rank[i] >= 2 / 3
        quiet = rank[i] <= 1 / 3
        if (p["vol"] == "loud" and not loud) or (p["vol"] == "quiet" and not quiet):
            continue
        ref = ll[i] if side == 1 else hh[i]
        _emit(out, i, side, F.stop_dist(side, c[i], ref, a[i]), None)
    return out



SPECS = {
    "nov_close_volume_breakout": (close_volume_breakout, lambda g: {
        "n": (12, 24), "vol_mult": (1.5, 2.0), "side": ("long", "both"),
        "exit_mode": ("rr_2", "time_4", "days_1"),
        "last_entry_minute": g["last"]}, False, None),
    "nov_double_top": (double_top, lambda g: {
        "k": (3, 5), "tol_pct": (0.1, 0.2),
        "exit_mode": ("level", "rr_1", "rr_2"),
        "last_entry_minute": g["last"]}, False, None),
    "nov_bb_close_fade": (bb_close_fade, lambda g: {
        "stop": ("atr_2", "atr_4"),
        "exit_mode": ("time_2", "time_4", "days_1"),
        "last_entry_minute": g["last"]}, False, None),
    "nov_vwap_trend_or_fade": (vwap_trend_or_fade, lambda g: {
        "mode": ("trend", "fade"), "stretch": (2.0, 3.0), "stop": ("atr_1", "atr_2"),
        "exit_mode": ("level", "rr_2", "days_1"),
        "last_entry_minute": g["last"]}, False, None),
    "nov_panic_band_rsi": (panic_band_rsi, lambda g: {
        "monday": ("off", "on"),
        "exit_mode": ("rr_2", "time_4", "days_1"),
        "last_entry_minute": g["last"]}, False, None),
    "nov_first_break_volume": (first_break_volume, lambda g: {
        "vol": ("loud", "quiet", "any"),
        "exit_mode": ("rr_2", "time_4", "days_1"),
        "last_entry_minute": g["last"]}, False, None),
}

#: Axis names that are labels, not scales, for the robustness neighbours.
CATEGORICAL = ("side", "mode", "monday", "vol")
