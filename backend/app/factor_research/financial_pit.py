"""Point-in-time verification for financial factors.

Base factors use raw report versions and the scalar disclosure policy. Derived
factors check the daily attachment of existing snapshot dates and values only.
Neither check can establish the true first disclosure of an undated revision.
"""
from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any

import polars as pl

from app.backtest.fundamentals import (
    BASE_FUNDAMENTAL_FACTORS,
    FUNDAMENTAL_FACTORS,
    attach_fundamental_factors,
    financial_pit_date,
    load_fundamental_snapshot,
)
from app.data_quality.report_dates import report_day
from app.factor_research.fingerprints import sha256_file, sha256_json
from app.hs300 import current

logger = logging.getLogger(__name__)

BUILTIN_FINANCIAL_FACTOR_IDS = tuple(sorted(FUNDAMENTAL_FACTORS))
DIVIDEND_FINANCIAL_FACTOR_IDS = (
    "ext_alt_hs300_dividend_growth_ttm",
    "ext_alt_hs300_dividend_initiation_flag",
    "ext_alt_hs300_dividend_ttm_cash",
    "ext_alt_hs300_dividend_yield",
)

BUILTIN_FINANCIAL_DIRECTIONS = {
    "pb_latest": "low",
    "ep_latest": "high",
    "roe_latest": "high",
    "gross_margin_latest": "high",
    "net_margin_latest": "high",
    "revenue_yoy_latest": "high",
    "net_income_yoy_latest": "high",
    "debt_ratio_latest": "low",
    "ocf_ni": "high",
    "accrual": "low",
    "roa_ttm": "high",
    "operating_margin_ttm": "high",
    "ocf_debt": "high",
    "core_earnings_ratio": "high",
    "inventory_turnover_ttm": "high",
    "receivable_turnover_ttm": "high",
    "inventory_turnover_improvement_yoy": "high",
    "receivable_turnover_improvement_yoy": "high",
    "receivable_growth_minus_revenue_growth": "low",
    "inventory_growth_minus_cogs_growth": "low",
    "sales_expense_ratio_ttm_low": "low",
    "management_expense_ratio_ttm_low": "low",
    "ocf_to_revenue_ttm": "high",
    "fcf_proxy_to_revenue_ttm": "high",
    "cash_to_assets_latest": "high",
    "cash_to_liabilities_latest": "high",
    "payables_to_cogs_ttm": "low",
    "net_margin_stability_8q_low": "high",
    "cash_buffer_improvement_yoy": "high",
    "net_debt_to_equity_improvement_yoy": "high",
}


def _audit_universe(
    data_dir: Path, symbols: Sequence[str] | None
) -> tuple[list[str], dict[str, Any]]:
    if symbols is None:
        members = current.read_cached_members(data_dir / "hs300/current_members.json")
        if members is None:
            raise current.CurrentMembersError(
                "financial PIT audit requires a fresh, validated HS300 cache"
            )
        return sorted(members.symbols), {
            "name": "current_hs300_financial_sample",
            "source": members.source,
            "as_of": members.as_of,
            "survivorship_bias": True,
        }
    if (
        isinstance(symbols, str)
        or len(symbols) == 0
        or any(not isinstance(s, str) or not s.strip() for s in symbols)
    ):
        raise ValueError("financial PIT audit requires non-empty symbols")
    return sorted({s.strip() for s in symbols}), {
        "name": "explicit_financial_sample",
        "source": "explicit",
        "survivorship_bias": None,
    }


def _load_daily_panel(
    data_dir: Path,
    *,
    symbols: Sequence[str],
    start: date,
    end: date,
) -> pl.DataFrame:
    paths = sorted((data_dir / "kline_daily_enriched").glob("date=*/part.parquet"))
    if not paths:
        raise FileNotFoundError("kline_daily_enriched partitions are missing")
    panel = (
        pl.scan_parquet([str(path) for path in paths])
        .select(["symbol", "date", "close", pl.col("^raw_close$")])
        .filter(
            pl.col("symbol").is_in(list(symbols))
            & (pl.col("date") >= start)
            & (pl.col("date") <= end)
        )
        .collect()
        .sort(["symbol", "date"])
    )
    if panel.is_empty():
        raise ValueError("financial PIT audit has no daily rows in the requested window")
    return panel


