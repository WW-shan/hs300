from __future__ import annotations

from datetime import date

import numpy as np
import polars as pl

from app.factor_research.neutralization import (
    add_cross_sectional_rank,
    industry_neutral_score,
    industry_size_neutral_score,
    size_neutral_score,
)


def _frame() -> pl.DataFrame:
    rng = np.random.default_rng(547)
    industries = ["A"] * 50 + ["B"] * 50
    size = np.concatenate([np.linspace(1.0, 2.0, 50), np.linspace(1.0, 2.0, 50)])
    return pl.DataFrame(
        {
            "date": [date(2024, 1, 2)] * 100,
            "symbol": [f"{index:06d}.SZ" for index in range(100)],
            "industry_l1": industries,
            "log_float_mv": size,
            "signal": 2.0 * size + rng.normal(0.0, 0.05, 100),
            "forward_return": 2.0 * size,
        }
    )


def test_size_neutral_removes_linear_market_cap_exposure() -> None:
    frame = add_cross_sectional_rank(_frame(), "signal", output_column="_signal_rank")

    neutral = size_neutral_score(
        frame,
        score_column="_signal_rank",
        size_column="log_float_mv",
        output_column="_signal_size_neutral",
        minimum_cross_section=30,
    )

    correlation = neutral.select(
        pl.corr("_signal_size_neutral", "forward_return")
    ).item()
    assert abs(correlation) < 0.05


def test_industry_neutral_removes_between_industry_level_but_keeps_within_industry_rank() -> None:
    frame = _frame().with_columns(
        pl.when(pl.col("industry_l1") == "B")
        .then(pl.col("signal") + 100.0)
        .otherwise(pl.col("signal"))
        .alias("signal")
    ).with_columns(
        pl.when(pl.col("industry_l1") == "B")
        .then(pl.col("forward_return") + 100.0)
        .otherwise(pl.col("forward_return"))
        .alias("forward_return")
    )
    ranked = add_cross_sectional_rank(frame, "signal", output_column="_signal_rank")

    neutral = industry_neutral_score(
        ranked,
        score_column="_signal_rank",
        industry_column="industry_l1",
        output_column="_signal_industry_neutral",
    )

    by_industry = neutral.group_by("industry_l1").agg(
        pl.col("_signal_industry_neutral").mean().alias("mean")
    )
    assert by_industry["mean"].abs().max() < 1e-12


def test_industry_size_neutral_removes_both_exposures() -> None:
    frame = add_cross_sectional_rank(_frame(), "signal", output_column="_signal_rank")

    neutral = industry_size_neutral_score(
        frame,
        score_column="_signal_rank",
        industry_column="industry_l1",
        size_column="log_float_mv",
        output_column="_signal_both_neutral",
        minimum_cross_section=30,
    )

    industry_means = neutral.group_by("industry_l1").agg(
        pl.col("_signal_both_neutral").mean().alias("mean")
    )
    assert industry_means["mean"].abs().max() < 1e-12
    assert neutral["_signal_both_neutral"].null_count() == 0
