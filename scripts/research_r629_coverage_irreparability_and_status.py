#!/usr/bin/env python3
"""R629: 历史成分价格覆盖缺口的不可修复性论证与项目准入状态总结。

纯历史只读 attribution。本 runner：

1. 复核 r526 PIT train/validation 的成员数、prepared matrix symbols、
   原始/复权 kline 覆盖与 score 可用性；
2. 量化 138/54 个 PIT-only 成员的首日期与分区分布，区分五个 R580
   全市场污染分区和 2026-12 之后新增的全市场快照；
3. 以本地原始字节不存在为前提，论证任何本地 enriched 重建、复权或
   分区归一化都无法补回 2022-2024 的历史价格；
4. 汇总 R579/R580/R600/R609 系列本地修复路径的结论；
5. 给出幸存者偏差方向与覆盖暴露的保守上界，并汇总 R618-R628 的
   项目准入状态；
6. 写入未来重开条件及可验证完成标准。

本 runner 不采集、不同步、不定时、不联网、不回测、不生成订单或
active version。
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import io
import json
import os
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

from app.backtest.evidence import runtime_version  # noqa: E402
from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)

RESEARCH_ID = "R629"
RESEARCH_TYPE = "attribution"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/"
    "r629_coverage_irreparability_and_status_f_preregistration.json"
)
RUNNER = "scripts/research_r629_coverage_irreparability_and_status.py"

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r629_coverage_irreparability_and_status_f_result.json"
MARKDOWN = RESEARCH / "r629_coverage_irreparability_and_status_f_result.md"

KLINE_RAW = DATA / "kline_daily"
KLINE_ENRICHED = DATA / "kline_daily_enriched"
V3_TIMESERIES = DATA / "ext_data" / "alt_hs300_v3_2026_12_02" / "timeseries"
MEMBERSHIP = RESEARCH / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet"
INDUSTRY = RESEARCH / "r526_unified_pit_bundle_window" / "industry_history.parquet"
CURRENT_MEMBERS = DATA / "hs300" / "current_members.json"
MATRIX_GENERATION = DATA / ".matrix_generation_stock.json"

R578_PREREG = RESEARCH / "r578_macro_gated_portfolio_preregistration.json"
R578_RESULT = RESEARCH / "r578_macro_gated_portfolio_result.json"
R578_MARKDOWN = RESEARCH / "r578_macro_gated_portfolio_result.md"
R578_RUNNER = ROOT / "scripts" / "research_r578_macro_gated_portfolio.py"

R580_PREREG = RESEARCH / "r580_historical_constituent_recovery_plan_v2_2026-12-04_preregistration.json"
R580_RESULT = RESEARCH / "r580_historical_constituent_recovery_plan_v2_2026-12-04_result.json"
R580_MARKDOWN = RESEARCH / "r580_historical_constituent_recovery_plan_v2_2026-12-04_result.md"
R580_RUNNER = ROOT / "scripts" / "research_r580_historical_constituent_recovery_plan.py"

R625_PREREG = RESEARCH / "r625_backtest_reproducibility_audit_preregistration.json"
R625_RESULT = RESEARCH / "r625_backtest_reproducibility_audit_result.json"
R625_MARKDOWN = RESEARCH / "r625_backtest_reproducibility_audit_result.md"
R625_RUNNER = ROOT / "scripts" / "research_r625_backtest_reproducibility_audit.py"

R626D_PREREG = RESEARCH / "r626d_r578_current_snapshot_revalidation_preregistration.json"
R626D_RESULT = RESEARCH / "r626d_r578_current_snapshot_revalidation_result.json"
R626D_MARKDOWN = RESEARCH / "r626d_r578_current_snapshot_revalidation_result.md"
R626D_RUNNER = ROOT / "scripts" / "research_r626d_r578_current_snapshot_revalidation.py"

R627A_PREREG = RESEARCH / "r627a_static_equal_primary_evaluation_preregistration.json"
R627A_RESULT = RESEARCH / "r627a_static_equal_primary_evaluation_result.json"
R627A_MARKDOWN = RESEARCH / "r627a_static_equal_primary_evaluation_result.md"
R627A_RUNNER = ROOT / "scripts" / "research_r627a_static_equal_primary_evaluation.py"

R628_PREREG = RESEARCH / "r628_matrix_universe_consistency_audit_preregistration.json"
R628_RESULT = RESEARCH / "r628_matrix_universe_consistency_audit_result.json"
R628_MARKDOWN = RESEARCH / "r628_matrix_universe_consistency_audit_result.md"
R628_RUNNER = ROOT / "scripts" / "research_r628_matrix_universe_consistency_audit.py"
R628_KLINE_PREREG = RESEARCH / "r628_kline_coverage_gap_audit_preregistration.json"
R628_KLINE_RESULT = RESEARCH / "r628_kline_coverage_gap_audit_result.json"
R628_KLINE_MARKDOWN = RESEARCH / "r628_kline_coverage_gap_audit_result.md"
R628_KLINE_RUNNER = ROOT / "scripts" / "research_r628_kline_coverage_gap_audit.py"

R579_KLINE_PREREG = RESEARCH / "r579_kline_integrity_audit_2026-12-04_preregistration.json"
R579_KLINE_RESULT = RESEARCH / "r579_kline_integrity_audit_2026-12-04_result.json"
R579_KLINE_MARKDOWN = RESEARCH / "r579_kline_integrity_audit_2026-12-04_result.md"
R579_RECOVERY_PREREG = RESEARCH / "r579_historical_constituent_recovery_feasibility_2026-12-04_preregistration.json"
R579_RECOVERY_RESULT = RESEARCH / "r579_historical_constituent_recovery_feasibility_2026-12-04_result.json"
R579_RECOVERY_MARKDOWN = RESEARCH / "r579_historical_constituent_recovery_feasibility_2026-12-04_result.md"
R579_SURVIVORSHIP_PREREG = RESEARCH / "r579_survivorship_disclosure_2026-12-04_preregistration.json"
R579_SURVIVORSHIP_RESULT = RESEARCH / "r579_survivorship_disclosure_2026-12-04_result.json"
R579_SURVIVORSHIP_MARKDOWN = RESEARCH / "r579_survivorship_disclosure_2026-12-04_result.md"
R579_SURVIVORSHIP_AMEND_PREREG = RESEARCH / "r579_survivorship_monotonicity_amendment_2026-12-04_preregistration.json"
R579_SURVIVORSHIP_AMEND_RESULT = RESEARCH / "r579_survivorship_monotonicity_amendment_2026-12-04_result.json"
R579_SURVIVORSHIP_AMEND_MARKDOWN = RESEARCH / "r579_survivorship_monotonicity_amendment_2026-12-04_result.md"

R600_REPAIR = DATA / "research" / "r600_repair"
R600_V5_VERIFICATION = R600_REPAIR / "v5_verification.json"
R600_V6_VERIFICATION = R600_REPAIR / "v6_verification.json"
R600_AH_GATE = R600_REPAIR / "ah_gate_diagnostic.json"
R609_SCRIPT = ROOT / "scripts" / "repair_r609_build_ah_scan.py"

WINDOWS: dict[str, tuple[date, date]] = {
    # prepared matrix load windows measured from R627A/R628; these are the
    # windows to which the 76.1% / 87.1% figures refer.
    "full": (date(2022, 1, 5), date(2026, 11, 5)),
    "train": (date(2022, 1, 5), date(2024, 12, 31)),
    "validation": (date(2024, 9, 3), date(2025, 10, 13)),
    "recent": (date(2025, 6, 16), date(2026, 11, 5)),
}
EVIDENCE_WINDOWS = ("train", "validation", "recent")
CORE_COVERAGE_WINDOWS = ("train", "validation")
PROXY_DATES = ("2026-10-16", "2026-10-19", "2026-10-20", "2026-10-21", "2026-10-22")
PIT_END = "2026-11-05"

EXPECTED_WINDOWS: dict[str, dict[str, Any]] = {
    "full": {
        "sessions": 1169,
        "matrix_dates": 1170,
        "pit_symbols": 440,
        "matrix_symbols": 451,
        "intersection": 437,
        "pit_only": 3,
        "matrix_only": 14,
        "net_gap": 11,
        "pit_member_days": 350700,
        "price_member_days": 288716,
        "score_member_days": 288716,
    },
    "train": {
        "sessions": 725,
        "matrix_dates": 725,
        "pit_symbols": 412,
        "matrix_symbols": 298,
        "intersection": 274,
        "pit_only": 138,
        "matrix_only": 24,
        "net_gap": -114,
        "pit_member_days": 217500,
        "price_member_days": 165536,
        "score_member_days": 165536,
    },
    "validation": {
        "sessions": 265,
        "matrix_dates": 265,
        "pit_symbols": 325,
        "matrix_symbols": 299,
        "intersection": 271,
        "pit_only": 54,
        "matrix_only": 28,
        "net_gap": -26,
        "pit_member_days": 79500,
        "price_member_days": 69280,
        "score_member_days": 69280,
    },
    "recent": {
        "sessions": 338,
        "matrix_dates": 339,
        "pit_symbols": 332,
        "matrix_symbols": 451,
        "intersection": 331,
        "pit_only": 1,
        "matrix_only": 120,
        "net_gap": 119,
        "pit_member_days": 101400,
        "price_member_days": 95290,
        "score_member_days": 95290,
    },
}

EXPECTED_R580_CONTAMINATED = {
    "2026-10-15": {"classification": "non_trading_day", "daily_rows": 1},
    "2026-10-16": {"classification": "full_market_snapshot", "daily_rows": 5570},
    "2026-10-19": {"classification": "full_market_snapshot", "daily_rows": 5563},
    "2026-10-20": {"classification": "full_market_snapshot", "daily_rows": 5567},
    "2026-10-21": {"classification": "full_market_snapshot", "daily_rows": 5566},
    "2026-10-22": {"classification": "full_market_snapshot", "daily_rows": 5567},
}
EXPECTED_TRAIN_MISSING = 138
EXPECTED_VALIDATION_MISSING = 54
EXPECTED_NO_KLINE = ["600705.SH", "600837.SH", "601989.SH"]
EXPECTED_FIRST_DATE_DISTRIBUTION = {"2026-10-16": 135, "never": 3}

STANDARD_VALIDATION_DECLARATION = {
    "schema_version": 1,
    "suite_version": "v1",
    "gbm": {
        "status": "not_applicable",
        "required": False,
        "reason": "纯历史只读 attribution / 数据覆盖审计；不产生组合收益路径或 GBM 结论。",
    },
    "parameter_mc": {
        "status": "not_applicable",
        "required": False,
        "reason": "无参数搜索、无候选筛选、无版本晋升；只做既有结果的覆盖与状态归因。",
    },
    "artifacts": [],
}

CODE_EVIDENCE = [
    {
        "file": "backend/app/plugins/akshare/provider.py",
        "line": 434,
        "contains": "def _current_hs300_symbols()",
        "role": "provider 的当前成分过滤入口",
    },
    {
        "file": "backend/app/plugins/akshare/provider.py",
        "line": 908,
        "contains": "candidates = sorted(requested & membership)",
        "role": "adj factor 只对当前 membership 候选取数，历史成分被过滤",
    },
    {
        "file": "backend/app/plugins/akshare/provider.py",
        "line": 1041,
        "contains": "requested = sorted(set(requested) & hs300_universe)",
        "role": "share history 只对当前 HS300 universe 取数",
    },
    {
        "file": "backend/app/indicators/pipeline.py",
        "line": 259,
        "contains": "if factors.is_empty():",
        "role": "无复权因子时直接返回原始价格，不会补行",
    },
    {
        "file": "backend/app/indicators/pipeline.py",
        "line": 1077,
        "contains": "if factors is not None and not factors.is_empty():",
        "role": "复权只在已有价格行上应用",
    },
    {
        "file": "backend/app/services/kline_sync.py",
        "line": 712,
        "contains": "subset=[\"symbol\", \"trade_date\"], keep=\"last\",",
        "role": "同步写入是 upsert，不会为无源行创建历史记录",
    },
]

EXPECTED_ROUNDS = [
    "R618", "R619", "R620", "R620A", "R620E", "R621", "R621A",
    "R622", "R623", "R624A", "R625", "R626A", "R626D", "R627A", "R628",
]

ROUND_RESULT_FILES = {
    "R618": "r618_macro_ablation",
    "R619": "r619_factor_ablation_subperiod",
    "R620": "r620_t53b_final_diagnostic",
    "R620A": "r620a_regime_conditional_attribution",
    "R620E": "r620e_regime_conditional_attribution",
    "R621": "r621_gating_threshold_grid",
    "R621A": "r621a_gating_threshold_grid",
    "R622": "r622_redundant_macro_pruning",
    "R623": "r623_factor_aggregation_form",
    "R624A": "r624a_stop_exit_grid",
    "R625": "r625_backtest_reproducibility_audit",
    "R626A": "r626a_r578_current_snapshot_revalidation",
    "R626D": "r626d_r578_current_snapshot_revalidation",
    "R627A": "r627a_static_equal_primary_evaluation",
    "R628": "r628_matrix_universe_consistency_audit",
}

EXPECTED_ROUND_CONCLUSIONS = {
    "R618": "diagnostic_only",
    "R619": "diagnostic_only",
    "R620": "diagnostic_only",
    "R620A": "rejected",
    "R620E": "diagnostic_only",
    "R621": "rejected",
    "R621A": "rejected",
    "R622": "rejected",
    "R623": "rejected",
    "R624A": "rejected",
    "R625": "diagnostic_only",
    "R626A": "rejected",
    "R626D": "rejected",
    "R627A": "rejected",
    "R628": "diagnostic_only",
}

ROUND_SHORT_SUMMARY = {
    "R618": "leave-one-macro ablation：20 个变体、72 个 run，无 BH admission；shibor_tightness_z 是最大单 macro 影响（train Δ -6.76pp），但无更优组合。",
    "R619": "leave-one-factor + 子区间归因：62 个 run，无 BH admission；无完全冗余因子；移除 vol_of_vol_60d_low 仅 train +0.88pp，但 validation -4.75pp / recent -1.04pp，未构成改进。",
    "R620": "T53B final diagnostic：保持 diagnostic_only；不改变 R620A 的 rejected 结论。",
    "R620A": "regime conditional attribution：continuous_subperiod_return_sanity 失败，结论 rejected。",
    "R620E": "R620A 的 derived diagnostic：不晋升 R620A，保持 diagnostic_only。",
    "R621": "gating threshold grid：0.5/2 阈值未被超越；无候选通过 8 条冻结 gate，结论 rejected。",
    "R621A": "修订后的 gating threshold grid：与 R621 同方向，结论 rejected。",
    "R622": "redundant macro pruning：non-inferiority 的 three_window_nw20_p_all_gt_0_20 失败，结论 rejected。",
    "R623": "factor aggregation form：二值等权未被 4 种连续加权形式超越，结论 rejected。",
    "R624A": "stop/exit grid：-12% stop / no trailing 未被超越，结论 rejected。",
    "R625": "backtest reproducibility audit：R578/R601 绝对水平未绑定 kline/价格树，跨快照不可复现；同快照 R618-R624A 可复现；原始价格修订不是 5-8pp 漂移来源（qfq 日收益差约 1.7e-7）。",
    "R626A": "R578 当前快照 14-gate 重验：3 条失败（validation noise floor、full/recent beats static）。",
    "R626D": "R578 当前快照重验（最终）：full +11.59% vs static +13.53%（-1.94pp）、recent +2.59% vs +5.90%（-3.31pp）、validation -6.09% < -2%；3/14 gates 失败，rejected。",
    "R627A": "static_equal 提为 primary：validation -17.36% vs conditional -6.09%（spread -11.26pp），且低于 -2% floor 15.36pp；2 条 gate 失败，rejected。",
    "R628": "两份 R628：(1) matrix universe 审计：train 412 vs 298（PIT-only 138）、validation 325 vs 299（PIT-only 54），strict PIT 重建 6 个 2x run 与 R627A 逐值一致（Δ=0），matrix 不是失败原因；(2) kline 覆盖审计：train/validation member-day 覆盖 76.11%/87.14%，高缺失 Q1 static/conditional +5.98%/+3.42% vs 低缺失 Q2-Q3 -26.94%/-25.41%，缺失不是 validation 失败原因（方向相反），但数据层 survivorship 仍限制绝对水平。",
}

KNOWN_LIMITS = [
    "r526 membership 与 industry history 是重建 proxy，不是严格发布时点 vintage。",
    "缺失的 2022-2024 价格在本地不可观测，偏差幅度不可点识别；只能给出覆盖暴露与方向性上界。",
    "2026-10-16..2026-10-22 的五个全市场快照只能作为 5 日 proxy，不能替代 2022-2024 历史反事实。",
    "R629 不运行任何回测，不重新估计收益、回撤或 Sharpe；所有收益数字均引用 R578/R626D/R627A 已发布结果。",
    "R600/R609 是外部数据修复记录，不是 kline 价格修复；R629 不重新执行、不联网。",
    "当前本地数据在 2026-12-02..2026-12-04 与 2026-12-07 另有全市场快照分区，超出 R580 冻结的六个污染分区清单；本报告单独披露，不将其视为历史价格。",
    "R578/R601 绝对水平跨快照不可复现，R629 不把 R578 历史 admission 当作当前快照 admission。",
]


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


def tree_hash(root: Path, start: date | None = None, end: date | None = None) -> dict[str, Any]:
    """Hash date=*/part.parquet partitions, optionally in [start, end]."""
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


def _text_list_sha256(items: list[str]) -> str:
    digest = hashlib.sha256()
    for item in items:
        digest.update(str(item).encode("utf-8"))
        digest.update(b"\0")
    return digest.hexdigest()


def _load_module(name: str) -> Any:
    path = ROOT / "scripts" / f"{name}.py"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


R578 = _load_module("research_r578_macro_gated_portfolio")


def _runtime_binding() -> dict[str, Any]:
    runtime = runtime_version()
    files = dict(runtime.get("code_files") or {})
    required = [
        "backtest/engine.py",
        "backtest/strategy.py",
        "backtest/matrix.py",
        "strategy/engine.py",
        "strategy/scoring.py",
        "backtest/evidence.py",
        "backtest/dynamic_daily.py",
        "backtest/fundamentals.py",
        "backtest/minute_replay.py",
        "indicators/pipeline.py",
    ]
    missing = [name for name in required if not files.get(name)]
    if missing:
        raise RuntimeError(f"runtime code binding missing required files: {missing}")
    return {
        "application": runtime.get("application"),
        "python": runtime.get("python"),
        "polars": runtime.get("polars"),
        "numpy": runtime.get("numpy"),
        "code_sha256": runtime.get("code_sha256"),
        "files": files,
        "required_files": required,
    }


def _bundle(prereg: Path, result: Path, markdown: Path, runner: Path) -> dict[str, str]:
    return {
        "preregistration_sha256": verify_sidecar(prereg),
        "result_sha256": verify_sidecar(result),
        "markdown_sha256": verify_sidecar(markdown),
        "runner_sha256": sha256(runner),
    }


def _source_binding() -> dict[str, Any]:
    return {
        "r578": _bundle(R578_PREREG, R578_RESULT, R578_MARKDOWN, R578_RUNNER),
        "r580": _bundle(R580_PREREG, R580_RESULT, R580_MARKDOWN, R580_RUNNER),
        "r625": _bundle(R625_PREREG, R625_RESULT, R625_MARKDOWN, R625_RUNNER),
        "r626d": _bundle(R626D_PREREG, R626D_RESULT, R626D_MARKDOWN, R626D_RUNNER),
        "r627a": _bundle(R627A_PREREG, R627A_RESULT, R627A_MARKDOWN, R627A_RUNNER),
        "r628": _bundle(R628_PREREG, R628_RESULT, R628_MARKDOWN, R628_RUNNER),
        "r628_kline": _bundle(R628_KLINE_PREREG, R628_KLINE_RESULT, R628_KLINE_MARKDOWN, R628_KLINE_RUNNER),
        "r579_kline": _bundle(
            R579_KLINE_PREREG, R579_KLINE_RESULT, R579_KLINE_MARKDOWN,
            ROOT / "scripts" / "research_r579_kline_integrity_audit.py",
        ),
        "r579_recovery": _bundle(
            R579_RECOVERY_PREREG, R579_RECOVERY_RESULT, R579_RECOVERY_MARKDOWN,
            ROOT / "scripts" / "research_r579_historical_constituent_recovery_feasibility.py",
        ),
        "r579_survivorship": _bundle(
            R579_SURVIVORSHIP_PREREG, R579_SURVIVORSHIP_RESULT, R579_SURVIVORSHIP_MARKDOWN,
            ROOT / "scripts" / "research_r579_survivorship_disclosure.py",
        ),
        "r579_survivorship_amendment": _bundle(
            R579_SURVIVORSHIP_AMEND_PREREG, R579_SURVIVORSHIP_AMEND_RESULT,
            R579_SURVIVORSHIP_AMEND_MARKDOWN,
            ROOT / "scripts" / "research_r579_survivorship_monotonicity_amendment.py",
        ),
    }


def _repair_evidence_binding() -> dict[str, Any]:
    return {
        "r600": {
            "v5_verification_sha256": sha256(R600_V5_VERIFICATION),
            "v6_verification_sha256": sha256(R600_V6_VERIFICATION),
            "ah_gate_diagnostic_sha256": sha256(R600_AH_GATE),
        },
        "r609": {
            "runner_sha256": sha256(R609_SCRIPT),
            "ah_gate_diagnostic_sha256": sha256(R600_AH_GATE),
        },
    }


def _snapshot_binding() -> dict[str, Any]:
    raw_windows: dict[str, Any] = {}
    enriched_windows: dict[str, Any] = {}
    for name, (start, end) in WINDOWS.items():
        raw_windows[name] = tree_hash(KLINE_RAW, start, end)
        enriched_windows[name] = tree_hash(KLINE_ENRICHED, start, end)
    pairs = R578.load_confirmed_pairs(ROOT)
    if len(pairs) != 73:
        raise RuntimeError(f"confirmed pair count changed: {len(pairs)} != 73")
    return {
        "kline_daily_full": tree_hash(KLINE_RAW),
        "kline_daily_windows": raw_windows,
        "kline_daily_enriched_full": tree_hash(KLINE_ENRICHED),
        "kline_daily_enriched_windows": enriched_windows,
        "v3_timeseries": tree_hash(V3_TIMESERIES),
        "membership_sha256": verify_sidecar(MEMBERSHIP),
        "industry_sha256": verify_sidecar(INDUSTRY),
        "current_members_sha256": sha256(CURRENT_MEMBERS),
        "confirmed_pair_count": len(pairs),
        "confirmed_pairs_sha256": R578.confirmed_pair_hash(pairs),
        "matrix_generation": {
            "file_sha256": sha256(MATRIX_GENERATION),
            "payload": json.loads(MATRIX_GENERATION.read_text(encoding="utf-8")),
        },
        "pit_end": PIT_END,
    }


def _load_workspace(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    membership = (
        pl.read_parquet(
            root / MEMBERSHIP.relative_to(ROOT), columns=["query_date", "symbol"]
        )
        .select(
            pl.col("query_date").cast(pl.Date).alias("date"),
            pl.col("symbol").cast(pl.String),
        )
        .unique()
        .sort(["date", "symbol"])
    )
    raw_axes = (
        pl.scan_parquet(
            str(root / KLINE_RAW.relative_to(ROOT) / "date=*/part.parquet"),
            extra_columns="ignore",
        )
        .select("symbol", "date")
        .collect()
        .unique()
    )
    enriched_axes = (
        pl.scan_parquet(
            str(root / KLINE_ENRICHED.relative_to(ROOT) / "date=*/part.parquet"),
            extra_columns="ignore",
        )
        .select("symbol", "date")
        .collect()
        .unique()
    )
    panel, candidate_panel, coverage = R578.build_score_panel(root)
    current = set(
        str(row["symbol"])
        for row in json.loads(
            (root / CURRENT_MEMBERS.relative_to(ROOT)).read_text(encoding="utf-8")
        )["members"]
    )
    r580 = json.loads((root / R580_RESULT.relative_to(ROOT)).read_text(encoding="utf-8"))
    return {
        "membership": membership,
        "raw_axes": raw_axes,
        "enriched_axes": enriched_axes,
        "panel": panel,
        "candidate_panel": candidate_panel,
        "coverage": coverage,
        "current_members": current,
        "r580": r580,
    }


def _filter_dates(frame: pl.DataFrame, start: date, end: date) -> pl.DataFrame:
    return frame.filter((pl.col("date") >= pl.lit(start)) & (pl.col("date") <= pl.lit(end)))


def _window_facts(name: str, loaded: dict[str, Any]) -> dict[str, Any]:
    start, end = WINDOWS[name]
    membership = loaded["membership"]
    pit_frame = _filter_dates(membership, start, end)
    pit_symbols = set(str(value) for value in pit_frame["symbol"].unique().to_list())
    membership_universe = set(str(value) for value in membership["symbol"].unique().to_list())
    raw_window = _filter_dates(loaded["raw_axes"], start, end)
    enriched_window = _filter_dates(loaded["enriched_axes"], start, end)
    raw_symbols = set(str(value) for value in raw_window["symbol"].unique().to_list())
    enriched_symbols = set(str(value) for value in enriched_window["symbol"].unique().to_list())
    if raw_symbols != enriched_symbols:
        raise RuntimeError(f"{name}: raw/enriched symbol sets differ")
    matrix_symbols = raw_symbols & membership_universe
    matrix_dates = int(raw_window["date"].n_unique())
    intersection = pit_symbols & matrix_symbols
    pit_only = sorted(pit_symbols - matrix_symbols)
    matrix_only = sorted(matrix_symbols - pit_symbols)
    current = loaded["current_members"]
    pit_current = pit_symbols & current
    pit_historical = pit_symbols - current

    daily_pit = pit_frame.group_by("date").len().rename({"len": "n_pit"})
    daily_raw = (
        raw_window.join(pit_frame, on=["date", "symbol"], how="inner")
        .group_by("date")
        .len()
        .rename({"len": "n_raw_price"})
    )
    daily_enriched = (
        enriched_window.join(pit_frame, on=["date", "symbol"], how="inner")
        .group_by("date")
        .len()
        .rename({"len": "n_enriched_price"})
    )
    panel_window = _filter_dates(loaded["panel"], start, end)
    daily_score = (
        panel_window.group_by("date")
        .agg(
            pl.len().alias("n_panel"),
            pl.col("score").is_not_null().sum().alias("n_score"),
            pl.col("core_score").is_not_null().sum().alias("n_core_score"),
        )
    )
    daily = (
        daily_pit.join(daily_raw, on="date", how="left")
        .join(daily_enriched, on="date", how="left")
        .join(daily_score, on="date", how="left")
        .with_columns(
            pl.col("n_raw_price").fill_null(0),
            pl.col("n_enriched_price").fill_null(0),
            pl.col("n_panel").fill_null(0),
            pl.col("n_score").fill_null(0),
            pl.col("n_core_score").fill_null(0),
        )
        .with_columns(
            (pl.col("n_pit") - pl.col("n_raw_price")).alias("n_missing"),
            (pl.col("n_raw_price") / pl.col("n_pit")).alias("coverage_raw"),
            (pl.col("n_enriched_price") / pl.col("n_pit")).alias("coverage_enriched"),
            (pl.col("n_score") / pl.col("n_pit")).alias("coverage_score"),
        )
        .sort("date")
    )
    if daily.height != pit_frame["date"].n_unique():
        raise RuntimeError(f"{name}: membership/price/score date count mismatch")
    if not (daily["n_raw_price"] == daily["n_enriched_price"]).all():
        raise RuntimeError(f"{name}: raw and enriched daily price coverage differ")
    if not (daily["n_enriched_price"] == daily["n_score"]).all():
        raise RuntimeError(f"{name}: enriched price and score daily coverage differ")
    if name in CORE_COVERAGE_WINDOWS and not (daily["n_score"] == daily["n_core_score"]).all():
        raise RuntimeError(f"{name}: score and core_score daily coverage differ")

    pit_days = int(daily["n_pit"].sum())
    raw_days = int(daily["n_raw_price"].sum())
    enriched_days = int(daily["n_enriched_price"].sum())
    score_days = int(daily["n_score"].sum())
    summary = {
        "window": name,
        "start": str(start),
        "end": str(end),
        "sessions": int(daily.height),
        "matrix_dates": matrix_dates,
        "pit_symbols": len(pit_symbols),
        "pit_symbols_sha256": _text_list_sha256(sorted(pit_symbols)),
        "matrix_symbols": len(matrix_symbols),
        "matrix_symbols_sha256": _text_list_sha256(sorted(matrix_symbols)),
        "intersection": len(intersection),
        "pit_only": len(pit_only),
        "matrix_only": len(matrix_only),
        "net_gap": len(matrix_symbols) - len(pit_symbols),
        "pit_only_symbols": pit_only,
        "matrix_only_symbols": matrix_only,
        "pit_member_days": pit_days,
        "price_member_days": raw_days,
        "enriched_price_member_days": enriched_days,
        "score_member_days": score_days,
        "coverage_fraction": round(raw_days / pit_days, 10) if pit_days else None,
        "missing_member_days": pit_days - raw_days,
        "pit_current": len(pit_current),
        "pit_historical": len(pit_historical),
        "pit_only_current": len(set(pit_only) & current),
        "pit_only_historical": len(set(pit_only) - current),
        "daily_min_pit": int(daily["n_pit"].min()),
        "daily_max_pit": int(daily["n_pit"].max()),
        "daily_min_price": int(daily["n_raw_price"].min()),
        "daily_max_price": int(daily["n_raw_price"].max()),
        "daily_min_score": int(daily["n_score"].min()),
        "daily_max_score": int(daily["n_score"].max()),
        "daily_min_coverage": round(float(daily["coverage_raw"].min()), 10),
        "daily_max_coverage": round(float(daily["coverage_raw"].max()), 10),
        "daily_table_sha256": _daily_table_sha256(daily),
    }
    return {"summary": summary, "daily": daily, "pit_symbols": pit_symbols, "pit_only": pit_only}


def _daily_table_rows(daily: pl.DataFrame) -> list[dict[str, Any]]:
    return [
        {
            "date": str(row["date"]),
            "n_pit": int(row["n_pit"]),
            "n_raw_price": int(row["n_raw_price"]),
            "n_enriched_price": int(row["n_enriched_price"]),
            "n_score": int(row["n_score"]),
            "n_missing": int(row["n_missing"]),
            "coverage_raw": round(float(row["coverage_raw"]), 10),
            "coverage_enriched": round(float(row["coverage_enriched"]), 10),
            "coverage_score": round(float(row["coverage_score"]), 10),
        }
        for row in daily.iter_rows(named=True)
    ]


def _csv_bytes(rows: list[dict[str, Any]], fields: list[str]) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=fields, extrasaction="ignore", lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({key: row.get(key) for key in fields})
    return buffer.getvalue().encode("utf-8")


def _daily_table_sha256(daily: pl.DataFrame) -> str:
    rows = _daily_table_rows(daily)
    fields = [
        "date", "n_pit", "n_raw_price", "n_enriched_price", "n_score", "n_missing",
        "coverage_raw", "coverage_enriched", "coverage_score",
    ]
    return hashlib.sha256(_csv_bytes(rows, fields)).hexdigest()


def _missing_symbol_facts(loaded: dict[str, Any], train_facts: dict[str, Any]) -> dict[str, Any]:
    missing = set(train_facts["pit_only"])
    raw = loaded["raw_axes"]
    enriched = loaded["enriched_axes"]
    membership = loaded["membership"]
    current = loaded["current_members"]
    full_market_dates = sorted(
        str(row["date"])
        for row in (
            loaded["raw_axes"].group_by("date").len().filter(pl.col("len") > 400).sort("date").iter_rows(named=True)
        )
    )
    full_market_set = set(date.fromisoformat(value) for value in full_market_dates)
    block_start, block_end = date(2026, 10, 16), date(2026, 10, 22)
    rows: list[dict[str, Any]] = []
    for symbol in sorted(missing):
        raw_rows = raw.filter(pl.col("symbol") == symbol)
        enr_rows = enriched.filter(pl.col("symbol") == symbol)
        raw_dates = sorted(raw_rows["date"].unique().to_list())
        enr_dates = sorted(enr_rows["date"].unique().to_list())
        raw_first = raw_dates[0] if raw_dates else None
        raw_last = raw_dates[-1] if raw_dates else None
        enr_first = enr_dates[0] if enr_dates else None
        enr_last = enr_dates[-1] if enr_dates else None
        rows_in_block = sum(1 for value in raw_dates if block_start <= value <= block_end)
        rows_before = sum(1 for value in raw_dates if value < date(2026, 10, 16))
        rows_after = sum(1 for value in raw_dates if value > block_end)
        in_full_market = all(value in full_market_set for value in raw_dates) if raw_dates else False
        if not raw_dates:
            category = "no_kline_anywhere"
        elif in_full_market and rows_before == 0:
            category = "only_snapshot_partitions_since_2026_10_16"
        else:
            category = "other"
        member_windows = []
        for window_name, (start, end) in WINDOWS.items():
            in_window = membership.filter(
                (pl.col("date") >= pl.lit(start))
                & (pl.col("date") <= pl.lit(end))
                & (pl.col("symbol") == symbol)
            ).height > 0
            if in_window:
                member_windows.append(window_name)
        rows.append(
            {
                "symbol": symbol,
                "current_member": symbol in current,
                "pit_windows": ",".join(member_windows),
                "raw_rows_total": int(raw_rows.height),
                "raw_first_date": str(raw_first) if raw_first else None,
                "raw_last_date": str(raw_last) if raw_last else None,
                "raw_distinct_dates": len(raw_dates),
                "enriched_rows_total": int(enr_rows.height),
                "enriched_first_date": str(enr_first) if enr_first else None,
                "enriched_last_date": str(enr_last) if enr_last else None,
                "rows_2026_10_16_22": rows_in_block,
                "rows_before_2026_10_16": rows_before,
                "rows_after_2026_10_22": rows_after,
                "category": category,
            }
        )
    distribution: dict[str, int] = {}
    for row in rows:
        key = row["raw_first_date"] or "never"
        distribution[key] = distribution.get(key, 0) + 1
    no_kline = sorted(row["symbol"] for row in rows if row["raw_rows_total"] == 0)
    if len(rows) != EXPECTED_TRAIN_MISSING:
        raise RuntimeError(f"train missing symbol count changed: {len(rows)} != {EXPECTED_TRAIN_MISSING}")
    if no_kline != EXPECTED_NO_KLINE:
        raise RuntimeError(f"no-kline symbol set changed: {no_kline} != {EXPECTED_NO_KLINE}")
    if {k: int(v) for k, v in distribution.items()} != EXPECTED_FIRST_DATE_DISTRIBUTION:
        raise RuntimeError(
            f"first-date distribution changed: {distribution} != {EXPECTED_FIRST_DATE_DISTRIBUTION}"
        )
    if any(row["current_member"] for row in rows):
        raise RuntimeError("train missing set contains a current member")
    if any(row["raw_rows_total"] > 0 and row["rows_before_2026_10_16"] > 0 for row in rows):
        raise RuntimeError("train missing symbol has pre-2026-10-16 rows")
    category_counts: dict[str, int] = {}
    for row in rows:
        category_counts[row["category"]] = category_counts.get(row["category"], 0) + 1
    return {
        "count": len(rows),
        "symbols": rows,
        "first_date_distribution": dict(sorted(distribution.items())),
        "no_kline_anywhere": no_kline,
        "category_counts": dict(sorted(category_counts.items())),
        "current_member_count": 0,
        "full_market_snapshot_dates_current": full_market_dates,
    }


def _partition_facts(loaded: dict[str, Any], missing_facts: dict[str, Any]) -> dict[str, Any]:
    raw_daily = loaded["raw_axes"].group_by("date").len().rename({"len": "raw_rows"}).sort("date")
    enr_daily = loaded["enriched_axes"].group_by("date").len().rename({"len": "enriched_rows"}).sort("date")
    daily = raw_daily.join(enr_daily, on="date", how="full", coalesce=True).with_columns(
        pl.col("raw_rows").fill_null(0), pl.col("enriched_rows").fill_null(0)
    ).sort("date")
    if not (daily["raw_rows"] == daily["enriched_rows"]).all():
        raise RuntimeError("raw and enriched partition row counts differ")
    full_market_dates = sorted(
        str(row["date"])
        for row in daily.filter(pl.col("raw_rows") > 400).iter_rows(named=True)
    )
    r580_payload = loaded["r580"]["metrics"]
    r580_rows = {str(row["date"]): row for row in r580_payload["contaminated_partitions"]}
    missing_symbols = set(missing_facts["no_kline_anywhere"]) | set(
        row["symbol"] for row in missing_facts["symbols"]
    )
    rows: list[dict[str, Any]] = []
    for date_text in ["2026-10-15", "2026-10-16", "2026-10-19", "2026-10-20", "2026-10-21", "2026-10-22"]:
        day = date.fromisoformat(date_text)
        raw = loaded["raw_axes"].filter(pl.col("date") == day)
        enr = loaded["enriched_axes"].filter(pl.col("date") == day)
        raw_symbol_set = set(str(value) for value in raw["symbol"].unique().to_list())
        declared = EXPECTED_R580_CONTAMINATED[date_text]
        declared_r580 = r580_rows.get(date_text, {})
        observed = int(daily.filter(pl.col("date") == day)["raw_rows"][0]) if daily.filter(pl.col("date") == day).height else 0
        if observed != declared["daily_rows"]:
            raise RuntimeError(f"contaminated partition row count drift {date_text}: {observed} != {declared['daily_rows']}")
        rows.append(
            {
                "date": date_text,
                "classification": declared["classification"],
                "raw_rows": observed,
                "enriched_rows": int(enr.height),
                "raw_unique_symbols": len(raw_symbol_set),
                "train_missing_symbols_present_raw": len(raw_symbol_set & missing_symbols),
                "train_missing_symbols_present_enriched": len(
                    set(str(value) for value in enr["symbol"].unique().to_list()) & missing_symbols
                ),
                "r580_pit_members": declared_r580.get("r526_pit_members"),
                "r580_in_index_calendar": declared_r580.get("in_index_calendar"),
                "r580_intersect_current_members": declared_r580.get("intersect_current_members"),
            }
        )
    current_full_market_rows: list[dict[str, Any]] = []
    for date_text in full_market_dates:
        day = date.fromisoformat(date_text)
        raw = loaded["raw_axes"].filter(pl.col("date") == day)
        enr = loaded["enriched_axes"].filter(pl.col("date") == day)
        raw_symbol_set = set(str(value) for value in raw["symbol"].unique().to_list())
        current_full_market_rows.append(
            {
                "date": date_text,
                "raw_rows": int(raw.height),
                "enriched_rows": int(enr.height),
                "raw_unique_symbols": len(raw_symbol_set),
                "train_missing_symbols_present_raw": len(raw_symbol_set & missing_symbols),
                "in_r580_contaminated_list": date_text in EXPECTED_R580_CONTAMINATED,
                "classification": "full_market_snapshot" if int(raw.height) > 1000 else "partial_snapshot",
            }
        )
    excluded = set(EXPECTED_R580_CONTAMINATED) | set(full_market_dates)
    normal = daily.filter(~pl.col("date").is_in([date.fromisoformat(value) for value in sorted(excluded)]))
    normal_rows = [int(value) for value in normal["raw_rows"].to_list()]
    if not normal_rows:
        raise RuntimeError("no normal partitions found")
    normal_rows_sorted = sorted(normal_rows)
    normal_median = normal_rows_sorted[len(normal_rows_sorted) // 2]
    return {
        "partition_count_raw": int(daily.height),
        "partition_count_enriched": int(daily.height),
        "raw_total_rows": int(daily["raw_rows"].sum()),
        "enriched_total_rows": int(daily["enriched_rows"].sum()),
        "normal_partition_count": len(normal_rows),
        "normal_partition_rows_min": min(normal_rows),
        "normal_partition_rows_median": normal_median,
        "normal_partition_rows_max": max(normal_rows),
        "r580_contaminated_partitions": rows,
        "current_full_market_snapshot_partitions": current_full_market_rows,
        "r580_declared_contaminated_partition_count": len(EXPECTED_R580_CONTAMINATED),
    }


def _coverage_by_year(loaded: dict[str, Any], start: date = date(2022, 5, 5), end: date = date(2026, 11, 5)) -> list[dict[str, Any]]:
    membership = _filter_dates(loaded["membership"], start, end)
    raw_window = _filter_dates(loaded["raw_axes"], start, end)
    daily_pit = membership.group_by("date").len().rename({"len": "n_pit"})
    daily_price = raw_window.join(membership, on=["date", "symbol"], how="inner").group_by("date").len().rename({"len": "n_price"})
    daily = (
        daily_pit.join(daily_price, on="date", how="left")
        .with_columns(pl.col("n_price").fill_null(0))
        .with_columns((pl.col("n_pit") - pl.col("n_price")).alias("n_missing"))
        .sort("date")
    )
    daily = daily.with_columns(pl.col("date").dt.year().alias("year"))
    result = []
    for row in daily.group_by("year").agg(
        pl.len().alias("days"),
        pl.col("n_missing").median().alias("median_missing"),
        pl.col("n_missing").min().alias("min_missing"),
        pl.col("n_missing").max().alias("max_missing"),
        pl.col("n_missing").sum().alias("missing_member_days"),
        pl.col("n_pit").sum().alias("pit_member_days"),
    ).sort("year").iter_rows(named=True):
        result.append(
            {
                "year": int(row["year"]),
                "days": int(row["days"]),
                "median_missing": float(row["median_missing"]),
                "min_missing": int(row["min_missing"]),
                "max_missing": int(row["max_missing"]),
                "missing_member_days": int(row["missing_member_days"]),
                "pit_member_days": int(row["pit_member_days"]),
            }
        )
    return result


def _repair_paths(loaded: dict[str, Any]) -> dict[str, Any]:
    r579 = json.loads(R579_RECOVERY_RESULT.read_text(encoding="utf-8"))["metrics"]
    r579_kline = json.loads(R579_KLINE_RESULT.read_text(encoding="utf-8"))["metrics"]
    r580 = loaded["r580"]["metrics"]
    r600_v5 = json.loads(R600_V5_VERIFICATION.read_text(encoding="utf-8"))
    r600_v6 = json.loads(R600_V6_VERIFICATION.read_text(encoding="utf-8"))
    ah_gate = json.loads(R600_AH_GATE.read_text(encoding="utf-8"))
    hist = r580["historical_constituents"]
    blocked_fields = sorted(
        key for key, value in (r600_v5.get("tail_window_2026_10_19_2026_12_02") or {}).items()
        if isinstance(value, dict) and value.get("status") == "blocked"
    )
    return {
        "paths": [
            {
                "round": "R579",
                "scope": "kline integrity audit / historical constituent recovery feasibility / survivorship disclosure",
                "what_was_tried": (
                    "审计 2163 个 kline 分区（6 个污染分区）；对 160 个历史成分逐一检查 clean kline 与 adj factor；"
                    "披露缺失随年份的分布。"
                ),
                "findings": {
                    "historical_constituent_count": int(r579["historical_constituents"]["count"]),
                    "with_clean_kline_count": int(r579["historical_constituents"]["count"]) - int(r579["historical_constituents"]["without_clean_kline"]),
                    "without_clean_kline": int(r579["historical_constituents"]["without_clean_kline"]),
                    "contaminated_only": int(r579["historical_constituents"]["only_in_contaminated"]),
                    "without_any_kline": r579["historical_constituents"]["without_any_kline_symbols"],
                    "kline_integrity_classification_counts": r579_kline["stores"]["kline_daily"]["classification_counts"],
                },
                "conclusion": "data_gap",
                "why_it_cannot_fill_gap": (
                    "R579 只审计和量化缺口，没有写入任何历史价格行。其负面知识明确：缺失不是上游完全不可用"
                    "（Sina price payload 与 hfq-factor payload 仍服务退市名称），而是本地从未采集；任何补数都需要外部采集。"
                ),
            },
            {
                "round": "R580",
                "scope": "historical constituent recovery plan v2",
                "what_was_tried": (
                    "把 160 个历史成分的恢复工作量量化为 membership symbol-days 与计划行数，并检查 provider 的"
                    "静态 gate；没有执行实际采集。"
                ),
                "findings": {
                    "historical_constituent_count": int(hist["count"]),
                    "without_clean_kline": int(hist["without_clean_kline"]),
                    "contaminated_only": int(hist["contaminated_only"]),
                    "without_any_kline": hist["without_any_kline"],
                    "recovery_workload": r580["recovery_workload"],
                },
                "conclusion": "data_gap",
                "why_it_cannot_fill_gap": (
                    "R580 是恢复计划而非数据；它同时发现 AkShare provider 的 adj_factor 与 share history "
                    "仍按当前 HS300 membership 过滤（provider.py:908/1041），因此即使外部取价，现有 provider "
                    "也无法直接生成历史成分的完整复权序列。"
                ),
            },
            {
                "round": "R600",
                "scope": "alt ext data repair v5（AH/HK/margin/turnover/breadth）",
                "what_was_tried": (
                    "重建 alt_hs300_v5 扩展数据：2162 个分区、112 列、459 行/分区；校验 cutoff 前后一致性与尾部字段。"
                ),
                "findings": {
                    "partition_count": r600_v5.get("partition_count"),
                    "first_date": r600_v5.get("first_date"),
                    "last_date": r600_v5.get("last_date"),
                    "columns": r600_v5.get("columns"),
                    "rows_min": r600_v5.get("row_min"),
                    "rows_max": r600_v5.get("row_max"),
                    "blocked_tail_fields": blocked_fields,
                },
                "conclusion": "partial_blocked",
                "why_it_cannot_fill_gap": (
                    "R600 的目标是 ext_data 宏观/情绪字段，不是 kline_daily 价格。v5 即使成功也不会为任何股票"
                    "创建历史 OHLCV 行；而且 AH premium 等字段仍为 blocked。"
                ),
            },
            {
                "round": "R609",
                "scope": "R194 AH premium scan continuity repair",
                "what_was_tried": (
                    "用修复后的 H 历史重建 R194 AH premium scan，并设置 2026-08-31 的精确连续性 gate；"
                    "不通过则不生成 v6。"
                ),
                "findings": {
                    "v6_status": r600_v6.get("status"),
                    "v6_built": r600_v6.get("v6_built"),
                    "v5_retained": r600_v6.get("v5_retained"),
                    "continuity_gate": r600_v6.get("continuity_gate"),
                    "ah_gate_status": ah_gate.get("status"),
                    "ah_gate_actual_pairs": (ah_gate.get("gates") or [{}])[0].get("actual", {}).get("pairs"),
                    "ah_gate_expected_pairs": (ah_gate.get("gates") or [{}])[0].get("expected", {}).get("pairs"),
                    "ah_gate_median_diff": (ah_gate.get("gates") or [{}])[0].get("abs_diff", {}).get("ah_premium_median_20d"),
                },
                "conclusion": "blocked",
                "why_it_cannot_fill_gap": (
                    "R609 只针对 AH premium 宏观字段，且自身 continuity gate 失败（83 个实际 pair vs 91 个要求；"
                    "median 差 0.0286），v6 未生成、v5 保留。它与 kline 历史价格无关，不能补回任何价格行。"
                ),
            },
        ],
        "logical_closure": {
            "premise": "kline_daily_enriched 的价格行只能由 kline_daily 原始行 + adj_factor 派生。",
            "observations": [
                f"kline_daily 与 kline_daily_enriched 当前均为 {int(loaded['raw_axes'].height)} 个 symbol-date 行（本 runner 实测 unique 后；分区级 raw/enriched 行数逐日完全一致）。",
                "train 窗口 138 个 PIT-only 成员在原始 kline_daily 中 0 行；enriched 同样 0 行。",
                "135/138 的首个原始日期为 2026-10-16；3/138 在原始与 enriched 全历史均无行。",
                "135 只的全部原始行仅落在全市场快照分区；不存在任何正常交易分区行。",
                "R600/R609 只处理 ext_data 宏观字段，不写 kline 价格。",
            ],
            "conclusion": (
                "在禁止外部数据采集的约束下，本地任何重算、enriched 重建、复权应用或分区归一化都只会变换已有字节，"
                "不可能创造 2022-2024 从未存在的原始价格行。因此 135 只（另 3 只无任何 kline）的历史价格缺口"
                "在本地不可修复；唯一修复路径是外部历史回补或替代数据源。"
            ),
        },
    }


def _welch_t(left: np.ndarray, right: np.ndarray) -> float:
    left = np.asarray(left, dtype=float)
    right = np.asarray(right, dtype=float)
    if len(left) < 2 or len(right) < 2:
        return float("nan")
    va = left.var(ddof=1) / len(left)
    vb = right.var(ddof=1) / len(right)
    denom = float(np.sqrt(va + vb))
    return float("nan") if denom <= 0 else float((left.mean() - right.mean()) / denom)


def _five_day_proxy(loaded: dict[str, Any], window_facts: dict[str, Any]) -> dict[str, Any]:
    """Recompute R628's 2026-10-16..22 missing-vs-present cumulative-return proxy."""
    frames = [
        pl.read_parquet(KLINE_ENRICHED / f"date={day}" / "part.parquet").select(
            "symbol", "date", "close"
        )
        for day in PROXY_DATES
    ]
    prices = pl.concat(frames).sort(["symbol", "date"])
    pivot = prices.pivot(
        on="date", index="symbol", values="close", aggregate_function="first"
    ).sort("symbol")
    columns = sorted(str(name) for name in pivot.columns if name != "symbol")
    values = pivot.select(columns).to_numpy()
    cumulative = values[:, -1] / values[:, 0] - 1.0
    daily = values[:, 1:] / values[:, :-1] - 1.0
    by_symbol = {str(symbol): index for index, symbol in enumerate(pivot["symbol"].to_list())}

    def group_stats(symbols: set[str]) -> dict[str, Any]:
        indices = [by_symbol[symbol] for symbol in symbols if symbol in by_symbol]
        if not indices:
            return {"symbols_requested": len(symbols), "symbols_with_proxy": 0}
        cum = cumulative[indices]
        finite = cum[np.isfinite(cum)]
        daily_rows = daily[indices]
        return {
            "symbols_requested": len(symbols),
            "symbols_with_proxy": int(finite.size),
            "cumulative_return": {
                "mean": round(float(np.mean(finite)), 8),
                "median": round(float(np.median(finite)), 8),
                "std": round(float(np.std(finite, ddof=1)), 8) if finite.size > 1 else None,
                "min": round(float(np.min(finite)), 8),
                "max": round(float(np.max(finite)), 8),
            },
            "daily_return": {
                "mean": round(float(np.nanmean(daily_rows)), 8),
                "std": round(float(np.nanstd(daily_rows, ddof=1)), 8),
            },
        }

    reference = json.loads(R628_KLINE_RESULT.read_text(encoding="utf-8"))["metrics"][
        "bias_nature"
    ]["proxy_returns"]
    out: dict[str, Any] = {
        "window": {"start": PROXY_DATES[0], "end": PROXY_DATES[-1], "sessions": len(PROXY_DATES)},
        "method": (
            "以 2026-10-16..2026-10-22 五个全市场快照的 enriched close 计算每只股票 cum5；"
            "missing = 窗口 PIT 成员 - PIT∩价格可用成员；present = 其余 PIT 成员。"
        ),
        "note": "5 日 proxy 是缺失组与存在组唯一共同可观测区间，不能替代 2022-2024 历史反事实。",
    }
    for name in ("train", "validation"):
        summary = window_facts[name]["summary"]
        missing = set(str(value) for value in summary["pit_only_symbols"])
        pit = set(
            str(value)
            for value in _filter_dates(
                loaded["membership"], WINDOWS[name][0], WINDOWS[name][1]
            )["symbol"].unique().to_list()
        )
        present = pit - missing
        missing_stats = group_stats(missing)
        present_stats = group_stats(present)
        m_indices = [by_symbol[symbol] for symbol in missing if symbol in by_symbol]
        p_indices = [by_symbol[symbol] for symbol in present if symbol in by_symbol]
        m_cum = np.asarray([cumulative[index] for index in m_indices], dtype=float)
        p_cum = np.asarray([cumulative[index] for index in p_indices], dtype=float)
        diff_mean = float(np.nanmean(m_cum) - np.nanmean(p_cum))
        diff_median = float(np.nanmedian(m_cum) - np.nanmedian(p_cum))
        observed = {
            "missing": missing_stats,
            "present": present_stats,
            "difference_missing_minus_present": {
                "mean_cumulative_return": round(diff_mean, 8),
                "median_cumulative_return": round(diff_median, 8),
                "welch_t": round(_welch_t(m_cum, p_cum), 6),
            },
        }
        expected = reference[name]["difference_missing_minus_present"]
        if abs(observed["difference_missing_minus_present"]["mean_cumulative_return"] - float(expected["mean_cumulative_return"])) > 5e-7:
            raise RuntimeError(f"five-day proxy mean drift for {name}")
        if abs(observed["difference_missing_minus_present"]["welch_t"] - float(expected["welch_t"])) > 5e-6:
            raise RuntimeError(f"five-day proxy Welch t drift for {name}")
        out[name] = observed
    r628 = json.loads(R628_KLINE_RESULT.read_text(encoding="utf-8"))
    out["r628_high_low_controls"] = {
        "validation": r628["metrics"]["impact"]["high_low_comparison"],
        "interpretation": (
            "高缺失 Q1 static/conditional +5.98%/+3.42%，低缺失 Q2-Q3 static/conditional "
            "-26.94%/-25.41%；若缺失是失败原因，方向应相反。因此缺失不是 validation gate "
            "失败的解释，但仍限制绝对水平的可复现性。"
        ),
    }
    out["interpretation"] = (
        "R628 5 日 proxy：train 缺失组减存在组累计收益均值差 +0.31pp（Welch t=0.72），"
        "validation +0.22pp（t=0.33），均不显著。5 个 session 的 proxy 无法识别完整历史"
        "偏差的方向或幅度；方向判断来自结构性幸存者选择（缺失成员全部是后续退出指数的历史成分），"
        "不是来自该 proxy 的点估计。"
    )
    return out


