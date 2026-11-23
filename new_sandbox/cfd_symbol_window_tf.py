"""Symbols, trading windows and timeframe.

`BAR_MINUTES` is rebound per run and per worker, so read it as
`tf.BAR_MINUTES` (this module), never import it by name.
"""
import os
import sys
from datetime import datetime, timezone

from sandbox import data
from sandbox import parquet_store as store
from new_sandbox.cfd_brokers import (  # noqa: F401
    BROKER,
    CALIBRATION,
    MODELLED,
    MODEL_VERSION,
    PROFILE,
    _argv_option,
    broker_symbol,
    load_specs,
)

# --------------------------------------------------------------------------- #
# per-symbol overrides
#
# Everything a lookup cannot infer, and nothing else. A symbol absent from this
# table is resolved entirely from the Parquet store and the terminal.
# --------------------------------------------------------------------------- #




#: Trading days a year, for annualising realised volatility. Crypto is the only
#: family that quotes through the weekend.
CALENDAR = {"btc": 365.0, "ethusd": 365.0, "ethbtc": 365.0,
            "ltcusd": 365.0, "solusd": 365.0, "xrpusd": 365.0, "dogeusd": 365.0,
            "btceur": 365.0, "etheur": 365.0}

#: CRYPTO 24/5 (user, 2026-11-10: "all crypto 24/5, weekend no"). Crypto loses
#: every bar from Friday 17:00 to Sunday 17:00 New York, the FX week, so it can
#: neither enter, exit nor read an indicator over the weekend; a position held
#: into Friday's close is next marked at Sunday's 17:00 open, like FX. On by
#: default on The5ers; CFD_CRYPTO_24_5=0/1 overrides.
CRYPTO_24_5 = os.environ.get("CFD_CRYPTO_24_5",
                             "1" if BROKER == "the5ers" else "0") == "1"


def weekend_shut(symbol):
    """True when `symbol` is a crypto market run 24/5 (no weekend bars)."""
    return CRYPTO_24_5 and symbol in CALENDAR


def fx_week(ts):
    """True while the FX week is open at NY-wall-clock stamp `ts` (seconds):
    shut from Friday 17:00 to Sunday 17:00."""
    day, minute = ts // 86_400, (ts % 86_400) // 60
    weekday = (day + 3) % 7                      # 1970-01-01 was a Thursday
    return not (weekday == 5 or (weekday == 4 and minute >= 1020)
                or (weekday == 6 and minute < 1020))


def calendar_days(symbol):
    """Trading days a year: 365 for 24/7 crypto, 252 otherwise (24/5 too)."""
    return 252.0 if weekend_shut(symbol) else CALENDAR.get(symbol, 252.0)

#: Hours added to the timestamp before the day is cut. The Asian cash sessions
#: straddle midnight New York, and without the shift one session lands in two
#: calendar days, which breaks every prior-day anchor.
SHIFT_HOURS = {"aus200": 6, "hk50": 6, "jp225": 6}

#: Sessions pinned by hand, minutes past midnight New York, `(open, close)`.
#: `derive_session` infers the rest from the volume profile; these are the ones
#: where a study already established the window and the inference should not be
#: allowed to drift away from a published result.
SESSION = {
    "xagusd": (8 * 60, 16 * 60),
    "xcuusd": (8 * 60, 14 * 60 + 30),
    "xngusd": (9 * 60, 14 * 60 + 30),
    "xpdusd": (8 * 60, 16 * 60),
    "xptusd": (8 * 60, 16 * 60),
    "xalusd": (3 * 60, 14 * 60),
    "xniusd": (3 * 60, 14 * 60),
    "xznusd": (3 * 60, 14 * 60),
    "ukoil": (9 * 60, 14 * 60 + 30),
    #: WTI pit hours, the window [[usoil-1m-is-new-york-clock]] established.
    "usoil": (9 * 60, 14 * 60 + 30),
    "xauaud": (8 * 60, 16 * 60), "xaueur": (8 * 60, 16 * 60),
    "xaugbp": (8 * 60, 16 * 60), "xagaud": (8 * 60, 16 * 60),
    "xageur": (8 * 60, 16 * 60), "xaggbp": (8 * 60, 16 * 60),
    "de40": (3 * 60, 11 * 60 + 30), "fr40": (3 * 60, 11 * 60 + 30),
    "stoxx50": (3 * 60, 11 * 60 + 30), "uk100": (3 * 60, 11 * 60 + 30),
    "aus200": (60, 8 * 60), "hk50": (3 * 60, 10 * 60), "jp225": (60, 8 * 60),
    #: US cash hours. `ustec` is the Nasdaq 100 CFD Exness actually quotes,
    #: as opposed to `nq`, whose table is the back-adjusted futures continuum
    #: ([[nq-has-two-incompatible-price-series]]).
    "ustec": (9 * 60 + 30, 16 * 60),
    #: `us500` is to `es` what `ustec` is to `nq`, and the pairing is exact.
    #: `es_1m` is the back-adjusted CME continuum -- a ratio-adjusted level
    #: nobody traded ([[es-bars-are-back-adjusted]]) -- and it stopped updating
    #: on 2026-06-24. `us500_1m` is Dukascopy's S&P 500 CFD at real index
    #: levels, imported 2026-09-20, and it is the series the broker's own
    #: `exness_us500_1m` prices: 1,333 overlapping minutes on 2026-09-17 agree
    #: to a median -0.107%, a constant offset rather than a different market.
    "us500": (9 * 60 + 30, 16 * 60),
    "btc": (9 * 60 + 30, 16 * 60), "ethusd": (9 * 60 + 30, 16 * 60),
    "ethbtc": (9 * 60 + 30, 16 * 60),
    #: The5ers-only crypto: the same US-hours `rth` as btc / ethusd.
    "ltcusd": (9 * 60 + 30, 16 * 60), "solusd": (9 * 60 + 30, 16 * 60),
    "xrpusd": (9 * 60 + 30, 16 * 60), "dogeusd": (9 * 60 + 30, 16 * 60),
    "btceur": (9 * 60 + 30, 16 * 60), "etheur": (9 * 60 + 30, 16 * 60),
    #: FundedNext-only symbols (2026-10-16): metals like silver, US cash hours,
    #: European cash hours.
    "xauusd": (8 * 60, 16 * 60),
    "us30": (9 * 60 + 30, 16 * 60), "us2000": (9 * 60 + 30, 16 * 60),
    "vixcfd": (9 * 60 + 30, 16 * 60),
    #: The volume profile puts these AUD crosses at 20:00-10:00, across
    #: midnight, which leaves an rth window with no bars; London+NY like audusd.
    "euraud": (60, 14 * 60), "gbpaud": (60, 14 * 60),
    "swi20": (3 * 60, 11 * 60 + 30), "nth25": (3 * 60, 11 * 60 + 30),
}

#: Prefer the native 30m table where both exist. The metal crosses have a
#: Dukascopy 1m archive that skips 2015-2023 and an Exness 30m series that is
#: continuous from 2021-07; the broker's own bars win.
PREFER_30M = {"xauaud", "xaueur", "xaugbp", "xagaud", "xageur", "xaggbp"}

