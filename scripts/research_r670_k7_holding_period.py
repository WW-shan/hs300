#!/usr/bin/env python3
"""R670: one-axis K7 holding-period diagnostic with 24 new historical runs.

The 60-day R659A p10/c3 records are the immutable baseline. Only the actual
matrix max_hold_days changes between 40, 60 and 80 trading days. This is
research-only, uses local historical data and never activates a strategy.
"""
from __future__ import annotations

import argparse
import copy
import json
import math
import numbers
import re
import sys
import tempfile
import time
from collections.abc import Mapping
from datetime import date, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import research_r664_factor_reuse as base  # noqa: E402

from app.backtest.evidence import runtime_version  # noqa: E402
from app.backtest.strategy import BacktestResultPolicy  # noqa: E402
from app.factor_research.evidence_guard import require_formal_evidence  # noqa: E402
from app.factor_research.locking import FileLockUnavailableError  # noqa: E402
from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
)
from app.factor_research.standard_parameter_mc import (  # noqa: E402
    bootstrap_equity_curve,
    build_standard_parameter_artifacts,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)

RESEARCH_ID = "R670"
RESEARCH_TYPE = "diagnostic_simulation"
RUNNER = "scripts/research_r670_k7_holding_period.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r670_k7_holding_period_preregistration.json"
)
PREREG_PATH = ROOT / RESEARCH_PREREGISTRATION
RESULT_PATH = ROOT / "data/factor_research/research/r670_k7_holding_period_result.json"
MARKDOWN_PATH = RESULT_PATH.with_suffix(".md")
BASE_VARIANT = "p10_c3_h60"
NEW_VARIANTS = ("p10_c3_h40", "p10_c3_h80")
VARIANT_ORDER = (BASE_VARIANT, *NEW_VARIANTS)
HOLD_DAYS = {BASE_VARIANT: 60, NEW_VARIANTS[0]: 40, NEW_VARIANTS[1]: 80}
SCORE_FIELD = "r657_k7_cq_w0p25_source_score"
BASE_MAX_POSITIONS = 10
BASE_INDUSTRY_CAP = 3
FOLDS = base.FOLDS
OUTER_WINDOWS = base.OUTER_WINDOWS
ALL_WINDOWS = base.ALL_WINDOWS
START = base.START
CUTOFF = base.CUTOFF
_OUTER_COSTS = dict(base._OUTER_COSTS)
_COST_PROFILES = dict(base._COST_PROFILES)
_RUN_ID_RE = re.compile(r"[0-9a-f]{10,32}\Z")
_SHA_RE = re.compile(r"[0-9a-f]{64}\Z")


def _r659a() -> Any:
    return base._r659a()


def _r664() -> Any:
    return base


def _r668() -> Any:
    return base._load_module("research_r668_revenue_growth_increment")


def _r644() -> Any:
    return base._r644()


def _r578() -> Any:
    return base._r578()


def _r651() -> Any:
    return base._r651()


def sha256(path: Path) -> str:
    return base.sha256(path)


def verify_sidecar(path: Path) -> str:
    return base.verify_sidecar(path)


def canonical_sha256(value: Any) -> str:
    return base.canonical_sha256(value)


def output_policy() -> dict[str, Any]:
    return {
        "active_version": None,
        "orders_generated": False,
        "paper_target_generated": False,
        "production_enabled": False,
    }


def variant_specs() -> tuple[dict[str, Any], ...]:
    return tuple(
        {
            "variant": variant,
            "kind": "base" if variant == BASE_VARIANT else "holding_period",
            "source": (
                "R659A p10/c3/R657A K7 deterministic replay"
                if variant == BASE_VARIANT
                else f"R670 fixed K7 max_hold_days={HOLD_DAYS[variant]}"
            ),
            "score_field": SCORE_FIELD,
            "max_hold_days": HOLD_DAYS[variant],
            "max_positions": BASE_MAX_POSITIONS,
            "industry_cap": BASE_INDUSTRY_CAP,
            "top_rank": 20,
            "stop_loss": -0.12,
            "trailing_stop": None,
        }
        for variant in VARIANT_ORDER
    )


def run_plan() -> dict[str, Any]:
    runs = []
    for variant in VARIANT_ORDER:
        for fold in FOLDS:
            runs.append({"phase": "train_fold", "variant": variant, "window": fold["id"], "cost": "2x"})
        for window, costs in _OUTER_COSTS.items():
            for cost in costs:
                runs.append({"phase": "outer", "variant": variant, "window": window, "cost": cost})
    new_runs = [row for row in runs if row["variant"] in NEW_VARIANTS]
    reuse_runs = [row for row in runs if row["variant"] == BASE_VARIANT]
    counts = {
        "new": len(new_runs),
        "reuse": len(reuse_runs),
        "total": len(runs),
        "per_variant": {
            variant: sum(row["variant"] == variant for row in runs)
            for variant in VARIANT_ORDER
        },
    }
    expected = {
        "new": 24,
        "reuse": 12,
        "total": 36,
        "per_variant": {variant: 12 for variant in VARIANT_ORDER},
    }
    if counts != expected:
        raise RuntimeError(f"R670 frozen run budget changed: {counts}")
    return {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "base_variant": BASE_VARIANT,
        "new_variants": NEW_VARIANTS,
        "runs": runs,
        "new_runs": new_runs,
        "reuse_runs": reuse_runs,
        "counts": counts,
    }


def selection_protocol() -> dict[str, Any]:
    return {
        "version": "r670_holding_period_canonical_v1",
        "selection_scope": "train_f1_f2_f3_2x_holding_period_minus_h60",
        "eligibility": {
            "mean_incremental_excess_annual": ">0",
            "compounded_incremental_return": ">0",
            "min_incremental_sharpe": ">0",
            "missing": "ineligible_not_zero",
        },
        "eligibility_before_frontier": True,
        "pareto_dimensions": [
            "mean_incremental_excess_annual",
            "min_incremental_sharpe",
            "worst_fold_max_drawdown",
        ],
        "pareto_sense": "maximize_all",
        "ranking": [
            "mean_incremental_excess_annual_desc",
            "min_incremental_sharpe_desc",
            "compounded_incremental_return_desc",
            "mean_incremental_sharpe_desc",
            "frozen_order_asc",
        ],
        "return_only_prefilter": False,
        "validation_used_for_selection": False,
        "recent_used_for_selection": False,
    }


def preregistration_selection_sections() -> dict[str, Any]:
    protocol = selection_protocol()
    digest = canonical_sha256(protocol)
    return {
        "parameters": {"selection_protocol": protocol, "selection_protocol_sha256": digest},
        "gates": {"selection_protocol": protocol, "selection_protocol_sha256": digest},
    }


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _dominates(left: Mapping[str, Any], right: Mapping[str, Any]) -> bool:
    lhs = [_number(left.get(key)) for key in selection_protocol()["pareto_dimensions"]]
    rhs = [_number(right.get(key)) for key in selection_protocol()["pareto_dimensions"]]
    if any(value is None for value in lhs + rhs):
        return False
    return all(a >= b for a, b in zip(lhs, rhs, strict=True)) and any(
        a > b for a, b in zip(lhs, rhs, strict=True)
    )


def select_incremental_risk_return(points: list[dict[str, Any]]) -> dict[str, Any]:
    if len(points) != len(NEW_VARIANTS):
        raise ValueError("R670 selection requires exactly the two frozen alternatives")
    names = [str(row.get("parameter") or row.get("variant") or "") for row in points]
    if set(names) != set(NEW_VARIANTS) or len(set(names)) != len(names):
        raise ValueError("R670 selection point identities differ from frozen alternatives")
    copied = copy.deepcopy(points)
    for point, name in zip(copied, names, strict=True):
        point["parameter"] = name
        point["variant"] = name
        reasons = []
        for field, label in (
            ("mean_incremental_excess_annual", "mean_incremental_excess_not_positive"),
            ("compounded_incremental_return", "compounded_incremental_return_not_positive"),
            ("min_incremental_sharpe", "min_incremental_sharpe_not_positive"),
        ):
            value = _number(point.get(field))
            if value is None or value <= 0.0:
                reasons.append(label)
        for field in ("worst_fold_max_drawdown", "mean_incremental_sharpe"):
            if _number(point.get(field)) is None:
                reasons.append(f"{field}_missing_or_nonfinite")
        point["selection_eligible"] = not reasons
        point["exclusion_reasons"] = reasons
        point["selected"] = False
        point["selection_rank"] = None
    eligible = [row for row in copied if row["selection_eligible"]]
    frontier = [
        row["parameter"]
        for row in eligible
        if not any(
            other["parameter"] != row["parameter"] and _dominates(other, row)
            for other in eligible
        )
    ]

    def sort_key(row: Mapping[str, Any]) -> tuple[float, float, float, float, int]:
        values = [
            _number(row.get(field))
            for field in (
                "mean_incremental_excess_annual",
                "min_incremental_sharpe",
                "compounded_incremental_return",
                "mean_incremental_sharpe",
            )
        ]
        return (
            *[-value if value is not None else math.inf for value in values],
            int(row.get("order") or 0),
        )

    ranked = sorted((row for row in eligible if row["parameter"] in frontier), key=sort_key)
    selected = ranked[0] if ranked else None
    for index, point in enumerate(ranked, start=1):
        point["selection_rank"] = index
        point["selected"] = index == 1
    return {
        "points": copied,
        "eligible_points": [row["parameter"] for row in eligible],
        "risk_return_pareto_frontier": frontier,
        "selected_variant": selected["parameter"] if selected else None,
        "selected_point": selected,
        "no_winner_reason": None if selected else "no_point_passed_incremental_eligibility",
        "ranking_within_frontier": [
            {"variant": row["variant"], "rank": row["selection_rank"]} for row in ranked
        ],
        "validation_confirmation": {
            "selected_variant": None,
            "validation_confirmed": False,
            "not_run_as_confirmation": True,
            "status": "not_run",
            "reselect_performed": False,
        },
        "selection_policy": "r670_all_point_eligibility_then_risk_return_pareto_then_return_first",
        "selection_protocol_sha256": canonical_sha256(selection_protocol()),
    }


