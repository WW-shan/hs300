#!/usr/bin/env python3
"""R664B: recover frozen R664 evidence and correct pre-publication semantics.

R664 completed its frozen 84 new formal historical runs, then failed while
rendering the flattened evidence budget before any result was published. This
recovery creates no new formal runs, preserves every score/execution identity,
and uses a train-only risk-return Pareto protocol fixed before replayed returns
are inspected. It remains diagnostic-only, with no orders or production state.
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

import research_r664_factor_reuse as base  # noqa: E402
import research_r664a_analysis as analysis  # noqa: E402
import research_r664a_recovery as recovery  # noqa: E402

RESEARCH_ID = "R664B"
RESEARCH_TYPE = "diagnostic_simulation"
RUNNER = "scripts/research_r664b_factor_reuse.py"
RESEARCH_PREREGISTRATION = "data/factor_research/research/r664b_factor_reuse_preregistration.json"
PREDECESSOR_PREREGISTRATION = base.RESEARCH_PREREGISTRATION
PREDECESSOR_ATTEMPT = "data/factor_research/research/r664_factor_reuse_attempt.json"
RECOVERY_PREDECESSOR_PREREGISTRATION = (
    "data/factor_research/research/r664a_factor_reuse_preregistration.json"
)
RECOVERY_PREDECESSOR_ATTEMPT = "data/factor_research/research/r664a_attempt1_failure.json"
RECOVERY_RUN_BUDGET = {
    "scope": "recovery_replay_only",
    "new_formal_run_count": 0,
    "reused_original_formal_run_count": 84,
    "reused_base_run_count": 12,
    "replay_count": 96,
    "note": "R664B reuses R664's 84 saved manifests and 12 base records; it creates no new formal runs.",
}
SCORE_FIELDS = base.SCORE_FIELDS
VARIANT_ORDER = base.VARIANT_ORDER
NEW_VARIANTS = base.NEW_VARIANTS
BASE_VARIANT = base.BASE_VARIANT


def _paths(root: Path = ROOT) -> dict[str, Path]:
    research = root / "data/factor_research/research"
    return {
        "root": root,
        "data": root / "data",
        "research": research,
        "prereg": root / RESEARCH_PREREGISTRATION,
        "result": research / "r664b_factor_reuse_result.json",
        "markdown": research / "r664b_factor_reuse_result.md",
        "attempt": research / "r664b_attempt1_failure.json",
    }


def _source_records(root: Path = ROOT) -> list[dict[str, Any]]:
    path = root / PREDECESSOR_ATTEMPT
    if base.verify_sidecar(path) != base.sha256(path):
        raise RuntimeError("R664B predecessor attempt hash is invalid")
    attempt = json.loads(path.read_text(encoding="utf-8"))
    expected = {
        "research_id": "R664",
        "status": "attempt_1_failed_before_result_publication",
        "attempted_preregistration": PREDECESSOR_PREREGISTRATION,
        "attempted_preregistration_sha256": base.verify_sidecar(root / PREDECESSOR_PREREGISTRATION),
        "attempted_runner_sha256": base.sha256(root / base.RUNNER),
    }
    if any(attempt.get(key) != value for key, value in expected.items()):
        raise RuntimeError("R664B predecessor attempt identity mismatch")
    if (attempt.get("impact") or {}).get("result_published") is not False:
        raise RuntimeError("R664B requires an unpublished predecessor")
    if (root / "data/factor_research/research/r664_factor_reuse_result.json").exists():
        raise RuntimeError("R664B predecessor unexpectedly has a published result")
    rows = [
        row for row in attempt.get("observed_manifests") or [] if row.get("kind") == "new_formal"
    ]
    if len(rows) != 84:
        raise RuntimeError("R664B requires exactly 84 saved new-formal records")
    required = {"variant", "window", "cost", "phase", "run_id", "manifest_path", "manifest_sha256"}
    keys = [f"{row['variant']}|{row['window']}|{row['cost']}" for row in rows]
    if any(not required <= row.keys() for row in rows) or len(set(keys)) != 84:
        raise RuntimeError("R664B saved records are incomplete or duplicated")
    if set(keys) != base._expected_run_keys() - {
        key for key in base._expected_run_keys() if key.startswith(f"{BASE_VARIANT}|")
    }:
        raise RuntimeError("R664B saved grid differs from the frozen R664 design")
    records = []
    for row, key in zip(rows, keys, strict=True):
        item = dict(row)
        item["key"] = key
        records.append(item)
    return records


def selection_protocol() -> dict[str, Any]:
    return {
        "selection_scope": "train_only",
        "selection_windows": ["f1", "f2", "f3"],
        "selection_cost": "2x",
        "base_role": "reference_control_not_selection_candidate",
        "point_eligibility": (
            "positive mean incremental annual excess, positive compounded incremental return, "
            "finite positive minimum fold incremental Sharpe; any unknown fold is ineligible"
        ),
        "stage_1": (
            "among all eligible points, maximize mean incremental annual excess, minimum fold "
            "incremental Sharpe and worst-fold MDD in a risk-return Pareto; no return-only prefilter"
        ),
        "stage_2": (
            "among eligible risk-return frontier points, maximize mean incremental annual excess, "
            "then minimum fold incremental Sharpe, compounded incremental return and mean Sharpe"
        ),
        "return_only_pareto_role": "diagnostic_audit_only_not_a_prefilter",
        "validation_role": "confirm_only_no_reselection",
        "recent_role": "disclosure_only_no_reselection",
        "validation_used_for_selection": False,
        "recent_used_for_selection": False,
        "monthly_positive_or_low_mdd_is_a_hard_gate": False,
        "change_from_predecessor": (
            "R664's return-only Pareto prefilter could discard the sole risk-compensated point; "
            "R664B assesses every point before its risk-return Pareto. This correction is based "
            "on synthetic boundary tests, not observed R664 returns."
        ),
    }


def _preregistration_payload(root: Path = ROOT) -> dict[str, Any]:
    path = root / PREDECESSOR_PREREGISTRATION
    original_hash = base.verify_sidecar(path)
    original_runner_hash = base.sha256(root / base.RUNNER)
    original = base.ResearchPreregistration.model_validate_json(path.read_bytes())
    if original.runner_sha256 != original_runner_hash:
        raise RuntimeError("R664B predecessor runner hash changed")
    records = _source_records(root)
    current = recovery.recovery_binding(records, root)
    parameters = copy.deepcopy(original.parameters)
    parameters["original_design_run_budget"] = copy.deepcopy(parameters.get("run_budget"))
    parameters["run_budget"] = copy.deepcopy(RECOVERY_RUN_BUDGET)
    parameters["recovery_run_budget"] = copy.deepcopy(RECOVERY_RUN_BUDGET)
    parameters["recovery_binding"] = current
    parameters["recovery_lineage"] = {
        "original_research_id": "R664",
        "immediate_predecessor_research_id": "R664A",
        "immediate_predecessor_preregistration": RECOVERY_PREDECESSOR_PREREGISTRATION,
        "immediate_predecessor_preregistration_sha256": base.verify_sidecar(
            root / RECOVERY_PREDECESSOR_PREREGISTRATION
        ),
        "immediate_predecessor_attempt": RECOVERY_PREDECESSOR_ATTEMPT,
        "immediate_predecessor_attempt_sha256": base.verify_sidecar(
            root / RECOVERY_PREDECESSOR_ATTEMPT
        ),
        "selection_protocol_unchanged": True,
        "reason": "R664A completed all 96 read-only replays then failed only in a boolean aggregation before publication.",
    }
    parameters["selection_protocol"] = selection_protocol()
    parameters["bound_research_helpers"] = {
        helper_path: {
            "sha256": base.sha256(ROOT / helper_path),
            "role": role,
            "owner_research_id": RESEARCH_ID,
        }
        for helper_path, role in (
            ("scripts/research_r664a_analysis.py", "pure_train_selection_and_disposition"),
            ("scripts/research_r664a_recovery.py", "saved_manifest_typed_config_read_only_replay"),
        )
    }
    parameters["validation_policy"] = {
        **(parameters.get("validation_policy") or {}),
        "unconfirmed_disposition": "selected_unconfirmed",
        "confirmed_variant_when_unconfirmed": None,
    }
    parameters["diagnostic_policy"] = {
        **(parameters.get("diagnostic_policy") or {}),
        "zero_is_a_real_ranking_value": True,
        "unknown_metrics_are_never_zero_filled": True,
        "base_reference_excess_sharpe": analysis.BASE_EXCESS_SHARPE_PROXY_DEFINITION,
    }
    payload = original.model_dump(mode="json")
    payload.update(
        {
            "research_id": RESEARCH_ID,
            "runner": RUNNER,
            "runner_sha256": base.sha256(Path(__file__).resolve()),
            "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "question": "在不新增正式回测、不改变评分/执行/候选的前提下，能否精确恢复 R664 的 84 条正式 manifest，并用预先修正的收益—风险 Pareto 规则输出完整诊断？",
            "hypothesis": "R664 的失败仅是发布前报告键错误；R664B 只恢复既有证据，并用合成边界已验证的风险补偿选择协议纠正潜在的 return-only 漏选。",
            "parameters": parameters,
            "input_hashes": {
                **original.input_hashes,
                "r664_original_preregistration_sha256": original_hash,
                "r664_original_runner_sha256": original_runner_hash,
                "r664_attempt_sha256": base.verify_sidecar(root / PREDECESSOR_ATTEMPT),
                "r664a_preregistration_sha256": base.verify_sidecar(
                    root / RECOVERY_PREDECESSOR_PREREGISTRATION
                ),
                "r664a_attempt_sha256": base.verify_sidecar(root / RECOVERY_PREDECESSOR_ATTEMPT),
                "r664_saved_manifest_set_sha256": base.canonical_sha256(records),
                "r664a_recovery_module_sha256": base.sha256(ROOT / recovery.__file__),
                "r664a_analysis_module_sha256": base.sha256(ROOT / analysis.__file__),
            },
            "falsification_checks": [
                *original.falsification_checks,
                "R664B creates zero new formal runs and replays exactly 96 records",
                "every saved manifest hash, run id, typed config and saved/passed/passed status is verified",
                "all candidate points are assessed before risk-return Pareto; return-only Pareto never prefilters",
                "unknown or nonfinite incremental metrics cannot become zero or eligible",
                "validation failure produces selected_unconfirmed and confirmed_variant=null",
                "Markdown uses the flattened recovery run budget, not run_budget.counts",
            ],
            "output_policy": base.output_policy(),
        }
    )
    return base.ResearchPreregistration.model_validate(payload).model_dump(mode="json")


def freeze_preregistration(root: Path = ROOT) -> Path:
    paths = _paths(root)
    payload = _preregistration_payload(root)
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    base._write_immutable(paths["prereg"], raw)
    return paths["prereg"]


def _verify(root: Path = ROOT) -> dict[str, Any]:
    paths = _paths(root)
    prereg = base.ResearchPreregistration.model_validate_json(paths["prereg"].read_bytes())
    if prereg.research_id != RESEARCH_ID or prereg.research_type != RESEARCH_TYPE:
        raise RuntimeError("R664B identity mismatch")
    if prereg.runner_sha256 != base.sha256(Path(__file__).resolve()):
        raise RuntimeError("R664B runner differs from frozen bytes")
    base.verify_sidecar(paths["prereg"])
    records = _source_records(root)
    current = recovery.recovery_binding(records, root)
    if prereg.parameters.get("recovery_binding") != current:
        raise RuntimeError("R664B recovery binding changed")
    if prereg.parameters.get("recovery_run_budget") != RECOVERY_RUN_BUDGET:
        raise RuntimeError("R664B recovery execution budget changed")
    if prereg.parameters.get("selection_protocol") != selection_protocol():
        raise RuntimeError("R664B selection protocol changed")
    if prereg.parameters.get("recovery_lineage") != {
        "original_research_id": "R664",
        "immediate_predecessor_research_id": "R664A",
        "immediate_predecessor_preregistration": RECOVERY_PREDECESSOR_PREREGISTRATION,
        "immediate_predecessor_preregistration_sha256": base.verify_sidecar(
            root / RECOVERY_PREDECESSOR_PREREGISTRATION
        ),
        "immediate_predecessor_attempt": RECOVERY_PREDECESSOR_ATTEMPT,
        "immediate_predecessor_attempt_sha256": base.verify_sidecar(
            root / RECOVERY_PREDECESSOR_ATTEMPT
        ),
        "selection_protocol_unchanged": True,
        "reason": "R664A completed all 96 read-only replays then failed only in a boolean aggregation before publication.",
    }:
        raise RuntimeError("R664B recovery lineage changed")
    for key, expected in {
        "r664_original_preregistration_sha256": base.verify_sidecar(
            root / PREDECESSOR_PREREGISTRATION
        ),
        "r664_original_runner_sha256": base.sha256(root / base.RUNNER),
        "r664_attempt_sha256": base.verify_sidecar(root / PREDECESSOR_ATTEMPT),
        "r664_saved_manifest_set_sha256": base.canonical_sha256(records),
        "r664a_recovery_module_sha256": base.sha256(ROOT / recovery.__file__),
        "r664a_analysis_module_sha256": base.sha256(ROOT / analysis.__file__),
    }.items():
        if prereg.input_hashes.get(key) != expected:
            raise RuntimeError(f"R664B input binding changed: {key}")
    # Verify the original data, factor-set and prepared score contract without
    # replacing its immutable preregistration with this recovery preregistration.
    original_binding = base._verify_binding(root, with_prepared=True)
    loaded = original_binding["prepared"]
    for key in base.ALL_WINDOWS:
        if (
            prereg.input_hashes.get(f"kline_daily_enriched_window_{key}")
            != original_binding["source_binding"]["input_hashes"][
                f"kline_daily_enriched_window_{key}"
            ]
        ):
            raise RuntimeError(f"R664B kline binding changed: {key}")
    if prereg.parameters.get("prepared_matrix_binding") != original_binding[
        "preregistration"
    ].parameters.get("prepared_matrix_binding"):
        raise RuntimeError("R664B prepared binding differs from R664")
    return {"prereg": prereg, "loaded": loaded, "recovery": current, "original": original_binding}


def preflight(root: Path = ROOT) -> dict[str, Any]:
    verified = _verify(root)
    records = verified["recovery"]["records"]
    return {
        "status": "pass",
        "research_id": RESEARCH_ID,
        "new_formal_run_count": 0,
        "saved_original_manifest_count": len(records),
        "base_replay_count": 12,
        "replay_count": 96,
        "score_fingerprint": verified["loaded"]["score_fingerprint"],
        "candidate_coverage": verified["loaded"]["candidate_coverage"],
        "selection_protocol": selection_protocol(),
        "output_policy": base.output_policy(),
    }


def train_only_selection(
    all_runs: dict[str, dict[str, Any]],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Compose pure R664B aggregation without mutating the frozen R664 module."""
    base_point = analysis.aggregate_fold_point(BASE_VARIANT, all_runs)
    points = [
        analysis.aggregate_incremental_fold_point(variant, all_runs) for variant in NEW_VARIANTS
    ]
    selection = analysis.select_incremental_risk_return(points)
    p_values: list[float] = []
    for variant in NEW_VARIANTS:
        fold_daily = [
            base._aligned_daily_return_difference(
                all_runs[f"{variant}|{fold['id']}|2x"],
                all_runs[f"{BASE_VARIANT}|{fold['id']}|2x"],
            ).tolist()
            for fold in base.FOLDS
        ]
        nw = base._r649c()._boundary_aware_newey_west(fold_daily, lag=20)
        p_values.append(float(nw["p_value"]))
    q_values = base.stats_v2.bh_fdr_qvalues(p_values)
    for point, p_value, q_value in zip(points, p_values, q_values, strict=True):
        point["p_value"] = round(p_value, 12)
        point["q_value"] = round(float(q_value), 12) if q_value is not None else None
        point["bh_significant_q_le_0p20"] = q_value is not None and float(q_value) <= 0.20
    return selection, {
        "points": points,
        "base_reference": base_point,
        "bh_fdr": {
            "family_size": len(NEW_VARIANTS),
            "method": "boundary_aware_newey_west_lag20_then_bh",
            "series": "aligned daily candidate-minus-base returns",
            "base_variant": BASE_VARIANT,
            "p_values": {point["parameter"]: point["p_value"] for point in points},
            "q_values": {point["parameter"]: point["q_value"] for point in points},
            "role": "diagnostic_only_no_veto",
        },
    }


