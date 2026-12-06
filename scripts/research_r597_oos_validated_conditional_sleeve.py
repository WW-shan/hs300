#!/usr/bin/env python3
"""R597: financial PIT conditioner conditional sleeve diagnostic portfolio.

R595 found 8 OOS-validated direction-agnostic financial-conditioner / R576-factor IC pairs.
This runner turns the pair-level IC differences into symbol-level conditioned
weights inside a 20% sleeve on top of stable7.  It is a diagnostic custom
portfolio simulation, not project-formal evidence.

The conditional sleeve is deliberately fixed before any portfolio run:

    score_pct = 100 * (0.80 * stable7_pct + 0.20 * conditioned_sleeve_pct)

For a conditioner/factor pair with R595 ``ic_diff = ic_high - ic_low``:

    if ic_diff > 0:
        weight_high = max(0, 0.10 + 2.0 * abs(ic_diff))
        weight_low  = max(0, 0.10 - 2.0 * abs(ic_diff))
    else:
        weight_high = max(0, 0.10 - 2.0 * abs(ic_diff))
        weight_low  = max(0, 0.10 + 2.0 * abs(ic_diff))

Pair importance is equal within one conditioner.  For each symbol/date the
available pair weights are renormalised, so the sleeve uses a 0.20 total
weight and never imputes a missing financial factor or factor percentile.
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

# Contract declarations must remain literal top-level assignments for the
# repository audit tools.
RESEARCH_ID = "R597"
RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_CLASSIFICATION = "diagnostic_custom_simulation"
RESEARCH_PREREGISTRATION = "data/factor_research/research/r597_oos_validated_conditional_sleeve_preregistration.json"
RUNNER = "scripts/research_r597_oos_validated_conditional_sleeve.py"

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r597_oos_validated_conditional_sleeve_result.json"
MARKDOWN = RESEARCH / "r597_oos_validated_conditional_sleeve_result.md"

R595_RESULT = RESEARCH / "r595_financial_conditioner_oos_retest_result.json"
R595_PREREG = RESEARCH / "r595_financial_conditioner_oos_retest_preregistration.json"
R595_RUNNER = ROOT / "scripts" / "research_r595_financial_conditioner_oos_retest.py"
R584_RESULT = RESEARCH / "r584_financial_turnover_portfolio_result.json"
R584_RUNNER = ROOT / "scripts" / "research_r584_financial_turnover_portfolio.py"
R581_RUNNER = ROOT / "scripts" / "research_r581_untested_factor_screen.py"
R578_RUNNER = ROOT / "scripts" / "research_r578_macro_gated_portfolio.py"
R587C_RUNNER = ROOT / "scripts" / "research_r587c_market_conditioner_ic_prescreen.py"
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
BASE_WEIGHT = 0.80
INCREMENTAL_WEIGHT = 0.20
CONDITIONAL_WEIGHT_BASE = 0.10
IC_DIFF_SCALE = 2.0
SEED = 597001
NW_LAG = 20
MAX_INCREMENTAL_P = 0.20
MAX_FDR_Q = 0.20
MAX_STABLE7_CORRELATION = 0.85
MINIMUM_CROSS_SECTION = 30


def _load_module(name: str) -> Any:
    path = ROOT / "scripts" / f"{name}.py"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


R589 = _load_module("research_r589_financial_conditioner_ic_prescreen")
R584 = _load_module("research_r584_financial_turnover_portfolio")
R581 = _load_module("research_r581_untested_factor_screen")
R578 = _load_module("research_r578_macro_gated_portfolio")
R587C = _load_module("research_r587c_market_conditioner_ic_prescreen")

CONDITIONER_IDS = ("ocf_debt", "roe_latest")
FACTOR_IDS = tuple(R589.FACTOR_IDS)
PAIR_COUNT_EXPECTED = 8


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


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
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
    path.with_name(path.name + ".sha256").write_text(
        f"{hashlib.sha256(raw).hexdigest()}  {path.name}\n", encoding="ascii"
    )


def _input_paths() -> dict[str, Path]:
    return {
        "r595_result": R595_RESULT,
        "r595_preregistration": R595_PREREG,
        "r595_runner": R595_RUNNER,
        "r589_panel_runner": ROOT / "scripts" / "research_r589_financial_conditioner_ic_prescreen.py",
        "r584_result": R584_RESULT,
        "r584_runner": R584_RUNNER,
        "r581_runner": R581_RUNNER,
        "r578_runner": R578_RUNNER,
        "r587c_runner": R587C_RUNNER,
        "financial_metrics": FINANCIAL_METRICS,
        "financial_income": FINANCIAL_INCOME,
        "financial_balance": FINANCIAL_BALANCE,
        "financial_cash": FINANCIAL_CASH,
    }


def _input_hashes() -> dict[str, str]:
    hashes = {name: sha256(path) for name, path in _input_paths().items()}
    hashes["v4_dataset"] = R587C._tree_hash(R587C.V4_TIMESERIES)
    return hashes


def _conditional_weights(ic_diff: float) -> tuple[float, float]:
    magnitude = abs(float(ic_diff))
    if ic_diff > 0:
        high = CONDITIONAL_WEIGHT_BASE + IC_DIFF_SCALE * magnitude
        low = CONDITIONAL_WEIGHT_BASE - IC_DIFF_SCALE * magnitude
    elif ic_diff < 0:
        high = CONDITIONAL_WEIGHT_BASE - IC_DIFF_SCALE * magnitude
        low = CONDITIONAL_WEIGHT_BASE + IC_DIFF_SCALE * magnitude
    else:
        high = low = CONDITIONAL_WEIGHT_BASE
    return max(0.0, high), max(0.0, low)


def _load_r595_finalists() -> list[dict[str, Any]]:
    verify_sidecar(R595_RESULT)
    payload = json.loads(R595_RESULT.read_text(encoding="utf-8"))
    finalists = (payload.get("metrics") or {}).get("finalists") or []
    if len(finalists) != PAIR_COUNT_EXPECTED:
        raise RuntimeError(
            f"R595 finalist count changed: {len(finalists)} != {PAIR_COUNT_EXPECTED}"
        )
    rows: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for source in finalists:
        conditioner = str(source["conditioner_id"])
        factor = str(source["factor_id"])
        if conditioner not in CONDITIONER_IDS:
            raise RuntimeError(f"R595 unknown conditioner: {conditioner}")
        if factor not in FACTOR_IDS:
            raise RuntimeError(f"R595 unknown factor: {factor}")
        key = (conditioner, factor)
        if key in seen:
            raise RuntimeError(f"R595 duplicate finalist pair: {key}")
        seen.add(key)
        ic_diff = float(source["ic_diff"])
        perm_p = float(source.get("perm_p", source.get("block_perm_p")))
        weight_high, weight_low = _conditional_weights(ic_diff)
        rows.append(
            {
                "conditioner_id": conditioner,
                "factor_id": factor,
                "ic_diff": ic_diff,
                "perm_p": perm_p,
                "pair_q": float(source["pair_q"]) if source.get("pair_q") is not None else None,
                "conditioner_q": (
                    float(source["conditioner_q"])
                    if source.get("conditioner_q") is not None
                    else None
                ),
                "direction": "conditioner_high_better" if ic_diff > 0 else "conditioner_low_better",
                "weight_high": round(weight_high, 10),
                "weight_low": round(weight_low, 10),
                "importance": 1.0,
            }
        )
    by_conditioner = {c: [row for row in rows if row["conditioner_id"] == c] for c in CONDITIONER_IDS}
    if any(not by_conditioner[c] for c in CONDITIONER_IDS):
        raise RuntimeError("R597 conditioner has no R595 finalist pairs")
    return rows


def _pair_plan(rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    return {c: [row for row in rows if row["conditioner_id"] == c] for c in CONDITIONER_IDS}


def scientific_design() -> dict[str, Any]:
    finalists = _load_r595_finalists()
    plan = _pair_plan(finalists)
    return {
        "question": (
            "Can the 8 direction-agnostic R595 OOS-validated financial-conditioner IC pairs "
            "be converted into a 20% conditional sleeve that improves stable7 "
            "train-window annual excess under the R584/R578 execution protocol?"
        ),
        "hypothesis": (
            "At least one financial conditioner variant produces a positive "
            "train-window annual-excess delta, incremental p <= 0.20 and BH q "
            "<= 0.20 over the two-variant family while remaining reasonably "
            "distinct from stable7."
        ),
        "audit_research_classification": RESEARCH_CLASSIFICATION,
        "contract_research_type": RESEARCH_TYPE,
        "classification_note": (
            "The executable ResearchResultEnvelope enum uses diagnostic_simulation; "
            "the legacy conformance label for this non-formal portfolio path is "
            "diagnostic_custom_simulation."
        ),
        "source_research_id": "R595",
        "source_result": str(R595_RESULT.relative_to(ROOT)),
        "conditioner_ids": list(CONDITIONER_IDS),
        "factor_ids": list(FACTOR_IDS),
        "pair_count": len(finalists),
        "conditioner_count": len(CONDITIONER_IDS),
        "pairs": finalists,
        "pairs_by_conditioner": {c: len(plan[c]) for c in CONDITIONER_IDS},
        "weights": {
            "stable7": BASE_WEIGHT,
            "conditioned_sleeve_total": INCREMENTAL_WEIGHT,
            "conditional_weight_base": CONDITIONAL_WEIGHT_BASE,
            "ic_diff_scale": IC_DIFF_SCALE,
            "pair_importance": "equal within one conditioner",
            "normalization": "per symbol/date renormalise available pair weights to sum to 1; missing factor percentile or conditioner state is omitted",
            "missing_policy": "if no conditioner pair is available, fall back to stable7 only; never impute a financial/factor value",
            "formula": "score_pct = 100*(0.80*stable7_pct + 0.20*sum_i(w_i*factor_i_pct)/sum_i(w_i))",
        },
        "state_rule": (
            "Use R589/R595 symbol-level same-date cross-sectional median state: "
            "conditioner value > date median is high; otherwise low."
        ),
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
            "train_delta_annual_excess_positive": True,
            "train_incremental_p_max": MAX_INCREMENTAL_P,
            "train_bh_fdr_q_max": MAX_FDR_Q,
            "stable7_correlation_max": MAX_STABLE7_CORRELATION,
            "bh_family": "2 conditioner variants, train-window 2x incremental p-values",
            "primary_window": "train",
            "recent_is_diagnostic_only": True,
            "stress_3x_is_diagnostic": True,
            "known_limits": [
                "R597 is a diagnostic custom simulation, not project-formal evidence.",
                "R595's 8 OOS-validated finalists are a frozen source; R597 does not modify R589 bytes.",
                "R584 and R586 already reject standalone financial turnover sleeves; R597 tests only conditional weighting of the R576 factor panel.",
                "The r526/R581 panel retains the documented survivorship limitation (median effective cross-section ~248/300).",
                "Train/validation/recent are separate portfolio restarts; validation/recent are reporting-only and not used for selection.",
                "Conditional weights use R595 direction-agnostic |ic_diff|; no post-run direction flipping or pair re-selection is allowed.",
                "No 5x warning run, GBM suite, parameter search, active version, order, paper target, or production enablement is produced.",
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
                "reason": "Conditional weights and pair set are frozen before execution.",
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
        "data_source": f"project_data_{R587C.V4_ID}_with_r595_oos_finalists_and_repaired_r581_panel",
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
            "R595 result is bound by sidecar/hash and exactly 8 finalist pairs are loaded",
            "R595 result bytes are not modified",
            "R577A 73 pairs and R578 are not modified",
            "conditional weights are derived only from R595 direction-agnostic ic_diff",
            "pair importance is equal within each conditioner and renormalised per symbol/date",
            "exactly two conditioner variants are evaluated as one BH-FDR family",
            "train-window delta/p/q is the selection gate; validation/recent are reporting-only",
            "no portfolio return is treated as project-formal evidence",
            "no active version, order, paper target, or production output is produced",
        ],
        "output_policy": design["output_policy"],
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    ResearchPreregistration.model_validate(payload)
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    _write_immutable(PREREG, raw)
    return PREREG


def _verify_binding(root: Path = ROOT) -> str:
    prereg_hash = verify_sidecar(PREREG)
    prereg = json.loads(PREREG.read_text(encoding="utf-8"))
    if prereg["runner_sha256"] != sha256(Path(__file__).resolve()):
        raise RuntimeError("R597 runner hash changed")
    for name, expected in _input_hashes().items():
        if prereg["input_hashes"].get(name) != expected:
            raise RuntimeError(f"R597 input changed: {name}")
    if set(prereg["parameters"]["conditioner_ids"]) != set(CONDITIONER_IDS):
        raise RuntimeError("R597 conditioner set changed")
    if set(prereg["parameters"]["factor_ids"]) != set(FACTOR_IDS):
        raise RuntimeError("R597 factor set changed")
    if int(prereg["parameters"]["pair_count"]) != PAIR_COUNT_EXPECTED:
        raise RuntimeError("R597 pair count changed")
    return prereg_hash


def _build_score_panels(
    panel_with_states: pl.DataFrame,
    base: pl.DataFrame,
    pair_plan: dict[str, list[dict[str, Any]]],
) -> tuple[dict[str, pl.DataFrame], dict[str, Any]]:
    state_columns = [f"_high_{conditioner}" for conditioner in CONDITIONER_IDS]
    work = base.select("symbol", "date", "_base_pct").join(
        panel_with_states.select("symbol", "date", *state_columns),
        on=["symbol", "date"],
        how="inner",
    )
    if work.height == 0:
        raise RuntimeError("R597 score panel has no stable7 rows")
    if work.group_by(["symbol", "date"]).len().filter(pl.col("len") > 1).height:
        raise RuntimeError("R597 score panel has duplicate symbol/date rows")

    for factor_id in FACTOR_IDS:
        sign = 1.0 if R587C.FACTOR_DIRECTIONS[factor_id] == "high" else -1.0
        raw = R581._raw_panel(panel_with_states, factor_id)
        directional = R581._direction_adjust(raw, sign)
        frame = directional.select(
            "symbol",
            "date",
            pl.col("_candidate_pct_directional").alias(f"_pct_{factor_id}"),
        )
        if frame.group_by(["symbol", "date"]).len().filter(pl.col("len") > 1).height:
            raise RuntimeError(f"R597 duplicate factor percentile rows: {factor_id}")
        work = work.join(frame, on=["symbol", "date"], how="left")

    work = work.with_columns((pl.col("_base_pct") * 100.0).alias("core_score"))
    panels: dict[str, pl.DataFrame] = {}
    baseline = work.select(
        "symbol",
        "date",
        pl.col("core_score").alias("score"),
        "core_score",
    ).sort(["date", "symbol"])
    panels["stable7"] = baseline

    coverage: dict[str, Any] = {
        "rows": int(work.height),
        "stable7_non_null": int(work["_base_pct"].is_not_null().sum()),
        "variants": {},
        "variant_correlations": {},
    }
    for conditioner in CONDITIONER_IDS:
        pairs = pair_plan[conditioner]
        numerator = pl.lit(0.0, dtype=pl.Float64)
        denominator = pl.lit(0.0, dtype=pl.Float64)
        for pair in pairs:
            factor_id = pair["factor_id"]
            state = pl.col(f"_high_{conditioner}")
            pct = pl.col(f"_pct_{factor_id}")
            raw_weight = (
                pl.when(state == 1)
                .then(pl.lit(float(pair["weight_high"])))
                .when(state == 0)
                .then(pl.lit(float(pair["weight_low"])))
                .otherwise(0.0)
            )
            valid = pct.is_not_null() & pct.is_finite()
            numerator = numerator + pl.when(valid).then(raw_weight * pct).otherwise(0.0)
            denominator = denominator + pl.when(valid).then(raw_weight).otherwise(0.0)

        sleeve_expr = pl.when(denominator > 0.0).then(numerator / denominator).otherwise(None)
        work_c = work.with_columns(sleeve_expr.alias(f"_sleeve_{conditioner}"))
        score_expr = (
            pl.when(
                pl.col("_base_pct").is_not_null()
                & pl.col(f"_sleeve_{conditioner}").is_not_null()
            )
            .then(
                (
                    BASE_WEIGHT * pl.col("_base_pct")
                    + INCREMENTAL_WEIGHT * pl.col(f"_sleeve_{conditioner}")
                )
                * 100.0
            )
            .when(pl.col("_base_pct").is_not_null())
            .then(pl.col("_base_pct") * 100.0)
            .otherwise(None)
        )
        work_c = work_c.with_columns(score_expr.alias("score"))
        panel = work_c.select("symbol", "date", "score", "core_score").sort(
            ["date", "symbol"]
        )
        if panel.group_by(["symbol", "date"]).len().filter(pl.col("len") > 1).height:
            raise RuntimeError(f"R597 duplicate score rows: {conditioner}")
        if panel["score"].drop_nulls().len() == 0:
            raise RuntimeError(f"R597 variant score is empty: {conditioner}")

        corr_frame = work_c.select(
            "symbol",
            "date",
            pl.col("_base_pct").alias("stable7"),
            pl.col(f"_sleeve_{conditioner}").alias("conditioned_sleeve"),
        ).filter(
            pl.col("stable7").is_not_null()
            & pl.col("conditioned_sleeve").is_not_null()
            & pl.col("stable7").is_finite()
            & pl.col("conditioned_sleeve").is_finite()
        )
        corr: float | None = None
        if corr_frame.height:
            _, correlations = R581.pairwise_cross_sectional_correlation(
                corr_frame,
                {"stable7": "stable7", "conditioned": "conditioned_sleeve"},
                minimum_symbols=MINIMUM_CROSS_SECTION,
            )
            value = correlations.get("stable7|conditioned") or correlations.get("conditioned|stable7") or {}
            if value.get("mean_abs") is not None:
                corr = round(abs(float(value["mean_abs"])), 6)
        coverage["variant_correlations"][conditioner] = corr
        coverage["variants"][conditioner] = {
            "rows": int(panel.height),
            "score_non_null": int(panel["score"].is_not_null().sum()),
            "score_coverage": round(
                float(panel["score"].is_not_null().sum()) / float(panel.height), 8
            )
            if panel.height
            else 0.0,
            "sleeve_non_null": int(work_c[f"_sleeve_{conditioner}"].is_not_null().sum()),
            "pair_count": len(pairs),
            "correlation_to_stable7": corr,
        }
        panels[conditioner] = panel
    return panels, coverage


def _load_benchmarks(service: Any, membership: pl.DataFrame, prices: pl.DataFrame):
    return R584._load_benchmarks(service, membership, prices)


def _build_increment_tests(
    runs: dict[tuple[str, str, str], dict[str, Any]],
) -> dict[str, Any]:
    increments: dict[str, dict[str, Any]] = {c: {} for c in CONDITIONER_IDS}
    for cost in COSTS:
        for window in WINDOWS:
            for conditioner in CONDITIONER_IDS:
                values = R584._paired_daily_delta(
                    runs[(conditioner, window, cost)],
                    runs[("stable7", window, cost)],
                )
                increments[conditioner].setdefault(window, {})[cost] = R584._increment_stats(
                    values
                )
        for window in WINDOWS:
            pvalues = [
                increments[conditioner].get(window, {}).get(cost, {}).get("p_value")
                for conditioner in CONDITIONER_IDS
            ]
            qvalues = stats_v2.bh_fdr_qvalues(pvalues)
            for conditioner, qvalue in zip(CONDITIONER_IDS, qvalues, strict=True):
                increments[conditioner].setdefault(window, {}).setdefault(cost, {})[
                    "q_value"
                ] = round(float(qvalue), 10) if qvalue is not None else None

    stitched: dict[str, dict[str, Any]] = {c: {} for c in CONDITIONER_IDS}
    for cost in COSTS:
        for conditioner in CONDITIONER_IDS:
            values: list[float] = []
            for window in WINDOWS:
                values.extend(
                    R584._paired_daily_delta(
                        runs[(conditioner, window, cost)],
                        runs[("stable7", window, cost)],
                    )
                )
            stitched[conditioner][cost] = R584._increment_stats(values)
        pvalues = [stitched[c][cost].get("p_value") for c in CONDITIONER_IDS]
        qvalues = stats_v2.bh_fdr_qvalues(pvalues)
        for conditioner, qvalue in zip(CONDITIONER_IDS, qvalues, strict=True):
            stitched[conditioner][cost]["q_value"] = (
                round(float(qvalue), 10) if qvalue is not None else None
            )
    return {"windows": increments, "stitched_full": stitched}


def _variant_gate(
    conditioner: str,
    *,
    increments: dict[str, Any],
    deltas: dict[str, Any],
    correlation: float | None,
) -> dict[str, Any]:
    train_2x = increments["windows"][conditioner]["train"]["2x"]
    train_delta_2x = deltas["train"]["2x"]["annual_excess_equal_weight"]
    train_delta_3x = deltas["train"]["3x"]["annual_excess_equal_weight"]
    checks = {
        "train_delta_annual_excess_positive": float(train_delta_2x) > 0.0,
        "train_incremental_p_le_0_20": (
            train_2x.get("p_value") is not None
            and float(train_2x["p_value"]) <= MAX_INCREMENTAL_P
        ),
        "train_bh_fdr_q_le_0_20": (
            train_2x.get("q_value") is not None
            and float(train_2x["q_value"]) <= MAX_FDR_Q
        ),
        "stable7_corr_le_0_85": (
            correlation is not None and float(correlation) <= MAX_STABLE7_CORRELATION
        ),
    }
    return {
        "conditioner_id": conditioner,
        "checks": checks,
        "candidate_pass": all(checks.values()),
        "status": "candidate_pass" if all(checks.values()) else "reject",
        "train_delta_annual_excess_2x": train_delta_2x,
        "train_delta_annual_excess_3x_stress": train_delta_3x,
        "train_p_value_2x": train_2x.get("p_value"),
        "train_q_value_2x": train_2x.get("q_value"),
        "correlation_to_stable7": correlation,
        "notes": "Gate uses train-window p/q and annual-excess delta; validation/recent are reporting-only.",
    }


def _standard_validation_receipt() -> dict[str, Any]:
    receipt = build_standard_validation_receipt(
        {
            "status": "not_applicable",
            "reason": "Diagnostic portfolio simulation; no GBM standard-validation claim.",
        },
        {
            "status": "not_applicable",
            "reason": "Conditional weights and pair set are frozen before execution.",
        },
        artifacts=[],
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"R597 standard validation failed: {checked['errors']}")
    return receipt


def _build_payload(
    *,
    membership: pl.DataFrame,
    prices: pl.DataFrame,
    panel: pl.DataFrame,
    base: pl.DataFrame,
    score_panels: dict[str, pl.DataFrame],
    score_coverage: dict[str, Any],
    panel_evidence: dict[str, Any],
    financial_pit_audit: dict[str, Any],
    pair_plan: dict[str, list[dict[str, Any]]],
    hs300: dict[str, float],
    equal_weight: dict[str, float],
    runs: dict[tuple[str, str, str], dict[str, Any]],
) -> dict[str, Any]:
    baseline_windows: dict[str, dict[str, dict[str, Any]]] = {}
    variant_windows: dict[str, dict[str, dict[str, dict[str, Any]]]] = {
        conditioner: {} for conditioner in CONDITIONER_IDS
    }
    for window in WINDOWS:
        baseline_windows[window] = {}
        for cost in COSTS:
            baseline_windows[window][cost] = R584._run_metrics(
                runs[("stable7", window, cost)],
                hs300=hs300,
                equal_weight=equal_weight,
                label=f"stable7_{window}_{cost}",
            )
        for conditioner in CONDITIONER_IDS:
            variant_windows[conditioner][window] = {}
            for cost in COSTS:
                variant_windows[conditioner][window][cost] = R584._run_metrics(
                    runs[(conditioner, window, cost)],
                    hs300=hs300,
                    equal_weight=equal_weight,
                    label=f"{conditioner}_{window}_{cost}",
                )

    deltas: dict[str, dict[str, dict[str, dict[str, Any]]]] = {
        conditioner: {} for conditioner in CONDITIONER_IDS
    }
    for conditioner in CONDITIONER_IDS:
        for window in WINDOWS:
            deltas[conditioner][window] = {}
            for cost in COSTS:
                deltas[conditioner][window][cost] = R584._delta_metrics(
                    variant_windows[conditioner][window][cost],
                    baseline_windows[window][cost],
                )

    increment_tests = _build_increment_tests(runs)
    variant_correlations = score_coverage["variant_correlations"]
    gates = {
        conditioner: _variant_gate(
            conditioner,
            increments=increment_tests,
            deltas=deltas[conditioner],
            correlation=variant_correlations.get(conditioner),
        )
        for conditioner in CONDITIONER_IDS
    }
    passing_variants = [
        conditioner for conditioner in CONDITIONER_IDS if gates[conditioner]["candidate_pass"]
    ]
    admitted_count = len(passing_variants)
    rejected_count = len(CONDITIONER_IDS) - admitted_count
    research_gate_conclusion = "admitted_for_research" if admitted_count else "rejected"
    contract_conclusion = "diagnostic_only" if admitted_count else "rejected"
    negative_knowledge = [
        "R597 is a diagnostic simulation, not a project_formal backtest; no active version or execution output is approved.",
        "R584/R586 already rejected standalone financial sleeves; R597 tests only conditional weighting of the existing R576 factor panel.",
        "Variant statuses: "
        + ", ".join(f"{c}={gates[c]['status']}" for c in CONDITIONER_IDS),
        "Validation and recent windows are reporting-only and never select a variant.",
        "No 5x warning run, GBM suite, parameter search, or continuous full-period holdback is claimed.",
    ]
    known_limits = [
        *scientific_design()["gates"]["known_limits"],
        "The conditional sleeve is not a new factor: it uses the 8 frozen R595 OOS pair IC differences only.",
        "The conditioner state is a same-date cross-sectional median split and is not a time-series macro regime.",
        "The variant score renormalises available pair weights; missing financial/factor values fall back to stable7 rather than being imputed.",
    ]
    receipt = _standard_validation_receipt()

    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "conclusion": contract_conclusion,
        "design": scientific_design(),
        "inputs": {
            "v4_dataset": str(R587C.V4_ROOT.relative_to(ROOT)),
            "v4_dataset_sha256": R587C._tree_hash(R587C.V4_TIMESERIES),
            "membership": str(R589.R581_RUNNER.relative_to(ROOT)) if False else "R581._load_membership",
            "financial_pit_audit": financial_pit_audit,
            "panel_evidence": panel_evidence,
        },
        "evaluation": {
            "panel_rows": int(panel.height),
            "panel_dates": int(panel["date"].n_unique()),
            "max_daily_cross_section": int(panel.group_by("date").len()["len"].max()),
            "membership_rows": int(membership.height),
            "base_rows": int(base.height),
            "score_coverage": score_coverage,
        },
        "baseline": {
            "id": "stable7",
            "members": [row["family_id"] for row in R584.R547.STABLE7],
            "loader": "R581._build_base -> R547._stable_core",
        },
        "pairs": pair_plan,
        "baseline_windows": baseline_windows,
        "variants": variant_windows,
        "deltas_vs_stable7": deltas,
        "increment_tests": increment_tests,
        "variant_correlations": variant_correlations,
        "gates": gates,
        "passing_variants": passing_variants,
        "admitted_count": admitted_count,
        "rejected_count": rejected_count,
        "research_gate_conclusion": research_gate_conclusion,
        "contract_conclusion": contract_conclusion,
        "standard_validation": receipt,
        "known_limits": known_limits,
        "negative_knowledge": negative_knowledge,
        "output_policy": scientific_design()["output_policy"],
        "source_result_hashes": {
            "r595": sha256(R595_RESULT),
            "r584": sha256(R584_RESULT),
            "r581_runner": sha256(R581_RUNNER),
            "r578_runner": sha256(R578_RUNNER),
            "v4_dataset": R587C._tree_hash(R587C.V4_TIMESERIES),
        },
    }


def _build_markdown(payload: dict[str, Any]) -> str:
    lines = [
        "# R597 R595 OOS 验证 pair 条件化 sleeve",
        "",
        "> research_type=`diagnostic_simulation`；仅诊断组合模拟，不是 project_formal 或交易建议。",
        "",
        "## 结论",
        "",
        f"- 合同结论：`{payload['conclusion']}`",
        f"- 研究 gate 语义：`{payload['research_gate_conclusion']}`",
        f"- admitted：{payload['admitted_count']} / rejected：{payload['rejected_count']}（2 个 conditioner variants）",
        "",
        "## 2 个 conditioner variant",
        "",
        "| conditioner | train delta annual excess 2x | train p 2x | train q 2x | corr to stable7 | status |",
        "| --- | ---: | ---: | ---: | ---: | --- |",
    ]
    for conditioner in CONDITIONER_IDS:
        gate = payload["gates"][conditioner]
        lines.append(
            f"| `{conditioner}` | {gate['train_delta_annual_excess_2x']:.6f} | "
            f"{gate['train_p_value_2x']} | {gate['train_q_value_2x']} | "
            f"{gate['correlation_to_stable7']} | {gate['status']} |"
        )
    lines += [
        "",
        "## 条件化权重",
        "",
        "- 8 个 R595 OOS pairs；2 个 conditioner；每 conditioner 的 pair 列表见 prereg `parameters.pairs`。",
        f"- stable7 = {BASE_WEIGHT:.2f}；conditioned sleeve = {INCREMENTAL_WEIGHT:.2f}。",
        f"- 单 pair 基础权重 = {CONDITIONAL_WEIGHT_BASE:.2f}；|ic_diff| 缩放 = {IC_DIFF_SCALE:.1f}；反向 clip 到 0。",
        "- pair importance 在单一 conditioner 内等权；每个 symbol/date 对可用 pair 权重重归一化；缺失值不插补，回退 stable7。",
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
            "gate_results": {
                "admitted_count": payload["admitted_count"],
                "rejected_count": payload["rejected_count"],
                "passing_variants": payload["passing_variants"],
                "gates": payload["gates"],
                "research_gate_conclusion": payload["research_gate_conclusion"],
                "contract_conclusion": payload["contract_conclusion"],
                "pair_count": len(payload["design"]["pairs"]),
                "conditioner_count": len(CONDITIONER_IDS),
                "selection_uses_recent": False,
                "protocol": payload["design"],
            },
            "metrics": {
                "design": payload["design"],
                "inputs": payload["inputs"],
                "evaluation": payload["evaluation"],
                "baseline": payload["baseline"],
                "baseline_windows": payload["baseline_windows"],
                "variants": payload["variants"],
                "deltas_vs_stable7": payload["deltas_vs_stable7"],
                "increment_tests": payload["increment_tests"],
                "variant_correlations": payload["variant_correlations"],
                "gates": payload["gates"],
                "passing_variants": payload["passing_variants"],
                "standard_validation": payload["standard_validation"],
                "known_limits": payload["known_limits"],
                "negative_knowledge": payload["negative_knowledge"],
                "output_policy": payload["output_policy"],
            },
            "source_result_hashes": [
                payload["source_result_hashes"]["r595"],
                payload["source_result_hashes"]["r584"],
                payload["source_result_hashes"]["r581_runner"],
                payload["source_result_hashes"]["r578_runner"],
                payload["source_result_hashes"]["v4_dataset"],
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
        result=envelope,
        markdown=_build_markdown(payload),
        operation="r597_oos_validated_conditional_sleeve_published",
    ).__dict__


def run_study(root: Path = ROOT) -> dict[str, Any]:
    _verify_binding(root)
    finalists = _load_r595_finalists()
    pair_plan = _pair_plan(finalists)

    membership = R581._load_membership(root)
    prices, price_evidence = R581.build_price_panel(membership)
    panel, financial_panel_evidence, pit_audit = R589._build_financial_panel()
    panel_with_states = R589._add_conditioner_states(panel)
    base_full = R581._build_base(root, membership, prices)
    base = (
        base_full.filter((pl.col("date") >= START) & (pl.col("date") <= END))
        .join(panel_with_states.select("symbol", "date").unique(), on=["symbol", "date"], how="inner")
        .sort(["date", "symbol"])
    )
    if base.height == 0:
        raise RuntimeError("R597 stable7 base is empty")
    score_panels, score_coverage = _build_score_panels(
        panel_with_states, base, pair_plan
    )

    r542 = R584._load_module("research_r542_recent_failure_attribution")
    runtime = r542.load_runtime(root)
    service = runtime["p5"].portfolio._service()
    hs300, equal_weight = _load_benchmarks(service, membership, prices)
    runs = R584._run_portfolio_grid(runtime, service, score_panels)

    panel_evidence = {
        "price_panel": price_evidence,
        "financial_panel": financial_panel_evidence,
        "score_panel": score_coverage,
    }
    payload = _build_payload(
        membership=membership,
        prices=prices,
        panel=panel,
        base=base,
        score_panels=score_panels,
        score_coverage=score_coverage,
        panel_evidence=panel_evidence,
        financial_pit_audit=pit_audit,
        pair_plan=pair_plan,
        hs300=hs300,
        equal_weight=equal_weight,
        runs=runs,
    )
    return payload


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
        print(json.dumps(design, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R597 result already exists")
    payload = run_study(ROOT)
    published = publish_result(payload)
    print(
        json.dumps(
            {
                "research_id": RESEARCH_ID,
                "preregistration_sha256": verify_sidecar(PREREG),
                "result_sha256": published["result_sha256"],
                "ledger_record_id": published["ledger_record_id"],
                "admitted_count": payload["admitted_count"],
                "rejected_count": payload["rejected_count"],
                "conclusion": payload["conclusion"],
                "research_gate_conclusion": payload["research_gate_conclusion"],
                "variant_summary": {
                    conditioner: {
                        "train_delta_annual_excess_2x": payload["gates"][conditioner][
                            "train_delta_annual_excess_2x"
                        ],
                        "train_p_value_2x": payload["gates"][conditioner]["train_p_value_2x"],
                        "train_q_value_2x": payload["gates"][conditioner]["train_q_value_2x"],
                        "correlation_to_stable7": payload["gates"][conditioner][
                            "correlation_to_stable7"
                        ],
                        "status": payload["gates"][conditioner]["status"],
                    }
                    for conditioner in CONDITIONER_IDS
                },
            },
            ensure_ascii=False,
            indent=2,
            default=str,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
