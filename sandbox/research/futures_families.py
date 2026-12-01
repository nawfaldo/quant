"""The `new_cfd_families` family search on CME MICRO index futures, priced at
NinjaTrader: MES (`es`) and MNQ (`nq`).

WHAT IT IS. The same families, the same engine and the same two-fold
walk-forward as `new_cfd_families` (FundedNext), with the CFD broker swapped
for a futures one. Nothing in `cfd_families` / `cfd_tt_families` is edited:
this module imports them and installs a `ninjatrader` broker profile before
anything runs, in this process and in every spawned worker (a spawned worker
re-imports this module as `__mp_main__`, which re-runs the install).

    families   the 86 of `new_cfd_families.FAMILIES` (its 12 `tbd_*`
               @tradebydata additions are left out) + the 15 `nov_*` rules in
               `tt_nov2026/` (quantpad 9, thequantbuilder 6) = 101
    symbols    es -> MES ($5 / point), nq -> MNQ ($2 / point), traded in WHOLE
               micro contracts; signals and fills both off `es_1m` / `nq_1m`,
               the back-adjusted CME continuum (ratio-adjusted, ~1.00 over
               2024-2026, so a tick in points is a tick)
    windows    rth (09:30-16:00 NY), offhour (entries only while rth is shut),
               night 17-23, early_morning 23-05, morning 05-11, afternoon 11-17
    bars       5m, 15m, 30m, 1h

COST MODEL (NinjaTrader, Free plan, micro equity index futures):

    spread       1 tick = 0.25 points round trip, in bp of the entry minute's
                 close (`fill_models.ninjatrader`) -- $1.25 MES, $0.50 MNQ
    commission   $0.94 per side all-in ($0.39 NinjaTrader + $0.36 exchange/NFA
                 + $0.19 clearing; NinjaTrader's own figure for MES, Aug 2026),
                 so $1.88 per contract round trip, charged once per trade.
                 MNQ is ASSUMED to pay the same CME micro equity fees.
    slippage     `cfd_families.SLIPPAGE_BP` (0.2 bp) on top, as every run
    financing    none (a future has no swap; no family holds past its window)

SIZING. `CFD_BALANCE` (default $50,000), 1.5% risk per trade on the stop,
rounded DOWN to whole micro contracts, notional capped at 4x equity
(`cfd_families.MARGIN_FRACTION`). A trade that sizes to zero contracts is not
taken.

WALK-FORWARD (as `new_cfd_families` for FundedNext, the same calendar years so
the two are comparable):

    fold A   params chosen on 2024        -> out of sample 2025
    fold B   params chosen on 2024-2025   -> out of sample 2026-01 .. data end
             (es_1m ends 2026-06-24, nq_1m 2026-06-10)

Fold A runs select -> validate -> coinflip with trial streams (PBO, DSR);
fold B select -> validate. Warm-up starts `FUT_WARMUP` (2022-01-01) so the
indicators have two years of history before the first selection year.

    py -m sandbox.research.futures_families run [--symbols es,nq]
        [--bar-minutes 60,30,15,5] [--windows rth,offhour,...] [--kinds cfd,tt]
        [--parallel 3] [--workers 1]                       # resumable
    py -m sandbox.research.futures_families export         # pool + report
    py -m sandbox.research.futures_families summary
"""
from __future__ import annotations

import os
import sys

# --------------------------------------------------------------------------- #
# bootstrap: runs at import, in the driver, every child and every worker
# --------------------------------------------------------------------------- #

BROKER = "ninjatrader"
#: Micro contract per study symbol.
CONTRACT = {"es": "MES", "nq": "MNQ"}
#: USD per index point per contract.
MULTIPLIER = {"es": 5.0, "nq": 2.0}
TICK = 0.25
#: USD per contract, round trip, all-in (see the docstring).
COMMISSION_RT = float(os.environ.get("FUT_COMMISSION_RT", "1.88"))
#: Last close of each table, for the reporting-only constant spread / bp.
REFERENCE_PRICE = {"es": 7450.0, "nq": 28900.0}
WARMUP = os.environ.get("FUT_WARMUP", "2022-01-01")
RTH = (9 * 60 + 30, 16 * 60)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
NOV_DIR = os.path.join(ROOT, "tt_nov2026")
NOV_MODULES = ("tt_nov2026_quantpad", "tt_nov2026_thequantbuilder")

