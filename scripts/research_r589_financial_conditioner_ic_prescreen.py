#!/usr/bin/env python3
"""R589: financial PIT conditioner cross-sectional IC prescreen.

Eight R383-verified financial factors split each date's R576 factor IC
cross-section into above-median / below-median subsets.  The financial
conditioners are symbol-level, not date-level; the permutation test swaps the
paired high/low IC labels within dates.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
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
from app.backtest.fundamentals import (  # noqa: E402
    attach_fundamental_factors,
    financial_pit_date,
    load_fundamental_snapshot,
)
from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
)
from app.factor_research.signal_scan import calculate_rank_ic  # noqa: E402
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)

RESEARCH_ID = "R589"
RESEARCH_TYPE = "statistical_screen"
RUNNER = "scripts/research_r589_financial_conditioner_ic_prescreen.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r589_financial_conditioner_ic_prescreen_preregistration.json"
)

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r589_financial_conditioner_ic_prescreen_result.json"
MARKDOWN = RESEARCH / "r589_financial_conditioner_ic_prescreen_result.md"

R576_RUNNER = ROOT / "scripts" / "research_r576_macro_conditional_ic.py"
R576_RESULT = RESEARCH / "r576_macro_conditional_ic_result.json"
R581_RUNNER = ROOT / "scripts" / "research_r581_untested_factor_screen.py"
R587C_RUNNER = ROOT / "scripts" / "research_r587c_market_conditioner_ic_prescreen.py"
R587C_RESULT = RESEARCH / "r587c_market_conditioner_ic_prescreen_result.json"
R383_RESULT = RESEARCH / "r383_financial_operating_efficiency_2026-11-21.json"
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
HORIZON = 5
MINIMUM_CROSS_SECTION = 30
MINIMUM_VALID_DATES = 500
MIN_DATES_PER_PAIR = 100
MIN_ABS_IC_DIFF = 0.005
MAX_FDR_Q = 0.20
PERMUTATIONS = 1000
SEED = 589001

FACTOR_IDS = (
    "ext_alt_hs300_dividend_yield",
    "ext_alt_hs300_fund_holding_ratio_low",
    "ext_alt_hs300_holder_top10_share_chg_qoq",
    "ext_alt_hs300_holder_top10_share_chg_yoy",
    "ext_alt_hs300_lhb_event_count_20d_low",
    "ext_alt_hs300_lhb_inst_net_buy_ratio_20d",
    "ext_alt_hs300_short_ratio_low",
    "ext_alt_hs300_idio_vol_20d_low",
    "ext_alt_hs300_idio_vol_40d_low",
    "ext_alt_hs300_idio_vol_60d_low",
    "ext_alt_hs300_vol_of_vol_20d_low",
    "ext_alt_hs300_vol_of_vol_60d_low",
    "ext_alt_hs300_cs_spread_60d",
)

FINANCIAL_FACTOR_IDS = (
    "gross_margin_latest",
    "net_margin_latest",
    "roe_latest",
    "net_income_yoy_latest",
    "revenue_yoy_latest",
    "ocf_ni",
    "ocf_debt",
    "operating_margin_ttm",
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


R576 = _load_module("research_r576_macro_conditional_ic")
R581 = _load_module("research_r581_untested_factor_screen")
R587C = _load_module("research_r587c_market_conditioner_ic_prescreen")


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
        "r576_runner": R576_RUNNER,
        "r576_result": R576_RESULT,
        "r581_runner": R581_RUNNER,
        "r587c_runner": R587C_RUNNER,
        "r587c_result": R587C_RESULT,
        "r383_result": R383_RESULT,
        "financial_metrics": FINANCIAL_METRICS,
        "financial_income": FINANCIAL_INCOME,
        "financial_balance": FINANCIAL_BALANCE,
        "financial_cash": FINANCIAL_CASH,
    }


def _input_hashes() -> dict[str, str]:
    return {name: sha256(path) for name, path in _input_paths().items()}


def _pair_seed(conditioner_id: str, factor_id: str) -> int:
    raw = f"{RESEARCH_ID}|{conditioner_id}|{factor_id}".encode()
    return SEED + int(hashlib.sha256(raw).hexdigest()[:8], 16)


def _parse_date(value: Any) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def _financial_pit_audit(snapshot: pl.DataFrame) -> dict[str, Any]:
    """Verify load_fundamental_snapshot's _announce_metrics against financial_pit_date."""
    frame = snapshot.select(
        "period_end", "announce_date", "_announce_metrics"
    ).drop_nulls(["period_end", "_announce_metrics"])
    if frame.height == 0:
        raise RuntimeError("financial snapshot has no PIT-auditable rows")
    rows = frame.select(
        pl.struct(["period_end", "announce_date"])
        .map_elements(
            lambda row: financial_pit_date(
                _parse_date(row["period_end"]), _parse_date(row["announce_date"])
            ),
            return_dtype=pl.Date,
        )
        .alias("pit_date"),
        pl.col("_announce_metrics"),
    )
    mismatch = rows.filter(pl.col("pit_date") != pl.col("_announce_metrics")).height
    if mismatch:
        raise RuntimeError(f"financial_pit_date mismatch against snapshot: {mismatch}")
    return {
        "rows_checked": int(rows.height),
        "mismatches": int(mismatch),
        "financial_pit_rule": "financial_pit_date(period_end, announce_date) == snapshot._announce_metrics",
    }


