#!/usr/bin/env python3
"""R599: R578 null-aware macro voting diagnostic.

R578 treats a missing macro state as an inactive vote: null votes are filled
with zero while the support denominator stays at the full pair count.  Seven
R578 macros stop updating after 2026-10-16, so that convention permanently
suppresses the affected factors in the recent window.  R599 isolates the voting
semantics by rebuilding the same R578 score panel with null votes removed from
both numerator and denominator, and compares the resulting portfolio with the
frozen R578 baseline.

This is a diagnostic simulation, not project-formal evidence.  The main window
uses strict R526 PIT membership and ends at 2026-11-05.  An extended recent
window through 2026-12-02 is reported only as diagnostic disclosure and uses
the non-PIT current_members.json extension implemented by R591/R592.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import statistics
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)

RESEARCH_ID = "R599"
RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_CLASSIFICATION = "diagnostic_custom_simulation"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r599_null_aware_macro_voting_preregistration.json"
)
RUNNER = "scripts/research_r599_null_aware_macro_voting.py"

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r599_null_aware_macro_voting_result.json"
MARKDOWN = RESEARCH / "r599_null_aware_macro_voting_result.md"

R578_RESULT = RESEARCH / "r578_macro_gated_portfolio_result.json"
R578_PREREG = RESEARCH / "r578_macro_gated_portfolio_preregistration.json"
R578_RUNNER = ROOT / "scripts" / "research_r578_macro_gated_portfolio.py"
R591_RESULT = RESEARCH / "r591_r578_extended_recent_portfolio_retest_result.json"
R591_PREREG = RESEARCH / "r591_r578_extended_recent_portfolio_retest_preregistration.json"
R591_RUNNER = ROOT / "scripts" / "research_r591_r578_extended_recent_portfolio_retest.py"
R592_RESULT = RESEARCH / "r592_r578_extended_recent_official_benchmark_result.json"
R592_PREREG = RESEARCH / "r592_r578_extended_recent_official_benchmark_preregistration.json"
R592_RUNNER = ROOT / "scripts" / "research_r592_r578_extended_recent_official_benchmark.py"
R593_RESULT = RESEARCH / "r593_incremental_failure_attribution_result.json"
R593_PREREG = RESEARCH / "r593_incremental_failure_attribution_preregistration.json"
R593_RUNNER = ROOT / "scripts" / "research_r593_incremental_failure_attribution.py"
R588_RESULT = RESEARCH / "r588_r577a_window_extension_retest_result.json"
R588_PREREG = RESEARCH / "r588_r577a_window_extension_retest_preregistration.json"
R588_RUNNER = ROOT / "scripts" / "research_r588_r577a_window_extension_retest.py"
R584_RESULT = RESEARCH / "r584_financial_turnover_portfolio_result.json"
R584_RUNNER = ROOT / "scripts" / "research_r584_financial_turnover_portfolio.py"
R581_RUNNER = ROOT / "scripts" / "research_r581_untested_factor_screen.py"
R587C_RUNNER = ROOT / "scripts" / "research_r587c_market_conditioner_ic_prescreen.py"
R547_RUNNER = ROOT / "scripts" / "research_r547_incremental_factor_screen.py"
R530_RUNNER = ROOT / "scripts" / "research_r530_unified_factor_library_mc.py"
R533_RUNNER = ROOT / "scripts" / "research_r533_core_formal_portfolio.py"
R545_RUNNER = ROOT / "scripts" / "research_r545_stable7_risk_budget.py"
R554_RUNNER = ROOT / "scripts" / "research_r554_industry_neutral_confirmation.py"
R542_RUNNER = ROOT / "scripts" / "research_r542_recent_failure_attribution.py"
R576_RESULT = RESEARCH / "r576_macro_conditional_ic_result.json"
R577_RESULT = RESEARCH / "r577_macro_conditional_confirmation_result.json"
R577A_RESULT = RESEARCH / "r577a_pair_level_gate_amendment_result.json"

V3_TIMESERIES = DATA / "ext_data" / "alt_hs300_v3_2026_12_02" / "timeseries"
V4_TIMESERIES = DATA / "ext_data" / "alt_hs300_v4_2026_12_04" / "timeseries"
KLINE = DATA / "kline_daily_enriched"
MEMBERSHIP = RESEARCH / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet"
INDUSTRY = RESEARCH / "r526_unified_pit_bundle_window" / "industry_history.parquet"
CURRENT_MEMBERS = DATA / "hs300" / "current_members.json"
CROSSCHECK_NOTE = RESEARCH / "notes" / "r599_null_voting_crosscheck_2026-12-06.md"

START = date(2022, 5, 5)
TRAIN_END = date(2024, 12, 31)
VALIDATION_START = date(2025, 1, 1)
VALIDATION_END = date(2025, 10, 13)
RECENT_START = date(2025, 10, 14)
END = date(2026, 11, 5)
EXTENDED_END = date(2026, 12, 2)
POLLUTION_START = date(2026, 10, 19)
POLLUTION_END = date(2026, 11, 5)
EXPECTED_STALE_LAST_VALID = date(2026, 10, 16)
EXPECTED_STALE_STATE_NULL_START = date(2026, 10, 20)
EXPECTED_EXTENSION_SESSIONS = 19
EXPECTED_AFFECTED_PAIR_COUNT = 33
EXPECTED_STALE7_PAIR_COUNT = 32

WINDOWS = {
    "train": (START, TRAIN_END),
    "validation": (VALIDATION_START, VALIDATION_END),
    "recent": (RECENT_START, END),
}
COSTS = ("2x", "3x")
MAX_INCREMENTAL_P = 0.20
MAX_FDR_Q = 0.20
MAX_BASELINE_CORR = 0.95
VALIDATION_NOISE_FLOOR = -0.05

STALE_MACROS = (
    "ah_premium_chg_1m",
    "ah_premium_z",
    "hs300_turnover_z",
    "margin_safety_z",
    "nh_nl_diff_20d",
    "nh_nl_diff_z",
    "shibor_tightness_z",
)
VARIANT_IDS = ("r578_baseline", "r599_null_aware")
ENHANCEMENT_VARIANTS = ("r599_null_aware",)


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


R578 = _load_module("research_r578_macro_gated_portfolio")
R584 = _load_module("research_r584_financial_turnover_portfolio")
R591 = _load_module("research_r591_r578_extended_recent_portfolio_retest")
R542 = _load_module("research_r542_recent_failure_attribution")
R554 = _load_module("research_r554_industry_neutral_confirmation")


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _tree_hash(root: Path) -> str:
    digest = hashlib.sha256()
    paths = sorted(Path(root).glob("date=*/part.parquet"))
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


def verify_sidecar(path: Path) -> str:
    sidecar = Path(path).with_name(Path(path).name + ".sha256")
    if not Path(path).is_file() or not sidecar.is_file():
        raise FileNotFoundError(path)
    parts = sidecar.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != Path(path).name or parts[0] != sha256(path):
        raise RuntimeError(f"invalid sidecar: {path}")
    return parts[0]


def _write_immutable(path: Path, raw: bytes) -> None:
    path = Path(path)
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        raise FileExistsError(f"immutable artifact exists: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.unlink(missing_ok=True)
    with temporary.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    try:
        os.link(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    path.with_name(path.name + ".sha256").write_text(
        f"{hashlib.sha256(raw).hexdigest()}  {path.name}\n", encoding="ascii"
    )


def _input_paths() -> dict[str, Path]:
    return {
        "r578_result": R578_RESULT,
        "r578_preregistration": R578_PREREG,
        "r578_runner": R578_RUNNER,
        "r591_result": R591_RESULT,
        "r591_preregistration": R591_PREREG,
        "r591_runner": R591_RUNNER,
        "r592_result": R592_RESULT,
        "r592_preregistration": R592_PREREG,
        "r592_runner": R592_RUNNER,
        "r593_result": R593_RESULT,
        "r593_preregistration": R593_PREREG,
        "r593_runner": R593_RUNNER,
        "r588_result": R588_RESULT,
        "r588_preregistration": R588_PREREG,
        "r588_runner": R588_RUNNER,
        "r584_result": R584_RESULT,
        "r584_runner": R584_RUNNER,
        "r581_runner": R581_RUNNER,
        "r587c_runner": R587C_RUNNER,
        "r547_runner": R547_RUNNER,
        "r530_runner": R530_RUNNER,
        "r533_runner": R533_RUNNER,
        "r545_runner": R545_RUNNER,
        "r554_runner": R554_RUNNER,
        "r542_runner": R542_RUNNER,
        "r576_result": R576_RESULT,
        "r577_result": R577_RESULT,
        "r577a_result": R577A_RESULT,
        "r526_membership": MEMBERSHIP,
        "r526_industry": INDUSTRY,
        "current_members": CURRENT_MEMBERS,
        "r599_crosscheck_note": CROSSCHECK_NOTE,
    }


def _input_hashes() -> dict[str, str]:
    hashes = {name: sha256(path) for name, path in _input_paths().items()}
    hashes["v3_timeseries"] = _tree_hash(V3_TIMESERIES)
    hashes["v4_timeseries"] = _tree_hash(V4_TIMESERIES)
    hashes["kline_daily_enriched"] = _tree_hash(KLINE)
    return hashes


def _pairs_by_factor(
    pairs: list[dict[str, Any]], factor_ids: list[str]
) -> dict[str, list[dict[str, Any]]]:
    result: dict[str, list[dict[str, Any]]] = {factor_id: [] for factor_id in factor_ids}
    for pair in pairs:
        result[str(pair["factor_id"])].append(pair)
    return result


def _build_frame(
    root: Path,
) -> tuple[pl.DataFrame, pl.DataFrame, pl.DataFrame, pl.DataFrame, dict[str, Any]]:
    """Build the exact intermediate R578 frame before support aggregation."""
    pairs = R578.load_confirmed_pairs(root)
    factor_ids = sorted(R578.FACTOR_DIRECTIONS)
    membership = R578._load_membership(root)
    candidate_panel = R578._load_price_panel(root, membership)
    factor_frame = R578._load_factor_frame(root)
    macro_frame = R578._load_macro_frame(root)

    frame = (
        candidate_panel.select("symbol", "date")
        .join(factor_frame, on=["symbol", "date"], how="left")
        .sort(["date", "symbol"])
    )
    for factor_id in factor_ids:
        count = pl.col(factor_id).is_not_null().sum().over("date")
        rank = pl.col(factor_id).rank(method="average").over("date")
        percentile = ((rank - 1.0) / (count - 1.0).clip(lower_bound=1.0)).clip(0, 1)
        directional = (
            percentile if R578.FACTOR_DIRECTIONS[factor_id] == "high" else 1.0 - percentile
        )
        frame = frame.with_columns(
            pl.when(pl.col(factor_id).is_not_null() & (count >= R578.MIN_CROSS_SECTION))
            .then(directional)
            .otherwise(None)
            .alias(f"_rank_{factor_id}")
        )

    r576 = R578._load_module("research_r576_macro_conditional_ic")
    state_frames = []
    for macro_id in sorted({str(row["macro_id"]) for row in pairs}):
        state = r576.state_frame(macro_frame, macro_id, start=R578.START, train_end=R578.TRAIN_END)
        state_frames.append(state.select("date", pl.col("_high").alias(f"_state_{macro_id}")))
    states = state_frames[0]
    for extra in state_frames[1:]:
        states = states.join(extra, on="date", how="left")
    frame = frame.join(states, on="date", how="left").sort(["date", "symbol"])

    evidence = {
        "rows": int(frame.height),
        "dates": int(frame["date"].n_unique()),
        "date_min": str(frame["date"].min()),
        "date_max": str(frame["date"].max()),
        "pair_count": len(pairs),
        "factor_count": len(factor_ids),
        "macro_count": len({str(row["macro_id"]) for row in pairs}),
    }
    return frame, candidate_panel, membership, macro_frame, evidence


def _panel_from_frame(
    frame: pl.DataFrame,
    pairs_by_factor: dict[str, list[dict[str, Any]]],
    factor_ids: list[str],
    *,
    null_aware: bool,
) -> pl.DataFrame:
    work = frame
    for factor_id in factor_ids:
        factor_pairs = pairs_by_factor[factor_id]
        if not factor_pairs:
            raise RuntimeError(f"R599 factor has no macro pairs: {factor_id}")
        votes = []
        for pair in factor_pairs:
            state = pl.col(f"_state_{pair['macro_id']}")
            active = state == 1 if pair["direction"] == "high_state_better" else state == 0
            votes.append(
                pl.when(active)
                .then(1.0)
                .otherwise(pl.when(state.is_null()).then(None).otherwise(0.0))
            )
        if null_aware:
            numerator = pl.sum_horizontal([vote.fill_null(0.0) for vote in votes])
            denominator = pl.sum_horizontal([vote.is_not_null().cast(pl.Float64) for vote in votes])
            support = pl.when(denominator > 0.0).then(numerator / denominator).otherwise(None)
        else:
            support = pl.sum_horizontal([vote.fill_null(0.0) for vote in votes]) / float(
                len(factor_pairs)
            )
        work = work.with_columns(support.alias(f"_support_{factor_id}"))

    active_cols: list[str] = []
    for factor_id in factor_ids:
        support = pl.col(f"_support_{factor_id}")
        active_expr = (
            pl.when(support.is_not_null() & (support >= 0.5)).then(1).otherwise(0).cast(pl.Int8)
            if null_aware
            else (support >= 0.5).cast(pl.Int8)
        )
        alias = f"_active_{factor_id}"
        work = work.with_columns(active_expr.alias(alias))
        active_cols.append(alias)

    work = work.with_columns(
        pl.sum_horizontal([pl.col(alias) for alias in active_cols]).alias("_n_active")
    )
    fallback = pl.col("_n_active") < R578.MIN_ACTIVE_FACTORS
    for factor_id in factor_ids:
        work = work.with_columns(
            pl.when(fallback)
            .then(1)
            .otherwise(pl.col(f"_active_{factor_id}"))
            .alias(f"_weight_{factor_id}")
        )

    numerator = pl.sum_horizontal(
        [
            pl.when(
                (pl.col(f"_weight_{factor_id}") == 1) & pl.col(f"_rank_{factor_id}").is_not_null()
            )
            .then(pl.col(f"_rank_{factor_id}"))
            .otherwise(0.0)
            for factor_id in factor_ids
        ]
    )
    denominator = pl.sum_horizontal(
        [
            pl.when(
                (pl.col(f"_weight_{factor_id}") == 1) & pl.col(f"_rank_{factor_id}").is_not_null()
            )
            .then(1.0)
            .otherwise(0.0)
            for factor_id in factor_ids
        ]
    )
    core = pl.mean_horizontal([pl.col(f"_rank_{factor_id}") for factor_id in factor_ids]) * 100.0
    work = work.with_columns(
        (numerator / denominator * 100.0).alias("score"),
        core.alias("core_score"),
        pl.col("_n_active").alias("active_factor_count"),
    )
    return work.select("symbol", "date", "score", "core_score", "active_factor_count").sort(
        ["date", "symbol"]
    )


def _max_abs_diff(joined: pl.DataFrame, left: str, right: str) -> float:
    value = joined.select(
        pl.when(pl.col(left).fill_nan(None).is_null() & pl.col(right).fill_nan(None).is_null())
        .then(0.0)
        .when(pl.col(left).fill_nan(None).is_null() | pl.col(right).fill_nan(None).is_null())
        .then(float("inf"))
        .otherwise((pl.col(left).fill_nan(None) - pl.col(right).fill_nan(None)).abs())
        .max()
    ).item()
    return float(value or 0.0)


def _build_panels(
    root: Path,
) -> tuple[
    dict[str, pl.DataFrame],
    pl.DataFrame,
    pl.DataFrame,
    pl.DataFrame,
    pl.DataFrame,
    dict[str, Any],
]:
    frame, candidate_panel, membership, macro_frame, frame_evidence = _build_frame(root)
    pairs = R578.load_confirmed_pairs(root)
    factor_ids = sorted(R578.FACTOR_DIRECTIONS)
    pairs_by_factor = _pairs_by_factor(pairs, factor_ids)
    panels = {
        "r578_baseline": _panel_from_frame(frame, pairs_by_factor, factor_ids, null_aware=False),
        "r599_null_aware": _panel_from_frame(frame, pairs_by_factor, factor_ids, null_aware=True),
    }

    r578_panel, _r578_candidate, r578_coverage = R578.build_score_panel(root)
    baseline = panels["r578_baseline"]
    if baseline.height != r578_panel.height:
        raise RuntimeError("R599 baseline row count differs from R578.build_score_panel")
    joined = baseline.join(
        r578_panel.select(
            "symbol",
            "date",
            pl.col("score").alias("_r578_score"),
            pl.col("core_score").alias("_r578_core"),
            pl.col("active_factor_count").alias("_r578_active"),
        ),
        on=["symbol", "date"],
        how="inner",
    )
    if joined.height != r578_panel.height:
        raise RuntimeError("R599 baseline key set differs from R578.build_score_panel")
    score_diff = _max_abs_diff(joined, "score", "_r578_score")
    core_diff = _max_abs_diff(joined, "core_score", "_r578_core")
    active_diff = _max_abs_diff(joined, "active_factor_count", "_r578_active")
    if int(baseline["score"].is_not_null().sum()) != int(r578_coverage["score_non_null"]):
        raise RuntimeError("R599 baseline score null profile differs from R578")
    if score_diff > 1e-10 or core_diff > 1e-10 or active_diff != 0.0:
        raise RuntimeError(
            "R599 baseline panel differs from R578.build_score_panel: "
            f"score={score_diff}, core={core_diff}, active={active_diff}"
        )

    coverage = {
        "frame": frame_evidence,
        "r578_coverage": r578_coverage,
        "baseline_score_max_abs_diff": score_diff,
        "baseline_core_max_abs_diff": core_diff,
        "baseline_active_max_abs_diff": active_diff,
        "variants": {
            variant: {
                "rows": int(panel.height),
                "score_non_null": int(panel["score"].drop_nulls().len()),
                "score_null_count": int(panel["score"].null_count()),
                "active_factor_mean": round(float(panel["active_factor_count"].mean()), 5),
                "active_factor_min": int(panel["active_factor_count"].min()),
                "active_factor_max": int(panel["active_factor_count"].max()),
            }
            for variant, panel in panels.items()
        },
    }
    return panels, candidate_panel, membership, macro_frame, frame, coverage


def _curve_corr(
    run_a: dict[str, Any], run_b: dict[str, Any], start: date, end: date
) -> float | None:
    a = R554._curve_returns(run_a["curve"])
    b = R554._curve_returns(run_b["curve"])
    common = sorted(day for day in set(a) & set(b) if start <= date.fromisoformat(day) <= end)
    if len(common) < 3:
        return None
    av = [a[day] for day in common]
    bv = [b[day] for day in common]
    if statistics.pstdev(av) <= 0 or statistics.pstdev(bv) <= 0:
        return None
    return round(float(statistics.correlation(av, bv)), 8)


def _build_increments(runs: dict[tuple[str, str, str], dict[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {variant: {} for variant in ENHANCEMENT_VARIANTS}
    for variant in ENHANCEMENT_VARIANTS:
        for window in WINDOWS:
            result[variant][window] = {}
            for cost in COSTS:
                values = R584._paired_daily_delta(
                    runs[(variant, window, cost)],
                    runs[("r578_baseline", window, cost)],
                )
                stats = R584._increment_stats(values)
                stats["q_value"] = stats.get("p_value")
                result[variant][window][cost] = stats
    return result


def _formal_evidence_summary(variant_metrics: dict[str, Any]) -> dict[str, Any]:
    runs: dict[str, dict[str, Any]] = {}
    all_complete = True
    for window in WINDOWS:
        for cost in COSTS:
            evidence = variant_metrics[window][cost].get("execution_evidence") or {}
            complete = (
                evidence.get("persistence") == "saved"
                and evidence.get("lookahead") == "passed"
                and evidence.get("execution_timing") == "passed"
            )
            runs[f"{window}_{cost}"] = {
                "run_id": evidence.get("run_id"),
                "persistence": evidence.get("persistence"),
                "lookahead": evidence.get("lookahead"),
                "execution_timing": evidence.get("execution_timing"),
                "manifest_path": evidence.get("manifest_path"),
                "manifest_sha256": evidence.get("manifest_sha256"),
                "complete": complete,
            }
            all_complete = all_complete and complete
    return {
        "all_six_runs_complete": all_complete,
        "run_count": len(runs),
        "runs": runs,
    }


def _variant_gate(
    *,
    baseline_metrics: dict[str, Any],
    variant_metrics: dict[str, Any],
    increments: dict[str, Any],
    correlation: float | None,
    formal_evidence: dict[str, Any],
    max_exposure: float,
) -> dict[str, Any]:
    baseline_train = baseline_metrics["train"]["2x"]
    train = variant_metrics["train"]["2x"]
    validation = variant_metrics["validation"]["2x"]
    recent = variant_metrics["recent"]["2x"]
    inc = increments["train"]["2x"]
    train_delta = round(
        float(train["annual_excess_hs300"]) - float(baseline_train["annual_excess_hs300"]),
        10,
    )
    checks = {
        "train_excess_hs300_delta_vs_baseline_positive": train_delta > 0.0,
        "train_incremental_p_le_0_20": (
            inc.get("p_value") is not None and float(inc["p_value"]) <= MAX_INCREMENTAL_P
        ),
        "train_bh_fdr_q_le_0_20": (
            inc.get("q_value") is not None and float(inc["q_value"]) <= MAX_FDR_Q
        ),
        "baseline_corr_le_0_95": (
            correlation is not None and float(correlation) <= MAX_BASELINE_CORR
        ),
        "validation_excess_hs300_annual_gt_minus_0_05": (
            float(validation["annual_excess_hs300"]) > VALIDATION_NOISE_FLOOR
        ),
        "recent_excess_hs300_annual_positive": (float(recent["annual_excess_hs300"]) > 0.0),
        "max_exposure_le_1": float(max_exposure) <= 1.0,
        "formal_evidence_complete": (formal_evidence.get("all_six_runs_complete") is True),
    }
    return {
        "variant_id": "r599_null_aware",
        "checks": checks,
        "candidate_pass": all(checks.values()),
        "status": "candidate_pass" if all(checks.values()) else "reject",
        "train_excess_hs300_delta_vs_baseline": train_delta,
        "train_excess_hs300_annual": train["annual_excess_hs300"],
        "train_incremental_p": inc.get("p_value"),
        "train_incremental_q": inc.get("q_value"),
        "train_baseline_corr": correlation,
        "validation_excess_hs300_annual": validation["annual_excess_hs300"],
        "recent_excess_hs300_annual": recent["annual_excess_hs300"],
        "max_exposure": max_exposure,
        "formal_evidence": formal_evidence,
    }


def _macro_null_stats(
    macro_frame: pl.DataFrame,
    frame: pl.DataFrame,
    recent_dates: list[date],
    tail_dates: list[date],
    extension_dates: list[date],
    pair_macro_ids: list[str],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    state_dates = (
        frame.select("date", *[f"_state_{macro_id}" for macro_id in sorted(pair_macro_ids)])
        .unique()
        .sort("date")
    )
    for macro_id in sorted(pair_macro_ids):
        values = macro_frame.select("date", macro_id)
        valid_dates = set(values.filter(pl.col(macro_id).is_not_null())["date"].to_list())
        valid_recent = len(set(recent_dates) & valid_dates)
        valid_tail = len(set(tail_dates) & valid_dates)
        valid_extension = len(set(extension_dates) & valid_dates)
        null_dates_recent_extended = [
            str(day)
            for day in macro_frame.filter(
                (pl.col("date") >= RECENT_START) & (pl.col("date") <= EXTENDED_END)
            )
            .filter(pl.col(macro_id).is_null())["date"]
            .to_list()
        ]
        state_values = state_dates.select("date", f"_state_{macro_id}").filter(
            pl.col("date") >= RECENT_START
        )
        state_null_dates = state_values.filter(pl.col(f"_state_{macro_id}").is_null())[
            "date"
        ].to_list()

        def ratio(valid: int, total: int) -> float | None:
            return round(1.0 - valid / total, 8) if total else None

        rows.append(
            {
                "macro_id": macro_id,
                "is_declared_stale": macro_id in STALE_MACROS,
                "last_valid_date": (str(max(valid_dates)) if valid_dates else None),
                "first_valid_date": (str(min(valid_dates)) if valid_dates else None),
                "valid_dates": len(valid_dates),
                "recent_dates_total": len(recent_dates),
                "recent_valid_dates": valid_recent,
                "recent_null_ratio": ratio(valid_recent, len(recent_dates)),
                "tail_dates_total": len(tail_dates),
                "tail_valid_dates": valid_tail,
                "tail_null_ratio": ratio(valid_tail, len(tail_dates)),
                "extension_dates_total": len(extension_dates),
                "extension_valid_dates": valid_extension,
                "extension_null_ratio": ratio(valid_extension, len(extension_dates)),
                "first_null_date_recent_extended": (
                    null_dates_recent_extended[0] if null_dates_recent_extended else None
                ),
                "null_dates_recent_extended": null_dates_recent_extended,
                "state_null_start": str(state_null_dates[0]) if state_null_dates else None,
            }
        )
    return rows


def _factor_null_stats(
    frame: pl.DataFrame,
    pairs_by_factor: dict[str, list[dict[str, Any]]],
    factor_ids: list[str],
    dates: list[date],
) -> list[dict[str, Any]]:
    state_cols = [
        f"_state_{macro_id}"
        for macro_id in sorted(
            {str(pair["macro_id"]) for pairs in pairs_by_factor.values() for pair in pairs}
        )
    ]
    if dates:
        states = (
            frame.select("date", *state_cols)
            .unique()
            .filter(pl.col("date").is_in(dates))
            .sort("date")
        )
    else:
        states = frame.select("date", *state_cols).unique().head(0)
    rows = states.to_dicts()
    output: list[dict[str, Any]] = []
    for factor_id in factor_ids:
        macro_ids = [str(pair["macro_id"]) for pair in pairs_by_factor[factor_id]]
        pair_count = len(macro_ids)
        slots = len(rows) * pair_count
        null_slots = sum(
            1 for row in rows for macro_id in macro_ids if row.get(f"_state_{macro_id}") is None
        )
        any_null_dates = sum(
            1 for row in rows if any(row.get(f"_state_{m}") is None for m in macro_ids)
        )
        all_null_dates = sum(
            1 for row in rows if all(row.get(f"_state_{m}") is None for m in macro_ids)
        )
        output.append(
            {
                "factor_id": factor_id,
                "pair_count": pair_count,
                "macro_ids": macro_ids,
                "dates_total": len(rows),
                "null_vote_slots": null_slots,
                "vote_slots": slots,
                "null_vote_ratio": (round(null_slots / slots, 8) if slots else None),
                "dates_with_any_null": any_null_dates,
                "dates_all_null": all_null_dates,
            }
        )
    return output


def _active_set_diagnostics(
    frame: pl.DataFrame,
    pairs_by_factor: dict[str, list[dict[str, Any]]],
    factor_ids: list[str],
    dates: list[date],
) -> dict[str, Any]:
    state_cols = sorted(
        {f"_state_{pair['macro_id']}" for pairs in pairs_by_factor.values() for pair in pairs}
    )
    state_rows = (
        frame.select("date", *state_cols)
        .unique()
        .filter(pl.col("date").is_in(dates))
        .sort("date")
        .to_dicts()
    )
    baseline_distribution: dict[int, int] = {}
    null_aware_distribution: dict[int, int] = {}
    diff_dates = 0
    symmetric_differences: list[int] = []
    baseline_fallback_dates = 0
    null_aware_fallback_dates = 0
    for row in state_rows:
        baseline_active: set[str] = set()
        null_aware_active: set[str] = set()
        for factor_id in factor_ids:
            votes: list[float | None] = []
            for pair in pairs_by_factor[factor_id]:
                state = row.get(f"_state_{pair['macro_id']}")
                if state is None:
                    votes.append(None)
                else:
                    favorable = (
                        state == 1 if pair["direction"] == "high_state_better" else state == 0
                    )
                    votes.append(1.0 if favorable else 0.0)
            baseline_support = sum(v or 0.0 for v in votes) / len(votes)
            valid_votes = [v for v in votes if v is not None]
            null_support = sum(valid_votes) / len(valid_votes) if valid_votes else None
            if baseline_support >= 0.5:
                baseline_active.add(factor_id)
            if null_support is not None and null_support >= 0.5:
                null_aware_active.add(factor_id)
        baseline_n = len(baseline_active)
        null_n = len(null_aware_active)
        baseline_distribution[baseline_n] = baseline_distribution.get(baseline_n, 0) + 1
        null_aware_distribution[null_n] = null_aware_distribution.get(null_n, 0) + 1
        if baseline_n < R578.MIN_ACTIVE_FACTORS:
            baseline_fallback_dates += 1
        if null_n < R578.MIN_ACTIVE_FACTORS:
            null_aware_fallback_dates += 1
        symmetric = len(baseline_active ^ null_aware_active)
        symmetric_differences.append(symmetric)
        if symmetric:
            diff_dates += 1
    return {
        "panel_dates": len(state_rows),
        "active_set_diff_dates": diff_dates,
        "active_set_diff_ratio": (round(diff_dates / len(state_rows), 8) if state_rows else None),
        "mean_symmetric_difference": (
            round(sum(symmetric_differences) / diff_dates, 6) if diff_dates else None
        ),
        "mean_symmetric_difference_all_dates": (
            round(sum(symmetric_differences) / len(symmetric_differences), 6)
            if symmetric_differences
            else None
        ),
        "max_symmetric_difference": (max(symmetric_differences) if symmetric_differences else None),
        "baseline_fallback_dates": baseline_fallback_dates,
        "null_aware_fallback_dates": null_aware_fallback_dates,
        "baseline_n_active_distribution": {
            str(key): value for key, value in sorted(baseline_distribution.items())
        },
        "null_aware_n_active_distribution": {
            str(key): value for key, value in sorted(null_aware_distribution.items())
        },
    }


def _score_change_diagnostics(
    baseline_panel: pl.DataFrame,
    null_aware_panel: pl.DataFrame,
    start: date,
    end: date,
) -> dict[str, Any]:
    baseline = baseline_panel.filter((pl.col("date") >= start) & (pl.col("date") <= end)).select(
        "symbol", "date", pl.col("score").alias("baseline_score")
    )
    null_aware = null_aware_panel.filter(
        (pl.col("date") >= start) & (pl.col("date") <= end)
    ).select("symbol", "date", pl.col("score").alias("null_aware_score"))
    joined = baseline.join(null_aware, on=["symbol", "date"], how="inner")
    finite = joined.filter(
        pl.col("baseline_score").is_not_null()
        & pl.col("baseline_score").is_finite()
        & pl.col("null_aware_score").is_not_null()
        & pl.col("null_aware_score").is_finite()
    )
    changed = finite.filter((pl.col("null_aware_score") - pl.col("baseline_score")).abs() > 1e-12)
    return {
        "symbol_date_rows": int(joined.height),
        "finite_score_rows": int(finite.height),
        "changed_score_rows": int(changed.height),
        "changed_score_ratio_finite": (
            round(changed.height / finite.height, 8) if finite.height else None
        ),
        "changed_score_ratio_all_rows": (
            round(changed.height / joined.height, 8) if joined.height else None
        ),
    }


def _daily_excess_rows(
    baseline_curve: list[dict[str, Any]],
    null_aware_curve: list[dict[str, Any]],
    benchmark: dict[str, float],
    start: date,
    end: date,
) -> list[dict[str, Any]]:
    baseline = R554._curve_returns(baseline_curve)
    null_aware = R554._curve_returns(null_aware_curve)
    common = sorted(
        day
        for day in set(baseline) & set(null_aware) & set(benchmark)
        if start <= date.fromisoformat(day) <= end
    )
    return [
        {
            "date": day,
            "baseline_excess": round(baseline[day] - benchmark[day], 10),
            "null_aware_excess": round(null_aware[day] - benchmark[day], 10),
            "delta": round(
                (null_aware[day] - benchmark[day]) - (baseline[day] - benchmark[day]),
                10,
            ),
        }
        for day in common
    ]


def _pollution_window(
    runs: dict[tuple[str, str, str], dict[str, Any]],
    hs300: dict[str, float],
) -> dict[str, Any]:
    output: dict[str, Any] = {}
    for cost in COSTS:
        rows = _daily_excess_rows(
            runs[("r578_baseline", "recent", cost)]["curve"],
            runs[("r599_null_aware", "recent", cost)]["curve"],
            hs300,
            POLLUTION_START,
            POLLUTION_END,
        )
        baseline_values = [row["baseline_excess"] for row in rows]
        null_values = [row["null_aware_excess"] for row in rows]
        delta_values = [row["delta"] for row in rows]
        output[cost] = {
            "start": str(POLLUTION_START),
            "end": str(POLLUTION_END),
            "daily": rows,
            "baseline": R591._daily_stats(baseline_values),
            "null_aware": R591._daily_stats(null_values),
            "delta": R591._daily_stats(delta_values),
        }
    return output


def _extended_diagnostic(
    runtime: dict[str, Any],
    service: Any,
    extended_membership: pl.DataFrame,
    membership_evidence: dict[str, Any],
) -> dict[str, Any]:
    with R591._PatchedR578Data(extended_membership):
        panels, candidate_panel, _membership, _macro_frame, _frame, coverage = _build_panels(ROOT)
    hs300, benchmark_coverage = R591._load_hs300_returns(service)
    equal_weight = R554._load_equal_weight_returns(candidate_panel)
    runs: dict[str, dict[str, Any]] = {variant: {} for variant in VARIANT_IDS}
    for variant in VARIANT_IDS:
        prepared = R578._prepare(runtime, service, panels[variant], RECENT_START, EXTENDED_END)
        for cost in COSTS:
            run = R578._run_window(
                runtime,
                service,
                prepared,
                score_field="score",
                sizing="equal",
                start=RECENT_START,
                end=EXTENDED_END,
                cost_label=cost,
                label=f"r599_{variant}_extended_{cost}",
            )
            runs[variant][cost] = R591._extended_metrics(
                run, hs300, equal_weight, benchmark_coverage
            )
    comparison: dict[str, Any] = {}
    for cost in COSTS:
        baseline = runs["r578_baseline"][cost]
        null_aware = runs["r599_null_aware"][cost]
        baseline_inc = baseline["incremental"]["official_hs300"]
        null_inc = null_aware["incremental"]["official_hs300"]
        comparison[cost] = {
            "baseline_recent_excess_hs300_annual": baseline["excess_hs300_annual"],
            "null_aware_recent_excess_hs300_annual": null_aware["excess_hs300_annual"],
            "delta_recent_excess_hs300_annual": (
                round(
                    null_aware["excess_hs300_annual"] - baseline["excess_hs300_annual"],
                    10,
                )
                if null_aware["excess_hs300_annual"] is not None
                and baseline["excess_hs300_annual"] is not None
                else None
            ),
            "baseline_incremental_19d": baseline_inc,
            "null_aware_incremental_19d": null_inc,
            "delta_incremental_19d_excess": (
                round(null_inc["excess_hs300"] - baseline_inc["excess_hs300"], 10)
                if null_inc.get("excess_hs300") is not None
                and baseline_inc.get("excess_hs300") is not None
                else None
            ),
            "delta_incremental_19d_daily_mean": (
                round(
                    null_inc["daily_excess_hs300_mean"] - baseline_inc["daily_excess_hs300_mean"],
                    10,
                )
                if null_inc.get("daily_excess_hs300_mean") is not None
                and baseline_inc.get("daily_excess_hs300_mean") is not None
                else None
            ),
        }
    return {
        "diagnostic_only": True,
        "non_pit": True,
        "membership_evidence": membership_evidence,
        "benchmark_coverage": benchmark_coverage,
        "panel_coverage": coverage,
        "variants": runs,
        "comparison": comparison,
    }


def scientific_design() -> dict[str, Any]:
    return {
        "question": (
            "Does replacing R578's null-as-zero macro vote aggregation with "
            "null-aware voting restore recent HS300 excess without damaging "
            "train/validation evidence?"
        ),
        "hypothesis": (
            "Seven R578 macro series stop updating after 2026-10-16. R578's "
            "filled-zero votes mechanically suppress affected factors; removing "
            "null votes from both numerator and denominator should restore "
            "factor activation and improve recent excess relative to baseline."
        ),
        "audit_research_classification": RESEARCH_CLASSIFICATION,
        "contract_research_type": RESEARCH_TYPE,
        "primary_variant": "r599_null_aware",
        "variants": list(VARIANT_IDS),
        "baseline": {
            "id": "r578_baseline",
            "construction": "R578.build_score_panel conditional_equal panel, unchanged",
            "source_result": str(R578_RESULT.relative_to(ROOT)),
        },
        "supporting_crosscheck": {
            "path": str(CROSSCHECK_NOTE.relative_to(ROOT)),
            "sha256": sha256(CROSSCHECK_NOTE),
        },
        "mechanism_defect": {
            "summary": (
                "R578 fills null macro votes with zero while retaining the full "
                "pair denominator, treating missing data as an opposing vote."
            ),
            "internal_consistency": (
                "R578.support_fraction (lines 199-215) already skips null states "
                "and divides by the non-null vote count; build_score_panel "
                "(lines 515-529) duplicates the logic with fill_null(0) and a "
                "fixed denominator. R599 aligns panel aggregation to the "
                "helper's existing null-aware semantics rather than inventing a "
                "new rule."
            ),
            "stale_macros": list(STALE_MACROS),
            "expected_stale_last_valid_date": str(EXPECTED_STALE_LAST_VALID),
            "macro_value_null_start": "2026-10-19",
            "state_null_start": "2026-10-20",
            "pollution_panel_dates": 14,
            "pollution_fallback": (
                "0/14 pollution dates in both semantics; the defect changes "
                "active-set composition, not fallback frequency."
            ),
            "active_set_crosscheck": (
                "12/14 pollution dates (85.7%) have different active sets; "
                "mean symmetric difference 2.75 factors."
            ),
            "affected_pairs": {
                "total": EXPECTED_AFFECTED_PAIR_COUNT,
                "stale7": EXPECTED_STALE7_PAIR_COUNT,
                "hsi_rel_hs300_20d": 1,
            },
            "hsi_rel_hs300_20d_null_dates": [
                "2026-10-15",
                "2026-11-23..2026-12-02",
            ],
        },
        "null_aware_voting": {
            "numerator": "sum(non_null votes), with null votes contributing zero",
            "denominator": "count(non_null votes) for the factor's macro pairs",
            "zero_denominator_policy": "support=null and active=0; activation is not proven",
            "unchanged": (
                "rank percentile, direction, >=0.5 activation threshold, "
                "MIN_ACTIVE_FACTORS=2 fallback, equal weighting"
            ),
            "only_difference": (
                "null votes are removed from both numerator and denominator "
                "for null-aware; baseline uses R578's fill-null-with-zero "
                "over the full pair count"
            ),
        },
        "windows": {name: [str(start), str(end)] for name, (start, end) in WINDOWS.items()},
        "extended_diagnostic": {
            "end": str(EXTENDED_END),
            "incremental_window": ["2026-11-06", str(EXTENDED_END)],
            "expected_sessions": EXPECTED_EXTENSION_SESSIONS,
            "non_pit": True,
            "not_in_gate": True,
            "source": "R591/R592 current_members.json extension",
        },
        "execution": {
            "matching": "open_t+1",
            "max_positions": R578.MAX_POSITIONS,
            "max_hold_days": R578.MAX_HOLD_DAYS,
            "industry_cap": R578.INDUSTRY_CAP,
            "stop_loss": R578.STOP_LOSS,
            "cost_multiplier": 2,
            "cost_stress_multiplier": 3,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "gates": {
            "train_excess_hs300_delta_vs_baseline_positive": True,
            "train_incremental_p_max": MAX_INCREMENTAL_P,
            "train_bh_fdr_q_max": MAX_FDR_Q,
            "bh_family": "one enhancement variant; q=p",
            "baseline_correlation_max": MAX_BASELINE_CORR,
            "validation_excess_annual_min": VALIDATION_NOISE_FLOOR,
            "recent_excess_annual_positive": True,
            "max_exposure_max": 1.0,
            "formal_evidence_required": True,
            "formal_evidence_scope": "all six runs: train/validation/recent x 2x/3x",
            "known_limits": [
                "R599 is a diagnostic simulation, not project_formal evidence; R578's admitted_for_research status is unchanged.",
                "The seven stale macros are a data-pipeline problem; R599 only changes voting semantics and does not repair data.",
                "R578.support_fraction is already null-aware; build_score_panel's fill-null/fixed-denominator path is the internal inconsistency being tested.",
                "The pollution window had zero fallback dates in both semantics; the defect changes active-set composition (12/14 dates), not fallback frequency.",
                "hsi_rel_hs300_20d has extra nulls at 2026-10-15 and 2026-11-23..2026-12-02; only the first is inside the R578 panel window.",
                "The extended recent window uses the non-PIT current_members.json extension and is diagnostic disclosure only.",
                "R599 does not modify R578, R591, R592, R593, or R598 bytes.",
                "The R587C/R581 panel retains the documented PIT survivorship limitation.",
                "No 5x warning, GBM suite, parameter search, active version, order, paper target, or production enablement is produced.",
            ],
        },
        "standard_validation": {
            "schema_version": 1,
            "suite_version": "v1",
            "gbm": {
                "required": False,
                "status": "not_applicable",
                "reason": "Diagnostic portfolio simulation; no GBM standard-validation claim.",
            },
            "parameter_mc": {
                "required": False,
                "status": "not_applicable",
                "reason": "R578 construction, voting fix, windows, and gates are frozen.",
            },
        },
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }


def freeze_preregistration(root: Path = ROOT) -> Path:
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        raise FileExistsError(PREREG)
    design = scientific_design()
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": design["question"],
        "hypothesis": design["hypothesis"],
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "data_source": "project_r578_panel_with_r591_r592_extension",
        "input_hashes": _input_hashes(),
        "parameters": design,
        "sample": design["windows"],
        "execution": {
            "matching": "open_t+1",
            "cost_multiplier": 2,
            "cost_stress_multiplier": 3,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "gates": design["gates"],
        "falsification_checks": [
            "r578_baseline matches R578.build_score_panel with max absolute score difference < 1e-10",
            "only null-vote denominator/numerator aggregation differs for r599_null_aware",
            "seven declared stale macros have last valid date 2026-10-16",
            "zero non-null vote denominator maps support to null and active to 0",
            "strict R526 PIT membership is used for train/validation/recent; current_members is not used in the gate",
            "extended 2026-12-02 window is diagnostic only and explicitly non-PIT",
            "train/validation/recent windows and 2x/3x costs are frozen",
            "formal evidence must pass all six main runs",
            "supporting crosscheck note is hash-bound and reports the same active-set/score diagnostics",
            "no R578/R591/R592/R593/R598 file is modified",
            "no active version, orders, paper target, or production output",
        ],
        "output_policy": design["output_policy"],
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    ResearchPreregistration.model_validate(payload)
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    _write_immutable(PREREG, raw)
    return PREREG


def _verify_binding(root: Path = ROOT) -> str:
    verify_sidecar(PREREG)
    prereg = json.loads(PREREG.read_text(encoding="utf-8"))
    if prereg["runner_sha256"] != sha256(Path(__file__).resolve()):
        raise RuntimeError("R599 runner hash changed")
    for name, expected in _input_hashes().items():
        if prereg["input_hashes"].get(name) != expected:
            raise RuntimeError(f"R599 input changed: {name}")
    if tuple(prereg["parameters"].get("variants", [])) != VARIANT_IDS:
        raise RuntimeError("R599 variant set changed")
    if prereg["parameters"].get("mechanism_defect", {}).get("stale_macros") != list(STALE_MACROS):
        raise RuntimeError("R599 stale macro set changed")
    return verify_sidecar(PREREG)


def _run_grid(
    runtime: dict[str, Any],
    service: Any,
    panels: dict[str, pl.DataFrame],
) -> dict[tuple[str, str, str], dict[str, Any]]:
    runs: dict[tuple[str, str, str], dict[str, Any]] = {}
    for variant in VARIANT_IDS:
        for window, (start, end) in WINDOWS.items():
            prepared = R578._prepare(runtime, service, panels[variant], start, end)
            for cost in COSTS:
                runs[(variant, window, cost)] = R578._run_window(
                    runtime,
                    service,
                    prepared,
                    score_field="score",
                    sizing="equal",
                    start=start,
                    end=end,
                    cost_label=cost,
                    label=f"r599_{variant}_{window}_{cost}",
                )
    return runs


def run_study(root: Path = ROOT) -> dict[str, Any]:
    _verify_binding(root)
    panels, _candidate_panel, _membership, macro_frame, frame, panel_coverage = _build_panels(root)
    extended_membership, extended_membership_evidence = R591._load_extended_membership()
    if int(extended_membership_evidence["extension_sessions"]) != EXPECTED_EXTENSION_SESSIONS:
        raise RuntimeError("R599 extended membership session count changed")
    extension_dates = sorted(
        day for day in extended_membership["date"].unique().to_list() if END < day <= EXTENDED_END
    )
    pairs = R578.load_confirmed_pairs(root)
    factor_ids = sorted(R578.FACTOR_DIRECTIONS)
    pairs_by_factor = _pairs_by_factor(pairs, factor_ids)
    recent_dates = sorted(
        frame.filter((pl.col("date") >= RECENT_START) & (pl.col("date") <= END))["date"]
        .unique()
        .to_list()
    )
    tail_dates = sorted(
        frame.filter((pl.col("date") >= POLLUTION_START) & (pl.col("date") <= POLLUTION_END))[
            "date"
        ]
        .unique()
        .to_list()
    )
    pair_macro_ids = sorted({str(pair["macro_id"]) for pair in pairs})
    stale_pairs = [pair for pair in pairs if str(pair["macro_id"]) in STALE_MACROS]
    hsi_pairs = [pair for pair in pairs if str(pair["macro_id"]) == "hsi_rel_hs300_20d"]
    pair_impact = {
        "total_confirmed_pairs": len(pairs),
        "stale7_pairs": len(stale_pairs),
        "hsi_rel_pairs": len(hsi_pairs),
        "affected_pairs": len(stale_pairs) + len(hsi_pairs),
    }
    if pair_impact["stale7_pairs"] != EXPECTED_STALE7_PAIR_COUNT:
        raise RuntimeError("R599 stale7 pair count changed")
    if pair_impact["affected_pairs"] != EXPECTED_AFFECTED_PAIR_COUNT:
        raise RuntimeError("R599 affected pair count changed")
    macro_stats = _macro_null_stats(
        macro_frame,
        frame,
        recent_dates,
        tail_dates,
        extension_dates,
        pair_macro_ids,
    )
    stale_rows = {row["macro_id"]: row for row in macro_stats if row["is_declared_stale"]}
    if set(stale_rows) != set(STALE_MACROS):
        raise RuntimeError("R599 stale macro evidence set changed")
    for row in stale_rows.values():
        if row["last_valid_date"] != str(EXPECTED_STALE_LAST_VALID):
            raise RuntimeError(
                f"R599 stale macro {row['macro_id']} last valid date is "
                f"{row['last_valid_date']}, expected {EXPECTED_STALE_LAST_VALID}"
            )
        if row["first_null_date_recent_extended"] != "2026-10-19":
            raise RuntimeError("R599 stale macro value null start changed")
        if row["state_null_start"] != str(EXPECTED_STALE_STATE_NULL_START):
            raise RuntimeError("R599 stale macro state null start changed")
    hsi_row = next(row for row in macro_stats if row["macro_id"] == "hsi_rel_hs300_20d")
    hsi_nulls = set(hsi_row["null_dates_recent_extended"])
    if "2026-10-15" not in hsi_nulls or "2026-12-02" not in hsi_nulls:
        raise RuntimeError("R599 hsi_rel_hs300_20d null-date evidence changed")
    factor_stats = _factor_null_stats(frame, pairs_by_factor, factor_ids, recent_dates)
    factor_stats_tail = _factor_null_stats(frame, pairs_by_factor, factor_ids, tail_dates)
    active_set_diagnostics = _active_set_diagnostics(frame, pairs_by_factor, factor_ids, tail_dates)
    if active_set_diagnostics["panel_dates"] != 14:
        raise RuntimeError("R599 pollution panel date count changed")
    score_change_diagnostics = _score_change_diagnostics(
        panels["r578_baseline"], panels["r599_null_aware"], POLLUTION_START, POLLUTION_END
    )

    runtime = R542.load_runtime(root)
    service = runtime["p5"].portfolio._service()
    membership_pit = R578._load_membership(root)
    prices_pit = R578._load_price_panel(root, membership_pit)
    hs300, equal_weight = R584._load_benchmarks(service, membership_pit, prices_pit)
    runs = _run_grid(runtime, service, panels)

    variant_metrics: dict[str, Any] = {variant: {} for variant in VARIANT_IDS}
    for variant in VARIANT_IDS:
        for window in WINDOWS:
            variant_metrics[variant][window] = {}
            for cost in COSTS:
                variant_metrics[variant][window][cost] = R584._run_metrics(
                    runs[(variant, window, cost)],
                    hs300=hs300,
                    equal_weight=equal_weight,
                    label=f"r599_{variant}_{window}_{cost}",
                )
    increments = _build_increments(runs)
    correlation = _curve_corr(
        runs[("r599_null_aware", "train", "2x")],
        runs[("r578_baseline", "train", "2x")],
        START,
        TRAIN_END,
    )
    null_formal = _formal_evidence_summary(variant_metrics["r599_null_aware"])
    gate = _variant_gate(
        baseline_metrics=variant_metrics["r578_baseline"],
        variant_metrics=variant_metrics["r599_null_aware"],
        increments=increments["r599_null_aware"],
        correlation=correlation,
        formal_evidence=null_formal,
        max_exposure=1.0,
    )
    baseline_gate = {
        "variant_id": "r578_baseline",
        "status": "baseline",
        "candidate_pass": False,
        "train_excess_hs300_annual": variant_metrics["r578_baseline"]["train"]["2x"][
            "annual_excess_hs300"
        ],
        "validation_excess_hs300_annual": variant_metrics["r578_baseline"]["validation"]["2x"][
            "annual_excess_hs300"
        ],
        "recent_excess_hs300_annual": variant_metrics["r578_baseline"]["recent"]["2x"][
            "annual_excess_hs300"
        ],
        "train_baseline_corr": 1.0,
    }
    passing = [variant for variant in ENHANCEMENT_VARIANTS if gate["candidate_pass"]]
    admitted_count = len(passing)
    rejected_count = len(ENHANCEMENT_VARIANTS) - admitted_count
    contract_conclusion = "diagnostic_only" if admitted_count else "rejected"
    research_gate_conclusion = "admitted_for_research" if admitted_count else "rejected"

    extended = _extended_diagnostic(
        runtime, service, extended_membership, extended_membership_evidence
    )
    pollution = _pollution_window(runs, hs300)

    receipt = build_standard_validation_receipt(
        {
            "status": "not_applicable",
            "reason": "Diagnostic portfolio simulation; no GBM standard-validation claim.",
        },
        {
            "status": "not_applicable",
            "reason": "R578 construction, null-aware voting, windows, and gates are frozen.",
        },
        artifacts=[],
    )
    if not check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)["pass"]:
        raise RuntimeError("R599 standard validation failed")

    known_limits = [
        *scientific_design()["gates"]["known_limits"],
        "The baseline is R578.build_score_panel and is asserted before variant scoring.",
        "Null-aware voting removes null votes from numerator and denominator; zero valid votes yields active=0.",
        "The extended diagnostic uses non-PIT current membership and never enters the gate.",
    ]
    negative = [
        "R599 is a diagnostic simulation, not project_formal evidence.",
        "R578 admitted_for_research status is not changed by R599.",
        f"Variant statuses: r578_baseline=baseline, r599_null_aware={gate['status']}",
        "The seven stale macros are a data-pipeline problem; R599 does not repair data.",
        "The pollution window fallback did not trigger; the defect changes active-set composition, not fallback frequency.",
        "hsi_rel_hs300_20d has extra nulls outside the R578 panel window; the extended nulls are disclosure only.",
        "The extended 2026-12-02 window is non-PIT and is disclosure only.",
    ]
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "conclusion": contract_conclusion,
        "gate_results": {
            "admitted_count": admitted_count,
            "rejected_count": rejected_count,
            "passing_variants": passing,
            "gates": {"r578_baseline": baseline_gate, "r599_null_aware": gate},
            "research_gate_conclusion": research_gate_conclusion,
            "contract_conclusion": contract_conclusion,
            "variant_count": len(VARIANT_IDS),
            "enhancement_variant_count": len(ENHANCEMENT_VARIANTS),
            "selection_uses_recent": True,
            "recent_use": "required_robustness_gate_only",
        },
        "metrics": {
            "design": scientific_design(),
            "inputs": {
                "panel": panel_coverage,
                "macro_null_stats": macro_stats,
                "factor_null_vote_stats_recent": factor_stats,
                "factor_null_vote_stats_tail": factor_stats_tail,
                "pair_impact": pair_impact,
                "pollution_panel_diagnostic": {
                    **active_set_diagnostics,
                    **score_change_diagnostics,
                    "macro_value_null_start": "2026-10-19",
                    "state_null_start": "2026-10-20",
                },
                "supporting_evidence": {
                    "path": str(CROSSCHECK_NOTE.relative_to(ROOT)),
                    "sha256": sha256(CROSSCHECK_NOTE),
                },
                "membership": {
                    "pit_end": str(END),
                    "strict_r526": True,
                    "current_members_used_in_gate": False,
                },
                "extended_membership": extended_membership_evidence,
            },
            "baseline_windows": variant_metrics["r578_baseline"],
            "variant_windows": variant_metrics["r599_null_aware"],
            "deltas_vs_baseline": {
                window: {
                    cost: R584._delta_metrics(
                        variant_metrics["r599_null_aware"][window][cost],
                        variant_metrics["r578_baseline"][window][cost],
                    )
                    for cost in COSTS
                }
                for window in WINDOWS
            },
            "increment_tests": increments,
            "variant_correlations": {"r599_null_aware": correlation},
            "gates": {"r578_baseline": baseline_gate, "r599_null_aware": gate},
            "passing_variants": passing,
            "pollution_window": pollution,
            "extended_diagnostic": extended,
            "standard_validation": receipt,
            "known_limits": known_limits,
            "output_policy": scientific_design()["output_policy"],
        },
        "source_result_hashes": [
            sha256(R578_RESULT),
            sha256(R591_RESULT),
            sha256(R592_RESULT),
            sha256(R593_RESULT),
            sha256(R584_RESULT),
            _tree_hash(V3_TIMESERIES),
            _tree_hash(V4_TIMESERIES),
            _tree_hash(KLINE),
        ],
        "formal_evidence": None,
        "known_limits": known_limits,
        "negative_knowledge": negative,
        "output_policy": scientific_design()["output_policy"],
    }
    return payload


def render_markdown(payload: dict[str, Any]) -> str:
    metrics = payload["metrics"]
    gates = metrics["gates"]
    lines = [
        "# R599 R578 null-aware macro voting 修正",
        "",
        "> research_type=`diagnostic_simulation`；机制缺陷修复诊断，不是 project_formal。",
        "",
        "## 结论",
        "",
        f"- 合同结论：`{payload['conclusion']}`",
        f"- research gate：`{payload['gate_results']['research_gate_conclusion']}`",
        f"- admitted：{payload['gate_results']['admitted_count']} / rejected：{payload['gate_results']['rejected_count']}（enhancement variants）",
        "",
        "## Main variant gate",
        "",
        "| variant | train excess annual | train delta vs baseline | train p | train q | corr | validation excess annual | recent excess annual | status |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    baseline = gates["r578_baseline"]
    lines.append(
        f"| `r578_baseline` | {baseline['train_excess_hs300_annual']:+.6f} | 0.000000 | "
        f"— | — | 1.0 | {baseline['validation_excess_hs300_annual']:+.6f} | "
        f"{baseline['recent_excess_hs300_annual']:+.6f} | baseline |"
    )
    null_gate = gates["r599_null_aware"]
    lines.append(
        f"| `r599_null_aware` | {null_gate['train_excess_hs300_annual']:+.6f} | "
        f"{null_gate['train_excess_hs300_delta_vs_baseline']:+.6f} | "
        f"{null_gate['train_incremental_p']} | {null_gate['train_incremental_q']} | "
        f"{null_gate['train_baseline_corr']} | "
        f"{null_gate['validation_excess_hs300_annual']:+.6f} | "
        f"{null_gate['recent_excess_hs300_annual']:+.6f} | {null_gate['status']} |"
    )
    lines += [
        "",
        "## 污染段 2026-10-19..2026-11-05",
        "",
        "| cost | baseline cumulative excess | null-aware cumulative excess | baseline positive ratio | null-aware positive ratio |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for cost in COSTS:
        row = metrics["pollution_window"][cost]
        lines.append(
            f"| {cost} | {row['baseline']['cumulative']:+.6f} | "
            f"{row['null_aware']['cumulative']:+.6f} | "
            f"{row['baseline']['positive_ratio']} | {row['null_aware']['positive_ratio']} |"
        )
    lines += [
        "",
        "## Extended 19 天增量（非 PIT，仅披露）",
        "",
        "| cost | baseline excess annual | null-aware excess annual | delta annual | baseline incremental excess | null-aware incremental excess | delta incremental |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for cost in COSTS:
        row = metrics["extended_diagnostic"]["comparison"][cost]
        bi = row["baseline_incremental_19d"]
        ni = row["null_aware_incremental_19d"]

        def fmt(value: Any) -> str:
            return "NA" if value is None else f"{value:+.6f}"

        lines.append(
            f"| {cost} | {fmt(row['baseline_recent_excess_hs300_annual'])} | "
            f"{fmt(row['null_aware_recent_excess_hs300_annual'])} | "
            f"{fmt(row['delta_recent_excess_hs300_annual'])} | "
            f"{fmt(bi.get('excess_hs300'))} | {fmt(ni.get('excess_hs300'))} | "
            f"{fmt(row['delta_incremental_19d_excess'])} |"
        )
    lines += [
        "",
        "## Factor null-vote 比例（recent PIT）",
        "",
        "| factor | pairs | null vote ratio | dates any null | dates all null |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for row in metrics["inputs"]["factor_null_vote_stats_recent"]:
        lines.append(
            f"| `{row['factor_id']}` | {row['pair_count']} | {row['null_vote_ratio']} | "
            f"{row['dates_with_any_null']}/{row['dates_total']} | "
            f"{row['dates_all_null']}/{row['dates_total']} |"
        )
    lines += [
        "",
        "## 边界",
        "",
        *[f"- {item}" for item in payload["known_limits"]],
        "",
        "## 负知识",
        "",
        *[f"- {item}" for item in payload["negative_knowledge"]],
        "",
    ]
    return "\n".join(lines)


def publish_result(payload: dict[str, Any]) -> dict[str, Any]:
    prereg_hash = verify_sidecar(PREREG)
    envelope = ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": RESEARCH_ID,
            "research_type": RESEARCH_TYPE,
            "runner": RUNNER,
            "runner_sha256": sha256(Path(__file__).resolve()),
            "preregistration_sha256": prereg_hash,
            "generated_at": payload["generated_at"],
            "conclusion": payload["conclusion"],
            "gate_results": payload["gate_results"],
            "metrics": payload["metrics"],
            "source_result_hashes": payload["source_result_hashes"],
            "formal_evidence": None,
            "known_limits": payload["known_limits"],
            "negative_knowledge": payload["negative_knowledge"],
            "output_policy": payload["output_policy"],
        }
    )
    return publish_research_artifacts(
        DATA,
        preregistration_path=PREREG,
        result=envelope,
        markdown=render_markdown(payload),
        operation="r599_null_aware_macro_voting_published",
    ).__dict__


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    if args.freeze_preregistration:
        path = freeze_preregistration(ROOT)
        print(
            json.dumps(
                {
                    "preregistration": str(path.relative_to(ROOT)),
                    "preregistration_sha256": verify_sidecar(path),
                }
            )
        )
        return 0
    if args.preflight:
        design = scientific_design()
        design["preregistration_sha256"] = verify_sidecar(PREREG)
        design["preregistration_bound"] = _verify_binding(ROOT)
        print(json.dumps(design, ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R599 result already exists")
    payload = run_study(ROOT)
    published = publish_result(payload)
    print(
        json.dumps(
            {
                "research_id": RESEARCH_ID,
                "preregistration_sha256": verify_sidecar(PREREG),
                "result_sha256": published["result_sha256"],
                "ledger_record_id": published["ledger_record_id"],
                "admitted_count": payload["gate_results"]["admitted_count"],
                "rejected_count": payload["gate_results"]["rejected_count"],
                "passing_variants": payload["gate_results"]["passing_variants"],
                "conclusion": payload["conclusion"],
                "research_gate_conclusion": payload["gate_results"]["research_gate_conclusion"],
                "variant_summary": payload["metrics"]["gates"],
                "extended_comparison": payload["metrics"]["extended_diagnostic"]["comparison"],
            },
            ensure_ascii=False,
            indent=2,
            default=str,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
