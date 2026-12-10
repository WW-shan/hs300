#!/usr/bin/env python3
"""R662R2: publish R662 from saved manifests with repaired replay metrics.

R662 and the R662R adapter failed before publication.  R662R deterministically
replayed all 84 saved manifests, but its replay records omitted the derived
``metrics`` used by train-only selection.  This round preserves the frozen R662
experiment and adds that missing publication-side derivation.  It does not run a
new return experiment or change any factor, weight, window, cost or selection.
"""

from __future__ import annotations

import argparse
import json
import sys
import traceback
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

import research_r662_incremental_factor_injection as base  # noqa: E402
import research_r662b_incremental_factor_recovery as recovery  # noqa: E402

RESEARCH_ID = "R662R2"
RESEARCH_TYPE = "diagnostic_simulation"
RUNNER = "scripts/research_r662r2_recovery.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r662r2_recovery_preregistration.json"
)
PREDECESSOR_RESEARCH_ID = "R662R"
PREDECESSOR_RUNNER = "scripts/research_r662_final_recovery.py"
PREDECESSOR_PREREGISTRATION = (
    "data/factor_research/research/r662r_recovery_preregistration.json"
)
PREDECESSOR_RESULT = (
    ROOT / "data/factor_research/research/r662r_recovery_result.json"
)
PREDECESSOR_MARKDOWN = PREDECESSOR_RESULT.with_suffix(".md")
PREDECESSOR_ATTEMPT = (
    ROOT / "data/factor_research/research/r662r_attempt1_failure.json"
)
RESULT = ROOT / "data/factor_research/research/r662r2_recovery_result.json"
MARKDOWN = RESULT.with_suffix(".md")


def _paths(root: Path = ROOT) -> dict[str, Path]:
    research = root / "data/factor_research/research"
    return {
        "data": root / "data",
        "prereg": root / RESEARCH_PREREGISTRATION,
        "result": research / RESULT.name,
        "markdown": research / MARKDOWN.name,
        "attempt": research / "r662r2_attempt1_failure.json",
        "predecessor_result": research / PREDECESSOR_RESULT.name,
        "predecessor_markdown": research / PREDECESSOR_MARKDOWN.name,
        "predecessor_attempt": research / PREDECESSOR_ATTEMPT.name,
    }


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def write_sidecar(path: Path) -> None:
    digest = base.sha256(path)
    path.with_name(path.name + ".sha256").write_text(
        f"{digest}  {path.name}\n", encoding="ascii"
    )


def _predecessor_attempt(root: Path = ROOT) -> dict[str, Any]:
    path = root / PREDECESSOR_ATTEMPT.relative_to(ROOT)
    payload = _load_json(path)
    if payload.get("research_id") != PREDECESSOR_RESEARCH_ID:
        raise RuntimeError("R662R2 predecessor attempt identity changed")
    if payload.get("status") != "attempt_1_failed_before_result_publication":
        raise RuntimeError("R662R2 predecessor attempt status changed")
    if (payload.get("impact") or {}).get("result_published") is not False:
        raise RuntimeError("R662R2 predecessor attempt published a result")
    if payload.get("attempted_preregistration") != PREDECESSOR_PREREGISTRATION:
        raise RuntimeError("R662R2 predecessor preregistration binding changed")
    if payload.get("attempted_runner_sha256") != base.sha256(root / PREDECESSOR_RUNNER):
        raise RuntimeError("R662R2 predecessor runner bytes changed")
    if payload.get("attempted_preregistration_sha256") != base.verify_sidecar(
        root / PREDECESSOR_PREREGISTRATION
    ):
        raise RuntimeError("R662R2 predecessor preregistration hash changed")
    paths = _paths(root)
    if paths["predecessor_result"].exists() or paths["predecessor_markdown"].exists():
        raise RuntimeError("R662R already published a result; R662R2 is not applicable")
    return payload


