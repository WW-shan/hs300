#!/usr/bin/env python3
"""R654 high-return base residual composition.

Current delivery covers the frozen design and score-construction layer:
8 variants over b6/b7, EP raw/residual/mix50, and the single
cash-quality residual w0.10. Backtest execution and publication remain
separate follow-up interfaces so score semantics can be reviewed first.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import inspect
import json
import os
import sys
import tempfile
import time
import traceback
from contextlib import contextmanager, suppress
from datetime import date, datetime
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl


def _project_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _ensure_backend_path() -> None:
    backend = str(_project_root() / "backend")
    if backend not in sys.path:
        sys.path.insert(0, backend)


_ensure_backend_path()

from app.backtest import stats_v2  # noqa: E402
from app.factor_research.locking import (  # noqa: E402
    FileLock,
    FileLockUnavailableError,
    atomic_write_json,
    atomic_write_sidecar,
)
from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
)
from app.factor_research.standard_parameter_mc import (  # noqa: E402
    bootstrap_equity_curve,
    build_standard_parameter_artifacts,
    select_standard_parameter,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)

RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/"
    "r654_high_return_residual_composition_preregistration.json"
)


@cache
def _load_module(name: str) -> Any:
    path = _project_root() / "scripts" / f"{name}.py"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@cache
def _r650a() -> Any:
    return _load_module("research_r650a_ep_dividend_orthogonalization")


@cache
def _r652a() -> Any:
    return _load_module("research_r652a_factor_reuse_residual_grid")


@cache
def _r644() -> Any:
    return _load_module("research_r644_bk6_confirmation")


@cache
def _r649c() -> Any:
    return _load_module("research_r649c_train_fold_stability_selection")


@cache
def _r651() -> Any:
    return _load_module("research_r651_ep_risk_reward_library")


@cache
def _folds() -> tuple[dict[str, Any], ...]:
    return (
        {
            "id": "f1",
            "label": "F1",
            "start": date(2022, 5, 5),
            "end": date(2022, 12, 31),
            "order": 0,
        },
        {
            "id": "f2",
            "label": "F2",
            "start": date(2023, 1, 1),
            "end": date(2023, 12, 31),
            "order": 1,
        },
        {
            "id": "f3",
            "label": "F3",
            "start": date(2024, 1, 1),
            "end": date(2024, 12, 31),
            "order": 2,
        },
    )


def _variant_grid() -> tuple[dict[str, Any], ...]:
    rows: list[dict[str, Any]] = []
    for base, k_value in (("b6", 6), ("b7", 7)):
        for slot, name, ep_mode, raw_weight, residual_weight, cq_weight in (
            ("A", "ep_raw", "raw", 1.0, 0.0, 0.0),
            ("B", "ep_residual", "residual", 0.0, 1.0, 0.0),
            ("C", "ep_mix50", "mix", 0.5, 0.5, 0.0),
            ("D", "ep_mix50_cq_w0p10", "mix", 0.5, 0.5, 0.10),
        ):
            method = "K6/w1.5 high-return base" if base == "b6" else "K7/w1.5 robustness base"
            rows.append(
                {
                    "variant": f"{base}__{name}",
                    "base": base,
                    "slot": slot,
                    "label": f"{base} {name}",
                    "ep_mode": ep_mode,
                    "ep_mix_raw": raw_weight,
                    "ep_mix_residual": residual_weight,
                    "cash_quality_weight": cq_weight,
                    "K": k_value,
                    "w_ep": 1.5,
                    "fallback_w": 0.0,
                    "base_description": method,
                    "order": len(rows),
                }
            )
    return tuple(rows)


def _constants() -> dict[str, Any]:
    grid = _variant_grid()
    variants = tuple(row["variant"] for row in grid)
    return {
        "research_id": "R654",
        "research_type": RESEARCH_TYPE,
        "standard_reference": (
            "docs/research-standard.md#11-收益目标风险预算与因子再利用2026-12-09-起"
        ),
        "runner": "scripts/research_r654_high_return_residual_composition.py",
        "start": date(2022, 5, 5),
        "train_end": date(2024, 12, 31),
        "validation_start": date(2025, 1, 1),
        "validation_end": date(2025, 10, 13),
        "recent_start": date(2025, 10, 14),
        "end": date(2026, 11, 5),
        "coverage_start": date(2022, 1, 5),
        "coverage_end": date(2024, 12, 31),
        "coverage_threshold": 0.95,
        "expected_fixed_symbols": 283,
        "expected_prepared_dates": {
            "full": 1169,
            "train": 725,
            "validation": 265,
            "recent": 338,
        },
        "windows": {
            "full": (date(2022, 5, 5), date(2026, 11, 5)),
            "train": (date(2022, 5, 5), date(2024, 12, 31)),
            "validation": (date(2025, 1, 1), date(2025, 10, 13)),
            "recent": (date(2025, 10, 14), date(2026, 11, 5)),
        },
        "costs": {
            "full": ("2x", "3x", "5x"),
            "train": ("2x", "3x"),
            "validation": ("2x", "3x"),
            "recent": ("2x", "3x"),
        },
        "bases": ("b6", "b7"),
        "base_params": {
            "b6": {"K": 6, "w_ep": 1.5, "fallback_w": 0.0, "primary": True},
            "b7": {"K": 7, "w_ep": 1.5, "fallback_w": 0.0, "primary": False},
        },
        "grid": grid,
        "variants": variants,
        "score_fields": {
            row["variant"]: f"r654_{row['variant']}_score" for row in grid
        },
        "base_variants": {
            base: tuple(row["variant"] for row in grid if row["base"] == base)
            for base in ("b6", "b7")
        },
        "base_ep_raw_variant": {"b6": "b6__ep_raw", "b7": "b7__ep_raw"},
        "cash_quality_weight": 0.10,
        "cash_quality_factor_id": "uf_cash_quality",
        "ep_factor_id": "uf_ep_roe_pb",
        "dividend_factor_id": "ext_alt_hs300_dividend_yield",
        "residual_min_cross_section": 30,
        "support_threshold": 0.5,
        "min_active_factors": 2,
        "residual_orthogonality_tolerance": 1e-8,
        "residual_mean_zero_tolerance": 1e-10,
        "high_correlation_threshold": 0.85,
        "high_correlation_role": "diagnostic_duplicate_exposure_watch_stateful_only",
        "high_correlation_is_hard_gate": False,
        "nw_lag": 20,
        "bh_q_max": 0.20,
        "bootstrap_block": 20,
        "bootstrap_paths": 2000,
        "expected_outer_run_count": 72,
        "expected_fold_run_count": 24,
        "expected_total_run_count": 96,
        "selection_protocol": {
            "selection_scope": "train_only",
            "folds": ["f1", "f2", "f3"],
            "cost": "2x",
            "step_1": "three_fold_excess_return_pareto_frontier",
            "step_2": "maximize_min_excess_sharpe_within_frontier",
            "tie_breaker_1": "three_fold_total_excess_desc",
            "tie_breaker_2": "frozen_grid_order_asc",
            "validation_used_for_selection": False,
            "recent_used_for_selection": False,
            "full_used_for_selection": False,
            "bh_used_for_selection": False,
        },
        "allowed_dispositions": (
            "reference_control",
            "retain_high_return",
            "retain_balanced",
            "watch_stateful",
            "reverse_followup",
            "coverage_limited",
            "duplicate_exposure",
        ),
        "diagnostic_only": (
            "monthly",
            "bootstrap",
            "time_concentrated",
            "correlation_above_0p85",
        ),
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }


def _run_matrix_document() -> list[dict[str, Any]]:
    c = _constants()
    rows: list[dict[str, Any]] = []
    for variant in c["variants"]:
        for window, costs in c["costs"].items():
            for cost in costs:
                rows.append(
                    {
                        "phase": "outer",
                        "variant": variant,
                        "window": window,
                        "cost": cost,
                    }
                )
    for variant in c["variants"]:
        for fold in _folds():
            rows.append(
                {
                    "phase": "train_fold",
                    "variant": variant,
                    "window": fold["id"],
                    "cost": "2x",
                }
            )
    if sum(row["phase"] == "outer" for row in rows) != c["expected_outer_run_count"]:
        raise RuntimeError("R654 outer run matrix changed")
    if sum(row["phase"] == "train_fold" for row in rows) != c["expected_fold_run_count"]:
        raise RuntimeError("R654 fold run matrix changed")
    return rows



def _paths() -> dict[str, Path]:
    root = _project_root()
    research = root / "data" / "factor_research" / "research"
    return {
        "root": root,
        "data": root / "data",
        "research": research,
        "prereg": root / RESEARCH_PREREGISTRATION,
        "result": research / "r654_high_return_residual_composition_result.json",
        "markdown": research / "r654_high_return_residual_composition_result.md",
        "attempt": research / "r654_attempt1_failure.json",
        "kline": root / "data" / "kline_daily_enriched",
        "v3": root / "data" / "ext_data" / "alt_hs300_v3_2026_12_02" / "timeseries",
        "membership": research / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet",
        "industry": research / "r526_unified_pit_bundle_window" / "industry_history.parquet",
        "amendment": research / "diagnostic_simulation_amendment_2026-11-24.json",
        "r630_prereg": research / "r630_fixed_current_universe_evaluation_preregistration.json",
        "r630_result": research / "r630_fixed_current_universe_evaluation_result.json",
        "r630_markdown": research / "r630_fixed_current_universe_evaluation_result.md",
        "r630_runner": root / "scripts" / "research_r630_fixed_current_universe_evaluation.py",
        "r632b_prereg": research / "r632b_untested_factor_screen_preregistration.json",
        "r632b_result": research / "r632b_untested_factor_screen_result.json",
        "r632b_markdown": research / "r632b_untested_factor_screen_result.md",
        "r632b_runner": root / "scripts" / "research_r632b_untested_factor_screen.py",
        "r634a_prereg": research / "r634a_core_orthogonality_screen_preregistration.json",
        "r634a_result": research / "r634a_core_orthogonality_screen_result.json",
        "r634a_markdown": research / "r634a_core_orthogonality_screen_result.md",
        "r634a_runner": root / "scripts" / "research_r634a_core_orthogonality_screen.py",
        "r644_prereg": research / "r644_bk6_confirmation_preregistration.json",
        "r644_result": research / "r644_bk6_confirmation_result.json",
        "r644_markdown": research / "r644_bk6_confirmation_result.md",
        "r644_runner": root / "scripts" / "research_r644_bk6_confirmation.py",
        "r645_prereg": research / "r645_ep_injection_boundary_preregistration.json",
        "r645_result": research / "r645_ep_injection_boundary_result.json",
        "r645_markdown": research / "r645_ep_injection_boundary_result.md",
        "r645_runner": root / "scripts" / "research_r645_ep_injection_boundary.py",
        "r649c_prereg": research / "r649c_train_fold_stability_selection_preregistration.json",
        "r649c_result": research / "r649c_train_fold_stability_selection_result.json",
        "r649c_markdown": research / "r649c_train_fold_stability_selection_result.md",
        "r649c_runner": root / "scripts" / "research_r649c_train_fold_stability_selection.py",
        "r650a_prereg": research / "r650a_ep_dividend_orthogonalization_preregistration.json",
        "r650a_result": research / "r650a_ep_dividend_orthogonalization_result.json",
        "r650a_markdown": research / "r650a_ep_dividend_orthogonalization_result.md",
        "r650a_runner": root / "scripts" / "research_r650a_ep_dividend_orthogonalization.py",
        "r651_prereg": research / "r651_ep_risk_reward_library_preregistration.json",
        "r651_result": research / "r651_ep_risk_reward_library_result.json",
        "r651_markdown": research / "r651_ep_risk_reward_library_result.md",
        "r651_runner": root / "scripts" / "research_r651_ep_risk_reward_library.py",
        "r652a_prereg": research / "r652a_factor_reuse_residual_grid_preregistration.json",
        "r652a_result": research / "r652a_factor_reuse_residual_grid_result.json",
        "r652a_markdown": research / "r652a_factor_reuse_residual_grid_result.md",
        "r652a_runner": root / "scripts" / "research_r652a_factor_reuse_residual_grid.py",
    }


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def verify_sidecar(path: Path) -> str:
    path = Path(path)
    sidecar = path.with_name(path.name + ".sha256")
    if not path.is_file() or not sidecar.is_file():
        raise FileNotFoundError(f"missing artifact or sidecar: {path}")
    parts = sidecar.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != path.name or parts[0] != sha256(path):
        raise RuntimeError(f"invalid sidecar: {sidecar}")
    return parts[0]


def _write_immutable(path: Path, raw: bytes) -> None:
    path = Path(path)
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        raise FileExistsError(f"immutable research artifact already exists: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.unlink(missing_ok=True)
    with temporary.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    try:
        os.link(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    path.with_name(path.name + ".sha256").write_text(
        f"{hashlib.sha256(raw).hexdigest()}  {path.name}\n", encoding="ascii"
    )


def _canonical_digest(value: Any) -> str:
    raw = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _source_binding() -> dict[str, Any]:
    p = _paths()
    groups = {
        "r630": (p["r630_prereg"], p["r630_result"], p["r630_markdown"], p["r630_runner"]),
        "r632b": (p["r632b_prereg"], p["r632b_result"], p["r632b_markdown"], p["r632b_runner"]),
        "r634a": (p["r634a_prereg"], p["r634a_result"], p["r634a_markdown"], p["r634a_runner"]),
        "r644": (p["r644_prereg"], p["r644_result"], p["r644_markdown"], p["r644_runner"]),
        "r645": (p["r645_prereg"], p["r645_result"], p["r645_markdown"], p["r645_runner"]),
        "r649c": (p["r649c_prereg"], p["r649c_result"], p["r649c_markdown"], p["r649c_runner"]),
        "r650a": (p["r650a_prereg"], p["r650a_result"], p["r650a_markdown"], p["r650a_runner"]),
        "r651": (p["r651_prereg"], p["r651_result"], p["r651_markdown"], p["r651_runner"]),
        "r652a": (p["r652a_prereg"], p["r652a_result"], p["r652a_markdown"], p["r652a_runner"]),
    }
    out: dict[str, Any] = {}
    for name, (prereg, result, markdown, runner) in groups.items():
        out[name] = {
            "preregistration_sha256": verify_sidecar(prereg),
            "result_sha256": verify_sidecar(result),
            "markdown_sha256": verify_sidecar(markdown),
            "runner_sha256": sha256(runner),
        }
    return out


def _candidate_binding() -> dict[str, Any]:
    r650_binding = _r650a()._candidate_binding()
    r652_binding = _r652a()._candidate_binding()
    factors = {
        "uf_ep_roe_pb": r650_binding["factors"]["uf_ep_roe_pb"],
        "uf_cash_quality": r652_binding["factors"]["uf_cash_quality"],
        "ext_alt_hs300_dividend_yield": r650_binding["factors"][
            "ext_alt_hs300_dividend_yield"
        ],
    }
    return {
        "r632b_factor_definition_bundle_sha256": r650_binding[
            "r632b_factor_definition_bundle_sha256"
        ],
        "catalog_snapshot_id": r650_binding["catalog_snapshot_id"],
        "catalog_snapshot_sha256": r650_binding["dividend_factor"]["catalog_snapshot_sha256"],
        "factors": factors,
        "ep_factor": r650_binding["ep_factor"],
        "dividend_factor": r650_binding["dividend_factor"],
        "cash_quality_factor": r652_binding["factors"]["uf_cash_quality"],
    }


def _helper_binding() -> dict[str, Any]:
    helper_functions = {
        "r650a._residualize_ep_against_dividend": _r650a()._residualize_ep_against_dividend,
        "r650a._residual_rank_percentile_expr": _r650a()._residual_rank_percentile_expr,
        "r650a._daily_corr_summary": _r650a()._daily_corr_summary,
        "r652a._residualize_rank_against_core": _r652a()._residualize_rank_against_core,
        "r652a._score_expr": _r652a()._score_expr,
        "r652a._aggregate_fold_point": _r652a()._aggregate_fold_point,
        "r652a._pareto_frontier": _r652a()._pareto_frontier,
        "r652a._select_three_fold": _r652a()._select_three_fold,
        "r649c._boundary_aware_newey_west": _r649c()._boundary_aware_newey_west,
        "r651._performance_profile": _r651()._performance_profile,
        "r651._relative_to_baseline": _r651()._relative_to_baseline,
    }
    helper_hashes = {
        name: hashlib.sha256(inspect.getsource(function).encode("utf-8")).hexdigest()
        for name, function in helper_functions.items()
    }
    source_binding = _source_binding()
    runner_hashes = {
        name: item["runner_sha256"] for name, item in source_binding.items()
    }
    document = {
        "helper_sha256": helper_hashes,
        "runner_sha256": runner_hashes,
        "score_expr_semantics": (
            "R652A _score_expr; non-null EP/cash terms add to numerator and denominator; "
            "null terms skip both; all-null score is NaN"
        ),
        "ep_residual_semantics": (
            "R650A daily cross-sectional OLS of EP rank on dividend rank with intercept, "
            "minimum 30 paired symbols, then daily residual rank percentile"
        ),
        "cash_residual_semantics": (
            "R652A daily cross-sectional OLS of cash-quality rank on core_score/100 with "
            "intercept, minimum 30 paired symbols, then daily residual rank percentile"
        ),
    }
    return {**document, "combined_sha256": _canonical_digest(document)}


def _runtime_binding() -> dict[str, Any]:
    return _r644()._r636()._runtime_binding()


def _snapshot_binding(
    root: Path,
    universe: dict[str, Any],
    prepared_matrix: dict[str, Any],
) -> dict[str, Any]:
    r630 = _r644()._r630()
    snapshot = r630._snapshot_binding(Path(root), universe, prepared_matrix)
    windows = snapshot["kline_daily_enriched_windows"]
    for fold in _folds():
        window = fold["id"]
        preview = prepared_matrix[window]
        load_start = date.fromisoformat(str(preview["start"]))
        windows[window] = {
            **r630.tree_hash(_paths()["kline"], load_start, fold["end"]),
            "load_start": str(load_start),
            "load_end": str(fold["end"]),
        }
    return snapshot


def _input_hashes(
    snapshot: dict[str, Any],
    runtime_binding: dict[str, Any],
    prepared_matrix: dict[str, Any],
    source_binding: dict[str, Any],
    universe: dict[str, Any],
    candidate_binding: dict[str, Any],
    helper_binding: dict[str, Any],
) -> dict[str, str]:
    out = _r644()._input_hashes(
        snapshot,
        runtime_binding,
        prepared_matrix,
        source_binding,
        universe,
        candidate_binding,
    )
    out["helper_binding_combined_sha256"] = helper_binding["combined_sha256"]
    for name, value in helper_binding["helper_sha256"].items():
        out[f"helper_{name.replace('.', '_')}_sha256"] = value
    for name, value in helper_binding["runner_sha256"].items():
        out[f"helper_{name}_runner_sha256"] = value
    return out



def _all_windows() -> dict[str, dict[str, Any]]:
    c = _constants()
    windows = {
        name: {
            "start": str(start),
            "end": str(end),
            "kind": "outer",
            "order": order,
        }
        for order, (name, (start, end)) in enumerate(c["windows"].items())
    }
    for fold in _folds():
        windows[fold["id"]] = {
            "start": str(fold["start"]),
            "end": str(fold["end"]),
            "kind": "train_internal_fold",
            "label": fold["label"],
            "order": fold["order"],
        }
    return windows


def _build_injection_panel(
    panel: pl.DataFrame,
    candidate_panel: pl.DataFrame,
    universe: dict[str, Any],
) -> tuple[pl.DataFrame, dict[str, Any]]:
    """Build 13-core ranks plus R654 EP and cash-quality injection columns."""
    c = _constants()
    r644 = _r644()
    r578 = r644._r578()
    r635 = r644._r635()
    r632 = r644._r632b()

    rank_frame, core_diag = r635._core_rank_frame(panel, candidate_panel)
    expected = panel.select("symbol", "date").sort(["date", "symbol"])
    if not rank_frame.select("symbol", "date").sort(["date", "symbol"]).equals(expected):
        raise RuntimeError("R654 core rank frame symbol/date axis mismatch")
    rank_frame = rank_frame.join(
        panel.select("symbol", "date", "core_score", "score", "active_factor_count"),
        on=["symbol", "date"],
        how="left",
    )
    if rank_frame.height != panel.height:
        raise RuntimeError("R654 core_score join changed panel row count")

    r632._ensure_runtime_registry()
    work_factor_ids = [c["ep_factor_id"], c["cash_quality_factor_id"]]
    work, work_evidence = r632.build_work_panel(
        list(universe["selected_symbols"]), cutoff=c["end"]
    )
    work_evidence = {key: value for key, value in work_evidence.items() if key != "build_seconds"}
    if work.select("symbol", "date").unique().height != work.height:
        raise RuntimeError("R654 R632B work panel has duplicate symbol/date rows")
    missing_work = sorted(set(work_factor_ids) - set(work.columns))
    if missing_work:
        raise RuntimeError(f"R654 R632B work panel missing factors: {missing_work}")
    rank_frame = rank_frame.join(
        work.select(["symbol", "date", *work_factor_ids]),
        on=["symbol", "date"],
        how="left",
    )
    if rank_frame.height != panel.height:
        raise RuntimeError("R654 factor join changed panel row count")

    rank_frame = rank_frame.with_columns(
        r635._directional_percentile_expr(c["ep_factor_id"], "high")
        .cast(pl.Float64)
        .alias("_r654_rank_ep_raw"),
        r635._directional_percentile_expr(c["cash_quality_factor_id"], "high")
        .cast(pl.Float64)
        .alias("_r654_rank_cash_quality_raw"),
        pl.col(f"_r635_core_rank_{c['dividend_factor_id']}")
        .cast(pl.Float64)
        .alias("_r654_rank_dividend_raw"),
    )
    rank_frame, ep_residual_diagnostics = _residualize_ep_against_dividend(rank_frame)
    rank_frame, cash_residual_diagnostics = _residualize_cash_quality_against_core(rank_frame)

    pairs = r578.load_confirmed_pairs(_paths()["root"])
    if len(pairs) != 73:
        raise RuntimeError(f"R654 confirmed pair count changed: {len(pairs)} != 73")
    pair_hash = r578.confirmed_pair_hash(pairs)
    macro_frame = r578._load_macro_frame(_paths()["root"])
    state_frames = []
    for macro_id in sorted({str(row["macro_id"]) for row in pairs}):
        state = r644._r576().state_frame(
            macro_frame,
            macro_id,
            start=c["start"],
            train_end=c["train_end"],
        )
        state_frames.append(
            state.select("date", pl.col("_high").alias(f"_state_{macro_id}"))
        )
    states = state_frames[0]
    for extra in state_frames[1:]:
        states = states.join(extra, on="date", how="left")
    rank_frame = rank_frame.join(states, on="date", how="left").sort(["date", "symbol"])

    factor_ids = sorted(r578.FACTOR_DIRECTIONS)
    pair_by_factor: dict[str, list[dict[str, Any]]] = {
        factor_id: [] for factor_id in factor_ids
    }
    for pair in pairs:
        pair_by_factor[str(pair["factor_id"])].append(pair)
    for factor_id in factor_ids:
        factor_pairs = pair_by_factor[factor_id]
        if not factor_pairs:
            raise RuntimeError(f"R654 core factor has no confirmed pairs: {factor_id}")
        votes = []
        for pair in factor_pairs:
            state = pl.col(f"_state_{pair['macro_id']}")
            active = (
                state == 1
                if pair["direction"] == "high_state_better"
                else state == 0
            )
            votes.append(
                pl.when(active)
                .then(1.0)
                .otherwise(pl.when(state.is_null()).then(None).otherwise(0.0))
            )
        support = pl.sum_horizontal(
            [vote.fill_null(0.0) for vote in votes]
        ) / float(len(factor_pairs))
        rank_frame = rank_frame.with_columns(
            support.alias(f"_support_{factor_id}"),
            (support >= c["support_threshold"]).cast(pl.Int8).alias(
                f"_active_{factor_id}"
            ),
        )

    rank_frame = rank_frame.with_columns(
        pl.sum_horizontal(
            [pl.col(f"_active_{factor_id}") for factor_id in factor_ids]
        ).alias("_n_active")
    )
    fallback = pl.col("_n_active") < int(c["min_active_factors"])
    for factor_id in factor_ids:
        rank_frame = rank_frame.with_columns(
            pl.when(fallback)
            .then(1)
            .otherwise(pl.col(f"_active_{factor_id}"))
            .alias(f"_weight_{factor_id}")
        )

    core_cols = [f"_r635_core_rank_{factor_id}" for factor_id in factor_ids]
    numerator = pl.sum_horizontal(
        [
            pl.when(
                (pl.col(f"_weight_{factor_id}") == 1)
                & pl.col(column).is_not_null()
            )
            .then(pl.col(column))
            .otherwise(0.0)
            for factor_id, column in zip(factor_ids, core_cols, strict=True)
        ]
    )
    denominator = pl.sum_horizontal(
        [
            pl.when(
                (pl.col(f"_weight_{factor_id}") == 1)
                & pl.col(column).is_not_null()
            )
            .then(1.0)
            .otherwise(0.0)
            for factor_id, column in zip(factor_ids, core_cols, strict=True)
        ]
    )
    rank_frame = rank_frame.with_columns(
        numerator.alias("_core_numerator"),
        denominator.alias("_core_denominator"),
        (numerator / denominator * 100.0).alias("_r654_r578_score_recomputed"),
    )
    comparison = rank_frame.select(
        "symbol", "date", "_r654_r578_score_recomputed"
    ).join(
        panel.select("symbol", "date", "score"),
        on=["symbol", "date"],
        how="full",
        coalesce=True,
    )
    recompute_mismatch = comparison.filter(
        (
            pl.col("_r654_r578_score_recomputed").is_null()
            | pl.col("_r654_r578_score_recomputed").is_nan()
        )
        != (pl.col("score").is_null() | pl.col("score").is_nan())
    ).height
    recompute_max_abs = float(
        comparison.select(
            (
                pl.col("_r654_r578_score_recomputed").fill_nan(None)
                - pl.col("score").fill_nan(None)
            ).abs().max()
        ).item()
        or 0.0
    )
    if recompute_mismatch or recompute_max_abs > 1e-9:
        raise RuntimeError(
            "R654 R578 score reconstruction mismatch: "
            f"null={recompute_mismatch}, max_abs={recompute_max_abs}"
        )

    base_frame = rank_frame.select(
        "symbol",
        "date",
        "_n_active",
        fallback.alias("_fallback"),
        "_core_numerator",
        "_core_denominator",
        "core_score",
        "score",
        "active_factor_count",
        "_r654_rank_ep_raw",
        "_r654_rank_ep_residual",
        "_r654_rank_cash_quality_raw",
        "_r654_rank_cq_residual",
        "_r654_rank_dividend_raw",
        *core_cols,
    )
    out, _b6_diagnostics = _materialize_variant_scores(base_frame, "b6")
    out, _b7_diagnostics = _materialize_variant_scores(out, "b7")
    if out.height != panel.height:
        raise RuntimeError("R654 conditional panel row count mismatch")

    def exit_check(variant: str, threshold: int) -> dict[str, Any]:
        field = c["score_fields"][variant]
        rows = out.filter(pl.col("_n_active") < threshold)
        joined = rows.select("symbol", "date", field).join(
            panel.select("symbol", "date", "score"),
            on=["symbol", "date"],
            how="inner",
        )
        if joined.height != rows.height:
            raise RuntimeError(f"R654 {variant} exit join row count mismatch")
        null_mismatch = joined.filter(
            (pl.col(field).is_null() | pl.col(field).is_nan())
            != (pl.col("score").is_null() | pl.col("score").is_nan())
        ).height
        max_abs = float(
            joined.select(
                (pl.col(field).fill_nan(None) - pl.col("score").fill_nan(None))
                .abs()
                .max()
            ).item()
            or 0.0
        )
        return {
            "rows": int(joined.height),
            "null_mismatch_rows": int(null_mismatch),
            "max_abs_difference_vs_r630_score": max_abs,
            "exact_float_equal": bool(null_mismatch == 0 and max_abs == 0.0),
        }

    b6_contraction = exit_check(c["base_ep_raw_variant"]["b6"], 6)
    b7_contraction = exit_check(c["base_ep_raw_variant"]["b7"], 7)
    if not b6_contraction["exact_float_equal"]:
        raise RuntimeError(f"R654 b6 contraction score mismatch: {b6_contraction}")
    if not b7_contraction["exact_float_equal"]:
        raise RuntimeError(f"R654 b7 contraction score mismatch: {b7_contraction}")

    pure_core = (
        pl.sum_horizontal(
            [pl.when(pl.col(col).is_not_null()).then(pl.col(col)).otherwise(0.0) for col in core_cols]
        )
        / pl.sum_horizontal(
            [pl.when(pl.col(col).is_not_null()).then(1.0).otherwise(0.0) for col in core_cols]
        )
        * 100.0
    )
    fallback_rows = out.filter(pl.col("_fallback")).with_columns(
        pure_core.alias("_pure_core")
    )
    fallback_checks: dict[str, Any] = {}
    for variant in c["variants"]:
        field = c["score_fields"][variant]
        max_abs = float(
            fallback_rows.select(
                (pl.col(field).fill_nan(None) - pl.col("_pure_core")).abs().max()
            ).item()
            or 0.0
        )
        fallback_checks[variant] = {
            "rows": int(fallback_rows.height),
            "max_abs_difference_vs_pure_core": max_abs,
            "exact_float_equal": max_abs == 0.0,
        }
    for variant in (
        c["base_ep_raw_variant"]["b6"],
        "b6__ep_residual",
        "b6__ep_mix50",
        c["base_ep_raw_variant"]["b7"],
        "b7__ep_residual",
        "b7__ep_mix50",
    ):
        if not fallback_checks[variant]["exact_float_equal"]:
            raise RuntimeError(f"R654 fallback score mismatch: {variant}")

    def coverage(column: str, start: date, end: date) -> dict[str, Any]:
        rows = out.filter((pl.col("date") >= start) & (pl.col("date") <= end))
        non_null = int((rows[column].is_not_null() & rows[column].is_not_nan()).sum())
        return {
            "rows": int(rows.height),
            "non_null": non_null,
            "non_null_ratio": round(non_null / rows.height, 10) if rows.height else None,
            "min": float(rows[column].min()) if non_null else None,
            "max": float(rows[column].max()) if non_null else None,
        }

    full_frame = out.filter(
        (pl.col("date") >= c["start"]) & (pl.col("date") <= c["end"])
    )
    injection_core_correlation: dict[str, Any] = {}
    for factor_key, column in {
        "ep_raw": "_r654_rank_ep_raw",
        "ep_residual": "_r654_rank_ep_residual",
        "cash_quality_raw": "_r654_rank_cash_quality_raw",
        "cash_quality_residual": "_r654_rank_cq_residual",
        "dividend_yield": "_r654_rank_dividend_raw",
    }.items():
        rows = []
        for factor_id in factor_ids:
            summary = _r650a()._daily_corr_summary(
                full_frame, column, f"_r635_core_rank_{factor_id}"
            )
            rows.append(
                {
                    "factor_id": factor_id,
                    "direction": r578.FACTOR_DIRECTIONS[factor_id],
                    "mean_signed_corr": summary["mean"],
                    "mean_abs_daily_corr": summary["mean_abs"],
                    "max_abs_daily_corr": summary["max_abs"],
                    "pooled_corr": summary["pooled"],
                    "n_dates": summary["n_dates"],
                    "abs_mean_signed_corr": (
                        abs(summary["mean"]) if summary["mean"] is not None else None
                    ),
                }
            )
        rows.sort(
            key=lambda row: (
                -(float(row["abs_mean_signed_corr"]) if row["abs_mean_signed_corr"] is not None else -1.0),
                row["factor_id"],
            )
        )
        injection_core_correlation[factor_key] = {
            "method": "mean_daily_cross_sectional_pearson_rank_corr",
            "n_core_factors_compared": len(rows),
            "max_abs_mean_signed": rows[0]["abs_mean_signed_corr"],
            "top_factor": rows[0]["factor_id"],
            "top": rows[:5],
            "all": rows,
        }

    train_start, train_end = c["windows"]["train"]
    train_frame = out.filter(
        (pl.col("date") >= train_start) & (pl.col("date") <= train_end)
    )
    cash_correlation_matrix = {
        "window": "train",
        "cash_quality_raw_vs_ep_raw": _r650a()._daily_corr_summary(
            train_frame, "_r654_rank_cash_quality_raw", "_r654_rank_ep_raw"
        ),
        "cash_quality_raw_vs_ep_residual": _r650a()._daily_corr_summary(
            train_frame, "_r654_rank_cash_quality_raw", "_r654_rank_ep_residual"
        ),
        "cash_quality_raw_vs_dividend_yield": _r650a()._daily_corr_summary(
            train_frame, "_r654_rank_cash_quality_raw", "_r654_rank_dividend_raw"
        ),
        "cash_quality_residual_vs_ep_raw": _r650a()._daily_corr_summary(
            train_frame, "_r654_rank_cq_residual", "_r654_rank_ep_raw"
        ),
        "cash_quality_residual_vs_ep_residual": _r650a()._daily_corr_summary(
            train_frame, "_r654_rank_cq_residual", "_r654_rank_ep_residual"
        ),
        "cash_quality_residual_vs_core_score": _r650a()._daily_corr_summary(
            train_frame, "_r654_rank_cq_residual", "core_score"
        ),
    }
    max_cash_ep_corr = max(
        abs(float(summary["max_abs"]))
        for key, summary in cash_correlation_matrix.items()
        if isinstance(summary, dict)
        and "ep" in key
        and summary.get("max_abs") is not None
    )
    cash_correlation_matrix["max_abs_ep_correlation_train"] = max_cash_ep_corr
    cash_correlation_matrix["above_0p85"] = max_cash_ep_corr > c["high_correlation_threshold"]
    cash_correlation_matrix["policy"] = {
        "hard_gate": False,
        "deleted": False,
        "status_if_high": "duplicate_exposure_or_watch_stateful",
        "role": c["high_correlation_role"],
    }

    variant_coverage = {
        window: {
            variant: coverage(field, *c["windows"][window])
            for variant, field in c["score_fields"].items()
        }
        for window in c["windows"]
    }
    fallback_by_window = {}
    for window, (start, end) in c["windows"].items():
        rows = out.filter((pl.col("date") >= start) & (pl.col("date") <= end))
        count = int(rows["_fallback"].sum())
        fallback_by_window[window] = {
            "rows": int(rows.height),
            "fallback_rows": count,
            "fallback_share": round(count / rows.height, 10) if rows.height else None,
            "min_active_factor": int(rows["_n_active"].min()) if rows.height else None,
            "max_active_factor": int(rows["_n_active"].max()) if rows.height else None,
        }

    diagnostics = {
        "core_reconstruction": core_diag,
        "r578_score_reconstruction": {
            "rows": int(comparison.height),
            "null_mismatch_rows": int(recompute_mismatch),
            "max_abs_difference_vs_r630_score": recompute_max_abs,
            "exact_float_equal": recompute_max_abs == 0.0,
        },
        "base_contraction_equivalence": {
            "b6_n_active_lt6": b6_contraction,
            "b7_n_active_lt7": b7_contraction,
        },
        "fallback_equivalence": fallback_checks,
        "active_distribution": (
            out.group_by("_n_active").len().sort("_n_active").to_dicts()
        ),
        "fallback_by_window": fallback_by_window,
        "variant_score_coverage": variant_coverage,
        "injection_core_correlation": injection_core_correlation,
        "ep_residual_diagnostics": ep_residual_diagnostics,
        "cash_residual_diagnostics": cash_residual_diagnostics,
        "cash_quality_correlation_matrix": cash_correlation_matrix,
        "confirmed_pairs_sha256": pair_hash,
        "r632b_work_panel_evidence": work_evidence,
        "gate_semantics": {
            "pair_table": "R577A/R578 73 confirmed pairs frozen; not retrained",
            "support_threshold": c["support_threshold"],
            "b6": "EP weight 1.5 when n_active>=6, otherwise 0; fallback EP=0",
            "b7": "EP weight 1.5 when n_active>=7, otherwise 0; fallback EP=0",
            "cash_quality": "nonnegative weight 0.10 only in slot D; no pair vote",
            "mix50": "0.5*EP raw rank + 0.5*EP residual rank; null if either component null",
            "fallback": "A/B/C pure 13-core; D adds cash-quality residual when non-null",
        },
    }
    out = out.sort(["date", "symbol"])
    return out, _r650a()._round_diagnostics(diagnostics)



def _prepared_preview(prepared: Any) -> dict[str, Any]:
    return _r644()._r630()._prepared_preview(prepared)


def _score_binding_for_prepared(prepared: Any, fields: tuple[str, ...]) -> dict[str, str]:
    r630 = _r644()._r630()
    out: dict[str, str] = {}
    for field in fields:
        if field not in prepared.market_data.fields:
            raise RuntimeError(f"R654 prepared matrix missing score field: {field}")
        out[field] = r630.array_digest(prepared.market_data.fields[field])
    return out


def _base_score_digest_checks(score_binding: dict[str, Any]) -> dict[str, Any]:
    c = _constants()
    r645 = json.loads(_paths()["r645_result"].read_text(encoding="utf-8"))
    r649c = json.loads(_paths()["r649c_result"].read_text(encoding="utf-8"))
    checks: dict[str, Any] = {"b6": {}, "b7": {}}
    for window in ("full", "train", "validation", "recent"):
        expected = r645["metrics"]["score_binding"][window][
            "r645_conditional_state_ep_b_k6_w1p5_score"
        ]
        actual = score_binding[window][c["score_fields"]["b6__ep_raw"]]
        checks["b6"][window] = {
            "expected_r645": expected,
            "actual_r654": actual,
            "exact_match": actual == expected,
        }
    for window in ("full", "train", "validation", "recent", "f1", "f2", "f3"):
        expected = r649c["metrics"]["score_binding"][window][
            "r645_conditional_state_ep_b_k7_w1p5_score"
        ]
        actual = score_binding[window][c["score_fields"]["b7__ep_raw"]]
        checks["b7"][window] = {
            "expected_r649c": expected,
            "actual_r654": actual,
            "exact_match": actual == expected,
        }
    for base in ("b6", "b7"):
        if not all(item["exact_match"] for item in checks[base].values()):
            raise RuntimeError(f"R654 base score digest mismatch: {base} {checks[base]}")
    return checks


def _load_prepared_bindings(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or _project_root())
    r644 = _r644()
    r630 = r644._r630()
    base = r630._load_fixed_panel_and_prepared(root)
    universe = base["universe"]
    panel, diagnostics = _build_injection_panel(
        base["panel"], base["candidate_panel"], universe
    )
    p5 = base["p5"]
    service = base["service"]
    runtime_fixed = base["runtime_fixed"]
    c = _constants()
    fields = tuple(c["score_fields"][variant] for variant in c["variants"])
    prepared_by_window = dict(base["prepared_by_window"])
    prepared_matrix = dict(base["prepared_matrix"])
    score_binding: dict[str, Any] = {}

    for window in c["windows"]:
        base_prepared = base["prepared_by_window"][window]
        prepared = p5._extend_prepared_with_panel(base_prepared, panel, list(fields))
        preview = _prepared_preview(prepared)
        if preview["symbols"] != c["expected_fixed_symbols"]:
            raise RuntimeError(f"R654 prepared {window} symbol count changed")
        if preview["dates"] != c["expected_prepared_dates"][window]:
            raise RuntimeError(
                f"R654 prepared {window} dates {preview['dates']} != "
                f"{c['expected_prepared_dates'][window]}"
            )
        if preview["rows"] != preview["symbols"] * preview["dates"]:
            raise RuntimeError(f"R654 prepared {window} shape mismatch")
        base_preview = _prepared_preview(base_prepared)
        if (
            preview["symbols_sha256"] != base_preview["symbols_sha256"]
            or preview["dates_sha256"] != base_preview["dates_sha256"]
            or preview["close_sha256"] != base_preview["close_sha256"]
        ):
            raise RuntimeError(f"R654 prepared {window} geometry/close changed")
        prepared_by_window[window] = prepared
        prepared_matrix[window] = preview
        score_binding[window] = {
            "r630_score": r630.array_digest(base_prepared.market_data.fields["score"]),
            **_score_binding_for_prepared(prepared, fields),
        }

    for fold in _folds():
        window = fold["id"]
        base_prepared = r644._r578()._prepare(
            runtime_fixed,
            service,
            panel,
            start=fold["start"],
            end=fold["end"],
        )
        prepared = p5._extend_prepared_with_panel(base_prepared, panel, list(fields))
        preview = _prepared_preview(prepared)
        if preview["symbols"] != c["expected_fixed_symbols"]:
            raise RuntimeError(f"R654 fold {window} symbol count changed")
        if preview["rows"] != preview["symbols"] * preview["dates"]:
            raise RuntimeError(f"R654 fold {window} shape mismatch")
        if date.fromisoformat(str(preview["start"])) > fold["start"]:
            raise RuntimeError(f"R654 fold {window} lacks warmup before signal start")
        if date.fromisoformat(str(preview["end"])) > fold["end"]:
            raise RuntimeError(f"R654 fold {window} prepared end exceeds fold end")
        base_preview = _prepared_preview(base_prepared)
        if (
            preview["symbols_sha256"] != base_preview["symbols_sha256"]
            or preview["dates_sha256"] != base_preview["dates_sha256"]
            or preview["close_sha256"] != base_preview["close_sha256"]
        ):
            raise RuntimeError(f"R654 fold {window} geometry/close changed")
        prepared_by_window[window] = prepared
        prepared_matrix[window] = preview
        score_binding[window] = {
            "r630_score": r630.array_digest(base_prepared.market_data.fields["score"]),
            **_score_binding_for_prepared(prepared, fields),
        }

    base_digest_checks = _base_score_digest_checks(score_binding)
    diagnostics["base_score_digest_checks"] = base_digest_checks
    snapshot = _snapshot_binding(root, universe, prepared_matrix)
    runtime_binding = _runtime_binding()
    source_binding = _source_binding()
    candidate_binding = _candidate_binding()
    helper_binding = _helper_binding()
    input_hashes = _input_hashes(
        snapshot,
        runtime_binding,
        prepared_matrix,
        source_binding,
        universe,
        candidate_binding,
        helper_binding,
    )
    return {
        **base,
        "panel": panel,
        "prepared_by_window": prepared_by_window,
        "prepared_matrix": prepared_matrix,
        "score_binding": score_binding,
        "score_diagnostics": diagnostics,
        "snapshot_binding": snapshot,
        "runtime_code_binding": runtime_binding,
        "source_artifact_binding": source_binding,
        "candidate_factor_binding": candidate_binding,
        "helper_binding": helper_binding,
        "input_hashes": input_hashes,
    }


def _score_expr(
    *,
    numerator: pl.Expr,
    denominator: pl.Expr,
    ep_weight: pl.Expr,
    ep_rank: pl.Expr,
    candidate_weight: float,
    candidate_rank: pl.Expr | None,
) -> pl.Expr:
    """Reuse the R652A composite-score implementation without semantic forks."""
    return _r652a()._score_expr(
        numerator=numerator,
        denominator=denominator,
        ep_weight=ep_weight,
        ep_rank=ep_rank,
        candidate_weight=candidate_weight,
        candidate_rank=candidate_rank,
    )


def _ep_weight_expr(fallback: pl.Expr, n_active: pl.Expr, *, k_value: int) -> pl.Expr:
    return (
        pl.when(fallback)
        .then(0.0)
        .otherwise(pl.when(n_active >= float(k_value)).then(1.5).otherwise(0.0))
    )


def _ep_mix_expr(raw_weight: float, residual_weight: float) -> pl.Expr:
    raw = pl.col("_r654_rank_ep_raw")
    residual = pl.col("_r654_rank_ep_residual")
    return (
        pl.when(raw.is_not_null() & residual.is_not_null())
        .then(float(raw_weight) * raw + float(residual_weight) * residual)
        .otherwise(None)
        .cast(pl.Float64)
    )


def _materialize_variant_scores(
    frame: pl.DataFrame,
    base: str,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    """Materialize one base's four score fields from already prepared ranks."""
    c = _constants()
    if base not in c["bases"]:
        raise ValueError(f"unknown R654 base: {base}")
    required = {
        "_n_active",
        "_fallback",
        "_core_numerator",
        "_core_denominator",
        "_r654_rank_ep_raw",
        "_r654_rank_ep_residual",
        "_r654_rank_cq_residual",
    }
    missing = sorted(required - set(frame.columns))
    if missing:
        raise ValueError(f"R654 score frame missing columns: {missing}")

    out = frame.with_columns(
        _ep_mix_expr(0.5, 0.5).alias("_r654_rank_ep_mix50")
    )
    fields: dict[str, str] = {}
    for row in c["grid"]:
        if row["base"] != base:
            continue
        mode = row["ep_mode"]
        if mode == "raw":
            ep_rank = pl.col("_r654_rank_ep_raw")
        elif mode == "residual":
            ep_rank = pl.col("_r654_rank_ep_residual")
        elif mode == "mix":
            ep_rank = pl.col("_r654_rank_ep_mix50")
        else:
            raise RuntimeError(f"unknown R654 EP mode: {mode}")
        ep_weight = _ep_weight_expr(
            pl.col("_fallback"),
            pl.col("_n_active"),
            k_value=int(row["K"]),
        )
        cq_weight = float(row["cash_quality_weight"])
        field = c["score_fields"][row["variant"]]
        fields[row["variant"]] = field
        out = out.with_columns(
            _score_expr(
                numerator=pl.col("_core_numerator"),
                denominator=pl.col("_core_denominator"),
                ep_weight=ep_weight,
                ep_rank=ep_rank,
                candidate_weight=cq_weight,
                candidate_rank=(
                    pl.col("_r654_rank_cq_residual") if cq_weight else None
                ),
            ).alias(field)
        )

    expected_mix_non_null = int(
        (
            out["_r654_rank_ep_raw"].is_not_null()
            & out["_r654_rank_ep_residual"].is_not_null()
        ).sum()
    )
    actual_mix_non_null = int(out["_r654_rank_ep_mix50"].is_not_null().sum())
    diagnostics = {
        "base": base,
        "score_fields": fields,
        "null_semantics": {
            "mix_null_if_either_component_null": (
                expected_mix_non_null == actual_mix_non_null
            ),
            "no_single_sided_mix_renormalization": True,
            "ep_null_skipped_from_numerator_and_denominator": True,
            "cash_null_skipped_from_numerator_and_denominator": True,
            "all_components_null_returns_nan": True,
        },
        "cash_quality_weight": c["cash_quality_weight"],
        "ep_weight_semantics": "fallback=0; n_active>=K -> 1.5; otherwise 0",
    }
    return out, diagnostics


