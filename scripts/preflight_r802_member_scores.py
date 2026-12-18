#!/usr/bin/env python3
"""R802 daily-member R714/R775 score-only preflight; no returns or execution.

This applies the existing R802 pure scoring leaves to each day's membership
cross-section. Results are diagnostic input for a later preregistration only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

import polars as pl

START = date(2022, 5, 5)
END = date(2026, 11, 5)
KEYS = ["symbol", "date"]
CONTROL = "static13_cq"
CANDIDATE = "static13_cq_r769_r768_equal_blend"
SCORES = (
    "core_score",
    "_r657_rank_cash_quality_residual",
    CONTROL,
    "static13_cq_k6_corrected_r711_w0p05",
    "static13_cq_k7_corrected_r711_w0p05",
    CANDIDATE,
)


def _modules(root: Path) -> tuple[Any, Any, Any]:
    scripts = str(root / "scripts")
    backend = str(root / "backend")
    for directory in (scripts, backend):
        if directory not in sys.path:
            sys.path.insert(0, directory)
    import preflight_r802_dynamic_membership as dynamic
    import preflight_r802_signal_equivalence as signal
    import preflight_r803_real_inputs as r803

    return dynamic, signal, r803


def score_member_days(
    raw: pl.DataFrame, gate: pl.DataFrame, membership: pl.DataFrame, runtime: dict
) -> pl.DataFrame:
    """Rank and score only rows that were members on that signal date.

    Missing price/raw rows remain in the member axis as null-valued rows, so
    coverage is visible and no implicit complete-case pool is introduced.
    """
    for name, frame, keys in (
        ("raw", raw, KEYS),
        ("gate", gate, ["date"]),
        ("membership", membership, KEYS),
    ):
        if not set(keys).issubset(frame.columns):
            raise ValueError(f"{name} missing keys")
        if frame.select(pl.struct(keys).is_duplicated().any()).item():
            raise ValueError(f"duplicate keys in {name}")
    if any("forward_return" in name for name in raw.columns):
        raise ValueError("forward-return labels are forbidden")
    if membership.is_empty():
        raise ValueError("membership is empty")
    axis = membership.select(*KEYS).join(raw, on=KEYS, how="left", validate="1:1")
    # The rank and OLS leaves group over date; passing this member-only axis is
    # what makes their cross-sections historical-member specific.
    scores = runtime["signal"].materialize_scores(axis, gate, runtime).sort(KEYS)
    missing = set(SCORES) - set(scores.columns)
    if missing:
        raise ValueError(f"score leaves missing required fields: {sorted(missing)}")
    return scores


def score_fingerprints(scores: pl.DataFrame) -> dict[str, str]:
    missing = set(SCORES) - set(scores.columns)
    if missing:
        raise ValueError(f"score frame missing required fields: {sorted(missing)}")
    ordered = scores.sort(KEYS)
    labels = json.dumps(
        ordered.select(*KEYS).to_dicts(), sort_keys=True, default=str, separators=(",", ":")
    ).encode()
    fingerprints = {}
    for field in SCORES:
        values = ordered[field].to_numpy()
        value_hash = runtime_array_digest(values)
        fingerprints[field] = hashlib.sha256(labels + b"\0" + value_hash.encode()).hexdigest()
    return fingerprints


def runtime_array_digest(values: Any) -> str:
    """Match R630's dtype/shape/value digest without importing it at module load."""
    import numpy as np

    array = np.asarray(values)
    digest = hashlib.sha256(str(array.dtype).encode() + str(array.shape).encode())
    digest.update(np.ascontiguousarray(array).tobytes())
    return digest.hexdigest()


