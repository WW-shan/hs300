#!/usr/bin/env python3
"""R596: independent OOS retest of the 39 R594 financial-conditioner pairs.

R596 uses the R594 financial PIT panel (strict r526 membership through
2026-11-05), freezes the 39 R594 finalist pairs, and replaces R594's per-date
sign-flip test with a contiguous block sign-flip test on daily paired IC diffs.
The 2025-10-14..2026-11-05 recent window is the OOS gate.  Extension to
2026-12-02 is disclosure only and never used by the gate.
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

RESEARCH_ID = "R596"
RESEARCH_TYPE = "statistical_screen"
RUNNER = "scripts/research_r596_new_financial_conditioner_oos_retest.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r596_new_financial_conditioner_oos_retest_preregistration.json"
)

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r596_new_financial_conditioner_oos_retest_result.json"
MARKDOWN = RESEARCH / "r596_new_financial_conditioner_oos_retest_result.md"

R594_RUNNER = ROOT / "scripts" / "research_r594_new_financial_conditioner_ic_prescreen.py"
R594_PREREG = RESEARCH / "r594_new_financial_conditioner_ic_prescreen_preregistration.json"
R594_RESULT = RESEARCH / "r594_new_financial_conditioner_ic_prescreen_result.json"
R587C_RUNNER = ROOT / "scripts" / "research_r587c_market_conditioner_ic_prescreen.py"
R587C_RESULT = RESEARCH / "r587c_market_conditioner_ic_prescreen_result.json"
R576_RESULT = RESEARCH / "r576_macro_conditional_ic_result.json"
R592_RESULT = RESEARCH / "r592_r578_extended_recent_official_benchmark_result.json"

EXPECTED_R594_PREREG = "cc236f4a9700c1529f7d18bfb55e4442ea275adfdee42e715a066cb405f24aad"
EXPECTED_R594_RESULT = "f3140ba0eb2e66b8825d6536ff66e3916f8fa46043a34991023486e828eed5df"
EXPECTED_R594_RUNNER = "d1c61f86d115552368d21e1339fe20165321e08b3d0276de85b395726ea41ee1"

RECENT_START = date(2025, 10, 14)
ORIGINAL_END = date(2026, 11, 5)
EXTENDED_END = date(2026, 12, 2)
HORIZON = 5
MINIMUM_CROSS_SECTION = 30
MIN_DATES_PER_PAIR = 100
MIN_VALID_DATES_GE_30 = 240
EXPECTED_RECENT_DATES = 258
MIN_ABS_IC_DIFF = 0.005
MAX_FDR_Q = 0.20
PRIMARY_BLOCK_SIZE = 5
SENSITIVITY_BLOCK_SIZES = (20, 60)
PERMUTATIONS = 1000
SEED = 596001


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


R594 = _load_module("research_r594_new_financial_conditioner_ic_prescreen")
R587C = _load_module("research_r587c_market_conditioner_ic_prescreen")
R576 = _load_module("research_r576_macro_conditional_ic")


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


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
    paths = {
        "r594_preregistration": R594_PREREG,
        "r594_result": R594_RESULT,
        "r594_runner": R594_RUNNER,
        "r587c_runner": R587C_RUNNER,
        "r587c_result": R587C_RESULT,
        "r576_result": R576_RESULT,
        "r592_result": R592_RESULT,
    }
    paths.update({f"r594_input_{name}": path for name, path in R594._input_paths().items()})
    return paths


def _input_hashes() -> dict[str, str]:
    return {name: sha256(path) for name, path in _input_paths().items()}


def _load_r594_pairs() -> list[dict[str, Any]]:
    payload = json.loads(R594_RESULT.read_text(encoding="utf-8"))
    if payload.get("research_id") != "R594":
        raise RuntimeError("R596 source is not R594")
    finalists = (payload.get("metrics") or {}).get("finalists")
    if not isinstance(finalists, list) or len(finalists) != 39:
        raise RuntimeError("R594 finalist count is not the frozen 39")
    pairs = [
        {
            "conditioner_id": str(row["conditioner_id"]),
            "factor_id": str(row["factor_id"]),
            "r594_ic_diff": row.get("ic_diff"),
            "r594_pair_q": row.get("pair_q"),
        }
        for row in finalists
    ]
    pairs.sort(key=lambda row: (row["conditioner_id"], row["factor_id"]))
    if len({(row["conditioner_id"], row["factor_id"]) for row in pairs}) != 39:
        raise RuntimeError("R594 finalist pair identities are not unique")
    return pairs


PAIRS = _load_r594_pairs()
PAIR_SET_SHA256 = hashlib.sha256(
    json.dumps(PAIRS, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
).hexdigest()


def _pair_seed(conditioner_id: str, factor_id: str, block_size: int) -> int:
    raw = f"{RESEARCH_ID}|{conditioner_id}|{factor_id}|{block_size}".encode()
    return SEED + int(hashlib.sha256(raw).hexdigest()[:8], 16)


def _oos_coverage(panel: pl.DataFrame, factor_id: str) -> dict[str, Any]:
    recent = panel.filter(
        (pl.col("date") >= RECENT_START)
        & (pl.col("date") <= ORIGINAL_END)
        & pl.col(factor_id).is_not_null()
        & pl.col(factor_id).is_finite()
    )
    widths = recent.group_by("date").len().sort("date")["len"]
    total_dates = int(
        panel.filter(
            (pl.col("date") >= RECENT_START) & (pl.col("date") <= ORIGINAL_END)
        )["date"].n_unique()
    )
    return {
        "total_dates": total_dates,
        "valid_dates": int(widths.len()),
        "valid_dates_ge_30": int(widths.filter(widths >= MINIMUM_CROSS_SECTION).len()),
        "minimum_cross_section": int(widths.min()) if widths.len() else 0,
        "median_cross_section": float(widths.median()) if widths.len() else 0.0,
        "factor_non_null_ratio": (
            round(float(recent.height) / float(
                panel.filter(
                    (pl.col("date") >= RECENT_START)
                    & (pl.col("date") <= ORIGINAL_END)
                ).height
            ), 6)
            if panel.filter((pl.col("date") >= RECENT_START) & (pl.col("date") <= ORIGINAL_END)).height
            else 0.0
        ),
    }


def _conditional_ic_window(
    panel: pl.DataFrame,
    conditioner_id: str,
    factor_id: str,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    state = f"_high_{conditioner_id}"
    work = panel.filter(
        (pl.col("date") >= RECENT_START)
        & (pl.col("date") <= ORIGINAL_END)
        & pl.col(state).is_not_null()
        & pl.col(factor_id).is_not_null()
        & pl.col(factor_id).is_finite()
        & pl.col("forward_return_5d").is_not_null()
        & pl.col("forward_return_5d").is_finite()
    )
    high = work.filter(pl.col(state) == 1)
    low = work.filter(pl.col(state) == 0)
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
        "paired_dates": int(paired.height),
        "min_high_symbols": int(paired["high_symbols"].min()) if paired.height else 0,
        "median_high_symbols": float(paired["high_symbols"].median()) if paired.height else 0.0,
        "min_low_symbols": int(paired["low_symbols"].min()) if paired.height else 0,
        "median_low_symbols": float(paired["low_symbols"].median()) if paired.height else 0.0,
    }
    return paired, coverage


def _block_sign_flip_test(
    paired: pl.DataFrame,
    *,
    block_size: int,
    permutations: int,
    seed: int,
) -> dict[str, Any]:
    if paired.height < MIN_DATES_PER_PAIR:
        return {
            "n_dates": int(paired.height),
            "ic_diff": None,
            "mean_ic_high": None,
            "mean_ic_low": None,
            "block_perm_p": None,
            "block_size": block_size,
            "pass_sample": False,
        }
    values = paired["ic_diff"].to_numpy().astype(float)
    observed = float(values.mean())
    abs_observed = abs(observed)
    blocks = [values[index : index + block_size] for index in range(0, len(values), block_size)]
    rng = np.random.default_rng(seed)
    count = 0
    for _ in range(permutations):
        signs = rng.choice((-1.0, 1.0), size=len(blocks))
        permuted = np.concatenate([block * sign for block, sign in zip(blocks, signs, strict=True)])
        if abs(float(permuted.mean())) >= abs_observed - 1e-15:
            count += 1
    p_value = (count + 1) / (permutations + 1)
    return {
        "n_dates": int(paired.height),
        "ic_diff": round(observed, 8),
        "mean_ic_high": round(float(paired["ic_high"].mean()), 8),
        "mean_ic_low": round(float(paired["ic_low"].mean()), 8),
        "block_perm_p": round(p_value, 8),
        "block_size": block_size,
        "pass_sample": True,
    }


def scientific_design() -> dict[str, Any]:
    return {
        "question": (
            "Do the 39 R594 financial-conditioner pairs retain a nonzero "
            "direction-agnostic conditional IC difference in the strict-PIT "
            "2025-10-14..2026-11-05 OOS window?"
        ),
        "hypothesis": (
            "At least one R594 finalist pair survives a contiguous block sign-flip "
            "test on the OOS recent window at pair BH-FDR <= 0.20; the test does "
            "not require the OOS sign to match R594."
        ),
        "research_type": RESEARCH_TYPE,
        "candidate_source": "R594 metrics.finalists",
        "candidate_count": len(PAIRS),
        "candidate_pair_set_sha256": PAIR_SET_SHA256,
        "candidates": PAIRS,
        "factor_ids": list(R594.FACTOR_IDS),
        "financial_conditioner_ids": list(R594.FINANCIAL_FACTOR_IDS),
        "oos_window": {
            "start": str(RECENT_START),
            "end": str(ORIGINAL_END),
            "expected_dates": EXPECTED_RECENT_DATES,
            "strict_pit_membership": True,
            "current_members_extension": False,
        },
        "disclosure_window": {
            "start": str(RECENT_START),
            "extended_end": str(EXTENDED_END),
            "used_for_gate": False,
            "note": "2026-12-02 extension is disclosure only; gate ends 2026-11-05.",
        },
        "protocol": {
            "primary_test": "contiguous block sign-flip permutation on daily paired IC diffs",
            "block_size": PRIMARY_BLOCK_SIZE,
            "sensitivity_block_sizes": list(SENSITIVITY_BLOCK_SIZES),
            "permutations": PERMUTATIONS,
            "seed": SEED,
            "pair_seed": "sha256(R596|conditioner|factor|block_size)[:8] + 596001",
            "paired_diff": "ic_high - ic_low, one value per date",
            "direction_agnostic": True,
            "sign_reversal": "diagnostic only; not a gate",
            "pair_bh": "BH over fixed 39 R594 finalists",
            "conditioner_p": "min(1, 13 * min(pair p within conditioner))",
            "conditioner_bh": "BH over 8 financial conditioners; reported, not a pair gate",
            "gate": {
                "n_dates_min": MIN_DATES_PER_PAIR,
                "min_high_symbols": MINIMUM_CROSS_SECTION,
                "min_low_symbols": MINIMUM_CROSS_SECTION,
                "min_abs_ic_diff": MIN_ABS_IC_DIFF,
                "pair_fdr_q_max": MAX_FDR_Q,
                "coverage_valid_dates_ge_30_min": MIN_VALID_DATES_GE_30,
                "coverage_total_dates": EXPECTED_RECENT_DATES,
            },
        },
        "standard_validation": {
            "schema_version": 1,
            "suite_version": "v1",
            "gbm": {
                "required": False,
                "status": "not_applicable",
                "reason": "conditional IC OOS screen produces no portfolio path",
            },
            "parameter_mc": {
                "required": False,
                "status": "not_applicable",
                "reason": "candidate set, state rule, block sizes, seed, and window are frozen",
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
        "data_source": "project_r594_financial_pit_strict_r526_membership",
        "input_hashes": _input_hashes(),
        "parameters": design,
        "sample": design["oos_window"],
        "execution": {
            "matching": "not_applicable",
            "cost_multiplier": 1.0,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "gates": design["protocol"]["gate"],
        "falsification_checks": [
            "exactly 39 R594 finalist pairs are tested; no rejected pair is added",
            "R594 result, preregistration, and runner hashes match the pinned values",
            "OOS window is exactly 2025-10-14..2026-11-05 and strict PIT",
            "no current_members.json extension is used in R596",
            "conditioner states are symbol-row values from R594; paired IC diff is date-level",
            "primary block sign-flip uses block 5 and 1000 permutations; 20/60 are sensitivity disclosure only",
            "pair BH uses fixed 39-pair denominator; sign reversal is diagnostic only",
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
    verify_sidecar(PREREG)
    prereg = json.loads(PREREG.read_text(encoding="utf-8"))
    if prereg["runner_sha256"] != sha256(Path(__file__).resolve()):
        raise RuntimeError("R596 runner hash changed")
    for name, expected in _input_hashes().items():
        if prereg["input_hashes"].get(name) != expected:
            raise RuntimeError(f"R596 input changed: {name}")
    if prereg["parameters"].get("candidate_pair_set_sha256") != PAIR_SET_SHA256:
        raise RuntimeError("R596 candidate pair set changed")
    if int(prereg["parameters"].get("candidate_count") or 0) != 39:
        raise RuntimeError("R596 candidate count changed")
    return verify_sidecar(PREREG)


def run_study(root: Path = ROOT) -> dict[str, Any]:
    _verify_binding(root)
    panel, panel_evidence, pit_audit = R594._build_financial_panel()
    if panel["date"].max() != ORIGINAL_END:
        raise RuntimeError(f"R596 panel must end at {ORIGINAL_END}, got {panel['date'].max()}")
    panel = R594._add_conditioner_states(panel)
    recent_dates = panel.filter(
        (pl.col("date") >= RECENT_START) & (pl.col("date") <= ORIGINAL_END)
    )["date"].n_unique()
    coverage = {factor_id: _oos_coverage(panel, factor_id) for factor_id in R594.FACTOR_IDS}
    conditioner_coverage = {}
    for conditioner in R594.FINANCIAL_FACTOR_IDS:
        rows = panel.filter(
            (pl.col("date") >= RECENT_START)
            & (pl.col("date") <= ORIGINAL_END)
            & pl.col(conditioner).is_not_null()
            & pl.col(conditioner).is_finite()
        )
        conditioner_coverage[conditioner] = {
            "valid_rows": int(rows.height),
            "valid_dates": int(rows["date"].n_unique()),
            "last_valid_date": str(rows["date"].max()) if rows.height else None,
        }

    pair_rows: list[dict[str, Any]] = []
    for pair in PAIRS:
        conditioner = pair["conditioner_id"]
        factor_id = pair["factor_id"]
        paired, conditional = _conditional_ic_window(panel, conditioner, factor_id)
        primary = _block_sign_flip_test(
            paired,
            block_size=PRIMARY_BLOCK_SIZE,
            permutations=PERMUTATIONS,
            seed=_pair_seed(conditioner, factor_id, PRIMARY_BLOCK_SIZE),
        )
        sensitivity = {
            str(block_size): _block_sign_flip_test(
                paired,
                block_size=block_size,
                permutations=PERMUTATIONS,
                seed=_pair_seed(conditioner, factor_id, block_size),
            )
            for block_size in SENSITIVITY_BLOCK_SIZES
        }
        cov = coverage[factor_id]
        coverage_ok = bool(
            cov["total_dates"] >= EXPECTED_RECENT_DATES
            and cov["valid_dates_ge_30"] >= MIN_VALID_DATES_GE_30
        )
        data_gap = bool(
            recent_dates < EXPECTED_RECENT_DATES
            or cov["valid_dates"] == 0
            or conditional["paired_dates"] == 0
            or conditional["min_high_symbols"] < MINIMUM_CROSS_SECTION
            or conditional["min_low_symbols"] < MINIMUM_CROSS_SECTION
        )
        r594_diff = pair.get("r594_ic_diff")
        sign_reversal = (
            r594_diff is not None
            and primary["ic_diff"] is not None
            and (float(r594_diff) == 0.0 or float(primary["ic_diff"]) == 0.0
                 or (float(r594_diff) > 0.0) != (float(primary["ic_diff"]) > 0.0))
        )
        pair_rows.append(
            {
                "conditioner_id": conditioner,
                "factor_id": factor_id,
                "r594_ic_diff": r594_diff,
                "r594_pair_q": pair.get("r594_pair_q"),
                "status": "data_gap" if data_gap else "tested",
                "data_gap": data_gap,
                "coverage": cov,
                "coverage_gate": coverage_ok,
                "conditioner_coverage": conditioner_coverage[conditioner],
                "conditional_coverage": conditional,
                "sign_reversal_vs_r594": bool(sign_reversal),
                **primary,
                "sensitivity": sensitivity,
            }
        )

    pair_bh_inputs = [
        row["block_perm_p"] if row["block_perm_p"] is not None else 1.0
        for row in pair_rows
    ]
    pair_q_values = stats_v2.bh_fdr_qvalues(pair_bh_inputs)
    for row, q in zip(pair_rows, pair_q_values, strict=True):
        row["pair_q"] = float(q) if q is not None else None

    conditioner_p: dict[str, float] = {}
    for conditioner in R594.FINANCIAL_FACTOR_IDS:
        ps = [
            row["block_perm_p"] if row["block_perm_p"] is not None else 1.0
            for row in pair_rows
            if row["conditioner_id"] == conditioner
        ]
        conditioner_p[conditioner] = (
            min(1.0, float(len(R594.FACTOR_IDS)) * min(ps)) if ps else 1.0
        )
    conditioner_q_values = stats_v2.bh_fdr_qvalues(
        [conditioner_p[conditioner] for conditioner in R594.FINANCIAL_FACTOR_IDS]
    )
    conditioner_q = {
        conditioner: float(q) if q is not None else None
        for conditioner, q in zip(
            R594.FINANCIAL_FACTOR_IDS, conditioner_q_values, strict=True
        )
    }

    for row in pair_rows:
        row["conditioner_q"] = conditioner_q[row["conditioner_id"]]
        row["pass_gate"] = bool(
            not row["data_gap"]
            and row["coverage_gate"]
            and row["n_dates"] >= MIN_DATES_PER_PAIR
            and row["conditional_coverage"]["min_high_symbols"] >= MINIMUM_CROSS_SECTION
            and row["conditional_coverage"]["min_low_symbols"] >= MINIMUM_CROSS_SECTION
            and row["ic_diff"] is not None
            and abs(float(row["ic_diff"])) >= MIN_ABS_IC_DIFF
            and row["pair_q"] is not None
            and row["pair_q"] <= MAX_FDR_Q
        )

    finalists = [row for row in pair_rows if row["pass_gate"]]
    rejected = [row for row in pair_rows if not row["pass_gate"]]
    data_gap_rows = [row for row in pair_rows if row["data_gap"]]
    confirmed_count = len(finalists)
    rejected_count = len(rejected)
    data_gap_count = len({row["conditioner_id"] for row in data_gap_rows})
    conclusion = "admitted_for_research" if finalists else "rejected"

    conditioner_summary: dict[str, Any] = {}
    for conditioner in R594.FINANCIAL_FACTOR_IDS:
        rows = [row for row in pair_rows if row["conditioner_id"] == conditioner]
        best = min(
            (row for row in rows if row["block_perm_p"] is not None),
            key=lambda row: row["block_perm_p"],
            default=None,
        )
        conditioner_summary[conditioner] = {
            "conditioner_id": conditioner,
            "conditioner_p": round(conditioner_p[conditioner], 8),
            "conditioner_q": round(conditioner_q[conditioner], 8)
            if conditioner_q[conditioner] is not None
            else None,
            "candidate_count": len(rows),
            "confirmed_count": len([row for row in rows if row["pass_gate"]]),
            "best_candidate": best["factor_id"] if best else None,
            "best_block_p": best["block_perm_p"] if best else None,
            "passing_pairs": [row["factor_id"] for row in rows if row["pass_gate"]],
            "status": "data_gap" if any(row["data_gap"] for row in rows) else "tested",
            **conditioner_coverage[conditioner],
        }

    sign_reversal_pairs = [
        row for row in pair_rows if row["sign_reversal_vs_r594"]
    ]
    receipt = build_standard_validation_receipt(
        {"status": "not_applicable", "reason": "conditional IC OOS screen produces no portfolio path"},
        {"status": "not_applicable", "reason": "candidate set, state rule, block sizes, seed, and window are frozen"},
        artifacts=[],
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"R596 standard validation failed: {checked['errors']}")
    r592 = json.loads(R592_RESULT.read_text(encoding="utf-8"))
    known_limits = [
        "R596 is an independent OOS retest of R594's selected 39 finalist pairs, not a globally virgin OOS.",
        "The OOS recent window has already been used by R578/R588/R592; R596 does not claim novelty outside the R594-selection context.",
        "R588 IC-level failure and R592 portfolio-level positive result cannot substitute for this financial-conditioner IC retest.",
        "The R596 gate uses strict r526 PIT membership through 2026-11-05 and does not use current_members.json extension.",
        "The 2026-12-02 extension is disclosure only and never enters the gate.",
        "Conditioner states are symbol-row median splits; paired IC diffs are date-level; the primary test is a contiguous block sign-flip test, not R577 block permutation.",
        "Direction-agnostic: OOS sign reversals are diagnostic only and do not reject a pair.",
        "No active version, orders, paper target, leverage, or production enablement is produced.",
    ]
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "conclusion": conclusion,
        "gate_results": {
            "status": "diagnostic" if confirmed_count else "reject",
            "candidate_count": len(PAIRS),
            "confirmed_count": confirmed_count,
            "rejected_count": rejected_count,
            "data_gap_count": data_gap_count,
            "data_gap_pair_count": len(data_gap_rows),
            "sign_reversal_pair_count": len(sign_reversal_pairs),
            "pair_bh_denominator": len(PAIRS),
            "conditioner_bh_count": len(R594.FINANCIAL_FACTOR_IDS),
            "finalists": finalists,
            "conditioner_summary": conditioner_summary,
        },
        "metrics": {
            "design": scientific_design(),
            "source_r594": {
                "preregistration_sha256": EXPECTED_R594_PREREG,
                "result_sha256": EXPECTED_R594_RESULT,
                "runner_sha256": EXPECTED_R594_RUNNER,
                "candidate_count": 39,
                "prior_conclusion": json.loads(R594_RESULT.read_text(encoding="utf-8")).get("conclusion"),
            },
            "disclosure_r592": {
                "official_extended_recent": r592["metrics"]["extended_recent"],
                "official_incremental_window": r592["metrics"]["incremental_window"],
                "benchmark_coverage": r592["metrics"]["benchmark_coverage"],
                "used_for_gate": False,
            },
            "panel_evidence": panel_evidence,
            "financial_pit_audit": pit_audit,
            "recent_dates": int(recent_dates),
            "coverage": coverage,
            "conditioner_coverage": conditioner_coverage,
            "pair_results": pair_rows,
            "conditioner_summary": conditioner_summary,
            "finalists": finalists,
            "confirmed_count": confirmed_count,
            "rejected_count": rejected_count,
            "data_gap_count": data_gap_count,
            "data_gap_pair_count": len(data_gap_rows),
            "sign_reversal_summary": {
                "count": len(sign_reversal_pairs),
                "pairs": [
                    {"conditioner_id": row["conditioner_id"], "factor_id": row["factor_id"]}
                    for row in sign_reversal_pairs
                ],
            },
            "standard_validation": receipt,
            "known_limits": known_limits,
            "output_policy": scientific_design()["output_policy"],
        },
        "source_result_hashes": [
            EXPECTED_R594_RESULT,
            sha256(R594_PREREG),
            sha256(R594_RUNNER),
            sha256(R587C_RESULT),
            sha256(R576_RESULT),
            sha256(R592_RESULT),
        ],
        "formal_evidence": None,
        "known_limits": known_limits,
        "negative_knowledge": [
            "R596 is an R594-selection OOS retest, not a virgin global OOS.",
            "R596 uses strict r526 membership through 2026-11-05; no current_members extension.",
            "R588 IC failure and R592 portfolio return do not replace this financial-conditioner retest.",
            "Direction-agnostic sign reversal is diagnostic only and does not select pairs.",
        ],
        "output_policy": scientific_design()["output_policy"],
    }


def render_markdown(payload: dict[str, Any]) -> str:
    metrics = payload["metrics"]
    lines = [
        "# R596 R594 财务 conditioner 独立 OOS 复测",
        "",
        "> research_type=`statistical_screen`；严格 PIT，不使用 current_members.json extension。",
        "",
        "## 结论",
        "",
        f"- conclusion：`{payload['conclusion']}`",
        f"- candidate：{payload['gate_results']['candidate_count']}；confirmed：{payload['gate_results']['confirmed_count']}；"
        f"rejected：{payload['gate_results']['rejected_count']}；data_gap pairs：{payload['gate_results']['data_gap_pair_count']}",
        f"- sign reversal pairs：{payload['gate_results']['sign_reversal_pair_count']}（diagnostic only）",
        f"- OOS window：{metrics['design']['oos_window']['start']}..{metrics['design']['oos_window']['end']}，"
        f"recent dates={metrics['recent_dates']}",
        "",
        "## Conditioner 摘要",
        "",
        "| conditioner | status | candidate | confirmed | conditioner p | conditioner q | best pair p |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for conditioner in R594.FINANCIAL_FACTOR_IDS:
        row = metrics["conditioner_summary"][conditioner]
        lines.append(
            f"| `{conditioner}` | {row['status']} | {row['candidate_count']} | "
            f"{row['confirmed_count']} | {row['conditioner_p']} | {row['conditioner_q']} | {row['best_block_p']} |"
        )
    lines += ["", "## Confirmed pairs", ""]
    if metrics["finalists"]:
        lines += [
            "| conditioner | factor | ic diff(high-low) | block p | pair q | conditioner q | sign reversal |",
            "| --- | --- | ---: | ---: | ---: | ---: | --- |",
        ]
        for row in metrics["finalists"]:
            lines.append(
                f"| `{row['conditioner_id']}` | `{row['factor_id']}` | {row['ic_diff']:+.6f} | "
                f"{row['block_perm_p']:.6f} | {row['pair_q']:.6f} | {row['conditioner_q']:.6f} | "
                f"{row['sign_reversal_vs_r594']} |"
            )
    else:
        lines.append("OOS 窗口没有 pair 通过 block sign-flip、方向无关条件 IC 和 pair BH 门禁。")
    lines += ["", "## 边界", "", *[f"- {item}" for item in payload["known_limits"]], ""]
    return "\n".join(lines)


def publish_result(payload: dict[str, Any]) -> dict[str, Any]:
    result = ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": RESEARCH_ID,
            "research_type": RESEARCH_TYPE,
            "runner": RUNNER,
            "runner_sha256": sha256(Path(__file__).resolve()),
            "preregistration_sha256": verify_sidecar(PREREG),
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
        result=result,
        markdown=render_markdown(payload),
        operation="r596_new_financial_conditioner_oos_retest_published",
    ).__dict__


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    if args.freeze_preregistration:
        path = freeze_preregistration(ROOT)
        print(json.dumps({"preregistration": str(path.relative_to(ROOT)), "preregistration_sha256": verify_sidecar(path)}))
        return 0
    if args.preflight:
        design = scientific_design()
        design["preregistration_sha256"] = verify_sidecar(PREREG)
        design["preregistration_bound"] = _verify_binding(ROOT)
        print(json.dumps(design, ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R596 result already exists")
    payload = run_study(ROOT)
    published = publish_result(payload)
    print(
        json.dumps(
            {
                "research_id": RESEARCH_ID,
                "preregistration_sha256": verify_sidecar(PREREG),
                "result_sha256": published["result_sha256"],
                "ledger_record_id": published["ledger_record_id"],
                "confirmed_count": payload["metrics"]["confirmed_count"],
                "rejected_count": payload["metrics"]["rejected_count"],
                "data_gap_count": payload["metrics"]["data_gap_count"],
                "data_gap_pair_count": payload["metrics"]["data_gap_pair_count"],
                "sign_reversal_pair_count": payload["metrics"]["sign_reversal_summary"]["count"],
                "conclusion": payload["conclusion"],
                "conditioner_summary": payload["metrics"]["conditioner_summary"],
            },
            ensure_ascii=False,
            indent=2,
            default=str,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
