#!/usr/bin/env python3
"""R570: four-quarter net-debt-to-equity improvement factor screen."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.backtest import stats_v2  # noqa: E402
from app.backtest.fundamentals import (  # noqa: E402
    attach_fundamental_factors,
    load_fundamental_snapshot,
)
from app.factor_research.incremental import (  # noqa: E402
    pairwise_cross_sectional_correlation,
)
from app.factor_research.research_contract import (  # noqa: E402
    ResearchResultEnvelope,
    publish_research_artifacts,
)
from app.factor_research.signal_scan import calculate_rank_ic  # noqa: E402
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)
from app.strategy.scoring import neutralize_scoring_columns  # noqa: E402

RESEARCH_TYPE = "statistical_screen"
RESEARCH_ID = "R570"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r570_net_debt_to_equity_improvement_preregistration.json"
)
RUNNER = "scripts/research_r570_net_debt_to_equity_improvement.py"
DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
CANDIDATE_ROOT = DATA / "factor_research" / "candidates" / "r570"
PREREG = RESEARCH / "r570_net_debt_to_equity_improvement_preregistration.json"
RESULT = RESEARCH / "r570_net_debt_to_equity_improvement_result.json"
MARKDOWN = RESEARCH / "r570_net_debt_to_equity_improvement_result.md"
MEMBERSHIP = RESEARCH / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet"
R547_RESULT = RESEARCH / "r547_incremental_factor_screen_result.json"
R543_RESULT = RESEARCH / "r543_stable_ic_subset_result.json"
R530_RESULT = RESEARCH / "r530_unified_factor_library_mc_result.json"
START = date(2022, 5, 5)
TRAIN_END = date(2024, 12, 31)
VALIDATION_START = date(2025, 1, 1)
VALIDATION_END = date(2025, 10, 13)
RECENT_START = date(2025, 10, 14)
END = date(2026, 11, 5)
HORIZONS = (20, 60)
MINIMUM_CROSS_SECTION = 30
MINIMUM_COVERAGE = 0.75
MINIMUM_VALID_DATES = 500
MINIMUM_TRAIN_IC = 0.005
MAX_INCREMENTAL_P = 0.20
MAX_FDR_Q = 0.20
MAX_STABLE7_CORRELATION = 0.85
EXPECTED_CANDIDATES = ("cf_r570_net_debt_to_equity_improvement_yoy",)
CONTROL_IDS: tuple[str, ...] = ()
FACTOR_ID = EXPECTED_CANDIDATES[0]
SOURCE_FACTOR = "net_debt_to_equity_improvement_yoy"
FACTOR_COLUMN = f"{FACTOR_ID}__60d"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_sidecar(path: Path) -> str:
    sidecar = path.with_name(path.name + ".sha256")
    if not sidecar.is_file():
        raise RuntimeError(f"missing sidecar: {path}")
    parts = sidecar.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != path.name or parts[0] != sha256(path):
        raise RuntimeError(f"invalid sidecar: {path}")
    return parts[0]


def load_candidate_definitions(root: Path) -> dict[str, dict[str, Any]]:
    root = Path(root)
    candidate_root = root / CANDIDATE_ROOT.relative_to(ROOT)
    definitions: dict[str, dict[str, Any]] = {}
    for path in sorted(candidate_root.glob("*.json")):
        if path.name.endswith(".sha256"):
            continue
        raw = json.loads(path.read_text(encoding="utf-8"))
        factor_id = str(raw.get("id") or "")
        if raw.get("kind") != "single":
            raise ValueError(f"R570 candidate has invalid kind: {path.name}")
        if raw.get("status") != "draft":
            raise ValueError(f"R570 candidate must remain draft: {path.name}")
        if raw.get("direction") != "high":
            raise ValueError(f"R570 candidate must be high-direction: {path.name}")
        if raw.get("members") != {SOURCE_FACTOR: 1.0}:
            raise ValueError(f"R570 candidate members differ: {path.name}")
        verify_sidecar(path)
        if factor_id in definitions:
            raise ValueError(f"duplicate R570 candidate: {factor_id}")
        definitions[factor_id] = raw
    if set(definitions) != set(EXPECTED_CANDIDATES):
        raise RuntimeError(f"R570 candidates differ: {sorted(definitions)}")
    return {factor_id: definitions[factor_id] for factor_id in EXPECTED_CANDIDATES}


def _load_module(name: str) -> Any:
    path = ROOT / "scripts" / f"{name}.py"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _write_immutable(path: Path, raw: bytes) -> None:
    if path.exists():
        raise FileExistsError(f"immutable research artifact already exists: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
    path.with_name(path.name + ".sha256").write_text(
        f"{hashlib.sha256(raw).hexdigest()}  {path.name}\n", encoding="ascii"
    )


def _tree_hash(root: Path) -> str:
    digest = hashlib.sha256()
    paths = sorted(root.glob("date=*/part.parquet"))
    if not paths:
        raise FileNotFoundError(root)
    for path in paths:
        digest.update(path.relative_to(root).as_posix().encode("utf-8"))
        digest.update(b"\0")
        with path.open("rb") as stream:
            while chunk := stream.read(1024 * 1024):
                digest.update(chunk)
        digest.update(b"\0")
    return digest.hexdigest()


def _input_paths(root: Path) -> dict[str, Path]:
    root = Path(root)
    return {
        "membership": root / MEMBERSHIP.relative_to(ROOT),
        "metrics": root / "data" / "financials" / "metrics" / "part.parquet",
        "income": root / "data" / "financials" / "income" / "part.parquet",
        "balance_sheet": root / "data" / "financials" / "balance_sheet" / "part.parquet",
        "cash_flow": root / "data" / "financials" / "cash_flow" / "part.parquet",
        "r547_result": root / R547_RESULT.relative_to(ROOT),
        "r543_result": root / R543_RESULT.relative_to(ROOT),
        "r530_result": root / R530_RESULT.relative_to(ROOT),
    }


def scientific_design() -> dict[str, Any]:
    return {
        "question": (
            "Does a four-quarter increase in net-debt-to-equity add stable7 information "
            "in the project PIT HS300 universe?"
        ),
        "hypothesis": (
            "Firms that reduce net debt relative to equity may have improving "
            "balance-sheet resilience and lower funding risk."
        ),
        "pre_freeze_exploratory_ic_observed": False,
        "blindness_status": "coverage_only_no_ic_observed",
        "protocol_status": "confirmatory_no_pre_freeze_ic_exposure",
        "pre_freeze_exposure_disclosure": (
            "Only coverage, valid dates and cross-section size were inspected before "
            "the protocol freeze; no candidate IC or return was computed."
        ),
        "pre_freeze_exploratory_observations": [],
        "candidates": list(EXPECTED_CANDIDATES),
        "controls": list(CONTROL_IDS),
        "horizons": list(HORIZONS),
        "baseline": "stable7 rank-percentile composite from R547",
        "factor": {
            "id": FACTOR_ID,
            "member": SOURCE_FACTOR,
            "direction": "high",
            "window_quarters": 4,
            "construction": "negative_delta_net_debt_to_equity_yoy",
            "missing_quarters": "null_no_fill",
        },
        "windows": {
            "start": str(START),
            "train_end": str(TRAIN_END),
            "validation_start": str(VALIDATION_START),
            "validation_end": str(VALIDATION_END),
            "recent_start": str(RECENT_START),
            "end": str(END),
        },
        "gates": {
            "coverage_min": MINIMUM_COVERAGE,
            "valid_dates_min": MINIMUM_VALID_DATES,
            "minimum_cross_section": MINIMUM_CROSS_SECTION,
            "train_ic_min": MINIMUM_TRAIN_IC,
            "validation_ic_positive": True,
            "industry_size_neutral_train_ic_positive": True,
            "industry_size_neutral_validation_ic_positive": True,
            "incremental_train_positive": True,
            "incremental_nw_p_max": MAX_INCREMENTAL_P,
            "fdr_q_max": MAX_FDR_Q,
            "stable7_correlation_max": MAX_STABLE7_CORRELATION,
            "recent_policy": "report_only_not_used_for_selection",
            "selection_requires_60d_and_20d_confirmation": True,
        },
        "execution": {
            "matching": "signal_close_to_horizon_close_return",
            "cost_multiplier": 2,
            "cost_stress_multiplier": 3,
            "cost_warning_multiplier": 5,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "cost_policy": "2x baseline; 3x stress; 5x warning only",
        "standard_validation": {
            "schema_version": 1,
            "suite_version": "v1",
            "gbm": {
                "required": False,
                "status": "not_applicable",
                "reason": "Statistical factor screen produces no portfolio path",
            },
            "parameter_mc": {
                "required": False,
                "status": "not_applicable",
                "reason": "Factor formula is frozen before evaluation",
            },
        },
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }


def net_debt_to_equity_improvement(metrics: pl.DataFrame) -> pl.DataFrame:
    """Return prior minus current net-debt/equity four quarters apart.

    Net debt is total liabilities less cash. Positive values indicate
    deleveraging; non-positive equity in either period makes the ratio
    non-comparable and therefore null.
    """
    required = {
        "symbol",
        "period_end",
        "cash_and_equivalents",
        "total_liabilities",
        "total_equity",
    }
    missing = required - set(metrics.columns)
    if missing:
        raise ValueError(f"R570 balance sheet missing columns: {sorted(missing)}")
    frame = metrics
    if "_announce_balance" not in frame.columns:
        raise ValueError("R570 balance sheet missing _announce_balance")
    frame = frame.sort(["symbol", "period_end"])
    period_index = (
        pl.col("period_end").dt.year() * 4 + pl.col("period_end").dt.quarter()
    )
    lag_four_consecutive = (
        period_index - period_index.shift(4).over("symbol")
    ) == 4
    net_debt_to_equity = (
        pl.when(
            (pl.col("total_equity") > 0)
            & pl.col("total_liabilities").is_not_null()
            & pl.col("cash_and_equivalents").is_not_null()
        )
        .then(
            (pl.col("total_liabilities") - pl.col("cash_and_equivalents"))
            / pl.col("total_equity")
        )
        .otherwise(None)
    )
    frame = frame.with_columns(
        net_debt_to_equity.alias("_net_debt_to_equity")
    )
    lagged = pl.col("_net_debt_to_equity").shift(4).over("symbol")
    return frame.with_columns(
        pl.when(
            lag_four_consecutive
            & pl.col("_net_debt_to_equity").is_not_null()
            & lagged.is_not_null()
        )
        .then(lagged - pl.col("_net_debt_to_equity"))
        .otherwise(None)
        .alias(SOURCE_FACTOR),
        pl.when(lag_four_consecutive)
        .then(
            pl.max_horizontal(
                pl.col("_announce_balance"),
                pl.col("_announce_balance").shift(4).over("symbol"),
            )
        )
        .otherwise(None)
        .alias(f"_announce_{SOURCE_FACTOR}"),
    )


def attach_net_debt_to_equity_improvement(
    daily: pl.DataFrame, frame: pl.DataFrame
) -> pl.DataFrame:
    """Attach the factor after its effective date with a strict T+1 gate."""
    announce_column = f"_announce_{SOURCE_FACTOR}"
    right = (
        frame.filter(pl.col(SOURCE_FACTOR).is_not_null())
        .select(
            [
                "symbol",
                "period_end",
                announce_column,
                SOURCE_FACTOR,
            ]
        )
        .with_columns(
            pl.col(announce_column).dt.offset_by("1d").alias("_effective")
        )
        .sort(["symbol", "_effective", "period_end"])
        .unique(
            subset=["symbol", "_effective"],
            keep="last",
            maintain_order=True,
        )
        .sort(["symbol", "_effective"])
    )
    joined = daily.sort(["symbol", "date"]).join_asof(
        right,
        left_on="date",
        right_on="_effective",
        by="symbol",
        strategy="backward",
        check_sortedness=False,
    )
    announced = (
        pl.col(announce_column).is_not_null()
        & (pl.col("date") > pl.col(announce_column))
    )
    return joined.with_columns(
        pl.when(announced)
        .then(pl.col(SOURCE_FACTOR))
        .otherwise(None)
        .alias(FACTOR_ID)
    ).drop(["_effective", announce_column, SOURCE_FACTOR])


def add_horizon_returns(frame: pl.DataFrame, horizons: tuple[int, ...]) -> pl.DataFrame:
    if frame.is_empty() or "close" not in frame.columns:
        raise ValueError("R570 price panel is empty or missing close")
    expressions = [
        (
            pl.col("close").shift(-horizon).over("symbol") / pl.col("close") - 1.0
        ).alias(f"forward_return_{horizon}d")
        for horizon in horizons
    ]
    return frame.sort(["symbol", "date"]).with_columns(expressions)


def _factor_column(horizon: int) -> str:
    return f"{FACTOR_ID}__{horizon}d"


def _coverage(panel: pl.DataFrame, factor_id: str) -> dict[str, Any]:
    valid = panel.filter(pl.col(factor_id).is_not_null())
    widths = valid.group_by("date").len().sort("date")["len"]
    dates = valid["date"].unique().sort()
    return {
        "rows": panel.height,
        "valid_factor_rows": valid.height,
        "factor_non_null_ratio": round(valid.height / panel.height, 6) if panel.height else 0.0,
        "valid_dates": widths.len(),
        "minimum_cross_section": int(widths.min()) if widths.len() else 0,
        "median_cross_section": round(float(widths.median()), 3) if widths.len() else 0.0,
        "first_valid_date": str(dates[0]) if dates.len() else None,
        "last_valid_date": str(dates[-1]) if dates.len() else None,
    }


def _candidate_panel(panel: pl.DataFrame, horizon: int) -> pl.DataFrame:
    column = _factor_column(horizon)
    denominator = pl.col(column).is_not_null().sum().over("date")
    return panel.select(
        "symbol",
        "date",
        "industry_l1",
        "log_float_mv",
        pl.col(f"forward_return_{horizon}d").alias("forward_return"),
        pl.col(column).alias("_candidate_score"),
        pl.when(denominator > 0)
        .then(pl.col(column).rank("average").over("date") / denominator)
        .otherwise(None)
        .alias("_candidate_pct"),
    ).filter(pl.col("_candidate_score").is_not_null())


def _period(ic: pl.DataFrame, start: date, end: date, horizon: int) -> dict[str, Any]:
    from app.factor_research.parameter_mc import stats_for_period

    return stats_for_period(
        ic, start, end, 1, horizon=horizon, include_distribution=True
    )


def _delta(paired: pl.DataFrame, start: date, end: date, horizon: int) -> dict[str, Any]:
    values = (
        paired.filter((pl.col("date") >= start) & (pl.col("date") <= end))
        .select((pl.col("combined_ic") - pl.col("base_ic")).alias("delta"))["delta"]
        .to_numpy()
    )
    if values.size <= horizon + 2:
        return {
            "n_dates": int(values.size),
            "directional_delta": None,
            "nw_t": None,
            "p_value": None,
        }
    nw = stats_v2.newey_west_t(values, lag=horizon)
    return {
        "n_dates": int(values.size),
        "directional_delta": round(float(values.mean()), 6),
        "nw_t": round(float(nw[0]), 6) if nw is not None else None,
        "p_value": (
            round(float(stats_v2.normal_two_sided_p(nw[0])), 8)
            if nw is not None
            else None
        ),
    }


def _correlation_to_stable7(corr: dict[str, Any]) -> float | None:
    mean_abs = corr.get("mean_abs")
    return round(abs(float(mean_abs)), 6) if mean_abs is not None else None


def _evaluate_horizon(base: pl.DataFrame, panel: pl.DataFrame, horizon: int) -> dict[str, Any]:
    candidate = _candidate_panel(panel, horizon)
    work = (
        base.join(candidate, on=["symbol", "date"], how="inner")
        .filter(pl.col("forward_return").is_not_null())
        .sort(["date", "symbol"])
    )
    if work.is_empty():
        raise RuntimeError(f"R570 candidate has no overlapping rows at {horizon}d")
    work = work.with_columns(
        (0.8 * pl.col("_base_pct") + 0.2 * pl.col("_candidate_pct")).alias(
            "_combined_pct"
        )
    )
    base_ic = calculate_rank_ic(
        work, "_base_pct", "forward_return", minimum=MINIMUM_CROSS_SECTION
    )
    candidate_ic = calculate_rank_ic(
        work, "_candidate_pct", "forward_return", minimum=MINIMUM_CROSS_SECTION
    )
    combined_ic = calculate_rank_ic(
        work, "_combined_pct", "forward_return", minimum=MINIMUM_CROSS_SECTION
    )
    paired = (
        base_ic.select(["date", pl.col("ic").alias("base_ic")])
        .join(
            combined_ic.select(["date", pl.col("ic").alias("combined_ic")]),
            on="date",
            how="inner",
        )
        .sort("date")
    )
    _, correlations = pairwise_cross_sectional_correlation(
        work,
        {"stable7": "_base_pct", "candidate": "_candidate_pct"},
        minimum_symbols=MINIMUM_CROSS_SECTION,
    )
    corr = (
        correlations.get("stable7|candidate")
        or correlations.get("candidate|stable7")
        or {}
    )
    raw = {
        "train": _period(candidate_ic, START, TRAIN_END, horizon),
        "validation": _period(candidate_ic, VALIDATION_START, VALIDATION_END, horizon),
        "recent": _period(candidate_ic, RECENT_START, END, horizon),
        "full": _period(candidate_ic, START, END, horizon),
    }
    incremental = {
        "train": _delta(paired, START, TRAIN_END, horizon),
        "validation": _delta(paired, VALIDATION_START, VALIDATION_END, horizon),
        "recent": _delta(paired, RECENT_START, END, horizon),
        "full": _delta(paired, START, END, horizon),
    }
    factor_column = _factor_column(horizon)
    neutral_ic = {}
    for label, industry, styles in (
        ("industry", "industry_l1", []),
        ("size", None, ["log_float_mv"]),
        ("industry_size", "industry_l1", ["log_float_mv"]),
    ):
        neutral_panel = neutralize_scoring_columns(
            panel,
            [factor_column],
            {"industry": industry, "styles": styles},
            universe_col=None,
        )
        neutral_candidate = _candidate_panel(neutral_panel, horizon)
        neutral_work = (
            base.join(neutral_candidate, on=["symbol", "date"], how="inner")
            .filter(pl.col("forward_return").is_not_null())
            .sort(["date", "symbol"])
        )
        neutral_rank_ic = calculate_rank_ic(
            neutral_work,
            "_candidate_pct",
            "forward_return",
            minimum=MINIMUM_CROSS_SECTION,
        )
        neutral_ic[label] = {
            "train": _period(neutral_rank_ic, START, TRAIN_END, horizon),
            "validation": _period(
                neutral_rank_ic, VALIDATION_START, VALIDATION_END, horizon
            ),
            "recent": _period(neutral_rank_ic, RECENT_START, END, horizon),
            "full": _period(neutral_rank_ic, START, END, horizon),
        }
    return {
        "horizon": horizon,
        "coverage": _coverage(panel, factor_column),
        "raw_ic": raw,
        "neutral_ic": neutral_ic,
        "incremental": incremental,
        "correlation_to_stable7": _correlation_to_stable7(corr),
        "train_ic": raw["train"].get("directional_ic"),
        "validation_ic": raw["validation"].get("directional_ic"),
        "recent_ic": raw["recent"].get("directional_ic"),
        "q_value": None,
    }


def _horizon_gate(row: dict[str, Any]) -> dict[str, Any]:
    coverage = row.get("coverage") or {}
    train_inc = (row.get("incremental") or {}).get("train") or {}
    p_value = train_inc.get("p_value")
    neutral = (row.get("neutral_ic") or {}).get("industry_size") or {}
    neutral_train_ic = (neutral.get("train") or {}).get("directional_ic")
    neutral_validation_ic = (neutral.get("validation") or {}).get("directional_ic")
    selection_checks = {
        "coverage_ge_0_75": float(coverage.get("factor_non_null_ratio") or 0.0)
        >= MINIMUM_COVERAGE,
        "valid_dates_ge_500": int(coverage.get("valid_dates") or 0)
        >= MINIMUM_VALID_DATES,
        "minimum_cross_section_ge_30": int(coverage.get("minimum_cross_section") or 0)
        >= MINIMUM_CROSS_SECTION,
        "train_ic_ge_0_005": float(row.get("train_ic") or 0.0) >= MINIMUM_TRAIN_IC,
        "validation_ic_positive": float(row.get("validation_ic") or 0.0) > 0.0,
        "industry_size_train_ic_positive": isinstance(
            neutral_train_ic, (int, float)
        )
        and float(neutral_train_ic) > 0.0,
        "industry_size_validation_ic_positive": isinstance(
            neutral_validation_ic, (int, float)
        )
        and float(neutral_validation_ic) > 0.0,
        "incremental_train_positive": float(
            train_inc.get("directional_delta") or 0.0
        )
        > 0.0,
        "incremental_nw_p_le_0_20": p_value is not None
        and float(p_value) <= MAX_INCREMENTAL_P,
        "fdr_q_le_0_20": row.get("q_value") is not None
        and float(row["q_value"]) <= MAX_FDR_Q,
        "stable7_corr_le_0_85": row.get("correlation_to_stable7") is None
        or float(row["correlation_to_stable7"]) <= MAX_STABLE7_CORRELATION,
    }
    recent_ic = row.get("recent_ic")
    diagnostics = {
        "recent_ic_positive": isinstance(recent_ic, (int, float))
        and float(recent_ic) > 0.0,
        "recent_is_diagnostic_only": True,
    }
    return {
        "horizon": row["horizon"],
        "checks": {**selection_checks, **diagnostics},
        "selection_checks": selection_checks,
        "diagnostics": diagnostics,
        "pass": all(selection_checks.values()),
    }


def candidate_gate(candidate: dict[str, Any]) -> dict[str, Any]:
    horizons = candidate.get("horizons") or {}
    checks = {
        str(horizon): _horizon_gate(row)
        for horizon, row in sorted(horizons.items(), key=lambda item: int(item[0]))
    }
    passing = [int(horizon) for horizon, check in checks.items() if check["pass"]]
    primary = 60 if 20 in passing and 60 in passing else None
    recent_ic = (
        (horizons.get("60") or {}).get("raw_ic", {}).get("recent", {}).get(
            "directional_ic"
        )
    )
    return {
        "horizon_checks": checks,
        "selection_pass": primary is not None,
        "primary_horizon": primary,
        "diagnostics": {
            "recent_ic_positive": isinstance(recent_ic, (int, float))
            and float(recent_ic) > 0.0,
            "recent_is_diagnostic_only": True,
            "twenty_day_confirmation": bool(checks.get("20", {}).get("pass")),
            "selection_requires_60d_and_20d_confirmation": True,
        },
        "conclusion": "finalist" if primary is not None else "rejected",
    }


def _assign_fdr(candidates: dict[str, dict[str, Any]]) -> None:
    trials = [
        (factor_id, horizon, row)
        for factor_id, candidate in candidates.items()
        for horizon, row in candidate["horizons"].items()
        if factor_id in EXPECTED_CANDIDATES
    ]
    qvalues = stats_v2.bh_fdr_qvalues(
        [
            ((row.get("incremental") or {}).get("train") or {}).get("p_value")
            for _, _, row in trials
        ]
    )
    for (_, _, row), qvalue in zip(trials, qvalues, strict=True):
        row["q_value"] = round(float(qvalue), 8) if qvalue is not None else None


def _negative_knowledge(
    candidates: dict[str, dict[str, Any]], finalists: list[dict[str, Any]]
) -> list[str]:
    selected = {row["factor_id"] for row in finalists}
    messages: list[str] = []
    for factor_id, row in sorted(candidates.items()):
        if factor_id not in EXPECTED_CANDIDATES or factor_id in selected:
            continue
        for horizon in HORIZONS:
            gate = row.get("gate") or {}
            failed = [
                name
                for name, passed in (
                    gate.get("horizon_checks", {}).get(str(horizon), {}).get(
                        "selection_checks"
                    )
                    or {}
                ).items()
                if not passed
            ]
            if failed:
                messages.append(
                    f"{factor_id} failed {horizon}-day gates: {', '.join(failed)}."
                )
    return messages


def _data_gaps(candidates: dict[str, dict[str, Any]]) -> list[str]:
    gaps: list[str] = []
    for factor_id, row in candidates.items():
        if factor_id not in EXPECTED_CANDIDATES:
            continue
        coverage_pass = any(
            check["selection_checks"]["coverage_ge_0_75"]
            and check["selection_checks"]["valid_dates_ge_500"]
            for check in row["gate"]["horizon_checks"].values()
        )
        if not coverage_pass:
            gaps.append(f"{factor_id} coverage or valid-date threshold is unmet")
    return gaps


def build_payload(*, base: pl.DataFrame, candidates: dict[str, dict[str, Any]], panel: pl.DataFrame) -> dict[str, Any]:
    _assign_fdr(candidates)
    for row in candidates.values():
        row["gate"] = candidate_gate(row)
    finalists = [
        {
            "factor_id": factor_id,
            "primary_horizon": row["gate"]["primary_horizon"],
        }
        for factor_id, row in candidates.items()
        if factor_id in EXPECTED_CANDIDATES and row["gate"]["selection_pass"]
    ]
    base_valid = base.with_columns(pl.col("_base_pct").alias("_base_valid"))
    baseline = {
        "members": list(_load_module("research_r547_incremental_factor_screen").STABLE7),
        "coverage": _coverage(base_valid, "_base_valid"),
        "dataset_rows": base.height,
    }
    receipt = build_standard_validation_receipt(
        {
            "status": "not_applicable",
            "reason": "Statistical factor screen produces no portfolio path",
        },
        {
            "status": "not_applicable",
            "reason": "Factor formula is frozen before evaluation",
        },
        artifacts=[],
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"R570 standard validation failed: {checked['errors']}")
    design = scientific_design()
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "design": design,
        "baseline": baseline,
        "candidates": candidates,
        "controls": {},
        "event_diagnostics": {
            "net_debt_to_equity_improvement_yoy": {
                "rows": panel.height,
                "non_null_rows": panel[SOURCE_FACTOR].is_not_null().sum(),
                "non_null_ratio": round(
                    panel[SOURCE_FACTOR].is_not_null().sum() / panel.height, 6
                )
                if panel.height
                else 0.0,
                "interpretation": "continuous_financial_quality_score",
            }
        },
        "finalists": finalists,
        "data_gaps": _data_gaps(candidates),
        "standard_validation": receipt,
        "conclusion": "watch_only" if finalists else "rejected",
        "known_limits": [
            "This is a statistical incremental screen, not a portfolio backtest or trading recommendation.",
            "Only field coverage, valid dates and cross-section size were inspected before the protocol freeze; no candidate IC or return was used for design.",
            "The 20/60-day forward returns overlap and use Newey-West lag equal to the horizon.",
            "Net-debt-to-equity is computed from balance-sheet levels and requires positive equity in both periods; the lagged value requires four consecutive quarters and missing quarters remain null.",
            "Financial availability uses the project statutory-deadline fallback and strict T+1 gate.",
            "Recent values are diagnostic only; selection uses training and validation.",
            "Industry and size neutralization must preserve positive training and validation IC.",
            "The candidate definition remains draft and no active version, orders or leverage are produced.",
        ],
        "negative_knowledge": _negative_knowledge(candidates, finalists),
        "output_policy": design["output_policy"],
    }


def render_markdown(payload: dict[str, Any]) -> str:
    lines = [
        "# R570 净负债权益比同比改善",
        "",
        "> 统计因子筛选，不是组合收益或交易结论；60 日主选，20 日确认，近期仅披露。",
        "> 预注册前只做覆盖率诊断，没有计算候选 IC；本轮是未污染协议确认。",
        "",
        "## 覆盖诊断",
        "",
        "| 字段 | 非空覆盖 | 解释 |",
        "| --- | ---: | --- |",
    ]
    for field, row in payload["event_diagnostics"].items():
        lines.append(
            f"| `{field}` | {row['non_null_ratio']:.2%} | {row['interpretation']} |"
        )
    lines += [
        "",
        "## 结果",
        "",
        "| 候选 | 周期 | 覆盖 | 有效日期 | 最小横截面 | train IC | validation IC | recent IC | 中性 validation IC | 增量 IC | 增量 p | q | stable7 相关 | 门槛 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for factor_id, row in sorted(payload["candidates"].items()):
        for horizon, trial in sorted(row["horizons"].items(), key=lambda item: int(item[0])):
            gate = row["gate"]["horizon_checks"][horizon]
            cov = trial["coverage"]
            inc = trial["incremental"]["train"]
            neutral = (
                trial["neutral_ic"].get("industry_size", {}).get("validation", {}).get(
                    "directional_ic"
                )
            )
            lines.append(
                f"| `{factor_id}` | {horizon}d | {cov['factor_non_null_ratio']:.2%} "
                f"| {cov['valid_dates']} | {cov['minimum_cross_section']} "
                f"| {trial['raw_ic']['train'].get('directional_ic')} "
                f"| {trial['raw_ic']['validation'].get('directional_ic')} "
                f"| {trial['raw_ic']['recent'].get('directional_ic')} "
                f"| {neutral} | {inc.get('directional_delta')} "
                f"| {inc.get('p_value')} | {trial.get('q_value')} "
                f"| {trial.get('correlation_to_stable7')} "
                f"| {'pass' if gate['pass'] else 'reject'} |"
            )
    lines += [
        "",
        "## 入选与缺口",
        "",
        f"- finalists：{payload['finalists'] if payload['finalists'] else '无'}",
        f"- data gaps：{payload['data_gaps'] if payload['data_gaps'] else '无'}",
        "",
        "## 负知识",
        "",
        *[f"- {item}" for item in payload["negative_knowledge"]],
        "",
        "## 边界",
        "",
        *[f"- {item}" for item in payload["known_limits"]],
        "",
    ]
    return "\n".join(lines)


def _verify_binding(root: Path) -> None:
    verify_sidecar(PREREG)
    prereg = json.loads(PREREG.read_text(encoding="utf-8"))
    if prereg["runner_sha256"] != sha256(Path(__file__).resolve()):
        raise RuntimeError("R570 runner hash no longer matches preregistration")
    for name, input_path in _input_paths(root).items():
        if sha256(input_path) != prereg["input_hashes"].get(name):
            raise RuntimeError(f"R570 input changed: {name}")
    if _tree_hash(root / "data" / "kline_daily_enriched") != prereg["input_hashes"].get(
        "kline_daily_enriched"
    ):
        raise RuntimeError("R570 enriched price panel changed")
    for factor_id in EXPECTED_CANDIDATES:
        path = root / CANDIDATE_ROOT.relative_to(ROOT) / f"{factor_id}.json"
        if sha256(path) != prereg["parameters"]["candidate_definitions"].get(factor_id):
            raise RuntimeError(f"R570 candidate changed: {factor_id}")


def freeze_preregistration(root: Path) -> Path:
    root = Path(root)
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        raise FileExistsError(f"R570 preregistration already exists: {PREREG}")
    design = scientific_design()
    candidate_definitions = {
        factor_id: sha256(
            root / CANDIDATE_ROOT.relative_to(ROOT) / f"{factor_id}.json"
        )
        for factor_id in EXPECTED_CANDIDATES
    }
    input_hashes = {name: sha256(path) for name, path in _input_paths(root).items()}
    input_hashes["kline_daily_enriched"] = _tree_hash(
        root / "data" / "kline_daily_enriched"
    )
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": design["question"],
        "hypothesis": design["hypothesis"],
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "data_source": "project_data_with_r526_pit_membership",
        "input_hashes": input_hashes,
        "parameters": {
            **design,
            "candidate_definitions": candidate_definitions,
            "candidates": list(EXPECTED_CANDIDATES),
        },
        "sample": design["windows"],
        "execution": design["execution"],
        "gates": design["gates"],
        "falsification_checks": [
            "selection_uses_training_and_validation_only",
            "recent_not_used_for_selection",
            "pre_freeze_only_coverage_diagnostics",
            "pit_membership_uses_r526_daily_snapshots",
            "financial_availability_uses_project_pit_and_t_plus_one",
            "four_consecutive_quarters_required",
            "missing_quarters_stay_null",
            "industry_and_size_neutralization_reported",
            "no_portfolio_return_claim",
        ],
        "output_policy": design["output_policy"],
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    _write_immutable(PREREG, raw)
    return PREREG


def publish_result(payload: dict[str, Any]) -> dict[str, Any]:
    prereg_hash = verify_sidecar(PREREG)
    prereg = json.loads(PREREG.read_text(encoding="utf-8"))
    result = ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": RESEARCH_ID,
            "research_type": RESEARCH_TYPE,
            "runner": RUNNER,
            "runner_sha256": prereg["runner_sha256"],
            "preregistration_sha256": prereg_hash,
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "conclusion": payload["conclusion"],
            "gate_results": {
                "finalists": payload["finalists"],
                "data_gaps": payload["data_gaps"],
                "selection_uses_recent": False,
            },
            "metrics": {
                "design": payload["design"],
                "baseline": payload["baseline"],
                "candidates": payload["candidates"],
                "controls": payload["controls"],
                "event_diagnostics": payload["event_diagnostics"],
                "finalists": payload["finalists"],
                "data_gaps": payload["data_gaps"],
                "known_limits": payload["known_limits"],
                "standard_validation": payload["standard_validation"],
                "output_policy": payload["output_policy"],
            },
            "source_result_hashes": [
                sha256(R547_RESULT),
                sha256(R543_RESULT),
                sha256(R530_RESULT),
            ],
            "formal_evidence": None,
            "known_limits": payload["known_limits"],
            "negative_knowledge": payload["negative_knowledge"],
            "output_policy": payload["output_policy"],
        }
    )
    return publish_research_artifacts(
        DATA,
        preregistration_path=PREREG,
        result=result,
        markdown=render_markdown(payload),
        operation="r570_net_debt_to_equity_improvement_published",
    ).__dict__


def _load_project_panel(root: Path) -> tuple[pl.DataFrame, pl.DataFrame, pl.DataFrame]:
    r547 = _load_module("research_r547_incremental_factor_screen")
    membership = r547._load_membership(root)
    panel = r547._load_price_panel(root, membership)
    panel = add_horizon_returns(panel, HORIZONS)
    snapshot = load_fundamental_snapshot(DATA)
    if snapshot is None:
        raise RuntimeError("R570 requires the project financial snapshot")
    panel = attach_fundamental_factors(panel, snapshot, [SOURCE_FACTOR])
    panel = panel.with_columns(pl.col(SOURCE_FACTOR).alias(FACTOR_ID))
    r530 = _load_module("research_r530_unified_factor_library_mc")
    context = r530._load_context(root, membership)
    context.prices = panel
    context.extended["prices"] = panel
    core = r547._stable_core(root, context, membership)
    base = core.with_columns(pl.col("factor_value").alias("_base_pct")).select(
        "symbol", "date", "_base_pct"
    )
    for horizon in HORIZONS:
        panel = panel.with_columns(
            pl.col(FACTOR_ID).alias(_factor_column(horizon))
        )
    return panel, base, snapshot


def run_study(root: Path) -> dict[str, Any]:
    _verify_binding(root)
    panel, base, _snapshot = _load_project_panel(root)
    candidates = {
        FACTOR_ID: {
            "factor_id": FACTOR_ID,
            "label": "R570 净负债权益比同比改善",
            "kind": "candidate",
            "horizons": {
                str(horizon): _evaluate_horizon(base, panel, horizon)
                for horizon in HORIZONS
            },
        }
    }
    return build_payload(base=base, candidates=candidates, panel=panel)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--coverage-only", action="store_true")
    args = parser.parse_args()
    if args.freeze_preregistration:
        path = freeze_preregistration(ROOT)
        print(json.dumps({"preregistration": path.relative_to(ROOT).as_posix()}))
        return 0
    if args.preflight:
        print(
            json.dumps(
                scientific_design(), ensure_ascii=False, indent=2, sort_keys=True
            )
        )
        return 0
    if args.coverage_only:
        load_candidate_definitions(ROOT)
        panel, base, _snapshot = _load_project_panel(ROOT)
        coverage = {
            factor_id: {
                str(horizon): _coverage(panel, _factor_column(horizon))
                for horizon in HORIZONS
            }
            for factor_id in EXPECTED_CANDIDATES
        }
        print(
            json.dumps(
                {
                    "research_id": RESEARCH_ID,
                    "coverage": coverage,
                    "baseline_rows": base.height,
                },
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
        )
        return 0
    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R570 result already exists; immutable publication")
    load_candidate_definitions(ROOT)
    payload = run_study(ROOT)
    published = publish_result(payload)
    print(json.dumps(published, ensure_ascii=False, default=str, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