#: The series a symbol is measured AGAINST, for the `rel_*` families.
#:
#: THIS IS THE ANSWER TO "THE STOCK STUDY ONLY LIKES TSLA", and it is worth
#: being explicit about why. A US large cap is mostly its index: on 30m bars the
#: market factor is the largest single driver of every name here, so eleven
#: stock studies are close to eleven noisy copies of one index study plus an
#: idiosyncratic remainder. Whichever name has the best cost-to-range ratio wins
#: that comparison -- and `cost` shows that is TSLA by a factor of eight -- so
#: the ranking is reporting the spread, not the strategy.
#:
#: Dividing by the benchmark removes the shared factor and leaves the
#: remainder, which is the part that could plausibly differ between names. The
#: ratio is itself a price series, so every existing construct -- a channel, a
#: z-score, a moving average -- applies to it unchanged.
#:
#: Only pairs where the benchmark is genuinely the symbol's dominant factor are
#: listed. Pairing, say, XAGUSD with an equity index would produce a ratio that
#: is neither instrument and mean nothing.
BENCHMARK = {}
for _s in ("aapl", "amd", "amzn", "avgo", "googl", "msft", "nvda", "orcl",
           "tsla", "tsm"):
    BENCHMARK[_s] = "nq"
#: JPM is a bank, not a Nasdaq name; the S&P is the closer factor, and `es` is
#: the only broad US index with a table here.
BENCHMARK["jpm"] = "es"
#: ETHUSD against BTC is the one non-equity pair where the benchmark really is
#: the dominant factor. ETHBTC is already that ratio and so is excluded -- it
#: would be divided by its own denominator.
BENCHMARK["ethusd"] = "btc"

#: Symbols for which VIX is the right volatility factor: the US equity complex
#: and nothing else.
#:
#: DELIBERATELY NOT A UNIVERSAL GATE. VIX is thirty-day implied volatility on the
#: S&P 500. Against NQ or a US large cap it is a factor reading -- the same
#: sellers, the same risk premium, mechanically linked through index options.
#: Against XAUAUD or ETHBTC it is a correlated macro series at best, and a
#: family that read it there would be testing "does US equity fear predict the
#: gold-Aussie cross", which is a different and much weaker claim wearing the
#: same name. The `exogenous` families are dropped for any symbol absent here.
VIX_FACTOR = frozenset((
    "nq", "ustec", "es", "aapl", "amd", "amzn", "avgo", "googl", "jpm", "msft", "nvda",
    "orcl", "tsla", "tsm",
))

#: Carried forward so a resolved spec can warn about the same things the old
#: registries did.
WARNING = {
    "xcuusd": "stored quote scale (2.8-6.6) differs from live MT5 (~14,000); "
              "do not deploy until the symbol conversion is reconciled",
    "de40": "Exness quotes this symbol as DE30, not DE40",
}

CLASS = {}
for _s in ("xagusd", "xcuusd", "xngusd", "xpdusd", "xptusd", "xalusd", "xniusd",
           "xznusd", "ukoil", "usoil", "xauaud", "xaueur", "xaugbp", "xagaud",
           "xageur", "xaggbp"):
    CLASS[_s] = "commodity"
for _s in ("de40", "fr40", "stoxx50", "uk100", "aus200", "hk50", "jp225",
           "ustec", "us500"):
    CLASS[_s] = "index"
for _s in ("btc", "ethusd", "ethbtc"):
    CLASS[_s] = "crypto"
#: The5ers-only crypto (2026-11-07): Binance spot vendor tables
#: (`tools/binance_backfill_1m.py`: LTCUSDT, SOLUSDT, XRPUSDT, DOGEUSDT, BTCEUR,
#: ETHEUR), filled on `the5ers_*_1m`.
THE5ERS_CRYPTO = ("ltcusd", "solusd", "xrpusd", "dogeusd", "btceur", "etheur")
for _s in THE5ERS_CRYPTO:
    CLASS[_s] = "crypto"
#: US stock CFDs. Dukascopy 1m bars, split-adjusted -- NVDA reads $120 in 2024
#: when it traded $1,200 -- so no rule here may use a dollar threshold. CVX, GS,
#: MU and PLTR have tables but are NOT quoted on this Exness account, so they
#: cannot be priced and are excluded.
for _s in ("aapl", "amd", "amzn", "avgo", "googl", "jpm", "msft", "nvda",
           "orcl", "tsla", "tsm"):
    CLASS[_s] = "stock"
#: Index futures, back-adjusted continuous series. Levels are a ratio-adjusted
#: continuum rather than real prices, so historical point costs are distorted.
for _s in ("nq", "es"):
    CLASS[_s] = "future"
#: FX majors and JPY crosses, chosen on spread against the move they offer
#: rather than on spread alone -- EURGBP is cheaper than AUDJPY in bp and ranks
#: far worse, because it moves 4.5bp an hour against AUDJPY's 10.4
#: ([[absolute-spread-inverts-the-symbol-ranking]]). Backed by Dukascopy
#: 1-minute bid bars, 2015-2026.
for _s in ("eurusd", "usdjpy", "gbpusd", "audjpy", "audusd", "eurjpy",
           "gbpjpy", "usdcad"):
    CLASS[_s] = "forex"
#: FundedNext-only symbols (2026-10-16): every other pair, index and metal its
#: terminal quotes. No vendor table -- `table_for` signals them off the
#: broker's own minutes, which start 2024.
FUNDEDNEXT_FOREX = (
    "audcad", "audchf", "audnzd", "audsgd", "cadchf", "cadjpy", "chfjpy",
    "euraud", "eurcad", "eurchf", "eurgbp", "eurhkd", "eurhuf", "eurnok",
    "eurnzd", "eursgd", "gbpaud", "gbpcad", "gbpchf", "gbpnzd", "gbpsgd",
    "mxnjpy", "nokjpy", "nzdcad", "nzdchf", "nzdjpy", "nzdsgd", "nzdusd",
    "sgdjpy", "usdchf", "usdcnh", "usddkk", "usdhkd", "usdhuf", "usdmxn",
    "usdnok", "usdsek", "usdsgd", "usdzar", "zarjpy")
FUNDEDNEXT_INDEX = ("nth25", "swi20", "us2000", "us30", "vixcfd")
for _s in FUNDEDNEXT_FOREX:
    CLASS[_s] = "forex"
for _s in FUNDEDNEXT_INDEX:
    CLASS[_s] = "index"
CLASS["xauusd"] = "commodity"

#: The universe `--symbols all` expands to. Membership is not an assertion that
#: a symbol is runnable -- `coverage` decides that against live data.
UNIVERSE = tuple(sorted(CLASS))





#: WHICH HOURS A RUN MAY TRADE. Six windows, nothing else:
#:
#:   rth          the market's own cash session (`SESSION`)
#:   offhour      the broker day, positions OPENED only while the cash session
#:                is shut (sealed as `off`)
#:   night        17:00-23:00 New York
#:   earlymorning 23:00-05:00
#:   morning      05:00-11:00
#:   afternoon    11:00-17:00
#:
#: A window replaces the session: bars, entries, flatten and the session
#: anchors (opening range, VWAP, prior close) are the window's. Every window but
#: `rth` runs on a +7h clock (`BROKER_DAY_SHIFT`) that puts the 17:00 rollover
#: at midnight, so none crosses it and no position pays a swap. Carried on each
#: spec (`spec["window"]`) so spawned workers inherit it.
BROKER_DAY_SHIFT = 7
BROKER_DAY = (60, 1439)
ROLLOVER_REAL = 17 * 60

