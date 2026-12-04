"""Prediction-market backtest engine & CLI (Kalshi and Polymarket).

Usage:
    py -m new_sandbox.pm_engine coverage [--venue kalshi|polymarket|all]
    py -m new_sandbox.pm_engine costs --venue kalshi [--series KXBTC15M]
    py -m new_sandbox.pm_engine families
    py -m new_sandbox.pm_engine backtest --venue kalshi --series KXBTC15M --strategy flb_fade
    py -m new_sandbox.pm_engine simplesplit --venue polymarket --series btc-up-or-down-5m --strategy flb_fade

Self-contained for prediction markets; leaves CFD (`engine.py`) and Futures
(`futures_engine.py`) completely untouched.
"""
from __future__ import annotations

import argparse
import heapq
import importlib
import itertools
import json
import math
import os
import pkgutil
import sys

if __name__ in ("__main__", "__mp_main__"):
    sys.modules.setdefault("new_sandbox.pm_engine", sys.modules[__name__])
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

import numpy as np

from new_sandbox import pm_brokers as pmb
from new_sandbox import pm_data as pmd


# --------------------------------------------------------------------------- #
# Strategy interface (import these in `pm_strategies/*.py`)
# --------------------------------------------------------------------------- #

@dataclass(slots=True)
class PMSignal:
    """One trade signal emitted by a prediction-market strategy.

    `bar` is the signal bar index (0-based into `market.ts`). The engine fills
    at `bar + fill_delay_bars` (default 1) to prevent lookahead.
    """
    bar: int
    side: int                          # +1 = buy YES / outcome0, -1 = buy NO / outcome1
    p_fair: float | None = None        # optional fair YES probability (for Kelly & Brier)
    exit_bar: int | None = None        # optional explicit exit bar index
    tp_prob: float | None = None       # optional YES-price take-profit level
    sl_prob: float | None = None       # optional YES-price stop-loss level
    tp_delta: float | None = None      # optional favorable prob move target (e.g. 0.10)
    sl_delta: float | None = None      # optional adverse prob move stop (e.g. 0.15)
    exit_tte: float | None = None      # optional exit when tte <= exit_tte (seconds)
    market_idx: int = 0                # for scope="event": index into event.markets
    tag: str = ""


@dataclass
class PMFamily:
    """Definition of a prediction-market strategy family.

    Drop a `.py` file into `new_sandbox/pm_strategies/` exposing `FAMILY = PMFamily(...)`
    and it is automatically discovered by `pm_engine`.
    """
    name: str
    generate: Callable[..., list[PMSignal]]
    group: str = "core"
    scope: str = "market"              # "market" or "event"
    defaults: dict[str, Any] = field(default_factory=dict)
    grid: dict[str, tuple[Any, ...]] = field(default_factory=dict)
    venues: tuple[str, ...] = ("kalshi", "polymarket")
    categories: tuple[str, ...] = ()   # empty = all categories
    description: str = ""


def discover_families(package_name: str | None = None) -> dict[str, PMFamily]:
    """Auto-discover every `PMFamily` in `new_sandbox.<package_name>`."""
    pkg_short = package_name or os.environ.get("PM_STRATEGIES") or "pm_strategies"
    full_pkg = pkg_short if "." in pkg_short else f"new_sandbox.{pkg_short}"
    pkg = importlib.import_module(full_pkg)

    found: dict[str, PMFamily] = {}
    if hasattr(pkg, "__path__"):
        for mod_info in sorted(pkgutil.iter_modules(pkg.__path__), key=lambda m: m.name):
            if mod_info.name.startswith("_"):
                continue
            mod = importlib.import_module(f"{full_pkg}.{mod_info.name}")
            fams = []
            if hasattr(mod, "FAMILY") and isinstance(mod.FAMILY, PMFamily):
                fams.append(mod.FAMILY)
            if hasattr(mod, "FAMILIES"):
                for f in mod.FAMILIES:
                    if isinstance(f, PMFamily):
                        fams.append(f)
            for f in fams:
                found[f.name] = f
    return found


# --------------------------------------------------------------------------- #
# Backtest configuration
# --------------------------------------------------------------------------- #

@dataclass
class BacktestConfig:
    balance: float = float(os.environ.get("PM_BALANCE") or 100.0)
    execution: str = "taker"           # "taker" or "maker"
    exit_execution: str | None = None  # defaults to `execution`
    sizing: str = "volume_vol"         # "volume_vol", "vol_target", "volume", "risk_frac", "fixed_contracts", "kelly"
    risk_fraction: float = 0.02
    target_vol: float = 0.03           # target per-trade equity std-dev (3% of equity)
    ref_volume: float = 100.0          # bar volume reference for `volume_vol` liquidity scaling
    volume_participation: float = 0.05 # fraction of bar volume for `volume` sizer
    vol_lookback_trades: int = 25      # rolling closed-trade window for realized vol targeting
    fixed_contracts: float = 10.0
    max_collateral_frac: float = 0.25
    kelly_fraction: float = 0.25
    max_volume_frac: float = 0.20      # cap contracts to <= 20% of bar volume (when known)
    require_volume: bool = True        # refuse to fill on 0-volume bars when volume is tracked
    fill_delay_bars: int = 1           # signal at bar i -> fills at bar i + fill_delay_bars
    maker_timeout_bars: int = 3        # bars a resting maker order waits to be touched
    slippage: float | None = None      # None = venue default
    extra_cost: float = 0.0            # extra per-leg cost in dollars (for cost sweep)
    fee_mult: float = 1.0              # 0.0 for gross-of-fee check, 1.0 = live schedule
    max_trades_per_market: int = 1     # prevent overlapping entries in the same contract
    source: str = "prices"             # Polymarket: "prices" or "trades"
    bar_seconds: int = 60              # Polymarket trades bar aggregation
    min_bars: int = 2
    min_spread_filter: float | None = None
    max_spread_filter: float | None = None  # skip entry if quoted spread > max_spread_filter


