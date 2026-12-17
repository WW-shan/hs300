#!/usr/bin/env python3
"""R760 tests a fixed 0.75 downweight of 40d low idiosyncratic volatility."""

from __future__ import annotations

import importlib.util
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
import research_r714_financial_correction_replay as baseline  # noqa: E402

RESEARCH_ID = "R760"
PREFIX = "r760_idio_vol_40d_downweight"
RUNNER = "scripts/research_r760_idio_vol_40d_downweight.py"
TEST_FILE = "backend/tests/test_research_r760_idio_vol_40d_downweight.py"
PLAN = "docs/research-audits/2026-12-17-r760-idio-vol-40d-downweight-plan.md"
RESEARCH_PREREGISTRATION = f"data/factor_research/research/{PREFIX}_preregistration.json"
PREREG = ROOT / RESEARCH_PREREGISTRATION
BASELINE_FIELD = "static13_cq"
CANDIDATE = "r760_idio_vol_40d_low_weight_0p75"
WEIGHT = 0.75
TARGET_FACTOR = "ext_alt_hs300_idio_vol_40d_low"
LIMITS = [
    "固定 R630 的 283 只股票；只改变 40 日低特质波动在 13 项核心中的相对权重，不改变现金质量残差权重 0.25。",
    "权重来自 R715 冻结的训练/全期冲突线索：训练支持保留，全期剔除后收益与回撤改善；本轮不根据验证或全期结果回选。",
    "只测试固定 0.75 降权，不扩展权重、方向、状态或窗口网格。",
    "仅做本地历史诊断，不联网、不做定时任务、不加杠杆、不做空、不激活组合、不生成订单。",
]