#: Conventional sessions, real New York `(open, close)`. Named for the market
#: whose hours they are, not searched.
#: The clock windows, New York time: the day in four 6-hour slices from the
#: 17:00 rollover. With `rth` (the market's cash session) and `offhour`
#: (`off`: the broker day, entries only while the cash session is shut) these
#: are the only windows a run may name.
NAMED_WINDOWS = {
    "night": (17 * 60, 23 * 60),
    "earlymorning": (23 * 60, 5 * 60),
    "morning": (5 * 60, 11 * 60),
    "afternoon": (11 * 60, 17 * 60),
}
#: Every window, in run order; `--window all` runs them all.
WINDOWS = ("rth", "off", *NAMED_WINDOWS)
WINDOW_ALIASES = {"all": WINDOWS, "offhour": ("off",)}


def window_span(name):
    """`(open, close)` real New York minutes for a clock window, else `None`."""
    if name in ("rth", "off"):
        return None
    return NAMED_WINDOWS[window_name(name)]


def window_name(name):
    """The canonical name a window seals under (`offhour` seals as `off`)."""
    name = "off" if name == "offhour" else name
    if name not in WINDOWS:
        raise SystemExit(f"window {name!r}: use rth, offhour, "
                         f"{', '.join(NAMED_WINDOWS)} or all")
    return name


def expand_windows(text):
    """`--window` resolved to canonical names, aliases expanded, order kept."""
    out = []
    for token in "".join((text or "rth").split()).split(","):
        if not token:
            continue
        for name in WINDOW_ALIASES.get(token, (token,)):
            name = window_name(name)
            if name not in out:
                out.append(name)
    return out or ["rth"]


#: The default for a spec resolved without one. Read from the environment or
#: `--window` at import, so a script that imports the module and never names a
#: window still gets the first one it was launched with.
WINDOW = expand_windows(os.environ.get("EXNESS_WINDOW")
                        or _argv_option("--window") or "rth")[0]


def window_clock(session, shift, window=None):
    """`(session, shift_hours, rth)` for a window.

    `rth` is the market's cash session in REAL New York minutes, which wraps
    past midnight for the Asian indices -- jp225's (60, 480) on its +6h clock is
    (1140, 120) -- and is what `off` refuses entries inside.
    """
    window = window_name(WINDOW if window is None else window)
    rth = tuple((minute - shift * 60) % 1440 for minute in session)
    if window == "rth":
        return tuple(session), shift, rth
    span = window_span(window)
    if span is None:
        return BROKER_DAY, BROKER_DAY_SHIFT, rth
    opened, closed = ((minute - ROLLOVER_REAL) % 1440 for minute in span)
    # `in_session` keeps the bar AT the close, so the flatten fills at its open.
    # A window ending at the rollover has no such bar; its last bar is
    # flattened instead (`backtest`'s `last_of_day`).
    return (opened, min(closed or 1440, 1439)), BROKER_DAY_SHIFT, rth


def window_of(spec):
    """The window a resolved spec was built for; `rth` for an older one."""
    return spec.get("window", "rth")


#: Bar size the study runs on, in minutes. Set by `--bar-minutes` and passed
#: explicitly into every worker, because a spawned process re-imports this
#: module and would otherwise silently fall back to the default.
#:
#: Anything below 30 needs a 1m table; the native 30m series cannot be cut finer.
BAR_MINUTES = 30
#: 5m was measured and REMOVED rather than left as an option. On BTC its gross
#: edge per trade decayed to 13.23 bp against 16.08 at 30m, because the
#: ATR-scaled signal thresholds shrink with the bar and start firing on noise;
#: it produced more trades (1,035 against 739) and worse ones, and its family
#: pass rate fell to 17/27 from a peak of 21/27 at 15m. The usable band is
#: 30-60m, so the option is gone instead of being a trap that costs an hour.
#:
#: RESTORED FOR THE `fastbar` WAVE. That measurement was of day-scaled rules
#: on a finer bar; `fastbar` is rules DEFINED in bars -- RSI(14), EMA 9/21 --
#: which only mean what a chart trader means at 5m and 15m. The old finding
#: still stands for every other group: run them at 5m and expect the decay.
#: 1 (2026-11-16) is for the event strategies in `strategies_2`, whose rules are
#: written in minutes; run it with CFD_WARMUP_FROM so the context fits in memory.
BAR_CHOICES = (1, 5, 15, 30, 60, 120, 240, 1440)

#: 1440 means one bar a day, and daily is a different regime rather than a
#: coarser intraday one:
#:
#:   * there is no session to sit inside, so the session filters, the entry
#:     cutoffs and the flatten-at-the-close all stop meaning anything;
#:   * every family holds through the close by definition, so exits are counted
#:     in days;
#:   * families built on where price sits WITHIN a session -- opening range,
#:     initial balance, session VWAP, time of day -- have nothing to read and are
#:     excluded rather than quietly given a degenerate answer;
#:   * families that only exist across days -- turn of the month, seasonality,
#:     distance from a 52-week high, inside days -- become available.
#:
#: `Family.scope` records which side of that line each one lives on.
DAILY = 1440


#: `EXNESS_BAR_LOOKBACKS=1`: indicator lengths in BARS rather than sessions
#: (see `periods`). Seals carry `-barlb` in the bar label so they never
#: overwrite the session-scaled results.
BAR_LOOKBACKS = os.environ.get("EXNESS_BAR_LOOKBACKS") == "1"


def is_daily(bar=None):
    return (BAR_MINUTES if bar is None else bar) >= DAILY


#: Bar row layout: stamp, open, high, low, close, volume.
TS, O, H, L, C, V = range(6)


def align(bars, other):
    """`other`'s close carried onto `bars`' timestamps, causal, `None` before.

    A benchmark series is a different table with its own holidays, halts and
    row count, so it cannot be indexed alongside the symbol. Each bar takes the
    LAST benchmark close at or before its own timestamp: never a future one, and
    never interpolated. A benchmark that has not printed for a while therefore
    goes stale rather than wrong, which the families guard by requiring a
    reading at both ends of their lookback.
    """
    out = [None] * len(bars)
    stamps = [b[TS] for b in other]
    closes = [b[C] for b in other]
    cursor = 0
    for index, bar in enumerate(bars):
        while cursor < len(stamps) and stamps[cursor] <= bar[TS]:
            cursor += 1
        if cursor:
            out[index] = closes[cursor - 1]
    return out


# --------------------------------------------------------------------------- #
# protocol dates (in-sample / out-of-sample split)
# --------------------------------------------------------------------------- #

IS_END = int(datetime(2025, 1, 1, tzinfo=timezone.utc).timestamp())
OOS_END = int(datetime(2026, 8, 16, tzinfo=timezone.utc).timestamp())
LAST_IS_YEAR = 2024

#: `CFD_SPLIT=2024-2025` moves the protocol: in-sample is those calendar years
#: (no earlier year counts, whatever the data allows), out-of-sample runs from
#: the next 1 January to `CFD_OOS_END` (default: the start of today, UTC). Every
#: result file then carries `_is2024-2025` in its prefix, so a moved split never
#: overwrites the standard one.
SPLIT_TAG = ""
IS_FIRST_YEAR_FLOOR = None
if os.environ.get("CFD_SPLIT"):
    _first, _, _last = os.environ["CFD_SPLIT"].partition("-")
    IS_FIRST_YEAR_FLOOR, LAST_IS_YEAR = int(_first), int(_last or _first)
    IS_END = int(datetime(LAST_IS_YEAR + 1, 1, 1, tzinfo=timezone.utc).timestamp())
    _end = os.environ.get("CFD_OOS_END")
    OOS_END = (int(datetime.fromisoformat(_end).replace(tzinfo=timezone.utc).timestamp())
               if _end else
               int(datetime.now(timezone.utc).replace(hour=0, minute=0, second=0,
                                                      microsecond=0).timestamp()))
    SPLIT_TAG = f"_is{IS_FIRST_YEAR_FLOOR}-{LAST_IS_YEAR}"

