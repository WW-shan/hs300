#!/usr/bin/env python3
"""R587A: conditional IC screen for market-level v4 conditioners not tested by R576.

Reuses R576's frozen state_frame, conditional_test, pair_gate, and
_threshold_for helpers.  Factors are R576's 13 candidates; macros are the 13
v4 market-level fields deferred by R575 and absent from R576's 27 macros.
Price panel uses R581.build_price_panel + r526 membership + R576 label/window.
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

RESEARCH_ID = "R587A"
RESEARCH_TYPE = "statistical_screen"
RUNNER = "scripts/research_r587a_untested_market_conditioners.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r587a_untested_market_conditioners_preregistration.json"
)
DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r587a_untested_market_conditioners_result.json"
MARKDOWN = RESEARCH / "r587a_untested_market_conditioners_result.md"

V4_ID = "alt_hs300_v4_2026_12_04"
V4_ROOT = DATA / "ext_data" / V4_ID
V4_TIMESERIES = V4_ROOT / "timeseries"
R581_RESULT = RESEARCH / "r581_untested_factor_screen_result.json"
R576_RESULT = RESEARCH / "r576_macro_conditional_ic_result.json"
R584_RESULT = RESEARCH / "r584_financial_turnover_portfolio_result.json"
R585_RESULT = RESEARCH / "r585_m1m2_pair_reconfirmation_result.json"
R586_RESULT = RESEARCH / "r586_r585_six_factor_sleeve_result.json"
R581_RUNNER = ROOT / "scripts" / "research_r581_untested_factor_screen.py"
R576_RUNNER = ROOT / "scripts" / "research_r576_macro_conditional_ic.py"
R585_RUNNER = ROOT / "scripts" / "research_r585_m1m2_pair_reconfirmation.py"
R586_RUNNER = ROOT / "scripts" / "research_r586_r585_six_factor_sleeve.py"
R585_PREREG = RESEARCH / "r585_m1m2_pair_reconfirmation_preregistration.json"

START = date(2022, 5, 5)
TRAIN_END = date(2024, 12, 31)
VALIDATION_START = date(2025, 1, 1)
VALIDATION_END = date(2025, 10, 13)
RECENT_START = date(2025, 10, 14)
END = date(2026, 11, 5)
HORIZON = 5
MINIMUM_CROSS_SECTION = 30
MINIMUM_VALID_DATES = 500
MIN_IC_DIFF = 0.005
MAX_FDR_Q = 0.20
MIN_DATES_PER_STATE = 100
PERMUTATIONS = 1000
SEED = 587001

FACTOR_IDS = (
    "ext_alt_hs300_dividend_yield",
    "ext_alt_hs300_fund_holding_ratio_low",
    "ext_alt_hs300_holder_top10_share_chg_qoq",
    "ext_alt_hs300_holder_top10_share_chg_yoy",
    "ext_alt_hs300_lhb_event_count_20d_low",
    "ext_alt_hs300_lhb_inst_net_buy_ratio_20d",
    "ext_alt_hs300_short_ratio_low",
    "ext_alt_hs300_idio_vol_20d_low",
    "ext_alt_hs300_idio_vol_40d_low",
    "ext_alt_hs300_idio_vol_60d_low",
    "ext_alt_hs300_vol_of_vol_20d_low",
    "ext_alt_hs300_vol_of_vol_60d_low",
    "ext_alt_hs300_cs_spread_60d",
)
MACROS = (
    "bond_mom_20d",
    "bond_tf_mom_20d",
    "credit_spread_5y_low",
    "equity_risk_premium",
    "equity_risk_premium_chg3m",
    "etf_share_chg_1m",
    "etf_share_chg_3m",
    "hs300_turnover_z_ext2017",
    "hs300_turnover_chg_20d_ext2017",
    "margin_safety_chg_20d",
    "top30_amount_share_z",
    "turnover_hhi_z",
    "market_skew_60d_low",
)
EXPECTED_DATA_GAP_WATCHLIST = (
    "margin_safety_chg_20d",
    "top30_amount_share_z",
    "turnover_hhi_z",
)
EXPECTED_COVERAGE_WATCHLIST = (
    "etf_share_chg_1m",
    "etf_share_chg_3m",
    "hs300_turnover_z_ext2017",
    "hs300_turnover_chg_20d_ext2017",
    "market_skew_60d_low",
)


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


R581 = _load_module("research_r581_untested_factor_screen")
R576 = _load_module("research_r576_macro_conditional_ic")
R547 = _load_module("research_r547_incremental_factor_screen")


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
        "r581_result": R581_RESULT,
        "r581_runner": R581_RUNNER,
        "r576_result": R576_RESULT,
        "r576_runner": R576_RUNNER,
        "r584_result": R584_RESULT,
        "r585_result": R585_RESULT,
        "r585_preregistration": R585_PREREG,
        "r585_runner": R585_RUNNER,
        "r586_result": R586_RESULT,
        "r586_runner": R586_RUNNER,
    }


def _input_hashes() -> dict[str, str]:
    hashes = {name: sha256(path) for name, path in _input_paths().items()}
    hashes["v4_dataset"] = _tree_hash(V4_TIMESERIES)
    return hashes


def scientific_design() -> dict[str, Any]:
    return {
        "question": (
            "Do market-level v4 conditioners deferred by R575 and absent from R576's 27 "
            "macros create conditional differences in R576 candidate-factor IC on the "
            "repaired R581 price panel?"
        ),
        "hypothesis": (
            "Some of the 13 untested market-level conditioners separate IC high/low "
            "states with |IC diff| >= 0.005 and BH pair/macro q <= 0.20 on 13 R576 "
            "factors."
        ),
        "research_type": RESEARCH_TYPE,
        "factor_ids": list(FACTOR_IDS),
        "macros": list(MACROS),
        "pair_count": len(FACTOR_IDS) * len(MACROS),
        "data_source": {
            "dataset_id": V4_ID,
            "path": str(V4_ROOT.relative_to(ROOT)),
            "value_column_count": 111,
            "macro_aggregation": "one value per date via first non-null; market-level factors are not stock-specific",
            "price_panel": "R581.build_price_panel + r526 membership join + R576 label/window assignment",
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
            "state_rule": "macro value shifted by one trading session (T-1 availability); training-window median split into low/high",
            "test": "difference of mean daily rank IC between high and low states; deterministic permutation",
            "permutations": PERMUTATIONS,
            "seed": SEED,
            "pair_seed": "sha256(R587A|macro|factor)[:8] + seed",
            "minimum_dates_per_state": MIN_DATES_PER_STATE,
            "minimum_ic_diff": MIN_IC_DIFF,
            "selection_uses_recent": False,
            "multiple_testing": {
                "pair_bh": "BH across all fixed 169 macro x factor pair perm_p values",
                "macro_p": "min(1, 13 * min(pair_p within that macro))",
                "macro_bh": "BH across 13 macro_p values",
            },
            "gate": {
                "coverage_valid_dates_ge_30": 500,
                "median_cross_section_min": 30,
                "n_low_min": MIN_DATES_PER_STATE,
                "n_high_min": MIN_DATES_PER_STATE,
                "abs_ic_diff_min": MIN_IC_DIFF,
                "pair_fdr_q_max": MAX_FDR_Q,
                "macro_fdr_q_max": MAX_FDR_Q,
            },
        },
        "expected_data_gap_watchlist": list(EXPECTED_DATA_GAP_WATCHLIST),
        "expected_coverage_watchlist": list(EXPECTED_COVERAGE_WATCHLIST),
        "trial_family": "r587a_new_market_conditioners_v1",
        "standard_validation": {
            "schema_version": 1,
            "suite_version": "v1",
            "gbm": {"required": False, "status": "not_applicable", "reason": "conditional IC screen produces no portfolio path"},
            "parameter_mc": {"required": False, "status": "not_applicable", "reason": "state definitions and candidate set frozen"},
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
        "data_source": f"project_data_{V4_ID}_with_repaired_r581_price_panel",
        "input_hashes": _input_hashes(),
        "parameters": design,
        "sample": design["windows"],
        "execution": {
            "matching": "not_applicable",
            "cost_multiplier": 1.0,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "gates": design["protocol"],
        "falsification_checks": [
            "only 13 pre-registered v4 macro fields are tested; R576's 27 macros are not re-tested",
            "factor set is exactly R576's 13 candidates; R577A 73 pairs and R578 are not expanded",
            "macro values are date-level first non-null with consistency check",
            "price panel uses R581.build_price_panel + r526 membership + R576 label/window",
            "macro state uses T-1 availability shift and training-window median split",
            "conditional_test uses 1000 IID permutations with fixed per-pair seeds",
            "pair BH is over fixed 169 pairs; macro BH over fixed 13 macros",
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
        raise RuntimeError("R587A runner hash changed")
    for name, expected in _input_hashes().items():
        if prereg["input_hashes"].get(name) != expected:
            raise RuntimeError(f"R587A input changed: {name}")
    if set(prereg["parameters"]["macros"]) != set(MACROS):
        raise RuntimeError("R587A macro set changed")
    if set(prereg["parameters"]["factor_ids"]) != set(FACTOR_IDS):
        raise RuntimeError("R587A factor set changed")
    return prereg_hash


def _load_v4_factor_frame(root: Path) -> pl.DataFrame:
    from app.factor_research.extended_parameter_data import _scan_timeseries_fields

    mapping = {fid: fid.removeprefix("ext_alt_hs300_") for fid in FACTOR_IDS}
    fields = sorted(set(mapping.values()))
    raw = _scan_timeseries_fields(V4_TIMESERIES, fields)
    return raw.rename({field: fid for fid, field in mapping.items()}).select(
        ["symbol", "date", *FACTOR_IDS]
    )


def _load_v4_macro_daily(root: Path) -> tuple[pl.DataFrame, dict[str, Any]]:
    from app.factor_research.extended_parameter_data import _scan_timeseries_fields

    frame = _scan_timeseries_fields(V4_TIMESERIES, list(MACROS))
    aggs: list[pl.Expr] = []
    for m in MACROS:
        aggs.append(pl.col(m).drop_nulls().first().alias(m))
        aggs.append(pl.col(m).drop_nulls().n_unique().alias(f"_{m}_nunique"))
    daily = frame.group_by("date").agg(aggs).sort("date")
    inconsistent = {
        m: int(daily[f"_{m}_nunique"].max() or 0)
        for m in MACROS
        if int(daily[f"_{m}_nunique"].max() or 0) > 1
    }
    if inconsistent:
        raise RuntimeError(f"v4 macro not constant within date: {inconsistent}")
    evidence = {"inconsistent_dates": inconsistent, "v4_rows": frame.height, "v4_dates": int(frame["date"].n_unique())}
    return daily.select(["date", *MACROS]), evidence


def _build_panel(root: Path) -> tuple[pl.DataFrame, dict[str, Any]]:
    membership = R581._load_membership(root)
    prices, price_evidence = R581.build_price_panel(membership)
    factors = _load_v4_factor_frame(root)
    macro_daily, macro_evidence = _load_v4_macro_daily(root)
    panel = (
        prices
        .join(membership, on=["symbol", "date"], how="inner")
        .join(factors, on=["symbol", "date"], how="left")
        .sort(["date", "symbol"])
    )
    panel = R576.add_forward_return_label(panel, horizon=R576.HORIZON, price_column="close")
    panel = R576.assign_research_window(panel, R576._window())
    # align macro daily to price dates so shift(1) uses actual prior trading day
    price_dates = panel.select(pl.col("date").unique().alias("date")).sort("date")
    macro_daily = price_dates.join(macro_daily, on="date", how="left").sort("date")
    panel = panel.join(macro_daily, on="date", how="left")
    return panel, {"price_panel": price_evidence, "macro_daily": macro_evidence}


def _candidate_coverage(panel: pl.DataFrame, factor_id: str) -> dict[str, Any]:
    return R576._candidate_coverage(panel, factor_id)


def _ic_series(panel: pl.DataFrame, factor_id: str, *, window: str) -> pl.DataFrame:
    return R576._ic_series(panel, factor_id, window=window)


def _pair_seed(macro_id: str, factor_id: str) -> int:
    raw = f"{RESEARCH_ID}|{macro_id}|{factor_id}".encode()
    return SEED + int(hashlib.sha256(raw).hexdigest()[:8], 16)


def run_study(root: Path = ROOT) -> dict[str, Any]:
    prereg_hash = _verify_binding(root)
    panel, evidence = _build_panel(root)
    candidate_coverage = {fid: _candidate_coverage(panel, fid) for fid in FACTOR_IDS}
    ic_series = {fid: _ic_series(panel, fid, window="selection") for fid in FACTOR_IDS}
    recent_ic = {fid: _ic_series(panel, fid, window="recent") for fid in FACTOR_IDS}
    macro_states: dict[str, pl.DataFrame] = {}
    macro_gaps: list[dict[str, str]] = []
    macro_daily_coverage: dict[str, dict[str, Any]] = {}
    for macro_id in MACROS:
        valid_dates = panel.group_by("date").agg(pl.col(macro_id).drop_nulls().first().alias("value")).filter(pl.col("value").is_not_null())
        macro_daily_coverage[macro_id] = {
            "valid_dates": int(valid_dates.height),
            "first_valid_date": str(valid_dates["date"].min()) if valid_dates.height else None,
            "last_valid_date": str(valid_dates["date"].max()) if valid_dates.height else None,
            "covers_end": bool(valid_dates.height and valid_dates["date"].max() >= END),
        }
        states = R576.state_frame(panel, macro_id, start=START, train_end=TRAIN_END, minimum_dates=MIN_DATES_PER_STATE)
        if states.is_empty():
            macro_gaps.append({"macro": macro_id, "reason": "training window has insufficient non-null T-1 values"})
            continue
        macro_states[macro_id] = states

    pair_rows: list[dict[str, Any]] = []
    for factor_id in FACTOR_IDS:
        for macro_id in macro_states:
            test = R576.conditional_test(ic_series[factor_id], macro_states[macro_id], minimum_dates=MIN_DATES_PER_STATE, permutations=PERMUTATIONS, seed=_pair_seed(macro_id, factor_id))
            recent = R576.conditional_test(recent_ic[factor_id], macro_states[macro_id], minimum_dates=MIN_DATES_PER_STATE, permutations=0, seed=_pair_seed(macro_id, factor_id))
            pair_rows.append({
                "macro_id": macro_id,
                "factor_id": factor_id,
                **test,
                "recent_n_low": recent["n_low"],
                "recent_n_high": recent["n_high"],
                "recent_mean_ic_low": recent["mean_ic_low"],
                "recent_mean_ic_high": recent["mean_ic_high"],
                "recent_ic_diff": recent["ic_diff"],
            })
    pair_q = stats_v2.bh_fdr_qvalues([row["perm_p"] for row in pair_rows])
    for row, q in zip(pair_rows, pair_q, strict=True):
        row["pair_q"] = q
    macro_p: dict[str, float] = {}
    for macro_id in macro_states:
        ps = [row["perm_p"] for row in pair_rows if row["macro_id"] == macro_id and row["perm_p"] is not None]
        macro_p[macro_id] = min(1.0, len(FACTOR_IDS) * min(ps)) if ps else 1.0
    macro_q_values = stats_v2.bh_fdr_qvalues([macro_p[m] for m in macro_states])
    macro_q = {m: q for m, q in zip(macro_states, macro_q_values, strict=True)}
    for row in pair_rows:
        row["macro_q"] = macro_q.get(row["macro_id"])
    for row in pair_rows:
        coverage = candidate_coverage[row["factor_id"]]
        coverage_ok = int(coverage["valid_dates_ge_30"]) >= MINIMUM_VALID_DATES and float(coverage["median_cross_section"]) >= MINIMUM_CROSS_SECTION
        row["coverage_gate"] = coverage_ok
        row["pass_gate"] = R576.pair_gate(
            n_low=int(row["n_low"]),
            n_high=int(row["n_high"]),
            ic_diff=row["ic_diff"],
            pair_q=row.get("pair_q"),
            macro_q=row.get("macro_q"),
            coverage_ok=coverage_ok,
            valid_dates_ok=coverage_ok,
        )
    finalists = [
        {
            "macro_id": row["macro_id"],
            "factor_id": row["factor_id"],
            "ic_diff": row["ic_diff"],
            "perm_p": row["perm_p"],
            "pair_q": row["pair_q"],
            "macro_q": row["macro_q"],
            "n_low": row["n_low"],
            "n_high": row["n_high"],
            "direction": "high_state_better" if row["ic_diff"] > 0 else "low_state_better",
        }
        for row in pair_rows
        if row["pass_gate"]
    ]
    candidates_payload: dict[str, Any] = {}
    for factor_id in FACTOR_IDS:
        pairs = [row for row in pair_rows if row["factor_id"] == factor_id]
        candidates_payload[factor_id] = {
            "coverage": candidate_coverage[factor_id],
            "ic_series_dates": int(ic_series[factor_id].height),
            "ic_mean": round(float(ic_series[factor_id]["ic"].mean()), 6) if ic_series[factor_id].height else None,
            "pairs": {
                row["macro_id"]: {
                    "threshold": R576._threshold_for(macro_states[row["macro_id"]]),
                    "n_dates": row["n_dates"], "n_low": row["n_low"], "n_high": row["n_high"],
                    "mean_ic_low": row["mean_ic_low"], "mean_ic_high": row["mean_ic_high"],
                    "ic_diff": row["ic_diff"], "perm_p": row["perm_p"],
                    "pair_q": row["pair_q"], "macro_q": row["macro_q"],
                    "pass_gate": row["pass_gate"],
                    "recent": {
                        "n_low": row["recent_n_low"], "n_high": row["recent_n_high"],
                        "mean_ic_low": row["recent_mean_ic_low"],
                        "mean_ic_high": row["recent_mean_ic_high"],
                        "ic_diff": row["recent_ic_diff"],
                    },
                }
                for row in pairs
            },
        }
    macro_summary: dict[str, Any] = {}
    for macro_id in macro_states:
        pairs = [row for row in pair_rows if row["macro_id"] == macro_id]
        best = min((row for row in pairs if row["perm_p"] is not None), key=lambda row: row["perm_p"], default=None)
        macro_summary[macro_id] = {
            "threshold": R576._threshold_for(macro_states[macro_id]),
            "macro_p": round(macro_p[macro_id], 8),
            "macro_q": round(macro_q[macro_id], 8) if macro_q.get(macro_id) is not None else None,
            "best_candidate": best["factor_id"] if best else None,
            "best_pair_p": best["perm_p"] if best else None,
            "passing_pairs": [row["factor_id"] for row in pairs if row["pass_gate"]],
            **macro_daily_coverage[macro_id],
        }
    receipt = build_standard_validation_receipt(
        {"status": "not_applicable", "reason": "Conditional IC screen produces no portfolio path"},
        {"status": "not_applicable", "reason": "State definitions and candidate set frozen"},
        artifacts=[],
    )
    if not check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)["pass"]:
        raise RuntimeError("R587A standard validation failed")
    negative = [
        f"{row['macro_id']} x {row['factor_id']} failed conditional gate (diff={row['ic_diff']}, pair_q={row.get('pair_q')})"
        for row in pair_rows if not row["pass_gate"]
    ]
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "design": scientific_design(),
        "candidates": candidates_payload,
        "macro_summary": macro_summary,
        "finalists": finalists,
        "data_gaps": macro_gaps,
        "pair_count": len(pair_rows),
        "macro_count": len(macro_states),
        "panel_evidence": evidence,
        "standard_validation": receipt,
        "conclusion": "admitted_for_research" if finalists else "rejected",
        "known_limits": [
            "Conditional IC screen is not a portfolio backtest or trading recommendation.",
            "Only candidate coverage and macro non-null dates were inspected before freeze; no conditional IC was computed pre-freeze.",
            "Macro states use one-session T-1 availability shift and training-window median split.",
            "Five-day forward returns overlap; permutation tests state-label association, not Newey-West significance.",
            "Recent diagnostics are disclosure-only and not used for selection.",
            "Factor set reuses R576's 13 candidates; results are not independent OOS from prior IC exposure.",
            "No active version, orders, leverage, or production enablement is produced.",
        ],
        "negative_knowledge": negative,
        "output_policy": scientific_design()["output_policy"],
        "preregistration_sha256": prereg_hash,
    }


def render_markdown(payload: dict[str, Any]) -> str:
    lines = [
        "# R587A 未测市场级 conditioner 条件 IC 筛选", "",
        f"> research_type=`{RESEARCH_TYPE}`；仅统计筛选，不是组合收益。", "",
        "## 结论", "",
        f"- 总研究结论：`{payload['conclusion']}`",
        f"- 配对总数：{payload['pair_count']}；宏观因子数：{payload['macro_count']}；入选交互：{len(payload['finalists'])}", "",
        "## 宏观摘要", "",
        "| macro | 阈值 | macro p | macro q | 最佳候选 | 最佳 p | 入选数 | valid dates | last valid | covers END |",
        "| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | --- | --- |",
    ]
    for macro_id, row in sorted(payload["macro_summary"].items()):
        lines.append(
            f"| `{macro_id}` | {row['threshold']} | {row['macro_p']} | {row['macro_q']} "
            f"| `{row['best_candidate']}` | {row['best_pair_p']} | {len(row['passing_pairs'])} "
            f"| {row['valid_dates']} | {row['last_valid_date']} | {row['covers_end']} |"
        )
    lines += ["", "## 入选交互", ""]
    if payload["finalists"]:
        lines += ["| macro | factor | IC diff(高-低) | p | pair q | macro q | 方向 |", "| --- | --- | ---: | ---: | ---: | ---: | --- |"]
        for item in payload["finalists"]:
            lines.append(
                f"| `{item['macro_id']}` | `{item['factor_id']}` | {item['ic_diff']:+.6f} "
                f"| {item['perm_p']:.6f} | {item['pair_q']:.6f} | {item['macro_q']:.6f} | {item['direction']} |"
            )
    else:
        lines.append("本轮没有条件交互通过 pair 与 macro 双层 BH-FDR 门禁。")
    lines += ["", "## 候选覆盖", "", "| factor | 非空覆盖 | 有效日期(>=30) | 中位横截面 |", "| --- | ---: | ---: | ---: |"]
    for fid, row in sorted(payload["candidates"].items()):
        cov = row["coverage"]
        lines.append(f"| `{fid}` | {cov['factor_non_null_ratio']:.2%} | {cov['valid_dates_ge_30']} | {cov['median_cross_section']} |")
    lines += ["", "## 数据缺口", "", *[f"- {item}" for item in payload["data_gaps"]], "", "## 负知识", "", *[f"- {item}" for item in payload["negative_knowledge"][:50]], "", "## 边界", "", *[f"- {item}" for item in payload["known_limits"]], ""]
    return "\n".join(lines)


def publish_result(payload: dict[str, Any]) -> dict[str, Any]:
    prereg_hash = payload["preregistration_sha256"]
    result = ResearchResultEnvelope.model_validate({
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "runner": RUNNER,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "preregistration_sha256": prereg_hash,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "conclusion": payload["conclusion"],
        "gate_results": {
            "finalists": payload["finalists"],
            "pair_count": payload["pair_count"],
            "macro_count": payload["macro_count"],
            "selection_uses_recent": False,
            "protocol": payload["design"]["protocol"],
        },
        "metrics": {
            "design": payload["design"],
            "candidates": payload["candidates"],
            "macro_summary": payload["macro_summary"],
            "finalists": payload["finalists"],
            "data_gaps": payload["data_gaps"],
            "panel_evidence": payload["panel_evidence"],
            "standard_validation": payload["standard_validation"],
            "known_limits": payload["known_limits"],
            "output_policy": payload["output_policy"],
        },
        "source_result_hashes": [
            sha256(R576_RESULT), sha256(R586_RESULT), sha256(R585_RESULT), sha256(R584_RESULT),
            _tree_hash(V4_TIMESERIES),
        ],
        "formal_evidence": None,
        "known_limits": payload["known_limits"],
        "negative_knowledge": payload["negative_knowledge"],
        "output_policy": payload["output_policy"],
    })
    return publish_research_artifacts(
        DATA,
        preregistration_path=PREREG,
        result=result,
        markdown=render_markdown(payload),
        operation="r587a_untested_market_conditioners_published",
    ).__dict__


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    if args.freeze_preregistration:
        path = freeze_preregistration(ROOT)
        print(json.dumps({"preregistration": str(path.relative_to(ROOT))}))
        return 0
    if args.preflight:
        print(json.dumps(scientific_design(), ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R587A result already exists")
    payload = run_study(ROOT)
    published = publish_result(payload)
    print(json.dumps({
        "research_id": RESEARCH_ID,
        "conclusion": payload["conclusion"],
        "finalists": payload["finalists"],
        "data_gaps": payload["data_gaps"],
        "published_result": str(published.get("result_path")),
        "ledger_record_id": published.get("ledger_record_id"),
    }, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
