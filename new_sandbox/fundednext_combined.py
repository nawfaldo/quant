"""The FundedNext combined book, WALK-FORWARD ONLY, on the new_sandbox search.

    py -m new_sandbox.fundednext_combined screen [--workers N]   # the 2026 screen, to 10-13
    py -m new_sandbox.fundednext_combined export        # pool -> new_sandbox/results/fundednext/<stop>/<signal>/wf/fundednext/
    py -m new_sandbox.fundednext_combined logs [--workers N]

FN_NS_BROKER=the5ers runs `screen` / `export` on The5ers' search instead: its
four anchored folds (A..D, `cfd_brokers.BROKERS["the5ers"]["folds"]`), the
LAST fold's params screened on 2026-01-01 .. 10-13, pool -> new_sandbox/results/the5ers/<stop>/<signal>/wf/the5ers/.
`logs` / `book` are FundedNext only.
    py -m new_sandbox.fundednext_combined book [--workers N] [--paths 10000]

THE LIVE BOOK'S RULE, MOVED SO NOTHING IT CHOOSES ON HAS BEEN SEEN BY THE PARAMS.
The live book (seal f61f9b946b90, 50 @ 0.03) screened its pool on 2026 and
chose its members on 2024-2025 in-sample trades, so its 2026 number is not a
test. Here every step reads only out-of-sample trades from BEFORE the moment it
acts:

  pool    THE LIVE BOOK'S SCREEN, AT THE LIVE BOOK'S DATA END. `screen` trades
          every cell's fold-B params (chosen on 2024-2025) over 2026-01-01 ..
          2026-10-13 and runs its shift test on that window; `export` allows a
          cell with >= 30 trades, edge t >= 1, return > 0, PF >= 1.05 and shift
          p <= 0.20 there. Like the live pool it SAW 2026 to 10-13, so a 2026
          result is NOT CLEAN; every day after 10-13 is unseen by everything
          (params, pool, book), the same footing as the live book.
  logs    every allowed cell's 2025 trades on fold-A params and 2026 trades on
          fold-B params (params on 2024-2025), both out of sample, with each
          bar's worst and closing open profit for the loss limits.
  book    refit at 2026-01-01 / 04-01 / 07-01 / 10-01 on every out-of-sample
          trade closed before the refit, trade the next quarter frozen, join the
          quarters. Each refit is the live rule unchanged: rank by return at the
          sleeve's leverage (highest whole k <= 5 whose drawdown stays <= 10%),
          admit best-first through the down_rho <= 0.50 / loss_lift <= 1.60
          gates, keep only sleeves whose minimum lot risks <= 1.5x what the dial
          asks, then every (size, dial) through the STRESSED challenge Monte
          Carlo (each symbol a dud in half of 10 draws); highest stressed pass,
          within 1 pt the fewest expected days, then pass, then members.

The 2026 joined book is judged once by the challenge Monte Carlo (10,000
paths): pass, fails, median days, deepest $ -- with every sleeve keeping 100 /
75 / 50 / 25 / 0% of its edge -- plus the same rows on its training days, so the
gap (the overfit) is printed next to the result.
"""
from __future__ import annotations

import argparse
import bisect
import glob
import tempfile
import json
import math
import multiprocessing
import os
import pickle
import random
import subprocess
import sys
import time
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
#: The pool is written straight into `new_sandbox/results/fundednext/<stop>/<signal>/wf/fundednext/` (the
#: user's choice, 2026-11-09: one folder, no sub-folders).
BROKER = os.environ.get("FN_NS_BROKER") or "fundednext"
if BROKER in ("fundednext", "the5ers"):   # user 2026-11-17 / 11-20: results/<broker>/<stop>/<signal>/wf/
    _WF = os.path.join(ROOT, "new_sandbox", "results", BROKER,
                       "broker-stop" if os.environ.get("CFD_BROKER_STOPS") == "1" else "non-broker-stop",
                       "broker-signal" if os.environ.get("CFD_BROKER_SIGNALS") == "1" else "vendor-signal",
                       "wf")
else:
    _WF = os.path.join(ROOT, "new_sandbox", "results", BROKER, "wf")
SEARCH = os.environ.get("CFD_SEARCH_DIR") or os.path.join(_WF, f"{BROKER}_raw")
POOL = os.path.join(_WF, BROKER)
#: logs/refit cache + book json: OUTSIDE the repo (user: no unrequested files)
CACHE = os.environ.get("FN_NS_CACHE") or os.path.join(tempfile.gettempdir(), "fn_book")
#: FN_NS_POOL: a CANDIDATE pool, kept apart from the canon's (give it its own
#: FN_NS_CACHE too). Both may be repo-relative (`.twohost/<run>/...`, git-ignored):
#: the same path on the PC and the Mac, so `logs` can share one pool (TWOHOST_RUN).
POOL, CACHE = (p if os.path.isabs(p) else os.path.join(ROOT, p)
               for p in (os.environ.get("FN_NS_POOL") or POOL, CACHE))
SCREEN_DIR = os.path.join(CACHE, "screen" if BROKER == "fundednext" else f"screen_{BROKER}")
SCREEN_END = "2026-10-13"         # the live book's data end
#: = `cfd_brokers.BROKERS[broker]["folds"]` (the search's folds).
FOLDS = {"fundednext": {"A": ("2024", "2026-01-01"), "B": ("2024-2025", None)},
         "the5ers": {"A": ("2020-2022", "2024-01-01"), "B": ("2020-2023", "2025-01-01"),
                     "C": ("2020-2024", "2026-01-01"), "D": ("2020-2025", None)}}[BROKER]
if os.environ.get("FN_NS_FROZEN") and BROKER == "fundednext":
    # The incubation test (2026-11-15): fold A's params (fit on 2024) trade 2025 AND
    # 2026 unchanged, so a cell's unseen 2025 can be held against the SAME rule's 2026.
    FOLDS = dict(FOLDS, A=(FOLDS["A"][0], None))
LAST = list(FOLDS)[-1]            # the fold whose params trade 2026
SEGMENT = {"A": ("2025-01-01", "2026-01-01"), "B": ("2026-01-01", None)}

# --- the pool gate (fold A only) ------------------------------------------- #
GATE = {"min_trades": 30, "min_t": 1.0, "min_return": 0.0, "min_pf": 1.05, "max_shift_p": 0.20}
#: FN_NS_RULE=market (2026-11-14) -- THE MARKET-FIRST POOL; it reads no 2026.
#: A symbol is kept when ALL its fold-A cells together (params from 2024, 2025
#: unseen; >= MARKET_MIN_CELLS of them, sealed in fold B or not) made money in
#: 2025, and every cell of a kept symbol that is sealed in both folds goes in --
#: no cell is picked on its own result. Why: on this search (3,101 cells, 16
#: screens) and on The5ers' four unseen years no cell, family or neighbour
#: screen predicted the next year, and the market did. The whole of 2026 is
#: then unseen by the pool. Needs FN_NS_POOL (a candidate, never the canon's).
RULE = os.environ.get("FN_NS_RULE") or "screen"
MARKET_MIN_CELLS = 20

# --- the live rule (fundednext_combined_strategies seal f61f9b946b90) -------- #
ACCOUNT = {"fundednext": 6_000.0, "the5ers": 5_000.0}[BROKER]
RISK_FRACTION = 0.015
MARGIN_FRACTION = 0.25
SIZES = (1, 2, 3, 5, 8, 10, 15, 20, 25, 30, 40, 50, 60, 80, 100, 125, 150, 200,
         250, 300, 400, 500, 700, 1000)
