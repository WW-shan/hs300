#!/usr/bin/env python3
"""R776 discloses yearly and rolling robustness of the frozen R775 blend."""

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

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import research_r578_macro_gated_portfolio as r578  # noqa: E402
import research_r714_financial_correction_replay as r714  # noqa: E402
import research_r775_r769_r768_blend as r775  # noqa: E402

RESEARCH_ID = "R776"
RESEARCH_TYPE = "derived_analysis_only"
PREFIX = "r776_r775_yearly_robustness"
RUNNER = "scripts/research_r776_r775_yearly_robustness.py"
TEST_FILE = "backend/tests/test_research_r776_r775_yearly_robustness.py"
PLAN = "docs/research-audits/2026-12-17-r776-r775-yearly-robustness-plan.md"
RESEARCH_PREREGISTRATION = f"data/factor_research/research/{PREFIX}_preregistration.json"
PREREG = ROOT / RESEARCH_PREREGISTRATION
R714_RESULT = ROOT / "data/factor_research/research/r714_financial_correction_replay_result.json"
R775_RESULT = ROOT / "data/factor_research/research/r775_r769_r768_blend_result.json"
R714_VARIANT = "static13_cq"
R775_VARIANT = "static13_cq_r769_r768_equal_blend"
WINDOW = "full"
COST = "2x"
LIMITS = [
    "只确定性回放 R775/R714 的 full 2x 曲线与成交，不新增参数搜索或候选。",
    "逐年和滚动窗口是同一历史路径的披露，不是独立样本或验证期确认。",
    "HS300 按项目 aligned_profile 的同一收益日对齐；首个净值建立日排除。",
    "R775 的 validation 绝对超额仍为负，R776 不改变训练入选/验证未确认状态。",
]


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _verify_sidecar(path: Path) -> str:
    expected = path.with_name(path.name + ".sha256").read_text(encoding="ascii").split()[0]
    actual = _sha(path)
    if expected != actual:
        raise ValueError(f"sidecar mismatch: {path}")
    return actual


def _source_row(path: Path, variant: str) -> dict[str, Any]:
    result = json.loads(path.read_bytes())
    for row in result["metrics"]["runs"]:
        if row["variant"] == variant and row["window"] == WINDOW and row["cost"] == COST:
            return row
    raise ValueError(f"missing full 2x source row: {variant}")


def _curve_returns(curve: Sequence[Mapping[str, Any]]) -> dict[str, float]:
    output = {}
    for index in range(1, len(curve)):
        previous = float(curve[index - 1]["value"])
        current = float(curve[index]["value"])
        if previous > 0.0 and math.isfinite(previous) and math.isfinite(current):
            output[str(curve[index]["date"])[:10]] = current / previous - 1.0
    return output


def _compound(values: Sequence[float]) -> float:
    result = 1.0
    for value in values:
        result *= 1.0 + float(value)
    return result - 1.0


def _yearly(returns: Mapping[str, float], benchmark: Mapping[str, float]) -> list[dict[str, Any]]:
    years = sorted({day[:4] for day in returns})
    rows = []
    for year in years:
        strategy_values = [returns[day] for day in sorted(returns) if day[:4] == year]
        benchmark_values = [benchmark[day] for day in sorted(benchmark) if day[:4] == year]
        if not strategy_values or not benchmark_values:
            continue
        strategy_return = _compound(strategy_values)
        benchmark_return = _compound(benchmark_values)
        rows.append({
            "year": year,
            "strategy_return": round(strategy_return, 10),
            "hs300_return": round(benchmark_return, 10),
            "strategy_minus_hs300": round(strategy_return - benchmark_return, 10),
            "observations": len(strategy_values),
        })
    return rows


def _rolling(returns: Mapping[str, float], benchmark: Mapping[str, float], window: int = 252) -> dict[str, Any]:
    days = sorted(set(returns) & set(benchmark))
    values = []
    for start in range(0, len(days) - window + 1):
        subset = days[start : start + window]
        strategy_return = _compound([returns[day] for day in subset])
        benchmark_return = _compound([benchmark[day] for day in subset])
        values.append(strategy_return - benchmark_return)
    if not values:
        return {"window": window, "observations": 0, "positive_share": None, "p05": None, "p50": None, "p95": None}
    ordered = sorted(values)
    def quantile(q: float) -> float:
        return ordered[min(len(ordered) - 1, max(0, round(q * (len(ordered) - 1))))]
    return {
        "window": window,
        "observations": len(values),
        "positive_share": round(sum(value > 0 for value in values) / len(values), 10),
        "p05": round(quantile(0.05), 10),
        "p50": round(quantile(0.50), 10),
        "p95": round(quantile(0.95), 10),
        "min": round(min(values), 10),
        "max": round(max(values), 10),
    }


