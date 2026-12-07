#!/usr/bin/env python3
"""R619: R578 leave-one-factor-out ablation and annual subperiod robustness."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import statistics
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from itertools import pairwise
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

RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_ID = "R619"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r619_factor_ablation_subperiod_preregistration.json"
)
RUNNER = "scripts/research_r619_factor_ablation_subperiod.py"
DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r619_factor_ablation_subperiod_result.json"
MARKDOWN = RESEARCH / "r619_factor_ablation_subperiod_result.md"

R578_RESULT = RESEARCH / "r578_macro_gated_portfolio_result.json"
R578_PREREG = RESEARCH / "r578_macro_gated_portfolio_preregistration.json"
R578_RUNNER = ROOT / "scripts" / "research_r578_macro_gated_portfolio.py"
R618_RESULT = RESEARCH / "r618_macro_ablation_result.json"
R618_PREREG = RESEARCH / "r618_macro_ablation_preregistration.json"
R618_RUNNER = ROOT / "scripts" / "research_r618_macro_ablation.py"
R577A_RESULT = RESEARCH / "r577a_pair_level_gate_amendment_result.json"
R577A_PREREG = RESEARCH / "r577a_pair_level_gate_amendment_preregistration.json"
R577A_RUNNER = ROOT / "scripts" / "research_r577a_pair_level_gate_amendment.py"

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
COSTS = ("2x",)
NW_LAG = 20
BASELINE_TOLERANCE = 1e-10
R618_BASELINE_TOLERANCE = 1e-8
MATERIAL_TOLERANCE = 0.005
EXACT_REDUNDANT_TOLERANCE = 1e-10
STABLE_MIN_POSITIVE = 4
CONCENTRATION_SHARE = 0.5
EXPECTED_FACTOR_PAIR_COUNTS: dict[str, int] = {
    "ext_alt_hs300_cs_spread_60d": 8,
    "ext_alt_hs300_dividend_yield": 5,
    "ext_alt_hs300_fund_holding_ratio_low": 7,
    "ext_alt_hs300_holder_top10_share_chg_qoq": 2,
    "ext_alt_hs300_holder_top10_share_chg_yoy": 4,
    "ext_alt_hs300_idio_vol_20d_low": 7,
    "ext_alt_hs300_idio_vol_40d_low": 7,
    "ext_alt_hs300_idio_vol_60d_low": 6,
    "ext_alt_hs300_lhb_event_count_20d_low": 3,
    "ext_alt_hs300_lhb_inst_net_buy_ratio_20d": 4,
    "ext_alt_hs300_short_ratio_low": 7,
    "ext_alt_hs300_vol_of_vol_20d_low": 8,
    "ext_alt_hs300_vol_of_vol_60d_low": 5,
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
    relative_paths = {
        "r578_result": R578_RESULT,
        "r578_preregistration": R578_PREREG,
        "r578_runner": R578_RUNNER,
        "r618_result": R618_RESULT,
        "r618_preregistration": R618_PREREG,
        "r618_runner": R618_RUNNER,
        "r577a_result": R577A_RESULT,
        "r577a_preregistration": R577A_PREREG,
        "r577a_runner": R577A_RUNNER,
        "membership": MEMBERSHIP,
        "industry": INDUSTRY,
    }
    return {name: root / path.relative_to(ROOT) for name, path in relative_paths.items()}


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


def factor_pair_counts(pairs: list[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in pairs:
        factor_id = str(row["factor_id"])
        counts[factor_id] = counts.get(factor_id, 0) + 1
    return dict(sorted(counts.items()))


def variant_definitions(
    pairs: list[dict[str, Any]] | None = None,
    root: Path = ROOT,
) -> list[dict[str, Any]]:
    pairs = pairs if pairs is not None else _load_base_pairs(root)
    if len(pairs) != 73:
        raise RuntimeError(f"R619 requires the frozen 73-pair set, got {len(pairs)}")
    counts = factor_pair_counts(pairs)
    if counts != dict(sorted(EXPECTED_FACTOR_PAIR_COUNTS.items())):
        raise RuntimeError(f"R619 factor pair counts changed: {counts}")
    factors = sorted(counts)
    if len(factors) != 13:
        raise RuntimeError(f"R619 requires 13 factors, got {len(factors)}")

    specs: list[dict[str, Any]] = [
        {
            "variant_id": "full_baseline",
            "kind": "full_baseline",
            "removed_factors": [],
        }
    ]
    specs.extend(
        {
            "variant_id": f"leave_one__{factor_id}",
            "kind": "leave_one_factor_out",
            "removed_factors": [factor_id],
        }
        for factor_id in factors
    )

    variants: list[dict[str, Any]] = []
    for spec in specs:
        removed = set(spec["removed_factors"])
        variant_pairs = [row for row in pairs if str(row["factor_id"]) not in removed]
        remaining_factors = sorted({str(row["factor_id"]) for row in variant_pairs})
        if len(remaining_factors) != len(factors) - len(removed):
            raise RuntimeError(f"R619 variant lost an unexpected factor: {spec['variant_id']}")
        variants.append(
            {
                **spec,
                "pair_count": len(variant_pairs),
                "pairs_sha256": confirmed_pair_hash(variant_pairs),
                "remaining_factor_count": len(remaining_factors),
                "remaining_factors": remaining_factors,
                "removed_pair_counts": {
                    factor_id: counts[factor_id] for factor_id in sorted(removed)
                },
            }
        )
    return variants


def _variant_pairs(
    pairs: list[dict[str, Any]], variant: dict[str, Any]
) -> list[dict[str, Any]]:
    removed = set(variant["removed_factors"])
    subset = [row for row in pairs if str(row["factor_id"]) not in removed]
    if confirmed_pair_hash(subset) != variant["pairs_sha256"]:
        raise RuntimeError(f"R619 variant pair hash mismatch: {variant['variant_id']}")
    return subset


@contextmanager
def _r578_factor_universe(
    r578: Any,
    pairs: list[dict[str, Any]],
    factor_ids: list[str],
) -> Iterator[None]:
    """Temporarily expose only the variant's remaining factor universe to R578."""
    original_loader = r578.load_confirmed_pairs
    original_directions = dict(r578.FACTOR_DIRECTIONS)
    missing = set(factor_ids) - set(original_directions)
    if missing:
        raise RuntimeError(f"R619 unknown factors: {sorted(missing)}")
    r578.load_confirmed_pairs = lambda root=ROOT: [dict(row) for row in pairs]
    r578.FACTOR_DIRECTIONS = {
        factor_id: original_directions[factor_id] for factor_id in factor_ids
    }
    try:
        yield
    finally:
        r578.load_confirmed_pairs = original_loader
        r578.FACTOR_DIRECTIONS = original_directions


