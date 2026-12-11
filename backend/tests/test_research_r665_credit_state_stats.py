from __future__ import annotations

import copy
import importlib.util
import inspect
import math
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r665_credit_state_stats.py"


def _load_runner() -> Any:
    assert RUNNER.is_file(), f"missing R665 stats module: {RUNNER}"
    spec = importlib.util.spec_from_file_location("research_r665_credit_state_stats_test", RUNNER)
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


def _label_rows(dates: list[date], labels: list[float | None]) -> list[dict[str, Any]]:
    return [{"date": session, "label": label} for session, label in zip(dates, labels, strict=True)]


def test_rolling_t1_state_toy_known_median() -> None:
    dates = _sessions(8)
    values = [1.0, 2.0, 3.0, 4.0, 5.0, 10.0, 0.0, 6.0]
    rows = runner.rolling_t1_state(dates, values, window=5, min_samples=5)
    assert [row["state"] for row in rows[:5]] == [None] * 5
    assert rows[5]["state"] == "high"  # prev 5 > median([1,2,3,4,5]) = 3
    assert rows[5]["median"] == pytest.approx(3.0)
    assert rows[6]["state"] == "high"  # prev 10 > median([2,3,4,5,10]) = 4
    assert rows[7]["state"] == "low"  # prev 0 < median([3,4,5,10,0]) = 4
    assert rows[7]["high"] == 0.0


def test_rolling_t1_state_uses_previous_session_not_current_value() -> None:
    dates = _sessions(8)
    values = [1.0, 2.0, 3.0, 4.0, 5.0, 0.0, 6.0, 7.0]
    rows = runner.rolling_t1_state(dates, values, window=5, min_samples=5)
    # At t=5 the current value 0 would be below the median, but the state must
    # use the previous session's 5.0 and is therefore high.
    assert rows[5]["state"] == "high"
    assert rows[5]["prev_value"] == pytest.approx(5.0)
    # At t=6 the previous value is the prior session's 0.0, ignoring current 6.
    assert rows[6]["state"] == "low"
    assert rows[6]["prev_value"] == pytest.approx(0.0)


def test_rolling_t1_state_minimum_sample_boundary() -> None:
    dates = _sessions(5)
    rows = runner.rolling_t1_state(dates, [1.0, 2.0, 3.0, 4.0, 5.0], window=3, min_samples=3)
    assert [row["state"] for row in rows[:3]] == [None, None, None]
    assert rows[3]["state"] == "high"
    assert rows[3]["window_n"] == 3
    assert rows[4]["state"] == "high"
    assert rows[4]["window_n"] == 3


def test_rolling_t1_state_preserves_nulls_as_unknown() -> None:
    dates = _sessions(7)
    values: list[float | None] = [1.0, 2.0, None, 4.0, 5.0, 6.0, 7.0]
    rows = runner.rolling_t1_state(dates, values, window=5, min_samples=5)
    assert rows[3]["state"] is None
    assert rows[3]["reason"] == "previous_value_unknown"
    assert rows[5]["state"] is None
    assert rows[5]["reason"] == "insufficient_window_samples"
    assert rows[5]["window_n"] == 4
    assert all(row["median"] is None for row in rows if row["state"] is None)
    assert all(row["high"] is None for row in rows if row["state"] is None)


def test_rolling_t1_state_tie_is_unknown_not_forced_low() -> None:
    dates = _sessions(5)
    rows = runner.rolling_t1_state(dates, [1.0, 2.0, 3.0, 3.0, 4.0], window=3, min_samples=3)
    assert rows[3]["state"] == "high"
    assert rows[4]["state"] is None
    assert rows[4]["reason"] == "tie_at_median"
    assert rows[4]["median"] == pytest.approx(3.0)


