"""The The5ers High Stakes $5,000 two-step challenge book on the new_sandbox
The5ers pool: `fundednext_combined_strategies` (the FundedNext canon pipeline)
ported to The5ers (user 2026-11-20: "build the5ers_combined_strategies.py,
build canon like fundednext in new sandbox").

    py -m new_sandbox.the5ers_combined_strategies logs [--workers N] [--only GLOB,GLOB]
    py -m new_sandbox.the5ers_combined_strategies combine      # -> the5ers_combined/ + the5ers_combined_leverage/
    py -m new_sandbox.the5ers_combined_strategies baseline
    py -m new_sandbox.the5ers_combined_strategies book [--workers N] [--paths 10000] [--fold-paths 4000] [--floor PCT]
    py -m new_sandbox.the5ers_combined_strategies test [--again] [--seal ID]
    py -m new_sandbox.the5ers_combined_strategies canon [--seal ID]
    py -m new_sandbox.the5ers_combined_strategies canon --seal ID --as-is   # the seal + its tests, no re-dial

SLOW CANON (user 2026-11-22, "make slow the canon ... and do for the5ers"), all
behind switches (unset = everything below, unchanged):
  T5_CS_POOL=all  the pool = every copy of the eight folders AS GIVEN (all_copies:
           key <file>@<stop>/<signal>/<proto>, params S for ss / the last wf fold
           D), k = the ladder rule (`_copy_k`) on each copy's 2024-2025 logged
           trades only; NO `combine` (no best copy by 2026, no 2026 ranking).
           `logs` first copies every group already logged identically in
           T5_CS_SEED (default .twohost/t5cs_logs/cache, read only);
           `logs --seed-only` stops there.
  book --pick-keep K   every pick's stressed Monte Carlo keeps K of each
           sleeve's fit-window mean R (and each symbol a dud in half of 10
           draws); recorded in the seal with the pool.
  logs --seal PATH     this cache logs only that seal's members (marker
           seal_pool.json); with T5_CS_TEST_HI=2026-11-21 in its own cache the
           members are relogged to the data end.
  test --window LO,HI  the seal on [LO, HI) only (one look per window,
           test_<id>_<LO>_<HI>.json) + realised P&L, weeks and every server day
           of the window as a real-history High Stakes start.
  canon --seal ID --as-is   CANON.json from the seal, its test and (when present)
           its forward test, as is; the previous CANON.json is backed up first.

SMALL CANON (user 2026-11-22, "make it smaller without sacrificing pass rate and
median days"), behind switches (unset = everything above, unchanged):
  T5_CS_METHOD=A,B  the membership methods (default greedy-ladder). New: eb
           (`eb_orders`): per dial, the rows that fit ranked by empirical-Bayes
           posterior mean R per trade, prior variance tau2 = covariance of mean
           R across the fit window's two halves (only the persistent edge),
           then greedy's 0.9 correlation skip, to max(SIZES). Ban-layer book
           is slot-bound: per-trade edge decides what fills the slots.
  T5_CS_CV=1      the cross-check folds (fit 2024 / score 2025 and back).
  T5_CS_FINAL=M   the final method, named before any 2026 look; the CV is
           then reported, not used to choose (seal: final_method_rule).
  book --floor-rule TEXT   the seal's floor_rule text.
  T5_CS_FWD_CACHE  the forward test's cache for `canon --as-is`
           (default .twohost/t5cs_fwd/cache).
  twohost now forwards T5_* to the Mac (start_mac and twohost_run.sh).

EVERYTHING IS THE FUNDEDNEXT MODULE'S unless listed here (its docstring holds
the full method: logs, the 8 membership states live/sharpe/greedy/tail x
ladder/flat, the cross-check inside 2024-25 that picks the method, the pick
rule, the fast replay, one 2026 look per seal). What changed:

  pool     every cell of the eight The5ers folders
           new_sandbox/results/the5ers/<broker-stop|non-broker-stop>/
           <broker-signal|vendor-signal>/<wf|ss>/the5ers/ (old-sandbox replays,
           cfd_strategies, strategies_2, tradebydata), keyed
           `<file>@<stop>/<signal>/<proto>`, params "S" (ss) or the LAST fold
           ("D", fit on 2020-2025; wf). No leverage folder exists: ladder k =
           the highest whole k <= 5 whose fit-window closed dd <= 10% (floor 1),
           on the fit year in a fold and on 2024-25 for the full book.
           The ss pool was filtered and the wf pool screened on 2026, so 2026
           is NOT CLEAN (as FundedNext's).
  logs     The5ers, $5,000, live rules (`cfd_engine.WF_ENV`), 2024-01-01 ..
           TEST_HI = 2026-10-13 (user 2026-11-20: "cut 10-13", FundedNext's
           cut; the The5ers minute tables were imported to 2026-11-20 first);
           CFD_BROKER_STOPS / CFD_BROKER_SIGNALS from the source folder,
           CFD_STRATEGIES from the cell. THE NEWS RULE at log time, from Forex
           Factory history (data/ff_calendar, `the5ers_rules.load_news`): an
           entry executing within +-120 s of a related red folder is refused
           (the trade is dropped); an exit executing in a window is deferred to
           the window's end + 5 s and re-priced off The5ers' own minute opens.
           FAITHFUL CHECK (engine stats before the news rule): ss cells'
           2024-2025 (trades, return %) vs the file's in_sample "S"; wf cells'
           2024 and 2025 trade counts vs the file's in_sample "D" annual rows
           (fold D trades 2020-2025, so only counts compare).
  sizing   `_lots`: FundedNext's formula on $5,000 with The5ers' margin per
           symbol (`cfd_engine.margin_fraction`: FX 1:100, metals/indices 1:25,
           oil 1:5, crypto 1:2, or the 4x book ceiling, whichever is tighter)
           and the HARD 1% CAP on the final lot (a trade risks <= $50 at its
           stop; the minimum lot only when it risks <= 1.25x that). `_fits`:
           minimum lot <= 1.25x the (capped) ask (FundedNext 1.5x).
  ban      THE BAN LAYER of the old The5ers book (pre-registered 2026-11-08,
           sandbox/results/the5ers_book_prereg.md), inside every replay
           (`_comply`, timing only): no entry Friday 17:00 .. Sunday 17:00 NY,
           none in 16:45-18:15 NY (rollover), none within 60 s of the book's
           last entry (bulk), at most 5 open, one per instrument, none against
           an open position of its correlated group, at most 2 open per group.
  MC       The5ers High Stakes (`walk`, verbatim from the old module): step 1
           +10%, step 2 +5% (fresh $5,000), daily loss 5% under the HIGHER of
           balance and equity at the 00:00 server rollover, max loss 10% static,
           3 profitable days per step (min(midnight balance, equity) - previous
           midnight balance >= $25), pass needs balance AND equity at target,
           30 days without an entry = inactive. Loss limits on worst marks.
  baseline the old The5ers book (sandbox seal 7ccde3bb0852, 47 sleeves, traded
           at the user's dial 0.1) read from sandbox/results/the5ers_challenge_
           final.json (no replay: its in-sample dial-grid row and its 2026
           tables); the pick floor = that in-sample sym-alive-50% pass, or `--floor`.
  canon    writes new_sandbox/results/the5ers/CANON.json from a tested seal.

Caches: T5_CS_CACHE (default %TEMP%/t5_combined_strategies); with TWOHOST_RUN
it must be repo-relative (default `.twohost/<run>/cache`). Two hosts:

    TWOHOST_RUN=t5cs_logs TWOHOST_MAC=... TWOHOST_PUSH="new_sandbox/results/the5ers data/ff_calendar" \\
    bash new_sandbox/twohost_run.sh t5cs_logs <pc workers> <mac workers> new_sandbox.the5ers_combined_strategies logs
    TWOHOST_RUN=t5cs_book TWOHOST_MAC=... T5_CS_CACHE=.twohost/t5cs_logs/cache \\
    py -m new_sandbox.the5ers_combined_strategies book --workers N   # PC only; starts the Mac's side

Tables: pass %, max-loss fail %, daily fail %, inactive %, median days, p90
days, expected days with retries, deepest $ p50 / p95 on passing paths.
"""
from __future__ import annotations

import argparse
import bisect
import fnmatch
import glob
import hashlib
import json
import math
import multiprocessing
import os
import pickle
import random
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if __name__ in ("__main__", "__mp_main__"):
    sys.modules.setdefault("new_sandbox.the5ers_combined_strategies", sys.modules[__name__])

# fundednext_combined binds its broker at import: The5ers ($5,000). Helpers only;
# its CACHE / POOL globals and its FundedNext Monte Carlo are never used here.
if os.environ.get("FN_NS_BROKER", "the5ers") != "the5ers":
    raise SystemExit("FN_NS_BROKER must be unset or the5ers for this module")
os.environ["FN_NS_BROKER"] = "the5ers"
from new_sandbox import fundednext_combined as fc  # noqa: E402
from new_sandbox import twohost  # noqa: E402

if fc.BROKER != "the5ers" or fc.ACCOUNT != 5_000.0:
    raise SystemExit("fundednext_combined was imported for FundedNext earlier in this process")

from new_sandbox.fundednext_combined import (  # noqa: E402,F401
    ACCOUNT, DAY, GATE_LIFT, GATE_RHO, LEV_CAP, PASS_TOLERANCE, RISKS,
    SERVER_OFFSET, SIZES, _shift_hours, _stamp, daily_multipliers,
    down_rho, loss_lift, minlot_usd, server_day)

RESULTS = os.path.join(ROOT, "new_sandbox", "results", "the5ers")
#: the pool: <stop>/<signal>/<proto>/the5ers under RESULTS (eight folders)
SOURCE_POOLS = tuple(f"{st}/{sg}/{pr}" for st in ("non-broker-stop", "broker-stop")
                     for sg in ("vendor-signal", "broker-signal") for pr in ("wf", "ss"))
CANON_PATH = os.path.join(RESULTS, "CANON.json")
#: THE POOL THE BOOK READS, built by `combine` exactly as FundedNext's two pools
#: (user 2026-11-17: "for the filtered fundednext and if it has the same in wf or
#: ss or broker stop or non broker stop, use the best one"): one copy per cell
#: over the eight folders, the copy with the highest 2026 return (tie: lower dd).
COMB_FOLDER, LEV_FOLDER = "the5ers_combined", "the5ers_combined_leverage"
POOL_1X = os.path.join(ROOT, "new_sandbox", "results", COMB_FOLDER)
POOL = os.path.join(ROOT, "new_sandbox", "results", LEV_FOLDER)
#: user 2026-11-20 "cut 10-13": the test window ends where FundedNext's does
#: T5_CS_TEST_HI moves the log end (its own T5_CS_CACHE; the forward relog); unset = 10-13
IS_LO, IS_HI, TEST_HI = "2024-01-01", "2026-01-01", os.environ.get("T5_CS_TEST_HI") or "2026-10-13"
#: T5_CS_POOL=all (2026-11-22): every copy of the eight folders as given, no `combine`
POOL_MODE = os.environ.get("T5_CS_POOL") or ""
ALL_RULE = ("POOL = every copy of the eight folders new_sandbox/results/the5ers/<stop>/<signal>/<wf|ss>/"
            "the5ers/ as given (key <file>@<stop>/<signal>/<proto>; params S for ss, the last wf fold D), "
            "k = highest whole k <= 5 whose 2024-2025 closed dd on the copy's logged trades is <= 10%, 1 "
            "when none; no `combine` (no best copy by 2026, no 2026 ranking).")
#: the yardstick: the old The5ers book (sandbox), traded at the user's dial 0.1
BASELINE_FILE = os.path.join(ROOT, "sandbox", "results", "the5ers_challenge_final.json")
EDGE_KEPT = (1.0, 0.75, 0.5, 0.25, 0.0)
MIN_IS_TRADES = 10
TABLE_SEED, STRESS_SEED = 2026, 7000
#: the live grid's dials plus 0.025 / 0.035 / 0.04 (as FundedNext's module)
RISKS_CS = tuple(sorted(set(RISKS) | {0.025, 0.035, 0.04}))
#: the four membership methods x two leverages (the states)
#: ALL_METHODS are FundedNext's eight; The5ers uses ONLY the FundedNext canon's
#: (user 2026-11-20: "i tested many thing before to pick fundednext canon, now i
#: want the the5ers to just follow the fundednext canon pick method"): greedy-
#: ladder on all of 2024-25, no cross-check, then the canon step (`canon`).
ALL_METHODS = tuple(f"{m}-{l}" for m in ("live", "sharpe", "greedy", "tail", "eb") for l in ("ladder", "flat"))
#: T5_CS_METHOD (2026-11-22): comma-separated methods, e.g. "greedy-ladder,eb-ladder"; unset = greedy-ladder
METHODS = tuple(x.strip() for x in (os.environ.get("T5_CS_METHOD") or "").split(",") if x.strip()) \
    or ("greedy-ladder",)
if any(m not in ALL_METHODS for m in METHODS):
    raise SystemExit(f"T5_CS_METHOD: {', '.join(m for m in METHODS if m not in ALL_METHODS)} not in {ALL_METHODS}")
#: T5_CS_FINAL (2026-11-22): the final method, pre-registered before any 2026 look (CV reported only)
FINAL_METHOD = os.environ.get("T5_CS_FINAL") or ""
if FINAL_METHOD and FINAL_METHOD not in METHODS:
    raise SystemExit(f"T5_CS_FINAL={FINAL_METHOD} is not in METHODS {METHODS}")
#: FundedNext's daily stop is kept in the code but OFF (as there)
STOPS = (None,)
VARIANTS = tuple((m, s) for m in METHODS for s in STOPS)
#: fit windows: two cross-check folds inside 2024-25, then the whole of it
WINDOWS = {"2024": ("2024-01-01", "2025-01-01"), "2025": ("2025-01-01", "2026-01-01"),
           "full": (IS_LO, IS_HI)}
#: one method -> no cross-check: states and grid on the full window only;
#: T5_CS_CV=1 (2026-11-22) turns the two folds on
CV_FOLDS = (("2024", "2025"), ("2025", "2024")) if os.environ.get("T5_CS_CV") == "1" else ()
BOOK_WINDOWS = ("full",) if not CV_FOLDS else tuple(WINDOWS)
LEV_TARGET_DD = 10.0
GREEDY_SHRINK, GREEDY_MAX_CORR = 0.5, 0.9
#: eb (2026-11-22): the floor of the persistent-edge prior variance
EB_TAU2_FLOOR = 1e-6
EB_RULE = (
    "EB ORDER (pre-registered 2026-11-22; user: make the canon smaller without sacrificing pass rate and "
    "median days): for each dial r, the candidates that fit r ranked by the empirical-Bayes posterior mean "
    "R per trade -- prior mean = the mean of every row's fit-window mean R, prior variance tau2 = the "
    "covariance across rows of the mean R in the fit window's two halves (2024 | 2025 on the full window; "
    "rows with >= 10 trades in each half; floor 1e-6), i.e. only the persistent part of the edge; each row "
    "shrunk by tau2 / (tau2 + var(R) / trades) -- walking down the ranking and skipping any row whose daily "
    "$ P&L correlates > 0.9 with a chosen one, up to max(SIZES). Why: the ban layer makes the book "
    "slot-bound, so per-trade edge, not the unconstrained portfolio Sharpe, decides what fills the slots. "
    "Grid, stressed Monte Carlo and pick rule unchanged.")

# --- sizing (The5ers) ---------------------------------------------------------
RISK_FRACTION = fc.RISK_FRACTION                # 1.5% x k x dial x vol throttle
MAX_TRADE_RISK = 0.01                           # hard cap: $50 a trade at its stop
OVERSHOOT_MAX = 1.25                            # minimum lot within 1.25x of the (capped) ask

# --- the ban layer (old The5ers book, pre-registered 2026-11-08) --------------
NEWS_GUARD_SECONDS = 120
NEWS_DEFER_SECONDS = 5
BULK_GAP_SECONDS = 60
MAX_OPEN = 5
CORRELATED = (
    {"us500": 1, "ustec": 1, "us30": 1, "us2000": 1},
    {"de40": 1, "fr40": 1, "stoxx50": 1, "uk100": 1},
    {"hk50": 1, "aus200": 1, "jp225": 1},
    {"xauusd": 1, "xagusd": 1, "xaueur": 1, "xptusd": 1},
    {"ukoil": 1, "usoil": 1},
    {"btc": 1, "ethusd": 1, "ltcusd": 1, "solusd": 1, "xrpusd": 1, "dogeusd": 1,
     "btceur": 1, "etheur": 1},
    {"eurusd": 1, "gbpusd": 1, "usdchf": -1},
    {"audusd": 1, "nzdusd": 1},
    {"usdjpy": 1, "eurjpy": 1, "gbpjpy": 1, "audjpy": 1, "nzdjpy": 1, "cadjpy": 1,
     "chfjpy": 1},
)
GROUP_MAX_SAME = 2
ROLLOVER_BLOCK = (16 * 60 + 45, 18 * 60 + 15)
NO_WEEKEND = True

# --- the challenge (The5ers High Stakes, sandbox/research/the5ers_rules.RULES) --
STEP_TARGETS = (0.10, 0.05)
DAILY_LOSS, MAX_LOSS = 0.05, 0.10
PROFITABLE_DAYS, PROFITABLE_DAY_MIN = 3, 0.005
INACTIVE_DAYS = 30
MC_BLOCK_DAYS, MC_MAX_DAYS = 10, 500
OUTCOMES = ("pass", "daily", "max", "inactive", "stuck")

LOG_RULE = (f"t5cs-logs-v1:{IS_LO}..{TEST_HI}:wf-env:news{NEWS_GUARD_SECONDS}+{NEWS_DEFER_SECONDS}"
            ":entries-refused:exits-deferred")
RULE_TEXT = (
    "The FundedNext module's rule (fundednext_combined_strategies RULE_TEXT) on The5ers: chosen on "
    "trades 2024-01-01..2026-01-01 only. CANDIDATES: every cell of the eight The5ers folders "
    "results/the5ers/<stop>/<signal>/<wf|ss>/the5ers (params S or the last wf fold), >= 10 trades in "
    "the fit window; ladder k = highest whole k <= 5 with fit-window closed dd <= 10%, floor 1; flat "
    "k = 1. METHODS live / sharpe / greedy / tail x ladder / flat as FundedNext's. Sizing: $5,000, "
    "The5ers margin per symbol, every trade capped at 1% risk ($50; minimum lot only within 1.25x); "
    "minimum lot <= 1.25x the ask. Ban layer in every replay: no weekend entries, none 16:45-18:15 "
    "NY, 60 s between entries, <= 5 open, one per instrument, no opposed position in a correlated "
    "group, <= 2 per group; news: entries refused / exits deferred +-120 s of related red folders. "
    "Monte Carlo: The5ers High Stakes (10% then 5%, daily 5% under max(balance, equity) at the "
    "rollover, 10% static, 3 profitable days >= 0.5%, 30 d inactivity), STRESSED (each symbol a dud "
    "in half of 10 draws), n in SIZES x risk in RISKS + {0.025, 0.035, 0.04}. PICK RULE: stressed "
    "pass >= the floor (the old The5ers book's in-sample sym-alive-50% pass, or the user's --floor) "
    "-> fewest stressed median days -> fewest expected days -> higher pass -> more members. METHOD "
    "CHOICE: fit 2024 / score 2025 and fit 2025 / score 2024; CV score = mean out-year edge-50% "
    "expected days, ties -> higher out-year 50% pass. FINAL: the CV-best method on all of 2024-25.")


