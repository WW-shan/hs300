from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r667a_financial_increment_recovery.py"


def _load() -> Any:
    spec = importlib.util.spec_from_file_location("research_r667a_recovery_test", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


runner = _load()


def test_r667_failure_is_preserved_before_statistics() -> None:
    lineage = runner._recovery_lineage()
    assert lineage["predecessor_research_id"] == "R667"
    assert lineage["statistics_computed_by_predecessor"] is False
    assert lineage["result_published_by_predecessor"] is False
    assert lineage["new_formal_runs"] == 0
    assert not runner.predecessor.RESULT_PATH.exists()
    assert runner.sha256(ROOT / runner.predecessor.RUNNER) == runner.R667_EXPECTED_RUNNER_SHA256


def test_typed_execution_normalizes_cost_without_changing_design() -> None:
    payload = runner.predecessor._preregistration_payload()
    frozen = runner.ResearchPreregistration.model_validate_json(runner.R667_PREREG_PATH.read_bytes())
    expected = runner.ResearchPreregistration.model_validate(payload)
    assert frozen.model_dump(mode="json")["execution"] == expected.model_dump(mode="json")["execution"]
    assert frozen.parameters == expected.parameters
    assert frozen.gates == expected.gates
    assert frozen.sample == expected.sample


def test_recovery_design_and_sources_remain_frozen() -> None:
    payload = runner._preregistration_payload()
    assert payload["research_id"] == "R667A"
    assert payload["input_hashes"]["r667_preregistration"] == runner.R667_EXPECTED_PREREGISTRATION_SHA256
    assert payload["input_hashes"]["r667_runner"] == runner.R667_EXPECTED_RUNNER_SHA256
    assert payload["parameters"]["recovery_lineage"]["scientific_design_unchanged"] is True
    assert runner.scientific_design()["candidates"] == runner.predecessor.scientific_design()["candidates"]
    assert runner.scientific_design()["selection"] == runner.predecessor.scientific_design()["selection"]
    assert payload["parameters"]["bound_research_helpers"][runner.predecessor.RUNNER]["sha256"] == runner.R667_EXPECTED_RUNNER_SHA256


def test_no_old_result_or_recovery_result_before_freeze() -> None:
    assert not runner.predecessor.RESULT_PATH.exists()
    if not runner.PREREG_PATH.exists():
        assert not runner.RESULT_PATH.exists()


@pytest.mark.skipif(not runner.PREREG_PATH.is_file(), reason="R667A not frozen yet")
def test_recovery_frozen_roundtrip() -> None:
    assert runner._verify_preregistration()["preregistration"].research_id == "R667A"
