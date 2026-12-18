from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/research_r804_execution_macro_impact.py"


def module():
    spec = importlib.util.spec_from_file_location("research_r804_execution_macro_impact_test", SCRIPT)
    assert spec and spec.loader
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def test_design_check_builds_two_schema_validated_payloads_without_runs() -> None:
    runner = module()
    report = runner.design_check(ROOT)
    assert report["research_ids"] == ["M-R775", "T-R714"]
    assert report["axes"] == {"M-R775": "macro", "T-R714": "terminal"}
    assert report["schema_valid"] is True
    assert report["returns_or_matching_run"] is False
    assert report["planned_execution_count"] == {"M-R775": 24, "T-R714": 24}
    assert report["windows"]["M-R775"] == ["f1", "f2", "f3", "full", "recent", "train", "validation"]


def test_payloads_have_independent_axis_and_required_bindings() -> None:
    runner = module()
    payloads = runner.preregistration_payloads(ROOT)
    assert set(payloads) == {"T-R714", "M-R775"}
    for research_id, payload in payloads.items():
        assert payload["research_id"] == research_id
        assert payload["research_type"] == "diagnostic_simulation"
        assert payload["parameters"]["portfolio_binding_required"] is True
        assert payload["parameters"]["prepared_matrix_binding"]["windows"]
        runtime = payload["parameters"]["runtime_code_binding"]
        assert all(path in runtime["files"] for path in runner.REQUIRED_RUNTIME_FILES)
        assert payload["gates"]["active_version"] is None
        assert payload["gates"]["execution_enabled"] is False
        runner.r714.r710.prior.ResearchPreregistration.model_validate(payload)
    assert payloads["T-R714"]["parameters"]["axis"] == "terminal"
    assert payloads["M-R775"]["parameters"]["axis"] == "macro"


def test_run_is_blocked_before_review_push() -> None:
    runner = module()
    with pytest.raises(SystemExit, match="blocked"):
        runner.main(["--run"])


def test_freeze_targets_are_new_and_runner_does_not_create_them_during_checks() -> None:
    runner = module()
    assert not runner.T_PREREG.exists()
    assert not runner.M_PREREG.exists()
    runner.main(["--design-check"])
    assert not runner.T_PREREG.exists()
    assert not runner.M_PREREG.exists()