def all_base_replays_exact(runs: dict[str, dict[str, Any]]) -> bool:
    if not runs:
        return False
    required = (
        "prepared_signature_match", "curve_sha_match",
        "stats_match", "trade_count_match",
    )
    for run in runs.values():
        checks = run.get("replay_checks")
        if not isinstance(checks, dict) or any(
            checks.get(key) is not True for key in required
        ) or len(str(checks.get("actual_curve_sha256") or "")) != 64:
            return False
    return True


def _load_prepared(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    loaded, source = base._load_base_binding(root)
    r630 = _r644()._r630()
    if source["score_field"] != SCORE_FIELD:
        raise RuntimeError("R670 source score changed")
    for window in ALL_WINDOWS:
        prepared = loaded["prepared_by_window"][window]
        preview = r630._prepared_preview(prepared)
        if preview != source["prepared_matrix"][window]:
            raise RuntimeError(f"R670 prepared matrix changed: {window}")
        if preview["symbols"] != 283 or SCORE_FIELD not in prepared.market_data.fields:
            raise RuntimeError(f"R670 frozen 283-symbol K7 matrix changed: {window}")
        observed = r630.array_digest(prepared.market_data.fields[SCORE_FIELD])
        if observed != source["score_binding"][window][SCORE_FIELD]:
            raise RuntimeError(f"R670 K7 score digest changed: {window}")
    return {
        **loaded,
        "root": root,
        "source_binding": source,
        "prepared_matrix": source["prepared_matrix"],
        "score_binding": source["score_binding"],
        "score_fingerprint": canonical_sha256(source["score_binding"]),
    }


def _build_config(
    binding: dict[str, Any],
    prepared: Any,
    *,
    service: Any,
    start: date,
    end: date,
    cost: str,
    max_hold_days: int,
    config_builder: Any = None,
) -> Any:
    if max_hold_days not in HOLD_DAYS.values():
        raise ValueError("R670 holding period outside frozen 40/60/80")
    builder = config_builder
    if builder is None:
        r533 = _r578()._load_module("research_r533_core_formal_portfolio")
        builder = r533.build_formal_config
    config = builder(
        binding["p5"], prepared, start=start, end=end,
        max_positions=BASE_MAX_POSITIONS, max_hold_days=max_hold_days,
        cost_label=cost, score_field=SCORE_FIELD,
    )
    config.overrides = {
        **(config.overrides or {}),
        "max_hold_days": max_hold_days,
        "stop_loss": -0.12,
        "trailing_stop": None,
    }
    config.params = {
        **(config.params or {}),
        "industry_by_symbol": binding["runtime_fixed"]["industries"],
        "max_industry_positions": BASE_INDUSTRY_CAP,
    }
    config.max_exposure_pct = 1.0
    config.position_sizing = "equal"
    config.position_policy = None
    config.position_policy_params = None
    config.hs300 = False
    return config


def _prepare_for_config(
    binding: dict[str, Any], base_prepared: Any, config: Any
) -> Any:
    """Use the project matrix preparer with the immutable local history view."""
    service = binding["service"]
    signature = service._matrix_prepare_signature(config)
    if base_prepared.signature == signature:
        return base_prepared
    prepared = service.prepare_matrix_optimization(
        [config], market_data_override=base_prepared.market_data
    )
    if prepared.signature != signature:
        raise RuntimeError("R670 horizon-specific prepared signature mismatch")
    if str(prepared.load_end) > str(CUTOFF):
        raise RuntimeError("R670 prepared matrix exceeds the historical cutoff")
    labels = tuple(str(value) for value in prepared.market_data.timestamp_labels)
    base_labels = tuple(str(value) for value in base_prepared.market_data.timestamp_labels)
    common_start = labels.index(base_labels[0])
    common_stop = common_start + len(base_labels)
    if labels[common_start:common_stop] != base_labels:
        raise RuntimeError("R670 horizon matrix does not preserve baseline dates")
    from app.backtest.matrix import slice_market_data_matrix

    sliced = slice_market_data_matrix(prepared.market_data, common_start, common_stop)
    r630 = _r644()._r630()
    if r630._prepared_preview(prepared)["symbols"] != 283:
        raise RuntimeError("R670 horizon matrix changed fixed 283-symbol pool")
    for field in ("open", "high", "low", "close", "volume", "tradable"):
        if r630.array_digest(getattr(sliced, field)) != r630.array_digest(
            getattr(base_prepared.market_data, field)
        ):
            raise RuntimeError(f"R670 horizon matrix changed historical {field}")
    if r630.array_digest(sliced.fields[SCORE_FIELD]) != r630.array_digest(
        base_prepared.market_data.fields[SCORE_FIELD]
    ):
        raise RuntimeError("R670 horizon matrix changed frozen K7 score")
    return prepared


def _horizon_prepared_bindings(loaded: dict[str, Any]) -> dict[str, Any]:
    matrices: dict[str, dict[str, Any]] = {}
    signatures: dict[str, dict[str, Any]] = {}
    r630 = _r644()._r630()
    for variant in NEW_VARIANTS:
        matrices[variant] = {}
        signatures[variant] = {}
        for window, window_spec in ALL_WINDOWS.items():
            base_prepared = loaded["prepared_by_window"][window]
            config = _build_config(
                loaded, base_prepared, service=loaded["service"],
                start=window_spec["start"], end=window_spec["end"], cost="2x",
                max_hold_days=HOLD_DAYS[variant],
            )
            prepared = _prepare_for_config(loaded, base_prepared, config)
            typed = _typed_config_checks(
                config, prepared=prepared, service=loaded["service"],
                score_field=SCORE_FIELD, start=window_spec["start"],
                end=window_spec["end"], cost="2x", max_positions=BASE_MAX_POSITIONS,
                industry_cap=BASE_INDUSTRY_CAP, max_hold_days=HOLD_DAYS[variant],
                label=f"R670 binding:{variant}:{window}",
            )
            preview = r630._prepared_preview(prepared)
            if preview["symbols"] != 283 or str(preview["end"]) > str(CUTOFF):
                raise RuntimeError(f"R670 {variant}:{window} matrix violates pool/cutoff")
            matrices[variant][window] = preview
            signatures[variant][window] = {
                "signature_sha256": canonical_sha256(
                    json.dumps(list(prepared.signature), default=str, ensure_ascii=False)
                ),
                "start_id": int(prepared.start_id), "stop_id": int(prepared.stop_id),
                "load_start": str(prepared.load_start), "load_end": str(prepared.load_end),
                "sim_end": str(prepared.sim_end), "typed_config_checks": typed,
                "score_binding": {
                    SCORE_FIELD: r630.array_digest(prepared.market_data.fields[SCORE_FIELD]),
                },
            }
    return {
        "method": "StrategyBacktestService.prepare_matrix_optimization with fixed local market_data_override; no future bars synthesized",
        "baseline": {
            "windows": loaded["prepared_matrix"], "score_binding": loaded["score_binding"],
        },
        "horizons": matrices, "signatures": signatures,
        "source_prepared_matrix_sha256": canonical_sha256(loaded["prepared_matrix"]),
        "source_score_binding_sha256": loaded["score_fingerprint"],
    }


def _typed_config_checks(
    config: Any,
    *,
    prepared: Any,
    service: Any,
    score_field: str,
    start: date,
    end: date,
    cost: str,
    max_positions: int,
    industry_cap: int,
    max_hold_days: int,
    label: str,
) -> dict[str, Any]:
    if score_field != SCORE_FIELD or max_hold_days not in HOLD_DAYS.values():
        raise ValueError(f"R670:{label}: score or holding period outside frozen design")
    params = getattr(config, "params", None) or {}
    overrides = getattr(config, "overrides", None) or {}
    checks = {
        "typed_config_start": str(getattr(config, "start", None)) == str(start),
        "typed_config_end": str(getattr(config, "end", None)) == str(end),
        "typed_config_max_positions": getattr(config, "max_positions", None) == max_positions,
        "typed_config_industry_cap": params.get("max_industry_positions") == industry_cap,
        "typed_config_top_rank": params.get("top_rank") == max(20, max_positions),
        "typed_config_max_hold_days": overrides.get("max_hold_days") == max_hold_days,
        "typed_config_stop_loss": base._float_matches(overrides.get("stop_loss"), -0.12),
        "typed_config_trailing_stop_none": overrides.get("trailing_stop") is None,
        "typed_config_matching_open_t1": getattr(config, "matching", None) == "open_t+1",
        "typed_config_max_exposure": base._float_matches(getattr(config, "max_exposure_pct", None), 1.0),
        "typed_config_equal_sizing": (
            getattr(config, "position_sizing", None) == "equal"
            and getattr(config, "position_policy", None) is None
            and getattr(config, "position_policy_params", None) is None
        ),
        "typed_config_hs300_false": getattr(config, "hs300", None) is False,
        "typed_config_single_score": (params.get("scoring") or {}) == {score_field: 1.0},
        "typed_config_direction_high": (params.get("directions") or {}).get(score_field) == "high",
        "prepared_signature": prepared.signature == service._matrix_prepare_signature(config),
        **{
            f"typed_config_{field}": base._float_matches(getattr(config, field, None), expected)
            for field, expected in _COST_PROFILES[cost].items()
        },
    }
    if not all(checks.values()):
        raise RuntimeError(f"R670:{label}: typed config gate failed: {[key for key, value in checks.items() if not value]}")
    return checks


def _run_window(
    binding: dict[str, Any],
    *,
    start: date,
    end: date,
    cost_label: str,
    max_hold_days: int,
    label: str,
) -> dict[str, Any]:
    prepared = binding["prepared_by_window"][
        next(window for window, spec in ALL_WINDOWS.items() if spec["start"] == start and spec["end"] == end)
    ]
    config = _build_config(
        binding, prepared, service=binding["service"], start=start, end=end,
        cost=cost_label, max_hold_days=max_hold_days,
    )
    prepared = _prepare_for_config(binding, prepared, config)
    _typed_config_checks(
        config, prepared=prepared, service=binding["service"], score_field=SCORE_FIELD,
        start=start, end=end, cost=cost_label, max_positions=BASE_MAX_POSITIONS,
        industry_cap=BASE_INDUSTRY_CAP, max_hold_days=max_hold_days, label=label,
    )
    result = binding["service"].run_with_evidence(config, prepared=prepared)
    if result.error:
        raise RuntimeError(f"R670:{label}: {result.error}")
    evidence = require_formal_evidence(result, label=f"R670:{label}")
    formal = evidence["formal_status"]
    if not _RUN_ID_RE.fullmatch(str(formal.get("run_id") or "")) or not _SHA_RE.fullmatch(
        str(formal.get("manifest_sha256") or "")
    ):
        raise RuntimeError(f"R670:{label}: formal run identity invalid")
    trades = [
        trade if isinstance(trade, dict) else binding["service"]._trade_to_dict(trade)
        for trade in result.trades
    ]
    return {
        "label": label,
        "start": str(start),
        "end": str(end),
        "cost": cost_label,
        "stats": binding["p5"]._select_stats(result.stats),
        "trade_count": len(trades),
        "curve": list(result.equity_curve),
        "trades": trades,
        "prepared_signature_match": True,
        "formal_evidence": {
            key: formal.get(key)
            for key in (
                "schema_version", "run_id", "persistence", "lookahead",
                "execution_timing", "manifest_path", "manifest_sha256",
            )
        },
    }


def _non_evidence_replay(
    binding: dict[str, Any], *, variant: str, window: str, cost: str
) -> dict[str, Any]:
    spec = next(row for row in variant_specs() if row["variant"] == variant)
    window_spec = ALL_WINDOWS[window]
    start, end = window_spec["start"], window_spec["end"]
    prepared = binding["prepared_by_window"][window]
    label = f"r670_nonevidence_{variant}_{window}_{cost}"
    config = _build_config(
        binding, prepared, service=binding["service"], start=start, end=end,
        cost=cost, max_hold_days=spec["max_hold_days"],
    )
    prepared = _prepare_for_config(binding, prepared, config)
    checks = _typed_config_checks(
        config, prepared=prepared, service=binding["service"], score_field=SCORE_FIELD,
        start=start, end=end, cost=cost, max_positions=BASE_MAX_POSITIONS,
        industry_cap=BASE_INDUSTRY_CAP, max_hold_days=spec["max_hold_days"], label=label,
    )
    result = binding["service"].run(
        config, prepared=prepared,
        result_policy=BacktestResultPolicy(include_monte_carlo=False),
    )
    if result.error:
        raise RuntimeError(f"R670:{label}: {result.error}")
    trades = [
        trade if isinstance(trade, dict) else binding["service"]._trade_to_dict(trade)
        for trade in result.trades
    ]
    run = {
        "label": label, "variant": variant, "window": window, "cost": cost,
        "start": str(start), "end": str(end), "curve": list(result.equity_curve),
        "stats": binding["p5"]._select_stats(result.stats), "trades": trades,
        "trade_count": len(trades), "typed_config_checks": checks,
        "max_hold_days": spec["max_hold_days"],
        "source": "r670_non_evidence_replay",
    }
    hs300 = _r644()._r554()._load_hs300_returns(binding["service"])
    equal_weight = _r644()._r554()._load_equal_weight_returns(binding["candidate_panel"])
    run["metrics"] = _r644()._r630()._run_metrics(run, hs300, equal_weight)
    return run


def replay_reused_curves(binding: dict[str, Any]) -> dict[str, dict[str, Any]]:
    sources = {
        key.replace("p10_c3|", f"{BASE_VARIANT}|", 1): value
        for key, value in binding["source_binding"]["public_runs"].items()
        if key.startswith("p10_c3|")
    }
    if len(sources) != 12:
        raise RuntimeError("R670 baseline source count changed")
    replayed = {}
    for key, source in sources.items():
        window, cost = str(source["window"]), str(source["cost"])
        print(f"R670: replaying {key}", flush=True)
        run = _non_evidence_replay(binding, variant=BASE_VARIANT, window=window, cost=cost)
        expected_curve = source["metrics"]["comparison"]["curve_sha256"]
        actual_curve = run["metrics"]["comparison"]["curve_sha256"]
        checks = {
            "prepared_signature_match": bool(run["typed_config_checks"]["prepared_signature"]),
            "curve_sha_match": actual_curve == expected_curve,
            "stats_match": run["stats"] == source["stats"],
            "trade_count_match": run["trade_count"] == int(source["trade_count"]),
        }
        if not all(checks.values()):
            raise RuntimeError(f"R670 baseline replay mismatch: {key}: {checks}")
        run.update({
            "phase": source["phase"], "variant": BASE_VARIANT,
            "run_id": source["run_id"],
            "manifest_path": source["manifest_path"],
            "manifest_sha256": source["manifest_sha256"],
            "formal_evidence": source["formal_evidence"],
            "source": "published_R659A_base_deterministic_replay",
            "replay_checks": {
                **checks, "expected_curve_sha256": expected_curve,
                "actual_curve_sha256": actual_curve,
            },
        })
        replayed[key] = run
    if not all_base_replays_exact(replayed) or set(replayed) != {
        f"{row['variant']}|{row['window']}|{row['cost']}"
        for row in run_plan()["reuse_runs"]
    }:
        raise RuntimeError(
            "R670 baseline replay grid or checks are not exact: "
            f"keys={sorted(replayed)}, checks={all_base_replays_exact(replayed)}"
        )
    return replayed


def sample_only(root: Path | None = None) -> dict[str, Any]:
    binding = _load_prepared(root or ROOT)
    source = binding["source_binding"]["public_runs"]["p10_c3|validation|2x"]
    run = _non_evidence_replay(binding, variant=BASE_VARIANT, window="validation", cost="2x")
    checks = {
        "typed_config_match": all(run["typed_config_checks"].values()),
        "prepared_signature_match": run["typed_config_checks"]["prepared_signature"],
        "curve_sha_match": run["metrics"]["comparison"]["curve_sha256"] == source["metrics"]["comparison"]["curve_sha256"],
        "stats_match": run["stats"] == source["stats"],
        "trade_count_match": run["trade_count"] == source["trade_count"],
    }
    if not all(checks.values()):
        raise RuntimeError(f"R670 baseline sample mismatch: {checks}")
    return {
        "status": "pass", "sample_key": f"{BASE_VARIANT}|validation|2x",
        "checks": checks, "typed_config_checks": run["typed_config_checks"],
        "trade_count": run["trade_count"], "source_run_id": source["run_id"],
        "formal_evidence_saved": False, "manifest_created": False,
        "result_published": False,
    }


def sample_candidate_only(root: Path | None = None, *, variant: str = NEW_VARIANTS[0]) -> dict[str, Any]:
    if variant not in NEW_VARIANTS:
        raise ValueError("R670 sample outside frozen alternatives")
    run = _non_evidence_replay(
        _load_prepared(root or ROOT), variant=variant, window="validation", cost="2x"
    )
    return {
        "status": "pass", "variant": variant, "window": "validation", "cost": "2x",
        "max_hold_days": HOLD_DAYS[variant], "trade_count": run["trade_count"],
        "typed_config_checks": run["typed_config_checks"],
        "prepared_signature_match": run["typed_config_checks"]["prepared_signature"],
        "formal_evidence_saved": False, "manifest_created": False,
        "result_published": False,
    }


def _manifest_execution_gate(
    manifest: dict[str, Any], *, variant: str, window: str, cost: str, label: str
) -> dict[str, Any]:
    spec = next(row for row in variant_specs() if row["variant"] == variant)
    window_spec = ALL_WINDOWS[window]
    config = manifest.get("config") or {}
    params = config.get("params") or {}
    overrides = config.get("overrides") or {}
    checks = {
        "window_start": config.get("start") == str(window_spec["start"]),
        "window_end": config.get("end") == str(window_spec["end"]),
        "max_positions": config.get("max_positions") == BASE_MAX_POSITIONS,
        "industry_cap": params.get("max_industry_positions") == BASE_INDUSTRY_CAP,
        "top_rank": params.get("top_rank") == 20,
        "max_hold_days": overrides.get("max_hold_days") == spec["max_hold_days"],
        "stop_loss": base._float_matches(overrides.get("stop_loss"), -0.12),
        "trailing_stop_none": overrides.get("trailing_stop") is None,
        "matching_open_t1": (
            config.get("matching") == "open_t+1"
            and config.get("entry_fill") == "open_t+1"
            and config.get("exit_fill") == "open_t+1"
        ),
        "max_exposure_1": base._float_matches(config.get("max_exposure_pct"), 1.0),
        "hs300_false": config.get("hs300") is False,
        "equal_sizing": (
            config.get("position_sizing") == "equal"
            and config.get("position_policy") is None
            and config.get("position_policy_params") is None
        ),
        "score_direction_high": (params.get("directions") or {}).get(SCORE_FIELD) == "high",
        "score_weight_one": (params.get("scoring") or {}) == {SCORE_FIELD: 1.0},
        **{
            field: base._float_matches(config.get(field), expected)
            for field, expected in _COST_PROFILES[cost].items()
        },
    }
    if not all(checks.values()):
        raise RuntimeError(f"R670:{label}: execution manifest gate failed: {checks}")
    return checks


def _record_formal_run(
    binding: dict[str, Any], run: dict[str, Any], *, phase: str, spec: dict[str, Any],
    window: str, cost: str, hs300: dict[str, float], equal_weight: dict[str, float],
    observed_manifests: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    formal = run.get("formal_evidence") or {}
    if any(formal.get(key) != expected for key, expected in (
        ("persistence", "saved"), ("lookahead", "passed"), ("execution_timing", "passed")
    )):
        raise RuntimeError(f"R670:{spec['variant']}:{window}:{cost}: formal evidence invalid")
    manifest_path = str(formal.get("manifest_path") or "")
    manifest_file = binding["root"] / "data" / manifest_path
    if not manifest_path.startswith("backtest_runs/") or not manifest_file.is_file():
        raise RuntimeError("R670 formal manifest missing")
    manifest_sha = sha256(manifest_file)
    if manifest_sha != formal.get("manifest_sha256"):
        raise RuntimeError("R670 formal manifest hash invalid")
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    if manifest.get("run_id") != formal.get("run_id"):
        raise RuntimeError("R670 formal run id mismatch")
    if (
        (manifest.get("persistence") or {}).get("status") != "saved"
        or (manifest.get("lookahead") or {}).get("status") != "passed"
        or (manifest.get("execution_timing") or {}).get("status") != "passed"
    ):
        raise RuntimeError("R670 manifest formal statuses invalid")
    execution_checks = _manifest_execution_gate(
        manifest, variant=spec["variant"], window=window, cost=cost,
        label=f"{spec['variant']}:{window}:{cost}",
    )
    if observed_manifests is not None:
        observed_manifests.append({
            "kind": "new_formal", "phase": phase, "variant": spec["variant"],
            "window": window, "cost": cost, "run_id": formal["run_id"],
            "manifest_path": manifest_path, "manifest_sha256": manifest_sha,
        })
    run.update({
        "phase": phase, "variant": spec["variant"], "window": window, "cost": cost,
        "max_hold_days": spec["max_hold_days"], "max_positions": BASE_MAX_POSITIONS,
        "industry_cap": BASE_INDUSTRY_CAP, "run_id": formal["run_id"],
        "manifest_path": manifest_path, "manifest_sha256": manifest_sha,
        "execution_checks": execution_checks,
    })
    run["metrics"] = _r644()._r630()._run_metrics(run, hs300, equal_weight)
    return run


def run_new_formal_runs(
    binding: dict[str, Any], *, observed_manifests: list[dict[str, Any]] | None = None
) -> dict[str, dict[str, Any]]:
    specs = {row["variant"]: row for row in variant_specs()}
    hs300 = _r644()._r554()._load_hs300_returns(binding["service"])
    equal_weight = _r644()._r554()._load_equal_weight_returns(binding["candidate_panel"])
    runs = {}
    for row in run_plan()["new_runs"]:
        spec = specs[row["variant"]]
        window_spec = ALL_WINDOWS[row["window"]]
        label = f"r670_{row['variant']}_{row['window']}_{row['cost']}"
        print(f"R670: running {label}", flush=True)
        run = _run_window(
            binding, start=window_spec["start"], end=window_spec["end"],
            cost_label=row["cost"], max_hold_days=spec["max_hold_days"], label=label,
        )
        runs[f"{row['variant']}|{row['window']}|{row['cost']}"] = _record_formal_run(
            binding, run, phase=row["phase"], spec=spec, window=row["window"],
            cost=row["cost"], hs300=hs300, equal_weight=equal_weight,
            observed_manifests=observed_manifests,
        )
    if len(runs) != 24:
        raise RuntimeError("R670 new formal run count changed")
    return runs


def _aggregate_fold_point(variant: str, all_runs: dict[str, dict[str, Any]]) -> dict[str, Any]:
    if variant not in NEW_VARIANTS:
        raise ValueError("R670 selection variant outside frozen alternatives")
    fold_rows = {}
    fold_delta_excess = {}
    fold_delta_total = {}
    fold_sharpes = {}
    for fold in FOLDS:
        run = all_runs[f"{variant}|{fold['id']}|2x"]
        base_run = all_runs[f"{BASE_VARIANT}|{fold['id']}|2x"]
        delta_excess = _required_finite(
            run["metrics"].get("excess_hs300_annual"), f"{variant}:{fold['id']}:excess"
        ) - _required_finite(
            base_run["metrics"].get("excess_hs300_annual"), f"base:{fold['id']}:excess"
        )
        delta_total = _required_finite(
            run["stats"].get("total_return"), f"{variant}:{fold['id']}:return"
        ) - _required_finite(
            base_run["stats"].get("total_return"), f"base:{fold['id']}:return"
        )
        sharpe = base._incremental_sharpe(base._aligned_daily_return_difference(run, base_run))
        fold_delta_excess[fold["id"]] = round(delta_excess, 10)
        fold_delta_total[fold["id"]] = round(delta_total, 10)
        fold_sharpes[fold["id"]] = round(sharpe, 10) if sharpe is not None else None
        fold_rows[fold["id"]] = {
            "label": fold["id"].upper(), "start": str(fold["start"]), "end": str(fold["end"]),
            "run_id": run["run_id"], "manifest_path": run["manifest_path"],
            "manifest_sha256": run["manifest_sha256"], "base_run_id": base_run["run_id"],
            "base_manifest_sha256": base_run["manifest_sha256"],
            "candidate_stats": run["stats"], "base_stats": base_run["stats"],
            "candidate_metrics": run["metrics"], "base_metrics": base_run["metrics"],
            "delta_excess_hs300_annual": round(delta_excess, 10),
            "delta_total_return": round(delta_total, 10),
            "incremental_sharpe": fold_sharpes[fold["id"]],
            "candidate_trade_count": int(run["trade_count"]),
            "base_trade_count": int(base_run["trade_count"]),
        }
    sharpes = list(fold_sharpes.values())
    compounded_candidate = math.prod(
        1.0 + _required_finite(fold_rows[fold["id"]]["candidate_stats"].get("total_return"), "candidate compounded")
        for fold in FOLDS
    ) - 1.0
    compounded_base = math.prod(
        1.0 + _required_finite(fold_rows[fold["id"]]["base_stats"].get("total_return"), "base compounded")
        for fold in FOLDS
    ) - 1.0
    return {
        "parameter": variant, "variant": variant, "label": variant,
        "order": VARIANT_ORDER.index(variant),
        "params": {
            "variant": variant, "max_hold_days": HOLD_DAYS[variant],
            "max_positions": BASE_MAX_POSITIONS, "industry_cap": BASE_INDUSTRY_CAP,
        },
        "base_variant": BASE_VARIANT,
        "fold_incremental_excess_annual": fold_delta_excess,
        "fold_incremental_total_return": fold_delta_total,
        "fold_incremental_sharpe": fold_sharpes,
        "min_incremental_sharpe": min(sharpes) if all(value is not None for value in sharpes) else None,
        "mean_incremental_sharpe": sum(sharpes) / len(sharpes) if all(value is not None for value in sharpes) else None,
        "total_incremental_return": round(sum(fold_delta_total.values()), 10),
        "compounded_incremental_return": round(compounded_candidate - compounded_base, 10),
        "worst_fold_max_drawdown": min(
            _required_finite(fold_rows[fold["id"]]["candidate_stats"].get("max_drawdown"), "candidate MDD")
            for fold in FOLDS
        ),
        "trade_count": sum(row["candidate_trade_count"] for row in fold_rows.values()),
        "base_trade_count": sum(row["base_trade_count"] for row in fold_rows.values()),
        "fold_rows": fold_rows,
        "mean_incremental_excess_annual": round(sum(fold_delta_excess.values()) / len(FOLDS), 10),
    }


def _train_only_selection(points: list[dict[str, Any]]) -> dict[str, Any]:
    selection = select_incremental_risk_return(points)
    selection["base_variant"] = BASE_VARIANT
    selection["selection_protocol_sha256"] = canonical_sha256(selection_protocol())
    return selection


def _required_finite(value: Any, label: str) -> float:
    if value is None or isinstance(value, bool) or not isinstance(value, numbers.Real):
        raise RuntimeError(f"R670 {label} is missing or non-numeric")
    result = float(value)
    if not math.isfinite(result):
        raise RuntimeError(f"R670 {label} is non-finite")
    return result


def selection_gate(selection: dict[str, Any]) -> dict[str, Any]:
    return {
        "selection_protocol_sha256": canonical_sha256(selection_protocol()),
        "risk_return_pareto_frontier": selection["risk_return_pareto_frontier"],
        "selected_variant": selection["selected_variant"],
        "base_replay_checks_nonempty": True,
        "selection_uses_validation": False,
        "selection_uses_recent": False,
        "not_run_as_confirmation": selection["validation_confirmation"]["not_run_as_confirmation"],
    }


def selection_details(selection: dict[str, Any], all_runs: dict[str, dict[str, Any]]) -> dict[str, Any]:
    return {
        "policy": selection_protocol(), "policy_sha256": canonical_sha256(selection_protocol()),
        "fold_incremental_sharpe": {
            variant: _aggregate_fold_point(variant, all_runs)["fold_incremental_sharpe"]
            for variant in NEW_VARIANTS
        },
        "selected_variant": selection["selected_variant"],
        "validation_used_for_selection": False,
    }


def performance_analysis(
    all_runs: dict[str, dict[str, Any]], hs300: dict[str, float], industries: dict[str, str]
) -> dict[str, Any]:
    profiles = {
        variant: {
            window: {
                cost: base.risk_profile(
                    all_runs[f"{variant}|{window}|{cost}"], hs300=hs300,
                    industries=industries, start=start, end=end,
                )
                for cost in _OUTER_COSTS[window]
            }
            for window, (start, end) in OUTER_WINDOWS.items()
        }
        for variant in VARIANT_ORDER
    }
    fold_profiles = {
        variant: {
            fold["id"]: {
                "2x": base.risk_profile(
                    all_runs[f"{variant}|{fold['id']}|2x"], hs300=hs300,
                    industries=industries, start=fold["start"], end=fold["end"],
                )
            }
            for fold in FOLDS
        }
        for variant in VARIANT_ORDER
    }
    relative = {
        variant: {
            window: {
                cost: _r651()._relative_to_baseline(
                    profiles[variant][window][cost], profiles[BASE_VARIANT][window][cost]
                )
                for cost in _OUTER_COSTS[window]
            }
            for window in OUTER_WINDOWS
        }
        for variant in NEW_VARIANTS
    }
    ranking = []
    for order, variant in enumerate(VARIANT_ORDER):
        row = profiles[variant]["full"]["2x"]
        ranking.append({
            "variant": variant, "rank": None,
            "annualized_return": row["annualized_return"],
            "annualized_excess": row["annualized_excess"], "sharpe": row["sharpe"],
            "excess_sharpe": row["excess_sharpe"], "sortino": row["sortino"],
            "calmar": row["calmar"], "max_drawdown": row["max_drawdown"],
            "symbol_top1": row["concentration"]["symbol"]["top1_share"],
            "industry_top1": row["concentration"]["industry"]["top1_share"],
            "grid_order": order,
        })
    ranking.sort(key=lambda row: (
        -float(row["annualized_excess"] if row["annualized_excess"] is not None else -math.inf),
        -float(row["excess_sharpe"] if row["excess_sharpe"] is not None else -math.inf),
        -float(row["calmar"] if row["calmar"] is not None else -math.inf),
        row["grid_order"],
    ))
    for index, row in enumerate(ranking, start=1):
        row["rank"] = index
    cost_stress = {
        variant: {
            cost: {
                "annualized_return": row["annualized_return"],
                "annualized_excess": row["annualized_excess"],
                "excess_sharpe": row["excess_sharpe"], "sharpe": row["sharpe"],
                "max_drawdown": row["max_drawdown"], "total_return": row["total_return"],
                "cumulative_excess": row["cumulative_excess"],
                "delta_annualized_excess_vs_2x": round(
                    float(row["annualized_excess"])
                    - float(profiles[variant]["full"]["2x"]["annualized_excess"]), 10,
                ),
            }
            for cost, row in profiles[variant]["full"].items()
        }
        for variant in VARIANT_ORDER
    }
    return {
        "profiles": profiles, "fold_profiles": fold_profiles,
        "relative_to_base": relative, "full_2x_ranking": ranking,
        "cost_stress": cost_stress, "diagnostic_only": True, "veto": False,
    }


def dispositions(
    selection: dict[str, Any], validation: dict[str, Any], performance: dict[str, Any]
) -> list[dict[str, Any]]:
    selected = selection["selected_variant"]
    rows = []
    for spec in variant_specs():
        variant = spec["variant"]
        profile = performance["profiles"][variant]["full"]["2x"]
        relative = performance["relative_to_base"].get(variant, {}).get("full", {}).get("2x", {})
        relative_validation = performance["relative_to_base"].get(variant, {}).get("validation", {}).get("2x", {})
        if variant == BASE_VARIANT:
            status = "reference_control"
        elif selected is None:
            status = "diagnostic_frontier_ineligible"
        elif selected == variant:
            status = "retain_incremental"
        else:
            status = "retain_balanced"
        rows.append({
            "variant": variant, "kind": spec["kind"],
            "max_hold_days": spec["max_hold_days"], "max_positions": BASE_MAX_POSITIONS,
            "industry_cap": BASE_INDUSTRY_CAP, "status": status,
            "selected": selected == variant,
            "validation_confirmed": validation["validation_confirmed"] if selected == variant else None,
            "full_2x_annualized_return": profile["annualized_return"],
            "full_2x_annualized_excess": profile["annualized_excess"],
            "full_2x_excess_sharpe": profile["excess_sharpe"],
            "full_2x_incremental_annualized_excess": relative.get("annualized_excess"),
            "full_2x_incremental_excess_sharpe": relative.get("excess_sharpe"),
            "validation_2x_incremental_annualized_excess": relative_validation.get("annualized_excess"),
            "full_2x_max_drawdown": profile["max_drawdown"],
            "full_2x_symbol_top1": profile["concentration"]["symbol"]["top1_share"],
            "full_2x_industry_top1": profile["concentration"]["industry"]["top1_share"],
            "deleted": False, "hard_gate": False,
        })
    return rows


def standard_validation_declaration() -> dict[str, Any]:
    return {
        "schema_version": 1, "suite_version": "v1",
        "gbm": {
            "required": False, "status": "not_applicable",
            "reason": "R670 is a fixed historical diagnostic_simulation, not project_formal or synthetic_market_stress.",
        },
        "parameter_mc": {
            "required": False, "status": "fixed_frozen",
            "reason": "R670 has only two fixed holding-period alternatives; train-only selection and real-curve bootstrap are disclosed.",
        },
    }


def _scientific_design() -> dict[str, Any]:
    return {
        "research_id": RESEARCH_ID,
        "question": "固定当前 K7 评分与 p10/c3，仅将实际交易日 max_hold_days 改为 40/80，是否相对 60 日提供风险补偿后的增量？",
        "hypothesis": "R669 交易归因只支持一次有界期限诊断，不支持止损、持仓数或行业上限的多维调优。",
        "universe_policy": "fixed_current_constituents",
        "historical_pit_claim": False, "survivorship_bias": "acknowledged",
        "variants": list(variant_specs()), "score_field": SCORE_FIELD,
        "execution": {
            "top_rank": 20, "max_hold_days": [40, 60, 80], "stop_loss": -0.12,
            "position_sizing": "equal", "matching": "open_t+1", "leverage": "none",
            "max_exposure_pct": 1.0, "max_positions": 10, "max_industry_positions": 3,
        },
        "duration_semantics": "matrix max_hold_days trading sessions; not holding_days and not calendar days",
        "run_budget": run_plan()["counts"],
        "selection_protocol": selection_protocol(),
        "selection_protocol_sha256": canonical_sha256(selection_protocol()),
        "windows": {
            name: {"start": str(spec["start"]), "end": str(spec["end"])}
            for name, spec in ALL_WINDOWS.items()
        },
        "validation_policy": {
            "winner_source": "train_f1_f2_f3_2x_only",
            "no_winner": "not_run_as_confirmation_grid_disclosure_only",
            "validation": "confirmation_only_no_reselection", "recent": "disclosure_only",
            "selected_validation_floor": -0.02, "selected_minus_base_floor": -0.01,
        },
        "standard_validation": standard_validation_declaration(),
        "risk_profile": [
            "annualized_return", "annualized_excess", "cumulative_excess", "sharpe",
            "excess_sharpe", "sortino", "calmar", "max_drawdown", "tracking_error",
            "avg_win_loss_ratio", "profit_factor", "win_rate", "upside_capture",
            "downside_capture", "2x", "3x", "5x",
        ],
        "broad_vetoes_forbidden": ["monthly_profit", "single_window_mdd", "bootstrap", "concentration"],
        "prior_negative_knowledge": [
            "R397 holding_days/max_hold_days mismatch", "R539 exit-risk grid",
            "R544 old stable-7 holding-period/stop-loss grid is not current K7 evidence",
        ],
        "excluded_searches": ["stop_loss_grid", "position_count_grid", "industry_cap_grid", "score_weight_grid", "extended_holding_period_grid"],
        "data_policy": {
            "cutoff": str(CUTOFF), "local_only": True, "network": False,
            "schedule": False, "hs300_dynamic_filter": False, "fixed_symbols": 283,
        },
    }


def dry_diagnostic() -> dict[str, Any]:
    return {
        "research_id": RESEARCH_ID, "research_type": RESEARCH_TYPE,
        "status": "design_only_no_portfolio_returns", "design": _scientific_design(),
        "counts": run_plan()["counts"], "output_policy": output_policy(),
    }


def binding_summary(root: Path | None = None) -> dict[str, Any]:
    loaded = _load_prepared(root or ROOT)
    horizons = _horizon_prepared_bindings(loaded)
    return {
        "research_id": RESEARCH_ID, "research_type": RESEARCH_TYPE,
        "status": "binding_only_no_portfolio_returns", "counts": run_plan()["counts"],
        "prepared_matrix": loaded["prepared_matrix"], "score_binding": loaded["score_binding"],
        "score_fingerprint": loaded["score_fingerprint"],
        "horizon_prepared_binding": horizons, "output_policy": output_policy(),
    }


def known_limits() -> list[str]:
    return [
        "R670 is diagnostic_simulation on a fixed current 283-symbol pool; historical_pit_claim=false and survivorship/selection bias remain.",
        "R669 is attribution, not evidence that another holding period is superior; R539/R544 old grids cannot be extrapolated to current K7.",
        "Only 40/60/80 trading-day maximum holding periods are compared; no stop-loss, position, industry-cap, scoring or further horizon grid.",
        "The 60-day baseline is deterministic replay of twelve published R659A/R657A records, not new formal evidence.",
        "The 24 new runs use typed configs, run_with_evidence and require_formal_evidence; manifests remain authoritative.",
        "Selection uses train F1/F2/F3 2x only; validation confirms a train winner and recent is disclosure only.",
        "Monthly signs, single-window drawdown, bootstrap and concentration are diagnostics, not standalone vetoes.",
        "No forward OOS, active version, orders, paper target, production enablement, network collection or scheduled task.",
        "DeepSeek OfficeAce HTTP 401 means no DeepSeek independent review was available; primary-agent verification does not claim otherwise.",
    ]


def verify_current_runtime_code(expected: Mapping[str, Any]) -> dict[str, Any]:
    observed = runtime_version()
    files = dict(observed.get("code_files") or {})
    required = ("backtest/engine.py", "backtest/strategy.py", "backtest/matrix.py", "strategy/engine.py", "strategy/scoring.py")
    if set(files) != set(expected["files"]) or observed.get("code_sha256") != expected["code_sha256"] or files != expected["files"]:
        raise RuntimeError("R670 runtime code differs from the frozen binding")
    return {"code_sha256": observed["code_sha256"], "files": files, "required_files": list(required), "exact_match": True}


def _preregistration_payload(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    loaded = _load_prepared(root)
    source = loaded["source_binding"]
    design = _scientific_design()
    verify_current_runtime_code(source["runtime_code_binding"])
    horizon_bindings = _horizon_prepared_bindings(loaded)
    research = root / "data/factor_research/research"
    hashes = dict(source["input_hashes"])
    hashes.update({
        "r659a_result_sha256": verify_sidecar(research / "r659a_cash_quality_execution_budget_result.json"),
        "r659a_preregistration_sha256": verify_sidecar(research / "r659a_cash_quality_execution_budget_preregistration.json"),
        "r659a_markdown_sha256": verify_sidecar(research / "r659a_cash_quality_execution_budget_result.md"),
        "r669_result_sha256": verify_sidecar(research / "r669_k7_trade_lifecycle_attribution_result.json"),
        "r669_preregistration_sha256": verify_sidecar(research / "r669_k7_trade_lifecycle_attribution_preregistration.json"),
        "r669_markdown_sha256": verify_sidecar(research / "r669_k7_trade_lifecycle_attribution_result.md"),
        "r669_runner_sha256": sha256(root / "scripts/research_r669_k7_trade_lifecycle_attribution.py"),
        "r670_score_binding_sha256": loaded["score_fingerprint"],
        "r670_run_plan_sha256": canonical_sha256(run_plan()),
        "r670_variant_specs_sha256": canonical_sha256(list(variant_specs())),
        "r670_selection_protocol_sha256": canonical_sha256(selection_protocol()),
        "r670_tests_sha256": sha256(ROOT / "backend/tests/test_research_r670_k7_holding_period.py"),
        "r670_spec_sha256": sha256(ROOT / "docs/superpowers/specs/2026-12-11-r670-k7-holding-period.md"),
        "r670_plan_sha256": sha256(ROOT / "docs/superpowers/plans/2026-12-11-r670-k7-holding-period.md"),
        "r670_scientific_design_sha256": canonical_sha256(design),
        "r670_horizon_prepared_binding_sha256": canonical_sha256(horizon_bindings),
    })
    sections = preregistration_selection_sections()
    sample_windows = {
        window: {
            "start": str(spec["start"]), "end": str(spec["end"]),
            "load_start": loaded["prepared_matrix"][window]["start"],
            "load_end": loaded["prepared_matrix"][window]["end"],
            "sessions": loaded["prepared_matrix"][window]["dates"],
        }
        for window, spec in ALL_WINDOWS.items()
    }
    gates = {
        **source["source_payloads"]["r657a"].get("gates", {}), **sections["gates"],
        "formal_chain": {
            "new_runs": 24, "base_replays": 12,
            "entrypoint": "StrategyBacktestService.run_with_evidence",
            "guard": "require_formal_evidence", "manifest_sha256_required": True,
            "run_id_required": True, "typed_config_required": True,
            "actual_max_hold_days_required": True, "base_replay_checks_nonempty": True,
        },
        "selection_scope": "train_only", "validation_used_for_selection": False,
        "recent_used_for_selection": False, "known_limits": known_limits(),
    }
    return ResearchPreregistration.model_validate({
        "schema_version": 1, "research_id": RESEARCH_ID, "research_type": RESEARCH_TYPE,
        "question": design["question"], "hypothesis": design["hypothesis"],
        "study_scope": "research_only", "runner": RUNNER,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "data_source": "project_local_fixed_283_R659A_R657A_R669_cutoff_2026_11_05_no_network",
        "input_hashes": hashes,
        "parameters": {
            **design, **sections["parameters"], "portfolio_binding_required": True,
            "known_limits": known_limits(),
            "prepared_matrix_binding": {
                "windows": loaded["prepared_matrix"], "score_binding": loaded["score_binding"],
            },
            "horizon_prepared_binding": horizon_bindings,
            "runtime_code_binding": source["runtime_code_binding"],
            "snapshot_binding": copy.deepcopy(source["snapshot_binding"]),
            "current_runtime_verified": True, "universe": source["universe"],
            "input_hash_comparison": {"source": "R659A_source_binding_recomputed", "exact_match": True},
            "source_hashes": {
                "r659a_result_sha256": hashes["r659a_result_sha256"],
                "r669_result_sha256": hashes["r669_result_sha256"],
                "r657a_result_sha256": source["source_result_hashes"][0],
                "r652a_result_sha256": source["source_result_hashes"][1],
            },
            "output_policy": output_policy(),
        },
        "sample": {
            "coverage": source["universe"]["coverage_window"], "windows": sample_windows,
            "pit_end": str(CUTOFF), "universe_policy": "fixed_current_constituents",
            "historical_pit_claim": False, "survivorship_bias": "acknowledged",
            "symbols": 283, "hs300": False,
        },
        "execution": {
            "matching": "open_t+1", "cost_multiplier": 2, "cost_stress_multiplier": 3,
            "cost_warning_multiplier": 5, "leverage": "none", "max_exposure_pct": 1.0,
        },
        "gates": gates,
        "falsification_checks": [
            "exactly 40/60/80 trading-day alternatives and 24 new formal runs plus 12 base replays",
            "same K7 score and fixed 283 prepared matrices with hs300=False for every variant",
            "actual overrides.max_hold_days is bound in typed config, signature and every manifest",
            "all new evidence saved/lookahead/execution-timing passed and manifest hashes verified",
            "selection protocol identical in parameters/gates/result and train-only",
            "no winner means validation not_run_as_confirmation despite diagnostic disclosure",
            "no network, schedule, orders, paper targets or active version",
        ],
        "output_policy": output_policy(),
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }).model_dump(mode="json")


def freeze_preregistration() -> Path:
    payload = _preregistration_payload()
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    base._write_immutable(PREREG_PATH, raw)
    return PREREG_PATH


def _verify_binding(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    if root != ROOT:
        raise ValueError("R670 frozen study must run against the repository root")
    digest = verify_sidecar(PREREG_PATH)
    frozen = ResearchPreregistration.model_validate_json(PREREG_PATH.read_bytes())
    if frozen.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R670 runner changed after preregistration")
    expected = ResearchPreregistration.model_validate(_preregistration_payload(root))
    for field in ("input_hashes", "parameters", "sample", "execution", "gates", "falsification_checks"):
        if frozen.model_dump(mode="json")[field] != expected.model_dump(mode="json")[field]:
            raise RuntimeError(f"R670 frozen {field} changed")
    return {"preregistration": frozen, "preregistration_sha256": digest}


def preflight(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    binding = _verify_binding(root)
    loaded = _load_prepared(root)
    typed = {}
    for spec in variant_specs():
        prepared = loaded["prepared_by_window"]["validation"]
        config = _build_config(
            loaded, prepared, service=loaded["service"], start=OUTER_WINDOWS["validation"][0],
            end=OUTER_WINDOWS["validation"][1], cost="2x", max_hold_days=spec["max_hold_days"],
        )
        prepared = _prepare_for_config(loaded, prepared, config)
        typed[spec["variant"]] = _typed_config_checks(
            config, prepared=prepared, service=loaded["service"], score_field=SCORE_FIELD,
            start=OUTER_WINDOWS["validation"][0], end=OUTER_WINDOWS["validation"][1],
            cost="2x", max_positions=BASE_MAX_POSITIONS, industry_cap=BASE_INDUSTRY_CAP,
            max_hold_days=spec["max_hold_days"], label=f"R670 preflight:{spec['variant']}",
        )
    checks = {
        "counts_24_12": run_plan()["counts"]["new"] == 24 and run_plan()["counts"]["reuse"] == 12,
        "fixed_283_hs300_false": all(row["symbols"] == 283 for row in loaded["prepared_matrix"].values()),
        "score_field_single": all(spec["score_field"] == SCORE_FIELD for spec in variant_specs()),
        "actual_hold_typed_configs": all(all(row.values()) for row in typed.values()),
        "sample_and_replay_owned": sample_only.__module__ == __name__ and replay_reused_curves.__module__ == __name__,
        "selection_protocol_canonical": preregistration_selection_sections()["parameters"] == preregistration_selection_sections()["gates"],
        "runtime_code_exact": verify_current_runtime_code(loaded["source_binding"]["runtime_code_binding"])["exact_match"],
        "no_active": output_policy()["active_version"] is None,
    }
    if not all(checks.values()):
        raise RuntimeError(f"R670 preflight failed: {[key for key, value in checks.items() if not value]}")
    return {
        "research_id": RESEARCH_ID, "status": "pass",
        "preregistration_sha256": binding["preregistration_sha256"],
        "checks": checks, "counts": run_plan()["counts"],
        "score_fingerprint": loaded["score_fingerprint"], "typed_config_checks": typed,
    }


def standard_validation_analysis(
    all_runs: dict[str, dict[str, Any]], selection: dict[str, Any],
    validation: dict[str, Any], *, artifact_directory: Path | None = None,
) -> Any:
    selected = selection.get("selected_variant")
    if selected is None:
        bootstrap = {
            "status": "not_run_as_confirmation", "selected_variant": None,
            "reason": "no_train_eligible_frontier_point",
        }
    else:
        bootstrap = {
            "status": "complete", "method": "moving_block_bootstrap", "block_size": 20,
            "bootstrap_paths": 2000, "not_gated": True, "selected_variant": selected,
            "windows": {
                f"{window}_2x": bootstrap_equity_curve(
                    all_runs[f"{selected}|{window}|2x"]["curve"],
                    block_size=20, bootstrap_paths=2000, seed=67000 + index,
                )
                for index, window in enumerate(OUTER_WINDOWS, start=1)
            },
        }
    points = []
    for variant in VARIANT_ORDER:
        fold_runs = [all_runs[f"{variant}|{fold['id']}|2x"] for fold in FOLDS]
        annual, annual_unknown = base._aggregate_fold_metric(fold_runs, ("stats", "annual_return"), lambda values: sum(values) / len(values))
        mdd, mdd_unknown = base._aggregate_fold_metric(fold_runs, ("stats", "max_drawdown"), min)
        excess, excess_unknown = base._aggregate_fold_metric(fold_runs, ("metrics", "excess_hs300_annual"), lambda values: sum(values) / len(values))
        excess_sharpe, sharpe_unknown = base._aggregate_fold_metric(fold_runs, ("metrics", "excess_sharpe"), min)
        points.append({
            "parameter": variant,
            "params": {"variant": variant, "max_hold_days": HOLD_DAYS[variant], "max_positions": 10, "industry_cap": 3},
            "train": {
                "stats": {"annual_return": annual, "max_drawdown": mdd},
                "metrics": {"excess_hs300_annual": excess, "excess_sharpe": excess_sharpe},
                "unknown_reasons": {**annual_unknown, **mdd_unknown, **excess_unknown, **sharpe_unknown},
                "trade_count": sum(int(run["trade_count"]) for run in fold_runs),
            },
            "validation": base._cost_view(all_runs[f"{variant}|validation|2x"], cost="2x"),
            "validation_3x": base._cost_view(all_runs[f"{variant}|validation|3x"], cost="3x"),
            "recent": base._cost_view(all_runs[f"{variant}|recent|2x"], cost="2x"),
            "recent_3x": base._cost_view(all_runs[f"{variant}|recent|3x"], cost="3x"),
        })
    parameter_mc = {
        "status": "fixed_frozen",
        "reason": "R670 frozen two-alternative horizon grid; real-curve moving-block bootstrap only for a train-selected candidate.",
        "selection_policy": selection_protocol()["version"],
        "selection_protocol": selection_protocol(),
        "selection_protocol_sha256": canonical_sha256(selection_protocol()),
        "recent_used_for_selection": False, "grid_size": len(VARIANT_ORDER),
        "grid": points, "selected": selection.get("selected_point"),
        "chart_status": "no_selected_candidate" if selected is None else "selected_candidate",
        "constraints": {
            "selection_metric": "all_point_eligibility_then_risk_return_pareto_then_return_first",
            "validation_confirmed": bool(validation.get("validation_confirmed")),
            "validation_confirmation_status": str(validation.get("status")),
            "not_run_as_confirmation": bool(validation.get("not_run_as_confirmation")),
            "validation_slot": "outer validation confirmation; no reselection",
            "recent_used_for_selection": False, "primary_rule_not_replaced": True,
        },
        "bootstrap": bootstrap, "artifacts": [],
    }
    if artifact_directory is None:
        with tempfile.TemporaryDirectory(prefix="r670_parameter_plots_") as raw_dir:
            manifest, attachments = _build_parameter_validation_artifacts(parameter_mc, Path(raw_dir))
    else:
        manifest, attachments = _build_parameter_validation_artifacts(parameter_mc, Path(artifact_directory))
    parameter_mc["artifacts"] = manifest
    receipt = build_standard_validation_receipt(
        standard_validation_declaration()["gbm"], parameter_mc, artifacts=manifest
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"R670 standard validation failed: {checked['errors']}")
    return receipt, parameter_mc, attachments


def _build_parameter_validation_artifacts(
    parameter_mc: dict[str, Any], output_directory: Path
) -> tuple[list[dict[str, str]], list[tuple[str, bytes]]]:
    points = parameter_mc.get("grid") or []
    if len(points) != 3:
        raise RuntimeError("R670 parameter artifacts require three frozen points")
    output = Path(output_directory)
    built = build_standard_parameter_artifacts(
        {"points": points, "bootstrap": parameter_mc.get("bootstrap") or {}},
        output, prefix="r670_k7_holding_period",
    )
    paths = [output / str(item["path"]) for item in built]
    if len(paths) != 3 or any(not path.is_file() or path.stat().st_size == 0 for path in paths):
        raise RuntimeError("R670 requires exactly three non-empty parameter PNGs")
    if parameter_mc.get("selected") is None:
        base._annotate_no_selected_candidate(paths)
    manifest = [
        {"kind": str(item["kind"]), "path": path.name, "sha256": sha256(path)}
        for item, path in zip(built, paths, strict=True)
    ]
    attachments = [(str(item["path"]), path.read_bytes()) for item, path in zip(manifest, paths, strict=True)]
    if any(not content.startswith(b"\x89PNG\r\n\x1a\n") for _, content in attachments):
        raise RuntimeError("R670 parameter artifact is not a PNG")
    return manifest, attachments


def _publish_with_retry(
    *, data_dir: Path, preregistration_path: Path, result: ResearchResultEnvelope,
    markdown: str, attachments: list[tuple[str, bytes]],
) -> Any:
    if not attachments:
        raise RuntimeError("R670 publication requires parameter artifacts")
    for attempt in range(10):
        try:
            return publish_research_artifacts(
                data_dir, preregistration_path=preregistration_path, result=result,
                markdown=markdown, operation="r670_k7_holding_period_published",
                attachments=attachments,
            )
        except FileLockUnavailableError:
            if attempt == 9:
                raise
            delay = min(30, 5 * (attempt + 1))
            print(f"R670: ledger lock busy; retry {attempt + 2}/10 in {delay}s", file=sys.stderr, flush=True)
            time.sleep(delay)
    raise RuntimeError("unreachable")


def _attempt_payload(
    exc: BaseException, *, preregistration_sha256: str, runner_sha256: str,
    run_plan_sha256: str, observed_manifests: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "research_id": RESEARCH_ID, "status": "attempt_1_failed_before_result_publication",
        "error_type": type(exc).__name__, "error": str(exc),
        "attempted_preregistration": RESEARCH_PREREGISTRATION,
        "attempted_preregistration_sha256": preregistration_sha256,
        "attempted_runner_sha256": runner_sha256, "run_plan_sha256": run_plan_sha256,
        "observed_manifests": list(observed_manifests),
        "impact": {
            "result_published": False, "statistics_computed": False,
            "conditional_statistics_computed": False,
            "new_formal_runs": sum(row.get("kind") == "new_formal" for row in observed_manifests),
        },
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }


def _write_attempt(
    path: Path, exc: BaseException, *, preregistration_sha256: str,
    runner_sha256: str, run_plan_sha256: str,
    observed_manifests: list[dict[str, Any]], statistics_computed: bool = False,
) -> None:
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        raise FileExistsError(f"R670 attempt record already exists: {path}")
    payload = _attempt_payload(
        exc, preregistration_sha256=preregistration_sha256,
        runner_sha256=runner_sha256, run_plan_sha256=run_plan_sha256,
        observed_manifests=observed_manifests,
    )
    payload["impact"]["statistics_computed"] = bool(statistics_computed)
    payload["impact"]["conditional_statistics_computed"] = bool(statistics_computed)
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    base._write_immutable(path, raw)


def _result_source_hashes(root: Path) -> list[str]:
    source = _load_prepared(root)["source_binding"]
    research = root / "data/factor_research/research"
    return list(dict.fromkeys([
        verify_sidecar(research / "r659a_cash_quality_execution_budget_result.json"),
        verify_sidecar(research / "r659a_cash_quality_execution_budget_preregistration.json"),
        verify_sidecar(research / "r669_k7_trade_lifecycle_attribution_result.json"),
        verify_sidecar(research / "r669_k7_trade_lifecycle_attribution_preregistration.json"),
        *source["source_result_hashes"],
    ]))


def _render_markdown(payload: dict[str, Any]) -> str:
    metrics = payload["metrics"]
    selection = metrics["selection"]
    lines = [
        "# R670 K7 单轴持有期诊断", "",
        "- 结论：`diagnostic_only`；不确认生产 alpha，不启用 active。",
        f"- train winner：`{selection['selected_variant']}`；validation：`{metrics['validation_confirmation']['status']}`。",
        "- 24 条新正式历史回测，12 条 60 日基线 replay；只比较实际 max_hold_days=40/60/80。",
        "- 月度、单窗回撤、bootstrap、集中度只披露，不作一票否决。", "",
        "| variant | hold | full 2x 年化收益 | full 2x 年化超额 | Sharpe | excess Sharpe | MDD | 盈亏比 | profit factor |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for variant in VARIANT_ORDER:
        row = metrics["risk_return"]["profiles"][variant]["full"]["2x"]
        lines.append(
            f"| {variant} | {HOLD_DAYS[variant]} | {row['annualized_return']:.4f} | "
            f"{row['annualized_excess']:.4f} | {row['sharpe']:.4f} | {row['excess_sharpe']:.4f} | "
            f"{row['max_drawdown']:.4f} | {row['avg_win_loss_ratio']} | {row['profit_factor']} |"
        )
    lines.extend(["", "## 限制", *[f"- {item}" for item in payload["known_limits"]]])
    return "\n".join(lines) + "\n"


def _expected_run_keys() -> set[str]:
    return {
        f"{row['variant']}|{row['window']}|{row['cost']}"
        for row in run_plan()["runs"]
    }


def _assert_publish_gate(
    preflight_result: dict[str, Any], sample_result: dict[str, Any],
    candidate_samples: list[dict[str, Any]], replayed: dict[str, dict[str, Any]],
    formal_new: dict[str, dict[str, Any]], all_runs: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    checks = {
        "preflight_pass": preflight_result.get("status") == "pass",
        "sample_non_evidence": sample_result.get("formal_evidence_saved") is False and sample_result.get("manifest_created") is False,
        "candidate_samples_pass": len(candidate_samples) == 2 and all(
            row.get("status") == "pass" and row.get("formal_evidence_saved") is False
            and row.get("prepared_signature_match") is True for row in candidate_samples
        ),
        "base_replays_exact": all_base_replays_exact(replayed),
        "counts_24_12_36": len(formal_new) == 24 and len(replayed) == 12 and len(all_runs) == 36,
        "exact_grid": set(all_runs) == _expected_run_keys(),
        "formal_saved": all(row["formal_evidence"]["persistence"] == "saved" for row in formal_new.values()),
        "formal_lookahead": all(row["formal_evidence"]["lookahead"] == "passed" for row in formal_new.values()),
        "formal_execution": all(row["formal_evidence"]["execution_timing"] == "passed" for row in formal_new.values()),
        "manifest_sha256": all(len(str(row.get("manifest_sha256") or "")) == 64 for row in all_runs.values()),
        "formal_execution_checks": all(row.get("execution_checks") and all(row["execution_checks"].values()) for row in formal_new.values()),
        "actual_hold_days": all(row.get("max_hold_days") == HOLD_DAYS[row["variant"]] for row in all_runs.values()),
    }
    if not all(checks.values()):
        raise RuntimeError(f"R670 publish gate failed: {[key for key, value in checks.items() if not value]}")
    return checks


def run_study(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    binding = _verify_binding(root)
    if RESULT_PATH.exists() or MARKDOWN_PATH.exists():
        raise FileExistsError("R670 result already exists; refusing overwrite")
    attempt_path = RESULT_PATH.with_name("r670_k7_holding_period_attempt_1.json")
    if attempt_path.exists():
        raise RuntimeError("R670 failed attempt exists; recovery requires a new research id")
    observed_manifests: list[dict[str, Any]] = []
    statistics_computed = False
    try:
        preflight_result = preflight(root)
        sample_result = sample_only(root)
        candidate_samples = [sample_candidate_only(root, variant=variant) for variant in NEW_VARIANTS]
        loaded = _load_prepared(root)
        replayed = replay_reused_curves(loaded)
        formal_new = run_new_formal_runs(loaded, observed_manifests=observed_manifests)
        all_runs = {**replayed, **formal_new}
        publish_checks = _assert_publish_gate(
            preflight_result, sample_result, candidate_samples, replayed, formal_new, all_runs
        )
        statistics_computed = True
        points = [_aggregate_fold_point(variant, all_runs) for variant in NEW_VARIANTS]
        selection = _train_only_selection(points)
        validation = base.validation_confirmation(selection, all_runs)
        selection["validation_confirmation"] = validation
        hs300 = _r644()._r554()._load_hs300_returns(loaded["service"])
        performance = performance_analysis(all_runs, hs300, loaded["runtime_fixed"]["industries"])
        standard_validation, parameter_mc, attachments = standard_validation_analysis(
            all_runs, selection, validation
        )
        rows = dispositions(selection, validation, performance)
        gate = {
            **selection_gate(selection),
            "validation_confirmation_status": validation["status"],
            "validation_confirmed": validation["validation_confirmed"],
            "not_run_as_confirmation": validation["not_run_as_confirmation"],
            "all_variants_preserved": True,
        }
        if selection["selected_variant"] is None and validation["status"] != "not_run":
            raise RuntimeError("R670 no-winner validation cannot be called confirmation")
        gate_results = {
            "new_formal_run_count": 24, "reused_base_run_count": 12,
            "published_evidence_records": 36, "all_replays_exact": all_base_replays_exact(replayed),
            "publish_checks": publish_checks, **gate, "active_version": None,
            "standard_validation_artifact_count": len(parameter_mc["artifacts"]),
        }
        metrics = {
            "design": _scientific_design(), "selection": selection,
            "selection_details": selection_details(selection, all_runs),
            "validation_confirmation": validation, "risk_return": performance,
            "dispositions": rows, "standard_validation": standard_validation,
            "parameter_mc": parameter_mc, "run_budget": run_plan()["counts"],
            "runs": [base._public_run(all_runs[key]) for key in sorted(all_runs)],
        }
        result = ResearchResultEnvelope.model_validate({
            "schema_version": 1, "research_id": RESEARCH_ID, "research_type": RESEARCH_TYPE,
            "runner": RUNNER, "runner_sha256": sha256(Path(__file__).resolve()),
            "preregistration_sha256": binding["preregistration_sha256"],
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "conclusion": "diagnostic_only", "gate_results": gate_results, "metrics": metrics,
            "source_result_hashes": _result_source_hashes(root), "formal_evidence": None,
            "known_limits": known_limits(),
            "negative_knowledge": [
                "R397 holding_days/max_hold_days mismatch, R539 exit grid and R544 old stable-7 grid remain historical negative knowledge.",
                "A no-winner result is retained without activation or post-hoc stop-loss/position/horizon rescue searches.",
            ],
            "output_policy": output_policy(),
        })
        markdown = _render_markdown({"metrics": metrics, "known_limits": known_limits()})
        published = _publish_with_retry(
            data_dir=root / "data", preregistration_path=PREREG_PATH,
            result=result, markdown=markdown, attachments=attachments,
        )
        return {
            **result.model_dump(mode="json"),
            "published": {
                "result_path": str(published.result_path.relative_to(root)),
                "result_sha256": published.result_sha256,
                "markdown_path": str(published.markdown_path.relative_to(root)),
                "markdown_sha256": published.markdown_sha256,
                "ledger_record_id": published.ledger_record_id,
            },
        }
    except BaseException as exc:
        if not RESULT_PATH.exists() and not attempt_path.exists():
            _write_attempt(
                attempt_path, exc, preregistration_sha256=binding["preregistration_sha256"],
                runner_sha256=sha256(Path(__file__).resolve()),
                run_plan_sha256=canonical_sha256(run_plan()),
                observed_manifests=observed_manifests, statistics_computed=statistics_computed,
            )
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--design-check", action="store_true")
    parser.add_argument("--binding-summary", action="store_true")
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args(argv)
    if args.design_check:
        print(json.dumps(dry_diagnostic(), ensure_ascii=False, indent=2))
    elif args.binding_summary:
        print(json.dumps(binding_summary(), ensure_ascii=False, indent=2, default=str))
    elif args.freeze_preregistration:
        print(freeze_preregistration())
    elif args.preflight:
        print(json.dumps(preflight(), ensure_ascii=False, indent=2))
    elif args.run:
        print(json.dumps(run_study(), ensure_ascii=False, indent=2))
    else:
        parser.error("only --design-check is allowed before independent review and freezing")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