def test_rolling_t1_state_rejects_bad_dates_and_windows() -> None:
    sessions = _sessions(3)
    with pytest.raises(ValueError):
        runner.rolling_t1_state([sessions[1], sessions[0]], [1.0, 2.0])
    with pytest.raises(ValueError):
        runner.rolling_t1_state([sessions[0], sessions[0]], [1.0, 2.0])
    with pytest.raises(ValueError):
        runner.rolling_t1_state(sessions, [1.0, 2.0, 3.0], window=3, min_samples=4)
    with pytest.raises(ValueError):
        runner.rolling_t1_state(sessions, [1.0, 2.0], window=2)


def test_rolling_t1_state_no_future_leak_or_input_mutation() -> None:
    dates = _sessions(8)
    values = [1.0, 3.0, 2.0, 5.0, 4.0, 8.0, 6.0, 7.0]
    dates_before = copy.deepcopy(dates)
    values_before = copy.deepcopy(values)
    full = runner.rolling_t1_state(dates, values, window=3, min_samples=3)
    prefix = runner.rolling_t1_state(dates[:6], values[:6], window=3, min_samples=3)
    assert full[:6] == prefix
    assert dates == dates_before
    assert values == values_before


def test_forward_sum_labels_uses_next_h_sessions_excluding_t() -> None:
    dates = _sessions(6)
    daily = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6]
    rows = runner.forward_sum_labels(dates, daily, horizon=2)
    assert rows[0]["label"] == pytest.approx(0.5)  # 0.2 + 0.3, not 0.1
    assert rows[1]["label"] == pytest.approx(0.7)  # 0.3 + 0.4
    assert rows[2]["label"] == pytest.approx(0.9)
    assert rows[3]["label"] == pytest.approx(1.1)
    assert rows[0]["label_end"] == dates[2]
    assert rows[3]["label_end"] == dates[5]
    assert rows[4]["label"] is None and rows[4]["reason"] == "insufficient_future_sessions"
    assert rows[5]["label"] is None and rows[5]["reason"] == "insufficient_future_sessions"


def test_forward_sum_labels_requires_all_horizon_values() -> None:
    dates = _sessions(6)
    daily: list[float | None] = [0.1, 0.2, None, 0.4, 0.5, 0.6]
    rows = runner.forward_sum_labels(dates, daily, horizon=2)
    assert rows[0]["label"] is None and rows[0]["reason"] == "missing_future_value"
    assert rows[1]["label"] is None
    assert rows[2]["label"] == pytest.approx(0.9)
    assert rows[2]["label_end"] == dates[4]
    assert rows[3]["label"] == pytest.approx(1.1)
    assert rows[4]["label"] is None


def test_forward_sum_labels_rejects_bad_horizon_and_lengths() -> None:
    dates = _sessions(3)
    with pytest.raises(ValueError):
        runner.forward_sum_labels(dates, [0.1, 0.2, 0.3], horizon=0)
    with pytest.raises(ValueError):
        runner.forward_sum_labels(dates, [0.1, 0.2], horizon=1)


def test_conditional_summary_golden_values() -> None:
    dates = _sessions(6)
    states = [None, "high", "low", "high", "low", None]
    labels = [None, 0.10, 0.01, 0.20, 0.03, None]
    result = runner.conditional_summary(
        _state_rows(dates, states),
        _label_rows(dates, labels),
        horizon=2,
        min_samples=2,
    )
    assert result["ok"] is True
    assert result["n_high"] == 2
    assert result["n_low"] == 2
    assert result["mean_high_label"] == pytest.approx(0.15)
    assert result["mean_low_label"] == pytest.approx(0.02)
    assert result["raw_difference"] == pytest.approx(0.13)
    assert result["mean_daily_difference"] == pytest.approx(0.065)
    assert result["annualized_difference"] == pytest.approx(0.13 * 252.0 / 2.0)
    assert result["inference_scope"] == runner.INFERENCE_SCOPE


