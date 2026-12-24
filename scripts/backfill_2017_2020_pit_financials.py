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
import shutil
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

from app.data_quality.report_dates import report_day
from app.factor_research.locking import FileLock
from app.market_time import cn_today
from app.plugins.akshare.provider import (
    _ANNOUNCEMENT_FIELDS,
    _FINANCIAL_REQUIRED_COLUMNS,
    AkShareProviderError,
    DebtRatioLookup,
    _akshare,
    _call_akshare,
    _canonical_financial_row,
    _disclosed_debt_ratio,
    _financial_endpoint,
    _normalize_symbol,
    _records,
    _remember_debt_ratio,
)
from app.repository import replace_with_retry
from app.services.financial_sync import financial_file_version, financial_task
from app.services.fs_utils import atomic_write_parquet
from app.services.memory_budget import trim_native_heap

logger = logging.getLogger("backfill_2017_2020_pit_financials")

BACKFILL_PERIODS: tuple[date, ...] = tuple(
    date(year, month, day)
    for year in range(2017, 2021)
    for month, day in ((3, 31), (6, 30), (9, 30), (12, 31))
)
PRESERVE_START_PERIOD = date(2021, 3, 31)
REPORT_KEYS = ("symbol", "period_end", "announce_date")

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
    if sys.platform == "win32":
        import psutil

        return round(psutil.Process().memory_info().peak_wset / (1024.0 * 1024.0), 2)
    import resource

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
            # 只对可识别主键的旧表补列，避免新建全空的规范列遮住原报告期或公告日。
            schema = pl.read_parquet_schema(part_path)
            missing = [key for key in REPORT_KEYS if key not in schema]
            if missing:
                raise ValueError(f"{table} 原表缺少版本字段 {', '.join(missing)}，请先确认历史日期格式")
            for key, dtype in schema.items():
                if CANONICAL_SCHEMAS[table].get(key) == pl.Float64 and dtype != pl.Null and not dtype.is_numeric():
                    raise ValueError(f"{table} 原表 {key} 不是数值列，已保留原文件")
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
        raise AkShareProviderError(f"AkShare {table} {period} 返回空表")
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
    debt_ratio_lookup: DebtRatioLookup | None = None,
) -> pl.DataFrame:
    """Normalize one period's raw DataFrame into canonical schema without bulk dict lists."""
    schema = CANONICAL_SCHEMAS[table]
    columns = list(schema.keys())
    col_lists: dict[str, list[Any]] = {col: [] for col in columns}
    today = cn_today().isoformat()

    for raw_row in raw_frame.iter_rows(named=True):
        symbol = _normalize_symbol(raw_row.get("股票代码"))
        if not _symbol_accepted(symbol, allowed_symbols, strict_symbol_set):
            continue
        assert symbol is not None
        canonical = _canonical_financial_row(raw_row, table, symbol, period)
        if not canonical["announce_date"] or not period.isoformat() < canonical["announce_date"] <= today:
            continue
        if table == "metrics":
            canonical["debt_to_asset_ratio"] = _disclosed_debt_ratio(
                (debt_ratio_lookup or {}).get(symbol), canonical["announce_date"],
            )
        for col in columns:
            col_lists[col].append(canonical.get(col))

    if not col_lists["symbol"]:
        return pl.DataFrame(schema=schema)

    df = (
        pl.DataFrame(col_lists, schema=schema)
        .unique(maintain_order=True)
        .sort(["symbol", "period_end", "announce_date"], nulls_last=True, maintain_order=True)
    )
    del col_lists
    return df


def _debt_ratios_by_period(history: pl.DataFrame) -> dict[str, DebtRatioLookup]:
    """Match metrics against all retained balance announcements, including prior vintages."""
    lookup: dict[str, DebtRatioLookup] = {}
    history = history.with_columns(report_day(c).cast(pl.String).alias(c) for c in REPORT_KEYS[1:])
    for row in history.iter_rows(named=True):
        _remember_debt_ratio(lookup.setdefault(row["period_end"], {}), row)
    return lookup