def performance_analysis(
    all_runs: dict[str, dict[str, Any]], hs300: dict[str, Any], industries: dict[str, Any]
) -> dict[str, Any]:
    performance = base.performance_analysis(all_runs, hs300, industries)
    performance["full_2x_ranking"].sort(key=analysis.ranking_sort_key)
    return performance


def dispositions(
    selection: dict[str, Any],
    validation: dict[str, Any],
    performance: dict[str, Any],
    score_diagnostics: dict[str, Any],
) -> list[dict[str, Any]]:
    rows = base.dispositions(selection, validation, performance, score_diagnostics)
    for row in rows:
        row["status"] = analysis.disposition_status(
            variant=row["variant"],
            selected_variant=selection.get("selected_variant"),
            validation_confirmed=validation.get("validation_confirmed"),
            incremental_excess=row.get("full_2x_incremental_annualized_excess"),
            incremental_sharpe=row.get("full_2x_incremental_excess_sharpe"),
        )
    return rows


def _recovery_markdown(payload: dict[str, Any]) -> str:
    markdown = base._render_markdown(
        {
            **payload,
            "metrics": {
                **payload["metrics"],
                "run_budget": {
                    "counts": {
                        "new": 84,
                        "reuse": 12,
                        "total": 96,
                    }
                },
            },
        }
    ).replace("# R664 弱因子复用与增量验证诊断", "# R664B 弱因子复用冻结证据恢复", 1)
    lines = []
    for line in markdown.splitlines():
        if line.startswith("- 证据预算："):
            line = "- 证据预算：R664B 本轮新增正式 0，复用 R664 原 84 条新正式 manifest 和 12 条 base，确定性 replay 共 96 条；不把恢复复放计作新证据。"
        lines.append(line)
    return "\n".join(lines) + "\n"


