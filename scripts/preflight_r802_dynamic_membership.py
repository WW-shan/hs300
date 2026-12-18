#!/usr/bin/env python3
"""Read-only R802 input preflight; no forward returns, ranks, or backtests.

Run from backend with ``NUMBA_CACHE_DIR=/tmp/hs300_r802_numba_cache
PYTHONDONTWRITEBYTECODE=1 uv run python ../scripts/preflight_r802_dynamic_membership.py
--output /tmp/r802-preflight.json``. Only the optional new /tmp JSON and numba cache are written.
Importing this module does not read research inputs or import historical runners.
"""
from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

import polars as pl

RESEARCH_TYPE = "statistical_screen"
START = date(2022, 5, 5)
END = date(2026, 11, 5)
KEYS = ["symbol", "date"]
SEVEN = (
    "idio_vol_20d_low", "idio_vol_40d_low", "idio_vol_60d_low",
    "vol_of_vol_20d_low", "vol_of_vol_60d_low", "cs_spread_60d", "dividend_yield",
)
OTHER_CORE = (
    "fund_holding_ratio_low", "holder_top10_share_chg_qoq",
    "holder_top10_share_chg_yoy", "lhb_event_count_20d_low",
    "lhb_inst_net_buy_ratio_20d", "short_ratio_low",
)
CORE = (*SEVEN, *OTHER_CORE)
PRICE_FIELDS = ("open", "high", "low", "close", "volume", "amount", "raw_close")
DEPENDENCIES = ("turnover_rate", "consecutive_limit_ups")
EXT_PATH = "data/ext_data/alt_hs300_v3_2026_12_02/timeseries"
BUILDER = "scripts/build_alt_factor_data.py"
HOLDER = "scripts/research_r711_holder_retention.py"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _unique(frame: pl.DataFrame, label: str) -> pl.DataFrame:
    if frame.select(pl.struct(KEYS).is_duplicated().any()).item():
        raise ValueError(f"duplicate symbol/date in {label}")
    if frame.select(pl.any_horizontal(pl.col(KEYS).is_null()).any()).item():
        raise ValueError(f"null symbol/date in {label}")
    return frame.sort(KEYS)


def _scan(paths: list[Path], fields: tuple[str, ...], symbols: list[str]) -> pl.DataFrame:
    if not paths:
        return pl.DataFrame(schema={"symbol": pl.String, "date": pl.Date,
                                    **dict.fromkeys(fields, pl.Float64)})
    scan = pl.scan_parquet([str(p) for p in paths], hive_partitioning=True,
                           missing_columns="insert", extra_columns="ignore")
    names = scan.collect_schema().names()
    return _unique(
        scan.filter(pl.col("symbol").is_in(symbols) & (pl.col("date").cast(pl.Date) <= END))
        .select(pl.col("symbol").cast(pl.String), pl.col("date").cast(pl.Date),
                *[(pl.col(f) if f in names else pl.lit(None)).cast(pl.Float64).alias(f)
                  for f in fields]).collect(), str(paths[0].parent.parent),
    )


def member_groups(membership: pl.DataFrame, fixed: list[str],
                  supplement: list[str]) -> dict[str, list[str]]:
    historical = set(membership["symbol"].to_list())
    if set(fixed) - historical:
        raise ValueError("fixed pool is not contained in historical membership")
    extra = historical - set(fixed)
    return {
        "historical422": sorted(historical), "fixed283": sorted(fixed),
        "extension139": sorted(extra),
        "supplement122": sorted(extra & set(supplement)),
        "existing17": sorted(extra - set(supplement)),
    }