RISKS = (0.005, 0.01, 0.02, 0.03, 0.05, 0.075, 0.1, 0.15, 0.2)
GATE_RHO, GATE_LIFT = 0.50, 1.60
LEV_CAP, LEV_TARGET_DD = 5.0, 10.0
OVERSHOOT_MAX = 1.5
PASS_TOLERANCE = 1.0
DUD_SHARE, DRAWS = 0.5, 10
REFITS = ("2026-01-01",)   # like the live book: chosen once on 2024-25, tested on 2026
#: THREE BOOK VERSIONS, FIXED BEFORE ANY OF THEM WAS RUN ON 2026 (2026-11-09).
#: All three are scored on 2026 and all three are printed; the best is used,
#: so 2026 carries exactly one 1-of-3 choice and the gap to the other two is
#: that choice's overfit.
#:   A  trained on out-of-sample trades only: 2025 on fold-A params + 2026 so far
#:   B  the live book's way: fold-B params' own 2024-2025 (in sample) + 2026 so far
#:   C  B, with books of at least MIN_MEMBERS_C sleeves
VARIANTS = ("A", "B", "C")
MIN_MEMBERS_C = 20
TRAIN_START = {"A": "2025-01-01", "B": "2024-01-01", "C": "2024-01-01"}
EDGE_KEPT = (1.0, 0.75, 0.5, 0.25, 0.0)
POST_SEAL = "2026-10-13"          # the live book's data end: days no method saw

# --- the challenge (fundednext_challenge) ---------------------------------- #
PHASE_TARGETS = (480.0, 300.0)
DAILY_LOSS, MAX_LOSS, MIN_DAYS = 300.0, 600.0, 5
MC_BLOCK_DAYS, MC_MAX_DAYS = 10, 500
SERVER_OFFSET, DAY = 7 * 3600, 86_400
# --- the book's per-market volatility throttle (exness_combined_strategies) - #
VOL_TARGET, VOL_HALFLIFE, VOL_MAX_MULTIPLIER, VOL_MIN_DAYS = 0.20, 20.0, 3.0, 30


def _stamp(text):
    return int(datetime.fromisoformat(text).replace(tzinfo=timezone.utc).timestamp())


def _label(ts):
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")


def server_day(ts):
    return (ts + SERVER_OFFSET) // DAY


def _tf(bar):
    return {15: "15m", 30: "30m", 60: "1h", 5: "5m"}.get(bar, f"{bar}m")


def cell_id(symbol, family, bar, window):
    return f"{symbol}_{family}-{_tf(bar)}-{window}"


# =========================================================================== #
# export: the allowed strategies
# =========================================================================== #

def _gate(oos, p):
    return {"trades": (oos.get("trades") or 0) >= GATE["min_trades"],
            "t": (oos.get("edge_vs_drift_t_stat") or 0.0) >= GATE["min_t"],
            "return": (oos.get("return_pct") or 0.0) > GATE["min_return"],
            "pf": (oos.get("pf") or 0.0) >= GATE["min_pf"],
            "shift": p is not None and p <= GATE["max_shift_p"]}


def _scope(path, symbol, bar, window):
    """The `--families` batch tag a search file carries ("" for a whole job)."""
    from new_sandbox.cfd_engine import label_bar
    name = os.path.basename(path)[:-len(".json")]
    rest = name[len(f"{BROKER}_walkforward_{symbol}_{label_bar(bar)}"):]
    if window != "rth" and rest.endswith(f"_win-{window}"):
        rest = rest[:-len(f"_win-{window}")]
    return rest.lstrip("_")


def _jobs():
    """[(symbol, bar, window, scope, sealed)] over every search file -- a whole
    job, or one `--families` batch of one (5m ran in batches to fit RAM)."""
    jobs = sorted(p for p in glob.glob(os.path.join(SEARCH, f"{BROKER}_walkforward_*.json"))
                  if not p.endswith("_SURVIVORS.json"))
    if not jobs:
        raise SystemExit(f"no walk-forward results in {SEARCH}; run the search first")
    out = []
    for path in jobs:
        with open(path, encoding="utf-8") as handle:
            job = json.load(handle)
        # FN_NS_FOLDS=any (2026-11-15): a cell sealed in EITHER fold. Asking for
        # both conditions the 2025 trades on fold B's fit, which saw 2025: the
        # 3,101 both-fold cells made +2.1% in 2025, the 6,023 fold-A-only -8.3%.
        need = any if os.environ.get("FN_NS_FOLDS") == "any" else all
        sealed = {f: e["folds"] for f, e in (job.get("families") or {}).items()
                  if need(((e.get("folds") or {}).get(k) or {}).get("params")
                          for k in (job.get("folds") or FOLDS))}
        if sealed:
            symbol, bar, window = job["symbol"], job["bar_minutes"], job["window"]
            out.append((symbol, bar, window, _scope(path, symbol, bar, window), sealed))
    return out


def _screen_path(symbol, bar, window, scope=""):
    return os.path.join(SCREEN_DIR, f"{symbol}_{bar}_{window}"
                                    f"{'_' + scope if scope else ''}.json")


def _screen_child(symbol, bar, window, scope=""):
    """Fold-B params over 2026-01-01 .. SCREEN_END: the stat and the shift test
    (`cfd_engine.why`, the same shifts), in an interpreter whose CFD_OOS_END is
    SCREEN_END."""
    if os.path.exists(_screen_path(symbol, bar, window, scope)):
        return                    # the other host (or an earlier run) did it
    import new_sandbox.cfd_engine as e
    os.environ["EXNESS_WINDOW"] = window
    e.tf.BAR_MINUTES = bar
    e.resolve(symbol, window=window)
    e.install_fills(symbol, bar, quiet=True)
    assert e.OOS_END == _stamp(SCREEN_END), (e.OOS_END, SCREEN_END)
    sealed = next(f for s_, b_, w_, c_, f in _jobs() if (s_, b_, w_, c_) == (symbol, bar, window, scope))
    bars, ctx = e.context(symbol, "validate", bar, set(sealed))
    inside = [i for i, b in enumerate(bars) if e.IS_END <= b[e.TS] < e.OOS_END]
    sessions = sorted({ctx["day"][i] for i in inside})
    where = {(ctx["day"][i], ctx["minute"][i]): i for i in inside}
    first = max(0, inside[0] - 2_000) if inside else 0
    shifts = list(range(e.WHY_MIN_SHIFT, len(sessions) - e.WHY_MIN_SHIFT + 1))
    out = {}
    for family, folds in sealed.items():
        params = e.rehydrate(folds[LAST]["params"])
        stat = e.backtest(family, bars, ctx, params, lo=e.IS_END, hi=e.OOS_END)
        null = {}
        # The shift test only for a strategy that passes every other check:
        # one that already fails can never be exported, so testing it is waste.
        checks = _gate(stat, 0.0)
        checks.pop("shift")
        for k in (shifts if all(checks.values()) else ()):
            if not null:
                table = e._decisions(family, bars, ctx, params, first)
            t = e.backtest(family, bars, ctx, params, lo=e.IS_END, hi=e.OOS_END,
                           signal_override=e._shifted(table, sessions, where, k))
            null[k] = t.get("edge_vs_drift_t_stat") or 0.0
        out[family] = {"stat": {k: stat.get(k) for k in
                                ("return_pct", "max_dd_pct", "trades", "pf",
                                 "edge_vs_drift_t_stat", "monthly_sharpe")},
                       "real": stat.get("edge_vs_drift_t_stat") or 0.0, "shifts": null}
    tmp = _screen_path(symbol, bar, window, scope) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump({"symbol": symbol, "bar_minutes": bar, "window": window, "scope": scope,
                   "lo": "2026-01-01", "hi": SCREEN_END, "families": out}, handle)
    os.replace(tmp, _screen_path(symbol, bar, window, scope))


