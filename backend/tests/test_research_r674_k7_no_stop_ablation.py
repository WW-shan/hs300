from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r674_k7_no_stop_ablation.py"


def _runner() -> Any:
    spec = importlib.util.spec_from_file_location("research_r674_runner_test", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _point(**updates: Any) -> dict[str, Any]:
    point = {
        "variant": "k7_equal_nostop_p10_c3_v044",
        "mean_incremental_excess_annual": 0.02,
        "compounded_incremental_return": 0.03,
        "mean_incremental_sharpe": 0.1,
        "min_incremental_sharpe": -0.8,
        "worst_fold_max_drawdown": -0.2,
    }
    point.update(updates)
    return point


def test_run_plan_has_twelve_new_and_twelve_replays() -> None:
    runner = _runner()
    plan = runner.run_plan()
    assert plan["counts"] == {
        "new": 12,
        "reuse": 12,
        "total": 24,
        "per_variant": {runner.CONTROL_VARIANT: 12, runner.CANDIDATE_VARIANT: 12},
    }
    assert {row["window"] for row in plan["new_runs"] if row["cost"] == "5x"} == {"full"}


def test_candidate_is_equal_except_explicit_none_stop_loss() -> None:
    runner = _runner()
    spec = runner.candidate_spec()
    assert spec["position_sizing"] == "equal"
    assert spec["stop_loss"] is None
    assert spec["max_hold_days"] == 60
    assert spec["top_rank"] == 20
    assert spec["trailing_stop"] is None


def test_selection_requires_positive_mean_and_compounded_returns_only() -> None:
    runner = _runner()
    assert runner.select_no_stop_increment(_point())["selected_variant"] == runner.CANDIDATE_VARIANT
    assert runner.select_no_stop_increment(_point(mean_incremental_excess_annual=-0.001))["selected_variant"] is None


@pytest.mark.parametrize("field", ["mean_incremental_excess_annual", "compounded_incremental_return"])
@pytest.mark.parametrize("value", [None, float("nan"), True, 0.0])
def test_invalid_income_is_ineligible_not_zero_filled(field: str, value: Any) -> None:
    runner = _runner()
    selection = runner.select_no_stop_increment(_point(**{field: value}))
    assert selection["selected_variant"] is None
    assert selection["selection_eligible"] is False


@pytest.mark.parametrize("field", ["mean_incremental_sharpe", "worst_fold_max_drawdown"])
def test_risk_missing_is_disclosed_not_vetoed(field: str) -> None:
    runner = _runner()
    selection = runner.select_no_stop_increment(_point(**{field: None}))
    assert selection["selected_variant"] == runner.CANDIDATE_VARIANT
    assert field in selection["risk_unknowns"]


def test_validation_requires_absolute_and_incremental_positive() -> None:
    runner = _runner()
    selected = runner.CANDIDATE_VARIANT
    control = runner.CONTROL_VARIANT

    def runs(candidate: float, base: float = 0.01) -> dict[str, dict[str, Any]]:
        return {
            f"{selected}|validation|2x": {"metrics": {"excess_hs300_annual": candidate}},
            f"{control}|validation|2x": {"metrics": {"excess_hs300_annual": base}},
        }

    assert runner.validation_confirmation({"selected_variant": selected}, runs(0.02))["validation_confirmed"] is True
    assert runner.validation_confirmation({"selected_variant": selected}, runs(0.005))["validation_confirmed"] is False
    assert runner.validation_confirmation({"selected_variant": None}, {})["not_run_as_confirmation"] is True


def test_confirmed_recovery_is_still_diagnostic_only() -> None:
    runner = _runner()
    assert runner.result_conclusion({"validation_confirmed": True}) == "diagnostic_only"


def test_control_subset_is_exactly_twelve_equal_manifests() -> None:
    runner = _runner()
    records = runner.control_records()
    assert len(records) == 12
    assert all(row["variant"] == runner.CONTROL_VARIANT for row in records)
    assert len({row["run_id"] for row in records}) == 12


def test_manifest_config_requires_explicit_none_stop() -> None:
    runner = _runner()
    fold = runner.FOLDS[0]
    manifest = {
        "config": {
            "start": str(fold["start"]),
            "end": str(fold["end"]),
            "position_sizing": "equal",
            "position_policy": None,
            "position_policy_params": None,
            "matching": "open_t+1",
            "entry_fill": "open_t+1",
            "exit_fill": "open_t+1",
            "max_positions": 10,
            "max_exposure_pct": 1.0,
            "hs300": False,
            "params": {
                "scoring": {runner.base.SCORE_FIELD: 1.0},
                "directions": {runner.base.SCORE_FIELD: "high"},
                "top_rank": 20,
                "max_industry_positions": 3,
            },
            "overrides": {"max_hold_days": 60, "stop_loss": None, "trailing_stop": None},
            **runner._COST_PROFILES["2x"],
        }
    }
    assert all(runner._manifest_checks(manifest, fold["id"], "2x").values())
    manifest["config"]["overrides"]["stop_loss"] = -0.12
    assert runner._manifest_checks(manifest, fold["id"], "2x")["stop_loss_none"] is False