def _cache_dir():
    path = os.environ.get("T5_CS_CACHE")
    if twohost.enabled():
        path = path or os.path.join(".twohost", twohost.RUN, "cache")
        if os.path.isabs(path) and os.path.relpath(path, ROOT).startswith(".."):
            raise SystemExit("with TWOHOST_RUN, T5_CS_CACHE must be repo-relative")
    path = path or os.path.join(tempfile.gettempdir(), "t5_combined_strategies")
    return path if os.path.isabs(path) else os.path.join(ROOT, path)


CACHE = _cache_dir()
GROUPS = os.path.join(CACHE, "groups")


def _label(ts):
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# =========================================================================== #
# the pool
# =========================================================================== #

def _read(source):
    """{file: (cell json, protocol, params)} of one The5ers folder (`source` =
    "<stop>/<signal>/<proto>"); 2024-2025 fields only are used."""
    out = {}
    folder = os.path.join(RESULTS, *source.split("/"), "the5ers")
    for path in sorted(glob.glob(os.path.join(folder, "*.json"))):
        if os.path.basename(path) in ("SURVIVORS.json", "SUMMARY.json", "FILTERED.json", "CANON.json"):
            continue
        with open(path, encoding="utf-8") as handle:
            c = json.load(handle)
        if "symbol" not in c or not c.get("params"):
            continue
        protocol = source.split("/")[2]
        fold = "S" if protocol == "ss" else list(c["params"])[-1]
        if fold not in c["params"] or fold not in (c.get("in_sample") or {}):
            continue
        out[os.path.basename(path)] = (c, protocol, fold)
    return out


def _expect(c, fold):
    """What the log's own 2024-2025 backtest must reproduce from the file."""
    ins = c["in_sample"][fold]
    if fold == "S":
        return {"kind": "ss", "is": (ins.get("trades"), ins.get("return_pct"))}
    annual = ins.get("annual") or {}
    return {"kind": "wf", "years": {y: (annual.get(y) or {}).get("trades") for y in ("2024", "2025")}}


def _log_row(c, name, source, protocol, fold):
    stop, signal, _ = source.split("/")
    return {"file": name, "source_pool": source, "stop": stop, "signal": signal,
            "protocol": protocol, "fold": fold, "package": c.get("package") or "cfd_strategies",
            "symbol": c["symbol"], "family": c["family"], "bar": int(c["bar_minutes"]),
            "window": c["window"], "params": c["params"][fold], "tag": ""}


def all_copies():
    """(log rows, copies), both keyed `<file>@<stop>/<signal>/<proto>`: every copy
    of every cell in the eight folders, one log each (`logs` logs them all;
    `combine` chooses among them)."""
    rows, cands = {}, {}
    for source in SOURCE_POOLS:
        for name, (c, protocol, fold) in _read(source).items():
            key = f"{name}@{source}"
            rows[key] = _log_row(c, name, source, protocol, fold)
            cands[key] = {"log": key, "file": name, "folder": source.split("/")[2],
                          "source_pool": source, "k": 1.0, "bar": int(c["bar_minutes"]),
                          "expect": _expect(c, fold)}
    return rows, cands


def pool():
    """(log rows, candidates). Log rows: every copy (`all_copies`, so the logged
    groups stay current). CANDIDATES, as FundedNext's: every file of
    the5ers_combined/ at k = 1 and every file of the5ers_combined_leverage/ at its
    ladder k, keyed `<file>@<folder>`, each pointing at its source copy's log.
    Before `combine` has run, the candidates are the copies themselves."""
    rows, copies = all_copies()
    if POOL_MODE == "all":
        return rows, copies          # every copy; k set from its logs in `load_compact`
    if not (os.path.isdir(POOL_1X) and os.path.isdir(POOL)):
        return rows, copies
    cands = {}
    for folder, path in ((COMB_FOLDER, POOL_1X), (LEV_FOLDER, POOL)):
        for p in sorted(glob.glob(os.path.join(path, "*.json"))):
            with open(p, encoding="utf-8") as handle:
                c = json.load(handle)
            log = f"{os.path.basename(p)}@{c['source_pool']}"
            if log not in copies:
                raise SystemExit(f"{folder}/{os.path.basename(p)}: no copy {log}; rerun `combine`")
            k = float((c.get("leverage") or {}).get("k") or 1.0) if folder == LEV_FOLDER else 1.0
            cands[f"{os.path.basename(p)}@{folder}"] = {**copies[log], "folder": folder, "k": k}
    return rows, cands


def _copy_k(trades, spec, vol):
    """FundedNext's leverage folder rule (`_lev` of its ladder): the highest whole
    k <= LEV_CAP whose 2024-2025 closed drawdown at k is <= LEV_TARGET_DD, 1 when
    none is (ladder_max_k 0 -> 1)."""
    best = 0
    for k in range(1, int(LEV_CAP) + 1):
        if _closed(_pnl(trades, spec, vol, float(k), 1.0))[1] <= LEV_TARGET_DD:
            best = k
    return best


def combine():
    """Write new_sandbox/results/the5ers_combined/ and the5ers_combined_leverage/
    (FundedNext's pools): per cell (file name) over the eight folders, the copy
    with the highest 2026 return, ties -> lower 2026 drawdown. 1x: the file's own
    2026 out-of-sample return (as FundedNext's). Leverage: k = `_copy_k` on the
    copy's logged 2024-2025 trades, ranked by its 2026 return at k on the logged
    2026 trades (2026-01-01 .. TEST_HI). Every file gets `source_pool`; a
    leverage file `leverage` (k, ladder_max_k and the k / 1x figures)."""
    rows, copies = all_copies()
    cells, vols, _, _ = load_compact(("IS", "T26"), only=set(copies), cands=copies)
    if len(cells) < len(copies):
        raise SystemExit(f"{len(copies) - len(cells)} copies have no logs; run `logs` first")
    lo26, hi26 = _stamp(IS_HI), _stamp(TEST_HI)
    by_name = {}
    for key, cp in copies.items():
        name, source = key.split("@", 1)
        with open(os.path.join(RESULTS, *source.split("/"), "the5ers", name), encoding="utf-8") as handle:
            cell = json.load(handle)
        fold = rows[key]["fold"]
        oos = cell["out_of_sample"][fold]
        c = cells[key]
        vol = vols.get(c["symbol"], {})
        A = c["T26"]
        t26 = [{"entry_ts": int(e), "exit_ts": int(x), "points": float(p), "distance": float(d), "entry": float(en)}
               for e, x, p, d, en in zip(A["E"], A["X"], A["pts"], A["dist"], A["entry"]) if lo26 <= e < hi26]
        top = _copy_k(c["IS"], c["spec"], vol)
        k = float(min(LEV_CAP, top)) if top >= 1 else 1.0
        is1, isk = _closed(_pnl(c["IS"], c["spec"], vol, 1.0, 1.0)), _closed(_pnl(c["IS"], c["spec"], vol, k, 1.0))
        r1, rk = _closed(_pnl(t26, c["spec"], vol, 1.0, 1.0)), _closed(_pnl(t26, c["spec"], vol, k, 1.0))
        lev = {"k": k, "ladder_max_k": top, "target_dd_pct": LEV_TARGET_DD,
               "is_dd_at_k1": round(is1[1], 2),
               "2024-2025": {"return_pct": round(isk[0], 2), "max_dd_pct": round(isk[1], 2)},
               "2026": {"return_pct": round(rk[0], 2), "max_dd_pct": round(rk[1], 2), "to": TEST_HI},
               "1x_2026": {"return_pct": round(r1[0], 2), "max_dd_pct": round(r1[1], 2), "to": TEST_HI},
               "rule": "ladder k: highest whole k <= 5 with 2024-2025 closed dd <= 10% on the logged "
                       "trades ($5,000, The5ers sizing at dial 1), 1 when none"}
        by_name.setdefault(name, []).append({
            "source": source, "cell": cell, "lev": lev,
            "rank1": (oos.get("return_pct", float("-inf")), -oos.get("max_dd_pct", 0.0)),
            "rankk": (rk[0], -rk[1])})
    for folder, path, rank in ((COMB_FOLDER, POOL_1X, "rank1"), (LEV_FOLDER, POOL, "rankk")):
        if os.path.isdir(path):
            for p in glob.glob(os.path.join(path, "*.json")):
                os.remove(p)
        os.makedirs(path, exist_ok=True)
        counts = {}
        for name, opts in sorted(by_name.items()):
            best = max(opts, key=lambda o: (o[rank], o["source"]))
            out = dict(best["cell"], source_pool=best["source"])
            if folder == LEV_FOLDER:
                out["leverage"] = best["lev"]
            with open(os.path.join(path, name), "w", encoding="utf-8") as handle:
                json.dump(out, handle, indent=2, sort_keys=True)
            counts[best["source"]] = counts.get(best["source"], 0) + 1
        print(f"{folder}: {len(by_name)} cells from {len(copies)} copies")
        for src, n in sorted(counts.items()):
            print(f"  {src:34} {n}")
    ks = [max(o["lev"]["k"] for o in opts) for opts in by_name.values()]
    print(f"leverage k: " + ", ".join(f"{k:g}x {ks.count(k)}" for k in sorted(set(ks))))


def pool_rows():
    return pool()[0]


#: `logs --seal PATH` writes this marker: the pool of this cache = that seal's members
SEAL_POOL_MARK = os.path.join(CACHE, "seal_pool.json")
_pool_full = pool


def _pool_of_seal():
    with open(SEAL_POOL_MARK, encoding="utf-8") as handle:
        mark = json.load(handle)
    rows, cands = _pool_full()
    keys = set(mark["keys"])
    missing = keys - set(cands)
    assert not missing, f"seal members not in the pool: {sorted(missing)[:5]}"
    cands = {k: c for k, c in cands.items() if k in keys}
    logs_ = {c["log"] for c in cands.values()}
    return {k: r for k, r in rows.items() if k in logs_}, cands


if os.path.exists(SEAL_POOL_MARK):
    pool = _pool_of_seal          # noqa: F811


def seal_pool(path):
    """`logs --seal PATH`: this cache logs only the groups of that seal's members
    (marker + the seal copied in as seal_<id>.json and seal.json; baseline.json
    copied from the seal's folder when this cache has none)."""
    import shutil
    path = path if os.path.isabs(path) else os.path.join(ROOT, path)
    with open(path, encoding="utf-8") as handle:
        seal = json.load(handle)
    os.makedirs(CACHE, exist_ok=True)
    keys = sorted(m["key"] for m in seal["members"])
    with open(SEAL_POOL_MARK, "w", encoding="utf-8") as handle:
        json.dump({"seal": seal["id"], "source": path, "keys": keys}, handle, indent=1)
    for name in (f"seal_{seal['id']}.json", "seal.json"):
        if os.path.abspath(os.path.join(CACHE, name)) != os.path.abspath(path):
            shutil.copyfile(path, os.path.join(CACHE, name))
    base = os.path.join(os.path.dirname(path), "baseline.json")
    if not os.path.exists(os.path.join(CACHE, "baseline.json")) and os.path.exists(base):
        shutil.copyfile(base, os.path.join(CACHE, "baseline.json"))
    globals()["pool"] = _pool_of_seal
    print(f"logs restricted to seal {seal['id']}: {len(keys)} members (marker {SEAL_POOL_MARK})", flush=True)


#: T5_CS_POOL=all: the earlier logs of the same copies, reused group by group (read / copy only)
SEED = os.environ.get("T5_CS_SEED") or os.path.join(ROOT, ".twohost", "t5cs_logs", "cache")


def seed_groups(gs, rows):
    """Copy every group logged in SEED from exactly these cells (its sidecar ==
    this group's sidecar: same rows, params, log rule and news history)."""
    import shutil
    os.makedirs(GROUPS, exist_ok=True)
    cur = re = 0
    for g, keys in gs.items():
        if _is_current(g, keys, rows):
            cur += 1
            continue
        src = os.path.join(SEED, "groups", _group_name(g))
        try:
            with open(src + ".cells", encoding="utf-8") as handle:
                same = handle.read() == _sidecar(keys, rows)
        except OSError:
            same = False
        if same and os.path.exists(src + ".pkl"):
            dst = _group_path(g)
            shutil.copyfile(src + ".pkl", dst + ".tmp")
            os.replace(dst + ".tmp", dst)
            shutil.copyfile(src + ".cells", dst[:-4] + ".cells")
            re += 1
    print(f"seed from {SEED}: {len(gs)} groups ({sum(len(k) for k in gs.values())} copies); {cur} already "
          f"current here; {re} copied; {len(gs) - cur - re} to log", flush=True)
    return re


def _group_key(row):
    """(stop, package, symbol, bar, window, signal, tag)."""
    return (row["stop"], row["package"], row["symbol"], row["bar"], row["window"],
            row.get("signal") or "vendor-signal", row.get("tag") or "")


def _group_name(g):
    return f"{g[0]}__{g[5]}__{g[1]}__{g[2]}_{g[3]}_{g[4]}"


def _group_path(g):
    return os.path.join(GROUPS, _group_name(g) + ".pkl")


def _sidecar(keys, rows):
    return "\n".join([LOG_RULE, _news_tag()] + [f"{k}|{rows[k]['source_pool']}|{rows[k]['protocol']}|"
                                   f"{json.dumps(rows[k]['params'], sort_keys=True)}"
                                   for k in sorted(keys)])


def _is_current(g, keys, rows):
    """A group file is reused only if it was logged from exactly these cells."""
    try:
        with open(_group_path(g)[:-4] + ".cells", encoding="utf-8") as handle:
            return os.path.exists(_group_path(g)) and handle.read() == _sidecar(keys, rows)
    except OSError:
        return False


def groups(rows, only=None):
    out = {}
    for k, r in rows.items():
        out.setdefault(_group_key(r), []).append(k)
    if only:                                   # comma-separated globs on group or file names
        pats = only.split(",")
        out = {g: ks for g, ks in out.items()
               if any(fnmatch.fnmatch(_group_name(g), p) or any(fnmatch.fnmatch(k.split("@")[0], p) for k in ks)
                      for p in pats)}
    return out


# =========================================================================== #
# logs
# =========================================================================== #

def _peak_rss_mb():
    try:
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes

            class Counters(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                            ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t)] + [
                    (n, ctypes.c_size_t) for n in ("a", "b", "c", "d", "e", "f")]
            psapi, k32 = ctypes.WinDLL("psapi"), ctypes.WinDLL("kernel32")
            k32.GetCurrentProcess.restype = wintypes.HANDLE
            psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
            c = Counters()
            c.cb = ctypes.sizeof(Counters)
            psapi.GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(c), c.cb)
            return round(c.PeakWorkingSetSize / 2 ** 20)
        import resource
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return round(peak / 2 ** 20 if sys.platform == "darwin" else peak / 1024)
    except Exception:                          # noqa: BLE001
        return None


_NEWS = {}


def _news_events(symbol):
    """Related red-folder stamps (New York wall clock, sorted) for `symbol`."""
    if "all" not in _NEWS:
        from sandbox.research import the5ers_rules as rules  # stdlib only
        _NEWS["all"] = rules.load_news()
        _NEWS["rules"] = rules
    legs = set(_NEWS["rules"].related_currencies(symbol))
    return sorted({t for t, c in _NEWS["all"] if c in legs})


def _news_tag():
    if "all" not in _NEWS:
        _news_events("eurusd")
    return hashlib.sha1(repr(_NEWS["all"]).encode()).hexdigest()[:8] if _NEWS["all"] else "none"


def _defer(at, events):
    """(hit, when): an order executing at NY `at` inside a +-guard window of a
    related event, and when it may execute instead (chained windows push on)."""
    hit = False
    while True:
        i = bisect.bisect_left(events, at - NEWS_GUARD_SECONDS)
        if i >= len(events) or events[i] > at + NEWS_GUARD_SECONDS:
            return hit, at
        hit = True
        j = bisect.bisect_right(events, at + NEWS_GUARD_SECONDS) - 1
        at = events[j] + NEWS_GUARD_SECONDS + NEWS_DEFER_SECONDS


def _news_guard(e, symbol, bar, window, trades):
    """THE NEWS RULE on one cell's trades (engine stamps): an entry executing
    (bar stamp + feed lag + queue, real New York) inside a window is refused --
    the trade is dropped; an exit executing (exit bar + one bar + lag + queue)
    inside one is deferred to the window's end + 5 s and re-priced by The5ers'
    minute opens at the two instants (points += side x (later - planned)).
    Returns (trades, counts)."""
    events = _news_events(symbol)
    out = {"events": len(events), "entries_refused": 0, "exits_deferred": 0, "exits_unpriced": 0}
    if not events:
        return trades, out
    shift = _shift_hours(symbol, window) * 3600
    lag = e.feed_lag_seconds(symbol) + e.BRIDGE_QUEUE_SECONDS
    lx = e.fill_model()
    stamps, opens, _ = lx._minutes(symbol)
    stamps, opens = np.asarray(stamps), np.asarray(opens, float)

    def price_at(t):
        i = int(np.searchsorted(stamps, t, side="right")) - 1
        return float(opens[i]) if i >= 0 and t - stamps[i] < 60 and opens[i] > 0 else None

    kept = []
    for t in trades:
        if _defer(t["entry_ts"] - shift + lag, events)[0]:
            out["entries_refused"] += 1
            continue
        at = t["exit_ts"] - shift + bar * 60 + lag
        hit, later = _defer(at, events)
        if hit:
            a, b = price_at(at), price_at(later)
            if a and b:
                t = dict(t, points=t["points"] + t["side"] * (b - a))
                out["exits_deferred"] += 1
            else:
                out["exits_unpriced"] += 1
        kept.append(t)
    lx.release_minutes()
    return kept, out


