#!/usr/bin/env python3
"""R623: R578 factor aggregation form comparison (binary equal vs continuous support)."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import statistics
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.backtest import stats_v2  # noqa: E402
from app.factor_research.automation import audit_research_bindings  # noqa: E402
from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
    validate_result_for_preregistration,
)
from app.factor_research.standard_validation import (  # noqa: E402
    check_standard_validation_constraints,
)

RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_ID = "R623"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r623_factor_aggregation_form_preregistration.json"
)
RUNNER = "scripts/research_r623_factor_aggregation_form.py"
DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r623_factor_aggregation_form_result.json"
MARKDOWN = RESEARCH / "r623_factor_aggregation_form_result.md"

R578_RUNNER = ROOT / "scripts" / "research_r578_macro_gated_portfolio.py"
R578_PREREG = RESEARCH / "r578_macro_gated_portfolio_preregistration.json"
R578_RESULT = RESEARCH / "r578_macro_gated_portfolio_result.json"
R618_RUNNER = ROOT / "scripts" / "research_r618_macro_ablation.py"
R618_PREREG = RESEARCH / "r618_macro_ablation_preregistration.json"
R618_RESULT = RESEARCH / "r618_macro_ablation_result.json"
R619_RUNNER = ROOT / "scripts" / "research_r619_factor_ablation_subperiod.py"
R619_PREREG = RESEARCH / "r619_factor_ablation_subperiod_preregistration.json"
R619_RESULT = RESEARCH / "r619_factor_ablation_subperiod_result.json"
R620_RUNNER = ROOT / "scripts" / "research_r620_t53b_final_diagnostic.py"
R620_PREREG = RESEARCH / "r620_t53b_final_diagnostic_preregistration.json"
R620_RESULT = RESEARCH / "r620_t53b_final_diagnostic_result.json"
R621_RUNNER = ROOT / "scripts" / "research_r621_gating_threshold_grid.py"
R621_PREREG = RESEARCH / "r621_gating_threshold_grid_preregistration.json"
R621_RESULT = RESEARCH / "r621_gating_threshold_grid_result.json"
R622_RUNNER = ROOT / "scripts" / "research_r622_redundant_macro_pruning.py"
R622_PREREG = RESEARCH / "r622_redundant_macro_pruning_preregistration.json"
R622_RESULT = RESEARCH / "r622_redundant_macro_pruning_result.json"
R577A_RUNNER = ROOT / "scripts" / "research_r577a_pair_level_gate_amendment.py"
R577A_PREREG = RESEARCH / "r577a_pair_level_gate_amendment_preregistration.json"
R577A_RESULT = RESEARCH / "r577a_pair_level_gate_amendment_result.json"

MEMBERSHIP = RESEARCH / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet"
INDUSTRY = RESEARCH / "r526_unified_pit_bundle_window" / "industry_history.parquet"
V3_TIMESERIES = DATA / "ext_data" / "alt_hs300_v3_2026_12_02" / "timeseries"
KLINE = DATA / "kline_daily_enriched"

WINDOWS: dict[str, tuple[date, date]] = {
    "train": (date(2022, 5, 5), date(2024, 12, 31)),
    "validation": (date(2025, 1, 1), date(2025, 10, 13)),
    "recent": (date(2025, 10, 14), date(2026, 11, 5)),
}
SUBPERIODS: dict[str, tuple[date, date]] = {
    "2022H2": (date(2022, 5, 5), date(2022, 12, 31)),
    "2023": (date(2023, 1, 1), date(2023, 12, 31)),
    "2024": (date(2024, 1, 1), date(2024, 12, 31)),
    "2025": (date(2025, 1, 1), date(2025, 12, 31)),
    "2026YTD": (date(2026, 1, 1), date(2026, 11, 5)),
}
COSTS = ("2x", "3x")
PRIMARY_COST = "2x"
STRESS_COST = "3x"
NW_LAG = 20
MIN_ACTIVE_FACTORS = 2
ACTIVE_SUPPORT_THRESHOLD = 0.5
BASELINE_TOLERANCE = 1e-10
R622_REPRODUCTION_TOLERANCE = 1e-8
TRAIN_DELTA_MIN = 0.0
TRAIN_ONE_SIDED_P_MAX = 0.05
BH_Q_MAX = 0.20
NON_INFERIORITY_MARGIN = 0.005
SUBPERIOD_POSITIVE_MIN = 4
BETA_ALPHA = 0.05
BETA_NEAR_ZERO = -0.05

EXPECTED_KLINE_TREE = "5416f9266930322deb344cd874ee3f81fe2169ff2614c3a65fa58d5500a9225b"
EXPECTED_V3_TREE = "735a36af1588a5d3d190c63c6fc9cebbe44eaf31bf41ff45031226ebae17057f"
EXPECTED_PAIRS_HASH = "913e4a6bf45d72ab52d994a8f3d36d5ab9116d338363a8eaeec8c73bbf41060c"
EXPECTED_BASE_PAIRS = 73
EXPECTED_MACROS = 18
EXPECTED_FACTORS = 13
EXPECTED_VARIANTS = 5
EXPECTED_BH_FAMILY = 4
EXPECTED_MAIN_RUNS = 30
EXPECTED_SUBPERIOD_RUNS = 25
EXPECTED_TOTAL_RUNS = 55

VARIANT_SPECS: tuple[dict[str, Any], ...] = (
    {
        "variant_id": "binary_equal",
        "formula": "binary_equal",
        "description": "weight = 1 if support >= 0.5 else 0; equal-weight active rank percentile",
        "is_baseline": True,
        "order": 1,
    },
    {
        "variant_id": "continuous_support",
        "formula": "weight_support",
        "description": "weight = support; score = sum(support * rank) / sum(support)",
        "is_baseline": False,
        "order": 2,
    },
    {
        "variant_id": "support_squared",
        "formula": "weight_support_squared",
        "description": "weight = support^2; score = weighted rank percentile",
        "is_baseline": False,
        "order": 3,
    },
    {
        "variant_id": "support_gated_continuous",
        "formula": "weight_gated_support",
        "description": "weight = support if support >= 0.5 else 0",
        "is_baseline": False,
        "order": 4,
    },
    {
        "variant_id": "support_minus_half",
        "formula": "weight_minus_half",
        "description": "weight = max(0, support - 0.5) * 2",
        "is_baseline": False,
        "order": 5,
    },
)

OUTPUT_POLICY = {
    "active_version": None,
    "orders_generated": False,
    "paper_target_generated": False,
    "production_enabled": False,
}


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def bytes_sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def verify_sidecar(path: Path) -> str:
    path = Path(path)
    sidecar = path.with_name(path.name + ".sha256")
    if not path.is_file() or not sidecar.is_file():
        raise FileNotFoundError(path)
    parts = sidecar.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != path.name or parts[0] != sha256(path):
        raise RuntimeError(f"invalid sidecar: {path}")
    return parts[0]


def _write_immutable(path: Path, raw: bytes) -> None:
    path = Path(path)
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        raise FileExistsError(f"immutable artifact exists: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
    path.with_name(path.name + ".sha256").write_text(
        f"{hashlib.sha256(raw).hexdigest()}  {path.name}\n", encoding="ascii"
    )


def _tree_hash(root: Path) -> str:
    root = Path(root)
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


def _load_module(name: str) -> Any:
    if name in sys.modules:
        return sys.modules[name]
    path = ROOT / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def _input_paths(root: Path = ROOT) -> dict[str, Path]:
    root = Path(root)
    paths = {
        "r578_result": R578_RESULT,
        "r578_preregistration": R578_PREREG,
        "r578_runner": R578_RUNNER,
        "r618_result": R618_RESULT,
        "r618_preregistration": R618_PREREG,
        "r618_runner": R618_RUNNER,
        "r619_result": R619_RESULT,
        "r619_preregistration": R619_PREREG,
        "r619_runner": R619_RUNNER,
        "r620_t53b_result": R620_RESULT,
        "r620_t53b_preregistration": R620_PREREG,
        "r620_t53b_runner": R620_RUNNER,
        "r621_result": R621_RESULT,
        "r621_preregistration": R621_PREREG,
        "r621_runner": R621_RUNNER,
        "r622_result": R622_RESULT,
        "r622_preregistration": R622_PREREG,
        "r622_runner": R622_RUNNER,
        "r577a_result": R577A_RESULT,
        "r577a_preregistration": R577A_PREREG,
        "r577a_runner": R577A_RUNNER,
        "membership": MEMBERSHIP,
        "industry": INDUSTRY,
    }
    return {name: root / path.relative_to(ROOT) for name, path in paths.items()}


def _input_hashes(root: Path = ROOT) -> dict[str, str]:
    root = Path(root)
    hashes = {name: sha256(path) for name, path in _input_paths(root).items()}
    hashes["kline_daily_enriched"] = _tree_hash(root / KLINE.relative_to(ROOT))
    hashes["v3_timeseries"] = _tree_hash(root / V3_TIMESERIES.relative_to(ROOT))
    return hashes


def _load_base_pairs(root: Path = ROOT) -> list[dict[str, Any]]:
    r578 = _load_module("research_r578_macro_gated_portfolio")
    pairs = r578.load_confirmed_pairs(root)
    if len(pairs) != EXPECTED_BASE_PAIRS:
        raise RuntimeError(f"R623 requires the frozen 73-pair set, got {len(pairs)}")
    if len({str(row["macro_id"]) for row in pairs}) != EXPECTED_MACROS:
        raise RuntimeError("R623 macro count changed")
    if len({str(row["factor_id"]) for row in pairs}) != EXPECTED_FACTORS:
        raise RuntimeError("R623 factor count changed")
    if confirmed_pair_hash(pairs) != EXPECTED_PAIRS_HASH:
        raise RuntimeError("R623 confirmed pair hash mismatch")
    return pairs


def confirmed_pair_hash(pairs: list[dict[str, Any]]) -> str:
    return bytes_sha256(_canonical(pairs))


def variant_definitions(
    pairs: list[dict[str, Any]] | None = None,
    root: Path = ROOT,
) -> list[dict[str, Any]]:
    pairs = pairs if pairs is not None else _load_base_pairs(root)
    if len(pairs) != EXPECTED_BASE_PAIRS:
        raise RuntimeError(f"R623 requires 73 pairs, got {len(pairs)}")
    if confirmed_pair_hash(pairs) != EXPECTED_PAIRS_HASH:
        raise RuntimeError("R623 base pair hash mismatch")
    factors = {str(row["factor_id"]) for row in pairs}
    if len(factors) != EXPECTED_FACTORS:
        raise RuntimeError("R623 factor set incomplete")
    if factors != set(_load_module("research_r578_macro_gated_portfolio").FACTOR_DIRECTIONS):
        raise RuntimeError("R623 factor universe differs from R578")
    variants = []
    for spec in VARIANT_SPECS:
        variants.append(
            {
                "variant_id": str(spec["variant_id"]),
                "formula": str(spec["formula"]),
                "description": str(spec["description"]),
                "is_baseline": bool(spec["is_baseline"]),
                "order": int(spec["order"]),
                "pair_count": len(pairs),
                "pairs_sha256": confirmed_pair_hash(pairs),
                "factor_count": len(factors),
            }
        )
    if len(variants) != EXPECTED_VARIANTS or sum(row["is_baseline"] for row in variants) != 1:
        raise RuntimeError("R623 variant definitions are not the frozen five forms")
    return variants


def _prepare_score_basis(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    r578 = _load_module("research_r578_macro_gated_portfolio")
    pairs = r578.load_confirmed_pairs(root)
    if confirmed_pair_hash(pairs) != EXPECTED_PAIRS_HASH:
        raise RuntimeError("R623 score basis pair hash mismatch")
    factor_ids = sorted(r578.FACTOR_DIRECTIONS)
    macros = sorted({str(row["macro_id"]) for row in pairs})

    membership = r578._load_membership(root)
    candidate_panel = r578._load_price_panel(root, membership)
    factor_frame = r578._load_factor_frame(root)
    macro_frame = r578._load_macro_frame(root)

    frame = (
        candidate_panel.select("symbol", "date")
        .join(factor_frame, on=["symbol", "date"], how="left")
        .sort(["date", "symbol"])
    )
    for factor_id in factor_ids:
        count = pl.col(factor_id).is_not_null().sum().over("date")
        rank = pl.col(factor_id).rank(method="average").over("date")
        percentile = ((rank - 1.0) / (count - 1.0).clip(lower_bound=1.0)).clip(0, 1)
        directional = (
            percentile
            if r578.FACTOR_DIRECTIONS[factor_id] == "high"
            else 1.0 - percentile
        )
        frame = frame.with_columns(
            pl.when(
                pl.col(factor_id).is_not_null()
                & (count >= r578.MIN_CROSS_SECTION)
            )
            .then(directional)
            .otherwise(None)
            .alias(f"_rank_{factor_id}")
        )

    r576 = _load_module("research_r576_macro_conditional_ic")
    state_frames = []
    for macro_id in macros:
        state = r576.state_frame(
            macro_frame,
            macro_id,
            start=r578.START,
            train_end=r578.TRAIN_END,
        )
        state_frames.append(
            state.select("date", pl.col("_high").alias(f"_state_{macro_id}"))
        )
    states = state_frames[0]
    for extra in state_frames[1:]:
        states = states.join(extra, on="date", how="left")
    base = frame.join(states, on="date", how="left").sort(["date", "symbol"])
    return {
        "root": root,
        "all_pairs": pairs,
        "factor_ids": factor_ids,
        "macros": macros,
        "candidate_panel": candidate_panel,
        "base": base,
        "r578": r578,
    }


def _weight_expr(formula: str, factor_id: str) -> pl.Expr:
    support = pl.col(f"_support_{factor_id}")
    if formula == "binary_equal":
        return (support >= ACTIVE_SUPPORT_THRESHOLD).cast(pl.Float64)
    if formula == "weight_support":
        return support
    if formula == "weight_support_squared":
        return support * support
    if formula == "weight_gated_support":
        return (
            pl.when(support >= ACTIVE_SUPPORT_THRESHOLD)
            .then(support)
            .otherwise(0.0)
        )
    if formula == "weight_minus_half":
        return (
            pl.when(support > ACTIVE_SUPPORT_THRESHOLD)
            .then((support - ACTIVE_SUPPORT_THRESHOLD) * 2.0)
            .otherwise(0.0)
        )
    raise RuntimeError(f"R623 unknown aggregation formula: {formula}")


def build_score_panel_by_formula(
    basis: dict[str, Any],
    variant: dict[str, Any],
) -> tuple[pl.DataFrame, dict[str, Any]]:
    factor_ids = basis["factor_ids"]
    pairs = basis["all_pairs"]
    formula = str(variant["formula"])
    if formula not in {str(row["formula"]) for row in VARIANT_SPECS}:
        raise RuntimeError(f"R623 formula outside frozen set: {formula}")
    if len(pairs) != EXPECTED_BASE_PAIRS or confirmed_pair_hash(pairs) != EXPECTED_PAIRS_HASH:
        raise RuntimeError("R623 aggregation builder requires the complete frozen pair set")

    pair_by_factor: dict[str, list[dict[str, Any]]] = {
        factor_id: [] for factor_id in factor_ids
    }
    for pair in pairs:
        pair_by_factor[str(pair["factor_id"])].append(pair)

    frame = basis["base"]
    for factor_id in factor_ids:
        factor_pairs = pair_by_factor[factor_id]
        if not factor_pairs:
            raise RuntimeError(f"R623 factor has no pairs: {factor_id}")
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
        # Frozen R578 contract: null votes are zero; denominator is all factor pairs.
        support = pl.sum_horizontal([vote.fill_null(0.0) for vote in votes]) / float(
            len(factor_pairs)
        )
        frame = frame.with_columns(support.alias(f"_support_{factor_id}"))

    active_cols = []
    for factor_id in factor_ids:
        alias = f"_active_{factor_id}"
        frame = frame.with_columns(
            (pl.col(f"_support_{factor_id}") >= ACTIVE_SUPPORT_THRESHOLD)
            .cast(pl.Int8)
            .alias(alias)
        )
        active_cols.append(alias)
    frame = frame.with_columns(
        pl.sum_horizontal([pl.col(alias) for alias in active_cols]).alias("_n_active")
    )
    fallback = pl.col("_n_active") < MIN_ACTIVE_FACTORS
    for factor_id in factor_ids:
        frame = frame.with_columns(
            pl.when(fallback)
            .then(1.0)
            .otherwise(_weight_expr(formula, factor_id))
            .alias(f"_weight_{factor_id}")
        )

    numerator_terms = []
    denominator_terms = []
    for factor_id in factor_ids:
        weight = pl.col(f"_weight_{factor_id}")
        rank = pl.col(f"_rank_{factor_id}")
        participates = (weight > 0.0) & rank.is_not_null()
        numerator_terms.append(
            pl.when(participates).then(weight * rank).otherwise(0.0)
        )
        denominator_terms.append(
            pl.when(participates).then(weight).otherwise(0.0)
        )
    numerator = pl.sum_horizontal(numerator_terms)
    denominator = pl.sum_horizontal(denominator_terms)
    core = (
        pl.mean_horizontal([pl.col(f"_rank_{factor_id}") for factor_id in factor_ids])
        * 100.0
    )
    if formula == "binary_equal":
        # Preserve R578's raw 0/0-to-NaN edge semantics for the published baseline.
        score = numerator / denominator * 100.0
    else:
        # A zero continuous-weight denominator has no defined weighted average.
        score = (
            pl.when(denominator > 0.0)
            .then(numerator / denominator * 100.0)
            .otherwise(None)
        )
    frame = frame.with_columns(
        score.alias("score"),
        core.alias("core_score"),
        pl.col("_n_active").alias("active_factor_count"),
    )
    panel = frame.select(
        "symbol", "date", "score", "core_score", "active_factor_count"
    ).sort(["date", "symbol"])
    coverage = {
        "rows": panel.height,
        "score_non_null": int(panel["score"].drop_nulls().len()),
        "core_non_null": int(panel["core_score"].drop_nulls().len()),
        "date_min": str(panel["date"].min()),
        "date_max": str(panel["date"].max()),
        "active_factor_mean": round(float(panel["active_factor_count"].mean()), 4),
        "active_factor_min": int(panel["active_factor_count"].min()),
        "active_factor_max": int(panel["active_factor_count"].max()),
    }
    if coverage["score_non_null"] == 0:
        raise RuntimeError(f"R623 variant has no scores: {variant['variant_id']}")
    return panel, coverage


def _max_abs_diff(left: pl.Series, right: pl.Series) -> float:
    if len(left) != len(right):
        raise ValueError("cannot compare unequal series lengths")
    if not left.is_null().equals(right.is_null()):
        return float("inf")
    diff = (left.cast(pl.Float64) - right.cast(pl.Float64)).abs()
    value = diff.max()
    return 0.0 if value is None else float(value)


def compare_score_panels(
    reference: pl.DataFrame, candidate: pl.DataFrame
) -> dict[str, Any]:
    columns = ["symbol", "date", "score", "core_score", "active_factor_count"]
    ref = reference.select(columns).sort(["date", "symbol"])
    cand = candidate.select(columns).sort(["date", "symbol"])
    identity_equal = (
        ref.height == cand.height
        and ref["symbol"].equals(cand["symbol"])
        and ref["date"].equals(cand["date"])
    )
    if not identity_equal:
        return {
            "pass": False,
            "identity_equal": False,
            "max_abs_score_diff": None,
            "max_abs_core_score_diff": None,
            "active_factor_count_equal": False,
        }
    score_diff = _max_abs_diff(ref["score"], cand["score"])
    core_diff = _max_abs_diff(ref["core_score"], cand["core_score"])
    active_equal = ref["active_factor_count"].equals(cand["active_factor_count"])
    return {
        "pass": score_diff < BASELINE_TOLERANCE
        and core_diff < BASELINE_TOLERANCE
        and active_equal,
        "identity_equal": identity_equal,
        "max_abs_score_diff": score_diff,
        "max_abs_core_score_diff": core_diff,
        "active_factor_count_equal": active_equal,
    }


def _published_r578_coverage() -> dict[str, Any]:
    verify_sidecar(R578_RESULT)
    payload = json.loads(R578_RESULT.read_text(encoding="utf-8"))
    if payload.get("research_id") != "R578":
        raise RuntimeError("R623 source result is not R578")
    design = (payload.get("metrics") or {}).get("design") or {}
    if design.get("primary_variant") != "conditional_equal":
        raise RuntimeError("R578 primary variant is not conditional_equal")
    return dict(payload["metrics"]["coverage"])


def _coverage_matches_reference(
    coverage: dict[str, Any], published: dict[str, Any]
) -> bool:
    keys = (
        "rows",
        "score_non_null",
        "core_non_null",
        "date_min",
        "date_max",
        "active_factor_mean",
        "active_factor_min",
        "active_factor_max",
    )
    return all(coverage.get(key) == published.get(key) for key in keys)


def _snapshot_comparability(
    root: Path, hashes: dict[str, str], pairs: list[dict[str, Any]]
) -> dict[str, Any]:
    r621 = json.loads(R621_PREREG.read_text(encoding="utf-8"))
    r622 = json.loads(R622_PREREG.read_text(encoding="utf-8"))
    r621_h = r621.get("input_hashes") or {}
    r622_h = r622.get("input_hashes") or {}
    pairs_hash = confirmed_pair_hash(pairs)
    r621_pairs = ((r621.get("parameters") or {}).get("source_hashes") or {}).get(
        "confirmed_pairs_sha256"
    )
    r622_pairs = ((r622.get("parameters") or {}).get("source_hashes") or {}).get(
        "confirmed_pairs_sha256"
    )
    out = {
        "kline_tree_sha256": hashes["kline_daily_enriched"],
        "v3_timeseries_tree_sha256": hashes["v3_timeseries"],
        "r621_kline_tree_sha256": r621_h.get("kline_daily_enriched"),
        "r622_kline_tree_sha256": r622_h.get("kline_daily_enriched"),
        "r621_v3_timeseries_tree_sha256": r621_h.get("v3_timeseries"),
        "r622_v3_timeseries_tree_sha256": r622_h.get("v3_timeseries"),
        "confirmed_pairs_sha256": pairs_hash,
        "r621_confirmed_pairs_sha256": r621_pairs,
        "r622_confirmed_pairs_sha256": r622_pairs,
        "expected_kline_tree_sha256": EXPECTED_KLINE_TREE,
        "expected_v3_timeseries_tree_sha256": EXPECTED_V3_TREE,
        "expected_confirmed_pairs_sha256": EXPECTED_PAIRS_HASH,
    }
    out["kline_tree_match"] = (
        out["kline_tree_sha256"]
        == out["r621_kline_tree_sha256"]
        == out["r622_kline_tree_sha256"]
        == EXPECTED_KLINE_TREE
    )
    out["v3_timeseries_tree_match"] = (
        out["v3_timeseries_tree_sha256"]
        == out["r621_v3_timeseries_tree_sha256"]
        == out["r622_v3_timeseries_tree_sha256"]
        == EXPECTED_V3_TREE
    )
    out["confirmed_pairs_match"] = (
        out["confirmed_pairs_sha256"]
        == out["r621_confirmed_pairs_sha256"]
        == out["r622_confirmed_pairs_sha256"]
        == EXPECTED_PAIRS_HASH
    )
    out["pass"] = bool(
        out["kline_tree_match"]
        and out["v3_timeseries_tree_match"]
        and out["confirmed_pairs_match"]
    )
    return out


def _r622_baseline_expected() -> dict[str, Any]:
    verify_sidecar(R622_RESULT)
    payload = json.loads(R622_RESULT.read_text(encoding="utf-8"))
    if payload.get("research_id") != "R622":
        raise RuntimeError("R623 comparison source is not R622")
    rows = payload["metrics"]["table"]
    baseline = next(row for row in rows if row["variant_id"] == "full_baseline")
    return {
        "result_sha256": sha256(R622_RESULT),
        "main": {
            window: {
                "2x": float(baseline[window]["excess_hs300_annual"]),
                "3x": float(baseline["stress_3x"][window]["excess_hs300_annual"]),
            }
            for window in WINDOWS
        },
        "subperiods": {
            name: float(baseline["subperiods"][name]["excess_hs300_annual"])
            for name in SUBPERIODS
        },
    }


def _r622_baseline_check(
    baseline: dict[str, Any], expected: dict[str, Any]
) -> dict[str, Any]:
    max_abs_delta = 0.0
    windows: dict[str, dict[str, Any]] = {}
    for window in WINDOWS:
        windows[window] = {}
        for cost in COSTS:
            current = float(
                baseline["windows"][window][cost]["excess_hs300_annual"]
            )
            reference = float(expected["main"][window][cost])
            delta = current - reference
            max_abs_delta = max(max_abs_delta, abs(delta))
            windows[window][cost] = {
                "r622_excess_hs300_annual": reference,
                "r623_excess_hs300_annual": current,
                "delta": round(delta, 12),
            }
    subperiods: dict[str, Any] = {}
    for name in SUBPERIODS:
        current = float(
            baseline["subperiods"][name]["excess_hs300_annual"]
        )
        reference = float(expected["subperiods"][name])
        delta = current - reference
        max_abs_delta = max(max_abs_delta, abs(delta))
        subperiods[name] = {
            "r622_excess_hs300_annual": reference,
            "r623_excess_hs300_annual": current,
            "delta": round(delta, 12),
        }
    return {
        "pass": max_abs_delta < R622_REPRODUCTION_TOLERANCE,
        "max_abs_delta": round(max_abs_delta, 12),
        "tolerance": R622_REPRODUCTION_TOLERANCE,
        "r622_result_sha256": expected["result_sha256"],
        "windows": windows,
        "subperiods": subperiods,
    }


def _standard_validation_declaration() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "suite_version": "v1",
        "gbm": {
            "required": False,
            "status": "not_applicable",
            "reason": (
                "R623 是纯历史 PIT 的聚合函数形式诊断，不生成合成行情压力或 GBM 结论。"
            ),
        },
        "parameter_mc": {
            "required": False,
            "status": "not_applicable",
            "reason": "预注册固定 5 variant 聚合形式对比，非参数搜索",
        },
        "artifacts": [],
    }


def _known_limits() -> list[str]:
    return [
        "R623 是 diagnostic_simulation，不是 project_formal 证据，不是策略准入、交易建议或可生产策略。",
        "本轮探索性网格用 BH family=4 控多重比较；validation/recent 仅作非劣下界，不设改善上限。",
        "即使 primary 通过全部 8 条预注册 gate，它也只是同一段历史样本上的聚合形式网格最优，不是独立 OOS；不得据此升级 active/生产或生成执行输出。",
        "R578/R618/R619/R620/R621/R622 与 R623 共用同一段历史价格路径；train/validation/recent 不是独立样本外验证。",
        "5 个子时段为独立重跑窗口，起始持仓与预热状态和连续全窗口不同，不能与连续切片收益直接混用。",
        "防御性 beta 是把 train/validation/recent 三个独立窗口的 2x 日超额与 HS300 日收益拼接后做 NW20 HAC OLS；拼接不是一条连续权益曲线，仅作近似复核。",
        "73 对来自 R577A 在同一历史因子与宏观样本上的确认结果，不是独立 OOS；BH q 只用于研究筛选，不构成 active 准入。",
        "HS300 成分与行业历史是重建代理，不是严格交易所 vintage PIT；存在幸存者偏差与重建偏差。",
        "R623 保留 R578 的 null-as-zero 投票、完整 factor-pair 分母、rank percentile、FACTOR_DIRECTIONS 与 fallback 全 13 因子等权；唯一变化是 support 到 factor weight 的映射。",
        "仅报告 2x 主成本与 3x 压力；没有 5x、容量、冲击成本或流动性结论。",
        "2026-11-05 为冻结 PIT 终点；不进行前向采集、同步、定时任务、网络抓取或生产输出。",
    ]


def _hac_ols_beta(
    excess_returns: dict[str, float],
    index_returns: dict[str, float],
    *,
    lag: int = NW_LAG,
) -> dict[str, Any]:
    """R620-style OLS of daily excess on HS300 with Bartlett Newey-West HAC."""
    days = sorted(set(excess_returns).intersection(index_returns))
    n = len(days)
    if n <= lag + 2 or n < 3:
        return {
            "status": "insufficient_observations",
            "observations": n,
            "newey_west_lag": lag,
            "beta": None,
            "beta_newey_west_t": None,
            "beta_p_two_sided": None,
            "beta_p_one_sided_negative": None,
            "beta_significantly_negative": False,
            "alpha_daily": None,
            "alpha_annualized": None,
            "alpha_newey_west_t": None,
            "alpha_p_two_sided": None,
            "r_squared": None,
            "defense_status": "unknown",
            "defense_attenuated": None,
        }
    y = np.asarray([float(excess_returns[day]) for day in days], dtype=np.float64)
    x = np.asarray([float(index_returns[day]) for day in days], dtype=np.float64)
    if not np.all(np.isfinite(y)) or not np.all(np.isfinite(x)):
        raise RuntimeError("R623 HAC regression received non-finite returns")
    if float(np.var(x)) <= 0.0:
        raise RuntimeError("R623 HAC regression index variance is zero")
    design = np.column_stack([np.ones(n, dtype=np.float64), x])
    xtx = design.T @ design
    try:
        inv_xtx = np.linalg.inv(xtx)
    except np.linalg.LinAlgError as exc:
        raise RuntimeError("R623 HAC regression design matrix is singular") from exc
    coef = inv_xtx @ design.T @ y
    residuals = y - design @ coef
    scores = design * residuals[:, None]
    meat = scores.T @ scores
    for lag_i in range(1, lag + 1):
        weight = 1.0 - lag_i / (lag + 1.0)
        left = scores[lag_i:].T @ scores[:-lag_i]
        meat += weight * (left + left.T)
    covariance = inv_xtx @ meat @ inv_xtx
    se_alpha = float(math.sqrt(max(float(covariance[0, 0]), 0.0)))
    se_beta = float(math.sqrt(max(float(covariance[1, 1]), 0.0)))
    alpha = float(coef[0])
    beta = float(coef[1])
    if se_beta == 0.0:
        raise RuntimeError("R623 HAC regression beta standard error is zero")
    alpha_t = alpha / se_alpha if se_alpha > 0.0 else None
    beta_t = beta / se_beta
    beta_p_two = math.erfc(abs(beta_t) / math.sqrt(2.0))
    beta_p_negative = (
        0.5 * math.erfc(beta_t / math.sqrt(2.0)) if beta < 0.0 else 1.0
    )
    alpha_p_two = (
        math.erfc(abs(alpha_t) / math.sqrt(2.0)) if alpha_t is not None else None
    )
    ss_res = float(np.sum(residuals**2))
    ss_tot = float(np.sum((y - float(np.mean(y))) ** 2))
    r_squared = 1.0 - ss_res / ss_tot if ss_tot > 0.0 else None
    significant = bool(beta < 0.0 and beta_p_two < BETA_ALPHA)
    if beta >= BETA_NEAR_ZERO:
        defense_status = "near_zero_or_positive"
    elif significant:
        defense_status = "negative_significant"
    else:
        defense_status = "negative_not_significant"
    return {
        "status": "ok",
        "observations": n,
        "newey_west_lag": lag,
        "beta": round(beta, 10),
        "beta_newey_west_t": round(beta_t, 8),
        "beta_p_two_sided": round(beta_p_two, 10),
        "beta_p_one_sided_negative": round(beta_p_negative, 10),
        "beta_significantly_negative": significant,
        "alpha_daily": round(alpha, 12),
        "alpha_annualized": round(alpha * 252.0, 12),
        "alpha_newey_west_t": round(alpha_t, 8) if alpha_t is not None else None,
        "alpha_p_two_sided": round(alpha_p_two, 10) if alpha_p_two is not None else None,
        "r_squared": round(r_squared, 10) if r_squared is not None else None,
        "defense_status": defense_status,
        "defense_attenuated": bool(beta >= BETA_NEAR_ZERO),
    }


def _period_metrics(
    run: dict[str, Any],
    hs300: dict[str, float],
    equal_weight: dict[str, float],
) -> dict[str, Any]:
    r554 = _load_module("research_r554_industry_neutral_confirmation")
    r578 = _load_module("research_r578_macro_gated_portfolio")
    comparison = r554._period_comparison(run, hs300, equal_weight)
    observations = int(comparison["returns_observations"])
    annual_excess = r578._annualize(float(comparison["excess_hs300"]), observations)
    strategy_daily = r554._curve_returns(run["curve"])
    excess_daily = {
        day: strategy_daily[day] - hs300[day]
        for day in sorted(set(strategy_daily).intersection(hs300))
    }
    beta = _hac_ols_beta(excess_daily, hs300)
    return {
        "comparison": comparison,
        "excess_hs300_annual": round(float(annual_excess), 8),
        "strategy_daily": strategy_daily,
        "excess_daily": excess_daily,
        "beta": beta,
    }


def _daily_returns(curve: list[dict[str, Any]]) -> dict[str, float]:
    r554 = _load_module("research_r554_industry_neutral_confirmation")
    return r554._curve_returns(curve)


def _difference_stats(
    candidate: dict[str, float],
    baseline: dict[str, float],
) -> dict[str, Any]:
    dates = sorted(set(candidate).intersection(baseline))
    if len(dates) < 3:
        return {
            "observations": len(dates),
            "mean_daily_difference": None,
            "newey_west_t": None,
            "p_value": None,
            "p_two_sided": None,
            "p_one_sided_positive": None,
            "correlation": None,
        }
    diff = [candidate[day] - baseline[day] for day in dates]
    candidate_values = np.asarray([candidate[day] for day in dates], dtype=np.float64)
    baseline_values = np.asarray([baseline[day] for day in dates], dtype=np.float64)
    nw = stats_v2.newey_west_t(diff, lag=NW_LAG)
    if nw is None:
        t_stat = None
        p_two_sided = 1.0
        p_one_sided_positive = 1.0
    else:
        t_stat, _mean, _se = nw
        p_two_sided = float(2.0 * (1.0 - statistics.NormalDist().cdf(abs(t_stat))))
        p_one_sided_positive = float(1.0 - statistics.NormalDist().cdf(t_stat))
        t_stat = float(t_stat)
    if np.std(candidate_values) == 0.0 or np.std(baseline_values) == 0.0:
        correlation = None
    else:
        correlation = float(np.corrcoef(candidate_values, baseline_values)[0, 1])
    return {
        "observations": len(dates),
        "mean_daily_difference": round(float(np.mean(diff)), 12),
        "newey_west_t": round(t_stat, 8) if t_stat is not None else None,
        "p_value": round(p_two_sided, 8),
        "p_two_sided": round(p_two_sided, 8),
        "p_one_sided_positive": round(p_one_sided_positive, 8),
        "correlation": round(correlation, 8) if correlation is not None else None,
    }


def _compact_run(
    run: dict[str, Any],
    *,
    window: str,
    cost: str,
    metrics: dict[str, Any],
    daily_returns: dict[str, float],
    baseline_daily_returns: dict[str, float] | None,
) -> dict[str, Any]:
    return {
        "window": window,
        "cost": cost,
        "start": run["start"],
        "end": run["end"],
        "strategy_return": metrics["comparison"]["strategy_return"],
        "hs300_return": metrics["comparison"]["hs300_return"],
        "equal_weight_hs300_return": metrics["comparison"]["equal_weight_hs300_return"],
        "excess_hs300_total": metrics["comparison"]["excess_hs300"],
        "excess_equal_weight": metrics["comparison"]["excess_equal_weight"],
        "excess_hs300_annual": metrics["excess_hs300_annual"],
        "returns_observations": metrics["comparison"]["returns_observations"],
        "annual_return": run["stats"].get("annual_return"),
        "sharpe": run["stats"].get("sharpe"),
        "max_drawdown": run["stats"].get("max_drawdown"),
        "stats": run["stats"],
        "trade_count": run["trade_count"],
        "beta": metrics["beta"],
        "daily_vs_baseline": (
            _difference_stats(daily_returns, baseline_daily_returns)
            if baseline_daily_returns is not None
            else {
                "observations": len(daily_returns),
                "mean_daily_difference": 0.0,
                "newey_west_t": None,
                "p_value": None,
                "p_two_sided": None,
                "p_one_sided_positive": None,
                "correlation": 1.0,
            }
        ),
        "formal_evidence": run["formal_evidence"],
        "daily_returns_sha256": bytes_sha256(
            _canonical(
                {day: round(value, 15) for day, value in sorted(daily_returns.items())}
            )
        ),
    }


def _compact_subperiod_run(
    run: dict[str, Any],
    *,
    subperiod: str,
    cost: str,
    metrics: dict[str, Any],
) -> dict[str, Any]:
    return {
        "subperiod": subperiod,
        "cost": cost,
        "start": run["start"],
        "end": run["end"],
        "strategy_return": metrics["comparison"]["strategy_return"],
        "hs300_return": metrics["comparison"]["hs300_return"],
        "equal_weight_hs300_return": metrics["comparison"]["equal_weight_hs300_return"],
        "excess_hs300_total": metrics["comparison"]["excess_hs300"],
        "excess_equal_weight": metrics["comparison"]["excess_equal_weight"],
        "excess_hs300_annual": metrics["excess_hs300_annual"],
        "returns_observations": metrics["comparison"]["returns_observations"],
        "annual_return": run["stats"].get("annual_return"),
        "sharpe": run["stats"].get("sharpe"),
        "max_drawdown": run["stats"].get("max_drawdown"),
        "stats": run["stats"],
        "trade_count": run["trade_count"],
        "beta": metrics["beta"],
        "formal_evidence": run["formal_evidence"],
        "daily_returns_sha256": bytes_sha256(
            _canonical(
                {
                    day: round(value, 15)
                    for day, value in sorted(metrics["strategy_daily"].items())
                }
            )
        ),
    }


def _run_variant_windows(
    *,
    variant: dict[str, Any],
    panel: pl.DataFrame,
    coverage: dict[str, Any],
    runtime: dict[str, Any],
    service: Any,
    hs300: dict[str, float],
    equal_weight: dict[str, float],
    baseline_daily: dict[tuple[str, str], dict[str, float]] | None,
) -> tuple[dict[str, Any], dict[tuple[str, str], dict[str, float]]]:
    r578 = _load_module("research_r578_macro_gated_portfolio")
    rows: dict[str, Any] = {}
    raw_daily: dict[tuple[str, str], dict[str, float]] = {}
    for window, (start, end) in WINDOWS.items():
        print(
            f"[R623] main {variant['variant_id']} {window} {PRIMARY_COST},{STRESS_COST}",
            flush=True,
        )
        prepared = r578._prepare(runtime, service, panel, start, end)
        for cost in COSTS:
            run = r578._run_window(
                runtime,
                service,
                prepared,
                score_field="score",
                sizing="equal",
                start=start,
                end=end,
                cost_label=cost,
                label=f"r623_{variant['variant_id']}_{window}_{cost}",
            )
            metrics = _period_metrics(run, hs300, equal_weight)
            returns = _daily_returns(run["curve"])
            reference_daily = (
                baseline_daily.get((window, cost)) if baseline_daily is not None else None
            )
            rows.setdefault(window, {})[cost] = _compact_run(
                run,
                window=window,
                cost=cost,
                metrics=metrics,
                daily_returns=returns,
                baseline_daily_returns=reference_daily,
            )
            raw_daily[(window, cost)] = returns
            del run
        del prepared
    return {
        "variant_id": variant["variant_id"],
        "formula": variant["formula"],
        "description": variant["description"],
        "is_baseline": variant["is_baseline"],
        "order": variant["order"],
        "pair_count": variant["pair_count"],
        "pairs_sha256": variant["pairs_sha256"],
        "coverage": coverage,
        "windows": rows,
    }, raw_daily


def _run_subperiod_variant(
    *,
    variant: dict[str, Any],
    panel: pl.DataFrame,
    coverage: dict[str, Any],
    runtime: dict[str, Any],
    service: Any,
    hs300: dict[str, float],
    equal_weight: dict[str, float],
) -> dict[str, Any]:
    r578 = _load_module("research_r578_macro_gated_portfolio")
    rows: dict[str, Any] = {}
    for subperiod, (start, end) in SUBPERIODS.items():
        print(
            f"[R623] subperiod {variant['variant_id']} {subperiod} {PRIMARY_COST}",
            flush=True,
        )
        prepared = r578._prepare(runtime, service, panel, start, end)
        run = r578._run_window(
            runtime,
            service,
            prepared,
            score_field="score",
            sizing="equal",
            start=start,
            end=end,
            cost_label=PRIMARY_COST,
            label=f"r623_{variant['variant_id']}_{subperiod}_{PRIMARY_COST}",
        )
        metrics = _period_metrics(run, hs300, equal_weight)
        rows[subperiod] = _compact_subperiod_run(
            run,
            subperiod=subperiod,
            cost=PRIMARY_COST,
            metrics=metrics,
        )
        del run, prepared
    return {
        "variant_id": variant["variant_id"],
        "formula": variant["formula"],
        "is_baseline": variant["is_baseline"],
        "coverage": coverage,
        "subperiods": rows,
    }


def _pooled_beta(
    raw_daily: dict[tuple[str, str], dict[str, float]],
    hs300: dict[str, float],
) -> dict[str, Any]:
    excess: dict[str, float] = {}
    index: dict[str, float] = {}
    for (window, cost), returns in raw_daily.items():
        if cost != PRIMARY_COST:
            continue
        for day, value in returns.items():
            if day in hs300:
                excess[day] = float(value) - float(hs300[day])
                index[day] = float(hs300[day])
    return _hac_ols_beta(excess, index)


def _variant_summary_row(
    variant_result: dict[str, Any],
    baseline: dict[str, Any],
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "variant_id": variant_result["variant_id"],
        "formula": variant_result["formula"],
        "description": variant_result["description"],
        "is_baseline": variant_result["is_baseline"],
        "order": variant_result["order"],
        "pair_count": variant_result["pair_count"],
        "pairs_sha256": variant_result["pairs_sha256"],
        "coverage": variant_result["coverage"],
        "beta_pooled": variant_result["beta_pooled"],
    }
    windows: dict[str, dict[str, Any]] = {}
    for cost in COSTS:
        windows[cost] = {}
        for window in WINDOWS:
            current = variant_result["windows"][window][cost]
            base = baseline["windows"][window][cost]
            windows[cost][window] = {
                "excess_hs300_annual": current["excess_hs300_annual"],
                "excess_hs300_total": current["excess_hs300_total"],
                "delta_vs_baseline": round(
                    float(current["excess_hs300_annual"])
                    - float(base["excess_hs300_annual"]),
                    8,
                ),
                "strategy_return": current["strategy_return"],
                "hs300_return": current["hs300_return"],
                "returns_observations": current["returns_observations"],
                "annual_return": current["annual_return"],
                "sharpe": current["sharpe"],
                "max_drawdown": current["max_drawdown"],
                "trade_count": current["trade_count"],
                "beta": current["beta"],
                "daily_difference": current["daily_vs_baseline"],
            }
    row["windows"] = windows
    row["subperiods"] = variant_result["subperiods"]
    row["subperiod_positive_count"] = sum(
        1
        for item in variant_result["subperiods"].values()
        if float(item["excess_hs300_annual"]) > 0.0
    )
    return row


def _select_primary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    baseline = next(row for row in rows if row["is_baseline"])
    nonbaseline = [row for row in rows if not row["is_baseline"]]
    if len(nonbaseline) != EXPECTED_BH_FAMILY:
        raise RuntimeError(
            f"R623 BH family must be four non-baseline forms, got {len(nonbaseline)}"
        )
    p_values = [
        row["windows"][PRIMARY_COST]["train"]["daily_difference"].get(
            "p_one_sided_positive"
        )
        for row in nonbaseline
    ]
    q_values = stats_v2.bh_fdr_qvalues(p_values)
    for row, p_value, q_value in zip(nonbaseline, p_values, q_values, strict=True):
        train = row["windows"][PRIMARY_COST]["train"]
        validation = row["windows"][PRIMARY_COST]["validation"]
        recent = row["windows"][PRIMARY_COST]["recent"]
        stress_train = row["windows"][STRESS_COST]["train"]
        validation_floor = (
            float(baseline["windows"][PRIMARY_COST]["validation"]["excess_hs300_annual"])
            - NON_INFERIORITY_MARGIN
        )
        recent_floor = (
            float(baseline["windows"][PRIMARY_COST]["recent"]["excess_hs300_annual"])
            - NON_INFERIORITY_MARGIN
        )
        checks = {
            "train_excess_delta_gt_0": float(train["delta_vs_baseline"]) > TRAIN_DELTA_MIN,
            "train_nw20_one_sided_positive_p_le_0_05": (
                p_value is not None and float(p_value) <= TRAIN_ONE_SIDED_P_MAX
            ),
            "bh_q_le_0_20": q_value is not None and float(q_value) <= BH_Q_MAX,
            "validation_excess_ge_baseline_minus_0_005": (
                float(validation["excess_hs300_annual"]) >= validation_floor
            ),
            "recent_excess_ge_baseline_minus_0_005": (
                float(recent["excess_hs300_annual"]) >= recent_floor
            ),
            "defensive_beta_significantly_negative": bool(
                row["beta_pooled"].get("beta_significantly_negative")
            ),
            "stress_3x_train_excess_delta_ge_0": (
                float(stress_train["delta_vs_baseline"]) >= 0.0
            ),
            "subperiod_positive_count_ge_4_of_5": (
                int(row["subperiod_positive_count"]) >= SUBPERIOD_POSITIVE_MIN
            ),
        }
        row["bh_p_value_one_sided_positive"] = p_value
        row["bh_q_value"] = q_value
        row["validation_floor"] = round(validation_floor, 8)
        row["recent_floor"] = round(recent_floor, 8)
        row["selection_checks"] = checks
        row["candidate"] = all(checks.values())
        row["candidate_failed"] = [
            name for name, passed in checks.items() if not passed
        ]
    baseline["candidate"] = False
    baseline["candidate_failed"] = []
    candidates = [row for row in nonbaseline if row["candidate"]]
    candidates.sort(
        key=lambda row: (
            -float(row["windows"][PRIMARY_COST]["train"]["excess_hs300_annual"]),
            float(row["bh_p_value_one_sided_positive"])
            if row["bh_p_value_one_sided_positive"] is not None
            else 1.0,
            int(row["order"]),
        )
    )
    primary = candidates[0] if candidates else None
    primary_payload = None
    if primary is not None:
        train = primary["windows"][PRIMARY_COST]["train"]
        validation = primary["windows"][PRIMARY_COST]["validation"]
        recent = primary["windows"][PRIMARY_COST]["recent"]
        primary_payload = {
            "variant_id": primary["variant_id"],
            "formula": primary["formula"],
            "train_excess_hs300_annual": train["excess_hs300_annual"],
            "train_delta_vs_baseline": train["delta_vs_baseline"],
            "train_nw20_one_sided_positive_p": primary["bh_p_value_one_sided_positive"],
            "train_nw20_two_sided_p": train["daily_difference"].get("p_two_sided"),
            "bh_q": primary["bh_q_value"],
            "validation_excess_hs300_annual": validation["excess_hs300_annual"],
            "recent_excess_hs300_annual": recent["excess_hs300_annual"],
            "beta_pooled": primary["beta_pooled"],
            "stress_3x_train_delta_vs_baseline": primary["windows"][STRESS_COST][
                "train"
            ]["delta_vs_baseline"],
            "subperiod_positive_count": primary["subperiod_positive_count"],
            "selection_checks": primary["selection_checks"],
        }
    return {
        "bh_family_size": len(nonbaseline),
        "bh_family": [row["variant_id"] for row in nonbaseline],
        "p_values_one_sided_positive": {
            row["variant_id"]: row.get("bh_p_value_one_sided_positive")
            for row in nonbaseline
        },
        "q_values": {
            row["variant_id"]: row.get("bh_q_value") for row in nonbaseline
        },
        "candidates": [row["variant_id"] for row in candidates],
        "primary": primary_payload,
        "research_gate_conclusion": (
            "admitted_for_research" if primary_payload is not None else "rejected"
        ),
        "rule": (
            "All eight frozen gates must pass: train 2x excess delta > 0; train "
            "NW20 one-sided positive p <= 0.05; BH q over four non-baseline forms "
            "<= 0.20; validation and recent 2x excess >= baseline - 0.005; pooled "
            "2x defensive beta significantly < 0 at two-sided 5%; 3x train excess "
            "delta >= 0; at least 4/5 subperiods with positive absolute HS300 excess. "
            "Multiple candidates rank by train excess descending, then train p and "
            "frozen variant order."
        ),
    }


def scientific_design(
    *,
    pairs: list[dict[str, Any]] | None = None,
    variants: list[dict[str, Any]] | None = None,
    root: Path = ROOT,
) -> dict[str, Any]:
    pairs = pairs if pairs is not None else _load_base_pairs(root)
    variants = variants if variants is not None else variant_definitions(pairs, root)
    hashes = _input_hashes(root)
    source_hashes = {
        "r578_result_sha256": hashes["r578_result"],
        "r578_preregistration_sha256": hashes["r578_preregistration"],
        "r578_runner_sha256": hashes["r578_runner"],
        "r618_result_sha256": hashes["r618_result"],
        "r618_preregistration_sha256": hashes["r618_preregistration"],
        "r618_runner_sha256": hashes["r618_runner"],
        "r619_result_sha256": hashes["r619_result"],
        "r619_preregistration_sha256": hashes["r619_preregistration"],
        "r619_runner_sha256": hashes["r619_runner"],
        "r620_t53b_result_sha256": hashes["r620_t53b_result"],
        "r620_t53b_preregistration_sha256": hashes["r620_t53b_preregistration"],
        "r620_t53b_runner_sha256": hashes["r620_t53b_runner"],
        "r621_result_sha256": hashes["r621_result"],
        "r621_preregistration_sha256": hashes["r621_preregistration"],
        "r621_runner_sha256": hashes["r621_runner"],
        "r622_result_sha256": hashes["r622_result"],
        "r622_preregistration_sha256": hashes["r622_preregistration"],
        "r622_runner_sha256": hashes["r622_runner"],
        "r577a_result_sha256": hashes["r577a_result"],
        "r577a_preregistration_sha256": hashes["r577a_preregistration"],
        "r577a_runner_sha256": hashes["r577a_runner"],
        "confirmed_pairs_sha256": confirmed_pair_hash(pairs),
        "kline_daily_enriched_tree_sha256": hashes["kline_daily_enriched"],
        "v3_timeseries_tree_sha256": hashes["v3_timeseries"],
    }
    gates = {
        "gate_id_1": "train 2x excess_hs300_annual delta vs binary_equal > 0",
        "gate_id_2": "train NW20 daily-return difference one-sided positive p <= 0.05",
        "gate_id_3": "Benjamini-Hochberg q over four non-baseline forms <= 0.20",
        "gate_id_4": "validation 2x excess >= binary_equal validation excess - 0.005 (no improvement cap)",
        "gate_id_5": "recent 2x excess >= binary_equal recent excess - 0.005 (no improvement cap)",
        "gate_id_6": "pooled 2x defensive beta < 0 with two-sided p < 0.05",
        "gate_id_7": "3x train excess delta vs binary_equal >= 0",
        "gate_id_8": "at least 4 of 5 independent subperiods with positive absolute HS300 excess",
    }
    return {
        "question": (
            "R578 的二值 support 门控加等权是否优于四种保留 support 梯度信息的连续加权形式？"
        ),
        "hypothesis": (
            "若任一连续 support 加权形式在 train 产生显著正向日收益差、"
            "validation/recent 不劣于 baseline 0.5pp、3x train 不劣、防御性 beta 仍显著为负，"
            "并在至少 4/5 子时段保持正 HS300 超额，则该聚合形式在冻结历史样本上优于二值等权；"
            "否则二值等权未被四种连续加权超越。"
        ),
        "source_research_ids": ["R578", "R618", "R619", "R620", "R621", "R622"],
        "source_hashes": source_hashes,
        "method": (
            "复用 R578 load_confirmed_pairs/_prepare/_run_window 与 scoring universe；"
            "单独重建同一 rank percentile、null-as-zero votes、support 和 _n_active(支持度>=0.5)；"
            "base fallback 条件 _n_active<2 时全部 13 因子 weight=1，score=rank percentile 等权均值；"
            "非 fallback 时仅改变 support->factor weight 映射。所有 variant 保留完整 73 pair。"
            "连续形式在 rank 非空且 weight>0 的因子分母为零时 score=null；"
            "binary_equal 保留 R578 原始 0/0-to-NaN 边界语义以保证发布基线逐值一致。"
        ),
        "variants": variants,
        "variant_count": len(variants),
        "pair_count": len(pairs),
        "pairs_sha256": confirmed_pair_hash(pairs),
        "factor_count": len({str(row["factor_id"]) for row in pairs}),
        "windows": {
            name: {"start": str(start), "end": str(end)}
            for name, (start, end) in WINDOWS.items()
        },
        "subperiods": {
            name: {"start": str(start), "end": str(end)}
            for name, (start, end) in SUBPERIODS.items()
        },
        "pit_end": str(WINDOWS["recent"][1]),
        "costs": list(COSTS),
        "run_policy": {
            "main_runs": EXPECTED_MAIN_RUNS,
            "subperiod_runs": EXPECTED_SUBPERIOD_RUNS,
            "total_runs": EXPECTED_TOTAL_RUNS,
            "main_grid": "5 variants x 3 windows x 2 costs",
            "subperiod_grid": "5 variants x 5 subperiods x 2x only",
            "matching": "open_t+1",
            "sizing": "equal",
            "leverage": "none",
            "max_exposure_pct": 1.0,
            "max_positions": 10,
            "max_hold_days": 60,
            "industry_cap": 3,
            "stop_loss": -0.12,
        },
        "statistics": {
            "excess_metric": (
                "R554._period_comparison arithmetic excess = strategy total return - "
                "HS300 total return; annualize with R578._annualize"
            ),
            "daily_difference": (
                "candidate 2x daily strategy return - binary_equal 2x daily strategy return "
                "on aligned dates; NW20 Bartlett HAC t statistic; one-sided positive p "
                "is P(T>=t), two-sided p is 2*P(T>=|t|), and Pearson correlation is reported"
            ),
            "newey_west_lag": NW_LAG,
            "defensive_beta": (
                "OLS daily 2x excess on HS300 daily return with NW20 Bartlett HAC covariance; "
                "pooled beta concatenates train/validation/recent independent-window daily pairs"
            ),
            "beta_significant_rule": "beta < 0 and two-sided normal p < 0.05",
            "beta_near_zero_threshold": BETA_NEAR_ZERO,
            "subperiod_positive_rule": (
                "count of five independent 2x subperiods with absolute "
                "excess_hs300_annual > 0; gate requires at least 4/5"
            ),
        },
        "selection_rule": {
            "family": "4 non-baseline forms; binary_equal is excluded from BH",
            "family_size": EXPECTED_BH_FAMILY,
            "multiple_comparison": "Benjamini-Hochberg over four one-sided positive train p-values",
            "gates": gates,
            "primary_rule": (
                "Among candidates passing all eight gates, select highest train 2x "
                "excess_hs300_annual; tie-break lower one-sided p, then frozen variant order."
            ),
            "validation_role": (
                "Non-inferiority lower bound only: >= baseline - 0.005. "
                "No upper improvement cap; a materially better validation result remains eligible."
            ),
            "recent_role": (
                "Non-inferiority lower bound only: >= baseline - 0.005. "
                "No upper improvement cap; publication/recent is not used to add or remove gates."
            ),
            "rejection_rule": (
                "If no non-baseline form passes all eight gates, conclusion=rejected and "
                "report exactly: 二值等权未被 4 种连续加权超越"
            ),
        },
        "standard_validation": _standard_validation_declaration(),
        "gates": {
            "expected_main_runs": EXPECTED_MAIN_RUNS,
            "expected_subperiod_runs": EXPECTED_SUBPERIOD_RUNS,
            "expected_total_runs": EXPECTED_TOTAL_RUNS,
            "expected_variant_count": EXPECTED_VARIANTS,
            "bh_family_size": EXPECTED_BH_FAMILY,
            "baseline_score_tolerance": BASELINE_TOLERANCE,
            "r622_reproduction_tolerance": R622_REPRODUCTION_TOLERANCE,
            "train_delta_min": TRAIN_DELTA_MIN,
            "train_one_sided_p_max": TRAIN_ONE_SIDED_P_MAX,
            "bh_q_max": BH_Q_MAX,
            "non_inferiority_margin": NON_INFERIORITY_MARGIN,
            "subperiod_positive_min": SUBPERIOD_POSITIVE_MIN,
            "beta_alpha": BETA_ALPHA,
            "diagnostic_only": True,
            "known_limits": _known_limits(),
        },
        "output_policy": dict(OUTPUT_POLICY),
    }


def freeze_preregistration(root: Path = ROOT) -> Path:
    root = Path(root)
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        raise FileExistsError(PREREG)
    pairs = _load_base_pairs(root)
    variants = variant_definitions(pairs, root)
    hashes = _input_hashes(root)
    if hashes["kline_daily_enriched"] != EXPECTED_KLINE_TREE:
        raise RuntimeError("R623 KLINE tree hash mismatch")
    if hashes["v3_timeseries"] != EXPECTED_V3_TREE:
        raise RuntimeError("R623 v3 tree hash mismatch")
    if confirmed_pair_hash(pairs) != EXPECTED_PAIRS_HASH:
        raise RuntimeError("R623 confirmed pair hash mismatch")
    snapshot = _snapshot_comparability(root, hashes, pairs)
    if not snapshot["pass"]:
        raise RuntimeError(f"R623 snapshot comparability failed: {snapshot}")
    design = scientific_design(pairs=pairs, variants=variants, root=root)
    design["snapshot_comparability"] = snapshot
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": design["question"],
        "hypothesis": design["hypothesis"],
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "data_source": "project_historical_v3_v5_pit_to_2026_11_05",
        "input_hashes": hashes,
        "parameters": design,
        "sample": {
            **design["windows"],
            "subperiods": design["subperiods"],
            "pit_end": design["pit_end"],
            "membership_source": str(MEMBERSHIP.relative_to(ROOT)),
            "kline_source": str(KLINE.relative_to(ROOT)),
            "factor_source": str(V3_TIMESERIES.relative_to(ROOT)),
            "macro_source": str(V3_TIMESERIES.relative_to(ROOT)),
        },
        "execution": {
            "matching": "open_t+1",
            "cost_multiplier": 2.0,
            "cost_stress_multiplier": 3.0,
            "cost_warning_multiplier": None,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "gates": design["gates"],
        "falsification_checks": [
            "binary_equal 的 score/core_score/active_factor_count 与 R578.build_score_panel 逐值一致，max abs diff < 1e-10",
            "binary_equal 的 2x/3x 三窗口年化超额与 R622 full_baseline 同快照发布值一致（容差 1e-8）",
            "binary_equal 的五个子时段年化超额与 R622 full_baseline 发布值一致（容差 1e-8）",
            "5 个 variant 全部保留完整 73 pair，且每个 factor 均存在",
            "5 variant × 3 window × 2 cost = 30 个主 run",
            "5 variant × 5 subperiod × 2x = 25 个子时段 run；总计 55 run",
            "所有 55 个 run 的 formal evidence persistence/lookahead/execution_timing 全部通过",
            "8 条优越性 gate 对 4 个非 baseline variant 逐条独立计算并披露",
            "BH family 精确为 4 个非 baseline variant；binary_equal 不进入 BH 家族",
            "若无候选，结论必须为 rejected 并报告“二值等权未被 4 种连续加权超越”；若有候选，结果仍为 diagnostic_only",
            "validation/recent 仅作非劣下界，不设置改善上限",
            "无 active version、订单、纸面目标、生产启用、前向采集、同步、定时任务或网络抓取",
        ],
        "output_policy": design["output_policy"],
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    ResearchPreregistration.model_validate(payload)
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    _write_immutable(PREREG, raw)
    return PREREG


def _verify_binding(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    prereg_path = root / RESEARCH_PREREGISTRATION
    prereg_hash = verify_sidecar(prereg_path)
    prereg = json.loads(prereg_path.read_text(encoding="utf-8"))
    if prereg["runner_sha256"] != sha256(Path(__file__).resolve()):
        raise RuntimeError("R623 runner hash no longer matches preregistration")
    expected = _input_hashes(root)
    for name, digest in expected.items():
        if prereg["input_hashes"].get(name) != digest:
            raise RuntimeError(f"R623 input changed: {name}")
    pairs = _load_base_pairs(root)
    variants = variant_definitions(pairs, root)
    if prereg["parameters"]["variants"] != variants:
        raise RuntimeError("R623 aggregation variant definitions changed")
    if prereg["parameters"]["windows"] != {
        name: {"start": str(start), "end": str(end)}
        for name, (start, end) in WINDOWS.items()
    }:
        raise RuntimeError("R623 window definition changed")
    if prereg["parameters"]["subperiods"] != {
        name: {"start": str(start), "end": str(end)}
        for name, (start, end) in SUBPERIODS.items()
    }:
        raise RuntimeError("R623 subperiod definition changed")
    if list(prereg["parameters"].get("costs") or []) != list(COSTS):
        raise RuntimeError("R623 cost ladder changed")
    if (
        prereg["parameters"]["source_hashes"]["confirmed_pairs_sha256"]
        != confirmed_pair_hash(pairs)
    ):
        raise RuntimeError("R623 confirmed pair hash changed")
    if expected["kline_daily_enriched"] != EXPECTED_KLINE_TREE:
        raise RuntimeError("R623 KLINE tree hash mismatch")
    if expected["v3_timeseries"] != EXPECTED_V3_TREE:
        raise RuntimeError("R623 v3 tree hash mismatch")
    snapshot = _snapshot_comparability(root, expected, pairs)
    if not snapshot["pass"]:
        raise RuntimeError(f"R623 snapshot comparability failed: {snapshot}")
    stored_snapshot = prereg["parameters"].get("snapshot_comparability")
    if stored_snapshot is not None and stored_snapshot != snapshot:
        raise RuntimeError("R623 snapshot comparability declaration changed")
    return {
        "preregistration": prereg,
        "preregistration_sha256": prereg_hash,
        "pairs": pairs,
        "variants": variants,
        "snapshot_comparability": snapshot,
    }


def _execution_checks(
    *,
    variants: dict[str, Any],
    subperiods: dict[str, Any],
    score_check: dict[str, Any],
    coverage_match: bool,
    r622_check: dict[str, Any],
    snapshot: dict[str, Any],
    expected_variants: list[dict[str, Any]],
) -> dict[str, Any]:
    actual_main = sum(
        len(window)
        for variant in variants.values()
        for window in variant["windows"].values()
    )
    actual_subperiod = sum(
        len(variant["subperiods"]) for variant in subperiods.values()
    )
    formal_evidence = [
        row["formal_evidence"]
        for variant in variants.values()
        for window in variant["windows"].values()
        for row in window.values()
    ] + [
        row["formal_evidence"]
        for variant in subperiods.values()
        for row in variant["subperiods"].values()
    ]
    expected_ids = [row["variant_id"] for row in expected_variants]
    standard_check = check_standard_validation_constraints(
        _standard_validation_declaration(), research_type=RESEARCH_TYPE
    )
    checks = {
        "five_variants_complete": (
            len(variants) == EXPECTED_VARIANTS
            and set(variants) == set(expected_ids)
        ),
        "all_30_main_runs_complete": actual_main == EXPECTED_MAIN_RUNS,
        "all_25_subperiod_runs_complete": (
            actual_subperiod == EXPECTED_SUBPERIOD_RUNS
        ),
        "total_55_runs_complete": (
            actual_main + actual_subperiod == EXPECTED_TOTAL_RUNS
        ),
        "all_windows_costs_complete": all(
            set(variant["windows"]) == set(WINDOWS)
            and all(set(costs) == set(COSTS) for costs in variant["windows"].values())
            for variant in variants.values()
        ),
        "all_subperiods_complete": all(
            set(variant["subperiods"]) == set(SUBPERIODS)
            for variant in subperiods.values()
        ),
        "baseline_score_values_match_r578": bool(score_check["pass"]),
        "baseline_published_coverage_match": bool(coverage_match),
        "baseline_matches_r622_same_snapshot": bool(r622_check["pass"]),
        "all_formal_evidence_pass": (
            len(formal_evidence) == EXPECTED_TOTAL_RUNS
            and all(
                item.get("persistence") == "saved"
                and item.get("lookahead") == "passed"
                and item.get("execution_timing") == "passed"
                for item in formal_evidence
            )
        ),
        "snapshot_comparability": bool(snapshot["pass"]),
        "standard_validation_constraints_pass": bool(standard_check["pass"]),
        "output_policy_safe": OUTPUT_POLICY
        == {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }
    failed = [name for name, passed in checks.items() if not passed]
    return {
        "checks": checks,
        "failed": failed,
        "pass": not failed,
        "actual_main_runs": actual_main,
        "actual_subperiod_runs": actual_subperiod,
        "actual_total_runs": actual_main + actual_subperiod,
        "expected_main_runs": EXPECTED_MAIN_RUNS,
        "expected_subperiod_runs": EXPECTED_SUBPERIOD_RUNS,
        "expected_total_runs": EXPECTED_TOTAL_RUNS,
        "bh_family_size": EXPECTED_BH_FAMILY,
        "standard_validation_check": standard_check,
    }


def run_study(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    binding = _verify_binding(root)
    pairs = binding["pairs"]
    variant_defs = binding["variants"]
    snapshot = binding["snapshot_comparability"]

    print("[R623] build R578 reference score panel", flush=True)
    r578 = _load_module("research_r578_macro_gated_portfolio")
    reference_panel, reference_candidates, _reference_coverage = r578.build_score_panel(root)
    published_coverage = _published_r578_coverage()

    print("[R623] build R578 score basis and five aggregation panels", flush=True)
    basis = _prepare_score_basis(root)
    panels: dict[str, pl.DataFrame] = {}
    coverages: dict[str, dict[str, Any]] = {}
    for variant in variant_defs:
        panel, coverage = build_score_panel_by_formula(basis, variant)
        panels[variant["variant_id"]] = panel
        coverages[variant["variant_id"]] = coverage
    baseline_variant = next(row for row in variant_defs if row["is_baseline"])
    baseline_panel = panels[baseline_variant["variant_id"]]
    score_check = compare_score_panels(reference_panel, baseline_panel)
    score_check["published_coverage_match"] = _coverage_matches_reference(
        coverages[baseline_variant["variant_id"]], published_coverage
    )
    if not score_check["pass"]:
        raise RuntimeError(f"R623 baseline score mismatch: {score_check}")
    if not score_check["published_coverage_match"]:
        raise RuntimeError(
            "R623 baseline coverage differs from R578: "
            f"{coverages[baseline_variant['variant_id']]} vs {published_coverage}"
        )
    del reference_panel, baseline_panel

    r542 = _load_module("research_r542_recent_failure_attribution")
    r554 = _load_module("research_r554_industry_neutral_confirmation")
    runtime = r542.load_runtime(root)
    service = runtime["p5"].portfolio._service()
    hs300 = r554._load_hs300_returns(service)
    equal_weight = r554._load_equal_weight_returns(reference_candidates)

    main: dict[str, Any] = {}
    raw_daily: dict[str, dict[tuple[str, str], dict[str, float]]] = {}
    baseline_daily: dict[tuple[str, str], dict[str, float]] | None = None
    for index, variant in enumerate(variant_defs, start=1):
        print(
            f"[R623] main variant {index}/{len(variant_defs)} {variant['variant_id']}",
            flush=True,
        )
        result, daily = _run_variant_windows(
            variant=variant,
            panel=panels[variant["variant_id"]],
            coverage=coverages[variant["variant_id"]],
            runtime=runtime,
            service=service,
            hs300=hs300,
            equal_weight=equal_weight,
            baseline_daily=baseline_daily,
        )
        main[variant["variant_id"]] = result
        raw_daily[variant["variant_id"]] = daily
        if variant["is_baseline"]:
            baseline_daily = daily
    if baseline_daily is None:
        raise RuntimeError("R623 baseline daily returns are missing")

    for variant_id, result in main.items():
        result["beta_pooled"] = _pooled_beta(raw_daily[variant_id], hs300)

    print("[R623] run five subperiods for each of five variants", flush=True)
    subperiod_results: dict[str, Any] = {}
    for index, variant in enumerate(variant_defs, start=1):
        print(
            f"[R623] subperiod variant {index}/{len(variant_defs)} {variant['variant_id']}",
            flush=True,
        )
        result = _run_subperiod_variant(
            variant=variant,
            panel=panels[variant["variant_id"]],
            coverage=coverages[variant["variant_id"]],
            runtime=runtime,
            service=service,
            hs300=hs300,
            equal_weight=equal_weight,
        )
        subperiod_results[variant["variant_id"]] = result
        main[variant["variant_id"]]["subperiods"] = result["subperiods"]

    baseline_result = main[baseline_variant["variant_id"]]
    r622_check = _r622_baseline_check(baseline_result, _r622_baseline_expected())
    if not r622_check["pass"]:
        raise RuntimeError(f"R623 R622 reproduction failed: {r622_check}")

    table_list = [
        _variant_summary_row(main[variant["variant_id"]], baseline_result)
        for variant in variant_defs
    ]
    table_list.sort(key=lambda row: int(row["order"]))
    selection = _select_primary(table_list)
    execution = _execution_checks(
        variants=main,
        subperiods=subperiod_results,
        score_check=score_check,
        coverage_match=score_check["published_coverage_match"],
        r622_check=r622_check,
        snapshot=snapshot,
        expected_variants=variant_defs,
    )
    if not execution["pass"]:
        raise RuntimeError(f"R623 execution integrity failed: {execution['failed']}")

    conclusion = (
        "diagnostic_only"
        if selection["research_gate_conclusion"] == "admitted_for_research"
        else "rejected"
    )
    negative: list[str] = []
    if selection["primary"] is None:
        negative.append("二值等权未被 4 种连续加权超越")
        for row in table_list:
            if row["is_baseline"] or row["candidate"]:
                continue
            negative.append(
                f"{row['variant_id']} 未通过：{', '.join(row['candidate_failed'])}"
            )
    else:
        negative.append(
            "primary 只是同一段历史样本上的 5 种聚合形式网格最优，不是独立 OOS；"
            "不得升级 active/生产。"
        )
    negative.extend(
        [
            "R623 不改变 R578 的既有研究状态。",
            "No active version, orders, paper target, production enablement, forward "
            "collection, synchronization, scheduler, or network fetch.",
        ]
    )

    design = scientific_design(pairs=pairs, variants=variant_defs, root=root)
    design["snapshot_comparability"] = snapshot
    baseline_consistency = {
        "score_check": score_check,
        "reference": "R578.build_score_panel",
        "baseline_coverage": coverages[baseline_variant["variant_id"]],
        "published_r578_coverage": published_coverage,
        "variant_coverages": coverages,
        "r622_reproduction": r622_check,
        "snapshot_comparability": snapshot,
    }
    gate_results = {
        "pass": bool(
            execution["pass"]
            and selection["research_gate_conclusion"] == "admitted_for_research"
        ),
        "execution_pass": bool(execution["pass"]),
        "research_gate_conclusion": selection["research_gate_conclusion"],
        "checks": execution["checks"],
        "failed": execution["failed"],
        "actual_main_runs": execution["actual_main_runs"],
        "actual_subperiod_runs": execution["actual_subperiod_runs"],
        "actual_total_runs": execution["actual_total_runs"],
        "expected_main_runs": execution["expected_main_runs"],
        "expected_subperiod_runs": execution["expected_subperiod_runs"],
        "expected_total_runs": execution["expected_total_runs"],
        "bh_family_size": selection["bh_family_size"],
        "primary_variant_id": (
            selection["primary"]["variant_id"] if selection["primary"] else None
        ),
        "selection_rule": selection["rule"],
        "eight_gate_results": {
            row["variant_id"]: row.get("selection_checks", {})
            for row in table_list
            if not row["is_baseline"]
        },
    }
    metrics = {
        "design": design,
        "baseline_consistency": baseline_consistency,
        "variants": main,
        "table": table_list,
        "selection": selection,
        "execution": execution,
        "run_inventory": {
            "variants": [row["variant_id"] for row in variant_defs],
            "main_runs": EXPECTED_MAIN_RUNS,
            "subperiod_runs": EXPECTED_SUBPERIOD_RUNS,
            "total_runs": EXPECTED_TOTAL_RUNS,
            "windows": list(WINDOWS),
            "subperiods": list(SUBPERIODS),
            "costs": list(COSTS),
        },
        "standard_validation": _standard_validation_declaration(),
        "known_limits": _known_limits(),
        "output_policy": dict(OUTPUT_POLICY),
    }
    source_result_hashes = [
        sha256(R578_RESULT),
        sha256(R578_PREREG),
        sha256(R578_RUNNER),
        sha256(R618_RESULT),
        sha256(R618_PREREG),
        sha256(R618_RUNNER),
        sha256(R619_RESULT),
        sha256(R619_PREREG),
        sha256(R619_RUNNER),
        sha256(R620_RESULT),
        sha256(R620_PREREG),
        sha256(R620_RUNNER),
        sha256(R621_RESULT),
        sha256(R621_PREREG),
        sha256(R621_RUNNER),
        sha256(R622_RESULT),
        sha256(R622_PREREG),
        sha256(R622_RUNNER),
        confirmed_pair_hash(pairs),
        EXPECTED_KLINE_TREE,
        EXPECTED_V3_TREE,
    ]
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "conclusion": conclusion,
        "gate_results": gate_results,
        "metrics": metrics,
        "source_result_hashes": source_result_hashes,
        "formal_evidence": None,
        "known_limits": _known_limits(),
        "negative_knowledge": negative,
        "output_policy": dict(OUTPUT_POLICY),
    }


def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value:+.2%}"


def _num(value: float | None, digits: int = 4) -> str:
    return "n/a" if value is None else f"{value:.{digits}f}"


def render_markdown(payload: dict[str, Any]) -> str:
    metrics = payload["metrics"]
    design = metrics["design"]
    baseline = metrics["baseline_consistency"]
    rows = metrics["table"]
    selection = metrics["selection"]
    execution = metrics["execution"]
    row_by_id = {row["variant_id"]: row for row in rows}
    lines = [
        "# R623 — R578 因子聚合函数形式对比（二值等权 vs 连续 support 加权）",
        "",
        "> research_type：`diagnostic_simulation`；纯历史 PIT 诊断，不是 project_formal、策略准入或交易建议。",
        "> 5 个冻结 variant 全部保留 73 pair、null-as-zero 投票、rank percentile、FACTOR_DIRECTIONS 与 fallback 全 13 因子等权语义。",
        "> 主成本 2x，3x 压力；55 run = 5×3×2 主窗口 + 5×5 子时段。PIT 截止 2026-11-05。",
        "",
        "## 结论",
        "",
        f"- 合同结论：`{payload['conclusion']}`",
        f"- research gate：`{payload['gate_results']['research_gate_conclusion']}`",
        f"- 候选数量：{len(selection['candidates'])} / {selection['bh_family_size']} 个非 baseline variant",
        f"- 实际 run：{execution['actual_total_runs']} / {execution['expected_total_runs']}（{execution['actual_main_runs']} 主窗口 + {execution['actual_subperiod_runs']} 子时段）",
        f"- 执行完整性：`{execution['pass']}`；失败项：{execution['failed'] or '无'}",
    ]
    if selection["primary"] is not None:
        primary = selection["primary"]
        lines.append(
            f"- Primary：`{primary['variant_id']}`；train excess={_pct(primary['train_excess_hs300_annual'])}，"
            f"Δtrain={_pct(primary['train_delta_vs_baseline'])}，"
            f"单侧 p={_num(primary['train_nw20_one_sided_positive_p'])}，BH q={_num(primary['bh_q'])}，"
            f"防御 beta={_num(primary['beta_pooled'].get('beta'))}"
        )
    else:
        lines.append("- Primary：无")
        lines.append("- 结论：**二值等权未被 4 种连续加权超越。**")

    lines += [
        "",
        "## 1. 哈希与快照",
        "",
        "| 输入 | SHA-256 |",
        "|---|---|",
        f"| KLINE tree | `{design['source_hashes']['kline_daily_enriched_tree_sha256']}` |",
        f"| v3 timeseries tree | `{design['source_hashes']['v3_timeseries_tree_sha256']}` |",
        f"| 73-pair set | `{design['source_hashes']['confirmed_pairs_sha256']}` |",
        f"| R578 runner | `{design['source_hashes']['r578_runner_sha256']}` |",
        f"| R618 runner | `{design['source_hashes']['r618_runner_sha256']}` |",
        f"| R619 runner | `{design['source_hashes']['r619_runner_sha256']}` |",
        f"| R620 runner | `{design['source_hashes']['r620_t53b_runner_sha256']}` |",
        f"| R621 runner | `{design['source_hashes']['r621_runner_sha256']}` |",
        f"| R622 runner | `{design['source_hashes']['r622_runner_sha256']}` |",
        f"| R578 result | `{design['source_hashes']['r578_result_sha256']}` |",
        f"| R618 result | `{design['source_hashes']['r618_result_sha256']}` |",
        f"| R619 result | `{design['source_hashes']['r619_result_sha256']}` |",
        f"| R620 result | `{design['source_hashes']['r620_t53b_result_sha256']}` |",
        f"| R621 result | `{design['source_hashes']['r621_result_sha256']}` |",
        f"| R622 result | `{design['source_hashes']['r622_result_sha256']}` |",
        "",
        "## 2. Baseline 一致性",
        "",
        "| 检查 | 结果 |",
        "|---|---:|",
        f"| R578 score max abs diff | `{baseline['score_check']['max_abs_score_diff']:.3e}` |",
        f"| R578 core_score max abs diff | `{baseline['score_check']['max_abs_core_score_diff']:.3e}` |",
        f"| active_factor_count 全等 | `{baseline['score_check']['active_factor_count_equal']}` |",
        f"| R578 published coverage 全等 | `{baseline['score_check']['published_coverage_match']}` |",
        f"| R622 2x/3x/子时段复现 max abs delta | `{baseline['r622_reproduction']['max_abs_delta']:.3e}` |",
        f"| R622 复现通过 | `{baseline['r622_reproduction']['pass']}` |",
        "",
        "## 3. 2x 主表（三窗口年化 HS300 超额）",
        "",
        "| variant | train | validation | recent | Δtrain | NW20 p1+ | NW20 p2 | BH q | corr(train) | beta pooled | beta p2 | 子时段正超额 | status |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for row in rows:
        train = row["windows"]["2x"]["train"]
        validation = row["windows"]["2x"]["validation"]
        recent = row["windows"]["2x"]["recent"]
        if row["is_baseline"]:
            status = "baseline"
        elif row.get("candidate"):
            status = "candidate"
        else:
            status = "reject"
        lines.append(
            f"| `{row['variant_id']}` | {_pct(train['excess_hs300_annual'])} | "
            f"{_pct(validation['excess_hs300_annual'])} | {_pct(recent['excess_hs300_annual'])} | "
            f"{_pct(train['delta_vs_baseline'])} | "
            f"{_num(train['daily_difference'].get('p_one_sided_positive'), 5)} | "
            f"{_num(train['daily_difference'].get('p_two_sided'), 5)} | "
            f"{_num(row.get('bh_q_value'), 5)} | "
            f"{_num(train['daily_difference'].get('correlation'), 4)} | "
            f"{_num(row['beta_pooled'].get('beta'), 4)} | "
            f"{_num(row['beta_pooled'].get('beta_p_two_sided'), 6)} | "
            f"{row['subperiod_positive_count']}/5 | {status} |"
        )

    lines += [
        "",
        "## 4. 3x 压力表（三窗口年化 HS300 超额）",
        "",
        "| variant | train | Δtrain | train p1+ | train p2 | corr | validation | Δval | recent | Δrecent |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in rows:
        output = []
        for window in ("train", "validation", "recent"):
            entry = row["windows"]["3x"][window]
            output.append(entry)
        train = output[0]
        validation = output[1]
        recent = output[2]
        lines.append(
            f"| `{row['variant_id']}` | {_pct(train['excess_hs300_annual'])} | "
            f"{_pct(train['delta_vs_baseline'])} | "
            f"{_num(train['daily_difference'].get('p_one_sided_positive'), 5)} | "
            f"{_num(train['daily_difference'].get('p_two_sided'), 5)} | "
            f"{_num(train['daily_difference'].get('correlation'), 4)} | "
            f"{_pct(validation['excess_hs300_annual'])} | {_pct(validation['delta_vs_baseline'])} | "
            f"{_pct(recent['excess_hs300_annual'])} | {_pct(recent['delta_vs_baseline'])} |"
        )

    lines += [
        "",
        "## 5. 防御性 beta（2x，日超额 ~ HS300 日收益，NW20 HAC OLS）",
        "",
        "| variant | train beta | train p2 | validation beta | validation p2 | recent beta | recent p2 | pooled beta | pooled p2 | 显著为负 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for row in rows:
        tr = row["windows"]["2x"]["train"]["beta"]
        va = row["windows"]["2x"]["validation"]["beta"]
        re = row["windows"]["2x"]["recent"]["beta"]
        bp = row["beta_pooled"]
        lines.append(
            f"| `{row['variant_id']}` | {_num(tr.get('beta'), 4)} | {_num(tr.get('beta_p_two_sided'), 6)} | "
            f"{_num(va.get('beta'), 4)} | {_num(va.get('beta_p_two_sided'), 6)} | "
            f"{_num(re.get('beta'), 4)} | {_num(re.get('beta_p_two_sided'), 6)} | "
            f"{_num(bp.get('beta'), 4)} | {_num(bp.get('beta_p_two_sided'), 6)} | "
            f"{bp.get('beta_significantly_negative')} |"
        )

    lines += [
        "",
        "## 6. 子时段年化 HS300 超额（2x，独立重跑）",
        "",
        "| variant | " + " | ".join(SUBPERIODS) + " | 正超额数 |",
        "|---|" + "---:|" * len(SUBPERIODS) + "---:|",
    ]
    for row in rows:
        cells = [
            _pct(row["subperiods"][name]["excess_hs300_annual"])
            for name in SUBPERIODS
        ]
        lines.append(
            f"| `{row['variant_id']}` | " + " | ".join(cells)
            + f" | {row['subperiod_positive_count']}/5 |"
        )
    lines += [
        "",
        "### 6.1 子时段相对 baseline 的年化超额差（2x）",
        "",
        "| variant | " + " | ".join(SUBPERIODS) + " |",
        "|---|" + "---:|" * len(SUBPERIODS),
    ]
    for row in rows:
        if row["is_baseline"]:
            cells = ["0.00%" for _ in SUBPERIODS]
        else:
            cells = [
                _pct(
                    float(row["subperiods"][name]["excess_hs300_annual"])
                    - float(row_by_id["binary_equal"]["subperiods"][name]["excess_hs300_annual"])
                )
                for name in SUBPERIODS
            ]
        lines.append(f"| `{row['variant_id']}` | " + " | ".join(cells) + " |")

    gate_keys = [
        "train_excess_delta_gt_0",
        "train_nw20_one_sided_positive_p_le_0_05",
        "bh_q_le_0_20",
        "validation_excess_ge_baseline_minus_0_005",
        "recent_excess_ge_baseline_minus_0_005",
        "defensive_beta_significantly_negative",
        "stress_3x_train_excess_delta_ge_0",
        "subperiod_positive_count_ge_4_of_5",
    ]
    lines += [
        "",
        "## 7. 8 条优越性 gate 逐条披露（BH family=4）",
        "",
        "| variant | G1 | G2 | G3 | G4 | G5 | G6 | G7 | G8 | 全过 | 失败项 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for row in rows:
        if row["is_baseline"]:
            continue
        checks = row["selection_checks"]
        values = ["PASS" if checks.get(key) else "FAIL" for key in gate_keys]
        lines.append(
            f"| `{row['variant_id']}` | " + " | ".join(values)
            + f" | {row['candidate']} | {', '.join(row['candidate_failed']) or '无'} |"
        )
    lines += [
        "",
        "Gate 规则：G1 train Δ>0；G2 train NW20 单侧正向 p≤0.05；G3 BH q≤0.20；"
        "G4/G5 validation/recent 非劣下界 baseline−0.005（不设改善上限）；"
        "G6 pooled 防御 beta 双侧 p<0.05 且 β<0；G7 3x train Δ≥0；G8 子时段正超额≥4/5。",
        "",
        "## 8. 选择与限制",
        "",
        f"- BH family：{', '.join(selection['bh_family'])}",
        f"- 候选：{selection['candidates'] or '无'}",
        f"- Primary：`{selection['primary']['variant_id']}`" if selection["primary"] is not None else "- Primary：无",
        "- 多候选按 train 2x excess 降序；并列按 train 单侧 p、冻结 variant 顺序。",
        "- 即使 primary 通过全部门槛，本轮仍为 `diagnostic_only`；`research_gate_conclusion` 只是研究级 admitted_for_research，不是 active/生产准入。",
        "",
        "### Known limits",
        "",
    ]
    lines.extend(f"- {item}" for item in payload["known_limits"])
    lines += [
        "",
        "## 9. 输出政策",
        "",
        f"- active_version：`{payload['output_policy']['active_version']}`",
        f"- orders_generated：`{payload['output_policy']['orders_generated']}`",
        f"- paper_target_generated：`{payload['output_policy']['paper_target_generated']}`",
        f"- production_enabled：`{payload['output_policy']['production_enabled']}`",
        f"- PIT 终点：`{design['pit_end']}`",
        "",
    ]
    return "\n".join(lines)


def publish_result(payload: dict[str, Any]) -> dict[str, Any]:
    prereg_hash = verify_sidecar(PREREG)
    envelope = ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": RESEARCH_ID,
            "research_type": RESEARCH_TYPE,
            "runner": RUNNER,
            "runner_sha256": sha256(Path(__file__).resolve()),
            "preregistration_sha256": prereg_hash,
            "generated_at": payload["generated_at"],
            "conclusion": payload["conclusion"],
            "gate_results": payload["gate_results"],
            "metrics": payload["metrics"],
            "source_result_hashes": payload["source_result_hashes"],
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
        operation="r623_factor_aggregation_form_published",
    ).__dict__


def preflight(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    binding = _verify_binding(root)
    outputs_exist = RESULT.exists() or MARKDOWN.exists()
    if not outputs_exist:
        return {
            "state": "frozen_unrun",
            "outputs_absent": True,
            "design": scientific_design(
                pairs=binding["pairs"], variants=binding["variants"], root=root
            ),
            "input_hashes": _input_hashes(root),
            "snapshot_comparability": binding["snapshot_comparability"],
            "expected_run_inventory": {
                "main_runs": EXPECTED_MAIN_RUNS,
                "subperiod_runs": EXPECTED_SUBPERIOD_RUNS,
                "total_runs": EXPECTED_TOTAL_RUNS,
            },
        }
    if not RESULT.is_file() or not MARKDOWN.is_file():
        raise RuntimeError("R623 result/markdown pair is incomplete")
    prereg_hash = verify_sidecar(PREREG)
    result_sidecar = verify_sidecar(RESULT)
    markdown_hash = verify_sidecar(MARKDOWN)
    result = ResearchResultEnvelope.model_validate_json(RESULT.read_bytes())
    errors = validate_result_for_preregistration(
        ResearchPreregistration.model_validate(binding["preregistration"]),
        result,
        preregistration_sha256=prereg_hash,
    )
    if errors:
        raise RuntimeError(f"R623 result contract errors: {errors}")
    gate = result.gate_results
    if gate.get("execution_pass") is not True:
        raise RuntimeError("R623 published execution gate did not pass")
    if int(gate.get("actual_total_runs") or 0) != EXPECTED_TOTAL_RUNS:
        raise RuntimeError("R623 published run count mismatch")
    expected_conclusion = (
        "diagnostic_only"
        if gate.get("research_gate_conclusion") == "admitted_for_research"
        else "rejected"
    )
    if result.conclusion != expected_conclusion:
        raise RuntimeError(
            f"R623 conclusion/gate mismatch: {result.conclusion} vs {expected_conclusion}"
        )
    ledger = audit_research_bindings(
        DATA,
        [
            {
                "name": "r623_factor_aggregation_form",
                "operation": "r623_factor_aggregation_form_published",
                "research_id": RESEARCH_ID,
                "evidence_paths": [str(RESULT), str(MARKDOWN)],
            }
        ],
    )
    return {
        "state": "published",
        "outputs_absent": False,
        "preregistration_sha256": prereg_hash,
        "result_sha256": result_sidecar,
        "markdown_sha256": markdown_hash,
        "gate": gate,
        "ledger_record_id": ledger[0]["record_id"],
        "ledger_record_hash": ledger[0]["record_hash"],
    }


def write_failure_attempt(error: Exception) -> Path | None:
    """Record a pre-publication failure without touching frozen/published artifacts."""
    if RESULT.exists() or MARKDOWN.exists():
        return None
    if not PREREG.is_file():
        return None
    path = RESEARCH / "r623_attempt1_runtime_failure.json"
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        return None
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "round": RESEARCH_ID,
        "attempt": 1,
        "status": "attempt_1_failed_before_result_publication",
        "failed_stage": "runtime",
        "failure": f"{type(error).__name__}: {error}",
        "attempted_preregistration": RESEARCH_PREREGISTRATION,
        "attempted_preregistration_sha256": verify_sidecar(PREREG),
        "attempted_runner_sha256": sha256(Path(__file__).resolve()),
        "impact": {"result_published": False},
        "original_preregistration_remains_immutable": True,
        "output_policy": dict(OUTPUT_POLICY),
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    raw = (
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode()
    _write_immutable(path, raw)
    return path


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
        print(
            json.dumps(
                preflight(ROOT),
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
                default=str,
            )
        )
        return 0
    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R623 result already exists; refusing overwrite")
    try:
        payload = run_study(ROOT)
        published = publish_result(payload)
    except Exception as exc:  # noqa: BLE001
        write_failure_attempt(exc)
        raise
    print(
        json.dumps(
            {
                "research_id": RESEARCH_ID,
                "conclusion": payload["conclusion"],
                "gate": payload["gate_results"],
                "baseline_consistency": {
                    "score_check": payload["metrics"]["baseline_consistency"][
                        "score_check"
                    ],
                    "r622_reproduction": payload["metrics"]["baseline_consistency"][
                        "r622_reproduction"
                    ],
                },
                "selection": payload["metrics"]["selection"],
                "published_result": str(published.get("result_path")),
                "result_sha256": published.get("result_sha256"),
                "markdown_sha256": published.get("markdown_sha256"),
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