# --------------------------------------------------------------------------- #
# Single-signal resolution (price/exit determination before portfolio sizing)
# --------------------------------------------------------------------------- #

@dataclass(slots=True)
class _CandidateTrade:
    venue: str
    series: str
    ticker: str
    event: str
    side: int
    entry_ts: int
    exit_ts: int
    entry_mid: float
    entry_fill: float
    exit_mid: float
    exit_fill: float
    held_to_expiry: bool
    outcome: int | None
    bar_volume: float | None
    p_fair: float | None
    tag: str
    exit_reason: str


def _resolve_signal(
    mkt: pmd.Market,
    sig: PMSignal,
    cfg: BacktestConfig,
) -> _CandidateTrade | None:
    """Turn a `PMSignal` on `mkt` into a concrete entry/exit fill (zero lookahead)."""
    n = len(mkt.ts)
    if sig.side not in (1, -1) or sig.bar < 0 or sig.bar >= n:
        return None

    fill_idx = sig.bar + max(0, cfg.fill_delay_bars)
    if fill_idx >= n:
        return None
    if mkt.ts[fill_idx] >= mkt.close_ts:
        return None

    # Spread filter at signal/fill bar
    sp_now = float(mkt.ask[fill_idx] - mkt.bid[fill_idx])
    if cfg.max_spread_filter is not None and math.isfinite(sp_now) and sp_now > cfg.max_spread_filter:
        return None
    if cfg.min_spread_filter is not None and math.isfinite(sp_now) and sp_now < cfg.min_spread_filter:
        return None

    # Maker trade-through check: resting 1c limit at signal bar's bid (+1) or ask (-1)
    # Must trade STRICTLY THROUGH our limit (low < limit for +1, high > limit for -1)
    # to avoid phantom queue-priority fills.
    if cfg.execution == "maker":
        raw_lim = float(mkt.bid[sig.bar] if sig.side == 1 else mkt.ask[sig.bar])
        if not (0.01 <= raw_lim <= 0.99):
            return None
        limit_px = pmb.snap_cent(raw_lim, -sig.side)
        touched_idx = None
        end_scan = min(n, fill_idx + max(1, cfg.maker_timeout_bars))
        for j in range(fill_idx, end_scan):
            if mkt.ts[j] >= mkt.close_ts:
                break
            if sig.side == 1 and mkt.low[j] < limit_px - 1e-9:
                touched_idx = j
                break
            if sig.side == -1 and mkt.high[j] > limit_px + 1e-9:
                touched_idx = j
                break
        if touched_idx is None:
            return None
        fill_idx = touched_idx
        entry_mid = float(mkt.mid[fill_idx])
        entry_fill = (pmb.snap_cent_strict(limit_px + sig.side * cfg.extra_cost, sig.side)
                      if cfg.extra_cost > 0 else limit_px)
        if entry_fill is None:
            return None
    else:
        entry_mid = float(mkt.mid[fill_idx])
        entry_fill, _ = pmb.entry_fill_price(
            sig.side,
            entry_mid,
            float(mkt.bid[fill_idx]),
            float(mkt.ask[fill_idx]),
            mkt.venue,
            mkt.series,
            execution="taker",
            slippage=cfg.slippage,
            extra_cost=cfg.extra_cost,
        )
        if entry_fill is None:
            return None

    entry_ts = int(mkt.ts[fill_idx])
    bar_vol = float(mkt.volume[fill_idx]) if math.isfinite(mkt.volume[fill_idx]) else None
    if cfg.require_volume and bar_vol is not None and bar_vol <= 0.0:
        return None

    # Determine exit (early exit vs hold to expiry)
    exit_idx = None
    exit_reason = "expiry"
    has_early = any(x is not None for x in (
        sig.exit_bar, sig.tp_prob, sig.sl_prob, sig.tp_delta, sig.sl_delta, sig.exit_tte
    ))

    if has_early:
        tp_level = sig.tp_prob
        if tp_level is None and sig.tp_delta is not None:
            tp_level = entry_fill + sig.side * sig.tp_delta
        sl_level = sig.sl_prob
        if sl_level is None and sig.sl_delta is not None:
            sl_level = entry_fill - sig.side * sig.sl_delta

        for j in range(fill_idx + 1, n):
            if mkt.ts[j] >= mkt.close_ts:
                break
            if sig.exit_bar is not None and j >= sig.exit_bar:
                exit_idx, exit_reason = j, "signal_exit"
                break
            if sig.exit_tte is not None and mkt.tte[j] <= sig.exit_tte:
                exit_idx, exit_reason = j, "tte_exit"
                break
            px_check = float(mkt.bid[j] if sig.side == 1 else mkt.ask[j])
            if tp_level is not None:
                if (sig.side == 1 and px_check >= tp_level) or (sig.side == -1 and px_check <= tp_level):
                    exit_idx, exit_reason = j, "take_profit"
                    break
            if sl_level is not None:
                if (sig.side == 1 and px_check <= sl_level) or (sig.side == -1 and px_check >= sl_level):
                    exit_idx, exit_reason = j, "stop_loss"
                    break

    if exit_idx is not None:
        exit_ts = int(mkt.ts[exit_idx])
        exit_mid = float(mkt.mid[exit_idx])
        ex_mode = cfg.exit_execution or cfg.execution
        exit_fill, _ = pmb.exit_fill_price(
            sig.side,
            exit_mid,
            float(mkt.bid[exit_idx]),
            float(mkt.ask[exit_idx]),
            mkt.venue,
            mkt.series,
            execution=ex_mode,
            slippage=cfg.slippage,
            extra_cost=cfg.extra_cost,
        )
        if exit_fill is None:
            # Book empty on exit side -> forced to hold to settlement
            if mkt.outcome is None:
                return None
            exit_ts = int(mkt.close_ts)
            settle_px = float(mkt.outcome)
            exit_mid = settle_px
            exit_fill = settle_px
            held_to_expiry = True
            exit_reason = "expiry_empty_book"
        else:
            held_to_expiry = False
    else:
        if mkt.outcome is None:
            return None  # cannot settle unresolved contract at expiry
        exit_ts = int(mkt.close_ts)
        settle_px = float(mkt.outcome)  # 1.0 if YES won, 0.0 if NO won
        exit_mid = settle_px
        exit_fill = settle_px
        held_to_expiry = True

    return _CandidateTrade(
        venue=mkt.venue,
        series=mkt.series,
        ticker=mkt.ticker,
        event=mkt.event,
        side=sig.side,
        entry_ts=entry_ts,
        exit_ts=exit_ts,
        entry_mid=entry_mid,
        entry_fill=entry_fill,
        exit_mid=exit_mid,
        exit_fill=exit_fill,
        held_to_expiry=held_to_expiry,
        outcome=mkt.outcome,
        bar_volume=bar_vol,
        p_fair=sig.p_fair,
        tag=sig.tag,
        exit_reason=exit_reason,
    )


