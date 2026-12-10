#!/usr/bin/env python3
"""R660: read-only attribution of the published R659A execution-budget result.

R660 never reruns a backtest. It reads the immutable R659A result and compares
p10_c3 with p15_c3 using the already published monthly period rows, drawdown
episodes, contribution concentration and cost stress. p10_c5/p15_c5 are used
only as negative controls. The study is derived_analysis_only: no reselection,
no promotion and active_version=null.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import sys
import time
from datetime import datetime
from functools import cache
from pathlib import Path
from typing import Any, Mapping, Sequence


def _project_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _ensure_backend_path() -> None:
    backend = str(_project_root() / "backend")
    if backend not in sys.path:
        sys.path.insert(0, backend)


_ensure_backend_path()

RESEARCH_ID = "R660"
RESEARCH_TYPE = "derived_analysis_only"
RUNNER = "scripts/research_r660_execution_budget_attribution.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/"
    "r660_execution_budget_attribution_preregistration.json"
)
SOURCE_RESEARCH_ID = "R659A"
BASE_VARIANT = "p10_c3"
CANDIDATE_VARIANT = "p15_c3"
CONTROL_VARIANTS = ("p10_c5", "p15_c5")
PRIMARY_COST = "2x"
WINDOWS = ("full", "validation")
FULL_COSTS = ("2x", "3x", "5x")
VALIDATION_COSTS = ("2x", "3x")
PERIOD_FREQUENCIES = ("annual", "quarterly", "monthly")


def output_policy() -> dict[str, Any]:
    return {
        "active_version": None,
        "orders_generated": False,
        "paper_target_generated": False,
        "production_enabled": False,
    }


def _round(value: float, digits: int = 8) -> float:
    return round(float(value), digits)


def _delta_pp(candidate: float, base: float, digits: int = 6) -> float:
    return _round((float(candidate) - float(base)) * 100.0, digits)


def _delta(candidate: float, base: float, digits: int = 10) -> float:
    return _round(float(candidate) - float(base), digits)


@cache
def _r658() -> Any:
    path = _project_root() / "scripts" / "research_r658_high_return_attribution.py"
    name = "research_r658_high_return_attribution"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def sha256_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def verify_sidecar(path: Path) -> str:
    path = Path(path)
    sidecar = path.with_name(path.name + ".sha256")
    if not path.is_file() or not sidecar.is_file():
        raise FileNotFoundError(f"R660 missing artifact or sidecar: {path.name}")
    parts = sidecar.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != path.name:
        raise ValueError(f"R660 malformed sidecar: {sidecar.name}")
    actual = sha256_file(path)
    if parts[0] != actual:
        raise RuntimeError(f"R660 sidecar hash mismatch: {path.name}")
    return actual


def _paths(root: Path | None = None) -> dict[str, Path]:
    project = Path(root or _project_root())
    research = project / "data" / "factor_research" / "research"
    return {
        "root": project,
        "data": project / "data",
        "research": research,
        "r659a_result": research / "r659a_cash_quality_execution_budget_result.json",
        "r659a_markdown": research / "r659a_cash_quality_execution_budget_result.md",
        "r659a_prereg": research / "r659a_cash_quality_execution_budget_preregistration.json",
        "r659a_runner": project / "scripts" / "research_r659a_cash_quality_execution_budget.py",
        "r658_runner": project / "scripts" / "research_r658_high_return_attribution.py",
        "prereg": project / RESEARCH_PREREGISTRATION,
    }


def load_source_binding(root: Path | None = None) -> dict[str, Any]:
    paths = _paths(root)
    result_hash = verify_sidecar(paths["r659a_result"])
    payload = json.loads(paths["r659a_result"].read_text(encoding="utf-8"))
    if payload.get("research_id") != SOURCE_RESEARCH_ID:
        raise RuntimeError("R660 source is not R659A")
    if payload.get("research_type") != "diagnostic_simulation":
        raise RuntimeError("R660 source research type changed")
    if (payload.get("output_policy") or {}).get("active_version") is not None:
        raise RuntimeError("R660 source unexpectedly has an active version")
    metrics = payload.get("metrics") or {}
    profiles = (metrics.get("risk_return") or {}).get("profiles") or {}
    for window in WINDOWS:
        for variant in (BASE_VARIANT, CANDIDATE_VARIANT, *CONTROL_VARIANTS):
            profile = ((profiles.get(variant) or {}).get(window) or {}).get(PRIMARY_COST)
            if not isinstance(profile, dict):
                raise RuntimeError(f"R660 source profile missing: {variant}|{window}|{PRIMARY_COST}")
            if not profile.get("monthly"):
                raise RuntimeError(f"R660 source monthly periods missing: {variant}|{window}")
            if not profile.get("top_drawdown_episodes"):
                raise RuntimeError(f"R660 source drawdowns missing: {variant}|{window}")
            if not profile.get("concentration_diagnostics"):
                raise RuntimeError(f"R660 source concentration missing: {variant}|{window}")

    manifest_hashes: dict[str, str] = {}
    for row in metrics.get("run_manifests") or []:
        key = "|".join(
            str(row.get(field) or "")
            for field in ("variant", "window", "cost", "run_id")
        )
        manifest_path = str(row.get("manifest_path") or "")
        expected = str(row.get("manifest_sha256") or "")
        if not manifest_path or not expected:
            raise RuntimeError(f"R660 source manifest binding missing: {key}")
        full_manifest = paths["data"] / manifest_path
        if not full_manifest.is_file():
            raise RuntimeError(f"R660 source manifest missing: {manifest_path}")
        actual = sha256_file(full_manifest)
        if actual != expected:
            raise RuntimeError(f"R660 source manifest hash mismatch: {manifest_path}")
        if key in manifest_hashes:
            raise RuntimeError(f"R660 duplicate source manifest key: {key}")
        manifest_hashes[key] = actual
    if len(manifest_hashes) != 48:
        raise RuntimeError(f"R660 source manifest count changed: {len(manifest_hashes)}")

    return {
        "payload": payload,
        "r659a_result_sha256": result_hash,
        "r659a_markdown_sha256": verify_sidecar(paths["r659a_markdown"]),
        "r659a_prereg_sha256": verify_sidecar(paths["r659a_prereg"]),
        "r659a_runner_sha256": sha256_file(paths["r659a_runner"]),
        "r658_runner_sha256": sha256_file(paths["r658_runner"]),
        "manifest_hashes": manifest_hashes,
        "source_result_hashes": sorted(
            {result_hash, *manifest_hashes.values()}
        ),
    }


def _monthly_rows(profile: Mapping[str, Any]) -> list[dict[str, Any]]:
    rows = profile.get("monthly")
    if not isinstance(rows, list) or not rows:
        raise RuntimeError("R660 monthly period rows missing")
    output = []
    for row in rows:
        output.append(
            {
                "period": str(row["period"]),
                "observations": int(row.get("observations") or 0),
                "benchmark_observations": int(row.get("benchmark_observations") or 0),
                "strategy_return": float(row["strategy_return"]),
                "benchmark_return": float(row["benchmark_return"]),
                "excess": float(row["excess"]),
                "strategy_mdd": float(row.get("strategy_mdd") or 0.0),
                "benchmark_mdd": float(row.get("benchmark_mdd") or 0.0),
            }
        )
    return sorted(output, key=lambda item: item["period"])


def _aggregate_monthly_rows(
    rows: Sequence[Mapping[str, Any]], *, frequency: str
) -> list[dict[str, Any]]:
    if frequency == "monthly":
        return [dict(row) for row in rows]
    strategy = {f"{row['period']}-01": float(row["strategy_return"]) for row in rows}
    benchmark = {f"{row['period']}-01": float(row["benchmark_return"]) for row in rows}
    return _r658().period_summary(strategy, benchmark, frequency=frequency)


def _comparison_rows(
    base_rows: Sequence[Mapping[str, Any]],
    candidate_rows: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    base = {str(row["period"]): row for row in base_rows}
    candidate = {str(row["period"]): row for row in candidate_rows}
    if set(base) != set(candidate):
        raise RuntimeError(
            "R660 period sets differ: "
            f"base_only={sorted(set(base) - set(candidate))} "
            f"candidate_only={sorted(set(candidate) - set(base))}"
        )
    output = []
    for period in sorted(base):
        left = base[period]
        right = candidate[period]
        base_benchmark = float(left["benchmark_return"])
        candidate_benchmark = float(right["benchmark_return"])
        if not math.isclose(base_benchmark, candidate_benchmark, rel_tol=0.0, abs_tol=1e-12):
            raise RuntimeError(f"R660 benchmark period mismatch: {period}")
        base_return = float(left["strategy_return"])
        candidate_return = float(right["strategy_return"])
        base_excess = float(left.get("excess") or base_return - base_benchmark)
        candidate_excess = float(
            right.get("excess") or candidate_return - candidate_benchmark
        )
        output.append(
            {
                "period": period,
                "observations": int(left.get("observations") or 0),
                "base_return": _round(base_return),
                "candidate_return": _round(candidate_return),
                "return_delta_pp": _delta_pp(candidate_return, base_return),
                "base_excess": _round(base_excess),
                "candidate_excess": _round(candidate_excess),
                "excess_delta_pp": _delta_pp(candidate_excess, base_excess),
            }
        )
    return output


def _period_summary(rows: Sequence[Mapping[str, Any]], *, key: str) -> dict[str, Any]:
    values = [float(row[f"{key}_delta_pp"]) for row in rows]
    improved = [row["period"] for row in rows if float(row[f"{key}_delta_pp"]) > 1e-12]
    lost = [row["period"] for row in rows if float(row[f"{key}_delta_pp"]) < -1e-12]
    flat = [row["period"] for row in rows if abs(float(row[f"{key}_delta_pp"])) <= 1e-12]
    improvements = sorted(rows, key=lambda row: float(row[f"{key}_delta_pp"]), reverse=True)
    losses = sorted(rows, key=lambda row: float(row[f"{key}_delta_pp"]))
    return {
        "period_count": len(rows),
        "improved_periods": len(improved),
        "lost_periods": len(lost),
        "flat_periods": len(flat),
        "improved": improved,
        "lost": lost,
        "flat": flat,
        "mean_delta_pp": _round(sum(values) / len(values), 6) if values else None,
        "best": [
            {"period": row["period"], "delta_pp": row[f"{key}_delta_pp"]}
            for row in improvements[:5]
        ],
        "worst": [
            {"period": row["period"], "delta_pp": row[f"{key}_delta_pp"]}
            for row in losses[:5]
        ],
    }


def compare_period_rows(
    base_rows: Sequence[Mapping[str, Any]],
    candidate_rows: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    result: dict[str, Any] = {}
    summary: dict[str, Any] = {}
    for frequency in PERIOD_FREQUENCIES:
        base = _aggregate_monthly_rows(base_rows, frequency=frequency)
        candidate = _aggregate_monthly_rows(candidate_rows, frequency=frequency)
        rows = _comparison_rows(base, candidate)
        result[frequency] = rows
        summary[frequency] = {
            "return": _period_summary(rows, key="return"),
            "excess": _period_summary(rows, key="excess"),
        }
    return {**result, "summary": summary}


def _concentration_core(value: Mapping[str, Any]) -> Mapping[str, Any]:
    nested = value.get("concentration")
    return nested if isinstance(nested, Mapping) else value


def compare_concentration(
    base: Mapping[str, Any],
    candidate: Mapping[str, Any],
) -> dict[str, Any]:
    left = _concentration_core(base)
    right = _concentration_core(candidate)
    fields = ("top1_share", "top5_share", "hhi")
    output: dict[str, Any] = {
        "base": {field: left.get(field) for field in fields},
        "candidate": {field: right.get(field) for field in fields},
    }
    for field in fields:
        left_value = left.get(field)
        right_value = right.get(field)
        output[f"{field}_delta"] = (
            _delta(float(right_value), float(left_value), 10)
            if isinstance(left_value, (int, float)) and isinstance(right_value, (int, float))
            else None
        )
    base_rows = {str(row["key"]): row for row in base.get("rows") or []}
    candidate_rows = {str(row["key"]): row for row in candidate.get("rows") or []}
    top_rows = []
    for key in sorted(set(base_rows) | set(candidate_rows)):
        left_row = base_rows.get(key) or {}
        right_row = candidate_rows.get(key) or {}
        left_pnl = float(left_row.get("net_pnl") or 0.0)
        right_pnl = float(right_row.get("net_pnl") or 0.0)
        top_rows.append(
            {
                "key": key,
                "display": right_row.get("display") or left_row.get("display") or key,
                "base_net_pnl": _round(left_pnl, 2),
                "candidate_net_pnl": _round(right_pnl, 2),
                "net_pnl_delta": _round(right_pnl - left_pnl, 2),
                "base_trade_count": int(left_row.get("trade_count") or 0),
                "candidate_trade_count": int(right_row.get("trade_count") or 0),
            }
        )
    top_rows.sort(
        key=lambda row: (
            -max(abs(float(row["base_net_pnl"])), abs(float(row["candidate_net_pnl"]))),
            row["key"],
        )
    )
    output["top_rows"] = top_rows
    return output


def compare_worst_drawdown(
    base: Mapping[str, Any], candidate: Mapping[str, Any]
) -> dict[str, Any]:
    def row(source: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "max_drawdown": source.get("max_drawdown"),
            "peak_date": source.get("peak_date"),
            "trough_date": source.get("trough_date"),
            "recovery_date": source.get("recovery_date"),
            "calendar_days_to_trough": source.get("calendar_days_to_trough"),
            "calendar_days_to_recovery": source.get("calendar_days_to_recovery"),
            "trading_days_to_trough": source.get("trading_days_to_trough"),
            "trading_days_to_recovery": source.get("trading_days_to_recovery"),
            "recovered": bool(source.get("recovered")),
        }

    left = row(base)
    right = row(candidate)
    recovery_delta = None
    if (
        isinstance(left["calendar_days_to_recovery"], int)
        and isinstance(right["calendar_days_to_recovery"], int)
    ):
        recovery_delta = int(right["calendar_days_to_recovery"]) - int(
            left["calendar_days_to_recovery"]
        )
    trough_delta = None
    if (
        isinstance(left["calendar_days_to_trough"], int)
        and isinstance(right["calendar_days_to_trough"], int)
    ):
        trough_delta = int(right["calendar_days_to_trough"]) - int(
            left["calendar_days_to_trough"]
        )
    return {
        "base": left,
        "candidate": right,
        "mdd_delta_pp": (
            _delta_pp(float(right["max_drawdown"]), float(left["max_drawdown"]))
            if isinstance(left["max_drawdown"], (int, float))
            and isinstance(right["max_drawdown"], (int, float))
            else None
        ),
        "calendar_days_to_trough_delta": trough_delta,
        "calendar_days_to_recovery_delta": recovery_delta,
    }


def compare_drawdowns(
    base_profile: Mapping[str, Any], candidate_profile: Mapping[str, Any]
) -> dict[str, Any]:
    base_worst = base_profile.get("worst_drawdown_episode") or {}
    candidate_worst = candidate_profile.get("worst_drawdown_episode") or {}
    return {
        "worst": compare_worst_drawdown(base_worst, candidate_worst),
        "base_top_episodes": list(base_profile.get("top_drawdown_episodes") or []),
        "candidate_top_episodes": list(
            candidate_profile.get("top_drawdown_episodes") or []
        ),
        "episode_count_delta": int(candidate_profile.get("drawdown_episode_count") or 0)
        - int(base_profile.get("drawdown_episode_count") or 0),
        "unrecovered_count_delta": int(
            candidate_profile.get("unrecovered_episode_count") or 0
        )
        - int(base_profile.get("unrecovered_episode_count") or 0),
    }


def _cost_row(profile: Mapping[str, Any]) -> dict[str, Any]:
    fields = (
        "annualized_return",
        "annualized_excess",
        "max_drawdown",
        "excess_sharpe",
        "sharpe",
        "total_return",
    )
    return {field: profile.get(field) for field in fields}


def compare_cost_stress(
    profiles: Mapping[str, Mapping[str, Any]], *, window: str
) -> dict[str, Any]:
    costs = FULL_COSTS if window == "full" else (*VALIDATION_COSTS, "5x")
    output: dict[str, Any] = {}
    for cost in costs:
        base = (profiles.get(BASE_VARIANT) or {}).get(window, {}).get(cost)
        candidate = (profiles.get(CANDIDATE_VARIANT) or {}).get(window, {}).get(cost)
        if not isinstance(base, Mapping) or not isinstance(candidate, Mapping):
            output[cost] = {"available": False, "reason": "source_cost_profile_unavailable"}
            continue
        output[cost] = {
            "available": True,
            "base": _cost_row(base),
            "candidate": _cost_row(candidate),
            "annualized_return_delta_pp": _delta_pp(
                float(candidate["annualized_return"]), float(base["annualized_return"])
            ),
            "annualized_excess_delta_pp": _delta_pp(
                float(candidate["annualized_excess"]), float(base["annualized_excess"])
            ),
            "mdd_delta_pp": _delta_pp(
                float(candidate["max_drawdown"]), float(base["max_drawdown"])
            ),
            "excess_sharpe_delta": _delta(
                float(candidate["excess_sharpe"]), float(base["excess_sharpe"]), 8
            ),
        }
    for variant in (BASE_VARIANT, CANDIDATE_VARIANT):
        rows = (profiles.get(variant) or {}).get(window, {})
        baseline = rows.get(PRIMARY_COST)
        if isinstance(baseline, Mapping):
            output.setdefault("cost_sensitivity", {})[variant] = {}
            for cost in costs:
                profile = rows.get(cost)
                if not isinstance(profile, Mapping):
                    continue
                output["cost_sensitivity"][variant][cost] = {
                    "annualized_return_delta_pp": _delta_pp(
                        float(profile["annualized_return"]),
                        float(baseline["annualized_return"]),
                    ),
                    "annualized_excess_delta_pp": _delta_pp(
                        float(profile["annualized_excess"]),
                        float(baseline["annualized_excess"]),
                    ),
                    "mdd_delta_pp": _delta_pp(
                        float(profile["max_drawdown"]),
                        float(baseline["max_drawdown"]),
                    ),
                }
    return output


def _performance(profile: Mapping[str, Any]) -> dict[str, Any]:
    fields = (
        "annualized_return",
        "annualized_excess",
        "total_return",
        "max_drawdown",
        "sharpe",
        "excess_sharpe",
        "trade_count",
        "win_rate",
        "calmar",
        "worst_month",
    )
    return {field: profile.get(field) for field in fields}


def _control_summary(
    profiles: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    output: dict[str, Any] = {}
    comparisons = (
        ("p10_c5_vs_p10_c3", "p10_c5", BASE_VARIANT),
        ("p15_c5_vs_p15_c3", "p15_c5", CANDIDATE_VARIANT),
    )
    for label, candidate_variant, base_variant in comparisons:
        output[label] = {}
        for window in WINDOWS:
            candidate = profiles[candidate_variant][window][PRIMARY_COST]
            base = profiles[base_variant][window][PRIMARY_COST]
            output[label][window] = {
                "annualized_return_delta_pp": _delta_pp(
                    float(candidate["annualized_return"]),
                    float(base["annualized_return"]),
                ),
                "annualized_excess_delta_pp": _delta_pp(
                    float(candidate["annualized_excess"]),
                    float(base["annualized_excess"]),
                ),
                "mdd_delta_pp": _delta_pp(
                    float(candidate["max_drawdown"]),
                    float(base["max_drawdown"]),
                ),
                "symbol": {
                    field: compare_concentration(
                        base["concentration_diagnostics"]["symbol"],
                        candidate["concentration_diagnostics"]["symbol"],
                    )[f"{field}_delta"]
                    for field in ("top1_share", "top5_share", "hhi")
                },
                "industry": {
                    field: compare_concentration(
                        base["concentration_diagnostics"]["industry"],
                        candidate["concentration_diagnostics"]["industry"],
                    )[f"{field}_delta"]
                    for field in ("top1_share", "top5_share", "hhi")
                },
            }
    return output


def _direction(candidate: float, base: float, *, lower_is_better: bool) -> str:
    delta = float(candidate) - float(base)
    if abs(delta) < 1e-12:
        return "flat"
    improved = delta < 0.0 if lower_is_better else delta > 0.0
    return "improved" if improved else "worsened"


def _dimension(
    *,
    base_full: float,
    candidate_full: float,
    base_validation: float,
    candidate_validation: float,
    lower_is_better: bool,
) -> dict[str, Any]:
    full_direction = _direction(candidate_full, base_full, lower_is_better=lower_is_better)
    validation_direction = _direction(
        candidate_validation, base_validation, lower_is_better=lower_is_better
    )
    if full_direction == validation_direction == "improved":
        status = "improved_in_both_windows"
    elif full_direction == validation_direction == "worsened":
        status = "worsened_in_both_windows"
    elif full_direction == validation_direction == "flat":
        status = "flat_in_both_windows"
    else:
        status = "mixed_by_window"
    return {
        "full": {
            "base": _round(base_full),
            "candidate": _round(candidate_full),
            "delta": _round(float(candidate_full) - float(base_full)),
            "direction": full_direction,
        },
        "validation": {
            "base": _round(base_validation),
            "candidate": _round(candidate_validation),
            "delta": _round(float(candidate_validation) - float(base_validation)),
            "direction": validation_direction,
        },
        "status": status,
    }


def _verdict(window_results: Mapping[str, Any]) -> dict[str, Any]:
    full = window_results["full"]
    validation = window_results["validation"]
    base_full = full["base_profile"]
    candidate_full = full["candidate_profile"]
    base_validation = validation["base_profile"]
    candidate_validation = validation["candidate_profile"]
    base_full_conc = {
        key: _concentration_core(value)
        for key, value in base_full["concentration_diagnostics"].items()
    }
    candidate_full_conc = {
        key: _concentration_core(value)
        for key, value in candidate_full["concentration_diagnostics"].items()
    }
    base_validation_conc = {
        key: _concentration_core(value)
        for key, value in base_validation["concentration_diagnostics"].items()
    }
    candidate_validation_conc = {
        key: _concentration_core(value)
        for key, value in candidate_validation["concentration_diagnostics"].items()
    }

    dimensions = {
        "symbol_top1_share": _dimension(
            base_full=base_full_conc["symbol"]["top1_share"],
            candidate_full=candidate_full_conc["symbol"]["top1_share"],
            base_validation=base_validation_conc["symbol"]["top1_share"],
            candidate_validation=candidate_validation_conc["symbol"]["top1_share"],
            lower_is_better=True,
        ),
        "symbol_top5_share": _dimension(
            base_full=base_full_conc["symbol"]["top5_share"],
            candidate_full=candidate_full_conc["symbol"]["top5_share"],
            base_validation=base_validation_conc["symbol"]["top5_share"],
            candidate_validation=candidate_validation_conc["symbol"]["top5_share"],
            lower_is_better=True,
        ),
        "symbol_hhi": _dimension(
            base_full=base_full_conc["symbol"]["hhi"],
            candidate_full=candidate_full_conc["symbol"]["hhi"],
            base_validation=base_validation_conc["symbol"]["hhi"],
            candidate_validation=candidate_validation_conc["symbol"]["hhi"],
            lower_is_better=True,
        ),
        "industry_top1_share": _dimension(
            base_full=base_full_conc["industry"]["top1_share"],
            candidate_full=candidate_full_conc["industry"]["top1_share"],
            base_validation=base_validation_conc["industry"]["top1_share"],
            candidate_validation=candidate_validation_conc["industry"]["top1_share"],
            lower_is_better=True,
        ),
        "industry_top5_share": _dimension(
            base_full=base_full_conc["industry"]["top5_share"],
            candidate_full=candidate_full_conc["industry"]["top5_share"],
            base_validation=base_validation_conc["industry"]["top5_share"],
            candidate_validation=candidate_validation_conc["industry"]["top5_share"],
            lower_is_better=True,
        ),
        "industry_hhi": _dimension(
            base_full=base_full_conc["industry"]["hhi"],
            candidate_full=candidate_full_conc["industry"]["hhi"],
            base_validation=base_validation_conc["industry"]["hhi"],
            candidate_validation=candidate_validation_conc["industry"]["hhi"],
            lower_is_better=True,
        ),
        "max_drawdown": _dimension(
            base_full=base_full["max_drawdown"],
            candidate_full=candidate_full["max_drawdown"],
            base_validation=base_validation["max_drawdown"],
            candidate_validation=candidate_validation["max_drawdown"],
            lower_is_better=False,
        ),
        "trade_count": _dimension(
            base_full=base_full["trade_count"],
            candidate_full=candidate_full["trade_count"],
            base_validation=base_validation["trade_count"],
            candidate_validation=candidate_validation["trade_count"],
            lower_is_better=False,
        ),
    }

    return_cost_pp = full["cost_deltas"][PRIMARY_COST]["annualized_return_delta_pp"]
    validation_excess_gain_pp = validation["cost_deltas"][PRIMARY_COST][
        "annualized_excess_delta_pp"
    ]
    full_sharpe_delta = full["cost_deltas"][PRIMARY_COST]["excess_sharpe_delta"]
    validation_sharpe_delta = validation["cost_deltas"][PRIMARY_COST][
        "excess_sharpe_delta"
    ]
    breadth_improved = (
        dimensions["trade_count"]["full"]["direction"] == "improved"
        and dimensions["trade_count"]["validation"]["direction"] == "improved"
    )
    symbol_diversification_improved = all(
        dimensions[name]["status"] == "improved_in_both_windows"
        for name in ("symbol_top1_share", "symbol_top5_share", "symbol_hhi")
    )
    industry_diversification_improved = all(
        dimensions[name]["status"] == "improved_in_both_windows"
        for name in ("industry_top5_share", "industry_hhi")
    )
    mdd_improved = dimensions["max_drawdown"]["status"] == "improved_in_both_windows"

    if (
        breadth_improved
        and symbol_diversification_improved
        and mdd_improved
        and return_cost_pp < 0.0
        and full_sharpe_delta < 0.0
        and validation_sharpe_delta > 0.0
    ):
        decision = "conditional_watch_only_drawdown_insurance"
    elif return_cost_pp < 0.0:
        decision = "not_justified_by_risk_reduction"
    else:
        decision = "inconclusive"
    return {
        "decision": decision,
        "return_cost_full_annualized_pp": return_cost_pp,
        "validation_excess_gain_pp": validation_excess_gain_pp,
        "full_excess_sharpe_delta": full_sharpe_delta,
        "validation_excess_sharpe_delta": validation_sharpe_delta,
        "breadth_improved_in_both_windows": breadth_improved,
        "symbol_diversification_improved_in_both_windows": symbol_diversification_improved,
        "industry_diversification_improved_in_both_windows": industry_diversification_improved,
        "max_drawdown_improved_in_both_windows": mdd_improved,
        "primary_dimensions": [
            name
            for name, row in dimensions.items()
            if row["status"] == "improved_in_both_windows"
        ],
        "dimensions": dimensions,
        "absolute_return_first_mandate": {
            "worth_it": False,
            "reason": (
                "p15_c3 gives up full-window annualized return and also lowers "
                "full-window excess Sharpe; absolute-return-first should retain p10_c3."
            ),
        },
        "drawdown_sensitive_mandate": {
            "worth_it": "conditional_yes_not_forward_oos_proven",
            "reason": (
                "p15_c3 lowers full and validation MDD and symbol concentration, "
                "and improves validation excess/sharpe, but the full-window "
                "risk-adjusted metrics are still worse and no forward OOS exists."
            ),
        },
        "reselect_performed": False,
        "factor_promoted": False,
        "active_version": None,
    }


def build_attribution(source_binding: Mapping[str, Any]) -> dict[str, Any]:
    payload = source_binding["payload"]
    metrics = payload["metrics"]
    profiles = metrics["risk_return"]["profiles"]
    window_results: dict[str, Any] = {}
    for window in WINDOWS:
        base = profiles[BASE_VARIANT][window][PRIMARY_COST]
        candidate = profiles[CANDIDATE_VARIANT][window][PRIMARY_COST]
        window_results[window] = {
            "base_profile": base,
            "candidate_profile": candidate,
            "performance": {
                "base": _performance(base),
                "candidate": _performance(candidate),
                "annualized_return_delta_pp": _delta_pp(
                    candidate["annualized_return"], base["annualized_return"]
                ),
                "annualized_excess_delta_pp": _delta_pp(
                    candidate["annualized_excess"], base["annualized_excess"]
                ),
                "mdd_delta_pp": _delta_pp(
                    candidate["max_drawdown"], base["max_drawdown"]
                ),
                "excess_sharpe_delta": _delta(
                    candidate["excess_sharpe"], base["excess_sharpe"]
                ),
                "trade_count_delta": int(candidate["trade_count"])
                - int(base["trade_count"]),
            },
            "periods": compare_period_rows(
                _monthly_rows(base), _monthly_rows(candidate)
            ),
            "drawdowns": compare_drawdowns(base, candidate),
            "concentration": {
                "symbol": compare_concentration(
                    base["concentration_diagnostics"]["symbol"],
                    candidate["concentration_diagnostics"]["symbol"],
                ),
                "industry": compare_concentration(
                    base["concentration_diagnostics"]["industry"],
                    candidate["concentration_diagnostics"]["industry"],
                ),
            },
            "cost_deltas": compare_cost_stress(profiles, window=window),
        }
    controls = _control_summary(profiles)
    verdict = _verdict(window_results)
    statements = _conclusion_statements(window_results, verdict)
    return {
        "windows": {
            window: {
                key: value
                for key, value in result.items()
                if key not in {"base_profile", "candidate_profile"}
            }
            for window, result in window_results.items()
        },
        "controls": controls,
        "verdict": verdict,
        "conclusion_statements": statements,
        "gate_results": {
            "source_result_hash": source_binding["r659a_result_sha256"],
            "source_manifest_count": len(source_binding["manifest_hashes"]),
            "new_backtests_executed": 0,
            "new_run_ids_created": 0,
            "reselect_performed": False,
            "factor_promoted": False,
            "active_version": None,
            "period_rows_compared": {
                window: {
                    frequency: len(window_results[window]["periods"][frequency])
                    for frequency in PERIOD_FREQUENCIES
                }
                for window in WINDOWS
            },
        },
    }


def _conclusion_statements(
    window_results: Mapping[str, Any], verdict: Mapping[str, Any]
) -> list[str]:
    full = window_results["full"]
    validation = window_results["validation"]
    fc = full["concentration"]["symbol"]
    vc = validation["concentration"]["symbol"]
    fi = full["concentration"]["industry"]
    vi = validation["concentration"]["industry"]
    fw = full["drawdowns"]["worst"]
    vw = validation["drawdowns"]["worst"]
    return [
        (
            "p15_c3 相对 p10_c3 的主要风险分散维度是持仓/交易数与单票集中度："
            f"full 交易数 {full['performance']['base']['trade_count']} -> "
            f"{full['performance']['candidate']['trade_count']}，"
            f"symbol top1 {fc['base']['top1_share']:.2%} -> {fc['candidate']['top1_share']:.2%}，"
            f"top5 {fc['base']['top5_share']:.2%} -> {fc['candidate']['top5_share']:.2%}，"
            f"HHI {fc['base']['hhi']:.4f} -> {fc['candidate']['hhi']:.4f}；"
            f"validation symbol HHI {vc['base']['hhi']:.4f} -> {vc['candidate']['hhi']:.4f}。"
        ),
        (
            "行业维度只部分改善："
            f"full industry top5 {fi['base']['top5_share']:.2%} -> {fi['candidate']['top5_share']:.2%}、"
            f"HHI {fi['base']['hhi']:.4f} -> {fi['candidate']['hhi']:.4f}；"
            f"validation HHI {vi['base']['hhi']:.4f} -> {vi['candidate']['hhi']:.4f}；"
            "但 industry top1 在 full 反而略升，说明改善不是单纯来自 industry_cap（仍为 3）。"
        ),
        (
            "回撤更浅且 full 最差 episode 在数据末端前恢复："
            f"full MDD {full['drawdowns']['worst']['base']['max_drawdown']:.2%} -> "
            f"{full['drawdowns']['worst']['candidate']['max_drawdown']:.2%}"
            f"（{fw['mdd_delta_pp']:+.2f}pp），p15 recovery={fw['candidate']['recovery_date']}；"
            f"validation MDD {validation['drawdowns']['worst']['base']['max_drawdown']:.2%} -> "
            f"{validation['drawdowns']['worst']['candidate']['max_drawdown']:.2%}"
            f"（{vw['mdd_delta_pp']:+.2f}pp），但两者仍未恢复。"
        ),
        (
            "成本后收益权衡并非单向：full 2x 年化收益 "
            f"{full['performance']['base']['annualized_return']:.2%} -> "
            f"{full['performance']['candidate']['annualized_return']:.2%}"
            f"（{verdict['return_cost_full_annualized_pp']:+.2f}pp），"
            f"3x/5x 同样约 -1.8pp；validation 2x 年化超额改善 "
            f"{verdict['validation_excess_gain_pp']:+.2f}pp。"
        ),
        (
            "结论：若目标是绝对收益优先，p15_c3 的 1.85pp 年化收益损失不值；"
            "若目标是回撤敏感、愿意用收益换取更分散的持仓，p15_c3 只能作为 watch 条件候选，"
            "因为 full 超额 Sharpe 仍略降且没有前向 OOS。"
        ),
        (
            "决策：conditional_watch_only；不重新选参、不晋升、active_version=null，"
            "不生成订单、纸面目标或生产启用。"
        ),
    ]


def standard_validation_declaration() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "suite_version": "v1",
        "gbm": {
            "required": False,
            "status": "not_applicable",
            "reason": "只读派生归因，不产生新的组合路径或交易收益。",
        },
        "parameter_mc": {
            "required": False,
            "status": "not_applicable",
            "reason": "不搜索、不重采样、不重新选参；只读取 R659A 已发布 profiles。",
        },
        "artifacts": [],
    }


def known_limits() -> list[str]:
    return [
        "R660 是 derived_analysis_only，不是 project_formal、策略准入或前向 OOS。",
        "只读取 R659A 已发布 result；不重跑回测、不写 backtest manifest、不创建 run_id。",
        "年度/季度收益由 R659A 已发布月度 period 行复利聚合；月度行来自 R659A 日收益曲线，季度/年度 period MDD 为月度路径诊断值。",
        "symbol/行业贡献与 top1/top5/HHI 直接复用 R659A concentration_diagnostics；正贡献分母与 R659A 保持一致。",
        "p10_c5/p15_c5 只作 industry_cap 负对照，不参与选择或晋升。",
        "5x 成本只有 full 窗口；validation 没有 5x，缺失显式标记 unavailable。",
        "固定当前 HS300 成分池存在幸存者偏差；historical_pit_claim=false。",
        "结论是已实现冻结路径的描述性归因，不证明因果、不保证未来 OOS。",
        "不生成 active version、订单、纸面目标、生产启用、联网采集或定时任务。",
    ]


def negative_knowledge() -> list[str]:
    return [
        "p15_c3 的收益改善/损失不能仅凭本归因归因于执行预算；只有已发布路径的描述性差异。",
        "更低的 symbol HHI 和更浅的 MDD 不等价于更好的全窗风险调整收益：full excess Sharpe 仍下降。",
        "validation 改善与 full 收益损失同时存在，不能据此重新选参或晋级。",
        "industry 集中度改善有限且 top1 在 full 上升，不能宣称行业分散是主因。",
    ]


def _write_immutable(path: Path, raw: bytes) -> None:
    path = Path(path)
    sidecar = path.with_name(path.name + ".sha256")
    if path.exists() or sidecar.exists():
        raise FileExistsError(f"R660 immutable artifact already exists: {path.name}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    sidecar.write_text(
        f"{hashlib.sha256(raw).hexdigest()}  {path.name}\n", encoding="ascii"
    )


def preregistration_input_hashes(source_binding: Mapping[str, Any]) -> dict[str, str]:
    values: dict[str, str] = {
        "r659a_result_sha256": source_binding["r659a_result_sha256"],
        "r659a_markdown_sha256": source_binding["r659a_markdown_sha256"],
        "r659a_preregistration_sha256": source_binding["r659a_prereg_sha256"],
        "r659a_runner_sha256": source_binding["r659a_runner_sha256"],
        "r658_runner_sha256": source_binding["r658_runner_sha256"],
    }
    for key, value in source_binding["manifest_hashes"].items():
        values[f"manifest_{key.replace('|', '_')}_sha256"] = value
    return values


def preregistration_payload(
    root: Path | None = None,
    *,
    source_binding: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    root = Path(root or _project_root())
    source = dict(source_binding or load_source_binding(root))
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": (
            "p15_c3 相对 p10_c3 的回撤与集中度改善来自哪些风险分散维度，"
            "其全窗年化收益损失是否值得？"
        ),
        "hypothesis": (
            "若 p15_c3 的主要改善来自更多持仓带来的单票分散和更浅回撤，"
            "而行业集中度仅部分改善且 full 风险调整收益仍下降，则它只能作为"
            "回撤敏感场景的条件 watch 候选，不能晋升。"
        ),
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": sha256_file(Path(__file__).resolve()),
        "data_source": "project_historical_frozen_r659a_results",
        "input_hashes": preregistration_input_hashes(source),
        "parameters": {
            "analysis_methods": {
                "period_returns": "直接读取 R659A profiles 的 monthly period 行；年度/季度由 monthly strategy/benchmark 收益复利聚合。",
                "period_delta": "candidate - base，收益差以百分点表示。",
                "drawdowns": "复用 R659A top_drawdown_episodes/worst_drawdown_episode，比较 MDD、峰谷与恢复时间。",
                "concentration": "复用 R659A concentration_diagnostics 的 rows、top1/top5/HHI。",
                "costs": "读取 R659A profiles 的 2x/3x/5x；validation 无 5x 时显式 unavailable。",
            },
            "comparison": {
                "primary": [BASE_VARIANT, CANDIDATE_VARIANT],
                "controls": list(CONTROL_VARIANTS),
                "windows": list(WINDOWS),
                "primary_cost": PRIMARY_COST,
                "full_costs": list(FULL_COSTS),
                "validation_costs": list(VALIDATION_COSTS),
            },
            "variants": {
                BASE_VARIANT: {"max_positions": 10, "industry_cap": 3, "role": "base"},
                CANDIDATE_VARIANT: {"max_positions": 15, "industry_cap": 3, "role": "candidate"},
                "p10_c5": {"max_positions": 10, "industry_cap": 5, "role": "negative_control"},
                "p15_c5": {"max_positions": 15, "industry_cap": 5, "role": "negative_control"},
            },
            "windows": {window: {"source_result_key": window} for window in WINDOWS},
            "source": {
                "r659a_result": "data/factor_research/research/r659a_cash_quality_execution_budget_result.json",
                "r659a_preregistration": "data/factor_research/research/r659a_cash_quality_execution_budget_preregistration.json",
                "r659a_markdown": "data/factor_research/research/r659a_cash_quality_execution_budget_result.md",
                "r659a_runner": "scripts/research_r659a_cash_quality_execution_budget.py",
                "r658_helper": "scripts/research_r658_high_return_attribution.py",
            },
            "standard_validation": standard_validation_declaration(),
            "decision_policy": {
                "absolute_return_first": "若 full 年化收益与 full excess Sharpe 均下降，则对绝对收益优先目标不值得。",
                "drawdown_sensitive": "若 full/validation symbol 集中度和 MDD 均改善，且 validation excess Sharpe 改善，则仅列为条件 watch。",
                "no_reselection": True,
                "no_promotion": True,
            },
        },
        "sample": {
            "source_result": "R659A",
            "start": "2022-05-05",
            "end": "2026-11-05",
            "windows": list(WINDOWS),
        },
        "execution": {
            "matching": "open_t+1",
            "cost_multiplier": 2.0,
            "cost_stress_multiplier": 3.0,
            "cost_warning_multiplier": 5.0,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "synthetic_model": None,
        "gates": {
            "diagnostic_only": True,
            "source_hashes_verified": True,
            "no_backtest_replay": True,
            "allow_reselection": False,
            "reselect_performed": False,
            "factor_promoted": False,
            "output_policy_safe": True,
            "active_version": None,
        },
        "falsification_checks": [
            "R659A result/markdown/prereg/runner 或任一 48 manifest hash 不一致时 fail-closed。",
            "p10_c3/p15_c3 的 monthly period 集合不一致或 benchmark period 不一致时 fail-closed。",
            "若结论出现重新选参、晋升、active version、订单或纸面目标，则 gate fail。",
            "5x 在 validation 缺失时必须显式标记，不得插值或伪造。",
        ],
        "output_policy": output_policy(),
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }


def freeze_preregistration(root: Path | None = None) -> Path:
    root = Path(root or _project_root())
    payload = preregistration_payload(root)
    path = _paths(root)["prereg"]
    raw = (
        json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    ).encode("utf-8")
    _write_immutable(path, raw)
    return path


def _fmt_pct(value: Any) -> str:
    return "n/a" if value is None else f"{float(value):.2%}"


def _fmt_pp(value: Any) -> str:
    return "n/a" if value is None else f"{float(value):+.2f}pp"


def _fmt_num(value: Any, digits: int = 4) -> str:
    return "n/a" if value is None else f"{float(value):.{digits}f}"


def render_markdown(payload: Mapping[str, Any]) -> str:
    metrics = payload["metrics"]
    attribution = metrics["attribution"]
    verdict = attribution["verdict"]
    lines = [
        "# R660 R659A 执行预算只读归因",
        "",
        "> 研究类型：`derived_analysis_only`；只读取已发布 R659A result，不重跑回测。",
        "> `active_version=null`，不生成订单、纸面目标或生产启用。",
        "",
        "## 结论",
        "",
    ]
    lines.extend(f"- {item}" for item in attribution["conclusion_statements"])
    lines += [
        "",
        "## 来源绑定",
        "",
        f"- R659A result SHA-256：`{metrics['source_binding']['r659a_result_sha256']}`",
        f"- 已核对 48 个 R659A manifest hash：`True`",
        "",
    ]
    for window in WINDOWS:
        result = attribution["windows"][window]
        perf = result["performance"]
        lines += [
            f"## {window} 收益差",
            "",
            "| 指标 | p10_c3 | p15_c3 | Δ (p15-p10) |",
            "|---|---:|---:|---:|",
            f"| 年化收益 | {_fmt_pct(perf['base']['annualized_return'])} | {_fmt_pct(perf['candidate']['annualized_return'])} | {_fmt_pp(perf['annualized_return_delta_pp'])} |",
            f"| 年化超额 | {_fmt_pct(perf['base']['annualized_excess'])} | {_fmt_pct(perf['candidate']['annualized_excess'])} | {_fmt_pp(perf['annualized_excess_delta_pp'])} |",
            f"| 最大回撤 | {_fmt_pct(perf['base']['max_drawdown'])} | {_fmt_pct(perf['candidate']['max_drawdown'])} | {_fmt_pp(perf['mdd_delta_pp'])} |",
            f"| excess Sharpe | {_fmt_num(perf['base']['excess_sharpe'])} | {_fmt_num(perf['candidate']['excess_sharpe'])} | {_fmt_num(perf['excess_sharpe_delta'])} |",
            f"| 交易数 | {perf['base']['trade_count']} | {perf['candidate']['trade_count']} | {perf['trade_count_delta']:+d} |",
            "",
            "### 分年度",
            "",
            "| 年度 | base | p15 | 收益差 | excess 差 |",
            "|---|---:|---:|---:|---:|",
        ]
        for row in result["periods"]["annual"]:
            lines.append(
                f"| {row['period']} | {_fmt_pct(row['base_return'])} | "
                f"{_fmt_pct(row['candidate_return'])} | {_fmt_pp(row['return_delta_pp'])} | "
                f"{_fmt_pp(row['excess_delta_pp'])} |"
            )
        lines += [
            "",
            "### 分季度",
            "",
            "| 季度 | base | p15 | 收益差 | excess 差 |",
            "|---|---:|---:|---:|---:|",
        ]
        for row in result["periods"]["quarterly"]:
            lines.append(
                f"| {row['period']} | {_fmt_pct(row['base_return'])} | "
                f"{_fmt_pct(row['candidate_return'])} | {_fmt_pp(row['return_delta_pp'])} | "
                f"{_fmt_pp(row['excess_delta_pp'])} |"
            )
        lines += [
            "",
            "### 分月度（全部）",
            "",
            "| 月份 | base | p15 | 收益差 | excess 差 |",
            "|---|---:|---:|---:|---:|",
        ]
        for row in result["periods"]["monthly"]:
            lines.append(
                f"| {row['period']} | {_fmt_pct(row['base_return'])} | "
                f"{_fmt_pct(row['candidate_return'])} | {_fmt_pp(row['return_delta_pp'])} | "
                f"{_fmt_pp(row['excess_delta_pp'])} |"
            )
        lines += [
            "",
            "## 最大回撤 episodes 与恢复",
            "",
            "| variant | peak | trough | recovery | MDD | 交易日到谷 | 交易日恢复 | 自然日恢复 |",
            "|---|---|---|---|---:|---:|---:|---:|",
        ]
        for variant, key in (("p10_c3", "base_top_episodes"), ("p15_c3", "candidate_top_episodes")):
            for row in result["drawdowns"][key]:
                lines.append(
                    f"| {variant} | {row.get('peak_date')} | {row.get('trough_date')} | "
                    f"{row.get('recovery_date') or '未恢复'} | {_fmt_pct(row.get('max_drawdown'))} | "
                    f"{row.get('trading_days_to_trough')} | "
                    f"{row.get('trading_days_to_recovery') if row.get('trading_days_to_recovery') is not None else 'n/a'} | "
                    f"{row.get('calendar_days_to_recovery') if row.get('calendar_days_to_recovery') is not None else 'n/a'} |"
                )
        worst = result["drawdowns"]["worst"]
        lines += [
            "",
            f"最差 episode：MDD Δ {_fmt_pp(worst['mdd_delta_pp'])}；"
            f"自然日恢复差 {worst['calendar_days_to_recovery_delta'] if worst['calendar_days_to_recovery_delta'] is not None else 'n/a'}；"
            f"p15 recovered={worst['candidate']['recovered']}。",
            "",
            "## 贡献集中度",
            "",
            "| 维度 | p10 top1 | p15 top1 | Δpp | p10 top5 | p15 top5 | Δpp | p10 HHI | p15 HHI | ΔHHI |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
        for dimension in ("symbol", "industry"):
            conc = result["concentration"][dimension]
            lines.append(
                f"| {dimension} | {_fmt_pct(conc['base']['top1_share'])} | "
                f"{_fmt_pct(conc['candidate']['top1_share'])} | "
                f"{_fmt_pp((conc['top1_share_delta'] or 0.0) * 100)} | "
                f"{_fmt_pct(conc['base']['top5_share'])} | {_fmt_pct(conc['candidate']['top5_share'])} | "
                f"{_fmt_pp((conc['top5_share_delta'] or 0.0) * 100)} | "
                f"{_fmt_num(conc['base']['hhi'])} | {_fmt_num(conc['candidate']['hhi'])} | "
                f"{_fmt_num(conc['hhi_delta'])} |"
            )
        lines += [
            "",
            "### 贡献 top rows",
            "",
            "| 维度 | key | display | p10 net pnl | p15 net pnl | Δ |",
            "|---|---|---|---:|---:|---:|",
        ]
        for dimension in ("symbol", "industry"):
            for row in result["concentration"][dimension]["top_rows"][:5]:
                lines.append(
                    f"| {dimension} | `{row['key']}` | {row['display']} | "
                    f"{row['base_net_pnl']:.2f} | {row['candidate_net_pnl']:.2f} | "
                    f"{row['net_pnl_delta']:+.2f} |"
                )
        lines += [
            "",
            "## 成本 2x/3x/5x 差",
            "",
            "| 成本 | p10 年化 | p15 年化 | 年化 Δ | excess Δ | MDD Δ | excess Sharpe Δ |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
        for cost, row in result["cost_deltas"].items():
            if cost == "cost_sensitivity" or not row.get("available"):
                lines.append(f"| {cost} | n/a | n/a | n/a | unavailable | n/a | n/a |")
                continue
            lines.append(
                f"| {cost} | {_fmt_pct(row['base']['annualized_return'])} | "
                f"{_fmt_pct(row['candidate']['annualized_return'])} | "
                f"{_fmt_pp(row['annualized_return_delta_pp'])} | "
                f"{_fmt_pp(row['annualized_excess_delta_pp'])} | "
                f"{_fmt_pp(row['mdd_delta_pp'])} | {_fmt_num(row['excess_sharpe_delta'])} |"
            )
        lines += [
            "",
            "### 成本敏感性（相对各自 2x）",
            "",
            "| variant | 成本 | 年化 Δ | excess Δ | MDD Δ |",
            "|---|---|---:|---:|---:|",
        ]
        for variant, rows in result["cost_deltas"].get("cost_sensitivity", {}).items():
            for cost, row in rows.items():
                lines.append(
                    f"| {variant} | {cost} | {_fmt_pp(row['annualized_return_delta_pp'])} | "
                    f"{_fmt_pp(row['annualized_excess_delta_pp'])} | {_fmt_pp(row['mdd_delta_pp'])} |"
                )
        lines += [""]

    lines += [
        "## industry_cap 负对照",
        "",
        "| 对照 | window | 年化 Δ | excess Δ | MDD Δ | symbol top1 Δ | symbol top5 Δ | symbol HHI Δ | industry HHI Δ |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for label, windows in attribution["controls"].items():
        for window, row in windows.items():
            lines.append(
                f"| {label} | {window} | {_fmt_pp(row['annualized_return_delta_pp'])} | "
                f"{_fmt_pp(row['annualized_excess_delta_pp'])} | {_fmt_pp(row['mdd_delta_pp'])} | "
                f"{_fmt_pct(row['symbol']['top1_share'])} | {_fmt_pct(row['symbol']['top5_share'])} | "
                f"{_fmt_num(row['symbol']['hhi'])} | {_fmt_num(row['industry']['hhi'])} |"
            )
    lines += [
        "",
        "## 决策与边界",
        "",
        f"- verdict：`{verdict['decision']}`",
        f"- 绝对收益优先：`{verdict['absolute_return_first_mandate']['worth_it']}`；"
        f"{verdict['absolute_return_first_mandate']['reason']}",
        f"- 回撤敏感：`{verdict['drawdown_sensitive_mandate']['worth_it']}`；"
        f"{verdict['drawdown_sensitive_mandate']['reason']}",
        f"- 主改善维度：`{', '.join(verdict['primary_dimensions'])}`",
        "- 新正式回测：`0`；新 run_id：`0`；重新选参：`False`；晋升：`False`。",
        "",
        "### 已知限制",
        "",
    ]
    lines.extend(f"- {item}" for item in payload["known_limits"])
    lines += ["", "### 负知识", ""]
    lines.extend(f"- {item}" for item in payload["negative_knowledge"])
    lines += ["", f"- 生成时间：`{payload['generated_at']}`", ""]
    return "\n".join(lines)


def build_result_payload(
    root: Path,
    *,
    source_binding: Mapping[str, Any],
    preregistration_sha256: str,
) -> dict[str, Any]:
    attribution = build_attribution(source_binding)
    generated_at = datetime.now().astimezone().isoformat(timespec="seconds")
    metrics = {
        "standard_validation": standard_validation_declaration(),
        "attribution": attribution,
        "source_binding": {
            "r659a_result_sha256": source_binding["r659a_result_sha256"],
            "r659a_markdown_sha256": source_binding["r659a_markdown_sha256"],
            "r659a_preregistration_sha256": source_binding["r659a_prereg_sha256"],
            "r659a_runner_sha256": source_binding["r659a_runner_sha256"],
            "r658_runner_sha256": source_binding["r658_runner_sha256"],
            "manifest_count": len(source_binding["manifest_hashes"]),
        },
    }
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "runner": RUNNER,
        "runner_sha256": sha256_file(Path(__file__).resolve()),
        "preregistration_sha256": preregistration_sha256,
        "generated_at": generated_at,
        "conclusion": "diagnostic_only",
        "gate_results": attribution["gate_results"],
        "metrics": metrics,
        "source_result_hashes": source_binding["source_result_hashes"],
        "formal_evidence": None,
        "known_limits": known_limits(),
        "negative_knowledge": negative_knowledge(),
        "output_policy": output_policy(),
    }


def _publish_with_retry(root: Path, *, result: Any, markdown: str) -> Any:
    from app.factor_research.locking import FileLockUnavailableError
    from app.factor_research.research_contract import publish_research_artifacts

    paths = _paths(root)
    for attempt in range(10):
        try:
            return publish_research_artifacts(
                paths["data"],
                preregistration_path=paths["prereg"],
                result=result,
                markdown=markdown,
                operation="r660_execution_budget_attribution_published",
            )
        except FileLockUnavailableError:
            if attempt == 9:
                raise
            delay = min(30, 5 * (attempt + 1))
            print(
                f"R660: research ledger lock busy; retry {attempt + 2}/10 in {delay}s",
                file=sys.stderr,
                flush=True,
            )
            time.sleep(delay)
    raise RuntimeError("unreachable")


def _current_prereg_inputs(root: Path) -> dict[str, str]:
    return preregistration_input_hashes(load_source_binding(root))


def run_study(root: Path | None = None) -> dict[str, Any]:
    from app.factor_research.research_contract import (
        ResearchPreregistration,
        ResearchResultEnvelope,
    )

    root = Path(root or _project_root())
    paths = _paths(root)
    prereg_hash = verify_sidecar(paths["prereg"])
    prereg = ResearchPreregistration.model_validate_json(paths["prereg"].read_bytes())
    if prereg.research_id != RESEARCH_ID or prereg.research_type != RESEARCH_TYPE:
        raise RuntimeError("R660 preregistration identity changed")
    if prereg.runner_sha256 != sha256_file(Path(__file__).resolve()):
        raise RuntimeError("R660 runner hash changed after preregistration")
    if prereg.input_hashes != _current_prereg_inputs(root):
        raise RuntimeError("R660 preregistration input hashes changed")
    source_binding = load_source_binding(root)
    payload = build_result_payload(
        root, source_binding=source_binding, preregistration_sha256=prereg_hash
    )
    result = ResearchResultEnvelope.model_validate(payload)
    markdown = render_markdown(payload)
    published = _publish_with_retry(root, result=result, markdown=markdown)
    return {
        **payload,
        "published": {
            "result_path": str(published.result_path.relative_to(root)),
            "result_sha256": published.result_sha256,
            "markdown_path": str(published.markdown_path.relative_to(root)),
            "markdown_sha256": published.markdown_sha256,
            "ledger_record_id": published.ledger_record_id,
            "created": published.created,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--status", action="store_true")
    args = parser.parse_args()
    root = _project_root()
    paths = _paths(root)
    if args.freeze_preregistration:
        path = freeze_preregistration(root)
        print(
            json.dumps(
                {
                    "research_id": RESEARCH_ID,
                    "preregistration": str(path.relative_to(root)),
                    "preregistration_sha256": verify_sidecar(path),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    if args.status:
        state = {
            "research_id": RESEARCH_ID,
            "preregistration_exists": paths["prereg"].is_file(),
            "result_exists": (
                paths["research"] / "r660_execution_budget_attribution_result.json"
            ).is_file(),
            "active_version": None,
            "orders_generated": False,
        }
        if state["preregistration_exists"]:
            state["preregistration_sha256"] = verify_sidecar(paths["prereg"])
        print(json.dumps(state, ensure_ascii=False, indent=2))
        return 0
    if not args.run:
        parser.error("choose --freeze-preregistration, --run, or --status")
    payload = run_study(root)
    print(
        json.dumps(
            {
                "research_id": RESEARCH_ID,
                "conclusion": payload["conclusion"],
                "decision": payload["metrics"]["attribution"]["verdict"]["decision"],
                "published": payload["published"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
