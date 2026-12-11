#!/usr/bin/env python3
"""R666D: complete the frozen R666 statistical screen after adapter failures.

The scientific design is unchanged. The only executable corrections are the
logical market aliases, R665 replay namespace and explicit Date/Float64 macro
schema retained from R666C. This runner adds dictionary-safe preregistration
verification and the full immutable recovery lineage. No acquisition, schedule,
new formal run, order or production output is created.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import research_r665_credit_state_screen as base  # noqa: E402
import research_r666_etf_share_state_screen as r666  # noqa: E402
import research_r666c_etf_share_state_recovery as r666c  # noqa: E402

RESEARCH_ID = "R666D"
RESEARCH_TYPE = "statistical_screen"
RUNNER = "scripts/research_r666d_etf_share_state_recovery.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r666d_etf_share_state_screen_preregistration.json"
)
PREREG_PATH = ROOT / RESEARCH_PREREGISTRATION
RESULT_PATH = ROOT / "data/factor_research/research/r666d_etf_share_state_screen_result.json"
MARKDOWN_PATH = RESULT_PATH.with_suffix(".md")
R666C_PREREG_PATH = ROOT / r666c.RESEARCH_PREREGISTRATION
R666C_ATTEMPT_PATH = ROOT / "data/factor_research/research/r666c_etf_share_state_screen_attempt.json"
EXPECTED_R666C_PREREGISTRATION_SHA256 = (
    "7950e9566e9c558d415a4e3f8d1cec16950f9d7273d38ef5dead9333de2e3ab1"
)
EXPECTED_R666C_RUNNER_SHA256 = (
    "3ff17522126c34cd01f456292743de40d9f3d1ddb0dedf0eb644c2585bf6de69"
)


def _load_failed_attempt() -> dict[str, Any]:
    base.verify_sidecar(R666C_PREREG_PATH)
    base.verify_sidecar(R666C_ATTEMPT_PATH)
    attempt = json.loads(R666C_ATTEMPT_PATH.read_text(encoding="utf-8"))
    if attempt["research_id"] != "R666C":
        raise RuntimeError("R666D failed-attempt research id changed")
    if attempt["attempted_preregistration"] != r666c.RESEARCH_PREREGISTRATION:
        raise RuntimeError("R666D failed-attempt preregistration changed")
    if attempt["attempted_preregistration_sha256"] != EXPECTED_R666C_PREREGISTRATION_SHA256:
        raise RuntimeError("R666D failed-attempt preregistration hash changed")
    if attempt["attempted_runner_sha256"] != EXPECTED_R666C_RUNNER_SHA256:
        raise RuntimeError("R666D failed-attempt runner hash changed")
    if attempt["status"] != "attempt_1_failed_before_result_publication":
        raise RuntimeError("R666D predecessor did not fail before result publication")
    impact = attempt["impact"]
    if any(
        impact.get(key) is not False
        for key in ("result_published", "conditional_statistics_computed", "readonly_replay_completed")
    ):
        raise RuntimeError("R666D failed-attempt impact is not pre-result")
    if impact["new_formal_runs"] != 0 or impact["active_version"] is not None:
        raise RuntimeError("R666D failed-attempt formal/active state changed")
    if r666c.RESULT_PATH.exists() or r666c.MARKDOWN_PATH.exists():
        raise RuntimeError("R666D predecessor result was published")
    return attempt


def _recovery_lineage() -> dict[str, Any]:
    attempt = _load_failed_attempt()
    return {
        "predecessor_research_id": "R666C",
        "predecessor_preregistration": r666c.RESEARCH_PREREGISTRATION,
        "predecessor_preregistration_sha256": base.verify_sidecar(R666C_PREREG_PATH),
        "predecessor_runner": r666c.RUNNER,
        "predecessor_runner_sha256": EXPECTED_R666C_RUNNER_SHA256,
        "failed_attempt": str(R666C_ATTEMPT_PATH.relative_to(ROOT)),
        "failed_attempt_sha256": base.verify_sidecar(R666C_ATTEMPT_PATH),
        "failure_stage": attempt["stage"],
        "result_published": False,
        "conditional_statistics_computed_by_predecessor": False,
        "readonly_replay_completed_by_predecessor": False,
        "design_unchanged": True,
        "statistics_helper_unchanged": True,
        "correction": "verify serialized preregistration dictionaries with key access; retain R666C typed loader",
        "new_formal_runs": 0,
        "r666_r666b_recovery": r666c._recovery_lineage(),
    }


def _preregistration_payload() -> dict[str, Any]:
    payload = r666c._preregistration_payload()
    frozen = base.ResearchPreregistration.model_validate_json(R666C_PREREG_PATH.read_bytes())
    lineage = _recovery_lineage()
    payload.update(
        research_id=RESEARCH_ID,
        runner=RUNNER,
        runner_sha256=base.sha256(Path(__file__).resolve()),
    )
    payload["parameters"]["recovery_lineage"] = lineage
    payload["input_hashes"].update(
        r666c_preregistration=lineage["predecessor_preregistration_sha256"],
        r666c_runner=lineage["predecessor_runner_sha256"],
        r666c_failed_attempt=lineage["failed_attempt_sha256"],
    )
    for binding in payload["parameters"]["bound_research_helpers"].values():
        binding["owner_research_id"] = RESEARCH_ID
    for key, value in frozen.input_hashes.items():
        if payload["input_hashes"].get(key) != value:
            raise RuntimeError(f"R666D predecessor input changed: {key}")
    for name, value in r666.scientific_design().items():
        if payload["parameters"].get(name) != value:
            raise RuntimeError(f"R666D scientific design changed: {name}")
    for name in ("extension_data", "source", "standard_validation"):
        if payload["parameters"][name] != frozen.parameters[name]:
            raise RuntimeError(f"R666D frozen parameter changed: {name}")
    for name in ("sample", "gates", "falsification_checks"):
        if payload[name] != frozen.model_dump(mode="json")[name]:
            raise RuntimeError(f"R666D frozen envelope changed: {name}")
    if base.ResearchPreregistration.model_validate(payload).execution != frozen.execution:
        raise RuntimeError("R666D frozen envelope changed: execution")
    base.ResearchPreregistration.model_validate(payload)
    return payload


def freeze_preregistration() -> Path:
    if PREREG_PATH.exists() or PREREG_PATH.with_name(PREREG_PATH.name + ".sha256").exists():
        raise FileExistsError(f"R666D preregistration already exists: {PREREG_PATH}")
    payload = _preregistration_payload()
    raw = (json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
    base._write_immutable(PREREG_PATH, raw)
    return PREREG_PATH


def _verify_preregistration() -> dict[str, Any]:
    prereg_hash = base.verify_sidecar(PREREG_PATH)
    prereg = base.ResearchPreregistration.model_validate_json(PREREG_PATH.read_bytes())
    if prereg.runner_sha256 != base.sha256(Path(__file__).resolve()):
        raise RuntimeError("R666D runner changed after preregistration")
    if prereg.parameters["recovery_lineage"] != _recovery_lineage():
        raise RuntimeError("R666D recovery lineage changed")
    expected = _preregistration_payload()
    for key, value in expected["input_hashes"].items():
        if prereg.input_hashes.get(key) != value:
            raise RuntimeError(f"R666D input binding changed: {key}")
    for name, value in expected["parameters"].items():
        if prereg.parameters.get(name) != value:
            raise RuntimeError(f"R666D frozen parameter changed: {name}")
    normalized_expected = base.ResearchPreregistration.model_validate(expected)
    for name in ("sample", "execution", "gates", "falsification_checks"):
        if getattr(prereg, name) != getattr(normalized_expected, name):
            raise RuntimeError(f"R666D frozen envelope changed: {name}")
    for path, binding in prereg.parameters["bound_research_helpers"].items():
        if binding["sha256"] != base.sha256(ROOT / path):
            raise RuntimeError(f"R666D bound helper changed: {path}")
        if binding["owner_research_id"] != RESEARCH_ID:
            raise RuntimeError(f"R666D helper owner changed: {path}")
    return {"preregistration": prereg, "preregistration_sha256": prereg_hash}


def _load_macro(dates: list[Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    return r666c._load_macro(dates)


def _markdown(metrics: dict[str, Any], conclusion: str) -> str:
    return r666._markdown(metrics, conclusion).replace("# R666 ETF", "# R666D ETF", 1)


def run_and_publish() -> dict[str, Any]:
    binding = _verify_preregistration()
    replay = base._replay_baseline()
    dates, excess = base._daily_excess(replay["curve"], replay["benchmark"])
    macro, coverage = _load_macro(dates)
    statistical_macro = [{**row, "credit": row["etf_share"]} for row in macro]
    statistics = {
        window: {
            str(horizon): base.evaluate_condition(
                dates, excess, statistical_macro, horizon=horizon, start=start, end=end
            )
            for horizon in base.HORIZONS
        }
        for window, (start, end) in base.WINDOWS.items()
    }
    disposition = base._train_disposition(statistics)
    metrics = {
        "design": r666.scientific_design(),
        "recovery_lineage": _recovery_lineage(),
        "source": {
            "manifest": r666._manifest_record(),
            "replay": {
                key: value for key, value in replay.items() if key not in {"curve", "benchmark"}
            },
            "daily_excess_sha256": base.canonical_sha256(
                [[day.isoformat(), value] for day, value in zip(dates, excess, strict=True)]
            ),
            "daily_excess_sessions": len(dates),
        },
        "extension_data": binding["preregistration"].parameters["extension_data"],
        "coverage_and_staleness": coverage,
        "statistics": statistics,
        "disposition": disposition,
        "standard_validation": base.standard_validation_receipt(),
    }
    result = base.ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": RESEARCH_ID,
            "research_type": RESEARCH_TYPE,
            "runner": RUNNER,
            "runner_sha256": base.sha256(Path(__file__).resolve()),
            "preregistration_sha256": binding["preregistration_sha256"],
            "generated_at": base.datetime.now().astimezone().isoformat(timespec="seconds"),
            "conclusion": disposition["conclusion"],
            "gate_results": {
                "source_manifest_valid": True,
                "readonly_replay_exact": True,
                "new_formal_runs": 0,
                "selection_scope": "train_only",
                "train_supported_for_watch_only": disposition["train_supported_for_watch_only"],
                "followup_authorized": False,
                "formal_evidence": None,
                "active_version": None,
            },
            "metrics": metrics,
            "source_result_hashes": [base.verify_sidecar(base.R659A_RESULT_PATH)],
            "formal_evidence": None,
            "known_limits": r666.known_limits(),
            "negative_knowledge": []
            if disposition["train_supported_for_watch_only"]
            else [
                "ETF share state did not establish the frozen train-only conditional and controlled support; retain without reverse, threshold, or share-horizon suffix."
            ],
            "output_policy": base.output_policy(),
        }
    )
    published = base.publish_research_artifacts(
        ROOT / "data",
        preregistration_path=PREREG_PATH,
        result=result,
        markdown=_markdown(metrics, result.conclusion),
        operation="r666d_etf_share_state_screen_published",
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
    if not args.design_check:
        _load_failed_attempt()
    if args.design_check:
        print(json.dumps(_preregistration_payload(), ensure_ascii=False, indent=2))
    elif args.freeze_preregistration:
        path = freeze_preregistration()
        print(json.dumps({
            "preregistration": str(path.relative_to(ROOT)),
            "preregistration_sha256": base.verify_sidecar(path),
        }, indent=2))
    elif args.preflight:
        binding = _verify_preregistration()
        replay = base._replay_baseline()
        dates, excess = base._daily_excess(replay["curve"], replay["benchmark"])
        macro, coverage = _load_macro(dates)
        print(json.dumps({
            "preregistration_sha256": binding["preregistration_sha256"],
            "replay": {key: value for key, value in replay.items() if key not in {"curve", "benchmark"}},
            "daily_excess_sessions": len(dates),
            "daily_excess_sha256": base.canonical_sha256(
                [[str(day), value] for day, value in zip(dates, excess, strict=True)]
            ),
            "macro_rows": len(macro),
            "coverage_and_staleness": coverage,
            "output_policy": base.output_policy(),
        }, ensure_ascii=False, indent=2))
    else:
        print(json.dumps(run_and_publish(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