def pricing_eligibility(
    membership: pl.DataFrame, prices: pl.DataFrame, scores: pl.DataFrame
) -> dict:
    """Count exact-date price usability; this is input coverage, not tradability."""
    missing = {field for field in SCORES if field not in scores.columns}
    if missing:
        raise ValueError(f"score frame missing required fields: {sorted(missing)}")
    required_prices = ("open", "high", "low", "close", "raw_close")
    missing_prices = set(required_prices) - set(prices.columns)
    if missing_prices:
        raise ValueError(f"price frame missing required fields: {sorted(missing_prices)}")
    price_flags = prices.select(
        *KEYS,
        *[
            (pl.col(field).is_finite().fill_null(False) & (pl.col(field) > 0)).alias(
                f"_valid_{field}"
            )
            for field in required_prices
        ],
    ).with_columns(
        pl.all_horizontal([pl.col(f"_valid_{field}") for field in required_prices]).alias(
            "_usable_price"
        )
    )
    joined = (
        membership.select(*KEYS)
        .join(price_flags.select(*KEYS, "_usable_price"), on=KEYS, how="left", validate="1:1")
        .join(scores.select(*KEYS, *SCORES), on=KEYS, how="left", validate="1:1")
    )
    usable = pl.col("_usable_price").fill_null(False)
    return {
        "price_usability_definition": "exact member-day row with finite positive open/high/low/close/raw_close; not an execution or tradability claim",
        "member_days": membership.height,
        "usable_price_member_days": int(joined.select(usable.sum()).item() or 0),
        "unusable_or_missing_price_member_days": int(joined.select((~usable).sum()).item() or 0),
        "finite_score_without_usable_price": {
            field: int(
                joined.select((pl.col(field).is_finite().fill_null(False) & ~usable).sum()).item()
                or 0
            )
            for field in SCORES
        },
        "finite_score_with_usable_price": {
            field: int(
                joined.select((pl.col(field).is_finite().fill_null(False) & usable).sum()).item()
                or 0
            )
            for field in SCORES
        },
    }


def coverage_report(membership: pl.DataFrame, scores: pl.DataFrame) -> dict:
    scored = membership.select(*KEYS).join(
        scores.select(*KEYS, *[column for column in SCORES if column in scores.columns]),
        on=KEYS,
        how="left",
        validate="1:1",
    )
    fields = list(SCORES)
    missing = set(fields) - set(scored.columns)
    if missing:
        raise ValueError(f"score frame missing required fields: {sorted(missing)}")
    valid = {field: pl.col(field).is_finite().fill_null(False) for field in fields}
    by_day = scored.with_columns(
        pl.sum_horizontal([expr.cast(pl.Int8) for expr in valid.values()]).alias(
            "finite_score_fields"
        )
    )
    return {
        "member_days": membership.height,
        "score_rows": scores.height,
        "missing_score_rows": membership.join(scores.select(*KEYS), on=KEYS, how="anti").height,
        "finite_by_score": {
            field: int(scored.select(expr.sum()).item() or 0) for field, expr in valid.items()
        },
        "finite_score_field_distribution": by_day.group_by("finite_score_fields")
        .len()
        .sort("finite_score_fields")
        .to_dicts(),
        "daily_member_and_finite_counts": by_day.group_by("date")
        .agg(
            pl.len().alias("members"),
            pl.col("finite_score_fields").max().alias("max_finite_score_fields"),
            pl.col("finite_score_fields").min().alias("min_finite_score_fields"),
        )
        .sort("date")
        .to_dicts(),
    }


