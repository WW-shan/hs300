#!/usr/bin/env python3
"""R587C: corrected market-level conditioner IC prescreen.

R587A became invalid because its state construction passed a symbol x date
panel into R576.state_frame(), which expects one row per trading date.  This
runner keeps the macro frame date-level throughout:

    macro_daily (one row/date) -> R576.state_frame -> R577.block_permutation_test
    panel (symbol x date) -> R576._ic_series -> date-level rank IC

Only the ten v4 market-level conditioners not tested by R576's 27 macros and
not in R519's conditioner set are included.  R587A's three known hard-stale
macros are retained as diagnostic data-gap rows but can never become finalists.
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
RESEARCH_ID = "R587C"
RESEARCH_TYPE = "statistical_screen"
RUNNER = "scripts/research_r587c_market_conditioner_ic_prescreen.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r587c_market_conditioner_ic_prescreen_preregistration.json"
)

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r587c_market_conditioner_ic_prescreen_result.json"
MARKDOWN = RESEARCH / "r587c_market_conditioner_ic_prescreen_result.md"

V4_ID = "alt_hs300_v4_2026_12_04"
V4_ROOT = DATA / "ext_data" / V4_ID
V4_TIMESERIES = V4_ROOT / "timeseries"
R587A_RUNNER = ROOT / "scripts" / "research_r587a_untested_market_conditioners.py"
R576_RUNNER = ROOT / "scripts" / "research_r576_macro_conditional_ic.py"
R576_RESULT = RESEARCH / "r576_macro_conditional_ic_result.json"
R577_RUNNER = ROOT / "scripts" / "research_r577_macro_conditional_confirmation.py"
R577_RESULT = RESEARCH / "r577_macro_conditional_confirmation_result.json"
R581_RUNNER = ROOT / "scripts" / "research_r581_untested_factor_screen.py"
R578_RUNNER = ROOT / "scripts" / "research_r578_macro_gated_portfolio.py"
LIBRARY_MANIFEST = DATA / "factor_research" / "catalog" / "library_manifest_2026-12-03_v2.json"

START = date(2022, 5, 5)
TRAIN_END = date(2024, 12, 31)
VALIDATION_START = date(2025, 1, 1)
VALIDATION_END = date(2025, 10, 13)
RECENT_START = date(2025, 10, 14)
END = date(2026, 11, 5)
HORIZON = 5
PRIMARY_BLOCK_SIZE = 5
SENSITIVITY_BLOCK_SIZES = (20, 60)
PERMUTATIONS = 1000
SEED = 587003
MAX_FDR_Q = 0.20
MIN_ABS_IC_DIFF = 0.005
MIN_DATES_PER_STATE = 100
MINIMUM_VALID_DATES = 500
MINIMUM_CROSS_SECTION = 30

# Ten untouched market-level candidates: R587A's 13-macro list minus the three
# R519 conditioner fields (credit_spread_5y_low, equity_risk_premium,
# equity_risk_premium_chg3m).
MACROS = (
    "bond_mom_20d",
    "bond_tf_mom_20d",
    "etf_share_chg_1m",
    "etf_share_chg_3m",
    "hs300_turnover_z_ext2017",
    "hs300_turnover_chg_20d_ext2017",
    "margin_safety_chg_20d",
    "top30_amount_share_z",
    "turnover_hhi_z",
    "market_skew_60d_low",
)

EXCLUDED_R519_MACROS = (
    "credit_spread_5y_low",
    "equity_risk_premium",
    "equity_risk_premium_chg3m",
)

HARD_STALE_MACROS = (
    "margin_safety_chg_20d",
    "top30_amount_share_z",
    "turnover_hhi_z",
)

# R578's frozen factor directions.  These orient the target-factor IC before
# comparing the economically favorable conditioner state with the other state.
FACTOR_DIRECTIONS = {
    "ext_alt_hs300_dividend_yield": "high",
    "ext_alt_hs300_fund_holding_ratio_low": "high",
    "ext_alt_hs300_holder_top10_share_chg_qoq": "high",
    "ext_alt_hs300_holder_top10_share_chg_yoy": "high",
    "ext_alt_hs300_lhb_event_count_20d_low": "high",
    "ext_alt_hs300_lhb_inst_net_buy_ratio_20d": "high",
    "ext_alt_hs300_short_ratio_low": "high",
    "ext_alt_hs300_idio_vol_20d_low": "high",
    "ext_alt_hs300_idio_vol_40d_low": "high",
    "ext_alt_hs300_idio_vol_60d_low": "high",
    "ext_alt_hs300_vol_of_vol_20d_low": "high",
    "ext_alt_hs300_vol_of_vol_60d_low": "high",
    "ext_alt_hs300_cs_spread_60d": "low",
}

# Direction from the library manifest for the ten candidate macros.
MACRO_DIRECTIONS = {
    "bond_mom_20d": "low",
    "bond_tf_mom_20d": "low",
    "etf_share_chg_1m": "high",
    "etf_share_chg_3m": "high",
    "hs300_turnover_z_ext2017": "low",
    "hs300_turnover_chg_20d_ext2017": "low",
    "margin_safety_chg_20d": "high",
    "top30_amount_share_z": "low",
    "turnover_hhi_z": "low",
    "market_skew_60d_low": "high",
}

FACTOR_IDS = tuple(FACTOR_DIRECTIONS)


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


R587A = _load_module("research_r587a_untested_market_conditioners")
R576 = _load_module("research_r576_macro_conditional_ic")
R577 = _load_module("research_r577_macro_conditional_confirmation")
R581 = _load_module("research_r581_untested_factor_screen")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _tree_hash(root: Path) -> str:
    return R587A._tree_hash(root)


def verify_sidecar(path: Path) -> str:
    side = path.with_name(path.name + ".sha256")
    if not path.is_file() or not side.is_file():
        raise FileNotFoundError(path)
    parts = side.read_text(encoding="ascii").strip().split()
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
        "r587a_runner": R587A_RUNNER,
        "r576_runner": R576_RUNNER,
        "r576_result": R576_RESULT,
        "r577_runner": R577_RUNNER,
        "r577_result": R577_RESULT,
        "r581_runner": R581_RUNNER,
        "r578_runner": R578_RUNNER,
        "library_manifest": LIBRARY_MANIFEST,
    }


def _input_hashes() -> dict[str, str]:
    hashes = {name: sha256(path) for name, path in _input_paths().items()}
    hashes["v4_dataset"] = _tree_hash(V4_TIMESERIES)
    return hashes


def _load_v4_macro_daily(root: Path) -> tuple[pl.DataFrame, dict[str, Any]]:
    """Reuse R587A's loader, then keep only the ten R587C macros.

    R587A._load_v4_macro_daily() already aggregates all 13 R587A macros by
    date with first-non-null semantics and returns one row per date.  The
    excluded R519 macros are harmless in that source frame; they are simply
    not carried into R587C's state construction.
    """
    daily_all, evidence = R587A._load_v4_macro_daily(root)
    missing = set(MACROS) - set(daily_all.columns)
    if missing:
        raise ValueError(f"R587A macro loader missing R587C columns: {sorted(missing)}")
    daily = daily_all.select(["date", *MACROS]).sort("date")
    if daily.height != daily["date"].n_unique():
        raise RuntimeError("R587C macro frame is not one row per date")
    v4_rows = int(evidence.get("v4_rows") or 0)
    v4_dates = int(evidence.get("v4_dates") or 0)
    if v4_rows != v4_dates * 459:
        raise RuntimeError(
            f"v4 macro rows/date invariant failed: rows={v4_rows}, dates={v4_dates}"
        )
    if evidence.get("inconsistent_dates"):
        raise RuntimeError(f"v4 macro has multiple values per date: {evidence['inconsistent_dates']}")
    return daily, evidence


def _load_v4_factor_frame(root: Path) -> pl.DataFrame:
    frame = R587A._load_v4_factor_frame(root)
    missing = set(FACTOR_IDS) - set(frame.columns)
    if missing:
        raise ValueError(f"R587A factor loader missing R587C columns: {sorted(missing)}")
    return frame.select(["symbol", "date", *FACTOR_IDS])


def _build_panel(root: Path) -> tuple[pl.DataFrame, pl.DataFrame, dict[str, Any]]:
    """Build the stock panel and keep macro_daily date-level (never joined)."""
    membership = R581._load_membership(root)
    prices, price_evidence = R581.build_price_panel(membership)
    factors = _load_v4_factor_frame(root)
    panel = (
        prices.join(membership, on=["symbol", "date"], how="inner")
        .join(factors, on=["symbol", "date"], how="left")
        .sort(["date", "symbol"])
    )
    panel = panel.drop("forward_return_5d", strict=False)
    panel = R576.add_forward_return_label(panel, horizon=HORIZON, price_column="close")
    panel = R576.assign_research_window(panel, R576._window())
    macro_daily, macro_evidence = _load_v4_macro_daily(root)
    return panel, macro_daily, {
        "price_panel": price_evidence,
        "macro_daily": macro_evidence,
        "macro_daily_rows": int(macro_daily.height),
        "macro_daily_dates": int(macro_daily["date"].n_unique()),
    }


def _macro_coverage(macro_daily: pl.DataFrame, macro_id: str) -> dict[str, Any]:
    valid = (
        macro_daily.select("date", pl.col(macro_id).alias("value"))
        .filter(pl.col("value").is_not_null())
        .sort("date")
    )
    last = valid["date"].max() if valid.height else None
    first = valid["date"].min() if valid.height else None
    return {
        "valid_dates": int(valid.height),
        "first_valid_date": str(first) if first is not None else None,
        "last_valid_date": str(last) if last is not None else None,
        "covers_end": bool(last is not None and last >= END),
        "hard_stale": bool(last is None or last < END),
    }


def _expected_direction(factor_id: str, macro_id: str) -> str:
    """R576 convention: expected sign of raw IC(high) - IC(low).

    directional_ic = factor_sign * raw_ic.  If the conditioner direction is
    high, the favorable state is high; if low, the favorable state is low.
    """
    factor_sign = 1 if FACTOR_DIRECTIONS[factor_id] == "high" else -1
    macro_fav_sign = 1 if MACRO_DIRECTIONS[macro_id] == "high" else -1
    return "high_state_better" if factor_sign * macro_fav_sign > 0 else "low_state_better"


def _pair_seed(macro_id: str, factor_id: str, block_size: int) -> int:
    raw = f"{RESEARCH_ID}|{macro_id}|{factor_id}|{block_size}".encode()
    return SEED + int(hashlib.sha256(raw).hexdigest()[:8], 16)


def _assert_manifest_directions() -> None:
    payload = json.loads(LIBRARY_MANIFEST.read_text(encoding="utf-8"))
    records = {str(row["factor_id"]): row.get("direction") for row in payload["records"]}
    for macro_id, direction in MACRO_DIRECTIONS.items():
        factor_id = f"ext_alt_hs300_{macro_id}"
        observed = records.get(factor_id)
        if observed != direction:
            raise RuntimeError(
                f"direction drift for {macro_id}: manifest={observed!r}, expected={direction!r}"
            )


def scientific_design() -> dict[str, Any]:
    return {
        "question": (
            "Do the ten v4 market-level conditioners not tested by R576's 27 "
            "macros and not in R519's conditioner set separate R576 factor IC "
            "high/low states on a corrected date-level panel?"
        ),
        "hypothesis": (
            "Some of the ten untested v4 market-level conditioners produce "
            "direction-consistent conditional IC differences that survive "
            "R577 contiguous-block permutation and pair/macro BH-FDR <= 0.20."
        ),
        "research_type": RESEARCH_TYPE,
        "factor_ids": list(FACTOR_IDS),
        "macros": list(MACROS),
        "excluded_r519_macros": list(EXCLUDED_R519_MACROS),
        "hard_stale_macros": list(HARD_STALE_MACROS),
        "pair_count": len(FACTOR_IDS) * len(MACROS),
        "macro_count": len(MACROS),
        "data_source": {
            "dataset_id": V4_ID,
            "path": str(V4_ROOT.relative_to(ROOT)),
            "value_column_count": 111,
            "macro_aggregation": "R587A._load_v4_macro_daily: first non-null, one row per date",
            "price_panel": "R581.build_price_panel + r526 membership + R576 label/window",
        },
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
            "state_rule": (
                "macro_daily (one row/date) shifted one trading session; "
                "training-window median split into low/high"
            ),
            "primary_test": "R577.block_permutation_test contiguous block permutation",
            "block_sizes": {
                "primary": PRIMARY_BLOCK_SIZE,
                "sensitivity": list(SENSITIVITY_BLOCK_SIZES),
            },
            "permutations": PERMUTATIONS,
            "seed": SEED,
            "pair_seed": (
                "sha256(R587C|macro|factor|block_size)[:8] + SEED"
            ),
            "pair_count": len(FACTOR_IDS) * len(MACROS),
            "multiple_testing": {
                "pair_bh": "BH over 130 macro x factor block permutation p-values",
                "macro_p": "min(1, 13 * min(pair_p within macro))",
                "macro_bh": "BH over 10 macro p-values",
            },
            "gate": {
                "min_abs_ic_diff": MIN_ABS_IC_DIFF,
                "pair_fdr_q_max": MAX_FDR_Q,
                "macro_fdr_q_max": MAX_FDR_Q,
                "n_low_min": MIN_DATES_PER_STATE,
                "n_high_min": MIN_DATES_PER_STATE,
                "coverage_valid_dates_ge_30": MINIMUM_VALID_DATES,
                "median_cross_section_min": MINIMUM_CROSS_SECTION,
                "direction": "expected R576 high_state_better/low_state_better from factor x macro direction",
                "hard_stale_policy": "data_gap diagnostic only; never a finalist",
            },
            "recent_policy": "disclosure only; never used for selection",
        },
        "directions": {
            "factor_directions": dict(FACTOR_DIRECTIONS),
            "macro_directions": dict(MACRO_DIRECTIONS),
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
                "reason": "state definitions, candidate set, block sizes and permutations are frozen",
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
        "data_source": f"project_data_{V4_ID}_with_repaired_r581_panel",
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
            "state_frame receives date-level macro_daily only; symbol x date panel is never passed to it",
            "macro_daily has exactly one row per date and 459 rows per v4 partition",
            "R576's 27 macros are not re-tested; R519's three conditioners are excluded",
            "exactly 10 macros x 13 R576 factors = 130 pairs",
            "block permutation primary 5, sensitivity 20/60 diagnostic only",
            "pair BH over fixed 130 pairs; macro BH over fixed 10 macros",
            "hard-stale macros are data_gap diagnostic rows and never finalists",
            "recent is disclosure only and not used for selection",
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
    prereg = json.loads(PREREG.read_text())
    if prereg["runner_sha256"] != sha256(Path(__file__).resolve()):
        raise RuntimeError("R587C runner hash changed")
    for name, expected in _input_hashes().items():
        if prereg["input_hashes"].get(name) != expected:
            raise RuntimeError(f"R587C input changed: {name}")
    if set(prereg["parameters"]["macros"]) != set(MACROS):
        raise RuntimeError("R587C macro set changed")
    if set(prereg["parameters"]["factor_ids"]) != set(FACTOR_IDS):
        raise RuntimeError("R587C factor set changed")
    if int(prereg["parameters"]["pair_count"]) != len(FACTOR_IDS) * len(MACROS):
        raise RuntimeError("R587C pair count changed")
    return prereg_hash


def _candidate_coverage(panel: pl.DataFrame, factor_id: str) -> dict[str, Any]:
    return R576._candidate_coverage(panel, factor_id)


def _ic_series(panel: pl.DataFrame, factor_id: str) -> pl.DataFrame:
    return R576._ic_series(panel, factor_id)


def _macro_summary(
    macro_id: str,
    pairs: list[dict[str, Any]],
    coverage: dict[str, Any],
    macro_p: float,
    macro_q: float | None,
    data_gap: bool,
) -> dict[str, Any]:
    tested = [row for row in pairs if row["block_perm_p"] is not None]
    best = min(tested, key=lambda row: row["block_perm_p"], default=None)
    passing = [row["factor_id"] for row in pairs if row["pass_gate"] and not row["data_gap"]]
    return {
        "macro_id": macro_id,
        "status": "data_gap" if data_gap else "tested",
        "data_gap": data_gap,
        "last_valid_date": coverage["last_valid_date"],
        "first_valid_date": coverage["first_valid_date"],
        "valid_dates": coverage["valid_dates"],
        "covers_end": coverage["covers_end"],
        "macro_p": round(float(macro_p), 8),
        "macro_q": round(float(macro_q), 8) if macro_q is not None else None,
        "best_candidate": best["factor_id"] if best else None,
        "best_pair_p": best["block_perm_p"] if best else None,
        "passing_pairs": passing,
    }


def run_study(root: Path = ROOT) -> dict[str, Any]:
    prereg_hash = _verify_binding(root)
    _assert_manifest_directions()
    panel, macro_daily, evidence = _build_panel(root)
    candidate_coverage = {fid: _candidate_coverage(panel, fid) for fid in FACTOR_IDS}
    ic_series = {fid: _ic_series(panel, fid) for fid in FACTOR_IDS}

    macro_coverage = {macro_id: _macro_coverage(macro_daily, macro_id) for macro_id in MACROS}
    actual_data_gaps = {macro_id for macro_id, row in macro_coverage.items() if row["hard_stale"]}
    if actual_data_gaps != set(HARD_STALE_MACROS):
        raise RuntimeError(
            "R587C hard-stale macro set changed: "
            f"observed={sorted(actual_data_gaps)}, expected={sorted(HARD_STALE_MACROS)}"
        )

    macro_states: dict[str, pl.DataFrame] = {}
    for macro_id in MACROS:
        # IMPORTANT: macro_daily is one row per date.  Never pass panel here.
        states = R576.state_frame(
            macro_daily,
            macro_id,
            start=START,
            train_end=TRAIN_END,
            minimum_dates=MIN_DATES_PER_STATE,
        )
        if states.is_empty():
            raise RuntimeError(f"R587C macro state unavailable: {macro_id}")
        if states.height != states["date"].n_unique():
            raise RuntimeError(f"R587C state frame is not one row per date: {macro_id}")
        macro_states[macro_id] = states

    pair_rows: list[dict[str, Any]] = []
    for factor_id in FACTOR_IDS:
        coverage = candidate_coverage[factor_id]
        coverage_ok = (
            int(coverage["valid_dates_ge_30"]) >= MINIMUM_VALID_DATES
            and float(coverage["median_cross_section"]) >= MINIMUM_CROSS_SECTION
        )
        for macro_id in MACROS:
            primary = R577.block_permutation_test(
                ic_series[factor_id],
                macro_states[macro_id],
                block_size=PRIMARY_BLOCK_SIZE,
                permutations=PERMUTATIONS,
                seed=_pair_seed(macro_id, factor_id, PRIMARY_BLOCK_SIZE),
            )
            sensitivity = {
                str(block_size): R577.block_permutation_test(
                    ic_series[factor_id],
                    macro_states[macro_id],
                    block_size=block_size,
                    permutations=PERMUTATIONS,
                    seed=_pair_seed(macro_id, factor_id, block_size),
                )
                for block_size in SENSITIVITY_BLOCK_SIZES
            }
            data_gap = macro_id in actual_data_gaps
            expected_direction = _expected_direction(factor_id, macro_id)
            factor_sign = 1 if FACTOR_DIRECTIONS[factor_id] == "high" else -1
            directional_diff = (
                round(factor_sign * float(primary["ic_diff"]), 8)
                if primary["ic_diff"] is not None
                else None
            )
            row = {
                "macro_id": macro_id,
                "factor_id": factor_id,
                "status": "data_gap" if data_gap else "tested",
                "data_gap": data_gap,
                "expected_direction": expected_direction,
                "factor_direction": FACTOR_DIRECTIONS[factor_id],
                "macro_direction": MACRO_DIRECTIONS[macro_id],
                "directional_ic_diff": directional_diff,
                "coverage": coverage,
                "coverage_gate": coverage_ok,
                "valid_dates_gate": coverage_ok,
                **primary,
                "sensitivity": sensitivity,
            }
            pair_rows.append(row)

    # Fixed 10 x 13 = 130 pair BH family.  A missing permutation p (sample
    # gate failure) enters the BH family as p=1.0 but remains None in the row.
    pair_bh_inputs = [
        row["block_perm_p"] if row["block_perm_p"] is not None else 1.0
        for row in pair_rows
    ]
    pair_q_values = stats_v2.bh_fdr_qvalues(pair_bh_inputs)
    for row, q in zip(pair_rows, pair_q_values, strict=True):
        row["block_pair_q"] = q

    macro_p: dict[str, float] = {}
    for macro_id in MACROS:
        ps = [
            row["block_perm_p"] if row["block_perm_p"] is not None else 1.0
            for row in pair_rows
            if row["macro_id"] == macro_id
        ]
        macro_p[macro_id] = (
            min(1.0, float(len(FACTOR_IDS)) * float(min(ps))) if ps else 1.0
        )
    macro_q_values = stats_v2.bh_fdr_qvalues([macro_p[macro_id] for macro_id in MACROS])
    macro_q = {
        macro_id: float(q) if q is not None else None
        for macro_id, q in zip(MACROS, macro_q_values, strict=True)
    }

    for row in pair_rows:
        row["block_macro_q"] = macro_q.get(row["macro_id"])
        row["n_gate"] = bool(
            row["n_low"] >= MIN_DATES_PER_STATE
            and row["n_high"] >= MIN_DATES_PER_STATE
        )
        row["pass_gate"] = bool(
            not row["data_gap"]
            and R577.confirmation_gate(
                r576_direction=row["expected_direction"],
                r577_ic_diff=row.get("ic_diff"),
                block_pair_q=row.get("block_pair_q"),
                block_macro_q=row.get("block_macro_q"),
                coverage_ok=bool(row["coverage_gate"]),
                valid_dates_ok=bool(row["valid_dates_gate"]),
            )
            and row["n_gate"]
        )

    finalists = [row for row in pair_rows if row["pass_gate"]]
    rejected = [row for row in pair_rows if not row["pass_gate"] and not row["data_gap"]]
    data_gap_pairs = [row for row in pair_rows if row["data_gap"]]

    macro_summary = {}
    for macro_id in MACROS:
        pairs = [row for row in pair_rows if row["macro_id"] == macro_id]
        macro_summary[macro_id] = _macro_summary(
            macro_id,
            pairs,
            macro_coverage[macro_id],
            macro_p[macro_id],
            macro_q.get(macro_id),
            macro_id in actual_data_gaps,
        )

    if finalists:
        conclusion = "admitted_for_research"
    elif data_gap_pairs and len(data_gap_pairs) == len(pair_rows):
        conclusion = "data_gap"
    else:
        conclusion = "rejected"

    receipt = build_standard_validation_receipt(
        {"status": "not_applicable", "reason": "conditional IC prescreen produces no portfolio path"},
        {"status": "not_applicable", "reason": "state definitions and candidate set frozen"},
        artifacts=[],
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"R587C standard validation failed: {checked['errors']}")

    negative_knowledge = [
        (
            f"{row['macro_id']} x {row['factor_id']} failed/non-admitted "
            f"(status={row['status']}, ic_diff={row.get('ic_diff')}, "
            f"block_p={row.get('block_perm_p')}, pair_q={row.get('block_pair_q')})"
        )
        for row in rejected
    ]

    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "design": scientific_design(),
        "candidates": candidate_coverage,
        "pair_results": pair_rows,
        "macro_summary": macro_summary,
        "data_gaps": [macro_summary[macro_id] for macro_id in HARD_STALE_MACROS],
        "finalists": finalists,
        "confirmed_count": len(finalists),
        "rejected_count": len(rejected),
        "data_gap_count": len(actual_data_gaps),
        "data_gap_pair_count": len(data_gap_pairs),
        "pair_count": len(pair_rows),
        "macro_count": len(MACROS),
        "conclusion": conclusion,
        "panel_evidence": evidence,
        "standard_validation": receipt,
        "negative_knowledge": negative_knowledge,
        "known_limits": [
            "Conditional IC prescreen is not a portfolio backtest or trading recommendation.",
            "The target factor panel reuses R576's 13 candidates and R578 directions; it is not an independent OOS sample.",
            "R581 price panel still carries the documented PIT survivorship limitation (median effective cross-section ~248/300).",
            "Three hard-stale macros (margin_safety_chg_20d, top30_amount_share_z, turnover_hhi_z) are diagnostic data_gap rows only.",
            "Monthly/step conditioners have fewer effective updates than daily conditioners; block permutation mitigates but does not eliminate serial dependence.",
            "Five-day forward returns overlap; the permutation test measures state-label association, not Newey-West significance.",
            "Recent diagnostics are disclosure-only and never used for selection.",
            "No active version, orders, leverage, or production enablement is produced.",
        ],
        "output_policy": scientific_design()["output_policy"],
    }


def render_markdown(payload: dict[str, Any]) -> str:
    lines = [
        "# R587C 市场级 conditioner 条件 IC 预审（修正版）",
        "",
        f"> research_type=`{RESEARCH_TYPE}`；仅统计筛选，不是组合收益。",
        "",
        "## 结论",
        "",
        f"- 结论：`{payload['conclusion']}`",
        f"- pair：{payload['pair_count']}（10 macro × 13 factor）",
        f"- confirmed：{payload['confirmed_count']}；rejected：{payload['rejected_count']}；"
        f"data_gap macros：{payload['data_gap_count']}；data_gap pairs：{payload['data_gap_pair_count']}",
        "",
        "## Macro 摘要",
        "",
        "| macro | status | last valid | covers END | macro p | macro q | 最佳候选 | 最佳 p | 入选 pair |",
        "| --- | --- | --- | --- | ---: | ---: | --- | ---: | --- |",
    ]
    for macro_id in MACROS:
        row = payload["macro_summary"][macro_id]
        lines.append(
            f"| `{macro_id}` | {row['status']} | {row['last_valid_date']} | "
            f"{row['covers_end']} | {row['macro_p']} | {row['macro_q']} | "
            f"`{row['best_candidate']}` | {row['best_pair_p']} | "
            f"{', '.join(row['passing_pairs']) if row['passing_pairs'] else '—'} |"
        )
    lines += ["", "## Confirmed pairs", ""]
    if payload["finalists"]:
        lines += [
            "| macro | factor | expected direction | raw IC diff(high-low) | directional IC diff | block p | pair q | macro q |",
            "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |",
        ]
        for row in payload["finalists"]:
            lines.append(
                f"| `{row['macro_id']}` | `{row['factor_id']}` | {row['expected_direction']} | "
                f"{row['ic_diff']:+.6f} | {row['directional_ic_diff']:+.6f} | "
                f"{row['block_perm_p']:.6f} | {row['block_pair_q']:.6f} | {row['block_macro_q']:.6f} |"
            )
    else:
        lines.append("本轮没有 pair 通过方向、block permutation、pair BH 与 macro BH 门禁。")
    lines += ["", "## Data gaps", ""]
    for row in payload["data_gaps"]:
        lines.append(
            f"- `{row['macro_id']}`：last non-null `{row['last_valid_date']}` < END `{END.isoformat()}`；"
            f"仅诊断，不进入 finalist。"
        )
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
                "macro_count": payload["macro_count"],
                "confirmed_count": payload["confirmed_count"],
                "rejected_count": payload["rejected_count"],
                "data_gap_count": payload["data_gap_count"],
                "data_gap_pair_count": payload["data_gap_pair_count"],
                "finalists": payload["finalists"],
                "macro_summary": payload["macro_summary"],
                "selection_uses_recent": False,
                "protocol": payload["design"]["protocol"],
            },
            "metrics": {
                "design": payload["design"],
                "candidates": payload["candidates"],
                "pair_results": payload["pair_results"],
                "macro_summary": payload["macro_summary"],
                "data_gaps": payload["data_gaps"],
                "panel_evidence": payload["panel_evidence"],
                "standard_validation": payload["standard_validation"],
                "output_policy": payload["output_policy"],
                "known_limits": payload["known_limits"],
            },
            "source_result_hashes": [
                sha256(R587A_RUNNER),
                sha256(R576_RESULT),
                sha256(R577_RESULT),
                _tree_hash(V4_TIMESERIES),
            ],
            "formal_evidence": None,
            "known_limits": payload["known_limits"],
            "negative_knowledge": payload["negative_knowledge"],
            "output_policy": payload["output_policy"],
        }
    )
    published = publish_research_artifacts(
        DATA,
        preregistration_path=PREREG,
        result=result,
        markdown=render_markdown(payload),
        operation="r587c_market_conditioner_ic_prescreen_published",
    )
    return published.__dict__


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
        raise FileExistsError("R587C result already exists")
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
                "macro_summary": {
                    macro_id: {
                        "macro_p": row["macro_p"],
                        "macro_q": row["macro_q"],
                        "status": row["status"],
                    }
                    for macro_id, row in payload["macro_summary"].items()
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