def _preregistration_payload(root: Path = ROOT) -> dict[str, Any]:
    predecessor = _load_json(root / PREDECESSOR_PREREGISTRATION)
    attempt = _predecessor_attempt(root)
    records = recovery.recovery_manifest_records(root)
    if len(records) != 84:
        raise RuntimeError("R662R2 saved manifest count changed")
    predecessor_binding = predecessor["parameters"]["recovery_binding"]
    if records != predecessor_binding["manifest_records"]:
        raise RuntimeError("R662R2 saved manifest identities changed")

    question = (
        "能否在不改变 R662 冻结因子、权重、窗口、成本、执行和选择口径的前提下，"
        "为 84 条已保存 manifest 的确定性 replay 补齐 r630 指标，并用固定的 "
        "run_budget 结构发布同一实验的完整证据？"
    )
    hypothesis = (
        "R662R 的失败仅来自 replay 记录缺少派生 metrics；若补齐后 96 条 replay "
        "仍与保存摘要逐一匹配，则可发布同一冻结实验，不产生新的收益样本或选择。"
    )
    payload = {
        **predecessor,
        "research_id": RESEARCH_ID,
        "runner": RUNNER,
        "runner_sha256": base.sha256(Path(__file__).resolve()),
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "question": question,
        "hypothesis": hypothesis,
        "input_hashes": {
            **predecessor["input_hashes"],
            "r662r2_predecessor_preregistration_sha256": base.verify_sidecar(
                root / PREDECESSOR_PREREGISTRATION
            ),
            "r662r2_predecessor_runner_sha256": attempt["attempted_runner_sha256"],
            "r662r2_predecessor_attempt_sha256": base.canonical_sha256(attempt),
            "r662r2_recovery_adapter_sha256": base.sha256(Path(__file__).resolve()),
        },
        "parameters": {
            **predecessor["parameters"],
            "research_id": RESEARCH_ID,
            "question": question,
            "hypothesis": hypothesis,
            "recovery_binding": {
                **predecessor_binding,
                "predecessor_research_id": PREDECESSOR_RESEARCH_ID,
                "predecessor_runner": PREDECESSOR_RUNNER,
                "predecessor_runner_sha256": attempt["attempted_runner_sha256"],
                "predecessor_preregistration": PREDECESSOR_PREREGISTRATION,
                "predecessor_preregistration_sha256": base.verify_sidecar(
                    root / PREDECESSOR_PREREGISTRATION
                ),
                "predecessor_attempt": PREDECESSOR_ATTEMPT,
                "predecessor_attempt_sha256": base.canonical_sha256(attempt),
                "reuse_failed_run": False,
                "replay_metrics_correction": (
                    "compute r630 metrics from each deterministic replay before selection"
                ),
                "markdown_budget_correction": (
                    "render metrics.run_budget.counts from the full frozen run plan"
                ),
                "new_return_runs_executed": 0,
                "nonevidence_replay_runs": 96,
            },
        },
        "gates": {
            **predecessor["gates"],
            "known_limits": _known_limits(),
            "recovery_policy": (
                "same frozen experiment; replay-derived metrics only; no rerun or reselection"
            ),
        },
        "falsification_checks": [
            *predecessor["falsification_checks"],
            "R662R failed before publication and its --run is not resumed",
            "all 84 saved manifests are replayed with typed StrategyBacktestConfig",
            "every replay receives r630-derived metrics before train-only selection",
            "Markdown renders the frozen run_budget counts through base._render_markdown",
            "all 96 replay summary and trade-count checks remain exact",
            "new_return_runs_executed=0 and no factor, weight or validation decision changes",
        ],
    }
    return base.ResearchPreregistration.model_validate(payload).model_dump(mode="json")


def _known_limits() -> list[str]:
    return [
        *recovery.known_limits(),
        "R662R2 repairs R662R publication mechanics; it is not a new alpha experiment or independent OOS.",
        "The R662R failure remains immutable negative knowledge; its failed --run is not resumed.",
        "All return evidence remains the original R662 84 saved manifests plus 12 published base records.",
    ]


def freeze(root: Path = ROOT) -> Path:
    path = _paths(root)["prereg"]
    recovery._write_immutable(path, _preregistration_payload(root))
    return path


def _verify(root: Path = ROOT, *, with_prepared: bool = True) -> dict[str, Any]:
    paths = _paths(root)
    prereg = base.ResearchPreregistration.model_validate_json(
        paths["prereg"].read_bytes()
    )
    if base.verify_sidecar(paths["prereg"]) != prereg.runner_sha256:
        raise RuntimeError("R662R2 preregistration sidecar differs from runner hash")
    if prereg.runner_sha256 != base.sha256(Path(__file__).resolve()):
        raise RuntimeError("R662R2 runner differs from its preregistration")
    if prereg.research_id != RESEARCH_ID or prereg.research_type != RESEARCH_TYPE:
        raise RuntimeError("R662R2 research identity changed")
    records = recovery.recovery_manifest_records(root)
    if records != prereg.parameters["recovery_binding"]["manifest_records"]:
        raise RuntimeError("R662R2 saved manifest grid changed")
    attempt = _predecessor_attempt(root)
    if prereg.parameters["recovery_binding"]["predecessor_attempt_sha256"] != (
        base.canonical_sha256(attempt)
    ):
        raise RuntimeError("R662R2 predecessor attempt changed")
    binding = base._verify_binding(root, with_prepared=with_prepared)
    if binding["preregistration_sha256"] != base.verify_sidecar(
        root / base.RESEARCH_PREREGISTRATION
    ):
        raise RuntimeError("R662 original preregistration changed")
    return {
        **binding,
        "r662r2_preregistration_sha256": base.verify_sidecar(paths["prereg"]),
        "recovery": prereg.parameters["recovery_binding"],
    }


