from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r758_erp_risk_budget.py"


def _runner() -> Any:
    spec = importlib.util.spec_from_file_location("r758_synthetic", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_low_erp_uses_lower_exposure_and_otherwise_full() -> None:
    runner = _runner()
    dates = [date(2024, 1, 2), date(2024, 1, 3), date(2024, 1, 4)]
    source = pl.DataFrame(
        {
            "date": dates,
            "equity_risk_premium": [5.0, 1.0, 6.0],
        }
    )
    frame, diag = runner.erp_exposure_panel(source, dates)
    assert frame["exposure"].to_list() == [runner.DEFAULT_EXPOSURE, runner.DEFAULT_EXPOSURE, runner.LOW_EXPOSURE]
    assert diag["low_erp_dates"] == 1


def test_insufficient_window_keeps_default_exposure() -> None:
    runner = _runner()
    dates = [date(2024, 1, 2), date(2024, 1, 3)]
    source = pl.DataFrame(
        {
            "date": dates,
            "equity_risk_premium": [1.0, 2.0],
        }
    )
    frame, diag = runner.erp_exposure_panel(source, dates)
    assert frame["exposure"].to_list() == [runner.DEFAULT_EXPOSURE, runner.DEFAULT_EXPOSURE]
    assert diag["low_erp_dates"] == 0


def test_base_module_configures_fixed_full_weight() -> None:
    runner = _runner()
    module = runner._base_module()
    module._module = runner._module_high(module)
    arm = module._module()
    assert arm.engine.FACTOR_DIRECTION == runner.DIRECTION
    assert arm.engine.RAW_RANK_FIELD == runner.RAW_RANK_FIELD
    assert arm.engine.candidate_spec()["candidate_weight"] == runner.WEIGHT
