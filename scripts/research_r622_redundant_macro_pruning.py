#!/usr/bin/env python3
"""R622: R578 redundant macro joint pruning (73 -> 70 pairs) non-inferiority diagnostic."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import statistics
import sys
from collections.abc import Iterator
from contextlib import contextmanager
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

RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_ID = "R622"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r622_redundant_macro_pruning_preregistration.json"
)
RUNNER = "scripts/research_r622_redundant_macro_pruning.py"
DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r622_redundant_macro_pruning_result.json"
MARKDOWN = RESEARCH / "r622_redundant_macro_pruning_result.md"

R578_RUNNER = ROOT / "scripts" / "research_r578_macro_gated_portfolio.py"
R578_PREREG = RESEARCH / "r578_macro_gated_portfolio_preregistration.json"
R578_RESULT = RESEARCH / "r578_macro_gated_portfolio_result.json"
R618_RUNNER = ROOT / "scripts" / "research_r618_macro_ablation.py"
R618_PREREG = RESEARCH / "r618_macro_ablation_preregistration.json"
R618_RESULT = RESEARCH / "r618_macro_ablation_result.json"
R619_RUNNER = ROOT / "scripts" / "research_r619_factor_ablation_subperiod.py"
R619_PREREG = RESEARCH / "r619_factor_ablation_subperiod_preregistration.json"
R619_RESULT = RESEARCH / "r619_factor_ablation_subperiod_result.json"
R620_T53B_RUNNER = ROOT / "scripts" / "research_r620_t53b_final_diagnostic.py"
R620_T53B_PREREG = RESEARCH / "r620_t53b_final_diagnostic_preregistration.json"
R620_T53B_RESULT = RESEARCH / "r620_t53b_final_diagnostic_result.json"
R620E_RUNNER = ROOT / "scripts" / "research_r620e_regime_conditional_attribution.py"
R620E_PREREG = RESEARCH / "r620e_regime_conditional_attribution_preregistration.json"
R620E_RESULT = RESEARCH / "r620e_regime_conditional_attribution_result.json"
R620A_PREREG = RESEARCH / "r620a_regime_conditional_attribution_preregistration.json"
R620A_RESULT = RESEARCH / "r620a_regime_conditional_attribution_result.json"
R621_RUNNER = ROOT / "scripts" / "research_r621_gating_threshold_grid.py"
R621_PREREG = RESEARCH / "r621_gating_threshold_grid_preregistration.json"
R621_RESULT = RESEARCH / "r621_gating_threshold_grid_result.json"
R621A_RUNNER = ROOT / "scripts" / "research_r621a_gating_threshold_grid.py"
R621A_PREREG = RESEARCH / "r621a_gating_threshold_grid_preregistration.json"
R621A_RESULT = RESEARCH / "r621a_gating_threshold_grid_result.json"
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
COST = "2x"
STRESS_COST = "3x"
NW_LAG = 20
BASELINE_TOLERANCE = 1e-10
R618_BASELINE_TOLERANCE = 1e-8
R619_SUBPERIOD_TOLERANCE = 1e-8
NON_INFERIORITY_MARGIN = 0.005
NW20_P_MIN = 0.20
SUBPERIOD_POSITIVE_RETENTION = 0.8
BETA_ALPHA = 0.05

EXPECTED_KLINE_TREE = "5416f9266930322deb344cd874ee3f81fe2169ff2614c3a65fa58d5500a9225b"
EXPECTED_V3_TREE = "735a36af1588a5d3d190c63c6fc9cebbe44eaf31bf41ff45031226ebae17057f"
EXPECTED_PAIRS_HASH = "913e4a6bf45d72ab52d994a8f3d36d5ab9116d338363a8eaeec8c73bbf41060c"
EXPECTED_BASE_PAIRS = 73
EXPECTED_MACROS = 18
EXPECTED_FACTORS = 13
EXPECTED_MAIN_RUNS = 24
EXPECTED_SUBPERIOD_RUNS = 20
EXPECTED_TOTAL_RUNS = 44

VARIANT_SPECS: tuple[dict[str, Any], ...] = (
    {
        "variant_id": "full_baseline",
        "kind": "full_baseline",
        "removed_macros": [],
        "expected_pair_count": 73,
    },
    {
        "variant_id": "drop_margin_safety_z",
        "kind": "leave_one_macro_out",
        "removed_macros": ["margin_safety_z"],
        "expected_pair_count": 71,
    },
    {
        "variant_id": "drop_cpi_yoy",
        "kind": "leave_one_macro_out",
        "removed_macros": ["cpi_yoy"],
        "expected_pair_count": 72,
    },
    {
        "variant_id": "drop_both",
        "kind": "joint_redundant_macro_removal",
        "removed_macros": ["margin_safety_z", "cpi_yoy"],
        "expected_pair_count": 70,
    },
)

OUTPUT_POLICY = {
    "active_version": None,
    "orders_generated": False,
    "paper_target_generated": False,
    "production_enabled": False,
}

SOURCE_RESULT_IDS = [
    "full_baseline",
    "drop_margin_safety_z",
    "drop_cpi_yoy",
    "drop_both",
]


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
        "r619_result": R619_RESULT,
        "r619_preregistration": R619_PREREG,
        "r619_runner": R619_RUNNER,
        "r620_t53b_result": R620_T53B_RESULT,
        "r620_t53b_preregistration": R620_T53B_PREREG,
        "r620_t53b_runner": R620_T53B_RUNNER,
        "r620e_result": R620E_RESULT,
        "r620e_preregistration": R620E_PREREG,
        "r620e_runner": R620E_RUNNER,
        "r620a_result": R620A_RESULT,
        "r620a_preregistration": R620A_PREREG,
        "r621_result": R621_RESULT,
        "r621_preregistration": R621_PREREG,
        "r621_runner": R621_RUNNER,
        "r621a_result": R621A_RESULT,
        "r621a_preregistration": R621A_PREREG,
        "r621a_runner": R621A_RUNNER,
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
    hashes["kline_daily_enriched"] = _tree_hash(root / KLINE.relative_to(ROOT))
    hashes["v3_timeseries"] = _tree_hash(root / V3_TIMESERIES.relative_to(ROOT))
    return hashes


def _load_base_pairs(root: Path = ROOT) -> list[dict[str, Any]]:
    r578 = _load_module("research_r578_macro_gated_portfolio")
    pairs = r578.load_confirmed_pairs(root)
    if len(pairs) != EXPECTED_BASE_PAIRS:
        raise RuntimeError(f"R622 requires the frozen 73-pair set, got {len(pairs)}")
    macros = {str(row["macro_id"]) for row in pairs}
    if len(macros) != EXPECTED_MACROS:
        raise RuntimeError(f"R622 requires 18 macros, got {len(macros)}")
    if "margin_safety_z" not in macros or "cpi_yoy" not in macros:
        raise RuntimeError("R622 target macros are missing from the frozen pair set")
    return pairs


def confirmed_pair_hash(pairs: list[dict[str, Any]]) -> str:
    return bytes_sha256(_canonical(pairs))


def variant_definitions(
    pairs: list[dict[str, Any]] | None = None,
    root: Path = ROOT,
) -> list[dict[str, Any]]:
    pairs = pairs if pairs is not None else _load_base_pairs(root)
    if len(pairs) != EXPECTED_BASE_PAIRS:
        raise RuntimeError(f"R622 requires 73 base pairs, got {len(pairs)}")
    if confirmed_pair_hash(pairs) != EXPECTED_PAIRS_HASH:
        raise RuntimeError("R622 base pair hash mismatch")
    all_factors = {str(row["factor_id"]) for row in pairs}
    if len(all_factors) != EXPECTED_FACTORS:
        raise RuntimeError(f"R622 requires 13 factors, got {len(all_factors)}")

    variants: list[dict[str, Any]] = []
    for spec in VARIANT_SPECS:
        removed = set(str(item) for item in spec["removed_macros"])
        subset = [row for row in pairs if str(row["macro_id"]) not in removed]
        if len(subset) != int(spec["expected_pair_count"]):
            raise RuntimeError(
                f"R622 variant {spec['variant_id']} pair count mismatch: "
                f"{len(subset)} != {spec['expected_pair_count']}"
            )
        factors = {str(row["factor_id"]) for row in subset}
        if factors != all_factors:
            raise RuntimeError(
                f"R622 variant {spec['variant_id']} loses a factor entirely"
            )
        variants.append(
            {
                "variant_id": str(spec["variant_id"]),
                "kind": str(spec["kind"]),
                "removed_macros": list(spec["removed_macros"]),
                "expected_pair_count": int(spec["expected_pair_count"]),
                "pair_count": len(subset),
                "pairs_sha256": confirmed_pair_hash(subset),
            }
        )
    if [row["pair_count"] for row in variants] != [73, 71, 72, 70]:
        raise RuntimeError("R622 pair counts do not match the preregistered 73/71/72/70")
    return variants


def _variant_pairs(
    pairs: list[dict[str, Any]], variant: dict[str, Any]
) -> list[dict[str, Any]]:
    removed = set(str(item) for item in variant["removed_macros"])
    subset = [row for row in pairs if str(row["macro_id"]) not in removed]
    if confirmed_pair_hash(subset) != variant["pairs_sha256"]:
        raise RuntimeError(f"R622 variant pair hash mismatch: {variant['variant_id']}")
    return subset


@contextmanager
def _r578_pair_universe(
    r578: Any,
    pairs: list[dict[str, Any]],
) -> Iterator[None]:
    """Temporarily expose only the variant pair set to R578's original builder."""
    original_loader = r578.load_confirmed_pairs
    r578.load_confirmed_pairs = lambda root=ROOT: [dict(row) for row in pairs]
    try:
        yield
    finally:
        r578.load_confirmed_pairs = original_loader