def _backfill_window() -> pl.Expr:
    return report_day("period_end").is_in(BACKFILL_PERIODS).fill_null(False)


def _unique_history(history: pl.DataFrame, table: str) -> pl.DataFrame:
    """Compare calendar dates, but keep original date encodings and unparseable legacy values."""
    dates = history.select(report_day(c).alias(c) for c in REPORT_KEYS[1:])
    keys = dates.with_columns(history["symbol"])
    if not keys.is_duplicated().any():
        return history
    comparable = history.with_columns(
        pl.coalesce(dates[c].cast(pl.String), pl.col(c).cast(pl.String)).alias(c) for c in dates.columns
    )
    first = comparable.select(pl.struct(pl.all()).is_first_distinct()).to_series()
    distinct = keys.filter(first).drop_nulls()
    if distinct.is_duplicated().any():
        raise RuntimeError(f"{table} 同一公告版本存在冲突，已保留原文件")
    return history.filter(first)


def _has_report_values(table: str, columns: list[str]) -> pl.Expr:
    # 全空的更正公告仍须保留以撤回旧值，但不用于计算覆盖。负债率来自另一张表。
    values = [c for c in columns if c in CANONICAL_SCHEMAS.get(table, columns) and c not in REPORT_KEYS
              and not (table == "metrics" and c == "debt_to_asset_ratio")]
    if not values:
        return pl.lit(False)
    return pl.any_horizontal(pl.col(c).cast(pl.Float64, strict=False).is_finite() for c in values)


def _already_backfilled_periods(target_path: Path, min_rows_per_period: int = 500) -> bool:
    if not target_path.is_file():
        return False
    table = target_path.parent.name
    schema = pl.read_parquet_schema(target_path)
    if not set(REPORT_KEYS) <= set(schema):
        return False
    history = pl.scan_parquet(target_path, glob=False).filter(_backfill_window()).collect()
    history = _unique_history(history, table)
    counts = (
        history.with_columns(report_day(c).alias(c) for c in REPORT_KEYS[1:])
        .filter(
            (pl.col("announce_date") > pl.col("period_end"))
            & (pl.col("announce_date") <= cn_today())
            & pl.col("symbol").cast(pl.String).str.contains(r"^[0-9]{6}\.(SH|SZ|BJ)$")
            & _has_report_values(table, history.columns)
        )
        .group_by("period_end")
        .agg(pl.col("symbol").n_unique().alias("len"))
    )
    return counts.height == len(BACKFILL_PERIODS) and bool((counts["len"] >= min_rows_per_period).all())


def _align_columns(frame: pl.DataFrame, schema: dict[str, pl.DataType]) -> pl.DataFrame:
    return frame.select(
        pl.col(c) if c in frame.columns else pl.lit(None, dtype=dtype).alias(c)
        for c, dtype in schema.items()
    )


def _convert_period(frame: pl.DataFrame, schema: dict[str, pl.DataType], table: str, period: str) -> pl.DataFrame:
    """Append to older integer/date layouts only if the incoming values round-trip."""
    frame = _align_columns(frame, schema)
    if dict(frame.schema) == schema:
        return frame
    converted = frame.with_columns(
        (pl.col(c).str.replace_all("-", "") if schema[c].is_integer() else report_day(c)).alias(c)
        for c in REPORT_KEYS[1:] if schema[c] != pl.String
    ).cast(schema)
    restored = converted.with_columns(report_day(c).cast(pl.String).alias(c) for c in REPORT_KEYS[1:])
    if not restored.cast(frame.schema).equals(frame):
        raise RuntimeError(f"{table} {period} 写入原表会损失精度，已保留原文件")
    return converted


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
    if min_rows_per_period < 1:
        raise ValueError("每季度至少需要一个有效标的")
    root = data_dir / "financials"
    if root.is_symlink() or any((root / t).is_symlink() or (root / t / "part.parquet").is_symlink() for t in TABLE_ORDER):
        raise ValueError("财务回填目标不能是符号链接")
    root.mkdir(parents=True, exist_ok=True)
    targets = {t: root / t / "part.parquet" for t in TABLE_ORDER}
    with financial_task(data_dir), tempfile.TemporaryDirectory(dir=root, prefix=".backfill-") as temp:
        versions = {t: financial_file_version(path) for t, path in targets.items()}
        stage = Path(temp)
        summary = _prepare_tables(
            data_dir, stage, r83_dir, cache_dir, force, max_retries, min_rows_per_period,
        )
        updates = {t: p for t, p in targets.items() if (stage / t).exists()}
        if updates:
            with FileLock(root / ".write.lock"):
                if any(financial_file_version(p) != versions[t] for t, p in targets.items()):
                    raise RuntimeError("准备回填期间财务表发生变更，请重试")
                _publish_tables(stage, updates)
    return summary