def _bias_assessment(loaded: dict[str, Any], window_facts: dict[str, Any]) -> dict[str, Any]:
    train = window_facts["train"]["summary"]
    validation = window_facts["validation"]["summary"]
    yearly = _coverage_by_year(loaded)
    r579_yearly = {"2022": 80.0, "2023": 74.0, "2024": 52.0, "2025": 32.0, "2026": 19.0}
    observed = {str(int(row["year"])): float(row["median_missing"]) for row in yearly}
    if observed != r579_yearly:
        raise RuntimeError(f"yearly missing median mismatch vs R579: {observed} != {r579_yearly}")
    envelope = []
    for rate in (0.05, 0.10, 0.20):
        envelope.append(
            {
                "assumed_annual_underperformance_of_missing_names": rate,
                "train_linear_exposure_pp": round((1.0 - train["coverage_fraction"]) * rate * 100.0, 4),
                "validation_linear_exposure_pp": round((1.0 - validation["coverage_fraction"]) * rate * 100.0, 4),
            }
        )
    r578 = json.loads(R578_RESULT.read_text(encoding="utf-8"))["metrics"]["relative_metrics"]
    r626d = json.loads(R626D_RESULT.read_text(encoding="utf-8"))["metrics"]["relative_metrics"]
    r627a = json.loads(R627A_RESULT.read_text(encoding="utf-8"))["metrics"]["relative_metrics"]
    return {
        "method": (
            "覆盖暴露 × 假定的缺失名称年化跑输幅度，得到等权线性敏感性；"
            "缺失收益在本地不存在，无法点估计，故这不是统计估计，只是保守解释边界。"
        ),
        "train": {
            "sessions": train["sessions"],
            "pit_member_days": train["pit_member_days"],
            "missing_member_days": train["missing_member_days"],
            "missing_member_day_share": round(1.0 - train["coverage_fraction"], 10),
            "pit_symbols": train["pit_symbols"],
            "missing_symbols": train["pit_only"],
            "missing_symbol_share": round(train["pit_only"] / train["pit_symbols"], 10),
            "missing_all_historical": train["pit_only_current"] == 0,
            "coverage_fraction": train["coverage_fraction"],
        },
        "validation": {
            "sessions": validation["sessions"],
            "pit_member_days": validation["pit_member_days"],
            "missing_member_days": validation["missing_member_days"],
            "missing_member_day_share": round(1.0 - validation["coverage_fraction"], 10),
            "pit_symbols": validation["pit_symbols"],
            "missing_symbols": validation["pit_only"],
            "missing_symbol_share": round(validation["pit_only"] / validation["pit_symbols"], 10),
            "missing_all_historical": validation["pit_only_current"] == 0,
            "coverage_fraction": validation["coverage_fraction"],
        },
        "yearly_median_missing_by_r579_window": yearly,
        "r579_yearly_median_reference": r579_yearly,
        "five_day_proxy": _five_day_proxy(loaded, window_facts),
        "direction": "observed_absolute_excess_is_optimistic_upper_bound",
        "direction_statement": (
            "138/138（train）与 54/54（validation）缺失 PIT 成员全部是非当前名单的历史成分（已退出指数）；"
            "R579 的年度中位缺失数从 2022 年 80 降至 2026 年 19，呈当前名单覆盖随时间收敛的结构性幸存者特征。"
            "在退出成分通常表现更差的已知方向下，当前样本的绝对超额水平系统性偏乐观：观测到的绝对超额应视为"
            "真实完整 PIT 样本的上界，而不是下界。缺失价格不可得，故幅度不可点识别；R628 5 日 proxy 的组间"
            "均值差仅 +0.31pp/+0.22pp（t=0.72/0.33），也不足以识别幅度。方向性上界足以否定把当前正超额"
            "当作准入证据的做法。"
        ),
        "linear_exposure_envelope": envelope,
        "reference_absolute_levels": {
            "r578_published": {
                "full_excess_hs300_annual": r578.get("excess_hs300_annual"),
                "recent_excess_hs300_recent": r578.get("excess_hs300_recent"),
                "validation_excess_hs300_annual": r578.get("validation_excess_hs300_annual"),
            },
            "r626d_current_snapshot": {
                "full_excess_hs300_annual": r626d.get("excess_hs300_annual"),
                "recent_excess_hs300_recent": r626d.get("excess_hs300_recent"),
                "validation_excess_hs300_annual": r626d.get("validation_excess_hs300_annual"),
            },
            "r627a_static_primary": {
                "full_excess_hs300_annual": r627a.get("excess_hs300_annual"),
                "recent_excess_hs300_recent": r627a.get("excess_hs300_recent"),
                "validation_excess_hs300_annual": r627a.get("validation_excess_hs300_annual"),
            },
        },
        "conservative_conclusion": (
            "R578 conditional 的 validation 已为 -6.09%，static 的 validation 为 -17.36%；"
            "在幸存者偏差使观测值偏乐观的结构性前提下，真实完整 PIT 的 validation 更可能更差，"
            "因此 R578/static 的 rejected 判定不仅稳健，而且真实情况可能更糟。"
        ),
    }


