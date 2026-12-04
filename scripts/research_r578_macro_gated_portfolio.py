#!/usr/bin/env python3
"""R578: macro-gated conditional factor composite on HS300."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import statistics
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.backtest import stats_v2  # noqa: E402
from app.backtest import synthetic_gbm as gbm  # noqa: E402
from app.backtest.engine import BacktestEngine  # noqa: E402
from app.backtest.strategy import (  # noqa: E402
    BacktestResultPolicy,
    StrategyBacktestConfig,
    StrategyBacktestService,
)
from app.factor_research.evidence_guard import require_formal_evidence  # noqa: E402
from app.factor_research.research_contract import (  # noqa: E402
    ResearchResultEnvelope,
    publish_research_artifacts,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
    plot_gbm_constraints,
    plot_gbm_distribution,
    summarize_gbm_paths,
)
from app.factor_research.trial_registry import TrialRegistry  # noqa: E402
from app.research.gate_policy_excess import (  # noqa: E402
    POLICY_VERSION,
    evaluate_gate_policy_excess,
    policy_document,
    policy_sha256,
)
from app.strategy.engine import StrategyEngine  # noqa: E402

RESEARCH_TYPE = "project_formal"
RESEARCH_ID = "R578"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r578_macro_gated_portfolio_preregistration.json"
)
RUNNER = "scripts/research_r578_macro_gated_portfolio.py"
DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = RESEARCH / "r578_macro_gated_portfolio_preregistration.json"
RESULT = RESEARCH / "r578_macro_gated_portfolio_result.json"
MARKDOWN = RESEARCH / "r578_macro_gated_portfolio_result.md"
MEMBERSHIP = RESEARCH / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet"
INDUSTRY = RESEARCH / "r526_unified_pit_bundle_window" / "industry_history.parquet"
EXT_ROOT = DATA / "ext_data" / "alt_hs300_v3_2026_12_02" / "timeseries"
R576_RESULT = RESEARCH / "r576_macro_conditional_ic_result.json"
R576_PREREG = RESEARCH / "r576_macro_conditional_ic_preregistration.json"
R576_RUNNER = ROOT / "scripts" / "research_r576_macro_conditional_ic.py"
R577_RESULT = RESEARCH / "r577_macro_conditional_confirmation_result.json"
R577_PREREG = RESEARCH / "r577_macro_conditional_confirmation_preregistration.json"
R577_RUNNER = ROOT / "scripts" / "research_r577_macro_conditional_confirmation.py"
R577A_RESULT = RESEARCH / "r577a_pair_level_gate_amendment_result.json"
R577A_PREREG = RESEARCH / "r577a_pair_level_gate_amendment_preregistration.json"
R577A_RUNNER = ROOT / "scripts" / "research_r577a_pair_level_gate_amendment.py"

START = date(2022, 5, 5)
TRAIN_END = date(2024, 12, 31)
VALIDATION_START = date(2025, 1, 1)
VALIDATION_END = date(2025, 10, 13)
RECENT_START = date(2025, 10, 14)
END = date(2026, 11, 5)
MAX_POSITIONS = 10
MAX_HOLD_DAYS = 60
INDUSTRY_CAP = 3
STOP_LOSS = -0.12
MIN_ACTIVE_FACTORS = 2
MIN_CROSS_SECTION = 30
SIGNAL_HORIZON = 5
COSTS = ("2x", "3x", "5x")
GBM_START = date(2024, 1, 2)
GBM_PATH_COUNT = 100
GBM_BETAS = (0.0, 0.7)
GBM_COSTS = (2, 3, 5)
GBM_EVALUATION_DAYS = 504
TRIAL_FAMILY = "r578_macro_gated_portfolio_v5"
TRIAL_SEED = 578

FACTOR_DIRECTIONS: dict[str, str] = {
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


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def bytes_sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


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


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def load_confirmed_pairs(root: Path = ROOT) -> list[dict[str, Any]]:
    path = Path(root) / R577A_RESULT.relative_to(ROOT)
    verify_sidecar(path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    finalists = payload["metrics"]["confirmed_finalists"]
    if not isinstance(finalists, list) or not finalists:
        raise ValueError("R577A confirmed_finalists is empty")
    pairs = [dict(row) for row in finalists]
    factor_ids = sorted({str(row["factor_id"]) for row in pairs})
    if set(factor_ids) != set(FACTOR_DIRECTIONS):
        raise ValueError("R577A factor set does not match frozen directions")
    if len(pairs) != 73:
        raise ValueError(f"R577A confirmed pair count changed: {len(pairs)}")
    return pairs


def confirmed_pair_hash(pairs: list[dict[str, Any]]) -> str:
    return bytes_sha256(_canonical(pairs))


def support_fraction(states: list[int | None], directions: list[str]) -> float | None:
    """Fraction of confirmed pairs whose better state is currently active."""
    if len(states) != len(directions) or not states:
        raise ValueError("states and directions must have equal non-zero length")
    votes: list[float] = []
    for state, direction in zip(states, directions, strict=True):
        if state is None:
            continue
        if direction == "high_state_better":
            votes.append(1.0 if state == 1 else 0.0)
        elif direction == "low_state_better":
            votes.append(1.0 if state == 0 else 0.0)
        else:
            raise ValueError(f"unknown pair direction: {direction}")
    if not votes:
        return None
    return sum(votes) / len(votes)


def active_from_support(support: float | None, threshold: float = 0.5) -> bool:
    return support is not None and support >= threshold


def active_weights(
    support_by_factor: dict[str, float | None],
    *,
    minimum_active: int = MIN_ACTIVE_FACTORS,
) -> dict[str, float]:
    """Binary majority gate with equal-weight fallback when too few factors are active."""
    active = {
        factor_id: 1.0
        for factor_id, support in support_by_factor.items()
        if active_from_support(support)
    }
    if len(active) < minimum_active:
        return {factor_id: 1.0 for factor_id in support_by_factor}
    return active


def scientific_design() -> dict[str, Any]:
    return {
        "question": (
            "Does macro-state gating of the confirmed R577A factor-condition "
            "interactions improve relative excess return versus a static "
            "equal-weight factor composite?"
        ),
        "hypothesis": (
            "Activating each factor only when the majority of its confirmed "
            "macro conditions are in the historically better state raises "
            "full-period and recent excess return without leverage."
        ),
        "pre_freeze_exploratory_ic_observed": True,
        "pre_freeze_exploratory_observation": (
            "Engineering smoke tests observed aggregate full/validation/recent "
            "metrics for conditional vs static and equal vs 14% vol-target "
            "sizing before the formal freeze. No factor weights, pair set, "
            "thresholds, windows, or gate definitions were changed afterward. "
            "This reduces blindness and is disclosed."
        ),
        "primary_variant": "conditional_equal",
        "variants": {
            "conditional_equal": "majority-gated composite, equal sizing",
            "conditional_vol14": "majority-gated composite, 14% vol target",
            "static_equal": "all factors equal weight, equal sizing",
            "static_vol14": "all factors equal weight, 14% vol target",
        },
        "candidates": sorted(FACTOR_DIRECTIONS),
        "factor_directions": dict(FACTOR_DIRECTIONS),
        "macros": sorted({str(row["macro_id"]) for row in load_confirmed_pairs()}),
        "confirmed_pair_count": len(load_confirmed_pairs()),
        "state_rule": (
            "macro value shifted one trading session; training-window median "
            "split into low/high; null state is not a vote"
        ),
        "weighting_rule": (
            "factor support = active confirmed votes / non-null confirmed votes; "
            "active when support >= 0.5; equal weight across active factors; "
            "fallback to all factors when fewer than 2 are active"
        ),
        "signal_horizon": SIGNAL_HORIZON,
        "windows": {
            "train_start": str(START),
            "train_end": str(TRAIN_END),
            "validation_start": str(VALIDATION_START),
            "validation_end": str(VALIDATION_END),
            "recent_start": str(RECENT_START),
            "end": str(END),
        },
        "execution": {
            "matching": "open_t+1",
            "max_positions": MAX_POSITIONS,
            "max_hold_days": MAX_HOLD_DAYS,
            "stop_loss": STOP_LOSS,
            "industry_cap": INDUSTRY_CAP,
            "cost_multiplier": 2,
            "cost_stress_multiplier": 3,
            "cost_warning_multiplier": 5,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "gates": {
            "primary_core_excess": True,
            "primary_symmetric_capture_diagnostic": True,
            "full_excess_annual_min": 0.08,
            "recent_excess_annual_positive": True,
            "excess_sharpe_min": 0.4,
            "downside_capture_max": 1.0,
            "upside_capture_min_defensive": 0.0,
            "validation_excess_noise_floor": -0.02,
            "validation_beats_static_control": True,
            "full_beats_static_control": True,
            "recent_beats_static_control": True,
            "stress_3x_excess_annual_min": 0.06,
            "five_x_hard_rejection": False,
            "no_leverage": True,
            "max_exposure_pct": 1.0,
            "formal_evidence_required": True,
        },
        "standard_validation": {
            "schema_version": 1,
            "suite_version": "v1",
            "gbm": {
                "required": True,
                "status": "planned",
                "path_count": GBM_PATH_COUNT,
                "scenarios": 4,
                "costs": list(GBM_COSTS),
                "betas": list(GBM_BETAS),
                "evaluation_days": GBM_EVALUATION_DAYS,
            },
            "parameter_mc": {
                "required": False,
                "status": "not_applicable",
                "reason": "Factor weights, macro thresholds and pair set are frozen from R577A; no parameter search is run.",
            },
        },
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }


def _input_paths(root: Path) -> dict[str, Path]:
    root = Path(root)
    return {
        "membership": root / MEMBERSHIP.relative_to(ROOT),
        "industry": root / INDUSTRY.relative_to(ROOT),
        "r576_result": root / R576_RESULT.relative_to(ROOT),
        "r576_preregistration": root / R576_PREREG.relative_to(ROOT),
        "r576_runner": root / R576_RUNNER.relative_to(ROOT),
        "r577_result": root / R577_RESULT.relative_to(ROOT),
        "r577_preregistration": root / R577_PREREG.relative_to(ROOT),
        "r577_runner": root / R577_RUNNER.relative_to(ROOT),
        "r577a_result": root / R577A_RESULT.relative_to(ROOT),
        "r577a_preregistration": root / R577A_PREREG.relative_to(ROOT),
        "r577a_runner": root / R577A_RUNNER.relative_to(ROOT),
    }


def freeze_preregistration(root: Path = ROOT) -> Path:
    root = Path(root)
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        raise FileExistsError(f"R578 preregistration already exists: {PREREG}")
    pairs = load_confirmed_pairs(root)
    design = scientific_design()
    input_hashes = {name: sha256(path) for name, path in _input_paths(root).items()}
    input_hashes["extension_timeseries"] = _tree_hash(root / EXT_ROOT.relative_to(ROOT))
    input_hashes["confirmed_pairs"] = confirmed_pair_hash(pairs)
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": design["question"],
        "hypothesis": design["hypothesis"],
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "data_source": "project",
        "input_hashes": input_hashes,
        "parameters": {
            **design,
            "standard_validation": design["standard_validation"],
            "confirmed_pairs_sha256": confirmed_pair_hash(pairs),
        },
        "sample": design["windows"],
        "execution": {
            key: design["execution"][key]
            for key in (
                "matching",
                "cost_multiplier",
                "cost_stress_multiplier",
                "cost_warning_multiplier",
                "leverage",
                "max_exposure_pct",
            )
        },
        "gates": design["gates"],
        "falsification_checks": [
            "primary_variant_frozen_before_formal_run",
            "macro_state_uses_t_minus_one_availability",
            "training_median_split_only",
            "recent_not_used_for_selection",
            "static_equal_weight_control",
            "formal_evidence_saved_lookahead_t1",
            "no_leverage_max_exposure_100pct",
            "five_x_warning_only",
            "gbm_100_paths_4_scenarios_2_betas_2_3_5_costs",
            "no_orders_or_active_version",
        ],
        "output_policy": design["output_policy"],
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    _write_immutable(PREREG, raw)
    return PREREG


def _verify_binding(root: Path = ROOT) -> None:
    root = Path(root)
    prereg = json.loads((root / RESEARCH_PREREGISTRATION).read_text(encoding="utf-8"))
    verify_sidecar(root / RESEARCH_PREREGISTRATION)
    if prereg["runner_sha256"] != sha256(Path(__file__).resolve()):
        raise RuntimeError("R578 runner hash no longer matches preregistration")
    pairs = load_confirmed_pairs(root)
    if prereg["input_hashes"]["confirmed_pairs"] != confirmed_pair_hash(pairs):
        raise RuntimeError("R578 confirmed pair set changed")
    for name, path in _input_paths(root).items():
        if sha256(path) != prereg["input_hashes"].get(name):
            raise RuntimeError(f"R578 input changed: {name}")
    if _tree_hash(root / EXT_ROOT.relative_to(ROOT)) != prereg["input_hashes"].get(
        "extension_timeseries"
    ):
        raise RuntimeError("R578 extension timeseries changed")


def _load_membership(root: Path) -> pl.DataFrame:
    r547 = _load_module("research_r547_incremental_factor_screen")
    return r547._load_membership(root)


def _load_price_panel(root: Path, membership: pl.DataFrame) -> pl.DataFrame:
    r547 = _load_module("research_r547_incremental_factor_screen")
    return r547._load_price_panel(root, membership)


def _load_factor_frame(root: Path) -> pl.DataFrame:
    from app.factor_research.extended_parameter_data import load_existing_ext_factors

    mapping = {
        factor_id: factor_id.removeprefix("ext_alt_hs300_")
        for factor_id in FACTOR_DIRECTIONS
    }
    return load_existing_ext_factors(root / "data", mapping)


def _load_macro_frame(root: Path) -> pl.DataFrame:
    from app.factor_research.extended_parameter_data import load_existing_market_factors

    pairs = load_confirmed_pairs(root)
    mapping = {str(row["macro_id"]): str(row["macro_id"]) for row in pairs}
    return load_existing_market_factors(root / "data", mapping)


def build_score_panel(root: Path = ROOT) -> tuple[pl.DataFrame, pl.DataFrame, dict[str, Any]]:
    root = Path(root)
    pairs = load_confirmed_pairs(root)
    factor_ids = sorted(FACTOR_DIRECTIONS)
    membership = _load_membership(root)
    candidate_panel = _load_price_panel(root, membership)
    factor_frame = _load_factor_frame(root)
    macro_frame = _load_macro_frame(root)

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
            percentile
            if FACTOR_DIRECTIONS[factor_id] == "high"
            else 1.0 - percentile
        )
        frame = frame.with_columns(
            pl.when(pl.col(factor_id).is_not_null() & (count >= MIN_CROSS_SECTION))
            .then(directional)
            .otherwise(None)
            .alias(f"_rank_{factor_id}")
        )

    r576 = _load_module("research_r576_macro_conditional_ic")
    state_frames = []
    for macro_id in sorted({str(row["macro_id"]) for row in pairs}):
        state = r576.state_frame(
            macro_frame, macro_id, start=START, train_end=TRAIN_END
        )
        state_frames.append(
            state.select("date", pl.col("_high").alias(f"_state_{macro_id}"))
        )
    states = state_frames[0]
    for extra in state_frames[1:]:
        states = states.join(extra, on="date", how="left")
    frame = frame.join(states, on="date", how="left").sort(["date", "symbol"])

    pair_by_factor: dict[str, list[dict[str, Any]]] = {factor_id: [] for factor_id in factor_ids}
    for pair in pairs:
        pair_by_factor[str(pair["factor_id"])].append(pair)
    for factor_id in factor_ids:
        factor_pairs = pair_by_factor[factor_id]
        votes = []
        for pair in factor_pairs:
            state = pl.col(f"_state_{pair['macro_id']}")
            active = (
                state == 1
                if pair["direction"] == "high_state_better"
                else state == 0
            )
            votes.append(
                pl.when(active)
                .then(1.0)
                .otherwise(pl.when(state.is_null()).then(None).otherwise(0.0))
            )
        support = pl.sum_horizontal([vote.fill_null(0.0) for vote in votes]) / float(
            len(factor_pairs)
        )
        frame = frame.with_columns(support.alias(f"_support_{factor_id}"))

    active_cols = []
    for factor_id in factor_ids:
        alias = f"_active_{factor_id}"
        frame = frame.with_columns(
            (pl.col(f"_support_{factor_id}") >= 0.5).cast(pl.Int8).alias(alias)
        )
        active_cols.append(alias)
    frame = frame.with_columns(
        pl.sum_horizontal([pl.col(alias) for alias in active_cols]).alias("_n_active")
    )
    fallback = pl.col("_n_active") < MIN_ACTIVE_FACTORS
    for factor_id in factor_ids:
        frame = frame.with_columns(
            pl.when(fallback)
            .then(1)
            .otherwise(pl.col(f"_active_{factor_id}"))
            .alias(f"_weight_{factor_id}")
        )
    numerator = pl.sum_horizontal(
        [
            pl.when(
                (pl.col(f"_weight_{factor_id}") == 1)
                & pl.col(f"_rank_{factor_id}").is_not_null()
            )
            .then(pl.col(f"_rank_{factor_id}"))
            .otherwise(0.0)
            for factor_id in factor_ids
        ]
    )
    denominator = pl.sum_horizontal(
        [
            pl.when(
                (pl.col(f"_weight_{factor_id}") == 1)
                & pl.col(f"_rank_{factor_id}").is_not_null()
            )
            .then(1.0)
            .otherwise(0.0)
            for factor_id in factor_ids
        ]
    )
    core = pl.mean_horizontal([pl.col(f"_rank_{factor_id}") for factor_id in factor_ids]) * 100.0
    frame = frame.with_columns(
        (numerator / denominator * 100.0).alias("score"),
        core.alias("core_score"),
        pl.col("_n_active").alias("active_factor_count"),
    )
    panel = frame.select(
        "symbol", "date", "score", "core_score", "active_factor_count"
    ).sort(["date", "symbol"])
    coverage = {
        "rows": panel.height,
        "score_non_null": int(panel["score"].drop_nulls().len()),
        "core_non_null": int(panel["core_score"].drop_nulls().len()),
        "date_min": str(panel["date"].min()),
        "date_max": str(panel["date"].max()),
        "active_factor_mean": round(float(panel["active_factor_count"].mean()), 4),
        "active_factor_min": int(panel["active_factor_count"].min()),
        "active_factor_max": int(panel["active_factor_count"].max()),
    }
    return panel, candidate_panel, coverage


def _service() -> StrategyBacktestService:
    r542 = _load_module("research_r542_recent_failure_attribution")
    runtime = r542.load_runtime(ROOT)
    return runtime["p5"].portfolio._service()


def _prepare(
    runtime: dict[str, Any],
    service: StrategyBacktestService,
    panel: pl.DataFrame,
    start: date,
    end: date,
) -> Any:
    r545 = _load_module("research_r545_stable7_risk_budget")
    return r545.prepare_panel(
        runtime["p5"], service, runtime, panel, start=start, end=end
    )


def _run_window(
    runtime: dict[str, Any],
    service: StrategyBacktestService,
    prepared: Any,
    *,
    score_field: str,
    sizing: str,
    start: date,
    end: date,
    cost_label: str,
    label: str,
) -> dict[str, Any]:
    r533 = _load_module("research_r533_core_formal_portfolio")
    p5 = runtime["p5"]
    config = r533.build_formal_config(
        p5,
        prepared,
        start=start,
        end=end,
        max_positions=MAX_POSITIONS,
        max_hold_days=MAX_HOLD_DAYS,
        cost_label=cost_label,
        score_field=score_field,
    )
    config.overrides = {
        **(config.overrides or {}),
        "stop_loss": STOP_LOSS,
        "trailing_stop": None,
    }
    config.params = {
        **(config.params or {}),
        "industry_by_symbol": runtime["industries"],
        "max_industry_positions": INDUSTRY_CAP,
    }
    config.max_exposure_pct = 1.0
    if sizing == "equal":
        config.position_sizing = "equal"
        config.position_policy = None
        config.position_policy_params = None
    else:
        config.position_sizing = "policy"
        config.position_policy = "up_vol_target_14"
        config.position_policy_params = {}
    if prepared.signature != service._matrix_prepare_signature(config):
        raise RuntimeError(f"R578:{label}: prepared signature mismatch")
    result = service.run_with_evidence(config, prepared=prepared)
    if result.error:
        raise RuntimeError(f"R578:{label}: {result.error}")
    evidence = require_formal_evidence(result, label=f"R578:{label}")
    trades = [
        trade if isinstance(trade, dict) else service._trade_to_dict(trade)
        for trade in result.trades
    ]
    return {
        "label": label,
        "start": str(start),
        "end": str(end),
        "cost": cost_label,
        "stats": p5._select_stats(result.stats),
        "trade_count": len(trades),
        "curve": list(result.equity_curve),
        "trades": trades,
        "formal_evidence": {
            "schema_version": (evidence.get("formal_status") or {}).get("schema_version"),
            "run_id": (evidence.get("formal_status") or {}).get("run_id"),
            "persistence": (evidence.get("formal_status") or {}).get("persistence"),
            "lookahead": (evidence.get("formal_status") or {}).get("lookahead"),
            "execution_timing": (evidence.get("formal_status") or {}).get("execution_timing"),
            "manifest_path": (evidence.get("formal_status") or {}).get("manifest_path"),
            "manifest_sha256": (evidence.get("formal_status") or {}).get("manifest_sha256"),
        },
    }


def _annualize(total_return: float, observations: int) -> float:
    if observations <= 0 or total_return <= -1.0:
        raise ValueError("cannot annualize return")
    years = observations / 252.0
    return (1.0 + total_return) ** (1.0 / years) - 1.0


def _capture_proxy(comparison: dict[str, Any]) -> tuple[float | None, float | None]:
    down: list[tuple[float, float]] = []
    up: list[tuple[float, float]] = []
    for row in comparison.get("yearly") or []:
        strategy = row.get("strategy_return")
        benchmark = row.get("hs300_return")
        if not isinstance(strategy, (int, float)) or not isinstance(benchmark, (int, float)):
            continue
        if benchmark < 0:
            down.append((float(strategy), float(benchmark)))
        elif benchmark > 0:
            up.append((float(strategy), float(benchmark)))

    def capture(rows: list[tuple[float, float]]) -> float | None:
        if not rows:
            return None
        strategy_mean = sum(item[0] for item in rows) / len(rows)
        benchmark_mean = sum(item[1] for item in rows) / len(rows)
        if abs(benchmark_mean) < 1e-12:
            return None
        return strategy_mean / benchmark_mean

    return capture(down), capture(up)


def _relative_metrics(
    full_run: dict[str, Any],
    recent_run: dict[str, Any],
    validation_run: dict[str, Any],
    hs300: dict[str, float],
    equal_weight: dict[str, float],
) -> dict[str, Any]:
    r554 = _load_module("research_r554_industry_neutral_confirmation")
    full = r554._period_comparison(full_run, hs300, equal_weight)
    recent = r554._period_comparison(recent_run, hs300, equal_weight)
    validation = r554._period_comparison(validation_run, hs300, equal_weight)
    full_obs = int(full["returns_observations"])
    recent_obs = int(recent["returns_observations"])
    validation_obs = int(validation["returns_observations"])
    excess_annual = _annualize(float(full["excess_hs300"]), full_obs)
    excess_recent = _annualize(float(recent["excess_hs300"]), recent_obs)
    validation_excess = _annualize(float(validation["excess_hs300"]), validation_obs)
    strategy_annual = float(full_run["stats"].get("annual_return") or 0.0)
    strategy_sharpe = float(full_run["stats"].get("sharpe") or 0.0)
    vol_proxy = strategy_annual / strategy_sharpe if strategy_sharpe > 0 else None
    downside, upside = _capture_proxy(full)
    return {
        "excess_hs300_annual": round(excess_annual, 8),
        "excess_hs300_recent": round(excess_recent, 8),
        "excess_sharpe": round(excess_annual / vol_proxy, 8)
        if vol_proxy and vol_proxy > 0
        else None,
        "downside_capture": round(downside, 8) if downside is not None else None,
        "upside_capture": round(upside, 8) if upside is not None else None,
        "validation_excess_hs300_annual": round(validation_excess, 8),
        "full_comparison": full,
        "recent_comparison": recent,
        "validation_comparison": validation,
        "strategy_vol_proxy": round(vol_proxy, 8) if vol_proxy is not None else None,
    }


def _gate(
    primary: dict[str, Any],
    control: dict[str, Any],
    full_runs: dict[str, dict[str, Any]],
    validation_runs: dict[str, dict[str, Any]],
    recent_runs: dict[str, dict[str, Any]],
    hs300: dict[str, float],
    equal_weight: dict[str, float],
) -> dict[str, Any]:
    r554 = _load_module("research_r554_industry_neutral_confirmation")
    relative = primary["relative"]
    control_relative = control["relative"]
    defensive = evaluate_gate_policy_excess(
        {"id": "conditional_equal", "relative_metrics": relative},
        capture_profile="defensive",
    )
    symmetric = evaluate_gate_policy_excess(
        {"id": "conditional_equal", "relative_metrics": relative},
        capture_profile="symmetric",
    )
    stress_3x = r554._period_comparison(
        full_runs["3x"], hs300, equal_weight
    )
    stress_excess = _annualize(
        float(stress_3x["excess_hs300"]), int(stress_3x["returns_observations"])
    )
    formal = [
        full_runs["2x"]["formal_evidence"],
        full_runs["3x"]["formal_evidence"],
        recent_runs["2x"]["formal_evidence"],
        validation_runs["2x"]["formal_evidence"],
    ]
    checks = {
        "primary_core_excess": bool(defensive["hard_gates_pass"]),
        "primary_symmetric_capture_diagnostic": bool(symmetric["hard_gates_pass"]),
        "full_excess_annual_min": relative["excess_hs300_annual"] >= 0.08,
        "recent_excess_annual_positive": relative["excess_hs300_recent"] > 0.0,
        "excess_sharpe_min": (relative["excess_sharpe"] or -1.0) >= 0.4,
        "downside_capture_max": (relative["downside_capture"] or 2.0) < 1.0,
        "upside_capture_min_defensive": (relative["upside_capture"] or -1.0) > 0.0,
        "validation_excess_noise_floor": relative["validation_excess_hs300_annual"] >= -0.02,
        "validation_beats_static_control": relative["validation_excess_hs300_annual"]
        > control_relative["validation_excess_hs300_annual"],
        "full_beats_static_control": relative["excess_hs300_annual"]
        > control_relative["excess_hs300_annual"],
        "recent_beats_static_control": relative["excess_hs300_recent"]
        > control_relative["excess_hs300_recent"],
        "stress_3x_excess_annual_min": stress_excess >= 0.06,
        "formal_evidence_all_passed": all(
            item.get("persistence") == "saved"
            and item.get("lookahead") == "passed"
            and item.get("execution_timing") == "passed"
            for item in formal
        ),
        "no_leverage_max_exposure": all(
            float(run["stats"].get("avg_exposure") or 0.0) <= 1.0
            for run in full_runs.values()
        ),
    }
    failed = [name for name, passed in checks.items() if not passed]
    return {
        "checks": checks,
        "failed": failed,
        "pass": not failed,
        "primary_defensive_gate": defensive,
        "primary_symmetric_gate": symmetric,
        "stress_3x_excess_annual": round(stress_excess, 8),
    }


def _synthetic_service() -> StrategyBacktestService:
    engine = StrategyEngine(
        strategy_dirs=[ROOT / "backend" / "app" / "strategy" / "research"]
    )
    return StrategyBacktestService(BacktestEngine(None), engine)


def _synthetic_filter() -> dict[str, Any]:
    return {
        "price_min": 0.0,
        "price_max": 1_000_000.0,
        "market_cap_min": 0.0,
        "float_cap_min": None,
        "float_cap_max": None,
        "amount_min": 0.0,
        "amount_max": None,
        "turnover_min": None,
        "turnover_max": None,
        "exclude_st": False,
        "exclude_new_days": 0,
        "boards": [],
    }


def _target_dates(panel: pl.DataFrame) -> tuple[date, ...]:
    dates = (
        panel.filter(pl.col("date") >= GBM_START)
        .select("date")
        .unique()
        .sort("date")["date"]
        .to_list()
    )
    if len(dates) < GBM_EVALUATION_DAYS:
        raise RuntimeError(f"R578 insufficient GBM dates: {len(dates)}")
    return tuple(dates[:GBM_EVALUATION_DAYS])


def _target_symbols(panel: pl.DataFrame, dates: tuple[date, ...]) -> tuple[str, ...]:
    coverage = (
        panel.filter(pl.col("date").is_in(dates))
        .group_by("symbol")
        .agg(pl.col("score").is_not_null().sum().alias("valid_days"))
        .sort(["valid_days", "symbol"], descending=[True, False])
    )
    symbols = coverage["symbol"].to_list()
    if len(symbols) < 10:
        raise RuntimeError(f"R578 insufficient fixed symbols: {len(symbols)}")
    return tuple(symbols[:300])


def _gbm_score_matrix(
    panel: pl.DataFrame,
) -> tuple[np.ndarray, tuple[str, ...], tuple[date, ...]]:
    r551 = _load_module("research_r551_r550_gbm_stress")
    dates = _target_dates(panel)
    symbols = _target_symbols(panel, dates)
    return r551.build_frozen_score_matrix(
        panel, target_dates=dates, target_symbols=symbols
    )


def run_gbm_path(
    spec: gbm.SyntheticPathSpec,
    *,
    scores: np.ndarray,
    symbols: tuple[str, ...],
    dates: tuple[date, ...],
    industries: dict[str, str],
    service: StrategyBacktestService,
    asset_count: int,
) -> dict[str, Any]:
    market = gbm.generate_synthetic_market(
        spec,
        asset_count=asset_count,
        warmup_days=gbm.WARMUP_DAYS,
        evaluation_days=GBM_EVALUATION_DAYS,
        symbols=symbols,
        industries=industries,
        dates=dates,
    )
    market, resolved_name = gbm.with_fixed_score(
        market, scores=scores, score_name="r578_macro_gated"
    )
    base = gbm.build_project_market(market)
    params = {
        "scoring": {resolved_name: 1.0},
        "directions": {resolved_name: "high"},
        "entry_score": gbm.ENTRY_SCORE,
        "exit_score": gbm.EXIT_SCORE,
        "top_rank": 20,
        "industry_by_symbol": market.industries,
        "max_industry_positions": INDUSTRY_CAP,
    }
    observations: list[dict[str, Any]] = []
    # Same-path synthetic equal-weight benchmark, gross of trading costs.
    benchmark_total = float(market.realized_equal_weight_return)
    benchmarks = {
        cost: {
            "total_return": benchmark_total,
            "annual_return": benchmark_total,
        }
        for cost in GBM_COSTS
    }
    result_policy = BacktestResultPolicy(
        required_stats=None,
        include_monte_carlo=False,
        include_curves=False,
        include_trades=False,
        include_per_symbol_stats=False,
        include_return_distribution=False,
        include_benchmark=False,
        include_strategy_info=False,
    )

    def make_config(cost: int) -> StrategyBacktestConfig:
        cost_params = gbm.cost_parameters(cost)
        return StrategyBacktestConfig(
            strategy_id="factor_rank_research",
            symbols=list(market.symbols),
            start=market.dates[0],
            end=market.dates[-1],
            params=params,
            overrides={
                "max_hold_days": MAX_HOLD_DAYS,
                "stop_loss": STOP_LOSS,
                "trailing_stop": None,
                "basic_filter": _synthetic_filter(),
            },
            matching="open_t+1",
            fees_pct=cost_params["fees_pct"],
            commission_pct=cost_params["commission_pct"],
            stamp_tax_pct=cost_params["stamp_tax_pct"],
            slippage_bps=cost_params["slippage_bps"],
            max_positions=MAX_POSITIONS,
            max_exposure_pct=1.0,
            initial_capital=1_000_000.0,
            position_sizing="equal",
            position_policy=None,
            position_policy_params=None,
            mode="position",
            asset_type="stock",
            holding_days=MAX_HOLD_DAYS,
            hs300=False,
        )

    prepared = service.prepare_matrix_optimization(
        [make_config(GBM_COSTS[0])], market_data_override=base
    )
    for cost in GBM_COSTS:
        config = make_config(cost)
        if prepared.signature != service._matrix_prepare_signature(config):
            raise RuntimeError("R578 GBM prepared signature mismatch")
        result = service.run(
            config, prepared=prepared, result_policy=result_policy
        )
        if result.error:
            raise RuntimeError(f"R578 GBM path failed: {result.error}")
        stats = dict(result.stats)
        benchmark = benchmarks[cost]
        observations.append(
            {
                "scenario_id": spec.scenario_id,
                "beta": spec.beta,
                "path_id": spec.path_id,
                "cost_multiplier": cost,
                **{
                    f"strategy_{key}": value
                    for key, value in stats.items()
                    if key
                    in {
                        "total_return",
                        "annual_return",
                        "sharpe",
                        "max_drawdown",
                        "avg_exposure",
                        "max_exposure",
                        "n_trades",
                    }
                },
                **{f"benchmark_{key}": value for key, value in benchmark.items()},
                "excess_return": float(stats.get("total_return", 0.0))
                - benchmark_total,
            }
        )
    return {
        "signal_name": resolved_name,
        "path_key": {
            "scenario_id": spec.scenario_id,
            "beta": spec.beta,
            "path_id": spec.path_id,
        },
        "realized": {
            "close_sha256": bytes_sha256(market.close.tobytes()),
            "equal_weight_annual_return": market.realized_equal_weight_return,
            "equal_weight_annual_volatility": market.realized_equal_weight_volatility,
        },
        "benchmarks": [
            {
                "scenario_id": spec.scenario_id,
                "beta": spec.beta,
                "path_id": spec.path_id,
                "cost_multiplier": cost,
                **benchmarks[cost],
            }
            for cost in GBM_COSTS
        ],
        "observations": observations,
    }


def run_gbm(panel: pl.DataFrame, industries: dict[str, str]) -> dict[str, Any]:
    matrix, symbols, dates = _gbm_score_matrix(panel)
    score_industries = {
        symbol: industries.get(symbol, f"SYN_IND_{index // 10:02d}")
        for index, symbol in enumerate(symbols)
    }
    service = _synthetic_service()
    grouped: dict[int, list[dict[str, Any]]] = {
        path_id: [] for path_id in range(GBM_PATH_COUNT)
    }
    for path_id in range(GBM_PATH_COUNT):
        for scenario_id in gbm.SCENARIOS:
            for beta in GBM_BETAS:
                result = run_gbm_path(
                    gbm.SyntheticPathSpec(scenario_id, beta, path_id),
                    scores=matrix,
                    symbols=symbols,
                    dates=dates,
                    industries=score_industries,
                    service=service,
                    asset_count=len(symbols),
                )
                grouped[path_id].extend(result["observations"])
    paths = [
        {"path_id": path_id, "observations": rows}
        for path_id, rows in grouped.items()
    ]
    replay_a = run_gbm_path(
        gbm.SyntheticPathSpec("neutral", 0.0, 0),
        scores=matrix,
        symbols=symbols,
        dates=dates,
        industries=score_industries,
        service=service,
        asset_count=len(symbols),
    )
    replay_b = run_gbm_path(
        gbm.SyntheticPathSpec("neutral", 0.0, 0),
        scores=matrix,
        symbols=symbols,
        dates=dates,
        industries=score_industries,
        service=service,
        asset_count=len(symbols),
    )
    deterministic = (
        replay_a["realized"]["close_sha256"] == replay_b["realized"]["close_sha256"]
        and replay_a["observations"] == replay_b["observations"]
    )
    summary = summarize_gbm_paths(
        paths,
        path_count=GBM_PATH_COUNT,
        scenarios=set(gbm.SCENARIOS),
        costs=GBM_COSTS,
        deterministic_replay=deterministic,
    )
    if summary["constraints"]["errors"]:
        raise RuntimeError(f"R578 GBM constraints failed: {summary['constraints']['errors']}")
    return {
        "summary": summary,
        "path_observations_sha256": bytes_sha256(_canonical(paths)),
        "scenario_parameters": {
            key: {
                "annual_drift": value.annual_drift,
                "annual_volatility": value.annual_volatility,
            }
            for key, value in gbm.SCENARIOS.items()
        },
        "betas": list(GBM_BETAS),
        "cost_multipliers": list(GBM_COSTS),
        "evaluation_days": GBM_EVALUATION_DAYS,
    }


def _daily_excess(
    curve: list[dict[str, Any]], hs300: dict[str, float]
) -> list[float]:
    r554 = _load_module("research_r554_industry_neutral_confirmation")
    strategy = r554._curve_returns(curve)
    return [
        strategy[day] - hs300[day]
        for day in sorted(set(strategy).intersection(hs300))
    ]


def _excess_p_value(excess: list[float]) -> float:
    if len(excess) < 3:
        return 1.0
    nw = stats_v2.newey_west_t(excess, lag=20)
    if nw is None:
        return 1.0
    t_stat, _mean, _se = nw
    # One-sided p-value for mean excess return > 0.
    return float(1.0 - statistics.NormalDist().cdf(t_stat))


def _render_markdown(payload: dict[str, Any]) -> str:
    primary = payload["variants"]["conditional_equal"]
    control = payload["variants"]["static_equal"]
    relative = payload["relative_metrics"]
    gate = payload["gate"]
    lines = [
        "# R578 宏观门控条件因子组合",
        "",
        "> 研究类型：`project_formal`。",
        "> 目标：目标 B（相对 HS300 超额），不是绝对收益。",
        "> 无杠杆、最大敞口 100%、无订单、无 active version。",
        "",
        "## 结论",
        "",
        f"- 结论：`{payload['conclusion']}`",
        "- 主变体：`conditional_equal`（宏观门控 + 等权仓位）",
        f"- 全样本 2x 年化超额：{relative['excess_hs300_annual']:+.2%}",
        f"- 近期 2x 年化超额：{relative['excess_hs300_recent']:+.2%}",
        f"- 验证期 2x 年化超额：{relative['validation_excess_hs300_annual']:+.2%}",
        f"- 超额 Sharpe（代理）：{relative['excess_sharpe']:.2f}",
        f"- 下行/上行捕获：{relative['downside_capture']:.2f} / {relative['upside_capture']:.2f}",
        "",
        "## 主变体 vs 静态等权对照",
        "",
        "| 窗口 | 条件组合年化 | 静态对照年化 | 条件超额 | 静态超额 |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for scope in ("full", "validation", "recent"):
        key = "2x"
        p = primary[scope][key] if scope != "validation" else primary[scope]
        c = control[scope][key] if scope != "validation" else control[scope]
        ps = p["stats"]["annual_return"]
        cs = c["stats"]["annual_return"]
        pe = p["comparison"]["excess_hs300"]
        ce = c["comparison"]["excess_hs300"]
        lines.append(
            f"| {scope} | {ps:+.2%} | {cs:+.2%} | {pe:+.2%} | {ce:+.2%} |"
        )
    lines += [
        "",
        "## 门槛",
        "",
    ]
    lines += [
        f"- {name}: {'通过' if passed else '未过'}"
        for name, passed in gate["checks"].items()
    ]
    lines += [
        "",
        "## 宏观门控",
        "",
        f"- 确认 pair：{payload['design']['confirmed_pair_count']}",
        f"- 候选因子：{len(payload['design']['candidates'])}",
        f"- 宏观状态变量：{len(payload['design']['macros'])}",
        f"- 平均活跃因子数：{payload['coverage']['active_factor_mean']:.2f}",
        "",
        "## 标准验证",
        "",
        f"- GBM 路径：{payload['gbm']['summary']['path_count']}",
        f"- GBM 约束错误：{payload['gbm']['summary']['constraints']['errors']}",
        "- 参数 MC：`not_applicable`（无参数搜索）",
        "",
        "## 已知限制",
        "",
        *[f"- {item}" for item in payload["known_limits"]],
        "",
    ]
    return "\n".join(lines)


def run_study(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    _verify_binding(root)
    panel, candidate_panel, coverage = build_score_panel(root)
    r542 = _load_module("research_r542_recent_failure_attribution")
    runtime = r542.load_runtime(root)
    p5 = runtime["p5"]
    service = p5.portfolio._service()
    r554 = _load_module("research_r554_industry_neutral_confirmation")
    hs300 = r554._load_hs300_returns(service)
    equal_weight = r554._load_equal_weight_returns(candidate_panel)

    registry = TrialRegistry(DATA)
    prereg_hash = verify_sidecar(PREREG)
    trial = registry.register(
        trial_family=TRIAL_FAMILY,
        candidate="conditional_equal",
        horizon=MAX_HOLD_DAYS,
        window={
            "start": str(START),
            "end": str(END),
            "validation_start": str(VALIDATION_START),
            "validation_end": str(VALIDATION_END),
            "recent_start": str(RECENT_START),
        },
        seed=TRIAL_SEED,
        preregistration_sha256=prereg_hash,
    )

    prepared_full = _prepare(runtime, service, panel, START, END)
    prepared_validation = _prepare(
        runtime, service, panel, VALIDATION_START, VALIDATION_END
    )
    prepared_recent = _prepare(runtime, service, panel, RECENT_START, END)

    def run(score_field: str, sizing: str, start: date, end: date, cost: str) -> dict[str, Any]:
        prepared = (
            prepared_full
            if (start, end) == (START, END)
            else prepared_validation
            if (start, end) == (VALIDATION_START, VALIDATION_END)
            else prepared_recent
        )
        return _run_window(
            runtime,
            service,
            prepared,
            score_field=score_field,
            sizing=sizing,
            start=start,
            end=end,
            cost_label=cost,
            label=f"{score_field}_{sizing}_{start}_{end}_{cost}",
        )

    conditional_full = {cost: run("score", "equal", START, END, cost) for cost in COSTS}
    conditional_recent = {cost: run("score", "equal", RECENT_START, END, cost) for cost in COSTS}
    conditional_validation = run(
        "score", "equal", VALIDATION_START, VALIDATION_END, "2x"
    )
    static_full = {cost: run("core_score", "equal", START, END, cost) for cost in COSTS}
    static_recent = {cost: run("core_score", "equal", RECENT_START, END, cost) for cost in COSTS}
    static_validation = run(
        "core_score", "equal", VALIDATION_START, VALIDATION_END, "2x"
    )
    conditional_vol14_full = run("score", "vol14", START, END, "2x")
    conditional_vol14_recent = run("score", "vol14", RECENT_START, END, "2x")
    conditional_vol14_validation = run(
        "score", "vol14", VALIDATION_START, VALIDATION_END, "2x"
    )

    primary_relative = _relative_metrics(
        conditional_full["2x"],
        conditional_recent["2x"],
        conditional_validation,
        hs300,
        equal_weight,
    )
    control_relative = _relative_metrics(
        static_full["2x"],
        static_recent["2x"],
        static_validation,
        hs300,
        equal_weight,
    )
    vol14_relative = _relative_metrics(
        conditional_vol14_full,
        conditional_vol14_recent,
        conditional_vol14_validation,
        hs300,
        equal_weight,
    )
    primary = {"relative": primary_relative}
    control = {"relative": control_relative}
    gate = _gate(
        primary,
        control,
        conditional_full,
        {"2x": conditional_validation},
        {"2x": conditional_recent["2x"]},
        hs300,
        equal_weight,
    )
    core_pass = bool(gate["primary_defensive_gate"]["hard_gates_pass"])
    conclusion = (
        "admitted_for_research"
        if gate["pass"] and core_pass
        else "watch_only"
        if core_pass
        else "rejected"
    )

    gbm_result = run_gbm(panel, runtime["industries"])
    excess = _daily_excess(conditional_full["2x"]["curve"], hs300)
    p_value = _excess_p_value(excess)

    with tempfile.TemporaryDirectory(prefix="r578_plots_") as raw_dir:
        plot_dir = Path(raw_dir)
        distribution = plot_gbm_distribution(
            gbm_result["summary"]["summary"],
            plot_dir / "r578_macro_gated_gbm_distribution.png",
        )
        constraints_plot = plot_gbm_constraints(
            gbm_result["summary"]["cost_summary"],
            plot_dir / "r578_macro_gated_gbm_constraints.png",
        )
        artifacts = [
            {
                "kind": "gbm_distribution",
                "path": distribution.name,
                "sha256": sha256(distribution),
            },
            {
                "kind": "gbm_constraints",
                "path": constraints_plot.name,
                "sha256": sha256(constraints_plot),
            },
        ]
        parameter_receipt = {
            "status": "not_applicable",
            "reason": "R577A pair set and macro thresholds are frozen; no parameter search.",
        }
        receipt = build_standard_validation_receipt(
            gbm_result["summary"], parameter_receipt, artifacts=artifacts
        )
        checked = check_standard_validation_constraints(
            receipt, research_type=RESEARCH_TYPE
        )
        if not checked["pass"]:
            raise RuntimeError(
                f"R578 standard validation failed: {checked['errors']}"
            )

        def public(run_row: dict[str, Any], comparison: dict[str, Any]) -> dict[str, Any]:
            return {
                "label": run_row["label"],
                "start": run_row["start"],
                "end": run_row["end"],
                "cost": run_row["cost"],
                "stats": run_row["stats"],
                "trade_count": run_row["trade_count"],
                "formal_evidence": run_row["formal_evidence"],
                "comparison": comparison,
            }

        variants = {
            "conditional_equal": {
                "full": {cost: public(conditional_full[cost], primary_relative["full_comparison"]) for cost in COSTS},
                "recent": {cost: public(conditional_recent[cost], primary_relative["recent_comparison"]) for cost in COSTS},
                "validation": public(conditional_validation, primary_relative["validation_comparison"]),
            },
            "static_equal": {
                "full": {cost: public(static_full[cost], control_relative["full_comparison"]) for cost in COSTS},
                "recent": {cost: public(static_recent[cost], control_relative["recent_comparison"]) for cost in COSTS},
                "validation": public(static_validation, control_relative["validation_comparison"]),
            },
            "conditional_vol14": {
                "full": {"2x": public(conditional_vol14_full, vol14_relative["full_comparison"])},
                "recent": {"2x": public(conditional_vol14_recent, vol14_relative["recent_comparison"])},
                "validation": public(conditional_vol14_validation, vol14_relative["validation_comparison"]),
            },
        }
        payload = {
            "research_id": RESEARCH_ID,
            "research_type": RESEARCH_TYPE,
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "design": scientific_design(),
            "coverage": coverage,
            "variants": variants,
            "relative_metrics": primary_relative,
            "control_relative_metrics": control_relative,
            "vol14_relative_metrics": vol14_relative,
            "gate": gate,
            "gbm": gbm_result,
            "standard_validation": receipt,
            "conclusion": conclusion,
            "p_value": p_value,
            "trial": trial.__dict__,
            "known_limits": [
                "Pre-freeze engineering smoke tests observed aggregate full/validation/recent metrics for conditional vs static and equal vs vol-target sizing; no factor weights, pair set, thresholds, windows, or gates were changed afterward.",
                "R577A confirmed the pairs on the same historical sample; this is not independent out-of-sample evidence.",
                "Macro states are persistent by construction; the yearly capture proxy is not a daily tracking-error estimate.",
                "GBM validates risk mechanics only and cannot prove financial alpha.",
                "HS300 membership and industry history are reconstruction proxies, not strict PIT vintages.",
                "Equal sizing is the primary relative-return variant; the 14% vol target is a risk-managed secondary variant.",
                "No active version, orders, paper targets, or leverage are produced.",
                "5x cost is warning-only; 2x is baseline and 3x is the stress gate.",
            ],
            "negative_knowledge": list(gate["failed"]),
            "output_policy": scientific_design()["output_policy"],
        }
        result_envelope = ResearchResultEnvelope.model_validate(
            {
                "schema_version": 1,
                "research_id": RESEARCH_ID,
                "research_type": RESEARCH_TYPE,
                "runner": RUNNER,
                "runner_sha256": sha256(Path(__file__).resolve()),
                "preregistration_sha256": prereg_hash,
                "generated_at": payload["generated_at"],
                "conclusion": conclusion,
                "gate_results": gate,
                "metrics": {
                    "design": payload["design"],
                    "coverage": coverage,
                    "variants": variants,
                    "relative_metrics": primary_relative,
                    "control_relative_metrics": control_relative,
                    "vol14_relative_metrics": vol14_relative,
                    "gate": gate,
                    "gbm": gbm_result,
                    "standard_validation": receipt,
                    "p_value": p_value,
                    "trial": trial.__dict__,
                },
                "source_result_hashes": [
                    sha256(R577A_RESULT),
                    sha256(R576_RESULT),
                    sha256(R577_RESULT),
                ],
                "formal_evidence": conditional_full["2x"]["formal_evidence"],
                "known_limits": payload["known_limits"],
                "negative_knowledge": payload["negative_knowledge"],
                "output_policy": payload["output_policy"],
            }
        )
        published = publish_research_artifacts(
            DATA,
            preregistration_path=PREREG,
            result=result_envelope,
            markdown=_render_markdown(payload),
            operation="r578_macro_gated_portfolio_published",
            attachments=[
                (distribution.name, distribution.read_bytes()),
                (constraints_plot.name, constraints_plot.read_bytes()),
            ],
        )
        registry.record_results(
            [
                {
                    "trial_id": trial.trial_id,
                    "p_value": p_value,
                    "result_sha256": published.result_sha256,
                }
            ],
            trial_family=TRIAL_FAMILY,
        )
        closure = registry.close_family(TRIAL_FAMILY)
        payload["published"] = published.__dict__
        payload["trial_closure"] = closure
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    if args.freeze_preregistration:
        path = freeze_preregistration(ROOT)
        print(json.dumps({"preregistration": path.relative_to(ROOT).as_posix()}))
        return 0
    if args.preflight:
        print(
            json.dumps(
                {
                    "design": scientific_design(),
                    "policy": policy_document(),
                    "policy_sha256": policy_sha256(),
                    "policy_version": POLICY_VERSION,
                },
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
        )
        return 0
    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R578 result already exists; refusing overwrite")
    payload = run_study(ROOT)
    print(
        json.dumps(
            {
                "conclusion": payload["conclusion"],
                "gate": payload["gate"],
                "relative_metrics": {
                    key: payload["relative_metrics"][key]
                    for key in (
                        "excess_hs300_annual",
                        "excess_hs300_recent",
                        "validation_excess_hs300_annual",
                        "excess_sharpe",
                        "downside_capture",
                        "upside_capture",
                    )
                },
                "control_relative_metrics": {
                    key: payload["control_relative_metrics"][key]
                    for key in (
                        "excess_hs300_annual",
                        "excess_hs300_recent",
                        "validation_excess_hs300_annual",
                    )
                },
                "published": payload["published"],
            },
            ensure_ascii=False,
            indent=2,
            default=str,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
