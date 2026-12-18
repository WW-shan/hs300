#!/usr/bin/env python3
"""R807 remeasures R714's control/candidates under current shared code.

Old R714 results are retained as published references only. R807 never replays
the old curve/trades, because the shared filtering fix intentionally changes
entry signals. Formal runs are available only after a frozen R807 preregistration.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
for d in (ROOT / "scripts", ROOT / "backend"):
    if str(d) not in sys.path:
        sys.path.insert(0, str(d))
import research_r714_financial_correction_replay as r714  # noqa: E402

OLD = ROOT / "data/factor_research/research/r714_financial_correction_replay_preregistration.json"
OLD_SHA = OLD.with_name(OLD.name + ".sha256")
RESEARCH_ID = "R807"
RUNNER = "scripts/research_r807_corrected_r714_replay.py"
PREREG = ROOT / "data/factor_research/research/r807_corrected_r714_replay_preregistration.json"
PLAN = "docs/research-audits/2026-12-19-r807-corrected-r714-replay-plan.md"
UPSTREAM_PLAN = "docs/research-audits/2026-12-15-stage05-financial-replay-plan.md"


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def load_old() -> tuple[dict[str, Any], str]:
    digest = sha256(OLD)
    parts = OLD_SHA.read_text().split()
    if len(parts) < 1 or parts[0] != digest:
        raise ValueError("R714 prereg sidecar mismatch")
    payload = json.loads(OLD.read_bytes())
    r714.r710.prior.ResearchPreregistration.model_validate(payload)
    return payload, digest


def load_published_r714_result() -> tuple[dict[str, Any], str]:
    path = ROOT / "data/factor_research/research/r714_financial_correction_replay_result.json"
    digest, result = r714._verified_json(path)
    _prereg, prereg_sha = load_old()
    if result.get("preregistration_sha256") != prereg_sha:
        raise ValueError("published R714 result does not bind the verified preregistration")
    return result, digest


def current_runtime() -> dict[str, Any]:
    runtime = r714.r710.runtime.runtime_version()
    return {
        "code_sha256": runtime["code_sha256"],
        "files": runtime.get("code_files", {}),
        "application": runtime.get("application"),
        "python": runtime.get("python"),
        "polars": runtime.get("polars"),
        "numpy": runtime.get("numpy"),
        "measured_before_any_return_run": True,
    }


def current_versions() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    # R714 loading reconstructs local factor scores and prepared matrices only;
    # keep matrix cache mutations inside the existing disposable R805 scope.
    from preflight_r805_member_prefix import scoped_matrix_cache

    with scoped_matrix_cache(), frozen_r630_member_scope():
        return r714.load_versions()


def frozen_r630_members() -> dict[str, Any]:
    """Rebuild R630's fixed input universe from its hash-verified frozen table."""
    from preflight_r806_r630_signal_impact import verify_r630_dependency

    verify_r630_dependency(ROOT)
    path = ROOT / "data/factor_research/research/r630_fixed_current_universe_evaluation_result.json"
    result = json.loads(path.read_bytes())
    universe = result["metrics"]["universe"]
    table = universe["coverage_table"]
    names = {str(row["symbol"]): str(row["name"]) for row in table}
    current = copy.deepcopy(universe["current_members"])
    current["symbols"] = sorted(names)
    current["names"] = names
    return current


def frozen_r630_universe() -> dict[str, Any]:
    from preflight_r806_r630_signal_impact import verify_r630_dependency

    verify_r630_dependency(ROOT)
    result = json.loads(
        (ROOT / "data/factor_research/research/r630_fixed_current_universe_evaluation_result.json").read_bytes()
    )
    universe = copy.deepcopy(result["metrics"]["universe"])
    if len(universe.get("selected_symbols", [])) != 283:
        raise ValueError("R630 frozen selected universe is not 283 symbols")
    return universe


def r630_dependency() -> dict[str, Any]:
    from preflight_r806_r630_signal_impact import verify_r630_dependency

    return verify_r630_dependency(ROOT)