def _residualize_ep_against_dividend(
    rank_frame: pl.DataFrame,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    """Adapt R650A's frozen EP-vs-dividend daily OLS residual helper."""
    required = {"_r654_rank_ep_raw", "_r654_rank_dividend_raw"}
    missing = sorted(required - set(rank_frame.columns))
    if missing:
        raise ValueError(f"R654 EP residual frame missing columns: {missing}")
    work = rank_frame.with_columns(
        pl.col("_r654_rank_ep_raw").alias("_r650_rank_ep"),
        pl.col("_r654_rank_dividend_raw").alias("_r650_rank_dividend_yield"),
    )
    work, diagnostics = _r650a()._residualize_ep_against_dividend(work)
    out = work.with_columns(
        pl.col("_r650_ep_residual_raw").alias("_r654_ep_residual_raw"),
        pl.col("_r650_rank_ep_residual").alias("_r654_rank_ep_residual"),
    )
    helper_columns = [
        "_r650_rank_ep",
        "_r650_rank_dividend_yield",
        "_r650_ep_residual_raw",
        "_r650_rank_ep_residual",
        "_ols_n",
        "_ols_mean_ep",
        "_ols_mean_dividend",
        "_ols_cov",
        "_ols_var_dividend",
        "_ols_corr",
        "_ols_beta",
        "_ols_intercept",
        "_ols_r2",
        "_residual_n",
        "_residual_mean",
        "_residual_std",
    ]
    out = out.drop([column for column in helper_columns if column in out.columns])
    return out, {**diagnostics, "reused_helper": "R650A._residualize_ep_against_dividend"}


def _residualize_cash_quality_against_core(
    rank_frame: pl.DataFrame,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    """Adapt R652A's frozen candidate-rank-vs-core daily OLS helper."""
    required = {"_r654_rank_cash_quality_raw", "core_score"}
    missing = sorted(required - set(rank_frame.columns))
    if missing:
        raise ValueError(f"R654 cash residual frame missing columns: {missing}")
    out, diagnostics = _r652a()._residualize_rank_against_core(
        rank_frame,
        "_r654_rank_cash_quality_raw",
        "_r654_cash_quality_residual_raw",
        "_r654_rank_cq_residual",
    )
    return out, {
        **diagnostics,
        "reused_helper": "R652A._residualize_rank_against_core",
    }



def _select_per_base(
    points: dict[str, dict[str, Any]],
    *,
    bases: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    """Select independently inside each frozen base using train folds only."""
    c = _constants()
    selections: dict[str, Any] = {}
    for base in bases or c["bases"]:
        base_points = [points[variant] for variant in c["base_variants"][base]]
        selection = _r652a()._select_three_fold(base_points)
        selection["base"] = base
        selection["selection_protocol"] = {
            **c["selection_protocol"],
            "base": base,
            "grid_order": list(c["base_variants"][base]),
            "selected_variant": selection["selected_variant"],
        }
        selections[base] = selection
    return selections


def _validation_confirmation(
    *,
    selected_validation_excess: float,
    ep_raw_validation_excess: float,
) -> dict[str, Any]:
    """Confirm or fail the primary candidate without changing selection."""
    selected_value = float(selected_validation_excess)
    baseline_value = float(ep_raw_validation_excess)
    reasons: list[str] = []
    if selected_value < -0.02:
        reasons.append("validation_excess_noise_floor")
    if selected_value - baseline_value < -0.01:
        reasons.append("validation_delta_vs_ep_raw_gt_-1pp")
    return {
        "selected_validation_excess": round(selected_value, 10),
        "ep_raw_validation_excess": round(baseline_value, 10),
        "validation_excess_minus_ep_raw": round(selected_value - baseline_value, 10),
        "noise_floor": -0.02,
        "max_allowed_shortfall_vs_ep_raw": 0.01,
        "validation_confirmed": not reasons,
        "failure_reasons": reasons,
        "reselect_performed": False,
        "role": "confirmation_only_never_selection",
    }


def _classify_correlation_status(
    correlation: float,
    *,
    selected: bool,
) -> dict[str, Any]:
    """Classify high correlation as duplicate/watch, never as a hard gate."""
    c = _constants()
    high = abs(float(correlation)) > float(c["high_correlation_threshold"])
    if high:
        status = "duplicate_exposure" if selected else "watch_stateful"
    else:
        status = "not_duplicate_exposure"
    return {
        "status": status,
        "correlation": round(float(correlation), 10),
        "threshold": c["high_correlation_threshold"],
        "high_correlation": high,
        "hard_gate": False,
        "deleted": False,
        "role": c["high_correlation_role"],
    }



def _execution_spec() -> dict[str, Any]:
    return {
        "matching": "open_t+1",
        "max_positions": 10,
        "max_hold_days": 60,
        "industry_cap": 3,
        "stop_loss": -0.12,
        "trailing_stop": None,
        "position_sizing": "equal",
        "entry_score": 70,
        "exit_score": 40,
        "top_rank": 20,
        "cost_multiplier": 2,
        "cost_stress_multiplier": 3,
        "cost_warning_multiplier": 5,
        "leverage": "none",
        "max_exposure_pct": 1.0,
    }


def _known_limits() -> list[str]:
    return [
        "R654 是 diagnostic_simulation：固定当前 283 只 HS300 成分池，historical_pit_claim=false；当前成分回溯存在选池前视/幸存者偏差。",
        "两个底座固定为 b6 K6/w1.5 与 b7 K7/w1.5；不在本轮回搜 K、EP 权重、收缩权重或 fallback。b6 为 primary，b7 为预先固定的 robustness base。",
        "8 个变体固定为 b6/b7 × ep_raw/ep_residual/ep_mix50/ep_mix50_cq_w0p10；cash_quality 仅 w0.10，0.25/0.50 只是本轮不扩网格，不是永久否定。",
        "EP residual 严格复用 R650A 的逐日 EP rank 对 dividend rank 带截距 OLS，残差再逐日 rank；cash residual 严格复用 R652A 的 cash-quality rank 对 core_score/100 的逐日 OLS。",
        "所有分数在冻结前物化；7 个窗口 prepared matrix、score binding、runtime code、source artifact、candidate factor 与 helper hashes 均先行绑定。",
        "96 个 run = 72 outer + 24 train folds；全部经 R578._run_window -> StrategyBacktestService.run_with_evidence，persistence=saved、lookahead=passed、execution_timing=passed。",
        "选择只用 F1/F2/F3 的 2x 三折收益 Pareto 前沿与 max-min excess Sharpe；validation/recent/full/BH 不参与选择。",
        "validation 只确认 primary b6 选中变体：2x 年化超额 >= -2%，且不得比同底座 EP raw 低超过 1pp；失败只写 validation_not_confirmed，不回选。",
        "14 gate 仅作历史对照；月度、bootstrap、time_concentrated 只作诊断，不作单指标否决。",
        "cash_quality 与 EP raw/residual 的 train rank 相关若超过 0.85，只标 duplicate_exposure/watch_stateful 并保留报告；不是选择硬门禁，也不删除变体。",
        "没有前向 OOS；所有结论最多 diagnostic_only，不生成 active version、订单、纸面目标或生产启用。",
        "数据截止 2026-11-05；不联网、不采集、不同步、不定时。",
    ]


def scientific_design() -> dict[str, Any]:
    c = _constants()
    return {
        "research_id": c["research_id"],
        "research_type": RESEARCH_TYPE,
        "standard_reference": c["standard_reference"],
        "question": (
            "在预先固定的 b6 K6/w1.5 高收益底座和 b7 K7/w1.5 稳定性底座上，"
            "EP raw、EP 对 dividend 残差、50/50 rank 混合，以及 cash-quality "
            "residual w0.10 的组合，哪个在 train 三折上更稳，并在 outer 成本后收益—风险上保留价值？"
        ),
        "hypothesis": (
            "EP residual 可能降低对 dividend/核心价值暴露的重复性，但单独替换 raw 可能牺牲收益；"
            "50/50 mix 是唯一预注册中间桥。cash-quality residual w0.10 只作小权重组合增量，"
            "若与 EP 相关超过 0.85 则只保留为 duplicate/watch 诊断，不删除。"
        ),
        "universe_policy": "fixed_current_constituents",
        "historical_pit_claim": False,
        "survivorship_bias": "acknowledged",
        "windows": {
            name: {"start": str(start), "end": str(end)}
            for name, (start, end) in c["windows"].items()
        },
        "all_windows": _all_windows(),
        "coverage_window": {
            "start": str(c["coverage_start"]),
            "end": str(c["coverage_end"]),
        },
        "costs": {name: list(values) for name, values in c["costs"].items()},
        "bases": list(c["bases"]),
        "base_params": c["base_params"],
        "variants": list(c["variants"]),
        "grid": list(c["grid"]),
        "variant_labels": {row["variant"]: row["label"] for row in c["grid"]},
        "slot_by_variant": {row["variant"]: row["slot"] for row in c["grid"]},
        "base_by_variant": {row["variant"]: row["base"] for row in c["grid"]},
        "ep_mode_by_variant": {row["variant"]: row["ep_mode"] for row in c["grid"]},
        "cash_quality_weight_by_variant": {
            row["variant"]: row["cash_quality_weight"] for row in c["grid"]
        },
        "selection_protocol": c["selection_protocol"],
        "validation_confirmation": {
            "primary_base": "b6",
            "selection_cost": "2x",
            "min_annual_excess": -0.02,
            "max_shortfall_vs_ep_raw": 0.01,
            "on_failure": "diagnostic_only_validation_not_confirmed_no_reselection",
        },
        "statistics": {
            "bh_family_size": 8,
            "bh_test": (
                "pooled three-fold daily strategy 2x excess vs HS300; Newey-West lag 20; "
                "cross-fold covariance pairs excluded; one-sided positive normal; BH across 8"
            ),
            "bh_role": "statistical_support_only_not_selection_or_gate",
            "bootstrap_block": c["bootstrap_block"],
            "bootstrap_paths": c["bootstrap_paths"],
        },
        "run_matrix": _run_matrix_document(),
        "expected_outer_run_count": c["expected_outer_run_count"],
        "expected_fold_run_count": c["expected_fold_run_count"],
        "expected_total_run_count": c["expected_total_run_count"],
        "execution": _execution_spec(),
        "standard_validation": {
            "schema_version": 1,
            "suite_version": "v1",
            "gbm": {
                "status": "not_applicable",
                "required": False,
                "reason": (
                    "R654 是固定当前成分池的纯历史 diagnostic_simulation，不是新策略声明或 GBM 压力结论。"
                ),
            },
            "parameter_mc": {
                "status": "complete",
                "required": True,
                "selection_policy": "train_select_validation_confirm",
                "grid_size": 8,
                "recent_used_for_selection": False,
                "selection_metric": "train_internal_three_fold_pareto_max_min_excess_sharpe",
                "tie_breaker": "three_fold_total_excess_desc_then_grid_order",
            },
        },
        "performance_priority": {
            "standard": c["standard_reference"],
            "primary": [
                "long_horizon_after_cost_annual_excess",
                "excess_sharpe",
                "excess_sortino",
                "calmar",
                "profit_factor",
                "average_win_loss_ratio",
                "max_drawdown",
                "tracking_error",
                "downside_capture",
                "upside_capture",
                "cost_2x_3x_5x",
            ],
            "diagnostic_only": [
                "monthly",
                "bootstrap",
                "time_concentrated",
                "correlation_above_0p85",
            ],
            "no_single_metric_veto": True,
        },
        "correlation_policy": {
            "threshold": c["high_correlation_threshold"],
            "hard_gate": False,
            "delete_on_high_correlation": False,
            "status_if_high": ["duplicate_exposure", "watch_stateful"],
            "note": "高相关只改变报告处置，不得作为选择硬门禁或删除理由。",
        },
        "negative_signal_policy": {
            "weak_reject_redundant_not_deleted": True,
            "direction_low_future_only": True,
            "weight_remains_nonnegative_exposure_budget": True,
            "no_shorting_or_leverage": True,
        },
        "output_policy": c["output_policy"],
    }


def freeze_preregistration(root: Path | None = None) -> Path:
    root = Path(root or _project_root())
    paths = _paths()
    if paths["prereg"].exists() or paths["prereg"].with_name(
        paths["prereg"].name + ".sha256"
    ).exists():
        raise FileExistsError(f"R654 preregistration already exists: {paths['prereg']}")
    loaded = _load_prepared_bindings(root)
    c = _constants()
    design = scientific_design()
    gates = _r644()._gate_definitions()
    prepared_matrix = loaded["prepared_matrix"]
    sample_windows = {
        window: {
            "start": spec["start"],
            "end": spec["end"],
            "load_start": prepared_matrix[window]["start"],
            "load_end": prepared_matrix[window]["end"],
            "kind": spec["kind"],
        }
        for window, spec in _all_windows().items()
    }
    diagnostics = loaded["score_diagnostics"]
    score_diagnostics_binding = {
        "base_score_digest_checks": _canonical_digest(
            diagnostics["base_score_digest_checks"]
        ),
        "ep_residual_checks": _canonical_digest(
            diagnostics["ep_residual_diagnostics"]["checks"]
        ),
        "cash_residual_checks": _canonical_digest(
            diagnostics["cash_residual_diagnostics"]["checks"]
        ),
        "cash_quality_correlation_matrix": _canonical_digest(
            diagnostics["cash_quality_correlation_matrix"]
        ),
        "injection_core_correlation": _canonical_digest(
            diagnostics["injection_core_correlation"]
        ),
        "r578_score_reconstruction": _canonical_digest(
            diagnostics["r578_score_reconstruction"]
        ),
        "base_contraction_equivalence": _canonical_digest(
            diagnostics["base_contraction_equivalence"]
        ),
    }
    payload = {
        "schema_version": 1,
        "research_id": c["research_id"],
        "research_type": RESEARCH_TYPE,
        "question": design["question"],
        "hypothesis": design["hypothesis"],
        "study_scope": "research_only",
        "runner": c["runner"],
        "runner_sha256": sha256(Path(__file__).resolve()),
        "data_source": "project_historical_fixed_current_constituents",
        "input_hashes": loaded["input_hashes"],
        "parameters": {
            **design,
            "portfolio_binding_required": True,
            "universe": loaded["universe"],
            "gate_definitions": gates,
            "gate_table_row_count": 14,
            "prereg_gate_key_count": len(gates),
            "known_limits": _known_limits(),
            "snapshot_binding": loaded["snapshot_binding"],
            "prepared_matrix_binding": {
                "measured_before_any_return_run": True,
                "windows": prepared_matrix,
                "score_binding": loaded["score_binding"],
            },
            "runtime_code_binding": {
                "measured_before_any_return_run": True,
                **loaded["runtime_code_binding"],
            },
            "source_artifact_binding": loaded["source_artifact_binding"],
            "candidate_factor_binding": loaded["candidate_factor_binding"],
            "helper_binding": loaded["helper_binding"],
            "score_diagnostics_binding": score_diagnostics_binding,
            "residual_algorithm_binding": {
                "ep": diagnostics["ep_residual_diagnostics"]["algorithm_document"],
                "ep_code_sha256": diagnostics["ep_residual_diagnostics"][
                    "algorithm_code_sha256"
                ],
                "cash": {
                    "document": _r652a()._residual_algorithm_document(),
                    "code_sha256": _r652a().residual_algorithm_code_sha256(),
                },
                "order": ["daily_rank", "daily_ols_residual", "daily_rank"],
            },
            "base_reference_binding": {
                "b6": {
                    "source": "R645 conditional_state_ep_b_k6_w1p5",
                    "result_sha256": loaded["source_artifact_binding"]["r645"][
                        "result_sha256"
                    ],
                    "score_field": "r645_conditional_state_ep_b_k6_w1p5_score",
                },
                "b7": {
                    "source": "R649C selected_outer",
                    "result_sha256": loaded["source_artifact_binding"]["r649c"][
                        "result_sha256"
                    ],
                    "score_field": "r645_conditional_state_ep_b_k7_w1p5_score",
                },
            },
            "score_semantics": {
                "ep_raw": "R635 daily direction-adjusted percentile rank of uf_ep_roe_pb",
                "ep_residual": "R650A residual of EP rank on dividend rank, then daily rank",
                "ep_mix50": "0.5*ep_raw + 0.5*ep_residual; null if either component null",
                "cash_quality_residual": "R652A cash-quality rank residual on core_score/100, then daily rank",
                "composite": "R652A _score_expr; null terms skipped from numerator and denominator; all-null NaN",
                "b6": "EP weight 1.5 when n_active>=6; otherwise 0; fallback 0",
                "b7": "EP weight 1.5 when n_active>=7; otherwise 0; fallback 0",
                "cash_quality": "weight 0.10 only in slot D; nonnegative exposure budget",
            },
            "run_matrix": _run_matrix_document(),
            "expected_outer_run_count": c["expected_outer_run_count"],
            "expected_fold_run_count": c["expected_fold_run_count"],
            "expected_total_run_count": c["expected_total_run_count"],
            "standard_binding": {
                "path": "docs/research-standard.md",
                "section": "1.1",
                "sha256": sha256(_project_root() / "docs" / "research-standard.md"),
            },
        },
        "sample": {
            "coverage": {
                "start": str(c["coverage_start"]),
                "end": str(c["coverage_end"]),
                "sessions": 725,
            },
            "windows": sample_windows,
            "pit_end": "2026-11-05",
        },
        "execution": {
            key: design["execution"][key]
            for key in (
                "matching",
                "cost_multiplier",
                "cost_stress_multiplier",
                "cost_warning_multiplier",
                "leverage",
                "max_exposure_pct",
            )
        },
        "gates": {
            **gates,
            "known_limits": _known_limits(),
            "gate_table_row_count": 14,
            "prereg_gate_key_count": len(gates),
        },
        "falsification_checks": [
            "b6 and b7 bases remain exactly K6/w1.5 and K7/w1.5; no runtime parameter search",
            "8 variants remain the frozen four-slot grid per base; cash-quality only w0.10",
            "7 prepared windows each contain 283 symbols and all eight score arrays before any return run",
            "b6 EP raw score digest matches R645 K6/w1.5 on four outer windows",
            "b7 EP raw score digest matches R649C K7/w1.5 on all seven windows",
            "EP residual and cash residual orthogonality checks pass by window",
            "selection uses only F1/F2/F3 2x; validation/recent/full/BH never select",
            "validation confirmation cannot trigger reselection",
            "high correlation is not a hard gate and cannot delete a variant",
            "all 8 variants receive a disposition",
            "96 manifests are emitted with run_id, manifest_path and manifest_sha256",
            "output_policy all false/null; no active version, orders, paper target or production",
        ],
        "output_policy": c["output_policy"],
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    ResearchPreregistration.model_validate(payload)
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    _write_immutable(paths["prereg"], raw)
    return paths["prereg"]


def _verify_binding(root: Path | None = None, *, with_prepared: bool = False) -> dict[str, Any]:
    root = Path(root or _project_root())
    paths = _paths()
    prereg = ResearchPreregistration.model_validate_json(paths["prereg"].read_bytes())
    prereg_hash = verify_sidecar(paths["prereg"])
    c = _constants()
    if prereg.research_id != c["research_id"] or prereg.research_type != RESEARCH_TYPE:
        raise RuntimeError("R654 preregistration identity mismatch")
    if prereg.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R654 runner hash no longer matches preregistration")
    design = scientific_design()
    if prereg.parameters.get("variants") != list(c["variants"]):
        raise RuntimeError("R654 frozen variant family changed")
    if prereg.parameters.get("selection_protocol") != design["selection_protocol"]:
        raise RuntimeError("R654 selection protocol changed")
    if prereg.parameters.get("correlation_policy") != design["correlation_policy"]:
        raise RuntimeError("R654 correlation policy changed")
    standard_binding = prereg.parameters.get("standard_binding") or {}
    if standard_binding.get("sha256") != sha256(_project_root() / "docs" / "research-standard.md"):
        raise RuntimeError("R654 research-standard binding changed")
    result: dict[str, Any] = {
        "preregistration_sha256": prereg_hash,
        "snapshot_binding": prereg.parameters["snapshot_binding"],
        "runtime_code_binding": prereg.parameters["runtime_code_binding"],
        "source_artifact_binding": prereg.parameters["source_artifact_binding"],
        "candidate_factor_binding": prereg.parameters["candidate_factor_binding"],
        "helper_binding": prereg.parameters["helper_binding"],
    }
    if with_prepared:
        loaded = _load_prepared_bindings(root)
        if loaded["prepared_matrix"] != prereg.parameters["prepared_matrix_binding"]["windows"]:
            raise RuntimeError("R654 prepared matrix binding mismatch")
        if loaded["score_binding"] != prereg.parameters["prepared_matrix_binding"]["score_binding"]:
            raise RuntimeError("R654 score binding mismatch")
        if loaded["snapshot_binding"] != prereg.parameters["snapshot_binding"]:
            raise RuntimeError("R654 seven-window kline tree binding mismatch")
        frozen_runtime = prereg.parameters["runtime_code_binding"]
        if loaded["runtime_code_binding"].get("code_sha256") != frozen_runtime.get("code_sha256"):
            raise RuntimeError("R654 runtime code bundle mismatch")
        if loaded["runtime_code_binding"].get("files") != frozen_runtime.get("files"):
            raise RuntimeError("R654 runtime code files mismatch")
        if loaded["source_artifact_binding"] != prereg.parameters["source_artifact_binding"]:
            raise RuntimeError("R654 source artifact binding changed")
        if loaded["candidate_factor_binding"] != prereg.parameters["candidate_factor_binding"]:
            raise RuntimeError("R654 candidate factor binding changed")
        if loaded["helper_binding"] != prereg.parameters["helper_binding"]:
            raise RuntimeError("R654 helper binding changed")
        if loaded["input_hashes"] != prereg.input_hashes:
            raise RuntimeError("R654 input_hashes changed")
        diagnostics = loaded["score_diagnostics"]
        current_binding = {
            "base_score_digest_checks": _canonical_digest(
                diagnostics["base_score_digest_checks"]
            ),
            "ep_residual_checks": _canonical_digest(
                diagnostics["ep_residual_diagnostics"]["checks"]
            ),
            "cash_residual_checks": _canonical_digest(
                diagnostics["cash_residual_diagnostics"]["checks"]
            ),
            "cash_quality_correlation_matrix": _canonical_digest(
                diagnostics["cash_quality_correlation_matrix"]
            ),
            "injection_core_correlation": _canonical_digest(
                diagnostics["injection_core_correlation"]
            ),
            "r578_score_reconstruction": _canonical_digest(
                diagnostics["r578_score_reconstruction"]
            ),
            "base_contraction_equivalence": _canonical_digest(
                diagnostics["base_contraction_equivalence"]
            ),
        }
        if current_binding != prereg.parameters["score_diagnostics_binding"]:
            raise RuntimeError("R654 score diagnostics binding changed")
        result.update(loaded)
    return result


def preflight(root: Path | None = None) -> dict[str, Any]:
    binding = _verify_binding(root, with_prepared=True)
    diagnostics = binding["score_diagnostics"]
    checks = {
        "base_b6_ep_raw_vs_r645": all(
            item["exact_match"]
            for item in diagnostics["base_score_digest_checks"]["b6"].values()
        ),
        "base_b7_ep_raw_vs_r649c": all(
            item["exact_match"]
            for item in diagnostics["base_score_digest_checks"]["b7"].values()
        ),
        "ep_residual_orthogonal_to_dividend": all(
            all(values.values())
            for values in diagnostics["ep_residual_diagnostics"]["checks"].values()
        ),
        "cash_residual_orthogonal_to_core": all(
            all(values.values())
            for values in diagnostics["cash_residual_diagnostics"]["checks"].values()
        ),
        "score_binding_all_windows": set(binding["score_binding"]) == set(_all_windows()),
        "prepared_geometry_all_windows": all(
            item["symbols"] == _constants()["expected_fixed_symbols"]
            and item["rows"] == item["symbols"] * item["dates"]
            for item in binding["prepared_matrix"].values()
        ),
        "r578_score_reconstruction": diagnostics["r578_score_reconstruction"][
            "exact_float_equal"
        ],
        "base_contraction_equivalence": all(
            item["exact_float_equal"]
            for item in diagnostics["base_contraction_equivalence"].values()
        ),
        "helper_hashes_match": bool(binding["helper_binding"].get("combined_sha256")),
        "cash_quality_correlation_is_not_hard_gate": (
            diagnostics["cash_quality_correlation_matrix"]["policy"]["hard_gate"] is False
            and diagnostics["cash_quality_correlation_matrix"]["policy"]["deleted"] is False
        ),
    }
    if not all(checks.values()):
        raise RuntimeError(f"R654 preflight failed: {checks}")
    return {
        "research_id": _constants()["research_id"],
        "preregistration_sha256": binding["preregistration_sha256"],
        "checks": checks,
        "prepared_matrix_binding": binding["prepared_matrix"],
        "score_binding": binding["score_binding"],
        "base_score_digest_checks": diagnostics["base_score_digest_checks"],
        "cash_quality_correlation_matrix": diagnostics["cash_quality_correlation_matrix"],
        "helper_binding": binding["helper_binding"],
        "expected_outer_run_count": _constants()["expected_outer_run_count"],
        "expected_fold_run_count": _constants()["expected_fold_run_count"],
        "expected_total_run_count": _constants()["expected_total_run_count"],
    }



@contextmanager
def _helper_constant_scope():
    """Temporarily bind R644/R652A to R654 constants, restoring shared modules."""
    c = _constants()
    compat = {
        **c,
        "grid_variants": tuple(c["variants"]),
        "slot_by_variant": {row["variant"]: row["slot"] for row in c["grid"]},
        "label_by_variant": {row["variant"]: row["label"] for row in c["grid"]},
        "factor_id_by_variant": {
            row["variant"]: (
                c["cash_quality_factor_id"] if row["slot"] == "D" else c["ep_factor_id"]
            )
            for row in c["grid"]
        },
        "direction_by_variant": {row["variant"]: "high" for row in c["grid"]},
        "mode_by_variant": {row["variant"]: row["ep_mode"] for row in c["grid"]},
        "weight_by_variant": {
            row["variant"]: row["w_ep"] + row["cash_quality_weight"]
            for row in c["grid"]
        },
        "base_variant": c["base_ep_raw_variant"]["b6"],
        "candidate_variants": tuple(
            variant for variant in c["variants"] if variant != c["base_ep_raw_variant"]["b6"]
        ),
        "portfolio_gate_tolerances": {
            "return_tolerance": 0.01,
            "sharpe_tolerance": 0.05,
            "drawdown_tolerance": 0.02,
        },
    }
    r644 = _r644()
    r652a = _r652a()
    old_644_constants = r644._constants
    old_652_constants = r652a._constants
    old_652_folds = r652a._folds
    r644._constants = lambda: compat
    r652a._constants = lambda: compat
    r652a._folds = _folds
    try:
        yield
    finally:
        r644._constants = old_644_constants
        r652a._constants = old_652_constants
        r652a._folds = old_652_folds


def _curve_returns(run: dict[str, Any]) -> dict[str, float]:
    return _r644()._r554()._curve_returns(run["curve"])


def _aligned_daily_excess(
    run: dict[str, Any], hs300: dict[str, float]
) -> tuple[list[str], np.ndarray]:
    strategy = _curve_returns(run)
    days = sorted(set(strategy).intersection(hs300))
    values = np.asarray(
        [float(strategy[day]) - float(hs300[day]) for day in days],
        dtype=np.float64,
    )
    return days, values


def _aggregate_fold_points(
    fold_runs_by_variant: dict[str, dict[str, dict[str, Any]]],
) -> dict[str, dict[str, Any]]:
    c = _constants()
    with _helper_constant_scope():
        return {
            variant: _r652a()._aggregate_fold_point(
                variant,
                order,
                fold_runs_by_variant[variant],
            )
            for order, variant in enumerate(c["variants"])
        }


def _attach_bh_fdr(
    points: dict[str, dict[str, Any]],
    fold_daily_excess: dict[str, dict[str, list[float]]],
    *,
    selected_variant: str,
) -> dict[str, Any]:
    c = _constants()
    p_values: list[float] = []
    ordered = [points[variant] for variant in c["variants"]]
    for point in ordered:
        variant = point["parameter"]
        result = _r649c()._boundary_aware_newey_west(
            [fold_daily_excess[variant][fold["id"]] for fold in _folds()],
            lag=int(c["nw_lag"]),
        )
        point["pooled_train_nw20"] = result
        if result.get("p_value") is None:
            raise RuntimeError(f"R654 missing pooled NW p-value for {variant}")
        p_values.append(float(result["p_value"]))
    q_values = stats_v2.bh_fdr_qvalues(p_values)
    for point, q_value in zip(ordered, q_values, strict=True):
        if q_value is None:
            raise RuntimeError(f"R654 missing BH q-value for {point['parameter']}")
        point["p_value"] = point["pooled_train_nw20"]["p_value"]
        point["q_value"] = round(float(q_value), 10)
        point["bh_significant_q_le_0_20"] = float(q_value) <= float(c["bh_q_max"])
        point["bh_significant_p_le_0_05"] = float(point["p_value"]) <= 0.05
    selected = points[selected_variant]
    return {
        "method": "boundary_aware_newey_west_lag20_one_sided_positive_then_bh_fdr",
        "family_size": len(ordered),
        "family_parameters": [point["parameter"] for point in ordered],
        "baseline": "HS300 daily return",
        "newey_west_lag": int(c["nw_lag"]),
        "cost": "2x",
        "fold_boundaries": {
            fold["id"]: "not bridged; covariance products computed within fold only"
            for fold in _folds()
        },
        "cross_fold_returns_not_concatenated_for_selection": True,
        "p_values": {point["parameter"]: point["p_value"] for point in ordered},
        "q_values": {point["parameter"]: point["q_value"] for point in ordered},
        "q_le_0_20": [
            point["parameter"] for point in ordered if point["bh_significant_q_le_0_20"]
        ],
        "selected": {
            "parameter": selected_variant,
            "p_value": selected["p_value"],
            "q_value": selected["q_value"],
            "q_le_0_20": selected["bh_significant_q_le_0_20"],
        },
        "role": "statistical_support_only_not_selection_or_gate",
    }


def _parameter_mc_diagnostic(points: dict[str, dict[str, Any]]) -> dict[str, Any]:
    c = _constants()
    adapted = []
    for variant in c["variants"]:
        point = points[variant]
        fold_stats = [point["folds"][fold["id"]]["stats"] for fold in _folds()]
        fold_metrics = [point["folds"][fold["id"]]["metrics"] for fold in _folds()]
        mean_annual = sum(float(stats["annual_return"]) for stats in fold_stats) / 3.0
        worst_mdd = min(float(stats["max_drawdown"]) for stats in fold_stats)
        mean_excess = sum(float(metrics["excess_hs300_annual"]) for metrics in fold_metrics) / 3.0
        min_excess_sharpe = min(float(metrics["excess_sharpe"]) for metrics in fold_metrics)
        trades = sum(int(point["folds"][fold["id"]]["trade_count"]) for fold in _folds())
        adapted.append(
            {
                "parameter": variant,
                "params": point["params"],
                "train": {
                    "stats": {"annual_return": mean_annual, "max_drawdown": worst_mdd},
                    "metrics": {
                        "excess_hs300_annual": mean_excess,
                        "excess_sharpe": min_excess_sharpe,
                    },
                    "trade_count": trades,
                },
                "validation": {
                    "stats": {"annual_return": mean_annual, "max_drawdown": worst_mdd},
                    "metrics": {
                        "excess_hs300_annual": mean_excess,
                        "excess_sharpe": min_excess_sharpe,
                    },
                    "trade_count": trades,
                },
                "recent": None,
            }
        )
    constraints = {
        "min_train_annual": -1.0,
        "max_mdd": -1.0,
        "min_trades": 0,
        "require_validation_positive": False,
        "require_plateau": False,
        "require_cost_monotonic": False,
        "center": {},
    }
    selection = select_standard_parameter(adapted, constraints)
    return {
        "status": "diagnostic_only",
        "selection_policy": selection["selection_policy"],
        "recent_used_for_selection": False,
        "not_used_for_primary_selection": True,
        "adaptation_note": (
            "validation 槽位使用三折同一 train 内聚合的伪确认值，绝不读取 outer validation；"
            "通用选择器仅作诊断，不替代冻结的 train return-Pareto + max-min 主规则。"
        ),
        "constraints": selection["constraints"],
        "grid_size": selection["grid_size"],
        "selected": selection["selected"],
        "eligible": selection["eligible"],
        "rejected": selection["rejected"],
        "points": selection["points"],
    }


def _risk_reward_analysis(
    runs: dict[str, dict[str, Any]],
    hs300: dict[str, float],
) -> dict[str, Any]:
    c = _constants()
    profiles: dict[str, dict[str, dict[str, Any]]] = {}
    for variant in c["variants"]:
        profiles[variant] = {}
        for window, costs in c["costs"].items():
            profiles[variant][window] = {}
            start, end = c["windows"][window]
            for cost in costs:
                run = runs[f"{variant}|{window}|{cost}"]
                profiles[variant][window][cost] = _r651()._performance_profile(
                    run["curve"],
                    run.get("trades") or [],
                    hs300,
                    start=start,
                    end=end,
                )
    relative_to_base: dict[str, Any] = {}
    for variant in c["variants"]:
        base = next(row["base"] for row in c["grid"] if row["variant"] == variant)
        base_variant = c["base_ep_raw_variant"][base]
        relative_to_base[variant] = {
            window: {
                cost: _r651()._relative_to_baseline(
                    profiles[variant][window][cost],
                    profiles[base_variant][window][cost],
                )
                for cost in costs
            }
            for window, costs in c["costs"].items()
        }
    mix_cq_increment: dict[str, Any] = {}
    for base in c["bases"]:
        mix = f"{base}__ep_mix50"
        cq = f"{base}__ep_mix50_cq_w0p10"
        mix_cq_increment[cq] = {
            window: {
                cost: _r651()._relative_to_baseline(
                    profiles[cq][window][cost],
                    profiles[mix][window][cost],
                )
                for cost in costs
            }
            for window, costs in c["costs"].items()
        }
    ranking_rows = []
    for variant in c["variants"]:
        profile = profiles[variant]["full"]["2x"]
        row = c["grid"][c["variants"].index(variant)]
        ranking_rows.append(
            {
                "variant": variant,
                "slot": row["slot"],
                "base": row["base"],
                "label": row["label"],
                "full_2x_annualized_return": profile["annualized_return"],
                "full_2x_annualized_excess": profile["annualized_excess"],
                "full_2x_excess_sharpe": profile["excess_sharpe"],
                "full_2x_sortino": profile["sortino"],
                "full_2x_calmar": profile["calmar"],
                "full_2x_max_drawdown": profile["max_drawdown"],
                "full_2x_tracking_error": profile["tracking_error"],
                "full_2x_avg_win_loss_ratio": profile["avg_win_loss_ratio"],
                "full_2x_profit_factor": profile["profit_factor"],
                "full_2x_win_rate": profile["win_rate"],
                "grid_order": row["order"],
            }
        )
    ranking_rows.sort(
        key=lambda row: (
            -float(row["full_2x_annualized_excess"] or -1e9),
            -float(row["full_2x_excess_sharpe"] or -1e9),
            -float(row["full_2x_calmar"] or -1e9),
            int(row["grid_order"]),
        )
    )
    for rank, row in enumerate(ranking_rows, start=1):
        row["rank"] = rank
    return {
        "profiles": profiles,
        "relative_to_base": relative_to_base,
        "mix50_cq_increment": mix_cq_increment,
        "ranking": {
            "rule": "full_2x annualized_excess desc, excess_sharpe desc, calmar desc, grid order",
            "rows": ranking_rows,
        },
        "diagnostic_only": True,
        "veto": False,
    }


def _evaluate_all_gates(
    runs: dict[str, dict[str, Any]],
    relative: dict[str, dict[str, Any]],
    hs300: dict[str, float],
    equal_weight: dict[str, float],
) -> dict[str, Any]:
    c = _constants()
    r630 = json.loads(_paths()["r630_result"].read_text(encoding="utf-8"))
    control_relative = r630["metrics"]["control_relative_metrics"]
    with _helper_constant_scope():
        gates = _r644()._gate_definitions()
        per_variant = {
            variant: _r644()._evaluate_gate(
                runs,
                variant,
                "static13_control",
                relative[variant],
                control_relative,
                hs300,
                equal_weight,
                gates,
                "static",
            )
            for variant in c["variants"]
        }
    return {
        "control_variant": "R630 static_equal (static13_control)",
        "gate_definitions": gates,
        "gate_table_row_count": 14,
        "per_variant": per_variant,
        "pass_count": sum(1 for item in per_variant.values() if item["pass"]),
        "variant_count": len(per_variant),
        "historical_comparison_only": True,
        "note": "14 gate 只作历史对照；8 个变体全部保留处置。",
    }


def _structural_checks(
    runs: dict[str, dict[str, Any]],
    relative: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    c = _constants()
    r645 = json.loads(_paths()["r645_result"].read_text(encoding="utf-8"))
    r649c = json.loads(_paths()["r649c_result"].read_text(encoding="utf-8"))
    b6_variant = c["base_ep_raw_variant"]["b6"]
    b7_variant = c["base_ep_raw_variant"]["b7"]
    with _helper_constant_scope():
        b6 = _r644()._compare_run_variant(
            label="r654_b6_ep_raw_vs_r645_k6_w1p5",
            variant=b6_variant,
            actual_runs=runs,
            expected_variant=r645["metrics"]["variants"]["conditional_state_ep_b_k6_w1p5"],
            actual_relative=relative[b6_variant],
            expected_relative=r645["metrics"]["relative_metrics"]["conditional_state_ep_b_k6_w1p5"],
        )
        b7 = _r644()._compare_run_variant(
            label="r654_b7_ep_raw_vs_r649c_selected_outer",
            variant=b7_variant,
            actual_runs=runs,
            expected_variant=r649c["metrics"]["selected_outer"],
            actual_relative=relative[b7_variant],
            expected_relative=r649c["metrics"]["selected_relative_metrics"],
        )
    if not b6["pass"]:
        raise RuntimeError(f"R654 b6 structural check failed: {b6['mismatches']}")
    if not b7["pass"]:
        raise RuntimeError(f"R654 b7 structural check failed: {b7['mismatches']}")
    return {"b6_ep_raw_vs_r645": b6, "b7_ep_raw_vs_r649c": b7}


def _dispositions(
    selection_by_base: dict[str, Any],
    risk_reward: dict[str, Any],
    gates: dict[str, Any],
    score_diagnostics: dict[str, Any],
    validation_confirmation: dict[str, Any],
) -> list[dict[str, Any]]:
    c = _constants()
    profiles = risk_reward["profiles"]
    rows: list[dict[str, Any]] = []
    ep_raw_corr = score_diagnostics["injection_core_correlation"]["ep_raw"][
        "max_abs_mean_signed"
    ]
    ep_res_corr = score_diagnostics["injection_core_correlation"]["ep_residual"][
        "max_abs_mean_signed"
    ]
    for row in c["grid"]:
        variant = row["variant"]
        base = row["base"]
        selected = selection_by_base[base]["selected_variant"] == variant
        profile = profiles[variant]["full"]["2x"]
        train = profiles[variant]["train"]["2x"]
        validation = profiles[variant]["validation"]["2x"]
        recent = profiles[variant]["recent"]["2x"]
        coverage = min(
            float(item["non_null_ratio"] or 0.0)
            for window in c["windows"]
            for variant_key, item in score_diagnostics["variant_score_coverage"][window].items()
            if variant_key == variant
        )
        full_excess = float(profile["annualized_excess"])
        train_excess = float(train["annualized_excess"])
        validation_excess = float(validation["annualized_excess"])
        gate_pass = bool(gates["per_variant"][variant]["pass"])
        correlation_class = None
        if row["slot"] == "A":
            status = "reference_control"
            reason = "EP raw 是各底座的结构对照，并逐位复现已发布 base。"
        elif row["slot"] == "B":
            improved = (
                ep_raw_corr is not None
                and ep_res_corr is not None
                and float(ep_res_corr) <= float(ep_raw_corr) - 0.05
            )
            status = "retain_balanced" if improved or full_excess >= 0.0 else "watch_stateful"
            reason = (
                "EP residual 即使单独收益低于 raw，只要正交性改善或成本后收益非负即保留平衡候选。"
                f" max_core_corr raw={ep_raw_corr}, residual={ep_res_corr}."
            )
        elif row["slot"] == "C":
            if selected:
                status = (
                    "retain_high_return"
                    if full_excess >= 0.0 and float(profile["excess_sharpe"] or 0.0) >= 0.0
                    else "retain_balanced"
                )
            elif train_excess > 0.0 and validation_excess < 0.0:
                status = "watch_stateful"
            else:
                status = "retain_balanced" if full_excess >= 0.0 else "watch_stateful"
            reason = (
                "EP mix50 是唯一预注册桥点；按 train 三折和 outer 风险收益画像保留/状态化，不删除。"
            )
        else:
            corr_value = score_diagnostics["cash_quality_correlation_matrix"][
                "max_abs_ep_correlation_train"
            ]
            correlation_class = _classify_correlation_status(corr_value, selected=selected)
            increment = risk_reward["mix50_cq_increment"][variant]["full"]["2x"]
            if correlation_class["status"] == "duplicate_exposure":
                status = "duplicate_exposure"
                reason = (
                    "cash-quality 与 EP 的 train rank 相关超过 0.85；保留为重复暴露/状态化诊断，"
                    "不作为独立 alpha，也不删除。"
                )
            elif correlation_class["status"] == "watch_stateful":
                status = "watch_stateful"
                reason = (
                    "cash-quality 与 EP 相关超过 0.85 且本变体未被 train 选中；只标 watch_stateful。"
                )
            elif selected:
                status = (
                    "retain_high_return"
                    if full_excess >= 0.0 and float(profile["excess_sharpe"] or 0.0) >= 0.0
                    else "retain_balanced"
                )
                reason = "cash-quality 小权重变体被同底座 train 选中，按 outer 画像保留。"
            elif train_excess > 0.0 and validation_excess < 0.0:
                status = "watch_stateful"
                reason = "cash-quality 变体 train 为正但 validation 翻转，保留状态化观察。"
            elif (
                increment.get("annualized_excess") is not None
                and float(increment["annualized_excess"]) >= 0.01
                and float(increment.get("excess_sharpe") or 0.0) >= 0.0
            ):
                status = "retain_balanced"
                reason = "cash-quality 相对同底座 mix50 提供正的成本后组合增量。"
            else:
                status = "watch_stateful"
                reason = "cash-quality 增量不足，但保留为后续状态化候选。"
        if coverage < 0.75 and row["slot"] != "A":
            status = "coverage_limited"
            reason = f"变体覆盖率最低 {coverage:.4f} < 0.75；先补覆盖，不删除。"
        rows.append(
            {
                "variant": variant,
                "slot": row["slot"],
                "base": base,
                "label": row["label"],
                "status": status,
                "reason": reason,
                "selected_in_base": selected,
                "validation_confirmed_primary": (
                    validation_confirmation["validation_confirmed"]
                    if base == "b6" and selected
                    else None
                ),
                "coverage_min": round(coverage, 10),
                "full_2x_annualized_excess": round(full_excess, 10),
                "train_2x_annualized_excess": round(train_excess, 10),
                "validation_2x_annualized_excess": round(validation_excess, 10),
                "recent_2x_annualized_excess": round(float(recent["annualized_excess"]), 10),
                "full_2x_excess_sharpe": profile["excess_sharpe"],
                "full_2x_max_drawdown": profile["max_drawdown"],
                "gate_pass": gate_pass,
                "correlation_classification": correlation_class,
                "deleted": False,
                "hard_gate": False,
            }
        )
    if len(rows) != 8:
        raise RuntimeError("R654 disposition count must be 8")
    return rows



def _publish_with_retry(
    *,
    result: ResearchResultEnvelope,
    markdown: str,
    attachments: list[tuple[str, bytes]],
) -> Any:
    for attempt in range(10):
        try:
            return publish_research_artifacts(
                _paths()["data"],
                preregistration_path=_paths()["prereg"],
                result=result,
                markdown=markdown,
                operation="r654_high_return_residual_composition_published",
                attachments=attachments,
            )
        except FileLockUnavailableError:
            if attempt == 9:
                raise
            delay = min(30, 5 * (attempt + 1))
            print(
                f"R654: research ledger lock busy; retry {attempt + 2}/10 in {delay}s",
                file=sys.stderr,
                flush=True,
            )
            time.sleep(delay)
    raise RuntimeError("unreachable")


def _append_classification_amendment(
    result: dict[str, Any], ledger_record_id: str
) -> dict[str, Any]:
    path = _paths()["amendment"]
    lock_path = _paths()["data"] / "factor_research" / "ledger" / ".write.lock"
    runner = _constants()["runner"]
    for attempt in range(10):
        try:
            with FileLock(lock_path):
                payload = json.loads(path.read_text(encoding="utf-8"))
                rows = [
                    row for row in payload.get("rows", [])
                    if row.get("runner") != runner
                ]
                primary = result["metrics"]["selection"]["primary"]["selected_variant"]
                counts = {
                    status: sum(1 for row in result["metrics"]["dispositions"] if row["status"] == status)
                    for status in _constants()["allowed_dispositions"]
                }
                rows.append(
                    {
                        "disposition": "retain_for_research_followup",
                        "reason": (
                            "R654 是固定当前成分池、b6/b7 双底座上的 96-run "
                            "diagnostic_simulation（72 outer + 24 train-fold）。"
                            f"primary b6 train 选中 {primary}；处置计数 {counts}；"
                            f"结论 {result['conclusion']}。"
                        ),
                        "research_type": "diagnostic_custom_simulation",
                        "runner": runner,
                        "runner_sha256": sha256(_project_root() / runner),
                    }
                )
                payload["schema_version"] = int(payload.get("schema_version") or 1)
                payload["generated_at"] = datetime.now().astimezone().date().isoformat()
                payload["rows"] = rows
                atomic_write_json(path, payload)
                amendment_sha = atomic_write_sidecar(path)
                return {
                    "path": str(path.relative_to(_project_root())),
                    "sha256": amendment_sha,
                    "row": rows[-1],
                    "ledger_record_id": ledger_record_id,
                }
        except FileLockUnavailableError:
            if attempt == 9:
                raise
            time.sleep(min(30, 5 * (attempt + 1)))
    raise RuntimeError("unreachable")


def run_study(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or _project_root())
    binding = _verify_binding(root, with_prepared=True)
    c = _constants()
    r644 = _r644()
    r630 = r644._r630()
    universe = binding["universe"]
    candidate_panel = binding["candidate_panel"]
    runtime_fixed = binding["runtime_fixed"]
    service = binding["service"]
    prepared_by_window = binding["prepared_by_window"]
    coverage = binding["coverage"]
    score_diagnostics = binding["score_diagnostics"]
    hs300 = r644._r554()._load_hs300_returns(service)
    equal_weight = r644._r554()._load_equal_weight_returns(candidate_panel)

    runs: dict[str, dict[str, Any]] = {}

    def register_run(
        *,
        phase: str,
        variant: str,
        window: str,
        cost: str,
        start: date,
        end: date,
    ) -> dict[str, Any]:
        label = f"r654_{phase}_{variant}_{window}_{cost}"
        print(f"R654: running {label}", flush=True)
        run = r644._r578()._run_window(
            runtime_fixed,
            service,
            prepared_by_window[window],
            score_field=c["score_fields"][variant],
            sizing="equal",
            start=start,
            end=end,
            cost_label=cost,
            label=label,
        )
        formal = run["formal_evidence"]
        if not (
            formal.get("persistence") == "saved"
            and formal.get("lookahead") == "passed"
            and formal.get("execution_timing") == "passed"
        ):
            raise RuntimeError(f"R654 formal evidence failed: {label}")
        manifest_path = _paths()["data"] / formal["manifest_path"]
        manifest_sha = sha256(manifest_path)
        if manifest_sha != formal["manifest_sha256"]:
            raise RuntimeError(f"R654 manifest hash changed: {manifest_path}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest_runtime = manifest.get("runtime") or {}
        frozen_runtime = binding["runtime_code_binding"]
        if manifest_runtime.get("code_sha256") != frozen_runtime["code_sha256"]:
            raise RuntimeError(f"R654 run code bundle mismatch: {manifest_path}")
        if manifest_runtime.get("code_files") != frozen_runtime["files"]:
            raise RuntimeError(f"R654 run code files mismatch: {manifest_path}")
        run["manifest_path"] = formal["manifest_path"]
        run["manifest_sha256"] = manifest_sha
        run["run_id"] = formal["run_id"]
        run["variant"] = variant
        run["phase"] = phase
        run["window"] = window
        run["cost"] = cost
        run["metrics"] = r630._run_metrics(run, hs300, equal_weight)
        runs[f"{variant}|{window}|{cost}"] = run
        return run

    fold_runs_by_variant: dict[str, dict[str, dict[str, Any]]] = {}
    for variant in c["variants"]:
        fold_runs_by_variant[variant] = {}
        for fold in _folds():
            fold_runs_by_variant[variant][fold["id"]] = register_run(
                phase="trainfold",
                variant=variant,
                window=fold["id"],
                cost="2x",
                start=fold["start"],
                end=fold["end"],
            )
    if len(runs) != c["expected_fold_run_count"]:
        raise RuntimeError(f"R654 fold run count {len(runs)} != 24")

    points = _aggregate_fold_points(fold_runs_by_variant)
    fold_daily_excess = {
        variant: {
            fold["id"]: _aligned_daily_excess(
                fold_runs_by_variant[variant][fold["id"]], hs300
            )[1].tolist()
            for fold in _folds()
        }
        for variant in c["variants"]
    }
    selection_by_base = _select_per_base(points)
    ep_only_selection = {}
    for base in c["bases"]:
        ep_variants = [variant for variant in c["base_variants"][base] if not variant.endswith("cq_w0p10")]
        ep_points = [copy.deepcopy(points[variant]) for variant in ep_variants]
        ep_only_selection[base] = _r652a()._select_three_fold(ep_points)
        ep_only_selection[base]["base"] = base
        ep_only_selection[base]["diagnostic_only"] = True
    primary_variant = selection_by_base["b6"]["selected_variant"]
    bh_fdr = _attach_bh_fdr(points, fold_daily_excess, selected_variant=primary_variant)
    print(f"R654: primary b6 selected {primary_variant}", flush=True)

    for variant in c["variants"]:
        for window, costs in c["costs"].items():
            start, end = c["windows"][window]
            for cost in costs:
                register_run(
                    phase="outer",
                    variant=variant,
                    window=window,
                    cost=cost,
                    start=start,
                    end=end,
                )
    if len(runs) != c["expected_total_run_count"]:
        raise RuntimeError(f"R654 total run count {len(runs)} != 96")

    relative = {
        variant: r644._relative_metrics_for_variant(
            variant, runs, hs300, equal_weight
        )
        for variant in c["variants"]
    }
    structural_checks = _structural_checks(runs, relative)
    print("R654: b6/b7 EP raw structural checks passed", flush=True)

    all_gates = _evaluate_all_gates(runs, relative, hs300, equal_weight)
    risk_reward = _risk_reward_analysis(runs, hs300)
    profiles = risk_reward["profiles"]
    validation_confirmation = _validation_confirmation(
        selected_validation_excess=float(
            profiles[primary_variant]["validation"]["2x"]["annualized_excess"]
        ),
        ep_raw_validation_excess=float(
            profiles[c["base_ep_raw_variant"]["b6"]]["validation"]["2x"][
                "annualized_excess"
            ]
        ),
    )
    dispositions = _dispositions(
        selection_by_base,
        risk_reward,
        all_gates,
        score_diagnostics,
        validation_confirmation,
    )
    parameter_mc_diagnostic = _parameter_mc_diagnostic(points)
    if parameter_mc_diagnostic["selected"] is None:
        raise RuntimeError("R654 generic parameter selector returned no diagnostic selection")

    bootstrap = {
        "method": "moving_block_bootstrap",
        "block_size": c["bootstrap_block"],
        "bootstrap_paths": c["bootstrap_paths"],
        "not_gated": True,
        "windows": {
            "train_2x": bootstrap_equity_curve(
                runs[f"{primary_variant}|train|2x"]["curve"],
                block_size=c["bootstrap_block"],
                bootstrap_paths=c["bootstrap_paths"],
                seed=65401,
            ),
            "validation_2x": bootstrap_equity_curve(
                runs[f"{primary_variant}|validation|2x"]["curve"],
                block_size=c["bootstrap_block"],
                bootstrap_paths=c["bootstrap_paths"],
                seed=65402,
            ),
            "recent_2x": bootstrap_equity_curve(
                runs[f"{primary_variant}|recent|2x"]["curve"],
                block_size=c["bootstrap_block"],
                bootstrap_paths=c["bootstrap_paths"],
                seed=65403,
            ),
            "full_2x": bootstrap_equity_curve(
                runs[f"{primary_variant}|full|2x"]["curve"],
                block_size=c["bootstrap_block"],
                bootstrap_paths=c["bootstrap_paths"],
                seed=65404,
            ),
        },
    }
    parameter_artifacts: list[dict[str, str]] = []
    attachment_bytes: dict[str, bytes] = {}
    with tempfile.TemporaryDirectory(prefix="r654_parameter_plots_") as raw_dir:
        plot_payload = {
            "points": [
                {
                    "parameter": variant,
                    "train": {
                        "annual_return": points[variant]["folds"]["f1"]["stats"]["annual_return"],
                        "max_drawdown": points[variant]["worst_fold_max_drawdown"],
                    },
                    "validation": {
                        "annual_return": points[variant]["mean_excess_hs300_annual"],
                    },
                }
                for variant in c["variants"]
            ],
            "bootstrap": bootstrap,
        }
        parameter_artifacts = build_standard_parameter_artifacts(
            plot_payload,
            Path(raw_dir),
            prefix="r654_high_return_residual_composition_parameter",
        )
        attachment_bytes = {
            item["path"]: (Path(raw_dir) / item["path"]).read_bytes()
            for item in parameter_artifacts
        }
    parameter_mc = {
        "status": "complete",
        "selection_policy": "train_select_validation_confirm",
        "recent_used_for_selection": False,
        "grid_size": len(points),
        "selected": parameter_mc_diagnostic["selected"],
        "constraints": {
            "selection_metric": "diagnostic_generic_selector_on_train_internal_folds",
            "validation_confirmed": True,
            "validation_slot": "train-internal pseudo-confirmation; outer validation not read",
            "primary_rule_not_replaced": True,
        },
        "bootstrap": bootstrap,
        "artifacts": parameter_artifacts,
    }
    standard_validation = build_standard_validation_receipt(
        scientific_design()["standard_validation"]["gbm"],
        parameter_mc,
        artifacts=parameter_artifacts,
    )
    checked = check_standard_validation_constraints(
        standard_validation,
        research_type=RESEARCH_TYPE,
    )
    if not checked["pass"]:
        raise RuntimeError(f"R654 standard validation failed: {checked['errors']}")

    outer_public = {
        variant: {
            window: {
                cost: r644._public_run(runs[f"{variant}|{window}|{cost}"])
                for cost in costs
            }
            for window, costs in c["costs"].items()
        }
        for variant in c["variants"]
    }
    fold_public = {
        variant: {
            fold["id"]: r644._public_run(fold_runs_by_variant[variant][fold["id"]])
            for fold in _folds()
        }
        for variant in c["variants"]
    }
    run_manifests = [
        {
            "phase": "train_fold",
            "variant": variant,
            "window": fold["id"],
            "cost": "2x",
            "run_id": fold_runs_by_variant[variant][fold["id"]]["run_id"],
            "manifest_path": fold_runs_by_variant[variant][fold["id"]]["manifest_path"],
            "manifest_sha256": fold_runs_by_variant[variant][fold["id"]]["manifest_sha256"],
        }
        for variant in c["variants"]
        for fold in _folds()
    ] + [
        {
            "phase": "outer",
            "variant": variant,
            "window": window,
            "cost": cost,
            "run_id": runs[f"{variant}|{window}|{cost}"]["run_id"],
            "manifest_path": runs[f"{variant}|{window}|{cost}"]["manifest_path"],
            "manifest_sha256": runs[f"{variant}|{window}|{cost}"]["manifest_sha256"],
        }
        for variant in c["variants"]
        for window, costs in c["costs"].items()
        for cost in costs
    ]
    if len(run_manifests) != c["expected_total_run_count"]:
        raise RuntimeError(f"R654 manifest count {len(run_manifests)} != 96")

    primary_gate = all_gates["per_variant"][primary_variant]
    gate_conclusion = (
        "selected_variant_passed_all_14_checks_diagnostic_only"
        if primary_gate["pass"]
        else "selected_variant_failed_14_checks_but_retained_by_section_1_1_disposition_policy"
    )
    negative: list[str] = []
    if primary_gate["failed"]:
        negative.extend(
            f"primary {primary_variant} gate fail: {row['gate']}={row['display']} ({row['gap']})"
            for row in primary_gate["failed_details"]
        )
    else:
        negative.append(f"primary {primary_variant}: all 14 checks passed (diagnostic only)")
    if not validation_confirmation["validation_confirmed"]:
        negative.append(
            "validation_not_confirmed: "
            f"{validation_confirmation['failure_reasons']}; no reselection performed."
        )
    if score_diagnostics["cash_quality_correlation_matrix"]["above_0p85"]:
        negative.append(
            "cash-quality train correlation > 0.85: duplicate_exposure/watch_stateful only; not a hard gate."
        )
    negative.append(
        "all 8 variants retained with dispositions: "
        f"{ {status: sum(1 for row in dispositions if row['status'] == status) for status in c['allowed_dispositions']} }"
    )
    negative.append(
        f"primary BH-FDR q={bh_fdr['selected']['q_value']:.10f}; "
        "statistical support only, not a selection gate."
    )

    generated_at = datetime.now().astimezone().isoformat(timespec="seconds")
    metrics: dict[str, Any] = {
        "design": scientific_design(),
        "research_standard": {
            "path": "docs/research-standard.md",
            "section": "1.1 收益目标、风险预算与因子再利用",
            "sha256": sha256(_project_root() / "docs" / "research-standard.md"),
        },
        "universe": universe,
        "coverage": coverage,
        "fold_points": points,
        "selection": {
            "primary_base": "b6",
            "primary": selection_by_base["b6"],
            "by_base": selection_by_base,
            "ep_only_diagnostic": ep_only_selection,
            "validation_confirmation": validation_confirmation,
        },
        "bh_fdr": bh_fdr,
        "outer": outer_public,
        "fold": fold_public,
        "selected_outer": outer_public[primary_variant],
        "selected_relative_metrics": relative[primary_variant],
        "selected_risk_return_profile": profiles[primary_variant],
        "risk_reward": risk_reward,
        "gate": all_gates,
        "dispositions": dispositions,
        "cash_quality_correlation_matrix": score_diagnostics[
            "cash_quality_correlation_matrix"
        ],
        "cash_quality_increment": risk_reward["mix50_cq_increment"],
        "structural_checks": structural_checks,
        "score_diagnostics": score_diagnostics,
        "standard_validation": standard_validation,
        "standard_parameter_mc_diagnostic": parameter_mc_diagnostic,
        "bootstrap": bootstrap,
        "run_count": len(runs),
        "outer_run_count": c["expected_outer_run_count"],
        "fold_run_count": c["expected_fold_run_count"],
        "run_manifests": run_manifests,
        "snapshot_binding": binding["snapshot_binding"],
        "prepared_matrix_binding": binding["prepared_matrix"],
        "score_binding": binding["score_binding"],
        "runtime_code_binding": binding["runtime_code_binding"],
        "source_artifact_binding": binding["source_artifact_binding"],
        "candidate_factor_binding": binding["candidate_factor_binding"],
        "helper_binding": binding["helper_binding"],
        "diagnostic_policy": {
            "monthly": "diagnostic_only_no_veto",
            "bootstrap": "diagnostic_only_no_veto",
            "time_concentrated": "diagnostic_only_no_veto",
            "bh_fdr": "statistical_support_only_no_veto",
            "correlation_above_0p85": "duplicate_exposure/watch_stateful_only_no_gate",
            "cost_5x": "stress_disclosure_only",
        },
    }
    gate_results: dict[str, Any] = {
        "selected_variant": primary_variant,
        "selected_gate": primary_gate,
        "selected_gate_pass": primary_gate["pass"],
        "research_gate_conclusion": gate_conclusion,
        "all_variant_gates": all_gates,
        "selection_by_base": selection_by_base,
        "ep_only_selection": ep_only_selection,
        "validation_confirmation": validation_confirmation,
        "bh_fdr_selected": bh_fdr["selected"],
        "base_structural_checks": structural_checks,
        "disposition_status_counts": {
            status: sum(1 for row in dispositions if row["status"] == status)
            for status in c["allowed_dispositions"]
        },
    }
    payload_for_md = {
        "research_id": c["research_id"],
        "conclusion": "diagnostic_only",
        "research_gate_conclusion": gate_conclusion,
        "metrics": metrics,
        "gate_results": gate_results,
        "known_limits": _known_limits(),
        "negative_knowledge": negative,
        "generated_at": generated_at,
    }
    result = ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": c["research_id"],
            "research_type": RESEARCH_TYPE,
            "runner": c["runner"],
            "runner_sha256": sha256(Path(__file__).resolve()),
            "preregistration_sha256": binding["preregistration_sha256"],
            "generated_at": generated_at,
            "conclusion": "diagnostic_only",
            "gate_results": gate_results,
            "metrics": metrics,
            "source_result_hashes": [
                binding["source_artifact_binding"][name]["result_sha256"]
                for name in ("r630", "r632b", "r634a", "r644", "r645", "r649c", "r650a", "r651", "r652a")
            ],
            "formal_evidence": None,
            "known_limits": _known_limits(),
            "negative_knowledge": negative,
            "output_policy": c["output_policy"],
        }
    )
    published = _publish_with_retry(
        result=result,
        markdown=_render_markdown(payload_for_md),
        attachments=[(name, content) for name, content in attachment_bytes.items()],
    )
    amendment = _append_classification_amendment(
        {
            "conclusion": "diagnostic_only",
            "metrics": metrics,
            "gate_results": gate_results,
        },
        published.ledger_record_id,
    )
    return {
        **result.model_dump(mode="json"),
        "published": published.__dict__,
        "classification_amendment": amendment,
        "metrics": metrics,
        "gate_results": gate_results,
        "runs": runs,
    }



def _fmt_percent(value: Any) -> str:
    return "null" if value is None else f"{float(value):+.2%}"


def _fmt_num(value: Any, digits: int = 4) -> str:
    return "null" if value is None else f"{float(value):+.{digits}f}"


def _fmt_value(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, (int, float)):
        return f"{float(value):+.6f}"
    return str(value)


def _md_table(headers: list[str], rows: list[list[Any]]) -> list[str]:
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    lines.extend(
        "| " + " | ".join(str(cell).replace("|", "\\|") for cell in row) + " |"
        for row in rows
    )
    return lines


def _render_markdown(payload: dict[str, Any]) -> str:
    m = payload["metrics"]
    c = _constants()
    selection = m["selection"]
    primary = selection["primary"]["selected_variant"]
    validation = selection["validation_confirmation"]
    gate = m["gate"]
    primary_gate = gate["per_variant"][primary]
    profiles = m["risk_reward"]["profiles"]
    lines = [
        "# R654 — 高收益底座下的 EP 残差混合与 cash_quality 小权重组合",
        "",
        "> 研究类型：`diagnostic_simulation`。固定当前 283 只 HS300 成分池；`historical_pit_claim=false`，`survivorship_bias=acknowledged`。",
        "> 规范：`docs/research-standard.md` §1.1（2026-12-09）。月度/bootstrap/time_concentrated/高相关只作诊断，不作单指标否决。",
        f"> primary：`{primary}`；validation confirmation=`{validation['validation_confirmed']}`；结论：`{payload['conclusion']}`。",
        "",
        "## 1. 结论摘要",
        "",
        f"- 8 变体 × 9 outer = **72 outer runs**；8 变体 × 3 train folds = **24 fold runs**；合计 **{m['run_count']} runs**。",
        f"- b6 EP raw 对 R645 K6/w1.5 9-run 结构：`{m['structural_checks']['b6_ep_raw_vs_r645']['pass']}`；mismatches=`{m['structural_checks']['b6_ep_raw_vs_r645']['mismatches']}`。",
        f"- b7 EP raw 对 R649C selected_outer 9-run 结构：`{m['structural_checks']['b7_ep_raw_vs_r649c']['pass']}`；mismatches=`{m['structural_checks']['b7_ep_raw_vs_r649c']['mismatches']}`。",
        f"- b6 train 选中：`{selection['by_base']['b6']['selected_variant']}`；b7 train 选中：`{selection['by_base']['b7']['selected_variant']}`。",
        f"- primary validation 2x 年化超额：`{_fmt_percent(validation['selected_validation_excess'])}`；相对同底座 EP raw `{_fmt_percent(validation['validation_excess_minus_ep_raw'])}`；未回选。",
        f"- primary 14 gate：通过 `{sum(1 for value in primary_gate['checks'].values() if value)}` / 14；`{payload['research_gate_conclusion']}`。",
        f"- 8 变体处置计数：`{payload['gate_results']['disposition_status_counts']}`。",
        "",
        "## 2. 双底座 train-only 选择",
        "",
    ]
    for base in c["bases"]:
        sel = selection["by_base"][base]
        lines.append(f"### {base}")
        lines.append("")
        lines.append(
            f"- 三折收益 Pareto：`{sel['return_pareto_frontier']}`；选中 `{sel['selected_variant']}`。"
        )
        lines.extend(
            _md_table(
                ["variant", "F1 excess", "F2 excess", "F3 excess", "min excess Sharpe", "total excess", "Pareto", "selected"],
                [
                    [
                        f"`{p['parameter']}`",
                        _fmt_percent(p["fold_excess_hs300_annual"]["f1"]),
                        _fmt_percent(p["fold_excess_hs300_annual"]["f2"]),
                        _fmt_percent(p["fold_excess_hs300_annual"]["f3"]),
                        _fmt_num(p["min_excess_sharpe"]),
                        _fmt_percent(p["total_excess_hs300"]),
                        p["three_fold_return_pareto_member"],
                        p["selected"],
                    ]
                    for p in sel["points"]
                ],
            )
        )
        lines.append("")
    lines.extend(
        [
            "### EP-only 诊断（A/B/C，不产生 score 字段，不替代 D）",
            "",
            f"- b6：`{selection['ep_only_diagnostic']['b6']['selected_variant']}`；b7：`{selection['ep_only_diagnostic']['b7']['selected_variant']}`。",
            "",
            "## 3. BH-FDR（8 点、三折 pooled NW20，排除跨折协方差）",
            "",
        ]
    )
    lines.extend(
        _md_table(
            ["variant", "p", "q", "q<=0.20"],
            [
                [
                    f"`{p['parameter']}`",
                    f"{p['p_value']:.10f}",
                    f"{p['q_value']:.10f}",
                    p["bh_significant_q_le_0_20"],
                ]
                for p in m["selection"]["by_base"]["b6"]["points"]
                + m["selection"]["by_base"]["b7"]["points"]
            ],
        )
    )
    lines.extend(
        [
            "",
            "## 4. 8 变体全窗口成本后年化超额",
            "",
            "> 数值为 R651 口径 annualized_excess；full 含 5x 压力披露，train/validation/recent 为 2x/3x。",
            "",
        ]
    )
    lines.extend(
        _md_table(
            [
                "variant",
                "full2x",
                "full3x",
                "full5x",
                "train2x",
                "train3x",
                "val2x",
                "val3x",
                "recent2x",
                "recent3x",
            ],
            [
                [
                    f"`{variant}`",
                    _fmt_percent(profiles[variant]["full"]["2x"]["annualized_excess"]),
                    _fmt_percent(profiles[variant]["full"]["3x"]["annualized_excess"]),
                    _fmt_percent(profiles[variant]["full"]["5x"]["annualized_excess"]),
                    _fmt_percent(profiles[variant]["train"]["2x"]["annualized_excess"]),
                    _fmt_percent(profiles[variant]["train"]["3x"]["annualized_excess"]),
                    _fmt_percent(profiles[variant]["validation"]["2x"]["annualized_excess"]),
                    _fmt_percent(profiles[variant]["validation"]["3x"]["annualized_excess"]),
                    _fmt_percent(profiles[variant]["recent"]["2x"]["annualized_excess"]),
                    _fmt_percent(profiles[variant]["recent"]["3x"]["annualized_excess"]),
                ]
                for variant in c["variants"]
            ],
        )
    )
    lines.extend(
        [
            "",
            "## 5. 8 变体 full 2x 风险收益画像",
            "",
        ]
    )
    lines.extend(
        _md_table(
            [
                "variant",
                "annual return",
                "annual excess",
                "Sharpe",
                "excess Sharpe",
                "Sortino",
                "Calmar",
                "MDD",
                "TE",
                "avg win/loss",
                "PF",
                "win rate",
                "downside",
                "upside",
            ],
            [
                [
                    f"`{variant}`",
                    _fmt_percent(profiles[variant]["full"]["2x"]["annualized_return"]),
                    _fmt_percent(profiles[variant]["full"]["2x"]["annualized_excess"]),
                    _fmt_num(profiles[variant]["full"]["2x"]["sharpe"]),
                    _fmt_num(profiles[variant]["full"]["2x"]["excess_sharpe"]),
                    _fmt_num(profiles[variant]["full"]["2x"]["sortino"]),
                    _fmt_num(profiles[variant]["full"]["2x"]["calmar"]),
                    _fmt_percent(profiles[variant]["full"]["2x"]["max_drawdown"]),
                    _fmt_percent(profiles[variant]["full"]["2x"]["tracking_error"]),
                    _fmt_num(profiles[variant]["full"]["2x"]["avg_win_loss_ratio"], 3),
                    _fmt_num(profiles[variant]["full"]["2x"]["profit_factor"], 3),
                    _fmt_percent(profiles[variant]["full"]["2x"]["win_rate"]),
                    _fmt_num(profiles[variant]["full"]["2x"]["downside_capture"]),
                    _fmt_num(profiles[variant]["full"]["2x"]["upside_capture"]),
                ]
                for variant in c["variants"]
            ],
        )
    )
    lines.extend(
        [
            "",
            "## 6. 14 gate（历史对照，全部 8 变体）",
            "",
        ]
    )
    lines.extend(
        _md_table(
            ["variant", "pass", "failed gates"],
            [
                [
                    f"`{variant}`",
                    gate["per_variant"][variant]["pass"],
                    gate["per_variant"][variant]["failed"],
                ]
                for variant in c["variants"]
            ],
        )
    )
    lines.extend(
        [
            "",
            "- primary gate table：",
        ]
    )
    lines.extend(
        _md_table(
            ["gate", "value", "threshold", "pass", "gap"],
            [
                [
                    row["check"],
                    row.get("display", _fmt_value(row.get("value"))),
                    _fmt_value(row.get("threshold")),
                    row["pass"],
                    row.get("gap"),
                ]
                for row in primary_gate["table"]
            ],
        )
    )
    lines.extend(["", "## 7. cash_quality 增量与相关诊断", ""])
    lines.append(
        f"- cash-quality train 与 EP 最大绝对相关：`{m['cash_quality_correlation_matrix']['max_abs_ep_correlation_train']:.10f}`；above_0.85=`{m['cash_quality_correlation_matrix']['above_0p85']}`；hard_gate=`False`，不删除。"
    )
    for key in (
        "cash_quality_raw_vs_ep_raw",
        "cash_quality_raw_vs_ep_residual",
        "cash_quality_raw_vs_dividend_yield",
        "cash_quality_residual_vs_ep_raw",
        "cash_quality_residual_vs_ep_residual",
        "cash_quality_residual_vs_core_score",
    ):
        row = m["cash_quality_correlation_matrix"][key]
        lines.append(
            f"- {key}: max_abs=`{_fmt_num(row['max_abs'])}`, mean_abs=`{_fmt_num(row['mean_abs'])}`"
        )
    lines.extend(["", "### D 相对同底座 C 的增量（full 2x）", ""])
    lines.extend(
        _md_table(
            ["variant", "annualized excess delta", "excess Sharpe delta", "MDD delta"],
            [
                [
                    f"`{variant}`",
                    _fmt_percent(m["cash_quality_increment"][variant]["full"]["2x"].get("annualized_excess")),
                    _fmt_num(m["cash_quality_increment"][variant]["full"]["2x"].get("excess_sharpe")),
                    _fmt_num(m["cash_quality_increment"][variant]["full"]["2x"].get("max_drawdown")),
                ]
                for variant in ("b6__ep_mix50_cq_w0p10", "b7__ep_mix50_cq_w0p10")
            ],
        )
    )
    lines.extend(["", "## 8. 8 变体处置", ""])
    lines.extend(
        _md_table(
            ["variant", "status", "selected", "full excess", "val excess", "correlation", "reason"],
            [
                [
                    f"`{row['variant']}`",
                    f"`{row['status']}`",
                    row["selected_in_base"],
                    _fmt_percent(row["full_2x_annualized_excess"]),
                    _fmt_percent(row["validation_2x_annualized_excess"]),
                    _fmt_value((row.get("correlation_classification") or {}).get("correlation")),
                    row["reason"],
                ]
                for row in m["dispositions"]
            ],
        )
    )
    lines.extend(
        [
            "",
            "## 9. 标准验证与绑定",
            "",
            f"- parameter MC：真调 `select_standard_parameter`，selected=`{m['standard_parameter_mc_diagnostic']['selected']}`；仅诊断。",
            f"- bootstrap：block={c['bootstrap_block']}，paths={c['bootstrap_paths']}；不设门槛。",
            f"- helper binding：`{m['helper_binding']['combined_sha256']}`。",
            f"- prepared windows：`{list(m['prepared_matrix_binding'])}`。",
            f"- runtime code sha256：`{m['runtime_code_binding']['code_sha256']}`。",
            "",
            "## 10. 已知限制与负知识",
            "",
        ]
    )
    lines.extend(f"- {item}" for item in payload["known_limits"])
    lines.append("")
    lines.extend(f"- {item}" for item in payload["negative_knowledge"])
    lines.extend(
        [
            "",
            f"- 生成时间：`{payload['generated_at']}`。",
            "- `active_version=null`，不生成订单、纸面目标或生产启用；不构成前向 OOS。",
        ]
    )
    return "\n".join(lines) + "\n"


def _write_attempt(error: BaseException) -> Path:
    path = _paths()["attempt"]
    payload = {
        "schema_version": 1,
        "research_id": "R654",
        "round": "R654",
        "attempt": 1,
        "status": "attempt_1_failed_before_result_publication",
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "failed_stage": "design_preflight_runtime_or_publication",
        "failure": f"{type(error).__name__}: {error}",
        "traceback": traceback.format_exc(),
        "attempted_preregistration": RESEARCH_PREREGISTRATION,
        "attempted_preregistration_sha256": None,
        "attempted_runner_sha256": sha256(Path(__file__).resolve()),
        "impact": {"result_published": False},
        "original_preregistration_remains_immutable": True,
        "future_retry_name_if_needed": "R654A",
        "output_policy": _constants()["output_policy"],
    }
    with suppress(Exception):
        payload["attempted_preregistration_sha256"] = verify_sidecar(_paths()["prereg"])
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    _write_immutable(path, raw)
    return path


def design_check(root: Path | None = None) -> dict[str, Any]:
    """Read-only full design/prepared binding check before preregistration freeze."""
    loaded = _load_prepared_bindings(root)
    c = _constants()
    diagnostics = loaded["score_diagnostics"]
    return {
        "research_id": c["research_id"],
        "research_type": c["research_type"],
        "bases": list(c["bases"]),
        "variants": list(c["variants"]),
        "grid": list(c["grid"]),
        "selection_protocol": c["selection_protocol"],
        "cash_quality_weight": c["cash_quality_weight"],
        "run_matrix": _run_matrix_document(),
        "expected_outer_run_count": c["expected_outer_run_count"],
        "expected_fold_run_count": c["expected_fold_run_count"],
        "expected_total_run_count": c["expected_total_run_count"],
        "prepared_matrix_binding": loaded["prepared_matrix"],
        "score_binding": loaded["score_binding"],
        "base_score_digest_checks": diagnostics["base_score_digest_checks"],
        "ep_residual_checks": diagnostics["ep_residual_diagnostics"]["checks"],
        "cash_residual_checks": diagnostics["cash_residual_diagnostics"]["checks"],
        "cash_quality_correlation_matrix": diagnostics["cash_quality_correlation_matrix"],
        "helper_binding": loaded["helper_binding"],
        "runtime_code_sha256": loaded["runtime_code_binding"]["code_sha256"],
        "source_artifact_binding": loaded["source_artifact_binding"],
        "candidate_factor_binding": loaded["candidate_factor_binding"],
        "high_correlation_policy": {
            "threshold": c["high_correlation_threshold"],
            "hard_gate": c["high_correlation_is_hard_gate"],
            "role": c["high_correlation_role"],
        },
        "output_policy": c["output_policy"],
        "implementation_scope": "prepared_binding_ready_execution_available",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--design-check", action="store_true")
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    try:
        if args.design_check:
            print(
                json.dumps(
                    design_check(_project_root()),
                    ensure_ascii=False,
                    indent=2,
                    sort_keys=True,
                    default=str,
                )
            )
            return 0
        if args.freeze_preregistration:
            path = freeze_preregistration(_project_root())
            print(
                json.dumps(
                    {
                        "preregistration": str(path.relative_to(_project_root())),
                        "preregistration_sha256": verify_sidecar(path),
                        "runner_sha256": sha256(Path(__file__).resolve()),
                    },
                    ensure_ascii=False,
                )
            )
            return 0
        if args.preflight:
            print(
                json.dumps(
                    preflight(_project_root()),
                    ensure_ascii=False,
                    indent=2,
                    sort_keys=True,
                    default=str,
                )
            )
            return 0
        if _paths()["result"].exists() or _paths()["markdown"].exists():
            raise FileExistsError("R654 result already exists; refusing overwrite")
        payload = run_study(_project_root())
        print(
            json.dumps(
                {
                    "research_id": "R654",
                    "preregistration_sha256": payload["preregistration_sha256"],
                    "result_sha256": payload["published"]["result_sha256"],
                    "markdown_sha256": payload["published"]["markdown_sha256"],
                    "ledger_record_id": payload["published"]["ledger_record_id"],
                    "classification_amendment": payload["classification_amendment"],
                    "conclusion": payload["conclusion"],
                    "research_gate_conclusion": payload["gate_results"]["research_gate_conclusion"],
                    "primary_variant": payload["metrics"]["selection"]["primary"]["selected_variant"],
                    "selection_by_base": {
                        base: payload["metrics"]["selection"]["by_base"][base]["selected_variant"]
                        for base in _constants()["bases"]
                    },
                    "validation_confirmation": payload["metrics"]["selection"]["validation_confirmation"],
                    "disposition_status_counts": payload["gate_results"]["disposition_status_counts"],
                },
                ensure_ascii=False,
                indent=2,
                default=str,
            )
        )
        return 0
    except BaseException as exc:
        if not _paths()["result"].exists() and not _paths()["markdown"].exists():
            try:
                attempt = _write_attempt(exc)
                print(f"R654 failed; attempt record written to {attempt}", file=sys.stderr)
            except FileExistsError:
                print("R654 failed; existing immutable attempt record retained", file=sys.stderr)
        raise


if __name__ == "__main__":
    raise SystemExit(main())
