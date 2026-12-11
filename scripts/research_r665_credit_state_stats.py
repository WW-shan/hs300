#!/usr/bin/env python3
"""R665 pure descriptive statistics for a credit-state diagnostic.

This module contains only pure, in-memory functions. It performs no file IO,
no network access, no data loading, and no backtest. Every numeric result is a
descriptive diagnostic with no portfolio claim: nothing here is a portfolio
return, a tradable signal, an order instruction, or evidence of production
readiness.

Statistical conventions
-----------------------
- ``rolling_t1_state`` uses only the previous trading session's raw value and
  the trailing ``window`` observations ending at t-1 (inclusive). The rolling
  median is therefore known before session t's return is realised.
- ``forward_sum_labels`` sums daily excess returns from t+1 through t+h. It
  never includes t's return. A label is unknown unless all h future values are
  finite.
- Overlapping h-session labels have at most h-1 order moving-average
  dependence. Newey-West HAC with Bartlett lag ``h-1`` is reported as a
  descriptive uncertainty measure, not as a formal test of a trading edge.
- Block permutation keeps contiguous horizon-sized state blocks intact. Missing
  labels are excluded from the statistic, but every original row stays in its
  original block so that serial dependence is not destroyed by independent
  row shuffling.
"""

from __future__ import annotations

import math
import random
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.backtest import stats_v2  # noqa: E402

DIAGNOSTIC_ONLY = True
PORTFOLIO_CLAIM = False
INFERENCE_SCOPE = "diagnostic_descriptive_only_no_portfolio_claim"
DEFAULT_PERMUTATION_SEED = 20261211
RESEARCH_CONTRACT_HELPER_FOR = (
    "data/factor_research/research/r665_credit_state_screen_preregistration.json"
)


def _positive_int(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, np.integer)):
        raise ValueError(f"{name} must be a positive integer")
    integer = int(value)
    if integer < 1:
        raise ValueError(f"{name} must be a positive integer")
    return integer


def _finite_or_none(value: Any) -> float | None:
    if value is None or isinstance(value, (bool, np.bool_)):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _strict_float_array(values: Sequence[Any]) -> tuple[np.ndarray | None, bool]:
    numbers: list[float] = []
    for value in values:
        number = _finite_or_none(value)
        if number is None:
            return None, False
        numbers.append(number)
    return np.asarray(numbers, dtype=float), True


def _validated_dates(dates: Sequence[Any], *, name: str) -> list[Any]:
    ordered = list(dates)
    for index in range(1, len(ordered)):
        try:
            duplicate = ordered[index] == ordered[index - 1]
            descending = ordered[index] < ordered[index - 1]
        except TypeError as exc:
            raise ValueError(f"{name} dates must be mutually comparable") from exc
        if duplicate:
            raise ValueError(f"{name} dates must be unique")
        if descending:
            raise ValueError(f"{name} dates must be ascending")
    return ordered


def _validated_rows(
    rows: Sequence[Mapping[str, Any]], *, name: str
) -> list[Mapping[str, Any]]:
    dates: list[Any] = []
    for row in rows:
        if "date" not in row:
            raise ValueError(f"{name} rows require a date")
        dates.append(row["date"])
    _validated_dates(dates, name=name)
    return list(rows)


def _state_from_row(row: Mapping[str, Any]) -> str | None:
    state = row.get("state")
    if state in ("high", "low"):
        return str(state)
    high = _finite_or_none(row.get("high"))
    if high == 1.0:
        return "high"
    if high == 0.0:
        return "low"
    return None


