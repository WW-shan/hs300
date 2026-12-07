#!/usr/bin/env python3
"""R621: R578 gating support-threshold and minimum-active-factor sensitivity grid."""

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
RESEARCH_ID = "R621"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r621_gating_threshold_grid_preregistration.json"
)
RUNNER = "scripts/research_r621_gating_threshold_grid.py"
DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r621_gating_threshold_grid_result.json"
MARKDOWN = RESEARCH / "r621_gating_threshold_grid_result.md"

R578_RUNNER = ROOT / "scripts" / "research_r578_macro_gated_portfolio.py"
R578_PREREG = RESEARCH / "r578_macro_gated_portfolio_preregistration.json"
R578_RESULT = RESEARCH / "r578_macro_gated_portfolio_result.json"
R578_MARKDOWN = RESEARCH / "r578_macro_gated_portfolio_result.md"
R618_RUNNER = ROOT / "scripts" / "research_r618_macro_ablation.py"
R618_PREREG = RESEARCH / "r618_macro_ablation_preregistration.json"
R618_RESULT = RESEARCH / "r618_macro_ablation_result.json"
R619_RUNNER = ROOT / "scripts" / "research_r619_factor_ablation_subperiod.py"
R619_PREREG = RESEARCH / "r619_factor_ablation_subperiod_preregistration.json"
R619_RESULT = RESEARCH / "r619_factor_ablation_subperiod_result.json"
R620E_RUNNER = ROOT / "scripts" / "research_r620e_regime_conditional_attribution.py"
R620E_PREREG = RESEARCH / "r620e_regime_conditional_attribution_preregistration.json"
R620E_RESULT = RESEARCH / "r620e_regime_conditional_attribution_result.json"
R620E_MARKDOWN = RESEARCH / "r620e_regime_conditional_attribution_result.md"
R620_T53B_RUNNER = ROOT / "scripts" / "research_r620_t53b_final_diagnostic.py"
R620_T53B_PREREG = RESEARCH / "r620_t53b_final_diagnostic_preregistration.json"
R620_T53B_RESULT = RESEARCH / "r620_t53b_final_diagnostic_result.json"
R620A_PREREG = RESEARCH / "r620a_regime_conditional_attribution_preregistration.json"
R620A_RESULT = RESEARCH / "r620a_regime_conditional_attribution_result.json"

MEMBERSHIP = RESEARCH / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet"
INDUSTRY = RESEARCH / "r526_unified_pit_bundle_window" / "industry_history.parquet"
V3_TIMESERIES = DATA / "ext_data" / "alt_hs300_v3_2026_12_02" / "timeseries"
KLINE = DATA / "kline_daily_enriched"

SUPPORT_THRESHOLDS = (0.3, 0.4, 0.5, 0.6)
MIN_ACTIVE_VALUES = (2, 3, 4)
BASELINE_SUPPORT_THRESHOLD = 0.5
BASELINE_MIN_ACTIVE = 2
WINDOWS: dict[str, tuple[date, date]] = {
    "train": (date(2022, 5, 5), date(2024, 12, 31)),
    "validation": (date(2025, 1, 1), date(2025, 10, 13)),
    "recent": (date(2025, 10, 14), date(2026, 11, 5)),
}
SUBPERIOD_WINDOWS: dict[str, tuple[date, date]] = {
    "2025": (date(2025, 1, 1), date(2025, 12, 31)),
    "2025Q3": (date(2025, 7, 1), date(2025, 9, 30)),
}
COST = "2x"
NW_LAG = 20
BASELINE_TOLERANCE = 1e-10
R618_BASELINE_TOLERANCE = 1e-8
TRAIN_DELTA_MIN = 0.0
TRAIN_P_MAX = 0.20
BH_Q_MAX = 0.20
VALIDATION_FLOOR_MARGIN = 0.005
BETA_NEAR_ZERO = -0.05
EXPECTED_KLINE_TREE = "5416f9266930322deb344cd874ee3f81fe2169ff2614c3a65fa58d5500a9225b"
EXPECTED_V3_TREE = "735a36af1588a5d3d190c63c6fc9cebbe44eaf31bf41ff45031226ebae17057f"
EXPECTED_PAIRS_HASH = "913e4a6bf45d72ab52d994a8f3d36d5ab9116d338363a8eaeec8c73bbf41060c"
EXPECTED_GRID_SIZE = 12
EXPECTED_MAIN_RUNS = 36
EXPECTED_SUBPERIOD_RUNS = 8
EXPECTED_TOTAL_RUNS = 44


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
        "r578_runner": R578_RUNNER,
        "r578_preregistration": R578_PREREG,
        "r578_result": R578_RESULT,
        "r578_markdown": R578_MARKDOWN,
        "r618_runner": R618_RUNNER,
        "r618_preregistration": R618_PREREG,
        "r618_result": R618_RESULT,
        "r619_runner": R619_RUNNER,
        "r619_preregistration": R619_PREREG,
        "r619_result": R619_RESULT,
        "r620e_runner": R620E_RUNNER,
        "r620e_preregistration": R620E_PREREG,
        "r620e_result": R620E_RESULT,
        "r620e_markdown": R620E_MARKDOWN,
        "r620_t53b_runner": R620_T53B_RUNNER,
        "r620_t53b_preregistration": R620_T53B_PREREG,
        "r620_t53b_result": R620_T53B_RESULT,
        "r620a_preregistration": R620A_PREREG,
        "r620a_result": R620A_RESULT,
        "membership": MEMBERSHIP,
        "industry": INDUSTRY,
    }
    return {name: root / path.relative_to(ROOT) for name, path in paths.items()}


def _input_hashes(root: Path = ROOT) -> dict[str, str]:
    root = Path(root)
    hashes = {name: sha256(path) for name, path in _input_paths(root).items()}
    hashes["v3_timeseries"] = _tree_hash(root / V3_TIMESERIES.relative_to(ROOT))
    hashes["kline_daily_enriched"] = _tree_hash(root / KLINE.relative_to(ROOT))
    return hashes


def _load_base_pairs(root: Path = ROOT) -> list[dict[str, Any]]:
    r578 = _load_module("research_r578_macro_gated_portfolio")
    return r578.load_confirmed_pairs(root)


def confirmed_pair_hash(pairs: list[dict[str, Any]]) -> str:
    return bytes_sha256(_canonical(pairs))


