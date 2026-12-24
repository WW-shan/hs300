"""Regression tests for frozen monthly sleeve weights in R343-derived runners."""

import importlib.util
from datetime import date
from pathlib import Path

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "data/strategies/ai/.iterations/ai_hs300_multi_factor_rank/evidence"
TARGET = (0.45, 0.45, 0.10)


def load_runner():
    path = EVIDENCE / "monthly_sleeve_nav_v2.py"
    spec = importlib.util.spec_from_file_location("monthly_sleeve_nav_v2", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def curves(days, values):
    return tuple(
        pl.DataFrame({"date": days, "value": series})
        for series in values
    )


def test_monthly_sleeve_nav_preserves_drift_until_month_end():
    module = load_runner()
    days = [date(2024, 1, 2), date(2024, 1, 3), date(2024, 1, 4)]
    module._three_sleeve_targets = lambda dates, _returns, _cap: [
        (day, TARGET) for day in dates
    ]

    nav, _ = module.combine_three(
        curves(days, ([1.0, 2.0, 1.0], [1.0, 0.5, 1.0], [1.0, 2.0, 1.0])),
        round_trip_cost=0.0,
        c_weight_cap=0.10, target_builder=lambda dates, _returns, _cap: [(day, TARGET) for day in dates],
    )

    assert nav["value"].to_list() == pytest.approx([1.0, 1.325, 1.0])


def test_month_end_turnover_fee_is_charged_after_sleeve_drift():
    module = load_runner()
    days = [date(2024, 1, 2), date(2024, 1, 3), date(2024, 2, 1)]
    next_target = (0.2, 0.7, 0.1)
    targets = [(days[0], TARGET), (days[-1], next_target)]
    module._three_sleeve_targets = lambda _dates, _returns, _cap: targets

    nav, _ = module.combine_three(
        curves(days, ([1.0, 2.0, 2.0], [1.0, 0.5, 0.5], [1.0, 2.0, 2.0])),
        round_trip_cost=0.01,
        c_weight_cap=0.10, target_builder=lambda _dates, _returns, _cap: targets,
    )

    gross = 0.45 * 2.0 + 0.45 * 0.5 + 0.10 * 2.0
    actual = [0.45 * 2.0 / gross, 0.45 * 0.5 / gross, 0.10 * 2.0 / gross]
    turnover = 0.5 * sum(abs(new - old) for new, old in zip(next_target, actual, strict=True))
    expected_month_end = gross * (1.0 - turnover * 0.01)
    assert nav["value"].to_list()[1] == pytest.approx(expected_month_end)