def _run_screen(job):
    symbol, bar, window, scope = job
    from new_sandbox.cfd_engine import WF_ENV
    env = dict(os.environ)
    for key, value in WF_ENV.items():
        env.setdefault(key, value)
    env.update(CFD_BROKER=BROKER, CFD_SPLIT=FOLDS[LAST][0], CFD_OOS_END=SCREEN_END,
               CFD_BALANCE=str(int(ACCOUNT)), EXNESS_WINDOW=window, PYTHONIOENCODING="utf-8")
    done = subprocess.run([sys.executable, "-m", "new_sandbox.fundednext_combined", "_screen",
                           symbol, str(bar), window, scope], cwd=ROOT, env=env,
                          capture_output=True, text=True)
    return job, done.returncode, (done.stderr or "")[-600:]


SCREEN_UNIT = "fn_screen" if BROKER == "fundednext" else f"{BROKER}_screen"


def _run_screen_claimed(job):
    from new_sandbox import twohost
    unit = twohost.unit_id(SCREEN_UNIT, *map(str, job))
    if twohost.enabled() and not twohost.claim(unit):
        return job, None, ""
    job, code, err = _run_screen(job)
    if twohost.enabled():
        twohost.finish(unit, None) if code == 0 else twohost.release(unit)
    return job, code, err


def screen(workers):
    """Every search job's 2026-to-10-13 screen, one child per job; resumable.
    With TWOHOST_RUN set the PC and the Mac share the jobs (claims)."""
    os.makedirs(SCREEN_DIR, exist_ok=True)
    from new_sandbox import twohost
    todo = [(s_, b_, w_, c_) for s_, b_, w_, c_, _ in _jobs()
            if not os.path.exists(_screen_path(s_, b_, w_, c_))]
    # 2026-11-17: each job is claimed when a worker reaches it (was: all claimed
    # up front, so whichever host claimed faster took the whole list).
    if os.environ.get("FN_SCREEN_REVERSE") == "1":
        todo = todo[::-1]         # the other end of the list from the other host
    print(f"screen: {len(todo)} jobs in the queue", flush=True)
    t0 = time.time()
    with multiprocessing.Pool(max(1, workers)) as pool:
        for i, (job, code, err) in enumerate(pool.imap_unordered(_run_screen_claimed, todo), 1):
            if code is None:
                continue          # the other host's
            print(f"  [{i}/{len(todo)}] {job} exit {code} "
                  f"({(time.time() - t0) / i * len(todo) / 60:.0f} min est total)"
                  + (f"\n{err}" if code else ""), flush=True)
    print("SCREEN_DONE", flush=True)


def market_table():
    """{symbol: (mean 2025 return %, cells, share profitable)} over every fold-A
    cell that traded 2025 out of sample -- sealed in fold B or not, so the table
    is not conditioned on fold B's in-sample 2025."""
    by = {}
    for path in sorted(glob.glob(os.path.join(SEARCH, f"{BROKER}_walkforward_*.json"))):
        if path.endswith("_SURVIVORS.json"):
            continue
        with open(path, encoding="utf-8") as handle:
            job = json.load(handle)
        for entry in (job.get("families") or {}).values():
            oos = ((entry.get("folds") or {}).get("A") or {}).get("out_of_sample") or {}
            if (oos.get("trades") or 0) > 0:
                by.setdefault(job["symbol"], []).append(oos.get("return_pct") or 0.0)
    return {s: (sum(v) / len(v), len(v), sum(x > 0 for x in v) / len(v)) for s, v in by.items()}


def _export_market(dry_run):
    """The market-first pool (`RULE`): every both-fold cell of a kept symbol."""
    import shutil
    if BROKER != "fundednext" or not os.environ.get("FN_NS_POOL"):
        raise SystemExit("FN_NS_RULE=market is FundedNext only and writes a candidate pool: "
                         "set FN_NS_POOL (and FN_NS_CACHE)")
    table = market_table()
    every = os.environ.get("FN_NS_MARKETS") == "all"      # no market cut: the whole both-fold pool
    kept = sorted(s for s, (mean, n, _) in table.items()
                  if every or (n >= MARKET_MIN_CELLS and mean > 0))
    rule = {"market": "every market (no cut)" if every else
            f"mean 2025 return of all fold-A cells > 0 on >= {MARKET_MIN_CELLS} cells"}
    rows = [{"broker": BROKER, "symbol": symbol, "family": family, "bar_minutes": bar,
             "timeframe": _tf(bar), "window": window,
             "file": cell_id(symbol, family, bar, window) + ".json",
             "params": {k: folds[k]["params"] for k in folds if folds[k].get("params")},
             "in_sample": {k: folds[k].get("in_sample") for k in folds if folds[k].get("params")},
             "out_of_sample_2025": ((folds.get("A") or {}).get("out_of_sample") or {}
                                    if (folds.get("A") or {}).get("params") else {}),
             "screen_2026": {}, "shift_p": None, "market_2025": table.get(symbol),
             "gate": {"market": symbol in kept},
             "folds": {k: FOLDS[k] for k in folds if folds[k].get("params")},
             "gate_rule": rule}
            for symbol, bar, window, _, sealed in _jobs() for family, folds in sealed.items()]
    allowed = [r for r in rows if r["gate"]["market"]]
    print(f"{'symbol':9}{'2025 mean':>10}{'cells':>7}{'profitable':>12}")
    for s, (mean, n, share) in sorted(table.items(), key=lambda kv: -kv[1][0]):
        print(f"{s:9}{mean:>+9.2f}%{n:>7}{share:>11.0%}{'   KEPT' if s in kept else ''}")
    print(f"{len(rows)} strategies sealed in "
          f"{'a fold' if os.environ.get('FN_NS_FOLDS') == 'any' else 'both folds'}; {len(allowed)} are on a kept market "
          f"({', '.join(kept) or 'none'}); no 2026 data read")
    if dry_run:
        return allowed
    os.makedirs(POOL, exist_ok=True)
    for name in os.listdir(POOL):
        target = os.path.join(POOL, name)
        shutil.rmtree(target) if os.path.isdir(target) else os.remove(target)
    for r in allowed:
        with open(os.path.join(POOL, r["file"]), "w", encoding="utf-8") as handle:
            json.dump(r, handle, indent=2, sort_keys=True, default=str)
    with open(os.path.join(POOL, "SURVIVORS.json"), "w", encoding="utf-8") as handle:
        json.dump({"count": len(allowed), "of": len(rows), "gate": rule, "kept_markets": kept,
                   "market_2025": table, "gate_on": "fold-A params, 2025 (all cells of the symbol)",
                   "saw_2026_to": None,
                   "exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                   "survivors": [{k: r[k] for k in ("file", "symbol", "family", "timeframe", "window")}
                                 for r in allowed]},
                  handle, indent=2, sort_keys=True, default=str)
    print(f"pool -> {POOL}")
    return allowed


