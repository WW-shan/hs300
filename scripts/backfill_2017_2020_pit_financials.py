#!/usr/bin/env python3
"""Idempotently backfill 2017Q1-2020Q4 PIT financials while preserving 2021Q1+ rows.

Usage:
    uv run --project backend python scripts/backfill_2017_2020_pit_financials.py --data-dir <path>
"""
from __future__ import annotations

import argparse
import gc
import json
import logging
import os
import resource
import sys
import tempfile
import time
from datetime import date
from pathlib import Path
from typing import Any

# Bound Polars Rayon worker arenas so peak RSS stays well below 350 MiB on 1.6 GiB hosts.
os.environ.setdefault("POLARS_MAX_THREADS", "2")

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.plugins.akshare.provider import (  # noqa: E402
    _ANNOUNCEMENT_FIELDS,
    _FINANCIAL_REQUIRED_COLUMNS,
    AkShareProviderError,
    _akshare,
    _call_akshare,
    _canonical_financial_row,
    _debt_ratio_as_of,
    _DebtRatios,
    _financial_endpoint,
    _normalize_symbol,
    _record_balance_ratio,
    _records,
)
from app.services.fs_utils import atomic_write_parquet  # noqa: E402
from app.services.memory_budget import trim_native_heap  # noqa: E402

logger = logging.getLogger("backfill_2017_2020_pit_financials")

BACKFILL_PERIODS: tuple[date, ...] = tuple(
    date(year, month, day)
    for year in range(2017, 2021)
    for month, day in ((3, 31), (6, 30), (9, 30), (12, 31))
)
BACKFILL_PERIOD_STRINGS: frozenset[str] = frozenset(p.isoformat() for p in BACKFILL_PERIODS)
PRESERVE_START_PERIOD = "2021-03-31"

# Process balance_sheet first so metrics can reuse its debt_to_asset_ratio without re-fetching.
TABLE_ORDER: tuple[str, ...] = ("balance_sheet", "income", "cash_flow", "metrics")

R83_FILE_PREFIX: dict[str, str] = {
    "balance_sheet": "balance",
    "income": "income",
    "cash_flow": "cash",
    "metrics": "yjbb",
}

CANONICAL_SCHEMAS: dict[str, dict[str, pl.DataType]] = {
    "metrics": {
        "symbol": pl.String,
        "period_end": pl.String,
        "announce_date": pl.String,
        "eps_basic": pl.Float64,
        "revenue": pl.Float64,
        "revenue_yoy": pl.Float64,
        "revenue_qoq": pl.Float64,
        "net_income": pl.Float64,
        "net_income_yoy": pl.Float64,
        "net_income_qoq": pl.Float64,
        "bps": pl.Float64,
        "roe": pl.Float64,
        "operating_cash_per_share": pl.Float64,
        "gross_margin": pl.Float64,
        "net_margin": pl.Float64,
        "debt_to_asset_ratio": pl.Float64,
    },
    "income": {
        "symbol": pl.String,
        "period_end": pl.String,
        "announce_date": pl.String,
        "net_income": pl.Float64,
        "net_income_yoy": pl.Float64,
        "revenue": pl.Float64,
        "revenue_yoy": pl.Float64,
        "operating_costs": pl.Float64,
        "selling_expenses": pl.Float64,
        "management_expenses": pl.Float64,
        "financial_expenses": pl.Float64,
        "total_operating_costs": pl.Float64,
        "operating_profit": pl.Float64,
        "total_profit": pl.Float64,
    },
    "balance_sheet": {
        "symbol": pl.String,
        "period_end": pl.String,
        "announce_date": pl.String,
        "cash_and_equivalents": pl.Float64,
        "accounts_receivable": pl.Float64,
        "inventory": pl.Float64,
        "total_assets": pl.Float64,
        "accounts_payable": pl.Float64,
        "advance_receipts": pl.Float64,
        "total_liabilities": pl.Float64,
        "debt_to_asset_ratio": pl.Float64,
        "total_equity": pl.Float64,
    },
    "cash_flow": {
        "symbol": pl.String,
        "period_end": pl.String,
        "announce_date": pl.String,
        "net_cash_change": pl.Float64,
        "net_cash_change_yoy": pl.Float64,
        "net_operating_cash_flow": pl.Float64,
        "operating_cash_flow_ratio": pl.Float64,
        "net_investing_cash_flow": pl.Float64,
        "investing_cash_flow_ratio": pl.Float64,
        "net_financing_cash_flow": pl.Float64,
        "financing_cash_flow_ratio": pl.Float64,
    },
}