def _build_financial_panel() -> tuple[pl.DataFrame, dict[str, Any], dict[str, Any]]:
    panel, _macro_daily, panel_evidence = R587C._build_panel(ROOT)
    snapshot = load_fundamental_snapshot(DATA)
    if snapshot is None:
        raise RuntimeError("financial snapshot is unavailable")
    audit = _financial_pit_audit(snapshot)
    panel = attach_fundamental_factors(
        panel, snapshot, list(FINANCIAL_FACTOR_IDS)
    ).sort(["date", "symbol"])
    missing = [name for name in FINANCIAL_FACTOR_IDS if name not in panel.columns]
    if missing:
        raise RuntimeError(f"financial conditioner columns missing: {missing}")
    return panel, panel_evidence, audit


def _add_conditioner_states(panel: pl.DataFrame) -> pl.DataFrame:
    expressions = []
    for conditioner in FINANCIAL_FACTOR_IDS:
        median = pl.col(conditioner).median().over("date")
        expressions.append(
            pl.when(
                pl.col(conditioner).is_not_null()
                & pl.col(conditioner).is_finite()
            )
            .then((pl.col(conditioner) > median).cast(pl.Int8))
            .otherwise(None)
            .alias(f"_high_{conditioner}")
        )
    return panel.with_columns(expressions).sort(["date", "symbol"])


