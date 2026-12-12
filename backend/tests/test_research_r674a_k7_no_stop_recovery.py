from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r674a_k7_no_stop_recovery.py"


def _runner() -> Any:
    spec = importlib.util.spec_from_file_location("research_r674a_runner_test", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_recovery_has_twelve_candidate_and_twelve_control_manifests() -> None:
    runner = _runner()
    candidates = runner.candidate_records(ROOT)
    controls = runner.base.control_records(ROOT)
    assert len(candidates) == 12
    assert len(controls) == 12
    assert all(row["manifest"]["config"]["overrides"]["stop_loss"] is None for row in candidates)
    assert all(row["variant"] == runner.CONTROL_VARIANT for row in controls)
    assert set(row["run_id"] for row in candidates).isdisjoint(set(row["run_id"] for row in controls))


def test_recovery_preregistration_is_portfolio_bound_and_replay_only() -> None:
    runner = _runner()
    payload = runner.preregistration_payload(ROOT)
    assert payload["research_id"] == runner.RESEARCH_ID
    assert payload["parameters"]["portfolio_binding_required"] is True
    binding = payload["parameters"]["recovery_binding"]
    assert binding["new_formal_run_count"] == 0
    assert binding["replay_count"] == 24
    assert len(binding["candidate_manifest_records"]) == 12
    assert len(binding["control_manifest_records"]) == 12


def test_original_r674_attempt_is_preserved() -> None:
    runner = _runner()
    original = runner.original_attempt(ROOT)
    assert original["payload"]["status"] == "attempt_1_failed_before_result_publication"
    assert original["sha256"] == runner.verify_sidecar(runner.ORIGINAL_ATTEMPT_PATH)
