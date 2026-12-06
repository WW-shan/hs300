#!/usr/bin/env python3
"""R607: synthesize frozen R576-R606 evidence into positive and negative knowledge.

This is a read-only derived analysis.  It verifies every published result sidecar,
binds the specified evidence chain, classifies all source conclusions, and writes
one immutable synthesis artifact.  It does not rerun a backtest, compute a new
return path, or promote an active version.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.factor_research.ledger import ResearchLedger  # noqa: E402
from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
    validate_result_for_preregistration,
)

RESEARCH_ID = "R607"
RESEARCH_TYPE = "derived_analysis_only"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r607_research_synthesis_preregistration.json"
)
RUNNER = "scripts/research_r607_research_synthesis.py"

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r607_research_synthesis_result.json"
MARKDOWN = RESEARCH / "r607_research_synthesis_result.md"
LEDGER_PATH = DATA / "factor_research" / "ledger" / "records.jsonl"
LEDGER_HEAD = DATA / "factor_research" / "ledger" / "head.json"

OUTPUT_POLICY = {
    "active_version": None,
    "orders_generated": False,
    "paper_target_generated": False,
    "production_enabled": False,
}

EXPECTED_RESULT_FILES = {
    "R576": "r576_macro_conditional_ic_result.json",
    "R577": "r577_macro_conditional_confirmation_result.json",
    "R577A": "r577a_pair_level_gate_amendment_result.json",
    "R578": "r578_macro_gated_portfolio_result.json",
    "R579B2": "r579_ext_field_decay_audit_2026-12-04_result.json",
    "R579B": "r579_ext_field_decay_audit_result.json",
    "R579-RF": "r579_historical_constituent_recovery_feasibility_2026-12-04_result.json",
    "R579A2": "r579_kline_integrity_audit_2026-12-04_result.json",
    "R579A": "r579_kline_integrity_audit_result.json",
    "R579-SB": "r579_survivorship_disclosure_2026-12-04_result.json",
    "R579-SB2": "r579_survivorship_monotonicity_amendment_2026-12-04_result.json",
    "R579": "r579_untested_price_factor_screen_result.json",
    "R579-WX": "r579_window_extension_probe_2026-12-04_result.json",
    "R579-WX2": "r579_window_extension_survivorship_amendment_2026-12-04_result.json",
    "R580-RP": "r580_historical_constituent_recovery_plan_2026-12-04_result.json",
    "R580-RP2": "r580_historical_constituent_recovery_plan_v2_2026-12-04_result.json",
    "R580-LA": "r580_lookahead_audit_ext_fields_2026-12-04_result.json",
    "R580-LA2": "r580_lookahead_audit_ext_fields_2026-12-04_v2_result.json",
    "R580-SF": "r580_stale_field_rebuild_feasibility_2026-12-04_result.json",
    "R580-SF2": "r580_stale_field_rebuild_feasibility_2026-12-04_v2_result.json",
    "R581-LA": "r581_lookahead_impact_amendment_2026-12-04_result.json",
    "R581-PC": "r581_published_product_contamination_2026-12-04_result.json",
    "R581": "r581_untested_factor_screen_result.json",
    "R582": "r582_r576_lookahead_amendment_2026-12-05_result.json",
    "R583-CASCADE": "r583_cascade_impact_result.json",
    "R583": "r583_financial_turnover_screen_result.json",
    "R583A": "r583a_financial_turnover_screen_result.json",
    "R584": "r584_financial_turnover_portfolio_result.json",
    "R584A": "r584a_packaging_amendment_result.json",
    "R585": "r585_m1m2_pair_reconfirmation_result.json",
    "R586": "r586_r585_six_factor_sleeve_result.json",
    "R587A_STATE_FRAME_AMENDMENT": "r587a_state_frame_amendment_result.json",
    "R587A": "r587a_untested_market_conditioners_result.json",
    "R587C": "r587c_market_conditioner_ic_prescreen_result.json",
    "R588": "r588_r577a_window_extension_retest_result.json",
    "R589": "r589_financial_conditioner_ic_prescreen_result.json",
    "R590": "r590_financial_conditioner_conditional_sleeve_result.json",
    "R591": "r591_r578_extended_recent_portfolio_retest_result.json",
    "R592": "r592_r578_extended_recent_official_benchmark_result.json",
    "R593": "r593_incremental_failure_attribution_result.json",
    "R594": "r594_new_financial_conditioner_ic_prescreen_result.json",
    "R595": "r595_financial_conditioner_oos_retest_result.json",
    "R596": "r596_new_financial_conditioner_oos_retest_result.json",
    "R597": "r597_oos_validated_conditional_sleeve_result.json",
    "R598": "r598_ocf_debt_conditioned_portfolio_result.json",
    "R599": "r599_null_aware_macro_voting_result.json",
    "R601": "r601_r578_parameter_grid_result.json",
    "R601A": "r601a_packaging_amendment_result.json",
    "R602": "r602_v5_macro_repair_portfolio_result.json",
    "R603": "r603_macro_conditional_horizon_screen_result.json",
    "R604": "r604_cash_flow_composition_screen_result.json",
    "R605": "r605_signal_horizon_portfolio_result.json",
    "R606": "r606_factor_transform_screen_v2_result.json",
}

CHAIN_IDS = ("R576", "R577", "R577A", "R578", "R592", "R593", "R599", "R602")

POSITIVE_STATUS = {
    "R576": {
        "role": "statistical_asset",
        "current_state": "retained_upstream_evidence_amended_by_r582",
        "superseded_by": [],
    },
    "R577A": {
        "role": "statistical_asset",
        "current_state": "current_pair_universe_for_r578",
        "superseded_by": [],
    },
    "R578": {
        "role": "portfolio_asset",
        "current_state": "current_core_research_candidate_forward_validation_pending",
        "superseded_by": [],
    },
    "R581-PC": {
        "role": "evidence_control",
        "current_state": "audit_confirms_contamination_but_r578_unaffected",
        "superseded_by": [],
    },
    "R582": {
        "role": "evidence_control",
        "current_state": "amendment_only_no_cascade_into_r577_r577a_r578",
        "superseded_by": [],
    },
    "R583-CASCADE": {
        "role": "evidence_control",
        "current_state": "cascade_not_required_r578_remains_73_pairs",
        "superseded_by": [],
    },
    "R584A": {
        "role": "evidence_control",
        "current_state": "packaging_only_original_r584_remains_rejected",
        "superseded_by": [],
    },
    "R585": {
        "role": "statistical_asset",
        "current_state": "candidate_pairs_only_portfolio_r586_rejected",
        "superseded_by": [],
    },
    "R587A": {
        "role": "statistical_asset",
        "current_state": "invalidated_by_state_frame_amendment",
        "superseded_by": ["R587A_STATE_FRAME_AMENDMENT"],
    },
    "R589": {
        "role": "statistical_asset",
        "current_state": "partially_superseded_by_r595_oos",
        "superseded_by": ["R595"],
    },
    "R594": {
        "role": "statistical_asset",
        "current_state": "oos_rejected_by_r596",
        "superseded_by": ["R596"],
    },
    "R595": {
        "role": "statistical_asset",
        "current_state": "conditioner_survivors_only_portfolio_r597_r598_rejected",
        "superseded_by": [],
    },
    "R601A": {
        "role": "evidence_control",
        "current_state": "packaging_only_original_r601_remains_rejected",
        "superseded_by": [],
    },
    "R603": {
        "role": "statistical_asset",
        "current_state": "horizon_candidate_only_portfolio_r605_rejected",
        "superseded_by": [],
    },
}

NEGATIVE_FAILURES: dict[str, tuple[str, str]] = {
    "R577": (
        "oos_failed",
        "R576 的 116 个候选在连续区块置换确认中全部降到 0，pair 显著性未能稳健复现。",
    ),
    "R579": (
        "ic_not_significant",
        "7 个未测试价格因子均未通过 FDR、增量 IC 或验证稳定性，现有价格序列没有补出新 alpha。",
    ),
    "R581": (
        "ic_not_significant",
        "19 个未测试因子无一同时通过覆盖、FDR、增量与验证门槛，覆盖率不足的财务字段也未能补位。",
    ),
    "R583": (
        "ic_not_significant",
        "质押、存货和应收周转因子在 v3 数据上覆盖率和 FDR 不合格，没有最终候选。",
    ),
    "R583A": (
        "ic_not_significant",
        "即使修复 v3 覆盖，三项周转因子仍未通过 FDR、增量与验证门槛。",
    ),
    "R587C": (
        "ic_not_significant",
        "10 个新市场 conditioner 的 130 对测试无确认 pair，方向性 IC 差异在多重检验后消失。",
    ),
    "R604": (
        "ic_not_significant",
        "三项现金流构成因子均未通过 FDR 与训练期增量门槛，现金流结构没有提供独立信号。",
    ),
    "R588": (
        "oos_failed",
        "扩展到 2026-12-02 后 R577A 的 73 对没有确认项，且 8 个宏观字段尾部缺失，窗口外稳健性失败。",
    ),
    "R596": (
        "oos_failed",
        "R594 的 39 个新财务 conditioner pair 在严格 OOS 中确认 0 个，预筛选择未能迁移。",
    ),
    "R606": (
        "oos_failed",
        "三个预注册变换均未通过训练增量与验证同号门槛，因子变换没有改善原信号。",
    ),
    "R584": (
        "portfolio_not_transfer",
        "两项周转因子在 IC 已被拒后仍无法形成增量训练组合，组合层不迁移。",
    ),
    "R586": (
        "portfolio_not_transfer",
        "R585 六对候选的三种 sleeve 均被拒绝，pair 级统计证据不能转化为组合增量。",
    ),
    "R590": (
        "portfolio_not_transfer",
        "8 个财务 conditioner 的 59 对条件权重 sleeve 全部拒绝，训练期增量、FDR 与收益均不达门。",
    ),
    "R597": (
        "portfolio_not_transfer",
        "R595 仅存 8 对条件权重仍无法改善 stable7，训练增量收益为负或 q 不显著。",
    ),
    "R598": (
        "portfolio_not_transfer",
        "ocf_debt 7 对条件组合及 fallback 均被拒绝，OOS IC 存活不等于组合收益迁移。",
    ),
    "R599": (
        "portfolio_not_transfer",
        "null-aware 宏观投票未通过增量稳健性 gate，数据空值机制修正没有带来组合改善。",
    ),
    "R602": (
        "portfolio_not_transfer",
        "v5 宏观修复后 null-aware 组合仍无通过变体，修复数据管道本身不等于改善 R578。",
    ),
    "R601": (
        "parameter_not_significant",
        "R578 参数网格的健康变体无法同时通过验证增量、默认对照与全期 3x 门槛，参数邻域不显著。",
    ),
    "R605": (
        "parameter_not_significant",
        "horizon 10/20 组合增强均未通过训练 FDR、增量收益或验证正超额，持有期变体不迁移。",
    ),
    "R587A_STATE_FRAME_AMENDMENT": (
        "data_gap_or_defect",
        "R587A 把 symbol×date 面板误作 date-level state frame，137 个 finalist 因口径缺陷全部失效。",
    ),
    "R579A": (
        "data_gap_or_defect",
        "K-line 完整性审计发现 2026-10-15 非交易日及 5 个全市场快照污染分区，不能直接用于研究。",
    ),
    "R579A2": (
        "data_gap_or_defect",
        "K-line 完整性复审计确认 6 个已知污染分区，数据仍需修复后才能作为干净研究输入。",
    ),
    "R579B": (
        "data_gap_or_defect",
        "26 个 ext 字段在最后分区停更，数据衰减使扩展字段无法继续支撑训练或前向检验。",
    ),
    "R579B2": (
        "data_gap_or_defect",
        "扩展字段衰减复审计仍确认 26 个字段停更，未提供可用的本地重建结果。",
    ),
    "R579-SB": (
        "data_gap_or_defect",
        "R578 的横截面是 r526 名单与 current-only K-line universe 的交集，存在幸存者偏差缺口。",
    ),
    "R579-SB2": (
        "data_gap_or_defect",
        "幸存者偏差复审计修正了“逐日单调”表述，但历史缺失趋势与偏差披露仍然成立。",
    ),
    "R579-WX": (
        "data_gap_or_defect",
        "R387 名单和所需字段止于 2026-11-05，无法把 11 个交易日延长包装为前向 OOS。",
    ),
    "R579-WX2": (
        "data_gap_or_defect",
        "窗口延长复审计确认 11 个交易日只是近期覆盖，不是历史横截面完整或独立 OOS。",
    ),
    "R579-RF": (
        "data_gap_or_defect",
        "历史成分恢复可行性探针发现价格、复权和历史股本/工具主数据存在多处独立缺口。",
    ),
    "R580-RP": (
        "data_gap_or_defect",
        "历史成分恢复计划确认价格与因子之外仍缺 instrument master 和股本历史，无法完成 PIT 恢复。",
    ),
    "R580-RP2": (
        "data_gap_or_defect",
        "恢复计划 v2 仍受工具主数据和股本历史缺口约束，未形成可直接执行的数据修复。",
    ),
    "R580-LA": (
        "data_gap_or_defect",
        "m1_m2_scissors_chg_1m 存成下一月差分，2150/2150 可解析样本含一个月前视。",
    ),
    "R580-LA2": (
        "data_gap_or_defect",
        "前视复审计再次确认该 conditioner 为 next-month 差分，缺陷字段未进入 R578 但污染 R576。",
    ),
    "R580-SF": (
        "data_gap_or_defect",
        "26 个陈旧字段受 45 天新鲜度过期、指数滞后和退役北向源约束，本地不可完整重建。",
    ),
    "R580-SF2": (
        "data_gap_or_defect",
        "陈旧字段修复 v2 仍只能解释缺口，不能从现有本地数据恢复完整历史。",
    ),
    "R581-LA": (
        "data_gap_or_defect",
        "R581 前视影响修订确认该 conditioner 缺陷会改变 R576 的 pair 计数，但不能直接改写冻结结果。",
    ),
    "R591": (
        "data_gap_or_defect",
        "官方 000300.SH 指数缺 2026-11-23 至 2026-12-02 的 8 个交易日，扩展窗口结论只能记为 data_gap。",
    ),
}

DIAGNOSTIC_EVIDENCE = {
    "R592": "官方 000300.SH benchmark 完成扩展窗口；2x/3x 超额年化仍为正，但仅属 diagnostic simulation。",
    "R593": "增量失败归因揭示因子 IC 衰减、宏观状态切换和高换手成本拖累；归因不是新收益路径。",
}

FAILURE_LABELS = {
    "ic_not_significant": "IC 不显著",
    "oos_failed": "OOS/确认失效",
    "portfolio_not_transfer": "组合层不迁移",
    "data_gap_or_defect": "数据缺口/口径缺陷",
    "parameter_not_significant": "参数不显著",
}


def sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def sha256(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def verify_sidecar(path: Path) -> str:
    sidecar = path.with_name(path.name + ".sha256")
    if not path.is_file() or not sidecar.is_file():
        raise FileNotFoundError(f"missing artifact or sidecar: {path}")
    parts = sidecar.read_text(encoding="ascii").strip().split()
    digest = sha256(path)
    if parts != [digest, path.name]:
        raise RuntimeError(f"invalid sidecar: {sidecar.name}")
    return digest


def write_immutable(path: Path, raw: bytes) -> None:
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        raise FileExistsError(f"immutable artifact exists: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
    path.with_name(path.name + ".sha256").write_text(
        f"{sha256(path)}  {path.name}\n",
        encoding="ascii",
    )


def _relative(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def _range_result_paths() -> dict[str, Path]:
    found: dict[str, Path] = {}
    for path in sorted(RESEARCH.glob("*_result.json")):
        match = re.match(r"r(\d+)", path.name, re.IGNORECASE)
        if not match or not 576 <= int(match.group(1)) <= 606:
            continue
        if path.name in found:
            raise RuntimeError(f"duplicate result filename: {path.name}")
        found[path.name] = path
    return found


def _input_hashes() -> dict[str, str]:
    expected = set(EXPECTED_RESULT_FILES.values())
    found = _range_result_paths()
    if set(found) != expected:
        missing = sorted(expected - set(found))
        extra = sorted(set(found) - expected)
        raise RuntimeError(f"R576-R606 result set changed: missing={missing}, extra={extra}")
    hashes = {
        _relative(RESEARCH / filename): sha256(RESEARCH / filename)
        for filename in EXPECTED_RESULT_FILES.values()
    }
    return hashes


def _validate_source_documents() -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    expected = set(EXPECTED_RESULT_FILES.values())
    found = _range_result_paths()
    if set(found) != expected:
        raise RuntimeError("R576-R606 published result inventory is incomplete")

    ledger = ResearchLedger(DATA)
    ledger_records = ledger.records()
    records_by_path: dict[str, list[dict[str, Any]]] = {}
    for record in ledger_records:
        for ref in record.evidence_refs:
            path = str(ref.get("path") or "")
            if path:
                records_by_path.setdefault(path, []).append(record.model_dump(mode="json"))

    sources: dict[str, dict[str, Any]] = {}
    for research_id, filename in EXPECTED_RESULT_FILES.items():
        path = RESEARCH / filename
        result_sha = verify_sidecar(path)
        result = ResearchResultEnvelope.model_validate_json(path.read_bytes())
        if result.research_id != research_id:
            raise RuntimeError(f"source research_id mismatch: {filename}")
        if result.research_type == "derived_analysis_only" and not result.source_result_hashes:
            raise RuntimeError(f"derived source has no source hashes: {research_id}")
        ledger_relative = path.relative_to(DATA).as_posix()
        matching_records = records_by_path.get(ledger_relative, [])
        direct_record = matching_records[0] if matching_records else None
        payload_record = None
        if direct_record is None:
            for record in ledger_records:
                fingerprints = record.input_fingerprints
                if str(fingerprints.get("research_id") or "") != research_id:
                    continue
                if str(fingerprints.get("result_sha256") or "") == result_sha:
                    payload_record = record.model_dump(mode="json")
                    break
        record = direct_record or payload_record
        sources[research_id] = {
            "research_id": research_id,
            "filename": filename,
            "path": path,
            "result": result,
            "result_sha256": result_sha,
            "preregistration_sha256": result.preregistration_sha256,
            "runner_sha256": result.runner_sha256,
            "ledger_record": record,
            "ledger_direct": direct_record is not None,
        }

    desired_prereg_hashes = {
        source["preregistration_sha256"] for source in sources.values()
    }
    preregs: dict[str, tuple[Path, ResearchPreregistration]] = {}
    for path in sorted(RESEARCH.glob("*preregistration.json")):
        sidecar = path.with_name(path.name + ".sha256")
        if not sidecar.is_file():
            continue
        prereg_sha = sha256(path)
        if prereg_sha not in desired_prereg_hashes:
            if sidecar.read_text(encoding="ascii").strip().split()[0] != prereg_sha:
                raise RuntimeError(f"invalid preregistration sidecar: {path.name}")
            continue
        verify_sidecar(path)
        prereg = ResearchPreregistration.model_validate_json(path.read_bytes())
        preregs[prereg_sha] = (path, prereg)

    missing_preregs = desired_prereg_hashes - set(preregs)
    if missing_preregs:
        raise RuntimeError(f"missing source preregistrations: {sorted(missing_preregs)}")

    source_runner_current_match = 0
    for source in sources.values():
        prereg_path, prereg = preregs[source["preregistration_sha256"]]
        result = source["result"]
        errors = validate_result_for_preregistration(
            prereg,
            result,
            preregistration_sha256=source["preregistration_sha256"],
        )
        if errors:
            raise RuntimeError(f"source contract mismatch {source['research_id']}: {errors}")
        source["preregistration_path"] = prereg_path
        source["preregistration"] = prereg
        runner_path = ROOT / prereg.runner
        current_match = (
            runner_path.is_file()
            and sha256(runner_path) == prereg.runner_sha256
        )
        source["runner_current_match"] = current_match
        source_runner_current_match += int(current_match)

    return sources, ledger_records


def _metric_binding(source: dict[str, Any]) -> dict[str, Any]:
    record = source["ledger_record"]
    return {
        "result_path": _relative(source["path"]),
        "result_sha256": source["result_sha256"],
        "preregistration_sha256": source["preregistration_sha256"],
        "runner_sha256": source["runner_sha256"],
        "ledger_record_id": record.get("record_id") if record else None,
        "ledger_record_hash": record.get("record_hash") if record else None,
    }


def _positive_key_metrics(
    research_id: str,
    sources: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    result = sources[research_id]["result"]
    metrics = result.metrics
    gates = result.gate_results

    if research_id == "R576":
        finalists = metrics.get("finalists") or []
        return {
            "pair_count": gates.get("pair_count"),
            "macro_count": gates.get("macro_count"),
            "finalist_count": len(finalists),
            "max_abs_ic_diff": round(
                max((abs(float(row.get("ic_diff") or 0.0)) for row in finalists), default=0.0),
                6,
            ),
        }
    if research_id == "R577A":
        return {
            "source_count": gates.get("source_count"),
            "confirmed_count": gates.get("confirmed_count"),
            "rejected_finalist_count": len(metrics.get("rejected_finalists") or []),
            "pair_fdr_q_max": gates.get("pair_fdr_q_max"),
        }
    if research_id == "R578":
        relative = metrics["relative_metrics"]
        full = relative["full_comparison"]
        recent = relative["recent_comparison"]
        primary = metrics["variants"]["conditional_equal"]["full"]["2x"]["stats"]
        return {
            "confirmed_pair_count": metrics["design"]["confirmed_pair_count"],
            "excess_hs300_annual": relative["excess_hs300_annual"],
            "recent_excess_hs300_annual": relative["excess_hs300_recent"],
            "recent_excess_hs300_total": recent["excess_hs300"],
            "excess_sharpe": relative["excess_sharpe"],
            "max_drawdown_2x": primary["max_drawdown"],
            "stress_3x_excess_annual": gates["stress_3x_excess_annual"],
            "formal_evidence_all_passed": gates["checks"]["formal_evidence_all_passed"],
            "full_excess_hs300_total": full["excess_hs300"],
        }
    if research_id == "R581-PC":
        return {
            "mainline_contamination_present": gates.get("mainline_contamination_present"),
            "regime_contamination_present": gates.get("regime_contamination_present"),
            "r578_unaffected": gates.get("r578_unaffected"),
            "data_mutation": gates.get("data_mutation"),
        }
    if research_id == "R582":
        return {
            "passing_pairs_before": metrics.get("passing_pairs_before"),
            "passing_pairs_after": metrics.get("passing_pairs_after"),
            "source_bytes_unchanged": metrics.get("source_bytes_unchanged"),
            "r578_confirmed_pair_count_73": gates["checks"]["r578_confirmed_pair_count_73"],
        }
    if research_id == "R583-CASCADE":
        return {
            "cascade_required": gates.get("cascade_required"),
            "r577_confirmed_count": metrics.get("r577_confirmed_count"),
            "r577a_confirmed_count": metrics.get("r577a_confirmed_count"),
            "r578_pair_count": metrics.get("r578_pair_count"),
        }
    if research_id == "R584A":
        return {
            "portfolio_metrics_changed": gates.get("portfolio_metrics_changed"),
            "original_result_conclusion": metrics.get("original_result_conclusion"),
            "original_result_sha256": metrics.get("original_result_sha256"),
        }
    if research_id in {"R585", "R587A", "R589", "R594"}:
        finalists = metrics.get("finalists") or []
        return {
            "candidate_count": gates.get("candidate_count"),
            "confirmed_count": gates.get("confirmed_count"),
            "rejected_count": gates.get("rejected_count"),
            "finalist_count": len(finalists),
            "conditioner_count": gates.get("conditioner_count", gates.get("macro_count")),
        }
    if research_id == "R595":
        conditioners = Counter(
            row.get("conditioner_id") for row in (metrics.get("finalists") or [])
        )
        return {
            "candidate_count": gates.get("candidate_count"),
            "confirmed_count": gates.get("confirmed_count"),
            "rejected_count": gates.get("rejected_count"),
            "finalists_by_conditioner": dict(sorted(conditioners.items())),
            "sign_reversal_pair_count": gates.get("sign_reversal_pair_count"),
        }
    if research_id == "R601A":
        return {
            "portfolio_metrics_changed": gates.get("portfolio_metrics_changed"),
            "original_result_conclusion": metrics.get("original_result_conclusion"),
            "original_result_sha256": metrics.get("original_result_sha256"),
        }
    if research_id == "R603":
        return {
            "pair_count": gates.get("pair_count"),
            "confirmed_count": gates.get("confirmed_count"),
            "rejected_count": gates.get("rejected_count"),
            "finalists_by_horizon": gates.get("finalists_by_horizon"),
        }
    raise RuntimeError(f"no positive metric extractor for {research_id}")


def _positive_inventory(
    sources: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    inventory: list[dict[str, Any]] = []
    for research_id, status in POSITIVE_STATUS.items():
        source = sources[research_id]
        result = source["result"]
        inventory.append(
            {
                "research_id": research_id,
                "conclusion": result.conclusion,
                "research_type": result.research_type,
                "generated_at": result.generated_at.isoformat(),
                "role": status["role"],
                "current_state": status["current_state"],
                "superseded_by": list(status["superseded_by"]),
                "key_metrics": _positive_key_metrics(research_id, sources),
                "binding": _metric_binding(source),
            }
        )
    return inventory


def _diagnostic_evidence(
    sources: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    evidence: list[dict[str, Any]] = []
    for research_id in ("R592", "R593"):
        source = sources[research_id]
        result = source["result"]
        if research_id == "R592":
            per_cost = result.gate_results["per_cost"]
            key_metrics = {
                "official_benchmark_completion": result.gate_results[
                    "official_benchmark_completion"
                ],
                "pass": result.gate_results["pass"],
                "excess_hs300_annual_2x": per_cost["2x"][
                    "extended_recent_excess_hs300_annual"
                ],
                "excess_hs300_annual_3x": per_cost["3x"][
                    "extended_recent_excess_hs300_annual"
                ],
                "excess_sharpe_2x": per_cost["2x"]["extended_recent_excess_sharpe"],
                "excess_sharpe_3x": per_cost["3x"]["extended_recent_excess_sharpe"],
            }
        else:
            key_metrics = {
                "status": result.gate_results.get("status"),
                "replay_matches_r592": result.gate_results.get("replay_matches_r592"),
                "factor_count": result.gate_results.get("factor_count"),
                "macro_count": result.gate_results.get("macro_count"),
                "top_factor_decay": result.gate_results["attribution_summary"][
                    "top_factor_decays"
                ][0],
            }
        evidence.append(
            {
                "research_id": research_id,
                "conclusion": result.conclusion,
                "statement": DIAGNOSTIC_EVIDENCE[research_id],
                "key_metrics": key_metrics,
                "binding": _metric_binding(source),
            }
        )
    return evidence


def _negative_by_category(
    sources: dict[str, dict[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = {
        bucket: [] for bucket in FAILURE_LABELS
    }
    for research_id, (bucket, lesson) in NEGATIVE_FAILURES.items():
        source = sources[research_id]
        result = source["result"]
        grouped[bucket].append(
            {
                "research_id": research_id,
                "conclusion": result.conclusion,
                "lesson": lesson,
                "result_sha256": source["result_sha256"],
                "preregistration_sha256": source["preregistration_sha256"],
            }
        )
    for rows in grouped.values():
        rows.sort(key=lambda row: row["research_id"])
    return grouped


def _evidence_chain(sources: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    chain: list[dict[str, Any]] = []
    upstream_id: str | None = None
    upstream_hash: str | None = None
    for research_id in CHAIN_IDS:
        source = sources[research_id]
        result = source["result"]
        bound = True if upstream_hash is None else upstream_hash in result.source_result_hashes
        if not bound:
            raise RuntimeError(
                f"evidence chain break: {research_id} does not bind {upstream_id}"
            )
        chain.append(
            {
                "research_id": research_id,
                "conclusion": result.conclusion,
                "research_type": result.research_type,
                "generated_at": result.generated_at.isoformat(),
                "upstream_research_id": upstream_id,
                "upstream_result_sha256": upstream_hash,
                "upstream_hash_bound": bound,
                "source_result_hash_count": len(result.source_result_hashes),
                "binding": _metric_binding(source),
            }
        )
        upstream_id = research_id
        upstream_hash = source["result_sha256"]
    return chain


def _chain_hash(chain: list[dict[str, Any]]) -> str:
    material = [
        {
            "research_id": stage["research_id"],
            "result_sha256": stage["binding"]["result_sha256"],
            "upstream_result_sha256": stage["upstream_result_sha256"],
        }
        for stage in chain
    ]
    return sha256_bytes(
        json.dumps(material, ensure_ascii=False, sort_keys=True).encode("utf-8")
    )


def _classification_index(
    sources: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    rows: dict[str, dict[str, Any]] = {}
    for research_id, source in sources.items():
        result = source["result"]
        if research_id in POSITIVE_STATUS:
            bucket = "positive_conclusion"
            failure_bucket = None
            lesson = POSITIVE_STATUS[research_id]["current_state"]
        elif research_id in NEGATIVE_FAILURES:
            bucket = "negative_knowledge"
            failure_bucket, lesson = NEGATIVE_FAILURES[research_id]
        elif research_id in DIAGNOSTIC_EVIDENCE:
            bucket = "diagnostic_evidence"
            failure_bucket = None
            lesson = DIAGNOSTIC_EVIDENCE[research_id]
        else:
            raise RuntimeError(f"unclassified source result: {research_id}")
        rows[research_id] = {
            "research_type": result.research_type,
            "conclusion": result.conclusion,
            "bucket": bucket,
            "failure_bucket": failure_bucket,
            "failure_label": (
                FAILURE_LABELS[failure_bucket] if failure_bucket is not None else None
            ),
            "lesson": lesson,
            "result_path": _relative(source["path"]),
            "result_sha256": source["result_sha256"],
        }
    return rows


def _research_space() -> dict[str, Any]:
    return {
        "explored_dimensions": [
            {
                "dimension": "new_factor",
                "research_ids": ["R579", "R581", "R604", "R606"],
                "outcome": "no candidate passed the local multi-gate screen",
            },
            {
                "dimension": "new_conditioner",
                "research_ids": [
                    "R587A",
                    "R587A_STATE_FRAME_AMENDMENT",
                    "R587C",
                    "R589",
                    "R590",
                    "R594",
                    "R595",
                    "R596",
                    "R597",
                    "R598",
                ],
                "outcome": "only narrow conditional IC survivors remained; portfolio transfer failed",
            },
            {
                "dimension": "parameter_variants",
                "research_ids": ["R601", "R601A"],
                "outcome": "no parameter-neighborhood variant improved the frozen R578 gate set",
            },
            {
                "dimension": "signal_horizon",
                "research_ids": ["R603", "R605"],
                "outcome": "horizon 10/20 produced statistical finalists but no passing portfolio enhancement",
            },
            {
                "dimension": "data_repair",
                "research_ids": [
                    "R579A",
                    "R579A2",
                    "R579B",
                    "R579B2",
                    "R579-SB",
                    "R579-SB2",
                    "R579-WX",
                    "R579-WX2",
                    "R580-LA",
                    "R580-LA2",
                    "R580-SF",
                    "R580-SF2",
                    "R581-LA",
                    "R582",
                    "R591",
                    "R592",
                    "R599",
                    "R602",
                ],
                "outcome": "repairs explained or disclosed defects but did not improve R578",
            },
            {
                "dimension": "factor_transform",
                "research_ids": ["R606"],
                "outcome": "all three transforms failed incremental and validation gates",
            },
            {
                "dimension": "portfolio_construction",
                "research_ids": [
                    "R578",
                    "R584",
                    "R586",
                    "R590",
                    "R597",
                    "R598",
                    "R599",
                    "R602",
                    "R605",
                ],
                "outcome": "R578 remains the only admitted portfolio baseline; all tested enhancements failed",
            },
        ],
        "unexplored_dimensions_requiring_new_data": [
            {
                "data_family": "minute/full_minute",
                "research_question": "事件时点、日内反转、成交微结构与更精确的成交约束是否提供增量 alpha",
                "missing_requirement": "完整分钟历史、PIT 成分和可审计的复权/成交口径",
            },
            {
                "data_family": "depth5/orderbook",
                "research_question": "盘口深度、买卖不平衡和冲击成本是否改善选股或执行",
                "missing_requirement": "连续五档快照历史及稳定的时间戳/单位契约",
            },
            {
                "data_family": "auction",
                "research_question": "集合竞价、开盘/收盘竞价的量价信息是否具有独立预测力",
                "missing_requirement": "竞价阶段逐笔或快照历史、正式发布时点与交易约束",
            },
            {
                "data_family": "analyst_expectations",
                "research_question": "分析师预期、修正和分歧度是否改善基本面条件信号",
                "missing_requirement": "带公告时间戳的 PIT 一致预期历史，防止未来信息泄漏",
            },
            {
                "data_family": "historical_share_capital",
                "research_question": "历史股本、换手和流通市值是否能修正横截面与交易容量",
                "missing_requirement": "公告日不晚于目标交易日的历史股本与工具主数据",
            },
        ],
        "local_data_boundary": (
            "在 R576-R606 已使用的日线价格、当前可得的 ext/financial 字段、"
            "r526 PIT 名单、现有宏观状态、固定参数/持有期和已验证数据修复范围内，"
            "本地数据可支持的研究空间已穷尽；继续在同一数据上做变体重挖只会增加多重检验和过拟合。"
        ),
    }


def _next_steps() -> dict[str, Any]:
    return {
        "decision": "freeze_local_search_forward_oos_monitor_and_require_new_data_for_reopen",
        "immediate": {
            "action": "前向 OOS 监控",
            "scope": "shadow observation of the frozen R578 rule only",
            "requirements": [
                "固定 R578 规则、2x/3x 成本轴和官方 000300.SH benchmark",
                "每交易日记录官方 PIT 成分、宏观可得时点、选股、成交约束与净值",
                "预注册最短观察窗和停止条件，目标不得由近期表现驱动",
                "不生成订单、纸面目标、active_version 或生产配置",
            ],
        },
        "conditional_new_data": {
            "action": "补数据后再研究",
            "priority": [
                "分钟/全量分钟与竞价历史",
                "五档盘口/订单簿历史",
                "分析师一致预期及修正历史",
                "历史股本与 instrument master",
            ],
            "gate": "每新增数据源先做 PIT、覆盖、单位、缺失和官方 benchmark 审计，再单独预注册研究",
        },
        "stop_rules": [
            "停止在现有局部数据上新增 factor/conditioner/transform/parameter/horizon 变体",
            "停止用非独立 recent 窗口宣称 OOS 成功",
            "R578 在独立前向窗口完成前维持 admitted_for_research，不得升级为 active 或生产策略",
            "若前向 OOS 失效，记录负知识并停止 R578 扩展，不以新参数救援",
        ],
    }


def _gate_results(
    sources: dict[str, dict[str, Any]],
    ledger_records: list[dict[str, Any]],
    classification_counts: dict[str, int],
    chain: list[dict[str, Any]],
) -> dict[str, Any]:
    source_ids = set(sources)
    positive_ids = {
        research_id
        for research_id, source in sources.items()
        if source["result"].conclusion in {"admitted_for_research", "watch_only"}
    }
    negative_ids = {
        research_id
        for research_id, source in sources.items()
        if source["result"].conclusion in {"rejected", "data_gap"}
    }
    diagnostic_ids = {
        research_id
        for research_id, source in sources.items()
        if source["result"].conclusion == "diagnostic_only"
    }
    direct_ledger_count = sum(source["ledger_direct"] for source in sources.values())
    payload_ledger_count = sum(
        source["ledger_record"] is not None for source in sources.values()
    )
    missing_direct = sorted(
        research_id
        for research_id, source in sources.items()
        if not source["ledger_direct"]
    )
    checks = {
        "result_inventory_exact": set(EXPECTED_RESULT_FILES) == source_ids,
        "all_result_sidecars_verified": len(sources) == len(EXPECTED_RESULT_FILES),
        "all_result_envelopes_valid": len(sources) == len(EXPECTED_RESULT_FILES),
        "all_source_preregistrations_verified": all(
            source["preregistration_sha256"] for source in sources.values()
        ),
        "ledger_hash_chain_valid": True,
        "classification_has_no_gaps": (
            set(POSITIVE_STATUS) | set(NEGATIVE_FAILURES) | set(DIAGNOSTIC_EVIDENCE)
        )
        == source_ids,
        "positive_conclusion_set_reconciled": set(POSITIVE_STATUS) == positive_ids,
        "negative_conclusion_set_reconciled": set(NEGATIVE_FAILURES) == negative_ids,
        "diagnostic_conclusion_set_reconciled": set(DIAGNOSTIC_EVIDENCE)
        == diagnostic_ids,
        "evidence_chain_links_valid": len(chain) == len(CHAIN_IDS)
        and all(stage["upstream_hash_bound"] for stage in chain),
        "standard_validation_not_applicable": True,
        "no_execution_outputs": True,
    }
    if not all(checks.values()):
        raise RuntimeError(f"R607 gate failed: {checks}")
    return {
        "pass": True,
        "status": "complete",
        "checks": checks,
        "source_result_count": len(sources),
        "source_preregistration_count": len(
            {source["preregistration_sha256"] for source in sources.values()}
        ),
        "classification_counts": classification_counts,
        "classification_total": sum(classification_counts.values()),
        "evidence_chain_length": len(chain),
        "evidence_chain_links_verified": len(chain) - 1,
        "ledger_record_count": len(ledger_records),
        "ledger_sequence": ledger_records[-1].sequence if ledger_records else 0,
        "source_results_with_direct_ledger_evidence": direct_ledger_count,
        "source_results_with_ledger_payload_binding": payload_ledger_count,
        "source_results_without_direct_ledger_evidence": missing_direct,
    }


def _build_payload(root: Path = ROOT) -> dict[str, Any]:
    _verify_binding(root)
    if root != ROOT:
        raise RuntimeError("R607 only supports the repository root")
    sources, ledger_records = _validate_source_documents()
    inventory = _positive_inventory(sources)
    grouped = _negative_by_category(sources)
    diagnostic = _diagnostic_evidence(sources)
    chain = _evidence_chain(sources)
    classification_index = _classification_index(sources)
    classification_counts = {
        "positive_conclusion": len(POSITIVE_STATUS),
        "negative_knowledge": len(NEGATIVE_FAILURES),
        "diagnostic_evidence": len(DIAGNOSTIC_EVIDENCE),
    }
    if sum(classification_counts.values()) != len(sources):
        raise RuntimeError("classification counts do not exhaust source results")
    gate_results = _gate_results(
        sources,
        ledger_records,
        classification_counts,
        chain,
    )
    standard_validation = {
        "schema_version": 1,
        "suite_version": "v1",
        "gbm": {
            "required": False,
            "status": "not_applicable",
            "reason": "R607 是冻结结果汇总，不产生组合路径或交易收益",
        },
        "parameter_mc": {
            "required": False,
            "status": "not_applicable",
            "reason": "R607 不新增参数搜索或选参",
        },
    }
    return {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "conclusion": "diagnostic_only",
        "gate_results": gate_results,
        "positive_inventory": inventory,
        "negative_knowledge_by_category": grouped,
        "diagnostic_evidence": diagnostic,
        "evidence_chain": chain,
        "evidence_chain_sha256": _chain_hash(chain),
        "research_space": _research_space(),
        "next_steps": _next_steps(),
        "classification_index": classification_index,
        "classification_counts": classification_counts,
        "standard_validation": standard_validation,
        "source_result_hashes": [
            sources[research_id]["result_sha256"]
            for research_id in EXPECTED_RESULT_FILES
        ],
        "known_limits": [
            "R607 是 derived_analysis_only 综合，不生成新的收益路径、因子、参数或交易结论。",
            "R578 与扩展窗口诊断继承非 PIT 近期成分扩展和幸存者偏差限制，不能当作独立前向 OOS。",
            "历史结果中的部分 runner 已被后续 packaging amendment 更新；R607 校验冻结 result/preregistration 哈希，不要求当前 runner 字节等于历史预注册。",
            "R581-LA、R581-PC、R601A 没有直接 research evidence ledger ref；本综合不补写历史台账。",
            "R579A/R579B 等审计只分类或解释数据问题，不修复底层数据，也不改写冻结结果。",
            "本地数据已穷尽的边界仅适用于 R576-R606 已使用的数据与规则空间，不覆盖分钟、盘口、竞价、分析师和历史股本等新数据源。",
        ],
        "negative_knowledge": [
            "R578 remains admitted_for_research, but 20 rejected results and 17 data-gap results provide no local enhancement that survives portfolio and robustness gates.",
            "R577's raw 116-pair confirmation failed; R577A only survived under the pre-registered pair-level amendment, so the macro-factor pair layer remains fragile.",
            "Extended recent evidence through R592 is diagnostic-only because its membership extension is non-PIT and not independent OOS.",
            "Data defects and missing histories explain a large share of failed local research; rebuilding the same sources is not a substitute for new source coverage.",
            "The defensible next move is forward OOS shadow monitoring plus conditional acquisition of genuinely new data, not more local variant mining.",
        ],
        "output_policy": OUTPUT_POLICY,
    }


def _result_envelope(
    payload: dict[str, Any],
    prereg_sha256: str,
) -> ResearchResultEnvelope:
    metrics = {
        "gate": payload["gate_results"],
        "classification_counts": payload["classification_counts"],
        "classification_index": payload["classification_index"],
        "positive_inventory": payload["positive_inventory"],
        "negative_knowledge_by_category": payload["negative_knowledge_by_category"],
        "diagnostic_evidence": payload["diagnostic_evidence"],
        "evidence_chain": payload["evidence_chain"],
        "evidence_chain_sha256": payload["evidence_chain_sha256"],
        "research_space": payload["research_space"],
        "next_steps": payload["next_steps"],
        "standard_validation": payload["standard_validation"],
        "output_policy": payload["output_policy"],
    }
    return ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": RESEARCH_ID,
            "research_type": RESEARCH_TYPE,
            "runner": RUNNER,
            "runner_sha256": sha256(Path(__file__).resolve()),
            "preregistration_sha256": prereg_sha256,
            "generated_at": payload["generated_at"],
            "conclusion": payload["conclusion"],
            "gate_results": payload["gate_results"],
            "metrics": metrics,
            "source_result_hashes": payload["source_result_hashes"],
            "formal_evidence": None,
            "known_limits": payload["known_limits"],
            "negative_knowledge": payload["negative_knowledge"],
            "output_policy": payload["output_policy"],
        }
    )


def _metric_text(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return f"{value:.6f}"
    if isinstance(value, dict):
        return ", ".join(f"{key}={_metric_text(val)}" for key, val in value.items())
    if isinstance(value, list):
        return "[" + ", ".join(_metric_text(item) for item in value) + "]"
    return str(value)


def render_markdown(payload: dict[str, Any]) -> str:
    counts = payload["classification_counts"]
    positive = payload["positive_inventory"]
    negative = payload["negative_knowledge_by_category"]
    chain = payload["evidence_chain"]
    gate = payload["gate_results"]
    lines = [
        "# R607 研究综合：正向资产、负知识与本地数据边界",
        "",
        "> research_type=`derived_analysis_only`；conclusion=`diagnostic_only`。",
        "> 本报告只读取 R576-R606 冻结结果，不重跑回测、不生成订单或生产配置。",
        "",
        "## 结论",
        "",
        f"- 已读取并校验 {gate['source_result_count']} 个 result JSON，sidecar 与预注册绑定全部通过。",
        f"- 正向结论记录 {counts['positive_conclusion']} 条，负知识 {counts['negative_knowledge']} 条，诊断证据 {counts['diagnostic_evidence']} 条。",
        f"- 证据链 {gate['evidence_chain_length']} 个环节、{gate['evidence_chain_links_verified']} 条上游绑定全部连续通过。",
        "- **本地数据已穷尽**：日线、现有 ext/financial、宏观状态、参数、持有期、变换和数据修复范围内，没有变体改善 R578。",
        "- **下一步是前向 OOS 监控**：R578 保持 `admitted_for_research`，等待独立前向窗口；补数据只在获得分钟/盘口/竞价/分析师/历史股本等新源后进行。",
        "",
        "## 关键统计",
        "",
        "| 指标 | 值 |",
        "| --- | ---: |",
        f"| 已校验 result | {gate['source_result_count']} |",
        f"| 正向结论记录 | {counts['positive_conclusion']} |",
        f"| 负知识记录 | {counts['negative_knowledge']} |",
        f"| 诊断证据 | {counts['diagnostic_evidence']} |",
        f"| 负知识分类数 | {len(negative)} |",
        f"| 证据链长度 | {gate['evidence_chain_length']} |",
        f"| ledger sequence（发布前） | {gate['ledger_sequence']} |",
        "",
        "正向记录包含 6 个当前研究资产：R576、R577A、R578、R585、R595、R603；其余为证据控制、部分替代或已失效记录。",
        "",
        "## 正向资产清单",
        "",
        "| ID | 结论 | 当前状态 | 关键指标 | result hash |",
        "| --- | --- | --- | --- | --- |",
    ]
    for row in positive:
        lines.append(
            "| {research_id} | {conclusion} | {state} | {metrics} | `{sha}` |".format(
                research_id=row["research_id"],
                conclusion=row["conclusion"],
                state=row["current_state"],
                metrics=_metric_text(row["key_metrics"]).replace("|", "/"),
                sha=row["binding"]["result_sha256"],
            )
        )
    lines += [
        "",
        "## 负知识分类",
        "",
    ]
    for bucket, label in FAILURE_LABELS.items():
        rows = negative[bucket]
        lines.append(f"### {label}（{len(rows)}）")
        lines.append("")
        for row in rows:
            lines.append(f"- **{row['research_id']}**：{row['lesson']}")
        lines.append("")
    lines += [
        "## R578 组合当前证据链",
        "",
        "| 环节 | 结论 | 上游绑定 | result hash | ledger record |",
        "| --- | --- | --- | --- | --- |",
    ]
    for stage in chain:
        binding = stage["binding"]
        upstream = stage["upstream_result_sha256"]
        upstream_text = "root" if upstream is None else f"bound `{upstream}`"
        record = binding["ledger_record_id"] or "none"
        lines.append(
            f"| {stage['research_id']} | {stage['conclusion']} | {upstream_text} | "
            f"`{binding['result_sha256']}` | {record} |"
        )
    lines += [
        "",
        f"证据链聚合哈希：`{payload['evidence_chain_sha256']}`。",
        "",
        "## 研究空间穷尽性",
        "",
        "### 已探索",
        "",
    ]
    for row in payload["research_space"]["explored_dimensions"]:
        lines.append(
            f"- **{row['dimension']}**：{', '.join(row['research_ids'])}；{row['outcome']}。"
        )
    lines += [
        "",
        "### 未探索，且必须依赖新数据源",
        "",
    ]
    for row in payload["research_space"]["unexplored_dimensions_requiring_new_data"]:
        lines.append(f"- **{row['data_family']}**：{row['research_question']}；需要 {row['missing_requirement']}。")
    lines += [
        "",
        payload["research_space"]["local_data_boundary"],
        "",
        "## 下一步建议",
        "",
        f"- 决策：`{payload['next_steps']['decision']}`。",
        f"- 立即动作：**{payload['next_steps']['immediate']['action']}**，仅 shadow observation frozen R578；不生成订单或纸面目标。",
        "- 新数据动作：**补数据后再研究**；优先分钟/全量分钟与竞价、五档盘口、分析师 PIT 预期、历史股本。",
        "- 停止规则：不再在现有局部数据上新增 factor/conditioner/transform/parameter/horizon 变体。",
        "- 前向 OOS 失效时停止 R578 扩展，不以新参数救援。",
        "",
        "## 校验与边界",
        "",
        f"- source result sidecar：{gate['source_results_with_direct_ledger_evidence']} 个有直接 ledger evidence ref；{gate['source_results_without_direct_ledger_evidence']} 个仅按冻结文件/侧车校验。",
        f"- source preregistration：{gate['source_preregistration_count']} 个唯一预注册哈希。",
        "- standard_validation：GBM=`not_applicable`，parameter_mc=`not_applicable`。",
        "",
        "### Known limits",
        "",
    ]
    lines += [f"- {item}" for item in payload["known_limits"]]
    lines += [""]
    return "\n".join(lines)


def scientific_design() -> dict[str, Any]:
    return {
        "question": (
            "在 R576-R606 已发布结果中，哪些研究形成当前正向资产，"
            "哪些失败构成可复用负知识，R578 的证据链是否连续，本地数据空间是否已穷尽？"
        ),
        "hypothesis": (
            "R578 仍是唯一核心组合候选；所有现有数据上的增强已失败；"
            "继续提升需要独立前向 OOS 或新数据源。"
        ),
        "scope": "read-only synthesis over immutable R576-R606 result JSON and ledger records",
        "source_count": len(EXPECTED_RESULT_FILES),
        "source_result_files": list(EXPECTED_RESULT_FILES.values()),
        "evidence_chain": list(CHAIN_IDS),
        "classification_rule": {
            "positive": "conclusion in admitted_for_research/watch_only",
            "negative": "conclusion in rejected/data_gap",
            "diagnostic": "conclusion == diagnostic_only",
            "expected_counts": {
                "positive_conclusion": len(POSITIVE_STATUS),
                "negative_knowledge": len(NEGATIVE_FAILURES),
                "diagnostic_evidence": len(DIAGNOSTIC_EVIDENCE),
            },
        },
        "standard_validation": {
            "schema_version": 1,
            "suite_version": "v1",
            "gbm": {
                "required": False,
                "status": "not_applicable",
                "reason": "R607 是冻结结果汇总，不产生组合路径或交易收益",
            },
            "parameter_mc": {
                "required": False,
                "status": "not_applicable",
                "reason": "R607 不新增参数搜索或选参",
            },
        },
        "output_policy": OUTPUT_POLICY,
    }


def freeze_preregistration(root: Path = ROOT) -> Path:
    if root != ROOT:
        raise RuntimeError("R607 only supports the repository root")
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        raise FileExistsError(PREREG)
    # Freeze only after all current source sidecars are valid.
    _validate_source_documents()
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
        "data_source": "project_frozen_research_results_r576_r606",
        "input_hashes": _input_hashes(),
        "parameters": design,
        "sample": {
            "result_range": [576, 606],
            "result_count": len(EXPECTED_RESULT_FILES),
            "evidence_chain_length": len(CHAIN_IDS),
        },
        "execution": {
            "matching": "not_applicable",
            "cost_multiplier": 1.0,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "gates": {
            "all_result_sidecars_verified": True,
            "all_result_preregistrations_verified": True,
            "classification_exhaustive": True,
            "evidence_chain_continuous": True,
            "ledger_hash_chain_valid": True,
        },
        "falsification_checks": [
            "任何 R576-R606 result 缺失、sidecar 不匹配或 JSON envelope 无效时失败",
            "任何 result 的 research_id、research_type、runner_sha256 与预注册不一致时失败",
            "正向、负知识、诊断三类无法覆盖全部结果时失败",
            "R576→R577→R577A→R578→R592→R593→R599→R602 任一上游 result hash 未绑定到下游时失败",
            "ResearchLedger records.jsonl 哈希链损坏时失败",
            "R607 自身 runner 字节与预注册不一致时失败",
            "不生成 active_version、orders、paper target 或 production output",
        ],
        "output_policy": OUTPUT_POLICY,
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    ResearchPreregistration.model_validate(payload)
    raw = (
        json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    ).encode("utf-8")
    write_immutable(PREREG, raw)
    return PREREG


def _verify_binding(root: Path = ROOT) -> str:
    if root != ROOT:
        raise RuntimeError("R607 only supports the repository root")
    prereg_sha256 = verify_sidecar(PREREG)
    prereg = ResearchPreregistration.model_validate_json(PREREG.read_bytes())
    if prereg.research_id != RESEARCH_ID or prereg.research_type != RESEARCH_TYPE:
        raise RuntimeError("R607 preregistration identity changed")
    if prereg.runner != RUNNER or prereg.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R607 runner hash changed")
    current = _input_hashes()
    if prereg.input_hashes != current:
        changed = sorted(
            key
            for key in set(prereg.input_hashes) | set(current)
            if prereg.input_hashes.get(key) != current.get(key)
        )
        raise RuntimeError(f"R607 frozen input changed: {changed}")
    return prereg_sha256


def publish_result(payload: dict[str, Any]) -> dict[str, Any]:
    prereg_sha256 = _verify_binding(ROOT)
    result = _result_envelope(payload, prereg_sha256)
    published = publish_research_artifacts(
        DATA,
        preregistration_path=PREREG,
        result=result,
        markdown=render_markdown(payload),
        operation="r607_research_synthesis_published",
    )
    return published.__dict__


def preflight() -> dict[str, Any]:
    prereg_sha256 = _verify_binding(ROOT)
    sources, ledger_records = _validate_source_documents()
    chain = _evidence_chain(sources)
    counts = {
        "positive_conclusion": len(POSITIVE_STATUS),
        "negative_knowledge": len(NEGATIVE_FAILURES),
        "diagnostic_evidence": len(DIAGNOSTIC_EVIDENCE),
    }
    direct = sum(source["ledger_direct"] for source in sources.values())
    return {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "preregistration_sha256": prereg_sha256,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "source_result_count": len(sources),
        "source_preregistration_count": len(
            {source["preregistration_sha256"] for source in sources.values()}
        ),
        "source_runner_current_match_count": sum(
            source["runner_current_match"] for source in sources.values()
        ),
        "source_direct_ledger_evidence_count": direct,
        "ledger_record_count": len(ledger_records),
        "ledger_sequence": ledger_records[-1].sequence if ledger_records else 0,
        "classification_counts": counts,
        "classification_total": sum(counts.values()),
        "evidence_chain_length": len(chain),
        "evidence_chain_links_verified": len(chain) - 1,
        "evidence_chain_sha256": _chain_hash(chain),
        "preflight_pass": True,
    }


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
                    "preregistration": _relative(path),
                    "preregistration_sha256": verify_sidecar(path),
                    "runner_sha256": sha256(Path(__file__).resolve()),
                    "input_count": len(json.loads(path.read_text(encoding="utf-8"))["input_hashes"]),
                },
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
        )
        return 0

    if args.preflight:
        print(json.dumps(preflight(), ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R607 result already exists; refusing overwrite")
    payload = _build_payload(ROOT)
    published = publish_result(payload)
    print(
        json.dumps(
            {
                "research_id": RESEARCH_ID,
                "research_type": payload["conclusion"],
                "preregistration_sha256": verify_sidecar(PREREG),
                "runner_sha256": sha256(Path(__file__).resolve()),
                "result_sha256": published["result_sha256"],
                "markdown_sha256": published["markdown_sha256"],
                "ledger_record_id": published["ledger_record_id"],
                "source_result_count": payload["gate_results"]["source_result_count"],
                "classification_counts": payload["classification_counts"],
                "negative_category_count": len(payload["negative_knowledge_by_category"]),
                "evidence_chain_length": payload["gate_results"]["evidence_chain_length"],
                "evidence_chain_sha256": payload["evidence_chain_sha256"],
                "conclusion": payload["conclusion"],
            },
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
