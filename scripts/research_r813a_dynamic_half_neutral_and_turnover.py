#!/usr/bin/env python3
"""R813 tests dynamic half-neutral scores and PIT asset turnover."""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import math
import os
import subprocess
import sys
import tempfile
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from itertools import pairwise
from pathlib import Path
from statistics import NormalDist
from typing import Any
from unittest.mock import patch

import numpy as np
import polars as pl

ROOT = Path(__file__).resolve().parents[1]
for _directory in (ROOT / "scripts", ROOT / "backend"):
    if str(_directory) not in sys.path:
        sys.path.insert(0, str(_directory))

RESEARCH_ID = "R813A"
RESEARCH_TYPE = "project_formal"
PREFIX = "r813a_dynamic_half_neutral_and_turnover"
RUNNER = "scripts/research_r813a_dynamic_half_neutral_and_turnover.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r813a_dynamic_half_neutral_and_turnover_preregistration.json"
)
PREREG = ROOT / RESEARCH_PREREGISTRATION
PLAN = "docs/research-audits/2026-12-20-r813-dynamic-half-neutral-and-turnover-plan.md"
TEST_FILE = "backend/tests/test_research_r813_dynamic_half_neutral_and_turnover.py"
TRIAL_FAMILY_ID = "r813a_dynamic_half_neutral_and_turnover"

START = date(2022, 5, 5)
END = date(2026, 11, 5)
TRAIN_END = date(2024, 12, 31)
VALIDATION_START = date(2024, 9, 3)
VALIDATION_END = date(2025, 10, 13)
RECENT_START = date(2025, 6, 16)
OOS_START = date(2025, 1, 1)
OOS_VALIDATION_END = date(2025, 10, 13)
OOS_RECENT_START = date(2025, 10, 14)

CONTROL_SCORE = "static13_cq"
R775_SOURCE_SCORE = "static13_cq_r769_r768_equal_blend"
STRICT_PAST_SCORE = "strict_past_r775"
MEMBERSHIP_PATH = "data/research/r381_membership/daily_snapshots.parquet"
INDUSTRY_PATH = "data/research/r381_pit_industry/industry_history.parquet"
V9_DATASET_ID = "alt_hs300_v9_sh_pit_2026_11_05"
V9_EXT_PATH = f"data/ext_data/{V9_DATASET_ID}/timeseries"
OFFICIAL_SNAPSHOT_PATH = "data/research/r798_hs300_total_return/h00300_total_return.parquet"
KLINE_ROOT = "data/kline_daily_enriched"

MAX_POSITIONS_CONTROL = 10
MAX_INDUSTRY_CONTROL = 3
TOP_RANK_CONTROL = 20
MAX_POSITIONS_CANDIDATE = 15
MAX_INDUSTRY_CANDIDATE = 2
TOP_RANK_CANDIDATE = 30
MAX_HOLD_DAYS = 60
GBM_PATH_COUNT = 100
GBM_BETAS = (0.0, 0.7)
GBM_COSTS = (2, 3, 5)
GBM_EVALUATION_DAYS = 126
GBM_ASSET_COUNT = 60
GBM_START = date(2024, 1, 2)
GBM_MASTER_SEED = 813
TRIAL_SEED = 813
KLINE_WARMUP_DAYS = 550

WINDOWS: dict[str, dict[str, date]] = {
    "f1": {"start": START, "end": date(2022, 12, 30)},
    "f2": {"start": date(2022, 9, 5), "end": date(2023, 12, 29)},
    "f3": {"start": date(2023, 9, 4), "end": TRAIN_END},
    "train": {"start": START, "end": TRAIN_END},
    "validation": {"start": VALIDATION_START, "end": VALIDATION_END},
    "recent": {"start": RECENT_START, "end": END},
    "full": {"start": START, "end": END},
}
STANDARD_COST_WINDOWS = {
    "2x": tuple(WINDOWS),
    "3x": ("train", "validation", "recent", "full"),
    "5x": ("full",),
}

VARIANTS: dict[str, dict[str, Any]] = {
    "dyn_v9_r714_global_p10_c3": {
        "role": "control",
        "source_score": CONTROL_SCORE,
        "score_field": CONTROL_SCORE,
        "top_rank": TOP_RANK_CONTROL,
        "max_positions": MAX_POSITIONS_CONTROL,
        "max_industry_positions": MAX_INDUSTRY_CONTROL,
        "pit_sector_cap": False,
    },
    "dyn_v9_r714_global_pit_p15_c2": {
        "role": "candidate",
        "source_score": CONTROL_SCORE,
        "score_field": CONTROL_SCORE,
        "top_rank": TOP_RANK_CANDIDATE,
        "max_positions": MAX_POSITIONS_CANDIDATE,
        "max_industry_positions": MAX_INDUSTRY_CANDIDATE,
        "pit_sector_cap": True,
    },
    "dyn_v9_r714_half_neutral_pit_p15_c2": {
        "role": "candidate",
        "source_score": CONTROL_SCORE,
        "score_field": CONTROL_SCORE,
        "top_rank": TOP_RANK_CANDIDATE,
        "max_positions": MAX_POSITIONS_CANDIDATE,
        "max_industry_positions": MAX_INDUSTRY_CANDIDATE,
        "pit_sector_cap": True,
    },
    "dyn_v9_r714_at_half_neutral_pit_p15_c2": {
        "role": "candidate",
        "source_score": CONTROL_SCORE,
        "score_field": CONTROL_SCORE,
        "top_rank": TOP_RANK_CANDIDATE,
        "max_positions": MAX_POSITIONS_CANDIDATE,
        "max_industry_positions": MAX_INDUSTRY_CANDIDATE,
        "pit_sector_cap": True,
    },
}

KNOWN_LIMITS = [
    "R381 membership is consumed on its observed daily axis; the source remains a reconstruction proxy, not independently verified publication-time membership.",
    "The cleanest R802 PIT scoring input is fixed to alt_hs300_v9_sh_pit_2026_11_05; missing dataset or industry history fails closed with no fallback.",
    "R802 member removal emits r802_member_removed and uses the project engine's next-executable-open exit path, including pending exits through unfillable gaps.",
    "Historical total_shares and float_shares remain NaN on the R802 matrix. The capitalization bounds are explicitly disabled so they cannot filter every dynamic member.",
    "PIT industry labels are joined with effective_date <= date. Null or undersized industry groups use the same day's cross-sectional score rank.",
    "Candidate industry entry caps are enforced by the runner's per-date PIT mapping; the shared pipeline receives a unique no-op industry map to avoid a static current-industry cap leaking backward.",
    "Asset turnover uses only four consecutive single-quarter revenue observations and current/lag-four balance-sheet assets; announcement-aware factor events become usable on the following day, and missing turnover stays null.",
    "Banks and non-bank financials retain the unadjusted static13_cq score in the turnover candidate because their turnover factor is set to null before ranking.",
    "The H00300 total-return series is the official-index snapshot used by R798; it does not model index methodology or constituent-weight history beyond that source.",
    "The synthetic GBM suite validates portfolio mechanics and cost sensitivity, not real-market alpha or future performance.",
    "The turnover tilt is a preregistered research score transform only; no factor is registered or activated, and no orders, paper target, or production behavior are enabled.",
]


@dataclass
class PreparedStudy:
    service: Any
    dynamic_inputs: Any
    configs: dict[tuple[str, str, str], Any]
    matrices: dict[tuple[str, str, str], Any]
    masks: dict[str, np.ndarray]
    industries: pl.DataFrame
    pit_industry_axes: dict[str, np.ndarray]
    score_frames: dict[str, pl.DataFrame]
    previews: dict[str, dict[str, Any]]
    input_metadata: dict[str, Any]


def _member_day_count(mask: np.ndarray, prepared: Any) -> int:
    values = np.asarray(mask)
    start_id = int(prepared.start_id)
    stop_id = int(prepared.stop_id)
    if values.ndim != 2 or not 0 <= start_id < stop_id <= values.shape[0]:
        raise ValueError("invalid R802 membership mask or prepared window bounds")
    return int(values[start_id:stop_id].sum())


def _canonical_json(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
        allow_nan=False,
    ).encode("utf-8")


def _sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _tree_digest(root: Path, paths: Sequence[Path]) -> str:
    digest = hashlib.sha256()
    for path in sorted((Path(item) for item in paths), key=lambda item: item.as_posix()):
        digest.update(path.relative_to(root).as_posix().encode("utf-8") + b"\0")
        digest.update(bytes.fromhex(sha256_file(path)))
    return digest.hexdigest()


def _partition_date(path: Path) -> date | None:
    for part in path.parts:
        if part.startswith("date="):
            try:
                return date.fromisoformat(part.removeprefix("date="))
            except ValueError:
                return None
    return None


def kline_tree_hash(root: Path, *, end: date, start: date | None = None) -> str:
    data_root = Path(root).resolve()
    directory = data_root / KLINE_ROOT
    paths = []
    for path in directory.glob("date=*/part.parquet"):
        partition = _partition_date(path)
        if partition is None or partition > end:
            continue
        if start is not None and partition < start:
            continue
        paths.append(path)
    if not paths:
        raise FileNotFoundError(f"no enriched daily kline partitions under {directory}")
    return _tree_digest(data_root, paths)


def run_plan() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for variant_id, definition in VARIANTS.items():
        for cost, windows in STANDARD_COST_WINDOWS.items():
            for window in windows:
                rows.append(
                    {
                        "run_key": f"{variant_id}/{window}/{cost}/flat",
                        "variant": variant_id,
                        "window": window,
                        "cost": cost,
                        "cost_multiplier": int(cost.removesuffix("x")),
                        "stamp_tax_schedule": None,
                        "top_rank": definition["top_rank"],
                        "max_positions": definition["max_positions"],
                        "max_industry_positions": definition["max_industry_positions"],
                        "start": WINDOWS[window]["start"].isoformat(),
                        "end": WINDOWS[window]["end"].isoformat(),
                    }
                )
    for variant_id in VARIANTS:
        definition = VARIANTS[variant_id]
        rows.append(
            {
                "run_key": f"{variant_id}/full/2x/ashare_statutory",
                "variant": variant_id,
                "window": "full",
                "cost": "2x",
                "cost_multiplier": 2,
                "stamp_tax_schedule": "ashare_statutory",
                "top_rank": definition["top_rank"],
                "max_positions": definition["max_positions"],
                "max_industry_positions": definition["max_industry_positions"],
                "start": WINDOWS["full"]["start"].isoformat(),
                "end": WINDOWS["full"]["end"].isoformat(),
            }
        )
    keys = [row["run_key"] for row in rows]
    standard = [row for row in rows if row["stamp_tax_schedule"] is None]
    statutory = [row for row in rows if row["stamp_tax_schedule"] == "ashare_statutory"]
    if len(rows) != 52 or len(standard) != 48 or len(statutory) != 4 or len(set(keys)) != 52:
        raise ValueError("R813 formal run plan must contain 48 standard and 4 statutory runs")
    return rows


def join_pit_industry(
    member_days: pl.DataFrame,
    industry_history: pl.DataFrame,
) -> pl.DataFrame:
    """Attach the latest label whose effective_date is not after the member day."""
    required_members = {"symbol", "date"}
    required_history = {"symbol", "effective_date", "industry_pit"}
    if not required_members.issubset(member_days.columns):
        raise ValueError("member days require symbol/date")
    if not required_history.issubset(industry_history.columns):
        raise ValueError("industry history requires symbol/effective_date/industry_pit")

    members = member_days.select(
        pl.col("symbol").cast(pl.String), pl.col("date").cast(pl.Date)
    )
    if members.select(pl.any_horizontal(pl.all().is_null()).any()).item():
        raise ValueError("member days contain null symbol/date keys")
    if members.select(pl.struct("symbol", "date").is_duplicated().any()).item():
        raise ValueError("member days contain duplicate symbol/date keys")

    history = industry_history.select(
        pl.col("symbol").cast(pl.String),
        pl.col("effective_date").cast(pl.Date),
        pl.col("industry_pit").cast(pl.String),
    )
    if history.select(
        (pl.col("symbol").is_null() | pl.col("effective_date").is_null()).any()
    ).item():
        raise ValueError("industry history contains null identity/effective-date keys")
    if history.select(pl.struct("symbol", "effective_date").is_duplicated().any()).item():
        raise ValueError("industry history contains duplicate symbol/effective-date keys")
    if history.filter(
        pl.col("industry_pit").is_not_null()
        & (pl.col("industry_pit").str.len_chars() == 0)
    ).height:
        raise ValueError("industry history contains empty industry labels")

    left = members.sort(["symbol", "date"])
    right = history.sort(["symbol", "effective_date"])
    joined = left.join_asof(
        right,
        left_on="date",
        right_on="effective_date",
        by="symbol",
        strategy="backward",
        check_sortedness=False,
    )
    future = joined.filter(
        pl.col("effective_date").is_not_null()
        & (pl.col("effective_date") > pl.col("date"))
    )
    if future.height:
        raise ValueError("PIT industry as-of join selected a future effective date")
    return joined.sort(["date", "symbol"])