def compare_fields(original: pl.DataFrame, rebuilt: pl.DataFrame,
                   fields: tuple[str, ...], *, rtol: float = 1e-6,
                   atol: float = 1e-8) -> dict[str, Any]:
    joined = original.join(rebuilt.select(*KEYS, *fields).rename(
        {f: f"_new_{f}" for f in fields}), on=KEYS, how="left", validate="1:1")
    report = {}
    for field in fields:
        old, new = pl.col(field), pl.col(f"_new_{field}")
        finite = old.is_finite().fill_null(False) & new.is_finite().fill_null(False)
        mismatch = finite & ((old - new).abs() > atol + rtol * new.abs())
        rows = joined.filter(mismatch)
        report[field] = {
            "rows": joined.height, "both_finite": joined.filter(finite).height,
            "original_null": joined[field].null_count(),
            "rebuilt_null": joined[f"_new_{field}"].null_count(),
            "null_mask_differences": joined.filter(old.is_null() != new.is_null()).height,
            "nonfinite_mask_differences": joined.filter(
                old.is_finite().fill_null(False) != new.is_finite().fill_null(False)).height,
            "finite_value_differences": rows.height,
            "max_abs_difference": joined.filter(finite).select((old-new).abs().max()).item(),
            "samples": rows.select(*KEYS, field, f"_new_{field}").head(3).to_dicts(),
            "largest_difference": rows.with_columns((old-new).abs().alias("_difference"))
            .sort("_difference", descending=True).select(*KEYS, field, f"_new_{field}").head(1).to_dicts(),
        }
    return report


def merge_prices(enriched: pl.DataFrame, supplement: pl.DataFrame) -> tuple[pl.DataFrame, dict]:
    enriched, supplement = _unique(enriched, "enriched"), _unique(supplement, "supplement")
    symbols = supplement["symbol"].unique().to_list()
    overlap = enriched.join(supplement.select(KEYS), on=KEYS, how="semi")
    volume = overlap.select(*KEYS, "volume").join(
        supplement.select(*KEYS, pl.col("volume").alias("supplement_volume")), on=KEYS
    ).filter((pl.col("volume") > 0) & pl.col("volume").is_finite() &
              pl.col("supplement_volume").is_finite()).with_columns(
        (pl.col("supplement_volume") / pl.col("volume")).alias("ratio"))
    report = {
        "policy": "whole supplement symbol series overrides enriched; never splice anchors",
        "supplement_symbols": sorted(symbols), "overlap_rows": overlap.height,
        "overlap_comparison": compare_fields(overlap, supplement, PRICE_FIELDS),
        "volume_supplement_over_enriched_ratio": volume.group_by(
            pl.col("symbol").str.slice(-2).alias("exchange")).agg(
            pl.len().alias("rows"), pl.col("ratio").min().alias("min"),
            pl.col("ratio").median().alias("median"), pl.col("ratio").max().alias("max"),
            ((pl.col("ratio") - 100.0).abs() < 0.01).sum().alias("near_100x"),
        ).sort("exchange").to_dicts(),
        "enriched_rows_discarded_for_supplement_symbols": enriched.filter(
            pl.col("symbol").is_in(symbols)).height,
    }
    # Nullable dependencies stay null for supplemental symbols; no instrument fallback.
    merged = pl.concat([enriched.filter(~pl.col("symbol").is_in(symbols)), supplement],
                       how="diagonal_relaxed")
    return _unique(merged, "merged prices"), report


def _runtime_helpers(root: Path) -> tuple[dict, Any, list[dict]]:
    """Import existing modules only during an explicitly requested preflight."""
    for directory in (root / "backend", root / "scripts"):
        if str(directory) not in sys.path:
            sys.path.insert(0, str(directory))
    import build_alt_factor_data as builder
    import research_r711_holder_retention as holder

    names = ("_residual_volatility_frame", "_vol_of_vol_frame",
             "_corwin_schultz_spread_frame", "_dividend_daily")
    bindings = []
    for module, relative, functions in ((builder, BUILDER, names),
                                         (holder, HOLDER, ("_holder_panel",))):
        path = Path(module.__file__).resolve()
        if path != (root / relative).resolve():
            raise ValueError(f"unexpected imported helper: {path}")
        bindings.append({
            "path": relative, "source_sha256": _sha(path),
            "functions": {name: str(inspect.signature(getattr(module, name)))
                          for name in functions},
            "load_policy": "ordinary import during explicit preflight; original leaf functions",
        })
    bindings[1]["historical_runner_imports"] = sorted(
        name for name in sys.modules if name.startswith("research_"))
    return {name: getattr(builder, name) for name in names}, holder._holder_panel, bindings


