#!/usr/bin/env python3
"""Publish R662's frozen experiment from its saved formal evidence.

This is the publication/recovery adapter, not a new factor experiment.  R662's
grid and original R662A/R662B recovery inputs are immutable.  This adapter only
restores typed configs, deterministically replays those exact configurations,
checks every saved summary and trade count, and publishes the corrected report.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

import research_r662_incremental_factor_injection as base  # noqa: E402
import research_r662b_incremental_factor_recovery as recovery  # noqa: E402

RESEARCH_ID = "R662R"
RUNNER = "scripts/research_r662_final_recovery.py"
PREREGISTRATION = (
    "data/factor_research/research/r662r_recovery_preregistration.json"
)
RESULT = ROOT / "data/factor_research/research/r662r_recovery_result.json"
MARKDOWN = RESULT.with_suffix(".md")
ATTEMPT = ROOT / "data/factor_research/research/r662r_attempt1_failure.json"
SOURCE_R662 = "data/factor_research/research/r662_incremental_factor_injection_preregistration.json"
SOURCE_R662A = "data/factor_research/research/r662a_incremental_factor_recovery_preregistration.json"
SOURCE_R662B = "data/factor_research/research/r662b_incremental_factor_recovery_preregistration.json"


def _load_source(path: str) -> dict[str, Any]:
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def _preregistration() -> dict[str, Any]:
    original = _load_source(SOURCE_R662)
    prior_a = _load_source(SOURCE_R662A)
    prior_b = _load_source(SOURCE_R662B)
    for key in ("selection_protocol", "validation_policy", "coverage_policy", "score", "execution"):
        if original["parameters"][key] != prior_a["parameters"][key] or original["parameters"][key] != prior_b["parameters"][key]:
            raise RuntimeError(f"R662R source design differs: {key}")
    records = recovery.recovery_manifest_records(ROOT)
    assert len(records) == 84
    original_records = prior_a["parameters"]["recovery_binding"]["manifest_records"]
    if records != original_records:
        raise RuntimeError("R662R original manifest identities changed")
    original_hashes = original["input_hashes"]
    payload = {
        **original,
        "research_id": RESEARCH_ID,
        "runner": RUNNER,
        "runner_sha256": base.sha256(Path(__file__).resolve()),
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "question": (
            "能否在完全不改变 R662 的冻结因子、权重、窗口、成本和选择口径下，"
            "从保存的 84 条正式 manifest 恢复曲线并修正报告发布，而不执行新的收益实验？"
        ),
        "hypothesis": (
            "若原 manifest 与 frozen prepared matrix 一一对应，且 typed-config replay "
            "与所有原始摘要及成交数完全一致，则恢复是同一实验的发布修正，不是新搜索。"
        ),
        "input_hashes": {
            **original_hashes,
            "r662_original_preregistration_sha256": base.verify_sidecar(ROOT / SOURCE_R662),
            "r662_original_runner_sha256": base.sha256(ROOT / base.RUNNER),
            "r662a_recovery_preregistration_sha256": base.verify_sidecar(ROOT / SOURCE_R662A),
            "r662a_recovery_runner_sha256": base.sha256(ROOT / recovery.RUNNER.replace("r662b", "r662a")),
            "r662b_recovery_preregistration_sha256": base.verify_sidecar(ROOT / SOURCE_R662B),
            "r662r_saved_manifest_set_sha256": base.canonical_sha256(records),
            "r662r_recovery_adapter_sha256": base.sha256(Path(__file__).resolve()),
        },
        "parameters": {
            **original["parameters"],
            "recovery_binding": {
                "original_research_id": "R662",
                "predecessor_research_ids": ["R662A", "R662B"],
                "original_preregistration": SOURCE_R662,
                "original_preregistration_sha256": base.verify_sidecar(ROOT / SOURCE_R662),
                "original_runner_sha256": base.sha256(ROOT / base.RUNNER),
                "new_formal_runs_reused": 84,
                "base_formal_runs_reused": 12,
                "new_return_runs_executed": 0,
                "nonevidence_replay_runs": 96,
                "excluded_nonevidence_diagnostic_run_id": recovery.NON_EVIDENCE_DIAGNOSTIC_RUN_ID,
                "manifest_records": records,
                "manifest_set_sha256": base.canonical_sha256(records),
                "typed_config_correction": "manifest config dictionary -> StrategyBacktestConfig",
                "markdown_correction": "metrics.run_budget.counts -> metrics.run_budget",
                "frozen_design_unchanged": True,
                "one_real_replay_preflight": {
                    "run_id": "20596638f4",
                    "stats_match": True,
                    "trade_count_match": True,
                    "prepared_signature_match": True,
                    "new_formal_run_created": False,
                },
            },
            "engineering_failure_chain": {
                "r662": json.loads((ROOT / "data/factor_research/research/r662_attempt1_failure.json").read_text()),
                "r662a": json.loads((ROOT / "data/factor_research/research/r662a_attempt1_failure.json").read_text()),
                "r662b": {
                    "status": "attempt_1_failed_before_result_publication",
                    "failed_stage": "preflight_runner_hash_after_typed_config_amendment",
                    "preregistration": SOURCE_R662B,
                    "preregistration_sha256": base.verify_sidecar(ROOT / SOURCE_R662B),
                    "result_published": False,
                    "detail": "the first R662B preregistration remained immutable; the publication adapter binds its successor runner separately",
                },
            },
        },
        "gates": {
            **original["gates"],
            "known_limits": _known_limits(),
            "recovery_policy": "same frozen experiment; typed replay only; no new return run or reselection",
        },
        "falsification_checks": [
            *original["falsification_checks"],
            "all 84 saved original manifests bind exactly once to the frozen new-run grid",
            "nonevidence diagnostic b1fa2def05 is excluded",
            "typed StrategyBacktestConfig restoration preserves prepared signature",
            "every original summary and trade count matches deterministic replay",
            "new_return_runs_executed=0; no new factor, weight, direction or validation selection",
        ],
    }
    return base.ResearchPreregistration.model_validate(payload).model_dump(mode="json")


def _known_limits() -> list[str]:
    return [
        *recovery.known_limits(),
        "R662R is a publication/recovery adapter, not a new alpha experiment or independent OOS.",
        "The R662A typed-config failure and the immutable first R662B preflight failure remain negative engineering knowledge; neither produced a result.",
        "All return evidence comes from the original R662 84 manifests plus the original 12 base records; no new formal return run is generated.",
    ]


def freeze() -> None:
    recovery._write_immutable(ROOT / PREREGISTRATION, _preregistration())


def _verify() -> dict[str, Any]:
    prereg = base.ResearchPreregistration.model_validate_json((ROOT / PREREGISTRATION).read_bytes())
    if prereg.runner_sha256 != base.sha256(Path(__file__).resolve()):
        raise RuntimeError("R662R adapter differs from frozen recovery preregistration")
    original = _load_source(SOURCE_R662)
    for key in ("selection_protocol", "validation_policy", "coverage_policy", "score", "execution"):
        if prereg.parameters[key] != original["parameters"][key]:
            raise RuntimeError(f"R662R frozen design changed: {key}")
    records = recovery.recovery_manifest_records(ROOT)
    if records != prereg.parameters["recovery_binding"]["manifest_records"]:
        raise RuntimeError("R662R saved manifest grid changed")
    binding = base._verify_binding(ROOT, with_prepared=True)
    if binding["preregistration_sha256"] != base.verify_sidecar(ROOT / SOURCE_R662):
        raise RuntimeError("R662 original preregistration changed")
    return {
        **binding,
        "r662r_preregistration_sha256": base.verify_sidecar(ROOT / PREREGISTRATION),
        "recovery": prereg.parameters["recovery_binding"],
    }


def preflight() -> dict[str, Any]:
    binding = _verify()
    return {
        "research_id": RESEARCH_ID,
        "status": "pass",
        "preregistration_sha256": binding["r662r_preregistration_sha256"],
        "saved_original_formal_runs": 84,
        "base_reused_runs": 12,
        "new_return_runs_executed": 0,
        "replay_runs": 96,
        "frozen_design_unchanged": True,
        "output_policy": base.output_policy(),
    }


def publish() -> dict[str, Any]:
    binding = _verify()
    loaded = binding["prepared"]
    run_binding = {**loaded, "root": ROOT, "source_binding": binding["source_binding"]}
    runs: dict[str, dict[str, Any]] = {}
    for index, record in enumerate(binding["recovery"]["manifest_records"], start=1):
        print(f"R662R: replaying saved {index}/84 {record['key']}", flush=True)
        runs[record["key"]] = recovery._replay_one(run_binding, record)
    base_runs = base.replay_reused_curves(run_binding)
    all_runs = {**base_runs, **runs}
    if len(all_runs) != 96:
        raise RuntimeError("R662R evidence count changed")
    hs300 = base._r644()._r554()._load_hs300_returns(loaded["service"])
    selection, selection_details = base.train_only_selection(all_runs)
    validation = base.validation_confirmation(selection, all_runs)
    performance = base.performance_analysis(all_runs, hs300, loaded["runtime_fixed"]["industries"])
    standard_validation = base.standard_validation_analysis(all_runs, selection, validation)
    dispositions = base.dispositions(selection, validation, performance, loaded["score_diagnostics"])
    all_replays_exact = all(
        all(bool(value) for value in (run.get("replay_checks") or {}).values())
        for run in all_runs.values()
    )
    if not all_replays_exact:
        raise RuntimeError("R662R replay checks failed")
    metrics = {
        "candidates": loaded["candidate_binding"],
        "score": base.score_contract(),
        "score_diagnostics": loaded["score_diagnostics"],
        "selection": selection,
        "selection_details": selection_details,
        "validation_confirmation": validation,
        "risk_return": performance,
        "dispositions": dispositions,
        "standard_validation": standard_validation,
        "run_budget": base.run_plan()["counts"],
        "recovery_binding": binding["recovery"],
        "runs": [base._public_run(all_runs[key]) for key in sorted(all_runs)],
    }
    status_counts: dict[str, int] = {}
    for row in dispositions:
        status_counts[row["status"]] = status_counts.get(row["status"], 0) + 1
    gate_results = {
        "active_version": None,
        "new_formal_run_count": 84,
        "new_return_runs_executed": 0,
        "reused_evidence_run_count": 12,
        "published_evidence_records": 96,
        "replay_count": 96,
        "all_replays_exact": all_replays_exact,
        "selected_variant": selection["selected_variant"],
        "selection_policy": selection["selection_policy"],
        "return_pareto_frontier": selection["return_pareto_frontier"],
        "validation_confirmation": validation,
        "disposition_status_counts": status_counts,
        "candidate_coverage": loaded["candidate_coverage"],
        "score_diagnostics": loaded["score_diagnostics"],
        "standard_validation_status": standard_validation["parameter_mc"]["status"],
        "research_gate_conclusion": "diagnostic_only_recovered_frozen_runs_no_reselection",
    }
    negative = [
        "R662 original rendering failed before publication; R662R preserves its 84 original manifest identities and does not rerun the experiment.",
        "Curves and trades were deterministically replayed from the original saved configurations; every original summary statistic and trade count must match.",
        "R662A and first R662B failed before result publication and remain engineering negative knowledge, not additional research samples.",
        "This recovery does not remove fixed-current-universe survivorship bias or establish forward OOS.",
        "inventory remains coverage_limited; blend renormalizes across available candidates; no zero fill.",
        "active_version remains null; no orders, paper targets or production enablement.",
    ]
    generated_at = datetime.now().astimezone().isoformat(timespec="seconds")
    result = base.ResearchResultEnvelope.model_validate({
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": base.RESEARCH_TYPE,
        "runner": RUNNER,
        "runner_sha256": base.sha256(Path(__file__).resolve()),
        "preregistration_sha256": binding["r662r_preregistration_sha256"],
        "generated_at": generated_at,
        "conclusion": "diagnostic_only",
        "gate_results": gate_results,
        "metrics": metrics,
        "source_result_hashes": [
            loaded["r661a"]["result_sha256"],
            base.verify_sidecar(ROOT / "data/factor_research/research/r659a_cash_quality_execution_budget_result.json"),
            base.verify_sidecar(ROOT / "data/factor_research/research/r657a_k6_cash_quality_result.json"),
            base.verify_sidecar(ROOT / "data/factor_research/research/r652a_factor_reuse_residual_grid_result.json"),
        ],
        "formal_evidence": None,
        "known_limits": _known_limits(),
        "negative_knowledge": negative,
        "output_policy": base.output_policy(),
    })
    markdown = base._render_markdown({
        "research_id": RESEARCH_ID,
        "generated_at": generated_at,
        "metrics": metrics,
        "known_limits": _known_limits(),
        "negative_knowledge": negative,
    }).replace("# R662 增量因子注入诊断", "# R662R 增量因子冻结证据恢复", 1)
    published = base._publish_with_retry(
        data_dir=ROOT / "data",
        preregistration_path=ROOT / PREREGISTRATION,
        result=result,
        markdown=markdown,
        attachments=[],
    )
    return {
        **result.model_dump(mode="json"),
        "published": {
            "result_path": str(published.result_path.relative_to(ROOT)),
            "result_sha256": published.result_sha256,
            "markdown_path": str(published.markdown_path.relative_to(ROOT)),
            "markdown_sha256": published.markdown_sha256,
            "ledger_record_id": published.ledger_record_id,
            "created": published.created,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args()
    if args.freeze_preregistration:
        freeze()
        print(json.dumps({"preregistration": PREREGISTRATION, "sha256": base.verify_sidecar(ROOT / PREREGISTRATION)}, indent=2))
        return 0
    if args.preflight:
        print(json.dumps(preflight(), ensure_ascii=False, indent=2))
        return 0
    if not args.run:
        parser.error("choose --freeze-preregistration, --preflight or --run")
    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R662R result already exists")
    try:
        payload = publish()
    except BaseException as exc:
        if (ROOT / PREREGISTRATION).is_file() and not RESULT.exists():
            recovery._write_immutable(ATTEMPT, {
                "schema_version": 1,
                "research_id": RESEARCH_ID,
                "round": RESEARCH_ID,
                "attempt": 1,
                "status": "attempt_1_failed_before_result_publication",
                "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
                "failed_stage": "typed_replay_analysis_or_publication",
                "failure": f"{type(exc).__name__}: {exc}",
                "attempted_preregistration": PREREGISTRATION,
                "attempted_preregistration_sha256": base.verify_sidecar(ROOT / PREREGISTRATION),
                "attempted_runner_sha256": base.sha256(Path(__file__).resolve()),
                "impact": {"result_published": False},
            })
        raise
    print(json.dumps({"research_id": RESEARCH_ID, "selected_variant": payload["gate_results"]["selected_variant"], "published": payload["published"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
