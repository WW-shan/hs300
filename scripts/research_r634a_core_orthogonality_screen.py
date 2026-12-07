#!/usr/bin/env python3
"""R634A: 新候选因子与 13 核心因子的正交性/增量价值审计（statistical_screen）。

研究范围
--------
从 ``data/factor_research/catalog/library_manifest_2026-12-03_v2.json`` 的
258 个因子中，取出 ``library_state=research_evidence`` 的 118 个因子；剔除
R578 的 13 个核心因子（其中 10 个在 research_evidence 中）以及
``research.incremental_status=statistical_pass`` 的已确认增量因子后，剩余
106 个。由于本研究的评估单位是个股横截面 rank IC，按 R575 的既有口径，
``cross_section_type=market_level`` 的 23 个市场级序列（同一交易日横截面为
常数，无法产生横截面 rank 相关）不进入横截面候选池；其余 83 个为合格候选。
83 > 60，因此按 ``research.ic_q_value`` 升序（null 视为 +inf，同值按 factor_id
升序）取前 60 个并冻结。

研究设计
--------
* 池/窗口/数据与 R630 一致：固定当前 283 只池（import
  ``research_r630_fixed_current_universe_evaluation`` 的
  ``build_fixed_universe`` / ``build_fixed_score_panel`` 复用），train
  2022-05-05..2024-12-31、validation 2025-01-01..2025-10-13、recent
  2025-10-14..2026-11-05、full 2022-05-05..2026-11-05。KLINE enriched 完整树
  与 v3 ext 完整树在 prereg 中绑定。
* 对每个候选因子：
  1) train 窗逐日横截面 rank 相关矩阵（候选 vs 13 个核心因子），报告
     max|mean signed corr| 及对应核心因子；
  2) 增量 IC：逐日把候选 rank、5 日前瞻收益 rank 分别对 13 核心等权
     ``core_score`` 的 rank 做带截距 OLS，取双残差 Pearson 相关（等价于
     偏相关公式）；train/validation 分窗做 Newey-West(20) HAC 检验；
  3) 年度符号一致性：2022/2023/2024/2025/2026 各年方向调整后的增量偏相关
     均值符号；
  4) 对全部可计算候选的 train 单侧 NW(20) p 值做 Benjamini-Hochberg FDR
     （q<=0.20）。
* 四档：orthogonal_incremental（max|corr|<0.60 且 train 单侧 p<=0.05 且
  BH q<=0.20 且 validation 方向调整增量 IC>0）、redundant
  （max|corr|>=0.60）、weak（可计算但增量不显著/validation 不同号）、
  not_computable（数据缺失且写明原因）。不产生任何组合收益结论。

纯历史 data-only 研究：不联网、不采集、不同步、不生成订单或 active version。
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import inspect
import json
import math
import random
import sys
import time
import traceback
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

root = Path(__file__).resolve().parents[1]
if str(root / "backend") not in sys.path:
    sys.path.insert(0, str(root / "backend"))

from app.backtest import stats_v2  # noqa: E402
from app.backtest.fundamentals import (  # noqa: E402
    FUNDAMENTAL_FACTOR_NAMES,
    attach_fundamental_factors,
    load_fundamental_snapshot,
)
from app.data_quality.kline_partitions import (  # noqa: E402
    FULL_MARKET_SNAPSHOT_PARTITIONS,
    NON_TRADING_DAY_PARTITIONS,
)
from app.factor_research.extended_parameter_data import (  # noqa: E402
    load_existing_ext_factors,
)
from app.factor_research.locking import FileLockUnavailableError  # noqa: E402
from app.factor_research.research_contract import (  # noqa: E402
    ResearchResultEnvelope,
    publish_research_artifacts,
)
from app.factor_research.signal_scan import calculate_rank_ic  # noqa: E402
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)
from app.factors import store  # noqa: E402
from app.factors.ext_factors import ensure_synced  # noqa: E402
from app.factors.registry import factor_dependencies, get_factor  # noqa: E402
from app.indicators.pipeline import INDICATOR_COLUMNS, compute_indicators  # noqa: E402
from app.strategy.scoring import materialize_scoring_columns  # noqa: E402

RESEARCH_TYPE = "statistical_screen"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r634a_core_orthogonality_screen_preregistration.json"
)

research_id = "R634A"
runner = "scripts/research_r634a_core_orthogonality_screen.py"
data_dir = root / "data"
research_dir = data_dir / "factor_research" / "research"
prereg_path = root / RESEARCH_PREREGISTRATION
result_path = research_dir / "r634a_core_orthogonality_screen_result.json"
markdown_path = research_dir / "r634a_core_orthogonality_screen_result.md"
attempt_path = research_dir / "r634a_attempt1_failure.json"

manifest_path = (
    data_dir / "factor_research" / "catalog" / "library_manifest_2026-12-03_v2.json"
)
kline_root = data_dir / "kline_daily_enriched"
kline_raw_root = data_dir / "kline_daily"
ext_root = data_dir / "ext_data" / "alt_hs300_v3_2026_12_02" / "timeseries"
current_members_path = data_dir / "hs300" / "current_members.json"

r578_runner_path = root / "scripts" / "research_r578_macro_gated_portfolio.py"
r606_runner_path = root / "scripts" / "research_r606_factor_transform_screen.py"
r630_runner_path = root / "scripts" / "research_r630_fixed_current_universe_evaluation.py"
r578_result_path = research_dir / "r578_macro_gated_portfolio_result.json"
r606_v2_result_path = research_dir / "r606_factor_transform_screen_v2_result.json"
r630_result_path = research_dir / "r630_fixed_current_universe_evaluation_result.json"
r580_la2_result_path = (
    research_dir / "r580_lookahead_audit_ext_fields_2026-12-04_v2_result.json"
)

start = date(2022, 5, 5)
train_end = date(2024, 12, 31)
validation_start = date(2025, 1, 1)
validation_end = date(2025, 10, 13)
recent_start = date(2025, 10, 14)
end = date(2026, 11, 5)
load_start = date(2019, 1, 1)

windows: dict[str, tuple[date, date]] = {
    "full": (start, end),
    "train": (start, train_end),
    "validation": (validation_start, validation_end),
    "recent": (recent_start, end),
}

horizon = 5
nw_lag = 20
minimum_cross_section = 30
minimum_coverage = 0.75
minimum_valid_dates = 500
minimum_core_corr_dates = 100
minimum_train_partial_dates = 100
max_core_rank_corr = 0.60
train_one_sided_p_max = 0.05
max_fdr_q = 0.20
candidate_cap = 60

core_factor_fields = (
    "dividend_yield",
    "fund_holding_ratio_low",
    "holder_top10_share_chg_qoq",
    "holder_top10_share_chg_yoy",
    "lhb_event_count_20d_low",
    "lhb_inst_net_buy_ratio_20d",
    "short_ratio_low",
    "idio_vol_20d_low",
    "idio_vol_40d_low",
    "idio_vol_60d_low",
    "vol_of_vol_20d_low",
    "vol_of_vol_60d_low",
    "cs_spread_60d",
)

price_columns = (
    "symbol",
    "date",
    "open",
    "high",
    "low",
    "close",
    "raw_close",
    "volume",
    "amount",
    "turnover_rate",
    "consecutive_limit_ups",
)

runtime_files = (
    "backend/app/backtest/stats_v2.py",
    "backend/app/backtest/fundamentals.py",
    "backend/app/data_quality/kline_partitions.py",
    "backend/app/factor_research/extended_parameter_data.py",
    "backend/app/factor_research/locking.py",
    "backend/app/factor_research/research_contract.py",
    "backend/app/factor_research/signal_scan.py",
    "backend/app/factor_research/standard_validation.py",
    "backend/app/factors/dsl.py",
    "backend/app/factors/ext_factors.py",
    "backend/app/factors/materialize_cache.py",
    "backend/app/factors/py_expr.py",
    "backend/app/factors/registry.py",
    "backend/app/factors/store.py",
    "backend/app/indicators/pipeline.py",
    "backend/app/strategy/scoring.py",
    "scripts/research_r578_macro_gated_portfolio.py",
    "scripts/research_r606_factor_transform_screen.py",
    "scripts/research_r630_fixed_current_universe_evaluation.py",
)

_runtime_registry_ready = False
_manifest_cache: dict[str, Any] | None = None
_catalog_snapshot_cache: dict[str, Any] | None = None
_selection_cache: dict[str, Any] | None = None
_candidate_specs_cache: dict[str, Any] | None = None
_core_bundle_cache: tuple[dict[str, Any], str] | None = None
_method_binding_cache: dict[str, Any] | None = None
_r630_materials_cache: dict[str, Any] | None = None


# ---------------------------------------------------------------------------
# 基础工具
# ---------------------------------------------------------------------------
def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def bytes_sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def canonical_sha256(value: Any) -> str:
    raw = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def tree_hash(ts_root: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    paths = sorted(Path(ts_root).glob("date=*/part.parquet"))
    if not paths:
        raise FileNotFoundError(ts_root)
    for path in paths:
        digest.update(path.relative_to(ts_root).as_posix().encode())
        digest.update(b"\0")
        with path.open("rb") as stream:
            while chunk := stream.read(1024 * 1024):
                digest.update(chunk)
        digest.update(b"\0")
    return digest.hexdigest(), len(paths)


def verify_sidecar(path: Path) -> str:
    sidecar = Path(path).with_name(Path(path).name + ".sha256")
    if not sidecar.is_file():
        raise RuntimeError(f"missing sidecar: {path}")
    parts = sidecar.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != Path(path).name or parts[0] != sha256(path):
        raise RuntimeError(f"invalid sidecar: {path}")
    return parts[0]


def _write_immutable(path: Path, raw: bytes) -> None:
    if path.exists():
        raise FileExistsError(f"immutable research artifact already exists: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
    path.with_name(path.name + ".sha256").write_text(
        f"{hashlib.sha256(raw).hexdigest()}  {path.name}\n", encoding="ascii"
    )


def _load_module(name: str) -> Any:
    path = root / "scripts" / f"{name}.py"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _strict_output_policy() -> dict[str, Any]:
    return {
        "active_version": None,
        "orders_generated": False,
        "paper_target_generated": False,
        "production_enabled": False,
    }


def _ensure_runtime_registry() -> None:
    global _runtime_registry_ready
    if _runtime_registry_ready:
        return
    ensure_synced(data_dir)
    store.load_into_registry(data_dir)
    _runtime_registry_ready = True


def _round(value: Any, digits: int = 6) -> Any:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        if not math.isfinite(float(value)):
            return None
        return round(float(value), digits)
    return value


def _finite(values: Any) -> np.ndarray:
    array = np.asarray(
        [value for value in values if value is not None and np.isfinite(value)],
        dtype=float,
    )
    return array


# ---------------------------------------------------------------------------
# 输入绑定
# ---------------------------------------------------------------------------
def _load_manifest() -> dict[str, Any]:
    global _manifest_cache
    if _manifest_cache is None:
        _manifest_cache = json.loads(manifest_path.read_text(encoding="utf-8"))
    return _manifest_cache


def _catalog_snapshot_path() -> Path:
    manifest = _load_manifest()
    snapshot_id = str(manifest["catalog_snapshot_id"]).removeprefix("sha256:")
    return (
        data_dir
        / "factor_research"
        / "catalog"
        / "snapshots"
        / f"{snapshot_id}.json"
    )


def _catalog_snapshot() -> dict[str, Any]:
    global _catalog_snapshot_cache
    if _catalog_snapshot_cache is None:
        _catalog_snapshot_cache = json.loads(
            _catalog_snapshot_path().read_text(encoding="utf-8")
        )
    return _catalog_snapshot_cache


def _ext_config_columns() -> set[str]:
    config = json.loads((ext_root.parent / "config.json").read_text(encoding="utf-8"))
    return {
        f"ext_alt_hs300_{field['name']}"
        for field in config.get("fields", [])
        if field.get("dtype") in {"int", "float"}
    }


def _core_factor_specs() -> dict[str, str]:
    """返回 R578 13 核心因子（field -> 经济方向 high/low）。

    R578 的 FACTOR_DIRECTIONS 有一个不透明键；R606 的 R578_FACTORS 冻结了
    13 个字段，使用集合补集唯一解析该键为 idio_vol_60d_low（R632B 同口径）。
    """
    r578 = _load_module("research_r578_macro_gated_portfolio")
    r606 = _load_module("research_r606_factor_transform_screen")
    directions = dict(r578.FACTOR_DIRECTIONS)
    if len(directions) != 13:
        raise RuntimeError("R578 FACTOR_DIRECTIONS must contain 13 factors")
    resolved: dict[str, str] = {}
    opaque: list[tuple[str, str]] = []
    for factor_id, direction in directions.items():
        if factor_id.startswith("ext_alt_hs300_"):
            resolved[factor_id.removeprefix("ext_alt_hs300_")] = direction
        else:
            opaque.append((str(factor_id), direction))
    missing = sorted(set(r606.R578_FACTORS) - set(resolved))
    if len(opaque) != len(missing):
        raise RuntimeError("cannot resolve R578 FACTOR_DIRECTIONS against R606 fields")
    for (_opaque_id, direction), field in zip(opaque, missing, strict=True):
        resolved[field] = direction
    if set(resolved) != set(r606.R578_FACTORS):
        raise RuntimeError("R578 core factor set does not match R606 R578_FACTORS")
    return dict(sorted(resolved.items()))


def core_factor_bundle() -> tuple[dict[str, Any], str]:
    global _core_bundle_cache
    if _core_bundle_cache is not None:
        return _core_bundle_cache
    manifest = _load_manifest()
    records = {row["factor_id"]: row for row in manifest["records"]}
    specs = _core_factor_specs()
    rows: list[dict[str, Any]] = []
    for field, direction in specs.items():
        factor_id = f"ext_alt_hs300_{field}"
        record = records.get(factor_id)
        if record is None:
            raise RuntimeError(f"core factor missing from manifest: {factor_id}")
        rows.append(
            {
                "factor_id": factor_id,
                "field": field,
                "direction": direction,
                "label": record["label"],
                "definition_fingerprint": record["definition_fingerprint"],
                "data_class": record["data_class"],
                "cross_section_type": record["cross_section_type"],
            }
        )
    bundle = {
        "schema_version": 1,
        "source_files": {
            "r578_runner": {
                "path": r578_runner_path.relative_to(root).as_posix(),
                "sha256": sha256(r578_runner_path),
            },
            "r606_runner": {
                "path": r606_runner_path.relative_to(root).as_posix(),
                "sha256": sha256(r606_runner_path),
            },
            "library_manifest": {
                "path": manifest_path.relative_to(root).as_posix(),
                "sha256": sha256(manifest_path),
            },
        },
        "factors": rows,
    }
    _core_bundle_cache = (bundle, canonical_sha256(bundle))
    return _core_bundle_cache


def candidate_selection() -> dict[str, Any]:
    """冻结候选集：research_evidence → 排除核心/已确认增量/市场级 → q 升序前 60。"""
    global _selection_cache
    if _selection_cache is not None:
        return _selection_cache
    manifest = _load_manifest()
    records = manifest["records"]
    core_ids = {f"ext_alt_hs300_{field}" for field in _core_factor_specs()}
    research_evidence = [
        row for row in records if row["library_state"] == "research_evidence"
    ]
    core_in_research = [
        row for row in research_evidence if row["factor_id"] in core_ids
    ]
    confirmed_incremental = [
        row
        for row in research_evidence
        if (row.get("research") or {}).get("incremental_status") == "statistical_pass"
    ]
    base_pool = [
        row
        for row in research_evidence
        if row["factor_id"] not in core_ids
        and (row.get("research") or {}).get("incremental_status")
        != "statistical_pass"
    ]
    deferred_market = [
        row for row in base_pool if row["cross_section_type"] == "market_level"
    ]
    eligible = [
        row for row in base_pool if row["cross_section_type"] != "market_level"
    ]

    def _q_key(row: dict[str, Any]) -> tuple[int, float, str]:
        q = (row.get("research") or {}).get("ic_q_value")
        if q is None:
            return (1, 0.0, str(row["factor_id"]))
        return (0, float(q), str(row["factor_id"]))

    ordered = sorted(eligible, key=_q_key)
    selected = ordered[:candidate_cap]
    selected_ids = [str(row["factor_id"]) for row in selected]
    eligible_ids = {str(row["factor_id"]) for row in eligible}
    selected_set = set(selected_ids)

    eligibility_rows: list[dict[str, Any]] = []
    for row in sorted(research_evidence, key=lambda item: str(item["factor_id"])):
        factor_id = str(row["factor_id"])
        research = row.get("research") or {}
        if factor_id in core_ids:
            exclusion_reason = "core_13"
        elif research.get("incremental_status") == "statistical_pass":
            exclusion_reason = "confirmed_incremental"
        elif row["cross_section_type"] == "market_level":
            exclusion_reason = "market_level_not_cross_sectional"
        elif factor_id in eligible_ids:
            exclusion_reason = None
        else:
            exclusion_reason = "not_eligible"
        rank = None
        if factor_id in eligible_ids:
            rank = 1 + next(
                index
                for index, item in enumerate(ordered)
                if str(item["factor_id"]) == factor_id
            )
        eligibility_rows.append(
            {
                "factor_id": factor_id,
                "cross_section_type": row["cross_section_type"],
                "data_class": row["data_class"],
                "kind": row["kind"],
                "direction": row["direction"],
                "library_state": row["library_state"],
                "incremental_status": research.get("incremental_status"),
                "ic_q_value": research.get("ic_q_value"),
                "eligible": factor_id in eligible_ids,
                "exclusion_reason": exclusion_reason,
                "rank_in_eligible": rank,
                "selected": factor_id in selected_set,
            }
        )

    selection = {
        "schema_version": 1,
        "manifest_path": manifest_path.relative_to(root).as_posix(),
        "manifest_sha256": sha256(manifest_path),
        "catalog_snapshot_path": _catalog_snapshot_path().relative_to(root).as_posix(),
        "catalog_snapshot_sha256": sha256(_catalog_snapshot_path()),
        "catalog_snapshot_id": manifest["catalog_snapshot_id"],
        "total_factors": int(manifest["counts"]["total"]),
        "library_state_counts": {
            "catalog_only": sum(
                1 for row in records if row["library_state"] == "catalog_only"
            ),
            "research_evidence": len(research_evidence),
        },
        "research_evidence_count": len(research_evidence),
        "core_factor_count": len(core_ids),
        "core_in_research_evidence": sorted(
            str(row["factor_id"]) for row in core_in_research
        ),
        "core_not_in_research_evidence": sorted(
            core_ids - {str(row["factor_id"]) for row in research_evidence}
        ),
        "confirmed_incremental_count": len(confirmed_incremental),
        "confirmed_incremental_non_core": sorted(
            str(row["factor_id"])
            for row in confirmed_incremental
            if str(row["factor_id"]) not in core_ids
        ),
        "base_pool_count_after_core_and_incremental": len(base_pool),
        "deferred_market_level_count": len(deferred_market),
        "deferred_market_level": sorted(
            str(row["factor_id"]) for row in deferred_market
        ),
        "eligible_count_after_market_filter": len(eligible),
        "cap": candidate_cap,
        "selected_count": len(selected_ids),
        "candidate_ids": selected_ids,
        "candidate_names_sha256": canonical_sha256(selected_ids),
        "eligible_not_selected": sorted(
            str(row["factor_id"]) for row in eligible if str(row["factor_id"]) not in selected_set
        ),
        "ranking_rule": (
            "eligible = library_state=research_evidence, not in R578 13 core, "
            "research.incremental_status != statistical_pass, and "
            "cross_section_type != market_level; sort by research.ic_q_value "
            "ascending with null treated as +inf, tie-break factor_id ascending; "
            "take first 60"
        ),
        "market_level_exclusion_reason": (
            "market-level series are constant within a date and cannot produce a "
            "cross-sectional rank correlation or cross-sectional rank IC; R575 "
            "deferred the same class to a separate macro-state screen"
        ),
        "untested_r632_exclusion": (
            "the 33 never-evaluated factors tracked by R632 are catalog_only and "
            "therefore structurally excluded because this study selects only "
            "library_state=research_evidence records"
        ),
        "eligibility_table": eligibility_rows,
    }
    _selection_cache = selection
    return selection


def candidate_specs() -> dict[str, dict[str, Any]]:
    global _candidate_specs_cache
    if _candidate_specs_cache is not None:
        return _candidate_specs_cache
    _ensure_runtime_registry()
    selection = candidate_selection()
    manifest = _load_manifest()
    records = {row["factor_id"]: row for row in manifest["records"]}
    snapshot = {row["factor_id"]: row for row in _catalog_snapshot()["factors"]}
    specs: dict[str, dict[str, Any]] = {}
    for factor_id in selection["candidate_ids"]:
        record = records[factor_id]
        snapshot_row = snapshot.get(factor_id, {})
        spec = get_factor(factor_id)
        dependencies = sorted(factor_dependencies({factor_id}))
        specs[factor_id] = {
            "label": record["label"],
            "group": record["group"],
            "kind": record["kind"],
            "data_class": record["data_class"],
            "cross_section_type": record["cross_section_type"],
            "declared_direction": record["direction"],
            "pit_status": record["pit_status"],
            "future_data_status": record["future_data_status"],
            "scale_free": record["scale_free"],
            "warmup_bars": record["warmup_bars"],
            "definition_fingerprint": record["definition_fingerprint"],
            "formula_text": snapshot_row.get("formula_text") or "",
            "dependencies": dependencies,
            "components": snapshot_row.get("components") or [],
            "registered": spec is not None,
            "registered_kind": spec.kind if spec is not None else None,
            "registered_warmup_bars": int(spec.warmup_bars) if spec is not None else None,
        }
    _candidate_specs_cache = specs
    return specs


def _dependency_availability() -> dict[str, Any]:
    _ensure_runtime_registry()
    allowed = (
        set(price_columns)
        | set(INDICATOR_COLUMNS)
        | _ext_config_columns()
        | set(FUNDAMENTAL_FACTOR_NAMES)
        | {"raw_high", "raw_low"}
    )
    missing: dict[str, list[str]] = {}
    for factor_id in candidate_selection()["candidate_ids"]:
        spec = get_factor(factor_id)
        if spec is None:
            missing[factor_id] = ["<unregistered>"]
            continue
        gaps = sorted(set(factor_dependencies({factor_id})) - allowed)
        if gaps:
            missing[factor_id] = gaps
    return {
        "all_resolvable": not missing,
        "missing_by_factor": missing,
        "allowed_input_classes": {
            "price_base": sorted(set(price_columns) | {"raw_high", "raw_low"}),
            "indicator_columns": sorted(INDICATOR_COLUMNS),
            "extension_columns_used_family": "ext_alt_hs300_v3_2026_12_02",
            "fundamental_factors": sorted(FUNDAMENTAL_FACTOR_NAMES),
        },
    }


def _fixed_universe(root_path: Path = root) -> dict[str, Any]:
    r630 = _load_module("research_r630_fixed_current_universe_evaluation")
    universe = r630.build_fixed_universe(root_path)
    expected_symbols = (
        "ba99e6335613fd81607f160c28ece5f496cbc77e076380548417e318e34e84b1"
    )
    if universe["summary"]["selected_count"] != 283:
        raise RuntimeError(
            f"fixed universe count changed: {universe['summary']['selected_count']}"
        )
    if universe["selected_symbols_sha256"] != expected_symbols:
        raise RuntimeError("fixed universe symbol hash changed")
    return universe


def _r630_materials(root_path: Path = root) -> dict[str, Any]:
    global _r630_materials_cache
    if _r630_materials_cache is not None:
        return _r630_materials_cache
    r630 = _load_module("research_r630_fixed_current_universe_evaluation")
    universe = _fixed_universe(root_path)
    panel, candidate_panel, coverage = r630.build_fixed_score_panel(
        root_path, universe["selected_symbols"]
    )
    _r630_materials_cache = {
        "universe": universe,
        "panel": panel,
        "candidate_panel": candidate_panel,
        "coverage": coverage,
    }
    return _r630_materials_cache


def _window_date_counts() -> dict[str, int]:
    paths = sorted(kline_root.glob("date=*/part.parquet"))
    if not paths:
        raise FileNotFoundError(kline_root)
    dates = (
        pl.scan_parquet([str(path) for path in paths], extra_columns="ignore")
        .select("date")
        .unique()
        .collect()["date"]
        .sort()
    )
    dropped = [item.date for item in NON_TRADING_DAY_PARTITIONS]
    dates = dates.filter(~dates.is_in(dropped))
    return {
        name: int(((dates >= begin) & (dates <= finish)).sum())
        for name, (begin, finish) in windows.items()
    }


def _method_code_binding() -> dict[str, Any]:
    global _method_binding_cache
    if _method_binding_cache is not None:
        return _method_binding_cache
    runner_functions = {}
    for name in (
        "_build_factor_panel",
        "_coverage",
        "_core_correlations",
        "_partial_daily_series",
        "_partial_window_stats",
        "_yearly_sign_stats",
        "_evaluate_factor",
        "_assign_fdr_and_tiers",
    ):
        function = globals()[name]
        runner_functions[name] = hashlib.sha256(
            inspect.getsource(function).encode("utf-8")
        ).hexdigest()
    imported_functions = {
        "signal_scan.calculate_rank_ic": hashlib.sha256(
            inspect.getsource(calculate_rank_ic).encode("utf-8")
        ).hexdigest(),
        "stats_v2.newey_west_t": hashlib.sha256(
            inspect.getsource(stats_v2.newey_west_t).encode("utf-8")
        ).hexdigest(),
        "stats_v2.normal_two_sided_p": hashlib.sha256(
            inspect.getsource(stats_v2.normal_two_sided_p).encode("utf-8")
        ).hexdigest(),
        "stats_v2.bh_fdr_qvalues": hashlib.sha256(
            inspect.getsource(stats_v2.bh_fdr_qvalues).encode("utf-8")
        ).hexdigest(),
    }
    payload = {
        "schema_version": 1,
        "runner_functions": runner_functions,
        "imported_functions": imported_functions,
    }
    payload["aggregate_sha256"] = canonical_sha256(payload)
    _method_binding_cache = payload
    return payload


def _input_hashes(root_path: Path = root) -> dict[str, str]:
    kline_digest, kline_parts = tree_hash(kline_root)
    ext_digest, ext_parts = tree_hash(ext_root)
    expected_kline = (
        "5416f9266930322deb344cd874ee3f81fe2169ff2614c3a65fa58d5500a9225b"
    )
    expected_ext = (
        "735a36af1588a5d3d190c63c6fc9cebbe44eaf31bf41ff45031226ebae17057f"
    )
    if kline_digest != expected_kline:
        raise RuntimeError(f"KLINE enriched tree changed: {kline_digest}")
    if ext_digest != expected_ext:
        raise RuntimeError(f"v3 ext tree changed: {ext_digest}")
    universe = _fixed_universe(root_path)
    selection = candidate_selection()
    core_bundle, core_hash = core_factor_bundle()
    method = _method_code_binding()
    hashes = {
        "kline_daily_enriched_full": kline_digest,
        "kline_daily_enriched_partitions": str(kline_parts),
        "ext_v3_timeseries_full": ext_digest,
        "ext_v3_timeseries_partitions": str(ext_parts),
        "fixed_universe_symbols": universe["selected_symbols_sha256"],
        "fixed_universe_coverage_table": universe["coverage_table_sha256"],
        "current_members": sha256(current_members_path),
        "library_manifest": sha256(manifest_path),
        "catalog_snapshot": sha256(_catalog_snapshot_path()),
        "candidate_selection": canonical_sha256(selection),
        "candidate_names": selection["candidate_names_sha256"],
        "core_factor_definitions": core_hash,
        "method_code": method["aggregate_sha256"],
    }
    for relative in runtime_files:
        key = "runtime." + relative.replace("/", ".")
        hashes[key] = sha256(root_path / relative)
    hashes["source.r578_result"] = sha256(r578_result_path)
    hashes["source.r606_v2_result"] = sha256(r606_v2_result_path)
    hashes["source.r630_result"] = sha256(r630_result_path)
    hashes["source.r580_la2_result"] = sha256(r580_la2_result_path)
    return hashes


# ---------------------------------------------------------------------------
# 面板构建
# ---------------------------------------------------------------------------
def _needed_indicator_columns() -> set[str]:
    deps: set[str] = set()
    for factor_id in candidate_selection()["candidate_ids"]:
        deps |= set(factor_dependencies({factor_id}))
    return deps & set(INDICATOR_COLUMNS)


def _extension_field_map() -> dict[str, str]:
    _ensure_runtime_registry()
    deps: set[str] = set()
    for factor_id in candidate_selection()["candidate_ids"]:
        deps |= set(factor_dependencies({factor_id}))
    core_fields = set(_core_factor_specs())
    mapping: dict[str, str] = {}
    for dependency in sorted(deps):
        if dependency.startswith("ext_alt_hs300_"):
            mapping[dependency] = dependency.removeprefix("ext_alt_hs300_")
    for field in sorted(core_fields):
        mapping[f"ext_alt_hs300_{field}"] = field
    return mapping


def _fundamental_factor_names() -> list[str]:
    deps: set[str] = set()
    for factor_id in candidate_selection()["candidate_ids"]:
        deps |= set(factor_dependencies({factor_id}))
    return sorted(deps & FUNDAMENTAL_FACTOR_NAMES)


def _build_factor_panel(
    root_path: Path = root,
    *,
    cutoff: date | None = None,
    include_core_score: bool = False,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    """构建固定 283 池的候选因子面板（可截断到 cutoff 供前缀不变性检查）。"""
    started = time.time()
    materials = _r630_materials(root_path)
    candidate_panel = materials["candidate_panel"]
    symbols = list(materials["universe"]["selected_symbols"])
    dropped = [item.date for item in NON_TRADING_DAY_PARTITIONS]

    prices = (
        candidate_panel.select(list(price_columns))
        .filter(~pl.col("date").is_in(dropped))
        .filter(pl.col("symbol").is_in(symbols))
    )
    if cutoff is not None:
        prices = prices.filter(pl.col("date") <= cutoff)
    prices = prices.sort(["symbol", "date"])
    duplicates = prices.group_by(["symbol", "date"]).len().filter(pl.col("len") > 1)
    if duplicates.height:
        raise RuntimeError(f"duplicate symbol/date rows in price panel: {duplicates.head(3)}")

    needed = _needed_indicator_columns()
    panel = compute_indicators(prices, needed=needed, assume_sorted=False)

    ext = load_existing_ext_factors(data_dir, _extension_field_map())
    if cutoff is not None:
        ext = ext.filter(pl.col("date") <= cutoff)
    panel = panel.join(ext, on=["symbol", "date"], how="left").sort(["symbol", "date"])

    fundamental_names = _fundamental_factor_names()
    if fundamental_names:
        snapshot = load_fundamental_snapshot(data_dir)
        if snapshot is None:
            raise RuntimeError("local financial snapshot unavailable")
        panel = attach_fundamental_factors(panel, snapshot, fundamental_names)

    panel = materialize_scoring_columns(panel, candidate_selection()["candidate_ids"])
    if panel.height != prices.height:
        raise RuntimeError("factor materialization changed row count")
    duplicates = panel.group_by(["symbol", "date"]).len().filter(pl.col("len") > 1)
    if duplicates.height:
        raise RuntimeError("duplicate symbol/date rows after factor materialization")

    missing_columns = [
        factor_id
        for factor_id in candidate_selection()["candidate_ids"]
        if factor_id not in panel.columns
    ]
    if missing_columns:
        raise RuntimeError(f"candidate factor columns missing: {missing_columns}")

    if include_core_score:
        core_panel = materials["panel"].select("symbol", "date", "core_score")
        if cutoff is not None:
            core_panel = core_panel.filter(pl.col("date") <= cutoff)
        panel = panel.join(core_panel, on=["symbol", "date"], how="left").sort(
            ["symbol", "date"]
        )

    panel = panel.with_columns(
        (
            pl.col("close").shift(-horizon).over("symbol") / pl.col("close") - 1.0
        ).alias("forward_return_5d")
    )
    panel = panel.sort(["symbol", "date"])

    full = panel.filter((pl.col("date") >= start) & (pl.col("date") <= end))
    widths = full.group_by("date").len()["len"]
    evidence = {
        "price_rows": int(prices.height),
        "panel_rows": int(panel.height),
        "full_rows": int(full.height),
        "full_dates": int(widths.len()) if widths.len() else 0,
        "full_symbols": int(full["symbol"].n_unique()) if full.height else 0,
        "full_min_cross_section": int(widths.min()) if widths.len() else 0,
        "full_median_cross_section": float(widths.median()) if widths.len() else 0.0,
        "full_max_cross_section": int(widths.max()) if widths.len() else 0,
        "cutoff": str(cutoff) if cutoff is not None else None,
        "dropped_non_trading_dates": [item.date.isoformat() for item in NON_TRADING_DAY_PARTITIONS],
        "indicator_columns_requested": sorted(needed),
        "fundamental_factors_requested": fundamental_names,
        "extension_fields_loaded": sorted(_extension_field_map().values()),
        "build_seconds": round(time.time() - started, 3),
    }
    return panel, evidence


# ---------------------------------------------------------------------------
# 评估
# ---------------------------------------------------------------------------
def _coverage(panel: pl.DataFrame, factor_id: str, begin: date, finish: date) -> dict[str, Any]:
    sub = panel.filter((pl.col("date") >= begin) & (pl.col("date") <= finish))
    valid = sub.filter(pl.col(factor_id).is_not_null() & pl.col(factor_id).is_finite())
    grouped = valid.group_by("date").agg(
        pl.len().alias("n"), pl.col(factor_id).n_unique().alias("n_unique")
    )
    dispersion = grouped.filter(
        (pl.col("n") >= minimum_cross_section) & (pl.col("n_unique") >= 2)
    )
    widths = grouped.filter(pl.col("n") >= minimum_cross_section)["n"]
    return {
        "rows": int(sub.height),
        "valid_factor_rows": int(valid.height),
        "factor_non_null_ratio": round(float(valid.height) / sub.height, 6)
        if sub.height
        else 0.0,
        "valid_dates": int(dispersion.height),
        "minimum_cross_section": int(widths.min()) if widths.len() else 0,
        "median_cross_section": round(float(widths.median()), 3) if widths.len() else 0.0,
        "maximum_cross_section": int(widths.max()) if widths.len() else 0,
        "constant_or_single_dates": int(grouped.height - dispersion.height),
        "first_valid_date": str(valid["date"].min()) if valid.height else None,
        "last_valid_date": str(valid["date"].max()) if valid.height else None,
    }


def _core_correlations(panel: pl.DataFrame, factor_id: str) -> dict[str, Any] | None:
    sub = panel.filter((pl.col("date") >= start) & (pl.col("date") <= train_end))
    rows: list[dict[str, Any]] = []
    for field, direction in _core_factor_specs().items():
        core_id = f"ext_alt_hs300_{field}"
        if core_id not in sub.columns:
            continue
        daily = (
            sub.select(["date", factor_id, core_id])
            .filter(
                pl.col(factor_id).is_not_null()
                & pl.col(factor_id).is_finite()
                & pl.col(core_id).is_not_null()
                & pl.col(core_id).is_finite()
            )
            .group_by("date")
            .agg(
                pl.len().alias("n"),
                pl.corr(
                    pl.col(factor_id).rank("average"),
                    pl.col(core_id).rank("average"),
                ).alias("corr"),
            )
            .filter(
                (pl.col("n") >= minimum_cross_section)
                & pl.col("corr").is_not_null()
                & pl.col("corr").is_finite()
            )
            .sort("date")
        )
        if daily.height == 0:
            continue
        values = daily["corr"].to_numpy()
        rows.append(
            {
                "factor_id": core_id,
                "field": field,
                "direction": direction,
                "mean_signed_corr": round(float(values.mean()), 6),
                "abs_mean_signed_corr": round(abs(float(values.mean())), 6),
                "mean_abs_daily_corr": round(float(np.abs(values).mean()), 6),
                "min_daily_corr": round(float(values.min()), 6),
                "max_daily_corr": round(float(values.max()), 6),
                "n_dates": int(values.size),
            }
        )
    if not rows:
        return None
    rows.sort(
        key=lambda row: (row["abs_mean_signed_corr"], row["n_dates"]),
        reverse=True,
    )
    return {
        "max_abs_mean_signed": rows[0]["abs_mean_signed_corr"],
        "top_factor": rows[0]["factor_id"],
        "top_mean_signed": rows[0]["mean_signed_corr"],
        "top_n_dates": rows[0]["n_dates"],
        "n_core_factors_compared": len(rows),
        "matrix": rows,
    }


def _partial_daily_series(panel: pl.DataFrame, factor_id: str) -> pl.DataFrame:
    """逐日双残差偏相关：候选 rank 与前瞻收益 rank 分别对 core_score rank 回归。"""
    working = (
        panel.select(["date", "symbol", factor_id, "core_score", "forward_return_5d"])
        .filter(
            pl.col(factor_id).is_not_null()
            & pl.col(factor_id).is_finite()
            & pl.col("core_score").is_not_null()
            & pl.col("core_score").is_finite()
            & pl.col("forward_return_5d").is_not_null()
            & pl.col("forward_return_5d").is_finite()
        )
        .with_columns(
            pl.col(factor_id).rank("average").over("date").alias("_x"),
            pl.col("core_score").rank("average").over("date").alias("_c"),
            pl.col("forward_return_5d").rank("average").over("date").alias("_y"),
        )
    )
    daily = (
        working.group_by("date")
        .agg(
            pl.len().alias("n"),
            pl.corr("_x", "_y").alias("r_xy"),
            pl.corr("_x", "_c").alias("r_xc"),
            pl.corr("_y", "_c").alias("r_yc"),
        )
        .sort("date")
    )
    denominator = (
        (1.0 - pl.col("r_xc") ** 2).clip(lower_bound=0.0)
        * (1.0 - pl.col("r_yc") ** 2).clip(lower_bound=0.0)
    ).sqrt()
    daily = daily.with_columns(
        ((pl.col("r_xy") - pl.col("r_xc") * pl.col("r_yc")) / denominator).alias(
            "partial"
        )
    )
    return daily.filter(
        (pl.col("n") >= minimum_cross_section)
        & pl.col("partial").is_not_null()
        & pl.col("partial").is_finite()
        & pl.col("partial").is_not_nan()
    ).sort("date")


def _partial_window_stats(
    series: pl.DataFrame, sign: int, begin: date, finish: date
) -> dict[str, Any] | None:
    period = series.filter((pl.col("date") >= begin) & (pl.col("date") <= finish))
    values = _finite(period["partial"].to_numpy())
    if values.size == 0:
        return None
    nw = stats_v2.newey_west_t(values, lag=nw_lag)
    mean_directional = float(values.mean()) * sign
    std = float(values.std()) if values.size > 1 else None
    p_two = stats_v2.normal_two_sided_p(nw[0]) if nw is not None else None
    if p_two is None:
        p_one = None
    else:
        directional_t = nw[0] * sign
        p_one = p_two / 2.0 if directional_t > 0 else 1.0 - p_two / 2.0
    return {
        "n_dates": int(values.size),
        "directional_mean": round(mean_directional, 6),
        "raw_mean": round(float(values.mean()), 6),
        "std": round(std, 6) if std is not None else None,
        "ir": round(mean_directional / std, 6) if std and std > 1e-12 else None,
        "win_rate": round(float(np.mean(values * sign > 0)), 6),
        "nw_t_directional": round(float(nw[0]) * sign, 6) if nw is not None else None,
        "p_two_sided": round(float(p_two), 8) if p_two is not None else None,
        "one_sided_p": round(float(p_one), 8) if p_one is not None else None,
        "average_cross_section": round(float(period["n"].mean()), 3)
        if period.height
        else None,
    }


def _yearly_sign_stats(series: pl.DataFrame, sign: int) -> dict[str, Any]:
    period = series.filter(
        (pl.col("date") >= start) & (pl.col("date") <= end)
    ).sort("date")
    yearly = (
        period.with_columns(pl.col("date").dt.year().alias("year"))
        .group_by("year")
        .agg(
            (pl.col("partial").mean() * sign).alias("directional_mean"),
            pl.len().alias("n_dates"),
        )
        .sort("year")
    )
    rows: list[dict[str, Any]] = []
    for row in yearly.iter_rows(named=True):
        value = float(row["directional_mean"])
        rows.append(
            {
                "year": int(row["year"]),
                "n_dates": int(row["n_dates"]),
                "directional_mean": round(value, 6),
                "sign": "+" if value > 0 else ("-" if value < 0 else "0"),
            }
        )
    counted = [row for row in rows if row["n_dates"] >= 20]
    positive = sum(1 for row in counted if row["directional_mean"] > 0)
    return {
        "years": rows,
        "years_counted": len(counted),
        "positive_years": positive,
        "sign_consistency": round(positive / len(counted), 6) if counted else None,
        "min_dates_per_year": 20,
    }


def _raw_ic_yearly(raw_ic: pl.DataFrame, sign: int) -> dict[str, Any]:
    period = raw_ic.filter(
        (pl.col("date") >= start) & (pl.col("date") <= end)
    ).sort("date")
    yearly = (
        period.with_columns(pl.col("date").dt.year().alias("year"))
        .group_by("year")
        .agg((pl.col("ic").mean() * sign).alias("directional_mean"), pl.len().alias("n_dates"))
        .sort("year")
    )
    return {
        str(int(row["year"])): {
            "n_dates": int(row["n_dates"]),
            "directional_mean": round(float(row["directional_mean"]), 6),
        }
        for row in yearly.iter_rows(named=True)
    }


def _evaluate_factor(
    panel: pl.DataFrame, factor_id: str, spec: dict[str, Any]
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "factor_id": factor_id,
        "label": spec["label"],
        "group": spec["group"],
        "kind": spec["kind"],
        "data_class": spec["data_class"],
        "cross_section_type": spec["cross_section_type"],
        "declared_direction": spec["declared_direction"],
        "pit_status": spec["pit_status"],
        "future_data_status": spec["future_data_status"],
        "scale_free": spec["scale_free"],
        "warmup_bars": spec["warmup_bars"],
        "definition_fingerprint": spec["definition_fingerprint"],
        "formula_text": spec["formula_text"],
        "dependencies": spec["dependencies"],
        "components": spec["components"],
        "registered": spec["registered"],
        "library_research": next(
            (
                item.get("research") or {}
                for item in _load_manifest()["records"]
                if item["factor_id"] == factor_id
            ),
            {},
        ),
        "tier": "not_computable",
        "tier_reasons": [],
        "orientation_sign": None,
        "orientation_source": None,
        "coverage": {
            name: _coverage(panel, factor_id, begin, finish)
            for name, (begin, finish) in windows.items()
        },
        "core_correlation": None,
        "incremental_ic": None,
        "q_value": None,
        "gate_checks": {},
    }
    reasons: list[str] = []
    full_coverage = row["coverage"]["full"]
    if full_coverage["factor_non_null_ratio"] < minimum_coverage:
        reasons.append(
            f"coverage_below_{minimum_coverage}:{full_coverage['factor_non_null_ratio']}"
        )
    if full_coverage["valid_dates"] < minimum_valid_dates:
        reasons.append(
            f"valid_dates_below_{minimum_valid_dates}:{full_coverage['valid_dates']}"
        )
    if full_coverage["minimum_cross_section"] < minimum_cross_section:
        reasons.append(
            f"minimum_cross_section_below_{minimum_cross_section}:"
            f"{full_coverage['minimum_cross_section']}"
        )

    try:
        core_corr = _core_correlations(panel, factor_id)
    except Exception as exc:  # noqa: BLE001
        core_corr = None
        reasons.append(f"core_correlation_error:{type(exc).__name__}:{exc}")
    row["core_correlation"] = core_corr
    if (
        core_corr is not None
        and core_corr["top_n_dates"] < minimum_core_corr_dates
    ):
        reasons.append(
            f"core_correlation_dates_insufficient:{core_corr['top_n_dates']}"
        )

    raw_ic = calculate_rank_ic(
        panel.select(["date", "symbol", "forward_return_5d", factor_id]),
        factor_id,
        "forward_return_5d",
        minimum=minimum_cross_section,
    )
    train_raw = raw_ic.filter(
        (pl.col("date") >= start) & (pl.col("date") <= train_end)
    )
    if raw_ic.is_empty() or train_raw.is_empty():
        reasons.append("no_raw_rank_ic")
        row["tier_reasons"] = reasons
        return row

    declared = spec["declared_direction"]
    if declared in {"high", "low"}:
        sign = 1 if declared == "high" else -1
        orientation_source = f"declared_{declared}"
    else:
        raw_train_mean = float(train_raw["ic"].mean())
        sign = 1 if raw_train_mean >= 0 else -1
        orientation_source = "train_sign"
    row["orientation_sign"] = sign
    row["orientation_source"] = orientation_source
    row["raw_ic_yearly"] = _raw_ic_yearly(raw_ic, sign)

    try:
        series = _partial_daily_series(panel, factor_id)
    except Exception as exc:  # noqa: BLE001
        series = pl.DataFrame(schema={"date": pl.Date, "n": pl.Int64, "partial": pl.Float64})
        reasons.append(f"partial_ic_error:{type(exc).__name__}:{exc}")
    if series.height == 0:
        reasons.append("no_incremental_partial_ic")
        row["tier_reasons"] = reasons
        return row

    stats = {
        name: _partial_window_stats(series, sign, begin, finish)
        for name, (begin, finish) in windows.items()
    }
    train_stats = stats["train"]
    if train_stats is None or train_stats["n_dates"] < minimum_train_partial_dates:
        reasons.append(
            "train_partial_dates_insufficient:"
            f"{train_stats['n_dates'] if train_stats else 0}"
        )
    row["incremental_ic"] = {
        "method": "daily_double_residual_partial_rank_correlation",
        "method_detail": (
            "per date: rank(candidate) and rank(forward_return_5d) are each "
            "regressed on rank(core_score) with intercept; Pearson correlation "
            "of the two residual series; equivalently the partial-correlation "
            "formula using the three pairwise rank correlations"
        ),
        "windows": stats,
        "yearly": _yearly_sign_stats(series, sign),
        "full_window_dates": int(series.filter((pl.col("date") >= start) & (pl.col("date") <= end)).height),
    }

    if reasons:
        row["tier_reasons"] = reasons
        return row

    row["tier"] = "pending"
    row["tier_reasons"] = []
    row["gate_checks"] = {
        "coverage_ge_0_75": full_coverage["factor_non_null_ratio"] >= minimum_coverage,
        "valid_dates_ge_500": full_coverage["valid_dates"] >= minimum_valid_dates,
        "minimum_cross_section_ge_30": full_coverage["minimum_cross_section"]
        >= minimum_cross_section,
        "core_correlation_max_lt_0_60": core_corr is not None
        and core_corr["max_abs_mean_signed"] < max_core_rank_corr,
        "train_one_sided_p_le_0_05": train_stats["one_sided_p"] is not None
        and train_stats["one_sided_p"] <= train_one_sided_p_max,
        "validation_directional_mean_gt_0": (
            stats["validation"] is not None
            and stats["validation"]["directional_mean"] > 0
        ),
    }
    return row


def _assign_fdr_and_tiers(rows: dict[str, dict[str, Any]]) -> None:
    computable_ids = sorted(
        factor_id
        for factor_id, row in rows.items()
        if row.get("incremental_ic") is not None
        and row["incremental_ic"]["windows"].get("train") is not None
    )
    p_values = [
        rows[factor_id]["incremental_ic"]["windows"]["train"]["one_sided_p"]
        for factor_id in computable_ids
    ]
    q_values = stats_v2.bh_fdr_qvalues(p_values)
    for factor_id, q_value in zip(computable_ids, q_values, strict=True):
        rows[factor_id]["q_value"] = round(float(q_value), 8) if q_value is not None else None

    for factor_id in computable_ids:
        row = rows[factor_id]
        if row["tier"] != "pending":
            continue
        checks = row["gate_checks"]
        max_corr = (
            row["core_correlation"]["max_abs_mean_signed"]
            if row["core_correlation"] is not None
            else None
        )
        q_value = row.get("q_value")
        checks["bh_q_le_0_20"] = q_value is not None and q_value <= max_fdr_q
        if max_corr is None:
            row["tier"] = "not_computable"
            row["tier_reasons"] = ["core_correlation_unavailable"]
        elif max_corr >= max_core_rank_corr:
            row["tier"] = "redundant"
            row["tier_reasons"] = [
                f"max_core_abs_corr {max_corr:.6f} >= {max_core_rank_corr:.2f} "
                f"({row['core_correlation']['top_factor']})"
            ]
        elif (
            checks.get("train_one_sided_p_le_0_05")
            and checks.get("bh_q_le_0_20")
            and checks.get("validation_directional_mean_gt_0")
        ):
            row["tier"] = "orthogonal_incremental"
            row["tier_reasons"] = [
                "max_core_abs_corr < 0.60; train one-sided p <= 0.05; "
                "BH q <= 0.20; validation directional incremental IC > 0"
            ]
        else:
            missing = [key for key, value in checks.items() if value is False]
            row["tier"] = "weak"
            row["tier_reasons"] = ["incremental gates failed: " + ", ".join(missing)]


def _lookahead_audit(full_panel: pl.DataFrame) -> dict[str, Any]:
    static_rows: dict[str, Any] = {}
    static_all = True
    from app.factors.dsl import compile_formula

    for factor_id, spec in candidate_specs().items():
        if spec["registered_kind"] == "custom":
            compiled = compile_formula(spec["formula_text"])
            windows_ok = all(bars >= 0 for _name, bars in compiled.input_windows)
            passed = bool(compiled.ok) and windows_ok
            static_rows[factor_id] = {
                "pass": passed,
                "compiled": bool(compiled.ok),
                "input_windows": [list(item) for item in compiled.input_windows],
                "errors": [error.to_dict() for error in compiled.errors],
            }
        else:
            static_rows[factor_id] = {
                "pass": True,
                "kind": spec["registered_kind"],
                "rule": "non_custom factor; empirical prefix invariance applies",
            }
        static_all = static_all and bool(static_rows[factor_id]["pass"])

    cutoffs = (date(2024, 6, 28), date(2025, 10, 13))
    prefix_rows: dict[str, Any] = {}
    prefix_all = True
    for factor_id in candidate_specs():
        prefix_rows[factor_id] = {"pass": True, "cutoffs": []}
    for cutoff in cutoffs:
        truncated, _evidence = _build_factor_panel(cutoff=cutoff)
        full_slice = full_panel.filter(pl.col("date") == cutoff).select(
            ["symbol", *candidate_specs().keys()]
        ).sort("symbol")
        truncated_slice = truncated.filter(pl.col("date") == cutoff).select(
            ["symbol", *candidate_specs().keys()]
        ).sort("symbol")
        joined = full_slice.join(truncated_slice, on="symbol", how="full", suffix="_trunc")
        for factor_id in candidate_specs():
            left = pl.col(factor_id)
            right = pl.col(f"{factor_id}_trunc")
            both_null = left.is_null() & right.is_null()
            both_close = (
                left.is_not_null()
                & right.is_not_null()
                & left.is_close(right, rel_tol=1e-10, abs_tol=1e-10)
            )
            mismatches = joined.filter(~(both_null | both_close)).height
            null_mismatches = joined.filter(left.is_null() != right.is_null()).height
            passed = mismatches == 0 and null_mismatches == 0
            prefix_rows[factor_id]["cutoffs"].append(
                {
                    "date": cutoff.isoformat(),
                    "mismatches": int(mismatches),
                    "null_mismatches": int(null_mismatches),
                }
            )
            prefix_rows[factor_id]["pass"] = (
                prefix_rows[factor_id]["pass"] and passed
            )
            prefix_all = prefix_all and passed

    try:
        payload = json.loads(r580_la2_result_path.read_text(encoding="utf-8"))
        static_scan = payload.get("metrics", {}).get("static_scan", {})
        offenders = [
            row.get("first_calc_line")
            for row in static_scan.get("offenders", [])
            if isinstance(row, dict)
        ]
        ext_dependencies: set[str] = set()
        for factor_id in candidate_specs():
            for dependency in factor_dependencies({factor_id}):
                if dependency.startswith("ext_alt_hs300_"):
                    ext_dependencies.add(dependency.removeprefix("ext_alt_hs300_"))
        known_defect = "m1_m2_scissors_chg_1m"
        upstream = {
            "source_result": r580_la2_result_path.relative_to(root).as_posix(),
            "source_result_sha256": sha256(r580_la2_result_path),
            "static_scan_statement_offenders": len(offenders),
            "known_forward_field": known_defect,
            "factor_ext_dependencies": sorted(ext_dependencies),
            "factor_depends_on_known_forward_field": known_defect in ext_dependencies,
            "pass": known_defect not in ext_dependencies,
            "statement": (
                "R580-LA2 对 109 个扩展字段的前视审计只发现 "
                "m1_m2_scissors_chg_1m 一个前向差分缺陷；R634A 的扩展依赖不包含该字段。"
            ),
        }
    except Exception as exc:  # noqa: BLE001
        upstream = {
            "source_result": r580_la2_result_path.relative_to(root).as_posix(),
            "source_result_sha256": sha256(r580_la2_result_path)
            if r580_la2_result_path.is_file()
            else None,
            "pass": False,
            "statement": f"unable to read R580-LA2 result: {type(exc).__name__}: {exc}",
        }
    return {
        "static": {"all_pass": static_all, "factors": static_rows},
        "prefix_invariance": {
            "cutoffs": [cutoff.isoformat() for cutoff in cutoffs],
            "all_pass": prefix_all,
            "factors": prefix_rows,
        },
        "upstream_extension": upstream,
        "all_pass": static_all and prefix_all and bool(upstream.get("pass")),
    }


def _tier_lists(rows: dict[str, dict[str, Any]]) -> dict[str, list[str]]:
    tiers = {
        "orthogonal_incremental": [],
        "redundant": [],
        "weak": [],
        "not_computable": [],
    }
    for factor_id in sorted(rows):
        tier = rows[factor_id]["tier"]
        if tier not in tiers:
            raise RuntimeError(f"unknown tier: {tier}")
        tiers[tier].append(factor_id)
    return tiers


def _build_payload(
    panel: pl.DataFrame,
    panel_evidence: dict[str, Any],
    universe: dict[str, Any],
    started: float,
) -> dict[str, Any]:
    specs = candidate_specs()
    rows: dict[str, dict[str, Any]] = {}
    for factor_id in candidate_selection()["candidate_ids"]:
        try:
            rows[factor_id] = _evaluate_factor(panel, factor_id, specs[factor_id])
        except Exception as exc:  # noqa: BLE001
            rows[factor_id] = {
                "factor_id": factor_id,
                "label": specs[factor_id]["label"],
                "group": specs[factor_id]["group"],
                "kind": specs[factor_id]["kind"],
                "data_class": specs[factor_id]["data_class"],
                "cross_section_type": specs[factor_id]["cross_section_type"],
                "declared_direction": specs[factor_id]["declared_direction"],
                "pit_status": specs[factor_id]["pit_status"],
                "future_data_status": specs[factor_id]["future_data_status"],
                "scale_free": specs[factor_id]["scale_free"],
                "warmup_bars": specs[factor_id]["warmup_bars"],
                "definition_fingerprint": specs[factor_id]["definition_fingerprint"],
                "formula_text": specs[factor_id]["formula_text"],
                "dependencies": specs[factor_id]["dependencies"],
                "components": specs[factor_id]["components"],
                "registered": specs[factor_id]["registered"],
                "library_research": {},
                "tier": "not_computable",
                "tier_reasons": [f"evaluation_error:{type(exc).__name__}:{exc}"],
                "orientation_sign": None,
                "orientation_source": None,
                "coverage": {},
                "core_correlation": None,
                "incremental_ic": None,
                "q_value": None,
                "gate_checks": {},
            }
    _assign_fdr_and_tiers(rows)
    tiers = _tier_lists(rows)
    not_computable = {
        factor_id: rows[factor_id]["tier_reasons"]
        for factor_id in tiers["not_computable"]
    }
    bh_pass = [
        factor_id
        for factor_id in sorted(rows)
        if rows[factor_id].get("q_value") is not None
        and rows[factor_id]["q_value"] <= max_fdr_q
        and rows[factor_id].get("incremental_ic")
        and rows[factor_id]["incremental_ic"]["windows"].get("train")
        and rows[factor_id]["incremental_ic"]["windows"]["train"]["one_sided_p"]
        is not None
        and rows[factor_id]["incremental_ic"]["windows"]["train"]["one_sided_p"]
        <= train_one_sided_p_max
    ]
    ranking = [
        {
            "factor_id": factor_id,
            "max_abs_mean_signed": rows[factor_id]["core_correlation"][
                "max_abs_mean_signed"
            ],
            "top_factor": rows[factor_id]["core_correlation"]["top_factor"],
            "top_mean_signed": rows[factor_id]["core_correlation"]["top_mean_signed"],
        }
        for factor_id in sorted(rows)
        if rows[factor_id].get("core_correlation") is not None
    ]
    ranking.sort(key=lambda item: item["max_abs_mean_signed"], reverse=True)

    receipt = build_standard_validation_receipt(
        {
            "required": False,
            "status": "not_applicable",
            "reason": "Statistical factor screen produces no portfolio path",
        },
        {
            "required": False,
            "status": "not_applicable",
            "reason": "Factor definitions, directions and windows are frozen before evaluation",
        },
        artifacts=[],
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"standard validation receipt invalid: {checked['errors']}")

    lookahead = _lookahead_audit(panel)
    selection = candidate_selection()
    known_limits = [
        "本报告是 statistical_screen，只做横截面 rank IC、偏相关与相关性统计，不是组合收益、回撤、执行或策略准入结论。",
        "股票池为 2026-12-07 当前 300 成分中按 2022-01-05..2024-12-31 KLINE 覆盖 >=95% 选的 283 只固定池；universe_policy=fixed_current_constituents，survivorship_bias=acknowledged，historical_pit_claim=false。",
        "增量控制变量仅是 R578 13 核心因子的等权 core_score；没有控制规模、行业、beta、估值等完整风险模型，不能把 residual IC 解释为因果 alpha。",
        "候选集按预注册规则从 118 个 research_evidence 因子中剔除核心/已确认增量/市场级后，按 ic_q_value 升序取前 60；超出 cap 的 23 个合格因子未在本轮评估。",
        "market_level 因子在同一交易日横截面为常数，无法产生横截面 rank IC，按 R575 既有口径不进入候选池（23 个已冻结列出）。",
        "BH-FDR 只在可计算候选的 train 单侧 NW(20) p 上进行；无法计算的候选不进入检验族。",
        "年化符号一致性只作为诊断字段，不是四档分级的门槛。",
        "2022 和 2026 为不完整自然年；recent 段只作诊断，不参与定向或分级。",
        "log_amount 若进入 orthogonal_incremental，其 scale_free=false，R635 必须考虑规模/行业中性化与可交易性。",
        "扩展字段为项目本地 v3 快照，历史值可能经过供应商回填；本报告只验证本地数据树哈希，不声称供应商 vintage。",
    ]
    negative_knowledge = []
    if not tiers["orthogonal_incremental"]:
        negative_knowledge.append(
            "在冻结门槛下没有任何候选因子同时满足 max|core corr|<0.60、train 单侧 p<=0.05、BH q<=0.20 和 validation 同号。"
        )
    else:
        negative_knowledge.append(
            "通过四档门槛的因子仅为统计候选，不等于组合增量或可交易 alpha："
            + ", ".join(tiers["orthogonal_incremental"])
        )
    if "log_amount" in tiers["orthogonal_incremental"]:
        library_row = next(
            item for item in _load_manifest()["records"] if item["factor_id"] == "log_amount"
        )
        research = library_row.get("research") or {}
        negative_knowledge.append(
            "log_amount 的 library 记录为 incremental_ic="
            f"{research.get('incremental_ic')!r}、incremental_q="
            f"{research.get('incremental_q')!r}、incremental_status="
            f"{research.get('incremental_status')!r}；该旧口径未按 direction=none 的 "
            "train sign 定向。本报告按冻结协议定向为 sign=-1，方向调整后增量偏相关为正。"
        )
    if tiers["redundant"]:
        negative_knowledge.append(
            "冗余（max|core corr|>=0.60）：" + ", ".join(tiers["redundant"])
        )
    if not_computable:
        negative_knowledge.append(
            "不可计算因子及原因："
            + "; ".join(f"{factor_id}={'; '.join(reasons)}" for factor_id, reasons in sorted(not_computable.items()))
        )
    negative_knowledge.append(
        "23 个 market_level research_evidence 因子被结构性排除："
        + ", ".join(selection["deferred_market_level"])
    )
    negative_knowledge.append(
        "超 cap 未评估的 23 个合格因子："
        + ", ".join(selection["eligible_not_selected"])
    )

    conclusion = (
        "admitted_for_research"
        if tiers["orthogonal_incremental"]
        else "rejected"
    )
    payload: dict[str, Any] = {
        "schema_version": 1,
        "research_id": research_id,
        "research_type": RESEARCH_TYPE,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "conclusion": conclusion,
        "inputs": {
            "kline_tree_sha256": tree_hash(kline_root)[0],
            "kline_tree_partitions": tree_hash(kline_root)[1],
            "ext_v3_tree_sha256": tree_hash(ext_root)[0],
            "ext_v3_tree_partitions": tree_hash(ext_root)[1],
            "window_date_counts": _window_date_counts(),
            "universe": {
                "policy": universe["universe_policy"],
                "historical_pit_claim": universe["historical_pit_claim"],
                "survivorship_bias": universe["survivorship_bias"],
                "summary": universe["summary"],
                "selected_symbols_sha256": universe["selected_symbols_sha256"],
                "coverage_table_sha256": universe["coverage_table_sha256"],
                "exclusion_table_sha256": universe["exclusion_table_sha256"],
                "current_members": universe["current_members"],
            },
            "candidate_selection": selection,
            "core_factor_bundle": core_factor_bundle()[0],
            "core_factor_definitions_sha256": core_factor_bundle()[1],
            "method_code_binding": _method_code_binding(),
            "dropped_non_trading_partitions": [
                item.date.isoformat() for item in NON_TRADING_DAY_PARTITIONS
            ],
            "full_market_snapshot_dates": [
                item.date.isoformat() for item in FULL_MARKET_SNAPSHOT_PARTITIONS
            ],
            "catalog_snapshot_id": _load_manifest()["catalog_snapshot_id"],
            "panel_evidence": panel_evidence,
        },
        "statistical_method": {
            "rank_ic": "daily cross-sectional Spearman rank IC vs 5-day forward close-to-close return",
            "partial_ic": (
                "daily double-residual partial rank correlation controlling for "
                "R578 13-factor equal-weight core_score rank"
            ),
            "newey_west_lag": nw_lag,
            "minimum_cross_section": minimum_cross_section,
            "windows": {
                name: {"start": begin.isoformat(), "end": finish.isoformat()}
                for name, (begin, finish) in windows.items()
            },
            "orientation": "declared direction; direction=none uses train raw rank IC sign only",
            "core_correlation": (
                "daily cross-sectional Spearman correlation of raw factor ranks; "
                "mean signed over train dates with >=30 symbols; gate uses "
                "max over 13 core factors of abs(mean signed correlation)"
            ),
            "bh_fdr": (
                "Benjamini-Hochberg across all computable candidates on train "
                "direction-adjusted one-sided Newey-West(20) p"
            ),
            "yearly_sign": (
                "direction-adjusted yearly mean incremental partial IC; diagnostic only"
            ),
        },
        "gates": {
            "minimum_coverage": minimum_coverage,
            "minimum_valid_dates": minimum_valid_dates,
            "minimum_daily_cross_section": minimum_cross_section,
            "minimum_core_correlation_dates": minimum_core_corr_dates,
            "minimum_train_partial_dates": minimum_train_partial_dates,
            "train_one_sided_p_max": train_one_sided_p_max,
            "max_fdr_q": max_fdr_q,
            "max_core_rank_correlation": max_core_rank_corr,
            "validation_same_sign_positive": True,
            "candidate_cap": candidate_cap,
        },
        "tier_rules": {
            "orthogonal_incremental": (
                "max|mean core rank corr|<0.60 AND train one-sided p<=0.05 "
                "AND BH q<=0.20 AND validation directional incremental IC>0"
            ),
            "redundant": "max|mean core rank corr|>=0.60",
            "weak": "computable but train significance/BH q/validation sign gate fails",
            "not_computable": (
                "missing definition/inputs/materialization, coverage<0.75, "
                "valid_dates<500, minimum cross-section<30, or insufficient "
                "core/incremental dates; reason recorded"
            ),
        },
        "tiers": tiers,
        "tier_counts": {key: len(value) for key, value in tiers.items()},
        "orthogonal_incremental": tiers["orthogonal_incremental"],
        "bh_fdr": {
            "threshold_q": max_fdr_q,
            "family": sorted(
                factor_id
                for factor_id, row in rows.items()
                if row.get("incremental_ic") is not None
                and row["incremental_ic"]["windows"].get("train") is not None
            ),
            "family_size": sum(
                1
                for row in rows.values()
                if row.get("incremental_ic") is not None
                and row["incremental_ic"]["windows"].get("train") is not None
            ),
            "pass": bh_pass,
        },
        "factors": rows,
        "not_computable": not_computable,
        "max_core_correlation_ranking": ranking,
        "lookahead_audit": lookahead,
        "known_limits": known_limits,
        "negative_knowledge": negative_knowledge,
        "metrics_summary": {
            "candidate_count": len(rows),
            "computable_count": len(rows) - len(tiers["not_computable"]),
            "not_computable_count": len(tiers["not_computable"]),
            "orthogonal_incremental_count": len(tiers["orthogonal_incremental"]),
            "redundant_count": len(tiers["redundant"]),
            "weak_count": len(tiers["weak"]),
            "bh_fdr_pass_count": len(bh_pass),
            "lookahead_all_pass": lookahead["all_pass"],
            "elapsed_seconds": round(time.time() - started, 3),
        },
        "standard_validation": receipt,
        "output_policy": _strict_output_policy(),
    }
    return payload


# ---------------------------------------------------------------------------
# preregistration / preflight
# ---------------------------------------------------------------------------
def scientific_design() -> dict[str, Any]:
    universe = _fixed_universe(root)
    selection = candidate_selection()
    specs = candidate_specs()
    core_bundle, core_hash = core_factor_bundle()
    method = _method_code_binding()
    availability = _dependency_availability()
    return {
        "question": (
            "在固定当前 283 只 HS300 成分池上，library_manifest 中已有研究证据、"
            "但从未进入 13 核心组合的候选因子，是否在控制 R578 13 核心等权 "
            "core_score 后仍有可复现的增量横截面 rank IC，且与全部核心因子不过度相关？"
        ),
        "hypothesis": (
            "只有少数候选能同时满足与 13 核心 max|rank corr|<0.60、train 增量偏相关"
            "显著并通过 BH q<=0.20、validation 同号；通过者仅进入 R635 的组合扩展"
            "研究，不构成任何收益或生产结论。"
        ),
        "candidate_selection": selection,
        "candidates": selection["candidate_ids"],
        "candidate_specs": specs,
        "deferred_market_level": selection["deferred_market_level"],
        "core_factor_bundle": core_bundle,
        "core_factor_definitions_sha256": core_hash,
        "method_code_binding": method,
        "windows": {
            name: {"start": begin.isoformat(), "end": finish.isoformat()}
            for name, (begin, finish) in windows.items()
        },
        "window_date_counts": _window_date_counts(),
        "statistical_method": {
            "rank_ic": "daily cross-sectional Spearman rank IC vs 5-day forward return",
            "partial_ic": (
                "per date, rank(candidate) and rank(forward_return_5d) are each "
                "regressed on rank(core_score) with intercept; Pearson correlation "
                "of residuals; equivalent partial-correlation formula"
            ),
            "newey_west_lag": nw_lag,
            "minimum_cross_section": minimum_cross_section,
            "orientation": "declared direction; direction=none uses train raw rank IC sign",
            "core_correlation": (
                "train-window daily cross-sectional Spearman correlation of raw "
                "factor ranks; gate is max over 13 core factors of "
                "abs(mean signed daily correlation)"
            ),
            "bh_fdr": (
                "Benjamini-Hochberg over all computable candidates on train "
                "direction-adjusted one-sided Newey-West(20) p; q<=0.20"
            ),
            "yearly_sign": "2022..2026 direction-adjusted yearly mean incremental partial IC",
        },
        "gates": {
            "minimum_coverage": minimum_coverage,
            "minimum_valid_dates": minimum_valid_dates,
            "minimum_daily_cross_section": minimum_cross_section,
            "minimum_core_correlation_dates": minimum_core_corr_dates,
            "minimum_train_partial_dates": minimum_train_partial_dates,
            "train_one_sided_p_max": train_one_sided_p_max,
            "max_fdr_q": max_fdr_q,
            "max_core_rank_correlation": max_core_rank_corr,
            "validation_same_sign_positive": True,
            "candidate_cap": candidate_cap,
        },
        "tier_rules": {
            "orthogonal_incremental": (
                "max|mean core rank corr|<0.60 AND train one-sided p<=0.05 "
                "AND BH q<=0.20 AND validation directional incremental IC>0"
            ),
            "redundant": "max|mean core rank corr|>=0.60",
            "weak": "computable but significance/BH/validation sign gate fails",
            "not_computable": "data missing or insufficient; reason recorded",
        },
        "data_integrity": {
            "kline_tree_sha256": tree_hash(kline_root)[0],
            "kline_tree_partitions": tree_hash(kline_root)[1],
            "ext_v3_tree_sha256": tree_hash(ext_root)[0],
            "ext_v3_tree_partitions": tree_hash(ext_root)[1],
            "dropped_non_trading_partitions": [
                item.date.isoformat() for item in NON_TRADING_DAY_PARTITIONS
            ],
            "full_market_snapshot_dates": [
                item.date.isoformat() for item in FULL_MARKET_SNAPSHOT_PARTITIONS
            ],
            "full_market_snapshot_handling": (
                "retained as real trading days; fixed-universe symbol filter "
                "normalises each full-market snapshot to the 283-symbol cross-section"
            ),
        },
        "lookahead_policy": {
            "static_rule": (
                "custom DSL only backward windows; virtual/base factors use "
                "project scoring expressions; prefix invariance verifies values"
            ),
            "empirical_rule": (
                "rebuild with data only through 2024-06-28 and 2025-10-13; require "
                "identical candidate values at those cutoffs"
            ),
            "upstream_extension_evidence": (
                "R580-LA2 found only m1_m2_scissors_chg_1m as a forward-difference "
                "defect among 109 v3 fields; it is not a dependency of R634A candidates"
            ),
            "r580_la2_result": r580_la2_result_path.relative_to(root).as_posix(),
            "r580_la2_result_sha256": sha256(r580_la2_result_path),
        },
        "survivorship_disclosure": {
            "universe_policy": "fixed_current_constituents",
            "historical_pit_claim": False,
            "survivorship_bias": "acknowledged",
            "fixed_universe_summary": universe["summary"],
            "fixed_universe_selected_symbols_sha256": universe["selected_symbols_sha256"],
            "current_members_path": current_members_path.relative_to(root).as_posix(),
            "current_members_sha256": sha256(current_members_path),
        },
        "standard_validation": {
            "schema_version": 1,
            "suite_version": "v1",
            "gbm": {
                "required": False,
                "status": "not_applicable",
                "reason": "Statistical factor screen produces no portfolio path",
            },
            "parameter_mc": {
                "required": False,
                "status": "not_applicable",
                "reason": "Factor definitions, directions and windows are frozen before evaluation",
            },
        },
        "execution": {
            "matching": "signal_close_to_t5_close_return",
            "cost_multiplier": 2,
            "cost_stress_multiplier": None,
            "cost_warning_multiplier": None,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "output_policy": _strict_output_policy(),
        "dependency_availability": availability,
    }


def freeze_preregistration(root_path: Path = root) -> Path:
    if prereg_path.exists() or prereg_path.with_name(prereg_path.name + ".sha256").exists():
        raise FileExistsError(f"R634A preregistration already exists: {prereg_path}")
    design = scientific_design()
    payload = {
        "schema_version": 1,
        "research_id": research_id,
        "research_type": RESEARCH_TYPE,
        "question": design["question"],
        "hypothesis": design["hypothesis"],
        "study_scope": "research_only",
        "runner": runner,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "data_source": (
            "project_local_data:kline_daily_enriched_sha256_"
            "5416f9266930322deb344cd874ee3f81fe2169ff2614c3a65fa58d5500a9225b"
            "+ext_v3_sha256_"
            "735a36af1588a5d3d190c63c6fc9cebbe44eaf31bf41ff45031226ebae17057f"
            "+fixed_current_constituents_283"
        ),
        "input_hashes": _input_hashes(root_path),
        "parameters": design,
        "sample": {
            **design["windows"],
            "window_date_counts": design["window_date_counts"],
            "universe_policy": "fixed_current_constituents",
            "historical_pit_claim": False,
            "survivorship_bias": "acknowledged",
        },
        "execution": design["execution"],
        "gates": design["gates"],
        "falsification_checks": [
            "candidate_list_frozen_before_incremental_ic_evaluation",
            "orientations_from_declared_direction_or_train_sign_only",
            "validation_and_recent_never_used_for_orientation",
            "recent_is_diagnostic_only",
            "bh_family_is_all_computable_candidates",
            "non_trading_day_partition_dropped_before_labels",
            "full_market_snapshots_universe_normalised_by_fixed_symbol_filter",
            "market_level_factors_deferred_because_no_cross_sectional_variation",
            "lookahead_prefix_invariance_checked_on_two_cutoffs",
            "no_portfolio_return_claim",
            "no_active_version_or_orders",
        ],
        "output_policy": _strict_output_policy(),
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode(
        "utf-8"
    )
    _write_immutable(prereg_path, raw)
    return prereg_path


def _verify_binding(root_path: Path = root) -> str:
    prereg_hash = verify_sidecar(prereg_path)
    prereg = json.loads(prereg_path.read_text(encoding="utf-8"))
    if prereg["runner_sha256"] != sha256(Path(__file__).resolve()):
        raise RuntimeError("R634A runner hash no longer matches preregistration")
    expected = _input_hashes(root_path)
    for name, value in expected.items():
        if prereg["input_hashes"].get(name) != value:
            raise RuntimeError(f"R634A input changed: {name}")
    selection = candidate_selection()
    if prereg["parameters"]["candidate_selection"] != selection:
        raise RuntimeError("R634A candidate selection changed")
    if prereg["parameters"]["candidate_specs"] != candidate_specs():
        raise RuntimeError("R634A candidate specs changed")
    if prereg["parameters"]["core_factor_bundle"] != core_factor_bundle()[0]:
        raise RuntimeError("R634A core factor bundle changed")
    if prereg["parameters"]["core_factor_definitions_sha256"] != core_factor_bundle()[1]:
        raise RuntimeError("R634A core factor definition hash changed")
    if prereg["parameters"]["method_code_binding"] != _method_code_binding():
        raise RuntimeError("R634A method code binding changed")
    return prereg_hash


def preflight(root_path: Path = root) -> dict[str, Any]:
    prereg_hash = _verify_binding(root_path)
    prereg = json.loads(prereg_path.read_text(encoding="utf-8"))
    universe = _fixed_universe(root_path)
    availability = _dependency_availability()
    _ensure_runtime_registry()
    selection = candidate_selection()
    specs = candidate_specs()
    registered = [factor_id for factor_id in selection["candidate_ids"] if get_factor(factor_id)]
    return {
        "research_id": research_id,
        "research_type": RESEARCH_TYPE,
        "preregistration_sha256": prereg_hash,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "preregistration_bound": True,
        "input_hashes": prereg["input_hashes"],
        "window_date_counts": _window_date_counts(),
        "universe": {
            "selected_count": universe["summary"]["selected_count"],
            "selected_min_coverage": universe["summary"]["selected_min_coverage"],
            "selected_median_coverage": universe["summary"]["selected_median_coverage"],
            "selected_symbols_sha256": universe["selected_symbols_sha256"],
        },
        "candidate_selection_summary": {
            "research_evidence_count": selection["research_evidence_count"],
            "base_pool_count": selection["base_pool_count_after_core_and_incremental"],
            "deferred_market_level_count": selection["deferred_market_level_count"],
            "eligible_count": selection["eligible_count_after_market_filter"],
            "selected_count": selection["selected_count"],
            "candidate_names_sha256": selection["candidate_names_sha256"],
        },
        "factor_registration": {
            "registered_count": len(registered),
            "missing": sorted(set(selection["candidate_ids"]) - set(registered)),
        },
        "candidate_specs": specs,
        "core_factor_definitions_sha256": prereg["parameters"][
            "core_factor_definitions_sha256"
        ],
        "method_code_sha256": prereg["parameters"]["method_code_binding"][
            "aggregate_sha256"
        ],
        "dependency_availability": availability,
        "design": prereg["parameters"],
    }


# ---------------------------------------------------------------------------
# 发布与报告
# ---------------------------------------------------------------------------
def _source_result_hashes() -> list[str]:
    return [
        sha256(r578_result_path),
        sha256(r606_v2_result_path),
        sha256(r630_result_path),
        sha256(r580_la2_result_path),
        sha256(manifest_path),
    ]


def publish_result(payload: dict[str, Any]) -> dict[str, Any]:
    prereg_hash = verify_sidecar(prereg_path)
    prereg = json.loads(prereg_path.read_text(encoding="utf-8"))
    result = ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": research_id,
            "research_type": RESEARCH_TYPE,
            "runner": runner,
            "runner_sha256": prereg["runner_sha256"],
            "preregistration_sha256": prereg_hash,
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "conclusion": payload["conclusion"],
            "gate_results": {
                "orthogonal_incremental": payload["tiers"]["orthogonal_incremental"],
                "redundant": payload["tiers"]["redundant"],
                "weak": payload["tiers"]["weak"],
                "not_computable": payload["tiers"]["not_computable"],
                "bh_fdr_pass": payload["bh_fdr"]["pass"],
                "selection_uses_recent": False,
                "orientation_uses_validation": False,
                "market_level_deferred_count": len(
                    payload["inputs"]["candidate_selection"]["deferred_market_level"]
                ),
                "lookahead_all_pass": payload["lookahead_audit"]["all_pass"],
            },
            "metrics": payload,
            "source_result_hashes": _source_result_hashes(),
            "formal_evidence": None,
            "known_limits": payload["known_limits"],
            "negative_knowledge": payload["negative_knowledge"],
            "output_policy": payload["output_policy"],
        }
    )
    markdown = render_markdown(payload)
    last_error: Exception | None = None
    for attempt in range(1, 11):
        try:
            return publish_research_artifacts(
                data_dir,
                preregistration_path=prereg_path,
                result=result,
                markdown=markdown,
                operation="r634a_core_orthogonality_screen_published",
            ).__dict__
        except FileLockUnavailableError as exc:
            last_error = exc
            if attempt == 10:
                raise
            pause = random.uniform(5.0, 30.0)
            print(
                f"R634A publication lock busy (attempt {attempt}/10); retrying in {pause:.1f}s",
                file=sys.stderr,
            )
            time.sleep(pause)
    raise RuntimeError(f"R634A publication failed: {last_error}")


def _write_attempt(error: BaseException) -> Path:
    candidate = attempt_path
    index = 1
    while candidate.exists():
        index += 1
        candidate = research_dir / f"r634a_attempt{index}_failure.json"
    payload = {
        "schema_version": 1,
        "research_id": research_id,
        "attempt": index,
        "status": "failed_before_result_publication",
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "failed_stage": "runtime_or_publication",
        "failure": f"{type(error).__name__}: {error}",
        "traceback": traceback.format_exc(),
        "attempted_preregistration": RESEARCH_PREREGISTRATION,
        "attempted_preregistration_sha256": verify_sidecar(prereg_path)
        if prereg_path.exists()
        else None,
        "attempted_runner_sha256": sha256(Path(__file__).resolve()),
        "impact": {"result_published": False},
        "output_policy": _strict_output_policy(),
    }
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode(
        "utf-8"
    )
    _write_immutable(candidate, raw)
    return candidate


def _fmt(value: Any, digits: int = 4) -> str:
    if value is None:
        return "-"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def _yearly_display(row: dict[str, Any]) -> str:
    incremental = row.get("incremental_ic") or {}
    yearly = incremental.get("yearly") or {}
    years = {item["year"]: item["sign"] for item in yearly.get("years", [])}
    return "/".join(years.get(year, "-") for year in range(2022, 2027))


def render_markdown(payload: dict[str, Any]) -> str:
    selection = payload["inputs"]["candidate_selection"]
    lines: list[str] = [
        "# R634A — 13 核心因子正交性与增量价值审计",
        "",
        "> `research_type=statistical_screen`。本报告只做候选因子与 R578 13 核心因子的",
        "> 横截面 rank 相关、控制核心 score 后的增量偏相关、年度符号与 BH-FDR 统计；",
        "> 不构成组合收益、回撤、交易或生产结论。`active_version=null`。",
        "",
        "## 1. 结论总览",
        "",
        f"- 结论：`{payload['conclusion']}`",
        f"- 候选集：research_evidence {selection['research_evidence_count']} 个 → 剔除核心/已确认增量后 "
        f"{selection['base_pool_count_after_core_and_incremental']} 个 → 剔除 market_level "
        f"{selection['deferred_market_level_count']} 个 → 合格 {selection['eligible_count_after_market_filter']} 个 → "
        f"按 q 升序取前 {selection['selected_count']} 个。",
        f"- `orthogonal_incremental`：{len(payload['tiers']['orthogonal_incremental'])} 个"
        + (
            "（" + ", ".join(f"`{item}`" for item in payload["tiers"]["orthogonal_incremental"]) + "）"
            if payload["tiers"]["orthogonal_incremental"]
            else "（无）"
        ),
        f"- `redundant`：{len(payload['tiers']['redundant'])} 个",
        f"- `weak`：{len(payload['tiers']['weak'])} 个",
        f"- `not_computable`：{len(payload['tiers']['not_computable'])} 个",
        f"- BH-FDR 通过（train 单侧 p<=0.05 且 q<=0.20）：{len(payload['bh_fdr']['pass'])} 个"
        + (
            "（" + ", ".join(f"`{item}`" for item in payload["bh_fdr"]["pass"]) + "）"
            if payload["bh_fdr"]["pass"]
            else "（无）"
        ),
        "",
        "> `orthogonal_incremental` 仅表示值得进入 R635 的组合扩展研究，不是策略、交易或生产准入。",
        "",
        "## 2. 候选集冻结规则",
        "",
        "- 来源：`library_manifest_2026-12-03_v2.json`，258 个因子；`library_state=research_evidence` 118 个。",
        f"- 剔除 13 核心：其中在 research_evidence 中的 {len(selection['core_in_research_evidence'])} 个已剔除；"
        f"不在 research_evidence 中的核心 {len(selection['core_not_in_research_evidence'])} 个自然不在池内。",
        f"- 剔除已确认增量（incremental_status=statistical_pass）：{selection['confirmed_incremental_count']} 个，"
        f"其中非核心 {len(selection['confirmed_incremental_non_core'])} 个（{', '.join(selection['confirmed_incremental_non_core']) or '无'}）。",
        f"- 剔除 market_level：{selection['deferred_market_level_count']} 个（同一交易日横截面为常数，无法产生横截面 rank IC；"
        "按 R575 既有口径推迟到宏观状态研究）。",
        f"- 合格 {selection['eligible_count_after_market_filter']} 个，按 `research.ic_q_value` 升序（null 视为 +inf，"
        f"同值按 factor_id 升序）取前 {selection['selected_count']} 个。",
        f"- 候选名单 SHA-256：`{selection['candidate_names_sha256']}`。",
        "",
        "## 3. 数据与可复现绑定",
        "",
        f"- KLINE enriched 完整树：`{payload['inputs']['kline_tree_sha256']}`（{payload['inputs']['kline_tree_partitions']} 个分区）",
        f"- v3 ext 完整树：`{payload['inputs']['ext_v3_tree_sha256']}`（{payload['inputs']['ext_v3_tree_partitions']} 个分区）",
        f"- 固定当前成分池：{payload['inputs']['universe']['summary']['selected_count']} 只；symbol hash "
        f"`{payload['inputs']['universe']['selected_symbols_sha256']}`",
        f"- 池构造：`{payload['inputs']['universe']['policy']}`；historical_pit_claim="
        f"{payload['inputs']['universe']['historical_pit_claim']}；survivorship_bias="
        f"{payload['inputs']['universe']['survivorship_bias']}",
        f"- 核心 13 因子定义指纹：`{payload['inputs']['core_factor_definitions_sha256']}`",
        f"- 计算方法代码指纹：`{payload['inputs']['method_code_binding']['aggregate_sha256']}`",
        f"- catalog snapshot：`{payload['inputs']['catalog_snapshot_id']}`",
        f"- 非交易日残留分区（丢弃）：{', '.join(payload['inputs']['dropped_non_trading_partitions']) or '无'}",
        f"- 全市场快照（保留并按固定池归一）：{', '.join(payload['inputs']['full_market_snapshot_dates']) or '无'}",
        "",
        "| 窗口 | 开始 | 结束 | 交易日数 |",
        "| --- | --- | --- | ---: |",
    ]
    for name, info in payload["statistical_method"]["windows"].items():
        lines.append(
            f"| {name} | {info['start']} | {info['end']} | "
            f"{payload['inputs']['window_date_counts'][name]} |"
        )
    lines += [
        "",
        "## 4. 统计方法",
        "",
        "- 每因子每日横截面 Spearman rank IC（因子原始值排名 vs 5 日前瞻 close-to-close 收益排名），横截面至少 30 只。",
        "- 增量 IC：每日把候选因子 rank 与 5 日前瞻收益 rank 分别对 R578 13 核心等权 `core_score` 的 rank 做带截距 OLS，"
        "取两个残差序列的 Pearson 相关（等价于偏相关公式）；方向调整后做 Newey-West HAC t，lag=20。",
        "- 核心相关：train 窗逐日计算候选与 13 个核心因子的横截面 Spearman 相关，按核心因子取平均 signed corr，"
        "门槛使用 max over 13 of |mean signed corr|。",
        "- 年度符号：2022–2026 各自然年方向调整后的增量偏相关均值符号；仅诊断，不参与分级。",
        "- BH-FDR：对全部可计算候选的 train 方向调整单侧 NW(20) p 做 Benjamini-Hochberg，q<=0.20。",
        "",
        "## 5. 四档处置总表",
        "",
        "| 因子 | 处置 | max abs corr (核心) | 增量 IC train | 增量 IC validation | q | 年度符号 22/23/24/25/26 | 说明 |",
        "| --- | --- | ---: | ---: | ---: | ---: | --- | --- |",
    ]
    for factor_id in selection["candidate_ids"]:
        row = payload["factors"][factor_id]
        tier = row["tier"]
        if tier == "not_computable":
            corr_display = "-"
            train_display = "-"
            val_display = "-"
            q_display = "-"
            yearly_display = "-"
            reason = "; ".join(row.get("tier_reasons", []))
        else:
            corr = row.get("core_correlation") or {}
            corr_display = (
                f"{_fmt(corr.get('max_abs_mean_signed'))} ({corr.get('top_factor')})"
                if corr
                else "-"
            )
            incremental = row.get("incremental_ic") or {}
            stats = incremental.get("windows") or {}
            train = stats.get("train") or {}
            validation = stats.get("validation") or {}
            train_display = _fmt(train.get("directional_mean"))
            val_display = _fmt(validation.get("directional_mean"))
            q_display = _fmt(row.get("q_value"))
            yearly_display = _yearly_display(row)
            reason = "; ".join(row.get("tier_reasons", []))[:160]
        lines.append(
            f"| `{factor_id}` | {tier} | {corr_display} | {train_display} | "
            f"{val_display} | {q_display} | {yearly_display} | {reason} |"
        )
    lines += [
        "",
        "## 6. orthogonal_incremental 名单（R635 输入）",
        "",
    ]
    if payload["tiers"]["orthogonal_incremental"]:
        for factor_id in payload["tiers"]["orthogonal_incremental"]:
            row = payload["factors"][factor_id]
            corr = row["core_correlation"]
            stats = row["incremental_ic"]["windows"]
            yearly = row["incremental_ic"]["yearly"]
            lines += [
                f"### `{factor_id}` — {row['label']}",
                "",
                f"- 定义：{row['formula_text']}",
                f"- 方向：`{row['declared_direction']}`；定向：{row['orientation_source']}（sign={row['orientation_sign']}）",
                f"- 最大核心相关：{corr['max_abs_mean_signed']}（`{corr['top_factor']}`，mean signed={corr['top_mean_signed']}）",
                f"- 增量 IC train：{stats['train']['directional_mean']}（NW t={stats['train']['nw_t_directional']}，"
                f"单侧 p={stats['train']['one_sided_p']}，n={stats['train']['n_dates']}）",
                f"- 增量 IC validation：{stats['validation']['directional_mean']}（n={stats['validation']['n_dates']}）",
                f"- BH q：{row['q_value']}",
                f"- 年度符号：{_yearly_display(row)}（{yearly['positive_years']}/{yearly['years_counted']} 年为正）",
                f"- scale_free={row['scale_free']}，pit_status={row['pit_status']}，future_data_status={row['future_data_status']}",
                "",
            ]
    else:
        lines.append("- 无。")
        lines.append("")
    lines += [
        "## 7. 冗余与不可计算清单",
        "",
        "### 7.1 redundant（max|core corr|>=0.60）",
        "",
    ]
    if payload["tiers"]["redundant"]:
        for factor_id in payload["tiers"]["redundant"]:
            row = payload["factors"][factor_id]
            corr = row["core_correlation"]
            lines.append(
                f"- `{factor_id}`：max|corr|={corr['max_abs_mean_signed']}，对应 `{corr['top_factor']}`"
            )
    else:
        lines.append("- 无。")
    lines += ["", "### 7.2 not_computable", ""]
    if payload["tiers"]["not_computable"]:
        for factor_id in payload["tiers"]["not_computable"]:
            lines.append(
                f"- `{factor_id}`：{'; '.join(payload['not_computable'][factor_id])}"
            )
    else:
        lines.append("- 无。")
    lines += [
        "",
        "## 8. 前视与数据完整性",
        "",
        f"- 静态检查：{'PASS' if payload['lookahead_audit']['static']['all_pass'] else 'FAIL'}",
        f"- Prefix invariance（2024-06-28 / 2025-10-13）：{'PASS' if payload['lookahead_audit']['prefix_invariance']['all_pass'] else 'FAIL'}",
        f"- 扩展字段上游审计：{'PASS' if payload['lookahead_audit']['upstream_extension']['pass'] else 'FAIL'}；"
        f"{payload['lookahead_audit']['upstream_extension']['statement']}",
        "",
        "## 9. 限制、负知识与未尽事项",
        "",
    ]
    lines.extend(f"- {item}" for item in payload["negative_knowledge"])
    lines.append("")
    lines.extend(f"- {item}" for item in payload["known_limits"])
    lines += [
        "",
        "## 10. 输出政策",
        "",
        "- `active_version=null`；不生成订单、纸面目标或生产配置。",
        "- 本文件与 result JSON、preregistration 均进入 ResearchLedger；组合验证属于 R635。",
    ]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------
def run_study(root_path: Path = root) -> dict[str, Any]:
    _verify_binding(root_path)
    _ensure_runtime_registry()
    materials = _r630_materials(root_path)
    universe = materials["universe"]
    if universe["summary"]["selected_count"] != 283:
        raise RuntimeError(
            f"fixed universe changed: {universe['summary']['selected_count']} != 283"
        )
    started = time.time()
    panel, panel_evidence = _build_factor_panel(
        root_path, cutoff=end, include_core_score=True
    )
    payload = _build_payload(panel, panel_evidence, universe, started)
    payload["preregistration_sha256"] = verify_sidecar(prereg_path)
    payload["runner_sha256"] = sha256(Path(__file__).resolve())
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    if args.freeze_preregistration:
        path = freeze_preregistration(root)
        print(
            json.dumps(
                {
                    "preregistration": path.relative_to(root).as_posix(),
                    "preregistration_sha256": verify_sidecar(path),
                    "runner_sha256": sha256(Path(__file__).resolve()),
                    "input_hashes": _input_hashes(root),
                },
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
        )
        return 0
    if args.preflight:
        result = preflight(root)
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True, default=str))
        return 0
    if result_path.exists() or markdown_path.exists():
        raise FileExistsError("R634A result already exists; refusing overwrite")
    try:
        payload = run_study(root)
        published = publish_result(payload)
    except BaseException as exc:  # fail closed and retain evidence
        if not result_path.exists() and not markdown_path.exists():
            attempt = _write_attempt(exc)
            print(f"R634A failed; attempt record written to {attempt}", file=sys.stderr)
        raise
    print(
        json.dumps(
            {
                "research_id": research_id,
                "conclusion": payload["conclusion"],
                "tier_counts": payload["tier_counts"],
                "orthogonal_incremental": payload["orthogonal_incremental"],
                "bh_fdr_pass": payload["bh_fdr"]["pass"],
                "preregistration_sha256": payload["preregistration_sha256"],
                "runner_sha256": payload["runner_sha256"],
                "result_sha256": published.get("result_sha256"),
                "markdown_sha256": published.get("markdown_sha256"),
                "ledger_record_id": published.get("ledger_record_id"),
                "lookahead_all_pass": payload["lookahead_audit"]["all_pass"],
            },
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
