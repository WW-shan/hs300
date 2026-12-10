#!/usr/bin/env python3
"""R662R3: repair R662R2's hash-domain check and publish frozen replay evidence.

R662R2 froze the correct replay/metrics implementation but its preflight compared
the preregistration-file sidecar digest with the embedded runner digest.  Those
digests belong to different hash domains.  R662R3 leaves the R662R2 bytes intact,
binds the R662B replay implementation by its current bytes, and publishes the
same frozen R662 experiment without executing a new return run.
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
import research_r662r2_recovery as prior  # noqa: E402

RESEARCH_ID = "R662R3"
RESEARCH_TYPE = "diagnostic_simulation"
RUNNER = "scripts/research_r662r3_recovery.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r662r3_recovery_preregistration.json"
)
PREDECESSOR_RESEARCH_ID = "R662R2"
PREDECESSOR_RUNNER = "scripts/research_r662r2_recovery.py"
PREDECESSOR_PREREGISTRATION = (
    "data/factor_research/research/r662r2_recovery_preregistration.json"
)
PREDECESSOR_ATTEMPT_REL = (
    "data/factor_research/research/r662r2_attempt1_failure.json"
)
PREDECESSOR_ATTEMPT = ROOT / PREDECESSOR_ATTEMPT_REL
PREDECESSOR_RESULT = (
    ROOT / "data/factor_research/research/r662r2_recovery_result.json"
)
PREDECESSOR_MARKDOWN = PREDECESSOR_RESULT.with_suffix(".md")
RESULT = ROOT / "data/factor_research/research/r662r3_recovery_result.json"
MARKDOWN = RESULT.with_suffix(".md")
R662B_ATTEMPT = "data/factor_research/research/r662b_attempt1_failure.json"


def _paths(root: Path = ROOT) -> dict[str, Path]:
    research = root / "data/factor_research/research"
    return {
        "data": root / "data",
        "prereg": root / RESEARCH_PREREGISTRATION,
        "result": research / RESULT.name,
        "markdown": research / MARKDOWN.name,
        "attempt": research / "r662r3_attempt1_failure.json",
        "predecessor_prereg": research / Path(PREDECESSOR_PREREGISTRATION).name,
        "predecessor_attempt": research / Path(PREDECESSOR_ATTEMPT_REL).name,
        "predecessor_result": research / PREDECESSOR_RESULT.name,
        "predecessor_markdown": research / PREDECESSOR_MARKDOWN.name,
    }


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def write_sidecar(path: Path) -> None:
    digest = base.sha256(path)
    path.with_name(path.name + ".sha256").write_text(
        f"{digest}  {path.name}\n", encoding="ascii"
    )


def _predecessor_attempt(root: Path = ROOT) -> dict[str, Any]:
    path = root / PREDECESSOR_ATTEMPT_REL
    payload = _load_json(path)
    if payload.get("research_id") != PREDECESSOR_RESEARCH_ID:
        raise RuntimeError("R662R3 predecessor attempt identity changed")
    if payload.get("status") != "attempt_1_failed_before_result_publication":
        raise RuntimeError("R662R3 predecessor attempt status changed")
    if (payload.get("impact") or {}).get("result_published") is not False:
        raise RuntimeError("R662R3 predecessor attempt published a result")
    if payload.get("attempted_preregistration") != PREDECESSOR_PREREGISTRATION:
        raise RuntimeError("R662R3 predecessor preregistration binding changed")
    if payload.get("attempted_runner_sha256") != base.sha256(ROOT / PREDECESSOR_RUNNER):
        raise RuntimeError("R662R3 predecessor runner bytes changed")
    if payload.get("attempted_preregistration_sha256") != base.verify_sidecar(
        root / PREDECESSOR_PREREGISTRATION
    ):
        raise RuntimeError("R662R3 predecessor preregistration bytes changed")
    if PREDECESSOR_RESULT.exists() or PREDECESSOR_MARKDOWN.exists():
        raise RuntimeError("R662R2 published a result; R662R3 is not applicable")
    return payload


def _dependency_binding(root: Path = ROOT) -> dict[str, Any]:
    prereg_path = root / recovery.RESEARCH_PREREGISTRATION
    prereg = _load_json(prereg_path)
    attempt = _load_json(root / R662B_ATTEMPT)
    runner_sha = base.sha256(ROOT / recovery.RUNNER)
    return {
        "r662b_recovery_runner": recovery.RUNNER,
        "r662b_recovery_runner_sha256": runner_sha,
        "r662b_recovery_preregistration": recovery.RESEARCH_PREREGISTRATION,
        "r662b_recovery_preregistration_sha256": base.verify_sidecar(prereg_path),
        "r662b_preregistration_runner_sha256": str(
            prereg.get("runner_sha256") or ""
        ),
        "r662b_runner_hash_matches_own_prereg": (
            prereg.get("runner_sha256") == runner_sha
        ),
        "r662b_attempt": R662B_ATTEMPT,
        "r662b_attempt_sha256": base.canonical_sha256(attempt),
    }


def _assert_hash_domains(
    prereg_path: Path, runner_path: Path, payload: dict[str, Any]
) -> None:
    """Validate sidecar and runner hashes in their separate hash domains."""
    if base.verify_sidecar(prereg_path) != base.sha256(prereg_path):
        raise RuntimeError("preregistration sidecar does not match preregistration bytes")
    if payload.get("runner_sha256") != base.sha256(runner_path):
        raise RuntimeError("preregistration runner bytes differ from the recorded runner hash")


def _preregistration_payload(root: Path = ROOT) -> dict[str, Any]:
    predecessor = _load_json(root / PREDECESSOR_PREREGISTRATION)
    attempt = _predecessor_attempt(root)
    dependency = _dependency_binding(root)
    records = recovery.recovery_manifest_records(root)
    predecessor_binding = predecessor["parameters"]["recovery_binding"]
    if len(records) != 84:
        raise RuntimeError("R662R3 saved manifest count changed")
    if records != predecessor_binding["manifest_records"]:
        raise RuntimeError("R662R3 saved manifest identities changed")

    question = (
        "能否在不改变 R662 冻结因子、权重、窗口、成本、执行和选择口径的前提下，"
        "修正 R662R2 的预注册 sidecar/runner 哈希域错误，绑定 R662B 当前重放实现字节，"
        "并从 84 条已保存 manifest 和 12 条 base 证据发布同一实验的完整证据？"
    )
    hypothesis = (
        "R662R2 的失败仅是预注册文件 sidecar 摘要与内嵌 runner 摘要的错误比较；"
        "若按各自哈希域验证，且 84 条 manifest 与 12 条 base 的 96 次重放全部匹配，"
        "则可发布同一冻结实验，不产生新的收益样本或选择。"
    )
    evidence_counts = {
        "new_formal_run_count": 0,
        "reused_original_formal_run_count": 84,
        "reused_base_run_count": 12,
        "replay_count": 96,
        "new_return_runs_executed": 0,
    }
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
            "r662r2_predecessor_runner_sha256": base.sha256(
                ROOT / PREDECESSOR_RUNNER
            ),
            "r662r2_predecessor_attempt_sha256": base.canonical_sha256(attempt),
            "r662b_recovery_runner_sha256": dependency[
                "r662b_recovery_runner_sha256"
            ],
            "r662b_recovery_preregistration_sha256": dependency[
                "r662b_recovery_preregistration_sha256"
            ],
            "r662b_preregistration_runner_sha256": dependency[
                "r662b_preregistration_runner_sha256"
            ],
            "r662r3_recovery_adapter_sha256": base.sha256(Path(__file__).resolve()),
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
                "predecessor_runner_sha256": base.sha256(ROOT / PREDECESSOR_RUNNER),
                "predecessor_preregistration": PREDECESSOR_PREREGISTRATION,
                "predecessor_preregistration_sha256": base.verify_sidecar(
                    root / PREDECESSOR_PREREGISTRATION
                ),
                "predecessor_attempt": PREDECESSOR_ATTEMPT_REL,
                "predecessor_attempt_sha256": base.canonical_sha256(attempt),
                "reuse_failed_run": False,
                **dependency,
                "hash_check_correction": (
                    "compare preregistration sidecars with preregistration bytes; "
                    "compare embedded runner_sha256 with runner bytes"
                ),
                "evidence_count_semantics": evidence_counts,
                **evidence_counts,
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
            "R662R2 remains an immutable failed preflight attempt; its runner is not modified",
            "preregistration sidecar and embedded runner hashes are checked in separate domains",
            "R662B replay implementation current bytes are bound in input_hashes and recovery_binding",
            "all 84 saved manifests are replayed with typed StrategyBacktestConfig",
            "every replay receives r630-derived metrics before train-only selection",
            "all 96 replay summary and trade-count checks remain exact",
            "new_formal_run_count=0, reused_original_formal_run_count=84, "
            "reused_base_run_count=12, replay_count=96",
        ],
    }
    return base.ResearchPreregistration.model_validate(payload).model_dump(mode="json")


def _known_limits() -> list[str]:
    return [
        *prior._known_limits(),
        "R662R2 remains a failed preflight attempt: its frozen runner compared a preregistration-file sidecar digest with a runner digest; R662R3 corrects the hash domains without changing R662R2 bytes.",
        "R662B is a failed attempt against its own preregistration; R662R3 binds the current R662B replay implementation bytes directly as a runtime dependency.",
        "The 84 saved manifests retain result summaries but not curves; replay verification is limited to summary statistics and trade counts.",
        "No new formal return run is created: 84 original R662 manifests are reused, 12 base records are reused, and 96 deterministic replays are computed.",
        "R662R3 is a publication/recovery correction, not a new alpha experiment or independent out-of-sample test.",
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
    _assert_hash_domains(paths["prereg"], Path(__file__).resolve(), prereg.model_dump(mode="json"))
    if prereg.research_id != RESEARCH_ID or prereg.research_type != RESEARCH_TYPE:
        raise RuntimeError("R662R3 research identity changed")
    records = recovery.recovery_manifest_records(root)
    binding = prereg.parameters["recovery_binding"]
    if records != binding["manifest_records"]:
        raise RuntimeError("R662R3 saved manifest grid changed")
    attempt = _predecessor_attempt(root)
    if binding["predecessor_attempt_sha256"] != base.canonical_sha256(attempt):
        raise RuntimeError("R662R3 predecessor attempt changed")
    dependency = _dependency_binding(root)
    for key in (
        "r662b_recovery_runner",
        "r662b_recovery_runner_sha256",
        "r662b_recovery_preregistration",
        "r662b_recovery_preregistration_sha256",
        "r662b_preregistration_runner_sha256",
        "r662b_runner_hash_matches_own_prereg",
        "r662b_attempt",
        "r662b_attempt_sha256",
    ):
        if binding.get(key) != dependency[key]:
            raise RuntimeError(f"R662R3 R662B dependency changed: {key}")
    if binding.get("predecessor_runner_sha256") != base.sha256(ROOT / PREDECESSOR_RUNNER):
        raise RuntimeError("R662R3 predecessor runner binding changed")
    if binding.get("predecessor_preregistration_sha256") != base.verify_sidecar(
        root / PREDECESSOR_PREREGISTRATION
    ):
        raise RuntimeError("R662R3 predecessor preregistration binding changed")
    if paths["predecessor_result"].exists() or paths["predecessor_markdown"].exists():
        raise RuntimeError("R662R2 result appeared; R662R3 is not applicable")
    base_binding = base._verify_binding(root, with_prepared=with_prepared)
    if base_binding["preregistration_sha256"] != base.verify_sidecar(
        root / base.RESEARCH_PREREGISTRATION
    ):
        raise RuntimeError("R662R3 original R662 preregistration changed")
    if prereg.input_hashes.get("r662_original_preregistration_sha256") != base_binding[
        "preregistration_sha256"
    ]:
        raise RuntimeError("R662R3 original R662 preregistration input binding changed")
    return {
        **base_binding,
        "r662r3_preregistration_sha256": base.verify_sidecar(paths["prereg"]),
        "recovery": binding,
        "dependency": dependency,
    }


def preflight(root: Path = ROOT) -> dict[str, Any]:
    binding = _verify(root)
    return {
        "research_id": RESEARCH_ID,
        "status": "pass",
        "preregistration_sha256": binding["r662r3_preregistration_sha256"],
        "saved_original_formal_runs": 84,
        "base_reused_runs": 12,
        "replay_runs": 96,
        "new_formal_run_count": 0,
        "reused_original_formal_run_count": 84,
        "reused_base_run_count": 12,
        "new_return_runs_executed": 0,
        "reused_failed_r662r_run": False,
        "r662r2_preflight_failure_bound": True,
        "r662b_runner_sha256": binding["dependency"]["r662b_recovery_runner_sha256"],
        "r662b_runner_matches_own_prereg": binding["dependency"][
            "r662b_runner_hash_matches_own_prereg"
        ],
        "frozen_design_unchanged": True,
        "markdown_run_budget_layout": "metrics.run_budget.counts",
        "score_fingerprint": binding["prepared"]["score_fingerprint"],
        "output_policy": base.output_policy(),
    }


def _computed_run_metrics(
    run: dict[str, Any], hs300: dict[str, float], equal_weight: dict[str, float]
) -> dict[str, Any]:
    return prior._computed_run_metrics(run, hs300, equal_weight)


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
    markdown = prior.render_markdown(
        metrics,
        research_id=research_id,
        generated_at=generated_at,
        known_limits=known_limits,
        negative_knowledge=negative_knowledge,
    )
    return markdown.replace(
        "# R662R2 增量因子冻结证据恢复",
        "# R662R3 增量因子冻结证据恢复",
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
        print(f"R662R3: replaying saved {index}/84 {record['key']}", flush=True)
        formal_new[record["key"]] = replay_with_metrics(
            run_binding, record, hs300, equal_weight
        )
    replayed = base.replay_reused_curves(run_binding)
    all_runs = {**replayed, **formal_new}
    if len(all_runs) != 96:
        raise RuntimeError("R662R3 assembled evidence count changed")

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
        raise RuntimeError("R662R3 replay checks failed")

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
        "run_budget": base.run_plan(),
        "recovery_binding": binding["recovery"],
        "runs": [base._public_run(all_runs[key]) for key in sorted(all_runs)],
    }
    gate_results = {
        "active_version": None,
        "new_formal_run_count": 0,
        "reused_original_formal_run_count": 84,
        "reused_base_run_count": 12,
        "published_evidence_records": 96,
        "replay_count": 96,
        "new_return_runs_executed": 0,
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
        "R662, R662A, R662B, R662R and R662R2 all failed before result publication; R662R3 preserves their engineering negative knowledge.",
        "The 84 saved R662 manifests retain their original evidence identities and are not new return runs.",
        "The 12 base curves are reused published evidence; all 96 runs are deterministic replays, not new formal experiments.",
        "Every replay metric is deterministically derived from the saved configuration and frozen prepared matrix.",
        "The 84 saved manifests preserve summaries but not curves; replay verification is limited to summary statistics and trade counts.",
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
            "preregistration_sha256": binding["r662r3_preregistration_sha256"],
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


def smoke_replay(root: Path = ROOT) -> dict[str, Any]:
    """Run exactly one real deterministic replay without publishing a result."""
    binding = _verify(root)
    loaded = binding["prepared"]
    run_binding = {**loaded, "root": root, "source_binding": binding["source_binding"]}
    record = binding["recovery"]["manifest_records"][0]
    hs300 = base._r644()._r554()._load_hs300_returns(loaded["service"])
    equal_weight = base._r644()._r554()._load_equal_weight_returns(
        loaded["candidate_panel"]
    )
    run = replay_with_metrics(run_binding, record, hs300, equal_weight)
    checks = run.get("replay_checks") or {}
    if not checks or not all(bool(value) for value in checks.values()):
        raise RuntimeError("R662R3 smoke replay checks failed")
    metrics = run.get("metrics")
    if not isinstance(metrics, dict) or not metrics:
        raise RuntimeError("R662R3 smoke replay metrics missing")
    return {
        "research_id": RESEARCH_ID,
        "status": "pass",
        "record_key": record["key"],
        "run_id": record["run_id"],
        "replay_checks": checks,
        "metric_keys": sorted(metrics),
        "new_formal_run_created": False,
    }


def write_attempt(
    root: Path,
    exc: BaseException,
    *,
    traceback_text: str,
    created_at: str | None = None,
) -> Path:
    if not traceback_text.strip():
        raise ValueError("R662R3 attempt requires a full traceback")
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
        "predecessor_attempt": PREDECESSOR_ATTEMPT_REL,
        "predecessor_attempt_sha256": base.canonical_sha256(attempt),
        "r662b_recovery_runner_sha256": base.sha256(ROOT / recovery.RUNNER),
        "reused_failed_r662r_run": False,
        "impact": {"result_published": False},
    }
    recovery._write_immutable(paths["attempt"], payload)
    return paths["attempt"]


def run_with_attempt(root: Path = ROOT) -> dict[str, Any]:
    paths = _paths(root)
    if paths["result"].exists() or paths["markdown"].exists():
        raise FileExistsError("R662R3 result already exists")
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
    parser.add_argument("--smoke-replay", action="store_true")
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
    if args.smoke_replay:
        print(json.dumps(smoke_replay(), ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    if not args.run:
        parser.error(
            "choose --freeze-preregistration, --preflight, --smoke-replay or --run"
        )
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
