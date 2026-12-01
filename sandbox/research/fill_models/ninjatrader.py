"""NinjaTrader's fill path for CME micro index futures (MES, MNQ).

The broker's minute table IS the traded contract here: `es_1m` / `nq_1m` are
the CME continuum the rules decide on, so the "broker" table and the vendor
table are the same series (`futures_families` points `broker_minute_table` at
it). What stays from `fill_models.exness`:

    entry   the bar's open moved by the ratio the contract travelled over the
            feed lag plus the bridge queue (`price_by_bar_1m`, shared)
    exit    a market order one whole bar plus that lag after the bar the exit
            fired on (`exit_delay_seconds`, shared) -- the runtime holds no
            exchange-side stop, so a stop is acted on when its candle rolls

What changes is the spread. The futures tables carry no `spread` column, and
an ES / NQ micro quotes one tick wide through the session, so every entry
pays ONE TICK (0.25 index points) round trip, expressed in basis points of
that minute's close. `cfd_families.SLIPPAGE_BP` (0.2 bp) rides on top, and the
commission comes from the broker profile (`futures_families.COMMISSION_RT`).
"""
from __future__ import annotations

import numpy as np

from sandbox.research import cfd_families as ef
from sandbox.research.fill_models.exness import (  # noqa: F401
    BRIDGE_QUEUE_SECONDS,
    _writer,
    clock_offset,
    exit_delay_seconds,
)

#: Price increment of each contract, index points. MES and MNQ both tick 0.25.
TICK = {"es": 0.25, "nq": 0.25}

_CACHE = {"symbol": None, "stamps": None, "opens": None, "spreads": None}


def minute_table(symbol):
    return ef.broker_minute_table(symbol)


def has_minutes(symbol):
    return bool(_writer().table_files(minute_table(symbol)))


def _read_minutes(symbol):
    """`(stamps, open, spread_bp)` off the contract's own minute bars, from
    the spec's warm-up start (the maps only ever look inside the study)."""
    import pyarrow as pa
    import pyarrow.parquet as pq

    files = _writer().table_files(minute_table(symbol))
    if not files:
        return [], [], []
    spec = ef.INSTRUMENTS.get(symbol) or {}
    start = spec.get("warmup")
    floor = (int(np.datetime64(start, "s").astype("int64")) if start else None)
    tick = TICK[symbol]
    stamps, opens, spreads = [], [], []
    for path in files:
        block = pq.read_table(str(path), columns=["timestamp", "open", "close"])
        op = block.column("open").to_numpy()
        close = block.column("close").to_numpy()
        when = block.column("timestamp")
        if pa.types.is_string(when.type) or pa.types.is_large_string(when.type):
            when = when.cast(pa.timestamp("us", tz="UTC"))
        when = when.cast(pa.timestamp("us", tz="UTC")).cast(pa.int64())
        when = when.to_numpy(zero_copy_only=False) // 1_000_000
        good = (op > 0) & (close > 0)
        if floor is not None:
            good &= when >= floor
        stamps.append(when[good])
        opens.append(op[good])
        spreads.append(1e4 * tick / close[good])
    order = np.argsort(np.concatenate(stamps), kind="stable")
    return (np.concatenate(stamps)[order], np.concatenate(opens)[order],
            np.concatenate(spreads)[order])


def _minutes(symbol):
    if _CACHE["symbol"] != symbol:
        stamps, opens, spreads = _read_minutes(symbol)
        _CACHE.update(symbol=symbol, stamps=stamps, opens=opens, spreads=spreads)
    return _CACHE["stamps"], _CACHE["opens"], _CACHE["spreads"]


def release_minutes():
    _CACHE.update(symbol=None, stamps=None, opens=None, spreads=None)


def spread_by_bar_1m(symbol, bar_stamps):
    """`{bar_ts: spread_bp}`: one tick at the entry minute's close."""
    stamps, _opens, spreads = _minutes(symbol)
    if not len(stamps):
        return {}
    offset = clock_offset(symbol)
    out = {}
    for ts in bar_stamps:
        at = int(ts) - offset
        index = np.searchsorted(stamps, at, side="right") - 1
        if index < 0 or at - stamps[index] >= 60:
            continue
        out[int(ts)] = float(spreads[index])
    return out


def price_by_bar_1m(symbol, bar_opens, delay_seconds):
    """`{bar_ts: price}` -- the open moved by what the contract did over the
    delay. Same rule as `fill_models.exness.price_by_bar_1m`: both ends are
    the minute itself, never a stale one, never a look-ahead."""
    stamps, opens, _spreads = _minutes(symbol)
    if not len(stamps):
        return {}
    delay_seconds = int(round(delay_seconds))
    offset = clock_offset(symbol)
    out = {}
    for ts, open_price in bar_opens.items():
        if not open_price:
            continue
        at = int(ts) - offset
        anchor = np.searchsorted(stamps, at, side="right") - 1
        moved = np.searchsorted(stamps, at + delay_seconds, side="right") - 1
        if anchor < 0 or moved < 0:
            continue
        if at - stamps[anchor] >= 60 or at + delay_seconds - stamps[moved] >= 60:
            continue
        base = opens[anchor]
        if base <= 0:
            continue
        out[int(ts)] = float(open_price * opens[moved] / base)
    return out


def load_maps(path=None, source="bars"):
    raise SystemExit("no precomputed NinjaTrader fill maps")