def rebuild_seven(prices: pl.DataFrame, market: pl.DataFrame, dates: list[date],
                  symbols: list[str], helpers: dict, *,
                  dividend: pl.DataFrame | None = None) -> pl.DataFrame:
    frames = [helpers["_residual_volatility_frame"](
        prices, market, window_size=window, output_column=f"idio_vol_{window}d_low")
        for window in (20, 40, 60)]
    frames.extend(helpers["_vol_of_vol_frame"](
        prices, vol_window=20, stability_window=window, output_column=f"vol_of_vol_{window}d_low")
        for window in (20, 60))
    frames.append(helpers["_corwin_schultz_spread_frame"](prices))
    if dividend is None:
        dividend = helpers["_dividend_daily"](dates, symbols)
    frames.append(prices.select(*KEYS, "raw_close").join(
        dividend.select(*KEYS, "dividend_ttm_cash"), on=KEYS, how="left", validate="1:1")
        .with_columns(pl.when((pl.col("raw_close") > 0) &
                              pl.col("dividend_ttm_cash").is_not_null())
                      .then(pl.col("dividend_ttm_cash") / pl.col("raw_close"))
                      .otherwise(None).alias("dividend_yield"))
        .select(*KEYS, "dividend_yield"))
    out = prices.select(KEYS)
    for frame in frames:
        out = out.join(frame, on=KEYS, how="left", validate="1:1")
    return _unique(out, "rebuilt seven")


def assemble_core(axis: pl.DataFrame, original: pl.DataFrame, rebuilt: pl.DataFrame,
                  fixed: list[str]) -> pl.DataFrame:
    """Keep every fixed-pool original value/null; fill extension nulls only."""
    joined = axis.join(original, on=KEYS, how="left", validate="1:1").join(
        rebuilt.rename({f: f"_new_{f}" for f in SEVEN}),
        on=KEYS, how="left", validate="1:1")
    return joined.with_columns(
        *[pl.when(pl.col("symbol").is_in(fixed)).then(pl.col(f))
          .otherwise(pl.coalesce(pl.col(f), pl.col(f"_new_{f}"))).alias(f) for f in SEVEN]
    ).select(*KEYS, *CORE)


def coverage(axis: pl.DataFrame, values: pl.DataFrame, fields: tuple[str, ...]) -> dict:
    joined = axis.join(values.select(*KEYS, *fields), on=KEYS, how="left", validate="1:1")
    valid = {f: pl.col(f).is_finite().fill_null(False) for f in fields}
    totals = joined.select(*[expr.sum().alias(f) for f, expr in valid.items()]).row(0, named=True)
    counts = joined.with_columns(pl.sum_horizontal(
        *[expr.cast(pl.Int64) for expr in valid.values()]).alias("available"))
    return {
        "expected_member_days": joined.height,
        "fields": {f: {"finite": totals[f], "missing_or_nonfinite": joined.height-totals[f],
                        "coverage": totals[f]/joined.height if joined.height else None}
                   for f in fields},
        "available_field_count_distribution": counts.group_by("available").len()
        .sort("available").to_dicts(),
        "per_symbol": joined.group_by("symbol").agg(
            pl.len().alias("expected_member_days"),
            *[expr.sum().alias(f) for f, expr in valid.items()]).sort("symbol").to_dicts(),
    }


def _partition_inventory(directory: Path, symbols: list[str]) -> dict:
    existing = [directory / f"{s}.parquet" for s in symbols
                if (directory / f"{s}.parquet").is_file()]
    empty = [p.stem for p in existing if pl.scan_parquet(p).select(pl.len()).collect().item() == 0]
    return {
        "directory": str(directory), "files": len(existing), "empty_symbols": empty,
        "missing_symbols": [s for s in symbols if not (directory / f"{s}.parquet").is_file()],
        "file_sha256": {p.name: _sha(p) for p in existing},
    }


