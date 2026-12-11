#!/usr/bin/env python3
"""R667C: fixed 20/60-session K7-controlled financial increment screen.

The frozen R661A directions are hypotheses, not a new factor discovery. Only
local historical data through 2026-11-05 are read. This runner creates no new
backtest, portfolio return, order, paper target, active version or schedule.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
import time
from datetime import datetime
from functools import cache
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "backend", ROOT / "scripts"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import research_r661a_full_library_incremental_screen as r661a  # noqa: E402
import research_r667_financial_increment_stats as stats  # noqa: E402
import research_r667_financial_increment_screen as predecessor  # noqa: E402
import research_r667a_financial_increment_recovery as prior_recovery  # noqa: E402
import research_r667b_financial_increment_recovery as immediate_recovery  # noqa: E402

from app.factor_research.locking import FileLockUnavailableError  # noqa: E402
from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)

RESEARCH_ID = "R667C"
RESEARCH_TYPE = "statistical_screen"
RUNNER = "scripts/research_r667c_financial_increment_recovery.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r667c_financial_increment_recovery_preregistration.json"
)
PREREG_PATH = ROOT / RESEARCH_PREREGISTRATION
RESEARCH_CONTRACT_HELPER_FOR = RESEARCH_PREREGISTRATION
RESULT_PATH = PREREG_PATH.with_name(
    PREREG_PATH.name.replace("_preregistration.json", "_result.json")
)
MARKDOWN_PATH = RESULT_PATH.with_suffix(".md")
ATTEMPT_PATH = RESULT_PATH.with_name(
    RESULT_PATH.name.replace("_result.json", "_attempt.json")
)
SPEC_PATH = (
    ROOT
    / "docs/superpowers/specs/2026-12-11-r667-medium-horizon-financial-increment.md"
)
PLAN_PATH = (
    ROOT
    / "docs/superpowers/plans/2026-12-11-r667-medium-horizon-financial-increment.md"
)
R661A_RESULT_PATH = ROOT / r661a.RESEARCH_PREREGISTRATION.replace(
    "_preregistration.json", "_result.json"
)
R657A_RESULT_PATH = (
    ROOT / "data/factor_research/research/r657a_k6_cash_quality_result.json"
)
PRIOR_PATHS = {
    "P8": "p8_financial_increment_2026-11-12.json",
    "R393": "r393_financial_structure_2026-11-22.json",
    "R412": "r412_financial_base_2026-11-22.json",
    "R422": "r422_financial_multihorizon_neutral_2026-11-22.json",
    "R429": "r429_financial_quality_gap_2026-11-22.json",
    "R547": "r547_incremental_factor_screen_result.json",
    "R548": "r548_multi_horizon_incremental_screen_result.json",
    "R662": "r662r5_recovery_result.json",
    "R663": "r663c_factor_reuse_result.json",
    "R664": "r664b_factor_reuse_result.json",
    "R665": "r665a_credit_state_screen_result.json",
    "R666": "r666f_etf_share_state_screen_result.json",
}
EXPECTED_CANDIDATES = {
    "management_expense_ratio_ttm_low": {
        "direction": "high",
        "definition_fingerprint": "sha256:2460448b034476e7b662a729625d24ad9a16e2b3378b7dc33f9e93188791ecf7",
        "r661a_train_partial_ic": 0.010831,
        "r661a_train_partial_nw_t": 0.962742,
        "prior_negative": ["R393", "R429", "R547", "R548"],
    },
    "revenue_yoy_latest": {
        "direction": "low",
        "definition_fingerprint": "sha256:d9e80feca5408579aedcdc064cb9773beca6fab4689b5f707a332352ad12d6cc",
        "r661a_train_partial_ic": 0.016925,
        "r661a_train_partial_nw_t": 1.664676,
        "prior_negative": ["P8", "R412", "R422", "R547", "R548"],
    },
}
R667_PREREG_PATH = ROOT / predecessor.RESEARCH_PREREGISTRATION
R667_ATTEMPT_PATH = ROOT / "data/factor_research/research/r667_financial_increment_screen_attempt.json"
R667_EXPECTED_RUNNER_SHA256 = "9ec3520651b7e8f388a3cb71cfce097dc7b06df5a32e5a20e941dffed0198476"
R667_EXPECTED_PREREGISTRATION_SHA256 = "c12a06a445f931ed6a99c262ad13cca3523fc111efca0f46c0ad0d3573d136fd"


def _recovery_lineage() -> dict[str, Any]:
    if sha256(ROOT / predecessor.RUNNER) != R667_EXPECTED_RUNNER_SHA256:
        raise RuntimeError("R667 predecessor runner bytes changed")
    if verify_sidecar(R667_PREREG_PATH) != R667_EXPECTED_PREREGISTRATION_SHA256:
        raise RuntimeError("R667 predecessor preregistration changed")
    attempt = json.loads(R667_ATTEMPT_PATH.read_text(encoding="utf-8"))
    if attempt["research_id"] != "R667" or attempt["attempted_runner_sha256"] != R667_EXPECTED_RUNNER_SHA256:
        raise RuntimeError("R667 failed attempt identity changed")
    if attempt["attempted_preregistration_sha256"] != R667_EXPECTED_PREREGISTRATION_SHA256:
        raise RuntimeError("R667 failed attempt preregistration hash changed")
    if attempt["stage"] != "preflight" or attempt["impact"]["statistics_computed"] is not False:
        raise RuntimeError("R667 must have failed before any new statistics")
    if attempt["impact"]["result_published"] is not False or predecessor.RESULT_PATH.exists():
        raise RuntimeError("R667 predecessor has a published result")
    return {
        "predecessor_research_id": "R667",
        "predecessor_runner": predecessor.RUNNER,
        "predecessor_runner_sha256": R667_EXPECTED_RUNNER_SHA256,
        "predecessor_preregistration_sha256": R667_EXPECTED_PREREGISTRATION_SHA256,
        "failed_attempt": str(R667_ATTEMPT_PATH.relative_to(ROOT)),
        "failed_attempt_sha256": verify_sidecar(R667_ATTEMPT_PATH),
        "failure": "Pydantic normalized integer cost_multiplier=2 to 2.0 in typed execution; comparison was not normalized",
        "correction": "compare both frozen and expected execution through ResearchPreregistration.model_dump(mode=json)",
        "statistics_computed_by_predecessor": False,
        "result_published_by_predecessor": False,
        "scientific_design_unchanged": True,
        "new_formal_runs": 0,
    }


R667B_PREREG_PATH = ROOT / immediate_recovery.RESEARCH_PREREGISTRATION
R667B_ATTEMPT_PATH = ROOT / "data/factor_research/research/r667b_financial_increment_recovery_attempt.json"
R667B_EXPECTED_PREREGISTRATION_SHA256 = "aa73d420e296d7a6642bc66e06c937350653dab96d8ca31f64f02fd9190fa6ac"
R667B_EXPECTED_RUNNER_SHA256 = "475e565b9641a70000ccbb113a77c6d755df0427f01477d84bd05b2b36ec6b2f"
R667B_DELIVERED_RUNNER_SHA256 = "3ffee6db0b29ae6b80f4f08c476c46e68a11d7368eda32b349ae40e1fa947169"
R667A_PREREG_PATH = ROOT / prior_recovery.RESEARCH_PREREGISTRATION
R667A_ATTEMPT_PATH = ROOT / "data/factor_research/research/r667a_financial_increment_recovery_attempt.json"
R667A_EXPECTED_PREREGISTRATION_SHA256 = "dd9a5f8eeea037449649224a31a9fa8c9175ba4c1d66a106a4de8a538ed962d2"
R667A_EXPECTED_RUNNER_SHA256 = "92731e9aa310a8cc43af665903d031f2471b7b34432806ee699c3969cb377a52"


def _recovery_lineage() -> dict[str, Any]:
    parent = immediate_recovery._recovery_lineage()
    if sha256(ROOT / immediate_recovery.RUNNER) != R667B_DELIVERED_RUNNER_SHA256:
        raise RuntimeError("R667B delivered runner identity changed")
    drift_path = ROOT / "data/factor_research/research/r667b_financial_increment_recovery_runner_drift.json"
    drift = json.loads(drift_path.read_text(encoding="utf-8"))
    if drift["attempted_runner_sha256"] != R667B_EXPECTED_RUNNER_SHA256 or drift["delivered_runner_sha256"] != R667B_DELIVERED_RUNNER_SHA256:
        raise RuntimeError("R667B runner drift disclosure changed")
    if verify_sidecar(R667B_PREREG_PATH) != R667B_EXPECTED_PREREGISTRATION_SHA256:
        raise RuntimeError("R667B preregistration changed")
    immediate_attempt = json.loads(R667B_ATTEMPT_PATH.read_text(encoding="utf-8"))
    if immediate_attempt["attempted_runner_sha256"] != R667B_EXPECTED_RUNNER_SHA256 or immediate_attempt["impact"]["statistics_computed"] is not False:
        raise RuntimeError("R667B preflight failure identity changed")
    if immediate_recovery.RESULT_PATH.exists():
        raise RuntimeError("R667B result already exists")
    if sha256(ROOT / prior_recovery.RUNNER) != R667A_EXPECTED_RUNNER_SHA256:
        raise RuntimeError("R667A runner identity changed")
    if verify_sidecar(R667A_PREREG_PATH) != R667A_EXPECTED_PREREGISTRATION_SHA256:
        raise RuntimeError("R667A frozen preregistration changed")
    attempt = json.loads(R667A_ATTEMPT_PATH.read_text(encoding="utf-8"))
    if attempt["attempted_runner_sha256"] != R667A_EXPECTED_RUNNER_SHA256 or attempt["attempted_preregistration_sha256"] != R667A_EXPECTED_PREREGISTRATION_SHA256:
        raise RuntimeError("R667A attempt identity changed")
    if attempt["impact"]["statistics_computed"] is not True or attempt["impact"]["result_published"] is not False:
        raise RuntimeError("R667A publication failure boundary changed")
    if prior_recovery.RESULT_PATH.exists() or prior_recovery.MARKDOWN_PATH.exists():
        raise RuntimeError("R667A predecessor result was published")
    return {
        "predecessor_research_id": "R667B",
        "predecessor_runner": immediate_recovery.RUNNER,
        "predecessor_runner_sha256": R667B_EXPECTED_RUNNER_SHA256,
        "predecessor_preregistration_sha256": R667B_EXPECTED_PREREGISTRATION_SHA256,
        "failed_attempt": str(R667B_ATTEMPT_PATH.relative_to(ROOT)),
        "failed_attempt_sha256": verify_sidecar(R667B_ATTEMPT_PATH),
        "predecessor_delivered_runner_sha256": R667B_DELIVERED_RUNNER_SHA256,
        "predecessor_drift_sha256": verify_sidecar(drift_path),
        "failure": "result envelope referenced absent disposition.train_eligible_ids after frozen statistics",
        "correction": "derive train_eligible_ids from the unchanged disposition evaluations",
        "statistics_computed_by_predecessor": False,
        "result_published_by_predecessor": False,
        "scientific_design_unchanged": True,
        "new_formal_runs": 0,
        "r667_failure": parent,
        "immediate_failure_stage": "preflight_historical_test_binding",
        "final_correction": "inherit prior frozen test hashes, bind new recovery test separately, derive eligible ids from unchanged evaluations",
    }


CANDIDATE_BASELINE_CORR = {
    "management_expense_ratio_ttm_low": 0.135604,
    "revenue_yoy_latest": 0.178367,
}


@cache
def _r659a() -> Any:
    return r661a._load_module("research_r659a_cash_quality_execution_budget")


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def canonical_sha256(value: Any) -> str:
    return r661a.canonical_sha256(value)


def verify_sidecar(path: Path) -> str:
    return r661a.verify_sidecar(Path(path))


def output_policy() -> dict[str, Any]:
    return {
        "active_version": None,
        "orders_generated": False,
        "paper_target_generated": False,
        "production_enabled": False,
    }


def known_limits() -> list[str]:
    return [
        "R667C 是 statistical_screen，只评估横截面 raw/partial IC，不是组合回测、盈亏比、成本后 alpha 或因果证明。",
        "固定当前 283 只 HS300 成分有幸存者偏差，historical_pit_claim=false；财务字段沿用项目公告日 PIT 处理。",
        "20/60 日 close-to-close 标签从 t 到 t+h，存在重叠且不是 t+1 开盘可交易收益；HAC 不消除该限制。",
        "方向沿用 R661A train；管理费用率 high 是弱且与 R393/R429 冲突的 falsification 假设，不得由 validation/recent/full 再反向。",
        "营收增长 low 与 P8/R412/R422 旧 high 方向的负结果一致；R547/R548 的组合负知识保留。",
        "R661A 后 current-members 元数据及三个运行时文件不同；当前字节另行绑定，不能声称 R661A 完整旧输入复现。",
        "20/60 日双正和 NW t>=1.0 只是本轮预检，不是统计显著性、生产有效性或自动组合授权。",
        "年度符号、月度表现、validation/recent/full、集中度、bootstrap 和单窗 MDD 均不作宽门禁。",
        "只使用截至 2026-11-05 的本地历史数据，不采集、不同步、不联网、不新增定时任务。",
    ]


def _candidate_binding() -> dict[str, Any]:
    result_hash = verify_sidecar(R661A_RESULT_PATH)
    result = json.loads(R661A_RESULT_PATH.read_text(encoding="utf-8"))
    factors = result["metrics"]["factors"]
    out: dict[str, Any] = {}
    for factor_id, expected in EXPECTED_CANDIDATES.items():
        observed = factors[factor_id]
        orientation = observed["orientation"]
        correlation = observed["baseline_correlation"]["abs_mean_signed"]
        checks = {
            "direction": {1: "high", -1: "low"}.get(orientation.get("selected_sign")),
            "fingerprint": observed["definition_fingerprint"],
            "train_partial_ic": observed["train_partial_directional_mean"],
            "train_partial_nw_t": observed["train_partial_nw_t"],
            "baseline_corr": correlation,
            "pit": observed["pit_status"],
            "future": observed["future_data_status"],
        }
        orientation_direction = {1: "high", -1: "low"}.get(
            orientation.get("selected_sign")
        )
        if (
            checks["direction"] != expected["direction"]
            or orientation_direction != expected["direction"]
            or checks["fingerprint"] != expected["definition_fingerprint"]
        ):
            raise RuntimeError(f"R667C R661A candidate orientation changed: {factor_id}")
        if (
            checks["train_partial_ic"] != expected["r661a_train_partial_ic"]
            or checks["train_partial_nw_t"] != expected["r661a_train_partial_nw_t"]
        ):
            raise RuntimeError(
                f"R667C R661A candidate train evidence changed: {factor_id}"
            )
        if (
            checks["pit"] != "verified"
            or checks["future"] != "clear"
            or observed["lookahead_blocked"]
        ):
            raise RuntimeError(f"R667C candidate data integrity failed: {factor_id}")
        if correlation != CANDIDATE_BASELINE_CORR[factor_id]:
            raise RuntimeError(
                f"R667C baseline correlation evidence changed: {factor_id}"
            )
        out[factor_id] = {
            **expected,
            "source_result_sha256": result_hash,
            "r661a_orientation": orientation,
            "r661a_baseline_abs_mean_signed_corr": correlation,
            "same_axis_extension_excluded": factor_id
            == "management_expense_ratio_ttm_low",
            "scope": "current_K7_medium_horizon_revalidation_not_new_factor",
        }
    return out


def _source_bindings() -> dict[str, Any]:
    paths = {
        "r661a_result": R661A_RESULT_PATH,
        "r661a_prereg": ROOT / r661a.RESEARCH_PREREGISTRATION,
        "r657a_result": R657A_RESULT_PATH,
    }
    for key, filename in PRIOR_PATHS.items():
        paths[f"prior_{key}"] = ROOT / "data/factor_research/research" / filename
    return {
        key: {"path": str(path.relative_to(ROOT)), "sha256": verify_sidecar(path)}
        for key, path in paths.items()
    }


def scientific_design() -> dict[str, Any]:
    candidates = _candidate_binding()
    return {
        "question": "两个已有财务因子在固定 K7 cash-quality 0.25 控制下，20/60 日横截面 partial IC 是否值得一次固定组合复验？",
        "hypothesis": "历史弱/负因子可能存在期限依赖；R667C 只复验新期限与当前控制基线，不重新选择方向。",
        "candidates": candidates,
        "horizons": list(stats.HORIZONS),
        "windows": {
            name: {"start": start.isoformat(), "end": end.isoformat()}
            for name, (start, end) in stats.WINDOWS.items()
        },
        "label_protocol": {
            "definition": "global-session t+h close / t close - 1; missing target price stays null",
            "label_end": "h-th date on the global sorted distinct trading calendar",
            "purge": "t and label_end both inside evaluation window",
            "decision_values": "unrounded directional mean and NW t; display values rounded separately",
            "overlapping": True,
            "not_portfolio_return": True,
        },
        "baseline": {
            "source": "R657A K7 cash-quality residual 0.25 prepared full score",
            "field": "r657_k7_cq_w0p25_source_score",
            "expected_array_sha256": r661a.BASELINE_SCORE_SHA256,
            "role": "cross_sectional_rank_control_only",
        },
        "statistics": {
            "raw": "daily Spearman rank correlation",
            "partial": "daily double-residual Pearson correlation of candidate and forward-return ranks on K7 rank",
            "minimum_cross_section": stats.MIN_CROSS_SECTION,
            "minimum_train_valid_dates": stats.MIN_VALID_DATES,
            "newey_west_lag": "equals horizon",
            "no_zero_fill": True,
            "annual_signs": "disclosure_only_no_veto",
        },
        "selection": {
            "scope": "train_only",
            "direction_source": "R661A train frozen; no reorientation",
            "train_rule": "both h20/h60 partial directional mean>0, n_dates>=60, directional NW t>=1.0",
            "test_family_size": 4,
            "p_values": "descriptive_only_no_multiple_testing_threshold_fishing",
            "watch_candidate_cap": 1,
            "ordering": [
                "h20_partial_nw_t_desc",
                "h60_partial_nw_t_desc",
                "factor_id_asc",
            ],
            "validation_recent_full_used_for_selection": False,
        },
        "followup": {
            "rejected": "retain negative knowledge; no R667C portfolio backtest",
            "watch_only": "at most one separately designed and preregistered fixed small-weight K7 diagnostic",
            "no_automatic_weight_or_activation": True,
            "broad_vetoes_forbidden": [
                "monthly_profit",
                "single_window_mdd",
                "bootstrap",
                "concentration",
                "validation_sign",
            ],
        },
        "standard_validation": {
            "suite_version": "v1",
            "gbm": {
                "required": False,
                "status": "not_applicable",
                "reason": "No portfolio path is created.",
            },
            "parameter_mc": {
                "required": False,
                "status": "not_applicable",
                "reason": "Two directions, factors and horizons are fixed; no parameter search.",
            },
        },
    }


def _preregistration_payload(*, root: Path = ROOT) -> dict[str, Any]:
    if root != ROOT:
        raise ValueError("R667C immutable production binding requires the project root")
    baseline = r661a._baseline_binding(root)
    universe = r661a._fixed_universe(root)
    if baseline["field"] != scientific_design()["baseline"]["field"]:
        raise RuntimeError("R667C baseline field differs from the frozen array hash")
    original_prereg = json.loads((ROOT / r661a.RESEARCH_PREREGISTRATION).read_text())
    current_hashes = r661a._input_hashes(root, baseline=baseline)
    drift = {
        key: {"r661a": original_prereg["input_hashes"].get(key), "current": digest}
        for key, digest in current_hashes.items()
        if original_prereg["input_hashes"].get(key) != digest
    }
    if set(drift) != {
        "current_members",
        "runtime.backend.app.data_quality.kline_partitions.py",
        "runtime.backend.app.factor_research.extended_parameter_data.py",
        "runtime.backend.app.factor_research.research_contract.py",
    }:
        raise RuntimeError(f"R667C unreviewed R661A input drift: {sorted(drift)}")
    prior_prereg = json.loads(R667A_PREREG_PATH.read_text(encoding="utf-8"))
    input_hashes = {
        **current_hashes,
        "r667_spec": sha256(SPEC_PATH),
        "r667_plan": sha256(PLAN_PATH),
        "r667_helper": sha256(
            ROOT / "scripts/research_r667_financial_increment_stats.py"
        ),
        "r667_helper_tests": prior_prereg["input_hashes"]["r667_helper_tests"],
        "r667_runner_tests": prior_prereg["input_hashes"]["r667_runner_tests"],
        "r667b_recovery_tests": sha256(
            ROOT / "backend/tests/test_research_r667b_financial_increment_recovery.py"
        ),
        "r667_method_code": r661a._method_code_binding()["aggregate_sha256"],
        "r667_preregistration": R667_EXPECTED_PREREGISTRATION_SHA256,
        "r667_runner": R667_EXPECTED_RUNNER_SHA256,
        "r667_attempt": verify_sidecar(R667_ATTEMPT_PATH),
        "r667a_preregistration": R667A_EXPECTED_PREREGISTRATION_SHA256,
        "r667a_runner": R667A_EXPECTED_RUNNER_SHA256,
        "r667a_attempt": verify_sidecar(R667A_ATTEMPT_PATH),
        "r667b_preregistration": R667B_EXPECTED_PREREGISTRATION_SHA256,
        "r667b_runner": R667B_EXPECTED_RUNNER_SHA256,
        "r667b_delivered_runner": R667B_DELIVERED_RUNNER_SHA256,
        "r667b_drift": verify_sidecar(ROOT / "data/factor_research/research/r667b_financial_increment_recovery_runner_drift.json"),
        "r667b_attempt": verify_sidecar(R667B_ATTEMPT_PATH),
        **{
            f"source_{key}": value["sha256"]
            for key, value in _source_bindings().items()
        },
    }
    helpers = {
        "scripts/research_r667_financial_increment_stats.py": {
            "owner_research_id": RESEARCH_ID,
            "role": "pure fixed 20/60-day raw and K7-residual rank IC",
            "sha256": input_hashes["r667_helper"],
            "test_path": "backend/tests/test_research_r667_financial_increment_stats.py",
            "test_sha256": input_hashes["r667_helper_tests"],
        }
    }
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
        "data_source": "project_local_R661A_factor_chain_plus_frozen_R657A_K7_prepared_score_cutoff_2026_11_05",
        "input_hashes": input_hashes,
        "parameters": {
            **design,
            "bound_research_helpers": {
                **helpers,
                immediate_recovery.RUNNER: {
                    "owner_research_id": RESEARCH_ID,
                    "role": "retained failed R667B identity; no statistics or result",
                    "sha256": R667B_DELIVERED_RUNNER_SHA256,
                },
                prior_recovery.RUNNER: {
                    "owner_research_id": RESEARCH_ID,
                    "role": "retained failed R667A identity; not executable evidence",
                    "sha256": R667A_EXPECTED_RUNNER_SHA256,
                },
                predecessor.RUNNER: {
                    "owner_research_id": RESEARCH_ID,
                    "role": "retained failed predecessor identity; not executable recovery evidence",
                    "sha256": R667_EXPECTED_RUNNER_SHA256,
                },
            },
            "universe": {
                "policy": "fixed_current_constituents",
                "count": universe["summary"]["selected_count"],
                "symbols_sha256": universe["selected_symbols_sha256"],
                "historical_pit_claim": False,
            },
            "prepared_matrix_binding": {
                "windows": baseline["prepared_matrix"],
                "score_binding": baseline["score_binding"],
                "score_binding_sha256": baseline["score_binding_sha256"],
            },
            "r661a_input_reconciliation": {
                "status": "new_current_observation_not_full_frozen_reproduction",
                "drift": drift,
            },
            "runtime_receipt": baseline["runtime_receipt"],
            "recovery_lineage": _recovery_lineage(),
            "known_limits": known_limits(),
        },
        "sample": {
            "start": stats.START.isoformat(),
            "end": stats.CUTOFF.isoformat(),
            "windows": design["windows"],
            "universe_policy": "fixed_current_constituents",
            "historical_pit_claim": False,
            "survivorship_bias": "acknowledged",
        },
        "execution": {
            "matching": "statistical_close_to_close_forward_labels_no_trade_simulation",
            "cost_multiplier": 2,
            "cost_stress_multiplier": None,
            "cost_warning_multiplier": None,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "gates": {
            "method": "two_fixed_financial_axes_by_20_and_60_day_partial_rank_ic",
            "selection": design["selection"],
            "data_integrity": "R661A verified PIT/future clear and no blocked lookahead",
            "known_limits": known_limits(),
            "standard_validation": design["standard_validation"],
        },
        "falsification_checks": [
            "R661A result and all prior evidence sidecars match",
            "candidate directions are frozen and cannot use validation/recent/full",
            "baseline score array hash resolves uniquely to R657A K7 cash-quality 0.25",
            "panel keys are unique; labels have finite positive endpoints and per-horizon label_end",
            "window statistics purge labels whose label_end crosses the window",
            "minimum cross-section is 30 and missing values are never zero-filled",
            "four disclosed tests; no direction, horizon or weight grid",
            "no portfolio return or new formal backtest; no orders, paper targets, active or production output",
        ],
        "output_policy": output_policy(),
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    return ResearchPreregistration.model_validate(payload).model_dump(mode="json")


def _write_immutable(path: Path, raw: bytes) -> None:
    r661a._immutable_write(path, raw)


def freeze_preregistration() -> Path:
    payload = _preregistration_payload()
    _write_immutable(
        PREREG_PATH,
        (
            json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        ).encode(),
    )
    return PREREG_PATH


def _verify_preregistration() -> dict[str, Any]:
    digest = verify_sidecar(PREREG_PATH)
    prereg = ResearchPreregistration.model_validate_json(PREREG_PATH.read_bytes())
    if prereg.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R667C runner changed after preregistration")
    expected = _preregistration_payload()
    normalized = ResearchPreregistration.model_validate(expected)
    for field in (
        "input_hashes",
        "parameters",
        "sample",
        "execution",
        "gates",
        "falsification_checks",
    ):
        if prereg.model_dump(mode="json")[field] != normalized.model_dump(mode="json")[field]:
            raise RuntimeError(f"R667C frozen {field} changed")
    return {"preregistration": prereg, "preregistration_sha256": digest}


def _build_panel() -> tuple[pl.DataFrame, dict[str, Any]]:
    factor_panel, factor_evidence = r661a._build_r661_factor_panel(
        ROOT, cutoff=stats.CUTOFF
    )
    missing = sorted(set(EXPECTED_CANDIDATES) - set(factor_panel.columns))
    if missing:
        raise RuntimeError(f"R667C candidate factor panel missing: {missing}")
    baseline = r661a._baseline_binding(ROOT)
    panel, baseline_evidence = r661a._attach_baseline_score(factor_panel, baseline)
    if panel["date"].max() != stats.CUTOFF:
        raise RuntimeError("R667C local panel exceeds or misses the frozen cutoff")
    panel = panel.filter(
        (pl.col("date") >= stats.START) & (pl.col("date") <= stats.CUTOFF)
    )
    for factor_id in EXPECTED_CANDIDATES:
        full = panel.filter(
            (pl.col("date") >= stats.START) & (pl.col("date") <= stats.CUTOFF)
        )
        coverage = full.select(
            (pl.col(factor_id).is_not_null() & pl.col(factor_id).is_finite()).mean()
        ).item()
        expected = r661a_result_coverage(factor_id)
        if abs(float(coverage) - expected) > 1e-6:
            raise RuntimeError(
                f"R667C factor coverage differs from R661A: {factor_id} {coverage} != {expected}"
            )
    return panel, {
        "factor_panel": factor_evidence,
        "baseline": baseline_evidence,
        "rows": panel.height,
        "cutoff": str(stats.CUTOFF),
    }


def r661a_result_coverage(factor_id: str) -> float:
    result = json.loads(R661A_RESULT_PATH.read_text(encoding="utf-8"))
    return float(result["metrics"]["factors"][factor_id]["coverage_ratio_full"])


def standard_validation_receipt() -> dict[str, Any]:
    declaration = scientific_design()["standard_validation"]
    receipt = build_standard_validation_receipt(
        declaration["gbm"], declaration["parameter_mc"], artifacts=[]
    )
    checked = check_standard_validation_constraints(
        receipt, research_type=RESEARCH_TYPE
    )
    if not checked["pass"]:
        raise RuntimeError(
            f"R667C standard validation receipt invalid: {checked['errors']}"
        )
    return receipt


def _metrics() -> dict[str, Any]:
    binding = _verify_preregistration()
    panel, evidence = _build_panel()
    analysis = stats.analyze_panel(panel)
    if (
        binding["preregistration"].parameters["candidates"].keys()
        != EXPECTED_CANDIDATES.keys()
    ):
        raise RuntimeError("R667C candidate scope changed")
    return {
        **analysis,
        "design": scientific_design(),
        "source": evidence,
        "source_bindings": _source_bindings(),
        "preregistration_sha256": binding["preregistration_sha256"],
        "standard_validation": standard_validation_receipt(),
        "new_formal_runs": 0,
        "portfolio_backtests": 0,
        "output_policy": output_policy(),
        "known_limits": known_limits(),
    }


def _markdown(metrics: dict[str, Any]) -> str:
    disposition = metrics["disposition"]
    lines = [
        "# R667C 中期财务候选 K7 增量统计预检",
        "",
        f"- 结论：`{disposition['status']}`；只读历史横截面统计，不是组合收益或生产证据。",
        "- 因子与方向固定自 R661A train；二者均是已有轴的期限×K7 控制复验，不是新发现。",
        "- 数据截止 2026-11-05；新增正式回测和组合回测均为 0；无订单、纸面目标、active 或定时任务。",
        "",
        "| 因子 | 方向 | h | 窗口 | partial IC | NW t | 有效日 | 覆盖率 |",
        "| --- | --- | ---: | --- | ---: | ---: | ---: | ---: |",
    ]
    for factor_id, factor in metrics["factors"].items():
        for horizon, horizon_result in factor["horizons"].items():
            for window, row in horizon_result["partial_ic"]["windows"].items():
                if row is None:
                    continue
                lines.append(
                    f"| {factor_id} | {factor['direction']} | {horizon} | {window} | {row['directional_mean']:.6f} | {row['nw_t_directional']} | {row['n_dates']} | {factor['coverage'][window]['factor_coverage']} |"
                )
    lines.extend(
        [
            "",
            "## 处置与限制",
            "",
            f"- train-only watch candidate：`{disposition['watch_candidate']}`；若为空则本轮不授权组合实验。",
            "- 20/60 日双正及 NW t>=1.0 只是预检；p 值、年度符号及 validation/recent/full 仅披露，不能回选。",
            "- R393/R429 的管理费用率相反证据、P8/R412/R422 的营收增长旧结果及 R547/R548 均保留。",
            "- 固定当前成分存在幸存者偏差；重叠 close-to-close 标签不代表 t+1 可交易组合收益。",
            "- 所有历史源哈希、当前输入漂移与 helper 字节见 JSON 与预注册。",
            "",
        ]
    )
    return "\n".join(lines)


def _record_attempt(stage: str, error: Exception) -> None:
    if not PREREG_PATH.exists() or RESULT_PATH.exists() or ATTEMPT_PATH.exists():
        return
    payload = {
        "research_id": RESEARCH_ID,
        "status": "attempt_1_failed_before_result_publication",
        "attempted_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "attempted_preregistration": RESEARCH_PREREGISTRATION,
        "attempted_preregistration_sha256": sha256(PREREG_PATH),
        "attempted_runner_sha256": sha256(Path(__file__).resolve()),
        "stage": stage,
        "error_type": type(error).__name__,
        "error": str(error)[:4000],
        "impact": {
            "result_published": False,
            "statistics_computed": stage == "statistics_or_result_validation",
            "new_formal_runs": 0,
            "portfolio_backtests": 0,
            "active_version": None,
        },
    }
    _write_immutable(
        ATTEMPT_PATH,
        (
            json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        ).encode(),
    )


def run_and_publish() -> dict[str, Any]:
    metrics = _metrics()
    binding = _verify_preregistration()
    result = ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": RESEARCH_ID,
            "research_type": RESEARCH_TYPE,
            "runner": RUNNER,
            "runner_sha256": binding["preregistration"].runner_sha256,
            "preregistration_sha256": binding["preregistration_sha256"],
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "conclusion": "watch_only"
            if metrics["disposition"]["watch_candidate"] is not None
            else "rejected",
            "gate_results": {
                "train_eligible_ids": [
                row["factor_id"]
                for row in metrics["disposition"]["evaluations"]
                if row["train_eligible"]
            ],
                "watch_candidate": metrics["disposition"]["watch_candidate"],
                "selection_scope": "train_only",
                "validation_recent_full_used_for_selection": False,
                "new_formal_runs": 0,
                "portfolio_backtests": 0,
                "followup_preregistration_required": True,
                "formal_evidence": None,
                "active_version": None,
            },
            "metrics": metrics,
            "source_result_hashes": sorted(
                value["sha256"] for value in _source_bindings().values()
            ),
            "formal_evidence": None,
            "known_limits": known_limits(),
            "negative_knowledge": [
                f"{row['factor_id']}: train_eligible={row['train_eligible']}; reasons={row['train_eligibility_reasons']}; retained for disclosed direct/reverse/residual/state research without deletion"
                for row in metrics["disposition"]["evaluations"]
            ],
            "output_policy": output_policy(),
        }
    )
    markdown = _markdown(metrics)
    last_error: Exception | None = None
    for attempt in range(1, 11):
        try:
            published = publish_research_artifacts(
                ROOT / "data",
                preregistration_path=PREREG_PATH,
                result=result,
                markdown=markdown,
                operation="r667c_financial_increment_recovery_published",
            )
            return {
                "result": published.result_path.relative_to(ROOT).as_posix(),
                "result_sha256": published.result_sha256,
                "markdown_sha256": published.markdown_sha256,
                "ledger_record_id": published.ledger_record_id,
                "conclusion": result.conclusion,
                "output_policy": output_policy(),
            }
        except FileLockUnavailableError as exc:
            last_error = exc
            if attempt == 10:
                raise
            time.sleep(random.uniform(5.0, 30.0))
    raise RuntimeError(f"R667C publication failed: {last_error}")


def preflight() -> dict[str, Any]:
    binding = _verify_preregistration()
    panel, evidence = _build_panel()
    return {
        "preregistration_sha256": binding["preregistration_sha256"],
        "panel": evidence,
        "rows": panel.height,
        "dates": panel["date"].n_unique(),
        "statistics_computed": False,
        "result_published": False,
        "output_policy": output_policy(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--design-check", action="store_true")
    modes.add_argument("--freeze-preregistration", action="store_true")
    modes.add_argument("--preflight", action="store_true")
    modes.add_argument("--run-and-publish", action="store_true")
    args = parser.parse_args()
    try:
        if args.design_check:
            payload = _preregistration_payload()
            print(
                json.dumps(
                    {
                        "research_id": RESEARCH_ID,
                        "design": scientific_design(),
                        "input_hash_count": len(payload["input_hashes"]),
                        "output_policy": output_policy(),
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
        elif args.freeze_preregistration:
            path = freeze_preregistration()
            print(
                json.dumps(
                    {
                        "preregistration": path.relative_to(ROOT).as_posix(),
                        "preregistration_sha256": verify_sidecar(path),
                    },
                    indent=2,
                )
            )
        elif args.preflight:
            print(json.dumps(preflight(), ensure_ascii=False, indent=2, default=str))
        else:
            print(json.dumps(run_and_publish(), ensure_ascii=False, indent=2))
    except Exception as exc:
        if args.freeze_preregistration or args.design_check:
            raise
        _record_attempt(
            "preflight" if args.preflight else "statistics_or_result_validation", exc
        )
        raise
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
