"""Versioned monthly sleeve NAV calculation used by corrected research reruns.

Historical R343/R344/R349 runners remain byte-frozen. New reruns should import
this helper instead of changing those archived runners in place.
"""

from collections.abc import Callable
from datetime import date

import polars as pl


def combine_three(
    curves: tuple[pl.DataFrame, pl.DataFrame, pl.DataFrame],
    round_trip_cost: float,
    c_weight_cap: float,
    target_builder: Callable[[list[date], list[list[float]], float], list[tuple[date, tuple[float, float, float]]]],
) -> tuple[pl.DataFrame, list[dict]]:
    """Combine three sleeves with monthly target weights and monthly turnover.

    Sleeve values drift during a month. The portfolio is valued from the
    month-start NAV and the weighted cumulative sleeve values. Turnover is
    charged only at month end, then that post-cost NAV starts the next month.
    """
    joined = (
        curves[0].rename({"value": "a"})
        .join(curves[1].rename({"value": "b"}), on="date", how="inner")
        .join(curves[2].rename({"value": "c"}), on="date", how="inner")
        .sort("date")
    )
    dates = joined["date"].to_list()
    values = {key: joined[key].to_list() for key in ("a", "b", "c")}
    returns = {
        key: [values[key][index] / values[key][index - 1] - 1.0 for index in range(1, len(dates))]
        for key in ("a", "b", "c")
    }
    padded = [[0.0, *returns[key]] for key in ("a", "b", "c")]
    targets = target_builder(dates, padded, c_weight_cap)
    target_map = {day: weights for day, weights in targets}
    target = target_map[dates[0]]
    sleeve_values = [1.0, 1.0, 1.0]
    portfolio = 1.0
    month_start_value = portfolio
    rows = [{"date": dates[0], "value": portfolio}]
    weight_records = [{"date": dates[0], "weight_a": target[0], "weight_b": target[1], "weight_c": target[2]}]
    for index in range(1, len(dates)):
        day = dates[index]
        daily = [returns[key][index - 1] for key in ("a", "b", "c")]
        sleeve_values = [sleeve_values[i] * (1.0 + daily[i]) for i in range(3)]
        portfolio = month_start_value * sum(target[i] * sleeve_values[i] for i in range(3))
        next_month = index + 1 == len(dates) or (dates[index + 1].year, dates[index + 1].month) != (day.year, day.month)
        if next_month:
            gross = sum(target[i] * sleeve_values[i] for i in range(3))
            actual = [target[i] * sleeve_values[i] / gross if gross > 0 else target[i] for i in range(3)]
            next_target = target_map[dates[index + 1]] if index + 1 < len(dates) else target
            turnover = 0.5 * sum(abs(next_target[i] - actual[i]) for i in range(3))
            portfolio *= 1.0 - turnover * round_trip_cost
            month_start_value = portfolio
            sleeve_values = [1.0, 1.0, 1.0]
            target = next_target
        rows.append({"date": day, "value": portfolio})
        if next_month and index + 1 < len(dates):
            weight_records.append({"date": dates[index + 1], "weight_a": target[0], "weight_b": target[1], "weight_c": target[2]})
    return pl.DataFrame(rows), weight_records