def price_diagnostics(members: pl.DataFrame, prices: pl.DataFrame,
                      calendar: list[date]) -> dict:
    available = prices.with_columns(pl.lit(True).alias("_present"))
    checked = members.join(available, on=KEYS, how="left", validate="1:1")
    missing = checked.filter(pl.col("_present").is_null())
    first = members.group_by("symbol").agg(pl.col("date").min().alias("first_member_date"))
    warmup = prices.join(first, on="symbol", how="inner").filter(
        (pl.col("date") < pl.col("first_member_date")) &
        pl.col("close").is_finite() & (pl.col("close") > 0)).group_by("symbol").len()
    warmup = first.join(warmup, on="symbol", how="left").with_columns(
        pl.col("len").fill_null(0).alias("prices_before_first_member")).drop("len")
    gaps = prices.select(*KEYS).with_columns(
        pl.col("date").shift(1).over("symbol").alias("previous_observation_date"))
    previous = pl.DataFrame({"date": calendar,
                             "previous_market_date": [None, *calendar[:-1]] if calendar else []},
                            schema={"date": pl.Date, "previous_market_date": pl.Date})
    gaps = members.join(gaps, on=KEYS, how="left").join(previous, on="date", how="left").filter(
        pl.col("previous_observation_date").is_not_null() &
        (pl.col("previous_observation_date") != pl.col("previous_market_date")))
    return {
        "expected_member_days": members.height, "missing_price_rows": missing.height,
        "missing_by_symbol": missing.group_by("symbol").len().sort("symbol").to_dicts(),
        "missing_price_keys": missing.select(KEYS).sort(KEYS).to_dicts(),
        "field_coverage": coverage(members, prices, (*PRICE_FIELDS, *DEPENDENCIES)),
        "warmup": warmup.sort("symbol").to_dicts(),
        "warmup_required_price_observations": {"idio20/40/60": [21, 41, 61],
                                                 "vol_of_vol20/60": [40, 80], "cs60": 61},
        "gap_observations_in_member_period": gaps.height,
        "gap_observations": gaps.select(*KEYS, "previous_observation_date",
                                         "previous_market_date").sort(KEYS).to_dicts(),
        "gap_policy": "existing leaf rolling semantics over observed bars; no interpolation",
    }


def _holder_source(directory: Path, symbols: list[str]) -> pl.DataFrame:
    schema = {"symbol": pl.String, "period_end": pl.Date, "announce_date": pl.Date,
              "holder_rank": pl.Int64, "holder_name": pl.String}
    frames = []
    for symbol in symbols:
        path = directory / f"{symbol}.parquet"
        if not path.is_file():
            continue
        frame = pl.read_parquet(path, columns=list(schema))
        if frame.filter(pl.col("symbol").is_null() | (pl.col("symbol") != symbol)).height:
            raise ValueError(f"holder partition symbol mismatch: {path}")
        frames.append(frame)
    return pl.concat(frames, how="vertical_relaxed") if frames else pl.DataFrame(schema=schema)


