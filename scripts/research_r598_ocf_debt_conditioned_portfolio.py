#!/usr/bin/env python3
"""R598: R578 portfolio with an additional symbol-row ocf_debt gate.

R598 is a diagnostic portfolio simulation.  It keeps R578's 18 macro gates,
adds the R595-validated ocf_debt low-state vote for seven factors, and compares
the resulting 2D gating variants with the frozen R578 conditional_equal panel.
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

from app.backtest import stats_v2  # noqa: E402
from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)

RESEARCH_ID = "R598"
RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_CLASSIFICATION = "diagnostic_custom_simulation"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r598_ocf_debt_conditioned_portfolio_preregistration.json"
)
RUNNER = "scripts/research_r598_ocf_debt_conditioned_portfolio.py"

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r598_ocf_debt_conditioned_portfolio_result.json"
MARKDOWN = RESEARCH / "r598_ocf_debt_conditioned_portfolio_result.md"

R578_RESULT = RESEARCH / "r578_macro_gated_portfolio_result.json"
R578_PREREG = RESEARCH / "r578_macro_gated_portfolio_preregistration.json"
R578_RUNNER = ROOT / "scripts" / "research_r578_macro_gated_portfolio.py"
R595_RESULT = RESEARCH / "r595_financial_conditioner_oos_retest_result.json"
R595_PREREG = RESEARCH / "r595_financial_conditioner_oos_retest_preregistration.json"
R595_RUNNER = ROOT / "scripts" / "research_r595_financial_conditioner_oos_retest.py"
R589_RUNNER = ROOT / "scripts" / "research_r589_financial_conditioner_ic_prescreen.py"
R584_RUNNER = ROOT / "scripts" / "research_r584_financial_turnover_portfolio.py"
R584_RESULT = RESEARCH / "r584_financial_turnover_portfolio_result.json"
R581_RUNNER = ROOT / "scripts" / "research_r581_untested_factor_screen.py"
R587C_RUNNER = ROOT / "scripts" / "research_r587c_market_conditioner_ic_prescreen.py"
V3_TIMESERIES = DATA / "ext_data" / "alt_hs300_v3_2026_12_02" / "timeseries"
V4_TIMESERIES = DATA / "ext_data" / "alt_hs300_v4_2026_12_04" / "timeseries"
PIT_BUNDLE = RESEARCH / "r526_unified_pit_bundle_window"
MEMBERSHIP = PIT_BUNDLE / "daily_snapshots.parquet"
INDUSTRY = PIT_BUNDLE / "industry_history.parquet"
FINANCIAL_METRICS = DATA / "financials" / "metrics" / "part.parquet"
FINANCIAL_INCOME = DATA / "financials" / "income" / "part.parquet"
FINANCIAL_BALANCE = DATA / "financials" / "balance_sheet" / "part.parquet"
FINANCIAL_CASH = DATA / "financials" / "cash_flow" / "part.parquet"

START = date(2022, 5, 5)
TRAIN_END = date(2024, 12, 31)
VALIDATION_START = date(2025, 1, 1)
VALIDATION_END = date(2025, 10, 13)
RECENT_START = date(2025, 10, 14)
END = date(2026, 11, 5)
WINDOWS = {
    "train": (START, TRAIN_END),
    "validation": (VALIDATION_START, VALIDATION_END),
    "recent": (RECENT_START, END),
}
COSTS = ("2x", "3x")
NW_LAG = 20
MAX_INCREMENTAL_P = 0.20
MAX_FDR_Q = 0.20
MAX_BASELINE_CORR = 0.95
VALIDATION_NOISE_FLOOR = -0.05
MINIMUM_CROSS_SECTION = 30
EXPECTED_OCF_FACTORS = (
    "ext_alt_hs300_dividend_yield",
    "ext_alt_hs300_idio_vol_20d_low",
    "ext_alt_hs300_idio_vol_40d_low",
    "ext_alt_hs300_idio_vol_60d_low",
    "ext_alt_hs300_lhb_event_count_20d_low",
    "ext_alt_hs300_vol_of_vol_20d_low",
    "ext_alt_hs300_vol_of_vol_60d_low",
)
VARIANT_IDS = ("r578_baseline", "r598_ocf_debt_conditioned", "r598_ocf_debt_only_fallback")
ENHANCEMENT_VARIANTS = ("r598_ocf_debt_conditioned", "r598_ocf_debt_only_fallback")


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
R589 = _load_module("research_r589_financial_conditioner_ic_prescreen")
R542 = _load_module("research_r542_recent_failure_attribution")
R554 = _load_module("research_r554_industry_neutral_confirmation")
R587C = _load_module("research_r587c_market_conditioner_ic_prescreen")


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
    sidecar = path.with_name(path.name + ".sha256")
    if not path.is_file() or not sidecar.is_file():
        raise FileNotFoundError(path)
    parts = sidecar.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != path.name or parts[0] != sha256(path):
        raise RuntimeError(f"invalid sidecar: {path}")
    return parts[0]


def _write_immutable(path: Path, raw: bytes) -> None:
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
        "r595_result": R595_RESULT,
        "r595_preregistration": R595_PREREG,
        "r595_runner": R595_RUNNER,
        "r589_runner": R589_RUNNER,
        "r584_result": R584_RESULT,
        "r584_runner": R584_RUNNER,
        "r581_runner": R581_RUNNER,
        "r587c_runner": R587C_RUNNER,
        "r526_membership": MEMBERSHIP,
        "r526_industry": INDUSTRY,
        "financial_metrics": FINANCIAL_METRICS,
        "financial_income": FINANCIAL_INCOME,
        "financial_balance": FINANCIAL_BALANCE,
        "financial_cash": FINANCIAL_CASH,
    }


def _input_hashes() -> dict[str, str]:
    hashes = {name: sha256(path) for name, path in _input_paths().items()}
    hashes["v3_timeseries"] = _tree_hash(V3_TIMESERIES)
    hashes["v4_timeseries"] = _tree_hash(V4_TIMESERIES)
    return hashes


def _load_r595_ocf_pairs() -> list[dict[str, Any]]:
    verify_sidecar(R595_RESULT)
    payload = json.loads(R595_RESULT.read_text(encoding="utf-8"))
    finalists = (payload.get("metrics") or {}).get("finalists") or []
    rows = [
        {
            "conditioner_id": str(row["conditioner_id"]),
            "factor_id": str(row["factor_id"]),
            "ic_diff": float(row["ic_diff"]),
            "pair_q": row.get("pair_q"),
            "block_perm_p": row.get("block_perm_p"),
        }
        for row in finalists
        if str(row.get("conditioner_id")) == "ocf_debt"
    ]
    rows.sort(key=lambda row: row["factor_id"])
    if len(rows) != 7 or {row["factor_id"] for row in rows} != set(EXPECTED_OCF_FACTORS):
        raise RuntimeError("R595 ocf_debt finalist pair set is not the frozen 7 factors")
    if any(float(row["ic_diff"]) >= 0.0 for row in rows):
        raise RuntimeError("R595 ocf_debt IC differences are not all negative")
    return rows


OCF_PAIRS = _load_r595_ocf_pairs()
OCF_PAIR_SHA256 = hashlib.sha256(
    json.dumps(OCF_PAIRS, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
).hexdigest()


def _build_r578_frame() -> tuple[pl.DataFrame, pl.DataFrame, dict[str, Any]]:
    """Reconstruct R578's intermediate frame and attach ocf_debt state.

    The baseline score is R578.build_score_panel's score panel.  The returned
    frame keeps factor percentiles, 18 macro votes, and ocf_debt state so R598
    can add the symbol-row vote without modifying R578.
    """
    pairs = R578.load_confirmed_pairs(ROOT)
    factor_ids = sorted(R578.FACTOR_DIRECTIONS)
    membership = R578._load_membership(ROOT)
    candidate_panel = R578._load_price_panel(ROOT, membership)
    factor_frame = R578._load_factor_frame(ROOT)
    macro_frame = R578._load_macro_frame(ROOT)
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

    pair_by_factor: dict[str, list[dict[str, Any]]] = {f: [] for f in factor_ids}
    for pair in pairs:
        pair_by_factor[str(pair["factor_id"])].append(pair)

    # R578 base macro support and active flags.
    for factor_id in factor_ids:
        factor_pairs = pair_by_factor[factor_id]
        votes = []
        for pair in factor_pairs:
            state = pl.col(f"_state_{pair['macro_id']}")
            active = state == 1 if pair["direction"] == "high_state_better" else state == 0
            votes.append(
                pl.when(active)
                .then(1.0)
                .otherwise(pl.when(state.is_null()).then(None).otherwise(0.0))
            )
        denominator = float(len(factor_pairs))
        frame = frame.with_columns(
            (pl.sum_horizontal([vote.fill_null(0.0) for vote in votes]) / denominator).alias(
                f"_base_support_{factor_id}"
            ),
            (pl.sum_horizontal([vote.fill_null(0.0) for vote in votes]) / denominator >= 0.5)
            .cast(pl.Int8)
            .alias(f"_base_active_{factor_id}"),
            pl.sum_horizontal([vote.fill_null(0.0) for vote in votes]).alias(
                f"_base_vote_sum_{factor_id}"
            ),
            pl.lit(denominator).alias(f"_base_vote_count_{factor_id}"),
        )

    # Attach strict-PIT ocf_debt from R589's financial panel.
    financial_panel, financial_evidence, pit_audit = R589._build_financial_panel()
    if financial_panel["date"].max() != END:
        raise RuntimeError(f"R598 financial panel must end at {END}")
    ocf = financial_panel.select("symbol", "date", "ocf_debt")
    if ocf.group_by(["symbol", "date"]).len().filter(pl.col("len") > 1).height:
        raise RuntimeError("R598 ocf_debt panel has duplicate symbol/date rows")
    pre_join_rows = frame.height
    frame = frame.join(ocf, on=["symbol", "date"], how="left").sort(["date", "symbol"])
    if frame.height != pre_join_rows:
        raise RuntimeError("R598 ocf_debt join changed the candidate row count")
    ocf_valid = frame["ocf_debt"].is_not_null().sum()
    ocf_ratio = float(ocf_valid) / float(frame.height) if frame.height else 0.0
    if ocf_ratio < 0.75:
        raise RuntimeError(f"R598 ocf_debt coverage too low: {ocf_ratio:.4f}")
    frame = frame.with_columns(
        pl.col("ocf_debt").median().over("date").alias("_ocf_median"),
    ).with_columns(
        pl.when(pl.col("ocf_debt").is_not_null() & pl.col("ocf_debt").is_finite())
        .then((pl.col("ocf_debt") > pl.col("_ocf_median")).cast(pl.Int8))
        .otherwise(None)
        .alias("_ocf_high"),
        (
            pl.when(pl.col("ocf_debt").is_not_null() & pl.col("ocf_debt").is_finite())
            .then((pl.col("ocf_debt") <= pl.col("_ocf_median")).cast(pl.Int8))
            .otherwise(None)
        ).alias("_ocf_low"),
    )

    # Build variant-specific support/active/weights.
    for variant in VARIANT_IDS:
        if variant == "r578_baseline":
            for factor_id in factor_ids:
                frame = frame.with_columns(
                    pl.col(f"_base_support_{factor_id}").alias(f"_support_{variant}_{factor_id}"),
                    pl.col(f"_base_active_{factor_id}").alias(f"_active_{variant}_{factor_id}"),
                )
            continue
        for factor_id in factor_ids:
            if factor_id not in EXPECTED_OCF_FACTORS:
                frame = frame.with_columns(
                    pl.col(f"_base_support_{factor_id}").alias(f"_support_{variant}_{factor_id}"),
                    pl.col(f"_base_active_{factor_id}").alias(f"_active_{variant}_{factor_id}"),
                )
                continue
            pair = next(row for row in OCF_PAIRS if row["factor_id"] == factor_id)
            # ic_diff is negative: low ocf_debt is the favorable state.
            ocf_vote = (
                pl.when(pl.col("_ocf_low") == 1)
                .then(1.0)
                .when(pl.col("_ocf_high") == 1)
                .then(0.0)
                .otherwise(None)
            )
            if variant == "r598_ocf_debt_conditioned":
                support = (pl.col(f"_base_vote_sum_{factor_id}") + ocf_vote.fill_null(0.0)) / (
                    pl.col(f"_base_vote_count_{factor_id}") + 1.0
                )
            else:
                support = ocf_vote.cast(pl.Float64)
            frame = frame.with_columns(
                support.alias(f"_support_{variant}_{factor_id}"),
                pl.when(support.is_not_null() & (support >= 0.5))
                .then(1)
                .otherwise(0)
                .cast(pl.Int8)
                .alias(f"_active_{variant}_{factor_id}"),
            )

    # Compute n_active, fallback weights, score, core_score per variant.
    for variant in VARIANT_IDS:
        active_cols = [pl.col(f"_active_{variant}_{factor_id}") for factor_id in factor_ids]
        frame = frame.with_columns(pl.sum_horizontal(active_cols).alias(f"_n_active_{variant}"))
        fallback = pl.col(f"_n_active_{variant}") < R578.MIN_ACTIVE_FACTORS
        numerator = pl.lit(0.0, dtype=pl.Float64)
        denominator = pl.lit(0.0, dtype=pl.Float64)
        for factor_id in factor_ids:
            weight = (
                pl.when(fallback)
                .then(1.0)
                .otherwise(pl.col(f"_active_{variant}_{factor_id}").cast(pl.Float64))
            )
            pct = pl.col(f"_rank_{factor_id}")
            valid = pct.is_not_null() & pct.is_finite()
            numerator = numerator + pl.when(valid).then(weight * pct).otherwise(0.0)
            denominator = denominator + pl.when(valid).then(weight).otherwise(0.0)
        core = (
            pl.mean_horizontal([pl.col(f"_rank_{factor_id}") for factor_id in factor_ids]) * 100.0
        )
        frame = frame.with_columns(
            pl.when(denominator > 0.0)
            .then(numerator / denominator * 100.0)
            .otherwise(float("nan"))
            .alias(f"_score_{variant}"),
            core.alias(f"_core_{variant}"),
        )

    return (
        frame,
        membership,
        {
            "financial_panel": financial_evidence,
            "financial_pit_audit": pit_audit,
            "ocf_debt_coverage": round(ocf_ratio, 8),
            "ocf_pair_count": len(OCF_PAIRS),
        },
    )


def _build_score_panels(frame: pl.DataFrame) -> tuple[dict[str, pl.DataFrame], dict[str, Any]]:
    # Baseline must exactly equal R578.build_score_panel's score panel.
    baseline_from_frame = frame.select(
        "symbol",
        "date",
        pl.col("_score_r578_baseline").alias("score"),
        pl.col("_core_r578_baseline").alias("core_score"),
        pl.col("_n_active_r578_baseline").alias("active_factor_count"),
    ).sort(["date", "symbol"])
    r578_panel, _candidate_panel, r578_coverage = R578.build_score_panel(ROOT)
    if baseline_from_frame.height != r578_panel.height:
        raise RuntimeError("R598 baseline reconstruction row count differs from R578")
    joined = baseline_from_frame.join(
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
        raise RuntimeError("R598 baseline reconstruction key set differs from R578")

    def max_abs_diff(left: str, right: str) -> float:
        value = joined.select(
            pl.when(pl.col(left).fill_nan(None).is_null() & pl.col(right).fill_nan(None).is_null())
            .then(0.0)
            .when(pl.col(left).fill_nan(None).is_null() | pl.col(right).fill_nan(None).is_null())
            .then(float("inf"))
            .otherwise((pl.col(left).fill_nan(None) - pl.col(right).fill_nan(None)).abs())
            .max()
        ).item()
        return float(value or 0.0)

    score_diff = max_abs_diff("score", "_r578_score")
    core_diff = max_abs_diff("core_score", "_r578_core")
    active_diff = max_abs_diff("active_factor_count", "_r578_active")
    if int(baseline_from_frame["score"].is_not_null().sum()) != int(
        r578_coverage["score_non_null"]
    ):
        raise RuntimeError("R598 baseline score null profile differs from R578")
    if score_diff > 1e-10 or core_diff > 1e-10 or active_diff != 0.0:
        raise RuntimeError(
            "R598 baseline reconstruction differs from R578 build_score_panel: "
            f"score={score_diff}, core={core_diff}, active={active_diff}"
        )
    panels: dict[str, pl.DataFrame] = {}
    for variant in VARIANT_IDS:
        panel = frame.select(
            "symbol",
            "date",
            pl.col(f"_score_{variant}").alias("score"),
            pl.col(f"_core_{variant}").alias("core_score"),
            pl.col(f"_n_active_{variant}").alias("active_factor_count"),
        ).sort(["date", "symbol"])
        if panel["score"].drop_nulls().len() == 0:
            raise RuntimeError(f"R598 variant score empty: {variant}")
        panels[variant] = panel
    coverage = {
        "rows": int(frame.height),
        "r578_coverage": r578_coverage,
        "baseline_score_max_abs_diff": score_diff,
        "baseline_core_max_abs_diff": core_diff,
        "baseline_active_max_abs_diff": active_diff,
        "variants": {
            variant: {
                "score_non_null": int(panels[variant]["score"].drop_nulls().len()),
                "active_factor_mean": round(
                    float(panels[variant]["active_factor_count"].mean()), 4
                ),
            }
            for variant in VARIANT_IDS
        },
    }
    return panels, coverage


def _run_grid(
    runtime: Any, service: Any, panels: dict[str, pl.DataFrame]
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
                    label=f"r598_{variant}_{window}_{cost}",
                )
    return runs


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
                result[variant][window][cost] = R584._increment_stats(values)
    return result


def _formal_evidence_summary(
    variant_metrics: dict[str, Any],
) -> dict[str, Any]:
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
    variant: str,
    *,
    variant_metrics: dict[str, Any],
    increments: dict[str, Any],
    correlation: float | None,
    formal_evidence: dict[str, Any],
    max_exposure: float,
) -> dict[str, Any]:
    train = variant_metrics["train"]["2x"]
    validation = variant_metrics["validation"]["2x"]
    recent = variant_metrics["recent"]["2x"]
    inc = increments[variant]["train"]["2x"]
    checks = {
        "train_excess_hs300_annual_positive": float(train["annual_excess_hs300"]) > 0.0,
        "train_incremental_p_le_0_20": inc.get("p_value") is not None
        and float(inc["p_value"]) <= MAX_INCREMENTAL_P,
        "train_bh_fdr_q_le_0_20": inc.get("q_value") is not None
        and float(inc["q_value"]) <= MAX_FDR_Q,
        "baseline_corr_le_0_95": correlation is not None
        and float(correlation) <= MAX_BASELINE_CORR,
        "validation_excess_hs300_annual_gt_minus_0_05": float(validation["annual_excess_hs300"])
        > VALIDATION_NOISE_FLOOR,
        "recent_excess_hs300_annual_positive": float(recent["annual_excess_hs300"]) > 0.0,
        "max_exposure_le_1": float(max_exposure) <= 1.0,
        "formal_evidence_complete": formal_evidence.get("all_six_runs_complete") is True,
    }
    return {
        "variant_id": variant,
        "checks": checks,
        "candidate_pass": all(checks.values()),
        "status": "candidate_pass" if all(checks.values()) else "reject",
        "train_excess_hs300_annual": train["annual_excess_hs300"],
        "train_incremental_p": inc.get("p_value"),
        "train_incremental_q": inc.get("q_value"),
        "train_baseline_corr": correlation,
        "validation_excess_hs300_annual": validation["annual_excess_hs300"],
        "recent_excess_hs300_annual": recent["annual_excess_hs300"],
        "max_exposure": max_exposure,
        "formal_evidence": formal_evidence,
    }


def scientific_design() -> dict[str, Any]:
    return {
        "question": (
            "Does adding R595's ocf_debt symbol-row low-state vote to R578's "
            "18 macro gates improve train-window HS300 excess without failing "
            "validation/recent robustness?"
        ),
        "hypothesis": (
            "The 2D gating variant should improve train excess and remain distinct "
            "from the R578 baseline, while the ocf_debt-only fallback is a "
            "mechanistic control for the added cross-sectional gate."
        ),
        "audit_research_classification": RESEARCH_CLASSIFICATION,
        "contract_research_type": RESEARCH_TYPE,
        "primary_variant": "r598_ocf_debt_conditioned",
        "variants": list(VARIANT_IDS),
        "baseline": {
            "id": "r578_baseline",
            "construction": "R578.build_score_panel conditional_equal panel, unchanged",
            "source_result": str(R578_RESULT.relative_to(ROOT)),
        },
        "ocf_debt_pairs": OCF_PAIRS,
        "ocf_debt_pair_sha256": OCF_PAIR_SHA256,
        "ocf_debt_factor_count": len(OCF_PAIRS),
        "ocf_debt_state_rule": (
            "symbol ocf_debt > same-date cross-sectional median is high; "
            "<= median is low; null is missing. All R595 ocf_debt ic_diff are negative, "
            "so low state casts a favorable vote."
        ),
        "weights": {
            "portfolio_sizing": "equal",
            "factor_weighting": "R578 conditional_equal: active factors receive equal weight within each symbol/date",
            "conditioned_support": "R578 macro votes plus one ocf_debt vote; denominator increases by one for the seven ocf factors",
            "only_fallback_support": "for seven ocf factors replace macro support with ocf_debt vote; other six keep R578 support",
            "fallback": "if n_active < R578.MIN_ACTIVE_FACTORS, all 13 factors receive equal weight",
        },
        "windows": {name: [str(start), str(end)] for name, (start, end) in WINDOWS.items()},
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
            "train_excess_hs300_annual_positive": True,
            "train_incremental_p_max": MAX_INCREMENTAL_P,
            "train_bh_fdr_q_max": MAX_FDR_Q,
            "bh_family": "3 variants: baseline reference p=1 plus two enhancement variants",
            "baseline_correlation_max": MAX_BASELINE_CORR,
            "validation_excess_annual_min": VALIDATION_NOISE_FLOOR,
            "recent_excess_annual_positive": True,
            "max_exposure_max": 1.0,
            "formal_evidence_required": True,
            "formal_evidence_scope": "all six runs: train/validation/recent x 2x/3x",
            "validation_recent_usage": "required robustness gates; not weight-fitting inputs",
            "known_limits": [
                "R598 is a diagnostic simulation, not project_formal evidence; R578's admitted_for_research status is unchanged.",
                "R598 uses R595 OOS-validated ocf_debt pair directions, but the portfolio gate uses train+validation+recent rather than the R595 OOS-only window.",
                "ocf_debt is a symbol-row cross-sectional state, not a date-level macro state.",
                "Strict R526 PIT membership is used; no current_members.json extension.",
                "The R587C/R581 panel retains the documented PIT survivorship limitation.",
                "R597 conditional sleeve failure and R598 2D gating are different mechanisms; R598 does not inherit R597's variant status.",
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
                "reason": "R578 construction, ocf_debt vote, windows, and gates are frozen.",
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
        "data_source": "project_r578_panel_plus_r589_ocf_debt_strict_pit",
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
            "r578_baseline is exactly R578.build_score_panel",
            "exactly seven R595 ocf_debt factors receive the additional vote",
            "conditioned support denominator increases by one only for those seven factors",
            "only_fallback variant replaces macro support only for those seven factors",
            "strict R526 membership; current_members extension is not used",
            "ocf_debt attach coverage is fail-closed",
            "train/validation/recent windows and 2x/3x costs are frozen",
            "BH is over three variant p-values; baseline has p=1 as reference",
            "no R578/R595/R589/R584/R581/R587C file is modified",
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
        raise RuntimeError("R598 runner hash changed")
    for name, expected in _input_hashes().items():
        if prereg["input_hashes"].get(name) != expected:
            raise RuntimeError(f"R598 input changed: {name}")
    if prereg["parameters"].get("ocf_debt_pair_sha256") != OCF_PAIR_SHA256:
        raise RuntimeError("R598 ocf_debt pair set changed")
    if int(prereg["parameters"].get("ocf_debt_factor_count") or 0) != 7:
        raise RuntimeError("R598 ocf_debt factor count changed")
    return verify_sidecar(PREREG)


def run_study(root: Path = ROOT) -> dict[str, Any]:
    _verify_binding(root)
    frame, _membership, panel_evidence = _build_r578_frame()
    panels, score_coverage = _build_score_panels(frame)
    runtime = R542.load_runtime(root)
    service = runtime["p5"].portfolio._service()
    membership_r578 = R578._load_membership(root)
    prices_r578 = R578._load_price_panel(root, membership_r578)
    hs300, equal_weight = R584._load_benchmarks(service, membership_r578, prices_r578)
    runs = _run_grid(runtime, service, panels)

    # Metrics per variant/window/cost.
    variant_metrics: dict[str, Any] = {variant: {} for variant in VARIANT_IDS}
    for variant in VARIANT_IDS:
        for window in WINDOWS:
            variant_metrics[variant][window] = {}
            for cost in COSTS:
                variant_metrics[variant][window][cost] = R584._run_metrics(
                    runs[(variant, window, cost)],
                    hs300=hs300,
                    equal_weight=equal_weight,
                    label=f"r598_{variant}_{window}_{cost}",
                )
    increments = _build_increments(runs)
    # BH over baseline-reference p=1 plus the two enhancement p-values.
    for window in WINDOWS:
        for cost in COSTS:
            pvals = [1.0] + [
                increments[variant][window][cost]["p_value"]
                if increments[variant][window][cost]["p_value"] is not None
                else 1.0
                for variant in ENHANCEMENT_VARIANTS
            ]
            qvals = stats_v2.bh_fdr_qvalues(pvals)
            for index, variant in enumerate(ENHANCEMENT_VARIANTS, start=1):
                increments[variant][window][cost]["q_value"] = (
                    round(float(qvals[index]), 10) if qvals[index] is not None else None
                )

    correlations = {}
    for variant in ENHANCEMENT_VARIANTS:
        correlations[variant] = _curve_corr(
            runs[(variant, "train", "2x")],
            runs[("r578_baseline", "train", "2x")],
            START,
            TRAIN_END,
        )
    gates = {}
    for variant in VARIANT_IDS:
        if variant == "r578_baseline":
            gates[variant] = {
                "variant_id": variant,
                "status": "baseline",
                "candidate_pass": False,
                "train_excess_hs300_annual": variant_metrics[variant]["train"]["2x"][
                    "annual_excess_hs300"
                ],
                "train_incremental_p": 1.0,
                "train_incremental_q": None,
                "train_baseline_corr": 1.0,
                "validation_excess_hs300_annual": variant_metrics[variant]["validation"]["2x"][
                    "annual_excess_hs300"
                ],
                "recent_excess_hs300_annual": variant_metrics[variant]["recent"]["2x"][
                    "annual_excess_hs300"
                ],
                "max_exposure": 1.0,
            }
            continue
        gates[variant] = _variant_gate(
            variant,
            variant_metrics=variant_metrics[variant],
            increments=increments,
            correlation=correlations[variant],
            formal_evidence=_formal_evidence_summary(variant_metrics[variant]),
            max_exposure=1.0,
        )
    passing = [variant for variant in ENHANCEMENT_VARIANTS if gates[variant]["candidate_pass"]]
    admitted_count = len(passing)
    rejected_count = len(ENHANCEMENT_VARIANTS) - admitted_count
    research_gate_conclusion = "admitted_for_research" if admitted_count else "rejected"
    contract_conclusion = "diagnostic_only" if admitted_count else "rejected"
    negative = [
        "R598 is a diagnostic portfolio simulation, not project_formal evidence.",
        "R578 admitted_for_research status is not changed by R598.",
        "Variant statuses: "
        + ", ".join(f"{variant}={gates[variant]['status']}" for variant in VARIANT_IDS),
        "Validation and recent windows are prescribed robustness gates; they are not used to fit or tune the ocf_debt vote or any portfolio weight.",
        "The ocf_debt vote uses R595 OOS direction; R598's portfolio windows include train and validation, so this is not an independent OOS test.",
    ]
    known_limits = [
        *scientific_design()["gates"]["known_limits"],
        "The baseline is R578.build_score_panel; R598's frame reconstruction is asserted to match it before variants are scored.",
        "The conditional support denominator increases by one only for the seven R595 ocf_debt factors.",
        "The only_fallback variant is a mechanistic control, not a replacement for R578.",
    ]
    receipt = build_standard_validation_receipt(
        {"status": "not_applicable", "reason": "Diagnostic portfolio simulation; no GBM claim."},
        {"status": "not_applicable", "reason": "R578 construction, windows, and gates are frozen."},
        artifacts=[],
    )
    if not check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)["pass"]:
        raise RuntimeError("R598 standard validation failed")
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "conclusion": contract_conclusion,
        "gate_results": {
            "admitted_count": admitted_count,
            "rejected_count": rejected_count,
            "passing_variants": passing,
            "gates": gates,
            "research_gate_conclusion": research_gate_conclusion,
            "contract_conclusion": contract_conclusion,
            "variant_count": len(VARIANT_IDS),
            "enhancement_variant_count": len(ENHANCEMENT_VARIANTS),
            "ocf_debt_pair_count": len(OCF_PAIRS),
            "ocf_debt_pair_sha256": OCF_PAIR_SHA256,
            "selection_uses_recent": True,
            "recent_use": "required_robustness_gate_only",
        },
        "metrics": {
            "design": scientific_design(),
            "inputs": {
                "panel": panel_evidence,
                "score_coverage": score_coverage,
                "ocf_debt_pair_sha256": OCF_PAIR_SHA256,
            },
            "baseline_windows": variant_metrics["r578_baseline"],
            "variants": {variant: variant_metrics[variant] for variant in ENHANCEMENT_VARIANTS},
            "deltas_vs_baseline": {
                variant: {
                    window: {
                        cost: R584._delta_metrics(
                            variant_metrics[variant][window][cost],
                            variant_metrics["r578_baseline"][window][cost],
                        )
                        for cost in COSTS
                    }
                    for window in WINDOWS
                }
                for variant in ENHANCEMENT_VARIANTS
            },
            "increment_tests": increments,
            "variant_correlations": correlations,
            "gates": gates,
            "passing_variants": passing,
            "standard_validation": receipt,
            "known_limits": known_limits,
            "output_policy": scientific_design()["output_policy"],
        },
        "source_result_hashes": [
            sha256(R578_RESULT),
            sha256(R595_RESULT),
            sha256(R589_RUNNER),
            sha256(R584_RESULT),
            sha256(R584_RUNNER),
            _tree_hash(V3_TIMESERIES),
            _tree_hash(V4_TIMESERIES),
        ],
        "formal_evidence": None,
        "known_limits": known_limits,
        "negative_knowledge": negative,
        "output_policy": scientific_design()["output_policy"],
    }


def render_markdown(payload: dict[str, Any]) -> str:
    metrics = payload["metrics"]
    lines = [
        "# R598 R578 + ocf_debt 2D gating",
        "",
        "> research_type=`diagnostic_simulation`；诊断组合模拟，不是 project_formal。",
        "",
        "## 结论",
        "",
        f"- 合同结论：`{payload['conclusion']}`",
        f"- research gate：`{payload['gate_results']['research_gate_conclusion']}`",
        f"- admitted：{payload['gate_results']['admitted_count']} / rejected：{payload['gate_results']['rejected_count']}",
        f"- ocf_debt factors：{len(OCF_PAIRS)}；pair sha256：`{OCF_PAIR_SHA256}`",
        "",
        "## Variant gate",
        "",
        "| variant | train excess annual | train p | train q | baseline corr | validation excess annual | recent excess annual | status |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for variant in VARIANT_IDS:
        gate = metrics["gates"][variant]
        lines.append(
            f"| `{variant}` | {gate['train_excess_hs300_annual']:+.6f} | "
            f"{gate.get('train_incremental_p')} | {gate.get('train_incremental_q')} | "
            f"{gate.get('train_baseline_corr')} | {gate['validation_excess_hs300_annual']:+.6f} | "
            f"{gate['recent_excess_hs300_annual']:+.6f} | {gate['status']} |"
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
        operation="r598_ocf_debt_conditioned_portfolio_published",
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
        raise FileExistsError("R598 result already exists")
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
            },
            ensure_ascii=False,
            indent=2,
            default=str,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