def export(dry_run=False):
    """The pool: every cell whose fold-B params pass the gate on 2026 to 10-13."""
    import shutil
    from new_sandbox.cfd_engine import why_p
    if RULE == "market":
        return _export_market(dry_run)
    rows, seen, missing = [], 0, []
    for symbol, bar, window, scope, sealed in _jobs():
        path = _screen_path(symbol, bar, window, scope)
        if not os.path.exists(path):
            missing.append((symbol, bar, window))
            continue
        with open(path, encoding="utf-8") as handle:
            scr = json.load(handle)["families"]
        for family, folds in sealed.items():
            seen += 1
            got = scr.get(family)
            p = (why_p([got["real"]], [list(got["shifts"].values())],
                       f"{symbol}|{bar}|{window}|{family}|cut") if got and got["shifts"] else None)
            cut_stat = (got or {}).get("stat") or {}
            rows.append({"broker": BROKER, "symbol": symbol, "family": family,
                         "bar_minutes": bar, "timeframe": _tf(bar), "window": window,
                         "file": cell_id(symbol, family, bar, window) + ".json",
                         "params": {k: folds[k]["params"] for k in folds},
                         "in_sample": {k: folds[k].get("in_sample") for k in folds},
                         **({"out_of_sample_2025": folds["A"].get("out_of_sample") or {}}
                            if BROKER == "fundednext" else
                            {"out_of_sample": {k: folds[k].get("out_of_sample") or {}
                                               for k in folds}}),
                         "screen_2026": cut_stat, "screen_window": ["2026-01-01", SCREEN_END],
                         "shift_p": p, "gate": _gate(cut_stat, p), "folds": {k: FOLDS[k] for k in folds},
                         "gate_rule": GATE})
    if missing:
        raise SystemExit(f"{len(missing)} jobs have no screen yet (run `screen`): {missing[:5]}")
    allowed = [r for r in rows if all(r["gate"].values())]
    fails = {k: sum(not r["gate"][k] for r in rows) for k in GATE_KEYS}
    print(f"{seen} strategies sealed in every fold; {len(allowed)} pass the 2026 screen "
          f"(to {SCREEN_END}); refused by " + ", ".join(f"{k} {v}" for k, v in fails.items()))
    if dry_run:
        return allowed
    os.makedirs(POOL, exist_ok=True)
    for name in os.listdir(POOL):
        target = os.path.join(POOL, name)
        shutil.rmtree(target) if os.path.isdir(target) else os.remove(target)
    for r in allowed:
        with open(os.path.join(POOL, r["file"]), "w", encoding="utf-8") as handle:
            json.dump(r, handle, indent=2, sort_keys=True, default=str)
    with open(os.path.join(POOL, "SURVIVORS.json"), "w", encoding="utf-8") as handle:
        json.dump({"count": len(allowed), "of": seen, "gate": GATE,
                   "gate_on": f"fold-{LAST} params, 2026-01-01..{SCREEN_END}", "saw_2026_to": SCREEN_END,
                   "exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                   "survivors": [{k: r[k] for k in ("file", "symbol", "family", "timeframe",
                                                    "window", "shift_p", "screen_2026")}
                                 for r in allowed]},
                  handle, indent=2, sort_keys=True, default=str)
    print(f"pool -> {POOL}")
    return allowed


GATE_KEYS = ("trades", "t", "return", "pf", "shift")


def pool_cells():
    out = []
    for path in sorted(glob.glob(os.path.join(POOL, "*.json"))):
        if path.endswith(("SURVIVORS.json", "CANON.json")):
            continue
        with open(path, encoding="utf-8") as handle:
            out.append(json.load(handle))
    return out


# =========================================================================== #
# logs: out-of-sample trades with their marks, one child per (fold, group)
# =========================================================================== #

def _group_path(fold, symbol, bar, window):
    return os.path.join(CACHE, f"{fold}_{symbol}_{bar}_{window}.pkl")