DEFAULT_CACHE_DIR = (
    Path("/tmp/hs300_pit_fin_2017_2020_cache")
    if os.name != "nt"
    else Path(tempfile.gettempdir()) / "hs300_pit_fin_2017_2020_cache"
)


def _peak_rss_mib() -> float:
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    if sys.platform == "darwin":
        return round(rss / (1024.0 * 1024.0), 2)
    return round(rss / 1024.0, 2)


def _current_rss_mib() -> float:
    try:
        import psutil

        return round(psutil.Process().memory_info().rss / (1024.0 * 1024.0), 2)
    except Exception:  # noqa: BLE001
        return _peak_rss_mib()


def _is_standard_ashare(symbol: str) -> bool:
    """Fallback A-share filter when instruments.parquet is absent in isolated test dirs."""
    code, _, exchange = symbol.partition(".")
    if exchange == "SH":
        return code.startswith(("60", "68"))
    if exchange == "SZ":
        return code.startswith(("00", "30"))
    if exchange == "BJ":
        return code.startswith("92")
    return False


def _resolve_allowed_symbols(data_dir: Path) -> set[str] | None:
    """Resolve A-share universe matching financial_sync without dropping delisted HS300 stocks."""
    allowed: set[str] = set()
    inst_path = data_dir / "instruments" / "instruments.parquet"
    has_instruments = False
    if inst_path.is_file():
        df = pl.read_parquet(inst_path, glob=False, columns=["symbol"])
        allowed.update(str(s) for s in df["symbol"].drop_nulls().to_list())
        has_instruments = True
        del df

    for table in TABLE_ORDER:
        part_path = data_dir / "financials" / table / "part.parquet"
        if part_path.is_file():
            df = pl.read_parquet(part_path, glob=False, columns=["symbol"])
            allowed.update(str(s) for s in df["symbol"].drop_nulls().to_list())
            del df

    trim_native_heap()
    if has_instruments:
        return allowed
    return allowed if allowed else None


def _symbol_accepted(symbol: str | None, allowed_symbols: set[str] | None, strict_set: bool) -> bool:
    if symbol is None:
        return False
    if allowed_symbols is None:
        return _is_standard_ashare(symbol)
    if symbol in allowed_symbols:
        return True
    if not strict_set:
        return _is_standard_ashare(symbol)
    return False


def _validate_raw_frame(frame: pl.DataFrame, table: str, period: date) -> None:
    if frame.is_empty():
        return
    columns = set(frame.columns)
    if "股票代码" not in columns:
        raise AkShareProviderError(f"AkShare {table} {period} 响应缺少股票代码字段")
    if not columns.intersection(_ANNOUNCEMENT_FIELDS):
        raise AkShareProviderError(f"AkShare {table} {period} 响应缺少公告日期字段")
    missing = _FINANCIAL_REQUIRED_COLUMNS[table] - columns
    if missing:
        raise AkShareProviderError(
            f"AkShare {table} {period} 响应缺少必要字段: {', '.join(sorted(missing))}"
        )


def _raw_to_polars(raw: Any, *, context: str) -> pl.DataFrame:
    if isinstance(raw, pl.DataFrame):
        return raw
    try:
        return pl.from_pandas(raw)
    except Exception:  # noqa: BLE001
        rows = _records(raw, context=context)
        return pl.DataFrame(rows, infer_schema_length=None) if rows else pl.DataFrame()


