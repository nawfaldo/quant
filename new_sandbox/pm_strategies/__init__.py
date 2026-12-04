"""Prediction-market strategies package (Kalshi & Polymarket).

How to add a new strategy:
  1. Drop a `.py` file in `new_sandbox/pm_strategies/` (or another package and
     set `PM_STRATEGIES=<package>`).
  2. Define `FAMILY = PMFamily(name=..., generate=..., defaults=..., grid=...)`
     (or `FAMILIES = [...]` for multiple families in one file).
     - `scope="market"`: `generate(market, params) -> list[PMSignal]`
     - `scope="event"`:  `generate(event, params) -> list[PMSignal]` (set `market_idx`)
  3. Run it immediately (auto-discovered, no need to edit `__init__.py`):
       py -m new_sandbox.pm_engine families
       py -m new_sandbox.pm_engine backtest --venue kalshi --series KXBTC15M --strategy <name>
       py -m new_sandbox.pm_engine simplesplit --venue polymarket --series btc-up-or-down-5m --strategy <name>
"""
from new_sandbox.pm_engine import PMFamily, PMSignal, discover_families

__all__ = ["PMFamily", "PMSignal", "discover_families"]