def build_variant_panel(
    root: Path,
    pairs: list[dict[str, Any]],
    variant: dict[str, Any],
) -> tuple[pl.DataFrame, pl.DataFrame, dict[str, Any]]:
    r578 = _load_module("research_r578_macro_gated_portfolio")
    subset = _variant_pairs(pairs, variant)
    with _r578_pair_universe(r578, subset):
        panel, candidate_panel, coverage = r578.build_score_panel(root)
    if int(panel["score"].drop_nulls().len()) == 0:
        raise RuntimeError(f"R622 variant has no score values: {variant['variant_id']}")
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


def _r618_score_crosscheck(
    root: Path,
    pairs: list[dict[str, Any]],
    variants: list[dict[str, Any]],
    panels: dict[str, pl.DataFrame],
) -> dict[str, Any]:
    """Cross-check every variant panel against R618's published builder path."""
    r618 = _load_module("research_r618_macro_ablation")
    basis = r618._prepare_score_basis(root)
    rows: dict[str, Any] = {}
    passed = True
    for variant in variants:
        candidate, _coverage = r618.build_score_panel_from_pairs(
            basis, _variant_pairs(pairs, variant)
        )
        check = compare_score_panels(panels[variant["variant_id"]], candidate)
        rows[variant["variant_id"]] = {
            "pass": bool(check["pass"]),
            "max_abs_score_diff": check["max_abs_score_diff"],
            "max_abs_core_score_diff": check["max_abs_core_score_diff"],
            "active_factor_count_equal": check["active_factor_count_equal"],
        }
        passed = passed and bool(check["pass"])
    return {"pass": passed, "variants": rows}


def _published_r578_coverage() -> dict[str, Any]:
    verify_sidecar(R578_RESULT)
    payload = json.loads(R578_RESULT.read_text(encoding="utf-8"))
    if payload.get("research_id") != "R578":
        raise RuntimeError("R622 source result is not R578")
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


def _r618_expected() -> dict[str, Any]:
    verify_sidecar(R618_RESULT)
    payload = json.loads(R618_RESULT.read_text(encoding="utf-8"))
    if payload.get("research_id") != "R618":
        raise RuntimeError("R622 comparison source is not R618")
    rows = {
        str(row["variant_id"]): row
        for row in payload["metrics"]["table_sorted_by_train_delta"]
    }
    id_map = {
        "full_baseline": "full_baseline",
        "drop_margin_safety_z": "leave_one__margin_safety_z",
        "drop_cpi_yoy": "leave_one__cpi_yoy",
    }
    variants: dict[str, Any] = {}
    for local_id, remote_id in id_map.items():
        row = rows[remote_id]
        variants[local_id] = {
            "pair_count": int(row["pair_count"]),
            "excess_hs300_annual": {
                window: float(row[window]["excess_hs300_annual"])
                for window in WINDOWS
            },
        }
    stress = payload["metrics"]["stress_3x"]["variants"]["full_baseline"]
    return {
        "result_sha256": sha256(R618_RESULT),
        "variants": variants,
        "baseline_stress_3x": {
            window: float(stress["windows"][window]["3x"]["excess_hs300_annual"])
            for window in WINDOWS
        },
    }


def _r618_reproduction_check(
    variants: dict[str, Any], expected: dict[str, Any]
) -> dict[str, Any]:
    rows: dict[str, Any] = {}
    max_abs_delta = 0.0
    for variant_id, expected_variant in expected["variants"].items():
        window_rows: dict[str, Any] = {}
        for window in WINDOWS:
            current = float(
                variants[variant_id]["windows"][window][COST]["excess_hs300_annual"]
            )
            reference = float(expected_variant["excess_hs300_annual"][window])
            delta = current - reference
            max_abs_delta = max(max_abs_delta, abs(delta))
            window_rows[window] = {
                "r618_excess_hs300_annual": reference,
                "r622_excess_hs300_annual": current,
                "delta": round(delta, 12),
            }
        rows[variant_id] = {
            "pair_count": int(variants[variant_id]["pair_count"]),
            "expected_pair_count": int(expected_variant["pair_count"]),
            "windows": window_rows,
        }
    baseline_stress_rows: dict[str, Any] = {}
    for window in WINDOWS:
        current = float(
            variants["full_baseline"]["windows"][window][STRESS_COST][
                "excess_hs300_annual"
            ]
        )
        reference = float(expected["baseline_stress_3x"][window])
        delta = current - reference
        max_abs_delta = max(max_abs_delta, abs(delta))
        baseline_stress_rows[window] = {
            "r618_excess_hs300_annual": reference,
            "r622_excess_hs300_annual": current,
            "delta": round(delta, 12),
        }
    return {
        "pass": max_abs_delta < R618_BASELINE_TOLERANCE,
        "max_abs_delta": round(max_abs_delta, 12),
        "tolerance": R618_BASELINE_TOLERANCE,
        "r618_result_sha256": expected["result_sha256"],
        "variants": rows,
        "baseline_stress_3x": baseline_stress_rows,
    }


