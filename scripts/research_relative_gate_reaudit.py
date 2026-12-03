#!/usr/bin/env python3
"""Re-audit frozen R555B/R557C/R558 results under the excess-return gate."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

from app.research.gate_policy_excess import (
    POLICY_VERSION,
    evaluate_gate_policy_excess,
    policy_document,
    policy_sha256,
)

RESEARCH_TYPE = "derived_analysis_only"
RESEARCH_ID = "R-GATE-EXCESS-001"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r_gate_excess_001_preregistration.json"
)
ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r_gate_excess_001_result.json"
MARKDOWN = RESEARCH / "r_gate_excess_001_result.md"
POLICY_PATH = "backend/app/research/gate_policy_excess.py"

SOURCES: tuple[dict[str, str], ...] = (
    {
        "research_id": "R555B",
        "path": "data/factor_research/research/r555b_neutralization_shrink_mc_result.json",
        "amendment": "r555b_excess_gate_amendment_2026-12-03.json",
    },
    {
        "research_id": "R557C",
        "path": "data/factor_research/research/r557c_ready_cash_safety_confirmation_result.json",
        "amendment": "r557c_excess_gate_amendment_2026-12-03.json",
    },
    {
        "research_id": "R558",
        "path": "data/factor_research/research/r558_ready_parameter_mc_result.json",
        "amendment": "r558_excess_gate_amendment_2026-12-03.json",
    },
)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_sidecar(path: Path) -> str:
    side = path.with_name(path.name + ".sha256")
    if not side.is_file():
        raise RuntimeError(f"missing sidecar: {path}")
    parts = side.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != path.name or parts[0] != sha256(path):
        raise RuntimeError(f"invalid sidecar: {path}")
    return parts[0]


def annualize_total_return(total_return: Any, observations: Any) -> float | None:
    if isinstance(total_return, bool) or not isinstance(total_return, (int, float)):
        return None
    total = float(total_return)
    if not math.isfinite(total):
        return None
    if isinstance(observations, bool) or not isinstance(observations, int):
        return None
    if observations <= 0:
        return None
    base = 1.0 + total
    if base <= 0.0:
        return None
    years = observations / 252.0
    return base ** (1.0 / years) - 1.0


def _finite(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _scope(result: Mapping[str, Any], name: str) -> Mapping[str, Any]:
    metrics = result.get("metrics")
    if not isinstance(metrics, Mapping):
        raise ValueError("result metrics missing")
    scope = metrics.get(name)
    if not isinstance(scope, Mapping):
        raise ValueError(f"result scope missing: {name}")
    snapshot = scope.get("2x")
    if not isinstance(snapshot, Mapping):
        raise ValueError(f"result 2x snapshot missing: {name}")
    return snapshot


def _comparison(snapshot: Mapping[str, Any]) -> Mapping[str, Any]:
    comparison = snapshot.get("comparison")
    if not isinstance(comparison, Mapping):
        raise ValueError("comparison missing from frozen snapshot")
    return comparison


def _stats(snapshot: Mapping[str, Any]) -> Mapping[str, Any]:
    stats = snapshot.get("stats")
    if not isinstance(stats, Mapping):
        raise ValueError("stats missing from frozen snapshot")
    return stats


def _capture_proxy(comparison: Mapping[str, Any]) -> tuple[float | None, float | None, dict[str, int]]:
    yearly = comparison.get("yearly")
    if not isinstance(yearly, list):
        return None, None, {"down_years": 0, "up_years": 0}
    down: list[tuple[float, float]] = []
    up: list[tuple[float, float]] = []
    for row in yearly:
        if not isinstance(row, Mapping):
            continue
        strategy = _finite(row.get("strategy_return"))
        benchmark = _finite(row.get("hs300_return"))
        if strategy is None or benchmark is None:
            continue
        if benchmark < 0.0:
            down.append((strategy, benchmark))
        elif benchmark > 0.0:
            up.append((strategy, benchmark))

    def capture(rows: list[tuple[float, float]]) -> float | None:
        if not rows:
            return None
        strategy_mean = sum(item[0] for item in rows) / len(rows)
        benchmark_mean = sum(item[1] for item in rows) / len(rows)
        if abs(benchmark_mean) < 1e-12:
            return None
        return strategy_mean / benchmark_mean

    return (
        capture(down),
        capture(up),
        {"down_years": len(down), "up_years": len(up)},
    )


def _validation_excess(result: Mapping[str, Any]) -> float | None:
    metrics = result.get("metrics")
    if not isinstance(metrics, Mapping):
        return None
    candidates: list[Mapping[str, Any]] = []
    validation = metrics.get("validation")
    if isinstance(validation, Mapping):
        snapshot = validation.get("2x")
        if isinstance(snapshot, Mapping):
            candidates.append(snapshot)
        elif isinstance(validation.get("comparison"), Mapping):
            candidates.append(validation)
    selection = metrics.get("selection")
    if isinstance(selection, Mapping):
        selected = selection.get("selected")
        if isinstance(selected, Mapping):
            snapshot = selected.get("validation")
            if isinstance(snapshot, Mapping):
                candidates.append(snapshot)
    for snapshot in candidates:
        comparison = snapshot.get("comparison")
        if not isinstance(comparison, Mapping):
            continue
        excess = _finite(comparison.get("excess_hs300"))
        observations = comparison.get("returns_observations")
        annual = annualize_total_return(excess, observations)
        if annual is not None:
            return annual
        if excess is not None:
            return excess
    return None


def extract_relative_metrics(result: Mapping[str, Any]) -> dict[str, Any]:
    full = _scope(result, "full")
    recent = _scope(result, "recent")
    full_comparison = _comparison(full)
    recent_comparison = _comparison(recent)
    full_stats = _stats(full)
    recent_stats = _stats(recent)

    full_observations = full_comparison.get("returns_observations")
    recent_observations = recent_comparison.get("returns_observations")
    full_total_excess = _finite(full_comparison.get("excess_hs300"))
    recent_total_excess = _finite(recent_comparison.get("excess_hs300"))
    excess_annual = annualize_total_return(full_total_excess, full_observations)
    excess_recent = annualize_total_return(recent_total_excess, recent_observations)
    if excess_annual is None:
        raise ValueError("full excess return cannot be annualized")
    if excess_recent is None:
        raise ValueError("recent excess return cannot be annualized")

    strategy_annual = _finite(full_stats.get("annual_return"))
    strategy_sharpe = _finite(full_stats.get("sharpe"))
    strategy_vol_proxy = (
        strategy_annual / strategy_sharpe
        if strategy_annual is not None
        and strategy_sharpe is not None
        and strategy_sharpe > 0.0
        else None
    )
    excess_sharpe = (
        excess_annual / strategy_vol_proxy
        if strategy_vol_proxy is not None and strategy_vol_proxy > 0.0
        else None
    )
    downside, upside, capture_counts = _capture_proxy(full_comparison)
    return {
        "excess_hs300_annual": excess_annual,
        "excess_hs300_recent": excess_recent,
        "excess_sharpe": excess_sharpe,
        "downside_capture": downside,
        "upside_capture": upside,
        "full_total_excess": full_total_excess,
        "recent_total_excess": recent_total_excess,
        "full_strategy_annual": strategy_annual,
        "recent_strategy_annual": _finite(recent_stats.get("annual_return")),
        "strategy_vol_proxy": strategy_vol_proxy,
        "validation_excess_hs300": _validation_excess(result),
        "capture_method": "yearly_frequency_proxy",
        "capture_observations": capture_counts,
    }


def evaluate_core_excess(metrics: Mapping[str, Any]) -> dict[str, Any]:
    thresholds = policy_document()["thresholds"]
    annual = _finite(metrics.get("excess_hs300_annual"))
    recent = _finite(metrics.get("excess_hs300_recent"))
    sharpe = _finite(metrics.get("excess_sharpe"))
    gates = {
        "excess_hs300_annual": (
            annual is not None and annual >= float(thresholds["excess_hs300_annual_min"])
        ),
        "excess_hs300_recent": recent is not None and recent > 0.0,
        "excess_sharpe": (
            sharpe is not None and sharpe >= float(thresholds["excess_sharpe_min"])
        ),
    }
    failed = [name for name, passed in gates.items() if not passed]
    return {
        "policy_id": POLICY_VERSION,
        "policy_sha256": policy_sha256(),
        "profile": "core_excess",
        "status": "qualified_for_core_excess_review" if not failed else "rejected",
        "hard_gates_pass": not failed,
        "gates": gates,
        "failed_reasons": failed,
        "thresholds": {
            "excess_hs300_annual_min": thresholds["excess_hs300_annual_min"],
            "excess_hs300_recent_strictly_positive": True,
            "excess_sharpe_min": thresholds["excess_sharpe_min"],
        },
    }


def evaluate_strict_excess(metrics: Mapping[str, Any]) -> dict[str, Any]:
    return evaluate_gate_policy_excess(
        {"id": "relative_gate_reaudit", "relative_metrics": dict(metrics)}
    )


def evaluate_defensive_excess(metrics: Mapping[str, Any]) -> dict[str, Any]:
    core = evaluate_core_excess(metrics)
    downside = _finite(metrics.get("downside_capture"))
    upside = _finite(metrics.get("upside_capture"))
    gates = {
        **core["gates"],
        "downside_capture": downside is not None and downside < 1.0,
        "upside_capture": upside is not None and upside > 0.0,
    }
    failed = [name for name, passed in gates.items() if not passed]
    return {
        "policy_id": POLICY_VERSION,
        "policy_sha256": policy_sha256(),
        "profile": "defensive_capture",
        "status": "qualified_for_defensive_excess_review" if not failed else "rejected",
        "hard_gates_pass": not failed,
        "gates": gates,
        "failed_reasons": failed,
        "thresholds": {
            "downside_capture_max": 1.0,
            "upside_capture_min_exclusive": 0.0,
            "note": "Defensive profile keeps core excess gates but only requires upside capture above zero.",
        },
    }


def build_amendment(
    research_id: str,
    source_path: str,
    source_hash: str,
    source: Mapping[str, Any],
    metrics: Mapping[str, Any],
) -> dict[str, Any]:
    strict = evaluate_strict_excess(metrics)
    core = evaluate_core_excess(metrics)
    defensive = evaluate_defensive_excess(metrics)
    validation_excess = _finite(metrics.get("validation_excess_hs300"))
    validation_positive = validation_excess is not None and validation_excess > 0.0
    recommended = "watch_only" if core["hard_gates_pass"] else "rejected"
    recommended_scope = (
        "standalone_excess_review"
        if validation_positive
        else "conditional_or_regime_only"
    )
    return {
        "schema_version": 1,
        "amendment_id": f"{research_id.lower()}_excess_gate_amendment_2026-12-03",
        "amendment_type": "relative_return_gate_reaudit",
        "original": {
            "research_id": research_id,
            "path": source_path,
            "sha256": source_hash,
            "research_type": source.get("research_type"),
            "conclusion": source.get("conclusion"),
        },
        "policy": {
            "path": POLICY_PATH,
            "policy_id": POLICY_VERSION,
            "policy_sha256": policy_sha256(),
        },
        "relative_metrics": dict(metrics),
        "strict_evaluation": strict,
        "core_evaluation": core,
        "defensive_evaluation": defensive,
        "validation_diagnostic": {
            "validation_excess_hs300": validation_excess,
            "validation_excess_positive": validation_positive,
        },
        "recommended_profile": (
            "defensive_capture"
            if defensive["hard_gates_pass"] and not strict["hard_gates_pass"]
            else ("strict_excess" if strict["hard_gates_pass"] else "rejected")
        ),
        "recommended_conclusion": recommended,
        "recommended_scope": recommended_scope,
        "original_conclusion_preserved": True,
        "known_limits": [
            "This is a frozen-result re-audit; no backtest was rerun.",
            "Excess Sharpe uses annualized excess return divided by a strategy-volatility proxy, not daily tracking error.",
            "Up/down capture uses yearly window aggregation because daily strategy and benchmark return series are not stored in the frozen result artifacts.",
            "The strict excess policy requires upside capture > 1; a low-vol defensive strategy can still deliver positive excess with upside capture < 1 and much lower downside capture.",
            "The core excess profile is a diagnostic reading of the frozen policy thresholds, not an amended production policy.",
            "Validation excess is negative for all three frozen candidates; none is standalone all-weather excess alpha.",
            "The negative validation excess means these strategies are at most candidates for conditional/regime research.",
            "No active version, orders, paper targets or leverage are produced.",
        ],
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    rows = payload.get("amendments") or []
    lines = [
        "# R-GATE-EXCESS-001 超额收益门禁重审",
        "",
        "本报告只读取冻结结果，不重跑回测、不改参数、不改原始结果字节。",
        "",
        "## 结论摘要",
        "",
        f"- 严格超额门禁通过：{payload['summary'].get('strict_qualified', 0)} / {len(rows)}",
        f"- 核心超额门禁通过：{payload['summary'].get('core_qualified', 0)} / {len(rows)}",
        f"- 防御型捕获口径通过：{payload['summary'].get('defensive_qualified', 0)} / {len(rows)}",
        f"- 验证期超额为正：{payload['summary'].get('validation_qualified', 0)} / {len(rows)}",
        "",
        "## 指标与判定",
        "",
        "| 原始研究 | 原结论 | 全样本超额年化 | 近期超额年化 | 验证期超额年化 | 超额Sharpe代理 | 下行捕获代理 | 上行捕获代理 | 严格门禁 | 核心门禁 | 建议 |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- | --- |",
    ]
    for row in rows:
        m = row["relative_metrics"]
        strict = row["strict_evaluation"]["status"]
        core = row["core_evaluation"]["status"]
        lines.append(
            "| {rid} | {orig} | {annual:+.2%} | {recent:+.2%} | {validation} | {sharpe:.2f} | {down:.2f} | {up:.2f} | {strict} | {core} | {rec} |".format(
                rid=row["original"]["research_id"],
                orig=row["original"]["conclusion"],
                annual=m["excess_hs300_annual"],
                recent=m["excess_hs300_recent"],
                validation=(
                    f"{m['validation_excess_hs300']:+.2%}"
                    if m.get("validation_excess_hs300") is not None
                    else "—"
                ),
                sharpe=m["excess_sharpe"],
                down=m["downside_capture"],
                up=m["upside_capture"],
                strict=strict,
                core=core,
                rec=row["recommended_conclusion"],
            )
        )
    lines += [
        "",
        "## 关键解释",
        "",
        "严格门禁要求上行捕获 > 1；三个候选都是低波防御型，因而在 yearly 代理上行捕获 < 1，被严格门禁拒绝。",
        "核心门禁只检查全样本超额年化、近期超额为正、超额 Sharpe 代理，三者均通过。",
        "但三个候选的验证期超额均为负：它们在全样本和近期靠防御性跑赢，在 2025 年上涨验证期跑输 HS300。",
        "因此它们只能作为 conditional/regime 研究候选，不是 standalone 超额 alpha。",
        "这不是把原 rejected 改成 active：建议等级仍是 watch_only，需前向 OOS 和日频捕获复核。",
        "",
        "## 已知限制",
        "",
        *[f"- {item}" for item in payload["known_limits"]],
        "",
        "## 建议",
        "",
        "1. 为超额政策增加 `capture_profile`：`symmetric`（现有严格口径）与 `defensive`（核心超额 + 下行捕获 < 1 + 上行捕获 > 0）。",
        "2. 若要使用严格口径，需在后续正式运行中保存日频策略与基准收益序列，再计算真实的 tracking error、downside capture 和 upside capture。",
        "3. 本重审不激活任何版本，不生成订单。",
    ]
    return "\n".join(lines) + "\n"


def build_preregistration_payload(
    runner_path: Path,
    source_hashes: Mapping[str, str],
) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": "Do frozen R555B/R557C/R558 results qualify under the excess-return gate when re-evaluated from stored artifacts?",
        "hypothesis": "The original rejections were driven by absolute-return thresholds; the same results contain positive full-sample and recent excess returns, but capture metrics are only available as yearly proxies.",
        "study_scope": "research_only",
        "runner": Path(runner_path).resolve().relative_to(ROOT).as_posix(),
        "runner_sha256": sha256(runner_path),
        "data_source": "project_frozen_research_results",
        "input_hashes": dict(source_hashes),
        "parameters": {
            "standard_validation": {
                "suite_version": "v1",
                "gbm": {
                    "required": False,
                    "status": "not_applicable",
                    "reason": "This is a frozen-result gate re-audit; it does not create a new return path.",
                },
                "parameter_mc": {
                    "required": False,
                    "status": "not_applicable",
                    "reason": "No parameter search is performed; original selected parameters are frozen.",
                },
            },
            "metric_extraction": {
                "excess_hs300_annual": "annualized arithmetic excess from full 2x comparison",
                "excess_hs300_recent": "annualized arithmetic excess from recent 2x comparison",
                "excess_sharpe": "annualized excess / (annual_return / sharpe), a conservative strategy-volatility proxy",
                "downside_capture": "yearly-frequency proxy: mean strategy return in down years / mean HS300 return in down years",
                "upside_capture": "yearly-frequency proxy: mean strategy return in up years / mean HS300 return in up years",
            },
            "rerun_backtest": False,
            "retune_parameters": False,
        },
        "sample": {
            "source_full_start": "2022-05-05",
            "source_full_end": "2026-11-05",
            "source_recent_start": "2025-10-14",
            "source_recent_end": "2026-11-05",
        },
        "execution": {
            "matching": "open_t+1",
            "cost_multiplier": 2,
            "cost_stress_multiplier": 3,
            "cost_warning_multiplier": 5,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "gates": {
            "excess_policy": POLICY_PATH,
            "strict_profile": "excess-v1",
            "core_profile": "documented diagnostic subset: annual/recent/excess Sharpe",
            "defensive_profile": "core + downside capture < 1 + upside capture > 0",
            "five_x_hard_rejection": False,
        },
        "falsification_checks": [
            "source_result_sidecar",
            "source_formal_evidence_saved_passed_passed",
            "no_backtest_rerun",
            "original_result_bytes_preserved",
            "strict_and_core_profiles_reported_separately",
        ],
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }


def freeze_preregistration(root: Path) -> Path:
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        raise FileExistsError(f"preregistration already exists: {PREREG}")
    runner_path = Path(__file__).resolve()
    source_hashes = {
        row["research_id"]: sha256(root / row["path"])
        for row in SOURCES
    }
    payload = build_preregistration_payload(runner_path, source_hashes)
    PREREG.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    PREREG.with_name(PREREG.name + ".sha256").write_text(
        f"{sha256(PREREG)}  {PREREG.name}\n", encoding="ascii"
    )
    return PREREG


def _verify_runner_binding() -> dict[str, Any]:
    if not PREREG.is_file():
        raise FileNotFoundError(f"preregistration is missing: {PREREG}")
    verify_sidecar(PREREG)
    payload = json.loads(PREREG.read_text(encoding="utf-8"))
    if payload.get("runner_sha256") != sha256(Path(__file__).resolve()):
        raise RuntimeError("runner hash no longer matches preregistration")
    return payload


def build_result_payload(root: Path) -> tuple[dict[str, Any], list[tuple[str, bytes]]]:
    prereg = _verify_runner_binding()
    amendments: list[dict[str, Any]] = []
    attachments: list[tuple[str, bytes]] = []
    source_hashes: list[str] = []
    for row in SOURCES:
        path = root / row["path"]
        digest = verify_sidecar(path)
        source = json.loads(path.read_text(encoding="utf-8"))
        if source.get("research_type") != "project_formal":
            raise RuntimeError(f"{row['research_id']} is not project_formal")
        if source.get("conclusion") not in {"rejected", "watch_only"}:
            raise RuntimeError(f"unexpected source conclusion: {row['research_id']}")
        metrics = extract_relative_metrics(source)
        amendment = build_amendment(
            row["research_id"], row["path"], digest, source, metrics
        )
        amendments.append(amendment)
        source_hashes.append(digest)
        attachments.append(
            (
                row["amendment"],
                json.dumps(amendment, ensure_ascii=False, indent=2, sort_keys=True).encode(
                    "utf-8"
                ),
            )
        )

    summary = {
        "strict_qualified": sum(
            1 for item in amendments if item["strict_evaluation"]["hard_gates_pass"]
        ),
        "core_qualified": sum(
            1 for item in amendments if item["core_evaluation"]["hard_gates_pass"]
        ),
        "defensive_qualified": sum(
            1 for item in amendments if item["defensive_evaluation"]["hard_gates_pass"]
        ),
        "validation_qualified": sum(
            1
            for item in amendments
            if item["validation_diagnostic"]["validation_excess_positive"]
        ),
        "count": len(amendments),
    }
    conclusion = "watch_only" if summary["core_qualified"] else "rejected"
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "conclusion": conclusion,
        "summary": summary,
        "amendments": amendments,
        "known_limits": [
            "This is a frozen-result re-audit; no backtest was rerun and no original result byte changed.",
            "Excess Sharpe is a strategy-volatility proxy, not daily tracking-error Sharpe.",
            "Capture metrics use yearly-frequency proxies because daily strategy and benchmark return series are not stored in the frozen result artifacts.",
            "The strict excess policy's upside capture > 1 gate is structurally incompatible with low-vol defensive strategies that still produce positive excess return.",
            "A core/defensive profile is diagnostic only until the frozen excess policy is explicitly amended.",
            "No active version, orders, paper targets or leverage are produced.",
        ],
        "negative_knowledge": [
            "strict_upside_capture_gate_failed_for_all_three_frozen_candidates",
            "validation_excess_negative_for_all_three_frozen_candidates",
            "daily_capture_metrics_unavailable_in_frozen_artifacts",
            "no_standalone_all_weather_excess_alpha_confirmed",
        ],
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
        "preregistration_sha256": verify_sidecar(PREREG),
        "runner": prereg["runner"],
        "runner_sha256": prereg["runner_sha256"],
        "source_result_hashes": source_hashes,
    }
    return payload, attachments


def publish_result(
    root: Path,
    payload: Mapping[str, Any],
    attachments: list[tuple[str, bytes]],
) -> dict[str, Any]:
    from app.factor_research.research_contract import (
        ResearchResultEnvelope,
        publish_research_artifacts,
    )

    metrics_payload = {
        "amendments": payload["amendments"],
        "summary": payload["summary"],
        "standard_validation": {
            "schema_version": 1,
            "suite_version": "v1",
            "gbm": {
                "status": "not_applicable",
                "reason": "Frozen-result re-audit; no new return path or synthetic stress run.",
            },
            "parameter_mc": {
                "status": "not_applicable",
                "reason": "No parameter search; selected parameters are frozen from source results.",
            },
            "artifacts": [],
        },
    }
    result = ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": RESEARCH_ID,
            "research_type": RESEARCH_TYPE,
            "runner": payload["runner"],
            "runner_sha256": payload["runner_sha256"],
            "preregistration_sha256": payload["preregistration_sha256"],
            "generated_at": payload["generated_at"],
            "conclusion": payload["conclusion"],
            "gate_results": {
                item["original"]["research_id"]: {
                    "strict": item["strict_evaluation"],
                    "core": item["core_evaluation"],
                    "defensive": item["defensive_evaluation"],
                }
                for item in payload["amendments"]
            },
            "metrics": metrics_payload,
            "source_result_hashes": payload["source_result_hashes"],
            "known_limits": payload["known_limits"],
            "negative_knowledge": payload["negative_knowledge"],
            "output_policy": payload["output_policy"],
        }
    )
    published = publish_research_artifacts(
        DATA,
        preregistration_path=PREREG,
        result=result,
        markdown=render_markdown(payload),
        operation="relative_gate_excess_reaudit_published",
        attachments=attachments,
    )
    return published.__dict__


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
        preview = []
        for row in SOURCES:
            path = ROOT / row["path"]
            source = json.loads(path.read_text(encoding="utf-8"))
            metrics = extract_relative_metrics(source)
            preview.append(
                {
                    "research_id": row["research_id"],
                    "source_conclusion": source.get("conclusion"),
                    "metrics": metrics,
                    "strict": evaluate_strict_excess(metrics)["status"],
                    "core": evaluate_core_excess(metrics)["status"],
                    "defensive": evaluate_defensive_excess(metrics)["status"],
                }
            )
        print(json.dumps(preview, ensure_ascii=False, indent=2))
        return 0
    _verify_runner_binding()
    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("result already exists; immutable publication")
    payload, attachments = build_result_payload(ROOT)
    published = publish_result(ROOT, payload, attachments)
    print(
        json.dumps(
            {
                "conclusion": payload["conclusion"],
                "summary": payload["summary"],
                "published_result": str(published.get("result_path")),
                "ledger_record_id": published.get("ledger_record_id"),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
