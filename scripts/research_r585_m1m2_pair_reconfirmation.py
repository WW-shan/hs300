#!/usr/bin/env python3
"""R585: block-permutation reconfirmation of six repaired R576 m1-m2 pairs.

The look-ahead repair for ``m1_m2_scissors_chg_1m`` changed R576's conditioner
from zero passing pairs to six. Those six pairs never received R577's
contiguous-block permutation test. This runner re-tests only those pairs with
R577's frozen block sizes, BH helper, and pair gate, using ext_data v4 and the
repaired money-supply series.

Repository contract note: the closed contract enum uses
``research_type=statistical_screen``. The project conformance classification is
``diagnostic_statistical_screen``, matching R577's diagnostic status. The
result is evidence for candidate confirmed pairs only; it never mutates R577A
or R578.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.factor_research.extended_parameter_data import (  # noqa: E402
    _scan_timeseries_fields,
)
from app.factor_research.research_contract import (  # noqa: E402
    ResearchExecutionContext,
    ResearchOutputPolicy,
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)

RESEARCH_ID = "R585"
RESEARCH_TYPE = "statistical_screen"
RESEARCH_CONFORMANCE_CLASSIFICATION = "diagnostic_statistical_screen"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r585_m1m2_pair_reconfirmation_preregistration.json"
)
RUNNER = "scripts/research_r585_m1m2_pair_reconfirmation.py"
DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r585_m1m2_pair_reconfirmation_result.json"
MARKDOWN = RESEARCH / "r585_m1m2_pair_reconfirmation_result.md"

R576_RUNNER = ROOT / "scripts" / "research_r576_macro_conditional_ic.py"
R577_RUNNER = ROOT / "scripts" / "research_r577_macro_conditional_confirmation.py"
R581_LA_RUNNER = ROOT / "scripts" / "research_r581_lookahead_impact_amendment.py"

R577_RESULT = RESEARCH / "r577_macro_conditional_confirmation_result.json"
R581_LA_RESULT = RESEARCH / "r581_lookahead_impact_amendment_2026-12-04_result.json"
R582_RESULT = RESEARCH / "r582_r576_lookahead_amendment_2026-12-05_result.json"

MONEY_SUPPLY = DATA / "research" / "macro" / "money_supply.parquet"
EXT_V4_ROOT = DATA / "ext_data" / "alt_hs300_v4_2026_12_04" / "timeseries"
EXT_V4_CONFIG = DATA / "ext_data" / "alt_hs300_v4_2026_12_04" / "config.json"
EXT_V3_ROOT = DATA / "ext_data" / "alt_hs300_v3_2026_12_02" / "timeseries"
ENRICHED_ROOT = DATA / "kline_daily_enriched"
PIT_MEMBERSHIP = (
    RESEARCH / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet"
)

MACRO_ID = "m1_m2_scissors_chg_1m"
EXPECTED_THRESHOLD = -0.3
EXPECTED_R582_MACRO_P = 0.01298700
EXPECTED_R582_MACRO_Q = 0.02191556
EXPECTED_PASSING_PAIRS = (
    "ext_alt_hs300_cs_spread_60d",
    "ext_alt_hs300_holder_top10_share_chg_qoq",
    "ext_alt_hs300_idio_vol_20d_low",
    "ext_alt_hs300_idio_vol_40d_low",
    "ext_alt_hs300_idio_vol_60d_low",
    "ext_alt_hs300_lhb_inst_net_buy_ratio_20d",
)
EXPECTED_REFERENCE_IC_DIFFS = {
    "ext_alt_hs300_cs_spread_60d": 0.046750,
    "ext_alt_hs300_holder_top10_share_chg_qoq": 0.018030,
    "ext_alt_hs300_idio_vol_20d_low": -0.035087,
    "ext_alt_hs300_idio_vol_40d_low": -0.041136,
    "ext_alt_hs300_idio_vol_60d_low": -0.045465,
    "ext_alt_hs300_lhb_inst_net_buy_ratio_20d": -0.026232,
}
EXPECTED_REFERENCE_PERM_P = {
    "ext_alt_hs300_cs_spread_60d": 0.00299700,
    "ext_alt_hs300_holder_top10_share_chg_qoq": 0.00599401,
    "ext_alt_hs300_idio_vol_20d_low": 0.01198801,
    "ext_alt_hs300_idio_vol_40d_low": 0.00299700,
    "ext_alt_hs300_idio_vol_60d_low": 0.00099900,
    "ext_alt_hs300_lhb_inst_net_buy_ratio_20d": 0.00099900,
}


def _load_module(name: str, path: Path) -> Any:
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load module: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


R576 = _load_module("research_r576_macro_conditional_ic_r585", R576_RUNNER)
R577 = _load_module("research_r577_macro_conditional_confirmation_r585", R577_RUNNER)
R581_LA = _load_module(
    "research_r581_lookahead_impact_amendment_r585", R581_LA_RUNNER
)

PRIMARY_BLOCK_SIZE = R577.PRIMARY_BLOCK_SIZE
SENSITIVITY_BLOCK_SIZES = tuple(R577.SENSITIVITY_BLOCK_SIZES)
PERMUTATIONS = R577.PERMUTATIONS
MAX_FDR_Q = R577.MAX_FDR_Q
MIN_ABS_IC_DIFF = R577.MIN_ABS_IC_DIFF
MIN_DATES_PER_STATE = R577.MIN_DATES_PER_STATE


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def tree_hash(root: Path) -> str:
    paths = sorted(Path(root).glob("date=*/part.parquet"))
    if not paths:
        raise FileNotFoundError(root)
    digest = hashlib.sha256()
    for path in paths:
        digest.update(path.relative_to(root).as_posix().encode("utf-8"))
        digest.update(b"\0")
        with path.open("rb") as stream:
            while chunk := stream.read(1024 * 1024):
                digest.update(chunk)
        digest.update(b"\0")
    return digest.hexdigest()


def verified_sidecar_hash(path: Path) -> str:
    path = Path(path)
    sidecar = path.with_name(path.name + ".sha256")
    if not path.is_file() or not sidecar.is_file():
        raise FileNotFoundError(f"missing research artifact or sidecar: {path}")
    parts = sidecar.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != path.name:
        raise RuntimeError(f"malformed sidecar: {sidecar}")
    observed = sha256(path)
    if parts[0] != observed:
        raise RuntimeError(f"sidecar hash mismatch: {path}")
    return observed


def write_immutable(path: Path, raw: bytes) -> None:
    path = Path(path)
    sidecar = path.with_name(path.name + ".sha256")
    if path.exists() or sidecar.exists():
        raise FileExistsError(f"immutable research artifact already exists: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    if temporary.exists():
        temporary.unlink()
    with temporary.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    try:
        os.link(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    sidecar.write_text(f"{hashlib.sha256(raw).hexdigest()}  {path.name}\n", encoding="ascii")


def relative(path: Path) -> str:
    return Path(path).relative_to(ROOT).as_posix()


def source_result_paths() -> dict[str, Path]:
    return {
        "r577_protocol_result": R577_RESULT,
        "r582_passing_set_result": R582_RESULT,
        "r581_la_direction_result": R581_LA_RESULT,
    }


def source_result_hashes(root: Path = ROOT) -> dict[str, str]:
    return {
        role: verified_sidecar_hash(Path(root) / path.relative_to(ROOT))
        for role, path in source_result_paths().items()
    }


def _input_paths(root: Path) -> dict[str, Path]:
    root = Path(root)
    return {
        "r576_runner": root / R576_RUNNER.relative_to(ROOT),
        "r577_runner": root / R577_RUNNER.relative_to(ROOT),
        "r581_la_runner": root / R581_LA_RUNNER.relative_to(ROOT),
        "r577_result": root / R577_RESULT.relative_to(ROOT),
        "r582_result": root / R582_RESULT.relative_to(ROOT),
        "r581_la_result": root / R581_LA_RESULT.relative_to(ROOT),
        "money_supply_parquet": root / MONEY_SUPPLY.relative_to(ROOT),
        "ext_v4_config": root / EXT_V4_CONFIG.relative_to(ROOT),
        "pit_membership": root / PIT_MEMBERSHIP.relative_to(ROOT),
    }


def current_input_hashes(root: Path = ROOT) -> dict[str, str]:
    root = Path(root)
    hashes = {name: sha256(path) for name, path in _input_paths(root).items()}
    hashes["ext_v4_timeseries"] = tree_hash(root / EXT_V4_ROOT.relative_to(ROOT))
    hashes["ext_v3_timeseries_audit_only"] = tree_hash(
        root / EXT_V3_ROOT.relative_to(ROOT)
    )
    hashes["kline_daily_enriched"] = tree_hash(root / ENRICHED_ROOT.relative_to(ROOT))
    return hashes


def _assert_close(observed: Any, expected: float, *, tolerance: float, label: str) -> None:
    if observed is None or not math.isclose(
        float(observed), expected, rel_tol=tolerance, abs_tol=tolerance
    ):
        raise RuntimeError(f"{label} drifted: {observed!r} != {expected!r}")


def _load_json(path: Path) -> dict[str, Any]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise RuntimeError(f"research artifact is not an object: {path}")
    return payload


def load_reference_data(root: Path) -> dict[str, Any]:
    root = Path(root)
    r582 = _load_json(root / R582_RESULT.relative_to(ROOT))
    r581_la = _load_json(root / R581_LA_RESULT.relative_to(ROOT))
    r577 = _load_json(root / R577_RESULT.relative_to(ROOT))

    if r577.get("research_id") != "R577":
        raise RuntimeError("R577 research_id drifted")
    if r577.get("research_type") != RESEARCH_TYPE:
        raise RuntimeError("R577 research_type drifted")
    if r582.get("research_id") != "R582":
        raise RuntimeError("R582 research_id drifted")
    if r581_la.get("research_id") != "R581-LA":
        raise RuntimeError("R581-LA research_id drifted")

    repaired = (r582.get("metrics") or {}).get("repaired_summary") or {}
    passing = tuple(sorted(str(item) for item in repaired.get("passing_pairs") or []))
    if passing != EXPECTED_PASSING_PAIRS:
        raise RuntimeError(f"R582 repaired passing-pair set drifted: {passing}")
    _assert_close(
        repaired.get("threshold"),
        EXPECTED_THRESHOLD,
        tolerance=1e-12,
        label="R582 repaired threshold",
    )
    _assert_close(
        repaired.get("macro_p"),
        EXPECTED_R582_MACRO_P,
        tolerance=1e-8,
        label="R582 repaired macro_p",
    )
    _assert_close(
        repaired.get("macro_q"),
        EXPECTED_R582_MACRO_Q,
        tolerance=1e-8,
        label="R582 repaired macro_q",
    )

    per_factor = ((r581_la.get("metrics") or {}).get("r576") or {}).get(
        "per_factor_pairs"
    )
    if not isinstance(per_factor, list):
        raise RuntimeError("R581-LA per_factor_pairs is missing")
    by_factor = {
        str(row.get("factor_id")): row
        for row in per_factor
        if isinstance(row, dict)
    }
    references: dict[str, dict[str, Any]] = {}
    for factor_id in EXPECTED_PASSING_PAIRS:
        row = by_factor.get(factor_id)
        if row is None:
            raise RuntimeError(f"R581-LA reference row missing: {factor_id}")
        _assert_close(
            row.get("repaired_ic_diff"),
            EXPECTED_REFERENCE_IC_DIFFS[factor_id],
            tolerance=1e-8,
            label=f"R581-LA repaired_ic_diff {factor_id}",
        )
        _assert_close(
            row.get("repaired_perm_p"),
            EXPECTED_REFERENCE_PERM_P[factor_id],
            tolerance=1e-8,
            label=f"R581-LA repaired_perm_p {factor_id}",
        )
        references[factor_id] = {
            "source": "R581-LA",
            "repaired_ic_diff": float(row["repaired_ic_diff"]),
            "repaired_perm_p": float(row["repaired_perm_p"]),
            "repaired_n_low": int(row["repaired_n_low"]),
            "repaired_n_high": int(row["repaired_n_high"]),
            "direction": (
                "high_state_better"
                if float(row["repaired_ic_diff"]) > 0.0
                else "low_state_better"
            ),
        }
    return {
        "r577_protocol": {
            "research_id": r577["research_id"],
            "research_type": r577["research_type"],
            "conclusion": r577["conclusion"],
        },
        "r582_passing_set": {
            "threshold": float(repaired["threshold"]),
            "macro_p": float(repaired["macro_p"]),
            "macro_q": float(repaired["macro_q"]),
            "passing_pairs": list(EXPECTED_PASSING_PAIRS),
        },
        "directions": references,
    }


def scientific_design() -> dict[str, Any]:
    return {
        "question": (
            "Do the six m1_m2_scissors_chg_1m pairs that pass after the "
            "look-ahead repair survive R577's contiguous-block permutation "
            "confirmation gate on ext_data v4?"
        ),
        "hypothesis": (
            "At least the strongest repaired pairs retain the R581-LA direction "
            "and pass the frozen block-size-5 pair and macro FDR gates, making "
            "them eligible as confirmed-pair candidates."
        ),
        "source_research_ids": ["R576", "R577", "R581-LA", "R582"],
        "research_conformance_classification": RESEARCH_CONFORMANCE_CLASSIFICATION,
        "contract_type_note": (
            "The closed repository research contract calls this type "
            "statistical_screen; diagnostic_statistical_screen is the "
            "conformance classification used by R577."
        ),
        "macro_id": MACRO_ID,
        "macro_construction": (
            "R581-LA money_supply_frame(sort_before_shift=True): compute "
            "(m1-m2), set effective_date=month_date+45 days, sort by "
            "effective_date before shift(1), then join_asof backward to the "
            "v4 daily calendar with age<=60 days"
        ),
        "reference_pair_set": list(EXPECTED_PASSING_PAIRS),
        "direction_reference": (
            "R581-LA metrics.r576.per_factor_pairs[].repaired_ic_diff; positive "
            "means high_state_better and negative means low_state_better"
        ),
        "primary_test": (
            "R577 block_permutation_test on contiguous high/low macro-state "
            "blocks; block size 5; 1000 permutations; R577 deterministic pair "
            "seed function inherited"
        ),
        "sensitivity_tests": (
            "R577 block_permutation_test at block sizes 20 and 60; disclosure "
            "only and not used by the gate"
        ),
        "pair_fdr_policy": (
            "R577.stats_v2.bh_fdr_qvalues over exactly the six primary block "
            "permutation p-values in this round"
        ),
        "macro_fdr_policy": (
            "R577 macro aggregation within this round: macro_p=min(1, "
            "6*min(six primary p-values)); macro_q is BH over the single macro "
            "tested in this round and therefore equals macro_p"
        ),
        "selection_uses_recent": False,
        "block_sizes": {
            "primary": PRIMARY_BLOCK_SIZE,
            "sensitivity": list(SENSITIVITY_BLOCK_SIZES),
        },
        "gates": {
            "min_abs_ic_diff": MIN_ABS_IC_DIFF,
            "pair_fdr_q_max": MAX_FDR_Q,
            "macro_fdr_q_max": MAX_FDR_Q,
            "min_dates_per_state": MIN_DATES_PER_STATE,
            "permutations": PERMUTATIONS,
            "seed_basis": R577.SEED,
            "direction_must_match_r581_la": True,
            "recent_policy": "disclosure_only_not_used_for_selection",
            "insufficient_state_samples_rejects_pair": True,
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
                "reason": "Conditional IC reconfirmation produces no portfolio path",
            },
            "parameter_mc": {
                "required": False,
                "status": "not_applicable",
                "reason": "Block sizes, permutations, pair set, and gate are frozen",
            },
        },
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }


def _candidate_fields() -> dict[str, str]:
    return {
        factor_id: factor_id.removeprefix("ext_alt_hs300_")
        for factor_id in EXPECTED_PASSING_PAIRS
    }


def _load_candidate_frame(root: Path, ext_root: Path) -> pl.DataFrame:
    fields_by_factor = _candidate_fields()
    frame = _scan_timeseries_fields(ext_root, list(fields_by_factor.values()))
    return frame.rename(
        {field: factor_id for factor_id, field in fields_by_factor.items()}
    ).select(["symbol", "date", *EXPECTED_PASSING_PAIRS])


def _selection_window_comparison(
    v3: pl.DataFrame, v4: pl.DataFrame
) -> dict[str, Any]:
    joined = v3.join(v4, on=["symbol", "date"], how="full", suffix="_v4")
    selection = joined.filter(
        pl.col("date").is_between(R576.START, R576.VALIDATION_END)
    )
    selection_rows = selection.height
    per_factor: dict[str, dict[str, Any]] = {}
    for factor_id in EXPECTED_PASSING_PAIRS:
        left = pl.col(factor_id)
        right = pl.col(factor_id + "_v4")
        both = left.is_not_null() & right.is_not_null()
        row = selection.select(
            [
                (left.is_null() != right.is_null()).sum().alias("null_mismatches"),
                (both & ((left - right).abs() > 1e-12))
                .sum()
                .alias("value_mismatches"),
                pl.when(both)
                .then((left - right).abs())
                .otherwise(0.0)
                .max()
                .alias("max_abs_diff"),
            ]
        ).row(0)
        per_factor[factor_id] = {
            "null_mismatches": int(row[0]),
            "value_mismatches": int(row[1]),
            "max_abs_diff": round(float(row[2] or 0.0), 12),
        }
    all_dates = joined.height
    return {
        "selection_start": R576.START.isoformat(),
        "selection_end": R576.VALIDATION_END.isoformat(),
        "selection_rows_compared": selection_rows,
        "all_dates_rows_compared": all_dates,
        "per_factor_selection_window": per_factor,
        "selection_window_series_identical": all(
            row["null_mismatches"] == 0 and row["value_mismatches"] == 0
            for row in per_factor.values()
        ),
        "note": (
            "v3 is read only to isolate whether v4 data changes can explain "
            "permutation-p differences; R585 inference itself uses v4."
        ),
    }


def _coverage_ok(coverage: dict[str, Any]) -> bool:
    return (
        int(coverage["valid_dates_ge_30"]) >= R576.MINIMUM_VALID_DATES
        and float(coverage["median_cross_section"])
        >= R576.MINIMUM_CROSS_SECTION
    )


def _direction_match(reference_direction: str, ic_diff: float | None) -> bool:
    if ic_diff is None:
        return False
    if reference_direction == "high_state_better":
        return float(ic_diff) >= 0.0
    if reference_direction == "low_state_better":
        return float(ic_diff) <= 0.0
    return False


def _gate_reasons(
    *,
    pass_sample: bool,
    coverage_ok: bool,
    reference_direction: str,
    ic_diff: float | None,
    direction_match: bool,
    pair_q: float | None,
    macro_q: float | None,
) -> list[str]:
    reasons: list[str] = []
    if not pass_sample:
        reasons.append("insufficient_state_samples")
    if not coverage_ok:
        reasons.append("coverage_gate_failed")
    if (
        ic_diff is None
        or not direction_match
        or abs(float(ic_diff)) < MIN_ABS_IC_DIFF
        or reference_direction not in {"high_state_better", "low_state_better"}
    ):
        reasons.append("direction_or_effect_gate_failed")
    if pair_q is None or float(pair_q) > MAX_FDR_Q:
        reasons.append("pair_fdr_gate_failed")
    if macro_q is None or float(macro_q) > MAX_FDR_Q:
        reasons.append("macro_fdr_gate_failed")
    return reasons


def run_study(root: Path) -> dict[str, Any]:
    root = Path(root)
    reference = load_reference_data(root)
    v4_root = root / EXT_V4_ROOT.relative_to(ROOT)
    v3_root = root / EXT_V3_ROOT.relative_to(ROOT)

    panel = R576._load_panel(root)
    candidates_v4 = _load_candidate_frame(root, v4_root)
    panel = panel.join(candidates_v4, on=["symbol", "date"], how="left")
    coverage = {
        factor_id: R576._candidate_coverage(panel, factor_id)
        for factor_id in EXPECTED_PASSING_PAIRS
    }
    ic_series = {
        factor_id: R576._ic_series(panel, factor_id)
        for factor_id in EXPECTED_PASSING_PAIRS
    }

    grid = candidates_v4.select("date").unique().sort("date")
    money = R581_LA.money_supply_frame(sort_before_shift=True)
    repaired_macro = R581_LA.asof_to_daily(grid, money)
    states = R576.state_frame(
        repaired_macro,
        MACRO_ID,
        start=R576.START,
        train_end=R576.TRAIN_END,
    )
    if states.is_empty():
        raise RuntimeError("repaired m1_m2 state frame is empty")
    threshold = R576._threshold_for(states)
    _assert_close(
        threshold,
        EXPECTED_THRESHOLD,
        tolerance=1e-12,
        label="repaired m1_m2 threshold",
    )

    rows: list[dict[str, Any]] = []
    for factor_id in EXPECTED_PASSING_PAIRS:
        ref = reference["directions"][factor_id]
        primary = R577.block_permutation_test(
            ic_series[factor_id],
            states,
            block_size=PRIMARY_BLOCK_SIZE,
            permutations=PERMUTATIONS,
            seed=R577._pair_seed(MACRO_ID, factor_id, PRIMARY_BLOCK_SIZE),
        )
        sensitivity: dict[str, Any] = {}
        for block_size in SENSITIVITY_BLOCK_SIZES:
            sensitivity[str(block_size)] = R577.block_permutation_test(
                ic_series[factor_id],
                states,
                block_size=block_size,
                permutations=PERMUTATIONS,
                seed=R577._pair_seed(MACRO_ID, factor_id, block_size),
            )
        coverage_ok = _coverage_ok(coverage[factor_id])
        direction_match = _direction_match(
            str(ref["direction"]), primary.get("ic_diff")
        )
        rows.append(
            {
                "macro_id": MACRO_ID,
                "factor_id": factor_id,
                "reference_direction": str(ref["direction"]),
                "reference_ic_diff": float(ref["repaired_ic_diff"]),
                "reference_perm_p": float(ref["repaired_perm_p"]),
                "reference_perm_method": "R581-LA independent-label permutation (v3)",
                **primary,
                "sensitivity": sensitivity,
                "coverage": coverage[factor_id],
                "coverage_gate": coverage_ok,
                "valid_dates_gate": coverage_ok,
                "direction_match": direction_match,
                "insufficient_state_samples": not bool(primary["pass_sample"]),
            }
        )

    pair_qvalues = R577.stats_v2.bh_fdr_qvalues(
        [row["block_perm_p"] for row in rows]
    )
    for row, q_value in zip(rows, pair_qvalues, strict=True):
        row["_pair_q_raw"] = q_value
        row["block_pair_q"] = round(float(q_value), 8) if q_value is not None else None

    primary_ps = [
        float(row["block_perm_p"])
        for row in rows
        if row["block_perm_p"] is not None
    ]
    macro_p = min(1.0, len(primary_ps) * min(primary_ps)) if primary_ps else 1.0
    macro_q_value = R577.stats_v2.bh_fdr_qvalues([macro_p])[0]
    macro_q = float(macro_q_value)
    macro_summary = {
        "macro_id": MACRO_ID,
        "threshold": round(float(threshold), 6),
        "macro_p": round(macro_p, 8),
        "macro_q": round(macro_q, 8),
        "macro_p_source": "recomputed_current_round_block_permutation",
        "macro_p_formula": "min(1, n_tested_pairs * min(primary_block_p))",
        "macro_q_scope": "BH over the one macro tested in R585; equals macro_p",
        "tested_pairs_in_macro_p": len(primary_ps),
        "reference_r582_iid_macro_p": EXPECTED_R582_MACRO_P,
        "reference_r582_iid_macro_q": EXPECTED_R582_MACRO_Q,
    }

    for row in rows:
        reasons = _gate_reasons(
            pass_sample=bool(row["pass_sample"]),
            coverage_ok=bool(row["coverage_gate"]),
            reference_direction=str(row["reference_direction"]),
            ic_diff=row["ic_diff"],
            direction_match=bool(row["direction_match"]),
            pair_q=row["_pair_q_raw"],
            macro_q=macro_q_value,
        )
        row["block_macro_q"] = round(macro_q, 8)
        row["gate_reasons"] = reasons
        row["gate"] = R577.confirmation_gate(
            r576_direction=str(row["reference_direction"]),
            r577_ic_diff=row["ic_diff"],
            block_pair_q=row["_pair_q_raw"],
            block_macro_q=macro_q_value,
            coverage_ok=bool(row["coverage_gate"]),
            valid_dates_ok=bool(row["valid_dates_gate"]),
        )
        if row["gate"] and reasons:
            raise RuntimeError(f"gate/reason inconsistency for {row['factor_id']}")

    candidates_v3 = _load_candidate_frame(root, v3_root)
    data_version_comparison = _selection_window_comparison(candidates_v3, candidates_v4)

    reference_comparison = []
    for row in rows:
        ref_p = float(row["reference_perm_p"])
        block_p = row["block_perm_p"]
        reference_comparison.append(
            {
                "factor_id": row["factor_id"],
                "reference_repaired_ic_diff": row["reference_ic_diff"],
                "current_ic_diff": row["ic_diff"],
                "ic_diff_abs_delta": (
                    round(abs(float(row["ic_diff"]) - row["reference_ic_diff"]), 8)
                    if row["ic_diff"] is not None
                    else None
                ),
                "reference_perm_p": ref_p,
                "current_block_perm_p": block_p,
                "block_minus_reference_p": (
                    round(float(block_p) - ref_p, 8)
                    if block_p is not None
                    else None
                ),
                "block_over_reference_p_ratio": (
                    round(float(block_p) / ref_p, 6)
                    if block_p is not None and ref_p > 0.0
                    else None
                ),
                "reference_method": "independent-label permutation (v3)",
                "current_method": "contiguous block permutation (v4)",
            }
        )

    sensitivity_summary: dict[str, Any] = {}
    for block_size in SENSITIVITY_BLOCK_SIZES:
        direction_consistent = 0
        for row in rows:
            block = row["sensitivity"][str(block_size)]
            if _direction_match(str(row["reference_direction"]), block.get("ic_diff")):
                direction_consistent += 1
        sensitivity_summary[str(block_size)] = {
            "direction_consistent_count": direction_consistent,
            "note": "diagnostic only; not FDR-gated and not used by the gate",
        }

    receipt = build_standard_validation_receipt(
        {
            "status": "not_applicable",
            "reason": "Conditional IC reconfirmation produces no portfolio path",
        },
        {
            "status": "not_applicable",
            "reason": "Block sizes, permutations, pair set, and gate are frozen",
        },
        artifacts=[],
    )
    checked = check_standard_validation_constraints(
        receipt, research_type=RESEARCH_TYPE
    )
    if not checked["pass"]:
        raise RuntimeError(f"R585 standard validation failed: {checked['errors']}")

    for row in rows:
        row.pop("_pair_q_raw", None)
    candidate_pairs = [row["factor_id"] for row in rows if row["gate"]]
    rejected_pairs = [row["factor_id"] for row in rows if not row["gate"]]
    all_six_candidates = len(candidate_pairs) == len(EXPECTED_PASSING_PAIRS)
    recommendation = (
        "eligible_as_confirmed_pair_candidates_only"
        if all_six_candidates
        else "partial_candidate_set_only"
        if candidate_pairs
        else "no_candidate_after_block_reconfirmation"
    )
    hashes = source_result_hashes(root)
    known_limits = [
        "R585 tests only the six repaired m1_m2 pairs selected after the R582 look-ahead amendment; selection bias is inherited.",
        "R577A's 73 confirmed pairs and R578 are not modified; R585 outputs are candidate pairs only.",
        "R581-LA used independent-label permutation on v3, while R585 uses R577 contiguous-block permutation on v4; permutation p-values are not interchangeable.",
        "The repaired m1_m2 macro threshold is -0.3; high/low state labels remain persistent and only state blocks are shuffled.",
        "Block sizes 20 and 60 are diagnostic disclosure only and never participate in the gate.",
        "In the train+validation selection window, the six v3 and v4 factor series compared here are identical; observed v4 changes outside that window cannot affect R585.",
        "R582's iid macro_q was an across-macro BH value; R585's macro_q is over one macro and therefore equals its macro_p.",
        "No recent diagnostics are used for selection, and no portfolio return, order, leverage, active version, or production output is produced.",
    ]
    negative_knowledge = [
        f"{row['factor_id']} failed R585 gate: reasons={row['gate_reasons']}, "
        f"block_p={row['block_perm_p']}, pair_q={row['block_pair_q']}, "
        f"macro_q={row['block_macro_q']}, direction_match={row['direction_match']}"
        for row in rows
        if not row["gate"]
    ]
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "research_conformance_classification": RESEARCH_CONFORMANCE_CLASSIFICATION,
        "design": scientific_design(),
        "reference": reference,
        "source_result_hash_roles": hashes,
        "source_pairs": list(EXPECTED_PASSING_PAIRS),
        "pair_results": rows,
        "sensitivity_summary": sensitivity_summary,
        "macro_summary": macro_summary,
        "reference_comparison": reference_comparison,
        "data_version_comparison": data_version_comparison,
        "candidate_pairs": candidate_pairs,
        "rejected_pairs": rejected_pairs,
        "candidate_count": len(candidate_pairs),
        "rejected_count": len(rejected_pairs),
        "all_six_candidates": all_six_candidates,
        "recommendation": recommendation,
        "standard_validation": receipt,
        "conclusion": "admitted_for_research" if candidate_pairs else "rejected",
        "known_limits": known_limits,
        "negative_knowledge": negative_knowledge,
        "output_policy": scientific_design()["output_policy"],
    }


def render_markdown(payload: dict[str, Any]) -> str:
    macro = payload["macro_summary"]
    lines = [
        "# R585 — m1−m2 修复后 6 对新区块置换复测",
        "",
        "> 本项目研究合同类型为 `statistical_screen`；项目一致性分类为 "
        "`diagnostic_statistical_screen`，与 R577 一致。",
        "> 仅评估未来 `confirmed pairs` 候选，不修改 R577A 的 73 对，也不修改 R578。",
        "",
        "## 结论",
        "",
        f"- 输入 pair：{len(payload['source_pairs'])}",
        f"- 通过 gate：{payload['candidate_count']}",
        f"- 拒绝：{payload['rejected_count']}",
        f"- 建议状态：`{payload['recommendation']}`",
        "- 这只是候选资格证据，不是组合收益、交易结果或 R577A/R578 更新。",
        "",
        "## 6 对完整结果",
        "",
        "| 因子 | IC low | IC high | IC diff | primary p | p20 | p60 | pair q | macro q | direction | gate |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |",
    ]
    for row in payload["pair_results"]:
        lines.append(
            f"| `{row['factor_id']}` | {row['mean_ic_low']:+.6f} | "
            f"{row['mean_ic_high']:+.6f} | {row['ic_diff']:+.6f} | "
            f"{row['block_perm_p']:.8f} | "
            f"{row['sensitivity']['20']['block_perm_p']:.8f} | "
            f"{row['sensitivity']['60']['block_perm_p']:.8f} | "
            f"{row['block_pair_q']:.8f} | {row['block_macro_q']:.8f} | "
            f"`{row['reference_direction']}` / {str(row['direction_match']).lower()} | "
            f"**{'PASS' if row['gate'] else 'REJECT'}** |"
        )
    lines += [
        "",
        "状态样本：",
        "",
        "| 因子 | n dates | n low | n high | coverage gate | gate reasons |",
        "| --- | ---: | ---: | ---: | --- | --- |",
    ]
    for row in payload["pair_results"]:
        reasons = ", ".join(row["gate_reasons"]) if row["gate_reasons"] else "none"
        lines.append(
            f"| `{row['factor_id']}` | {row['n_dates']} | {row['n_low']} | "
            f"{row['n_high']} | {str(row['coverage_gate']).lower()} | `{reasons}` |"
        )
    lines += [
        "",
        "## 宏观层",
        "",
        f"- macro：`{macro['macro_id']}`",
        f"- threshold：{macro['threshold']}",
        f"- 本轮重算 macro p：{macro['macro_p']:.8f}",
        f"- 本轮 macro q：{macro['macro_q']:.8f}",
        f"- R582 v3/iid 参考 macro p/q：{macro['reference_r582_iid_macro_p']:.8f} / "
        f"{macro['reference_r582_iid_macro_q']:.8f}",
        "- `macro_p=min(1, 6×min(6 个 primary block p))`；本轮只检验 1 个 macro，"
        "因此 BH 后 `macro_q=macro_p`。",
        "",
        "## 与 R581-LA repaired permutation 对照",
        "",
        "| 因子 | R581-LA IC diff | R585 IC diff | R581-LA p | R585 block p | p 比值 |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in payload["reference_comparison"]:
        lines.append(
            f"| `{row['factor_id']}` | {row['reference_repaired_ic_diff']:+.6f} | "
            f"{row['current_ic_diff']:+.6f} | {row['reference_perm_p']:.8f} | "
            f"{row['current_block_perm_p']:.8f} | "
            f"{row['block_over_reference_p_ratio']:.3f}× |"
        )
    dv = payload["data_version_comparison"]
    lines += [
        "",
        "解释：R581-LA 使用独立标签置换；R585 使用 R577 的连续区块置换。"
        "p 值差异主要是检验方法差异，不是同一 p 值的 v3/v4 漂移。",
        "",
        "## v4 与 v3 的选择窗数据对照（诊断）",
        "",
        f"- 选择窗：{dv['selection_start']} 至 {dv['selection_end']}",
        f"- 比较行数：{dv['selection_rows_compared']}",
        f"- 6 列在选择窗内是否完全一致：{str(dv['selection_window_series_identical']).lower()}",
        "",
        "| 因子 | null mismatch | value mismatch | max abs diff |",
        "| --- | ---: | ---: | ---: |",
    ]
    for factor_id, row in dv["per_factor_selection_window"].items():
        lines.append(
            f"| `{factor_id}` | {row['null_mismatches']} | "
            f"{row['value_mismatches']} | {row['max_abs_diff']:.12f} |"
        )
    lines += [
        "",
        "v4 的修复差异在本轮 6 列的 train+validation 选择窗内未出现；"
        "选择窗外存在少量 recent 差异，但近期数据不参与本任务选择。",
        "",
        "## 边界与已知局限",
        "",
        *[f"- {item}" for item in payload["known_limits"]],
        "",
        "## 负知识",
        "",
        *(
            [f"- {item}" for item in payload["negative_knowledge"]]
            if payload["negative_knowledge"]
            else ["- 本轮 6 对均通过 gate，无拒绝对。"]
        ),
        "",
    ]
    return "\n".join(lines)


def freeze_preregistration(root: Path = ROOT) -> Path:
    root = Path(root)
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        raise FileExistsError(f"R585 preregistration already exists: {PREREG}")
    design = scientific_design()
    hashes = current_input_hashes(root)
    source_hashes = source_result_hashes(root)
    parameters = {
        **design,
        "source_result_hash_roles": source_hashes,
        "pair_count": len(EXPECTED_PASSING_PAIRS),
    }
    preregistration = ResearchPreregistration(
        schema_version=1,
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        question=design["question"],
        hypothesis=design["hypothesis"],
        study_scope="research_only",
        runner=RUNNER,
        runner_sha256=sha256(Path(__file__).resolve()),
        data_source=(
            "project_pit_prices_plus_alt_hs300_v4_with_repaired_money_supply"
        ),
        input_hashes=hashes,
        parameters=parameters,
        sample={
            "start": R576.START.isoformat(),
            "train_end": R576.TRAIN_END.isoformat(),
            "validation_start": R576.VALIDATION_START.isoformat(),
            "validation_end": R576.VALIDATION_END.isoformat(),
            "recent_start": R576.RECENT_START.isoformat(),
            "end": R576.END.isoformat(),
            "label_horizon": R576.HORIZON,
            "selection_uses_recent": False,
        },
        execution=ResearchExecutionContext(**design["execution"]),
        gates=design["gates"],
        falsification_checks=[
            "only_the_six_r582_repaired_pairs_are_tested",
            "r577_block_permutation_function_and_pair_gate_are_reused",
            "r577_bh_helper_is_used_for_pair_q_and_single_macro_q",
            "r581_la_repaired_direction_is_required",
            "v4_factor_panel_is_loaded_without_hardcoded_v3_fallback",
            "repaired_macro_sorts_before_shift_and_uses_age_le_60",
            "recent_period_is_not_used_for_selection",
            "no_portfolio_return_claim_and_no_r577a_or_r578_mutation",
        ],
        output_policy=ResearchOutputPolicy(**design["output_policy"]),
        created_at=datetime.now().astimezone(),
    )
    raw = (
        json.dumps(
            preregistration.model_dump(mode="json"),
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
        + "\n"
    ).encode("utf-8")
    write_immutable(PREREG, raw)
    return PREREG


def _verify_binding(root: Path = ROOT) -> str:
    root = Path(root)
    prereg_hash = verified_sidecar_hash(PREREG)
    prereg = ResearchPreregistration.model_validate_json(PREREG.read_bytes())
    if prereg.research_id != RESEARCH_ID or prereg.research_type != RESEARCH_TYPE:
        raise RuntimeError("R585 preregistration identity drifted")
    if prereg.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R585 runner hash no longer matches preregistration")
    if current_input_hashes(root) != prereg.input_hashes:
        raise RuntimeError("R585 input hashes no longer match preregistration")
    expected_sources = prereg.parameters.get("source_result_hash_roles")
    if expected_sources != source_result_hashes(root):
        raise RuntimeError("R585 source result hashes no longer match preregistration")
    return prereg_hash


def publish_result(payload: dict[str, Any], prereg_hash: str) -> dict[str, Any]:
    prereg = ResearchPreregistration.model_validate_json(PREREG.read_bytes())
    result = ResearchResultEnvelope(
        schema_version=1,
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        runner=RUNNER,
        runner_sha256=prereg.runner_sha256,
        preregistration_sha256=prereg_hash,
        generated_at=datetime.now().astimezone(),
        conclusion=payload["conclusion"],
        gate_results={
            "pass": payload["all_six_candidates"],
            "source_count": len(payload["source_pairs"]),
            "candidate_count": payload["candidate_count"],
            "rejected_count": payload["rejected_count"],
            "recommendation": payload["recommendation"],
            "research_conformance_classification": payload[
                "research_conformance_classification"
            ],
            "selection_uses_recent": False,
            "r577a_73_pairs_modified": False,
            "r578_modified": False,
        },
        metrics={
            key: value
            for key, value in payload.items()
            if key
            in {
                "schema_version",
                "research_conformance_classification",
                "design",
                "reference",
                "source_result_hash_roles",
                "source_pairs",
                "pair_results",
                "sensitivity_summary",
                "macro_summary",
                "reference_comparison",
                "data_version_comparison",
                "candidate_pairs",
                "rejected_pairs",
                "candidate_count",
                "rejected_count",
                "all_six_candidates",
                "recommendation",
                "standard_validation",
                "known_limits",
                "negative_knowledge",
                "output_policy",
            }
        },
        source_result_hashes=list(payload["source_result_hash_roles"].values()),
        formal_evidence=None,
        known_limits=payload["known_limits"],
        negative_knowledge=payload["negative_knowledge"],
        output_policy=ResearchOutputPolicy(**payload["output_policy"]),
    )
    return publish_research_artifacts(
        DATA,
        preregistration_path=PREREG,
        result=result,
        markdown=render_markdown(payload),
        operation="r585_m1m2_pair_reconfirmation_published",
    ).__dict__


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--freeze-preregistration", action="store_true")
    args = parser.parse_args()

    if args.preflight:
        print(
            json.dumps(
                {
                    "research_id": RESEARCH_ID,
                    "research_type": RESEARCH_TYPE,
                    "research_conformance_classification": (
                        RESEARCH_CONFORMANCE_CLASSIFICATION
                    ),
                    "design": scientific_design(),
                    "source_result_hashes": source_result_hashes(ROOT),
                    "input_hashes": current_input_hashes(ROOT),
                },
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
        )
        return 0
    if args.freeze_preregistration:
        path = freeze_preregistration(ROOT)
        print(json.dumps({"preregistration": relative(path)}))
        return 0
    if args.dry_run:
        payload = run_study(ROOT)
        print(
            json.dumps(
                {
                    "research_id": RESEARCH_ID,
                    "conclusion": payload["conclusion"],
                    "candidate_count": payload["candidate_count"],
                    "rejected_count": payload["rejected_count"],
                    "pair_results": payload["pair_results"],
                    "macro_summary": payload["macro_summary"],
                    "reference_comparison": payload["reference_comparison"],
                    "publication": "skipped",
                },
                ensure_ascii=False,
                indent=2,
                default=str,
                sort_keys=True,
            )
        )
        return 0

    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R585 result already exists; immutable publication")
    prereg_hash = _verify_binding(ROOT)
    payload = run_study(ROOT)
    published = publish_result(payload, prereg_hash)
    print(
        json.dumps(
            {
                "research_id": RESEARCH_ID,
                "conclusion": payload["conclusion"],
                "candidate_count": payload["candidate_count"],
                "rejected_count": payload["rejected_count"],
                "recommendation": payload["recommendation"],
                "macro_summary": payload["macro_summary"],
                "result": relative(Path(published["result_path"])),
                "result_sha256": published["result_sha256"],
                "markdown": relative(Path(published["markdown_path"])),
                "markdown_sha256": published["markdown_sha256"],
                "ledger_record_id": published["ledger_record_id"],
                "ledger_created": published["created"],
                "source_result_hashes": payload["source_result_hashes"]
                if "source_result_hashes" in payload
                else payload["source_result_hash_roles"],
            },
            ensure_ascii=False,
            indent=2,
            default=str,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