def _r619_expected_baseline_subperiods() -> dict[str, Any]:
    verify_sidecar(R619_RESULT)
    payload = json.loads(R619_RESULT.read_text(encoding="utf-8"))
    if payload.get("research_id") != "R619":
        raise RuntimeError("R622 comparison source is not R619")
    baseline = payload["metrics"]["part_b"]["summary"]["full_baseline"]["subperiods"]
    return {
        "result_sha256": sha256(R619_RESULT),
        "subperiods": {
            name: float(baseline[name]["excess_hs300_annual"])
            for name in SUBPERIODS
        },
    }


def _r619_subperiod_check(
    baseline_variant: dict[str, Any], expected: dict[str, Any]
) -> dict[str, Any]:
    rows: dict[str, Any] = {}
    max_abs_delta = 0.0
    for name in SUBPERIODS:
        current = float(
            baseline_variant["subperiods"][name]["excess_hs300_annual"]
        )
        reference = float(expected["subperiods"][name])
        delta = current - reference
        max_abs_delta = max(max_abs_delta, abs(delta))
        rows[name] = {
            "r619_excess_hs300_annual": reference,
            "r622_excess_hs300_annual": current,
            "delta": round(delta, 12),
        }
    return {
        "pass": max_abs_delta < R619_SUBPERIOD_TOLERANCE,
        "max_abs_delta": round(max_abs_delta, 12),
        "tolerance": R619_SUBPERIOD_TOLERANCE,
        "r619_result_sha256": expected["result_sha256"],
        "subperiods": rows,
    }


def _snapshot_comparability(
    root: Path, hashes: dict[str, str], pairs: list[dict[str, Any]]
) -> dict[str, Any]:
    r618 = json.loads(R618_PREREG.read_text(encoding="utf-8"))
    r619 = json.loads(R619_PREREG.read_text(encoding="utf-8"))
    r618_h = r618.get("input_hashes") or {}
    r619_h = r619.get("input_hashes") or {}
    pairs_hash = confirmed_pair_hash(pairs)
    out = {
        "kline_tree_sha256": hashes["kline_daily_enriched"],
        "v3_timeseries_tree_sha256": hashes["v3_timeseries"],
        "r618_kline_tree_sha256": r618_h.get("kline_daily_enriched"),
        "r619_kline_tree_sha256": r619_h.get("kline_daily_enriched"),
        "r618_v3_timeseries_tree_sha256": r618_h.get("v3_timeseries"),
        "r619_v3_timeseries_tree_sha256": r619_h.get("v3_timeseries"),
        "confirmed_pairs_sha256": pairs_hash,
        "r618_confirmed_pairs_sha256": (
            (r618.get("parameters") or {}).get("source_hashes") or {}
        ).get("confirmed_pairs_sha256"),
        "r619_confirmed_pairs_sha256": (
            (r619.get("parameters") or {}).get("source_hashes") or {}
        ).get("confirmed_pairs_sha256"),
        "expected_kline_tree_sha256": EXPECTED_KLINE_TREE,
        "expected_v3_timeseries_tree_sha256": EXPECTED_V3_TREE,
        "expected_confirmed_pairs_sha256": EXPECTED_PAIRS_HASH,
    }
    out["kline_tree_match"] = (
        out["kline_tree_sha256"]
        == out["r618_kline_tree_sha256"]
        == out["r619_kline_tree_sha256"]
        == EXPECTED_KLINE_TREE
    )
    out["v3_timeseries_tree_match"] = (
        out["v3_timeseries_tree_sha256"]
        == out["r618_v3_timeseries_tree_sha256"]
        == out["r619_v3_timeseries_tree_sha256"]
        == EXPECTED_V3_TREE
    )
    out["confirmed_pairs_match"] = (
        out["confirmed_pairs_sha256"]
        == out["r618_confirmed_pairs_sha256"]
        == out["r619_confirmed_pairs_sha256"]
        == EXPECTED_PAIRS_HASH
    )
    out["pass"] = bool(
        out["kline_tree_match"]
        and out["v3_timeseries_tree_match"]
        and out["confirmed_pairs_match"]
    )
    return out


def _standard_validation_declaration() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "suite_version": "v1",
        "gbm": {
            "required": False,
            "status": "not_applicable",
            "reason": "R622 是纯历史 PIT 的冗余 macro 精简非劣性诊断，不生成合成行情压力或 GBM 结论。",
        },
        "parameter_mc": {
            "required": False,
            "status": "not_applicable",
            "reason": "预注册固定 4 variant 精简验证，非参数搜索",
        },
        "artifacts": [],
    }


