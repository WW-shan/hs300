#!/usr/bin/env python3
"""R668 fixed 5% revenue-growth-low increments over the frozen K7 base.

This is a historical, research-only diagnostic. The two alternatives and all
selection rules are fixed before portfolio returns are read. It never selects
from the mutable current-member cache and never enables a strategy.
"""
from __future__ import annotations

import argparse
import copy
import json
import math
import numbers
import re
import sys
import tempfile
import time
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import research_r664_factor_reuse as base  # noqa: E402
import research_r668_scoring as scoring  # noqa: E402

from app.backtest.evidence import runtime_version  # noqa: E402
from app.backtest.strategy import BacktestResultPolicy  # noqa: E402
from app.factor_research.evidence_guard import require_formal_evidence  # noqa: E402
from app.factor_research.locking import FileLockUnavailableError  # noqa: E402
from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
)
from app.factor_research.standard_parameter_mc import (  # noqa: E402
    bootstrap_equity_curve,
    build_standard_parameter_artifacts,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)

RESEARCH_ID = "R668"
RESEARCH_TYPE = "diagnostic_simulation"
RUNNER = "scripts/research_r668_revenue_growth_increment.py"
RESEARCH_PREREGISTRATION = "data/factor_research/research/r668_revenue_growth_increment_preregistration.json"
PREREG_PATH = ROOT / RESEARCH_PREREGISTRATION
RESULT_PATH = ROOT / "data/factor_research/research/r668_revenue_growth_increment_result.json"
MARKDOWN_PATH = RESULT_PATH.with_suffix(".md")
FACTOR_ID = "revenue_yoy_latest"
DIRECTION = "low"
CANDIDATE_WEIGHT = 0.05
MIN_CROSS_SECTION = 30
START = date(2022, 5, 5)
CUTOFF = date(2026, 11, 5)
BASE_VARIANT = base.BASE_VARIANT
NEW_VARIANTS = ("revenue_growth_raw_w0p05", "revenue_growth_residual_w0p05")
VARIANT_ORDER = (BASE_VARIANT, *NEW_VARIANTS)
SCORE_FIELDS = {
    BASE_VARIANT: base.SCORE_FIELDS[BASE_VARIANT],
    NEW_VARIANTS[0]: "r668_revenue_growth_raw_w0p05_score",
    NEW_VARIANTS[1]: "r668_revenue_growth_residual_w0p05_score",
}
RAW_RANK_FIELD = "_r668_revenue_growth_raw_rank"
RESIDUAL_RAW_FIELD = "_r668_revenue_growth_residual_raw"
RESIDUAL_RANK_FIELD = "_r668_revenue_growth_residual_rank"
FOLDS = base.FOLDS
OUTER_WINDOWS = base.OUTER_WINDOWS
ALL_WINDOWS = base.ALL_WINDOWS
BASE_MAX_POSITIONS = base.BASE_MAX_POSITIONS
BASE_INDUSTRY_CAP = base.BASE_INDUSTRY_CAP
FROZEN_EXECUTION = dict(base.FROZEN_EXECUTION)
_OUTER_COSTS = dict(base._OUTER_COSTS)
_COST_PROFILES = dict(base._COST_PROFILES)
_RUN_ID_RE = re.compile(r"[0-9a-f]{10,32}\Z")
_SHA_RE = re.compile(r"[0-9a-f]{64}\Z")
SCORE_BINDING_SHA256 = "275ff54d22f4dffd523f2841af98ddb5107be91357b462952632474732656277"
FACTOR_SET_ID = "research_ep_gated_v1"
FACTOR_SET_VERSION = 8
FACTOR_SET_PARENT_VERSION = 4
V8_FILE_SHA256 = "6ef51e3fb49c0e2531c5a3d67ea293c5a1e0e7e155a786c92f318930f8e1403b"
R661A_RESULT_SHA256 = "972e2e54ec2e716f4f969a3545b63174a60f18cbf2adfaabbdc38438160b74b6"
R661A_PREREGISTRATION_SHA256 = "f89c6949a1e3ce2b5021373e642c980170e9c413beaa282578de16945235485a"
R661A_MARKDOWN_SHA256 = "04a941925596fb2422f92d7573bf613f1724b65a4088bf4ecdaced7b4764afe5"
R661A_RUNNER_SHA256 = "81cf6ebf10028e3b2e37ef676f423d10c7f0a143dba6845d5bae42b0c569ce46"
R667C_RESULT_SHA256 = "8b535e879b9c38f1a64ec1b6aad1ad4741c8726cbd658a5b243c2e62531824ec"
R667C_PREREGISTRATION_SHA256 = "3f93ac30cad1a39988de485db69bf549c48712f6a6acb1a0de667f492a6ded2d"
R667C_RUNNER_SHA256 = "ed1927c958686211f93532c86a3ea114be538d386952bf015a7a4cb4e3ceb010"
R667C_MARKDOWN_SHA256 = "4e2c82364a7dd19387dbb73aecf471f172da5d8ff43b44078ac1d11c89747542"
CATALOG_DEFINITION_FINGERPRINT = "sha256:d9e80feca5408579aedcdc064cb9773beca6fab4689b5f707a332352ad12d6cc"
RESOLVER_DEFINITION_FINGERPRINT = "sha256:ce7853bd232849c9f8a04cbb26234c24067b4cb470e26e33ac131de61b4a36cb"


def _load_module(name: str) -> Any:
    return base._load_module(name)


def _r659a() -> Any:
    return base._r659a()


def _r661a() -> Any:
    return base._r661a()


def _r652a() -> Any:
    return base._r652a()


def sha256(path: Path) -> str:
    return base.sha256(path)


def canonical_sha256(value: Any) -> str:
    return base.canonical_sha256(value)


def verify_sidecar(path: Path) -> str:
    return base.verify_sidecar(path)


def output_policy() -> dict[str, Any]:
    return {
        "active_version": None,
        "orders_generated": False,
        "paper_target_generated": False,
        "production_enabled": False,
    }


def variant_specs() -> tuple[dict[str, Any], ...]:
    rows = [
        {
            "variant": BASE_VARIANT,
            "kind": "base",
            "source": "R659A p10/c3 via R657A K7 cash-quality residual 0.25",
            "max_positions": BASE_MAX_POSITIONS,
            "industry_cap": BASE_INDUSTRY_CAP,
            "candidate_key": None,
            "mode": None,
            "candidate_weight": 0.0,
            "score_field": SCORE_FIELDS[BASE_VARIANT],
        }
    ]
    for variant, mode in ((NEW_VARIANTS[0], "raw"), (NEW_VARIANTS[1], "residual")):
        rows.append(
            {
                "variant": variant,
                "kind": "single",
                "source": f"R668 {FACTOR_ID} low {mode} fixed 0.05 overlay",
                "max_positions": BASE_MAX_POSITIONS,
                "industry_cap": BASE_INDUSTRY_CAP,
                "candidate_key": "revenue_growth",
                "mode": mode,
                "candidate_weight": CANDIDATE_WEIGHT,
                "score_field": SCORE_FIELDS[variant],
            }
        )
    return tuple(rows)


def run_plan() -> dict[str, Any]:
    runs: list[dict[str, Any]] = []
    for spec in variant_specs():
        for fold in FOLDS:
            runs.append({"phase": "train_fold", "variant": spec["variant"], "window": fold["id"], "cost": "2x"})
        for window, costs in _OUTER_COSTS.items():
            for cost in costs:
                runs.append({"phase": "outer", "variant": spec["variant"], "window": window, "cost": cost})
    new_runs = [row for row in runs if row["variant"] in NEW_VARIANTS]
    reuse_runs = [row for row in runs if row["variant"] == BASE_VARIANT]
    counts = {
        "new": len(new_runs),
        "reuse": len(reuse_runs),
        "total": len(runs),
        "per_variant": {spec["variant"]: sum(row["variant"] == spec["variant"] for row in runs) for spec in variant_specs()},
    }
    expected = {"new": 24, "reuse": 12, "total": 36, "per_variant": {variant: 12 for variant in VARIANT_ORDER}}
    if counts != expected:
        raise RuntimeError(f"R668 frozen run budget changed: {counts}")
    return {"research_id": RESEARCH_ID, "research_type": RESEARCH_TYPE, "base_variant": BASE_VARIANT,
            "new_variants": NEW_VARIANTS, "runs": runs, "new_runs": new_runs, "reuse_runs": reuse_runs, "counts": counts}


def selection_protocol() -> dict[str, Any]:
    return scoring.selection_protocol()


def preregistration_selection_sections() -> dict[str, Any]:
    protocol = selection_protocol()
    digest = canonical_sha256(protocol)
    return {
        "parameters": {"selection_protocol": protocol, "selection_protocol_sha256": digest},
        "gates": {"selection_protocol": protocol, "selection_protocol_sha256": digest},
    }


def select_incremental_risk_return(points: list[dict[str, Any]]) -> dict[str, Any]:
    return scoring.select_incremental_risk_return(points)


def directional_rank(values: list[Any], direction: str) -> list[float | None]:
    return scoring.directional_rank(values, direction, min_cross_section=MIN_CROSS_SECTION)


def candidate_rank_frame(frame: pl.DataFrame) -> pl.DataFrame:
    return scoring.candidate_rank_frame(frame, FACTOR_ID, RAW_RANK_FIELD)


def residualize_candidate_rank(frame: pl.DataFrame) -> tuple[pl.DataFrame, dict[str, Any]]:
    return scoring.residualize_candidate_rank(frame, RAW_RANK_FIELD, RESIDUAL_RAW_FIELD, RESIDUAL_RANK_FIELD)


def all_base_replays_exact(runs: dict[str, dict[str, Any]]) -> bool:
    return scoring.all_base_replays_exact(runs)


def verify_factor_set_v8(root: Path = ROOT) -> dict[str, Any]:
    path = root / "data/factor_research/sets" / FACTOR_SET_ID / "versions" / "v0008.json"
    if verify_sidecar(path) != V8_FILE_SHA256:
        raise RuntimeError("R668 factor-set v8 bytes changed")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload["set_id"] != FACTOR_SET_ID or payload["version"] != 8 or payload["parent_version"] != 4:
        raise RuntimeError("R668 factor-set v8 identity changed")
    members = {row["factor_id"]: row for row in payload["members"]}
    member = members[FACTOR_ID]
    if (member["direction"], float(member["weight"]), member["membership_status"], member["research_only"]) != ("low", 0.05, "watch", True):
        raise RuntimeError("R668 v8 candidate is not the frozen watch-only 0.05 low variant")
    if member["definition_fingerprint"] != RESOLVER_DEFINITION_FINGERPRINT:
        raise RuntimeError("R668 v8 resolver fingerprint changed")
    head = json.loads((path.parents[1] / "head.json").read_text(encoding="utf-8"))
    if head["watch_version"] != 4 or head["active_version"] is not None:
        raise RuntimeError("R668 must not move watch head or activate a version")
    return {"file_sha256": V8_FILE_SHA256, "content_sha256": payload["content_sha256"], "version": 8,
            "parent_version": 4, "watch_head_version": head["watch_version"], "active_version": None,
            "member": member, "scope": payload["scope"]}


