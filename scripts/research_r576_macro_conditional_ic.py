#!/usr/bin/env python3
"""R576: Macro conditional IC screen for HS300 candidate factors.

Tests whether market-state variables (monetary, sentiment, volatility,
cross-market) create conditional differences in candidate factor IC.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.backtest import stats_v2  # noqa: E402
from app.factor_research.extended_parameter_data import (  # noqa: E402
    load_existing_ext_factors,
    load_existing_market_factors,
)
from app.factor_research.research_contract import (  # noqa: E402
    ResearchResultEnvelope,
    publish_research_artifacts,
)
from app.factor_research.research_windows import (  # noqa: E402
    ResearchWindow,
    add_forward_return_label,
    assign_research_window,
)
from app.factor_research.signal_scan import calculate_rank_ic  # noqa: E402
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)
from app.factor_research.trial_registry import TrialRegistry  # noqa: E402

RESEARCH_TYPE = "statistical_screen"
RESEARCH_ID = "R576"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r576_macro_conditional_ic_preregistration.json"
)
RUNNER = "scripts/research_r576_macro_conditional_ic.py"
DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = RESEARCH / "r576_macro_conditional_ic_preregistration.json"
RESULT = RESEARCH / "r576_macro_conditional_ic_result.json"
MARKDOWN = RESEARCH / "r576_macro_conditional_ic_result.md"
MEMBERSHIP = RESEARCH / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet"
INDUSTRY = RESEARCH / "r526_unified_pit_bundle_window" / "industry_history.parquet"
EXT_ROOT = DATA / "ext_data" / "alt_hs300_v3_2026_12_02" / "timeseries"
ENRICHED = DATA / "kline_daily_enriched"

START = date(2022, 5, 5)
TRAIN_END = date(2024, 12, 31)
VALIDATION_START = date(2025, 1, 1)
VALIDATION_END = date(2025, 10, 13)
RECENT_START = date(2025, 10, 14)
END = date(2026, 11, 5)
HORIZON = 5
MINIMUM_CROSS_SECTION = 30
MINIMUM_VALID_DATES = 500
MIN_IC_DIFF = 0.005
MAX_FDR_Q = 0.20
MIN_DATES_PER_STATE = 100
PERMUTATIONS = 1000
SEED = 576001
TRIAL_FAMILY = "r576_macro_conditional_ic_v1"

# Candidate factors: direct extension columns with prior IC or incremental evidence.
CANDIDATES: dict[str, str] = {
    "ext_alt_hs300_dividend_yield": "dividend_yield",
    "ext_alt_hs300_fund_holding_ratio_low": "fund_holding_ratio_low",
    "ext_alt_hs300_holder_top10_share_chg_qoq": "holder_top10_share_chg_qoq",
    "ext_alt_hs300_holder_top10_share_chg_yoy": "holder_top10_share_chg_yoy",
    "ext_alt_hs300_lhb_event_count_20d_low": "lhb_event_count_20d_low",
    "ext_alt_hs300_lhb_inst_net_buy_ratio_20d": "lhb_inst_net_buy_ratio_20d",
    "ext_alt_hs300_short_ratio_low": "short_ratio_low",
    "ext_alt_hs300_idio_vol_40d_low": "idio_vol_40d_low",
    "ext_alt_hs300_vol_of_vol_60d_low": "vol_of_vol_60d_low",
    "ext_alt_hs300_idio_vol_60d_low": "idio_vol_60d_low",
    "ext_alt_hs300_idio_vol_20d_low": "idio_vol_20d_low",
    "ext_alt_hs300_cs_spread_60d": "cs_spread_60d",
    "ext_alt_hs300_vol_of_vol_20d_low": "vol_of_vol_20d_low",
}

# Macro / market-state factors: loaded once per date.
MACROS: dict[str, str] = {
    "m1_m2_scissors": "m1_m2_scissors",
    "m1_m2_scissors_chg_1m": "m1_m2_scissors_chg_1m",
    "m2_yoy": "m2_yoy",
    "pmi": "pmi",
    "cpi_yoy": "cpi_yoy",
    "ppi_yoy": "ppi_yoy",
    "shibor_3m": "shibor_3m",
    "shibor_3m_chg_20d": "shibor_3m_chg_20d",
    "shibor_tightness_z": "shibor_tightness_z",
    "term_spread_10y_2y": "term_spread_10y_2y",
    "market_breadth_above_ma20": "market_breadth_above_ma20",
    "market_profit_score": "market_profit_score",
    "market_trend_score": "market_trend_score",
    "market_speculation_score": "market_speculation_score",
    "market_emotion_score": "market_emotion_score",
    "qvix_z_252": "qvix_z_252",
    "nh_nl_diff_20d": "nh_nl_diff_20d",
    "nh_nl_diff_z": "nh_nl_diff_z",
    "hs300_turnover_z": "hs300_turnover_z",
    "hs300_turnover_chg_20d": "hs300_turnover_chg_20d",
    "ah_premium_z": "ah_premium_z",
    "ah_premium_chg_1m": "ah_premium_chg_1m",
    "hsi_mom_20d": "hsi_mom_20d",
    "hsciei_mom_20d": "hsciei_mom_20d",
    "hsi_rel_hs300_20d": "hsi_rel_hs300_20d",
    "if_net_short_chg_1m": "if_net_short_chg_1m",
    "margin_safety_z": "margin_safety_z",
}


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
        digest.update(path.relative_to(root).as_posix().encode())
        digest.update(b"\0")
        with path.open("rb") as stream:
            while chunk := stream.read(1024 * 1024):
                digest.update(chunk)
        digest.update(b"\0")
    return digest.hexdigest()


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


def scientific_design() -> dict[str, Any]:
    return {
        "question": (
            "Do macro and market-state factors create stable conditional "
            "differences in HS300 candidate factor IC?"
        ),
        "hypothesis": (
            "Some candidate factors are regime-dependent: their cross-sectional "
            "IC is materially stronger in one macro state than the other."
        ),
        "pre_freeze_exploratory_ic_observed": False,
        "blindness_status": "coverage_only_no_conditional_ic_observed",
        "protocol_status": "confirmatory_no_pre_freeze_ic_exposure",
        "pre_freeze_exposure_disclosure": (
            "Only candidate coverage and macro non-null counts were inspected before "
            "the protocol freeze; no conditional IC or return was computed."
        ),
        "pre_freeze_exploratory_observations": [],
        "candidates": list(CANDIDATES),
        "macros": list(MACROS),
        "horizon": HORIZON,
        "state_rule": (
            "macro value shifted by one trading session (T-1 availability); "
            "training-window median split into low/high"
        ),
        "test": (
            "difference of mean daily rank IC between high and low states; "
            "deterministic permutation test over state labels"
        ),
        "windows": _window().as_dict(),
        "gates": {
            "selectable_dates_min": MINIMUM_VALID_DATES,
            "median_cross_section_min": MINIMUM_CROSS_SECTION,
            "factor_non_null_ratio_reported_not_gated": True,
            "min_dates_per_state": MIN_DATES_PER_STATE,
            "min_abs_ic_diff": MIN_IC_DIFF,
            "pair_fdr_q_max": MAX_FDR_Q,
            "macro_fdr_q_max": MAX_FDR_Q,
            "recent_policy": "disclosure_only_not_used_for_selection",
            "selection_uses_recent": False,
            "permutations": PERMUTATIONS,
            "seed": SEED,
        },
        "execution": {
            "matching": "signal_close_to_horizon_close_return",
            "cost_multiplier": 2,
            "cost_stress_multiplier": 3,
            "cost_warning_multiplier": 5,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "standard_validation": {
            "schema_version": 1,
            "suite_version": "v1",
            "gbm": {
                "required": False,
                "status": "not_applicable",
                "reason": "Conditional IC screen produces no portfolio path",
            },
            "parameter_mc": {
                "required": False,
                "status": "not_applicable",
                "reason": "Factor and state definitions are frozen before evaluation",
            },
        },
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }


def _window() -> ResearchWindow:
    return ResearchWindow(
        train_start=START,
        train_end=TRAIN_END,
        validation_start=VALIDATION_START,
        validation_end=VALIDATION_END,
        recent_start=RECENT_START,
        end=END,
        label_horizon=HORIZON,
        embargo_sessions=0,
    )


def _input_paths(root: Path) -> dict[str, Path]:
    root = Path(root)
    return {
        "membership": root / MEMBERSHIP.relative_to(ROOT),
        "industry": root / INDUSTRY.relative_to(ROOT),
    }


def state_frame(
    macro: pl.DataFrame,
    macro_id: str,
    *,
    start: date,
    train_end: date,
    minimum_dates: int = MIN_DATES_PER_STATE,
) -> pl.DataFrame:
    """Add a T-1 availability shift and a training-median high/low state."""
    required = {"date", macro_id}
    missing = required - set(macro.columns)
    if missing:
        raise ValueError(f"macro frame missing columns: {sorted(missing)}")
    working = (
        macro.select("date", pl.col(macro_id).cast(pl.Float64))
        .sort("date")
        .with_columns(pl.col(macro_id).shift(1).alias("_state_value"))
    )
    train_values = working.filter(
        (pl.col("date") >= start) & (pl.col("date") <= train_end)
    )["_state_value"].drop_nulls()
    if train_values.len() < minimum_dates:
        return pl.DataFrame(
            schema={
                "date": pl.Date,
                "_state_value": pl.Float64,
                "_threshold": pl.Float64,
                "_high": pl.Int8,
            }
        )
    threshold = float(train_values.median())
    return working.select(
        "date",
        "_state_value",
        pl.lit(threshold).cast(pl.Float64).alias("_threshold"),
        pl.when(pl.col("_state_value").is_null())
        .then(pl.lit(None, dtype=pl.Int8))
        .when(pl.col("_state_value") > threshold)
        .then(pl.lit(1, dtype=pl.Int8))
        .otherwise(pl.lit(0, dtype=pl.Int8))
        .alias("_high"),
    )


def conditional_test(
    ic: pl.DataFrame,
    states: pl.DataFrame,
    *,
    minimum_dates: int = MIN_DATES_PER_STATE,
    permutations: int = PERMUTATIONS,
    seed: int = SEED,
) -> dict[str, Any]:
    """Compare mean IC across high/low states with a permutation p-value."""
    merged = (
        ic.select("date", "ic")
        .join(states.select("date", "_high"), on="date", how="inner")
        .drop_nulls(["ic", "_high"])
        .sort("date")
    )
    n_low = int((merged["_high"] == 0).sum())
    n_high = int((merged["_high"] == 1).sum())
    base = {
        "n_dates": merged.height,
        "n_low": n_low,
        "n_high": n_high,
        "pass_sample": False,
        "mean_ic_low": None,
        "mean_ic_high": None,
        "ic_diff": None,
        "perm_p": None,
    }
    if merged.height < 2 * minimum_dates or n_low < minimum_dates or n_high < minimum_dates:
        return base
    values = merged["ic"].to_numpy().astype(float)
    mask = merged["_high"].to_numpy().astype(bool)
    mean_low = float(values[~mask].mean())
    mean_high = float(values[mask].mean())
    diff = mean_high - mean_low
    rng = np.random.default_rng(seed)
    abs_diff = abs(diff)
    count = 0
    for _ in range(permutations):
        permuted = rng.permutation(mask)
        perm_diff = float(values[permuted].mean() - values[~permuted].mean())
        if abs(perm_diff) >= abs_diff - 1e-15:
            count += 1
    p_value = (count + 1) / (permutations + 1)
    return {
        "n_dates": merged.height,
        "n_low": n_low,
        "n_high": n_high,
        "pass_sample": True,
        "mean_ic_low": round(mean_low, 6),
        "mean_ic_high": round(mean_high, 6),
        "ic_diff": round(diff, 6),
        "perm_p": round(p_value, 8),
    }


def pair_gate(
    *,
    n_low: int,
    n_high: int,
    ic_diff: float | None,
    pair_q: float | None,
    macro_q: float | None,
    coverage_ok: bool,
    valid_dates_ok: bool,
) -> bool:
    if not coverage_ok or not valid_dates_ok:
        return False
    if ic_diff is None or pair_q is None or macro_q is None:
        return False
    if n_low < MIN_DATES_PER_STATE or n_high < MIN_DATES_PER_STATE:
        return False
    return (
        abs(float(ic_diff)) >= MIN_IC_DIFF
        and float(pair_q) <= MAX_FDR_Q
        and float(macro_q) <= MAX_FDR_Q
    )


def _load_panel(root: Path) -> pl.DataFrame:
    r547 = _load_module("research_r547_incremental_factor_screen")
    membership = r547._load_membership(root)
    panel = r547._load_price_panel(root, membership)
    panel = panel.drop("forward_return_5d", strict=False)
    panel = add_forward_return_label(panel, horizon=HORIZON, price_column="close")
    panel = assign_research_window(panel, _window())
    return panel


def _load_candidate_frame(root: Path) -> pl.DataFrame:
    return load_existing_ext_factors(
        root / "data", {factor_id: field for factor_id, field in CANDIDATES.items()}
    )


def _load_macro_frame(root: Path) -> pl.DataFrame:
    return load_existing_market_factors(
        root / "data", {macro_id: field for macro_id, field in MACROS.items()}
    )


def _candidate_coverage(panel: pl.DataFrame, factor_id: str) -> dict[str, Any]:
    valid = panel.filter(
        pl.col(factor_id).is_not_null()
        & pl.col(factor_id).is_finite()
        & pl.col("date").is_between(START, END)
    )
    widths = valid.group_by("date").len().sort("date")["len"]
    selection = valid.filter(
        pl.col("_research_window").is_in(["train", "validation"])
    )
    selection_widths = selection.group_by("date").len().sort("date")["len"]
    usable = selection_widths.filter(selection_widths >= MINIMUM_CROSS_SECTION)
    total_selection_rows = selection.height
    return {
        "rows": int(panel.height),
        "valid_rows": int(valid.height),
        "factor_non_null_ratio": (
            round(valid.height / panel.height, 6) if panel.height else 0.0
        ),
        "valid_dates": int(widths.len()),
        "selection_rows": int(total_selection_rows),
        "selection_valid_dates": int(selection_widths.len()),
        "valid_dates_ge_30": int(usable.len()),
        "median_cross_section": (
            round(float(selection_widths.median()), 3)
            if selection_widths.len()
            else 0.0
        ),
    }


def _ic_series(
    panel: pl.DataFrame, factor_id: str, *, window: str = "selection"
) -> pl.DataFrame:
    if window == "selection":
        frame = panel.filter(
            pl.col("_research_window").is_in(["train", "validation"])
        )
    elif window == "recent":
        frame = panel.filter(pl.col("_research_window") == "recent")
    else:
        raise ValueError(f"unknown IC window: {window}")
    frame = frame.filter(
        pl.col(factor_id).is_not_null()
        & pl.col(factor_id).is_finite()
        & pl.col("forward_return_5d").is_not_null()
    )
    return calculate_rank_ic(
        frame, factor_id, "forward_return_5d", minimum=MINIMUM_CROSS_SECTION
    )


def _pair_seed(macro_id: str, factor_id: str) -> int:
    raw = f"{RESEARCH_ID}|{macro_id}|{factor_id}".encode()
    return SEED + int(hashlib.sha256(raw).hexdigest()[:8], 16)


def run_study(root: Path) -> dict[str, Any]:
    root = Path(root)
    panel = _load_panel(root)
    candidates = _load_candidate_frame(root)
    macros = _load_macro_frame(root)
    panel = panel.join(candidates, on=["symbol", "date"], how="left")

    candidate_coverage = {
        factor_id: _candidate_coverage(panel, factor_id) for factor_id in CANDIDATES
    }
    ic_series = {factor_id: _ic_series(panel, factor_id) for factor_id in CANDIDATES}
    recent_ic = {
        factor_id: _ic_series(panel, factor_id, window="recent")
        for factor_id in CANDIDATES
    }
    macro_states: dict[str, pl.DataFrame] = {}
    macro_gaps: list[dict[str, Any]] = []
    for macro_id in MACROS:
        states = state_frame(
            macros, macro_id, start=START, train_end=TRAIN_END
        )
        if states.is_empty():
            macro_gaps.append(
                {
                    "macro": macro_id,
                    "reason": "training window has insufficient non-null T-1 values",
                }
            )
            continue
        macro_states[macro_id] = states

    pair_rows: list[dict[str, Any]] = []
    for factor_id in CANDIDATES:
        for macro_id in macro_states:
            test = conditional_test(
                ic_series[factor_id],
                macro_states[macro_id],
                minimum_dates=MIN_DATES_PER_STATE,
                permutations=PERMUTATIONS,
                seed=_pair_seed(macro_id, factor_id),
            )
            recent = conditional_test(
                recent_ic[factor_id],
                macro_states[macro_id],
                minimum_dates=MIN_DATES_PER_STATE,
                permutations=0,
                seed=_pair_seed(macro_id, factor_id),
            )
            pair_rows.append(
                {
                    "macro_id": macro_id,
                    "factor_id": factor_id,
                    **test,
                    "recent_n_low": recent["n_low"],
                    "recent_n_high": recent["n_high"],
                    "recent_mean_ic_low": recent["mean_ic_low"],
                    "recent_mean_ic_high": recent["mean_ic_high"],
                    "recent_ic_diff": recent["ic_diff"],
                }
            )

    p_values = [row["perm_p"] for row in pair_rows]
    pair_q = stats_v2.bh_fdr_qvalues(p_values)
    for row, q in zip(pair_rows, pair_q, strict=True):
        row["pair_q"] = q

    # Macro-level BH-FDR over 27 macro trials (Bonferroni within macro).
    macro_p: dict[str, float] = {}
    for macro_id in macro_states:
        ps = [
            row["perm_p"]
            for row in pair_rows
            if row["macro_id"] == macro_id and row["perm_p"] is not None
        ]
        macro_p[macro_id] = (
            min(1.0, len(CANDIDATES) * min(ps)) if ps else 1.0
        )
    macro_q_values = stats_v2.bh_fdr_qvalues(
        [macro_p[macro_id] for macro_id in macro_states]
    )
    macro_q = {
        macro_id: q
        for macro_id, q in zip(macro_states, macro_q_values, strict=True)
    }
    for row in pair_rows:
        row["macro_q"] = macro_q.get(row["macro_id"])

    for row in pair_rows:
        coverage = candidate_coverage[row["factor_id"]]
        coverage_ok = (
            int(coverage["valid_dates_ge_30"]) >= MINIMUM_VALID_DATES
            and float(coverage["median_cross_section"]) >= MINIMUM_CROSS_SECTION
        )
        valid_dates_ok = coverage_ok
        row["coverage_gate"] = bool(coverage_ok)
        row["valid_dates_gate"] = bool(valid_dates_ok)
        row["pass_gate"] = pair_gate(
            n_low=int(row["n_low"]),
            n_high=int(row["n_high"]),
            ic_diff=row["ic_diff"],
            pair_q=row.get("pair_q"),
            macro_q=row.get("macro_q"),
            coverage_ok=coverage_ok,
            valid_dates_ok=valid_dates_ok,
        )

    finalists = [
        {
            "macro_id": row["macro_id"],
            "factor_id": row["factor_id"],
            "ic_diff": row["ic_diff"],
            "perm_p": row["perm_p"],
            "pair_q": row["pair_q"],
            "macro_q": row["macro_q"],
            "n_low": row["n_low"],
            "n_high": row["n_high"],
            "direction": "high_state_better" if row["ic_diff"] > 0 else "low_state_better",
        }
        for row in pair_rows
        if row["pass_gate"]
    ]

    candidates_payload: dict[str, Any] = {}
    for factor_id in CANDIDATES:
        candidate_pairs = [
            row for row in pair_rows if row["factor_id"] == factor_id
        ]
        candidates_payload[factor_id] = {
            "coverage": candidate_coverage[factor_id],
            "ic_series_dates": int(ic_series[factor_id].height),
            "ic_mean": (
                round(float(ic_series[factor_id]["ic"].mean()), 6)
                if ic_series[factor_id].height
                else None
            ),
            "pairs": {
                row["macro_id"]: {
                    "threshold": _threshold_for(macro_states[row["macro_id"]]),
                    "n_dates": row["n_dates"],
                    "n_low": row["n_low"],
                    "n_high": row["n_high"],
                    "mean_ic_low": row["mean_ic_low"],
                    "mean_ic_high": row["mean_ic_high"],
                    "ic_diff": row["ic_diff"],
                    "perm_p": row["perm_p"],
                    "pair_q": row.get("pair_q"),
                    "macro_q": row.get("macro_q"),
                    "pass_gate": row["pass_gate"],
                    "recent": {
                        "n_low": row["recent_n_low"],
                        "n_high": row["recent_n_high"],
                        "mean_ic_low": row["recent_mean_ic_low"],
                        "mean_ic_high": row["recent_mean_ic_high"],
                        "ic_diff": row["recent_ic_diff"],
                    },
                }
                for row in candidate_pairs
            },
        }

    macro_summary: dict[str, Any] = {}
    for macro_id in macro_states:
        macro_pairs = [
            row for row in pair_rows if row["macro_id"] == macro_id
        ]
        best = min(
            (row for row in macro_pairs if row["perm_p"] is not None),
            key=lambda row: row["perm_p"],
            default=None,
        )
        macro_summary[macro_id] = {
            "threshold": _threshold_for(macro_states[macro_id]),
            "macro_p": round(macro_p[macro_id], 8),
            "macro_q": round(macro_q[macro_id], 8) if macro_q.get(macro_id) is not None else None,
            "best_candidate": best["factor_id"] if best else None,
            "best_pair_p": best["perm_p"] if best else None,
            "passing_pairs": [
                row["factor_id"] for row in macro_pairs if row["pass_gate"]
            ],
        }

    receipt = build_standard_validation_receipt(
        {
            "status": "not_applicable",
            "reason": "Conditional IC screen produces no portfolio path",
        },
        {
            "status": "not_applicable",
            "reason": "Factor and state definitions are frozen before evaluation",
        },
        artifacts=[],
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"R576 standard validation failed: {checked['errors']}")

    negative_knowledge = [
        f"{row['macro_id']} x {row['factor_id']} failed conditional gate "
        f"(diff={row['ic_diff']}, pair_q={row.get('pair_q')})"
        for row in pair_rows
        if not row["pass_gate"]
    ]
    conclusion = "admitted_for_research" if finalists else "rejected"
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "design": scientific_design(),
        "candidates": candidates_payload,
        "macro_summary": macro_summary,
        "finalists": finalists,
        "data_gaps": macro_gaps,
        "pair_count": len(pair_rows),
        "macro_count": len(macro_states),
        "standard_validation": receipt,
        "conclusion": conclusion,
        "known_limits": [
            "This is a conditional IC screen, not a portfolio backtest or trading recommendation.",
            "Only coverage and non-null counts were inspected before the protocol freeze; no conditional IC was computed.",
            "Macro states use one-session T-1 availability shift and a training-window median split.",
            "The 5-day forward returns overlap; the permutation test only tests state-label association, not Newey-West significance.",
            "Recent diagnostics are disclosure-only and were not used for selection.",
            "Macro and candidate definitions remain research inputs; no active version, orders, leverage or production enablement is produced.",
        ],
        "negative_knowledge": negative_knowledge,
        "output_policy": scientific_design()["output_policy"],
    }


def _threshold_for(states: pl.DataFrame) -> float | None:
    thresholds = states["_threshold"].drop_nulls().unique().to_list()
    return round(float(thresholds[0]), 6) if thresholds else None


def render_markdown(payload: dict[str, Any]) -> str:
    lines = [
        "# R576 宏观状态条件 IC 筛选",
        "",
        "> 统计筛选，不是组合收益或交易结论；近期仅披露，不参与选择。",
        "> 每个宏观因子按训练期中位数拆成低/高两态，宏观值使用 T-1 可得口径。",
        "",
        "## 候选覆盖",
        "",
        "| 候选 | 非空覆盖 | 有效日期(>=30) | 中位横截面 |",
        "| --- | ---: | ---: | ---: |",
    ]
    for factor_id, row in sorted(payload["candidates"].items()):
        cov = row["coverage"]
        lines.append(
            f"| `{factor_id}` | {cov['factor_non_null_ratio']:.2%} | "
            f"{cov['valid_dates_ge_30']} | {cov['median_cross_section']} |"
        )
    lines += [
        "",
        "## 显著条件交互",
        "",
        f"- 配对总数：{payload['pair_count']}",
        f"- 宏观因子数：{payload['macro_count']}",
        f"- 入选交互：{len(payload['finalists'])}",
        "",
    ]
    if payload["finalists"]:
        lines += [
            "| 宏观因子 | 候选因子 | IC 差(高-低) | 置换 p | pair q | macro q | 方向 |",
            "| --- | --- | ---: | ---: | ---: | ---: | --- |",
        ]
        for item in payload["finalists"]:
            lines.append(
                f"| `{item['macro_id']}` | `{item['factor_id']}` | "
                f"{item['ic_diff']:+.6f} | {item['perm_p']:.6f} | "
                f"{item['pair_q']:.6f} | {item['macro_q']:.6f} | {item['direction']} |"
            )
    else:
        lines.append("本轮没有条件交互通过 pair 级与 macro 级 FDR 门禁。")
    lines += [
        "",
        "## 宏观摘要",
        "",
        "| 宏观因子 | 阈值 | macro p | macro q | 最佳候选 | 最佳 p | 入选数 |",
        "| --- | ---: | ---: | ---: | --- | ---: | ---: |",
    ]
    for macro_id, row in sorted(payload["macro_summary"].items()):
        lines.append(
            f"| `{macro_id}` | {row['threshold']} | {row['macro_p']} | "
            f"{row['macro_q']} | `{row['best_candidate']}` | {row['best_pair_p']} | "
            f"{len(row['passing_pairs'])} |"
        )
    lines += [
        "",
        "## 数据缺口",
        "",
        *[f"- {item}" for item in payload["data_gaps"]],
        "",
        "## 负知识",
        "",
        *[f"- {item}" for item in payload["negative_knowledge"][:40]],
        "",
        "## 边界",
        "",
        *[f"- {item}" for item in payload["known_limits"]],
        "",
    ]
    if len(payload["negative_knowledge"]) > 40:
        lines += [
            f"_其余 {len(payload['negative_knowledge']) - 40} 条负知识见 JSON 结果。_",
            "",
        ]
    return "\n".join(lines)


def _verify_binding(root: Path) -> str:
    root = Path(root)
    prereg_hash = verify_sidecar(PREREG)
    prereg = json.loads(PREREG.read_text(encoding="utf-8"))
    if prereg["runner_sha256"] != sha256(Path(__file__).resolve()):
        raise RuntimeError("R576 runner hash no longer matches preregistration")
    for name, path in _input_paths(root).items():
        if sha256(path) != prereg["input_hashes"].get(name):
            raise RuntimeError(f"R576 input changed: {name}")
    if _tree_hash(root / "data" / "kline_daily_enriched") != prereg["input_hashes"].get(
        "kline_daily_enriched"
    ):
        raise RuntimeError("R576 enriched price panel changed")
    if _tree_hash(root / "data" / "ext_data" / "alt_hs300_v3_2026_12_02" / "timeseries") != prereg[
        "input_hashes"
    ].get("alt_hs300_v3_timeseries"):
        raise RuntimeError("R576 extension panel changed")
    return prereg_hash


def freeze_preregistration(root: Path) -> Path:
    root = Path(root)
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        raise FileExistsError(f"R576 preregistration already exists: {PREREG}")
    design = scientific_design()
    input_hashes = {name: sha256(path) for name, path in _input_paths(root).items()}
    input_hashes["kline_daily_enriched"] = _tree_hash(root / "data" / "kline_daily_enriched")
    input_hashes["alt_hs300_v3_timeseries"] = _tree_hash(
        root / "data" / "ext_data" / "alt_hs300_v3_2026_12_02" / "timeseries"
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
        "data_source": "project_data_with_r526_pit_membership_and_alt_hs300_v3",
        "input_hashes": input_hashes,
        "parameters": {
            **design,
            "candidates": list(CANDIDATES),
            "macros": list(MACROS),
        },
        "sample": design["windows"],
        "execution": design["execution"],
        "gates": design["gates"],
        "falsification_checks": [
            "selection_uses_training_and_validation_only",
            "recent_not_used_for_selection",
            "pre_freeze_only_coverage_diagnostics",
            "pit_membership_uses_r526_daily_snapshots",
            "macro_state_uses_t_minus_one_availability",
            "permutation_test_uses_deterministic_seeds",
            "pair_and_macro_fdr_both_required",
            "no_portfolio_return_claim",
        ],
        "output_policy": design["output_policy"],
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    _write_immutable(PREREG, raw)
    return PREREG


def _register_trials(prereg_hash: str) -> dict[str, str]:
    registry = TrialRegistry(DATA)
    trial_ids: dict[str, str] = {}
    window = _window().as_dict()
    for macro_id in MACROS:
        trial = registry.register(
            trial_family=TRIAL_FAMILY,
            candidate=macro_id,
            horizon=HORIZON,
            window=window,
            seed=SEED,
            preregistration_sha256=prereg_hash,
        )
        trial_ids[macro_id] = trial.trial_id
    return trial_ids


def _record_trial_results(
    published: dict[str, Any],
    trial_ids: dict[str, str],
    payload: dict[str, Any],
) -> dict[str, Any]:
    registry = TrialRegistry(DATA)
    result_hash = str(published["result_sha256"])
    entries = []
    for macro_id in MACROS:
        row = payload["macro_summary"].get(macro_id)
        macro_p = float(row["macro_p"]) if row and row.get("macro_p") is not None else 1.0
        entries.append(
            {
                "trial_id": trial_ids[macro_id],
                "p_value": macro_p,
                "result_sha256": result_hash,
            }
        )
    recorded = registry.record_results(entries, trial_family=TRIAL_FAMILY)
    closure = registry.close_family(TRIAL_FAMILY)
    return {"registry": recorded, "closure": closure}


def publish_result(payload: dict[str, Any], prereg_hash: str) -> dict[str, Any]:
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
                "pair_count": payload["pair_count"],
                "macro_count": payload["macro_count"],
                "selection_uses_recent": False,
            },
            "metrics": {
                "design": payload["design"],
                "candidates": payload["candidates"],
                "macro_summary": payload["macro_summary"],
                "finalists": payload["finalists"],
                "data_gaps": payload["data_gaps"],
                "known_limits": payload["known_limits"],
                "standard_validation": payload["standard_validation"],
                "output_policy": payload["output_policy"],
            },
            "source_result_hashes": [],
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
        operation="r576_macro_conditional_ic_published",
    ).__dict__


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
        panel = _load_panel(ROOT)
        candidates = _load_candidate_frame(ROOT)
        panel = panel.join(candidates, on=["symbol", "date"], how="left")
        macros = _load_macro_frame(ROOT)
        coverage = {
            factor_id: _candidate_coverage(panel, factor_id)
            for factor_id in CANDIDATES
        }
        macro_coverage = {
            macro_id: int(macros[macro_id].is_not_null().sum())
            for macro_id in MACROS
        }
        print(
            json.dumps(
                {
                    "research_id": RESEARCH_ID,
                    "coverage": coverage,
                    "macro_non_null": macro_coverage,
                },
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
        )
        return 0
    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R576 result already exists; immutable publication")
    prereg_hash = _verify_binding(ROOT)
    payload = run_study(ROOT)
    published = publish_result(payload, prereg_hash)
    trial_ids = _register_trials(prereg_hash)
    registry = _record_trial_results(published, trial_ids, payload)
    print(
        json.dumps(
            {
                "conclusion": payload["conclusion"],
                "finalists": payload["finalists"],
                "pair_count": payload["pair_count"],
                "macro_count": payload["macro_count"],
                "published_result": published["result_path"].relative_to(ROOT).as_posix(),
                "ledger_record_id": published["ledger_record_id"],
                "trial_registry": {
                    "scope_size": registry["registry"]["scope_size"],
                    "fdr_scope_sha256": registry["registry"]["fdr_scope_sha256"],
                },
            },
            ensure_ascii=False,
            default=str,
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