def _log_child(fold, symbol, bar, window, families):
    """Runs in its own interpreter with the fold's CFD_SPLIT bound."""
    import new_sandbox.cfd_engine as e
    os.environ["EXNESS_WINDOW"] = window
    e.tf.BAR_MINUTES = bar
    e.resolve(symbol, window=window)
    e.install_fills(symbol, bar, quiet=True)
    cells = {c["family"]: c for c in pool_cells()
             if c["symbol"] == symbol and c["bar_minutes"] == bar and c["window"] == window
             and c["family"] in families and c["params"].get(fold)}
    bars, ctx = e.context(symbol, "validate", bar, set(cells))
    ts = ctx["ts"]
    lo, hi = _stamp(SEGMENT[fold][0]), (_stamp(SEGMENT[fold][1]) if SEGMENT[fold][1] else None)
    assert e.IS_END == lo, (e.IS_END, lo)
    spec = ctx["cfg"]
    closes = {}
    for b in bars:
        closes[b[e.TS] // DAY] = (b[e.TS], b[e.C])
    out = {"spec": {k: spec[k] for k in ("multiplier", "contract_size", "fx_to_usd",
                                         "volume_min", "volume_step", "volume_max")},
           "closes": {d: c for d, (_, c) in closes.items()},
           "days": sorted({server_day(t) for t, _ in closes.values()}), "cells": {}}
    for family, cell in cells.items():
        params = e.rehydrate(cell["params"][fold])
        stat = e.backtest(family, bars, ctx, params,
                          lo=e.IS_END if fold == "A" else None, hi=e.OOS_END,
                          include_trades=True)
        trades = []
        for t in stat.pop("trade_log"):
            i = bisect.bisect_left(ts, t["entry_ts"])
            j = bisect.bisect_left(ts, t["exit_ts"])
            side, entry = t["side"], t["entry"]
            marks = []
            for k in range(i, max(i + 1, j)):
                b = bars[k]
                worst = (b[e.L] - entry) if side == 1 else (entry - b[e.H])
                marks.append((b[e.TS], worst, side * (b[e.C] - entry)))
            trades.append({"entry_ts": t["entry_ts"], "exit_ts": t["exit_ts"], "side": side,
                           "entry": entry, "points": t["points"], "distance": t["distance"],
                           "marks": marks})
        expect = cell["out_of_sample_2025"] if fold == "A" else None
        out["cells"][cell["file"]] = {
            "trades": trades, "stat": {k: stat.get(k) for k in
                                       ("return_pct", "max_dd_pct", "trades", "pf")},
            "faithful": (None if expect is None else
                         (expect.get("trades"), expect.get("return_pct"))
                         == (stat.get("trades"), stat.get("return_pct")))}
    tmp = _group_path(fold, symbol, bar, window) + ".tmp"
    with open(tmp, "wb") as handle:
        pickle.dump(out, handle, protocol=5)
    os.replace(tmp, _group_path(fold, symbol, bar, window))


def _run_group(job):
    fold, symbol, bar, window, families = job
    from new_sandbox import twohost
    from new_sandbox.cfd_engine import WF_ENV
    # One queue for the PC and the Mac: claimed only as a worker gets to it, so
    # the faster host simply takes more groups (code None = the other host's).
    unit = twohost.unit_id("fn_log", fold, symbol, bar, window)
    if twohost.enabled() and not twohost.claim(unit):
        return job[:4], None, ""
    env = dict(os.environ)
    for key, value in WF_ENV.items():
        env.setdefault(key, value)
    split, oos_end = FOLDS[fold]
    env.update(CFD_BROKER=BROKER, CFD_SPLIT=split, CFD_OOS_END=oos_end or "",
               CFD_BALANCE=str(int(ACCOUNT)), EXNESS_WINDOW=window, PYTHONIOENCODING="utf-8")
    done = subprocess.run([sys.executable, "-m", "new_sandbox.fundednext_combined", "_log",
                           fold, symbol, str(bar), window, ",".join(sorted(families))],
                          cwd=ROOT, env=env, capture_output=True, text=True)
    if twohost.enabled():
        twohost.finish(unit, None) if done.returncode == 0 else twohost.release(unit)
    return job[:4], done.returncode, (done.stderr or "")[-600:]


def _pull_mac(groups):
    """Lead host: fetch the group pickles the Mac has logged (the same
    repo-relative CACHE there)."""
    from new_sandbox import twohost
    names = [os.path.basename(_group_path(*k)) for k in groups
             if not os.path.exists(_group_path(*k))]
    # 2026-11-18: one ssh line with every name passed the Windows 32 KB command
    # limit and the error was swallowed; `fetch` chunks and reports failures.
    twohost.fetch(os.path.relpath(CACHE, ROOT).replace(os.sep, "/"), CACHE, [[n] for n in names])


def logs(workers):
    from new_sandbox import twohost
    os.makedirs(CACHE, exist_ok=True)
    if twohost.enabled() and os.path.relpath(CACHE, ROOT).startswith(".."):
        raise SystemExit("logs with TWOHOST_RUN: FN_NS_POOL and FN_NS_CACHE must be "
                         "repo-relative (the same path on both hosts)")
    groups = {}
    for c in pool_cells():
        for fold in FOLDS:
            if c["params"].get(fold) and fold in (os.environ.get("FN_NS_LOG_FOLDS") or FOLDS):
                groups.setdefault((fold, c["symbol"], c["bar_minutes"], c["window"]),
                                  set()).add(c["family"])

    def left():
        return [k for k in sorted(groups) if not os.path.exists(_group_path(*k))]
    todo = left()
    if os.environ.get("FN_LOG_SHARD"):            # "i/n": this host's share (PC + Mac)
        i, n = map(int, os.environ["FN_LOG_SHARD"].split("/"))
        todo = todo[i::n]
    print(f"{len(groups)} groups, {len(todo)} to log", flush=True)
    t0, done, failed = time.time(), 0, {}
    while todo:
        # the Mac works the list from its other end, so the hosts meet in the middle
        jobs = [(*k, groups[k]) for k in (todo[::-1] if twohost.IS_MAC else todo)]
        with multiprocessing.Pool(max(1, workers)) as pool:
            for key, code, err in pool.imap_unordered(_run_group, jobs):
                if code is None:
                    continue
                done += 1
                failed[key] = failed.get(key, 0) + (1 if code else 0)
                print(f"  [{done}/{len(groups)}] {key} exit {code}"
                      + (f"\n{err}" if code else ""), flush=True)
        if not twohost.enabled() or twohost.IS_MAC:
            break
        # the lead waits for the Mac's groups; one the Mac gave back is run here
        _pull_mac(groups)
        todo = [k for k in left() if failed.get(k, 0) < 2]
        if todo:
            print(f"logs: waiting for {len(todo)} groups held by the Mac", flush=True)
            time.sleep(20)
    if left():
        print(f"logs: {len(left())} groups NOT logged: {left()}", flush=True)
    print(f"logs done in {(time.time() - t0) / 60:.1f} min", flush=True)


def _shift_hours(symbol, window):
    """Hours a logged stamp runs ahead of real New York (`window_clock`)."""
    from new_sandbox import cfd_symbol_window_tf as wtf
    return (wtf.SHIFT_HOURS.get(symbol, 0) if window == "rth" else wtf.BROKER_DAY_SHIFT)


def load_logs():
    """{file: {"A": trades, "B": trades, "symbol", "spec"}}, {symbol: closes}, days."""
    cells, closes, days, faithful = {}, {}, set(), []
    by_file = {c["file"]: c for c in pool_cells()}
    for path in sorted(glob.glob(os.path.join(CACHE, "[AB]_*.pkl"))):
        fold, sym, _, window = os.path.basename(path)[:-4].split("_")
        # FIXED 2026-11-15: the logs keep the engine's stamps -- `rth` on New
        # York time (+6 h for the shifted Asian indices), every other window on
        # New York + 7 (`BROKER_DAY_SHIFT`). Moved to real New York here so all
        # sleeves share one timeline, as `the5ers_combined_strategies` does.
        shift = _shift_hours(sym, window) * 3600
        with open(path, "rb") as handle:
            g = pickle.load(handle)
        for name, entry in g["cells"].items():
            if name not in by_file:
                continue
            c = by_file[name]
            row = cells.setdefault(name, {"symbol": c["symbol"], "family": c["family"],
                                          "file": name, "spec": g["spec"]})
            row[fold] = [dict(t, entry_ts=t["entry_ts"] - shift, exit_ts=t["exit_ts"] - shift,
                              marks=[(s - shift, w, c_) for s, w, c_ in t["marks"]])
                         for t in entry["trades"]] if shift else entry["trades"]
            if entry["faithful"] is not None:
                faithful.append(entry["faithful"])
        closes.setdefault(sym, {}).update(g["closes"])
        # a non-RTH group's closes are keyed by its NY+7 day, which is already
        # the server day; an RTH group's server days are in `days`
        days.update(g["days"] if window == "rth" else g["closes"])
    cells = {k: v for k, v in cells.items() if "A" in v and "B" in v}
    return cells, closes, sorted(days), faithful


# =========================================================================== #
# the replay: sizes, marks, server days
# =========================================================================== #

def daily_multipliers(closes):
    lam = 0.5 ** (1.0 / VOL_HALFLIFE)
    out, variance, seen, previous = {}, 0.0, 0, None
    for day in sorted(closes):
        if seen < VOL_MIN_DAYS or variance <= 0.0:
            out[day] = 1.0
        else:
            annual = math.sqrt(variance * 252.0)
            out[day] = min(VOL_TARGET / annual, VOL_MAX_MULTIPLIER) if annual > 0 else 1.0
        close = closes[day]
        if previous is not None and previous > 0 and close > 0:
            change = close / previous - 1.0
            variance = (change * change if seen == 0
                        else lam * variance + (1.0 - lam) * change * change)
            seen += 1
        previous = close
    return out


def _lots(spec, trade, k, risk, vol):
    money = spec["multiplier"]
    if money <= 0 or trade["distance"] <= 0:
        return 0.0
    raw = ACCOUNT * RISK_FRACTION * k * risk * vol / (trade["distance"] * money)
    margin_lot = trade["entry"] * spec["contract_size"] * spec["fx_to_usd"] * MARGIN_FRACTION
    ceiling = min(spec["volume_max"], ACCOUNT / margin_lot) if margin_lot > 0 else 0.0
    step = spec["volume_step"]
    lots = math.floor(min(raw, ceiling) / step + 1e-10) * step
    if raw > 0 and lots + 1e-10 < spec["volume_min"]:
        lots = spec["volume_min"]          # force the minimum lot, as the live book
    return round(lots, 8)


def minlot_usd(cell, fold, lo=None, hi=None):
    spec = cell["spec"]
    risks = sorted(spec["volume_min"] * t["distance"] * spec["multiplier"]
                   for t in cell[fold] if (lo is None or t["exit_ts"] >= lo)
                   and (hi is None or t["exit_ts"] < hi))
    return risks[len(risks) // 2] if risks else 0.0


def dud(trades, keep=0.0, ref=None):
    """Every trade keeps timing, side and size; its points lose (1 - keep) x the
    sleeve's mean R x its stop distance (the live book's `_dud`)."""
    ref = trades if ref is None else ref
    r = [t["points"] / t["distance"] for t in ref if t["distance"] > 0]
    cut = (1 - keep) * (sum(r) / len(r) if r else 0.0)
    if not cut:
        return trades
    out = []
    for t in trades:
        if t["distance"] > 0:
            d = cut * t["distance"]
            t = dict(t, points=t["points"] - d,
                     marks=[(s, w - d, c - d) for s, w, c in t["marks"]])
        out.append(t)
    return out


def size(members, trades_of, vols, lo, hi):
    """[(entry_ts, exit_ts, pnl$, marks$)] for every member trade entered in [lo, hi).
    members: [(file, spec, symbol, k, risk)]."""
    out = []
    for name, spec, symbol, k, risk in members:
        vol = vols.get(symbol, {})
        money = spec["multiplier"]
        for t in trades_of[name]:
            if not (lo <= t["entry_ts"] < hi):
                continue
            lots = _lots(spec, t, k, risk, vol.get(t["entry_ts"] // DAY, 1.0))
            if lots <= 0:
                continue
            f = lots * money
            out.append((t["entry_ts"], t["exit_ts"], t["points"] * f,
                        [(s, w * f, c * f) for s, w, c in t["marks"]]))
    return out


def day_rows(sized, days):
    """`fundednext_challenge.daily_series(fixed=True)`: per server day in `days`,
    (return, worst dip, traded, reference gap) as fractions of $6,000. Every open
    position is marked at its bar's worst price all at once for the dip."""
    stamps = sorted({s for _, _, _, marks in sized for s, _, _ in marks}
                    | {x for _, x, _, _ in sized})
    entries = sorted(sized, key=lambda t: t[0])
    exits = sorted(sized, key=lambda t: t[1])
    traded = {server_day(t[0]) for t in sized}
    balance, ei, xi = ACCOUNT, 0, 0
    active = {}            # id -> [marks dict, last close $]
    by_day = {}
    for stamp in stamps:
        while xi < len(exits) and exits[xi][1] <= stamp:
            balance += exits[xi][2]
            active.pop(id(exits[xi]), None)
            xi += 1
        while ei < len(entries) and entries[ei][0] <= stamp:
            t = entries[ei]
            if t[1] > stamp:
                active[id(t)] = [dict((s, (w, c)) for s, w, c in t[3]), 0.0]
            ei += 1
        close_sum = low_sum = 0.0
        for state in active.values():
            mark = state[0].get(stamp)
            if mark is not None:
                state[1] = mark[1]
                low_sum += min(mark[0], mark[1])
            else:
                low_sum += state[1]
            close_sum += state[1]
        day = server_day(stamp)
        rec = by_day.get(day)
        marked, low = balance + close_sum, balance + low_sum
        if rec is None:
            by_day[day] = [marked, min(low, marked), None]
        else:
            rec[0] = marked
            rec[1] = min(rec[1], low)
    # closed balance at each day's start, for the daily-loss reference
    closed_steps = sorted((x, p) for _, x, p, _ in sized)
    rows, prev, ci, bal = [], ACCOUNT, 0, ACCOUNT
    for day in days:
        start = day * DAY - SERVER_OFFSET
        while ci < len(closed_steps) and closed_steps[ci][0] < start:
            bal += closed_steps[ci][1]
            ci += 1
        rec = by_day.get(day)
        close, low = (rec[0], rec[1]) if rec else (prev, prev)
        rows.append(((close - prev) / ACCOUNT, (min(low, prev) - prev) / ACCOUNT,
                     day in traded, (bal - prev) / ACCOUNT))
        prev = close
    return rows


# =========================================================================== #
# the challenge Monte Carlo (fundednext_challenge, verbatim rules)
# =========================================================================== #

def _phase(days, rng, target):
    equity, used, traded, worst_day, deepest = ACCOUNT, 0, 0, 0.0, 0.0
    goal, floor = ACCOUNT + target, ACCOUNT - MAX_LOSS
    n = len(days)
    while used < MC_MAX_DAYS:
        start = rng.randrange(0, n - MC_BLOCK_DAYS)
        for ret, dip, did, gap in days[start:start + MC_BLOCK_DAYS]:
            used += 1
            low = equity * (1 + dip)
            ref = equity * (1 + gap)
            worst_day, deepest = max(worst_day, ref - low), max(deepest, ACCOUNT - low)
            if low <= floor:
                return "max", used, worst_day, deepest
            if low <= ref - DAILY_LOSS:
                return "daily", used, worst_day, deepest
            equity *= 1 + ret
            traded += did
            if equity <= floor:
                return "max", used, worst_day, deepest
            if equity >= goal and traded >= MIN_DAYS:
                return "pass", used, worst_day, deepest
    return "stuck", used, worst_day, deepest


def mc_paths(days, paths, seed):
    rng = random.Random(seed)
    out = []
    for _ in range(paths):
        total, worst_day, deepest = 0, 0.0, 0.0
        for target in PHASE_TARGETS:
            outcome, used, day, deep = _phase(days, rng, target)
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
    return {**{k: round(100 * sum(r[0] == k for r in rows) / n, 1)
               for k in ("pass", "daily", "max", "stuck")},
            "paths": n, "median_days": pct(days, 0.5), "p90_days": pct(days, 0.9),
            "expected_days": round(sum(r[1] for r in rows) / n / p, 1) if p else None,
            "worst_day_50": round(pct([r[2] for r in won], .5)) if won else None,
            "deepest_50": round(pct([r[3] for r in won], .5)) if won else None,
            "deepest_95": round(pct([r[3] for r in won], .95)) if won else None}


# =========================================================================== #
# one refit: the live rule on the training trades
# =========================================================================== #

_W = {}


def _init(path):
    with open(path, "rb") as handle:
        _W.update(pickle.load(handle))


def _day_stream(trades, lo, hi):
    out = {}
    for t in trades:
        if lo <= t["exit_ts"] < hi and t["entry"]:
            d = t["exit_ts"] // DAY
            out[d] = out.get(d, 0.0) + t["points"] / t["entry"]
    return out


def down_rho(left, right):
    days = sorted(d for d in set(left) | set(right)
                  if left.get(d, 0.0) < 0 or right.get(d, 0.0) < 0)
    a = [left.get(d, 0.0) for d in days]
    b = [right.get(d, 0.0) for d in days]
    if len(a) < 3:
        return 0.0
    ma, mb = sum(a) / len(a), sum(b) / len(b)
    va = sum((x - ma) ** 2 for x in a)
    vb = sum((y - mb) ** 2 for y in b)
    if va <= 0 or vb <= 0:
        return 0.0
    return sum((x - ma) * (y - mb) for x, y in zip(a, b)) / math.sqrt(va * vb)


def loss_lift(left, right):
    days = sorted(set(left) & set(right))
    if len(days) < 10:
        return 1.0
    a = [left[d] < 0 for d in days]
    b = [right[d] < 0 for d in days]
    pa, pb = sum(a) / len(a), sum(b) / len(b)
    if pa <= 0 or pb <= 0:
        return 0.0
    return (sum(x and y for x, y in zip(a, b)) / len(days)) / (pa * pb)


def _training(cells, t_refit, variant="A"):
    """Each cell's trades closed before `t_refit`. A: 2025 on fold-A params, then
    2026 on fold-B params up to the refit (all out of sample). B/C: fold-B params
    from 2024 to the refit (2024-2025 in sample, as the live book was built)."""
    lo25, lo26 = _stamp(SEGMENT["A"][0]), _stamp(SEGMENT["B"][0])
    out = {}
    for name, c in cells.items():
        if variant == "A":
            out[name] = ([t for t in c["A"] if lo25 <= t["entry_ts"] and t["exit_ts"] < lo26]
                         + [t for t in c["B"] if lo26 <= t["entry_ts"] and t["exit_ts"] < t_refit])
        else:
            lo = _stamp(TRAIN_START[variant])
            out[name] = [t for t in c["B"] if lo <= t["entry_ts"] and t["exit_ts"] < t_refit]
    return out


def _sleeve_stats(trades, spec, vol):
    """Return % and closed dd % of the sleeve alone at k=1, risk 1 on $6,000."""
    sized = size([("x", spec, None, 1.0, 1.0)], {"x": trades}, {None: vol}, 0, 2 ** 40)
    bal = peak = ACCOUNT
    dd = 0.0
    for _, _, pnl, _ in sorted(sized, key=lambda t: t[1]):
        bal += pnl
        peak = max(peak, bal)
        dd = max(dd, (peak - bal) / peak)
    return 100 * (bal - ACCOUNT) / ACCOUNT, 100 * dd, len(sized)


def admit(cells, train, vols, t_refit, lo):
    rows = []
    for name, c in cells.items():
        trades = train[name]
        if len(trades) < 10:
            continue
        ret, dd, n = _sleeve_stats(trades, c["spec"], vols.get(c["symbol"], {}))
        k = 1.0
        if dd > 0:
            k = float(max(1, min(LEV_CAP, math.floor(LEV_TARGET_DD / dd))))
        elif ret > 0:
            k = LEV_CAP
        rows.append({"file": name, "symbol": c["symbol"], "family": c["family"], "k": k,
                     "return": ret * k, "dd": dd * k, "trades": n,
                     "minlot_usd": minlot_usd({"spec": c["spec"], "T": trades}, "T")})
    rows.sort(key=lambda r: -r["return"])
    streams = {}

    def stream(name):
        if name not in streams:
            streams[name] = _day_stream(train[name], lo, t_refit)
        return streams[name]
    chosen = []
    for row in rows:
        mine = stream(row["file"])
        ok = True
        for m in chosen:
            other = stream(m["file"])
            if down_rho(mine, other) > GATE_RHO or loss_lift(mine, other) > GATE_LIFT:
                ok = False
                break
        if ok:
            chosen.append(row)
    return rows, chosen


def _fits(m, risk):
    return m["minlot_usd"] <= OVERSHOOT_MAX * ACCOUNT * RISK_FRACTION * m["k"] * risk


def _members(chosen, n, risk):
    return [m for m in chosen if _fits(m, risk)][:n]


def stressed(members, risk, trades_of, specs, vols, lo, hi, days, paths, keep=1.0,
             share=DUD_SHARE, seed=7000):
    """The live book's stressed Monte Carlo: in each of 10 draws every sleeve on a
    dud symbol (exactly `share` of the draws per symbol) loses all its edge."""
    per = max(1, paths // DRAWS)
    symbols = {m["symbol"] for m in members}
    dud_in = {s: set(random.Random(s).sample(range(DRAWS), round(share * DRAWS)))
              for s in symbols}
    rows = []
    for d in range(DRAWS):
        logs = {}
        for m in members:
            t = trades_of[m["file"]]
            out = d in dud_in[m["symbol"]]
            logs[m["file"]] = dud(t) if out else (t if keep == 1 else dud(t, keep))
        sized = size([(m["file"], specs[m["file"]], m["symbol"], m["k"], risk) for m in members],
                     logs, vols, lo, hi)
        rows += mc_paths(day_rows(sized, days), per, seed + d)
    return mc_stats(rows)


def _dial_cell(job):
    n, risk = job
    members = _members(_W["chosen"], n, risk)
    if not members:
        return None
    s = stressed(members, risk, _W["train"], _W["specs"], _W["vols"],
                 _W["lo"], _W["hi"], _W["days"], _W["paths"])
    return {"n": n, "risk": risk, "members": len(members), **s}


def refit(cells, vols, all_days, t_refit, paths, workers, variant="A"):
    train = _training(cells, t_refit, variant)
    lo = _stamp(TRAIN_START[variant])
    rows, chosen = admit(cells, train, vols, t_refit, lo)
    days = [d for d in all_days if lo <= d * DAY - SERVER_OFFSET < t_refit]
    specs = {name: c["spec"] for name, c in cells.items()}
    fit = {r: sum(_fits(m, r) for m in chosen) for r in RISKS}
    floor = MIN_MEMBERS_C if variant == "C" else 1
    jobs = sorted({(n, r) for r in RISKS if fit[r]
                   for n in ({n for n in SIZES if n < fit[r]} | {fit[r]})
                   if n >= min(floor, fit[r])},
                  key=lambda j: -j[0])
    state = {"chosen": chosen, "train": train, "specs": specs, "vols": vols,
             "lo": lo, "hi": t_refit, "days": days, "paths": paths}
    path = os.path.join(CACHE, f"_refit_{variant}_{_label(t_refit)}.pkl")
    with open(path, "wb") as handle:
        pickle.dump(state, handle, protocol=5)
    with multiprocessing.Pool(max(1, workers), _init, (path,)) as pool:
        grid = [c for c in pool.imap_unordered(_dial_cell, jobs) if c]
    top = max(c["pass"] for c in grid)
    best = min((c for c in grid if c["pass"] >= top - PASS_TOLERANCE),
               key=lambda c: (c["expected_days"] or float("inf"), -c["pass"], -c["members"]))
    members = _members(chosen, best["n"], best["risk"])
    os.remove(path)
    return {"t": _label(t_refit), "pool": len(rows), "admitted": len(chosen),
            "risk": best["risk"], "members": members, "train_stressed": best,
            "train_days": len(days)}


# =========================================================================== #
# the walk-forward book
# =========================================================================== #

def book(paths, workers, variants=VARIANTS):
    cells, closes, all_days, faithful = load_logs()
    if not cells:
        raise SystemExit("no logs; run `export` then `logs`")
    bad = sum(1 for f in faithful if not f)
    print(f"{len(cells)} pool cells with both segments; 2025 logs reproduce the search's "
          f"fold-A OOS: {len(faithful) - bad}/{len(faithful)}")
    vols = {s: daily_multipliers(c) for s, c in closes.items()}
    results = {v: _book_variant(v, cells, vols, all_days, paths, workers) for v in variants}
    out = {"rule": {"gate": GATE, "rho": GATE_RHO, "lift": GATE_LIFT, "lev_cap": LEV_CAP,
                    "lev_target_dd": LEV_TARGET_DD, "overshoot": OVERSHOOT_MAX,
                    "sizes": SIZES, "risks": RISKS, "refits": REFITS, "paths": paths,
                    "variants": {"A": "out-of-sample training only",
                                 "B": "live way: fold-B 2024-25 in sample + 2026 so far",
                                 "C": f"B with >= {MIN_MEMBERS_C} sleeves"}},
           "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "variants": results}
    path = os.path.join(CACHE, "fundednext_wf_book.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(out, handle, indent=2, default=str)
    for v, r in results.items():
        print(f"\n================ version {v}: {out['rule']['variants'][v]} ================")
        _print(r)
    print("\nCOMPARISON (2026 full edge | 2026 50% edge | training row):")
    for v, r in results.items():
        mc = r["montecarlo"]
        a, h, t = mc["2026 edge kept 100%"], mc["2026 edge kept 50%"], mc["training (first refit's book)"]
        print(f"  {v}: {a['pass']:5.1f}% / {a['median_days']} d | {h['pass']:5.1f}% / "
              f"{h['median_days']} d | train {t['pass']:5.1f}% / {t['median_days']} d | "
              f"2026 ${r['pnl_2026']:+,.0f}")
    print(f"-> {path}")


def _book_variant(variant, cells, vols, all_days, paths, workers):
    specs = {name: c["spec"] for name, c in cells.items()}
    end = max(t["exit_ts"] for c in cells.values() for t in c["B"]) + 1
    refits = []
    for i, t in enumerate(REFITS):
        t_refit = _stamp(t)
        if t_refit >= end:
            break
        r = refit(cells, vols, all_days, t_refit, paths, workers, variant)
        r["until"] = REFITS[i + 1] if i + 1 < len(REFITS) else _label(end)
        refits.append(r)
        s = r["train_stressed"]
        print(f"refit {r['t']}: pool {r['pool']}, admitted {r['admitted']}, book "
              f"{len(r['members'])} @ {r['risk']} -- training stressed pass {s['pass']}% "
              f"median {s['median_days']} d", flush=True)
    # the test: each quarter frozen, joined
    lo26 = _stamp(SEGMENT["B"][0])
    # the MC cuts at SCREEN_END (10-13), the live book's data end; later days are
    # only reported as P&L (unseen by params, pool and book alike)
    cut = min(end, _stamp(SCREEN_END))
    test_days = [d for d in all_days if lo26 <= d * DAY - SERVER_OFFSET < cut]
    post_days = [d for d in all_days if cut <= d * DAY - SERVER_OFFSET < end]

    def joined(keep=1.0, alive=None):
        sized = []
        for r in refits:
            q_lo, q_hi = _stamp(r["t"]), _stamp(r["until"]) if r["until"] in REFITS else end
            logs = {}
            for m in r["members"]:
                t = cells[m["file"]]["B"]
                q = [x for x in t if q_lo <= x["entry_ts"] < q_hi]
                logs[m["file"]] = (dud(q, 0.0, t) if alive is not None and m["symbol"] not in alive
                                   else q if keep == 1 else dud(q, keep, t))
            sized += size([(m["file"], specs[m["file"]], m["symbol"], m["k"], r["risk"])
                           for m in r["members"]], logs, vols, q_lo, q_hi)
        return sized

    report = {}
    for keep in EDGE_KEPT:
        rows = day_rows(joined(keep), test_days)
        report[f"2026 edge kept {int(keep * 100)}%"] = mc_stats(mc_paths(rows, paths, 11))
    syms = sorted({m["symbol"] for r in refits for m in r["members"]})
    alive_rows = []
    for d in range(DRAWS):
        alive = set(random.Random(100 + d).sample(syms, len(syms) // 2))
        alive_rows += mc_paths(day_rows(joined(1.0, alive), test_days), paths // DRAWS, 300 + d)
    report["2026 sym alive 50%"] = mc_stats(alive_rows)
    full = day_rows(joined(), test_days)
    pnl_2026 = sum(r[0] for r in full) * ACCOUNT
    every = day_rows(joined(), test_days + post_days)       # rows chain from day 1
    post = sum(r[0] for r in every[len(test_days):]) * ACCOUNT
    # the overfit: the same first-refit book on the days it was chosen on
    first = refits[0]
    train_trades = _training(cells, _stamp(first["t"]), variant)
    tr_days = [d for d in all_days if _stamp(TRAIN_START[variant]) <= d * DAY - SERVER_OFFSET
               < _stamp(first["t"])]
    tr_rows = day_rows(size([(m["file"], specs[m["file"]], m["symbol"], m["k"], first["risk"])
                             for m in first["members"]], train_trades, vols,
                            0, _stamp(first["t"])), tr_days)
    report["training (first refit's book)"] = mc_stats(mc_paths(tr_rows, paths, 13))
    q1 = [r for r, d in zip(full, test_days)
          if d * DAY - SERVER_OFFSET < (_stamp(REFITS[1]) if len(REFITS) > 1 else cut)]
    edge_kept = ((sum(r[0] for r in q1) / max(1, len(q1)))
                 / (sum(r[0] for r in tr_rows) / max(1, len(tr_rows)))) if tr_rows else None
    return {"refits": refits, "montecarlo": report, "pnl_2026": round(pnl_2026, 2),
            "pnl_post_seal": round(post, 2), "post_seal_days": len(post_days),
            "edge_kept_q1_vs_training": None if edge_kept is None else round(edge_kept, 3)}


def _print(out):
    print(f"\n{'row':38} {'pass':>6} {'daily':>6} {'max':>6} {'median d':>9} "
          f"{'exp d':>7} {'worst day':>9} {'deep p50':>9} {'deep p95':>9}")
    for name, s in out["montecarlo"].items():
        print(f"{name:38} {s['pass']:5.1f}% {s['daily']:5.1f}% {s['max']:5.1f}% "
              f"{str(s['median_days']):>9} {str(s['expected_days']):>7} "
              f"{str(s['worst_day_50']):>9} {str(s['deepest_50']):>9} {str(s['deepest_95']):>9}")
    print(f"\n2026 P&L of the joined book on $6,000: ${out['pnl_2026']:+,.0f}; after "
          f"{POST_SEAL} ({out['post_seal_days']} days): ${out['pnl_post_seal']:+,.0f}")
    print(f"edge kept, 2026 Q1 vs its training days: {out['edge_kept_q1_vs_training']}")
    for r in out["refits"]:
        print(f"\nrefit {r['t']} -> {r['until']}: {len(r['members'])} sleeves @ {r['risk']} "
              f"(pool {r['pool']}, admitted {r['admitted']})")
        for m in r["members"]:
            print(f"   {m['symbol']:8} {m['family']:24} k {m['k']:.0f}  train ret {m['return']:+7.1f}% "
                  f"dd {m['dd']:5.1f}% n {m['trades']}")


if __name__ == "__main__":
    sys.modules.setdefault("new_sandbox.fundednext_combined", sys.modules["__main__"])
    from new_sandbox import twohost as _twohost
    _twohost.low_priority()
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("screen", "export", "logs", "book", "_log", "_screen"))
    parser.add_argument("rest", nargs="*")
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--paths", type=int, default=10_000)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--variants", default="B")      # B = the live way
    args = parser.parse_args()
    if BROKER != "fundednext" and args.command in ("logs", "book", "_log"):
        raise SystemExit(f"`{args.command}` is FundedNext only (FN_NS_BROKER={BROKER})")
    if args.command == "screen":
        screen(args.workers)
    elif args.command == "_screen":
        symbol, bar, window = args.rest[:3]
        _screen_child(symbol, int(bar), window, args.rest[3] if len(args.rest) > 3 else "")
    elif args.command == "export":
        export(args.dry_run)
    elif args.command == "logs":
        logs(args.workers)
    elif args.command == "book":
        book(args.paths, args.workers, tuple(args.variants.split(",")))
    else:
        fold, symbol, bar, window, families = args.rest
        _log_child(fold, symbol, int(bar), window, set(families.split(",")))