def _log_child(name):
    """One group, in an interpreter whose CFD_* env is the group's."""
    t0 = time.time()
    rows = pool_rows()
    g, keys = next((g, ks) for g, ks in groups(rows).items() if _group_name(g) == name)
    stop, package, symbol, bar, window = g[:5]
    import new_sandbox.cfd_engine as e
    assert e.STRATEGIES == package and e.BROKER_STOPS == (stop == "broker-stop"), (e.STRATEGIES, stop)
    assert e.IS_END == _stamp(IS_HI) and e.OOS_END == _stamp(TEST_HI), (e.IS_END, e.OOS_END)
    os.environ["EXNESS_WINDOW"] = window
    e.tf.BAR_MINUTES = bar
    e.resolve(symbol, window=window)
    e.prewarm(symbol, "validate", bar)
    bars, ctx = e.context(symbol, "validate", bar, {rows[k]["family"] for k in keys})
    ts, spec, lo = ctx["ts"], ctx["cfg"], _stamp(IS_LO)
    closes = {}
    for b in bars:
        if b[e.TS] < e.OOS_END:
            closes[b[e.TS] // DAY] = (b[e.TS], b[e.C])
    out = {"group": g, "spec": {**{k: spec[k] for k in ("multiplier", "contract_size", "fx_to_usd",
                                                       "volume_min", "volume_step", "volume_max")},
                                "margin_fraction": e.margin_fraction(spec.get("asset_class", "other"), symbol)},
           "closes": {d: c for d, (_, c) in closes.items()},
           "days": sorted({server_day(t) for t, _ in closes.values()}),
           "last_ts": max(t for t, _ in closes.values()), "shift": _shift_hours(symbol, window),
           "cells": {}, "news": {}}
    for k in sorted(keys):
        r = rows[k]
        params = e.rehydrate(r["params"])
        is_stat = e.backtest(r["family"], bars, ctx, params, lo=lo, hi=e.IS_END)
        stat = e.backtest(r["family"], bars, ctx, params, lo=lo, hi=e.OOS_END, include_trades=True)
        trades = []
        for t in stat.pop("trade_log"):
            i = bisect.bisect_left(ts, t["entry_ts"])
            j = bisect.bisect_left(ts, t["exit_ts"])
            side, entry = t["side"], t["entry"]
            marks = []
            for x in range(i, max(i + 1, j)):
                b = bars[x]
                worst = (b[e.L] - entry) if side == 1 else (entry - b[e.H])
                marks.append((b[e.TS], worst, side * (b[e.C] - entry)))
            trades.append({"entry_ts": t["entry_ts"], "exit_ts": t["exit_ts"], "side": side,
                           "entry": entry, "points": t["points"], "distance": t["distance"],
                           "marks": marks})
        trades, out["news"][k] = _news_guard(e, symbol, bar, window, trades)
        annual = is_stat.get("annual") or {}
        out["cells"][k] = {"trades": trades, "is": (is_stat.get("trades"), is_stat.get("return_pct")),
                           "years": {y: (annual.get(y) or {}).get("trades") for y in ("2024", "2025")}}
    out["meta"] = {"secs": round(time.time() - t0, 1), "peak_rss_mb": _peak_rss_mb(),
                   "cells": len(keys), "bars": len(bars)}
    os.makedirs(GROUPS, exist_ok=True)
    path = _group_path(g)
    with open(path + ".tmp", "wb") as handle:
        pickle.dump(out, handle, protocol=5)
    os.replace(path + ".tmp", path)
    with open(path[:-4] + ".cells", "w", encoding="utf-8") as handle:
        handle.write(_sidecar(keys, rows))


def _child_env(g):
    stop, package, symbol, bar, window = g[:5]
    # cfd_context binds the broker and makes its output folder at import: point
    # both away from the repo before the parent reads WF_ENV
    os.environ.setdefault("CFD_BROKER", "the5ers")
    os.environ.setdefault("CFD_RESULTS_DIR", CACHE)
    from new_sandbox.cfd_engine import WF_ENV
    env = dict(os.environ)
    for key in ("CFD_BROKER_SIGNALS", "CFD_WARMUP_FROM", "CFD_PROTOCOL", "CFD_SEARCH_DIR"):
        env.pop(key, None)
    for key, value in WF_ENV.items():
        env.setdefault(key, value)
    env.update(CFD_BROKER="the5ers", CFD_SPLIT="2024-2025", CFD_OOS_END=TEST_HI,
               CFD_BALANCE=str(int(ACCOUNT)), CFD_BROKER_STOPS="1" if stop == "broker-stop" else "0",
               CFD_STRATEGIES=package, EXNESS_WINDOW=window, PYTHONIOENCODING="utf-8",
               CFD_RESULTS_DIR=CACHE, T5_CS_CACHE=CACHE, FN_NS_BROKER="the5ers")
    if g[5] == "broker-signal":
        env["CFD_BROKER_SIGNALS"] = "1"          # signals and fills on The5ers' own bars
    return env


def _run_group(job):
    g, sig = job
    unit = twohost.unit_id("t5cs_log", _group_name(g), sig)
    if twohost.enabled() and not twohost.claim(unit):
        return g, None, ""
    done = subprocess.run([sys.executable, "-m", "new_sandbox.the5ers_combined_strategies",
                           "_log", _group_name(g)], cwd=ROOT, env=_child_env(g),
                          capture_output=True, text=True)
    if twohost.enabled():
        twohost.finish(unit, None) if done.returncode == 0 else twohost.release(unit)
    return g, done.returncode, (done.stderr or "")[-800:]


def _pull_mac(gs, rows):
    """Lead: fetch every group the Mac has logged that is not current here -- the
    pickle missing OR its sidecar missing / different (2026-11-18: an older local
    pickle whose cell list changed was never replaced, and the lead waited
    forever). The Mac's sidecar is fetched first and only a pair whose sidecar
    matches the current cell list is installed: pickle first, sidecar last, so a
    half-installed pair never reads as current. Chunked, failures printed."""
    want = {_group_name(g): _sidecar(ks, rows) for g, ks in gs.items() if not _is_current(g, ks, rows)}
    if not want:
        return
    rel = os.path.relpath(GROUPS, ROOT).replace(os.sep, "/")
    inc = os.path.join(GROUPS, "_incoming")
    os.makedirs(inc, exist_ok=True)
    try:
        twohost.fetch(rel, inc, [[n + ".cells"] for n in want])
        ready = []
        for n, text in want.items():
            try:
                with open(os.path.join(inc, n + ".cells"), encoding="utf-8") as handle:
                    if handle.read() == text:
                        ready.append(n)
            except OSError:
                pass
        twohost.fetch(rel, inc, [[n + ".pkl"] for n in ready])
        for n in ready:
            if os.path.exists(os.path.join(inc, n + ".pkl")):
                os.replace(os.path.join(inc, n + ".pkl"), os.path.join(GROUPS, n + ".pkl"))
                os.replace(os.path.join(inc, n + ".cells"), os.path.join(GROUPS, n + ".cells"))
    finally:
        for name in os.listdir(inc):
            os.remove(os.path.join(inc, name))
        os.rmdir(inc)


def logs(workers, only=None, seed_only=False, seal=None):
    if seal:
        seal_pool(seal)
    os.makedirs(GROUPS, exist_ok=True)
    rows = pool_rows()
    gs = groups(rows, only)
    if POOL_MODE == "all" and not twohost.IS_MAC:
        seed_groups(gs, rows)
        if seed_only:
            return
    sig = {g: hashlib.md5(_sidecar(ks, rows).encode()).hexdigest()[:12] for g, ks in gs.items()}

    def left():
        return [g for g in sorted(gs) if not _is_current(g, gs[g], rows)]
    todo = left()
    print(f"{sum(len(v) for v in gs.values())} cells in {len(gs)} groups; {len(todo)} to log; "
          f"cache {CACHE}", flush=True)
    t0, n, failed = time.time(), 0, {}
    while todo:
        # 1m groups on the PC only (user: no 1m on the Mac; it crashed under load)
        jobs = [(g, sig[g]) for g in (todo[::-1] if twohost.IS_MAC else todo)
                if not (twohost.IS_MAC and g[3] == 1)]
        with multiprocessing.Pool(max(1, workers)) as pool:
            for g, code, err in pool.imap_unordered(_run_group, jobs):
                if code is None:
                    continue          # the other host's
                n += 1
                failed[g] = failed.get(g, 0) + (1 if code else 0)
                print(f"  [{n}] {_group_name(g)} exit {code}" + (f"\n{err}" if code else ""), flush=True)
        if not twohost.enabled() or twohost.IS_MAC:
            break
        _pull_mac(gs, rows)
        todo = [g for g in left() if failed.get(g, 0) < 2]
        if todo:
            print(f"logs: waiting for {len(todo)} groups held by the Mac", flush=True)
            time.sleep(20)
    if twohost.IS_MAC:
        print("twohost: Mac side finished", flush=True)
        return
    missing = left()
    if missing:
        print(f"logs: {len(missing)} groups NOT logged: {[_group_name(g) for g in missing]}")
    print(f"logs done in {(time.time() - t0) / 60:.1f} min", flush=True)
    faithful(rows, gs)


def faithful(rows, gs, cands=None):
    """Each logged candidate's own engine backtest (before the news rule) vs its
    file: ss cells (trades, return %) 2024-2025 vs in_sample "S"; wf cells the
    2024 and 2025 trade counts vs in_sample "D" annual. Also the news counts."""
    cands = cands if cands is not None else all_copies()[1]
    got, timing, news = {}, [], {"entries_refused": 0, "exits_deferred": 0, "exits_unpriced": 0}
    for g, keys in sorted(gs.items()):
        if not _is_current(g, keys, rows):
            continue
        with open(_group_path(g), "rb") as handle:
            pk = pickle.load(handle)
        timing.append((g, pk.get("meta") or {}))
        got.update(pk["cells"])
        for v in (pk.get("news") or {}).values():
            for k in news:
                news[k] += v.get(k, 0)
    n = {f: {"cells": 0, "match": 0} for f in ("ss", "wf")}
    bad = []
    for key, c in sorted(cands.items()):
        if c["log"] not in got:
            continue
        mine, ex = got[c["log"]], c["expect"]
        if ex["kind"] == "ss":
            ok = tuple(mine["is"]) == tuple(ex["is"])
            want, have = ex["is"], tuple(mine["is"])
        else:
            ok = all(mine["years"].get(y) == ex["years"].get(y) for y in ("2024", "2025"))
            want, have = ex["years"], mine["years"]
        n[ex["kind"]]["cells"] += 1
        n[ex["kind"]]["match"] += ok
        if not ok:
            bad.append((key, "log", have, "file", want))
    print("\nFAITHFUL (engine 2024-2025 vs the cell file; ss: trades + return %, wf: 2024/2025 trade counts):")
    for f, row in n.items():
        print(f"  {f}: {row['cells']} logged cells, {row['match']} match")
    print(f"  news rule: {news['entries_refused']} entries refused, {news['exits_deferred']} exits deferred, "
          f"{news['exits_unpriced']} unpriced")
    for item in bad[:60]:
        print("  MISMATCH", *item)
    if len(bad) > 60:
        print(f"  ... {len(bad) - 60} more")
    for g, m in timing[:30]:
        print(f"  {_group_name(g)}: {m.get('cells')} cells, {m.get('bars')} bars, {m.get('secs')} s, "
              f"peak RSS {m.get('peak_rss_mb')} MB")
    return n, bad


def _rss_mb():
    """This process's working set now (MB)."""
    try:
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes

            class Counters(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                            ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t)] + [
                    (n, ctypes.c_size_t) for n in ("a", "b", "c", "d", "e", "f")]
            psapi, k32 = ctypes.WinDLL("psapi"), ctypes.WinDLL("kernel32")
            k32.GetCurrentProcess.restype = wintypes.HANDLE
            psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
            c = Counters()
            c.cb = ctypes.sizeof(Counters)
            psapi.GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(c), c.cb)
            return round(c.WorkingSetSize / 2 ** 20)
        return _peak_rss_mb()
    except Exception:                          # noqa: BLE001
        return None


def _member_arrays(trades):
    """A trade list (stamps on real New York) as numpy arrays -- the fast
    replay's input: trades, their marks, and `dud`'s mean R over the list."""
    lens = np.array([len(t["marks"]) for t in trades], np.int64)
    flat = [mk for t in trades for mk in t["marks"]]
    r = [t["points"] / t["distance"] for t in trades if t["distance"] > 0]
    return {"E": np.array([t["entry_ts"] for t in trades], np.int64),
            "X": np.array([t["exit_ts"] for t in trades], np.int64),
            "pts": np.array([t["points"] for t in trades], float),
            "dist": np.array([t["distance"] for t in trades], float),
            "entry": np.array([t["entry"] for t in trades], float),
            "side": np.array([t["side"] for t in trades], np.int8),
            "ms": np.array([x[0] for x in flat], np.int64),
            "mw": np.array([x[1] for x in flat], float),
            "mc": np.array([x[2] for x in flat], float),
            "mown": np.repeat(np.arange(len(trades)), lens),
            "mean_r": sum(r) / len(r) if r else 0.0}


def _slice_arrays(A, keep):
    """`_member_arrays` of the trades where `keep` (marks follow; mean R redone
    over the kept trades in list order, exactly as `dud` takes it)."""
    idx = np.flatnonzero(keep)
    remap = np.full(len(keep), -1, np.int64)
    remap[idx] = np.arange(len(idx))
    mk = keep[A["mown"]] if len(A["mown"]) else np.zeros(0, bool)
    pts, dist = A["pts"][idx], A["dist"][idx]
    r = [p / d for p, d in zip(pts.tolist(), dist.tolist()) if d > 0]
    return {"E": A["E"][idx], "X": A["X"][idx], "pts": pts, "dist": dist, "entry": A["entry"][idx],
            "side": A["side"][idx], "ms": A["ms"][mk], "mw": A["mw"][mk], "mc": A["mc"][mk], "mown": remap[A["mown"][mk]],
            "mean_r": sum(r) / len(r) if r else 0.0}


def window_prep(A, w):
    """A log's IS arrays cut to window `w` (`_window_trades`' rule)."""
    if w == "full":
        return A
    lo, hi = _window(w)
    return _slice_arrays(A, (A["E"] >= lo) & (A["X"] < hi))


