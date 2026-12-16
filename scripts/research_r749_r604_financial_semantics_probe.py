#!/usr/bin/env python3
"""R749: paired R604 financial values and visibility, without return research.

Both sides use the R630 frozen 283 symbols and identical local inputs. This is
not a reproduction of R604's original 301-symbol statistical screen. Only the
frozen runner's numerical helpers are called; no labels, IC, scoring, portfolio
engine or publication functions are called. The CLI writes temporary JSON only;
preregistration and evidence publication belong to the integrating caller.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.backtest.fundamentals import (  # noqa: E402
    _flow_announcement,
    _latest_effective_snapshot,
    _pit_expr,
    _quarterly_flow,
)
from app.data_quality.kline_partitions import non_trading_day_filter  # noqa: E402

RESEARCH_ID = "R749"
RESEARCH_TYPE = "non_return_research"
RUNNER = "scripts/research_r749_r604_financial_semantics_probe.py"
RESEARCH_PREREGISTRATION = "data/factor_research/research/r749_r604_financial_semantics_probe_preregistration.json"
PREREGISTRATION_PATH = RESEARCH_PREREGISTRATION
LEGACY_RUNNER = "scripts/research_r604_cash_flow_composition_screen.py"
LEGACY_SHA256 = "878081bd434ba4b0a498ad32d7243f41f658ab5dc404940c857bd7d0c9b40de1"
R630_RESULT = "data/factor_research/research/r630_fixed_current_universe_evaluation_result.json"
R630_SHA256 = "76dcd7b462c2ddaa6379b997d69a4d19747f88413d23f17c46a95922cef07c7b"
SYMBOLS_SHA256 = "ba99e6335613fd81607f160c28ece5f496cbc77e076380548417e318e34e84b1"
START, END, LOAD_START = date(2022, 5, 5), date(2026, 11, 5), date(2019, 1, 1)
CASH_COLUMNS = ["net_operating_cash_flow", "net_investing_cash_flow", "net_financing_cash_flow"]
OCFPS = "operating_cash_per_share"
FACTORS = ["cf_r604_cash_flow_mix", "cf_r604_financing_flow_share_low", "cf_r604_ocfps_yield_ttm"]


def _sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _strings_sha256(values: list[str]) -> str:
    digest = hashlib.sha256()
    for value in values:
        digest.update(value.encode("utf-8"))
        digest.update(b"\0")
    return digest.hexdigest()


@lru_cache(maxsize=1)
def _legacy() -> Any:
    path = ROOT / LEGACY_RUNNER
    if _sha256(path) != LEGACY_SHA256:
        raise RuntimeError("frozen R604 runner hash mismatch")
    spec = importlib.util.spec_from_file_location("r749_frozen_r604", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class UnknownAnnouncementError(ValueError):
    def __init__(self, diagnostics: dict[str, Any]) -> None:
        self.diagnostics = diagnostics
        super().__init__("current_report_announcement_unknown: cannot assign visibility")


def _check_announcements(tables: dict[str, pl.DataFrame]) -> None:
    diagnostics = {}
    for name, frame in tables.items():
        missing = frame.filter(pl.col("_effective").is_null()).sort(["symbol", "period_end"])
        if missing.height:
            diagnostics[name] = {
                "count": missing.height,
                "examples": _json_safe(missing.select("symbol", "period_end").head(5).to_dicts()),
            }
    if diagnostics:
        raise UnknownAnnouncementError(diagnostics)


def _corrected_ttm(frame: pl.DataFrame, columns: list[str]) -> pl.DataFrame:
    ordered = frame.sort(["symbol", "period_end"]).with_columns(
        pl.col("_effective").alias("_announce_probe"),
        (pl.col("period_end").dt.year() * 4 + pl.col("period_end").dt.quarter()).alias("_period_index"),
    ).with_columns([_quarterly_flow(column).alias(f"_q_{column}") for column in columns])
    four_quarters = (pl.col("_period_index") - pl.col("_period_index").shift(3).over("symbol")) == 3
    return ordered.with_columns([
        expression
        for column in columns
        for expression in (
            pl.when(four_quarters)
            .then(pl.col(f"_q_{column}").rolling_sum(4, min_samples=4).over("symbol"))
            .otherwise(None).alias(f"_ttm_{column}"),
            _flow_announcement("probe").alias(f"_eff_ttm_{column}"),
        )
    ]).with_columns([
        # A known new report with an uncomputable formula clears the previous
        # value; a late historical dependency must not delay that null event.
        pl.when(pl.col(f"_ttm_{column}").is_not_null())
        .then(pl.col(f"_eff_ttm_{column}"))
        .otherwise(pl.col("_effective")).alias(f"_eff_ttm_{column}")
        for column in columns
    ]).drop("_announce_probe")


def _period_factors(
    cash: pl.DataFrame, balance: pl.DataFrame, metrics: pl.DataFrame, *, corrected: bool,
) -> tuple[pl.DataFrame, pl.DataFrame]:
    add_ttm = _corrected_ttm if corrected else _legacy()._add_ttm
    cash = add_ttm(cash.sort(["symbol", "period_end"]), CASH_COLUMNS)
    metrics = add_ttm(metrics.sort(["symbol", "period_end"]), [OCFPS])
    period = cash.join(
        balance.select("symbol", "period_end", "total_assets",
                       pl.col("_effective").alias("_eff_balance")),
        on=["symbol", "period_end"], how="left",
    ).with_columns(
        sum(pl.col(f"_ttm_{column}").abs() for column in CASH_COLUMNS).alias("_gross_abs_sum"),
        pl.max_horizontal(
            *[f"_eff_ttm_{column}" for column in CASH_COLUMNS], "_eff_balance",
        ).alias("_cash_effective"),
    )
    valid = (pl.col("total_assets") > 0) & (pl.col("_gross_abs_sum") >= 0.01 * pl.col("total_assets"))
    return period.with_columns(
        pl.when(valid).then(pl.col(f"_ttm_{CASH_COLUMNS[0]}") / pl.col("_gross_abs_sum"))
        .otherwise(None).alias(FACTORS[0]),
        pl.when(valid).then(pl.col(f"_ttm_{CASH_COLUMNS[2]}").abs() / pl.col("_gross_abs_sum"))
        .otherwise(None).alias(FACTORS[1]),
    ), metrics


def _attach_factor(
    prices: pl.DataFrame, frame: pl.DataFrame, value_column: str, dependency_column: str,
    *, corrected: bool, price_ratio: bool = False,
) -> pl.DataFrame:
    prices = prices.select("symbol", "date", "raw_close").sort(["symbol", "date"])
    source = frame.select(
        "symbol", "period_end", pl.col(value_column).alias("_input_value"),
        pl.col(dependency_column).alias("dependency_date"),
        pl.col("_effective").alias("current_announcement"),
    )
    if corrected:
        events = _latest_effective_snapshot(
            source, "dependency_date", ["_input_value", "current_announcement"],
        ).rename({"_effective": "available_from", "period_end": "selected_period"})
        attached = prices.join_asof(
            events.sort(["symbol", "available_from"]), left_on="date",
            right_on="available_from", by="symbol", strategy="backward", check_sortedness=False,
        ).with_columns(pl.col("_input_value").alias("value"))
    else:
        # Actual legacy numbers come from frozen code. The separate asof below
        # only traces its selected report, including announcement-day masking.
        actual = _legacy()._attach_asof(prices, frame, value_column, dependency_column, "value")
        events = source.filter(
            pl.col("_input_value").is_not_null() & pl.col("dependency_date").is_not_null()
        ).sort(["symbol", "dependency_date"]).unique(
            subset=["symbol", "dependency_date"], keep="last", maintain_order=True,
        ).sort(["symbol", "dependency_date"]).rename({"period_end": "selected_period"}).with_columns(
            pl.col("dependency_date").dt.offset_by("1d").alias("available_from")
        )
        attached = actual.join_asof(
            events, left_on="date", right_on="dependency_date", by="symbol",
            strategy="backward", check_sortedness=False,
        )
    if price_ratio:
        attached = attached.with_columns(
            pl.when((pl.col("raw_close") > 0) & pl.col("value").is_not_null())
            .then(pl.col("value") / pl.col("raw_close")).otherwise(None).alias("value")
        )
    return attached.with_columns(
        (pl.col("date") > pl.col("dependency_date")).fill_null(False).alias("strict_gate_passed")
    ).select(
        "symbol", "date", "raw_close", "value", "selected_period",
        "dependency_date", "available_from", "current_announcement", "strict_gate_passed",
    )


def _json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _json_safe(child) for key, child in value.items()}
    if isinstance(value, list):
        return [_json_safe(child) for child in value]
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and not np.isfinite(value):
        return None
    return value


def _summarize(old: pl.DataFrame, new: pl.DataFrame, keys: list[str]) -> dict[str, Any]:
    def prefixed(frame: pl.DataFrame, prefix: str) -> pl.DataFrame:
        return frame.rename({column: prefix + column for column in frame.columns if column not in keys})

    pairs = prefixed(old, "old_").join(
        prefixed(new, "new_"), on=keys, how="full", coalesce=True, validate="1:1",
    ).sort(keys[::-1])
    old_value = pairs["old_value"].cast(pl.Float32).to_numpy()
    new_value = pairs["new_value"].cast(pl.Float32).to_numpy()
    old_valid, new_valid = np.isfinite(old_value), np.isfinite(new_value)
    null_changed = old_valid != new_valid
    value_changed = old_valid & new_valid & ~np.isclose(old_value, new_value, rtol=1e-6, atol=1e-8, equal_nan=True)
    period_changed = pairs.select(~pl.col("old_selected_period").eq_missing(pl.col("new_selected_period"))).to_series().to_numpy()
    date_changed = pairs.select(~pl.col("old_dependency_date").eq_missing(pl.col("new_dependency_date"))).to_series().to_numpy()
    numerical_changed = null_changed | value_changed
    changed = numerical_changed | period_changed | date_changed
    winsor_changed = None
    if "old_value_after_winsorization" in pairs.columns:
        left = pairs["old_value_after_winsorization"].cast(pl.Float32).to_numpy()
        right = pairs["new_value_after_winsorization"].cast(pl.Float32).to_numpy()
        winsor_changed = np.isfinite(left) & np.isfinite(right) & ~np.isclose(
            left, right, rtol=1e-6, atol=1e-8, equal_nan=True,
        )
        changed |= winsor_changed
    changed_rows = pairs.filter(pl.Series("changed", changed))
    examples = changed_rows.head(5)
    first_numerical = pairs.filter(pl.Series("changed", numerical_changed)).head(1)
    result = {
        "pairs": pairs.height, "old_not_computable": int((~old_valid).sum()),
        "new_not_computable": int((~new_valid).sum()),
        "null_changed": int(null_changed.sum()), "value_changed": int(value_changed.sum()),
        "selected_period_changed": int(period_changed.sum()),
        "dependency_date_changed": int(date_changed.sum()), "any_changed": int(changed.sum()),
        "pair_unit": "stock_day" if "date" in keys else "stock_quarter",
        "changed_symbols": changed_rows["symbol"].n_unique(),
        "first_difference": examples.row(0, named=True) if examples.height else None,
        "first_value_or_null_difference": first_numerical.row(0, named=True) if first_numerical.height else None,
        "examples": examples.to_dicts(),
    }
    if winsor_changed is not None:
        result["value_changed_after_winsorization"] = int(winsor_changed.sum())
    if "old_single_quarter_value" in pairs.columns:
        left = pairs["old_single_quarter_value"].cast(pl.Float32).to_numpy()
        right = pairs["new_single_quarter_value"].cast(pl.Float32).to_numpy()
        result["single_quarter_values_equal"] = bool(np.isclose(left, right, rtol=1e-6, atol=1e-8, equal_nan=True).all())
    return _json_safe(result)


def _price_axis(prices: pl.DataFrame) -> dict[str, Any]:
    ordered = prices.sort(["date", "symbol"])
    values = ordered["raw_close"].cast(pl.Float32).to_numpy().copy()
    values[~np.isfinite(values)] = np.nan
    dates = sorted({day.isoformat() for day in ordered["date"].to_list()})
    symbols = sorted(set(ordered["symbol"].to_list()))
    return {
        "rows": ordered.height, "dates": len(dates), "symbols": len(symbols),
        "first_date": dates[0] if dates else None, "last_date": dates[-1] if dates else None,
        "dates_sha256": _strings_sha256(dates), "symbols_sha256": _strings_sha256(symbols),
        "row_keys_sha256": _strings_sha256([f"{day}|{symbol}" for day, symbol in ordered.select("date", "symbol").iter_rows()]),
        "raw_close_float32_sha256": hashlib.sha256(values.astype("<f4").tobytes()).hexdigest(),
        "raw_close_not_computable": int((~np.isfinite(values)).sum()),
    }


def compare_frames(
    cash: pl.DataFrame, balance: pl.DataFrame, metrics: pl.DataFrame, prices: pl.DataFrame,
) -> dict[str, Any]:
    """Compare normalized inputs; _effective means announcement, before T+1."""
    _check_announcements({"cash_flow": cash, "balance_sheet": balance, "metrics": metrics})
    if prices.select(pl.struct("symbol", "date").is_duplicated().any()).item():
        raise ValueError("duplicate symbol/date in price axis")
    old_period, old_metrics = _period_factors(cash, balance, metrics, corrected=False)
    new_period, new_metrics = _period_factors(cash, balance, metrics, corrected=True)
    quarterly, daily, components = {}, {}, {}
    for index, name in enumerate(FACTORS):
        metric = index == 2
        value_column = f"_ttm_{OCFPS}" if metric else name
        dependency_column = f"_eff_ttm_{OCFPS}" if metric else "_cash_effective"
        frames = (old_metrics, new_metrics) if metric else (old_period, new_period)
        period_views, daily_views = [], []
        for corrected, frame in zip((False, True), frames, strict=True):
            period_views.append(frame.select(
                "symbol", "period_end", pl.col(value_column).alias("value"),
                pl.col("period_end").alias("selected_period"),
                pl.col(dependency_column).alias("dependency_date"),
            ))
            view = _attach_factor(prices, frame, value_column, dependency_column, corrected=corrected, price_ratio=metric)
            clipped = _legacy()._winsorize(view, "value")["value"]
            daily_views.append(view.with_columns(clipped.alias("value_after_winsorization")))
        quarterly[name] = _summarize(*period_views, ["symbol", "period_end"])
        quarterly[name]["unit"] = "TTM operating cash per share before price division" if metric else "ratio"
        daily[name] = _summarize(*daily_views, ["symbol", "date"])
    for column in [*CASH_COLUMNS, OCFPS]:
        frames = (old_metrics, new_metrics) if column == OCFPS else (old_period, new_period)
        views = [frame.select(
            "symbol", "period_end", pl.col(f"_ttm_{column}").alias("value"),
            pl.col(f"_q_{column}").alias("single_quarter_value"),
            pl.col("period_end").alias("selected_period"),
            pl.col(f"_eff_ttm_{column}").alias("dependency_date"),
        ) for frame in frames]
        components[column] = _summarize(*views, ["symbol", "period_end"])
    return {
        "status": "compared", "research_id": RESEARCH_ID, "research_type": RESEARCH_TYPE,
        "price_axis": _price_axis(prices), "quarterly": quarterly, "daily": daily,
        "ttm_components": components,
        "comparison": {
            "dtype": "float32", "rtol": 1e-6, "atol": 1e-8, "equal_nan": True,
            "not_computable": "null or nonfinite",
            "selected_period": "asof matched report; legacy exact-announcement matches may fail strict_gate_passed",
            "winsorization": "same frozen R604 1%/99% helper on each paired daily cross-section",
            "null_event_clock": "uncomputable TTM uses known current-report announcement; cash ratios still use max of three TTM events and balance",
        },
        "limitations": [
            "R630 fixed current 283 symbols retain survivorship bias; not original R604 301-symbol reproduction",
            "last-revision financial snapshots do not restore historical vintages",
            "no labels, IC, return metrics, scoring, portfolio backtest or factor admission conclusion",
        ],
    }


def _manifest(paths: list[Path], root: Path) -> dict[str, Any]:
    files = [{"path": path.relative_to(root).as_posix(), "sha256": _sha256(path)} for path in sorted(paths)]
    canonical = json.dumps(files, sort_keys=True, separators=(",", ":")).encode()
    return {"algorithm": "sha256(canonical JSON of sorted relative path/file-sha256 records)",
            "sha256": hashlib.sha256(canonical).hexdigest(), "files": files}


def _partition_paths(root: Path, start: date, end: date) -> list[Path]:
    return [path for path in sorted(root.glob("date=*/part.parquet"))
            if start <= date.fromisoformat(path.parent.name.removeprefix("date=")) <= end]


def _load_prices(
    data: Path, symbols: list[str], *, start: date = START, end: date = END, load_start: date = LOAD_START,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    parts = _partition_paths(data / "kline_daily_enriched", load_start, end)
    calendar_parts = _partition_paths(data / "kline_index_daily", load_start, end)
    if not parts or not calendar_parts:
        raise ValueError("missing local raw prices or index trading-date grid")
    # Project only these three columns; never use the label-building R604 loader.
    loaded = pl.scan_parquet(parts, hive_partitioning=False, extra_columns="ignore").select(
        pl.col("date").cast(pl.Date), pl.col("symbol").cast(pl.String),
        pl.col("raw_close").cast(pl.Float64),
    ).filter(non_trading_day_filter() & pl.col("symbol").is_in(symbols)).collect()
    dates = pl.scan_parquet(calendar_parts, hive_partitioning=False, extra_columns="ignore").select(
        pl.col("date").cast(pl.Date)
    ).unique().collect().filter(pl.col("date").is_between(start, end)).sort("date")
    grid = pl.DataFrame({"symbol": symbols}).join(dates, how="cross")
    prices = grid.join(loaded, on=["symbol", "date"], how="left", validate="1:1").select(
        "symbol", "date", "raw_close",
    ).sort(["symbol", "date"])
    return prices, {
        "load_start": str(load_start), "end": str(end), "evaluation_start": str(start),
        "price_columns_read": ["date", "symbol", "raw_close"], "calendar_columns_read": ["date"],
        "grid_policy": "index trading dates x frozen symbols; absent raw_close remains null",
        "loaded_price_axis": _price_axis(loaded),
        "price_manifest": _manifest(parts, data), "calendar_manifest": _manifest(calendar_parts, data),
    }


def _load_financial(path: Path, columns: list[str], symbols: list[str]) -> pl.DataFrame:
    # Match R604 date normalization and last-restatement selection on both sides,
    # while retaining unknown announcement dates for explicit local diagnostics.
    frame = pl.read_parquet(path, columns=["symbol", "period_end", "announce_date", *columns]).filter(
        pl.col("symbol").is_in(symbols) & pl.col("period_end").is_not_null()
    ).with_columns(
        pl.col("symbol").cast(pl.String),
        pl.col("period_end").cast(pl.String).str.slice(0, 10).str.to_date(),
        pl.col("announce_date").cast(pl.String).str.slice(0, 10).str.to_date().alias("_raw_announce"),
        *[pl.col(column).cast(pl.Float64) for column in columns],
    ).filter(pl.col("period_end") <= END).with_columns(
        pl.when(pl.col("_raw_announce").is_not_null()).then(_pit_expr("_raw_announce"))
        .otherwise(None).alias("_effective")
    ).drop("_raw_announce")
    # An undated revision cannot be chronologically arbitrated against a dated
    # one. Diagnose it before deduplication, never silently discard it.
    _check_announcements({path.parent.name: frame})
    return frame.sort(["symbol", "period_end", "announce_date"]).unique(
        subset=["symbol", "period_end"], keep="last", maintain_order=True,
    ).sort(["symbol", "period_end"])


def run_probe() -> dict[str, Any]:
    frozen = ROOT / R630_RESULT
    if _sha256(frozen) != R630_SHA256:
        raise RuntimeError("frozen R630 result hash mismatch")
    symbols = sorted(json.loads(frozen.read_bytes())["metrics"]["universe"]["selected_symbols"])
    if len(symbols) != 283 or len(set(symbols)) != 283 or _strings_sha256(symbols) != SYMBOLS_SHA256:
        raise RuntimeError("frozen R630 symbol list mismatch")
    _legacy()
    paths = {name: ROOT / "data/financials" / name / "part.parquet"
             for name in ["cash_flow", "balance_sheet", "metrics"]}
    bindings = {
        "frozen_list": {"path": R630_RESULT, "sha256": _sha256(frozen), "symbols": symbols,
                        "symbols_sha256": _strings_sha256(symbols)},
        "code": _manifest([ROOT / RUNNER, ROOT / LEGACY_RUNNER,
                              ROOT / "backend/app/backtest/fundamentals.py",
                              ROOT / "backend/app/data_quality/kline_partitions.py"], ROOT),
        "financials": _manifest(list(paths.values()), ROOT),
        "sources": _manifest([frozen,
            ROOT / "data/factor_research/research/r604_cash_flow_composition_screen_result.json",
            ROOT / "data/factor_research/research/r604_cash_flow_composition_screen_preregistration.json"], ROOT),
    }
    tables, unknown = {}, {}
    for name, columns in [("cash_flow", CASH_COLUMNS), ("balance_sheet", ["total_assets"]), ("metrics", [OCFPS])]:
        try:
            tables[name] = _load_financial(paths[name], columns, symbols)
        except UnknownAnnouncementError as exc:
            unknown.update(exc.diagnostics)
    if unknown:
        return {
            "status": "not_computable", "research_id": RESEARCH_ID, "research_type": RESEARCH_TYPE,
            "reason": "current_report_announcement_unknown; no report-period or future-knowledge substitution",
            "unknown_announcements": unknown, "bindings": bindings,
        }
    prices, price_binding = _load_prices(ROOT / "data", symbols)
    report = compare_frames(tables["cash_flow"], tables["balance_sheet"], tables["metrics"], prices)
    bindings["prices"] = price_binding
    report["bindings"] = bindings
    report["sample_sizes"] = {name: {
        "rows": frame.height, "symbols": frame["symbol"].n_unique(),
        "first_period": str(frame["period_end"].min()), "last_period": str(frame["period_end"].max()),
    } for name, frame in tables.items()}
    return report


def _validate_output(path: Path) -> None:
    if not path.resolve().is_relative_to(Path("/tmp").resolve()) or path.suffix != ".json":
        raise ValueError("temporary output must be a .json file under /tmp")
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        raise FileExistsError(path)


def _write_report(path: Path, report: dict[str, Any]) -> None:
    _validate_output(path)
    payload = json.dumps(_json_safe(report), ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n"
    with path.open("x", encoding="utf-8") as stream:
        stream.write(payload)
    with path.with_name(path.name + ".sha256").open("x", encoding="ascii") as stream:
        stream.write(f"{_sha256(path)}  {path.name}\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="exclusive temporary JSON path under /tmp; otherwise stdout")
    args = parser.parse_args()
    if args.out is not None:
        _validate_output(args.out)
    report = run_probe()
    if args.out is not None:
        _write_report(args.out, report)
    else:
        print(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