def _project_status() -> dict[str, Any]:
    rounds: list[dict[str, Any]] = []
    for round_id in EXPECTED_ROUNDS:
        stem = ROUND_RESULT_FILES[round_id]
        prereg = RESEARCH / f"{stem}_preregistration.json"
        result = RESEARCH / f"{stem}_result.json"
        markdown = RESEARCH / f"{stem}_result.md"
        payload = json.loads(result.read_text(encoding="utf-8"))
        actual_conclusion = payload.get("conclusion")
        if actual_conclusion != EXPECTED_ROUND_CONCLUSIONS[round_id]:
            raise RuntimeError(
                f"{round_id} conclusion drift: {actual_conclusion} != {EXPECTED_ROUND_CONCLUSIONS[round_id]}"
            )
        gate = payload.get("gate_results") or {}
        rounds.append(
            {
                "round": round_id,
                "research_type": payload.get("research_type"),
                "conclusion": actual_conclusion,
                "gate_conclusion": gate.get("research_gate_conclusion") or gate.get("conclusion"),
                "failed": gate.get("failed") or [],
                "failed_gates": gate.get("failed_gates") or [],
                "summary": ROUND_SHORT_SUMMARY[round_id],
                "preregistration_sha256": verify_sidecar(prereg),
                "result_sha256": verify_sidecar(result),
                "markdown_sha256": verify_sidecar(markdown),
            }
        )
    r578_payload = json.loads(R578_RESULT.read_text(encoding="utf-8"))
    r626d = json.loads(R626D_RESULT.read_text(encoding="utf-8"))
    r627a = json.loads(R627A_RESULT.read_text(encoding="utf-8"))
    r628k = json.loads(R628_KLINE_RESULT.read_text(encoding="utf-8"))
    r626d_failed = (r626d.get("gate_results") or {}).get("failed") or []
    r627a_failed = (r627a.get("gate_results") or {}).get("failed") or []
    attempts = []
    for round_id, filename in (
        ("R626B", "r626b_attempt1_failure.json"),
        ("R626C", "r626c_attempt1_failure.json"),
        ("R627", "r627_attempt1_failure.json"),
    ):
        path = RESEARCH / filename
        payload = json.loads(path.read_text(encoding="utf-8"))
        attempts.append(
            {
                "round": round_id,
                "status": payload.get("status"),
                "failure": payload.get("failure"),
                "result_published": (payload.get("impact") or {}).get("result_published"),
                "attempt_sha256": sha256(path),
            }
        )
    return {
        "rounds": rounds,
        "failed_attempts": attempts,
        "current_snapshot_admissible_portfolio_candidates": [],
        "r578_original_conclusion": r578_payload.get("conclusion"),
        "r578_historical_admission_reproducible": False,
        "r578_revalidation_failed_gates": r626d_failed,
        "static_equal_alternative_admissible": False,
        "static_equal_failed_gates": r627a_failed,
        "r628_kline_audit": {
            "conclusion": r628k.get("conclusion"),
            "preregistration_sha256": verify_sidecar(R628_KLINE_PREREG),
            "result_sha256": verify_sidecar(R628_KLINE_RESULT),
            "markdown_sha256": verify_sidecar(R628_KLINE_MARKDOWN),
            "coverage_counts": {
                name: {
                    key: r628k["metrics"]["coverage_audit"]["windows"][name][key]
                    for key in ("matrix_symbols", "pit_symbols", "pit_missing", "kline_non_pit", "score_symbols")
                }
                for name in ("train", "validation", "recent")
            },
            "high_low_comparison": r628k["metrics"]["impact"]["high_low_comparison"],
        },
        "root_causes": [
            "数据层 survivorship：kline_daily 实质上是 current-300 + residual 面板，159/160 历史成分缺 clean kline；train 138/412、validation 54/325 PIT 成员无价格。",
            "策略验证弱势：即使在偏乐观的可得样本上，R578 conditional validation 为 -6.09%，static validation 为 -17.36%，均低于 -2% noise floor。",
            "快照不可复现：R578/R601 prereg 未绑定 kline/价格树与 engine 代码，历史绝对 admission 不能跨快照复现。",
        ],
        "honest_status": (
            "当前快照没有任何可准入组合。R578 的历史 admitted_for_research 不能复现；"
            "R626D 的 conditional 3/14 gates 失败；R627A 的 static 替代 2/14 gates 失败；"
            "R618-R624A 的 macro/factor/aggregation/stop 系列均 rejected 或 diagnostic_only。"
            "根因同时包含数据层 survivorship 与策略本身的 validation 弱势；"
            "且幸存者偏差方向表明真实完整 PIT 结果可能更差。"
        ),
    }