# --------------------------------------------------------------------------- #
# Portfolio collateral simulation & metrics
# --------------------------------------------------------------------------- #

def _simulate_portfolio(
    candidates: list[_CandidateTrade],
    cfg: BacktestConfig,
) -> tuple[list[dict], dict]:
    """Replay candidate trades chronologically with real cash & collateral locking."""
    # Sort chronologically by entry timestamp (stable tie-break by ticker)
    ordered = sorted(candidates, key=lambda c: (c.entry_ts, c.ticker))

    cash = float(cfg.balance)
    locked = 0.0
    # Min-heap of (exit_ts, seq, trade_record, cash_returned, locked_released)
    open_heap: list[tuple[int, int, dict, float, float]] = []
    trades: list[dict] = []
    skipped_cash = 0
    seq = 0

    peak_eq = cash
    max_dd = 0.0
    daily_pnl: dict[int, float] = {}
    recent_eq_rets: list[float] = []   # rolling per-trade equity returns for realized vol targeting

    def _release_up_to(ts: int):
        nonlocal cash, locked, peak_eq, max_dd
        while open_heap and open_heap[0][0] <= ts:
            ex_ts, _, rec, cash_back, col_rel = heapq.heappop(open_heap)
            prev_eq = cash + locked
            locked -= col_rel
            cash += cash_back
            eq = cash + locked
            if prev_eq > 0.0:
                recent_eq_rets.append(rec["net_usd"] / prev_eq)
                if len(recent_eq_rets) > max(5, cfg.vol_lookback_trades):
                    del recent_eq_rets[0]
            if eq > peak_eq:
                peak_eq = eq
            if peak_eq > 0.0:
                dd = (peak_eq - eq) / peak_eq * 100.0
                if dd > max_dd:
                    max_dd = dd
            day = ex_ts // 86_400
            daily_pnl[day] = daily_pnl.get(day, 0.0) + rec["net_usd"]
            trades.append(rec)

    for c in ordered:
        _release_up_to(c.entry_ts)
        equity = cash + locked
        if len(recent_eq_rets) >= 8 and cfg.target_vol > 0.0:
            realized_std = float(np.std(recent_eq_rets, ddof=1))
            vol_ratio = realized_std / cfg.target_vol if realized_std > 1e-9 else 1.0
        else:
            vol_ratio = 1.0
        contracts = pmb.size_contracts(
            venue=c.venue,
            series=c.series,
            side=c.side,
            yes_fill=c.entry_fill,
            equity=equity,
            available_cash=cash,
            execution=cfg.execution,
            sizing=cfg.sizing,
            risk_fraction=cfg.risk_fraction,
            target_vol=cfg.target_vol,
            ref_volume=cfg.ref_volume,
            volume_participation=cfg.volume_participation,
            realized_vol_ratio=vol_ratio,
            fixed_contracts=cfg.fixed_contracts,
            max_collateral_frac=cfg.max_collateral_frac,
            p_fair=c.p_fair,
            kelly_fraction=cfg.kelly_fraction,
            bar_volume=c.bar_volume,
            max_volume_frac=cfg.max_volume_frac,
            fee_mult=cfg.fee_mult,
        )
        if contracts <= 0.0:
            skipped_cash += 1
            continue

        settled = pmb.settle_pm_trade(
            venue=c.venue,
            series=c.series,
            side=c.side,
            contracts=contracts,
            entry_mid=c.entry_mid,
            entry_fill=c.entry_fill,
            exit_mid=c.exit_mid,
            exit_fill=c.exit_fill,
            held_to_expiry=c.held_to_expiry,
            execution=cfg.execution,
            exit_execution=cfg.exit_execution,
            fee_mult=cfg.fee_mult,
        )

        # Deduct collateral + entry fee now; return collateral + entry_fee + net_usd at exit
        cash_out = settled["cash_risked_usd"]
        col = settled["collateral_usd"]
        cash -= cash_out
        locked += col
        cash_back = cash_out + settled["net_usd"]

        rec = {
            "venue": c.venue,
            "series": c.series,
            "ticker": c.ticker,
            "event": c.event,
            "side": c.side,
            "entry_ts": c.entry_ts,
            "exit_ts": c.exit_ts,
            "hold_min": round((c.exit_ts - c.entry_ts) / 60.0, 2),
            "entry_mid": round(c.entry_mid, 5),
            "entry_fill": round(c.entry_fill, 5),
            "exit_mid": round(c.exit_mid, 5),
            "exit_fill": round(c.exit_fill, 5),
            "outcome": c.outcome,
            "p_fair": c.p_fair,
            "exit_reason": c.exit_reason,
            "tag": c.tag,
            **settled,
        }
        seq += 1
        heapq.heappush(open_heap, (c.exit_ts, seq, rec, cash_back, col))

    # Release all remaining open positions
    _release_up_to(10**18)

    summary = summarize_trades(trades, cfg.balance, max_dd, daily_pnl, skipped_cash)
    return trades, summary


