#!/usr/bin/env python3
"""R665: one frozen historical credit-state statistical screen.

The only return path is a deterministic read-only replay of the published
R659A p10/c3 full 2x K7 run. No new formal run, portfolio overlay, order,
paper target, active version, data acquisition, or scheduled task is created.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import sys
import time
from datetime import date, datetime
from functools import cache
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.backtest.strategy import BacktestResultPolicy  # noqa: E402
from app.factor_research.extended_parameter_data import (  # noqa: E402
    CUTOFF_EXT_DATASET_2026_11_05,
    load_existing_market_factors,
)
from app.factor_research.locking import FileLockUnavailableError  # noqa: E402
from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)

RESEARCH_ID = "R665"
RESEARCH_TYPE = "statistical_screen"
RUNNER = "scripts/research_r665_credit_state_screen.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r665_credit_state_screen_preregistration.json"
)
STATS_RUNNER = "scripts/research_r665_credit_state_stats.py"
PREREG_PATH = ROOT / RESEARCH_PREREGISTRATION
RESULT_PATH = (
    ROOT / "data/factor_research/research/r665_credit_state_screen_result.json"
)
MARKDOWN_PATH = RESULT_PATH.with_suffix(".md")
MANIFEST_PATH = ROOT / "data/backtest_runs/24ac4ccc15.json"
CATALOG_PATH = ROOT / "data/factor_research/catalog/library_manifest_2026-12-03_v2.json"
R659A_RESULT_PATH = (
    ROOT
    / "data/factor_research/research/r659a_cash_quality_execution_budget_result.json"
)

CUTOFF = date(2026, 11, 5)
START = date(2022, 5, 5)
TRAIN_END = date(2024, 12, 31)
VALIDATION_START = date(2025, 1, 1)
VALIDATION_END = date(2025, 10, 13)
RECENT_START = date(2025, 10, 14)
WINDOWS = {
    "full": (START, CUTOFF),
    "train": (START, TRAIN_END),
    "validation": (VALIDATION_START, VALIDATION_END),
    "recent": (RECENT_START, CUTOFF),
}
HORIZONS = (20, 60)
ROLLING_WINDOW = 252
PERMUTATION_COUNT = 1000
PERMUTATION_SEED = 20261211
MIN_GROUP_SAMPLES = 30
MIN_REGRESSION_SAMPLES = 60
EXPECTED_RUN_ID = "24ac4ccc15"
EXPECTED_MANIFEST_SHA256 = (
    "8bff69629e1e5f133cf1bf20a8eb1d8f5f437a41f3bc9525f410cbfde3ab3379"
)
EXPECTED_CURVE_SHA256 = (
    "670145bd5c24a2441f87092fd8ba38dd4277b2c0c3a2a6cfa854e33f6589ab48"
)
DATASET_ID = CUTOFF_EXT_DATASET_2026_11_05
CREDIT_FACTOR = "ext_alt_hs300_credit_spread_5y_low"
CONTROL_FIELDS = {
    "erp": "equity_risk_premium",
    "turnover_hhi_z": "turnover_hhi_z",
    "hs300_turnover_z": "hs300_turnover_z",
}
MARKET_FIELDS = {"credit": "credit_spread_5y_low", **CONTROL_FIELDS}


@cache
def _load_module(name: str) -> Any:
    import importlib.util

    path = ROOT / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load R665 dependency: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@cache
def _r659a() -> Any:
    return _load_module("research_r659a_cash_quality_execution_budget")


@cache
def _stats() -> Any:
    return _load_module("research_r665_credit_state_stats")


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def canonical_sha256(value: Any) -> str:
    raw = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def verify_sidecar(path: Path) -> str:
    path = Path(path)
    parts = path.with_name(path.name + ".sha256").read_text(encoding="ascii").split()
    if len(parts) != 2 or parts[1] != path.name or parts[0] != sha256(path):
        raise ValueError(f"invalid research sidecar: {path}")
    return parts[0]


def output_policy() -> dict[str, Any]:
    return {
        "active_version": None,
        "orders_generated": False,
        "paper_target_generated": False,
        "production_enabled": False,
    }


def known_limits() -> list[str]:
    return [
        "R665 是 statistical_screen；只解释既有 K7 日超额的条件统计，不是新选股 alpha、组合回测或生产证据。",
        "固定当前 283 只 HS300 成分池存在幸存者偏差；historical_pit_claim=false。",
        "信用利差以日期向后填充，manifest 仅 pit_status=declared，无发布 vintage；T-1 对齐不等于历史可得性或无前视复原。",
        "日度超额为策略与 HS300 简单日收益之差；20/60 日标签为算术和，年化差为日均差乘 252，均不是复利组合收益。",
        "OLS-HAC 与连续块置换为描述性诊断，不证明因果或前向 OOS；缺失控制变量的行按完整样本剔除，不填零。",
        "validation/recent/full 仅披露，不回选状态方向、阈值、控制变量、horizon 或组合参数。",
        "GBM 与参数 Monte Carlo 不适用：本轮没有新组合路径或参数搜索，receipt 标记 not_applicable。",
        "仅使用截至 2026-11-05 的本地历史数据；不联网、不采集、不同步、不新增定时任务。",
    ]


def scientific_design() -> dict[str, Any]:
    return {
        "hypothesis": "信用利差状态可能含有未被既有股票横截面轴占用的市场状态信息；若不成立，直接保留负知识。",
        "method": "single_credit_state_conditional_forward_excess_statistics",
        "candidate": CREDIT_FACTOR,
        "definition": "-(AAA 5Y - treasury 5Y); high means tighter spread than trailing median",
        "state": {
            "lag": 1,
            "rolling_window": ROLLING_WINDOW,
            "min_samples": ROLLING_WINDOW,
            "threshold": "trailing_median_through_t_minus_1",
            "ties": "unknown",
        },
        "labels": {
            "horizons": list(HORIZONS),
            "definition": "sum(daily_excess[t+1:t+h+1]); excludes t; all h finite required",
            "window_rule": "t and label_end both within window",
        },
        "controls": {
            "fields": dict(CONTROL_FIELDS),
            "lag": 1,
            "missing": "complete_case_no_zero_fill",
            "regression": "OLS_on_full_ordered_state_series_with_Bartlett_HAC_lag_h_minus_1",
        },
        "uncertainty": {
            "newey_west": "ordered_state_indicator_regression_including_transition_covariance",
            "block_permutation": {
                "block_size": "equals_horizon",
                "count": PERMUTATION_COUNT,
                "seed": PERMUTATION_SEED,
                "tail": "two_sided",
                "row_grid": "unchanged_including_missing_labels",
            },
        },
        "selection": {
            "scope": "train_only",
            "positive_condition_difference_required": True,
            "positive_controlled_high_coefficient_required": True,
            "computable_uncertainty_required": True,
            "p_value_gate": None,
            "validation_recent_used_for_selection": False,
            "full_used_for_selection": False,
            "p_values": "descriptive_not_causal_or_portfolio_gate",
        },
        "followup": {
            "supported": "watch_candidate_only; separate preregistration required for at most one fixed state_gate_0p5 diagnostic",
            "unsupported": "retain_negative_knowledge; no overlay run",
            "broad_vetoes_forbidden": [
                "monthly_profit",
                "single_window_mdd",
                "bootstrap",
                "concentration",
            ],
        },
        "source_execution_note": "execution.max_exposure_pct=1.0 is the frozen source K7 bound; R665 creates no portfolio path or exposure.",
        "standard_validation": {
            "suite_version": "v1",
            "gbm": {
                "required": False,
                "status": "not_applicable",
                "reason": "R665 reuses one frozen curve and creates no portfolio path.",
            },
            "parameter_mc": {
                "required": False,
                "status": "not_applicable",
                "reason": "The state, horizons and statistical methods are fixed; no parameter search.",
            },
        },
    }


def _manifest_record() -> dict[str, Any]:
    verify_sidecar(R659A_RESULT_PATH)
    result = json.loads(R659A_RESULT_PATH.read_text(encoding="utf-8"))
    matches = [
        row
        for row in result["metrics"]["run_manifests"]
        if row.get("variant") == "p10_c3"
        and row.get("window") == "full"
        and row.get("cost") == "2x"
    ]
    if len(matches) != 1:
        raise RuntimeError("R665 requires exactly one R659A p10/c3 full 2x source")
    record = dict(matches[0])
    if (
        record.get("run_id") != EXPECTED_RUN_ID
        or record.get("manifest_path") != "backtest_runs/24ac4ccc15.json"
        or record.get("manifest_sha256") != EXPECTED_MANIFEST_SHA256
    ):
        raise RuntimeError("R665 source manifest identity changed")
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    if sha256(MANIFEST_PATH) != EXPECTED_MANIFEST_SHA256:
        raise RuntimeError("R665 original manifest SHA-256 mismatch")
    checks = {
        "run_id": manifest.get("run_id") == EXPECTED_RUN_ID,
        "persistence": (manifest.get("persistence") or {}).get("status") == "saved",
        "lookahead": (manifest.get("lookahead") or {}).get("status") == "passed",
        "execution_timing": (manifest.get("execution_timing") or {}).get("status")
        == "passed",
        "config_end": (manifest.get("config") or {}).get("end") == CUTOFF.isoformat(),
        "no_leverage": (manifest.get("config") or {}).get("max_exposure_pct") == 1.0,
    }
    if not all(checks.values()):
        raise RuntimeError(f"R665 original manifest evidence failed: {checks}")
    record["manifest_evidence_checks"] = checks
    record["config_sha256"] = manifest["config_sha256"]
    record["reproducibility_sha256"] = manifest["reproducibility_sha256"]
    return record


def _catalog_binding() -> dict[str, Any]:
    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    wanted = {
        CREDIT_FACTOR,
        *(f"ext_alt_hs300_{field}" for field in CONTROL_FIELDS.values()),
    }
    rows = {
        row["factor_id"]: {
            key: row.get(key)
            for key in (
                "factor_id",
                "definition_fingerprint",
                "direction",
                "pit_status",
                "future_data_status",
            )
        }
        for row in catalog["records"]
        if row.get("factor_id") in wanted
    }
    if set(rows) != wanted:
        raise RuntimeError(
            f"R665 catalog binding incomplete: {sorted(wanted - set(rows))}"
        )
    if rows[CREDIT_FACTOR]["pit_status"] != "declared":
        raise RuntimeError("R665 credit PIT limitation declaration changed")
    return rows


def _data_binding() -> dict[str, Any]:
    root = ROOT / "data/ext_data" / DATASET_ID
    tree = _r659a()._r644()._r630().tree_hash(root / "timeseries", None, CUTOFF)
    config_path = root / "config.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    configured = {row["name"] for row in config.get("fields", [])}
    if config.get("id") != DATASET_ID or not set(MARKET_FIELDS.values()).issubset(
        configured
    ):
        raise RuntimeError("R665 v8 config does not expose the frozen fields")
    if tree["end"] != CUTOFF.isoformat():
        raise RuntimeError("R665 extension tree is not cutoff-bound")
    return {
        "dataset_id": DATASET_ID,
        "loader": "load_existing_market_factors_with_explicit_dataset_id",
        "tree": tree,
        "config_sha256": sha256(config_path),
        "catalog_sha256": sha256(CATALOG_PATH),
        "catalog_fields": _catalog_binding(),
    }


def _preregistration_payload() -> dict[str, Any]:
    record = _manifest_record()
    data = _data_binding()
    design = scientific_design()
    source_result_sha256 = verify_sidecar(R659A_RESULT_PATH)
    input_hashes = {
        "source_r659a_result": source_result_sha256,
        "source_manifest": EXPECTED_MANIFEST_SHA256,
        "source_curve": EXPECTED_CURVE_SHA256,
        "v8_config": data["config_sha256"],
        "v8_timeseries_through_cutoff": data["tree"]["sha256"],
        "factor_catalog": data["catalog_sha256"],
        "statistics_helper": sha256(ROOT / STATS_RUNNER),
        "statistics_tests": sha256(
            ROOT / "backend/tests/test_research_r665_credit_state_stats.py"
        ),
        "research_spec": sha256(
            ROOT
            / "docs/superpowers/specs/2026-12-11-r665-credit-state-statistical-screen.md"
        ),
        "research_plan": sha256(
            ROOT
            / "docs/superpowers/plans/2026-12-11-r665-credit-state-statistical-screen.md"
        ),
    }
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": "在固定 K7/R659A 曲线上，T-1 信用利差收紧状态是否对应更高的未来 20/60 日超额，并能在冻结 ERP/换手控制后保留正的 train 描述性增量？",
        "hypothesis": design["hypothesis"],
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "data_source": "project_frozen_r659a_replay_plus_explicit_local_v8_extension",
        "input_hashes": input_hashes,
        "parameters": {
            **design,
            "bound_research_helpers": {STATS_RUNNER: input_hashes["statistics_helper"]},
            "source": {
                "research_id": "R659A",
                "variant": "p10_c3",
                "window": "full",
                "cost": "2x",
                "manifest": record,
                "replay": "service.run_with_prepared_nonevidence",
                "expected_curve_sha256": EXPECTED_CURVE_SHA256,
            },
            "extension_data": data,
            "known_limits": known_limits(),
            "historical_pit_claim": False,
            "new_formal_runs": 0,
            "output_policy": output_policy(),
        },
        "sample": {
            "windows": {
                name: [str(start), str(end)] for name, (start, end) in WINDOWS.items()
            },
            "cutoff": CUTOFF.isoformat(),
            "daily_excess": "strategy_daily_return_minus_hs300_daily_return",
            "survivorship_bias": "fixed_current_constituents_acknowledged",
        },
        "execution": {
            "matching": "none",
            "cost_multiplier": 2,
            "cost_stress_multiplier": None,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "gates": {
            "known_limits": known_limits(),
            "method": design["method"],
            "state": design["state"],
            "labels": design["labels"],
            "controls": design["controls"],
            "uncertainty": design["uncertainty"],
            "selection": design["selection"],
            "source_manifest_and_replay_required": True,
            "multiple_testing": "one candidate with two predeclared horizons; no BH family claim or threshold fishing",
            "diagnostic_only": True,
        },
        "falsification_checks": [
            "source manifest SHA, saved/lookahead/execution timing and cutoff match",
            "readonly replay curve SHA, stats and trade count match published R659A evidence",
            "state uses only t-1 value and trailing 252 observations",
            "labels exclude t and cannot extend beyond their evaluation window",
            "credit and controls come only from explicit v8 cutoff dataset",
            "missing, boolean and non-finite values are never zero-filled",
            "HAC uses the full ordered state series; permutation blocks equal horizon",
            "only train determines followup support; validation/recent/full never reselect",
            "new formal runs=0 and no portfolio overlay or active output",
        ],
        "output_policy": output_policy(),
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    ResearchPreregistration.model_validate(payload)
    return payload


def _write_immutable(path: Path, raw: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(raw)
    sidecar = path.with_name(path.name + ".sha256")
    with sidecar.open("x", encoding="ascii") as stream:
        stream.write(f"{hashlib.sha256(raw).hexdigest()}  {path.name}\n")


def freeze_preregistration() -> Path:
    if (
        PREREG_PATH.exists()
        or PREREG_PATH.with_name(PREREG_PATH.name + ".sha256").exists()
    ):
        raise FileExistsError(f"R665 preregistration already exists: {PREREG_PATH}")
    payload = _preregistration_payload()
    raw = (
        json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    ).encode()
    _write_immutable(PREREG_PATH, raw)
    return PREREG_PATH


def _verify_preregistration() -> dict[str, Any]:
    prereg_hash = verify_sidecar(PREREG_PATH)
    prereg = ResearchPreregistration.model_validate_json(PREREG_PATH.read_bytes())
    if prereg.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R665 runner changed after preregistration")
    if prereg.parameters.get("bound_research_helpers", {}).get(STATS_RUNNER) != sha256(
        ROOT / STATS_RUNNER
    ):
        raise RuntimeError("R665 statistical helper changed after preregistration")
    for name, value in scientific_design().items():
        if prereg.parameters.get(name) != value:
            raise RuntimeError(
                f"R665 frozen design changed after preregistration: {name}"
            )
    if prereg.parameters.get("source", {}).get("manifest") != _manifest_record():
        raise RuntimeError("R665 source binding changed after preregistration")
    if prereg.parameters.get("extension_data") != _data_binding():
        raise RuntimeError("R665 data binding changed after preregistration")
    return {"preregistration": prereg, "preregistration_sha256": prereg_hash}


def _replay_baseline() -> dict[str, Any]:
    r659a = _r659a()
    source = r659a.source_binding(ROOT)["public_runs"]["p10_c3|full|2x"]
    if (
        source["run_id"] != EXPECTED_RUN_ID
        or source["manifest_sha256"] != EXPECTED_MANIFEST_SHA256
    ):
        raise RuntimeError("R665 R659A public source differs from frozen manifest")
    loaded = r659a._load_prepared(ROOT)
    prepared = loaded["prepared_by_window"]["full"]
    config = r659a._build_replay_config(
        loaded,
        prepared,
        start=START,
        end=CUTOFF,
        cost="2x",
        max_positions=10,
        industry_cap=3,
    )
    result = loaded["service"].run(
        config,
        prepared=prepared,
        result_policy=BacktestResultPolicy(include_monte_carlo=False),
    )
    if result.error:
        raise RuntimeError(f"R665 readonly replay failed: {result.error}")
    trades = [
        item if isinstance(item, dict) else loaded["service"]._trade_to_dict(item)
        for item in result.trades
    ]
    stats = loaded["p5"]._select_stats(result.stats)
    curve = list(result.equity_curve)
    curve_sha256 = r659a._r658()._curve_sha256(curve)
    checks = {
        "curve_sha256": curve_sha256 == EXPECTED_CURVE_SHA256,
        "stats": stats == source["stats"],
        "trade_count": len(trades) == int(source["trade_count"]),
        "source_curve_sha256": source["metrics"]["comparison"]["curve_sha256"]
        == EXPECTED_CURVE_SHA256,
    }
    if not all(checks.values()):
        raise RuntimeError(f"R665 readonly replay mismatch: {checks}")
    benchmark = r659a._r644()._r554()._load_hs300_returns(loaded["service"])
    return {
        "curve": curve,
        "stats": stats,
        "trade_count": len(trades),
        "benchmark": benchmark,
        "checks": checks,
        "evidence_kind": "nonevidence_deterministic_readonly_replay",
        "new_formal_runs": 0,
    }


def _daily_excess(
    curve: list[dict[str, Any]], benchmark: dict[str, float]
) -> tuple[list[date], list[float]]:
    strategy = _r659a()._r644()._r554()._curve_returns(curve)
    days = sorted(set(strategy).intersection(benchmark))
    if not days:
        raise RuntimeError("R665 has no shared strategy/benchmark sessions")
    dates: list[date] = []
    values: list[float] = []
    for day in days:
        current = date.fromisoformat(day)
        value = float(strategy[day]) - float(benchmark[day])
        if current > CUTOFF or not math.isfinite(value):
            raise RuntimeError(f"R665 invalid daily excess: {day}")
        dates.append(current)
        values.append(value)
    return dates, values


def _macro_on_sessions(
    dates: list[date],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    frame = load_existing_market_factors(
        ROOT / "data", MARKET_FIELDS, dataset_id=DATASET_ID
    )
    if frame.is_empty() or frame["date"].max() > CUTOFF:
        raise RuntimeError("R665 macro data is empty or exceeds cutoff")
    joined = pl.DataFrame({"date": dates}).join(frame, on="date", how="left")
    if joined.height != len(dates):
        raise RuntimeError("R665 macro join changed session count")
    rows: list[dict[str, Any]] = []
    missing = {name: 0 for name in MARKET_FIELDS}
    nonfinite = {name: 0 for name in MARKET_FIELDS}
    for row in joined.iter_rows(named=True):
        for name in MARKET_FIELDS:
            value = row[name]
            if value is None:
                missing[name] += 1
                continue
            if isinstance(value, bool) or not math.isfinite(float(value)):
                nonfinite[name] += 1
                row[name] = None
        rows.append(row)
    if any(nonfinite.values()):
        raise RuntimeError(
            f"R665 non-finite/boolean macro inputs rejected: {nonfinite}"
        )
    unchanged_lengths: list[int] = []
    run = 0
    previous: float | None = None
    for row in rows:
        value = row["credit"]
        if value is None:
            run = 0
        else:
            run = run + 1 if previous == value else 1
            unchanged_lengths.append(run)
        previous = value
    audit = {
        "session_count": len(dates),
        "missing_by_field": missing,
        "nonfinite_rejected_by_field": nonfinite,
        "credit_observed_sessions": sum(row["credit"] is not None for row in rows),
        "credit_coverage_ratio": sum(row["credit"] is not None for row in rows)
        / len(rows),
        "unchanged_value_run_length": {
            "median": float(sorted(unchanged_lengths)[len(unchanged_lengths) // 2])
            if unchanged_lengths
            else None,
            "max": max(unchanged_lengths, default=0),
            "note": "Stored-value diagnostic only; cannot distinguish true stable values from backward-filled observations or establish release vintages.",
        },
    }
    return rows, audit


def _window_indices(
    dates: list[date], labels: list[dict[str, Any]], start: date, end: date
) -> list[int]:
    return [
        index
        for index, day in enumerate(dates)
        if start <= day <= end
        and labels[index]["label_end"] is not None
        and start <= labels[index]["label_end"] <= end
    ]


def evaluate_condition(
    dates: list[date],
    daily_excess: list[float],
    macro_rows: list[dict[str, Any]],
    *,
    horizon: int,
    start: date,
    end: date,
) -> dict[str, Any]:
    if horizon not in HORIZONS:
        raise ValueError("R665 horizon is not frozen")
    states = _stats().rolling_t1_state(
        dates,
        [row["credit"] for row in macro_rows],
        window=ROLLING_WINDOW,
        min_samples=ROLLING_WINDOW,
    )
    labels = _stats().forward_sum_labels(dates, daily_excess, horizon)
    selected = _window_indices(dates, labels, start, end)
    state_rows: list[dict[str, Any]] = []
    label_rows: list[dict[str, Any]] = []
    y: list[float | None] = []
    high: list[float | None] = []
    controls = {name: [] for name in CONTROL_FIELDS}
    missing_controls = {name: 0 for name in CONTROL_FIELDS}
    for index in selected:
        state = states[index]
        label = labels[index]
        state_rows.append(state)
        label_rows.append(label)
        usable_state = state["high"] if state["high"] in (0.0, 1.0) else None
        label_value = label["label"] / horizon if label["label"] is not None else None
        y.append(label_value)
        high.append(usable_state)
        for name in CONTROL_FIELDS:
            value = macro_rows[index - 1][name] if index > 0 else None
            controls[name].append(value)
            if usable_state is not None and value is None:
                missing_controls[name] += 1
    regression_indices = [
        index
        for index, value in enumerate(high)
        if value is not None
        and y[index] is not None
        and all(controls[name][index] is not None for name in CONTROL_FIELDS)
    ]
    regression = _stats().adjusted_hac_regression(
        [y[index] for index in regression_indices],
        [high[index] for index in regression_indices],
        {
            name: [values[index] for index in regression_indices]
            for name, values in controls.items()
        },
        horizon=horizon,
        min_samples=MIN_REGRESSION_SAMPLES,
    )
    return {
        "horizon": horizon,
        "window": {"start": start.isoformat(), "end": end.isoformat()},
        "rows_in_window": sum(start <= day <= end for day in dates),
        "complete_forward_label_rows": len(selected),
        "conditional": _stats().conditional_summary(
            state_rows, label_rows, horizon, min_samples=MIN_GROUP_SAMPLES
        ),
        "hac": _stats().newey_west(
            state_rows, label_rows, horizon, min_samples=MIN_GROUP_SAMPLES
        ),
        "permutation": _stats().block_permutation(
            state_rows,
            label_rows,
            horizon,
            block_size=horizon,
            n_permutations=PERMUTATION_COUNT,
            seed=PERMUTATION_SEED,
            min_samples=MIN_GROUP_SAMPLES,
        ),
        "adjusted_hac": regression,
        "regression_complete_rows": len(regression_indices),
        "missing_controls_among_known_states": missing_controls,
        "state_unknown_rows": sum(row["high"] is None for row in state_rows),
        "inference_scope": "historical_conditional_statistics_only_no_portfolio_claim",
    }


def _train_disposition(statistics: dict[str, Any]) -> dict[str, Any]:
    details: dict[str, Any] = {}
    for horizon in HORIZONS:
        row = statistics["train"][str(horizon)]
        conditional = row["conditional"]
        hac = row["hac"]
        permutation = row["permutation"]
        adjusted = row["adjusted_hac"]
        difference = conditional.get("raw_difference")
        coefficient = (
            (adjusted.get("coef") or {}).get("high") if adjusted.get("ok") else None
        )
        details[str(horizon)] = {
            "condition_difference": difference,
            "controlled_high_daily_coefficient": coefficient,
            "condition_positive": difference is not None and difference > 0.0,
            "controlled_positive": coefficient is not None and coefficient > 0.0,
            "hac_computable": hac.get("ok") is True,
            "permutation_computable": permutation.get("ok") is True,
            "hac_two_sided_p": hac.get("p_value"),
            "permutation_two_sided_p": permutation.get("p_value"),
            "p_value_role": "descriptive_only_not_a_hard_gate",
        }
    supported = all(
        row["condition_positive"]
        and row["controlled_positive"]
        and row["hac_computable"]
        and row["permutation_computable"]
        for row in details.values()
    )
    computable = any(
        row["condition_difference"] is not None
        or row["controlled_high_daily_coefficient"] is not None
        for row in details.values()
    )
    return {
        "details": details,
        "train_supported_for_watch_only": supported,
        "conclusion": "watch_only"
        if supported
        else ("rejected" if computable else "inconclusive"),
        "followup_authorized": False,
        "followup_requirement": "Separate design and preregistration; this run does not execute an overlay.",
        "selection_scope": "train_only",
        "validation_recent_full_used_for_selection": False,
    }


def standard_validation_receipt() -> dict[str, Any]:
    design = scientific_design()["standard_validation"]
    receipt = build_standard_validation_receipt(
        design["gbm"], design["parameter_mc"], artifacts=[]
    )
    checked = check_standard_validation_constraints(
        receipt, research_type=RESEARCH_TYPE
    )
    if not checked["pass"]:
        raise RuntimeError(
            f"R665 standard validation receipt invalid: {checked['errors']}"
        )
    return receipt


def _render_markdown(metrics: dict[str, Any], conclusion: str) -> str:
    def fmt(value: Any) -> str:
        return "n/a" if value is None else f"{float(value):.6f}"

    lines = [
        "# R665 信用利差状态历史统计筛选",
        "",
        f"- 结论：`{conclusion}`；仅为历史条件统计，不是组合 alpha 或生产启用。",
        "- 原始 manifest：`backtest_runs/24ac4ccc15.json`；只读 replay 的曲线、统计与交易数精确一致。",
        f"- 数据：显式 `{DATASET_ID}`，截止 2026-11-05；新增正式回测 0。",
        "- 状态：T-1 值与过去 252 个有效观测中位数；标签：不含 t 的未来 20/60 日 K7-HS300 日超额算术和。",
        "",
        "| 窗口 | h | high/low n | 条件差 | 控制后 high 日系数 | OLS-HAC p | 块置换 p |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for window in WINDOWS:
        for horizon in HORIZONS:
            row = metrics["statistics"][window][str(horizon)]
            conditional = row["conditional"]
            adjusted = row["adjusted_hac"]
            coefficient = (adjusted.get("coef") or {}).get("high")
            lines.append(
                f"| {window} | {horizon} | {conditional['n_high']}/{conditional['n_low']} "
                f"| {fmt(conditional.get('raw_difference'))} | {fmt(coefficient)} "
                f"| {fmt(row['hac'].get('p_value'))} | {fmt(row['permutation'].get('p_value'))} |"
            )
    lines.extend(
        [
            "",
            "## 处置与限制",
            "",
            f"- train-only watch 支持：`{metrics['disposition']['train_supported_for_watch_only']}`；本轮不执行任何 overlay。",
            "- p 值仅为描述性不确定度，不作单独否决、准入或因果声明。",
            "- 信用利差按日期向后填充且无发布 vintage，pit_status=declared；T-1 不等于完整历史 PIT/OOS。",
            "- 固定当前成分有幸存者偏差；validation/recent/full 只披露，不回选。",
            "- active=null，无订单、纸面目标、生产启用、数据采集或定时任务。",
            "",
        ]
    )
    return "\n".join(lines)


def _publish_with_retry(result: ResearchResultEnvelope, markdown: str) -> Any:
    last_error: Exception | None = None
    for attempt in range(10):
        try:
            return publish_research_artifacts(
                ROOT / "data",
                preregistration_path=PREREG_PATH,
                result=result,
                markdown=markdown,
                operation="r665_credit_state_screen_published",
            )
        except FileLockUnavailableError as exc:
            last_error = exc
            time.sleep(random.uniform(5.0, 15.0))
    raise RuntimeError(f"R665 publication lock unavailable: {last_error}")


def run_and_publish() -> dict[str, Any]:
    binding = _verify_preregistration()
    replay = _replay_baseline()
    dates, daily_excess = _daily_excess(replay["curve"], replay["benchmark"])
    macro, macro_audit = _macro_on_sessions(dates)
    statistics = {
        window: {
            str(horizon): evaluate_condition(
                dates,
                daily_excess,
                macro,
                horizon=horizon,
                start=start,
                end=end,
            )
            for horizon in HORIZONS
        }
        for window, (start, end) in WINDOWS.items()
    }
    disposition = _train_disposition(statistics)
    metrics = {
        "design": scientific_design(),
        "source": {
            "manifest": _manifest_record(),
            "replay": {
                key: value
                for key, value in replay.items()
                if key not in {"curve", "benchmark"}
            },
            "daily_excess_sha256": canonical_sha256(
                [
                    [day.isoformat(), value]
                    for day, value in zip(dates, daily_excess, strict=True)
                ]
            ),
            "daily_excess_sessions": len(dates),
            "benchmark_source": "service.engine.repo.get_index_daily(000300.SH, date, close)",
        },
        "extension_data": _data_binding(),
        "macro_coverage_and_staleness": macro_audit,
        "statistics": statistics,
        "disposition": disposition,
        "standard_validation": standard_validation_receipt(),
        "output_policy": output_policy(),
    }
    generated_at = datetime.now().astimezone().isoformat(timespec="seconds")
    result = ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": RESEARCH_ID,
            "research_type": RESEARCH_TYPE,
            "runner": RUNNER,
            "runner_sha256": sha256(Path(__file__).resolve()),
            "preregistration_sha256": binding["preregistration_sha256"],
            "generated_at": generated_at,
            "conclusion": disposition["conclusion"],
            "gate_results": {
                "source_manifest_valid": True,
                "readonly_replay_exact": True,
                "new_formal_runs": 0,
                "selection_scope": "train_only",
                "train_supported_for_watch_only": disposition[
                    "train_supported_for_watch_only"
                ],
                "followup_authorized": False,
                "formal_evidence": None,
                "active_version": None,
            },
            "metrics": metrics,
            "source_result_hashes": [verify_sidecar(R659A_RESULT_PATH)],
            "formal_evidence": None,
            "known_limits": known_limits(),
            "negative_knowledge": []
            if disposition["train_supported_for_watch_only"]
            else [
                "Frozen credit-state condition did not establish the preregistered train-only positive conditional and controlled descriptive support; retain this diagnostic without deleting the factor or running a posthoc reverse overlay."
            ],
            "output_policy": output_policy(),
        }
    )
    published = _publish_with_retry(
        result, _render_markdown(metrics, result.conclusion)
    )
    return {
        "research_id": RESEARCH_ID,
        "conclusion": result.conclusion,
        "disposition": disposition,
        "result_path": str(published.result_path.relative_to(ROOT)),
        "result_sha256": published.result_sha256,
        "markdown_sha256": published.markdown_sha256,
        "ledger_record_id": published.ledger_record_id,
        "new_formal_runs": 0,
        "output_policy": output_policy(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--design-check", action="store_true")
    mode.add_argument("--freeze-preregistration", action="store_true")
    mode.add_argument("--preflight", action="store_true")
    mode.add_argument("--run-and-publish", action="store_true")
    args = parser.parse_args()
    if args.design_check:
        payload = _preregistration_payload()
        print(
            json.dumps(
                {
                    "research_id": RESEARCH_ID,
                    "design": scientific_design(),
                    "input_hashes": payload["input_hashes"],
                    "output_policy": output_policy(),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    elif args.freeze_preregistration:
        path = freeze_preregistration()
        print(
            json.dumps(
                {
                    "preregistration": str(path.relative_to(ROOT)),
                    "preregistration_sha256": verify_sidecar(path),
                },
                indent=2,
            )
        )
    elif args.preflight:
        binding = _verify_preregistration()
        replay = _replay_baseline()
        dates, excess = _daily_excess(replay["curve"], replay["benchmark"])
        print(
            json.dumps(
                {
                    "preregistration_sha256": binding["preregistration_sha256"],
                    "replay": {
                        key: value
                        for key, value in replay.items()
                        if key not in {"curve", "benchmark"}
                    },
                    "daily_excess_sessions": len(dates),
                    "daily_excess_sha256": canonical_sha256(
                        [
                            [str(day), value]
                            for day, value in zip(dates, excess, strict=True)
                        ]
                    ),
                    "output_policy": output_policy(),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        print(json.dumps(run_and_publish(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