def test_conditional_summary_fails_closed_below_minimum() -> None:
    dates = _sessions(4)
    result = runner.conditional_summary(
        _state_rows(dates, ["high", "low", "high", "low"]),
        _label_rows(dates, [0.1, 0.05, 0.2, 0.04]),
        horizon=2,
        min_samples=3,
    )
    assert result["ok"] is False
    assert result["reason"] == "insufficient_sample"
    assert result["n_high"] == 2 and result["n_low"] == 2
    assert result["mean_high_label"] is None
    assert result["mean_low_label"] is None
    assert result["raw_difference"] is None
    assert result["mean_daily_difference"] is None
    assert result["annualized_difference"] is None


def test_newey_west_matches_full_ordered_state_ols_hac() -> None:
    dates = _sessions(40)
    states = ["high"] * 20 + ["low"] * 20
    high_daily = [0.010 + 0.001 * math.sin(index) for index in range(20)]
    low_daily = [-0.005 + 0.001 * math.cos(index) for index in range(20)]
    daily = high_daily + low_daily
    labels = [value * 2 for value in daily]
    result = runner.newey_west(
        _state_rows(dates, states),
        _label_rows(dates, labels),
        horizon=2,
        min_samples=10,
    )
    expected = runner.adjusted_hac_regression(
        daily,
        [1.0] * 20 + [0.0] * 20,
        horizon=2,
        min_samples=10,
    )
    expected_difference = float(np.mean(high_daily) - np.mean(low_daily))
    expected_se = expected["se"]["high"]
    high_mean = float(np.mean(high_daily))
    low_mean = float(np.mean(low_daily))
    assert result["ok"] is True
    assert result["lag"] == 1
    assert result["mean_high_daily"] == pytest.approx(high_mean)
    assert result["mean_low_daily"] == pytest.approx(low_mean)
    assert result["difference_daily"] == pytest.approx(expected_difference)
    assert result["difference_annualized"] == pytest.approx(expected_difference * 252.0)
    assert result["se_difference"] == pytest.approx(expected_se)
    assert result["nw_t"] == pytest.approx(expected_difference / expected_se)
    assert result["p_value"] == pytest.approx(
        runner.stats_v2.normal_two_sided_p(expected_difference / expected_se)
    )
    assert "full_ordered_state" in result["method"]
    assert result["inference_scope"] == runner.INFERENCE_SCOPE


def test_newey_west_fails_closed_on_small_sample() -> None:
    dates = _sessions(8)
    states = ["high"] * 4 + ["low"] * 4
    labels = [0.01] * 4 + [-0.01] * 4
    result = runner.newey_west(
        _state_rows(dates, states),
        _label_rows(dates, labels),
        horizon=2,
        min_samples=10,
    )
    assert result["ok"] is False
    assert result["reason"] == "insufficient_sample"
    assert result["nw_t"] is None
    assert result["p_value"] is None
    assert result["difference_daily"] is None
    assert result["difference_annualized"] is None


def test_block_permutation_reproducible_and_preserves_blocks() -> None:
    dates = _sessions(100)
    states = ["high"] * 50 + ["low"] * 50
    daily: list[float | None] = []
    for index in range(100):
        block = index // 5
        daily.append(0.01 * (block + 1) if index < 50 else -0.01 * (block - 9))
    daily[4] = None
    daily[7] = None
    daily[52] = None
    labels: list[float | None] = [None if value is None else value * 2 for value in daily]
    first = runner.block_permutation(
        _state_rows(dates, states),
        _label_rows(dates, labels),
        horizon=2,
        block_size=5,
        n_permutations=200,
        seed=7,
        min_samples=20,
    )
    second = runner.block_permutation(
        _state_rows(dates, states),
        _label_rows(dates, labels),
        horizon=2,
        block_size=5,
        n_permutations=200,
        seed=7,
        min_samples=20,
    )
    assert first == second
    assert first["ok"] is True
    assert first["n_rows"] == 100
    assert first["block_count"] == 20
    assert first["block_sizes"] == [5] * 20
    assert first["n_obs_with_label"] == 97
    assert first["n_high"] == 48
    assert first["n_low"] == 49
    assert first["observed_difference_daily"] > 0
    assert 0.0 < first["p_value"] <= 1.0
    assert first["permutation_unit"] == "contiguous_state_blocks"