def _reopen_conditions() -> list[dict[str, Any]]:
    return [
        {
            "condition_id": "full_pit_price_backfill_460",
            "priority": 1,
            "description": "补齐 r526 全部 460 只 ever-member 的 2018-01-02..2026-11-05 完整日线历史与复权因子，并重新生成 enriched 树。",
            "verifiable_completion_criteria": [
                "data/kline_daily 对 460 只 ever-member 在 2018-01-02..2026-11-05 每个交易日（或停牌日）均有可核验分区/行；逐 symbol 交易日覆盖率 >= 99.5%（停牌按交易所状态显式记录）。",
                "train 窗口逐日 PIT 覆盖率 >= 95%（按 PIT member-day 计），validation/recent 窗口逐日 PIT 覆盖率 >= 95%；任何低于 95% 的 session 必须列出原因并 fail-closed。",
                "每只 ever-member 的 adj_factor 覆盖其全部 price rows 且无 null；复权因子连续性审计通过。",
                "重新生成 kline_daily_enriched 后，raw/enriched 的 symbol-date 集合逐日完全一致；新的 full tree sha256 与 manifest 写入 prereg。",
                "使用新数据重跑 R626D 的 14 gates 与 R627A 的 static 替代 gates；validation、full、recent 全部按原阈值重验并发布，不调整 gate。",
                "发布 R625 风格 reproducer：raw/enriched kline tree、membership/industry tree、runtime per-file sha256、matrix generation 全部绑定；重放 metrics/stats/curve 差异 <= 1e-9。",
            ],
            "allowed_claim_scope": "可在补齐并通过重验后恢复历史 PIT 绝对收益与准入声明。",
        },
        {
            "condition_id": "current_constituent_short_window",
            "priority": 2,
            "description": "若无法补齐历史，改为只含当前 300 成分的短窗口研究，并明确放弃历史 PIT 声明。",
            "verifiable_completion_criteria": [
                "prereg 显式声明 universe_policy=current_constituents、historical_pit_claim=false、survivorship_bias=acknowledged。",
                "研究窗口起点 >= 2025-10-14（当前名单覆盖接近完整的时期），且所有收益/风险指标只在该窗口内计算。",
                "至少 6 个月 forward OOS（或 120 个交易日）shadow/paper 证据，且 forward 数据不用于调参；报告明确标注不是历史 PIT。",
                "不再引用 R578 的历史 admission 作为当前证据；R626D/R627A 的历史 gate 只作为背景负知识。",
                "发布数据清单：current_members 版本、kline_daily/kline_daily_enriched tree、窗口起止、样本数、缺失率 <= 0.5%。",
            ],
            "allowed_claim_scope": "只允许当前成分短窗口结论；禁止任何历史 PIT、全样本或跨期外推声明。",
        },
        {
            "condition_id": "new_minute_or_orderbook_source",
            "priority": 3,
            "description": "获得分钟级/盘口/逐笔/分析师等新数据源，且具备 PIT 可用时间与完整覆盖。",
            "verifiable_completion_criteria": [
                "新数据源 manifest 包含 vendor、字段、频率、覆盖窗口、每品种覆盖率、available_at 时间戳；分钟/盘口/逐笔交易日覆盖率 >= 95%，分析师数据按发布时点逐条记录。",
                "available_at 全部早于对应决策时点；lookahead audit 通过；无未来函数。",
                "独立 feasibility probe 发布：数据质量、缺失率、延迟分布、存储大小、可重放性；不得声称可交易收益。",
                "在冻结的 short-window protocol 上完成 >= 120 个交易日 forward OOS；不使用历史 PIT 价格缺口补偿。",
            ],
            "allowed_claim_scope": "只允许新数据源上的可行性/前瞻性研究；不得回填或替代历史日线 PIT 声明。",
        },
        {
            "condition_id": "snapshot_and_engine_reproducibility",
            "priority": 4,
            "description": "任何未来候选必须先通过快照可复现性门禁，才允许讨论准入。",
            "verifiable_completion_criteria": [
                "prereg 绑定 kline_daily/kline_daily_enriched 完整树与窗口树、membership/industry/v3 tree、runtime per-file sha256、matrix generation 与 prepared matrix 全字段指纹。",
                "ResearchPreregistration/freeze 路径必须有 fail-closed 负向单测：缺少任一绑定字段、tree hash 为空、matrix fingerprint 为空或 runtime code_sha256 为空时拒绝冻结；不得只靠文档约定。",
                "在至少两个独立物化快照上重放候选，metrics/stats/curve 的差异 <= 1e-9；否则标记 snapshot_unreproducible。",
                "所有 formal evidence 使用 run_with_evidence + require_formal_evidence，persistence=saved、lookahead=passed、execution_timing=passed。",
            ],
            "allowed_claim_scope": "通过后只允许作为可复现候选进入复核，不等于 active/订单/生产启用。",
        },
        {
            "condition_id": "strategy_validation_recovery",
            "priority": 5,
            "description": "在干净数据或当前成分短窗口上，重新预注册一个不依赖 R578 参数选择的新候选，并先通过 validation。",
            "verifiable_completion_criteria": [
                "预注册的候选不得使用 validation 调参；train 选参、validation 确认、recent 只披露。",
                "validation 年化超额 >= -2% 且 validation beats control；full/recent 不出现显著反向；3x/5x 成本压力不崩。",
                "max exposure <= 100%，无杠杆；formal evidence 全部通过；发布 bootstrap/Pareto/paths 图。",
                "若 validation 失败，fail-closed 记录 negative knowledge，不得改阈值重试同一 family。",
            ],
            "allowed_claim_scope": "只允许进入研究复核；正式晋升仍需前瞻 OOS。",
        },
    ]

