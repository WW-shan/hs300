#!/usr/bin/env python3
"""R665A: correct the R665 helper binding before any conditional result.

The frozen statistical design and unchanged statistics helper are reused.
R665 failed its contract audit before conditional statistics and published no
result. This recovery changes binding metadata and lineage only; it performs
zero new formal runs and creates no active or execution output.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import research_r665_credit_state_screen as base  # noqa: E402

RESEARCH_ID = "R665A"
RESEARCH_TYPE = "statistical_screen"
RUNNER = "scripts/research_r665a_credit_state_screen.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r665a_credit_state_screen_preregistration.json"
)
PREREG_PATH = ROOT / RESEARCH_PREREGISTRATION
RESULT_PATH = (
    ROOT / "data/factor_research/research/r665a_credit_state_screen_result.json"
)
MARKDOWN_PATH = RESULT_PATH.with_suffix(".md")
R665_PREREG_PATH = ROOT / base.RESEARCH_PREREGISTRATION
R665_ATTEMPT_PATH = (
    ROOT / "data/factor_research/research/r665_credit_state_screen_attempt.json"
)


def _recovery_lineage() -> dict[str, Any]:
    return {
        "predecessor_research_id": "R665",
        "predecessor_preregistration": base.RESEARCH_PREREGISTRATION,
        "predecessor_preregistration_sha256": base.verify_sidecar(R665_PREREG_PATH),
        "predecessor_runner_sha256": base.sha256(ROOT / base.RUNNER),
        "failed_attempt": str(R665_ATTEMPT_PATH.relative_to(ROOT)),
        "failed_attempt_sha256": base.verify_sidecar(R665_ATTEMPT_PATH),
        "failure_stage": "contract_audit_before_conditional_statistics",
        "result_published": False,
        "conditional_statistics_computed_by_predecessor": False,
        "design_unchanged": True,
        "statistics_helper_unchanged": True,
        "correction": "bound_research_helpers values now contain the required sha256 object",
        "new_formal_runs": 0,
    }


def _preregistration_payload() -> dict[str, Any]:
    payload = base._preregistration_payload()
    payload.update(
        research_id=RESEARCH_ID,
        runner=RUNNER,
        runner_sha256=base.sha256(Path(__file__).resolve()),
    )
    payload["parameters"]["bound_research_helpers"] = {
        base.STATS_RUNNER: {
            "owner_research_id": RESEARCH_ID,
            "role": "pure_t1_state_forward_label_hac_block_permutation",
            "sha256": base.sha256(ROOT / base.STATS_RUNNER),
        }
    }
    payload["parameters"]["recovery_lineage"] = _recovery_lineage()
    payload["input_hashes"].update(
        r665_preregistration=_recovery_lineage()["predecessor_preregistration_sha256"],
        r665_failed_attempt=_recovery_lineage()["failed_attempt_sha256"],
    )
    base.ResearchPreregistration.model_validate(payload)
    return payload


def freeze_preregistration() -> Path:
    if (
        PREREG_PATH.exists()
        or PREREG_PATH.with_name(PREREG_PATH.name + ".sha256").exists()
    ):
        raise FileExistsError(f"R665A preregistration already exists: {PREREG_PATH}")
    payload = _preregistration_payload()
    raw = (
        json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    ).encode()
    base._write_immutable(PREREG_PATH, raw)
    return PREREG_PATH


def _verify_preregistration() -> dict[str, Any]:
    prereg_hash = base.verify_sidecar(PREREG_PATH)
    prereg = base.ResearchPreregistration.model_validate_json(PREREG_PATH.read_bytes())
    if prereg.runner_sha256 != base.sha256(Path(__file__).resolve()):
        raise RuntimeError("R665A runner changed after preregistration")
    if prereg.parameters["recovery_lineage"] != _recovery_lineage():
        raise RuntimeError("R665A recovery lineage changed")
    frozen = base.ResearchPreregistration.model_validate_json(
        R665_PREREG_PATH.read_bytes()
    )
    for key, actual in prereg.input_hashes.items():
        if not key.startswith("r665_") and frozen.input_hashes.get(key) != actual:
            raise RuntimeError(f"R665A input binding changed: {key}")
    if prereg.parameters["extension_data"] != frozen.parameters["extension_data"]:
        raise RuntimeError("R665A extension data binding changed")
    helper = prereg.parameters["bound_research_helpers"][base.STATS_RUNNER]
    if helper["sha256"] != base.sha256(ROOT / base.STATS_RUNNER):
        raise RuntimeError("R665A statistics helper changed")
    for name, value in base.scientific_design().items():
        if prereg.parameters.get(name) != value:
            raise RuntimeError(f"R665A frozen design changed: {name}")
    if (
        prereg.parameters["source"]
        != base._preregistration_payload()["parameters"]["source"]
    ):
        raise RuntimeError("R665A source binding changed")
    return {"preregistration": prereg, "preregistration_sha256": prereg_hash}


def _replay_baseline() -> dict[str, Any]:
    return base._replay_baseline()


def run_and_publish() -> dict[str, Any]:
    binding = _verify_preregistration()
    replay = _replay_baseline()
    dates, daily_excess = base._daily_excess(replay["curve"], replay["benchmark"])
    macro, macro_audit = base._macro_on_sessions(dates)
    statistics = {
        window: {
            str(horizon): base.evaluate_condition(
                dates,
                daily_excess,
                macro,
                horizon=horizon,
                start=start,
                end=end,
            )
            for horizon in base.HORIZONS
        }
        for window, (start, end) in base.WINDOWS.items()
    }
    disposition = base._train_disposition(statistics)
    metrics = {
        "design": base.scientific_design(),
        "recovery_lineage": _recovery_lineage(),
        "source": {
            "manifest": base._manifest_record(),
            "replay": {
                key: value
                for key, value in replay.items()
                if key not in {"curve", "benchmark"}
            },
            "daily_excess_sha256": base.canonical_sha256(
                [
                    [day.isoformat(), value]
                    for day, value in zip(dates, daily_excess, strict=True)
                ]
            ),
            "daily_excess_sessions": len(dates),
            "benchmark_source": "service.engine.repo.get_index_daily(000300.SH, date, close)",
        },
        "extension_data": base._data_binding(),
        "macro_coverage_and_staleness": macro_audit,
        "statistics": statistics,
        "disposition": disposition,
        "standard_validation": base.standard_validation_receipt(),
        "output_policy": base.output_policy(),
    }
    result = base.ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": RESEARCH_ID,
            "research_type": RESEARCH_TYPE,
            "runner": RUNNER,
            "runner_sha256": base.sha256(Path(__file__).resolve()),
            "preregistration_sha256": binding["preregistration_sha256"],
            "generated_at": base.datetime.now()
            .astimezone()
            .isoformat(timespec="seconds"),
            "conclusion": disposition["conclusion"],
            "gate_results": {
                "source_manifest_valid": True,
                "readonly_replay_exact": True,
                "new_formal_runs": 0,
                "selection_scope": "train_only",
                "train_supported_for_watch_only": disposition[
                    "train_supported_for_watch_only"
                ],
                "followup_authorized": False,
                "formal_evidence": None,
                "active_version": None,
            },
            "metrics": metrics,
            "source_result_hashes": [base.verify_sidecar(base.R659A_RESULT_PATH)],
            "formal_evidence": None,
            "known_limits": base.known_limits(),
            "negative_knowledge": []
            if disposition["train_supported_for_watch_only"]
            else [
                "Frozen credit-state condition did not establish the preregistered train-only positive conditional and controlled descriptive support; retain this diagnostic without deleting the factor or running a posthoc reverse overlay."
            ],
            "output_policy": base.output_policy(),
        }
    )
    published = base.publish_research_artifacts(
        ROOT / "data",
        preregistration_path=PREREG_PATH,
        result=result,
        markdown=base._render_markdown(metrics, result.conclusion),
        operation="r665a_credit_state_screen_published",
    )
    return {
        "research_id": RESEARCH_ID,
        "conclusion": result.conclusion,
        "disposition": disposition,
        "result_path": str(published.result_path.relative_to(ROOT)),
        "result_sha256": published.result_sha256,
        "markdown_sha256": published.markdown_sha256,
        "ledger_record_id": published.ledger_record_id,
        "new_formal_runs": 0,
        "output_policy": base.output_policy(),
    }


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--design-check", action="store_true")
    mode.add_argument("--freeze-preregistration", action="store_true")
    mode.add_argument("--preflight", action="store_true")
    mode.add_argument("--run-and-publish", action="store_true")
    args = parser.parse_args()
    if args.design_check:
        print(json.dumps(_preregistration_payload(), ensure_ascii=False, indent=2))
    elif args.freeze_preregistration:
        path = freeze_preregistration()
        print(
            json.dumps(
                {
                    "preregistration": str(path.relative_to(ROOT)),
                    "preregistration_sha256": base.verify_sidecar(path),
                },
                indent=2,
            )
        )
    elif args.preflight:
        binding = _verify_preregistration()
        replay = _replay_baseline()
        dates, excess = base._daily_excess(replay["curve"], replay["benchmark"])
        print(
            json.dumps(
                {
                    "preregistration_sha256": binding["preregistration_sha256"],
                    "replay": {
                        key: value
                        for key, value in replay.items()
                        if key not in {"curve", "benchmark"}
                    },
                    "daily_excess_sessions": len(dates),
                    "daily_excess_sha256": base.canonical_sha256(
                        [
                            [str(day), value]
                            for day, value in zip(dates, excess, strict=True)
                        ]
                    ),
                    "output_policy": base.output_policy(),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        print(json.dumps(run_and_publish(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