def test_boolean_inputs_and_derived_overflow_fail_closed() -> None:
    dates = _sessions(5)
    states = runner.rolling_t1_state(dates, [1.0, 2.0, True, 4.0, 5.0], window=3, min_samples=3)
    assert states[3]["state"] is None
    assert states[3]["reason"] == "previous_value_unknown"
    labels = runner.forward_sum_labels(dates, [0.0, 0.1, False, 0.2, 0.3], horizon=2)
    assert labels[0]["label"] is None
    assert labels[0]["reason"] == "missing_future_value"
    overflow = runner.forward_sum_labels(dates, [0.0, 1.7e308, 1.7e308, 0.0, 0.0], horizon=2)
    assert overflow[0]["label"] is None
    assert overflow[0]["reason"] == "non_finite_derived_label"
    assert overflow[0]["label_end"] == dates[2]
    conditional = runner.conditional_summary(
        _state_rows(dates, ["high", "low"] * 2 + ["high"]),
        _label_rows(dates, [1.7e308, 0.0, 1.7e308, 0.0, 0.0]),
        horizon=1,
        min_samples=2,
    )
    assert conditional["ok"] is False
    assert conditional["raw_difference"] is None
    regression = runner.adjusted_hac_regression(
        [True] * 64,
        [0.0, 1.0] * 32,
        horizon=2,
        min_samples=10,
    )
    assert regression["ok"] is False
    assert regression["coef"] is None
    for bad_control in ({"const": [1.0] * 64}, {"high": [1.0] * 64}):
        with pytest.raises(ValueError, match="unique"):
            runner.adjusted_hac_regression(
                [1.0] * 64,
                [0.0, 1.0] * 32,
                bad_control,
                horizon=2,
                min_samples=10,
            )


def test_permutation_refuses_to_count_invalid_draws_as_support() -> None:
    dates = _sessions(15)
    result = runner.block_permutation(
        _state_rows(dates, ["high"] * 5 + [None] * 5 + ["low"] * 5),
        _label_rows(dates, [0.1] * 5 + [None] * 5 + [0.01] * 5),
        horizon=1,
        block_size=5,
        n_permutations=20,
        min_samples=2,
    )
    assert result["ok"] is False
    assert result["reason"] == "invalid_permutations_fail_closed"
    assert result["p_value"] is None


def test_block_permutation_fails_closed_without_enough_blocks_or_samples() -> None:
    dates = _sessions(5)
    one_block = runner.block_permutation(
        _state_rows(dates, ["high", "high", "low", "low", "low"]),
        _label_rows(dates, [0.1, 0.2, 0.01, 0.02, 0.01]),
        horizon=2,
        block_size=5,
        n_permutations=10,
        min_samples=2,
    )
    assert one_block["ok"] is False
    assert one_block["reason"] == "insufficient_blocks"
    assert one_block["p_value"] is None

    dates = _sessions(20)
    small = runner.block_permutation(
        _state_rows(dates, ["high"] * 10 + ["low"] * 10),
        _label_rows(dates, [0.1] * 10 + [0.01] * 10),
        horizon=2,
        block_size=5,
        n_permutations=10,
        min_samples=11,
    )
    assert small["ok"] is False
    assert small["reason"] == "insufficient_sample"
    assert small["p_value"] is None
    assert small["observed_difference_daily"] is None