def verify_r668_supporting_hashes(root: Path = ROOT) -> dict[str, str]:
    paths = {
        "r668_scoring_helper_sha256": root / "scripts/research_r668_scoring.py",
        "r668_tests_sha256": root / "backend/tests/test_research_r668_revenue_growth_increment.py",
        "r668_scoring_tests_sha256": root / "backend/tests/test_research_r668_scoring.py",
        "r668_spec_sha256": root / "docs/superpowers/specs/2026-12-11-r668-revenue-growth-increment.md",
        "r668_plan_sha256": root / "docs/superpowers/plans/2026-12-11-r668-revenue-growth-increment.md",
        "r668_drift_binding_test_sha256": root / "backend/tests/test_research_r667b_runner_drift_binding.py",
    }
    if not PREREG_PATH.is_file():
        raise RuntimeError("R668 supporting hash verification requires a frozen preregistration")
    expected = json.loads(PREREG_PATH.read_text(encoding="utf-8"))["input_hashes"]
    actual = {key: sha256(path) for key, path in paths.items()}
    for key, value in actual.items():
        if expected.get(key) != value:
            raise RuntimeError(f"R668 supporting bytes changed after freeze: {key}")
    return actual


def _source_bindings(root: Path) -> dict[str, Any]:
    paths = {
        "r661a_result": root / "data/factor_research/research/r661a_full_library_incremental_screen_result.json",
        "r661a_prereg": root / "data/factor_research/research/r661a_full_library_incremental_screen_preregistration.json",
        "r661a_markdown": root / "data/factor_research/research/r661a_full_library_incremental_screen_result.md",
        "r661a_runner": root / "scripts/research_r661a_full_library_incremental_screen.py",
        "r667c_result": root / "data/factor_research/research/r667c_financial_increment_recovery_result.json",
        "r667c_prereg": root / "data/factor_research/research/r667c_financial_increment_recovery_preregistration.json",
        "r667c_markdown": root / "data/factor_research/research/r667c_financial_increment_recovery_result.md",
        "r667c_runner": root / "scripts/research_r667c_financial_increment_recovery.py",
    }
    expected = {
        "r661a_result": R661A_RESULT_SHA256,
        "r661a_prereg": R661A_PREREGISTRATION_SHA256,
        "r661a_markdown": R661A_MARKDOWN_SHA256,
        "r661a_runner": R661A_RUNNER_SHA256,
        "r667c_result": R667C_RESULT_SHA256,
        "r667c_prereg": R667C_PREREGISTRATION_SHA256,
        "r667c_markdown": R667C_MARKDOWN_SHA256,
        "r667c_runner": R667C_RUNNER_SHA256,
    }
    for key, digest in expected.items():
        actual = sha256(paths[key])
        if actual != digest:
            raise RuntimeError(f"R668 source {key} changed: {actual} != {digest}")
        if not key.endswith("_runner"):
            verify_sidecar(paths[key])
    result = json.loads(paths["r667c_result"].read_text(encoding="utf-8"))
    watch = result["gate_results"]["watch_candidate"]
    factor = result["metrics"]["factors"][FACTOR_ID]
    if (result["conclusion"], watch["factor_id"], watch["direction"], factor["direction"]) != ("watch_only", FACTOR_ID, "low", "low"):
        raise RuntimeError("R668 source is not the frozen R667C watch-only revenue-low evidence")
    return {"paths": {key: str(path.relative_to(root)) for key, path in paths.items()},
            "sha256": {key: sha256(path) for key, path in paths.items()},
            "watch_candidate": watch, "negative_disclosure": {h: factor["horizons"][h]["partial_ic"]["windows"] for h in ("20", "60")}}


def _candidate_binding(root: Path) -> dict[str, Any]:
    path = root / "data/factor_research/research/r661a_full_library_incremental_screen_result.json"
    result = json.loads(path.read_text(encoding="utf-8"))
    factor = result["metrics"]["factors"][FACTOR_ID]
    row = next(row for row in result["metrics"]["factor_table"] if row["factor_id"] == FACTOR_ID)
    if factor["definition_fingerprint"] != CATALOG_DEFINITION_FINGERPRINT or row["selected_direction"] != "low":
        raise RuntimeError("R668 R661A candidate definition/direction changed")
    if factor["pit_status"] != "verified" or factor["future_data_status"] != "clear" or factor["lookahead_blocked"]:
        raise RuntimeError("R668 R661A candidate is not locally PIT/future-data clear")
    return {"factor_id": FACTOR_ID, "direction": "low", "definition_fingerprint": CATALOG_DEFINITION_FINGERPRINT,
            "coverage_full": row["coverage_full"], "train_partial_ic": row["train_partial_ic"],
            "train_partial_nw_t": row["train_partial_nw_t"], "prior_negative": ["P8", "R412", "R422", "R547", "R548"],
            "r667c_watch_only": True, "not_new_alpha": True}


def _materialize_candidate_scores(panel: pl.DataFrame) -> tuple[pl.DataFrame, dict[str, Any]]:
    required = {"date", "symbol", "_core_numerator", "_core_denominator", "_r657_rank_ep_raw", "_r657_rank_cash_quality_residual", "core_score", FACTOR_ID, SCORE_FIELDS[BASE_VARIANT]}
    missing = sorted(required - set(panel.columns))
    if missing:
        raise RuntimeError(f"R668 base panel missing fields: {missing}")
    scored = candidate_rank_frame(panel)
    scored, residual_diagnostics = residualize_candidate_rank(scored)
    numerator, denominator = base._base_terms_expr()
    scored = scored.with_columns(
        numerator.alias(base.BASE_NUMERATOR_FIELD),
        denominator.alias(base.BASE_DENOMINATOR_FIELD),
    )
    base_check = base._composite_score_expr(numerator=numerator, denominator=denominator)
    scored = scored.with_columns(base_check.alias("_r668_base_score_check"))
    difference = scored.select((pl.col("_r668_base_score_check") - pl.col(SCORE_FIELDS[BASE_VARIANT])).abs().max()).item()
    if difference is None or not math.isfinite(float(difference)) or float(difference) > 1e-9:
        raise RuntimeError(f"R668 base score reconstruction mismatch: {difference}")
    expressions = []
    for spec in variant_specs():
        if spec["kind"] == "base":
            expression = base_check
        else:
            rank = RAW_RANK_FIELD if spec["mode"] == "raw" else RESIDUAL_RANK_FIELD
            expression = base._composite_score_expr(numerator=numerator, denominator=denominator, candidate_rank=pl.col(rank), candidate_weight=CANDIDATE_WEIGHT)
        expressions.append(expression.alias(SCORE_FIELDS[spec["variant"]]))
    scored = scored.with_columns(expressions).sort(["date", "symbol"])
    diagnostics = _score_diagnostics(scored)
    diagnostics["candidate_coverage_full"] = {"revenue_growth": {
        key: diagnostics["full_window"][NEW_VARIANTS[0 if key == "raw" else 1]]["candidate_coverage"]
        for key in ("raw", "residual")
    }}
    diagnostics["residual_diagnostics"] = residual_diagnostics
    diagnostics["base_score_reconstruction_max_abs_diff"] = float(difference)
    return scored, diagnostics


def _score_diagnostics(panel: pl.DataFrame) -> dict[str, Any]:
    windows = {**OUTER_WINDOWS, **{fold["id"]: (fold["start"], fold["end"]) for fold in FOLDS}}
    specs = {spec["variant"]: spec for spec in variant_specs()}
    rows: dict[str, dict[str, Any]] = {}
    for variant, spec in specs.items():
        per_window: dict[str, Any] = {}
        for window, (start, end) in windows.items():
            frame = base._window_rows(panel, start, end)
            if frame.height == 0:
                raise RuntimeError(f"R668 score diagnostics empty window: {variant}:{window}")
            base_denominator = frame[base.BASE_DENOMINATOR_FIELD].to_numpy()
            score = frame[SCORE_FIELDS[variant]].to_numpy()
            valid_base = np.isfinite(base_denominator) & (base_denominator > 0.0)
            if variant == BASE_VARIANT:
                available = np.zeros(frame.height, dtype=bool)
            else:
                rank = frame[RAW_RANK_FIELD if spec["mode"] == "raw" else RESIDUAL_RANK_FIELD].to_numpy()
                available = np.isfinite(rank)
            covered = valid_base & available
            effective_count = available.astype(float)
            weight = float(spec["candidate_weight"])
            candidate_weight = np.zeros(frame.height, dtype=float)
            base_weight = np.ones(frame.height, dtype=float)
            candidate_weight[covered] = weight / (base_denominator[covered] + weight)
            base_weight[covered] = base_denominator[covered] / (base_denominator[covered] + weight)
            finite_score = np.isfinite(score)
            per_window[window] = {"rows": int(frame.height), "score_coverage": round(float(finite_score.sum()) / frame.height, 6),
                "candidate_coverage": round(float(available.sum()) / frame.height, 6),
                "mean_effective_candidate_count": round(float(effective_count.mean()), 6),
                "mean_effective_candidate_weight": round(float(candidate_weight.mean()), 6),
                "mean_base_weight": round(float(base_weight.mean()), 6),
                "mean_effective_candidate_count_when_covered": round(float(effective_count[covered].mean()), 6) if covered.any() else None,
                "mean_effective_candidate_weight_when_covered": round(float(candidate_weight[covered].mean()), 6) if covered.any() else None,
                "covered_rows": int(covered.sum())}
        rows[variant] = per_window
    full = base._window_rows(panel, START, CUTOFF)
    return {"windows": rows, "candidate_coverage_full": {"revenue_growth": {mode: round(float(full[field].is_not_null().sum()) / full.height, 6) for mode, field in (("raw", RAW_RANK_FIELD), ("residual", RESIDUAL_RANK_FIELD))}},
            "full_window": {variant: rows[variant]["full"] for variant in VARIANT_ORDER}}