# `cfd_families` and `cfd_tt_families` refuse an unknown CFD_BROKER at import,
# so they are imported as Exness and re-pointed below.
os.environ["CFD_BROKER"] = "exness"
os.environ.setdefault("EXNESS_FILL_MODEL", BROKER)
from sandbox.research import cfd_families as cf       # noqa: E402

TT = os.environ.get("FUT_KIND") == "tt"
if TT:
    from sandbox.research import cfd_tt_families as tt  # noqa: E402


def _snapshot():
    symbols = {}
    for symbol, contract in CONTRACT.items():
        price = REFERENCE_PRICE[symbol]
        symbols[symbol] = {
            "broker": contract, "digits": 2, "point": TICK,
            "tick_size": TICK, "tick_value": TICK * MULTIPLIER[symbol],
            "multiplier": MULTIPLIER[symbol],
            # notional per contract = price * multiplier (the margin cap)
            "contract_size": MULTIPLIER[symbol],
            "volume_min": 1.0, "volume_step": 1.0, "volume_max": 100.0,
            "currency_profit": "USD",
            "swap_mode": None, "swap_long": 0.0, "swap_short": 0.0,
            "swap_rollover3days": None,
            "price": price, "spread_price": TICK,
            "spread_bp": round(1e4 * TICK / price, 4),
            "tick_age_s": 0, "quoted_at": "session",
        }
    return {"read_at": "synthetic", "account": {"name": "NinjaTrader", "currency": "USD"},
            "cost_model": PROFILE["cost_model"], "fx_to_usd": {"USD": 1.0},
            "symbols": symbols}


PROFILE = {
    "account": "NinjaTrader Free plan (CME micro futures)",
    "terminal": "",
    "spec_path": os.path.join(cf.RESULTS, "ninjatrader_specs.json"),
    # `broker_minute_table('es')` -> `es_1m`: the contract's own minutes
    "table_prefix": "",
    "tick_clock": "utc",
    "commission": {"future": ("usd_per_lot", COMMISSION_RT)},
    "cost_model": (f"1 tick spread (0.25 pt) + ${COMMISSION_RT:.2f}/contract round "
                   "trip all-in (NinjaTrader Free micro $0.39/side + exchange, NFA, "
                   "clearing), no financing"),
}


def _install():
    cf.BROKERS[BROKER] = PROFILE
    cf.BROKER = BROKER
    cf.PROFILE = PROFILE
    cf.SPEC_PATH = PROFILE["spec_path"]
    cf.RESULT_PREFIX = f"{BROKER}_families{cf.SPLIT_TAG}"
    cf.FILL_MODEL = os.environ.get("EXNESS_FILL_MODEL") or BROKER
    cf._SPECS = _snapshot()
    cf.broker_symbol = lambda symbol: symbol.upper()
    cf.SESSION.update(es=RTH, nq=RTH)
    original = cf.resolve

    def resolve(symbol, *args, **kwargs):
        if symbol not in CONTRACT:
            raise SystemExit(f"{symbol}: futures_families trades es / nq only")
        spec = original(symbol, *args, **kwargs)
        spec["warmup"] = max(spec["warmup"], WARMUP)
        spec["broker"] = CONTRACT[symbol]
        return spec

    if not getattr(cf.resolve, "_futures", False):
        resolve._futures = True
        cf.resolve = resolve
    if TT:
        _install_tt()
    os.environ["CFD_BROKER"] = BROKER


def _load_nov():
    import importlib.util  # noqa: PLC0415
    out = []
    for name in NOV_MODULES:
        full = f"sandbox.research.{name}"
        module = sys.modules.get(full)
        if module is None:
            spec = importlib.util.spec_from_file_location(
                full, os.path.join(NOV_DIR, f"{name}.py"))
            module = importlib.util.module_from_spec(spec)
            sys.modules[full] = module
            spec.loader.exec_module(module)
        out.append(module)
    return out