def _raw_report_versions(
    data_dir: Path,
    table: str,
    symbols: Sequence[str],
) -> pl.DataFrame | None:
    """Rebuild base-factor disclosure dates independently of the loaded snapshot."""
    path = data_dir / "financials" / table / "part.parquet"
    if table == "balance_sheet" and not path.exists():
        return None
    scan = pl.scan_parquet(path, glob=False)
    schema = scan.collect_schema()
    if table == "balance_sheet":
        columns = {"total_assets", "total_liabilities", "total_equity", "debt_to_asset_ratio"}
        if not {"symbol", "period_end"}.issubset(schema):
            return None
    else:
        columns = {spec["column"] for spec in BASE_FUNDAMENTAL_FACTORS.values()}

    def day(column: str) -> pl.Expr:
        return report_day(column) if column in schema else pl.lit(None, dtype=pl.Date)

    def value(column: str) -> pl.Expr:
        if column not in schema:
            return pl.lit(None, dtype=pl.Float64)
        number = pl.col(column).cast(pl.Float64, strict=False)
        return pl.when(number.is_finite()).then(number)

    # Resolve legacy rows independently from the snapshot loader. A malformed
    # canonical date must never be replaced by a valid alias.
    published = day("announce_date") if "announce_date" in schema else day("ann_date")
    if "announce_date" in schema and "ann_date" in schema:
        published = pl.when(pl.col("announce_date").is_null()).then(day("ann_date")).otherwise(published)
    reports = (
        scan.filter(pl.col("symbol").is_in(list(symbols)))
        .select(
            "symbol",
            day("period_end").alias("period_end"),
            published.alias("_raw"),
            pl.coalesce(day("first_announce_date"), day("initial_announce_date")).alias("_first"),
            *[value(col).alias(col) for col in sorted(columns)],
        )
        .filter(pl.coalesce("_raw", "_first").is_not_null())
        .unique()
        .collect()
    )
    if table == "balance_sheet":
        reports = reports.drop_nulls("period_end").with_columns(
            pl.coalesce(
                "debt_to_asset_ratio",
                pl.when(pl.col("total_assets") > 0).then(
                    100 * pl.col("total_liabilities") / pl.col("total_assets")
                ),
            ).alias("debt_to_asset_ratio")
        )
    if "period_end" not in schema:
        return reports.with_columns(
            pl.coalesce("_first", "_raw").alias("_day"), pl.lit(False).alias("_fallback")
        )

    # A later dated version is a revision, even when every row carries the same
    # first announcement. An invalid date cannot supersede an observed version.
    reports = (
        reports.with_columns(
            pl.when(pl.col("_raw") > pl.col("period_end"))
            .then(pl.col("_raw"))
            .when(pl.col("_first") > pl.col("period_end"))
            .then(pl.col("_first"))
            .alias("_observed")
        )
        .with_columns(pl.col("_observed").min().over("symbol", "period_end").alias("_earliest"))
    )
    days: list[date | None] = []
    estimated: list[bool] = []
    for period, raw, trusted, observed, earliest in reports.select(
        "period_end", "_raw", "_first", "_observed", "_earliest"
    ).iter_rows():
        if period is None:
            days.append(trusted or raw)
            estimated.append(False)
        elif earliest is not None and observed != earliest:
            days.append(observed)
            estimated.append(False)
        else:
            gate = financial_pit_date(period, raw, trusted)
            days.append(gate)
            estimated.append(gate != raw and (trusted is None or trusted <= period))
    return reports.with_columns(
        pl.Series("_day", days, dtype=pl.Date), pl.Series("_fallback", estimated, dtype=pl.Boolean)
    ).drop_nulls("_day")


def _raw_roe_versions(metrics: pl.DataFrame, balance: pl.DataFrame | None) -> pl.DataFrame:
    """Independently replay equity and ROE disclosures within each report period."""
    metrics = metrics.with_columns(pl.when(pl.col("bps") <= 0).then(None).otherwise(pl.col("roe")).alias("roe"))
    if balance is None or "total_equity" not in balance.columns or balance["total_equity"].null_count() == balance.height:
        return metrics
    keys = ["symbol", "period_end"]
    equity = balance.select(*keys, "_day", "total_equity")
    # A balance revision can invalidate or restore the most recent ROE. Only
    # metrics disclosures count towards the metrics fallback statistic.
    return (
        metrics.select(*keys, "_day", "_fallback", pl.struct("roe").alias("_metrics"))
        .join(equity.with_columns(pl.struct("total_equity").alias("_balance")), on=[*keys, "_day"], how="full", coalesce=True)
        .sort(*keys, "_day")
        .with_columns(pl.col("_metrics", "_balance").forward_fill().over(keys))
        .drop_nulls("_metrics")
        .with_columns(pl.when(pl.col("_balance").struct.field("total_equity") <= 0).then(None)
                      .otherwise(pl.col("_metrics").struct.field("roe")).alias("roe"))
    )