def preflight(root: Path = ROOT) -> dict[str, Any]:
    binding = _verify(root)
    return {
        "research_id": RESEARCH_ID,
        "status": "pass",
        "preregistration_sha256": binding["r662r2_preregistration_sha256"],
        "saved_original_formal_runs": 84,
        "base_reused_runs": 12,
        "new_return_runs_executed": 0,
        "replay_runs": 96,
        "reused_failed_r662r_run": False,
        "frozen_design_unchanged": True,
        "markdown_run_budget_layout": "metrics.run_budget.counts",
        "output_policy": base.output_policy(),
    }


def _computed_run_metrics(
    run: dict[str, Any], hs300: dict[str, float], equal_weight: dict[str, float]
) -> dict[str, Any]:
    return base._r644()._r630()._run_metrics(run, hs300, equal_weight)


def replay_with_metrics(
    binding: dict[str, Any],
    record: dict[str, Any],
    hs300: dict[str, float],
    equal_weight: dict[str, float],
) -> dict[str, Any]:
    run = recovery._replay_one(binding, record)
    run["metrics"] = _computed_run_metrics(run, hs300, equal_weight)
    return run


def render_markdown(
    metrics: dict[str, Any],
    *,
    research_id: str,
    generated_at: str,
    known_limits: list[str],
    negative_knowledge: list[str],
) -> str:
    budget = metrics.get("run_budget")
    if isinstance(budget, dict) and "counts" in budget:
        render_budget = budget
    elif isinstance(budget, dict):
        render_budget = {"counts": budget}
    else:
        raise ValueError("R662R2 metrics.run_budget must be a mapping")
    markdown = base._render_markdown(
        {
            "research_id": research_id,
            "generated_at": generated_at,
            "metrics": {**metrics, "run_budget": render_budget},
            "known_limits": known_limits,
            "negative_knowledge": negative_knowledge,
        }
    )
    return markdown.replace(
        "# R662 增量因子注入诊断",
        "# R662R2 增量因子冻结证据恢复",
        1,
    )


def publish(root: Path = ROOT) -> dict[str, Any]:
    binding = _verify(root)
    loaded = binding["prepared"]
    run_binding = {**loaded, "root": root, "source_binding": binding["source_binding"]}
    hs300 = base._r644()._r554()._load_hs300_returns(loaded["service"])
    equal_weight = base._r644()._r554()._load_equal_weight_returns(
        loaded["candidate_panel"]
    )
    formal_new: dict[str, dict[str, Any]] = {}
    for index, record in enumerate(binding["recovery"]["manifest_records"], start=1):
        print(f"R662R2: replaying saved {index}/84 {record['key']}", flush=True)
        formal_new[record["key"]] = replay_with_metrics(
            run_binding, record, hs300, equal_weight
        )
    replayed = base.replay_reused_curves(run_binding)
    all_runs = {**replayed, **formal_new}
    if len(all_runs) != 96:
        raise RuntimeError("R662R2 assembled evidence count changed")

    selection, selection_details = base.train_only_selection(all_runs)
    validation = base.validation_confirmation(selection, all_runs)
    performance = base.performance_analysis(
        all_runs, hs300, loaded["runtime_fixed"]["industries"]
    )
    standard_validation = base.standard_validation_analysis(
        all_runs, selection, validation
    )
    disposition_rows = base.dispositions(
        selection, validation, performance, loaded["score_diagnostics"]
    )
    status_counts: dict[str, int] = {}
    for row in disposition_rows:
        status = str(row["status"])
        status_counts[status] = status_counts.get(status, 0) + 1
    all_replays_exact = all(
        all(bool(value) for value in (run.get("replay_checks") or {}).values())
        for run in all_runs.values()
    )
    if not all_replays_exact:
        raise RuntimeError("R662R2 replay checks failed")

    run_budget = base.run_plan()
    metrics = {
        "candidates": loaded["candidate_binding"],
        "score": base.score_contract(),
        "score_diagnostics": loaded["score_diagnostics"],
        "selection": selection,
        "selection_details": selection_details,
        "validation_confirmation": validation,
        "risk_return": performance,
        "dispositions": disposition_rows,
        "standard_validation": standard_validation,
        "run_budget": run_budget,
        "recovery_binding": binding["recovery"],
        "runs": [base._public_run(all_runs[key]) for key in sorted(all_runs)],
    }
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
        "research_gate_conclusion": (
            "diagnostic_only_recovered_frozen_runs_no_reselection"
        ),
    }
    negative = [
        "R662 and R662R failed before publication; R662R2 preserves their engineering negative knowledge.",
        "The 84 saved R662 manifests retain their original evidence identities and are not new return runs.",
        "Every replay metric is deterministically derived from the saved configuration and frozen prepared matrix.",
        "This recovery does not remove fixed-current-universe survivorship bias or establish forward OOS.",
        "inventory remains coverage_limited; blend renormalizes only across available candidates; no zero fill.",
        "active_version remains null; no orders, paper targets or production enablement are generated.",
    ]
    generated_at = datetime.now().astimezone().isoformat(timespec="seconds")
    result = base.ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": RESEARCH_ID,
            "research_type": RESEARCH_TYPE,
            "runner": RUNNER,
            "runner_sha256": base.sha256(Path(__file__).resolve()),
            "preregistration_sha256": binding["r662r2_preregistration_sha256"],
            "generated_at": generated_at,
            "conclusion": "diagnostic_only",
            "gate_results": gate_results,
            "metrics": metrics,
            "source_result_hashes": [
                loaded["r661a"]["result_sha256"],
                base.verify_sidecar(
                    root
                    / "data/factor_research/research/r659a_cash_quality_execution_budget_result.json"
                ),
                base.verify_sidecar(
                    root
                    / "data/factor_research/research/r657a_k6_cash_quality_result.json"
                ),
                base.verify_sidecar(
                    root
                    / "data/factor_research/research/r652a_factor_reuse_residual_grid_result.json"
                ),
            ],
            "formal_evidence": None,
            "known_limits": _known_limits(),
            "negative_knowledge": negative,
            "output_policy": base.output_policy(),
        }
    )
    markdown = render_markdown(
        metrics,
        research_id=RESEARCH_ID,
        generated_at=generated_at,
        known_limits=_known_limits(),
        negative_knowledge=negative,
    )
    published = base._publish_with_retry(
        data_dir=root / "data",
        preregistration_path=_paths(root)["prereg"],
        result=result,
        markdown=markdown,
        attachments=[],
    )
    return {
        **result.model_dump(mode="json"),
        "published": {
            "result_path": str(published.result_path.relative_to(root)),
            "result_sha256": published.result_sha256,
            "markdown_path": str(published.markdown_path.relative_to(root)),
            "markdown_sha256": published.markdown_sha256,
            "ledger_record_id": published.ledger_record_id,
            "created": published.created,
        },
    }