def _drawdown_episodes(curve: Sequence[Mapping[str, Any]], limit: int = 3) -> list[dict[str, Any]]:
    episodes = []
    peak_value = -math.inf
    peak_date = None
    trough_value = math.inf
    trough_date = None
    in_drawdown = False
    for item in curve:
        day = str(item["date"])[:10]
        value = float(item["value"])
        if value > peak_value:
            if in_drawdown and trough_date is not None:
                episodes.append({
                    "peak_date": peak_date,
                    "trough_date": trough_date,
                    "recovery_date": day,
                    "depth": round(trough_value / peak_value - 1.0, 10),
                    "trading_days": sum(1 for row in curve if peak_date < str(row["date"])[:10] <= trough_date),
                })
            peak_value, peak_date = value, day
            trough_value, trough_date = math.inf, None
            in_drawdown = False
        else:
            in_drawdown = True
            if value < trough_value:
                trough_value, trough_date = value, day
    if in_drawdown and trough_date is not None:
        episodes.append({
            "peak_date": peak_date,
            "trough_date": trough_date,
            "recovery_date": None,
            "depth": round(trough_value / peak_value - 1.0, 10),
            "trading_days": sum(1 for row in curve if peak_date < str(row["date"])[:10] <= trough_date),
        })
    return sorted(episodes, key=lambda row: row["depth"])[:limit]


def _replay(score_field: str, label: str, expected: Mapping[str, Any]) -> dict[str, Any]:
    loaded, diagnostics = r775.build_scores()
    benchmark = r714.r710.runtime.base._r644()._r554()
    hs300 = benchmark._load_hs300_returns(loaded["service"])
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
    curve = list(run["curve"])
    trades = list(run["trades"])
    curve_sha = r714.r710.runtime.canonical_sha256(curve)
    trades_sha = r714.r710.runtime.canonical_sha256(trades)
    if curve_sha != expected["curve_sha256"] or trades_sha != expected["trades_sha256"]:
        raise RuntimeError(f"R776 replay hash mismatch: {label}")
    return {"curve": curve, "trades": trades, "hs300": hs300, "curve_sha256": curve_sha, "trades_sha256": trades_sha, "profile": r714.r708.aligned_profile({"curve": curve, "trades": trades}, hs300), "diagnostics": diagnostics}


def build() -> dict[str, Any]:
    control = _replay(r775.CONTROL, "r776_control_full_2x", _source_row(R714_RESULT, R714_VARIANT))
    candidate = _replay(r775.CANDIDATE, "r776_blend_full_2x", _source_row(R775_RESULT, R775_VARIANT))
    control_returns = _curve_returns(control["curve"])
    candidate_returns = _curve_returns(candidate["curve"])
    benchmark = control["hs300"]
    return {
        "replay_audit": {
            "control": {"curve_sha256": control["curve_sha256"], "trades_sha256": control["trades_sha256"]},
            "candidate": {"curve_sha256": candidate["curve_sha256"], "trades_sha256": candidate["trades_sha256"]},
            "all_hashes_match": True,
            "new_backtests_executed": 0,
            "new_run_ids_created": 0,
        },
        "yearly": _yearly(candidate_returns, benchmark),
        "control_yearly": _yearly(control_returns, benchmark),
        "rolling_252": _rolling(candidate_returns, benchmark, 252),
        "drawdown_episodes": _drawdown_episodes(candidate["curve"]),
        "standard_validation": {
            "suite_version": "v1",
            "schema_version": 1,
            "status": "not_applicable",
            "reason": "只读确定性回放归因，不产生新的参数选择。",
            "artifacts": [],
            "gbm": {"required": False, "status": "not_applicable", "reason": "无新路径选择"},
            "parameter_mc": {"required": False, "status": "not_applicable", "reason": "不重采样、不重选参"},
        },
    }