def build_report(root: Path) -> dict:
    root = Path(root).resolve()
    helpers, holder_panel, helper_bindings = _runtime_helpers(root)
    # Delay all application imports and input I/O until the explicit preflight call.
    backend = str(root / "backend")
    if backend not in sys.path:
        sys.path.insert(0, backend)
    from app.backtest.fundamentals import attach_fundamental_factors, load_fundamental_snapshot
    from app.data_quality.kline_partitions import NON_TRADING_DAY_PARTITIONS

    data = root / "data"
    membership_path = data / "research/r381_membership/daily_snapshots.parquet"
    fixed_path = data / "factor_research/research/r630_fixed_current_universe_evaluation_result.json"
    supplement_path = data / "research/r797_membership_price_supplement/part.parquet"
    excluded_dates = [item.date for item in NON_TRADING_DAY_PARTITIONS]
    members = _unique(pl.read_parquet(membership_path).select(
        "symbol", pl.col("query_date").cast(pl.Date).alias("date")
    ).filter(pl.col("date").is_between(START, END) &
             ~pl.col("date").is_in(excluded_dates)), "membership")
    fixed = json.loads(fixed_path.read_text())["metrics"]["universe"]["selected_symbols"]
    symbols = sorted(members["symbol"].unique().to_list())
    supplement = _scan([supplement_path], (*PRICE_FIELDS, *DEPENDENCIES), symbols)
    groups = member_groups(members, fixed, supplement["symbol"].unique().to_list())
    enriched_paths = sorted((data / "kline_daily_enriched").glob("date=*/part.parquet"))
    enriched = _scan(enriched_paths, (*PRICE_FIELDS, *DEPENDENCIES), symbols)
    prices, price_sources = merge_prices(enriched, supplement)
    prices = prices.filter(~pl.col("date").is_in(excluded_dates))
    index_paths = sorted((data / "kline_index_daily").glob("date=*/part.parquet"))
    market = _scan(index_paths, ("close",), ["000300.SH"]).select("date", "close").filter(
        ~pl.col("date").is_in(excluded_dates))
    original = _scan(sorted((root / EXT_PATH).glob("date=*/part.parquet")), CORE, symbols)
    days = sorted(members["date"].unique().to_list())
    calendar = sorted(set(prices["date"].to_list()) | set(market["date"].to_list()))
    dividend = helpers["_dividend_daily"](days, symbols)
    rebuilt = rebuild_seven(prices, market, days, symbols, helpers, dividend=dividend)
    core = assemble_core(members, original, rebuilt, fixed)
    fixed_members = members.filter(pl.col("symbol").is_in(fixed))
    before = fixed_members.join(original, on=KEYS, how="left", validate="1:1").sort(KEYS)
    after = core.filter(pl.col("symbol").is_in(fixed)).sort(KEYS)
    fixed_axis = prices.filter(pl.col("symbol").is_in(fixed) &
                               pl.col("date").is_between(START, END)).select(KEYS)
    fixed_original = fixed_axis.join(original, on=KEYS, how="left", validate="1:1")
    snapshot = load_fundamental_snapshot(data)
    selected_snapshot = None if snapshot is None else snapshot.filter(pl.col("symbol").is_in(symbols))
    financial = attach_fundamental_factors(
        members.join(prices.select(*KEYS, "close", "raw_close"),
                     on=KEYS, how="left").sort(KEYS),
        selected_snapshot, ["ep_latest", "ocf_ni", "accrual"],
    ).with_columns((pl.col("ocf_ni") - pl.col("accrual")).alias("cash_quality_raw"))
    holder_directory = data / "research/r87_sina_holder_full"
    holder, holder_counts = holder_panel(days, symbols, _holder_source(holder_directory, symbols))
    finite_names = ("ep_latest", "ocf_ni", "accrual", "cash_quality_raw")
    source_paths = {"membership": membership_path, "fixed_pool": fixed_path,
                    "supplement": supplement_path,
                    "supplement_manifest": supplement_path.with_name("manifest.json")}
    source_paths.update({f"financial_{name}": data / f"financials/{name}/part.parquet"
                         for name in ("metrics", "income", "balance_sheet", "cash_flow")})
    return {
        "research_id": "R802", "research_type": RESEARCH_TYPE,
        "status": "unfrozen_read_only_preflight",
        "preflight_sha256": _sha(Path(__file__)),
        "window": {"start": START, "end": END},
        "forward_or_portfolio_returns_computed": False, "ic_computed": False,
        "backtests_run": 0,
        "active_version": None, "orders_generated": False, "paper_target_generated": False,
        "groups": {name: {"count": len(stocks), "symbols": stocks} for name, stocks in groups.items()},
        "source_sha256": {name: _sha(p) for name, p in source_paths.items() if p.is_file()},
        "helper_bindings": [*helper_bindings, {
            "path": "backend/app/backtest/fundamentals.py",
            "source_sha256": _sha(root / "backend/app/backtest/fundamentals.py"),
            "functions": ["load_fundamental_snapshot", "attach_fundamental_factors"]}],
        "price_source_priority": price_sources,
        "original_fixed283_preservation": {
            "rows": before.height, "core13_values_and_nulls_identical": before.equals(after),
            "fields": compare_fields(before, after, CORE, rtol=0.0, atol=0.0)},
        "original_fixed283_seven_comparison": {
            "policy": "comparison only; original values and nulls retained",
            "rtol": 1e-6, "atol": 1e-8,
            "fields": compare_fields(fixed_original, rebuilt, SEVEN)},
        "coverage": {name: {
            "original_core13": coverage(axis := members.filter(pl.col("symbol").is_in(stocks)), original, CORE),
            "assembled_core13": coverage(axis, core, CORE),
            "rebuilt_seven": coverage(axis, rebuilt, SEVEN),
            "dividend_cash_source": coverage(axis, dividend, ("dividend_ttm_cash",)),
            "financial": coverage(axis, financial, finite_names),
            "r711": coverage(axis, holder, ("raw",)),
            "prices": price_diagnostics(axis, prices.filter(pl.col("symbol").is_in(stocks)),
                                         calendar),
        } for name, stocks in groups.items()},
        "sources": {
            "dividend_r89": _partition_inventory(data / "research/r89_dividend_growth", symbols),
            "holder_r87": {**_partition_inventory(holder_directory, symbols), **holder_counts},
            "financial_snapshot_rows": 0 if selected_snapshot is None else selected_snapshot.height,
            "financial_missing_symbols": symbols if selected_snapshot is None else sorted(
                set(symbols)-set(selected_snapshot["symbol"].to_list())),
            "enriched_partition_count": len(enriched_paths), "index_partition_count": len(index_paths),
            "ext_directory": EXT_PATH, "non_trading_dates_excluded": excluded_dates,
        },
        "dependency_policy": {
            "turnover_rate": "explicit nullable input; no current-share derivation; frozen bounds are None",
            "consecutive_limit_ups": "loader-only for these frozen factors; missing remains null",
            "macro": "no macro read/collection here; R714 static scoring is macro off",
            "factor_priority": "original ext first; fill only extension seven nulls; fixed283 never filled",
            "ep_latest": "latest visible eps_basic / positive raw_close; not TTM; no adjusted-close fallback",
            "cash_quality_raw": "ocf_ni - accrual; either dependency missing keeps null",
            "financial_pit": "original dependency-specific strict date > announce_date; statutory fallback +3 days",
            "r711": "original complete consecutive-quarter top10 name intersection / 10 and expiry",
            "rolling_price_factors": "original leaf functions use backward daily price changes; no forward returns",
        },
        "not_performed": ["daily cross-sectional ranks/OLS/scores", "SignalMatrix/execution audit",
                          "preregistration/freeze/publication", "returns/IC/backtests"],
        "known_limits": ["R381 reconstruction_proxy; no verified historical publication timestamp",
                         "financial revised-value and PIT-date reconstruction",
                         "R797 hfq reanchor differs from manifest adjust=qfq label",
                         "R797 volume has 100x differences on some SZ overlaps; unit requires verification",
                         "R87 announcement proxy; missing sources remain missing",
                         "coverage is descriptive; no complete-case membership screen",
                         "terminal settlement and removal-holding execution not evaluated"],
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).absolute().parents[1])
    parser.add_argument("--output", type=Path, help="new JSON under /tmp only; otherwise stdout")
    args = parser.parse_args(argv)
    output = args.output.resolve() if args.output else None
    if output is not None and not output.is_relative_to(Path("/tmp").resolve()):
        parser.error("--output must be a new file under /tmp")
    if output is not None and output.exists():
        raise FileExistsError(output)
    report = build_report(args.root)
    raw = json.dumps(report, ensure_ascii=False, indent=2, default=str, allow_nan=False) + "\n"
    if output is None:
        print(raw, end="")
    else:
        with output.open("x", encoding="utf-8") as stream:
            stream.write(raw)
        print(json.dumps({"output": str(output), "status": report["status"]}))


if __name__ == "__main__":
    main()
