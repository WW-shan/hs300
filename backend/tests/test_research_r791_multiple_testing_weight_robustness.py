from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r791_multiple_testing_weight_robustness.py"


def _runner() -> Any:
    spec = importlib.util.spec_from_file_location("r791_synthetic", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_deflated_sharpe_returns_probability_and_penalizes_more_trials() -> None:
    runner = _runner()
    values = [0.001] * 300
    # Add deterministic variation so volatility and DSR are finite.
    values = [0.001 + ((i % 7) - 3) * 0.0004 for i in range(300)]
    few = runner.deflated_sharpe(values, 10, 0.03)
    many = runner.deflated_sharpe(values, 500, 0.03)
    assert 0.0 <= few["deflated_sharpe_probability"] <= 1.0
    assert many["deflated_sharpe_probability"] <= few["deflated_sharpe_probability"]
    assert few["observations"] == 300


def test_deflated_sharpe_rejects_invalid_sampling_dispersion() -> None:
    runner = _runner()
    import pytest

    with pytest.raises(ValueError, match="dispersion"):
        runner.deflated_sharpe([0.001, 0.002], 10, float("nan"))
    with pytest.raises(ValueError, match="dispersion"):
        runner.deflated_sharpe([0.001, 0.002], 10, 0.0)


def test_trial_counts_are_positive() -> None:
    runner = _runner()
    counts = runner.trial_counts()
    assert counts["distinct_factor_ids"] > 0
    assert counts["distinct_candidate_variants"] > 0
    assert counts["research_ledger_records"] >= 400
    assert counts["dsr_trial_scenarios"]


def test_preregistration_payload_validates() -> None:
    from app.factor_research.research_contract import ResearchPreregistration

    runner = _runner()
    metrics = {
        "trial_counts": {
            "distinct_factor_ids": 79,
            "trial_registry_records": 159,
            "distinct_candidate_variants": 305,
            "research_ledger_records": 480,
            "dsr_trial_scenarios": [79, 159, 305, 480],
        },
        "standard_validation": {
            "suite_version": "v1",
            "schema_version": 1,
            "status": "not_applicable",
            "reason": "audit",
            "artifacts": [],
            "gbm": {"required": False, "status": "not_applicable", "reason": "none"},
            "parameter_mc": {"required": False, "status": "not_applicable", "reason": "none"},
        },
            "deflated_sharpe_sampling_sigma_daily": 0.0303,
    }
    payload = runner.preregistration_payload(metrics)
    validated = ResearchPreregistration.model_validate(payload)
    assert validated.research_id == "R791"
    assert validated.research_type == "diagnostic_simulation"
