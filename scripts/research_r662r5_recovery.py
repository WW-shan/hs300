#!/usr/bin/env python3
"""R662R5: publish frozen R662 replay evidence with corrected budget semantics.

R662R4 fixed the runtime/helper byte binding, but its ``_known_limits`` copied
the original R662 sentence "新增 84 条正式回测" into a recovery round that
creates zero new formal runs, and its ``metrics.run_budget = base.run_plan()``
left the original experiment design readable as the recovery execution budget.
R662R5 leaves every R662R4 byte untouched, records that P2 pre-publication
review failure, binds R662R4 and all earlier dependencies, and publishes the
same frozen experiment with zero new return runs.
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
import research_r662r2_recovery as r662r2  # noqa: E402
import research_r662r3_recovery as r662r3  # noqa: E402
import research_r662r4_recovery as r4  # noqa: E402

RESEARCH_ID = "R662R5"
RESEARCH_TYPE = "diagnostic_simulation"
RUNNER = "scripts/research_r662r5_recovery.py"
RESEARCH_PREREGISTRATION = "data/factor_research/research/r662r5_recovery_preregistration.json"
PREDECESSOR_RESEARCH_ID = "R662R4"
PREDECESSOR_RUNNER = "scripts/research_r662r4_recovery.py"
PREDECESSOR_PREREGISTRATION = "data/factor_research/research/r662r4_recovery_preregistration.json"
PREDECESSOR_ATTEMPT_REL = "data/factor_research/research/r662r4_attempt1_failure.json"
PREDECESSOR_RESULT = ROOT / "data/factor_research/research/r662r4_recovery_result.json"
PREDECESSOR_MARKDOWN = PREDECESSOR_RESULT.with_suffix(".md")
RESULT = ROOT / "data/factor_research/research/r662r5_recovery_result.json"
MARKDOWN = RESULT.with_suffix(".md")
ORIGINAL_RESEARCH_ID = "R662"

NEW_FORMAL_RUN_COUNT = 0
REUSED_ORIGINAL_FORMAL_RUN_COUNT = 84
REUSED_BASE_RUN_COUNT = 12
REPLAY_COUNT = 96

EVIDENCE_COUNTS = {
    "new_formal_run_count": NEW_FORMAL_RUN_COUNT,
    "reused_original_formal_run_count": REUSED_ORIGINAL_FORMAL_RUN_COUNT,
    "reused_base_run_count": REUSED_BASE_RUN_COUNT,
    "replay_count": REPLAY_COUNT,
    "new_return_runs_executed": 0,
}

# This is the only execution budget for R662R5.  The original R662 plan in
# parameters.run_budget is historical design input, never recovery work.
RECOVERY_RUN_BUDGET = {
    "scope": "recovery_replay_only",
    "original_r662_historical_manifest_count": REUSED_ORIGINAL_FORMAL_RUN_COUNT,
    "new_formal_run_count": NEW_FORMAL_RUN_COUNT,
    "reused_original_formal_run_count": REUSED_ORIGINAL_FORMAL_RUN_COUNT,
    "reused_base_run_count": REUSED_BASE_RUN_COUNT,
    "replay_count": REPLAY_COUNT,
    "new_return_runs_executed": 0,
    "note": (
        "原 R662 历史计划产生 84 条 manifest；R662R5 本轮正式回测新增 0 条，"
        "复用原 84 条 manifest 与 base 12 条，仅执行 96 次确定性 replay。"
    ),
}

RUN_BUDGET_SEMANTICS = {
    "parameters_run_budget": "original_r662_design_only_not_recovery_execution_budget",
    "metrics_original_experiment_run_budget": (
        "original_r662_design_only_not_recovery_execution_budget"
    ),
    "metrics_recovery_run_budget": "recovery_execution_budget_only",
    "recovery_execution_budget": "recovery_run_budget",
    "new_formal_run_count": NEW_FORMAL_RUN_COUNT,
    "reused_original_formal_run_count": REUSED_ORIGINAL_FORMAL_RUN_COUNT,
    "reused_base_run_count": REUSED_BASE_RUN_COUNT,
    "replay_count": REPLAY_COUNT,
}

STALE_BUDGET_TOKENS = (
    "新增 84 条正式回测",
    "新增84条正式回测",
    "新增 84 条",
    "新增84条",
)

DESIGN_PARAMETER_KEYS = (
    "candidates",
    "candidate_factor_binding",
    "candidate_source",
    "outer_windows",
    "windows",
    "reuse_binding",
    "score",
    "score_binding",
    "selection_protocol",
    "validation_policy",
    "coverage_policy",
    "execution",
    "run_budget",
    "standard_validation",
    "universe",
    "universe_policy",
    "portfolio_binding_required",
    "prepared_matrix_binding",
    "runtime_code_binding",
    "helper_binding",
    "score_diagnostics",
    "snapshot_binding",
    "source_artifact_binding",
    "standard_binding",
    "historical_pit_claim",
    "survivorship_bias",
    "diagnostic_policy",
    "output_policy",
)

ATTEMPT_FILES = (
    ("r662", "data/factor_research/research/r662_attempt1_failure.json"),
    ("r662a", "data/factor_research/research/r662a_attempt1_failure.json"),
    ("r662b", "data/factor_research/research/r662b_attempt1_failure.json"),
    ("r662r", "data/factor_research/research/r662r_attempt1_failure.json"),
    ("r662r2", "data/factor_research/research/r662r2_attempt1_failure.json"),
    ("r662r3", "data/factor_research/research/r662r3_attempt1_failure.json"),
    ("r662r4", PREDECESSOR_ATTEMPT_REL),
)


def _paths(root: Path = ROOT) -> dict[str, Path]:
    research = root / "data/factor_research/research"
    return {
        "data": root / "data",
        "prereg": root / RESEARCH_PREREGISTRATION,
        "result": research / RESULT.name,
        "markdown": research / MARKDOWN.name,
        "attempt": research / "r662r5_attempt1_failure.json",
        "predecessor_prereg": research / Path(PREDECESSOR_PREREGISTRATION).name,
        "predecessor_attempt": research / Path(PREDECESSOR_ATTEMPT_REL).name,
        "predecessor_result": research / PREDECESSOR_RESULT.name,
        "predecessor_markdown": research / PREDECESSOR_MARKDOWN.name,
    }


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def write_sidecar(path: Path) -> None:
    digest = base.sha256(path)
    path.with_name(path.name + ".sha256").write_text(f"{digest}  {path.name}\n", encoding="ascii")


def _require_file(root: Path, relative: str) -> Path:
    path = root / relative
    if not path.is_file():
        raise RuntimeError(f"R662R5 binding dependency is missing: {relative}")
    return path


def _runtime_input_path(key: str) -> Path:
    return r4._runtime_input_path(key)


def collect_runtime_code_binding(root: Path, payload: dict[str, Any]) -> dict[str, dict[str, str]]:
    try:
        return r4.collect_runtime_code_binding(root, payload)
    except RuntimeError as exc:
        raise RuntimeError(str(exc).replace("R662R4", "R662R5")) from exc


def collect_helper_runner_binding(
    root: Path,
    payload: dict[str, Any],
    *,
    path_map: dict[str, str] | None = None,
) -> dict[str, dict[str, str]]:
    try:
        return r4.collect_helper_runner_binding(root, payload, path_map=path_map)
    except RuntimeError as exc:
        raise RuntimeError(str(exc).replace("R662R4", "R662R5")) from exc


def collect_runtime_input_binding(root: Path, payload: dict[str, Any]) -> dict[str, dict[str, str]]:
    try:
        return r4.collect_runtime_input_binding(root, payload)
    except RuntimeError as exc:
        raise RuntimeError(str(exc).replace("R662R4", "R662R5")) from exc


def actual_helper_binding() -> dict[str, Any]:
    return r4.actual_helper_binding()


def validate_helper_binding(recorded: dict[str, Any], actual: dict[str, Any]) -> None:
    try:
        r4.validate_helper_binding(recorded, actual)
    except RuntimeError as exc:
        raise RuntimeError(str(exc).replace("R662R4", "R662R5")) from exc


def collect_binding_manifest(root: Path = ROOT) -> dict[str, Any]:
    try:
        return r4.collect_binding_manifest(root)
    except RuntimeError as exc:
        raise RuntimeError(str(exc).replace("R662R4", "R662R5")) from exc


def _runner_dependency_binding(root: Path = ROOT) -> dict[str, Any]:
    runners = {
        "base": base.RUNNER,
        "r662b": recovery.RUNNER,
        "r662r2": r662r2.RUNNER,
        "r662r3": r662r3.RUNNER,
        "r662r4": r4.RUNNER,
    }
    preregistrations = {
        "base": base.RESEARCH_PREREGISTRATION,
        "r662b": recovery.RESEARCH_PREREGISTRATION,
        "r662r2": r662r2.RESEARCH_PREREGISTRATION,
        "r662r3": r662r3.RESEARCH_PREREGISTRATION,
        "r662r4": r4.RESEARCH_PREREGISTRATION,
    }
    dependencies = {
        name: {
            "path": relative,
            "sha256": base.sha256(_require_file(root, relative)),
        }
        for name, relative in runners.items()
    }
    prereg_binding: dict[str, Any] = {}
    for name, relative in preregistrations.items():
        path = _require_file(root, relative)
        payload = _load_json(path)
        prereg_binding[name] = {
            "path": relative,
            "sha256": base.verify_sidecar(path),
            "declared_runner_sha256": str(payload.get("runner_sha256") or ""),
            "runner_hash_matches": str(payload.get("runner_sha256") or "")
            == dependencies[name]["sha256"],
        }
    return {
        "base_runner": runners["base"],
        "base_runner_sha256": dependencies["base"]["sha256"],
        "base_original_runner": runners["base"],
        "base_original_runner_sha256": dependencies["base"]["sha256"],
        "r662b_recovery_runner": runners["r662b"],
        "r662b_recovery_runner_sha256": dependencies["r662b"]["sha256"],
        "r662b_replay_runner": runners["r662b"],
        "r662b_replay_runner_sha256": dependencies["r662b"]["sha256"],
        "r662r2_recovery_runner": runners["r662r2"],
        "r662r2_recovery_runner_sha256": dependencies["r662r2"]["sha256"],
        "r662r3_recovery_runner": runners["r662r3"],
        "r662r3_recovery_runner_sha256": dependencies["r662r3"]["sha256"],
        "r662r4_recovery_runner": runners["r662r4"],
        "r662r4_recovery_runner_sha256": dependencies["r662r4"]["sha256"],
        "r662r4_recovery_preregistration": preregistrations["r662r4"],
        "r662r4_recovery_preregistration_sha256": prereg_binding["r662r4"]["sha256"],
        "runner_dependencies": dependencies,
        "preregistration_binding": prereg_binding,
    }


def _verify_binding_manifest(
    prereg: base.ResearchPreregistration, root: Path = ROOT
) -> dict[str, Any]:
    recorded = prereg.parameters.get("runtime_binding_verification")
    if not isinstance(recorded, dict) or not recorded:
        raise RuntimeError("R662R5 runtime binding verification is missing")
    actual = collect_binding_manifest(root)
    if set(recorded) != set(actual):
        raise RuntimeError("R662R5 runtime binding verification keys changed")
    for key, value in actual.items():
        if recorded.get(key) != value:
            raise RuntimeError(f"R662R5 runtime binding verification changed: {key}")
    return actual


def _scrub_local_paths(value: Any, root: Path) -> Any:
    if isinstance(value, dict):
        return {key: _scrub_local_paths(item, root) for key, item in value.items()}
    if isinstance(value, list):
        return [_scrub_local_paths(item, root) for item in value]
    if isinstance(value, str):
        return value.replace(str(ROOT), "<ROOT>").replace(str(root), "<ROOT>")
    return value


def _sanitized_failure_chain(root: Path = ROOT) -> dict[str, Any]:
    chain: dict[str, Any] = {}
    for name, relative in ATTEMPT_FILES:
        path = root / relative
        if not path.is_file():
            raise RuntimeError(f"R662R5 failure chain artifact is missing: {relative}")
        payload = _load_json(path)
        summary = {
            "research_id": payload.get("research_id"),
            "status": payload.get("status"),
            "attempted_preregistration": payload.get("attempted_preregistration"),
            "attempted_preregistration_sha256": payload.get("attempted_preregistration_sha256"),
            "attempted_runner_sha256": payload.get("attempted_runner_sha256"),
            "failed_stage": payload.get("failed_stage"),
            "failure": payload.get("failure"),
            "impact": payload.get("impact"),
        }
        if "run_started" in payload:
            summary["run_started"] = payload["run_started"]
        if payload.get("not_started_explanation"):
            summary["not_started_explanation"] = payload["not_started_explanation"]
        chain[name] = _scrub_local_paths(summary, root)
    return chain


def _predecessor_attempt(root: Path = ROOT) -> dict[str, Any]:
    path = root / PREDECESSOR_ATTEMPT_REL
    if not path.is_file():
        raise RuntimeError("R662R5 predecessor attempt is missing")
    payload = _load_json(path)
    if payload.get("research_id") != PREDECESSOR_RESEARCH_ID:
        raise RuntimeError("R662R5 predecessor attempt identity changed")
    if payload.get("status") != "attempt_1_failed_before_result_publication":
        raise RuntimeError("R662R5 predecessor attempt status changed")
    if payload.get("failed_stage") != "prepublication_review_before_run":
        raise RuntimeError("R662R5 predecessor attempt stage changed")
    failure = payload.get("failure") or {}
    if failure.get("error_type") != "PrePublicationReviewError":
        raise RuntimeError("R662R5 predecessor attempt error type changed")
    if "P2" not in str(failure.get("error") or ""):
        raise RuntimeError("R662R5 predecessor attempt must record a P2 finding")
    detail = str(failure.get("detail") or "")
    if "known_limits" not in detail or "run_budget" not in detail:
        raise RuntimeError("R662R5 predecessor attempt must record budget semantics P2")
    if (payload.get("impact") or {}).get("result_published") is not False:
        raise RuntimeError("R662R5 predecessor attempt published a result")
    if payload.get("run_started") is not False:
        raise RuntimeError("R662R5 predecessor attempt cannot claim a run was started")
    if payload.get("attempted_preregistration") != PREDECESSOR_PREREGISTRATION:
        raise RuntimeError("R662R5 predecessor preregistration binding changed")
    if payload.get("attempted_runner_sha256") != base.sha256(
        _require_file(root, PREDECESSOR_RUNNER)
    ):
        raise RuntimeError("R662R5 predecessor runner bytes changed")
    if payload.get("attempted_preregistration_sha256") != base.verify_sidecar(
        root / PREDECESSOR_PREREGISTRATION
    ):
        raise RuntimeError("R662R5 predecessor preregistration bytes changed")
    if payload.get("r662r4_recovery_runner_sha256") != base.sha256(
        _require_file(root, PREDECESSOR_RUNNER)
    ):
        raise RuntimeError("R662R5 predecessor runner digest binding changed")
    if payload.get("r662r4_recovery_preregistration_sha256") != base.verify_sidecar(
        root / PREDECESSOR_PREREGISTRATION
    ):
        raise RuntimeError("R662R5 predecessor preregistration digest binding changed")
    if not payload.get("traceback") and not payload.get("not_started_explanation"):
        raise RuntimeError("R662R5 predecessor attempt lacks a not-started note")
    if "/Users/" in json.dumps(payload, ensure_ascii=False):
        raise RuntimeError("R662R5 predecessor attempt contains an absolute path")
    paths = _paths(root)
    if paths["predecessor_result"].exists() or paths["predecessor_markdown"].exists():
        raise RuntimeError("R662R4 published a result; R662R5 is not applicable")
    return payload


def _r662r4_attempt_payload(root: Path = ROOT, *, created_at: str | None = None) -> dict[str, Any]:
    prereg_path = root / PREDECESSOR_PREREGISTRATION
    runner_path = root / PREDECESSOR_RUNNER
    r662r3_attempt = _load_json(root / "data/factor_research/research/r662r3_attempt1_failure.json")
    return {
        "schema_version": 1,
        "research_id": PREDECESSOR_RESEARCH_ID,
        "round": PREDECESSOR_RESEARCH_ID,
        "attempt": 1,
        "status": "attempt_1_failed_before_result_publication",
        "created_at": created_at or datetime.now().astimezone().isoformat(timespec="seconds"),
        "failed_stage": "prepublication_review_before_run",
        "failure": {
            "error_type": "PrePublicationReviewError",
            "error": "P2: stale known-limits and run-budget semantics",
            "failed_stage": "prepublication_review_before_run",
            "detail": (
                "R662R4's gates.known_limits inherited the original R662 formal-run "
                "budget sentence, which says the historical design adds 84 formal "
                "backtests. That number belongs to the original R662 design and "
                "conflicts with a recovery round that creates 0 new formal runs. "
                "R662R4 metrics.run_budget also exposed base.run_plan() without a "
                "rename or semantic annotation, so the original experiment design "
                "could be mistaken for the recovery execution budget. These findings "
                "were identified during pre-publication review; the R662R4 --run was "
                "not started."
            ),
        },
        "run_started": False,
        "not_started_explanation": (
            "R662R4 --run was not started; pre-publication review found the P2 known "
            "limits and run-budget semantics issue before execution."
        ),
        "traceback": None,
        "attempted_preregistration": PREDECESSOR_PREREGISTRATION,
        "attempted_preregistration_sha256": base.verify_sidecar(prereg_path),
        "attempted_runner_sha256": base.sha256(runner_path),
        "r662r4_recovery_runner_sha256": base.sha256(runner_path),
        "r662r4_recovery_preregistration_sha256": base.verify_sidecar(prereg_path),
        "predecessor_attempt": "data/factor_research/research/r662r3_attempt1_failure.json",
        "predecessor_attempt_sha256": base.canonical_sha256(r662r3_attempt),
        "impact": {"result_published": False},
    }


def ensure_predecessor_attempt(root: Path = ROOT) -> Path:
    path = root / PREDECESSOR_ATTEMPT_REL
    if not path.exists():
        recovery._write_immutable(path, _r662r4_attempt_payload(root))
    _predecessor_attempt(root)
    return path


def _assert_hash_domains(prereg_path: Path, runner_path: Path, payload: dict[str, Any]) -> None:
    """Validate preregistration and runner hashes in their separate domains."""
    if base.verify_sidecar(prereg_path) != base.sha256(prereg_path):
        raise RuntimeError("preregistration sidecar does not match preregistration bytes")
    if payload.get("runner_sha256") != base.sha256(runner_path):
        raise RuntimeError("preregistration runner bytes differ from the recorded runner hash")


def _known_limits() -> list[str]:
    base_limits = base.known_limits()
    filtered = [
        item for item in base_limits if not any(token in item for token in STALE_BUDGET_TOKENS)
    ]
    if len(filtered) != len(base_limits) - 1:
        raise RuntimeError("R662R5 expected exactly one stale R662 budget limit to remove")
    return [
        *filtered,
        (
            "原 R662 历史计划产生 84 条 manifest（正式回测设计）；R662R5 本轮正式回测新增 0 条，"
            "复用原 84 条 manifest 与 base 12 条，仅执行 96 次确定性 replay。"
        ),
        (
            "R662R4 remains an unreleased frozen preregistration: its --run was not "
            "started after a P2 pre-publication review found stale known_limits budget "
            "wording and an unlabelled metrics.run_budget."
        ),
        (
            "R662R5 binds every original R662 runtime_code_binding file, every "
            "helper_binding runner and every runtime.* input path, plus the base/"
            "R662B/R662R2/R662R3/R662R4 runner and preregistration bytes, before "
            "freeze and on every preflight."
        ),
        (
            "The 84 saved R662 manifests retain result summaries but not curves; "
            "replay verification is limited to summary statistics and trade counts."
        ),
        (
            "The 12 base records are replayed with curve SHA, stats and trade-count "
            "checks against their published evidence."
        ),
        (
            "R662R5 is a publication/recovery correction, not a new alpha experiment "
            "or independent out-of-sample test."
        ),
    ]


def _preregistration_payload(root: Path = ROOT) -> dict[str, Any]:
    predecessor = _load_json(root / PREDECESSOR_PREREGISTRATION)
    attempt = _predecessor_attempt(root)
    dependency = _runner_dependency_binding(root)
    records = recovery.recovery_manifest_records(root)
    if len(records) != REUSED_ORIGINAL_FORMAL_RUN_COUNT:
        raise RuntimeError("R662R5 saved manifest count changed")
    predecessor_binding = predecessor["parameters"]["recovery_binding"]
    if records != predecessor_binding["manifest_records"]:
        raise RuntimeError("R662R5 saved manifest identities changed")
    runtime_binding = collect_binding_manifest(root)

    question = (
        "能否在不改变 R662 冻结因子、方向、权重、窗口、成本、执行和选择口径的前提下，"
        "修正恢复轮次的预算语义（本轮 0 条新增正式回测、84 条原 manifest 与 12 条 base "
        "证据复用、96 次确定性 replay），并完整绑定 R662R4 及此前 runner/preregistration "
        "与当前 runtime/helper 字节后发布同一实验？"
    )
    hypothesis = (
        "R662R4 的失败仅是发布前审查发现的已知限制旧预算语义与 metrics.run_budget "
        "未标注问题；若当前 runtime/helper 字节与原 R662 预注册一致，R662R4 及此前依赖"
        "字节保持不变，且 84 条 manifest 与 12 条 base 的 96 次确定性重放全部匹配，"
        "则可发布同一冻结实验，不产生新的收益样本或选择。"
    )
    evidence_counts = dict(EVIDENCE_COUNTS)
    failure_chain = _sanitized_failure_chain(root)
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
            "r662r4_predecessor_preregistration_sha256": base.verify_sidecar(
                root / PREDECESSOR_PREREGISTRATION
            ),
            "r662r4_predecessor_runner_sha256": base.sha256(root / PREDECESSOR_RUNNER),
            "r662r4_predecessor_attempt_sha256": base.canonical_sha256(attempt),
            "r662r5_recovery_adapter_sha256": base.sha256(Path(__file__).resolve()),
            "r662_original_runner_sha256": dependency["base_runner_sha256"],
            "r662b_recovery_runner_sha256": dependency["r662b_recovery_runner_sha256"],
            "r662r2_recovery_runner_sha256": dependency["r662r2_recovery_runner_sha256"],
            "r662r3_recovery_runner_sha256": dependency["r662r3_recovery_runner_sha256"],
            "r662r4_recovery_runner_sha256": dependency["r662r4_recovery_runner_sha256"],
            "r662r5_runtime_binding_manifest_sha256": base.canonical_sha256(runtime_binding),
        },
        "parameters": {
            **predecessor["parameters"],
            "research_id": RESEARCH_ID,
            "question": question,
            "hypothesis": hypothesis,
            "known_limits": _known_limits(),
            "run_budget_semantics": dict(RUN_BUDGET_SEMANTICS),
            "recovery_run_budget": dict(RECOVERY_RUN_BUDGET),
            "engineering_failure_chain": failure_chain,
            "runtime_binding_verification": runtime_binding,
            "recovery_binding": {
                **predecessor_binding,
                "predecessor_research_id": PREDECESSOR_RESEARCH_ID,
                "predecessor_research_ids": [
                    *predecessor_binding.get("predecessor_research_ids", []),
                    PREDECESSOR_RESEARCH_ID,
                ],
                "predecessor_runner": PREDECESSOR_RUNNER,
                "predecessor_runner_sha256": dependency["r662r4_recovery_runner_sha256"],
                "predecessor_preregistration": PREDECESSOR_PREREGISTRATION,
                "predecessor_preregistration_sha256": base.verify_sidecar(
                    root / PREDECESSOR_PREREGISTRATION
                ),
                "predecessor_attempt": PREDECESSOR_ATTEMPT_REL,
                "predecessor_attempt_sha256": base.canonical_sha256(attempt),
                "base_runner_sha256": dependency["base_runner_sha256"],
                "base_original_runner_sha256": dependency["base_original_runner_sha256"],
                "r662b_recovery_runner_sha256": dependency["r662b_recovery_runner_sha256"],
                "r662b_replay_runner_sha256": dependency["r662b_replay_runner_sha256"],
                "r662r2_recovery_runner_sha256": dependency["r662r2_recovery_runner_sha256"],
                "r662r3_recovery_runner_sha256": dependency["r662r3_recovery_runner_sha256"],
                "r662r4_recovery_runner_sha256": dependency["r662r4_recovery_runner_sha256"],
                "r662r4_recovery_preregistration_sha256": dependency[
                    "r662r4_recovery_preregistration_sha256"
                ],
                "runner_dependencies": dependency["runner_dependencies"],
                "preregistration_binding": dependency["preregistration_binding"],
                "evidence_count_semantics": evidence_counts,
                "recovery_run_budget": dict(RECOVERY_RUN_BUDGET),
                "run_budget_semantics": dict(RUN_BUDGET_SEMANTICS),
                "full_runtime_binding_verification_sha256": base.canonical_sha256(runtime_binding),
                **evidence_counts,
            },
        },
        "gates": {
            **predecessor["gates"],
            "known_limits": _known_limits(),
            "run_budget_semantics": dict(RUN_BUDGET_SEMANTICS),
            "recovery_policy": (
                "same frozen experiment; replay-derived metrics only; no rerun or reselection"
            ),
            "runtime_binding_policy": (
                "original R662 runtime_code_binding files, helper_binding runner hashes "
                "and all runtime.* input paths are checked against actual bytes before "
                "freeze and on every preflight; base/R662B/R662R2/R662R3/R662R4 runner "
                "and preregistration bytes are also checked"
            ),
        },
        "falsification_checks": [
            *predecessor["falsification_checks"],
            "R662R4 remains an immutable failed pre-publication review; its runner, preregistration and existing files are not modified",
            "R662R4 attempt1 records result_published=false and states that its --run was not started",
            "base original, R662B replay, R662R2, R662R3 and R662R4 runner actual bytes are bound directly",
            "every original R662 runtime_code_binding file matches its recorded sha256",
            "every helper_binding runner script matches its recorded sha256",
            "every runtime.* input path matches its recorded sha256",
            "helper_binding combined_sha256 is recomputed from the actual helper binding document",
            "all 84 saved manifests are replayed through the verified R662R3 replay_with_metrics helper",
            "all 12 base records are replayed through base.replay_reused_curves with curve SHA checks",
            "all original summaries, trade counts and base curve sha checks remain exact",
            "new_formal_run_count=0, reused_original_formal_run_count=84, reused_base_run_count=12, replay_count=96",
            "Markdown reports 本轮新增正式0, 复用原R662 manifest84, 复用base12, 确定性replay96",
            "Markdown renders the actual R662R5 _known_limits and contains no stale original formal-run budget sentence",
        ],
    }
    return base.ResearchPreregistration.model_validate(payload).model_dump(mode="json")


def freeze(root: Path = ROOT) -> Path:
    ensure_predecessor_attempt(root)
    path = _paths(root)["prereg"]
    recovery._write_immutable(path, _preregistration_payload(root))
    return path


def _verify(root: Path = ROOT, *, with_prepared: bool = True) -> dict[str, Any]:
    paths = _paths(root)
    prereg = base.ResearchPreregistration.model_validate_json(paths["prereg"].read_bytes())
    _assert_hash_domains(paths["prereg"], Path(__file__).resolve(), prereg.model_dump(mode="json"))
    if prereg.research_id != RESEARCH_ID or prereg.research_type != RESEARCH_TYPE:
        raise RuntimeError("R662R5 research identity changed")
    runtime_binding = _verify_binding_manifest(prereg, root)
    original = _load_json(root / base.RESEARCH_PREREGISTRATION)
    for key in DESIGN_PARAMETER_KEYS:
        if prereg.parameters.get(key) != original["parameters"].get(key):
            raise RuntimeError(f"R662R5 changed frozen R662 design: {key}")
    if prereg.parameters.get("known_limits") != _known_limits():
        raise RuntimeError("R662R5 known_limits changed")
    if prereg.parameters.get("run_budget_semantics") != RUN_BUDGET_SEMANTICS:
        raise RuntimeError("R662R5 run_budget_semantics changed")
    if prereg.parameters.get("recovery_run_budget") != RECOVERY_RUN_BUDGET:
        raise RuntimeError("R662R5 recovery_run_budget changed")
    binding = prereg.parameters["recovery_binding"]
    records = recovery.recovery_manifest_records(root)
    if records != binding["manifest_records"]:
        raise RuntimeError("R662R5 saved manifest grid changed")
    attempt = _predecessor_attempt(root)
    if binding.get("predecessor_attempt_sha256") != base.canonical_sha256(attempt):
        raise RuntimeError("R662R5 predecessor attempt changed")
    dependency = _runner_dependency_binding(root)
    if binding.get("runner_dependencies") != dependency["runner_dependencies"]:
        raise RuntimeError("R662R5 runner dependency binding changed")
    if binding.get("preregistration_binding") != dependency["preregistration_binding"]:
        raise RuntimeError("R662R5 preregistration dependency binding changed")
    for key in (
        "base_runner_sha256",
        "r662b_recovery_runner_sha256",
        "r662r2_recovery_runner_sha256",
        "r662r3_recovery_runner_sha256",
        "r662r4_recovery_runner_sha256",
        "r662r4_recovery_preregistration_sha256",
    ):
        if binding.get(key) != dependency[key]:
            raise RuntimeError(f"R662R5 runner dependency changed: {key}")
    if binding.get("predecessor_runner_sha256") != dependency["r662r4_recovery_runner_sha256"]:
        raise RuntimeError("R662R5 predecessor runner binding changed")
    if binding.get("predecessor_preregistration_sha256") != base.verify_sidecar(
        root / PREDECESSOR_PREREGISTRATION
    ):
        raise RuntimeError("R662R5 predecessor preregistration binding changed")
    if paths["predecessor_result"].exists() or paths["predecessor_markdown"].exists():
        raise RuntimeError("R662R4 result appeared; R662R5 is not applicable")
    base_binding = base._verify_binding(root, with_prepared=with_prepared)
    if base_binding["preregistration_sha256"] != base.verify_sidecar(
        root / base.RESEARCH_PREREGISTRATION
    ):
        raise RuntimeError("R662R5 original R662 preregistration changed")
    if (
        prereg.input_hashes.get("r662_original_preregistration_sha256")
        != base_binding["preregistration_sha256"]
    ):
        raise RuntimeError("R662R5 original R662 preregistration input binding changed")
    return {
        **base_binding,
        "r662r5_preregistration_sha256": base.verify_sidecar(paths["prereg"]),
        "recovery": binding,
        "dependency": dependency,
        "runtime_binding": runtime_binding,
    }


def preflight(root: Path = ROOT) -> dict[str, Any]:
    binding = _verify(root)
    runtime_binding = binding["runtime_binding"]
    return {
        "research_id": RESEARCH_ID,
        "status": "pass",
        "preregistration_sha256": binding["r662r5_preregistration_sha256"],
        "saved_original_formal_runs": REUSED_ORIGINAL_FORMAL_RUN_COUNT,
        "base_reused_runs": REUSED_BASE_RUN_COUNT,
        "replay_runs": REPLAY_COUNT,
        "new_formal_run_count": NEW_FORMAL_RUN_COUNT,
        "reused_original_formal_run_count": REUSED_ORIGINAL_FORMAL_RUN_COUNT,
        "reused_base_run_count": REUSED_BASE_RUN_COUNT,
        "new_return_runs_executed": 0,
        "r662r4_preflight_failure_bound": True,
        "base_runner_sha256": binding["dependency"]["base_runner_sha256"],
        "r662b_runner_sha256": binding["dependency"]["r662b_recovery_runner_sha256"],
        "r662r2_runner_sha256": binding["dependency"]["r662r2_recovery_runner_sha256"],
        "r662r3_runner_sha256": binding["dependency"]["r662r3_recovery_runner_sha256"],
        "r662r4_runner_sha256": binding["dependency"]["r662r4_recovery_runner_sha256"],
        "r662r4_preregistration_sha256": binding["dependency"][
            "r662r4_recovery_preregistration_sha256"
        ],
        "r662b_runner_matches_own_prereg": binding["dependency"]["preregistration_binding"][
            "r662b"
        ]["runner_hash_matches"],
        "runtime_code_files_verified": len(runtime_binding["runtime_code_files"]),
        "helper_runner_files_verified": len(runtime_binding["helper_runner_files"]),
        "runtime_input_files_verified": len(runtime_binding["runtime_input_files"]),
        "helper_combined_sha256": runtime_binding["helper_combined_sha256"],
        "original_experiment_run_budget_counts": base.run_plan()["counts"],
        "recovery_run_budget": dict(RECOVERY_RUN_BUDGET),
        "run_budget_semantics": dict(RUN_BUDGET_SEMANTICS),
        "frozen_design_unchanged": True,
        "markdown_budget_semantics": (
            "本轮新增正式0，复用原R662 manifest84，复用base12，确定性replay96"
        ),
        "score_fingerprint": binding["prepared"]["score_fingerprint"],
        "output_policy": base.output_policy(),
    }


def replay_with_metrics(
    binding: dict[str, Any],
    record: dict[str, Any],
    hs300: dict[str, float],
    equal_weight: dict[str, float],
) -> dict[str, Any]:
    return r4.replay_with_metrics(binding, record, hs300, equal_weight)


def assemble_replayed_runs(
    binding: dict[str, Any],
    hs300: dict[str, float],
    equal_weight: dict[str, float],
) -> dict[str, dict[str, Any]]:
    formal_new: dict[str, dict[str, Any]] = {}
    for record in binding["recovery"]["manifest_records"]:
        formal_new[record["key"]] = replay_with_metrics(binding, record, hs300, equal_weight)
    base_replayed = base.replay_reused_curves(binding)
    all_runs = {**base_replayed, **formal_new}
    if len(all_runs) != REPLAY_COUNT:
        raise RuntimeError("R662R5 assembled evidence count changed")
    return all_runs


def _verification_summary(
    formal_new: dict[str, dict[str, Any]],
    base_replayed: dict[str, dict[str, Any]],
) -> dict[str, bool]:
    original_summary_and_trade_count = all(
        bool((run.get("replay_checks") or {}).get("stats_match"))
        and bool((run.get("replay_checks") or {}).get("trade_count_match"))
        for run in formal_new.values()
    )
    base_curve_sha = all(
        bool((run.get("replay_checks") or {}).get("curve_sha_match"))
        for run in base_replayed.values()
    )
    base_stats_and_trade_count = all(
        bool((run.get("replay_checks") or {}).get("stats_match"))
        and bool((run.get("replay_checks") or {}).get("trade_count_match"))
        for run in base_replayed.values()
    )
    return {
        "original_summary_and_trade_count_all_exact": original_summary_and_trade_count,
        "base_curve_sha_all_exact": base_curve_sha,
        "base_stats_and_trade_count_all_exact": base_stats_and_trade_count,
        "all_replays_exact": (
            original_summary_and_trade_count and base_curve_sha and base_stats_and_trade_count
        ),
    }


def render_markdown(
    metrics: dict[str, Any],
    *,
    research_id: str,
    generated_at: str,
    known_limits: list[str],
    negative_knowledge: list[str],
) -> str:
    render_metrics = {**metrics, "run_budget": base.run_plan()}
    markdown = r662r3.render_markdown(
        render_metrics,
        research_id=research_id,
        generated_at=generated_at,
        known_limits=known_limits,
        negative_knowledge=negative_knowledge,
    )
    lines: list[str] = []
    replaced = False
    for line in markdown.splitlines():
        if line.startswith("- 证据预算："):
            line = (
                "- 证据预算：本轮新增正式"
                f"{NEW_FORMAL_RUN_COUNT}，复用原R662 manifest"
                f"{REUSED_ORIGINAL_FORMAL_RUN_COUNT}，复用base"
                f"{REUSED_BASE_RUN_COUNT}，确定性replay{REPLAY_COUNT}。"
            )
            replaced = True
        lines.append(line)
    if not replaced:
        raise RuntimeError("R662R5 Markdown evidence budget line is missing")
    markdown = "\n".join(lines) + "\n"
    markdown = markdown.replace(
        "# R662R3 增量因子冻结证据恢复",
        "# R662R5 增量因子冻结证据恢复",
        1,
    )
    missing = [item for item in known_limits if item not in markdown]
    if missing:
        raise RuntimeError(f"R662R5 Markdown did not render actual known_limits: {missing[:1]}")
    if any(token in markdown for token in STALE_BUDGET_TOKENS):
        raise RuntimeError("R662R5 Markdown contains a stale original formal-run budget sentence")
    return markdown


def publish(root: Path = ROOT) -> dict[str, Any]:
    binding = _verify(root)
    loaded = binding["prepared"]
    run_binding = {**loaded, "root": root, "source_binding": binding["source_binding"]}
    hs300 = base._r644()._r554()._load_hs300_returns(loaded["service"])
    equal_weight = base._r644()._r554()._load_equal_weight_returns(loaded["candidate_panel"])
    formal_new: dict[str, dict[str, Any]] = {}
    records = binding["recovery"]["manifest_records"]
    for index, record in enumerate(records, start=1):
        print(f"R662R5: replaying saved {index}/84 {record['key']}", flush=True)
        formal_new[record["key"]] = replay_with_metrics(run_binding, record, hs300, equal_weight)
    base_replayed = base.replay_reused_curves(run_binding)
    all_runs = {**base_replayed, **formal_new}
    if len(all_runs) != REPLAY_COUNT:
        raise RuntimeError("R662R5 assembled evidence count changed")
    verification = _verification_summary(formal_new, base_replayed)
    if not all(verification.values()):
        raise RuntimeError(f"R662R5 replay verification failed: {verification}")

    selection, selection_details = base.train_only_selection(all_runs)
    validation = base.validation_confirmation(selection, all_runs)
    performance = base.performance_analysis(all_runs, hs300, loaded["runtime_fixed"]["industries"])
    standard_validation = base.standard_validation_analysis(all_runs, selection, validation)
    disposition_rows = base.dispositions(
        selection, validation, performance, loaded["score_diagnostics"]
    )
    status_counts: dict[str, int] = {}
    for row in disposition_rows:
        status = str(row["status"])
        status_counts[status] = status_counts.get(status, 0) + 1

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
        "original_experiment_run_budget": {
            **base.run_plan(),
            "semantics": "original_r662_design_only_not_recovery_execution_budget",
        },
        "run_budget_semantics": dict(RUN_BUDGET_SEMANTICS),
        "recovery_run_budget": dict(RECOVERY_RUN_BUDGET),
        "recovery_binding": binding["recovery"],
        "recovery_verification": verification,
        "runs": [base._public_run(all_runs[key]) for key in sorted(all_runs)],
    }
    gate_results = {
        "active_version": None,
        "new_formal_run_count": NEW_FORMAL_RUN_COUNT,
        "reused_original_formal_run_count": REUSED_ORIGINAL_FORMAL_RUN_COUNT,
        "reused_base_run_count": REUSED_BASE_RUN_COUNT,
        "published_evidence_records": REPLAY_COUNT,
        "replay_count": REPLAY_COUNT,
        "new_return_runs_executed": 0,
        "all_replays_exact": verification["all_replays_exact"],
        "original_summary_and_trade_count_checks": verification[
            "original_summary_and_trade_count_all_exact"
        ],
        "base_curve_sha_checks": verification["base_curve_sha_all_exact"],
        "selected_variant": selection["selected_variant"],
        "selection_policy": selection["selection_policy"],
        "return_pareto_frontier": selection["return_pareto_frontier"],
        "validation_confirmation": validation,
        "disposition_status_counts": status_counts,
        "candidate_coverage": loaded["candidate_coverage"],
        "score_diagnostics": loaded["score_diagnostics"],
        "standard_validation_status": standard_validation["parameter_mc"]["status"],
        "research_gate_conclusion": "diagnostic_only_recovered_frozen_runs_no_reselection",
        "run_budget_semantics": dict(RUN_BUDGET_SEMANTICS),
        "recovery_run_budget": dict(RECOVERY_RUN_BUDGET),
    }
    negative = [
        "R662, R662A, R662B, R662R, R662R2, R662R3 and R662R4 all failed before result publication; R662R5 preserves their engineering negative knowledge.",
        "R662R4 --run was not started; its P2 known-limits and run-budget semantics failure is recorded rather than resumed.",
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
            "preregistration_sha256": binding["r662r5_preregistration_sha256"],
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
                    root / "data/factor_research/research/r657a_k6_cash_quality_result.json"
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
    equal_weight = base._r644()._r554()._load_equal_weight_returns(loaded["candidate_panel"])
    run = replay_with_metrics(run_binding, record, hs300, equal_weight)
    checks = run.get("replay_checks") or {}
    if not checks or not all(bool(value) for value in checks.values()):
        raise RuntimeError("R662R5 smoke replay checks failed")
    metrics = run.get("metrics")
    if not isinstance(metrics, dict) or not metrics:
        raise RuntimeError("R662R5 smoke replay metrics missing")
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
        raise ValueError("R662R5 attempt requires a full traceback")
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
        "created_at": created_at or datetime.now().astimezone().isoformat(timespec="seconds"),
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
        "r662r4_recovery_runner_sha256": base.sha256(ROOT / r4.RUNNER),
        "reused_failed_r662r4_run": False,
        "impact": {"result_published": False},
    }
    recovery._write_immutable(paths["attempt"], payload)
    return paths["attempt"]


def run_with_attempt(root: Path = ROOT) -> dict[str, Any]:
    paths = _paths(root)
    if paths["result"].exists() or paths["markdown"].exists():
        raise FileExistsError("R662R5 result already exists")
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
        parser.error("choose --freeze-preregistration, --preflight, --smoke-replay or --run")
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