def _expected_factor_panel(
    panel: pl.DataFrame,
    reference: pl.DataFrame,
    factor_id: str,
) -> pl.DataFrame:
    spec = FUNDAMENTAL_FACTORS[factor_id]
    announce_column = (
        "_day" if factor_id in BASE_FUNDAMENTAL_FACTORS else str(spec["announce_column"])
    )
    source_column = str(spec["column"])
    if announce_column not in reference.columns or source_column not in reference.columns:
        raise ValueError(f"financial snapshot lacks {factor_id} source columns")
    # Resolve competing periods on the publication date, then retain revisions
    # of the latest known period only. A newly published null remains visible.
    right = (
        reference.select(
            "symbol",
            pl.col("period_end").fill_null(date.min),
            pl.col(announce_column).alias("_day"),
            source_column,
        )
        .drop_nulls("_day")
        .sort(
            ["symbol", "_day", "period_end"], descending=[False, False, True], maintain_order=True
        )
        .unique(["symbol", "_day"], keep="first", maintain_order=True)
        .filter(pl.col("period_end") == pl.col("period_end").cum_max().over("symbol"))
    )
    joined = panel.join_asof(
        right,
        left_on="date",
        right_on="_day",
        by="symbol",
        strategy="backward",
        allow_exact_matches=False,
        check_sortedness=False,
    )
    quote = pl.col("raw_close" if "raw_close" in panel.columns else "close")
    if spec["price_ratio"]:
        value = (
            pl.when(pl.col(source_column) > 0).then(quote / pl.col(source_column)).otherwise(None)
        )
    elif spec.get("inverse_price_ratio"):
        value = pl.when(quote > 0).then(pl.col(source_column) / quote).otherwise(None)
    else:
        value = pl.col(source_column)
    return joined.select("symbol", "date", value.alias("_expected"))


def _audit_builtin_factor(
    panel: pl.DataFrame,
    reference: pl.DataFrame,
    attached: pl.DataFrame,
    factor_id: str,
    scope: str,
) -> dict[str, Any]:
    expected = _expected_factor_panel(panel, reference, factor_id)
    joined = expected.with_columns(attached[factor_id])
    both = pl.col(factor_id).is_not_null() & pl.col("_expected").is_not_null()
    mismatch = (
        (pl.col(factor_id).is_not_null() & pl.col("_expected").is_null())
        | (pl.col(factor_id).is_null() & pl.col("_expected").is_not_null())
        | (both & ((pl.col(factor_id) - pl.col("_expected")).abs() > 1e-7))
    )
    bad = joined.filter(mismatch)
    non_null = joined.filter(pl.col(factor_id).is_not_null())
    first_value = non_null["date"].min() if not non_null.is_empty() else None
    symbol_count = non_null["symbol"].n_unique() if not non_null.is_empty() else 0
    mismatch_count = bad.height
    fallback_rows = reference["_fallback"].sum() if "_fallback" in reference.columns else None
    return {
        "factor_id": factor_id,
        "status": "verified" if mismatch_count == 0 and non_null.height > 0 else "failed",
        "verified": mismatch_count == 0 and non_null.height > 0,
        "mismatch_count": mismatch_count,
        "non_null_rows": non_null.height,
        "symbol_count": int(symbol_count),
        "first_value_date": str(first_value) if first_value is not None else None,
        "audit_scope": scope,
        "announcement_fallback_rows": fallback_rows,
        "vintage_provenance": "comparative_reconstruction_proxy" if fallback_rows else "observed_disclosure",
    }