def _known_limits() -> list[str]:
    return [
        "R622 是 diagnostic_simulation，仅验证历史冗余 macro 精简的非劣性，不是 project_formal，不是新 alpha 发现，不进入 admitted_for_research。",
        "历史非劣性支持精简，但不得据此升级 active/生产，需独立 OOS。",
        "R578/R618/R619/R620/R621 均来自同一段历史样本；R622 的三窗口与子时段不是独立样本外验证，存在数据窥探与幸存者偏差。",
        "R622 保留 R578 的 null-as-zero 投票、完整 factor-pair 分母与 fallback 规则；不引入 R599 null-aware 修正，也不评价 73 对本身的统计显著性。",
        "R622 的防御性 beta 是 R620 风格 NW20 HAC OLS 日超额~HS300 日收益，按 train/validation/recent 拼接计算；窗口为独立回测，不是一条连续权益曲线，仅作近似复核。",
        "子时段为独立重跑的切片，起始持仓与预热状态与连续全窗口不同，不能与连续切片收益直接混用。",
        "HS300 成分与行业历史是重建代理，不是严格交易所 vintage PIT；存在幸存者偏差与重建偏差。",
        "仅报告 2x 主成本与 3x 压力；没有 5x、容量、冲击成本或流动性结论。",
        "不执行 BH 多重比较准入：主假设只有 drop_both，family_size=1；两个单 macro 对照只用于 R618 复现。",
        "无 active version、订单、纸面目标、生产启用、前向采集、同步、定时任务或网络抓取；PIT 终点为 2026-11-05。",
    ]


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
        "r620e_result_sha256": hashes["r620e_result"],
        "r620e_preregistration_sha256": hashes["r620e_preregistration"],
        "r620e_runner_sha256": hashes["r620e_runner"],
        "r620a_result_sha256": hashes["r620a_result"],
        "r620a_preregistration_sha256": hashes["r620a_preregistration"],
        "r621_result_sha256": hashes["r621_result"],
        "r621_preregistration_sha256": hashes["r621_preregistration"],
        "r621_runner_sha256": hashes["r621_runner"],
        "r621a_result_sha256": hashes["r621a_result"],
        "r621a_preregistration_sha256": hashes["r621a_preregistration"],
        "r621a_runner_sha256": hashes["r621a_runner"],
        "r577a_result_sha256": hashes["r577a_result"],
        "r577a_preregistration_sha256": hashes["r577a_preregistration"],
        "r577a_runner_sha256": hashes["r577a_runner"],
        "confirmed_pairs_sha256": confirmed_pair_hash(pairs),
        "kline_daily_enriched_tree_sha256": hashes["kline_daily_enriched"],
        "v3_timeseries_tree_sha256": hashes["v3_timeseries"],
    }
    return {
        "question": (
            "在 R618 leave-one-macro-out 已发现 margin_safety_z 与 cpi_yoy "
            "三窗口均不恶化的基础上，同时去掉这两个 macro（73→70 pair）"
            "能否在预注册非劣性标准下支持 R578 宏观门控的精简？"
        ),
        "hypothesis": (
            "若 drop_both 相对 full_baseline 在 train 点估计不劣、validation/recent "
            "不超过 0.5pp 回撤、三窗口 NW20 日收益差异 p>0.20、防御性 beta 仍显著为负、"
            "3x train 不劣、且子时段正超额数保持 baseline 的至少 4/5，则支持精简冗余 macro；"
            "否则拒绝。"
        ),
        "source_research_ids": ["R578", "R618", "R619", "R620", "R621"],
        "source_hashes": source_hashes,
        "family": {
            "family_size": 1,
            "hypothesis_id": "drop_both_vs_full_baseline",
            "multiple_comparison_adjustment": "none",
            "note": (
                "唯一主假设是 drop_both 相对 full_baseline 的非劣性；"
                "drop_margin_safety_z 与 drop_cpi_yoy 仅为 R618 复现对照，不进入 BH 家族。"
            ),
        },
        "variant_count": len(variants),
        "variants": variants,
        "pair_counts": {
            row["variant_id"]: row["pair_count"] for row in variants
        },
        "windows": {
            name: {"start": str(start), "end": str(end)}
            for name, (start, end) in WINDOWS.items()
        },
        "subperiods": {
            name: {"start": str(start), "end": str(end)}
            for name, (start, end) in SUBPERIODS.items()
        },
        "pit_end": str(WINDOWS["recent"][1]),
        "costs": [COST],
        "stress_cost": STRESS_COST,
        "run_policy": {
            "main_runs": EXPECTED_MAIN_RUNS,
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
                "R554._period_comparison 算术超额 = strategy total return - HS300 total return；"
                "用 R578._annualize 按 returns_observations 年化"
            ),
            "daily_difference": (
                "candidate daily strategy return - baseline daily strategy return on aligned dates；"
                "NW20 two-sided normal p；Pearson correlation"
            ),
            "defensive_beta": (
                "R620-style OLS: daily excess = alpha + beta * HS300 daily return + error；"
                "Bartlett-kernel Newey-West HAC covariance lag 20；primary beta pools "
                "train/validation/recent independent-window daily pairs；per-window betas disclosed"
            ),
            "beta_significant_rule": "beta < 0 and two-sided normal p < 0.05",
            "subperiod_positive_rule": (
                "number of five subperiods with excess_hs300_annual > 0; "
                "non-inferiority requires drop_both count >= ceil(0.8 * baseline count)"
            ),
            "newey_west_lag": NW_LAG,
        },
        "non_inferiority": {
            "baseline_variant_id": "full_baseline",
            "candidate_variant_id": "drop_both",
            "margin": NON_INFERIORITY_MARGIN,
            "nw20_p_min": NW20_P_MIN,
            "subperiod_positive_retention": SUBPERIOD_POSITIVE_RETENTION,
            "gates": [
                {
                    "gate_id": "train_excess_delta_nonnegative",
                    "rule": "drop_both train excess_hs300_annual - full_baseline train excess_hs300_annual >= 0",
                },
                {
                    "gate_id": "validation_excess_non_inferior_0_5pp",
                    "rule": "drop_both validation excess_hs300_annual >= full_baseline validation excess_hs300_annual - 0.005",
                },
                {
                    "gate_id": "recent_excess_non_inferior_0_5pp",
                    "rule": "drop_both recent excess_hs300_annual >= full_baseline recent excess_hs300_annual - 0.005",
                },
                {
                    "gate_id": "three_window_nw20_p_all_gt_0_20",
                    "rule": "drop_both vs full_baseline NW20 two-sided p > 0.20 in train, validation, and recent",
                },
                {
                    "gate_id": "defensive_beta_significantly_negative",
                    "rule": "drop_both pooled NW20 HAC OLS beta < 0 and two-sided p < 0.05",
                },
                {
                    "gate_id": "stress_3x_train_excess_delta_nonnegative",
                    "rule": "drop_both 3x train excess_hs300_annual - full_baseline 3x train excess_hs300_annual >= 0",
                },
                {
                    "gate_id": "subperiod_positive_count_ge_80pct_baseline",
                    "rule": "drop_both positive subperiod count >= ceil(0.8 * full_baseline positive subperiod count) across 2022H2/2023/2024/2025/2026YTD",
                },
            ],
        },
        "standard_validation": _standard_validation_declaration(),
        "gates": {
            "expected_main_runs": EXPECTED_MAIN_RUNS,
            "expected_subperiod_runs": EXPECTED_SUBPERIOD_RUNS,
            "expected_total_runs": EXPECTED_TOTAL_RUNS,
            "baseline_score_tolerance": BASELINE_TOLERANCE,
            "r618_reproduction_tolerance": R618_BASELINE_TOLERANCE,
            "r619_subperiod_tolerance": R619_SUBPERIOD_TOLERANCE,
            "non_inferiority_margin": NON_INFERIORITY_MARGIN,
            "nw20_p_min": NW20_P_MIN,
            "subperiod_positive_retention": SUBPERIOD_POSITIVE_RETENTION,
            "diagnostic_only": True,
            "bh_family_size": 1,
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
        raise RuntimeError("R622 KLINE tree hash mismatch")
    if hashes["v3_timeseries"] != EXPECTED_V3_TREE:
        raise RuntimeError("R622 v3 tree hash mismatch")
    if confirmed_pair_hash(pairs) != EXPECTED_PAIRS_HASH:
        raise RuntimeError("R622 confirmed pair hash mismatch")
    snapshot = _snapshot_comparability(root, hashes, pairs)
    if not snapshot["pass"]:
        raise RuntimeError(f"R622 snapshot comparability failed: {snapshot}")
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
            "full_baseline 的 score/core_score/active_factor_count 与 R578.build_score_panel 逐值一致，max abs diff < 1e-10",
            "full_baseline、drop_margin_safety_z、drop_cpi_yoy 的 2x 三窗口年化超额与 R618 发布值一致（容差 1e-8）",
            "full_baseline 的五个子时段年化超额与 R619 发布值一致（容差 1e-8）",
            "每个 variant 恰好只移除其声明的 macro pair，且不丢失任何 factor",
            "4 variant × 3 window × 2 cost = 24 个主 run，4 variant × 5 subperiod × 2x = 20 个子时段 run，总计 44 run",
            "所有 44 个 run 的 formal evidence persistence/lookahead/execution_timing 全部通过",
            "7 条非劣性 gate 全部独立计算并逐条披露，任一失败则结论为 rejected",
            "BH family_size=1，仅 drop_both 是主假设；两个单 macro 对照不进入准入",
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
        raise RuntimeError("R622 runner hash no longer matches preregistration")
    expected = _input_hashes(root)
    for name, digest in expected.items():
        if prereg["input_hashes"].get(name) != digest:
            raise RuntimeError(f"R622 input changed: {name}")
    pairs = _load_base_pairs(root)
    variants = variant_definitions(pairs, root)
    if prereg["parameters"]["variants"] != variants:
        raise RuntimeError("R622 variant definitions changed")
    if prereg["parameters"]["source_hashes"]["confirmed_pairs_sha256"] != confirmed_pair_hash(pairs):
        raise RuntimeError("R622 confirmed pair hash changed")
    if expected["kline_daily_enriched"] != EXPECTED_KLINE_TREE:
        raise RuntimeError("R622 KLINE tree hash mismatch")
    if expected["v3_timeseries"] != EXPECTED_V3_TREE:
        raise RuntimeError("R622 v3 tree hash mismatch")
    snapshot = _snapshot_comparability(root, expected, pairs)
    if not snapshot["pass"]:
        raise RuntimeError(f"R622 snapshot comparability failed: {snapshot}")
    return {
        "preregistration": prereg,
        "preregistration_sha256": prereg_hash,
        "pairs": pairs,
        "variants": variants,
        "snapshot_comparability": snapshot,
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
        }
    y = np.asarray([float(excess_returns[day]) for day in days], dtype=np.float64)
    x = np.asarray([float(index_returns[day]) for day in days], dtype=np.float64)
    if not np.all(np.isfinite(y)) or not np.all(np.isfinite(x)):
        raise RuntimeError("R622 HAC regression received non-finite returns")
    if float(np.var(x)) <= 0.0:
        raise RuntimeError("R622 HAC regression index variance is zero")
    design = np.column_stack([np.ones(n, dtype=np.float64), x])
    xtx = design.T @ design
    try:
        inv_xtx = np.linalg.inv(xtx)
    except np.linalg.LinAlgError as exc:
        raise RuntimeError("R622 HAC regression design matrix is singular") from exc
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
        raise RuntimeError("R622 HAC regression beta standard error is zero")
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
        "defense_status": (
            "negative_significant" if significant else "negative_not_significant"
        )
        if beta < 0.0
        else "near_zero_or_positive",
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
        "beta": metrics["beta"],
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
        "excess_hs300_total": metrics["comparison"]["excess_hs300"],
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
            f"[R622] run {variant['variant_id']} {window} {COST},{STRESS_COST}",
            flush=True,
        )
        prepared = r578._prepare(runtime, service, panel, start, end)
        for cost in (COST, STRESS_COST):
            run = r578._run_window(
                runtime,
                service,
                prepared,
                score_field="score",
                sizing="equal",
                start=start,
                end=end,
                cost_label=cost,
                label=f"r622_{variant['variant_id']}_{window}_{cost}",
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
        "kind": variant["kind"],
        "removed_macros": variant["removed_macros"],
        "pair_count": variant["pair_count"],
        "pairs_sha256": variant["pairs_sha256"],
        "windows": rows,
    }, raw_daily


