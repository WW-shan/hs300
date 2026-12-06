#!/usr/bin/env python3
"""R593: attribution of R578 extended-recent excess decay.

R593 is read-only attribution.  It uses R592's frozen official-benchmark result
as the return reference and reruns R578._run_window only to recover trades for
holding/turnover/industry attribution in the 2026-11-06..2026-12-02 window.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import itertools
import json
import os
import statistics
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
from app.factor_research.signal_scan import calculate_rank_ic  # noqa: E402
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)

RESEARCH_ID = "R593"
RESEARCH_TYPE = "attribution"
RUNNER = "scripts/research_r593_incremental_failure_attribution.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r593_incremental_failure_attribution_preregistration.json"
)

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r593_incremental_failure_attribution_result.json"
MARKDOWN = RESEARCH / "r593_incremental_failure_attribution_result.md"

R592_RUNNER = ROOT / "scripts" / "research_r592_r578_extended_recent_official_benchmark.py"
R592_PREREG = RESEARCH / "r592_r578_extended_recent_official_benchmark_preregistration.json"
R592_RESULT = RESEARCH / "r592_r578_extended_recent_official_benchmark_result.json"
R591_RUNNER = ROOT / "scripts" / "research_r591_r578_extended_recent_portfolio_retest.py"
R591_PREREG = RESEARCH / "r591_r578_extended_recent_portfolio_retest_preregistration.json"
R591_RESULT = RESEARCH / "r591_r578_extended_recent_portfolio_retest_result.json"
R578_RESULT = RESEARCH / "r578_macro_gated_portfolio_result.json"
R578_PREREG = RESEARCH / "r578_macro_gated_portfolio_preregistration.json"
R578_RUNNER = ROOT / "scripts" / "research_r578_macro_gated_portfolio.py"
R588_RESULT = RESEARCH / "r588_r577a_window_extension_retest_result.json"
R588_PREREG = RESEARCH / "r588_r577a_window_extension_retest_preregistration.json"
R588_RUNNER = ROOT / "scripts" / "research_r588_r577a_window_extension_retest.py"
R577A_RESULT = RESEARCH / "r577a_pair_level_gate_amendment_result.json"
R576_RESULT = RESEARCH / "r576_macro_conditional_ic_result.json"
R577_RESULT = RESEARCH / "r577_macro_conditional_confirmation_result.json"
KLINE = DATA / "kline_daily_enriched"
KLINE_INDEX = DATA / "kline_index_daily"
CURRENT_MEMBERS = DATA / "hs300" / "current_members.json"

EXPECTED_R592_PREREG = "722c10426b53e6f36998d2759f8099359b7997a3696dd8c890f21077efe8dfcd"
EXPECTED_R592_RESULT = "2dbeb588b7ca6b856831350fcf41f2f2426318939923643fe8881a450aace50b"
EXPECTED_R592_RUNNER = "4632e1142ade81c943506eb922d2d9bf490983c59ef31434a1109e2675e911f9"
EXPECTED_R591_PREREG = "afdafb3d9f224618d7d532bae6a8cad4dc26ad5a60b42d59bec513b674e78675"
EXPECTED_R591_RESULT = "d2422470a7dd725c8220e5200cc22c8e69524f9663b5ceea428fed958f5c264d"
ORIGINAL_END = date(2026, 11, 5)
EXTENDED_END = date(2026, 12, 2)
RECENT_START = date(2025, 10, 14)
INCREMENTAL_START = date(2026, 11, 6)
INCREMENTAL_END = date(2026, 12, 2)
COSTS = ("2x", "3x")
HORIZON = 5
MINIMUM_CROSS_SECTION = 30
INITIAL_CAPITAL = 1_000_000.0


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


R591 = _load_module("research_r591_r578_extended_recent_portfolio_retest")
R588 = _load_module("research_r588_r577a_window_extension_retest")
R587C = _load_module("research_r587c_market_conditioner_ic_prescreen")
R578 = R591.R578
R576 = _load_module("research_r576_macro_conditional_ic")


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _tree_hash(root: Path) -> str:
    digest = hashlib.sha256()
    paths = sorted(Path(root).glob("date=*/part.parquet"))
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


def _input_paths() -> dict[str, Path]:
    return {
        "r592_preregistration": R592_PREREG,
        "r592_result": R592_RESULT,
        "r592_runner": R592_RUNNER,
        "r591_preregistration": R591_PREREG,
        "r591_result": R591_RESULT,
        "r591_runner": R591_RUNNER,
        "r578_result": R578_RESULT,
        "r578_preregistration": R578_PREREG,
        "r578_runner": R578_RUNNER,
        "r588_result": R588_RESULT,
        "r588_preregistration": R588_PREREG,
        "r588_runner": R588_RUNNER,
        "r577a_result": R577A_RESULT,
        "r576_result": R576_RESULT,
        "r577_result": R577_RESULT,
        "current_members": CURRENT_MEMBERS,
    }


def _input_hashes() -> dict[str, str]:
    hashes = {name: sha256(path) for name, path in _input_paths().items()}
    hashes["v3_timeseries"] = _tree_hash(R591.V3_TIMESERIES)
    hashes["kline_daily_enriched"] = _tree_hash(KLINE)
    hashes["kline_index_daily"] = _tree_hash(KLINE_INDEX)
    return hashes


def _verify_binding(root: Path = ROOT) -> str:
    verify_sidecar(PREREG)
    prereg = json.loads(PREREG.read_text(encoding="utf-8"))
    if prereg["runner_sha256"] != sha256(Path(__file__).resolve()):
        raise RuntimeError("R593 runner hash changed")
    for name, expected in _input_hashes().items():
        if prereg["input_hashes"].get(name) != expected:
            raise RuntimeError(f"R593 input changed: {name}")
    if prereg["parameters"]["source_r592"]["result_sha256"] != EXPECTED_R592_RESULT:
        raise RuntimeError("R593 source R592 binding changed")
    return verify_sidecar(PREREG)


def _parse_date(value: Any) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value)[:10]
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _states_for_windows(macro_daily: pl.DataFrame) -> dict[str, Any]:
    if macro_daily.height != macro_daily["date"].n_unique():
        raise RuntimeError("R593 macro_daily must be one row per date")
    result: dict[str, Any] = {}
    for macro_id in R588.MACRO_IDS:
        state = R576.state_frame(
            macro_daily,
            macro_id,
            start=R576.START,
            train_end=R576.TRAIN_END,
            minimum_dates=R576.MIN_DATES_PER_STATE,
        )
        if state.is_empty():
            result[macro_id] = {
                "macro_id": macro_id,
                "status": "data_gap",
                "reason": "insufficient_t1_training_values",
            }
            continue
        if state.height != state["date"].n_unique():
            raise RuntimeError(f"R593 state frame is not one row per date: {macro_id}")

        def window_stats(
            start: date, end: date, state_frame: pl.DataFrame = state
        ) -> dict[str, Any]:
            part = state_frame.filter(
                (pl.col("date") >= start) & (pl.col("date") <= end)
            ).sort("date")
            values = [int(v) for v in part["_high"].to_list() if v is not None]
            switches = sum(
                1 for left, right in itertools.pairwise(values) if left != right
            )
            high = sum(1 for value in values if value == 1)
            low = sum(1 for value in values if value == 0)
            return {
                "start": str(start),
                "end": str(end),
                "valid_dates": len(values),
                "high_count": high,
                "low_count": low,
                "high_ratio": round(high / len(values), 6) if values else None,
                "switch_count": switches,
            }

        recent = window_stats(RECENT_START, ORIGINAL_END)
        incremental = window_stats(INCREMENTAL_START, EXTENDED_END)
        result[macro_id] = {
            "macro_id": macro_id,
            "status": "tested",
            "threshold": R576._threshold_for(state),
            "recent": recent,
            "incremental": incremental,
            "high_ratio_delta": (
                round(incremental["high_ratio"] - recent["high_ratio"], 6)
                if incremental["high_ratio"] is not None and recent["high_ratio"] is not None
                else None
            ),
        }
    return result


def _factor_ic_attribution(panel: pl.DataFrame, candidate_panel: pl.DataFrame) -> dict[str, Any]:
    factor_frame = R578._load_factor_frame(ROOT)
    missing = [factor_id for factor_id in R578.FACTOR_DIRECTIONS if factor_id not in factor_frame.columns]
    if missing:
        raise RuntimeError(f"R593 factor columns missing: {missing}")
    work = candidate_panel.join(factor_frame, on=["symbol", "date"], how="left").sort(["date", "symbol"])
    result: dict[str, Any] = {}
    for factor_id, direction in R578.FACTOR_DIRECTIONS.items():
        sign = 1.0 if direction == "high" else -1.0

        def ic_window(
            start: date,
            end: date,
            target_factor: str = factor_id,
            target_sign: float = sign,
        ) -> dict[str, Any]:
            frame = work.filter(
                (pl.col("date") >= start)
                & (pl.col("date") <= end)
                & pl.col(target_factor).is_not_null()
                & pl.col(target_factor).is_finite()
                & pl.col("forward_return_5d").is_not_null()
                & pl.col("forward_return_5d").is_finite()
            )
            ic = calculate_rank_ic(
                frame,
                target_factor,
                "forward_return_5d",
                minimum=MINIMUM_CROSS_SECTION,
            )
            values = ic["ic"].to_numpy().astype(float) if ic.height else []
            raw_mean = float(values.mean()) if len(values) else None
            directional = [target_sign * value for value in values]
            nw = (
                stats_v2.newey_west_t(directional, lag=HORIZON)
                if len(directional) > HORIZON + 2
                else None
            )
            return {
                "start": str(start),
                "end": str(end),
                "n_dates": int(ic.height),
                "raw_ic_mean": round(raw_mean, 8) if raw_mean is not None else None,
                "directional_ic_mean": (
                    round(float(sum(directional) / len(directional)), 8)
                    if directional
                    else None
                ),
                "nw_t": round(float(nw[0]), 8) if nw is not None else None,
                "nw_p": (
                    round(float(stats_v2.normal_two_sided_p(nw[0])), 8)
                    if nw is not None
                    else None
                ),
            }

        recent = ic_window(RECENT_START, ORIGINAL_END)
        incremental = ic_window(INCREMENTAL_START, EXTENDED_END)
        recent_mean = recent["directional_ic_mean"]
        inc_mean = incremental["directional_ic_mean"]
        result[factor_id] = {
            "factor_id": factor_id,
            "direction": direction,
            "recent": recent,
            "incremental": incremental,
            "delta_directional_ic": (
                round(inc_mean - recent_mean, 8)
                if inc_mean is not None and recent_mean is not None
                else None
            ),
            "decay": (
                round(recent_mean - inc_mean, 8)
                if inc_mean is not None and recent_mean is not None
                else None
            ),
        }
    return result


def _trade_summary(
    trades: list[dict[str, Any]],
    start: date,
    end: date,
    industry_lookup: pl.DataFrame,
    observations: int,
) -> dict[str, Any]:
    if not trades:
        return {
            "trade_count": 0,
            "entry_count": 0,
            "overlap_count": 0,
            "entry_value_sum": 0.0,
            "turnover_raw": 0.0,
            "turnover_annualized": 0.0,
            "avg_pnl_pct": None,
            "win_rate": None,
            "industry_exposure_end": {},
            "industry_exposure_start": {},
            "industry_exposure_delta": {},
        }
    rows: list[dict[str, Any]] = []
    for trade in trades:
        entry = _parse_date(trade.get("entry_date") or trade.get("entry_signal_date"))
        exit_ = _parse_date(trade.get("exit_date") or trade.get("exit_signal_date"))
        entry_value = float(trade.get("entry_value") or 0.0)
        if entry is None:
            continue
        rows.append(
            {
                "symbol": str(trade.get("symbol")),
                "entry_date": entry,
                "exit_date": exit_,
                "entry_value": entry_value,
                "pnl_pct": (
                    float(trade["pnl_pct"])
                    if trade.get("pnl_pct") is not None
                    else None
                ),
            }
        )
    if not rows:
        return {}
    trade_frame = pl.DataFrame(rows)
    if "industry_l1" in industry_lookup.columns:
        trade_frame = trade_frame.join(
            industry_lookup.select(
                "symbol", pl.col("date").alias("entry_date"), "industry_l1"
            ),
            on=["symbol", "entry_date"],
            how="left",
        )
    else:
        trade_frame = trade_frame.with_columns(pl.lit("UNKNOWN").alias("industry_l1"))
    trade_frame = trade_frame.with_columns(
        pl.col("industry_l1").fill_null("UNKNOWN").alias("industry_l1"),
        pl.col("exit_date").alias("_exit"),
    )

    def is_overlap(row: dict[str, Any]) -> bool:
        exit_ = row.get("exit_date")
        return row["entry_date"] <= end and (exit_ is None or exit_ >= start)

    def industry_share(at_start: bool) -> dict[str, float]:
        selected = [
            row
            for row in trade_with_industry
            if (
                (at_start and row["entry_date"] <= start and (row["exit_date"] is None or row["exit_date"] > start))
                or (not at_start and row["entry_date"] <= end and (row["exit_date"] is None or row["exit_date"] >= end))
            )
        ]
        total = sum(max(0.0, float(row["entry_value"])) for row in selected)
        if total <= 0.0:
            return {}
        out: dict[str, float] = {}
        for row in selected:
            industry = str(row.get("industry_l1") or "UNKNOWN")
            out[industry] = out.get(industry, 0.0) + float(row["entry_value"])
        return {key: round(value / total, 6) for key, value in sorted(out.items())}

    # Join industry for row-level aggregation while preserving date/exit fields.
    trade_with_industry = trade_frame.to_dicts()
    entries = [row for row in trade_with_industry if start <= row["entry_date"] <= end]
    overlaps = [row for row in trade_with_industry if is_overlap(row)]
    entry_value_sum = sum(abs(float(row["entry_value"])) for row in entries)
    pnl_values = [float(row["pnl_pct"]) for row in overlaps if row.get("pnl_pct") is not None]
    years = observations / 252.0 if observations > 0 else 0.0
    industry_exposure_start = industry_share(at_start=True)
    industry_exposure_end = industry_share(at_start=False)
    industries = sorted(set(industry_exposure_start) | set(industry_exposure_end))
    delta = {
        industry: round(
            industry_exposure_end.get(industry, 0.0)
            - industry_exposure_start.get(industry, 0.0),
            6,
        )
        for industry in industries
    }
    return {
        "trade_count": len(rows),
        "entry_count": len(entries),
        "overlap_count": len(overlaps),
        "entry_value_sum": round(entry_value_sum, 4),
        "turnover_raw": round(entry_value_sum / INITIAL_CAPITAL, 10),
        "turnover_annualized": (
            round(entry_value_sum / INITIAL_CAPITAL / years, 8)
            if years > 0
            else None
        ),
        "avg_pnl_pct": round(statistics.fmean(pnl_values), 8) if pnl_values else None,
        "win_rate": round(sum(1 for value in pnl_values if value > 0) / len(pnl_values), 6)
        if pnl_values
        else None,
        "industry_exposure_start": industry_exposure_start,
        "industry_exposure_end": industry_exposure_end,
        "industry_exposure_delta": delta,
    }


def _industry_lookup(candidate_panel: pl.DataFrame) -> pl.DataFrame:
    if "industry_l1" not in candidate_panel.columns:
        return pl.DataFrame({"symbol": [], "date": [], "industry_l1": []})
    return candidate_panel.select("symbol", "date", "industry_l1")


def scientific_design() -> dict[str, Any]:
    return {
        "question": (
            "Which macro-state switches, factor IC decays, industry exposures, "
            "and turnover/cost changes explain R578's extended-recent excess decay "
            "in 2026-11-06..2026-12-02?"
        ),
        "hypothesis": (
            "The R592 official excess decay is attributable to identifiable macro "
            "state transitions and factor IC weakness, with observable portfolio "
            "industry and turnover changes; this is attribution, not a new return gate."
        ),
        "research_type": RESEARCH_TYPE,
        "source_research_ids": ["R578", "R588", "R591", "R592"],
        "source_r592": {
            "preregistration_sha256": EXPECTED_R592_PREREG,
            "result_sha256": EXPECTED_R592_RESULT,
            "runner_sha256": EXPECTED_R592_RUNNER,
        },
        "source_r591": {
            "preregistration_sha256": EXPECTED_R591_PREREG,
            "result_sha256": EXPECTED_R591_RESULT,
        },
        "windows": {
            "recent_start": str(RECENT_START),
            "recent_end_before_increment": str(ORIGINAL_END),
            "incremental_start": str(INCREMENTAL_START),
            "incremental_end": str(INCREMENTAL_END),
        },
        "macro_count": len(R588.MACRO_IDS),
        "factor_count": len(R578.FACTOR_DIRECTIONS),
        "costs": list(COSTS),
        "attribution_scope": (
            "macro state switches; directional rank IC decay; trade-derived "
            "industry exposure, turnover, and cost diagnostics"
        ),
        "replay_policy": (
            "R578._run_window is rerun only to recover trades/holdings; "
            "R592 remains the frozen official-return reference"
        ),
        "standard_validation": {
            "schema_version": 1,
            "suite_version": "v1",
            "gbm": {
                "required": False,
                "status": "not_applicable",
                "reason": "attribution study; no portfolio claim or GBM",
            },
            "parameter_mc": {
                "required": False,
                "status": "not_applicable",
                "reason": "no parameter search; R578/R592 inputs frozen",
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
        "data_source": "frozen_r592_result_plus_diagnostic_trade_replay",
        "input_hashes": _input_hashes(),
        "parameters": design,
        "sample": design["windows"],
        "execution": {
            "matching": "open_t+1",
            "cost_multiplier": 2,
            "cost_stress_multiplier": 3,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "gates": {
            "source_hashes_required": True,
            "rerun_trade_metrics_must_match_r592": True,
            "macro_state_count": len(R588.MACRO_IDS),
            "factor_count": len(R578.FACTOR_DIRECTIONS),
            "costs": list(COSTS),
            "known_limits": [
                "R593 is attribution only; it does not create a new return gate or production claim.",
                "R592 remains the frozen official-benchmark return reference.",
                "Trade replay is diagnostic and uses the same non-PIT membership extension.",
            ],
        },
        "falsification_checks": [
            "R592 result and preregistration hashes match the pinned values",
            "R591 and R578 source hashes remain unchanged",
            "R578._run_window replay metrics match R592 strategy return, drawdown, and trade count",
            "macro states use date-level macro_daily, never symbol-level panel",
            "factor IC windows are exactly recent-before-increment and incremental",
            "industry exposure is derived only from the diagnostic trade replay",
            "no R578/R588/R589/R590/R591/R592 file is modified",
            "no active version, orders, paper target, or production enablement",
        ],
        "output_policy": design["output_policy"],
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    ResearchPreregistration.model_validate(payload)
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    _write_immutable(PREREG, raw)
    return PREREG


def _load_macro_daily() -> tuple[pl.DataFrame, dict[str, Any]]:
    with R588._WidenedMacroSet():
        daily, evidence = R587C._load_v4_macro_daily(ROOT)
    if daily.height != daily["date"].n_unique():
        raise RuntimeError("R593 macro_daily is not one row per date")
    return daily, evidence


def _run_trade_window(
    runtime: Any,
    service: Any,
    panel: pl.DataFrame,
    start: date,
    end: date,
    cost: str,
    label: str,
) -> dict[str, Any]:
    prepared = R578._prepare(runtime, service, panel, start, end)
    return R578._run_window(
        runtime,
        service,
        prepared,
        score_field="score",
        sizing="equal",
        start=start,
        end=end,
        cost_label=cost,
        label=label,
    )


def _curve_observations(run: dict[str, Any]) -> int:
    return len(R591.R554._curve_returns(run["curve"]))


def run_study(root: Path = ROOT) -> dict[str, Any]:
    _verify_binding(root)
    r592 = json.loads(R592_RESULT.read_text(encoding="utf-8"))
    r591 = json.loads(R591_RESULT.read_text(encoding="utf-8"))
    r578_raw = json.loads(R578_RESULT.read_text(encoding="utf-8"))
    if r592.get("research_id") != "R592" or r592.get("conclusion") != "diagnostic_only":
        raise RuntimeError("R592 source is not the expected diagnostic_only result")
    if r591.get("research_id") != "R591" or r591.get("conclusion") != "data_gap":
        raise RuntimeError("R591 source is not the expected data_gap result")
    panel, candidate_panel, coverage, membership_evidence = R591._build_extended_panel(root)
    macro_daily, macro_evidence = _load_macro_daily()
    macro_states = _states_for_windows(macro_daily)
    factor_ic = _factor_ic_attribution(panel, candidate_panel)
    industry_lookup = _industry_lookup(candidate_panel)

    runtime = R591.R542.load_runtime(root)
    service = runtime["p5"].portfolio._service()
    replay: dict[str, Any] = {}
    replay_recent: dict[str, Any] = {}
    for cost in COSTS:
        ext_run = _run_trade_window(
            runtime, service, panel, RECENT_START, EXTENDED_END, cost,
            f"r593_extended_recent_{cost}",
        )
        recent_run = _run_trade_window(
            runtime, service, panel, RECENT_START, ORIGINAL_END, cost,
            f"r593_recent_before_increment_{cost}",
        )
        ext_obs = _curve_observations(ext_run)
        recent_obs = _curve_observations(recent_run)
        ext_curve = R591.R554._curve_returns(ext_run["curve"])
        recent_curve = R591.R554._curve_returns(recent_run["curve"])
        ext_strategy_return = R591.R554._period_return(
            ext_curve, RECENT_START, EXTENDED_END
        )
        recent_strategy_return = R591.R554._period_return(
            recent_curve, RECENT_START, ORIGINAL_END
        )
        replay[cost] = {
            "strategy_return": round(float(ext_strategy_return), 10),
            "max_drawdown": ext_run["stats"].get("max_drawdown"),
            "trade_count": int(ext_run["trade_count"]),
            "returns_observations": ext_obs,
            "trades": _trade_summary(
                ext_run["trades"], INCREMENTAL_START, EXTENDED_END, industry_lookup, ext_obs
            ),
        }
        replay_recent[cost] = {
            "strategy_return": round(float(recent_strategy_return), 10),
            "max_drawdown": recent_run["stats"].get("max_drawdown"),
            "trade_count": int(recent_run["trade_count"]),
            "returns_observations": recent_obs,
            "trades": _trade_summary(
                recent_run["trades"], RECENT_START, ORIGINAL_END, industry_lookup, recent_obs
            ),
        }
        expected = r592["metrics"]["extended_recent"][cost]
        if abs(float(replay[cost]["strategy_return"]) - float(expected["strategy_return"])) > 1e-8:
            raise RuntimeError(
                f"R593 trade replay strategy return mismatch {cost}: "
                f"{replay[cost]['strategy_return']} vs {expected['strategy_return']}"
            )
        if int(replay[cost]["trade_count"]) != int(expected["trade_count"]):
            raise RuntimeError(
                f"R593 trade replay trade count mismatch {cost}: "
                f"{replay[cost]['trade_count']} vs {expected['trade_count']}"
            )
        reference_stats = r578_raw["metrics"]["variants"]["conditional_equal"]["recent"][cost]["stats"]
        reference_total_return = float(reference_stats.get("total_return") or 0.0)
        if abs(float(replay_recent[cost]["strategy_return"]) - reference_total_return) > 1e-4:
            raise RuntimeError(
                f"R593 recent replay strategy return mismatch {cost}: "
                f"{replay_recent[cost]['strategy_return']} vs {reference_total_return}"
            )

    # Attribution rankings and summaries.
    macro_rank = sorted(
        [
            {
                "macro_id": macro_id,
                "status": row["status"],
                "recent_high_ratio": row.get("recent", {}).get("high_ratio"),
                "incremental_high_ratio": row.get("incremental", {}).get("high_ratio"),
                "high_ratio_delta": row.get("high_ratio_delta"),
                "recent_switch_count": row.get("recent", {}).get("switch_count"),
                "incremental_switch_count": row.get("incremental", {}).get("switch_count"),
            }
            for macro_id, row in macro_states.items()
        ],
        key=lambda row: (
            abs(row["high_ratio_delta"] or 0.0),
            row["incremental_switch_count"] or 0,
        ),
        reverse=True,
    )
    factor_rank = sorted(
        [
            {
                "factor_id": factor_id,
                "direction": row["direction"],
                "recent_directional_ic": row["recent"]["directional_ic_mean"],
                "incremental_directional_ic": row["incremental"]["directional_ic_mean"],
                "delta_directional_ic": row["delta_directional_ic"],
                "decay": row["decay"],
                "incremental_n_dates": row["incremental"]["n_dates"],
            }
            for factor_id, row in factor_ic.items()
            if row["delta_directional_ic"] is not None
        ],
        key=lambda row: row["delta_directional_ic"],
    )
    industry_deltas: dict[str, dict[str, float]] = {}
    for cost in COSTS:
        start = replay[cost]["trades"].get("industry_exposure_start") or {}
        end = replay[cost]["trades"].get("industry_exposure_end") or {}
        industries = sorted(set(start) | set(end))
        industry_deltas[cost] = {
            industry: round(end.get(industry, 0.0) - start.get(industry, 0.0), 6)
            for industry in industries
        }
    cost_effect = {}
    for cost in COSTS:
        extended = r592["metrics"]["extended_recent"][cost]
        incremental = r592["metrics"]["incremental_window"][cost]["official_hs300"]
        cost_effect[cost] = {
            "strategy_return": extended["strategy_return"],
            "excess_hs300_total": extended["excess_hs300_total"],
            "excess_hs300_annual": extended["excess_hs300_annual"],
            "excess_sharpe": extended["excess_sharpe"],
            "max_drawdown": extended["max_drawdown"],
            "trade_count": extended["trade_count"],
            "returns_observations": extended["returns_observations"],
            "incremental_official_excess": incremental,
            "replay_turnover": replay[cost]["trades"],
            "recent_replay_turnover": replay_recent[cost]["trades"],
        }
    cost_drag = {
        "incremental_strategy_return_2x_minus_3x": round(
            float(r592["metrics"]["extended_recent"]["2x"]["strategy_return"])
            - float(r592["metrics"]["extended_recent"]["3x"]["strategy_return"]),
            10,
        ),
        "incremental_official_excess_2x_minus_3x": round(
            float(r592["metrics"]["incremental_window"]["2x"]["official_hs300"]["excess_hs300"])
            - float(r592["metrics"]["incremental_window"]["3x"]["official_hs300"]["excess_hs300"]),
            10,
        ),
    }
    receipt = build_standard_validation_receipt(
        {"status": "not_applicable", "reason": "attribution study; no portfolio claim or GBM"},
        {"status": "not_applicable", "reason": "no parameter search; R578/R592 inputs frozen"},
        artifacts=[],
    )
    if not check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)["pass"]:
        raise RuntimeError("R593 standard validation failed")
    known_limits = [
        "R593 is attribution only and does not create a new portfolio return gate or production claim.",
        "R592 is the frozen official-return reference; trade replay is diagnostic and does not replace it.",
        "The membership extension after 2026-11-05 remains non-PIT current_members.json as_of 2026-12-04.",
        "Macro states use date-level macro_daily and training-window median thresholds from R576.",
        "Factor IC decay is descriptive directional rank IC comparison, not a formal FDR gate.",
        "Industry exposure and turnover are derived from replayed trades, which may omit unclosed positions or differ from an execution ledger.",
        "R578/R588/R589/R590/R591/R592, R577A, and R526 files were not modified.",
        "No active version, orders, paper target, leverage, or production enablement is produced.",
    ]
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "conclusion": "diagnostic_only",
        "gate_results": {
            "status": "diagnostic",
            "source_hash_pass": True,
            "replay_matches_r592": True,
            "macro_count": len(R588.MACRO_IDS),
            "factor_count": len(R578.FACTOR_DIRECTIONS),
            "costs": list(COSTS),
            "attribution_summary": {
                "top_macro_changes": macro_rank[:5],
                "top_factor_decays": factor_rank[:5],
            },
        },
        "metrics": {
            "design": scientific_design(),
            "source_r592": {
                "preregistration_sha256": EXPECTED_R592_PREREG,
                "result_sha256": EXPECTED_R592_RESULT,
                "runner_sha256": EXPECTED_R592_RUNNER,
                "official_extended_recent": r592["metrics"]["extended_recent"],
                "official_incremental_window": r592["metrics"]["incremental_window"],
                "benchmark_coverage": r592["metrics"]["benchmark_coverage"],
            },
            "source_r591": {
                "preregistration_sha256": EXPECTED_R591_PREREG,
                "result_sha256": EXPECTED_R591_RESULT,
                "prior_conclusion": r591.get("conclusion"),
                "prior_benchmark_coverage": r591.get("gate_results", {}).get("benchmark_coverage"),
            },
            "macro_states": macro_states,
            "macro_rank": macro_rank,
            "factor_ic": factor_ic,
            "factor_rank": factor_rank,
            "portfolio_trade_replay": {"extended_recent": replay, "recent_before_increment": replay_recent},
            "industry_exposure_delta": industry_deltas,
            "cost_effect": cost_effect,
            "cost_drag": cost_drag,
            "coverage": coverage,
            "membership_extension": membership_evidence,
            "macro_daily_evidence": macro_evidence,
            "standard_validation": receipt,
            "known_limits": known_limits,
            "output_policy": scientific_design()["output_policy"],
        },
        "source_result_hashes": [
            EXPECTED_R592_RESULT,
            sha256(R592_PREREG),
            sha256(R591_RESULT),
            sha256(R591_PREREG),
            sha256(R578_RESULT),
            sha256(R588_RESULT),
            sha256(R577A_RESULT),
            _tree_hash(R591.V3_TIMESERIES),
            _tree_hash(KLINE),
            _tree_hash(KLINE_INDEX),
            sha256(CURRENT_MEMBERS),
        ],
        "formal_evidence": None,
        "known_limits": known_limits,
        "negative_knowledge": [
            "R593 is attribution, not a new portfolio-return test.",
            "The extended recent window remains non-PIT due to current_members.json membership extension.",
            "Factor IC and industry exposure changes are descriptive; they do not prove causality.",
            "R592 remains the official-return reference; trade replay is only a diagnostic decomposition.",
        ],
        "output_policy": scientific_design()["output_policy"],
    }


def render_markdown(payload: dict[str, Any]) -> str:
    metrics = payload["metrics"]
    gates = payload["gate_results"]
    lines = [
        "# R593 R578 extended recent 增量失效归因",
        "",
        "> research_type=`attribution`；只读归因，不产生新的组合收益结论。",
        "",
        "## 结论",
        "",
        f"- conclusion：`{payload['conclusion']}`",
        f"- R592 official extended recent 2x excess：`{metrics['source_r592']['official_extended_recent']['2x']['excess_hs300_annual']}`",
        f"- R592 official incremental 2x excess：`{metrics['source_r592']['official_incremental_window']['2x']['official_hs300']['excess_hs300']}`",
        f"- R592 official incremental 3x excess：`{metrics['source_r592']['official_incremental_window']['3x']['official_hs300']['excess_hs300']}`",
        "",
        "## Macro 变化 Top",
        "",
        "| macro | recent high ratio | incremental high ratio | delta | recent switches | incremental switches |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in gates["attribution_summary"]["top_macro_changes"]:
        lines.append(
            f"| `{row['macro_id']}` | {row['recent_high_ratio']} | {row['incremental_high_ratio']} | "
            f"{row['high_ratio_delta']} | {row['recent_switch_count']} | {row['incremental_switch_count']} |"
        )
    lines += [
        "",
        "## Factor IC 衰减 Top",
        "",
        "| factor | direction | recent directional IC | incremental directional IC | delta | decay |",
        "| --- | --- | ---: | ---: | ---: | ---: |",
    ]
    for row in gates["attribution_summary"]["top_factor_decays"]:
        lines.append(
            f"| `{row['factor_id']}` | {row['direction']} | {row['recent_directional_ic']} | "
            f"{row['incremental_directional_ic']} | {row['delta_directional_ic']} | {row['decay']} |"
        )
    lines += [
        "",
        "## 交易/成本诊断",
        "",
        "| cost | strategy return | excess annual | excess_sharpe | max drawdown | trades | replay entry count | replay turnover annualized |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for cost in COSTS:
        row = metrics["cost_effect"][cost]
        replay = row["replay_turnover"]
        lines.append(
            f"| {cost} | {row['strategy_return']:+.6f} | {row['excess_hs300_annual']:+.6f} | "
            f"{row['excess_sharpe']:.6f} | {row['max_drawdown']} | {row['trade_count']} | "
            f"{replay['entry_count']} | {replay['turnover_annualized']} |"
        )
    lines += [
        "",
        "## 行业暴露变化（增量窗口）",
        "",
        f"- 2x industry exposure delta：`{metrics['industry_exposure_delta']['2x']}`",
        f"- 3x industry exposure delta：`{metrics['industry_exposure_delta']['3x']}`",
        "",
        "## 边界",
        "",
        *[f"- {item}" for item in payload["known_limits"]],
        "",
    ]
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
        operation="r593_incremental_failure_attribution_published",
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
        raise FileExistsError("R593 result already exists")
    payload = run_study(ROOT)
    published = publish_result(payload)
    print(
        json.dumps(
            {
                "research_id": RESEARCH_ID,
                "preregistration_sha256": verify_sidecar(PREREG),
                "result_sha256": published["result_sha256"],
                "ledger_record_id": published["ledger_record_id"],
                "conclusion": payload["conclusion"],
                "top_macro_changes": payload["gate_results"]["attribution_summary"]["top_macro_changes"],
                "top_factor_decays": payload["gate_results"]["attribution_summary"]["top_factor_decays"],
                "cost_effect": {
                    cost: {
                        "strategy_return": payload["metrics"]["cost_effect"][cost]["strategy_return"],
                        "excess_hs300_annual": payload["metrics"]["cost_effect"][cost]["excess_hs300_annual"],
                        "excess_sharpe": payload["metrics"]["cost_effect"][cost]["excess_sharpe"],
                    }
                    for cost in COSTS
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