def _publish_tables(stage: Path, targets: dict[str, Path]) -> None:
    # 同盘准备恢复点。单文件替换始终原子，后续替换失败时按相反顺序恢复。
    backups: dict[Path, Path | None] = {}
    published: list[Path] = []
    try:
        for path in targets.values():
            path.parent.mkdir(parents=True, exist_ok=True)
            backup = None
            if path.exists():
                backup = path.with_name(f"{stage.name}.previous")
                try:
                    os.link(path, backup)
                except OSError:
                    shutil.copy2(path, backup)
            backups[path] = backup
        for table, path in targets.items():
            replace_with_retry(stage / table, path)
            published.append(path)
    except BaseException:
        failures = []
        for path in reversed(published):
            backup = backups.pop(path)
            try:
                if backup is None:
                    path.unlink(missing_ok=True)
                else:
                    replace_with_retry(backup, path)
            except OSError:
                failures.append(str(backup or path))
        if failures:
            raise RuntimeError(f"回填回滚失败，请检查保留的文件 {failures}") from None
        raise
    finally:
        for backup in backups.values():
            if backup is not None:
                backup.unlink(missing_ok=True)


def _prepare_tables(
    data_dir: Path, stage: Path, r83_dir: Path | None, cache_dir: Path | None,
    force: bool, max_retries: int, min_rows_per_period: int,
) -> dict[str, Any]:
    resolved_r83 = r83_dir.resolve() if r83_dir is not None else (data_dir / "research" / "r83_financials")
    if not resolved_r83.is_dir():
        resolved_r83 = None

    has_instruments = (data_dir / "instruments" / "instruments.parquet").is_file()
    allowed_symbols = _resolve_allowed_symbols(data_dir)

    debt_ratios_by_period: dict[str, DebtRatioLookup] = {}
    table_stats: dict[str, Any] = {}

    for table in TABLE_ORDER:
        target_path = data_dir / "financials" / table / "part.parquet"
        target_exists = target_path.is_file()
        existing_schema = dict(pl.read_parquet_schema(target_path)) if target_exists else {}
        # 兼容早期只有部分字段的表。新字段在老行留空，原有扩展列和数值精度不变。
        target_schema = existing_schema.copy()
        for name, dtype in CANONICAL_SCHEMAS[table].items():
            if name not in target_schema or target_schema[name] == pl.Null:
                target_schema[name] = dtype

        if not force and _already_backfilled_periods(
            target_path, min_rows_per_period=min_rows_per_period
        ):
            if table == "balance_sheet":
                optional = ("debt_to_asset_ratio", "total_assets", "total_liabilities")
                hist_bs = (
                    pl.scan_parquet(target_path, glob=False)
                    .filter(_backfill_window())
                    .select("period_end", "symbol", "announce_date", *[c for c in optional if c in existing_schema])
                    .collect()
                )
                debt_ratios_by_period = _debt_ratios_by_period(hist_bs)
                del hist_bs
            elif table == "metrics" and "debt_to_asset_ratio" in existing_schema:
                cached = (
                    pl.scan_parquet(target_path, glob=False)
                    .filter(_backfill_window() & pl.col("debt_to_asset_ratio").is_not_null())
                    .select(
                        "symbol",
                        report_day("period_end").cast(pl.String).alias("period_end"),
                        report_day("announce_date").cast(pl.String).alias("announce_date"),
                        pl.col("debt_to_asset_ratio").cast(pl.Float64, strict=False).alias("_ratio"),
                        pl.col("debt_to_asset_ratio").cast(pl.Float64, strict=False)
                        .is_null()
                        .alias("_invalid_ratio"),
                    )
                    .collect()
                )
                for row in cached.iter_rows(named=True):
                    disclosed = _disclosed_debt_ratio(
                        debt_ratios_by_period.get(row["period_end"], {}).get(row["symbol"]),
                        row["announce_date"],
                    )
                    if row["_invalid_ratio"] or row["_ratio"] != disclosed:
                        raise RuntimeError(
                            f"metrics 缓存中的负债率无法与当时已披露的资产负债表核验: "
                            f"{row['symbol']} {row['period_end']} {row['announce_date']}，"
                            f"cached={row['_ratio']} disclosed={disclosed}。"
                            "请先复核来源，再显式使用 --force 重建"
                        )
                del cached
            p_df = pl.read_parquet(target_path, glob=False, columns=["period_end"])
            preserved_rows = p_df.filter(report_day("period_end") >= PRESERVE_START_PERIOD).height
            hist_rows = p_df.filter(_backfill_window()).height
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
            period_df = _normalize_period_frame(
                raw_frame,
                table,
                period,
                allowed_symbols=allowed_symbols,
                strict_symbol_set=has_instruments,
                debt_ratio_lookup=debt_ratios_by_period.get(period_iso),
            )
            del raw_frame
            coverage = period_df.filter(_has_report_values(table, period_df.columns))["symbol"].n_unique()
            if coverage < min_rows_per_period:
                raise RuntimeError(f"{table} {period_iso} 有效标的 {coverage}，低于要求的 {min_rows_per_period}")
            period_frames.append(_convert_period(period_df, target_schema, table, period_iso))

        backfill_df = (
            pl.concat(period_frames, how="vertical")
            .unique(maintain_order=True)
        )
        del period_frames
        gc.collect()

        if not backfill_df.select(_backfill_window().all()).item():
            raise RuntimeError(f"{table} backfill period out of bounds")

        existing = pl.DataFrame(schema=target_schema)
        if target_exists:
            existing = _align_columns(pl.read_parquet(target_path, glob=False), target_schema).cast(target_schema)
        target_window = _backfill_window()
        prior = existing.filter(target_window)
        # Never discard earlier vintages, delisted names, or rows outside the requested window.
        history = _unique_history(pl.concat([prior, backfill_df], how="vertical"), table)
        if table == "balance_sheet":
            debt_ratios_by_period = _debt_ratios_by_period(history)
        combined = pl.concat([history, existing.filter(~target_window)], how="vertical").sort(
            "symbol", report_day("period_end"), report_day("announce_date"), nulls_last=True, maintain_order=True,
        )
        if dict(combined.schema) != target_schema:
            raise RuntimeError(f"{table} schema mismatch: {combined.schema} != {target_schema}")
        backfill_rows = history.height
        backfill_symbols = history["symbol"].n_unique()
        preserved_rows = existing.filter(report_day("period_end") >= PRESERVE_START_PERIOD).height
        total_rows = combined.height
        periods = combined.select(report_day("period_end")).to_series()
        period_min = str(periods.min())
        period_max = str(periods.max())
        del backfill_df, existing, prior, history, periods

        atomic_write_parquet(combined, stage / table)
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
            "staged %s: 2017_2020=%d, 2021_plus=%d, total=%d, current_rss=%.1f MiB, peak_rss=%.1f MiB",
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