def _run_subperiod_variant(
    *,
    variant: dict[str, Any],
    panel: pl.DataFrame,
    runtime: dict[str, Any],
    service: Any,
    hs300: dict[str, float],
    equal_weight: dict[str, float],
) -> dict[str, Any]:
    r578 = _load_module("research_r578_macro_gated_portfolio")
    rows: dict[str, Any] = {}
    for subperiod, (start, end) in SUBPERIODS.items():
        print(f"[R622] subperiod {variant['variant_id']} {subperiod} {COST}", flush=True)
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
            label=f"r622_{variant['variant_id']}_{subperiod}_{COST}",
        )
        metrics = _period_metrics(run, hs300, equal_weight)
        rows[subperiod] = _compact_subperiod_run(
            run,
            subperiod=subperiod,
            cost=COST,
            metrics=metrics,
        )
        del run, prepared
    return {
        "variant_id": variant["variant_id"],
        "subperiods": rows,
    }


def _pooled_beta(
    raw_daily: dict[tuple[str, str], dict[str, float]],
    hs300: dict[str, float],
) -> dict[str, Any]:
    excess: dict[str, float] = {}
    index: dict[str, float] = {}
    for (window, cost), returns in raw_daily.items():
        if cost != COST:
            continue
        for day, value in returns.items():
            if day in hs300:
                excess[day] = float(value) - float(hs300[day])
                index[day] = float(hs300[day])
    return _hac_ols_beta(excess, index)


def _variant_summary_row(
    variant_result: dict[str, Any], baseline: dict[str, Any]
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "variant_id": variant_result["variant_id"],
        "kind": variant_result["kind"],
        "removed_macros": variant_result["removed_macros"],
        "pair_count": variant_result["pair_count"],
    }
    for window in WINDOWS:
        result = variant_result["windows"][window][COST]
        base = baseline["windows"][window][COST]
        row[window] = {
            "excess_hs300_annual": result["excess_hs300_annual"],
            "excess_hs300_total": result["excess_hs300_total"],
            "delta_vs_baseline": round(
                result["excess_hs300_annual"] - base["excess_hs300_annual"], 8
            ),
            "daily_difference": result["daily_vs_baseline"],
            "beta": result["beta"],
        }
    stress_rows: dict[str, Any] = {}
    baseline_3x = baseline["windows"]
    for window in WINDOWS:
        current = variant_result["windows"][window][STRESS_COST]
        base = baseline_3x[window][STRESS_COST]
        stress_rows[window] = {
            "excess_hs300_annual": current["excess_hs300_annual"],
            "delta_vs_baseline": round(
                current["excess_hs300_annual"] - base["excess_hs300_annual"], 8
            ),
        }
    row["stress_3x"] = stress_rows
    row["beta_pooled"] = variant_result["beta_pooled"]
    row["subperiods"] = variant_result["subperiods"]
    row["subperiod_positive_count"] = sum(
        1
        for item in variant_result["subperiods"].values()
        if float(item["excess_hs300_annual"]) > 0.0
    )
    return row


