from __future__ import annotations

import copy
import importlib.util
import inspect
import math
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r666_etf_share_state_stats.py"


def _load_runner() -> Any:
    assert RUNNER.is_file(), f"missing R666 stats module: {RUNNER}"
    spec = importlib.util.spec_from_file_location(
        "research_r666_etf_share_state_stats_test", RUNNER
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


runner = _load_runner()


def _sessions(count: int) -> list[date]:
    start = date(2026, 1, 1)
    return [start + timedelta(days=index) for index in range(count)]


def _state_rows(dates: list[date], states: list[str | None]) -> list[dict[str, Any]]:
    return [{"date": session, "state": state} for session, state in zip(dates, states, strict=True)]


def test_r666_reuses_r665_state_semantics_without_changing_contract_defaults() -> None:
    assert runner.RESEARCH_ID == "R666"
    assert runner.RESEARCH_CONTRACT_HELPER_FOR.endswith(
        "r666_etf_share_state_screen_preregistration.json"
    )
    assert runner.ROLLING_WINDOW == 252
    assert runner.DIRECTION == "high"
    assert runner.STATE_WINDOW_IS_DAILY_OBSERVATIONS is True
    assert runner.MONTHLY_CARRY_IS_INDEPENDENT_SAMPLE is False
    assert runner.INFERENCE_SCOPE.endswith("no_portfolio_claim")
    rolling = inspect.signature(runner.rolling_t1_state).parameters
    assert rolling["window"].default == 252
    assert rolling["min_samples"].default == 252
    assert runner.__doc__ is not None
    assert "no file io" in runner.__doc__.lower()
    assert "no portfolio" in runner.__doc__.lower()


def test_rolling_state_requires_252_complete_rows_and_uses_only_t_minus_one() -> None:
    dates = _sessions(255)
    values = [float(index) for index in range(255)]
    rows = runner.rolling_t1_state(
        dates,
        values,
        window=runner.ROLLING_WINDOW,
        min_samples=runner.ROLLING_WINDOW,
    )
    assert all(row["state"] is None for row in rows[:252])
    assert rows[252]["state"] == "high"
    assert rows[252]["prev_value"] == pytest.approx(251.0)
    assert rows[252]["median"] == pytest.approx(125.5)
    assert rows[252]["window_n"] == 252
    assert rows[253]["state"] == "high"
    assert rows[253]["prev_value"] == pytest.approx(252.0)
    assert rows[253]["window_n"] == 252

    changed_current = copy.deepcopy(values)
    changed_current[253] = -1.0
    changed = runner.rolling_t1_state(
        dates,
        changed_current,
        window=runner.ROLLING_WINDOW,
        min_samples=runner.ROLLING_WINDOW,
    )
    assert changed[253] == rows[253]
    prefix = runner.rolling_t1_state(
        dates[:254],
        values[:254],
        window=runner.ROLLING_WINDOW,
        min_samples=runner.ROLLING_WINDOW,
    )
    assert prefix == rows[:254]


def test_rolling_state_null_inside_252_rows_is_unknown_without_fill() -> None:
    dates = _sessions(254)
    values: list[float | None] = [float(index) for index in range(254)]
    values[100] = None
    rows = runner.rolling_t1_state(
        dates,
        values,
        window=runner.ROLLING_WINDOW,
        min_samples=runner.ROLLING_WINDOW,
    )
    # The first otherwise-eligible state is at index 252; it has only 251
    # finite observations because the null must not be filled or skipped.
    assert rows[252]["state"] is None
    assert rows[252]["reason"] == "insufficient_window_samples"
    assert rows[252]["window_n"] == 251
    assert rows[252]["median"] is None
    assert rows[252]["high"] is None


def test_rolling_state_missing_latest_or_tie_stays_unknown() -> None:
    dates = _sessions(7)
    values = [1.0, 2.0, 3.0, 4.0, 5.0, None, 7.0]
    rows = runner.rolling_t1_state(dates, values, window=5, min_samples=5)
    assert rows[5]["state"] == "high"
    assert rows[6]["state"] is None
    assert rows[6]["reason"] == "previous_value_unknown"

    tie = runner.rolling_t1_state(
        dates,
        [1.0, 2.0, 3.0, 4.0, 5.0, 4.0, 7.0],
        window=5,
        min_samples=5,
    )
    assert tie[5]["state"] == "high"
    assert tie[6]["state"] is None
    assert tie[6]["reason"] == "tie_at_median"


def test_monthly_backward_carry_repeats_are_visible_and_prefix_rows_stay_stable() -> None:
    dates = _sessions(10)
    values = [0.10] * 3 + [0.20] * 5 + [0.05] * 2
    states = [
        "low",
        "low",
        "low",
        "high",
        "high",
        "high",
        "high",
        "high",
        "low",
        "low",
    ]
    full = runner.persistence_and_staleness(dates, values, _state_rows(dates, states))
    prefix = runner.persistence_and_staleness(
        dates[:7], values[:7], _state_rows(dates[:7], states[:7])
    )
    # A later row can extend the trailing run, but it cannot rewrite an
    # already completed run or its dates/count.
    assert full["value_runs"][0] == prefix["value_runs"][0]
    assert full["state_switch_count"] == 2
    assert full["max_unchanged_value_run"] == {
        "start_index": 3,
        "end_index": 7,
        "start_date": dates[3],
        "end_date": dates[7],
        "trading_days": 5,
        "value": pytest.approx(0.20),
    }
    assert full["distinct_value_count"] == 3
    assert full["non_null_observations"] == 10
    assert full["missing_observations"] == 0
    assert full["monthly_carry_scope"] == (
        "daily backward-carried rows are not independent monthly observations"
    )


def test_persistence_disclosure_reports_value_runs_missing_age_and_last_change() -> None:
    dates = _sessions(11)
    values: list[float | None] = [0.10] * 3 + [0.20] * 4 + [None, 0.20, None, None]
    states: list[str | None] = [
        "low",
        "low",
        "low",
        "high",
        "high",
        "high",
        "high",
        None,
        "high",
        "low",
        None,
    ]
    result = runner.persistence_and_staleness(dates, values, _state_rows(dates, states))
    assert result["value_runs"] == [
        {
            "start_index": 0,
            "end_index": 2,
            "start_date": dates[0],
            "end_date": dates[2],
            "trading_days": 3,
            "value": pytest.approx(0.10),
        },
        {
            "start_index": 3,
            "end_index": 6,
            "start_date": dates[3],
            "end_date": dates[6],
            "trading_days": 4,
            "value": pytest.approx(0.20),
        },
        {
            "start_index": 8,
            "end_index": 8,
            "start_date": dates[8],
            "end_date": dates[8],
            "trading_days": 1,
            "value": pytest.approx(0.20),
        },
    ]
    assert result["missing_observations"] == 3
    assert result["last_observed_date"] == dates[8]
    assert result["last_observed_value"] == pytest.approx(0.20)
    assert result["staleness_trading_days"] == 2
    assert result["last_value_change_date"] == dates[3]
    assert result["last_value_change_age_trading_days"] == 7
    assert result["state_switch_count"] == 2


def test_persistence_disclosure_fails_closed_on_bad_alignment_and_states() -> None:
    dates = _sessions(4)
    with pytest.raises(ValueError, match="equal length"):
        runner.persistence_and_staleness(dates, [0.1] * 3, _state_rows(dates, ["low"] * 4))
    with pytest.raises(ValueError, match="state"):
        runner.persistence_and_staleness(
            dates, [0.1] * 4, _state_rows(dates, ["low", "sideways", None, "high"])
        )
    with pytest.raises(ValueError, match="state dates"):
        runner.persistence_and_staleness(
            dates, [0.1] * 4, _state_rows([dates[0], dates[0], *dates[2:]], ["low"] * 4)
        )
    for bad in (True, math.nan, math.inf, 10**10000):
        with pytest.raises(ValueError, match="finite"):
            runner.persistence_and_staleness(
                dates,
                [0.1, bad, 0.2, 0.3],
                _state_rows(dates, ["low", "high", None, "low"]),
            )


def test_market_factor_duplicates_require_one_identical_non_null_value() -> None:
    dates = _sessions(3)
    rows = [
        {"date": dates[0], "symbol": "510300.SH", "etf_share_chg_1m": 0.1},
        {"date": dates[0], "symbol": "600000.SH", "etf_share_chg_1m": 0.1},
        {"date": dates[0], "symbol": "600001.SH", "etf_share_chg_1m": None},
        {"date": dates[1], "symbol": "510300.SH", "etf_share_chg_1m": None},
        {"date": dates[2], "symbol": "510300.SH", "etf_share_chg_1m": -0.2},
        {"date": dates[2], "symbol": "600000.SH", "etf_share_chg_1m": -0.2},
    ]
    result = runner.collapse_market_factor_rows(rows, "etf_share_chg_1m", dates=dates)
    assert result == [
        {"date": dates[0], "etf_share_chg_1m": 0.1},
        {"date": dates[1], "etf_share_chg_1m": None},
        {"date": dates[2], "etf_share_chg_1m": -0.2},
    ]


def test_market_factor_conflict_or_non_finite_value_fails_closed() -> None:
    session = date(2026, 1, 2)
    conflict = [
        {"date": session, "etf_share_chg_1m": 0.1},
        {"date": session, "etf_share_chg_1m": 0.2},
    ]
    with pytest.raises(ValueError, match="conflicting market factor"):
        runner.collapse_market_factor_rows(conflict, "etf_share_chg_1m")
    for bad in (True, math.nan, math.inf, 10**10000):
        with pytest.raises(ValueError, match="finite"):
            runner.collapse_market_factor_rows(
                [{"date": session, "etf_share_chg_1m": bad}], "etf_share_chg_1m"
            )


def test_market_factor_collapse_does_not_mutate_inputs_or_fill_missing_dates() -> None:
    dates = _sessions(4)
    rows = [
        {"date": dates[2], "etf_share_chg_1m": 0.2},
        {"date": dates[0], "etf_share_chg_1m": 0.1},
        {"date": dates[0], "etf_share_chg_1m": 0.1},
    ]
    before = copy.deepcopy(rows)
    result = runner.collapse_market_factor_rows(rows, "etf_share_chg_1m", dates=dates)
    assert [row["date"] for row in result] == dates
    assert [row["etf_share_chg_1m"] for row in result] == [
        0.1,
        None,
        0.2,
        None,
    ]
    assert rows == before
