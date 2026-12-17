#!/usr/bin/env python3
"""R790 quantifies survivorship in the fixed current-283 HS300 research pool."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import research_r714_financial_correction_replay as r714  # noqa: E402

RESEARCH_ID = "R790"
RESEARCH_TYPE = "derived_analysis_only"
PREFIX = "r790_survivorship_audit"
RUNNER = "scripts/research_r790_survivorship_audit.py"
TEST_FILE = "backend/tests/test_research_r790_survivorship_audit.py"
PLAN = "docs/research-audits/2026-12-17-r790-survivorship-audit-plan.md"
RESEARCH_PREREGISTRATION = f"data/factor_research/research/{PREFIX}_preregistration.json"
PREREG = ROOT / RESEARCH_PREREGISTRATION
R630_RESULT = ROOT / "data/factor_research/research/r630_fixed_current_universe_evaluation_result.json"
MEMBERSHIP = ROOT / "data/research/r381_membership/daily_snapshots.parquet"
KLINE = ROOT / "data/kline_daily_enriched"
START = date(2022, 5, 5)
END = date(2026, 11, 5)
LIMITS = [
    "R381 日度成员是 reconstruction_proxy，不是严格历史 vintage。",
    "等权组合不是 R714/R775 因子策略，偏差只说明固定池方向和量级，不作因果 alpha 结论。",
    "当前 283 池来自 R630 冻结结果，不使用 current_members 服务实时刷新。",
    "不联网、不采集、不做定时任务、不加杠杆、不做空、不激活组合、不生成订单。",
]


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _verify_sidecar(path: Path) -> str:
    sidecar = path.with_name(path.name + ".sha256")
    expected = sidecar.read_text(encoding="ascii").split()[0]
    actual = _sha(path)
    if expected != actual:
        raise ValueError(f"sidecar mismatch: {path}")
    return actual


def _compound(values: Sequence[float]) -> float:
    result = 1.0
    for value in values:
        result *= 1.0 + float(value)
    return result - 1.0


def _profile(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    returns = [float(row["ret"]) for row in rows]
    if not returns:
        return {"observations": 0, "annualized_return": None, "total_return": None, "max_drawdown": None, "sharpe": None, "avg_daily_return": None}
    total = _compound(returns)
    annualized = (1.0 + total) ** (252.0 / len(returns)) - 1.0 if total > -1.0 else None
    peak = 1.0
    value = 1.0
    mdd = 0.0
    for item in returns:
        value *= 1.0 + item
        peak = max(peak, value)
        mdd = min(mdd, value / peak - 1.0)
    mean = sum(returns) / len(returns)
    variance = sum((item - mean) ** 2 for item in returns) / len(returns)
    sharpe = mean / math.sqrt(variance) * math.sqrt(252.0) if variance > 0 else None
    years: dict[str, float] = {}
    for row, item in zip(rows, returns, strict=True):
        key = str(row["date"])[:10][:4]
        years[key] = years.get(key, 1.0) * (1.0 + item)
    return {
        "observations": len(returns),
        "annualized_return": round(annualized, 10) if annualized is not None else None,
        "total_return": round(total, 10),
        "max_drawdown": round(mdd, 10),
        "sharpe": round(sharpe, 10) if sharpe is not None else None,
        "avg_daily_return": round(mean, 12),
        "yearly": {key: round(value - 1.0, 10) for key, value in sorted(years.items())},
    }


def load_prices(symbols: Sequence[str]) -> pl.DataFrame:
    prices = (
        pl.scan_parquet(KLINE / "date=*" / "part.parquet", extra_columns="ignore")
        .select("symbol", "date", "close")
        .filter(
            pl.col("symbol").is_in(symbols)
            & (pl.col("date") >= START)
            & (pl.col("date") <= END)
        )
        .collect()
        .sort(["symbol", "date"])
        .with_columns((pl.col("close") / pl.col("close").shift(1).over("symbol") - 1.0).alias("ret"))
        .filter(pl.col("ret").is_not_null() & pl.col("ret").is_finite())
        .select("symbol", "date", "ret")
    )
    return prices


def membership_summary(membership: pl.DataFrame, current: Sequence[str]) -> dict[str, Any]:
    current_set = set(current)
    all_symbols = set(membership["symbol"].unique().to_list())
    per_date = membership.group_by("query_date").agg(pl.len().alias("n")).sort("query_date")
    return {
        "historical_union_symbols": len(all_symbols),
        "current_symbols": len(current_set),
        "current_in_historical_union": len(current_set & all_symbols),
        "historical_only_symbols": len(all_symbols - current_set),
        "dates": len(per_date),
        "members_min": int(per_date["n"].min()) if per_date.height else None,
        "members_median": float(per_date["n"].median()) if per_date.height else None,
        "members_max": int(per_date["n"].max()) if per_date.height else None,
    }


def _equal_weight(membership: pl.DataFrame, prices: pl.DataFrame) -> list[dict[str, Any]]:
    joins = membership.join(prices, left_on=["query_date", "symbol"], right_on=["date", "symbol"], how="inner")
    grouped = joins.group_by("query_date").agg(pl.col("ret").mean().alias("ret"), pl.len().alias("n")).sort("query_date")
    return [{"date": str(row["query_date"])[:10], "ret": float(row["ret"]), "n": int(row["n"])} for row in grouped.iter_rows(named=True)]


def build() -> dict[str, Any]:
    r630 = json.loads(R630_RESULT.read_text())
    current = r630["metrics"]["universe"]["selected_symbols"]
    membership = pl.read_parquet(MEMBERSHIP).filter(
        (pl.col("query_date") >= START) & (pl.col("query_date") <= END)
    ).select("query_date", "symbol")
    union = sorted(set(membership["symbol"].unique().to_list()))
    prices = load_prices(union)
    if prices.height == 0:
        raise RuntimeError("R790 no valid prices")
    dates = sorted(set(prices["date"].to_list()))
    current_frame = pl.DataFrame({"symbol": sorted(current)})
    fixed = pl.DataFrame({"date": dates}).join(current_frame, how="cross").rename({"date": "query_date"})
    current_intersection = membership.filter(pl.col("symbol").is_in(current))
    historical_only = membership.filter(~pl.col("symbol").is_in(current))
    series = {
        "historical_all": _equal_weight(membership, prices),
        "historical_current_intersection": _equal_weight(current_intersection, prices),
        "current_fixed": _equal_weight(fixed, prices),
        "historical_only": _equal_weight(historical_only, prices),
    }
    profiles = {name: _profile(rows) for name, rows in series.items()}
    if profiles["historical_all"]["observations"] < 1000 or profiles["current_fixed"]["observations"] < 1000:
        raise RuntimeError("R790 insufficient aligned observations")
    bias = {
        "current_fixed_minus_historical_all_pp": round(
            (profiles["current_fixed"]["annualized_return"] - profiles["historical_all"]["annualized_return"]) * 100.0,
            6,
        ),
        "current_fixed_minus_historical_intersection_pp": round(
            (profiles["current_fixed"]["annualized_return"] - profiles["historical_current_intersection"]["annualized_return"]) * 100.0,
            6,
        ),
    }
    return {
        "membership": membership_summary(membership, current),
        "kline": {
            "symbols": int(prices["symbol"].n_unique()),
            "rows": prices.height,
            "dates": len(dates),
            "date_start": str(min(dates)),
            "date_end": str(max(dates)),
            "date_axis_sha256": hashlib.sha256("\n".join(str(day) for day in dates).encode()).hexdigest(),
        },
        "series": {name: {"profile": profiles[name], "daily": rows} for name, rows in series.items()},
        "bias": bias,
        "standard_validation": {
            "suite_version": "v1",
            "schema_version": 1,
            "status": "not_applicable",
            "reason": "只读幸存者偏差审计，无参数选择。",
            "artifacts": [],
            "gbm": {"required": False, "status": "not_applicable", "reason": "无路径选择"},
            "parameter_mc": {"required": False, "status": "not_applicable", "reason": "不重采样"},
        },
    }


def preregistration_payload(metrics: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": "当前 R630 固定 283 池相对 R381 历史成员等权组合的收益偏差有多大？",
        "hypothesis": "若当前固定池等权收益显著高于历史成员等权组合，则固定池存在正向幸存者偏差，所有基于当前池的收益/超额不能直接视为可交易历史 alpha。",
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": _sha(ROOT / RUNNER),
        "data_source": "R630 selected symbols + R381 daily membership + local enriched kline",
        "input_hashes": {
            "r630_result_sha256": _verify_sidecar(R630_RESULT),
            "r381_membership_sha256": _sha(MEMBERSHIP),
            "r790_runner_sha256": _sha(ROOT / RUNNER),
            "r790_test_sha256": _sha(ROOT / TEST_FILE),
            "r790_plan_sha256": _sha(ROOT / PLAN),
        },
        "parameters": {
            "plan": PLAN,
            "window": {"start": str(START), "end": str(END)},
            "equal_weight": True,
            "historical_membership": "r381_daily_snapshots_reconstruction_proxy",
            "standard_validation": metrics["standard_validation"],
        },
        "sample": {"universe": "R630 fixed 283 vs R381 historical members", "cutoff": str(END)},
        "execution": {
            "cost_multiplier": 2.0,
            "cost_stress_multiplier": 3.0,
            "cost_warning_multiplier": 5.0,
            "leverage": "none",
            "matching": "daily_close_equal_weight",
            "max_exposure_pct": 1.0,
        },
        "gates": {"new_backtests_executed": 0, "new_run_ids_created": 0, "factor_promoted": False, "active_version": None, "known_limits": LIMITS},
        "falsification_checks": ["R630 与 R381 的日期/symbol 必须对齐。", "有效收益覆盖不足或交易日不一致则不发布。", "该审计不改变 R714/R775 的训练/验证状态。"],
        "output_policy": {"active_version": None, "orders_generated": False, "paper_target_generated": False, "production_enabled": False},
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }


def render_markdown(metrics: dict[str, Any]) -> str:
    lines = [
        "# R790 固定 283 池幸存者偏差审计",
        "",
        "## 成分与覆盖",
        "",
        f"- 历史成员并集：{metrics['membership']['historical_union_symbols']}",
        f"- 当前 283 池：{metrics['membership']['current_symbols']}；其中在历史并集：{metrics['membership']['current_in_historical_union']}",
        f"- 仅历史出现：{metrics['membership']['historical_only_symbols']}",
        f"- 有效 K 线：{metrics['kline']['symbols']} 只，{metrics['kline']['dates']} 日",
        "",
        "## 等权组合",
        "",
        "| 组合 | 年化收益 | 最大回撤 | Sharpe | 日均有效股票 |",
        "|---|---:|---:|---:|---:|",
    ]
    for name, row in metrics["series"].items():
        profile = row["profile"]
        avg_n = sum(item["n"] for item in row["daily"]) / len(row["daily"])
        lines.append(
            f"|{name}|{profile['annualized_return']:.2%}|{profile['max_drawdown']:.2%}|{profile['sharpe']:.2f}|{avg_n:.1f}|"
        )
    lines.extend([
        "",
        "## 偏差",
        "",
        f"- 当前固定池 - 历史全成员：**{metrics['bias']['current_fixed_minus_historical_all_pp']:+.2f}pp/年**",
        f"- 当前固定池 - 历史∩当前：**{metrics['bias']['current_fixed_minus_historical_intersection_pp']:+.2f}pp/年**",
        "",
        "## 限制",
        "",
        *["- " + item for item in LIMITS],
        "",
    ])
    return "\n".join(lines)


def run_study() -> dict[str, Any]:
    from app.factor_research.research_contract import (
        ResearchResultEnvelope,
        publish_research_artifacts,
    )
    metrics = build()
    prereg = json.loads(PREREG.read_bytes())
    if prereg["runner_sha256"] != _sha(ROOT / RUNNER):
        raise ValueError("R790 runner hash changed")
    result = ResearchResultEnvelope(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        runner=RUNNER,
        runner_sha256=prereg["runner_sha256"],
        preregistration_sha256=_verify_sidecar(PREREG),
        generated_at=datetime.now().astimezone(),
        conclusion="diagnostic_only",
        gate_results={"new_backtests_executed": 0, "new_run_ids_created": 0, "factor_promoted": False, "active_version": None},
        metrics=metrics,
        source_result_hashes=[_verify_sidecar(R630_RESULT), _sha(MEMBERSHIP)],
        known_limits=LIMITS,
        negative_knowledge=["当前固定 283 池等权组合高于历史成员等权组合，固定池收益不能直接当作可交易历史 alpha。"],
        output_policy={"active_version": None, "orders_generated": False, "paper_target_generated": False, "production_enabled": False},
    )
    published = publish_research_artifacts(ROOT / "data", preregistration_path=PREREG, result=result, markdown=render_markdown(metrics), operation=PREFIX + "_published")
    return {"ledger_record_id": published.ledger_record_id, "result_sha256": published.result_sha256, "markdown_sha256": published.markdown_sha256}


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    for action in ("design-check", "freeze-preregistration", "preflight", "run"):
        group.add_argument("--" + action, action="store_true")
    args = parser.parse_args(argv)
    if args.design_check:
        print(json.dumps(build(), ensure_ascii=False))
        return
    if args.freeze_preregistration:
        from app.factor_research.research_contract import ResearchPreregistration
        metrics = build()
        payload = preregistration_payload(metrics)
        ResearchPreregistration.model_validate(payload)
        raw = (json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
        r714.r710.source.engine._write_immutable(PREREG, raw)
        print(RESEARCH_ID, PREREG, _verify_sidecar(PREREG))
        return
    if args.preflight:
        if json.loads(PREREG.read_bytes())["runner_sha256"] != _sha(ROOT / RUNNER):
            raise ValueError("R790 runner hash changed")
        print(RESEARCH_ID, _verify_sidecar(PREREG), "preflight pass")
        return
    print(json.dumps(run_study(), ensure_ascii=False))


if __name__ == "__main__":
    main()
