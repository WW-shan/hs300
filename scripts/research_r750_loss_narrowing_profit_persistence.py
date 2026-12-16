#!/usr/bin/env python3
"""R750: fixed loss narrowing and three-quarter profit persistence candidates.

The default CLI only checks definitions, coverage and prepared score bindings.
It never freezes, registers or publishes research. Formal execution is an
explicit Python entry point for the integrating caller after preregistration.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import numpy as np
import polars as pl

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from app.backtest.fundamentals import (  # noqa: E402
    _deadline_expr,
    _flow_announcement,
    _latest_effective_snapshot,
    _pit_expr,
    _quarterly_flow,
)
from app.factor_research.neutralization import add_cross_sectional_rank  # noqa: E402

RESEARCH_ID = "R750"
RESEARCH_TYPE = "diagnostic_simulation"
PREFIX = "r750_loss_narrowing_profit_persistence"
RUNNER = "scripts/research_r750_loss_narrowing_profit_persistence.py"
RESEARCH_PREREGISTRATION = f"data/factor_research/research/{PREFIX}_preregistration.json"
PLAN = "docs/research-audits/2026-12-17-r750-loss-narrowing-profit-persistence-plan.md"
PREREG = ROOT / RESEARCH_PREREGISTRATION
TEST_FILE = "backend/tests/test_research_r750_loss_narrowing_profit_persistence.py"
B5, B6 = "b5_loss_narrowing", "b6_profit_persistence"
CONTROL, WEIGHT = "static13_cq", 0.05
CANDIDATES = {factor: f"static13_cq_{factor}_high_w0p05" for factor in (B5, B6)}
RANKS = {B5: "_r750_b5_high_rank", B6: "_r750_b6_high_rank"}
START, END = date(2022, 5, 5), date(2026, 11, 5)
WINDOWS = {
    "f1": (START, date(2022, 12, 31)),
    "f2": (date(2023, 1, 1), date(2023, 12, 31)),
    "f3": (date(2024, 1, 1), date(2024, 12, 31)),
    "train": (START, date(2024, 12, 31)),
    "validation": (date(2025, 1, 1), date(2025, 10, 13)),
    "recent": (date(2025, 10, 14), END),
    "full": (START, END),
}
FOLDS = ("f1", "f2", "f3")
OUTER = ("train", "validation", "recent", "full")
R630_RESULT = "data/factor_research/research/r630_fixed_current_universe_evaluation_result.json"
R630_SHA256 = "76dcd7b462c2ddaa6379b997d69a4d19747f88413d23f17c46a95922cef07c7b"
R714_PREREG = "data/factor_research/research/r714_financial_correction_replay_preregistration.json"
R714_RESULT = "data/factor_research/research/r714_financial_correction_replay_result.json"
R714_SHA256 = "47aead570e24d01b2d8e8b2148e39277a546f6553178945f4a300096a6d0fdd9"


def _reports(frame: pl.DataFrame, value: str) -> pl.DataFrame:
    required = {"symbol", "period_end", "announce_date", value}
    if missing := required - set(frame.columns):
        raise ValueError(f"financial reports missing columns: {sorted(missing)}")
    normalized = frame.select(
        pl.col("symbol").cast(pl.String),
        pl.col("period_end").cast(pl.String).str.slice(0, 10).str.to_date(strict=False),
        pl.col("announce_date").cast(pl.String).str.slice(0, 10).str.to_date(strict=False),
        pl.col(value).cast(pl.Float64),
    )
    if normalized.select(pl.any_horizontal(pl.col("symbol").is_null(), pl.col("period_end").is_null()).any()).item():
        raise ValueError("financial report has unknown symbol or period_end")
    return (
        normalized.with_columns(
            pl.when(pl.col(value).is_finite()).then(pl.col(value)).otherwise(None).alias(value),
        )
        .sort(["symbol", "period_end", "announce_date"], nulls_last=False)
        .unique(subset=["symbol", "period_end"], keep="last", maintain_order=True)
        .sort(["symbol", "period_end"])
        .with_columns(
            (pl.col("period_end").dt.year() * 4 + pl.col("period_end").dt.quarter()).alias("_period"),
            _pit_expr("announce_date").alias("_pit"),
            (_deadline_expr() + pl.duration(days=3)).alias("_common_available"),
        )
    )


def quarterly_events(income: pl.DataFrame, balance: pl.DataFrame) -> pl.DataFrame:
    """Return one event per actual income report, retaining invalid/null events.

    *_available are pre-T+1 reconstruction dates. *_effective include exactly
    one natural day. There are no synthetic reports for absent future quarters.
    """
    profit = _reports(income, "operating_profit").with_columns(
        pl.col("_pit").alias("_announce_income"),
        _quarterly_flow("operating_profit").alias("_q_op"),
    ).with_columns(
        pl.when(pl.col("_q_op").is_finite())
        .then(_flow_announcement("income", quarters=1))
        .otherwise(None).alias("_q_available"),
        pl.max_horizontal("_pit", "_common_available").alias("_event_available"),
    )
    assets = _reports(balance, "total_assets").select(
        "symbol", (pl.col("_period") + 4).alias("_period"),
        "total_assets", pl.col("_pit").alias("_asset_available"),
    )
    year_ago = profit.select(
        "symbol", (pl.col("_period") + 4).alias("_period"),
        pl.col("_q_op").alias("_year_ago_q_op"),
        pl.col("_q_available").alias("_year_ago_available"),
    )
    current = profit.join(assets, on=["symbol", "_period"], how="left", validate="1:1").join(
        year_ago, on=["symbol", "_period"], how="left", validate="1:1",
    )
    valid_loss = pl.col("_q_op").is_finite() & (pl.col("total_assets") > 0)
    valid_g = valid_loss & pl.col("_year_ago_q_op").is_finite()
    current = current.with_columns(
        pl.when(valid_loss).then(-pl.col("_q_op") / pl.col("total_assets"))
        .otherwise(None).alias("_loss_rate"),
        pl.when(valid_g).then((pl.col("_q_op") - pl.col("_year_ago_q_op")) / pl.col("total_assets"))
        .otherwise(None).alias("_g"),
        pl.max_horizontal("_q_available", "_asset_available", "_common_available").alias("_loss_available"),
        pl.max_horizontal("_q_available", "_year_ago_available", "_asset_available", "_common_available")
        .alias("_g_available"),
    )
    previous = current.select(
        "symbol", (pl.col("_period") + 1).alias("_period"),
        pl.col("_q_op").alias("_previous_q_op"),
        pl.col("_loss_rate").alias("_previous_loss_rate"),
        pl.col("_loss_available").alias("_previous_loss_available"),
        pl.col("_g").alias("_previous_g"),
        pl.col("_g_available").alias("_previous_g_available"),
    )
    two_ago = current.select(
        "symbol", (pl.col("_period") + 2).alias("_period"),
        pl.col("_g").alias("_two_ago_g"),
        pl.col("_g_available").alias("_two_ago_g_available"),
    )
    joined = current.join(previous, on=["symbol", "_period"], how="left", validate="1:1").join(
        two_ago, on=["symbol", "_period"], how="left", validate="1:1",
    ).with_columns(
        pl.when(
            (pl.col("_q_op") < 0) & (pl.col("_previous_q_op") < 0)
            & pl.col("_loss_rate").is_finite() & pl.col("_previous_loss_rate").is_finite()
        ).then(pl.col("_previous_loss_rate") - pl.col("_loss_rate")).otherwise(None).alias(B5),
        pl.when(pl.all_horizontal(pl.col(name).is_finite() for name in ("_g", "_previous_g", "_two_ago_g")))
        .then(pl.min_horizontal("_g", "_previous_g", "_two_ago_g")).otherwise(None).alias(B6),
    ).with_columns(
        # A known uncomputable new report clears the old value at its own
        # common deadline, without waiting for missing historical dependencies.
        pl.when(pl.col(B5).is_finite())
        .then(pl.max_horizontal("_loss_available", "_previous_loss_available"))
        .otherwise(pl.col("_event_available")).alias("_b5_available"),
        pl.when(pl.col(B6).is_finite())
        .then(pl.max_horizontal("_g_available", "_previous_g_available", "_two_ago_g_available"))
        .otherwise(pl.col("_event_available")).alias("_b6_available"),
    )
    return joined.with_columns(
        (pl.col("_b5_available") + pl.duration(days=1)).alias("_b5_effective"),
        (pl.col("_b6_available") + pl.duration(days=1)).alias("_b6_effective"),
    ).sort(["symbol", "period_end"])


def attach_daily_factors(grid: pl.DataFrame, events: pl.DataFrame) -> pl.DataFrame:
    """Attach latest actual report states, including nulls and their dates."""
    daily = grid.select("date", "symbol").with_columns(
        pl.col("date").cast(pl.Date), pl.col("symbol").cast(pl.String),
    ).sort(["symbol", "date"])
    if daily.unique(["date", "symbol"]).height != daily.height:
        raise ValueError("daily candidate grid contains duplicate symbol/date rows")
    for factor, short in ((B5, "b5"), (B6, "b6")):
        available = f"_{short}_available"
        snapshot = _latest_effective_snapshot(events, available, [factor]).rename({
            "period_end": f"_{short}_period_end", "_effective": f"_{short}_effective",
        })
        daily = daily.join_asof(
            snapshot.sort(["symbol", f"_{short}_effective"]),
            left_on="date", right_on=f"_{short}_effective", by="symbol",
            strategy="backward", check_sortedness=False,
        ).with_columns(
            (pl.col("date") - pl.col(f"_{short}_period_end")).dt.total_days().alias(f"_{short}_report_age_days"),
            (pl.col("date") - pl.col(f"_{short}_effective")).dt.total_days().alias(f"_{short}_event_age_days"),
        )
    return daily.sort(["date", "symbol"])


def add_candidate_scores(
    panel: pl.DataFrame, *, core_columns: Sequence[str],
    cash_rank_column: str = "_r657_rank_cash_quality_residual", control_column: str = CONTROL,
) -> pl.DataFrame:
    """Validate frozen control semantics and add two separate rank/n legs."""
    from research_r664_factor_reuse import _composite_score_expr
    from research_r715_core_factor_ablation import _core_score

    if not core_columns:
        raise ValueError("control requires core columns")
    numerator, denominator, _ = _core_score(tuple(core_columns))
    cash_valid = pl.col(cash_rank_column).is_not_null() & pl.col(cash_rank_column).is_finite()
    scored = panel.with_columns(
        (numerator + pl.when(cash_valid).then(0.25 * pl.col(cash_rank_column)).otherwise(0.0)).alias("_r750_base_num"),
        (denominator + pl.when(cash_valid).then(0.25).otherwise(0.0)).alias("_r750_base_den"),
        *[pl.when(pl.col(factor).is_finite()).then(pl.col(factor)).otherwise(None).alias(factor) for factor in CANDIDATES],
    ).with_columns(
        _composite_score_expr(numerator=pl.col("_r750_base_num"), denominator=pl.col("_r750_base_den"))
        .alias("_r750_control_check"),
    )
    actual, expected = (scored[name].cast(pl.Float64).to_numpy() for name in ("_r750_control_check", control_column))
    if not np.array_equal(np.isfinite(actual), np.isfinite(expected)) or not np.allclose(actual, expected, rtol=0, atol=1e-10, equal_nan=True):
        raise RuntimeError("R750 control reconstruction differs from authoritative control")
    for factor, candidate in CANDIDATES.items():
        scored = add_cross_sectional_rank(scored, factor, output_column=RANKS[factor])
        scored = scored.with_columns(
            pl.when(pl.col(control_column).is_finite() & pl.col(RANKS[factor]).is_not_null())
            .then(_composite_score_expr(
                numerator=pl.col("_r750_base_num"), denominator=pl.col("_r750_base_den"),
                candidate_rank=pl.col(RANKS[factor]), candidate_weight=WEIGHT,
            )).otherwise(pl.col(control_column)).alias(candidate),
        )
    return scored


def run_rows() -> list[dict[str, str]]:
    return [
        {"variant": variant, "window": window, "cost": cost}
        for variant in (CONTROL, *CANDIDATES.values())
        for cost, windows in (("2x", tuple(WINDOWS)), ("3x", OUTER), ("5x", ("full",)))
        for window in windows
    ]


def _number(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) else None


def select_candidates(points: list[dict[str, Any]], *, strict: bool = False) -> dict[str, Any]:
    """Select from the fixed train folds; strict mode requires both candidates."""
    evaluated, seen = [], set()
    for point in points:
        variant = point["variant"]
        if variant not in CANDIDATES.values() or variant in seen:
            raise ValueError(f"unknown or duplicate R750 selection variant: {variant}")
        seen.add(variant)

        def fold_values(current_point: dict[str, Any], name: str) -> list[float | None]:
            return [_number((current_point.get(name) or {}).get(fold)) for fold in FOLDS]

        excess = fold_values(point, "fold_incremental_excess_annual")
        candidate = fold_values(point, "fold_candidate_total_return")
        control = fold_values(point, "fold_control_total_return")
        mean_excess = sum(excess) / 3 if all(value is not None for value in excess) else None
        if mean_excess is not None and not math.isfinite(mean_excess):
            mean_excess = None
        compounded = None
        if all(value is not None for value in [*candidate, *control]):
            try:
                compounded = (
                    math.prod(1 + value for value in candidate)
                    - math.prod(1 + value for value in control)
                )
            except OverflowError:
                compounded = None
            if compounded is not None and not math.isfinite(compounded):
                compounded = None
        sharpes = fold_values(point, "fold_incremental_sharpe")
        mdds = fold_values(point, "fold_candidate_max_drawdown")
        mean_sharpe = sum(sharpes) / 3 if all(value is not None for value in sharpes) else None
        if mean_sharpe is not None and not math.isfinite(mean_sharpe):
            mean_sharpe = None
        worst_mdd = min(mdds) if all(value is not None for value in mdds) else None
        if worst_mdd is not None and not math.isfinite(worst_mdd):
            worst_mdd = None
        evaluated.append({
            **point, "mean_incremental_excess_annual": mean_excess,
            "compounded_incremental_return": compounded, "mean_incremental_sharpe": mean_sharpe,
            "worst_fold_max_drawdown": worst_mdd,
            "eligible": mean_excess is not None and mean_excess > 0 and compounded is not None and compounded > 0,
        })
    if strict and seen != set(CANDIDATES.values()):
        raise ValueError(f"R750 requires both candidates exactly: {sorted(seen)}")

    def rank(value: Any) -> float:
        return number if (number := _number(value)) is not None else -math.inf

    dimensions = ("mean_incremental_excess_annual", "mean_incremental_sharpe", "worst_fold_max_drawdown")
    eligible = [point for point in evaluated if point["eligible"]]
    frontier = [point for point in eligible if not any(
        all(rank(other[key]) >= rank(point[key]) for key in dimensions)
        and any(rank(other[key]) > rank(point[key]) for key in dimensions)
        for other in eligible
    )]
    order = tuple(CANDIDATES.values())
    frontier.sort(key=lambda point: (
        *[-rank(point[key]) for key in (dimensions[0], "compounded_incremental_return", *dimensions[1:])],
        order.index(point["variant"]),
    ))
    return {
        "selected_variant": frontier[0]["variant"] if frontier else None,
        "pareto_frontier": [point["variant"] for point in frontier],
        "points": evaluated,
        "selection_scope": "train_f1_f2_f3_2x_candidate_minus_control",
        "validation_used_for_selection": False,
        "recent_used_for_selection": False,
    }


def validation_confirmation(selection: Mapping[str, Any], runs: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    selected = selection.get("selected_variant")
    candidate = control = delta = None
    if selected is not None:
        if selected not in CANDIDATES.values():
            raise ValueError("unknown R750 selected variant")
        candidate = _number(runs.get(f"{selected}|validation|2x", {}).get("profile", {}).get("annualized_excess"))
        control = _number(runs.get(f"{CONTROL}|validation|2x", {}).get("profile", {}).get("annualized_excess"))
        if candidate is not None and control is not None:
            delta = candidate - control
            if not math.isfinite(delta):
                delta = None
    confirmed = selected is not None and candidate is not None and candidate > 0 and delta is not None and delta > 0
    status = "confirmed_positive" if confirmed else "not_confirmed" if selected else "not_run_as_confirmation"
    return {
        "selected_variant": selected,
        "validation_confirmed": confirmed,
        "status": status,
        "not_run_as_confirmation": selected is None,
        "reselect_performed": False,
        "validation_window_status": "disclosure_only_not_confirmation" if selected is None else status,
        "candidate_annualized_excess": candidate,
        "control_annualized_excess": control,
        "incremental_annualized_excess": delta,
    }


def _module(name: str) -> Any:
    import importlib

    return importlib.import_module(name)


def _sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _canonical_sha256(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def _stable_json(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _stable_json(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_stable_json(item) for item in value]
    if isinstance(value, float):
        return round(value, 8) if math.isfinite(value) else None
    return value


def _read_financial(path: Path, columns: Sequence[str], symbols: Sequence[str]) -> pl.DataFrame:
    frame = pl.read_parquet(path, columns=["symbol", "period_end", "announce_date", *columns])
    return frame.filter(
        pl.col("symbol").cast(pl.String).is_in(list(symbols))
        & pl.col("period_end").is_not_null()
        & (pl.col("period_end").cast(pl.String).str.slice(0, 10).str.to_date(strict=False) <= END)
    ).with_columns(
        pl.col("symbol").cast(pl.String),
        pl.col("period_end").cast(pl.String).str.slice(0, 10).str.to_date(strict=False),
        pl.col("announce_date").cast(pl.String).str.slice(0, 10).str.to_date(strict=False),
        *[pl.col(column).cast(pl.Float64) for column in columns],
    )


def _load_symbols() -> list[str]:
    frozen = ROOT / R630_RESULT
    if _sha256(frozen) != R630_SHA256:
        raise RuntimeError("R630 frozen result mismatch")
    symbols = sorted(json.loads(frozen.read_bytes())["metrics"]["universe"]["selected_symbols"])
    if len(symbols) != 283 or len(set(symbols)) != 283:
        raise RuntimeError("R630 frozen universe is not 283 unique symbols")
    return symbols


def _runtime_binding() -> dict[str, Any]:
    baseline = _module("research_r714_financial_correction_replay")
    from tivelo_backtest.legacy import simulator

    current = baseline.r710.runtime.runtime_version()
    implementation = Path(simulator.__file__).resolve()
    return dict(
        files=current["code_files"],
        required_files=[
            "backtest/engine.py",
            "backtest/strategy.py",
            "backtest/matrix.py",
            "strategy/engine.py",
            "strategy/scoring.py",
        ],
        score_weight_implementation={
            "path": baseline.r710.runtime.SCORE_WEIGHT_IMPLEMENTATION,
            "sha256": baseline.r710.runtime.sha256(implementation),
        },
        **{
            key: current[key]
            for key in ("code_sha256", "application", "python", "polars", "numpy")
        },
    )


def _prepare_loaded(score_frame: pl.DataFrame, data: Mapping[str, Any]) -> dict[str, Any]:
    r654 = _module("research_r654_high_return_residual_composition")
    r630 = _module("research_r630_fixed_current_universe_evaluation")
    p5 = data["p5"]
    fields = [CONTROL, *CANDIDATES.values()]
    original_windows = dict(data["prepared_by_window"])
    for fold in r654._folds():
        original_windows[fold["id"]] = r654._r644()._r578()._prepare(
            data["runtime_fixed"], data["service"], data["panel"], fold["start"], fold["end"]
        )
    prepared: dict[str, Any] = {}
    previews: dict[str, Any] = {}
    bindings: dict[str, dict[str, str]] = {}
    for window, original in original_windows.items():
        item = p5._extend_prepared_with_panel(original, score_frame, fields)
        prepared[window] = item
        previews[window] = r630._prepared_preview(item)
        bindings[window] = {
            field: r630.array_digest(item.market_data.fields[field]) for field in fields
        }
    return {
        **data,
        "root": ROOT,
        "panel": score_frame,
        "prepared_by_window": prepared,
        "prepared_matrix": previews,
        "score_binding": bindings,
        "current_runtime_binding": _runtime_binding(),
    }


def build_scores() -> tuple[dict[str, Any], dict[str, Any]]:
    baseline = _module("research_r714_financial_correction_replay")
    r654 = _module("research_r654_high_return_residual_composition")
    r657 = _module("research_r657a_k6_cash_quality")
    r715 = _module("research_r715_core_factor_ablation")
    from app.data_quality.kline_partitions import non_trading_day_filter

    data = baseline.base()
    work, _ = baseline._work_panel(old=False)
    r632 = r654._r644()._r632b()
    original = r632.build_work_panel
    try:
        r632.build_work_panel = lambda *args, **kwargs: (work, {})
        panel, _ = r654._build_injection_panel(data["panel"], data["candidate_panel"], data["universe"])
    finally:
        r632.build_work_panel = original
    panel = panel.with_columns(
        pl.col("_r654_rank_ep_raw").cast(pl.Float64).alias("_r657_rank_ep_raw"),
        pl.col("_r654_rank_cash_quality_raw").cast(pl.Float64).alias("_r657_rank_cash_quality_raw"),
    )
    panel, cash_diagnostics = r657.materialize_cash_quality_scores(panel)
    symbols = _load_symbols()
    income = _read_financial(ROOT / "data/financials/income/part.parquet", ["operating_profit"], symbols)
    balance = _read_financial(ROOT / "data/financials/balance_sheet/part.parquet", ["total_assets"], symbols)
    events = quarterly_events(income, balance)
    grid = panel.filter(non_trading_day_filter() & (pl.col("date") <= END)).select("date", "symbol")
    daily = attach_daily_factors(grid, events).select("date", "symbol", B5, B6)
    panel = panel.join(daily, on=["date", "symbol"], how="left", validate="1:1")
    r664 = _module("research_r664_factor_reuse")
    numerator, denominator, _ = r715._core_score(r715._core_columns())
    cash_valid = pl.col("_r657_rank_cash_quality_residual").is_finite()
    panel = panel.with_columns(
        (
            numerator
            + pl.when(cash_valid).then(0.25 * pl.col("_r657_rank_cash_quality_residual")).otherwise(0.0)
        ).alias("_r750_base_num"),
        (denominator + pl.when(cash_valid).then(0.25).otherwise(0.0)).alias("_r750_base_den"),
    ).with_columns(
        r664._composite_score_expr(
            numerator=pl.col("_r750_base_num"), denominator=pl.col("_r750_base_den")
        ).alias(CONTROL)
    )
    scored = add_candidate_scores(panel, core_columns=r715._core_columns())
    score_frame = scored.select("date", "symbol", CONTROL, *CANDIDATES.values()).sort(["date", "symbol"])
    if score_frame.height == 0 or score_frame.unique(["date", "symbol"]).height != score_frame.height:
        raise RuntimeError("R750 score frame is empty or has duplicate keys")
    expected = scored.select("date", "symbol").sort(["date", "symbol"])
    if not score_frame.select("date", "symbol").equals(expected):
        raise RuntimeError("R750 score frame axis mismatch")
    loaded = _prepare_loaded(score_frame, data)
    r714_pre = json.loads((ROOT / R714_PREREG).read_bytes())
    expected_bindings = r714_pre["parameters"]["prepared_matrix_binding"]["score_binding"]
    for window in WINDOWS:
        if window not in loaded["score_binding"]:
            raise RuntimeError(f"R750 prepared window missing: {window}")
        if loaded["score_binding"][window][CONTROL] != expected_bindings[window][CONTROL]:
            raise RuntimeError(f"R750 control score differs from frozen R714 for {window}")
    diagnostics = {
        "symbols": len(symbols),
        "rows": score_frame.height,
        "event_rows": events.height,
        "daily_factor_rows": daily.height,
        "b5_non_null_quarters": int(events[B5].is_not_null().sum()),
        "b6_non_null_quarters": int(events[B6].is_not_null().sum()),
        "b5_non_null_stock_days": int(scored[B5].is_not_null().sum()),
        "b6_non_null_stock_days": int(scored[B6].is_not_null().sum()),
        "cash_quality_diagnostics": cash_diagnostics,
        "control_matches_r714": True,
        "score_fingerprint": _canonical_sha256(loaded["score_binding"]),
    }
    return loaded, diagnostics


def _config_for(loaded: Mapping[str, Any], row: Mapping[str, str]) -> Any:
    r533 = _module("research_r533_core_formal_portfolio")
    start, end = WINDOWS[row["window"]]
    prepared = loaded["prepared_by_window"][row["window"]]
    config = r533.build_formal_config(
        loaded["p5"],
        prepared,
        start=start,
        end=end,
        max_positions=10,
        max_hold_days=60,
        cost_label=row["cost"],
        score_field=row["variant"],
    )
    config.overrides = {
        **(config.overrides or {}),
        "stop_loss": -0.12,
        "trailing_stop": None,
    }
    config.params = {
        **(config.params or {}),
        "industry_by_symbol": loaded["runtime_fixed"]["industries"],
        "max_industry_positions": 3,
        "top_rank": 20,
        "scoring": {row["variant"]: 1.0},
        "directions": {row["variant"]: "high"},
    }
    config.position_sizing = "equal"
    config.position_policy = None
    config.position_policy_params = None
    config.max_exposure_pct = 1.0
    config.hs300 = False
    return config


def _config_checks(
    loaded: Mapping[str, Any], config: Any, prepared: Any, row: Mapping[str, str]
) -> dict[str, bool]:
    params = config.params or {}
    overrides = config.overrides or {}
    start, end = WINDOWS[row["window"]]
    return {
        "window_start": config.start == start,
        "window_end": config.end == end,
        "max_positions": config.max_positions == 10,
        "position_sizing": config.position_sizing == "equal",
        "max_exposure": config.max_exposure_pct == 1.0,
        "hs300_false": config.hs300 is False,
        "max_hold_days": overrides.get("max_hold_days") == 60,
        "stop_loss": _number(overrides.get("stop_loss")) == -0.12,
        "trailing_stop": overrides.get("trailing_stop") is None,
        "matching": config.matching == "open_t+1",
        "entry_fill": config.entry_fill == "open_t+1",
        "exit_fill": config.exit_fill == "open_t+1",
        "top_rank": params.get("top_rank") == 20,
        "industry_cap": params.get("max_industry_positions") == 3,
        "scoring": params.get("scoring") == {row["variant"]: 1.0},
        "directions": params.get("directions") == {row["variant"]: "high"},
        "prepared_signature": prepared.signature == loaded["service"]._matrix_prepare_signature(config),
    }


def _verify_formal_manifest(loaded: Mapping[str, Any], evidence: Mapping[str, Any], label: str) -> tuple[str, str]:
    formal = evidence.get("formal_status") or {}
    path = str(formal.get("manifest_path") or "")
    digest = str(formal.get("manifest_sha256") or "")
    if not path.startswith("backtest_runs/") or not digest:
        raise RuntimeError(f"R750:{label}: malformed manifest evidence")
    manifest_file = ROOT / "data" / path
    if not manifest_file.is_file() or _sha256(manifest_file) != digest:
        raise RuntimeError(f"R750:{label}: manifest missing or hash mismatch")
    manifest = json.loads(manifest_file.read_bytes())
    if manifest.get("run_id") != formal.get("run_id"):
        raise RuntimeError(f"R750:{label}: manifest run_id mismatch")
    runtime = manifest.get("runtime") or {}
    binding = loaded["current_runtime_binding"]
    if runtime.get("code_sha256") != binding.get("code_sha256") or runtime.get("code_files") != binding.get("files"):
        raise RuntimeError(f"R750:{label}: runtime binding mismatch")
    for field in ("application", "python", "polars", "numpy"):
        if runtime.get(field) != binding.get(field):
            raise RuntimeError(f"R750:{label}: runtime {field} mismatch")
    return path, digest


def formal_runs(loaded: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    baseline = _module("research_r714_financial_correction_replay")
    from app.factor_research.evidence_guard import formal_run, require_formal_evidence

    benchmark = baseline.r710.runtime.base._r644()._r554()
    hs300 = benchmark._load_hs300_returns(loaded["service"])
    equal_weight = benchmark._load_equal_weight_returns(loaded["candidate_panel"])
    runs: dict[str, dict[str, Any]] = {}
    for row in run_rows():
        key = f"{row['variant']}|{row['window']}|{row['cost']}"
        config = _config_for(loaded, row)
        prepared = loaded["prepared_by_window"][row["window"]]
        checks = _config_checks(loaded, config, prepared, row)
        if not all(checks.values()):
            raise RuntimeError(f"R750:{key}: config checks failed: {checks}")
        label = f"r750_{row['variant']}_{row['window']}_{row['cost']}"
        result = formal_run(
            loaded["service"], config, prepared=prepared, label=label, data_dir=ROOT / "data"
        )
        if result.error:
            raise RuntimeError(f"R750:{key}: {result.error}")
        evidence = require_formal_evidence(result, label=label, data_dir=ROOT / "data")
        manifest_path, manifest_sha = _verify_formal_manifest(loaded, evidence, label)
        stats = loaded["p5"]._select_stats(result.stats)
        trades = [
            trade if isinstance(trade, dict) else loaded["service"]._trade_to_dict(trade)
            for trade in result.trades
        ]
        run = {
            "variant": row["variant"],
            "window": row["window"],
            "cost": row["cost"],
            "start": str(WINDOWS[row["window"]][0]),
            "end": str(WINDOWS[row["window"]][1]),
            "curve": list(result.equity_curve),
            "stats": stats,
            "trades": trades,
            "trade_count": len(trades),
            "run_id": evidence["formal_status"]["run_id"],
            "manifest_path": manifest_path,
            "manifest_sha256": manifest_sha,
            "formal_status": evidence["formal_status"],
            "execution_checks": checks,
        }
        run["metrics"] = baseline.r630._run_metrics(run, hs300, equal_weight)
        run["profile"] = baseline.r708.aligned_profile(run, hs300)
        runs[key] = run
    return runs


def _standard_validation_declaration() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "suite_version": "v1",
        "artifacts": [],
        "gbm": {
            "required": False,
            "status": "not_applicable",
            "reason": "Fixed historical diagnostic only; no synthetic market claim.",
        },
        "parameter_mc": {
            "required": False,
            "status": "fixed_frozen",
            "reason": "Two fixed candidates B5/B6 with fixed high direction and 0.05 weight; no parameter grid.",
        },
    }


def _candidate_point(runs: Mapping[str, Mapping[str, Any]], variant: str) -> dict[str, Any]:
    r664 = _module("research_r664_factor_reuse")
    fold_excess: dict[str, float] = {}
    fold_candidate_total: dict[str, float] = {}
    fold_control_total: dict[str, float] = {}
    fold_sharpe: dict[str, float | None] = {}
    fold_mdd: dict[str, float | None] = {}
    for fold in FOLDS:
        candidate = runs[f"{variant}|{fold}|2x"]
        control = runs[f"{CONTROL}|{fold}|2x"]
        fold_excess[fold] = float(candidate["metrics"]["excess_hs300_annual"]) - float(
            control["metrics"]["excess_hs300_annual"]
        )
        fold_candidate_total[fold] = float(candidate["stats"]["total_return"])
        fold_control_total[fold] = float(control["stats"]["total_return"])
        difference = r664._aligned_daily_return_difference(dict(candidate), dict(control))
        fold_sharpe[fold] = r664._incremental_sharpe(difference)
        fold_mdd[fold] = _number(candidate["stats"].get("max_drawdown"))
    return {
        "variant": variant,
        "fold_incremental_excess_annual": fold_excess,
        "fold_candidate_total_return": fold_candidate_total,
        "fold_control_total_return": fold_control_total,
        "fold_incremental_sharpe": fold_sharpe,
        "fold_candidate_max_drawdown": fold_mdd,
    }


def _parameter_grid_point(runs: Mapping[str, Mapping[str, Any]], variant: str) -> dict[str, Any]:
    r664 = _module("research_r664_factor_reuse")
    train = runs[f"{variant}|train|2x"]["profile"]
    return {
        "parameter": variant,
        "params": {"weight": WEIGHT, "direction": "high", "max_positions": 10, "industry_cap": 3},
        "train": {
            "stats": {
                "annual_return": float(train["annualized_return"]),
                "max_drawdown": float(train["max_drawdown"]),
            },
            "metrics": {
                "excess_hs300_annual": float(train["annualized_excess"]),
                "excess_sharpe": _number(train.get("excess_sharpe")),
            },
        },
        "validation": r664._cost_view(runs[f"{variant}|validation|2x"], cost="2x"),
        "recent": r664._cost_view(runs[f"{variant}|recent|2x"], cost="2x"),
        "fold_point": _candidate_point(runs, variant),
    }


def analyse(runs: Mapping[str, dict[str, Any]]) -> tuple[dict[str, Any], list[tuple[str, bytes]], Any]:
    from app.factor_research.standard_parameter_mc import (
        bootstrap_equity_curve,
        build_standard_parameter_artifacts,
    )
    from app.factor_research.standard_validation import (
        build_standard_validation_receipt,
        check_standard_validation_constraints,
    )

    selection = select_candidates(
        [_candidate_point(runs, variant) for variant in CANDIDATES.values()], strict=True
    )
    validation = validation_confirmation(selection, runs)
    bootstraps: dict[str, Any] = {}
    for variant in CANDIDATES.values():
        seed = 1505 if variant == CANDIDATES[B5] else 1506
        bootstraps[variant] = {
            "status": "complete",
            "method": "moving_block_bootstrap",
            "block_size": 20,
            "bootstrap_paths": 2000,
            "not_gated": True,
            "seed": seed,
            "windows": {
                f"{window}_2x": bootstrap_equity_curve(
                    runs[f"{variant}|{window}|2x"]["curve"],
                    block_size=20,
                    bootstrap_paths=2000,
                    seed=seed,
                )
                for window in OUTER
            },
        }
    selected = selection["selected_variant"]
    bootstrap_for_plot = bootstraps.get(selected) if selected else {
        **bootstraps[CANDIDATES[B5]],
        "status": "not_run_as_confirmation",
        "artifact_scope": "diagnostic_fixed_B5_no_winner",
    }
    parameter_mc = {
        "status": "fixed_frozen",
        "reason": "Two fixed candidates B5/B6 with fixed high direction and 0.05 weight; no parameter grid.",
        "selection_policy": "fixed_frozen_train_pareto_disclosed",
        "recent_used_for_selection": False,
        "grid_size": 2,
        "grid": [_parameter_grid_point(runs, variant) for variant in CANDIDATES.values()],
        "selected": selected,
        "bootstrap": bootstrap_for_plot,
        "bootstrap_by_candidate": bootstraps,
        "artifacts": [],
    }
    with TemporaryDirectory(prefix="r750_artifacts_") as directory:
        artifact_dir = Path(directory)
        built = build_standard_parameter_artifacts(
            {"points": parameter_mc["grid"], "bootstrap": bootstrap_for_plot},
            artifact_dir,
            prefix=PREFIX,
        )
        artifacts = [dict(item) for item in built]
        attachments = [
            (str(item["path"]), (artifact_dir / str(item["path"])).read_bytes()) for item in artifacts
        ]
    parameter_mc["artifacts"] = artifacts
    receipt = build_standard_validation_receipt(
        _standard_validation_declaration()["gbm"], parameter_mc, artifacts=artifacts
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"R750 standard validation failed: {checked['errors']}")
    public_runs = []
    for row in run_rows():
        key = f"{row['variant']}|{row['window']}|{row['cost']}"
        run = runs[key]
        public_runs.append({
            **row,
            "run_id": run["run_id"],
            "manifest_path": run["manifest_path"],
            "manifest_sha256": run["manifest_sha256"],
            "formal_status": run["formal_status"],
            "profile": run["profile"],
            "stats": run["stats"],
            "metrics": run["metrics"],
            "trade_count": run["trade_count"],
            "curve_sha256": _canonical_sha256(run["curve"]),
            "trades_sha256": _canonical_sha256(run["trades"]),
        })
    return {
        "selection": selection,
        "validation_confirmation": validation,
        "standard_validation": receipt,
        "runs": public_runs,
    }, attachments, parameter_mc


def _selection_protocol() -> dict[str, Any]:
    return {
        "scope": "train_f1_f2_f3_2x_candidate_minus_control",
        "eligibility": {
            "mean_incremental_excess_annual": "strictly_positive_finite",
            "compounded_incremental_return": "strictly_positive_finite",
            "missing_or_nonfinite": "ineligible_not_zero",
        },
        "pareto_dimensions": [
            "mean_incremental_excess_annual",
            "mean_incremental_sharpe",
            "worst_fold_max_drawdown",
        ],
        "pareto_sense": "maximize_all",
        "ranking": [
            "mean_incremental_excess_annual_desc",
            "compounded_incremental_return_desc",
            "mean_incremental_sharpe_desc",
            "worst_fold_max_drawdown_desc",
            "frozen_order_asc",
        ],
        "validation_confirmation": "selected_variant_only_absolute_and_incremental_excess_positive",
        "validation_not_run_as_confirmation": "not_run_as_confirmation",
        "reselect_performed": False,
        "recent_used_for_selection": False,
        "validation_used_for_selection": False,
    }


def _config_digest(loaded: Mapping[str, Any], row: Mapping[str, str]) -> str:
    from app.backtest.evidence import json_digest

    service = loaded["service"]
    config = _config_for(loaded, row)
    strategy = service.strategy_engine.get(config.strategy_id)
    effective = service._config_to_dict(config)
    effective["params"] = service._normalize_params(config.params, strategy)
    return json_digest(effective)


def preregistration_payload(loaded: Mapping[str, Any], diagnostics: Mapping[str, Any]) -> dict[str, Any]:
    baseline = _module("research_r714_financial_correction_replay")
    template = baseline._verified_template()
    r714_pre = ROOT / R714_PREREG
    if baseline.r710.runtime.verify_sidecar(r714_pre) != R714_SHA256:
        raise RuntimeError("R714 preregistration changed")
    r714_result = ROOT / R714_RESULT
    r714_digest = baseline.r710.runtime.verify_sidecar(r714_result)
    hashes = {**baseline._data_hashes(), **baseline._code_hashes()}
    hashes.update(
        {
            "r750_runner_sha256": _sha256(ROOT / RUNNER),
            "r750_test_sha256": _sha256(ROOT / TEST_FILE),
            "r750_plan_sha256": _sha256(ROOT / PLAN),
            "r750_income_part_sha256": _sha256(ROOT / "data/financials/income/part.parquet"),
            "r750_balance_sheet_part_sha256": _sha256(ROOT / "data/financials/balance_sheet/part.parquet"),
            "r750_neutralization_sha256": _sha256(ROOT / "backend/app/factor_research/neutralization.py"),
            "r750_evidence_guard_sha256": _sha256(ROOT / "backend/app/factor_research/evidence_guard.py"),
            "r750_standard_validation_sha256": _sha256(ROOT / "backend/app/factor_research/standard_validation.py"),
            "r714_preregistration_sha256": R714_SHA256,
            "r714_result_sha256": r714_digest,
        }
    )
    config_digests = [
        {"key": f"{row['variant']}|{row['window']}|{row['cost']}", "config_sha256": _config_digest(loaded, row)}
        for row in run_rows()
    ]
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "study_scope": "research_only",
        "data_source": "project",
        "question": "Fixed high-weight B5 loss narrowing or B6 three-quarter profit persistence can improve R714 risk-adjusted post-cost return?",
        "hypothesis": "Two pre-specified operating-profit/asset candidates with fixed high direction and 0.05 weight may improve train post-cost incremental return without replacing the R714 benchmark; no weight/direction grid is searched.",
        "runner": RUNNER,
        "runner_sha256": _sha256(ROOT / RUNNER),
        "input_hashes": hashes,
        "parameters": {
            "plan": PLAN,
            "portfolio_binding_required": True,
            "source_results": {"r714_result": r714_digest},
            "control_variant": CONTROL,
            "windows": {
                name: {
                    "start": str(start),
                    "end": str(end),
                    "role": "train_fold" if name in FOLDS else "outer_disclosure_or_validation",
                }
                for name, (start, end) in WINDOWS.items()
            },
            "candidate_binding": {
                factor: {
                    "variant": candidate,
                    "direction": "high",
                    "weight": WEIGHT,
                    "formula": (
                        "strict two-quarter loss narrowing: loss_rate_(t-1)-loss_rate_t"
                        if factor == B5
                        else "three-quarter minimum YoY operating-profit improvement"
                    ),
                }
                for factor, candidate in CANDIDATES.items()
            },
            "run_budget": {"new": 36, "reuse": 0, "runs": run_rows()},
            "execution_config_sha256": config_digests,
            "prepared_matrix_binding": {
                "windows": loaded["prepared_matrix"],
                "score_binding": loaded["score_binding"],
            },
            "runtime_code_binding": loaded["current_runtime_binding"],
            "score_diagnostics": _stable_json(diagnostics),
            "score_fingerprint": diagnostics["score_fingerprint"],
            "selection_protocol": _selection_protocol(),
            "bootstrap": {
                "block_size": 20,
                "bootstrap_paths": 2000,
                "windows": list(OUTER),
                "seeds": {B5: 1505, B6: 1506},
            },
            "standard_validation": _standard_validation_declaration(),
        },
        "sample": {
            "fixed_symbols": 283,
            "cutoff": str(END),
            "universe": "R630 frozen current 283 symbols",
            "survivorship_bias": True,
            "historical_pit_claim": "reconstruction_proxy; latest local financial snapshot",
        },
        "execution": {
            **template["execution"],
            "cost_multiplier": 2.0,
            "cost_stress_multiplier": None,
            "cost_warning_multiplier": None,
            "leverage": "none",
            "matching": "open_t+1",
            "max_exposure_pct": 1.0,
        },
        "gates": {
            "active_version": None,
            "formal_chain": {"new_runs": 36, "reuse": 0},
            "selection": _selection_protocol(),
            "known_limits": [
                "Fixed R630 current 283 symbols retain survivorship bias; financial snapshots are latest local revisions.",
                "B5 is sparse (strict two-loss quarters) and B6 shares the same operating-profit/asset field; no claim of independent diversification.",
                "No direction, weight, state, holding-period or stop-loss grid; no automatic activation.",
            ],
        },
        "falsification_checks": [
            "Both train average incremental annualized excess and compounded incremental return must be finite and strictly positive.",
            "Validation confirms only the selected training winner; no confirmation claim for unselected candidates or no-winner runs.",
            "Missing candidate values stay null and preserve control score; no zero filling or synthetic report dates.",
        ],
        "output_policy": template["output_policy"],
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "synthetic_model": None,
    }


def report(metrics: Mapping[str, Any]) -> str:
    lines = [
        "# R750 亏损收窄与三季度盈利持续性",
        "",
        "B5 为连续两季亏损内的亏损率收窄，B6 为三个连续季度营业利润同比改善弱链最小值；均固定高向、候选排名权重 0.05，对照为 R714 静态 13 核心与现金质量组合。",
        "",
        "| 候选 | 训练平均年化超额差 | 训练复合收益差 | 平均增量 Sharpe | 最差折回撤 | 训练资格 |",
        "| --- | ---: | ---: | ---: | ---: | --- |",
    ]
    for point in metrics["selection"]["points"]:
        lines.append(
            f"| {point['variant']} | {point['mean_incremental_excess_annual']:+.4%} | "
            f"{point['compounded_incremental_return']:+.4%} | "
            f"{point['mean_incremental_sharpe'] if point['mean_incremental_sharpe'] is not None else 'unknown'} | "
            f"{point['worst_fold_max_drawdown']:+.4%} | {point['eligible']} |"
        )
    validation = metrics["validation_confirmation"]
    lines.extend([
        "",
        f"训练选择：`{validation['selected_variant']}`；验证状态：`{validation['status']}`；"
        f"验证确认：`{validation['validation_confirmed']}`。",
        "",
        "## 限制",
        "",
    ])
    lines.extend(f"- {item}" for item in metrics.get("known_limits", []))
    return "\n".join(lines) + "\n"


def study(
    loaded: Mapping[str, Any], diagnostics: Mapping[str, Any], frozen: Mapping[str, Any], digest: str
) -> Any:
    baseline = _module("research_r714_financial_correction_replay")
    runs = formal_runs(loaded)
    metrics, attachments, parameter_mc = analyse(runs)
    metrics["design"] = frozen["parameters"]
    metrics["score_diagnostics"] = _stable_json(diagnostics)
    metrics["parameter_mc"] = parameter_mc
    selection = metrics["selection"]
    validation = metrics["validation_confirmation"]
    result = baseline.r708.engine.ResearchResultEnvelope(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        runner=RUNNER,
        runner_sha256=frozen["runner_sha256"],
        preregistration_sha256=digest,
        generated_at=datetime.now(UTC),
        conclusion="diagnostic_only",
        metrics=metrics,
        gate_results={
            "new_formal_run_count": 36,
            "active_version": None,
            "selected_variant": selection["selected_variant"],
            "validation_confirmed": validation["validation_confirmed"],
        },
        source_result_hashes=[_sha256(ROOT / R714_RESULT)],
        known_limits=[
            "固定 R630 的 283 只股票、历史截止 2026-11-05；财务为本地最后修订快照，存在 survivorship bias 与 reconstruction_proxy 限制。",
            "B5 稀疏且与 B6 共用营业利润/资产字段；二者不构成两个独立字段族的证明。",
            "仅做固定方向/权重/执行参数的本地历史诊断，不激活组合、不生成订单或定时任务。",
        ],
        negative_knowledge=["未入选、验证未确认或无相对对照增量均保留定义和证据，不能据此断言因子无用。"],
        output_policy=baseline.r710.runtime.output_policy(),
    )
    return baseline.r708.engine.publish_research_artifacts(
        ROOT / "data",
        preregistration_path=PREREG,
        result=result,
        markdown=report(metrics),
        operation=PREFIX + "_published",
        attachments=attachments,
    )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    for action in ("design-check", "freeze-preregistration", "preflight", "run"):
        group.add_argument("--" + action, action="store_true")
    args = parser.parse_args(argv)
    loaded, diagnostics = build_scores()
    if args.design_check:
        print(json.dumps({
            "research_id": RESEARCH_ID,
            "rows": diagnostics["rows"],
            "b5_non_null_stock_days": diagnostics["b5_non_null_stock_days"],
            "b6_non_null_stock_days": diagnostics["b6_non_null_stock_days"],
            "control_matches_r714": diagnostics["control_matches_r714"],
            "score_fingerprint": diagnostics["score_fingerprint"],
            "run_rows": len(run_rows()),
        }, ensure_ascii=False, indent=2))
        return
    baseline = _module("research_r714_financial_correction_replay")
    if args.freeze_preregistration:
        payload = preregistration_payload(loaded, diagnostics)
        raw = (json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()
        baseline.r710.source.engine._write_immutable(PREREG, raw)
        print(RESEARCH_ID, PREREG)
        return
    frozen = json.loads(PREREG.read_bytes())
    digest = baseline.r710.runtime.verify_sidecar(PREREG)
    current = preregistration_payload(loaded, diagnostics)
    if {**current, "created_at": frozen["created_at"]} != frozen:
        raise ValueError("R750 preregistration binding drift")
    if args.preflight:
        print(RESEARCH_ID, digest, "preflight pass")
        return
    result = study(loaded, diagnostics, frozen, digest)
    print(result.ledger_record_id, result.result_sha256)


if __name__ == "__main__":
    main()
