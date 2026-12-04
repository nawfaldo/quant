"""Memory-safe Parquet loader for Kalshi and Polymarket prediction market data.

Reads directly from `<repo>/data/parquet/kalshi/<SERIES>/<YYYY-MM>.parquet`
and `<repo>/data/parquet/polymarket/<SERIES>/{prices,trades}/<YYYY-MM>.parquet`.

Conventions:
  - Disarms WMI (`platform._wmi = None`) before importing pyarrow.
  - Timestamps are New York wall-clock encoded as fake-UTC text in Parquet,
    decoded via Arrow `timestamp("s", tz="UTC") -> int64` epoch seconds.
  - Streams month-by-month so 12M-row Polymarket trade months stay well within
    the 16 GB RAM budget.
  - Never touches CFD or Futures tables except via optional read-only
    `load_underlying()` through `new_sandbox.parquet_store`.
"""
from __future__ import annotations

import platform

platform._wmi = None

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from new_sandbox.pm_brokers import default_half_spread, series_category

#: Root of the prediction-market Parquet store. Override with `PM_DATA_DIR`
#: (the directory that contains `kalshi/` and `polymarket/`).
PARQUET_DIR = (Path(os.environ["PM_DATA_DIR"]) if os.environ.get("PM_DATA_DIR")
               else Path(__file__).resolve().parent.parent / "data" / "parquet")
KALSHI_DIR = PARQUET_DIR / "kalshi"
POLYMARKET_DIR = PARQUET_DIR / "polymarket"

#: Polymarket short-window up/down series: `<asset>-up-or-down-<N>m`. The raw
#: `end` column is the trading cutoff (~54 s AFTER the price window closes), so
#: by then the outcome is already known. The true decision deadline is
#: `start + N minutes`.
_PM_WINDOW_RE = re.compile(r"-(\d+)m$")


def polymarket_window_seconds(series: str) -> int | None:
    """Price-window length in seconds for Polymarket up/down series, else None."""
    m = _PM_WINDOW_RE.search(series.lower())
    if m and "up-or-down" in series.lower():
        return int(m.group(1)) * 60
    return None


def _polymarket_close_ts(series: str, start_ts: int, end_ts: int) -> int:
    """Effective close (last moment the outcome is still unknown) for a Polymarket market."""
    win = polymarket_window_seconds(series)
    if win is not None and start_ts > 0:
        window_end = start_ts + win
        return min(window_end, end_ts) if end_ts > 0 else window_end
    return end_ts


# --------------------------------------------------------------------------- #
# Normalized data structures
# --------------------------------------------------------------------------- #

@dataclass(slots=True)
class Market:
    """One binary prediction-market contract's time series (YES / outcome0 terms)."""
    venue: str
    series: str
    ticker: str
    event: str
    category: str
    close_ts: int
    start_ts: int | None
    outcome: int | None          # 1 = YES/outcome0 won, 0 = NO/outcome1 won, None = unresolved
    ts: np.ndarray               # int64 epoch seconds (NY fake-UTC), ascending
    mid: np.ndarray              # float64 in (0, 1)
    bid: np.ndarray              # float64 in (0, 1), NaN if unavailable
    ask: np.ndarray              # float64 in (0, 1), NaN if unavailable
    open: np.ndarray             # float64
    high: np.ndarray             # float64
    low: np.ndarray              # float64
    close: np.ndarray            # float64
    volume: np.ndarray           # float64, NaN if unavailable
    open_interest: np.ndarray    # float64, NaN if unavailable
    buy_volume: np.ndarray       # float64 (Polymarket trades), NaN otherwise
    sell_volume: np.ndarray      # float64 (Polymarket trades), NaN otherwise
    tte: np.ndarray              # float64 seconds to close_ts (close_ts - ts)
    meta: dict = field(default_factory=dict)

    def __len__(self) -> int:
        return int(len(self.ts))

    @property
    def spread(self) -> np.ndarray:
        return self.ask - self.bid


@dataclass(slots=True)
class Event:
    """A group of sibling markets sharing an event (e.g. weather/index strike ladder)."""
    venue: str
    series: str
    event_id: str
    close_ts: int
    markets: list[Market]


# --------------------------------------------------------------------------- #
# Discovery & coverage
# --------------------------------------------------------------------------- #

def venue_dir(venue: str) -> Path:
    v = venue.lower()
    if v == "kalshi":
        return KALSHI_DIR
    if v == "polymarket":
        return POLYMARKET_DIR
    raise ValueError(f"unknown venue {venue!r}; expected 'kalshi' or 'polymarket'")


