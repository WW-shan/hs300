#!/usr/bin/env python3
"""R586: 20% sleeve of the six R585 m1-m2 pair candidates over stable7.

This is a diagnostic portfolio simulation, not project_formal evidence.
Only R585's six candidate pair factor_ids are used; R577A/R578 are not changed.
The stock-score orientation is the train-window rank-IC sign, never the R585
macro-state direction.  Weights, windows, costs, and NW20/BH gates are frozen.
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
from app.factor_research.extended_parameter_data import (  # noqa: E402
    _scan_timeseries_fields,
)
from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)

RESEARCH_ID = "R586"
RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_CLASSIFICATION = "diagnostic_custom_simulation"
RUNNER = "scripts/research_r586_r585_six_factor_sleeve.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r586_r585_six_factor_sleeve_preregistration.json"
)
DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r586_r585_six_factor_sleeve_result.json"
MARKDOWN = RESEARCH / "r586_r585_six_factor_sleeve_result.md"
CURVES_CSV = RESEARCH / "r586_r585_six_factor_sleeve_curves.csv"
V4_ID = "alt_hs300_v4_2026_12_04"
V4_ROOT = DATA / "ext_data" / V4_ID
V4_TIMESERIES = V4_ROOT / "timeseries"
MEMBERSHIP = RESEARCH / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet"
INDUSTRY = RESEARCH / "r526_unified_pit_bundle_window" / "industry_history.parquet"
R585_RESULT = RESEARCH / "r585_m1m2_pair_reconfirmation_result.json"
R584_RESULT = RESEARCH / "r584_financial_turnover_portfolio_result.json"
R581_RESULT = RESEARCH / "r581_untested_factor_screen_result.json"
R578_RESULT = RESEARCH / "r578_macro_gated_portfolio_result.json"
R585_PREREG = RESEARCH / "r585_m1m2_pair_reconfirmation_preregistration.json"
R585_RUNNER = ROOT / "scripts" / "research_r585_m1m2_pair_reconfirmation.py"
R584_RUNNER = ROOT / "scripts" / "research_r584_financial_turnover_portfolio.py"
R581_RUNNER = ROOT / "scripts" / "research_r581_untested_factor_screen.py"
R578_RUNNER = ROOT / "scripts" / "research_r578_macro_gated_portfolio.py"

START = date(2022, 5, 5)
TRAIN_END = date(2024, 12, 31)
VALIDATION_START = date(2025, 1, 1)
VALIDATION_END = date(2025, 10, 13)
RECENT_START = date(2025, 10, 14)
END = date(2026, 11, 5)
WINDOWS = {
    "train": (START, TRAIN_END),
    "validation": (VALIDATION_START, VALIDATION_END),
    "recent": (RECENT_START, END),
}
COSTS = ("2x", "3x")
BASE_WEIGHT = 0.8
INCREMENTAL_WEIGHT = 0.2
NW_LAG = 20
INITIAL_CAPITAL = 1_000_000.0
CANDIDATES = (
    "ext_alt_hs300_cs_spread_60d",
    "ext_alt_hs300_holder_top10_share_chg_qoq",
    "ext_alt_hs300_idio_vol_20d_low",
    "ext_alt_hs300_idio_vol_40d_low",
    "ext_alt_hs300_idio_vol_60d_low",
    "ext_alt_hs300_lhb_inst_net_buy_ratio_20d",
)
VARIANTS: dict[str, dict[str, Any]] = {
    "variant_a_equal6": {
        "label": "stable7 80% + six R585 candidates equal-weight 20%",
        "weights": {fid: 0.20 / 6.0 for fid in CANDIDATES},
    },
    "variant_b_vol3": {
        "label": "stable7 80% + idio-vol 20/40/60 low 20%",
        "weights": {
            fid: 0.20 / 3.0
            for fid in (
                "ext_alt_hs300_idio_vol_20d_low",
                "ext_alt_hs300_idio_vol_40d_low",
                "ext_alt_hs300_idio_vol_60d_low",
            )
        },
    },
    "variant_c_nonvol3": {
        "label": "stable7 80% + non-vol three candidates 20%",
        "weights": {
            fid: 0.20 / 3.0
            for fid in (
                "ext_alt_hs300_cs_spread_60d",
                "ext_alt_hs300_holder_top10_share_chg_qoq",
                "ext_alt_hs300_lhb_inst_net_buy_ratio_20d",
            )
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
R578 = _load_module("research_r578_macro_gated_portfolio")
R554 = _load_module("research_r554_industry_neutral_confirmation")
R547 = _load_module("research_r547_incremental_factor_screen")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _bytes_sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _tree_hash(root: Path) -> str:
    digest = hashlib.sha256()
    paths = sorted(root.glob("date=*/part.parquet"))
    if not paths:
        raise FileNotFoundError(root)
    for path in paths:
        digest.update(path.relative_to(root).as_posix().encode())
        digest.update(b"\0")
        with path.open("rb") as stream:
            while chunk := stream.read(1024 * 1024):
                digest.update(chunk)
        digest.update(b"\0")
    return digest.hexdigest()


def verify_sidecar(path: Path) -> str:
    side = path.with_name(path.name + ".sha256")
    if not path.is_file() or not side.is_file():
        raise FileNotFoundError(path)
    parts = side.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != path.name or parts[0] != sha256(path):
        raise RuntimeError(f"invalid sidecar: {path}")
    return parts[0]


def _write_immutable(path: Path, raw: bytes) -> None:
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        raise FileExistsError(f"immutable artifact exists: {path}")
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
        "r585_result": R585_RESULT,
        "r585_preregistration": R585_PREREG,
        "r585_runner": R585_RUNNER,
        "r584_result": R584_RESULT,
        "r584_runner": R584_RUNNER,
        "r581_result": R581_RESULT,
        "r581_runner": R581_RUNNER,
        "r578_result": R578_RESULT,
        "r578_runner": R578_RUNNER,
    }


def _input_hashes() -> dict[str, str]:
    hashes = {name: sha256(path) for name, path in _input_paths().items()}
    hashes["v4_dataset"] = _tree_hash(V4_TIMESERIES)
    return hashes


def _known_limits() -> list[str]:
    return [
        "This is a diagnostic portfolio simulation; it is not project_formal evidence and does not establish tradability, capacity, or production readiness.",
        "The v4 extension dataset is internal research input; active_version remains null.",
        "The r526 PIT membership is reconstructed rather than a provider publication snapshot. Clean K-line coverage contains only 301 symbols, with median effective cross-section about 248/300 in the R578/R586 window.",
        "R585 selected the six candidates on train+validation and used a block-permutation IC gate; this R586 is not an independent out-of-sample confirmation.",
        "The six candidate scores are oriented by train-window rank-IC sign only. R585 high/low macro-state direction is not a stock-score direction.",
        "Missing candidate components are renormalised using available finite weights; no future values are imputed. Realized effective sleeve weight is reported.",
        "Primary selection uses train 2x Newey-West lag 20 p/q and positive annual-excess delta, with non-null stable7 correlation <= 0.85. Validation/recent and 3x are diagnostic only.",
        "No 5x warning, GBM suite, parameter search, order, paper target, or active version is produced.",
        "R584's two financial turnover factors are not used in this study.",
    ]


def scientific_design() -> dict[str, Any]:
    return {
        "question": "Does a 20% equal-weight sleeve of the six R585 pair-candidate factors improve train-window portfolio return versus stable7 under the R578 execution and cost protocol?",
        "hypothesis": "If the six R585 candidates carry information not captured by stable7, the primary sleeve should have positive train annual-excess delta, NW20 p <= 0.20, BH q <= 0.20, and non-null stable7 correlation <= 0.85.",
        "audit_research_classification": RESEARCH_CLASSIFICATION,
        "contract_research_type": RESEARCH_TYPE,
        "candidates": list(CANDIDATES),
        "candidate_specs": {
            fid: {
                "source_field": fid.removeprefix("ext_alt_hs300_"),
                "loader": "alt_hs300_v4_timeseries",
                "kind": "base",
                "scale_free": True,
            }
            for fid in CANDIDATES
        },
        "variants": {
            variant_id: {
                **variant,
                "weights_total": BASE_WEIGHT + sum(variant["weights"].values()),
            }
            for variant_id, variant in VARIANTS.items()
        },
        "weights": {
            "stable7": BASE_WEIGHT,
            "candidate_sleeve_total": INCREMENTAL_WEIGHT,
            "missing_component_policy": "renormalise available finite weights; never impute",
        },
        "primary_variant": "variant_a_equal6",
        "orientation_protocol": {
            "rule": "train_sign_from_rank_ic",
            "train_window": [str(START), str(TRAIN_END)],
            "validation_and_recent_used_for_orientation": False,
            "r585_state_direction_is_not_score_orientation": True,
        },
        "data_source": {
            "dataset_id": V4_ID,
            "path": str(V4_ROOT.relative_to(ROOT)),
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
        },
        "incremental_test": {
            "series": "daily variant return minus stable7 baseline return, aligned by date",
            "newey_west_lag": NW_LAG,
            "multiple_testing": "benjamini_hochberg_across_three_variants_per_window_and_cost",
            "primary_window": "train",
            "validation_and_recent": "reporting_only",
        },
        "gates": {
            "max_incremental_p": R581.MAX_INCREMENTAL_P,
            "max_fdr_q": R581.MAX_FDR_Q,
            "max_stable7_correlation": R581.MAX_STABLE7_CORRELATION,
            "delta_annual_excess_positive": True,
            "primary_window": "train",
            "correlation_none_is_reject": True,
            "stress_3x_is_diagnostic": True,
            "known_limits": _known_limits(),
        },
        "standard_validation": {
            "schema_version": 1,
            "suite_version": "v1",
            "gbm": {"required": False, "status": "not_applicable", "reason": "diagnostic portfolio simulation"},
            "parameter_mc": {"required": False, "status": "not_applicable", "reason": "weights and variants frozen"},
        },
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }


def freeze_preregistration(root: Path = ROOT) -> Path:
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        raise FileExistsError(PREREG)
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
            "only the six R585 candidate pair factor_ids are used; R577A 73 pairs and R578 are not expanded",
            "no R583A/R584 financial turnover factors are used",
            "orientation uses train only; validation/recent never change the direction or selection",
            "R585 state direction is not used as stock-score orientation",
            "missing candidate components are renormalised, never imputed",
            "primary gate uses train 2x NW20 p/q and positive annual-excess delta with non-null stable7 correlation <= 0.85",
            "3x and validation/recent are diagnostic only; no 5x or production output",
            "quarantined partitions are declared and source hashes are bound at publication",
        ],
        "output_policy": design["output_policy"],
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    ResearchPreregistration.model_validate(payload)
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    _write_immutable(PREREG, raw)
    return PREREG


def _verify_binding(root: Path = ROOT) -> None:
    prereg_path = root / RESEARCH_PREREGISTRATION
    verify_sidecar(prereg_path)
    prereg = json.loads(prereg_path.read_text())
    if prereg["runner_sha256"] != sha256(Path(__file__).resolve()):
        raise RuntimeError("R586 runner hash changed")
    for name, expected in _input_hashes().items():
        if prereg["input_hashes"].get(name) != expected:
            raise RuntimeError(f"R586 input changed: {name}")
    if set(prereg["parameters"]["candidates"]) != set(CANDIDATES):
        raise RuntimeError("R586 candidate set changed")
    if set(prereg["parameters"]["variants"]) != set(VARIANTS):
        raise RuntimeError("R586 variant set changed")


def _source_result_hashes() -> dict[str, str]:
    return {
        "r585": sha256(R585_RESULT),
        "r584": sha256(R584_RESULT),
        "r581": sha256(R581_RESULT),
        "r578": sha256(R578_RESULT),
    }


def _standard_validation_receipt() -> dict[str, Any]:
    receipt = build_standard_validation_receipt(
        {"status": "not_applicable", "reason": "Diagnostic portfolio simulation; no GBM claim."},
        {"status": "not_applicable", "reason": "Weights and variants are frozen; no parameter search."},
        artifacts=[],
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(checked["errors"])
    return receipt


def _verify_source_sidecars() -> None:
    for path in (R585_RESULT, R584_RESULT, R581_RESULT, R578_RESULT, R585_PREREG):
        verify_sidecar(path)


def _build_evaluation_panel(membership: pl.DataFrame, prices: pl.DataFrame) -> pl.DataFrame:
    fields = [fid.removeprefix("ext_alt_hs300_") for fid in CANDIDATES]
    raw = _scan_timeseries_fields(V4_TIMESERIES, fields)
    raw = raw.rename({field: fid for fid, field in zip(CANDIDATES, fields, strict=True)})
    panel = (
        prices.join(membership, on=["symbol", "date"], how="inner")
        .join(raw, on=["symbol", "date"], how="left")
        .filter((pl.col("date") >= START) & (pl.col("date") <= END))
        .sort(["date", "symbol"])
    )
    if panel.height == 0:
        raise RuntimeError("R586 evaluation panel is empty")
    if int(panel.group_by("date").len()["len"].max()) > 300:
        raise RuntimeError("R586 daily cross-section exceeds 300 rows")
    if panel.group_by(["symbol", "date"]).len().filter(pl.col("len") > 1).height:
        raise RuntimeError("R586 duplicate symbol/date rows")
    return panel


def _v4_evidence() -> dict[str, Any]:
    paths = sorted(V4_TIMESERIES.glob("date=*/part.parquet"))
    if not paths:
        raise FileNotFoundError(V4_TIMESERIES)
    schema = pl.scan_parquet(str(V4_TIMESERIES / "date=*" / "part.parquet"), hive_partitioning=True).collect_schema().names()
    value_columns = [name for name in schema if name not in {"symbol", "date"}]
    if len(value_columns) != 111:
        raise RuntimeError(f"R586 v4 value-column count changed: {len(value_columns)}")
    if any(path.parent.name == "date=2026-10-15" for path in paths):
        raise RuntimeError("R586 v4 unexpectedly contains 2026-10-15")
    return {
        "partition_count": len(paths),
        "value_column_count": len(value_columns),
        "has_2026_10_15_partition": False,
        "first_partition": paths[0].parent.name.removeprefix("date="),
        "last_partition": paths[-1].parent.name.removeprefix("date="),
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
            "symbol", "date", pl.col("_candidate_pct_directional").alias(fid)
        )
        if frames[fid].group_by(["symbol", "date"]).len().filter(pl.col("len") > 1).height:
            raise RuntimeError(f"R586 duplicate candidate rows: {fid}")
    return frames


def _weighted_score_expr(components: list[tuple[str, float]]) -> pl.Expr:
    numerator = pl.lit(0.0, dtype=pl.Float64)
    denominator = pl.lit(0.0, dtype=pl.Float64)
    for column, weight in components:
        valid = pl.col(column).is_not_null() & pl.col(column).is_finite()
        numerator += pl.when(valid).then(pl.col(column) * weight).otherwise(0.0)
        denominator += pl.when(valid).then(pl.lit(weight)).otherwise(0.0)
    return pl.when(denominator > 0.0).then((numerator / denominator) * 100.0).otherwise(None)


def _build_score_panels(
    base: pl.DataFrame,
    candidate_frames: dict[str, pl.DataFrame],
) -> tuple[dict[str, pl.DataFrame], dict[str, Any]]:
    work = base.filter((pl.col("date") >= START) & (pl.col("date") <= END)).select(
        "symbol", "date", "_base_pct"
    )
    for fid in CANDIDATES:
        work = work.join(candidate_frames[fid], on=["symbol", "date"], how="left")
    work = work.with_columns((pl.col("_base_pct") * 100.0).alias("core_score"))
    panels = {
        "stable7": work.select("symbol", "date", pl.col("core_score").alias("score"), "core_score").sort(["date", "symbol"])
    }
    coverage: dict[str, Any] = {"rows": work.height, "stable7_non_null": int(work["_base_pct"].is_not_null().sum()), "candidates": {}, "variants": {}}
    for fid in CANDIDATES:
        coverage["candidates"][fid] = {
            "non_null_rows": int(work[fid].is_not_null().sum()),
            "coverage": round(float(work[fid].is_not_null().sum()) / float(work.height), 8) if work.height else 0.0,
        }
    for variant_id, variant in VARIANTS.items():
        components = [("_base_pct", BASE_WEIGHT)]
        components.extend((fid, float(weight)) for fid, weight in variant["weights"].items())
        score = _weighted_score_expr(components)
        panel = work.select("symbol", "date", score.alias("score"), "core_score").sort(["date", "symbol"])
        if panel.height == 0:
            raise RuntimeError(f"R586 variant panel is empty: {variant_id}")
        non_null = int(panel["score"].is_not_null().sum())
        coverage["variants"][variant_id] = {
            "rows": panel.height,
            "score_non_null": non_null,
            "score_coverage": round(non_null / panel.height, 8) if panel.height else 0.0,
            "candidate_rows_available": {fid: int(work[fid].is_not_null().sum()) for fid in variant["weights"]},
        }
        panels[variant_id] = panel
    return panels, coverage


def _candidate_sleeve_frame(
    base: pl.DataFrame,
    candidate_frames: dict[str, pl.DataFrame],
    weights: dict[str, float],
) -> pl.DataFrame:
    work = base.filter((pl.col("date") >= START) & (pl.col("date") <= END)).select("symbol", "date", "_base_pct")
    for fid in CANDIDATES:
        work = work.join(candidate_frames[fid], on=["symbol", "date"], how="left")
    numerator = pl.lit(0.0)
    denominator = pl.lit(0.0)
    for fid, weight in weights.items():
        valid = pl.col(fid).is_not_null() & pl.col(fid).is_finite()
        numerator += pl.when(valid).then(pl.col(fid) * float(weight)).otherwise(0.0)
        denominator += pl.when(valid).then(pl.lit(float(weight))).otherwise(0.0)
    return work.with_columns(
        pl.when(denominator > 0.0).then(numerator / denominator).otherwise(None).alias("_candidate_pct")
    ).filter(pl.col("_candidate_pct").is_not_null() & pl.col("_base_pct").is_not_null())


def _combined_correlation(
    base: pl.DataFrame,
    candidate_frames: dict[str, pl.DataFrame],
    *,
    weights: dict[str, float],
) -> float | None:
    work = _candidate_sleeve_frame(base, candidate_frames, weights)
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


def _paired_daily_delta(variant_run: dict[str, Any], baseline_run: dict[str, Any]) -> list[float]:
    variant = _curve_returns(variant_run["curve"])
    baseline = _curve_returns(baseline_run["curve"])
    common = sorted(set(variant).intersection(baseline))
    return [float(variant[day] - baseline[day]) for day in common]


def _increment_stats(values: list[float]) -> dict[str, Any]:
    if len(values) <= NW_LAG + 2:
        return {"n_dates": len(values), "mean_daily_delta": None, "nw_t": None, "p_value": None}
    nw = stats_v2.newey_west_t(values, lag=NW_LAG)
    if nw is None:
        return {"n_dates": len(values), "mean_daily_delta": None, "nw_t": None, "p_value": None}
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
    entry_value = sum(abs(float(trade.get("entry_value") or 0.0)) for trade in run.get("trades", []) if isinstance(trade, dict))
    return round(entry_value / INITIAL_CAPITAL / years, 10)


def _curve_summary(run: dict[str, Any]) -> dict[str, Any]:
    curve = run.get("curve") or []
    values = [float(row["value"]) for row in curve if isinstance(row.get("value"), (int, float))]
    return {
        "curve_sha256": _bytes_sha256(json.dumps(curve, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()),
        "curve_points": len(curve),
        "equity_first": round(values[0], 10) if values else None,
        "equity_last": round(values[-1], 10) if values else None,
    }


def _run_metrics(run: dict[str, Any], *, hs300: dict[str, float], equal_weight: dict[str, float], label: str) -> dict[str, Any]:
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
        "excess_sharpe_equal_weight": round(annual_excess_ew / vol_proxy, 10) if vol_proxy and vol_proxy > 0 else None,
        "sharpe": round(sharpe, 10),
        "max_drawdown": round(float(stats.get("max_drawdown") or 0.0), 10),
        "turnover": _turnover(run, observations),
        "trade_count": int(run.get("trade_count") or 0),
        "avg_exposure": round(float(stats.get("avg_exposure") or 0.0), 10),
        "comparison": {key: comparison[key] for key in ("strategy_return", "hs300_return", "equal_weight_hs300_return", "excess_hs300", "excess_equal_weight", "curve_sha256", "returns_observations")},
        **_curve_summary(run),
        "execution_evidence": run.get("formal_evidence"),
    }


def _delta_metrics(variant: dict[str, Any], baseline: dict[str, Any]) -> dict[str, Any]:
    return {
        "annual_excess_equal_weight": round(variant["annual_excess_equal_weight"] - baseline["annual_excess_equal_weight"], 10),
        "annual_excess_hs300": round(variant["annual_excess_hs300"] - baseline["annual_excess_hs300"], 10),
        "annual_return": round(variant["annual_return"] - baseline["annual_return"], 10),
        "sharpe": round(variant["sharpe"] - baseline["sharpe"], 10),
        "max_drawdown": round(variant["max_drawdown"] - baseline["max_drawdown"], 10),
        "turnover": round(variant["turnover"] - baseline["turnover"], 10),
        "trade_count": int(variant["trade_count"] - baseline["trade_count"]),
    }


def _assign_window_qvalues(increments: dict[str, dict[str, Any]], *, window: str, cost: str) -> None:
    pvals = [(increments[variant_id].get(window, {}).get(cost, {}).get("p_value")) for variant_id in VARIANTS]
    qvals = stats_v2.bh_fdr_qvalues(pvals)
    for variant_id, qvalue in zip(VARIANTS, qvals, strict=True):
        increments[variant_id].setdefault(window, {}).setdefault(cost, {})["q_value"] = round(float(qvalue), 10) if qvalue is not None else None


def _build_increment_tests(runs: dict[tuple[str, str, str], dict[str, Any]]) -> dict[str, Any]:
    increments = {variant_id: {} for variant_id in VARIANTS}
    for cost in COSTS:
        for window in WINDOWS:
            for variant_id in VARIANTS:
                values = _paired_daily_delta(runs[(variant_id, window, cost)], runs[("stable7", window, cost)])
                increments[variant_id].setdefault(window, {})[cost] = _increment_stats(values)
        for window in WINDOWS:
            _assign_window_qvalues(increments, window=window, cost=cost)
    stitched = {variant_id: {} for variant_id in VARIANTS}
    for cost in COSTS:
        for variant_id in VARIANTS:
            values = []
            for window in WINDOWS:
                values.extend(_paired_daily_delta(runs[(variant_id, window, cost)], runs[("stable7", window, cost)]))
            stitched[variant_id][cost] = _increment_stats(values)
        pvals = [stitched[variant_id][cost].get("p_value") for variant_id in VARIANTS]
        qvals = stats_v2.bh_fdr_qvalues(pvals)
        for variant_id, qvalue in zip(VARIANTS, qvals, strict=True):
            stitched[variant_id][cost]["q_value"] = round(float(qvalue), 10) if qvalue is not None else None
    return {"windows": increments, "stitched_full": stitched}


def _sign_and_correlation_evidence(candidate_rows: dict[str, dict[str, Any]], combined_corr: float | None) -> dict[str, Any]:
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
    out["variant_c_nonvol3_correlation_to_stable7"] = combined_corr
    return out


def _variant_gate(variant_id: str, *, increments: dict[str, Any], deltas: dict[str, Any], correlation: float | None) -> dict[str, Any]:
    train_2x = increments["windows"][variant_id]["train"]["2x"]
    delta_2x = deltas["train"]["2x"]["annual_excess_equal_weight"]
    delta_3x = deltas["train"]["3x"]["annual_excess_equal_weight"]
    checks = {
        "train_incremental_p_le_0_20": train_2x.get("p_value") is not None and float(train_2x["p_value"]) <= R581.MAX_INCREMENTAL_P,
        "train_fdr_q_le_0_20": train_2x.get("q_value") is not None and float(train_2x["q_value"]) <= R581.MAX_FDR_Q,
        "train_delta_annual_excess_positive": float(delta_2x) > 0.0,
        "stable7_corr_le_0_85": correlation is not None and float(correlation) <= R581.MAX_STABLE7_CORRELATION,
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
        "notes": "Primary selection is train 2x p/q/delta/corr; validation/recent and 3x are reporting-only.",
    }


def _summary_csv(baseline: dict[str, Any], variants: dict[str, Any]) -> bytes:
    rows = []
    portfolios = {"stable7": baseline}
    portfolios.update(variants)
    for portfolio_id, by_window in portfolios.items():
        for window in ("train", "validation", "recent"):
            by_cost = by_window[window]
            for cost, run in by_cost.items():
                rows.append({
                    "portfolio": portfolio_id, "window": window, "cost": cost,
                    "start": run["start"], "end": run["end"], "observations": run["observations"],
                    "equity_first": run["equity_first"], "equity_last": run["equity_last"],
                    "total_return": run["total_return"], "annual_return": run["annual_return"],
                    "annual_excess_equal_weight": run["annual_excess_equal_weight"],
                    "annual_excess_hs300": run["annual_excess_hs300"], "sharpe": run["sharpe"],
                    "max_drawdown": run["max_drawdown"], "turnover": run["turnover"],
                    "trade_count": run["trade_count"], "avg_exposure": run["avg_exposure"],
                    "curve_sha256": run["curve_sha256"],
                })
    return (pl.DataFrame(rows).write_csv() + "\n").encode("utf-8")


def _format_pct(value: Any) -> str:
    return "n/a" if value is None else f"{float(value):+.2%}"


def _format_num(value: Any, digits: int = 4) -> str:
    return "n/a" if value is None else f"{float(value):.{digits}f}"


def render_markdown(payload: dict[str, Any]) -> str:
    baseline = payload["metrics"]["baseline_windows"]
    variants = payload["metrics"]["variants"]
    deltas = payload["metrics"]["deltas_vs_stable7"]
    increments = payload["metrics"]["increment_tests"]
    lines = [
        "# R586 R585 六因子候选的组合层增量验证", "",
        f"> research_type=`{RESEARCH_TYPE}`（conformance `{RESEARCH_CLASSIFICATION}`）；仅诊断模拟，active_version=null。", "",
        "## 结论", "",
        f"- 总研究结论：`{payload['conclusion']}`",
        f"- primary variant：`variant_a_equal6`；primary candidate_pass：`{payload['gate_results']['primary_candidate_pass']}`",
        f"- candidate_pass variants：{', '.join(payload['metrics']['passing_variants']) if payload['metrics']['passing_variants'] else '无'}", "",
        "## 数据与协议", "",
        f"- v4：`{V4_ROOT.relative_to(ROOT)}`；tree sha256=`{payload['metrics']['inputs']['v4_dataset_sha256']}`；value columns=111。",
        "- stable7 80% + R585 六因子 20%；等权主变体，vol3/nonvol3 仅分解诊断。",
        "- 方向为 train rank-IC sign，不使用 R585 宏观 high/low state direction 作为股票打分方向。",
        "- train 2022-05-05..2024-12-31；validation 2025-01-01..2025-10-13；recent 2025-10-14..2026-11-05。",
        "- open_t+1，10 仓位，60 天，-12% stop，行业 cap3；2x/3x；NW20，BH 3 variants。", "",
        "## 方向与相关系数", "",
        "| 因子 | train_sign | train IC | validation IC | recent IC | stable7 mean abs corr | 覆盖率 |", "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for fid, row in payload["metrics"]["sign_and_correlation"].items():
        if not isinstance(row, dict) or "train_sign" not in row:
            continue
        cov = row.get("coverage") or {}
        lines.append(f"| `{fid}` | {row['train_sign']} | {_format_num(row.get('train_ic'))} | {_format_num(row.get('validation_ic'))} | {_format_num(row.get('recent_ic'))} | {_format_num(row.get('correlation_to_stable7'))} | {_format_pct(cov.get('factor_non_null_ratio'))} |")
    lines += ["", "| Variant | train p | train q | Δ年化超额 | corr | status |", "| --- | ---: | ---: | ---: | ---: | --- |"]
    for variant_id, gate in payload["gate_results"]["variants"].items():
        lines.append(f"| {variant_id} | {_format_num(gate['train_p_value_2x'], 6)} | {_format_num(gate['train_q_value_2x'], 6)} | {_format_pct(gate['train_delta_annual_excess_2x'])} | {_format_num(payload['metrics']['variant_correlations'][variant_id])} | {gate['status']} |")
    lines += ["", "## 窗口组合指标（2x）", "", "| 窗口 | 组合 | 年化超额(等权) | Sharpe | MaxDD | Turnover | 交易数 |", "| --- | --- | ---: | ---: | ---: | ---: | ---: |"]
    for window in WINDOWS:
        lines.append(f"| {window} | stable7 | {_format_pct(baseline[window]['2x']['annual_excess_equal_weight'])} | {_format_num(baseline[window]['2x']['sharpe'])} | {_format_pct(baseline[window]['2x']['max_drawdown'])} | {_format_num(baseline[window]['2x']['turnover'])} | {baseline[window]['2x']['trade_count']} |")
        for variant_id in VARIANTS:
            run = variants[variant_id][window]["2x"]
            lines.append(f"| {window} | {variant_id} | {_format_pct(run['annual_excess_equal_weight'])} | {_format_num(run['sharpe'])} | {_format_pct(run['max_drawdown'])} | {_format_num(run['turnover'])} | {run['trade_count']} |")
    lines += ["", "## 相对 stable7 的增量（全部窗口）", "", "| Variant | 窗口 | 成本 | Δ年化超额(等权) | ΔSharpe | ΔMaxDD | ΔTurnover | 增量p | BH q |", "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for variant_id in VARIANTS:
        for window in WINDOWS:
            for cost in COSTS:
                d = deltas[variant_id][window][cost]
                inc = increments["windows"][variant_id][window][cost]
                lines.append(f"| {variant_id} | {window} | {cost} | {_format_pct(d['annual_excess_equal_weight'])} | {_format_num(d['sharpe'])} | {_format_pct(d['max_drawdown'])} | {_format_num(d['turnover'])} | {_format_num(inc.get('p_value'), 6)} | {_format_num(inc.get('q_value'), 6)} |")
    lines += ["", "## 负知识与边界", "", *[f"- {item}" for item in payload["negative_knowledge"]], "", "## 已知局限", "", *[f"- {item}" for item in payload["known_limits"]], "", "## 产物", "", "- `r586_r585_six_factor_sleeve_preregistration.json` + `.sha256`", "- `r586_r585_six_factor_sleeve_result.json` + `.sha256`", "- `r586_r585_six_factor_sleeve_result.md` + `.sha256`", "- `r586_r585_six_factor_sleeve_curves.csv` + `.sha256`", ""]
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
    candidate_frames: dict[str, pl.DataFrame],
    hs300: dict[str, float],
    equal_weight: dict[str, float],
    runs: dict[tuple[str, str, str], dict[str, Any]],
) -> dict[str, Any]:
    baseline_windows: dict[str, dict[str, dict[str, Any]]] = {}
    variant_windows: dict[str, dict[str, dict[str, dict[str, Any]]]] = {variant_id: {} for variant_id in VARIANTS}
    for window in WINDOWS:
        baseline_windows[window] = {}
        for cost in COSTS:
            baseline_windows[window][cost] = _run_metrics(runs[("stable7", window, cost)], hs300=hs300, equal_weight=equal_weight, label=f"stable7_{window}_{cost}")
        for variant_id in VARIANTS:
            variant_windows[variant_id][window] = {}
            for cost in COSTS:
                variant_windows[variant_id][window][cost] = _run_metrics(runs[(variant_id, window, cost)], hs300=hs300, equal_weight=equal_weight, label=f"{variant_id}_{window}_{cost}")
    deltas: dict[str, dict[str, dict[str, dict[str, Any]]]] = {variant_id: {} for variant_id in VARIANTS}
    for variant_id in VARIANTS:
        for window in WINDOWS:
            deltas[variant_id][window] = {}
            for cost in COSTS:
                deltas[variant_id][window][cost] = _delta_metrics(variant_windows[variant_id][window][cost], baseline_windows[window][cost])
    increment_tests = _build_increment_tests(runs)
    sign_corr = _sign_and_correlation_evidence(candidate_rows, None)
    variant_corr = {variant_id: _combined_correlation(base, candidate_frames, weights=VARIANTS[variant_id]["weights"]) for variant_id in VARIANTS}
    gates = {variant_id: _variant_gate(variant_id, increments=increment_tests, deltas=deltas[variant_id], correlation=variant_corr[variant_id]) for variant_id in VARIANTS}
    passing = [variant_id for variant_id in VARIANTS if gates[variant_id]["candidate_pass"]]
    primary_pass = bool(gates["variant_a_equal6"]["candidate_pass"])
    negative = [
        "Variant A/B/C evaluated as diagnostic sleeves only; no active version or execution output is approved.",
        "R585's six candidates are candidate-pair evidence only; this R586 does not expand R577A's 73 pairs or modify R578.",
        "Candidate pass/reject statuses: " + ", ".join(f"{variant_id}={gates[variant_id]['status']}" for variant_id in VARIANTS),
        "Validation and recent windows are reporting-only and do not change orientation or selection.",
        "No 5x warning, GBM suite, parameter search, or continuous full-period hold-back run is claimed.",
    ]
    result_hashes = _source_result_hashes()
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "conclusion": "diagnostic_only" if primary_pass else "rejected",
        "design": scientific_design(),
        "inputs": {
            "v4_dataset": str(V4_ROOT.relative_to(ROOT)),
            "v4_dataset_sha256": _tree_hash(V4_TIMESERIES),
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
        "output_policy": {"active_version": None, "orders_generated": False, "paper_target_generated": False, "production_enabled": False},
        "gate_results": {
            "research_type_contract": RESEARCH_TYPE,
            "research_type_conformance": RESEARCH_CLASSIFICATION,
            "primary_window": "train",
            "primary_variant": "variant_a_equal6",
            "primary_candidate_pass": primary_pass,
            "max_incremental_p": R581.MAX_INCREMENTAL_P,
            "max_fdr_q": R581.MAX_FDR_Q,
            "max_stable7_correlation": R581.MAX_STABLE7_CORRELATION,
            "variants": gates,
            "passing_variants": passing,
            "source_result_hashes": result_hashes,
        },
    }


def _evaluate_candidate(factor_id: str, base: pl.DataFrame, panel: pl.DataFrame) -> dict[str, Any]:
    """Local R581-compatible IC evaluator with arbitrary candidate factor IDs."""
    raw = R581._raw_panel(panel, factor_id)
    raw_ic = R581.calculate_rank_ic(raw, "_candidate_pct", "forward_return_5d", minimum=R581.MINIMUM_CROSS_SECTION)
    if raw_ic.is_empty():
        raise RuntimeError(f"R586 candidate has no rank IC: {factor_id}")
    train_frame = raw_ic.filter((pl.col("date") >= START) & (pl.col("date") <= TRAIN_END))
    if train_frame.is_empty():
        raise RuntimeError(f"R586 candidate has no training IC: {factor_id}")
    train_ic_mean = float(train_frame["ic"].mean())
    sign = 1.0 if train_ic_mean >= 0.0 else -1.0
    directional = R581._direction_adjust(raw, sign)
    directional_ic = R581.calculate_rank_ic(directional, "_candidate_pct_directional", "forward_return_5d", minimum=R581.MINIMUM_CROSS_SECTION)
    neutralized = R581.industry_size_neutral_score(directional, score_column="_candidate_pct_directional", industry_column="industry_l1", size_column="log_float_mv", output_column="_candidate_neutral", minimum_cross_section=R581.MINIMUM_CROSS_SECTION)
    neutral_ic = R581.calculate_rank_ic(neutralized, "_candidate_neutral", "forward_return_5d", minimum=R581.MINIMUM_CROSS_SECTION)
    stats = {
        "train": R581._ic_summary(directional_ic, START, TRAIN_END),
        "validation": R581._ic_summary(directional_ic, VALIDATION_START, VALIDATION_END),
        "recent": R581._ic_summary(directional_ic, RECENT_START, END),
        "full": R581._ic_summary(directional_ic, START, END),
    }
    neutral_stats = {
        "train": R581._ic_summary(neutral_ic, START, TRAIN_END),
        "validation": R581._ic_summary(neutral_ic, VALIDATION_START, VALIDATION_END),
        "recent": R581._ic_summary(neutral_ic, RECENT_START, END),
        "full": R581._ic_summary(neutral_ic, START, END),
    }
    work = base.join(directional.select("symbol", "date", "forward_return_5d", pl.col("_candidate_pct_directional").alias("_candidate_pct")), on=["symbol", "date"], how="inner").sort(["date", "symbol"])
    if work.is_empty():
        raise RuntimeError(f"R586 candidate has no baseline overlap: {factor_id}")
    work = work.with_columns(((1.0 - INCREMENTAL_WEIGHT) * pl.col("_base_pct") + INCREMENTAL_WEIGHT * pl.col("_candidate_pct")).alias("_combined_pct"))
    base_ic = R581.calculate_rank_ic(work, "_base_pct", "forward_return_5d", minimum=R581.MINIMUM_CROSS_SECTION)
    combined_ic = R581.calculate_rank_ic(work, "_combined_pct", "forward_return_5d", minimum=R581.MINIMUM_CROSS_SECTION)
    paired = base_ic.select(["date", pl.col("ic").alias("base_ic")]).join(combined_ic.select(["date", pl.col("ic").alias("combined_ic")]), on="date", how="inner").sort("date")
    _, correlations = R581.pairwise_cross_sectional_correlation(work, {"stable7": "_base_pct", "candidate": "_candidate_pct"}, minimum_symbols=R581.MINIMUM_CROSS_SECTION)
    corr = correlations.get("stable7|candidate") or correlations.get("candidate|stable7") or {}
    return {
        "factor_id": factor_id,
        "label": factor_id,
        "train_sign": int(sign),
        "train_ic_unsigned": round(train_ic_mean, 6),
        "coverage": R581._coverage(panel, factor_id),
        "raw_ic": stats,
        "neutralized_ic": neutral_stats,
        "train_ic": stats["train"].get("directional_ic"),
        "validation_ic": stats["validation"].get("directional_ic"),
        "recent_ic": stats["recent"].get("directional_ic"),
        "full_ic": stats["full"].get("directional_ic"),
        "incremental": {
            "train": R581._delta_summary(paired, START, TRAIN_END),
            "validation": R581._delta_summary(paired, VALIDATION_START, VALIDATION_END),
            "recent": R581._delta_summary(paired, RECENT_START, END),
            "full": R581._delta_summary(paired, START, END),
        },
        "correlation_to_stable7": round(abs(float(corr["mean_abs"])), 6) if corr.get("mean_abs") is not None else None,
        "effective_cross_section": {
            "minimum": int(work.group_by("date").len()["len"].min()),
            "median": round(float(work.group_by("date").len()["len"].median()), 3),
            "maximum": int(work.group_by("date").len()["len"].max()),
        },
    }


def _build_score_panels_wrapper(membership: pl.DataFrame, prices: pl.DataFrame) -> tuple[pl.DataFrame, dict[str, dict[str, Any]], dict[str, pl.DataFrame], dict[str, Any]]:
    panel = _build_evaluation_panel(membership, prices)
    base_full = R581._build_base(ROOT, membership, prices)
    base = (
        base_full.filter((pl.col("date") >= START) & (pl.col("date") <= END))
        .join(panel.select("symbol", "date").unique(), on=["symbol", "date"], how="inner")
        .sort(["date", "symbol"])
    )
    if base.height == 0:
        raise RuntimeError("R586 stable7 base is empty")
    if base.group_by(["symbol", "date"]).len().filter(pl.col("len") > 1).height:
        raise RuntimeError("R586 stable7 base has duplicate symbol/date rows")
    candidate_rows = {fid: _evaluate_candidate(fid, base, panel) for fid in CANDIDATES}
    candidate_frames = _candidate_percentile_frames(panel, candidate_rows)
    score_panels, score_coverage = _build_score_panels(base, candidate_frames)
    return panel, candidate_rows, score_panels, {"score_coverage": score_coverage, "base": base, "candidate_frames": candidate_frames}


def _load_benchmarks(service: Any, membership: pl.DataFrame, prices: pl.DataFrame) -> tuple[dict[str, float], dict[str, float]]:
    hs300 = R554._load_hs300_returns(service)
    pit_prices = prices.join(membership, on=["symbol", "date"], how="inner").filter((pl.col("date") >= START) & (pl.col("date") <= END))
    equal_weight = R554._load_equal_weight_returns(pit_prices)
    if not hs300 or not equal_weight:
        raise RuntimeError("R586 benchmark returns are empty")
    return hs300, equal_weight


def _run_portfolio_grid(runtime: dict[str, Any], service: Any, score_panels: dict[str, pl.DataFrame]) -> dict[tuple[str, str, str], dict[str, Any]]:
    prepared = {}
    for portfolio_id, panel in score_panels.items():
        for window, (start, end) in WINDOWS.items():
            print(f"R586 prepare {portfolio_id} {window} {start}..{end}", file=sys.stderr, flush=True)
            prepared[(portfolio_id, window)] = R578._prepare(runtime, service, panel, start, end)
    runs = {}
    for portfolio_id in score_panels:
        score_field = "core_score" if portfolio_id == "stable7" else "score"
        for window, (start, end) in WINDOWS.items():
            for cost in COSTS:
                label = f"{portfolio_id}_{window}_{cost}"
                print(f"R586 run {label}", file=sys.stderr, flush=True)
                runs[(portfolio_id, window, cost)] = R578._run_window(runtime, service, prepared[(portfolio_id, window)], score_field=score_field, sizing="equal", start=start, end=end, cost_label=cost, label=label)
    return runs


def run_study(root: Path = ROOT) -> dict[str, Any]:
    _verify_binding(root)
    _verify_source_sidecars()
    membership = R581._load_membership(root)
    prices, panel_evidence = R581.build_price_panel(membership)
    panel_evidence.update(_v4_evidence())
    panel, candidate_rows, score_panels, extra = _build_score_panels_wrapper(membership, prices)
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
        candidate_frames=extra["candidate_frames"],
        hs300=hs300,
        equal_weight=equal_weight,
        runs=runs,
    )
    payload["metrics"] = {
        key: payload[key]
        for key in (
            "design", "inputs", "evaluation", "baseline", "candidates",
            "sign_and_correlation", "variant_correlations", "baseline_windows",
            "variants", "deltas_vs_stable7", "increment_tests", "passing_variants",
            "standard_validation", "known_limits", "negative_knowledge", "output_policy",
        )
    }
    payload["metrics"]["audit_research_classification"] = RESEARCH_CLASSIFICATION
    return payload


def publish_result(payload: dict[str, Any]) -> dict[str, Any]:
    prereg_hash = verify_sidecar(PREREG)
    prereg = json.loads(PREREG.read_text())
    envelope = ResearchResultEnvelope.model_validate({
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
            payload["source_result_hashes"]["r585"],
            payload["source_result_hashes"]["r584"],
            payload["source_result_hashes"]["r581"],
            payload["source_result_hashes"]["r578"],
            _tree_hash(V4_TIMESERIES),
        ],
        "formal_evidence": None,
        "known_limits": payload["known_limits"],
        "negative_knowledge": payload["negative_knowledge"],
        "output_policy": payload["output_policy"],
    })
    return publish_research_artifacts(
        DATA,
        preregistration_path=PREREG,
        result=envelope,
        markdown=render_markdown(payload),
        operation="r586_r585_six_factor_sleeve_published",
        attachments=[(CURVES_CSV.name, _summary_csv(payload["metrics"]["baseline_windows"], payload["metrics"]["variants"]))],
    ).__dict__


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    if args.freeze_preregistration:
        path = freeze_preregistration(ROOT)
        print(json.dumps({"preregistration": str(path.relative_to(ROOT))}))
        return 0
    if args.preflight:
        print(json.dumps(scientific_design(), ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    if RESULT.exists() or MARKDOWN.exists() or CURVES_CSV.exists():
        raise FileExistsError("R586 result already exists")
    payload = run_study(ROOT)
    published = publish_result(payload)
    print(json.dumps({
        "research_id": RESEARCH_ID,
        "conclusion": payload["conclusion"],
        "primary_candidate_pass": payload["gate_results"]["primary_candidate_pass"],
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
    }, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