def summarize_trades(
    trades: list[dict],
    initial_balance: float,
    max_dd_pct: float = 0.0,
    daily_pnl: dict[int, float] | None = None,
    skipped_cash: int = 0,
) -> dict:
    """Compute portfolio & statistical edge metrics matching `new_sandbox` rigor."""
    n = len(trades)
    if n == 0:
        return {
            "trades": 0,
            "wins": 0,
            "win_rate": 0.0,
            "net_usd": 0.0,
            "gross_mid_usd": 0.0,
            "fees_usd": 0.0,
            "spread_slip_usd": 0.0,
            "return_pct": 0.0,
            "final_balance": round(initial_balance, 2),
            "max_dd_pct": 0.0,
            "profit_factor": 0.0,
            "avg_roi": 0.0,
            "t_stat": 0.0,
            "sharpe": 0.0,
            "avg_entry_price": 0.0,
            "avg_entry_cents": 0.0,
            "avg_contracts": 0.0,
            "avg_hold_min": 0.0,
            "held_to_expiry_pct": 0.0,
            "brier_score": None,
            "skipped_cash": skipped_cash,
            "monthly": {},
        }

    nets = np.array([t["net_usd"] for t in trades], dtype=np.float64)
    rois = np.array([t["roi"] for t in trades], dtype=np.float64)
    gross_mid = float(sum(t["gross_mid_usd"] for t in trades))
    fees = float(sum(t["total_fee_usd"] for t in trades))
    sp_slip = float(sum(t["spread_slip_usd"] for t in trades))
    net_usd = float(nets.sum())
    wins = int((nets > 0.0).sum())
    pos_sum = float(nets[nets > 0.0].sum())
    neg_sum = float(-nets[nets < 0.0].sum())
    pf = (pos_sum / neg_sum) if neg_sum > 0.0 else (99.99 if pos_sum > 0.0 else 0.0)

    avg_roi = float(rois.mean())
    std_roi = float(rois.std(ddof=1)) if n > 1 else 0.0
    t_stat = (avg_roi / (std_roi / math.sqrt(n))) if std_roi > 1e-12 else 0.0

    # Daily annualized Sharpe (365 days since PM markets trade 7 days/week)
    sharpe = 0.0
    if daily_pnl and len(daily_pnl) > 1:
        dp = np.array(list(daily_pnl.values()), dtype=np.float64)
        ds = float(dp.std(ddof=1))
        if ds > 1e-12:
            sharpe = float(dp.mean() / ds * math.sqrt(365.0))

    # Brier score when strategy supplies p_fair on resolved contracts
    briers = [
        (t["p_fair"] - float(t["outcome"])) ** 2
        for t in trades
        if t["p_fair"] is not None and t["outcome"] is not None
    ]
    brier = round(float(np.mean(briers)), 5) if briers else None

    # Monthly P&L breakdown
    monthly: dict[str, dict] = {}
    for t in trades:
        ym = datetime.fromtimestamp(t["exit_ts"], tz=timezone.utc).strftime("%Y-%m")
        m = monthly.setdefault(ym, {"trades": 0, "wins": 0, "net_usd": 0.0})
        m["trades"] += 1
        if t["net_usd"] > 0.0:
            m["wins"] += 1
        m["net_usd"] += t["net_usd"]
    for m in monthly.values():
        m["net_usd"] = round(m["net_usd"], 2)

    avg_entry = float(np.mean([
        t["entry_fill"] if t["side"] == 1 else (1.0 - t["entry_fill"]) for t in trades
    ]))
    avg_hold = float(np.mean([t["hold_min"] for t in trades]))
    hte_pct = 100.0 * sum(1 for t in trades if t["held_to_expiry"]) / n

    return {
        "trades": n,
        "wins": wins,
        "win_rate": round(100.0 * wins / n, 2),
        "net_usd": round(net_usd, 2),
        "gross_mid_usd": round(gross_mid, 2),
        "fees_usd": round(fees, 2),
        "spread_slip_usd": round(sp_slip, 2),
        "return_pct": round(100.0 * net_usd / initial_balance, 2) if initial_balance > 0 else 0.0,
        "final_balance": round(initial_balance + net_usd, 2),
        "max_dd_pct": round(max_dd_pct, 2),
        "profit_factor": round(min(pf, 99.99), 3),
        "avg_roi": round(100.0 * avg_roi, 3),
        "t_stat": round(t_stat, 3),
        "sharpe": round(sharpe, 3),
        "avg_entry_price": round(avg_entry, 4),
        "avg_entry_cents": round(avg_entry * 100.0, 1),
        "avg_contracts": round(float(np.mean([t["contracts"] for t in trades])), 2),
        "avg_hold_min": round(avg_hold, 2),
        "held_to_expiry_pct": round(hte_pct, 1),
        "brier_score": brier,
        "skipped_cash": skipped_cash,
        "monthly": monthly,
    }