def _hour_events(A):
    """TAIL's input, per trade in POINTS: the (server-clock hour, change) steps of
    its intraday path -- in an hour with marks its worst mark (min of worst and
    close), after it the last close (carried through hours without marks), in
    its exit hour the lower of that and its P&L, then its P&L to the server day's
    end, then 0 (realised on an earlier day). Value x lots x money = dollars."""
    n = len(A["E"])
    if not n:
        return {"t": np.zeros(0, np.int32), "h": np.zeros(0, np.int64), "v": np.zeros(0)}
    hr = (A["ms"] + SERVER_OFFSET) // 3600
    own = A["mown"]
    T, H, V, Q = [], [], [], []
    if len(hr):
        key = own * (1 << 40) + hr
        brk = np.flatnonzero(np.diff(key)) + 1
        g0 = np.concatenate([[0], brk])
        g1 = np.concatenate([brk, [len(key)]])
        worst = np.minimum.reduceat(np.minimum(A["mw"], A["mc"]), g0)
        last_c = A["mc"][g1 - 1]
        gt, gh = own[g0], hr[g0]
        T += [gt, gt]; H += [gh, gh + 1]; V += [worst, last_c]
        Q += [2 * g0, 2 * g0 + 1]
        # level in the exit hour: that hour's worst if it has marks, else the carry
        last_g = np.full(n, -1, np.int64)
        np.maximum.at(last_g, gt, np.arange(len(g0)))   # each trade's last mark-hour group
    else:
        last_g = np.full(n, -1, np.int64)
        gh = np.zeros(0, np.int64)
        worst = last_c = np.zeros(0)
    hx = (A["X"] + SERVER_OFFSET) // 3600
    has = last_g >= 0
    lg = np.maximum(last_g, 0)
    level = np.where(has, np.where(gh[lg] == hx, worst[lg], last_c[lg]) if len(gh) else 0.0, 0.0)
    pnl = A["pts"]
    tt = np.arange(n)
    nxt = (hx // 24 + 1) * 24
    base = 4 * len(hr) + 10
    T += [tt, tt, tt]; H += [hx, hx + 1, nxt]; V += [np.minimum(level, pnl), pnl, np.zeros(n)]
    Q += [base + 3 * tt, base + 3 * tt + 1, base + 3 * tt + 2]
    T, H, V, Q = (np.concatenate(x) for x in (T, H, V, Q))
    o = np.lexsort((Q, H, T))                        # by trade, hour, then sequence
    T, H, V = T[o], H[o], V[o]
    last = np.ones(len(T), bool)
    last[:-1] = (T[1:] != T[:-1]) | (H[1:] != H[:-1])
    T, H, V = T[last], H[last], V[last]
    prev = np.concatenate([[0.0], V[:-1]])
    prev[np.concatenate([[True], T[1:] != T[:-1]])] = 0.0
    return {"t": T.astype(np.int32), "h": H, "v": V - prev}


PREP = os.path.join(CACHE, "prep")


def _prep_path(log, gsig):
    """A log's IS arrays on disk, named by the log id and its group's identity."""
    return os.path.join(PREP, hashlib.md5(f"{log}|{gsig}".encode()).hexdigest()[:24] + ".pkl")


def load_A(path):
    with open(path if os.path.isabs(path) else os.path.join(ROOT, path), "rb") as handle:
        return pickle.load(handle)


def load_compact(windows=("IS",), only=None, cands=None):
    """The pool in compact form, one group file at a time (no full log is kept
    in memory): {candidate key: {"IS": trades WITHOUT marks (the state builders'
    input), "Apath": a file with the numpy arrays of the IS trades WITH marks
    (the fast replay's input, `load_A`), "HV": the tail's hourly steps, "T26":
    arrays of the 2026 trades (with "T26" in `windows`), meta}}, vols, server
    days, candidates. Logs are shared by an identical 1x / leverage pair (one
    object). IS = entered from 2024-01-01 and closed (engine clock) before
    2026-01-01; T26 = entered (engine clock) from 2026-01-01. Stamps on real
    New York."""
    from_pool = cands is None
    if cands is None:
        rows, cands = pool()
    else:
        rows = all_copies()[0]
    logged, closes, days = {}, {}, set()
    lo, hi = _stamp(IS_LO), _stamp(IS_HI)
    keepf = ("entry_ts", "exit_ts", "points", "distance", "entry", "side")
    if only is not None:
        cands = {k: c for k, c in cands.items() if k in only}
    want = {c["log"] for c in cands.values()}
    for g, keys in groups(rows).items():
        if not _is_current(g, keys, rows) or not want & set(keys):
            continue
        with open(_group_path(g), "rb") as handle:
            got = pickle.load(handle)
        gsig = f"{_sidecar(keys, rows)}|{os.path.getmtime(_group_path(g))}"
        sym, window = g[2], g[4]
        shift = got["shift"] * 3600
        for k in keys:
            if k not in want:
                continue
            raw = got["cells"][k]["trades"]
            ist = [t for t in raw if t["exit_ts"] < hi and t["entry_ts"] - shift >= lo]
            moved = [dict(t, entry_ts=t["entry_ts"] - shift, exit_ts=t["exit_ts"] - shift,
                          marks=[(s - shift, w, c) for s, w, c in t["marks"]]) for t in ist]
            A = _member_arrays(moved)
            apath = _prep_path(k, gsig)
            if not os.path.exists(apath):
                os.makedirs(PREP, exist_ok=True)
                with open(apath + ".tmp", "wb") as handle:
                    pickle.dump(A, handle, protocol=5)
                os.replace(apath + ".tmp", apath)
            row = {"symbol": sym, "family": rows[k]["family"], "spec": got["spec"],
                   "IS": [{f: t[f] for f in keepf} for t in moved], "Apath": apath, "HV": _hour_events(A),
                   "last_ts": got["last_ts"] - shift, "n_marks": len(A["ms"])}
            del A
            if "T26" in windows:
                row["T26"] = _member_arrays([dict(t, entry_ts=t["entry_ts"] - shift, exit_ts=t["exit_ts"] - shift,
                                                  marks=[(s - shift, w, c) for s, w, c in t["marks"]])
                                             for t in raw if t["entry_ts"] >= hi])
            logged[k] = row
            del moved, ist
        closes.setdefault(sym, {}).update(got["closes"])
        days.update(got["days"] if window == "rth" else got["closes"])
        del got
    vols = {s: daily_multipliers(c) for s, c in closes.items()}
    kk = {}
    if POOL_MODE == "all" and from_pool:
        # the ladder rule on each copy's 2024-2025 logged trades only (as `combine` sets it)
        for log, row in logged.items():
            top = _copy_k(row["IS"], row["spec"], vols.get(row["symbol"], {}))
            kk[log] = float(min(LEV_CAP, top)) if top >= 1 else 1.0
    cells = {key: {**logged[c["log"]], "key": key, "pool_file": c["file"], "folder": c["folder"],
                   "source_pool": c["source_pool"], "k": kk.get(c["log"], c["k"]), "bar": c["bar"]}
             for key, c in cands.items() if c["log"] in logged}
    return cells, vols, sorted(days), len(cands)


# =========================================================================== #
# the fast replay: `fundednext_combined.size` + `day_rows` (+ `dud`, `stressed`)
# on numpy with the SAME arithmetic in the SAME order, so every row is
# bit-for-bit what the Python version returns (checked on real books, 2026-11-18):
#   lots     `_lots`' formula elementwise, Python's round(.., 8) per trade;
#   balance  sequential cumsum in `day_rows`' exit order (stable by exit);
#   open P&L each stamp's open positions summed in ACTIVATION order by
#            np.add.at over (trade, stamp) pairs laid out trade by trade
#            (add.at applies its updates sequentially, in array order);
#   day-start balance  sequential cumsum in (exit, P&L) order.
# The Monte Carlo (`mc_paths`, its RNG stream) is untouched.
# =========================================================================== #

DAILY_STOP_USD = 250.0          # the pre-declared daily stop (the "-stop250" variants)
_CHUNK = 4_000_000              # (trade, stamp) pairs per add.at call


def _lots(spec, trade, k, risk, vol):
    """FundedNext's `_lots` on $5,000 with The5ers' margin per symbol (the
    tighter of the 4x book ceiling and the broker's leverage), then the hard
    1% cap on the final lot: never more than MAX_TRADE_RISK x $5,000 at the
    stop; the minimum lot only while it risks <= OVERSHOOT_MAX x that."""
    money = spec["multiplier"]
    if money <= 0 or trade["distance"] <= 0:
        return 0.0
    raw = ACCOUNT * RISK_FRACTION * k * risk * vol / (trade["distance"] * money)
    mf = spec.get("margin_fraction") or fc.MARGIN_FRACTION
    margin_lot = trade["entry"] * spec["contract_size"] * spec["fx_to_usd"] * mf
    ceiling = min(spec["volume_max"], ACCOUNT / margin_lot) if margin_lot > 0 else 0.0
    step, least = spec["volume_step"], spec["volume_min"]
    lots = math.floor(min(raw, ceiling) / step + 1e-10) * step
    if raw > 0 and lots + 1e-10 < least:
        lots = least
    cap = MAX_TRADE_RISK * ACCOUNT
    risk_usd = lots * money * trade["distance"]
    if lots > 0 and risk_usd > cap + 1e-9:
        capped = math.floor(cap / (money * trade["distance"]) / step + 1e-10) * step
        if capped + 1e-10 >= least:
            lots = capped
        elif least * money * trade["distance"] <= OVERSHOOT_MAX * cap:
            lots = least
        else:
            lots = 0.0
    return round(lots, 8)


def _ask(k, risk):
    """$ a trade at full vol asks at (k, dial), capped at MAX_TRADE_RISK."""
    return min(ACCOUNT * RISK_FRACTION * k * risk, MAX_TRADE_RISK * ACCOUNT)


def _fits(m, risk):
    """The sleeve's median minimum-lot risk within OVERSHOOT_MAX x the (capped) ask."""
    return m["minlot_usd"] <= OVERSHOOT_MAX * _ask(m["k"], risk)


def _lots_vec(spec, A, k, risk, vol):
    """`_lots` for every trade of a member (the same arithmetic, elementwise)."""
    money = spec["multiplier"]
    v = np.array([vol.get(int(e) // DAY, 1.0) for e in A["E"]], float)
    if money <= 0 or not len(v):
        return np.zeros(len(v))
    dist = A["dist"]
    with np.errstate(divide="ignore", invalid="ignore"):
        raw = ACCOUNT * RISK_FRACTION * k * risk * v / (dist * money)
        mf = spec.get("margin_fraction") or fc.MARGIN_FRACTION
        margin = A["entry"] * spec["contract_size"] * spec["fx_to_usd"] * mf
        ceiling = np.where(margin > 0, np.minimum(spec["volume_max"], ACCOUNT / margin), 0.0)
        step, least = spec["volume_step"], spec["volume_min"]
        lots = np.floor(np.minimum(raw, ceiling) / step + 1e-10) * step
        lots = np.where((raw > 0) & (lots + 1e-10 < least), least, lots)
        cap = MAX_TRADE_RISK * ACCOUNT
        over = (lots > 0) & (lots * money * dist > cap + 1e-9)
        capped = np.floor(cap / (money * dist) / step + 1e-10) * step
        alt = np.where(capped + 1e-10 >= least, capped,
                       np.where(least * money * dist <= OVERSHOOT_MAX * cap, least, 0.0))
        lots = np.where(over, alt, lots)
    lots = np.where(dist > 0, lots, 0.0)
    return np.array([round(x, 8) for x in lots.tolist()])


# --------------------------------------------------------------------------- #
# the ban layer (timing only): which of a book's trades it may take
# --------------------------------------------------------------------------- #

def _group_of(market):
    for i, group in enumerate(CORRELATED):
        if market in group:
            return i, group[market]
    return None, 0


def _in_weekend(ts):
    """Real NY `ts` in Friday 17:00 .. Sunday 17:00."""
    weekday = (ts // 86_400 + 3) % 7          # 1970-01-01 was a Thursday; Monday = 0
    minute = (ts // 60) % 1_440
    return (weekday == 4 and minute >= 17 * 60) or weekday == 5 or (weekday == 6 and minute < 17 * 60)


def _comply(E, X, side, market, bar_s):
    """Boolean keep mask over trades already in ENTRY order (ties: member order,
    best first) -- the old book's `comply`: skip an entry on a weekend, in the
    rollover block, within BULK_GAP_SECONDS of the last kept entry, with
    MAX_OPEN open, with the same instrument open, against an open position of
    its correlated group, or with GROUP_MAX_SAME open in the group. A position
    is open until its exit executes (exit bar + one bar + a minute)."""
    keep = np.zeros(len(E), bool)
    lo_block, hi_block = ROLLOVER_BLOCK
    held, last = [], None
    for i in range(len(E)):
        ts = int(E[i])
        held = [p for p in held if p[0] > ts]
        if NO_WEEKEND and _in_weekend(ts):
            continue
        if lo_block <= (ts // 60) % 1_440 < hi_block:
            continue
        if last is not None and ts - last < BULK_GAP_SECONDS:
            continue
        if len(held) >= MAX_OPEN:
            continue
        mkt = market[i]
        if any(p[1] == mkt for p in held):
            continue
        group, sign = _group_of(mkt)
        direction = int(side[i]) * sign
        if group is not None:
            same = [p for p in held if p[2] == group]
            if any(p[3] != direction for p in same) or len(same) >= GROUP_MAX_SAME:
                continue
        held.append((int(X[i]) + int(bar_s[i]) + 60, mkt, group, direction))
        last = ts
        keep[i] = True
    return keep


class FastBook:
    """Everything about a (members, risk) book that no draw changes. `prep`:
    {file: `_member_arrays`} of the window's trades."""

    def __init__(self, members, risk, prep, specs, vols, lo, hi, days):
        self.days = list(days)
        parts, self.mean_r = [], []
        lots_of, keep_of = [], []
        for j, m in enumerate(members):
            A = prep[m["file"]]
            lots = _lots_vec(specs[m["file"]], A, m["k"], risk, vols.get(m["symbol"], {}))
            lots_of.append(lots)
            keep_of.append((lo <= A["E"]) & (A["E"] < hi) & (lots > 0))
        # THE BAN LAYER: the book's trades in entry order (stable: member order
        # on ties), `_comply`'s mask mapped back onto each member
        cand = [(j, np.flatnonzero(kp)) for j, kp in enumerate(keep_of)]
        cE = np.concatenate([prep[members[j]["file"]]["E"][ix] for j, ix in cand]) if cand else np.zeros(0, np.int64)
        if len(cE):
            cX = np.concatenate([prep[members[j]["file"]]["X"][ix] for j, ix in cand])
            cS = np.concatenate([prep[members[j]["file"]]["side"][ix] for j, ix in cand])
            cJ = np.concatenate([np.full(len(ix), j) for j, ix in cand])
            cI = np.concatenate([ix for _, ix in cand])
            o = np.argsort(cE, kind="stable")
            ok = _comply(cE[o], cX[o], cS[o], [members[j]["symbol"] for j in cJ[o]],
                         [60 * int(members[j].get("bar") or 0) for j in cJ[o]])
            self.ban_kept, self.ban_seen = int(ok.sum()), len(ok)
            for j in range(len(members)):
                keep_of[j][:] = False
            drop_j, drop_i = cJ[o][ok], cI[o][ok]
            for j, i in zip(drop_j.tolist(), drop_i.tolist()):
                keep_of[j][i] = True
        else:
            self.ban_kept = self.ban_seen = 0
        for j, m in enumerate(members):
            A = prep[m["file"]]
            self.mean_r.append(A["mean_r"])
            lots, keep = lots_of[j], keep_of[j]
            idx = np.flatnonzero(keep)
            mk = keep[A["mown"]] if len(A["mown"]) else np.zeros(0, bool)
            remap = np.full(len(keep), -1, np.int64)
            remap[idx] = np.arange(len(idx))
            parts.append((j, A, idx, lots[idx] * specs[m["file"]]["multiplier"], mk, remap))
        cat = (lambda xs, dt=float: np.concatenate(xs).astype(dt) if xs else np.zeros(0, dt))
        base = np.cumsum([0] + [len(p[2]) for p in parts])
        E = cat([p[1]["E"][p[2]] for p in parts], np.int64)
        n = self.n = len(E)
        order = np.argsort(E, kind="stable")       # activation order (`day_rows`' entries)
        slot = np.empty(n, np.int64)
        slot[order] = np.arange(n)
        self.E = E[order]
        self.X = cat([p[1]["X"][p[2]] for p in parts], np.int64)[order]
        self.pts = cat([p[1]["pts"][p[2]] for p in parts])[order]
        self.dist = cat([p[1]["dist"][p[2]] for p in parts])[order]
        self.f = cat([p[3] for p in parts])[order]
        self.own = cat([np.full(len(p[2]), p[0]) for p in parts], np.int64)[order]
        orig = np.arange(n)[order]
        mt = cat([slot[base[i] + p[5][p[1]["mown"][p[4]]]] for i, p in enumerate(parts)], np.int64)
        ms = cat([p[1]["ms"][p[4]] for p in parts], np.int64)
        mw = cat([p[1]["mw"][p[4]] for p in parts])
        mc = cat([p[1]["mc"][p[4]] for p in parts])
        S = self.S = np.unique(np.concatenate([ms, self.X]))
        NS = max(1, len(S))
        msi = np.searchsorted(S, ms)
        mo = np.lexsort((msi, mt))                   # marks by (slot, stamp)
        self.mt, self.msi, self.mw, self.mc = mt[mo], msi[mo], mw[mo], mc[mo]
        mkey = self.mt * NS + self.msi
        self.exit_order = np.lexsort((orig, self.X))
        self.cnt_le = np.searchsorted(self.X[self.exit_order], S, "right")
        self.traded = (self.E + SERVER_OFFSET) // DAY
        a = self.a = np.searchsorted(S, self.E, "left")
        b = self.b = np.searchsorted(S, self.X, "left")
        lens = np.maximum(b - a, 0)
        self.poff = np.concatenate([[0], np.cumsum(lens)]).astype(np.int64)
        M = int(self.poff[-1])
        nm = len(self.mt)
        self.sidx = np.empty(M, np.int32)
        # gather indices into concat(mark closes, [0.0], min(worst, close)):
        # `cidx` = the last own mark at or before the stamp (0.0 before any),
        # `lidx` = min(worst, close) of a mark AT the stamp, else that close
        self.cidx = np.empty(M, np.int32)
        self.lidx = np.empty(M, np.int32)
        t0 = 0
        while t0 < n:                                # trade blocks, bounded temp memory
            t1 = min(n, max(t0 + 1, int(np.searchsorted(self.poff, self.poff[t0] + _CHUNK, "right")) - 1))
            p0, p1 = int(self.poff[t0]), int(self.poff[t1])
            ln = lens[t0:t1]
            tid = np.repeat(np.arange(t0, t1), ln)
            sidx = np.repeat(a[t0:t1], ln) + (np.arange(p1 - p0) - np.repeat(self.poff[t0:t1] - p0, ln))
            if nm:
                pos = np.searchsorted(mkey, tid * NS + sidx, "right") - 1
                okp = np.maximum(pos, 0)
                valid = (pos >= 0) & (self.mt[okp] == tid)
                has = valid & (self.msi[okp] == sidx)
            else:
                pos = np.zeros(p1 - p0, np.int64)
                valid = has = np.zeros(p1 - p0, bool)
            ci = np.where(valid, pos, nm)
            self.sidx[p0:p1] = sidx
            self.cidx[p0:p1] = ci
            self.lidx[p0:p1] = np.where(has, nm + 1 + pos, ci)
            t0 = t1
        sday = (S + SERVER_OFFSET) // DAY
        cut = np.flatnonzero(np.diff(sday)) + 1
        z = np.zeros(0, np.int64)
        self.starts = np.concatenate([[0], cut]).astype(np.int64) if len(S) else z
        self.ends = np.concatenate([cut, [len(S)]]).astype(np.int64) if len(S) else z
        self.day_of = sday[self.starts] if len(S) else z

    def _marks(self, cuts):
        cut = np.asarray(cuts, float)[self.own] if self.n else np.zeros(0)
        d = np.where(self.dist > 0, cut * self.dist, 0.0)
        pnl = (self.pts - d) * self.f
        dm, fm = d[self.mt], self.f[self.mt]
        MC, MW = (self.mc - dm) * fm, (self.mw - dm) * fm
        return pnl, np.concatenate([MC, [0.0], np.minimum(MW, MC)])

    def _pairs(self, CAT, p0, p1):
        return CAT[self.cidx[p0:p1]], CAT[self.lidx[p0:p1]]

    def _sums(self, CAT):
        """Open close / worst P&L at every stamp, summed in activation order."""
        cs, ls = np.zeros(len(self.S)), np.zeros(len(self.S))
        M = len(self.sidx)
        for p0 in range(0, M, _CHUNK):
            p1 = min(M, p0 + _CHUNK)
            close, low = self._pairs(CAT, p0, p1)
            np.add.at(cs, self.sidx[p0:p1], close)
            np.add.at(ls, self.sidx[p0:p1], low)
        return cs, ls

    def rows(self, cuts, stop=None):
        """`day_rows(size(...), days)` with per-member `dud` cuts; with `stop`
        (dollars) the daily stop."""
        pnl, CAT = self._marks(cuts)
        cum_exit = np.cumsum(np.concatenate([[ACCOUNT], pnl[self.exit_order]]))
        xo = np.lexsort((pnl, self.X))
        xs, cum_closed = self.X[xo], np.cumsum(np.concatenate([[ACCOUNT], pnl[xo]]))
        cs, ls = self._sums(CAT)
        bal = cum_exit[self.cnt_le]
        marked, low = bal + cs, bal + ls
        corr, traded = None, set(self.traded.tolist())
        if stop is None:
            by_day = {}
            if len(self.S):
                lows = np.minimum.reduceat(low, self.starts)
                for k in range(len(self.starts)):
                    by_day[int(self.day_of[k])] = (float(marked[self.ends[k] - 1]),
                                                   float(min(marked[self.starts[k]], lows[k])))
        else:
            by_day, traded, corr = self._stopped(pnl, CAT, cs, ls, cum_exit, xs, cum_closed, stop)
        rows, prev = [], ACCOUNT
        for day in self.days:
            start = day * DAY - SERVER_OFFSET
            b = float(cum_closed[np.searchsorted(xs, start, "left")])
            if corr is not None:
                b += corr(start, "left")
            rec = by_day.get(day)
            close, lo_ = rec if rec else (prev, prev)
            rows.append(((close - prev) / ACCOUNT, (min(lo_, prev) - prev) / ACCOUNT,
                         day in traded, (b - prev) / ACCOUNT))
            prev = close
        final = float(cum_closed[-1]) + (corr(2 ** 62, "right") if corr is not None else 0.0)
        return t5_rows(rows, self.days, final)

    def _stopped(self, pnl, CAT, cs, ls, cum_exit, xs, cum_closed, stop):
        """THE DAILY STOP: at the first stamp of a server day where the book with
        every open position at its worst mark is <= the day's reference (closed
        balance at the rollover, FundedNext's daily-loss reference) - `stop`,
        every open position closes at that worst mark and nothing opens again
        before the next rollover. The day's low is the low actually reached."""
        cs, ls = cs.copy(), ls.copy()
        alive = np.ones(self.n, bool)
        ev_ts, ev_v = [], []
        cache = {"ts": np.zeros(0, np.int64), "cum": np.zeros(1)}
        self.stop_log = []

        def corr(ts, side):
            return float(cache["cum"][np.searchsorted(cache["ts"], ts, side)])

        def remove(t, after):
            """Take trade t's open P&L out of every stamp after index `after`."""
            p0, p1 = int(self.poff[t]), int(self.poff[t + 1])
            if p1 <= p0:
                return
            close, low = self._pairs(CAT, p0, p1)
            sel = self.sidx[p0:p1] > after
            np.subtract.at(cs, self.sidx[p0:p1][sel], close[sel])
            np.subtract.at(ls, self.sidx[p0:p1][sel], low[sel])
        by_day, dropped = {}, set()
        for k in range(len(self.starts)):
            d0, d1 = int(self.starts[k]), int(self.ends[k])
            day = int(self.day_of[k])
            start = day * DAY - SERVER_OFFSET
            ref = float(cum_closed[np.searchsorted(xs, start, "left")]) + corr(start, "left")
            S = self.S[d0:d1]
            bal = cum_exit[self.cnt_le[d0:d1]] + cache["cum"][np.searchsorted(cache["ts"], S, "right")]
            marked, low = bal + cs[d0:d1], bal + ls[d0:d1]
            hit = np.flatnonzero(low <= ref - stop)
            if not len(hit):
                by_day[day] = (float(marked[-1]), float(min(marked[0], low.min())))
                continue
            i = int(hit[0])
            si, s_star = d0 + i, int(S[i])
            closed = []
            for t in np.flatnonzero(alive & (self.a <= si) & (self.b > si)).tolist():
                p = int(self.poff[t]) + (si - int(self.a[t]))
                lw = float(self._pairs(CAT, p, p + 1)[1][0])
                alive[t] = False
                remove(t, si)
                ev_ts.extend((s_star, int(self.X[t]))); ev_v.extend((lw, -float(pnl[t])))
                closed.append((t, lw))
            later = np.flatnonzero(alive & (self.E > s_star) & (self.traded == day)).tolist()
            for t in later:
                alive[t] = False
                dropped.add(t)
                remove(t, -1)
                ev_ts.append(int(self.X[t])); ev_v.append(-float(pnl[t]))
            o = np.argsort(np.array(ev_ts, np.int64), kind="stable")
            cache["ts"] = np.array(ev_ts, np.int64)[o]
            cache["cum"] = np.concatenate([[0.0], np.cumsum(np.array(ev_v)[o])])
            self.stop_log.append({"day": day, "stamp": s_star, "ref": ref, "low": float(low[i]),
                                  "closed": closed, "dropped": later})
            by_day[day] = (float(low[i]), float(min(marked[0], low[: i + 1].min())))
        traded = {int(self.traded[t]) for t in range(self.n) if t not in dropped}
        return by_day, traded, corr


def t5_rows(rows, days, final_balance):
    """FundedNext-shaped day rows (ret, dip, traded, gap) -> The5ers' (ret, dip,
    traded, bal_open, bal_close, span, cut) as the old module's `daily_series`:
    bal_open = closed balance at the rollover - open equity (the gap);
    bal_close = the next rollover's gap (after the last day: the final closed
    balance - close); span = calendar days since the previous series day; cut
    = 0 (entries in news windows are refused at log time)."""
    out, close = [], ACCOUNT
    closes = []
    for ret, dip, did, gap in rows:
        close = close + ret * ACCOUNT
        closes.append(close)
    for i, (ret, dip, did, gap) in enumerate(rows):
        bc = rows[i + 1][3] if i + 1 < len(rows) else (final_balance - closes[i]) / ACCOUNT
        span = 1 if i == 0 else int(days[i] - days[i - 1])
        out.append((ret, dip, did, gap, bc, span, 0.0))
    return out


def walk(days, target):
    """One step from a fresh $5,000 (the old module's `walk`, verbatim)."""
    a = ACCOUNT
    equity, used, profitable, idle = a, 0, 0, 0
    worst_day = deepest = 0.0
    goal, floor = a * (1 + target), a * (1 - MAX_LOSS)
    for ret, dip, did, bo, bc, span, cut in days:
        if used >= MC_MAX_DAYS:
            return "stuck", used, worst_day, deepest
        used += 1
        balance_open = equity + bo * a
        ref = max(balance_open, equity)
        low = equity + min(dip, ret - cut) * a
        worst_day, deepest = max(worst_day, ref - low), max(deepest, a - low)
        if low <= floor:
            return "max", used, worst_day, deepest
        if low <= ref - DAILY_LOSS * a:
            return "daily", used, worst_day, deepest
        equity += (ret - cut) * a
        balance_close = equity + bc * a
        if min(balance_close, equity) - balance_open >= PROFITABLE_DAY_MIN * a - 1e-9:
            profitable += 1
        idle = 0 if did else idle + span
        if idle >= INACTIVE_DAYS:
            return "inactive", used, worst_day, deepest
        if balance_close >= goal and equity >= goal and profitable >= PROFITABLE_DAYS:
            return "pass", used, worst_day, deepest
    return "open", used, worst_day, deepest


def _blocks(days, rng):
    n = len(days)
    while True:
        start = rng.randrange(0, max(1, n - MC_BLOCK_DAYS))
        yield from days[start:start + MC_BLOCK_DAYS]


def mc_paths(days, paths, seed):
    """`paths` challenges (both steps, each a fresh $5,000) on resampled 10-day
    blocks: [(outcome, days used, worst day $, deepest $)]."""
    rng = random.Random(seed)
    out = []
    for _ in range(paths):
        total, worst_day, deepest = 0, 0.0, 0.0
        for target in STEP_TARGETS:
            outcome, used, day, deep = walk(_blocks(days, rng), target)
            total, worst_day, deepest = total + used, max(worst_day, day), max(deepest, deep)
            if outcome != "pass":
                break
        out.append((outcome, total, worst_day, deepest))
    return out


def mc_stats(rows):
    def pct(values, q):
        values = sorted(values)
        return values[min(len(values) - 1, int(q * len(values)))] if values else None
    n = len(rows)
    won = [r for r in rows if r[0] == "pass"]
    p = len(won) / n
    days = [r[1] for r in won]
    return {**{k: round(100 * sum(r[0] == k for r in rows) / n, 1) for k in OUTCOMES},
            "paths": n, "median_days": pct(days, 0.5), "p90_days": pct(days, 0.9),
            "expected_days": round(sum(r[1] for r in rows) / n / p, 1) if p else None,
            "worst_day_50": round(pct([r[2] for r in won], .5)) if won else None,
            "deepest_50": round(pct([r[3] for r in won], .5)) if won else None,
            "deepest_95": round(pct([r[3] for r in won], .95)) if won else None}


def _cuts(fb, files, keep=1.0, dud_files=()):
    """Per member `dud`'s cut: (1 - keep) x mean R; a dud member keep 0; 0 = untouched."""
    return [(1 - 0.0) * r if f in dud_files else ((1 - keep) * r if keep != 1 else 0.0)
            for f, r in zip(files, fb.mean_r)]


def fast_rows(fb, keep=1.0, dud_files=(), files=None, stop=None):
    return fb.rows(_cuts(fb, files, keep, dud_files), stop)


def fast_stressed(fb, members, paths, keep=1.0, share=None, seed=STRESS_SEED, stop=None):
    """`fundednext_combined.stressed` on the fast replay (same duds, same seeds)."""
    share = fc.DUD_SHARE if share is None else share
    per = max(1, paths // fc.DRAWS)
    dud_in = {s: set(random.Random(s).sample(range(fc.DRAWS), round(share * fc.DRAWS)))
              for s in {m["symbol"] for m in members}}
    files = [m["file"] for m in members]
    out = []
    for d in range(fc.DRAWS):
        duds = {m["file"] for m in members if d in dud_in[m["symbol"]]}
        out += mc_paths(fast_rows(fb, keep, duds, files, stop), per, seed + d)
    return mc_stats(out)


# =========================================================================== #
# tables
# =========================================================================== #

HEAD = (f"{'':22}{'pass':>7}{'max':>7}{'daily':>7}{'idle':>7}{'med d':>7}{'p90 d':>7}{'exp d':>8}"
        f"{'deep p50':>10}{'deep p95':>10}")


def line(label, s):
    def f(v):
        return "-" if v is None else f"{v:g}"
    return (f"{label:22}{s['pass']:>6.1f}%{s['max']:>6.1f}%{s['daily']:>6.1f}%{s.get('inactive', 0.0):>6.1f}%"
            f"{f(s['median_days']):>7}{f(s['p90_days']):>7}{f(s['expected_days']):>8}"
            f"{f(s['deepest_50']):>10}{f(s['deepest_95']):>10}")


def book_table(members, risk, prep, specs, vols, lo, hi, days, paths, keeps=EDGE_KEPT, stop=None):
    """Edge kept 100..0% (each sleeve's mean R over ITS OWN trades in `prep`)
    and sym alive 50% (`stressed`: each symbol a dud in exactly half of 10
    draws), on the fast replay; `stop` = the daily stop ($) or None."""
    fb = FastBook(members, risk, prep, specs, vols, lo, hi, days)
    files = [m["file"] for m in members]
    out = {}
    for keep in keeps:
        out[f"edge kept {int(keep * 100)}%"] = mc_stats(mc_paths(fast_rows(fb, keep, (), files, stop),
                                                                 paths, TABLE_SEED))
    out["sym alive 50%"] = fast_stressed(fb, members, paths, stop=stop)
    return out


# =========================================================================== #
# baseline: the live canon on the OLD code
# =========================================================================== #

def _as_new(s):
    return {"pass": s["pass"], "max": s["max"], "daily": s["daily"], "inactive": s.get("inactive", 0.0),
            "stuck": s.get("stuck", 0.0), "median_days": s.get("median_trading_days"),
            "p90_days": s.get("p90_trading_days"), "expected_days": s.get("expected_days"),
            "deepest_50": s.get("deepest_50"), "deepest_95": s.get("deepest_95"), "paths": s.get("paths")}


def baseline():
    """The old The5ers book (sandbox) as the yardstick, read from its final json:
    its in-sample dial-grid row at the traded dial and size (half the symbols
    dead, full edge = sym alive 50%) and its 2026 tables. No replay: the old
    module needs a 6.6 GB state ([[the5ers-book-check-is-6gb]])."""
    os.makedirs(CACHE, exist_ok=True)
    with open(BASELINE_FILE, encoding="utf-8") as handle:
        old = json.load(handle)
    risk, n = old["risk"], len(old["members"])
    grid = old["in_sample_montecarlo"]
    row = min(grid, key=lambda r: (abs(float(r["risk"]) - risk), abs(int(r["members"]) - n)))
    t26 = old["test_2026"]
    tables = {"in-sample": {"sym alive 50%": _as_new(row)},
              "2026": {"edge kept 100%": _as_new(t26["montecarlo"]), "sym alive 50%": _as_new(t26["stressed"])}}
    out = {"canon": old["seal"], "risk": risk, "members": n, "chosen_on": old.get("chosen_on"),
           "grid_row": {"risk": row["risk"], "members": row["members"]},
           "computed_at": _now(), "tables": tables,
           "note": "read from sandbox/results/the5ers_challenge_final.json (old module's own MC); not replayed"}
    print(f"old The5ers book {old['seal']} ({n} sleeves @ {risk}), chosen on {old.get('chosen_on')}; "
          f"in-sample grid row {row['members']} @ {row['risk']}")
    for label, t in tables.items():
        print(f"\nOLD BOOK {label}\n{HEAD}")
        for name, s in t.items():
            print(line(name, s))
    with open(os.path.join(CACHE, "baseline.json"), "w", encoding="utf-8") as handle:
        json.dump(out, handle, indent=2)
    print(f"-> {os.path.join(CACHE, 'baseline.json')}")


# =========================================================================== #
# book: three methods x two leverages, chosen by a cross-check inside 2024-25
# =========================================================================== #

def _window(w):
    return tuple(map(_stamp, WINDOWS[w]))


def _window_trades(c, w):
    if w == "full":
        return c["IS"]
    lo, hi = _window(w)
    return [t for t in c["IS"] if lo <= t["entry_ts"] and t["exit_ts"] < hi]


def _window_days(all_days, w):
    lo, hi = _window(w)
    return [d for d in all_days if lo <= d * DAY - SERVER_OFFSET < hi]


def _pnl(trades, spec, vol, k, risk):
    """[(exit_ts, pnl $, risk $ at the stop)] at the book's lots (`_lots`, fixed $6,000)."""
    money, out = spec["multiplier"], []
    for t in trades:
        lots = _lots(spec, t, k, risk, vol.get(t["entry_ts"] // DAY, 1.0))
        if lots > 0:
            out.append((t["exit_ts"], t["points"] * lots * money, t["distance"] * lots * money))
    return out


def _closed(pnl):
    """Return % and closed max dd % on $6,000 (`fundednext_combined._sleeve_stats`)."""
    bal = peak = ACCOUNT
    dd = 0.0
    for _, p, _ in sorted(pnl):
        bal += p
        peak = max(peak, bal)
        dd = max(dd, (peak - bal) / peak)
    return 100 * (bal - ACCOUNT) / ACCOUNT, 100 * dd


def _fold_k(trades, spec, vol):
    """`ladder` inside a fold: the highest whole k <= LEV_CAP whose fit-window closed
    dd at k is <= 10%, floor 1 (the ladder rule, on the fit window only)."""
    best = 1.0
    for k in range(1, int(LEV_CAP) + 1):
        if _closed(_pnl(trades, spec, vol, float(k), 1.0))[1] <= LEV_TARGET_DD:
            best = float(k)
    return best


def window_rows(cells, vols, w, leverage, days):
    """Every candidate with >= 10 trades in window `w`, with its k for `leverage`
    (flat: 1; ladder: full window -> the file's rule, fold -> `_fold_k` for a
    leverage copy, 1 for a fundednext_combined/ copy as its file rule says) and
    the fit-window figures every method reads."""
    out = {}
    for key, c in cells.items():
        tr = _window_trades(c, w)
        if len(tr) < MIN_IS_TRADES:
            continue
        vol = vols.get(c["symbol"], {})
        if leverage == "flat":
            k = 1.0
        elif w == "full" or c["folder"] == COMB_FOLDER:
            k = c["k"]
        else:
            k = _fold_k(tr, c["spec"], vol)
        p1 = _pnl(tr, c["spec"], vol, 1.0, 1.0)
        ret, _ = _closed(p1)
        by = {}
        for x, p, _ in p1:
            by[server_day(x)] = by.get(server_day(x), 0.0) + p
        series = np.array([by.get(d, 0.0) for d in days])
        sd = series.std(ddof=1) if len(series) > 1 else 0.0
        r = np.array([t["points"] / t["distance"] for t in tr if t["distance"] > 0])
        out[key] = {"file": key, "pool_file": c["pool_file"], "folder": c["folder"],
                    "source_pool": c["source_pool"], "symbol": c["symbol"], "family": c["family"],
                    "bar": c["bar"],
                    "k": k, "ret1": ret, "return": ret * k, "trades": len(p1),
                    "sharpe": float(series.mean() / sd * math.sqrt(252)) if sd > 0 else 0.0,
                    "r_mean": float(r.mean()) if len(r) else 0.0,
                    "r_s2": float(r.var(ddof=1) / len(r)) if len(r) > 1 else 0.0,
                    "minlot_usd": minlot_usd({"spec": c["spec"], "T": tr}, "T")}
    return out


def _dense_streams(cells, w):
    """`fundednext_combined._day_stream` for every row in window `w` as dense
    arrays: values (rows x days, 0 where no trade closed) and presence (a trade
    closed that day). Row order = sorted keys."""
    lo, hi = _window(w)
    keys = sorted(cells)
    per = [fc._day_stream(_window_trades(cells[k], w), lo, hi) for k in keys]
    days = sorted({d for s in per for d in s})
    ix = {d: i for i, d in enumerate(days)}
    V = np.zeros((len(keys), len(days)))
    P = np.zeros((len(keys), len(days)), bool)
    for i, s in enumerate(per):
        for d, v in s.items():
            V[i, ix[d]] = v
            P[i, ix[d]] = True
    return {k: i for i, k in enumerate(keys)}, V, P


def _gate_ok(a, pa, B, PB):
    """`down_rho` <= 0.50 and `loss_lift` <= 1.60 of row `a` against every row of B
    (`fundednext_combined.down_rho` / `loss_lift`, vectorised)."""
    if not len(B):
        return True
    M = (a < 0)[None, :] | (B < 0)
    n = M.sum(1)
    safe = np.maximum(n, 1)
    ma = (M * a).sum(1) / safe
    mb = (M * B).sum(1) / safe
    da, db = np.where(M, a - ma[:, None], 0.0), np.where(M, B - mb[:, None], 0.0)
    va, vb, cov = (da * da).sum(1), (db * db).sum(1), (da * db).sum(1)
    with np.errstate(invalid="ignore", divide="ignore"):
        rho = np.where((n < 3) | (va <= 0) | (vb <= 0), 0.0, cov / np.sqrt(va * vb))
    Q = pa[None, :] & PB
    m = Q.sum(1)
    an, bn = (a < 0)[None, :] & Q, (B < 0) & Q
    msafe = np.maximum(m, 1)
    p_a, p_b, both = an.sum(1) / msafe, bn.sum(1) / msafe, (an & bn).sum(1) / msafe
    with np.errstate(invalid="ignore", divide="ignore"):
        lift = np.where(m < 10, 1.0, np.where((p_a <= 0) | (p_b <= 0), 0.0, both / (p_a * p_b)))
    return bool((rho <= GATE_RHO).all() and (lift <= GATE_LIFT).all())


def gated(rows, metric, dense):
    """The live admission: best `metric` first, in only through down_rho <= 0.50
    and loss_lift <= 1.60 against every sitting member."""
    ix, V, P = dense
    ranked = sorted((dict(r, metric=round(metric(r), 4)) for r in rows.values()),
                    key=lambda r: (-r["metric"], r["file"]))
    chosen, at = [], []
    for row in ranked:
        i = ix[row["file"]]
        if _gate_ok(V[i], P[i], V[at], P[at]):
            chosen.append(row)
            at.append(i)
    return chosen


#: the compact inputs every state unit reads (trades WITHOUT marks)
_L = {}


def _light(cells, vols, all_days):
    return {"cells": {k: {**{f: c[f] for f in ("symbol", "family", "folder", "pool_file", "source_pool",
                                               "k", "spec", "bar")},
                          "IS": c["IS"], "HV": c["HV"]} for k, c in cells.items()},
            "vols": vols, "days": {w: _window_days(all_days, w) for w in WINDOWS}}


def _light_load(path):
    if _L.get("path") != path:
        _L.clear()
        with open(path if os.path.isabs(path) else os.path.join(ROOT, path), "rb") as handle:
            _L.update(pickle.load(handle))
        _L["path"] = path
    return _L


def _state_unit(job):
    """One (method-leverage, window) state's member list, from the compact inputs."""
    path, key = job
    t0 = time.time()
    L = _light_load(path)
    method, w = key.split("|")
    name, leverage = method.split("-")
    cells, vols, days = L["cells"], L["vols"], L["days"][w]
    rows = window_rows(cells, vols, w, leverage, days)
    if name == "greedy":
        out = {"orders": greedy_orders(rows, cells, vols, w, days)}
    elif name == "tail":
        out = {"orders": tail_orders(rows, cells, vols, w, days)}
    elif name == "eb":
        orders, diag = eb_orders(rows, cells, vols, w, days)
        out = {"orders": orders, "eb": diag}
    else:
        dense = _dense_streams({k: cells[k] for k in rows}, w)
        out = {"chosen": gated(rows, (lambda r: r["return"]) if name == "live" else (lambda r: r["sharpe"]),
                               dense)}
    return key, {**out, "rows": len(rows), "secs": round(time.time() - t0, 1)}


def _state_claimed(item):
    job, unit = item
    if not twohost.claim(unit):
        return None
    got = _state_unit(job)
    twohost.finish(unit, got)
    return got


#: T5_CS_STATE_WORKERS: at most this many state units at once on a host (unset = --workers)
STATE_WORKERS = int(os.environ.get("T5_CS_STATE_WORKERS") or 0)


def _run_states_local(jobs, units, workers):
    items, fn = ((list(zip(jobs, units)), _state_claimed) if units else (jobs, _state_unit))
    out = []
    workers = min(workers, STATE_WORKERS or workers)
    with multiprocessing.get_context("spawn").Pool(max(1, min(workers, len(jobs)))) as pool:
        for got in pool.imap_unordered(fn, items):
            if got:
                out.append(got)
                print(f"  state {got[0]}: {got[1]['rows']} rows, {got[1]['secs']} s", flush=True)
    return out


def _mac_states(spec, workers):
    with open(os.path.join(ROOT, spec), "rb") as handle:
        s = pickle.load(handle)
    _run_states_local(s["jobs"][::-1], s["units"][::-1], workers)
    print("twohost: Mac side finished", flush=True)


def build_states(cells, vols, all_days, workers):
    """The 24 (method, window) member lists as units of ONE queue (PC + Mac with
    TWOHOST_RUN, else a local pool) from a compact pickle; {key: result}. The
    pickle is named by its content hash (never overwrites one a run reads)."""
    os.makedirs(CACHE, exist_ok=True)
    tmp = os.path.join(CACHE, f"_light_{os.getpid()}.tmp")
    with open(tmp, "wb") as handle:
        pickle.dump(_light(cells, vols, all_days), handle, protocol=5)
    with open(tmp, "rb") as handle:
        sig = hashlib.md5(handle.read()).hexdigest()[:12]
    path = os.path.join(CACHE, f"_light_{sig}.pkl")
    os.replace(tmp, path)
    keys = [f"{m}|{w}" for w in BOOK_WINDOWS for m in METHODS]
    keys.sort(key=lambda k: (k.split("|")[1] != "full", not k.startswith(("tail", "greedy")),
                             not k.startswith("tail")))   # slowest first
    if not twohost.enabled():
        try:
            return dict(_run_states_local([(path, k) for k in keys], None, workers))
        finally:
            os.remove(path)
    rel = os.path.relpath(path, ROOT).replace(os.sep, "/")
    units = [twohost.unit_id("t5cs_state", sig, k) for k in keys]
    jobs = [(rel, k) for k in keys]
    spec = os.path.join(CACHE, f"_state_spec_{sig}.pkl")
    with open(spec, "wb") as handle:
        pickle.dump({"jobs": jobs, "units": units}, handle)
    twohost.push([path, spec])
    twohost.start_mac("new_sandbox.the5ers_combined_strategies",
                      ["_states", os.path.relpath(spec, ROOT).replace(os.sep, "/")], "t5cs_states.log")
    _run_states_local(jobs, units, workers)
    got = twohost.collect(units)
    return dict(got[u] for u in units)


_T0 = [time.time()]


def _stage(name):
    now = time.time()
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {name} (+{(now - _T0[0]) / 60:.1f} min, "
          f"main RSS {_rss_mb()} MB)", flush=True)
    _T0[0] = now


def greedy_orders(rows, cells, vols, w, days):
    """M3, once per dial r: forward selection on the WHOLE BOOK's shrunk Sharpe.
    mu_i = empirical-Bayes posterior mean R (prior over every row with >= 10
    trades: mu0 = mean(m), tau2 = max(0, var(m) - mean(s2))) x mean $ risk per
    trade at its lots x trades / window server days. Sigma = covariance of the
    daily $ P&L with its correlation shrunk 50% toward the mean pairwise
    correlation. Start at the best mu/sigma; each step adds the row maximising
    sum(mu) / sqrt(w' Sigma w) of the new book (may fall), skipping any row with
    raw correlation > 0.9 to a chosen one; to max(SIZES). {r: ordered rows}."""
    keys = sorted(rows)
    m = np.array([rows[k]["r_mean"] for k in keys])
    s2 = np.array([rows[k]["r_s2"] for k in keys])
    mu0 = float(m.mean()) if len(m) else 0.0
    tau2 = max(0.0, float(m.var(ddof=1)) - float(s2.mean())) if len(m) > 1 else 0.0
    post = {k: (mu0 + tau2 / (tau2 + s2[i]) * (m[i] - mu0) if tau2 + s2[i] > 0 else mu0)
            for i, k in enumerate(keys)}
    ix = {d: i for i, d in enumerate(days)}
    orders = {}
    for r in RISKS_CS:
        elig = [rows[k] for k in keys if _fits(rows[k], r)]
        X = np.zeros((len(days), len(elig)))
        mu = np.zeros(len(elig))
        for j, row in enumerate(elig):
            c = cells[row["file"]]
            pn = _pnl(_window_trades(c, w), c["spec"], vols.get(c["symbol"], {}), row["k"], r)
            for x, p, _ in pn:
                i = ix.get(server_day(x))
                if i is not None:
                    X[i, j] += p
            if pn:
                mu[j] = post[row["file"]] * (sum(q for _, _, q in pn) / len(pn)) * len(pn) / len(days)
        sd = X.std(axis=0, ddof=1) if len(days) > 1 else np.zeros(len(elig))
        idx = np.nonzero(sd > 0)[0]
        if not len(idx):
            orders[r] = []
            continue
        mu, sd, n = mu[idx], sd[idx], len(idx)
        corr = np.corrcoef(X[:, idx], rowvar=False).reshape(n, n)
        avg = (corr.sum() - n) / (n * (n - 1)) if n > 1 else 0.0
        shrunk = (1 - GREEDY_SHRINK) * corr + GREEDY_SHRINK * avg
        np.fill_diagonal(shrunk, 1.0)
        S = shrunk * np.outer(sd, sd)
        diag = np.diag(S).copy()
        j = int(np.argmax(mu / sd))
        order, mu_sum, var = [j], mu[j], S[j, j]
        cross, maxc = S[:, j].copy(), corr[:, j].copy()
        free = np.ones(n, bool)
        free[j] = False
        while len(order) < min(max(SIZES), n):
            ok = free & (maxc <= GREEDY_MAX_CORR)
            if not ok.any():
                break
            score = np.where(ok, (mu_sum + mu) / np.sqrt(np.maximum(var + 2 * cross + diag, 1e-12)), -np.inf)
            j = int(np.argmax(score))
            order.append(j)
            mu_sum, var = mu_sum + mu[j], var + 2 * cross[j] + S[j, j]
            cross += S[:, j]
            maxc = np.maximum(maxc, corr[:, j])
            free[j] = False
        orders[r] = [dict(elig[idx[j]], metric=round(float(mu[j]), 4)) for j in order]
    return orders


def eb_orders(rows, cells, vols, w, days):
    """EB (pre-registered 2026-11-22, EB_RULE), once per dial r: the rows that fit
    r ranked by their empirical-Bayes posterior mean R per trade (prior mean mu0
    = mean of the rows' mean R; prior variance tau2 = covariance across rows of
    the mean R in the fit window's two halves, rows with >= 10 trades in each,
    floor EB_TAU2_FLOOR: the PERSISTENT part of the edge), ties -> more trades
    -> file; walking down it, skip any row whose daily $ P&L correlates > 0.9
    with a chosen one (greedy's rule); to max(SIZES). ({r: ordered rows}, diag)."""
    keys = sorted(rows)
    m = np.array([rows[k]["r_mean"] for k in keys])
    s2 = np.array([rows[k]["r_s2"] for k in keys])
    mu0 = float(m.mean()) if len(m) else 0.0
    lo, hi = _window(w)
    mid = _stamp(WINDOWS["2025"][0]) if w == "full" else (lo + hi) // 2
    pairs = []
    for k in keys:
        tr = [t for t in _window_trades(cells[k], w) if t["distance"] > 0]
        a = [t["points"] / t["distance"] for t in tr if t["entry_ts"] < mid]
        b = [t["points"] / t["distance"] for t in tr if t["entry_ts"] >= mid]
        if len(a) >= MIN_IS_TRADES and len(b) >= MIN_IS_TRADES:
            pairs.append((float(np.mean(a)), float(np.mean(b))))
    if len(pairs) >= 3:
        A, B = np.array(pairs).T
        tau2 = max(EB_TAU2_FLOOR, float(np.cov(A, B, ddof=1)[0, 1]))
    else:
        tau2 = EB_TAU2_FLOOR
    post = {k: (mu0 + tau2 / (tau2 + s2[i]) * (m[i] - mu0) if tau2 + s2[i] > 0 else mu0)
            for i, k in enumerate(keys)}
    ix = {d: i for i, d in enumerate(days)}
    orders = {}
    for r in RISKS_CS:
        elig = [rows[k] for k in keys if _fits(rows[k], r)]
        X = np.zeros((len(days), len(elig)))
        for j, row in enumerate(elig):
            c = cells[row["file"]]
            pn = _pnl(_window_trades(c, w), c["spec"], vols.get(c["symbol"], {}), row["k"], r)
            for x, p, _ in pn:
                i = ix.get(server_day(x))
                if i is not None:
                    X[i, j] += p
        sd = X.std(axis=0, ddof=1) if len(days) > 1 else np.zeros(len(elig))
        idx = np.nonzero(sd > 0)[0]
        if not len(idx):
            orders[r] = []
            continue
        n = len(idx)
        corr = np.corrcoef(X[:, idx], rowvar=False).reshape(n, n)
        rank = sorted(range(n), key=lambda j: (-post[elig[idx[j]]["file"]], -elig[idx[j]]["trades"],
                                                elig[idx[j]]["file"]))
        chosen, maxc = [], np.full(n, -np.inf)
        for j in rank:
            if len(chosen) >= min(max(SIZES), n):
                break
            if maxc[j] > GREEDY_MAX_CORR:
                continue
            chosen.append(j)
            maxc = np.maximum(maxc, corr[:, j])
        orders[r] = [dict(elig[idx[j]], metric=round(float(post[elig[idx[j]]["file"]]), 4)) for j in chosen]
    diag = {"mu0": round(mu0, 6), "tau2": round(tau2, 6), "pairs": len(pairs), "rows": len(keys),
            "mom_tau2": round(max(0.0, float(m.var(ddof=1)) - float(s2.mean())) if len(m) > 1 else 0.0, 6)}
    return orders, diag


#: TAIL (pre-declared 2026-11-18): objective sum(mu) / ES of the book's daily
#: intraday dip; the mean of the worst TAIL_ES share of the window's server days
TAIL_ES, TAIL_TOP, TAIL_MAX_CORR = 0.02, 1000, 0.9


def _hourly_paths(cells, rows_sel, w, r, vols, days):
    """(rows, server days, 24) hourly server-clock paths in $ at each row's lots
    for dial r: realised P&L of trades closed so far that day + each open
    position's worst mark in the hour (`_hour_events`)."""
    lo, hi = _window(w)
    base_day = (lo + SERVER_OFFSET) // DAY
    ncal = int((hi + SERVER_OFFSET) // DAY - base_day) + 1
    sel = np.array([d - base_day for d in days], np.int64)
    out = np.zeros((len(rows_sel), len(days), 24))
    for i, row in enumerate(rows_sel):
        c = cells[row["file"]]
        vol, spec = vols.get(c["symbol"], {}), c["spec"]
        f = np.array([_lots(spec, t, row["k"], r, vol.get(t["entry_ts"] // DAY, 1.0)) * spec["multiplier"]
                      if (w == "full" or (lo <= t["entry_ts"] and t["exit_ts"] < hi)) else 0.0
                      for t in c["IS"]])
        ev = c["HV"]
        if not len(ev["t"]) or not len(f):
            continue
        idx = ev["h"] - base_day * 24
        ok = (idx >= 0) & (idx < ncal * 24)
        vec = np.bincount(idx[ok], weights=ev["v"][ok] * f[ev["t"][ok]], minlength=ncal * 24)
        out[i] = np.cumsum(vec).reshape(ncal, 24)[sel]
    return out


def _es(paths, k):
    """ES of the daily dip: -mean of the k worst days' min(0, lowest hour)."""
    dips = np.minimum(paths.min(axis=-1), 0.0)
    return -np.partition(dips, k - 1, axis=-1)[..., :k].mean(axis=-1)


def tail_orders(rows, cells, vols, w, days):
    """TAIL, once per dial r: like `greedy_orders` (same EB mu, same eligible rows,
    same daily close-P&L correlation skip), but forward selection maximises
    sum(mu) / ES_2% of the BOOK's daily intraday dip (`_hourly_paths` summed over
    the members, min over the day's hours). Prefilter: the TAIL_TOP eligible rows
    with the best mu/sigma. Start at the best mu / own ES. {r: ordered rows}."""
    keys = sorted(rows)
    m = np.array([rows[k]["r_mean"] for k in keys])
    s2 = np.array([rows[k]["r_s2"] for k in keys])
    mu0 = float(m.mean()) if len(m) else 0.0
    tau2 = max(0.0, float(m.var(ddof=1)) - float(s2.mean())) if len(m) > 1 else 0.0
    post = {k: (mu0 + tau2 / (tau2 + s2[i]) * (m[i] - mu0) if tau2 + s2[i] > 0 else mu0)
            for i, k in enumerate(keys)}
    ix = {d: i for i, d in enumerate(days)}
    kes = max(1, math.ceil(TAIL_ES * len(days)))
    orders = {}
    for r in RISKS_CS:
        elig = [rows[k] for k in keys if _fits(rows[k], r)]
        X = np.zeros((len(days), len(elig)))
        mu = np.zeros(len(elig))
        for j, row in enumerate(elig):
            c = cells[row["file"]]
            pn = _pnl(_window_trades(c, w), c["spec"], vols.get(c["symbol"], {}), row["k"], r)
            for x, p, _ in pn:
                i = ix.get(server_day(x))
                if i is not None:
                    X[i, j] += p
            if pn:
                mu[j] = post[row["file"]] * (sum(q for _, _, q in pn) / len(pn)) * len(pn) / len(days)
        sd = X.std(axis=0, ddof=1) if len(days) > 1 else np.zeros(len(elig))
        idx = np.nonzero(sd > 0)[0]
        if not len(idx):
            orders[r] = []
            continue
        idx = idx[np.argsort(-(mu[idx] / sd[idx]), kind="stable")[:TAIL_TOP]]
        mu, n = mu[idx], len(idx)
        corr = np.corrcoef(X[:, idx], rowvar=False).reshape(n, n)
        H = _hourly_paths(cells, [elig[j] for j in idx], w, r, vols, days)
        es = np.maximum(_es(H, kes), 1e-9)
        j = int(np.argmax(mu / es))
        order, mu_sum, book = [j], mu[j], H[j].copy()
        maxc = corr[:, j].copy()
        free = np.ones(n, bool)
        free[j] = False
        while len(order) < min(max(SIZES), n):
            ok = np.flatnonzero(free & (maxc <= TAIL_MAX_CORR))
            if not len(ok):
                break
            score = (mu_sum + mu[ok]) / np.maximum(_es(book[None] + H[ok], kes), 1e-9)
            j = int(ok[int(np.argmax(score))])
            order.append(j)
            mu_sum = mu_sum + mu[j]
            book += H[j]
            maxc = np.maximum(maxc, corr[:, j])
            free[j] = False
        orders[r] = [dict(elig[idx[j]], metric=round(float(mu[j]), 4)) for j in order]
    return orders


def _book_members(state, n, risk):
    if "orders" in state:
        return state["orders"].get(risk, [])[:n]
    return [m for m in state["chosen"] if _fits(m, risk)][:n]


def _variant(method, stop):
    return method + (f"-stop{int(stop)}" if stop else "")


def _state_jobs(key, state):
    """(method, window, n, r) -- plus "stop250" for the daily-stop variant, whose
    unit therefore differs; a no-stop job is the same tuple as before the stop
    existed, so its unit id (and any finished result) is unchanged."""
    method, w = key.split("|")
    if "orders" in state:
        sizes = {r: len(o) for r, o in state["orders"].items()}
    else:
        sizes = {r: sum(_fits(m, r) for m in state["chosen"]) for r in RISKS_CS}
    cells = sorted(((n, r) for r in RISKS_CS if sizes.get(r)
                    for n in ({n for n in SIZES if n < sizes[r]} | {sizes[r]})),
                   key=lambda j: (-j[0], j[1]))
    return [(method, w, n, r) + (() if stop is None else (f"stop{int(stop)}",))
            for stop in STOPS for n, r in cells]


#: worker state: ONE (method, window) state at a time, loaded when a job needs it
_W = {"key": None}


def _init(paths):
    _W["paths_of"] = paths


def _state(key):
    if _W["key"] != key:
        for name in [k for k in _W if k not in ("paths_of", "key")]:
            del _W[name]
        _W["key"] = None
        path = _W["paths_of"][key]
        with open(path if os.path.isabs(path) else os.path.join(ROOT, path), "rb") as handle:
            _W.update(pickle.load(handle))
        _W["key"] = key
    return _W


def _grid_job(job):
    method, w, n, risk = job[:4]
    extra = [str(x) for x in job[4:]]
    stop = DAILY_STOP_USD if any(x.startswith("stop") for x in extra) else None
    keep = next((float(x[4:]) for x in extra if x.startswith("keep")), 1.0)   # `--pick-keep`
    s = _state(f"{method}|{w}")
    members = _book_members(s, n, risk)
    if not members:
        return None
    fb = FastBook(members, risk, s["prep"], s["specs"], s["vols"], s["lo"], s["hi"], s["days"])
    st = fast_stressed(fb, members, s["paths"], keep=keep, stop=stop)
    return {"method": _variant(method, stop), "window": w, "n": n, "risk": risk,
            "members": len(members), **st}


def _claimed(item):
    job, unit = item
    if not twohost.claim(unit):
        return None
    got = _grid_job(job)
    twohost.finish(unit, got)
    return got


def _run_local(jobs, units, workers, state_paths):
    items, fn = ((list(zip(jobs, units)), _claimed) if units else (jobs, _grid_job))
    out = []
    with multiprocessing.get_context("spawn").Pool(max(1, min(workers, len(jobs))), _init,
                                                   (state_paths,)) as pool:
        # chunks keep a worker on one state (jobs are ordered by state)
        for i, got in enumerate(pool.imap(fn, items, chunksize=4), 1):
            out.append(got)
            if i % max(1, len(jobs) // 20) == 0:
                print(f"  grid {i}/{len(jobs)}  [main RSS {_rss_mb()} MB]", flush=True)
    return out


def _mac_grid(spec, workers):
    with open(os.path.join(ROOT, spec), "rb") as handle:
        s = pickle.load(handle)
    _run_local(s["jobs"][::-1], s["units"][::-1], workers, s["states"])
    print("twohost: Mac side finished", flush=True)


def _grid_units(jobs, states, sigs):
    return [twohost.unit_id("t5cs_grid", states[f"{j[0]}|{j[1]}"]["paths"], sigs[f"{j[0]}|{j[1]}"], *j)
            for j in jobs]


def run_grid(jobs, files, units, workers):
    """Every grid job through the fast stressed Monte Carlo, ONE queue. With
    TWOHOST_RUN the Mac takes jobs from the far end (state pickles pushed,
    claims on the board). File names carry the state sig, so a run never
    overwrites a pickle another run's workers are reading."""
    try:
        if not twohost.enabled():
            return _run_local(jobs, None, workers, files)
        rel = {k: os.path.relpath(p, ROOT).replace(os.sep, "/") for k, p in files.items()}
        tag = hashlib.md5("|".join(units).encode()).hexdigest()[:12]
        spec = os.path.join(CACHE, f"_grid_spec_{tag}.pkl")
        with open(spec, "wb") as handle:
            pickle.dump({"jobs": jobs, "units": units, "states": rel}, handle)
        twohost.push([*files.values(), spec])
        twohost.start_mac("new_sandbox.the5ers_combined_strategies",
                          ["_grid", os.path.relpath(spec, ROOT).replace(os.sep, "/")], f"t5cs_grid_{tag}.log")
        _run_local(jobs, units, workers, rel)
        got = twohost.collect(units)
        return [got[u] for u in units]
    finally:
        pass                     # state pickles are kept: `canon` re-dials the sealed state


def _pick_key(c):
    return (c["median_days"] if c["median_days"] is not None else float("inf"),
            c["expected_days"] or float("inf"), -c["pass"], -c["members"])


def pick(grid, floor):
    """THE PICK RULE: stressed pass >= floor -> fewest median days -> fewest expected
    -> higher pass -> more members. None meets the floor: the highest pass, flagged."""
    ok = [c for c in grid if c["pass"] >= floor]
    if ok:
        return min(ok, key=_pick_key), False
    return (max(grid, key=lambda c: (c["pass"], -_pick_key(c)[0])), True) if grid else (None, True)


def _score_job(p):
    prep = {k: window_prep(load_A(a), p["w"]) for k, a in p["apaths"].items()}
    return p["tag"], book_table(p["members"], p["risk"], prep, p["specs"], p["vols"],
                                p["lo"], p["hi"], p["days"], p["paths"], keeps=(1.0, 0.5), stop=p["stop"])


def _short(s):
    return (f"{s['pass']:5.1f}% (max {s['max']:4.1f} daily {s['daily']:4.1f}) "
            f"{str(s['median_days']):>4}d exp {str(s['expected_days']):>6}")


def _state_file(key, sig):
    return os.path.join(CACHE, f"_state_{key.replace('|', '_')}_{sig}.pkl")


def book(workers, paths, fold_paths, floor_override=None, pick_keep=1.0, floor_rule=None):
    bpath = os.path.join(CACHE, "baseline.json")
    if not os.path.exists(bpath):
        raise SystemExit("no baseline.json in the cache; run `baseline` first (the pick's floor)")
    with open(bpath, encoding="utf-8") as handle:
        base = json.load(handle)
    floor = canon_floor = base["tables"]["in-sample"]["sym alive 50%"]["pass"]
    if floor_override is not None:
        print(f"pick floor set by the user: {floor_override}% (old book in-sample sym alive 50% = {canon_floor}%)")
        floor = float(floor_override)
    _stage("book: load logs (compact)")
    cells, vols, all_days, n_cands = load_compact()
    _stage("logs loaded")
    if not cells:
        raise SystemExit("no logs; run `logs` first")
    assert all(t["exit_ts"] < _stamp(IS_HI) for c in cells.values() for t in c["IS"]), "IS trade exits >= 2026"
    print(f"{len(cells)} of {n_cands} candidates (both folders) have logs; everything below reads "
          f"trades of {IS_LO} .. {IS_HI} only; pick floor {floor}%", flush=True)
    days = {w: _window_days(all_days, w) for w in WINDOWS}
    _stage("state units (membership)")
    built = build_states(cells, vols, all_days, workers)
    _stage("states built")
    states, sigs, jobs, files = {}, {}, [], {}
    for w in BOOK_WINDOWS:
        for method in METHODS:
            key = f"{method}|{w}"
            st = {k: v for k, v in built[key].items() if k in ("chosen", "orders")}
            mem = st.get("chosen") or [m for o in st["orders"].values() for m in o]
            used = sorted({m["file"] for m in mem})
            sigs[key] = hashlib.md5(json.dumps(
                st.get("chosen") and [[m["file"], m["k"]] for m in st["chosen"]]
                or {str(r): [[m["file"], m["k"]] for m in o] for r, o in st["orders"].items()},
                sort_keys=True).encode()).hexdigest()[:12]
            states[key] = {**st, "lo": _window(w)[0], "hi": _window(w)[1], "days": days[w],
                           "paths": paths if w == "full" else fold_paths}
            files[key] = _state_file(key, sigs[key])
            if not os.path.exists(files[key]):
                with open(files[key] + ".tmp", "wb") as handle:
                    pickle.dump({**states[key], "prep": {k: window_prep(load_A(cells[k]["Apath"]), w) for k in used},
                                 "specs": {k: cells[k]["spec"] for k in used},
                                 "vols": {s: vols[s] for s in {cells[k]["symbol"] for k in used} if s in vols}},
                                handle, protocol=5)
                os.replace(files[key] + ".tmp", files[key])
            jobs += [j + (f"keep{pick_keep:g}",) if pick_keep != 1 else j for j in _state_jobs(key, states[key])]
            size_ = len(st["chosen"]) if "chosen" in st else max((len(o) for o in st["orders"].values()), default=0)
            print(f"  {key}: {built[key]['rows']} rows -> {size_} "
                  f"{'admitted' if 'chosen' in st else 'in the longest order'} ({built[key]['secs']} s)",
                  flush=True)
            if built[key].get("eb"):
                e = built[key]["eb"]
                print(f"    eb prior: mu0 {e['mu0']:.4f}, tau2 {e['tau2']:.5f} from {e['pairs']} rows with "
                      f">= {MIN_IS_TRADES} trades in each half (greedy's method-of-moments tau2 "
                      f"{e['mom_tau2']:.5f})", flush=True)
    units = _grid_units(jobs, states, sigs)
    print(f"grid: {len(jobs)} (variant, window, n, r) units -- {len(VARIANTS)} variants, "
          f"{fold_paths:,} paths in a fold window, {paths:,} on full"
          + (f"; pick_keep {pick_keep:g} (every pick's stressed MC keeps {pick_keep:.0%} of each "
             f"sleeve's fit-window mean R)" if pick_keep != 1 else ""), flush=True)
    _stage("grid start")
    grid = [c for c in run_grid(jobs, files, units, workers) if c]
    _stage("grid done")
    by = {}
    for c in grid:
        by.setdefault(f"{c['method']}|{c['window']}", []).append(c)
    cv = {}
    winner = METHODS[0]
    if CV_FOLDS:
        # --- the cross-check: fit one year, score the other ---------------------- #
        picks, payloads = {}, []
        for method, stop in VARIANTS:
            v = _variant(method, stop)
            for fit, out in CV_FOLDS:
                best, flagged = pick(by.get(f"{v}|{fit}", []), floor)
                picks[(v, fit)] = (best, flagged)
                if best is None:
                    continue
                members = _book_members(states[f"{method}|{fit}"], best["n"], best["risk"])
                for side, w in (("in", fit), ("out", out)):
                    files_ = {m["file"] for m in members}
                    payloads.append({"tag": (v, fit, side), "members": members, "risk": best["risk"],
                                     "apaths": {k: cells[k]["Apath"] for k in files_}, "w": w,
                                     "specs": {k: cells[k]["spec"] for k in files_},
                                     "vols": {s: vols[s] for s in {m["symbol"] for m in members} if s in vols},
                                     "lo": _window(w)[0], "hi": _window(w)[1], "days": days[w], "paths": paths,
                                     "stop": stop})
        print(f"\nscoring {len(payloads)} fold books (in-year and out-year, {paths:,} paths)", flush=True)
        with multiprocessing.get_context("spawn").Pool(max(1, min(workers, len(payloads) or 1))) as pool:
            scored = dict(pool.imap_unordered(_score_job, payloads))
        del payloads
        _stage("out-year scoring done")
        cv = {}
        for method, stop in VARIANTS:
            v = _variant(method, stop)
            print(f"\n== {v}")
            outs = []
            for fit, out in CV_FOLDS:
                best, flagged = picks[(v, fit)]
                if best is None:
                    print(f"  fit {fit}: no grid cell")
                    continue
                i, o = scored[(v, fit, "in")], scored[(v, fit, "out")]
                outs.append(o)
                print(f"  fit {fit} -> {best['n']} @ {best['risk']} ({best['members']} sleeves), stressed "
                      f"{_short(best)}{'  FLAGGED: below the floor' if flagged else ''}")
                for label in ("edge kept 100%", "edge kept 50%", "sym alive 50%"):
                    print(f"    {label:16} in {fit}: {_short(i[label])}   out {out}: {_short(o[label])}")
            exp = [o["edge kept 50%"]["expected_days"] for o in outs]
            score = (sum(e if e is not None else float("inf") for e in exp) / len(exp)) if len(exp) == len(CV_FOLDS) else float("inf")
            cv[v] = {"score": score, "out_pass50": sum(o["edge kept 50%"]["pass"] for o in outs) / max(1, len(outs)),
                     "folds": {fit: {"n": picks[(v, fit)][0] and picks[(v, fit)][0]["n"],
                                     "risk": picks[(v, fit)][0] and picks[(v, fit)][0]["risk"],
                                     "flagged": picks[(v, fit)][1], "stressed": picks[(v, fit)][0],
                                     "in": scored.get((v, fit, "in")), "out": scored.get((v, fit, "out"))}
                               for fit, _ in CV_FOLDS}}
            print(f"  CV score (mean out-year edge-50% expected days): {score:g}; mean out-year 50% pass "
                  f"{cv[v]['out_pass50']:.1f}%")
        names = [_variant(m, s) for m, s in VARIANTS]
        winner = min(names, key=lambda m: (cv[m]["score"], -cv[m]["out_pass50"]))
        print(f"\nCV table (lower is better):")
        for m in sorted(names, key=lambda m: (cv[m]["score"], -cv[m]["out_pass50"])):
            o = [cv[m]["folds"][f]["out"]["edge kept 50%"] for f, _ in CV_FOLDS if cv[m]["folds"][f]["out"]]
            fails = (f"  out 50% max {sum(x['max'] for x in o) / max(1, len(o)):4.1f}% daily "
                     f"{sum(x['daily'] for x in o) / max(1, len(o)):4.1f}%")
            print(f"  {m:24} {cv[m]['score']:>8g}  out 50% pass {cv[m]['out_pass50']:5.1f}%{fails}"
                  f"{'   <- chosen' if m == winner else ''}")
    cv_winner = winner
    if FINAL_METHOD:
        print(f"\nfinal method pre-registered: {FINAL_METHOD} (the CV above is reported, not used to choose; "
              f"the CV pick would be {winner})", flush=True)
        winner = FINAL_METHOD
    # --- the final book: the CV winner on all of 2024-25 --------------------- #
    _stage("final: the CV winner on full IS")
    ref, ref_flag = pick(by.get("live-ladder|full", []), floor)
    if ref:
        print(f"\nreference, the live rule (live-ladder) on full IS: {ref['n']} @ {ref['risk']} "
              f"({ref['members']} sleeves) stressed {_short(ref)}{'  FLAGGED' if ref_flag else ''}")
    wmethod, wstop = next((m, s) for m, s in VARIANTS if _variant(m, s) == winner)
    key = f"{winner}|full"
    final = [c for c in by.get(key, []) if c["pass"] >= floor]
    if not final:
        print(f"\nNO SEAL: {winner} has no full-IS cell with stressed pass >= {floor}%; frontier:")
        for c in sorted(by.get(key, []), key=lambda c: -c["pass"])[:10]:
            print(f"  {c['n']} @ {c['risk']}: {_short(c)}")
        return
    best = min(final, key=_pick_key)
    members = _book_members(states[f"{wmethod}|full"], best["n"], best["risk"])
    fl = {m["file"] for m in members}
    table = book_table(members, best["risk"], {k: load_A(cells[k]["Apath"]) for k in fl}, {k: cells[k]["spec"] for k in fl},
                       vols, _window("full")[0], _window("full")[1], days["full"], paths, stop=wstop)
    print(f"\nFINAL ({winner}, full IS): {len(members)} sleeves @ risk {best['risk']} (n {best['n']}): "
          f"stressed {_short(best)}" + (f"  [pick_keep {pick_keep:g}]" if pick_keep != 1 else ""))
    print(f"IS {IS_LO} .. {IS_HI}, {paths:,} paths\n{HEAD}")
    for label, row in table.items():
        print(line(label, row))
    print(f"old The5ers book {base['canon']} in-sample (baseline)\n{HEAD}")
    for label, row in base["tables"]["in-sample"].items():
        print(line(label, row))
    print(f"\n{'sleeve':46}{'source':38}{'k':>3}{'metric':>11}{'IS ret %':>10}{'trades':>8}{'minlot $':>10}")
    for m in members:
        print(f"{m['pool_file'][:-5]:46}{m['source_pool']:38}{m['k']:>3.0f}{m['metric']:>11.3f}{m['return']:>10.1f}"
              f"{m['trades']:>8}{m['minlot_usd']:>10.2f}")
    lst = [f"{m['pool_file']}|{m['folder']}|{m['source_pool']}|{m['k']:g}" for m in members]
    ident = {"members": lst, "risk": best["risk"], "method": winner}
    if pick_keep != 1 or POOL_MODE:
        ident.update(pick_keep=pick_keep, pool=POOL_MODE or "combined")
    seal_id = hashlib.sha256(json.dumps(ident, sort_keys=True).encode()).hexdigest()[:12]
    rule = RULE_TEXT
    if POOL_MODE == "all":
        rule += " " + ALL_RULE
    if pick_keep != 1:
        rule += (f" PICK_KEEP {pick_keep:g} (pre-registered 2026-11-22, before any 2026 look of this "
                 f"pool): every pick reads the stressed Monte Carlo with keep = {pick_keep:g} (each sleeve "
                 f"keeps {pick_keep:.0%} of its fit-window mean R AND each symbol is a dud in half of 10 "
                 f"draws); floor unchanged.")
    if wmethod.startswith("eb"):
        rule += " " + EB_RULE
    seal = {"id": seal_id, "sealed_at": _now(), "rule": rule, "chosen_on": [IS_LO, IS_HI],
            "paths": paths, "fold_paths": fold_paths, "floor": floor,
            "floor_rule": (floor_rule if floor_rule is not None else
                           f"set by the user before any 2026 look: {floor}% stressed pass"
                           if floor_override is not None else
                           f"the old The5ers book's in-sample sym-alive-50% pass ({canon_floor}%)"),
            "candidates": n_cands, "method": winner, "base_method": wmethod, "stop": wstop,
            **({"pick_keep": pick_keep} if pick_keep != 1 else {}),
            **({"pool": POOL_MODE, "pool_rule": ALL_RULE} if POOL_MODE == "all" else {}),
            **({"eb_prior": built[f"{wmethod}|full"].get("eb")} if wmethod.startswith("eb") else {}),
            **({"final_method_rule": f"pre-registered before any 2026 look: {FINAL_METHOD}; CV reported only "
                                     f"(its own choice: {cv_winner})"} if FINAL_METHOD else {}),
            "constants": {"daily_stop_usd": DAILY_STOP_USD, "tail_es": TAIL_ES, "tail_top": TAIL_TOP,
                          "tail_max_corr": TAIL_MAX_CORR, "greedy_shrink": GREEDY_SHRINK,
                          "greedy_max_corr": GREEDY_MAX_CORR},
            "cv": cv, "n": best["n"], "risk": best["risk"], "stressed": best,
            "reference_live_ladder": ref, "is_table": table, "grid_full": by.get(key),
            "state_file": os.path.abspath(files[f"{wmethod}|full"]),
            "members": [{"key": m["file"], "file": m["pool_file"], "folder": m["folder"],
                         **{k: m[k] for k in ("source_pool", "k", "symbol", "family", "bar", "metric",
                                              "return", "trades", "minlot_usd")}} for m in members]}
    # one file per seal; seal.json = the latest (`test` reads it unless --seal)
    for name in (f"seal_{seal_id}.json", "seal.json"):
        with open(os.path.join(CACHE, name), "w", encoding="utf-8") as handle:
            json.dump(seal, handle, indent=2, default=str)
    print(f"\nsealed {seal_id} -> {os.path.join(CACHE, f'seal_{seal_id}.json')} (and seal.json)")
    _stage("final done")


# =========================================================================== #
# test: 2026, once per seal
# =========================================================================== #

def _tested(seal_id, suffix=""):
    """This seal's earlier look at 2026, if any (test_<id>.json, or a test.json
    written before 11-18 for it); with `suffix` (a --window) test_<id>_<LO>_<HI>.json."""
    for name in ((f"test_{seal_id}{suffix}.json",) if suffix else (f"test_{seal_id}.json", "test.json")):
        path = os.path.join(CACHE, name)
        if os.path.exists(path):
            with open(path, encoding="utf-8") as handle:
                prev = json.load(handle)
            if prev.get("seal") == seal_id:
                return prev
    return None


def real_starts(rows):
    """Every day of `rows` (The5ers day rows, in order) as a real High Stakes
    start: step 1 (`walk`, +10%) from that day, step 2 (fresh $5,000, +5%) from
    the day after step 1 passed. No RNG, no blocks; rows running out = unfinished."""
    res = []
    for s in range(len(rows)):
        i, total, out = s, 0, None
        for target in STEP_TARGETS:
            out, used, _, _ = walk(iter(rows[i:]), target)
            total += used
            i += used
            if out != "pass":
                break
        res.append(("unfinished" if out in ("open", "stuck") else out, total))
    won = sorted(d for o, d in res if o == "pass")
    return {"starts": len(res),
            "counts": {k: sum(o == k for o, _ in res) for k in ("pass", "max", "daily", "inactive", "unfinished")},
            "median_days": won[len(won) // 2] if won else None}


def _window_extra(fb, rows):
    """--window extras: realised P&L of the book's trades entered in the window
    ($, % of $5,000, closed max dd %, trades, $ per exit week) and the real-history starts."""
    pnl = fb._marks([0.0] * len(fb.mean_r))[0]
    xo = np.lexsort((pnl, fb.X))
    bal = peak = ACCOUNT
    dd, weeks = 0.0, {}
    for x, p in zip(fb.X[xo].tolist(), pnl[xo].tolist()):
        bal += p
        peak = max(peak, bal)
        dd = max(dd, (peak - bal) / peak)
        d = datetime.fromtimestamp(x, tz=timezone.utc)
        wk = _label(x - d.weekday() * DAY)
        weeks[wk] = weeks.get(wk, 0.0) + p
    total = float(pnl.sum()) if len(pnl) else 0.0
    return {"realised_usd": round(total, 2), "realised_pct": round(100 * total / ACCOUNT, 2),
            "closed_max_dd_pct": round(100 * dd, 2), "trades": int(fb.n),
            "weeks": {k: round(v, 2) for k, v in sorted(weeks.items())}, "real_starts": real_starts(rows)}


def test(again=False, seal_id=None, window=None):
    """The sealed book on 2026 -- ONE LOOK PER SEAL ID (test_<id>.json); with
    `window` (LO, HI) on [LO, HI) only -- one look per (seal, window)."""
    spath = os.path.join(CACHE, f"seal_{seal_id}.json" if seal_id else "seal.json")
    if not os.path.exists(spath):
        raise SystemExit(f"no {os.path.basename(spath)}; run `book` first")
    with open(spath, encoding="utf-8") as handle:
        seal = json.load(handle)
    suffix = f"_{window[0]}_{window[1]}" if window else ""
    prev = _tested(seal["id"], suffix)
    if prev:
        print(f"{'this window' if window else '2026'} WAS ALREADY LOOKED AT for seal {seal['id']}: "
              f"tested at {prev['tested_at']}")
        if not again:
            raise SystemExit("refused (pass --again to print it again; it is no longer a first look)")
    with open(os.path.join(CACHE, "baseline.json"), encoding="utf-8") as handle:
        base = json.load(handle)
    # "file" = candidate key for `stressed`; seals before 11-18 hold leverage copies only
    members = [dict(m, file=m["key"]) for m in seal["members"]]
    cells, vols, all_days, _ = load_compact(("IS", "T26"), only={m["file"] for m in members})
    lo, hi = (_stamp(window[0]), _stamp(window[1])) if window else (_stamp(IS_HI), _stamp(TEST_HI))
    days = [d for d in all_days if lo <= d * DAY - SERVER_OFFSET < hi]
    missing = [m["file"] for m in members if m["file"] not in cells]
    if missing:
        raise SystemExit(f"members without logs: {missing[:5]}")
    prep = {m["file"]: _slice_arrays(cells[m["file"]]["T26"], (lo <= cells[m["file"]]["T26"]["E"])
                                     & (cells[m["file"]]["T26"]["E"] < hi)) for m in members}
    specs = {m["file"]: cells[m["file"]]["spec"] for m in members}
    last = min(cells[m["file"]]["last_ts"] for m in members)
    table = book_table(members, seal["risk"], prep, specs, vols, lo, hi, days, seal["paths"],
                       stop=seal.get("stop"))
    w_lo, w_hi = window if window else (IS_HI, TEST_HI)
    print(f"\nSEAL {seal['id']} (method {seal.get('method') or seal.get('variant') or 'live-ladder'}, {len(members)} sleeves @ "
          f"{seal['risk']}) on {'the window' if window else '2026'}: {w_lo} .. {w_hi} ({len(days)} server days; members' last bar "
          f"{_label(last)})" + ("  -- NOT A FIRST LOOK" if prev else "  -- first look"))
    print(HEAD)
    for label, s in table.items():
        print(line(label, s))
    extra = None
    if window:
        fb = FastBook(members, seal["risk"], prep, specs, vols, lo, hi, days)
        extra = _window_extra(fb, fast_rows(fb, 1.0, (), [m["file"] for m in members], seal.get("stop")))
        print(f"\nrealised (trades entered in the window, keep 100%, after the ban layer): "
              f"${extra['realised_usd']:,.2f} ({extra['realised_pct']:+.2f}% of $5,000), closed max dd "
              f"{extra['closed_max_dd_pct']:.2f}%, {extra['trades']} trades")
        for wk, v in extra["weeks"].items():
            print(f"  week of {wk} (exit): ${v:,.2f}")
        rs = extra["real_starts"]
        if rs["starts"]:
            print(f"real-history starts (every server day of the window, in order): {rs['starts']} starts -> "
                  + ", ".join(f"{k} {v}" for k, v in rs["counts"].items())
                  + f"; median days of passes {rs['median_days'] if rs['median_days'] is not None else '-'}")
    else:
        print(f"\nold The5ers book {base['canon']} on 2026 (its own test, old MC)\n{HEAD}")
        for label, s in base["tables"]["2026"].items():
            print(line(label, s))
    out = {"seal": seal["id"], "tested_at": prev["tested_at"] if prev else _now(),
           "window": [w_lo, w_hi], "first_look": not prev, "table": table,
           **({"window_extra": extra} if window else {})}
    if prev:
        out["repeated_at"] = _now()
    tpath = os.path.join(CACHE, f"test_{seal['id']}{suffix}.json")
    with open(tpath, "w", encoding="utf-8") as handle:
        json.dump(out, handle, indent=2)
    print(f"-> {tpath}")


#: THE CANON STEP, as FundedNext's (2026-11-18, seal 03230b94fe94 -> canon
#: a02fb08adb50; user: "make pass rate 80+% and similar days"): the sealed
#: method and its full-IS state unchanged, only (n, risk) re-dialled on 2026
#: (to TEST_HI) at 50% edge kept. Pick: 2026 50%-edge pass >= DIAL_PASS and
#: the 2024-25 stressed pass >= the seal's floor -> fewest 2026 50%-edge median
#: days -> higher 2026 50% pass -> more members. None -> the seal's own (n, r).
#: The dial SAW 2026: the canon's 2026 numbers are not a test.
DIAL_NS = (50, 80, 100, 125, 150, 200)
DIAL_RISKS = (0.075, 0.1, 0.15, 0.2)
DIAL_PASS = 80.0
_D = {}


def _dial_init(path):
    with open(path, "rb") as handle:
        _D.update(pickle.load(handle))


def _dial_job(p):
    mem = p["members"]
    files = {x["file"] for x in mem}
    t26 = book_table(mem, p["risk"], {f: _D["prep26"][f] for f in files}, {f: _D["specs"][f] for f in files},
                     _D["vols"], _D["lo26"], _D["hi26"], _D["days26"], p["paths"], keeps=(1.0, 0.5))
    is_s = p.get("is_stressed")
    if is_s is None:
        prep = {f: load_A(_D["apaths"][f]) for f in files}
        fb = FastBook(mem, p["risk"], prep, {f: _D["specs"][f] for f in files}, _D["vols"],
                      _D["lo_is"], _D["hi_is"], _D["days_is"])
        is_s = fast_stressed(fb, mem, p["paths"])
    return (p["n"], p["risk"]), {"t26": t26, "is_stressed": is_s, "members": len(mem)}


def canon(seal_id=None, workers=3, paths=10_000):
    """new_sandbox/results/the5ers/CANON.json, FundedNext's way: the tested seal's
    method re-dialled on 2026 (DIAL_*), then written with the dial table."""
    spath = os.path.join(CACHE, f"seal_{seal_id}.json" if seal_id else "seal.json")
    with open(spath, encoding="utf-8") as handle:
        seal = json.load(handle)
    tested = _tested(seal["id"])
    if not tested:
        raise SystemExit(f"seal {seal['id']} has no 2026 test yet; run `test` first")
    with open(seal["state_file"], "rb") as handle:
        st = pickle.load(handle)
    grid = {(c["n"], c["risk"]): c for c in (seal.get("grid_full") or [])}
    jobs, files = [], set()
    for r in sorted(set(DIAL_RISKS) | {seal["risk"]}):
        for n in sorted(set(DIAL_NS) | {seal["n"]}):
            mem = _book_members(st, n, r)
            if len(mem) < n and n != seal["n"]:
                continue
            g = grid.get((n, r))
            jobs.append({"n": n, "risk": r, "members": mem, "paths": paths,
                         "is_stressed": g if g and g.get("paths") == seal["paths"] else None})
            files |= {x["file"] for x in mem}
    del st
    sealed = {m["key"] for m in seal["members"]}
    own = [j for j in jobs if (j["n"], j["risk"]) == (seal["n"], seal["risk"])]
    assert own and {x["file"] for x in own[0]["members"]} == sealed, "state != seal"
    cells, vols, all_days, _ = load_compact(("IS", "T26"), only=files)
    lo, hi = _stamp(IS_HI), _stamp(TEST_HI)
    days26 = [d for d in all_days if lo <= d * DAY - SERVER_OFFSET < hi]
    shared = os.path.join(CACHE, f"_dial_{seal['id']}.pkl")
    with open(shared, "wb") as handle:
        pickle.dump({"prep26": {f: _slice_arrays(cells[f]["T26"], (lo <= cells[f]["T26"]["E"])
                                                 & (cells[f]["T26"]["E"] < hi)) for f in files},
                     "apaths": {f: cells[f]["Apath"] for f in files},
                     "specs": {f: cells[f]["spec"] for f in files}, "vols": vols,
                     "lo26": lo, "hi26": hi, "days26": days26,
                     "lo_is": _window("full")[0], "hi_is": _window("full")[1],
                     "days_is": _window_days(all_days, "full")}, handle, protocol=5)
    del cells
    print(f"dial: {len(jobs)} (n, risk) books of seal {seal['id']} ({seal['method']}) on 2026 "
          f"{IS_HI} .. {TEST_HI}, {paths:,} paths", flush=True)
    try:
        with multiprocessing.get_context("spawn").Pool(max(1, min(workers, len(jobs))), _dial_init,
                                                       (shared,)) as pool:
            got = dict(pool.imap_unordered(_dial_job, jobs))
    finally:
        os.remove(shared)
    floor = seal["floor"]
    table = []
    for (n, r), v in sorted(got.items(), key=lambda x: (x[0][1], x[0][0])):
        a, h, i = v["t26"]["edge kept 100%"], v["t26"]["edge kept 50%"], v["is_stressed"]
        table.append({"n": n, "risk": r, "members": v["members"], "2026_edge100": a, "2026_edge50": h,
                      "2026_sym50": v["t26"]["sym alive 50%"], "is_stressed": i,
                      "ok": h["pass"] >= DIAL_PASS and i["pass"] >= floor})
    print(f"\n{'n @ risk':14}{'members':>8}  2026 50% edge: pass / daily / max / med d   "
          f"2026 100%: pass / med d   IS stressed: pass / med d")
    for row in table:
        h, a, i = row["2026_edge50"], row["2026_edge100"], row["is_stressed"]
        print(f"{row['n']:>4} @ {row['risk']:<7}{row['members']:>8}  {h['pass']:6.1f}% {h['daily']:5.1f}% "
              f"{h['max']:5.1f}% {str(h['median_days']):>5}      {a['pass']:6.1f}% {str(a['median_days']):>5}"
              f"      {i['pass']:6.1f}% {str(i['median_days']):>5}{'   ok' if row['ok'] else ''}")
    ok = [x for x in table if x["ok"]]
    if ok:
        best = min(ok, key=lambda x: (x["2026_edge50"]["median_days"] or float("inf"),
                                      -x["2026_edge50"]["pass"], -x["members"]))
        how = (f"dial on 2026 at 50% edge: pass >= {DIAL_PASS}% and 2024-25 stressed >= {floor}% "
               f"-> fewest median days")
    else:
        best = next(x for x in table if (x["n"], x["risk"]) == (seal["n"], seal["risk"]))
        how = f"no (n, risk) met the dial rule; the seal's own {seal['n']} @ {seal['risk']} kept"
    st_members = _book_members(pickle.load(open(seal["state_file"], "rb")),
                               best["n"], best["risk"])
    lst = [f"{m['pool_file']}|{m['source_pool']}|{m['k']:g}" for m in st_members]
    canon_id = hashlib.sha256(json.dumps({"members": lst, "risk": best["risk"], "method": seal["method"]},
                                         sort_keys=True).encode()).hexdigest()[:12]
    out = {"id": canon_id, "risk": best["risk"], "n": best["n"], "method": seal["method"],
           "canon_since": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
           "previous_canon": {"id": "7ccde3bb0852", "risk": 0.1, "members": 47,
                              "file": "sandbox/results/the5ers_challenge_final.json"},
           "seal_file": os.path.relpath(spath, ROOT).replace(os.sep, "/"), "same_method_as": seal["id"],
           "module": "new_sandbox/the5ers_combined_strategies.py", "live": False,
           "live_note": "research canon only; The5ers is off live (2026-11-20)",
           "chosen_after_2026_look": bool(ok), "dial_rule": how, "dial": table,
           "seal": {k: seal[k] for k in ("id", "n", "risk", "floor", "floor_rule", "method", "stressed",
                                         "chosen_on", "rule", "cv", "is_table") if k in seal},
           "seal_test_2026": {k: tested[k] for k in ("window", "first_look", "table") if k in tested},
           "stressed_is": best["is_stressed"], "test_2026": {"edge kept 100%": best["2026_edge100"],
                                                              "edge kept 50%": best["2026_edge50"],
                                                              "sym alive 50%": best["2026_sym50"]},
           "members": [{"key": m["file"], "file": m["pool_file"],
                        **{k: m[k] for k in ("source_pool", "k", "symbol", "family", "bar", "metric",
                                             "return", "trades", "minlot_usd") if k in m}} for m in st_members]}
    with open(CANON_PATH, "w", encoding="utf-8") as handle:
        json.dump(out, handle, indent=2, default=str)
    print(f"\n{how}\ncanon {canon_id}: {len(st_members)} sleeves @ {best['risk']} ({seal['method']}, "
          f"same method and state as seal {seal['id']}) -> {CANON_PATH}")


#: `canon --as-is` (2026-11-22): the seal written as is (no re-dial)
FWD_WINDOW = ("2026-10-13", "2026-11-21")
#: T5_CS_FWD_CACHE (2026-11-22): the forward test's cache (repo-relative or absolute); unset = t5cs_fwd
FWD_CACHE = os.path.join(ROOT, os.environ.get("T5_CS_FWD_CACHE") or os.path.join(".twohost", "t5cs_fwd", "cache"))
PREVIOUS_CANON = {"id": "4ffbf7168a19", "risk": 0.025, "members": 1000,
                  "seal_file": ".twohost/t5cs_all/cache/seal_4ffbf7168a19.json",
                  "note": "greedy-ladder, pick_keep 0.5, floor 80.4, chosen on 2024-25 only; 2026 test and "
                          "forward as is",
                  "backup": ".twohost/t5cs_all/cache/CANON_4ffbf7168a19.json"}


def _rel(path):
    return os.path.relpath(path, ROOT).replace(os.sep, "/")


def canon_as_is(seal_id, out=None):
    """`canon --seal ID --as-is`: this cache's seal, its 2026 test and (when present)
    its forward test (FWD_CACHE) into CANON.json as is: no re-dial, no grid, no
    2026 choice. The CANON.json it replaces is copied to PREVIOUS_CANON["backup"] first."""
    import shutil
    spath = os.path.join(CACHE, f"seal_{seal_id}.json")
    tpath = os.path.join(CACHE, f"test_{seal_id}.json")
    fpath = os.path.join(FWD_CACHE, f"test_{seal_id}_{FWD_WINDOW[0]}_{FWD_WINDOW[1]}.json")
    for p in (spath, tpath):
        if not os.path.exists(p):
            raise SystemExit(f"canon: {p} not found")
    with open(spath, encoding="utf-8") as handle:
        seal = json.load(handle)
    with open(tpath, encoding="utf-8") as handle:
        tst = json.load(handle)
    assert seal["id"] == seal_id and tst["seal"] == seal_id
    fwd = None
    if os.path.exists(fpath):
        with open(fpath, encoding="utf-8") as handle:
            fwd = json.load(handle)
        assert fwd["seal"] == seal_id
    out = out or CANON_PATH
    if out == CANON_PATH:
        backup = os.path.join(ROOT, PREVIOUS_CANON["backup"])
        if os.path.exists(CANON_PATH) and not os.path.exists(backup):
            with open(CANON_PATH, encoding="utf-8") as handle:
                old = json.load(handle)
            assert old.get("id") == PREVIOUS_CANON["id"], f"CANON.json holds {old.get('id')}, not the expected previous canon"
            shutil.copyfile(CANON_PATH, backup)
            print(f"backup {CANON_PATH} -> {backup}")
    doc = {"id": seal["id"], "risk": seal["risk"], "n": seal["n"], "method": seal["method"],
           "canon_since": datetime.now().date().isoformat(), "previous_canon": PREVIOUS_CANON, "seal_file": _rel(spath),
           "module": "new_sandbox/the5ers_combined_strategies.py", "live": False,
           "live_note": "research canon only; The5ers is off live (2026-11-20)",
           "sealed_at": seal["sealed_at"], "rule": seal["rule"], "chosen_on": seal["chosen_on"],
           "paths": seal["paths"], "fold_paths": seal["fold_paths"], "floor": seal["floor"],
           "floor_rule": seal["floor_rule"], "candidates": seal["candidates"],
           "base_method": seal.get("base_method"), "stop": seal.get("stop"),
           "pool": ("all: every copy of new_sandbox/results/the5ers/<stop>/<signal>/<wf|ss>/the5ers/"
                    if seal.get("pool") == "all" else seal.get("pool") or "the5ers_combined (combine)"),
           "pool_rule": seal.get("pool_rule"), "pick_keep": seal.get("pick_keep", 1.0),
           "env": ({"T5_CS_POOL": "all", "T5_CS_CACHE": _rel(CACHE)} if seal.get("pool") == "all"
                   else {"T5_CS_CACHE": _rel(CACHE)})
                  | ({"T5_CS_METHOD": seal["method"]} if seal["method"] != "greedy-ladder" else {}),
           "constants": seal.get("constants"), "cv": seal.get("cv"), "stressed": seal["stressed"],
           "is_table": seal["is_table"], "chosen_after_2026_look": False,
           "note": "no 2026 choice in combine, membership, method or dial; the pool itself was screened on 2026",
           "test_2026": {"window": tst["window"], "first_look": tst["first_look"], "tested_at": tst["tested_at"],
                         "table": tst["table"]}}
    for k in ("eb_prior", "final_method_rule"):
        if seal.get(k) is not None:
            doc[k] = seal[k]
    if fwd:
        ex = fwd.get("window_extra") or {}
        doc["forward"] = {"window": fwd["window"], "first_look": fwd["first_look"], "tested_at": fwd["tested_at"],
                          "logs": _rel(FWD_CACHE), "table": fwd["table"],
                          "realised": {k: ex.get(k) for k in ("realised_usd", "realised_pct", "closed_max_dd_pct",
                                                               "trades")},
                          "weeks": ex.get("weeks"), "real_starts": ex.get("real_starts")}
    doc["members"] = seal["members"]
    with open(out + ".tmp", "w", encoding="utf-8") as handle:
        json.dump(doc, handle, indent=2, default=str)
    os.replace(out + ".tmp", out)
    with open(out, encoding="utf-8") as handle:
        back = json.load(handle)
    assert back["id"] == seal_id and len(back["members"]) == len(seal["members"])
    print(f"canon {seal_id} (as is): {len(back['members'])} members @ {back['risk']} (pick_keep "
          f"{back['pick_keep']:g}{', forward ' + ' .. '.join(back['forward']['window']) if fwd else ''}) -> {out}")


if __name__ == "__main__":
    twohost.low_priority()
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("logs", "combine", "baseline", "book", "test", "canon", "_log", "_grid", "_states"))
    parser.add_argument("rest", nargs="*")
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--paths", type=int, default=10_000)
    parser.add_argument("--fold-paths", type=int, default=4_000)
    parser.add_argument("--only")
    parser.add_argument("--floor", type=float, help="book: pick floor, stressed pass %% (default: old book in-sample sym alive 50%%)")
    parser.add_argument("--floor-rule", help="book: the seal's floor_rule text (default: from --floor / the baseline)")
    parser.add_argument("--again", action="store_true")
    parser.add_argument("--seal", help="test / canon: a seal id (default: the latest, seal.json); logs: a seal "
                                       "json PATH -> log only the groups of its members (marks this cache)")
    parser.add_argument("--pick-keep", type=float, default=1.0,
                        help="book: every pick's stressed MC keeps this share of each sleeve's fit mean R (1 = as before)")
    parser.add_argument("--seed-only", action="store_true",
                        help="logs (T5_CS_POOL=all): copy the reusable earlier logs into the cache and stop")
    parser.add_argument("--window", help="test: LO,HI -- score the seal on [LO, HI) only (one look per window)")
    parser.add_argument("--as-is", action="store_true", help="canon: write the seal + its tests as is (no re-dial)")
    parser.add_argument("--out", help=argparse.SUPPRESS)          # canon --as-is: another path (smoke tests)
    args = parser.parse_args()
    if args.command == "logs":
        logs(args.workers, args.only, args.seed_only, args.seal)
    elif args.command == "baseline":
        baseline()
    elif args.command == "book":
        book(args.workers, args.paths, args.fold_paths, args.floor, args.pick_keep, floor_rule=args.floor_rule)
    elif args.command == "test":
        test(args.again, args.seal, tuple(x.strip() for x in args.window.split(",")) if args.window else None)
    elif args.command == "_log":
        _log_child(args.rest[0])
    elif args.command == "combine":
        combine()
    elif args.command == "canon":
        if args.as_is:
            if not args.seal:
                raise SystemExit("canon --as-is needs --seal ID")
            canon_as_is(args.seal, args.out)
        else:
            canon(args.seal, args.workers, args.paths)
    elif args.command == "_states":
        _mac_states(args.rest[0], args.workers)
    elif args.command == "_grid":
        _mac_grid(args.rest[0], args.workers)