#: Share of a day's volume the inferred session must contain. Only used for a
#: symbol `SESSION` does not pin, and a session is a research choice about which
#: part of the day to trade rather than a fact in the data -- so `profile` prints
#: the distribution and the inferred window is a starting point, not an answer.
SESSION_VOLUME_SHARE = 0.70


# --------------------------------------------------------------------------- #
# data: table discovery, coverage, session inference
# --------------------------------------------------------------------------- #

_TABLES = None


def tables():
    """Every table in the Parquet store. There is no other source any more."""
    global _TABLES
    if _TABLES is None:
        _TABLES = store.tables()
    return _TABLES


def table_for(symbol):
    """`(table, source)` for `symbol`, preferring the broker's own 30m bars."""
    minute, half = f"{symbol}_1m", f"{symbol}_30m"
    have = tables()
    if symbol in PREFER_30M and half in have:
        return half, "30m"
    if minute in have:
        return minute, "1m"
    if half in have:
        return half, "30m"
    # No vendor table: a broker-only symbol is signalled off the broker's
    # own minutes.
    if broker_minute_table(symbol) in have:
        return broker_minute_table(symbol), "1m"
    return None, None


def coverage(symbol):
    """What data exists, and which years are complete enough to select on."""
    table, source = table_for(symbol)
    if table is None:
        return {"symbol": symbol, "table": None, "runnable": False,
                "reason": "no data table"}
    span = store.bounds(table)
    if span is None:
        return {"symbol": symbol, "table": table, "runnable": False,
                "reason": "table has no rows"}
    first, last = span
    #: A year counts as complete only if the table starts before it does. The
    #: partial first year is warm-up, never a selection year.
    start_year = int(first[:4]) + (0 if first[5:] <= "01-07" else 1)
    return {"symbol": symbol, "table": table, "source": source,
            "first_row": first, "last_row": last,
            "first_full_year": max(start_year, 2018), "runnable": True}


def derive_session(symbol, table, source):
    """The liquid window, inferred from the traded volume profile.

    Takes the busiest 30-minute buckets of a recent year until they hold 80% of
    its volume, then spans first to last. The span therefore covers at least
    that 80% and usually more, since it fills any quiet buckets caught between
    two busy ones -- which is what makes it a session rather than a mask.

    Used only where `SESSION` does not pin the symbol, so a published result
    never moves because a volume profile shifted.
    """
    buckets = _half_hour_volume(symbol, table)
    total = sum(buckets)
    if total <= 0:
        raise SystemExit(f"{symbol}: no 2024 volume to infer a session from")

    # The SHORTEST contiguous run of buckets holding `SESSION_VOLUME_SHARE` of
    # the day's volume, searched circularly so a window may cross midnight.
    best = None
    for start in range(48):
        run = 0.0
        for length in range(1, 49):
            run += buckets[(start + length - 1) % 48]
            if run >= SESSION_VOLUME_SHARE * total:
                if best is None or length < best[0]:
                    best = (length, start)
                break
    if best is None:
        raise SystemExit(f"{symbol}: volume profile has no {SESSION_VOLUME_SHARE:.0%} window")
    length, start = best
    return start * 30, ((start + length - 1) % 48) * 30


def volume_profile(symbol):
    """`(buckets, shift)` -- 2024 volume in each of the day's 48 half hours."""
    have = coverage(symbol)
    if not have["runnable"]:
        raise SystemExit(f"{symbol}: {have['reason']}")
    return _half_hour_volume(symbol, have["table"]), have