def _aligned_pairs(
    state_rows: Sequence[Mapping[str, Any]],
    label_rows: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    states = _validated_rows(state_rows, name="state_rows")
    labels = _validated_rows(label_rows, name="label_rows")
    label_by_date: dict[Any, Mapping[str, Any]] = {}
    for row in labels:
        date = row["date"]
        if date in label_by_date:
            raise ValueError("label_rows dates must be unique")
        label_by_date[date] = row
    pairs: list[dict[str, Any]] = []
    for row in states:
        date = row["date"]
        label_row = label_by_date.get(date)
        label = None if label_row is None else _finite_or_none(label_row.get("label"))
        pairs.append(
            {
                "date": date,
                "state": _state_from_row(row),
                "label": label,
                "state_row": row,
                "label_row": label_row,
            }
        )
    return pairs


def rolling_t1_state(
    dates: Sequence[Any],
    values: Sequence[Any],
    window: int = 252,
    min_samples: int = 252,
) -> list[dict[str, Any]]:
    """Classify each session from the previous session's raw value.

    At session t the state is ``"high"`` when ``values[t-1]`` is greater than
    the median of ``values[t-window:t]`` (the trailing window includes t-1),
    ``"low"`` when it is lower, and unknown when the prior value or median is
    unavailable. The current session's value is never used, so adding future
    rows cannot change an earlier state.

    A median requires at least ``min_samples`` finite observations in the
    trailing window. Nulls are preserved as unknown rather than imputed.
    """
    window = _positive_int(window, "window")
    min_samples = _positive_int(min_samples, "min_samples")
    if min_samples > window:
        raise ValueError("min_samples must not exceed window")
    sessions = _validated_dates(dates, name="values")
    raw_values = list(values)
    if len(sessions) != len(raw_values):
        raise ValueError("dates and values must have equal length")

    rows: list[dict[str, Any]] = []
    for index, session in enumerate(sessions):
        row: dict[str, Any] = {
            "date": session,
            "prev_value": None,
            "median": None,
            "state": None,
            "high": None,
            "window_n": 0,
            "reason": None,
        }
        if index == 0:
            row["reason"] = "no_previous_session"
            rows.append(row)
            continue
        previous = _finite_or_none(raw_values[index - 1])
        if previous is None:
            row["reason"] = "previous_value_unknown"
            rows.append(row)
            continue
        start = max(0, index - window)
        window_values = raw_values[start:index]
        finite_values: list[float] = []
        for value in window_values:
            number = _finite_or_none(value)
            if number is not None:
                finite_values.append(number)
        row["window_n"] = len(finite_values)
        if len(finite_values) < min_samples:
            row["reason"] = "insufficient_window_samples"
            rows.append(row)
            continue
        median = float(np.median(np.asarray(finite_values, dtype=float)))
        row["prev_value"] = previous
        row["median"] = median
        if previous > median:
            row["state"] = "high"
            row["high"] = 1.0
        elif previous < median:
            row["state"] = "low"
            row["high"] = 0.0
        else:
            row["reason"] = "tie_at_median"
        rows.append(row)
    return rows


def forward_sum_labels(
    dates: Sequence[Any],
    daily_excess: Sequence[Any],
    horizon: int,
) -> list[dict[str, Any]]:
    """Sum the next ``horizon`` daily excess returns without including t.

    Row t receives ``sum(daily_excess[t+1:t+horizon+1])``. If the panel ends
    before t+h, or any of the h future values is null or non-finite, the label
    is unknown. ``label_end`` records the last session entering a known label.
    """
    horizon = _positive_int(horizon, "horizon")
    sessions = _validated_dates(dates, name="daily_excess")
    values = list(daily_excess)
    if len(sessions) != len(values):
        raise ValueError("dates and daily_excess must have equal length")

    rows: list[dict[str, Any]] = []
    for index, session in enumerate(sessions):
        row: dict[str, Any] = {
            "date": session,
            "label": None,
            "label_end": None,
            "n_finite": 0,
            "reason": None,
        }
        end_index = index + horizon
        if end_index >= len(sessions):
            row["reason"] = "insufficient_future_sessions"
            rows.append(row)
            continue
        row["label_end"] = sessions[end_index]
        future_values = values[index + 1 : end_index + 1]
        finite_values: list[float] = []
        missing = False
        for value in future_values:
            number = _finite_or_none(value)
            if number is None:
                missing = True
                break
            finite_values.append(number)
        row["n_finite"] = len(finite_values)
        if missing or len(finite_values) != horizon:
            row["reason"] = "missing_future_value"
            rows.append(row)
            continue
        label = float(sum(finite_values))
        if not math.isfinite(label):
            row["reason"] = "non_finite_derived_label"
            rows.append(row)
            continue
        row["label"] = label
        rows.append(row)
    return rows


def _labels_by_state(
    state_rows: Sequence[Mapping[str, Any]],
    label_rows: Sequence[Mapping[str, Any]],
    horizon: int,
    *,
    daily_average: bool,
) -> tuple[list[float], list[float], int]:
    pairs = _aligned_pairs(state_rows, label_rows)
    high: list[float] = []
    low: list[float] = []
    n_with_label = 0
    for pair in pairs:
        label = pair["label"]
        if label is None:
            continue
        n_with_label += 1
        value = label / horizon if daily_average else label
        if not math.isfinite(value):
            continue
        state = pair["state"]
        if state == "high":
            high.append(value)
        elif state == "low":
            low.append(value)
    return high, low, n_with_label


def conditional_summary(
    state_rows: Sequence[Mapping[str, Any]],
    label_rows: Sequence[Mapping[str, Any]],
    horizon: int,
    *,
    min_samples: int = 20,
) -> dict[str, Any]:
    """Compare high-versus-low forward label sums.

    ``raw_difference`` is the difference in mean cumulative h-session labels.
    ``annualized_difference`` is the arithmetic annualisation of the mean
    daily label difference: ``raw_difference * 252 / horizon``. It is not a
    compounded return and must not be interpreted as portfolio performance.
    """
    horizon = _positive_int(horizon, "horizon")
    min_samples = _positive_int(min_samples, "min_samples")
    high, low, n_with_label = _labels_by_state(
        state_rows, label_rows, horizon, daily_average=False
    )
    result: dict[str, Any] = {
        "ok": False,
        "reason": None,
        "n_high": len(high),
        "n_low": len(low),
        "n_obs_with_label": n_with_label,
        "horizon": horizon,
        "min_samples": min_samples,
        "mean_high_label": None,
        "mean_low_label": None,
        "raw_difference": None,
        "mean_daily_difference": None,
        "annualized_difference": None,
        "inference_scope": INFERENCE_SCOPE,
    }
    if len(high) < min_samples or len(low) < min_samples:
        result["reason"] = "insufficient_sample"
        return result
    mean_high = float(np.mean(high))
    mean_low = float(np.mean(low))
    raw_difference = mean_high - mean_low
    mean_daily_difference = raw_difference / horizon
    if not all(
        math.isfinite(value)
        for value in (
            mean_high,
            mean_low,
            raw_difference,
            mean_daily_difference,
            mean_daily_difference * 252.0,
        )
    ):
        result["reason"] = "non_finite_derived_statistic"
        return result
    result.update(
        {
            "ok": True,
            "mean_high_label": mean_high,
            "mean_low_label": mean_low,
            "raw_difference": raw_difference,
            "mean_daily_difference": mean_daily_difference,
            "annualized_difference": mean_daily_difference * 252.0,
        }
    )
    return result


def newey_west(
    state_rows: Sequence[Mapping[str, Any]],
    label_rows: Sequence[Mapping[str, Any]],
    horizon: int,
    *,
    min_samples: int = 30,
) -> dict[str, Any]:
    """HAC comparison from an OLS on the complete ordered state series.

    The OLS coefficient on ``high`` equals the high-minus-low mean of daily
    future excess. Unlike separate group means, HAC retains autocovariance
    across state transitions. Unknown states and labels are omitted from the
    single regression; no separate time regrouping is used.
    """
    horizon = _positive_int(horizon, "horizon")
    min_samples = _positive_int(min_samples, "min_samples")
    pairs = _aligned_pairs(state_rows, label_rows)
    ordered = [
        (pair["label"] / horizon, 1.0 if pair["state"] == "high" else 0.0)
        for pair in pairs
        if pair["label"] is not None and pair["state"] in {"high", "low"}
    ]
    high, low, n_with_label = _labels_by_state(
        state_rows, label_rows, horizon, daily_average=True
    )
    lag = horizon - 1
    result: dict[str, Any] = {
        "ok": False,
        "reason": None,
        "n_high": len(high),
        "n_low": len(low),
        "n_obs_with_label": n_with_label,
        "horizon": horizon,
        "lag": lag,
        "min_samples": min_samples,
        "mean_high_daily": None,
        "mean_low_daily": None,
        "mean_high_label": None,
        "mean_low_label": None,
        "difference_daily": None,
        "difference_annualized": None,
        "se_difference": None,
        "nw_t": None,
        "p_value": None,
        "one_sided_positive_p": None,
        "method": "ols_full_ordered_state_newey_west_bartlett_descriptive",
        "inference_scope": INFERENCE_SCOPE,
    }
    if len(high) < min_samples or len(low) < min_samples or len(ordered) <= lag + 3:
        result["reason"] = "insufficient_sample"
        return result
    regression = adjusted_hac_regression(
        [value for value, _ in ordered],
        [state for _, state in ordered],
        horizon=horizon,
        min_samples=lag + 4,
    )
    if not regression["ok"]:
        result["reason"] = f"hac_regression_{regression['reason']}"
        return result
    difference = regression["coef"]["high"]
    se_difference = regression["se"]["high"]
    high_mean = float(np.mean(high))
    low_mean = float(np.mean(low))
    nw_t = regression["t"]["high"]
    if se_difference <= 0.0 or nw_t is None or not math.isfinite(se_difference):
        result["reason"] = "degenerate_difference_variance"
        return result
    derived = [difference * 252.0, high_mean * horizon, low_mean * horizon]
    if not all(math.isfinite(value) for value in derived):
        result["reason"] = "non_finite_derived_statistic"
        return result
    result.update(
        {
            "ok": True,
            "mean_high_daily": high_mean,
            "mean_low_daily": low_mean,
            "mean_high_label": high_mean * horizon,
            "mean_low_label": low_mean * horizon,
            "difference_daily": difference,
            "difference_annualized": difference * 252.0,
            "se_difference": se_difference,
            "nw_t": nw_t,
            "p_value": stats_v2.normal_two_sided_p(nw_t),
            "one_sided_positive_p": 0.5 * math.erfc(nw_t / math.sqrt(2.0)),
        }
    )
    return result


def _contiguous_blocks(length: int, block_size: int) -> list[tuple[int, int]]:
    return [
        (start, min(start + block_size, length))
        for start in range(0, length, block_size)
    ]


def _mean_state_difference(
    states: Sequence[str | None],
    daily_labels: Sequence[float | None],
    min_samples: int,
) -> float | None:
    high: list[float] = []
    low: list[float] = []
    for state, label in zip(states, daily_labels, strict=True):
        if label is None:
            continue
        if state == "high":
            high.append(label)
        elif state == "low":
            low.append(label)
    if len(high) < min_samples or len(low) < min_samples:
        return None
    difference = float(np.mean(high) - np.mean(low))
    return difference if math.isfinite(difference) else None


def block_permutation(
    state_rows: Sequence[Mapping[str, Any]],
    label_rows: Sequence[Mapping[str, Any]],
    horizon: int,
    *,
    block_size: int = 5,
    n_permutations: int = 1000,
    seed: int = DEFAULT_PERMUTATION_SEED,
    min_samples: int = 20,
) -> dict[str, Any]:
    """Deterministic contiguous-block permutation test for state labels.

    State blocks are contiguous groups of ``block_size`` consecutive original
    trading rows. The whole state block is permuted across fixed label
    positions, preserving both state-block and label serial structure.
    Missing labels are excluded from each statistic but are not removed from
    the underlying row grid, so block boundaries never shift.
    """
    horizon = _positive_int(horizon, "horizon")
    block_size = _positive_int(block_size, "block_size")
    n_permutations = _positive_int(n_permutations, "n_permutations")
    min_samples = _positive_int(min_samples, "min_samples")
    if isinstance(seed, bool) or not isinstance(seed, (int, np.integer)):
        raise ValueError("seed must be an integer")

    pairs = _aligned_pairs(state_rows, label_rows)
    n_rows = len(pairs)
    states = [pair["state"] for pair in pairs]
    daily_labels: list[float | None] = []
    for pair in pairs:
        value = None if pair["label"] is None else pair["label"] / horizon
        daily_labels.append(
            value if value is not None and math.isfinite(value) else None
        )
    blocks = _contiguous_blocks(n_rows, block_size)
    result: dict[str, Any] = {
        "ok": False,
        "reason": None,
        "n_rows": n_rows,
        "n_obs_with_label": sum(label is not None for label in daily_labels),
        "n_high": sum(
            1
            for state, label in zip(states, daily_labels, strict=True)
            if state == "high" and label is not None
        ),
        "n_low": sum(
            1
            for state, label in zip(states, daily_labels, strict=True)
            if state == "low" and label is not None
        ),
        "horizon": horizon,
        "block_size": block_size,
        "block_count": len(blocks),
        "block_sizes": [end - start for start, end in blocks],
        "n_permutations": n_permutations,
        "n_valid_permutations": 0,
        "seed": int(seed),
        "observed_difference_daily": None,
        "observed_difference_annualized": None,
        "p_value": None,
        "p_value_valid": None,
        "one_sided_positive_p": None,
        "permutation_unit": "contiguous_state_blocks",
        "inference_scope": INFERENCE_SCOPE,
    }
    observed = _mean_state_difference(states, daily_labels, min_samples)
    if observed is None:
        result["reason"] = "insufficient_sample"
        return result
    if len(blocks) < 2:
        result["reason"] = "insufficient_blocks"
        return result
    result["observed_difference_daily"] = observed
    if not math.isfinite(observed * 252.0):
        result["reason"] = "non_finite_derived_statistic"
        result["observed_difference_daily"] = None
        return result
    result["observed_difference_annualized"] = observed * 252.0

    generator = random.Random(int(seed))
    exceed_two_sided = 0
    exceed_one_sided = 0
    valid = 0
    for _ in range(n_permutations):
        order = list(range(len(blocks)))
        generator.shuffle(order)
        permuted_states: list[str | None] = []
        for source in order:
            start, end = blocks[source]
            permuted_states.extend(states[start:end])
        statistic = _mean_state_difference(permuted_states, daily_labels, min_samples)
        if statistic is None:
            continue
        valid += 1
        if abs(statistic) >= abs(observed) - 1e-15:
            exceed_two_sided += 1
        if statistic >= observed - 1e-15:
            exceed_one_sided += 1
    if valid == 0:
        result["reason"] = "no_valid_permutations"
        return result
    if valid != n_permutations:
        result["reason"] = "invalid_permutations_fail_closed"
        result["observed_difference_daily"] = None
        result["observed_difference_annualized"] = None
        return result
    result.update(
        {
            "ok": True,
            "n_valid_permutations": valid,
            "p_value": (1.0 + exceed_two_sided) / (1.0 + n_permutations),
            "p_value_valid": (1.0 + exceed_two_sided) / (1.0 + valid),
            "one_sided_positive_p": (1.0 + exceed_one_sided) / (1.0 + n_permutations),
        }
    )
    return result


def adjusted_hac_regression(
    forward_label: Sequence[Any],
    high_state: Sequence[Any],
    controls: Mapping[str, Sequence[Any]] | None = None,
    *,
    horizon: int,
    min_samples: int = 60,
) -> dict[str, Any]:
    """OLS of average daily forward excess on high state and lagged controls.

    ``forward_label`` must already be the average daily future excess
    (cumulative label divided by horizon or supplied equivalently).
    ``high_state`` is a 0/1 indicator. ``controls`` maps names to already
    lagged control-state series; this function does not shift inputs silently,
    so callers must supply t-1 aligned controls explicitly.

    Standard errors use Newey-West HAC with Bartlett lag ``h-1``. Null,
    non-finite, non-binary, length-mismatched or rank-deficient inputs fail
    closed with ``ok=False`` and no fabricated numeric coefficients. P-values
    use a two-sided standard-normal reference because scipy is not available;
    all output remains descriptive and carries no portfolio claim.
    """
    horizon = _positive_int(horizon, "horizon")
    min_samples = _positive_int(min_samples, "min_samples")
    control_items = [] if controls is None else list(controls.items())
    control_names = [str(name) for name, _ in control_items]
    if len(set(control_names)) != len(control_names) or set(control_names).intersection(
        {"const", "high"}
    ):
        raise ValueError("control names must be unique and not const/high")
    label_values = list(forward_label)
    state_values = list(high_state)
    n_obs = len(label_values)

    result: dict[str, Any] = {
        "ok": False,
        "reason": None,
        "n_obs": n_obs,
        "horizon": horizon,
        "lag": horizon - 1,
        "min_samples": min_samples,
        "coefficients": None,
        "coef": None,
        "se": None,
        "t": None,
        "p": None,
        "r2": None,
        "method": "ols_newey_west_bartlett_lag_h_minus_1_descriptive",
        "inference_scope": INFERENCE_SCOPE,
    }
    if len(state_values) != n_obs:
        result["reason"] = "length_mismatch"
        return result
    y_array, y_ok = _strict_float_array(label_values)
    state_array, state_ok = _strict_float_array(state_values)
    if not y_ok or not state_ok:
        result["reason"] = "null_or_non_finite_input"
        return result
    assert y_array is not None and state_array is not None
    if not np.all((state_array == 0.0) | (state_array == 1.0)):
        result["reason"] = "high_state_must_be_binary"
        return result

    names = ["const", "high"]
    control_arrays: list[np.ndarray] = []
    for name, series in control_items:
        control_values = list(series)
        if len(control_values) != n_obs:
            result["reason"] = f"length_mismatch:{name}"
            return result
        control_array, control_ok = _strict_float_array(control_values)
        if not control_ok or control_array is None:
            result["reason"] = f"null_or_non_finite_input:{name}"
            return result
        names.append(str(name))
        control_arrays.append(control_array)

    n_params = len(names)
    lag = horizon - 1
    if n_obs < min_samples or n_obs <= lag + 2 or n_obs <= n_params:
        result["reason"] = "insufficient_sample"
        return result
    design = np.column_stack([np.ones(n_obs), state_array, *control_arrays])
    cross_product = design.T @ design
    if np.linalg.matrix_rank(cross_product) < n_params:
        result["reason"] = "rank_deficient"
        return result

    bread = np.linalg.pinv(cross_product)
    coefficients = bread @ (design.T @ y_array)
    if not np.all(np.isfinite(coefficients)):
        result["reason"] = "non_finite_coefficients"
        return result
    residuals = y_array - design @ coefficients
    weighted = design * residuals[:, None]
    meat = weighted.T @ weighted
    for lag_index in range(1, lag + 1):
        weight = 1.0 - lag_index / (lag + 1.0)
        left = design[lag_index:] * residuals[lag_index:, None]
        right = design[:-lag_index] * residuals[:-lag_index, None]
        meat += weight * (left.T @ right + right.T @ left)
    covariance = bread @ meat @ bread
    if not np.all(np.isfinite(covariance)):
        result["reason"] = "non_finite_hac_covariance"
        return result
    standard_errors = np.sqrt(np.clip(np.diag(covariance), 0.0, None))
    if not np.all(np.isfinite(standard_errors)):
        result["reason"] = "non_finite_standard_errors"
        return result

    coef_map: dict[str, float] = {}
    se_map: dict[str, float] = {}
    t_map: dict[str, float | None] = {}
    p_map: dict[str, float | None] = {}
    for index, name in enumerate(names):
        coefficient = float(coefficients[index])
        standard_error = float(standard_errors[index])
        coef_map[name] = coefficient
        se_map[name] = standard_error
        if standard_error > 0.0 and math.isfinite(standard_error):
            t_stat = coefficient / standard_error
            t_map[name] = t_stat
            p_map[name] = stats_v2.normal_two_sided_p(t_stat)
        else:
            t_map[name] = None
            p_map[name] = None

    residual_sum = float(np.sum(residuals * residuals))
    total_sum = float(np.sum((y_array - float(np.mean(y_array))) ** 2))
    r2 = None if total_sum <= 0.0 else 1.0 - residual_sum / total_sum
    if not math.isfinite(residual_sum) or not math.isfinite(total_sum):
        result["reason"] = "non_finite_goodness_of_fit"
        return result
    result.update(
        {
            "ok": True,
            "coefficients": names,
            "coef": coef_map,
            "se": se_map,
            "t": t_map,
            "p": p_map,
            "r2": r2,
        }
    )
    return result
