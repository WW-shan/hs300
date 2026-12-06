#!/usr/bin/env python3
"""R602: R578 portfolio retest with repaired v5 macro data.

R602 keeps the frozen R578 gating logic, the same 73 confirmed pairs, and the
same strict R526 PIT membership. It compares three variants:

1. v3_baseline: R578.build_score_panel, unchanged.
2. v5_null_as_zero: v5 factor/macro data with R578's null-as-zero voting.
3. v5_null_aware: v5 data with R599's null-aware voting.

The main windows end at 2026-11-05. An extended recent window through
2026-12-02 is diagnostic only and uses the non-PIT current_members.json
extension implemented by R591/R592.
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

from app.factor_research.extended_parameter_data import _scan_timeseries_fields  # noqa: E402
from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)

RESEARCH_ID = "R602"
RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_CLASSIFICATION = "diagnostic_custom_simulation"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r602_v5_macro_repair_portfolio_preregistration.json"
)
RUNNER = "scripts/research_r602_v5_macro_repair_portfolio.py"

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r602_v5_macro_repair_portfolio_result.json"
MARKDOWN = RESEARCH / "r602_v5_macro_repair_portfolio_result.md"

R578_RESULT = RESEARCH / "r578_macro_gated_portfolio_result.json"
R578_PREREG = RESEARCH / "r578_macro_gated_portfolio_preregistration.json"
R578_RUNNER = ROOT / "scripts" / "research_r578_macro_gated_portfolio.py"
R599_RESULT = RESEARCH / "r599_null_aware_macro_voting_result.json"
R599_PREREG = RESEARCH / "r599_null_aware_macro_voting_preregistration.json"
R599_RUNNER = ROOT / "scripts" / "research_r599_null_aware_macro_voting.py"
R591_RESULT = RESEARCH / "r591_r578_extended_recent_portfolio_retest_result.json"
R591_PREREG = RESEARCH / "r591_r578_extended_recent_portfolio_retest_preregistration.json"
R591_RUNNER = ROOT / "scripts" / "research_r591_r578_extended_recent_portfolio_retest.py"
R592_RESULT = RESEARCH / "r592_r578_extended_recent_official_benchmark_result.json"
R592_PREREG = RESEARCH / "r592_r578_extended_recent_official_benchmark_preregistration.json"
R592_RUNNER = ROOT / "scripts" / "research_r592_r578_extended_recent_official_benchmark.py"
R593_RESULT = RESEARCH / "r593_incremental_failure_attribution_result.json"
R593_PREREG = RESEARCH / "r593_incremental_failure_attribution_preregistration.json"
R593_RUNNER = ROOT / "scripts" / "research_r593_incremental_failure_attribution.py"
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
V5_TIMESERIES = DATA / "ext_data" / "alt_hs300_v5_2026_12_06" / "timeseries"
V5_VERIFICATION = DATA / "research" / "r600_repair" / "v5_verification.json"
V5_BUILD_MANIFEST = DATA / "research" / "r600_repair" / "v5_build_manifest.json"
V5_SCAN_OVERRIDES = DATA / "research" / "r600_repair" / "scan_overrides.json"
KLINE = DATA / "kline_daily_enriched"
MEMBERSHIP = RESEARCH / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet"
INDUSTRY = RESEARCH / "r526_unified_pit_bundle_window" / "industry_history.parquet"
CURRENT_MEMBERS = DATA / "hs300" / "current_members.json"

EXPECTED_V5_TREE_SHA256 = "0b5132275f3ce72cb5ffb1da3e2863c46b0a9b6e1c7dec0b8daecf85157c3952"
EXPECTED_R599_RESULT_SHA256 = "0c7c5e121e31a1f0020f66fd215aa6ea695758d17af4e2a2d880b09f28f715fe"

START = date(2022, 5, 5)
TRAIN_END = date(2024, 12, 31)
VALIDATION_START = date(2025, 1, 1)
VALIDATION_END = date(2025, 10, 13)
RECENT_START = date(2025, 10, 14)
END = date(2026, 11, 5)
EXTENDED_END = date(2026, 12, 2)
POLLUTION_START = date(2026, 10, 19)
POLLUTION_END = date(2026, 11, 5)
EXPECTED_EXTENSION_SESSIONS = 19

WINDOWS = {
    "train": (START, TRAIN_END),
    "validation": (VALIDATION_START, VALIDATION_END),
    "recent": (RECENT_START, END),
}
COSTS = ("2x", "3x")
MAX_TRAIN_ABS_DELTA = 0.005
MIN_VALIDATION_DELTA = -0.005
MAX_RECENT_ONE_SIDED_P = 0.20

VARIANT_IDS = ("v3_baseline", "v5_null_as_zero", "v5_null_aware")
ENHANCEMENT_VARIANTS = ("v5_null_aware",)
V5_NULL_AWARE_VARIANT = "v5_null_aware"

STALE_MACROS_V5 = ("ah_premium_chg_1m", "ah_premium_z")
REPAIRED_MACROS_V5 = (
    "hs300_turnover_z",
    "margin_safety_z",
    "nh_nl_diff_20d",
    "nh_nl_diff_z",
    "shibor_tightness_z",
    "hsi_rel_hs300_20d",
)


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
    """R599/R578-style tree hash used for the enriched price tree."""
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


def _tree_hash_manifest(root: Path) -> str:
    """R600-compatible tree hash for extension timeseries datasets."""
    digest = hashlib.sha256()
    paths = sorted(Path(root).glob("date=*/part.parquet"))
    if not paths:
        raise FileNotFoundError(root)
    for path in paths:
        digest.update(path.parent.name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(sha256(path).encode("ascii"))
        digest.update(b"\n")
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
        "r599_result": R599_RESULT,
        "r599_preregistration": R599_PREREG,
        "r599_runner": R599_RUNNER,
        "r591_result": R591_RESULT,
        "r591_preregistration": R591_PREREG,
        "r591_runner": R591_RUNNER,
        "r592_result": R592_RESULT,
        "r592_preregistration": R592_PREREG,
        "r592_runner": R592_RUNNER,
        "r593_result": R593_RESULT,
        "r593_preregistration": R593_PREREG,
        "r593_runner": R593_RUNNER,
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
        "v5_verification": V5_VERIFICATION,
        "v5_build_manifest": V5_BUILD_MANIFEST,
        "v5_scan_overrides": V5_SCAN_OVERRIDES,
    }


def _input_hashes() -> dict[str, str]:
    hashes = {name: sha256(path) for name, path in _input_paths().items()}
    hashes["v3_timeseries"] = _tree_hash_manifest(V3_TIMESERIES)
    hashes["v4_timeseries"] = _tree_hash_manifest(V4_TIMESERIES)
    hashes["v5_timeseries"] = _tree_hash_manifest(V5_TIMESERIES)
    hashes["kline_daily_enriched"] = _tree_hash(KLINE)
    return hashes


def _v5_metadata() -> dict[str, Any]:
    verification = json.loads(V5_VERIFICATION.read_text(encoding="utf-8"))
    actual = _tree_hash_manifest(V5_TIMESERIES)
    if actual != EXPECTED_V5_TREE_SHA256:
        raise RuntimeError(f"R602 v5 tree hash changed: {actual}")
    if verification.get("tree_sha256") != EXPECTED_V5_TREE_SHA256:
        raise RuntimeError("R602 v5 verification tree hash changed")
    return {
        "tree_sha256": actual,
        "verification_path": str(V5_VERIFICATION.relative_to(ROOT)),
        "verification_sha256": sha256(V5_VERIFICATION),
        "build_manifest_path": str(V5_BUILD_MANIFEST.relative_to(ROOT)),
        "build_manifest_sha256": sha256(V5_BUILD_MANIFEST),
        "partition_count": verification.get("partition_count"),
        "first_date": verification.get("first_date"),
        "last_date": verification.get("last_date"),
        "columns": verification.get("columns"),
        "has_2026_10_15": verification.get("has_2026_10_15"),
    }


def _pairs_by_factor(
    pairs: list[dict[str, Any]], factor_ids: list[str]
) -> dict[str, list[dict[str, Any]]]:
    result: dict[str, list[dict[str, Any]]] = {factor_id: [] for factor_id in factor_ids}
    for pair in pairs:
        result[str(pair["factor_id"])].append(pair)
    return result


def _load_v5_factor_frame(root: Path) -> pl.DataFrame:
    mapping = {
        factor_id: factor_id.removeprefix("ext_alt_hs300_") for factor_id in R578.FACTOR_DIRECTIONS
    }
    frame = _scan_timeseries_fields(
        Path(root) / V5_TIMESERIES.relative_to(ROOT), sorted(mapping.values())
    )
    return frame.rename({value: key for key, value in mapping.items()}).sort(["symbol", "date"])


def _load_v5_macro_frame(root: Path) -> pl.DataFrame:
    pairs = R578.load_confirmed_pairs(root)
    fields = sorted({str(row["macro_id"]) for row in pairs})
    raw = _scan_timeseries_fields(Path(root) / V5_TIMESERIES.relative_to(ROOT), fields)
    return (
        raw.group_by("date")
        .agg([pl.col(field).drop_nulls().first().alias(field) for field in fields])
        .sort("date")
    )


def _build_frame(
    root: Path, source: str
) -> tuple[pl.DataFrame, pl.DataFrame, pl.DataFrame, pl.DataFrame, dict[str, Any]]:
    """Build the R578 intermediate frame for source v3 or v5."""
    if source not in {"v3", "v5"}:
        raise ValueError(source)
    pairs = R578.load_confirmed_pairs(root)
    factor_ids = sorted(R578.FACTOR_DIRECTIONS)
    membership = R578._load_membership(root)
    candidate_panel = R578._load_price_panel(root, membership)
    factor_frame = R578._load_factor_frame(root) if source == "v3" else _load_v5_factor_frame(root)
    macro_frame = R578._load_macro_frame(root) if source == "v3" else _load_v5_macro_frame(root)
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
        "source": source,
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
            raise RuntimeError(f"R602 factor has no macro pairs: {factor_id}")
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
    root: Path, source: str
) -> tuple[
    dict[str, pl.DataFrame],
    pl.DataFrame,
    pl.DataFrame,
    pl.DataFrame,
    pl.DataFrame,
    dict[str, Any],
]:
    frame, candidate_panel, membership, macro_frame, frame_evidence = _build_frame(root, source)
    pairs = R578.load_confirmed_pairs(root)
    factor_ids = sorted(R578.FACTOR_DIRECTIONS)
    pairs_by_factor = _pairs_by_factor(pairs, factor_ids)
    if source == "v3":
        panel = _panel_from_frame(frame, pairs_by_factor, factor_ids, null_aware=False)
        r578_panel, _r578_candidate, r578_coverage = R578.build_score_panel(root)
        if panel.height != r578_panel.height:
            raise RuntimeError("R602 v3 baseline row count differs from R578")
        joined = panel.join(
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
            raise RuntimeError("R602 v3 baseline key set differs from R578")
        score_diff = _max_abs_diff(joined, "score", "_r578_score")
        core_diff = _max_abs_diff(joined, "core_score", "_r578_core")
        active_diff = _max_abs_diff(joined, "active_factor_count", "_r578_active")
        if int(panel["score"].is_not_null().sum()) != int(r578_coverage["score_non_null"]):
            raise RuntimeError("R602 v3 baseline score null profile differs from R578")
        if score_diff > 1e-10 or core_diff > 1e-10 or active_diff != 0.0:
            raise RuntimeError(
                "R602 v3 baseline differs from R578.build_score_panel: "
                f"score={score_diff}, core={core_diff}, active={active_diff}"
            )
        panels = {"v3_baseline": panel}
        coverage = {
            "source": source,
            "frame": frame_evidence,
            "r578_coverage": r578_coverage,
            "baseline_score_max_abs_diff": score_diff,
            "baseline_core_max_abs_diff": core_diff,
            "baseline_active_max_abs_diff": active_diff,
            "variants": {
                "v3_baseline": {
                    "rows": int(panel.height),
                    "score_non_null": int(panel["score"].drop_nulls().len()),
                    "active_factor_mean": round(float(panel["active_factor_count"].mean()), 5),
                }
            },
        }
        return panels, candidate_panel, membership, macro_frame, frame, coverage

    panels = {
        "v5_null_as_zero": _panel_from_frame(frame, pairs_by_factor, factor_ids, null_aware=False),
        "v5_null_aware": _panel_from_frame(frame, pairs_by_factor, factor_ids, null_aware=True),
    }
    coverage = {
        "source": source,
        "frame": frame_evidence,
        "variants": {
            variant: {
                "rows": int(panel.height),
                "score_non_null": int(panel["score"].drop_nulls().len()),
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


def _one_sided_p(
    values: list[float], lag: int = 20
) -> tuple[float | None, float | None, float | None]:
    if len(values) <= lag + 2:
        return None, None, None
    nw = R584.stats_v2.newey_west_t(values, lag=lag)
    if nw is None:
        return None, None, None
    t_stat, mean, _se = nw
    p = float(1.0 - statistics.NormalDist().cdf(float(t_stat)))
    return round(float(t_stat), 8), round(float(mean), 10), round(p, 10)


def _build_increments(runs: dict[tuple[str, str, str], dict[str, Any]]) -> dict[str, Any]:
    output: dict[str, Any] = {variant: {} for variant in ("v5_null_as_zero", "v5_null_aware")}
    for variant in output:
        for window in WINDOWS:
            output[variant][window] = {}
            for cost in COSTS:
                values = R584._paired_daily_delta(
                    runs[(variant, window, cost)],
                    runs[("v3_baseline", window, cost)],
                )
                stats = R584._increment_stats(values)
                t_one, mean, p_one = _one_sided_p(values)
                stats["p_one_sided"] = p_one
                stats["t_one_sided"] = t_one
                stats["mean_daily_delta"] = mean
                output[variant][window][cost] = stats
    return output


def _formal_evidence_summary(variant_metrics: dict[str, Any]) -> dict[str, Any]:
    runs: dict[str, dict[str, Any]] = {}
    complete = True
    for window in WINDOWS:
        for cost in COSTS:
            evidence = variant_metrics[window][cost].get("execution_evidence") or {}
            ok = (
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
                "complete": ok,
            }
            complete = complete and ok
    return {"all_six_runs_complete": complete, "run_count": len(runs), "runs": runs}


def _variant_gate(
    *,
    baseline_metrics: dict[str, Any],
    variant_metrics: dict[str, Any],
    increments: dict[str, Any],
    formal_evidence: dict[str, Any],
    max_exposure: float,
) -> dict[str, Any]:
    baseline_train = baseline_metrics["train"]["2x"]
    baseline_validation = baseline_metrics["validation"]["2x"]
    baseline_recent = baseline_metrics["recent"]["2x"]
    train = variant_metrics["train"]["2x"]
    validation = variant_metrics["validation"]["2x"]
    recent = variant_metrics["recent"]["2x"]
    train_delta = round(
        float(train["annual_excess_hs300"]) - float(baseline_train["annual_excess_hs300"]), 10
    )
    validation_delta = round(
        float(validation["annual_excess_hs300"])
        - float(baseline_validation["annual_excess_hs300"]),
        10,
    )
    recent_delta = round(
        float(recent["annual_excess_hs300"]) - float(baseline_recent["annual_excess_hs300"]), 10
    )
    recent_inc = increments["recent"]["2x"]
    checks = {
        "recent_excess_hs300_delta_vs_v3_baseline_positive": recent_delta > 0.0,
        "train_abs_delta_le_0_005": abs(train_delta) <= MAX_TRAIN_ABS_DELTA,
        "validation_delta_ge_minus_0_005": validation_delta >= MIN_VALIDATION_DELTA,
        "recent_incremental_one_sided_p_le_0_20": (
            recent_inc.get("p_one_sided") is not None
            and float(recent_inc["p_one_sided"]) <= MAX_RECENT_ONE_SIDED_P
        ),
        "formal_evidence_complete": formal_evidence.get("all_six_runs_complete") is True,
        "max_exposure_le_1": float(max_exposure) <= 1.0,
    }
    return {
        "variant_id": V5_NULL_AWARE_VARIANT,
        "checks": checks,
        "candidate_pass": all(checks.values()),
        "status": "candidate_pass" if all(checks.values()) else "reject",
        "train_excess_hs300_annual": train["annual_excess_hs300"],
        "validation_excess_hs300_annual": validation["annual_excess_hs300"],
        "recent_excess_hs300_annual": recent["annual_excess_hs300"],
        "train_delta_vs_v3_baseline": train_delta,
        "validation_delta_vs_v3_baseline": validation_delta,
        "recent_delta_vs_v3_baseline": recent_delta,
        "recent_incremental_p_one_sided": recent_inc.get("p_one_sided"),
        "recent_incremental_p_two_sided": recent_inc.get("p_value"),
        "recent_incremental_nw_t": recent_inc.get("nw_t"),
        "max_exposure": max_exposure,
        "formal_evidence": formal_evidence,
    }


def _macro_coverage_table(
    macro_frame: pl.DataFrame,
    recent_dates: list[date],
    tail_dates: list[date],
    extension_dates: list[date],
    pair_macro_ids: list[str],
) -> list[dict[str, Any]]:
    rows = []
    for macro_id in sorted(pair_macro_ids):
        values = macro_frame.select("date", macro_id)
        valid_dates = set(values.filter(pl.col(macro_id).is_not_null())["date"].to_list())
        valid_recent = len(set(recent_dates) & valid_dates)
        valid_tail = len(set(tail_dates) & valid_dates)
        valid_ext = len(set(extension_dates) & valid_dates)

        def null_ratio(valid: int, total: int) -> float | None:
            return round(1.0 - valid / total, 8) if total else None

        status = (
            "stale"
            if macro_id in STALE_MACROS_V5
            else "repaired"
            if macro_id in REPAIRED_MACROS_V5
            else "unchanged"
        )
        rows.append(
            {
                "macro_id": macro_id,
                "v5_status": status,
                "last_valid_date": str(max(valid_dates)) if valid_dates else None,
                "recent_dates_total": len(recent_dates),
                "recent_valid_dates": valid_recent,
                "recent_nonnull_ratio": (
                    round(valid_recent / len(recent_dates), 8) if recent_dates else None
                ),
                "tail_dates_total": len(tail_dates),
                "tail_valid_dates": valid_tail,
                "tail_nonnull_ratio": (
                    round(valid_tail / len(tail_dates), 8) if tail_dates else None
                ),
                "extension_dates_total": len(extension_dates),
                "extension_valid_dates": valid_ext,
                "extension_nonnull_ratio": (
                    round(valid_ext / len(extension_dates), 8) if extension_dates else None
                ),
            }
        )
    return rows


def _macro_consistency(
    v3_macro: pl.DataFrame,
    v5_macro: pl.DataFrame,
    window: str,
    start: date,
    end: date,
    pair_macro_ids: list[str],
) -> dict[str, Any]:
    left = v3_macro.filter((pl.col("date") >= start) & (pl.col("date") <= end))
    right = v5_macro.filter((pl.col("date") >= start) & (pl.col("date") <= end))
    joined = left.join(right, on="date", how="full", coalesce=True, suffix="_v5")
    fields = {}
    max_diff = 0.0
    null_mismatch = 0
    for field in pair_macro_ids:
        x = pl.col(field)
        y = pl.col(field + "_v5")
        diff = joined.select((x - y).abs().max()).item()
        diff_value = 0.0 if diff is None else float(diff)
        mismatches = int(joined.filter(x.is_null() != y.is_null()).height)
        fields[field] = {
            "max_abs_diff": diff_value,
            "null_mismatch_count": mismatches,
        }
        max_diff = max(max_diff, diff_value)
        null_mismatch += mismatches
    return {
        "window": window,
        "start": str(start),
        "end": str(end),
        "dates": int(joined.height),
        "max_abs_diff": max_diff,
        "null_mismatch_count": null_mismatch,
        "fields": fields,
    }


def _factor_consistency(
    v3_factor: pl.DataFrame,
    v5_factor: pl.DataFrame,
    window: str,
    start: date,
    end: date,
    factor_ids: list[str],
) -> dict[str, Any]:
    left = v3_factor.filter((pl.col("date") >= start) & (pl.col("date") <= end))
    right = v5_factor.filter((pl.col("date") >= start) & (pl.col("date") <= end))
    joined = left.join(right, on=["symbol", "date"], how="inner", suffix="_v5")
    fields = {}
    max_diff = 0.0
    null_mismatch = 0
    for field in factor_ids:
        x = pl.col(field)
        y = pl.col(field + "_v5")
        diff = joined.select((x - y).abs().max()).item()
        diff_value = 0.0 if diff is None else float(diff)
        mismatches = int(joined.filter(x.is_null() != y.is_null()).height)
        fields[field] = {"max_abs_diff": diff_value, "null_mismatch_count": mismatches}
        max_diff = max(max_diff, diff_value)
        null_mismatch += mismatches
    return {
        "window": window,
        "start": str(start),
        "end": str(end),
        "rows": int(joined.height),
        "max_abs_diff": max_diff,
        "null_mismatch_count": null_mismatch,
        "fields": fields,
    }


def _daily_excess_rows_multi(
    curves: dict[str, list[dict[str, Any]]],
    benchmark: dict[str, float],
    start: date,
    end: date,
) -> list[dict[str, Any]]:
    returns = {variant: R554._curve_returns(curve) for variant, curve in curves.items()}
    common = sorted(
        set.intersection(*(set(values) for values in returns.values())) & set(benchmark)
    )
    common = [day for day in common if start <= date.fromisoformat(day) <= end]
    return [
        {
            "date": day,
            **{
                variant: round(values[day] - benchmark[day], 10)
                for variant, values in returns.items()
            },
            "v5_null_as_zero_minus_v3": round(
                returns["v5_null_as_zero"][day] - returns["v3_baseline"][day], 10
            ),
            "v5_null_aware_minus_v3": round(
                returns["v5_null_aware"][day] - returns["v3_baseline"][day], 10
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
        curves = {variant: runs[(variant, "recent", cost)]["curve"] for variant in VARIANT_IDS}
        rows = _daily_excess_rows_multi(curves, hs300, POLLUTION_START, POLLUTION_END)
        entry: dict[str, Any] = {
            "start": str(POLLUTION_START),
            "end": str(POLLUTION_END),
            "daily": rows,
        }
        for variant in VARIANT_IDS:
            values = [row[variant] for row in rows]
            entry[variant] = R591._daily_stats(values)
        entry["v5_null_as_zero_minus_v3"] = R591._daily_stats(
            [row["v5_null_as_zero_minus_v3"] for row in rows]
        )
        entry["v5_null_aware_minus_v3"] = R591._daily_stats(
            [row["v5_null_aware_minus_v3"] for row in rows]
        )
        output[cost] = entry
    return output


def _extended_diagnostic(
    runtime: dict[str, Any],
    service: Any,
    extended_membership: pl.DataFrame,
    membership_evidence: dict[str, Any],
) -> dict[str, Any]:
    with R591._PatchedR578Data(extended_membership):
        v3_panels, v3_candidate, _v3_membership, _v3_macro, _v3_frame, v3_coverage = _build_panels(
            ROOT, "v3"
        )
        v5_panels, v5_candidate, _v5_membership, _v5_macro, _v5_frame, v5_coverage = _build_panels(
            ROOT, "v5"
        )
    if v3_candidate.height != v5_candidate.height:
        raise RuntimeError("R602 extended candidate panels differ")
    panels = {**v3_panels, **v5_panels}
    hs300, benchmark_coverage = R591._load_hs300_returns(service)
    equal_weight = R554._load_equal_weight_returns(v5_candidate)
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
                label=f"r602_{variant}_extended_{cost}",
            )
            runs[variant][cost] = R591._extended_metrics(
                run, hs300, equal_weight, benchmark_coverage
            )
    comparison: dict[str, Any] = {}
    for cost in COSTS:
        baseline = runs["v3_baseline"][cost]
        entry: dict[str, Any] = {
            "v3_baseline_recent_excess_hs300_annual": baseline["excess_hs300_annual"],
            "v3_baseline_incremental_19d": baseline["incremental"]["official_hs300"],
            "variants": {},
        }
        for variant in ("v5_null_as_zero", "v5_null_aware"):
            row = runs[variant][cost]
            entry["variants"][variant] = {
                "recent_excess_hs300_annual": row["excess_hs300_annual"],
                "delta_recent_excess_hs300_annual": (
                    round(row["excess_hs300_annual"] - baseline["excess_hs300_annual"], 10)
                    if row["excess_hs300_annual"] is not None
                    and baseline["excess_hs300_annual"] is not None
                    else None
                ),
                "incremental_19d": row["incremental"]["official_hs300"],
                "delta_incremental_19d_excess": (
                    round(
                        row["incremental"]["official_hs300"]["excess_hs300"]
                        - baseline["incremental"]["official_hs300"]["excess_hs300"],
                        10,
                    )
                    if row["incremental"]["official_hs300"].get("excess_hs300") is not None
                    else None
                ),
            }
        comparison[cost] = entry
    return {
        "diagnostic_only": True,
        "non_pit": True,
        "membership_evidence": membership_evidence,
        "benchmark_coverage": benchmark_coverage,
        "panel_coverage": {"v3": v3_coverage, "v5": v5_coverage},
        "variants": runs,
        "comparison": comparison,
    }


def scientific_design() -> dict[str, Any]:
    return {
        "question": (
            "Does replacing R578's v3 macro/factor source with the repaired v5 "
            "source restore recent HS300 excess while preserving train and "
            "validation behavior?"
        ),
        "hypothesis": (
            "R600 repaired six of eight stale macro series. With the same 73 "
            "pairs, PIT membership, and R578 execution skeleton, v5 should "
            "restore recent factor activation and improve recent excess. "
            "v5_null_aware tests the corrected voting semantics when the two "
            "AH fields remain stale."
        ),
        "audit_research_classification": RESEARCH_CLASSIFICATION,
        "contract_research_type": RESEARCH_TYPE,
        "primary_variant": V5_NULL_AWARE_VARIANT,
        "variants": list(VARIANT_IDS),
        "baseline": {
            "id": "v3_baseline",
            "construction": "R578.build_score_panel conditional_equal panel, unchanged",
            "source_result": str(R578_RESULT.relative_to(ROOT)),
        },
        "data_sources": {
            "v3": str(V3_TIMESERIES.relative_to(ROOT)),
            "v5": str(V5_TIMESERIES.relative_to(ROOT)),
            "v5_tree_sha256": EXPECTED_V5_TREE_SHA256,
            "v5_verification": str(V5_VERIFICATION.relative_to(ROOT)),
            "v5_build_manifest": str(V5_BUILD_MANIFEST.relative_to(ROOT)),
            "v5_repair_status": {
                "repaired": list(REPAIRED_MACROS_V5),
                "stale": list(STALE_MACROS_V5),
                "note": "AH spot endpoint remained blocked (ProxyError); v5 keeps the old AH scan and AH fields are stale after 2026-10-16.",
            },
        },
        "variants_detail": {
            "v3_baseline": "R578 v3 panel, null-as-zero voting",
            "v5_null_as_zero": "v5 panel, R578 null-as-zero voting",
            "v5_null_aware": "v5 panel, R599 null-aware voting; null votes removed from numerator and denominator",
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
            "recent_excess_hs300_delta_vs_v3_baseline_positive": True,
            "train_abs_delta_max": MAX_TRAIN_ABS_DELTA,
            "validation_delta_min": MIN_VALIDATION_DELTA,
            "recent_incremental_one_sided_p_max": MAX_RECENT_ONE_SIDED_P,
            "formal_evidence_required": True,
            "formal_evidence_scope": "all six runs: train/validation/recent x 2x/3x",
            "max_exposure_max": 1.0,
            "known_limits": [
                "R602 is a diagnostic simulation, not project_formal evidence; R578's admitted_for_research status is unchanged.",
                "v5 repairs six of eight stale macro fields; ah_premium_z and ah_premium_chg_1m remain stale because the AH spot endpoint returned ProxyError.",
                "v5 vs v3 values are expected to match in train and validation; any train/validation delta should reflect only factor/macro splice effects, which are checked before interpretation.",
                "The extended 2026-12-02 window uses non-PIT current_members.json and is disclosure only.",
                "Recent has only 14 pollution-window trading days and 19 extended sessions; a positive direction can remain statistically underpowered.",
                "R602 does not modify R578, R591, R592, R593, R599, or the global VERSIONED_FULL_EXT_DATASET constant.",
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
                "reason": "R578 construction, v5 data source, windows, and gates are frozen.",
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
        "data_source": "project_r578_v3_vs_r600_v5",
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
            "v3_baseline matches R578.build_score_panel with max absolute score difference < 1e-10",
            "v5 tree hash matches R600 verification and the expected 0b513227... value",
            "v5 and v3 macro/factor values are compared in train and validation before interpreting deltas",
            "v5_null_as_zero uses R578 null-as-zero voting; v5_null_aware uses R599 null-aware voting",
            "strict R526 PIT membership is used for train/validation/recent",
            "recent gate uses one-sided NW20 p-value for v5_null_aware minus v3_baseline",
            "extended 2026-12-02 window is diagnostic only and explicitly non-PIT",
            "formal evidence must pass all six main runs",
            "no R578/R591/R592/R593/R599 file is modified and no global dataset constant is changed",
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
        raise RuntimeError("R602 runner hash changed")
    for name, expected in _input_hashes().items():
        if prereg["input_hashes"].get(name) != expected:
            raise RuntimeError(f"R602 input changed: {name}")
    if (
        prereg["parameters"].get("data_sources", {}).get("v5_tree_sha256")
        != EXPECTED_V5_TREE_SHA256
    ):
        raise RuntimeError("R602 v5 tree hash changed")
    if tuple(prereg["parameters"].get("variants", [])) != VARIANT_IDS:
        raise RuntimeError("R602 variant set changed")
    if sha256(R599_RESULT) != EXPECTED_R599_RESULT_SHA256:
        raise RuntimeError("R602 R599 result changed")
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
                    label=f"r602_{variant}_{window}_{cost}",
                )
    return runs


def run_study(root: Path = ROOT) -> dict[str, Any]:
    _verify_binding(root)
    v5_meta = _v5_metadata()
    v3_panels, v3_candidate, _v3_membership, v3_macro, v3_frame, v3_coverage = _build_panels(
        root, "v3"
    )
    v5_panels, v5_candidate, _v5_membership, v5_macro, _v5_frame, v5_coverage = _build_panels(
        root, "v5"
    )
    if v3_candidate.height != v5_candidate.height:
        raise RuntimeError("R602 v3/v5 candidate panel row count differs")
    panels = {**v3_panels, **v5_panels}

    extended_membership, extended_membership_evidence = R591._load_extended_membership()
    if int(extended_membership_evidence["extension_sessions"]) != EXPECTED_EXTENSION_SESSIONS:
        raise RuntimeError("R602 extended membership session count changed")
    extension_dates = sorted(
        day for day in extended_membership["date"].unique().to_list() if END < day <= EXTENDED_END
    )
    pairs = R578.load_confirmed_pairs(root)
    factor_ids = sorted(R578.FACTOR_DIRECTIONS)
    pair_macro_ids = sorted({str(pair["macro_id"]) for pair in pairs})
    recent_dates = sorted(
        v3_frame.filter((pl.col("date") >= RECENT_START) & (pl.col("date") <= END))["date"]
        .unique()
        .to_list()
    )
    tail_dates = sorted(
        v3_frame.filter((pl.col("date") >= POLLUTION_START) & (pl.col("date") <= POLLUTION_END))[
            "date"
        ]
        .unique()
        .to_list()
    )

    v3_factor = R578._load_factor_frame(root)
    v5_factor = _load_v5_factor_frame(root)
    macro_consistency = {
        "train": _macro_consistency(v3_macro, v5_macro, "train", START, TRAIN_END, pair_macro_ids),
        "validation": _macro_consistency(
            v3_macro, v5_macro, "validation", VALIDATION_START, VALIDATION_END, pair_macro_ids
        ),
    }
    factor_consistency = {
        "train": _factor_consistency(v3_factor, v5_factor, "train", START, TRAIN_END, factor_ids),
        "validation": _factor_consistency(
            v3_factor, v5_factor, "validation", VALIDATION_START, VALIDATION_END, factor_ids
        ),
    }
    macro_coverage = _macro_coverage_table(
        v5_macro, recent_dates, tail_dates, extension_dates, pair_macro_ids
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
                    label=f"r602_{variant}_{window}_{cost}",
                )
    increments = _build_increments(runs)
    null_formal = _formal_evidence_summary(variant_metrics["v5_null_aware"])
    gate = _variant_gate(
        baseline_metrics=variant_metrics["v3_baseline"],
        variant_metrics=variant_metrics["v5_null_aware"],
        increments=increments["v5_null_aware"],
        formal_evidence=null_formal,
        max_exposure=1.0,
    )
    passing = [variant for variant in ENHANCEMENT_VARIANTS if gate["candidate_pass"]]
    admitted_count = len(passing)
    rejected_count = len(ENHANCEMENT_VARIANTS) - admitted_count
    contract_conclusion = "diagnostic_only" if admitted_count else "rejected"
    research_gate_conclusion = "admitted_for_research" if admitted_count else "rejected"

    correlations = {
        "v5_null_as_zero": _curve_corr(
            runs[("v5_null_as_zero", "train", "2x")],
            runs[("v3_baseline", "train", "2x")],
            START,
            TRAIN_END,
        ),
        "v5_null_aware": _curve_corr(
            runs[("v5_null_aware", "train", "2x")],
            runs[("v3_baseline", "train", "2x")],
            START,
            TRAIN_END,
        ),
    }
    extended = _extended_diagnostic(
        runtime, service, extended_membership, extended_membership_evidence
    )
    pollution = _pollution_window(runs, hs300)

    receipt = build_standard_validation_receipt(
        {"status": "not_applicable", "reason": "Diagnostic portfolio simulation; no GBM claim."},
        {
            "status": "not_applicable",
            "reason": "R578 construction, v5 data source, windows, and gates are frozen.",
        },
        artifacts=[],
    )
    if not check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)["pass"]:
        raise RuntimeError("R602 standard validation failed")

    known_limits = [
        *scientific_design()["gates"]["known_limits"],
        "The v3 baseline is R578.build_score_panel and is asserted before variant scoring.",
        "v5 null-as-zero is a control; only v5 null-aware is gated.",
    ]
    negative = [
        "R602 is a diagnostic simulation, not project_formal evidence.",
        "R578 admitted_for_research status is not changed by R602.",
        f"Variant statuses: v3_baseline=baseline, v5_null_as_zero=control, v5_null_aware={gate['status']}",
        "v5 repairs six of eight stale macro fields; AH premium remains stale.",
        "The extended 2026-12-02 window is non-PIT and is disclosure only.",
    ]
    if (
        gate["checks"]["recent_excess_hs300_delta_vs_v3_baseline_positive"]
        and not gate["checks"]["recent_incremental_one_sided_p_le_0_20"]
    ):
        negative.append(
            "Recent excess improves in the expected direction but the one-sided NW20 p-value is above 0.20; the result is underpowered with only 14 pollution-window trading days."
        )
    if (
        gate["checks"]["recent_excess_hs300_delta_vs_v3_baseline_positive"]
        and gate["checks"]["train_abs_delta_le_0_005"]
        and gate["checks"]["validation_delta_ge_minus_0_005"]
    ):
        negative.append(
            "Directional data-repair effect is visible, but the formal gate still requires recent incremental significance."
        )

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
            "gates": {
                "v3_baseline": {
                    "variant_id": "v3_baseline",
                    "status": "baseline",
                    "candidate_pass": False,
                    "train_excess_hs300_annual": variant_metrics["v3_baseline"]["train"]["2x"][
                        "annual_excess_hs300"
                    ],
                    "validation_excess_hs300_annual": variant_metrics["v3_baseline"]["validation"][
                        "2x"
                    ]["annual_excess_hs300"],
                    "recent_excess_hs300_annual": variant_metrics["v3_baseline"]["recent"]["2x"][
                        "annual_excess_hs300"
                    ],
                },
                "v5_null_as_zero": {
                    "variant_id": "v5_null_as_zero",
                    "status": "control",
                    "candidate_pass": False,
                    "train_excess_hs300_annual": variant_metrics["v5_null_as_zero"]["train"]["2x"][
                        "annual_excess_hs300"
                    ],
                    "validation_excess_hs300_annual": variant_metrics["v5_null_as_zero"][
                        "validation"
                    ]["2x"]["annual_excess_hs300"],
                    "recent_excess_hs300_annual": variant_metrics["v5_null_as_zero"]["recent"][
                        "2x"
                    ]["annual_excess_hs300"],
                },
                "v5_null_aware": gate,
            },
            "research_gate_conclusion": research_gate_conclusion,
            "contract_conclusion": contract_conclusion,
            "variant_count": len(VARIANT_IDS),
            "enhancement_variant_count": len(ENHANCEMENT_VARIANTS),
            "selection_uses_recent": True,
            "recent_use": "required_gate_and_primary_effect_window",
        },
        "metrics": {
            "design": scientific_design(),
            "inputs": {
                "v5": v5_meta,
                "panels": {"v3": v3_coverage, "v5": v5_coverage},
                "macro_consistency": macro_consistency,
                "factor_consistency": factor_consistency,
                "macro_v5_coverage": macro_coverage,
                "extended_membership": extended_membership_evidence,
            },
            "baseline_windows": variant_metrics["v3_baseline"],
            "variant_windows": {
                "v5_null_as_zero": variant_metrics["v5_null_as_zero"],
                "v5_null_aware": variant_metrics["v5_null_aware"],
            },
            "deltas_vs_v3_baseline": {
                variant: {
                    window: {
                        cost: R584._delta_metrics(
                            variant_metrics[variant][window][cost],
                            variant_metrics["v3_baseline"][window][cost],
                        )
                        for cost in COSTS
                    }
                    for window in WINDOWS
                }
                for variant in ("v5_null_as_zero", "v5_null_aware")
            },
            "increment_tests": increments,
            "variant_correlations": correlations,
            "gates": {
                "v3_baseline": {"status": "baseline"},
                "v5_null_as_zero": {"status": "control"},
                "v5_null_aware": gate,
            },
            "passing_variants": passing,
            "pollution_window": pollution,
            "extended_diagnostic": extended,
            "standard_validation": receipt,
            "known_limits": known_limits,
            "output_policy": scientific_design()["output_policy"],
        },
        "source_result_hashes": [
            sha256(R578_RESULT),
            sha256(R599_RESULT),
            sha256(R591_RESULT),
            sha256(R592_RESULT),
            sha256(R593_RESULT),
            sha256(R584_RESULT),
            _tree_hash_manifest(V5_TIMESERIES),
            _tree_hash_manifest(V3_TIMESERIES),
            sha256(CURRENT_MEMBERS),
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
        "# R602 v5 宏观数据修复后 R578 组合重测",
        "",
        "> research_type=`diagnostic_simulation`；诊断模拟，不是 project_formal。",
        "",
        "## 结论",
        "",
        f"- 合同结论：`{payload['conclusion']}`",
        f"- research gate：`{payload['gate_results']['research_gate_conclusion']}`",
        f"- admitted：{payload['gate_results']['admitted_count']} / rejected：{payload['gate_results']['rejected_count']}（primary enhancement）",
        f"- v5 tree sha256：`{metrics['inputs']['v5']['tree_sha256']}`",
        "",
        "## Variant 主窗口",
        "",
        "| variant | train excess | validation excess | recent excess | train delta | validation delta | recent delta | recent one-sided p | status |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    baseline = metrics["baseline_windows"]
    lines.append(
        f"| `v3_baseline` | {baseline['train']['2x']['annual_excess_hs300']:+.6f} | "
        f"{baseline['validation']['2x']['annual_excess_hs300']:+.6f} | "
        f"{baseline['recent']['2x']['annual_excess_hs300']:+.6f} | — | — | — | — | baseline |"
    )
    for variant in ("v5_null_as_zero", "v5_null_aware"):
        m = metrics["variant_windows"][variant]
        d = metrics["deltas_vs_v3_baseline"][variant]
        g = gates[variant]
        if variant == "v5_null_aware":
            p = g.get("recent_incremental_p_one_sided")
            status = g["status"]
        else:
            p = "—"
            status = "control"
        lines.append(
            f"| `{variant}` | {m['train']['2x']['annual_excess_hs300']:+.6f} | "
            f"{m['validation']['2x']['annual_excess_hs300']:+.6f} | "
            f"{m['recent']['2x']['annual_excess_hs300']:+.6f} | "
            f"{d['train']['2x']['annual_excess_hs300']:+.6f} | "
            f"{d['validation']['2x']['annual_excess_hs300']:+.6f} | "
            f"{d['recent']['2x']['annual_excess_hs300']:+.6f} | {p} | {status} |"
        )
    lines += [
        "",
        "## 污染段 2026-10-19..2026-11-05",
        "",
        "| cost | v3 baseline cumulative | v5 null-as-zero cumulative | v5 null-aware cumulative | null-aware delta vs v3 |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for cost in COSTS:
        row = metrics["pollution_window"][cost]
        lines.append(
            f"| {cost} | {row['v3_baseline']['cumulative']:+.6f} | "
            f"{row['v5_null_as_zero']['cumulative']:+.6f} | "
            f"{row['v5_null_aware']['cumulative']:+.6f} | "
            f"{row['v5_null_aware_minus_v3']['cumulative']:+.6f} |"
        )
    lines += [
        "",
        "## Extended 19 天增量（非 PIT，仅披露）",
        "",
        "| cost | variant | extended recent annual | delta annual vs v3 | incremental 19d excess | delta incremental vs v3 |",
        "| --- | --- | ---: | ---: | ---: | ---: |",
    ]
    for cost in COSTS:
        comp = metrics["extended_diagnostic"]["comparison"][cost]
        lines.append(
            f"| {cost} | `v3_baseline` | {comp['v3_baseline_recent_excess_hs300_annual']:+.6f} | — | "
            f"{comp['v3_baseline_incremental_19d']['excess_hs300']:+.6f} | — |"
        )
        for variant in ("v5_null_as_zero", "v5_null_aware"):
            row = comp["variants"][variant]
            lines.append(
                f"| {cost} | `{variant}` | {row['recent_excess_hs300_annual']:+.6f} | "
                f"{row['delta_recent_excess_hs300_annual']:+.6f} | "
                f"{row['incremental_19d']['excess_hs300']:+.6f} | "
                f"{row['delta_incremental_19d_excess']:+.6f} |"
            )
    lines += [
        "",
        "## v5 macro recent 覆盖",
        "",
        "| macro | v5 status | last valid | recent non-null | tail non-null | extension non-null |",
        "| --- | --- | --- | ---: | ---: | ---: |",
    ]
    for row in metrics["inputs"]["macro_v5_coverage"]:
        lines.append(
            f"| `{row['macro_id']}` | {row['v5_status']} | {row['last_valid_date']} | "
            f"{row['recent_valid_dates']}/{row['recent_dates_total']} | "
            f"{row['tail_valid_dates']}/{row['tail_dates_total']} | "
            f"{row['extension_valid_dates']}/{row['extension_dates_total']} |"
        )
    lines += [
        "",
        "## v3 vs v5 一致性",
        "",
        "| window | macro dates | macro max abs diff | macro null mismatches | factor rows | factor max abs diff | factor null mismatches |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for window in ("train", "validation"):
        m = metrics["inputs"]["macro_consistency"][window]
        f = metrics["inputs"]["factor_consistency"][window]
        lines.append(
            f"| {window} | {m['dates']} | {m['max_abs_diff']} | {m['null_mismatch_count']} | "
            f"{f['rows']} | {f['max_abs_diff']} | {f['null_mismatch_count']} |"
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
        operation="r602_v5_macro_repair_portfolio_published",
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
        raise FileExistsError("R602 result already exists")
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