def _current_r714_payload(old_loaded: dict[str, Any], new_loaded: dict[str, Any]) -> dict[str, Any]:
    """Rebuild R714 input bindings against the R630-frozen membership snapshot."""
    original_template = r714._verified_template
    r630_dependency()
    current_members = frozen_r630_members()

    def template() -> dict[str, Any]:
        value = copy.deepcopy(original_template())
        value["input_hashes"]["current_members"] = current_members["sha256"]
        return value

    with patch.object(r714, "_verified_template", new=template):
        return r714.preregistration_payload(old_loaded, new_loaded)


def frozen_r630_member_scope():
    import research_r630_fixed_current_universe_evaluation as r630

    frozen = frozen_r630_members()
    universe = frozen_r630_universe()
    return patch.multiple(
        r630,
        load_current_members=lambda root=ROOT: copy.deepcopy(frozen),
        build_fixed_universe=lambda root=ROOT: copy.deepcopy(universe),
    )


def convert_payload(source: dict[str, Any], old_sha: str) -> dict[str, Any]:
    out = copy.deepcopy(source)
    _prior_result, prior_result_sha = load_published_r714_result()
    r630 = r630_dependency()
    out.update(
        research_id=RESEARCH_ID,
        runner=RUNNER,
        runner_sha256=sha256(ROOT / RUNNER),
    )
    out["question"] = (
        "共享市值过滤与执行路径修复后，按当前本地数据和代码重建 R714 对照及四候选并测量收益影响。"
    )
    out["hypothesis"] = "共享修复可能改变评分、入场与成本后收益，方向不预设。"
    out["parameters"].pop("old_replay_binding", None)
    out["parameters"]["plan"] = PLAN
    out["parameters"]["published_baseline_reference"] = {
        "source_r714_preregistration_sha256": old_sha,
        "source_r714_result_sha256": prior_result_sha,
        "results": copy.deepcopy(source["parameters"].get("source_results", {})),
        "use": "historical published baseline only; do not replay frozen old curves or require old trade-summary identity",
    }
    out["parameters"]["old_curve_replay_required"] = False
    out["parameters"]["corrected_shared_logic"] = [
        "market_cap and float_cap use raw_close",
        "missing or invalid price/shares fail closed",
        "current runtime and prepared matrices are rebuilt from local data",
    ]
    out["input_hashes"]["source_r714_preregistration_sha256"] = old_sha
    out["input_hashes"]["source_r714_result_sha256"] = prior_result_sha
    out["input_hashes"]["source_r630_preregistration_sha256"] = r630["preregistration_sha256"]
    out["input_hashes"]["source_r630_result_sha256"] = r630["result_sha256"]
    out["parameters"]["fixed_universe_binding"] = {
        **r630["snapshot"],
        "current_member_source_sha256": frozen_r630_members()["sha256"],
    }
    out["input_hashes"].pop(UPSTREAM_PLAN, None)
    out["input_hashes"][PLAN] = sha256(ROOT / PLAN)
    out["gates"]["execution_enabled"] = False
    out["gates"]["active_version"] = None
    out["gates"]["run_status"] = "design_only_not_run"
    checks = list(out.get("falsification_checks", []))
    checks = [
        "不执行旧曲线或旧交易摘要重播；旧结果仅为已发布历史参照。",
        *[x for x in checks if "旧配置或旧交易摘要" not in x],
    ]
    out["falsification_checks"] = checks
    return r714.r710.prior.ResearchPreregistration.model_validate(out).model_dump(mode="json")


def payload() -> dict[str, Any]:
    old_loaded, new_loaded, _diagnostics = current_versions()
    source = _current_r714_payload(old_loaded, new_loaded)
    _old, old_sha = load_old()
    return convert_payload(source, old_sha)


def design_check() -> dict[str, Any]:
    p = payload()
    r714.r710.prior.ResearchPreregistration.model_validate(p)
    return {
        "research_id": RESEARCH_ID,
        "schema_valid": True,
        "source_r714_preregistration_sha256": p["parameters"]["published_baseline_reference"]["source_r714_preregistration_sha256"],
        "planned_runs": p["gates"]["formal_chain"]["new_runs"],
        "execution_enabled": False,
    }