def within_industry_percentile_scores(
    member_scores: pl.DataFrame,
    pit_industries: pl.DataFrame,
    score_fields: Sequence[str],
) -> pl.DataFrame:
    """Rank within daily PIT industry; fall back to daily CS rank for small/null groups."""
    needed = {"symbol", "date", *score_fields}
    if not needed.issubset(member_scores.columns):
        raise ValueError(f"score input missing fields: {sorted(needed - set(member_scores.columns))}")
    if not {"symbol", "date", "industry_pit"}.issubset(pit_industries.columns):
        raise ValueError("PIT industry frame missing symbol/date/industry_pit")
    if member_scores.select(pl.struct("symbol", "date").is_duplicated().any()).item():
        raise ValueError("member scores contain duplicate symbol/date keys")
    if pit_industries.select(pl.struct("symbol", "date").is_duplicated().any()).item():
        raise ValueError("PIT industry frame contains duplicate symbol/date keys")
    joined = member_scores.join(
        pit_industries.select("symbol", "date", "industry_pit"),
        on=["symbol", "date"],
        how="left",
        validate="1:1",
    ).sort(["date", "symbol"])
    results = []
    for field in score_fields:
        score = pl.when(pl.col(field).is_finite()).then(pl.col(field)).otherwise(None)
        ranked = joined.with_columns(score.alias("_score"))
        industry_group = ["date", "industry_pit"]
        ranked = ranked.with_columns(
            pl.col("_score").is_not_null().sum().over(industry_group).alias("_industry_n"),
            pl.col("_score").rank(method="average").over(industry_group).alias("_industry_rank"),
            pl.col("_score").is_not_null().sum().over("date").alias("_daily_n"),
            pl.col("_score").rank(method="average").over("date").alias("_daily_rank"),
        ).with_columns(
            pl.when(pl.col("_industry_n") > 1)
            .then((pl.col("_industry_rank") - 1.0) / (pl.col("_industry_n") - 1.0) * 100.0)
            .otherwise(50.0)
            .alias("_industry_pct"),
            pl.when(pl.col("_daily_n") > 1)
            .then((pl.col("_daily_rank") - 1.0) / (pl.col("_daily_n") - 1.0) * 100.0)
            .otherwise(50.0)
            .alias("_daily_pct"),
        )
        neutral_name = f"{field}_sector_neutral"
        results.append(
            ranked.with_columns(
                pl.when(
                    pl.col("industry_pit").is_not_null() & (pl.col("_industry_n") >= 3)
                )
                .then(pl.col("_industry_pct"))
                .otherwise(pl.col("_daily_pct"))
                .cast(pl.Float64)
                .alias(neutral_name)
            ).select("symbol", "date", "industry_pit", neutral_name)
        )
    output = joined.select("symbol", "date", "industry_pit")
    for frame in results:
        output = output.join(
            frame.drop("industry_pit"), on=["symbol", "date"], how="left", validate="1:1"
        )
    if output.height != member_scores.height:
        raise ValueError("within-industry rank changed the member-day row count")
    return output.sort(["date", "symbol"])


def replace_score_column(scores: pl.DataFrame, source_field: str, neutral_field: str) -> pl.DataFrame:
    if neutral_field not in scores.columns:
        raise ValueError(f"missing neutralized score: {neutral_field}")
    if source_field not in scores.columns:
        raise ValueError(f"missing source score: {source_field}")
    return scores.with_columns(pl.col(neutral_field).alias(source_field))


def validate_nonmember_score_guard(
    score_arrays: Mapping[str, np.ndarray], membership_mask: np.ndarray
) -> None:
    member = np.asarray(membership_mask)
    if member.dtype != np.bool_:
        raise ValueError("membership mask must be boolean")
    for field, values in score_arrays.items():
        array = np.asarray(values)
        if array.shape != member.shape:
            raise ValueError(f"score/membership shape mismatch for {field}")
        if np.isfinite(array[~member]).any():
            raise ValueError(f"nonmember score is finite for {field}")


def _rank_matrix(scores: pl.DataFrame, field: str, dates: Sequence[Any], symbols: Sequence[str]) -> np.ndarray:
    from r802_dynamic_inputs import _as_date

    date_values = [_as_date(value) for value in dates]
    symbol_values = [str(value) for value in symbols]
    frame = scores.select(
        pl.col("symbol").cast(pl.String), pl.col("date").cast(pl.Date),
        pl.col(field).cast(pl.Float64, strict=False),
    )
    if frame.select(pl.struct("symbol", "date").is_duplicated().any()).item():
        raise ValueError(f"duplicate score keys for {field}")
    date_axis = pl.DataFrame({"date": date_values}, schema={"date": pl.Date})
    symbol_axis = pl.DataFrame({"symbol": symbol_values}, schema={"symbol": pl.String})
    aligned = date_axis.join(symbol_axis, how="cross").join(
        frame, on=["symbol", "date"], how="left", validate="1:1"
    ).sort(["date", "symbol"])
    values = aligned[field].to_numpy().reshape(len(date_values), len(symbol_values)).astype(
        np.float32, copy=True
    )
    values[~np.isfinite(values)] = np.nan
    return values


def _industry_axis(
    member_days: pl.DataFrame,
    history: pl.DataFrame,
    dates: Sequence[Any],
    symbols: Sequence[str],
) -> np.ndarray:
    from r802_dynamic_inputs import _as_date

    axis = pl.DataFrame(
        {
            "date": [_as_date(value) for value in dates for _ in symbols],
            "symbol": [str(symbol) for _ in dates for symbol in symbols],
        },
        schema={"date": pl.Date, "symbol": pl.String},
    )
    joined = join_pit_industry(axis, history)
    values = joined["industry_pit"].to_numpy().reshape(len(dates), len(symbols))
    return values.astype(object, copy=False)


def _score_input_frames(
    inputs: Any,
    pit_industry: pl.DataFrame,
    root: Path = ROOT,
) -> dict[str, pl.DataFrame]:
    members = inputs.scores.join(
        pit_industry.select("symbol", "date"),
        on=["symbol", "date"],
        how="inner",
        validate="1:1",
    )
    global_ranked = _daily_percentile_scores(
        members,
        CONTROL_SCORE,
        output_field="_r813_global_percentile",
        scale=100.0,
    )
    global_scores = _replace_score_column(
        members, global_ranked, "_r813_global_percentile", CONTROL_SCORE
    )
    half_ranked = half_neutral_percentile_scores(
        members, pit_industry, CONTROL_SCORE, output_field="_r813_half_neutral"
    )
    half_scores = _replace_score_column(
        members, half_ranked, "_r813_half_neutral", CONTROL_SCORE
    )

    turnover = _load_asset_turnover_ttm_asof(root, inputs.membership)
    base_at = _asset_turnover_blended_base(members, pit_industry, turnover)
    at_half_ranked = half_neutral_percentile_scores(
        base_at, pit_industry, CONTROL_SCORE, output_field="_r813_at_half_neutral"
    )
    at_half_scores = _replace_score_column(
        base_at, at_half_ranked, "_r813_at_half_neutral", CONTROL_SCORE
    )
    return {
        "dyn_v9_r714_global_p10_c3": members,
        "dyn_v9_r714_global_pit_p15_c2": global_scores,
        "dyn_v9_r714_half_neutral_pit_p15_c2": half_scores,
        "dyn_v9_r714_at_half_neutral_pit_p15_c2": at_half_scores,
    }


def _asset_turnover_blended_base(
    member_scores: pl.DataFrame,
    pit_industries: pl.DataFrame,
    turnover_asof: pl.DataFrame,
) -> pl.DataFrame:
    turnover_scores = member_scores.join(
        turnover_asof.select("symbol", "date", "asset_turnover_ttm"),
        on=["symbol", "date"],
        how="left",
        validate="1:1",
    ).join(
        pit_industries.select("symbol", "date", "industry_pit"),
        on=["symbol", "date"],
        how="left",
        validate="1:1",
    ).with_columns(
        pl.when(pl.col("industry_pit").is_in(["银行", "非银金融", "48", "49"]))
        .then(None)
        .otherwise(pl.col("asset_turnover_ttm"))
        .alias("asset_turnover_ttm")
    )
    at_ranked = _daily_percentile_scores(
        turnover_scores,
        "asset_turnover_ttm",
        output_field="_r813_at_rank",
        scale=1.0,
    )
    return (
        turnover_scores.join(
            at_ranked.select("symbol", "date", "_r813_at_rank"),
            on=["symbol", "date"],
            how="left",
            validate="1:1",
        )
        .with_columns(
            pl.when(pl.col("_r813_at_rank").is_not_null())
            .then(
                (pl.col(CONTROL_SCORE) / 100.0 + 0.05 * pl.col("_r813_at_rank"))
                / 1.05
                * 100.0
            )
            .otherwise(pl.col(CONTROL_SCORE))
            .alias(CONTROL_SCORE)
        )
        .drop("_r813_at_rank", "asset_turnover_ttm", "industry_pit")
    )


def _daily_percentile_scores(
    scores: pl.DataFrame,
    score_field: str,
    *,
    output_field: str,
    scale: float,
) -> pl.DataFrame:
    if not {"date", score_field}.issubset(scores.columns):
        raise ValueError(f"score input missing date/{score_field}")
    ranked = scores.with_columns(
        pl.when(pl.col(score_field).cast(pl.Float64, strict=False).is_finite())
        .then(pl.col(score_field).cast(pl.Float64, strict=False))
        .otherwise(None)
        .alias("_r813_rank_value")
    ).with_columns(
        pl.col("_r813_rank_value").rank(method="average").over("date").alias("_r813_rank"),
        pl.col("_r813_rank_value").count().over("date").alias("_r813_count"),
    ).with_columns(
        pl.when(pl.col("_r813_rank_value").is_null())
        .then(None)
        .when(pl.col("_r813_count") > 1)
        .then((pl.col("_r813_rank") - 1.0) / (pl.col("_r813_count") - 1.0) * scale)
        .when(pl.col("_r813_count") == 1)
        .then(scale / 2.0)
        .otherwise(None)
        .alias(output_field)
    )
    return ranked.select("symbol", "date", output_field)


def half_neutral_percentile_scores(
    member_scores: pl.DataFrame,
    pit_industries: pl.DataFrame,
    score_field: str = CONTROL_SCORE,
    *,
    output_field: str = "half_neutral_score",
) -> pl.DataFrame:
    required = {"symbol", "date", score_field}
    if not required.issubset(member_scores.columns):
        raise ValueError(f"member scores missing fields: {sorted(required - set(member_scores.columns))}")
    if not {"symbol", "date", "industry_pit"}.issubset(pit_industries.columns):
        raise ValueError("PIT industry frame missing symbol/date/industry_pit")
    joined = member_scores.join(
        pit_industries.select("symbol", "date", "industry_pit"),
        on=["symbol", "date"],
        how="left",
        validate="1:1",
    ).with_columns(
        pl.when(pl.col(score_field).cast(pl.Float64, strict=False).is_finite())
        .then(pl.col(score_field).cast(pl.Float64, strict=False))
        .otherwise(None)
        .alias("_r813_rank_value")
    ).with_columns(
        pl.col("_r813_rank_value").rank(method="average").over("date").alias("_r813_global_rank"),
        pl.col("_r813_rank_value").count().over("date").alias("_r813_global_count"),
        pl.col("_r813_rank_value")
        .rank(method="average")
        .over(["date", "industry_pit"])
        .alias("_r813_industry_rank"),
        pl.col("_r813_rank_value")
        .count()
        .over(["date", "industry_pit"])
        .alias("_r813_industry_count"),
    ).with_columns(
        pl.when(pl.col("_r813_rank_value").is_null())
        .then(None)
        .when(pl.col("_r813_global_count") > 1)
        .then((pl.col("_r813_global_rank") - 1.0) / (pl.col("_r813_global_count") - 1.0) * 100.0)
        .when(pl.col("_r813_global_count") == 1)
        .then(50.0)
        .otherwise(None)
        .alias("_r813_global_pct"),
        pl.when(pl.col("_r813_rank_value").is_null())
        .then(None)
        .when(pl.col("_r813_industry_count") > 1)
        .then(
            (pl.col("_r813_industry_rank") - 1.0)
            / (pl.col("_r813_industry_count") - 1.0)
            * 100.0
        )
        .when(pl.col("_r813_industry_count") == 1)
        .then(50.0)
        .otherwise(None)
        .alias("_r813_industry_pct"),
    ).with_columns(
        pl.when(
            pl.col("industry_pit").is_not_null()
            & (pl.col("_r813_industry_count") >= 3)
        )
        .then(0.5 * pl.col("_r813_global_pct") + 0.5 * pl.col("_r813_industry_pct"))
        .otherwise(pl.col("_r813_global_pct"))
        .alias(output_field)
    )
    return joined.select("symbol", "date", output_field)


