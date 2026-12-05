#!/usr/bin/env python3
"""R588: R577A 73-pair recent-window extension retest on v4 through 2026-12-02.

This is a replication of the frozen R577A 73-pair set on an extended recent
window.  The selection windows (train/validation) are unchanged; the extended
window starts at R576's recent_start and ends at 2026-12-02.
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

RESEARCH_ID = "R588"
RESEARCH_TYPE = "statistical_screen"
RUNNER = "scripts/research_r588_r577a_window_extension_retest.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r588_r577a_window_extension_retest_preregistration.json"
)

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r588_r577a_window_extension_retest_result.json"
MARKDOWN = RESEARCH / "r588_r577a_window_extension_retest_result.md"

V4_ID = "alt_hs300_v4_2026_12_04"
V4_ROOT = DATA / "ext_data" / V4_ID
V4_TIMESERIES = V4_ROOT / "timeseries"
MEMBERSHIP = RESEARCH / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet"
CURRENT_MEMBERS = DATA / "hs300" / "current_members.json"
KLINE = DATA / "kline_daily_enriched"

R577A_RESULT = RESEARCH / "r577a_pair_level_gate_amendment_result.json"
R577A_PREREG = RESEARCH / "r577a_pair_level_gate_amendment_preregistration.json"
R577A_RUNNER = ROOT / "scripts" / "research_r577a_pair_level_gate_amendment.py"
R577_RUNNER = ROOT / "scripts" / "research_r577_macro_conditional_confirmation.py"
R576_RUNNER = ROOT / "scripts" / "research_r576_macro_conditional_ic.py"
R576_RESULT = RESEARCH / "r576_macro_conditional_ic_result.json"
R581_RUNNER = ROOT / "scripts" / "research_r581_untested_factor_screen.py"
R587A_RUNNER = ROOT / "scripts" / "research_r587a_untested_market_conditioners.py"
R587C_RUNNER = ROOT / "scripts" / "research_r587c_market_conditioner_ic_prescreen.py"

ORIGINAL_END = date(2026, 11, 5)
EXTENDED_END = date(2026, 12, 2)
RECENT_START = date(2025, 10, 14)
TRAIN_END = date(2024, 12, 31)
VALIDATION_START = date(2025, 1, 1)
VALIDATION_END = date(2025, 10, 13)
HORIZON = 5
PRIMARY_BLOCK_SIZE = 5
PERMUTATIONS = 1000
SEED = 588001
MIN_DATES_PER_STATE = 100
MINIMUM_VALID_DATES = 500
MINIMUM_CROSS_SECTION = 30
MAX_FDR_Q = 0.20
MIN_ABS_IC_DIFF = 0.005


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
R577 = _load_module("research_r577_macro_conditional_confirmation")
R581 = _load_module("research_r581_untested_factor_screen")
R587A = _load_module("research_r587a_untested_market_conditioners")
R587C = _load_module("research_r587c_market_conditioner_ic_prescreen")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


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


def _load_confirmed_pairs() -> list[dict[str, Any]]:
    payload = json.loads(R577A_RESULT.read_text(encoding="utf-8"))
    pairs = (payload.get("metrics") or {}).get("confirmed_finalists")
    if not isinstance(pairs, list) or len(pairs) != 73:
        raise RuntimeError("R577A confirmed_finalists is not the frozen 73-pair set")
    normalized = [
        {
            "macro_id": str(row["macro_id"]),
            "factor_id": str(row["factor_id"]),
            "direction": str(row["direction"]),
            "source_ic_diff": row.get("r577_ic_diff"),
            "source_perm_p": row.get("block_perm_p"),
        }
        for row in pairs
    ]
    normalized.sort(key=lambda row: (row["macro_id"], row["factor_id"]))
    macros = sorted({row["macro_id"] for row in normalized})
    factors = sorted({row["factor_id"] for row in normalized})
    if len(macros) != 18 or len(factors) != 13:
        raise RuntimeError(f"R577A pair set changed: macros={len(macros)}, factors={len(factors)}")
    return normalized


CONFIRMED_PAIRS = _load_confirmed_pairs()
MACRO_IDS = tuple(sorted({row["macro_id"] for row in CONFIRMED_PAIRS}))
FACTOR_IDS = tuple(sorted({row["factor_id"] for row in CONFIRMED_PAIRS}))
PAIR_SET_SHA256 = hashlib.sha256(
    json.dumps(CONFIRMED_PAIRS, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
).hexdigest()


def _input_paths() -> dict[str, Path]:
    return {
        "r577a_preregistration": R577A_PREREG,
        "r577a_result": R577A_RESULT,
        "r577a_runner": R577A_RUNNER,
        "r577_runner": R577_RUNNER,
        "r576_runner": R576_RUNNER,
        "r576_result": R576_RESULT,
        "r581_runner": R581_RUNNER,
        "r587a_runner": R587A_RUNNER,
        "r587c_runner": R587C_RUNNER,
        "membership": MEMBERSHIP,
        "current_members": CURRENT_MEMBERS,
    }


def _input_hashes() -> dict[str, str]:
    payload = {name: sha256(path) for name, path in _input_paths().items()}
    payload["v4_config"] = sha256(V4_ROOT / "config.json")
    payload["v4_timeseries"] = _tree_hash(V4_TIMESERIES)
    payload["kline_daily_enriched"] = _tree_hash(KLINE)
    return payload


def _pair_seed(macro_id: str, factor_id: str, block_size: int) -> int:
    raw = f"{RESEARCH_ID}|{macro_id}|{factor_id}|{block_size}".encode()
    return SEED + int(hashlib.sha256(raw).hexdigest()[:8], 16)


class _PatchedEnd:
    """Temporarily extend module END globals without modifying source files."""

    def __enter__(self) -> None:
        self._old = (R581.END, R576.END, R587C.END)
        R581.END = EXTENDED_END
        R576.END = EXTENDED_END
        R587C.END = EXTENDED_END

    def __exit__(self, *exc: Any) -> None:
        R581.END, R576.END, R587C.END = self._old


class _WidenedMacroSet:
    """Temporarily widen R587C/R587A macro sets for the 18 R577A macros."""

    def __enter__(self) -> None:
        self._old = (R587A.MACROS, R587C.MACROS)
        R587A.MACROS = MACRO_IDS
        R587C.MACROS = MACRO_IDS

    def __exit__(self, *exc: Any) -> None:
        R587A.MACROS, R587C.MACROS = self._old


def _load_extended_membership() -> tuple[pl.DataFrame, dict[str, Any]]:
    """Extend the frozen r526 window with the current membership for recent-only dates.

    The r526 PIT bundle ends at 2026-11-05.  The only available membership source
    for 2026-11-06..2026-12-02 is data/hs300/current_members.json (as_of 2026-12-04).
    This is a recent-window diagnostic extension, not PIT membership; the limitation
    is recorded in the result and must never be used for selection.
    """
    base = R581._load_membership(ROOT).select("date", "symbol")
    current = json.loads(CURRENT_MEMBERS.read_text(encoding="utf-8"))
    if current.get("count") != 300 or current.get("as_of") != "2026-12-04":
        raise RuntimeError("current_members.json does not match the frozen R588 extension source")
    symbols = [str(row["symbol"]) for row in current["members"]]
    if len(symbols) != 300:
        raise RuntimeError("current_members.json must contain exactly 300 symbols")
    path_dates = [
        date.fromisoformat(path.parent.name.removeprefix("date="))
        for path in R581._partition_paths()
        if ORIGINAL_END < date.fromisoformat(path.parent.name.removeprefix("date=")) <= EXTENDED_END
    ]
    extension_dates = sorted(set(path_dates))
    if not extension_dates:
        raise RuntimeError("no price partitions exist after the original END")
    extension = (
        pl.DataFrame({"date": extension_dates})
        .join(pl.DataFrame({"symbol": symbols}), how="cross")
        .select("date", "symbol")
    )
    combined = pl.concat([base, extension], how="vertical").unique().sort(["date", "symbol"])
    counts = combined.group_by("date").len()["len"].unique().to_list()
    if counts != [300]:
        raise RuntimeError(f"extended membership is not 300 per date: {counts}")
    return combined, {
        "base_membership_end": str(R581._load_membership(ROOT).select(pl.col("date").max()).item()),
        "extension_start": str(extension_dates[0]),
        "extension_end": str(extension_dates[-1]),
        "extension_sessions": len(extension_dates),
        "extension_symbol_count": len(symbols),
        "extension_source": "data/hs300/current_members.json",
        "extension_source_as_of": current.get("as_of"),
        "extension_is_pit": False,
        "extension_limitation": (
            "Recent-only membership extension uses the current 300-member list; "
            "it is lookahead-contaminated and is not used for selection."
        ),
    }


class _PatchedMembership:
    def __init__(self, membership: pl.DataFrame) -> None:
        self.membership = membership
        self._old = None

    def __enter__(self) -> None:
        self._old = R581._load_membership
        R581._load_membership = lambda root: self.membership

    def __exit__(self, *exc: Any) -> None:
        R581._load_membership = self._old


def _build_extended_panel() -> tuple[pl.DataFrame, pl.DataFrame, dict[str, Any]]:
    extended_membership, membership_evidence = _load_extended_membership()
    with _PatchedEnd(), _WidenedMacroSet(), _PatchedMembership(extended_membership):
        panel, macro_daily, evidence = R587C._build_panel(ROOT)
    if panel["date"].max() != EXTENDED_END:
        raise RuntimeError(f"R588 panel does not extend to {EXTENDED_END}: {panel['date'].max()}")
    if macro_daily.height != macro_daily["date"].n_unique():
        raise RuntimeError("R588 macro_daily is not one row per date")
    evidence = dict(evidence)
    evidence["r588_end"] = str(EXTENDED_END)
    evidence["r587c_reused"] = True
    evidence["macro_ids"] = list(MACRO_IDS)
    evidence["membership_extension"] = membership_evidence
    return panel, macro_daily, evidence


def _macro_coverage(macro_daily: pl.DataFrame, macro_id: str) -> dict[str, Any]:
    valid = (
        macro_daily.select("date", pl.col(macro_id).alias("value"))
        .filter(pl.col("value").is_not_null())
        .sort("date")
    )
    last = valid["date"].max() if valid.height else None
    first = valid["date"].min() if valid.height else None
    recent_valid = valid.filter(pl.col("date") >= RECENT_START)
    return {
        "valid_dates": int(valid.height),
        "recent_valid_dates": int(recent_valid.height),
        "first_valid_date": str(first) if first is not None else None,
        "last_valid_date": str(last) if last is not None else None,
        "covers_end": bool(last is not None and last >= EXTENDED_END),
        "data_gap": bool(last is None or last < EXTENDED_END),
    }


def _coverage_ok(coverage: dict[str, Any]) -> bool:
    return (
        int(coverage.get("valid_dates_ge_30") or 0) >= MINIMUM_VALID_DATES
        and float(coverage.get("median_cross_section") or 0.0) >= MINIMUM_CROSS_SECTION
    )


def scientific_design() -> dict[str, Any]:
    return {
        "question": (
            "Do the frozen 73 R577A confirmed pairs remain direction-consistent and "
            "block-permutation robust when the recent window is extended from "
            "2026-11-05 to 2026-12-02?"
        ),
        "hypothesis": (
            "If the R577A pair set is stable, a substantial subset should retain "
            "direction and pair/macro BH significance on the extended recent window; "
            "the count is reported without forcing 73/73."
        ),
        "replication": True,
        "new_discovery": False,
        "source_research_id": "R577A",
        "pair_count": len(CONFIRMED_PAIRS),
        "macro_count": len(MACRO_IDS),
        "factor_count": len(FACTOR_IDS),
        "pair_set_sha256": PAIR_SET_SHA256,
        "pair_set": CONFIRMED_PAIRS,
        "data_source": {
            "dataset_id": V4_ID,
            "path": str(V4_ROOT.relative_to(ROOT)),
            "price_panel": "R587C._build_panel date-level macro_daily + R581 price panel",
            "membership": "r526 PIT through 2026-11-05; current_members.json (as_of 2026-12-04) for recent extension dates",
            "original_end": str(ORIGINAL_END),
            "extended_end": str(EXTENDED_END),
        },
        "windows": {
            "train_start": "2022-05-05",
            "train_end": str(TRAIN_END),
            "validation_start": str(VALIDATION_START),
            "validation_end": str(VALIDATION_END),
            "recent_start": str(RECENT_START),
            "original_end": str(ORIGINAL_END),
            "extended_end": str(EXTENDED_END),
            "label_horizon": HORIZON,
        },
        "protocol": {
            "primary_test": "R577.block_permutation_test on extended recent IC series",
            "block_size": PRIMARY_BLOCK_SIZE,
            "permutations": PERMUTATIONS,
            "seed": SEED,
            "pair_seed": "sha256(R588|macro|factor|block_size)[:8] + 588001",
            "direction": "R577A frozen direction must match recent IC diff",
            "pair_bh": "BH over fixed 73 pair block p-values",
            "macro_bh": "BH over fixed 18 macro p-values",
            "macro_p": "min(1, 13 * min(pair p within macro))",
            "gate": {
                "pair_fdr_q_max": MAX_FDR_Q,
                "macro_fdr_q_max": MAX_FDR_Q,
                "min_abs_ic_diff": MIN_ABS_IC_DIFF,
                "n_low_min": MIN_DATES_PER_STATE,
                "n_high_min": MIN_DATES_PER_STATE,
                "coverage_valid_dates_ge_30": MINIMUM_VALID_DATES,
                "median_cross_section_min": MINIMUM_CROSS_SECTION,
            },
            "recent_policy": "primary extended recent test; selection windows unchanged",
        },
        "standard_validation": {
            "schema_version": 1,
            "suite_version": "v1",
            "gbm": {
                "required": False,
                "status": "not_applicable",
                "reason": "conditional IC retest produces no portfolio path",
            },
            "parameter_mc": {
                "required": False,
                "status": "not_applicable",
                "reason": "pair set, block size, seed, and END are frozen",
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
        "data_source": f"project_data_{V4_ID}_with_extended_r587c_panel",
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
            "exactly the frozen R577A 73 confirmed pairs are tested; no pair is added or removed",
            "selection windows remain unchanged; only the recent window END is extended",
            "R588 uses date-level macro_daily and never passes a symbol-level panel to state_frame",
            "primary block size 5 and 1000 permutations with R588 deterministic seeds",
            "pair BH over fixed 73 pairs; macro BH over fixed 18 macros",
            "direction must match the R577A frozen direction",
            "no R577A/R578/R576/R577/R581/R587C source or result mutation",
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
        raise RuntimeError("R588 runner hash changed")
    for name, expected in _input_hashes().items():
        if prereg["input_hashes"].get(name) != expected:
            raise RuntimeError(f"R588 input changed: {name}")
    if prereg["parameters"].get("pair_set_sha256") != PAIR_SET_SHA256:
        raise RuntimeError("R588 pair set changed")
    if int(prereg["parameters"].get("pair_count") or 0) != 73:
        raise RuntimeError("R588 pair count changed")
    return prereg_hash


def run_study(root: Path = ROOT) -> dict[str, Any]:
    prereg_hash = _verify_binding(root)
    panel, macro_daily, panel_evidence = _build_extended_panel()
    if panel_evidence.get("macro_daily", {}).get("inconsistent_dates"):
        raise RuntimeError("R588 macro_daily has inconsistent dates")
    if macro_daily.height != macro_daily["date"].n_unique():
        raise RuntimeError("R588 state input is not one row per date")

    coverage = {factor_id: R576._candidate_coverage(panel, factor_id) for factor_id in FACTOR_IDS}
    recent_ic = {factor_id: R576._ic_series(panel, factor_id, window="recent") for factor_id in FACTOR_IDS}

    macro_coverage = {macro_id: _macro_coverage(macro_daily, macro_id) for macro_id in MACRO_IDS}
    macro_states: dict[str, pl.DataFrame] = {}
    macro_gaps: list[dict[str, Any]] = []
    for macro_id in MACRO_IDS:
        state = R576.state_frame(
            macro_daily,
            macro_id,
            start=R576.START,
            train_end=R576.TRAIN_END,
            minimum_dates=MIN_DATES_PER_STATE,
        )
        if state.is_empty():
            macro_gaps.append({"macro_id": macro_id, "reason": "insufficient_t1_training_values"})
            continue
        if state.height != state["date"].n_unique():
            raise RuntimeError(f"R588 state frame is not one row per date: {macro_id}")
        macro_states[macro_id] = state

    pair_rows: list[dict[str, Any]] = []
    for source in CONFIRMED_PAIRS:
        macro_id = source["macro_id"]
        factor_id = source["factor_id"]
        cov = coverage[factor_id]
        coverage_ok = _coverage_ok(cov)
        data_gap = bool(
            macro_coverage[macro_id]["data_gap"]
            or macro_id in macro_gaps
            or macro_id not in macro_states
        )
        if data_gap:
            primary = {
                "n_dates": 0,
                "n_low": 0,
                "n_high": 0,
                "pass_sample": False,
                "mean_ic_low": None,
                "mean_ic_high": None,
                "ic_diff": None,
                "block_perm_p": None,
                "block_size": PRIMARY_BLOCK_SIZE,
            }
        else:
            primary = R577.block_permutation_test(
                recent_ic[factor_id],
                macro_states[macro_id],
                block_size=PRIMARY_BLOCK_SIZE,
                permutations=PERMUTATIONS,
                seed=_pair_seed(macro_id, factor_id, PRIMARY_BLOCK_SIZE),
            )
        pair_rows.append(
            {
                "macro_id": macro_id,
                "factor_id": factor_id,
                "direction": source["direction"],
                "source_ic_diff": source["source_ic_diff"],
                "source_perm_p": source["source_perm_p"],
                "status": "data_gap" if data_gap else "tested",
                "data_gap": data_gap,
                "macro_coverage": macro_coverage[macro_id],
                "coverage": cov,
                "coverage_gate": coverage_ok,
                "valid_dates_gate": coverage_ok,
                **primary,
            }
        )

    pair_bh_inputs = [
        row["block_perm_p"] if row["block_perm_p"] is not None else 1.0
        for row in pair_rows
    ]
    pair_q_values = stats_v2.bh_fdr_qvalues(pair_bh_inputs)
    for row, q in zip(pair_rows, pair_q_values, strict=True):
        row["block_pair_q"] = float(q) if q is not None else None

    macro_p: dict[str, float] = {}
    for macro_id in MACRO_IDS:
        ps = [
            row["block_perm_p"] if row["block_perm_p"] is not None else 1.0
            for row in pair_rows
            if row["macro_id"] == macro_id
        ]
        macro_p[macro_id] = min(1.0, float(len(FACTOR_IDS)) * min(ps)) if ps else 1.0
    macro_q_values = stats_v2.bh_fdr_qvalues([macro_p[macro_id] for macro_id in MACRO_IDS])
    macro_q = {
        macro_id: float(q) if q is not None else None
        for macro_id, q in zip(MACRO_IDS, macro_q_values, strict=True)
    }

    for row in pair_rows:
        row["block_macro_q"] = macro_q[row["macro_id"]]
        row["n_gate"] = bool(
            row["n_low"] >= MIN_DATES_PER_STATE
            and row["n_high"] >= MIN_DATES_PER_STATE
        )
        row["pass_gate"] = bool(
            not row["data_gap"]
            and R577.confirmation_gate(
                r576_direction=row["direction"],
                r577_ic_diff=row["ic_diff"],
                block_pair_q=row["block_pair_q"],
                block_macro_q=row["block_macro_q"],
                coverage_ok=bool(row["coverage_gate"]),
                valid_dates_ok=bool(row["valid_dates_gate"]),
            )
        )

    finalists = [row for row in pair_rows if row["pass_gate"]]
    rejected = [row for row in pair_rows if not row["pass_gate"]]
    data_gap_pairs = [row for row in pair_rows if row["data_gap"]]
    confirmed_count = len(finalists)
    rejected_count = len(rejected)
    data_gap_count = len(macro_gaps) + sum(
        1 for macro_id in MACRO_IDS if macro_coverage[macro_id]["data_gap"] and macro_id not in macro_gaps
    )
    data_gap_pair_count = len(data_gap_pairs)

    conclusion = "admitted_for_research" if confirmed_count == 73 else "rejected"
    partial_robustness = 0 < confirmed_count < 73

    macro_summary: dict[str, Any] = {}
    for macro_id in MACRO_IDS:
        rows = [row for row in pair_rows if row["macro_id"] == macro_id]
        best = min(
            (row for row in rows if row["block_perm_p"] is not None),
            key=lambda row: row["block_perm_p"],
            default=None,
        )
        macro_summary[macro_id] = {
            "macro_id": macro_id,
            "macro_p": round(macro_p[macro_id], 8),
            "macro_q": round(macro_q[macro_id], 8) if macro_q[macro_id] is not None else None,
            "status": "data_gap" if macro_coverage[macro_id]["data_gap"] else "tested",
            "last_valid_date": macro_coverage[macro_id]["last_valid_date"],
            "recent_valid_dates": macro_coverage[macro_id]["recent_valid_dates"],
            "covers_end": macro_coverage[macro_id]["covers_end"],
            "best_candidate": best["factor_id"] if best else None,
            "best_pair_p": best["block_perm_p"] if best else None,
            "passing_pairs": [row["factor_id"] for row in rows if row["pass_gate"]],
        }

    extension_rows = int(panel.filter(pl.col("date") > ORIGINAL_END).select(pl.col("date").unique()).height)
    recent_ic_dates = {
        factor_id: int(recent_ic[factor_id].height) for factor_id in FACTOR_IDS
    }
    receipt = build_standard_validation_receipt(
        {"status": "not_applicable", "reason": "conditional IC retest produces no portfolio path"},
        {"status": "not_applicable", "reason": "pair set, block size, seed, and END are frozen"},
        artifacts=[],
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"R588 standard validation failed: {checked['errors']}")

    negative_knowledge = [
        f"{row['macro_id']} x {row['factor_id']} failed/non-admitted "
        f"(status={row['status']}, ic_diff={row.get('ic_diff')}, "
        f"block_p={row.get('block_perm_p')}, pair_q={row.get('block_pair_q')})"
        for row in rejected
    ]
    known_limits = [
        "R588 is a replication of the frozen R577A 73-pair set on an extended recent window, not a new discovery.",
        "Selection windows (train/validation) are unchanged; only the recent window END is extended.",
        "The primary test uses the extended recent IC series; the R577A source selection result is not re-labeled.",
        f"Confirmed pairs: {confirmed_count}/73; rejected/non-admitted including data gaps: {rejected_count}.",
        f"Data-gap macros: {data_gap_count}; data-gap pairs: {data_gap_pair_count}.",
        "Recent-state block permutation measures state-label association, not portfolio or Newey-West significance.",
        "R581 price panel still carries the documented PIT survivorship limitation.",
        "Membership after 2026-11-05 uses current_members.json as_of 2026-12-04; this recent-only extension is lookahead-contaminated and is not PIT.",
        "No active version, orders, leverage, or production enablement is produced.",
    ]
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "design": scientific_design(),
        "preregistration_sha256": prereg_hash,
        "pair_set": CONFIRMED_PAIRS,
        "pair_set_sha256": PAIR_SET_SHA256,
        "pair_results": pair_rows,
        "macro_summary": macro_summary,
        "finalists": finalists,
        "confirmed_count": confirmed_count,
        "rejected_count": rejected_count,
        "data_gap_count": data_gap_count,
        "data_gap_pair_count": data_gap_pair_count,
        "partial_robustness": partial_robustness,
        "pair_count": len(pair_rows),
        "macro_count": len(MACRO_IDS),
        "factor_count": len(FACTOR_IDS),
        "extension": {
            "original_end": str(ORIGINAL_END),
            "extended_end": str(EXTENDED_END),
            "panel_dates_after_original_end": extension_rows,
            "recent_ic_dates": recent_ic_dates,
        },
        "panel_evidence": panel_evidence,
        "standard_validation": receipt,
        "known_limits": known_limits,
        "negative_knowledge": negative_knowledge,
        "conclusion": conclusion,
        "output_policy": scientific_design()["output_policy"],
    }


def render_markdown(payload: dict[str, Any]) -> str:
    lines = [
        "# R588 R577A 73 pair 样本延长复测",
        "",
        "> research_type=`statistical_screen`；R577A 73 对 frozen set 的 recent-window replication，不是新发现。",
        "",
        "## 结论",
        "",
        f"- 结论：`{payload['conclusion']}`",
        f"- confirmed：{payload['confirmed_count']}/73；rejected：{payload['rejected_count']}/73；"
        f"data_gap macros：{payload['data_gap_count']}；data_gap pairs：{payload['data_gap_pair_count']}",
        f"- partial robustness：{payload['partial_robustness']}",
        f"- segment：{payload['extension']['original_end']} → {payload['extension']['extended_end']}，"
        f"新增 price sessions：{payload['extension']['panel_dates_after_original_end']}",
        "",
        "## Macro 摘要",
        "",
        "| macro | status | last valid | recent valid dates | covers END | macro p | macro q | 入选 pair |",
        "| --- | --- | --- | ---: | --- | ---: | ---: | --- |",
    ]
    for macro_id in MACRO_IDS:
        row = payload["macro_summary"][macro_id]
        lines.append(
            f"| `{macro_id}` | {row['status']} | {row['last_valid_date']} | "
            f"{row['recent_valid_dates']} | {row['covers_end']} | {row['macro_p']} | "
            f"{row['macro_q']} | {', '.join(row['passing_pairs']) if row['passing_pairs'] else '—'} |"
        )
    lines += ["", "## Confirmed pairs", ""]
    if payload["finalists"]:
        lines += [
            "| macro | factor | direction | recent IC diff | recent block p | pair q | macro q |",
            "| --- | --- | --- | ---: | ---: | ---: | ---: |",
        ]
        for row in payload["finalists"]:
            lines.append(
                f"| `{row['macro_id']}` | `{row['factor_id']}` | {row['direction']} | "
                f"{row['ic_diff']:+.6f} | {row['block_perm_p']:.6f} | "
                f"{row['block_pair_q']:.6f} | {row['block_macro_q']:.6f} |"
            )
    else:
        lines.append("扩展 recent window 下没有 pair 通过方向、block permutation、pair BH 与 macro BH 门禁。")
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
                "partial_robustness": payload["partial_robustness"],
                "finalists": payload["finalists"],
                "macro_summary": payload["macro_summary"],
                "selection_uses_recent": False,
                "replication": True,
                "extended_end": str(EXTENDED_END),
                "protocol": payload["design"]["protocol"],
            },
            "metrics": {
                "design": payload["design"],
                "pair_set_sha256": payload["pair_set_sha256"],
                "pair_results": payload["pair_results"],
                "macro_summary": payload["macro_summary"],
                "finalists": payload["finalists"],
                "confirmed_count": payload["confirmed_count"],
                "rejected_count": payload["rejected_count"],
                "data_gap_count": payload["data_gap_count"],
                "data_gap_pair_count": payload["data_gap_pair_count"],
                "partial_robustness": payload["partial_robustness"],
                "extension": payload["extension"],
                "panel_evidence": payload["panel_evidence"],
                "standard_validation": payload["standard_validation"],
                "known_limits": payload["known_limits"],
                "output_policy": payload["output_policy"],
            },
            "source_result_hashes": [
                sha256(R577A_RESULT),
                sha256(R577A_PREREG),
                sha256(R576_RESULT),
                sha256(R587C_RUNNER),
                _tree_hash(V4_TIMESERIES),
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
        operation="r588_r577a_window_extension_retest_published",
    ).__dict__


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    if args.freeze_preregistration:
        path = freeze_preregistration(ROOT)
        print(json.dumps({"preregistration": str(path.relative_to(ROOT)), "preregistration_sha256": verify_sidecar(path)}, ensure_ascii=False))
        return 0
    if args.preflight:
        design = scientific_design()
        design["preregistration_sha256"] = verify_sidecar(PREREG)
        design["preregistration_bound"] = _verify_binding(ROOT)
        print(json.dumps(design, ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R588 result already exists")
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