def freeze() -> None:
    raw = (json.dumps(payload(), ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
    r714.r710.source.engine._write_immutable(PREREG, raw)


def _verify_frozen() -> tuple[dict[str, Any], str]:
    digest = r714.r710.runtime.verify_sidecar(PREREG)
    frozen = json.loads(PREREG.read_bytes())
    current = payload()
    current["created_at"] = frozen["created_at"]
    if current != frozen:
        raise ValueError("R807 preregistration binding drift")
    return frozen, digest


def analyze_current_runs(
    runs: dict[tuple[str, str, str, str], dict[str, Any]], frozen: dict[str, Any]
) -> tuple[dict[str, Any], list[tuple[str, bytes]]]:
    """Analyze only current control/candidate paths; never invent an old run."""
    modules = r714.modules()
    controls = {
        (row["window"], row["cost"]): runs[("control", row["variant"], row["window"], row["cost"])]
        for row in modules["r710"].run_rows()
        if row["variant"] == modules["r710"].CONTROL
    }
    selections: dict[str, Any] = {}
    confirmations: dict[str, Any] = {}
    pair_deltas: dict[str, list[dict[str, Any]]] = {}
    receipts: dict[str, dict[str, Any]] = {}
    attachments: list[tuple[str, bytes]] = []
    for key, module in modules.items():
        pair: dict[str, dict[str, Any]] = {}
        for row in module.run_rows():
            run = controls[(row["window"], row["cost"])] if row["variant"] == module.CONTROL else runs[(key, row["variant"], row["window"], row["cost"])]
            pair[f"{row['variant']}|{row['window']}|{row['cost']}"] = run
        point = module.engine.aggregate_fold_point(pair)
        selected = module.adapter.select_candidate_increment(point)
        selections[key] = selected
        confirmations[key] = module.engine.validation_confirmation(selected, pair)
        pair_deltas[key] = [
            {
                "window": row["window"],
                "cost": row["cost"],
                "delta_vs_current_control": r714._profile_delta(
                    controls[(row["window"], row["cost"])]["profile"],
                    runs[(key, row["variant"], row["window"], row["cost"])]["profile"],
                ),
            }
            for row in module.run_rows()
            if row["variant"] == module.CANDIDATE
        ]
        adapter = r714.r708.history._private_adapter()
        adapter.PREFIX = f"{RESEARCH_ID}_{key}"
        adapter.VARIANTS = module.engine.VARIANTS
        adapter.engine = module.engine
        adapter.selection_protocol = module.selection_protocol
        receipt, extras = adapter._analysis(pair, selected)
        receipts[key] = receipt
        attachments.extend(extras)

    prior_result, prior_sha = load_published_r714_result()
    expected_prior_sha = frozen["parameters"]["published_baseline_reference"]["source_r714_result_sha256"]
    if prior_sha != expected_prior_sha:
        raise ValueError("published R714 baseline result changed after R807 preregistration")
    prior_runs = prior_result.get("metrics", {}).get("runs", [])
    prior_by_key = {
        (row["candidate"], row["variant"], row["window"], row["cost"]): row
        for row in prior_runs
    }
    profile_deltas = []
    for key, row in r714.formal_rows():
        new = runs[(key, row["variant"], row["window"], row["cost"])]
        old = prior_by_key.get((key, row["variant"], row["window"], row["cost"]))
        if old is None or "profile" not in old:
            raise ValueError("published R714 baseline profile missing for a frozen path")
        profile_deltas.append({
            "candidate": key, "variant": row["variant"], "window": row["window"], "cost": row["cost"],
            "published_r714_profile": old["profile"], "current_profile": new["profile"],
            "delta_vs_published_r714": r714._profile_delta(old["profile"], new["profile"]),
        })

    metrics = {
        "design": frozen["parameters"],
        "score_diagnostics": frozen["parameters"].get("score_diagnostics"),
        "published_r714_baseline": {"result_sha256": prior_sha, "use": "historical reference only; no old replay"},
        "current_control": {"variant": r714.CONTROL, "full_2x": controls[("full", "2x")]["profile"]},
        "profile_deltas_vs_published_r714": profile_deltas,
        "pair_deltas_vs_current_control": pair_deltas,
        "selections": selections,
        "validation_confirmation": confirmations,
        "standard_validation": r714._combine_standard_validation(receipts),
        "standard_validation_candidates": receipts,
        "runs": [
            {"candidate": key, **{name: run[name] for name in ("run_id", "manifest_path", "manifest_sha256", "formal_evidence", "profile")},
             "variant": row["variant"], "window": row["window"], "cost": row["cost"]}
            for key, row in r714.formal_rows()
            for run in [runs[(key, row["variant"], row["window"], row["cost"])] ]
        ],
    }
    return metrics, attachments


def _report(metrics: dict[str, Any]) -> str:
    lines = ["# R807 共享修复后 R714 对照与候选重测", "",
             "旧 R714 结果仅作为已发布历史参照；本轮不重放旧曲线/交易，不要求旧哈希复现。", "",
             f"R714 历史结果 SHA-256：`{metrics['published_r714_baseline']['result_sha256']}`。", "",
             "## 当前候选选择与验证", "", "| 候选 | 训练处置 | 验证状态 |", "|---|---|---|"]
    for key in sorted(metrics["selections"]):
        sel = metrics["selections"][key]
        val = metrics["validation_confirmation"][key]
        lines.append(f"| {key} | {sel.get('selected_variant')} / {sel.get('selection_eligible')} | {val.get('status')} / {val.get('validation_confirmed')} |")
    lines.extend(["", "收益与风险变化按 `profile_deltas_vs_published_r714` 逐路径披露；训练/验证选择只按冻结的原规则相对当前控制计算。", ""])
    return "\n".join(lines)


def run() -> Any:
    frozen, digest = _verify_frozen()
    result_path = PREREG.with_name("r807_corrected_r714_replay_result.json")
    attempt_path = PREREG.with_name("r807_corrected_r714_replay_attempt.json")
    if result_path.exists() or attempt_path.exists():
        raise FileExistsError("R807 already has a result or attempt")
    from preflight_r805_member_prefix import scoped_matrix_cache
    with scoped_matrix_cache(), frozen_r630_member_scope():
        old_loaded, new_loaded, _diagnostics = r714.load_versions()
        current = _current_r714_payload(old_loaded, new_loaded)
        expected = convert_payload(current, load_old()[1])
        expected["created_at"] = frozen["created_at"]
        if expected != frozen:
            raise ValueError("R807 input/runtime/design drift after frozen preflight")
        runs = r714.run_new(new_loaded)
        metrics, attachments = analyze_current_runs(runs, frozen)
        result = r714.r708.engine.ResearchResultEnvelope(
            research_id=RESEARCH_ID, research_type=r714.RESEARCH_TYPE, runner=RUNNER,
            runner_sha256=frozen["runner_sha256"], preregistration_sha256=digest,
            generated_at=datetime.now().astimezone(), conclusion="diagnostic_only", metrics=metrics,
            gate_results={"new_formal_run_count": 60, "exact_old_replays": 0,
                          "published_old_result_used_as_reference_only": True,
                          "current_control_variant": r714.CONTROL, "active_version": None,
                          "selected": {k: v.get("selected_variant") for k,v in metrics["selections"].items()},
                          "validation_confirmed": {k:v.get("validation_confirmed") for k,v in metrics["validation_confirmation"].items()}},
            source_result_hashes=[*frozen["parameters"]["source_results"].values(), metrics["published_r714_baseline"]["result_sha256"]],
            known_limits=r714.LIMITS,
            negative_knowledge=["共享过滤变化可能改变入场信号；旧结果只作历史参照，所有验证/近期窗口均曾被研究使用。"],
            output_policy=r714.r710.runtime.output_policy(),
        )
        publication = r714.r708.engine.publish_research_artifacts(
            ROOT / "data", preregistration_path=PREREG, result=result, markdown=_report(metrics),
            operation="r807_corrected_r714_replay_published", attachments=attachments,
        )
        return publication


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--design-check", action="store_true")
    ap.add_argument("--schema-preflight", action="store_true")
    ap.add_argument("--freeze-preregistration", action="store_true")
    ap.add_argument("--preflight", action="store_true")
    ap.add_argument("--run", action="store_true")
    args = ap.parse_args(argv)
    if args.freeze_preregistration:
        freeze()
        print(str(PREREG))
        return 0
    if args.preflight:
        _frozen, digest = _verify_frozen()
        print(f"{RESEARCH_ID} {digest} preflight pass")
        return 0
    if args.run:
        publication = run()
        print(publication.ledger_record_id, publication.result_sha256)
        return 0
    if not (args.design_check or args.schema_preflight):
        ap.error("choose --design-check, --schema-preflight, --preflight, --freeze-preregistration, or --run")
    print(json.dumps(design_check(), ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