def _install_tt():
    """Register `tt_nov2026/` exactly as `cfd_tt_families` registers a creator
    module, then re-run its install so `cf` sees them (and the ninjatrader
    result prefix)."""
    for module in _load_nov():
        if module in tt.CREATOR_MODULES:
            continue
        tt.CREATOR_MODULES = (*tt.CREATOR_MODULES, module)
        for name, spec in module.SPECS.items():
            compute, axes, ny, exit_ = spec[:4]
            hold = spec[4] if len(spec) > 4 else "session"
            syms = spec[5] if len(spec) > 5 else (tt.NY_CLOCK_SYMBOLS if ny else None)
            tt.EVENT_FAMILIES[name] = compute
            tt.FAMILIES[name] = cf.Family(
                tt._event_signal(name),
                (lambda p, g, _a=axes: {**_a(g), **tt._ENGINE}),
                scope="intraday", hold=hold, symbols=syms)
            if exit_ is not None:
                cf.EXIT_SIGNALS[name] = exit_
        tt.GROUPS.setdefault("nov2026", ())
        tt.GROUPS["nov2026"] = (*tt.GROUPS["nov2026"], *module.SPECS)
    tt.install()
    tt.LOGS = os.path.join(RESULTS, "_tt_logs")


RESULTS = os.path.join(ROOT, "sandbox", "results", "futures_families", f"{BROKER}_wf")
_install()

# --------------------------------------------------------------------------- #
# the search (driver side)
# --------------------------------------------------------------------------- #

import glob             # noqa: E402
import json             # noqa: E402
import subprocess       # noqa: E402
import threading        # noqa: E402
import time             # noqa: E402

#: Folder name -> what `--window` is given (as `new_cfd_families.WINDOWS`).
WINDOWS = {"rth": "rth", "offhour": "off", "night": "17:00-23:00",
           "early_morning": "23:00-05:00", "morning": "05:00-11:00",
           "afternoon": "11:00-17:00"}
SYMBOLS = ("es", "nq")
BARS = (60, 30, 15, 5)
FOLDS = {"A": "2024", "B": "2024-2025"}
DATA_END = os.environ.get("FUT_DATA_END", "2026-06-25")
FOLD_OOS = {"A": ("2025-01-01", "2026-01-01"), "B": ("2026-01-01", DATA_END)}
NOV_FAMILIES = None     # filled from the modules, see `families`
ENV = {
    "CFD_BALANCE": os.environ.get("CFD_BALANCE", "50000"),
    "CFD_BROKER_HOURS": "1", "EXNESS_FILLS_ONLY": "1", "EXNESS_HOLD_SKIP": "1",
    "CFD_TRIM_WARMUP": "1", "CFD_TRIAL_STREAMS": "1",
    "EXNESS_SELECT_RANK": "plateau", "PYTHONIOENCODING": "utf-8",
    "EXNESS_FILL_MODEL": BROKER,
}
STATE = os.path.join(RESULTS, "_run")
MIN_OOS_TRADES, MAX_COINFLIP_P = 20, 0.30


def families():
    """{'cfd': [...], 'tt': [...]}: the 86 + the 15 nov rules."""
    from sandbox.research import new_cfd_families as ncf  # noqa: PLC0415
    base = [f for f in ncf.FAMILIES if not f.startswith("tbd_")]
    assert len(base) == 86, len(base)
    nov = [name for m in _load_nov() for name in m.SPECS]
    cfd = [f for f in base if f in cf.FAMILIES]
    return {"cfd": cfd, "tt": [f for f in base if f not in cf.FAMILIES] + nov}


def timeframe(bar):
    return "1h" if int(bar) == 60 else f"{int(bar)}m"


def job_dir(kind, symbol, bar, window):
    return os.path.join(RESULTS, kind, f"{symbol}-{timeframe(bar)}-{window}")


def fold_files(job):
    """{fold: result json} in one job folder."""
    out = {}
    for path in glob.glob(os.path.join(job, "*.json")):
        name = os.path.basename(path)
        if "_null_" in name or name.endswith("_coinflip.json"):
            continue
        for fold, split in FOLDS.items():
            first, _, last = split.partition("-")
            if f"_is{first}-{last or first}_" in name:
                out[fold] = path
    return out