def _half_hour_volume(symbol, table):
    """2024 traded volume in each of the day's 48 half hours, shift applied.

    ONE IMPLEMENTATION FOR BOTH CALLERS. `derive_session` and `volume_profile`
    each carried their own copy of this, and a copy is how the two came to
    disagree about which volume column a table has -- the rule was "30m means
    `tick_volume`", which is right for the MT5 exports and wrong for `es_30m`.
    The store reads the column the file actually contains.
    """
    buckets = [0.0] * 48
    for bar in store.read_bars(table, bar_minutes=30, start="2024-01-01",
                               end="2025-01-01",
                               shift_hours=SHIFT_HOURS.get(symbol, 0)):
        buckets[bar[TS] % 86_400 // 1_800] += bar[V]
    return buckets


def report_profile(symbol):
    """Where a symbol actually trades, so a session can be chosen rather than
    guessed. Choosing which part of the day to trade is a research decision; the
    inferred window is only where the volume is densest."""
    buckets, have = volume_profile(symbol)
    total = sum(buckets) or 1.0
    peak = max(buckets) or 1.0
    pinned = SESSION.get(symbol)
    derived = derive_session(symbol, have["table"], have["source"])
    print(f"\n{symbol}  {have['table']}  2024 volume by half hour"
          + (f"  (shifted {SHIFT_HOURS[symbol]}h)" if symbol in SHIFT_HOURS else ""))
    for index, value in enumerate(buckets):
        minute = index * 30
        mark = ""
        if pinned and pinned[0] <= minute <= pinned[1]:
            mark += " pinned"
        if derived[0] <= minute <= derived[1]:
            mark += " derived"
        print(f"  {minute//60:02d}:{minute%60:02d}  "
              f"{'#' * int(40 * value / peak):<40} {100*value/total:5.2f}%{mark}")
    print(f"  pinned  {pinned[0]//60:02d}:{pinned[0]%60:02d}-"
          f"{pinned[1]//60:02d}:{pinned[1]%60:02d}" if pinned else "  pinned  none")
    print(f"  derived {derived[0]//60:02d}:{derived[0]%60:02d}-"
          f"{derived[1]//60:02d}:{derived[1]%60:02d} "
          f"(smallest window holding {SESSION_VOLUME_SHARE:.0%})")


def all_bars(symbol, phase, bar=None):
    """Every `bar`-minute bucket, oldest first, out-of-session buckets included.

    The overnight and gap anchors are built from the out-of-session buckets, so
    they are kept here and filtered out of the traded list in `context`. In
    `select` phase the range itself cannot return a holdout row.

    One rollup serves both sources. On a native 30m table asking for 30m is a
    no-op aggregation and asking for 60m or more re-buckets correctly; asking
    for less is refused rather than silently interpolated.
    """
    spec = INSTRUMENTS[symbol]
    bar = BAR_MINUTES if bar is None else bar
    if is_daily(bar):
        return daily_bars(symbol, phase)
    if spec["source"] == "30m" and bar < 30:
        raise SystemExit(
            f"{symbol}: {spec['table']} is native 30m and cannot be cut to "
            f"{bar}m -- pick 30 or coarser, or use a symbol with a 1m table")
    table, shift = spec["table"], spec["shift_hours"]
    upper = _is_end_date() if phase == "select" else None
    volume = store.volume_column(table, spec.get("volume_column"))
    key = (f"bars:v2:{table}:{bar}m:{spec['warmup']}:{upper}:{shift}:{volume}:"
           f"{data._table_fingerprint([table])}")

    def build():
        return store.read_bars(table, bar_minutes=bar, start=spec["warmup"],
                               end=upper, shift_hours=shift, volume_col=volume)

    scope = "is" if phase == "select" else "full"
    rows = [tuple(row) for row in
            data._cached(f"families_{symbol}_{bar}m_{scope}", key, build)]
    # CFD_BROKER_HOURS=1: keep signalling off the vendor table, but drop every
    # vendor bar the broker did not quote (its market was closed), so no entry
    # or exit can land in a closed market; the flatten falls on the last bar
    # the broker quoted. Bars before the broker table starts are warm-up and
    # stay. Holding across a closure is unaffected.
    broker = broker_minute_table(symbol)
    if (os.environ.get("CFD_BROKER_HOURS") == "1" and broker != table
            and broker in tables()):
        quoted = {row[0] for row in data._cached(
            f"families_{symbol}_{bar}m_{scope}_brokerhours",
            key + f":hours:{broker}:{data._table_fingerprint([broker])}",
            lambda: store.read_bars(broker, bar_minutes=bar, start=spec["warmup"],
                                    end=upper, shift_hours=shift))}
        first = min(quoted) if quoted else None
        rows = [row for row in rows
                if first is None or row[0] < first or row[0] in quoted]
    # CFD_BROKER_SIGNALS=1 (user, 2026-11-17: "strategy and fill with broker"):
    # from the broker table's first bar on, the strategy SIGNALS off the
    # broker's own bars (its bid, its tick volume, its hours) instead of the
    # vendor's; the vendor bars before that are warm-up only. Fills are the
    # broker's already (EXNESS_FILLS_ONLY). Off by default: every search and
    # live signal stays on the vendor table.
    if (os.environ.get("CFD_BROKER_SIGNALS") == "1" and broker != table
            and broker in tables()):
        bvol = store.volume_column(broker, None)
        own = [tuple(row) for row in data._cached(
            f"families_{symbol}_{bar}m_{scope}_brokerbars",
            key + f":signals:{broker}:{bvol}:{data._table_fingerprint([broker])}",
            lambda: store.read_bars(broker, bar_minutes=bar, start=spec["warmup"],
                                    end=upper, shift_hours=shift, volume_col=bvol))]
        if own:
            first = own[0][0]
            rows = [row for row in rows if row[0] < first] + own
    if weekend_shut(symbol):
        rows = [row for row in rows if fx_week(row[0])]
    return rows


def daily_bars(symbol, phase):
    """One bar a day, aggregated from the SESSION rather than the calendar day.

    These are CFDs that quote around the clock, so a raw `SAMPLE BY 1d` would
    open each day in thin overnight trade and hand every gap and open-based
    family a price nobody traded size at. Building the day out of the session
    buckets instead makes the daily open the session open and the daily close the
    session close -- the prices a daily trader on this instrument actually sees.

    It also keeps the Asian indices honest: `SHIFT_HOURS` is applied to the 30m
    buckets before they are grouped, so one cash session lands in one day instead
    of being cut in half by midnight New York.
    """
    grouped = {}
    for bar in all_bars(symbol, phase, 30):
        if not in_session(symbol, bar[TS]):
            continue
        day = bar[TS] // 86_400
        row = grouped.get(day)
        if row is None:
            grouped[day] = [day * 86_400, bar[O], bar[H], bar[L], bar[C], bar[V]]
        else:
            row[H] = max(row[H], bar[H])
            row[L] = min(row[L], bar[L])
            row[C] = bar[C]
            row[V] += bar[V]
    return [tuple(grouped[day]) for day in sorted(grouped)]


# --------------------------------------------------------------------------- #
# resolution: a symbol becomes a spec
# --------------------------------------------------------------------------- #

#: Collapse every holding regime to a single RTH: enter and exit inside one
#: session, never hold through a close. Set by operator instruction 2026-08-29
#: -- "one day, one rth".
#:
#: It is a switch on WHAT IS BEING TESTED, not a parameter. The 33 `swing` and 7
#: `overnight` families were selected while they could hold overnight, so under
#: this flag every one of them is an unselected cell. `backtest` is the only
#: place it is read, and daily bars are unaffected because they have no session
#: to flatten against.
SESSION_ONLY = True

#: THE MULTI-DAY LIVE MODEL. Both off for every sealed result; set from the
#: environment so spawned workers see them, and recorded in the seal.
#:
#: `FULL_DAY` keeps every bar the market prints instead of the session window.
#: A `multiday` family still ENTERS only in session, where the spread is the
#: one the study priced, but it is held and WATCHED on every bar -- the account
#: carries no broker-side stop, so a position left overnight is only protected
#: if the runtime reads the overnight bars. Without this the stop is inert from
#: the close to the next open ([[session-filtered-bars-make-overnight-stops-inert]]).
#: Porting a `multiday` sleeve therefore means the runtime and the feeds daemon
#: must watch these markets around the clock, not just in session.
FULL_DAY = os.environ.get("EXNESS_FULL_DAY") == "1"
#: The account's swap-free status. Unknown on 2026-09-23: the one position that
#: crossed a 17:00 New York rollover (a USDJPY short, spec -13.7 points) was
#: charged 0.00. Off charges the quoted swap; on charges nothing.
SWAP_FREE = os.environ.get("EXNESS_SWAP_FREE") == "1"

#: MODELLED COST for the symbols whose Exness minute table is too short to price
#: an in-sample year -- fr40, stoxx50, aus200, ethbtc, which the terminal only
#: serves from 2026-06/08. `fill_models.modelled_minutes` fills the years before
#: that with a spread model (its own intraday shape, the peers' monthly regime,
#: calibrated leave-one-out) and the vendor's own price path. On by default so
#: they can be screened; every seal they write says `modelled_cost`, and none
#: of them goes near the book before it is re-checked on real fills.
#: `EXNESS_MODELLED_COST=0` refuses them again, as before.
MODELLED_COST = os.environ.get("EXNESS_MODELLED_COST", "1") == "1"


def modelled_cost(symbol):
    """True when `symbol`'s early fills are priced by the spread model."""
    return (MODELLED_COST and BROKER == "exness"
            and symbol in MODELLED)


def _model_tag(symbol):
    """Cache-key fragment: model version, calibration and the peers' tables."""
    peers, start = MODELLED[symbol]
    return (f"{MODEL_VERSION}:{sorted(CALIBRATION.items())}:{start}:"
            f"{data._table_fingerprint([broker_minute_table(p) for p in peers])}")

#: New York weekdays a NEW position may be opened on, or `None` for every day.
#:
#: `EXNESS_ENTRY_DAYS=sat,sun` asks whether a family is worth running on the
#: WEEKEND ALONE -- the hours a crypto sleeve can trade while every FX and index
#: sleeve is shut, and the only hours a PC that is off the rest of the week
#: would need to be on. Only entries are gated: a position still exits by its
#: own rules, and under `SESSION_ONLY` that is inside the same session anyway.
#: The day is the stamp's own calendar day, which for every unshifted market is
#: the New York date. A weekend run seals to its own file (`output_path`), so it
#: can never overwrite the seven-day study.
_WEEKDAYS = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}


def _entry_days(text):
    if not text:
        return None
    days = frozenset(_WEEKDAYS[part.strip().lower()[:3]]
                     for part in text.split(",") if part.strip())
    return days or None


ENTRY_DAYS = _entry_days(os.environ.get("EXNESS_ENTRY_DAYS"))


