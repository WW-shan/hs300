from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from app.factor_research.evidence_guard import require_formal_evidence


def _write_manifest(data_dir: Path, run_id: str) -> dict:
    manifest = {
        "schema_version": 1,
        "run_id": run_id,
        "persistence": {
            "status": "saved",
            "path": f"backtest_runs/{run_id}.json",
        },
        "lookahead": {"status": "passed"},
        "execution_timing": {"status": "passed"},
        "result_summary": {"annual_return": 0.12},
    }
    path = data_dir / "backtest_runs" / f"{run_id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, sort_keys=True), encoding="utf-8")
    return manifest


def _result(manifest: dict):
    class Result:
        pass

    result = Result()
    result.run_id = manifest["run_id"]
    result.evidence = manifest
    return result


def test_formal_guard_binds_actual_manifest_path_and_sha256(tmp_path: Path) -> None:
    run_id = "012345abcd"
    manifest = _write_manifest(tmp_path, run_id)
    manifest_path = tmp_path / "backtest_runs" / f"{run_id}.json"

    guarded = require_formal_evidence(
        _result(manifest), label="binding", data_dir=tmp_path
    )

    assert guarded["formal_status"] == {
        "schema_version": 2,
        "run_id": run_id,
        "persistence": "saved",
        "lookahead": "passed",
        "execution_timing": "passed",
        "manifest_path": f"backtest_runs/{run_id}.json",
        "manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
    }


def test_formal_guard_rejects_manifest_tamper_and_evidence_mismatch(tmp_path: Path) -> None:
    run_id = "012345abcd"
    manifest = _write_manifest(tmp_path, run_id)
    path = tmp_path / "backtest_runs" / f"{run_id}.json"
    path.write_text("{}\n", encoding="utf-8")

    with pytest.raises(RuntimeError, match="manifest"):
        require_formal_evidence(_result(manifest), label="tamper", data_dir=tmp_path)

    _write_manifest(tmp_path, run_id)
    mismatched = _result(manifest)
    mismatched.evidence["result_summary"] = {"annual_return": 0.99}
    with pytest.raises(RuntimeError, match="evidence"):
        require_formal_evidence(mismatched, label="mismatch", data_dir=tmp_path)


def _standard_receipt() -> dict:
    return {
        "schema_version": 1,
        "suite_version": "v1",
        "gbm": {
            "status": "complete",
            "path_count": 100,
            "scenarios": 4,
            "cost_multipliers": [2, 3, 5],
            "same_path_benchmark": True,
            "deterministic_replay": True,
            "no_leverage": True,
            "max_exposure": 1.0,
        },
        "parameter_mc": {
            "status": "fixed_frozen",
            "reason": "stable7 parameters frozen by preregistration",
        },
        "artifacts": [
            {"kind": "gbm_distribution", "path": "a.png", "sha256": "a" * 64},
            {"kind": "gbm_constraints", "path": "b.png", "sha256": "b" * 64},
        ],
    }


def _project_result(formal_evidence: dict) -> dict:
    return {
        "schema_version": 1,
        "research_id": "R-STABLE7-FORMAL-TEST",
        "research_type": "project_formal",
        "runner": "scripts/research_stable7_formal.py",
        "runner_sha256": "a" * 64,
        "preregistration_sha256": "b" * 64,
        "generated_at": "2026-11-30T12:00:00Z",
        "conclusion": "watch_only",
        "gate_results": {},
        "metrics": {"standard_validation": _standard_receipt()},
        "source_result_hashes": [],
        "formal_evidence": formal_evidence,
        "known_limits": [],
        "negative_knowledge": [],
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }


def test_new_project_formal_contract_requires_manifest_hash() -> None:
    from app.factor_research.research_contract import ResearchResultEnvelope

    missing_hash = {
        "schema_version": 2,
        "run_id": "012345abcd",
        "persistence": "saved",
        "lookahead": "passed",
        "execution_timing": "passed",
        "manifest_path": "backtest_runs/012345abcd.json",
    }
    with pytest.raises(ValueError, match="manifest_sha256"):
        ResearchResultEnvelope.model_validate(_project_result(missing_hash))

    valid = {
        **missing_hash,
        "manifest_sha256": "c" * 64,
    }
    ResearchResultEnvelope.model_validate(_project_result(valid))
