from __future__ import annotations

import copy
import importlib.util
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fixtures.r667_frozen_contract import restore_frozen_runtime_observation

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r667_financial_increment_screen.py"
PREREG = ROOT / "data/factor_research/research/r667_financial_increment_screen_preregistration.json"


def _module() -> Any:
    assert RUNNER.is_file()
    spec = importlib.util.spec_from_file_location(
        "research_r667_financial_increment_screen_test", RUNNER
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


runner = _module()


def _frozen_payload() -> dict:
    actual = runner.ResearchPreregistration.model_validate_json(PREREG.read_bytes()).model_dump(mode="json")
    expected = runner._preregistration_payload()
    return restore_frozen_runtime_observation(actual, expected)


def test_scope_and_directions_are_frozen() -> None:
    assert runner.RESEARCH_ID == "R667"
    assert runner.RESEARCH_TYPE == "statistical_screen"
    assert set(runner.EXPECTED_CANDIDATES) == {
        "management_expense_ratio_ttm_low",
        "revenue_yoy_latest",
    }
    assert runner.stats.HORIZONS == (20, 60)
    assert runner.stats.FACTOR_DIRECTIONS == {
        "management_expense_ratio_ttm_low": "high",
        "revenue_yoy_latest": "low",
    }
    assert runner.output_policy()["active_version"] is None
    assert not runner.output_policy()["orders_generated"]


def test_candidate_binding_uses_frozen_r661a_train_evidence() -> None:
    binding = runner._candidate_binding()
    for factor_id, row in binding.items():
        assert row["direction"] == runner.EXPECTED_CANDIDATES[factor_id]["direction"]
        assert row["scope"].endswith("revalidation_not_new_factor")
        if factor_id == "revenue_yoy_latest":
            assert "P8" in row["prior_negative"]
        else:
            assert "P8" not in row["prior_negative"]
        assert row["r661a_orientation"]["validation_used"] is False
        assert row["r661a_orientation"]["recent_used"] is False


def test_changed_r661a_direction_or_pit_status_fails_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    result = json.loads(runner.R661A_RESULT_PATH.read_text())
    changed = copy.deepcopy(result)
    changed["metrics"]["factors"]["management_expense_ratio_ttm_low"]["orientation"][
        "selected_sign"
    ] = -1
    monkeypatch.setattr(
        runner.json,
        "loads",
        lambda raw: changed if raw == runner.R661A_RESULT_PATH.read_text() else json.loads(raw),
    )
    with pytest.raises(RuntimeError, match="orientation changed"):
        runner._candidate_binding()


def test_design_forbids_broad_vetoes_and_parameter_search() -> None:
    design = runner.scientific_design()
    assert design["selection"]["scope"] == "train_only"
    assert design["selection"]["test_family_size"] == 4
    assert design["selection"]["validation_recent_full_used_for_selection"] is False
    assert design["standard_validation"]["gbm"]["status"] == "not_applicable"
    assert "single_window_mdd" in design["followup"]["broad_vetoes_forbidden"]
    assert "monthly_profit" in design["followup"]["broad_vetoes_forbidden"]
    assert design["label_protocol"]["not_portfolio_return"] is True


def test_r667_retains_failed_execution_comparison_before_recovery() -> None:
    frozen = runner.ResearchPreregistration.model_validate_json(PREREG.read_bytes())
    expected = runner.ResearchPreregistration.model_validate(
        _frozen_payload()
    )
    # R667 retained the old typed/dict comparison; this exact false mismatch
    # is fixed only by the separately bound R667A recovery runner.
    assert frozen.execution != expected.model_dump(mode="json")["execution"]
    assert frozen.model_dump(mode="json")["execution"] == expected.model_dump(mode="json")["execution"]
    assert frozen.parameters == expected.parameters
    attempt = json.loads(runner.ATTEMPT_PATH.read_text())
    assert attempt["status"] == "attempt_1_failed_before_result_publication"
    assert attempt["impact"]["statistics_computed"] is False
    assert attempt["impact"]["result_published"] is False
    assert not runner.RESULT_PATH.exists()


def test_missing_frozen_preregistration_stops_before_statistics(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if PREREG.exists():
        pytest.skip("applies to the pre-freeze state")
    monkeypatch.setattr(
        runner.stats,
        "analyze_panel",
        lambda panel: pytest.fail("statistics ran before preregistration"),
    )
    with pytest.raises(FileNotFoundError):
        runner.run_and_publish()
    assert not runner.RESULT_PATH.exists()


def test_result_is_never_active_and_no_backtest_entrypoint() -> None:
    payload = _frozen_payload()
    assert payload["output_policy"]["active_version"] is None
    assert payload["sample"]["historical_pit_claim"] is False
    assert payload["execution"]["matching"].endswith("no_trade_simulation")
    assert payload["parameters"]["r661a_input_reconciliation"]["drift"]
    assert (
        payload["parameters"]["r661a_input_reconciliation"]["status"]
        == "new_current_observation_not_full_frozen_reproduction"
    )


def test_cutoff_and_no_future_schedule_declaration() -> None:
    assert date(2026, 11, 5) == runner.stats.CUTOFF
    assert runner.PREREG_PATH.suffix == ".json"
    text = RUNNER.read_text()
    assert "run_with_evidence(" not in text
    assert "apscheduler" not in text.lower()