def _non_inferiority(
    table: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    baseline = table["full_baseline"]
    candidate = table["drop_both"]
    checks: dict[str, bool] = {}
    values: dict[str, Any] = {}
    for window in ("train", "validation", "recent"):
        b = float(baseline[window]["excess_hs300_annual"])
        c = float(candidate[window]["excess_hs300_annual"])
        delta = c - b
        values[window] = {
            "baseline_excess_hs300_annual": b,
            "candidate_excess_hs300_annual": c,
            "delta": round(delta, 12),
        }
    checks["train_excess_delta_nonnegative"] = (
        values["train"]["delta"] >= 0.0
    )
    checks["validation_excess_non_inferior_0_5pp"] = (
        values["validation"]["delta"] >= -NON_INFERIORITY_MARGIN
    )
    checks["recent_excess_non_inferior_0_5pp"] = (
        values["recent"]["delta"] >= -NON_INFERIORITY_MARGIN
    )
    p_values = {
        window: (
            candidate[window]["daily_difference"].get("p_value")
            if candidate[window]["daily_difference"].get("p_value") is not None
            else 1.0
        )
        for window in ("train", "validation", "recent")
    }
    checks["three_window_nw20_p_all_gt_0_20"] = all(
        float(p) > NW20_P_MIN for p in p_values.values()
    )
    beta = candidate["beta_pooled"]
    beta_p_value = beta.get("beta_p_two_sided")
    checks["defensive_beta_significantly_negative"] = bool(
        beta.get("beta") is not None
        and float(beta["beta"]) < 0.0
        and beta_p_value is not None
        and float(beta_p_value) < BETA_ALPHA
    )
    stress_delta = float(
        candidate["stress_3x"]["train"]["delta_vs_baseline"]
    )
    checks["stress_3x_train_excess_delta_nonnegative"] = stress_delta >= 0.0
    base_positive = int(baseline["subperiod_positive_count"])
    candidate_positive = int(candidate["subperiod_positive_count"])
    required = int(math.ceil(SUBPERIOD_POSITIVE_RETENTION * base_positive))
    checks["subperiod_positive_count_ge_80pct_baseline"] = (
        candidate_positive >= required
    )
    failed = [name for name, passed in checks.items() if not passed]
    values["nw20_p"] = {
        window: round(float(p), 8) for window, p in p_values.items()
    }
    values["beta_pooled"] = beta
    values["stress_3x_train"] = {
        "baseline_excess_hs300_annual": float(
            baseline["stress_3x"]["train"]["excess_hs300_annual"]
        ),
        "candidate_excess_hs300_annual": float(
            candidate["stress_3x"]["train"]["excess_hs300_annual"]
        ),
        "delta": stress_delta,
    }
    values["subperiod_positive"] = {
        "baseline_count": base_positive,
        "candidate_count": candidate_positive,
        "required_minimum": required,
        "retention": SUBPERIOD_POSITIVE_RETENTION,
    }
    passed = not failed
    return {
        "baseline_variant_id": "full_baseline",
        "candidate_variant_id": "drop_both",
        "margin": NON_INFERIORITY_MARGIN,
        "nw20_p_min": NW20_P_MIN,
        "checks": checks,
        "failed": failed,
        "pass": passed,
        "research_gate_conclusion": (
            "pruning_supported" if passed else "rejected"
        ),
        "values": values,
    }


def _execution_checks(
    *,
    variants: dict[str, Any],
    subperiods: dict[str, Any],
    score_check: dict[str, Any],
    coverage_match: bool,
    r618_check: dict[str, Any],
    r619_check: dict[str, Any],
    expected_variants: list[dict[str, Any]],
) -> dict[str, Any]:
    actual_main = sum(
        cost in (COST, STRESS_COST)
        for variant in variants.values()
        for window in variant["windows"].values()
        for cost in window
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
    checks = {
        "all_variants_present": set(variants) == {
            row["variant_id"] for row in expected_variants
        },
        "main_runs_24_complete": actual_main == EXPECTED_MAIN_RUNS,
        "subperiod_runs_20_complete": actual_subperiod == EXPECTED_SUBPERIOD_RUNS,
        "total_runs_44_complete": actual_main + actual_subperiod
        == EXPECTED_TOTAL_RUNS,
        "all_windows_complete": all(
            set(variant["windows"]) == set(WINDOWS)
            and all(set(costs) == {COST, STRESS_COST} for costs in variant["windows"].values())
            for variant in variants.values()
        ),
        "all_subperiods_complete": all(
            set(variant["subperiods"]) == set(SUBPERIODS)
            for variant in subperiods.values()
        ),
        "baseline_score_values_match_r578": bool(score_check["pass"]),
        "baseline_published_coverage_match": bool(coverage_match),
        "r618_reproduction_pass": bool(r618_check["pass"]),
        "r619_subperiod_reproduction_pass": bool(r619_check["pass"]),
        "all_formal_evidence_pass": bool(formal_evidence)
        and all(
            item.get("persistence") == "saved"
            and item.get("lookahead") == "passed"
            and item.get("execution_timing") == "passed"
            for item in formal_evidence
        ),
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
        "bh_admission_run": False,
        "bh_family_size": 1,
    }


def run_study(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    binding = _verify_binding(root)
    pairs = binding["pairs"]
    variants_def = binding["variants"]

    print("[R622] build R578 reference score panel", flush=True)
    r578 = _load_module("research_r578_macro_gated_portfolio")
    reference_panel, reference_candidates, _reference_coverage = r578.build_score_panel(root)
    published_coverage = _published_r578_coverage()

    print("[R622] build 4 variant score panels", flush=True)
    panels: dict[str, pl.DataFrame] = {}
    coverages: dict[str, dict[str, Any]] = {}
    for variant in variants_def:
        panel, _candidate_panel, coverage = build_variant_panel(root, pairs, variant)
        panels[variant["variant_id"]] = panel
        coverages[variant["variant_id"]] = coverage
        if coverage.get("rows") != published_coverage.get("rows"):
            raise RuntimeError(f"R622 coverage row mismatch: {variant['variant_id']}")
    baseline_panel = panels["full_baseline"]
    score_check = compare_score_panels(reference_panel, baseline_panel)
    score_check["published_coverage_match"] = _coverage_matches_reference(
        coverages["full_baseline"], published_coverage
    )
    if not score_check["pass"]:
        raise RuntimeError(f"R622 baseline score mismatch: {score_check}")
    if not score_check["published_coverage_match"]:
        raise RuntimeError(
            f"R622 baseline coverage differs from R578: "
            f"{coverages['full_baseline']} vs {published_coverage}"
        )
    print("[R622] cross-check variant panels against R618 builder", flush=True)
    r618_score_crosscheck = _r618_score_crosscheck(
        root, pairs, variants_def, panels
    )
    if not r618_score_crosscheck["pass"]:
        raise RuntimeError(
            f"R622 R618 score cross-check failed: {r618_score_crosscheck}"
        )
    del reference_panel

    r542 = _load_module("research_r542_recent_failure_attribution")
    r554 = _load_module("research_r554_industry_neutral_confirmation")
    runtime = r542.load_runtime(root)
    service = runtime["p5"].portfolio._service()
    hs300 = r554._load_hs300_returns(service)
    equal_weight = r554._load_equal_weight_returns(reference_candidates)

    main: dict[str, Any] = {}
    raw_daily: dict[str, dict[tuple[str, str], dict[str, float]]] = {}
    baseline_daily: dict[tuple[str, str], dict[str, float]] | None = None
    for index, variant in enumerate(variants_def, start=1):
        print(
            f"[R622] main variant {index}/{len(variants_def)} {variant['variant_id']}",
            flush=True,
        )
        result, daily = _run_variant_windows(
            variant=variant,
            panel=panels[variant["variant_id"]],
            runtime=runtime,
            service=service,
            hs300=hs300,
            equal_weight=equal_weight,
            baseline_daily=baseline_daily,
        )
        main[variant["variant_id"]] = result
        raw_daily[variant["variant_id"]] = daily
        if variant["variant_id"] == "full_baseline":
            baseline_daily = daily
    if baseline_daily is None:
        raise RuntimeError("R622 baseline daily returns are missing")

    for variant_id, result in main.items():
        result["beta_pooled"] = _pooled_beta(raw_daily[variant_id], hs300)

    print("[R622] run 5 subperiods for 4 variants", flush=True)
    subperiod_results: dict[str, Any] = {}
    for index, variant in enumerate(variants_def, start=1):
        print(
            f"[R622] subperiod variant {index}/{len(variants_def)} {variant['variant_id']}",
            flush=True,
        )
        result = _run_subperiod_variant(
            variant=variant,
            panel=panels[variant["variant_id"]],
            runtime=runtime,
            service=service,
            hs300=hs300,
            equal_weight=equal_weight,
        )
        subperiod_results[variant["variant_id"]] = result
        main[variant["variant_id"]]["subperiods"] = result["subperiods"]

    r618_check = _r618_reproduction_check(main, _r618_expected())
    if not r618_check["pass"]:
        raise RuntimeError(f"R622 R618 reproduction failed: {r618_check}")
    r619_check = _r619_subperiod_check(
        main["full_baseline"], _r619_expected_baseline_subperiods()
    )
    if not r619_check["pass"]:
        raise RuntimeError(f"R622 R619 subperiod reproduction failed: {r619_check}")

    table_list = [
        _variant_summary_row(main[variant["variant_id"]], main["full_baseline"])
        for variant in variants_def
    ]
    table = {row["variant_id"]: row for row in table_list}
    non_inferiority = _non_inferiority(table)
    execution = _execution_checks(
        variants=main,
        subperiods=subperiod_results,
        score_check=score_check,
        coverage_match=score_check["published_coverage_match"],
        r618_check=r618_check,
        r619_check=r619_check,
        expected_variants=variants_def,
    )
    passed = bool(execution["pass"] and non_inferiority["pass"])
    conclusion = "diagnostic_only" if passed else "rejected"

    baseline_consistency = {
        "score_check": score_check,
        "r618_score_crosscheck": r618_score_crosscheck,
        "reference": "R578.build_score_panel",
        "baseline_coverage": coverages["full_baseline"],
        "published_r578_coverage": published_coverage,
        "variant_coverages": coverages,
        "r618_reproduction": r618_check,
        "r619_subperiod_reproduction": r619_check,
        "snapshot_comparability": binding["snapshot_comparability"],
    }
    design = scientific_design(pairs=pairs, variants=variants_def, root=root)
    design["snapshot_comparability"] = binding["snapshot_comparability"]

    negative: list[str] = []
    if passed:
        negative.append(
            "历史非劣性支持精简，但不得据此升级 active/生产，需独立 OOS"
        )
        negative.append(
            "R622 是 diagnostic_simulation，不是新 alpha 发现，不进入 admitted_for_research。"
        )
    else:
        negative.append("R622 非劣性检验未通过。")
        for name in non_inferiority["failed"]:
            negative.append(f"非劣 gate 未通过：{name}")
        for name in execution["failed"]:
            negative.append(f"执行/一致性检查未通过：{name}")
    negative.extend(
        [
            "BH family_size=1；两个单 macro 对照只用于 R618 复现，不进入 BH 家族。",
            "无 active version、订单、纸面目标、生产启用、前向采集、同步、定时任务或网络抓取。",
        ]
    )

    gate_results = {
        "pass": passed,
        "execution_pass": bool(execution["pass"]),
        "research_gate_conclusion": "pruning_supported" if passed else "rejected",
        "checks": execution["checks"],
        "failed": execution["failed"] + non_inferiority["failed"],
        "actual_main_runs": execution["actual_main_runs"],
        "actual_subperiod_runs": execution["actual_subperiod_runs"],
        "actual_total_runs": execution["actual_total_runs"],
        "expected_main_runs": execution["expected_main_runs"],
        "expected_subperiod_runs": execution["expected_subperiod_runs"],
        "expected_total_runs": execution["expected_total_runs"],
        "bh_admission_run": False,
        "bh_family_size": 1,
        "non_inferiority": non_inferiority,
    }

    metrics = {
        "design": design,
        "baseline_consistency": baseline_consistency,
        "variants": main,
        "table": table_list,
        "non_inferiority": non_inferiority,
        "execution": execution,
        "run_inventory": {
            "variants": [row["variant_id"] for row in variants_def],
            "main_runs": EXPECTED_MAIN_RUNS,
            "subperiod_runs": EXPECTED_SUBPERIOD_RUNS,
            "total_runs": EXPECTED_TOTAL_RUNS,
            "windows": list(WINDOWS),
            "subperiods": list(SUBPERIODS),
        },
        "standard_validation": _standard_validation_declaration(),
        "known_limits": _known_limits(),
        "output_policy": dict(OUTPUT_POLICY),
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
            sha256(R620_T53B_RESULT),
            sha256(R620_T53B_PREREG),
            sha256(R620_T53B_RUNNER),
            sha256(R620E_RESULT),
            sha256(R620E_PREREG),
            sha256(R620E_RUNNER),
            sha256(R620A_RESULT),
            sha256(R620A_PREREG),
            sha256(R621_RESULT),
            sha256(R621_PREREG),
            sha256(R621_RUNNER),
            sha256(R621A_RESULT),
            sha256(R621A_PREREG),
            sha256(R621A_RUNNER),
            confirmed_pair_hash(pairs),
        ],
        "formal_evidence": None,
        "known_limits": _known_limits(),
        "negative_knowledge": negative,
        "output_policy": dict(OUTPUT_POLICY),
    }


def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value:+.2%}"


def _num(value: float | None, digits: int = 3) -> str:
    return "n/a" if value is None else f"{value:.{digits}f}"


def render_markdown(payload: dict[str, Any]) -> str:
    metrics = payload["metrics"]
    table = {row["variant_id"]: row for row in metrics["table"]}
    baseline = table["full_baseline"]
    candidate = table["drop_both"]
    ni = payload["gate_results"]["non_inferiority"]
    execution = metrics["execution"]
    lines = [
        "# R622 R578 冗余 macro 联合精简验证",
        "",
        "> 研究类型：`diagnostic_simulation`；仅作历史非劣性诊断，不是 `project_formal`，不是准入。",
        "> 4 个预注册 variant：full_baseline 73 pair / drop_margin_safety_z 71 / drop_cpi_yoy 72 / drop_both 70。",
        "> 窗口：train / validation / recent；额外 2022H2 / 2023 / 2024 / 2025 / 2026YTD；PIT 截止 2026-11-05。",
        "> 主成本 2x；3x 为全 4 variant 成本压力。44 run = 4×3×2 + 4×5。",
        "",
        "## 结论",
        "",
        f"- 结论：`{payload['conclusion']}`",
        f"- research gate：`{payload['gate_results']['research_gate_conclusion']}`",
        f"- 主假设：`drop_both` vs `full_baseline`",
        f"- full_baseline train / validation / recent 年化超额：{_pct(baseline['train']['excess_hs300_annual'])} / {_pct(baseline['validation']['excess_hs300_annual'])} / {_pct(baseline['recent']['excess_hs300_annual'])}",
        f"- drop_both train / validation / recent 年化超额：{_pct(candidate['train']['excess_hs300_annual'])} / {_pct(candidate['validation']['excess_hs300_annual'])} / {_pct(candidate['recent']['excess_hs300_annual'])}",
        "",
        "## Baseline 一致性",
        "",
        f"- max |score diff| vs R578：{metrics['baseline_consistency']['score_check']['max_abs_score_diff']:.3e}",
        f"- max |core_score diff|：{metrics['baseline_consistency']['score_check']['max_abs_core_score_diff']:.3e}",
        f"- active_factor_count 全等：{metrics['baseline_consistency']['score_check']['active_factor_count_equal']}",
        f"- R578 发布 coverage 全等：{metrics['baseline_consistency']['score_check']['published_coverage_match']}",
        f"- R618 复现 max |Δ|：{metrics['baseline_consistency']['r618_reproduction']['max_abs_delta']:.3e}（阈值 {R618_BASELINE_TOLERANCE:g}）",
        f"- R619 子时段复现 max |Δ|：{metrics['baseline_consistency']['r619_subperiod_reproduction']['max_abs_delta']:.3e}（阈值 {R619_SUBPERIOD_TOLERANCE:g}）",
        "",
        "## 4 variant：2x 年化超额与相对 baseline",
        "",
        "| 变体 | pairs | train | Δtrain | validation | Δval | recent | Δrecent | train NW20 p | val NW20 p | recent NW20 p | corr(train) |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in metrics["table"]:
        lines.append(
            f"| `{row['variant_id']}` | {row['pair_count']} | "
            f"{_pct(row['train']['excess_hs300_annual'])} | {_pct(row['train']['delta_vs_baseline'])} | "
            f"{_pct(row['validation']['excess_hs300_annual'])} | {_pct(row['validation']['delta_vs_baseline'])} | "
            f"{_pct(row['recent']['excess_hs300_annual'])} | {_pct(row['recent']['delta_vs_baseline'])} | "
            f"{_num(row['train']['daily_difference'].get('p_value'))} | "
            f"{_num(row['validation']['daily_difference'].get('p_value'))} | "
            f"{_num(row['recent']['daily_difference'].get('p_value'))} | "
            f"{_num(row['train']['daily_difference'].get('correlation'), 4)} |"
        )
    lines += [
        "",
        "## 防御性 beta（NW20 HAC OLS；日超额 ~ HS300 日收益）",
        "",
        "| 变体 | train beta | val beta | recent beta | pooled beta | pooled p | 显著为负 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for row in metrics["table"]:
        bp = row["beta_pooled"]
        lines.append(
            f"| `{row['variant_id']}` | {_num(row['train']['beta'].get('beta'), 4)} | "
            f"{_num(row['validation']['beta'].get('beta'), 4)} | "
            f"{_num(row['recent']['beta'].get('beta'), 4)} | "
            f"{_num(bp.get('beta'), 4)} | {_num(bp.get('beta_p_two_sided'), 6)} | "
            f"{bp.get('beta_significantly_negative')} |"
        )
    lines += [
        "",
        "## 2x vs 3x 成本对比",
        "",
        "| 变体 | train 2x | train 3x | Δtrain 3x vs base | val 2x | val 3x | recent 2x | recent 3x |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in metrics["table"]:
        lines.append(
            f"| `{row['variant_id']}` | {_pct(row['train']['excess_hs300_annual'])} | "
            f"{_pct(row['stress_3x']['train']['excess_hs300_annual'])} | "
            f"{_pct(row['stress_3x']['train']['delta_vs_baseline'])} | "
            f"{_pct(row['validation']['excess_hs300_annual'])} | "
            f"{_pct(row['stress_3x']['validation']['excess_hs300_annual'])} | "
            f"{_pct(row['recent']['excess_hs300_annual'])} | "
            f"{_pct(row['stress_3x']['recent']['excess_hs300_annual'])} |"
        )
    lines += [
        "",
        "## 子时段（2x 年化超额）",
        "",
        "| 变体 | 2022H2 | 2023 | 2024 | 2025 | 2026YTD | 正超额数 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in metrics["table"]:
        values = [row["subperiods"][name]["excess_hs300_annual"] for name in SUBPERIODS]
        lines.append(
            f"| `{row['variant_id']}` | " + " | ".join(_pct(v) for v in values)
            + f" | {row['subperiod_positive_count']}/5 |"
        )
    lines += [
        "",
        "## 7 条非劣性 gate（drop_both vs full_baseline）",
        "",
        "| gate | 结果 | 证据 |",
        "| --- | --- | --- |",
    ]
    evidence_map = {
        "train_excess_delta_nonnegative": f"Δtrain={_pct(candidate['train']['delta_vs_baseline'])}",
        "validation_excess_non_inferior_0_5pp": f"Δval={_pct(candidate['validation']['delta_vs_baseline'])}（边界 -0.5pp）",
        "recent_excess_non_inferior_0_5pp": f"Δrecent={_pct(candidate['recent']['delta_vs_baseline'])}（边界 -0.5pp）",
        "three_window_nw20_p_all_gt_0_20": "p(train/val/recent)="
        + "/".join(_num(ni['values']['nw20_p'][w], 4) for w in ('train', 'validation', 'recent')),
        "defensive_beta_significantly_negative": f"pooled beta={_num(ni['values']['beta_pooled'].get('beta'), 4)}, p={_num(ni['values']['beta_pooled'].get('beta_p_two_sided'), 6)}",
        "stress_3x_train_excess_delta_nonnegative": f"Δtrain 3x={_pct(ni['values']['stress_3x_train']['delta'])}",
        "subperiod_positive_count_ge_80pct_baseline": f"{ni['values']['subperiod_positive']['candidate_count']} vs 要求 ≥{ni['values']['subperiod_positive']['required_minimum']}（baseline {ni['values']['subperiod_positive']['baseline_count']}/5）",
    }
    for name, passed in ni["checks"].items():
        lines.append(
            f"| `{name}` | {'通过' if passed else '未通过'} | {evidence_map.get(name, '')} |"
        )
    lines += [
        "",
        "## 执行与完整性 gate",
        "",
    ]
    for name, passed in execution["checks"].items():
        lines.append(f"- `{name}`：{'通过' if passed else '未通过'}")
    lines += [
        "",
        "## 标准验证",
        "",
        "- GBM：`not_applicable`（纯历史 PIT 冗余 macro 精简诊断，无合成行情主张）",
        "- parameter MC：`not_applicable`（预注册固定 4 variant 精简验证，非参数搜索）",
        "",
        "## 已知限制",
        "",
        *[f"- {item}" for item in payload["known_limits"]],
        "",
        "## 证据",
        "",
        f"- R578 result SHA-256：`{sha256(R578_RESULT)}`",
        f"- R618 result SHA-256：`{sha256(R618_RESULT)}`",
        f"- R619 result SHA-256：`{sha256(R619_RESULT)}`",
        f"- 原始 73-pair hash：`{confirmed_pair_hash(_load_base_pairs())}`",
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
        operation="r622_redundant_macro_pruning_published",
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
        raise RuntimeError("R622 result/markdown pair is incomplete")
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
        raise RuntimeError(f"R622 result contract errors: {errors}")
    gate = result.gate_results
    if gate.get("execution_pass") is not True:
        raise RuntimeError("R622 published execution gate did not pass")
    expected_conclusion = (
        "diagnostic_only"
        if gate.get("research_gate_conclusion") == "pruning_supported"
        else "rejected"
    )
    if result.conclusion != expected_conclusion:
        raise RuntimeError(
            f"R622 conclusion/gate mismatch: {result.conclusion} vs {expected_conclusion}"
        )
    ledger = audit_research_bindings(
        DATA,
        [
            {
                "name": "r622_redundant_macro_pruning",
                "operation": "r622_redundant_macro_pruning_published",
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
    """Record a pre-publication failure without touching published artifacts."""
    if RESULT.exists() or MARKDOWN.exists():
        return None
    if not PREREG.is_file():
        return None
    path = RESEARCH / "r622_attempt1_runtime_failure.json"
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
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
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
                preflight(ROOT), ensure_ascii=False, indent=2, sort_keys=True, default=str
            )
        )
        return 0
    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R622 result already exists; refusing overwrite")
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
                    "score_check": payload["metrics"]["baseline_consistency"]["score_check"],
                    "r618_reproduction": payload["metrics"]["baseline_consistency"]["r618_reproduction"],
                    "r619_subperiod_reproduction": payload["metrics"]["baseline_consistency"]["r619_subperiod_reproduction"],
                },
                "table": payload["metrics"]["table"],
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
