#!/usr/bin/env python3
"""R584: portfolio-level incremental test for the two financial-turnover factors.

This is a diagnostic portfolio simulation, not a project-formal backtest.  It
reuses the published R581/R583A panel and train-sign logic, the R578 portfolio
execution/cost setup, and the R554 comparison/benchmark helpers.  The only new
research path is the 80/20 composite construction and its window-level
incremental-return test.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.backtest import stats_v2  # noqa: E402
from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)

RESEARCH_ID = "R584"
# The executable research-contract enum calls this diagnostic_simulation.  The
# repository's conformance audit uses the legacy label diagnostic_custom_simulation
# for the same non-formal, self-written portfolio path.
RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_CLASSIFICATION = "diagnostic_custom_simulation"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r584_financial_turnover_portfolio_preregistration.json"
)
RUNNER = "scripts/research_r584_financial_turnover_portfolio.py"

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r584_financial_turnover_portfolio_result.json"
MARKDOWN = RESEARCH / "r584_financial_turnover_portfolio_result.md"
CURVES_CSV = RESEARCH / "r584_financial_turnover_portfolio_curves.csv"

V4_ID = "alt_hs300_v4_2026_12_04"
V4_ROOT = DATA / "ext_data" / V4_ID
V4_TIMESERIES = V4_ROOT / "timeseries"
MEMBERSHIP = RESEARCH / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet"
INDUSTRY = RESEARCH / "r526_unified_pit_bundle_window" / "industry_history.parquet"
R581_RESULT = RESEARCH / "r581_untested_factor_screen_result.json"
R583A_RESULT = RESEARCH / "r583a_financial_turnover_screen_result.json"
R583A_PREREG = RESEARCH / "r583a_financial_turnover_screen_preregistration.json"
R578_RESULT = RESEARCH / "r578_macro_gated_portfolio_result.json"
R578_PREREG = RESEARCH / "r578_macro_gated_portfolio_preregistration.json"
R581_RUNNER = ROOT / "scripts" / "research_r581_untested_factor_screen.py"
R583_RUNNER = ROOT / "scripts" / "research_r583_financial_turnover_screen.py"
R578_RUNNER = ROOT / "scripts" / "research_r578_macro_gated_portfolio.py"

START = date(2022, 5, 5)
TRAIN_END = date(2024, 12, 31)
VALIDATION_START = date(2025, 1, 1)
VALIDATION_END = date(2025, 10, 13)
RECENT_START = date(2025, 10, 14)
END = date(2026, 11, 5)

WINDOWS: dict[str, tuple[date, date]] = {
    "train": (START, TRAIN_END),
    "validation": (VALIDATION_START, VALIDATION_END),
    "recent": (RECENT_START, END),
}
COSTS = ("2x", "3x")
BASE_WEIGHT = 0.8
INCREMENTAL_WEIGHT = 0.2
NW_LAG = 20
INITIAL_CAPITAL = 1_000_000.0

CANDIDATES = ("inventory_turnover_ttm", "receivable_turnover_ttm")
VARIANTS: dict[str, dict[str, Any]] = {
    "variant_a_inventory": {
        "label": "Variant A: stable7 80% + inventory_turnover_ttm 20%",
        "weights": {"inventory_turnover_ttm": 0.20},
    },
    "variant_b_receivable": {
        "label": "Variant B: stable7 80% + receivable_turnover_ttm 20%",
        "weights": {"receivable_turnover_ttm": 0.20},
    },
    "variant_c_combined": {
        "label": "Variant C: stable7 80% + inventory 10% + receivable 10%",
        "weights": {
            "inventory_turnover_ttm": 0.10,
            "receivable_turnover_ttm": 0.10,
        },
    },
}


def _load_module(name: str) -> Any:
    path = ROOT / "scripts" / f"{name}.py"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


R581 = _load_module("research_r581_untested_factor_screen")
R583 = _load_module("research_r583_financial_turnover_screen")
R578 = _load_module("research_r578_macro_gated_portfolio")
R554 = _load_module("research_r554_industry_neutral_confirmation")
R547 = _load_module("research_r547_incremental_factor_screen")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _bytes_sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


_TREE_HASH_CACHE: dict[str, str] = {}


def _tree_sha256(root: Path) -> str:
    key = str(root.resolve())
    if key not in _TREE_HASH_CACHE:
        _TREE_HASH_CACHE[key] = R583._tree_sha256(root)
    return _TREE_HASH_CACHE[key]


def verify_sidecar(path: Path) -> str:
    return R583.verify_sidecar(path)


def _write_immutable(path: Path, raw: bytes) -> None:
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        raise FileExistsError(f"immutable research artifact already exists: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
    path.with_name(path.name + ".sha256").write_text(
        f"{hashlib.sha256(raw).hexdigest()}  {path.name}\n", encoding="ascii"
    )


def _input_paths() -> dict[str, Path]:
    return {
        "membership": MEMBERSHIP,
        "industry": INDUSTRY,
        "r581_result": R581_RESULT,
        "r583a_result": R583A_RESULT,
        "r583a_preregistration": R583A_PREREG,
        "r578_result": R578_RESULT,
        "r578_preregistration": R578_PREREG,
        "r581_runner": R581_RUNNER,
        "r583_runner": R583_RUNNER,
        "r578_runner": R578_RUNNER,
    }


def _input_hashes() -> dict[str, str]:
    hashes = {name: sha256(path) for name, path in _input_paths().items()}
    hashes["v4_dataset"] = _tree_sha256(V4_ROOT)
    return hashes


def factor_specs() -> dict[str, dict[str, Any]]:
    specs = R583.factor_specs()
    return {fid: specs[fid] for fid in CANDIDATES}


def _known_limits() -> list[str]:
    return [
        "This is a diagnostic portfolio simulation; it is not a project_formal backtest and does not establish tradability, capacity, or production readiness.",
        "The v4 extension dataset is an internal research input, not an active extension configuration; active_version remains null.",
        "The r526 PIT membership is reconstructed rather than a provider publication snapshot. Clean K-line coverage contains only 301 symbols and the effective cross-section is median 248/300 in the R578/R584 window, so survivorship-related overstatement remains.",
        "The five full-market K-line snapshot dates are universe-normalised to r526 PIT membership; the non-trading 2026-10-15 partition is dropped. The v4 dataset has no 2026-10-15 partition.",
        "Candidate orientation is fixed from the training window only; validation and recent observations are out-of-sample reporting and do not change the train sign.",
        "The primary candidate gate uses train-window daily variant-minus-baseline returns with Newey-West lag 20 and BH-FDR across the three variants; validation/recent p-values are diagnostic and are not used for selection.",
        "Variant score construction renormalises available weights: a missing financial field falls back to the available stable7/candidate components rather than imputing a future value.",
        "The benchmark used for the primary annual excess is the PIT-membership HS300 equal-weight return; the HS300 index excess is also reported as a secondary benchmark.",
        "Each train/validation/recent window is run as a separate portfolio restart; the stitched full p-values are descriptive and are not a continuous full-period hold-back test.",
        "Only 2x baseline and 3x stress costs are run. No 5x warning run, GBM suite, parameter search, order, paper target, or active version is produced.",
        "The two financial factors were already rejected at the R583A IC layer (inventory validation IC negative; receivable train IC and incremental gate failed). R584 asks only whether a 20% portfolio sleeve changes portfolio metrics.",
    ]


def scientific_design() -> dict[str, Any]:
    return {
        "question": (
            "Does adding a 20% sleeve of inventory_turnover_ttm, "
            "receivable_turnover_ttm, or their 10%+10% combination to the "
            "stable7 portfolio improve train-window portfolio return and risk "
            "relative to the stable7 baseline under the R578 execution/cost protocol?"
        ),
        "hypothesis": (
            "If either financial-turnover factor carries information not "
            "captured by stable7, its portfolio sleeve should show a positive "
            "train-window annual-excess delta with Newey-West p <= 0.20 and "
            "BH-FDR q <= 0.20 while remaining reasonably distinct from stable7."
        ),
        "audit_research_classification": RESEARCH_CLASSIFICATION,
        "contract_research_type": RESEARCH_TYPE,
        "classification_note": (
            "The executable ResearchResultEnvelope enum uses diagnostic_simulation; "
            "the legacy conformance label for this non-formal portfolio path is "
            "diagnostic_custom_simulation."
        ),
        "candidates": list(CANDIDATES),
        "candidate_specs": factor_specs(),
        "variants": {
            variant_id: {
                **variant,
                "weights_total": round(BASE_WEIGHT + sum(variant["weights"].values()), 8),
            }
            for variant_id, variant in VARIANTS.items()
        },
        "weights": {
            "stable7": BASE_WEIGHT,
            "candidate_sleeve_total": INCREMENTAL_WEIGHT,
            "missing_component_policy": "renormalise available weights; never impute a factor value",
        },
        "data_source": {
            "dataset_id": V4_ID,
            "path": str(V4_ROOT.relative_to(ROOT)),
            "mode": "timeseries_hive_partitioned_parquet",
            "value_column_count": 111,
            "membership": str(MEMBERSHIP.relative_to(ROOT)),
            "industry": str(INDUSTRY.relative_to(ROOT)),
        },
        "windows": {
            "start": str(START),
            "train_end": str(TRAIN_END),
            "validation_start": str(VALIDATION_START),
            "validation_end": str(VALIDATION_END),
            "recent_start": str(RECENT_START),
            "end": str(END),
        },
        "execution": {
            "matching": "open_t+1",
            "max_positions": R578.MAX_POSITIONS,
            "max_hold_days": R578.MAX_HOLD_DAYS,
            "stop_loss": R578.STOP_LOSS,
            "industry_cap": R578.INDUSTRY_CAP,
            "cost_multiplier": 2,
            "cost_stress_multiplier": 3,
            "leverage": "none",
            "max_exposure_pct": 1.0,
            "initial_capital": INITIAL_CAPITAL,
            "benchmark": "hs300_equal_weight_pit",
            "secondary_benchmark": "hs300_index_000300_sh",
            "excess_definition": (
                "annualize(strategy total return - equal-weight benchmark total return), "
                "matching R578/R554 arithmetic excess"
            ),
        },
        "orientation_protocol": {
            "rule": "train_sign",
            "train_window": [str(START), str(TRAIN_END)],
            "validation_and_recent_used_for_orientation": False,
            "sign_source": "R581._evaluate_candidate + v4 financial panel; cross-checked against R583A train_sign",
        },
        "incremental_test": {
            "series": "daily variant return minus stable7 baseline return, aligned by date",
            "newey_west_lag": NW_LAG,
            "p_value": "two_sided_normal_from_newey_west_t",
            "multiple_testing": "benjamini_hochberg_across_three_variants_per_window",
            "primary_selection_window": "train",
            "validation_and_recent": "out_of_sample_reporting_only",
        },
        "gates": {
            "max_incremental_p": R581.MAX_INCREMENTAL_P,
            "max_fdr_q": R581.MAX_FDR_Q,
            "max_stable7_correlation": R581.MAX_STABLE7_CORRELATION,
            "delta_annual_excess_positive": True,
            "primary_window": "train",
            "candidate_pass_rule": (
                "train incremental p <= 0.20 AND train BH-FDR q <= 0.20 AND "
                "train annual-excess delta > 0 AND stable7 correlation <= 0.85"
            ),
            "stress_3x_is_diagnostic": True,
            "recent_is_diagnostic_only": True,
            "known_limits": _known_limits(),
        },
        "data_integrity": {
            "quarantined_partitions": list(R581.QUARANTINED_PARTITIONS),
            "dropped_partitions": list(R581.DROPPED_PARTITIONS),
            "full_market_snapshot_dates": list(R581.FULL_MARKET_SNAPSHOT_DATES),
            "snapshot_handling": (
                "full-market snapshots are universe-normalised to r526 PIT "
                "membership; the non-trading partition is dropped before the "
                "forward-return calendar is built"
            ),
        },
        "standard_validation": {
            "schema_version": 1,
            "suite_version": "v1",
            "gbm": {
                "required": False,
                "status": "not_applicable",
                "reason": "Diagnostic portfolio simulation; no GBM claim is made in this increment test.",
            },
            "parameter_mc": {
                "required": False,
                "status": "not_applicable",
                "reason": "Variant weights are frozen before execution; no parameter search is run.",
            },
        },
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }


def freeze_preregistration(root: Path = ROOT) -> Path:
    root = Path(root)
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        raise FileExistsError(f"R584 preregistration already exists: {PREREG}")
    design = scientific_design()
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": design["question"],
        "hypothesis": design["hypothesis"],
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "data_source": f"project_data_{V4_ID}_with_r526_pit_membership",
        "input_hashes": _input_hashes(),
        "parameters": design,
        "sample": design["windows"],
        "execution": {
            "matching": design["execution"]["matching"],
            "cost_multiplier": design["execution"]["cost_multiplier"],
            "cost_stress_multiplier": design["execution"]["cost_stress_multiplier"],
            "leverage": design["execution"]["leverage"],
            "max_exposure_pct": design["execution"]["max_exposure_pct"],
        },
        "gates": design["gates"],
        "falsification_checks": [
            "direction_is_fitted_on_train_window_only",
            "validation_and_recent_not_used_for_orientation",
            "candidate_gate_uses_train_incremental_p_and_bh_fdr_q",
            "candidate_gate_requires_positive_train_annual_excess_delta",
            "stress_3x_is_reported_but_not_used_for_selection",
            "no_5x_warning_run",
            "no_active_version_orders_or_paper_targets",
            "quarantined_partitions_declared",
            "source_result_hashes_bound_at_publication",
        ],
        "output_policy": design["output_policy"],
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    # Validate before writing so a malformed preregistration never becomes frozen.
    ResearchPreregistration.model_validate(payload)
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    _write_immutable(PREREG, raw)
    return PREREG


def _verify_binding(root: Path = ROOT) -> None:
    root = Path(root)
    prereg_path = root / RESEARCH_PREREGISTRATION
    prereg = json.loads(prereg_path.read_text(encoding="utf-8"))
    verify_sidecar(prereg_path)
    if prereg["runner_sha256"] != sha256(Path(__file__).resolve()):
        raise RuntimeError("R584 runner hash no longer matches preregistration")
    for name, expected in _input_hashes().items():
        if expected != prereg["input_hashes"].get(name):
            raise RuntimeError(f"R584 input changed: {name}")
    if set(prereg["parameters"]["candidates"]) != set(CANDIDATES):
        raise RuntimeError("R584 candidate set changed")
    if set(prereg["parameters"]["variants"]) != set(VARIANTS):
        raise RuntimeError("R584 variant set changed")


def _source_result_hashes() -> dict[str, str]:
    return {
        "r583a": sha256(R583A_RESULT),
        "r581": sha256(R581_RESULT),
        "r578": sha256(R578_RESULT),
    }


def _standard_validation_receipt() -> dict[str, Any]:
    receipt = build_standard_validation_receipt(
        {
            "status": "not_applicable",
            "reason": "Diagnostic portfolio simulation; no GBM standard-validation claim.",
        },
        {
            "status": "not_applicable",
            "reason": "Variant weights are frozen before execution; no parameter search.",
        },
        artifacts=[],
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"R584 standard validation failed: {checked['errors']}")
    return receipt


def _verify_source_sidecars() -> None:
    for path in (R581_RESULT, R583A_RESULT, R578_RESULT):
        verify_sidecar(path)


def _load_r583a_rows() -> dict[str, dict[str, Any]]:
    verify_sidecar(R583A_RESULT)
    payload = json.loads(R583A_RESULT.read_text(encoding="utf-8"))
    rows = (payload.get("metrics") or {}).get("candidates") or {}
    out: dict[str, dict[str, Any]] = {}
    for fid in CANDIDATES:
        row = rows.get(fid)
        if not isinstance(row, dict):
            raise RuntimeError(f"R583A result is missing candidate {fid}")
        out[fid] = row
    return out


def _build_evaluation_panel(
    membership: pl.DataFrame,
    prices: pl.DataFrame,
) -> pl.DataFrame:
    factor_panel = R583._build_factor_panel(prices)
    panel = factor_panel.join(membership, on=["symbol", "date"], how="inner").sort(
        ["date", "symbol"]
    )
    panel = panel.filter((pl.col("date") >= START) & (pl.col("date") <= END))
    if panel.height == 0:
        raise RuntimeError("R584 evaluation panel is empty")
    widths = panel.group_by("date").len()["len"]
    if int(widths.max()) > 300:
        raise RuntimeError(f"R584 daily cross-section exceeds 300 rows: {int(widths.max())}")
    return panel


def _v4_evidence() -> dict[str, Any]:
    paths = sorted(V4_TIMESERIES.glob("date=*/part.parquet"))
    if not paths:
        raise FileNotFoundError(V4_TIMESERIES)
    partition_dates = [path.parent.name.removeprefix("date=") for path in paths]
    schema = pl.scan_parquet(
        str(V4_TIMESERIES / "date=*" / "part.parquet"), hive_partitioning=True
    ).collect_schema().names()
    value_columns = [name for name in schema if name not in {"symbol", "date"}]
    if len(value_columns) != 111:
        raise RuntimeError(f"R584 v4 value-column count changed: {len(value_columns)} != 111")
    if "2026-10-15" in partition_dates:
        raise RuntimeError("R584 v4 unexpectedly contains the non-trading 2026-10-15 partition")
    return {
        "partition_count": len(paths),
        "value_column_count": len(value_columns),
        "has_2026_10_15_partition": False,
        "first_partition": partition_dates[0],
        "last_partition": partition_dates[-1],
    }


def _candidate_percentile_frames(
    panel: pl.DataFrame,
    candidate_rows: dict[str, dict[str, Any]],
) -> dict[str, pl.DataFrame]:
    frames: dict[str, pl.DataFrame] = {}
    for fid in CANDIDATES:
        sign = float(candidate_rows[fid]["train_sign"])
        raw = R581._raw_panel(panel, fid)
        directional = R581._direction_adjust(raw, sign)
        frames[fid] = directional.select(
            "symbol",
            "date",
            pl.col("_candidate_pct_directional").alias(fid),
        )
        if frames[fid].group_by(["symbol", "date"]).len().filter(pl.col("len") > 1).height:
            raise RuntimeError(f"R584 duplicate candidate rows: {fid}")
    return frames


def _weighted_score_expr(components: list[tuple[str, float]]) -> pl.Expr:
    numerator = pl.lit(0.0, dtype=pl.Float64)
    denominator = pl.lit(0.0, dtype=pl.Float64)
    for column, weight in components:
        valid = pl.col(column).is_not_null() & pl.col(column).is_finite()
        numerator = numerator + pl.when(valid).then(pl.col(column) * weight).otherwise(0.0)
        denominator = denominator + pl.when(valid).then(pl.lit(weight)).otherwise(0.0)
    return pl.when(denominator > 0.0).then((numerator / denominator) * 100.0).otherwise(None)


def _build_score_panels(
    base: pl.DataFrame,
    candidate_frames: dict[str, pl.DataFrame],
) -> tuple[dict[str, pl.DataFrame], dict[str, Any]]:
    work = base.filter((pl.col("date") >= START) & (pl.col("date") <= END)).select(
        "symbol", "date", "_base_pct"
    )
    if work.group_by(["symbol", "date"]).len().filter(pl.col("len") > 1).height:
        raise RuntimeError("R584 stable7 base has duplicate symbol/date rows")
    for fid in CANDIDATES:
        work = work.join(candidate_frames[fid], on=["symbol", "date"], how="left")
    work = work.with_columns(
        (pl.col("_base_pct") * 100.0).alias("core_score")
    )

    panels: dict[str, pl.DataFrame] = {}
    baseline = work.select(
        "symbol",
        "date",
        pl.col("core_score").alias("score"),
        "core_score",
    ).sort(["date", "symbol"])
    panels["stable7"] = baseline

    coverage: dict[str, Any] = {
        "rows": work.height,
        "stable7_non_null": int(work["_base_pct"].is_not_null().sum()),
        "candidates": {},
        "variants": {},
    }
    for fid in CANDIDATES:
        coverage["candidates"][fid] = {
            "non_null_rows": int(work[fid].is_not_null().sum()),
            "coverage": round(
                float(work[fid].is_not_null().sum()) / float(work.height), 8
            ) if work.height else 0.0,
        }

    for variant_id, variant in VARIANTS.items():
        components: list[tuple[str, float]] = [("_base_pct", BASE_WEIGHT)]
        for fid, weight in variant["weights"].items():
            components.append((fid, float(weight)))
        score = _weighted_score_expr(components)
        panel = work.select(
            "symbol",
            "date",
            score.alias("score"),
            "core_score",
        ).sort(["date", "symbol"])
        if panel.height == 0:
            raise RuntimeError(f"R584 variant panel is empty: {variant_id}")
        non_null = int(panel["score"].is_not_null().sum())
        coverage["variants"][variant_id] = {
            "rows": panel.height,
            "score_non_null": non_null,
            "score_coverage": round(non_null / panel.height, 8) if panel.height else 0.0,
            "candidate_rows_available": {
                fid: int(work[fid].is_not_null().sum()) for fid in variant["weights"]
            },
        }
        panels[variant_id] = panel
    return panels, coverage


def _combined_correlation(
    base: pl.DataFrame,
    candidate_frames: dict[str, pl.DataFrame],
) -> float | None:
    work = base.filter((pl.col("date") >= START) & (pl.col("date") <= END)).select(
        "symbol", "date", "_base_pct"
    )
    for fid in CANDIDATES:
        work = work.join(candidate_frames[fid], on=["symbol", "date"], how="left")
    avail = [pl.col(fid) for fid in CANDIDATES]
    count = pl.sum_horizontal([value.is_not_null().cast(pl.Int8) for value in avail])
    combined = pl.sum_horizontal([value.fill_null(0.0) for value in avail]) / count
    work = work.with_columns(
        pl.when(count > 0).then(combined).otherwise(None).alias("_candidate_pct")
    ).filter(pl.col("_candidate_pct").is_not_null() & pl.col("_base_pct").is_not_null())
    if work.height == 0:
        return None
    _, correlations = R581.pairwise_cross_sectional_correlation(
        work,
        {"stable7": "_base_pct", "candidate": "_candidate_pct"},
        minimum_symbols=R581.MINIMUM_CROSS_SECTION,
    )
    corr = correlations.get("stable7|candidate") or correlations.get("candidate|stable7") or {}
    if corr.get("mean_abs") is None:
        return None
    return round(abs(float(corr["mean_abs"])), 6)


def _curve_returns(curve: list[dict[str, Any]]) -> dict[str, float]:
    return R554._curve_returns(curve)


def _paired_daily_delta(
    variant_run: dict[str, Any],
    baseline_run: dict[str, Any],
) -> list[float]:
    variant = _curve_returns(variant_run["curve"])
    baseline = _curve_returns(baseline_run["curve"])
    common = sorted(set(variant).intersection(baseline))
    return [float(variant[day] - baseline[day]) for day in common]


def _increment_stats(values: list[float]) -> dict[str, Any]:
    if len(values) <= NW_LAG + 2:
        return {
            "n_dates": len(values),
            "mean_daily_delta": None,
            "nw_t": None,
            "p_value": None,
        }
    nw = stats_v2.newey_west_t(values, lag=NW_LAG)
    if nw is None:
        return {
            "n_dates": len(values),
            "mean_daily_delta": None,
            "nw_t": None,
            "p_value": None,
        }
    t_stat = float(nw[0])
    return {
        "n_dates": len(values),
        "mean_daily_delta": round(float(nw[1]), 10),
        "nw_t": round(t_stat, 8),
        "p_value": round(float(stats_v2.normal_two_sided_p(t_stat)), 10),
    }


def _turnover(run: dict[str, Any], observations: int) -> float:
    years = observations / 252.0
    if years <= 0:
        return 0.0
    entry_value = sum(
        abs(float(trade.get("entry_value") or 0.0))
        for trade in run.get("trades", [])
        if isinstance(trade, dict)
    )
    return round(entry_value / INITIAL_CAPITAL / years, 10)


def _curve_summary(run: dict[str, Any]) -> dict[str, Any]:
    curve = run.get("curve") or []
    values = [float(row["value"]) for row in curve if isinstance(row.get("value"), (int, float))]
    return {
        "curve_sha256": _bytes_sha256(
            json.dumps(curve, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        ),
        "curve_points": len(curve),
        "equity_first": round(values[0], 10) if values else None,
        "equity_last": round(values[-1], 10) if values else None,
    }


def _run_metrics(
    run: dict[str, Any],
    *,
    hs300: dict[str, float],
    equal_weight: dict[str, float],
    label: str,
) -> dict[str, Any]:
    comparison = R554._period_comparison(run, hs300, equal_weight)
    observations = int(comparison["returns_observations"])
    stats = run["stats"]
    annual_excess_ew = R578._annualize(float(comparison["excess_equal_weight"]), observations)
    annual_excess_index = R578._annualize(float(comparison["excess_hs300"]), observations)
    annual_return = float(stats.get("annual_return") or 0.0)
    sharpe = float(stats.get("sharpe") or 0.0)
    vol_proxy = annual_return / sharpe if sharpe > 0 else None
    return {
        "label": label,
        "start": run["start"],
        "end": run["end"],
        "cost": run["cost"],
        "observations": observations,
        "total_return": round(float(stats.get("total_return") or 0.0), 10),
        "annual_return": round(annual_return, 10),
        "annual_excess_equal_weight": round(annual_excess_ew, 10),
        "annual_excess_hs300": round(annual_excess_index, 10),
        "excess_sharpe_equal_weight": (
            round(annual_excess_ew / vol_proxy, 10) if vol_proxy and vol_proxy > 0 else None
        ),
        "sharpe": round(sharpe, 10),
        "max_drawdown": round(float(stats.get("max_drawdown") or 0.0), 10),
        "turnover": _turnover(run, observations),
        "trade_count": int(run.get("trade_count") or 0),
        "avg_exposure": round(float(stats.get("avg_exposure") or 0.0), 10),
        "comparison": {
            key: comparison[key]
            for key in (
                "strategy_return",
                "hs300_return",
                "equal_weight_hs300_return",
                "excess_hs300",
                "excess_equal_weight",
                "curve_sha256",
                "returns_observations",
            )
        },
        **_curve_summary(run),
        "execution_evidence": run.get("formal_evidence"),
    }


def _delta_metrics(variant: dict[str, Any], baseline: dict[str, Any]) -> dict[str, Any]:
    return {
        "annual_excess_equal_weight": round(
            variant["annual_excess_equal_weight"] - baseline["annual_excess_equal_weight"], 10
        ),
        "annual_excess_hs300": round(
            variant["annual_excess_hs300"] - baseline["annual_excess_hs300"], 10
        ),
        "annual_return": round(variant["annual_return"] - baseline["annual_return"], 10),
        "sharpe": round(variant["sharpe"] - baseline["sharpe"], 10),
        "max_drawdown": round(variant["max_drawdown"] - baseline["max_drawdown"], 10),
        "turnover": round(variant["turnover"] - baseline["turnover"], 10),
        "trade_count": int(variant["trade_count"] - baseline["trade_count"]),
    }


def _assign_window_qvalues(
    increments: dict[str, dict[str, Any]],
    *,
    window: str,
    cost: str,
) -> None:
    pvals = [
        (increments[variant_id].get(window, {}).get(cost, {}).get("p_value"))
        for variant_id in VARIANTS
    ]
    qvals = stats_v2.bh_fdr_qvalues(pvals)
    for variant_id, qvalue in zip(VARIANTS, qvals, strict=True):
        increments[variant_id].setdefault(window, {}).setdefault(cost, {})["q_value"] = (
            round(float(qvalue), 10) if qvalue is not None else None
        )


def _build_increment_tests(
    runs: dict[tuple[str, str, str], dict[str, Any]],
) -> dict[str, Any]:
    increments: dict[str, dict[str, Any]] = {variant_id: {} for variant_id in VARIANTS}
    for cost in COSTS:
        for window in WINDOWS:
            for variant_id in VARIANTS:
                values = _paired_daily_delta(
                    runs[(variant_id, window, cost)],
                    runs[("stable7", window, cost)],
                )
                increments[variant_id].setdefault(window, {})[cost] = _increment_stats(values)
        for window in WINDOWS:
            _assign_window_qvalues(increments, window=window, cost=cost)

    # Descriptive stitched full-series p/q: concatenate non-overlapping window deltas.
    stitched: dict[str, dict[str, Any]] = {variant_id: {} for variant_id in VARIANTS}
    for cost in COSTS:
        for variant_id in VARIANTS:
            values: list[float] = []
            for window in WINDOWS:
                values.extend(
                    _paired_daily_delta(
                        runs[(variant_id, window, cost)],
                        runs[("stable7", window, cost)],
                    )
                )
            stitched[variant_id][cost] = _increment_stats(values)
        pvals = [stitched[variant_id][cost].get("p_value") for variant_id in VARIANTS]
        qvals = stats_v2.bh_fdr_qvalues(pvals)
        for variant_id, qvalue in zip(VARIANTS, qvals, strict=True):
            stitched[variant_id][cost]["q_value"] = (
                round(float(qvalue), 10) if qvalue is not None else None
            )
    return {"windows": increments, "stitched_full": stitched}


def _sign_and_correlation_evidence(
    candidate_rows: dict[str, dict[str, Any]],
    combined_corr: float | None,
) -> dict[str, Any]:
    out = {
        fid: {
            "train_sign": int(candidate_rows[fid]["train_sign"]),
            "train_ic_unsigned": candidate_rows[fid].get("train_ic_unsigned"),
            "train_ic": candidate_rows[fid].get("train_ic"),
            "validation_ic": candidate_rows[fid].get("validation_ic"),
            "recent_ic": candidate_rows[fid].get("recent_ic"),
            "correlation_to_stable7": candidate_rows[fid].get("correlation_to_stable7"),
            "coverage": candidate_rows[fid].get("coverage"),
            "incremental_train": (candidate_rows[fid].get("incremental") or {}).get("train"),
        }
        for fid in CANDIDATES
    }
    out["variant_c_combined_correlation_to_stable7"] = combined_corr
    return out


def _variant_gate(
    variant_id: str,
    *,
    increments: dict[str, Any],
    deltas: dict[str, Any],
    correlation: float | None,
) -> dict[str, Any]:
    train_2x = increments["windows"][variant_id]["train"]["2x"]
    delta_2x = deltas["train"]["2x"]["annual_excess_equal_weight"]
    delta_3x = deltas["train"]["3x"]["annual_excess_equal_weight"]
    checks = {
        "train_incremental_p_le_0_20": (
            train_2x.get("p_value") is not None and float(train_2x["p_value"]) <= R581.MAX_INCREMENTAL_P
        ),
        "train_fdr_q_le_0_20": (
            train_2x.get("q_value") is not None and float(train_2x["q_value"]) <= R581.MAX_FDR_Q
        ),
        "train_delta_annual_excess_positive": float(delta_2x) > 0.0,
        "stable7_corr_le_0_85": (
            correlation is None or float(correlation) <= R581.MAX_STABLE7_CORRELATION
        ),
    }
    candidate_pass = all(checks.values())
    return {
        "checks": checks,
        "candidate_pass": candidate_pass,
        "status": "candidate_pass" if candidate_pass else "reject",
        "train_p_value_2x": train_2x.get("p_value"),
        "train_q_value_2x": train_2x.get("q_value"),
        "train_delta_annual_excess_2x": delta_2x,
        "train_delta_annual_excess_3x_stress": delta_3x,
        "stress_3x_delta_positive": float(delta_3x) > 0.0,
        "notes": "Gate uses train-window p/q and annual-excess delta; validation/recent are reporting-only.",
    }


def _summary_csv(
    baseline: dict[str, Any],
    variants: dict[str, Any],
) -> bytes:
    rows: list[dict[str, Any]] = []
    portfolios = {"stable7": baseline}
    portfolios.update(variants)
    for portfolio_id, by_window in portfolios.items():
        for window in ("train", "validation", "recent"):
            by_cost = by_window[window]
            for cost, run in by_cost.items():
                rows.append(
                    {
                        "portfolio": portfolio_id,
                        "window": window,
                        "cost": cost,
                        "start": run["start"],
                        "end": run["end"],
                        "observations": run["observations"],
                        "equity_first": run["equity_first"],
                        "equity_last": run["equity_last"],
                        "total_return": run["total_return"],
                        "annual_return": run["annual_return"],
                        "annual_excess_equal_weight": run["annual_excess_equal_weight"],
                        "annual_excess_hs300": run["annual_excess_hs300"],
                        "sharpe": run["sharpe"],
                        "max_drawdown": run["max_drawdown"],
                        "turnover": run["turnover"],
                        "trade_count": run["trade_count"],
                        "avg_exposure": run["avg_exposure"],
                        "curve_sha256": run["curve_sha256"],
                    }
                )
    return (pl.DataFrame(rows).write_csv() + "\n").encode("utf-8")


def _format_pct(value: Any) -> str:
    if value is None:
        return "n/a"
    return f"{float(value):+.2%}"


def _format_num(value: Any, digits: int = 4) -> str:
    if value is None:
        return "n/a"
    return f"{float(value):.{digits}f}"


def render_markdown(payload: dict[str, Any]) -> str:
    baseline = payload["metrics"]["baseline_windows"]
    variants = payload["metrics"]["variants"]
    deltas = payload["metrics"]["deltas_vs_stable7"]
    increments = payload["metrics"]["increment_tests"]
    lines = [
        "# R584 财务周转因子的组合层增量验证",
        "",
        f"> research_type=`{RESEARCH_TYPE}`（合同口径；conformance 旧标签 `{RESEARCH_CLASSIFICATION}`）",
        "> 仅诊断模拟，不是 `project_formal`；`active_version=null`，无订单、无纸面目标、无生产启用。",
        "> 主基准：r526 PIT HS300 等权；成本：2x 基线 / 3x stress；执行：open_t+1。",
        "",
        "## 结论",
        "",
        f"- 总研究结论：`{payload['conclusion']}`",
        f"- candidate_pass：{', '.join(payload['metrics']['passing_variants']) if payload['metrics']['passing_variants'] else '无'}",
        "- 各 variant 的 p/q 仅按 train 窗用于判定；validation/recent 仅报告，不改变方向或选择。",
        "- 本报告不写策略批准或交易建议，只记录实测结果。",
        "",
        "## 数据口径",
        "",
        f"- v4 数据集：`{V4_ROOT.relative_to(ROOT).as_posix()}`；value columns=111；tree sha256=`{payload['metrics']['inputs']['v4_dataset_sha256']}`。",
        f"- r526 PIT membership：`{MEMBERSHIP.relative_to(ROOT).as_posix()}`；行业：`{INDUSTRY.relative_to(ROOT).as_posix()}`。",
        "- 6 个污染分区已声明；v4 无 2026-10-15 分区；5 个全市场 K 线快照按 r526 当日名单归一。",
        f"- 评估面板 rows={payload['metrics']['evaluation']['panel_rows']}，dates={payload['metrics']['evaluation']['panel_dates']}，max daily cross-section={payload['metrics']['evaluation']['max_daily_cross_section']}。",
        "- 幸存者偏差：干净 K 线只覆盖 301 个 symbol，r526 窗口有效横截面 median=248/300；这是已知会高估组合结果的偏差。",
        "",
        "## 方向与相关系数",
        "",
        "| 因子 | train_sign | train IC | validation IC | recent IC | stable7 mean abs corr | 覆盖率 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for fid, row in payload["metrics"]["sign_and_correlation"].items():
        if not isinstance(row, dict) or "train_sign" not in row:
            continue
        cov = row.get("coverage") or {}
        lines.append(
            f"| `{fid}` | {row['train_sign']} | {_format_num(row.get('train_ic'))} "
            f"| {_format_num(row.get('validation_ic'))} | {_format_num(row.get('recent_ic'))} "
            f"| {_format_num(row.get('correlation_to_stable7'))} "
            f"| {_format_pct(cov.get('factor_non_null_ratio'))} |"
        )
    lines.append(
        f"| Variant C 合成财务腿 | n/a | n/a | n/a | n/a | "
        f"{_format_num(payload['metrics']['sign_and_correlation']['variant_c_combined_correlation_to_stable7'])} | n/a |"
    )
    lines += [
        "",
        "## 窗口组合指标（2x 基线）",
        "",
        "| 窗口 | 组合 | 年化超额(等权) | Sharpe | MaxDD | Turnover(年化) | 交易数 |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for window in WINDOWS:
        lines.append(
            f"| {window} | stable7 | {_format_pct(baseline[window]['2x']['annual_excess_equal_weight'])} "
            f"| {_format_num(baseline[window]['2x']['sharpe'])} "
            f"| {_format_pct(baseline[window]['2x']['max_drawdown'])} "
            f"| {_format_num(baseline[window]['2x']['turnover'])} "
            f"| {baseline[window]['2x']['trade_count']} |"
        )
        for variant_id in VARIANTS:
            run = variants[variant_id][window]["2x"]
            lines.append(
                f"| {window} | {variant_id} | {_format_pct(run['annual_excess_equal_weight'])} "
                f"| {_format_num(run['sharpe'])} | {_format_pct(run['max_drawdown'])} "
                f"| {_format_num(run['turnover'])} | {run['trade_count']} |"
            )
    lines += [
        "",
        "## 相对 stable7 的增量（全部窗口，2x / 3x）",
        "",
        "| Variant | 窗口 | 成本 | Δ年化超额(等权) | ΔSharpe | ΔMaxDD | ΔTurnover | 增量p | BH q |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for variant_id in VARIANTS:
        for window in WINDOWS:
            for cost in COSTS:
                d = deltas[variant_id][window][cost]
                inc = increments["windows"][variant_id][window][cost]
                lines.append(
                    f"| {variant_id} | {window} | {cost} "
                    f"| {_format_pct(d['annual_excess_equal_weight'])} "
                    f"| {_format_num(d['sharpe'])} | {_format_pct(d['max_drawdown'])} "
                    f"| {_format_num(d['turnover'])} | {_format_num(inc.get('p_value'), 6)} "
                    f"| {_format_num(inc.get('q_value'), 6)} |"
                )
    lines += [
        "",
        "## 判定（train 窗，2x 基线）",
        "",
        "| Variant | p | q | Δ年化超额 | corr | candidate_pass |",
        "| --- | ---: | ---: | ---: | ---: | --- |",
    ]
    for variant_id, gate in payload["gate_results"]["variants"].items():
        lines.append(
            f"| {variant_id} | {_format_num(gate['train_p_value_2x'], 6)} "
            f"| {_format_num(gate['train_q_value_2x'], 6)} "
            f"| {_format_pct(gate['train_delta_annual_excess_2x'])} "
            f"| {_format_num(payload['metrics']['variant_correlations'][variant_id])} "
            f"| {gate['status']} |"
        )
    lines += [
        "",
        "## 3x stress 诊断",
        "",
        "| Variant | train Δ年化超额(3x) | 3x Δ>0 | 说明 |",
        "| --- | ---: | --- | --- |",
    ]
    for variant_id, gate in payload["gate_results"]["variants"].items():
        lines.append(
            f"| {variant_id} | {_format_pct(gate['train_delta_annual_excess_3x_stress'])} "
            f"| {gate['stress_3x_delta_positive']} | stress 不参与 candidate_pass |"
        )
    lines += [
        "",
        "## Stitched full-series 诊断 p/q（非连续全期回测）",
        "",
        "| Variant | 2x p | 2x q | 3x p | 3x q |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for variant_id in VARIANTS:
        a = increments["stitched_full"][variant_id]["2x"]
        b = increments["stitched_full"][variant_id]["3x"]
        lines.append(
            f"| {variant_id} | {_format_num(a.get('p_value'), 6)} | {_format_num(a.get('q_value'), 6)} "
            f"| {_format_num(b.get('p_value'), 6)} | {_format_num(b.get('q_value'), 6)} |"
        )
    lines += [
        "",
        "## 负知识与边界",
        "",
        *[f"- {item}" for item in payload["negative_knowledge"]],
        "",
        "## 已知局限",
        "",
        *[f"- {item}" for item in payload["known_limits"]],
        "",
        "## 产物",
        "",
        "- `r584_financial_turnover_portfolio_preregistration.json` + `.sha256`",
        "- `r584_financial_turnover_portfolio_result.json` + `.sha256`",
        "- `r584_financial_turnover_portfolio_result.md` + `.sha256`",
        "- `r584_financial_turnover_portfolio_curves.csv` + `.sha256`",
        "",
    ]
    return "\n".join(lines)


def _build_payload(
    *,
    membership: pl.DataFrame,
    prices: pl.DataFrame,
    panel_evidence: dict[str, Any],
    panel: pl.DataFrame,
    base: pl.DataFrame,
    candidate_rows: dict[str, dict[str, Any]],
    score_panels: dict[str, pl.DataFrame],
    score_coverage: dict[str, Any],
    combined_corr: float | None,
    hs300: dict[str, float],
    equal_weight: dict[str, float],
    runs: dict[tuple[str, str, str], dict[str, Any]],
) -> dict[str, Any]:
    baseline_windows: dict[str, dict[str, dict[str, Any]]] = {}
    variant_windows: dict[str, dict[str, dict[str, dict[str, Any]]]] = {
        variant_id: {} for variant_id in VARIANTS
    }
    for window in WINDOWS:
        baseline_windows[window] = {}
        for cost in COSTS:
            baseline_windows[window][cost] = _run_metrics(
                runs[("stable7", window, cost)],
                hs300=hs300,
                equal_weight=equal_weight,
                label=f"stable7_{window}_{cost}",
            )
        for variant_id in VARIANTS:
            variant_windows[variant_id][window] = {}
            for cost in COSTS:
                variant_windows[variant_id][window][cost] = _run_metrics(
                    runs[(variant_id, window, cost)],
                    hs300=hs300,
                    equal_weight=equal_weight,
                    label=f"{variant_id}_{window}_{cost}",
                )

    deltas: dict[str, dict[str, dict[str, dict[str, Any]]]] = {
        variant_id: {} for variant_id in VARIANTS
    }
    for variant_id in VARIANTS:
        for window in WINDOWS:
            deltas[variant_id][window] = {}
            for cost in COSTS:
                deltas[variant_id][window][cost] = _delta_metrics(
                    variant_windows[variant_id][window][cost],
                    baseline_windows[window][cost],
                )

    increment_tests = _build_increment_tests(runs)
    sign_corr = _sign_and_correlation_evidence(candidate_rows, combined_corr)
    variant_corr = {
        "variant_a_inventory": candidate_rows["inventory_turnover_ttm"].get(
            "correlation_to_stable7"
        ),
        "variant_b_receivable": candidate_rows["receivable_turnover_ttm"].get(
            "correlation_to_stable7"
        ),
        "variant_c_combined": combined_corr,
    }
    gates = {
        variant_id: _variant_gate(
            variant_id,
            increments=increment_tests,
            deltas=deltas[variant_id],
            correlation=variant_corr[variant_id],
        )
        for variant_id in VARIANTS
    }
    passing = [variant_id for variant_id in VARIANTS if gates[variant_id]["candidate_pass"]]
    negative = [
        "Variant A/B/C evaluated as diagnostic sleeves only; no active version or execution output is approved.",
        "R583A already rejected both financial factors at the IC layer; R584 tests only a portfolio-level supplement.",
        "Candidate pass/reject statuses: "
        + ", ".join(f"{variant_id}={gates[variant_id]['status']}" for variant_id in VARIANTS),
        "Validation and recent windows are reported but not used to orient or gate the candidates.",
        "No 5x warning run, GBM suite, parameter search, or continuous full-period hold-back run is claimed.",
    ]
    result_hashes = _source_result_hashes()
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "conclusion": "diagnostic_only" if passing else "rejected",
        "design": scientific_design(),
        "inputs": {
            "v4_dataset": str(V4_ROOT.relative_to(ROOT)),
            "v4_dataset_sha256": _tree_sha256(V4_ROOT),
            "v4_value_column_count": 111,
            "membership": str(MEMBERSHIP.relative_to(ROOT)),
            "industry": str(INDUSTRY.relative_to(ROOT)),
            **panel_evidence,
            "quarantined_partitions": list(R581.QUARANTINED_PARTITIONS),
            "dropped_partitions": list(R581.DROPPED_PARTITIONS),
            "full_market_snapshot_dates": list(R581.FULL_MARKET_SNAPSHOT_DATES),
        },
        "source_result_hashes": result_hashes,
        "evaluation": {
            "panel_rows": panel.height,
            "panel_dates": panel["date"].n_unique(),
            "max_daily_cross_section": int(panel.group_by("date").len()["len"].max()),
            "membership_rows": membership.height,
            "base_rows": base.height,
            "score_coverage": score_coverage,
        },
        "baseline": {
            "id": "stable7",
            "members": [row["family_id"] for row in R547.STABLE7],
            "loader": "R581._build_base -> R547._stable_core",
        },
        "candidates": candidate_rows,
        "sign_and_correlation": sign_corr,
        "variant_correlations": variant_corr,
        "baseline_windows": baseline_windows,
        "variants": variant_windows,
        "deltas_vs_stable7": deltas,
        "increment_tests": increment_tests,
        "passing_variants": passing,
        "standard_validation": _standard_validation_receipt(),
        "known_limits": _known_limits(),
        "negative_knowledge": negative,
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
        "gate_results": {
            "research_type_contract": RESEARCH_TYPE,
            "research_type_conformance": RESEARCH_CLASSIFICATION,
            "primary_window": "train",
            "max_incremental_p": R581.MAX_INCREMENTAL_P,
            "max_fdr_q": R581.MAX_FDR_Q,
            "max_stable7_correlation": R581.MAX_STABLE7_CORRELATION,
            "variants": gates,
            "passing_variants": passing,
            "source_result_hashes": result_hashes,
        },
    }
    return payload


def _build_score_panels_wrapper(
    membership: pl.DataFrame,
    prices: pl.DataFrame,
) -> tuple[pl.DataFrame, dict[str, dict[str, Any]], dict[str, pl.DataFrame], dict[str, Any]]:
    panel = _build_evaluation_panel(membership, prices)
    base_full = R581._build_base(ROOT, membership, prices)
    base = (
        base_full.filter((pl.col("date") >= START) & (pl.col("date") <= END))
        .join(panel.select("symbol", "date").unique(), on=["symbol", "date"], how="inner")
        .sort(["date", "symbol"])
    )
    if base.height == 0:
        raise RuntimeError("R584 stable7 base is empty")
    if base.group_by(["symbol", "date"]).len().filter(pl.col("len") > 1).height:
        raise RuntimeError("R584 stable7 base has duplicate symbol/date rows")
    r583a_rows = _load_r583a_rows()
    candidate_rows = {
        fid: R581._evaluate_candidate(fid, base, panel) for fid in CANDIDATES
    }
    for fid in CANDIDATES:
        expected = int(r583a_rows[fid]["train_sign"])
        actual = int(candidate_rows[fid]["train_sign"])
        if actual != expected:
            raise RuntimeError(
                f"R584 {fid} train_sign mismatch versus R583A: {actual} != {expected}"
            )
    candidate_frames = _candidate_percentile_frames(panel, candidate_rows)
    combined_corr = _combined_correlation(base, candidate_frames)
    score_panels, score_coverage = _build_score_panels(base, candidate_frames)
    return panel, candidate_rows, score_panels, {
        "score_coverage": score_coverage,
        "combined_corr": combined_corr,
        "base": base,
        "candidate_frames": candidate_frames,
    }


def _load_benchmarks(
    service: Any,
    membership: pl.DataFrame,
    prices: pl.DataFrame,
) -> tuple[dict[str, float], dict[str, float]]:
    hs300 = R554._load_hs300_returns(service)
    pit_prices = prices.join(membership, on=["symbol", "date"], how="inner").filter(
        (pl.col("date") >= START) & (pl.col("date") <= END)
    )
    equal_weight = R554._load_equal_weight_returns(pit_prices)
    if not hs300 or not equal_weight:
        raise RuntimeError("R584 benchmark returns are empty")
    return hs300, equal_weight


def _run_portfolio_grid(
    runtime: dict[str, Any],
    service: Any,
    score_panels: dict[str, pl.DataFrame],
) -> dict[tuple[str, str, str], dict[str, Any]]:
    prepared: dict[tuple[str, str], Any] = {}
    for portfolio_id, panel in score_panels.items():
        for window, (start, end) in WINDOWS.items():
            print(f"R584 prepare {portfolio_id} {window} {start}..{end}", file=sys.stderr, flush=True)
            prepared[(portfolio_id, window)] = R578._prepare(
                runtime, service, panel, start, end
            )

    runs: dict[tuple[str, str, str], dict[str, Any]] = {}
    for portfolio_id, _panel in score_panels.items():
        score_field = "core_score" if portfolio_id == "stable7" else "score"
        for window, (start, end) in WINDOWS.items():
            for cost in COSTS:
                label = f"{portfolio_id}_{window}_{cost}"
                print(f"R584 run {label}", file=sys.stderr, flush=True)
                runs[(portfolio_id, window, cost)] = R578._run_window(
                    runtime,
                    service,
                    prepared[(portfolio_id, window)],
                    score_field=score_field,
                    sizing="equal",
                    start=start,
                    end=end,
                    cost_label=cost,
                    label=label,
                )
    return runs


def run_study(root: Path = ROOT) -> dict[str, Any]:
    _verify_binding(root)
    _verify_source_sidecars()
    membership = R581._load_membership(root)
    prices, panel_evidence = R581.build_price_panel(membership)
    panel_evidence.update(_v4_evidence())
    r583_payload = json.loads(R583A_RESULT.read_text(encoding="utf-8"))
    r583_v4_hash = ((r583_payload.get("metrics") or {}).get("inputs") or {}).get(
        "v4_dataset_sha256"
    )
    if r583_v4_hash != _tree_sha256(V4_ROOT):
        raise RuntimeError("R584 v4 tree hash no longer matches R583A")
    panel, candidate_rows, score_panels, extra = _build_score_panels_wrapper(
        membership, prices
    )

    r542 = R578._load_module("research_r542_recent_failure_attribution")
    runtime = r542.load_runtime(root)
    service = runtime["p5"].portfolio._service()
    hs300, equal_weight = _load_benchmarks(service, membership, prices)
    runs = _run_portfolio_grid(runtime, service, score_panels)

    payload = _build_payload(
        membership=membership,
        prices=prices,
        panel_evidence=panel_evidence,
        panel=panel,
        base=extra["base"],
        candidate_rows=candidate_rows,
        score_panels=score_panels,
        score_coverage=extra["score_coverage"],
        combined_corr=extra["combined_corr"],
        hs300=hs300,
        equal_weight=equal_weight,
        runs=runs,
    )
    payload["metrics"] = {
        "design": payload["design"],
        "inputs": payload["inputs"],
        "evaluation": payload["evaluation"],
        "baseline": payload["baseline"],
        "candidates": payload["candidates"],
        "sign_and_correlation": payload["sign_and_correlation"],
        "variant_correlations": payload["variant_correlations"],
        "baseline_windows": payload["baseline_windows"],
        "variants": payload["variants"],
        "deltas_vs_stable7": payload["deltas_vs_stable7"],
        "increment_tests": payload["increment_tests"],
        "passing_variants": payload["passing_variants"],
        "standard_validation": payload["standard_validation"],
        "known_limits": payload["known_limits"],
        "negative_knowledge": payload["negative_knowledge"],
        "output_policy": payload["output_policy"],
        "audit_research_classification": RESEARCH_CLASSIFICATION,
    }
    payload["gate_results"] = payload["gate_results"]
    return payload


def publish_result(payload: dict[str, Any]) -> dict[str, Any]:
    prereg_hash = verify_sidecar(PREREG)
    prereg = json.loads(PREREG.read_text(encoding="utf-8"))
    envelope = ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": RESEARCH_ID,
            "research_type": RESEARCH_TYPE,
            "runner": RUNNER,
            "runner_sha256": prereg["runner_sha256"],
            "preregistration_sha256": prereg_hash,
            "generated_at": payload["generated_at"],
            "conclusion": payload["conclusion"],
            "gate_results": payload["gate_results"],
            "metrics": payload["metrics"],
            "source_result_hashes": [
                payload["source_result_hashes"]["r583a"],
                payload["source_result_hashes"]["r581"],
                payload["source_result_hashes"]["r578"],
                _tree_sha256(V4_ROOT),
            ],
            "formal_evidence": None,
            "known_limits": payload["known_limits"],
            "negative_knowledge": payload["negative_knowledge"],
            "output_policy": payload["output_policy"],
        }
    )
    return publish_research_artifacts(
        DATA,
        preregistration_path=PREREG,
        result=envelope,
        markdown=render_markdown(payload),
        operation="r584_financial_turnover_portfolio_published",
        attachments=[(CURVES_CSV.name, _summary_csv(payload["metrics"]["baseline_windows"], payload["metrics"]["variants"]))],
    ).__dict__


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    if args.freeze_preregistration:
        path = freeze_preregistration(ROOT)
        print(json.dumps({"preregistration": path.relative_to(ROOT).as_posix()}))
        return 0
    if args.preflight:
        print(json.dumps(scientific_design(), ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    if RESULT.exists() or MARKDOWN.exists() or CURVES_CSV.exists():
        raise FileExistsError("R584 result already exists; refusing overwrite")
    payload = run_study(ROOT)
    published = publish_result(payload)
    print(
        json.dumps(
            {
                "research_id": RESEARCH_ID,
                "conclusion": payload["conclusion"],
                "passing_variants": payload["passing_variants"],
                "variants": {
                    variant_id: {
                        "status": gate["status"],
                        "train_p_2x": gate["train_p_value_2x"],
                        "train_q_2x": gate["train_q_value_2x"],
                        "train_delta_annual_excess_2x": gate["train_delta_annual_excess_2x"],
                    }
                    for variant_id, gate in payload["gate_results"]["variants"].items()
                },
                "published_result": str(published.get("result_path")),
                "ledger_record_id": published.get("ledger_record_id"),
            },
            ensure_ascii=False,
            indent=2,
            default=str,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