def write_attempt(
    root: Path,
    exc: BaseException,
    *,
    traceback_text: str,
    created_at: str | None = None,
) -> Path:
    if not traceback_text.strip():
        raise ValueError("R662R2 attempt requires a full traceback")
    paths = _paths(root)
    if paths["attempt"].exists():
        raise FileExistsError(paths["attempt"])
    attempt = _predecessor_attempt(root)
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "round": RESEARCH_ID,
        "attempt": 1,
        "status": "attempt_1_failed_before_result_publication",
        "created_at": created_at
        or datetime.now().astimezone().isoformat(timespec="seconds"),
        "failed_stage": "typed_replay_analysis_or_publication",
        "failure": {
            "error_type": type(exc).__name__,
            "error": str(exc),
            "failed_stage": "typed_replay_analysis_or_publication",
        },
        "traceback": traceback_text,
        "attempted_preregistration": RESEARCH_PREREGISTRATION,
        "attempted_preregistration_sha256": base.verify_sidecar(paths["prereg"]),
        "attempted_runner_sha256": base.sha256(Path(__file__).resolve()),
        "predecessor_attempt": str(PREDECESSOR_ATTEMPT.relative_to(ROOT)),
        "predecessor_attempt_sha256": base.canonical_sha256(attempt),
        "reused_failed_r662r_run": False,
        "impact": {"result_published": False},
    }
    recovery._write_immutable(paths["attempt"], payload)
    return paths["attempt"]


def run_with_attempt(root: Path = ROOT) -> dict[str, Any]:
    paths = _paths(root)
    if paths["result"].exists() or paths["markdown"].exists():
        raise FileExistsError("R662R2 result already exists")
    try:
        return publish(root)
    except BaseException as exc:
        if (
            paths["prereg"].is_file()
            and not paths["result"].exists()
            and not paths["attempt"].exists()
        ):
            write_attempt(root, exc, traceback_text=traceback.format_exc())
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args()
    if args.freeze_preregistration:
        path = freeze()
        print(
            json.dumps(
                {
                    "research_id": RESEARCH_ID,
                    "preregistration": str(path.relative_to(ROOT)),
                    "preregistration_sha256": base.verify_sidecar(path),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    if args.preflight:
        print(json.dumps(preflight(), ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    if not args.run:
        parser.error("choose --freeze-preregistration, --preflight or --run")
    payload = run_with_attempt()
    print(
        json.dumps(
            {
                "research_id": RESEARCH_ID,
                "selected_variant": payload["gate_results"]["selected_variant"],
                "published": payload["published"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