def _replace_score_column(
    scores: pl.DataFrame,
    ranked: pl.DataFrame,
    ranked_field: str,
    score_field: str,
) -> pl.DataFrame:
    return scores.join(
        ranked.select("symbol", "date", ranked_field),
        on=["symbol", "date"],
        how="left",
        validate="1:1",
    ).with_columns(pl.col(ranked_field).alias(score_field)).drop(ranked_field)


def asset_turnover_ttm_events(
    income: pl.DataFrame,
    balance: pl.DataFrame,
    symbols: Sequence[str] | None = None,
) -> pl.DataFrame:
    required_income = {"symbol", "period_end", "announce_date", "revenue"}
    required_balance = {"symbol", "period_end", "announce_date", "total_assets"}
    if not required_income.issubset(income.columns) or not required_balance.issubset(balance.columns):
        raise ValueError("asset turnover inputs lack required financial fields")
    income_frame = income.select(
        pl.col("symbol").cast(pl.String),
        pl.col("period_end").cast(pl.Date),
        pl.col("announce_date").cast(pl.Date),
        pl.col("revenue").cast(pl.Float64, strict=False),
    )
    balance_frame = balance.select(
        pl.col("symbol").cast(pl.String),
        pl.col("period_end").cast(pl.Date),
        pl.col("announce_date").cast(pl.Date).alias("balance_announce_date"),
        pl.col("total_assets").cast(pl.Float64, strict=False),
    )
    if symbols is not None:
        selected = list(symbols)
        income_frame = income_frame.filter(pl.col("symbol").is_in(selected))
        balance_frame = balance_frame.filter(pl.col("symbol").is_in(selected))
    raw = income_frame.join(balance_frame, on=["symbol", "period_end"], how="inner").sort(
        ["symbol", "period_end"]
    )
    from app.backtest import fundamentals

    rows: list[dict[str, Any]] = []
    for _symbol, group in raw.group_by("symbol", maintain_order=True):
        values = list(group.sort("period_end").iter_rows(named=True))
        single_quarter_revenue: list[float | None] = []
        for index, row in enumerate(values):
            revenue = row["revenue"]
            if revenue is None or not math.isfinite(float(revenue)):
                single_quarter_revenue.append(None)
            elif row["period_end"].month == 3:
                single_quarter_revenue.append(float(revenue))
            elif index > 0:
                previous = values[index - 1]
                consecutive = _consecutive_quarters(previous["period_end"], row["period_end"])
                previous_revenue = previous["revenue"]
                if consecutive and previous_revenue is not None:
                    single_quarter_revenue.append(float(revenue) - float(previous_revenue))
                else:
                    single_quarter_revenue.append(None)
            else:
                single_quarter_revenue.append(None)
        for index in range(3, len(values)):
            window = values[index - 3 : index + 1]
            revenue_window = single_quarter_revenue[index - 3 : index + 1]
            if any(value is None for value in revenue_window):
                continue
            if any(not _consecutive_quarters(left["period_end"], right["period_end"]) for left, right in pairwise(window)):
                continue
            lag = values[index - 4] if index >= 4 else None
            current = values[index]
            if lag is None or current["total_assets"] is None or lag["total_assets"] is None:
                continue
            average_assets = (float(current["total_assets"]) + float(lag["total_assets"])) / 2.0
            if not math.isfinite(average_assets) or average_assets <= 0:
                continue
            value = sum(float(revenue) for revenue in revenue_window) / average_assets
            effective = max(
                fundamentals.financial_pit_date(current["period_end"], current["announce_date"]),
                fundamentals.financial_pit_date(current["period_end"], current["balance_announce_date"]),
                fundamentals.financial_pit_date(lag["period_end"], lag["balance_announce_date"]),
            ) + timedelta(days=1)
            rows.append(
                {
            "symbol": str(values[index]["symbol"]),
                    "effective_date": effective,
                    "asset_turnover_ttm": value,
                }
            )
    return pl.DataFrame(
        rows,
        schema={"symbol": pl.String, "effective_date": pl.Date, "asset_turnover_ttm": pl.Float64},
    ).sort(["symbol", "effective_date"])


def _consecutive_quarters(left: date, right: date) -> bool:
    return (right.year - left.year, right.month - left.month) in ((0, 3), (1, -9))


def join_asset_turnover_ttm(
    member_days: pl.DataFrame,
    events: pl.DataFrame,
) -> pl.DataFrame:
    members = member_days.select(
        pl.col("symbol").cast(pl.String), pl.col("date").cast(pl.Date)
    )
    factor_events = events.select(
        pl.col("symbol").cast(pl.String),
        pl.col("effective_date").cast(pl.Date),
        pl.col("asset_turnover_ttm").cast(pl.Float64, strict=False),
    )
    joined = members.sort(["symbol", "date"]).join_asof(
        factor_events.sort(["symbol", "effective_date"]),
        left_on="date",
        right_on="effective_date",
        by="symbol",
        strategy="backward",
        check_sortedness=False,
    )
    if joined.filter(
        pl.col("effective_date").is_not_null() & (pl.col("effective_date") > pl.col("date"))
    ).height:
        raise ValueError("asset turnover PIT join used a future effective date")
    return joined


def _load_asset_turnover_ttm_asof(root: Path, member_days: pl.DataFrame) -> pl.DataFrame:
    symbols = member_days.get_column("symbol").unique().to_list()
    income = pl.read_parquet(root / "data/financials/income/part.parquet")
    balance = pl.read_parquet(root / "data/financials/balance_sheet/part.parquet")
    events = asset_turnover_ttm_events(income, balance, symbols)
    return join_asset_turnover_ttm(member_days, events)


@contextmanager
def _bounded_industry_member_strategy(
    strategy: Any,
    market: Any,
    membership: pl.DataFrame,
    mask: np.ndarray,
    industry_axis: np.ndarray | None,
    *,
    max_positions: int,
    industry_cap: int,
):
    from app.backtest.matrix import make_signal_matrix

    with importlib.import_module("research_r802_dynamic_membership").member_strategy(
        strategy, market, membership, mask
    ):
        if industry_axis is None:
            yield
            return
        impl = strategy.matrix_strategy
        original = impl.compute_signals

        def compute(data: Any, params: dict[str, Any]):
            signals = original(data, params)
            n = len(data.timestamp_labels)
            if tuple(data.symbols) != tuple(market.symbols):
                raise ValueError("PIT sector signal symbol axis drift")
            if tuple(data.timestamp_labels) != tuple(market.timestamp_labels[:n]):
                raise ValueError("PIT sector signal date axis drift")
            if industry_axis.shape[0] < n or industry_axis.shape[1] != len(data.symbols):
                raise ValueError("PIT sector axis shape drift")
            entry = np.asarray(signals.entry).copy()
            for time_id in range(n):
                candidates = np.flatnonzero(entry[time_id])
                if candidates.size <= max_positions:
                    if candidates.size > 1:
                        candidates = np.asarray(
                            sorted(
                                candidates.tolist(),
                                key=lambda index: (
                                    -float(signals.score[time_id, index]),
                                    str(data.symbols[index]),
                                ),
                            ),
                            dtype=np.int64,
                        )
                    ordered = candidates
                else:
                    ordered = np.asarray(
                        sorted(
                            candidates.tolist(),
                            key=lambda index: (
                                -float(signals.score[time_id, index]),
                                str(data.symbols[index]),
                            ),
                        ),
                        dtype=np.int64,
                    )
                selected: list[int] = []
                counts: dict[str, int] = defaultdict(int)
                for index in ordered:
                    raw_industry = industry_axis[time_id, int(index)]
                    industry = str(raw_industry) if raw_industry is not None else "__UNKNOWN__"
                    if counts[industry] >= industry_cap:
                        continue
                    selected.append(int(index))
                    counts[industry] += 1
                    if len(selected) >= max_positions:
                        break
                entry[time_id] = 0
                if selected:
                    entry[time_id, selected] = 1
            return make_signal_matrix(
                (n, len(data.symbols)),
                entry=entry,
                exit=np.asarray(signals.exit).copy(),
                score=np.asarray(signals.score).copy(),
                entry_signal_code=np.asarray(signals.entry_signal_code).copy(),
                exit_signal_code=np.asarray(signals.exit_signal_code).copy(),
                entry_signal_ids=tuple(signals.entry_signal_ids),
                exit_signal_ids=tuple(signals.exit_signal_ids),
            )

        with patch.object(impl, "compute_signals", new=compute):
            yield


def _disable_null_share_cap_filters(config: Any) -> Any:
    overrides = dict(config.overrides or {})
    basic = dict(overrides.get("basic_filter") or {})
    basic.update(
        market_cap_min=None,
        market_cap_max=None,
        float_cap_min=None,
        float_cap_max=None,
    )
    overrides["basic_filter"] = basic
    return replace(config, overrides=overrides)


def _no_op_industry_map(symbols: Sequence[str]) -> dict[str, str]:
    return {str(symbol): f"__R813_PIPELINE_NOOP__:{symbol}" for symbol in symbols}


def _configure_variant(
    config: Any,
    variant_id: str,
    window: str,
    cost: str,
    *,
    symbols: Sequence[str] | None = None,
) -> Any:
    definition = VARIANTS[variant_id]
    params = dict(config.params or {})
    score_field = definition["score_field"]
    params.update(
        scoring={score_field: 1.0},
        directions={score_field: "high"},
        top_rank=definition["top_rank"],
        max_industry_positions=definition["max_industry_positions"],
    )
    if definition["pit_sector_cap"]:
        params["industry_by_symbol"] = _no_op_industry_map(
            symbols if symbols is not None else config.symbols or ()
        )
    else:
        params["industry_by_symbol"] = dict(params.get("industry_by_symbol") or {})
        if not params["industry_by_symbol"]:
            raise ValueError("R802 R714 control lacks its original industry cap mapping")
    updated = replace(
        config,
        start=WINDOWS[window]["start"],
        end=WINDOWS[window]["end"],
        params=params,
        max_positions=definition["max_positions"],
        max_exposure_pct=1.0,
        hs300=False,
        stamp_tax_schedule=None,
    )
    updated = _disable_null_share_cap_filters(updated)
    if cost == "2x" and definition["role"] == "candidate":
        return updated
    return updated


def _load_fixed_reference_grid(
    root: Path,
) -> tuple[Any, dict[tuple[str, str, str], Any], dict[str, Any]]:
    """Restore the 24 frozen R714/R775 configs and prepare 7 reference calendar matrices."""
    import r804_replay as replay
    import research_factor_increment_p5 as p5
    import research_r804_execution_macro_impact as design
    from app.backtest.strategy import StrategyBacktestConfig

    r630_payload = json.loads(
        (
            root
            / "data/factor_research/research/r630_fixed_current_universe_evaluation_result.json"
        ).read_bytes()
    )
    fixed_symbols = list(r630_payload["metrics"]["universe"]["selected_symbols"])
    if len(fixed_symbols) != 283:
        raise ValueError("R630 frozen 283-symbol list changed")

    _, r714_prereg, _ = design._source_prereg(root, "r714_financial_correction_replay")
    _, r775_prereg, _ = design._source_prereg(root, "r775_r769_r768_blend")
    r714_res_path = (
        root / "data/factor_research/research/r714_financial_correction_replay_result.json"
    )
    r775_res_path = root / "data/factor_research/research/r775_r769_r768_blend_result.json"
    design.r714.r710.runtime.verify_sidecar(r714_res_path)
    design.r714.r710.runtime.verify_sidecar(r775_res_path)
    rows = [
        *design._study_rows(
            r714_prereg, json.loads(r714_res_path.read_bytes()), variant=CONTROL_SCORE
        ),
        *design._study_rows(
            r775_prereg, json.loads(r775_res_path.read_bytes()), variant=R775_SOURCE_SCORE
        ),
    ]
    service = p5.portfolio._service()
    configs: dict[tuple[str, str, str], Any] = {}
    fixed_matrices: dict[str, Any] = {}
    for row in rows:
        expected = row["old_replay_binding"]
        manifest_path = root / "data/backtest_runs" / f"{expected['run_id']}.json"
        replay.verify_frozen_manifest(manifest_path, expected["manifest_sha256"])
        manifest = json.loads(manifest_path.read_bytes())
        raw_cfg = manifest["config"]
        cfg = StrategyBacktestConfig(
            **{
                k: date.fromisoformat(raw_cfg[k]) if k in ("start", "end") else raw_cfg[k]
                for k in StrategyBacktestConfig.__dataclass_fields__
                if k in raw_cfg
            }
        )
        if (
            manifest["run_id"] != expected["run_id"]
            or cfg.hs300
            or list(cfg.symbols or ()) != fixed_symbols
        ):
            raise ValueError(f"R813 source configuration drift for {expected['run_id']}")
        field, window, cost = row["variant"], row["window"], row["cost"]
        configs[field, window, cost] = cfg
        if window not in fixed_matrices and field == CONTROL_SCORE and cost == "2x":
            fixed_matrices[window] = service.prepare_matrix_optimization([cfg])
    if len(configs) != 24 or len(fixed_matrices) != 7:
        raise ValueError("R813 incomplete fixed reference grid")
    return service, configs, fixed_matrices