def _fetch_akshare_period_frame(
    table: str,
    period: date,
    *,
    max_retries: int = 4,
    base_backoff: float = 1.5,
) -> pl.DataFrame:
    period_key = period.strftime("%Y%m%d")
    ak = _akshare()
    endpoint = _financial_endpoint(ak, table)
    last_exc: Exception | None = None
    for attempt in range(1, max_retries + 1):
        try:
            raw = _call_akshare(endpoint, date=period_key)
            frame = _raw_to_polars(raw, context=f"{table} {period_key}")
            del raw
            if frame.is_empty():
                raise AkShareProviderError(f"AkShare {table} {period_key} 返回空表")
            _validate_raw_frame(frame, table, period)
            return frame
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            if attempt >= max_retries:
                break
            wait_s = base_backoff * (2 ** (attempt - 1))
            logger.warning(
                "AkShare %s %s attempt %d/%d failed (%s); retrying in %.1fs",
                table,
                period_key,
                attempt,
                max_retries,
                exc,
                wait_s,
            )
            time.sleep(wait_s)
    raise AkShareProviderError(
        f"AkShare {table} {period_key} 重试 {max_retries} 次后仍失败: {last_exc}"
    ) from last_exc


def _load_raw_period_frame(
    table: str,
    period: date,
    *,
    r83_dir: Path | None,
    cache_dir: Path | None,
    max_retries: int = 4,
) -> tuple[pl.DataFrame, str]:
    """Load raw Eastmoney period DataFrame from r83_financials, local cache, or AkShare."""
    period_key = period.strftime("%Y%m%d")
    prefix = R83_FILE_PREFIX[table]

    if r83_dir is not None:
        r83_file = r83_dir / f"{prefix}_{period_key}.parquet"
        if r83_file.is_file():
            frame = pl.read_parquet(r83_file, glob=False)
            _validate_raw_frame(frame, table, period)
            return frame, "r83_financials"

    if cache_dir is not None:
        cache_file = cache_dir / f"{prefix}_{period_key}.parquet"
        if cache_file.is_file():
            frame = pl.read_parquet(cache_file, glob=False)
            _validate_raw_frame(frame, table, period)
            return frame, "cache"

    frame = _fetch_akshare_period_frame(table, period, max_retries=max_retries)
    if cache_dir is not None:
        cache_dir.mkdir(parents=True, exist_ok=True)
        cache_file = cache_dir / f"{prefix}_{period_key}.parquet"
        atomic_write_parquet(frame, cache_file)
    return frame, "akshare"


def _normalize_period_frame(
    raw_frame: pl.DataFrame,
    table: str,
    period: date,
    *,
    allowed_symbols: set[str] | None,
    strict_symbol_set: bool,
    debt_ratio_lookup: _DebtRatios | None = None,
) -> tuple[pl.DataFrame, _DebtRatios]:
    """Normalize one period's raw DataFrame into canonical schema without bulk dict lists."""
    schema = CANONICAL_SCHEMAS[table]
    columns = list(schema.keys())
    col_lists: dict[str, list[Any]] = {col: [] for col in columns}
    extracted_debt_ratio: _DebtRatios = {}

    for raw_row in raw_frame.iter_rows(named=True):
        symbol = _normalize_symbol(raw_row.get("股票代码"))
        if not _symbol_accepted(symbol, allowed_symbols, strict_symbol_set):
            continue
        assert symbol is not None
        canonical = _canonical_financial_row(raw_row, table, symbol, period)
        if canonical.get("announce_date") is None:
            continue
        if table == "balance_sheet":
            _record_balance_ratio(extracted_debt_ratio, canonical)
        elif table == "metrics":
            canonical["debt_to_asset_ratio"] = _debt_ratio_as_of(debt_ratio_lookup or {}, canonical)
        for col in columns:
            col_lists[col].append(canonical.get(col))

    if not col_lists["symbol"]:
        return pl.DataFrame(schema=schema), extracted_debt_ratio

    keys = ["symbol", "period_end"]
    if table == "balance_sheet":
        keys.append("announce_date")
    df = (
        pl.DataFrame(col_lists, schema=schema)
        .unique(subset=keys, keep="last", maintain_order=True)
        .sort(["symbol", "period_end", "announce_date"], nulls_last=True, maintain_order=True)
    )
    del col_lists
    return df, extracted_debt_ratio


def _already_backfilled_periods(target_path: Path, min_rows_per_period: int = 500) -> bool:
    if not target_path.is_file():
        return False
    periods_col = pl.read_parquet(target_path, glob=False, columns=["period_end"])
    counts = (
        periods_col.filter(pl.col("period_end").is_in(BACKFILL_PERIOD_STRINGS))
        .group_by("period_end")
        .len()
    )
    del periods_col
    if counts.height < len(BACKFILL_PERIODS):
        return False
    return bool((counts["len"] >= min_rows_per_period).all())