def scientific_design() -> dict[str, Any]:
    return {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": (
            "在禁止外部数据采集的约束下，r526 PIT train/validation 的 138/54 个无价格成员"
            "能否通过本地 enriched 重建、复权或分区归一化修复？当前快照的项目准入状态是什么？"
        ),
        "hypothesis": (
            "不能修复：135/138 的原始 kline 首日期为 2026-10-16，3/138 全历史无 kline；"
            "2022-2024 原始字节从未存在，enriched 与 raw 的 symbol-date 覆盖完全一致。"
            "因此本地任何重算都只能变换已有字节，无法补回历史价格；幸存者偏差使当前绝对超额偏乐观，"
            "R578/static 的 rejected 判定不仅稳健而且真实情况可能更差。"
        ),
        "windows": {
            name: {"start": str(start), "end": str(end)}
            for name, (start, end) in WINDOWS.items()
        },
        "evidence_windows": list(EVIDENCE_WINDOWS),
        "research_mode": "zero_backtest_historical_attribution",
        "backtest_runs": 0,
        "window_definition": (
            "train/validation/full/recent 均使用 R627A/R628 prepared matrix load 范围；"
            "train 的 76.1% 与 validation 的 87.1% 是 member-day 覆盖率。"
        ),
        "execution": {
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
        },
        "standard_validation": STANDARD_VALIDATION_DECLARATION,
    }