# --------------------------------------------------------------------------- #
# Backtest runner & simple-split evaluation
# --------------------------------------------------------------------------- #

def collect_candidates(
    family: PMFamily,
    venue: str,
    series: str,
    params: dict[str, Any] | None = None,
    cfg: BacktestConfig | None = None,
    start: str | None = None,
    end: str | None = None,
) -> tuple[list[_CandidateTrade], int]:
    """Stream markets/events for `(venue, series)` and collect resolved candidate trades."""
    cfg = cfg or BacktestConfig()
    merged = {**family.defaults, **(params or {})}
    candidates: list[_CandidateTrade] = []
    units_seen = 0

    if family.scope == "event":
        for ev in pmd.iter_events(
            venue, series, start=start, end=end,
            source=cfg.source, min_bars=cfg.min_bars,
            resolved_only=True, bar_seconds=cfg.bar_seconds,
        ):
            units_seen += 1
            sigs = family.generate(ev, merged) or []
            per_mkt_count: dict[int, int] = {}
            for sig in sigs:
                mi = sig.market_idx
                if mi < 0 or mi >= len(ev.markets):
                    continue
                if per_mkt_count.get(mi, 0) >= cfg.max_trades_per_market:
                    continue
                cand = _resolve_signal(ev.markets[mi], sig, cfg)
                if cand is not None:
                    candidates.append(cand)
                    per_mkt_count[mi] = per_mkt_count.get(mi, 0) + 1
    else:
        for mkt in pmd.iter_markets(
            venue, series, start=start, end=end,
            source=cfg.source, min_bars=cfg.min_bars,
            resolved_only=True, bar_seconds=cfg.bar_seconds,
        ):
            units_seen += 1
            sigs = family.generate(mkt, merged) or []
            taken = 0
            for sig in sigs:
                if taken >= cfg.max_trades_per_market:
                    break
                cand = _resolve_signal(mkt, sig, cfg)
                if cand is not None:
                    candidates.append(cand)
                    taken += 1

    return candidates, units_seen


def run_backtest(
    family: PMFamily,
    venue: str,
    series: str,
    params: dict[str, Any] | None = None,
    cfg: BacktestConfig | None = None,
    start: str | None = None,
    end: str | None = None,
    cost_sweep: bool = False,
) -> dict:
    """Run a full prediction-market backtest on `(venue, series)`."""
    cfg = cfg or BacktestConfig()
    merged = {**family.defaults, **(params or {})}
    candidates, units_seen = collect_candidates(
        family, venue, series, params=merged, cfg=cfg, start=start, end=end
    )
    trades, summary = _simulate_portfolio(candidates, cfg)

    result = {
        "venue": venue,
        "series": series,
        "category": pmb.series_category(venue, series),
        "strategy": family.name,
        "scope": family.scope,
        "params": merged,
        "execution": cfg.execution,
        "source": cfg.source if venue == "polymarket" else "candles_1m",
        "start": start,
        "end": end,
        "units_seen": units_seen,
        "summary": summary,
    }

    if cost_sweep:
        sweep = []
        for extra_cents in (0.0, 0.5, 1.0, 2.0, 3.0):
            s_cfg = BacktestConfig(**{**cfg.__dict__, "extra_cost": extra_cents / 100.0})
            s_cands = [
                _CandidateTrade(
                    venue=c.venue, series=c.series, ticker=c.ticker, event=c.event,
                    side=c.side, entry_ts=c.entry_ts, exit_ts=c.exit_ts,
                    entry_mid=c.entry_mid,
                    entry_fill=(pmb.snap_cent(c.entry_fill + c.side * (extra_cents / 100.0), c.side)
                                if extra_cents > 0 else c.entry_fill),
                    exit_mid=c.exit_mid,
                    exit_fill=(c.exit_fill if c.held_to_expiry or extra_cents == 0
                               else pmb.snap_cent(c.exit_fill - c.side * (extra_cents / 100.0), -c.side)),
                    held_to_expiry=c.held_to_expiry, outcome=c.outcome,
                    bar_volume=c.bar_volume, p_fair=c.p_fair, tag=c.tag,
                    exit_reason=c.exit_reason,
                )
                for c in candidates
            ]
            _, s_sum = _simulate_portfolio(s_cands, s_cfg)
            sweep.append({
                "extra_cents": extra_cents,
                "trades": s_sum["trades"],
                "net_usd": s_sum["net_usd"],
                "t_stat": s_sum["t_stat"],
                "profit_factor": s_sum["profit_factor"],
            })
        result["cost_sweep"] = sweep

    return result