def _load_prepared(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    base_loaded, source = base._load_base_binding(root)
    candidate = _candidate_binding(root)
    sources = _source_bindings(root)
    factor_set = verify_factor_set_v8(root)
    factor_panel, factor_evidence = _r661a()._build_r661_factor_panel(root, cutoff=CUTOFF)
    if FACTOR_ID not in factor_panel.columns:
        raise RuntimeError("R668 local historical panel lacks revenue_yoy_latest")
    panel = base_loaded["panel"].join(factor_panel.select(["date", "symbol", FACTOR_ID]), on=["date", "symbol"], how="left", validate="1:1")
    panel, materialization = _materialize_candidate_scores(panel)
    prepared_by_window, prepared_matrix, score_binding = _extend_prepared(base_loaded, panel)
    raw = float(materialization["candidate_coverage_full"]["revenue_growth"]["raw"])
    residual = float(materialization["candidate_coverage_full"]["revenue_growth"]["residual"])
    if not (0.99 <= raw <= 1.0 and 0.99 <= residual <= 1.0) or abs(raw - candidate["coverage_full"]) > 1e-3:
        raise RuntimeError(f"R668 revenue coverage changed: raw={raw} residual={residual}")
    return {**base_loaded, "root": root, "source_binding": source, "r668_sources": sources,
            "candidate_binding": candidate, "factor_set": factor_set, "factor_panel_evidence": factor_evidence,
            "panel": panel, "materialization": materialization, "score_diagnostics": materialization,
            "candidate_coverage": {"revenue_growth": {"coverage_full": raw, "raw_coverage_full": raw, "residual_coverage_full": residual, "coverage_limited": False}},
            "prepared_by_window": prepared_by_window, "prepared_matrix": prepared_matrix,
            "score_binding": score_binding, "score_fingerprint": canonical_sha256(score_binding)}


def _extend_prepared(loaded: dict[str, Any], panel: pl.DataFrame) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    p5 = loaded["p5"]
    r630 = _r644()._r630()
    prepared_by_window: dict[str, Any] = {}
    prepared_matrix: dict[str, Any] = {}
    score_binding: dict[str, Any] = {}
    fields = tuple(SCORE_FIELDS[variant] for variant in VARIANT_ORDER)
    new_fields = tuple(SCORE_FIELDS[variant] for variant in NEW_VARIANTS)
    for window in ALL_WINDOWS:
        base_prepared = loaded["prepared_by_window"][window]
        prepared = p5._extend_prepared_with_panel(base_prepared, panel, list(new_fields))
        preview = r630._prepared_preview(prepared)
        base_preview = r630._prepared_preview(base_prepared)
        for key in ("symbols", "dates", "rows", "close_sha256", "symbols_sha256", "dates_sha256"):
            if preview.get(key) != base_preview.get(key):
                raise RuntimeError(f"R668 prepared {window} changed {key}")
        if preview["symbols"] != 283:
            raise RuntimeError(f"R668 prepared {window} is not the frozen 283-symbol matrix")
        for field in fields:
            if field not in prepared.market_data.fields:
                raise RuntimeError(f"R668 prepared {window} missing {field}")
        base_field = SCORE_FIELDS[BASE_VARIANT]
        if r630.array_digest(prepared.market_data.fields[base_field]) != r630.array_digest(base_prepared.market_data.fields[base_field]):
            raise RuntimeError(f"R668 prepared {window} baseline score changed")
        prepared_by_window[window] = prepared
        prepared_matrix[window] = preview
        score_binding[window] = {field: r630.array_digest(prepared.market_data.fields[field]) for field in fields}
    return prepared_by_window, prepared_matrix, score_binding


def _typed_config_checks(*args: Any, **kwargs: Any) -> dict[str, Any]:
    checks = base._typed_config_checks(*args, **kwargs)
    config = args[0] if args else kwargs.get("config")
    checks["typed_config_hs300_false"] = getattr(config, "hs300", None) is False
    if not all(checks.values()):
        raise RuntimeError(f"R668 typed config gate failed: {[key for key, value in checks.items() if not value]}")
    return checks


def _r578() -> Any:
    return base._r578()


def _r644() -> Any:
    return base._r644()


def _replay_base(binding: dict[str, Any]) -> dict[str, dict[str, Any]]:
    source_runs = {
        f"{BASE_VARIANT}|{key.split('|', 1)[1]}": value
        for key, value in binding["source_binding"]["public_runs"].items()
        if key.startswith("p10_c3|")
    }
    if len(source_runs) != 12:
        raise RuntimeError("R668 p10_c3 source record count changed")
    service = binding["service"]
    p5 = binding["p5"]
    r630 = _r644()._r630()
    hs300 = _r644()._r554()._load_hs300_returns(service)
    equal_weight = _r644()._r554()._load_equal_weight_returns(binding["candidate_panel"])
    replayed = {}
    for key, source in source_runs.items():
        window = str(source["window"])
        cost = str(source["cost"])
        if window in {fold["id"] for fold in FOLDS}:
            fold = next(item for item in FOLDS if item["id"] == window)
            start, end = fold["start"], fold["end"]
        else:
            start, end = OUTER_WINDOWS[window]
        label = f"r668_nonevidence_replay_base_{window}_{cost}"
        prepared = binding["prepared_by_window"][window]
        config = _r659a()._build_replay_config(binding, prepared, start=start, end=end, cost=cost,
                                                max_positions=BASE_MAX_POSITIONS, industry_cap=BASE_INDUSTRY_CAP)
        config.hs300 = False
        typed_checks = _typed_config_checks(config, prepared=prepared, service=service,
                                            score_field=SCORE_FIELDS[BASE_VARIANT], start=start, end=end, cost=cost,
                                            max_positions=BASE_MAX_POSITIONS, industry_cap=BASE_INDUSTRY_CAP, label=label)
        result = service.run(config, prepared=prepared, result_policy=BacktestResultPolicy(include_monte_carlo=False))
        if result.error:
            raise RuntimeError(f"R668 replay error: {key}: {result.error}")
        trades = [trade if isinstance(trade, dict) else service._trade_to_dict(trade) for trade in result.trades]
        stats = p5._select_stats(result.stats)
        run = {"label": label, "phase": source["phase"], "variant": BASE_VARIANT, "window": window, "cost": cost,
               "start": str(start), "end": str(end), "curve": list(result.equity_curve), "stats": stats, "trades": trades,
               "trade_count": len(trades), "run_id": source["run_id"], "manifest_path": source["manifest_path"],
               "manifest_sha256": source["manifest_sha256"], "formal_evidence": source["formal_evidence"],
               "typed_config_checks": typed_checks, "source": "published_R659A_base_deterministic_replay"}
        metrics = r630._run_metrics(run, hs300, equal_weight)
        expected_curve = source["metrics"]["comparison"]["curve_sha256"]
        actual_curve = metrics["comparison"]["curve_sha256"]
        checks = {"prepared_signature_match": bool(typed_checks["prepared_signature"]),
                  "curve_sha_match": actual_curve == expected_curve,
                  "stats_match": stats == source["stats"],
                  "trade_count_match": len(trades) == int(source["trade_count"])}
        if not all(checks.values()):
            raise RuntimeError(f"R668 replay mismatch: {key}: {checks}")
        run["metrics"] = metrics
        run["replay_checks"] = {**checks, "expected_curve_sha256": expected_curve, "actual_curve_sha256": actual_curve}
        replayed[f"{BASE_VARIANT}|{window}|{cost}"] = run
    if len(replayed) != 12:
        raise RuntimeError("R668 base replay count changed")
    return replayed


def _r651() -> Any:
    return base._r651()


def _r658() -> Any:
    return base._r658()


def standard_validation_declaration() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "suite_version": "v1",
        "gbm": {
            "required": False,
            "status": "not_applicable",
            "reason": "R668 is a fixed historical diagnostic_simulation, not project_formal or synthetic_market_stress; GBM is not applicable.",
        },
        "parameter_mc": {
            "required": False,
            "status": "fixed_frozen",
            "reason": "R668 has exactly two fixed alternatives; train-only risk-return selection and deterministic equity-curve bootstrap are disclosed.",
        },
    }


def _scientific_design() -> dict[str, Any]:
    return {
        "research_id": RESEARCH_ID,
        "question": "固定 K7 基线上，营收增长 low 的 5% raw/core-residual 两个备择能否在成本后提供风险补偿？",
        "hypothesis": "R667C train watch 只允许一次固定小权重诊断；validation/recent 负值保留，不回选方向。",
        "universe_policy": "fixed_current_constituents",
        "historical_pit_claim": False,
        "survivorship_bias": "acknowledged",
        "candidate": _candidate_binding(ROOT),
        "excluded_same_axis_variants": ["management_expense_ratio_ttm_low", "net_profit_yoy_latest", "dividend_yield_latest", "raw_blend", "weight_grid", "horizon_grid", "state_gate"],
        "variants": list(variant_specs()),
        "score": {"directional_rank": "R635/R652A (rank_average-1)/(n-1), low=1-high, n>=30", "null_policy": "skip numerator and denominator; no zero fill", "source_zero": "preserve", "residual": "daily OLS raw rank ~ intercept + core_score/100, then high percentile rank", "candidate_weight": CANDIDATE_WEIGHT, "baseline_score_field": SCORE_FIELDS[BASE_VARIANT], "score_fields": SCORE_FIELDS},
        "run_budget": run_plan()["counts"],
        "selection_protocol": selection_protocol(),
        "selection_protocol_sha256": canonical_sha256(selection_protocol()),
        "windows": {**{name: {"start": str(start), "end": str(end)} for name, (start, end) in OUTER_WINDOWS.items()}, **{fold["id"]: {"start": str(fold["start"]), "end": str(fold["end"])} for fold in FOLDS}},
        "execution": FROZEN_EXECUTION,
        "validation_policy": {"winner_source": "train_f1_f2_f3_2x_only", "no_winner": "not_run_as_confirmation_grid_disclosure_only", "validation": "confirmation_only_no_reselection", "recent": "disclosure_only", "selected_validation_floor": -0.02, "selected_minus_base_floor": -0.01},
        "standard_validation": standard_validation_declaration(),
        "risk_profile": ["annualized_return", "annualized_excess", "cumulative_excess", "sharpe", "excess_sharpe", "sortino", "calmar", "max_drawdown", "tracking_error", "avg_win_loss_ratio", "profit_factor", "win_rate", "upside_capture", "downside_capture", "2x", "3x", "5x"],
        "broad_vetoes_forbidden": ["monthly_profit", "single_window_mdd", "bootstrap", "concentration"],
        "data_policy": {"cutoff": str(CUTOFF), "local_only": True, "network": False, "schedule": False, "hs300_dynamic_filter": False, "fixed_symbols": 283},
    }


def dry_diagnostic() -> dict[str, Any]:
    return {"research_id": RESEARCH_ID, "research_type": RESEARCH_TYPE, "status": "design_only_no_portfolio_returns",
            "design": _scientific_design(), "counts": run_plan()["counts"], "output_policy": output_policy()}


def binding_summary(root: Path | None = None) -> dict[str, Any]:
    loaded = _load_prepared(root or ROOT)
    return {"research_id": RESEARCH_ID, "research_type": RESEARCH_TYPE, "status": "binding_only_no_portfolio_returns",
            "counts": run_plan()["counts"], "candidate": loaded["candidate_binding"],
            "factor_set": {key: loaded["factor_set"][key] for key in ("file_sha256", "content_sha256", "version", "parent_version", "watch_head_version", "active_version")},
            "candidate_coverage": loaded["candidate_coverage"], "score_fingerprint": loaded["score_fingerprint"],
            "prepared_matrix": loaded["prepared_matrix"], "score_binding": loaded["score_binding"],
            "base_score_reconstruction_max_abs_diff": loaded["score_diagnostics"]["base_score_reconstruction_max_abs_diff"],
            "output_policy": output_policy()}


