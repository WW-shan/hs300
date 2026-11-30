"""Shared cross-sectional rank neutralization for factor research."""

from __future__ import annotations

import polars as pl


def add_cross_sectional_rank(
    frame: pl.DataFrame,
    score_column: str,
    *,
    output_column: str,
) -> pl.DataFrame:
    """Add a daily percentile rank while preserving missing observations."""
    missing = {"date", score_column} - set(frame.columns)
    if missing:
        raise ValueError(f"rank frame missing columns: {sorted(missing)}")
    count = pl.col(score_column).is_not_null().sum().over("date")
    rank = pl.col(score_column).rank(method="average").over("date")
    return frame.with_columns(
        pl.when(count > 0)
        .then(rank / count)
        .otherwise(None)
        .cast(pl.Float64)
        .alias(output_column)
    )


def industry_neutral_score(
    frame: pl.DataFrame,
    *,
    score_column: str,
    industry_column: str,
    output_column: str,
) -> pl.DataFrame:
    """Demean a daily rank score within each effective industry bucket."""
    missing = {"date", score_column, industry_column} - set(frame.columns)
    if missing:
        raise ValueError(f"industry neutral frame missing columns: {sorted(missing)}")
    industry_mean = pl.col(score_column).mean().over(["date", industry_column])
    return frame.with_columns(
        (pl.col(score_column) - industry_mean)
        .cast(pl.Float64)
        .alias(output_column)
    )


def size_neutral_score(
    frame: pl.DataFrame,
    *,
    score_column: str,
    size_column: str,
    output_column: str,
    minimum_cross_section: int = 30,
) -> pl.DataFrame:
    """Remove the daily linear rank exposure to log market capitalization."""
    if minimum_cross_section < 3:
        raise ValueError("minimum_cross_section must be at least 3")
    missing = {"date", score_column, size_column} - set(frame.columns)
    if missing:
        raise ValueError(f"size neutral frame missing columns: {sorted(missing)}")
    work = add_cross_sectional_rank(frame, score_column, output_column="_score_rank")
    work = add_cross_sectional_rank(work, size_column, output_column="_size_rank")
    valid = (
        pl.col("_score_rank").is_not_null()
        & pl.col("_size_rank").is_not_null()
    )
    work = work.with_columns(
        pl.when(valid).then(pl.col("_score_rank")).otherwise(None).alias("_score_x"),
        pl.when(valid).then(pl.col("_size_rank")).otherwise(None).alias("_size_x"),
    )
    work = work.with_columns(
        pl.col("_score_x").mean().over("date").alias("_mean_y"),
        pl.col("_size_x").mean().over("date").alias("_mean_x"),
        pl.col("_score_x").is_not_null().sum().over("date").alias("_n"),
    )
    work = work.with_columns(
        (pl.col("_score_x") - pl.col("_mean_y")).alias("_dy"),
        (pl.col("_size_x") - pl.col("_mean_x")).alias("_dx"),
    )
    slope = (
        work.group_by("date")
        .agg(
            (pl.col("_dx") * pl.col("_dy")).sum().alias("_cov"),
            (pl.col("_dx") * pl.col("_dx")).sum().alias("_var"),
            pl.col("_n").first().alias("_n"),
        )
        .with_columns(
            pl.when(
                (pl.col("_n") >= minimum_cross_section) & (pl.col("_var") > 1e-12)
            )
            .then(pl.col("_cov") / pl.col("_var"))
            .otherwise(None)
            .alias("_slope"),
        )
        .select("date", "_slope")
    )
    return (
        work.join(slope, on="date", how="left")
        .with_columns(
            pl.when(pl.col("_slope").is_not_null())
            .then(
                pl.col("_score_x")
                - pl.col("_mean_y")
                - pl.col("_slope") * (pl.col("_size_x") - pl.col("_mean_x"))
            )
            .otherwise(None)
            .cast(pl.Float64)
            .alias(output_column)
        )
        .drop(
            "_score_rank",
            "_size_rank",
            "_score_x",
            "_size_x",
            "_mean_y",
            "_mean_x",
            "_n",
            "_dy",
            "_dx",
            "_slope",
        )
    )


def industry_size_neutral_score(
    frame: pl.DataFrame,
    *,
    score_column: str,
    industry_column: str,
    size_column: str,
    output_column: str,
    minimum_cross_section: int = 30,
) -> pl.DataFrame:
    """Demean within industry, remove size exposure, then respect the industry mean."""
    industry = industry_neutral_score(
        frame,
        score_column=score_column,
        industry_column=industry_column,
        output_column="_industry_neutral_score",
    )
    sized = size_neutral_score(
        industry,
        score_column="_industry_neutral_score",
        size_column=size_column,
        output_column="_industry_size_score",
        minimum_cross_section=minimum_cross_section,
    )
    industry_mean = pl.col("_industry_size_score").mean().over(
        ["date", industry_column]
    )
    return (
        sized.with_columns(
            (pl.col("_industry_size_score") - industry_mean)
            .cast(pl.Float64)
            .alias(output_column)
        )
        .drop("_industry_neutral_score", "_industry_size_score")
    )