def list_series(venue: str) -> list[str]:
    """All series directories present on disk for `venue`."""
    root = venue_dir(venue)
    if not root.is_dir():
        return []
    out = []
    for entry in sorted(root.iterdir()):
        if not entry.is_dir():
            continue
        if venue.lower() == "kalshi":
            if any(entry.glob("*.parquet")):
                out.append(entry.name)
        else:
            if any((entry / "prices").glob("*.parquet")) or any((entry / "trades").glob("*.parquet")):
                out.append(entry.name)
    return out


def series_files(venue: str, series: str, source: str = "prices") -> list[Path]:
    """Sorted monthly Parquet files for `(venue, series)`."""
    v = venue.lower()
    root = venue_dir(v) / series
    if v == "kalshi":
        return sorted(root.glob("*.parquet")) if root.is_dir() else []
    sub = root / ("trades" if source == "trades" else "prices")
    return sorted(sub.glob("*.parquet")) if sub.is_dir() else []


def _parse_ts_seconds(col: pa.Array | pa.ChunkedArray) -> np.ndarray:
    """ISO fake-UTC string column -> int64 epoch seconds (0 where null/empty)."""
    if len(col) == 0:
        return np.empty(0, dtype=np.int64)
    if pa.types.is_string(col.type) or pa.types.is_large_string(col.type):
        # Empty strings fail timestamp cast; replace "" with null first.
        # Strings carry `.000000Z`, so cast to microsecond resolution first.
        is_empty = pc.equal(col, "")
        cleaned = pc.if_else(is_empty, None, col)
        ts = pc.cast(cleaned, pa.timestamp("us", tz="UTC"))
        ints = pc.cast(ts, pa.int64())
        us = pc.fill_null(ints, 0).to_numpy(zero_copy_only=False).astype(np.int64, copy=False)
        return us // 1_000_000
    if pa.types.is_timestamp(col.type):
        ts = pc.cast(col, pa.timestamp("us", tz="UTC"))
        us = pc.fill_null(pc.cast(ts, pa.int64()), 0).to_numpy(zero_copy_only=False).astype(np.int64, copy=False)
        return us // 1_000_000
    return pc.fill_null(pc.cast(col, pa.int64()), 0).to_numpy(zero_copy_only=False).astype(np.int64, copy=False)


def _as_dictionary(col: pa.Array | pa.ChunkedArray) -> pa.DictionaryArray:
    """Single dictionary array for `col` (string or already dictionary-encoded)."""
    if isinstance(col, pa.ChunkedArray):
        if pa.types.is_dictionary(col.type):
            col = col.unify_dictionaries()
            if col.num_chunks == 0:
                return pa.array([], type=pa.string()).dictionary_encode()
            dictionary = col.chunk(0).dictionary
            indices = pa.concat_arrays([c.indices for c in col.chunks])
            return pa.DictionaryArray.from_arrays(indices, dictionary)
        col = col.combine_chunks()
    if pa.types.is_dictionary(col.type):
        return col
    return col.dictionary_encode()


def _dict_encode(col: pa.Array | pa.ChunkedArray) -> tuple[np.ndarray, list[str]]:
    """Dictionary-encode a string column in Arrow without materializing Python strings."""
    enc = _as_dictionary(col)
    codes = enc.indices.to_numpy(zero_copy_only=False).astype(np.int32, copy=False)
    return codes, enc.dictionary.to_pylist()


def _ts_column_seconds(col: pa.Array | pa.ChunkedArray) -> np.ndarray:
    """Like `_parse_ts_seconds`, but parses a dictionary column via its (small) dictionary."""
    if pa.types.is_dictionary(col.type):
        enc = _as_dictionary(col)
        values = _parse_ts_seconds(enc.dictionary)
        idx = pc.fill_null(enc.indices, 0).to_numpy(zero_copy_only=False)
        out = values[idx] if len(values) else np.zeros(len(idx), dtype=np.int64)
        nulls = ~enc.indices.is_valid().to_numpy(zero_copy_only=False)
        if nulls.any():
            out = out.copy()
            out[nulls] = 0
        return out
    return _parse_ts_seconds(col)