def _write_attempt(paths: dict[str, Path], exc: BaseException) -> None:
    if paths["attempt"].exists() or not paths["prereg"].exists() or paths["result"].exists():
        return
    payload = {
        "research_id": RESEARCH_ID,
        "status": "attempt_1_failed_before_result_publication",
        "error_type": type(exc).__name__,
        "error": str(exc),
        "attempted_preregistration": RESEARCH_PREREGISTRATION,
        "attempted_preregistration_sha256": base.verify_sidecar(paths["prereg"]),
        "attempted_runner_sha256": base.sha256(Path(__file__).resolve()),
        "run_plan_sha256": base.canonical_sha256(RECOVERY_RUN_BUDGET),
        "observed_manifests": _source_records(paths["root"]),
        "impact": {"result_published": False, "new_formal_run_count": 0},
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    base._write_immutable(
        paths["attempt"],
        (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode(),
    )


def all_replays_exact(all_runs: dict[str, dict[str, Any]]) -> bool:
    """Every individual replay check must be true; never iterate a bool."""
    return all(all((run.get("replay_checks") or {}).values()) for run in all_runs.values())


def run_study(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    paths = _paths(root)
    if paths["result"].exists() or paths["markdown"].exists() or paths["attempt"].exists():
        raise FileExistsError("R664B output or failed attempt already exists; refusing overwrite")
    try:
        verified = _verify(root)
        loaded = verified["loaded"]
        run_binding = {
            **loaded,
            "root": root,
            "source_binding": verified["original"]["source_binding"],
        }
        preflight_result = preflight(root)
        records = verified["recovery"]["records"]
        hs300 = base._r644()._r554()._load_hs300_returns(run_binding["service"])
        equal_weight = base._r644()._r554()._load_equal_weight_returns(loaded["candidate_panel"])
        replayed = base.replay_reused_curves(run_binding)
        formal_new = recovery.replay_saved_runs(
            base,
            run_binding,
            records,
            hs300,
            equal_weight,
        )
        all_runs = {**replayed, **formal_new}
        if len(replayed) != 12 or len(formal_new) != 84 or len(all_runs) != 96:
            raise RuntimeError("R664B replay grid must be 12 base + 84 original formal")
        if not all(
            run.get("source") == "r664_saved_manifest_deterministic_replay"
            for run in formal_new.values()
        ):
            raise RuntimeError("R664B recovered runs lack immutable replay provenance")
        selection, selection_details = train_only_selection(all_runs)
        validation = base.validation_confirmation(selection, all_runs)
        selection_gate = {
            **base.selection_gate(selection, validation),
            "confirmed_variant": selection.get("selected_variant")
            if validation.get("validation_confirmed")
            else None,
            "selected_unconfirmed": selection.get("selected_variant") is not None
            and not validation.get("validation_confirmed"),
        }
        performance = performance_analysis(all_runs, hs300, loaded["runtime_fixed"]["industries"])
        standard_validation, parameter_mc, attachments = base.standard_validation_analysis(
            all_runs, selection, validation
        )
        disposition_rows = dispositions(
            selection, validation, performance, loaded["score_diagnostics"]
        )
        status_counts: dict[str, int] = {}
        for row in disposition_rows:
            status = str(row["status"])
            status_counts[status] = status_counts.get(status, 0) + 1
        metrics = {
            "candidates": loaded["candidate_binding"],
            "candidate_coverage": loaded["candidate_coverage"],
            "coverage_comparison": loaded["coverage_comparison"],
            "score": base.score_contract(),
            "score_diagnostics": loaded["score_diagnostics"],
            "selection": selection,
            "selection_details": selection_details,
            "validation_confirmation": validation,
            "risk_return": performance,
            "dispositions": disposition_rows,
            "standard_validation": standard_validation,
            "parameter_mc": parameter_mc,
            "original_experiment_run_budget": base.run_plan()["counts"],
            "recovery_run_budget": RECOVERY_RUN_BUDGET,
            "run_budget": {"new": 0, "reuse": 96, "total": 96},
            "runs": [base._public_run(all_runs[key]) for key in sorted(all_runs)],
        }
        gate_results = {
            "active_version": None,
            "new_formal_run_count": 0,
            "reused_original_formal_run_count": 84,
            "reused_base_run_count": 12,
            "published_evidence_records": 96,
            "replay_count": 96,
            "all_replays_exact": all_replays_exact(all_runs),
            "formal_evidence_all_saved": all(
                run["formal_evidence"]["persistence"] == "saved" for run in all_runs.values()
            ),
            "formal_evidence_all_lookahead_passed": all(
                run["formal_evidence"]["lookahead"] == "passed" for run in all_runs.values()
            ),
            "formal_evidence_all_execution_timing_passed": all(
                run["formal_evidence"]["execution_timing"] == "passed" for run in all_runs.values()
            ),
            "preflight_status": preflight_result["status"],
            "selection_policy": selection["selection_policy"],
            "return_only_pareto_frontier": selection.get("return_only_pareto_frontier"),
            "risk_return_pareto_frontier": selection.get("risk_return_pareto_frontier"),
            "validation_confirmation": validation,
            **selection_gate,
            "disposition_status_counts": status_counts,
            "candidate_coverage": loaded["candidate_coverage"],
            "score_diagnostics": loaded["score_diagnostics"],
            "standard_validation_status": standard_validation["parameter_mc"]["status"],
            "standard_validation_artifact_count": len(parameter_mc["artifacts"]),
            "research_gate_conclusion": (
                "diagnostic_only_no_train_winner_validation_not_run_grid_disclosed"
                if selection.get("selected_variant") is None
                else (
                    "diagnostic_only_train_selected_validation_confirmed"
                    if validation.get("validation_confirmed")
                    else "diagnostic_only_train_selected_validation_unconfirmed"
                )
            ),
        }
        negative = [
            "R664 failed before result publication on the flattened Markdown run-budget key; R664B preserves its original runner, preregistration, attempt and manifests.",
            "R664B creates zero new formal evidence; its 84 recovered formal records retain R664's original identities.",
            "R664B preserves R664A's frozen risk-return Pareto protocol; it changes no candidate, score, window, cost or selection rule.",
            "All R664 weak/reject/same-axis candidates remain available for negative knowledge, reverse, residual or stateful reuse; none is deleted.",
            "Monthly or quarterly signs, worst month, concentration and bootstrap are diagnostics, never standalone vetoes.",
            "Current-constituent survivorship bias remains acknowledged; this is not forward OOS and cannot activate production.",
        ]
        known_limits = [
            *base.known_limits(),
            "R664B only repairs R664A's post-replay boolean aggregation and is not an independent OOS experiment.",
            "The predecessor's validation floors allow confirmed tolerance even at negative validation excess; confirmation is not a positive-return guarantee.",
            "A no-winner result intentionally has no selected-curve bootstrap distribution; the bootstrap chart is explicitly labelled no selected candidate.",
        ]
        generated_at = datetime.now().astimezone().isoformat(timespec="seconds")
        result = base.ResearchResultEnvelope.model_validate(
            {
                "schema_version": 1,
                "research_id": RESEARCH_ID,
                "research_type": RESEARCH_TYPE,
                "runner": RUNNER,
                "runner_sha256": base.sha256(Path(__file__).resolve()),
                "preregistration_sha256": base.verify_sidecar(paths["prereg"]),
                "generated_at": generated_at,
                "conclusion": "diagnostic_only",
                "gate_results": gate_results,
                "metrics": metrics,
                "source_result_hashes": [
                    *base._result_source_hashes(root),
                    base.verify_sidecar(root / PREDECESSOR_PREREGISTRATION),
                    base.verify_sidecar(root / PREDECESSOR_ATTEMPT),
                    base.verify_sidecar(root / RECOVERY_PREDECESSOR_PREREGISTRATION),
                    base.verify_sidecar(root / RECOVERY_PREDECESSOR_ATTEMPT),
                ],
                "formal_evidence": None,
                "known_limits": known_limits,
                "negative_knowledge": negative,
                "output_policy": base.output_policy(),
            }
        )
        published = base._publish_with_retry(
            data_dir=paths["data"],
            preregistration_path=paths["prereg"],
            result=result,
            markdown=_recovery_markdown(
                {
                    "research_id": RESEARCH_ID,
                    "generated_at": generated_at,
                    "metrics": metrics,
                    "known_limits": known_limits,
                    "negative_knowledge": negative,
                }
            ),
            attachments=attachments,
        )
        return {
            "research_id": RESEARCH_ID,
            "conclusion": result.conclusion,
            "selected_variant": selection.get("selected_variant"),
            "confirmed_variant": gate_results["confirmed_variant"],
            "published": {
                "result_path": str(published.result_path.relative_to(root)),
                "result_sha256": published.result_sha256,
                "markdown_path": str(published.markdown_path.relative_to(root)),
                "markdown_sha256": published.markdown_sha256,
                "ledger_record_id": published.ledger_record_id,
                "created": published.created,
            },
        }
    except BaseException as exc:
        _write_attempt(paths, exc)
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--dry-diagnostic", action="store_true")
    group.add_argument("--freeze-preregistration", action="store_true")
    group.add_argument("--preflight", action="store_true")
    group.add_argument("--run", action="store_true")
    args = parser.parse_args()
    if args.dry_diagnostic:
        print(
            json.dumps(
                {
                    "research_id": RESEARCH_ID,
                    "research_type": RESEARCH_TYPE,
                    "status": "dry_diagnostic_only",
                    "recovery_run_budget": RECOVERY_RUN_BUDGET,
                    "selection_protocol": selection_protocol(),
                    "saved_record_count": len(_source_records(ROOT)),
                    "output_policy": base.output_policy(),
                },
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
        )
    elif args.freeze_preregistration:
        path = freeze_preregistration(ROOT)
        print(
            json.dumps(
                {
                    "preregistration": str(path.relative_to(ROOT)),
                    "sha256": base.verify_sidecar(path),
                },
                indent=2,
            )
        )
    elif args.preflight:
        print(json.dumps(preflight(ROOT), ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(json.dumps(run_study(ROOT), ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
