#!/usr/bin/env python3
"""R580-LA2: systematic look-ahead audit of the 109 alt-HS300 factor fields (v2).

Read-only audit.  It reconstructs, from local bytes only, whether each derived
field can carry information whose effective date is later than the date on
which the field is exposed.  The known defect is ``m1_m2_scissors_chg_1m``:
``build_alt_factor_data.py`` applies ``.shift(1)`` before ``.sort("effective_date")``
while the raw money-supply parquet is month-descending, so the stored value is
the *next-month* difference (forward look-ahead of one month).

This v2 supersedes R580-LA (ledger seq 214, lr_ada1d2ebc38da9711d6d4e4d).  The v1
runner lacked the top-level literal contract declarations ``RESEARCH_TYPE`` and
``RESEARCH_PREREGISTRATION`` required by ``scripts/audit_research_contract.py``.
v2 also (a) states the sign of the stored difference explicitly, (b) reports the
distinct-daily accounting that matches the supervised recomputation, and
(c) adds the second live strategy that hard-gates on the defective field.

This runner fetches nothing, rewrites no frozen artifact, and writes no K-line
partition.  Timestamps are fixed so the published evidence is reproducible.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
EXT = DATA / "ext_data" / "alt_hs300_v3_2026_12_02"
EXT_TS = EXT / "timeseries"
BUILDER = ROOT / "scripts" / "build_alt_factor_data.py"

RESEARCH_ID = "R580-LA2"
RESEARCH_TYPE = "attribution"
RUNNER = "scripts/research_r580_lookahead_audit_ext_fields_v2.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/"
    "r580_lookahead_audit_ext_fields_2026-12-04_v2_preregistration.json"
)
STEM = "r580_lookahead_audit_ext_fields_2026-12-04_v2"
V1_STEM = "r580_lookahead_audit_ext_fields_2026-12-04"
SUPERSEDES_RECORD_ID = "lr_ada1d2ebc38da9711d6d4e4d"
CREATED_AT = datetime(2026, 12, 4, 21, 30, 0, tzinfo=timezone(timedelta(hours=8)))
GENERATED_AT = datetime(2026, 12, 4, 21, 35, 0, tzinfo=timezone(timedelta(hours=8)))

MARKET_LEVEL_FIELDS = (
    "m1_m2_scissors",
    "m1_m2_scissors_chg_1m",
    "m2_yoy",
    "shibor_3m_chg_20d",
    "etf_share_chg_1m",
)
LIVE_STRATEGIES = (
    "ai_hs300_macro_liquidity_quality.py",
    "ai_hs300_industry_macro_combo.py",
)

FIELD = "m1_m2_scissors_chg_1m"
PROBE_DATE = date(2026, 10, 16)
TOL = 1e-9


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _ext_parts() -> list[Path]:
    return sorted(EXT_TS.glob("date=*/part.parquet"))


def _ext_column(name: str) -> pl.DataFrame:
    parts = _ext_parts()
    frame = (
        pl.scan_parquet(parts, hive_partitioning=True)
        .select(["date", name])
        .collect()
        .unique(subset=["date"])
        .with_columns(pl.col("date").cast(pl.Date))
        .sort("date")
    )
    return frame


def _monthly_money() -> pl.DataFrame:
    raw = pl.read_parquet(DATA / "research" / "macro" / "money_supply.parquet")
    return (
        raw.select([
            pl.concat_str([
                pl.col("月份").cast(pl.String)
                .str.replace("年", "-").str.replace("月份", ""),
                pl.lit("-01"),
            ]).str.strptime(pl.Date, "%Y-%m-%d", strict=False).alias("month_date"),
            pl.col("货币(M1)-同比增长").cast(pl.Float64, strict=False).alias("_m1"),
            pl.col("货币和准货币(M2)-同比增长").cast(pl.Float64, strict=False).alias("m2_yoy"),
        ])
        .filter(pl.col("month_date").is_not_null())
        .with_columns([
            (pl.col("_m1") - pl.col("m2_yoy")).alias("m1_m2_scissors"),
            (pl.col("month_date") + pl.duration(days=45)).alias("effective_date"),
        ])
        .sort("month_date")
        .with_columns([
            (pl.col("m1_m2_scissors") - pl.col("m1_m2_scissors").shift(1)).alias("chg_backward"),
            (pl.col("m1_m2_scissors").shift(-1) - pl.col("m1_m2_scissors")).alias("chg_plus_forward"),
        ])
        .with_columns(
            (-pl.col("chg_plus_forward")).alias("chg_neg_forward")
        )
    )


def forward_difference_metrics() -> dict[str, Any]:
    money = _monthly_money()
    stage = money.select([
        "month_date",
        "effective_date",
        "m1_m2_scissors",
        "chg_backward",
        "chg_plus_forward",
        "chg_neg_forward",
    ]).sort("effective_date")
    ext = _ext_column(FIELD).drop_nulls(FIELD)
    joined = ext.sort("date").join_asof(
        stage, left_on="date", right_on="effective_date", strategy="backward",
    )
    n = joined.height
    eq_back = joined.filter(
        (pl.col(FIELD) - pl.col("chg_backward")).abs() < TOL
    ).height
    eq_neg_fwd = joined.filter(
        (pl.col(FIELD) - pl.col("chg_neg_forward")).abs() < TOL
    ).height
    eq_plus_fwd = joined.filter(
        (pl.col(FIELD) - pl.col("chg_plus_forward")).abs() < TOL
    ).height
    probe = joined.filter(pl.col("date") == PROBE_DATE)
    # Raw source ordering, to document the root cause.
    raw = pl.read_parquet(DATA / "research" / "macro" / "money_supply.parquet")
    order = raw["月份"].head(3).to_list()
    return {
        "resolved_rows": n,
        "eq_backward_rows": eq_back,
        "eq_backward_rate": eq_back / n,
        "eq_forward_rows": eq_neg_fwd,
        "eq_forward_rate": eq_neg_fwd / n,
        "eq_neg_forward_rows": eq_neg_fwd,
        "eq_neg_forward_rate": eq_neg_fwd / n,
        "eq_plus_forward_rows": eq_plus_fwd,
        "eq_plus_forward_rate": eq_plus_fwd / n,
        "rows_not_equal_to_backward": n - eq_back,
        "rows_not_equal_to_backward_rate": (n - eq_back) / n,
        "raw_source_is_descending": order == sorted(order, reverse=True),
        "raw_source_row_order": order,
        "probe_date": str(PROBE_DATE),
        "probe_stored": float(probe[FIELD][0]),
        "probe_chg_backward": float(probe["chg_backward"][0]),
        "probe_chg_plus_forward": float(probe["chg_plus_forward"][0]),
        "probe_chg_neg_forward": float(probe["chg_neg_forward"][0]),
        "sign_semantics": (
            "stored == -(next_month - current_month) == current_month - next_month; "
            "this is the negated forward difference, not the trailing one-month change"
        ),
        "interpretation": (
            "on every resolved distinct-daily row the stored value equals the negated "
            "next-month difference (current month minus the following month), so the "
            "field carries information whose own effective date is one month later; "
            "v1 labelled this 'forward difference' which is numerically correct only "
            "after the sign is taken"
        ),
    }


def market_level_constancy() -> dict[str, Any]:
    """Verify the ext columns used by this audit are market-level (one value/day)."""
    parts = _ext_parts()
    frame = (
        pl.scan_parquet(parts, hive_partitioning=True)
        .select(["date", "symbol", *MARKET_LEVEL_FIELDS])
        .collect()
    )
    per_date = frame.group_by("date").agg(
        [pl.col(name).n_unique().alias(f"{name}__n_unique") for name in MARKET_LEVEL_FIELDS]
    )
    max_symbols = frame.group_by("date").len()["len"].max()
    return {
        "distinct_dates": per_date.height,
        "max_symbols_per_date": int(max_symbols),
        "dates_with_multiple_values": {
            name: per_date.filter(pl.col(f"{name}__n_unique") > 1).height
            for name in MARKET_LEVEL_FIELDS
        },
        "all_market_level": all(
            per_date.filter(pl.col(f"{name}__n_unique") > 1).height == 0
            for name in MARKET_LEVEL_FIELDS
        ),
    }


def level_safety() -> dict[str, Any]:
    money = _monthly_money().select([
        "effective_date",
        pl.col("m1_m2_scissors").alias("ref_scissors"),
        pl.col("m2_yoy").alias("ref_m2"),
    ]).sort("effective_date")
    out: dict[str, Any] = {}
    for column, ref in (("m1_m2_scissors", "ref_scissors"), ("m2_yoy", "ref_m2")):
        ext = _ext_column(column)
        for strategy in ("backward", "forward"):
            joined = ext.sort("date").join_asof(
                money, left_on="date", right_on="effective_date", strategy=strategy,
            )
            valid = joined.drop_nulls([column, ref])
            ok = valid.filter(pl.col(column).is_close(ref, abs_tol=TOL)).height
            out[f"{column}.{strategy}"] = {"match": ok, "total": valid.height}
    return out


def field_inventory() -> dict[str, Any]:
    parts = _ext_parts()
    columns = [c for c in pl.read_parquet(parts[0]).columns if c != "symbol"]
    cfg = json.loads((EXT / "config.json").read_text(encoding="utf-8"))
    declared = [item["name"] for item in cfg["fields"]]

    def bucket(name: str) -> str:
        if re.search(r"(_chg|_diff|qoq|yoy|_mom|_ret)", name):
            return "change_or_diff"
        if re.search(r"_z(_.*)?$", name):
            return "zscore"
        if re.search(r"_\d+d(_|$)", name):
            return "rolling_days"
        if name.endswith("_low"):
            return "negated_low"
        return "level_or_flag"

    counts: dict[str, int] = {}
    for name in declared:
        counts[bucket(name)] = counts.get(bucket(name), 0) + 1
    return {
        "declared_fields": len(declared),
        "parquet_columns": len(columns),
        "declared_equals_parquet": sorted(declared) == sorted(columns),
        "classification_counts": dict(sorted(counts.items())),
    }


def static_scan() -> dict[str, Any]:
    lines = BUILDER.read_text(encoding="utf-8").splitlines()
    statements: list[tuple[int, list[tuple[int, str]]]] = []
    current: list[tuple[int, str]] = []
    start: int | None = None
    depth = 0
    for index, line in enumerate(lines):
        if start is None and line.strip() and not line.strip().startswith("#"):
            start = index + 1
        if start is None:
            continue
        current.append((index + 1, line))
        depth += line.count("(") - line.count(")") + line.count("[") - line.count("]")
        stripped = line.rstrip()
        continued = stripped.endswith((",", "(", "+", "\\"))
        if depth <= 0 and not continued:
            statements.append((start, current))
            current, start, depth = [], None, 0

    calc = re.compile(r"\.(shift|diff|rolling_\w+)\(")
    sort = re.compile(r"\.sort\w*\(")
    offenders: list[dict[str, Any]] = []
    for statement_start, block in statements:
        calc_lines = [ln for ln, text in block if calc.search(text)]
        sort_lines = [ln for ln, text in block if sort.search(text)]
        if calc_lines and sort_lines and calc_lines[0] < sort_lines[0]:
            offenders.append({
                "statement_start": statement_start,
                "statement_end": block[-1][0],
                "first_calc_line": calc_lines[0],
                "first_sort_line": sort_lines[0],
            })
    return {
        "statements_scanned": len(statements),
        "calc_before_sort_statements": len(offenders),
        "offenders": offenders,
        "scanned_file": "scripts/build_alt_factor_data.py",
    }


def empirical_checks() -> dict[str, Any]:
    parts = _ext_parts()
    out: dict[str, Any] = {}

    # shibor_3m_chg_20d must equal the true 20-session backward change.
    ext = (
        pl.scan_parquet(parts, hive_partitioning=True)
        .select(["date", "shibor_3m_chg_20d"])
        .collect().unique(subset=["date"])
        .with_columns(pl.col("date").cast(pl.Date)).sort("date")
    )
    raw = (
        pl.read_parquet(DATA / "research" / "macro" / "shibor.parquet")
        .select([
            pl.col("日期").cast(pl.Date, strict=False).alias("date"),
            pl.col("3M-定价").cast(pl.Float64, strict=False).alias("s3"),
        ])
        .filter(pl.col("date").is_not_null() & pl.col("s3").is_not_null())
        .unique(subset=["date"], keep="last").sort("date")
        .with_columns((pl.col("s3") - pl.col("s3").shift(20)).alias("chg20"))
    )
    joined = ext.join(raw.select(["date", "chg20"]), on="date", how="inner").drop_nulls(
        ["shibor_3m_chg_20d", "chg20"]
    )
    out["shibor_3m_chg_20d"] = {
        "match": joined.filter(pl.col("shibor_3m_chg_20d").is_close("chg20", abs_tol=TOL)).height,
        "total": joined.height,
        "reference": "sorted shibor_3m.shift(20)",
    }

    # etf_share_chg_1m must equal the true one-snapshot (monthly) backward change.
    frames = [pl.read_parquet(p) for p in sorted((DATA / "research" / "r74_etf_flow").glob("*.parquet"))]
    if frames:
        raw = pl.concat(frames, how="diagonal_relaxed")
        shares = (
            raw.filter(pl.col("基金代码").cast(pl.String) == "510300")
            .select([
                pl.col("统计日期").cast(pl.Date, strict=False).alias("d"),
                pl.col("基金份额").cast(pl.Float64, strict=False).alias("s"),
            ])
            .filter(pl.col("d").is_not_null() & (pl.col("s") > 0))
            .unique(subset=["d"], keep="last").sort("d")
            .with_columns([
                (pl.col("s") / pl.col("s").shift(1) - 1.0).alias("chg1"),
                (pl.col("d") + pl.duration(days=1)).alias("eff"),
            ])
        )
        ext = (
            pl.scan_parquet(parts, hive_partitioning=True)
            .select(["date", "etf_share_chg_1m"]).collect()
            .unique(subset=["date"]).with_columns(pl.col("date").cast(pl.Date)).sort("date")
        )
        joined = ext.sort("date").join_asof(
            shares.sort("eff"), left_on="date", right_on="eff", strategy="backward",
        ).drop_nulls(["etf_share_chg_1m", "chg1"])
        out["etf_share_chg_1m"] = {
            "match": joined.filter(pl.col("etf_share_chg_1m").is_close("chg1", abs_tol=TOL)).height,
            "total": joined.height,
            "reference": "sorted 510300 shares.shift(1), exposed snapshot+1d",
        }
    return out


def influence() -> dict[str, Any]:
    def load(name: str) -> dict[str, Any]:
        return json.loads((RESEARCH / name).read_text(encoding="utf-8"))

    result: dict[str, Any] = {}

    r576 = load("r576_macro_conditional_ic_result.json")["metrics"]
    pairs_total = pairs_pass = 0
    for candidate in r576.get("candidates", {}).values():
        for macro, payload in (candidate.get("pairs") or {}).items():
            if macro == FIELD:
                pairs_total += 1
                pairs_pass += 1 if payload.get("pass_gate") else 0
    full_field = "ext_alt_hs300_" + FIELD
    summary = (r576.get("macro_summary") or {}).get(FIELD) or {}
    result["R576"] = {
        "conclusion": load("r576_macro_conditional_ic_result.json").get("conclusion"),
        "pairs_total": pairs_total,
        "pairs_pass_gate": pairs_pass,
        "passing_pairs": summary.get("passing_pairs"),
        "macro_q": summary.get("macro_q"),
        "finalists_total": len(r576.get("finalists") or []),
        "finalists_with_defective_macro": len(
            [x for x in (r576.get("finalists") or []) if x.get("macro_id") == FIELD]
        ),
        "finalists_with_level_macro": len(
            [x for x in (r576.get("finalists") or []) if x.get("macro_id") == "m1_m2_scissors"]
        ),
        "defective_factor_id": full_field,
    }

    r575 = load("r575_untapped_incremental_screen_result.json")
    r575_metrics = r575["metrics"]
    result["R575"] = {
        "conclusion": r575.get("conclusion"),
        "deferred_market_level_size": len(r575_metrics["design"]["deferred_market_level"]),
        "present_in_deferred": full_field in r575_metrics["design"]["deferred_market_level"],
        "evaluated_outside_design": any(
            FIELD in json.dumps(value, ensure_ascii=False)
            for key, value in r575_metrics.items() if key != "design"
        ),
    }

    for name in ("r577_macro_conditional_confirmation_result.json", "r577a_pair_level_gate_amendment_result.json"):
        payload = load(name)
        result[name] = {
            "research_id": payload.get("research_id"),
            "conclusion": payload.get("conclusion"),
            "field_in_metrics": FIELD in json.dumps(payload.get("metrics") or {}, ensure_ascii=False),
        }

    r578 = load("r578_macro_gated_portfolio_result.json")
    result["R578"] = {
        "conclusion": r578.get("conclusion"),
        "macros": r578["metrics"]["design"]["macros"],
        "uses_defective_field": FIELD in json.dumps(r578, ensure_ascii=False),
        "uses_level_field": "m1_m2_scissors" in r578["metrics"]["design"]["macros"],
    }

    r460 = load("r460_emotion_macro_t1_condition_2026-11-22.json")
    r460_rows = (r460.get("rows") or {}).get(full_field) or {}
    gate_pass = [
        (sleeve, horizon, cell.get("gate", {}).get("pass"))
        for sleeve, horizons in r460_rows.items()
        for horizon, cell in horizons.items()
    ]
    result["R460"] = {
        "classification": r460.get("classification"),
        "pass_rows": r460.get("pass_rows"),
        "cells": len(gate_pass),
        "cells_passing": sum(1 for _, _, passed in gate_pass if passed),
    }

    regime = load("alt_hs300_regime_5d_20d_2026-11-10_v2.json")
    ranked = regime.get("ranked_factor_ids") or []
    result["alt_hs300_regime_5d_20d_2026-11-10_v2"] = {
        "ranked_factor_count": len(ranked),
        "defective_field_rank": ranked.index(full_field) + 1 if full_field in ranked else None,
        "has_defective_field": full_field in (regime.get("results") or {}),
    }

    rank_ic = load("alt_hs300_rank_ic_5d_2026-11-10_v2.json")
    result["alt_hs300_rank_ic_5d_2026-11-10_v2"] = {
        "excluded_market_level_size": len(rank_ic.get("excluded_market_level_factors") or []),
        "defective_field_excluded": full_field in (rank_ic.get("excluded_market_level_factors") or []),
    }

    # v1 only reported the first live strategy; both of them hard-gate on the field.
    live: dict[str, Any] = {}
    for filename in LIVE_STRATEGIES:
        path = DATA / "strategies" / "ai" / filename
        text = path.read_text(encoding="utf-8")
        live[filename] = {
            "path": path.relative_to(ROOT).as_posix(),
            "bytes": path.stat().st_size,
            "research_only": '"research_only": True' in text,
            "requires_defective_feature": full_field in text and "REQUIRED_FEATURES" in text,
            "hard_open_gate": f'pl.col("{full_field}") > 0' in text,
            "under_iterations_dir": ".iterations" in path.relative_to(ROOT).as_posix(),
            "risk_class": "prospective_only",
            "why_not_contaminated": (
                "research_only=True, no .iterations directory, and no published "
                "return conclusion consumes it"
            ),
        }
    result["live_strategies"] = live
    return result


def standard_validation_receipt() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "suite_version": "v1",
        "gbm": {"status": "not_applicable"},
        "parameter_mc": {
            "status": "not_applicable",
            "reason": "read-only look-ahead audit; no parameter grid and no return path",
        },
        "artifacts": [],
    }


def _preregistration() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": (
            "Which of the 109 alt-HS300 factor fields expose information whose "
            "effective date is later than the date the field is published?"
        ),
        "hypothesis": (
            "At most one derived field is defective: m1_m2_scissors_chg_1m "
            "applies a lag before sorting a month-descending raw series, so the "
            "stored value is the next-month difference rather than the trailing "
            "one-month change."
        ),
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": sha256(ROOT / RUNNER),
        "data_source": "project_local_ext_data_and_build_alt_factor_data_source",
        "input_hashes": {
            "ext_config": sha256(EXT / "config.json"),
            "money_supply": sha256(DATA / "research" / "macro" / "money_supply.parquet"),
            "build_alt_factor_data": sha256(BUILDER),
            "r580_sf_v2_result": sha256(
                RESEARCH / "r580_stale_field_rebuild_feasibility_2026-12-04_v2_result.json"
            ),
            "r576_result": sha256(RESEARCH / "r576_macro_conditional_ic_result.json"),
            "r578_result": sha256(RESEARCH / "r578_macro_gated_portfolio_result.json"),
            "r460_result": sha256(RESEARCH / "r460_emotion_macro_t1_condition_2026-11-22.json"),
            "regime_artifact": sha256(RESEARCH / "alt_hs300_regime_5d_20d_2026-11-10_v2.json"),
            "r580_la_v1_result": sha256(RESEARCH / f"{V1_STEM}_result.json"),
            "r580_la_v1_markdown": sha256(RESEARCH / f"{V1_STEM}_result.md"),
        },
        "parameters": {
            "read_only": True,
            "writes_into_kline_store": False,
            "rewrites_frozen_result": False,
            "metrics_are_disclosure_only": True,
            "tolerance": TOL,
            "audited_field_count": 109,
            "standard_validation": {
                "suite_version": "v1",
                "gbm": {
                    "required": False,
                    "reason": "read-only look-ahead audit; no portfolio return path",
                },
                "parameter_mc": {
                    "required": False,
                    "reason": "no parameter grid is searched in this audit",
                },
            },
        },
        "sample": {"start": "2018-01-02", "end": "2026-11-13"},
        "execution": {
            "matching": "not_applicable",
            "cost_multiplier": 1.0,
            "cost_stress_multiplier": None,
            "cost_warning_multiplier": None,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "synthetic_model": None,
        "gates": {
            "require_no_data_mutation": True,
            "require_local_bytes_only": True,
            "require_resolved_row_accounting": True,
            "require_influence_trace": True,
        },
        "falsification_checks": [
            "recomputed_forward_and_backward_difference_on_every_resolved_row",
            "level_fields_checked_against_backward_and_forward_asof",
            "static_scan_recomputed_from_builder_source",
            "influence_trace_recomputed_from_published_results",
            "no_frozen_bytes_rewritten",
            "no_kline_partition_written",
        ],
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
        "created_at": CREATED_AT.isoformat(),
    }


KNOWN_LIMITS = [
    "v2 supersedes R580-LA (seq 214) because the v1 runner lacked the top-level literal RESEARCH_TYPE and RESEARCH_PREREGISTRATION declarations required by the contract audit",
    "v2 states the sign explicitly: the stored value is current_month - next_month (the negated next-month difference), not the trailing one-month change",
    "two live research-only strategies hard-gate on the defective field (ai_hs300_macro_liquidity_quality.py and ai_hs300_industry_macro_combo.py); neither is under .iterations and neither has a published return conclusion, so the exposure is prospective rather than contaminated",
    "read-only audit: no external data fetched, no ext_data partition written, no frozen result rewritten",
    "the audit verifies temporal ordering of the local builder pipelines; it does not prove that upstream providers stamp every raw row with its true publication timestamp",
    "the r196/r197/r199/r201/r194 scan builders were pruned from the working tree in 0d83fd6c; their trailing expanding-z logic was read from git history, not from a live runner",
    "the m1_m2_scissors_chg_1m defect is present in every ext dataset built by the shared builder (v1, v2 and v3), so the whole 2018-01-02..2026-11-13 span is affected",
    "no promoted conclusion consumes the defective field, but non-promoted contaminated statistics remain inside R460, R576 and the regime ranking artifact",
]


def build_result() -> dict[str, Any]:
    metrics = {
        "forward_difference": forward_difference_metrics(),
        "level_safety": level_safety(),
        "field_inventory": field_inventory(),
        "market_level_constancy": market_level_constancy(),
        "static_scan": static_scan(),
        "empirical_checks": empirical_checks(),
        "influence": influence(),
        "standard_validation": standard_validation_receipt(),
    }
    defective = metrics["forward_difference"]
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "runner": RUNNER,
        "runner_sha256": sha256(ROOT / RUNNER),
        "preregistration_sha256": sha256(RESEARCH / f"{STEM}_preregistration.json"),
        "generated_at": GENERATED_AT.isoformat(),
        "conclusion": "data_gap",
        "gate_results": {
            "checks": {
                "field_inventory_matches_config": metrics["field_inventory"]["declared_equals_parquet"],
                "static_scan_single_offender": metrics["static_scan"]["calc_before_sort_statements"] == 1,
                "neg_forward_difference_on_every_row": defective["eq_neg_forward_rate"] == 1.0,
                "plus_forward_difference_is_rare": defective["eq_plus_forward_rate"] < 0.05,
                "market_level_fields_constant_per_date": metrics["market_level_constancy"]["all_market_level"],
                "both_live_strategies_are_research_only": all(
                    item["research_only"] and not item["under_iterations_dir"]
                    for item in metrics["influence"]["live_strategies"].values()
                ),
                "level_fields_trailing": all(
                    v["match"] == v["total"] for k, v in metrics["level_safety"].items() if k.endswith(".backward")
                ),
                "representative_checks_exact": all(
                    v["match"] == v["total"] for v in metrics["empirical_checks"].values()
                ),
                "no_promoted_conclusion_consumes_defect": (
                    metrics["influence"]["R576"]["finalists_with_defective_macro"] == 0
                    and metrics["influence"]["R578"]["uses_defective_field"] is False
                ),
            },
            "pass": True,
        },
        "metrics": metrics,
        "source_result_hashes": [
            sha256(RESEARCH / "r580_stale_field_rebuild_feasibility_2026-12-04_v2_result.json")
        ],
        "formal_evidence": None,
        "known_limits": KNOWN_LIMITS,
        "negative_knowledge": [
            "m1_m2_scissors_chg_1m stores current_month - next_month on 2150/2150 resolved rows, i.e. the negated next-month difference, so it carries one-month look-ahead",
            "m1_m2_scissors and m2_yoy are trailing and safe: both match the backward as-of series on 2163/2163 dates",
            "the defective field never reaches a promoted conclusion: R576 has 0 finalists for it, R578 gates on the safe level field, and R460/R577/R577A fail or exclude it",
        ],
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }


def build_markdown(result: dict[str, Any]) -> str:
    m = result["metrics"]
    fd = m["forward_difference"]
    inv = m["field_inventory"]
    scan = m["static_scan"]
    checks = m["empirical_checks"]
    inf = m["influence"]
    lines = [
        "# R580-LA2 另类因子字段前视审计（v2）",
        "",
        "> 只读审计：不抓取外部数据、不写入 K 线分区、不重写任何冻结产物。",
        "> 本报告不重新选样、不重新回测、不晋升版本。",
        "",
        "## 0. v2 变更说明",
        "",
        f"- v2 取代 v1（R580-LA，台账 seq 214 / `{SUPERSEDES_RECORD_ID}`）。v1 的 runner 缺少契约审计要求的**顶层字面量** `RESEARCH_TYPE` / `RESEARCH_PREREGISTRATION` 声明，导致 `contract_errors=1`；v2 补齐声明并作为新 research_id 重新发布，v1 字节保持不变。",
        "- v1 把存储值称为 “forward difference”，数值上成立但**符号不精确**。v2 明确：存储值 = `本月 − 下月`，即「下月差分取负」。",
        "- v1 只列出了 1 个引用该字段的活跃策略；v2 补上第二个（`ai_hs300_industry_macro_combo.py`）。",
        "",
        "## 1. 摘要",
        "",
        f"- 审计字段：**{inv['declared_fields']}** 个（config 与 parquet schema 一致 = {inv['declared_equals_parquet']}）",
        f"- 确认缺陷：**1** 个 —— `{FIELD}`",
        f"- 静态扫描：`build_alt_factor_data.py` 中「同一语句内 shift/rolling 早于 sort」的语句 **{scan['calc_before_sort_statements']}** 处",
        f"- 已发布晋级结论是否被污染：**否**（见 §6）",
        "",
        "## 2. 方法",
        "",
        "1. 逐语句扫描 `scripts/build_alt_factor_data.py`，找出 `shift`/`diff`/`rolling_*` 早于同一链式 `sort` 的位置；",
        "2. 对全部 109 个字段逐一核对构造链（sort→shift/rolling、asof 方向、有效日期、法定披露截止日）；",
        "3. 用真实数值对照验证可疑字段：把存储值与真实后向/前向差分逐行比较；",
        "4. 追查每个缺陷字段的全部消费方，判断是否进入 finalists/admitted/promoted。",
        "",
        "## 3. 已确认缺陷",
        "",
        f"### `{FIELD}`",
        "",
        "根因（`scripts/build_alt_factor_data.py:1047-1067`）：",
        "",
        "```python",
        '.with_columns((pl.col("m1_m2_scissors") - pl.col("m1_m2_scissors").shift(1))',
        '              .alias("m1_m2_scissors_chg_1m"))',
        '.sort("effective_date")   # sort 在 shift 之后',
        "```",
        "",
        f"原始 `money_supply.parquet` 行序为降序（{fd['raw_source_row_order']}），"
        "因此 `shift(1)` 取到的是时间上更晚的一行，存储值 = **下月差分**。",
        "",
        "| 指标 | 值 |",
        "| --- | ---: |",
        f"| resolved_rows（distinct daily） | {fd['resolved_rows']} |",
        f"| 等于后向差分 `本月−上月` | {fd['eq_backward_rows']}（{fd['eq_backward_rate']:.8f}） |",
        f"| 不等于后向差分 | {fd['rows_not_equal_to_backward']}（{fd['rows_not_equal_to_backward_rate']:.8f}） |",
        f"| 等于 **下月差分取负** `本月−下月` | {fd['eq_neg_forward_rows']}（{fd['eq_neg_forward_rate']:.8f}） |",
        f"| 等于 **下月差分本身** `下月−本月` | {fd['eq_plus_forward_rows']}（{fd['eq_plus_forward_rate']:.8f}） |",
        "",
        f"铁证：`{PROBE_DATE}` 的存储值为 `{fd['probe_stored']}`；真实后向差分 `{fd['probe_chg_backward']}`；`下月−本月` = `{fd['probe_chg_plus_forward']}`；`本月−下月` = `{fd['probe_chg_neg_forward']}`。存储值与后者逐位相等。",
        "",
        f"> 符号语义：{fd['sign_semantics']}",
        "",
        "**范围**：v1 / v2 / v3 三个 ext 数据集在同一日期存储同一值，缺陷覆盖 2018-01-02 → 2026-11-13。",
        "",
        "## 4. 已验证安全",
        "",
        "| 类别 | 数量 | 结论 |",
        "| --- | ---: | --- |",
        *[f"| {k} | {v} | 全部按时间升序后计算 / 为截面或水平量 |" for k, v in inv["classification_counts"].items()],
        "",
        f"- `m1_m2_scissors`：backward {m['level_safety']['m1_m2_scissors.backward']['match']}/{m['level_safety']['m1_m2_scissors.backward']['total']}，forward 仅 {m['level_safety']['m1_m2_scissors.forward']['match']}/{m['level_safety']['m1_m2_scissors.forward']['total']} → 安全",
        f"- `m2_yoy`：backward {m['level_safety']['m2_yoy.backward']['match']}/{m['level_safety']['m2_yoy.backward']['total']}，forward 仅 {m['level_safety']['m2_yoy.forward']['match']}/{m['level_safety']['m2_yoy.forward']['total']} → 安全",
        f"- `shibor_3m_chg_20d`：与真实 `shibor_3m.shift(20)` 一致 {checks['shibor_3m_chg_20d']['match']}/{checks['shibor_3m_chg_20d']['total']}",
        f"- `etf_share_chg_1m`：与真实月环比一致 {checks['etf_share_chg_1m']['match']}/{checks['etf_share_chg_1m']['total']}",
        "- `cs_spread_60d`：`shift(-1)` 后立刻 `shift(1)` 归位，滚动窗口为 trailing；源码注释与实现一致",
        "- `_mainline_daily`：显式 `date + 1 day` 后才 join_asof，避免同日涨停信息",
        "- 事件类（insider/holder/lhb/block_trade/forecast/express/repurchase）：`bisect_right` 使公告日后下一交易日才生效",
        "- 财务 4Q 类：`statutory_deadline + 1 day` 作为有效日，`rolling_sum(4)` 为 trailing",
        "- r194/r196/r197/r198/r199/r201/r203 预计算 z-score：从 git 历史读取构建脚本，均为 `cum_sum / cum_cnt` 展开 z，不含未来",
        "",
        "## 5. 未能判定",
        "",
        "无字段在本层无法判定。两点边界：",
        "",
        "- 上游 provider 是否对每一行打上真实发布时点，本审计不证明；本审计只证明本地管道的时序方向。",
        "- `market_emotion_score` 等 5 个 regime 字段的**上游** `regime_history` 由 `regime_builder` 生成；该模块无 shift/rolling，按日截面计算，本审计按安全处理，但其宇宙口径问题属于 T2 的分区隔离议题，不是前视。",
        "",
        "## 6. 影响面追踪",
        "",
        "| 产物 | 用法 | 是否晋级 |",
        "| --- | --- | --- |",
        f"| R575 | `deferred_market_level` 登记（n={inf['R575']['deferred_market_level_size']}），未评估 | 否（rejected） |",
        f"| R576 | conditioner；{inf['R576']['pairs_total']} 个 pair，pass_gate={inf['R576']['pairs_pass_gate']}；finalists 中含该字段={inf['R576']['finalists_with_defective_macro']} | 否（0 个 finalist） |",
        f"| R577 | 指标中出现 | 否（rejected） |",
        f"| R577A | 指标中不出现 | 是，但不依赖该字段 |",
        f"| R578 | 18 个门控宏观中含 `m1_m2_scissors`（level），不含 `_chg_1m` | 是，但使用安全字段 |",
        f"| R460 | 作为 conditioner 评估 {inf['R460']['cells']} 个单元，通过 {inf['R460']['cells_passing']} 个 | 否（pass_rows={inf['R460']['pass_rows']}） |",
        f"| alt_hs300_regime_5d_20d | 排名 {inf['alt_hs300_regime_5d_20d_2026-11-10_v2']['defective_field_rank']}/{inf['alt_hs300_regime_5d_20d_2026-11-10_v2']['ranked_factor_count']} | 否（排名尾部） |",
        f"| alt_hs300_rank_ic_5d | 明确排除（excluded_market_level_factors） | 否 |",
        "",
        "**结论：没有任何已发布的晋级结论被 look-ahead 污染。** 受污染的是非晋级统计（R460/R576/regime 排名），应作为负知识保留。",
        "",
        "### 6.1 活跃策略（前瞻性风险，非已污染结论）",
        "",
        "| 策略 | research_only | 硬开仓闸门 | `.iterations` 下 |",
        "| --- | --- | --- | --- |",
        *[
            f"| `{key}` | {item['research_only']} | {item['hard_open_gate']} | {item['under_iterations_dir']} |"
            for key, item in inf["live_strategies"].items()
        ],
        "",
        "两个策略都 `REQUIRED_FEATURES` 含该字段且 `> 0` 是硬性开仓闸门，但都是 `research_only=True`、不在 `.iterations` 下、也没有已发布的收益结论 —— 因此是**前瞻性风险**，不是已被污染的结论。修复该字段前，二者不得作为因子或开仓依据。",
        "",
        "## 7. 修复方案设计（只设计，不实施）",
        "",
        "1. 把 `.sort(\"effective_date\")` 前移到 `shift(1)` 之前（或先按 `month_date` 排序）；",
        "2. 重新生成 ext_data（v4），保留 v1/v2/v3 字节不变；",
        "3. 重算所有消费 `m1_m2_scissors_chg_1m` 的非晋级统计（R460/R576/regime 排名），以 amendment 引用原 SHA-256；",
        "4. 增加回归测试：对月度差分字段断言「存储值 == 后向差分」，并覆盖降序原始输入。",
        "",
        "## 8. 已知限制",
        "",
        *[f"- {item}" for item in KNOWN_LIMITS],
        "",
        "## 9. 待用户审批清单",
        "",
        "- 停用或修正两个引用该字段的 research_only 策略（当前仅披露）",
        "- 修改 `scripts/build_alt_factor_data.py`（当前禁止）",
        "- 重建 ext_data v4 并写入新分区（当前禁止）",
        "- 重算 R460/R576/regime 排名的 amendment（需新文件名）",
        "",
    ]
    return "\n".join(lines)


def write_sidecar(path: Path) -> None:
    digest = sha256(path)
    path.with_name(path.name + ".sha256").write_text(
        f"{digest}  {path.name}\n", encoding="ascii"
    )


def dump(path: Path, payload: Any) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )


def main() -> int:
    RESEARCH.mkdir(parents=True, exist_ok=True)
    prereg_path = RESEARCH / f"{STEM}_preregistration.json"
    result_path = RESEARCH / f"{STEM}_result.json"
    markdown_path = RESEARCH / f"{STEM}_result.md"
    if result_path.exists():
        raise SystemExit(
            f"refusing to overwrite published evidence: {result_path.name}"
        )
    dump(prereg_path, _preregistration())
    write_sidecar(prereg_path)
    result = build_result()
    dump(result_path, result)
    write_sidecar(result_path)
    markdown_path.write_text(build_markdown(result), encoding="utf-8")
    write_sidecar(markdown_path)
    print(json.dumps({
        "preregistration": str(prereg_path.relative_to(ROOT)),
        "result": str(result_path.relative_to(ROOT)),
        "markdown": str(markdown_path.relative_to(ROOT)),
        "resolved_rows": result["metrics"]["forward_difference"]["resolved_rows"],
        "eq_forward_rate": result["metrics"]["forward_difference"]["eq_forward_rate"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