def build_inputs(root: Path) -> tuple[pl.DataFrame, pl.DataFrame, pl.DataFrame, dict]:
    """Build the read-only price/member/score inputs and their provenance."""
    root = root.resolve()
    dynamic, signal, r803 = _modules(root)
    runtime = signal._runtime(root)
    runtime["signal"] = signal
    # Reuse the established local input assembly and its explicit price source
    # priority; keep all data in memory and leave source partitions untouched.
    helpers, holder_panel, _ = dynamic._runtime_helpers(root)
    data = root / "data"
    from app.backtest.fundamentals import attach_fundamental_factors, load_fundamental_snapshot
    from app.data_quality.kline_partitions import NON_TRADING_DAY_PARTITIONS

    excluded = [item.date for item in NON_TRADING_DAY_PARTITIONS]
    membership = dynamic._unique(
        pl.read_parquet(data / "research/r381_membership/daily_snapshots.parquet")
        .select("symbol", pl.col("query_date").cast(pl.Date).alias("date"))
        .filter(pl.col("date").is_between(START, END) & ~pl.col("date").is_in(excluded)),
        "membership",
    )
    symbols = sorted(membership["symbol"].unique().to_list())
    supplement_path = data / "research/r797_membership_price_supplement/part.parquet"
    supplement = dynamic._scan(
        [supplement_path], (*dynamic.PRICE_FIELDS, *dynamic.DEPENDENCIES, "raw_high", "raw_low"), symbols
    )
    enriched_paths = sorted((data / "kline_daily_enriched").glob("date=*/part.parquet"))
    enriched = dynamic._scan(
        enriched_paths, (*dynamic.PRICE_FIELDS, *dynamic.DEPENDENCIES, "raw_high", "raw_low"), symbols
    )
    prices, source_report = dynamic.merge_prices(enriched, supplement)
    prices = prices.filter(~pl.col("date").is_in(excluded))
    market_paths = sorted((data / "kline_index_daily").glob("date=*/part.parquet"))
    market = dynamic._scan(market_paths, ("close",), ["000300.SH"]).select("date", "close")
    days = sorted(membership["date"].unique().to_list())
    original = dynamic._scan(
        sorted((root / dynamic.EXT_PATH).glob("date=*/part.parquet")), dynamic.CORE, symbols
    )
    dividend = helpers["_dividend_daily"](days, symbols)
    rebuilt = dynamic.rebuild_seven(prices, market, days, symbols, helpers, dividend=dividend)
    fixed = json.loads(
        (
            data / "factor_research/research/r630_fixed_current_universe_evaluation_result.json"
        ).read_text()
    )["metrics"]["universe"]["selected_symbols"]
    core = dynamic.assemble_core(membership, original, rebuilt, fixed=fixed)
    snapshot = load_fundamental_snapshot(data)
    if snapshot is not None:
        snapshot = snapshot.filter(pl.col("symbol").is_in(symbols))
    price_axis = membership.join(prices, on=KEYS, how="left", validate="1:1")
    raw = attach_fundamental_factors(
        price_axis, snapshot, ["roe_latest", "pb_latest", "ocf_ni", "accrual"]
    )
    for name, formula in signal.FORMULAS.items():
        path = data / f"user_data/custom_factors/{name}.json"
        if json.loads(path.read_text())["formula"] != formula:
            raise ValueError(f"frozen formula changed: {name}")
        compiled = runtime["dsl"].compile_formula_cached(formula)
        if not compiled.ok or compiled.frame_transform is None:
            raise ValueError(f"cannot compile formula: {name}")
        values = compiled.frame_transform(raw)
        raw = raw.with_columns(values[runtime["dsl"].FACTOR_COLUMN].alias(name))
    raw = raw.join(core.select(*KEYS, *dynamic.CORE), on=KEYS, how="left", validate="1:1")
    raw = raw.rename({name: f"ext_alt_hs300_{name}" for name in dynamic.CORE})
    holder_source = dynamic._holder_source(data / "research/r87_sina_holder_full", symbols)
    holder, _ = holder_panel(days, symbols, holder_source)
    raw = raw.join(holder, on=KEYS, how="left", validate="1:1")
    macro = runtime["r578"]._load_macro_frame(root).filter(pl.col("date") <= END)
    pairs = runtime["r578"].load_confirmed_pairs(root)
    _, gate, gate_changes = r803._gate_frames(macro, pairs, runtime)
    scores = score_member_days(raw, gate, membership, runtime)
    score_fp = score_fingerprints(scores)
    from app.factor_research.extended_parameter_data import versioned_ext_factor_dataset_root

    ext_root = versioned_ext_factor_dataset_root(data)
    if ext_root is None:
        raise FileNotFoundError("versioned extended-factor input dataset is unavailable")
    if ext_root.resolve() != (root / dynamic.EXT_PATH).resolve():
        raise ValueError("macro and stock factor datasets differ")
    dividend_paths = sorted((data / "research/r89_dividend_growth").glob("*.parquet"))
    if not dividend_paths or not market_paths:
        raise ValueError("missing dividend or price index inputs")
    financial_paths = sorted((data / "financials").glob("*/part.parquet"))
    holder_dir = data / "research/r87_sina_holder_full"
    holder_paths = sorted(holder_dir.glob("*.parquet"))
    ext_paths = sorted(ext_root.glob("date=*/part.parquet"))
    formula_paths = [data / f"user_data/custom_factors/{name}.json" for name in signal.FORMULAS]
    source_info = {
        "price_source_priority": source_report,
        "macro_gate": "R803 _gate_frames past-252 finite-observation thresholds",
        "macro_gate_changes": gate_changes,
        "macro_source_range": {
            "start": macro["date"].min(),
            "end": macro["date"].max(),
            "rows": macro.height,
        },
        "extended_factor_dataset": ext_root.parent.name,
        "input_coverage": dynamic.coverage(
            membership,
            raw,
            (
                *[f"ext_alt_hs300_{name}" for name in dynamic.CORE],
                "uf_ep_roe_pb",
                "uf_cash_quality",
                "raw_close",
            ),
        ),
        "input_tree_bindings": {
            "enriched_prices": r803._tree_binding(root, enriched_paths),
            "extension_prices": r803._tree_binding(root, [supplement_path]),
            "dividend_r89": r803._tree_binding(root, dividend_paths),
            "price_index": r803._tree_binding(root, market_paths),
            "extended_factors_and_macro": r803._tree_binding(root, ext_paths),
            "financials": r803._tree_binding(root, financial_paths),
            "holders": r803._tree_binding(root, holder_paths),
        },
        "input_sha256": {
            str(path.relative_to(root)): dynamic._sha(path)
            for path in (
                data / "research/r381_membership/daily_snapshots.parquet",
                data / "research/r797_membership_price_supplement/part.parquet",
                data
                / "factor_research/research/r630_fixed_current_universe_evaluation_result.json",
                *formula_paths,
                root / dynamic.BUILDER,
                root / dynamic.HOLDER,
                root / "scripts/preflight_r802_dynamic_membership.py",
                root / "scripts/preflight_r802_signal_equivalence.py",
                root / "scripts/preflight_r803_real_inputs.py",
            )
        },
        "score_fingerprints_sha256": score_fp,
    }
    return prices, membership, scores, source_info