def backfill_financials(
    data_dir: Path,
    *,
    r83_dir: Path | None = None,
    cache_dir: Path | None = DEFAULT_CACHE_DIR,
    force: bool = False,
    max_retries: int = 4,
    min_rows_per_period: int = 500,
) -> dict[str, Any]:
    """Backfill 2017Q1-2020Q4 into data_dir/financials/*/part.parquet cleanly."""
    data_dir = Path(data_dir).resolve()
    resolved_r83 = r83_dir.resolve() if r83_dir is not None else (data_dir / "research" / "r83_financials")
    if not resolved_r83.is_dir():
        resolved_r83 = None

    has_instruments = (data_dir / "instruments" / "instruments.parquet").is_file()
    allowed_symbols = _resolve_allowed_symbols(data_dir)

    debt_ratios_by_period: dict[str, _DebtRatios] = {}
    table_stats: dict[str, Any] = {}

    for table in TABLE_ORDER:
        target_path = data_dir / "financials" / table / "part.parquet"
        target_exists = target_path.is_file()
        target_schema = (
            dict(pl.read_parquet_schema(target_path))
            if target_exists
            else dict(CANONICAL_SCHEMAS[table])
        )
        target_columns = list(target_schema.keys())

        if not force and _already_backfilled_periods(
            target_path, min_rows_per_period=min_rows_per_period
        ):
            if table == "balance_sheet":
                # Use the same disclosure and calculation rules on a resumed import.
                columns = [
                    "period_end", "symbol", "announce_date", "debt_to_asset_ratio",
                    "total_assets", "total_liabilities",
                ]
                hist_bs = (
                    pl.scan_parquet(str(target_path))
                    .filter(pl.col("period_end").is_in(BACKFILL_PERIOD_STRINGS))
                    .select([name for name in columns if name in target_schema])
                    .collect()
                )
                for row in hist_bs.iter_rows(named=True):
                    lookup = debt_ratios_by_period.setdefault(str(row["period_end"]), {})
                    _record_balance_ratio(lookup, row)
                del hist_bs
            elif table == "metrics" and "debt_to_asset_ratio" in target_schema:
                # Older runs could cache a later ratio under an earlier announcement.
                columns = ["period_end", "symbol", "announce_date", "debt_to_asset_ratio"]
                prior = (
                    pl.scan_parquet(str(target_path))
                    .filter(
                        pl.col("period_end").is_in(BACKFILL_PERIOD_STRINGS)
                        & pl.col("debt_to_asset_ratio").is_not_null()
                    )
                    .select([name for name in columns if name in target_schema])
                    .collect()
                )
                for row in prior.iter_rows(named=True):
                    lookup = debt_ratios_by_period.get(str(row["period_end"]), {})
                    if row["debt_to_asset_ratio"] != _debt_ratio_as_of(lookup, row):
                        raise ValueError(
                            "Cannot verify cached metrics debt ratio against the balance "
                            "disclosed at that time. Review sources before rebuilding with --force."
                        )
                del prior
            p_df = pl.read_parquet(target_path, glob=False, columns=["period_end"])
            preserved_rows = p_df.filter(pl.col("period_end") >= PRESERVE_START_PERIOD).height
            hist_rows = p_df.filter(pl.col("period_end") < PRESERVE_START_PERIOD).height
            total_rows = p_df.height
            del p_df
            table_stats[table] = {
                "status": "already_backfilled_noop",
                "rows_2017_2020": hist_rows,
                "rows_2021_plus": preserved_rows,
                "total_rows": total_rows,
                "sources": {},
            }
            trim_native_heap()
            continue

        period_frames: list[pl.DataFrame] = []
        sources_used: dict[str, int] = {}

        for period in BACKFILL_PERIODS:
            period_iso = period.isoformat()
            raw_frame, source_name = _load_raw_period_frame(
                table,
                period,
                r83_dir=resolved_r83,
                cache_dir=cache_dir,
                max_retries=max_retries,
            )
            sources_used[source_name] = sources_used.get(source_name, 0) + 1
            period_df, extracted_ratios = _normalize_period_frame(
                raw_frame,
                table,
                period,
                allowed_symbols=allowed_symbols,
                strict_symbol_set=has_instruments,
                debt_ratio_lookup=debt_ratios_by_period.get(period_iso),
            )
            del raw_frame
            if table == "balance_sheet":
                debt_ratios_by_period[period_iso] = extracted_ratios
            for col, dtype in target_schema.items():
                if col not in period_df.columns:
                    period_df = period_df.with_columns(pl.lit(None, dtype=dtype).alias(col))
            period_df = period_df.select(target_columns).cast(target_schema)
            period_frames.append(period_df)

        # Each frame already deduplicates one distinct reporting period.
        backfill_df = pl.concat(period_frames, how="vertical")
        del period_frames
        gc.collect()

        if not backfill_df.is_empty():
            min_p = str(backfill_df["period_end"].min())
            max_p = str(backfill_df["period_end"].max())
            if min_p < "2017-03-31" or max_p > "2020-12-31":
                raise RuntimeError(f"{table} backfill period out of bounds: {min_p}..{max_p}")

        existing_preserved = (
            pl.read_parquet(target_path, glob=False).filter(pl.col("period_end") >= PRESERVE_START_PERIOD)
            if target_exists
            else pl.DataFrame(schema=target_schema)
        )

        combined = (
            pl.concat([backfill_df, existing_preserved], how="vertical")
            .sort(["symbol", "period_end", "announce_date"], nulls_last=True, maintain_order=True)
        )

        # Invariant verification before touching disk: 2021-03-31+ rows must be 100% identical.
        expected_preserved = existing_preserved.sort(
            ["symbol", "period_end", "announce_date"], nulls_last=True, maintain_order=True
        )
        actual_preserved = combined.filter(pl.col("period_end") >= PRESERVE_START_PERIOD)
        if dict(combined.schema) != target_schema:
            raise RuntimeError(f"{table} schema mismatch: {combined.schema} != {target_schema}")
        if not actual_preserved.equals(expected_preserved, null_equal=True):
            raise RuntimeError(f"{table} invariant violation: 2021-03-31+ rows were altered")

        backfill_rows = backfill_df.height
        backfill_symbols = int(backfill_df["symbol"].n_unique()) if backfill_rows else 0
        preserved_rows = actual_preserved.height
        total_rows = combined.height
        period_min = str(combined["period_end"].min()) if total_rows else None
        period_max = str(combined["period_end"].max()) if total_rows else None
        del backfill_df, existing_preserved, expected_preserved, actual_preserved

        target_path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_parquet(combined, target_path)
        del combined
        trim_native_heap()

        table_stats[table] = {
            "status": "updated",
            "rows_2017_2020": backfill_rows,
            "symbols_2017_2020": backfill_symbols,
            "rows_2021_plus": preserved_rows,
            "total_rows": total_rows,
            "period_min": period_min,
            "period_max": period_max,
            "preserved_2021_plus_exact": True,
            "sources": sources_used,
        }
        logger.info(
            "backfilled %s: 2017_2020=%d, 2021_plus=%d, total=%d, current_rss=%.1f MiB, peak_rss=%.1f MiB",
            table,
            backfill_rows,
            preserved_rows,
            total_rows,
            _current_rss_mib(),
            _peak_rss_mib(),
        )

    return {
        "data_dir": str(data_dir),
        "r83_dir": str(resolved_r83) if resolved_r83 is not None else None,
        "cache_dir": str(cache_dir) if cache_dir is not None else None,
        "current_rss_mib": _current_rss_mib(),
        "peak_rss_mib": _peak_rss_mib(),
        "tables": table_stats,
    }


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=ROOT / "data",
        help="Target data directory containing financials/*/part.parquet",
    )
    parser.add_argument(
        "--r83-dir",
        type=Path,
        default=None,
        help="Optional explicit path to r83_financials directory",
    )
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=DEFAULT_CACHE_DIR,
        help="Local cache directory for raw Eastmoney quarterly parquets",
    )
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="Disable raw Eastmoney parquet caching",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Rebuild 2017-2020 rows even if all 16 quarters are already present",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    args = _parse_args(argv)
    cache_dir = None if args.no_cache else args.cache_dir
    summary = backfill_financials(
        args.data_dir,
        r83_dir=args.r83_dir,
        cache_dir=cache_dir,
        force=args.force,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