def _base_module() -> Any:
    path = ROOT / "scripts/research_r753_core_weight_structure.py"
    spec = importlib.util.spec_from_file_location("_r760_r753_base", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("R760 cannot load R753 base")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    module.RESEARCH_ID = RESEARCH_ID
    module.PREFIX = PREFIX
    module.RUNNER = RUNNER
    module.TEST_FILE = TEST_FILE
    module.PLAN = PLAN
    module.RESEARCH_PREREGISTRATION = RESEARCH_PREREGISTRATION
    module.PREREG = PREREG
    module.BASELINE_FIELD = BASELINE_FIELD
    module.WEIGHT = 0.25
    module.LIMITS = LIMITS
    return module


def weight_schemes(module: Any) -> tuple[dict[str, Any], ...]:
    columns = module._core_columns()
    by_factor = {c.removeprefix("_r635_core_rank_"): c for c in columns}
    target = by_factor[TARGET_FACTOR]
    return (
        {"variant": "baseline", "field": BASELINE_FIELD, "weights": {c: 1.0 for c in columns}},
        {
            "variant": "idio_vol_40d_low_weight_0p75",
            "field": CANDIDATE,
            "weights": {c: (WEIGHT if c == target else 1.0) for c in columns},
        },
    )


def _install(module: Any) -> None:
    module._weight_schemes = lambda: weight_schemes(module)

    def run_rows() -> list[dict[str, str]]:
        rows = []
        for scheme in weight_schemes(module):
            for key, row in baseline.formal_rows():
                if key == "control":
                    rows.append({**row, "variant": scheme["variant"], "field": scheme["field"]})
        if len(rows) != 24 or len({(r["variant"], r["window"], r["cost"]) for r in rows}) != 24:
            raise RuntimeError("R760 run grid must contain 2 variants over 12 paths")
        return rows

    module.run_rows = run_rows

    def formal_runs(loaded: dict[str, Any]) -> dict[tuple[str, str, str], dict[str, Any]]:
        benchmark = r710.runtime.base._r644()._r554()
        loaded.update(
            hs300=benchmark._load_hs300_returns(loaded["service"]),
            equal_weight=benchmark._load_equal_weight_returns(loaded["candidate_panel"]),
        )
        output = {}
        for row in run_rows():
            _, engine = module._adapter(row["variant"], row["field"])
            binding = {
                "config": engine._config_for(loaded, row["variant"], row["window"], row["cost"]),
                "prepared": loaded["prepared_by_window"][row["window"]],
                "score_binding": loaded["score_binding"][row["window"]],
            }
            run = engine._formal_run(loaded, row, binding)
            profile = baseline.r708.aligned_profile(run, loaded["hs300"])
            run["metrics"] = {
                "excess_hs300_annual": profile["annualized_excess"],
                "excess_sharpe": profile["excess_sharpe"],
            }
            run["stats"].update(
                total_return=profile["total_return"],
                annual_return=profile["annualized_return"],
                max_drawdown=profile["max_drawdown"],
            )
            run["profile"] = profile
            run["source"] = f"R760 {row['variant']}"
            output[(row["variant"], row["window"], row["cost"])] = run
        if len(output) != 24:
            raise RuntimeError("R760 formal run grid incomplete")
        return output

    module.formal_runs = formal_runs

    def analyse(runs: dict[tuple[str, str, str], dict[str, Any]]):
        base = {
            (window, cost): runs[("baseline", window, cost)]
            for window in {r["window"] for r in run_rows()}
            for cost in {r["cost"] for r in run_rows() if r["window"] == window}
        }
        comparisons, details_all = [], []
        for scheme in weight_schemes(module)[1:]:
            rows = []
            for row in [r for r in run_rows() if r["variant"] == scheme["variant"]]:
                current = runs[(scheme["variant"], row["window"], row["cost"])]
                control = base[(row["window"], row["cost"])]
                change_count, details = r710.trade_changes(current, control["trades"], current["trades"])
                rows.append({
                    "window": row["window"],
                    "cost": row["cost"],
                    "delta": r710.profile_delta(control["profile"], current["profile"]),
                    "trade_changes": change_count,
                })
                details_all.extend(details)
            comparisons.append({"variant": scheme["variant"], "kind": "fixed_weight", "rows": rows})
        return {
            "baseline": [{"window": k[0], "cost": k[1], "profile": v["profile"]} for k, v in base.items()],
            "comparisons": comparisons,
        }, [(PREFIX + "_trade_changes.csv", r710.trade_csv(details_all))]

    module.analyse = analyse

    def standard_validation() -> dict[str, Any]:
        return {
            "schema_version": 1,
            "suite_version": "v1",
            "gbm": {"status": "not_applicable", "required": False, "reason": "fixed historical weight structure"},
            "parameter_mc": {"status": "fixed_frozen", "reason": "one fixed 0.75 downweight; no parameter search or selection"},
            "artifacts": [],
        }

    module.standard_validation = standard_validation

    def preregistration_payload(loaded: dict[str, Any], diagnostics: dict[str, Any]) -> dict[str, Any]:
        configs = [
            {
                "variant": row["variant"],
                "window": row["window"],
                "cost": row["cost"],
                "config_sha256": module._config_digest(
                    loaded, module._adapter(row["variant"], row["field"])[1], row
                ),
            }
            for row in run_rows()
        ]
        plan = baseline._verified_template()
        plan.update(
            research_id=RESEARCH_ID,
            research_type="diagnostic_simulation",
            study_scope="research_only",
            runner=RUNNER,
            runner_sha256=baseline.sha256(ROOT / RUNNER),
            input_hashes={
                **baseline._data_hashes(),
                **baseline._code_hashes(),
                "r760_runner_sha256": baseline.sha256(ROOT / RUNNER),
                "r760_test_sha256": baseline.sha256(ROOT / TEST_FILE),
                "r760_plan_sha256": baseline.sha256(ROOT / PLAN),
                "r715_result_sha256": baseline.r710.runtime.verify_sidecar(
                    ROOT / "data/factor_research/research/r715_core_factor_ablation_result.json"
                ),
                "r714_preregistration_sha256": baseline.r710.runtime.verify_sidecar(baseline.PREREG),
                "r714_result_sha256": baseline.r710.runtime.verify_sidecar(
                    baseline.PREREG.with_name(baseline.PREFIX + "_result.json")
                ),
            },
            question="R715 的 40 日低特质波动全期负贡献线索，是否支持把其核心权重固定降到 0.75？",
            hypothesis="该因子训练期支持保留、全期剔除后收益和回撤均改善，固定降权可能在保留部分信息的同时减少其风险预算占用；不按验证或全期结果回选。",
            parameters={
                "plan": PLAN,
                "portfolio_binding_required": True,
                "source_results": {
                    "r714_result": baseline.r710.runtime.verify_sidecar(
                        baseline.PREREG.with_name(baseline.PREFIX + "_result.json")
                    )
                },
                "control_variant": "baseline",
                "candidate_binding": {
                    "idio_vol_40d_low_weight_0p75": {
                        "score_field": CANDIDATE,
                        "weights": weight_schemes(module)[1]["weights"],
                    }
                },
                "windows": baseline.r710.runtime.ALL_WINDOWS,
                "run_budget": {"new": 24, "reuse": 0, "runs": run_rows()},
                "execution_config_sha256": configs,
                "score_diagnostics": diagnostics,
                "score_fingerprint": diagnostics["score_fingerprint"],
                "prepared_matrix_binding": {
                    "windows": loaded["prepared_matrix"],
                    "score_binding": loaded["score_binding"],
                },
                "runtime_code_binding": loaded["current_runtime_binding"],
                "selection_protocol": {
                    "scope": "train_f1_f2_f3_2x_delta_vs_baseline",
                    "candidate_order": ["idio_vol_40d_low_weight_0p75"],
                    "validation_used_for_selection": False,
                    "recent_used_for_selection": False,
                    "weights_frozen_before_return": True,
                    "no_grid_search": True,
                },
                "standard_validation": standard_validation(),
                "bootstrap": baseline._verified_template()["parameters"]["bootstrap"],
            },
            gates={
                "known_limits": LIMITS,
                "formal_chain": {"new_runs": 24, "reuse": 0},
                "active_version": None,
                "selection": {"no_grid_search": True, "train_evidence_only": True},
            },
            falsification_checks=[
                "权重方案仅来自 R715 冻结贡献线索，验证期、近期和全期不参与方案选择。",
                "基准必须能由 13 项核心等权及现金质量残差重建。",
                "不因全期或验证结果事后修改权重或增加方案。",
            ],
            output_policy=baseline.r710.runtime.output_policy(),
            created_at=datetime.now().astimezone().isoformat(timespec="seconds"),
        )
        return baseline.r710.prior.ResearchPreregistration.model_validate(plan).model_dump(mode="json")

    module.preregistration_payload = preregistration_payload

    def report(metrics: dict[str, Any]) -> str:
        lines = [
            "# R760 40 日低特质波动固定降权",
            "",
            "仅把 `ext_alt_hs300_idio_vol_40d_low` 的核心权重从 1.0 固定降到 0.75，其余核心保持等权，现金质量残差权重仍为 0.25。共 24 条正式路径，不按验证或全期回选。",
            "",
            "|方案|窗口|成本|年化差|超额差|回撤差|Sharpe差|",
            "|---|---|---|---:|---:|---:|---:|",
        ]
        for item in metrics["comparisons"]:
            for row in item["rows"]:
                d = row["delta"]
                lines.append(
                    f"|{item['variant']}|{row['window']}|{row['cost']}|"
                    f"{d['annualized_return']:+.2%}|{d['annualized_excess']:+.2%}|"
                    f"{d['max_drawdown']:+.2%}|{d['sharpe']:+.2f}|"
                )
        lines.extend(["", "## 限制", "", *["- " + x for x in LIMITS], ""])
        return "\n".join(lines)

    module.report = report

    def study(loaded: dict[str, Any], diagnostics: dict[str, Any], frozen: dict[str, Any], digest: str) -> Any:
        runs = module.formal_runs(loaded)
        metrics, attachments = module.analyse(runs)
        metrics["design"] = frozen["parameters"]
        metrics["score_diagnostics"] = diagnostics
        metrics["runs"] = [
            {
                **row,
                **{
                    key: runs[(row["variant"], row["window"], row["cost"])][key]
                    for key in ("run_id", "manifest_path", "manifest_sha256", "formal_evidence", "profile")
                },
                "curve_sha256": baseline.r710.runtime.canonical_sha256(
                    runs[(row["variant"], row["window"], row["cost"])]["curve"]
                ),
                "trades_sha256": baseline.r710.runtime.canonical_sha256(
                    runs[(row["variant"], row["window"], row["cost"])]["trades"]
                ),
            }
            for row in run_rows()
        ]
        metrics["standard_validation"] = standard_validation()
        result = baseline.r708.engine.ResearchResultEnvelope(
            research_id=RESEARCH_ID,
            research_type="diagnostic_simulation",
            runner=RUNNER,
            runner_sha256=frozen["runner_sha256"],
            preregistration_sha256=digest,
            generated_at=datetime.now().astimezone(),
            conclusion="diagnostic_only",
            metrics=metrics,
            gate_results={"new_formal_run_count": 24, "active_version": None, "selection": None},
            source_result_hashes=list(frozen["parameters"]["source_results"].values()),
            known_limits=LIMITS,
            negative_knowledge=["固定 0.75 降权未入选时保留为历史负知识，不追加权重网格。"],
            output_policy=baseline.r710.runtime.output_policy(),
        )
        return baseline.r708.engine.publish_research_artifacts(
            ROOT / "data",
            preregistration_path=module.PREREG,
            result=result,
            markdown=module.report(metrics),
            operation=PREFIX + "_published",
            attachments=attachments,
        )

    module.study = study


def main(argv: list[str] | None = None) -> None:
    import argparse

    module = _base_module()
    _install(module)
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    for action in ("design-check", "freeze-preregistration", "preflight", "run"):
        group.add_argument("--" + action, action="store_true")
    args = parser.parse_args(argv)
    loaded, diagnostics = module.build_scores()
    if args.design_check:
        print(json.dumps({"variants": 2, "runs": len(module.run_rows()), "score_fingerprint": diagnostics["score_fingerprint"]}, ensure_ascii=False))
        return
    if args.freeze_preregistration:
        payload = module.preregistration_payload(loaded, diagnostics)
        raw = (json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()
        baseline.r710.source.engine._write_immutable(PREREG, raw)
        print(RESEARCH_ID, PREREG)
        return
    frozen = json.loads(PREREG.read_bytes())
    digest = baseline.r710.runtime.verify_sidecar(PREREG)
    current = module.preregistration_payload(loaded, diagnostics)
    if {**current, "created_at": frozen["created_at"]} != frozen:
        raise ValueError("R760 binding drift")
    if args.preflight:
        print(RESEARCH_ID, digest, "preflight pass")
        return
    publication = module.study(loaded, diagnostics, frozen, digest)
    print(publication.ledger_record_id, publication.result_sha256)


if __name__ == "__main__":
    main()