def _expand_grid(family: PMFamily) -> list[dict[str, Any]]:
    if not family.grid:
        return [dict(family.defaults)]
    keys = list(family.grid.keys())
    combos = []
    for vals in itertools.product(*(family.grid[k] for k in keys)):
        p = dict(family.defaults)
        p.update(zip(keys, vals))
        combos.append(p)
    return combos


def _auto_split_date(venue: str, series: str, source: str = "prices") -> str | None:
    """Pick a chronological ~60/40 month split across valid months for `(venue, series)`."""
    cov = pmd.coverage(venue, [series], source=source)
    if not cov:
        return None
    files = pmd.series_files(venue, series, source=source)
    nulls = set(cov[0]["null_quote_months"])
    valid = [f.stem for f in files if f.stem not in nulls]
    if len(valid) < 2:
        return None
    idx = max(1, int(len(valid) * 0.6))
    return f"{valid[idx]}-01"


def _eval_units(
    family: PMFamily,
    units: list,
    params: dict[str, Any],
    cfg: BacktestConfig,
) -> dict:
    """Evaluate `family` on preloaded IS `units` without re-reading Parquet."""
    merged = {**family.defaults, **params}
    candidates: list[_CandidateTrade] = []
    if family.scope == "event":
        for ev in units:
            sigs = family.generate(ev, merged) or []
            per_mkt_count: dict[int, int] = {}
            for sig in sigs:
                mi = sig.market_idx
                if mi < 0 or mi >= len(ev.markets):
                    continue
                if per_mkt_count.get(mi, 0) >= cfg.max_trades_per_market:
                    continue
                cand = _resolve_signal(ev.markets[mi], sig, cfg)
                if cand is not None:
                    candidates.append(cand)
                    per_mkt_count[mi] = per_mkt_count.get(mi, 0) + 1
    else:
        for mkt in units:
            sigs = family.generate(mkt, merged) or []
            taken = 0
            for sig in sigs:
                if taken >= cfg.max_trades_per_market:
                    break
                cand = _resolve_signal(mkt, sig, cfg)
                if cand is not None:
                    candidates.append(cand)
                    taken += 1
    _, summary = _simulate_portfolio(candidates, cfg)
    return summary


def run_simplesplit(
    family: PMFamily,
    venue: str,
    series: str,
    cfg: BacktestConfig | None = None,
    split_date: str | None = None,
    min_is_trades: int = 20,
) -> dict:
    """In-sample grid selection + untouched out-of-sample evaluation."""
    cfg = cfg or BacktestConfig()
    split = split_date or _auto_split_date(venue, series, source=cfg.source)
    if not split:
        raise SystemExit(f"not enough valid months for simple split on {venue}/{series}")

    grid = _expand_grid(family)

    # Load IS units once so grid search does not re-read Parquet N times
    if family.scope == "event":
        is_units = list(pmd.iter_events(
            venue, series, end=split, source=cfg.source,
            min_bars=cfg.min_bars, resolved_only=True, bar_seconds=cfg.bar_seconds,
        ))
    else:
        is_units = list(pmd.iter_markets(
            venue, series, end=split, source=cfg.source,
            min_bars=cfg.min_bars, resolved_only=True, bar_seconds=cfg.bar_seconds,
        ))

    best_params = None
    best_is_sum = None
    best_score = -1e9

    for params in grid:
        s = _eval_units(family, is_units, params, cfg)
        score = s["t_stat"] if s["trades"] >= min_is_trades else -1e6 + s["trades"]
        if score > best_score:
            best_score = score
            best_params = params
            best_is_sum = s

    # Release IS memory before streaming OOS
    del is_units

    res_oos = run_backtest(
        family, venue, series, params=best_params, cfg=cfg, start=split, cost_sweep=True
    )
    return {
        "venue": venue,
        "series": series,
        "strategy": family.name,
        "split_date": split,
        "grid_size": len(grid),
        "best_params": best_params,
        "in_sample": best_is_sum or {},
        "out_of_sample": res_oos["summary"],
        "oos_cost_sweep": res_oos.get("cost_sweep", []),
    }


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def default_workers(frac: float = 0.75) -> int:
    """Default worker count: 75% of logical CPUs (at least 1)."""
    env_w = os.environ.get("PM_WORKERS")
    if env_w:
        return max(1, int(env_w))
    cpus = os.cpu_count() or 4
    return max(1, int(cpus * frac))


def _batch_worker(job: tuple) -> dict:
    venue, series, split_date, source, execution, sname, cfg_dict, min_is = job
    fams = discover_families()
    cfg = BacktestConfig(**{**cfg_dict, "execution": execution, "source": source})
    res = run_simplesplit(fams[sname], venue, series, cfg=cfg, split_date=split_date, min_is_trades=min_is)
    res["execution"] = execution
    res["source"] = source
    return res