def build_report(root: Path) -> dict:
    root = root.resolve()
    prices, membership, scores, source_info = build_inputs(root)
    data = root / "data"
    fixed = json.loads(
        (
            data / "factor_research/research/r630_fixed_current_universe_evaluation_result.json"
        ).read_text()
    )["metrics"]["universe"]["selected_symbols"]
    pricing = pricing_eligibility(membership, prices, scores)
    return {
        "research_id": "R802",
        "scope": "historical_member_daily_scores_only",
        "status": "unfrozen_read_only_preflight",
        "window": {"start": START, "end": END},
        "membership_type": "R381 reconstruction_proxy",
        "scores": list(SCORES),
        "score_coverage": coverage_report(membership, scores),
        "score_coverage_by_group": {
            "fixed283": coverage_report(
                membership.filter(pl.col("symbol").is_in(fixed)),
                scores.filter(pl.col("symbol").is_in(fixed)),
            ),
            "extension139": coverage_report(
                membership.filter(~pl.col("symbol").is_in(fixed)),
                scores.filter(~pl.col("symbol").is_in(fixed)),
            ),
        },
        "input_coverage": source_info["input_coverage"],
        "pricing_eligibility": pricing,
        "source_information": source_info,
        "score_fingerprints_sha256": score_fingerprints(scores),
        "daily_ranking": "all ranking, residualization and scoring leaves receive only that date's R381 members",
        "macro": "R707 trailing 252 finite observations from R803 _gate_frames; macro vintage remains reconstruction_proxy, not strict PIT",
        "forward_or_portfolio_returns_computed": False,
        "ic_computed": False,
        "backtests_run": 0,
        "signal_matrix_run": False,
        "orders_generated": False,
        "active_version": None,
        "limitations": [
            "R381 is reconstruction_proxy, not verified publication-time membership.",
            "Financial, holder and reconstructed factor histories retain source timing limitations.",
            "This score-only check does not evaluate dynamic entry/exit or member-removal holdings.",
            "No R794 asset-turnover factor is included; its current source loader is fixed-283.",
            "R707 past-252 calibration fixes the original full-training threshold look-ahead; macro input vintages remain reconstruction_proxy.",
        ],
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--output", type=Path, help="new direct /tmp JSON only")
    args = parser.parse_args(argv)
    output = args.output.resolve() if args.output else None
    if output is not None and (
        output.parent != Path("/tmp").resolve() or output.exists() or output.is_symlink()
    ):
        raise ValueError("output must be a new direct /tmp file")
    report = build_report(args.root)
    payload = json.dumps(report, ensure_ascii=False, indent=2, default=str, allow_nan=False) + "\n"
    if output is None:
        print(payload, end="")
    else:
        with output.open("x", encoding="utf-8") as handle:
            handle.write(payload)
        print(
            json.dumps(
                {
                    "status": report["status"],
                    "score_coverage": report["score_coverage"]["member_days"],
                }
            )
        )


if __name__ == "__main__":
    main()
