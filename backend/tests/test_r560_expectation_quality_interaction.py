from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path

import polars as pl

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r560b_expectation_quality_interaction.py"
CANDIDATES = ROOT / "data" / "factor_research" / "candidates" / "r560"
EXPECTED_IDS = {
    "cf_r560_expectation_drift",
    "cf_r560_cash_quality_safety",
    "cf_r560_expectation_quality_additive",
    "cf_r560_expectation_quality_interaction",
}


def _runner():
    spec = importlib.util.spec_from_file_location(
        "r560b_expectation_quality_interaction", RUNNER
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_r560_declares_statistical_screen_contract() -> None:
    module = _runner()
    assert module.RESEARCH_TYPE == "statistical_screen"
    assert module.RESEARCH_ID == "R560B"
    assert module.HORIZONS == (20, 60)
    assert module.RESEARCH_PREREGISTRATION.endswith(
        "r560b_expectation_quality_interaction_preregistration.json"
    )
    assert tuple(sorted(EXPECTED_IDS)) == module.EXPECTED_CANDIDATES
    design = module.scientific_design()
    assert design["execution"] == {
        "matching": "signal_close_to_horizon_close_return",
        "cost_multiplier": 2,
        "leverage": "none",
        "max_exposure_pct": 1.0,
    }
    assert design["cost_multipliers"] == [3, 5]
    assert design["cost_policy"] == "2x baseline; 3x stress; 5x warning only"


def test_r560b_binds_the_frozen_r560_failure_as_input() -> None:
    module = _runner()
    failure = ROOT / (
        "data/factor_research/research/"
        "r560_attempt1_prereg_execution_contract_failure.json"
    )
    assert module._input_paths(ROOT)["r560_failure"] == failure
    assert failure.is_file()


def test_r560_candidate_definitions_are_complete_and_sidecar_bound() -> None:
    module = _runner()
    definitions = module.load_candidate_definitions(ROOT)
    assert set(definitions) == EXPECTED_IDS
    assert definitions["cf_r560_expectation_quality_interaction"]["kind"] == "interaction"
    assert definitions["cf_r560_expectation_quality_additive"]["kind"] == "composite"
    for factor_id, definition in definitions.items():
        assert definition["id"] == factor_id
        assert definition["status"] == "draft"
        assert definition["members"]
        module.verify_sidecar(CANDIDATES / f"{factor_id}.json")


def test_r560_multiplicative_interaction_requires_both_sides() -> None:
    module = _runner()
    frame = pl.DataFrame(
        {
            "symbol": ["a", "b", "c", "d"],
            "date": [date(2024, 1, 2)] * 4,
            "expectation": [1.0, 1.0, 4.0, None],
            "quality": [1.0, 4.0, 4.0, 4.0],
        }
    )
    scored = module.add_interaction_score(frame, "expectation", "quality")
    values = scored["_r560_interaction"].to_list()
    assert values[0] < values[1] < values[2]
    assert values[3] is None


def test_r560_candidate_gate_uses_train_and_validation_only() -> None:
    module = _runner()
    passing = {
        "coverage": {"factor_non_null_ratio": 0.9, "valid_dates": 800},
        "train_ic": 0.02,
        "validation_ic": 0.01,
        "recent_ic": -0.5,
        "incremental": {
            "train": {"directional_delta": 0.004, "p_value": 0.10}
        },
        "q_value": 0.12,
        "correlation_to_stable7": 0.4,
    }
    candidate = module.candidate_gate(
        {"horizons": {"20": {**passing, "validation_ic": -0.01}, "60": passing}}
    )
    assert candidate["selection_pass"] is True
    assert candidate["primary_horizon"] == 60
    assert candidate["diagnostics"]["recent_is_diagnostic_only"] is True

    rejected = module.candidate_gate(
        {"horizons": {"20": passing, "60": {**passing, "validation_ic": -0.01}}}
    )
    assert rejected["selection_pass"] is False


def test_r560_coverage_counts_valid_cross_sections() -> None:
    module = _runner()
    frame = pl.DataFrame(
        {
            "date": [date(2024, 1, 2)] * 3 + [date(2024, 1, 3)] * 2,
            "candidate": [1.0, None, 3.0, None, None],
        }
    )
    coverage = module._coverage(frame, "candidate")
    assert coverage["valid_factor_rows"] == 2
    assert coverage["valid_dates"] == 1
    assert coverage["minimum_cross_section"] == 2