def _load_dividend_panel(
    data_dir: Path,
    *,
    symbols: Sequence[str],
    start: date,
    end: date,
) -> pl.DataFrame:
    paths = sorted(
        (data_dir / "ext_data" / "alt_hs300" / "timeseries").glob("date=*/part.parquet")
    )
    if not paths:
        raise FileNotFoundError("alt_hs300 extension timeseries is missing")
    fields = [
        "dividend_growth_ttm",
        "dividend_ttm_cash",
        "dividend_yield",
        "dividend_initiation_flag",
    ]
    panel = (
        pl.scan_parquet([str(path) for path in paths], include_file_paths="_source_path")
        .select(["symbol", *fields, "_source_path"])
        .with_columns(
            pl.col("_source_path")
            .str.extract(r"date=(\d{4}-\d{2}-\d{2})")
            .str.to_date(strict=False)
            .alias("date")
        )
        .filter(
            pl.col("symbol").is_in(list(symbols))
            & (pl.col("date") >= start)
            & (pl.col("date") <= end)
        )
        .collect()
        .sort(["symbol", "date"])
    )
    if panel.is_empty():
        raise ValueError("dividend PIT audit has no extension rows in the requested window")
    return panel


def _dividend_events(data_dir: Path) -> pl.DataFrame:
    paths = sorted((data_dir / "research" / "r89_dividend_growth").glob("*.parquet"))
    if not paths:
        raise FileNotFoundError("dividend event cache is missing")
    events = pl.concat(
        [pl.read_parquet(path, columns=["symbol", "announce_date"]) for path in paths],
        how="diagonal_relaxed",
    )
    return (
        events.filter(pl.col("announce_date").is_not_null())
        .unique(subset=["symbol", "announce_date"])
        .sort(["symbol", "announce_date"])
    )


def _audit_dividend_factor(
    panel: pl.DataFrame,
    events: pl.DataFrame,
    factor_id: str,
) -> dict[str, Any]:
    field = factor_id.removeprefix("ext_alt_hs300_")
    non_null = panel.filter(pl.col(field).is_not_null()).select(["symbol", "date", field])
    if non_null.is_empty():
        return {
            "factor_id": factor_id,
            "status": "failed",
            "verified": False,
            "mismatch_count": 0,
            "non_null_rows": 0,
            "symbol_count": 0,
            "first_value_date": None,
            "no_eligible_event_rows": 0,
        }
    joined = non_null.sort(["symbol", "date"]).join_asof(
        events,
        left_on="date",
        right_on="announce_date",
        by="symbol",
        strategy="backward",
        allow_exact_matches=False,
        check_sortedness=False,
    )
    age = (pl.col("date") - pl.col("announce_date")).dt.total_days()
    invalid = (
        pl.col("announce_date").is_null()
        | (age < 0)
        | (age >= 730)
    )
    invalid_rows = joined.filter(invalid)
    first_value = non_null["date"].min()
    return {
        "factor_id": factor_id,
        "status": "verified" if invalid_rows.is_empty() else "failed",
        "verified": invalid_rows.is_empty(),
        "mismatch_count": 0,
        "non_null_rows": non_null.height,
        "symbol_count": int(non_null["symbol"].n_unique()),
        "first_value_date": str(first_value),
        "no_eligible_event_rows": invalid_rows.height,
    }


def _input_fingerprints(data_dir: Path) -> dict[str, str]:
    paths = [
        data_dir / "financials" / table / "part.parquet"
        for table in ("metrics", "income", "balance_sheet", "cash_flow")
    ]
    return {
        path.relative_to(data_dir).as_posix(): sha256_file(path)
        for path in paths
        if path.exists()
    }


