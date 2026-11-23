"""The FundedNext $6,000 two-phase challenge book on the new_sandbox pool, built
the live book's way; the construction method chosen by a cross-check inside 2024-25.

    py -m new_sandbox.fundednext_combined_strategies logs [--workers N] [--only GLOB,GLOB]
    py -m new_sandbox.fundednext_combined_strategies baseline
    py -m new_sandbox.fundednext_combined_strategies book [--workers N] [--paths 10000] [--fold-paths 4000] [--floor PCT]
    py -m new_sandbox.fundednext_combined_strategies test [--again] [--seal ID]
    py -m new_sandbox.fundednext_combined_strategies canon --seal ID     # CANON.json from a seal + its tests, as is
    py -m new_sandbox.fundednext_combined_strategies derive --seal PARENT --consensus T [--paths 10000]
    py -m new_sandbox.fundednext_combined_strategies honest [--workers N] [--paths 10000] [--fold-paths 4000] [--selftest]

The pool was screened on 2026 (given). Everything is chosen on trades of
2024-01-01 .. 2026-01-01 only; 2026 (to 2026-10-13, the live book's data end)
is looked at ONCE PER SEAL by `test`. No 2026 field of a pool file is read.

  pool     2,134 candidates keyed `<file>@<folder>` (user 2026-11-18: both
           folders): every file of `new_sandbox/results/fundednext_combined_leverage/`
           (the live module's POOL_DIR role: its source_pool, params "B" (wf) or
           "S" (ss), k = the old `_lev`: highest whole ladder k whose 2024-2025
           drawdown is on the 10% target = `leverage.ladder_max_k`, 1.0 when no
           step is (ladder_max_k == 0), cap LEV_CAP 5), and every file of
           `new_sandbox/results/fundednext_combined/` (its OWN source_pool and
           params, k = 1). Duplicate streams are left to the gates.
  logs     one log per distinct (file, source_pool, params), 2024-01-01 ..
           2026-10-13 (CFD_OOS_END = 2026-10-13: no later bar is read), with each
           bar's worst and closing open profit (`fundednext_combined._log_child`),
           one child per group (stop protocol, package, symbol, bar, window); a
           1x copy identical to its leverage copy shares that log, a differing
           one is logged in a `__1x` group (the leverage groups keep their names
           and sidecars); a `broker-signal/...` copy runs with CFD_BROKER_SIGNALS=1
           in a `__bsig` group (2026-11-18 check: its stamps land on the vendor
           logs' New York timeline, 97-99% identical entries on shared cells).
           1m groups run on the PC only. FundedNext, $6,000, live rules
           (`cfd_engine.WF_ENV`), CFD_BROKER_STOPS=1 for a `broker-stop/...`
           source pool, CFD_STRATEGIES=strategies_2 (+ CFD_WARMUP_FROM=2022, as
           its searches and replays ran). CFD_PROTOCOL only names output folders,
           never a backtest, so it is not set. Stamps moved to real New York at
           load (`_shift_hours`, the 11-15 fix). FAITHFUL CHECK per candidate vs
           its own file: leverage copy vs broker_1x["2024-2025"], 1x copy vs its
           in_sample block (trades, return %).
  baseline the live book (seal f61f9b946b90, 50 @ 0.03; research canon until 11-18) on the OLD code and its
           cached states (child process): edge kept 100/75/50/25/0% and sym alive
           50% on 2024-2025 and 2026-01-01..2026-10-13, plus the MC PARITY CHECK.
  book     PRE-REGISTERED (the full text is RULE_TEXT, copied into the seal).
           METHODS x leverage {ladder: the row's k; flat: k = 1} = 8 states:
             live    rank by return % at k, gates down_rho <= 0.50 / loss_lift
                     <= 1.60 (the live rule);
             sharpe  rank by the sleeve's daily Sharpe (fixed-$6,000 server-day
                     P&L, k-invariant), same gates;
             greedy  per dial r: forward selection on the WHOLE book's shrunk
                     Sharpe (median days ~ 1 / book Sharpe^2): EB posterior mean
                     R per row (prior over rows with >= 10 trades), covariance of
                     daily $ P&L at the row's lots with its correlation shrunk
                     50% toward the mean pairwise correlation, start at the best
                     mu/sigma, add the row maximising sum(mu)/sqrt(w'Sw), skip
                     corr > 0.9, to max(SIZES); no gates;
             tail    as greedy (same EB mu, same eligible rows) but the objective
                     is sum(mu) / ES_2% of the book's daily intraday dip: per
                     row and server day an hourly server-clock path (realised $
                     of trades closed so far that day + each open position's
                     worst mark in the hour, at the row's lots for (k, r)); the
                     book's dip = min over the hours of the summed path (capped
                     at 0); ES_2% = mean of the worst 2% of the window's server
                     days. Prefilter: the TAIL_TOP = 1,000 eligible rows with the
                     best EB mu/sigma; skip corr > 0.9 on daily close P&L; start
                     at the best mu / own ES; to max(SIZES).
           The DAILY STOP $250 (built, verified, OFF: STOPS = (None,), so the
           run has 8 variants = the 8 states; turning it on adds "-stop250"):
           $250 under the day's reference (closed balance at the server
           rollover, FundedNext's daily-loss reference); at the first stamp where
           the book with every open position at its worst mark is <= reference -
           250 every open position closes at that worst mark and no trade opens
           until the next rollover; the day's dip is the low actually reached.
           Membership is chosen without the stop (a stop variant reuses its
           method's state; its grid units carry "stop250").
           All: >= 10 fit-window trades, minimum lot <= 1.5x the ask, n in SIZES
           x risk in RISKS + {0.025, 0.035, 0.04}, STRESSED Monte Carlo
           (`fundednext_combined.stressed`, on the fast replay), one (n, risk)
           for both phases.
           PICK RULE: stressed pass >= the floor (the canon's 2024-25
           sym-alive-50% pass from baseline.json, or `--floor PCT` set by the
           user, recorded in the seal) -> fewest stressed median days -> fewest
           expected days -> higher pass -> more members.
           METHOD CHOICE BY CROSS-CHECK INSIDE 2024-25: fit 2024 / score 2025 and
           fit 2025 / score 2024; everything in a fold from the fit year only
           (ranking, gates, EB prior, covariance, tail paths, ladder k = highest
           whole k <= 5 with fit-year closed dd <= 10%, floor 1; 1x copies k = 1);
           (n, r) by the pick rule on the fit year (none above the floor: highest
           pass, FLAGGED); the book scored on the other year (edge kept 100% /
           50% and stressed, 10,000 paths). CV score = mean out-year edge-50%
           expected days with retries, ties -> higher mean out-year 50% pass.
           FINAL: the CV-best variant on all of 2024-25 (ladder k = the file
           rule), (n, r) by the pick rule (none above the floor -> no seal); the
           live rule's (live-ladder) full-IS pick printed as a reference.
           Grid units = variant x window (2024 / 2025 / full) x n x r in ONE
           twohost queue (fold windows --fold-paths 4,000, full --paths 10,000);
           one state pickle per (method, window) named by its member sig, loaded
           by a worker when needed. A no-stop unit keeps the id it had before the
           stop variants existed, so finished units are reused.
           THE FAST REPLAY: `size` + `day_rows` + `dud` + `stressed` rebuilt on
           numpy with the same operations in the same order -- every day row is
           bit-for-bit the Python one (checked on real books); the Monte Carlo
           and its RNG stream are untouched. The main process keeps only compact
           arrays (no full trade logs).
           Writes seal_<id>.json and seal.json (the latest).
  test     the sealed book (seal.json, or --seal ID) on 2026-01-01..2026-10-13:
           edge kept 100/75/50/25/0% (each sleeve's own 2026 mean R) and sym
           alive 50%, next to the baseline's 2026 rows -> test_<id>.json. A
           seal's second look is refused unless --again (printed as such).
  FN_CS_POOL=all (2026-11-22; unset = everything above, unchanged): the pool is
           EVERY cell of the 16 folders new_sandbox/results/fundednext/<stop>/
           <signal>/<wf|ss>/<fundednext|leveraged_fundednext>/ (ALL_RULE):
           source_pool from the path, params ss -> S / wf -> B, the fundednext
           copy at k 1, the leveraged copy at its 2024-2025 ladder k (`_lev`);
           one log per (file, source_pool, params), groups split by protocol
           (`__wf` / `__ss`). `logs` first copies every row already logged in
           FN_CS_SEED (default .twohost/fncs_logs/cache, read only) with the same
           file, source_pool, package and params (whole groups, or a
           `<group>.seed.pkl` its child merges); `logs --seed-only` stops there.
           `book --pick-keep K` (K = 0.5 pre-registered 2026-11-22): every pick's
           stressed Monte Carlo keeps K of each sleeve's fit-window mean R (and
           each symbol a dud in half of 10 draws); recorded in the seal.
           FN_CS_STATE_WORKERS caps concurrent state units per host.
  honest   HONEST ROLLING CANON (pre-registered 2026-11-22, before any
           honest-track number was seen; the full text is HONEST_RULE_TEXT,
           copied into every output json, with HONEST_RULE_NOTES):
           - UNIVERSE: every FundedNext wf cell sealed in either fold (FN_HC_POOL),
             as COPIES: copy A = fold-A params (fit on 2024), unseen from F_A =
             2025-01-01; copy B = fold-B params (fit on 2024-2025), unseen from
             F_B = 2026-01-01. Key `<file>#A` / `<file>#B`. A copy's trades
             entered before its F are never read. Vendor signals, FundedNext
             fills, non-broker stops, live rules (as logged).
           - DATA CUT at 2026-10-13 (HC_END_CAP, env FN_HC_END), as the canon;
             nothing after it is read: END = min(the day after the last server
             day in the logs, 2026-10-13); at load every trade exiting at/after
             END, every mark, close and server day at/after END is dropped
             (vols from earlier closes only), asserted.
           - ROUNDS: cutoffs C = the 1st of every month < END, 2025-07-01 ..
             2026-10-01 (16 traded rounds; the last runs [2026-10-01, END)),
             plus a FINAL cutoff at END (sealed, not traded). Env FN_HC_ROUNDS
             (comma list) may override the cutoff list for tests only.
           - AT A CUTOFF C, only trades with exit_ts < C are read. A copy is
             ELIGIBLE when F <= C - 6 months. Its window W = [max(F, C - 12
             months), C): trades with W.lo <= entry_ts and exit_ts < C.
           - SCREEN on W (the canon's export gate without the shift test): >= 30
             trades; t = mean(R) / (sd(R) / sqrt(n)) >= 1.0 with R = points /
             distance (distance > 0); return % at 1x on fixed $6,000
             (`_closed(_pnl(trades, spec, vol, 1.0, 1.0))[0]`) > 0; profit factor
             of those $ P&L (sum wins / |sum losses|) >= 1.05.
           - ROWS: as `window_rows(..., leverage="ladder")` but on W: k =
             `_fold_k(W trades)` (highest whole k <= 5 with W closed dd <= 10%,
             floor 1), ret1/return/trades/sharpe/r_mean/r_s2/minlot_usd computed
             on W and W's server days. `folder` = "honest", `pool_file` = the
             cell file, `source_pool` = "fn_any/" + copy.
           - MEMBERSHIP: `greedy_orders` logic unchanged (EB posterior mean R
             with prior over the round's screened rows, covariance of daily $
             P&L at the row's lots with correlation shrunk 50% toward the mean,
             start at best mu/sigma, add the row maximising sum(mu)/sqrt(w'Sw),
             skip corr > 0.9, to max(SIZES) = 1000) over W and W's server days,
             for every r in RISKS_CS (12 dials 0.005 .. 0.2).
           - DIAL: every (n in SIZES with n <= order length, r in RISKS_CS):
             members = orders[r][:n]; `fast_stressed` on W (prep = each member's
             W trades with marks, W's server days), `--fold-paths` paths
             (default 4,000), STRESS_SEED 7000. PICK: `pick(grid, floor)` (floor
             = baseline.json 2024-2025 sym alive 50% pass, FN_HC_BASELINE;
             stressed pass >= floor -> fewest median days -> fewest expected ->
             higher pass -> more members; none above the floor -> highest pass,
             FLAGGED but still traded).
           - TRADE: the picked book's members' trades with entry_ts in [C, next
             cutoff) at their k and the picked r; open trades run to their own
             exit. The last traded round runs to END.
           - SCORE (once): the joined AUTO track (ONE FastBook of per-round
             pieces: per-member risk / entry window) and the fixed-dial FRONTIER
             tracks (n in 50/100/200/300/500 x r in RISKS_CS, no pick) on TRACK =
             2025-07-01..END and Y26 = 2026-01-01..END: Monte Carlo `--paths` (10,000) and, for AUTO, every
             real-history start (`_phase`'s checks on the actual day rows in
             order) and the per-month realised $ / closed dd.
           Inputs: FN_HC_LOGS (default .twohost/hc_logs/cache: `fundednext_combined
           logs` group pickles `<fold>_<symbol>_<bar>_<window>.pkl`, made with
           FN_NS_FOLDS=any FN_NS_FROZEN=1; stamps moved to real New York with
           `_shift_hours`), FN_HC_POOL (default .twohost/fn_any/pool), FN_HC_ONLY
           (comma symbols, tests only). Copies' trades with marks are kept on disk
           (CACHE/honest_prep/), the main process holds marks-free arrays only.
           Memberships: one local unit per cutoff; the dial grid: one twohost
           queue of (round, n, r) units (state files self-contained, pushed by the
           lead), finished units reused. Writes CACHE/honest_<rulehash>.json and
           CACHE/honest_seal_<id>.json (the END book); never CANON.json. The
           AUTO 2026 table prints next to the research canon's own 2026 table
           (read only from new_sandbox/results/fundednext/CANON.json, key
           test_2026), labelled with CANON_LABEL.
  derive   (2026-11-23) a seal's members and dial + the CONSENSUS RULE, no
           re-pick: `derive --seal PARENT --consensus T [--paths 10000]`. A
           member's trade runs only if, at its entry, >= T distinct OTHER
           strategies (one strategy file counts once) hold an open position in
           the same signed direction in its correlated group (CONSENSUS_GROUPS =
           The5ers' CORRELATED, pre-registered 2026-11-08; other symbols alone),
           counted on every member's raw signals (`consensus_prep`). Prints the
           parent and the derived IS stressed MC + table side by side and writes
           seal_<id>.json / seal.json ("parent", "consensus", CONSENSUS_RULE,
           CONSENSUS_EVIDENCE). `test` applies a seal's "consensus" rule to the
           window's trades; `canon` carries it. The prep arrays now hold each
           trade's "side" (PREP_VERSION "side1" in the prep file name, so the
           IS arrays are rewritten once); FN_CS_FWD_CACHE overrides FWD_CACHE.

Caches: FN_CS_CACHE (default %TEMP%/fn_combined_strategies); with TWOHOST_RUN it
must be repo-relative (default `.twohost/<run>/cache`). Two hosts:

    TWOHOST_RUN=fncs_logs TWOHOST_MAC=... \\
    TWOHOST_PUSH="new_sandbox/results/fundednext_combined new_sandbox/results/fundednext_combined_leverage" \\
    bash new_sandbox/twohost_run.sh fncs_logs <pc workers> <mac workers> new_sandbox.fundednext_combined_strategies logs
    TWOHOST_RUN=fncs_book TWOHOST_MAC=... FN_CS_CACHE=.twohost/fncs_logs/cache \\
    py -m new_sandbox.fundednext_combined_strategies book --workers N   # PC only; starts the Mac's side

Tables (the user's FN report format): pass %, max-loss fail %, daily fail %,
median days, p90 days, expected days with retries, deepest $ p50 / p95 on
passing paths.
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
    sys.modules.setdefault("new_sandbox.fundednext_combined_strategies", sys.modules[__name__])

# helpers only: its own CACHE / POOL globals are never used here
from new_sandbox import fundednext_combined as fc  # noqa: E402
from new_sandbox import twohost  # noqa: E402

if fc.BROKER != "fundednext":
    raise SystemExit("FN_NS_BROKER must be unset (fundednext) for this module")

from new_sandbox.fundednext_combined import (  # noqa: E402,F401
    ACCOUNT, DAY, GATE_LIFT, GATE_RHO, LEV_CAP, OVERSHOOT_MAX, PASS_TOLERANCE, RISKS,
    SERVER_OFFSET, SIZES, _fits, _shift_hours, _stamp, daily_multipliers, day_rows,
    down_rho, dud, loss_lift, mc_paths, mc_stats, minlot_usd, server_day, size, stressed)

POOL = os.path.join(ROOT, "new_sandbox", "results", "fundednext_combined_leverage")
POOL_1X = os.path.join(ROOT, "new_sandbox", "results", "fundednext_combined")
LEV_FOLDER, ONE_FOLDER = "fundednext_combined_leverage", "fundednext_combined"
IS_LO, IS_HI = "2024-01-01", "2026-01-01"
#: FN_CS_TEST_HI moves the log end past 10-13 (use its own FN_CS_CACHE); unset = the sealed 10-13 logs
TEST_HI = os.environ.get("FN_CS_TEST_HI") or "2026-10-13"
#: the research canon since 2026-11-22 (seal 36d3b1fd2ef5: FN_CS_POOL=all, greedy-ladder 250 @ 0.04,
#: --pick-keep 0.5, .twohost/fncs_all/cache; no 2026 choice in combine, membership, method or dial;
#: written by `canon --seal`). Before it: a02fb08adb50 (200 @ 0.075, n/risk chosen after the 2026
#: look; backup .twohost/fncs_logs/cache/CANON_a02fb08adb50.json). The LIVE account still trades
#: BASELINE_ID until a live port.
CANON_ID, CANON_RISK = "36d3b1fd2ef5", 0.04
CANON_LABEL = (f"canon {CANON_ID} 2026 (pool screened on 2026; no 2026 choice in combine, membership, "
               f"method or dial)")
#: the yardstick `baseline` replays on the old code: the oct-21 live book
BASELINE_ID, BASELINE_RISK = "f61f9b946b90", 0.03
BASELINE_FILE = os.path.join(ROOT, "sandbox", "results", "fundednext_challenge_canon.json")   # still f61f9b946b90 (live)
OLD_STATE = os.path.join(ROOT, "sandbox", ".cache", "fundednext_challenge_test_{}.pkl")
EDGE_KEPT = (1.0, 0.75, 0.5, 0.25, 0.0)
MIN_IS_TRADES = 10
TABLE_SEED, STRESS_SEED = 2026, 7000
LOG_RULE = f"fncs-logs-v2:2024-01-01..{TEST_HI}:vendor-signal:wf-env"
#: the live grid's dials plus 0.025 / 0.035 / 0.04 (this module only)
RISKS_CS = tuple(sorted(set(RISKS) | {0.025, 0.035, 0.04}))
#: the four membership methods x two leverages (the states)
METHODS = tuple(f"{m}-{l}" for m in ("live", "sharpe", "greedy", "tail") for l in ("ladder", "flat"))
#: the daily stop (`DAILY_STOP_USD`) is built and verified but OFF (user
#: 2026-11-18: at the 98.3% floor it buys ~0-2 days for twice the units and it
#: refuses trades). STOPS = (None, 250.0) would add the "-stop250" variants:
#: membership is chosen without the stop, so they reuse the method's states.
STOPS = (None,)
VARIANTS = tuple((m, s) for m in METHODS for s in STOPS)
#: fit windows: two cross-check folds inside 2024-25, then the whole of it
WINDOWS = {"2024": ("2024-01-01", "2025-01-01"), "2025": ("2025-01-01", "2026-01-01"),
           "full": (IS_LO, IS_HI)}
CV_FOLDS = (("2024", "2025"), ("2025", "2024"))       # (fit, scored)
LEV_TARGET_DD = 10.0
GREEDY_SHRINK, GREEDY_MAX_CORR = 0.5, 0.9
RULE_TEXT = (
    "Chosen on trades 2024-01-01..2026-01-01 only. CANDIDATES: every file of "
    "fundednext_combined_leverage/ (k = highest whole ladder k with 2024-2025 dd <= 10%, 1 when "
    "none, cap 5) and every file of fundednext_combined/ (its own source_pool and params, k = 1); "
    ">= 10 trades in the fit window. METHODS (x leverage {ladder: the row's k; flat: k = 1}): "
    "live = rank by return % at k, admit through down_rho <= 0.50 and loss_lift <= 1.60; "
    "sharpe = rank by the sleeve's daily Sharpe of its fixed-$6,000 server-day P&L, same gates; "
    "greedy = per dial r, forward selection on the whole book's shrunk Sharpe (EB posterior mean R "
    "x $ risk x trades / days; covariance with correlation shrunk 50% toward the mean pairwise "
    "correlation; start at the best mu/sigma; add the row maximising sum(mu)/sqrt(w'Sw); skip "
    "corr > 0.9; to max(SIZES); no gates); tail = as greedy but the objective is sum(mu) / ES_2% "
    "of the book's daily intraday dip (hourly server-clock path: realised $ of trades closed so "
    "far that day + open positions' worst mark in the hour; dip = min over the day's hours, 0 "
    "cap; ES = mean of the worst 2% of the window's server days), prefilter the 1,000 eligible "
    "rows with the best EB mu/sigma, skip corr > 0.9 on daily close P&L, to max(SIZES). Each "
    "method also with the DAILY STOP ($250 under the day's reference = closed balance at the "
    "server rollover: at the first stamp where the book with every open position at its worst "
    "mark is <= reference - 250, close everything at that mark, no new trade that server day; "
    "the day's low is the low reached) -- built but OFF in this run (STOPS = (None,)): 8 "
    "variants. "
    "All: minimum lot <= 1.5x the ask, n in SIZES x risk in "
    "RISKS + {0.025, 0.035, 0.04}, STRESSED Monte Carlo (each symbol a dud in half of 10 draws), "
    "one (n, risk) for both phases. PICK RULE: stressed pass >= the floor (the canon's 2024-2025 "
    "sym-alive-50% pass, or the user's `--floor`, recorded in the seal) -> fewest stressed median "
    "days -> fewest expected days -> "
    "higher pass -> more members. METHOD CHOICE: fit 2024 / score 2025 and fit 2025 / score 2024; "
    "in a fold everything (ranking, gates, EB prior, covariance, ladder k = highest whole k <= 5 "
    "with fit-year closed dd <= 10%, floor 1) comes from the fit year; (n, r) by the pick rule on "
    "the fit year (none above the floor: highest pass, flagged); CV score = mean out-year "
    "edge-kept-50% expected days with retries, ties -> higher mean out-year 50% pass. FINAL: the "
    "CV-best method on all of 2024-25, (n, r) by the pick rule at 10,000 paths; none above the "
    "floor -> no seal.")


def _cache_dir():
    path = os.environ.get("FN_CS_CACHE")
    if twohost.enabled():
        path = path or os.path.join(".twohost", twohost.RUN, "cache")
        if os.path.isabs(path) and os.path.relpath(path, ROOT).startswith(".."):
            raise SystemExit("with TWOHOST_RUN, FN_CS_CACHE must be repo-relative")
    path = path or os.path.join(tempfile.gettempdir(), "fn_combined_strategies")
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

def _lev(cell):
    """The old module's `_lev`, from `ladder_max_k` (the last whole step whose
    2024-2025 drawdown is on target; 0 when even k=1 is above it) -> 1.0 then."""
    top = (cell.get("leverage") or {}).get("ladder_max_k") or 0
    return min(LEV_CAP, float(top)) if top >= 1 else 1.0


def _read(folder):
    """{file: (cell json, protocol, params)} of one pool folder; 2024-2025 fields only are used."""
    out = {}
    for path in sorted(glob.glob(os.path.join(folder, "*.json"))):
        if os.path.basename(path) in ("SURVIVORS.json", "SUMMARY.json", "FILTERED.json", "CANON.json"):
            continue
        with open(path, encoding="utf-8") as handle:
            c = json.load(handle)
        if "symbol" in c:
            protocol = c.get("protocol") or "wf"
            out[c["file"]] = (c, protocol, c["params"]["S" if protocol == "ss" else "B"])
    return out


def _expect(c, protocol):
    ins = (c.get("in_sample") or {}).get("S" if protocol == "ss" else "B") or {}
    b1 = (c.get("broker_1x") or {}).get("2024-2025") or {}
    return {"broker_1x": (b1.get("trades"), b1.get("return_pct")) if b1 else None,
            "in_sample": (ins.get("trades"), ins.get("return_pct"))}


def _log_row(c, protocol, params, tag=""):
    return {"file": c["file"], "source_pool": c["source_pool"], "stop": c["source_pool"].split("/")[0],
            "protocol": protocol, "package": c.get("package") or "cfd_strategies",
            "symbol": c["symbol"], "family": c["family"], "bar": int(c["bar_minutes"]),
            "window": c["window"], "params": params, "tag": tag,
            "signal": c["source_pool"].split("/")[1]}


def pool():
    """(log rows, candidates). CANDIDATES (user 2026-11-18: both folders) keyed
    `<file>@<folder>`: every leverage copy at the ladder k, and every
    fundednext_combined/ copy (its own source_pool and params) at k = 1.
    LOG ROWS keyed by log id, one per distinct (file, source_pool, params): a
    leverage copy's id is its file name (the groups logged first keep their
    names and sidecars); a 1x copy identical to its leverage copy shares that
    log, a differing one gets `<file>|<source_pool>` in a `__1x` group."""
    rows, cands = {}, {}
    for name, (c, protocol, params) in _read(POOL).items():
        rows[name] = _log_row(c, protocol, params)
        cands[f"{name}@{LEV_FOLDER}"] = {"log": name, "file": name, "folder": LEV_FOLDER,
                                         "source_pool": c["source_pool"], "k": _lev(c),
                                         "expect": _expect(c, protocol)}
    for name, (c, protocol, params) in _read(POOL_1X).items():
        same = name in rows and (rows[name]["source_pool"], rows[name]["params"]) == (c["source_pool"], params)
        log = name if same else f"{name}|{c['source_pool']}"
        if not same:
            assert log not in rows or rows[log]["params"] == params, log
            rows[log] = _log_row(c, protocol, params, "1x")
        cands[f"{name}@{ONE_FOLDER}"] = {"log": log, "file": name, "folder": ONE_FOLDER,
                                         "source_pool": c["source_pool"], "k": 1.0,
                                         "expect": _expect(c, protocol)}
    return rows, cands


#: FN_CS_POOL=all (2026-11-22): the pool = EVERY cell of the 16 folders
#: new_sandbox/results/fundednext/<stop>/<signal>/<wf|ss>/<fundednext|leveraged_fundednext>/
#: (read only); unset = the two folders above, unchanged.
POOL_MODE = os.environ.get("FN_CS_POOL") or ""
ALL_ROOT = os.path.join(ROOT, "new_sandbox", "results", "fundednext")
ALL_FOLDERS = tuple(f"{s}/{g}/{p}/{f}" for s in ("broker-stop", "non-broker-stop")
                    for g in ("broker-signal", "vendor-signal") for p in ("ss", "wf")
                    for f in ("fundednext", "leveraged_fundednext"))
ALL_RULE = ("POOL = every cell of the 16 folders new_sandbox/results/fundednext/<broker-stop|"
            "non-broker-stop>/<broker-signal|vendor-signal>/<wf|ss>/<fundednext|leveraged_fundednext>/ "
            "(source_pool = <stop>/<signal>/<proto> from the path; params ss -> S, wf -> B; package "
            "from the cell, cfd_strategies when absent): the fundednext copy at k = 1, the "
            "leveraged_fundednext copy at its ladder k (ladder_max_k: highest whole k whose 2024-2025 "
            "drawdown is <= 10%, 1 when none, cap 5; set on 2024-2025 only). No cell is picked by its "
            "2026 result.")


def _pool_all():
    """(log rows, candidates) of the 16 folders. Log id `<file>|<source_pool>`
    (a fundednext and a leveraged copy in one folder share it when their params
    are equal; else the fundednext copy gets `...|1x`, tag "1x"). Candidate key
    `<file>@<stop>/<signal>/<proto>/<folder>`; `folder` keeps the two meanings the
    book reads (LEV_FOLDER = ladder k, ONE_FOLDER = k 1), `pool_folder` the path."""
    rows, cands = {}, {}
    for rel in ALL_FOLDERS:
        stop, signal, proto, folder = rel.split("/")
        sp = f"{stop}/{signal}/{proto}"
        lev = folder == "leveraged_fundednext"
        for path in sorted(glob.glob(os.path.join(ALL_ROOT, *rel.split("/"), "*.json"))):
            name = os.path.basename(path)
            if name in ("SURVIVORS.json", "SUMMARY.json", "FILTERED.json", "CANON.json"):
                continue
            with open(path, encoding="utf-8") as handle:
                c = json.load(handle)
            if "symbol" not in c:
                continue
            assert (c.get("protocol") or proto) == proto, (path, c.get("protocol"))
            params = c["params"]["S" if proto == "ss" else "B"]
            pkg = c.get("package") or "cfd_strategies"
            c = dict(c, source_pool=sp, package="cfd_strategies" if pkg == "cfd" else pkg)
            log = f"{name}|{sp}"
            if log in rows and rows[log]["params"] != params:
                log = f"{name}|{sp}|1x"
            if log not in rows:
                rows[log] = dict(_log_row(c, proto, params, "1x" if log.endswith("|1x") else ""), proto=proto)
            assert rows[log]["params"] == params, log
            cands[f"{name}@{rel}"] = {"log": log, "file": name, "folder": LEV_FOLDER if lev else ONE_FOLDER,
                                      "pool_folder": rel, "source_pool": sp, "k": _lev(c) if lev else 1.0,
                                      "expect": _expect(c, proto)}
    return rows, cands


if POOL_MODE == "all":
    pool = _pool_all              # noqa: F811 -- the 16-folder pool replaces the two folders

#: `logs --seal PATH` (2026-11-22) writes this marker into its cache: from then on
#: the pool of that cache is the seal's members only (their logs, their groups),
#: so `logs`, its children, `load_compact` and `test` all read the same rows.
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


def _seal_members(seal):
    return [dict(m, file=m.get("key") or f"{m['file']}@{LEV_FOLDER}") for m in seal["members"]]


def seal_pool(path):
    """`logs --seal PATH`: this cache logs only the groups of that seal's members
    (marker + the seal copied in as seal_<id>.json and seal.json; baseline.json
    copied from the seal's folder when this cache has none)."""
    import shutil
    path = path if os.path.isabs(path) else os.path.join(ROOT, path)
    with open(path, encoding="utf-8") as handle:
        seal = json.load(handle)
    os.makedirs(CACHE, exist_ok=True)
    keys = sorted(m["file"] for m in _seal_members(seal))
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


def pool_rows():
    return pool()[0]


def _group_key(row):
    """(stop, package, symbol, bar, window, signal, tag). The name of a vendor-signal
    group is unchanged from before broker-signal copies came in (sidecars reused)."""
    key = (row["stop"], row["package"], row["symbol"], row["bar"], row["window"],
           row.get("signal") or "vendor-signal", row.get("tag") or "")
    return key + (row["proto"],) if row.get("proto") else key     # FN_CS_POOL=all: wf / ss apart


def _group_name(g):
    return (f"{g[0]}__{g[1]}__{g[2]}_{g[3]}_{g[4]}" + ("__bsig" if g[5] == "broker-signal" else "")
            + ("__1x" if g[6] else "") + (f"__{g[7]}" if len(g) > 7 else ""))


def _group_path(g):
    return os.path.join(GROUPS, _group_name(g) + ".pkl")


def _sidecar(keys, rows):
    return "\n".join([LOG_RULE] + [f"{k}|{rows[k]['source_pool']}|{rows[k]['protocol']}|"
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
               if any(fnmatch.fnmatch(_group_name(g), p) or any(fnmatch.fnmatch(k.split("|")[0], p) for k in ks)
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
    seed_path = _group_path(g)[:-4] + ".seed.pkl"
    seed = None
    if os.path.exists(seed_path):               # FN_CS_POOL=all: cells reused from the old logs
        with open(seed_path, "rb") as handle:
            seed = pickle.load(handle)
        keys = [k for k in keys if k not in seed["cells"]]
    closes = {}
    for b in bars:
        if b[e.TS] < e.OOS_END:
            closes[b[e.TS] // DAY] = (b[e.TS], b[e.C])
    out = {"group": g, "spec": {k: spec[k] for k in ("multiplier", "contract_size", "fx_to_usd",
                                                    "volume_min", "volume_step", "volume_max")},
           "closes": {d: c for d, (_, c) in closes.items()},
           "days": sorted({server_day(t) for t, _ in closes.values()}),
           "last_ts": max(t for t, _ in closes.values()), "shift": _shift_hours(symbol, window),
           "cells": {}}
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
        out["cells"][k] = {"trades": trades, "is": (is_stat.get("trades"), is_stat.get("return_pct"))}
    out["meta"] = {"secs": round(time.time() - t0, 1), "peak_rss_mb": _peak_rss_mb(),
                   "cells": len(keys), "bars": len(bars)}
    if seed is not None:
        out["cells"].update(seed["cells"])
        out["meta"]["reused"] = len(seed["cells"])
        keys = keys + list(seed["cells"])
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
    os.environ.setdefault("CFD_BROKER", "fundednext")
    os.environ.setdefault("CFD_RESULTS_DIR", CACHE)
    from new_sandbox.cfd_engine import WF_ENV
    env = dict(os.environ)
    for key in ("CFD_BROKER_SIGNALS", "CFD_WARMUP_FROM", "CFD_PROTOCOL", "CFD_SEARCH_DIR"):
        env.pop(key, None)
    for key, value in WF_ENV.items():
        env.setdefault(key, value)
    env.update(CFD_BROKER="fundednext", CFD_SPLIT="2024-2025", CFD_OOS_END=TEST_HI,
               CFD_BALANCE=str(int(ACCOUNT)), CFD_BROKER_STOPS="1" if stop == "broker-stop" else "0",
               CFD_STRATEGIES=package, EXNESS_WINDOW=window, PYTHONIOENCODING="utf-8",
               CFD_RESULTS_DIR=CACHE, FN_CS_CACHE=CACHE)
    if package == "strategies_2":
        env["CFD_WARMUP_FROM"] = "2022"
    if g[5] == "broker-signal":
        env["CFD_BROKER_SIGNALS"] = "1"          # signals and fills on FundedNext's own bars
    return env


def _run_group(job):
    g, sig = job
    unit = twohost.unit_id("fncs_log", _group_name(g), sig)
    if twohost.enabled() and not twohost.claim(unit):
        return g, None, ""
    done = subprocess.run([sys.executable, "-m", "new_sandbox.fundednext_combined_strategies",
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


#: FN_CS_POOL=all: the canon's logs, reused cell by cell (read / copy only)
SEED = os.environ.get("FN_CS_SEED") or os.path.join(ROOT, ".twohost", "fncs_logs", "cache")


def _reuse_key(file, source_pool, package, params_json):
    return (file, source_pool, package, params_json)


def _seed_index():
    """{reuse key: (old group pickle, old log id)} over every old group whose
    sidecar was written under this LOG_RULE. A row is the same log when file,
    source_pool (-> stop, signal, protocol), package and params match: the child
    env (`_child_env`) and the backtest are then identical."""
    idx = {}
    for path in sorted(glob.glob(os.path.join(SEED, "groups", "*.cells"))):
        pkl = path[:-6] + ".pkl"
        if not os.path.exists(pkl):
            continue
        with open(path, encoding="utf-8") as handle:
            lines = handle.read().split("\n")
        if lines[0] != LOG_RULE:
            continue
        package = os.path.basename(path).split("__")[1]
        for ln in lines[1:]:
            head, params = ln.split("|{", 1)
            log, sp, _proto = head.rsplit("|", 2)
            idx[_reuse_key(log.split("|")[0], sp, package, "{" + params)] = (pkl, log)
    return idx


def seed_groups(gs, rows):
    """Copy every reusable cell from the old logs: a group whose rows are all
    reusable is written whole (pickle + sidecar, so it is current); a group with
    some reusable rows gets `<group>.seed.pkl`, merged by its child. Old group
    pickles are opened one at a time."""
    idx = _seed_index()
    plan, n_cur, n_rows = {}, 0, sum(len(ks) for ks in gs.values())
    for g, keys in gs.items():
        if _is_current(g, keys, rows):
            n_cur += len(keys)
            continue
        have = {}
        for k in keys:
            r = rows[k]
            hit = idx.get(_reuse_key(r["file"], r["source_pool"], r["package"],
                                     json.dumps(r["params"], sort_keys=True)))
            if hit:
                have[k] = hit
        if have:
            plan[g] = have
    n_re = sum(len(v) for v in plan.values())
    full = sum(len(v) == len(gs[g]) for g, v in plan.items())
    print(f"seed from {SEED}: {n_rows} log rows; {n_cur} already current here; {n_re} reused from the "
          f"old logs ({full} whole groups, {len(plan) - full} partial); "
          f"{n_rows - n_cur - n_re} to log", flush=True)
    os.makedirs(GROUPS, exist_ok=True)
    cache = {"path": None, "got": None}

    def old(path):
        if cache["path"] != path:
            cache["got"] = None
            with open(path, "rb") as handle:
                cache["got"] = pickle.load(handle)
            cache["path"] = path
        return cache["got"]
    for g in sorted(plan, key=lambda g: min(p for p, _ in plan[g].values())):
        whole = len(plan[g]) == len(gs[g])
        target = _group_path(g) if whole else _group_path(g)[:-4] + ".seed.pkl"
        if not whole and os.path.exists(target):
            continue
        cells, base = {}, None
        for k, (path, log) in sorted(plan[g].items(), key=lambda kv: kv[1]):
            got = old(path)
            cells[k] = got["cells"][log]
            if base is None:
                base = {f: got[f] for f in ("spec", "closes", "days", "last_ts", "shift")}
            else:
                assert base["spec"] == got["spec"] and base["shift"] == got["shift"], (g, path)
        out = {"group": g, **base, "cells": cells,
               "meta": {"secs": 0.0, "cells": len(cells), "reused": len(cells),
                        "seeded_from": sorted({os.path.basename(p) for p, _ in plan[g].values()})}}
        with open(target + ".tmp", "wb") as handle:
            pickle.dump(out, handle, protocol=5)
        os.replace(target + ".tmp", target)
        if whole:
            with open(target[:-4] + ".cells", "w", encoding="utf-8") as handle:
                handle.write(_sidecar(gs[g], rows))
    return n_re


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
    """Each logged candidate's own 2024-2025 backtest vs its OWN file's 2024-2025
    stats: a leverage copy against broker_1x["2024-2025"] (its replay's k=1
    run), a fundednext_combined/ copy against its in_sample block (that folder
    carries no broker_1x); the other block is counted too."""
    cands = cands if cands is not None else pool()[1]
    got_is, timing = {}, []
    for g, keys in sorted(gs.items()):
        if not _is_current(g, keys, rows):
            continue
        with open(_group_path(g), "rb") as handle:
            got = pickle.load(handle)
        timing.append((g, got.get("meta") or {}))
        got_is.update({k: tuple(v["is"]) for k, v in got["cells"].items()})
    n = {f: {"cells": 0, "broker_1x": 0, "in_sample": 0, "either": 0} for f in (LEV_FOLDER, ONE_FOLDER)}
    bad = []
    for key, c in sorted(cands.items()):
        if c["log"] not in got_is:
            continue
        mine, ex, row = got_is[c["log"]], c["expect"], n[c["folder"]]
        a = ex["broker_1x"] is not None and mine == tuple(ex["broker_1x"])
        b = mine == tuple(ex["in_sample"])
        row["cells"] += 1
        row["broker_1x"] += a
        row["in_sample"] += b
        row["either"] += a or b
        if not (a if c["folder"] == LEV_FOLDER else b):
            bad.append((key, c["source_pool"], "log", mine, "broker_1x", ex["broker_1x"],
                        "in_sample", ex["in_sample"]))
    print("\nFAITHFUL (2024-2025 trades, return %; own file's block):")
    for f, row in n.items():
        print(f"  {f}: {row['cells']} logged cells; broker_1x {row['broker_1x']}, "
              f"in_sample {row['in_sample']}, either {row['either']}")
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
            "side": np.array([int(t.get("side", 0)) for t in trades], np.int8),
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
            **({"side": A["side"][idx]} if "side" in A else {}),
            "ms": A["ms"][mk], "mw": A["mw"][mk], "mc": A["mc"][mk], "mown": remap[A["mown"][mk]],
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
PREP_VERSION = "side1"          # 2026-11-23: the arrays carry each trade's "side" (older files lack it)


def _prep_path(log, gsig):
    """A log's IS arrays on disk, named by the log id, its group's identity and PREP_VERSION."""
    return os.path.join(PREP, hashlib.md5(f"{log}|{gsig}|{PREP_VERSION}".encode()).hexdigest()[:24] + ".pkl")


def load_A(path):
    with open(path if os.path.isabs(path) else os.path.join(ROOT, path), "rb") as handle:
        return pickle.load(handle)


def load_compact(windows=("IS",), only=None):
    """The pool in compact form, one group file at a time (no full log is kept
    in memory): {candidate key: {"IS": trades WITHOUT marks (the state builders'
    input), "Apath": a file with the numpy arrays of the IS trades WITH marks
    (the fast replay's input, `load_A`), "HV": the tail's hourly steps, "T26":
    arrays of the 2026 trades (with "T26" in `windows`), meta}}, vols, server
    days, candidates. Logs are shared by an identical 1x / leverage pair (one
    object). IS = entered from 2024-01-01 and closed (engine clock) before
    2026-01-01; T26 = entered (engine clock) from 2026-01-01. Stamps on real
    New York."""
    rows, cands = pool()
    logged, closes, days = {}, {}, set()
    lo, hi = _stamp(IS_LO), _stamp(IS_HI)
    keepf = ("entry_ts", "exit_ts", "points", "distance", "entry")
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
    cells = {key: {**logged[c["log"]], "key": key, "pool_file": c["file"], "folder": c["folder"],
                   "source_pool": c["source_pool"], "k": c["k"]}
             for key, c in cands.items() if c["log"] in logged}
    return cells, {s: daily_multipliers(c) for s, c in closes.items()}, sorted(days), len(cands)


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


def _lots_vec(spec, A, k, risk, vol):
    """`fundednext_combined._lots` for every trade of a member (same operations)."""
    money = spec["multiplier"]
    v = np.array([vol.get(int(e) // DAY, 1.0) for e in A["E"]], float)
    if money <= 0 or not len(v):
        return np.zeros(len(v))
    with np.errstate(divide="ignore", invalid="ignore"):
        raw = ACCOUNT * fc.RISK_FRACTION * k * risk * v / (A["dist"] * money)
        margin = A["entry"] * spec["contract_size"] * spec["fx_to_usd"] * fc.MARGIN_FRACTION
        ceiling = np.where(margin > 0, np.minimum(spec["volume_max"], ACCOUNT / margin), 0.0)
        step = spec["volume_step"]
        lots = np.floor(np.minimum(raw, ceiling) / step + 1e-10) * step
    lots = np.where((raw > 0) & (lots + 1e-10 < spec["volume_min"]), spec["volume_min"], lots)
    lots = np.where(A["dist"] > 0, lots, 0.0)
    return np.array([round(x, 8) for x in lots.tolist()])


class FastBook:
    """Everything about a (members, risk) book that no draw changes. `prep`:
    {file: `_member_arrays`} of the window's trades. A member dict may carry
    its own `risk`, `lo`, `hi` (they override the book's; `honest` joins
    per-round pieces this way); without them every value is what it was."""

    def __init__(self, members, risk, prep, specs, vols, lo, hi, days):
        self.days = list(days)
        parts, self.mean_r = [], []
        for j, m in enumerate(members):
            A = prep[m["file"]]
            self.mean_r.append(A["mean_r"])
            lots = _lots_vec(specs[m["file"]], A, m["k"], m.get("risk", risk), vols.get(m["symbol"], {}))
            keep = (m.get("lo", lo) <= A["E"]) & (A["E"] < m.get("hi", hi)) & (lots > 0)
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
        return rows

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

HEAD = (f"{'':22}{'pass':>7}{'max':>7}{'daily':>7}{'med d':>7}{'p90 d':>7}{'exp d':>8}"
        f"{'deep p50':>10}{'deep p95':>10}")


def line(label, s):
    def f(v):
        return "-" if v is None else f"{v:g}"
    return (f"{label:22}{s['pass']:>6.1f}%{s['max']:>6.1f}%{s['daily']:>6.1f}%"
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

def _baseline_child(out_path):
    """Old modules only (they bind CFD_* at import): canon day rows + old MC."""
    from sandbox.research import exness_combined_montecarlo as mc
    from sandbox.research import fundednext_challenge as ch
    from sandbox.research import fundednext_combined_strategies as old
    res = {"rows": {}, "old": {}, "window": {}}
    for label in ("2024-2025", "2026"):
        with open(OLD_STATE.format(label), "rb") as handle:
            state = pickle.load(handle)
        res["window"][label] = (_label(state["start"]), _label(state["end"]))
        res["rows"][label], res["old"][label] = {}, {}
        for keep in EDGE_KEPT:
            mc._MARKING.clear()
            logs = state["logs"] if keep == 1 else {k: old._dud(v, keep) for k, v in state["logs"].items()}
            rows = ch.daily_series({**state, "logs": logs}, BASELINE_RISK, fixed=True)
            res["rows"][label][keep] = rows
            res["old"][label][f"edge kept {int(keep * 100)}%"] = ch.mc_stats(ch.mc_paths(rows, 10_000, TABLE_SEED))
        rows, _, _ = old.stressed_paths(state, BASELINE_RISK, 10_000, 0.5, 0.0, old.GRID_DRAWS, 1.0)
        res["old"][label]["sym alive 50%"] = ch.mc_stats(rows)
    with open(out_path, "wb") as handle:
        pickle.dump(res, handle, protocol=5)


def _as_new(s):
    return {"pass": s["pass"], "max": s["max"], "daily": s["daily"], "stuck": s["stuck"],
            "median_days": s["median_trading_days"], "p90_days": s["p90_trading_days"],
            "expected_days": s["expected_days"], "deepest_50": s["deepest_50"],
            "deepest_95": s["deepest_95"], "paths": s["paths"]}


def baseline():
    os.makedirs(CACHE, exist_ok=True)
    with open(BASELINE_FILE, encoding="utf-8") as handle:
        canon = json.load(handle)
    assert canon["id"] == BASELINE_ID and canon["risk"] == BASELINE_RISK, (canon["id"], canon["risk"])
    tmp = os.path.join(CACHE, "_baseline_rows.pkl")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CFD_", "EXNESS_", "FN_"))}
    env.update(CFD_BROKER="fundednext", PYTHONIOENCODING="utf-8")
    t0 = time.time()
    subprocess.run([sys.executable, "-m", "new_sandbox.fundednext_combined_strategies",
                    "_baseline", tmp], cwd=ROOT, env=env, check=True)
    with open(tmp, "rb") as handle:
        res = pickle.load(handle)
    os.remove(tmp)
    print(f"canon {BASELINE_ID} ({len(canon['members'])} sleeves @ {BASELINE_RISK}) on the old code "
          f"and its cached states, {time.time() - t0:.0f} s")
    parity, ok = {}, True
    for label in res["rows"]:
        for keep, rows in res["rows"][label].items():
            new = mc_stats(mc_paths(rows, 10_000, TABLE_SEED))
            old = res["old"][label][f"edge kept {int(keep * 100)}%"]
            good = (abs(new["pass"] - old["pass"]) <= 1.0
                    and abs((new["median_days"] or 0) - (old["median_trading_days"] or 0)) <= 2)
            ok &= good
            parity[f"{label} edge {int(keep * 100)}%"] = {
                "old": [old["pass"], old["median_trading_days"]],
                "new": [new["pass"], new["median_days"]], "ok": good}
    print(f"\nMC PARITY (the canon's old day rows; old MC vs this module's mc_paths/mc_stats, "
          f"seed {TABLE_SEED}, 10,000 paths)")
    for k, v in parity.items():
        print(f"  {k:22} old {v['old'][0]:5.1f}% / {v['old'][1]} d   new {v['new'][0]:5.1f}% / "
              f"{v['new'][1]} d   {'ok' if v['ok'] else 'FAIL'}")
    if not ok:
        raise SystemExit("MC parity FAILED: the yardstick differs; stopping (no baseline.json)")
    tables = {label: {name: _as_new(s) for name, s in res["old"][label].items()} for label in res["old"]}
    for label, t in tables.items():
        w = res["window"][label]
        print(f"\nCANON {label}: {w[0]} .. {w[1]} (old MC, 10,000 paths; sym alive 50% = the old "
              f"grid's, 20 draws)\n{HEAD}")
        for name, s in t.items():
            print(line(name, s))
    out = {"canon": BASELINE_ID, "risk": BASELINE_RISK, "members": len(canon["members"]),
           "computed_at": _now(), "windows": res["window"], "tables": tables, "parity": parity}
    with open(os.path.join(CACHE, "baseline.json"), "w", encoding="utf-8") as handle:
        json.dump(out, handle, indent=2)
    print(f"-> {os.path.join(CACHE, 'baseline.json')}")


# =========================================================================== #
# book: three methods x two leverages, chosen by a cross-check inside 2024-25
# =========================================================================== #

def _window(w):
    """A window name's (lo, hi) stamps; a (lo, hi) tuple passes through (`honest`)."""
    return w if isinstance(w, tuple) else tuple(map(_stamp, WINDOWS[w]))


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
        lots = fc._lots(spec, t, k, risk, vol.get(t["entry_ts"] // DAY, 1.0))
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
        elif w == "full" or c["folder"] == ONE_FOLDER:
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
                                               "k", "spec")},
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
    else:
        dense = _dense_streams({k: cells[k] for k in rows}, w)
        out = {"chosen": gated(rows, (lambda r: r["return"]) if name == "live" else (lambda r: r["sharpe"]),
                               dense)}
    return key, {**out, "rows": len(rows), "secs": round(time.time() - t0, 1), "peak_rss_mb": _peak_rss_mb()}


def _state_claimed(item):
    job, unit = item
    if not twohost.claim(unit):
        return None
    got = _state_unit(job)
    twohost.finish(unit, got)
    return got


#: FN_CS_STATE_WORKERS: at most this many state units at once on a host (each
#: holds the compact pool + one n x n matrix; unset = --workers, as before)
STATE_WORKERS = int(os.environ.get("FN_CS_STATE_WORKERS") or 0)


def _run_states_local(jobs, units, workers):
    items, fn = ((list(zip(jobs, units)), _state_claimed) if units else (jobs, _state_unit))
    out = []
    workers = min(workers, STATE_WORKERS or workers)
    with multiprocessing.get_context("spawn").Pool(max(1, min(workers, len(jobs)))) as pool:
        for got in pool.imap_unordered(fn, items):
            if got:
                out.append(got)
                print(f"  state {got[0]}: {got[1]['rows']} rows, {got[1]['secs']} s"
                      + (f", worker peak RSS {got[1].get('peak_rss_mb')} MB" if POOL_MODE == "all" else ""),
                      flush=True)
    return out


def _mac_states(spec, workers):
    with open(os.path.join(ROOT, spec), "rb") as handle:
        s = pickle.load(handle)
    _run_states_local(s["jobs"][::-1], s["units"][::-1], workers)     # capped by FN_CS_STATE_WORKERS
    print("twohost: Mac side finished", flush=True)


#: FN_CS_REUSE_RUN (comma run ids): a unit already finished in one of these
#: earlier twohost runs is copied into this run's results and never queued again
REUSE_RUNS = [r for r in (os.environ.get("FN_CS_REUSE_RUN") or "").split(",") if r.strip()]


def _reuse(units):
    """The units of this run already done here or (FN_CS_REUSE_RUN) in an earlier
    run: their result pickles copied into `.twohost/<run>/results`."""
    if not REUSE_RUNS:
        return set()
    import shutil
    dst = os.path.join(ROOT, ".twohost", twohost.RUN, "results")
    os.makedirs(dst, exist_ok=True)
    done, copied = set(), 0
    for u in units:
        d = os.path.join(dst, u + ".pkl")
        if os.path.exists(d):
            done.add(u)
            continue
        for run in REUSE_RUNS:
            s = os.path.join(ROOT, ".twohost", run.strip(), "results", u + ".pkl")
            if os.path.exists(s):
                shutil.copyfile(s, d + ".tmp")
                os.replace(d + ".tmp", d)
                done.add(u)
                copied += 1
                break
    print(f"reuse ({','.join(REUSE_RUNS)}): {len(done)} of {len(units)} units already done "
          f"({copied} copied from earlier runs); {len(units) - len(done)} to run", flush=True)
    return done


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
    keys = [f"{m}|{w}" for w in WINDOWS for m in METHODS]
    keys.sort(key=lambda k: (k.split("|")[1] != "full", not k.startswith(("tail", "greedy")),
                             not k.startswith("tail")))   # slowest first
    if not twohost.enabled():
        try:
            return dict(_run_states_local([(path, k) for k in keys], None, workers))
        finally:
            os.remove(path)
    rel = os.path.relpath(path, ROOT).replace(os.sep, "/")
    all_units = units = [twohost.unit_id("fncs_state", sig, k) for k in keys]
    jobs = [(rel, k) for k in keys]
    if REUSE_RUNS:
        done = _reuse(units)
        jobs, units = [j for j, u in zip(jobs, units) if u not in done], [u for u in units if u not in done]
    if jobs:
        spec = os.path.join(CACHE, f"_state_spec_{sig}.pkl")
        with open(spec, "wb") as handle:
            pickle.dump({"jobs": jobs, "units": units}, handle)
        if not twohost.LOCAL:
            twohost.push([path, spec])
            twohost.start_mac("new_sandbox.fundednext_combined_strategies",
                              ["_states", os.path.relpath(spec, ROOT).replace(os.sep, "/")], "fncs_states.log")
        _run_states_local(jobs, units, workers)
    got = twohost.collect(all_units)
    return dict(got[u] for u in all_units)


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
        # 2026-11-22 (the 5x pool): ONE n x n float64 matrix, shrunk and scaled in
        # place (the same operations in the same order as `(1 - s) * corr + s * avg`
        # then `* np.outer(sd, sd)`, so every value is unchanged), plus the
        # corr > 0.9 skip as a boolean matrix (exactly `max corr <= 0.9`)
        S = np.corrcoef(X[:, idx], rowvar=False).reshape(n, n)
        high = S > GREEDY_MAX_CORR
        avg = (S.sum() - n) / (n * (n - 1)) if n > 1 else 0.0
        S *= (1 - GREEDY_SHRINK)
        S += GREEDY_SHRINK * avg
        np.fill_diagonal(S, 1.0)
        for a in range(0, n, 1024):
            S[a:a + 1024] *= np.outer(sd[a:a + 1024], sd)
        diag = np.diag(S).copy()
        j = int(np.argmax(mu / sd))
        order, mu_sum, var = [j], mu[j], S[j, j]
        cross, blocked = S[:, j].copy(), high[:, j].copy()
        free = np.ones(n, bool)
        free[j] = False
        while len(order) < min(max(SIZES), n):
            ok = free & ~blocked
            if not ok.any():
                break
            score = np.where(ok, (mu_sum + mu) / np.sqrt(np.maximum(var + 2 * cross + diag, 1e-12)), -np.inf)
            j = int(np.argmax(score))
            order.append(j)
            mu_sum, var = mu_sum + mu[j], var + 2 * cross[j] + S[j, j]
            cross += S[:, j]
            blocked |= high[:, j]
            free[j] = False
        del S, high
        orders[r] = [dict(elig[idx[j]], metric=round(float(mu[j]), 4)) for j in order]
    return orders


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
        f = np.array([fc._lots(spec, t, row["k"], r, vol.get(t["entry_ts"] // DAY, 1.0)) * spec["multiplier"]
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
    return [twohost.unit_id("fncs_grid2", states[f"{j[0]}|{j[1]}"]["paths"], sigs[f"{j[0]}|{j[1]}"], *j)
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
        all_units = units
        if REUSE_RUNS:
            done = _reuse(units)
            jobs, units = [j for j, u in zip(jobs, units) if u not in done], [u for u in units if u not in done]
        if jobs:
            tag = hashlib.md5("|".join(units).encode()).hexdigest()[:12]
            spec = os.path.join(CACHE, f"_grid_spec_{tag}.pkl")
            with open(spec, "wb") as handle:
                pickle.dump({"jobs": jobs, "units": units, "states": rel}, handle)
            if not twohost.LOCAL:
                need = sorted({f"{j[0]}|{j[1]}" for j in jobs})
                twohost.push([*((files[k] for k in need) if REUSE_RUNS else files.values()), spec])
                twohost.start_mac("new_sandbox.fundednext_combined_strategies",
                                  ["_grid", os.path.relpath(spec, ROOT).replace(os.sep, "/")],
                                  f"fncs_grid_{tag}.log")
            _run_local(jobs, units, workers, rel)
        got = twohost.collect(all_units)
        return [got[u] for u in all_units]
    finally:
        if not twohost.enabled():
            for p in files.values():
                os.remove(p)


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


def _keep_tag(job, keep):
    return job + (f"keep{keep:g}",) if keep != 1 else job


def book(workers, paths, fold_paths, floor_override=None, pick_keep=1.0, cv_guard=None):
    """`pick_keep`: one value, or a tuple of values -> the keep itself is chosen by
    the cross-check (variants method x stop x keep, named "-keep<K>")."""
    keeps = tuple(pick_keep) if isinstance(pick_keep, (tuple, list)) else (pick_keep,)
    multi = len(keeps) > 1
    pick_keep = keeps[0]

    def vname(method, stop, keep):
        return _variant(method, stop) + (f"-keep{keep:g}" if multi else "")
    variants = [(m_, s_, k_) for k_ in keeps for m_, s_ in VARIANTS]
    bpath = os.path.join(CACHE, "baseline.json")
    if not os.path.exists(bpath):
        raise SystemExit("no baseline.json in the cache; run `baseline` first (the pick's floor)")
    with open(bpath, encoding="utf-8") as handle:
        base = json.load(handle)
    floor = canon_floor = base["tables"]["2024-2025"]["sym alive 50%"]["pass"]
    if floor_override is not None:      # user 2026-11-18: floor 90%, set before any 2026 look
        print(f"pick floor set by the user: {floor_override}% (canon IS sym alive 50% = {canon_floor}%)")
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
    for w in WINDOWS:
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
            jobs += [_keep_tag(j, k_) for k_ in keeps for j in _state_jobs(key, states[key])]
            size_ = len(st["chosen"]) if "chosen" in st else max((len(o) for o in st["orders"].values()), default=0)
            print(f"  {key}: {built[key]['rows']} rows -> {size_} "
                  f"{'admitted' if 'chosen' in st else 'in the longest order'} ({built[key]['secs']} s)",
                  flush=True)
    units = _grid_units(jobs, states, sigs)
    print(f"grid: {len(jobs)} (variant, window, n, r) units -- {len(variants)} variants, "
          f"{fold_paths:,} paths in a fold window, {paths:,} on full"
          + (f"; pick_keep {pick_keep:g} (every pick's stressed MC keeps {pick_keep:.0%} of each "
             f"sleeve's fit-window mean R)" if pick_keep != 1 and not multi else "")
          + (f"; pick_keep chosen by the cross-check among {', '.join(f'{k:g}' for k in keeps)}"
             + (f" (out-year 50% pass >= {cv_guard:g}%)" if cv_guard is not None else "") if multi else ""),
          flush=True)
    _stage("grid start")
    got_grid = run_grid(jobs, files, units, workers)
    _stage("grid done")
    by = {}
    for j, c in zip(jobs, got_grid):
        if c:
            extra = [str(x) for x in j[4:]]
            kj = next((float(x[4:]) for x in extra if x.startswith("keep")), 1.0)
            by.setdefault(f"{c['method'] + (f'-keep{kj:g}' if multi else '')}|{c['window']}", []).append(c)
    # --- the cross-check: fit one year, score the other ---------------------- #
    picks, payloads, tags = {}, [], set()
    for method, stop, keep in variants:
        v = vname(method, stop, keep)
        for fit, out in CV_FOLDS:
            best, flagged = pick(by.get(f"{v}|{fit}", []), floor)
            picks[(v, fit)] = (best, flagged)
            if best is None:
                continue
            members = _book_members(states[f"{method}|{fit}"], best["n"], best["risk"])
            for side, w in (("in", fit), ("out", out)):
                tag = (_variant(method, stop), fit, side, best["n"], best["risk"])
                if tag in tags:
                    continue            # the same book under another keep: scored once
                tags.add(tag)
                files_ = {m["file"] for m in members}
                payloads.append({"tag": tag, "members": members, "risk": best["risk"],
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
    for method, stop, keep in variants:
        v = vname(method, stop, keep)
        print(f"\n== {v}")
        outs = []
        for fit, out in CV_FOLDS:
            best, flagged = picks[(v, fit)]
            if best is None:
                print(f"  fit {fit}: no grid cell")
                continue
            i, o = (scored[(_variant(method, stop), fit, side, best["n"], best["risk"])] for side in ("in", "out"))
            outs.append(o)
            print(f"  fit {fit} -> {best['n']} @ {best['risk']} ({best['members']} sleeves), stressed "
                  f"{_short(best)}{'  FLAGGED: below the floor' if flagged else ''}")
            for label in ("edge kept 100%", "edge kept 50%", "sym alive 50%"):
                print(f"    {label:16} in {fit}: {_short(i[label])}   out {out}: {_short(o[label])}")
        exp = [o["edge kept 50%"]["expected_days"] for o in outs]
        score = (sum(e if e is not None else float("inf") for e in exp) / len(exp)) if len(exp) == len(CV_FOLDS) else float("inf")
        def sc(fit, side):
            b = picks[(v, fit)][0]
            return b and scored.get((_variant(method, stop), fit, side, b["n"], b["risk"]))
        cv[v] = {"score": score, "out_pass50": sum(o["edge kept 50%"]["pass"] for o in outs) / max(1, len(outs)),
                 **({"keep": keep} if multi else {}),
                 "folds": {fit: {"n": picks[(v, fit)][0] and picks[(v, fit)][0]["n"],
                                 "risk": picks[(v, fit)][0] and picks[(v, fit)][0]["risk"],
                                 "flagged": picks[(v, fit)][1], "stressed": picks[(v, fit)][0],
                                 "in": sc(fit, "in"), "out": sc(fit, "out")}
                           for fit, _ in CV_FOLDS}}
        print(f"  CV score (mean out-year edge-50% expected days): {score:g}; mean out-year 50% pass "
              f"{cv[v]['out_pass50']:.1f}%")
    names = [vname(m_, s_, k_) for m_, s_, k_ in variants]
    cv_flagged = False
    if cv_guard is None:
        winner = min(names, key=lambda m: (cv[m]["score"], -cv[m]["out_pass50"]))
    else:       # 2026-11-22: the lowest score among variants whose out-year 50% pass >= the guard
        ok = [m_ for m_ in names if cv[m_]["out_pass50"] >= cv_guard]
        if ok:
            winner = min(ok, key=lambda m: (cv[m]["score"], -cv[m]["out_pass50"]))
        else:
            winner, cv_flagged = max(names, key=lambda m: (cv[m]["out_pass50"], -cv[m]["score"])), True
    print(f"\nCV table (lower is better)"
          + (f"; guard: mean out-year 50% pass >= {cv_guard:g}%" if cv_guard is not None else "") + ":")
    for m in sorted(names, key=lambda m: (cv[m]["score"], -cv[m]["out_pass50"])):
        o = [cv[m]["folds"][f]["out"]["edge kept 50%"] for f, _ in CV_FOLDS if cv[m]["folds"][f]["out"]]
        fails = (f"  out 50% max {sum(x['max'] for x in o) / max(1, len(o)):4.1f}% daily "
                 f"{sum(x['daily'] for x in o) / max(1, len(o)):4.1f}%")
        kcol = f"  keep {cv[m]['keep']:<5g}" if multi else ""
        gcol = ("  below guard" if cv_guard is not None and cv[m]["out_pass50"] < cv_guard else "")
        print(f"  {m:24}{kcol} {cv[m]['score']:>8g}  out 50% pass {cv[m]['out_pass50']:5.1f}%{fails}{gcol}"
              f"{'   <- chosen' if m == winner else ''}")
    if cv_flagged:
        print(f"  FLAGGED: no variant meets the guard {cv_guard:g}%; chosen = the highest out-year 50% pass")
    # --- the final book: the CV winner on all of 2024-25 --------------------- #
    _stage("final: the CV winner on full IS")
    wmethod, wstop, wkeep = next((m_, s_, k_) for m_, s_, k_ in variants if vname(m_, s_, k_) == winner)
    pick_keep = wkeep
    ref, ref_flag = pick(by.get(f"{vname('live-ladder', None, wkeep)}|full", []), floor)
    if ref:
        print(f"\nreference, the live rule (live-ladder) on full IS: {ref['n']} @ {ref['risk']} "
              f"({ref['members']} sleeves) stressed {_short(ref)}{'  FLAGGED' if ref_flag else ''}")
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
    print(f"canon {BASELINE_ID} IS (baseline)\n{HEAD}")
    for label, row in base["tables"]["2024-2025"].items():
        print(line(label, row))
    print(f"\n{'sleeve':46}{'folder':30}{'k':>3}{'metric':>11}{'IS ret %':>10}{'trades':>8}{'minlot $':>10}")
    for m in members:
        print(f"{m['pool_file'][:-5]:46}{m['folder']:30}{m['k']:>3.0f}{m['metric']:>11.3f}{m['return']:>10.1f}"
              f"{m['trades']:>8}{m['minlot_usd']:>10.2f}")
    lst = [f"{m['pool_file']}|{m['folder']}|{m['source_pool']}|{m['k']:g}" for m in members]
    ident = {"members": lst, "risk": best["risk"], "method": winner}
    if pick_keep != 1 or POOL_MODE or multi:
        ident.update(pick_keep=pick_keep, pool=POOL_MODE or "two folders")
    if multi:
        ident.update(pick_keeps=list(keeps), cv_guard=cv_guard)
    seal_id = hashlib.sha256(json.dumps(ident, sort_keys=True).encode()).hexdigest()[:12]
    rule = RULE_TEXT
    if POOL_MODE == "all":
        rule += " " + ALL_RULE
    if pick_keep != 1:
        rule += (f" PICK_KEEP {pick_keep:g} (pre-registered 2026-11-22, before any 2026 look of this "
                 f"pool): every pick (both CV fold fits and the final) reads the stressed Monte Carlo "
                 f"with keep = {pick_keep:g} (each sleeve keeps {pick_keep:.0%} of its fit-window mean R "
                 f"AND each symbol is a dud in half of 10 draws); floor unchanged; CV scoring unchanged.")
    if multi:
        rule += (f" PICK_KEEP_CV: pick-keep chosen by the 2024<->2025 cross-check among "
                 f"{{{', '.join(f'{k:g}' for k in keeps)}}} (variants method x stop x keep; each fold's pick "
                 f"at that variant's keep with the floor; out-year scoring unchanged)"
                 + (f" with mean out-year edge-kept-50% pass >= {cv_guard:g}% (then the lowest CV score, ties "
                    f"-> higher out-year 50% pass; none meeting it -> the highest out-year 50% pass, "
                    f"flagged)" if cv_guard is not None else "")
                 + "; declared 2026-11-22 after seal 36d3b1fd2ef5's 2026 look; no 2026 data in the choice. "
                 f"Chosen keep {wkeep:g}; FINAL = the winner's method and keep on full IS.")
    seal = {"id": seal_id, "sealed_at": _now(), "rule": rule, "chosen_on": [IS_LO, IS_HI],
            "paths": paths, "fold_paths": fold_paths, "floor": floor,
            "floor_rule": (f"set by the user before any 2026 look: {floor}% stressed pass"
                           if floor_override is not None else
                           f"the canon's 2024-25 sym-alive-50% pass ({canon_floor}%)"),
            "candidates": n_cands, "method": winner, "base_method": wmethod, "stop": wstop,
            **({"pick_keep": pick_keep} if pick_keep != 1 or multi else {}),
            **({"pick_keeps": list(keeps), "cv_guard": cv_guard, "cv_flagged": cv_flagged} if multi else {}),
            **({"pool": POOL_MODE, "pool_rule": ALL_RULE} if POOL_MODE == "all" else {}),
            "constants": {"daily_stop_usd": DAILY_STOP_USD, "tail_es": TAIL_ES, "tail_top": TAIL_TOP,
                          "tail_max_corr": TAIL_MAX_CORR, "greedy_shrink": GREEDY_SHRINK,
                          "greedy_max_corr": GREEDY_MAX_CORR},
            "cv": cv, "n": best["n"], "risk": best["risk"], "stressed": best,
            "reference_live_ladder": ref, "is_table": table, "grid_full": by.get(key),
            "members": [{"key": m["file"], "file": m["pool_file"], "folder": m["folder"],
                         **{k: m[k] for k in ("source_pool", "k", "symbol", "family", "metric",
                                              "return", "trades", "minlot_usd")}} for m in members]}
    # one file per seal; seal.json = the latest (`test` reads it unless --seal)
    for name in (f"seal_{seal_id}.json", "seal.json"):
        with open(os.path.join(CACHE, name), "w", encoding="utf-8") as handle:
            json.dump(seal, handle, indent=2, default=str)
    print(f"\nsealed {seal_id} -> {os.path.join(CACHE, f'seal_{seal_id}.json')} (and seal.json)")
    _stage("final done")


# =========================================================================== #
# consensus: a trade runs only when other strategies of the book agree (2026-11-23)
# =========================================================================== #

# The5ers' correlated groups (the5ers_combined_strategies.CORRELATED), copied verbatim; pre-registered
# 2026-11-08 for the The5ers book. A symbol in no group is its own group with sign 1.
CONSENSUS_GROUPS = (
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
_CONSENSUS_GROUP = {s: (i, sg) for i, g in enumerate(CONSENSUS_GROUPS) for s, sg in g.items()}
CONSENSUS_RULE = (
    "CONSENSUS (2026-11-23, user: safer at a small speed cost): a member's trade is executed only if, at its "
    "entry, >= T distinct OTHER strategies of the book (copies of one strategy file count once) hold an open "
    "position in the same signed direction in its correlated group (The5ers' CORRELATED groups, pre-registered "
    "2026-11-08; other symbols alone); counted on every member's raw signals, executed or not. Members and dial "
    "are the parent seal's (chosen on 2024-25 only). The stressed Monte Carlo cuts each member's edge from the "
    "mean R of its KEPT trades.")
CONSENSUS_EVIDENCE = (
    "Year-split cross-check inside 2024-25 (greedy order fit on one year, the same (n, risk) replayed on the "
    "other; mean of both folds), 250 @ 0.04 without -> with the rule: unstressed pass 100% -> 100%, median "
    "42 -> 50 days; edge-50% pass 95.3% -> 99.0%; sym-alive-50% pass 92.9% -> 97.5%; worst 5 days -2.94% -> "
    "-2.73%; better in both folds. CAVEAT: the consensus effect was found on the canon's trades of 2024-25, "
    "2026 and the forward window, so this seal's 2026 and forward tables are NOT clean tests of the rule; the "
    "first clean test is data after 2026-11-21.")


def consensus_prep(members, prep, threshold):
    """`prep` with each member's arrays cut to the trades the consensus rule keeps:
    at its entry >= `threshold` distinct OTHER bases (`pool_file`) hold an open
    trade in the same (correlated group, signed direction); exits at a stamp
    before entries; every trade counts whether kept or not. -> (prep, info)."""
    meta, ev = [], []
    no_side = 0
    for j, m in enumerate(members):
        A = prep[m["file"]]
        if "side" not in A:
            raise ValueError(f"consensus: {m['file']} arrays carry no side (old prep file?)")
        g, sg = _CONSENSUS_GROUP.get(m["symbol"], (("sym", m["symbol"]), 1))
        for i, (e, x, sd) in enumerate(zip(A["E"].tolist(), A["X"].tolist(), A["side"].tolist())):
            no_side += sd == 0
            k = len(meta)
            meta.append((j, i, g, int(sd) * sg, m["pool_file"]))
            ev.append((int(e), 1, k))
            ev.append((int(x), -1, k))
    if no_side:
        raise ValueError(f"consensus: {no_side} trades with side 0 (the arrays lack direction)")
    ev.sort(key=lambda z: (z[0], z[1]))           # stable: exits before entries at a stamp
    counts, keep = {}, [np.zeros(len(prep[m["file"]]["E"]), bool) for m in members]
    for _ts, d, k in ev:
        j, i, g, dr, base = meta[k]
        c = counts.setdefault((g, dr), {})
        if d == 1:
            if len(c) - (1 if c.get(base, 0) > 0 else 0) >= threshold:
                keep[j][i] = True
            c[base] = c.get(base, 0) + 1
        else:
            c[base] -= 1
            if c[base] <= 0:
                del c[base]
    out = dict(prep)
    for j, m in enumerate(members):
        out[m["file"]] = _slice_arrays(prep[m["file"]], keep[j])
    kept = int(sum(int(x.sum()) for x in keep))
    return out, {"trades": len(meta), "kept": kept, "no_side": no_side}


def derive(parent_id, threshold, paths):
    """`derive --seal PARENT --consensus T`: the parent seal's members and dial +
    the consensus rule (no re-pick), scored on full IS next to the parent."""
    if threshold is None:
        raise SystemExit("derive needs --consensus T")
    spath = os.path.join(CACHE, f"seal_{parent_id}.json")
    if not os.path.exists(spath):
        raise SystemExit(f"derive: {spath} not found")
    with open(spath, encoding="utf-8") as handle:
        parent = json.load(handle)
    assert parent["id"] == parent_id
    members = [dict(m, file=m.get("key") or f"{m['file']}@{LEV_FOLDER}", pool_file=m["file"])
               for m in parent["members"]]
    risk, pick_keep = parent["risk"], parent.get("pick_keep", 1.0)
    cells, vols, all_days, _ = load_compact(("IS",), only={m["file"] for m in members})
    missing = [m["file"] for m in members if m["file"] not in cells]
    if missing:
        raise SystemExit(f"members without logs: {missing[:5]}")
    lo, hi = _window("full")
    days = _window_days(all_days, "full")
    prep = {m["file"]: load_A(cells[m["file"]]["Apath"]) for m in members}
    lacking = [f for f, A in prep.items() if "side" not in A]
    if lacking:
        raise SystemExit(f"derive: prep arrays without side: {lacking[:5]}")
    specs = {m["file"]: cells[m["file"]]["spec"] for m in members}
    dprep, info = consensus_prep(members, prep, threshold)
    print(f"consensus rule (>= {threshold} confirming strategies): kept {info['kept']} of {info['trades']} "
          f"trades (IS {IS_LO} .. {IS_HI}, {len(days)} server days, {len(members)} sleeves @ {risk}, "
          f"pick_keep {pick_keep:g}, {paths:,} paths)", flush=True)
    res = {}
    for name, px in (("parent", prep), ("derived", dprep)):
        fb = FastBook(members, risk, px, specs, vols, lo, hi, days)
        st = fast_stressed(fb, members, paths, keep=pick_keep)
        tb = book_table(members, risk, px, specs, vols, lo, hi, days, paths)
        res[name] = (st, tb)
    ps = parent["stressed"]
    st0 = res["parent"][0]
    if abs(st0["pass"] - ps["pass"]) > 0.05 or st0["median_days"] != ps["median_days"]:
        print(f"WARNING: the parent's stressed MC does not reproduce its seal: pass {st0['pass']} vs "
              f"{ps['pass']}, median days {st0['median_days']} vs {ps['median_days']}", flush=True)
    for name, label in (("parent", f"PARENT {parent_id}"), ("derived", f"+ CONSENSUS >= {threshold}")):
        st, tb = res[name]
        print(f"\n{label}\n{HEAD}")
        print(line(f"stressed (keep {pick_keep:g})", st))
        for k, s in tb.items():
            print(line(k, s))
    ident = {"parent": parent_id, "members": [m["key"] for m in parent["members"]], "risk": risk,
             "method": parent.get("method"), "consensus": threshold}
    seal_id = hashlib.sha256(json.dumps(ident, sort_keys=True).encode()).hexdigest()[:12]
    seal = dict(parent)
    seal.update({"id": seal_id, "parent": parent_id, "sealed_at": _now(),
                 "consensus": {"threshold": threshold,
                               "groups": "The5ers CORRELATED groups (pre-registered 2026-11-08), signed; "
                                         "other symbols alone",
                               "rule": CONSENSUS_RULE},
                 "stressed": {**ps, **res["derived"][0]}, "is_table": res["derived"][1],
                 "rule": parent["rule"] + " " + CONSENSUS_RULE, "grid_full": None,
                 "rule_chosen_after_2026_look": True, "consensus_evidence": CONSENSUS_EVIDENCE})
    out = os.path.join(CACHE, f"seal_{seal_id}.json")
    for name in (f"seal_{seal_id}.json", "seal.json"):
        with open(os.path.join(CACHE, name), "w", encoding="utf-8") as handle:
            json.dump(seal, handle, indent=2, default=str)
    print(f"\nderived {seal_id} from {parent_id} -> {out}")


# =========================================================================== #
# canon: a seal written AS IS into new_sandbox/results/fundednext/CANON.json
# =========================================================================== #

CANON_FILE = os.path.join(ROOT, "new_sandbox", "results", "fundednext", "CANON.json")
FWD_WINDOW = ("2026-10-13", "2026-11-21")
FWD_CACHE = os.path.join(ROOT, os.environ.get("FN_CS_FWD_CACHE") or os.path.join(".twohost", "fncs_fwd", "cache"))
PREVIOUS_CANON = {"id": "36d3b1fd2ef5", "risk": 0.04, "members": 250,
                  "seal_file": ".twohost/fncs_all/cache/seal_36d3b1fd2ef5.json",
                  "backup": ".twohost/fncs_all/cache/CANON_36d3b1fd2ef5.json"}


def _rel(path):
    return os.path.relpath(path, ROOT).replace(os.sep, "/")


def canon(seal_id, out=None):
    """`canon --seal ID`: the seal of this cache, its 2026 test and (when present)
    its forward test, written AS IS (no re-dial, no grid, no 2026 choice). The
    CANON.json it replaces is copied to PREVIOUS_CANON["backup"] first (once)."""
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
    out = out or CANON_FILE
    if out == CANON_FILE:
        backup = os.path.join(ROOT, PREVIOUS_CANON["backup"])
        if os.path.exists(CANON_FILE) and not os.path.exists(backup):
            with open(CANON_FILE, encoding="utf-8") as handle:
                old = json.load(handle)
            assert old.get("id") == PREVIOUS_CANON["id"], f"CANON.json holds {old.get('id')}, not the expected previous canon"
            shutil.copyfile(CANON_FILE, backup)
            print(f"backup {CANON_FILE} -> {backup}")
    doc = {"id": seal["id"], "risk": seal["risk"], "n": seal["n"], "method": seal["method"],
           "canon_since": datetime.now().date().isoformat(), "previous_canon": PREVIOUS_CANON,
           "seal_file": _rel(spath), "module": "new_sandbox/fundednext_combined_strategies.py",
           "live": False,
           "live_note": f"research canon only; the live FundedNext account still trades {BASELINE_ID} until a live port",
           "sealed_at": seal["sealed_at"], "rule": seal["rule"], "chosen_on": seal["chosen_on"],
           "paths": seal["paths"], "fold_paths": seal["fold_paths"], "floor": seal["floor"],
           "floor_rule": seal["floor_rule"], "candidates": seal["candidates"],
           "base_method": seal.get("base_method"), "stop": seal.get("stop"),
           "pool": ("all: every file of new_sandbox/results/fundednext/<stop>/<signal>/<wf|ss>/"
                    "<fundednext|leveraged_fundednext>/") if seal.get("pool") == "all" else seal.get("pool"),
           "pool_rule": seal.get("pool_rule"), "pick_keep": seal.get("pick_keep", 1.0),
           "env": {"FN_CS_POOL": "all", "FN_CS_CACHE": _rel(CACHE)} if seal.get("pool") == "all"
           else {"FN_CS_CACHE": _rel(CACHE)},
           "constants": seal.get("constants"), "cv": seal.get("cv"), "stressed": seal["stressed"],
           "reference_live_ladder": seal.get("reference_live_ladder"), "is_table": seal["is_table"],
           "chosen_after_2026_look": False,
           "note": "no 2026 choice in combine, membership, method or dial; the pool itself was screened on 2026",
           "test_2026": {"window": tst["window"], "first_look": tst["first_look"], "tested_at": tst["tested_at"],
                         "table": tst["table"]}}
    if fwd:
        ex = fwd.get("window_extra") or {}
        doc["forward"] = {"window": fwd["window"], "first_look": fwd["first_look"], "tested_at": fwd["tested_at"],
                          "logs": _rel(FWD_CACHE), "table": fwd["table"],
                          "realised": {k: ex.get(k) for k in ("realised_usd", "realised_pct", "closed_max_dd_pct",
                                                               "trades")},
                          "weeks": ex.get("weeks"), "real_starts": ex.get("real_starts")}
    if seal.get("consensus"):
        doc.update({"parent": seal.get("parent"), "consensus": seal["consensus"],
                    "consensus_evidence": seal.get("consensus_evidence"), "rule_chosen_after_2026_look": True,
                    "note": ("members and dial: no 2026 choice (parent seal, chosen on 2024-25 only; the pool "
                             "itself was screened on 2026). The consensus rule was chosen after looking at 2026 "
                             "and the forward window, so test_2026 and forward are not clean tests of the rule.")})
        for sub, src in (("test_2026", tst), ("forward", fwd)):
            if src and src.get("consensus") and sub in doc:
                doc[sub]["consensus"] = src["consensus"]
    doc["members"] = seal["members"]
    with open(out + ".tmp", "w", encoding="utf-8") as handle:
        json.dump(doc, handle, indent=2, default=str)
    os.replace(out + ".tmp", out)
    with open(out, encoding="utf-8") as handle:
        back = json.load(handle)
    assert back["id"] == seal_id and len(back["members"]) == seal["n"] == len(seal["members"])
    print(f"canon {seal_id}: {len(back['members'])} members @ {back['risk']} (pick_keep {back['pick_keep']:g}"
          f"{', forward ' + ' .. '.join(back['forward']['window']) if fwd else ''}) -> {out}")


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


def _window_extra(fb, members, rows, lo, hi):
    """--window extras: realised P&L of the book's trades entered in the window
    ($, % of $6,000, closed max dd %, trades, $ per exit week) and every server
    day of the window as a real-history challenge start (`real_starts`)."""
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
    members = [dict(m, file=m.get("key") or f"{m['file']}@{LEV_FOLDER}") for m in seal["members"]]
    cons = seal.get("consensus")
    if cons:                                    # the consensus rule counts strategies by their file
        members = [dict(mm, pool_file=m["file"]) for mm, m in zip(members, seal["members"])]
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
    cinfo = None
    if cons:
        prep, cinfo = consensus_prep(members, prep, cons["threshold"])
        print(f"consensus rule (>= {cons['threshold']} confirming strategies): kept {cinfo['kept']} of "
              f"{cinfo['trades']} trades")
    table = book_table(members, seal["risk"], prep, specs, vols, lo, hi, days, seal["paths"],
                       stop=seal.get("stop"))
    w_lo, w_hi = window if window else (IS_HI, TEST_HI)
    print(f"\nSEAL {seal['id']} (method {seal.get('method') or seal.get('variant') or 'live-ladder'}, {len(members)} sleeves @ "
          f"{seal['risk']}) on {'2026' if not window else 'the window'}: {w_lo} .. {w_hi} ({len(days)} server days; members' last bar "
          f"{_label(last)})" + ("  -- NOT A FIRST LOOK" if prev else "  -- first look"))
    print(HEAD)
    for label, s in table.items():
        print(line(label, s))
    extra = None
    if window:
        fb = FastBook(members, seal["risk"], prep, specs, vols, lo, hi, days)
        extra = _window_extra(fb, members, fast_rows(fb, 1.0, (), [m["file"] for m in members],
                                                    seal.get("stop")), lo, hi)
        print(f"\nrealised (trades entered in the window, keep 100%): ${extra['realised_usd']:,.2f} "
              f"({extra['realised_pct']:+.2f}% of $6,000), closed max dd {extra['closed_max_dd_pct']:.2f}%, "
              f"{extra['trades']} trades")
        for wk, v in extra["weeks"].items():
            print(f"  week of {wk} (exit): ${v:,.2f}")
        rs = extra["real_starts"]
        if rs.get("starts"):
            print(f"real-history starts (every server day of the window, in order): {rs['starts']} starts -> "
                  f"pass {rs['counts']['pass']}, max {rs['counts']['max']}, daily {rs['counts']['daily']}, "
                  f"unfinished {rs['counts']['unfinished']}; median days of passes "
                  f"{rs['median_days'] if rs['median_days'] is not None else '-'}")
    else:
        w = base["windows"]["2026"]
        print(f"\nCANON {BASELINE_ID} on 2026: {w[0]} .. {w[1]} (baseline, old MC)\n{HEAD}")
        for label, s in base["tables"]["2026"].items():
            print(line(label, s))
    out = {"seal": seal["id"], "tested_at": prev["tested_at"] if prev else _now(),
           "window": [w_lo, w_hi], "first_look": not prev, "table": table,
           **({"window_extra": extra} if window else {}),
           **({"consensus": {"threshold": cons["threshold"], "kept": cinfo["kept"], "trades": cinfo["trades"]}}
              if cons else {})}
    if prev:
        out["repeated_at"] = _now()
    tpath = os.path.join(CACHE, f"test_{seal['id']}{suffix}.json")
    with open(tpath, "w", encoding="utf-8") as handle:
        json.dump(out, handle, indent=2)
    print(f"-> {tpath}")


# =========================================================================== #
# honest: a rolling walk-forward of the canon's own recipe (greedy-ladder)
# =========================================================================== #

HC_F = {"A": "2025-01-01", "B": "2026-01-01"}         # first unseen day of each copy
HC_ELIG_MONTHS, HC_LOOKBACK_MONTHS = 6, 12
HC_GATE = {"min_trades": 30, "min_t": 1.0, "min_return": 0.0, "min_pf": 1.05}
HC_FIRST, HC_ROUND_COUNT = "2025-07-01", 16
#: the data cut (user 2026-11-22: as the canon); env FN_HC_END overrides. Nothing at or after it is read.
HC_END_CAP = os.environ.get("FN_HC_END") or "2026-10-13"
HC_FRONTIER_N = (50, 100, 200, 300, 500)
HC_TRACK_LO, HC_Y26_LO = "2025-07-01", "2026-01-01"
HC_PREP_TAG = "hc-prep-v1"


def _add_months(text, k):
    """A 'YYYY-MM-DD' date k calendar months later (day clamped to the month)."""
    import calendar
    y, m, d = int(text[:4]), int(text[5:7]), int(text[8:10])
    t = y * 12 + (m - 1) + k
    y2, m2 = t // 12, t % 12 + 1
    return f"{y2:04d}-{m2:02d}-{min(d, calendar.monthrange(y2, m2)[1]):02d}"


HC_ROUNDS = tuple(_add_months(HC_FIRST, i) for i in range(HC_ROUND_COUNT))   # 2025-07-01 .. 2026-10-01
HONEST_RULE_TEXT = (
    "HONEST ROLLING CANON (pre-registered 2026-11-22, before any honest-track number was seen). "
    "UNIVERSE: every FundedNext wf cell sealed in either fold (FN_HC_POOL), as COPIES: copy A = "
    "fold-A params (fit on 2024), unseen from F_A = 2025-01-01; copy B = fold-B params (fit on "
    "2024-2025), unseen from F_B = 2026-01-01. Key `<file>#A` / `<file>#B`. A copy's trades "
    "entered before its F are never read. Vendor signals, FundedNext fills, non-broker stops, "
    "live rules (as logged). "
    f"DATA CUT at {HC_END_CAP}, as the canon; nothing after it is read: END = min(the day after the "
    f"last server day in the logs, {HC_END_CAP}); at load every trade with exit_ts >= END, every mark "
    "at or after END and every close / server day at or after END is dropped (vols from closes "
    "before END only). "
    f"ROUNDS: cutoffs C = the 1st of every month < END, {HC_ROUNDS[0]} .. {HC_ROUNDS[-1]} "
    f"({len(HC_ROUNDS)} traded rounds; the last runs [{HC_ROUNDS[-1]}, END)), plus a FINAL cutoff "
    "at END (sealed, not traded). Env FN_HC_ROUNDS (comma list) may override the cutoff list for "
    "tests only. "
    f"AT A CUTOFF C, only trades with exit_ts < C are read. A copy is ELIGIBLE when F <= C - "
    f"{HC_ELIG_MONTHS} months. Its window W = [max(F, C - {HC_LOOKBACK_MONTHS} months), C): trades "
    "with W.lo <= entry_ts and exit_ts < C. "
    f"SCREEN on W (the canon's export gate without the shift test): >= {HC_GATE['min_trades']} "
    f"trades; t = mean(R) / (sd(R) / sqrt(n)) >= {HC_GATE['min_t']} with R = points / distance "
    "(distance > 0); return % at 1x on fixed $6,000 (`_closed(_pnl(trades, spec, vol, 1.0, "
    f"1.0))[0]`) > {HC_GATE['min_return']:g}; profit factor of those $ P&L (sum wins / |sum "
    f"losses|) >= {HC_GATE['min_pf']}. "
    "ROWS: as `window_rows(..., leverage=\"ladder\")` but on W: k = `_fold_k(W trades)` (highest "
    f"whole k <= {LEV_CAP:g} with W closed dd <= {LEV_TARGET_DD:g}%, floor 1), "
    "ret1/return/trades/sharpe/r_mean/r_s2/minlot_usd computed on W and W's server days. `folder` "
    "= \"honest\", `pool_file` = the cell file, `source_pool` = \"fn_any/\" + copy. "
    "MEMBERSHIP: `greedy_orders` logic unchanged (EB posterior mean R with prior over the round's "
    f"screened rows, covariance of daily $ P&L at the row's lots with correlation shrunk "
    f"{GREEDY_SHRINK:.0%} toward the mean, start at best mu/sigma, add the row maximising "
    f"sum(mu)/sqrt(w'Sw), skip corr > {GREEDY_MAX_CORR}, to max(SIZES) = {max(SIZES)}) over W and "
    f"W's server days, for every r in RISKS_CS = {RISKS_CS}. "
    f"DIAL: every (n in SIZES = {SIZES} with n <= order length, r in RISKS_CS): members = "
    "orders[r][:n]; `fast_stressed` on W (prep = each member's W trades with marks, W's server "
    f"days), `--fold-paths` paths (default 4,000), STRESS_SEED = {STRESS_SEED} (each symbol a dud "
    f"in {fc.DUD_SHARE:.0%} of {fc.DRAWS} draws). PICK: `pick(grid, floor)` (floor = the canon's "
    "2024-2025 sym-alive-50% stressed pass from baseline.json; stressed pass >= floor -> fewest "
    "median days -> fewest expected -> higher pass -> more members; none above the floor -> "
    "highest pass, FLAGGED but still traded). "
    "TRADE: the picked book's members' trades with entry_ts in [C, next cutoff) at their k and the "
    "picked r; open trades run to their own exit (they may exit after the next cutoff). The last "
    "traded round runs to END. "
    f"SCORE (once): the joined AUTO track and the fixed-dial FRONTIER tracks (n in {HC_FRONTIER_N} "
    f"x r in RISKS_CS, members = orders[r][:n] in every round, no pick), on the windows TRACK = "
    f"{HC_TRACK_LO}..END and Y26 = {HC_Y26_LO}..END (the canon's 2026 test window); Monte Carlo `mc_paths(rows, --paths (default 10,000), {TABLE_SEED})` on "
    "the track's day rows, plus every real-history start. "
    f"Challenge: $6,000, phase targets {fc.PHASE_TARGETS}, daily loss ${fc.DAILY_LOSS:g}, max loss "
    f"${fc.MAX_LOSS:g}, min {fc.MIN_DAYS} traded days, MC blocks of {fc.MC_BLOCK_DAYS} days, "
    f"{fc.MC_MAX_DAYS} days max.")
#: how the code reads the rule where the text leaves a choice (written before any run)
HONEST_RULE_NOTES = (
    "Eligible copies of one round can have different W (copy A vs copy B from 2026-07-01, and at "
    "END): each copy's rows read its own W trades and its own W's server days. GREEDY, no "
    "dilution: a row's mu = EB posterior mean R x mean $ risk x its W trades / the server days in "
    "ITS OWN W; its sd = the sample sd of its daily $ P&L over its own W days; the covariance "
    "matrix lives on the round window RW = the union of the eligible copies' W = [min W.lo, C), "
    "but each pair's correlation is estimated on the days both rows' W cover (pairwise overlap; "
    "an overlap under 30 server days -> correlation 0 before the 50% shrink toward the mean); "
    "the corr > 0.9 skip uses these correlations. With every row on one W this is exactly "
    "`greedy_orders` (asserted in the self-test). The dial's stressed Monte Carlo runs on RW and "
    "RW's server days (a copy contributes only its own W trades). The canon comparison is read "
    "only from new_sandbox/results/fundednext/CANON.json key test_2026. Screen: trades = count of W trades; t uses the sample sd (ddof 1) and n = the trades "
    "with distance > 0 (t = 0 when n < 2 or sd = 0); PF with no losing $ trade = infinite. A "
    "cutoff on or after END is dropped. Track windows: every piece's entry window is clipped to "
    "the scored window (trades entered inside it, each to its own exit; days = the window's "
    "server days). A window with <= MC_BLOCK_DAYS server days gets no Monte Carlo. Real-history "
    "starts: `_phase`'s checks on the actual day rows in order from every start day; phase 2 "
    "starts on the day after phase 1 passed; ran out of rows (or MC_MAX_DAYS) = unfinished.")


def _hc_paths():
    def at(env, default):
        p = os.environ.get(env) or default
        return p if os.path.isabs(p) else os.path.join(ROOT, p)
    return (at("FN_HC_LOGS", os.path.join(".twohost", "hc_logs", "cache")),
            at("FN_HC_POOL", os.path.join(".twohost", "fn_any", "pool")),
            at("FN_HC_BASELINE", os.path.join(".twohost", "fncs_logs", "cache", "baseline.json")))


def hc_load(logs_dir, pool_dir, only=None, cut=None):
    """The copies in compact form, one group pickle at a time. {key: {meta, spec,
    F, compact marks-free arrays E/X/pts/dist/entry of the trades entered from
    F (real New York), "Apath": the same trades WITH marks on disk
    (`_member_arrays`, CACHE/honest_prep/)}}, vols, server days, pool meta."""
    meta = {}
    for path in sorted(glob.glob(os.path.join(pool_dir, "*.json"))):
        if os.path.basename(path) in ("SURVIVORS.json", "SUMMARY.json", "FILTERED.json", "CANON.json"):
            continue
        with open(path, encoding="utf-8") as handle:
            c = json.load(handle)
        if "symbol" in c and "file" in c:
            meta[c["file"]] = {k: c.get(k) for k in ("symbol", "family", "bar_minutes", "window", "file", "params")}
    prep_dir = os.path.join(CACHE, "honest_prep")
    os.makedirs(prep_dir, exist_ok=True)
    cut = _stamp(HC_END_CAP) if cut is None else cut      # nothing at or after it is kept
    copies, closes, days = {}, {}, set()
    files = sorted(glob.glob(os.path.join(logs_dir, "[AB]_*.pkl")))
    for i, path in enumerate(files, 1):
        fold, sym, bar, window = os.path.basename(path)[:-4].split("_")
        if only and sym not in only:
            continue
        F = _stamp(HC_F[fold])
        shift = _shift_hours(sym, window) * 3600
        gsig = (f"{HC_PREP_TAG}|{os.path.abspath(logs_dir)}|{os.path.basename(path)}|"
                f"{os.path.getmtime(path)}|cut {cut}")
        with open(path, "rb") as handle:
            got = pickle.load(handle)
        for name, entry in got["cells"].items():
            m = meta.get(name)
            if m is None or not (m.get("params") or {}).get(fold):
                continue                       # not sealed in this fold: no copy
            key = f"{name}#{fold}"
            assert key not in copies, key
            moved = [dict(t, entry_ts=t["entry_ts"] - shift, exit_ts=t["exit_ts"] - shift,
                          marks=[(s - shift, w, c_) for s, w, c_ in t["marks"] if s - shift < cut])
                     for t in entry["trades"] if t["entry_ts"] - shift >= F and t["exit_ts"] - shift < cut]
            assert all(t["exit_ts"] < cut and all(s < cut for s, _, _ in t["marks"]) for t in moved), key
            apath = os.path.join(prep_dir, hashlib.md5(f"{gsig}|{key}".encode()).hexdigest()[:24] + ".pkl")
            if not os.path.exists(apath):
                A = _member_arrays(moved)
                with open(apath + ".tmp", "wb") as handle:
                    pickle.dump(A, handle, protocol=5)
                os.replace(apath + ".tmp", apath)
                del A
            copies[key] = {"key": key, "file": name, "copy": fold, "symbol": sym, "family": m["family"],
                           "bar": int(bar), "window": window, "spec": got["spec"], "F": F,
                           "Flabel": HC_F[fold], "Apath": apath,
                           "E": np.array([t["entry_ts"] for t in moved], np.int64),
                           "X": np.array([t["exit_ts"] for t in moved], np.int64),
                           "pts": np.array([t["points"] for t in moved], float),
                           "dist": np.array([t["distance"] for t in moved], float),
                           "entry": np.array([t["entry"] for t in moved], float)}
            assert (copies[key]["E"] >= F).all()
            del moved
        # closes / server days at or after the cut are never read (vols from earlier closes only)
        kept = {d: v for d, v in got["closes"].items() if d * DAY < cut}
        closes.setdefault(sym, {}).update(kept)
        days.update(d for d in (got["days"] if window == "rth" else kept) if d * DAY - SERVER_OFFSET < cut)
        del got
        if i % 100 == 0:
            print(f"  loaded {i}/{len(files)} groups, {len(copies)} copies [main RSS {_rss_mb()} MB]", flush=True)
    return copies, {s: daily_multipliers(c) for s, c in closes.items()}, sorted(days), meta


def _hc_days(all_days, lo, hi):
    return [d for d in all_days if lo <= d * DAY - SERVER_OFFSET < hi]


def _hc_sub(c, keep):
    return {k: c[k][keep] for k in ("E", "X", "pts", "dist", "entry")}


def _hc_pnl(c, spec, vol, k, risk):
    """`_pnl` on compact arrays ([(exit, $ P&L, $ risk)] in list order; `_lots_vec`
    = `fundednext_combined._lots` elementwise, the same products in the same order)."""
    lots = _lots_vec(spec, c, k, risk, vol)
    m = lots > 0
    money = spec["multiplier"]
    p = c["pts"][m] * lots[m] * money
    q = c["dist"][m] * lots[m] * money
    return list(zip(c["X"][m].tolist(), p.tolist(), q.tolist()))


def _hc_screen(c, spec, vol):
    """THE SCREEN on a copy's W trades: (passed, figures)."""
    n = len(c["E"])
    ok_d = c["dist"] > 0
    R = (c["pts"][ok_d] / c["dist"][ok_d]).tolist()
    t = 0.0
    if len(R) > 1:
        mean = sum(R) / len(R)
        sd = math.sqrt(sum((x - mean) ** 2 for x in R) / (len(R) - 1))
        t = mean / (sd / math.sqrt(len(R))) if sd > 0 else 0.0
    pn = _hc_pnl(c, spec, vol, 1.0, 1.0)
    ret = _closed(pn)[0]
    wins = sum(p for _, p, _ in pn if p > 0)
    losses = -sum(p for _, p, _ in pn if p < 0)
    pf = wins / losses if losses > 0 else (float("inf") if wins > 0 else 0.0)
    ok = (n >= HC_GATE["min_trades"] and t >= HC_GATE["min_t"] and ret > HC_GATE["min_return"]
          and pf >= HC_GATE["min_pf"])
    return ok, {"trades": n, "t": t, "return": ret, "pf": pf}


_ROW_KEEP = ("file", "pool_file", "folder", "source_pool", "symbol", "family", "k", "ret1", "return",
             "trades", "sharpe", "r_mean", "minlot_usd", "metric")


HC_MIN_OVERLAP = 30          # pairwise W overlap (server days) below which a correlation is 0


def _hc_greedy_orders(rows, cells, vols, w, days, own):
    """`greedy_orders` with each row on ITS OWN W (`own`: {key: W.lo}; W.hi = the
    cutoff): mu = EB posterior x mean $ risk x its W trades / its own W's server
    days; sd over its own W days; each pair's correlation on the days both W
    cover (< HC_MIN_OVERLAP days -> 0), then the same 50% shrink, start, forward
    selection and corr > 0.9 skip. All rows on one W (>= HC_MIN_OVERLAP days) ->
    exactly `greedy_orders` (self-test)."""
    keys = sorted(rows)
    m = np.array([rows[k]["r_mean"] for k in keys])
    s2 = np.array([rows[k]["r_s2"] for k in keys])
    mu0 = float(m.mean()) if len(m) else 0.0
    tau2 = max(0.0, float(m.var(ddof=1)) - float(s2.mean())) if len(m) > 1 else 0.0
    post = {k: (mu0 + tau2 / (tau2 + s2[i]) * (m[i] - mu0) if tau2 + s2[i] > 0 else mu0)
            for i, k in enumerate(keys)}
    ix = {d: i for i, d in enumerate(days)}
    start = np.array([d * DAY - SERVER_OFFSET for d in days], np.int64)
    orders = {}
    for r in RISKS_CS:
        elig = [rows[k] for k in keys if _fits(rows[k], r)]
        X = np.zeros((len(days), len(elig)))
        mu = np.zeros(len(elig))
        g_of = np.array([own[row["file"]] for row in elig], np.int64)
        for j, row in enumerate(elig):
            c = cells[row["file"]]
            pn = _pnl(_window_trades(c, w), c["spec"], vols.get(c["symbol"], {}), row["k"], r)
            for x, p, _ in pn:
                i = ix.get(server_day(x))
                if i is not None:
                    X[i, j] += p
            n_own = int((start >= g_of[j]).sum())
            if pn and n_own:
                mu[j] = post[row["file"]] * (sum(q for _, _, q in pn) / len(pn)) * len(pn) / n_own
        groups = sorted(set(g_of.tolist()))
        mask = {g: start >= g for g in groups}
        sd = np.zeros(len(elig))
        for g in groups:
            cols = np.flatnonzero(g_of == g)
            if mask[g].sum() > 1:
                sd[cols] = X[mask[g]].std(axis=0, ddof=1)[cols]
        idx = np.nonzero(sd > 0)[0]
        if not len(idx):
            orders[r] = []
            continue
        mu, sd, n = mu[idx], sd[idx], len(idx)
        gi = g_of[idx]
        corr = np.zeros((n, n))
        for a_, ga in enumerate(groups):
            for gb in groups[a_:]:
                ca, cb = np.flatnonzero(gi == ga), np.flatnonzero(gi == gb)
                if not len(ca) or not len(cb):
                    continue
                ov = mask[ga] & mask[gb]
                if ga == gb:
                    cc = np.corrcoef(X[ov][:, idx[ca]], rowvar=False).reshape(len(ca), len(ca))                         if ov.sum() >= HC_MIN_OVERLAP else np.eye(len(ca))
                    corr[np.ix_(ca, ca)] = cc
                    continue
                if ov.sum() < HC_MIN_OVERLAP:
                    continue
                cols = np.concatenate([idx[ca], idx[cb]])
                cc = np.corrcoef(X[ov][:, cols], rowvar=False).reshape(len(cols), len(cols))
                blk = np.nan_to_num(cc[:len(ca), len(ca):], nan=0.0)
                corr[np.ix_(ca, cb)] = blk
                corr[np.ix_(cb, ca)] = blk.T
        corr = np.nan_to_num(corr, nan=0.0)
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


def _hc_round_rows(L):
    """Screen every eligible copy of a round on its W; rows on each copy's own
    W; (rows, cells, {key: W.lo})."""
    C, rlo, vols = L["C"], L["lo"], L["vols"]
    screened, cells = {}, {}
    for key, c in L["cells"].items():
        assert (c["X"] < C).all() and (c["E"] >= c["wlo"]).all() and (c["E"] >= c["F"]).all(), key
        assert c["wlo"] >= rlo
        ok, _ = _hc_screen(c, c["spec"], vols.get(c["symbol"], {}))
        if not ok:
            continue
        screened[key] = c["wlo"]
        trades = [{"entry_ts": e, "exit_ts": x, "points": p, "distance": d, "entry": en}
                  for e, x, p, d, en in zip(c["E"].tolist(), c["X"].tolist(), c["pts"].tolist(),
                                            c["dist"].tolist(), c["entry"].tolist())]
        cells[key] = {"symbol": c["symbol"], "family": c["family"], "folder": "honest",
                      "pool_file": c["file"], "source_pool": "fn_any/" + c["copy"], "k": None,
                      "spec": c["spec"], "IS": trades}
    rows = {}
    for wlo in sorted(set(screened.values())):
        group = {k: cells[k] for k, w in screened.items() if w == wlo}
        rows.update(window_rows(group, vols, (wlo, C), "ladder", _hc_days(L["all_days"], wlo, C)))
    return rows, cells, screened


def _hc_round_unit(path):
    """One cutoff's membership: screen every eligible copy on its W, rows on W,
    greedy orders (each row on its own W) on the round window. Reads only the
    round's light pickle (W trades, every exit < C -- asserted)."""
    t0 = time.time()
    with open(path, "rb") as handle:
        L = pickle.load(handle)
    rows, cells, screened = _hc_round_rows(L)
    orders = (_hc_greedy_orders(rows, cells, L["vols"], (L["lo"], L["C"]), L["days"], screened) if rows
              else {r: [] for r in RISKS_CS})
    orders = {r: [{f: m[f] for f in _ROW_KEEP} for m in o] for r, o in orders.items()}
    return {"C": L["label"], "eligible": len(L["cells"]), "screened": len(screened), "rows": len(rows),
            "orders": orders, "secs": round(time.time() - t0, 1)}


def _hc_round_light(copies, vols, all_days, label):
    """The light input of one cutoff: every eligible copy's W trades (no marks)."""
    C = _stamp(label)
    elig_by = _stamp(_add_months(label, -HC_ELIG_MONTHS))
    back = _stamp(_add_months(label, -HC_LOOKBACK_MONTHS))
    cells = {}
    for key, c in copies.items():
        if c["F"] > elig_by:
            continue
        wlo = max(c["F"], back)
        keep = (c["E"] >= wlo) & (c["X"] < C)
        sub = _hc_sub(c, keep)
        assert (sub["X"] < C).all()
        cells[key] = {**sub, **{f: c[f] for f in ("file", "copy", "symbol", "family", "spec", "F")},
                      "wlo": wlo}
    rlo = min((c["wlo"] for c in cells.values()), default=back)
    syms = {c["symbol"] for c in cells.values()}
    return {"label": label, "C": C, "lo": rlo, "days": _hc_days(all_days, rlo, C), "all_days": all_days,
            "vols": {s: vols[s] for s in syms if s in vols}, "cells": cells}


def _hc_memberships(copies, vols, all_days, labels, workers):
    """Every cutoff's membership as units of a local spawn pool; a finished
    round (same light input) is reused from CACHE."""
    out, todo = {}, []
    for label in labels:
        light = _hc_round_light(copies, vols, all_days, label)
        blob = pickle.dumps(light, protocol=5)
        sig = hashlib.md5(blob + LOG_RULE.encode()).hexdigest()[:12]
        res = os.path.join(CACHE, f"honest_orders_{label}_{sig}.pkl")
        if os.path.exists(res):
            with open(res, "rb") as handle:
                out[label] = pickle.load(handle)
            print(f"  round {label}: reused ({out[label]['screened']} screened)", flush=True)
            continue
        path = os.path.join(CACHE, f"_hc_light_{label}_{sig}.pkl")
        with open(path, "wb") as handle:
            handle.write(blob)
        print(f"  round {label}: {len(light['cells'])} eligible copies -> {path} "
              f"[main RSS {_rss_mb()} MB]", flush=True)
        todo.append((label, path, res))
        del light, blob
    if todo:
        with multiprocessing.get_context("spawn").Pool(max(1, min(workers, len(todo)))) as pool:
            for (label, path, res), got in zip(todo, pool.imap(_hc_round_unit, [t[1] for t in todo])):
                with open(res + ".tmp", "wb") as handle:
                    pickle.dump(got, handle, protocol=5)
                os.replace(res + ".tmp", res)
                os.remove(path)
                out[label] = got
                print(f"  round {label}: {got['eligible']} eligible, {got['screened']} screened, "
                      f"orders {max((len(o) for o in got['orders'].values()), default=0)} "
                      f"({got['secs']} s)", flush=True)
    return out


# ---- the dial grid: one queue of (round, n, r) units ---------------------- #

def _hc_grid_job(job):
    label, n, risk = job
    t0 = time.time()
    s = _state(label)
    members = s["orders"][risk][:n]
    fb = FastBook(members, risk, s["prep"], s["specs"], s["vols"], s["lo"], s["hi"], s["days"])
    st = fast_stressed(fb, members, s["paths"])
    return {"round": label, "n": n, "risk": risk, "members": len(members), **st,
            "secs": round(time.time() - t0, 2)}


def _hc_unit_path(unit):
    return os.path.join(CACHE, "honest_units", unit + ".pkl")


def _hc_unit(item):
    job, unit = item
    if twohost.enabled():
        if not twohost.claim(unit):
            return None
        got = _hc_grid_job(job)
        twohost.finish(unit, got)
        return got
    got = _hc_grid_job(job)
    path = _hc_unit_path(unit)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "wb") as handle:
        pickle.dump(got, handle, protocol=5)
    os.replace(path + ".tmp", path)
    return got


def _hc_pool(items, workers, states):
    out, t0 = [], time.time()
    if not items:
        return out
    with multiprocessing.get_context("spawn").Pool(max(1, min(workers, len(items))), _init,
                                                   (states,)) as pool:
        # chunks keep a worker on one round's state (items are ordered by round)
        for i, got in enumerate(pool.imap(_hc_unit, items, chunksize=4), 1):
            out.append(got)
            if i % max(1, len(items) // 20) == 0 or i == len(items):
                print(f"  grid {i}/{len(items)} ({(time.time() - t0) / 60:.1f} min) "
                      f"[main RSS {_rss_mb()} MB]", flush=True)
    return out


def _hc_mac_grid(spec, workers):
    with open(os.path.join(ROOT, spec), "rb") as handle:
        s = pickle.load(handle)
    _hc_pool(list(zip(s["jobs"], s["units"]))[::-1], workers, s["states"])
    print("twohost: Mac side finished", flush=True)


def _hc_state_file(label, copies, vols, all_days, got, fold_paths, write=True):
    """One round's grid state (orders + W prep WITH marks of every member of any
    order), named by its content; written once (`write`=False: name only)."""
    orders = got["orders"]
    sig = hashlib.md5(json.dumps({"C": label, "paths": fold_paths, "log": LOG_RULE,
                                  "orders": {str(r): [[m["file"], m["k"]] for m in o] for r, o in orders.items()}},
                                 sort_keys=True).encode()).hexdigest()[:12]
    path = os.path.join(CACHE, f"_hc_state_{label}_{sig}.pkl")
    if write and not os.path.exists(path):
        C = _stamp(label)
        used = sorted({m["file"] for o in orders.values() for m in o})
        wlo = {k: max(copies[k]["F"], _stamp(_add_months(label, -HC_LOOKBACK_MONTHS))) for k in used}
        rlo = min(wlo.values(), default=C)
        prep = {}
        for k in used:
            A = load_A(copies[k]["Apath"])
            prep[k] = _slice_arrays(A, (A["E"] >= wlo[k]) & (A["X"] < C))
            assert (prep[k]["X"] < C).all() and (prep[k]["E"] >= wlo[k]).all(), k
            del A
        state = {"orders": orders, "lo": rlo, "hi": C, "days": _hc_days(all_days, rlo, C), "paths": fold_paths,
                 "prep": prep, "specs": {k: copies[k]["spec"] for k in used},
                 "vols": {s: vols[s] for s in {copies[k]["symbol"] for k in used} if s in vols}}
        with open(path + ".tmp", "wb") as handle:
            pickle.dump(state, handle, protocol=5)
        os.replace(path + ".tmp", path)
        del prep, state
    return path, sig


def _hc_grid(copies, vols, all_days, rounds, fold_paths, workers):
    """Every round's dial grid in ONE queue (PC + Mac with TWOHOST_RUN, else a
    local pool); finished units are reused. {round: [grid cells]}."""
    files, jobs, units = {}, [], []
    for label, got in rounds.items():
        if not any(got["orders"].values()):
            continue
        files[label], sig = _hc_state_file(label, copies, vols, all_days, got, fold_paths, write=False)
        cells = sorted(((n, r) for r in RISKS_CS for n in SIZES if n <= len(got["orders"][r])),
                       key=lambda j: (-j[0], j[1]))
        mine = [twohost.unit_id("hc_grid", label, sig, n, r, fold_paths) for n, r in cells]
        jobs += [(label, n, r) for n, r in cells]
        units += mine
        # a local run builds a round's state only when one of its units is missing
        if twohost.enabled() or not all(os.path.exists(_hc_unit_path(u)) for u in mine):
            _hc_state_file(label, copies, vols, all_days, got, fold_paths)
        print(f"  round {label}: {len(cells)} grid units -> {os.path.basename(files[label])} "
              f"[main RSS {_rss_mb()} MB]", flush=True)
    print(f"grid: {len(jobs)} (round, n, r) units, {fold_paths:,} paths each", flush=True)
    if twohost.enabled():
        rel = {k: os.path.relpath(p, ROOT).replace(os.sep, "/") for k, p in files.items()}
        tag = hashlib.md5("|".join(units).encode()).hexdigest()[:12]
        spec = os.path.join(CACHE, f"_hc_grid_spec_{tag}.pkl")
        with open(spec, "wb") as handle:
            pickle.dump({"jobs": jobs, "units": units, "states": rel}, handle)
        twohost.push([*files.values(), spec])
        twohost.start_mac("new_sandbox.fundednext_combined_strategies",
                          ["_hcgrid", os.path.relpath(spec, ROOT).replace(os.sep, "/")], f"hc_grid_{tag}.log")
        _hc_pool(list(zip(jobs, units)), workers, rel)
        got = twohost.collect(units)
        res = [got[u] for u in units]
    else:
        todo = [(j, u) for j, u in zip(jobs, units) if not os.path.exists(_hc_unit_path(u))]
        print(f"  {len(jobs) - len(todo)} units reused from {os.path.join(CACHE, 'honest_units')}", flush=True)
        try:
            _hc_pool(todo, workers, files)
        finally:
            for p in files.values():
                if os.path.exists(p):
                    os.remove(p)
        res = []
        for u in units:
            with open(_hc_unit_path(u), "rb") as handle:
                res.append(pickle.load(handle))
    by = {}
    for c in res:
        if c:
            by.setdefault(c["round"], []).append(c)
    return by


# ---- tracks ---------------------------------------------------------------- #

def _hc_phase(rows, s, target):
    """`fundednext_combined._phase` on the actual day rows from index s, in
    order (no RNG, no blocks): (outcome, days used, next index)."""
    equity, used, traded = ACCOUNT, 0, 0
    goal, floor = ACCOUNT + target, ACCOUNT - fc.MAX_LOSS
    i = s
    while used < fc.MC_MAX_DAYS:
        if i >= len(rows):
            return "unfinished", used, i
        ret, dip, did, gap = rows[i]
        i += 1
        used += 1
        low = equity * (1 + dip)
        ref = equity * (1 + gap)
        if low <= floor:
            return "max", used, i
        if low <= ref - fc.DAILY_LOSS:
            return "daily", used, i
        equity *= 1 + ret
        traded += did
        if equity <= floor:
            return "max", used, i
        if equity >= goal and traded >= fc.MIN_DAYS:
            return "pass", used, i
    return "unfinished", used, i


def real_starts(rows):
    """Every real-history start: phase 1 from start day s, phase 2 (fresh $6,000)
    from the day after it passed. Outcome pass / max / daily / unfinished."""
    res = []
    for s in range(len(rows)):
        total, out = 0, None
        i = s
        for target in fc.PHASE_TARGETS:
            out, used, i = _hc_phase(rows, i, target)
            total += used
            if out != "pass":
                break
        res.append((out, total))
    n = len(res)
    if not n:
        return {"starts": 0}
    won = sorted(d for o, d in res if o == "pass")

    def pct(q):
        return won[min(len(won) - 1, int(q * len(won)))] if won else None
    fin = sum(o != "unfinished" for o, _ in res)
    return {"starts": n, **{k: round(100 * sum(o == k for o, _ in res) / n, 1)
                            for k in ("pass", "max", "daily", "unfinished")},
            "counts": {k: sum(o == k for o, _ in res) for k in ("pass", "max", "daily", "unfinished")},
            "median_days": pct(0.5), "p90_days": pct(0.9),
            "pass_finished": round(100 * len(won) / fin, 1) if fin else None}


def _hc_monthly(fb):
    """Realised $ (by exit month, New York) and the closed-balance drawdown
    reached inside each month (peak carried from the track start)."""
    pnl = fb._marks([0.0] * len(fb.mean_r))[0]
    xo = np.lexsort((pnl, fb.X))
    bal = peak = ACCOUNT
    out = {}
    for x, p in zip(fb.X[xo].tolist(), pnl[xo].tolist()):
        m = _label(x)[:7]
        row = out.setdefault(m, {"trades": 0, "realised": 0.0, "closed_dd_pct": 0.0})
        bal += p
        peak = max(peak, bal)
        row["trades"] += 1
        row["realised"] += p
        row["closed_dd_pct"] = max(row["closed_dd_pct"], 100 * (peak - bal) / peak)
    return {m: {k: round(v, 2) if isinstance(v, float) else v for k, v in r.items()} for m, r in sorted(out.items())}


def _hc_track_job(p):
    """One track (AUTO or a fixed dial) scored on every window."""
    t0 = time.time()
    spans = {}
    for pc in p["pieces"]:
        spans.setdefault(pc["file"], []).append((pc["lo"], pc["hi"]))
    prep = {}
    for key, path in p["apaths"].items():
        A = load_A(path)
        keep = np.zeros(len(A["E"]), bool)
        for lo, hi in spans[key]:
            keep |= (A["E"] >= lo) & (A["E"] < hi)
        prep[key] = _slice_arrays(A, keep)
        del A
    out = {}
    for wname, (wlo, whi, days) in p["windows"].items():
        mem = [dict(pc, lo=max(pc["lo"], wlo), hi=min(pc["hi"], whi)) for pc in p["pieces"]
               if max(pc["lo"], wlo) < min(pc["hi"], whi)]
        res = {"days": len(days), "pieces": len(mem), "stats": None}
        if mem and days:
            fb = FastBook(mem, mem[0]["risk"], prep, p["specs"], p["vols"], wlo, whi, days)
            rows = fast_rows(fb, 1.0, (), [m["file"] for m in mem])
            res["trades"] = fb.n
            if len(rows) > fc.MC_BLOCK_DAYS:
                res["stats"] = mc_stats(mc_paths(rows, p["paths"], TABLE_SEED))
            if p["detail"]:
                res["real"] = real_starts(rows)
                if wname == "TRACK":
                    res["monthly"] = _hc_monthly(fb)
            del fb, rows
        out[wname] = res
    return p["name"], out, round(time.time() - t0, 1)


def _hc_pieces(rounds_order, rounds, END, dial):
    """[(piece)] of a track: per traded round, the members of `dial(round)` ->
    (n, r) or None, entered in [C, next cutoff) (the last to END)."""
    pieces = []
    for i, label in enumerate(rounds_order):
        nxt = _stamp(rounds_order[i + 1]) if i + 1 < len(rounds_order) else END
        d = dial(label)
        if d is None:
            continue
        n, r = d
        for m in rounds[label]["orders"].get(r, [])[:n]:
            pieces.append({"file": m["file"], "k": m["k"], "symbol": m["symbol"], "risk": r,
                           "lo": _stamp(label), "hi": nxt, "round": label})
    return pieces


def _hc_selftest(copies, vols, all_days, verbose=True):
    """(1) FastBook with the book-level risk/window == the same values passed per
    member (rows() identical tuples); (2) a mixed book (per-member risk and
    entry windows) == `day_rows` of `size` per member in Python; (3) `_hc_pnl` ==
    `_pnl`; (4) `real_starts`' phase == `_phase` with blocks laid end to end."""
    lo, hi = _stamp("2025-02-01"), _stamp("2025-12-01")
    pick_ = [k for k in sorted(copies) if ((copies[k]["E"] >= lo) & (copies[k]["E"] < hi)).sum() >= 30][:12]
    assert pick_, "selftest: no copy with 30 trades in 2025-02..2025-12"
    prep = {k: load_A(copies[k]["Apath"]) for k in pick_}
    specs = {k: copies[k]["spec"] for k in pick_}
    days = _hc_days(all_days, lo, hi)
    base = [{"file": k, "k": float(1 + i % 3), "symbol": copies[k]["symbol"]} for i, k in enumerate(pick_)]
    a = FastBook(base, 0.05, prep, specs, vols, lo, hi, days).rows([0.0] * len(base))
    b = FastBook([dict(m, risk=0.05, lo=lo, hi=hi) for m in base], 0.3, prep, specs, vols, 0, 1, days).rows(
        [0.0] * len(base))
    assert a == b, "selftest: per-member overrides change FastBook rows"
    mid = _stamp("2025-07-01")
    mixed = [dict(m, risk=(0.03, 0.1, 0.075)[i % 3], lo=lo if i % 2 else mid, hi=mid if i % 2 else hi)
             for i, m in enumerate(base)]
    fast = FastBook(mixed, 0.05, prep, specs, vols, lo, hi, days).rows([0.0] * len(mixed))
    trades_of = {}
    for k, A in prep.items():
        tl = [{"entry_ts": e, "exit_ts": x, "points": p, "distance": d, "entry": en, "marks": []}
              for e, x, p, d, en in zip(A["E"].tolist(), A["X"].tolist(), A["pts"].tolist(),
                                        A["dist"].tolist(), A["entry"].tolist())]
        for o, s_, w, c_ in zip(A["mown"].tolist(), A["ms"].tolist(), A["mw"].tolist(), A["mc"].tolist()):
            tl[o]["marks"].append((s_, w, c_))
        trades_of[k] = tl
    sized = []
    for m in mixed:
        sized += fc.size([(m["file"], specs[m["file"]], m["symbol"], m["k"], m["risk"])], trades_of, vols,
                         m["lo"], m["hi"])
    slow = day_rows(sized, days)
    assert fast == slow, "selftest: mixed FastBook != Python day_rows"
    # own-W greedy == `greedy_orders` when every row shares one W
    lab = "2025-10-01"
    L = _hc_round_light({k: c for k, c in copies.items() if c["copy"] == "A"}, vols, all_days, lab)
    L["cells"] = {k: L["cells"][k] for k in sorted(L["cells"])[:400]}
    grows, gcells, gown = _hc_round_rows(L)
    assert len(set(gown.values())) == 1 and grows, "selftest: greedy check needs one shared W"
    ref_o = greedy_orders(grows, gcells, L["vols"], (L["lo"], L["C"]), L["days"])
    own_o = _hc_greedy_orders(grows, gcells, L["vols"], (L["lo"], L["C"]), L["days"], gown)
    assert own_o == ref_o, "selftest: own-W greedy != greedy_orders on one shared W"
    n_greedy = (len(grows), max(len(o) for o in ref_o.values()))
    for k in pick_:
        c = copies[k]
        vol = vols.get(c["symbol"], {})
        assert _hc_pnl(c, c["spec"], vol, 2.0, 0.05) == _pnl(
            [{"entry_ts": e, "exit_ts": x, "points": p, "distance": d, "entry": en}
             for e, x, p, d, en in zip(c["E"].tolist(), c["X"].tolist(), c["pts"].tolist(),
                                       c["dist"].tolist(), c["entry"].tolist())],
            c["spec"], vol, 2.0, 0.05), f"selftest: _hc_pnl != _pnl on {k}"

    class Blocks:                                   # `_phase`'s rng, blocks end to end from s
        def __init__(self, s):
            self.s = s

        def randrange(self, a, b):
            v, self.s = self.s, self.s + fc.MC_BLOCK_DAYS
            return v
    rows = FastBook(base, 0.2, prep, specs, vols, lo, hi, days).rows([0.0] * len(base))
    checked = 0
    for s in range(len(rows)):
        for target in fc.PHASE_TARGETS:
            mine = _hc_phase(rows, s, target)
            if mine[0] == "unfinished":
                continue
            ref = fc._phase(rows, Blocks(s), target)
            assert (mine[0], mine[1]) == (ref[0], ref[1]), ("selftest: real phase", s, mine, ref)
            checked += 1
    if verbose:
        print(f"selftest OK: {len(pick_)} copies, {len(days)} days; uniform == per-member rows "
              f"({len(a)} rows, bit for bit); mixed per-member book == Python day_rows; _hc_pnl == "
              f"_pnl; real-history phase == _phase on {checked} finished (start, phase) pairs; own-W greedy == "
              f"greedy_orders on one shared W ({n_greedy[0]} rows, orders to {n_greedy[1]})", flush=True)
    return checked


def _hc_print_table(title, res):
    print(f"\n{title}\n{HEAD}")
    for wname, r in res.items():
        print(line(wname, r["stats"]) if r.get("stats") else f"{wname:22}  (no Monte Carlo: {r['days']} "
              f"server days, {r['pieces']} pieces)")


def honest(workers, paths, fold_paths, selftest_only=False):
    logs_dir, pool_dir, bpath = _hc_paths()
    only = set(filter(None, (os.environ.get("FN_HC_ONLY") or "").split(","))) or None
    with open(bpath, encoding="utf-8") as handle:
        base = json.load(handle)
    floor = base["tables"]["2024-2025"]["sym alive 50%"]["pass"]
    os.makedirs(CACHE, exist_ok=True)
    _stage(f"honest: load logs {logs_dir} (pool {pool_dir}, only {sorted(only) if only else 'all'})")
    copies, vols, all_days, meta = hc_load(logs_dir, pool_dir, only)
    if not copies:
        raise SystemExit("honest: no copies (check FN_HC_LOGS / FN_HC_POOL)")
    END = min((max(all_days) + 1) * DAY, _stamp(HC_END_CAP))
    end_label = _label(END)
    # the data cut: nothing at or after END is visible
    assert all((c["X"] < END).all() for c in copies.values()), "honest: a trade exits at/after END"
    assert all(d * DAY - SERVER_OFFSET < END for d in all_days), "honest: a server day at/after END"
    assert all(d * DAY < END for v in vols.values() for d in v), "honest: a close at/after END"
    _stage(f"{len(copies)} copies loaded ({sum(c['copy'] == 'A' for c in copies.values())} A, "
           f"{sum(c['copy'] == 'B' for c in copies.values())} B); END {end_label}")
    _hc_selftest(copies, vols, all_days)
    if selftest_only:
        return
    override = os.environ.get("FN_HC_ROUNDS")
    cut = [x.strip() for x in override.split(",")] if override else list(HC_ROUNDS)
    traded = [x for x in cut if _stamp(x) < END]
    if len(traded) < len(cut):
        print(f"cutoffs on/after END {end_label} dropped: {[x for x in cut if _stamp(x) >= END]}")
    labels = traded + [end_label]
    rule_hash = hashlib.md5(json.dumps({"rule": HONEST_RULE_TEXT, "notes": HONEST_RULE_NOTES, "cut": labels,
                                        "only": sorted(only) if only else None,
                                        "logs": os.path.relpath(logs_dir, ROOT), "paths": paths,
                                        "fold_paths": fold_paths, "floor": floor},
                                       sort_keys=True).encode()).hexdigest()[:12]
    print(f"rule {rule_hash}: {len(traded)} traded cutoffs {traded[0] if traded else '-'} .. "
          f"{traded[-1] if traded else '-'} + FINAL {end_label}; floor {floor}%"
          + ("  (FN_HC_ROUNDS override: TEST ONLY)" if override else "")
          + ("  (FN_HC_ONLY: TEST ONLY)" if only else ""), flush=True)
    _stage("memberships (screen, rows, greedy orders per cutoff)")
    rounds = _hc_memberships(copies, vols, all_days, labels, workers)
    _stage("memberships done")
    grid = _hc_grid(copies, vols, all_days, rounds, fold_paths, workers)
    _stage("grid done")
    picks = {}
    for label in labels:
        best, flagged = pick(grid.get(label, []), floor)
        picks[label] = (best, flagged)
    # ---- tracks ---------------------------------------------------------- #
    windows = {"TRACK": (_stamp(HC_TRACK_LO), END), "Y26": (_stamp(HC_Y26_LO), END)}
    windows = {w: (lo, hi, _hc_days(all_days, lo, hi)) for w, (lo, hi) in windows.items()}
    payloads = []

    def payload(name, pieces, detail):
        keys = sorted({pc["file"] for pc in pieces})
        return {"name": name, "pieces": pieces, "apaths": {k: copies[k]["Apath"] for k in keys},
                "specs": {k: copies[k]["spec"] for k in keys},
                "vols": {s: vols[s] for s in {copies[k]["symbol"] for k in keys} if s in vols},
                "windows": windows, "paths": paths, "detail": detail}
    auto = _hc_pieces(traded, rounds, END, lambda l: (picks[l][0]["n"], picks[l][0]["risk"]) if picks[l][0] else None)
    payloads.append(payload("AUTO", auto, True))
    for n in HC_FRONTIER_N:
        for r in RISKS_CS:
            payloads.append(payload(f"{n}@{r}", _hc_pieces(traded, rounds, END, lambda l, n=n, r=r: (n, r)), False))
    _stage(f"tracks: AUTO + {len(payloads) - 1} frontier dials, {paths:,} paths per window")
    tracks = {}
    with multiprocessing.get_context("spawn").Pool(max(1, min(workers, len(payloads)))) as pool:
        for name, res, secs in pool.imap_unordered(_hc_track_job, payloads):
            tracks[name] = res
            if name == "AUTO":
                print(f"  AUTO scored ({secs} s)", flush=True)
    del payloads
    _stage("tracks done")
    # ---- per round ---------------------------------------------------------- #
    per_round = []
    print(f"\n{'cutoff':12}{'elig':>7}{'screen':>8}{'order':>7}{'pick':>12}{'str pass':>10}{'med d':>7}"
          f"{'flag':>6}{'trades':>8}{'realised $':>12}")
    for i, label in enumerate(labels):
        got, (best, flagged) = rounds[label], picks[label]
        rec = {"C": label, "final": label == end_label, "eligible": got["eligible"], "screened": got["screened"],
               "order_len": {str(r): len(o) for r, o in got["orders"].items()},
               "order_max": max((len(o) for o in got["orders"].values()), default=0),
               "pick": best and {"n": best["n"], "risk": best["risk"]}, "stressed": best, "flagged": flagged,
               "members": best and best["members"]}
        if best and label != end_label:
            nxt = _stamp(labels[i + 1]) if labels[i + 1] != end_label else END
            nt, usd = 0, 0.0
            for m in got["orders"][best["risk"]][:best["n"]]:
                c = copies[m["file"]]
                sub = _hc_sub(c, (c["E"] >= _stamp(label)) & (c["E"] < nxt))
                pn = _hc_pnl(sub, c["spec"], vols.get(c["symbol"], {}), m["k"], best["risk"])
                nt += len(pn)
                usd += sum(p for _, p, _ in pn)
            rec.update(traded_trades=nt, realised=round(usd, 2))
        per_round.append(rec)
        dial = f"{best['n']}@{best['risk']}" if best else "-"
        spass = f"{best['pass']:.1f}%" if best else "-"
        med = str(best["median_days"]) if best else "-"
        tail = str(rec.get("realised", "sealed" if rec["final"] else "-"))
        print(f"{label:12}{rec['eligible']:>7}{rec['screened']:>8}{rec['order_max']:>7}{dial:>12}{spass:>10}"
              f"{med:>7}{('YES' if flagged else ''):>6}{str(rec.get('traded_trades', '-')):>8}{tail:>12}")
    A = tracks["AUTO"]
    _hc_print_table("AUTO track (the pick rule every month), keep 100%, " f"{paths:,} paths", A)
    # read only: never written here
    canon_path = os.path.join(ROOT, "new_sandbox", "results", "fundednext", "CANON.json")
    canon = None
    if os.path.exists(canon_path):
        with open(canon_path, encoding="utf-8") as handle:
            canon = json.load(handle).get("test_2026")
    if canon and canon.get("table"):
        w = canon.get("window") or ["?", "?"]
        print(f"{CANON_LABEL} "
              f"{w[0]} .. {w[1]}\n{HEAD}")
        for label, s in canon["table"].items():
            print(line(label, s))
    else:
        print(f"canon {CANON_ID} 2026 comparison: no test_2026 in {canon_path}")
    print(f"\nAUTO real-history starts\n{'':8}{'starts':>8}{'pass':>8}{'max':>8}{'daily':>8}{'unfin':>8}"
          f"{'med d':>7}{'p90 d':>7}{'pass|fin':>10}")
    for wname, r in A.items():
        s = r.get("real") or {"starts": 0}
        if s["starts"]:
            pf = "-" if s["pass_finished"] is None else f"{s['pass_finished']:.1f}%"
            md = "-" if s["median_days"] is None else str(s["median_days"])
            p9 = "-" if s["p90_days"] is None else str(s["p90_days"])
            print(f"{wname:8}{s['starts']:>8}{s['pass']:>7.1f}%{s['max']:>7.1f}%{s['daily']:>7.1f}%"
                  f"{s['unfinished']:>7.1f}%{md:>7}{p9:>7}{pf:>10}")
        else:
            print(f"{wname:8}       0")
    print(f"\nAUTO per month (exit month, New York){'':4}{'trades':>8}{'realised $':>12}{'closed dd %':>13}")
    for m, r in (A["TRACK"].get("monthly") or {}).items():
        print(f"  {m:40}{r['trades']:>8}{r['realised']:>12.2f}{r['closed_dd_pct']:>13.2f}")
    print("\nFRONTIER (fixed dial every round): pass % / median days")
    for wname in windows:
        print(f"  {wname}\n  {'n / r':>8}" + "".join(f"{r:>12g}" for r in RISKS_CS))
        for n in HC_FRONTIER_N:
            cells = []
            for r in RISKS_CS:
                s = tracks[f"{n}@{r}"][wname]["stats"]
                cells.append(f"{s['pass']:.1f}/{s['median_days'] if s['median_days'] is not None else '-'}"
                             if s else "-")
            print(f"  {n:>8}" + "".join(f"{c:>12}" for c in cells))
    # ---- the final seal -------------------------------------------------- #
    best, flagged = picks[end_label]
    seal_path = None
    if best:
        mem = rounds[end_label]["orders"][best["risk"]][:best["n"]]
        members = []
        for m in mem:
            c = copies[m["file"]]
            members.append({"key": m["file"], "file": c["file"], "copy": c["copy"],
                            "params": (meta[c["file"]].get("params") or {}).get(c["copy"]),
                            "symbol": c["symbol"], "family": c["family"], "bar": c["bar"], "window": c["window"],
                            "k": m["k"], "metric": m["metric"]})
        seal_id = hashlib.sha256(json.dumps({"members": [[m["key"], m["k"]] for m in members], "risk": best["risk"],
                                             "end": end_label, "rule": rule_hash},
                                            sort_keys=True).encode()).hexdigest()[:12]
        seal = {"id": seal_id, "sealed_at": _now(), "rule": HONEST_RULE_TEXT, "rule_notes": HONEST_RULE_NOTES,
                "rule_hash": rule_hash, "END": end_label, "n": best["n"], "risk": best["risk"],
                "flagged": flagged, "floor": floor, "stressed": best, "members": members,
                "test_overrides": {"FN_HC_ROUNDS": override, "FN_HC_ONLY": sorted(only) if only else None}}
        seal_path = os.path.join(CACHE, f"honest_seal_{seal_id}.json")
        with open(seal_path, "w", encoding="utf-8") as handle:
            json.dump(seal, handle, indent=2, default=str)
        print(f"\nFINAL SEAL {seal_id} at END {end_label}: {len(members)} sleeves @ {best['risk']} (n {best['n']}), "
              f"stressed {_short(best)}{'  FLAGGED: below the floor' if flagged else ''} -> {seal_path}")
    else:
        print(f"\nFINAL: no grid cell at END {end_label}; no seal")
    out = {"rule": HONEST_RULE_TEXT, "rule_notes": HONEST_RULE_NOTES, "rule_hash": rule_hash, "computed_at": _now(),
           "logs": logs_dir, "pool": pool_dir, "END": end_label, "floor": floor, "paths": paths,
           "fold_paths": fold_paths, "copies": len(copies),
           "test_overrides": {"FN_HC_ROUNDS": override, "FN_HC_ONLY": sorted(only) if only else None},
           "rounds": per_round, "auto": A, "canon_2026": canon,
           "canon_2026_label": CANON_LABEL,
           "frontier": {k: v for k, v in tracks.items() if k != "AUTO"},
           "grid": {k: v for k, v in grid.items()}, "seal": seal_path}
    opath = os.path.join(CACHE, f"honest_{rule_hash}.json")
    with open(opath, "w", encoding="utf-8") as handle:
        json.dump(out, handle, indent=2, default=str)
    print(f"-> {opath}")
    _stage(f"honest done (main peak RSS {_peak_rss_mb()} MB)")


if __name__ == "__main__":
    twohost.low_priority()
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("logs", "baseline", "book", "test", "honest", "canon", "derive", "_log",
                                            "_baseline", "_grid", "_states", "_hcgrid"))
    parser.add_argument("rest", nargs="*")
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--paths", type=int, default=10_000)
    parser.add_argument("--fold-paths", type=int, default=4_000)
    parser.add_argument("--only")
    parser.add_argument("--floor", type=float, help="book: pick floor, stressed pass %% (default: canon IS sym alive 50%%)")
    parser.add_argument("--again", action="store_true")
    parser.add_argument("--consensus", type=int, help="derive: the consensus threshold T (>= T other strategies)")
    parser.add_argument("--seal", help="test: a seal id (default: the latest, seal.json); logs: a seal json "
                                       "PATH -> log only the groups of its members (marks this cache)")
    parser.add_argument("--window", help="test: LO,HI -- score the seal on [LO, HI) only (one look per window)")
    parser.add_argument("--out", help=argparse.SUPPRESS)          # canon: another path (smoke tests)
    parser.add_argument("--selftest", action="store_true", help="honest: load the logs, run the self-test only")
    parser.add_argument("--pick-keep", default="1.0",
                        help="book: every pick's stressed MC keeps this share of each sleeve's fit mean R (1 = as "
                             "before); a comma list -> the keep is chosen by the cross-check")
    parser.add_argument("--cv-guard", type=float, default=None,
                        help="book: CV winner only among variants with mean out-year 50%% pass >= this (default: none)")
    parser.add_argument("--seed-only", action="store_true",
                        help="logs (FN_CS_POOL=all): copy the reusable old logs into the cache and stop")
    args = parser.parse_args()
    if args.command == "logs":
        logs(args.workers, args.only, args.seed_only, args.seal)
    elif args.command == "baseline":
        baseline()
    elif args.command == "book":
        keeps_ = tuple(float(x) for x in str(args.pick_keep).split(",") if x.strip())
        book(args.workers, args.paths, args.fold_paths, args.floor, keeps_ if len(keeps_) > 1 else keeps_[0],
             args.cv_guard)
    elif args.command == "test":
        test(args.again, args.seal, tuple(x.strip() for x in args.window.split(",")) if args.window else None)
    elif args.command == "_log":
        _log_child(args.rest[0])
    elif args.command == "_baseline":
        _baseline_child(args.rest[0])
    elif args.command == "_states":
        _mac_states(args.rest[0], args.workers)
    elif args.command == "_grid":
        _mac_grid(args.rest[0], args.workers)
    elif args.command == "canon":
        if not args.seal:
            raise SystemExit("canon needs --seal ID")
        canon(args.seal, args.out)
    elif args.command == "derive":
        if not args.seal:
            raise SystemExit("derive needs --seal PARENT_ID")
        derive(args.seal, args.consensus, args.paths)
    elif args.command == "honest":
        honest(args.workers, args.paths, args.fold_paths, args.selftest)
    elif args.command == "_hcgrid":
        _hc_mac_grid(args.rest[0], args.workers)
