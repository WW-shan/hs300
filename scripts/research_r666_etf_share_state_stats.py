#!/usr/bin/env python3
"""R666 pure ETF-share state statistics.

This module contains only pure, in-memory functions. It performs no file IO,
no network access, no data loading, and no backtest. It reuses the frozen R665
state, label and uncertainty helpers and adds only the monthly-carry
persistence disclosure and duplicate-date validation required by R666. No
result is a portfolio return or a tradable signal. No portfolio claim is made
here.
"""

from __future__ import annotations

import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import research_r665_credit_state_stats as _r665  # noqa: E402

RESEARCH_ID = "R666"
RESEARCH_CONTRACT_HELPER_FOR = (
    "data/factor_research/research/r666_etf_share_state_screen_preregistration.json"
)
ROLLING_WINDOW = 252
DIRECTION = "high"
STATE_WINDOW_IS_DAILY_OBSERVATIONS = True
MONTHLY_CARRY_IS_INDEPENDENT_SAMPLE = False
INFERENCE_SCOPE = _r665.INFERENCE_SCOPE
DIAGNOSTIC_ONLY = _r665.DIAGNOSTIC_ONLY
PORTFOLIO_CLAIM = _r665.PORTFOLIO_CLAIM
DEFAULT_PERMUTATION_SEED = _r665.DEFAULT_PERMUTATION_SEED
MONTHLY_CARRY_SCOPE = (
    "daily backward-carried rows are not independent monthly observations"
)

rolling_t1_state = _r665.rolling_t1_state
forward_sum_labels = _r665.forward_sum_labels
conditional_summary = _r665.conditional_summary
newey_west = _r665.newey_west
block_permutation = _r665.block_permutation
adjusted_hac_regression = _r665.adjusted_hac_regression

__all__ = [
    "DEFAULT_PERMUTATION_SEED",
    "DIAGNOSTIC_ONLY",
    "DIRECTION",
    "INFERENCE_SCOPE",
    "MONTHLY_CARRY_IS_INDEPENDENT_SAMPLE",
    "MONTHLY_CARRY_SCOPE",
    "PORTFOLIO_CLAIM",
    "RESEARCH_CONTRACT_HELPER_FOR",
    "RESEARCH_ID",
    "ROLLING_WINDOW",
    "STATE_WINDOW_IS_DAILY_OBSERVATIONS",
    "adjusted_hac_regression",
    "block_permutation",
    "collapse_market_factor_rows",
    "conditional_summary",
    "forward_sum_labels",
    "newey_west",
    "persistence_and_staleness",
    "rolling_t1_state",
]


def _validated_dates(dates: Sequence[Any], *, name: str) -> list[Any]:
    return _r665._validated_dates(dates, name=name)


def _finite_or_none(value: Any, *, name: str) -> float | None:
    try:
        number = _r665._finite_or_none(value)
    except (OverflowError, TypeError) as exc:
        raise ValueError(f"{name} must be finite or null") from exc
    if value is not None and number is None:
        raise ValueError(f"{name} must be finite or null")
    return number


def _state_value(row: Mapping[str, Any]) -> str | None:
    state = row.get("state")
    if state not in (None, "high", "low"):
        raise ValueError("state must be high, low, or null")
    return state


def _run_record(
    dates: list[Any], start_index: int, end_index: int, value: float
) -> dict[str, Any]:
    return {
        "start_index": start_index,
        "end_index": end_index,
        "start_date": dates[start_index],
        "end_date": dates[end_index],
        "trading_days": end_index - start_index + 1,
        "value": value,
    }


