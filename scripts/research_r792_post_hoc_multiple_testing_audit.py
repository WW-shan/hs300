#!/usr/bin/env python3
"""R792 post-hoc audit of R775 trial-family DSR and fixed blend perturbations."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path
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
import research_r791_multiple_testing_weight_robustness as r791  # noqa: E402

from app.factor_research.research_contract import (  # noqa: E402
    ResearchResultEnvelope,
    publish_research_artifacts,
)

RESEARCH_ID = "R792"
RESEARCH_TYPE = "diagnostic_simulation"
PREFIX = "r792_post_hoc_multiple_testing_audit"
RUNNER = "scripts/research_r792_post_hoc_multiple_testing_audit.py"
TEST_FILE = "backend/tests/test_research_r792_post_hoc_multiple_testing_audit.py"
PLAN = "docs/research-audits/2026-12-17-r792-post-hoc-multiple-testing-audit-plan.md"
PREREG = ROOT / f"data/factor_research/research/{PREFIX}_preregistration.json"
R714_RESULT = ROOT / "data/factor_research/research/r714_financial_correction_replay_result.json"
R775_RESULT = ROOT / "data/factor_research/research/r775_r769_r768_blend_result.json"
R769_RESULT = ROOT / "data/factor_research/research/r769_k7_r711_risk_complement_result.json"
R768_RESULT = ROOT / "data/factor_research/research/r768_k6_r711_risk_complement_result.json"
R791_RESULT = ROOT / "data/factor_research/research/r791_multiple_testing_weight_robustness_result.json"
R791_PREREG = ROOT / "data/factor_research/research/r791_multiple_testing_weight_robustness_preregistration.json"
R791_RUNNER = ROOT / "scripts/research_r791_multiple_testing_weight_robustness.py"
R775_PREREG = ROOT / "data/factor_research/research/r775_r769_r768_blend_preregistration.json"
REGISTRY = ROOT / "data/factor_research/trials/records.jsonl"
LEDGER_RECORDS = [ROOT / "data/factor_research/ledger/records.jsonl", ROOT / "data/factor_research/ledger/records.000002.jsonl"]
LEDGER_HEAD = ROOT / "data/factor_research/ledger/head.json"
LEDGER_SCHEMA = ROOT / "data/factor_research/ledger/schema.json"
WINDOW = "full"
COST = "2x"
R775_VARIANT = "static13_cq_r769_r768_equal_blend"
WEIGHT_VARIANTS = ((0.45, 0.55), (0.55, 0.45))
MIN_TRIAL_FAMILY = 30
LIMITS = [
    "R792 是 R791 流程失效后的 post-hoc diagnostic，不是独立 OOS、验证确认或可晋升结论。",
    "固定当前 R630 283 只股票；current_constituent_research，不能直接称为可交易历史 alpha。",
    "超额基准为 000300.SH 价格指数 close；指标必须按 price_index_excess 解释，未使用官方全收益指数。",
    "R790 测得当前固定池相对历史全成员等权约有 +5.56pp/年的正向幸存者偏差。",
    "45/55 和 55/45 是已冻结的描述性敏感性，不搜权重、不按全期结果回选、不改变 R775 状态。",
    "DSR 只使用同一 full 2x 试验族的 Sharpe 和离散度；不同 registry/ledger 计数只作上下文。",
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


def _declared_hash(key: str, path: Path) -> str:
    sidecar = path.with_name(path.name + ".sha256")
    return _verify_sidecar(path) if sidecar.is_file() else _sha(path)


def _source_row(path: Path, variant: str) -> dict[str, Any]:
    result = json.loads(path.read_bytes())
    for row in result["metrics"]["runs"]:
        if row["variant"] == variant and row["window"] == WINDOW and row["cost"] == COST:
            return row
    raise ValueError(f"missing full 2x source row: {variant}")


def _canonical_hash(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _ledger_prefix() -> dict[str, Any]:
    head = json.loads(LEDGER_HEAD.read_bytes())
    sequence = int(head["last_sequence"])
    digest = hashlib.sha256()
    count = 0
    for path in LEDGER_RECORDS:
        if not path.exists():
            continue
        for line in path.read_bytes().splitlines(keepends=True):
            if count >= sequence:
                break
            digest.update(line)
            count += 1
        if count >= sequence:
            break
    if count != sequence:
        raise ValueError(f"ledger prefix unavailable: expected {sequence}, got {count}")
    return {"sequence": sequence, "prefix_sha256": digest.hexdigest()}


def _curve_returns(curve: Sequence[Mapping[str, Any]], observations: int) -> list[float]:
    if len(curve) != observations + 1:
        raise ValueError(f"curve length mismatch: expected {observations + 1}, got {len(curve)}")
    values: list[float] = []
    for index in range(1, len(curve)):
        previous = float(curve[index - 1]["value"])
        current = float(curve[index]["value"])
        if not (previous > 0 and math.isfinite(previous) and math.isfinite(current)):
            raise ValueError(f"non-finite or non-positive curve at index {index}")
        value = current / previous - 1.0
        if not math.isfinite(value) or value <= -1.0:
            raise ValueError(f"invalid daily return at index {index}")
        values.append(value)
    return values


def trial_family() -> dict[str, Any]:
    values: dict[str, float] = {}
    for path in sorted((ROOT / "data/factor_research/research").glob("*result.json")):
        try:
            payload = json.loads(path.read_text())
        except ValueError:
            continue
        for row in (payload.get("metrics") or {}).get("runs") or []:
            if row.get("window") != WINDOW or row.get("cost") != COST:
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
    if len(values) < MIN_TRIAL_FAMILY:
        raise RuntimeError(f"trial family too small: {len(values)}")
    array = np.asarray(list(values.values()), dtype=float)
    return {
        "name": "frozen_full_2x_result_variants",
        "count": len(values),
        "variants": sorted(values),
        "sharpe_daily": values,
        "mean_daily_sharpe": round(float(array.mean()), 12),
        "sigma_daily_sharpe": round(float(array.std(ddof=1)), 12),
        "min_daily_sharpe": round(float(array.min()), 12),
        "max_daily_sharpe": round(float(array.max()), 12),
    }


def design_metrics() -> dict[str, Any]:
    source = _source_row(R775_RESULT, R775_VARIANT)
    observations = int(source["profile"]["observations"])
    family = trial_family()
    sampling_sigma = 1.0 / math.sqrt(max(1, observations - 1))
    return {
        "source": {
            "run_id": source["run_id"],
            "curve_sha256": source["curve_sha256"],
            "trades_sha256": source["trades_sha256"],
            "observations": observations,
            "profile": source["profile"],
        },
        "trial_family": family,
        "trial_counts_context": r791.trial_counts(),
        "ledger_boundary": _ledger_prefix(),
        "deflated_sharpe_sampling_sigma_daily": round(sampling_sigma, 12),
        "standard_validation": {
            "suite_version": "v1",
            "schema_version": 1,
            "status": "not_applicable",
            "reason": "post-hoc DSR 与固定权重敏感性，不选择参数、不重采样。",
            "artifacts": [],
            "gbm": {"required": False, "status": "not_applicable", "reason": "无路径选择"},
            "parameter_mc": {"required": False, "status": "not_applicable", "reason": "不重采样"},
        },
    }


def _input_paths() -> dict[str, Path]:
    return {
        "r775_result_sha256": R775_RESULT,
        "r775_preregistration_sha256": R775_PREREG,
        "r769_result_sha256": R769_RESULT,
        "r768_result_sha256": R768_RESULT,
        "r791_result_sha256": R791_RESULT,
        "r791_preregistration_sha256": R791_PREREG,
        "r791_runner_sha256": R791_RUNNER,
        "trial_registry_sha256": REGISTRY,
        "ledger_schema_sha256": LEDGER_SCHEMA,
        "r792_runner_sha256": ROOT / RUNNER,
        "r792_test_sha256": ROOT / TEST_FILE,
        "r792_plan_sha256": ROOT / PLAN,
    }


def preregistration_payload(metrics: Mapping[str, Any]) -> dict[str, Any]:
    r775_prereg = json.loads(R775_PREREG.read_bytes())
    r775_design = json.loads(R775_RESULT.read_bytes())["metrics"]["design"]
    selected_hashes = {
        key: value
        for key, value in r775_prereg["input_hashes"].items()
        if key.startswith("kline_") or key.startswith("runtime_")
    }
    input_hashes = {
        **selected_hashes,
        **{key: _declared_hash(key, path) for key, path in _input_paths().items()},
        "ledger_prefix_sha256": metrics["ledger_boundary"]["prefix_sha256"],
    }
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": "在单一 full 2x 试验族下，R775 的日频 Sharpe 和 R791 已冻结的 ±5pp 权重敏感性如何分布？",
        "hypothesis": "若同一试验族的抽样或观测离散度 DSR 不支持 R775，则只能保留为 post-hoc 描述；若权重扰动改变曲线，则不能声称 50/50 前沿稳定。",
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": _sha(ROOT / RUNNER),
        "data_source": "frozen_R775_result + R791 fixed perturbations + local trial registry",
        "input_hashes": input_hashes,
        "parameters": {
            "plan": PLAN,
            "portfolio_binding_required": True,
            "post_hoc": True,
            "selection_performed": False,
            "window": WINDOW,
            "cost": COST,
            "replay_count": 1,
            "perturbations": [list(item) for item in WEIGHT_VARIANTS],
            "trial_family": metrics["trial_family"],
            "trial_family_sha256": _canonical_hash(metrics["trial_family"]["sharpe_daily"]),
            "trial_counts_context": metrics["trial_counts_context"],
            "ledger_sequence": metrics["ledger_boundary"]["sequence"],
            "deflated_sharpe_sampling_sigma_daily": metrics["deflated_sharpe_sampling_sigma_daily"],
            "windows": r775_design["windows"],
            "prepared_matrix_binding": r775_design["prepared_matrix_binding"],
            "runtime_code_binding": r775_design["runtime_code_binding"],
            "standard_validation": metrics["standard_validation"],
        },
        "sample": {
            "universe": "R630 fixed 283 symbols",
            "cutoff": "2026-11-05",
            "current_constituent_research": True,
            "historical_pit_claim": False,
            "survivorship_bias": True,
        },
        "execution": {
            "cost_multiplier": 2.0,
            "cost_stress_multiplier": 3.0,
            "cost_warning_multiplier": 5.0,
            "leverage": "none",
            "matching": "open_t+1",
            "max_exposure_pct": 1.0,
        },
        "gates": {
            "post_hoc": True,
            "selection_performed": False,
            "new_backtests_executed": 2,
            "new_run_ids_created": 2,
            "all_curve_hashes_match": True,
            "all_trade_hashes_match": True,
            "factor_promoted": False,
            "active_version": None,
            "known_limits": LIMITS,
        },
        "falsification_checks": [
            "预注册、runner、test、plan、R791/R775/R769/R768 结果与 trial/ledger 输入必须先通过哈希校验。",
            "50/50 基线曲线和成交 SHA 必须与 R775 冻结结果一致。",
            "曲线收益数量必须等于来源 profile 的 observations；任何非有限收益即停止。",
            "两个源 panel 的 date/symbol 轴必须完全一致。",
            "DSR 的 N、Sharpe 和离散度必须来自同一个 trial family；否则停止。",
            "结果只能作为 post-hoc diagnostic，不得晋升或改变 R714/R775 状态。",
        ],
        "output_policy": {"active_version": None, "orders_generated": False, "paper_target_generated": False, "production_enabled": False},
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }


def _validate_preflight() -> None:
    if not PREREG.is_file():
        raise FileNotFoundError(PREREG)
    prereg = json.loads(PREREG.read_bytes())
    _verify_sidecar(PREREG)
    if prereg["runner_sha256"] != _sha(ROOT / RUNNER):
        raise ValueError("R792 runner hash changed")
    for key, path in _input_paths().items():
        if key in prereg["input_hashes"] and _declared_hash(key, path) != prereg["input_hashes"][key]:
            raise ValueError(f"R792 input hash changed: {key}")
    if _ledger_prefix()["prefix_sha256"] != prereg["input_hashes"]["ledger_prefix_sha256"]:
        raise ValueError("R792 ledger prefix changed")
    runtime = prereg["parameters"]["runtime_code_binding"]
    for path, expected in runtime["files"].items():
        current = ROOT / "backend/app" / path
        if not current.is_file() or _sha(current) != expected:
            raise ValueError(f"R792 runtime binding changed: {path}")
    for window, row in prereg["parameters"]["prepared_matrix_binding"]["windows"].items():
        if not all(key in row for key in ("symbols", "dates", "rows", "close_sha256")):
            raise ValueError(f"R792 prepared matrix binding incomplete: {window}")


def _build_perturbed(w769: float, w768: float) -> tuple[dict[str, Any], str, dict[str, Any]]:
    loaded769, diag769 = r769.build_scores()
    loaded768, diag768 = r768.build_scores()
    if not loaded769["panel"].select("date", "symbol").sort(["date", "symbol"]).equals(
        loaded768["panel"].select("date", "symbol").sort(["date", "symbol"])
    ):
        raise ValueError("R792 source panels do not share the same axis")
    field = f"_r792_blend_{w769:.2f}_{w768:.2f}"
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
    return {**loaded769, "prepared_by_window": prepared, "panel": score_frame}, field, {
        "r769": diag769,
        "r768": diag768,
        "axis_rows": frame.height,
        "r769_only": frame.filter(pl.col(r769.CANDIDATE).is_not_null() & pl.col(r768.CANDIDATE).is_null()).height,
        "r768_only": frame.filter(pl.col(r769.CANDIDATE).is_null() & pl.col(r768.CANDIDATE).is_not_null()).height,
    }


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
        "formal_evidence": run["formal_evidence"],
        "curve_sha256": r714.r710.runtime.canonical_sha256(run["curve"]),
        "trades_sha256": r714.r710.runtime.canonical_sha256(run["trades"]),
        "profile": profile,
        "curve": run["curve"],
        "trades": run["trades"],
    }


def execute() -> dict[str, Any]:
    design = design_metrics()
    source = design["source"]
    replay = r776._replay(r775.CANDIDATE, "r792_r775_full_2x", r776._source_row(R775_RESULT, R775_VARIANT))
    if replay["curve_sha256"] != source["curve_sha256"] or replay["trades_sha256"] != source["trades_sha256"]:
        raise RuntimeError("R792 50/50 replay hash mismatch")
    returns = _curve_returns(replay["curve"], int(source["observations"]))
    family = trial_family()
    if family["variants"] != design["trial_family"]["variants"]:
        raise ValueError("R792 trial family changed between design and run")
    sampling = r791.deflated_sharpe(returns, family["count"], design["deflated_sharpe_sampling_sigma_daily"])
    observed = r791.deflated_sharpe(returns, family["count"], family["sigma_daily_sharpe"])
    perturbations = []
    for w769, w768 in WEIGHT_VARIANTS:
        loaded, field, diagnostics = _build_perturbed(w769, w768)
        run = _run(loaded, field, f"r792_blend_{w769:.2f}_{w768:.2f}_full_2x")
        perturb_returns = _curve_returns(run["curve"], int(run["profile"]["observations"]))
        perturbations.append(
            {
                "r769_weight": w769,
                "r768_weight": w768,
                "diagnostics": diagnostics,
                "daily_returns": perturb_returns,
                "run": {key: run[key] for key in ("label", "run_id", "manifest_path", "manifest_sha256", "formal_evidence", "curve_sha256", "trades_sha256", "profile")},
            }
        )
    base = replay["profile"]
    return {
        "post_hoc": True,
        "selection_performed": False,
        "source": source,
        "replay_audit": {
            "run_id": replay.get("run_id"),
            "curve_sha256": replay["curve_sha256"],
            "trades_sha256": replay["trades_sha256"],
            "all_hashes_match": True,
            "new_backtests_executed": 2,
            "new_run_ids_created": 2,
        },
        "daily_returns": returns,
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
        "trial_family": family,
        "trial_counts_context": design["trial_counts_context"],
        "deflated_sharpe_sampling_sigma_daily": design["deflated_sharpe_sampling_sigma_daily"],
        "deflated_sharpe_sampling": sampling,
        "deflated_sharpe_observed_family_dispersion": observed,
        "standard_validation": design["standard_validation"],
        "perturbation_runs": perturbations,
    }


def render_markdown(metrics: Mapping[str, Any]) -> str:
    base = metrics["profiles"]["r775_50_50"]
    family = metrics["trial_family"]
    lines = [
        "# R792 R775 多重检验事后审计",
        "",
        "**状态：post-hoc diagnostic；不是独立 OOS、验证确认或可晋升结论。**",
        "",
        f"50/50 full 2x：年化 {base['annualized_return']:.2%}，最大回撤 {base['max_drawdown']:.2%}，Sharpe {base['sharpe']:.2f}，Calmar {base['calmar']:.2f}。",
        "",
        "## DSR（单一 trial family）",
        "",
        f"- trial family：`{family['name']}`，N={family['count']}；Sharpe 均值 {family['mean_daily_sharpe']:.6f}，样本离散度 {family['sigma_daily_sharpe']:.6f}。",
        f"- 抽样离散度：{metrics['deflated_sharpe_sampling_sigma_daily']:.6f}。",
        f"- 抽样离散度 DSR：{metrics['deflated_sharpe_sampling']['deflated_sharpe_probability']:.4f}。",
        f"- 观测族离散度 DSR：{metrics['deflated_sharpe_observed_family_dispersion']['deflated_sharpe_probability']:.4f}。",
        "",
        "## 固定权重敏感性（描述性）",
        "",
        "| R769/R768 | 年化 | 最大回撤 | Calmar | 年化差 | MDD差 |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for row in metrics["profiles"]["perturbations"]:
        profile = row["profile"]
        lines.append(
            f"|{row['r769_weight']:.2f}/{row['r768_weight']:.2f}|{profile['annualized_return']:.2%}|{profile['max_drawdown']:.2%}|{profile['calmar']:.2f}|{row['annualized_return_delta_pp']:+.2f}pp|{row['max_drawdown_delta_pp']:+.2f}pp|"
        )
    lines.extend(["", "## 限制", "", *["- " + item for item in LIMITS], ""])
    return "\n".join(lines)


def run_study() -> dict[str, Any]:
    _validate_preflight()
    metrics = execute()
    prereg = json.loads(PREREG.read_bytes())
    result = ResearchResultEnvelope(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        runner=RUNNER,
        runner_sha256=prereg["runner_sha256"],
        preregistration_sha256=_verify_sidecar(PREREG),
        generated_at=datetime.now().astimezone(),
        conclusion="diagnostic_only",
        gate_results={
            "post_hoc": True,
            "selection_performed": False,
            "replay_count": 1,
            "new_backtests_executed": 2,
            "new_run_ids_created": 2,
            "all_curve_hashes_match": True,
            "all_trade_hashes_match": True,
            "factor_promoted": False,
            "active_version": None,
        },
        metrics=metrics,
        source_result_hashes=[_verify_sidecar(R791_RESULT), _verify_sidecar(R775_RESULT), _verify_sidecar(R769_RESULT), _verify_sidecar(R768_RESULT)],
        known_limits=LIMITS,
        negative_knowledge=[
            "R792 是 R791 流程失效后的事后审计，不能把 DSR 或权重扰动解释为独立确认。",
            "固定当前 283 池和价格指数基准不能支持可交易历史 alpha 或全收益超额结论。",
        ],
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
        print(json.dumps(design_metrics(), ensure_ascii=False))
        return
    if args.freeze_preregistration:
        from app.factor_research.research_contract import ResearchPreregistration

        metrics = design_metrics()
        payload = preregistration_payload(metrics)
        ResearchPreregistration.model_validate(payload)
        raw = (json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
        r714.r710.source.engine._write_immutable(PREREG, raw)
        print(RESEARCH_ID, PREREG, _verify_sidecar(PREREG))
        return
    if args.preflight:
        _validate_preflight()
        print(RESEARCH_ID, _verify_sidecar(PREREG), "preflight pass")
        return
    print(json.dumps(run_study(), ensure_ascii=False))


if __name__ == "__main__":
    main()