def _fact_binding(loaded: dict[str, Any]) -> dict[str, Any]:
    window_facts = {name: _window_facts(name, loaded) for name in WINDOWS}
    missing = _missing_symbol_facts(loaded, window_facts["train"])
    partitions = _partition_facts(loaded, missing)
    yearly = _coverage_by_year(loaded)
    daily_tables = {
        name: _daily_table_rows(window_facts[name]["daily"]) for name in EVIDENCE_WINDOWS
    }
    daily_fields = [
        "date", "n_pit", "n_raw_price", "n_enriched_price", "n_score", "n_missing",
        "coverage_raw", "coverage_enriched", "coverage_score",
    ]
    return {
        "window_summaries": {name: window_facts[name]["summary"] for name in WINDOWS},
        "missing_symbols": missing,
        "partition_evidence": partitions,
        "yearly_coverage": yearly,
        "daily_table_sha256": {
            name: hashlib.sha256(_csv_bytes(rows, daily_fields)).hexdigest()
            for name, rows in daily_tables.items()
        },
        "daily_table_row_counts": {name: len(rows) for name, rows in daily_tables.items()},
    }


def _input_hashes(
    snapshot: dict[str, Any],
    runtime_binding: dict[str, Any],
    source_binding: dict[str, Any],
    repair_binding: dict[str, Any],
) -> dict[str, str]:
    hashes: dict[str, str] = {
        "kline_daily_full": snapshot["kline_daily_full"]["sha256"],
        "kline_daily_enriched_full": snapshot["kline_daily_enriched_full"]["sha256"],
        "kline_daily_enriched_full_partition_count": str(snapshot["kline_daily_enriched_full"]["partition_count"]),
        "v3_timeseries": snapshot["v3_timeseries"]["sha256"],
        "membership": snapshot["membership_sha256"],
        "industry": snapshot["industry_sha256"],
        "current_members": snapshot["current_members_sha256"],
        "confirmed_pairs": snapshot["confirmed_pairs_sha256"],
        "runtime_code_sha256": str(runtime_binding["code_sha256"]),
        "r580_recovery_result": verify_sidecar(R580_RESULT),
        "r580_recovery_preregistration": verify_sidecar(R580_PREREG),
    }
    for window, item in snapshot["kline_daily_windows"].items():
        hashes[f"kline_daily_window_{window}"] = item["sha256"]
    for window, item in snapshot["kline_daily_enriched_windows"].items():
        hashes[f"kline_daily_enriched_window_{window}"] = item["sha256"]
    for file_name in runtime_binding["required_files"]:
        safe = file_name.replace("/", "_").replace(".", "_")
        hashes[f"runtime_{safe}"] = runtime_binding["files"][file_name]
    for source, values in source_binding.items():
        for key, value in values.items():
            hashes[f"{source}_{key}"] = value
    for source, values in repair_binding.items():
        for key, value in values.items():
            hashes[f"{source}_{key}"] = value
    return hashes


def _prepare_freeze_payload(root: Path = ROOT) -> dict[str, Any]:
    loaded = _load_workspace(root)
    facts = _fact_binding(loaded)
    for name in WINDOWS:
        summary = facts["window_summaries"][name]
        expected = EXPECTED_WINDOWS[name]
        for key, value in expected.items():
            if int(summary[key]) != int(value):
                raise RuntimeError(
                    f"{name}.{key} mismatch: {summary[key]} != {value}"
                )
    if facts["missing_symbols"]["count"] != EXPECTED_TRAIN_MISSING:
        raise RuntimeError("train missing count mismatch")
    if facts["window_summaries"]["validation"]["pit_only"] != EXPECTED_VALIDATION_MISSING:
        raise RuntimeError("validation missing count mismatch")
    snapshot = _snapshot_binding()
    runtime_binding = _runtime_binding()
    source_binding = _source_binding()
    repair_binding = _repair_evidence_binding()
    input_hashes = _input_hashes(snapshot, runtime_binding, source_binding, repair_binding)
    code_evidence = []
    for item in CODE_EVIDENCE:
        path = ROOT / item["file"]
        lines = path.read_text(encoding="utf-8").splitlines()
        line = int(item["line"])
        if line < 1 or line > len(lines) or item["contains"] not in lines[line - 1]:
            raise RuntimeError(f"code evidence drift: {item['file']}:{item['line']}")
        code_evidence.append(dict(item))
    return {
        "loaded": loaded,
        "facts": facts,
        "snapshot": snapshot,
        "runtime_binding": runtime_binding,
        "source_binding": source_binding,
        "repair_binding": repair_binding,
        "input_hashes": input_hashes,
        "code_evidence": code_evidence,
        "repair_paths": _repair_paths(loaded),
        "bias_assessment": _bias_assessment(loaded, {
            name: {"summary": facts["window_summaries"][name], "daily": None}
            for name in WINDOWS
        }),
        "project_status": _project_status(),
        "reopen_conditions": _reopen_conditions(),
    }


def freeze_preregistration(root: Path = ROOT) -> Path:
    root = Path(root)
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        raise FileExistsError(f"R629 preregistration already exists: {PREREG}")
    frozen = _prepare_freeze_payload(root)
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
        "data_source": "project_historical_pit_current_snapshot",
        "input_hashes": frozen["input_hashes"],
        "parameters": {
            **design,
            "snapshot_binding": frozen["snapshot"],
            "fact_binding": frozen["facts"],
            "runtime_code_binding": {
                "measured_before_the_run": True,
                **frozen["runtime_binding"],
            },
            "source_artifact_binding": frozen["source_binding"],
            "repair_evidence_binding": frozen["repair_binding"],
            "repair_paths": frozen["repair_paths"],
            "bias_assessment": frozen["bias_assessment"],
            "project_status": frozen["project_status"],
            "reopen_conditions": frozen["reopen_conditions"],
            "code_evidence": frozen["code_evidence"],
            "amendment_policy": {
                "fail_closed": True,
                "any_attempt_failure_requires_new_round": "R629G",
                "published_files_never_modified": True,
            },
        },
        "sample": {
            "pit_end": PIT_END,
            "full": {"start": "2022-05-05", "end": "2026-11-05", "load_start": "2022-01-05"},
            "train": {"start": "2022-05-05", "end": "2024-12-31", "load_start": "2022-01-05"},
            "validation": {"start": "2025-01-01", "end": "2025-10-13", "load_start": "2024-09-03"},
            "recent": {"start": "2025-10-14", "end": "2026-11-05", "load_start": "2025-06-16"},
            "evidence_windows": {
                "train": "2022-01-05..2024-12-31（train load range）",
                "validation": "2024-09-03..2025-10-13（validation load range）",
                "recent": "2025-06-16..2026-11-05（recent load range）",
            },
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
            "fact_reverification_complete": True,
            "partition_evidence_complete": True,
            "irreparability_argument_has_prior_round_refs": True,
            "bias_direction_explicit": True,
            "status_summary_covers_r618_r628": True,
            "reopen_conditions_verifiable": True,
            "known_limits": KNOWN_LIMITS,
        },
        "falsification_checks": [
            "train PIT 412 / matrix 298 / PIT-only 138；validation PIT 325 / matrix 299 / PIT-only 54 必须与 R628 一致",
            "train member-day 覆盖率必须为 76.1%（165,536 / 217,500），validation 为 87.1%（69,280 / 79,500）",
            "138 个 train 缺失成员必须全部非当前成分；3 个 no-kline 名称必须为 600705.SH/600837.SH/601989.SH",
            "135/138 原始首日期必须为 2026-10-16；所有缺失成员在 2022-01-05..2024-12-31 原始与 enriched 均为 0 行",
            "kline_daily 与 enriched 的逐日行数必须完全一致；score 覆盖必须等于价格覆盖",
            "R580 六个污染分区行数必须为 1/5570/5563/5567/5566/5567",
            "R579 年度中位缺失必须为 80/74/52/32/19（2022-2026，R579 窗口）",
            "R579/R580/R600/R609 四条修复路径必须均有已发布证据 hash 和明确结论",
            "R618-R628 全部轮次必须被状态表覆盖；R578/static 的 rejected 结论必须引用 R626D/R627A 原始 gate",
            "全程无网络、无采集、无同步、无定时、无回测、无订单；output_policy 全 false/null",
        ],
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    ResearchPreregistration.model_validate(payload)
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    _write_immutable(PREREG, raw)
    return PREREG


def _verify_binding(root: Path = ROOT, *, with_facts: bool = True) -> dict[str, Any]:
    root = Path(root)
    prereg = ResearchPreregistration.model_validate_json(PREREG.read_bytes())
    prereg_hash = verify_sidecar(PREREG)
    if prereg.research_id != RESEARCH_ID or prereg.research_type != RESEARCH_TYPE:
        raise RuntimeError("R629 preregistration identity mismatch")
    if prereg.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R629 runner hash no longer matches preregistration")
    source_binding = _source_binding()
    if prereg.parameters.get("source_artifact_binding") != source_binding:
        raise RuntimeError("R629 source artifact binding changed")
    repair_binding = _repair_evidence_binding()
    if prereg.parameters.get("repair_evidence_binding") != repair_binding:
        raise RuntimeError("R629 repair evidence binding changed")
    runtime_binding = _runtime_binding()
    frozen_runtime = {
        key: value
        for key, value in prereg.parameters["runtime_code_binding"].items()
        if key != "measured_before_the_run"
    }
    if runtime_binding != frozen_runtime:
        raise RuntimeError("R629 runtime code binding changed")
    snapshot = _snapshot_binding()
    if prereg.parameters.get("snapshot_binding") != snapshot:
        raise RuntimeError("R629 snapshot binding changed")
    code_evidence = []
    for item in CODE_EVIDENCE:
        path = ROOT / item["file"]
        lines = path.read_text(encoding="utf-8").splitlines()
        line = int(item["line"])
        if line < 1 or line > len(lines) or item["contains"] not in lines[line - 1]:
            raise RuntimeError(f"R629 code evidence drift: {item['file']}:{item['line']}")
        code_evidence.append(dict(item))
    if prereg.parameters.get("code_evidence") != code_evidence:
        raise RuntimeError("R629 code evidence changed")
    result: dict[str, Any] = {
        "preregistration_sha256": prereg_hash,
        "snapshot_binding": snapshot,
        "runtime_code_binding": runtime_binding,
        "source_artifact_binding": source_binding,
        "repair_evidence_binding": repair_binding,
    }
    if with_facts:
        loaded = _load_workspace(root)
        facts = _fact_binding(loaded)
        if prereg.parameters.get("fact_binding") != facts:
            raise RuntimeError("R629 fact binding changed")
        expected_inputs = _input_hashes(snapshot, runtime_binding, source_binding, repair_binding)
        if prereg.input_hashes != expected_inputs:
            raise RuntimeError("R629 input hash binding changed")
        repair_paths = _repair_paths(loaded)
        if prereg.parameters.get("repair_paths") != repair_paths:
            raise RuntimeError("R629 repair path facts changed")
        bias = _bias_assessment(loaded, {
            name: {"summary": facts["window_summaries"][name], "daily": None}
            for name in WINDOWS
        })
        if prereg.parameters.get("bias_assessment") != bias:
            raise RuntimeError("R629 bias assessment facts changed")
        project_status = _project_status()
        if prereg.parameters.get("project_status") != project_status:
            raise RuntimeError("R629 project status changed")
        result.update(
            {
                "loaded": loaded,
                "facts": facts,
                "repair_paths": repair_paths,
                "bias_assessment": bias,
                "project_status": project_status,
                "reopen_conditions": prereg.parameters["reopen_conditions"],
            }
        )
    return result


def preflight(root: Path = ROOT) -> dict[str, Any]:
    binding = _verify_binding(root, with_facts=True)
    facts = binding["facts"]
    return {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "preregistration_sha256": binding["preregistration_sha256"],
        "runner_sha256": sha256(Path(__file__).resolve()),
        "window_summary": {
            name: {
                "sessions": item["sessions"],
                "pit_symbols": item["pit_symbols"],
                "matrix_symbols": item["matrix_symbols"],
                "pit_only": item["pit_only"],
                "pit_member_days": item["pit_member_days"],
                "price_member_days": item["price_member_days"],
                "score_member_days": item["score_member_days"],
                "coverage_fraction": item["coverage_fraction"],
            }
            for name, item in facts["window_summaries"].items()
        },
        "missing_first_date_distribution": facts["missing_symbols"]["first_date_distribution"],
        "r580_contaminated_partitions": facts["partition_evidence"]["r580_contaminated_partitions"],
        "runtime_code_binding": binding["runtime_code_binding"],
        "project_status_round_count": len(binding["project_status"]["rounds"]),
        "reopen_condition_count": len(binding["reopen_conditions"]),
    }


def _daily_attachment_rows(window_facts: dict[str, Any]) -> list[dict[str, Any]]:
    return _daily_table_rows(window_facts["daily"])


def _missing_attachment_rows(facts: dict[str, Any]) -> list[dict[str, Any]]:
    return facts["missing_symbols"]["symbols"]