def _conditional_ic_series(
    panel: pl.DataFrame,
    conditioner: str,
    factor_id: str,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    selection = panel.filter(
        pl.col("_research_window").is_in(["train", "validation"])
    )
    state = f"_high_{conditioner}"
    valid = selection.filter(
        pl.col(state).is_not_null()
        & pl.col(factor_id).is_not_null()
        & pl.col(factor_id).is_finite()
        & pl.col("forward_return_5d").is_not_null()
        & pl.col("forward_return_5d").is_finite()
    )
    high = valid.filter(pl.col(state) == 1)
    low = valid.filter(pl.col(state) == 0)
    high_ic = calculate_rank_ic(
        high, factor_id, "forward_return_5d", minimum=MINIMUM_CROSS_SECTION
    ).select("date", pl.col("ic").alias("ic_high"))
    low_ic = calculate_rank_ic(
        low, factor_id, "forward_return_5d", minimum=MINIMUM_CROSS_SECTION
    ).select("date", pl.col("ic").alias("ic_low"))
    high_counts = high.group_by("date").len().rename({"len": "high_symbols"})
    low_counts = low.group_by("date").len().rename({"len": "low_symbols"})
    paired = (
        high_ic.join(low_ic, on="date", how="inner")
        .join(high_counts, on="date", how="left")
        .join(low_counts, on="date", how="left")
        .drop_nulls(["ic_high", "ic_low", "high_symbols", "low_symbols"])
        .sort("date")
    )
    if paired.height:
        paired = paired.with_columns(
            (pl.col("ic_high") - pl.col("ic_low")).alias("ic_diff")
        )
    coverage = {
        "selection_dates": int(selection["date"].n_unique()),
        "valid_conditioned_rows": int(valid.height),
        "paired_dates": int(paired.height),
        "min_high_symbols": int(paired["high_symbols"].min()) if paired.height else 0,
        "median_high_symbols": float(paired["high_symbols"].median()) if paired.height else 0.0,
        "min_low_symbols": int(paired["low_symbols"].min()) if paired.height else 0,
        "median_low_symbols": float(paired["low_symbols"].median()) if paired.height else 0.0,
        "min_cross_section_ok": bool(
            paired.height
            and int(paired["high_symbols"].min()) >= MINIMUM_CROSS_SECTION
            and int(paired["low_symbols"].min()) >= MINIMUM_CROSS_SECTION
        ),
    }
    return paired, coverage


def _paired_permutation_test(
    paired: pl.DataFrame,
    *,
    permutations: int,
    seed: int,
) -> dict[str, Any]:
    if paired.height < MIN_DATES_PER_PAIR:
        return {
            "n_dates": int(paired.height),
            "ic_diff": None,
            "mean_ic_high": None,
            "mean_ic_low": None,
            "perm_p": None,
            "pass_sample": False,
        }
    high = paired["ic_high"].to_numpy().astype(float)
    low = paired["ic_low"].to_numpy().astype(float)
    diff = high - low
    mean_diff = float(diff.mean())
    abs_diff = abs(mean_diff)
    rng = np.random.default_rng(seed)
    count = 0
    for _ in range(permutations):
        signs = rng.choice((-1.0, 1.0), size=diff.size)
        perm_diff = float((diff * signs).mean())
        if abs(perm_diff) >= abs_diff - 1e-15:
            count += 1
    p_value = (count + 1) / (permutations + 1)
    return {
        "n_dates": int(paired.height),
        "ic_diff": round(mean_diff, 6),
        "mean_ic_high": round(float(high.mean()), 6),
        "mean_ic_low": round(float(low.mean()), 6),
        "perm_p": round(p_value, 8),
        "pass_sample": True,
    }


def _coverage_ok(coverage: dict[str, Any]) -> bool:
    return (
        int(coverage.get("valid_dates_ge_30") or 0) >= MINIMUM_VALID_DATES
        and float(coverage.get("median_cross_section") or 0.0) >= MINIMUM_CROSS_SECTION
    )


def scientific_design() -> dict[str, Any]:
    return {
        "question": (
            "Do eight R383-verified financial PIT factors condition the "
            "cross-sectional IC of R576's 13 factors on the R587C stock panel?"
        ),
        "hypothesis": (
            "Some financial-conditioner high/low cross-sectional splits produce "
            "direction-agnostic |mean IC difference| >= 0.005 and survive pair and "
            "financial-conditioner BH-FDR <= 0.20."
        ),
        "research_type": RESEARCH_TYPE,
        "factor_ids": list(FACTOR_IDS),
        "financial_conditioners": list(FINANCIAL_FACTOR_IDS),
        "pair_count": len(FACTOR_IDS) * len(FINANCIAL_FACTOR_IDS),
        "conditioner_count": len(FINANCIAL_FACTOR_IDS),
        "state_rule": (
            "For each conditioner, high = symbol value > same-date cross-sectional "
            "median; low = value <= same-date median; state is symbol-row level."
        ),
        "test": (
            "For each date, compute rank IC separately on high and low symbol subsets; "
            "pair dates with both subsets >=30; compare mean high IC to mean low IC; "
            "permute by swapping high/low IC labels within dates (1000 permutations)."
        ),
        "windows": {
            "start": str(START),
            "train_end": str(TRAIN_END),
            "validation_start": str(VALIDATION_START),
            "validation_end": str(VALIDATION_END),
            "recent_start": str(RECENT_START),
            "end": str(END),
            "horizon": HORIZON,
        },
        "protocol": {
            "permutations": PERMUTATIONS,
            "seed": SEED,
            "pair_seed": "sha256(R589|conditioner|factor)[:8] + 589001",
            "minimum_dates_per_pair": MIN_DATES_PER_PAIR,
            "minimum_cross_section_per_state": MINIMUM_CROSS_SECTION,
            "min_abs_ic_diff": MIN_ABS_IC_DIFF,
            "pair_bh": "BH over fixed 8 x 13 = 104 pair p-values",
            "conditioner_bh": "BH over 8 financial conditioner p-values",
            "conditioner_p": "min(1, 13 * min(pair p within conditioner))",
            "recent_policy": "not used; selection is train+validation only",
            "gate": {
                "coverage_valid_dates_ge_30": MINIMUM_VALID_DATES,
                "median_cross_section_min": MINIMUM_CROSS_SECTION,
                "min_dates_per_pair": MIN_DATES_PER_PAIR,
                "min_state_cross_section": MINIMUM_CROSS_SECTION,
                "min_abs_ic_diff": MIN_ABS_IC_DIFF,
                "pair_fdr_q_max": MAX_FDR_Q,
                "conditioner_fdr_q_max": MAX_FDR_Q,
            },
        },
        "data_source": {
            "panel": "R587C._build_panel (date-level R576 factor panel; END=2026-11-05)",
            "financial": "data/financials/metrics + income/balance_sheet/cash_flow via load_fundamental_snapshot and attach_fundamental_factors",
            "pit_rule": "financial_pit_date / snapshot _announce_* columns; strict T+1 attach",
        },
        "standard_validation": {
            "schema_version": 1,
            "suite_version": "v1",
            "gbm": {
                "required": False,
                "status": "not_applicable",
                "reason": "conditional IC prescreen produces no portfolio path",
            },
            "parameter_mc": {
                "required": False,
                "status": "not_applicable",
                "reason": "conditioner set, state rule, permutations, and seed are frozen",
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
        "data_source": "project_r587c_panel_plus_financial_pit",
        "input_hashes": _input_hashes(),
        "parameters": design,
        "sample": design["windows"],
        "execution": {
            "matching": "not_applicable",
            "cost_multiplier": 1.0,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "gates": design["protocol"]["gate"],
        "falsification_checks": [
            "exactly eight R383-verified financial conditioners are tested",
            "financial values are attached only after announcement/PIT effective date",
            "conditioner state is symbol-row level, not date-level",
            "each date requires high and low symbol subsets >=30 before IC comparison",
            "pair BH is over fixed 104 pairs; conditioner BH over fixed 8 conditioners",
            "permutation swaps paired high/low IC labels within dates",
            "recent is not used; validation is reporting-only in the source panel",
            "no portfolio return, GBM, active version, order, paper target, or production output",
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
        raise RuntimeError("R589 runner hash changed")
    for name, expected in _input_hashes().items():
        if prereg["input_hashes"].get(name) != expected:
            raise RuntimeError(f"R589 input changed: {name}")
    if set(prereg["parameters"]["financial_conditioners"]) != set(FINANCIAL_FACTOR_IDS):
        raise RuntimeError("R589 conditioner set changed")
    if int(prereg["parameters"]["pair_count"]) != 104:
        raise RuntimeError("R589 pair count changed")
    return prereg_hash


def run_study(root: Path = ROOT) -> dict[str, Any]:
    prereg_hash = _verify_binding(root)
    panel, panel_evidence, pit_audit = _build_financial_panel()
    panel = _add_conditioner_states(panel)
    date_widths = panel.group_by("date").len()["len"]
    if int(date_widths.max()) > 300:
        raise RuntimeError(f"R589 daily cross-section exceeds 300: {int(date_widths.max())}")

    factor_coverage = {
        factor_id: R576._candidate_coverage(panel, factor_id)
        for factor_id in FACTOR_IDS
    }
    conditioner_coverage: dict[str, Any] = {}
    conditioner_gaps: set[str] = set()
    pair_rows: list[dict[str, Any]] = []

    for conditioner in FINANCIAL_FACTOR_IDS:
        conditioner_rows = (
            panel.filter(
                pl.col(conditioner).is_not_null()
                & pl.col(conditioner).is_finite()
            )
        )
        conditioner_coverage[conditioner] = {
            "factor_non_null_rows": int(conditioner_rows.height),
            "factor_non_null_ratio": round(
                conditioner_rows.height / panel.height, 6
            ) if panel.height else 0.0,
            "valid_dates": int(conditioner_rows["date"].n_unique()),
            "first_valid_date": str(conditioner_rows["date"].min()) if conditioner_rows.height else None,
            "last_valid_date": str(conditioner_rows["date"].max()) if conditioner_rows.height else None,
        }
        if conditioner_coverage[conditioner]["valid_dates"] < MINIMUM_VALID_DATES:
            conditioner_gaps.add(conditioner)
        for factor_id in FACTOR_IDS:
            paired, conditional_coverage = _conditional_ic_series(
                panel, conditioner, factor_id
            )
            test = _paired_permutation_test(
                paired,
                permutations=PERMUTATIONS,
                seed=_pair_seed(conditioner, factor_id),
            )
            coverage = factor_coverage[factor_id]
            coverage_ok = _coverage_ok(coverage)
            data_gap = bool(
                conditioner in conditioner_gaps
                or conditional_coverage["paired_dates"] == 0
                or not conditional_coverage["min_cross_section_ok"]
            )
            pair_rows.append(
                {
                    "conditioner_id": conditioner,
                    "factor_id": factor_id,
                    "status": "data_gap" if data_gap else "tested",
                    "data_gap": data_gap,
                    "coverage": coverage,
                    "coverage_gate": coverage_ok,
                    "valid_dates_gate": coverage_ok,
                    "conditioner_coverage": conditioner_coverage[conditioner],
                    "conditional_coverage": conditional_coverage,
                    **test,
                }
            )

    pair_bh_inputs = [
        row["perm_p"] if row["perm_p"] is not None else 1.0 for row in pair_rows
    ]
    pair_q_values = stats_v2.bh_fdr_qvalues(pair_bh_inputs)
    for row, q in zip(pair_rows, pair_q_values, strict=True):
        row["pair_q"] = float(q) if q is not None else None

    conditioner_p: dict[str, float] = {}
    for conditioner in FINANCIAL_FACTOR_IDS:
        ps = [
            row["perm_p"] if row["perm_p"] is not None else 1.0
            for row in pair_rows
            if row["conditioner_id"] == conditioner
        ]
        conditioner_p[conditioner] = (
            min(1.0, float(len(FACTOR_IDS)) * min(ps)) if ps else 1.0
        )
    conditioner_q_values = stats_v2.bh_fdr_qvalues(
        [conditioner_p[conditioner] for conditioner in FINANCIAL_FACTOR_IDS]
    )
    conditioner_q = {
        conditioner: float(q) if q is not None else None
        for conditioner, q in zip(FINANCIAL_FACTOR_IDS, conditioner_q_values, strict=True)
    }

    for row in pair_rows:
        row["conditioner_q"] = conditioner_q[row["conditioner_id"]]
        row["pass_gate"] = bool(
            not row["data_gap"]
            and row["coverage_gate"]
            and row["valid_dates_gate"]
            and row["conditional_coverage"]["min_cross_section_ok"]
            and row["n_dates"] >= MIN_DATES_PER_PAIR
            and row["ic_diff"] is not None
            and abs(float(row["ic_diff"])) >= MIN_ABS_IC_DIFF
            and row["pair_q"] is not None
            and row["pair_q"] <= MAX_FDR_Q
            and row["conditioner_q"] is not None
            and row["conditioner_q"] <= MAX_FDR_Q
        )

    finalists = [row for row in pair_rows if row["pass_gate"]]
    rejected = [row for row in pair_rows if not row["pass_gate"]]
    data_gap_rows = [row for row in pair_rows if row["data_gap"]]
    data_gap_conditioners = sorted(conditioner_gaps)
    confirmed_count = len(finalists)
    rejected_count = len(rejected)
    conclusion = "admitted_for_research" if finalists else "rejected"

    conditioner_summary: dict[str, Any] = {}
    for conditioner in FINANCIAL_FACTOR_IDS:
        rows = [row for row in pair_rows if row["conditioner_id"] == conditioner]
        best = min(
            (row for row in rows if row["perm_p"] is not None),
            key=lambda row: row["perm_p"],
            default=None,
        )
        conditioner_summary[conditioner] = {
            "conditioner_id": conditioner,
            "conditioner_p": round(conditioner_p[conditioner], 8),
            "conditioner_q": round(conditioner_q[conditioner], 8)
            if conditioner_q[conditioner] is not None
            else None,
            "status": "data_gap" if conditioner in conditioner_gaps else "tested",
            "best_candidate": best["factor_id"] if best else None,
            "best_pair_p": best["perm_p"] if best else None,
            "passing_pairs": [row["factor_id"] for row in rows if row["pass_gate"]],
            **conditioner_coverage[conditioner],
        }

    receipt = build_standard_validation_receipt(
        {
            "status": "not_applicable",
            "reason": "financial conditioner IC prescreen produces no portfolio path",
        },
        {
            "status": "not_applicable",
            "reason": "conditioner set, state rule, permutations, and seed are frozen",
        },
        artifacts=[],
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"R589 standard validation failed: {checked['errors']}")

    negative_knowledge = [
        f"{row['conditioner_id']} x {row['factor_id']} non-admitted "
        f"(status={row['status']}, ic_diff={row.get('ic_diff')}, "
        f"perm_p={row.get('perm_p')}, pair_q={row.get('pair_q')}, "
        f"conditioner_q={row.get('conditioner_q')})"
        for row in rejected
    ]
    known_limits = [
        "Financial conditioner IC prescreen is statistical only; it is not a portfolio backtest or trading recommendation.",
        "Financial factors are attached after the financial PIT effective date; no pre-announcement values are used.",
        "The conditioner state is a same-date cross-sectional median split at symbol-row level, not a time-series state.",
        "The permutation test swaps paired high/low IC labels within dates; it is not a block permutation and does not model portfolio returns.",
        "Five-day forward returns overlap; the test measures conditional IC association, not Newey-West significance.",
        "R587C/R576 factor panel and R581 price panel retain the documented PIT survivorship and coverage limitations.",
        "Recent observations are not used for selection.",
        "No active version, orders, leverage, or production enablement is produced.",
    ]
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "design": scientific_design(),
        "preregistration_sha256": prereg_hash,
        "panel_evidence": panel_evidence,
        "financial_pit_audit": pit_audit,
        "financial_conditioners": conditioner_coverage,
        "factor_coverage": factor_coverage,
        "pair_results": pair_rows,
        "conditioner_summary": conditioner_summary,
        "finalists": finalists,
        "confirmed_count": confirmed_count,
        "rejected_count": rejected_count,
        "data_gap_count": len(data_gap_conditioners),
        "data_gap_pair_count": len(data_gap_rows),
        "pair_count": len(pair_rows),
        "conditioner_count": len(FINANCIAL_FACTOR_IDS),
        "factor_count": len(FACTOR_IDS),
        "standard_validation": receipt,
        "known_limits": known_limits,
        "negative_knowledge": negative_knowledge,
        "conclusion": conclusion,
        "output_policy": scientific_design()["output_policy"],
    }


def render_markdown(payload: dict[str, Any]) -> str:
    lines = [
        "# R589 财务 PIT conditioner 条件 IC 筛查",
        "",
        "> research_type=`statistical_screen`；财务因子按公告/PIT 生效日后连接，仅统计筛选，不是组合收益。",
        "",
        "## 结论",
        "",
        f"- 结论：`{payload['conclusion']}`",
        f"- pairs：{payload['pair_count']}（8 conditioner × 13 factor）；"
        f"confirmed：{payload['confirmed_count']}；rejected：{payload['rejected_count']}；"
        f"data_gap conditioners：{payload['data_gap_count']}；data_gap pairs：{payload['data_gap_pair_count']}",
        f"- financial PIT audit：{payload['financial_pit_audit']}",
        "",
        "## Financial conditioner 摘要",
        "",
        "| conditioner | status | valid dates | last valid | conditioner p | conditioner q | 入选 pair |",
        "| --- | --- | ---: | --- | ---: | ---: | --- |",
    ]
    for conditioner in FINANCIAL_FACTOR_IDS:
        row = payload["conditioner_summary"][conditioner]
        lines.append(
            f"| `{conditioner}` | {row['status']} | {row['valid_dates']} | "
            f"{row['last_valid_date']} | {row['conditioner_p']} | {row['conditioner_q']} | "
            f"{', '.join(row['passing_pairs']) if row['passing_pairs'] else '—'} |"
        )
    lines += ["", "## Confirmed pairs", ""]
    if payload["finalists"]:
        lines += [
            "| conditioner | factor | IC diff(high-low) | perm p | pair q | conditioner q | n dates |",
            "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
        ]
        for row in payload["finalists"]:
            lines.append(
                f"| `{row['conditioner_id']}` | `{row['factor_id']}` | "
                f"{row['ic_diff']:+.6f} | {row['perm_p']:.6f} | {row['pair_q']:.6f} | "
                f"{row['conditioner_q']:.6f} | {row['n_dates']} |"
            )
    else:
        lines.append("本轮财务 conditioner 没有 pair 通过条件 IC、pair BH 与 conditioner BH 门禁。")
    lines += ["", "## 边界", "", *[f"- {item}" for item in payload["known_limits"]], ""]
    return "\n".join(lines)


def publish_result(payload: dict[str, Any]) -> dict[str, Any]:
    prereg_hash = verify_sidecar(PREREG)
    result = ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": RESEARCH_ID,
            "research_type": RESEARCH_TYPE,
            "runner": RUNNER,
            "runner_sha256": sha256(Path(__file__).resolve()),
            "preregistration_sha256": prereg_hash,
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "conclusion": payload["conclusion"],
            "gate_results": {
                "pair_count": payload["pair_count"],
                "conditioner_count": payload["conditioner_count"],
                "factor_count": payload["factor_count"],
                "confirmed_count": payload["confirmed_count"],
                "rejected_count": payload["rejected_count"],
                "data_gap_count": payload["data_gap_count"],
                "data_gap_pair_count": payload["data_gap_pair_count"],
                "finalists": payload["finalists"],
                "conditioner_summary": payload["conditioner_summary"],
                "selection_uses_recent": False,
                "protocol": payload["design"]["protocol"],
            },
            "metrics": {
                "design": payload["design"],
                "panel_evidence": payload["panel_evidence"],
                "financial_pit_audit": payload["financial_pit_audit"],
                "financial_conditioners": payload["financial_conditioners"],
                "factor_coverage": payload["factor_coverage"],
                "pair_results": payload["pair_results"],
                "conditioner_summary": payload["conditioner_summary"],
                "finalists": payload["finalists"],
                "confirmed_count": payload["confirmed_count"],
                "rejected_count": payload["rejected_count"],
                "data_gap_count": payload["data_gap_count"],
                "data_gap_pair_count": payload["data_gap_pair_count"],
                "standard_validation": payload["standard_validation"],
                "known_limits": payload["known_limits"],
                "output_policy": payload["output_policy"],
            },
            "source_result_hashes": [
                sha256(R383_RESULT),
                sha256(R576_RESULT),
                sha256(R587C_RESULT),
                sha256(FINANCIAL_METRICS),
                sha256(FINANCIAL_INCOME),
                sha256(FINANCIAL_BALANCE),
                sha256(FINANCIAL_CASH),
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
        operation="r589_financial_conditioner_ic_prescreen_published",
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
        raise FileExistsError("R589 result already exists")
    payload = run_study(ROOT)
    published = publish_result(payload)
    print(
        json.dumps(
            {
                "research_id": RESEARCH_ID,
                "preregistration_sha256": verify_sidecar(PREREG),
                "result_sha256": published["result_sha256"],
                "ledger_record_id": published["ledger_record_id"],
                "confirmed_count": payload["confirmed_count"],
                "rejected_count": payload["rejected_count"],
                "data_gap_count": payload["data_gap_count"],
                "data_gap_pair_count": payload["data_gap_pair_count"],
                "conclusion": payload["conclusion"],
                "conditioner_summary": {
                    conditioner: {
                        "conditioner_p": row["conditioner_p"],
                        "conditioner_q": row["conditioner_q"],
                        "status": row["status"],
                    }
                    for conditioner, row in payload["conditioner_summary"].items()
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
