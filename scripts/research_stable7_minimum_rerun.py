#!/usr/bin/env python3
"""Frozen stable7 five-day statistical rerun with label-end windows."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import sys
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT / "backend", ROOT / "scripts"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from app.backtest import stats_v2  # noqa: E402
from app.factor_research.incremental import (  # noqa: E402
    pairwise_cross_sectional_correlation,
)
from app.factor_research.ledger import ResearchLedger  # noqa: E402
from app.factor_research.neutralization import (  # noqa: E402
    industry_neutral_score,
    industry_size_neutral_score,
    size_neutral_score,
)
from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
)
from app.factor_research.research_data_manifest import (  # noqa: E402
    verify_research_data_manifest,
)
from app.factor_research.research_windows import (  # noqa: E402
    ResearchWindow,
    add_forward_return_label,
    assign_research_window,
    equal_weight_forward_return,
    window_diagnostics,
)
from app.factor_research.signal_scan import (  # noqa: E402
    block_bootstrap_mean_ci,
    calculate_rank_ic,
)
from app.factor_research.trial_registry import TrialRegistry  # noqa: E402

RESEARCH_TYPE = "statistical_screen"
RESEARCH_ID = "R547-STABLE7-5D-A4"
TRIAL_FAMILY = "stable7_minimum_5d_rerun_v4"
RUNNER = "scripts/research_stable7_minimum_rerun.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/stable7_minimum_5d_rerun_v4_preregistration.json"
)
DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = RESEARCH / "stable7_minimum_5d_rerun_v4_preregistration.json"
RESULT = RESEARCH / "stable7_minimum_5d_rerun_v4_result.json"
MARKDOWN = RESEARCH / "stable7_minimum_5d_rerun_v4_result.md"
PREREG_CHAIN = (
    RESEARCH / "stable7_minimum_5d_rerun_preregistration.json",
    RESEARCH / "stable7_minimum_5d_rerun_v2_preregistration.json",
    RESEARCH / "stable7_minimum_5d_rerun_v3_preregistration.json",
)
PREREG_AMENDMENTS = (
    RESEARCH / "stable7_minimum_5d_rerun_amendment_2026-11-30.json",
    RESEARCH / "stable7_minimum_5d_rerun_amendment_2026-11-30_v2.json",
    RESEARCH / "stable7_minimum_5d_rerun_amendment_2026-11-30_v3.json",
)
DATA_MANIFEST = RESEARCH / "research_data_manifest_2026-11-30.json"
R547_RESULT = RESEARCH / "r547_incremental_factor_screen_result.json"
R547_PREREG = RESEARCH / "r547_incremental_factor_screen_preregistration.json"
R526_MANIFEST = RESEARCH / "r526_unified_pit_bundle_manifest_2026-11-23.json"

START = date(2022, 5, 5)
TRAIN_END = date(2024, 12, 31)
VALIDATION_START = date(2025, 1, 1)
VALIDATION_END = date(2025, 10, 13)
RECENT_START = date(2025, 10, 14)
END = date(2026, 11, 5)
HORIZON = 5
WINDOW = ResearchWindow(
    train_start=START,
    train_end=TRAIN_END,
    validation_start=VALIDATION_START,
    validation_end=VALIDATION_END,
    recent_start=RECENT_START,
    end=END,
    label_horizon=HORIZON,
    embargo_sessions=0,
)
MINIMUM_CROSS_SECTION = 30
MINIMUM_COVERAGE = 0.75
MINIMUM_VALID_DATES = 500
MINIMUM_TRAIN_IC = 0.005
MAX_NW_P = 0.20
MAX_FDR_Q = 0.20
BOOTSTRAP_RUNS = 5000
BOOTSTRAP_BLOCK = 20
BOOTSTRAP_SEED = 547
STABLE7_SPEC = (
    {"family_id": "amount_level", "parameter": 120, "tier": "P2"},
    {"family_id": "bollinger_width", "parameter": 10, "tier": "P2"},
    {"family_id": "dividend_yield_quantile", "parameter": 0.7, "tier": "P4"},
    {"family_id": "fund_holding_ratio_absolute", "parameter": -0.05, "tier": "P3"},
    {"family_id": "max_return", "parameter": 60, "tier": "P2"},
    {"family_id": "turnover_level", "parameter": 120, "tier": "P2"},
    {"family_id": "vol_of_vol", "parameter": 20, "tier": "P1"},
)
CONTROL_FACTORS = ("dividend_yield_absolute", "atr_risk")
TRIAL_CANDIDATES = (
    "stable7_raw",
    "stable7_size_neutral",
    "control_raw",
    "stable7_incremental_vs_control",
)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _directory_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    for child in sorted(item for item in path.rglob("*") if item.is_file()):
        digest.update(child.relative_to(path).as_posix().encode("utf-8"))
        digest.update(b"\0")
        digest.update(child.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def verify_sidecar(path: Path) -> str:
    sidecar = path.with_name(path.name + ".sha256")
    if not sidecar.is_file():
        raise RuntimeError(f"missing sidecar: {path}")
    parts = sidecar.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != path.name or parts[0] != sha256(path):
        raise RuntimeError(f"invalid sidecar: {path}")
    return parts[0]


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


def _write_immutable(path: Path, raw: bytes) -> None:
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        raise FileExistsError(f"immutable research artifact already exists: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
    path.with_name(path.name + ".sha256").write_text(
        f"{hashlib.sha256(raw).hexdigest()}  {path.name}\n",
        encoding="ascii",
    )


def standard_validation_receipt() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "suite_version": "v1",
        "gbm": {
            "status": "not_applicable",
            "reason": (
                "This artifact is a five-day statistical IC screen only; it makes no "
                "portfolio return, drawdown, Sharpe, or strategy-admission claim."
            ),
        },
        "parameter_mc": {
            "status": "not_applicable",
            "reason": (
                "R547 stable7 parameters and members are frozen; no parameter search or "
                "candidate selection is performed in this rerun."
            ),
        },
        "artifacts": [],
    }


def _p_value(value: Any) -> float:
    return float(value) if isinstance(value, (int, float)) else 1.0


def screen_gate(
    *,
    stable7_raw: dict[str, Any],
    stable7_size_neutral: dict[str, Any],
    incremental: dict[str, Any],
    q_values: dict[str, Any],
) -> dict[str, Any]:
    raw_coverage = stable7_raw.get("coverage") or {}
    neutral_coverage = stable7_size_neutral.get("coverage") or {}
    raw_train = stable7_raw.get("train") or {}
    raw_validation = stable7_raw.get("validation") or {}
    neutral_train = stable7_size_neutral.get("train") or {}
    neutral_validation = stable7_size_neutral.get("validation") or {}
    inc_train = incremental.get("train") or {}
    inc_validation = incremental.get("validation") or {}
    checks = {
        "coverage_ge_0_75": min(
            float(raw_coverage.get("factor_non_null_ratio") or 0.0),
            float(neutral_coverage.get("factor_non_null_ratio") or 0.0),
        )
        >= MINIMUM_COVERAGE,
        "valid_dates_ge_500": min(
            int(raw_coverage.get("valid_dates") or 0),
            int(neutral_coverage.get("valid_dates") or 0),
        )
        >= MINIMUM_VALID_DATES,
        "raw_train_ic_ge_0_005": float(raw_train.get("directional_ic") or 0.0)
        >= MINIMUM_TRAIN_IC,
        "raw_validation_ic_positive": float(raw_validation.get("directional_ic") or 0.0)
        > 0.0,
        "raw_train_nw_p_le_0_20": _p_value(raw_train.get("nw_p")) <= MAX_NW_P,
        "size_neutral_train_ic_ge_0_005": float(
            neutral_train.get("directional_ic") or 0.0
        )
        >= MINIMUM_TRAIN_IC,
        "size_neutral_validation_ic_positive": float(
            neutral_validation.get("directional_ic") or 0.0
        )
        > 0.0,
        "size_neutral_train_nw_p_le_0_20": _p_value(neutral_train.get("nw_p"))
        <= MAX_NW_P,
        "incremental_train_positive": float(
            inc_train.get("directional_delta") or 0.0
        )
        > 0.0,
        "incremental_validation_nonnegative": float(
            inc_validation.get("directional_delta") or 0.0
        )
        >= 0.0,
        "incremental_train_nw_p_le_0_20": _p_value(inc_train.get("nw_p"))
        <= MAX_NW_P,
        "incremental_train_ci_low_positive": float(inc_train.get("ci_low") or 0.0) > 0.0,
        "global_fdr_q_le_0_20": all(
            isinstance(q_values.get(name), (int, float)) and float(q_values[name]) <= MAX_FDR_Q
            for name in (
                "stable7_raw",
                "stable7_size_neutral",
                "stable7_incremental_vs_control",
            )
        ),
    }
    diagnostics = {
        "recent_ic_positive": float(
            (stable7_raw.get("recent") or {}).get("directional_ic") or 0.0
        )
        > 0.0,
        "recent_incremental_positive": float(
            (incremental.get("recent") or {}).get("directional_delta") or 0.0
        )
        > 0.0,
    }
    row_count_pass = checks["coverage_ge_0_75"] and checks["valid_dates_ge_500"]
    directional_pass = (
        checks["raw_train_ic_ge_0_005"]
        and checks["raw_validation_ic_positive"]
        and checks["size_neutral_train_ic_ge_0_005"]
        and checks["size_neutral_validation_ic_positive"]
        and checks["incremental_train_positive"]
        and checks["incremental_validation_nonnegative"]
    )
    selection_pass = all(checks.values())
    if not row_count_pass:
        conclusion = "data_gap"
    elif not directional_pass:
        conclusion = "rejected"
    elif selection_pass:
        conclusion = "admitted_for_research"
    else:
        conclusion = "watch_only"
    return {
        "checks": checks,
        "diagnostics": diagnostics,
        "selection_pass": selection_pass,
        "conclusion": conclusion,
        "recent_is_diagnostic_only": True,
        "recent_negative_ignored_for_selection": True,
        "failed_checks": sorted(name for name, passed in checks.items() if not passed),
    }


def _bootstrap(ic: pl.DataFrame, *, label: str) -> dict[str, Any]:
    values = ic["ic"].to_numpy() if not ic.is_empty() else []
    if len(values) == 0:
        return {
            "mean": None,
            "ci_low": None,
            "ci_high": None,
            "prob_positive": None,
            "n": 0,
            "block_size": BOOTSTRAP_BLOCK,
            "n_bootstrap": BOOTSTRAP_RUNS,
        }
    seed = int(
        hashlib.sha256(f"{BOOTSTRAP_SEED}:{label}".encode()).hexdigest()[:8], 16
    )
    return block_bootstrap_mean_ci(
        values,
        block_size=BOOTSTRAP_BLOCK,
        n_bootstrap=BOOTSTRAP_RUNS,
        seed=seed,
    )


def _ic_summary(ic: pl.DataFrame, *, label: str) -> dict[str, Any]:
    values = ic["ic"].to_numpy() if not ic.is_empty() else []
    nw = stats_v2.newey_west_t(values, lag=HORIZON) if len(values) > HORIZON + 2 else None
    bootstrap = _bootstrap(ic, label=label)
    return {
        "n_dates": len(values),
        "mean_ic": round(float(values.mean()), 8) if len(values) else None,
        "directional_ic": round(float(values.mean()), 8) if len(values) else None,
        "positive_ratio": round(float((values > 0).mean()), 6) if len(values) else None,
        "nw_t": round(float(nw[0]), 8) if nw is not None else None,
        "nw_p": (
            round(float(stats_v2.normal_two_sided_p(nw[0])), 10)
            if nw is not None
            else None
        ),
        "ci_low": bootstrap["ci_low"],
        "ci_high": bootstrap["ci_high"],
        "prob_positive": bootstrap["prob_positive"],
        "bootstrap": bootstrap,
    }


def _delta_summary(
    left: pl.DataFrame,
    right: pl.DataFrame,
    *,
    label: str,
) -> dict[str, Any]:
    paired = (
        left.select(["date", pl.col("ic").alias("_left")])
        .join(
            right.select(["date", pl.col("ic").alias("_right")]),
            on="date",
            how="inner",
        )
        .with_columns((pl.col("_left") - pl.col("_right")).alias("ic"))
        .sort("date")
    )
    summary = _ic_summary(paired, label=label)
    return {
        **summary,
        "directional_delta": summary["directional_ic"],
        "nw_p": summary["nw_p"],
        "ci_low": summary["ci_low"],
        "ci_high": summary["ci_high"],
    }


def _coverage(frame: pl.DataFrame, signal_column: str) -> dict[str, Any]:
    eligible = frame.filter(pl.col("_research_window").is_in(["train", "validation"]))
    valid = eligible.filter(pl.col(signal_column).is_not_null())
    widths = valid.group_by("date").len().sort("date")["len"]
    return {
        "eligible_rows": eligible.height,
        "valid_rows": valid.height,
        "factor_non_null_ratio": (
            round(valid.height / eligible.height, 6) if eligible.height else 0.0
        ),
        "valid_dates": widths.len(),
        "minimum_cross_section": int(widths.min()) if widths.len() else 0,
        "median_cross_section": round(float(widths.median()), 3) if widths.len() else 0.0,
    }


def _split_frame(frame: pl.DataFrame, split: str) -> pl.DataFrame:
    return frame.filter(
        (pl.col("_research_window") == split)
        & pl.col("forward_return_5d").is_not_null()
    )


def _signal_stats(
    frame: pl.DataFrame,
    signal_column: str,
    *,
    label: str,
) -> tuple[dict[str, Any], dict[str, pl.DataFrame]]:
    ic_frames: dict[str, pl.DataFrame] = {}
    rows: dict[str, Any] = {}
    for split in ("train", "validation", "recent", "full_selection"):
        part = (
            frame.filter(
                (pl.col("_research_window").is_in(["train", "validation"]))
                & pl.col("forward_return_5d").is_not_null()
            )
            if split == "full_selection"
            else _split_frame(frame, split)
        )
        ic = calculate_rank_ic(
            part,
            signal_column,
            "forward_return_5d",
            minimum=MINIMUM_CROSS_SECTION,
        )
        ic_frames[split] = ic
        rows[split] = _ic_summary(ic, label=f"{label}:{split}")
    return {"coverage": _coverage(frame, signal_column), **rows}, ic_frames


def _control_core(root: Path, context: Any, membership: pl.DataFrame) -> pl.DataFrame:
    r530 = _load_module("research_r530_unified_factor_library_mc")
    r531 = _load_module("research_r531_factor_library_core")
    admitted = r531.load_admitted_candidates(root)
    by_family = {row.family_id: row for row in admitted}
    missing = sorted(set(CONTROL_FACTORS) - set(by_family))
    if missing:
        raise RuntimeError(f"control factors are missing from R530 admissions: {missing}")
    candidates = {family_id: by_family[family_id] for family_id in CONTROL_FACTORS}
    frames = {
        family_id: r530._factor_frame(
            admitted.candidate, admitted.parameter, context
        )
        for family_id, admitted in candidates.items()
    }
    representatives = [{"family_id": family_id} for family_id in CONTROL_FACTORS]
    return r531._core_frame(
        representatives,
        {key: SimpleNamespace(candidate=value.candidate) for key, value in candidates.items()},
        frames,
        membership,
    )


def _load_labelled_panel(root: Path) -> tuple[pl.DataFrame, pl.DataFrame, pl.DataFrame]:
    r547 = _load_module("research_r547_incremental_factor_screen")
    r530 = _load_module("research_r530_unified_factor_library_mc")
    membership = r547._load_membership(root)
    panel = r547._load_price_panel(root, membership).drop("forward_return_5d")
    panel = add_forward_return_label(
        panel,
        horizon=HORIZON,
        price_column="close",
        label_column="forward_return_5d",
    )
    panel = assign_research_window(panel, WINDOW)
    context = r530._load_context(root, membership)
    context.prices = panel
    context.extended["prices"] = panel
    stable7 = r547._stable_core(root, context, membership)
    control = _control_core(root, context, membership)
    return panel, stable7, control


def _equal_weight_summary(frame: pl.DataFrame) -> dict[str, Any]:
    daily = equal_weight_forward_return(
        frame, return_column="forward_return_5d", output_column="_ew_label_return"
    )
    daily = daily.join(
        frame.group_by("date").agg(
            pl.col("_research_window").drop_nulls().first().alias("_research_window")
        ),
        on="date",
        how="left",
    )
    output = {}
    for split in ("train", "validation", "recent", "full_selection"):
        part = (
            daily.filter(pl.col("_research_window").is_in(["train", "validation"]))
            if split == "full_selection"
            else daily.filter(pl.col("_research_window") == split)
        ).filter(pl.col("_ew_label_return").is_not_null())
        values = part["_ew_label_return"].to_numpy()
        bootstrap = (
            block_bootstrap_mean_ci(
                values,
                block_size=BOOTSTRAP_BLOCK,
                n_bootstrap=BOOTSTRAP_RUNS,
                seed=BOOTSTRAP_SEED + 500,
            )
            if len(values)
            else None
        )
        output[split] = {
            "n_dates": len(values),
            "mean_5d_label_return": (
                round(float(values.mean()), 8) if len(values) else None
            ),
            "median_5d_label_return": (
                round(float(sorted(values)[len(values) // 2]), 8) if len(values) else None
            ),
            "positive_ratio": round(float((values > 0).mean()), 6) if len(values) else None,
            "bootstrap": bootstrap,
        }
    return {
        "classification": "diagnostic benchmark only; overlapping five-day labels are not a portfolio",
        **output,
    }


def _trial_specs() -> list[dict[str, Any]]:
    return [
        {
            "candidate": candidate,
            "horizon": HORIZON,
            "window": WINDOW.as_dict(),
            "seed": BOOTSTRAP_SEED,
        }
        for candidate in TRIAL_CANDIDATES
    ]


def _register_trials(prereg_hash: str) -> dict[str, str]:
    registry = TrialRegistry(DATA)
    trial_ids = {}
    for spec in _trial_specs():
        trial = registry.register(
            trial_family=TRIAL_FAMILY,
            candidate=spec["candidate"],
            horizon=spec["horizon"],
            window=spec["window"],
            seed=spec["seed"],
            preregistration_sha256=prereg_hash,
        )
        trial_ids[spec["candidate"]] = trial.trial_id
    return trial_ids


def _build_metrics(
    work: pl.DataFrame,
    *,
    trial_ids: dict[str, str],
) -> dict[str, Any]:
    stable7_raw, stable7_raw_ic = _signal_stats(
        work, "stable7_raw", label="stable7_raw"
    )
    stable7_size, _stable7_size_ic = _signal_stats(
        work, "stable7_size_neutral", label="stable7_size_neutral"
    )
    control_raw, control_raw_ic = _signal_stats(work, "control_raw", label="control_raw")
    incremental_ic = {
        split: _delta_summary(
            stable7_raw_ic[split],
            control_raw_ic[split],
            label=f"incremental:{split}",
        )
        for split in ("train", "validation", "recent", "full_selection")
    }
    family_fdr_entries = [
        {"trial_id": trial_ids["stable7_raw"], "p_value": _p_value(stable7_raw["train"]["nw_p"])},
        {
            "trial_id": trial_ids["stable7_size_neutral"],
            "p_value": _p_value(stable7_size["train"]["nw_p"]),
        },
        {
            "trial_id": trial_ids["control_raw"],
            "p_value": _p_value(control_raw["train"]["nw_p"]),
        },
        {
            "trial_id": trial_ids["stable7_incremental_vs_control"],
            "p_value": _p_value(incremental_ic["train"]["nw_p"]),
        },
    ]
    fdr = TrialRegistry(DATA).preview_fdr(TRIAL_FAMILY, family_fdr_entries)
    q_values = {
        candidate: fdr["q_values"].get(trial_ids[candidate])
        for candidate in TRIAL_CANDIDATES
    }
    gate = screen_gate(
        stable7_raw=stable7_raw,
        stable7_size_neutral=stable7_size,
        incremental=incremental_ic,
        q_values=q_values,
    )
    industry_neutral, _ = _signal_stats(
        work, "stable7_industry_neutral", label="stable7_industry_neutral"
    )
    industry_size, _ = _signal_stats(
        work, "stable7_industry_size_neutral", label="stable7_industry_size_neutral"
    )
    _, correlations = pairwise_cross_sectional_correlation(
        work.filter(pl.col("_research_window") != "excluded"),
        {"stable7": "stable7_raw", "control": "control_raw"},
        minimum_symbols=MINIMUM_CROSS_SECTION,
    )
    return {
        "stable7": {
            "raw": stable7_raw,
            "size_neutral": stable7_size,
        },
        "control": {"raw": control_raw},
        "incremental_vs_control": incremental_ic,
        "sensitivity": {
            "industry_neutral": industry_neutral,
            "industry_size_neutral": industry_size,
            "industry_pit_class": "reconstruction_proxy",
            "primary_neutralization": "size_only; industry is sensitivity only",
        },
        "correlation": correlations.get("stable7|control")
        or correlations.get("control|stable7")
        or {},
        "equal_weight_benchmark": _equal_weight_summary(work),
        "trial_registry": {
            "trial_family": TRIAL_FAMILY,
            "scope_size": fdr["scope_size"],
            "fdr_scope_sha256": fdr["fdr_scope_sha256"],
            "trial_ids": trial_ids,
            "q_values": q_values,
            "selection_uses_recent": False,
            "correction_scope": "all completed and new trials in this frozen family",
        },
        "gate": gate,
        "window_diagnostics": window_diagnostics(
            work, WINDOW, label_column="forward_return_5d"
        ),
        "standard_validation": standard_validation_receipt(),
    }


def _prepare_work(root: Path) -> pl.DataFrame:
    panel, stable7, control = _load_labelled_panel(root)
    work = (
        panel.join(
            stable7.select("symbol", "date", pl.col("factor_value").alias("stable7_raw")),
            on=["symbol", "date"],
            how="inner",
        )
        .join(
            control.select("symbol", "date", pl.col("factor_value").alias("control_raw")),
            on=["symbol", "date"],
            how="inner",
        )
        .sort(["date", "symbol"])
    )
    work = size_neutral_score(
        work,
        score_column="stable7_raw",
        size_column="log_float_mv",
        output_column="stable7_size_neutral",
        minimum_cross_section=MINIMUM_CROSS_SECTION,
    )
    work = industry_neutral_score(
        work,
        score_column="stable7_raw",
        industry_column="industry_l1",
        output_column="stable7_industry_neutral",
    )
    work = industry_size_neutral_score(
        work,
        score_column="stable7_raw",
        industry_column="industry_l1",
        size_column="log_float_mv",
        output_column="stable7_industry_size_neutral",
        minimum_cross_section=MINIMUM_CROSS_SECTION,
    )
    return work


def _input_hashes(root: Path) -> dict[str, str]:
    event_sources = {
        "insider_events": "data/research/r90_insider_trade",
        "lhb_events": "data/research/r43_lhb",
        "repurchase_and_block_events": "data/research/external_r39",
        "analyst_events": "data/research/r47_analyst",
        "etf_flow": "data/research/r74_etf_flow",
        "qvix": "data/research/r75_qvix",
        "treasury": "data/research/r193_treasury",
        "hong_kong": "data/research/r195_hk",
    }
    return {
        "data_manifest": verify_sidecar(DATA_MANIFEST),
        **{
            f"preregistration_amendment_{index}": verify_sidecar(path)
            for index, path in enumerate(PREREG_AMENDMENTS, start=1)
        },
        **{
            f"superseded_preregistration_{index}": verify_sidecar(path)
            for index, path in enumerate(PREREG_CHAIN, start=1)
        },
        "r547_preregistration": verify_sidecar(R547_PREREG),
        "r547_result": verify_sidecar(R547_RESULT),
        "r526_manifest": verify_sidecar(R526_MANIFEST),
        "r547_runner": sha256(root / "scripts" / "research_r547_incremental_factor_screen.py"),
        "r530_runner": sha256(root / "scripts" / "research_r530_unified_factor_library_mc.py"),
        "r531_runner": sha256(root / "scripts" / "research_r531_factor_library_core.py"),
        "kline_daily_enriched": _directory_sha256(root / "data" / "kline_daily_enriched"),
        "kline_index_daily": _directory_sha256(root / "data" / "kline_index_daily"),
        "alt_hs300_versioned_timeseries": _directory_sha256(
            root / "data" / "ext_data" / "alt_hs300_v2_2026_11_30" / "timeseries"
        ),
        "alt_hs300_versioned_config": sha256(
            root / "data" / "ext_data" / "alt_hs300_v2_2026_11_30" / "config.json"
        ),
        "industry_extension": sha256(root / "data" / "ext_data" / "ext_hy_ths" / "part.parquet"),
        "alt_hs300_config": sha256(root / "data" / "ext_data" / "alt_hs300" / "config.json"),
        **{
            name: _directory_sha256(root / relative)
            for name, relative in event_sources.items()
        },
    }


def scientific_design() -> dict[str, Any]:
    return {
        "stable7_spec": [dict(row) for row in STABLE7_SPEC],
        "control_factors": list(CONTROL_FACTORS),
        "trial_family": TRIAL_FAMILY,
        "candidates": list(TRIAL_CANDIDATES),
        "label": f"forward_return_{HORIZON}d from enriched close with global trading calendar",
        "extension_data": {
            "dataset": "data/ext_data/alt_hs300_v2_2026_11_30/timeseries",
            "selection": "versioned full table preferred by the shared research loader",
        },
        "window": WINDOW.as_dict(),
        "minimum_cross_section": MINIMUM_CROSS_SECTION,
        "minimum_coverage": MINIMUM_COVERAGE,
        "minimum_valid_dates": MINIMUM_VALID_DATES,
        "minimum_train_ic": MINIMUM_TRAIN_IC,
        "nw_max_p": MAX_NW_P,
        "fdr_q_max": MAX_FDR_Q,
        "bootstrap": {
            "method": "moving_block_bootstrap",
            "block_size": BOOTSTRAP_BLOCK,
            "paths": BOOTSTRAP_RUNS,
            "seed": BOOTSTRAP_SEED,
        },
        "masking": {
            "train": "label_end <= train_end",
            "validation": "date >= validation_start and label_end <= validation_end",
            "recent": "date >= recent_start; disclosure only",
            "purge": "labels crossing train/validation boundaries are excluded",
            "embargo_sessions": WINDOW.embargo_sessions,
        },
        "neutralization": {
            "primary": "raw and size-neutral",
            "industry": "sensitivity only because publication time is reconstructed",
        },
        "standard_validation": standard_validation_receipt(),
        "execution": {
            "matching": "signal_close_to_t5_close_return",
            "cost_multiplier": 2,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }


def freeze_preregistration(root: Path) -> Path:
    root = Path(root)
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        raise FileExistsError(f"stable7 rerun preregistration already exists: {PREREG}")
    verify_research_data_manifest(DATA_MANIFEST, _source_root())
    design = scientific_design()
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": (
            "Does the frozen R547 stable7 signal retain positive five-day rank IC under "
            "label-completion purge, size-neutralization, and a two-factor control?"
        ),
        "hypothesis": (
            "Stable7 has positive train and validation 5-day IC, adds incremental IC over "
            "the frozen dividend-yield plus ATR-risk control, and survives global family FDR."
        ),
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "data_source": "project_data_with_reconstructed_pit",
        "input_hashes": _input_hashes(root),
        "parameters": {
            **design,
            "supersedes_preregistration_chain": [
                {
                    "path": path.relative_to(ROOT).as_posix(),
                    "sha256": verify_sidecar(path),
                }
                for path in PREREG_CHAIN
            ],
            "amendment_chain": [
                {
                    "path": path.relative_to(ROOT).as_posix(),
                    "sha256": verify_sidecar(path),
                }
                for path in PREREG_AMENDMENTS
            ],
        },
        "sample": WINDOW.as_dict(),
        "execution": design["execution"],
        "gates": {
            "coverage_min": MINIMUM_COVERAGE,
            "valid_dates_min": MINIMUM_VALID_DATES,
            "train_ic_min": MINIMUM_TRAIN_IC,
            "validation_ic_positive": True,
            "incremental_train_positive": True,
            "incremental_validation_nonnegative": True,
            "nw_p_max": MAX_NW_P,
            "global_fdr_q_max": MAX_FDR_Q,
            "bootstrap_ci_low_positive": True,
            "recent_policy": "diagnostic_only_not_used_for_selection",
        },
        "falsification_checks": [
            "train_and_validation_use_label_end_after_horizon",
            "recent_not_used_for_selection",
            "raw_and_size_neutral_ic_positive",
            "incremental_ic_over_two_factor_control",
            "global_family_bh_fdr",
            "no_portfolio_return_claim",
        ],
        "output_policy": design["output_policy"],
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    ResearchPreregistration.model_validate(payload)
    raw = (
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")
    _write_immutable(PREREG, raw)
    return PREREG


def _source_root() -> Path:
    configured = os.environ.get("TSP_RESEARCH_SOURCE_ROOT")
    return Path(configured).resolve() if configured else ROOT.resolve()


def _verify_binding(root: Path) -> str:
    prereg_hash = verify_sidecar(PREREG)
    prereg = json.loads(PREREG.read_text(encoding="utf-8"))
    if prereg["runner_sha256"] != sha256(Path(__file__).resolve()):
        raise RuntimeError("stable7 rerun runner hash no longer matches preregistration")
    for name, expected in _input_hashes(root).items():
        if prereg["input_hashes"].get(name) != expected:
            raise RuntimeError(f"stable7 rerun input changed: {name}")
    verify_research_data_manifest(DATA_MANIFEST, _source_root())
    return prereg_hash


def render_markdown(payload: dict[str, Any]) -> str:
    metrics = payload["metrics"]
    gate = metrics["gate"]
    raw = metrics["stable7"]["raw"]
    neutral = metrics["stable7"]["size_neutral"]
    incremental = metrics["incremental_vs_control"]
    lines = [
        "# Stable7 五日标签最小复跑",
        "",
        "> 这是统计 IC 筛选，不是组合收益、交易或生产启用结论。",
        "",
        "## 冻结参数",
        "",
        f"- stable7：{', '.join(row['family_id'] for row in STABLE7_SPEC)}",
        f"- 对照：{', '.join(CONTROL_FACTORS)}",
        f"- 标签：`forward_return_{HORIZON}d`，`label_end` 参与训练/验证切割",
        f"- 结论：`{payload['conclusion']}`",
        "",
        "## IC 与中性化",
        "",
        "| 口径 | train IC | validation IC | recent IC | train NW p | train block CI low | q |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
        f"| stable7 raw | {raw['train']['directional_ic']} | "
        f"{raw['validation']['directional_ic']} | {raw['recent']['directional_ic']} | "
        f"{raw['train']['nw_p']} | {raw['train']['ci_low']} | "
        f"{metrics['trial_registry']['q_values']['stable7_raw']} |",
        f"| stable7 size-neutral | {neutral['train']['directional_ic']} | "
        f"{neutral['validation']['directional_ic']} | {neutral['recent']['directional_ic']} | "
        f"{neutral['train']['nw_p']} | {neutral['train']['ci_low']} | "
        f"{metrics['trial_registry']['q_values']['stable7_size_neutral']} |",
        f"| incremental vs control | {incremental['train']['directional_delta']} | "
        f"{incremental['validation']['directional_delta']} | "
        f"{incremental['recent']['directional_delta']} | "
        f"{incremental['train']['nw_p']} | {incremental['train']['ci_low']} | "
        f"{metrics['trial_registry']['q_values']['stable7_incremental_vs_control']} |",
        "",
        "## 门禁",
        "",
        *[
            f"- {name}: {'通过' if passed else '失败'}"
            for name, passed in gate["checks"].items()
        ],
        f"- recent 仅诊断：{gate['recent_is_diagnostic_only']}",
        "",
        "## 全局 FDR",
        "",
        f"- trial family：`{TRIAL_FAMILY}`",
        f"- scope size：{metrics['trial_registry']['scope_size']}",
        f"- scope sha256：`{metrics['trial_registry']['fdr_scope_sha256']}`",
        "- 校正范围包含本 family 已登记和本次全部试验；recent 不参与选择。",
        "",
        "## 边界",
        "",
        "- 成分与行业为重建代理，不是严格 PIT；行业中性只作敏感性分析。",
        "- 财务字段使用法定截止日 fallback + T+1，未取得首次披露和重述版本。",
        "- 五日重叠标签不是可交易组合；等权均值仅作诊断基准。",
        "- 标准 GBM 和参数 MC 显式标记为 not_applicable；若统计门禁通过，下一步才是独立正式组合研究。",
        "- 无 active_version、订单、纸面目标或生产启用。",
        "",
    ]
    return "\n".join(lines)


def publish_result(payload: dict[str, Any], prereg_hash: str) -> tuple[dict[str, Any], dict[str, str]]:
    prereg = json.loads(PREREG.read_text(encoding="utf-8"))
    result = ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": RESEARCH_ID,
            "research_type": RESEARCH_TYPE,
            "runner": RUNNER,
            "runner_sha256": prereg["runner_sha256"],
            "preregistration_sha256": prereg_hash,
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "conclusion": payload["conclusion"],
            "gate_results": payload["metrics"]["gate"],
            "metrics": payload["metrics"],
            "source_result_hashes": [
                sha256(R547_RESULT),
                sha256(R526_MANIFEST),
                sha256(DATA_MANIFEST),
            ],
            "formal_evidence": None,
            "known_limits": payload["known_limits"],
            "negative_knowledge": payload["negative_knowledge"],
            "output_policy": payload["output_policy"],
        }
    )
    published = publish_research_artifacts(
        DATA,
        preregistration_path=PREREG,
        result=result,
        markdown=render_markdown(payload),
        operation="stable7_minimum_5d_rerun_published",
    )
    return published.__dict__, {
        candidate: trial_id
        for candidate, trial_id in payload["metrics"]["trial_registry"]["trial_ids"].items()
    }


def run_study(root: Path) -> dict[str, Any]:
    prereg_hash = _verify_binding(root)
    trial_ids = _register_trials(prereg_hash)
    work = _prepare_work(root)
    metrics = _build_metrics(work, trial_ids=trial_ids)
    gate = metrics["gate"]
    negative = []
    if gate["conclusion"] != "admitted_for_research":
        negative = [
            f"{name} failed" for name, passed in gate["checks"].items() if not passed
        ]
        if not negative:
            negative = ["recent diagnostics were not allowed to rescue selection"]
    return {
        "conclusion": gate["conclusion"],
        "metrics": metrics,
        "known_limits": [
            "Historical HS300 membership and industry vintages are reconstructed project inputs.",
            "Financial availability uses statutory-deadline fallback plus T+1; restatement chronology is incomplete.",
            "Five-day labels overlap and are suitable for IC statistics, not a portfolio return claim.",
            "Industry neutralization is a sensitivity analysis because publication vintage is unavailable.",
            "Recent results are already observed and are disclosure-only for selection.",
            "No leverage, active version, order, paper target, or production enablement is produced.",
        ],
        "negative_knowledge": negative,
        "output_policy": scientific_design()["output_policy"],
    }


def _record_trial_results(
    published: dict[str, Any],
    trial_ids: dict[str, str],
    metrics: dict[str, Any],
) -> dict[str, Any]:
    registry = TrialRegistry(DATA)
    p_values = {
        "stable7_raw": _p_value(metrics["stable7"]["raw"]["train"]["nw_p"]),
        "stable7_size_neutral": _p_value(
            metrics["stable7"]["size_neutral"]["train"]["nw_p"]
        ),
        "control_raw": _p_value(metrics["control"]["raw"]["train"]["nw_p"]),
        "stable7_incremental_vs_control": _p_value(
            metrics["incremental_vs_control"]["train"]["nw_p"]
        ),
    }
    result_hash = str(published["result_sha256"])
    recorded = registry.record_results(
        [
            {
                "trial_id": trial_ids[candidate],
                "p_value": p_values[candidate],
                "result_sha256": result_hash,
            }
            for candidate in TRIAL_CANDIDATES
        ],
        trial_family=TRIAL_FAMILY,
    )
    closure = registry.close_family(TRIAL_FAMILY)
    registry_path = registry.path
    registry_sha = sha256(registry_path)
    record = ResearchLedger(DATA).append(
        "research_trial_registry_updated",
        actor="research",
        payload={
            "evidence_refs": [
                {
                    "path": published["result_path"].relative_to(ROOT).as_posix(),
                    "sha256": result_hash,
                },
                {
                    "path": registry_path.relative_to(ROOT).as_posix(),
                    "sha256": registry_sha,
                },
            ],
            "input_fingerprints": {
                "trial_family": TRIAL_FAMILY,
                "fdr_scope_sha256": recorded["fdr_scope_sha256"],
                "trial_registry_sha256": registry_sha,
            },
            "metrics": {
                "scope_size": recorded["scope_size"],
                "q_values": recorded["q_values"],
            },
            "verdict": metrics["gate"]["conclusion"],
            "reason": "Global family FDR registry completed after immutable result publication.",
        },
    )
    return {
        "registry": recorded,
        "closure": closure,
        "ledger_record_id": record.record_id,
    }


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
    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("stable7 rerun result already exists; refusing overwrite")
    payload = run_study(ROOT)
    prereg_hash = verify_sidecar(PREREG)
    published, trial_ids = publish_result(payload, prereg_hash)
    registry = _record_trial_results(published, trial_ids, payload["metrics"])
    print(
        json.dumps(
            {
                "conclusion": payload["conclusion"],
                "failed_checks": payload["metrics"]["gate"]["failed_checks"],
                "published_result": str(published["result_path"]),
                "ledger_record_id": published["ledger_record_id"],
                "trial_registry": registry,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