@contextmanager
def _input_context(root: Path):
    """Use R802's exact assembly while pinning its alt-factor source to v9."""
    required = [
        root / V9_EXT_PATH,
        root / MEMBERSHIP_PATH,
        root / INDUSTRY_PATH,
        root / "data/financials/income/part.parquet",
        root / "data/financials/balance_sheet/part.parquet",
        root / "data/research/r797_membership_price_supplement/part.parquet",
    ]
    missing = [path for path in required if not path.exists()]
    if missing:
        raise FileNotFoundError("R813 required inputs missing: " + ", ".join(map(str, missing)))

    import r802_dynamic_inputs as dyn
    preflight = importlib.import_module("preflight_r802_dynamic_membership")
    ext_data = importlib.import_module("app.factor_research.extended_parameter_data")
    fixed_inputs = _load_fixed_reference_grid(root)
    original_path = preflight.EXT_PATH
    original_loader = ext_data.versioned_ext_factor_dataset_root

    def selected_dataset(data_dir: Path, *, dataset_id: str | None = None) -> Path | None:
        selected = V9_DATASET_ID if dataset_id is None else dataset_id
        if selected != V9_DATASET_ID:
            return original_loader(data_dir, dataset_id=dataset_id)
        path = Path(data_dir) / "ext_data" / V9_DATASET_ID / "timeseries"
        return path if any(path.glob("date=*/part.parquet")) else None

    try:
        preflight.EXT_PATH = V9_EXT_PATH
        ext_data.versioned_ext_factor_dataset_root = selected_dataset
        yield fixed_inputs, dyn.build_inputs(root)
    finally:
        preflight.EXT_PATH = original_path
        ext_data.versioned_ext_factor_dataset_root = original_loader


def _study_inputs(root: Path) -> PreparedStudy:
    with _input_context(root) as (fixed_inputs, inputs):
        service, old_configs, fixed_matrices = fixed_inputs
    industry_path = root / INDUSTRY_PATH
    industry_history = pl.read_parquet(industry_path)
    pit_member_industries = join_pit_industry(inputs.membership, industry_history)
    score_frames = _score_input_frames(inputs, pit_member_industries, root)
    if len(inputs.membership["symbol"].unique()) != 422:
        raise ValueError("R813 requires the exact 422-symbol R802 historical member union")

    configs: dict[tuple[str, str, str], Any] = {}
    matrices: dict[tuple[str, str, str], Any] = {}
    masks: dict[str, np.ndarray] = {}
    pit_axes: dict[str, np.ndarray] = {}
    previews: dict[str, dict[str, Any]] = {}
    control_field = "static13_cq"
    source_fields = {variant_id: control_field for variant_id in VARIANTS}
    ref_matrices: dict[str, Any] = {}
    variant_inputs: dict[str, Any] = {}
    for variant_id, frame in score_frames.items():
        variant_inputs[variant_id] = replace(inputs, scores=frame)

    import research_r630_fixed_current_universe_evaluation as r630
    from r802_dynamic_inputs import membership_mask, prepare_dynamic
    from research_r802_dynamic_membership import check_market

    for window in WINDOWS:
        source_field = control_field
        base = old_configs.get((source_field, window, "2x"))
        if base is None:
            raise ValueError(f"R804C source configuration is missing for window {window}")
        seed_config = _disable_null_share_cap_filters(
            replace(base, start=WINDOWS[window]["start"], end=WINDOWS[window]["end"])
        )
        ref_matrices[window] = fixed_matrices[window]
        reference = ref_matrices[window]
        _, calendar_matrix = prepare_dynamic(
            service,
            seed_config,
            variant_inputs["dyn_v9_r714_global_p10_c3"],
            calendar=reference,
        )
        date_values = calendar_matrix.market_data.timestamp_labels
        symbol_values = calendar_matrix.market_data.symbols
        masks[window] = membership_mask(date_values, symbol_values, inputs.membership)
        window_mask = masks[window][
            calendar_matrix.start_id : calendar_matrix.stop_id
        ]
        if not np.all(window_mask.sum(axis=1) == 300):
            raise ValueError(f"R813 daily membership count drift for {window}")
        member_days = _member_day_count(masks[window], calendar_matrix)
        if window == "full" and member_days != 327900:
            raise ValueError("R813 requires exactly 327,900 full-window member-days")
        pit_axes[window] = _industry_axis(
            inputs.membership, industry_history, date_values, symbol_values
        )
        previews[window] = r630._prepared_preview(calendar_matrix)
        for variant_id, definition in VARIANTS.items():
            config_field = source_fields[variant_id]
            for cost, cost_windows in STANDARD_COST_WINDOWS.items():
                if window not in cost_windows:
                    continue
                old = old_configs.get((config_field, window, cost))
                if old is None:
                    raise ValueError(f"R804C source configuration is missing: {config_field}/{window}/{cost}")
                config = _configure_variant(
                    old, variant_id, window, cost, symbols=symbol_values
                )
                dynamic_config, item = prepare_dynamic(
                    service,
                    config,
                    variant_inputs[variant_id],
                    calendar=reference,
                )
                if tuple(item.market_data.symbols) != tuple(symbol_values):
                    raise ValueError(f"R813 dynamic symbol axis drift for {variant_id}/{window}")
                if tuple(item.market_data.timestamp_labels) != tuple(date_values):
                    raise ValueError(f"R813 dynamic date axis drift for {variant_id}/{window}")
                if service._matrix_prepare_signature(dynamic_config) != item.signature:
                    raise ValueError(f"R813 prepared signature drift for {variant_id}/{window}/{cost}")
                validate_nonmember_score_guard(
                    {definition["score_field"]: item.market_data.fields[definition["score_field"]]},
                    masks[window],
                )
                configs[variant_id, window, cost] = dynamic_config
                matrices[variant_id, window, cost] = item
            if variant_id == "dyn_v9_r714_global_p10_c3":
                check_market(
                    service,
                    configs[variant_id, window, "2x"],
                    reference.market_data,
                    matrices[variant_id, window, "2x"].market_data,
                    masks[window],
                )
    return PreparedStudy(
        service=service,
        dynamic_inputs=inputs,
        configs=configs,
        matrices=matrices,
        masks=masks,
        industries=pit_member_industries,
        pit_industry_axes=pit_axes,
        score_frames=score_frames,
        previews=previews,
        input_metadata=dict(inputs.source_info),
    )


def _assert_schema_entries(study: PreparedStudy) -> dict[str, Any]:
    import preflight_r802_signal_equivalence as axis
    from preflight_r802_signal_equivalence import _runtime
    from research_r802_dynamic_membership import FIELDS

    runtime = _runtime(ROOT)
    checked: dict[str, Any] = {}
    for variant_id, definition in VARIANTS.items():
        window = "full"
        cost = "2x"
        config = study.configs[variant_id, window, cost]
        market = study.matrices[variant_id, window, cost].market_data
        score_field = definition["score_field"]
        strategy = study.service.strategy_engine.get(config.strategy_id)
        pit_axis = study.pit_industry_axes[window] if definition["pit_sector_cap"] else None
        with _bounded_industry_member_strategy(
            strategy,
            market,
            study.dynamic_inputs.membership,
            study.masks[window],
            pit_axis,
            max_positions=definition["max_positions"],
            industry_cap=definition["max_industry_positions"],
        ):
            signals = axis.signal_matrix(
                market,
                score_field,
                config.params,
                runtime,
                strategy=strategy,
                overrides=config.overrides or {},
            )
        entries = np.asarray(signals.entry, dtype=bool)
        if int(entries.sum()) <= 0:
            raise ValueError(f"R813 schema preflight produced no entries: {variant_id}")
        if entries[~study.masks[window]].any():
            raise ValueError(f"R813 schema preflight allowed a non-member entry: {variant_id}")
        checked[variant_id] = {
            "entries": int(entries.sum()),
            "members": _member_day_count(
                study.masks[window], study.matrices[variant_id, window, cost]
            ),
            "score_field": score_field,
            "basic_filter_capital_bounds": {
                key: (config.overrides or {}).get("basic_filter", {}).get(key)
                for key in ("market_cap_min", "market_cap_max", "float_cap_min", "float_cap_max")
            },
            "pit_sector_cap": definition["pit_sector_cap"],
        }
    if tuple(FIELDS) != (CONTROL_SCORE, R775_SOURCE_SCORE):
        raise ValueError("R802 score field contract changed")
    return checked


def _prepared_matrix_binding(study: PreparedStudy) -> dict[str, Any]:
    score_binding: dict[str, dict[str, str]] = {}
    for window in WINDOWS:
        score_binding[window] = {}
        for variant_id, definition in VARIANTS.items():
            market = study.matrices[variant_id, window, "2x"].market_data
            values = np.asarray(market.fields[definition["score_field"]])
            digest = hashlib.sha256(
                str(values.dtype).encode() + str(values.shape).encode() + np.ascontiguousarray(values).tobytes()
            ).hexdigest()
            score_binding[window][variant_id] = digest
    return {
        "measured_before_any_return_run": True,
        "windows": study.previews,
        "score_binding": score_binding,
    }


def _runtime_code_binding(root: Path) -> dict[str, Any]:
    paths = {
        "backtest/engine.py": root / "backend/app/backtest/engine.py",
        "backtest/strategy.py": root / "backend/app/backtest/strategy.py",
        "backtest/matrix.py": root / "backend/app/backtest/matrix.py",
        "backtest/stats_v2.py": root / "backend/app/backtest/stats_v2.py",
        "backtest/synthetic_gbm.py": root / "backend/app/backtest/synthetic_gbm.py",
        "strategy/engine.py": root / "backend/app/strategy/engine.py",
        "strategy/scoring.py": root / "backend/app/strategy/scoring.py",
        "factor_research/evidence_guard.py": root / "backend/app/factor_research/evidence_guard.py",
        "factor_research/research_contract.py": root / "backend/app/factor_research/research_contract.py",
        "factor_research/standard_validation.py": root / "backend/app/factor_research/standard_validation.py",
        "factor_research/trial_registry.py": root / "backend/app/factor_research/trial_registry.py",
        "scripts/preflight_r802_dynamic_membership.py": root / "scripts/preflight_r802_dynamic_membership.py",
        "scripts/research_r802_dynamic_membership.py": root / "scripts/research_r802_dynamic_membership.py",
        "scripts/r802_dynamic_inputs.py": root / "scripts/r802_dynamic_inputs.py",
        "scripts/preflight_r802_member_scores.py": root / "scripts/preflight_r802_member_scores.py",
        "scripts/preflight_r802_signal_equivalence.py": root / "scripts/preflight_r802_signal_equivalence.py",
        "scripts/preflight_r803_real_inputs.py": root / "scripts/preflight_r803_real_inputs.py",
        "scripts/r804_replay.py": root / "scripts/r804_replay.py",
        "scripts/research_r630_fixed_current_universe_evaluation.py": root
        / "scripts/research_r630_fixed_current_universe_evaluation.py",
        "scripts/research_r554_industry_neutral_confirmation.py": root
        / "scripts/research_r554_industry_neutral_confirmation.py",
        "scripts/research_r714_financial_correction_replay.py": root
        / "scripts/research_r714_financial_correction_replay.py",
        "scripts/research_r775_r769_r768_blend.py": root
        / "scripts/research_r775_r769_r768_blend.py",
        "scripts/research_r798_hs300_total_return_official.py": root
        / "scripts/research_r798_hs300_total_return_official.py",
        "scripts/research_r804_execution_macro_impact.py": root
        / "scripts/research_r804_execution_macro_impact.py",
        "scripts/research_r804c_conditional_impact.py": root
        / "scripts/research_r804c_conditional_impact.py",
        "scripts/research_factor_increment_p5.py": root
        / "scripts/research_factor_increment_p5.py",
        "packages/tivelo-backtest/src/tivelo_backtest/legacy/simulator.py": root
        / "packages/tivelo-backtest/src/tivelo_backtest/legacy/simulator.py",
    }
    files = {name: sha256_file(path) for name, path in paths.items()}
    return {"files": files, "code_sha256": _sha256_bytes(_canonical_json(files))}


