"""quantpad: 9 new rules posted 2026-09-28 .. 2026-11-25, split out of `tt_nov2026.py`.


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
# quantpad
# --------------------------------------------------------------------------- #

def crt(bars, ctx, p):
    """Candle range theory. quantpad 2026-11-24 ..790413, luxalgo 2026-11-22
    ..005965, thequantbuilder 2026-10-28 ..794144: a candle trades through the
    previous candle's high (low) and CLOSES back inside its range -> sell
    (buy), aiming for the other end of that range (`level`). Stop past the
    sweeping candle's extreme. quantpad: 41% reach vs 37% random, 46% needed.
    `min_sweep` (ATR) ASSUMED: how far through counts as a sweep."""
    b, o, h, l, c = _lists(bars, ctx)
    a = _atr(bars, ctx)
    first = b["first"].tolist()
    out = {}
    for i in range(1, len(c)):
        if first[i] or not (a[i] > 0):
            continue
        ph, pl = h[i - 1], l[i - 1]
        sweep = p["min_sweep"] * a[i]
        if h[i] > ph + sweep and pl < c[i] < ph and -1 in _sides(p):
            _emit(out, i, -1, F.stop_dist(-1, c[i], h[i], a[i]),
                  {"far": F.tgt(-1, c[i], pl)})
        elif l[i] < pl - sweep and pl < c[i] < ph and 1 in _sides(p):
            _emit(out, i, 1, F.stop_dist(1, c[i], l[i], a[i]),
                  {"far": F.tgt(1, c[i], ph)})
    return out


def turtle_soup(bars, ctx, p):
    """Connors & Raschke's turtle soup. quantpad 2026-11-14 ..432537: the
    market makes a new `n`-session low, then climbs back above the OLD low
    -> buy, stop just under today's low (mirror for highs, `side`). quantpad:
    won 15% not 81%, still paid on 3 of 4 markets (wins ~7x losses); on gold
    selling the break made money."""
    b, o, h, l, c = _lists(bars, ctx)
    a = _atr(bars, ctx)
    d = F.days(bars, ctx)
    idx, dhi, dlo = d["day_idx"], d["d_hi"], d["d_lo"]
    n = p["n"]
    lo_n = numpy.full(len(dhi), NAN)
    hi_n = numpy.full(len(dhi), NAN)
    for k in range(n, len(dhi)):
        lo_n[k] = dlo[k - n:k].min()
        hi_n[k] = dhi[k - n:k].max()
    run_l, run_h = d["run_l"].tolist(), d["run_h"].tolist()
    out = {}
    for i in range(len(c)):
        k = idx[i]
        if not (a[i] > 0) or not fin(lo_n[k]):
            continue
        if 1 in _sides(p) and run_l[i] < lo_n[k] and c[i] > lo_n[k]:
            _emit(out, i, 1, F.stop_dist(1, c[i], run_l[i], a[i]), None)
        elif -1 in _sides(p) and run_h[i] > hi_n[k] and c[i] < hi_n[k]:
            _emit(out, i, -1, F.stop_dist(-1, c[i], run_h[i], a[i]), None)
    return out


def _heikin(o, h, l, c):
    n = len(c)
    hc = [(o[i] + h[i] + l[i] + c[i]) / 4 for i in range(n)]
    ho = [0.0] * n
    ho[0] = (o[0] + c[0]) / 2
    for i in range(1, n):
        ho[i] = (ho[i - 1] + hc[i - 1]) / 2
    hh = [max(h[i], ho[i], hc[i]) for i in range(n)]
    hl = [min(l[i], ho[i], hc[i]) for i in range(n)]
    return ho, hh, hl, hc


def heikin_doji(bars, ctx, p):
    """TradingLab's Heikin Ashi reversal. quantpad 2026-11-19 ..981919: after
    a run (`run` same-colour HA candles) a HA doji, then two strong HA candles
    the other way with no wick on their trend side -> enter that way. Stop past
    the run's extreme, 2R in the video. `stoch` "on" adds his stochastic:
    shorts only above 80, longs only below 20 -- quantpad found it CUT profit
    in all four tests. Doji = body under `doji` of the HA range (ASSUMED 0.1)."""
    b, o, h, l, c = _lists(bars, ctx)
    a = _atr(bars, ctx)
    ho, hh, hl, hc = _heikin(o, h, l, c)
    st = F.stochastic(bars, ctx).tolist() if p["stoch"] == "on" else None
    run = p["run"]
    out = {}
    for i in range(run + 3, len(c)):
        if not (a[i] > 0):
            continue
        j = i - 2                                   # the doji
        rng = hh[j] - hl[j]
        if not (rng > 0) or abs(hc[j] - ho[j]) > 0.1 * rng:
            continue
        up = [hc[k] > ho[k] for k in range(j - run, j)]
        tol = 1e-9 * max(1.0, abs(c[i]))
        for side in _sides(p):
            if side == -1 and all(up) and all(
                    hc[k] < ho[k] and hh[k] - ho[k] <= tol for k in (i - 1, i)):
                if st is not None and not (st[i] > 80):
                    continue
                ext = max(h[j - run:i + 1])
                _emit(out, i, -1, F.stop_dist(-1, c[i], ext, a[i]), None)
            elif side == 1 and not any(up) and all(
                    hc[k] > ho[k] and ho[k] - hl[k] <= tol for k in (i - 1, i)):
                if st is not None and not (st[i] < 20):
                    continue
                ext = min(l[j - run:i + 1])
                _emit(out, i, 1, F.stop_dist(1, c[i], ext, a[i]), None)
    return out


def macd_zero_trend(bars, ctx, p):
    """The "62% win rate" MACD. quantpad 2026-11-03 ..337869 (and the "86%"
    one 2026-11-06 ..390149): MACD crosses ABOVE its signal while BELOW zero,
    price above the 200 EMA -> buy; mirror above zero under the EMA -> sell.
    Stop under the pullback (lowest low of `swing` bars), 1.5R. quantpad: 41%
    hits vs 40% break-even; a coin flip at the same moments 39.6%."""
    b, o, h, l, c = _lists(bars, ctx)
    a = _atr(bars, ctx)
    m = F.macd(bars, ctx)
    line, sig = m["macd"].tolist(), m["signal"].tolist()
    e200 = F.ema(bars, ctx, 200).tolist()
    w = p["swing"]
    out = {}
    for i in range(max(w, 1), len(c)):
        if not (a[i] > 0) or not fin(e200[i]) or not fin(sig[i - 1]):
            continue
        up = line[i - 1] <= sig[i - 1] and line[i] > sig[i]
        dn = line[i - 1] >= sig[i - 1] and line[i] < sig[i]
        if up and line[i] < 0 and c[i] > e200[i] and 1 in _sides(p):
            _emit(out, i, 1, F.stop_dist(1, c[i], min(l[i - w:i + 1]), a[i]), None)
        elif dn and line[i] > 0 and c[i] < e200[i] and -1 in _sides(p):
            _emit(out, i, -1, F.stop_dist(-1, c[i], max(h[i - w:i + 1]), a[i]), None)
    return out


def velez_first_bar(bars, ctx, p):
    """Oliver Velez's first bar. quantpad 2026-10-31 ..563982: the 20 and 200
    averages sit close together (within `tight` ATR); the session's first bar
    opens above both -> buy the break of its high, below both -> sell its low;
    stop past the first bar. Entry here = the first later close beyond that
    extreme. quantpad: followed through 51% not 87%, ~a coin flip."""
    b, o, h, l, c = _lists(bars, ctx)
    a = _atr(bars, ctx)
    e20 = F.ema(bars, ctx, 20).tolist()
    s200 = F.sma(b["c"], 200).tolist()
    first = b["first"].tolist()
    out = {}
    hi = lo = None
    bias = 0
    for i in range(len(c)):
        if first[i]:
            hi = lo = None
            bias = 0
            if (a[i] > 0 and fin(e20[i]) and fin(s200[i])
                    and abs(e20[i] - s200[i]) <= p["tight"] * a[i]):
                top, bot = max(e20[i], s200[i]), min(e20[i], s200[i])
                bias = 1 if o[i] > top else (-1 if o[i] < bot else 0)
                hi, lo = h[i], l[i]
            continue
        if not bias or hi is None or not (a[i] > 0):
            continue
        if bias == 1 and c[i] > hi:
            _emit(out, i, 1, F.stop_dist(1, c[i], lo, a[i]), None)
            bias = 0
        elif bias == -1 and c[i] < lo:
            _emit(out, i, -1, F.stop_dist(-1, c[i], hi, a[i]), None)
            bias = 0
    return out


def orb_retest(bars, ctx, p):
    """Jdub's 5-minute ORB scalp. quantpad 2026-10-28 ..454285: mark the first
    candle, wait for a close outside it, enter on the RETEST of the broken
    edge, stop on the other side, 2:1. quantpad: 33% won at 35% needed; a coin
    picking the side did the same. Here the first bar of the window is the
    range (it is the 5-minute candle at 5m), and the retest is a later bar
    trading back to the edge within `tol` ATR."""
    b, o, h, l, c = _lists(bars, ctx)
    a = _atr(bars, ctx)
    first = b["first"].tolist()
    out = {}
    hi = lo = None
    broke = 0
    for i in range(len(c)):
        if first[i]:
            hi, lo, broke = h[i], l[i], 0
            continue
        if hi is None or not (a[i] > 0):
            continue
        tol = p["tol"] * a[i]
        if not broke:
            broke = 1 if c[i] > hi else (-1 if c[i] < lo else 0)
            continue
        if broke == 1 and l[i] <= hi + tol and c[i] > hi:
            _emit(out, i, 1, F.stop_dist(1, c[i], lo, a[i]), None)
            hi = None
        elif broke == -1 and h[i] >= lo - tol and c[i] < lo:
            _emit(out, i, -1, F.stop_dist(-1, c[i], hi, a[i]), None)
            hi = None
    return out


def nr7_orb(bars, ctx, p):
    """Toby Crabel's NR7 filter on the opening range breakout. quantpad
    2026-10-06 ..374845: the 15-minute range break taken every day lost $44k;
    taken only on the day after the narrowest range of the last `nr` sessions
    it made money. Range = the window's first `or_min` minutes, entry on the
    first close beyond it, stop at the other side, out by the close."""
    b, o, h, l, c = _lists(bars, ctx)
    a = _atr(bars, ctx)
    d = F.days(bars, ctx)
    idx = d["day_idx"]
    span = d["d_hi"] - d["d_lo"]
    nr = p["nr"]
    narrow = numpy.zeros(len(span), dtype=bool)        # day k FOLLOWS an NR day
    for k in range(nr, len(span)):
        narrow[k] = span[k - 1] <= span[k - nr:k].min()
    since = b["L"]["since"]
    bar = b["bar"]
    out = {}
    hi = lo = None
    cur = None
    for i in range(len(c)):
        if idx[i] != cur:
            cur, hi, lo, done = idx[i], h[i], l[i], False
        if since[i] + bar <= p["or_min"]:
            hi, lo = max(hi, h[i]), min(lo, l[i])
            continue
        if done or not narrow[cur] or not (a[i] > 0):
            continue
        if c[i] > hi:
            done = _emit(out, i, 1, F.stop_dist(1, c[i], lo, a[i]), None)
        elif c[i] < lo:
            done = _emit(out, i, -1, F.stop_dist(-1, c[i], hi, a[i]), None)
    return out


def holy_grail(bars, ctx, p):
    """Linda Raschke's Holy Grail. quantpad 2026-10-02 ..661735: ADX above
    `adx_min` and rising, price pulls back and touches the 20 EMA -> buy one
    tick above that bar (here: the next close above its high), stop under it,
    target the last high (`level`). Mirror for downtrends via +DI/-DI.
    quantpad: fired only 95 times in 15 years on 5m ES."""
    b, o, h, l, c = _lists(bars, ctx)
    a = _atr(bars, ctx)
    x = F.adx(bars, ctx)
    adx, pdi, mdi = x["adx"].tolist(), x["pdi"].tolist(), x["mdi"].tolist()
    e20 = F.ema(bars, ctx, 20).tolist()
    piv = F.pivots(bars, ctx, 3)
    ph, pl = piv["h"].tolist(), piv["l"].tolist()
    out = {}
    for i in range(2, len(c)):
        j = i - 1                                   # the touch bar
        if not (a[i] > 0) or not fin(adx[j]) or not fin(e20[j]) or not fin(adx[j - 1]):
            continue
        if not (adx[j] > p["adx_min"] and adx[j] > adx[j - 1]):
            continue
        if pdi[j] > mdi[j] and l[j] <= e20[j] < c[j] and c[i] > h[j]:
            _emit(out, i, 1, F.stop_dist(1, c[i], l[j], a[i]),
                  {"far": F.tgt(1, c[i], ph[i])})
        elif mdi[j] > pdi[j] and h[j] >= e20[j] > c[j] and c[i] < l[j]:
            _emit(out, i, -1, F.stop_dist(-1, c[i], h[j], a[i]),
                  {"far": F.tgt(-1, c[i], pl[i])})
    return out


def rsi_violent(bars, ctx, p):
    """RSI overbought, split by volatility. quantpad 2026-10-02 ..709261 and
    2026-10-09 ..478330: shorting RSI above `level` loses on calm days and pays
    only when the last 20 sessions were in the wildest third (cutoffs from past
    years only). Here: 20-session realised range vs its trailing 250-session
    terciles. `regime` "violent" is their finding, "any" the plain rule.
    ASSUMED: RSI(14) on the bar, stop `stop` ATR, clock exit."""
    b, o, h, l, c = _lists(bars, ctx)
    a = _atr(bars, ctx)
    r = F.rsi(bars, ctx).tolist()
    d = F.days(bars, ctx)
    idx = d["day_idx"]
    span = (d["d_hi"] - d["d_lo"]) / numpy.maximum(d["d_open"], 1e-12)
    wild = numpy.zeros(len(span), dtype=bool)
    if p["regime"] == "violent":
        roll = numpy.full(len(span), NAN)
        for k in range(20, len(span)):
            roll[k] = span[k - 20:k].mean()
        for k in range(270, len(span)):
            hist = roll[k - 250:k]
            hist = hist[numpy.isfinite(hist)]
            if len(hist) and fin(roll[k]):
                wild[k] = roll[k] >= numpy.quantile(hist, 2 / 3)
    out = {}
    for i in range(1, len(c)):
        if not (a[i] > 0) or not fin(r[i]):
            continue
        if p["regime"] == "violent" and not wild[idx[i]]:
            continue
        if r[i] > p["level"] >= r[i - 1]:
            _emit(out, i, -1, float(p["stop"][4:]) * a[i], None)
    return out


CLOCK = ("time_2", "time_4", "days_1")

SPECS = {
    "nov_crt": (crt, lambda g: {
        "min_sweep": (0.0, 0.1), "side": ("both", "short"),
        "exit_mode": ("level", "rr_1", "rr_2"),
        "last_entry_minute": g["last"]}, False, None),
    "nov_turtle_soup": (turtle_soup, lambda g: {
        "n": (10, 20), "side": ("long", "both"),
        "exit_mode": ("rr_2", "rr_3", "days_1"),
        "last_entry_minute": g["last"]}, False, None),
    "nov_heikin_doji": (heikin_doji, lambda g: {
        "run": (3, 5), "stoch": ("off", "on"), "side": ("both",),
        "exit_mode": ("rr_2", "time_4", "days_1"),
        "last_entry_minute": g["last"]}, False, None),
    "nov_macd_zero_trend": (macd_zero_trend, lambda g: {
        "swing": (5, 10), "side": ("both", "long"),
        "exit_mode": ("rr_1", "rr_2", "days_1"),
        "last_entry_minute": g["last"]}, False, None),
    "nov_velez_first_bar": (velez_first_bar, lambda g: {
        "tight": (0.5, 1.0, 2.0),
        "exit_mode": ("rr_1", "rr_2", "days_1"),
        "last_entry_minute": g["last"]}, False, None),
    "nov_orb_retest": (orb_retest, lambda g: {
        "tol": (0.0, 0.1),
        "exit_mode": ("rr_2", "rr_3", "days_1"),
        "last_entry_minute": g["last"]}, False, None),
    "nov_nr7_orb": (nr7_orb, lambda g: {
        "nr": (4, 7), "or_min": (15, 30),
        "exit_mode": ("days_1", "rr_2", "rr_3"),
        "last_entry_minute": g["last"]}, False, None),
    "nov_holy_grail": (holy_grail, lambda g: {
        "adx_min": (25, 30),
        "exit_mode": ("level", "rr_1", "rr_2"),
        "last_entry_minute": g["last"]}, False, None),
    "nov_rsi_violent": (rsi_violent, lambda g: {
        "level": (80, 85), "regime": ("violent", "any"), "stop": ("atr_1", "atr_2"),
        "exit_mode": CLOCK, "last_entry_minute": g["last"]}, False, None),
}

#: Axis names that are labels, not scales, for the robustness neighbours.
CATEGORICAL = ("side", "stoch", "regime")