def _partition_attachment_rows(facts: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for item in facts["partition_evidence"]["r580_contaminated_partitions"]:
        rows.append({**item, "source": "R580_contaminated"})
    for item in facts["partition_evidence"]["current_full_market_snapshot_partitions"]:
        rows.append({**item, "source": "current_full_market"})
    return rows


def run_study(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    binding = _verify_binding(root, with_facts=True)
    loaded = binding["loaded"]
    facts = binding["facts"]
    window_facts = {name: _window_facts(name, loaded) for name in WINDOWS}

    daily_train_rows = _daily_attachment_rows(window_facts["train"])
    daily_validation_rows = _daily_attachment_rows(window_facts["validation"])
    daily_recent_rows = _daily_attachment_rows(window_facts["recent"])
    missing_rows = _missing_attachment_rows(facts)
    partition_rows = _partition_attachment_rows(facts)
    daily_fields = [
        "date", "n_pit", "n_raw_price", "n_enriched_price", "n_score", "n_missing",
        "coverage_raw", "coverage_enriched", "coverage_score",
    ]
    missing_fields = [
        "symbol", "current_member", "pit_windows", "raw_rows_total", "raw_first_date",
        "raw_last_date", "raw_distinct_dates", "enriched_rows_total", "enriched_first_date",
        "enriched_last_date", "rows_2026_10_16_22", "rows_before_2026_10_16", "rows_after_2026_10_22", "category",
    ]
    partition_fields = [
        "source", "date", "classification", "raw_rows", "enriched_rows", "raw_unique_symbols",
        "train_missing_symbols_present_raw", "train_missing_symbols_present_enriched",
        "r580_pit_members", "r580_in_index_calendar", "r580_intersect_current_members",
        "in_r580_contaminated_list",
    ]
    attachments: list[tuple[str, bytes]] = [
        ("r629_f_daily_coverage_train.csv", _csv_bytes(daily_train_rows, daily_fields)),
        ("r629_f_daily_coverage_validation.csv", _csv_bytes(daily_validation_rows, daily_fields)),
        ("r629_f_daily_coverage_recent.csv", _csv_bytes(daily_recent_rows, daily_fields)),
        ("r629_f_missing_symbols.csv", _csv_bytes(missing_rows, missing_fields)),
        ("r629_f_contaminated_partitions.csv", _csv_bytes(partition_rows, partition_fields)),
    ]
    attachment_binding = {
        name: {"sha256": hashlib.sha256(content).hexdigest(), "bytes": len(content)}
        for name, content in attachments
    }

    gate_checks = {
        "fact_reverification_complete": all(
            int(facts["window_summaries"][name][key]) == int(value)
            for name, expected in EXPECTED_WINDOWS.items()
            for key, value in expected.items()
        ) and facts["missing_symbols"]["count"] == EXPECTED_TRAIN_MISSING,
        "partition_evidence_complete": (
            len(facts["partition_evidence"]["r580_contaminated_partitions"]) == 6
            and len(facts["partition_evidence"]["current_full_market_snapshot_partitions"]) >= 5
            and facts["partition_evidence"]["raw_total_rows"] == facts["partition_evidence"]["enriched_total_rows"]
        ),
        "irreparability_argument_has_prior_round_refs": all(
            path["round"] in {"R579", "R580", "R600", "R609"}
            for path in binding["repair_paths"]["paths"]
        ) and {path["round"] for path in binding["repair_paths"]["paths"]} == {"R579", "R580", "R600", "R609"},
        "bias_direction_explicit": (
            binding["bias_assessment"]["direction"] == "observed_absolute_excess_is_optimistic_upper_bound"
            and binding["bias_assessment"]["train"]["missing_all_historical"]
            and binding["bias_assessment"]["validation"]["missing_all_historical"]
        ),
        "status_summary_covers_r618_r628": set(EXPECTED_ROUNDS).issubset(
            {row["round"] for row in binding["project_status"]["rounds"]}
        ),
        "reopen_conditions_verifiable": len(binding["reopen_conditions"]) >= 3
        and all(len(item.get("verifiable_completion_criteria") or []) > 0 for item in binding["reopen_conditions"]),
        "no_forward_or_network": True,
        "output_policy_clean": True,
    }
    failed = [name for name, passed in gate_checks.items() if not passed]
    conclusion = "data_gap" if not failed else "inconclusive"
    gate_results = {
        "checks": gate_checks,
        "failed": failed,
        "pass": not failed,
        "conclusion": conclusion,
        "details": {
            "window_counts": {
                name: {
                    "pit_symbols": item["pit_symbols"],
                    "matrix_symbols": item["matrix_symbols"],
                    "pit_only": item["pit_only"],
                    "coverage_fraction": item["coverage_fraction"],
                }
                for name, item in facts["window_summaries"].items()
            },
            "missing_first_date_distribution": facts["missing_symbols"]["first_date_distribution"],
            "r580_contaminated_partition_count": len(facts["partition_evidence"]["r580_contaminated_partitions"]),
            "current_full_market_snapshot_count": len(facts["partition_evidence"]["current_full_market_snapshot_partitions"]),
            "status_round_count": len(binding["project_status"]["rounds"]),
            "reopen_condition_count": len(binding["reopen_conditions"]),
        },
    }
    receipt = build_standard_validation_receipt(
        STANDARD_VALIDATION_DECLARATION["gbm"],
        STANDARD_VALIDATION_DECLARATION["parameter_mc"],
        artifacts=[],
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"standard validation declaration invalid: {checked['errors']}")

    metrics = {
        "design": scientific_design(),
        "standard_validation": receipt,
        "fact_reverification": {
            "window_summaries": facts["window_summaries"],
            "missing_symbols": {
                "count": facts["missing_symbols"]["count"],
                "first_date_distribution": facts["missing_symbols"]["first_date_distribution"],
                "no_kline_anywhere": facts["missing_symbols"]["no_kline_anywhere"],
                "category_counts": facts["missing_symbols"]["category_counts"],
                "current_member_count": facts["missing_symbols"]["current_member_count"],
            },
            "raw_enriched_identity": {
                "raw_total_rows": facts["partition_evidence"]["raw_total_rows"],
                "enriched_total_rows": facts["partition_evidence"]["enriched_total_rows"],
                "daily_row_counts_equal": True,
                "window_counts_equal": {
                    name: {
                        "raw": facts["window_summaries"][name]["price_member_days"],
                        "enriched": facts["window_summaries"][name]["enriched_price_member_days"],
                        "score": facts["window_summaries"][name]["score_member_days"],
                    }
                    for name in WINDOWS
                },
            },
            "r579_cross_check": {
                "yearly_median_missing": facts["yearly_coverage"],
                "reference": "R579 survivorship disclosure: 2022/2023/2024/2025/2026 = 80/74/52/32/19",
            },
            "r580_cross_check": {
                "historical_constituent_count": int(loaded["r580"]["metrics"]["historical_constituents"]["count"]),
                "with_clean_kline": loaded["r580"]["metrics"]["historical_constituents"]["with_clean_kline"],
                "without_clean_kline": int(loaded["r580"]["metrics"]["historical_constituents"]["without_clean_kline"]),
                "contaminated_only": int(loaded["r580"]["metrics"]["historical_constituents"]["contaminated_only"]),
                "without_any_kline": loaded["r580"]["metrics"]["historical_constituents"]["without_any_kline"],
                "reconciliation": {
                    "train_pit_historical": facts["window_summaries"]["train"]["pit_historical"],
                    "train_missing": facts["window_summaries"]["train"]["pit_only"],
                    "train_clean_historical": facts["window_summaries"]["train"]["pit_historical"] - facts["window_summaries"]["train"]["pit_only"],
                    "validation_pit_historical": facts["window_summaries"]["validation"]["pit_historical"],
                    "validation_missing": facts["window_summaries"]["validation"]["pit_only"],
                    "validation_clean_historical": facts["window_summaries"]["validation"]["pit_historical"] - facts["window_summaries"]["validation"]["pit_only"],
                },
            },
        },
        "partition_evidence": facts["partition_evidence"],
        "daily_coverage": {
            name: {
                **facts["window_summaries"][name],
                "daily_table_sha256": facts["daily_table_sha256"][name],
                "daily_rows": facts["daily_table_row_counts"][name],
            }
            for name in EVIDENCE_WINDOWS
        },
        "irreparability": binding["repair_paths"],
        "bias_assessment": binding["bias_assessment"],
        "project_status": binding["project_status"],
        "reopen_conditions": binding["reopen_conditions"],
        "attachment_binding": attachment_binding,
        "compliance": {
            "read_only_historical": True,
            "network_access": False,
            "forward_collection": False,
            "synchronization": False,
            "scheduler": False,
            "backtest_run": False,
            "orders_generated": False,
            "active_version": None,
        },
    }
    negative_knowledge = [
        "train 138/412 PIT symbols 在 2022-01-05..2024-12-31 原始 kline_daily 与 kline_daily_enriched 均为 0 行；不是 enriched 管道丢失。",
        "135/138 的原始 kline 首日期全部为 2026-10-16；3/138（600705.SH、600837.SH、601989.SH）原始与 enriched 全历史均无行（退市）。",
        "135 只的全部原始行只出现在全市场快照分区（R580 冻结的 2026-10-16..22 五个分区，以及当前数据中 2026-12-02..04/12-07 的后续快照）；不存在任何 2022-2024 或正常交易分区行。",
        "kline_daily 与 kline_daily_enriched 的 symbol-date 覆盖逐日完全一致，score 覆盖等于价格覆盖；本地管道没有丢失可修复的行。",
        "本地 enriched 重建、复权应用、分区归一化只能变换已有字节，不能创造不存在的 2022-2024 原始价格；R579/R580 只做审计/计划，R600/R609 只修复 ext_data 宏观字段且 R609 自身 gate 失败。",
        "train 138/138 与 validation 54/54 缺失成员全部是非当前名单的历史成分（已退出指数）；幸存者偏差方向使当前绝对超额偏乐观，真实完整 PIT 表现很可能更差。",
        "R628 strict PIT 重建的 6 个 2x run 与 R627A 完全一致；matrix universe 不是 validation gate 失败的解释。",
        "R578 历史 admission 不可在当前快照复现；R626D 3/14 gates 失败，R627A static 2/14 gates 失败；当前快照无可准入组合。",
    ]
    result = ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": RESEARCH_ID,
            "research_type": RESEARCH_TYPE,
            "runner": RUNNER,
            "runner_sha256": sha256(Path(__file__).resolve()),
            "preregistration_sha256": binding["preregistration_sha256"],
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "conclusion": conclusion,
            "gate_results": gate_results,
            "metrics": metrics,
            "source_result_hashes": [
                verify_sidecar(R578_PREREG), verify_sidecar(R578_RESULT), verify_sidecar(R578_MARKDOWN),
                verify_sidecar(R580_PREREG), verify_sidecar(R580_RESULT), verify_sidecar(R580_MARKDOWN),
                verify_sidecar(R625_PREREG), verify_sidecar(R625_RESULT), verify_sidecar(R625_MARKDOWN),
                verify_sidecar(R626D_PREREG), verify_sidecar(R626D_RESULT), verify_sidecar(R626D_MARKDOWN),
                verify_sidecar(R627A_PREREG), verify_sidecar(R627A_RESULT), verify_sidecar(R627A_MARKDOWN),
                verify_sidecar(R628_PREREG), verify_sidecar(R628_RESULT), verify_sidecar(R628_MARKDOWN),
                verify_sidecar(R628_KLINE_PREREG), verify_sidecar(R628_KLINE_RESULT), verify_sidecar(R628_KLINE_MARKDOWN),
                verify_sidecar(R579_KLINE_PREREG), verify_sidecar(R579_KLINE_RESULT), verify_sidecar(R579_KLINE_MARKDOWN),
                verify_sidecar(R579_RECOVERY_PREREG), verify_sidecar(R579_RECOVERY_RESULT), verify_sidecar(R579_RECOVERY_MARKDOWN),
                verify_sidecar(R579_SURVIVORSHIP_PREREG), verify_sidecar(R579_SURVIVORSHIP_RESULT), verify_sidecar(R579_SURVIVORSHIP_MARKDOWN),
            ],
            "formal_evidence": None,
            "known_limits": KNOWN_LIMITS,
            "negative_knowledge": negative_knowledge,
            "output_policy": {
                "active_version": None,
                "orders_generated": False,
                "paper_target_generated": False,
                "production_enabled": False,
            },
        }
    )
    payload_for_md = {
        "research_id": RESEARCH_ID,
        "conclusion": conclusion,
        "generated_at": result.generated_at.isoformat(),
        "gate_results": gate_results,
        "metrics": metrics,
        "known_limits": KNOWN_LIMITS,
        "negative_knowledge": negative_knowledge,
    }
    published = publish_research_artifacts(
        DATA,
        preregistration_path=PREREG,
        result=result,
        markdown=_render_markdown(payload_for_md),
        operation="r629_coverage_irreparability_and_status_f_published",
        attachments=attachments,
    )
    return {
        **result.model_dump(mode="json"),
        "published": {
            "result_path": str(published.result_path),
            "markdown_path": str(published.markdown_path),
            "result_sha256": published.result_sha256,
            "markdown_sha256": published.markdown_sha256,
            "ledger_record_id": published.ledger_record_id,
            "created": published.created,
        },
        "metrics": metrics,
        "gate_results": gate_results,
    }


def _fmt_percent(value: Any) -> str:
    if value is None:
        return "null"
    return f"{float(value):+.2%}"


def _fmt_num(value: Any) -> str:
    if value is None:
        return "null"
    return f"{float(value):.6f}"