def _equals_mask(col: pa.Array | pa.ChunkedArray, value: str) -> np.ndarray:
    """Boolean numpy mask `col == value` for string or dictionary columns."""
    if pa.types.is_dictionary(col.type):
        enc = _as_dictionary(col)
        hits = np.flatnonzero(np.array(
            [v == value for v in enc.dictionary.to_pylist()], dtype=bool))
        idx = pc.fill_null(enc.indices, -1).to_numpy(zero_copy_only=False)
        return np.isin(idx, hits)
    return pc.fill_null(pc.equal(col, value), False).to_numpy(zero_copy_only=False).astype(bool)


#: Low-cardinality string columns read dictionary-encoded (a 12M-row trades
#: month repeats each question/market/start/end thousands of times).
_PM_DICT_COLS = ["event", "market", "question", "outcome0", "start", "end", "winner", "side0"]


def _date_to_epoch(text: str | int | None) -> int | None:
    if text is None:
        return None
    if isinstance(text, (int, float)):
        return int(text)
    s = str(text).strip().rstrip("Z")
    if len(s) == 7:        # YYYY-MM
        s += "-01T00:00:00"
    elif len(s) == 10:     # YYYY-MM-DD
        s += "T00:00:00"
    arr = pa.array([s + "Z"], type=pa.string())
    return int(_parse_ts_seconds(arr)[0])


def _month_in_range(path: Path, start: str | None, end: str | None) -> bool:
    """Fast filename-level filter on `YYYY-MM.parquet`."""
    ym = path.stem  # e.g. '2026-08'
    if len(ym) != 7 or ym[4] != "-":
        return True
    if start is not None and len(str(start)) >= 7:
        if ym < str(start)[:7]:
            return False
    if end is not None and len(str(end)) >= 7:
        if ym > str(end)[:7]:
            return False
    return True


def coverage(venue: str, series_list: list[str] | None = None, source: str = "prices") -> list[dict]:
    """Fast metadata + quote-validity summary per series."""
    v = venue.lower()
    targets = series_list if series_list else list_series(v)
    rows = []
    for s in targets:
        files = series_files(v, s, source=source)
        if not files:
            continue
        months = [f.stem for f in files]
        total_rows = 0
        valid_months = []
        null_months = []
        for f in files:
            pf = pq.ParquetFile(str(f))
            n = pf.metadata.num_rows
            total_rows += n
            if v == "kalshi":
                # Check if yes_bid_close or price_close has non-nulls from footer stats
                col_idx = pf.schema_arrow.get_field_index("yes_bid_close")
                px_idx = pf.schema_arrow.get_field_index("price_close")
                has_valid = False
                for rg in range(pf.metadata.num_row_groups):
                    rg_meta = pf.metadata.row_group(rg)
                    for idx in (col_idx, px_idx):
                        if idx >= 0:
                            st = rg_meta.column(idx).statistics
                            if st is not None and st.null_count < rg_meta.num_rows:
                                has_valid = True
                                break
                    if has_valid:
                        break
                if has_valid:
                    valid_months.append(f.stem)
                else:
                    null_months.append(f.stem)
            else:
                if n > 0:
                    valid_months.append(f.stem)
        rows.append({
            "venue": v,
            "series": s,
            "category": series_category(v, s),
            "files": len(files),
            "months": f"{months[0]}..{months[-1]}",
            "valid_months": f"{valid_months[0]}..{valid_months[-1]}" if valid_months else "none",
            "valid_count": len(valid_months),
            "null_quote_months": null_months,
            "total_rows": total_rows,
        })
    return rows


# --------------------------------------------------------------------------- #
# Kalshi loader
# --------------------------------------------------------------------------- #

_KALSHI_COLS = [
    "timestamp", "ticker", "event", "strike_type", "floor_strike", "cap_strike",
    "result", "close_time",
    "yes_bid_close", "yes_ask_close",
    "price_open", "price_high", "price_low", "price_close",
    "volume", "open_interest",
]


