from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any

import pytest
from fixtures.r667_frozen_contract import restore_frozen_runtime_observation

ROOT = Path(__file__).resolve().parents[2]
PATH = ROOT / "scripts/research_r667c_financial_increment_recovery.py"


def _load() -> Any:
    spec = importlib.util.spec_from_file_location("research_r667c_recovery_test", PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


runner = _load()


def _frozen_contract_payload(original_payload: Any) -> dict:
    """Compensate only the disclosed runtime-cache drift; scientific inputs stay fail-closed."""
    actual = runner.ResearchPreregistration.model_validate_json(
        runner.PREREG_PATH.read_bytes()
    ).model_dump(mode="json")
    expected = original_payload()
    changed = {
        key
        for key in actual["input_hashes"].keys() | expected["input_hashes"].keys()
        if actual["input_hashes"].get(key) != expected["input_hashes"].get(key)
    }
    assert changed == {"current_members"}
    return restore_frozen_runtime_observation(actual, expected)


def test_final_recovery_binds_all_failed_predecessors() -> None:
    lineage = runner._recovery_lineage()
    assert lineage["predecessor_research_id"] == "R667B"
    assert lineage["statistics_computed_by_predecessor"] is False
    assert lineage["r667_failure"]["predecessor_research_id"] == "R667A"
    assert lineage["r667_failure"]["statistics_computed_by_predecessor"] is True
    assert lineage["r667_failure"]["r667_failure"]["predecessor_research_id"] == "R667"
    assert lineage["result_published_by_predecessor"] is False
    assert runner.output_policy()["active_version"] is None


def test_final_recovery_keeps_scientific_design() -> None:
    assert runner.scientific_design()["selection"] == runner.prior_recovery.scientific_design()["selection"]
    assert runner.scientific_design()["candidates"] == runner.prior_recovery.scientific_design()["candidates"]
    assert not runner.immediate_recovery.RESULT_PATH.exists()
    assert not runner.prior_recovery.RESULT_PATH.exists()
    assert not runner.predecessor.RESULT_PATH.exists()


@pytest.mark.skipif(not runner.PREREG_PATH.is_file(), reason="R667C not frozen yet")
def test_final_recovery_frozen_roundtrip_preserves_scientific_inputs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original_payload = runner._preregistration_payload
    monkeypatch.setattr(
        runner,
        "_preregistration_payload",
        lambda: _frozen_contract_payload(original_payload),
    )
    assert runner._verify_preregistration()["preregistration"].research_id == "R667C"


@pytest.mark.skipif(not runner.PREREG_PATH.is_file(), reason="R667C not frozen yet")
def test_cache_drift_compensation_rejects_scientific_input_drift(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    expected = _frozen_contract_payload(runner._preregistration_payload)
    expected["input_hashes"]["kline_daily_enriched_through_2026_11_05"] = "0" * 64
    monkeypatch.setattr(runner, "_preregistration_payload", lambda: expected)
    with pytest.raises(RuntimeError, match="frozen input_hashes changed"):
        runner._verify_preregistration()
