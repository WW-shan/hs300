#!/usr/bin/env python3
"""R716 explains fold-versus-continuous training paths using R714 frozen trades."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import research_r710_opening_retest as r710  # noqa: E402
import research_r714_financial_correction_replay as base  # noqa: E402

RESEARCH_ID = "R716"
RESEARCH_TYPE = "attribution"
PREFIX = "r716_training_path_attribution"
RUNNER = "scripts/research_r716_training_path_attribution.py"
PLAN = "docs/research-audits/2026-12-15-r716-training-path-plan.md"
RESEARCH_PREREGISTRATION = "data/factor_research/research/r716_training_path_preregistration.json"
PREREG = ROOT / RESEARCH_PREREGISTRATION
CANDIDATES = ("control", "r710", "r711", "r712", "r713")
WINDOWS = ("f1", "f2", "f3", "train")
LIMITS = [
    "只重放 R714 冻结配置并核验曲线、交易摘要；不重新选择因子、方向、权重或窗口。",
    "分折重置初始现金并于期末结算；连续训练保留跨年持仓。返回差值不是独立样本，也不能相加。",
    "交易按股票和建仓日配对；新增、剔除和共同交易变化只解释路径，不构成新候选收益结论。",
    "旧候选仍属诊断研究，不自动调权、不激活组合。",
]


def _replay_hashes() -> dict[tuple[str, str], dict[str, Any]]:
    _, result = base._verified_json(base.PREREG.with_name(base.PREFIX + "_result.json"))
    rows = result["metrics"]["runs"]
    output = {}
    for row in rows:
        if row["cost"] != "2x" or row["window"] not in WINDOWS:
            continue
        key = (row["candidate"], row["window"])
        output[key] = row
    expected = {(candidate, window) for candidate in CANDIDATES for window in WINDOWS}
    if set(output) != expected or len(output) != 20:
        raise RuntimeError("R716 source replay grid is incomplete")
    return output


def _source_row(candidate: str, window: str) -> dict[str, Any]:
    for key, row in base.formal_rows():
        if key == candidate and row["window"] == window and row["cost"] == "2x":
            return row
    raise RuntimeError(f"R716 missing R714 row: {candidate}|{window}")


def replay(loaded: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    benchmark = base.r710.runtime.base._r644()._r554()
    loaded.update(
        hs300=benchmark._load_hs300_returns(loaded["service"]),
        equal_weight=benchmark._load_equal_weight_returns(loaded["candidate_panel"]),
    )
    expected = _replay_hashes()
    runs = {}
    for candidate in CANDIDATES:
        module = base.modules()["r710" if candidate == "control" else candidate]
        for window in WINDOWS:
            row = _source_row(candidate, window)
            _, binding = module.execution(loaded, row)
            result = loaded["service"].run(binding["config"], prepared=binding["prepared"])
            if result.error:
                raise RuntimeError(f"R716 replay failed: {candidate}|{window}")
            curve = list(result.equity_curve)
            trades = [
                trade if isinstance(trade, dict) else loaded["service"]._trade_to_dict(trade)
                for trade in result.trades
            ]
            source = expected[(candidate, window)]
            if (
                base.r710.runtime.canonical_sha256(curve) != source["curve_sha256"]
                or base.r710.runtime.canonical_sha256(trades) != source["trades_sha256"]
            ):
                raise RuntimeError(f"R716 replay differs from R714: {candidate}|{window}")
            profile = base.r708.aligned_profile({"curve": curve, "trades": trades}, loaded["hs300"])
            runs[(candidate, window)] = {
                "curve": curve,
                "trades": trades,
                "profile": profile,
                "run_id": source["run_id"],
                "curve_sha256": source["curve_sha256"],
                "trades_sha256": source["trades_sha256"],
            }
    return runs


def _date(value: Any):
    if hasattr(value, "year"):
        return value
    from datetime import date

    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


def _window_paths(run: dict[str, Any]) -> dict[str, Any]:
    trades = run["trades"]
    end = run["profile"]["end"]
    cross_year = 0
    forced_end = 0
    for trade in trades:
        entry, exit_date = _date(trade.get("entry_date")), _date(trade.get("exit_date"))
        if entry is not None and exit_date is not None and entry.year != exit_date.year:
            cross_year += 1
        if str(trade.get("exit_date"))[:10] == str(end)[:10]:
            forced_end += 1
    return {"cross_year_trades": cross_year, "forced_end_exits": forced_end, "trade_count": len(trades)}


def analyse(runs: dict[tuple[str, str], dict[str, Any]]) -> dict[str, Any]:
    comparisons = []
    for candidate in CANDIDATES[1:]:
        rows = []
        for window in WINDOWS:
            control, current = runs[("control", window)], runs[(candidate, window)]
            aligned = r710.prior.r669.align_trade_sets(control["trades"], current["trades"])
            attributed = r710.prior.r669._added_trade_attribution_from_aligned(aligned)
            common_fields = ("symbol", "entry_date", "exit_date", "net_pnl")
            changed = sum(
                any(old.get(field) != new.get(field) for field in common_fields)
                for old, new in aligned["common"]
            )
            union = len(aligned["common"]) + len(aligned["added"]) + len(aligned["removed"])
            overlap = len(aligned["common"]) / union if union else 1.0
            rows.append(
                {
                    "window": window,
                    "control_return": control["profile"]["total_return"],
                    "candidate_return": current["profile"]["total_return"],
                    "candidate_minus_control": current["profile"]["total_return"]
                    - control["profile"]["total_return"],
                    "control_path": _window_paths(control),
                    "candidate_path": _window_paths(current),
                    "common_trades": len(aligned["common"]),
                    "added_trades": len(aligned["added"]),
                    "removed_trades": len(aligned["removed"]),
                    "changed_common_trades": changed,
                    "holding_overlap": overlap,
                    "added_pnl": attributed["added"]["net_pnl"],
                    "removed_pnl": attributed["removed"]["net_pnl"],
                    "net_trade_pnl_delta": attributed["net_pnl_delta"],
                }
            )
        fold_mean = sum(row["candidate_minus_control"] for row in rows[:3]) / 3.0
        control_compounded = 1.0
        candidate_compounded = 1.0
        for row in rows[:3]:
            control_compounded *= 1.0 + row["control_return"]
            candidate_compounded *= 1.0 + row["candidate_return"]
        compounded_delta = candidate_compounded - control_compounded
        continuous = rows[3]["candidate_minus_control"]
        comparisons.append(
            {
                "candidate": candidate,
                "fold_mean_return_delta": fold_mean,
                "fold_compounded_return_delta": compounded_delta,
                "continuous_return_delta": continuous,
                "compounded_minus_continuous": compounded_delta - continuous,
                "rows": rows,
            }
        )
    return {"comparisons": comparisons}


def standard_validation() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "suite_version": "v1",
        "gbm": {"status": "not_applicable", "required": False, "reason": "frozen-source attribution"},
        "parameter_mc": {"status": "fixed_frozen", "reason": "no new selection or parameter search"},
        "artifacts": [],
    }


def _config_digest(loaded: dict[str, Any], candidate: str, window: str) -> str:
    from app.backtest.evidence import json_digest

    module = base.modules()["r710" if candidate == "control" else candidate]
    row = _source_row(candidate, window)
    config = module.execution(loaded, row)[1]["config"]
    strategy = loaded["service"].strategy_engine.get(config.strategy_id)
    effective = loaded["service"]._config_to_dict(config)
    effective["params"] = loaded["service"]._normalize_params(config.params, strategy)
    return json_digest(effective)


def replay_binding() -> list[dict[str, Any]]:
    rows = _replay_hashes()
    return [
        {
            "candidate": candidate,
            "window": window,
            "run_id": rows[(candidate, window)]["run_id"],
            "manifest_sha256": rows[(candidate, window)]["manifest_sha256"],
            "curve_sha256": rows[(candidate, window)]["curve_sha256"],
            "trades_sha256": rows[(candidate, window)]["trades_sha256"],
        }
        for candidate in CANDIDATES
        for window in WINDOWS
    ]


def preregistration_payload(loaded: dict[str, Any]) -> dict[str, Any]:
    plan = base._verified_template()
    plan.update(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        study_scope="research_only",
        runner=RUNNER,
        runner_sha256=base.sha256(ROOT / RUNNER),
        input_hashes={
            **base._data_hashes(),
            **base._code_hashes(),
            "r716_runner_sha256": base.sha256(ROOT / RUNNER),
            "r716_test_sha256": base.sha256(ROOT / "backend/tests/test_research_r716_training_path_attribution.py"),
            "r716_plan_sha256": base.sha256(ROOT / PLAN),
            "r714_preregistration_sha256": base.r710.runtime.verify_sidecar(base.PREREG),
            "r714_result_sha256": base.r710.runtime.verify_sidecar(
                base.PREREG.with_name(base.PREFIX + "_result.json")
            ),
        },
        question="R714 四个候选的分折训练差值与连续训练差值为何不同？",
        hypothesis="分折重置现金和期末结算改变跨年持仓及少数大盈利交易的实现路径；本归因只解释差额，不修改原训练选择。",
        parameters={
            "plan": PLAN,
            "portfolio_binding_required": True,
            "source_results": {
                "r714_result": base.r710.runtime.verify_sidecar(
                    base.PREREG.with_name(base.PREFIX + "_result.json")
                )
            },
            "variants": CANDIDATES,
            "windows": list(WINDOWS),
            "run_budget": {"new": 0, "reuse": 20, "runs": replay_binding()},
            "execution_config_sha256": [
                _config_digest(loaded, candidate, window)
                for candidate in CANDIDATES
                for window in WINDOWS
            ],
            "prepared_matrix_binding": {
                "windows": loaded["prepared_matrix"],
                "score_binding": loaded["score_binding"],
            },
            "runtime_code_binding": loaded["current_runtime_binding"],
            "standard_validation": standard_validation(),
            "bootstrap": base._verified_template()["parameters"]["bootstrap"],
        },
        gates={"known_limits": LIMITS, "formal_chain": {"new_runs": 0, "reuse": 20}, "active_version": None},
        falsification_checks=["任一冻结曲线或交易摘要不能复原则停止解释。"],
        output_policy=base.r710.runtime.output_policy(),
        created_at=datetime.now().astimezone().isoformat(timespec="seconds"),
    )
    return base.r710.prior.ResearchPreregistration.model_validate(plan).model_dump(mode="json")


def report(metrics: dict[str, Any]) -> str:
    lines = ["# R716 分折与连续训练路径归因", "", "只重放 R714 冻结配置；20 条路径的曲线和交易摘要均逐条核对。", "", "|候选|三折均值差|三折复合差|连续训练差|复合差减连续|连续跨年持仓|连续期末结算|", "|---|---:|---:|---:|---:|---:|"]
    for item in metrics["comparisons"]:
        cont = item["rows"][3]["candidate_path"]
        lines.append(f"|{item['candidate'].upper()}|{item['fold_mean_return_delta']:+.2%}|{item['fold_compounded_return_delta']:+.2%}|{item['continuous_return_delta']:+.2%}|{item['compounded_minus_continuous']:+.2%}|{cont['cross_year_trades']}|{cont['forced_end_exits']}|")
    lines.extend(["", "## 限制", "", *["- " + item for item in LIMITS], ""])
    return "\n".join(lines)


def study(loaded: dict[str, Any], frozen: dict[str, Any], digest: str) -> Any:
    runs = replay(loaded)
    metrics = analyse(runs)
    metrics["design"] = frozen["parameters"]
    metrics["runs"] = replay_binding()
    metrics["standard_validation"] = standard_validation()
    result = base.r708.engine.ResearchResultEnvelope(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        runner=RUNNER,
        runner_sha256=frozen["runner_sha256"],
        preregistration_sha256=digest,
        generated_at=datetime.now().astimezone(),
        conclusion="diagnostic_only",
        metrics=metrics,
        gate_results={"new_formal_run_count": 0, "reused_manifest_count": 20, "exact_replays": 20, "active_version": None},
        source_result_hashes=list(frozen["parameters"]["source_results"].values()),
        known_limits=LIMITS,
        negative_knowledge=["分折与连续训练的差值只作路径解释，不用于重新选择候选或改变权重。"],
        output_policy=base.r710.runtime.output_policy(),
    )
    return base.r708.engine.publish_research_artifacts(
        ROOT / "data",
        preregistration_path=PREREG,
        result=result,
        markdown=report(metrics),
        operation=PREFIX + "_published",
    )


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    for action in ("design-check", "freeze-preregistration", "preflight", "run"):
        group.add_argument("--" + action, action="store_true")
    args = parser.parse_args(argv)
    _, loaded, _ = base.load_versions()
    if args.design_check:
        print(json.dumps({"replays": len(replay_binding()), "configs": len(CANDIDATES) * len(WINDOWS)}))
        return
    if args.freeze_preregistration:
        raw = (json.dumps(preregistration_payload(loaded), ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
        base.r710.source.engine._write_immutable(PREREG, raw)
        print(RESEARCH_ID, PREREG)
        return
    frozen = json.loads(PREREG.read_bytes())
    digest = base.r710.runtime.verify_sidecar(PREREG)
    current = preregistration_payload(loaded)
    if {**current, "created_at": frozen["created_at"]} != frozen:
        raise ValueError("R716 binding drift")
    if args.preflight:
        print(RESEARCH_ID, digest, "preflight pass")
        return
    publication = study(loaded, frozen, digest)
    print(publication.ledger_record_id, publication.result_sha256)


if __name__ == "__main__":
    main()