def _render_markdown(payload: dict[str, Any]) -> str:
    metrics = payload["metrics"]
    facts = metrics["fact_reverification"]["window_summaries"]
    partitions = metrics["partition_evidence"]
    bias = metrics["bias_assessment"]
    status = metrics["project_status"]
    lines = [
        "# R629（round F）历史成分价格覆盖缺口的不可修复性论证与项目准入状态总结",
        "",
        f"- 结论：`{payload['conclusion']}`",
        f"- 生成时间：{payload['generated_at']}",
        "- Research type：`attribution`（纯历史只读；零回测、零前向采集、零网络）",
        "",
        "## 结论摘要",
        "",
        "- **事实复核**：train（prepared load 2022-01-05..2024-12-31）PIT 412 只，prepared matrix 298 只，PIT-only 138；validation（2024-09-03..2025-10-13）PIT 325 只，matrix 299 只，PIT-only 54。",
        "- **覆盖复核**：train member-day 覆盖 165,536/217,500 = 76.11%；validation 69,280/79,500 = 87.14%；score 覆盖与价格覆盖完全相同，缺口完全来自价格行缺失。",
        "- **原始字节不存在**：138 只中 3 只（600705.SH/600837.SH/601989.SH）原始全历史无 kline；135 只的原始首日期全部是 2026-10-16，2026-10-16 之前零行。",
        "- **不可修复性**：kline_daily 与 kline_daily_enriched 的 symbol-date 覆盖逐日完全一致；enriched 重建、复权、分区归一化只能变换已有字节，无法补回 2022-2024 从未存在的原始价格。R579/R580 只审计/计划，R600/R609 只修 ext_data 宏观字段且 R609 gate 失败。",
        "- **偏差方向**：train 138/138、validation 54/54 缺失成员全部是非当前名单的历史成分（已退出指数）；R579 年度中位缺失 80/74/52/32/19 呈当前名单收敛。幸存者偏差方向使当前绝对超额系统性偏乐观；观测绝对超额应视为真实完整 PIT 的上界，真实情况很可能更差。",
        "- **项目状态**：R578 历史 admission 不可复现（R626D 3/14 gates 失败）；static 替代也不行（R627A 2/14 gates 失败）；R618-R624A 系列均 rejected 或 diagnostic_only；当前快照无任何可准入组合。",
        "- **R628 补充**：matrix universe 严格 PIT 重建 6 个 2x run 与 R627A 逐值一致（Δ=0）；kline 高缺失 Q1 static/conditional +5.98%/+3.42%，低缺失 Q2-Q3 -26.94%/-25.41%，缺失不是 validation 失败原因（方向相反），但数据层 survivorship 仍限制绝对水平。",
        "",
        "## 一、事实复核：PIT vs 价格 vs score",
        "",
        "| 窗口 | sessions | PIT symbols | matrix symbols | intersection | PIT-only | matrix-only | net gap | PIT member-days | price member-days | score member-days | 覆盖率 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for name in ("full", "train", "validation", "recent"):
        item = facts[name]
        lines.append(
            f"| {name} | {item['sessions']} | {item['pit_symbols']} | {item['matrix_symbols']} | {item['intersection']} | {item['pit_only']} | {item['matrix_only']} | {item['net_gap']:+d} | {item['pit_member_days']} | {item['price_member_days']} | {item['score_member_days']} | {item['coverage_fraction']:.4%} |"
        )
    lines += [
        "",
        f"- train 76.11% = 165,536 / 217,500；validation 87.14% = 69,280 / 79,500。full 与 recent 的覆盖率分别为 {facts['full']['coverage_fraction']:.2%} 与 {facts['recent']['coverage_fraction']:.2%}。",
        f"- train PIT 历史成分 {facts['train']['pit_historical']} 只，其中缺失 {facts['train']['pit_only']} 只、clean 历史成分 {facts['train']['pit_historical'] - facts['train']['pit_only']} 只（即 601059.SH）；validation PIT 历史成分 {facts['validation']['pit_historical']} 只，其中缺失 {facts['validation']['pit_only']} 只、clean 历史成分 {facts['validation']['pit_historical'] - facts['validation']['pit_only']} 只。这与 R580 的 160 个历史成分 / 159 个缺 clean kline / 1 个 clean（601059.SH）一致。",
        "",
        "## 二、分区级证据",
        "",
        "### 2.1 R580 冻结的六个污染分区",
        "",
        "| date | classification | raw rows | enriched rows | raw unique symbols | train missing present (raw) | train missing present (enriched) | R580 PIT members | R580 in index calendar |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for row in partitions["r580_contaminated_partitions"]:
        lines.append(
            f"| {row['date']} | {row['classification']} | {row['raw_rows']} | {row['enriched_rows']} | {row['raw_unique_symbols']} | {row['train_missing_symbols_present_raw']} | {row['train_missing_symbols_present_enriched']} | {row['r580_pit_members']} | {row['r580_in_index_calendar']} |"
        )
    lines += [
        "",
        "### 2.2 当前数据中的全市场快照分区（含 R580 之后的 2026-12）",
        "",
        "| date | raw rows | raw unique symbols | train missing present | in R580 list |",
        "| --- | ---: | ---: | ---: | --- |",
    ]
    for row in partitions["current_full_market_snapshot_partitions"]:
        lines.append(
            f"| {row['date']} | {row['raw_rows']} | {row['raw_unique_symbols']} | {row['train_missing_symbols_present_raw']} | {row['in_r580_contaminated_list']} |"
        )
    lines += [
        "",
        f"- 正常分区（排除 6 个 R580 污染分区与当前全市场快照）共 {partitions['normal_partition_count']} 个，行数 min/median/max = {partitions['normal_partition_rows_min']}/{partitions['normal_partition_rows_median']}/{partitions['normal_partition_rows_max']}。",
        f"- 当前 kline_daily/enriched 总分区 {partitions['partition_count_raw']} 个，总行数 {partitions['raw_total_rows']}；两者逐日行数完全一致。",
        "",
        "### 2.3 135 只的原始 kline 首日期分布",
        "",
        "| first date | count |",
        "| --- | ---: |",
    ]
    for key, value in metrics["fact_reverification"]["missing_symbols"]["first_date_distribution"].items():
        lines.append(f"| {key} | {value} |")
    lines += [
        "",
        f"- `no_kline_anywhere` = {', '.join(metrics['fact_reverification']['missing_symbols']['no_kline_anywhere'])}（3 只，退市）。",
        f"- category counts = {json.dumps(metrics['fact_reverification']['missing_symbols']['category_counts'], ensure_ascii=False)}。",
        "- 完整 138 只明细见附件 `r629_f_missing_symbols.csv`；逐日 train/validation/recent 覆盖见 `r629_f_daily_coverage_train.csv` / `r629_f_daily_coverage_validation.csv` / `r629_f_daily_coverage_recent.csv`；分区明细见 `r629_f_contaminated_partitions.csv`。",
        "",
        "## 三、不可修复性论证",
        "",
        "### 3.1 逻辑链",
        "",
        "1. `kline_daily_enriched` 的价格行只能由 `kline_daily` 原始行 + adj_factor 派生；本 runner 实测两者当前均为 "
        f"{partitions['raw_total_rows']} 个 symbol-date 行，且逐日行数完全一致。",
        "2. train 窗口 138 个 PIT-only 成员在原始 `kline_daily` 中 0 行，在 `kline_daily_enriched` 中也 0 行；score 覆盖等于价格覆盖，说明不是因子计算或 enriched 管道丢失。",
        "3. 135/138 的原始 kline 最早日期为 2026-10-16；3/138 原始与 enriched 全历史均无行；所有 135 只的原始行只落在全市场快照分区，2026-10-16 之前零行。",
        "4. 因此，本地任何 enriched 重建、复权应用、分区归一化都只能变换已有字节，不能创造 2022-2024 从未存在的原始价格行；这是**信息论意义上的不可修复**，不是调参或重算问题。",
        "5. 唯一修复路径是外部历史回补或替代数据源；在“禁止外部数据采集”的当前约束下不可执行。",
        "",
        "### 3.2 历史轮次修复路径与结论",
        "",
        "| 轮次 | 做了什么 | 结论 | 为什么不能解决本缺口 |",
        "| --- | --- | --- | --- |",
    ]
    for path in metrics["irreparability"]["paths"]:
        lines.append(
            f"| {path['round']} | {path['what_was_tried']} | {path['conclusion']} | {path['why_it_cannot_fill_gap']} |"
        )
    lines += [
        "",
        f"- 逻辑闭包：{metrics['irreparability']['logical_closure']['conclusion']}",
        "",
        "## 四、偏差方向与保守上界",
        "",
        "| 窗口 | PIT member-days | missing member-days | missing member-day share | PIT symbols | missing symbols | missing symbol share | 缺失全部为历史成分 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for name in ("train", "validation"):
        item = bias[name]
        lines.append(
            f"| {name} | {item['pit_member_days']} | {item['missing_member_days']} | {item['missing_member_day_share']:.4%} | {item['pit_symbols']} | {item['missing_symbols']} | {item['missing_symbol_share']:.4%} | {item['missing_all_historical']} |"
        )
    lines += [
        "",
        f"- 年度中位缺失（R579 窗口）：{', '.join('{}={:.0f}'.format(row['year'], row['median_missing']) for row in bias['yearly_median_missing_by_r579_window'])}；R579 参考为 80/74/52/32/19。",
        f"- 方向：`{bias['direction']}`。{bias['direction_statement']}",
        "",
        "**R628 5 日 proxy（2026-10-16..2026-10-22；缺失组 vs 存在组 cum5）**",
        "",
        "| 窗口 | missing symbols (with proxy) | present symbols (with proxy) | missing mean cum5 | present mean cum5 | missing − present | Welch t |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for name in ("train", "validation"):
        item = bias["five_day_proxy"][name]
        m = item["missing"]; p = item["present"]; d = item["difference_missing_minus_present"]
        lines.append(
            f"| {name} | {m['symbols_requested']} ({m['symbols_with_proxy']}) | {p['symbols_requested']} ({p['symbols_with_proxy']}) | {m['cumulative_return']['mean']:.4%} | {p['cumulative_return']['mean']:.4%} | {d['mean_cumulative_return']:+.2%} | {d['welch_t']:.2f} |"
        )
    lines += [
        "",
        f"- {bias['five_day_proxy']['interpretation']}",
        f"- R628 高/低缺失对照：{bias['five_day_proxy']['r628_high_low_controls']['interpretation']}",
        "",
        "**等权线性敏感性（不是统计估计，只是保守解释边界）**",
        "",
        "| 假定缺失名称年化跑输 | train 影响 (pp) | validation 影响 (pp) |",
        "| ---: | ---: | ---: |",
    ]
    for row in bias["linear_exposure_envelope"]:
        lines.append(
            f"| {row['assumed_annual_underperformance_of_missing_names']:.0%} | {row['train_linear_exposure_pp']:.2f} | {row['validation_linear_exposure_pp']:.2f} |"
        )
    lines += [
        "",
        f"- {bias['conservative_conclusion']}",
        "",
        "## 五、R618-R628 项目准入状态总结",
        "",
        "| 轮次 | 类型 | 结论 | 关键结论 |",
        "| --- | --- | --- | --- |",
    ]
    for row in status["rounds"]:
        lines.append(
            f"| {row['round']} | {row['research_type']} | {row['conclusion']} | {row['summary']} |"
        )
    lines += [
        "",
        "### 5.1 失败尝试",
        "",
    ]
    for attempt in status["failed_attempts"]:
        lines.append(
            f"- {attempt['round']}：{attempt['status']}；{attempt['failure']}"
        )
    lines += [
        "",
        "### 5.2 当前诚实状态",
        "",
        f"- 当前快照可准入组合：**{len(status['current_snapshot_admissible_portfolio_candidates'])} 个**。",
        f"- R578 原始结论 `{status['r578_original_conclusion']}`；当前快照可复现：**{status['r578_historical_admission_reproducible']}**；失败 gate：{', '.join(status['r578_revalidation_failed_gates'])}。",
        f"- static_equal 替代可准入：**{status['static_equal_alternative_admissible']}**；失败 gate：{', '.join(status['static_equal_failed_gates'])}。",
        f"- 根因：{status['honest_status']}",
        "",
        "## 六、未来重开条件",
        "",
        "| # | 条件 | 可验证完成标准 | 允许声明范围 |",
        "| ---: | --- | --- | --- |",
    ]
    for item in metrics["reopen_conditions"]:
        criteria = "；".join(item["verifiable_completion_criteria"])
        lines.append(
            f"| {item['priority']} | {item['description']} | {criteria} | {item['allowed_claim_scope']} |"
        )
    lines += [
        "",
        "## 七、已知限制与负面知识",
        "",
        "**Known limits**",
        "",
    ]
    for item in payload["known_limits"]:
        lines.append(f"- {item}")
    lines += ["", "**Negative knowledge**", ""]
    for item in payload["negative_knowledge"]:
        lines.append(f"- {item}")
    lines += [
        "",
        "## 八、Gate",
        "",
        "| check | pass |",
        "| --- | --- |",
    ]
    for name, passed in payload["gate_results"]["checks"].items():
        lines.append(f"| {name} | {passed} |")
    lines += [
        "",
        f"**Conclusion: `{payload['conclusion']}`**",
        "",
        "> 本文件是纯历史只读 attribution/data_gap 证据；不构成 project_formal 准入、策略激活、交易建议或前向 OOS 证据。",
        "> 本 runner 不采集、不同步、不定时、不联网、不回测；output_policy 全 false/null。",
    ]
    return "\n".join(lines) + "\n"


def _write_attempt(error: BaseException) -> Path:
    path = RESEARCH / "r629_coverage_irreparability_and_status_f_attempt1_failure.json"
    if path.exists():
        return path
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "round": RESEARCH_ID,
        "attempt": 1,
        "status": "attempt_1_failed_before_result_publication",
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "failed_stage": "freeze_or_preflight_or_run_or_publication",
        "failure": f"{type(error).__name__}: {error}",
        "traceback": traceback.format_exc(),
        "attempted_preregistration": RESEARCH_PREREGISTRATION,
        "attempted_preregistration_sha256": None,
        "attempted_runner_sha256": sha256(Path(__file__).resolve()),
        "impact": {"result_published": False},
        "original_preregistration_remains_immutable": True,
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }
    try:
        payload["attempted_preregistration_sha256"] = verify_sidecar(PREREG)
    except Exception:
        pass
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    _write_immutable(path, raw)
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    if args.freeze_preregistration:
        try:
            path = freeze_preregistration(ROOT)
        except BaseException as exc:
            attempt = _write_attempt(exc)
            print(f"R629 freeze failed; attempt record written to {attempt}", file=sys.stderr)
            raise
        print(
            json.dumps(
                {
                    "preregistration": str(path.relative_to(ROOT)),
                    "preregistration_sha256": verify_sidecar(path),
                    "runner_sha256": sha256(Path(__file__).resolve()),
                },
                ensure_ascii=False,
            )
        )
        return 0
    if args.preflight:
        try:
            payload = preflight(ROOT)
        except BaseException as exc:
            attempt = _write_attempt(exc)
            print(f"R629 preflight failed; attempt record written to {attempt}", file=sys.stderr)
            raise
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True, default=str))
        return 0
    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R629 result already exists; refusing overwrite")
    try:
        payload = run_study(ROOT)
    except BaseException as exc:
        if not RESULT.exists() and not MARKDOWN.exists():
            attempt = _write_attempt(exc)
            print(f"R629 failed; attempt record written to {attempt}", file=sys.stderr)
        raise
    print(
        json.dumps(
            {
                "research_id": RESEARCH_ID,
                "preregistration_sha256": payload["preregistration_sha256"],
                "result_sha256": payload["published"]["result_sha256"],
                "markdown_sha256": payload["published"]["markdown_sha256"],
                "ledger_record_id": payload["published"]["ledger_record_id"],
                "conclusion": payload["conclusion"],
                "gate_checks": payload["gate_results"]["checks"],
                "window_summary": {
                    name: {
                        "pit_symbols": item["pit_symbols"],
                        "matrix_symbols": item["matrix_symbols"],
                        "pit_only": item["pit_only"],
                        "coverage_fraction": item["coverage_fraction"],
                    }
                    for name, item in payload["metrics"]["fact_reverification"]["window_summaries"].items()
                },
                "reopen_condition_count": len(payload["metrics"]["reopen_conditions"]),
            },
            ensure_ascii=False,
            indent=2,
            default=str,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