def _load(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


_print_lock = threading.Lock()


def say(text):
    with _print_lock:
        print(text, flush=True)


def _stage(kind, symbol, window, bar, fams, stage, fold, out, workers, log):
    cmd = [sys.executable, "-m", "sandbox.research.futures_families", "child", kind,
           stage, "--symbols", symbol, "--families", ",".join(fams),
           "--bar-minutes", str(bar), "--window", WINDOWS[window],
           "--workers", str(workers)]
    env = dict(os.environ, **ENV, FUT_KIND=kind, CFD_SPLIT=FOLDS[fold],
               CFD_OOS_END=FOLD_OOS[fold][1], CFD_RESULTS_DIR=out,
               PYTHONPATH=ROOT + os.pathsep + os.environ.get("PYTHONPATH", ""))
    if fold != "A":
        env["CFD_TRIAL_STREAMS"] = "0"
    log.write(f"== fold {fold} {stage} @{time.strftime('%H:%M:%S')}\n")
    log.flush()
    start = os.path.getsize(log.name)
    done = subprocess.run(cmd, cwd=ROOT, env=env, stdout=log, stderr=log)
    log.flush()
    with open(log.name, encoding="utf-8", errors="replace") as handle:
        handle.seek(start)
        said = handle.read()
    bad = (done.returncode != 0 or "job(s) failed" in said
           or "Traceback (most recent" in said or "FAILED " in said)
    if bad and stage != "select" and ("no OOS winner" in said or "no seal" in said):
        return "skip"
    if bad:
        log.write(f"!! fold {fold} {stage} failed (exit {done.returncode})\n")
        return "fail"
    return "ok"


def run_job(kind, symbol, window, bar, fams, workers, log):
    out = job_dir(kind, symbol, bar, window)
    os.makedirs(out, exist_ok=True)
    for fold in FOLDS:
        stages = ("select", "validate", "coinflip") if fold == "A" else ("select", "validate")
        for stage in stages:
            status = _stage(kind, symbol, window, bar, fams, stage, fold, out, workers, log)
            if status == "fail":
                return False
            if status == "skip":
                break
            if stage == "select":
                path = fold_files(out).get(fold)
                if path is None:
                    log.write(f"!! fold {fold}: select wrote no result\n")
                    return False
                if not any((_load(path).get("families") or {}).values()):
                    log.write(f"== fold {fold}: no family passed in sample\n")
                    break
    return True


def run(args):
    fams = families()
    kinds = [k for k in args.kinds.split(",") if fams.get(k)]
    windows = args.windows.split(",")
    unknown = sorted(set(windows) - set(WINDOWS))
    if unknown:
        raise SystemExit(f"unknown window {unknown}; known {list(WINDOWS)}")
    if args.families:
        wanted = set(args.families.split(","))
        fams = {k: [f for f in v if f in wanted] for k, v in fams.items()}
        kinds = [k for k in kinds if fams[k]]
    jobs = [(k, s, w, b) for b in map(int, args.bar_minutes.split(","))
            for s in args.symbols.split(",") for w in windows for k in kinds]
    os.makedirs(os.path.join(STATE, "logs"), exist_ok=True)
    done_path = os.path.join(STATE, "done.txt")
    seen = set()
    if os.path.exists(done_path):
        with open(done_path, encoding="utf-8") as handle:
            seen = {" ".join(line.split()[1:5]) for line in handle if line.startswith("DONE ")}
    todo = [j for j in jobs if " ".join(map(str, j)) not in seen]
    say(f"{len(jobs)} jobs, {len(todo)} to run; families cfd {len(fams['cfd'])}, "
        f"tt {len(fams['tt'])}; {args.parallel} at once, {args.workers} worker(s) each")
    queue = list(todo)
    lock = threading.Lock()
    began = time.time()
    count = [0]
    running = [0]
    #: A second job starts only while this much RAM is free (this laptop has
    #: 7.8 GB and other apps hold ~5 GB): the first always runs.
    min_free = float(os.environ.get("FUT_MIN_FREE_GB", "2.5")) * 1e9

    def worker():
        while True:
            with lock:
                if not queue:
                    return
                free = cf.available_memory()
                if running[0] and free is not None and free < min_free:
                    job = None
                else:
                    job = queue.pop(0)
                    running[0] += 1
            if job is None:
                time.sleep(30)
                continue
            kind, symbol, window, bar = job
            tag = " ".join(map(str, job))
            started = time.time()
            log_path = os.path.join(STATE, "logs", tag.replace(" ", "_") + ".log")
            try:
                with open(log_path, "a", encoding="utf-8") as log:
                    ok = run_job(kind, symbol, window, bar, fams[kind], args.workers, log)
            except Exception as error:   # noqa: BLE001
                ok = False
                say(f"  {tag}: {type(error).__name__}: {error}")
            with lock:
                running[0] -= 1
                count[0] += 1
                n = count[0]
                with open(done_path, "a", encoding="utf-8") as handle:
                    handle.write(f"{'DONE' if ok else 'FAIL'} {tag} {time.strftime('%F_%T')}\n")
            say(f"  {n}/{len(todo)} {tag}: {'done' if ok else 'FAILED'} "
                f"({(time.time() - started) / 60:.1f} min, total "
                f"{(time.time() - began) / 3600:.2f} h)")

    threads = [threading.Thread(target=worker) for _ in range(max(1, args.parallel))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()


# --------------------------------------------------------------------------- #
# export
# --------------------------------------------------------------------------- #

def cells():
    from sandbox.research import new_cfd_families as ncf  # noqa: PLC0415
    out = []
    for kind in ("cfd", "tt"):
        for job in sorted(glob.glob(os.path.join(RESULTS, kind, "*"))):
            symbol, tf, window = os.path.basename(job).split("-", 2)
            files = fold_files(job)
            if "A" not in files:
                continue
            fold = {f: _load(p) for f, p in files.items()}
            coin = files["A"][:-len(".json")] + "_coinflip.json"
            flips = (_load(coin).get("coinflip") or {}) if os.path.exists(coin) else {}
            for family, a in (fold["A"].get("families") or {}).items():
                if not a:
                    continue
                oos = ((fold["A"].get("validation") or {}).get(family) or {}).get("oos")
                if not oos:
                    continue
                b = ((fold.get("B") or {}).get("families") or {}).get(family)
                b_oos = (((fold.get("B") or {}).get("validation") or {})
                         .get(family) or {}).get("oos")
                stats = {}
                got = ncf._trial_streams(files["A"][:-len(".json")] + "_trials.npz", family)
                if got is not None:
                    keys, _weeks, matrix = got
                    stats["pbo_A"] = ncf.pbo(matrix)
                    stats["trials_A"] = len(keys)
                    key = ncf._frozen_json(a["params"])
                    if key in keys:
                        stats["dsr_A"] = ncf.deflated_sharpe(matrix[keys.index(key)],
                                                             ncf._sharpe(matrix))
                flip = flips.get(family) or {}
                out.append({
                    "symbol": symbol, "contract": CONTRACT[symbol], "family": family,
                    "timeframe": tf, "window": window, "broker": BROKER,
                    "initial_balance": float(ENV["CFD_BALANCE"]),
                    "search": "cfd_families" if kind == "cfd" else "cfd_tt_families",
                    "params": (b or a)["params"],
                    "wf_params": [
                        {"from": FOLD_OOS["A"][0], "to": FOLD_OOS["A"][1],
                         "split": FOLDS["A"], "params": a["params"]},
                        {"from": FOLD_OOS["B"][0], "to": FOLD_OOS["B"][1],
                         "split": FOLDS["B"], "params": b["params"] if b else None}],
                    "fold_A": {"in_sample": a["in_sample"], "oos": oos,
                               "coinflip_p": flip.get("p_value"),
                               "robust_neighbours": a.get("robust_neighbours")},
                    "fold_B": {"in_sample": (b or {}).get("in_sample"), "oos": b_oos},
                    "param_shift": ncf._shift(a["params"], (b or {}).get("params")),
                    **stats,
                    "provenance": {"fold_A": os.path.relpath(files["A"], RESULTS),
                                   "fold_B": os.path.relpath(files["B"], RESULTS)
                                   if "B" in files else None}})
    return out


def _passes(cell):
    oos, p = cell["fold_A"]["oos"], cell["fold_A"]["coinflip_p"]
    return (oos["trades"] >= MIN_OOS_TRADES and oos["return_pct"] > 0
            and p is not None and p <= MAX_COINFLIP_P)


def _f(value, fmt="{:.1f}"):
    return "-" if value is None else fmt.format(value)


def export():
    from sandbox.research import new_cfd_families as ncf  # noqa: PLC0415
    every = cells()
    passed = [c for c in every if _passes(c)]
    pool = ncf.dedupe(passed)
    pool_dir = os.path.join(RESULTS, "pool")
    os.makedirs(pool_dir, exist_ok=True)
    for name in glob.glob(os.path.join(pool_dir, "*.json")):
        os.remove(name)
    for c in pool:
        name = f"{c['symbol']}_{c['family']}-{c['timeframe']}-{c['window']}.json"
        with open(os.path.join(pool_dir, name), "w", encoding="utf-8") as handle:
            json.dump(c, handle, indent=2, sort_keys=True, default=str)
    with open(os.path.join(RESULTS, "all_cells.json"), "w", encoding="utf-8") as handle:
        json.dump(every, handle, indent=1, default=str)
    report(every, passed, pool)


def report(every, passed, pool):
    day = time.strftime("%Y-%m-%d")
    path = os.path.join(RESULTS, f"FUTURES_FAMILY_STUDY_{day}.md")
    jobs = [p for k in ("cfd", "tt") for p in glob.glob(os.path.join(RESULTS, k, "*-*-*"))]
    lines = [f"# Futures family study -- NinjaTrader micro (MES / MNQ), {day}", "",
             f"Cost: {PROFILE['cost_model']}; +{cf.SLIPPAGE_BP} bp slippage. "
             f"Balance ${float(ENV['CFD_BALANCE']):,.0f}, 1.5% risk, whole micro contracts.",
             "Walk-forward: fold A IS 2024 -> OOS 2025; fold B IS 2024-2025 -> OOS 2026 "
             "(to data end, es 2026-06-24 / nq 2026-06-10).", "",
             f"- job folders: {len(jobs)}",
             f"- fold-A picks (a family passed in-sample gates): {len(every)}",
             f"- pass the 2025 pre-filter (OOS trades >= {MIN_OOS_TRADES}, return > 0, "
             f"coin-flip p <= {MAX_COINFLIP_P}): {len(passed)}",
             f"- after clone dedupe: **{len(pool)}**", ""]
    both = [c for c in pool if (c["fold_B"]["oos"] or {}).get("return_pct", 0) > 0]
    lines.append(f"- of those, positive again in 2026 OOS (fold B params): **{len(both)}**")
    lines += ["", "## Pool (sorted by 2026 OOS return)", "",
              "| symbol | family | tf | window | 2025 trades | 2025 ret % | 2025 PF | "
              "2025 maxDD % | coin p | 2026 trades | 2026 ret % | 2026 PF | PBO A | DSR A |",
              "|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    key = lambda c: -((c["fold_B"]["oos"] or {}).get("return_pct") or -1e9)  # noqa: E731
    for c in sorted(pool, key=key):
        a, b = c["fold_A"]["oos"], c["fold_B"]["oos"] or {}
        lines.append(
            f"| {c['contract']} | {c['family']} | {c['timeframe']} | {c['window']} | "
            f"{a['trades']} | {_f(a['return_pct'])} | {_f(a.get('pf'), '{:.2f}')} | "
            f"{_f(a.get('max_dd_pct'))} | {_f(c['fold_A']['coinflip_p'], '{:.2f}')} | "
            f"{b.get('trades', '-')} | {_f(b.get('return_pct'))} | "
            f"{_f(b.get('pf'), '{:.2f}')} | {_f(c.get('pbo_A'), '{:.2f}')} | "
            f"{_f(c.get('dsr_A'), '{:.2f}')} |")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")
    print("\n".join(lines[:14]))
    print(f"\nwrote {path}")


def summary():
    done_path = os.path.join(STATE, "done.txt")
    if os.path.exists(done_path):
        with open(done_path, encoding="utf-8") as handle:
            rows = [line.split() for line in handle if line.strip()]
        print(f"{sum(r[0] == 'DONE' for r in rows)} done, "
              f"{sum(r[0] == 'FAIL' for r in rows)} failed")
    every = cells()
    print(f"{len(every)} fold-A picks, {sum(map(_passes, every))} pass the pre-filter")


# --------------------------------------------------------------------------- #
# command line
# --------------------------------------------------------------------------- #

def _keep_awake(on):
    """Hold off idle sleep (Windows) while this process lives."""
    try:
        import ctypes  # noqa: PLC0415
        flags = 0x80000000 | (0x00000001 if on else 0)   # CONTINUOUS | SYSTEM_REQUIRED
        ctypes.windll.kernel32.SetThreadExecutionState(flags)
    except Exception:   # noqa: BLE001
        pass


def _pass(bars, parallel, symbols=",".join(SYMBOLS)):
    """One `run` pass as its own process, so a crash in one cannot end the rest."""
    cmd = [sys.executable, "-m", "sandbox.research.futures_families", "run",
           "--symbols", symbols, "--bar-minutes", bars, "--parallel", str(parallel),
           "--workers", "1"]
    say(f"\n#### pass {bars} x{parallel} @{time.strftime('%F %T')}")
    env = dict(os.environ, PYTHONPATH=ROOT + os.pathsep + os.environ.get("PYTHONPATH", ""))
    return subprocess.run(cmd, cwd=ROOT, env=env).returncode


def _failed(bars):
    done_path = os.path.join(STATE, "done.txt")
    if not os.path.exists(done_path):
        return 0
    status = {}
    with open(done_path, encoding="utf-8") as handle:
        for line in handle:
            parts = line.split()
            if len(parts) >= 5:
                status[" ".join(parts[1:5])] = parts[0]
    wanted = set(bars.split(","))
    return sum(v == "FAIL" for k, v in status.items() if k.split()[3] in wanted)


def supervise(parallel=2, retries=3):
    """Unattended: 1h/30m/15m (2 at once) -> export -> 5m (1 at once) -> export.
    Each phase is re-run until nothing in it fails (at most `retries` extra
    passes, the extra ones one job at a time); export runs after each phase."""
    _keep_awake(True)
    try:
        for bars, width in (("60,30,15", parallel), ("5", 1)):
            _pass(bars, width)
            for _ in range(retries):
                if not _failed(bars):
                    break
                say(f"{_failed(bars)} failed job(s) at {bars} -- retrying one at a time")
                _pass(bars, 1)
            try:
                export()
            except Exception as error:   # noqa: BLE001
                say(f"export failed: {type(error).__name__}: {error}")
        say(f"\n#### supervise finished @{time.strftime('%F %T')}")
    finally:
        _keep_awake(False)


def child(argv):
    """`child <kind> <stage> ...`: one stage of one job, in this process."""
    kind, rest = argv[0], argv[1:]
    sys.argv = [sys.argv[0], *rest]
    if kind == "tt":
        if not TT:
            raise SystemExit("child tt needs FUT_KIND=tt")
        tt.main()
    else:
        cf.main()


def main():
    argv = sys.argv[1:]
    if argv and argv[0] == "child":
        return child(argv[1:])
    import argparse  # noqa: PLC0415
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("command", choices=("run", "export", "summary", "supervise"))
    parser.add_argument("--symbols", default=",".join(SYMBOLS))
    parser.add_argument("--bar-minutes", default=",".join(map(str, BARS)))
    parser.add_argument("--windows", default=",".join(WINDOWS))
    parser.add_argument("--kinds", default="cfd,tt")
    parser.add_argument("--families", default=None, help="restrict (pilot)")
    parser.add_argument("--parallel", type=int, default=3)
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args(argv)
    if args.command == "run":
        run(args)
    elif args.command == "export":
        export()
    elif args.command == "supervise":
        supervise(parallel=args.parallel)
    else:
        summary()


if __name__ == "__main__":
    main()