def _input_hashes(root: Path, study: PreparedStudy) -> dict[str, str]:
    hashes: dict[str, str] = {}
    for name, window in WINDOWS.items():
        tree_start = max(START, window["start"] - timedelta(days=KLINE_WARMUP_DAYS))
        hashes[f"kline_tree_{name}"] = kline_tree_hash(
            root, start=tree_start, end=window["end"]
        )
    source_paths = [
        root / MEMBERSHIP_PATH,
        root / INDUSTRY_PATH,
        root / "data/financials/income/part.parquet",
        root / "data/financials/balance_sheet/part.parquet",
        root / "data/research/r797_membership_price_supplement/part.parquet",
        root / OFFICIAL_SNAPSHOT_PATH,
        root / "data/factor_research/research/r714_financial_correction_replay_preregistration.json",
        root / "data/factor_research/research/r714_financial_correction_replay_preregistration.json.sha256",
        root / "data/factor_research/research/r714_financial_correction_replay_result.json",
        root / "data/factor_research/research/r714_financial_correction_replay_result.json.sha256",
        root / "data/factor_research/research/r775_r769_r768_blend_preregistration.json",
        root / "data/factor_research/research/r775_r769_r768_blend_preregistration.json.sha256",
        root / "data/factor_research/research/r775_r769_r768_blend_result.json",
        root / "data/factor_research/research/r775_r769_r768_blend_result.json.sha256",
    ]
    hashes.update(
        {path.relative_to(root).as_posix().replace("/", "_"): sha256_file(path) for path in source_paths}
    )
    ext_paths = sorted((root / V9_EXT_PATH).glob("date=*/part.parquet"))
    if not ext_paths:
        raise FileNotFoundError(f"R813 v9 factor partitions missing: {root / V9_EXT_PATH}")
    hashes["r802_v9_factor_tree"] = _tree_digest(root, ext_paths)
    hashes["r802_dynamic_inputs_code"] = sha256_file(root / "scripts/r802_dynamic_inputs.py")
    hashes["r802_member_score_preflight_code"] = sha256_file(
        root / "scripts/preflight_r802_member_scores.py"
    )
    hashes["r802_signal_preflight_code"] = sha256_file(
        root / "scripts/preflight_r802_signal_equivalence.py"
    )
    hashes["r802_input_source_metadata"] = _sha256_bytes(_canonical_json(study.input_metadata))
    runtime = _runtime_code_binding(root)
    hashes["runtime_code_sha256"] = runtime["code_sha256"]
    hashes.update(
        {
            "runtime_" + path.removesuffix(".py").replace("/", "_") + "_py": digest
            for path, digest in runtime["files"].items()
            if path.startswith("backtest/") or path.startswith("strategy/")
        }
    )
    return hashes


def preregistration_payload(
    root: Path,
    *,
    input_hashes: dict[str, str],
    prepared_matrix: dict[str, Any],
    created_at: datetime | None = None,
) -> dict[str, Any]:
    runtime = _runtime_code_binding(root)
    windows = {
        name: {key: value.isoformat() for key, value in bounds.items()}
        for name, bounds in WINDOWS.items()
    }
    params = {
        "trial_family_id": TRIAL_FAMILY_ID,
        "portfolio_binding_required": True,
        "windows": windows,
        "standard_validation": {
            "suite_version": "v1",
            "gbm": {
                "required": True,
                "path_count": GBM_PATH_COUNT,
                "scenarios": list(("neutral", "bull", "bear", "high_volatility")),
                "betas": list(GBM_BETAS),
                "cost_multipliers": list(GBM_COSTS),
                "evaluation_days": GBM_EVALUATION_DAYS,
                "benchmark": "same_path_equal_weight_buy_and_hold",
            },
            "parameter_mc": {
                "required": False,
                "status": "not_applicable",
                "reason": "four structural variants and their cost grid are fixed before returns; no parameter selection.",
            },
        },
        "run_plan": run_plan(),
        "planned_execution_count": 52,
        "standard_execution_count": 48,
        "statutory_stamp_tax_execution_count": 4,
        "variants": VARIANTS,
        "prepared_matrix_binding": prepared_matrix,
        "runtime_code_binding": runtime,
        "input_source": {
            "historical_member_source": MEMBERSHIP_PATH,
            "member_symbols": 422,
            "full_member_days": 327900,
            "factor_dataset": V9_EXT_PATH,
            "pit_industry_source": INDUSTRY_PATH,
            "pit_join": "effective_date <= date, join_asof(strategy='backward') by symbol",
            "asset_turnover_inputs": [
                "data/financials/income/part.parquet",
                "data/financials/balance_sheet/part.parquet",
            ],
            "asset_turnover_method": "R787 TTM single-quarter revenue / mean current and lag-four total assets, strict-past effective date",
            "asset_turnover_excluded_pit_industries": ["银行", "非银金融", "48", "49"],
            "score_transforms": {
                "dyn_v9_r714_global_pit_p15_c2": "daily active-member static13_cq percentile, 0-100",
                "dyn_v9_r714_half_neutral_pit_p15_c2": "50% global member percentile + 50% PIT-industry percentile; industry groups under 3 finite rows fall back to global",
                "dyn_v9_r714_at_half_neutral_pit_p15_c2": "R787 high asset-turnover rank mixed into static13_cq at 0.05, then the same 50/50 half-neutral transform",
            },
        },
        "portfolio_construction": {
            "control": "raw v9 static13_cq; top_rank=20; max_positions=10; max_industry_positions=3; R802 control industry_by_symbol retained",
            "candidate_global_pit": "daily active-member static13_cq percentile; top_rank=30; max_positions=15; PIT daily industry cap=2",
            "candidate_half_neutral": "50/50 global and PIT-industry static13_cq percentiles; top_rank=30; max_positions=15; PIT daily industry cap=2",
            "candidate_asset_turnover": "R787 asset_turnover_ttm high rank at weight 0.05, then the same 50/50 half-neutral transform; top_rank=30; max_positions=15; PIT daily industry cap=2",
            "small_group_fallback": "daily cross-sectional percentile when the PIT industry has fewer than three finite member scores or the PIT label is null",
            "no_new_alpha": True,
            "capital_filter": "market_cap and float_cap bounds are None because R802 historical share fields are NaN",
            "member_removal_exit": "r802_member_removed at next executable open, pending through gaps",
        },
        "stamp_tax": {
            "flat_cost_grid": ["2x", "3x", "5x"],
            "statutory_schedule": "ashare_statutory",
            "statutory_runs": "full-window 2x for each variant; 4 runs, not a new cost dimension",
        },
    }
    parameters = params
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": "Does half-neutral PIT-industry scoring and a small strict-past asset-turnover contribution improve R714 portfolio construction without replacing its global factor signal?",
        "hypothesis": "A fixed 50/50 blend preserves half of global static13_cq cross-sector spread while neutralizing half within PIT industries; a fixed 0.05 R787 asset-turnover rank may add a small within-sector efficiency tilt without future data.",
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": sha256_file(root / RUNNER),
        "data_source": "project",
        "input_hashes": input_hashes,
        "parameters": parameters,
        "sample": {
            "start": START.isoformat(),
            "end": END.isoformat(),
            "historical_symbols": 422,
            "daily_members": 300,
            "full_member_days": 327900,
            "windows": windows,
        },
        "execution": {
            "matching": "open_t+1",
            "cost_multiplier": 2,
            "cost_stress_multiplier": 3,
            "cost_warning_multiplier": 5,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "gates": {
            "planned_execution_count": 52,
            "standard_cells": 48,
            "statutory_stamp_tax_runs": 4,
            "active_version": None,
            "benchmark": ["000300.SH price_index_excess", "H00300 official_total_return"],
            "known_limits": KNOWN_LIMITS,
        },
        "falsification_checks": [
            "exact_422_symbol_R802_dynamic_membership_and_327900_full_member_days",
            "v9_PIT_factor_inputs_are_shared_by_all_four_variants",
            "half_neutral_score_is_exactly_one_half_global_and_one_half_within_PIT_industry_percentile",
            "R787_asset_turnover_uses_four_consecutive_single_quarter_revenues_and_lag_four_assets",
            "asset_turnover_has_strict_past_announcement_effective_dates_and_financial_sector_exclusion",
            "PIT_industry_asof_never_uses_effective_date_after_signal_date",
            "small_or_null_industry_groups_fall_back_to_daily_cross_sectional_rank",
            "finite_nonmember_scores_and_nonmember_entries_are_rejected",
            "r802_member_removed_exit_is_preserved_by_sector_cap_wrapper",
            "entries_are_positive_for_all_four_variants_after_null_capital_filter_override",
            "48_standard_runs_and_four_full_2x_statutory_tax_runs_are_exact",
            "all_runs_use_run_with_evidence_and_saved_manifest_sha256",
            "price_index_and_official_H00300_metrics_are_reported_for_every_run",
            "GBM_100_paths_four_scenarios_two_betas_three_costs_and_deterministic_replay",
        ],
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
        "created_at": (created_at or datetime.now(UTC)).isoformat(timespec="seconds"),
    }


def validate_preregistration_payload(payload: dict[str, Any]):
    from app.factor_research.research_contract import ResearchPreregistration

    prereg = ResearchPreregistration.model_validate(payload)
    if prereg.research_id != RESEARCH_ID or prereg.research_type != RESEARCH_TYPE:
        raise ValueError("R813 preregistration identity mismatch")
    if prereg.parameters.get("trial_family_id") != TRIAL_FAMILY_ID:
        raise ValueError("R813 preregistration trial family mismatch")
    if prereg.parameters.get("portfolio_binding_required") is not True:
        raise ValueError("R813 portfolio binding is required")
    if len(prereg.parameters.get("run_plan", [])) != 52:
        raise ValueError("R813 preregistration run plan is incomplete")
    return prereg


def _verify_sidecar(path: Path) -> str:
    sidecar = Path(str(path) + ".sha256")
    if not path.is_file() or not sidecar.is_file():
        raise FileNotFoundError(f"missing R813 preregistration or sidecar: {path}")
    parts = sidecar.read_text(encoding="ascii").strip().split()
    digest = sha256_file(path)
    if len(parts) != 2 or parts != [digest, path.name]:
        raise ValueError(f"R813 preregistration sidecar mismatch: {path}")
    return digest


def verify_git_push(
    root: Path = ROOT,
    *,
    prereg_path: Path = PREREG,
    git: Callable[..., bytes] = subprocess.check_output,
) -> str:
    root = Path(root).resolve()
    prereg_path = Path(prereg_path).resolve()
    relative = prereg_path.relative_to(root).as_posix()
    head = git(["git", "rev-parse", "HEAD"], cwd=root).decode().strip()
    remote = git(["git", "ls-remote", "origin", "refs/heads/main"], cwd=root).decode().split()
    if not head or remote[:1] != [head]:
        raise ValueError("HEAD does not equal origin/main")
    if git(["git", "show", f"HEAD:{relative}"], cwd=root) != prereg_path.read_bytes():
        raise ValueError("R813 preregistration differs from HEAD")
    sidecar = Path(str(prereg_path) + ".sha256")
    if git(["git", "show", f"HEAD:{relative}.sha256"], cwd=root) != sidecar.read_bytes():
        raise ValueError("R813 preregistration sidecar differs from HEAD")
    return head


def verify_frozen_preregistration(
    path: Path = PREREG,
    *,
    verify_git_push_fn: Callable[[], str] | None = None,
) -> tuple[dict[str, Any], str, str | None]:
    from app.factor_research.research_contract import ResearchPreregistration

    path = Path(path)
    digest = _verify_sidecar(path)
    raw = path.read_bytes()
    prereg = validate_preregistration_payload(ResearchPreregistration.model_validate_json(raw).model_dump(mode="json"))
    if prereg.runner_sha256 != sha256_file(ROOT / RUNNER):
        raise ValueError("R813 runner hash differs from preregistration")
    head = (verify_git_push_fn or verify_git_push)()
    return prereg.model_dump(mode="json"), digest, head


