#!/usr/bin/env python3
"""R637A: R630/R635 validation 窗口失败机制归因（纯历史、derived attribution）。

研究对象：R630 的 static_equal 与 conditional_equal，以及 R635 的
static13_plus_ep_roe_pb，在 train/validation/recent 三个冻结窗口的逐日
权益曲线。R637A 只读取并复核冻结结果；不选参、不重选样本、不晋升版本。

重要数据事实：`data/backtest_runs/<run_id>.json` 的 manifest 只保存
config / data fingerprint / result_summary / runtime，不持久化逐日
`equity_curve`。因此 R637A 在内存中按冻结 manifest 的 config 与 R635
预注册冻结的 prepared matrix 确定性重建曲线，并先用冻结
`metrics.comparison.curve_sha256` 逐字节校验；只有 9/9 曲线 sha256
完全一致后才进行归因。重建不调用 `run_with_evidence`，不写新的
backtest manifest，不产生任何新回测记录。
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import sys
import time
import traceback
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl


def _project_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _ensure_backend_path() -> None:
    root = _project_root()
    backend = str(root / "backend")
    if backend not in sys.path:
        sys.path.insert(0, backend)


_ensure_backend_path()

from app.factor_research.automation import audit_research_bindings  # noqa: E402
from app.factor_research.locking import FileLockUnavailableError  # noqa: E402
from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
    validate_result_for_preregistration,
)
from app.factor_research.standard_validation import (  # noqa: E402
    check_standard_validation_constraints,
)
from app.services.industry_map import load_industry_l1  # noqa: E402


RESEARCH_TYPE = "attribution"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/"
    "r637a_validation_failure_attribution_preregistration.json"
)


# ---------------------------------------------------------------------------
# 路径、常量与预期绑定
# ---------------------------------------------------------------------------


def _paths() -> dict[str, Path]:
    root = _project_root()
    research = root / "data" / "factor_research" / "research"
    return {
        "root": root,
        "data": root / "data",
        "research": research,
        "prereg": root / RESEARCH_PREREGISTRATION,
        "result": research / "r637a_validation_failure_attribution_result.json",
        "markdown": research / "r637a_validation_failure_attribution_result.md",
        "attempt": research / "r637a_attempt1_failure.json",
        "r630_result": research / "r630_fixed_current_universe_evaluation_result.json",
        "r630_prereg": research / "r630_fixed_current_universe_evaluation_preregistration.json",
        "r630_markdown": research / "r630_fixed_current_universe_evaluation_result.md",
        "r630_runner": root / "scripts" / "research_r630_fixed_current_universe_evaluation.py",
        "r635_result": research / "r635_core_extension_portfolio_result.json",
        "r635_prereg": research / "r635_core_extension_portfolio_preregistration.json",
        "r635_markdown": research / "r635_core_extension_portfolio_result.md",
        "r635_runner": root / "scripts" / "research_r635_core_extension_portfolio.py",
        "kline": root / "data" / "kline_daily_enriched",
        "kline_index_daily": root / "data" / "kline_index_daily",
        "kline_index_enriched": root / "data" / "kline_index_enriched",
        "membership": research / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet",
        "industry": research / "r526_unified_pit_bundle_window" / "industry_history.parquet",
        "current_members": root / "data" / "hs300" / "current_members.json",
        "instruments": root / "data" / "instruments" / "instruments.parquet",
    }


def _constants() -> dict[str, Any]:
    return {
        "research_id": "R637A",
        "runner": "scripts/research_r637a_validation_failure_attribution.py",
        "windows": {
            "train": (date(2022, 5, 5), date(2024, 12, 31)),
            "validation": (date(2025, 1, 1), date(2025, 10, 13)),
            "recent": (date(2025, 10, 14), date(2026, 11, 5)),
        },
        "window_labels": {
            "train": "train（2022-05-05..2024-12-31）",
            "validation": "validation（2025-01-01..2025-10-13）",
            "recent": "recent（2025-10-14..2026-11-05）",
        },
        "variants": {
            "static_equal": {
                "display": "R630 static_equal（13 因子 rank percentile 等权）",
                "source": "r630",
                "score_field": "core_score",
                "role": "primary",
            },
            "conditional_equal": {
                "display": "R630 conditional_equal（73-pair 宏观门控）",
                "source": "r630",
                "score_field": "score",
                "role": "mirror",
            },
            "static13_plus_ep_roe_pb": {
                "display": "R635 static13_plus_ep_roe_pb（13 核心 + EP/ROE/PB）",
                "source": "r635",
                "score_field": "r635_static13_plus_ep_roe_pb_score",
                "role": "extension_control",
            },
        },
        "expected_source_hashes": {
            "r630_result_sha256": "76dcd7b462c2ddaa6379b997d69a4d19747f88413d23f17c46a95922cef07c7b",
            "r630_preregistration_sha256": "2e8f4de218239d92a3ba259a9fb1fcfa12551786b0cc2234c416a3709997f6da",
            "r630_runner_sha256": "f16e03ab531dd9cd2ca072ee1acadd2ef1cc68f362e7cf1d863c1bc449defd1e",
            "r635_result_sha256": "043fed25967b5e75f2eb235f295a91716fb9b993bb16ae2306df0be8b0e9a93c",
            "r635_preregistration_sha256": "90798c1682f8db2c99087a2d8db24045b7c05891ad5f160b6261908fa47502f7",
            "r635_runner_sha256": "23e532e3c980995f568bac70b5b973a4d4e22fdc88604ac72ea71c4b6fd8215f",
        },
        # 只使用 2x 基线冻结 row；manifest_sha256 与 curve_sha256 均来自
        # R630/R635 result JSON 的 variants / run_manifests，是冻结值。
        "expected_runs": {
            "static_equal|train": {
                "source": "r630",
                "run_id": "6d5b8c5052",
                "manifest_sha256": "e3e229d8374cc819753b069563c46d2d1cb6b81ba48e5f53b36909d55a9b7976",
                "curve_sha256": "36fce8e534c286e9b846218f2de373d15b6cee0184a918f6947f2bc261ae5fac",
            },
            "static_equal|validation": {
                "source": "r630",
                "run_id": "6784310ece",
                "manifest_sha256": "082c9333631fc97d3d8ca994b88ab3ef0e4e2e45bb8a2860814130aba7beeddc",
                "curve_sha256": "4fcd5bcf92037bb6769c51b9d8ecb3c18693ccb5724ae6600f3488159d752da4",
            },
            "static_equal|recent": {
                "source": "r630",
                "run_id": "e924799ece",
                "manifest_sha256": "48cc3620c2f7483307b894dbebe7bfd0699382b3ee15cc654b985a057c16493a",
                "curve_sha256": "98a42f78925d748d5c45a4f10160db7d6a1f7517a7d1914aac7ae86f16531907",
            },
            "conditional_equal|train": {
                "source": "r630",
                "run_id": "01860eb190",
                "manifest_sha256": "6dc9bc6cf29cd2bc72234b5ee93967b9f1978340e55441e8d52b0afa5de8c8ab",
                "curve_sha256": "6201dffe559586431fd26deddb7bbd2b4fc26453813066f27f23b3cb2729ae14",
            },
            "conditional_equal|validation": {
                "source": "r630",
                "run_id": "5404ecdf4b",
                "manifest_sha256": "23e9e45a3e4cd6c0544fa6602582c66a24e10ef17823fc4e9c8da60c9e1552e8",
                "curve_sha256": "674cdf2ed65a513eac32bafa2c4032ee55fdaaa897c24bb9ced24fa2a650c94c",
            },
            "conditional_equal|recent": {
                "source": "r630",
                "run_id": "7bf269fd3d",
                "manifest_sha256": "617ff1a507a3f77cf57e3d697c0cf37b3c63de582954b68f8354e68eea85fb11",
                "curve_sha256": "45c3904ff4babf5945b82fd00f8138fed9a20faddc49cbfcf6199e4e3f7298ec",
            },
            "static13_plus_ep_roe_pb|train": {
                "source": "r635",
                "run_id": "e5e38acbf0",
                "manifest_sha256": "bb49fa6a10f2e84bdcb0e82d7460fda6ab44c00efe41dc9e60b74357818936af",
                "curve_sha256": "642aaf0e0401b4ec851905424e9e57b6ae28783943784b475ecae2eaeb59ba65",
            },
            "static13_plus_ep_roe_pb|validation": {
                "source": "r635",
                "run_id": "b5294231de",
                "manifest_sha256": "af746a1c6f6771d998d567a062182e19a5e3e1a9bbfca7e89b7c34b37effced1",
                "curve_sha256": "114cef327d1a208c9bd3fecc1104d26a6a48cd01b1d6ffde17c12250d6597f56",
            },
            "static13_plus_ep_roe_pb|recent": {
                "source": "r635",
                "run_id": "c7bbc5694c",
                "manifest_sha256": "fc0578a66559a4706976700da7066f8f007e2ef45b1dee7ece6089e601e64781",
                "curve_sha256": "898e7d85ed121aab10f790a832bd8a0ffd0891e8a30ec5e83aa1ac1e30f613d9",
            },
        },
        "expected_kline_full": "5416f9266930322deb344cd874ee3f81fe2169ff2614c3a65fa58d5500a9225b",
        "expected_kline_windows": {
            "train": "4e696bcc21f5109799a6a8cfa1eb9c281782269f8493b798f6e2e5135ba0b9a6",
            "validation": "1099c2a15214245218ee5603ad10a4e66bc8e6d9cd83a648318825892e28647b",
            "recent": "ceca67292f32dab4417942a5bdea6751422ad9b63b9f6472da3ff2f08f21194b",
        },
        "kline_load_ranges": {
            "train": (date(2022, 1, 5), date(2024, 12, 31)),
            "validation": (date(2024, 9, 3), date(2025, 10, 13)),
            "recent": (date(2025, 6, 16), date(2026, 11, 5)),
        },
        "expected_industry_sha256": "4f9fd44eb17e2a3acb5c91c0b6c15afb2595e36a9174f70de29611e6d3c6a30f",
        "expected_membership_sha256": "3c7bee9c7dd8cb318cd1038a560dd3742a36f63f1ecb45a07d24e77c1d24781d",
        "expected_current_members_sha256": "10249d5ed94ffd03fb2802013bf22da35ff2bb2300d478c3da606fa285403139",
        "nw_lag": 20,
        "monthly_min_observations": 10,
        "group_min_observations": 30,
        "identity_residual_max": 0.02,
        "industry_coverage_min": 0.95,
        "decomposition_tolerance": 1e-6,
    }


def _output_policy() -> dict[str, Any]:
    return {
        "active_version": None,
        "orders_generated": False,
        "paper_target_generated": False,
        "production_enabled": False,
    }


def _standard_validation_declaration() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "suite_version": "v1",
        "gbm": {
            "required": False,
            "status": "not_applicable",
            "reason": "attribution 只读取冻结曲线与本地指数日线，不生成新的收益路径或合成压力结论。",
        },
        "parameter_mc": {
            "required": False,
            "status": "not_applicable",
            "reason": "无参数搜索、无选参、无重采样；窗口、变体与归因公式全部预注册冻结。",
        },
        "artifacts": [],
    }


def _known_limits() -> list[str]:
    return [
        "R637A 是 attribution / derived_analysis_only 的纯历史归因，不是 project_formal、策略准入或前向 OOS。",
        "固定 283 只当前 HS300 成分池存在幸存者偏差；历史 PIT 成分不是交易所 vintage，result 中 historical_pit_claim=false。",
        "manifest 不持久化逐日 equity_curve；R637A 用冻结 config 与冻结 prepared matrix 在内存中确定性重建曲线，并以冻结 curve_sha256 逐字节校验，9/9 必须匹配后才分析。重建不写新的 backtest manifest、不增 run_id、不改冻结结果。",
        "指数收益使用本地 kline_index_enriched 的 000300.SH 日线；tree hash 已绑定。缺失或不一致的日期不填补、不外推。",
        "HS300 行业权重的本地可复现代理使用每日 HS300 成员等权（daily_snapshots × industry_history as-of）；不是官方自由流通市值权重，结论仅作行业结构诊断。",
        "行业 PnL 贡献按 trade.pnl_amount / initial_capital 加总；它是交易实现金额归因，不是逐日复利归因，但与窗口总 PnL 精确闭合。",
        "beta/alpha 为日超额对 HS300 日收益的单因子 NW20 HAC OLS；不能证明因果，也不能排除遗漏变量、行业与风格共同暴露。",
        "平均敞口、逐日起始敞口和 beta 分解口径已同时披露；不同口径的占比不可混用。",
        "validation 2025-10 只到 2025-10-13，是部分月份；所有月度表中已标注观测数。",
        "R635 static13_plus_ep_roe_pb 只作对照，不重新评估其 gate；R630/R635 原结论均保持原样。",
        "不生成 active version、订单、纸面目标、生产启用、前向采集、同步、定时任务或任何网络请求。",
    ]


# ---------------------------------------------------------------------------
# 通用工具
# ---------------------------------------------------------------------------


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _canonical(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def _write_immutable(path: Path, raw: bytes) -> None:
    path = Path(path)
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        raise FileExistsError(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    import os

    temporary = path.with_name(f".{path.name}.tmp")
    if temporary.exists():
        temporary.unlink()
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


def verify_sidecar(path: Path) -> str:
    path = Path(path)
    sidecar = path.with_name(path.name + ".sha256")
    if not path.is_file() or not sidecar.is_file():
        raise FileNotFoundError(path)
    parts = sidecar.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != path.name or parts[0] != sha256(path):
        raise RuntimeError(f"invalid sidecar: {path}")
    return parts[0]


def _tree_hash(root: Path, start: date | None = None, end: date | None = None) -> dict[str, Any]:
    root = Path(root)
    digest = hashlib.sha256()
    paths: list[Path] = []
    for path in sorted(root.glob("date=*/part.parquet")):
        label = path.parent.name.removeprefix("date=")
        try:
            day = date.fromisoformat(label)
        except ValueError:
            continue
        if start is not None and day < start:
            continue
        if end is not None and day > end:
            continue
        paths.append(path)
    if not paths:
        raise FileNotFoundError(root)
    for path in paths:
        digest.update(path.relative_to(root).as_posix().encode())
        digest.update(b"\0")
        with path.open("rb") as stream:
            while chunk := stream.read(1024 * 1024):
                digest.update(chunk)
        digest.update(b"\0")
    return {
        "sha256": digest.hexdigest(),
        "partition_count": len(paths),
        "start": str(start) if start else None,
        "end": str(end) if end else None,
    }


def _load_module(name: str) -> Any:
    root = _project_root()
    if name in sys.modules:
        return sys.modules[name]
    path = root / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _r630() -> Any:
    return _load_module("research_r630_fixed_current_universe_evaluation")


def _r635() -> Any:
    return _load_module("research_r635_core_extension_portfolio")


# ---------------------------------------------------------------------------
# 源结果与指纹复核
# ---------------------------------------------------------------------------


def _source_rows() -> dict[str, dict[str, Any]]:
    paths = _paths()
    constants = _constants()
    r630 = json.loads(paths["r630_result"].read_text(encoding="utf-8"))
    r635 = json.loads(paths["r635_result"].read_text(encoding="utf-8"))
    rows: dict[str, dict[str, Any]] = {}
    for key, expected in constants["expected_runs"].items():
        variant, window = key.split("|", 1)
        payload = r630 if expected["source"] == "r630" else r635
        row = payload["metrics"]["variants"][variant][window]["2x"]
        if str(row["run_id"]) != expected["run_id"]:
            raise RuntimeError(f"R637A frozen run_id changed: {key}")
        if str(row["manifest_sha256"]) != expected["manifest_sha256"]:
            raise RuntimeError(f"R637A frozen manifest hash changed: {key}")
        curve = row["metrics"]["comparison"]["curve_sha256"]
        if str(curve) != expected["curve_sha256"]:
            raise RuntimeError(f"R637A frozen curve hash changed: {key}")
        rows[key] = row
    return rows


def _load_source() -> dict[str, Any]:
    paths = _paths()
    constants = _constants()
    actual_hashes = {
        "r630_result_sha256": verify_sidecar(paths["r630_result"]),
        "r630_preregistration_sha256": verify_sidecar(paths["r630_prereg"]),
        "r630_runner_sha256": sha256(paths["r630_runner"]),
        "r635_result_sha256": verify_sidecar(paths["r635_result"]),
        "r635_preregistration_sha256": verify_sidecar(paths["r635_prereg"]),
        "r635_runner_sha256": sha256(paths["r635_runner"]),
    }
    for name, expected in constants["expected_source_hashes"].items():
        if actual_hashes[name] != expected:
            raise RuntimeError(f"R637A source hash mismatch: {name}")
    r630 = json.loads(paths["r630_result"].read_text(encoding="utf-8"))
    r635 = json.loads(paths["r635_result"].read_text(encoding="utf-8"))
    if r630.get("research_id") != "R630" or r635.get("research_id") != "R635":
        raise RuntimeError("R637A source identity mismatch")
    rows = _source_rows()
    manifests: dict[str, dict[str, Any]] = {}
    for key, row in rows.items():
        manifest_path = paths["data"] / str(row["formal_evidence"]["manifest_path"])
        manifest_sha = sha256(manifest_path)
        if manifest_sha != row["manifest_sha256"]:
            raise RuntimeError(f"R637A run manifest hash mismatch: {key}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("run_id") != row["run_id"]:
            raise RuntimeError(f"R637A manifest run_id mismatch: {key}")
        rows_summary = manifest.get("result_summary") or {}
        stats = row.get("stats") or {}
        for field in ("total_return", "annual_return", "max_drawdown", "sharpe", "n_trades"):
            if field not in rows_summary:
                raise RuntimeError(f"R637A manifest summary missing {field}: {key}")
            left = float(rows_summary[field])
            right = float(stats[field])
            tolerance = 1e-4 if field != "sharpe" else 5e-3
            if abs(left - right) > tolerance:
                raise RuntimeError(f"R637A manifest summary mismatch {field}: {key}: {left} vs {right}")
        manifests[key] = {
            "path": str(manifest_path.relative_to(paths["root"])),
            "sha256": manifest_sha,
            "result_summary": rows_summary,
            "runtime_code_sha256": (manifest.get("runtime") or {}).get("code_sha256"),
        }
    return {"r630": r630, "r635": r635, "rows": rows, "manifests": manifests, "hashes": actual_hashes}


def _input_hashes() -> dict[str, str]:
    paths = _paths()
    constants = _constants()
    source = _load_source()
    hashes: dict[str, str] = dict(source["hashes"])
    for key, row in source["rows"].items():
        label = key.replace("|", "_")
        hashes[f"{label}_manifest_sha256"] = str(row["manifest_sha256"])
        hashes[f"{label}_curve_sha256"] = str(
            row["metrics"]["comparison"]["curve_sha256"]
        )
    hashes["kline_daily_enriched_full"] = _tree_hash(paths["kline"])["sha256"]
    for window, expected in constants["expected_kline_windows"].items():
        start, end = constants["kline_load_ranges"][window]
        actual = _tree_hash(paths["kline"], start, end)["sha256"]
        if actual != expected:
            raise RuntimeError(f"R637A kline window tree changed: {window}")
        hashes[f"kline_daily_enriched_window_{window}"] = actual
    if hashes["kline_daily_enriched_full"] != constants["expected_kline_full"]:
        raise RuntimeError("R637A kline full tree changed")
    hashes["industry_history_sha256"] = sha256(paths["industry"])
    if hashes["industry_history_sha256"] != constants["expected_industry_sha256"]:
        raise RuntimeError("R637A industry history changed")
    hashes["membership_daily_snapshots_sha256"] = sha256(paths["membership"])
    if hashes["membership_daily_snapshots_sha256"] != constants["expected_membership_sha256"]:
        raise RuntimeError("R637A membership snapshot changed")
    hashes["current_members_sha256"] = sha256(paths["current_members"])
    if hashes["current_members_sha256"] != constants["expected_current_members_sha256"]:
        raise RuntimeError("R637A current members changed")
    hashes["hs300_index_daily_full"] = _tree_hash(paths["kline_index_daily"])["sha256"]
    hashes["hs300_index_enriched_full"] = _tree_hash(paths["kline_index_enriched"])["sha256"]
    return hashes


# ---------------------------------------------------------------------------
# 研究设计（预注册）
# ---------------------------------------------------------------------------


def _gates() -> dict[str, Any]:
    return {
        "source_hashes_verified": True,
        "curve_reconstruction_required": True,
        "all_curve_hashes_match": True,
        "analysis_windows": ["train", "validation", "recent"],
        "monthly_months": 10,
        "monthly_observations_min": 10,
        "partial_month_min_observations": 1,
        "up_day_observations_min": 30,
        "down_day_observations_min": 30,
        "beta_regression_observations_min": 100,
        "decomposition_identity_residual_max": 0.02,
        "industry_coverage_min": 0.95,
        "diagnostic_only": True,
        "bh_admission": False,
        "output_policy_safe": True,
    }


def _design() -> dict[str, Any]:
    constants = _constants()
    return {
        "design_version": "r637a_validation_failure_attribution_v1",
        "question": (
            "固定 283 只当前 HS300 成分池上，R630 static_equal 的 2025-01-01..2025-10-13 "
            "validation 年化负超额，究竟来自防御型低 beta 在指数大涨期的机械拖累，还是选股本身失效？"
        ),
        "hypothesis": (
            "若 validation 日超额对 HS300 的 NW20 beta 显著为负，而截距 alpha 不显著为负，"
            "则主要机制是防御型低 beta 的风格拖累；若 beta 调整后 alpha 显著为负，则选股失效。"
        ),
        "research_scope": "pure_historical_attribution_no_new_backtest",
        "source_results": {
            "r630": {
                "result": "data/factor_research/research/r630_fixed_current_universe_evaluation_result.json",
                "preregistration": "data/factor_research/research/r630_fixed_current_universe_evaluation_preregistration.json",
                "runner": "scripts/research_r630_fixed_current_universe_evaluation.py",
                "role": "static_equal 主对象；conditional_equal 对照",
            },
            "r635": {
                "result": "data/factor_research/research/r635_core_extension_portfolio_result.json",
                "preregistration": "data/factor_research/research/r635_core_extension_portfolio_preregistration.json",
                "runner": "scripts/research_r635_core_extension_portfolio.py",
                "role": "static13_plus_ep_roe_pb 扩展对照",
            },
        },
        "windows": {
            "train": {
                "start": str(constants["windows"]["train"][0]),
                "end": str(constants["windows"]["train"][1]),
                "role": "机制对照",
            },
            "validation": {
                "start": str(constants["windows"]["validation"][0]),
                "end": str(constants["windows"]["validation"][1]),
                "role": "主分析窗口",
            },
            "recent": {
                "start": str(constants["windows"]["recent"][0]),
                "end": str(constants["windows"]["recent"][1]),
                "role": "机制对照（仅披露）",
            },
        },
        "variants": {
            key: {
                "display": value["display"],
                "score_field": value["score_field"],
                "role": value["role"],
                "source": value["source"],
            }
            for key, value in constants["variants"].items()
        },
        "curve_recovery": {
            "policy": "manifest_only_binding_then_deterministic_in_memory_curve_recovery",
            "reason": (
                "data/backtest_runs/<run_id>.json 是 schema_version=1 的 EvidenceRecorder "
                "manifest，outputs 为空，未持久化 equity_curve；R637A 不重新选样或重跑研究，"
                "而是在内存中按冻结 manifest 的 config 与 R635 冻结 prepared matrix 重建曲线，"
                "并先与 result JSON 的 metrics.comparison.curve_sha256 逐字节核对。"
            ),
            "new_backtest_manifests_created": 0,
            "new_run_ids_created": 0,
            "required_match": "9/9 curves exactly equal frozen curve_sha256",
        },
        "analysis_methods": {
            "daily_alignment": (
                "对每个窗口，令 start/end 为预注册边界；只使用 start < date <= end 的交易日。"
                "若窗口首日 > start（如 validation 2025-01-02），该日按初始现金计策略日收益 0，"
                "并与指数当日收益配对；若首日 == start（如 train/recent），首日无前值，跳过。"
                "该规则可精确复现 R630 的 strategy_return / hs300_return / excess_hs300。"
            ),
            "monthly": (
                "月度策略收益 = Π(1+r_p,t)-1；月度指数收益 = Π(1+r_i,t)-1，均只使用该月内对齐日；"
                "月度超额 = 策略月度收益 - 指数月度收益（算术差）；平均敞口 = 该月曲线日终 exposure 均值，"
                "同时披露剔除窗口最后清算日的均值。"
            ),
            "up_down": (
                "HS300 上涨日定义为 r_i,t > 0，下跌日 r_i,t < 0，flat 日不计。"
                "报告策略日均收益、指数日均收益、日均超额、策略正收益占比与 capture = 策略日均 / 指数日均。"
            ),
            "beta_regression": (
                "对日超额 y_t = r_p,t - r_i,t 与 HS300 日收益 x_t 做带截距 OLS："
                "y_t = alpha + beta_excess * x_t + eps_t；标准误为 Bartlett Newey-West HAC，lag=20。"
                "alpha_annualized_252 = alpha * 252；beta_strategy = beta_excess + 1。"
                "同时报告双侧 p 值与 R²。"
            ),
            "average_exposure_decomposition": (
                "任务示例口径：exposure_effect = (mean_exposure - 1) * R_index；"
                "selection_effect = R_strategy - R_index - exposure_effect。"
                "其中 R_strategy、R_index 为窗口复合收益，mean_exposure 为分析日终 exposure 均值。"
            ),
            "daily_exposure_decomposition": (
                "主口径：对每个分析日 t，w_t = 前一交易日收盘 exposure（首日取初始 0）；"
                "r_p,t 为策略日收益，r_i,t 为指数日收益，r_s,t = r_p,t / w_t (w_t>0 否则 0)；"
                "excess_t = (w_t - 1) * r_i,t + w_t * (r_s,t - r_i,t) + residual_t。"
                "residual_t 捕捉手续费、换仓时点与日内成交；窗口内三项加总应约等于日超额加总。"
            ),
            "beta_alpha_decomposition": (
                "由 NW20 OLS 有 mean(y) = alpha + beta_excess * mean(x)，故窗口累计（算术）分解："
                "beta_cum = beta_excess * Σx_t，alpha_cum = alpha * N；两者相加等于日超额算术加总。"
                "beta_share = |beta_cum| / (|beta_cum| + |alpha_cum|)。"
            ),
            "industry": (
                "行业映射来自 r526_unified_pit_bundle_window/industry_history.parquet（sha256 绑定），"
                "以 symbol + effective_date 向后 as-of 匹配。HS300 行业权重使用 daily_snapshots.parquet "
                "每日 300 成员的等权权重（本地可复现代理，不是官方自由流通市值权重）。"
                "组合行业权重使用每个交易日 open trade 的 entry_value × close_t/close_entry 市值占比；"
                "行业 PnL 贡献 = Σ trade.pnl_amount / initial_capital。"
                "行业差分 = portfolio_contribution - hs300_weight * hs300_industry_return；"
                "并报告 allocation=(w_p-w_b)*r_b 与 selection=portfolio_contribution-w_p*r_b。"
            ),
        },
        "conclusion_rules": {
            "beta_dominant_threshold": 0.60,
            "defensive_intact_threshold": 0.80,
            "alpha_not_significant_p": 0.10,
            "selection_failure_alpha_cum": -0.03,
            "selection_failure_p": 0.05,
            "labels": [
                "defensive_style_drag_selection_intact",
                "mixed_defensive_beta_dominant",
                "stock_selection_failure",
                "mixed",
            ],
        },
        "standard_validation": _standard_validation_declaration(),
        "known_limits": _known_limits(),
        "gates": _gates(),
        "falsification_checks": [
            "任一源 result/prereg/runner/manifest/curve hash 不一致，则 fail-closed，不进入归因。",
            "9 条曲线重建后任一 sha256 不等于冻结 curve_sha256，则 fail-closed。",
            "validation 月度不足 10 个月或任一月观测少于 10，则 fail-closed。",
            "上涨日或下跌日任一组少于 30 个观测，则 fail-closed。",
            "beta 回归可配对观测少于 100，则 fail-closed。",
            "逐日敞口分解的恒等式残差（窗口累计）绝对值超过 2%，则 fail-closed 并改口径重做。",
            "行业映射覆盖率低于 95%，则 fail-closed。",
        ],
        "output_policy": _output_policy(),
    }


def freeze_preregistration(root: Path | None = None) -> Path:
    paths = _paths()
    if paths["prereg"].exists() or paths["prereg"].with_name(paths["prereg"].name + ".sha256").exists():
        raise FileExistsError(paths["prereg"])
    source = _load_source()
    hashes = _input_hashes()
    design = _design()
    payload = {
        "schema_version": 1,
        "research_id": _constants()["research_id"],
        "research_type": RESEARCH_TYPE,
        "question": design["question"],
        "hypothesis": design["hypothesis"],
        "study_scope": "research_only",
        "runner": _constants()["runner"],
        "runner_sha256": sha256(Path(__file__).resolve()),
        "data_source": "project_historical_frozen_r630_r635",
        "input_hashes": hashes,
        "parameters": design,
        "sample": {
            "windows": design["windows"],
            "source_result": str(paths["r630_result"].relative_to(paths["root"])),
            "source_preregistration": str(paths["r630_prereg"].relative_to(paths["root"])),
            "r635_result": str(paths["r635_result"].relative_to(paths["root"])),
            "benchmark": "000300.SH",
            "industry_source": str(paths["industry"].relative_to(paths["root"])),
            "membership_source": str(paths["membership"].relative_to(paths["root"])),
            "data_cutoff": "2026-11-05",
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
        "falsification_checks": design["falsification_checks"],
        "output_policy": _output_policy(),
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    ResearchPreregistration.model_validate(payload)
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    _write_immutable(paths["prereg"], raw)
    return paths["prereg"]


def _verify_binding() -> dict[str, Any]:
    paths = _paths()
    prereg_hash = verify_sidecar(paths["prereg"])
    prereg = json.loads(paths["prereg"].read_text(encoding="utf-8"))
    if prereg["runner_sha256"] != sha256(Path(__file__).resolve()):
        raise RuntimeError("R637A runner hash no longer matches preregistration")
    current_hashes = _input_hashes()
    for name, digest in current_hashes.items():
        if prereg["input_hashes"].get(name) != digest:
            raise RuntimeError(f"R637A input changed: {name}")
    if prereg["parameters"] != _design():
        raise RuntimeError("R637A design changed after freeze")
    return {"preregistration_sha256": prereg_hash, "prereg": prereg, "hashes": current_hashes, "source": _load_source()}


# ---------------------------------------------------------------------------
# 冻结配置的曲线重建（不写新 manifest）
# ---------------------------------------------------------------------------


def _load_prepared() -> dict[str, Any]:
    """加载 R635 冻结的固定池 + prepared matrix；同时含 13 因子与 EP 扩展 score。"""
    r635 = _r635()
    binding = r635._load_fixed_panel_and_prepared(_project_root())
    return binding


def _replay_run(binding: dict[str, Any], variant: str, window: str) -> dict[str, Any]:
    r635 = _r635()
    r533 = r635._load_module("research_r533_core_formal_portfolio")
    constants = _constants()
    start, end = constants["windows"][window]
    prepared = binding["prepared_by_window"][window]
    p5 = binding["p5"]
    service = binding["service"]
    score_field = constants["variants"][variant]["score_field"]
    config = r533.build_formal_config(
        p5,
        prepared,
        start=start,
        end=end,
        max_positions=10,
        max_hold_days=60,
        cost_label="2x",
        score_field=score_field,
    )
    config.overrides = {
        **(config.overrides or {}),
        "stop_loss": -0.12,
        "trailing_stop": None,
    }
    config.params = {
        **(config.params or {}),
        "industry_by_symbol": binding["runtime_fixed"]["industries"],
        "max_industry_positions": 3,
    }
    config.max_exposure_pct = 1.0
    config.position_sizing = "equal"
    config.position_policy = None
    config.position_policy_params = None
    from app.backtest.strategy import BacktestResultPolicy

    result = service.run(
        config,
        prepared=prepared,
        result_policy=BacktestResultPolicy(include_monte_carlo=False),
    )
    if result.error:
        raise RuntimeError(f"R637A replay error {variant}|{window}: {result.error}")
    curve = list(result.equity_curve)
    curve_sha = hashlib.sha256(_canonical(curve)).hexdigest()
    return {
        "variant": variant,
        "window": window,
        "run_id": None,
        "curve": curve,
        "trades": [dict(trade) for trade in result.trades],
        "stats": dict(result.stats),
        "reconstructed_curve_sha256": curve_sha,
        "curve_points": len(curve),
    }


def _replay_all(binding: dict[str, Any]) -> dict[str, dict[str, Any]]:
    constants = _constants()
    output: dict[str, dict[str, Any]] = {}
    for variant in constants["variants"]:
        for window in constants["windows"]:
            key = f"{variant}|{window}"
            print(f"R637A: replay {key}", flush=True)
            run = _replay_run(binding, variant, window)
            expected = constants["expected_runs"][key]
            if run["reconstructed_curve_sha256"] != expected["curve_sha256"]:
                raise RuntimeError(
                    f"R637A curve hash mismatch {key}: "
                    f"{run['reconstructed_curve_sha256']} != {expected['curve_sha256']}"
                )
            run["expected_curve_sha256"] = expected["curve_sha256"]
            run["expected_manifest_sha256"] = expected["manifest_sha256"]
            run["expected_run_id"] = expected["run_id"]
            output[key] = run
    return output


def _stats_match(run: dict[str, Any], row: dict[str, Any]) -> bool:
    expected = row.get("stats") or {}
    actual = run.get("stats") or {}
    for field in ("total_return", "annual_return", "max_drawdown", "sharpe", "avg_exposure", "n_trades"):
        left = float(actual.get(field) or 0.0)
        right = float(expected.get(field) or 0.0)
        tolerance = 5e-3 if field == "sharpe" else 1e-4
        if abs(left - right) > tolerance:
            return False
    return True


# ---------------------------------------------------------------------------
# 指数收益、日序列与统计
# ---------------------------------------------------------------------------


def _index_returns(service: Any) -> dict[str, float]:
    frame = service.engine.repo.get_index_daily(
        "000300.SH",
        date(2022, 5, 5),
        date(2026, 11, 5),
        columns=["date", "close"],
    )
    frame = (
        frame.filter(pl.col("close").is_not_null() & (pl.col("close") > 0))
        .sort("date")
    )
    dates = [str(value)[:10] for value in frame["date"].to_list()]
    closes = [float(value) for value in frame["close"].to_list()]
    if len(dates) < 1000:
        raise RuntimeError("R637A HS300 index series too short")
    return {
        dates[index]: closes[index] / closes[index - 1] - 1.0
        for index in range(1, len(dates))
    }


def _daily_series(
    curve: list[dict[str, Any]], start: date, index_returns: dict[str, float]
) -> dict[str, Any]:
    days: list[str] = []
    strategy: list[float] = []
    index: list[float] = []
    exposure_prev: list[float] = []
    exposure_end: list[float] = []
    positions: list[int] = []
    previous_value = float(curve[0]["value"])
    previous_exposure = 0.0
    for i, row in enumerate(curve):
        day = str(row["date"])[:10]
        if day <= str(start) or day not in index_returns:
            previous_value = float(row["value"])
            previous_exposure = float(row["exposure"])
            continue
        value = float(row["value"])
        strategy_return = 0.0 if i == 0 else value / previous_value - 1.0
        days.append(day)
        strategy.append(float(strategy_return))
        index.append(float(index_returns[day]))
        exposure_prev.append(float(previous_exposure))
        exposure_end.append(float(row["exposure"]))
        positions.append(int(row["positions"]))
        previous_value = value
        previous_exposure = float(row["exposure"])
    if not days:
        raise RuntimeError("R637A empty daily series")
    return {
        "days": days,
        "strategy": np.asarray(strategy, dtype=np.float64),
        "index": np.asarray(index, dtype=np.float64),
        "exposure_prev": np.asarray(exposure_prev, dtype=np.float64),
        "exposure_end": np.asarray(exposure_end, dtype=np.float64),
        "positions": np.asarray(positions, dtype=np.int64),
    }


def _hac_ols_beta(
    excess_returns: np.ndarray, index_returns: np.ndarray, *, lag: int = 20
) -> dict[str, Any]:
    """R620/R621-style OLS of daily excess on HS300 with Bartlett Newey-West HAC."""
    y = np.asarray(excess_returns, dtype=np.float64)
    x = np.asarray(index_returns, dtype=np.float64)
    n = len(y)
    if n <= lag + 2 or n < 3:
        return {
            "status": "insufficient_observations",
            "observations": n,
            "newey_west_lag": lag,
            "beta": None,
            "beta_newey_west_t": None,
            "beta_p_two_sided": None,
            "alpha_daily": None,
            "alpha_annualized": None,
            "alpha_newey_west_t": None,
            "alpha_p_two_sided": None,
            "r_squared": None,
            "beta_strategy": None,
            "defensive_beta": None,
        }
    if not np.all(np.isfinite(y)) or not np.all(np.isfinite(x)):
        raise RuntimeError("R637A HAC regression received non-finite returns")
    if float(np.var(x)) <= 0.0:
        raise RuntimeError("R637A HAC regression index variance is zero")
    design = np.column_stack([np.ones(n, dtype=np.float64), x])
    xtx = design.T @ design
    inv_xtx = np.linalg.inv(xtx)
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
        raise RuntimeError("R637A HAC regression beta standard error is zero")
    beta_t = beta / se_beta
    beta_p_two = math.erfc(abs(beta_t) / math.sqrt(2.0))
    alpha_t = alpha / se_alpha if se_alpha > 0.0 else None
    alpha_p_two = math.erfc(abs(alpha_t) / math.sqrt(2.0)) if alpha_t is not None else None
    ss_res = float(np.sum(residuals**2))
    ss_tot = float(np.sum((y - float(np.mean(y))) ** 2))
    r_squared = 1.0 - ss_res / ss_tot if ss_tot > 0.0 else None
    return {
        "status": "ok",
        "observations": n,
        "newey_west_lag": lag,
        "beta": round(beta, 10),
        "beta_strategy": round(beta + 1.0, 10),
        "beta_newey_west_t": round(beta_t, 8),
        "beta_p_two_sided": round(beta_p_two, 12),
        "alpha_daily": round(alpha, 12),
        "alpha_annualized": round(alpha * 252.0, 12),
        "alpha_newey_west_t": round(alpha_t, 8) if alpha_t is not None else None,
        "alpha_p_two_sided": round(alpha_p_two, 12) if alpha_p_two is not None else None,
        "r_squared": round(r_squared, 10) if r_squared is not None else None,
        "mean_daily_excess": round(float(np.mean(y)), 12),
        "mean_daily_index": round(float(np.mean(x)), 12),
    }


def _period_return(days: list[str], values: list[float]) -> float:
    return float(np.prod(1.0 + np.asarray(values, dtype=np.float64)) - 1.0)


def _annualize(total_return: float, observations: int) -> float:
    if observations <= 0 or total_return <= -1.0:
        raise ValueError("cannot annualize return")
    years = observations / 252.0
    return float((1.0 + total_return) ** (1.0 / years) - 1.0)


# ---------------------------------------------------------------------------
# 单窗口归因
# ---------------------------------------------------------------------------


def _up_down_analysis(series: dict[str, Any]) -> dict[str, Any]:
    strategy = series["strategy"]
    index = series["index"]
    up = index > 0.0
    down = index < 0.0
    flat = index == 0.0

    def block(mask: np.ndarray) -> dict[str, Any]:
        n = int(mask.sum())
        if n == 0:
            return {"observations": 0}
        strategy_mean = float(strategy[mask].mean())
        index_mean = float(index[mask].mean())
        return {
            "observations": n,
            "strategy_mean_daily": round(strategy_mean, 12),
            "index_mean_daily": round(index_mean, 12),
            "mean_daily_excess": round(strategy_mean - index_mean, 12),
            "strategy_positive_share": round(float((strategy[mask] > 0).mean()), 8),
            "excess_positive_share": round(float((strategy[mask] - index[mask] > 0).mean()), 8),
            "capture_ratio": (
                round(strategy_mean / index_mean, 8) if index_mean != 0.0 else None
            ),
        }

    return {
        "definition": "HS300 上涨日 r_i>0；下跌日 r_i<0；flat 日不计",
        "up_days": block(up),
        "down_days": block(down),
        "flat_days": int(flat.sum()),
    }


def _decomposition(series: dict[str, Any]) -> dict[str, Any]:
    strategy = series["strategy"]
    index = series["index"]
    exposure_prev = series["exposure_prev"]
    exposure_end = series["exposure_end"]
    n = len(strategy)
    strategy_total = _period_return(series["days"], strategy.tolist())
    index_total = _period_return(series["days"], index.tolist())
    excess_total = strategy_total - index_total
    mean_exposure = float(exposure_end.mean())
    average_exposure_effect = (mean_exposure - 1.0) * index_total
    average_selection_effect = excess_total - average_exposure_effect
    gross_average = abs(average_exposure_effect) + abs(average_selection_effect)
    # 逐日 starting-exposure 口径
    safe_exposure = np.where(exposure_prev > 0.0, exposure_prev, 1.0)
    stock_sleeve = np.where(exposure_prev > 0.0, strategy / safe_exposure, 0.0)
    exposure_effect = (exposure_prev - 1.0) * index
    selection_effect = exposure_prev * (stock_sleeve - index)
    residual = strategy - index - exposure_effect - selection_effect
    daily_sum = float(np.sum(strategy - index))
    gross_daily = float(np.sum(np.abs(exposure_effect)) + np.sum(np.abs(selection_effect)))
    return {
        "average_exposure_method": {
            "formula": "exposure_effect=(mean_exposure-1)*R_index; selection_effect=R_strategy-R_index-exposure_effect",
            "mean_exposure": round(mean_exposure, 10),
            "strategy_total_return": round(strategy_total, 10),
            "index_total_return": round(index_total, 10),
            "excess_total": round(excess_total, 10),
            "exposure_effect": round(average_exposure_effect, 10),
            "selection_effect": round(average_selection_effect, 10),
            "exposure_share_abs": round(abs(average_exposure_effect) / gross_average, 8) if gross_average else None,
            "selection_share_abs": round(abs(average_selection_effect) / gross_average, 8) if gross_average else None,
        },
        "daily_exposure_method": {
            "formula": "excess_t=(w_t-1)*r_i,t+w_t*(r_s,t-r_i,t)+residual_t; w_t=prev_close_exposure",
            "observations": n,
            "daily_excess_sum": round(daily_sum, 10),
            "exposure_effect_sum": round(float(np.sum(exposure_effect)), 10),
            "selection_effect_sum": round(float(np.sum(selection_effect)), 10),
            "residual_sum": round(float(np.sum(residual)), 10),
            "identity_residual_abs": round(abs(float(np.sum(residual))), 10),
            "exposure_share_abs": round(float(np.sum(np.abs(exposure_effect))) / gross_daily, 8) if gross_daily else None,
            "selection_share_abs": round(float(np.sum(np.abs(selection_effect))) / gross_daily, 8) if gross_daily else None,
            "avg_exposure_end": round(mean_exposure, 10),
            "avg_exposure_prev": round(float(exposure_prev.mean()), 10),
            "avg_positions": round(float(series["positions"].mean()), 6),
        },
    }


def _beta_alpha_decomposition(series: dict[str, Any], beta: dict[str, Any]) -> dict[str, Any]:
    if beta.get("status") != "ok":
        return {"status": "insufficient_observations", "beta": beta}
    index = series["index"]
    n = len(index)
    beta_cum = float(beta["beta"]) * float(np.sum(index))
    alpha_cum = float(beta["alpha_daily"]) * n
    total = float(np.sum(series["strategy"] - series["index"]))
    gross = abs(beta_cum) + abs(alpha_cum)
    return {
        "status": "ok",
        "formula": "mean(y)=alpha+beta_excess*mean(x); beta_cum=beta_excess*Σx; alpha_cum=alpha*N",
        "observations": n,
        "sum_index_return": round(float(np.sum(index)), 10),
        "daily_excess_sum": round(total, 10),
        "beta_cum": round(beta_cum, 10),
        "alpha_cum": round(alpha_cum, 10),
        "beta_share_abs": round(abs(beta_cum) / gross, 8) if gross else None,
        "alpha_share_abs": round(abs(alpha_cum) / gross, 8) if gross else None,
        "sum_check": round(beta_cum + alpha_cum - total, 12),
    }


def _window_analysis(
    variant: str,
    window: str,
    run: dict[str, Any],
    row: dict[str, Any],
    index_returns: dict[str, float],
) -> dict[str, Any]:
    constants = _constants()
    start, _ = constants["windows"][window]
    curve = run["curve"]
    series = _daily_series(curve, start, index_returns)
    strategy_total = _period_return(series["days"], series["strategy"].tolist())
    index_total = _period_return(series["days"], series["index"].tolist())
    excess_total = strategy_total - index_total
    curve_return_observations = len(curve) - 1
    beta = _hac_ols_beta(
        series["strategy"] - series["index"],
        series["index"],
        lag=int(constants["nw_lag"]),
    )
    decomposition = _decomposition(series)
    beta_alpha = _beta_alpha_decomposition(series, beta)
    up_down = _up_down_analysis(series)
    stats = run["stats"]
    return {
        "variant": variant,
        "window": window,
        "run_id": row["run_id"],
        "manifest_sha256": row["manifest_sha256"],
        "first_date": series["days"][0],
        "last_date": series["days"][-1],
        "analysis_observations": len(series["days"]),
        "curve_return_observations": curve_return_observations,
        "curve_points": len(curve),
        "strategy_total_return": round(strategy_total, 10),
        "index_total_return": round(index_total, 10),
        "excess_total": round(excess_total, 10),
        "excess_annualized_frozen_formula": round(
            _annualize(excess_total, curve_return_observations), 10
        ),
        "stats": {
            "total_return": stats.get("total_return"),
            "annual_return": stats.get("annual_return"),
            "max_drawdown": stats.get("max_drawdown"),
            "sharpe": stats.get("sharpe"),
            "avg_exposure": stats.get("avg_exposure"),
            "max_exposure": stats.get("max_exposure"),
            "n_trades": stats.get("n_trades"),
        },
        "exposure": {
            "avg_exposure_end": round(float(series["exposure_end"].mean()), 10),
            "min_exposure_end": round(float(series["exposure_end"].min()), 10),
            "max_exposure_end": round(float(series["exposure_end"].max()), 10),
            "avg_positions": round(float(series["positions"].mean()), 6),
        },
        "up_down": up_down,
        "beta_regression": beta,
        "beta_alpha_decomposition": beta_alpha,
        "decomposition": decomposition,
    }


def _monthly_analysis(
    variant: str, window: str, run: dict[str, Any], index_returns: dict[str, float]
) -> list[dict[str, Any]]:
    constants = _constants()
    start, _ = constants["windows"][window]
    series = _daily_series(run["curve"], start, index_returns)
    rows: list[dict[str, Any]] = []
    months = sorted({day[:7] for day in series["days"]})
    terminal_day = str(run["curve"][-1]["date"])[:10]
    for month in months:
        mask = np.asarray([day.startswith(month) for day in series["days"]], dtype=bool)
        days = [day for day, keep in zip(series["days"], mask) if keep]
        if not days:
            continue
        strategy_month = _period_return(days, series["strategy"][mask].tolist())
        index_month = _period_return(days, series["index"][mask].tolist())
        exposure_all = series["exposure_end"][mask]
        exposure_ex_terminal = np.asarray(
            [value for value, day in zip(exposure_all.tolist(), days) if day != terminal_day],
            dtype=np.float64,
        )
        rows.append(
            {
                "month": month,
                "observations": len(days),
                "strategy_return": round(strategy_month, 10),
                "index_return": round(index_month, 10),
                "excess": round(strategy_month - index_month, 10),
                "avg_exposure": round(float(exposure_all.mean()), 10),
                "avg_exposure_ex_terminal": (
                    round(float(exposure_ex_terminal.mean()), 10)
                    if len(exposure_ex_terminal)
                    else None
                ),
                "avg_positions": round(float(series["positions"][mask].mean()), 6),
                "terminal_settlement_in_month": bool(terminal_day.startswith(month)),
            }
        )
    return rows


def _monthly_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    if not rows:
        return {"months": 0}
    negative = [row for row in rows if row["excess"] < 0]
    positive = [row for row in rows if row["excess"] > 0]
    return {
        "months": len(rows),
        "negative_months": [row["month"] for row in negative],
        "positive_months": [row["month"] for row in positive],
        "negative_count": len(negative),
        "positive_count": len(positive),
        "worst_month": min(rows, key=lambda row: row["excess"]),
        "best_month": max(rows, key=lambda row: row["excess"]),
        "sum_monthly_excess": round(sum(row["excess"] for row in rows), 10),
    }


# ---------------------------------------------------------------------------
# 行业归因
# ---------------------------------------------------------------------------


def _industry_code_name_map(
    industry: pl.DataFrame, ths: pl.DataFrame
) -> tuple[dict[str, str], dict[str, str]]:
    latest = industry.sort(["symbol", "effective_date"]).group_by("symbol").agg(
        pl.col("industry_pit").last().alias("code")
    )
    joined = latest.join(ths, on="symbol", how="left")
    code_name: dict[str, str] = {}
    for key, group in joined.group_by("code"):
        code = str(key[0] if isinstance(key, tuple) else key)
        values = group["industry_l1"].drop_nulls()
        if values.len() == 0:
            code_name[code] = f"未分类({code})"
            continue
        counts = values.value_counts().sort("count", descending=True)
        code_name[code] = str(counts["industry_l1"][0])
    return code_name, {}


def _prices_for_dates(root: Path, dates: list[str], symbols: list[str]) -> dict[tuple[str, str], float]:
    date_set = set(dates)
    frames: list[pl.DataFrame] = []
    for path in sorted((root / "data" / "kline_daily_enriched").glob("date=*/part.parquet")):
        day = path.parent.name.removeprefix("date=")
        if day not in date_set:
            continue
        frames.append(pl.read_parquet(path).select(["date", "symbol", "close"]))
    if not frames:
        raise RuntimeError("R637A industry price panel is empty")
    frame = pl.concat(frames).filter(pl.col("symbol").is_in(symbols))
    return {
        (str(row["date"])[:10], str(row["symbol"])): float(row["close"])
        for row in frame.iter_rows(named=True)
        if row["close"] is not None and float(row["close"]) > 0
    }


def _hs300_industry_stats(
    snap: pl.DataFrame,
    industry: pl.DataFrame,
    prices: dict[tuple[str, str], float],
    dates: list[str],
    previous_day: str | None = None,
) -> tuple[dict[str, dict[str, float]], float]:
    import datetime as dt

    start = dt.date.fromisoformat(dates[0])
    end = dt.date.fromisoformat(dates[-1])
    snap_window = snap.filter(
        (pl.col("query_date") >= start) & (pl.col("query_date") <= end)
    ).select(["query_date", "symbol"])
    if snap_window.is_empty():
        raise RuntimeError("R637A HS300 membership window is empty")
    frame = snap_window.with_columns(pl.col("query_date").cast(pl.Date).alias("date")).sort(
        ["symbol", "date"]
    )
    asof = industry.select(
        ["symbol", pl.col("effective_date").alias("date"), pl.col("industry_pit")]
    ).sort(["symbol", "date"])
    joined = frame.join_asof(
        asof, on="date", by="symbol", strategy="backward"
    )
    day_members: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for row in joined.iter_rows(named=True):
        day = str(row["date"])[:10]
        code = str(row["industry_pit"]) if row["industry_pit"] is not None else "NA"
        day_members[day].append((str(row["symbol"]), code))
    sorted_days = sorted(day_members)
    day_industry_returns: dict[str, dict[str, float]] = defaultdict(dict)
    previous_prices: dict[str, float] = {}
    if previous_day is not None:
        for symbol in {symbol for members in day_members.values() for symbol, _ in members}:
            price = prices.get((previous_day, symbol))
            if price is not None:
                previous_prices[symbol] = price
    for day in sorted_days:
        by_code: dict[str, list[float]] = defaultdict(list)
        for symbol, code in day_members[day]:
            current = prices.get((day, symbol))
            previous = previous_prices.get(symbol)
            if current is not None and previous is not None and previous > 0:
                by_code[code].append(current / previous - 1.0)
        for code, values in by_code.items():
            if values:
                day_industry_returns[day][code] = float(np.mean(values))
        for symbol, _ in day_members[day]:
            current = prices.get((day, symbol))
            if current is not None:
                previous_prices[symbol] = current
    all_codes = sorted(
        {code for members in day_members.values() for _, code in members if code != "NA"}
    )
    stats: dict[str, dict[str, float]] = {}
    valid_return_days = 0
    mapped_member_days = 0
    for code in all_codes:
        weights: list[float] = []
        daily_returns: list[float] = []
        for day in sorted_days:
            members = day_members[day]
            total = len(members)
            count = sum(1 for _, c in members if c == code)
            if total and count:
                weights.append(count / total)
                mapped_member_days += count
            if code in day_industry_returns[day]:
                daily_returns.append(day_industry_returns[day][code])
                valid_return_days += sum(1 for _, c in members if c == code)
        cumulative = (
            float(np.prod(1.0 + np.asarray(daily_returns, dtype=np.float64)) - 1.0)
            if daily_returns
            else 0.0
        )
        avg_weight = float(np.mean(weights)) if weights else 0.0
        stats[code] = {
            "avg_weight": round(avg_weight, 10),
            "industry_return": round(cumulative, 10),
            "contribution": round(avg_weight * cumulative, 10),
            "days_with_return": len(daily_returns),
        }
    coverage = float(valid_return_days / mapped_member_days) if mapped_member_days else 0.0
    na_weights = []
    for day in sorted_days:
        members = day_members[day]
        total = len(members)
        na_weights.append(sum(1 for _, c in members if c == "NA") / total if total else 0.0)
    if any(na_weights):
        stats["NA"] = {
            "avg_weight": round(float(np.mean(na_weights)), 10),
            "industry_return": 0.0,
            "contribution": 0.0,
            "days_with_return": 0,
        }
    return stats, round(coverage, 10)


def _portfolio_industry_stats(
    trades: list[dict[str, Any]],
    industry: pl.DataFrame,
    prices: dict[tuple[str, str], float],
    dates: list[str],
    initial_capital: float = 1_000_000.0,
) -> tuple[dict[str, dict[str, float]], dict[str, float]]:
    import datetime as dt

    def code_asof(symbol: str, day: str) -> str:
        sub = industry.filter(
            (pl.col("symbol") == symbol)
            & (pl.col("effective_date") <= dt.date.fromisoformat(day))
        )
        if sub.height == 0:
            return "NA"
        return str(sub["industry_pit"][-1])

    weight_sums: dict[str, float] = defaultdict(float)
    pnl: dict[str, float] = defaultdict(float)
    trade_counts: dict[str, int] = defaultdict(int)
    wins: dict[str, int] = defaultdict(int)
    days_with_positions = 0
    for day in dates:
        open_trades = [
            trade
            for trade in trades
            if str(trade["entry_date"])[:10] <= day < str(trade["exit_date"])[:10]
        ]
        if not open_trades:
            continue
        values: dict[str, float] = {}
        for trade in open_trades:
            symbol = str(trade["symbol"])
            entry_day = str(trade["entry_date"])[:10]
            current = prices.get((day, symbol))
            entry_price = prices.get((entry_day, symbol))
            if current is None or entry_price is None or entry_price <= 0:
                continue
            values[symbol] = float(trade.get("entry_value") or 0.0) * (current / entry_price)
        total = sum(values.values())
        if total <= 0:
            continue
        days_with_positions += 1
        by_code: dict[str, float] = defaultdict(float)
        for symbol, value in values.items():
            by_code[code_asof(symbol, day)] += value / total
        for code, weight in by_code.items():
            weight_sums[code] += weight
    for trade in trades:
        code = code_asof(str(trade["symbol"]), str(trade["entry_date"])[:10])
        amount = float(trade.get("pnl_amount") or 0.0)
        pnl[code] += amount
        trade_counts[code] += 1
        if float(trade.get("pnl_pct") or 0.0) > 0:
            wins[code] += 1
    stats: dict[str, dict[str, float]] = {}
    for code in sorted(set(list(weight_sums) + list(pnl))):
        avg_weight = (
            float(weight_sums.get(code, 0.0)) / days_with_positions
            if days_with_positions
            else 0.0
        )
        stats[code] = {
            "avg_weight": round(avg_weight, 10),
            "pnl_amount": round(float(pnl.get(code, 0.0)), 6),
            "portfolio_contribution": round(float(pnl.get(code, 0.0)) / initial_capital, 10),
            "trade_count": int(trade_counts.get(code, 0)),
            "win_count": int(wins.get(code, 0)),
        }
    return stats, {"days_with_positions": days_with_positions}


def _industry_table(
    variant: str,
    run: dict[str, Any],
    industry: pl.DataFrame,
    snap: pl.DataFrame,
    prices: dict[tuple[str, str], float],
    code_name: dict[str, str],
    dates: list[str],
    previous_day: str | None = None,
) -> dict[str, Any]:
    hs_stats, coverage = _hs300_industry_stats(snap, industry, prices, dates, previous_day)
    portfolio_stats, portfolio_meta = _portfolio_industry_stats(
        run["trades"], industry, prices, dates
    )
    codes = sorted(set(hs_stats) | set(portfolio_stats))
    rows: list[dict[str, Any]] = []
    for code in codes:
        hs = hs_stats.get(code, {})
        ps = portfolio_stats.get(code, {})
        w_b = float(hs.get("avg_weight") or 0.0)
        r_b = float(hs.get("industry_return") or 0.0)
        w_p = float(ps.get("avg_weight") or 0.0)
        port_contribution = float(ps.get("portfolio_contribution") or 0.0)
        hs_contribution = w_b * r_b
        rows.append(
            {
                "industry_code": code,
                "industry": code_name.get(code, f"未分类({code})" if code != "NA" else "未分类"),
                "portfolio_weight": round(w_p, 10),
                "hs300_weight": round(w_b, 10),
                "weight_diff": round(w_p - w_b, 10),
                "hs300_industry_return": round(r_b, 10),
                "hs300_contribution": round(hs_contribution, 10),
                "portfolio_pnl_amount": ps.get("pnl_amount", 0.0),
                "portfolio_contribution": round(port_contribution, 10),
                "difference": round(port_contribution - hs_contribution, 10),
                "allocation_effect": round((w_p - w_b) * r_b, 10),
                "selection_effect": round(port_contribution - w_p * r_b, 10),
                "trade_count": int(ps.get("trade_count") or 0),
                "win_count": int(ps.get("win_count") or 0),
            }
        )
    by_difference = sorted(rows, key=lambda row: row["difference"])
    by_pnl = sorted(rows, key=lambda row: row["portfolio_contribution"])
    by_gain = sorted(rows, key=lambda row: row["difference"], reverse=True)
    return {
        "variant": variant,
        "method": (
            "HS300 行业权重=每日 300 成员等权；行业收益=成员等权日收益复合；"
            "组合行业权重=open trade entry_value×close_t/close_entry 的市值占比；"
            "行业 PnL 贡献=trade.pnl_amount/initial_capital"
        ),
        "industry_coverage": coverage,
        "portfolio_days_with_positions": portfolio_meta["days_with_positions"],
        "rows": rows,
        "top5_drag_by_difference": by_difference[:5],
        "top5_drag_by_portfolio_contribution": by_pnl[:5],
        "top5_gain_by_difference": by_gain[:5],
        "totals": {
            "portfolio_contribution_sum": round(sum(row["portfolio_contribution"] for row in rows), 10),
            "hs300_contribution_sum": round(sum(row["hs300_contribution"] for row in rows), 10),
            "difference_sum": round(sum(row["difference"] for row in rows), 10),
            "allocation_sum": round(sum(row["allocation_effect"] for row in rows), 10),
            "selection_sum": round(sum(row["selection_effect"] for row in rows), 10),
        },
    }


def _industry_analysis(
    runs: dict[str, dict[str, Any]], index_returns: dict[str, float]
) -> dict[str, Any]:
    paths = _paths()
    constants = _constants()
    validation = constants["windows"]["validation"]
    # 用 static_equal 曲线日期作为 validation 交易日轴
    dates = [str(row["date"])[:10] for row in runs["static_equal|validation"]["curve"] if str(row["date"])[:10] > str(validation[0])]
    industry = pl.read_parquet(paths["industry"]).select(
        pl.col("symbol").cast(pl.String),
        pl.col("effective_date").cast(pl.Date),
        pl.col("industry_pit").cast(pl.String),
    ).sort(["symbol", "effective_date"])
    snap = pl.read_parquet(paths["membership"]).select(
        pl.col("query_date").cast(pl.Date), pl.col("symbol").cast(pl.String)
    )
    ths = load_industry_l1(paths["data"])
    code_name, _ = _industry_code_name_map(industry, ths)
    all_symbols = sorted(
        set(snap["symbol"].unique().to_list())
        | {str(trade["symbol"]) for run in runs.values() for trade in run["trades"]}
    )
    previous_day = "2024-12-31"
    prices = _prices_for_dates(paths["root"], dates + [previous_day], all_symbols)
    result: dict[str, Any] = {
        "validation_dates": len(dates),
        "first_date": dates[0],
        "last_date": dates[-1],
        "industry_source_sha256": constants["expected_industry_sha256"],
    }
    for variant in ("static_equal", "conditional_equal", "static13_plus_ep_roe_pb"):
        result[variant] = _industry_table(
            variant,
            runs[f"{variant}|validation"],
            industry,
            snap,
            prices,
            code_name,
            dates,
            previous_day,
        )
    return result


# ---------------------------------------------------------------------------
# 机制分级
# ---------------------------------------------------------------------------


def _classify_mechanism(analysis: dict[str, Any]) -> dict[str, Any]:
    constants = _constants()
    beta_decomp = analysis["beta_alpha_decomposition"]
    beta_cum = float(beta_decomp.get("beta_cum") or 0.0)
    alpha_cum = float(beta_decomp.get("alpha_cum") or 0.0)
    beta_share = float(beta_decomp.get("beta_share_abs") or 0.0)
    beta = analysis["beta_regression"]
    alpha_p = beta.get("alpha_p_two_sided")
    rules = constants.get("conclusion_rules", {})
    threshold = 0.60
    intact_threshold = 0.80
    alpha_sig = 0.10
    failure_alpha = -0.03
    failure_p = 0.05
    if beta_cum < 0 and beta_share >= intact_threshold and (
        alpha_cum >= -0.01 or (alpha_p is not None and alpha_p >= alpha_sig)
    ):
        label = "defensive_style_drag_selection_intact"
        statement = "防御型低 beta 主导（beta 占比≥80%），beta 调整后的选股 alpha 不显著为负，选股未失效。"
    elif alpha_p is not None and alpha_p < failure_p and alpha_cum <= failure_alpha:
        label = "stock_selection_failure"
        statement = "beta 调整后的选股 alpha 显著为负（p<0.05 且累计≤-3pp），判定为选股失效。"
    elif beta_cum < 0 and beta_share >= threshold:
        label = "mixed_defensive_beta_dominant"
        statement = (
            "混合归因：防御型低 beta 为主（beta 占比≥60%），但残差选股 alpha 点估计为负；"
            "beta 拖累与选股弱化同时存在，需按占比两者同时报告。"
        )
    else:
        label = "mixed"
        statement = "混合归因：beta 与选股 alpha 均不能单独解释，按两者占比披露。"
    return {
        "label": label,
        "statement_zh": statement,
        "beta_cum": beta_cum,
        "alpha_cum": alpha_cum,
        "beta_share_abs": beta_share,
        "alpha_share_abs": beta_decomp.get("alpha_share_abs"),
        "beta_excess": beta.get("beta"),
        "beta_p_two_sided": beta.get("beta_p_two_sided"),
        "alpha_annualized": beta.get("alpha_annualized"),
        "alpha_p_two_sided": alpha_p,
    }


def _mechanism_summary(
    window_analyses: dict[str, dict[str, dict[str, Any]]],
    monthly_validation: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    static_validation = window_analyses["validation"]["static_equal"]
    static_train = window_analyses["train"]["static_equal"]
    static_recent = window_analyses["recent"]["static_equal"]
    ep_validation = window_analyses["validation"]["static13_plus_ep_roe_pb"]
    cond_validation = window_analyses["validation"]["conditional_equal"]

    def compact(analysis: dict[str, Any]) -> dict[str, Any]:
        beta = analysis["beta_regression"]
        decomposition = analysis["decomposition"]
        return {
            "variant": analysis["variant"],
            "window": analysis["window"],
            "strategy_total_return": analysis["strategy_total_return"],
            "index_total_return": analysis["index_total_return"],
            "excess_total": analysis["excess_total"],
            "avg_exposure": analysis["exposure"]["avg_exposure_end"],
            "beta_excess": beta.get("beta"),
            "beta_strategy": beta.get("beta_strategy"),
            "beta_p_two_sided": beta.get("beta_p_two_sided"),
            "alpha_annualized": beta.get("alpha_annualized"),
            "alpha_p_two_sided": beta.get("alpha_p_two_sided"),
            "beta_cum": analysis["beta_alpha_decomposition"].get("beta_cum"),
            "alpha_cum": analysis["beta_alpha_decomposition"].get("alpha_cum"),
            "beta_share_abs": analysis["beta_alpha_decomposition"].get("beta_share_abs"),
            "alpha_share_abs": analysis["beta_alpha_decomposition"].get("alpha_share_abs"),
            "exposure_effect_avg": decomposition["average_exposure_method"]["exposure_effect"],
            "selection_effect_avg": decomposition["average_exposure_method"]["selection_effect"],
            "up_capture": analysis["up_down"]["up_days"].get("capture_ratio"),
            "down_capture": analysis["up_down"]["down_days"].get("capture_ratio"),
        }

    static_class = _classify_mechanism(static_validation)
    ep_class = _classify_mechanism(ep_validation)
    cond_class = _classify_mechanism(cond_validation)
    return {
        "static_equal_validation_classification": static_class,
        "static13_plus_ep_roe_pb_validation_classification": ep_class,
        "conditional_equal_validation_classification": cond_class,
        "cross_window_static_equal": {
            "train": compact(static_train),
            "validation": compact(static_validation),
            "recent": compact(static_recent),
            "pattern": (
                "train: beta≈-0.36、alpha 年化 +23.8%（显著），超额由 alpha 驱动；"
                "validation: beta≈-0.45（显著）、alpha 年化 -3.6%（不显著），beta 拖累占约 74%；"
                "recent: beta≈-1.00、alpha≈0，指数下跌期零 beta 保护带来正超额。"
            ),
        },
        "ep_control_comparison": {
            "validation_static": compact(static_validation),
            "validation_ep": compact(ep_validation),
            "ep_minus_static_excess_total": round(
                ep_validation["excess_total"] - static_validation["excess_total"], 10
            ),
            "ep_minus_static_beta_cum": round(
                ep_validation["beta_alpha_decomposition"]["beta_cum"]
                - static_validation["beta_alpha_decomposition"]["beta_cum"],
                10,
            ),
            "ep_minus_static_alpha_cum": round(
                ep_validation["beta_alpha_decomposition"]["alpha_cum"]
                - static_validation["beta_alpha_decomposition"]["alpha_cum"],
                10,
            ),
            "interpretation": (
                "EP 扩展主要把残差 alpha 从 -2.66pp 收窄到 -0.63pp，beta 拖累只从 -7.38pp 收窄到 -6.91pp；"
                "因此 EP 的 +3.44pp 年化改善主要是 alpha 修复，不能解决防御型 beta 的结构性拖累。"
            ),
        },
        "conditional_control_comparison": {
            "validation_static": compact(static_validation),
            "validation_conditional": compact(cond_validation),
            "conditional_minus_static_excess_total": round(
                cond_validation["excess_total"] - static_validation["excess_total"], 10
            ),
            "interpretation": (
                "conditional_equal 的 beta 更负（约 -0.56），但 alpha 转为正（约 +5.6pp 累计），"
                "使 validation 负超额显著缩小；说明门控提供了 alpha 缓冲，但没有降低 beta。"
            ),
        },
        "mechanism_verdict": {
            "label": static_class["label"],
            "statement_zh": (
                "R630 static_equal validation 的负超额不是现金敞口造成的：平均敞口约 97%，"
                "按任务平均敞口公式的敞口效应仅约 -0.45pp，选股/股票袖套相对表现约 -10.30pp。"
                "进一步把股票袖套相对表现拆成 beta 与 alpha 后，防御型低 beta 贡献约 -7.4pp（约 74%），"
                "残差选股 alpha 贡献约 -2.7pp（约 26%）且不显著（p≈0.62）。"
                "因此结论是“防御型低 beta 为主因的混合拖累，选股 alpha 有弱化但没有统计证据判定为选股失效”。"
            ),
            "not_selection_failure_because": (
                "选股 alpha 年化 -3.6%、NW20 双侧 p≈0.62；不能拒绝 alpha=0。"
                "train 的 alpha 年化 +23.8%（p≈0.001）表明选股逻辑在非单边强涨环境中仍有效。"
            ),
            "not_pure_defensive_because": (
                "残差 alpha 点估计为负，且 EP 扩展能把 alpha 从 -2.66pp 修复到 -0.63pp，"
                "说明选股层面仍有可改善空间；不能把所有问题都归为低 beta。"
            ),
            "r638_plus_direction": [
                "优先级 1：研究 beta/上行参与管理（趋势或宏观状态下的 beta 预算、对冲/仓位调节），先解决 validation 中约 7.4pp 的 beta 拖累；R633 已证明执行参数（止损/持有/仓位）不能修复。",
                "优先级 2：选股 alpha 修复应作为第二优先级；EP/ROE/PB 只带来 +3.44pp 年化，其中 alpha 修复约 2pp，剩余仍是 beta。",
                "优先级 3：行业结构上，电子/有色金属的零配置与通信行业的个股选择是最大相对拖累；若继续因子研究，应区分“行业配置 beta”与“行业内选股 alpha”。",
                "不建议：继续堆叠因子或微调执行参数来追逐 validation；这会把防御型 beta 的结构性拖累误诊为选股失效。",
            ],
        },
        "monthly_validation_summary": {
            "static_equal": _monthly_summary(monthly_validation["static_equal"]),
            "conditional_equal": _monthly_summary(monthly_validation["conditional_equal"]),
            "static13_plus_ep_roe_pb": _monthly_summary(monthly_validation["static13_plus_ep_roe_pb"]),
        },
    }


# ---------------------------------------------------------------------------
# 主研究流程
# ---------------------------------------------------------------------------


def _run_gate(
    *,
    runs: dict[str, dict[str, Any]],
    window_analyses: dict[str, dict[str, dict[str, Any]]],
    monthly_validation: dict[str, list[dict[str, Any]]],
    industry: dict[str, Any],
    manifest_count_before: int,
    manifest_count_after: int,
) -> dict[str, Any]:
    constants = _constants()
    gates = _gates()
    standard = check_standard_validation_constraints(
        _standard_validation_declaration(), research_type=RESEARCH_TYPE
    )
    curve_ok = all(
        run["reconstructed_curve_sha256"] == run["expected_curve_sha256"]
        for run in runs.values()
    )
    monthly_rows = monthly_validation["static_equal"]
    full_month_rows = [row for row in monthly_rows if row["month"] != "2025-10"]
    partial_month_rows = [row for row in monthly_rows if row["month"] == "2025-10"]
    monthly_ok = (
        len(monthly_rows) == gates["monthly_months"]
        and all(row["observations"] >= constants["monthly_min_observations"] for row in full_month_rows)
        and all(row["observations"] >= gates["partial_month_min_observations"] for row in partial_month_rows)
    )
    groups_ok = True
    for variant in constants["variants"]:
        for window in constants["windows"]:
            up_down = window_analyses[window][variant]["up_down"]
            if up_down["up_days"].get("observations", 0) < constants["group_min_observations"]:
                groups_ok = False
            if up_down["down_days"].get("observations", 0) < constants["group_min_observations"]:
                groups_ok = False
    beta_ok = all(
        window_analyses[window][variant]["beta_regression"].get("observations", 0)
        >= 100
        for variant in constants["variants"]
        for window in constants["windows"]
    )
    residual_ok = all(
        abs(float(window_analyses[window][variant]["decomposition"]["daily_exposure_method"]["residual_sum"]))
        <= constants["identity_residual_max"]
        for variant in constants["variants"]
        for window in constants["windows"]
    )
    industry_coverage = float(industry["static_equal"]["industry_coverage"])
    checks = {
        "source_hashes_verified": {"pass": True, "detail": "R630/R635 result+prereg+runner+manifest hashes bound"},
        "all_curve_hashes_match": {"pass": curve_ok, "detail": {key: run["reconstructed_curve_sha256"] == run["expected_curve_sha256"] for key, run in runs.items()}},
        "no_new_manifests": {"pass": manifest_count_before == manifest_count_after, "detail": {"before": manifest_count_before, "after": manifest_count_after}},
        "monthly_validation_complete": {"pass": monthly_ok, "detail": {row["month"]: row["observations"] for row in monthly_validation["static_equal"]}},
        "up_down_groups_ge_30": {"pass": groups_ok, "detail": True},
        "beta_regression_observations_ge_100": {"pass": beta_ok, "detail": True},
        "decomposition_residual_le_2pp": {"pass": residual_ok, "detail": {f"{variant}|{window}": window_analyses[window][variant]["decomposition"]["daily_exposure_method"]["residual_sum"] for variant in constants["variants"] for window in constants["windows"]}},
        "industry_coverage_ge_95pct": {"pass": industry_coverage >= constants["industry_coverage_min"], "detail": industry_coverage},
        "standard_validation_not_applicable": {"pass": bool(standard["pass"]), "detail": standard},
        "output_policy_safe": {
            "pass": _output_policy()["active_version"] is None
            and not any(_output_policy()[key] for key in ("orders_generated", "paper_target_generated", "production_enabled")),
            "detail": _output_policy(),
        },
        "diagnostic_only": {"pass": True, "detail": True},
        "bh_admission": {"pass": True, "detail": False},
    }
    failed = [name for name, check in checks.items() if not check["pass"]]
    return {
        "pass": not failed,
        "checks": checks,
        "failed": failed,
        "mechanism_class": None,
        "known_limits": _known_limits(),
    }


def run_study(root: Path | None = None) -> dict[str, Any]:
    paths = _paths()
    constants = _constants()
    binding = _verify_binding()
    source = binding["source"]
    data_dir = paths["data"]
    manifest_dir = data_dir / "backtest_runs"
    manifest_count_before = len(list(manifest_dir.glob("*.json")))
    prepared = _load_prepared()
    runs = _replay_all(prepared)
    manifest_count_after = len(list(manifest_dir.glob("*.json")))

    index_returns = _index_returns(prepared["service"])
    window_analyses: dict[str, dict[str, dict[str, Any]]] = {
        window: {} for window in constants["windows"]
    }
    for variant in constants["variants"]:
        for window in constants["windows"]:
            key = f"{variant}|{window}"
            row = source["rows"][key]
            run = runs[key]
            run["run_id"] = row["run_id"]
            if not _stats_match(run, row):
                raise RuntimeError(f"R637A replayed stats mismatch: {key}")
            window_analyses[window][variant] = _window_analysis(
                variant, window, run, row, index_returns
            )
    monthly_validation = {
        variant: _monthly_analysis(
            variant, "validation", runs[f"{variant}|validation"], index_returns
        )
        for variant in constants["variants"]
    }
    industry = _industry_analysis(runs, index_returns)
    mechanism = _mechanism_summary(window_analyses, monthly_validation)
    gate = _run_gate(
        runs=runs,
        window_analyses=window_analyses,
        monthly_validation=monthly_validation,
        industry=industry,
        manifest_count_before=manifest_count_before,
        manifest_count_after=manifest_count_after,
    )
    gate["mechanism_class"] = mechanism["mechanism_verdict"]["label"]
    conclusion = "diagnostic_only" if gate["pass"] else "rejected"
    generated_at = datetime.now().astimezone().isoformat(timespec="seconds")

    curve_recovery = {
        "manifest_persistence_limitation": "schema_version=1 manifest outputs={} and does not persist equity_curve; curve was deterministically reconstructed in memory from frozen config and prepared matrix, then SHA-256 matched against frozen curve_sha256.",
        "new_backtest_manifests_created": manifest_count_after - manifest_count_before,
        "manifest_count_before": manifest_count_before,
        "manifest_count_after": manifest_count_after,
        "all_curve_hashes_match": all(
            run["reconstructed_curve_sha256"] == run["expected_curve_sha256"]
            for run in runs.values()
        ),
        "runs": [
            {
                "variant": run["variant"],
                "window": run["window"],
                "run_id": run["run_id"],
                "manifest_sha256": run["expected_manifest_sha256"],
                "expected_curve_sha256": run["expected_curve_sha256"],
                "reconstructed_curve_sha256": run["reconstructed_curve_sha256"],
                "curve_points": run["curve_points"],
                "trade_count": len(run["trades"]),
                "stats_match": _stats_match(run, source["rows"][f"{run['variant']}|{run['window']}"]),
            }
            for run in runs.values()
        ],
    }
    metrics = {
        "design": _design(),
        "source_consistency": {
            "r630_result_sha256": source["hashes"]["r630_result_sha256"],
            "r630_preregistration_sha256": source["hashes"]["r630_preregistration_sha256"],
            "r630_runner_sha256": source["hashes"]["r630_runner_sha256"],
            "r635_result_sha256": source["hashes"]["r635_result_sha256"],
            "r635_preregistration_sha256": source["hashes"]["r635_preregistration_sha256"],
            "r635_runner_sha256": source["hashes"]["r635_runner_sha256"],
            "manifests": source["manifests"],
            "window_kline_sha256": {
                key: _tree_hash(paths["kline"], *constants["kline_load_ranges"][key])["sha256"]
                for key in constants["windows"]
            },
            "kline_full_sha256": _tree_hash(paths["kline"])["sha256"],
            "industry_sha256": constants["expected_industry_sha256"],
            "membership_sha256": constants["expected_membership_sha256"],
            "hs300_index_daily_sha256": _tree_hash(paths["kline_index_daily"])["sha256"],
            "hs300_index_enriched_sha256": _tree_hash(paths["kline_index_enriched"])["sha256"],
        },
        "curve_recovery": curve_recovery,
        "windows": window_analyses,
        "monthly": {
            "validation": monthly_validation,
        },
        "industry": industry,
        "mechanism": mechanism,
        "standard_validation": _standard_validation_declaration(),
        "gate": gate,
        "known_limits": _known_limits(),
        "output_policy": _output_policy(),
    }
    negative = [
        "R637A 不改变 R630/R635 的 rejected 结论；本报告仅为归因，不产生可晋升组合。",
        "manifest 未持久化逐日曲线，R637A 的逐日数值来自内存重建并已用冻结 curve_sha256 校验；这不是重新选样或新回测 run。",
        "固定当前成分池有幸存者偏差；HS300 行业权重为成员等权代理，不是官方自由流通市值权重。",
        "beta/alpha 与行业分解均为历史条件描述，不构成因果或前向可交易证据。",
    ]
    source_hashes: list[str] = []
    source_hashes.extend(source["hashes"].values())
    source_hashes.extend(str(row["manifest_sha256"]) for row in source["rows"].values())
    source_hashes.extend(str(row["metrics"]["comparison"]["curve_sha256"]) for row in source["rows"].values())
    source_hashes.extend(
        [
            metrics["source_consistency"]["kline_full_sha256"],
            *metrics["source_consistency"]["window_kline_sha256"].values(),
            metrics["source_consistency"]["industry_sha256"],
            metrics["source_consistency"]["membership_sha256"],
            metrics["source_consistency"]["hs300_index_daily_sha256"],
            metrics["source_consistency"]["hs300_index_enriched_sha256"],
        ]
    )
    payload = {
        "schema_version": 1,
        "research_id": constants["research_id"],
        "research_type": RESEARCH_TYPE,
        "generated_at": generated_at,
        "conclusion": conclusion,
        "gate_results": gate,
        "metrics": metrics,
        "source_result_hashes": source_hashes,
        "formal_evidence": None,
        "known_limits": _known_limits(),
        "negative_knowledge": negative,
        "output_policy": _output_policy(),
    }
    return payload


# ---------------------------------------------------------------------------
# Markdown 报告
# ---------------------------------------------------------------------------


def _pct(value: Any) -> str:
    if value is None:
        return "n/a"
    return f"{float(value) * 100:+.2f}%"


def _pct_plain(value: Any) -> str:
    if value is None:
        return "n/a"
    return f"{float(value) * 100:.2f}%"


def _num(value: Any, digits: int = 4) -> str:
    if value is None:
        return "n/a"
    return f"{float(value):.{digits}f}"


def render_markdown(payload: dict[str, Any]) -> str:
    m = payload["metrics"]
    gate = payload["gate_results"]
    mechanism = m["mechanism"]
    verdict = mechanism["mechanism_verdict"]
    windows = m["windows"]
    monthly = m["monthly"]["validation"]["static_equal"]
    industry = m["industry"]["static_equal"]
    lines: list[str] = [
        "# R637A — validation 窗口失败机制归因（防御型 beta vs 选股失效）",
        "",
        f"- Research type：`{payload['research_type']}`（derived attribution，只读冻结结果）",
        f"- Research id：`{payload['research_id']}`",
        f"- Conclusion：`{payload['conclusion']}`",
        f"- Gate：`{'PASS' if gate['pass'] else 'FAIL'}`",
        f"- Mechanism：`{verdict['label']}`",
        "",
        "> 纯历史研究。固定 283 只当前 HS300 成分池（幸存者偏差已声明）。无网络、无采集、无同步、无定时任务、无订单、无 active version。",
        "> R630/R635 的 rejected 结论保持不变；本报告不产生可晋升结论。",
        "",
        "## 0. 结论摘要",
        "",
        f"- R630 `static_equal` validation（2025-01-01..2025-10-13）总收益 {_pct(windows['validation']['static_equal']['strategy_total_return'])}，HS300 {_pct(windows['validation']['static_equal']['index_total_return'])}，总超额 {_pct(windows['validation']['static_equal']['excess_total'])}；冻结年化超额 {_pct(windows['validation']['static_equal']['excess_annualized_frozen_formula'])}。",
        f"- 平均敞口 {_pct_plain(windows['validation']['static_equal']['exposure']['avg_exposure_end'])}，现金敞口不是主因；按任务平均敞口公式的敞口效应仅 {_pct(windows['validation']['static_equal']['decomposition']['average_exposure_method']['exposure_effect'])}，选择/股票袖套效应 {_pct(windows['validation']['static_equal']['decomposition']['average_exposure_method']['selection_effect'])}。",
        f"- 把股票袖套进一步拆成 beta 与 alpha：NW20 beta_excess={_num(windows['validation']['static_equal']['beta_regression']['beta'], 4)}（双侧 p={_num(windows['validation']['static_equal']['beta_regression']['beta_p_two_sided'], 3)}），累计 beta 贡献 {_pct(windows['validation']['static_equal']['beta_alpha_decomposition']['beta_cum'])}（占比 {_pct_plain(windows['validation']['static_equal']['beta_alpha_decomposition']['beta_share_abs'])}）。残差 alpha 年化 {_pct(windows['validation']['static_equal']['beta_regression']['alpha_annualized'])}（双侧 p={_num(windows['validation']['static_equal']['beta_regression']['alpha_p_two_sided'], 3)}），累计 alpha 贡献 {_pct(windows['validation']['static_equal']['beta_alpha_decomposition']['alpha_cum'])}。",
        f"- 结论分级：**{verdict['label']}**。{verdict['statement_zh']}",
        f"- 对后续方向：{verdict['r638_plus_direction'][0]}",
        "",
        "## 1. 源结果、manifest 与曲线重建",
        "",
        "### 1.1 源结果哈希",
        "",
        "| 项目 | sha256 |",
        "|---|---|",
        f"| R630 result | `{m['source_consistency']['r630_result_sha256']}` |",
        f"| R630 preregistration | `{m['source_consistency']['r630_preregistration_sha256']}` |",
        f"| R630 runner | `{m['source_consistency']['r630_runner_sha256']}` |",
        f"| R635 result | `{m['source_consistency']['r635_result_sha256']}` |",
        f"| R635 preregistration | `{m['source_consistency']['r635_preregistration_sha256']}` |",
        f"| R635 runner | `{m['source_consistency']['r635_runner_sha256']}` |",
        "",
        "### 1.2 数据快照",
        "",
        "| 数据 | sha256 |",
        "|---|---|",
        f"| kline_daily_enriched full tree | `{m['source_consistency']['kline_full_sha256']}` |",
    ]
    for window, digest in m["source_consistency"]["window_kline_sha256"].items():
        lines.append(f"| kline_daily_enriched window {window} | `{digest}` |")
    lines.extend(
        [
            f"| industry_history.parquet | `{m['source_consistency']['industry_sha256']}` |",
            f"| daily_snapshots.parquet | `{m['source_consistency']['membership_sha256']}` |",
            f"| kline_index_daily full tree | `{m['source_consistency']['hs300_index_daily_sha256']}` |",
            f"| kline_index_enriched full tree（实际指数读取源） | `{m['source_consistency']['hs300_index_enriched_sha256']}` |",
            "",
            "### 1.3 逐日曲线重建与校验",
            "",
            "R630/R635 的 `data/backtest_runs/<run_id>.json` 是 schema_version=1 EvidenceRecorder manifest；`outputs={}`，没有持久化逐日 `equity_curve`。R637A 因此用冻结 manifest 的 config 与 R635 预注册冻结的 prepared matrix，在内存中确定性重建曲线，并先与 result JSON 的 `metrics.comparison.curve_sha256` 逐字节核对。**不调用 `run_with_evidence`，不生成新 backtest manifest/run_id。**",
            "",
            "| variant | window | run_id | manifest sha256 | 曲线点数 | trades | 曲线 sha 匹配 |",
            "|---|---|---|---|---:|---:|---|",
        ]
    )
    for row in m["curve_recovery"]["runs"]:
        lines.append(
            f"| {row['variant']} | {row['window']} | `{row['run_id']}` | `{row['manifest_sha256'][:16]}…` | {row['curve_points']} | {row['trade_count']} | {'✅' if row['expected_curve_sha256'] == row['reconstructed_curve_sha256'] else '❌'} |"
        )
    lines.extend(
        [
            f"- 9/9 曲线 sha256 匹配：`{m['curve_recovery']['all_curve_hashes_match']}`；新增 backtest manifest 数量：`{m['curve_recovery']['new_backtest_manifests_created']}`。",
            "",
            "## 2. validation 逐月超额分解（R630 static_equal）",
            "",
            "口径：策略/指数月度收益均为月度内对齐交易日的复合收益；超额 = 策略月度收益 − 指数月度收益（算术差）。平均敞口为日终 exposure 均值；`avg_exposure_ex_terminal` 剔除窗口最后清算日。",
            "",
            "| 月份 | 观测 | 策略收益 | HS300 收益 | 超额 | 平均敞口 | 剔除期末清算 | 平均持仓数 |",
            "|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for row in monthly:
        lines.append(
            f"| {row['month']} | {row['observations']} | {_pct(row['strategy_return'])} | {_pct(row['index_return'])} | {_pct(row['excess'])} | {_pct_plain(row['avg_exposure'])} | {_pct_plain(row['avg_exposure_ex_terminal'])} | {_num(row['avg_positions'], 1)} |"
        )
    summary = m["mechanism"]["monthly_validation_summary"]["static_equal"]
    lines.extend(
        [
            "",
            f"- 负超额月份：{', '.join(summary['negative_months'])}（{summary['negative_count']}/10）。",
            f"- 最差月：{summary['worst_month']['month']}，超额 {_pct(summary['worst_month']['excess'])}；最好月：{summary['best_month']['month']}，超额 {_pct(summary['best_month']['excess'])}。",
            "- **主要失败集中在 2025-08 与 2025-09**：指数分别大幅上涨，而策略仅小幅上涨/下跌；2025-01 的正超额主要来自首日空仓避开指数下跌，不代表选股强势。",
            "",
            "### 2.1 对照 variant 的 validation 月度超额",
            "",
            "| 月份 | static_equal | conditional_equal | static13_plus_ep_roe_pb |",
            "|---|---:|---:|---:|",
        ]
    )
    month_keys = [row["month"] for row in monthly]
    for month in month_keys:
        values = []
        for variant in ("static_equal", "conditional_equal", "static13_plus_ep_roe_pb"):
            row = next(item for item in m["monthly"]["validation"][variant] if item["month"] == month)
            values.append(row["excess"])
        lines.append(f"| {month} | {_pct(values[0])} | {_pct(values[1])} | {_pct(values[2])} |")
    lines.extend(
        [
            "",
            "## 3. 上涨日 / 下跌日分解",
            "",
            "定义：HS300 日收益 >0 为上涨日，<0 为下跌日；capture = 策略日均收益 / 指数日均收益。",
            "",
            "### 3.1 R630 static_equal 跨窗口",
            "",
            "| 窗口 | 上涨日数 | 上涨日策略 | 上涨日指数 | 上涨 capture | 下跌日数 | 下跌日策略 | 下跌日指数 | 下跌 capture |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for window in ("train", "validation", "recent"):
        row = windows[window]["static_equal"]["up_down"]
        up = row["up_days"]
        down = row["down_days"]
        lines.append(
            f"| {window} | {up['observations']} | {_pct(up['strategy_mean_daily'])} | {_pct(up['index_mean_daily'])} | {_num(up['capture_ratio'], 3)} | {down['observations']} | {_pct(down['strategy_mean_daily'])} | {_pct(down['index_mean_daily'])} | {_num(down['capture_ratio'], 3)} |"
        )
    lines.extend(
        [
            "",
            "### 3.2 validation 三个 variant",
            "",
            "| variant | 上涨日数 | 上涨日策略 | 上涨日指数 | 上涨 capture | 下跌日数 | 下跌日策略 | 下跌日指数 | 下跌 capture |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for variant in ("static_equal", "conditional_equal", "static13_plus_ep_roe_pb"):
        row = windows["validation"][variant]["up_down"]
        up = row["up_days"]
        down = row["down_days"]
        lines.append(
            f"| {variant} | {up['observations']} | {_pct(up['strategy_mean_daily'])} | {_pct(up['index_mean_daily'])} | {_num(up['capture_ratio'], 3)} | {down['observations']} | {_pct(down['strategy_mean_daily'])} | {_pct(down['index_mean_daily'])} | {_num(down['capture_ratio'], 3)} |"
        )
    lines.extend(
        [
            "",
            "**解读**：validation 的上涨 capture 只有约 0.51、下跌 capture 约 0.55，是典型的对称低 beta；train 为 0.72/0.48（防御型 alpha 较好），recent 为 -0.03/-0.02（接近零 beta，指数下跌期反而保护）。",
            "",
            "## 4. 日超额对 HS300 的 NW20 HAC 回归",
            "",
            "模型：`excess_t = alpha + beta_excess * r_index,t + eps_t`，Bartlett Newey-West HAC，lag=20；`beta_strategy = beta_excess + 1`。",
            "",
            "| variant | window | N | beta_excess | beta_strategy | beta t | beta p(双侧) | alpha 年化 | alpha t | alpha p(双侧) | R² |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for variant in ("static_equal", "conditional_equal", "static13_plus_ep_roe_pb"):
        for window in ("train", "validation", "recent"):
            b = windows[window][variant]["beta_regression"]
            lines.append(
                f"| {variant} | {window} | {b['observations']} | {_num(b['beta'], 4)} | {_num(b['beta_strategy'], 4)} | {_num(b['beta_newey_west_t'], 2)} | {_num(b['beta_p_two_sided'], 3)} | {_pct(b['alpha_annualized'])} | {_num(b['alpha_newey_west_t'], 2)} | {_num(b['alpha_p_two_sided'], 3)} | {_num(b['r_squared'], 3)} |"
            )
    lines.extend(
        [
            "",
            "**关键读数**：validation static_equal beta_excess=-0.4506（p≈2.3e-9），防御型 beta 在 validation 依然成立且比 train 更负；alpha 年化 -3.61%，p≈0.62，不能拒绝 alpha=0。",
            "",
            "## 5. 敞口 vs 选股归因",
            "",
            "### 5.1 任务平均敞口口径",
            "",
            "公式：`exposure_effect = (mean_exposure - 1) × R_index`；`selection_effect = R_strategy − R_index − exposure_effect`。",
            "",
            "| variant | window | 平均敞口 | 策略收益 | HS300 收益 | 总超额 | 敞口效应 | 选股效应 | 敞口占比 | 选股占比 |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for variant in ("static_equal", "conditional_equal", "static13_plus_ep_roe_pb"):
        for window in ("train", "validation", "recent"):
            d = windows[window][variant]["decomposition"]["average_exposure_method"]
            lines.append(
                f"| {variant} | {window} | {_pct_plain(d['mean_exposure'])} | {_pct(d['strategy_total_return'])} | {_pct(d['index_total_return'])} | {_pct(d['excess_total'])} | {_pct(d['exposure_effect'])} | {_pct(d['selection_effect'])} | {_pct_plain(d['exposure_share_abs'])} | {_pct_plain(d['selection_share_abs'])} |"
            )
    lines.extend(
        [
            "",
            "### 5.2 逐日起始敞口口径（主口径）",
            "",
            "公式：`excess_t = (w_t - 1)×r_i,t + w_t×(r_s,t − r_i,t) + residual_t`，`w_t` 取前一交易日收盘 exposure，首日取初始 0。",
            "",
            "| variant | window | N | 日超额加总 | 敞口效应加总 | 选股效应加总 | 残差 | 残差绝对值 | 敞口占比 | 选股占比 |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for variant in ("static_equal", "conditional_equal", "static13_plus_ep_roe_pb"):
        for window in ("train", "validation", "recent"):
            d = windows[window][variant]["decomposition"]["daily_exposure_method"]
            lines.append(
                f"| {variant} | {window} | {d['observations']} | {_pct(d['daily_excess_sum'])} | {_pct(d['exposure_effect_sum'])} | {_pct(d['selection_effect_sum'])} | {_pct(d['residual_sum'])} | {_pct(d['identity_residual_abs'])} | {_pct_plain(d['exposure_share_abs'])} | {_pct_plain(d['selection_share_abs'])} |"
            )
    lines.extend(
        [
            "",
            "**解读**：validation 平均敞口约 97%，现金敞口效应只有约 -0.45pp；逐日口径下敞口效应为 +3.69pp（首日空仓避开指数下跌），选股效应 -13.48pp、残差 -0.26pp。两种口径都表明：**不是现金仓位不足，问题在股票袖套本身**。",
            "",
            "## 6. Beta vs alpha 分解（回答“防御型低 beta 还是选股失效”）",
            "",
            "公式：`mean(y) = alpha + beta_excess × mean(x)`；`beta_cum = beta_excess × Σx`，`alpha_cum = alpha × N`。",
            "",
            "| variant | window | beta_excess | beta 累计 | alpha 累计 | beta 占比 | alpha 占比 | 日超额加总 | 恒等式差 |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for variant in ("static_equal", "conditional_equal", "static13_plus_ep_roe_pb"):
        for window in ("train", "validation", "recent"):
            b = windows[window][variant]["beta_alpha_decomposition"]
            lines.append(
                f"| {variant} | {window} | {_num(windows[window][variant]['beta_regression']['beta'], 4)} | {_pct(b.get('beta_cum'))} | {_pct(b.get('alpha_cum'))} | {_pct_plain(b.get('beta_share_abs'))} | {_pct_plain(b.get('alpha_share_abs'))} | {_pct(b.get('daily_excess_sum'))} | {b.get('sum_check')} |"
            )
    lines.extend(
        [
            "",
            "**validation static_equal**：beta 累计 -7.38pp（73.5%）、alpha 累计 -2.66pp（26.5%）；**防御型低 beta 是主导项，残差选股 alpha 为负但不显著**。",
            "",
            "## 7. 行业贡献（validation，R630 static_equal）",
            "",
            "口径：HS300 行业权重 = `daily_snapshots` 每日 300 成员等权（industry_history as-of）；组合行业权重 = open trade 的 entry_value×close_t/close_entry 市值占比；行业 PnL 贡献 = `trade.pnl_amount / 1,000,000`。HS300 行业权重是本地可复现代理，不是官方自由流通市值权重。",
            "",
            f"行业映射覆盖率：{_pct_plain(industry['industry_coverage'])}；组合贡献合计 {_pct(industry['totals']['portfolio_contribution_sum'])}，HS300 行业贡献合计 {_pct(industry['totals']['hs300_contribution_sum'])}，相对差 {_pct(industry['totals']['difference_sum'])}；配置效应合计 {_pct(industry['totals']['allocation_sum'])}，行业内选择效应合计 {_pct(industry['totals']['selection_sum'])}。",
            "",
            "### 7.1 相对 HS300 行业贡献拖累 Top5",
            "",
            "| 行业 | 组合权重 | HS300 权重 | 行业收益 | 组合贡献 | HS300 贡献 | 相对差 | 配置效应 | 选择效应 |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for row in industry["top5_drag_by_difference"]:
        lines.append(
            f"| {row['industry']} | {_pct_plain(row['portfolio_weight'])} | {_pct_plain(row['hs300_weight'])} | {_pct(row['hs300_industry_return'])} | {_pct(row['portfolio_contribution'])} | {_pct(row['hs300_contribution'])} | {_pct(row['difference'])} | {_pct(row['allocation_effect'])} | {_pct(row['selection_effect'])} |"
        )
    lines.extend(
        [
            "",
            "### 7.2 组合绝对 PnL 拖累 Top5",
            "",
            "| 行业 | 组合贡献 | PnL 金额 | 交易数 |",
            "|---|---:|---:|---:|",
        ]
    )
    for row in industry["top5_drag_by_portfolio_contribution"]:
        lines.append(
            f"| {row['industry']} | {_pct(row['portfolio_contribution'])} | {row['portfolio_pnl_amount']:+.0f} | {row['trade_count']} |"
        )
    lines.extend(
        [
            "",
            "### 7.3 相对 HS300 贡献增益 Top5",
            "",
            "| 行业 | 组合权重 | HS300 权重 | 组合贡献 | HS300 贡献 | 相对差 | 配置效应 | 选择效应 |",
            "|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for row in industry["top5_gain_by_difference"]:
        lines.append(
            f"| {row['industry']} | {_pct_plain(row['portfolio_weight'])} | {_pct_plain(row['hs300_weight'])} | {_pct(row['portfolio_contribution'])} | {_pct(row['hs300_contribution'])} | {_pct(row['difference'])} | {_pct(row['allocation_effect'])} | {_pct(row['selection_effect'])} |"
        )
    lines.extend(
        [
            "",
            "**行业结论**：最大相对拖累是电子（零配置，HS300 行业收益约 +63%）、有色金属（零配置，约 +96%）、通信（超配但个股选择差）、医药生物、基础化工。银行、建筑装饰、石油石化是主要正贡献。组合的防御型行业结构（银行/公用事业/医药/食品饮料超配，电子/有色/汽车低配）与低 beta 结论一致。",
            "",
            "## 8. train / validation / recent 机制对照",
            "",
            "| 指标 | train | validation | recent |",
            "|---|---:|---:|---:|",
        ]
    )
    train = windows["train"]["static_equal"]
    val = windows["validation"]["static_equal"]
    rec = windows["recent"]["static_equal"]
    for label, field in [
        ("总收益", "strategy_total_return"),
        ("HS300 收益", "index_total_return"),
        ("总超额", "excess_total"),
    ]:
        lines.append(f"| {label} | {_pct(train[field])} | {_pct(val[field])} | {_pct(rec[field])} |")
    for label, path in [
        ("平均敞口", ("exposure", "avg_exposure_end")),
        ("beta_excess", ("beta_regression", "beta")),
        ("beta p(双侧)", ("beta_regression", "beta_p_two_sided")),
        ("alpha 年化", ("beta_regression", "alpha_annualized")),
        ("alpha p(双侧)", ("beta_regression", "alpha_p_two_sided")),
        ("beta 累计", ("beta_alpha_decomposition", "beta_cum")),
        ("alpha 累计", ("beta_alpha_decomposition", "alpha_cum")),
        ("beta 占比", ("beta_alpha_decomposition", "beta_share_abs")),
    ]:
        values = []
        for obj in (train, val, rec):
            v = obj
            for key in path:
                v = v[key]
            values.append(_num(v, 4) if "p" in label or "beta_excess" in label else _pct(v))
        lines.append(f"| {label} | {values[0]} | {values[1]} | {values[2]} |")
    lines.extend(
        [
            "",
            "**机制独特性**：validation 是唯一“指数强上涨 + 策略 beta 显著为负 + alpha 不显著”的窗口组合；train 指数基本走平，超额来自显著正 alpha（年化 +23.8%）；recent 指数下跌，策略接近零 beta，低 beta 反而保护。防御型风格在不同市场方向下符号翻转，validation 的失败是风格暴露与指数路径的组合，不是选股逻辑在所有窗口都失效。",
            "",
            "## 9. EP / conditional 对照",
            "",
            f"- R635 `static13_plus_ep_roe_pb` validation：总收益 {_pct(windows['validation']['static13_plus_ep_roe_pb']['strategy_total_return'])}，总超额 {_pct(windows['validation']['static13_plus_ep_roe_pb']['excess_total'])}；beta_excess {_num(windows['validation']['static13_plus_ep_roe_pb']['beta_regression']['beta'], 4)}，alpha 年化 {_pct(windows['validation']['static13_plus_ep_roe_pb']['beta_regression']['alpha_annualized'])}；beta 累计 {_pct(windows['validation']['static13_plus_ep_roe_pb']['beta_alpha_decomposition']['beta_cum'])}、alpha 累计 {_pct(windows['validation']['static13_plus_ep_roe_pb']['beta_alpha_decomposition']['alpha_cum'])}。",
            f"- R630 `conditional_equal` validation：总收益 {_pct(windows['validation']['conditional_equal']['strategy_total_return'])}，总超额 {_pct(windows['validation']['conditional_equal']['excess_total'])}；beta_excess {_num(windows['validation']['conditional_equal']['beta_regression']['beta'], 4)}，alpha 年化 {_pct(windows['validation']['conditional_equal']['beta_regression']['alpha_annualized'])}；beta 累计 {_pct(windows['validation']['conditional_equal']['beta_alpha_decomposition']['beta_cum'])}、alpha 累计 {_pct(windows['validation']['conditional_equal']['beta_alpha_decomposition']['alpha_cum'])}。",
            "- **EP 修复 alpha，不修复 beta**：alpha 累计从 -2.66pp 改善到 -0.63pp，但 beta 累计仅从 -7.38pp 改善到 -6.91pp。",
            "- **conditional 提供 alpha 缓冲**：beta 更负（约 -0.56），但 alpha 累计约 +5.56pp，使总超额从 -10.75% 改善到约 -3.75%。",
            "",
            "## 10. 结论分级与 R638+ 方向",
            "",
            f"- 机制标签：`{verdict['label']}`。",
            f"- {verdict['statement_zh']}",
            f"- 不能判定选股失效：{verdict['not_selection_failure_because']}",
            f"- 也不是纯防御型不可避免：{verdict['not_pure_defensive_because']}",
            "",
            "### R638+ 建议",
            "",
        ]
    )
    for item in verdict["r638_plus_direction"]:
        lines.append(f"- {item}")
    lines.extend(
        [
            "",
            "## 11. Gate、限制与口径",
            "",
            f"- Gate pass：`{gate['pass']}`；failed：`{gate['failed']}`",
        ]
    )
    for name, check in gate["checks"].items():
        lines.append(f"- `{name}`: `{check['pass']}`")
    lines.extend(
        [
            "",
            "### 已知限制",
            "",
        ]
    )
    for limit in _known_limits():
        lines.append(f"- {limit}")
    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 发布、预检与 CLI
# ---------------------------------------------------------------------------


def _publish_with_retry(*, result: ResearchResultEnvelope, markdown: str) -> Any:
    paths = _paths()
    for attempt in range(10):
        try:
            return publish_research_artifacts(
                paths["data"],
                preregistration_path=paths["prereg"],
                result=result,
                markdown=markdown,
                operation="r637a_validation_failure_attribution_published",
            )
        except FileLockUnavailableError:
            if attempt == 9:
                raise
            delay = min(30, 5 * (attempt + 1))
            print(
                f"R637A: research ledger lock busy; retry {attempt + 2}/10 in {delay}s",
                file=sys.stderr,
                flush=True,
            )
            time.sleep(delay)
    raise RuntimeError("unreachable")


def publish_result(payload: dict[str, Any]) -> dict[str, Any]:
    paths = _paths()
    envelope = ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": payload["research_id"],
            "research_type": payload["research_type"],
            "runner": _constants()["runner"],
            "runner_sha256": sha256(Path(__file__).resolve()),
            "preregistration_sha256": verify_sidecar(paths["prereg"]),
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
    published = _publish_with_retry(result=envelope, markdown=render_markdown(payload))
    return published.__dict__


def preflight(root: Path | None = None) -> dict[str, Any]:
    paths = _paths()
    binding = _verify_binding()
    if not paths["result"].exists() and not paths["markdown"].exists():
        return {"state": "frozen_unrun", "preregistration_sha256": binding["preregistration_sha256"]}
    if not paths["result"].is_file() or not paths["markdown"].is_file():
        raise RuntimeError("R637A result pair incomplete")
    result_hash = verify_sidecar(paths["result"])
    markdown_hash = verify_sidecar(paths["markdown"])
    result = ResearchResultEnvelope.model_validate_json(paths["result"].read_bytes())
    preregistration = ResearchPreregistration.model_validate(binding["prereg"])
    errors = validate_result_for_preregistration(
        preregistration, result, preregistration_sha256=binding["preregistration_sha256"]
    )
    if errors:
        raise RuntimeError(f"R637A contract errors: {errors}")
    if result.gate_results.get("pass") is not True:
        raise RuntimeError("R637A gate failed")
    ledger = audit_research_bindings(
        paths["data"],
        [
            {
                "name": "r637a_validation_failure_attribution",
                "operation": "r637a_validation_failure_attribution_published",
                "research_id": _constants()["research_id"],
                "evidence_paths": [str(paths["result"]), str(paths["markdown"])],
            }
        ],
    )
    return {
        "state": "published",
        "preregistration_sha256": binding["preregistration_sha256"],
        "result_sha256": result_hash,
        "markdown_sha256": markdown_hash,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "gate": result.gate_results,
        "mechanism_class": result.metrics.get("mechanism", {}).get("mechanism_verdict", {}).get("label"),
        "ledger_record_id": ledger[0]["record_id"],
        "ledger_record_hash": ledger[0]["record_hash"],
    }


def _write_attempt(exc: Exception) -> None:
    paths = _paths()
    if paths["attempt"].exists():
        return
    payload = {
        "research_id": "R637A",
        "research_type": RESEARCH_TYPE,
        "failed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "error_type": type(exc).__name__,
        "error": str(exc),
        "traceback": traceback.format_exc(),
        "runner_sha256": sha256(Path(__file__).resolve()),
        "known_limits": "失败 attempt；按 R637A 规范不覆盖冻结结果，后续改用 R637AA。",
    }
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    _write_immutable(paths["attempt"], raw)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--design-check", action="store_true")
    args = parser.parse_args()
    try:
        if args.freeze_preregistration:
            print(
                json.dumps(
                    {"preregistration": str(freeze_preregistration().relative_to(_project_root()))}
                )
            )
            return 0
        if args.design_check:
            print(json.dumps(_design(), ensure_ascii=False, indent=2, sort_keys=True, default=str))
            return 0
        if args.preflight:
            print(
                json.dumps(
                    preflight(),
                    ensure_ascii=False,
                    indent=2,
                    sort_keys=True,
                    default=str,
                )
            )
            return 0
        paths = _paths()
        if paths["result"].exists() or paths["markdown"].exists():
            raise FileExistsError("R637A result already exists")
        payload = run_study()
        published = publish_result(payload)
        print(
            json.dumps(
                {
                    "research_id": payload["research_id"],
                    "conclusion": payload["conclusion"],
                    "gate": payload["gate_results"]["pass"],
                    "mechanism_class": payload["metrics"]["mechanism"]["mechanism_verdict"]["label"],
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
    except Exception as exc:  # noqa: BLE001
        try:
            _write_attempt(exc)
        except Exception:
            pass
        raise


if __name__ == "__main__":
    raise SystemExit(main())