def test_adjusted_hac_regression_recovers_known_coefficients() -> None:
    rng = np.random.default_rng(20261211)
    n_obs = 240
    high = np.asarray([1.0 if (index // 10) % 2 == 0 else 0.0 for index in range(n_obs)])
    control = rng.normal(size=n_obs)
    y = 1.0 + 2.0 * high + 0.5 * control + rng.normal(0.0, 0.1, size=n_obs)
    result = runner.adjusted_hac_regression(
        y,
        high,
        {"control_lag1": control},
        horizon=20,
    )
    assert result["ok"] is True
    assert result["coefficients"] == ["const", "high", "control_lag1"]
    assert result["lag"] == 19
    assert result["coef"]["const"] == pytest.approx(1.0, abs=0.05)
    assert result["coef"]["high"] == pytest.approx(2.0, abs=0.05)
    assert result["coef"]["control_lag1"] == pytest.approx(0.5, abs=0.05)
    assert all(math.isfinite(result["t"][name]) for name in result["coefficients"])
    assert all(0.0 <= result["p"][name] <= 1.0 for name in result["coefficients"])
    assert result["r2"] > 0.9
    assert result["inference_scope"] == runner.INFERENCE_SCOPE


def test_adjusted_hac_regression_null_inputs_fail_closed() -> None:
    y: list[float | None] = [1.0, 2.0, None, 4.0] + [1.0] * 60
    high = [0.0, 1.0, 0.0, 1.0] * 16
    result = runner.adjusted_hac_regression(y, high, horizon=2, min_samples=10)
    assert result["ok"] is False
    assert result["reason"] == "null_or_non_finite_input"
    assert result["coef"] is None
    assert result["se"] is None
    assert result["t"] is None
    assert result["p"] is None
    assert result["r2"] is None

    y_ok = [1.0] * 64
    high_nan = [0.0, 1.0, 0.0, math.nan] * 16
    nan_result = runner.adjusted_hac_regression(y_ok, high_nan, horizon=2, min_samples=10)
    assert nan_result["ok"] is False
    assert nan_result["reason"] == "null_or_non_finite_input"
    assert nan_result["coef"] is None


def test_adjusted_hac_regression_rejects_bad_states_lengths_and_small_samples() -> None:
    y = [1.0] * 64
    bad_state = runner.adjusted_hac_regression(y, [2.0] * 64, horizon=2, min_samples=10)
    assert bad_state["ok"] is False
    assert bad_state["reason"] == "high_state_must_be_binary"
    assert bad_state["coef"] is None

    bad_length = runner.adjusted_hac_regression(y, [0.0] * 63, horizon=2, min_samples=10)
    assert bad_length["ok"] is False
    assert bad_length["reason"] == "length_mismatch"
    assert bad_length["t"] is None

    too_small = runner.adjusted_hac_regression(y[:30], [0.0, 1.0] * 15, horizon=60, min_samples=10)
    assert too_small["ok"] is False
    assert too_small["reason"] == "insufficient_sample"
    assert too_small["coef"] is None
    assert too_small["p"] is None


def test_contract_defaults_are_explicit() -> None:
    rolling = inspect.signature(runner.rolling_t1_state).parameters
    assert rolling["window"].default == 252
    assert rolling["min_samples"].default == 252
    permutation = inspect.signature(runner.block_permutation).parameters
    assert permutation["block_size"].default == 5
    assert permutation["n_permutations"].default == 1000
    assert permutation["seed"].default == runner.DEFAULT_PERMUTATION_SEED


def test_module_marks_every_result_as_descriptive_only() -> None:
    assert runner.DIAGNOSTIC_ONLY is True
    assert runner.PORTFOLIO_CLAIM is False
    dates = _sessions(10)
    summary = runner.conditional_summary(
        _state_rows(dates, ["high", "low"] * 5),
        _label_rows(dates, [0.1, 0.01] * 5),
        horizon=2,
        min_samples=2,
    )
    assert summary["inference_scope"] == "diagnostic_descriptive_only_no_portfolio_claim"
    assert "portfolio" in runner.INFERENCE_SCOPE.lower()
    assert runner.__doc__ is not None
    assert "no backtest" in runner.__doc__.lower()
    assert "no portfolio" in runner.__doc__.lower() or "not ... portfolio" in runner.__doc__.lower()
