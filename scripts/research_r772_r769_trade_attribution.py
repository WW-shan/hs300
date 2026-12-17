#!/usr/bin/env python3
"""R772 deterministically replays R765/R769 full 2x and attributes trades."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import research_r710_opening_retest as r710  # noqa: E402
import research_r714_financial_correction_replay as r714  # noqa: E402
import research_r765_k7_corrected_replay as r765  # noqa: E402
import research_r769_k7_r711_risk_complement as r769  # noqa: E402

RESEARCH_ID = "R772"
RESEARCH_TYPE = "attribution"
PREFIX = "r772_r769_trade_attribution"
RUNNER = "scripts/research_r772_r769_trade_attribution.py"
TEST_FILE = "backend/tests/test_research_r772_r769_trade_attribution.py"
PLAN = "docs/research-audits/2026-12-17-r772-r769-trade-attribution-plan.md"
RESEARCH_PREREGISTRATION = f"data/factor_research/research/{PREFIX}_preregistration.json"
PREREG = ROOT / RESEARCH_PREREGISTRATION
K7_RESULT = ROOT / "data/factor_research/research/r765_k7_corrected_replay_result.json"
K7R711_RESULT = ROOT / "data/factor_research/research/r769_k7_r711_risk_complement_result.json"
K7_PREREG = ROOT / "data/factor_research/research/r765_k7_corrected_replay_preregistration.json"
K7R711_PREREG = ROOT / "data/factor_research/research/r769_k7_r711_risk_complement_preregistration.json"
K7_VARIANT = "r765_k7_cq_w0p25_corrected"
K7R711_VARIANT = "static13_cq_k7_corrected_r711_w0p05"
WINDOW = "full"
COST = "2x"
LIMITS = [
    "只重放 R765/R769 的 full 2x 配置；评分、执行参数、窗口与成本均固定。",
    "交易按 (symbol, entry_date) 配对；共同交易 PnL 不假设相同，新增/移除只解释已实现交易路径。",
    "交易级归因不能解释未实现浮盈亏、资本占用和跨期路径；不能据此声称稳定 alpha。",
    "R769 的 validation 绝对超额仍为负，R772 不改变其训练入选/验证未确认状态。",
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


def _replay(module: Any, source: Mapping[str, Any]) -> dict[str, Any]:
    base_module = module._base_module()
    base_module._module = module._module_high(base_module)
    loaded, diagnostics = module.build_scores()
    benchmark = r714.r710.runtime.base._r644()._r554()
    loaded.update(
        hs300=benchmark._load_hs300_returns(loaded["service"]),
        equal_weight=benchmark._load_equal_weight_returns(loaded["candidate_panel"]),
    )
    m = base_module._module()
    row = {"variant": source["variant"], "window": WINDOW, "cost": COST}
    _arm, binding = m.execution(loaded, row)
    run = loaded["service"].run(binding["config"], prepared=binding["prepared"])
    if run.error:
        raise RuntimeError(f"R772 replay failed: {source['variant']}")
    curve = list(run.equity_curve)
    trades = [
        trade if isinstance(trade, dict) else loaded["service"]._trade_to_dict(trade)
        for trade in run.trades
    ]
    curve_sha = r710.runtime.canonical_sha256(curve)
    trades_sha = r710.runtime.canonical_sha256(trades)
    if curve_sha != source["curve_sha256"] or trades_sha != source["trades_sha256"]:
        raise RuntimeError(
            f"R772 replay hash mismatch: {source['variant']} "
            f"curve={curve_sha}/{source['curve_sha256']} trades={trades_sha}/{source['trades_sha256']}"
        )
    profile = r714.r708.aligned_profile({"curve": curve, "trades": trades}, loaded["hs300"])
    return {
        "variant": source["variant"],
        "run_id": source["run_id"],
        "curve_sha256": curve_sha,
        "trades_sha256": trades_sha,
        "profile": profile,
        "trades": trades,
        "diagnostics": diagnostics,
    }


def _trade_path(trades: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    cross_year = 0
    forced_end = 0
    for trade in trades:
        entry = str(trade.get("entry_date"))[:10]
        exit_date = str(trade.get("exit_date"))[:10]
        if entry[:4] and exit_date[:4] and entry[:4] != exit_date[:4]:
            cross_year += 1
        if exit_date == str(trade.get("exit_date"))[:10] and trade.get("forced_exit"):
            forced_end += 1
    return {"trade_count": len(trades), "cross_year_trades": cross_year, "forced_end_exits": forced_end}


def _top(trades: Sequence[Mapping[str, Any]], key: str, n: int = 5) -> list[dict[str, Any]]:
    grouped: dict[str, float] = {}
    for trade in trades:
        symbol = str(trade.get("symbol") or "")
        value = trade.get(key)
        if value is None:
            value = trade.get("pnl_amount")
        grouped[symbol] = grouped.get(symbol, 0.0) + float(value or 0.0)
    return [
        {"symbol": symbol, "net_pnl": round(value, 6)}
        for symbol, value in sorted(grouped.items(), key=lambda item: abs(item[1]), reverse=True)[:n]
    ]


def attribute(control: Mapping[str, Any], candidate: Mapping[str, Any]) -> dict[str, Any]:
    aligned = r710.prior.r669.align_trade_sets(control["trades"], candidate["trades"])
    attributed = r710.prior.r669._added_trade_attribution_from_aligned(aligned)
    common_fields = ("symbol", "entry_date", "exit_date", "net_pnl")
    changed = sum(
        any(old.get(field) != new.get(field) for field in common_fields)
        for old, new in aligned["common"]
    )
    union = len(aligned["common"]) + len(aligned["added"]) + len(aligned["removed"])
    metrics = {
        "control_variant": control["variant"],
        "candidate_variant": candidate["variant"],
        "alignment_status": aligned["status"],
        "ambiguity": aligned["ambiguity"],
        "control_path": _trade_path(control["trades"]),
        "candidate_path": _trade_path(candidate["trades"]),
        "counts": attributed["counts"],
        "changed_common_trades": changed,
        "holding_overlap": len(aligned["common"]) / union if union else 1.0,
        "common": attributed["common"],
        "added": attributed["added"],
        "removed": attributed["removed"],
        "net_pnl_delta": attributed["net_pnl_delta"],
        "top_added_symbols": _top(aligned["added"], "pnl_amount"),
        "top_removed_symbols": _top(aligned["removed"], "pnl_amount"),
        "profile_delta": {
            "annualized_return_pp": round((candidate["profile"]["annualized_return"] - control["profile"]["annualized_return"]) * 100.0, 6),
            "max_drawdown_pp": round((candidate["profile"]["max_drawdown"] - control["profile"]["max_drawdown"]) * 100.0, 6),
            "sharpe_delta": round(candidate["profile"]["sharpe"] - control["profile"]["sharpe"], 6),
            "calmar_delta": round(candidate["profile"]["calmar"] - control["profile"]["calmar"], 6),
        },
    }
    return metrics


def build() -> dict[str, Any]:
    k7 = _replay(r765, _source_row(K7_RESULT, K7_VARIANT))
    k7r711 = _replay(r769, _source_row(K7R711_RESULT, K7R711_VARIANT))
    metrics = {
        "replay_audit": {
            "k7": {k: k7[k] for k in ("variant", "run_id", "curve_sha256", "trades_sha256")},
            "k7r711": {k: k7r711[k] for k in ("variant", "run_id", "curve_sha256", "trades_sha256")},
            "all_hashes_match": True,
            "new_backtests_executed": 0,
            "new_run_ids_created": 0,
        },
        "profiles": {"k7": k7["profile"], "k7r711": k7r711["profile"]},
        "attribution": attribute(k7, k7r711),
        "standard_validation": {
            "suite_version": "v1",
            "schema_version": 1,
            "status": "not_applicable",
            "reason": "只读确定性重放归因，不产生新的参数选择。",
            "artifacts": [],
            "gbm": {"required": False, "status": "not_applicable", "reason": "无新路径选择"},
            "parameter_mc": {"required": False, "status": "not_applicable", "reason": "不重采样、不重选参"},
        },
    }
    return metrics


def preregistration_payload(metrics: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": "R769 相对 R765 的 full 2x 增益，是广泛选股改善还是少数新增/移除交易？",
        "hypothesis": "若新增交易的净 PnL 和移除交易的净 PnL 不能解释 profile 收益/回撤差，或增益集中在少数股票，则 R769 的高收益不能被解释为广泛稳定 alpha。",
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": _sha(ROOT / RUNNER),
        "data_source": "frozen_r765_r769_deterministic_replay",
        "input_hashes": {
            "r765_result_sha256": _verify_sidecar(K7_RESULT),
            "r769_result_sha256": _verify_sidecar(K7R711_RESULT),
            "r765_preregistration_sha256": _verify_sidecar(K7_PREREG),
            "r769_preregistration_sha256": _verify_sidecar(K7R711_PREREG),
        },
        "parameters": {
            "plan": PLAN,
            "window": WINDOW,
            "cost": COST,
            "replay_count": 2,
            "source_results": {
                "r765": _verify_sidecar(K7_RESULT),
                "r769": _verify_sidecar(K7R711_RESULT),
            },
            "standard_validation": metrics["standard_validation"],
        },
        "sample": {"universe": "R630 fixed 283 symbols", "cutoff": "2026-11-05"},
        "execution": {
            "cost_multiplier": 2.0,
            "cost_stress_multiplier": 3.0,
            "cost_warning_multiplier": 5.0,
            "leverage": "none",
            "matching": "open_t+1",
            "max_exposure_pct": 1.0,
        },
        "gates": {
            "replay_count": 2,
            "new_backtests_executed": 0,
            "new_run_ids_created": 0,
            "all_curve_hashes_match": True,
            "all_trade_hashes_match": True,
            "factor_promoted": False,
            "active_version": None,
            "known_limits": LIMITS,
        },
        "falsification_checks": [
            "两条重放的曲线 SHA 与成交 SHA 必须与已发布结果逐字节一致。",
            "交易集合必须按 (symbol, entry_date) 无歧义配对并满足 PnL 恒等式。",
            "若新增/移除交易不能解释 profile 差分，必须明确说明剩余差额，不能把交易级归因当作完整解释。",
        ],
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }


def render_markdown(metrics: dict[str, Any]) -> str:
    d = metrics["attribution"]
    lines = [
        "# R772 R769 vs R765 交易级归因",
        "",
        "确定性重放 R765 与 R769 的 full 2x 配置；曲线和成交 SHA 均与已发布结果一致。",
        "",
        f"共同交易 {d['counts']['common']} 笔，新增 {d['counts']['added']} 笔，移除 {d['counts']['removed']} 笔，共同交易字段变化 {d['changed_common_trades']} 笔。",
        "",
        "|项目|数值|",
        "|---|---:|",
        f"|共同交易 PnL 差|{d['common']['net_pnl_delta']:.2f}|",
        f"|新增交易 PnL|{d['added']['net_pnl']:.2f}|",
        f"|移除交易 PnL|{d['removed']['net_pnl']:.2f}|",
        f"|净 PnL 差|{d['net_pnl_delta']:.2f}|",
        f"|持仓重合率|{d['holding_overlap']:.2%}|",
        f"|年化收益差|{d['profile_delta']['annualized_return_pp']:+.2f}pp|",
        f"|最大回撤差|{d['profile_delta']['max_drawdown_pp']:+.2f}pp|",
        "",
        "## 新增贡献最大股票",
        "",
        *[f"- {row['symbol']}: {row['net_pnl']:.2f}" for row in d["top_added_symbols"]],
        "",
        "## 移除贡献最大股票",
        "",
        *[f"- {row['symbol']}: {row['net_pnl']:.2f}" for row in d["top_removed_symbols"]],
        "",
        "## 限制",
        "",
        *["- " + item for item in LIMITS],
        "",
    ]
    return "\n".join(lines)


def run_study() -> dict[str, Any]:
    from app.factor_research.research_contract import (
        ResearchResultEnvelope,
        publish_research_artifacts,
    )

    metrics = build()
    prereg = json.loads(PREREG.read_bytes())
    if prereg["runner_sha256"] != _sha(ROOT / RUNNER):
        raise ValueError("R772 runner hash changed")
    result = ResearchResultEnvelope(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        runner=RUNNER,
        runner_sha256=prereg["runner_sha256"],
        preregistration_sha256=_verify_sidecar(PREREG),
        generated_at=datetime.now().astimezone(),
        conclusion="diagnostic_only",
        gate_results={
            "replay_count": 2,
            "new_backtests_executed": 0,
            "new_run_ids_created": 0,
            "all_curve_hashes_match": True,
            "all_trade_hashes_match": True,
            "factor_promoted": False,
            "active_version": None,
        },
        metrics=metrics,
        source_result_hashes=[
            _verify_sidecar(K7_RESULT),
            _verify_sidecar(K7R711_RESULT),
        ],
        known_limits=LIMITS,
        negative_knowledge=[
            "交易级归因只解释已实现交易路径，不能解释未实现路径、资本占用或验证期绝对超额仍为负的事实。"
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
    return {"ledger_record_id": published.ledger_record_id, "result_sha256": published.result_sha256, "markdown_sha256": published.markdown_sha256}


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    for action in ("design-check", "freeze-preregistration", "preflight", "run"):
        group.add_argument("--" + action, action="store_true")
    args = parser.parse_args(argv)
    if args.design_check:
        metrics = build()
        print(json.dumps({"replay_audit": metrics["replay_audit"], "attribution": metrics["attribution"]["counts"], "profile_delta": metrics["attribution"]["profile_delta"]}, ensure_ascii=False))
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
            raise ValueError("R772 runner hash changed")
        print(RESEARCH_ID, _verify_sidecar(PREREG), "preflight pass")
        return
    print(json.dumps(run_study(), ensure_ascii=False))


if __name__ == "__main__":
    main()