def _merge_bound_input_hashes(r659a_hashes: dict[str, Any], r661a_hashes: dict[str, Any]) -> tuple[dict[str, str], dict[str, Any]]:
    return base._merge_bound_input_hashes(r659a_hashes, r661a_hashes)


def _preregistration_payload(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    loaded = _load_prepared(root)
    source = loaded["source_binding"]
    design = _scientific_design()
    hashes, comparison = _merge_bound_input_hashes(source["input_hashes"], _r661a()._input_hashes(root))
    verify_current_runtime_code(source["runtime_code_binding"])
    hashes.update({
        "r661a_result_sha256": R661A_RESULT_SHA256,
        "r667c_result_sha256": R667C_RESULT_SHA256,
        "r667c_preregistration_sha256": R667C_PREREGISTRATION_SHA256,
        "r667c_runner_sha256": R667C_RUNNER_SHA256,
        "r668_factor_set_v8_sha256": V8_FILE_SHA256,
        "r668_score_binding_sha256": loaded["score_fingerprint"],
        "r668_score_diagnostics_sha256": canonical_sha256(loaded["score_diagnostics"]),
        "r668_run_plan_sha256": canonical_sha256(run_plan()),
        "r668_selection_protocol_sha256": canonical_sha256(selection_protocol()),
        "r668_scoring_helper_sha256": sha256(ROOT / "scripts/research_r668_scoring.py"),
        "r668_tests_sha256": sha256(ROOT / "backend/tests/test_research_r668_revenue_growth_increment.py"),
        "r668_scoring_tests_sha256": sha256(ROOT / "backend/tests/test_research_r668_scoring.py"),
        "r668_spec_sha256": sha256(ROOT / "docs/superpowers/specs/2026-12-11-r668-revenue-growth-increment.md"),
        "r668_plan_sha256": sha256(ROOT / "docs/superpowers/plans/2026-12-11-r668-revenue-growth-increment.md"),
        "r668_drift_binding_test_sha256": sha256(ROOT / "backend/tests/test_research_r667b_runner_drift_binding.py"),
        "r668_scientific_design_sha256": canonical_sha256(design),
    })
    sections = preregistration_selection_sections()
    snapshot = copy.deepcopy(source["snapshot_binding"])
    snapshot["kline_daily_enriched_windows"] = {window: dict(value) for window, value in snapshot["kline_daily_enriched_windows"].items()}
    sample_windows = {window: {"start": spec["start"], "end": spec["end"], "load_start": loaded["prepared_matrix"][window]["start"], "load_end": loaded["prepared_matrix"][window]["end"], "sessions": loaded["prepared_matrix"][window]["dates"]} for window, spec in design["windows"].items()}
    gates = {**source["source_payloads"]["r657a"].get("gates", {}), **sections["gates"],
             "formal_chain": {"new_runs": 24, "base_replays": 12, "entrypoint": "StrategyBacktestService.run_with_evidence", "guard": "require_formal_evidence", "manifest_sha256_required": True, "run_id_required": True, "typed_config_required": True, "base_replay_checks_nonempty": True},
             "selection_scope": "train_only", "validation_used_for_selection": False, "recent_used_for_selection": False}
    gates["known_limits"] = known_limits()
    return ResearchPreregistration.model_validate({
        "schema_version": 1, "research_id": RESEARCH_ID, "research_type": RESEARCH_TYPE,
        "question": design["question"], "hypothesis": design["hypothesis"], "study_scope": "research_only",
        "runner": RUNNER, "runner_sha256": sha256(Path(__file__).resolve()),
        "data_source": "project_local_fixed_283_R661A_R657A_R659A_cutoff_2026_11_05_no_network",
        "input_hashes": hashes,
        "parameters": {**design, **sections["parameters"], "portfolio_binding_required": True, "known_limits": known_limits(),
                       "prepared_matrix_binding": {"windows": loaded["prepared_matrix"], "score_binding": loaded["score_binding"]},
                       "bound_research_helpers": {
                           "scripts/research_r668_scoring.py": {
                               "owner_research_id": RESEARCH_ID,
                               "role": "fixed scoring and train-only selection helper; no independent portfolio evidence",
                               "sha256": sha256(ROOT / "scripts/research_r668_scoring.py"),
                           },
                       },
                       "runtime_code_binding": source["runtime_code_binding"], "snapshot_binding": snapshot,
                       "current_runtime_verified": True,
                       "universe": source["universe"], "input_hash_comparison": comparison,
                       "source_hashes": loaded["r668_sources"], "candidate_coverage": loaded["candidate_coverage"],
                       "score_diagnostics": loaded["score_diagnostics"], "output_policy": output_policy()},
        "sample": {"coverage": source["universe"]["coverage_window"], "windows": sample_windows, "pit_end": str(CUTOFF), "universe_policy": "fixed_current_constituents", "historical_pit_claim": False, "survivorship_bias": "acknowledged", "symbols": 283, "hs300": False},
        "execution": {"matching": "open_t+1", "cost_multiplier": 2, "cost_stress_multiplier": 3, "cost_warning_multiplier": 5, "leverage": "none", "max_exposure_pct": 1.0},
        "gates": gates,
        "falsification_checks": ["exactly two fixed 0.05 alternatives and 24 new formal runs plus 12 base replays", "fixed 283 prepared matrices with hs300=False; no current-member reselection", "all new evidence saved/lookahead/execution-timing passed and manifest hashes verified", "selection protocol identical in parameters/gates/result and train-only", "no winner means validation not_run_as_confirmation despite diagnostic grid", "null/non-finite candidate values never zero-filled; source zero retained", "no network, schedule, orders, paper targets or active version"],
        "output_policy": output_policy(), "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }).model_dump(mode="json")


def _verify_binding(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    if root != ROOT:
        raise ValueError("R668 frozen study must run against the repository root")
    digest = verify_sidecar(PREREG_PATH)
    frozen = ResearchPreregistration.model_validate_json(PREREG_PATH.read_bytes())
    if frozen.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R668 runner changed after preregistration")
    verify_r668_supporting_hashes(root)
    expected = ResearchPreregistration.model_validate(_preregistration_payload(ROOT))
    for field in ("input_hashes", "parameters", "sample", "execution", "gates", "falsification_checks"):
        if frozen.model_dump(mode="json")[field] != expected.model_dump(mode="json")[field]:
            raise RuntimeError(f"R668 frozen {field} changed")
    return {"preregistration": frozen, "preregistration_sha256": digest}


def verify_current_runtime_code(expected: Mapping[str, Any]) -> dict[str, Any]:
    observed_raw = runtime_version()
    observed_files = dict(observed_raw.get("code_files") or {})
    required = ("backtest/engine.py", "backtest/strategy.py", "backtest/matrix.py", "strategy/engine.py", "strategy/scoring.py")
    if set(observed_files) != set(expected["files"]):
        raise RuntimeError("R668 current runtime file inventory differs from frozen binding")
    if observed_raw.get("code_sha256") != expected["code_sha256"] or observed_files != expected["files"]:
        raise RuntimeError("R668 current runtime code differs from the frozen binding")
    return {"code_sha256": observed_raw["code_sha256"], "files": observed_files, "required_files": list(required), "exact_match": True}


def freeze_preregistration() -> Path:
    payload = _preregistration_payload()
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    base._write_immutable(PREREG_PATH, raw)
    return PREREG_PATH


def preflight(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    binding = _verify_binding(root)
    loaded = _load_prepared(root)
    runtime_code = verify_current_runtime_code(loaded["source_binding"]["runtime_code_binding"])
    checks = {"counts_24_12": run_plan()["counts"]["new"] == 24 and run_plan()["counts"]["reuse"] == 12,
              "base_score_exact": loaded["score_diagnostics"]["base_score_reconstruction_max_abs_diff"] <= 1e-9,
              "v8_watch_only": loaded["factor_set"]["active_version"] is None,
              "fixed_283_hs300_false": all(row["symbols"] == 283 for row in loaded["prepared_matrix"].values()),
              "sample_and_replay_not_delegated_to_r664": sample_only.__module__ == __name__ and replay_reused_curves.__module__ == __name__,
              "run_window_hs300_false": _run_window.__module__ == __name__,
              "selection_protocol_canonical": preregistration_selection_sections()["parameters"] == preregistration_selection_sections()["gates"],
              "coverage_full": loaded["candidate_coverage"]["revenue_growth"]["raw_coverage_full"] == 1.0,
              "no_active": output_policy()["active_version"] is None}
    checks["current_runtime_code_exact"] = runtime_code["exact_match"]
    if not all(checks.values()):
        raise RuntimeError(f"R668 preflight failed: {[key for key, value in checks.items() if not value]}")
    return {"research_id": RESEARCH_ID, "status": "pass", "preregistration_sha256": binding["preregistration_sha256"], "checks": checks, "counts": run_plan()["counts"], "score_fingerprint": loaded["score_fingerprint"]}


def _run_window(*, runtime: Any, service: Any, prepared: Any, score_field: str, start: date, end: date, cost_label: str, label: str) -> dict[str, Any]:
    if score_field not in set(SCORE_FIELDS.values()):
        raise ValueError("R668 score field outside frozen set")
    r533 = _r578()._load_module("research_r533_core_formal_portfolio")
    p5 = runtime["p5"]
    config = r533.build_formal_config(p5, prepared, start=start, end=end, max_positions=BASE_MAX_POSITIONS, max_hold_days=60, cost_label=cost_label, score_field=score_field)
    config.overrides = {**(config.overrides or {}), "stop_loss": -0.12, "trailing_stop": None}
    config.params = {**(config.params or {}), "industry_by_symbol": runtime["industries"], "max_industry_positions": BASE_INDUSTRY_CAP}
    config.max_exposure_pct = 1.0
    config.position_sizing = "equal"
    config.position_policy = None
    config.position_policy_params = None
    config.hs300 = False
    if prepared.signature != service._matrix_prepare_signature(config):
        raise RuntimeError(f"R668:{label}: prepared signature mismatch")
    result = service.run_with_evidence(config, prepared=prepared)
    if result.error:
        raise RuntimeError(f"R668:{label}: {result.error}")
    evidence = require_formal_evidence(result, label=f"R668:{label}")
    formal = evidence["formal_status"]
    if not _RUN_ID_RE.fullmatch(str(formal.get("run_id") or "")) or not _SHA_RE.fullmatch(str(formal.get("manifest_sha256") or "")):
        raise RuntimeError(f"R668:{label}: formal run identity is invalid")
    trades = [trade if isinstance(trade, dict) else service._trade_to_dict(trade) for trade in result.trades]
    return {"label": label, "start": str(start), "end": str(end), "cost": cost_label,
            "stats": p5._select_stats(result.stats), "trade_count": len(trades), "curve": list(result.equity_curve),
            "trades": trades, "prepared_signature_match": True,
            "formal_evidence": {key: formal.get(key) for key in ("schema_version", "run_id", "persistence", "lookahead", "execution_timing", "manifest_path", "manifest_sha256")}}


def replay_reused_curves(binding: dict[str, Any]) -> dict[str, dict[str, Any]]:
    replayed = _replay_base(binding)
    if set(replayed) != {f"{BASE_VARIANT}|{row['window']}|{row['cost']}" for row in run_plan()["reuse_runs"]}:
        raise RuntimeError("R668 base replay grid differs from the frozen twelve-run plan")
    for run in replayed.values():
        if not all_base_replays_exact({"replay": run}):
            raise RuntimeError("R668 base replay checks are missing or inexact")
    return replayed


def sample_only(root: Path | None = None, observed_manifests: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    binding = _load_prepared(root or ROOT)
    sample_key = "p10_c3|validation|2x"
    source = binding["source_binding"]["public_runs"].get(sample_key)
    if not isinstance(source, dict):
        raise RuntimeError("R668 baseline sample source is unavailable")
    start, end = OUTER_WINDOWS["validation"]
    service = binding["service"]
    prepared = binding["prepared_by_window"]["validation"]
    config = _r659a()._build_replay_config(
        binding,
        prepared,
        start=start,
        end=end,
        cost="2x",
        max_positions=BASE_MAX_POSITIONS,
        industry_cap=BASE_INDUSTRY_CAP,
    )
    config.hs300 = False
    typed_checks = _typed_config_checks(
        config,
        prepared=prepared,
        service=service,
        score_field=SCORE_FIELDS[BASE_VARIANT],
        start=start,
        end=end,
        cost="2x",
        max_positions=BASE_MAX_POSITIONS,
        industry_cap=BASE_INDUSTRY_CAP,
        label="r668_base_sample",
    )
    result = service.run(
        config,
        prepared=prepared,
        result_policy=BacktestResultPolicy(include_monte_carlo=False),
    )
    if result.error:
        raise RuntimeError(f"R668 baseline sample error: {result.error}")
    trades = [
        trade if isinstance(trade, dict) else service._trade_to_dict(trade)
        for trade in result.trades
    ]
    stats = binding["p5"]._select_stats(result.stats)
    replay = {
        "variant": BASE_VARIANT,
        "window": "validation",
        "cost": "2x",
        "start": str(start),
        "end": str(end),
        "curve": list(result.equity_curve),
        "trades": trades,
        "stats": stats,
    }
    hs300 = _r644()._r554()._load_hs300_returns(service)
    equal_weight = _r644()._r554()._load_equal_weight_returns(binding["candidate_panel"])
    metrics = _r644()._r630()._run_metrics(replay, hs300, equal_weight)
    if observed_manifests is not None:
        observed_manifests.append({
            "kind": "base_sample_source",
            "phase": source["phase"],
            "variant": BASE_VARIANT,
            "window": "validation",
            "cost": "2x",
            "run_id": source["run_id"],
            "manifest_path": source["manifest_path"],
            "manifest_sha256": source["manifest_sha256"],
        })
    payload = base._validate_base_sample_result(
        source=source,
        metrics=metrics,
        stats=stats,
        trade_count=len(trades),
        typed_config_checks=typed_checks,
    )
    return {
        **payload,
        "research_id": RESEARCH_ID,
        "sample_key": sample_key,
        "start": str(start),
        "end": str(end),
        "source_run_id": source["run_id"],
        "source_manifest_path": source["manifest_path"],
        "source_manifest_sha256": source["manifest_sha256"],
        "evidence_source": "published_R659A_base_non_evidence_replay",
    }


def sample_candidate_only(root: Path | None = None, *, variant: str = NEW_VARIANTS[0], window: str = "validation", cost: str = "2x") -> dict[str, Any]:
    if variant not in NEW_VARIANTS or window not in OUTER_WINDOWS:
        raise ValueError("R668 sample outside frozen variants/windows")
    binding = _load_prepared(root or ROOT)
    spec = next(row for row in variant_specs() if row["variant"] == variant)
    start, end = OUTER_WINDOWS[window]
    prepared = binding["prepared_by_window"][window]
    config = base._build_candidate_replay_config(binding, prepared, score_field=spec["score_field"], start=start, end=end, cost=cost, max_positions=BASE_MAX_POSITIONS, industry_cap=BASE_INDUSTRY_CAP)
    config.hs300 = False
    checks = _typed_config_checks(config, prepared=prepared, service=binding["service"], score_field=spec["score_field"], start=start, end=end, cost=cost, max_positions=BASE_MAX_POSITIONS, industry_cap=BASE_INDUSTRY_CAP, label=f"R668_sample:{variant}:{window}:{cost}")
    result = binding["service"].run(config, prepared=prepared, result_policy=BacktestResultPolicy(include_monte_carlo=False))
    if result.error:
        raise RuntimeError(f"R668 candidate sample failed: {result.error}")
    if not checks or not all(checks.values()):
        raise RuntimeError(f"R668 candidate sample typed config failed: {checks}")
    return {"status": "pass", "variant": variant, "window": window, "cost": cost, "typed_config_checks": checks,
            "prepared_signature_match": checks["prepared_signature"], "trade_count": len(result.trades),
            "formal_evidence_saved": False, "manifest_created": False, "result_published": False}


def run_new_formal_runs(binding: dict[str, Any], *, observed_manifests: list[dict[str, Any]] | None = None) -> dict[str, dict[str, Any]]:
    service = binding["service"]
    hs300 = _r644()._r554()._load_hs300_returns(service)
    equal_weight = _r644()._r554()._load_equal_weight_returns(binding["candidate_panel"])
    specs = {row["variant"]: row for row in variant_specs()}
    runs: dict[str, dict[str, Any]] = {}
    for row in run_plan()["new_runs"]:
        spec = specs[row["variant"]]
        if row["phase"] == "train_fold":
            fold = next(fold for fold in FOLDS if fold["id"] == row["window"])
            start, end = fold["start"], fold["end"]
        else:
            start, end = OUTER_WINDOWS[row["window"]]
        label = f"r668_{row['variant']}_{row['window']}_{row['cost']}"
        print(f"R668: running {label}", flush=True)
        run = _run_window(runtime=binding["runtime_fixed"], service=service, prepared=binding["prepared_by_window"][row["window"]], score_field=spec["score_field"], start=start, end=end, cost_label=row["cost"], label=label)
        runs[f"{row['variant']}|{row['window']}|{row['cost']}"] = _record_formal_run(binding, run, phase=row["phase"], spec=spec, window=row["window"], cost=row["cost"], hs300=hs300, equal_weight=equal_weight, observed_manifests=observed_manifests)
    if len(runs) != 24:
        raise RuntimeError("R668 new formal run count changed")
    return runs


def _aggregate_fold_point(variant: str, all_runs: dict[str, dict[str, Any]]) -> dict[str, Any]:
    if variant not in NEW_VARIANTS:
        raise ValueError(f"R668 selection variant outside frozen candidates: {variant}")
    spec = next(row for row in variant_specs() if row["variant"] == variant)
    fold_rows: dict[str, dict[str, Any]] = {}
    fold_delta_excess: dict[str, float] = {}
    fold_delta_total_return: dict[str, float] = {}
    fold_incremental_sharpe: dict[str, float | None] = {}
    for fold in FOLDS:
        run = all_runs[f"{variant}|{fold['id']}|2x"]
        base_run = all_runs[f"{BASE_VARIANT}|{fold['id']}|2x"]
        delta_excess = float(run["metrics"]["excess_hs300_annual"]) - float(base_run["metrics"]["excess_hs300_annual"])
        delta_total = float(run["stats"]["total_return"]) - float(base_run["stats"]["total_return"])
        incremental_sharpe = base._incremental_sharpe(base._aligned_daily_return_difference(run, base_run))
        fold_delta_excess[fold["id"]] = round(delta_excess, 10)
        fold_delta_total_return[fold["id"]] = round(delta_total, 10)
        fold_incremental_sharpe[fold["id"]] = round(incremental_sharpe, 10) if incremental_sharpe is not None else None
        fold_rows[fold["id"]] = {
            "label": fold["id"].upper(),
            "start": str(fold["start"]),
            "end": str(fold["end"]),
            "run_id": run["run_id"],
            "manifest_path": run["manifest_path"],
            "manifest_sha256": run["manifest_sha256"],
            "base_run_id": base_run["run_id"],
            "base_manifest_sha256": base_run["manifest_sha256"],
            "candidate_stats": run["stats"],
            "base_stats": base_run["stats"],
            "candidate_metrics": run["metrics"],
            "base_metrics": base_run["metrics"],
            "delta_excess_hs300_annual": round(delta_excess, 10),
            "delta_total_return": round(delta_total, 10),
            "incremental_sharpe": round(incremental_sharpe, 10) if incremental_sharpe is not None else None,
            "candidate_trade_count": int(run["trade_count"]),
            "base_trade_count": int(base_run["trade_count"]),
        }
    sharpes = list(fold_incremental_sharpe.values())
    compounded_candidate = math.prod(1.0 + float(fold_rows[fold["id"]]["candidate_stats"]["total_return"]) for fold in FOLDS) - 1.0
    compounded_base = math.prod(1.0 + float(fold_rows[fold["id"]]["base_stats"]["total_return"]) for fold in FOLDS) - 1.0
    return {
        "parameter": variant,
        "variant": variant,
        "slot": spec["source"],
        "label": variant,
        "order": VARIANT_ORDER.index(variant),
        "params": {"variant": variant, "max_positions": BASE_MAX_POSITIONS, "industry_cap": BASE_INDUSTRY_CAP,
                   "candidate_key": spec["candidate_key"], "mode": spec["mode"], "candidate_weight": spec["candidate_weight"]},
        "base_variant": BASE_VARIANT,
        "fold_incremental_excess_annual": fold_delta_excess,
        "fold_incremental_total_return": fold_delta_total_return,
        "fold_incremental_sharpe": fold_incremental_sharpe,
        "min_incremental_sharpe": min(float(value) for value in sharpes) if all(value is not None for value in sharpes) else None,
        "mean_incremental_sharpe": sum(float(value) for value in sharpes) / len(sharpes) if all(value is not None for value in sharpes) else None,
        "total_incremental_return": round(sum(fold_delta_total_return.values()), 10),
        "compounded_incremental_return": round(compounded_candidate - compounded_base, 10),
        "worst_fold_max_drawdown": min(float(fold_rows[fold["id"]]["candidate_stats"]["max_drawdown"]) for fold in FOLDS),
        "trade_count": sum(int(fold_rows[fold["id"]]["candidate_trade_count"]) for fold in FOLDS),
        "base_trade_count": sum(int(fold_rows[fold["id"]]["base_trade_count"]) for fold in FOLDS),
        "fold_rows": fold_rows,
        "mean_incremental_excess_annual": round(sum(fold_delta_excess.values()) / len(FOLDS), 10),
    }


def _manifest_execution_gate(manifest: dict[str, Any], *, variant: str, window: str, cost: str, label: str) -> dict[str, Any]:
    spec = next(row for row in variant_specs() if row["variant"] == variant)
    if cost not in _COST_PROFILES:
        raise ValueError(f"R668 unknown cost label: {cost}")
    window_spec = ALL_WINDOWS[window]
    config = manifest.get("config") or {}
    params = config.get("params") or {}
    overrides = config.get("overrides") or {}
    directions = params.get("directions") or {}
    checks = {
        "window_start": config.get("start") == str(window_spec["start"]),
        "window_end": config.get("end") == str(window_spec["end"]),
        "max_positions": config.get("max_positions") == BASE_MAX_POSITIONS,
        "industry_cap": params.get("max_industry_positions") == BASE_INDUSTRY_CAP,
        "top_rank": params.get("top_rank") == 20,
        "max_hold_days": overrides.get("max_hold_days") == 60,
        "stop_loss": base._float_matches(overrides.get("stop_loss"), -0.12),
        "trailing_stop_none": overrides.get("trailing_stop") is None,
        "matching_open_t1": config.get("matching") == "open_t+1" and config.get("entry_fill") == "open_t+1" and config.get("exit_fill") == "open_t+1",
        "max_exposure_1": base._float_matches(config.get("max_exposure_pct"), 1.0),
        "hs300_false": config.get("hs300") is False,
        "equal_sizing": config.get("position_sizing") == "equal" and config.get("position_policy") is None and config.get("position_policy_params") is None,
        "score_direction_high": directions.get(spec["score_field"]) == "high",
        "score_weight_one": params.get("scoring") == {spec["score_field"]: 1.0},
        **{field: base._float_matches(config.get(field), expected) for field, expected in _COST_PROFILES[cost].items()},
    }
    if not all(checks.values()):
        raise RuntimeError(f"R668:{label}: execution manifest gate failed: {checks}")
    return checks


def _record_formal_run(binding: dict[str, Any], run: dict[str, Any], *, phase: str, spec: dict[str, Any], window: str, cost: str,
                       hs300: dict[str, float], equal_weight: dict[str, float], observed_manifests: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    formal = run.get("formal_evidence") or {}
    if any(formal.get(key) != expected for key, expected in (("persistence", "saved"), ("lookahead", "passed"), ("execution_timing", "passed"))):
        raise RuntimeError(f"R668:{spec['variant']}:{window}:{cost}: formal evidence status invalid")
    manifest_path = str(formal.get("manifest_path") or "")
    manifest_file = binding["root"] / "data" / manifest_path
    if not manifest_path.startswith("backtest_runs/") or not manifest_file.is_file():
        raise RuntimeError(f"R668:{spec['variant']}:{window}:{cost}: manifest missing")
    manifest_sha = sha256(manifest_file)
    if manifest_sha != formal.get("manifest_sha256"):
        raise RuntimeError(f"R668:{spec['variant']}:{window}:{cost}: manifest hash invalid")
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    if manifest.get("run_id") != formal.get("run_id"):
        raise RuntimeError(f"R668:{spec['variant']}:{window}:{cost}: run id mismatch")
    if observed_manifests is not None:
        observed_manifests.append({"kind": "new_formal", "phase": phase, "variant": spec["variant"], "window": window, "cost": cost,
                                   "run_id": formal["run_id"], "manifest_path": manifest_path, "manifest_sha256": manifest_sha})
    if ((manifest.get("persistence") or {}).get("status") != "saved"
            or (manifest.get("lookahead") or {}).get("status") != "passed"
            or (manifest.get("execution_timing") or {}).get("status") != "passed"):
        raise RuntimeError(f"R668:{spec['variant']}:{window}:{cost}: manifest formal status invalid")
    execution_checks = _manifest_execution_gate(manifest, variant=str(spec["variant"]), window=window, cost=cost, label=f"{spec['variant']}:{window}:{cost}")
    run.update({"phase": phase, "variant": spec["variant"], "window": window, "cost": cost,
                "max_positions": BASE_MAX_POSITIONS, "industry_cap": BASE_INDUSTRY_CAP,
                "run_id": formal["run_id"], "manifest_path": manifest_path, "manifest_sha256": manifest_sha,
                "execution_checks": execution_checks})
    run["metrics"] = _r644()._r630()._run_metrics(run, hs300, equal_weight)
    return run


def _train_only_selection(points: list[dict[str, Any]]) -> dict[str, Any]:
    selection = select_incremental_risk_return(points)
    selection["base_variant"] = BASE_VARIANT
    selection["selection_protocol_sha256"] = canonical_sha256(selection_protocol())
    return selection


def selection_gate(selection: dict[str, Any]) -> dict[str, Any]:
    return {"selection_protocol_sha256": canonical_sha256(selection_protocol()),
            "risk_return_pareto_frontier": selection["risk_return_pareto_frontier"],
            "selected_variant": selection["selected_variant"], "base_replay_checks_nonempty": True,
            "selection_uses_validation": False, "selection_uses_recent": False}


def selection_details(selection: dict[str, Any], all_runs: dict[str, dict[str, Any]]) -> dict[str, Any]:
    return {"policy": selection_protocol(), "policy_sha256": canonical_sha256(selection_protocol()),
            "fold_incremental_sharpe": {variant: _aggregate_fold_point(variant, all_runs)["fold_incremental_sharpe"] for variant in NEW_VARIANTS},
            "selected_variant": selection["selected_variant"], "validation_used_for_selection": False}


def performance_analysis(all_runs: dict[str, dict[str, Any]], hs300: dict[str, float], industries: dict[str, str]) -> dict[str, Any]:
    profiles: dict[str, dict[str, dict[str, dict[str, Any]]]] = {}
    fold_profiles: dict[str, dict[str, dict[str, Any]]] = {}
    for variant in VARIANT_ORDER:
        profiles[variant] = {
            window: {
                cost: base.risk_profile(all_runs[f"{variant}|{window}|{cost}"], hs300=hs300, industries=industries, start=start, end=end)
                for cost in _OUTER_COSTS[window]
            }
            for window, (start, end) in OUTER_WINDOWS.items()
        }
        fold_profiles[variant] = {
            fold["id"]: {"2x": base.risk_profile(all_runs[f"{variant}|{fold['id']}|2x"], hs300=hs300, industries=industries, start=fold["start"], end=fold["end"])}
            for fold in FOLDS
        }
    relative_to_base = {
        variant: {
            window: {
                cost: _r651()._relative_to_baseline(profiles[variant][window][cost], profiles[BASE_VARIANT][window][cost])
                for cost in _OUTER_COSTS[window]
            }
            for window in OUTER_WINDOWS
        }
        for variant in NEW_VARIANTS
    }
    ranking = []
    for order, variant in enumerate(VARIANT_ORDER):
        profile = profiles[variant]["full"]["2x"]
        ranking.append({
            "variant": variant,
            "rank": None,
            "annualized_return": profile["annualized_return"],
            "annualized_excess": profile["annualized_excess"],
            "sharpe": profile["sharpe"],
            "excess_sharpe": profile["excess_sharpe"],
            "sortino": profile["sortino"],
            "calmar": profile["calmar"],
            "max_drawdown": profile["max_drawdown"],
            "symbol_top1": profile["concentration"]["symbol"]["top1_share"],
            "symbol_top5": profile["concentration"]["symbol"]["top5_share"],
            "symbol_hhi": profile["concentration"]["symbol"]["hhi"],
            "industry_top1": profile["concentration"]["industry"]["top1_share"],
            "industry_hhi": profile["concentration"]["industry"]["hhi"],
            "grid_order": order,
        })
    ranking.sort(key=lambda row: (
        -float(row["annualized_excess"] if row["annualized_excess"] is not None else -math.inf),
        -float(row["excess_sharpe"] if row["excess_sharpe"] is not None else -math.inf),
        -float(row["calmar"] if row["calmar"] is not None else -math.inf),
        int(row["grid_order"]),
    ))
    for rank, row in enumerate(ranking, start=1):
        row["rank"] = rank
    cost_stress = {}
    for variant in VARIANT_ORDER:
        full = profiles[variant]["full"]
        cost_stress[variant] = {
            cost: {
                "annualized_return": full[cost]["annualized_return"],
                "annualized_excess": full[cost]["annualized_excess"],
                "excess_sharpe": full[cost]["excess_sharpe"],
                "sharpe": full[cost]["sharpe"],
                "max_drawdown": full[cost]["max_drawdown"],
                "total_return": full[cost]["total_return"],
                "cumulative_excess": full[cost]["cumulative_excess"],
                "delta_annualized_return_vs_2x": round(float(full[cost]["annualized_return"]) - float(full["2x"]["annualized_return"]), 10),
                "delta_annualized_excess_vs_2x": round(float(full[cost]["annualized_excess"]) - float(full["2x"]["annualized_excess"]), 10),
                "delta_max_drawdown_vs_2x": round(float(full[cost]["max_drawdown"]) - float(full["2x"]["max_drawdown"]), 10),
            }
            for cost in _OUTER_COSTS["full"]
        }
    return {"profiles": profiles, "fold_profiles": fold_profiles, "relative_to_base": relative_to_base,
            "full_2x_ranking": ranking, "cost_stress": cost_stress, "diagnostic_only": True, "veto": False}


def dispositions(selection: dict[str, Any], validation: dict[str, Any], performance: dict[str, Any], score_diagnostics: dict[str, Any]) -> list[dict[str, Any]]:
    selected = selection.get("selected_variant")
    rows = []
    for spec in variant_specs():
        variant = spec["variant"]
        profile = performance["profiles"][variant]["full"]["2x"]
        relative_full = performance["relative_to_base"].get(variant, {}).get("full", {}).get("2x", {})
        relative_validation = performance["relative_to_base"].get(variant, {}).get("validation", {}).get("2x", {})
        incremental_excess = relative_full.get("annualized_excess")
        incremental_sharpe = relative_full.get("excess_sharpe")
        if variant == BASE_VARIANT:
            status = "reference_control"
        elif selected is None:
            status = "diagnostic_frontier_ineligible"
        elif variant == selected:
            status = "retain_incremental" if isinstance(incremental_excess, (int, float)) and float(incremental_excess) >= 0.0 else "retain_balanced"
        elif isinstance(incremental_excess, (int, float)) and float(incremental_excess) >= 0.0 and isinstance(incremental_sharpe, (int, float)) and float(incremental_sharpe) >= 0.0:
            status = "retain_balanced"
        else:
            status = "watch_stateful"
        full_score = score_diagnostics["full_window"][variant]
        rows.append({
            "variant": variant,
            "kind": spec["kind"],
            "candidate_key": spec["candidate_key"],
            "mode": spec["mode"],
            "candidate_weight_nominal": spec["candidate_weight"],
            "max_positions": BASE_MAX_POSITIONS,
            "industry_cap": BASE_INDUSTRY_CAP,
            "status": status,
            "selected": selected is not None and variant == selected,
            "validation_confirmed": validation["validation_confirmed"] if selected is not None and variant == selected else None,
            "full_2x_annualized_return": profile["annualized_return"],
            "full_2x_annualized_excess": profile["annualized_excess"],
            "full_2x_excess_sharpe": profile["excess_sharpe"],
            "full_2x_incremental_annualized_return": relative_full.get("annualized_return"),
            "full_2x_incremental_annualized_excess": incremental_excess,
            "full_2x_incremental_excess_sharpe": incremental_sharpe,
            "validation_2x_incremental_annualized_excess": relative_validation.get("annualized_excess"),
            "validation_2x_incremental_excess_sharpe": relative_validation.get("excess_sharpe"),
            "full_2x_max_drawdown": profile["max_drawdown"],
            "full_2x_symbol_top1": profile["concentration"]["symbol"]["top1_share"],
            "full_2x_symbol_top5": profile["concentration"]["symbol"]["top5_share"],
            "full_2x_symbol_hhi": profile["concentration"]["symbol"]["hhi"],
            "full_2x_industry_top1": profile["concentration"]["industry"]["top1_share"],
            "full_2x_industry_hhi": profile["concentration"]["industry"]["hhi"],
            "full_2x_worst_drawdown_recovery_days": (profile.get("worst_drawdown_episode") or {}).get("trading_days_to_recovery"),
            "score_coverage": full_score["score_coverage"],
            "candidate_coverage": full_score["candidate_coverage"],
            "mean_effective_candidate_count": full_score["mean_effective_candidate_count"],
            "mean_effective_candidate_weight": full_score["mean_effective_candidate_weight"],
            "mean_base_weight": full_score["mean_base_weight"],
            "deleted": False,
            "hard_gate": False,
        })
    return rows


def standard_validation_analysis(all_runs: dict[str, dict[str, Any]], selection: dict[str, Any], validation: dict[str, Any], *, artifact_directory: Path | None = None) -> Any:
    selected = selection.get("selected_variant")
    if selected is None:
        bootstrap = {"status": "not_run_as_confirmation", "selected_variant": None,
                     "reason": "no_train_eligible_frontier_point"}
    else:
        bootstrap = {
            "status": "complete", "method": "moving_block_bootstrap", "block_size": 20,
            "bootstrap_paths": 2000, "not_gated": True, "selected_variant": selected,
            "windows": {
                f"{window}_2x": bootstrap_equity_curve(all_runs[f"{selected}|{window}|2x"]["curve"],
                                                        block_size=20, bootstrap_paths=2000, seed=66800 + index)
                for index, window in enumerate(OUTER_WINDOWS, start=1)
            },
        }
    points = []
    for variant in VARIANT_ORDER:
        fold_runs = [all_runs[f"{variant}|{fold['id']}|2x"] for fold in FOLDS]
        train_annual_return, annual_unknown = base._aggregate_fold_metric(fold_runs, ("stats", "annual_return"), lambda values: sum(values) / len(values))
        train_max_drawdown, mdd_unknown = base._aggregate_fold_metric(fold_runs, ("stats", "max_drawdown"), min)
        train_excess_annual, excess_annual_unknown = base._aggregate_fold_metric(fold_runs, ("metrics", "excess_hs300_annual"), lambda values: sum(values) / len(values))
        train_excess_sharpe, excess_sharpe_unknown = base._aggregate_fold_metric(fold_runs, ("metrics", "excess_sharpe"), min)
        train_unknown = {**annual_unknown, **mdd_unknown, **excess_annual_unknown, **excess_sharpe_unknown}
        points.append({
            "parameter": variant,
            "params": {"max_positions": BASE_MAX_POSITIONS, "industry_cap": BASE_INDUSTRY_CAP, "variant": variant},
            "train": {"stats": {"annual_return": train_annual_return, "max_drawdown": train_max_drawdown},
                      "metrics": {"excess_hs300_annual": train_excess_annual, "excess_sharpe": train_excess_sharpe},
                      "unknown_reasons": train_unknown,
                      "trade_count": sum(int(all_runs[f"{variant}|{fold['id']}|2x"]["trade_count"]) for fold in FOLDS)},
            "validation": base._cost_view(all_runs[f"{variant}|validation|2x"], cost="2x"),
            "validation_3x": base._cost_view(all_runs[f"{variant}|validation|3x"], cost="3x"),
            "recent": base._cost_view(all_runs[f"{variant}|recent|2x"], cost="2x"),
            "recent_3x": base._cost_view(all_runs[f"{variant}|recent|3x"], cost="3x"),
        })
    parameter_mc = {
        "status": "fixed_frozen",
        "reason": "R668 frozen two-variant grid; actual equity-curve moving-block bootstrap only for a train-selected candidate.",
        "selection_policy": selection_protocol()["version"],
        "selection_protocol": selection_protocol(),
        "selection_protocol_sha256": canonical_sha256(selection_protocol()),
        "recent_used_for_selection": False,
        "grid_size": len(VARIANT_ORDER),
        "grid": points,
        "selected": selection.get("selected_point"),
        "chart_status": "no_selected_candidate" if selected is None else "selected_candidate",
        "constraints": {
            "selection_metric": "all_point_eligibility_then_risk_return_pareto_then_return_first",
            "validation_confirmed": bool(validation.get("validation_confirmed")),
            "validation_confirmation_status": str(validation.get("status")),
            "not_run_as_confirmation": bool(validation.get("not_run_as_confirmation")),
            "validation_slot": "outer validation confirmation; no reselection",
            "recent_used_for_selection": False,
            "primary_rule_not_replaced": True,
        },
        "bootstrap": bootstrap,
        "artifacts": [],
    }
    if artifact_directory is None:
        with tempfile.TemporaryDirectory(prefix="r668_parameter_plots_") as raw_dir:
            artifact_manifest, attachments = _build_parameter_validation_artifacts(parameter_mc, Path(raw_dir))
    else:
        artifact_manifest, attachments = _build_parameter_validation_artifacts(parameter_mc, Path(artifact_directory))
    parameter_mc["artifacts"] = artifact_manifest
    receipt = build_standard_validation_receipt(standard_validation_declaration()["gbm"], parameter_mc, artifacts=artifact_manifest)
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"R668 standard validation failed: {checked['errors']}")
    return receipt, parameter_mc, attachments


def _required_parameter_metric(point: Mapping[str, Any], path: Sequence[str]) -> float:
    current: Any = point
    for key in path:
        if not isinstance(current, Mapping):
            current = None
            break
        current = current.get(key)
    if current is None or isinstance(current, bool) or not isinstance(current, numbers.Real):
        raise RuntimeError(f"R668 parameter artifact {point.get('parameter')!r} requires numeric {'.'.join(path)}")
    value = float(current)
    if not math.isfinite(value):
        raise RuntimeError(f"R668 parameter artifact {point.get('parameter')!r} requires finite {'.'.join(path)}")
    return value


def _build_parameter_validation_artifacts(parameter_mc: dict[str, Any], output_directory: Path) -> tuple[list[dict[str, str]], list[tuple[str, bytes]]]:
    points = parameter_mc.get("grid") or []
    if not points:
        raise RuntimeError("R668 parameter artifacts require a non-empty grid")
    for point in points:
        if not isinstance(point, Mapping):
            raise RuntimeError("R668 parameter artifact grid point must be an object")
        for path in (("train", "stats", "annual_return"), ("train", "stats", "max_drawdown"), ("validation", "stats", "annual_return")):
            _required_parameter_metric(point, path)
    output = Path(output_directory)
    built = build_standard_parameter_artifacts({"points": points, "bootstrap": parameter_mc.get("bootstrap") or {}},
                                               output, prefix="r668_revenue_growth_increment")
    if len(built) != 3:
        raise RuntimeError("R668 standard parameter artifacts require exactly three PNGs")
    paths = [output / str(item["path"]) for item in built]
    if any(not path.is_file() or path.stat().st_size == 0 for path in paths):
        raise RuntimeError("R668 standard parameter artifact is missing or empty")
    if parameter_mc.get("selected") is None:
        base._annotate_no_selected_candidate(paths)
    manifest = [{"kind": str(item["kind"]), "path": path.name, "sha256": sha256(path)} for item, path in zip(built, paths, strict=True)]
    attachments = [(str(item["path"]), path.read_bytes()) for item, path in zip(manifest, paths, strict=True)]
    if any(not content.startswith(b"\x89PNG\r\n\x1a\n") for _, content in attachments):
        raise RuntimeError("R668 standard parameter artifact is not a PNG")
    return manifest, attachments


def _expected_run_keys() -> set[str]:
    return {f"{row['variant']}|{row['window']}|{row['cost']}" for row in run_plan()["runs"]}


def _publish_with_retry(*, data_dir: Path, preregistration_path: Path, result: ResearchResultEnvelope,
                        markdown: str, attachments: list[tuple[str, bytes]]) -> Any:
    if not attachments:
        raise RuntimeError("R668 publication requires non-empty parameter artifacts")
    for attempt in range(10):
        try:
            return publish_research_artifacts(data_dir, preregistration_path=preregistration_path, result=result,
                                              markdown=markdown, operation="r668_revenue_growth_increment_published",
                                              attachments=attachments)
        except FileLockUnavailableError:
            if attempt == 9:
                raise
            delay = min(30, 5 * (attempt + 1))
            print(f"R668: ledger lock busy; retry {attempt + 2}/10 in {delay}s", file=sys.stderr, flush=True)
            time.sleep(delay)
    raise RuntimeError("unreachable")


def _attempt_payload(exc: BaseException, *, preregistration_sha256: str, runner_sha256: str,
                     run_plan_sha256: str, observed_manifests: list[dict[str, Any]], created_at: str | None = None) -> dict[str, Any]:
    return {
        "research_id": RESEARCH_ID,
        "status": "attempt_1_failed_before_result_publication",
        "error_type": type(exc).__name__,
        "error": str(exc),
        "attempted_preregistration": RESEARCH_PREREGISTRATION,
        "attempted_preregistration_sha256": preregistration_sha256,
        "attempted_runner_sha256": runner_sha256,
        "run_plan_sha256": run_plan_sha256,
        "observed_manifests": list(observed_manifests),
        "impact": {
            "result_published": False,
            "statistics_computed": False,
            "conditional_statistics_computed": False,
            "new_formal_runs": sum(row.get("kind") == "new_formal" for row in observed_manifests),
        },
        "created_at": created_at or datetime.now().astimezone().isoformat(timespec="seconds"),
    }


def _write_attempt(path: Path, exc: BaseException, *, preregistration_sha256: str, runner_sha256: str,
                   run_plan_sha256: str, observed_manifests: list[dict[str, Any]], statistics_computed: bool = False) -> None:
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        raise FileExistsError(f"R668 attempt record already exists: {path}")
    payload = _attempt_payload(exc, preregistration_sha256=preregistration_sha256, runner_sha256=runner_sha256,
                               run_plan_sha256=run_plan_sha256, observed_manifests=observed_manifests)
    payload["impact"]["statistics_computed"] = bool(statistics_computed)
    payload["impact"]["conditional_statistics_computed"] = bool(statistics_computed)
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    base._write_immutable(path, raw)


def _result_source_hashes(root: Path) -> list[str]:
    source = _source_bindings(root)
    values = [R661A_RESULT_SHA256, R667C_RESULT_SHA256, R667C_PREREGISTRATION_SHA256,
              verify_sidecar(root / "data/factor_research/research/r659a_cash_quality_execution_budget_result.json"),
              verify_sidecar(root / "data/factor_research/research/r657a_k6_cash_quality_result.json"),
              verify_sidecar(root / "data/factor_research/research/r652a_factor_reuse_residual_grid_result.json"), V8_FILE_SHA256]
    for name in ("p8_financial_increment_2026-11-12.json", "r412_financial_base_2026-11-22.json", "r422_financial_multihorizon_neutral_2026-11-22.json", "r547_incremental_factor_screen_result.json", "r548_multi_horizon_incremental_screen_result.json"):
        values.append(verify_sidecar(root / "data/factor_research/research" / name))
    values.extend(source["sha256"].values())
    return list(dict.fromkeys(values))


def known_limits() -> list[str]:
    return ["R668 is diagnostic_simulation on a fixed current 283-symbol pool; historical_pit_claim=false and survivorship/selection bias remain.",
            "R667C is watch_only, not stable alpha; revenue-low validation/recent partial IC is negative and remains disclosed.",
            "Only two fixed 0.05 raw/core-residual alternatives are tested; no direction/weight/horizon/state search.",
            "Fixed R659A p10/c3 and R657A K7 cash-quality 0.25 prepared score; base is replayed, not new formal evidence.",
            "The 24 new runs use the project typed config, run_with_evidence and require_formal_evidence; manifests remain authoritative.",
            "Current-member runtime caches are not used to reselect symbols; prepared matrices use fixed 283 symbols with hs300=False.",
            "Selection uses train F1/F2/F3 2x only; validation confirms a train winner, recent is disclosure only.",
            "Monthly signs, single-window drawdown, bootstrap and concentration are diagnostics, not standalone vetoes.",
            "No forward OOS, active version, orders, paper target, production enablement, network collection or scheduled task."]


def _render_markdown(payload: dict[str, Any]) -> str:
    metrics = payload["metrics"]
    selection = metrics["selection"]
    lines = [f"# {RESEARCH_ID} 营收增长 low 固定小权重 K7 增量诊断", "", "- 结论：`diagnostic_only`；不是生产 alpha，不启用版本。",
             f"- train winner：`{selection['selected_variant']}`；validation 确认状态：`{metrics['validation_confirmation']['status']}`。",
             "- 新增 24 条正式历史回测，12 条 base 确定性 replay；近期只披露、不回选。",
             "- R667C 的 validation/recent 负统计保留；月度/单窗回撤/bootstrap 不单独否决。", "",
             "| variant | full 2x 年化收益 | full 2x 年化超额 | Sharpe | excess Sharpe | MDD | 盈亏比 | profit factor |", "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for variant in VARIANT_ORDER:
        row = metrics["risk_return"]["profiles"][variant]["full"]["2x"]
        lines.append(f"| {variant} | {row['annualized_return']:.4f} | {row['annualized_excess']:.4f} | {row['sharpe']:.4f} | {row['excess_sharpe']:.4f} | {row['max_drawdown']:.4f} | {row['avg_win_loss_ratio']} | {row['profit_factor']} |")
    lines.extend(["", "## 限制", *[f"- {item}" for item in payload["known_limits"]]])
    return "\n".join(lines) + "\n"


def _assert_publish_gate(preflight_result: dict[str, Any], sample_result: dict[str, Any], candidate_samples: list[dict[str, Any]], replayed: dict[str, dict[str, Any]], formal_new: dict[str, dict[str, Any]], all_runs: dict[str, dict[str, Any]]) -> dict[str, Any]:
    checks = {"preflight_pass": preflight_result.get("status") == "pass", "sample_non_evidence": sample_result.get("formal_evidence_saved") is False and sample_result.get("manifest_created") is False,
              "all_candidate_samples_pass": len(candidate_samples) == 2 and all(row.get("status") == "pass" and row.get("formal_evidence_saved") is False and row.get("prepared_signature_match") is True for row in candidate_samples),
              "base_replays_exact_nonempty": all_base_replays_exact(replayed), "counts_24_12_36": len(formal_new) == 24 and len(replayed) == 12 and len(all_runs) == 36,
              "exact_grid": set(all_runs) == _expected_run_keys(),
              "formal_saved": all(row["formal_evidence"]["persistence"] == "saved" for row in formal_new.values()),
              "formal_lookahead": all(row["formal_evidence"]["lookahead"] == "passed" for row in formal_new.values()),
              "formal_execution": all(row["formal_evidence"]["execution_timing"] == "passed" for row in formal_new.values()),
              "manifest_sha256": all(len(str(row.get("manifest_sha256") or "")) == 64 for row in all_runs.values()),
              "typed_configs": all(row.get("typed_config_checks") and all(row["typed_config_checks"].values()) for row in replayed.values()),
              "formal_execution_checks": all(row.get("execution_checks") and all(row["execution_checks"].values()) for row in formal_new.values())}
    if not all(checks.values()):
        raise RuntimeError(f"R668 publish gate failed: {[key for key, value in checks.items() if not value]}")
    return checks


def run_study(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    attempt_path = RESULT_PATH.with_name("r668_revenue_growth_increment_attempt.json")
    if RESULT_PATH.exists() or MARKDOWN_PATH.exists() or attempt_path.exists():
        raise FileExistsError("R668 result already exists")
    binding = _verify_binding(root)
    loaded = _load_prepared(root)
    observed_manifests: list[dict[str, Any]] = []
    statistics_computed = False
    try:
        preflight_result = preflight(root)
        sample_result = sample_only(root, observed_manifests=observed_manifests)
        candidate_samples = [sample_candidate_only(root, variant=variant) for variant in NEW_VARIANTS]
        replayed = replay_reused_curves(loaded)
        if not all_base_replays_exact(replayed):
            raise RuntimeError("R668 base replay checks missing or inexact")
        formal_new = run_new_formal_runs(loaded, observed_manifests=observed_manifests)
        statistics_computed = True
        all_runs = {**replayed, **formal_new}
        publish_checks = _assert_publish_gate(preflight_result, sample_result, candidate_samples, replayed, formal_new, all_runs)
        points = [_aggregate_fold_point(variant, all_runs) for variant in NEW_VARIANTS]
        selection = _train_only_selection(points)
        validation = base.validation_confirmation(selection, all_runs)
        selection["validation_confirmation"] = validation
        service = loaded["service"]
        hs300 = _r644()._r554()._load_hs300_returns(service)
        performance = performance_analysis(all_runs, hs300, loaded["runtime_fixed"]["industries"])
        standard_validation, parameter_mc, attachments = standard_validation_analysis(all_runs, selection, validation)
        rows = dispositions(selection, validation, performance, loaded["score_diagnostics"])
        gate = selection_gate(selection)
        gate.update({"validation_confirmation_status": validation["status"], "validation_confirmed": validation["validation_confirmed"], "not_run_as_confirmation": validation["not_run_as_confirmation"], "all_variants_preserved": True})
        if selection["selected_variant"] is None and validation["status"] != "not_run":
            raise RuntimeError("R668 no-winner validation cannot be called confirmation")
        gate_results = {"new_formal_run_count": 24, "reused_base_run_count": 12, "published_evidence_records": 36,
                        "all_replays_exact": all_base_replays_exact(replayed), "publish_checks": publish_checks,
                        **gate, "active_version": None, "candidate_coverage": loaded["candidate_coverage"],
                        "standard_validation_artifact_count": len(parameter_mc["artifacts"])}
        metrics = {"design": _scientific_design(), "candidates": loaded["candidate_binding"], "candidate_coverage": loaded["candidate_coverage"],
                   "score_diagnostics": loaded["score_diagnostics"], "selection": selection, "selection_details": selection_details(selection, all_runs),
                   "validation_confirmation": validation, "risk_return": performance, "dispositions": rows,
                   "standard_validation": standard_validation, "parameter_mc": parameter_mc, "run_budget": run_plan()["counts"],
                   "runs": [base._public_run(all_runs[key]) for key in sorted(all_runs)]}
        result = ResearchResultEnvelope.model_validate({"schema_version": 1, "research_id": RESEARCH_ID, "research_type": RESEARCH_TYPE,
            "runner": RUNNER, "runner_sha256": sha256(Path(__file__).resolve()), "preregistration_sha256": binding["preregistration_sha256"],
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"), "conclusion": "diagnostic_only", "gate_results": gate_results,
            "metrics": metrics, "source_result_hashes": _result_source_hashes(root), "formal_evidence": None, "known_limits": known_limits(),
            "negative_knowledge": ["R667C revenue-low validation/recent negative statistics remain; no stable alpha claim.", "No winner is retained as negative knowledge; no activation or post-hoc reweighting."], "output_policy": output_policy()})
        markdown = _render_markdown({"metrics": metrics, "known_limits": known_limits()})
        published = _publish_with_retry(data_dir=root / "data", preregistration_path=PREREG_PATH, result=result, markdown=markdown, attachments=attachments)
        return {**result.model_dump(mode="json"), "published": {"result_path": str(published.result_path.relative_to(root)), "result_sha256": published.result_sha256, "markdown_path": str(published.markdown_path.relative_to(root)), "markdown_sha256": published.markdown_sha256, "ledger_record_id": published.ledger_record_id}}
    except BaseException as exc:
        if not RESULT_PATH.exists() and not attempt_path.exists():
            _write_attempt(attempt_path, exc, preregistration_sha256=binding["preregistration_sha256"], runner_sha256=sha256(Path(__file__).resolve()), run_plan_sha256=canonical_sha256(run_plan()), observed_manifests=observed_manifests, statistics_computed=statistics_computed)
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--design-check", action="store_true")
    parser.add_argument("--binding-summary", action="store_true")
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args(argv)
    if args.design_check:
        print(json.dumps(dry_diagnostic(), ensure_ascii=False, indent=2))
    elif args.binding_summary:
        print(json.dumps(binding_summary(), ensure_ascii=False, indent=2, default=str))
    elif args.freeze_preregistration:
        print(freeze_preregistration())
    elif args.preflight:
        print(json.dumps(preflight(), ensure_ascii=False, indent=2))
    elif args.run:
        print(json.dumps(run_study(), ensure_ascii=False, indent=2))
    else:
        parser.error("only --design-check is allowed before independent review and freezing")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