def preregistration_payload(metrics: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": "R775 的 full 2x 收益是否依赖少数年份或少数滚动窗口？",
        "hypothesis": "若 R775 的年度超额或 252 日滚动超额集中在少数窗口，则其 full 23.01% 不能解释为广泛稳健；若多年和多数滚动窗口为正，才保留为收益增强候选。",
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": _sha(ROOT / RUNNER),
        "data_source": "frozen_r714_r775_deterministic_replay",
        "input_hashes": {
            "r714_result_sha256": _verify_sidecar(R714_RESULT),
            "r775_result_sha256": _verify_sidecar(R775_RESULT),
        },
        "parameters": {
            "plan": PLAN,
            "window": WINDOW,
            "cost": COST,
            "replay_count": 2,
            "rolling_window": 252,
            "standard_validation": metrics["standard_validation"],
        },
        "sample": {"universe": "R630 fixed 283 symbols", "cutoff": "2026-11-05"},
        "execution": {"cost_multiplier": 2.0, "cost_stress_multiplier": 3.0, "cost_warning_multiplier": 5.0, "leverage": "none", "matching": "open_t+1", "max_exposure_pct": 1.0},
        "gates": {"replay_count": 2, "new_backtests_executed": 0, "new_run_ids_created": 0, "all_curve_hashes_match": True, "all_trade_hashes_match": True, "factor_promoted": False, "active_version": None, "known_limits": LIMITS},
        "falsification_checks": ["两条重放曲线/成交 SHA 必须与冻结结果一致。", "逐年或滚动超额若集中在少数窗口，不得称广泛稳健。", "只读归因，不改变 R775 的训练/验证状态。"],
        "output_policy": {"active_version": None, "orders_generated": False, "paper_target_generated": False, "production_enabled": False},
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }


def render_markdown(metrics: dict[str, Any]) -> str:
    lines = ["# R776 R775 年度与滚动超额稳健性", "", "确定性回放 R775 与 R714 full 2x；曲线/成交 SHA 匹配。", "", "## 逐年收益", "", "|年份|R775 年化|HS300|超额|观测日|", "|---|---:|---:|---:|---:|"]
    for row in metrics["yearly"]:
        lines.append(f"|{row['year']}|{row['strategy_return']:.2%}|{row['hs300_return']:.2%}|{row['strategy_minus_hs300']:.2%}|{row['observations']}|")
    rolling = metrics["rolling_252"]
    lines.extend(["", "## 252 日滚动超额", "", f"- 窗口数：{rolling['observations']}", f"- 正比例：{rolling['positive_share']:.2%}", f"- p05 / p50 / p95：{rolling['p05']:.2%} / {rolling['p50']:.2%} / {rolling['p95']:.2%}", "", "## 最深回撤段", "", "|峰值|谷值|恢复|深度|交易日|", "|---|---|---|---:|---:|"])
    for row in metrics["drawdown_episodes"]:
        lines.append(f"|{row['peak_date']}|{row['trough_date']}|{row['recovery_date'] or '未恢复'}|{row['depth']:.2%}|{row['trading_days']}|")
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
        raise ValueError("R776 runner hash changed")
    if prereg["input_hashes"] != {
        "r714_result_sha256": _verify_sidecar(R714_RESULT),
        "r775_result_sha256": _verify_sidecar(R775_RESULT),
    }:
        raise ValueError("R776 source hashes drifted")
    result = ResearchResultEnvelope(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        runner=RUNNER,
        runner_sha256=prereg["runner_sha256"],
        preregistration_sha256=_verify_sidecar(PREREG),
        generated_at=datetime.now().astimezone(),
        conclusion="diagnostic_only",
        gate_results={"replay_count": 2, "new_backtests_executed": 0, "new_run_ids_created": 0, "all_curve_hashes_match": True, "all_trade_hashes_match": True, "factor_promoted": False, "active_version": None},
        metrics=metrics,
        source_result_hashes=[_verify_sidecar(R714_RESULT), _verify_sidecar(R775_RESULT)],
        known_limits=LIMITS,
        negative_knowledge=["年度/滚动披露只解释同一历史路径，不是独立验证。"],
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
            raise ValueError("R776 runner hash changed")
        print(RESEARCH_ID, _verify_sidecar(PREREG), "preflight pass")
        return
    print(json.dumps(run_study(), ensure_ascii=False))


if __name__ == "__main__":
    main()