def _iter_kalshi_file(
    path: Path,
    series: str,
    start_ts: int | None,
    end_ts: int | None,
    min_bars: int,
    resolved_only: bool,
) -> Iterator[Market]:
    pf = pq.ParquetFile(str(path))
    avail = set(pf.schema_arrow.names)
    cols = [c for c in _KALSHI_COLS if c in avail]
    table = pf.read(columns=cols)
    if len(table) == 0:
        return

    # Filter out rows where bid, ask, and price_close are all null (e.g. 2026-10/11)
    bid_col = table["yes_bid_close"]
    ask_col = table["yes_ask_close"]
    px_col = table["price_close"]
    has_quote = pc.or_(
        pc.or_(pc.is_valid(bid_col), pc.is_valid(ask_col)),
        pc.is_valid(px_col),
    )
    if resolved_only and "result" in avail:
        has_res = pc.is_in(table["result"], value_set=pa.array(["yes", "no"]))
        mask = pc.and_(has_quote, has_res)
    else:
        mask = has_quote

    table = table.filter(mask)
    if len(table) == 0:
        return

    ts = _parse_ts_seconds(table["timestamp"])
    close_ts_arr = _parse_ts_seconds(table["close_time"])

    # Time range filter on close_time / timestamp
    if start_ts is not None or end_ts is not None:
        keep = np.ones(len(ts), dtype=bool)
        if start_ts is not None:
            keep &= close_ts_arr >= start_ts
        if end_ts is not None:
            keep &= close_ts_arr < end_ts
        if not np.any(keep):
            return
        idx = pa.array(np.flatnonzero(keep))
        table = table.take(idx)
        ts = ts[keep]
        close_ts_arr = close_ts_arr[keep]

    bid = table["yes_bid_close"].to_numpy(zero_copy_only=False).astype(np.float64, copy=False)
    ask = table["yes_ask_close"].to_numpy(zero_copy_only=False).astype(np.float64, copy=False)
    px_c = table["price_close"].to_numpy(zero_copy_only=False).astype(np.float64, copy=False)
    px_o = table["price_open"].to_numpy(zero_copy_only=False).astype(np.float64, copy=False)
    px_h = table["price_high"].to_numpy(zero_copy_only=False).astype(np.float64, copy=False)
    px_l = table["price_low"].to_numpy(zero_copy_only=False).astype(np.float64, copy=False)
    vol = table["volume"].to_numpy(zero_copy_only=False).astype(np.float64, copy=False)
    oi = table["open_interest"].to_numpy(zero_copy_only=False).astype(np.float64, copy=False)

    # Compute mid: prefer (bid+ask)/2 when both valid, else price_close, else bid/ask
    both = np.isfinite(bid) & np.isfinite(ask) & (bid >= 0.0) & (ask <= 1.0) & (ask >= bid)
    mid = np.where(both, 0.5 * (bid + ask), px_c)
    mid = np.where(np.isfinite(mid), mid, np.where(np.isfinite(bid), bid, ask))

    # Encode tickers as integer codes in Arrow (avoids materializing millions of Python strs)
    codes, uniq_tickers = _dict_encode(table["ticker"])

    # Sort by (ticker_code, ts) once
    order = np.lexsort((ts, codes))
    codes_s = codes[order]
    ts_s = ts[order]
    close_s = close_ts_arr[order]
    mid_s = mid[order]
    bid_s = bid[order]
    ask_s = ask[order]
    po_s = px_o[order]
    ph_s = px_h[order]
    pl_s = px_l[order]
    pc_s = px_c[order]
    vol_s = vol[order]
    oi_s = oi[order]

    # Slice boundaries per unique ticker
    changes = np.flatnonzero(np.diff(codes_s)) + 1
    starts = np.concatenate(([0], changes))
    ends = np.concatenate((changes, [len(codes_s)]))

    cat = series_category("kalshi", series)
    hs = default_half_spread("kalshi", series)

    # Extract scalar metadata once per ticker using the first row index in original table
    first_orig = order[starts]
    meta_sub = table.take(pa.array(first_orig))
    events_l = meta_sub["event"].to_pylist()
    results_l = meta_sub["result"].to_pylist()
    stypes_l = meta_sub["strike_type"].to_pylist() if "strike_type" in avail else [None] * len(starts)
    floors_l = meta_sub["floor_strike"].to_pylist() if "floor_strike" in avail else [None] * len(starts)
    caps_l = meta_sub["cap_strike"].to_pylist() if "cap_strike" in avail else [None] * len(starts)

    for k in range(len(starts)):
        a_i, b_i = int(starts[k]), int(ends[k])
        m_slice = mid_s[a_i:b_i]
        valid = np.isfinite(m_slice) & (m_slice > 0.0) & (m_slice < 1.0)
        c_ts_k = int(close_s[a_i])
        if c_ts_k > 0:
            # 1m candles are stamped at bar start; a bar starting at/after close
            # carries post-close (outcome-known) quotes.
            valid &= ts_s[a_i:b_i] < c_ts_k
        if int(valid.sum()) < min_bars:
            continue

        t_arr = ts_s[a_i:b_i][valid]
        m_arr = m_slice[valid]
        b_arr = bid_s[a_i:b_i][valid]
        a_arr = ask_s[a_i:b_i][valid]
        # Preserve real 0.00 / 1.00 empty-book quotes so the engine knows a side
        # is unfillable; only substitute default half-spread when bid/ask is NaN.
        b_arr = np.where(np.isfinite(b_arr) & (b_arr >= 0.0) & (b_arr <= 1.0),
                         b_arr, np.clip(m_arr - hs, 0.01, 0.99))
        a_arr = np.where(np.isfinite(a_arr) & (a_arr >= 0.0) & (a_arr <= 1.0),
                         a_arr, np.clip(m_arr + hs, 0.01, 0.99))

        c_arr = pc_s[a_i:b_i][valid]
        c_arr = np.where(np.isfinite(c_arr), c_arr, m_arr)
        o_arr = np.where(np.isfinite(po_s[a_i:b_i][valid]), po_s[a_i:b_i][valid], c_arr)
        h_arr = np.where(np.isfinite(ph_s[a_i:b_i][valid]), ph_s[a_i:b_i][valid], c_arr)
        l_arr = np.where(np.isfinite(pl_s[a_i:b_i][valid]), pl_s[a_i:b_i][valid], c_arr)
        v_arr = vol_s[a_i:b_i][valid]
        oi_arr = oi_s[a_i:b_i][valid]
        nans = np.full(len(t_arr), np.nan, dtype=np.float64)

        res = results_l[k]
        outcome = 1 if res == "yes" else (0 if res == "no" else None)
        if resolved_only and outcome is None:
            continue

        c_ts = int(close_s[a_i])
        if c_ts <= 0:
            c_ts = int(t_arr[-1]) + 60
        tte = (c_ts - t_arr).astype(np.float64)

        yield Market(
            venue="kalshi",
            series=series,
            ticker=uniq_tickers[int(codes_s[a_i])],
            event=events_l[k] or uniq_tickers[int(codes_s[a_i])],
            category=cat,
            close_ts=c_ts,
            start_ts=int(t_arr[0]),
            outcome=outcome,
            ts=t_arr,
            mid=m_arr,
            bid=b_arr,
            ask=a_arr,
            open=o_arr,
            high=h_arr,
            low=l_arr,
            close=c_arr,
            volume=v_arr,
            open_interest=oi_arr,
            buy_volume=nans,
            sell_volume=nans,
            tte=tte,
            meta={
                "strike_type": stypes_l[k],
                "floor_strike": floors_l[k],
                "cap_strike": caps_l[k],
                "result": res,
            },
        )