def run_batch_simplesplit(
    jobs: list[tuple[str, str, str | None, str, str, str]],
    cfg: BacktestConfig | None = None,
    min_is_trades: int = 15,
    workers: int | None = None,
) -> list[dict]:
    """Run multiple `(venue, series, split_date, source, execution, strategy)`
    simplesplits in parallel using `workers` processes (default 75% CPU cores).
    """
    from concurrent.futures import ProcessPoolExecutor  # noqa: PLC0415

    cfg = cfg or BacktestConfig()
    w = max(1, int(workers)) if workers is not None else default_workers(0.75)
    payloads = [
        (v, s, sp, src, ex, st, dict(cfg.__dict__), min_is_trades)
        for (v, s, sp, src, ex, st) in jobs
    ]
    if w == 1 or len(payloads) <= 1:
        return [_batch_worker(p) for p in payloads]
    with ProcessPoolExecutor(max_workers=w) as pool:
        return list(pool.map(_batch_worker, payloads))


def _print_coverage(venue: str, series_arg: str | None, source: str):
    venues = ["kalshi", "polymarket"] if venue == "all" else [venue]
    series_list = [s.strip() for s in series_arg.split(",") if s.strip()] if series_arg else None
    for v in venues:
        rows = pmd.coverage(v, series_list=series_list, source=source)
        print(f"\n=== {v.upper()} ({len(rows)} series) ===")
        print(f"{'SERIES':28s} {'CAT':13s} {'FILES':>5s} {'MONTHS':17s} {'VALID':17s} {'ROWS':>10s}  NOTES")
        for r in rows:
            note = f"null-quotes: {','.join(r['null_quote_months'])}" if r["null_quote_months"] else ""
            print(
                f"{r['series']:28s} {r['category']:13s} {r['files']:5d} "
                f"{r['months']:17s} {r['valid_months']:17s} {r['total_rows']:10d}  {note}"
            )


def _print_costs(venue: str, series: str | None, contracts: float):
    v = venue.lower()
    s = series or ("KXBTC15M" if v == "kalshi" else "btc-up-or-down-5m")
    print(f"\n=== {v.upper()} COST TABLE ({s}, cat={pmb.series_category(v, s)}, C={contracts:g}) ===")
    print(pmb.VENUES[v]["cost_model"])
    print(f"\n{'PRICE':>6s} {'TAKER_$':>8s} {'TAKER_c':>8s} {'MAKER_$':>8s} {'MAKER_c':>8s} {'1/2SP_c':>8s} {'SLIP_c':>7s} {'TOT_IN_c':>9s}")
    for r in pmb.cost_table(v, s, contracts):
        print(
            f"{r['price']:6.2f} {r['taker_fee_usd']:8.3f} {r['taker_fee_cents']:8.3f} "
            f"{r['maker_fee_usd']:8.3f} {r['maker_fee_cents']:8.3f} "
            f"{r['half_spread_cents']:8.3f} {r['slippage_cents']:7.3f} {r['total_entry_taker_cents']:9.3f}"
        )


def _print_summary(label: str, s: dict):
    print(
        f"[{label}] trades={s['trades']} wins={s['wins']} wr={s['win_rate']:.1f}% "
        f"net=${s['net_usd']:+.2f} (gross=${s['gross_mid_usd']:+.2f} fees=${s['fees_usd']:.2f} sp+slip=${s['spread_slip_usd']:.2f}) "
        f"ret={s['return_pct']:+.2f}% dd={s['max_dd_pct']:.2f}% pf={s['profit_factor']:.2f} "
        f"t={s['t_stat']:+.2f} sharpe={s['sharpe']:+.2f} avg_px={s['avg_entry_price']:.3f} hte={s['held_to_expiry_pct']:.0f}%"
    )


def _parse_params(raw: str | None) -> dict[str, Any] | None:
    """Parse `--params` as either JSON or PowerShell-friendly `k=v,k2=v2`."""
    if not raw:
        return None
    text = raw.strip()
    if text.startswith("{"):
        return json.loads(text)
    out: dict[str, Any] = {}
    for item in text.split(","):
        item = item.strip()
        if not item:
            continue
        k, v = item.split("=", 1)
        k, v = k.strip(), v.strip()
        if v.lower() in ("none", "null"):
            out[k] = None
        elif v.lower() == "true":
            out[k] = True
        elif v.lower() == "false":
            out[k] = False
        else:
            try:
                out[k] = int(v)
            except ValueError:
                try:
                    out[k] = float(v)
                except ValueError:
                    out[k] = v
    return out


