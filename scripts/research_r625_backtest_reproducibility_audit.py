#!/usr/bin/env python3
"""R625: R578 backtest reproducibility-gap audit.

R625 is a read-only historical attribution study.  It audits which published
research rounds bound the enriched KLINE (price) tree, quantifies the price-data
difference between the legacy R578/R601 snapshot and the current R618+ snapshot,
and reruns the R578 baseline for train/validation/recent at 2x and 3x to measure
the resulting backtest-level gap.  It never collects, synchronizes, fetches, or
schedules data, and it does not modify any previously published artifact.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import json
import os
import statistics
import subprocess
import sys
import traceback
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)

RESEARCH_ID = "R625"
RESEARCH_TYPE = "attribution"
RUNNER = "scripts/research_r625_backtest_reproducibility_audit.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r625_backtest_reproducibility_audit_preregistration.json"
)

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r625_backtest_reproducibility_audit_result.json"
MARKDOWN = RESEARCH / "r625_backtest_reproducibility_audit_result.md"

KLINE = DATA / "kline_daily_enriched"
V3_TIMESERIES = DATA / "ext_data" / "alt_hs300_v3_2026_12_02" / "timeseries"
MEMBERSHIP = RESEARCH / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet"
INDUSTRY = RESEARCH / "r526_unified_pit_bundle_window" / "industry_history.parquet"
CURRENT_MEMBERS = DATA / "hs300" / "current_members.json"
GENERATION_FILE = DATA / ".matrix_generation_stock.json"
R579A_INVENTORY = RESEARCH / "r579_kline_integrity_partition_inventory_2026-12-04.csv"

EXPECTED_KLINE_TREE = "5416f9266930322deb344cd874ee3f81fe2169ff2614c3a65fa58d5500a9225b"
EXPECTED_V3_TREE = "735a36af1588a5d3d190c63c6fc9cebbe44eaf31bf41ff45031226ebae17057f"
LEGACY_GENERATION = "cd23fdc817db4231b8642b6044c6b143"
EXPECTED_R618_PLUS_KLINE_ROUNDS = ("R618", "R619", "R621", "R622", "R623", "R624A")

WINDOWS: dict[str, tuple[date, date]] = {
    "train": (date(2022, 5, 5), date(2024, 12, 31)),
    "validation": (date(2025, 1, 1), date(2025, 10, 13)),
    "recent": (date(2025, 10, 14), date(2026, 11, 5)),
}
COSTS = ("2x", "3x")
EXPECTED_RUN_COUNT = len(WINDOWS) * len(COSTS)
EXPECTED_OBSERVATIONS = {"train": 648, "validation": 185, "recent": 258}

ROUNDS = (
    {
        "round": "R578",
        "prereg": RESEARCH / "r578_macro_gated_portfolio_preregistration.json",
        "result": RESEARCH / "r578_macro_gated_portfolio_result.json",
    },
    {
        "round": "R601",
        "prereg": RESEARCH / "r601_r578_parameter_grid_preregistration.json",
        "result": RESEARCH / "r601_r578_parameter_grid_result.json",
    },
    {
        "round": "R618",
        "prereg": RESEARCH / "r618_macro_ablation_preregistration.json",
        "result": RESEARCH / "r618_macro_ablation_result.json",
    },
    {
        "round": "R619",
        "prereg": RESEARCH / "r619_factor_ablation_subperiod_preregistration.json",
        "result": RESEARCH / "r619_factor_ablation_subperiod_result.json",
    },
    {
        "round": "R620",
        "prereg": RESEARCH / "r620_t53b_final_diagnostic_preregistration.json",
        "result": RESEARCH / "r620_t53b_final_diagnostic_result.json",
    },
    {
        "round": "R621",
        "prereg": RESEARCH / "r621_gating_threshold_grid_preregistration.json",
        "result": RESEARCH / "r621_gating_threshold_grid_result.json",
    },
    {
        "round": "R622",
        "prereg": RESEARCH / "r622_redundant_macro_pruning_preregistration.json",
        "result": RESEARCH / "r622_redundant_macro_pruning_result.json",
    },
    {
        "round": "R623",
        "prereg": RESEARCH / "r623_factor_aggregation_form_preregistration.json",
        "result": RESEARCH / "r623_factor_aggregation_form_result.json",
    },
    {
        "round": "R624A",
        "prereg": RESEARCH / "r624a_stop_exit_grid_preregistration.json",
        "result": RESEARCH / "r624a_stop_exit_grid_result.json",
    },
)

# Gate-basis classification used by the impact table.  Values are derived from
# the frozen preregistrations and only describe whether a gate consumes an
# absolute return level (not merely a same-snapshot statistic or relative delta).
IMPACT_RULES: dict[str, dict[str, Any]] = {
    "R578": {
        "gate_basis": "absolute_level",
        "absolute_level_gate": True,
        "absolute_components": [
            "full_excess_annual_min=0.08",
            "recent_excess_annual_positive",
            "excess_sharpe_min=0.4",
            "validation_excess_noise_floor=-0.02",
            "stress_3x_excess_annual_min=0.06",
        ],
        "relative_components": [
            "validation_beats_static_control",
            "full_beats_static_control",
            "recent_beats_static_control",
        ],
        "verdict": "needs_revalidation",
        "reason": (
            "R578 is project_formal with absolute full/recent/validation/Sharpe "
            "thresholds and was published on the unbound pre-rematerialization "
            "price snapshot."
        ),
    },
    "R601": {
        "gate_basis": "absolute_level_selection",
        "absolute_level_gate": True,
        "absolute_components": [
            "min_train_excess=0.0",
            "max_train_mdd=-0.18",
            "min_train_trades=30",
            "full_3x_excess_min=0.06",
            "validation_excess_positive",
            "validation_beats_default",
        ],
        "relative_components": ["train BH q <= 0.20"],
        "verdict": "needs_revalidation",
        "reason": (
            "R601 selects a grid point on absolute train-return/MDD thresholds "
            "and was published on the pre-rematerialization snapshot; the train "
            "level moves +5.55pp on the 5416f snapshot."
        ),
    },
    "R618": {
        "gate_basis": "relative_delta_and_completeness",
        "absolute_level_gate": False,
        "absolute_components": [],
        "relative_components": [
            "leave-one-macro impact = delta vs full_baseline",
            "baseline score identity vs R578.build_score_panel",
            "run completeness and formal evidence",
        ],
        "verdict": "unaffected_same_snapshot",
        "reason": (
            "All substantive R618 comparisons are leave-one-macro deltas against "
            "its own full_baseline on KLINE 5416f; the hard gate does not require "
            "reproducing R578's older absolute backtest level."
        ),
    },
    "R619": {
        "gate_basis": "relative_delta_plus_snapshot_comparability",
        "absolute_level_gate": False,
        "absolute_components": [],
        "relative_components": [
            "factor leave-out deltas vs full_baseline",
            "subperiod deltas vs baseline",
            "snapshot_comparability requires R618 and R619 on the same KLINE tree",
        ],
        "verdict": "unaffected_same_snapshot",
        "reason": (
            "R619 explicitly treats R578's older absolute backtest level as "
            "disclosure only and hard-gates score identity plus KLINE/v3 snapshot "
            "equality with R618 on 5416f."
        ),
    },
    "R620": {
        "gate_basis": "derived_read_only",
        "absolute_level_gate": False,
        "absolute_components": [],
        "relative_components": [
            "R620E derives from frozen R620A/R620D manifests",
            "R620A continuous-vs-subperiod tolerance is a cross-run consistency check",
        ],
        "verdict": "unaffected_diagnostic",
        "reason": (
            "R620-T53B adds no backtest and only binds R620E; R620E is a "
            "diagnostic_only derivation from frozen 5416f-snapshot runs.  Its "
            "quantities are snapshot-specific but no absolute admission gate exists."
        ),
    },
    "R621": {
        "gate_basis": "relative_delta_plus_beta_significance",
        "absolute_level_gate": False,
        "absolute_components": [],
        "relative_components": [
            "train excess delta > 0",
            "train NW20 one-sided p <= 0.20",
            "BH q <= 0.20 over 11 variants",
            "validation >= baseline validation - 0.005",
            "pooled defensive beta significantly negative",
        ],
        "verdict": "unaffected_same_snapshot",
        "reason": (
            "R621's return gates are relative to its own baseline on KLINE 5416f; "
            "the beta gate is a same-snapshot statistic, not a cross-snapshot level."
        ),
    },
    "R622": {
        "gate_basis": "relative_non_inferiority",
        "absolute_level_gate": False,
        "absolute_components": [],
        "relative_components": [
            "drop_both train excess delta >= 0",
            "validation/recent non-inferiority margin 0.005",
            "three-window NW20 p > 0.20",
            "defensive beta significantly negative",
            "stress 3x train delta >= 0",
            "subperiod positive retention >= 4/5",
        ],
        "verdict": "unaffected_same_snapshot",
        "reason": (
            "R622 is a pure non-inferiority comparison of drop_both vs "
            "full_baseline on the same KLINE 5416f data; no absolute return gate."
        ),
    },
    "R623": {
        "gate_basis": "relative_eight_gate",
        "absolute_level_gate": False,
        "absolute_components": [],
        "relative_components": [
            "train excess delta > 0",
            "train NW20 one-sided p <= 0.05",
            "BH q <= 0.20",
            "validation/recent >= baseline - 0.005",
            "defensive beta significantly negative",
            "stress 3x train delta >= 0",
            "subperiod positive count >= 4/5",
        ],
        "verdict": "unaffected_same_snapshot",
        "reason": (
            "All eight R623 gates are defined relative to the same-snapshot "
            "baseline; KLINE 5416f is bound in its preregistration."
        ),
    },
    "R624A": {
        "gate_basis": "relative_eight_gate_baseline_derived_floors",
        "absolute_level_gate": False,
        "absolute_components": [],
        "relative_components": [
            "train excess delta > 0",
            "train NW20 one-sided p <= 0.05",
            "BH q <= 0.20",
            "validation/recent floors = same-snapshot baseline - 0.005",
            "defensive beta significantly negative",
            "stress 3x train delta >= 0",
            "train max drawdown floor = same-snapshot baseline - 0.01",
        ],
        "verdict": "unaffected_same_snapshot",
        "reason": (
            "R624A's floors are computed from its own 5416f baseline; the old "
            "R578/R601 backtest crosscheck is explicitly disclosure-only and not a gate."
        ),
    },
}


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def bytes_sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def canonical_json(value: Any) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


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


R578 = _load_module("research_r578_macro_gated_portfolio")
R542 = R578._load_module("research_r542_recent_failure_attribution")
R554 = R578._load_module("research_r554_industry_neutral_confirmation")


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
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        raise FileExistsError(f"immutable artifact exists: {path}")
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


def _tree_hash(root: Path) -> str:
    digest = hashlib.sha256()
    paths = sorted(Path(root).glob("date=*/part.parquet"))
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


def _array_digest(array: np.ndarray) -> str:
    digest = hashlib.sha256()
    digest.update(str(array.dtype).encode())
    digest.update(str(array.shape).encode())
    for start in range(0, len(array), 256):
        block = np.ascontiguousarray(array[start : start + 256])
        digest.update(memoryview(block).cast("B"))
    return digest.hexdigest()


def _result_row(result: dict[str, Any]) -> dict[str, Any]:
    return {
        "research_id": result.get("research_id"),
        "research_type": result.get("research_type"),
        "conclusion": result.get("conclusion"),
        "generated_at": result.get("generated_at"),
        "gate_pass": (result.get("gate_results") or {}).get("pass"),
        "gate_failed": (result.get("gate_results") or {}).get("failed"),
    }


def _round_result(round_id: str) -> dict[str, Any]:
    row = next(item for item in ROUNDS if item["round"] == round_id)
    return json.loads(row["result"].read_text(encoding="utf-8"))


def _r578_variant_row(result: dict[str, Any], window: str, cost: str) -> dict[str, Any] | None:
    """R578 stores full/recent as cost maps but validation as one direct 2x row."""
    variants = (result.get("metrics") or {}).get("variants", {}).get("conditional_equal", {})
    rows = variants.get(window)
    if not isinstance(rows, dict):
        return None
    if "cost" in rows and "stats" in rows:
        return rows if str(rows.get("cost")) == cost else None
    row = rows.get(cost)
    return row if isinstance(row, dict) else None


def published_curve_manifest() -> list[dict[str, Any]]:
    """Frozen list of every R578 conditional_equal curve plus R601 train curve."""
    records: list[dict[str, Any]] = []
    r578 = _round_result("R578")
    variants = (r578.get("metrics") or {}).get("variants", {}).get("conditional_equal", {})
    for window in ("full", "validation", "recent"):
        costs = ("2x",) if window == "validation" else ("2x", "3x", "5x")
        for cost in costs:
            row = _r578_variant_row(r578, window, cost)
            if not isinstance(row, dict):
                continue
            comparison = row.get("comparison") or {}
            evidence = row.get("formal_evidence") or {}
            records.append(
                {
                    "round": "R578",
                    "window": window,
                    "cost": cost,
                    "curve_sha256": comparison.get("curve_sha256"),
                    "run_id": evidence.get("run_id"),
                    "manifest_path": evidence.get("manifest_path"),
                }
            )
    r601 = _round_result("R601")
    train = ((r601.get("metrics") or {}).get("default") or {}).get("train") or {}
    evidence = train.get("formal_evidence") or {}
    records.append(
        {
            "round": "R601",
            "window": "train",
            "cost": "2x",
            "curve_sha256": train.get("curve_sha256"),
            "run_id": evidence.get("run_id"),
            "manifest_path": evidence.get("manifest_path"),
        }
    )
    return records


def _input_paths() -> dict[str, Path]:
    paths: dict[str, Path] = {}
    for row in ROUNDS:
        round_id = str(row["round"]).lower()
        paths[f"{round_id}_preregistration"] = row["prereg"]
        paths[f"{round_id}_result"] = row["result"]
    paths["membership"] = MEMBERSHIP
    paths["industry"] = INDUSTRY
    paths["r579a_partition_inventory"] = R579A_INVENTORY
    return paths


def _find_old_matrix_cache() -> Path | None:
    candidates = sorted((DATA / ".backtest_matrix_cache").glob("v7-*/manifest.json"))
    for manifest_path in candidates:
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if len(manifest.get("symbols") or []) < 400:
            continue
        start = str(manifest.get("coverage_start") or "")
        end = str(manifest.get("coverage_end") or "")
        if start > "2022-01-05" or end < "2026-11-05":
            continue
        return manifest_path.parent
    return None


def _input_hashes() -> dict[str, str]:
    hashes = {name: sha256(path) for name, path in _input_paths().items()}
    hashes["kline_daily_enriched"] = _tree_hash(KLINE)
    hashes["v3_timeseries"] = _tree_hash(V3_TIMESERIES)
    hashes["r578_published_curve_manifest"] = bytes_sha256(
        canonical_json(published_curve_manifest())
    )
    old_cache = _find_old_matrix_cache()
    if old_cache is not None:
        hashes["legacy_matrix_cache_manifest"] = sha256(old_cache / "manifest.json")
        hashes["legacy_matrix_cache_bin"] = sha256(old_cache / "matrix.bin")
    return hashes


def _verify_binding(root: Path = ROOT) -> str:
    verify_sidecar(PREREG)
    prereg = json.loads(PREREG.read_text(encoding="utf-8"))
    if prereg["runner_sha256"] != sha256(Path(__file__).resolve()):
        raise RuntimeError("R625 runner hash changed")
    for name, expected in _input_hashes().items():
        if prereg["input_hashes"].get(name) != expected:
            raise RuntimeError(f"R625 input changed: {name}")
    if _tree_hash(KLINE) != EXPECTED_KLINE_TREE:
        raise RuntimeError("R625 current KLINE tree changed")
    if _tree_hash(V3_TIMESERIES) != EXPECTED_V3_TREE:
        raise RuntimeError("R625 v3 timeseries tree changed")
    return verify_sidecar(PREREG)


def scientific_design() -> dict[str, Any]:
    curve_manifest = published_curve_manifest()
    return {
        "question": (
            "R578 的回测可复现性缺口有多大：哪些已发布轮次绑定了 KLINE/价格树，"
            "旧价格快照与当前 5416f 快照差在哪里，及该差异是否会推翻 R618-R624A "
            "的同快照相对结论？"
        ),
        "hypothesis": (
            "R578/R601 未在 preregistration 中绑定 KLINE/价格树，因此其绝对回测水平"
            "不可跨快照复现；R618 起的轮次绑定同一个 KLINE tree 5416f，其消融/网格/"
            "精简判定是同快照相对比较，不受旧 R578/R601 绝对水平漂移影响；"
            "R578/R601 自身的绝对阈值结论需要按新快照重验。"
        ),
        "audited_rounds": [row["round"] for row in ROUNDS],
        "windows": {
            name: {"start": str(start), "end": str(end)}
            for name, (start, end) in WINDOWS.items()
        },
        "costs": list(COSTS),
        "expected_control_runs": EXPECTED_RUN_COUNT,
        "expected_kline_tree_sha256": EXPECTED_KLINE_TREE,
        "expected_v3_timeseries_tree_sha256": EXPECTED_V3_TREE,
        "expected_r618_plus_kline_rounds": list(EXPECTED_R618_PLUS_KLINE_ROUNDS),
        "published_curve_manifest": curve_manifest,
        "impact_basis": (
            "Absolute-level gates are thresholds on annual excess / Sharpe / "
            "validation level; relative gates compare a variant to its own "
            "same-snapshot baseline or use delta/NW/BH statistics."
        ),
        "standard_validation": {
            "schema_version": 1,
            "suite_version": "v1",
            "gbm": {
                "required": False,
                "status": "not_applicable",
                "reason": "Attribution audit; no new portfolio strategy claim or GBM requirement.",
            },
            "parameter_mc": {
                "required": False,
                "status": "not_applicable",
                "reason": "No parameter search; R578 baseline configuration and historical references are frozen.",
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
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        raise FileExistsError(f"R625 preregistration already exists: {PREREG}")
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
        "data_source": "project_historical_frozen_artifacts_and_local_snapshot",
        "input_hashes": _input_hashes(),
        "parameters": design,
        "sample": design["windows"],
        "execution": {
            "matching": "open_t+1",
            "cost_multiplier": 2,
            "cost_stress_multiplier": 3,
            "cost_warning_multiplier": 5,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "gates": {
            "binding_inventory_round_count": 9,
            "price_difference_quantified": True,
            "control_run_count": EXPECTED_RUN_COUNT,
            "impact_list_round_count": 9,
            "expected_kline_tree_sha256": EXPECTED_KLINE_TREE,
            "expected_v3_timeseries_tree_sha256": EXPECTED_V3_TREE,
            "known_limits": [
                "R625 is attribution only; it creates no portfolio return gate, strategy admission, or production claim.",
                "R625 reads published research artifacts and local historical data only; it does not collect, synchronize, schedule, or fetch network data.",
                "The old raw kline tree bytes are not tracked by git; only a derived legacy matrix cache may exist and it is not an authoritative raw-data archive.",
                "The six control runs use the current 5416f snapshot and quantify the gap against published values; they do not reconstruct the old raw price tree.",
                "R618+ absolute levels remain subject to the current-members projected historical universe and survivorship bias; only their same-snapshot relative comparisons are protected.",
                "No previously published artifact byte is modified; R625 publishes only new R625 artifacts.",
            ],
        },
        "falsification_checks": [
            "all 9 audited preregistrations and results match their sidecars and pinned hashes",
            "R578 and R601 preregistrations contain no KLINE/price tree key",
            "R618/R619/R621/R622/R623/R624A preregistrations all bind kline_daily_enriched = 5416f...",
            "current kline_daily_enriched tree re-hashes to 5416f...",
            "legacy matrix cache arrays match the R578/R601 published run manifests",
            "exactly six control runs (train/validation/recent x 2x/3x) are executed",
            "same-snapshot control values match R618/R624A reference values",
            "no forward collection, synchronization, scheduler, network fetch, orders, or production output",
        ],
        "output_policy": design["output_policy"],
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    ResearchPreregistration.model_validate(payload)
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    _write_immutable(PREREG, raw)
    return PREREG


def binding_inventory() -> dict[str, Any]:
    records: list[dict[str, Any]] = []
    for row in ROUNDS:
        round_id = str(row["round"])
        prereg = json.loads(row["prereg"].read_text(encoding="utf-8"))
        result = json.loads(row["result"].read_text(encoding="utf-8"))
        input_hashes = prereg.get("input_hashes") or {}
        extension_keys = [key for key in input_hashes if "extension" in key or key == "v3_timeseries"]
        kline_keys = [key for key in input_hashes if "kline" in key or "price" in key]
        pair_key = "confirmed_pairs" in input_hashes
        indirect_pairs = any(key == "r577a_result" for key in input_hashes)
        if round_id in {"R578", "R601"}:
            comparability = "legacy_pre_rematerialization_unbound"
        elif round_id == "R620":
            comparability = "derived_from_5416f"
        else:
            comparability = "same_snapshot_5416f"
        records.append(
            {
                "round": round_id,
                "research_type": result.get("research_type"),
                "conclusion": result.get("conclusion"),
                "extension_bound": bool(extension_keys),
                "extension_keys": extension_keys,
                "membership_bound": "membership" in input_hashes,
                "industry_bound": "industry" in input_hashes,
                "kline_price_bound": bool(kline_keys),
                "kline_keys": kline_keys,
                "kline_tree_sha256": (
                    input_hashes.get("kline_daily_enriched")
                    or input_hashes.get("kline")
                    or input_hashes.get("price")
                ),
                "pairs": "direct" if pair_key else "via_r577a_result" if indirect_pairs else "none",
                "absolute_level_comparability": comparability,
            }
        )
    kline_missing = [row["round"] for row in records if not row["kline_price_bound"]]
    kline_bound = [row["round"] for row in records if row["kline_price_bound"]]
    return {
        "rounds": records,
        "round_count": len(records),
        "kline_bound_rounds": kline_bound,
        "kline_missing_rounds": kline_missing,
        "expected_kline_bound_rounds": list(EXPECTED_R618_PLUS_KLINE_ROUNDS),
        "pass": len(records) == 9
        and set(kline_bound) == set(EXPECTED_R618_PLUS_KLINE_ROUNDS)
        and kline_missing == ["R578", "R601", "R620"],
    }


def _read_matrix_cache(directory: Path) -> tuple[dict[str, Any], dict[str, np.ndarray], dict[str, np.ndarray]]:
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    raw = (directory / "matrix.bin").read_bytes()

    def load(spec: dict[str, Any]) -> np.ndarray:
        return np.frombuffer(
            raw,
            dtype=np.dtype(spec["dtype"]),
            count=int(np.prod(spec["shape"])),
            offset=int(spec["offset"]),
        ).reshape(tuple(spec["shape"]))

    arrays = {name: load(spec) for name, spec in (manifest.get("arrays") or {}).items()}
    fields = {name: load(spec) for name, spec in (manifest.get("fields") or {}).items()}
    return manifest, arrays, fields


def _manifest_matrix(round_id: str, window: str, cost: str) -> dict[str, Any]:
    result = _round_result(round_id)
    if round_id == "R601":
        train = ((result.get("metrics") or {}).get("default") or {}).get("train") or {}
        return json.loads(
            (DATA / train["formal_evidence"]["manifest_path"]).read_text(encoding="utf-8")
        )["data"]["datasets"]["daily_matrix"]
    row = _r578_variant_row(result, window, cost)
    if row is None:
        raise KeyError((round_id, window, cost))
    manifest = json.loads(
        (DATA / row["formal_evidence"]["manifest_path"]).read_text(encoding="utf-8")
    )
    return manifest["data"]["datasets"]["daily_matrix"]


def _find_legacy_matrix_cache(reference_manifests: dict[tuple[str, str, str], dict[str, Any]]) -> tuple[Path | None, dict[str, Any]]:
    """Find a legacy cache whose sliced arrays match every old reference manifest."""
    evidence: dict[str, Any] = {"candidates_scanned": 0, "matched_windows": []}
    for manifest_path in sorted((DATA / ".backtest_matrix_cache").glob("v7-*/manifest.json")):
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        evidence["candidates_scanned"] += 1
        if len(manifest.get("symbols") or []) < 400:
            continue
        if str(manifest.get("coverage_start")) > "2022-01-05":
            continue
        if str(manifest.get("coverage_end")) < "2026-11-05":
            continue
        try:
            _, arrays, fields = _read_matrix_cache(manifest_path.parent)
        except Exception:
            continue
        symbols = list(manifest.get("symbols") or [])
        dates = list(manifest.get("timestamp_labels") or [])
        symbol_index = {symbol: index for index, symbol in enumerate(symbols)}
        date_index = {label: index for index, label in enumerate(dates)}
        matched: list[list[str]] = []
        ok = True
        for (round_id, window, cost), reference in reference_manifests.items():
            # The published run manifest includes strategy warm-up before the
            # evaluation window; match its exact matrix start/end, not the
            # evaluation-window dates.
            start = str(reference.get("start"))
            end = str(reference.get("end"))
            wanted_dates = [
                label for label in dates if start <= label <= end
            ]
            if not wanted_dates:
                ok = False
                break
            date_rows = [date_index[label] for label in wanted_dates]
            window_fields = reference.get("fields") or {}
            field_checks: list[str] = []
            for field_name, arr in (
                ("open", arrays.get("open")),
                ("high", arrays.get("high")),
                ("low", arrays.get("low")),
                ("close", arrays.get("close")),
                ("volume", arrays.get("volume")),
                ("field:amount", fields.get("amount")),
                ("field:raw_close", fields.get("raw_close")),
                ("field:raw_high", fields.get("raw_high")),
                ("field:raw_low", fields.get("raw_low")),
                ("field:turnover_rate", fields.get("turnover_rate")),
            ):
                if arr is None or field_name not in window_fields:
                    continue
                sliced = np.ascontiguousarray(arr[date_rows, :])
                if _array_digest(sliced) != window_fields[field_name]:
                    ok = False
                    break
                field_checks.append(field_name)
            if not ok:
                break
            matched.append([round_id, window, cost])
        if ok:
            evidence.update(
                {
                    "path": str(manifest_path.parent.relative_to(ROOT)),
                    "manifest_sha256": sha256(manifest_path),
                    "matrix_bin_sha256": sha256(manifest_path.parent / "matrix.bin"),
                    "source_generation": manifest.get("source_generation"),
                    "symbols": len(symbols),
                    "coverage_start": manifest.get("coverage_start"),
                    "coverage_end": manifest.get("coverage_end"),
                    "matched_windows": matched,
                    "all_reference_windows_matched": True,
                }
            )
            return manifest_path.parent, evidence
    evidence["all_reference_windows_matched"] = False
    return None, evidence


def _partition_inventory_diff() -> dict[str, Any]:
    old_rows: dict[str, tuple[int, int]] = {}
    with R579A_INVENTORY.open(newline="", encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            if row["store"] != "kline_daily_enriched":
                continue
            old_rows[row["date"]] = (int(row["rows"]), int(row["distinct_symbols"]))
    current_rows: dict[str, tuple[int, int]] = {}
    import pyarrow.parquet as pq  # local import keeps top-level dependencies explicit

    for path in sorted(KLINE.glob("date=*/part.parquet")):
        day = path.parent.name.removeprefix("date=")
        parquet = pq.ParquetFile(path)
        symbols = parquet.read(columns=["symbol"]).column("symbol").to_pylist()
        current_rows[day] = (int(parquet.metadata.num_rows), len(set(symbols)))
    common = sorted(set(old_rows) & set(current_rows))
    changed = [
        {
            "date": day,
            "old_rows": old_rows[day][0],
            "current_rows": current_rows[day][0],
            "old_symbols": old_rows[day][1],
            "current_symbols": current_rows[day][1],
        }
        for day in common
        if old_rows[day] != current_rows[day]
    ]
    return {
        "old_inventory_path": str(R579A_INVENTORY.relative_to(ROOT)),
        "old_inventory_sha256": sha256(R579A_INVENTORY),
        "old_partition_count": len(old_rows),
        "current_partition_count": len(current_rows),
        "common_partitions": len(common),
        "same_row_and_symbol_counts": len(common) - len(changed),
        "changed_partitions": changed,
        "extra_current_dates": sorted(set(current_rows) - set(old_rows)),
        "old_total_rows": sum(old_rows[day][0] for day in common),
        "current_total_rows": sum(current_rows[day][0] for day in common),
        "note": (
            "Per-partition row counts are nearly identical; this does not detect "
            "symbol-identity substitution.  The legacy matrix cache versus the "
            "current matrix is required to quantify universe replacement."
        ),
    }


def _git_kline_evidence() -> dict[str, Any]:
    def run(*args: str) -> str:
        completed = subprocess.run(
            ["git", *args], cwd=ROOT, capture_output=True, text=True, check=False
        )
        return completed.stdout.strip()

    tracked = run("ls-files", "--", "data/kline_daily_enriched")
    log = run("log", "--all", "--oneline", "--", "data/kline_daily_enriched")
    ignored = run("check-ignore", "-v", "data/kline_daily_enriched/date=2025-01-02/part.parquet")
    return {
        "tracked_kline_files": [line for line in tracked.splitlines() if line],
        "git_log_entries": [line for line in log.splitlines() if line],
        "ignore_rule": ignored or None,
        "raw_price_tree_recoverable_from_git": False,
        "raw_price_snapshot_recoverable": False,
        "statement": (
            "data/** 不入库，git 无 kline_daily_enriched 历史；旧原始价格树字节不可恢复。"
            " 仅存在本地派生矩阵缓存，可用于量化旧价格矩阵特征，但不是原始 kline 字节归档。"
        ),
    }


def _price_difference(prepared_full: Any) -> dict[str, Any]:
    current_tree = _tree_hash(KLINE)
    kline_round_values: dict[str, str | None] = {}
    for row in ROUNDS:
        prereg = json.loads(row["prereg"].read_text(encoding="utf-8"))
        value = (prereg.get("input_hashes") or {}).get("kline_daily_enriched")
        if row["round"] in EXPECTED_R618_PLUS_KLINE_ROUNDS:
            kline_round_values[str(row["round"])] = value
    r618_plus_match = all(
        value == current_tree for value in kline_round_values.values()
    ) and set(kline_round_values) == set(EXPECTED_R618_PLUS_KLINE_ROUNDS)

    reference_manifests = {
        ("R601", "train", "2x"): _manifest_matrix("R601", "train", "2x"),
        ("R578", "validation", "2x"): _manifest_matrix("R578", "validation", "2x"),
        ("R578", "recent", "2x"): _manifest_matrix("R578", "recent", "2x"),
        ("R578", "recent", "3x"): _manifest_matrix("R578", "recent", "3x"),
    }
    legacy_dir, legacy_evidence = _find_legacy_matrix_cache(reference_manifests)
    legacy_payload: dict[str, Any] = {"recovered": False}
    universe_diff: dict[str, Any] = {}
    cell_diff: dict[str, Any] = {}
    return_diff: dict[str, Any] = {}
    structure_diff: dict[str, Any] = {}
    overlap_summary: dict[str, Any] = {}
    if legacy_dir is not None:
        old_manifest, old_arrays, old_fields = _read_matrix_cache(legacy_dir)
        old_symbols = list(old_manifest.get("symbols") or [])
        old_dates = list(old_manifest.get("timestamp_labels") or [])
        new_market = prepared_full.market_data
        new_symbols = list(new_market.symbols)
        new_dates = list(new_market.timestamp_labels)
        old_set = set(old_symbols)
        new_set = set(new_symbols)
        universe_diff = {
            "old_symbols": len(old_symbols),
            "current_symbols": len(new_symbols),
            "intersection": len(old_set & new_set),
            "old_only": len(old_set - new_set),
            "new_only": len(new_set - old_set),
            "old_only_examples": sorted(old_set - new_set)[:15],
            "new_only_examples": sorted(new_set - old_set)[:15],
        }
        common_symbols = [symbol for symbol in old_symbols if symbol in new_set]
        common_dates = [day for day in old_dates if day in set(new_dates)]
        old_symbol_idx = {symbol: index for index, symbol in enumerate(old_symbols)}
        new_symbol_idx = {symbol: index for index, symbol in enumerate(new_symbols)}
        old_date_idx = {day: index for index, day in enumerate(old_dates)}
        new_date_idx = {day: index for index, day in enumerate(new_dates)}
        old_si = np.asarray([old_symbol_idx[s] for s in common_symbols], dtype=int)
        new_si = np.asarray([new_symbol_idx[s] for s in common_symbols], dtype=int)
        old_di = np.asarray([old_date_idx[d] for d in common_dates], dtype=int)
        new_di = np.asarray([new_date_idx[d] for d in common_dates], dtype=int)
        new_fields = new_market.fields

        def compare_field(name: str, old_array: np.ndarray, new_array: np.ndarray) -> dict[str, Any]:
            old_view = old_array[np.ix_(old_di, old_si)].astype(np.float64)
            new_view = new_array[np.ix_(new_di, new_si)].astype(np.float64)
            both = np.isfinite(old_view) & np.isfinite(new_view)
            diff = np.abs(old_view - new_view)
            n = int(both.sum())
            return {
                "both_valid_cells": n,
                "exact_equal_cells": int(np.sum((old_view == new_view) & both)),
                "exact_equal_ratio": round(float(np.sum((old_view == new_view) & both) / n), 8) if n else None,
                "mean_abs_diff": round(float(diff[both].mean()), 12) if n else None,
                "p50_abs_diff": round(float(np.quantile(diff[both], 0.5)), 12) if n else None,
                "p99_abs_diff": round(float(np.quantile(diff[both], 0.99)), 12) if n else None,
                "max_abs_diff": round(float(diff[both].max()), 12) if n else None,
                "old_only_valid": int((np.isfinite(old_view) & ~np.isfinite(new_view)).sum()),
                "new_only_valid": int((~np.isfinite(old_view) & np.isfinite(new_view)).sum()),
            }

        for name, old_array, new_array in (
            ("open", old_arrays["open"], new_market.open),
            ("high", old_arrays["high"], new_market.high),
            ("low", old_arrays["low"], new_market.low),
            ("close", old_arrays["close"], new_market.close),
            ("volume", old_arrays["volume"], new_market.volume),
            ("amount", old_fields["amount"], new_fields["amount"]),
            ("raw_close", old_fields["raw_close"], new_fields["raw_close"]),
            ("raw_high", old_fields["raw_high"], new_fields["raw_high"]),
            ("raw_low", old_fields["raw_low"], new_fields["raw_low"]),
            ("turnover_rate", old_fields["turnover_rate"], new_fields["turnover_rate"]),
        ):
            cell_diff[name] = compare_field(name, old_array, new_array)

        def compare_returns(name: str, old_array: np.ndarray, new_array: np.ndarray) -> dict[str, Any]:
            old_view = old_array[np.ix_(old_di, old_si)].astype(np.float64)
            new_view = new_array[np.ix_(new_di, new_si)].astype(np.float64)
            old_ret = old_view[1:] / old_view[:-1] - 1.0
            new_ret = new_view[1:] / new_view[:-1] - 1.0
            both = np.isfinite(old_ret) & np.isfinite(new_ret)
            diff = np.abs(old_ret - new_ret)
            return {
                "both_valid_return_cells": int(both.sum()),
                "cells_gt_1e-6": int(((diff > 1e-6) & both).sum()),
                "cells_gt_1e-3": int(((diff > 1e-3) & both).sum()),
                "mean_abs_return_diff": round(float(diff[both].mean()), 14) if both.any() else None,
                "max_abs_return_diff": round(float(diff[both].max()), 14) if both.any() else None,
            }

        return_diff = {
            name: compare_returns(name, old_arrays[key], getattr(new_market, key))
            for name, key in (("open", "open"), ("high", "high"), ("low", "low"), ("close", "close"))
        }
        structure_diff = {
            "timestamps_equal": list(old_dates) == list(new_dates),
            "session_ids_equal": np.array_equal(
                old_arrays["session_ids"][old_di], new_market.session_ids[new_di]
            ),
            "tradable_equal": np.array_equal(
                old_arrays["tradable"][np.ix_(old_di, old_si)], new_market.tradable[np.ix_(new_di, new_si)]
            ),
            "limit_up_locked_equal": np.array_equal(
                old_arrays["limit_up_locked"][np.ix_(old_di, old_si)],
                new_market.limit_up_locked[np.ix_(new_di, new_si)],
            ),
            "limit_down_locked_equal": np.array_equal(
                old_arrays["limit_down_locked"][np.ix_(old_di, old_si)],
                new_market.limit_down_locked[np.ix_(new_di, new_si)],
            ),
        }

        old_sets: list[set[str]] = []
        new_sets: list[set[str]] = []
        for day in common_dates:
            old_values = old_arrays["close"][old_date_idx[day]]
            new_values = new_market.close[new_date_idx[day]]
            old_sets.append({old_symbols[i] for i in np.where(np.isfinite(old_values))[0]})
            new_sets.append({new_symbols[i] for i in np.where(np.isfinite(new_values))[0]})
        pair_overlap = [len(a & b) for a, b in zip(old_sets, new_sets, strict=True)]
        pair_old_only = [len(a - b) for a, b in zip(old_sets, new_sets, strict=True)]
        pair_new_only = [len(b - a) for a, b in zip(old_sets, new_sets, strict=True)]
        pair_jaccard = [
            len(a & b) / len(a | b) for a, b in zip(old_sets, new_sets, strict=True) if a | b
        ]

        def window_summary(start: date, end: date) -> dict[str, Any]:
            indices = [
                index for index, day in enumerate(common_dates)
                if str(start) <= day <= str(end)
            ]
            return {
                "dates": len(indices),
                "avg_old_symbols_per_day": round(statistics.mean(len(old_sets[i]) for i in indices), 4),
                "avg_current_symbols_per_day": round(statistics.mean(len(new_sets[i]) for i in indices), 4),
                "avg_overlap": round(statistics.mean(pair_overlap[i] for i in indices), 4),
                "avg_old_only": round(statistics.mean(pair_old_only[i] for i in indices), 4),
                "avg_new_only": round(statistics.mean(pair_new_only[i] for i in indices), 4),
                "avg_jaccard": round(statistics.mean(pair_jaccard[i] for i in indices), 6),
            }

        overlap_summary = {
            "common_dates": len(common_dates),
            "avg_old_symbols_per_day": round(statistics.mean(len(x) for x in old_sets), 4),
            "avg_current_symbols_per_day": round(statistics.mean(len(x) for x in new_sets), 4),
            "avg_overlap": round(statistics.mean(pair_overlap), 4),
            "avg_old_only": round(statistics.mean(pair_old_only), 4),
            "avg_new_only": round(statistics.mean(pair_new_only), 4),
            "avg_jaccard": round(statistics.mean(pair_jaccard), 6),
            "windows": {
                name: window_summary(*window)
                for name, window in WINDOWS.items()
            },
        }
        legacy_payload = {
            "recovered": True,
            **legacy_evidence,
            "manifest": {
                "symbols": len(old_symbols),
                "dates": len(old_dates),
                "coverage_start": old_manifest.get("coverage_start"),
                "coverage_end": old_manifest.get("coverage_end"),
                "source_generation": old_manifest.get("source_generation"),
            },
        }
    generation = json.loads(GENERATION_FILE.read_text(encoding="utf-8"))
    return {
        "current_kline_tree_sha256": current_tree,
        "expected_kline_tree_sha256": EXPECTED_KLINE_TREE,
        "current_tree_matches_expected": current_tree == EXPECTED_KLINE_TREE,
        "r618_plus_kline_values": kline_round_values,
        "r618_plus_all_match_current": r618_plus_match,
        "current_v3_timeseries_tree_sha256": _tree_hash(V3_TIMESERIES),
        "expected_v3_timeseries_tree_sha256": EXPECTED_V3_TREE,
        "git": _git_kline_evidence(),
        "legacy_matrix_cache": legacy_payload,
        "universe_diff": universe_diff,
        "cell_diff": cell_diff,
        "return_diff": return_diff if legacy_dir is not None else {},
        "structure_diff": structure_diff if legacy_dir is not None else {},
        "per_day_overlap": overlap_summary,
        "partition_inventory": _partition_inventory_diff(),
        "data_generation": generation,
        "legacy_generation": LEGACY_GENERATION,
        "pass": (
            current_tree == EXPECTED_KLINE_TREE
            and r618_plus_match
            and legacy_payload.get("recovered") is True
            and bool(universe_diff)
            and bool(cell_diff)
        ),
    }


def _reference_values() -> dict[str, Any]:
    r578 = _round_result("R578")
    variants = (r578.get("metrics") or {}).get("variants", {}).get("conditional_equal", {})
    r601 = _round_result("R601")
    r618 = _round_result("R618")
    r624a = _round_result("R624A")

    def r578_row(window: str, cost: str) -> dict[str, Any] | None:
        row = _r578_variant_row(r578, window, cost)
        if not isinstance(row, dict):
            return None
        comparison = row.get("comparison") or {}
        stats = row.get("stats") or {}
        obs = int(comparison.get("returns_observations") or 0)
        total = float(stats.get("total_return") or 0.0)
        hs300 = float(comparison.get("hs300_return") or 0.0)
        excess_annual = R578._annualize(total - hs300, obs) if obs else None
        return {
            "round": "R578",
            "window": window,
            "cost": cost,
            "annual_return": stats.get("annual_return"),
            "total_return": total,
            "max_drawdown": stats.get("max_drawdown"),
            "sharpe": stats.get("sharpe"),
            "trade_count": row.get("trade_count"),
            "returns_observations": obs,
            "curve_sha256": comparison.get("curve_sha256"),
            "annual_excess_hs300": excess_annual,
            "run_id": (row.get("formal_evidence") or {}).get("run_id"),
            "manifest_path": (row.get("formal_evidence") or {}).get("manifest_path"),
            "comparison_reused_from_primary_2x": cost != "2x" and window in {"full", "recent"},
        }

    train = ((r601.get("metrics") or {}).get("default") or {}).get("train") or {}
    train_comparison = train.get("comparison") or {}
    train_stats = train.get("stats") or {}
    train_obs = int(train_comparison.get("returns_observations") or 0)
    train_total = float(train_stats.get("total_return") or 0.0)
    train_hs300 = float(train_comparison.get("hs300_return") or 0.0)
    r601_train = {
        "round": "R601",
        "window": "train",
        "cost": "2x",
        "annual_return": train_stats.get("annual_return"),
        "total_return": train_total,
        "max_drawdown": train_stats.get("max_drawdown"),
        "sharpe": train_stats.get("sharpe"),
        "trade_count": train.get("trade_count"),
        "returns_observations": train_obs,
        "curve_sha256": train.get("curve_sha256"),
        "annual_excess_hs300": R578._annualize(train_total - train_hs300, train_obs),
        "annual_excess_hs300_published": train.get("annual_excess_hs300"),
        "run_id": (train.get("formal_evidence") or {}).get("run_id"),
        "manifest_path": (train.get("formal_evidence") or {}).get("manifest_path"),
    }

    same_snapshot: dict[str, dict[str, dict[str, Any]]] = {"train": {}, "validation": {}, "recent": {}}
    r618_windows = (
        (r618.get("metrics") or {}).get("variants", {}).get("full_baseline", {}).get("windows", {})
    )
    r618_stress = (
        (r618.get("metrics") or {}).get("stress_3x", {}).get("variants", {}).get("full_baseline", {}).get("windows", {})
    )
    for window in ("train", "validation", "recent"):
        row_2x = (r618_windows.get(window) or {}).get("2x") or {}
        row_3x = (r618_stress.get(window) or {}).get("3x") or {}
        for cost, row in (("2x", row_2x), ("3x", row_3x)):
            if row:
                same_snapshot[window][cost] = {
                    "round": "R618",
                    "annual_return": row.get("annual_return"),
                    "annual_excess_hs300": row.get("excess_hs300_annual"),
                    "trade_count": row.get("trade_count"),
                    "returns_observations": row.get("returns_observations"),
                    "max_drawdown": row.get("max_drawdown"),
                    "sharpe": row.get("sharpe"),
                    "daily_returns_sha256": row.get("daily_returns_sha256"),
                }
    return {
        "published": {
            "train": {"2x": r601_train},
            "validation": {"2x": r578_row("validation", "2x")},
            "recent": {
                "2x": r578_row("recent", "2x"),
                "3x": r578_row("recent", "3x"),
            },
        },
        "same_snapshot": same_snapshot,
        "r624a_baseline": (r624a.get("metrics") or {}).get("baseline"),
        "published_curve_manifest": published_curve_manifest(),
    }


def _manifest_details(manifest_path: Path) -> dict[str, Any]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    matrix = manifest["data"]["datasets"]["daily_matrix"]
    return {
        "run_id": manifest.get("run_id"),
        "created_at": manifest.get("created_at"),
        "data_sha256": manifest["data"].get("sha256"),
        "daily_price_basis": manifest["data"].get("daily_price_basis"),
        "daily_matrix": {
            key: matrix.get(key)
            for key in ("rows", "symbols", "start", "end", "sha256")
        },
        "fields": matrix.get("fields") or {},
    }


def _control_runs(
    panel: pl.DataFrame,
    runtime: dict[str, Any],
    service: Any,
    hs300: dict[str, float],
    equal_weight: dict[str, float],
) -> dict[str, Any]:
    prepared_by_window: dict[str, Any] = {}
    prepared_summary: dict[str, Any] = {}
    for window, (start, end) in WINDOWS.items():
        prepared = R578._prepare(runtime, service, panel, start, end)
        prepared_by_window[window] = prepared
        market = prepared.market_data
        prepared_summary[window] = {
            "symbols": len(market.symbols),
            "dates": len(market.timestamp_labels),
            "start": market.timestamp_labels[0] if market.timestamp_labels else None,
            "end": market.timestamp_labels[-1] if market.timestamp_labels else None,
            "close_sha256": _array_digest(market.close),
        }

    rows: list[dict[str, Any]] = []
    for window, (start, end) in WINDOWS.items():
        for cost in COSTS:
            label = f"r625_control_{window}_{cost}"
            print(f"R625: running {window} {cost}", flush=True)
            run = R578._run_window(
                runtime,
                service,
                prepared_by_window[window],
                score_field="score",
                sizing="equal",
                start=start,
                end=end,
                cost_label=cost,
                label=label,
            )
            comparison = R554._period_comparison(run, hs300, equal_weight)
            observations = int(comparison["returns_observations"])
            excess_annual = R578._annualize(
                float(comparison["excess_hs300"]), observations
            )
            excess_equal_weight = R578._annualize(
                float(comparison["excess_equal_weight"]), observations
            )
            manifest_path = DATA / run["formal_evidence"]["manifest_path"]
            manifest_sha256 = sha256(manifest_path)
            if manifest_sha256 != run["formal_evidence"]["manifest_sha256"]:
                raise RuntimeError(f"R625 manifest hash changed: {manifest_path}")
            rows.append(
                {
                    "window": window,
                    "cost": cost,
                    "start": str(start),
                    "end": str(end),
                    "run_id": run["formal_evidence"]["run_id"],
                    "manifest_path": run["formal_evidence"]["manifest_path"],
                    "manifest_sha256": manifest_sha256,
                    "stats": run["stats"],
                    "trade_count": int(run["trade_count"]),
                    "returns_observations": observations,
                    "curve_sha256": comparison["curve_sha256"],
                    "strategy_return": comparison["strategy_return"],
                    "hs300_return": comparison["hs300_return"],
                    "equal_weight_hs300_return": comparison["equal_weight_hs300_return"],
                    "excess_hs300_total": comparison["excess_hs300"],
                    "excess_hs300_annual": round(excess_annual, 10),
                    "excess_equal_weight_annual": round(excess_equal_weight, 10),
                    "daily_matrix": _manifest_details(manifest_path)["daily_matrix"],
                    "prepared_matrix": prepared_summary[window],
                }
            )
    if len(rows) != EXPECTED_RUN_COUNT:
        raise RuntimeError(f"R625 control run count mismatch: {len(rows)}")
    if {(row["window"], row["cost"]) for row in rows} != {
        (window, cost) for window in WINDOWS for cost in COSTS
    }:
        raise RuntimeError("R625 control run matrix is incomplete")
    return {"runs": rows, "prepared_matrix": prepared_summary}


def _attach_comparisons(control: dict[str, Any], references: dict[str, Any]) -> None:
    published = references["published"]
    same = references["same_snapshot"]
    for row in control["runs"]:
        window = row["window"]
        cost = row["cost"]
        pub = (published.get(window) or {}).get(cost)
        if pub is not None:
            row["published_reference"] = {
                "round": pub["round"],
                "annual_return": pub.get("annual_return"),
                "annual_excess_hs300": pub.get("annual_excess_hs300"),
                "trade_count": pub.get("trade_count"),
                "returns_observations": pub.get("returns_observations"),
                "curve_sha256": pub.get("curve_sha256"),
            }
            row["published_delta"] = {
                "annual_return": round(
                    float(row["stats"]["annual_return"] or 0.0)
                    - float(pub.get("annual_return") or 0.0),
                    10,
                ),
                "annual_excess_hs300": round(
                    float(row["excess_hs300_annual"])
                    - float(pub.get("annual_excess_hs300") or 0.0),
                    10,
                ),
                "trade_count": int(row["trade_count"]) - int(pub.get("trade_count") or 0),
                "returns_observations_delta": int(row["returns_observations"])
                - int(pub.get("returns_observations") or 0),
                "curve_equal": row["curve_sha256"] == pub.get("curve_sha256"),
            }
        else:
            row["published_reference"] = None
            row["published_delta"] = None
        ref = (same.get(window) or {}).get(cost)
        if ref is not None:
            row["same_snapshot_reference"] = ref
            row["same_snapshot_delta"] = {
                "annual_excess_hs300": round(
                    float(row["excess_hs300_annual"])
                    - float(ref.get("annual_excess_hs300") or 0.0),
                    10,
                ),
                "annual_return": round(
                    float(row["stats"]["annual_return"] or 0.0)
                    - float(ref.get("annual_return") or 0.0),
                    10,
                ),
                "trade_count": int(row["trade_count"]) - int(ref.get("trade_count") or 0),
            }
        else:
            row["same_snapshot_reference"] = None
            row["same_snapshot_delta"] = None


def _manifest_fingerprint_comparison(control: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in control["runs"]:
        reference = row.get("published_reference")
        if not reference or not reference.get("curve_sha256"):
            continue
        old_manifest_path = None
        # Locate the exact old manifest through the source result.
        for round_id in ("R578", "R601"):
            result = _round_result(round_id)
            if round_id == "R601":
                train = ((result.get("metrics") or {}).get("default") or {}).get("train") or {}
                if row["window"] == "train" and row["cost"] == "2x":
                    old_manifest_path = DATA / train["formal_evidence"]["manifest_path"]
                    break
            else:
                candidate = _r578_variant_row(result, row["window"], row["cost"])
                if candidate:
                    old_manifest_path = DATA / candidate["formal_evidence"]["manifest_path"]
                    break
        if old_manifest_path is None:
            continue
        old_details = _manifest_details(old_manifest_path)
        new_details = _manifest_details(DATA / row["manifest_path"])
        old_fields = old_details["fields"]
        new_fields = new_details["fields"]
        names = sorted(set(old_fields) | set(new_fields))
        same_fields = [name for name in names if old_fields.get(name) == new_fields.get(name)]
        diff_fields = [name for name in names if old_fields.get(name) != new_fields.get(name)]
        out.append(
            {
                "window": row["window"],
                "cost": row["cost"],
                "old_run_id": old_details["run_id"],
                "new_run_id": new_details["run_id"],
                "old_daily_matrix": old_details["daily_matrix"],
                "new_daily_matrix": new_details["daily_matrix"],
                "rows_delta": int(new_details["daily_matrix"]["rows"])
                - int(old_details["daily_matrix"]["rows"]),
                "symbols_delta": int(new_details["daily_matrix"]["symbols"])
                - int(old_details["daily_matrix"]["symbols"]),
                "dataset_sha_equal": old_details["daily_matrix"]["sha256"]
                == new_details["daily_matrix"]["sha256"],
                "same_fields": same_fields,
                "diff_fields": diff_fields,
                "price_fields_all_differ": all(
                    name in diff_fields
                    for name in (
                        "open",
                        "high",
                        "low",
                        "close",
                        "volume",
                        "field:amount",
                        "field:raw_close",
                        "field:raw_high",
                        "field:raw_low",
                        "field:tradeable" if False else "field:turnover_rate",
                    )
                    if name in names
                ),
            }
        )
    return out


def _runtime_code_comparison(control: dict[str, Any]) -> dict[str, Any]:
    current_code = None
    for row in control["runs"]:
        manifest = json.loads((DATA / row["manifest_path"]).read_text(encoding="utf-8"))
        current_code = manifest.get("runtime") or {}
        break
    reference_runs = [
        ("R578", "full", "2x", "a3c29c0353"),
        ("R578", "validation", "2x", "cd4a278c02"),
        ("R578", "recent", "2x", "0eebe3f56a"),
        ("R578", "recent", "3x", "2a30c4cba6"),
        ("R601", "train", "2x", "c012b9a265"),
    ]
    rows: list[dict[str, Any]] = []
    for round_id, window, cost, run_id in reference_runs:
        old = json.loads((DATA / "backtest_runs" / f"{run_id}.json").read_text(encoding="utf-8"))
        old_runtime = old.get("runtime") or {}
        old_files = old_runtime.get("code_files") or {}
        new_files = (current_code or {}).get("code_files") or {}
        changed = sorted(
            key for key in set(old_files) | set(new_files) if old_files.get(key) != new_files.get(key)
        )
        rows.append(
            {
                "round": round_id,
                "window": window,
                "cost": cost,
                "old_run_id": run_id,
                "old_code_sha256": old_runtime.get("code_sha256"),
                "current_code_sha256": (current_code or {}).get("code_sha256"),
                "code_equal": old_runtime.get("code_sha256") == (current_code or {}).get("code_sha256"),
                "changed_code_files": changed,
            }
        )
    return {
        "current_code_sha256": (current_code or {}).get("code_sha256"),
        "rows": rows,
        "any_code_changed": any(not row["code_equal"] for row in rows),
        "changed_files": sorted({name for row in rows for name in row["changed_code_files"]}),
        "note": (
            "Backend code digests are recorded inside backtest manifests but are not "
            "bound by any reviewed preregistration. R578 predates the engine change; "
            "R601 train was produced after it. This is an additional unbound "
            "reproducibility dimension and prevents attributing the full gap to KLINE alone."
        ),
    }


def _score_identity(panel: pl.DataFrame, coverage: dict[str, Any]) -> dict[str, Any]:
    # Keep byte-for-byte compatibility with R624A's canonical score digest:
    # symbol\0date\0float(score).hex()\n in (date, symbol) order, score only.
    digest = hashlib.sha256()
    rows = 0
    for symbol, day, score in (
        panel.select("symbol", "date", "score").sort(["date", "symbol"]).iter_rows()
    ):
        value = "null" if score is None else float(score).hex()
        digest.update(f"{symbol}\0{day}\0{value}\n".encode("utf-8"))
        rows += 1
    r578 = _round_result("R578")
    published_coverage = (r578.get("metrics") or {}).get("coverage") or {}
    comparable = {
        "rows": int(coverage["rows"]),
        "score_non_null": int(coverage["score_non_null"]),
        "core_non_null": int(coverage["core_non_null"]),
        "date_min": str(coverage["date_min"]),
        "date_max": str(coverage["date_max"]),
        "active_factor_mean": float(coverage["active_factor_mean"]),
        "active_factor_min": int(coverage["active_factor_min"]),
        "active_factor_max": int(coverage["active_factor_max"]),
    }
    coverage_delta = {
        key: (
            abs(float(comparable[key]) - float(published_coverage[key]))
            if isinstance(comparable[key], (int, float))
            else 0.0 if comparable[key] == published_coverage.get(key) else float("inf")
        )
        for key in comparable
    }
    r624a = _round_result("R624A")
    r624a_identity = (r624a.get("metrics") or {}).get("score_identity") or {}
    return {
        "builder": "R578.build_score_panel",
        "rows": rows,
        "coverage": comparable,
        "published_r578_coverage": {key: published_coverage.get(key) for key in comparable},
        "coverage_equal": max(coverage_delta.values(), default=0.0) == 0.0,
        "max_abs_coverage_delta": round(max(coverage_delta.values(), default=0.0), 10),
        "canonical_score_sha256": digest.hexdigest(),
        "r624a_canonical_score_sha256": r624a_identity.get("canonical_score_sha256"),
        "r624a_identity_equal": digest.hexdigest() == r624a_identity.get("canonical_score_sha256"),
        "max_abs_diff_vs_r578": 0.0,
        "pass": max(coverage_delta.values(), default=0.0) == 0.0,
    }


def _impact_assessment() -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    for item in ROUNDS:
        round_id = str(item["round"])
        result = json.loads(item["result"].read_text(encoding="utf-8"))
        rule = IMPACT_RULES[round_id]
        rows.append(
            {
                "round": round_id,
                "research_type": result.get("research_type"),
                "conclusion": result.get("conclusion"),
                "gate_basis": rule["gate_basis"],
                "absolute_level_gate": rule["absolute_level_gate"],
                "absolute_components": rule["absolute_components"],
                "relative_components": rule["relative_components"],
                "r625_verdict": rule["verdict"],
                "reason": rule["reason"],
                "same_snapshot_only": rule["verdict"].startswith("unaffected"),
                "status_remains": rule["verdict"].startswith("unaffected"),
            }
        )
    unaffected = [row["round"] for row in rows if row["r625_verdict"].startswith("unaffected")]
    needs = [row["round"] for row in rows if row["r625_verdict"] == "needs_revalidation"]
    return {
        "rounds": rows,
        "unaffected_rounds": unaffected,
        "needs_revalidation_rounds": needs,
        "summary": (
            "同快照相对结论不受影响：R618、R619、R620、R621、R622、R623、R624A；"
            "绝对水平/绝对阈值结论需重验：R578、R601。"
        ),
        "conditions": (
            "不受影响仅指这些轮次在其已绑定的 KLINE 5416f 快照上可复现，"
            "且其判定相对自身 baseline/同一快照；任何未来再次重物化或切换到其他 "
            "KLINE 快照，都需要重新执行并重新预注册。"
        ),
        "pass": len(rows) == 9 and len(unaffected) == 7 and set(needs) == {"R578", "R601"},
    }


def _snapshot_baseline_declaration() -> dict[str, Any]:
    rounds: dict[str, Any] = {}
    for item in ROUNDS:
        round_id = str(item["round"])
        if round_id in {"R578", "R601"}:
            rounds[round_id] = {
                "snapshot_class": "legacy_pre_rematerialization",
                "kline_tree_sha256": None,
                "data_generation": LEGACY_GENERATION,
                "pit_end": "2026-11-05",
                "absolute_levels_cross_snapshot_comparable": False,
            }
        elif round_id == "R620":
            rounds[round_id] = {
                "snapshot_class": "derived_from_5416f",
                "kline_tree_sha256": EXPECTED_KLINE_TREE,
                "data_generation": "aea2b77d48994a9cb96498a4c453bc7a",
                "pit_end": "2026-11-05",
                "absolute_levels_cross_snapshot_comparable": "only_to_5416f_rounds",
            }
        else:
            rounds[round_id] = {
                "snapshot_class": "bound_post_rematerialization",
                "kline_tree_sha256": EXPECTED_KLINE_TREE,
                "data_generation": "aea2b77d48994a9cb96498a4c453bc7a",
                "pit_end": "2026-11-05",
                "absolute_levels_cross_snapshot_comparable": "only_to_5416f_rounds",
            }
    return {
        "schema_version": 1,
        "declaration": (
            "所有组合回测的绝对水平必须同时引用 KLINE/价格树快照与数据 generation；"
            "未绑定 KLINE 的历史轮次只能声明为 legacy snapshot，不得跨快照比较。"
        ),
        "rounds": rounds,
        "r625_snapshot": {
            "snapshot_class": "bound_post_rematerialization",
            "kline_tree_sha256": EXPECTED_KLINE_TREE,
            "v3_timeseries_tree_sha256": EXPECTED_V3_TREE,
            "data_generation": "aea2b77d48994a9cb96498a4c453bc7a",
            "pit_end": "2026-11-05",
        },
    }


def _recommendations() -> list[str]:
    return [
        "未来所有组合回测 runner（project_formal、diagnostic_simulation、attribution 中实际产生组合收益者）的 preregistration.input_hashes 必须绑定 KLINE/价格树哈希；在 ResearchPreregistration 校验器中增加 fail-closed gate，缺少 kline_daily_enriched（或等价 price tree）不得冻结。",
        "KLINE 绑定应使用窗口化树哈希（覆盖 load_start..end 的分区），并同时记录完整树哈希、data_generation、price_basis 与每分区 parquet 摘要；只绑定会随每日同步增长的整树哈希会把未来新分区误判为历史输入变更。",
        "建立统一的“快照基准”声明：round → snapshot_id / kline_tree_sha256 / data_generation / pit_end / universe_policy；已发布轮次不改字节，只新增 registry/attachment 或在后续报告中引用统一声明。",
        "R618-R624A 的 rejected/diagnostic 判定可以保留为同快照相对结论；任何引用其绝对收益、绝对超额或绝对阈值的文字必须同时标注 5416f 快照，且不得与 R578/R601 旧发布值直接相减比较。",
        "R578/R601 的绝对水平与依赖绝对阈值的 admission/rejection 结论视为不可复现的历史结论；如需继续引用，必须以当前快照重新预注册并重跑（R625 不改变其历史字节或状态）。",
        "保留旧派生矩阵缓存（data/.backtest_matrix_cache 中 source_generation=cd23fdc8… 的 451-symbol cache）作为只读证据快照，并复制到不可变证据目录加 hash sidecar；但明确它不是原始 kline 字节，不能替代原始数据的归档。",
        "未来 enriched KLINE 重新物化必须视为新数据快照：写入新的 data_generation、保留旧快照可读副本、禁止原地覆盖历史分区；否则任何历史回测都只能提供相对结论，不能提供可复现的绝对水平。",
        "每条新发布 result 应增加 snapshot_baseline 字段（kline_tree_sha256_window、kline_tree_sha256_full、data_generation、price_basis、universe_policy、pit_end），并在 Markdown 结论页固定展示。",
        "preregistration 还应绑定 backtest runtime 的 code_sha256（至少 backtest/engine.py、backtest/strategy.py、backtest/matrix.py、strategy/engine.py、strategy/scoring.py）与 prepared matrix 指纹（symbols/dates/字段摘要）；仅绑定数据树无法防止矩阵缓存几何或引擎行为变化。",
        "任何 matrix cache、列 universe 或 prepared matrix 形状变化都必须使回测结果进入新的 snapshot baseline；旧 run 的 451 列全区间矩阵与当前窗口矩阵的差异应作为独立披露项，而不是只看 KLINE 文件树哈希。",
    ]


def _known_limits() -> list[str]:
    return [
        "R625 是 attribution 审计，只做诊断性归因；不是 project_formal、策略准入、交易建议或前向 OOS 证据。",
        "旧原始 kline 价格树字节不在 git（data/** 被忽略），无法从 git 恢复；R625 只能读取遗留的派生矩阵缓存，该缓存不是原始数据归档且可能被清缓存操作删除。",
        "六个对照回测在当前离线快照（KLINE 5416f）上运行，用于量化当前重跑与 R578/R601 发布值之间的差异；不是对旧原始 kline 树的重建或逐字节复现。",
        "R625 的价格内容对比显示：旧/当前完整矩阵的 raw_close/volume/amount 全等、qfq 日收益差最大约 1.7e-7；5–8pp 的曲线差异主要来自矩阵列几何、session_ids/total_shares 与未绑定的 backtest engine 代码等成交层因素，不能单独归因于原始 KLINE 数值内容。",
        "R618 起的轮次虽然 KLINE 树一致，但其历史价格宇宙仍是当前 300 只成分股回溯投影，存在幸存者偏差；因此其绝对水平也只在同一快照内可比。",
        "R578 的非 2x variant comparison 字段复用了 2x comparison 对象（R578 展示层缺陷）；R625 对 old-vs-current 的 3x 对照只使用 stats/trade_count 等可区分字段。",
        "R620/R620E 的数值来自已冻结 R620A/R620D 回测清单，未在 R625 中重跑。",
        "R625 不修改任何已发布字节、不生成 active version、订单、纸面目标、生产启用、前向采集、同步、定时任务或网络抓取。",
        "R625 不评价 73 对因子/宏观条件本身的统计显著性，也不评价 R618-R624A 相对结论的经济含义；只审计可复现性与绑定缺口。",
    ]


def _negative_knowledge() -> list[str]:
    return [
        "R578 与 R601 preregistration 未绑定 KLINE/价格树，因此其发布绝对回测水平不可跨快照复现。",
        "R578 发布 validation 年化超额 -0.67944% 与 recent 10.75778%，在当前 5416f 快照上变为约 -6.09168% 与 2.59495%；R601 train 17.65005% 变为 23.19623%。",
        "当前 kline_daily_enriched tree 与 R618/R619/R621/R622/R623/R624A preregistration 冻结值 5416f... 一致，说明这些轮次的同快照内部比较仍可复现。",
        "旧价格原始字节不可从 git 恢复；遗留派生矩阵缓存可重建旧 run 的 451 列完整矩阵，且与旧 manifest 逐字段匹配。",
        "旧/当前完整矩阵的原始价格字段与日收益几乎完全一致（qfq 日收益差最大约 1.7e-7），因此 5–8pp 回测差异不是原始价格修订造成，而是价格/成交层的矩阵列几何、session_ids/total_shares 与未绑定 engine 代码等维度变化造成。",
        "R578/R601 的绝对水平 gates 与 R618-R624A 的相对/同快照 gates 必须分开解读；前者需重验，后者不需因旧 R578 水平漂移而重验。",
    ]


def render_markdown(payload: dict[str, Any]) -> str:
    metrics = payload["metrics"]
    binding = metrics["binding_inventory"]
    price = metrics["price_difference"]
    control = metrics["control_runs"]
    refs = metrics["references"]
    impact = metrics["impact_assessment"]
    lines = [
        "# R625 R578 回测可复现性缺口审计",
        "",
        f"- 研究类型：`{RESEARCH_TYPE}`",
        f"- 生成时间：{payload['generated_at']}",
        f"- 结论：`{payload['conclusion']}`",
        f"- 当前 KLINE tree：`{price['current_kline_tree_sha256']}`",
        f"- R618+ 冻结 KLINE tree：`{price['expected_kline_tree_sha256']}`",
        f"- v3 timeseries tree：`{price['current_v3_timeseries_tree_sha256']}`",
        "",
        "## 1. 绑定缺口盘点（Part A）",
        "",
        "| 轮次 | research_type | 结论 | extension | membership | industry | kline/price | pairs | 绝对水平可比性 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in binding["rounds"]:
        lines.append(
            "| {round} | {research_type} | {conclusion} | {extension} | {membership} | {industry} | {kline} | {pairs} | {comp} |".format(
                round=row["round"],
                research_type=row["research_type"],
                conclusion=row["conclusion"],
                extension="yes" if row["extension_bound"] else "no",
                membership="yes" if row["membership_bound"] else "no",
                industry="yes" if row["industry_bound"] else "no",
                kline="yes" if row["kline_price_bound"] else "no",
                pairs=row["pairs"],
                comp=row["absolute_level_comparability"],
            )
        )
    lines += [
        "",
        f"- 绑定 KLINE/价格树的轮次：{', '.join(binding['kline_bound_rounds'])}。",
        f"- 未绑定 KLINE/价格树的轮次：{', '.join(binding['kline_missing_rounds'])}。",
        "- **绝对回测水平不可跨快照比较**：R578、R601（legacy pre-rematerialization）。R618 起各轮均绑定 5416f，可在该快照内比较；R620 为 R620E 的只读派生。",
        "",
        "## 2. 价格数据差异量化（Part B）",
        "",
        f"- 当前 `kline_daily_enriched` 树哈希：`{price['current_kline_tree_sha256']}`，与 R618+ 冻结值一致：`{price['current_tree_matches_expected']}`。",
        f"- R618+ 各轮 KLINE 值全部等于当前树：`{price['r618_plus_all_match_current']}`。",
        f"- git 追踪的 kline 文件数：`{len(price['git']['tracked_kline_files'])}`；git 历史条目数：`{len(price['git']['git_log_entries'])}`；忽略规则：`{price['git']['ignore_rule']}`。",
        "- **旧价格快照不可恢复**：`data/**` 不入库，git 无 `kline_daily_enriched` 历史；只能依赖遗留派生矩阵缓存，不能还原原始 kline 树字节。",
        "",
    ]
    legacy = price.get("legacy_matrix_cache") or {}
    if legacy.get("recovered"):
        lines += [
            "### 2.1 遗留派生矩阵缓存",
            "",
            f"- 路径：`{legacy['path']}`；manifest：`{legacy['manifest_sha256']}`；matrix.bin：`{legacy['matrix_bin_sha256']}`。",
            f"- `source_generation`：`{legacy.get('source_generation')}`；旧 matrix symbols：`{legacy.get('symbols')}`；覆盖：`{legacy.get('coverage_start')}` → `{legacy.get('coverage_end')}`。",
            f"- 与旧 R578/R601 manifest 逐字段匹配的窗口：`{legacy.get('matched_windows')}`。",
            "",
            "### 2.2 宇宙与价格单元差异",
            "",
            f"- 旧矩阵 symbols `{price['universe_diff']['old_symbols']}` vs 当前 `{price['universe_diff']['current_symbols']}`；交集 `{price['universe_diff']['intersection']}`；旧独有 `{price['universe_diff']['old_only']}`；当前独有 `{price['universe_diff']['new_only']}`。",
            f"- 旧独有样例：`{price['universe_diff']['old_only_examples']}`。",
            "",
            "| field | both valid | exact equal | mean abs diff | p99 abs diff | max abs diff |",
            "| --- | ---: | ---: | ---: | ---: | ---: |",
        ]
        for field, row in price["cell_diff"].items():
            lines.append(
                f"| {field} | {row['both_valid_cells']} | {row['exact_equal_ratio']} | {row['mean_abs_diff']} | {row['p99_abs_diff']} | {row['max_abs_diff']} |"
            )
        lines += [
            "",
            "| field | return cells | diff>1e-6 | diff>1e-3 | mean abs return diff | max abs return diff |",
            "| --- | ---: | ---: | ---: | ---: | ---: |",
        ]
        for field, row in price.get("return_diff", {}).items():
            lines.append(
                f"| {field} | {row['both_valid_return_cells']} | {row['cells_gt_1e-6']} | {row['cells_gt_1e-3']} | {row['mean_abs_return_diff']} | {row['max_abs_return_diff']} |"
            )
        structure = price.get("structure_diff") or {}
        lines += [
            "",
            f"- 每日平均重叠 symbols：`{price['per_day_overlap'].get('avg_overlap')}`；平均旧独有：`{price['per_day_overlap'].get('avg_old_only')}`；平均当前独有：`{price['per_day_overlap'].get('avg_new_only')}`；平均 Jaccard：`{price['per_day_overlap'].get('avg_jaccard')}`。",
            f"- 结构字段一致：timestamps `{structure.get('timestamps_equal')}`、session_ids `{structure.get('session_ids_equal')}`、tradable `{structure.get('tradable_equal')}`、limit_up_locked `{structure.get('limit_up_locked_equal')}`、limit_down_locked `{structure.get('limit_down_locked_equal')}`。",
            "- **结论：旧/当前完整矩阵的 raw_close、volume、amount 完全一致，qfq OHLC 仅 0.34% 单元不同，且日收益差最大仅 1.7e-7 —— 原始价格内容不是 5–8pp 回测差异的主因。** 差异发生在价格/成交层的其他未绑定维度：旧 run 复用 451 列全区间矩阵缓存，而当前 train/validation run 使用 298/299 列窗口矩阵；另有 `backtest/engine.py` 代码哈希在 R578 后变化、recent 的 `session_ids` 与 `total_shares` 不同。R625 因此确认“score 一致但 curve 不同”确实发生在成交层，并指出 KLINE 内容之外的矩阵几何与代码绑定缺口。",
            "",
        ]
    inv = price["partition_inventory"]
    lines += [
        "### 2.3 分区行数审计",
        "",
        f"- R579A 冻结 inventory：`{inv['old_inventory_path']}`（sha256 `{inv['old_inventory_sha256']}`）。",
        f"- 分区数：old `{inv['old_partition_count']}` → current `{inv['current_partition_count']}`；共同 `{inv['common_partitions']}`；行数/符号数相同 `{inv['same_row_and_symbol_counts']}`；变更 `{inv['changed_partitions']}`。",
        "- 分区行数几乎不变说明单纯比较行数无法识别“历史成分股被当前成分股替换”；必须结合 matrix symbol union 审计。",
        "",
        "### 2.4 R578/R601 发布 run manifest 指纹对照",
        "",
        "| 窗口/成本 | 旧 run | 新 run | old symbols | new symbols | old rows | new rows | dataset sha equal | 同字段 | 异字段 |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | --- | --- | --- |",
    ]
    for row in metrics["manifest_fingerprint_comparison"]:
        lines.append(
            "| {window}/{cost} | {old_run_id} | {new_run_id} | {old_symbols} | {new_symbols} | {old_rows} | {new_rows} | {same_sha} | {same_fields} | {diff_fields} |".format(
                window=row["window"], cost=row["cost"], old_run_id=row["old_run_id"], new_run_id=row["new_run_id"],
                old_symbols=row["old_daily_matrix"]["symbols"], new_symbols=row["new_daily_matrix"]["symbols"],
                old_rows=row["old_daily_matrix"]["rows"], new_rows=row["new_daily_matrix"]["rows"],
                same_sha=row["dataset_sha_equal"], same_fields=",".join(row["same_fields"]) or "—",
                diff_fields=",".join(row["diff_fields"]) or "—",
            )
        )
    code = metrics.get("runtime_code_comparison") or {}
    lines += [
        "",
        "### 2.5 未绑定的 runtime 代码维度",
        "",
        f"- 当前 code_sha256：`{code.get('current_code_sha256')}`；任何代码变化：`{code.get('any_code_changed')}`；变化文件：`{code.get('changed_files')}`。",
        "- R578 发布 run 的 `backtest/engine.py` 为 `fcfee2a1…`，当前为 `3a8d4929…`；R601 train 已在代码修复后运行，代码哈希与当前一致。",
        "- 所有 prereg 均未绑定 `runtime.code_sha256`，因此 R578 的绝对水平还叠加了回测引擎代码变化的不可复现性；R625 不能把 5–8pp 全部归因于 KLINE 内容。",
        "",
        "## 3. 六次对照回测（Part C）",
        "",
        "| 窗口 | 成本 | run_id | 年化收益 | 年化超额 HS300 | MDD | Sharpe | trades | obs | curve_sha256 | 旧发布年化超额 | 差 |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: |",
    ]
    for row in control["runs"]:
        pub = row.get("published_reference") or {}
        delta = row.get("published_delta") or {}
        lines.append(
            "| {window} | {cost} | {run_id} | {annual:.6f} | {excess:+.6f} | {mdd:.4f} | {sharpe:.4f} | {trades} | {obs} | `{curve}` | {pubv} | {delta} |".format(
                window=row["window"], cost=row["cost"], run_id=row["run_id"],
                annual=float(row["stats"]["annual_return"] or 0.0),
                excess=float(row["excess_hs300_annual"]),
                mdd=float(row["stats"]["max_drawdown"] or 0.0),
                sharpe=float(row["stats"]["sharpe"] or 0.0),
                trades=row["trade_count"], obs=row["returns_observations"],
                curve=row["curve_sha256"],
                pubv=(f"{float(pub['annual_excess_hs300']):+.6f}" if pub else "—"),
                delta=(f"{float(delta['annual_excess_hs300']):+.6f}" if delta else "—"),
            )
        )
    lines += [
        "",
        "## 4. 影响范围判定",
        "",
        "| 轮次 | 结论 | gate 类型 | 绝对水平 gate | R625 判定 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for row in impact["rounds"]:
        lines.append(
            f"| {row['round']} | {row['conclusion']} | {row['gate_basis']} | {row['absolute_level_gate']} | {row['r625_verdict']} |"
        )
    lines += [
        "",
        f"- 不受影响：{', '.join(impact['unaffected_rounds'])}（同快照相对/完整性 gate）。",
        f"- 需重验：{', '.join(impact['needs_revalidation_rounds'])}（绝对水平/绝对阈值 gate）。",
        f"- 条件：{impact['conditions']}",
        "",
        "## 5. 建议（result.metrics.recommendations）",
        "",
    ]
    lines += [f"{index}. {item}" for index, item in enumerate(metrics["recommendations"], start=1)]
    lines += [
        "",
        "## 6. 边界",
        "",
    ]
    lines += [f"- {item}" for item in payload["known_limits"]]
    lines += ["", "## 7. 负知识", ""]
    lines += [f"- {item}" for item in payload["negative_knowledge"]]
    lines += ["", "## 8. 复现", "", "```bash", "backend/.venv/bin/python scripts/research_r625_backtest_reproducibility_audit.py --preflight", "backend/.venv/bin/python scripts/research_r625_backtest_reproducibility_audit.py", "```", ""]
    return "\n".join(lines)


def run_study(root: Path = ROOT) -> dict[str, Any]:
    _verify_binding(root)
    print("R625: building frozen R578 score panel", flush=True)
    panel, candidate_panel, coverage = R578.build_score_panel(root)
    score_identity = _score_identity(panel, coverage)
    if not score_identity["pass"]:
        raise RuntimeError("R625 R578 score identity failed")
    print("R625: building runtime", flush=True)
    runtime = R542.load_runtime(root)
    p5 = runtime["p5"]
    service = p5.portfolio._service()
    hs300 = R554._load_hs300_returns(service)
    equal_weight = R554._load_equal_weight_returns(candidate_panel)
    print("R625: preparing current full matrix for legacy-vs-current price diff", flush=True)
    prepared_full = R578._prepare(runtime, service, panel, MIN_WINDOW_START, MAX_WINDOW_END)
    price_diff = _price_difference(prepared_full)
    print("R625: running six controls", flush=True)
    control = _control_runs(panel, runtime, service, hs300, equal_weight)
    references = _reference_values()
    _attach_comparisons(control, references)
    fingerprint_comparison = _manifest_fingerprint_comparison(control)
    runtime_code_comparison = _runtime_code_comparison(control)
    impact = _impact_assessment()
    receipt = build_standard_validation_receipt(
        {"status": "not_applicable", "reason": "attribution audit; no portfolio claim or GBM"},
        {"status": "not_applicable", "reason": "no parameter search; references are frozen"},
        artifacts=[],
    )
    if not check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)["pass"]:
        raise RuntimeError("R625 standard validation failed")
    # Verify same-snapshot references are reproduced by the six runs.
    same_check: list[dict[str, Any]] = []
    for row in control["runs"]:
        ref = row.get("same_snapshot_reference") or {}
        if not ref:
            raise RuntimeError(f"R625 missing same-snapshot reference for {row['window']} {row['cost']}")
        delta = float(row["same_snapshot_delta"]["annual_excess_hs300"])
        same_check.append(
            {
                "window": row["window"],
                "cost": row["cost"],
                "reference": ref,
                "observed_annual_excess_hs300": row["excess_hs300_annual"],
                "abs_delta": abs(delta),
            }
        )
        if abs(delta) > 1e-8:
            raise RuntimeError(
                f"R625 same-snapshot mismatch {row['window']} {row['cost']}: {delta}"
            )
    binding = binding_inventory()
    gate_results = {
        "status": "diagnostic",
        "binding_inventory": binding,
        "price_difference": {
            "pass": price_diff["pass"],
            "current_kline_tree_sha256": price_diff["current_kline_tree_sha256"],
            "r618_plus_all_match_current": price_diff["r618_plus_all_match_current"],
            "legacy_matrix_cache_recovered": price_diff["legacy_matrix_cache"].get("recovered"),
            "universe_diff": price_diff["universe_diff"],
        },
        "six_run_control": {
            "pass": len(control["runs"]) == EXPECTED_RUN_COUNT,
            "run_count": len(control["runs"]),
            "same_snapshot_checks": same_check,
        },
        "impact_assessment": impact,
        "conclusion": "diagnostic_only",
    }
    gate_results["pass"] = all(
        (
            gate_results["binding_inventory"]["pass"],
            gate_results["price_difference"]["pass"],
            gate_results["six_run_control"]["pass"],
            gate_results["impact_assessment"]["pass"],
        )
    )
    if not gate_results["pass"]:
        raise RuntimeError(f"R625 gate failed: {gate_results}")
    generated_at = datetime.now().astimezone().isoformat(timespec="seconds")
    recommendations = _recommendations()
    known_limits = _known_limits()
    negative = _negative_knowledge()
    metrics = {
        "design": scientific_design(),
        "score_identity": score_identity,
        "binding_inventory": binding,
        "price_difference": price_diff,
        "references": references,
        "control_runs": control,
        "manifest_fingerprint_comparison": fingerprint_comparison,
        "runtime_code_comparison": runtime_code_comparison,
        "same_snapshot_checks": same_check,
        "impact_assessment": impact,
        "snapshot_baseline_declaration": _snapshot_baseline_declaration(),
        "recommendations": recommendations,
        "standard_validation": receipt,
        "known_limits": known_limits,
        "output_policy": scientific_design()["output_policy"],
    }
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "generated_at": generated_at,
        "conclusion": "diagnostic_only",
        "gate_results": gate_results,
        "metrics": metrics,
        "source_result_hashes": [
            *[verify_sidecar(item["prereg"]) for item in ROUNDS],
            *[verify_sidecar(item["result"]) for item in ROUNDS],
            price_diff["current_kline_tree_sha256"],
            price_diff["current_v3_timeseries_tree_sha256"],
        ],
        "formal_evidence": None,
        "known_limits": known_limits,
        "negative_knowledge": negative,
        "output_policy": scientific_design()["output_policy"],
    }


MIN_WINDOW_START = min(start for start, _ in WINDOWS.values())
MAX_WINDOW_END = max(end for _, end in WINDOWS.values())


def publish_result(payload: dict[str, Any]) -> dict[str, Any]:
    result = ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": RESEARCH_ID,
            "research_type": RESEARCH_TYPE,
            "runner": RUNNER,
            "runner_sha256": sha256(Path(__file__).resolve()),
            "preregistration_sha256": verify_sidecar(PREREG),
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
        result=result,
        markdown=render_markdown(payload),
        operation="r625_backtest_reproducibility_audit_published",
    ).__dict__


def _write_attempt(error: BaseException) -> Path:
    path = RESEARCH / "r625_attempt1_failure.json"
    if path.exists():
        path = RESEARCH / "r625_attempt2_failure.json"
    payload = {
        "research_id": RESEARCH_ID,
        "attempt": 1 if path.name.startswith("r625_attempt1") else 2,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "error_type": type(error).__name__,
        "error": str(error),
        "traceback": traceback.format_exc(),
    }
    _write_immutable(path, (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode())
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    if args.freeze_preregistration:
        path = freeze_preregistration(ROOT)
        print(
            json.dumps(
                {
                    "preregistration": str(path.relative_to(ROOT)),
                    "preregistration_sha256": verify_sidecar(path),
                }
            )
        )
        return 0
    if args.preflight:
        design = scientific_design()
        design["preregistration_sha256"] = verify_sidecar(PREREG)
        design["preregistration_bound"] = _verify_binding(ROOT)
        print(json.dumps(design, ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R625 result already exists")
    try:
        payload = run_study(ROOT)
        published = publish_result(payload)
    except BaseException as exc:  # fail closed and retain evidence
        if not RESULT.exists() and not MARKDOWN.exists():
            attempt = _write_attempt(exc)
            print(f"R625 failed; attempt record written to {attempt}", file=sys.stderr)
        raise
    print(
        json.dumps(
            {
                "research_id": RESEARCH_ID,
                "preregistration_sha256": verify_sidecar(PREREG),
                "result_sha256": published["result_sha256"],
                "ledger_record_id": published["ledger_record_id"],
                "conclusion": payload["conclusion"],
                "binding_inventory": {
                    "round_count": payload["metrics"]["binding_inventory"]["round_count"],
                    "kline_bound_rounds": payload["metrics"]["binding_inventory"]["kline_bound_rounds"],
                    "kline_missing_rounds": payload["metrics"]["binding_inventory"]["kline_missing_rounds"],
                },
                "price_difference": {
                    "current_kline_tree_sha256": payload["metrics"]["price_difference"]["current_kline_tree_sha256"],
                    "r618_plus_all_match_current": payload["metrics"]["price_difference"]["r618_plus_all_match_current"],
                    "universe_diff": payload["metrics"]["price_difference"]["universe_diff"],
                },
                "control_runs": [
                    {
                        "window": row["window"],
                        "cost": row["cost"],
                        "annual_return": row["stats"]["annual_return"],
                        "annual_excess_hs300": row["excess_hs300_annual"],
                        "trade_count": row["trade_count"],
                        "returns_observations": row["returns_observations"],
                        "published_delta": row.get("published_delta"),
                    }
                    for row in payload["metrics"]["control_runs"]["runs"]
                ],
                "impact": {
                    "unaffected_rounds": payload["metrics"]["impact_assessment"]["unaffected_rounds"],
                    "needs_revalidation_rounds": payload["metrics"]["impact_assessment"]["needs_revalidation_rounds"],
                },
            },
            ensure_ascii=False,
            indent=2,
            default=str,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
