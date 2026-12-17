#!/usr/bin/env python3
"""R789 audits HS300 price-only versus dividend-adjusted benchmark excess."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import research_r661a_full_library_incremental_screen as r661a  # noqa: E402
import research_r714_financial_correction_replay as r714  # noqa: E402
import research_r775_r769_r768_blend as r775  # noqa: E402
import research_r776_r775_yearly_robustness as r776  # noqa: E402

RESEARCH_ID = "R789"
RESEARCH_TYPE = "derived_analysis_only"
PREFIX = "r789_hs300_total_return_audit"
RUNNER = "scripts/research_r789_hs300_total_return_audit.py"
TEST_FILE = "backend/tests/test_research_r789_hs300_total_return_audit.py"
PLAN = "docs/research-audits/2026-12-17-r789-hs300-total-return-audit-plan.md"
RESEARCH_PREREGISTRATION = f"data/factor_research/research/{PREFIX}_preregistration.json"
PREREG = ROOT / RESEARCH_PREREGISTRATION
R714_RESULT = ROOT / "data/factor_research/research/r714_financial_correction_replay_result.json"
R775_RESULT = ROOT / "data/factor_research/research/r775_r769_r768_blend_result.json"
R714_VARIANT = "static13_cq"
R775_VARIANT = "static13_cq_r769_r768_equal_blend"
WINDOW = "full"
COST = "2x"
LIMITS = [
    "只确定性回放 R775/R714 的 full 2x，不新增回测、参数搜索或候选。",
    "000300.SH 当前使用价格指数 close，不含股息再投资。",
    "股息率代理来自 R630 283 只的等权横截面，不是中证官方全收益指数，也不是官方权重。",
    "固定股息率敏感性仅用于量级披露，不用于选择因子或改变 R775/R714 状态。",
]

SCENARIOS = {
    "price": None,
    "dividend_mean": "mean",
    "dividend_median": "median",
    "yield_1p5": 0.015,
    "yield_2p5": 0.025,
    "yield_3p0": 0.030,
}


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _verify_sidecar(path: Path) -> str:
    expected = path.with_name(path.name + ".sha256").read_text(encoding="ascii").split()[0]
    actual = _sha(path)
    if expected != actual:
        raise ValueError(f"sidecar mismatch: {path}")
    return actual


def _dividend_proxy() -> dict[str, dict[str, float]]:
    panel, _ = r661a._build_r661_factor_panel(cutoff=r661a.CUTOFF)
    field = "ext_alt_hs300_dividend_yield"
    valid = panel.filter(pl.col(field).is_not_null())
    grouped = valid.group_by("date").agg(
        pl.col(field).mean().alias("mean"),
        pl.col(field).median().alias("median"),
        pl.len().alias("n"),
    ).sort("date")
    return {
        str(row["date"])[:10]: {"mean": float(row["mean"]), "median": float(row["median"]), "n": int(row["n"])}
        for row in grouped.iter_rows(named=True)
    }


def adjusted_benchmark(
    price_returns: Mapping[str, float],
    annual_yield: float | Mapping[str, float],
    *,
    trading_days: float = 252.0,
) -> dict[str, float]:
    output: dict[str, float] = {}
    for day, price_return in price_returns.items():
        annual = float(annual_yield.get(day, 0.0)) if isinstance(annual_yield, Mapping) else float(annual_yield)
        daily = annual / trading_days
        output[day] = (1.0 + float(price_return)) * (1.0 + daily) - 1.0
    return output


def _replay(score_field: str, label: str, expected: Mapping[str, Any]) -> dict[str, Any]:
    return r776._replay(score_field, label, expected)


def _profile(replay: Mapping[str, Any], benchmark: Mapping[str, float]) -> dict[str, Any]:
    return r714.r708.aligned_profile({"curve": replay["curve"], "trades": replay["trades"]}, benchmark)


def build() -> dict[str, Any]:
    control = _replay(r775.CONTROL, "r789_control_full_2x", r776._source_row(R714_RESULT, R714_VARIANT))
    candidate = _replay(r775.CANDIDATE, "r789_blend_full_2x", r776._source_row(R775_RESULT, R775_VARIANT))
    price = control["hs300"]
    proxy = _dividend_proxy()
    proxy_mean = {day: row["mean"] for day, row in proxy.items() if day in price}
    proxy_median = {day: row["median"] for day, row in proxy.items() if day in price}
    if len(proxy_mean) / max(len(price), 1) < 0.95:
        raise RuntimeError("R789 dividend proxy coverage below 95%")
    metrics: dict[str, Any] = {
        "replay_audit": {
            "control": {"curve_sha256": control["curve_sha256"], "trades_sha256": control["trades_sha256"]},
            "candidate": {"curve_sha256": candidate["curve_sha256"], "trades_sha256": candidate["trades_sha256"]},
            "all_hashes_match": True,
            "new_backtests_executed": 0,
            "new_run_ids_created": 0,
        },
        "dividend_proxy": {
            "field": "ext_alt_hs300_dividend_yield",
            "dates_aligned": len(proxy_mean),
            "price_dates": len(price),
            "coverage": len(proxy_mean) / len(price) if price else None,
            "mean_annual_yield": sum(proxy_mean.values()) / len(proxy_mean) if proxy_mean else None,
            "median_annual_yield": sorted(proxy_median.values())[len(proxy_median) // 2] if proxy_median else None,
        },
        "scenarios": {},
        "standard_validation": {
            "suite_version": "v1",
            "schema_version": 1,
            "status": "not_applicable",
            "reason": "只读基准口径审计，不产生新的参数选择。",
            "artifacts": [],
            "gbm": {"required": False, "status": "not_applicable", "reason": "无新路径选择"},
            "parameter_mc": {"required": False, "status": "not_applicable", "reason": "不重采样"},
        },
    }
    for name, setting in SCENARIOS.items():
        if setting is None:
            benchmark = price
        elif setting in ("mean", "median"):
            benchmark = adjusted_benchmark(price, proxy_mean if setting == "mean" else proxy_median)
        else:
            benchmark = adjusted_benchmark(price, float(setting))
        metrics["scenarios"][name] = {
            "control": _profile(control, benchmark),
            "candidate": _profile(candidate, benchmark),
        }
    return metrics


def preregistration_payload(metrics: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": "HS300 价格指数与股息调整后的全收益代理之间，R775/R714 的年化超额差异有多大？",
        "hypothesis": "价格指数基准会高估约一个 HS300 股息率；若总收益代理下超额仍显著为正，则不改变 R775/R714 的研究状态，但必须披露基准口径。",
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": _sha(ROOT / RUNNER),
        "data_source": "frozen_r714_r775_replay_and_r661_dividend_proxy",
        "input_hashes": {
            "r714_result_sha256": _verify_sidecar(R714_RESULT),
            "r775_result_sha256": _verify_sidecar(R775_RESULT),
            "r661a_result_sha256": _verify_sidecar(ROOT / "data/factor_research/research/r661a_full_library_incremental_screen_result.json"),
            "r789_runner_sha256": _sha(ROOT / RUNNER),
            "r789_test_sha256": _sha(ROOT / TEST_FILE),
            "r789_plan_sha256": _sha(ROOT / PLAN),
        },
        "parameters": {
            "plan": PLAN,
            "window": WINDOW,
            "cost": COST,
            "replay_count": 2,
            "dividend_scenarios": list(SCENARIOS),
            "standard_validation": metrics["standard_validation"],
        },
        "sample": {"universe": "R630 fixed 283 symbols", "cutoff": "2026-11-05"},
        "execution": {"cost_multiplier": 2.0, "cost_stress_multiplier": 3.0, "cost_warning_multiplier": 5.0, "leverage": "none", "matching": "open_t+1", "max_exposure_pct": 1.0},
        "gates": {"replay_count": 2, "new_backtests_executed": 0, "new_run_ids_created": 0, "all_curve_hashes_match": True, "all_trade_hashes_match": True, "factor_promoted": False, "active_version": None, "known_limits": LIMITS},
        "falsification_checks": ["两条重放曲线/成交 SHA 必须与冻结结果一致。", "股息率代理覆盖不足 95% 或基准日期无法对齐则不发布。", "只读审计不改变 R775/R714 的训练/验证状态。"],
        "output_policy": {"active_version": None, "orders_generated": False, "paper_target_generated": False, "production_enabled": False},
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }


def render_markdown(metrics: dict[str, Any]) -> str:
    lines = [
        "# R789 HS300 价格指数 vs 全收益代理审计",
        "",
        "确定性重放 R775/R714 full 2x；曲线/成交 SHA 全部匹配。",
        "",
        "## 股息率代理",
        "",
        f"- 日期对齐：{metrics['dividend_proxy']['dates_aligned']}/{metrics['dividend_proxy']['price_dates']}（{metrics['dividend_proxy']['coverage']:.2%}）",
        f"- 等权年均股息率：{metrics['dividend_proxy']['mean_annual_yield']:.2%}",
        f"- 中位年均股息率：{metrics['dividend_proxy']['median_annual_yield']:.2%}",
        "",
        "## 场景结果",
        "",
        "| 场景 | R775 年化超额 | R714 年化超额 | R775 相对价格指数超额下降 |",
        "|---|---:|---:|---:|",
    ]
    price_candidate = metrics["scenarios"]["price"]["candidate"]["annualized_excess"]
    for name, row in metrics["scenarios"].items():
        lines.append(
            f"|{name}|{row['candidate']['annualized_excess']:.2%}|{row['control']['annualized_excess']:.2%}|{(row['candidate']['annualized_excess']-price_candidate):+.2%}|"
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
        raise ValueError("R789 runner hash changed")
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
        negative_knowledge=["价格指数基准不含股息，不能把价格指数超额直接当作全收益超额。"],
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
            raise ValueError("R789 runner hash changed")
        print(RESEARCH_ID, _verify_sidecar(PREREG), "preflight pass")
        return
    print(json.dumps(run_study(), ensure_ascii=False))


if __name__ == "__main__":
    main()
