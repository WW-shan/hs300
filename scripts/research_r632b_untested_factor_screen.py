#!/usr/bin/env python3
"""R632B: 33 个从未评估因子的统计筛查（statistical_screen）。

研究范围
--------
因子库快照 ``library_manifest_2026-12-03_v2.json`` 共 258 个因子；逐字扫描
``data/factor_research/research/r*`` 的 JSON/Markdown（排除资产台账、一致性
审计、合同审计与台账证据）后，下列 33 个因子从未在任何已发布研究中出现：

    5 个 uf_ 财务/行业自定义因子 + 19 个 cf_/uf_ 价格与财务复合因子等。

本 runner 对每个因子给出 5 日前瞻 rank IC、分窗统计、年度符号一致性、与
R578 13 个核心因子的最大 rank 相关、覆盖率与 BH-FDR 校正。它只做统计筛查，
不产生组合收益、回撤、交易或 active version 结论；组合验证属于 R633。

数据口径
--------
* KLINE 使用 ``data/kline_daily_enriched`` 完整树（SHA-256 由 prereg 绑定），
  丢弃 2026-10-15 非交易日残留分区；2026-10-16/19/20/21/22 五个全市场快照
  通过固定当前成分 symbol 过滤自然归一为 283 只横截面，不删除真实交易日。
* 扩展数据使用 ``data/ext_data/alt_hs300_v3_2026_12_02/timeseries`` 完整树。
* 股票池直接 import 并复用 ``research_r630_fixed_current_universe_evaluation``
  的 ``build_fixed_universe``：2026-12-07 当前 300 成分中，2022-01-05 至
  2024-12-31（725 个交易日）KLINE 覆盖 >=95% 的 283 只。
  universe_policy=fixed_current_constituents，survivorship_bias=acknowledged，
  historical_pit_claim=false。
* 窗口照抄任务约定：train 2022-05-05..2024-12-31、validation
  2025-01-01..2025-10-13、recent 2025-10-14..2026-11-05、full
  2022-05-05..2026-11-05。数据从 2019-01-01 载入以覆盖最长 240 日预热。

统计口径
--------
* 每因子每日 Spearman rank IC（因子原始排名 vs 5 日前瞻收益），横截面至少
  30 只；Newey-West HAC t 统计量滞后 20 个交易日。
* 方向：catalog 声明 high/low 的方向直接固定；direction=none 的复合因子只用
  train 窗口 IC 符号定向，validation/recent 不参与定向。
* 年度符号一致性：full 窗口内各自然年方向调整后 IC 均值 >0 的年份占比。
* 核心相关：与 R578 ``FACTOR_DIRECTIONS`` 的 13 个核心因子逐日横截面 rank
  相关的均值绝对值（逐日至少 30 只，full 窗口）。
* BH-FDR：对全部可计算受检因子在 train 窗口的方向调整单侧 NW(20) p 值做
  Benjamini-Hochberg 校正，q<=0.20。
* 前视检查：DSL 只允许向后窗口；另用 2024-06-28 与 2025-10-13 两个截点做
  prefix invariance（只保留截点及以前数据重算，比较截点因子值）。
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import random
import statistics
import sys
import time
import traceback
from datetime import date, datetime
from pathlib import Path
from typing import Any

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
from app.factor_research.parameter_mc import stats_for_period  # noqa: E402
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
    "data/factor_research/research/r632b_untested_factor_screen_preregistration.json"
)

research_id = "R632B"
runner = "scripts/research_r632b_untested_factor_screen.py"
data_dir = root / "data"
research_dir = data_dir / "factor_research" / "research"
prereg_path = root / RESEARCH_PREREGISTRATION
result_path = research_dir / "r632b_untested_factor_screen_result.json"
markdown_path = research_dir / "r632b_untested_factor_screen_result.md"
attempt_path = research_dir / "r632b_attempt1_failure.json"

manifest_path = data_dir / "factor_research" / "catalog" / "library_manifest_2026-12-03_v2.json"
kline_root = data_dir / "kline_daily_enriched"
kline_raw_root = data_dir / "kline_daily"
ext_root = data_dir / "ext_data" / "alt_hs300_v3_2026_12_02" / "timeseries"
current_members_path = data_dir / "hs300" / "current_members.json"

r578_runner_path = root / "scripts" / "research_r578_macro_gated_portfolio.py"
r606_runner_path = root / "scripts" / "research_r606_factor_transform_screen.py"
r630_runner_path = root / "scripts" / "research_r630_fixed_current_universe_evaluation.py"
r578_result_path = research_dir / "r578_macro_gated_portfolio_result.json"
r630_result_path = research_dir / "r630_fixed_current_universe_evaluation_result.json"
r580_la2_result_path = research_dir / "r580_lookahead_audit_ext_fields_2026-12-04_v2_result.json"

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
minimum_yearly_years = 4
minimum_yearly_sign_consistency = 0.75
max_fdr_q = 0.20
max_core_rank_corr = 0.85
weak_train_one_sided_p = 0.20
significance_train_one_sided_p = 0.05

catalog_factors: tuple[str, ...] = (
    "uf_cash_quality",
    "uf_core_earnings_quality",
    "uf_ep_roe_pb",
    "uf_quality_value_defensive",
    "uf_solvency_buffer",
    "uf_industry_relative_strength_change_5d",
    "cf_fundamental_growth_quality",
    "cf_fundamental_safety_cash",
    "cf_industry_cash_quality",
    "cf_industry_fund_reduction",
    "cf_industry_lowrisk_quality",
    "cf_liquidity_structure",
    "cf_medium_term_trend",
    "cf_price_position",
    "cf_reversal_sentiment",
    "cf_short_term_risk_reversal",
    "cf_tail_risk_low",
    "cf_trend_confirmation",
    "cf_volume_price_structure",
    "cf_weak_reversal_blend",
    "uf_close_position_reversal",
    "uf_factor_agreement",
    "uf_intraday_reversal",
    "uf_intraday_risk_share",
    "uf_low_amount",
    "uf_low_amount_20",
    "uf_low_turnover",
    "uf_low_vol",
    "uf_low_vol_60",
    "uf_merton_dd",
    "uf_rev_10d",
    "uf_rev_5d",
    "uf_small_mv",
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
)

runtime_files: tuple[str, ...] = (
    "backend/app/factors/dsl.py",
    "backend/app/factors/py_expr.py",
    "backend/app/factors/store.py",
    "backend/app/factors/materialize_cache.py",
    "backend/app/factors/registry.py",
    "backend/app/strategy/scoring.py",
    "backend/app/backtest/fundamentals.py",
    "backend/app/indicators/pipeline.py",
    "backend/app/factor_research/signal_scan.py",
    "backend/app/factor_research/parameter_mc.py",
    "backend/app/factor_research/incremental.py",
    "backend/app/factor_research/extended_parameter_data.py",
    "backend/app/backtest/stats_v2.py",
    "backend/app/data_quality/kline_partitions.py",
    "scripts/research_r578_macro_gated_portfolio.py",
    "scripts/research_r606_factor_transform_screen.py",
    "scripts/research_r630_fixed_current_universe_evaluation.py",
)

_runtime_registry_ready = False
_definition_bundle_cache: tuple[dict[str, Any], str] | None = None
_candidate_specs_cache: dict[str, dict[str, Any]] | None = None
_dependency_availability_cache: dict[str, Any] | None = None
_core_factor_specs_cache: dict[str, str] | None = None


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
    """ResearchOutputPolicy 只接受四个字段；research_only 由 study_scope 表达。"""
    return {
        "active_version": None,
        "orders_generated": False,
        "paper_target_generated": False,
        "production_enabled": False,
    }


def _ensure_runtime_registry() -> None:
    """在本进程内只加载一次扩展与自定义因子注册表。"""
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


# ---------------------------------------------------------------------------
# 输入绑定：名单、定义、固定池与运行时代码
# ---------------------------------------------------------------------------
def _untested_scan() -> dict[str, Any]:
    """复核 33 个因子在 R632B 之前的研究文件中从未出现。"""
    exclusions = ("asset_ledger", "conformance", "contract_audit", "ledger_evidence")
    files = [
        path
        for path in sorted(research_dir.glob("r*"))
        if path.suffix in {".json", ".md"}
        and not any(token in path.name for token in exclusions)
        and not path.name.startswith("r632")
    ]
    texts = {path.name: path.read_text(encoding="utf-8", errors="ignore") for path in files}
    mentions: dict[str, list[str]] = {}
    for factor_id in catalog_factors:
        hits = [name for name, text in texts.items() if factor_id in text]
        if hits:
            mentions[factor_id] = hits
    return {
        "files_scanned": len(files),
        "candidate_count": len(catalog_factors),
        "candidates_with_pre_r632_mentions": mentions,
        "all_unmentioned_before_r632": not mentions,
        "excluded_name_tokens": list(exclusions),
        "excluded_r632_prefix": "r632_",
    }


def _load_manifest() -> dict[str, Any]:
    return json.loads(manifest_path.read_text(encoding="utf-8"))


def _catalog_snapshot_path() -> Path:
    manifest = _load_manifest()
    snapshot_id = str(manifest["catalog_snapshot_id"]).removeprefix("sha256:")
    return data_dir / "factor_research" / "catalog" / "snapshots" / f"{snapshot_id}.json"


def factor_definition_bundle() -> tuple[dict[str, Any], str]:
    """把 33 个因子定义、catalog 指纹与自定义文件哈希绑定为一个确定性对象。"""
    global _definition_bundle_cache
    if _definition_bundle_cache is not None:
        return _definition_bundle_cache
    manifest = _load_manifest()
    snapshot_path = _catalog_snapshot_path()
    snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
    manifest_records = {row["factor_id"]: row for row in manifest["records"]}
    snapshot_records = {row["factor_id"]: row for row in snapshot["factors"]}
    rows: list[dict[str, Any]] = []
    for factor_id in catalog_factors:
        if factor_id not in manifest_records or factor_id not in snapshot_records:
            raise RuntimeError(f"factor missing from catalog manifest/snapshot: {factor_id}")
        manifest_row = manifest_records[factor_id]
        snapshot_row = snapshot_records[factor_id]
        if (
            manifest_row["definition_fingerprint"]
            != snapshot_row["definition_fingerprint"]
        ):
            raise RuntimeError(f"definition fingerprint mismatch: {factor_id}")
        custom_relative = f"data/user_data/custom_factors/{factor_id}.json"
        custom_path = root / custom_relative
        if not custom_path.is_file():
            raise RuntimeError(f"custom factor definition missing: {custom_relative}")
        custom_hash = sha256(custom_path)
        source = snapshot_row.get("source") or {}
        expected_hash = str(source.get("file_sha256") or "").removeprefix("sha256:")
        if not expected_hash or custom_hash != expected_hash:
            raise RuntimeError(f"custom factor definition changed: {factor_id}")
        definition = json.loads(custom_path.read_text(encoding="utf-8"))
        rows.append(
            {
                "factor_id": factor_id,
                "factor_version": int(snapshot_row.get("factor_version") or definition.get("version") or 1),
                "label": snapshot_row["label"],
                "group": snapshot_row["group"],
                "kind": snapshot_row["kind"],
                "direction": snapshot_row["direction"],
                "pit_status": snapshot_row["pit_status"],
                "future_data_status": snapshot_row["future_data_status"],
                "warmup_bars": int(snapshot_row.get("warmup_bars") or 1),
                "definition_fingerprint": snapshot_row["definition_fingerprint"],
                "custom_file": custom_relative,
                "custom_file_sha256": custom_hash,
                "formula_text": snapshot_row.get("formula_text") or definition.get("formula") or "",
                "components": snapshot_row.get("components") or [],
                "members": definition.get("members"),
                "dependencies": sorted(snapshot_row.get("dependencies") or []),
            }
        )
    bundle = {
        "schema_version": 1,
        "manifest_path": manifest_path.relative_to(root).as_posix(),
        "manifest_sha256": sha256(manifest_path),
        "catalog_snapshot_path": snapshot_path.relative_to(root).as_posix(),
        "catalog_snapshot_sha256": sha256(snapshot_path),
        "catalog_snapshot_id": manifest["catalog_snapshot_id"],
        "factors": rows,
    }
    _definition_bundle_cache = (bundle, canonical_sha256(bundle))
    return _definition_bundle_cache


def _core_factor_specs() -> dict[str, str]:
    """R578 的 13 个核心因子：field -> 经济方向（high/low）。

    R578 的 FACTOR_DIRECTIONS 中有 12 个字面 ext_alt_hs300_* 键，剩余一个键在
    当前源码快照中被渲染为不透明字面量；它由 R606 冻结的 13 因子字段列表的
    集合补集唯一解析为 idio_vol_60d_low（R578 自身 13 键、R606 13 字段，其余
    12 个完全一致）。
    """
    global _core_factor_specs_cache
    if _core_factor_specs_cache is not None:
        return _core_factor_specs_cache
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
            opaque.append((factor_id, direction))
    r606_fields = set(r606.R578_FACTORS)
    missing = sorted(r606_fields - set(resolved))
    if len(opaque) != len(missing):
        raise RuntimeError("cannot resolve R578 FACTOR_DIRECTIONS against R606 fields")
    for (_opaque_id, direction), field in zip(opaque, missing, strict=True):
        resolved[field] = direction
    if set(resolved) != r606_fields:
        raise RuntimeError("R578 core factor set does not match R606 R578_FACTORS")
    _core_factor_specs_cache = dict(sorted(resolved.items()))
    return _core_factor_specs_cache


def _fixed_universe(root_path: Path = root) -> dict[str, Any]:
    r630 = _load_module("research_r630_fixed_current_universe_evaluation")
    return r630.build_fixed_universe(root_path)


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


def _input_hashes(root_path: Path = root) -> dict[str, str]:
    kline_digest, kline_parts = tree_hash(kline_root)
    ext_digest, ext_parts = tree_hash(ext_root)
    universe = _fixed_universe(root_path)
    _bundle, definitions_hash = factor_definition_bundle()
    hashes = {
        "kline_tree": kline_digest,
        "kline_tree_partitions": str(kline_parts),
        "ext_v3_tree": ext_digest,
        "ext_v3_tree_partitions": str(ext_parts),
        "fixed_universe_symbols": universe["selected_symbols_sha256"],
        "fixed_universe_coverage_table": universe["coverage_table_sha256"],
        "current_members": sha256(current_members_path),
        "library_manifest": sha256(manifest_path),
        "catalog_snapshot": sha256(_catalog_snapshot_path()),
        "factor_definitions": definitions_hash,
    }
    for relative in runtime_files:
        key = "runtime." + relative.replace("/", ".")
        hashes[key] = sha256(root / relative)
    hashes["source.r578_result"] = sha256(r578_result_path)
    hashes["source.r630_result"] = sha256(r630_result_path)
    hashes["source.r580_la2_result"] = sha256(r580_la2_result_path)
    return hashes


# ---------------------------------------------------------------------------
# 设计（冻结在 preregistration 中）
# ---------------------------------------------------------------------------
def _dependency_availability() -> dict[str, Any]:
    """检查每个因子的叶子依赖是否都可由 KLINE/指标/扩展/财务四类输入提供。"""
    global _dependency_availability_cache
    if _dependency_availability_cache is not None:
        return _dependency_availability_cache
    _ensure_runtime_registry()
    ext_config = json.loads((ext_root.parent / "config.json").read_text(encoding="utf-8"))
    ext_columns = {
        f"ext_alt_hs300_{field['name']}"
        for field in ext_config.get("fields", [])
        if field.get("dtype") in {"int", "float"}
    }
    allowed = (
        set(price_columns)
        | set(INDICATOR_COLUMNS)
        | ext_columns
        | set(FUNDAMENTAL_FACTOR_NAMES)
    )
    missing: dict[str, list[str]] = {}
    for factor_id in catalog_factors:
        spec = get_factor(factor_id)
        if spec is None:
            missing[factor_id] = ["<unregistered>"]
            continue
        gaps = sorted(set(factor_dependencies({factor_id})) - allowed)
        if gaps:
            missing[factor_id] = gaps
    _dependency_availability_cache = {
        "all_resolvable": not missing,
        "missing_by_factor": missing,
        "allowed_input_classes": {
            "price_base": sorted(set(price_columns)),
            "indicator_columns": sorted(INDICATOR_COLUMNS),
            "extension_columns_used_family": "ext_alt_hs300_v3_2026_12_02",
            "fundamental_factors": sorted(FUNDAMENTAL_FACTOR_NAMES),
        },
    }
    return _dependency_availability_cache


def candidate_specs() -> dict[str, dict[str, Any]]:
    global _candidate_specs_cache
    if _candidate_specs_cache is not None:
        return _candidate_specs_cache
    bundle, _hash = factor_definition_bundle()
    manifest = _load_manifest()
    manifest_records = {row["factor_id"]: row for row in manifest["records"]}
    availability = _dependency_availability()
    specs: dict[str, dict[str, Any]] = {}
    for row in bundle["factors"]:
        factor_id = row["factor_id"]
        spec = get_factor(factor_id)
        if spec is None:
            raise RuntimeError(f"R632B factor not registered: {factor_id}")
        specs[factor_id] = {
            "label": row["label"],
            "group": row["group"],
            "kind": row["kind"],
            "declared_direction": row["direction"],
            "pit_status": row["pit_status"],
            "future_data_status": row["future_data_status"],
            "warmup_bars": int(spec.warmup_bars),
            "dependencies": sorted(spec.dependencies),
            "formula_text": spec.formula_text,
            "members": dict(spec.components) if spec.components else None,
            "definition_fingerprint": row["definition_fingerprint"],
            "custom_file": row["custom_file"],
            "custom_file_sha256": row["custom_file_sha256"],
            "loader": "custom_dsl" if row["kind"] == "custom" else "composite_registered_members",
            "computable": factor_id not in availability["missing_by_factor"],
            "not_computable_reason": (
                None
                if factor_id not in availability["missing_by_factor"]
                else "missing_inputs:" + ",".join(availability["missing_by_factor"][factor_id])
            ),
            "catalog_research_state": manifest_records[factor_id]["library_state"],
        }
    _candidate_specs_cache = specs
    return _candidate_specs_cache


def scientific_design() -> dict[str, Any]:
    manifest = _load_manifest()
    bundle, definitions_hash = factor_definition_bundle()
    universe = _fixed_universe()
    availability = _dependency_availability()
    core_specs = _core_factor_specs()
    return {
        "question": (
            "因子库中从未被任何已发布研究实际评估的 33 个因子，在固定当前 HS300 "
            "成分池上是否具有可复现的 5 日横截面 rank IC、稳定年度符号，且与 "
            "R578 的 13 个核心因子不过度冗余？"
        ),
        "hypothesis": (
            "至多只有少数未评估因子能同时通过覆盖率、train IC 显著性、validation "
            "同号确认、BH-FDR q<=0.20、与核心因子 |rank 相关|<=0.85 和年度符号稳定"
            "六类门槛；通过者仅进入 R633 组合验证候选，不构成绩效结论。"
        ),
        "catalog": {
            "manifest_path": manifest_path.relative_to(root).as_posix(),
            "manifest_sha256": sha256(manifest_path),
            "catalog_snapshot_path": _catalog_snapshot_path().relative_to(root).as_posix(),
            "catalog_snapshot_sha256": sha256(_catalog_snapshot_path()),
            "catalog_snapshot_id": manifest["catalog_snapshot_id"],
            "total_factors": int(manifest["counts"]["total"]),
            "with_research_evidence": int(manifest["counts"]["with_research_evidence"]),
            "catalog_only": int(manifest["counts"]["total"]) - int(manifest["counts"]["with_research_evidence"]),
        },
        "candidates": list(catalog_factors),
        "candidate_specs": candidate_specs(),
        "factor_definitions_sha256": definitions_hash,
        "factor_definition_bundle": bundle,
        "untested_verification": _untested_scan(),
        "windows": {
            name: {"start": begin.isoformat(), "end": finish.isoformat()}
            for name, (begin, finish) in windows.items()
        },
        "window_date_counts": _window_date_counts(),
        "execution": {
            "horizon": horizon,
            "forward_return": "close.shift(-5).over(symbol) / close - 1",
            "rank_ic": "daily Spearman rank IC; minimum cross-section = 30",
            "newey_west_lag": nw_lag,
            "orientation_rule": (
                "declared high=>+1, declared low=>-1; direction none=>train-window "
                "mean raw rank IC sign; validation/recent never used for orientation"
            ),
        },
        "statistical_method": {
            "primary_window": "train",
            "confirmation_window": "validation",
            "recent_usage": "diagnostic_only",
            "yearly_sign_rule": (
                "fraction of calendar years in full window with direction-adjusted "
                "yearly mean rank IC > 0"
            ),
            "core_factors": core_specs,
            "core_correlation": (
                "daily cross-sectional Pearson correlation of direction-adjusted "
                "percentile ranks; mean over full-window dates with >=30 symbols; "
                "gate uses abs(mean signed correlation)"
            ),
            "bh_fdr_family": "all computable candidates",
            "bh_fdr_pvalue": "train direction-adjusted one-sided Newey-West(20) p",
        },
        "gates": {
            "minimum_coverage": minimum_coverage,
            "minimum_valid_dates": minimum_valid_dates,
            "minimum_daily_cross_section": minimum_cross_section,
            "train_directional_ic_positive": True,
            "train_one_sided_p_max": significance_train_one_sided_p,
            "validation_directional_ic_positive": True,
            "max_fdr_q": max_fdr_q,
            "max_core_rank_correlation": max_core_rank_corr,
            "minimum_yearly_years": minimum_yearly_years,
            "minimum_yearly_sign_consistency": minimum_yearly_sign_consistency,
        },
        "tier_rules": {
            "candidate_for_portfolio": (
                "computable + coverage>=0.75 + valid_dates>=500 + minimum daily "
                "cross-section>=30 + train directional IC>0 with one-sided p<=0.05 "
                "+ validation directional IC>0 + BH q<=0.20 + max core |rank corr|<=0.85 "
                "+ yearly sign consistency>=0.75 over >=4 years"
            ),
            "weak": (
                "computable + coverage gates pass + not candidate + train directional "
                f"IC>0 with one-sided p<={weak_train_one_sided_p}"
            ),
            "reject": "computable but neither candidate_for_portfolio nor weak",
            "not_computable": (
                "no registered definition, missing required inputs, materialization "
                "failure, all-null values, or lookahead-prefix failure"
            ),
            "candidate_meaning": (
                "candidate_for_portfolio only means eligible for the next R633 portfolio "
                "validation; it is not a return, execution or production claim"
            ),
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
                "retained as real trading days; fixed-universe symbol filter normalises "
                "each full-market snapshot to the 283-symbol cross-section"
            ),
        },
        "lookahead_policy": {
            "static_rule": (
                "DSL ts_* operators are backward-only (negative shifts rejected); "
                "composites use same-day cross-sectional z-scores; financial factors "
                "use financial_pit_date/join_asof backward with T+1 gating"
            ),
            "empirical_rule": (
                "prefix invariance at 2024-06-28 and 2025-10-13: rebuild with data only "
                "through the cutoff and require identical factor values on that date"
            ),
            "upstream_extension_evidence": (
                "R580-LA2 audited all 109 v3 extension fields; only "
                "m1_m2_scissors_chg_1m was found to embed a forward difference, and it "
                "is not a dependency of any R632B factor"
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
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
        "dependency_availability": {
            "all_resolvable": availability["all_resolvable"],
            "missing_by_factor": availability["missing_by_factor"],
        },
    }


# ---------------------------------------------------------------------------
# preregistration
# ---------------------------------------------------------------------------
def freeze_preregistration(root_path: Path = root) -> Path:
    if prereg_path.exists() or prereg_path.with_name(prereg_path.name + ".sha256").exists():
        raise FileExistsError(f"R632B preregistration already exists: {prereg_path}")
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
            "project_local_data:kline_daily_enriched_sha256_5416f9266930322deb344cd874ee3f81fe2169ff2614c3a65fa58d5500a9225b"
            "+ext_v3_sha256_735a36af1588a5d3d190c63c6fc9cebbe44eaf31bf41ff45031226ebae17057f"
            "+fixed_current_constituents_283"
        ),
        "input_hashes": _input_hashes(root_path),
        "parameters": design,
        "sample": design["windows"],
        "execution": {
            "matching": "signal_close_to_t5_close_return",
            "cost_multiplier": 2,
            "cost_stress_multiplier": None,
            "cost_warning_multiplier": None,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "gates": design["gates"],
        "falsification_checks": [
            "candidate_definitions_frozen_before_ic_evaluation",
            "orientations_from_declared_direction_or_train_sign_only",
            "validation_and_recent_never_used_for_orientation",
            "recent_is_diagnostic_only",
            "bh_family_is_all_computable_candidates",
            "non_trading_day_partition_dropped_before_labels",
            "full_market_snapshots_universe_normalised_by_fixed_symbol_filter",
            "lookahead_prefix_invariance_checked_on_two_cutoffs",
            "no_portfolio_return_claim",
            "no_active_version_or_orders",
        ],
        "output_policy": design["output_policy"],
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    _write_immutable(prereg_path, raw)
    return prereg_path


def _verify_binding(root_path: Path = root) -> str:
    prereg_hash = verify_sidecar(prereg_path)
    prereg = json.loads(prereg_path.read_text(encoding="utf-8"))
    if prereg["runner_sha256"] != sha256(Path(__file__).resolve()):
        raise RuntimeError("R632B runner hash no longer matches preregistration")
    expected = _input_hashes(root_path)
    for name, value in expected.items():
        if prereg["input_hashes"].get(name) != value:
            raise RuntimeError(f"R632B input changed: {name}")
    if set(prereg["parameters"]["candidates"]) != set(catalog_factors):
        raise RuntimeError("R632B candidate set changed")
    if prereg["parameters"]["candidate_specs"] != candidate_specs():
        raise RuntimeError("R632B candidate definitions changed")
    if prereg["parameters"]["factor_definitions_sha256"] != factor_definition_bundle()[1]:
        raise RuntimeError("R632B factor definition bundle changed")
    return prereg_hash


def preflight(root_path: Path = root) -> dict[str, Any]:
    prereg_hash = _verify_binding(root_path)
    prereg = json.loads(prereg_path.read_text(encoding="utf-8"))
    universe = _fixed_universe(root_path)
    availability = _dependency_availability()
    _ensure_runtime_registry()
    registered = [fid for fid in catalog_factors if get_factor(fid) is not None]
    return {
        "research_id": research_id,
        "research_type": RESEARCH_TYPE,
        "preregistration_sha256": prereg_hash,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "preregistration_bound": True,
        "input_hashes": prereg["input_hashes"],
        "factor_definitions_sha256": prereg["parameters"]["factor_definitions_sha256"],
        "window_date_counts": _window_date_counts(),
        "universe": {
            "selected_count": universe["summary"]["selected_count"],
            "selected_min_coverage": universe["summary"]["selected_min_coverage"],
            "selected_median_coverage": universe["summary"]["selected_median_coverage"],
            "selected_symbols_sha256": universe["selected_symbols_sha256"],
        },
        "factor_registration": {
            "registered_count": len(registered),
            "missing": sorted(set(catalog_factors) - set(registered)),
        },
        "dependency_availability": {
            "all_resolvable": availability["all_resolvable"],
            "missing_by_factor": availability["missing_by_factor"],
        },
        "design": prereg["parameters"],
    }


# ---------------------------------------------------------------------------
# 数据构建
# ---------------------------------------------------------------------------
def _price_paths() -> list[Path]:
    paths = sorted(kline_root.glob("date=*/part.parquet"))
    if not paths:
        raise FileNotFoundError(kline_root)
    dropped = {f"date={item.date.isoformat()}" for item in NON_TRADING_DAY_PARTITIONS}
    keep = [path for path in paths if path.parent.name not in dropped]
    if len(keep) != len(paths) - len(dropped):
        raise RuntimeError("a declared non-trading-day partition is missing")
    return keep


def _needed_indicator_columns() -> set[str]:
    deps: set[str] = set()
    for factor_id in catalog_factors:
        deps |= set(factor_dependencies({factor_id}))
    return deps & set(INDICATOR_COLUMNS)


def _ext_field_map() -> dict[str, str]:
    deps: set[str] = set()
    for factor_id in catalog_factors:
        deps |= set(factor_dependencies({factor_id}))
    core_fields = set(_core_factor_specs())
    mapping: dict[str, str] = {}
    for dependency in sorted(deps):
        if dependency.startswith("ext_alt_hs300_"):
            mapping[dependency] = dependency.removeprefix("ext_alt_hs300_")
    for field in sorted(core_fields):
        mapping[f"ext_alt_hs300_{field}"] = field
    return mapping


def build_work_panel(symbols: list[str], cutoff: date = end) -> tuple[pl.DataFrame, dict[str, Any]]:
    """从本地 KLINE/ext/financial 数据物化 33 个因子。"""
    started = time.time()
    paths = _price_paths()
    prices = (
        pl.scan_parquet(
            [str(path) for path in paths],
            extra_columns="ignore",
            missing_columns="insert",
        )
        .filter(
            pl.col("symbol").is_in(symbols)
            & (pl.col("date") >= pl.lit(load_start))
            & (pl.col("date") <= pl.lit(cutoff))
        )
        .select(list(price_columns))
        .collect()
        .sort(["symbol", "date"])
    )
    duplicates = prices.group_by(["symbol", "date"]).len().filter(pl.col("len") > 1)
    if duplicates.height:
        raise RuntimeError(f"duplicate symbol/date rows in price panel: {duplicates.head(3)}")
    prices = prices.with_columns(
        pl.coalesce([pl.col("raw_close"), pl.col("close")]).alias("raw_close"),
        (
            pl.col("close").shift(-horizon).over("symbol") / pl.col("close") - 1.0
        ).alias("forward_return_5d"),
    )
    needed = _needed_indicator_columns()
    panel = compute_indicators(prices, needed=needed, assume_sorted=False)

    ext = load_existing_ext_factors(data_dir, _ext_field_map())
    panel = panel.join(ext, on=["symbol", "date"], how="left").sort(["symbol", "date"])

    deps: set[str] = set()
    for factor_id in catalog_factors:
        deps |= set(factor_dependencies({factor_id}))
    fundamental_names = sorted(deps & FUNDAMENTAL_FACTOR_NAMES)
    snapshot = load_fundamental_snapshot(data_dir)
    if snapshot is None:
        raise RuntimeError("local financial snapshot unavailable")
    panel = attach_fundamental_factors(panel, snapshot, fundamental_names)

    panel = _attach_core_percentiles(panel)
    work = materialize_scoring_columns(panel, list(catalog_factors))
    if work.height != panel.height:
        raise RuntimeError("factor materialization changed row count")
    duplicates = work.group_by(["symbol", "date"]).len().filter(pl.col("len") > 1)
    if duplicates.height:
        raise RuntimeError("duplicate symbol/date rows after factor materialization")

    full = work.filter((pl.col("date") >= start) & (pl.col("date") <= end))
    widths = full.group_by("date").len()["len"]
    if widths.len() == 0:
        raise RuntimeError("R632B evaluation panel is empty")
    if int(widths.max()) > len(symbols):
        raise RuntimeError(
            f"daily cross-section {int(widths.max())} exceeds fixed universe {len(symbols)}"
        )
    evidence = {
        "price_rows": int(prices.height),
        "work_rows": int(work.height),
        "full_rows": int(full.height),
        "full_dates": int(widths.len()),
        "full_symbols": int(full["symbol"].n_unique()),
        "full_min_cross_section": int(widths.min()),
        "full_median_cross_section": float(widths.median()),
        "full_max_cross_section": int(widths.max()),
        "indicator_columns_requested": sorted(needed),
        "fundamental_factors_requested": fundamental_names,
        "extension_fields_loaded": sorted(_ext_field_map().values()),
        "build_seconds": round(time.time() - started, 3),
    }
    return work, evidence


def _percentile_expr(column: str, direction: str) -> pl.Expr:
    denominator = pl.col(column).is_not_null().sum().over("date")
    rank = pl.col(column).rank("average").over("date") / denominator
    percentile = 1.0 - rank if direction == "low" else rank
    return (
        pl.when((denominator > 0) & pl.col(column).is_not_null())
        .then(percentile)
        .otherwise(None)
        .cast(pl.Float64)
        .alias(f"_core_pct_{column.removeprefix('ext_alt_hs300_')}")
    )


def _attach_core_percentiles(panel: pl.DataFrame) -> pl.DataFrame:
    expressions = [
        _percentile_expr(f"ext_alt_hs300_{field}", direction)
        for field, direction in _core_factor_specs().items()
    ]
    return panel.with_columns(expressions)


# ---------------------------------------------------------------------------
# 评估
# ---------------------------------------------------------------------------
def _one_sided_p(stat: dict[str, Any], sign: int) -> float | None:
    p_two = stat.get("p_value")
    t_value = stat.get("nw_t")
    if p_two is None or t_value is None:
        return None
    directional_t = float(t_value) * sign
    return float(p_two) / 2.0 if directional_t > 0 else 1.0 - float(p_two) / 2.0


def _window_stats(raw_ic: pl.DataFrame, sign: int) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name, (begin, finish) in windows.items():
        stat = stats_for_period(
            raw_ic,
            begin,
            finish,
            sign,
            horizon=nw_lag,
            include_distribution=True,
        )
        stat["one_sided_p"] = _round(_one_sided_p(stat, sign), 8)
        out[name] = stat
    return out


def _coverage(panel: pl.DataFrame, factor_id: str, begin: date, finish: date) -> dict[str, Any]:
    sub = panel.filter((pl.col("date") >= begin) & (pl.col("date") <= finish))
    valid = sub.filter(pl.col(factor_id).is_not_null() & pl.col(factor_id).is_finite())
    widths = valid.group_by("date").len()["len"].sort()
    return {
        "rows": int(sub.height),
        "valid_factor_rows": int(valid.height),
        "factor_non_null_ratio": round(float(valid.height) / sub.height, 6) if sub.height else 0.0,
        "valid_dates": int(widths.len()),
        "minimum_cross_section": int(widths.min()) if widths.len() else 0,
        "median_cross_section": round(float(widths.median()), 3) if widths.len() else 0.0,
        "maximum_cross_section": int(widths.max()) if widths.len() else 0,
        "first_valid_date": str(valid["date"].min()) if valid.height else None,
        "last_valid_date": str(valid["date"].max()) if valid.height else None,
    }


def _core_correlation(panel: pl.DataFrame, factor_id: str, sign: int) -> dict[str, Any]:
    core_specs = _core_factor_specs()
    full = panel.filter((pl.col("date") >= start) & (pl.col("date") <= end))
    denominator = pl.col(factor_id).is_not_null().sum().over("date")
    candidate = full.select(
        "symbol",
        "date",
        pl.when(
            (denominator > 0)
            & pl.col(factor_id).is_not_null()
            & pl.col(factor_id).is_finite()
        )
        .then(
            (
                pl.col(factor_id).rank("average").over("date") / denominator
                if sign >= 0
                else 1.0 - pl.col(factor_id).rank("average").over("date") / denominator
            )
        )
        .otherwise(None)
        .cast(pl.Float64)
        .alias("_candidate_pct"),
        *[pl.col(f"_core_pct_{field}") for field in core_specs],
    ).filter(pl.col("_candidate_pct").is_not_null())

    aggregations: list[pl.Expr] = []
    for field in core_specs:
        column = f"_core_pct_{field}"
        aggregations.extend(
            [
                (
                    (pl.col("_candidate_pct").is_not_null() & pl.col(column).is_not_null())
                    .sum()
                    .alias(f"_n_{field}")
                ),
                pl.corr(pl.col("_candidate_pct"), pl.col(column)).alias(f"_corr_{field}"),
            ]
        )
    daily = candidate.group_by("date").agg(aggregations).sort("date")
    rows: list[dict[str, Any]] = []
    for field, direction in core_specs.items():
        valid = daily.filter(
            (pl.col(f"_n_{field}") >= minimum_cross_section)
            & pl.col(f"_corr_{field}").is_not_null()
            & pl.col(f"_corr_{field}").is_finite()
        )
        values = valid[f"_corr_{field}"].to_numpy()
        if values.size == 0:
            continue
        mean_signed = float(values.mean())
        rows.append(
            {
                "factor_id": f"ext_alt_hs300_{field}",
                "field": field,
                "direction": direction,
                "mean_signed_corr": round(mean_signed, 6),
                "abs_mean_signed_corr": round(abs(mean_signed), 6),
                "mean_abs_daily_corr": round(float(abs(values).mean()), 6),
                "n_dates": int(values.size),
            }
        )
    rows.sort(key=lambda row: row["abs_mean_signed_corr"], reverse=True)
    return {
        "max_abs_mean_signed": rows[0]["abs_mean_signed_corr"] if rows else None,
        "top_factor": rows[0]["factor_id"] if rows else None,
        "top": rows[:5],
        "n_core_factors_compared": len(rows),
    }


def _evaluate_factor(panel: pl.DataFrame, factor_id: str, meta: dict[str, Any]) -> dict[str, Any]:
    spec = get_factor(factor_id)
    if spec is None:
        raise RuntimeError(f"unregistered factor: {factor_id}")
    raw_ic = calculate_rank_ic(
        panel.select(["date", "symbol", "forward_return_5d", factor_id]),
        factor_id,
        "forward_return_5d",
        minimum=minimum_cross_section,
    )
    if raw_ic.is_empty():
        raise RuntimeError(f"no rank IC for factor: {factor_id}")
    train_ic = raw_ic.filter((pl.col("date") >= start) & (pl.col("date") <= train_end))
    if train_ic.is_empty():
        raise RuntimeError(f"no training rank IC for factor: {factor_id}")

    if spec.direction in {"high", "low"}:
        sign = 1 if spec.direction == "high" else -1
        orientation_source = f"declared_{spec.direction}"
    else:
        raw_train_mean = float(train_ic["ic"].mean())
        sign = 1 if raw_train_mean >= 0 else -1
        orientation_source = "train_sign"

    stats = _window_stats(raw_ic, sign)
    coverage = {
        name: _coverage(panel, factor_id, begin, finish)
        for name, (begin, finish) in windows.items()
    }
    core_corr = _core_correlation(panel, factor_id, sign)
    yearly = stats["full"].get("yearly") or []
    yearly_years = len(yearly)
    yearly_consistency = stats["full"].get("yearly_sign_consistency")

    checks = {
        "coverage_ge_0_75": coverage["full"]["factor_non_null_ratio"] >= minimum_coverage,
        "valid_dates_ge_500": coverage["full"]["valid_dates"] >= minimum_valid_dates,
        "minimum_cross_section_ge_30": coverage["full"]["minimum_cross_section"] >= minimum_cross_section,
        "train_directional_ic_positive": (stats["train"].get("directional_ic") or -1) > 0,
        "train_one_sided_p_le_0_05": (
            stats["train"].get("one_sided_p") is not None
            and float(stats["train"]["one_sided_p"]) <= significance_train_one_sided_p
        ),
        "validation_directional_ic_positive": (stats["validation"].get("directional_ic") or -1) > 0,
        "core_rank_corr_le_0_85": (
            core_corr["max_abs_mean_signed"] is not None
            and float(core_corr["max_abs_mean_signed"]) <= max_core_rank_corr
        ),
        "yearly_years_ge_4": yearly_years >= minimum_yearly_years,
        "yearly_sign_consistency_ge_0_75": (
            yearly_consistency is not None
            and float(yearly_consistency) >= minimum_yearly_sign_consistency
        ),
    }
    return {
        "factor_id": factor_id,
        "label": spec.label,
        "group": spec.group,
        "kind": spec.kind,
        "declared_direction": spec.direction,
        "orientation_sign": sign,
        "orientation_source": orientation_source,
        "formula_text": spec.formula_text,
        "members": dict(spec.components) if spec.components else None,
        "dependencies": sorted(spec.dependencies),
        "warmup_bars": int(spec.warmup_bars),
        "pit_status": meta.get("pit_status"),
        "coverage": coverage,
        "rank_ic": stats,
        "train_ic": stats["train"].get("directional_ic"),
        "validation_ic": stats["validation"].get("directional_ic"),
        "recent_ic": stats["recent"].get("directional_ic"),
        "full_ic": stats["full"].get("directional_ic"),
        "train_one_sided_p": stats["train"].get("one_sided_p"),
        "validation_one_sided_p": stats["validation"].get("one_sided_p"),
        "full_one_sided_p": stats["full"].get("one_sided_p"),
        "yearly": yearly,
        "yearly_years": yearly_years,
        "yearly_sign_consistency": yearly_consistency,
        "core_correlation": core_corr,
        "gate_checks": checks,
    }


def _assign_fdr(rows: dict[str, dict[str, Any]]) -> None:
    ids = sorted(rows)
    train_p = [rows[factor_id].get("train_one_sided_p") for factor_id in ids]
    full_p = [rows[factor_id].get("full_one_sided_p") for factor_id in ids]
    train_q = stats_v2.bh_fdr_qvalues(train_p)
    full_q = stats_v2.bh_fdr_qvalues(full_p)
    for factor_id, q_train, q_full in zip(ids, train_q, full_q, strict=True):
        rows[factor_id]["q_value"] = round(float(q_train), 8) if q_train is not None else None
        rows[factor_id]["q_value_full_diagnostic"] = (
            round(float(q_full), 8) if q_full is not None else None
        )


def _assign_tier(row: dict[str, Any]) -> dict[str, Any]:
    checks = row["gate_checks"]
    q_value = row.get("q_value")
    coverage_pass = all(
        checks[key]
        for key in (
            "coverage_ge_0_75",
            "valid_dates_ge_500",
            "minimum_cross_section_ge_30",
        )
    )
    candidate = all(checks.values()) and q_value is not None and float(q_value) <= max_fdr_q
    weak = (
        not candidate
        and coverage_pass
        and (row.get("train_ic") or -1) > 0
        and row.get("train_one_sided_p") is not None
        and float(row["train_one_sided_p"]) <= weak_train_one_sided_p
    )
    if candidate:
        tier = "candidate_for_portfolio"
    elif weak:
        tier = "weak"
    else:
        tier = "reject"

    reasons: list[str] = []
    if not checks["coverage_ge_0_75"]:
        reasons.append(
            f"coverage {row['coverage']['full']['factor_non_null_ratio']:.2%} < {minimum_coverage:.0%}"
        )
    if not checks["valid_dates_ge_500"]:
        reasons.append(f"valid_dates {row['coverage']['full']['valid_dates']} < {minimum_valid_dates}")
    if not checks["minimum_cross_section_ge_30"]:
        reasons.append(
            f"minimum_cross_section {row['coverage']['full']['minimum_cross_section']} < {minimum_cross_section}"
        )
    if not checks["train_directional_ic_positive"]:
        reasons.append(f"train directional IC {row.get('train_ic')} <= 0")
    if not checks["train_one_sided_p_le_0_05"]:
        reasons.append(
            f"train one-sided p {row.get('train_one_sided_p')} > {significance_train_one_sided_p}"
        )
    if not checks["validation_directional_ic_positive"]:
        reasons.append(f"validation directional IC {row.get('validation_ic')} <= 0")
    if q_value is None or float(q_value) > max_fdr_q:
        reasons.append(f"BH q {q_value} > {max_fdr_q}")
    if not checks["core_rank_corr_le_0_85"]:
        reasons.append(
            f"max core |rank corr| {row['core_correlation']['max_abs_mean_signed']} > {max_core_rank_corr}"
            f" ({row['core_correlation']['top_factor']})"
        )
    if not checks["yearly_years_ge_4"]:
        reasons.append(f"yearly years {row['yearly_years']} < {minimum_yearly_years}")
    if not checks["yearly_sign_consistency_ge_0_75"]:
        reasons.append(
            f"yearly sign consistency {row['yearly_sign_consistency']} < {minimum_yearly_sign_consistency}"
        )
    if not reasons:
        reasons.append("all frozen gates passed")
    return {
        "tier": tier,
        "tier_reasons": reasons,
        "weak_trigger": weak,
    }


# ---------------------------------------------------------------------------
# 前视检查
# ---------------------------------------------------------------------------
def _prefix_invariance(
    full_panel: pl.DataFrame,
    symbols: list[str],
    cutoffs: tuple[date, ...] = (date(2024, 6, 28), date(2025, 10, 13)),
) -> dict[str, Any]:
    outcome: dict[str, Any] = {
        "cutoffs": [cutoff.isoformat() for cutoff in cutoffs],
        "factors": {},
        "all_pass": True,
    }
    for factor_id in catalog_factors:
        outcome["factors"][factor_id] = {
            "static_backward_only": None,
            "cutoffs": [],
            "pass": True,
        }
    for cutoff in cutoffs:
        truncated, _evidence = build_work_panel(symbols, cutoff=cutoff)
        full_slice = (
            full_panel.filter(pl.col("date") == cutoff)
            .select(["symbol", *catalog_factors])
            .sort("symbol")
        )
        truncated_slice = (
            truncated.filter(pl.col("date") == cutoff)
            .select(["symbol", *catalog_factors])
            .sort("symbol")
        )
        joined = full_slice.join(truncated_slice, on="symbol", how="full", suffix="_trunc")
        for factor_id in catalog_factors:
            left = pl.col(factor_id)
            right = pl.col(f"{factor_id}_trunc")
            both_null = left.is_null() & right.is_null()
            both_close = (
                left.is_not_null()
                & right.is_not_null()
                & left.is_close(right, rel_tol=1e-10, abs_tol=1e-10)
            )
            mismatches = joined.filter(~(both_null | both_close)).height
            missing_rows = joined.filter(left.is_null() != right.is_null()).height
            passed = mismatches == 0 and missing_rows == 0
            outcome["factors"][factor_id]["cutoffs"].append(
                {"date": cutoff.isoformat(), "mismatches": mismatches, "null_mismatches": missing_rows}
            )
            outcome["factors"][factor_id]["pass"] = (
                outcome["factors"][factor_id]["pass"] and passed
            )
            outcome["all_pass"] = outcome["all_pass"] and passed
    return outcome


def _static_lookahead_check() -> dict[str, Any]:
    from app.factors.dsl import compile_formula

    rows: dict[str, Any] = {}
    all_pass = True
    for factor_id in catalog_factors:
        spec = get_factor(factor_id)
        if spec is None:
            rows[factor_id] = {"pass": False, "reason": "unregistered"}
            all_pass = False
            continue
        if spec.kind == "custom":
            compiled = compile_formula(spec.formula_text)
            windows_ok = all(bars >= 0 for _name, bars in compiled.input_windows)
            passed = bool(compiled.ok) and windows_ok
            rows[factor_id] = {
                "pass": passed,
                "compiled": bool(compiled.ok),
                "input_windows": [list(item) for item in compiled.input_windows],
                "errors": [error.to_dict() for error in compiled.errors],
            }
        else:
            passed = True
            member_windows: dict[str, int] = {}
            for member_id, _weight in spec.components:
                member = get_factor(member_id)
                if member is None:
                    passed = False
                    member_windows[member_id] = -1
                else:
                    member_windows[member_id] = int(member.warmup_bars)
            rows[factor_id] = {"pass": passed, "member_warmups": member_windows}
        all_pass = all_pass and passed
    return {"all_pass": all_pass, "factors": rows}


def _upstream_ext_audit() -> dict[str, Any]:
    payload = json.loads(r580_la2_result_path.read_text(encoding="utf-8"))
    static_scan = payload.get("metrics", {}).get("static_scan", {})
    offenders = [
        row.get("first_calc_line")
        for row in static_scan.get("offenders", [])
        if isinstance(row, dict)
    ]
    ext_dependencies: set[str] = set()
    for factor_id in catalog_factors:
        for dependency in factor_dependencies({factor_id}):
            if dependency.startswith("ext_alt_hs300_"):
                ext_dependencies.add(dependency.removeprefix("ext_alt_hs300_"))
    known_defect = "m1_m2_scissors_chg_1m"
    return {
        "source_result": r580_la2_result_path.relative_to(root).as_posix(),
        "source_result_sha256": sha256(r580_la2_result_path),
        "static_scan_statement_offenders": len(offenders),
        "known_forward_field": known_defect,
        "factor_ext_dependencies": sorted(ext_dependencies),
        "factor_depends_on_known_forward_field": known_defect in ext_dependencies,
        "pass": known_defect not in ext_dependencies,
        "statement": (
            "R580-LA2 对 109 个扩展字段的前视审计只发现 m1_m2_scissors_chg_1m 一个前向差分"
            "缺陷；R632B 的扩展依赖不包含该字段。"
        ),
    }


# ---------------------------------------------------------------------------
# 结果组装与发布
# ---------------------------------------------------------------------------
def build_payload(work: pl.DataFrame, panel_evidence: dict[str, Any], universe: dict[str, Any]) -> dict[str, Any]:
    started = time.time()
    static_lookahead = _static_lookahead_check()
    prefix_lookahead = _prefix_invariance(work, universe["selected_symbols"])
    upstream = _upstream_ext_audit()

    rows: dict[str, dict[str, Any]] = {}
    not_computable: dict[str, str] = {}
    specs = candidate_specs()
    for factor_id in catalog_factors:
        if not static_lookahead["factors"].get(factor_id, {}).get("pass", False):
            not_computable[factor_id] = "static_lookahead_check_failed"
            continue
        if not prefix_lookahead["factors"].get(factor_id, {}).get("pass", False):
            not_computable[factor_id] = "lookahead_prefix_invariance_failed"
            continue
        try:
            row = _evaluate_factor(work, factor_id, specs[factor_id])
        except Exception as exc:  # noqa: BLE001 - a single factor must not hide the rest
            not_computable[factor_id] = f"{type(exc).__name__}: {exc}"
            continue
        rows[factor_id] = row
        rows[factor_id]["computability"] = {
            "status": "computed",
            "reason": None,
            "definition_source": f"data/user_data/custom_factors/{factor_id}.json",
        }

    _assign_fdr(rows)
    for factor_id, row in rows.items():
        row["tier"] = _assign_tier(row)["tier"]
        row["tier_reasons"] = _assign_tier(row)["tier_reasons"]
        row["weak_trigger"] = _assign_tier(row)["weak_trigger"]

    tiers = {
        "candidate_for_portfolio": sorted(
            factor_id for factor_id, row in rows.items() if row["tier"] == "candidate_for_portfolio"
        ),
        "weak": sorted(factor_id for factor_id, row in rows.items() if row["tier"] == "weak"),
        "reject": sorted(factor_id for factor_id, row in rows.items() if row["tier"] == "reject"),
        "not_computable": sorted(not_computable),
    }
    bh_pass = sorted(
        factor_id
        for factor_id, row in rows.items()
        if row.get("q_value") is not None
        and float(row["q_value"]) <= max_fdr_q
        and (row.get("train_ic") or -1) > 0
    )
    max_correlations = sorted(
        (
            {
                "factor_id": factor_id,
                "max_abs_mean_signed": row["core_correlation"]["max_abs_mean_signed"],
                "top_factor": row["core_correlation"]["top_factor"],
            }
            for factor_id, row in rows.items()
        ),
        key=lambda item: item["max_abs_mean_signed"] or -1.0,
        reverse=True,
    )

    if tiers["candidate_for_portfolio"]:
        conclusion = "admitted_for_research"
    elif tiers["weak"]:
        conclusion = "watch_only"
    elif rows:
        conclusion = "rejected"
    else:
        conclusion = "data_gap"

    negative_knowledge: list[str] = []
    for factor_id in sorted(rows):
        row = rows[factor_id]
        if row["tier"] == "candidate_for_portfolio":
            continue
        negative_knowledge.append(
            f"{factor_id}: {row['tier']}; train_ic={row.get('train_ic')}, "
            f"train_p={row.get('train_one_sided_p')}, validation_ic={row.get('validation_ic')}, "
            f"q={row.get('q_value')}, max_core_corr={row['core_correlation']['max_abs_mean_signed']}, "
            f"yearly={row.get('yearly_sign_consistency')}; " + "; ".join(row["tier_reasons"])
        )
    for factor_id, reason in sorted(not_computable.items()):
        negative_knowledge.append(f"{factor_id}: not_computable; {reason}")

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
        raise RuntimeError(f"R632B standard validation failed: {checked['errors']}")

    known_limits = [
        "这是 statistical_screen，仅报告 IC/相关性/覆盖率，不构成组合收益、回撤、交易或生产结论。",
        "股票池是 2026-12-07 当前 300 成分中按 2022-01-05..2024-12-31 KLINE 覆盖>=95% 选出的 283 只固定池；存在明确幸存者偏差，historical_pit_claim=false。",
        "财务因子使用本地快照的 financial_pit_date 保守回退（法定截止日+3 天），不是交易所首次披露原始时间戳。",
        "扩展因子来自 alt_hs300_v3_2026_12_02 的历史重建表；其上游构造由 R580-LA2 审计，但 R632B 不重新生成扩展表。",
        "5 日前瞻收益按 close-to-close 计算，未扣除交易成本、滑点、涨跌停或停牌约束；IC 不是可实现收益。",
        "Newey-West lag=20 只缓解重叠标签自相关，不消除横截面截面相关与多重检验外的模型风险。",
        "BH-FDR family 是本轮 33 个受检因子；不覆盖项目历史上已评估过的其他因子。",
        "recent 窗口仅披露，不参与方向或候选选择。",
        "方向为 none 的复合因子只用 train 窗口符号定向，存在训练期方向选择偏差；validation 只做同号确认。",
        "与 R578 13 核心因子的相关性使用逐日 rank 相关均值绝对值，是冗余诊断而非因果解释。",
        "不生成 active_version、订单、纸面目标、杠杆或生产配置。",
        "GBM 与 parameter Monte Carlo 不适用：没有组合路径，也没有参数搜索。",
    ]

    payload = {
        "research_id": research_id,
        "research_type": RESEARCH_TYPE,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "conclusion": conclusion,
        "tiers": tiers,
        "tier_counts": {key: len(value) for key, value in tiers.items()},
        "bh_fdr_pass": bh_pass,
        "max_core_correlation_ranking": max_correlations,
        "factors": rows,
        "not_computable": not_computable,
        "inputs": {
            "kline_tree_sha256": tree_hash(kline_root)[0],
            "kline_tree_partitions": tree_hash(kline_root)[1],
            "ext_v3_tree_sha256": tree_hash(ext_root)[0],
            "ext_v3_tree_partitions": tree_hash(ext_root)[1],
            "window_date_counts": _window_date_counts(),
            "panel": panel_evidence,
            "universe": {
                "policy": universe["universe_policy"],
                "historical_pit_claim": universe["historical_pit_claim"],
                "survivorship_bias": universe["survivorship_bias"],
                "summary": universe["summary"],
                "selected_symbols_sha256": universe["selected_symbols_sha256"],
                "current_members": universe["current_members"],
            },
            "dropped_non_trading_partitions": [
                item.date.isoformat() for item in NON_TRADING_DAY_PARTITIONS
            ],
            "full_market_snapshot_dates": [
                item.date.isoformat() for item in FULL_MARKET_SNAPSHOT_PARTITIONS
            ],
            "untested_verification": _untested_scan(),
            "factor_definitions_sha256": factor_definition_bundle()[1],
            "catalog_snapshot_id": _load_manifest()["catalog_snapshot_id"],
        },
        "statistical_method": {
            "rank_ic": "daily Spearman rank IC vs 5-day forward return",
            "newey_west_lag": nw_lag,
            "minimum_cross_section": minimum_cross_section,
            "windows": {name: {"start": a.isoformat(), "end": b.isoformat()} for name, (a, b) in windows.items()},
            "orientation": "declared direction or train-sign for direction=none",
            "bh_fdr": "Benjamini-Hochberg across all computable candidates on train one-sided NW(20) p",
            "core_factors": _core_factor_specs(),
        },
        "gates": {
            "minimum_coverage": minimum_coverage,
            "minimum_valid_dates": minimum_valid_dates,
            "minimum_daily_cross_section": minimum_cross_section,
            "train_one_sided_p_max": significance_train_one_sided_p,
            "max_fdr_q": max_fdr_q,
            "max_core_rank_correlation": max_core_rank_corr,
            "minimum_yearly_years": minimum_yearly_years,
            "minimum_yearly_sign_consistency": minimum_yearly_sign_consistency,
        },
        "lookahead_audit": {
            "static": static_lookahead,
            "prefix_invariance": prefix_lookahead,
            "upstream_extension": upstream,
            "all_pass": (
                static_lookahead["all_pass"]
                and prefix_lookahead["all_pass"]
                and upstream["pass"]
            ),
        },
        "known_limits": known_limits,
        "negative_knowledge": negative_knowledge,
        "output_policy": _strict_output_policy(),
    }
    payload["standard_validation"] = receipt
    payload["metrics_summary"] = {
        "factor_count": len(catalog_factors),
        "computed_count": len(rows),
        "not_computable_count": len(not_computable),
        "candidate_count": len(tiers["candidate_for_portfolio"]),
        "weak_count": len(tiers["weak"]),
        "reject_count": len(tiers["reject"]),
        "bh_fdr_pass_count": len(bh_pass),
        "lookahead_all_pass": payload["lookahead_audit"]["all_pass"],
        "elapsed_seconds": round(time.time() - started, 3),
    }
    return payload


def _source_result_hashes() -> list[str]:
    return [
        sha256(r578_result_path),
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
                "candidate_for_portfolio": payload["tiers"]["candidate_for_portfolio"],
                "weak": payload["tiers"]["weak"],
                "reject": payload["tiers"]["reject"],
                "not_computable": payload["tiers"]["not_computable"],
                "bh_fdr_pass": payload["bh_fdr_pass"],
                "selection_uses_recent": False,
                "orientation_uses_validation": False,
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
                operation="r632b_untested_factor_screen_published",
            ).__dict__
        except FileLockUnavailableError as exc:
            last_error = exc
            if attempt == 10:
                raise
            pause = random.uniform(5.0, 30.0)
            print(
                f"R632B publication lock busy (attempt {attempt}/10); retrying in {pause:.1f}s",
                file=sys.stderr,
            )
            time.sleep(pause)
    raise RuntimeError(f"R632B publication failed: {last_error}")


def _write_attempt(error: BaseException) -> Path:
    candidate = attempt_path
    index = 1
    while candidate.exists():
        index += 1
        candidate = research_dir / f"r632b_attempt{index}_failure.json"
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
        "attempted_preregistration_sha256": verify_sidecar(prereg_path) if prereg_path.exists() else None,
        "attempted_runner_sha256": sha256(Path(__file__).resolve()),
        "impact": {"result_published": False},
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    _write_immutable(candidate, raw)
    return candidate


# ---------------------------------------------------------------------------
# Markdown 报告
# ---------------------------------------------------------------------------
def _fmt(value: Any, digits: int = 4) -> str:
    if value is None:
        return "-"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def render_markdown(payload: dict[str, Any]) -> str:
    lines: list[str] = [
        "# R632B — 33 个从未评估因子的统计筛查",
        "",
        "> `research_type=statistical_screen`。本报告只做 IC、相关性、覆盖率与年度符号一致性统计，",
        "> 不构成组合收益、回撤、执行或生产结论。`active_version=null`。",
        "",
        "## 1. 结论总览",
        "",
        f"- 结论：`{payload['conclusion']}`",
        f"- `candidate_for_portfolio`：{len(payload['tiers']['candidate_for_portfolio'])} 个"
        + (f"（{', '.join(payload['tiers']['candidate_for_portfolio'])}）" if payload['tiers']['candidate_for_portfolio'] else "（无）"),
        f"- `weak`：{len(payload['tiers']['weak'])} 个"
        + (f"（{', '.join(payload['tiers']['weak'])}）" if payload['tiers']['weak'] else "（无）"),
        f"- `reject`：{len(payload['tiers']['reject'])} 个",
        f"- `not_computable`：{len(payload['tiers']['not_computable'])} 个",
        f"- BH-FDR 通过（q<=0.20 且 train IC>0）：{len(payload['bh_fdr_pass'])} 个"
        + (f"（{', '.join(payload['bh_fdr_pass'])}）" if payload['bh_fdr_pass'] else "（无）"),
        "",
        "> `candidate_for_portfolio` 仅表示值得进入 R633 的组合验证，不是策略、交易或生产准入。",
        "",
        "## 2. 数据与可复现绑定",
        "",
        f"- KLINE 树：`{payload['inputs']['kline_tree_sha256']}`（{payload['inputs']['kline_tree_partitions']} 个分区）",
        f"- v3 ext 树：`{payload['inputs']['ext_v3_tree_sha256']}`（{payload['inputs']['ext_v3_tree_partitions']} 个分区）",
        f"- 固定当前成分池：{payload['inputs']['universe']['summary']['selected_count']} 只；symbol hash `{payload['inputs']['universe']['selected_symbols_sha256']}`",
        f"- 池构造：{payload['inputs']['universe']['policy']}；historical_pit_claim={payload['inputs']['universe']['historical_pit_claim']}；survivorship_bias={payload['inputs']['universe']['survivorship_bias']}",
        f"- 因子定义绑定：`{payload['inputs']['factor_definitions_sha256']}`",
        f"- catalog snapshot：`{payload['inputs']['catalog_snapshot_id']}`",
        f"- 非交易日残留分区（丢弃）：{', '.join(payload['inputs']['dropped_non_trading_partitions']) or '无'}",
        f"- 全市场快照（保留并按固定池归一）：{', '.join(payload['inputs']['full_market_snapshot_dates']) or '无'}",
        "",
        "| 窗口 | 开始 | 结束 | 交易日数 |",
        "| --- | --- | --- | ---: |",
    ]
    for name, info in payload["statistical_method"]["windows"].items():
        lines.append(
            f"| {name} | {info['start']} | {info['end']} | {payload['inputs']['window_date_counts'][name]} |"
        )
    lines += [
        "",
        "## 3. 统计方法",
        "",
        "- 每因子每日 Spearman rank IC（原始因子排名 vs 5 日前瞻 close-to-close 收益），横截面至少 30 只。",
        "- Newey-West HAC t 统计量，lag=20；方向调整后的单侧 p 值用于 train 显著性。",
        "- 方向：catalog 声明 high/low 直接固定；direction=none 的复合因子只用 train 窗口原始 IC 均值符号定向。",
        "- 年度符号一致性：full 窗口各自然年方向调整后 IC 均值 >0 的年份占比。",
        "- 核心相关：与 R578 13 个核心因子逐日横截面方向调整 percentile rank 相关的均值绝对值（gate 看 mean signed 的绝对值）。",
        "- BH-FDR：对全部可计算受检因子在 train 的方向调整单侧 NW(20) p 值做 Benjamini-Hochberg 校正，q<=0.20。",
        "- 前视：DSL 只允许向后窗口；2024-06-28 与 2025-10-13 两个截点做 prefix invariance。",
        "",
        "## 4. 33 因子逐一处置表",
        "",
        "| 因子 | 标签 | 类型 | 方向 | 档位 | 覆盖率 | 有效日 | 最小横截面 | train IC | train p(单侧) | validation IC | recent IC | full IC | 年度符号 | BH q | 核心最大|rank| | 核心因子 | 主要原因 |",
        "| --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |",
    ]
    for factor_id in catalog_factors:
        if factor_id not in payload["factors"]:
            reason = payload["not_computable"].get(factor_id, "not_computable")
            lines.append(
                f"| `{factor_id}` | - | - | - | `not_computable` | - | - | - | - | - | - | - | - | - | - | - | - | {reason} |"
            )
            continue
        row = payload["factors"][factor_id]
        cov = row["coverage"]["full"]
        corr = row["core_correlation"]
        lines.append(
            f"| `{factor_id}` | {row['label']} | {row['kind']} | {row['declared_direction']} | `{row['tier']}` "
            f"| {cov['factor_non_null_ratio']:.2%} | {cov['valid_dates']} | {cov['minimum_cross_section']} "
            f"| {_fmt(row.get('train_ic'))} | {_fmt(row.get('train_one_sided_p'))} "
            f"| {_fmt(row.get('validation_ic'))} | {_fmt(row.get('recent_ic'))} | {_fmt(row.get('full_ic'))} "
            f"| {_fmt(row.get('yearly_sign_consistency'))} | {_fmt(row.get('q_value'))} "
            f"| {_fmt(corr['max_abs_mean_signed'])} | `{corr['top_factor']}` "
            f"| {('; '.join(row['tier_reasons']))[:160]} |"
        )
    lines += [
        "",
        "## 5. 四档明细",
        "",
        "### 5.1 candidate_for_portfolio",
        "",
    ]
    if payload["tiers"]["candidate_for_portfolio"]:
        for factor_id in payload["tiers"]["candidate_for_portfolio"]:
            row = payload["factors"][factor_id]
            lines.append(
                f"- `{factor_id}`：train IC={_fmt(row['train_ic'])}（p={_fmt(row['train_one_sided_p'])}），"
                f"validation IC={_fmt(row['validation_ic'])}，q={_fmt(row['q_value'])}，"
                f"核心最大|rank|={_fmt(row['core_correlation']['max_abs_mean_signed'])}"
                f"（`{row['core_correlation']['top_factor']}`），年度符号={_fmt(row['yearly_sign_consistency'])}。"
            )
    else:
        lines.append("- 无。")
    lines += ["", "### 5.2 weak", ""]
    if payload["tiers"]["weak"]:
        for factor_id in payload["tiers"]["weak"]:
            row = payload["factors"][factor_id]
            lines.append(
                f"- `{factor_id}`：train IC={_fmt(row['train_ic'])}（p={_fmt(row['train_one_sided_p'])}），"
                f"validation IC={_fmt(row['validation_ic'])}，q={_fmt(row['q_value'])}，"
                f"原因：{'；'.join(row['tier_reasons'])}。"
            )
    else:
        lines.append("- 无。")
    lines += ["", "### 5.3 reject", ""]
    if payload["tiers"]["reject"]:
        for factor_id in payload["tiers"]["reject"]:
            row = payload["factors"][factor_id]
            lines.append(f"- `{factor_id}`：{'；'.join(row['tier_reasons'])}。")
    else:
        lines.append("- 无。")
    lines += ["", "### 5.4 not_computable", ""]
    if payload["not_computable"]:
        for factor_id in payload["tiers"]["not_computable"]:
            lines.append(f"- `{factor_id}`：{payload['not_computable'][factor_id]}。")
    else:
        lines.append("- 无。全部 33 个因子均有注册定义、依赖可解析且可物化。")
    lines += [
        "",
        "## 6. BH-FDR 通过名单与核心相关",
        "",
        f"- BH-FDR 通过：{', '.join('`' + item + '`' for item in payload['bh_fdr_pass']) if payload['bh_fdr_pass'] else '无'}",
        "",
        "| 因子 | 核心最大 |rank| | 对应核心因子 |",
        "| --- | ---: | --- |",
    ]
    for item in payload["max_core_correlation_ranking"][:20]:
        lines.append(
            f"| `{item['factor_id']}` | {_fmt(item['max_abs_mean_signed'])} | `{item['top_factor']}` |"
        )
    lines += [
        "",
        "## 7. 前视与数据完整性",
        "",
        f"- 静态 DSL 检查：{'PASS' if payload['lookahead_audit']['static']['all_pass'] else 'FAIL'}",
        f"- Prefix invariance（2024-06-28 / 2025-10-13）：{'PASS' if payload['lookahead_audit']['prefix_invariance']['all_pass'] else 'FAIL'}",
        f"- 扩展字段上游审计：{'PASS' if payload['lookahead_audit']['upstream_extension']['pass'] else 'FAIL'}；{payload['lookahead_audit']['upstream_extension']['statement']}",
        "",
        "## 8. 负知识、限制与未尽事项",
        "",
    ]
    lines.extend(f"- {item}" for item in payload["negative_knowledge"])
    lines.append("")
    lines.extend(f"- {item}" for item in payload["known_limits"])
    lines += [
        "",
        "## 9. 输出政策",
        "",
        "- `active_version=null`；不生成订单、纸面目标或生产配置。",
        "- 本文件与 result JSON、preregistration 均进入 ResearchLedger；组合验证属于 R633。",
    ]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------
def run_study(root_path: Path = root) -> dict[str, Any]:
    _verify_binding(root_path)
    _ensure_runtime_registry()
    universe = _fixed_universe(root_path)
    symbols = universe["selected_symbols"]
    if universe["summary"]["selected_count"] != 283:
        raise RuntimeError(f"fixed universe changed: {universe['summary']['selected_count']} != 283")
    work, panel_evidence = build_work_panel(symbols)
    payload = build_payload(work, panel_evidence, universe)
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
        raise FileExistsError("R632B result already exists; refusing overwrite")
    try:
        payload = run_study(root)
        published = publish_result(payload)
    except BaseException as exc:  # fail closed and retain evidence
        if not result_path.exists() and not markdown_path.exists():
            attempt = _write_attempt(exc)
            print(f"R632B failed; attempt record written to {attempt}", file=sys.stderr)
        raise
    print(
        json.dumps(
            {
                "research_id": research_id,
                "conclusion": payload["conclusion"],
                "tier_counts": payload["tier_counts"],
                "bh_fdr_pass": payload["bh_fdr_pass"],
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
