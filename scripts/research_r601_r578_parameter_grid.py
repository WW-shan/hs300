#!/usr/bin/env python3
"""R601: R578 macro-gated portfolio parameter grid.

Diagnostic portfolio simulation, not project-formal evidence.  The study
freezes the R578 score (null-as-zero semantics), scans a 27-point
max_positions x industry_cap x max_hold_days grid on the training window,
selects one primary on train only, and uses validation only as a
confirmation gate.  Recent results are disclosure only.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import statistics
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.backtest import stats_v2  # noqa: E402
from app.factor_research.evidence_guard import require_formal_evidence  # noqa: E402
from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
)
from app.factor_research.standard_parameter_mc import (  # noqa: E402
    bootstrap_equity_curve,
    build_standard_parameter_artifacts,
    select_standard_parameter,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)

RESEARCH_ID = "R601"
RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_CLASSIFICATION = "diagnostic_custom_simulation"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r601_r578_parameter_grid_preregistration.json"
)
RUNNER = "scripts/research_r601_r578_parameter_grid.py"

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r601_r578_parameter_grid_result.json"
MARKDOWN = RESEARCH / "r601_r578_parameter_grid_result.md"

R578_RESULT = RESEARCH / "r578_macro_gated_portfolio_result.json"
R578_PREREG = RESEARCH / "r578_macro_gated_portfolio_preregistration.json"
R578_RUNNER = ROOT / "scripts" / "research_r578_macro_gated_portfolio.py"
R533_RUNNER = ROOT / "scripts" / "research_r533_core_formal_portfolio.py"
R542_RUNNER = ROOT / "scripts" / "research_r542_recent_failure_attribution.py"
R545_RUNNER = ROOT / "scripts" / "research_r545_stable7_risk_budget.py"
R554_RUNNER = ROOT / "scripts" / "research_r554_industry_neutral_confirmation.py"

START = date(2022, 5, 5)
TRAIN_END = date(2024, 12, 31)
VALIDATION_START = date(2025, 1, 1)
VALIDATION_END = date(2025, 10, 13)
RECENT_START = date(2025, 10, 14)
END = date(2026, 11, 5)

POSITIONS = (5, 10, 15)
INDUSTRY_CAPS = (2, 3, 4)
HOLD_DAYS = (40, 60, 80)
DEFAULT_PARAMS = {
    "max_positions": 10,
    "industry_cap": 3,
    "max_hold_days": 60,
}
FIXED_PARAMETERS = {
    "stop_loss": -0.12,
    "trailing_stop": None,
    "entry_score": 70.0,
    "exit_score": 40.0,
    "top_rank": 20,
    "max_new_positions_per_day": None,
    "position_sizing": "equal",
    "max_exposure_pct": 1.0,
    "support_threshold": 0.5,
    "min_active_factors": 2,
    "score_semantics": "r578_null_as_zero",
}
NW_LAG = 20
BH_Q_MAX = 0.20
MIN_TRAIN_EXCESS = 0.0
MAX_TRAIN_MDD = -0.18
MIN_TRAIN_TRADES = 30
FULL_3X_EXCESS_MIN = 0.06
BOOTSTRAP_BLOCK = 20
BOOTSTRAP_PATHS = 2000
INITIAL_CAPITAL = 1_000_000.0
COSTS = ("2x", "3x", "5x")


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
R533 = _load_module("research_r533_core_formal_portfolio")
R542 = _load_module("research_r542_recent_failure_attribution")
R545 = _load_module("research_r545_stable7_risk_budget")
R554 = _load_module("research_r554_industry_neutral_confirmation")


def _write_immutable(path: Path, raw: bytes) -> None:
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        raise FileExistsError(f"immutable research artifact already exists: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    path.with_name(path.name + ".sha256").write_text(
        f"{hashlib.sha256(raw).hexdigest()}  {path.name}\n", encoding="ascii"
    )


def parameter_grid() -> list[dict[str, Any]]:
    return [
        {
            "parameter": f"p{positions}_cap{industry_cap}_h{hold_days}",
            "max_positions": positions,
            "industry_cap": industry_cap,
            "max_hold_days": hold_days,
        }
        for positions in POSITIONS
        for industry_cap in INDUSTRY_CAPS
        for hold_days in HOLD_DAYS
    ]


def _param_id(params: dict[str, Any]) -> str:
    return (
        f"p{int(params['max_positions'])}"
        f"_cap{int(params['industry_cap'])}"
        f"_h{int(params['max_hold_days'])}"
    )


def _input_hashes() -> dict[str, str]:
    r578_prereg = json.loads(R578_PREREG.read_text(encoding="utf-8"))
    hashes = dict(r578_prereg.get("input_hashes") or {})
    hashes.update(
        {
            "r578_result": sha256(R578_RESULT),
            "r578_runner": sha256(R578_RUNNER),
            "r578_preregistration": sha256(R578_PREREG),
        }
    )
    return hashes


def _known_limits() -> list[str]:
    return [
        "This is a diagnostic portfolio simulation, not project_formal evidence; it does not establish tradability, capacity, or production readiness.",
        "The R578 score uses null-as-zero macro voting in build_score_panel(); score_semantics is frozen to r578_null_as_zero and R599 null-aware voting is not used.",
        "R578's 73-pair set comes from R577A on the same historical sample; this is not independent out-of-sample evidence.",
        "The recent window has already been observed repeatedly and is disclosure only.",
        "The R526 HS300 membership and industry history are reconstruction proxies, not strict provider PIT vintages.",
        "The final admission cap is watch_only; active_version remains null and no orders or paper targets are generated.",
        "5x cost is warning-only; 2x is baseline and 3x is the stress gate.",
        "Turnover is defined as entry notional divided by initial capital and years; it excludes exit notional and is comparable to R584/R586's definition.",
        "GBM standard validation is not applicable for this diagnostic_simulation parameter-grid study; the parameter Monte Carlo receipt is the applicable standard validation.",
    ]


def scientific_design() -> dict[str, Any]:
    return {
        "question": (
            "Within the frozen R578 73-pair macro-gated score, is there a "
            "train-identifiable, validation-confirmed platform across "
            "max_positions, industry_cap, and max_hold_days that improves "
            "annual HS300 excess return versus the R578 default p10/h60/cap3?"
        ),
        "hypothesis": (
            "A local parameter platform, rather than a single train optimum, "
            "can preserve the R578 excess-return objective after validation "
            "confirmation; but any result remains diagnostic and watch_only "
            "because the sample is not independent OOS."
        ),
        "audit_research_classification": RESEARCH_CLASSIFICATION,
        "contract_research_type": RESEARCH_TYPE,
        "score_source": "R578.build_score_panel(score_field=score)",
        "score_semantics": FIXED_PARAMETERS["score_semantics"],
        "windows": {
            "start": str(START),
            "train_end": str(TRAIN_END),
            "validation_start": str(VALIDATION_START),
            "validation_end": str(VALIDATION_END),
            "recent_start": str(RECENT_START),
            "end": str(END),
        },
        "grid": {
            "max_positions": list(POSITIONS),
            "industry_cap": list(INDUSTRY_CAPS),
            "max_hold_days": list(HOLD_DAYS),
            "grid_size": len(parameter_grid()),
            "default": dict(DEFAULT_PARAMS),
        },
        "fixed_parameters": dict(FIXED_PARAMETERS),
        "execution": {
            "matching": "open_t+1",
            "cost_multiplier": 2,
            "cost_stress_multiplier": 3,
            "cost_warning_multiplier": 5,
            "leverage": "none",
            "max_exposure_pct": 1.0,
            "initial_capital": INITIAL_CAPITAL,
            "benchmark": "hs300_index_000300_sh",
            "secondary_benchmark": "hs300_equal_weight_pit",
            "excess_definition": (
                "annualize(strategy total return - benchmark total return), "
                "matching R578/R554 arithmetic excess"
            ),
        },
        "statistics": {
            "incremental_series": "daily variant return minus default p10/h60/cap3 return, aligned by date",
            "newey_west_lag": NW_LAG,
            "p_value": "one_sided_positive_normal_from_newey_west_t",
            "multiple_testing": "benjamini_hochberg_across_27_grid_points_default_p_1",
            "selection_window": "train",
            "validation_window": "primary_only",
            "recent_used_for_selection": False,
        },
        "gates": {
            "train_excess_positive": True,
            "train_mdd_min": MAX_TRAIN_MDD,
            "train_trades_min": MIN_TRAIN_TRADES,
            "train_bh_q_max": BH_Q_MAX,
            "validation_excess_positive": True,
            "validation_beats_default": True,
            "full_3x_excess_min": FULL_3X_EXCESS_MIN,
            "final_admission_cap": "watch_only",
            "known_limits": _known_limits(),
        },
        "standard_validation": {
            "schema_version": 1,
            "suite_version": "v1",
            "gbm": {
                "required": False,
                "status": "not_applicable",
                "reason": "R601 is a diagnostic_simulation parameter-grid study; no GBM standard-validation claim is made.",
            },
            "parameter_mc": {
                "required": True,
                "status": "complete",
                "selection_policy": "train_select_validation_confirm",
                "grid_size": len(parameter_grid()),
                "recent_used_for_selection": False,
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
    root = Path(root)
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        raise FileExistsError(f"R601 preregistration already exists: {PREREG}")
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
        "data_source": "project_data_r578_panel_r526_pit",
        "input_hashes": _input_hashes(),
        "parameters": design,
        "sample": design["windows"],
        "execution": {
            "matching": design["execution"]["matching"],
            "cost_multiplier": design["execution"]["cost_multiplier"],
            "cost_stress_multiplier": design["execution"]["cost_stress_multiplier"],
            "cost_warning_multiplier": design["execution"]["cost_warning_multiplier"],
            "leverage": design["execution"]["leverage"],
            "max_exposure_pct": design["execution"]["max_exposure_pct"],
        },
        "gates": design["gates"],
        "falsification_checks": [
            "score_frozen_to_r578_build_score_panel_null_as_zero",
            "grid_frozen_to_27_points",
            "train_only_primary_selection",
            "validation_used_only_for_primary_confirmation",
            "recent_used_for_disclosure_only",
            "bh_fdr_family_is_27_with_default_p_1",
            "no_validation_reselection",
            "formal_run_manifest_bound_for_every_backtest",
            "active_version_orders_and_paper_targets_disabled",
        ],
        "output_policy": design["output_policy"],
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    ResearchPreregistration.model_validate(payload)
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    _write_immutable(PREREG, raw)
    return PREREG


def _verify_binding(root: Path = ROOT) -> None:
    root = Path(root)
    verify_sidecar(root / RESEARCH_PREREGISTRATION)
    prereg = json.loads((root / RESEARCH_PREREGISTRATION).read_text(encoding="utf-8"))
    if prereg["runner_sha256"] != sha256(Path(__file__).resolve()):
        raise RuntimeError("R601 runner hash no longer matches preregistration")
    if prereg["input_hashes"] != _input_hashes():
        raise RuntimeError("R601 input hashes changed")
    if int(prereg["parameters"]["grid"]["grid_size"]) != len(parameter_grid()):
        raise RuntimeError("R601 grid size changed")
    for path in (R578_RESULT, R578_PREREG):
        verify_sidecar(path)
    R578._verify_binding(root)


def _prepare(
    p5: Any,
    service: Any,
    runtime: dict[str, Any],
    panel: pl.DataFrame,
    *,
    start: date,
    end: date,
    max_hold_days: int,
) -> Any:
    seed = p5.portfolio._backtest_config(
        {"score": 1.0},
        {"score": "high"},
        start=start,
        end=end,
        max_positions=20,
        cost=p5.portfolio._cost_parameters("2x"),
        max_hold_days=max_hold_days,
    )
    seed.symbols = list(runtime["symbols"])
    seed.hs300 = False
    seed.overrides = {
        **(seed.overrides or {}),
        "stop_loss": FIXED_PARAMETERS["stop_loss"],
        "trailing_stop": FIXED_PARAMETERS["trailing_stop"],
    }
    prepared = service.prepare_matrix_optimization([seed])
    return p5._extend_prepared_with_panel(prepared, panel, ["score", "core_score"])


def _formal_evidence(evidence: dict[str, Any]) -> dict[str, Any]:
    status = evidence.get("formal_status") or {}
    return {
        "schema_version": status.get("schema_version"),
        "run_id": status.get("run_id"),
        "persistence": status.get("persistence"),
        "lookahead": status.get("lookahead"),
        "execution_timing": status.get("execution_timing"),
        "manifest_path": status.get("manifest_path"),
        "manifest_sha256": status.get("manifest_sha256"),
    }


def _formal_ok(evidence: dict[str, Any] | None) -> bool:
    if not isinstance(evidence, dict):
        return False
    return (
        evidence.get("persistence") == "saved"
        and evidence.get("lookahead") == "passed"
        and evidence.get("execution_timing") == "passed"
        and isinstance(evidence.get("manifest_sha256"), str)
        and len(evidence["manifest_sha256"]) == 64
    )


def _run_window(
    p5: Any,
    service: Any,
    runtime: dict[str, Any],
    prepared: Any,
    *,
    positions: int,
    industry_cap: int,
    hold_days: int,
    start: date,
    end: date,
    cost_label: str,
    label: str,
) -> dict[str, Any]:
    config = R533.build_formal_config(
        p5,
        prepared,
        start=start,
        end=end,
        max_positions=positions,
        max_hold_days=hold_days,
        cost_label=cost_label,
        score_field="score",
    )
    config.overrides = {
        **(config.overrides or {}),
        "stop_loss": FIXED_PARAMETERS["stop_loss"],
        "trailing_stop": FIXED_PARAMETERS["trailing_stop"],
    }
    config.params = {
        **(config.params or {}),
        "industry_by_symbol": runtime["industries"],
        "max_industry_positions": industry_cap,
    }
    config.max_exposure_pct = FIXED_PARAMETERS["max_exposure_pct"]
    config.position_sizing = FIXED_PARAMETERS["position_sizing"]
    config.position_policy = None
    config.position_policy_params = None
    if prepared.signature != service._matrix_prepare_signature(config):
        raise RuntimeError(f"R601:{label}: prepared signature mismatch")
    result = service.run_with_evidence(config, prepared=prepared)
    evidence = require_formal_evidence(result, label=f"R601:{label}", data_dir=DATA)
    if result.error:
        raise RuntimeError(f"R601:{label}: {result.error}")
    trades = [
        trade if isinstance(trade, dict) else service._trade_to_dict(trade)
        for trade in result.trades
    ]
    return {
        "label": label,
        "start": str(start),
        "end": str(end),
        "cost": cost_label,
        "params": {
            "max_positions": positions,
            "industry_cap": industry_cap,
            "max_hold_days": hold_days,
        },
        "stats": p5._select_stats(result.stats),
        "trade_count": len(trades),
        "curve": list(result.equity_curve),
        "trades": trades,
        "formal_evidence": _formal_evidence(evidence),
    }


def _turnover(run: dict[str, Any], observations: int) -> float:
    years = observations / 252.0
    if years <= 0:
        return 0.0
    entry_value = sum(
        abs(float(trade.get("entry_value") or 0.0))
        for trade in run.get("trades", [])
        if isinstance(trade, dict)
    )
    return round(entry_value / INITIAL_CAPITAL / years, 10)


def _metrics(
    run: dict[str, Any],
    hs300: dict[str, float],
    equal_weight: dict[str, float],
) -> dict[str, Any]:
    comparison = R554._period_comparison(run, hs300, equal_weight)
    observations = int(comparison["returns_observations"])
    stats = run["stats"]
    annual_excess_hs300 = R578._annualize(float(comparison["excess_hs300"]), observations)
    annual_excess_equal_weight = R578._annualize(
        float(comparison["excess_equal_weight"]), observations
    )
    return {
        "label": run["label"],
        "start": run["start"],
        "end": run["end"],
        "cost": run["cost"],
        "params": run["params"],
        "observations": observations,
        "total_return": round(float(stats.get("total_return") or 0.0), 10),
        "annual_return": round(float(stats.get("annual_return") or 0.0), 10),
        "annual_excess_hs300": round(annual_excess_hs300, 10),
        "annual_excess_equal_weight": round(annual_excess_equal_weight, 10),
        "sharpe": round(float(stats.get("sharpe") or 0.0), 10),
        "max_drawdown": round(float(stats.get("max_drawdown") or 0.0), 10),
        "trade_count": int(run.get("trade_count") or 0),
        "avg_exposure": round(float(stats.get("avg_exposure") or 0.0), 10),
        "turnover": _turnover(run, observations),
        "curve_sha256": comparison["curve_sha256"],
        "comparison": {
            key: comparison[key]
            for key in (
                "strategy_return",
                "hs300_return",
                "equal_weight_hs300_return",
                "excess_hs300",
                "excess_equal_weight",
                "returns_observations",
            )
        },
        "formal_evidence": run["formal_evidence"],
        "stats": stats,
    }


def _daily_delta(variant: dict[str, Any], default: dict[str, Any]) -> list[float]:
    variant_returns = R554._curve_returns(variant["curve"])
    default_returns = R554._curve_returns(default["curve"])
    dates = sorted(set(variant_returns).intersection(default_returns))
    return [variant_returns[day] - default_returns[day] for day in dates]


def _nw_one_sided(values: list[float]) -> dict[str, Any]:
    if len(values) <= NW_LAG + 2:
        return {"n_dates": len(values), "mean_daily_delta": None, "nw_t": None, "p_value": None}
    result = stats_v2.newey_west_t(values, lag=NW_LAG)
    if result is None:
        return {"n_dates": len(values), "mean_daily_delta": None, "nw_t": None, "p_value": None}
    t_stat, mean, _ = result
    return {
        "n_dates": len(values),
        "mean_daily_delta": round(float(mean), 10),
        "nw_t": round(float(t_stat), 8),
        "p_value": round(
            float(min(1.0, max(0.0, 0.5 * math.erfc(float(t_stat) / math.sqrt(2.0))))),
            10,
        ),
    }


def _distance_to_default(params: dict[str, Any]) -> float:
    return round(
        abs(int(params["max_positions"]) - int(DEFAULT_PARAMS["max_positions"])) / 5.0
        + abs(int(params["industry_cap"]) - int(DEFAULT_PARAMS["industry_cap"])) / 1.0
        + abs(int(params["max_hold_days"]) - int(DEFAULT_PARAMS["max_hold_days"])) / 20.0,
        10,
    )


def _neighbor_stats(point: dict[str, Any], by_key: dict[tuple[int, int, int], dict[str, Any]]) -> dict[str, Any]:
    neighbors: list[dict[str, Any]] = []
    params = point["params"]
    axes = (
        ("max_positions", POSITIONS),
        ("industry_cap", INDUSTRY_CAPS),
        ("max_hold_days", HOLD_DAYS),
    )
    for key, values in axes:
        index = values.index(int(params[key]))
        for neighbor_index in (index - 1, index + 1):
            if 0 <= neighbor_index < len(values):
                other = dict(params)
                other[key] = values[neighbor_index]
                neighbor = by_key.get(
                    (
                        int(other["max_positions"]),
                        int(other["industry_cap"]),
                        int(other["max_hold_days"]),
                    )
                )
                if neighbor is not None:
                    neighbors.append(neighbor)
    economic = [
        row
        for row in neighbors
        if float(row["train"]["annual_excess_hs300"]) > MIN_TRAIN_EXCESS
        and float(row["train"]["max_drawdown"]) >= MAX_TRAIN_MDD
        and int(row["train"]["trade_count"]) >= MIN_TRAIN_TRADES
    ]
    if not neighbors:
        return {"neighbors": 0, "neighbor_pass_rate": 0.0, "neighbor_median_sharpe": None, "neighbor_median_excess": None}
    return {
        "neighbors": len(neighbors),
        "neighbor_pass_rate": round(len(economic) / len(neighbors), 10),
        "neighbor_median_sharpe": round(
            float(statistics.median(float(row["train"]["sharpe"]) for row in neighbors)), 10
        ),
        "neighbor_median_excess": round(
            float(statistics.median(float(row["train"]["annual_excess_hs300"]) for row in neighbors)), 10
        ),
    }


def _selection_key(point: dict[str, Any]) -> tuple[float, float, float, float, float, float]:
    return (
        float(point.get("neighbor_pass_rate") or 0.0),
        float(point.get("neighbor_median_sharpe") if point.get("neighbor_median_sharpe") is not None else -1e9),
        float(point.get("neighbor_median_excess") if point.get("neighbor_median_excess") is not None else -1e9),
        float(point["train"]["sharpe"]),
        float(point["train"]["annual_excess_hs300"]),
        -float(point["distance_to_default"]),
    )


def standard_parameter_mc_diagnostic(points: list[dict[str, Any]]) -> dict[str, Any]:
    """Run the generic selector as a diagnostic only.

    The generic selector does not know about R601's BH-first gate.  Its output
    is retained as a comparator and never replaces the R601 primary choice.
    """
    constraints = {
        "min_train_annual": 0.0,
        "max_mdd": MAX_TRAIN_MDD,
        "min_trades": MIN_TRAIN_TRADES,
        "require_validation_positive": False,
        "require_plateau": False,
        "require_cost_monotonic": False,
        "center": {
            "max_positions": int(DEFAULT_PARAMS["max_positions"]),
            "industry_cap": int(DEFAULT_PARAMS["industry_cap"]),
            "max_hold_days": int(DEFAULT_PARAMS["max_hold_days"]),
        },
    }
    selection = select_standard_parameter(points, constraints)
    return {
        "status": "diagnostic_only",
        "selection_policy": selection["selection_policy"],
        "recent_used_for_selection": False,
        "not_used_for_bh_first_gate": True,
        "grid_size": selection["grid_size"],
        "constraints": selection["constraints"],
        "selected": selection["selected"],
        "eligible": selection["eligible"],
        "rejected": selection["rejected"],
    }


def _public_point(point: dict[str, Any]) -> dict[str, Any]:
    return {
        "parameter": point["parameter"],
        "params": point["params"],
        "train": point["train"],
        "p_value": point.get("p_value"),
        "q_value": point.get("q_value"),
        "eligible": bool(point.get("eligible")),
        "neighbor_pass_rate": point.get("neighbor_pass_rate"),
        "neighbor_median_sharpe": point.get("neighbor_median_sharpe"),
        "neighbor_median_excess": point.get("neighbor_median_excess"),
        "neighbors": point.get("neighbors"),
        "distance_to_default": point.get("distance_to_default"),
    }


def _gate(
    *,
    points: list[dict[str, Any]],
    selected: dict[str, Any] | None,
    primary_validation: dict[str, Any] | None,
    default_validation: dict[str, Any] | None,
    full: dict[str, dict[str, Any]],
    recent: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    train_formal_all = all(_formal_ok(row["train"].get("formal_evidence")) for row in points)
    detail_formal = all(
        _formal_ok(row.get("formal_evidence"))
        for row in [
            primary_validation,
            default_validation,
            *full.values(),
            *recent.values(),
        ]
        if isinstance(row, dict)
    )
    checks = {
        "train_grid_complete": len(points) == len(parameter_grid()),
        "primary_selected": selected is not None,
        "validation_available": primary_validation is not None and default_validation is not None,
        "validation_excess_positive": bool(
            primary_validation
            and float(primary_validation["annual_excess_hs300"]) > 0.0
        ),
        "validation_beats_default": bool(
            primary_validation
            and default_validation
            and float(primary_validation["annual_excess_hs300"])
            > float(default_validation["annual_excess_hs300"])
        ),
        "full_3x_excess_ge_6pct": bool(
            full.get("3x")
            and float(full["3x"]["annual_excess_hs300"]) >= FULL_3X_EXCESS_MIN
        ),
        "formal_evidence_all_passed": train_formal_all and detail_formal,
        "no_leverage_max_exposure": all(
            float(row["avg_exposure"]) <= 1.0
            for row in [*[point["train"] for point in points], *full.values(), *recent.values()]
            if isinstance(row, dict)
        ),
    }
    failed = [name for name, value in checks.items() if not value]
    return {
        "pass": not failed,
        "checks": checks,
        "failed": failed,
        "research_gate_conclusion": "watch_only" if not failed else "rejected",
        "final_admission_cap": "watch_only",
        "full_3x_excess_min": FULL_3X_EXCESS_MIN,
        "default_validation_reference_annual_excess_hs300": (
            default_validation.get("annual_excess_hs300") if default_validation else None
        ),
    }


def _render_markdown(payload: dict[str, Any]) -> str:
    lines = [
        "# R601 R578 组合参数网格",
        "",
        "> research_type=`diagnostic_simulation`；不是 `project_formal`。训练选参、验证只确认 primary、近期仅披露。",
        "> score_semantics=`r578_null_as_zero`；基线 R578 result SHA-256 绑定见结果 JSON。",
        "",
        "## 结论",
        "",
        f"- 合同结论：`{payload['conclusion']}`",
        f"- research gate：`{payload['gate']['research_gate_conclusion']}`",
        f"- 最终准入上限：`{payload['gate']['final_admission_cap']}`",
        f"- 网格：{len(payload['points'])} 点；train 2x 全部运行。",
        "",
        "## 训练摘要",
        "",
        "| 参数 | 持仓 | 行业上限 | 持有 | 年化 | 年化超额 HS300 | 年化超额等权 | p | q | MDD | 交易 | 换手 | 平均敞口 | 资格 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for point in payload["points"]:
        train = point["train"]
        lines.append(
            f"| {point['parameter']} | {point['params']['max_positions']} | "
            f"{point['params']['industry_cap']} | {point['params']['max_hold_days']} | "
            f"{train['annual_return']:.2%} | {train['annual_excess_hs300']:.2%} | "
            f"{train['annual_excess_equal_weight']:.2%} | "
            f"{_fmt(point['p_value'])} | {_fmt(point['q_value'])} | "
            f"{train['max_drawdown']:.2%} | {train['trade_count']} | "
            f"{train['turnover']:.2f}x | {train['avg_exposure']:.2%} | "
            f"{'是' if point['eligible'] else '否'} |"
        )
    lines += [
        "",
        "## Primary 选择",
        "",
    ]
    if payload["selection"]["selected"] is None:
        lines += ["- 无候选通过训练资格与 BH q 门槛；未进入 validation。"]
    else:
        selected = payload["selection"]["selected"]
        lines += [
            f"- 参数：`{selected['parameter']}`",
            f"- params：`{json.dumps(selected['params'], ensure_ascii=False, sort_keys=True)}`",
            f"- 邻居数：{selected.get('neighbors')}；邻居通过率：{selected.get('neighbor_pass_rate')}；"
            f"邻居 Sharpe 中位数：{_fmt(selected.get('neighbor_median_sharpe'))}；"
            f"邻居超额中位数：{_fmt(selected.get('neighbor_median_excess'))}",
            f"- 训练年化：{selected['train']['annual_return']:.2%}；训练超额：{selected['train']['annual_excess_hs300']:.2%}；"
            f"训练 MDD：{selected['train']['max_drawdown']:.2%}；训练交易：{selected['train']['trade_count']}；"
            f"BH q：{_fmt(selected['q_value'])}",
            "",
            "## Validation 与 Primary 结果",
            "",
            "| 窗口 | 成本 | 年化 | 年化超额 HS300 | 年化超额等权 | Sharpe | MDD | 交易 | 换手 | 平均敞口 |",
            "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
        for label, row in (
            ("primary validation", payload["validation"]["primary"]),
            ("default validation", payload["validation"]["default"]),
        ):
            if row:
                lines.append(_run_row(label, row))
        if payload["full"]:
            for cost in COSTS:
                if cost in payload["full"]:
                    lines.append(_run_row(f"primary full {cost}", payload["full"][cost]))
        if payload["recent"]:
            for cost in COSTS:
                if cost in payload["recent"]:
                    lines.append(_run_row(f"primary recent {cost}", payload["recent"][cost]))
    lines += [
        "",
        "## Gate",
        "",
        "| 检查 | 结果 |",
        "| --- | --- |",
    ]
    for name, value in payload["gate"]["checks"].items():
        lines.append(f"| {name} | {'通过' if value else '未过'} |")
    lines += [
        "",
        f"- 失败项：{payload['gate']['failed']}",
        "",
        "## Standard Validation",
        "",
        f"- GBM：`{payload['standard_validation']['gbm'].get('status')}` — {payload['standard_validation']['gbm'].get('reason')}",
        f"- parameter_mc：`{payload['standard_validation']['parameter_mc'].get('status')}`",
        f"- grid_size：{payload['standard_validation']['parameter_mc'].get('grid_size')}",
        f"- selection_policy：`{payload['standard_validation']['parameter_mc'].get('selection_policy')}`",
        f"- recent_used_for_selection：{payload['standard_validation']['parameter_mc'].get('recent_used_for_selection')}",
        "",
        "## 已知限制",
        "",
        *[f"- {item}" for item in payload["known_limits"]],
        "",
    ]
    return "\n".join(lines).rstrip() + "\n"


def _fmt(value: Any) -> str:
    if value is None:
        return "—"
    return f"{float(value):.6f}"


def _run_row(label: str, row: dict[str, Any]) -> str:
    return (
        f"| {label} | {row['cost']} | {row['annual_return']:.2%} | "
        f"{row['annual_excess_hs300']:.2%} | {row['annual_excess_equal_weight']:.2%} | "
        f"{row['sharpe']:.2f} | {row['max_drawdown']:.2%} | {row['trade_count']} | "
        f"{row['turnover']:.2f}x | {row['avg_exposure']:.2%} |"
    )


def run_study(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    _verify_binding(root)
    print("R601: building R578 score panel", flush=True)
    panel, candidate_panel, coverage = R578.build_score_panel(root)
    print(f"R601: panel rows={coverage['rows']} dates={coverage['date_min']}..{coverage['date_max']}", flush=True)
    runtime = R542.load_runtime(root)
    p5 = runtime["p5"]
    service = p5.portfolio._service()
    hs300 = R554._load_hs300_returns(service)
    equal_weight = R554._load_equal_weight_returns(candidate_panel)

    grid = parameter_grid()
    prepared_train = {
        hold: _prepare(p5, service, runtime, panel, start=START, end=TRAIN_END, max_hold_days=hold)
        for hold in HOLD_DAYS
    }
    raw_train: dict[str, dict[str, Any]] = {}
    point_rows: list[dict[str, Any]] = []
    for index, spec in enumerate(grid, start=1):
        param = spec["parameter"]
        raw = _run_window(
            p5,
            service,
            runtime,
            prepared_train[spec["max_hold_days"]],
            positions=spec["max_positions"],
            industry_cap=spec["industry_cap"],
            hold_days=spec["max_hold_days"],
            start=START,
            end=TRAIN_END,
            cost_label="2x",
            label=f"train_{param}",
        )
        raw_train[param] = raw
        metrics = _metrics(raw, hs300, equal_weight)
        row = {
            "parameter": param,
            "params": spec.copy(),
            "train": metrics,
            "p_value": None,
            "q_value": None,
            "eligible": False,
            "neighbor_pass_rate": 0.0,
            "neighbor_median_sharpe": None,
            "neighbor_median_excess": None,
            "neighbors": 0,
            "distance_to_default": _distance_to_default(spec),
        }
        point_rows.append(row)
        print(
            f"R601 train {index}/{len(grid)} {param}: annual={metrics['annual_return']:.4f} "
            f"excess={metrics['annual_excess_hs300']:.4f} mdd={metrics['max_drawdown']:.4f} "
            f"trades={metrics['trade_count']}",
            flush=True,
        )

    default_param = _param_id(DEFAULT_PARAMS)
    default_row = next(row for row in point_rows if row["parameter"] == default_param)
    default_raw = raw_train[default_param]
    for row in point_rows:
        if row["parameter"] == default_param:
            row["p_value"] = 1.0
            continue
        stats = _nw_one_sided(_daily_delta(raw_train[row["parameter"]], default_raw))
        row["p_value"] = stats["p_value"]
        row["nw_t"] = stats["nw_t"]
        row["mean_daily_delta"] = stats["mean_daily_delta"]
        row["n_dates"] = stats["n_dates"]

    q_values = stats_v2.bh_fdr_qvalues([row["p_value"] for row in point_rows])
    for row, q_value in zip(point_rows, q_values, strict=True):
        row["q_value"] = round(float(q_value), 10) if q_value is not None else None

    by_key = {
        (
            int(row["params"]["max_positions"]),
            int(row["params"]["industry_cap"]),
            int(row["params"]["max_hold_days"]),
        ): row
        for row in point_rows
    }
    for row in point_rows:
        row.update(_neighbor_stats(row, by_key))
        row["eligible"] = bool(
            row["p_value"] is not None
            and row["q_value"] is not None
            and float(row["train"]["annual_excess_hs300"]) > MIN_TRAIN_EXCESS
            and float(row["train"]["max_drawdown"]) >= MAX_TRAIN_MDD
            and int(row["train"]["trade_count"]) >= MIN_TRAIN_TRADES
            and float(row["q_value"]) <= BH_Q_MAX
        )

    eligible = [row for row in point_rows if row["eligible"]]
    selected = max(eligible, key=_selection_key) if eligible else None
    standard_diagnostic: dict[str, Any] | None = None
    if selected is None:
        standard_diagnostic = standard_parameter_mc_diagnostic(point_rows)
    for row in point_rows:
        print(
            f"R601 stat {row['parameter']}: p={row['p_value']} q={row['q_value']} "
            f"eligible={row['eligible']} neighbor_pass={row['neighbor_pass_rate']} "
            f"neighbor_sharpe={row['neighbor_median_sharpe']} neighbor_excess={row['neighbor_median_excess']}",
            flush=True,
        )
    print(f"R601 eligible={len(eligible)} selected={selected['parameter'] if selected else None}", flush=True)

    primary_validation: dict[str, Any] | None = None
    default_validation: dict[str, Any] | None = None
    full: dict[str, dict[str, Any]] = {}
    recent: dict[str, dict[str, Any]] = {}
    bootstrap: dict[str, Any] = {}
    if selected is not None:
        sel_params = selected["params"]
        prepared_validation = _prepare(
            p5,
            service,
            runtime,
            panel,
            start=VALIDATION_START,
            end=VALIDATION_END,
            max_hold_days=int(sel_params["max_hold_days"]),
        )
        primary_validation_raw = _run_window(
            p5,
            service,
            runtime,
            prepared_validation,
            positions=int(sel_params["max_positions"]),
            industry_cap=int(sel_params["industry_cap"]),
            hold_days=int(sel_params["max_hold_days"]),
            start=VALIDATION_START,
            end=VALIDATION_END,
            cost_label="2x",
            label=f"validation_primary_{selected['parameter']}",
        )
        primary_validation = _metrics(primary_validation_raw, hs300, equal_weight)
        default_validation_raw = _run_window(
            p5,
            service,
            runtime,
            prepared_validation,
            positions=int(DEFAULT_PARAMS["max_positions"]),
            industry_cap=int(DEFAULT_PARAMS["industry_cap"]),
            hold_days=int(DEFAULT_PARAMS["max_hold_days"]),
            start=VALIDATION_START,
            end=VALIDATION_END,
            cost_label="2x",
            label="validation_default_p10_cap3_h60",
        )
        default_validation = _metrics(default_validation_raw, hs300, equal_weight)

        prepared_full = _prepare(
            p5,
            service,
            runtime,
            panel,
            start=START,
            end=END,
            max_hold_days=int(sel_params["max_hold_days"]),
        )
        prepared_recent = _prepare(
            p5,
            service,
            runtime,
            panel,
            start=RECENT_START,
            end=END,
            max_hold_days=int(sel_params["max_hold_days"]),
        )
        raw_full: dict[str, dict[str, Any]] = {}
        raw_recent: dict[str, dict[str, Any]] = {}
        for cost in COSTS:
            full_raw = _run_window(
                p5,
                service,
                runtime,
                prepared_full,
                positions=int(sel_params["max_positions"]),
                industry_cap=int(sel_params["industry_cap"]),
                hold_days=int(sel_params["max_hold_days"]),
                start=START,
                end=END,
                cost_label=cost,
                label=f"full_primary_{selected['parameter']}_{cost}",
            )
            raw_full[cost] = full_raw
            full[cost] = _metrics(full_raw, hs300, equal_weight)
            recent_raw = _run_window(
                p5,
                service,
                runtime,
                prepared_recent,
                positions=int(sel_params["max_positions"]),
                industry_cap=int(sel_params["industry_cap"]),
                hold_days=int(sel_params["max_hold_days"]),
                start=RECENT_START,
                end=END,
                cost_label=cost,
                label=f"recent_primary_{selected['parameter']}_{cost}",
            )
            raw_recent[cost] = recent_raw
            recent[cost] = _metrics(recent_raw, hs300, equal_weight)
        bootstrap = {
            "method": "moving_block_bootstrap",
            "block_size": BOOTSTRAP_BLOCK,
            "bootstrap_paths": BOOTSTRAP_PATHS,
            "windows": {
                "train_2x": bootstrap_equity_curve(
                    raw_train[selected["parameter"]]["curve"],
                    block_size=BOOTSTRAP_BLOCK,
                    bootstrap_paths=BOOTSTRAP_PATHS,
                    seed=60101,
                ),
                "validation_2x": bootstrap_equity_curve(
                    primary_validation_raw["curve"],
                    block_size=BOOTSTRAP_BLOCK,
                    bootstrap_paths=BOOTSTRAP_PATHS,
                    seed=60102,
                ),
                "full_2x": bootstrap_equity_curve(
                    raw_full["2x"]["curve"],
                    block_size=BOOTSTRAP_BLOCK,
                    bootstrap_paths=BOOTSTRAP_PATHS,
                    seed=60103,
                ),
                "recent_2x": bootstrap_equity_curve(
                    raw_recent["2x"]["curve"],
                    block_size=BOOTSTRAP_BLOCK,
                    bootstrap_paths=BOOTSTRAP_PATHS,
                    seed=60104,
                ),
            },
        }

    gate = _gate(
        points=point_rows,
        selected=selected,
        primary_validation=primary_validation,
        default_validation=default_validation,
        full=full,
        recent=recent,
    )
    conclusion = "diagnostic_only" if gate["pass"] else "rejected"
    selection = {
        "selection_policy": "train_select_validation_confirm",
        "recent_used_for_selection": False,
        "constraints": {
            "min_train_excess": MIN_TRAIN_EXCESS,
            "max_train_mdd": MAX_TRAIN_MDD,
            "min_train_trades": MIN_TRAIN_TRADES,
            "max_bh_q": BH_Q_MAX,
            "validation_excess_positive": True,
            "validation_beats_default": True,
            "full_3x_excess_min": FULL_3X_EXCESS_MIN,
            "validation_confirmed": selected is not None and primary_validation is not None,
            "validation_gate_passed": bool(
                primary_validation
                and default_validation
                and float(primary_validation["annual_excess_hs300"]) > 0.0
                and float(primary_validation["annual_excess_hs300"])
                > float(default_validation["annual_excess_hs300"])
            ),
        },
        "grid_size": len(point_rows),
        "selected": _public_point(selected) if selected is not None else None,
        "eligible": [row["parameter"] for row in eligible],
        "rejected": [
            {"parameter": row["parameter"], "reasons": _rejection_reasons(row)}
            for row in point_rows
            if not row["eligible"]
        ],
        "points": [_public_point(row) for row in point_rows],
        "bootstrap": bootstrap,
    }

    parameter_artifacts: list[dict[str, str]] = []
    if selected is not None:
        with tempfile.TemporaryDirectory(prefix="r601_parameter_plots_") as raw_dir:
            parameter_artifacts = build_standard_parameter_artifacts(
                selection,
                Path(raw_dir),
                prefix="r601_r578_parameter",
            )
            attachment_bytes = {
                item["path"]: (Path(raw_dir) / item["path"]).read_bytes()
                for item in parameter_artifacts
            }
    else:
        attachment_bytes = {}

    if selected is not None:
        parameter_mc = {
            "status": "complete",
            "selection_policy": "train_select_validation_confirm",
            "recent_used_for_selection": False,
            "grid_size": len(point_rows),
            "selected": selection["selected"],
            "constraints": selection["constraints"],
            "bootstrap": bootstrap,
            "artifacts": parameter_artifacts,
        }
        gbm_receipt = {
            "status": "not_applicable",
            "reason": "R601 is a diagnostic_simulation parameter-grid study; no GBM standard-validation claim is made.",
        }
        standard_validation = build_standard_validation_receipt(
            gbm_receipt, parameter_mc, artifacts=parameter_artifacts
        )
    else:
        standard_validation = build_standard_validation_receipt(
            {
                "status": "not_applicable",
                "reason": "R601 is a diagnostic_simulation parameter-grid study; no GBM standard-validation claim is made.",
            },
            {
                "status": "not_applicable",
                "reason": "No training candidate passed the economic and BH-FDR eligibility gates; no primary was selected for validation.",
            },
            artifacts=[],
        )
    checked = check_standard_validation_constraints(standard_validation, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"R601 standard validation failed: {checked['errors']}")

    metrics = {
        "design": scientific_design(),
        "coverage": coverage,
        "points": [_public_point(row) for row in point_rows],
        "selection": selection,
        "default": {
            "parameter": default_param,
            "train": next(row["train"] for row in point_rows if row["parameter"] == default_param),
            "validation": default_validation,
        },
        "validation": {
            "primary": primary_validation,
            "default": default_validation,
        },
        "full": full,
        "recent": recent,
        "bootstrap": bootstrap,
        "gate": gate,
        "standard_validation": standard_validation,
        "standard_parameter_mc_diagnostic": standard_diagnostic,
        "audit_research_classification": RESEARCH_CLASSIFICATION,
        "input_hashes": _input_hashes(),
    }
    payload: dict[str, Any] = {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "design": metrics["design"],
        "coverage": coverage,
        "points": [_public_point(row) for row in point_rows],
        "selection": selection,
        "default": metrics["default"],
        "validation": metrics["validation"],
        "full": full,
        "recent": recent,
        "bootstrap": bootstrap,
        "gate": gate,
        "standard_validation": standard_validation,
        "standard_parameter_mc_diagnostic": standard_diagnostic,
        "conclusion": conclusion,
        "known_limits": _known_limits(),
        "negative_knowledge": gate["failed"],
        "output_policy": scientific_design()["output_policy"],
        "metrics": metrics,
    }
    markdown = _render_markdown(payload)
    top_formal = full.get("2x", {}).get("formal_evidence") if full else None
    envelope = ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": RESEARCH_ID,
            "research_type": RESEARCH_TYPE,
            "runner": RUNNER,
            "runner_sha256": sha256(Path(__file__).resolve()),
            "preregistration_sha256": verify_sidecar(PREREG),
            "generated_at": payload["generated_at"],
            "conclusion": conclusion,
            "gate_results": gate,
            "metrics": metrics,
            "source_result_hashes": [sha256(R578_RESULT), sha256(R578_RUNNER), sha256(R578_PREREG)],
            "formal_evidence": top_formal,
            "known_limits": _known_limits(),
            "negative_knowledge": gate["failed"],
            "output_policy": scientific_design()["output_policy"],
        }
    )
    published = publish_research_artifacts(
        DATA,
        preregistration_path=PREREG,
        result=envelope,
        markdown=markdown,
        operation="r601_r578_parameter_grid_published",
        attachments=[(name, content) for name, content in attachment_bytes.items()],
    )
    payload["published"] = {
        "result_path": published.result_path.relative_to(ROOT).as_posix(),
        "markdown_path": published.markdown_path.relative_to(ROOT).as_posix(),
        "result_sha256": published.result_sha256,
        "markdown_sha256": published.markdown_sha256,
        "ledger_record_id": published.ledger_record_id,
        "created": published.created,
    }
    return payload


def _rejection_reasons(row: dict[str, Any]) -> list[str]:
    reasons: list[str] = []
    if row["p_value"] is None:
        reasons.append("p_value_missing")
    if row["q_value"] is None or float(row["q_value"]) > BH_Q_MAX:
        reasons.append("bh_q_gt_0.20")
    if float(row["train"]["annual_excess_hs300"]) <= MIN_TRAIN_EXCESS:
        reasons.append("train_excess_not_positive")
    if float(row["train"]["max_drawdown"]) < MAX_TRAIN_MDD:
        reasons.append("train_mdd_lt_-0.18")
    if int(row["train"]["trade_count"]) < MIN_TRAIN_TRADES:
        reasons.append("train_trades_lt_30")
    return reasons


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
        print(json.dumps(scientific_design(), ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R601 result already exists; refusing overwrite")
    payload = run_study(ROOT)
    print(
        json.dumps(
            {
                "conclusion": payload["conclusion"],
                "research_gate_conclusion": payload["gate"]["research_gate_conclusion"],
                "selected": payload["selection"]["selected"],
                "validation": payload["validation"],
                "full_3x": payload["full"].get("3x") if payload["full"] else None,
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