# --------------------------------------------------------------------------- #
# Polymarket loader (`prices` fast mode & `trades` microstructure mode)
# --------------------------------------------------------------------------- #

def _iter_polymarket_prices_file(
    path: Path,
    series: str,
    start_ts: int | None,
    end_ts: int | None,
    min_bars: int,
    resolved_only: bool,
) -> Iterator[Market]:
    names = set(pq.read_schema(str(path)).names)
    table = pq.read_table(str(path), read_dictionary=[c for c in _PM_DICT_COLS if c in names])
    if len(table) == 0:
        return

    mask = pc.is_valid(table["p0"])
    if resolved_only:
        mask = pc.and_(mask, pc.is_valid(table["winner"]))
    table = table.filter(mask)
    if len(table) == 0:
        return

    ts = _parse_ts_seconds(table["timestamp"])
    end_arr = _ts_column_seconds(table["end"])
    start_arr = _ts_column_seconds(table["start"])

    if start_ts is not None or end_ts is not None:
        keep = np.ones(len(ts), dtype=bool)
        if start_ts is not None:
            keep &= end_arr >= start_ts
        if end_ts is not None:
            keep &= end_arr < end_ts
        if not np.any(keep):
            return
        table = table.take(pa.array(np.flatnonzero(keep)))
        ts = ts[keep]
        end_arr = end_arr[keep]
        start_arr = start_arr[keep]

    p0 = table["p0"].to_numpy(zero_copy_only=False).astype(np.float64, copy=False)
    codes, uniq_markets = _dict_encode(table["market"])

    order = np.lexsort((ts, codes))
    codes_s = codes[order]
    ts_s = ts[order]
    p0_s = p0[order]
    end_s = end_arr[order]
    start_s = start_arr[order]

    changes = np.flatnonzero(np.diff(codes_s)) + 1
    starts = np.concatenate(([0], changes))
    ends = np.concatenate((changes, [len(codes_s)]))

    first_orig = order[starts]
    meta_sub = table.take(pa.array(first_orig))
    events_l = meta_sub["event"].to_pylist()
    questions_l = meta_sub["question"].to_pylist()
    out0_l = meta_sub["outcome0"].to_pylist()
    winners_l = meta_sub["winner"].to_pylist()

    cat = series_category("polymarket", series)
    hs = default_half_spread("polymarket", series)

    for k in range(len(starts)):
        a_i, b_i = int(starts[k]), int(ends[k])
        p_slice = p0_s[a_i:b_i]
        valid = np.isfinite(p_slice) & (p_slice > 0.0) & (p_slice < 1.0)
        if int(valid.sum()) < min_bars:
            continue

        w = winners_l[k]
        o0 = out0_l[k]
        outcome = (1 if w == o0 else 0) if (w is not None and o0 is not None) else None
        if resolved_only and outcome is None:
            continue

        t_arr = ts_s[a_i:b_i][valid]
        m_arr = p_slice[valid]

        c_ts = _polymarket_close_ts(series, int(start_s[a_i]), int(end_s[a_i]))
        if c_ts <= 0:
            c_ts = int(t_arr[-1]) + 60
        # Drop samples taken once the outcome is already determined.
        pre = t_arr < c_ts
        if int(pre.sum()) < min_bars:
            continue
        t_arr, m_arr = t_arr[pre], m_arr[pre]

        b_arr = np.clip(m_arr - hs, 0.001, 0.999)
        a_arr = np.clip(m_arr + hs, 0.001, 0.999)
        nans = np.full(len(t_arr), np.nan, dtype=np.float64)
        s_ts = int(start_s[a_i]) if int(start_s[a_i]) > 0 else int(t_arr[0])
        tte = (c_ts - t_arr).astype(np.float64)

        yield Market(
            venue="polymarket",
            series=series,
            ticker=uniq_markets[int(codes_s[a_i])],
            event=events_l[k] or uniq_markets[int(codes_s[a_i])],
            category=cat,
            close_ts=c_ts,
            start_ts=s_ts,
            outcome=outcome,
            ts=t_arr,
            mid=m_arr,
            bid=b_arr,
            ask=a_arr,
            open=m_arr,
            high=m_arr,
            low=m_arr,
            close=m_arr,
            volume=nans,
            open_interest=nans,
            buy_volume=nans,
            sell_volume=nans,
            tte=tte,
            meta={
                "question": questions_l[k],
                "outcome0": o0,
                "winner": w,
            },
        )