def build_variant_panel(
    root: Path,
    pairs: list[dict[str, Any]],
    variant: dict[str, Any],
) -> tuple[pl.DataFrame, pl.DataFrame, dict[str, Any]]:
    r578 = _load_module("research_r578_macro_gated_portfolio")
    subset = _variant_pairs(pairs, variant)
    remaining = sorted({str(row["factor_id"]) for row in subset})
    if not remaining:
        raise RuntimeError(f"R619 variant has no factors: {variant['variant_id']}")
    with _r578_factor_universe(r578, subset, remaining):
        panel, candidate_panel, coverage = r578.build_score_panel(root)
    if int(panel["score"].drop_nulls().len()) == 0:
        raise RuntimeError(f"R619 variant has no score values: {variant['variant_id']}")
    return panel, candidate_panel, coverage


def _max_abs_diff(left: pl.Series, right: pl.Series) -> float:
    if len(left) != len(right):
        raise ValueError("cannot compare unequal series lengths")
    if not left.is_null().equals(right.is_null()):
        return float("inf")
    diff = (left.cast(pl.Float64) - right.cast(pl.Float64)).abs()
    value = diff.max()
    return 0.0 if value is None else float(value)


def compare_score_panels(
    reference: pl.DataFrame,
    candidate: pl.DataFrame,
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
        raise RuntimeError("R619 source result is not R578")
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
        raise RuntimeError("R619 comparison source is not R618")
    rows = payload["metrics"]["table_sorted_by_train_delta"]
    baseline = next(row for row in rows if row["variant_id"] == "full_baseline")
    return {
        "result_sha256": sha256(R618_RESULT),
        "excess_hs300_annual": {
            window: float(baseline[window]["excess_hs300_annual"])
            for window in WINDOWS
        },
        "confirmed_pair_count": int(payload["metrics"]["design"]["confirmed_pair_count"]),
    }


def _r618_baseline_check(
    baseline: dict[str, Any], expected: dict[str, Any]
) -> dict[str, Any]:
    rows: dict[str, Any] = {}
    max_abs = 0.0
    for window in WINDOWS:
        actual = float(baseline["windows"][window]["2x"]["excess_hs300_annual"])
        reference = float(expected["excess_hs300_annual"][window])
        delta = actual - reference
        max_abs = max(max_abs, abs(delta))
        rows[window] = {
            "r619_excess_hs300_annual": actual,
            "r618_excess_hs300_annual": reference,
            "delta": round(delta, 12),
        }
    return {
        "pass": max_abs <= R618_BASELINE_TOLERANCE,
        "tolerance": R618_BASELINE_TOLERANCE,
        "max_abs_delta": round(max_abs, 12),
        "windows": rows,
        "r618_result_sha256": expected["result_sha256"],
    }


def _r578_published_backtest_comparison(
    baseline: dict[str, Any],
) -> dict[str, Any]:
    r578 = _load_module("research_r578_macro_gated_portfolio")
    payload = json.loads(R578_RESULT.read_text(encoding="utf-8"))
    variant = payload["metrics"]["variants"]["conditional_equal"]
    rows: dict[str, Any] = {}
    for window in ("validation", "recent"):
        entry = variant[window]["2x"] if window == "recent" else variant[window]
        comparison = entry["comparison"]
        published_annual = r578._annualize(
            float(comparison["excess_hs300"]),
            int(comparison["returns_observations"]),
        )
        current = float(baseline["windows"][window]["2x"]["excess_hs300_annual"])
        rows[window] = {
            "r578_published_excess_hs300_annual": round(float(published_annual), 8),
            "r619_current_snapshot_excess_hs300_annual": current,
            "delta": round(current - float(published_annual), 8),
        }
    return {
        "note": (
            "R578 predates the current enriched-kline rematerialization. The "
            "required baseline identity is the score panel against R578.build_score_panel; "
            "absolute backtest levels need not equal the older published run."
        ),
        "windows": rows,
    }


def _subperiod_partition_ok() -> bool:
    names = list(SUBPERIODS)
    if not names:
        return False
    if SUBPERIODS[names[0]][0] != WINDOWS["train"][0]:
        return False
    if SUBPERIODS[names[-1]][1] != WINDOWS["recent"][1]:
        return False
    for previous, current in pairwise(names):
        if SUBPERIODS[previous][1] + timedelta(days=1) != SUBPERIODS[current][0]:
            return False
    return True


def _snapshot_comparability(root: Path, hashes: dict[str, str], pairs: list[dict[str, Any]]) -> dict[str, Any]:
    verify_sidecar(R618_PREREG)
    payload = json.loads(R618_PREREG.read_text(encoding="utf-8"))
    r618_hashes = payload.get("input_hashes") or {}
    r618_pairs = (
        (payload.get("parameters") or {}).get("source_hashes") or {}
    ).get("confirmed_pairs_sha256")
    current_pairs = confirmed_pair_hash(pairs)
    return {
        "r618_preregistration_sha256": sha256(R618_PREREG),
        "kline_tree_sha256": hashes["kline_daily_enriched"],
        "r618_kline_tree_sha256": r618_hashes.get("kline_daily_enriched"),
        "v3_timeseries_tree_sha256": hashes["v3_timeseries"],
        "r618_v3_timeseries_tree_sha256": r618_hashes.get("v3_timeseries"),
        "confirmed_pairs_sha256": current_pairs,
        "r618_confirmed_pairs_sha256": r618_pairs,
        "kline_tree_match": hashes["kline_daily_enriched"] == r618_hashes.get("kline_daily_enriched"),
        "v3_timeseries_tree_match": hashes["v3_timeseries"] == r618_hashes.get("v3_timeseries"),
        "confirmed_pairs_match": current_pairs == r618_pairs,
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
        "r577a_result_sha256": hashes["r577a_result"],
        "r577a_preregistration_sha256": hashes["r577a_preregistration"],
        "r577a_runner_sha256": hashes["r577a_runner"],
        "confirmed_pairs_sha256": confirmed_pair_hash(pairs),
    }
    return {
        "question": (
            "Which of R578's 13 conditional factors carry its train, validation "
            "and recent excess, and is the full-baseline excess broad across "
            "annual subperiods or concentrated in a single year?"
        ),
        "hypothesis": (
            "If removing a factor materially lowers train excess, the factor is a "
            "key contributor; if removal leaves all three windows nearly unchanged, "
            "it is redundant. A full baseline with positive excess in most annual "
            "subperiods is more robust than one whose excess is concentrated."
        ),
        "source_research_id": "R578",
        "source_hashes": source_hashes,
        "method": (
            "Leave-one-factor-out from the frozen R578 conditional_equal 73-pair "
            "composite. Each variant removes all pairs of one factor and reuses "
            "R578.build_score_panel unchanged over the remaining 12 factors, so "
            "_n_active, the <2-active-factor equal-weight fallback, null-as-zero "
            "votes, pair denominators and score/core_score formulas stay R578-native."
        ),
        "variant_count": len(variants),
        "part_a_variant_count": len(variants),
        "part_a_run_count": len(variants) * len(WINDOWS),
        "part_b_variant_count": 4,
        "part_b_run_count": 4 * len(SUBPERIODS),
        "total_run_count": len(variants) * len(WINDOWS) + 4 * len(SUBPERIODS),
        "confirmed_pair_count": len(pairs),
        "factor_count": len(factor_pair_counts(pairs)),
        "factor_pair_counts": factor_pair_counts(pairs),
        "variants": variants,
        "windows": {
            name: {"start": str(start), "end": str(end)}
            for name, (start, end) in WINDOWS.items()
        },
        "subperiods": {
            name: {"start": str(start), "end": str(end)}
            for name, (start, end) in SUBPERIODS.items()
        },
        "subperiod_partition": (
            "2022H2 starts at the frozen full-window start 2022-05-05 and ends "
            "2022-12-31; 2023/2024/2025 are calendar years; 2026YTD ends at the "
            "frozen PIT end 2026-11-05. The five periods are contiguous, "
            "non-overlapping and exactly cover 2022-05-05..2026-11-05."
        ),
        "pit_end": str(WINDOWS["recent"][1]),
        "costs": list(COSTS),
        "top3_selection_rule": (
            "After Part A, rank the 13 leave-one-factor variants by descending "
            "absolute train excess_hs300_annual delta versus full_baseline; ties "
            "by variant_id. Part B runs full_baseline plus the top three."
        ),
        "key_factor_rule": (
            "Key factor = the leave-one variant with the most negative train "
            "excess delta (largest deterioration after removal). Material key "
            f"factors require train delta <= -{MATERIAL_TOLERANCE:g}."
        ),
        "redundant_factor_rule": (
            "A factor is redundant when its removal changes train, validation and "
            f"recent excess by less than {MATERIAL_TOLERANCE:g} in absolute value. "
            f"Exact-zero redundancy uses tolerance {EXACT_REDUNDANT_TOLERANCE:g}."
        ),
        "improving_factor_rule": (
            f"Removal improves train excess when train delta >= +{MATERIAL_TOLERANCE:g}."
        ),
        "daily_difference_metric": {
            "return_source": "R554._curve_returns on each window equity curve",
            "difference": "variant daily strategy return - baseline daily strategy return",
            "newey_west_lag": NW_LAG,
            "p_value": "two-sided normal p for H0 mean difference = 0",
            "correlation": "Pearson correlation of aligned daily strategy returns",
        },
        "subperiod_stability_rule": {
            "positive_count": "number of the five subperiods with excess_hs300_annual > 0",
            "max_positive_share": (
                "max(subperiod excess_hs300_total, 0) divided by the sum of all "
                "positive excess_hs300_total values"
            ),
            "stable": (
                f"positive_count >= {STABLE_MIN_POSITIVE} and max_positive_share "
                f"< {CONCENTRATION_SHARE:g}"
            ),
            "concentrated": (
                f"positive_count <= 2 or max_positive_share >= {CONCENTRATION_SHARE:g}"
            ),
            "mixed": "all other cases",
        },
        "standard_validation": {
            "schema_version": 1,
            "suite_version": "v1",
            "gbm": {
                "required": False,
                "status": "not_applicable",
                "reason": "diagnostic factor attribution; no synthetic-market stress claim",
            },
            "parameter_mc": {
                "required": False,
                "status": "not_applicable",
                "reason": "R578 construction and the 73-pair set are frozen; no parameter search",
            },
            "artifacts": [],
        },
        "gates": {
            "all_14_part_a_variants_complete": True,
            "all_42_part_a_runs_2x_complete": True,
            "all_20_part_b_runs_2x_complete": True,
            "total_62_runs_complete": True,
            "baseline_score_values_match_r578": True,
            "baseline_published_coverage_match": True,
            "baseline_matches_r618_same_snapshot": True,
            "all_formal_evidence_pass": True,
            "subperiod_partition_complete": True,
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


def _known_limits() -> list[str]:
    return [
        "R619 is diagnostic attribution and robustness evidence, not project_formal evidence and not a strategy admission.",
        "The 73 pairs were confirmed by R577A on the same historical factor and macro sample; this ablation is not independent out-of-sample evidence and does not use BH admission.",
        "Removing a factor drops its score contribution and renormalizes the composite over the remaining 12 factors; the delta is not a clean causal effect and is confounded by factor correlations and overlapping macro pairs.",
        "Factor pair multiplicity differs across factors; leaving out a high-pair-count factor can mechanically perturb more daily gate votes than leaving out a low-pair-count factor.",
        "Part B uses annual slices of the same historical sample, not independent out-of-sample periods; 2022H2 is the 2022-05-05..2022-12-31 partial window and 2026YTD ends at the frozen PIT end.",
        "Only the 2x cost is run for all 62 simulations; no 3x or 5x cost stress is claimed.",
        "The baseline score/core_score/active_factor_count are required to match R578.build_score_panel on the current enriched snapshot exactly; absolute backtest levels need not equal R578's older published validation/recent run because enriched klines were rematerialized.",
        "HS300 membership and industry history are reconstruction proxies rather than strict exchange-vintage PIT data.",
        "Equal sizing, open_t+1 execution, no leverage and maximum exposure 100% are frozen from R578.",
        "No active version, orders, paper target, synchronization, collection, scheduler, network fetch, or production enablement is produced.",
    ]


def freeze_preregistration(root: Path = ROOT) -> Path:
    root = Path(root)
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        raise FileExistsError(PREREG)
    pairs = _load_base_pairs(root)
    variants = variant_definitions(pairs, root)
    design = scientific_design(pairs=pairs, variants=variants, root=root)
    hashes = _input_hashes(root)
    snapshot = _snapshot_comparability(root, hashes, pairs)
    if not all(
        snapshot[key]
        for key in ("kline_tree_match", "v3_timeseries_tree_match", "confirmed_pairs_match")
    ):
        raise RuntimeError(f"R619 snapshot is not comparable to R618: {snapshot}")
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
            "cost_stress_multiplier": None,
            "cost_warning_multiplier": None,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "gates": design["gates"],
        "falsification_checks": [
            "baseline score, core_score and active_factor_count match R578.build_score_panel with max absolute diff < 1e-10",
            "baseline train/validation/recent annual excess matches the R618 full_baseline rerun within 1e-8 under the same KLINE tree hash",
            "every leave-one variant removes exactly its declared factor's pairs and retains the other 12 factors",
            "all 14 Part A variants complete train/validation/recent at 2x (42 runs)",
            "full_baseline plus the top three absolute-train-delta variants complete all five subperiods at 2x (20 runs)",
            "all 62 formal evidence receipts save persistence, lookahead and execution timing",
            "the five subperiods are contiguous and exactly cover 2022-05-05..2026-11-05",
            "no BH admission and no active version, orders, paper target or production output",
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
        raise RuntimeError("R619 runner hash no longer matches preregistration")
    expected_hashes = _input_hashes(root)
    for name, digest in expected_hashes.items():
        if prereg["input_hashes"].get(name) != digest:
            raise RuntimeError(f"R619 input changed: {name}")
    pairs = _load_base_pairs(root)
    variants = variant_definitions(pairs, root)
    if prereg["parameters"]["variants"] != variants:
        raise RuntimeError("R619 variant definitions changed")
    if prereg["parameters"]["source_hashes"]["confirmed_pairs_sha256"] != confirmed_pair_hash(pairs):
        raise RuntimeError("R619 confirmed pair hash changed")
    if prereg["parameters"]["subperiods"] != {
        name: {"start": str(start), "end": str(end)}
        for name, (start, end) in SUBPERIODS.items()
    }:
        raise RuntimeError("R619 subperiod definition changed")
    snapshot = _snapshot_comparability(root, expected_hashes, pairs)
    stored_snapshot = prereg["parameters"].get("snapshot_comparability")
    if stored_snapshot is not None and stored_snapshot != snapshot:
        raise RuntimeError("R619 snapshot comparability declaration changed")
    if not all(
        snapshot[key]
        for key in ("kline_tree_match", "v3_timeseries_tree_match", "confirmed_pairs_match")
    ):
        raise RuntimeError(f"R619 snapshot is no longer comparable to R618: {snapshot}")
    return {
        "preregistration_sha256": prereg_hash,
        "preregistration": prereg,
        "pairs": pairs,
        "variants": variants,
        "snapshot_comparability": snapshot,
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
    annual_excess = r578._annualize(
        float(comparison["excess_hs300"]), observations
    )
    return {
        "comparison": comparison,
        "excess_hs300_annual": round(float(annual_excess), 8),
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
        "excess_hs300_total": metrics["comparison"]["excess_hs300"],
        "excess_hs300_annual": metrics["excess_hs300_annual"],
        "returns_observations": metrics["comparison"]["returns_observations"],
        "annual_return": run["stats"].get("annual_return"),
        "sharpe": run["stats"].get("sharpe"),
        "max_drawdown": run["stats"].get("max_drawdown"),
        "stats": run["stats"],
        "trade_count": run["trade_count"],
        "daily_vs_baseline": (
            _difference_stats(daily_returns, baseline_daily_returns)
            if baseline_daily_returns is not None
            else {
                "observations": len(daily_returns),
                "mean_daily_difference": 0.0,
                "newey_west_t": None,
                "p_value": None,
                "correlation": 1.0,
            }
        ),
        "formal_evidence": run["formal_evidence"],
        "daily_returns_sha256": bytes_sha256(
            _canonical({day: round(value, 15) for day, value in sorted(daily_returns.items())})
        ),
    }


def _compact_subperiod_run(
    run: dict[str, Any],
    *,
    subperiod: str,
    cost: str,
    metrics: dict[str, Any],
    daily_returns: dict[str, float],
) -> dict[str, Any]:
    return {
        "subperiod": subperiod,
        "cost": cost,
        "start": run["start"],
        "end": run["end"],
        "strategy_return": metrics["comparison"]["strategy_return"],
        "hs300_return": metrics["comparison"]["hs300_return"],
        "excess_hs300_total": metrics["comparison"]["excess_hs300"],
        "excess_hs300_annual": metrics["excess_hs300_annual"],
        "returns_observations": metrics["comparison"]["returns_observations"],
        "annual_return": run["stats"].get("annual_return"),
        "sharpe": run["stats"].get("sharpe"),
        "max_drawdown": run["stats"].get("max_drawdown"),
        "stats": run["stats"],
        "trade_count": run["trade_count"],
        "formal_evidence": run["formal_evidence"],
        "daily_returns_sha256": bytes_sha256(
            _canonical({day: round(value, 15) for day, value in sorted(daily_returns.items())})
        ),
    }


# R578._run_window calls require_formal_evidence(...) before returning; R619
# deliberately reuses that guarded project backtest helper without duplicating it.
def _run_part_a_variant(
    *,
    root: Path,
    pairs: list[dict[str, Any]],
    variant: dict[str, Any],
    runtime: dict[str, Any],
    service: Any,
    hs300: dict[str, float],
    equal_weight: dict[str, float],
    baseline_daily: dict[tuple[str, str], dict[str, float]] | None,
) -> tuple[dict[str, Any], dict[tuple[str, str], dict[str, float]]]:
    r578 = _load_module("research_r578_macro_gated_portfolio")
    panel, _candidate_panel, coverage = build_variant_panel(root, pairs, variant)
    rows: dict[str, Any] = {}
    raw_daily: dict[tuple[str, str], dict[str, float]] = {}
    for window, (start, end) in WINDOWS.items():
        print(
            f"[R619] PartA {variant['variant_id']} {window} 2x",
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
            cost_label="2x",
            label=f"r619a_{variant['variant_id']}_{window}_2x",
        )
        metrics = _period_metrics(run, hs300, equal_weight)
        returns = _daily_returns(run["curve"])
        reference_daily = (
            baseline_daily.get((window, "2x")) if baseline_daily is not None else None
        )
        rows.setdefault(window, {})["2x"] = _compact_run(
            run,
            window=window,
            cost="2x",
            metrics=metrics,
            daily_returns=returns,
            baseline_daily_returns=reference_daily,
        )
        raw_daily[(window, "2x")] = returns
        del run, prepared
    return {
        "variant_id": variant["variant_id"],
        "kind": variant["kind"],
        "removed_factors": variant["removed_factors"],
        "pair_count": variant["pair_count"],
        "pairs_sha256": variant["pairs_sha256"],
        "remaining_factor_count": variant["remaining_factor_count"],
        "removed_pair_counts": variant["removed_pair_counts"],
        "coverage": coverage,
        "windows": rows,
    }, raw_daily


def _run_part_b_variant(
    *,
    root: Path,
    pairs: list[dict[str, Any]],
    variant: dict[str, Any],
    runtime: dict[str, Any],
    service: Any,
    hs300: dict[str, float],
    equal_weight: dict[str, float],
) -> dict[str, Any]:
    r578 = _load_module("research_r578_macro_gated_portfolio")
    panel, _candidate_panel, coverage = build_variant_panel(root, pairs, variant)
    rows: dict[str, Any] = {}
    for subperiod, (start, end) in SUBPERIODS.items():
        print(
            f"[R619] PartB {variant['variant_id']} {subperiod} 2x",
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
            cost_label="2x",
            label=f"r619b_{variant['variant_id']}_{subperiod}_2x",
        )
        metrics = _period_metrics(run, hs300, equal_weight)
        returns = _daily_returns(run["curve"])
        rows[subperiod] = _compact_subperiod_run(
            run,
            subperiod=subperiod,
            cost="2x",
            metrics=metrics,
            daily_returns=returns,
        )
        del run, prepared
    return {
        "variant_id": variant["variant_id"],
        "kind": variant["kind"],
        "removed_factors": variant["removed_factors"],
        "pair_count": variant["pair_count"],
        "pairs_sha256": variant["pairs_sha256"],
        "remaining_factor_count": variant["remaining_factor_count"],
        "coverage": coverage,
        "subperiods": rows,
    }


def _variant_row(variant_result: dict[str, Any], baseline: dict[str, Any]) -> dict[str, Any]:
    row: dict[str, Any] = {
        "variant_id": variant_result["variant_id"],
        "kind": variant_result["kind"],
        "removed_factors": variant_result["removed_factors"],
        "pair_count": variant_result["pair_count"],
        "remaining_factor_count": variant_result["remaining_factor_count"],
    }
    for window in WINDOWS:
        result = variant_result["windows"][window]["2x"]
        base = baseline["windows"][window]["2x"]
        row[window] = {
            "excess_hs300_annual": result["excess_hs300_annual"],
            "delta_vs_baseline": round(
                result["excess_hs300_annual"] - base["excess_hs300_annual"], 8
            ),
            "daily_difference": result["daily_vs_baseline"],
        }
    row["train_abs_delta"] = abs(row["train"]["delta_vs_baseline"])
    row["classification"] = (
        "baseline" if row["kind"] == "full_baseline" else _factor_classification(row)
    )
    return row


def _factor_classification(row: dict[str, Any]) -> str:
    train_delta = float(row["train"]["delta_vs_baseline"])
    validation_delta = float(row["validation"]["delta_vs_baseline"])
    recent_delta = float(row["recent"]["delta_vs_baseline"])
    if train_delta <= -MATERIAL_TOLERANCE:
        return "material_key"
    if (
        abs(train_delta) < MATERIAL_TOLERANCE
        and abs(validation_delta) < MATERIAL_TOLERANCE
        and abs(recent_delta) < MATERIAL_TOLERANCE
    ):
        return "redundant_material"
    if train_delta >= MATERIAL_TOLERANCE:
        return "removal_improves_train"
    return "secondary"


def _impact_ranking(
    variants: dict[str, Any], baseline: dict[str, Any]
) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    for variant_id, variant_result in variants.items():
        if variant_id == "full_baseline":
            continue
        row = _variant_row(variant_result, baseline)
        if variant_result["kind"] == "leave_one_factor_out":
            rows.append(row)
    rows.sort(key=lambda row: (-row["train_abs_delta"], row["variant_id"]))
    key_row = min(
        rows, key=lambda row: (row["train"]["delta_vs_baseline"], row["variant_id"])
    )
    material_key = [
        row["removed_factors"][0]
        for row in rows
        if row["train"]["delta_vs_baseline"] <= -MATERIAL_TOLERANCE
    ]
    redundant = [
        row["removed_factors"][0]
        for row in rows
        if abs(row["train"]["delta_vs_baseline"]) < MATERIAL_TOLERANCE
        and abs(row["validation"]["delta_vs_baseline"]) < MATERIAL_TOLERANCE
        and abs(row["recent"]["delta_vs_baseline"]) < MATERIAL_TOLERANCE
    ]
    exact_redundant = [
        row["removed_factors"][0]
        for row in rows
        if abs(row["train"]["delta_vs_baseline"]) <= EXACT_REDUNDANT_TOLERANCE
        and abs(row["validation"]["delta_vs_baseline"]) <= EXACT_REDUNDANT_TOLERANCE
        and abs(row["recent"]["delta_vs_baseline"]) <= EXACT_REDUNDANT_TOLERANCE
    ]
    improving = [
        row["removed_factors"][0]
        for row in rows
        if row["train"]["delta_vs_baseline"] >= MATERIAL_TOLERANCE
    ]
    return {
        "ranking": rows,
        "key_factor": key_row["removed_factors"][0],
        "key_factor_train_delta": key_row["train"]["delta_vs_baseline"],
        "material_key_factors": material_key,
        "redundant_factors": redundant,
        "exact_redundant_factors": exact_redundant,
        "improving_factors": improving,
        "material_tolerance": MATERIAL_TOLERANCE,
        "exact_redundant_tolerance": EXACT_REDUNDANT_TOLERANCE,
        "top3_abs_train_delta": [row["removed_factors"][0] for row in rows[:3]],
        "top3_variants": [row["variant_id"] for row in rows[:3]],
    }


def _subperiod_stability(rows: dict[str, Any]) -> dict[str, Any]:
    values = [float(row["excess_hs300_annual"]) for row in rows.values()]
    totals = [float(row["excess_hs300_total"]) for row in rows.values()]
    positive_values = [value for value in values if value > 0.0]
    positive_totals = [max(value, 0.0) for value in totals]
    positive_sum = sum(positive_totals)
    max_share = (
        max(positive_totals) / positive_sum if positive_sum > 0.0 else None
    )
    positive_count = len(positive_values)
    if positive_count >= STABLE_MIN_POSITIVE and (
        max_share is None or max_share < CONCENTRATION_SHARE
    ):
        classification = "stable"
    elif positive_count <= 2 or (
        max_share is not None and max_share >= CONCENTRATION_SHARE
    ):
        classification = "concentrated"
    else:
        classification = "mixed"
    return {
        "positive_excess_subperiods": positive_count,
        "positive_excess_ratio": round(positive_count / len(values), 6),
        "median_excess_hs300_annual": round(float(np.median(values)), 8),
        "min_excess_hs300_annual": round(min(values), 8),
        "max_excess_hs300_annual": round(max(values), 8),
        "max_positive_share": round(float(max_share), 8) if max_share is not None else None,
        "classification": classification,
    }


def _part_b_summary(
    variants: dict[str, Any], baseline_variant_id: str = "full_baseline"
) -> dict[str, Any]:
    baseline = variants[baseline_variant_id]["subperiods"]
    output: dict[str, Any] = {}
    for variant_id, variant in variants.items():
        rows = variant["subperiods"]
        if set(rows) != set(SUBPERIODS):
            raise RuntimeError(f"R619 Part B subperiods incomplete: {variant_id}")
        table: dict[str, Any] = {}
        for subperiod, result in rows.items():
            base = baseline[subperiod]
            table[subperiod] = {
                **result,
                "delta_vs_baseline_excess_annual": round(
                    float(result["excess_hs300_annual"])
                    - float(base["excess_hs300_annual"]),
                    8,
                ),
            }
        summary = _subperiod_stability(table)
        deltas = [
            float(row["delta_vs_baseline_excess_annual"]) for row in table.values()
        ]
        negative_deltas = [value for value in deltas if value < 0.0]
        negative_share_values = [abs(value) for value in negative_deltas]
        negative_sum = sum(negative_share_values)
        summary["negative_delta_subperiods"] = len(negative_deltas)
        if variant_id == baseline_variant_id:
            summary["worst_delta_subperiod"] = None
            summary["worst_delta_vs_baseline"] = None
        else:
            summary["worst_delta_subperiod"] = min(
                table, key=lambda name: float(table[name]["delta_vs_baseline_excess_annual"])
            )
            summary["worst_delta_vs_baseline"] = round(min(deltas), 8)
        summary["max_negative_delta_share"] = (
            round(max(negative_share_values) / negative_sum, 8)
            if negative_sum > 0.0
            else None
        )
        output[variant_id] = {
            "variant_id": variant_id,
            "kind": variant["kind"],
            "removed_factors": variant["removed_factors"],
            "pair_count": variant["pair_count"],
            "subperiods": table,
            "summary": summary,
        }
    return output


def _all_formal_evidence(part_a: dict[str, Any], part_b: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for variant in part_a.values():
        for window in variant["windows"].values():
            for run in window.values():
                rows.append(run["formal_evidence"])
    for variant in part_b.values():
        for run in variant["subperiods"].values():
            rows.append(run["formal_evidence"])
    return rows


def _gate_results(
    *,
    score_check: dict[str, Any],
    coverage_match: bool,
    r618_check: dict[str, Any],
    snapshot_comparability: dict[str, Any],
    part_a: dict[str, Any],
    part_b: dict[str, Any],
    part_b_summary: dict[str, Any],
    expected_variants: list[dict[str, Any]],
    expected_part_b_variant_ids: list[str],
) -> dict[str, Any]:
    expected_part_a_variants = {row["variant_id"] for row in expected_variants}
    actual_part_a_variants = set(part_a)
    expected_part_b_variants = set(expected_part_b_variant_ids)
    actual_part_b_variants = set(part_b)

    actual_part_a_runs = sum(
        cost == "2x"
        for variant in part_a.values()
        for window in variant["windows"].values()
        for cost in window
    )
    actual_part_b_runs = sum(
        len(variant["subperiods"]) for variant in part_b.values()
    )
    formal_evidence = _all_formal_evidence(part_a, part_b)
    checks = {
        "all_14_part_a_variants_complete": (
            actual_part_a_variants == expected_part_a_variants
            and len(actual_part_a_variants) == 14
        ),
        "all_part_a_windows_complete": all(
            set(variant["windows"]) == set(WINDOWS) for variant in part_a.values()
        ),
        "all_42_part_a_runs_2x_complete": actual_part_a_runs == 42,
        "all_part_b_variants_selected": (
            actual_part_b_variants == expected_part_b_variants
            and len(actual_part_b_variants) == 4
        ),
        "all_part_b_subperiods_complete": all(
            set(variant["subperiods"]) == set(SUBPERIODS)
            for variant in part_b.values()
        ),
        "all_20_part_b_runs_2x_complete": actual_part_b_runs == 20,
        "total_62_runs_complete": actual_part_a_runs + actual_part_b_runs == 62,
        "baseline_score_values_match_r578": bool(score_check["pass"]),
        "baseline_published_coverage_match": bool(coverage_match),
        "baseline_matches_r618_same_snapshot": bool(r618_check["pass"]),
        "all_formal_evidence_pass": bool(formal_evidence)
        and len(formal_evidence) == 62
        and all(
            item.get("persistence") == "saved"
            and item.get("lookahead") == "passed"
            and item.get("execution_timing") == "passed"
            for item in formal_evidence
        ),
        "subperiod_partition_complete": _subperiod_partition_ok(),
        "snapshot_comparability": all(
            snapshot_comparability[key]
            for key in ("kline_tree_match", "v3_timeseries_tree_match", "confirmed_pairs_match")
        ),
        "diagnostic_only": True,
    }
    failed = [name for name, passed in checks.items() if not passed]
    return {
        "checks": checks,
        "failed": failed,
        "pass": not failed,
        "expected_part_a_variants": 14,
        "actual_part_a_variants": len(actual_part_a_variants),
        "expected_part_a_runs": 42,
        "actual_part_a_runs": actual_part_a_runs,
        "expected_part_b_variants": 4,
        "actual_part_b_variants": len(actual_part_b_variants),
        "expected_part_b_runs": 20,
        "actual_part_b_runs": actual_part_b_runs,
        "expected_total_runs": 62,
        "actual_total_runs": actual_part_a_runs + actual_part_b_runs,
        "bh_admission_run": False,
    }


def run_study(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    binding = _verify_binding(root)
    pairs = binding["pairs"]
    variants_def = binding["variants"]
    snapshot_comparability = binding["snapshot_comparability"]

    print("[R619] build R578 reference score panel", flush=True)
    r578 = _load_module("research_r578_macro_gated_portfolio")
    reference_panel, reference_candidates, _reference_coverage = r578.build_score_panel(root)
    published_coverage = _published_r578_coverage()

    print("[R619] build baseline variant score panel", flush=True)
    baseline_variant = variants_def[0]
    baseline_panel, _baseline_candidates, baseline_coverage = build_variant_panel(
        root, pairs, baseline_variant
    )
    score_check = compare_score_panels(reference_panel, baseline_panel)
    score_check["published_coverage_match"] = _coverage_matches_reference(
        baseline_coverage, published_coverage
    )
    if not score_check["pass"]:
        raise RuntimeError(f"R619 baseline score mismatch: {score_check}")
    if not score_check["published_coverage_match"]:
        raise RuntimeError(
            f"R619 baseline coverage differs from R578: {baseline_coverage} "
            f"vs {published_coverage}"
        )
    del reference_panel, baseline_panel

    r542 = _load_module("research_r542_recent_failure_attribution")
    r554 = _load_module("research_r554_industry_neutral_confirmation")
    runtime = r542.load_runtime(root)
    service = runtime["p5"].portfolio._service()
    hs300 = r554._load_hs300_returns(service)
    equal_weight = r554._load_equal_weight_returns(reference_candidates)

    part_a: dict[str, Any] = {}
    baseline_daily: dict[tuple[str, str], dict[str, float]] | None = None
    for variant in variants_def:
        result, daily = _run_part_a_variant(
            root=root,
            pairs=pairs,
            variant=variant,
            runtime=runtime,
            service=service,
            hs300=hs300,
            equal_weight=equal_weight,
            baseline_daily=baseline_daily,
        )
        part_a[variant["variant_id"]] = result
        if variant["variant_id"] == "full_baseline":
            baseline_daily = daily
    if baseline_daily is None:
        raise RuntimeError("R619 baseline daily returns are missing")

    baseline = part_a["full_baseline"]
    r618_expected = _r618_baseline_expected()
    r618_check = _r618_baseline_check(baseline, r618_expected)
    if not r618_check["pass"]:
        raise RuntimeError(f"R619 baseline does not match R618 rerun: {r618_check}")
    r578_comparison = _r578_published_backtest_comparison(baseline)

    impact = _impact_ranking(part_a, baseline)
    if len(impact["top3_variants"]) != 3:
        raise RuntimeError("R619 top three factor ablations are incomplete")
    part_b_variant_ids = ["full_baseline", *impact["top3_variants"]]

    part_b: dict[str, Any] = {}
    for variant_id in part_b_variant_ids:
        variant_def = next(
            row for row in variants_def if row["variant_id"] == variant_id
        )
        print(f"[R619] PartB build {variant_id}", flush=True)
        part_b[variant_id] = _run_part_b_variant(
            root=root,
            pairs=pairs,
            variant=variant_def,
            runtime=runtime,
            service=service,
            hs300=hs300,
            equal_weight=equal_weight,
        )
    part_b_summary = _part_b_summary(part_b)
    if set(part_b_summary) != set(part_b_variant_ids):
        raise RuntimeError("R619 Part B summary variant set changed")

    gate = _gate_results(
        score_check=score_check,
        coverage_match=score_check["published_coverage_match"],
        r618_check=r618_check,
        snapshot_comparability=snapshot_comparability,
        part_a=part_a,
        part_b=part_b,
        part_b_summary=part_b_summary,
        expected_variants=variants_def,
        expected_part_b_variant_ids=part_b_variant_ids,
    )
    table_rows = []
    for variant_result in part_a.values():
        table_rows.append(_variant_row(variant_result, baseline))
    table_rows.sort(key=lambda row: (row["train"]["delta_vs_baseline"], row["variant_id"]))

    design = scientific_design(pairs=pairs, variants=variants_def, root=root)
    design["snapshot_comparability"] = snapshot_comparability
    known_limits = _known_limits()
    conclusion = "diagnostic_only" if gate["pass"] else "rejected"
    negative: list[str] = list(gate["failed"])
    if gate["pass"]:
        negative.append(
            "No BH admission: leave-one-factor-out ablation is robustness attribution, "
            "not a search for a superior composition."
        )
    generated_at = datetime.now().astimezone().isoformat(timespec="seconds")
    metrics = {
        "design": design,
        "baseline_consistency": {
            **score_check,
            "reference": "R578.build_score_panel",
            "baseline_coverage": baseline_coverage,
            "published_r578_coverage": published_coverage,
            "r618_same_snapshot_check": r618_check,
            "r578_published_backtest_comparison": r578_comparison,
        },
        "variants": part_a,
        "table_sorted_by_train_delta": table_rows,
        "impact_ranking": impact,
        "part_b": {
            "selected_variant_ids": part_b_variant_ids,
            "selection_rule": design["top3_selection_rule"],
            "subperiods": design["subperiods"],
            "variants": part_b,
            "summary": part_b_summary,
        },
        "gate": gate,
        "standard_validation": design["standard_validation"],
        "snapshot_comparability": snapshot_comparability,
        "known_limits": known_limits,
        "output_policy": design["output_policy"],
    }
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "generated_at": generated_at,
        "conclusion": conclusion,
        "gate_results": gate,
        "metrics": metrics,
        "source_result_hashes": [
            sha256(R578_RESULT),
            sha256(R578_PREREG),
            sha256(R578_RUNNER),
            sha256(R618_RESULT),
            sha256(R618_PREREG),
            sha256(R618_RUNNER),
            sha256(R577A_RESULT),
            sha256(R577A_PREREG),
            sha256(R577A_RUNNER),
            confirmed_pair_hash(pairs),
        ],
        "formal_evidence": None,
        "known_limits": known_limits,
        "negative_knowledge": negative,
        "output_policy": design["output_policy"],
    }


def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value:+.2%}"


def _num(value: float | None, digits: int = 2) -> str:
    return "n/a" if value is None else f"{value:.{digits}f}"


def _short_factor(factor_id: str) -> str:
    return factor_id.removeprefix("ext_alt_hs300_")


def render_markdown(payload: dict[str, Any]) -> str:
    metrics = payload["metrics"]
    baseline = metrics["variants"]["full_baseline"]
    impact = metrics["impact_ranking"]
    gate = payload["gate_results"]
    part_b_summary = metrics["part_b"]["summary"]
    lines = [
        "# R619 R578 因子 leave-one-factor-out 消融与子时段稳健性",
        "",
        "> 研究类型：`diagnostic_simulation`；仅作因子归因/稳健性诊断，不是准入。",
        "> Part A：14 个主变体 = baseline + 13 leave-one-factor；42 个 2x 运行。",
        "> Part B：baseline + Part A |train delta| top-3，共 4 变体 × 5 子时段 = 20 个 2x 运行。",
        f"> 全窗口 PIT 截止 {metrics['design']['pit_end']}；子时段覆盖 2022-05-05..2026-11-05。",
        "",
        "## 结论",
        "",
        f"- 结论：`{payload['conclusion']}`",
        f"- baseline train / validation / recent 年化超额：{_pct(baseline['windows']['train']['2x']['excess_hs300_annual'])} / {_pct(baseline['windows']['validation']['2x']['excess_hs300_annual'])} / {_pct(baseline['windows']['recent']['2x']['excess_hs300_annual'])}",
        f"- 关键 factor（去掉后 train 下降最多）：`{_short_factor(impact['key_factor'])}`，delta {_pct(impact['key_factor_train_delta'])}",
        "- 材料性关键 factor（train delta ≤ -{:.1%}）：{}".format(
            impact["material_tolerance"],
            ", ".join(f"`{_short_factor(item)}`" for item in impact["material_key_factors"])
            if impact["material_key_factors"]
            else "无",
        ),
        "- 冗余 factor（train/validation/recent |delta| < {:.1%}）：{}".format(
            impact["material_tolerance"],
            ", ".join(f"`{_short_factor(item)}`" for item in impact["redundant_factors"])
            if impact["redundant_factors"]
            else "无",
        ),
        "- 去掉后 train 改善（delta ≥ +{:.1%}）：{}".format(
            impact["material_tolerance"],
            ", ".join(f"`{_short_factor(item)}`" for item in impact["improving_factors"])
            if impact["improving_factors"]
            else "无",
        ),
        f"- Part B variants：{', '.join(f'`{item}`' for item in metrics['part_b']['selected_variant_ids'])}",
        "- BH 准入：未执行（`bh_admission_run=false`）。",
        "",
        "## Baseline 一致性",
        "",
        f"- max |score diff|：{metrics['baseline_consistency']['max_abs_score_diff']:.3e}",
        f"- max |core_score diff|：{metrics['baseline_consistency']['max_abs_core_score_diff']:.3e}",
        f"- active_factor_count 全等：{metrics['baseline_consistency']['active_factor_count_equal']}",
        f"- R578 发布 coverage 全等：{metrics['baseline_consistency']['published_coverage_match']}",
        f"- R618 同快照 baseline 最大差：{metrics['baseline_consistency']['r618_same_snapshot_check']['max_abs_delta']:.3e}",
        f"- KLINE tree 与 R618 相同：{metrics['snapshot_comparability']['kline_tree_match']}",
        f"- V3 timeseries tree 与 R618 相同：{metrics['snapshot_comparability']['v3_timeseries_tree_match']}",
        f"- 73-pair hash 与 R618 相同：{metrics['snapshot_comparability']['confirmed_pairs_match']}",
        "",
        "## Part A：14 变体 2x 年化超额（按 train delta 升序）",
        "",
        "| 变体 | 去掉 factor | pairs | 剩余 factors | train | Δtrain | validation | Δval | recent | Δrecent | NW20 p(train) | corr(train) | 分类 |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for row in metrics["table_sorted_by_train_delta"]:
        removed = ", ".join(_short_factor(item) for item in row["removed_factors"]) or "—"
        lines.append(
            "| {variant} | {removed} | {pairs} | {remaining} | {train} | {dtrain} | {val} | {dval} | {recent} | {drecent} | {p} | {corr} | {classification} |".format(
                variant=row["variant_id"].replace("leave_one__ext_alt_hs300_", "leave_one__"),
                removed=removed,
                pairs=row["pair_count"],
                remaining=row["remaining_factor_count"],
                train=_pct(row["train"]["excess_hs300_annual"]),
                dtrain=_pct(row["train"]["delta_vs_baseline"]),
                val=_pct(row["validation"]["excess_hs300_annual"]),
                dval=_pct(row["validation"]["delta_vs_baseline"]),
                recent=_pct(row["recent"]["excess_hs300_annual"]),
                drecent=_pct(row["recent"]["delta_vs_baseline"]),
                p=_num(row["train"]["daily_difference"]["p_value"], 3),
                corr=_num(row["train"]["daily_difference"]["correlation"], 3),
                classification=row["classification"],
            )
        )
    lines += [
        "",
        "## 消融影响排序",
        "",
        "按 |Δtrain excess_hs300_annual| 降序；关键 factor 取 train delta 最负者。",
        "",
        "| rank | factor removed | |Δtrain| | Δtrain |",
        "| ---: | --- | ---: | ---: |",
    ]
    for index, row in enumerate(impact["ranking"], start=1):
        lines.append(
            f"| {index} | `{_short_factor(row['removed_factors'][0])}` | {abs(row['train']['delta_vs_baseline']):.2%} | {_pct(row['train']['delta_vs_baseline'])} |"
        )
    lines += [
        "",
        "## Part B：子时段稳健性",
        "",
        "| variant | 子时段 | start | end | excess annual | sharpe | MDD | Δ vs baseline |",
        "| --- | --- | --- | --- | ---: | ---: | ---: | ---: |",
    ]
    for variant_id in metrics["part_b"]["selected_variant_ids"]:
        variant = part_b_summary[variant_id]
        for subperiod, row in variant["subperiods"].items():
            lines.append(
                f"| `{variant_id.replace('leave_one__ext_alt_hs300_', 'leave_one__')}` | {subperiod} | {row['start']} | {row['end']} | {_pct(row['excess_hs300_annual'])} | {_num(row['sharpe'])} | {_pct(row['max_drawdown'])} | {_pct(row['delta_vs_baseline_excess_annual'])} |"
            )
    lines += [
        "",
        "| variant | 正超额子时段 | 比例 | max positive share | 跨期分类 | 最差 delta 子时段 |",
        "| --- | ---: | ---: | ---: | --- | --- |",
    ]
    for variant_id in metrics["part_b"]["selected_variant_ids"]:
        summary = part_b_summary[variant_id]["summary"]
        lines.append(
            f"| `{variant_id.replace('leave_one__ext_alt_hs300_', 'leave_one__')}` | {summary['positive_excess_subperiods']}/5 | {summary['positive_excess_ratio']:.0%} | {_num(summary['max_positive_share'], 3)} | `{summary['classification']}` | {summary['worst_delta_subperiod'] or '—'} ({_pct(summary['worst_delta_vs_baseline'])}) |"
        )
    lines += [
        "",
        "## Gate",
        "",
    ]
    lines += [
        f"- {name}: {'通过' if passed else '未通过'}"
        for name, passed in gate["checks"].items()
    ]
    lines += [
        "",
        "## 标准验证",
        "",
        "- GBM：`not_applicable`（纯历史因子归因，无合成行情主张）",
        "- parameter MC：`not_applicable`（R578 参数与 73-pair 集冻结，无搜索）",
        "",
        "## 已知限制",
        "",
        *[f"- {item}" for item in payload["known_limits"]],
        "",
        "## 证据",
        "",
        f"- R578 result SHA-256：`{sha256(R578_RESULT)}`",
        f"- R578 prereg SHA-256：`{sha256(R578_PREREG)}`",
        f"- R578 runner SHA-256：`{sha256(R578_RUNNER)}`",
        f"- R618 result SHA-256：`{sha256(R618_RESULT)}`",
        f"- R618 prereg SHA-256：`{sha256(R618_PREREG)}`",
        f"- R618 runner SHA-256：`{sha256(R618_RUNNER)}`",
        f"- 原始 73-pair hash：`{confirmed_pair_hash(_load_base_pairs())}`",
        f"- KLINE tree SHA-256：`{_tree_hash(KLINE)}`",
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
        operation="r619_factor_ablation_subperiod_published",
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
        }
    if not RESULT.is_file() or not MARKDOWN.is_file():
        raise RuntimeError("R619 result/markdown pair is incomplete")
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
        raise RuntimeError(f"R619 result contract errors: {errors}")
    if result.gate_results.get("pass") is not True:
        raise RuntimeError("R619 published gate did not pass")
    ledger = audit_research_bindings(
        DATA,
        [
            {
                "name": "r619_factor_ablation_subperiod",
                "operation": "r619_factor_ablation_subperiod_published",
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
        "gate": result.gate_results,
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
        print(json.dumps(preflight(ROOT), ensure_ascii=False, indent=2, sort_keys=True, default=str))
        return 0
    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R619 result already exists; refusing overwrite")
    payload = run_study(ROOT)
    published = publish_result(payload)
    print(
        json.dumps(
            {
                "research_id": RESEARCH_ID,
                "conclusion": payload["conclusion"],
                "gate": payload["gate_results"],
                "baseline_consistency": payload["metrics"]["baseline_consistency"],
                "key_factor": payload["metrics"]["impact_ranking"]["key_factor"],
                "material_key_factors": payload["metrics"]["impact_ranking"]["material_key_factors"],
                "redundant_factors": payload["metrics"]["impact_ranking"]["redundant_factors"],
                "improving_factors": payload["metrics"]["impact_ranking"]["improving_factors"],
                "top3_variants": payload["metrics"]["impact_ranking"]["top3_variants"],
                "part_b_summary": {
                    key: value["summary"]
                    for key, value in payload["metrics"]["part_b"]["summary"].items()
                },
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
