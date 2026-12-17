from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r792_post_hoc_multiple_testing_audit.py"


def _runner() -> Any:
    spec = importlib.util.spec_from_file_location("r792_synthetic", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_design_metrics_does_not_execute_return_backtests(monkeypatch: pytest.MonkeyPatch) -> None:
    runner = _runner()
    monkeypatch.setattr(runner.r776, "_replay", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("replay called")))
    monkeypatch.setattr(runner, "_run", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("run called")))
    metrics = runner.design_metrics()
    assert metrics["source"]["observations"] > 0
    assert metrics["trial_family"]["count"] >= runner.MIN_TRIAL_FAMILY
    assert metrics["deflated_sharpe_sampling_sigma_daily"] > 0


def test_trial_family_keeps_n_and_dispersion_on_same_values() -> None:
    runner = _runner()
    family = runner.trial_family()
    assert family["count"] == len(family["variants"])
    assert family["count"] == len(family["sharpe_daily"])
    assert family["sigma_daily_sharpe"] > 0


def test_curve_returns_requires_complete_finite_curve() -> None:
    runner = _runner()
    curve = [
        {"value": 1.0},
        {"value": 1.1},
        {"value": 0.99},
    ]
    returns = runner._curve_returns(curve, 2)
    assert returns == pytest.approx([0.1, -0.1])
    with pytest.raises(ValueError, match="curve length"):
        runner._curve_returns(curve, 3)
    with pytest.raises(ValueError, match="daily return"):
        runner._curve_returns([{"value": 1.0}, {"value": 0.0}], 1)


def test_preregistration_payload_validates_with_single_trial_family() -> None:
    from app.factor_research.research_contract import ResearchPreregistration

    runner = _runner()
    metrics = runner.design_metrics()
    payload = runner.preregistration_payload(metrics)
    validated = ResearchPreregistration.model_validate(payload)
    assert validated.research_id == "R792"
    assert validated.parameters["trial_family"]["count"] == metrics["trial_family"]["count"]
    assert validated.gates["post_hoc"] is True
    assert validated.gates["selection_performed"] is False
