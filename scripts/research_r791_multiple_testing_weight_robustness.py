#!/usr/bin/env python3
"""R791 audits R775 trial-count-aware Sharpe and +/-5pp blend weights."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path
from statistics import NormalDist
from typing import Any

import numpy as np
import polars as pl

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import research_r578_macro_gated_portfolio as r578  # noqa: E402
import research_r714_financial_correction_replay as r714  # noqa: E402
import research_r768_k6_r711_risk_complement as r768  # noqa: E402
import research_r769_k7_r711_risk_complement as r769  # noqa: E402
import research_r775_r769_r768_blend as r775  # noqa: E402
import research_r776_r775_yearly_robustness as r776  # noqa: E402

RESEARCH_ID = "R791"
RESEARCH_TYPE = "diagnostic_simulation"
PREFIX = "r791_multiple_testing_weight_robustness"
RUNNER = "scripts/research_r791_multiple_testing_weight_robustness.py"
TEST_FILE = "backend/tests/test_research_r791_multiple_testing_weight_robustness.py"
PLAN = "docs/research-audits/2026-12-17-r791-multiple-testing-weight-robustness-plan.md"
RESEARCH_PREREGISTRATION = f"data/factor_research/research/{PREFIX}_preregistration.json"
PREREG = ROOT / RESEARCH_PREREGISTRATION
R775_RESULT = ROOT / "data/factor_research/research/r775_r769_r768_blend_result.json"
R775_VARIANT = "static13_cq_r769_r768_equal_blend"
WINDOW = "full"
COST = "2x"
WEIGHT_VARIANTS = ((0.45, 0.55), (0.55, 0.45))
LIMITS = [
    "50/50 只做确定性重放；两个 ±5pp 扰动是新诊断，不是权重搜索，不参与选择。",
    "R775 的 validation 绝对超额仍为负；DSR 只解释同一历史路径的选择偏差，不是独立 OOS。",
    "试验次数来自本地 registry/结果 JSON/台账，不能证明穷尽了所有未记录试验。",
    "不联网、不采集、不做定时任务、不加杠杆、不做空、不激活组合、不生成订单。",
]


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _verify_sidecar(path: Path) -> str:
    expected = path.with_name(path.name + ".sha256").read_text(encoding="ascii").split()[0]
    actual = _sha(path)
    if expected != actual:
        raise ValueError(f"sidecar mismatch: {path}")
    return actual


def _curve_returns(curve: Sequence[Mapping[str, Any]]) -> list[float]:
    values: list[float] = []
    for index in range(1, len(curve)):
        previous = float(curve[index - 1]["value"])
        current = float(curve[index]["value"])
        if previous > 0 and math.isfinite(previous) and math.isfinite(current):
            values.append(current / previous - 1.0)
    return values


def _skew_kurtosis(values: Sequence[float]) -> tuple[float, float]:
    array = np.asarray(values, dtype=float)
    mean = float(array.mean())
    centered = array - mean
    m2 = float(np.mean(centered**2))
    m3 = float(np.mean(centered**3))
    m4 = float(np.mean(centered**4))
    if m2 <= 0:
        return 0.0, 3.0
    return m3 / (m2**1.5), m4 / (m2**2)


def deflated_sharpe(values: Sequence[float], trials: int, sr_sigma: float) -> dict[str, Any]:
    if len(values) < 2 or trials < 1:
        raise ValueError("DSR requires at least two returns and one trial")
    if not math.isfinite(sr_sigma) or sr_sigma <= 0:
        raise ValueError("DSR requires positive finite trial Sharpe dispersion")
    array = np.asarray(values, dtype=float)
    mean = float(array.mean())
    std = float(array.std(ddof=1))
    if std <= 0:
        raise ValueError("DSR requires positive volatility")
    sr = mean / std
    skew, kurt = _skew_kurtosis(values)
    normal = NormalDist()
    gamma = 0.5772156649015329
    expected_max = sr_sigma * (
        (1.0 - gamma) * normal.inv_cdf(1.0 - 1.0 / trials)
        + gamma * normal.inv_cdf(1.0 - 1.0 / (trials * math.e))
    )
    variance = 1.0 - skew * sr + (kurt - 1.0) / 4.0 * sr**2
    if variance <= 0:
        raise ValueError("DSR variance is non-positive")
    z = (sr - expected_max) * math.sqrt(len(values) - 1) / math.sqrt(variance)
    psr = NormalDist().cdf(sr * math.sqrt(len(values) - 1) / math.sqrt(variance))
    return {
        "trials": trials,
        "observations": len(values),
        "sharpe_daily": round(sr, 12),
        "sharpe_annualized": round(sr * math.sqrt(252.0), 10),
        "skew": round(skew, 10),
        "kurtosis": round(kurt, 10),
        "sr_sigma": round(sr_sigma, 12),
        "expected_max_sharpe": round(expected_max, 12),
        "psr_positive": round(psr, 10),
        "deflated_sharpe_probability": round(NormalDist().cdf(z), 10),
    }


def trial_sharpes() -> dict[str, Any]:
    values: dict[str, float] = {}
    for path in sorted((ROOT / "data/factor_research/research").glob("*result.json")):
        try:
            payload = json.loads(path.read_text())
        except ValueError:
            continue
        for row in (payload.get("metrics") or {}).get("runs") or []:
            if row.get("window") != "full" or row.get("cost") != "2x":
                continue
            profile = row.get("profile") or {}
            sharpe = profile.get("sharpe")
            variant = row.get("variant")
            if sharpe is None or not variant:
                continue
            variant = str(variant)
            if variant in {"static13_cq", "control"}:
                continue
            values[variant] = float(sharpe) / math.sqrt(252.0)
    array = np.asarray(list(values.values()), dtype=float)
    return {
        "count": len(values),
        "mean_daily": round(float(array.mean()), 12) if len(values) else None,
        "sigma_daily": round(float(array.std(ddof=1)), 12) if len(values) > 1 else None,
        "min_daily": round(float(array.min()), 12) if len(values) else None,
        "max_daily": round(float(array.max()), 12) if len(values) else None,
    }


def trial_counts() -> dict[str, Any]:
    variants: set[str] = set()
    factors: set[str] = set()
    for path in sorted((ROOT / "data/factor_research/research").glob("*result.json")):
        try:
            payload = json.loads(path.read_text())
        except ValueError:
            continue
        metrics = payload.get("metrics") or {}
        for point in (metrics.get("selection") or {}).get("points") or []:
            variant = point.get("variant") or point.get("parameter")
            factor = point.get("factor_id")
            if variant and variant != "static13_cq":
                variants.add(str(variant))
            if factor:
                factors.add(str(factor))
        for row in metrics.get("runs") or []:
            variant = row.get("variant")
            if variant and variant not in {"static13_cq", "control"}:
                variants.add(str(variant))
    registry = ROOT / "data/factor_research/trials/records.jsonl"
    registry_trials = sum(1 for line in registry.read_text().splitlines() if line.strip()) if registry.exists() else 0
    ledger_paths = [
        ROOT / "data/factor_research/ledger/records.jsonl",
        ROOT / "data/factor_research/ledger/records.000002.jsonl",
    ]
    ledger_records = sum(
        sum(1 for line in path.read_text().splitlines() if line.strip())
        for path in ledger_paths
        if path.exists()
    )
    sharpes = trial_sharpes()
    return {
        "distinct_factor_ids": len(factors),
        "distinct_candidate_variants": len(variants),
        "trial_registry_records": registry_trials,
        "research_ledger_records": ledger_records,
        "trial_sharpe_daily": sharpes,
        "dsr_trial_scenarios": sorted({max(1, len(factors)), max(1, registry_trials), max(1, len(variants)), max(1, ledger_records)}),
    }


def _replay_5050() -> dict[str, Any]:
    return r776._replay(
        r775.CANDIDATE,
        "r791_r775_full_2x",
        r776._source_row(R775_RESULT, R775_VARIANT),
    )


def _build_perturbed(w769: float, w768: float) -> tuple[dict[str, Any], str, dict[str, Any]]:
    loaded769, diag769 = r769.build_scores()
    loaded768, diag768 = r768.build_scores()
    field = f"_r791_blend_{w769:.2f}_{w768:.2f}"
    frame = loaded769["panel"].select("date", "symbol", r769.CONTROL, r769.CANDIDATE).join(
        loaded768["panel"].select("date", "symbol", r768.CANDIDATE),
        on=["date", "symbol"],
        how="inner",
        validate="1:1",
    ).with_columns(
        pl.when(pl.col(r769.CANDIDATE).is_not_null() & pl.col(r768.CANDIDATE).is_not_null())
        .then(w769 * pl.col(r769.CANDIDATE) + w768 * pl.col(r768.CANDIDATE))
        .when(pl.col(r769.CANDIDATE).is_not_null())
        .then(pl.col(r769.CANDIDATE))
        .when(pl.col(r768.CANDIDATE).is_not_null())
        .then(pl.col(r768.CANDIDATE))
        .otherwise(None)
        .alias(field)
    )
    score_frame = frame.select("date", "symbol", r769.CONTROL, field).sort(["date", "symbol"])
    prepared = {}
    for window, original in loaded769["prepared_by_window"].items():
        prepared[window] = loaded769["p5"]._extend_prepared_with_panel(original, score_frame, [field])
    loaded = {**loaded769, "prepared_by_window": prepared, "panel": score_frame}
    return loaded, field, {"r769": diag769, "r768": diag768}


def _run(loaded: Mapping[str, Any], score_field: str, label: str) -> dict[str, Any]:
    r578.MAX_POSITIONS, r578.INDUSTRY_CAP = 10, 3
    start, end = r714.r710.runtime.OUTER_WINDOWS[WINDOW]
    run = r578._run_window(
        loaded["runtime_fixed"],
        loaded["service"],
        loaded["prepared_by_window"][WINDOW],
        score_field=score_field,
        sizing="equal",
        start=start,
        end=end,
        cost_label=COST,
        label=label,
    )
    benchmark = r714.r710.runtime.base._r644()._r554()
    hs300 = benchmark._load_hs300_returns(loaded["service"])
    profile = r714.r708.aligned_profile({"curve": run["curve"], "trades": run["trades"]}, hs300)
    return {
        "label": label,
        "variant": score_field,
        "run_id": run["formal_evidence"]["run_id"],
        "manifest_path": run["formal_evidence"]["manifest_path"],
        "manifest_sha256": run["formal_evidence"]["manifest_sha256"],
        "curve_sha256": r714.r710.runtime.canonical_sha256(run["curve"]),
        "trades_sha256": r714.r710.runtime.canonical_sha256(run["trades"]),
        "profile": profile,
        "curve": run["curve"],
        "trades": run["trades"],
    }


def build() -> dict[str, Any]:
    source = r776._source_row(R775_RESULT, R775_VARIANT)
    replay = _replay_5050()
    if replay["curve_sha256"] != source["curve_sha256"] or replay["trades_sha256"] != source["trades_sha256"]:
        raise RuntimeError("R791 50/50 replay hash mismatch")
    returns = _curve_returns(replay["curve"])
    counts = trial_counts()
    sigma = counts["trial_sharpe_daily"]["sigma_daily"]
    if sigma is None or sigma <= 0:
        raise RuntimeError("R791 cannot estimate trial Sharpe dispersion")
    # Under an iid null the daily Sharpe estimator has approximately this
    # sampling dispersion. This replaces the old unit-scale (1.0) stress,
    # which mixed annualized and daily Sharpe units and deterministically
    # produced zero DSR for an otherwise meaningful daily Sharpe.
    sampling_sigma = 1.0 / math.sqrt(max(1, len(returns) - 1))
    dsr_sampling = {str(n): deflated_sharpe(returns, n, sampling_sigma) for n in counts["dsr_trial_scenarios"]}
    dsr_observed = {str(n): deflated_sharpe(returns, n, float(sigma)) for n in counts["dsr_trial_scenarios"]}
    perturbations = []
    for w769, w768 in WEIGHT_VARIANTS:
        loaded, field, diag = _build_perturbed(w769, w768)
        run = _run(loaded, field, f"r791_blend_{w769:.2f}_{w768:.2f}_full_2x")
        perturbations.append({
            "r769_weight": w769,
            "r768_weight": w768,
            "run": {k: run[k] for k in ("label", "run_id", "manifest_path", "manifest_sha256", "curve_sha256", "trades_sha256", "profile")},
            "diagnostics": diag,
        })
    base = replay["profile"]
    return {
        "replay_audit": {
            "variant": R775_VARIANT,
            "run_id": source["run_id"],
            "curve_sha256": replay["curve_sha256"],
            "trades_sha256": replay["trades_sha256"],
            "all_hashes_match": True,
            "new_backtests_executed": 2,
            "new_run_ids_created": 2,
        },
        "profiles": {
            "r775_50_50": base,
            "perturbations": [
                {
                    **row["run"],
                    "r769_weight": row["r769_weight"],
                    "r768_weight": row["r768_weight"],
                    "annualized_return_delta_pp": round((row["run"]["profile"]["annualized_return"] - base["annualized_return"]) * 100.0, 6),
                    "max_drawdown_delta_pp": round((row["run"]["profile"]["max_drawdown"] - base["max_drawdown"]) * 100.0, 6),
                    "calmar_delta": round(row["run"]["profile"]["calmar"] - base["calmar"], 6),
                }
                for row in perturbations
            ],
        },
        "trial_counts": counts,
        "deflated_sharpe_sampling": dsr_sampling,
        "deflated_sharpe_observed_dispersion": dsr_observed,
        "deflated_sharpe_sampling_sigma_daily": round(sampling_sigma, 12),
        "standard_validation": {
            "suite_version": "v1",
            "schema_version": 1,
            "status": "not_applicable",
            "reason": "固定权重扰动稳健性，无参数选择。",
            "artifacts": [],
            "gbm": {"required": False, "status": "not_applicable", "reason": "无路径选择"},
            "parameter_mc": {"required": False, "status": "not_applicable", "reason": "不重采样"},
        },
        "perturbation_runs": perturbations,
    }


def preregistration_payload(metrics: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": "R775 的 50/50 前沿在 trial-count-aware DSR 与 ±5pp 权重扰动下是否仍成立？",
        "hypothesis": "若 R775 的统计支持在试验次数惩罚后消失，或 45/55、55/45 扰动显著劣于 50/50，则不能把 50/50 当作稳健前沿；否则保留为稳健性披露。",
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": _sha(ROOT / RUNNER),
        "data_source": "frozen_R775_replay + two +/-5pp full-2x perturbations",
        "input_hashes": {
            "r775_result_sha256": _verify_sidecar(R775_RESULT),
            "r791_runner_sha256": _sha(ROOT / RUNNER),
            "r791_test_sha256": _sha(ROOT / TEST_FILE),
            "r791_plan_sha256": _sha(ROOT / PLAN),
        },
        "parameters": {
            "plan": PLAN,
            "window": WINDOW,
            "cost": COST,
            "replay_count": 1,
            "perturbations": [list(item) for item in WEIGHT_VARIANTS],
            "trial_counts": metrics["trial_counts"],
            "deflated_sharpe_sampling_sigma_daily": metrics["deflated_sharpe_sampling_sigma_daily"],
            "deflated_sharpe_method": "daily Sharpe; sampling dispersion = 1/sqrt(T-1), observed dispersion = finite trial Sharpe SD; no annualized sigma mixing",
            "standard_validation": metrics["standard_validation"],
        },
        "sample": {"universe": "R630 fixed 283 symbols", "cutoff": "2026-11-05"},
        "execution": {"cost_multiplier": 2.0, "cost_stress_multiplier": 3.0, "cost_warning_multiplier": 5.0, "leverage": "none", "matching": "open_t+1", "max_exposure_pct": 1.0},
        "gates": {"replay_count": 1, "new_backtests_executed": 2, "new_run_ids_created": 2, "all_curve_hashes_match": True, "all_trade_hashes_match": True, "factor_promoted": False, "active_version": None, "known_limits": LIMITS},
        "falsification_checks": ["50/50 曲线/成交 SHA 必须与 R775 冻结结果一致。", "两个扰动必须完成正式证据链；否则不发布。", "DSR 只解释历史路径的选择偏差，不是独立 OOS。"],
        "output_policy": {"active_version": None, "orders_generated": False, "paper_target_generated": False, "production_enabled": False},
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }


def render_markdown(metrics: dict[str, Any]) -> str:
    base = metrics["profiles"]["r775_50_50"]
    lines = [
        "# R791 R775 多重检验与权重扰动稳健性",
        "",
        f"50/50 full 2x：{base['annualized_return']:.2%} / {base['max_drawdown']:.2%} / Sharpe {base['sharpe']:.2f} / Calmar {base['calmar']:.2f}。",
        "",
        "## DSR / trial counts",
        "",
        "| 试验次数口径 | N | 抽样离散度 DSR | 观测离散度 DSR | PSR |",
        "|---|---:|---:|---:|---:|",
    ]
    for name, n in (
        ("distinct_factor_ids", metrics["trial_counts"]["distinct_factor_ids"]),
        ("trial_registry_records", metrics["trial_counts"]["trial_registry_records"]),
        ("distinct_candidate_variants", metrics["trial_counts"]["distinct_candidate_variants"]),
        ("research_ledger_records", metrics["trial_counts"]["research_ledger_records"]),
    ):
        unit = metrics["deflated_sharpe_sampling"][str(n)]
        observed = metrics["deflated_sharpe_observed_dispersion"][str(n)]
        lines.append(f"|{name}|{n}|{unit['deflated_sharpe_probability']:.4f}|{observed['deflated_sharpe_probability']:.4f}|{unit['psr_positive']:.4f}|")
    lines.extend(["", "## ±5pp 权重扰动", "", "| R769/R768 | 年化收益 | 最大回撤 | Calmar | 年化差 | MDD差 | Calmar差 |", "|---|---:|---:|---:|---:|---:|---:|"])
    for row in metrics["profiles"]["perturbations"]:
        profile = row["profile"]
        lines.append(
            f"|{row['r769_weight']:.2f}/{row['r768_weight']:.2f}|{profile['annualized_return']:.2%}|{profile['max_drawdown']:.2%}|{profile['calmar']:.2f}|{row['annualized_return_delta_pp']:+.2f}pp|{row['max_drawdown_delta_pp']:+.2f}pp|{row['calmar_delta']:+.2f}|"
        )
    lines.extend(["", "## 限制", "", *["- " + item for item in LIMITS], ""])
    return "\n".join(lines)


def run_study() -> dict[str, Any]:
    from app.factor_research.research_contract import (
        ResearchResultEnvelope,
        publish_research_artifacts,
    )
    metrics = build()
    prereg = json.loads(PREREG.read_bytes())
    if prereg["runner_sha256"] != _sha(ROOT / RUNNER):
        raise ValueError("R791 runner hash changed")
    result = ResearchResultEnvelope(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        runner=RUNNER,
        runner_sha256=prereg["runner_sha256"],
        preregistration_sha256=_verify_sidecar(PREREG),
        generated_at=datetime.now().astimezone(),
        conclusion="diagnostic_only",
        gate_results={"replay_count": 1, "new_backtests_executed": 2, "new_run_ids_created": 2, "all_curve_hashes_match": True, "all_trade_hashes_match": True, "factor_promoted": False, "active_version": None},
        metrics=metrics,
        source_result_hashes=[_verify_sidecar(R775_RESULT)],
        known_limits=LIMITS,
        negative_knowledge=["权重扰动和 DSR 只解释同一历史路径，不是独立 OOS。"],
        output_policy={"active_version": None, "orders_generated": False, "paper_target_generated": False, "production_enabled": False},
    )
    published = publish_research_artifacts(ROOT / "data", preregistration_path=PREREG, result=result, markdown=render_markdown(metrics), operation=PREFIX + "_published")
    return {"ledger_record_id": published.ledger_record_id, "result_sha256": published.result_sha256, "markdown_sha256": published.markdown_sha256}


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    for action in ("design-check", "freeze-preregistration", "preflight", "run"):
        group.add_argument("--" + action, action="store_true")
    args = parser.parse_args(argv)
    if args.design_check:
        print(json.dumps(build(), ensure_ascii=False))
        return
    if args.freeze_preregistration:
        from app.factor_research.research_contract import ResearchPreregistration
        metrics = build()
        payload = preregistration_payload(metrics)
        ResearchPreregistration.model_validate(payload)
        raw = (json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
        r714.r710.source.engine._write_immutable(PREREG, raw)
        print(RESEARCH_ID, PREREG, _verify_sidecar(PREREG))
        return
    if args.preflight:
        if json.loads(PREREG.read_bytes())["runner_sha256"] != _sha(ROOT / RUNNER):
            raise ValueError("R791 runner hash changed")
        print(RESEARCH_ID, _verify_sidecar(PREREG), "preflight pass")
        return
    print(json.dumps(run_study(), ensure_ascii=False))


if __name__ == "__main__":
    main()