def _iter_polymarket_trades_file(
    path: Path,
    series: str,
    start_ts: int | None,
    end_ts: int | None,
    min_bars: int,
    resolved_only: bool,
    bar_seconds: int = 60,
) -> Iterator[Market]:
    """Aggregate Polymarket taker trades into 1m (or `bar_seconds`) bars with
    real buy/sell volume and trade-inferred bid/ask quotes."""
    cols = ["timestamp", "event", "market", "question", "outcome0",
            "start", "end", "winner", "p0", "side0", "size"]
    table = pq.read_table(str(path), columns=cols,
                          read_dictionary=[c for c in _PM_DICT_COLS if c in cols])
    if len(table) == 0:
        return

    mask = pc.and_(pc.is_valid(table["p0"]), pc.is_valid(table["size"]))
    if resolved_only:
        mask = pc.and_(mask, pc.is_valid(table["winner"]))
    table = table.filter(mask)
    if len(table) == 0:
        return

    ts = _parse_ts_seconds(table["timestamp"])
    table = table.drop_columns(["timestamp"])   # the raw ISO strings are the bulk of RAM
    end_arr = _ts_column_seconds(table["end"])
    start_arr = _ts_column_seconds(table["start"])

    if start_ts is not None or end_ts is not None:
        keep = np.ones(len(ts), dtype=bool)
        if start_ts is not None:
            keep &= end_arr >= start_ts
        if end_ts is not None:
            keep &= end_arr < end_ts
        if not np.any(keep):
            return
        table = table.take(pa.array(np.flatnonzero(keep)))
        ts = ts[keep]
        end_arr = end_arr[keep]
        start_arr = start_arr[keep]

    p0 = table["p0"].to_numpy(zero_copy_only=False).astype(np.float64, copy=False)
    sz = table["size"].to_numpy(zero_copy_only=False).astype(np.float64, copy=False)
    is_buy = _equals_mask(table["side0"], "BUY")

    codes, uniq_markets = _dict_encode(table["market"])

    order = np.lexsort((ts, codes))
    codes_s = codes[order]
    ts_s = ts[order]
    p0_s = p0[order]
    sz_s = sz[order]
    buy_s = is_buy[order]
    end_s = end_arr[order]
    start_s = start_arr[order]

    changes = np.flatnonzero(np.diff(codes_s)) + 1
    starts = np.concatenate(([0], changes))
    ends = np.concatenate((changes, [len(codes_s)]))

    first_orig = order[starts]
    meta_sub = table.take(pa.array(first_orig))
    events_l = meta_sub["event"].to_pylist()
    questions_l = meta_sub["question"].to_pylist()
    out0_l = meta_sub["outcome0"].to_pylist()
    winners_l = meta_sub["winner"].to_pylist()

    cat = series_category("polymarket", series)
    hs = default_half_spread("polymarket", series)

    for k in range(len(starts)):
        a_i, b_i = int(starts[k]), int(ends[k])
        w = winners_l[k]
        o0 = out0_l[k]
        outcome = (1 if w == o0 else 0) if (w is not None and o0 is not None) else None
        if resolved_only and outcome is None:
            continue

        t_m = ts_s[a_i:b_i]
        p_m = p0_s[a_i:b_i]
        s_m = sz_s[a_i:b_i]
        buy_m = buy_s[a_i:b_i]

        c_ts = _polymarket_close_ts(series, int(start_s[a_i]), int(end_s[a_i]))
        # Only prints made while the outcome was still unknown may form bars.
        valid = np.isfinite(p_m) & (p_m > 0.0) & (p_m < 1.0) & (s_m > 0.0)
        if c_ts > 0:
            valid &= t_m < c_ts
        if not np.any(valid):
            continue
        t_m, p_m, s_m, buy_m = t_m[valid], p_m[valid], s_m[valid], buy_m[valid]

        buckets = (t_m // bar_seconds) * bar_seconds
        b_chg = np.flatnonzero(np.diff(buckets)) + 1
        b_starts = np.concatenate(([0], b_chg))
        b_ends = np.concatenate((b_chg, [len(buckets)]))
        nb = len(b_starts)
        if nb < min_bars:
            continue

        t_arr = buckets[b_starts]
        o_arr = p_m[b_starts]
        c_arr = p_m[b_ends - 1]
        h_arr = np.maximum.reduceat(p_m, b_starts)
        l_arr = np.minimum.reduceat(p_m, b_starts)
        v_arr = np.add.reduceat(s_m, b_starts)
        bv_arr = np.add.reduceat(np.where(buy_m, s_m, 0.0), b_starts)
        sv_arr = v_arr - bv_arr

        # Volume-weighted ask (BUY taker prints) and bid (SELL taker prints) per bar
        b_notional = np.add.reduceat(np.where(buy_m, p_m * s_m, 0.0), b_starts)
        s_notional = np.add.reduceat(np.where(~buy_m, p_m * s_m, 0.0), b_starts)
        with np.errstate(divide="ignore", invalid="ignore"):
            ask_est = np.where(bv_arr > 0.0, b_notional / bv_arr, np.nan)
            bid_est = np.where(sv_arr > 0.0, s_notional / sv_arr, np.nan)

        both = np.isfinite(bid_est) & np.isfinite(ask_est) & (ask_est >= bid_est)
        mid_arr = np.where(both, 0.5 * (bid_est + ask_est), c_arr)
        b_arr = np.where(np.isfinite(bid_est), bid_est, np.clip(mid_arr - hs, 0.001, 0.999))
        a_arr = np.where(np.isfinite(ask_est), ask_est, np.clip(mid_arr + hs, 0.001, 0.999))
        # Ensure ask >= bid
        swapped = a_arr < b_arr
        if np.any(swapped):
            lo = np.minimum(b_arr[swapped], a_arr[swapped])
            hi = np.maximum(b_arr[swapped], a_arr[swapped])
            b_arr[swapped], a_arr[swapped] = lo, hi

        nans = np.full(nb, np.nan, dtype=np.float64)
        if c_ts <= 0:
            c_ts = int(t_arr[-1]) + bar_seconds
        s_ts = int(start_s[a_i]) if int(start_s[a_i]) > 0 else int(t_arr[0])
        tte = (c_ts - t_arr).astype(np.float64)

        yield Market(
            venue="polymarket",
            series=series,
            ticker=uniq_markets[int(codes_s[a_i])],
            event=events_l[k] or uniq_markets[int(codes_s[a_i])],
            category=cat,
            close_ts=c_ts,
            start_ts=s_ts,
            outcome=outcome,
            ts=t_arr,
            mid=mid_arr,
            bid=b_arr,
            ask=a_arr,
            open=o_arr,
            high=h_arr,
            low=l_arr,
            close=c_arr,
            volume=v_arr,
            open_interest=nans,
            buy_volume=bv_arr,
            sell_volume=sv_arr,
            tte=tte,
            meta={
                "question": questions_l[k],
                "outcome0": o0,
                "winner": w,
            },
        )


# --------------------------------------------------------------------------- #
# Public iterators
# --------------------------------------------------------------------------- #

def iter_markets(
    venue: str,
    series: str,
    start: str | int | None = None,
    end: str | int | None = None,
    source: str = "prices",
    min_bars: int = 2,
    resolved_only: bool = True,
    bar_seconds: int = 60,
) -> Iterator[Market]:
    """Stream normalized `Market` objects month-by-month for `(venue, series)`.

    `source` is ignored for Kalshi (always 1m candles); for Polymarket, use
    `"prices"` (fast 1m midpoints) or `"trades"` (minute-aggregated taker tape
    with volume and inferred bid/ask).
    """
    v = venue.lower()
    files = series_files(v, series, source=source)
    if not files:
        return
    start_s = str(start) if isinstance(start, str) else None
    end_s = str(end) if isinstance(end, str) else None
    start_ts = _date_to_epoch(start)
    end_ts = _date_to_epoch(end)

    for path in files:
        if not _month_in_range(path, start_s, end_s):
            continue
        if v == "kalshi":
            yield from _iter_kalshi_file(path, series, start_ts, end_ts, min_bars, resolved_only)
        elif source == "trades":
            yield from _iter_polymarket_trades_file(
                path, series, start_ts, end_ts, min_bars, resolved_only, bar_seconds=bar_seconds
            )
        else:
            yield from _iter_polymarket_prices_file(
                path, series, start_ts, end_ts, min_bars, resolved_only
            )


def iter_events(
    venue: str,
    series: str,
    start: str | int | None = None,
    end: str | int | None = None,
    source: str = "prices",
    min_bars: int = 2,
    resolved_only: bool = True,
    bar_seconds: int = 60,
) -> Iterator[Event]:
    """Stream `Event` objects (sibling markets grouped by `event` within each month)."""
    v = venue.lower()
    files = series_files(v, series, source=source)
    if not files:
        return
    start_s = str(start) if isinstance(start, str) else None
    end_s = str(end) if isinstance(end, str) else None
    start_ts = _date_to_epoch(start)
    end_ts = _date_to_epoch(end)

    for path in files:
        if not _month_in_range(path, start_s, end_s):
            continue
        if v == "kalshi":
            gen = _iter_kalshi_file(path, series, start_ts, end_ts, min_bars, resolved_only)
        elif source == "trades":
            gen = _iter_polymarket_trades_file(
                path, series, start_ts, end_ts, min_bars, resolved_only, bar_seconds=bar_seconds
            )
        else:
            gen = _iter_polymarket_prices_file(
                path, series, start_ts, end_ts, min_bars, resolved_only
            )

        grouped: dict[str, list[Market]] = {}
        for mkt in gen:
            grouped.setdefault(mkt.event, []).append(mkt)
        # Emit events in chronological close_ts order
        for ev_id, mkts in sorted(grouped.items(), key=lambda kv: max(m.close_ts for m in kv[1])):
            yield Event(
                venue=v,
                series=series,
                event_id=ev_id,
                close_ts=max(m.close_ts for m in mkts),
                markets=mkts,
            )


def load_underlying(table: str, start: str | int | None = None, end: str | int | None = None):
    """Read-only helper to load a spot/futures 1m table (e.g. `btc_1m`, `es_1m`)
    from `new_sandbox.parquet_store` for cross-market prediction strategies.

    Returns `(ts_sec, close)` numpy arrays.
    """
    from sandbox import parquet_store as store  # lives in `sandbox/`, not `new_sandbox/`

    stamps, chunk = store.scan(table, start=start, end=end, columns=["close"])
    if not len(stamps):
        return np.empty(0, dtype=np.int64), np.empty(0, dtype=np.float64)
    ts = (stamps // 1_000_000_000).astype(np.int64, copy=False)
    close = chunk.column("close").to_numpy(zero_copy_only=False).astype(np.float64, copy=False)
    return ts, close
