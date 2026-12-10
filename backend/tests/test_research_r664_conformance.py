from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RESEARCH = ROOT / "data" / "factor_research" / "research"
R664_RUNNER = "scripts/research_r664_factor_reuse.py"


def test_r664_conformance_registration_maps_runner_as_diagnostic_custom() -> None:
    source = (ROOT / "scripts" / "audit_research_conformance.py").read_text(encoding="utf-8")
    marker = f'"{R664_RUNNER}": "diagnostic_custom_simulation"'
    assert marker in source, (
        "R664 runner must be registered in scripts/audit_research_conformance.py as "
        "diagnostic_custom_simulation"
    )
    payload = json.loads(
        (RESEARCH / "research_conformance_audit_2026-11-23.json").read_text(encoding="utf-8")
    )
    rows = {row["runner"]: row for row in payload["runners"]}
    row = rows[R664_RUNNER]
    assert row["status"] == "diagnostic_custom_simulation"
    assert row["research_type"] == "diagnostic_custom_simulation"
    assert row["standard_research_type"] == "diagnostic_custom_simulation"
    assert row["formal_run_with_evidence"] is False
    assert row["sha256"] == hashlib.sha256((ROOT / R664_RUNNER).read_bytes()).hexdigest()


def test_r664_runner_identity_output_policy_and_cli() -> None:
    source = (ROOT / R664_RUNNER).read_text(encoding="utf-8")
    assert 'RESEARCH_ID = "R664"' in source
    assert 'RESEARCH_TYPE = "diagnostic_simulation"' in source
    assert 'RUNNER = "scripts/research_r664_factor_reuse.py"' in source
    assert '"active_version": None' in source
    assert '"orders_generated": False' in source
    assert '"paper_target_generated": False' in source
    assert '"production_enabled": False' in source
    for flag in (
        "--dry-diagnostic",
        "--design-check",
        "--freeze-preregistration",
        "--preflight",
        "--sample-only",
        "--sample-candidate",
        "--run",
    ):
        assert flag in source


def test_r664_runner_has_no_recovery_zero_new_formal_path() -> None:
    source = (ROOT / R664_RUNNER).read_text(encoding="utf-8")
    for forbidden in (
        "def _load_recovery_binding",
        "def _replay_recovery_grid",
        "def _replay_saved_manifest",
        "def all_replays_exact",
    ):
        assert forbidden not in source
    assert "new_formal_run_count=0" not in source
    assert "RECOVERY_RUN_BUDGET" not in source
    assert "run_new_formal_runs(" in source
    assert "replay_reused_curves(" in source


def test_r664_preflight_stage_order_is_fail_closed() -> None:
    source = (ROOT / R664_RUNNER).read_text(encoding="utf-8")
    sequence = source.index("def _run_execution_sequence(")
    block = source[sequence : source.index("def _run_window(", sequence)]
    preflight_index = block.index("preflight_result = preflight_fn()")
    sample_index = block.index("sample_result = sample_fn()")
    candidate_index = block.index("candidate_sample = candidate_sample_fn()")
    replay_index = block.index("replayed = replay_fn(binding)")
    formal_index = block.index("formal = formal_fn(binding)")
    assert preflight_index < sample_index < candidate_index < replay_index < formal_index
    assert 'preflight_result.get("status") != "pass"' in block
    assert 'candidate_sample.get("status") != "pass"' in block
    assert 'candidate_sample.get("manifest_created") is not False' in block
    assert 'candidate_sample.get("prepared_signature_match") is not True' in block
    assert "len(replayed) != 12" in block
    assert "len(formal) != 84" in block


def test_r664_main_flow_samples_candidate_and_publishes_attachments() -> None:
    source = (ROOT / R664_RUNNER).read_text(encoding="utf-8")
    study = source[source.index("def _run_study_impl(") :]
    assert "candidate_sample_fn=lambda: sample_candidate_only(" in study
    assert "candidate_sample=candidate_sample" in study
    assert "standard_validation, parameter_mc, parameter_attachments" in study
    assert "attachments=parameter_attachments" in study
    assert "attachments=[]" not in study
