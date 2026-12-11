from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import research_r665_credit_state_screen as runner  # noqa: E402


def test_frozen_research_boundary_and_source_identity() -> None:
    assert runner.RESEARCH_ID == "R665"
    assert runner.RESEARCH_TYPE == "statistical_screen"
    assert date(2026, 11, 5) == runner.CUTOFF
    assert runner.HORIZONS == (20, 60)
    assert runner.EXPECTED_RUN_ID == "24ac4ccc15"
    assert runner.scientific_design()["labels"]["window_rule"] == (
        "t and label_end both within window"
    )
    assert runner.scientific_design()["uncertainty"]["block_permutation"]["block_size"] == (
        "equals_horizon"
    )
    assert runner.output_policy() == {
        "active_version": None,
        "orders_generated": False,
        "paper_target_generated": False,
        "production_enabled": False,
    }


def test_window_indices_exclude_labels_crossing_train_or_validation() -> None:
    dates = [date(2022, 1, 1) + timedelta(days=index) for index in range(100)]
    for horizon in runner.HORIZONS:
        labels = runner._stats().forward_sum_labels(dates, [0.001] * len(dates), horizon)
        selected = runner._window_indices(dates, labels, dates[0], dates[80])
        assert selected
        assert all(dates[index] <= dates[80] for index in selected)
        assert all(labels[index]["label_end"] <= dates[80] for index in selected)
        assert max(selected) == 80 - horizon
        assert 80 not in selected


def test_daily_excess_uses_actual_shared_sessions_and_simple_difference() -> None:
    dates = ["2024-01-01", "2024-01-02", "2024-01-03"]
    curve = [
        {"date": day, "value": value}
        for day, value in zip(dates, [100.0, 110.0, 121.0], strict=True)
    ]
    actual_dates, excess = runner._daily_excess(
        curve,
        {"2024-01-02": 0.02, "2024-01-03": 0.01},
    )
    assert actual_dates == [date(2024, 1, 2), date(2024, 1, 3)]
    assert excess == pytest.approx([0.08, 0.09])


def test_condition_regression_receives_t_minus_one_controls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dates = [date(2022, 1, 1) + timedelta(days=index) for index in range(330)]
    excess = [0.001 + (index % 7) * 0.0001 for index in range(len(dates))]
    macro = [
        {
            "date": day,
            "credit": float(index + 1),
            "erp": float(index + 101),
            "turnover_hhi_z": float(index + 201),
            "hs300_turnover_z": float(index + 301),
        }
        for index, day in enumerate(dates)
    ]
    observed: dict[str, Any] = {}
    real = runner._stats()

    def capture_regression(y, high, controls, *, horizon, min_samples):
        observed.update(
            y=y,
            high=high,
            controls=controls,
            horizon=horizon,
            min_samples=min_samples,
        )
        return {"ok": False, "reason": "capture_only", "coef": None}

    monkeypatch.setattr(real, "adjusted_hac_regression", capture_regression)
    result = runner.evaluate_condition(
        dates,
        excess,
        macro,
        horizon=20,
        start=dates[0],
        end=dates[310],
    )
    assert observed["horizon"] == 20
    assert result["adjusted_hac"]["reason"] == "capture_only"
    # The first evaluable state is at index 252: controls come from index 251.
    assert observed["controls"]["erp"][0] == 352.0
    assert observed["controls"]["turnover_hhi_z"][0] == 452.0
    assert observed["controls"]["hs300_turnover_z"][0] == 552.0
    assert result["state_unknown_rows"] == 252


def _statistic(difference: float, coefficient: float) -> dict[str, Any]:
    return {
        "conditional": {"raw_difference": difference},
        "hac": {"ok": True, "p_value": 0.3},
        "permutation": {"ok": True, "p_value": 0.4},
        "adjusted_hac": {"ok": True, "coef": {"high": coefficient}},
    }


def test_train_only_disposition_has_no_validation_or_pvalue_reselection() -> None:
    positive = runner._train_disposition(
        {"train": {"20": _statistic(0.01, 0.001), "60": _statistic(0.02, 0.002)}}
    )
    negative = runner._train_disposition(
        {"train": {"20": _statistic(0.01, 0.001), "60": _statistic(-0.02, 0.002)}}
    )
    assert positive["train_supported_for_watch_only"] is True
    assert positive["conclusion"] == "watch_only"
    assert positive["followup_authorized"] is False
    assert negative["train_supported_for_watch_only"] is False
    assert negative["conclusion"] == "rejected"
    assert negative["validation_recent_full_used_for_selection"] is False