def audit_financial_pit(
    data_dir: Path,
    *,
    factor_ids: Sequence[str] | None = None,
    symbols: Sequence[str] | None = None,
    start: date = date(2021, 6, 1),
    end: date = date(2100, 12, 31),
    include_dividend: bool = True,
) -> dict[str, Any]:
    """Audit daily publication gates for an explicit sample or cached current HS300.

    Fallback counts cover raw report versions for the selected symbols.
    Derived snapshots lack per-dependency date provenance.
    """
    data_dir = Path(data_dir)
    requested = tuple(
        dict.fromkeys(factor_ids if factor_ids is not None else BUILTIN_FINANCIAL_FACTOR_IDS)
    )
    unknown = sorted(set(requested) - set(FUNDAMENTAL_FACTORS))
    if unknown:
        raise ValueError(f"unsupported financial factors: {', '.join(unknown)}")
    if not requested and not include_dividend:
        raise ValueError("financial PIT audit requires at least one factor")
    requested_symbols, universe = _audit_universe(data_dir, symbols)
    snapshot = load_fundamental_snapshot(data_dir, symbols=requested_symbols)
    if snapshot is None:
        raise FileNotFoundError("financial snapshot is empty or unavailable")
    if snapshot.is_empty():
        raise ValueError("financial PIT audit has no financial rows for the requested symbols")
    # The loader may omit its early filter for large explicit samples.
    snapshot = snapshot.filter(pl.col("symbol").is_in(requested_symbols))
    selected_symbols = sorted(snapshot["symbol"].unique().to_list())
    if not selected_symbols:
        raise ValueError("financial PIT audit has no financial rows for the requested symbols")
    panel = _load_daily_panel(
        data_dir,
        symbols=selected_symbols,
        start=start,
        end=end,
    )
    attached = attach_fundamental_factors(panel, snapshot, requested)
    if not attached.select("symbol", "date").equals(panel.select("symbol", "date")):
        raise ValueError("financial attachment changed the requested daily rows")
    balance = None
    if {"debt_ratio_latest", "roe_latest"}.intersection(requested) and (data_dir / "financials/balance_sheet/part.parquet").exists():
        try:
            balance = _raw_report_versions(data_dir, "balance_sheet", selected_symbols)
        except (pl.exceptions.ComputeError, OSError) as exc:
            logger.warning("Cannot verify balance-sheet disclosures: %s", exc)
        if balance is None:
            # An unreadable source provides no evidence for a debt ratio from metrics.
            balance = pl.DataFrame(schema={
                "symbol": pl.String, "period_end": pl.Date, "_day": pl.Date,
                "debt_to_asset_ratio": pl.Float64,
            })
    metrics = None
    factors = {}
    for factor_id in requested:
        if factor_id == "debt_ratio_latest" and balance is not None:
            reference, scope = balance, "raw_balance_sheet"
        elif factor_id in BASE_FUNDAMENTAL_FACTORS:
            if metrics is None:
                metrics = _raw_report_versions(data_dir, "metrics", selected_symbols)
                if metrics is None:
                    raise FileNotFoundError("financial PIT audit requires raw metrics")
            reference, scope = metrics, "raw_metrics"
            if factor_id == "roe_latest":
                reference = _raw_roe_versions(metrics, balance)
        else:
            reference, scope = snapshot, "snapshot_attachment"
        factors[factor_id] = _audit_builtin_factor(panel, reference, attached, factor_id, scope)
    if include_dividend:
        dividend_panel = _load_dividend_panel(
            data_dir,
            symbols=selected_symbols,
            start=start,
            end=end,
        )
        events = _dividend_events(data_dir)
        factors.update(
            {
                factor_id: _audit_dividend_factor(dividend_panel, events, factor_id)
                for factor_id in DIVIDEND_FINANCIAL_FACTOR_IDS
            }
        )
    verified = sorted(factor_id for factor_id, result in factors.items() if result["verified"])
    return {
        "schema_version": 1,
        "method_version": "financial_pit_audit_v1",
        "status": "verified" if len(verified) == len(factors) else "partial",
        "period": {"start": str(start), "end": str(end)},
        "universe": {
            **universe,
            "requested_symbol_count": len(requested_symbols),
            "requested_symbols_sha256": sha256_json(requested_symbols),
            "symbol_count": len(selected_symbols),
            "symbols_sha256": sha256_json(selected_symbols),
            "daily_symbol_count": panel["symbol"].n_unique(),
        },
        "inputs": _input_fingerprints(data_dir),
        "factors": factors,
        "verified_factor_ids": verified,
    }


def promote_financial_taxonomy(
    records: list[dict[str, Any]],
    audit: Mapping[str, Any],
    evidence_ref: Mapping[str, str],
) -> list[dict[str, Any]]:
    """Promote only factor ids explicitly present in a completed PIT audit."""
    verified = set(str(item) for item in audit.get("verified_factor_ids", []))
    promoted: list[dict[str, Any]] = []
    for raw_record in records:
        record = dict(raw_record)
        if record.get("factor_id") in verified:
            record["pit_hint"] = "verified"
            record["future_data_status"] = "clear"
            refs = [dict(item) for item in record.get("evidence_refs", [])]
            if not any(
                item.get("path") == evidence_ref.get("path")
                and item.get("sha256") == evidence_ref.get("sha256")
                for item in refs
            ):
                refs.append(dict(evidence_ref))
            record["evidence_refs"] = refs
        promoted.append(record)
    return promoted