def _factor_pair_counts(pairs: list[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in pairs:
        factor_id = str(row["factor_id"])
        counts[factor_id] = counts.get(factor_id, 0) + 1
    return dict(sorted(counts.items()))


def grid_definitions(
    pairs: list[dict[str, Any]] | None = None,
    root: Path = ROOT,
) -> list[dict[str, Any]]:
    pairs = pairs if pairs is not None else _load_base_pairs(root)
    if len(pairs) != 73:
        raise RuntimeError(f"R621 requires the frozen 73-pair set, got {len(pairs)}")
    counts = _factor_pair_counts(pairs)
    factors = sorted(counts)
    if len(factors) != 13:
        raise RuntimeError(f"R621 requires 13 factors, got {len(factors)}")
    if set(factors) != set(_load_module("research_r578_macro_gated_portfolio").FACTOR_DIRECTIONS):
        raise RuntimeError("R621 factor set changed")
    specs: list[dict[str, Any]] = []
    for support_threshold in SUPPORT_THRESHOLDS:
        for min_active in MIN_ACTIVE_VALUES:
            is_baseline = (
                support_threshold == BASELINE_SUPPORT_THRESHOLD
                and min_active == BASELINE_MIN_ACTIVE
            )
            specs.append(
                {
                    "variant_id": f"support_{support_threshold:.1f}_min_{min_active}",
                    "support_threshold": float(support_threshold),
                    "min_active_factors": int(min_active),
                    "is_baseline": bool(is_baseline),
                    "pair_count": len(pairs),
                    "pairs_sha256": confirmed_pair_hash(pairs),
                    "factor_count": len(factors),
                    "factor_pair_counts": counts,
                }
            )
    baseline = [row for row in specs if row["is_baseline"]]
    others = [row for row in specs if not row["is_baseline"]]
    if len(specs) != EXPECTED_GRID_SIZE or len(baseline) != 1:
        raise RuntimeError("R621 grid definition is not the frozen 12 points")
    return baseline + others


def _prepare_score_basis(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    r578 = _load_module("research_r578_macro_gated_portfolio")
    pairs = r578.load_confirmed_pairs(root)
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


def build_score_panel_parameterized(
    basis: dict[str, Any],
    pairs: list[dict[str, Any]],
    *,
    support_threshold: float,
    min_active: int,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    """Copy R578 build_score_panel gating with only threshold/min_active changed."""
    r578 = basis["r578"]
    factor_ids = basis["factor_ids"]
    allowed = {
        (str(row["factor_id"]), str(row["macro_id"]), str(row["direction"]))
        for row in basis["all_pairs"]
    }
    if any(
        (str(row["factor_id"]), str(row["macro_id"]), str(row["direction"]))
        not in allowed
        for row in pairs
    ):
        raise RuntimeError("R621 introduced a pair outside the frozen set")
    if support_threshold not in SUPPORT_THRESHOLDS or min_active not in MIN_ACTIVE_VALUES:
        raise RuntimeError("R621 gating parameter outside the frozen grid")

    pair_by_factor: dict[str, list[dict[str, Any]]] = {
        factor_id: [] for factor_id in factor_ids
    }
    for pair in pairs:
        pair_by_factor[str(pair["factor_id"])].append(pair)

    frame = basis["base"]
    for factor_id in factor_ids:
        factor_pairs = pair_by_factor[factor_id]
        if not factor_pairs:
            raise RuntimeError(f"R621 factor has no pairs: {factor_id}")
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
        # R578 contract: null-as-zero votes with the full factor-pair denominator.
        support = pl.sum_horizontal([vote.fill_null(0.0) for vote in votes]) / float(
            len(factor_pairs)
        )
        frame = frame.with_columns(support.alias(f"_support_{factor_id}"))

    active_cols = []
    for factor_id in factor_ids:
        alias = f"_active_{factor_id}"
        frame = frame.with_columns(
            (pl.col(f"_support_{factor_id}") >= support_threshold)
            .cast(pl.Int8)
            .alias(alias)
        )
        active_cols.append(alias)
    frame = frame.with_columns(
        pl.sum_horizontal([pl.col(alias) for alias in active_cols]).alias("_n_active")
    )
    fallback = pl.col("_n_active") < min_active
    for factor_id in factor_ids:
        frame = frame.with_columns(
            pl.when(fallback)
            .then(1)
            .otherwise(pl.col(f"_active_{factor_id}"))
            .alias(f"_weight_{factor_id}")
        )
    numerator = pl.sum_horizontal(
        [
            pl.when(
                (pl.col(f"_weight_{factor_id}") == 1)
                & pl.col(f"_rank_{factor_id}").is_not_null()
            )
            .then(pl.col(f"_rank_{factor_id}"))
            .otherwise(0.0)
            for factor_id in factor_ids
        ]
    )
    denominator = pl.sum_horizontal(
        [
            pl.when(
                (pl.col(f"_weight_{factor_id}") == 1)
                & pl.col(f"_rank_{factor_id}").is_not_null()
            )
            .then(1.0)
            .otherwise(0.0)
            for factor_id in factor_ids
        ]
    )
    core = (
        pl.mean_horizontal([pl.col(f"_rank_{factor_id}") for factor_id in factor_ids])
        * 100.0
    )
    frame = frame.with_columns(
        (numerator / denominator * 100.0).alias("score"),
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
        raise RuntimeError("R621 source result is not R578")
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


def _r618_baseline_expected() -> dict[str, Any]:
    verify_sidecar(R618_RESULT)
    payload = json.loads(R618_RESULT.read_text(encoding="utf-8"))
    if payload.get("research_id") != "R618":
        raise RuntimeError("R621 comparison source is not R618")
    rows = payload["metrics"]["table_sorted_by_train_delta"]
    baseline = next(row for row in rows if row["variant_id"] == "full_baseline")
    return {
        "result_sha256": sha256(R618_RESULT),
        "excess_hs300_annual": {
            window: float(baseline[window]["excess_hs300_annual"])
            for window in WINDOWS
        },
    }


def _r618_baseline_check(
    baseline: dict[str, Any], expected: dict[str, Any]
) -> dict[str, Any]:
    windows: dict[str, Any] = {}
    max_abs_delta = 0.0
    for window in WINDOWS:
        current = float(baseline["windows"][window][COST]["excess_hs300_annual"])
        reference = float(expected["excess_hs300_annual"][window])
        delta = current - reference
        max_abs_delta = max(max_abs_delta, abs(delta))
        windows[window] = {
            "r618_excess_hs300_annual": reference,
            "r621_excess_hs300_annual": current,
            "delta": round(delta, 10),
        }
    return {
        "pass": max_abs_delta < R618_BASELINE_TOLERANCE,
        "max_abs_delta": round(max_abs_delta, 12),
        "tolerance": R618_BASELINE_TOLERANCE,
        "r618_result_sha256": expected["result_sha256"],
        "windows": windows,
    }


def _r578_published_backtest_comparison(baseline: dict[str, Any]) -> dict[str, Any]:
    verify_sidecar(R578_RESULT)
    r578 = _load_module("research_r578_macro_gated_portfolio")
    payload = json.loads(R578_RESULT.read_text(encoding="utf-8"))
    variant = ((payload.get("metrics") or {}).get("variants") or {}).get(
        "conditional_equal"
    ) or {}
    output: dict[str, Any] = {}
    for window in ("validation", "recent"):
        entry = variant[window]["2x"] if window == "recent" else variant[window]
        comparison = entry["comparison"]
        published_value = r578._annualize(
            float(comparison["excess_hs300"]),
            int(comparison["returns_observations"]),
        )
        current_value = float(baseline["windows"][window][COST]["excess_hs300_annual"])
        output[window] = {
            "r578_published_excess_hs300_annual": round(float(published_value), 8),
            "r621_current_snapshot_excess_hs300_annual": current_value,
            "delta": round(current_value - float(published_value), 8),
        }
    return {
        "note": (
            "R578 predates the current enriched-kline rematerialization. The required "
            "baseline identity is the score panel against R578.build_score_panel; "
            "absolute backtest levels need not equal the older published run."
        ),
        "windows": output,
    }


def _snapshot_comparability(
    root: Path, hashes: dict[str, str], pairs: list[dict[str, Any]]
) -> dict[str, Any]:
    r618 = json.loads((root / R618_PREREG.relative_to(ROOT)).read_text(encoding="utf-8"))
    r619 = json.loads((root / R619_PREREG.relative_to(ROOT)).read_text(encoding="utf-8"))
    r618_h = r618.get("input_hashes") or {}
    r619_h = r619.get("input_hashes") or {}
    pairs_hash = confirmed_pair_hash(pairs)
    r618_pairs = ((r618.get("parameters") or {}).get("source_hashes") or {}).get(
        "confirmed_pairs_sha256"
    )
    r619_pairs = ((r619.get("parameters") or {}).get("source_hashes") or {}).get(
        "confirmed_pairs_sha256"
    )
    out = {
        "kline_tree_sha256": hashes["kline_daily_enriched"],
        "v3_timeseries_tree_sha256": hashes["v3_timeseries"],
        "r618_kline_tree_sha256": r618_h.get("kline_daily_enriched"),
        "r619_kline_tree_sha256": r619_h.get("kline_daily_enriched"),
        "r618_v3_timeseries_tree_sha256": r618_h.get("v3_timeseries"),
        "r619_v3_timeseries_tree_sha256": r619_h.get("v3_timeseries"),
        "confirmed_pairs_sha256": pairs_hash,
        "r618_confirmed_pairs_sha256": r618_pairs,
        "r619_confirmed_pairs_sha256": r619_pairs,
        "r618_preregistration_sha256": sha256(root / R618_PREREG.relative_to(ROOT)),
        "r619_preregistration_sha256": sha256(root / R619_PREREG.relative_to(ROOT)),
        "expected_kline_tree_sha256": EXPECTED_KLINE_TREE,
        "expected_v3_timeseries_tree_sha256": EXPECTED_V3_TREE,
        "expected_confirmed_pairs_sha256": EXPECTED_PAIRS_HASH,
        "kline_tree_match": hashes["kline_daily_enriched"]
        == EXPECTED_KLINE_TREE
        == r618_h.get("kline_daily_enriched")
        == r619_h.get("kline_daily_enriched"),
        "v3_timeseries_tree_match": hashes["v3_timeseries"]
        == EXPECTED_V3_TREE
        == r618_h.get("v3_timeseries")
        == r619_h.get("v3_timeseries"),
        "confirmed_pairs_match": pairs_hash
        == EXPECTED_PAIRS_HASH
        == r618_pairs
        == r619_pairs,
    }
    out["pass"] = all(
        out[key]
        for key in ("kline_tree_match", "v3_timeseries_tree_match", "confirmed_pairs_match")
    )
    return out


def panel_stats(
    panel: pl.DataFrame,
    min_active: int,
    *,
    start: date | None = None,
    end: date | None = None,
) -> dict[str, Any]:
    frame = panel
    if start is not None:
        frame = frame.filter(pl.col("date") >= start)
    if end is not None:
        frame = frame.filter(pl.col("date") <= end)
    if frame.height == 0:
        raise RuntimeError("R621 panel stats window is empty")
    values = frame["active_factor_count"].to_numpy()
    daily = (
        frame.group_by("date")
        .agg(pl.col("active_factor_count").first())
        .sort("date")["active_factor_count"]
        .to_numpy()
    )
    return {
        "rows": int(frame.height),
        "dates": int(frame["date"].n_unique()),
        "active_mean_row": round(float(values.mean()), 6),
        "active_mean_daily": round(float(daily.mean()), 6),
        "active_p10": round(float(np.quantile(values, 0.10)), 6),
        "active_p50": round(float(np.quantile(values, 0.50)), 6),
        "active_p90": round(float(np.quantile(values, 0.90)), 6),
        "active_min": int(values.min()),
        "active_max": int(values.max()),
        "fallback_rows": int((values < min_active).sum()),
        "fallback_share": round(float(np.mean(values < min_active)), 6),
        "fallback_daily_share": round(float(np.mean(daily < min_active)), 6),
        "all_13_active_share": round(float(np.mean(values == 13)), 6),
    }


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
        raise RuntimeError("R621 HAC regression received non-finite returns")
    if float(np.var(x)) <= 0.0:
        raise RuntimeError("R621 HAC regression index variance is zero")
    design = np.column_stack([np.ones(n, dtype=np.float64), x])
    xtx = design.T @ design
    try:
        inv_xtx = np.linalg.inv(xtx)
    except np.linalg.LinAlgError as exc:
        raise RuntimeError("R621 HAC regression design matrix is singular") from exc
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
        raise RuntimeError("R621 HAC regression beta standard error is zero")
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
    significant = bool(beta < 0.0 and beta_p_two < 0.05)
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
            "correlation": None,
        }
    diff = [candidate[day] - baseline[day] for day in dates]
    candidate_values = np.asarray([candidate[day] for day in dates], dtype=np.float64)
    baseline_values = np.asarray([baseline[day] for day in dates], dtype=np.float64)
    nw = stats_v2.newey_west_t(diff, lag=NW_LAG)
    if nw is None:
        t_stat = None
        p_value = 1.0
    else:
        t_stat, _mean, _se = nw
        p_value = float(2.0 * (1.0 - statistics.NormalDist().cdf(abs(t_stat))))
        t_stat = float(t_stat)
    if np.std(candidate_values) == 0.0 or np.std(baseline_values) == 0.0:
        correlation = None
    else:
        correlation = float(np.corrcoef(candidate_values, baseline_values)[0, 1])
    return {
        "observations": len(dates),
        "mean_daily_difference": round(float(np.mean(diff)), 12),
        "newey_west_t": round(t_stat, 8) if t_stat is not None else None,
        "p_value": round(p_value, 8),
        "p_one_sided_positive": round(
            (0.5 * p_value if (t_stat is not None and t_stat > 0.0) else 1.0 - 0.5 * p_value)
            if t_stat is not None
            else 1.0,
            8,
        ),
        "correlation": round(correlation, 8) if correlation is not None else None,
    }


def _compact_run(
    run: dict[str, Any],
    *,
    window: str,
    cost: str,
    metrics: dict[str, Any],
    baseline_daily_returns: dict[str, float] | None,
) -> dict[str, Any]:
    daily_returns = metrics["strategy_daily"]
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
    baseline_daily_returns: dict[str, float] | None,
) -> dict[str, Any]:
    daily_returns = metrics["strategy_daily"]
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
        "daily_vs_baseline": (
            _difference_stats(daily_returns, baseline_daily_returns)
            if baseline_daily_returns is not None
            else {
                "observations": len(daily_returns),
                "mean_daily_difference": 0.0,
                "newey_west_t": None,
                "p_value": None,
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


def _run_variant(
    *,
    basis: dict[str, Any],
    variant: dict[str, Any],
    runtime: dict[str, Any],
    service: Any,
    hs300: dict[str, float],
    equal_weight: dict[str, float],
    baseline_daily: dict[str, dict[str, float]] | None,
) -> tuple[dict[str, Any], dict[str, dict[str, float]]]:
    r578 = basis["r578"]
    pairs = basis["all_pairs"]
    panel, coverage = build_score_panel_parameterized(
        basis,
        pairs,
        support_threshold=float(variant["support_threshold"]),
        min_active=int(variant["min_active_factors"]),
    )
    panel_by_window = {
        window: panel_stats(
            panel,
            int(variant["min_active_factors"]),
            start=start,
            end=end,
        )
        for window, (start, end) in WINDOWS.items()
    }
    panel_full = panel_stats(panel, int(variant["min_active_factors"]))
    rows: dict[str, Any] = {}
    raw_daily: dict[str, dict[str, float]] = {}
    for window, (start, end) in WINDOWS.items():
        print(
            f"[R621] main {variant['variant_id']} {window} {COST}",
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
            cost_label=COST,
            label=f"r621_{variant['variant_id']}_{window}_{COST}",
        )
        metrics = _period_metrics(run, hs300, equal_weight)
        reference_daily = baseline_daily.get(window) if baseline_daily is not None else None
        rows.setdefault(window, {})[COST] = _compact_run(
            run,
            window=window,
            cost=COST,
            metrics=metrics,
            baseline_daily_returns=reference_daily,
        )
        raw_daily[window] = metrics["strategy_daily"]
        del run, prepared
    return {
        "variant_id": variant["variant_id"],
        "support_threshold": variant["support_threshold"],
        "min_active_factors": variant["min_active_factors"],
        "is_baseline": variant["is_baseline"],
        "coverage": coverage,
        "panel_stats_full": panel_full,
        "panel_stats_by_window": panel_by_window,
        "windows": rows,
    }, raw_daily


def _run_subperiod_variant(
    *,
    basis: dict[str, Any],
    variant: dict[str, Any],
    runtime: dict[str, Any],
    service: Any,
    hs300: dict[str, float],
    equal_weight: dict[str, float],
    baseline_daily: dict[str, dict[str, float]] | None,
) -> tuple[dict[str, Any], dict[str, dict[str, float]]]:
    r578 = basis["r578"]
    pairs = basis["all_pairs"]
    panel, coverage = build_score_panel_parameterized(
        basis,
        pairs,
        support_threshold=float(variant["support_threshold"]),
        min_active=int(variant["min_active_factors"]),
    )
    rows: dict[str, Any] = {}
    raw_daily: dict[str, dict[str, float]] = {}
    panel_by_subperiod = {
        subperiod: panel_stats(
            panel,
            int(variant["min_active_factors"]),
            start=start,
            end=end,
        )
        for subperiod, (start, end) in SUBPERIOD_WINDOWS.items()
    }
    for subperiod, (start, end) in SUBPERIOD_WINDOWS.items():
        print(
            f"[R621] subperiod {variant['variant_id']} {subperiod} {COST}",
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
            cost_label=COST,
            label=f"r621sub_{variant['variant_id']}_{subperiod}_{COST}",
        )
        metrics = _period_metrics(run, hs300, equal_weight)
        reference_daily = (
            baseline_daily.get(subperiod) if baseline_daily is not None else None
        )
        rows[subperiod] = _compact_subperiod_run(
            run,
            subperiod=subperiod,
            cost=COST,
            metrics=metrics,
            baseline_daily_returns=reference_daily,
        )
        raw_daily[subperiod] = metrics["strategy_daily"]
        del run, prepared
    return {
        "variant_id": variant["variant_id"],
        "support_threshold": variant["support_threshold"],
        "min_active_factors": variant["min_active_factors"],
        "is_baseline": variant["is_baseline"],
        "coverage": coverage,
        "panel_stats_by_subperiod": panel_by_subperiod,
        "subperiods": rows,
    }, raw_daily


def _standard_validation_declaration() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "suite_version": "v1",
        "gbm": {
            "required": False,
            "status": "not_applicable",
            "reason": (
                "R621 是纯历史 PIT 的阈值敏感性诊断，不生成合成行情压力或 GBM 结论。"
            ),
        },
        "parameter_mc": {
            "required": False,
            "status": "not_applicable",
            "reason": (
                "本轮是预注册冻结的 12 点固定网格稳健性诊断，不是参数搜索或参数选择；"
                "不运行参数 Monte Carlo，也不把近期/验证结果用于选参。"
            ),
        },
        "artifacts": [],
    }


def _known_limits() -> list[str]:
    return [
        "R621 是 diagnostic_simulation，不是 project_formal 证据，不是策略准入、交易建议或可生产策略。",
        "12 点网格是预注册固定的阈值稳健性诊断，不是参数搜索；parameter_mc 明确为 not_applicable，gbm 不适用。",
        "即使 primary 通过全部预注册门槛，它只是同一段历史样本上的 12 点网格最优，不是独立 OOS；不得据此升级 active、生成订单或声称可交易。",
        "train/validation/recent 是同一历史价格路径的三个窗口；validation 只作预注册护栏，recent 只作披露，均不是独立样本外验证。",
        "2025 与 2025Q3 为独立重跑的单独窗口，起始持仓和预热状态与连续全窗口切片不同，不能与 R620E 的连续切片收益混用或直接相减。",
        "防御性 beta 的主口径是把 train/validation/recent 三个独立窗口的日超额与 HS300 日收益拼接后做 NW20 HAC OLS；该拼接不是一条连续回测权益曲线，仅作 R620 方法的近似复核。",
        "73 对来自 R577A 在同一历史因子与宏观样本上的确认结果，不是独立 OOS；BH q 只用于研究筛选，不构成 active 准入。",
        "HS300 成分与行业历史为重建代理，不是严格交易所 vintage PIT；存在幸存者偏差与重建偏差。",
        "仅运行 2x 成本；没有 3x/5x 成本压力、容量、冲击成本或流动性结论。",
        "R578 的 null-as-zero 投票、全 factor-pair 分母、fallback 全开和 score/core_score 公式在本轮逐字段保留；本报告不评价 73 对本身的统计显著性。",
        "2026-11-05 为冻结 PIT 终点；不进行前向采集、同步、定时任务、网络抓取或生产输出。",
    ]


def scientific_design(
    *,
    pairs: list[dict[str, Any]] | None = None,
    grid: list[dict[str, Any]] | None = None,
    root: Path = ROOT,
) -> dict[str, Any]:
    pairs = pairs if pairs is not None else _load_base_pairs(root)
    grid = grid if grid is not None else grid_definitions(pairs, root)
    hashes = _input_hashes(root)
    source_hashes = {
        "r578_result_sha256": hashes["r578_result"],
        "r578_preregistration_sha256": hashes["r578_preregistration"],
        "r578_runner_sha256": hashes["r578_runner"],
        "r578_markdown_sha256": hashes["r578_markdown"],
        "r618_result_sha256": hashes["r618_result"],
        "r618_preregistration_sha256": hashes["r618_preregistration"],
        "r618_runner_sha256": hashes["r618_runner"],
        "r619_result_sha256": hashes["r619_result"],
        "r619_preregistration_sha256": hashes["r619_preregistration"],
        "r619_runner_sha256": hashes["r619_runner"],
        "r620e_result_sha256": hashes["r620e_result"],
        "r620e_preregistration_sha256": hashes["r620e_preregistration"],
        "r620e_runner_sha256": hashes["r620e_runner"],
        "r620e_markdown_sha256": hashes["r620e_markdown"],
        "r620_t53b_result_sha256": hashes["r620_t53b_result"],
        "r620_t53b_preregistration_sha256": hashes["r620_t53b_preregistration"],
        "r620_t53b_runner_sha256": hashes["r620_t53b_runner"],
        "r620a_result_sha256": hashes["r620a_result"],
        "r620a_preregistration_sha256": hashes["r620a_preregistration"],
        "confirmed_pairs_sha256": confirmed_pair_hash(pairs),
        "kline_daily_enriched_tree_sha256": hashes["kline_daily_enriched"],
        "v3_timeseries_tree_sha256": hashes["v3_timeseries"],
    }
    return {
        "question": (
            "在 R620 已确认的防御型 alpha 与 2025 过度收缩背景下，R578 的 support 激活阈值 "
            "0.5 与 MIN_ACTIVE_FACTORS=2 是否在低 macro-high 环境下过度收缩？"
            "放宽阈值能否改善强上行参与度而不破坏防御性 beta？"
        ),
        "hypothesis": (
            "若降低 support_threshold 或提高 min_active_factors 只在训练期提高超额、"
            "但 validation 不劣化且日超额对 HS300 的 NW20 beta 仍显著为负，"
            "则存在比默认 0.5/2 更宽的、可保留防御性的门控设置；"
            "若所有非默认点均不能同时满足训练增量、BH q、validation 护栏与负 beta，"
            "则默认阈值在历史网格上未被超越。"
        ),
        "source_research_ids": ["R578", "R618", "R619", "R620E", "R620-T53B", "R620A"],
        "source_hashes": source_hashes,
        "method": (
            "在 R621 runner 内复制 R578.build_score_panel 的 gating 段落并参数化："
            "只把 (support >= 0.5) 改为 (support >= support_threshold)，"
            "把 (_n_active < MIN_ACTIVE_FACTORS) 改为 (_n_active < min_active)；"
            "rank percentile、FACTOR_DIRECTIONS、null-as-zero 投票、完整 pair 分母、"
            "fallback 全 13 因子等权、score/core_score 公式全部逐字段对齐 R578。"
            "默认点 (0.5, 2) 必须与 R578.build_score_panel 逐值一致。"
        ),
        "grid": grid,
        "grid_size": len(grid),
        "grid_family": "support_threshold in {0.3,0.4,0.5,0.6} x min_active_factors in {2,3,4}",
        "baseline": {
            "variant_id": "support_0.5_min_2",
            "support_threshold": BASELINE_SUPPORT_THRESHOLD,
            "min_active_factors": BASELINE_MIN_ACTIVE,
            "reference": "R578.build_score_panel",
            "score_tolerance": BASELINE_TOLERANCE,
        },
        "windows": {
            name: {"start": str(start), "end": str(end)}
            for name, (start, end) in WINDOWS.items()
        },
        "subperiod_windows": {
            name: {"start": str(start), "end": str(end)}
            for name, (start, end) in SUBPERIOD_WINDOWS.items()
        },
        "pit_end": str(WINDOWS["recent"][1]),
        "costs": [COST],
        "run_policy": {
            "main_grid_runs": EXPECTED_MAIN_RUNS,
            "subperiod_runs": EXPECTED_SUBPERIOD_RUNS,
            "total_runs": EXPECTED_TOTAL_RUNS,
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
                "candidate daily strategy return - baseline daily strategy return "
                "on aligned dates; NW20 two-sided normal p; Pearson correlation"
            ),
            "newey_west_lag": NW_LAG,
            "active_factor_count": (
                "panel statistics over R578.build_score_panel universe; row mean and "
                "daily mean both disclosed; fallback = active_factor_count < point's min_active"
            ),
            "beta": (
                "R620-style OLS: daily excess = alpha + beta * HS300 daily return + error; "
                "Bartlett-kernel Newey-West HAC covariance lag 20; primary beta pools "
                "train+validation+recent independent-window daily pairs; per-window betas "
                "and a defense_status flag are also disclosed"
            ),
            "beta_significant_rule": "beta < 0 and two-sided normal p < 0.05",
            "beta_near_zero_threshold": BETA_NEAR_ZERO,
        },
        "selection_rule": {
            "family": "11 个非默认点（12 点网格去除 baseline support_0.5_min_2）",
            "criteria": [
                "train excess_hs300_annual delta vs baseline > 0",
                "train daily difference vs baseline NW20 two-sided p <= 0.20",
                "BH q over the 11 non-default points <= 0.20",
                "validation excess_hs300_annual >= baseline validation excess - 0.005",
                "pooled beta < 0 and two-sided p < 0.05 (defensive beta preserved)",
            ],
            "primary_rule": (
                "Among all qualifying non-default points, choose the highest train "
                "excess_hs300_annual; tie-break by lower train p, then lower "
                "support_threshold, then lower min_active_factors."
            ),
            "rejection_rule": (
                "若没有任何点同时满足全部条件，结论为 rejected，并报告 "
                "\"阈值 0.5/2 在历史网格上未被超越\"。"
            ),
            "validation_role": "预注册护栏，不用于重新挑选 primary。",
            "recent_role": "仅披露，不参与选择。",
        },
        "subperiod_disclosure": {
            "selection": (
                "baseline + train excess_hs300_annual 最高的 2 个非默认点；"
                "若 primary 不在其中则加入 primary；仍不足 4 个 variant 时按 train "
                "表现顺延补足（并列按 train p、support_threshold、min_active 排序）。"
                "该规则同时满足 4 variant x 2 窗口 = 8 run 与 primary Q3 改善检查。"
            ),
            "variant_count": 4,
            "windows": ["2025", "2025Q3"],
            "run_count": 4 * 2,
            "purpose": "检验 2025 单独窗口与 2025Q3 强上行段的参与度改善；不参与主网格选择。",
        },
        "standard_validation": _standard_validation_declaration(),
        "gates": {
            "expected_grid_size": EXPECTED_GRID_SIZE,
            "expected_main_runs": EXPECTED_MAIN_RUNS,
            "expected_subperiod_runs": EXPECTED_SUBPERIOD_RUNS,
            "expected_total_runs": EXPECTED_TOTAL_RUNS,
            "baseline_score_tolerance": BASELINE_TOLERANCE,
            "baseline_r618_tolerance": R618_BASELINE_TOLERANCE,
            "bh_family_size": 11,
            "train_p_max": TRAIN_P_MAX,
            "bh_q_max": BH_Q_MAX,
            "validation_floor_margin": VALIDATION_FLOOR_MARGIN,
            "beta_significant_negative_required": True,
            "diagnostic_only": True,
            "known_limits": _known_limits(),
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
        raise FileExistsError(PREREG)
    pairs = _load_base_pairs(root)
    grid = grid_definitions(pairs, root)
    hashes = _input_hashes(root)
    if hashes["kline_daily_enriched"] != EXPECTED_KLINE_TREE:
        raise RuntimeError("R621 KLINE tree hash mismatch")
    if hashes["v3_timeseries"] != EXPECTED_V3_TREE:
        raise RuntimeError("R621 v3 tree hash mismatch")
    if confirmed_pair_hash(pairs) != EXPECTED_PAIRS_HASH:
        raise RuntimeError("R621 confirmed pair hash mismatch")
    snapshot = _snapshot_comparability(root, hashes, pairs)
    if not snapshot["pass"]:
        raise RuntimeError(f"R621 snapshot comparability failed: {snapshot}")
    design = scientific_design(pairs=pairs, grid=grid, root=root)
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
            "subperiod_windows": design["subperiod_windows"],
            "pit_end": design["pit_end"],
            "membership_source": str(MEMBERSHIP.relative_to(ROOT)),
            "kline_source": str(KLINE.relative_to(ROOT)),
            "factor_source": str(V3_TIMESERIES.relative_to(ROOT)),
            "macro_source": str(V3_TIMESERIES.relative_to(ROOT)),
        },
        "execution": {
            "matching": "open_t+1",
            "cost_multiplier": 2.0,
            "cost_stress_multiplier": None,
            "cost_warning_multiplier": None,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "gates": design["gates"],
        "falsification_checks": [
            "默认点 (support=0.5, min_active=2) 的 score/core_score/active_factor_count 与 R578.build_score_panel 逐值一致，max abs diff < 1e-10",
            "默认点的 train/validation/recent annual excess 与同快照 R618 full_baseline 重跑一致（容差 1e-8）",
            "12 个主网格点各自完成 train/validation/recent 三个 2x 窗口（36 run）",
            "baseline 与 train 表现最好的 2 个非默认点完成 2025 与 2025Q3 两个窗口（8 run），总计 44 run",
            "所有 44 个 run 的 formal evidence persistence/lookahead/execution_timing 全部通过",
            "BH family 精确为 11 个非默认点，baseline 不进入 BH 家族",
            "primary 选择使用 train、验证护栏、BH q 与负 beta；recent 不参与选择",
            "若不存在合格点，结论必须为 rejected 并保留负知识，不得将默认点包装为优胜",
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
        raise RuntimeError("R621 runner hash no longer matches preregistration")
    expected_hashes = _input_hashes(root)
    for name, digest in expected_hashes.items():
        if prereg["input_hashes"].get(name) != digest:
            raise RuntimeError(f"R621 input changed: {name}")
    pairs = _load_base_pairs(root)
    grid = grid_definitions(pairs, root)
    if prereg["parameters"]["grid"] != grid:
        raise RuntimeError("R621 grid definition changed")
    if prereg["parameters"]["windows"] != {
        name: {"start": str(start), "end": str(end)}
        for name, (start, end) in WINDOWS.items()
    }:
        raise RuntimeError("R621 window definition changed")
    if prereg["parameters"]["subperiod_windows"] != {
        name: {"start": str(start), "end": str(end)}
        for name, (start, end) in SUBPERIOD_WINDOWS.items()
    }:
        raise RuntimeError("R621 subperiod window definition changed")
    if (
        prereg["parameters"]["source_hashes"]["confirmed_pairs_sha256"]
        != confirmed_pair_hash(pairs)
    ):
        raise RuntimeError("R621 confirmed pair hash changed")
    snapshot = _snapshot_comparability(root, expected_hashes, pairs)
    stored_snapshot = prereg["parameters"].get("snapshot_comparability")
    if stored_snapshot is not None and stored_snapshot != snapshot:
        raise RuntimeError("R621 snapshot comparability declaration changed")
    if not snapshot["pass"]:
        raise RuntimeError(f"R621 snapshot is no longer comparable: {snapshot}")
    return {
        "preregistration_sha256": prereg_hash,
        "preregistration": prereg,
        "pairs": pairs,
        "grid": grid,
        "snapshot_comparability": snapshot,
    }


def _pooled_beta(
    raw_daily: dict[str, dict[str, float]],
    hs300: dict[str, float],
) -> dict[str, Any]:
    excess: dict[str, float] = {}
    for window in WINDOWS:
        strategy = raw_daily[window]
        for day, value in strategy.items():
            if day in hs300:
                excess[day] = value - hs300[day]
    return _hac_ols_beta(excess, hs300)


def _variant_row(
    result: dict[str, Any],
    baseline: dict[str, Any],
    pooled_beta: dict[str, Any],
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "variant_id": result["variant_id"],
        "support_threshold": result["support_threshold"],
        "min_active_factors": result["min_active_factors"],
        "is_baseline": result["is_baseline"],
        "panel_stats_full": result["panel_stats_full"],
        "panel_stats_by_window": result["panel_stats_by_window"],
        "beta_pooled": pooled_beta,
    }
    for window in WINDOWS:
        entry = result["windows"][window][COST]
        base = baseline["windows"][window][COST]
        row[window] = {
            "excess_hs300_annual": entry["excess_hs300_annual"],
            "delta_vs_baseline": round(
                float(entry["excess_hs300_annual"]) - float(base["excess_hs300_annual"]),
                8,
            ),
            "strategy_return": entry["strategy_return"],
            "hs300_return": entry["hs300_return"],
            "excess_hs300_total": entry["excess_hs300_total"],
            "returns_observations": entry["returns_observations"],
            "annual_return": entry["annual_return"],
            "sharpe": entry["sharpe"],
            "max_drawdown": entry["max_drawdown"],
            "trade_count": entry["trade_count"],
            "beta": entry["beta"],
            "daily_difference": entry["daily_vs_baseline"],
        }
    row["train_excess_hs300_annual"] = row["train"]["excess_hs300_annual"]
    return row


def _bh_and_selection(rows: list[dict[str, Any]]) -> dict[str, Any]:
    baseline = next(row for row in rows if row["is_baseline"])
    non_default = [row for row in rows if not row["is_baseline"]]
    if len(non_default) != 11:
        raise RuntimeError(f"R621 BH family must be 11 non-default points, got {len(non_default)}")
    p_values = [
        (row["train"]["daily_difference"].get("p_value")) for row in non_default
    ]
    q_values = stats_v2.bh_fdr_qvalues(p_values)
    for row, p_value, q_value in zip(non_default, p_values, q_values, strict=True):
        row["bh_p_value"] = p_value
        row["bh_q_value"] = q_value
        train_delta = float(row["train"]["delta_vs_baseline"])
        validation_floor = float(baseline["validation"]["excess_hs300_annual"]) - VALIDATION_FLOOR_MARGIN
        checks = {
            "train_excess_delta_gt_0": train_delta > TRAIN_DELTA_MIN,
            "train_nw20_p_le_0_20": p_value is not None
            and float(p_value) <= TRAIN_P_MAX,
            "bh_q_le_0_20": q_value is not None and float(q_value) <= BH_Q_MAX,
            "validation_excess_ge_baseline_minus_0_005": float(
                row["validation"]["excess_hs300_annual"]
            )
            >= validation_floor,
            "beta_pooled_significantly_negative": bool(
                row["beta_pooled"].get("beta_significantly_negative")
            ),
        }
        row["selection_checks"] = checks
        row["candidate"] = all(checks.values())
        row["candidate_failed"] = [name for name, passed in checks.items() if not passed]
        row["validation_floor"] = round(validation_floor, 8)
    candidates = [row for row in non_default if row["candidate"]]
    candidates.sort(
        key=lambda row: (
            -float(row["train"]["excess_hs300_annual"]),
            float(row["bh_p_value"]) if row["bh_p_value"] is not None else 1.0,
            float(row["support_threshold"]),
            int(row["min_active_factors"]),
        )
    )
    primary = candidates[0] if candidates else None
    return {
        "bh_family_size": len(non_default),
        "bh_family": [row["variant_id"] for row in non_default],
        "p_values": {
            row["variant_id"]: row.get("bh_p_value") for row in non_default
        },
        "q_values": {
            row["variant_id"]: row.get("bh_q_value") for row in non_default
        },
        "candidates": [row["variant_id"] for row in candidates],
        "primary": (
            {
                "variant_id": primary["variant_id"],
                "support_threshold": primary["support_threshold"],
                "min_active_factors": primary["min_active_factors"],
                "train_excess_hs300_annual": primary["train"]["excess_hs300_annual"],
                "train_delta_vs_baseline": primary["train"]["delta_vs_baseline"],
                "train_nw20_p": primary["bh_p_value"],
                "bh_q": primary["bh_q_value"],
                "validation_excess_hs300_annual": primary["validation"]["excess_hs300_annual"],
                "recent_excess_hs300_annual": primary["recent"]["excess_hs300_annual"],
                "beta_pooled": primary["beta_pooled"],
                "selection_checks": primary["selection_checks"],
            }
            if primary is not None
            else None
        ),
        "research_gate_conclusion": (
            "admitted_for_research" if primary is not None else "rejected"
        ),
        "rule": (
            "train delta > 0; train NW20 two-sided p <= 0.20; BH q over 11 "
            "non-default points <= 0.20; validation >= baseline validation - 0.005; "
            "pooled beta significantly negative at 5%."
        ),
    }


def _select_subperiod_variants(
    rows: list[dict[str, Any]], selection: dict[str, Any]
) -> list[str]:
    """Baseline + train top-2 non-default + primary (filler: next train best).

    The request fixes 4 variants x 2 windows = 8 runs (36 main + 8 = 44 total),
    while also requiring the primary candidate's 2025Q3 improvement.  This
    deterministic rule includes both constraints and de-duplicates.
    """
    baseline = next(row for row in rows if row["is_baseline"])
    non_default = [row for row in rows if not row["is_baseline"]]
    ranked = sorted(
        non_default,
        key=lambda row: (
            -float(row["train"]["excess_hs300_annual"]),
            float(row["bh_p_value"]) if row["bh_p_value"] is not None else 1.0,
            float(row["support_threshold"]),
            int(row["min_active_factors"]),
        ),
    )
    selected = [baseline["variant_id"]]
    for row in ranked[:2]:
        selected.append(row["variant_id"])
    primary = selection.get("primary")
    if primary is not None and primary["variant_id"] not in selected:
        selected.append(primary["variant_id"])
    for row in ranked:
        if len(selected) == 4:
            break
        if row["variant_id"] not in selected:
            selected.append(row["variant_id"])
    return selected[:4]


def _r620e_reference() -> dict[str, Any]:
    verify_sidecar(R620E_RESULT)
    payload = json.loads(R620E_RESULT.read_text(encoding="utf-8"))
    quarterly = (
        ((payload.get("metrics") or {}).get("part_b") or {}).get("2025_quarterly") or []
    )
    q3 = next((row for row in quarterly if row.get("period") == "2025Q3"), None)
    return {
        "research_id": "R620E",
        "result_sha256": sha256(R620E_RESULT),
        "2025Q3_continuous_arithmetic_excess": (
            q3.get("arithmetic_excess") if isinstance(q3, dict) else None
        ),
        "note": (
            "R620E 的 2025Q3 是连续全窗口回测的切片；R621 的 2025Q3 是独立重跑窗口，"
            "起始持仓与预热不同，不能把两者直接相减或混用。"
        ),
    }


def _subperiod_comparison(
    subperiod_result: dict[str, Any],
    baseline_id: str,
) -> dict[str, Any]:
    baseline = subperiod_result[baseline_id]
    output: dict[str, Any] = {}
    for variant_id, result in subperiod_result.items():
        if variant_id == baseline_id:
            continue
        rows: dict[str, Any] = {}
        for subperiod in SUBPERIOD_WINDOWS:
            entry = result["subperiods"][subperiod]
            base = baseline["subperiods"][subperiod]
            rows[subperiod] = {
                "excess_hs300_total_delta": round(
                    float(entry["excess_hs300_total"]) - float(base["excess_hs300_total"]),
                    8,
                ),
                "excess_hs300_annual_delta": round(
                    float(entry["excess_hs300_annual"]) - float(base["excess_hs300_annual"]),
                    8,
                ),
                "strategy_return_delta": round(
                    float(entry["strategy_return"]) - float(base["strategy_return"]), 8
                ),
                "hs300_return_delta": round(
                    float(entry["hs300_return"]) - float(base["hs300_return"]), 8
                ),
                "beta_delta": round(
                    float(entry["beta"]["beta"]) - float(base["beta"]["beta"]), 10
                )
                if entry["beta"].get("beta") is not None
                and base["beta"].get("beta") is not None
                else None,
                "daily_difference": entry["daily_vs_baseline"],
            }
        output[variant_id] = rows
    return output


def _all_formal_evidence(
    main: dict[str, Any], subperiod: dict[str, Any]
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for variant in main.values():
        for window in variant["windows"].values():
            for run in window.values():
                rows.append(run["formal_evidence"])
    for variant in subperiod.values():
        for run in variant["subperiods"].values():
            rows.append(run["formal_evidence"])
    return rows


def _integrity_gate(
    *,
    binding: dict[str, Any],
    main: dict[str, Any],
    subperiod: dict[str, Any],
    baseline_consistency: dict[str, Any],
    snapshot: dict[str, Any],
) -> dict[str, Any]:
    expected_ids = [row["variant_id"] for row in binding["grid"]]
    actual_ids = list(main)
    main_runs = sum(
        len(window)
        for variant in main.values()
        for window in variant["windows"].values()
    )
    sub_runs = sum(len(variant["subperiods"]) for variant in subperiod.values())
    evidence = _all_formal_evidence(main, subperiod)
    standard_check = check_standard_validation_constraints(
        _standard_validation_declaration(), research_type=RESEARCH_TYPE
    )
    checks = {
        "grid_12_points_complete": len(actual_ids) == EXPECTED_GRID_SIZE
        and set(actual_ids) == set(expected_ids),
        "all_36_main_runs_2x_complete": main_runs == EXPECTED_MAIN_RUNS,
        "all_8_subperiod_runs_2x_complete": sub_runs == EXPECTED_SUBPERIOD_RUNS,
        "total_44_runs_complete": main_runs + sub_runs == EXPECTED_TOTAL_RUNS,
        "baseline_score_values_match_r578": bool(
            baseline_consistency["score_check"]["pass"]
        ),
        "baseline_published_coverage_match": bool(
            baseline_consistency["score_check"]["published_coverage_match"]
        ),
        "baseline_matches_r618_same_snapshot": bool(
            baseline_consistency["r618_same_snapshot_check"]["pass"]
        ),
        "all_formal_evidence_pass": len(evidence) == EXPECTED_TOTAL_RUNS
        and all(
            item.get("persistence") == "saved"
            and item.get("lookahead") == "passed"
            and item.get("execution_timing") == "passed"
            for item in evidence
        ),
        "snapshot_comparability": bool(snapshot["pass"]),
        "standard_validation_constraints_pass": bool(standard_check["pass"]),
        "diagnostic_only": True,
        "output_policy_safe": True,
    }
    failed = [name for name, passed in checks.items() if not passed]
    return {
        "checks": checks,
        "failed": failed,
        "pass": not failed,
        "expected_main_runs": EXPECTED_MAIN_RUNS,
        "actual_main_runs": main_runs,
        "expected_subperiod_runs": EXPECTED_SUBPERIOD_RUNS,
        "actual_subperiod_runs": sub_runs,
        "expected_total_runs": EXPECTED_TOTAL_RUNS,
        "actual_total_runs": main_runs + sub_runs,
        "standard_validation_check": standard_check,
    }


def run_study(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    binding = _verify_binding(root)
    pairs = binding["pairs"]
    grid = binding["grid"]
    snapshot = binding["snapshot_comparability"]

    print("[R621] build R578 reference score panel", flush=True)
    r578 = _load_module("research_r578_macro_gated_portfolio")
    reference_panel, reference_candidates, _reference_coverage = r578.build_score_panel(root)
    published_coverage = _published_r578_coverage()

    print("[R621] build parameterized score basis", flush=True)
    basis = _prepare_score_basis(root)
    baseline_variant = next(row for row in grid if row["is_baseline"])
    baseline_panel, baseline_coverage = build_score_panel_parameterized(
        basis,
        pairs,
        support_threshold=float(baseline_variant["support_threshold"]),
        min_active=int(baseline_variant["min_active_factors"]),
    )
    score_check = compare_score_panels(reference_panel, baseline_panel)
    score_check["published_coverage_match"] = _coverage_matches_reference(
        baseline_coverage, published_coverage
    )
    if not score_check["pass"]:
        raise RuntimeError(f"R621 baseline score mismatch: {score_check}")
    if not score_check["published_coverage_match"]:
        raise RuntimeError(
            f"R621 baseline coverage differs from R578: {baseline_coverage} vs {published_coverage}"
        )
    del reference_panel, baseline_panel

    r542 = _load_module("research_r542_recent_failure_attribution")
    r554 = _load_module("research_r554_industry_neutral_confirmation")
    runtime = r542.load_runtime(root)
    service = runtime["p5"].portfolio._service()
    hs300 = r554._load_hs300_returns(service)
    equal_weight = r554._load_equal_weight_returns(reference_candidates)

    main: dict[str, Any] = {}
    raw_daily: dict[str, dict[str, dict[str, float]]] = {}
    baseline_daily: dict[str, dict[str, float]] | None = None
    for index, variant in enumerate(grid, start=1):
        print(
            f"[R621] grid point {index}/{len(grid)} {variant['variant_id']}",
            flush=True,
        )
        result, daily = _run_variant(
            basis=basis,
            variant=variant,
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
        raise RuntimeError("R621 baseline daily returns are missing")
    baseline = main[baseline_variant["variant_id"]]
    r618_check = _r618_baseline_check(baseline, _r618_baseline_expected())
    if not r618_check["pass"]:
        raise RuntimeError(f"R621 baseline does not match R618 rerun: {r618_check}")
    r578_comparison = _r578_published_backtest_comparison(baseline)

    rows: list[dict[str, Any]] = []
    for variant in grid:
        result = main[variant["variant_id"]]
        pooled_beta = _pooled_beta(raw_daily[variant["variant_id"]], hs300)
        rows.append(_variant_row(result, baseline, pooled_beta))
    selection = _bh_and_selection(rows)
    rows.sort(
        key=lambda row: (
            float(row["support_threshold"]),
            int(row["min_active_factors"]),
        )
    )
    subperiod_ids = _select_subperiod_variants(rows, selection)
    if len(subperiod_ids) != 4:
        raise RuntimeError("R621 subperiod variant selection is incomplete")

    print(f"[R621] subperiod variants: {subperiod_ids}", flush=True)
    subperiod: dict[str, Any] = {}
    baseline_sub_daily: dict[str, dict[str, float]] | None = None
    for index, variant_id in enumerate(subperiod_ids, start=1):
        variant = next(row for row in grid if row["variant_id"] == variant_id)
        print(
            f"[R621] subperiod point {index}/{len(subperiod_ids)} {variant_id}",
            flush=True,
        )
        result, daily = _run_subperiod_variant(
            basis=basis,
            variant=variant,
            runtime=runtime,
            service=service,
            hs300=hs300,
            equal_weight=equal_weight,
            baseline_daily=baseline_sub_daily,
        )
        subperiod[variant_id] = result
        if variant_id == baseline_variant["variant_id"]:
            baseline_sub_daily = daily
    if baseline_sub_daily is None:
        raise RuntimeError("R621 baseline subperiod daily returns are missing")

    baseline_consistency = {
        "score_check": score_check,
        "reference": "R578.build_score_panel",
        "baseline_coverage": baseline_coverage,
        "published_r578_coverage": published_coverage,
        "r618_same_snapshot_check": r618_check,
        "r578_published_backtest_comparison": r578_comparison,
    }
    integrity = _integrity_gate(
        binding=binding,
        main=main,
        subperiod=subperiod,
        baseline_consistency=baseline_consistency,
        snapshot=snapshot,
    )
    if not integrity["pass"]:
        raise RuntimeError(f"R621 integrity gate failed: {integrity['failed']}")

    design = scientific_design(pairs=pairs, grid=grid, root=root)
    design["snapshot_comparability"] = snapshot
    conclusion = (
        "diagnostic_only"
        if selection["research_gate_conclusion"] == "admitted_for_research"
        else "rejected"
    )
    negative: list[str] = []
    if conclusion == "rejected":
        negative.append("阈值 0.5/2 在历史网格上未被超越。")
        for row in rows:
            if row["is_baseline"]:
                continue
            if not row["candidate"]:
                negative.append(
                    f"{row['variant_id']} 未通过：{', '.join(row['candidate_failed'])}"
                )
    else:
        negative.append(
            "primary 只是 12 点历史网格最优，不是独立 OOS；不得升级 active 或生成执行输出。"
        )
    negative.extend(
        [
            "R621 不改变 R578 的 admitted_for_research 状态。",
            "No BH admission, no active version, orders, paper target, production enablement, "
            "forward collection, synchronization, scheduler, or network fetch.",
        ]
    )

    metrics = {
        "design": design,
        "baseline_consistency": baseline_consistency,
        "grid_results": main,
        "table_sorted_by_support_and_min_active": rows,
        "bh_and_selection": selection,
        "subperiod_2025": {
            "selection_rule": (
                "baseline + train excess_hs300_annual 最高的 2 个非默认点；"
                "primary 不在其中则加入；不足 4 个 variant 时按 train 表现顺延补足；"
                "tie-break train p、support_threshold、min_active。"
            ),
            "selected_variant_ids": subperiod_ids,
            "variants": subperiod,
            "comparison_vs_baseline": _subperiod_comparison(
                subperiod, baseline_variant["variant_id"]
            ),
            "r620e_reference": _r620e_reference(),
        },
        "standard_validation": _standard_validation_declaration(),
        "integrity": integrity,
    }
    gate_results = {
        "pass": bool(
            integrity["pass"]
            and selection["research_gate_conclusion"] == "admitted_for_research"
        ),
        "execution_pass": bool(integrity["pass"]),
        "research_gate_conclusion": selection["research_gate_conclusion"],
        "checks": integrity["checks"],
        "failed": integrity["failed"],
        "candidate_count": len(selection["candidates"]),
        "bh_family_size": selection["bh_family_size"],
        "primary_variant_id": (
            selection["primary"]["variant_id"] if selection["primary"] else None
        ),
        "selection_rule": selection["rule"],
        "actual_total_runs": integrity["actual_total_runs"],
        "expected_total_runs": integrity["expected_total_runs"],
    }
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "conclusion": conclusion,
        "gate_results": gate_results,
        "metrics": metrics,
        "source_result_hashes": [
            sha256(R578_RESULT),
            sha256(R578_PREREG),
            sha256(R578_RUNNER),
            sha256(R618_RESULT),
            sha256(R618_PREREG),
            sha256(R618_RUNNER),
            sha256(R619_RESULT),
            sha256(R619_PREREG),
            sha256(R619_RUNNER),
            sha256(R620E_RESULT),
            sha256(R620E_PREREG),
            sha256(R620E_RUNNER),
            sha256(R620_T53B_RESULT),
            sha256(R620_T53B_PREREG),
            sha256(R620_T53B_RUNNER),
            sha256(R620A_RESULT),
            sha256(R620A_PREREG),
            confirmed_pair_hash(pairs),
            EXPECTED_KLINE_TREE,
            EXPECTED_V3_TREE,
        ],
        "formal_evidence": None,
        "known_limits": _known_limits(),
        "negative_knowledge": negative,
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }


def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value * 100:.2f}%"


def _num(value: float | None, digits: int = 4) -> str:
    return "n/a" if value is None else f"{value:.{digits}f}"


def render_markdown(payload: dict[str, Any]) -> str:
    m = payload["metrics"]
    design = m["design"]
    baseline = m["baseline_consistency"]
    rows = m["table_sorted_by_support_and_min_active"]
    selection = m["bh_and_selection"]
    subperiod = m["subperiod_2025"]
    integrity = m["integrity"]
    lines = [
        "# R621 — R578 门控阈值敏感性网格（support × min_active）",
        "",
        "> research_type：`diagnostic_simulation`；纯历史 PIT 诊断，不是 project_formal、策略准入或交易建议。",
        "> 12 点网格 = support_threshold {0.3,0.4,0.5,0.6} × min_active {2,3,4}；默认点 (0.5,2) 为 baseline。",
        "",
        "## 结论",
        "",
        f"- 合同结论：`{payload['conclusion']}`",
        f"- research gate：`{payload['gate_results']['research_gate_conclusion']}`",
        f"- 候选数量：{selection['bh_family_size']} 个非默认点中 {len(selection['candidates'])} 个通过全部预注册条件",
    ]
    if selection["primary"] is not None:
        primary = selection["primary"]
        lines.append(
            f"- Primary：`{primary['variant_id']}`（support={primary['support_threshold']}，"
            f"min_active={primary['min_active_factors']}；train excess={_pct(primary['train_excess_hs300_annual'])}，"
            f"train Δ={_pct(primary['train_delta_vs_baseline'])}，BH q={_num(primary['bh_q'])}）"
        )
    else:
        lines.append("- Primary：无")
        lines.append("- 结论：**阈值 0.5/2 在历史网格上未被超越。**")
    lines.extend(
        [
            f"- 实际 run：{integrity['actual_total_runs']} / {integrity['expected_total_runs']}（36 主网格 + 8 子时段）",
            f"- 执行完整性：`{integrity['pass']}`；失败项：{integrity['failed'] or '无'}",
            "",
            "## 1. 基线一致性",
            "",
            "| 项目 | 值 |",
            "|---|---|",
            f"| R578 score 最大绝对差 | `{baseline['score_check']['max_abs_score_diff']}` |",
            f"| R578 core_score 最大绝对差 | `{baseline['score_check']['max_abs_core_score_diff']}` |",
            f"| active_factor_count 逐值一致 | `{baseline['score_check']['active_factor_count_equal']}` |",
            f"| R578 发布 coverage 一致 | `{baseline['score_check']['published_coverage_match']}` |",
            f"| R618 同快照 baseline 一致 | `{baseline['r618_same_snapshot_check']['pass']}`（max delta={baseline['r618_same_snapshot_check']['max_abs_delta']}） |",
            f"| KLINE tree | `{design['snapshot_comparability']['kline_tree_sha256']}` |",
            f"| v3 tree | `{design['snapshot_comparability']['v3_timeseries_tree_sha256']}` |",
            f"| 73 pair hash | `{design['source_hashes']['confirmed_pairs_sha256']}` |",
            "",
            "## 2. 12 点主表（2x，年化相对 HS300）",
            "",
            "| point | train excess | validation excess | recent excess | train Δ vs base | train NW p | BH q | corr train | beta pooled | beta p | active mean | fallback | status |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
        ]
    )
    for row in rows:
        status = "baseline" if row["is_baseline"] else (
            "candidate" if row.get("candidate") else "reject"
        )
        lines.append(
            f"| `{row['variant_id']}` | {_pct(row['train']['excess_hs300_annual'])} | "
            f"{_pct(row['validation']['excess_hs300_annual'])} | {_pct(row['recent']['excess_hs300_annual'])} | "
            f"{_pct(row['train']['delta_vs_baseline'])} | "
            f"{_num(row['train']['daily_difference'].get('p_value'), 5)} | "
            f"{_num(row.get('bh_q_value'), 5)} | "
            f"{_num(row['train']['daily_difference'].get('correlation'), 4)} | "
            f"{_num(row['beta_pooled'].get('beta'), 4)} | "
            f"{_num(row['beta_pooled'].get('beta_p_two_sided'), 6)} | "
            f"{_num(row['panel_stats_full'].get('active_mean_row'), 3)} | "
            f"{_pct(row['panel_stats_full'].get('fallback_share'))} | {status} |"
        )
    lines.extend(
        [
            "",
            "## 3. 防御性 beta（R620 方法：日超额对 HS300 的 NW20 HAC OLS）",
            "",
            "| point | train beta | train p | validation beta | validation p | recent beta | recent p | pooled beta | pooled p | defense status |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---|",
        ]
    )
    for row in rows:
        lines.append(
            f"| `{row['variant_id']}` | {_num(row['train']['beta'].get('beta'), 4)} | "
            f"{_num(row['train']['beta'].get('beta_p_two_sided'), 6)} | "
            f"{_num(row['validation']['beta'].get('beta'), 4)} | "
            f"{_num(row['validation']['beta'].get('beta_p_two_sided'), 6)} | "
            f"{_num(row['recent']['beta'].get('beta'), 4)} | "
            f"{_num(row['recent']['beta'].get('beta_p_two_sided'), 6)} | "
            f"{_num(row['beta_pooled'].get('beta'), 4)} | "
            f"{_num(row['beta_pooled'].get('beta_p_two_sided'), 6)} | "
            f"`{row['beta_pooled'].get('defense_status')}` |"
        )
    lines.extend(
        [
            "",
            "## 4. 2025 与 2025Q3 子时段披露",
            "",
            f"- 选择：`{', '.join(subperiod['selected_variant_ids'])}`",
            f"- 口径：2025 = 2025-01-01..2025-12-31；2025Q3 = 2025-07-01..2025-09-30；独立重跑，不是连续切片。",
            f"- R620E 参考：2025Q3 连续切片算术超额 = `{_pct(subperiod['r620e_reference']['2025Q3_continuous_arithmetic_excess'])}`（仅参考，不可与本节直接相减）。",
            "",
            "| variant | window | strategy | HS300 | excess total | excess annual | Δ excess vs base | beta | beta p | trades |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for variant_id in subperiod["selected_variant_ids"]:
        variant = subperiod["variants"][variant_id]
        for subperiod_name in SUBPERIOD_WINDOWS:
            run = variant["subperiods"][subperiod_name]
            comparison = subperiod["comparison_vs_baseline"].get(variant_id, {}).get(
                subperiod_name, {}
            )
            delta = comparison.get("excess_hs300_total_delta")
            lines.append(
                f"| `{variant_id}` | {subperiod_name} | {_pct(run['strategy_return'])} | "
                f"{_pct(run['hs300_return'])} | {_pct(run['excess_hs300_total'])} | "
                f"{_pct(run['excess_hs300_annual'])} | {_pct(delta)} | "
                f"{_num(run['beta'].get('beta'), 4)} | {_num(run['beta'].get('beta_p_two_sided'), 6)} | "
                f"{run['trade_count']} |"
            )
    lines.extend(
        [
            "",
            "## 5. 选择与 BH",
            "",
            f"- BH family：{selection['bh_family_size']} 个非默认点（baseline 不进入 family）",
            f"- 选择规则：{selection['rule']}",
            f"- 候选：{selection['candidates'] or '无'}",
            "",
            "| point | train NW p | BH q | 候选 | 失败条件 |",
            "|---|---:|---:|---|---|",
        ]
    )
    for row in rows:
        if row["is_baseline"]:
            continue
        lines.append(
            f"| `{row['variant_id']}` | {_num(row.get('bh_p_value'), 5)} | "
            f"{_num(row.get('bh_q_value'), 5)} | `{row.get('candidate')}` | "
            f"{', '.join(row.get('candidate_failed') or []) or '无'} |"
        )
    lines.extend(
        [
            "",
            "## 6. 标准验证与已知限制",
            "",
            "- GBM：`not_applicable` — 纯历史阈值诊断，不做合成行情压力结论。",
            "- parameter MC：`not_applicable` — 本轮是预注册固定的 12 点稳健性诊断，不是参数搜索；没有用 validation/recent 选参。",
            "- 本轮不调用 select_standard_parameter，也不声称参数 MC 已完成。",
            "",
            "### 已知限制",
            "",
            *[f"- {item}" for item in payload["known_limits"]],
            "",
            "## 7. 证据",
            "",
            f"- R578 result SHA-256：`{sha256(R578_RESULT)}`",
            f"- R578 prereg SHA-256：`{sha256(R578_PREREG)}`",
            f"- R578 runner SHA-256：`{sha256(R578_RUNNER)}`",
            f"- R618 result SHA-256：`{sha256(R618_RESULT)}`",
            f"- R619 result SHA-256：`{sha256(R619_RESULT)}`",
            f"- R620E result SHA-256：`{sha256(R620E_RESULT)}`",
            f"- R620-T53B result SHA-256：`{sha256(R620_T53B_RESULT)}`",
            f"- 73 pair SHA-256：`{design['source_hashes']['confirmed_pairs_sha256']}`",
            "",
        ]
    )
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
        operation="r621_gating_threshold_grid_published",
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
                pairs=binding["pairs"], grid=binding["grid"], root=root
            ),
            "input_hashes": _input_hashes(root),
            "snapshot_comparability": binding["snapshot_comparability"],
        }
    if not RESULT.is_file() or not MARKDOWN.is_file():
        raise RuntimeError("R621 result/markdown pair is incomplete")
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
        raise RuntimeError(f"R621 result contract errors: {errors}")
    gate = result.gate_results
    if gate.get("execution_pass") is not True:
        raise RuntimeError("R621 published execution gate did not pass")
    expected_conclusion = (
        "diagnostic_only"
        if gate.get("research_gate_conclusion") == "admitted_for_research"
        else "rejected"
    )
    if result.conclusion != expected_conclusion:
        raise RuntimeError(
            f"R621 conclusion/gate mismatch: {result.conclusion} vs {expected_conclusion}"
        )
    ledger = audit_research_bindings(
        DATA,
        [
            {
                "name": "r621_gating_threshold_grid",
                "operation": "r621_gating_threshold_grid_published",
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
                preflight(ROOT), ensure_ascii=False, indent=2, sort_keys=True, default=str
            )
        )
        return 0
    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R621 result already exists; refusing overwrite")
    payload = run_study(ROOT)
    published = publish_result(payload)
    print(
        json.dumps(
            {
                "research_id": RESEARCH_ID,
                "conclusion": payload["conclusion"],
                "gate": payload["gate_results"],
                "baseline_consistency": {
                    "score_check": payload["metrics"]["baseline_consistency"]["score_check"],
                    "r618_same_snapshot_check": payload["metrics"]["baseline_consistency"]["r618_same_snapshot_check"],
                },
                "bh_and_selection": payload["metrics"]["bh_and_selection"],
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