def main(argv: list[str] | None = None):
    parser = argparse.ArgumentParser(prog="pm_engine", description="Prediction market backtest engine (Kalshi & Polymarket)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_cov = sub.add_parser("coverage", help="Show available Kalshi/Polymarket data coverage")
    p_cov.add_argument("--venue", default="all", choices=["kalshi", "polymarket", "all"])
    p_cov.add_argument("--series", default=None, help="Comma-separated series filter")
    p_cov.add_argument("--source", default="prices", choices=["prices", "trades"])

    p_cost = sub.add_parser("costs", help="Print venue fee/spread cost table")
    p_cost.add_argument("--venue", required=True, choices=["kalshi", "polymarket"])
    p_cost.add_argument("--series", default=None)
    p_cost.add_argument("--contracts", type=float, default=100.0)

    sub.add_parser("families", help="List discovered strategies in pm_strategies")

    def _add_run_args(p):
        p.add_argument("--venue", required=True, choices=["kalshi", "polymarket"])
        p.add_argument("--series", required=True, help="Series name (e.g. KXBTC15M, btc-up-or-down-5m)")
        p.add_argument("--strategy", required=True, help="Strategy name from `families`")
        p.add_argument("--params", default=None, help="JSON dict of strategy parameter overrides")
        p.add_argument("--execution", default="taker", choices=["taker", "maker"])
        p.add_argument("--source", default="prices", choices=["prices", "trades"])
        p.add_argument("--balance", type=float, default=100.0)
        p.add_argument("--sizing", default="volume_vol",
                       choices=["volume_vol", "vol_target", "volume", "risk_frac", "fixed_contracts", "kelly"])
        p.add_argument("--risk", type=float, default=0.02)
        p.add_argument("--target-vol", type=float, default=0.03, help="Per-trade target equity std-dev (default 0.03)")
        p.add_argument("--ref-volume", type=float, default=100.0, help="Reference bar volume for volume_vol sizer")
        p.add_argument("--vol-part", type=float, default=0.05, help="Participation rate for pure volume sizer")
        p.add_argument("--contracts", type=float, default=10.0)
        p.add_argument("--fill-delay", type=int, default=1)
        p.add_argument("--max-spread", type=float, default=None, help="Max quoted spread in dollars (e.g. 0.05)")
        p.add_argument("--fee-mult", type=float, default=1.0)
        p.add_argument("--json", action="store_true", dest="as_json")

    p_bt = sub.add_parser("backtest", help="Run a single backtest")
    _add_run_args(p_bt)
    p_bt.add_argument("--start", default=None, help="Start date YYYY-MM or YYYY-MM-DD")
    p_bt.add_argument("--end", default=None, help="End date YYYY-MM or YYYY-MM-DD")
    p_bt.add_argument("--cost-sweep", action="store_true")

    p_ss = sub.add_parser("simplesplit", help="In-sample grid search + out-of-sample evaluation")
    _add_run_args(p_ss)
    p_ss.add_argument("--split-date", default=None, help="OOS start YYYY-MM-DD (default auto 60/40)")
    p_ss.add_argument("--min-is-trades", type=int, default=20)

    args = parser.parse_args(argv)

    if args.cmd == "coverage":
        _print_coverage(args.venue, args.series, args.source)
        return
    if args.cmd == "costs":
        _print_costs(args.venue, args.series, args.contracts)
        return
    if args.cmd == "families":
        fams = discover_families()
        print(f"\n=== PM STRATEGIES ({len(fams)}) ===")
        for name, fam in sorted(fams.items()):
            print(f"  {name:20s} scope={fam.scope:6s} group={fam.group:12s} {fam.description}")
        return

    fams = discover_families()
    if args.strategy not in fams:
        raise SystemExit(f"unknown strategy {args.strategy!r}; available: {sorted(fams)}")
    fam = fams[args.strategy]

    cfg = BacktestConfig(
        balance=args.balance,
        execution=args.execution,
        sizing=args.sizing,
        risk_fraction=args.risk,
        target_vol=args.target_vol,
        ref_volume=args.ref_volume,
        volume_participation=args.vol_part,
        fixed_contracts=args.contracts,
        fill_delay_bars=args.fill_delay,
        max_spread_filter=args.max_spread,
        fee_mult=args.fee_mult,
        source=args.source,
    )

    if args.cmd == "backtest":
        params = _parse_params(args.params)
        res = run_backtest(
            fam, args.venue, args.series, params=params, cfg=cfg,
            start=args.start, end=args.end, cost_sweep=args.cost_sweep,
        )
        if args.as_json:
            print(json.dumps(res, indent=2))
            return
        print(f"\n=== {args.venue.upper()} / {args.series} / {fam.name} ({cfg.execution}) ===")
        print(f"params={res['params']}  units={res['units_seen']}")
        _print_summary("ALL", res["summary"])
        if res.get("cost_sweep"):
            print("cost sweep:")
            for row in res["cost_sweep"]:
                print(f"  +{row['extra_cents']:.1f}c: trades={row['trades']} net=${row['net_usd']:+.2f} t={row['t_stat']:+.2f} pf={row['profit_factor']:.2f}")
        return

    if args.cmd == "simplesplit":
        res = run_simplesplit(
            fam, args.venue, args.series, cfg=cfg,
            split_date=args.split_date, min_is_trades=args.min_is_trades,
        )
        if args.as_json:
            print(json.dumps(res, indent=2))
            return
        print(f"\n=== SIMPLESPLIT {args.venue.upper()} / {args.series} / {fam.name} (split={res['split_date']}, grid={res['grid_size']}) ===")
        print(f"best_params={res['best_params']}")
        _print_summary("IS ", res["in_sample"])
        _print_summary("OOS", res["out_of_sample"])
        if res.get("oos_cost_sweep"):
            print("OOS cost sweep:")
            for row in res["oos_cost_sweep"]:
                print(f"  +{row['extra_cents']:.1f}c: trades={row['trades']} net=${row['net_usd']:+.2f} t={row['t_stat']:+.2f} pf={row['profit_factor']:.2f}")


if __name__ == "__main__":
    main()