def _write_immutable(path: Path, raw: bytes) -> None:
    sidecar = Path(str(path) + ".sha256")
    if path.exists() or path.is_symlink() or sidecar.exists() or sidecar.is_symlink():
        raise FileExistsError(f"immutable R813 preregistration already exists: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.", delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    try:
        os.link(temporary, path)
        sidecar_raw = f"{_sha256_bytes(raw)}  {path.name}\n".encode("ascii")
        with sidecar.open("xb") as target:
            target.write(sidecar_raw)
            target.flush()
            os.fsync(target.fileno())
    except Exception:
        path.unlink(missing_ok=True)
        sidecar.unlink(missing_ok=True)
        raise
    finally:
        temporary.unlink(missing_ok=True)


def freeze_preregistration(study: PreparedStudy, root: Path = ROOT) -> dict[str, Any]:
    matrix_binding = _prepared_matrix_binding(study)
    hashes = _input_hashes(root, study)
    payload = preregistration_payload(
        root,
        input_hashes=hashes,
        prepared_matrix=matrix_binding,
    )
    validate_preregistration_payload(payload)
    raw = (json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()
    _write_immutable(root / RESEARCH_PREREGISTRATION, raw)
    return {"path": RESEARCH_PREREGISTRATION, "sha256": _sha256_bytes(raw)}


def _verify_current_design(study: PreparedStudy, frozen: dict[str, Any], root: Path = ROOT) -> None:
    expected = validate_preregistration_payload(
        preregistration_payload(
            root,
            input_hashes=_input_hashes(root, study),
            prepared_matrix=_prepared_matrix_binding(study),
            created_at=datetime.fromisoformat(str(frozen["created_at"])),
        )
    ).model_dump(mode="json")
    if expected != frozen:
        raise ValueError("current R813 inputs, matrix, or runtime differ from frozen preregistration")


def _curve_returns(curve: Sequence[Mapping[str, Any]]) -> dict[str, float]:
    returns: dict[str, float] = {}
    for previous, current in pairwise(curve):
        prior = float(previous["value"])
        value = float(current["value"])
        if prior > 0.0:
            returns[str(current["date"])[:10]] = value / prior - 1.0
    return returns


def _compound(values: Sequence[float]) -> float:
    if not values:
        return 0.0
    return float(np.prod(1.0 + np.asarray(values, dtype=np.float64)) - 1.0)


def _annualized(total_return: float, observations: int) -> float | None:
    if observations <= 0 or total_return <= -1.0:
        return None
    return float((1.0 + total_return) ** (252.0 / observations) - 1.0)


def _mdd(curve: Sequence[Mapping[str, Any]]) -> float | None:
    if not curve:
        return None
    values = np.asarray([float(point["value"]) for point in curve], dtype=np.float64)
    peaks = np.maximum.accumulate(values)
    drawdowns = values / peaks - 1.0
    return float(np.min(drawdowns))


def _metric_profile(
    strategy_returns: Mapping[str, float],
    benchmark_returns: Mapping[str, float],
    curve: Sequence[Mapping[str, Any]],
    *,
    start: date,
    end: date,
) -> dict[str, Any]:
    paired = [
        day
        for day in sorted(set(strategy_returns).intersection(benchmark_returns))
        if start < date.fromisoformat(day) <= end
    ]
    strategy = np.asarray([strategy_returns[day] for day in paired], dtype=np.float64)
    benchmark = np.asarray([benchmark_returns[day] for day in paired], dtype=np.float64)
    excess = strategy - benchmark
    strategy_total = _compound(strategy.tolist())
    benchmark_total = _compound(benchmark.tolist())
    annual_strategy = _annualized(strategy_total, len(paired))
    annual_benchmark = _annualized(benchmark_total, len(paired))
    annual_excess = (
        annual_strategy - annual_benchmark
        if annual_strategy is not None and annual_benchmark is not None
        else None
    )
    strategy_std = float(np.std(strategy, ddof=1)) if len(strategy) > 1 else 0.0
    excess_std = float(np.std(excess, ddof=1)) if len(excess) > 1 else 0.0
    downside = np.minimum(strategy, 0.0)
    downside_rms = float(np.sqrt(np.mean(np.square(downside)))) if len(downside) else 0.0
    sharpe = float(np.mean(strategy) / strategy_std * math.sqrt(252)) if strategy_std else None
    information = float(np.mean(excess) / excess_std * math.sqrt(252)) if excess_std else None
    sortino = float(np.mean(strategy) / downside_rms * math.sqrt(252)) if downside_rms else None
    start_anchor = [
        point for point in curve if date.fromisoformat(str(point["date"])[:10]) <= start
    ]
    period_points = [
        point
        for point in curve
        if start < date.fromisoformat(str(point["date"])[:10]) <= end
    ]
    if start_anchor:
        period_points.insert(0, start_anchor[-1])
    max_drawdown = _mdd(period_points)
    calmar = (
        float(annual_strategy / abs(max_drawdown))
        if annual_strategy is not None and max_drawdown not in (None, 0.0)
        else None
    )
    variance = float(np.var(benchmark, ddof=1)) if len(benchmark) > 1 else 0.0
    beta = (
        float(np.cov(strategy, benchmark, ddof=1)[0, 1] / variance)
        if variance > 0.0
        else None
    )
    tracking_error = excess_std * math.sqrt(252) if len(excess) > 1 else None

    def capture(up: bool) -> float | None:
        selection = benchmark > 0.0 if up else benchmark < 0.0
        if not selection.any():
            return None
        strategy_leg = _compound(strategy[selection].tolist())
        benchmark_leg = _compound(benchmark[selection].tolist())
        return strategy_leg / benchmark_leg if abs(benchmark_leg) > 1e-12 else None

    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "observations": len(paired),
        "total_return": strategy_total,
        "benchmark_return": benchmark_total,
        "total_excess": strategy_total - benchmark_total,
        "annualized_return": annual_strategy,
        "annualized_benchmark_return": annual_benchmark,
        "annualized_excess": annual_excess,
        "sharpe": sharpe,
        "excess_sharpe": information,
        "sortino": sortino,
        "calmar": calmar,
        "max_drawdown": max_drawdown,
        "realized_beta": beta,
        "tracking_error": tracking_error,
        "upside_capture": capture(True),
        "downside_capture": capture(False),
    }


def _period_metrics(
    curve: Sequence[Mapping[str, Any]],
    price_returns: Mapping[str, float],
    official_returns: Mapping[str, float],
    *,
    start: date,
    end: date,
) -> dict[str, Any]:
    strategy_returns = _curve_returns(curve)
    return {
        "price_index": _metric_profile(
            strategy_returns, price_returns, curve, start=start, end=end
        ),
        "official_total_return": _metric_profile(
            strategy_returns, official_returns, curve, start=start, end=end
        ),
    }


def _oos_metrics(
    curve: Sequence[Mapping[str, Any]],
    price_returns: Mapping[str, float],
    official_returns: Mapping[str, float],
) -> dict[str, Any]:
    return {
        "combined_2025_01_01_to_2026_11_05": _period_metrics(
            curve, price_returns, official_returns, start=OOS_START - timedelta(days=1), end=END
        ),
        "validation_2025_01_01_to_2025_10_13": _period_metrics(
            curve,
            price_returns,
            official_returns,
            start=OOS_START - timedelta(days=1),
            end=OOS_VALIDATION_END,
        ),
        "recent_2025_10_14_to_2026_11_05": _period_metrics(
            curve,
            price_returns,
            official_returns,
            start=OOS_RECENT_START - timedelta(days=1),
            end=END,
        ),
    }


def _newey_west_p_value(excess: Sequence[float]) -> float:
    from app.backtest import stats_v2

    if len(excess) < 3:
        return 1.0
    result = stats_v2.newey_west_t(list(excess), lag=20)
    if result is None:
        return 1.0
    t_stat, _mean, _standard_error = result
    return float(np.clip(1.0 - NormalDist().cdf(t_stat), 0.0, 1.0))


def _build_gbm_score_matrix(
    frame: pl.DataFrame,
    *,
    field: str,
    symbols: Sequence[str],
    dates: Sequence[date],
) -> np.ndarray:
    selected = frame.filter(
        pl.col("symbol").is_in(list(symbols)) & pl.col("date").is_in(list(dates))
    ).select("symbol", "date", pl.col(field).cast(pl.Float64, strict=False))
    if selected.select(pl.struct("symbol", "date").is_duplicated().any()).item():
        raise ValueError("duplicate GBM score keys")
    lookup = {
        (str(row["symbol"]), row["date"]): float(row[field])
        for row in selected.iter_rows(named=True)
        if row[field] is not None and math.isfinite(float(row[field]))
    }
    matrix = np.full((len(dates), len(symbols)), 50.0, dtype=np.float32)
    for time_id, day in enumerate(dates):
        finite = [lookup[(symbol, day)] for symbol in symbols if (symbol, day) in lookup]
        if not finite:
            continue
        values = np.asarray([lookup.get((symbol, day), np.nan) for symbol in symbols], dtype=np.float64)
        valid = np.isfinite(values)
        ranks = np.zeros(len(symbols), dtype=np.float64)
        order = np.argsort(values[valid], kind="stable")
        selected_indices = np.flatnonzero(valid)[order]
        if len(selected_indices) == 1:
            ranks[selected_indices[0]] = 100.0
        else:
            for rank_id, symbol_index in enumerate(selected_indices, start=1):
                ranks[symbol_index] = 100.0 * rank_id / len(selected_indices)
        matrix[time_id, valid] = ranks[valid].astype(np.float32)
    return matrix


def _run_gbm_variant(
    frame: pl.DataFrame,
    *,
    score_field: str,
    symbols: Sequence[str],
    dates: Sequence[date],
    industry_by_symbol: Mapping[str, str],
    max_positions: int,
    top_rank: int,
    industry_cap: int,
) -> dict[str, Any]:
    from app.backtest import synthetic_gbm as gbm
    from app.factor_research.standard_validation import summarize_gbm_paths

    score_matrix = _build_gbm_score_matrix(
        frame, field=score_field, symbols=symbols, dates=dates
    )
    paths: list[dict[str, Any]] = []
    deterministic_reference: dict[str, Any] | None = None
    deterministic_replay = True
    for path_id in range(GBM_PATH_COUNT):
        observations: list[dict[str, Any]] = []
        for scenario_id in gbm.SCENARIOS:
            for beta in GBM_BETAS:
                result = gbm.run_fixed_score_path(
                    gbm.SyntheticPathSpec(scenario_id, beta, path_id, master_seed=GBM_MASTER_SEED),
                    scores=score_matrix,
                    score_name=f"r813_{score_field}",
                    asset_count=len(symbols),
                    warmup_days=gbm.WARMUP_DAYS,
                    evaluation_days=GBM_EVALUATION_DAYS,
                    max_positions=max_positions,
                    max_hold_days=MAX_HOLD_DAYS,
                    top_rank=top_rank,
                    industry_cap=industry_cap,
                    stop_loss_pct=-0.12,
                    cost_multipliers=GBM_COSTS,
                    symbols=symbols,
                    industries=industry_by_symbol,
                    dates=dates,
                )
                observations.extend(result["observations"])
                if scenario_id == "neutral" and beta == 0.0 and path_id == 0:
                    if deterministic_reference is None:
                        deterministic_reference = result
                    else:
                        deterministic_replay = (
                            deterministic_reference["realized"]["close_sha256"]
                            == result["realized"]["close_sha256"]
                            and deterministic_reference["observations"] == result["observations"]
                        )
        paths.append({"path_id": path_id, "observations": observations})
    if deterministic_reference is None:
        raise ValueError("GBM deterministic reference path was not generated")
    replay = gbm.run_fixed_score_path(
        gbm.SyntheticPathSpec("neutral", 0.0, 0, master_seed=GBM_MASTER_SEED),
        scores=score_matrix,
        score_name=f"r813_{score_field}",
        asset_count=len(symbols),
        warmup_days=gbm.WARMUP_DAYS,
        evaluation_days=GBM_EVALUATION_DAYS,
        max_positions=max_positions,
        max_hold_days=MAX_HOLD_DAYS,
        top_rank=top_rank,
        industry_cap=industry_cap,
        stop_loss_pct=-0.12,
        cost_multipliers=GBM_COSTS,
        symbols=symbols,
        industries=industry_by_symbol,
        dates=dates,
    )
    deterministic_replay = (
        deterministic_replay
        and deterministic_reference["realized"]["close_sha256"]
        == replay["realized"]["close_sha256"]
        and deterministic_reference["observations"] == replay["observations"]
    )
    summary = summarize_gbm_paths(
        paths,
        path_count=GBM_PATH_COUNT,
        scenarios=set(gbm.SCENARIOS),
        costs=GBM_COSTS,
        deterministic_replay=deterministic_replay,
    )
    return {
        "summary": summary,
        "path_observations_sha256": _sha256_bytes(_canonical_json(paths)),
        "scenario_parameters": {
            key: {
                "annual_drift": scenario.annual_drift,
                "annual_volatility": scenario.annual_volatility,
            }
            for key, scenario in gbm.SCENARIOS.items()
        },
        "betas": list(GBM_BETAS),
        "cost_multipliers": list(GBM_COSTS),
        "path_count": GBM_PATH_COUNT,
        "evaluation_days": GBM_EVALUATION_DAYS,
        "portfolio": {
            "max_positions": max_positions,
            "top_rank": top_rank,
            "industry_cap": industry_cap,
        },
    }


def _run_gbm_validation(study: PreparedStudy) -> tuple[dict[str, Any], list[tuple[str, bytes]]]:
    from app.factor_research.standard_validation import (
        build_standard_validation_receipt,
        check_standard_validation_constraints,
        plot_gbm_constraints,
        plot_gbm_distribution,
    )

    selected_dates = sorted(
        day
        for day in study.dynamic_inputs.membership["date"].unique().to_list()
        if GBM_START <= day <= END
    )[:GBM_EVALUATION_DAYS]
    if len(selected_dates) != GBM_EVALUATION_DAYS:
        raise ValueError(f"R813 GBM needs {GBM_EVALUATION_DAYS} input dates from 2024-01-02 onward")
    primary_variant = "dyn_v9_r714_half_neutral_pit_p15_c2"
    primary_field = VARIANTS[primary_variant]["score_field"]
    coverage = (
        study.score_frames[primary_variant]
        .filter(pl.col("date").is_in(selected_dates))
        .group_by("symbol")
        .agg(pl.col(primary_field).is_finite().fill_null(False).sum().alias("valid_days"))
        .sort(["valid_days", "symbol"], descending=[True, False])
    )
    symbols = tuple(coverage["symbol"].to_list()[:GBM_ASSET_COUNT])
    if len(symbols) != GBM_ASSET_COUNT:
        raise ValueError(f"R813 GBM needs {GBM_ASSET_COUNT} representative member symbols")
    pit_latest = (
        study.industries.filter(pl.col("date") == pl.col("date").max())
        .sort("symbol")
        .select("symbol", "industry_pit")
    )
    latest = {str(symbol): str(industry) for symbol, industry in pit_latest.iter_rows() if industry}
    industry_by_symbol = {
        symbol: latest.get(symbol, f"__UNKNOWN__:{symbol}") for symbol in symbols
    }
    gbm_variants: dict[str, Any] = {}
    for variant_id in (primary_variant,):
        definition = VARIANTS[variant_id]
        frame = study.score_frames[variant_id]
        field = definition["score_field"]
        gbm_variants[variant_id] = _run_gbm_variant(
            frame,
            score_field=field,
            symbols=symbols,
            dates=selected_dates,
            industry_by_symbol=industry_by_symbol,
            max_positions=definition["max_positions"],
            top_rank=definition["top_rank"],
            industry_cap=definition["max_industry_positions"],
        )
        errors = gbm_variants[variant_id]["summary"]["constraints"]["errors"]
        if errors:
            raise RuntimeError(f"R813 GBM constraints failed for {variant_id}: {errors}")
    primary = gbm_variants[primary_variant]["summary"]
    with tempfile.TemporaryDirectory(prefix="r812_gbm_") as temporary:
        directory = Path(temporary)
        distribution = plot_gbm_distribution(
            primary["summary"], directory / f"{PREFIX}_gbm_distribution.png"
        )
        constraints = plot_gbm_constraints(
            primary["cost_summary"], directory / f"{PREFIX}_gbm_constraints.png"
        )
        attachments = [
            (distribution.name, distribution.read_bytes()),
            (constraints.name, constraints.read_bytes()),
        ]
        artifacts = [
            {
                "kind": "gbm_distribution",
                "path": distribution.name,
                "sha256": sha256_file(distribution),
            },
            {
                "kind": "gbm_constraints",
                "path": constraints.name,
                "sha256": sha256_file(constraints),
            },
        ]
        receipt = build_standard_validation_receipt(
            primary,
            {
                "status": "not_applicable",
                "reason": "R813 contains four preregistered structural variants and a fixed cost ladder; no parameter selection.",
            },
            artifacts=artifacts,
        )
        checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
        if not checked["pass"]:
            raise RuntimeError(f"R813 standard validation failed: {checked['errors']}")
    return {"primary_variant": primary_variant, "variants": gbm_variants, "receipt": receipt}, attachments


def prepare_formal_run_configs(
    study: PreparedStudy,
) -> tuple[dict[str, Any], dict[tuple[str, str, str], Any]]:
    prepared: dict[tuple[str, str, str], Any] = {}
    configs: dict[str, Any] = {}
    for variant_id in VARIANTS:
        for window in WINDOWS:
            for cost, cost_windows in STANDARD_COST_WINDOWS.items():
                if window not in cost_windows:
                    continue
                base = study.configs.get((variant_id, window, cost))
                if base is None:
                    raise ValueError(f"R813 configured matrix missing {variant_id}/{window}/{cost}")
                config = _configure_variant(base, variant_id, window, cost)
                prepared[variant_id, window, cost] = study.matrices[variant_id, window, cost]
                if study.service._matrix_prepare_signature(config) != prepared[variant_id, window, cost].signature:
                    raise ValueError(f"R813 prepared signature mismatch: {variant_id}/{window}/{cost}")
                configs[f"{variant_id}/{window}/{cost}/flat"] = config
        statutory_key = f"{variant_id}/full/2x/ashare_statutory"
        flat = configs[f"{variant_id}/full/2x/flat"]
        statutory = replace(flat, stamp_tax_schedule="ashare_statutory")
        configs[statutory_key] = statutory
        if study.service._matrix_prepare_signature(statutory) != prepared[variant_id, "full", "2x"].signature:
            raise ValueError(f"R813 statutory prepared signature mismatch: {variant_id}/full/2x")
    return configs, prepared


def _run_formal_backtests(study: PreparedStudy, frozen: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    from app.factor_research.evidence_guard import require_formal_evidence
    from tivelo_backtest.legacy import simulator

    if type(study.service.engine._execution()) is not simulator.LegacySimulator:
        raise ValueError("R813 formal run requires the project LegacySimulator execution path")
    configs, prepared = prepare_formal_run_configs(study)
    outputs: list[dict[str, Any]] = []
    internal: dict[str, Any] = {}
    plan = frozen["parameters"]["run_plan"]
    for index, row in enumerate(plan, start=1):
        variant_id = row["variant"]
        window = row["window"]
        run_key = row["run_key"]
        config = configs[run_key]
        matrix = prepared[variant_id, window, row["cost"]]
        definition = VARIANTS[variant_id]
        strategy = study.service.strategy_engine.get(config.strategy_id)
        pit_axis = study.pit_industry_axes[window] if definition["pit_sector_cap"] else None
        label = f"R813:{run_key}"
        with _bounded_industry_member_strategy(
            strategy,
            matrix.market_data,
            study.dynamic_inputs.membership,
            study.masks[window],
            pit_axis,
            max_positions=definition["max_positions"],
            industry_cap=definition["max_industry_positions"],
        ):
            result = study.service.run_with_evidence(config, prepared=matrix)
        evidence = require_formal_evidence(result, label=label, data_dir=ROOT / "data")
        if result.error:
            raise RuntimeError(f"{label}: {result.error}")
        manifest_path = ROOT / "data" / evidence["formal_status"]["manifest_path"]
        manifest_sha256 = sha256_file(manifest_path)
        if manifest_sha256 != evidence["formal_status"]["manifest_sha256"]:
            raise ValueError(f"{label}: backtest manifest sha256 mismatch")
        curve = [dict(point) for point in result.equity_curve]
        if len(curve) < 2:
            raise ValueError(f"{label}: formal run returned no usable equity curve")
        outputs.append(
            {
                "run_key": run_key,
                "variant": variant_id,
                "window": window,
                "cost": row["cost"],
                "cost_multiplier": row["cost_multiplier"],
                "start": row["start"],
                "end": row["end"],
                "stamp_tax_schedule": row["stamp_tax_schedule"],
                "run_id": result.run_id,
                "stats": dict(result.stats),
                "trade_count": len(result.trades),
                "formal_evidence": evidence["formal_status"],
                "manifest_sha256": manifest_sha256,
            }
        )
        internal[run_key] = {"curve": curve, "stats": dict(result.stats)}
        print(f"[{index}/{len(plan)}] {run_key} {result.run_id}", flush=True)
    if len(outputs) != 52:
        raise ValueError("R813 formal execution did not return all 52 runs")
    return outputs, internal


def _measure_runs(
    rows: Sequence[dict[str, Any]],
    internal: Mapping[str, Any],
    study: PreparedStudy,
) -> dict[str, Any]:
    import research_r798_hs300_total_return_official as official
    from research_r554_industry_neutral_confirmation import _load_hs300_returns

    price_returns = _load_hs300_returns(study.service)
    snapshot = official.load_snapshot()
    if not price_returns:
        raise ValueError("000300.SH benchmark returns are empty")
    sample_curve = next(iter(internal.values()))["curve"]
    first_date = str(sample_curve[0]["date"])[:10]
    official_returns = official.official_returns(
        price_returns,
        snapshot["close_by_date"],
        first_date,
    )
    if set(official_returns) != set(price_returns):
        raise ValueError("H00300 official return calendar does not align with 000300.SH")
    for row in rows:
        run_key = row["run_key"]
        curve = internal[run_key]["curve"]
        start = date.fromisoformat(row["start"])
        end = date.fromisoformat(row["end"])
        row["benchmarks"] = _period_metrics(
            curve, price_returns, official_returns, start=start, end=end
        )
        matrix = study.matrices[row["variant"], row["window"], row["cost"]]
        row["membership"] = {
            "symbols": 422,
            "member_days": _member_day_count(study.masks[row["window"]], matrix),
            "removal_signal": "r802_member_removed",
        }
        row["selection"] = {
            "top_rank": VARIANTS[row["variant"]]["top_rank"],
            "max_positions": VARIANTS[row["variant"]]["max_positions"],
            "max_industry_positions": VARIANTS[row["variant"]]["max_industry_positions"],
            "pit_industry_cap": VARIANTS[row["variant"]]["pit_sector_cap"],
        }
    full_rows = {row["run_key"]: row for row in rows}
    for variant_id in VARIANTS:
        flat_key = f"{variant_id}/full/2x/flat"
        curve = internal[flat_key]["curve"]
        oos = _oos_metrics(curve, price_returns, official_returns)
        full_rows[flat_key]["oos_2025_2026"] = oos
        stat_key = f"{variant_id}/full/2x/ashare_statutory"
        flat_metrics = full_rows[flat_key]["benchmarks"]
        statutory_metrics = full_rows[stat_key]["benchmarks"]
        flat_total = flat_metrics["official_total_return"]["total_return"]
        statutory_total = statutory_metrics["official_total_return"]["total_return"]
        flat_annual = flat_metrics["official_total_return"]["annualized_return"]
        statutory_annual = statutory_metrics["official_total_return"]["annualized_return"]
        full_rows[flat_key]["statutory_stamp_tax_delta"] = {
            "schedule": "ashare_statutory",
            "flat_run_key": flat_key,
            "statutory_run_key": stat_key,
            "net_return_delta": statutory_total - flat_total,
            "annualized_net_return_delta": (
                statutory_annual - flat_annual
                if statutory_annual is not None and flat_annual is not None
                else None
            ),
        }
    p_values = {}
    for variant_id, definition in VARIANTS.items():
        if definition["role"] != "candidate":
            continue
        key = f"{variant_id}/full/2x/flat"
        strategy_returns = _curve_returns(internal[key]["curve"])
        days = sorted(set(strategy_returns).intersection(official_returns))
        p_values[variant_id] = _newey_west_p_value(
            [strategy_returns[day] - official_returns[day] for day in days]
        )
    return {
        "runs": list(rows),
        "benchmarks": {"price_index": "000300.SH", "official_total_return": "H00300"},
        "official_snapshot_sha256": snapshot["sha256"],
        "oos_window": {
            "start": OOS_START.isoformat(),
            "end": END.isoformat(),
            "split": [
                {"name": "validation", "start": OOS_START.isoformat(), "end": OOS_VALIDATION_END.isoformat()},
                {"name": "recent", "start": OOS_RECENT_START.isoformat(), "end": END.isoformat()},
            ],
        },
        "trial_p_values": p_values,
    }


def _register_trials(registry: Any, prereg_sha256: str) -> dict[str, Any]:
    registrations = {}
    for variant_id, definition in VARIANTS.items():
        if definition["role"] != "candidate":
            continue
        registrations[variant_id] = registry.register(
            trial_family=TRIAL_FAMILY_ID,
            candidate=variant_id,
            horizon=MAX_HOLD_DAYS,
            window={
                "start": START,
                "end": END,
                "benchmark": "H00300",
                "cost": "2x",
            },
            seed=TRIAL_SEED,
            preregistration_sha256=prereg_sha256,
        )
    return registrations


def _markdown(metrics: dict[str, Any], gbm: dict[str, Any], closure: dict[str, Any] | None = None) -> str:
    lines = [
        "# R813 Dynamic Half-Neutral Ranking and Asset Turnover",
        "",
        "> Research type: `project_formal`; all backtest rows use saved project evidence.",
        "> No new alpha factor; no strategy activation, orders, or paper targets.",
        "",
        "## Design",
        "",
        "- Universe: exact R802 422-symbol historical union and 300 daily members; full member-days must equal 327,900.",
        "- PIT industry: `industry_pit` joined by symbol with `effective_date <= date`; null or groups with fewer than three finite scores fall back to that day's cross-sectional percentile.",
        "- The primary candidate blends 50% global active-member percentile with 50% PIT-industry percentile; the turnover candidate applies the R787 TTM formula and excludes PIT banks and non-bank financials before adding its fixed 0.05 rank weight.",
        "- The R802 `r802_member_removed` sell intent remains next-executable-open through the shared engine. Historical share capital remains NaN and capitalization filter bounds are disabled.",
        "- Standard grid: 48 runs (4 variants × 12 window/cost cells); statutory stamp duty adds exactly 4 full-window 2x runs.",
        "",
        "## Results",
        "",
        "| Variant | Window | Cost | 000300 return / excess | H00300 return / excess | Sharpe | IR 000300 / H00300 | Sortino / Calmar / MDD | H00300 beta | TE 000300 / H00300 | Upside capture 000300 / H00300 | Downside capture 000300 / H00300 | Run ID |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for row in metrics["runs"]:
        official = row.get("benchmarks", {}).get("official_total_return", {})
        price = row.get("benchmarks", {}).get("price_index", {})
        lines.append(
            "| {variant} | {window} | {cost} {tax} | {price_return} / {price_excess} | {official_return} / {official_excess} | {sharpe} | {price_ir} / {official_ir} | {sortino} / {calmar} / {mdd} | {beta} | {price_tracking} / {official_tracking} | {price_upside} / {official_upside} | {price_downside} / {official_downside} | `{run_id}` |".format(
                variant=row["variant"],
                window=row["window"],
                cost=row["cost"],
                tax="statutory" if row.get("stamp_tax_schedule") else "flat",
                price_return=_fmt(price.get("annualized_return")),
                price_excess=_fmt(price.get("annualized_excess")),
                official_return=_fmt(official.get("annualized_return")),
                official_excess=_fmt(official.get("annualized_excess")),
                sharpe=_fmt_ratio(official.get("sharpe")),
                price_ir=_fmt_ratio(price.get("excess_sharpe")),
                official_ir=_fmt_ratio(official.get("excess_sharpe")),
                sortino=_fmt_ratio(official.get("sortino")),
                calmar=_fmt_ratio(official.get("calmar")),
                mdd=_fmt(official.get("max_drawdown")),
                beta=_fmt(official.get("realized_beta")),
                price_tracking=_fmt(price.get("tracking_error")),
                official_tracking=_fmt(official.get("tracking_error")),
                price_upside=_fmt(price.get("upside_capture")),
                official_upside=_fmt(official.get("upside_capture")),
                price_downside=_fmt(price.get("downside_capture")),
                official_downside=_fmt(official.get("downside_capture")),
                run_id=row["run_id"],
            )
        )
    lines.extend(
        [
            "",
            "## 2025–2026 OOS Excess",
            "",
            "| Variant | OOS period | 000300 total / annualized excess | H00300 total / annualized excess |",
            "|---|---|---:|---:|",
        ]
    )
    for row in metrics["runs"]:
        oos = row.get("oos_2025_2026")
        if not oos:
            continue
        for period, result in oos.items():
            price = result["price_index"]
            official = result["official_total_return"]
            lines.append(
                "| {variant} | {period} | {price_total} / {price_annual} | {official_total} / {official_annual} |".format(
                    variant=row["variant"],
                    period=period,
                    price_total=_fmt(price.get("total_excess")),
                    price_annual=_fmt(price.get("annualized_excess")),
                    official_total=_fmt(official.get("total_excess")),
                    official_annual=_fmt(official.get("annualized_excess")),
                )
            )
    lines.extend(
        [
            "",
            "## Statutory Stamp-Tax Delta",
            "",
            "| Variant | Statutory vs flat full-window 2x total-return delta | Annualized delta |",
            "|---|---:|---:|",
        ]
    )
    for row in metrics["runs"]:
        delta = row.get("statutory_stamp_tax_delta")
        if delta:
            lines.append(
                "| {variant} | {total} | {annual} |".format(
                    variant=row["variant"],
                    total=_fmt(delta.get("net_return_delta")),
                    annual=_fmt(delta.get("annualized_net_return_delta")),
                )
            )
    lines.extend(
        [
            "",
            "## Validation",
            "",
            f"- GBM: {GBM_PATH_COUNT} paths × {len(gbm['variants'])} portfolio variants; {GBM_EVALUATION_DAYS} evaluation days; 4 scenarios; betas {list(GBM_BETAS)}; costs {list(GBM_COSTS)}.",
            f"- Standard validation: `{gbm['receipt']['gbm']['status']}`; constraints: `{gbm['receipt']['gbm']['constraints']['errors']}`.",
            f"- H00300 snapshot SHA-256: `{metrics['official_snapshot_sha256']}`.",
            f"- Trial family closure: `{closure.get('fdr_scope_sha256') if closure else 'recorded after publication'}`.",
            "",
            "## Limits",
            "",
            *[f"- {item}" for item in KNOWN_LIMITS],
            "",
        ]
    )
    return "\n".join(lines)


def _fmt(value: Any) -> str:
    if value is None:
        return "unknown"
    return f"{float(value):.3%}"


def _fmt_ratio(value: Any) -> str:
    if value is None:
        return "unknown"
    return f"{float(value):.3f}"


def _run_study(study: PreparedStudy, *, verify_git_push_fn: Callable[[], str] | None = None) -> dict[str, Any]:
    from app.factor_research.research_contract import (
        ResearchResultEnvelope,
        publish_research_artifacts,
    )
    from app.factor_research.trial_registry import TrialRegistry

    frozen, prereg_sha256, head = verify_frozen_preregistration(
        verify_git_push_fn=verify_git_push_fn
    )
    _verify_current_design(study, frozen)
    result_path = PREREG.with_name(f"{PREFIX}_result.json")
    if result_path.exists() or Path(str(result_path) + ".sha256").exists():
        raise FileExistsError(f"immutable R813 result already exists: {result_path}")
    registry = TrialRegistry(ROOT / "data")
    registrations = _register_trials(registry, prereg_sha256)
    try:
        run_rows, internal = _run_formal_backtests(study, frozen)
        measured = _measure_runs(run_rows, internal, study)
        gbm_metrics, attachments = _run_gbm_validation(study)
        measured["standard_validation"] = gbm_metrics["receipt"]
        measured["verified_head"] = head
        measured["trial_ids"] = {name: item.trial_id for name, item in registrations.items()}
        formal_evidence = run_rows[0]["formal_evidence"]
        aggregate_formal = {
            "schema_version": 2,
            "persistence": "saved",
            "lookahead": "passed",
            "execution_timing": "passed",
            "manifest_path": formal_evidence["manifest_path"],
            "manifest_sha256": formal_evidence["manifest_sha256"],
            "runs": [row["formal_evidence"] for row in run_rows],
        }
        result = ResearchResultEnvelope(
            research_id=RESEARCH_ID,
            research_type=RESEARCH_TYPE,
            runner=RUNNER,
            runner_sha256=frozen["runner_sha256"],
            preregistration_sha256=prereg_sha256,
            generated_at=datetime.now(UTC),
            conclusion="inconclusive",
            gate_results={
                "standard_runs": 48,
                "statutory_stamp_tax_runs": 4,
                "formal_runs": 52,
                "active_version": None,
                "all_manifest_hashes_verified": True,
                "head_equals_origin_main": head is not None,
            },
            metrics={**measured, "gbm": gbm_metrics, "prepared_matrix_binding": frozen["parameters"]["prepared_matrix_binding"]},
            formal_evidence=aggregate_formal,
            known_limits=KNOWN_LIMITS,
            negative_knowledge=[
                "The experiment tests portfolio-construction effects only; neither a positive benchmark result nor GBM stress changes R714/R775 factor status.",
                "Trial p-values use a 20-lag Newey-West one-sided test of full-window daily excess versus H00300 for all three preregistered candidates.",
            ],
            output_policy={
                "active_version": None,
                "orders_generated": False,
                "paper_target_generated": False,
                "production_enabled": False,
            },
        )
        published = publish_research_artifacts(
            ROOT / "data",
            preregistration_path=PREREG,
            result=result,
            markdown=_markdown(measured, gbm_metrics),
            operation=PREFIX + "_published",
            attachments=attachments,
        )
    except Exception:
        with suppress(OSError, RuntimeError, ValueError):
            registry.abort(
                [registration.trial_id for registration in registrations.values()],
                reason="R813 formal run failed before publication",
            )
        raise
    registry.record_results(
        [
            {
                "trial_id": registrations[variant_id].trial_id,
                "p_value": measured["trial_p_values"][variant_id],
                "result_sha256": published.result_sha256,
            }
            for variant_id in registrations
        ],
        trial_family=TRIAL_FAMILY_ID,
    )
    closure = registry.close_family(TRIAL_FAMILY_ID)
    return {
        "result_path": str(published.result_path.relative_to(ROOT)),
        "result_sha256": published.result_sha256,
        "markdown_path": str(published.markdown_path.relative_to(ROOT)),
        "ledger_record_id": published.ledger_record_id,
        "trial_closure": closure,
    }


def _collect_preregistration(study: PreparedStudy) -> dict[str, Any]:
    return preregistration_payload(
        ROOT,
        input_hashes=_input_hashes(ROOT, study),
        prepared_matrix=_prepared_matrix_binding(study),
    )


def _schema_preflight(study: PreparedStudy) -> dict[str, Any]:
    from app.factor_research.research_contract import ResearchPreregistration

    entries = _assert_schema_entries(study)
    payload = _collect_preregistration(study)
    validate_preregistration_payload(payload)
    ResearchPreregistration.model_validate(payload)
    plan = payload["parameters"]["run_plan"]
    if len(plan) != 52 or sum(row["stamp_tax_schedule"] is None for row in plan) != 48:
        raise ValueError("R813 schema preflight found a formal run-plan mismatch")
    return {
        "status": "pass",
        "research_id": RESEARCH_ID,
        "symbols": len(study.dynamic_inputs.membership["symbol"].unique()),
        "full_member_days": _member_day_count(
            study.masks["full"],
            study.matrices["dyn_v9_r714_global_p10_c3", "full", "2x"],
        ),
        "entries": entries,
        "standard_runs": 48,
        "statutory_runs": 4,
        "preregistration_schema": "valid",
        "writes_to_data": False,
    }


def _preflight() -> dict[str, Any]:
    study = _study_inputs(ROOT)
    report = _schema_preflight(study)
    frozen, digest, _head = verify_frozen_preregistration()
    _verify_current_design(study, frozen)
    report.update(preregistration_sha256=digest, frozen_preregistration_matches=True)
    return report


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--design-check", action="store_true")
    group.add_argument("--schema-preflight", action="store_true")
    group.add_argument("--freeze-preregistration", action="store_true")
    group.add_argument("--preflight", action="store_true")
    group.add_argument("--run", action="store_true")
    args = parser.parse_args(argv)

    if args.design_check:
        rows = run_plan()
        print(
            json.dumps(
                {
                    "research_id": RESEARCH_ID,
                    "research_type": RESEARCH_TYPE,
                    "run_count": len(rows),
                    "standard_runs": sum(row["stamp_tax_schedule"] is None for row in rows),
                    "statutory_runs": sum(row["stamp_tax_schedule"] == "ashare_statutory" for row in rows),
                    "windows": list(WINDOWS),
                    "variants": list(VARIANTS),
                    "writes_to_data": False,
                },
                ensure_ascii=False,
                sort_keys=True,
            )
        )
        return 0

    study = _study_inputs(ROOT)
    if args.schema_preflight:
        print(json.dumps(_schema_preflight(study), ensure_ascii=False, sort_keys=True))
        return 0
    if args.freeze_preregistration:
        print(json.dumps(freeze_preregistration(study), ensure_ascii=False, sort_keys=True))
        return 0
    if args.preflight:
        print(json.dumps(_preflight(), ensure_ascii=False, sort_keys=True))
        return 0
    print(json.dumps(_run_study(study), ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