def entry_days_tag():
    """`sat+sun`, say, for a restricted run; `None` for every day."""
    if ENTRY_DAYS is None:
        return None
    names = {v: k for k, v in _WEEKDAYS.items()}
    return "+".join(names[d] for d in sorted(ENTRY_DAYS))


def rth_flags(bars, spec):
    """Per bar, True while the market's cash session is open (`off` only)."""
    opened, closed = spec["rth"]
    shift = spec["shift_hours"] * 60
    out = []
    for bar in bars:
        minute = (bar[TS] // 60 - shift) % 1440
        out.append(opened <= minute < closed if opened < closed
                   else minute >= opened or minute < closed)
    return out


INSTRUMENTS = {}


def register_series(name, window=None):
    """Install a DATA-ONLY spec for `name`, enough to load its bars and no more.

    A benchmark is read, never traded, so it needs a table, a session and a
    timestamp shift -- and none of the contract metadata, spread or FX rate that
    `resolve` demands and that would make a study fail because the reference
    series happens not to be quoted on this account. `es` is exactly that case:
    it has no Exness symbol at all, and it is JPM's benchmark.

    A real spec always wins. If the benchmark is also being studied, `resolve`
    has already put the full entry in `INSTRUMENTS` and this leaves it alone.
    A data-only spec built for another window is rebuilt: the benchmark has to
    sit on the traded symbol's clock, or its prior-day anchors land a day away.
    """
    window = window_name(WINDOW if window is None else window)
    have_spec = INSTRUMENTS.get(name)
    if have_spec is not None and (not have_spec.get("reference_only")
                                  or window_of(have_spec) == window):
        return have_spec
    have = coverage(name)
    if not have["runnable"]:
        raise SystemExit(f"{name}: cannot be used as a benchmark -- {have['reason']}")
    session = SESSION.get(name) or derive_session(name, have["table"],
                                                  have["source"])
    session, shift, _ = window_clock(session, SHIFT_HOURS.get(name, 0), window)
    INSTRUMENTS[name] = {
        "window": window,
        "symbol": name, "asset_class": CLASS.get(name, "other"),
        "table": have["table"], "source": have["source"],
        "warmup": f"{max(int(have['first_row'][:4]), 2011)}-01-01",
        "first_full_year": have["first_full_year"],
        "first_row": have["first_row"], "last_row": have["last_row"],
        "session": tuple(session), "shift_hours": shift,
        "calendar": calendar_days(name), "reference_only": True,
    }
    return INSTRUMENTS[name]


def have_vix():
    """Whether the VIX series exists at all.

    IT DOES NOT, ON THIS STORE. `vix_1d` was a QuestDB table and was never
    exported to Parquet, so every `exogenous` family is unrunnable rather than
    wrong. `families_for` refuses them on this, which is the same refusal path a
    symbol outside `VIX_FACTOR` takes -- so they are reported as not selected
    instead of quietly scoring against a series of zeros.
    """
    return store.has_table("vix_1d")


def benchmark_closes(symbol, phase, bars, bar=None):
    """The benchmark's close carried onto `bars`' timestamps, or `None`.

    Alignment is by timestamp with `ind.align`, which takes the last benchmark
    bar at or before each symbol bar. Both series bucket on the same grid, so
    intraday that is the benchmark bar that CLOSES at the same instant as the
    symbol's -- and since every entry fills at the next bar's open, reading it
    is not lookahead. Daily is the same statement one bar coarser: both closes
    belong to session date D and the fill is D+1's open.

    A benchmark whose table is missing is a hard failure rather than a silent
    `None`: the alternative is a `rel_*` family quietly producing no signals and
    being reported as "no cell passed".
    """
    name = BENCHMARK.get(symbol)
    if name is None:
        return None
    register_series(name, window_of(INSTRUMENTS[symbol]))
    return align(bars, all_bars(name, phase, bar))


def resolve(symbol, allow_stale=False, specs=None, window=None):
    """Everything the engine needs about `symbol`, assembled from live sources.

    Raises rather than guesses. A symbol with no table, no broker quote, or only
    a weekend spread is refused here instead of silently producing a number.
    """
    snapshot = specs or load_specs()
    spec = snapshot["symbols"].get(symbol)
    if spec is None:
        raise SystemExit(f"{symbol}: absent from the spec snapshot; re-run `specs`")
    if "error" in spec:
        raise SystemExit(f"{symbol}: {spec['error']}")

    have = coverage(symbol)
    if not have["runnable"]:
        raise SystemExit(f"{symbol}: {have['reason']}")

    # THE BROKER'S OWN MINUTE TABLE IS NOT OPTIONAL, because it is what every
    # fill in this study is priced from: the spread in the minute the entry
    # happened, the entry moved by the feed's publish lag, and the exit as a
    # late market order (`fill_maps`). Without it there is nothing to price
    # against and the only alternative is the idealised bar fill.
    #
    # REFUSED RATHER THAN SCORED ON THE OLD MODEL. A sweep that silently mixed
    # the two would rank the execution model instead of the rules -- an
    # uncovered symbol would keep a stop filled to the digit while a covered
    # one paid a whole bar for the same stop, and the ranking would be the
    # coverage map. Twenty-one of the forty-eight have the table.
    if not has_broker_minutes(symbol):
        raise SystemExit(
            f"{symbol}: no {broker_minute_table(symbol)} in the store, so its "
            f"fills cannot be priced the way the account fills them. Import "
            f"the broker's minute bars for {broker_symbol(symbol)} first; "
            f"this study does not score a symbol on the idealised bar fill.")

    quoted_at = spec.get("quoted_at")
    if quoted_at != "session" and not allow_stale:
        raise SystemExit(
            f"{symbol}: spread was read at {quoted_at}, which is the last quote "
            "before the close and not tradeable. Run `spreads` while the market "
            "is open, or pass --stale-spreads to accept it knowingly.")

    currency = spec.get("currency_profit") or "USD"
    fx = (snapshot.get("fx_to_usd") or {}).get(currency)
    if fx is None:
        raise SystemExit(f"{symbol}: no USD rate for {currency}")

    session = SESSION.get(symbol) or derive_session(
        symbol, have["table"], have["source"])
    window = window_name(WINDOW if window is None else window)
    session, shift, rth = window_clock(session, SHIFT_HOURS.get(symbol, 0),
                                       window)
    warmup = f"{max(int(have['first_row'][:4]), 2011)}-01-01"
    # CFD_WARMUP_FROM=2022: read no bar before that year (unset: the whole
    # table, as every sealed result). For a run whose longest look-back is a
    # year and whose in-sample starts in 2024; it is what makes 1m bars fit.
    if os.environ.get("CFD_WARMUP_FROM"):
        warmup = max(warmup, f"{int(os.environ['CFD_WARMUP_FROM'])}-01-01")

    resolved = {
        "symbol": symbol, "asset_class": CLASS.get(symbol, "other"),
        "broker": spec["broker"], "table": have["table"],
        "source": have["source"], "warmup": warmup,
        "first_full_year": have["first_full_year"],
        "first_row": have["first_row"], "last_row": have["last_row"],
        "session": tuple(session), "shift_hours": shift, "rth": rth,
        "window": window,
        "calendar": calendar_days(symbol),
        "multiplier": spec["multiplier"], "contract_size": spec["contract_size"],
        "tick_size": spec["tick_size"], "tick_value": spec["tick_value"],
        "volume_min": spec["volume_min"], "volume_step": spec["volume_step"],
        "volume_max": spec["volume_max"],
        "currency_profit": currency, "fx_to_usd": fx,
        # Financing. `point` and the swap fields arrive from `swaps`; a snapshot
        # taken before that command existed has neither, and `financing_price`
        # reads `swap_mode is not 1` and charges nothing -- which reproduces the
        # old behaviour exactly rather than crashing or guessing.
        "point": spec.get("point"),
        "swap_mode": spec.get("swap_mode"),
        "swap_long": spec.get("swap_long"),
        "swap_short": spec.get("swap_short"),
        "swap_rollover3days": spec.get("swap_rollover3days"),
        "spread_bp": spec["spread_bp"], "spread_quoted_at": quoted_at,
        "reference_price": spec.get("price"),
        "warning": WARNING.get(symbol),
    }
    INSTRUMENTS[symbol] = resolved
    return resolved


def _is_end_date():
    """`IS_END` as the `YYYY-MM-DD` the `select` phase reads bars up to
    (exclusive). Follows `CFD_SPLIT`; 2025-01-01 by default."""
    return datetime.fromtimestamp(IS_END, tz=timezone.utc).strftime("%Y-%m-%d")


def is_years(symbol):
    first = INSTRUMENTS[symbol]["first_full_year"]
    # AN EXPLICIT LATER START, opt-in per symbol:
    # `EXNESS_IS_FIRST_YEAR=ethusd:2021`. Measured 2026-09-28: the broker's
    # ETH table quotes a 172 bp median spread in 2020 (1-10 bp from 2022), so
    # every intraday ETH cell lost ~95% in 2020 and then could not meet the
    # 0.1-lot floor for the rest of the window -- the gate was scoring 2020's
    # quotes, not the rule ([[ethusd-2020-broker-spread-is-170bp]]).
    # Raise-only; `cfd_tt_families` names its output files after it.
    for item in os.environ.get("EXNESS_IS_FIRST_YEAR", "").split(","):
        name, _, value = item.strip().partition(":")
        if name == symbol and value.isdigit():
            first = max(first, int(value))
    if IS_FIRST_YEAR_FLOOR is not None:
        first = max(first, IS_FIRST_YEAR_FLOOR)
    return tuple(year for year in range(first, LAST_IS_YEAR + 1))


def min_positive_years(symbol):
    years = is_years(symbol)
    return len(years) if len(years) <= 3 else len(years) - 1


def is_start(symbol):
    return int(datetime(is_years(symbol)[0], 1, 1,
                        tzinfo=timezone.utc).timestamp())


def periods(symbol, bar=None):
    """Every lookback the study uses, expressed in BARS of the current size.

    All of them are defined as a number of sessions and then converted, so
    "20-day EMA" stays a 20-day EMA whether that is 20 bars daily or 480 bars at
    5 minutes. A lookback written as a fixed bar count would silently become a
    different amount of history at every timeframe.

    With `BAR_LOOKBACKS` every INDICATOR length is instead counted in bars at
    its daily-chart setting -- the numbers daily mode already uses -- so RSI(14)
    is 70 minutes at 5m and 56 hours at 4h, and the indicator speeds up with
    the bar. What stays in sessions: `session` (exits, annualising), `swing`
    day-count exits, `year` (the 52-week high), and every unconverted session
    count below. Stops are on the daily range either way.
    """
    opened, closed = INSTRUMENTS[symbol]["session"]
    per_session = (1 if is_daily(bar)
                   else 1440 // (bar or BAR_MINUTES) if FULL_DAY
                   else max(2, (closed - opened) // (bar or BAR_MINUTES) + 1))
    k = 1 if BAR_LOOKBACKS else per_session
    return {
        "session": per_session, "unit": k,
        "atr": 14 if BAR_LOOKBACKS else 2 * per_session,
        "vol": 20 * k, "long_vol": 100 * k,
        "trend": {"ema_20d": 20 * k, "ema_50d": 50 * k},
        "zscore": (k, 2 * k, 5 * k),
        "fast": (k, 2 * k),
        "slow": (5 * k, 10 * k, 20 * k),
        # 252 sessions is the real 52 weeks. 55 is a quarter, and using it for
        # `high_52w` would have named the family after a year and handed it
        # eleven weeks.
        "channels": (k, 2 * k, 4 * k,
                     10 * k, 20 * k, 55 * k,
                     252 * k),
        "year": 252 * k,
        # 14 sessions is Wilder's default and 2 sessions is the short
        # mean-reversion variant. Written in sessions so daily gets (2, 14)
        # rather than the (1, 2) a bar-count would have collapsed to.
        "rsi": (max(2, 2 * k), max(3, 14 * k)),
        "volume": (5 * k, 20 * k),
        "compress": (5 * k, 10 * k, 20 * k),
        "swing": {"days_5": 5 * per_session, "days_15": 15 * per_session},

        # ---- lookbacks for the families added in the second wave ------------
        # Same rule as everything above: written in SESSIONS and converted, so a
        # "14-day ADX" is 14 days at every bar size rather than 14 bars that
        # mean two hours at 30m and three weeks daily. Each tuple is kept to two
        # values wherever one short and one long reading answer the question,
        # because these are multiplied by the shared 72-cell `common` grid and a
        # third value costs 144 cells per own-axis combination.
        "xma_fast": (k, 2 * k),
        "xma_slow": (5 * k, 20 * k),
        # A ladder rather than an axis: `xma_ribbon` reads the SPREAD of all
        # five at once, so they are one setting, not five.
        "ribbon": tuple(m * k for m in (1, 2, 4, 8, 16)),
        "stoch": (k, 5 * k),
        "stoch_smooth": max(2, k // 2),
        "cci": (2 * k, 10 * k),
        # 12/26/9 sessions is the textbook setting in this study's units; the
        # short triple is the same shape compressed into a single session, which
        # is what a 30m trader would actually watch.
        "macd": ((max(2, k // 2), k, max(2, k // 3)),
                 (12 * k, 26 * k, 9 * k)),
        "adx": (max(4, 2 * k), max(6, 14 * k)),
        "aroon": (5 * k, 20 * k),
        # The SAME periods as `rsi`, deliberately. The whole thesis of `mfi` is
        # that weighting by money rather than by price picks different bars out
        # of the identical construction, and running the two at different
        # lookbacks would confound that with a horizon difference. A 14-session
        # MFI at a 75 threshold also barely fires -- 8 signals in eleven
        # thousand bars -- because the flow sums smooth far harder than the
        # price sums do, so the thresholds sit lower than `rsi`'s as well.
        "mfi": (max(2, 2 * k), max(3, 14 * k)),
        "cmf": (5 * k, 20 * k),
        # OBV is a cumulative line, so it is read through a channel on itself
        # rather than through a level. Longer than the price channels on
        # purpose: a divergence needs both series to have made a swing.
        "obv": (10 * k, 40 * k),
        "linreg": (2 * k, 10 * k),
        "er": (2 * k, 10 * k),
        # The variance ratio needs a horizon AND a sample to measure it over.
        # The window is fixed at 100 sessions so the step is the only axis --
        # sweeping both would make a regime reading a two-dimensional search.
        "vr_step": (k, 5 * k),
        "vr_window": 100 * k,
        "skew": (20 * k,),
        # A fractal wing in BARS, not sessions: it is a shape in the bar series
        # and a 14-bar wing at 30m would need a full session either side before
        # a pivot could confirm, which is not a swing point, it is a channel.
        "wing": (2, 3, 5),
        "rel": (k, 5 * k, 20 * k),

        # ---- the fourth wave: the night, the almanac, the horizon -----------
        # SESSION COUNTS, LEFT UNCONVERTED, and that is a deliberate exception
        # to the rule every line above obeys.
        #
        # Everything else here is written in sessions and multiplied into bars
        # because the family indexes a bar array. These five are read by
        # families that run on DAILY bars only -- where the two units are the
        # same number -- or by the night families, which index a table keyed by
        # SESSION rather than by bar. Multiplying them would turn "the last
        # twelve months" into twelve months of half-hours, which is three weeks.
        #
        # `axes` enforces the other half of the deal by refusing to build these
        # families anywhere the assumption does not hold.
        "nights": (20, 60),
        # A quarter, a half and a year. The three horizons the time-series
        # momentum literature is written in, and none of them reachable by
        # `p["channels"]`, which stops at 55 sessions before jumping to 252.
        "horizon": (63, 126, 252),
        # The month that 12-1 momentum SKIPS. One value: the construct is "skip
        # the reversal month", and sweeping the skip length would turn a stated
        # hypothesis into a search for whichever gap happened to work.
        "skip": (21,),
        # Faber's ten-month filter in sessions, and its half.
        "faber": (100, 200),
        # The windows a peak and its age are measured over: a quarter, a year.
        "peak": (63, 252),
        # Turtle-scale channels. `swing_donchian` stops at 55 sessions, so the
        # entire months-scale breakout literature -- the thing most people mean
        # by "trend following" -- was unreachable at any timeframe.
        "long_channel": (100, 200, 252),
        # The three horizons a trend-agreement rule votes over. The SAME numbers
        # as `horizon` on purpose: `multi_horizon_trend` is `tsmom`'s ensemble,
        # and voting over different lookbacks than the single-horizon family
        # uses would make the comparison between them meaningless.
        "vote": (63, 126, 252),
        # Long-horizon reversal. Two and four years rather than the literature's
        # three-to-five, because the stock tables begin 2019-12-31 with no
        # warm-up at all: a five-year lookback would not produce its first
        # reading until 2025, which is outside the in-sample window entirely.
        # Even at two years a stock cell is blind until 2022.
        "reversal": (504, 1008),
        # VIX windows, in sessions: a fortnight and a quarter.
        "vix": (10, 63),
        # THE REGRESSION WINDOW, AND IT IS NOT `rel`. `crossasset` estimates a
        # correlation and a beta rather than reading a ratio, and an estimate
        # needs a sample: `p["rel"]` starts at ONE SESSION, which on a daily bar
        # is a single return and cannot produce a covariance at all. Measured on
        # ETHUSD against BTC, the daily one-session cell returned no readings
        # for the entire history -- a third of the group's budget spent on cells
        # that could never fire, and three neighbours the robustness test would
        # have counted as failures for the wrong reason. A month and a quarter
        # of returns are the shortest windows worth regressing.
        "pair": (20 * k, 60 * k),

        # ---- the sixth wave: path statistics, microstructure, filters ------
        # EVERY ONE CARRIES A FLOOR IN BARS, and that is the exception this wave
        # needs. The rule above is "write it in sessions and convert", which on
        # a daily bar makes `5 * k` equal to five. Five bars is a
        # legal moving-average period and is NOT a legal sample for a scaling
        # exponent, an entropy, a runs test or a fourth moment -- those return
        # `None` for the entire history at that length, which the grid would
        # spend budget on and `select` would report as "no cell passed".
        #
        # So each of these is `max(floor_in_bars, sessions * k)`: the
        # session reading wherever there is enough of it, and the shortest
        # window the statistic is defined on otherwise. The floors are the
        # estimators' own requirements, not preferences -- `hurst_exponent`
        # needs four times its longest lag, `permutation_entropy` needs enough
        # bars to fill a six-bin histogram, `tail_ratio` needs five returns in
        # each tail.
        "hurst": (max(64, 10 * k), max(128, 40 * k)),
        "entropy": (max(40, 5 * k), max(120, 20 * k)),
        # One value, exactly like `skew`. The fourth moment is a slow reading
        # and two lookbacks of it would be two noisy copies of one statement.
        "kurtosis": (max(120, 20 * k),),
        "autocorr": (max(60, 5 * k), max(160, 20 * k)),
        # LAGS ONE AND TWO ONLY. Lag 1 is "does the last bar continue" and lag 2
        # is the first lag at which a bid-ask bounce has decayed, so the pair is
        # a real question. Past that the estimate's standard error swamps the
        # coefficient at any window a trading rule can afford.
        "lags": (1, 2),
        "runs": (max(40, 5 * k), max(120, 20 * k)),
        "kendall": (max(30, 2 * k), max(100, 10 * k)),
        "tails": (max(150, 20 * k),),
        "jump": (max(30, 2 * k), max(100, 10 * k)),
        "semi": (max(40, 5 * k), max(120, 20 * k)),
        # SHORT AND LONG, AND THE FAMILY READS THE RATIO. Amihud's level is in
        # whatever volume unit the table happens to carry -- a tick count on one
        # feed and a contract count on another -- so a threshold on it would
        # rank feeds rather than markets. The short window against the long one
        # is dimensionless and needs no extra array to normalise it.
        "amihud": (max(20, 5 * k), max(120, 20 * k)),
        "estimator": (max(20, 5 * k), max(120, 20 * k)),
        "bulk": (max(10, k), max(40, 5 * k)),
        # `(high_period, low_period)` pairs for the roofing filter, in bars. The
        # band is everything between them, so the pair IS the construct and the
        # two numbers cannot be swept independently without producing cells
        # whose passband is empty or inverted. A LABEL, therefore, and in
        # `CATEGORICAL` for the same reason `macd_set` is.
        "roof": ((max(20, 2 * k), max(5, k // 2)),
                 (max(60, 10 * k), max(8, 2 * k))),
        "fisher": (max(10, k), max(30, 5 * k)),
        # FRACTIONAL DIFFERENCING ORDERS, not periods. 0.3 keeps most of the
        # memory and is barely stationary; 0.6 is past the point where most
        # price series pass an ADF test and still keeps far more history than a
        # first difference. Two values because the question is whether memory
        # helps at all, not what the optimal order is -- searching d would be
        # fitting the transform to the answer.
        "fracdiff": (0.3, 0.6),
        # `(minimum, maximum)` clamp for the cycle estimator, in bars. Not an
        # axis: it is the range the measurement is allowed to report, and
        # sweeping it would be sweeping the answer.
        "cycle": (max(8, k // 2), max(20, 4 * k)),
        "halflife": (max(60, 10 * k), max(200, 40 * k)),
        "quantile": (max(20, 4 * k), max(120, 20 * k)),
        # CUSUM thresholds as a multiple of trailing volatility. The filter
        # resets after every event, so the multiple sets how many events a year
        # there are, and one and two sigma are the two orders of magnitude worth
        # separating at any timeframe.
        "cusum": (1.0, 2.0),
    }


def in_session(symbol, ts):
    opened, closed = INSTRUMENTS[symbol]["session"]
    return opened <= ts % 86_400 // 60 <= closed


def broker_minute_table(symbol):
    """The store table holding the broker's own one-minute bars for `symbol`."""
    return f"{PROFILE['table_prefix']}{broker_symbol(symbol).lower()}_1m"


def has_broker_minutes(symbol):
    """Whether this symbol can be priced the way the account fills it."""
    return broker_minute_table(symbol) in tables()
