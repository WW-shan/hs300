#!/usr/bin/env python3
"""R770 attributes the frozen R769 gain relative to R765 without new backtests."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import research_r714_financial_correction_replay as baseline  # noqa: E402

RESEARCH_ID = "R770"
RESEARCH_TYPE = "derived_analysis_only"
PREFIX = "r770_r769_r765_attribution"
RUNNER = "scripts/research_r770_r769_r765_attribution.py"
TEST_FILE = "backend/tests/test_research_r770_r769_r765_attribution.py"
PLAN = "docs/research-audits/2026-12-17-r770-r769-r765-attribution-plan.md"
RESEARCH_PREREGISTRATION = f"data/factor_research/research/{PREFIX}_preregistration.json"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = ROOT / f"data/factor_research/research/{PREFIX}_result.json"
MARKDOWN = ROOT / f"data/factor_research/research/{PREFIX}_result.md"
R765_RESULT = ROOT / "data/factor_research/research/r765_k7_corrected_replay_result.json"
R769_RESULT = ROOT / "data/factor_research/research/r769_k7_r711_risk_complement_result.json"
R765_PREREG = ROOT / "data/factor_research/research/r765_k7_corrected_replay_preregistration.json"
R769_PREREG = ROOT / "data/factor_research/research/r769_k7_r711_risk_complement_preregistration.json"
R765_VARIANT = "r765_k7_cq_w0p25_corrected"
R769_VARIANT = "static13_cq_k7_corrected_r711_w0p05"
WINDOWS = ("full", "train", "validation", "recent", "f1", "f2", "f3")
COSTS = ("2x", "3x", "5x")
LIMITS = [
    "只读取 R765/R769 冻结结果 JSON，不重跑曲线或成交，不创建新回测。",
    "冻结 manifest 只保存摘要和 SHA，不保存可逆的权益曲线或逐笔成交；交易级归因不可得。",
    "full 是连续路径，train/validation/recent 是独立重跑窗口，二者不可相加或互相替代。",
    "validation 路径在 R769 与 R765 完全相同，recent 年化更差；全期增益来自连续路径状态，不是验证期新信息。",
]


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _verify_sidecar(path: Path) -> str:
    sidecar = path.with_name(path.name + ".sha256")
    expected = sidecar.read_text(encoding="ascii").split()[0]
    actual = _sha(path)
    if expected != actual:
        raise ValueError(f"sidecar mismatch: {path}")
    return actual


def _load_result(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_bytes())
    if payload.get("research_type") != "diagnostic_simulation":
        raise ValueError(f"unexpected source research type: {path}")
    return payload


def _profiles(result: dict[str, Any], variant: str) -> dict[tuple[str, str], dict[str, Any]]:
    out = {}
    for row in result["metrics"]["runs"]:
        if row["variant"] != variant:
            continue
        out[(str(row["window"]), str(row["cost"]))] = row["profile"]
    if not out:
        raise ValueError(f"source result has no profile rows for {variant}")
    return out


def _delta(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    return {
        "annualized_return_pp": round((b["annualized_return"] - a["annualized_return"]) * 100.0, 6),
        "annualized_excess_pp": round((b["annualized_excess"] - a["annualized_excess"]) * 100.0, 6),
        "max_drawdown_pp": round((b["max_drawdown"] - a["max_drawdown"]) * 100.0, 6),
        "sharpe_delta": round(b["sharpe"] - a["sharpe"], 6),
        "excess_sharpe_delta": round(b["excess_sharpe"] - a["excess_sharpe"], 6),
        "calmar_delta": round(b["calmar"] - a["calmar"], 6),
        "profit_factor_delta": round(b["profit_factor"] - a["profit_factor"], 6),
        "trade_count_delta": int(b["trade_count"] - a["trade_count"]),
    }


def build_metrics() -> dict[str, Any]:
    r765 = _load_result(R765_RESULT)
    r769 = _load_result(R769_RESULT)
    a = _profiles(r765, R765_VARIANT)
    b = _profiles(r769, R769_VARIANT)
    windows = {}
    deltas = {}
    for window in WINDOWS:
        for cost in COSTS:
            key = (window, cost)
            if key not in a or key not in b:
                if cost == "2x" or window == "full":
                    raise ValueError(f"missing attribution profile: {key}")
                continue
            windows[f"{window}|{cost}"] = {
                "r765": {k: a[key][k] for k in ("annualized_return", "annualized_excess", "max_drawdown", "sharpe", "calmar", "profit_factor", "trade_count")},
                "r769": {k: b[key][k] for k in ("annualized_return", "annualized_excess", "max_drawdown", "sharpe", "calmar", "profit_factor", "trade_count")},
            }
            deltas[f"{window}|{cost}"] = _delta(a[key], b[key])
    consistency = {
        "full_return_positive_all_costs": all(deltas[f"full|{c}"]["annualized_return_pp"] > 0 for c in COSTS),
        "full_drawdown_improved_all_costs": all(deltas[f"full|{c}"]["max_drawdown_pp"] > 0 for c in COSTS),
        "validation_identical": (
            deltas["validation|2x"]["annualized_return_pp"] == 0.0
            and deltas["validation|2x"]["max_drawdown_pp"] == 0.0
        ),
        "recent_return_positive": deltas["recent|2x"]["annualized_return_pp"] > 0,
        "train_return_positive": deltas["train|2x"]["annualized_return_pp"] > 0,
        "fold_signs": {f: deltas[f"{f}|2x"]["annualized_return_pp"] > 0 for f in ("f1", "f2", "f3")},
    }
    return {
        "sources": {
            "r765_result_sha256": _verify_sidecar(R765_RESULT),
            "r769_result_sha256": _verify_sidecar(R769_RESULT),
            "r765_preregistration_sha256": _verify_sidecar(R765_PREREG),
            "r769_preregistration_sha256": _verify_sidecar(R769_PREREG),
        },
        "profiles": windows,
        "deltas": deltas,
        "consistency": consistency,
        "standard_validation": {
            "suite_version": "v1",
            "schema_version": 1,
            "status": "not_applicable",
            "reason": "只读派生归因，不产生新的组合路径或参数选择。",
            "artifacts": [],
            "gbm": {"required": False, "status": "not_applicable", "reason": "无新路径"},
            "parameter_mc": {"required": False, "status": "not_applicable", "reason": "不重采样、不重选参"},
        },
    }


def preregistration_payload(metrics: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": "R769 相对 R765 的全期收益和回撤改善，来自稳定的逐窗改善，还是连续路径状态变化？",
        "hypothesis": "若加入 R711 的改善只出现在连续 full 路径，而 validation 完全相同、recent 更差，则 R769 不能作为独立确认的 alpha，只能保留为训练路径上的高收益进攻候选。",
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": _sha(ROOT / RUNNER),
        "data_source": "frozen_r765_r769_results",
        "input_hashes": metrics["sources"],
        "parameters": {
            "plan": PLAN,
            "source_results": {
                "r765": metrics["sources"]["r765_result_sha256"],
                "r769": metrics["sources"]["r769_result_sha256"],
            },
            "analysis_method": "只读比较冻结 profile 的区间收益、回撤、Sharpe、Calmar、利润因子与交易数；不重建曲线或成交。",
            "windows": list(WINDOWS),
            "costs": list(COSTS),
            "standard_validation": metrics["standard_validation"],
        },
        "sample": {
            "universe": "R630 fixed 283 symbols",
            "cutoff": "2026-11-05",
            "source_research": ["R765", "R769"],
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
            "new_backtests_executed": 0,
            "new_run_ids_created": 0,
            "source_hashes_verified": True,
            "curves_or_trades_replayed": False,
            "factor_promoted": False,
            "active_version": None,
            "known_limits": LIMITS,
        },
        "falsification_checks": [
            "full 2x 收益增量为正且 3x/5x 同号，才承认全期路径改善。",
            "若 validation 与 recent 没有同向改善，不得把 full 增益称为独立确认。",
            "无曲线/成交附件时不得声称交易级归因。",
        ],
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }


def freeze_preregistration() -> None:
    from app.factor_research.research_contract import ResearchPreregistration

    metrics = build_metrics()
    payload = preregistration_payload(metrics)
    ResearchPreregistration.model_validate(payload)
    raw = (json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
    baseline.r710.source.engine._write_immutable(PREREG, raw)
    print(RESEARCH_ID, PREREG, _verify_sidecar(PREREG))


def render_markdown(metrics: dict[str, Any]) -> str:
    d = metrics["deltas"]
    lines = [
        "# R770 R769 vs R765 只读归因",
        "",
        "R769 在 R765 的 K7 修正评分上加入 R711 股东留存 0.05。本页只读取两份冻结结果，不新增回测。",
        "",
        "## 全期与成本轴",
        "",
        "|成本|R765 年化|R769 年化|收益差|R765 回撤|R769 回撤|回撤差|Calmar 差|",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for cost in COSTS:
        key = f"full|{cost}"
        a, b, delta = metrics["profiles"][key]["r765"], metrics["profiles"][key]["r769"], d[key]
        lines.append(
            f"|{cost}|{a['annualized_return']:.2%}|{b['annualized_return']:.2%}|{delta['annualized_return_pp']:+.2f}pp|"
            f"{a['max_drawdown']:.2%}|{b['max_drawdown']:.2%}|{delta['max_drawdown_pp']:+.2f}pp|{delta['calmar_delta']:+.2f}|"
        )
    lines.extend(
        [
            "",
            "## 窗口与折",
            "",
            "|窗口|R765 年化|R769 年化|收益差|回撤差|Sharpe 差|交易数差|",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for window in WINDOWS:
        key = f"{window}|2x"
        a, b, delta = metrics["profiles"][key]["r765"], metrics["profiles"][key]["r769"], d[key]
        lines.append(
            f"|{window}|{a['annualized_return']:.2%}|{b['annualized_return']:.2%}|{delta['annualized_return_pp']:+.2f}pp|"
            f"{delta['max_drawdown_pp']:+.2f}pp|{delta['sharpe_delta']:+.2f}|{delta['trade_count_delta']:+d}|"
        )
    lines.extend(
        [
            "",
            "## 结论",
            "",
            "- full 2x/3x/5x 收益增量均为正，回撤均改善；全期路径改善对成本轴稳健。",
            "- validation 2x 路径与 R765 完全相同，recent 年化更差；增益不是验证期新信息。",
            "- train 年化略低但回撤更浅，说明收益来自连续 full 路径状态，而不是逐窗一致改善。",
            "- 冻结 manifest 未保存曲线与成交，无法做交易级归因；不得声称已找到具体增益交易。",
            "- R769 保留为高收益进攻候选，不能因 full 表现替代 R714 对照或升级 active。",
            "",
            "## 限制",
            "",
            *["- " + item for item in LIMITS],
            "",
        ]
    )
    return "\n".join(lines)


def run_study() -> dict[str, Any]:
    from app.factor_research.research_contract import (
        ResearchResultEnvelope,
        publish_research_artifacts,
    )

    prereg = json.loads(PREREG.read_bytes())
    if prereg.get("runner_sha256") != _sha(ROOT / RUNNER):
        raise ValueError("R770 runner hash changed after preregistration")
    metrics = build_metrics()
    if prereg.get("input_hashes") != metrics["sources"]:
        raise ValueError("R770 source hashes drifted")
    result = ResearchResultEnvelope(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        runner=RUNNER,
        runner_sha256=prereg["runner_sha256"],
        preregistration_sha256=_verify_sidecar(PREREG),
        generated_at=datetime.now().astimezone(),
        conclusion="diagnostic_only",
        gate_results={
            "new_backtests_executed": 0,
            "new_run_ids_created": 0,
            "source_hashes_verified": True,
            "curves_or_trades_replayed": False,
            "factor_promoted": False,
            "active_version": None,
        },
        metrics=metrics,
        source_result_hashes=[
            metrics["sources"]["r765_result_sha256"],
            metrics["sources"]["r769_result_sha256"],
        ],
        known_limits=LIMITS,
        negative_knowledge=[
            "R769 相对 R765 的全期增益不是 validation 期新信息；recent 更差，不能视为独立确认。"
        ],
        output_policy={
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    )
    published = publish_research_artifacts(
        ROOT / "data",
        preregistration_path=PREREG,
        result=result,
        markdown=render_markdown(metrics),
        operation=PREFIX + "_published",
    )
    return {
        "ledger_record_id": published.ledger_record_id,
        "result_sha256": published.result_sha256,
        "markdown_sha256": published.markdown_sha256,
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    for action in ("design-check", "freeze-preregistration", "preflight", "run"):
        group.add_argument("--" + action, action="store_true")
    args = parser.parse_args(argv)
    if args.design_check:
        metrics = build_metrics()
        print(json.dumps({"sources": metrics["sources"], "deltas": metrics["deltas"], "consistency": metrics["consistency"]}, ensure_ascii=False))
        return
    if args.freeze_preregistration:
        freeze_preregistration()
        return
    if args.preflight:
        prereg = json.loads(PREREG.read_bytes())
        if prereg.get("runner_sha256") != _sha(ROOT / RUNNER):
            raise ValueError("R770 runner hash changed")
        if prereg.get("input_hashes") != build_metrics()["sources"]:
            raise ValueError("R770 source hashes drifted")
        print(RESEARCH_ID, _verify_sidecar(PREREG), "preflight pass")
        return
    print(json.dumps(run_study(), ensure_ascii=False))


if __name__ == "__main__":
    main()