def persistence_and_staleness(
    dates: Sequence[Any],
    values: Sequence[Any],
    state_rows: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Describe carried-value persistence without treating repeats as new samples.

    ``values`` are the daily backward-as-of rows produced from monthly snapshots.
    Contiguous equal non-null values form a run; nulls break a run but never
    fabricate a value. Staleness is reported in trading rows after the final
    non-null observation, and the last value change remains separately visible.
    State switches count only direct high-to-low or low-to-high transitions.
    """
    sessions = _validated_dates(dates, name="value")
    raw_values = list(values)
    if len(sessions) != len(raw_values):
        raise ValueError("dates and values must have equal length")
    states = list(state_rows)
    if len(sessions) != len(states):
        raise ValueError("dates, values, and state rows must have equal length")
    for index, row in enumerate(states):
        if "date" not in row or row["date"] != sessions[index]:
            raise ValueError("state dates must align with value dates")

    normalized: list[float | None] = [
        _finite_or_none(value, name=f"values[{index}]")
        for index, value in enumerate(raw_values)
    ]
    state_values = [_state_value(row) for row in states]

    runs: list[dict[str, Any]] = []
    run_start: int | None = None
    run_value: float | None = None
    last_observed_index: int | None = None
    last_observed_value: float | None = None
    last_value_change_index: int | None = None
    previous_value: float | None = None
    has_previous_value = False

    for index, value in enumerate(normalized):
        if value is None:
            if run_start is not None and run_value is not None:
                runs.append(_run_record(sessions, run_start, index - 1, run_value))
            run_start = None
            run_value = None
            continue
        last_observed_index = index
        last_observed_value = value
        if not has_previous_value or value != previous_value:
            last_value_change_index = index
        previous_value = value
        has_previous_value = True
        if run_start is None:
            run_start = index
            run_value = value
        elif value != run_value:
            if run_value is not None:
                runs.append(_run_record(sessions, run_start, index - 1, run_value))
            run_start = index
            run_value = value
    if run_start is not None and run_value is not None:
        runs.append(_run_record(sessions, run_start, len(sessions) - 1, run_value))

    maximum_run = (
        max(runs, key=lambda row: (row["trading_days"], -row["start_index"]))
        if runs
        else None
    )
    non_null_observations = sum(value is not None for value in normalized)
    state_switch_count = sum(
        1
        for index in range(1, len(state_values))
        if state_values[index - 1] in ("high", "low")
        and state_values[index] in ("high", "low")
        and state_values[index - 1] != state_values[index]
    )
    finite_values = {value for value in normalized if value is not None}
    return {
        "trading_days": len(sessions),
        "non_null_observations": non_null_observations,
        "missing_observations": len(sessions) - non_null_observations,
        "distinct_value_count": len(finite_values),
        "value_runs": runs,
        "max_unchanged_value_run": maximum_run,
        "state_switch_count": state_switch_count,
        "state_unknown_observations": sum(state is None for state in state_values),
        "last_observed_date": (
            None if last_observed_index is None else sessions[last_observed_index]
        ),
        "last_observed_value": last_observed_value,
        "staleness_trading_days": (
            None
            if last_observed_index is None
            else len(sessions) - 1 - last_observed_index
        ),
        "last_value_change_date": (
            None
            if last_value_change_index is None
            else sessions[last_value_change_index]
        ),
        "last_value_change_age_trading_days": (
            None
            if last_value_change_index is None
            else len(sessions) - 1 - last_value_change_index
        ),
        "monthly_carry_is_independent_sample": False,
        "monthly_carry_scope": MONTHLY_CARRY_SCOPE,
    }


def collapse_market_factor_rows(
    rows: Sequence[Mapping[str, Any]],
    field: str,
    *,
    dates: Sequence[Any] | None = None,
) -> list[dict[str, Any]]:
    """Collapse replicated market rows while failing on same-day conflicts.

    Market-level extension fields are copied onto every instrument row. Multiple
    rows per date are valid only when every non-null value is identical. Taking
    the first non-null value would silently hide a source-consistency failure.
    """
    if not isinstance(field, str) or not field:
        raise ValueError("market factor field must be non-empty")
    grouped: dict[Any, list[float | None]] = {}
    for index, row in enumerate(rows):
        if "date" not in row:
            raise ValueError(f"row[{index}] missing date")
        if field not in row:
            raise ValueError(f"row[{index}] missing {field}")
        grouped.setdefault(row["date"], []).append(
            _finite_or_none(row[field], name=f"{field}[{row['date']}]")
        )

    if dates is None:
        ordered_dates = sorted(grouped)
    else:
        ordered_dates = _validated_dates(dates, name="market factor")
        unexpected = set(grouped) - set(ordered_dates)
        if unexpected:
            raise ValueError(
                f"market factor rows contain dates outside grid: {unexpected}"
            )

    result: list[dict[str, Any]] = []
    for session in ordered_dates:
        values = grouped.get(session, [])
        finite = [value for value in values if value is not None]
        if len({value for value in finite}) > 1:
            raise ValueError(f"conflicting market factor values on {session}: {finite}")
        value = finite[0] if finite else None
        result.append({"date": session, field: value})
    return result
