#!/usr/bin/env python3
"""R800 HS300 reconstitution event screen with R797 historical-member prices restored."""

from __future__ import annotations

import argparse
import bisect
import hashlib
import json
import math
import statistics
import sys
from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from itertools import pairwise
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
)

RESEARCH_ID = "R800"
RESEARCH_TYPE = "statistical_screen"
PREFIX = "r800_index_reconstitution_event_screen_full"
RUNNER = "scripts/research_r800_index_reconstitution_event_screen_full.py"
TEST_FILE = "backend/tests/test_research_r800_index_reconstitution_event_screen_full.py"
PLAN = "docs/research-audits/2026-12-19-r800-index-reconstitution-event-screen-full-plan.md"
PREREG = ROOT / f"data/factor_research/research/{PREFIX}_preregistration.json"
MEMBERSHIP = ROOT / "data/research/r381_membership/daily_snapshots.parquet"
KLINE_DIR = ROOT / "data/kline_daily_enriched"
R714_RESULT = ROOT / "data/factor_research/research/r714_financial_correction_replay_result.json"
R793_RESULT = (
    ROOT / "data/factor_research/research/r793_index_reconstitution_event_screen_result.json"
)
SUPPLEMENT = ROOT / "data/research/r797_membership_price_supplement/part.parquet"
SUPPLEMENT_MANIFEST = ROOT / "data/research/r797_membership_price_supplement/manifest.json"
START = date(2022, 5, 5)
END = date(2026, 11, 5)
HORIZONS = (5, 10, 20)
PRIMARY_HORIZON = 20
MIN_EVENT_COUNT = 20
MIN_BENCHMARK_SYMBOLS = 30
LIMITS = [
    "R381 daily_snapshots 是 reconstruction_proxy，不是严格历史 vintage 或官方实时公告；事件研究不能称为严格 PIT 或可交易 alpha。",
    "事件按相邻日度快照集合差识别，事件日只用于下一交易日开盘；未确认交易所正式纳入/剔除公告日。",
    "价格来自本地 kline_daily_enriched 与 R797 历史成员价格补齐（§1.7，用户批准）的并集；补齐段为腾讯 hfq 锚定的 qfq 等价口径，与项目 adj_factor 管道口径可能略有差异。",
    "补齐符号（R797 中出现的 160 只历史成员）在整个窗口统一使用补齐序列（符号级优先），避免与 enriched 的复权锚点混用；其余符号仍用本地 enriched。",
    "结果只做 statistical_screen；没有组合净值、交易成本、滑点、杠杆、做空、订单、纸面目标或 active 版本。",
    "同日多个事件按事件日均值聚合；事件窗口可能重叠，t 值只是描述性近似，不构成独立显著性。",
    "R800 只用补齐后价格重开 R793 的覆盖受限检验；R793 原始结果字节不变，本结果不改变 R714 对照、R775/R794 候选状态和任何既有 frozen 结果。",
]


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _verify_sidecar(path: Path) -> str:
    expected = path.with_name(path.name + ".sha256").read_text(encoding="ascii").split()[0]
    actual = _sha(path)
    if expected != actual:
        raise ValueError(f"sidecar mismatch: {path}")
    return actual


def _hash_if_sidecar(path: Path) -> str:
    sidecar = path.with_name(path.name + ".sha256")
    return _verify_sidecar(path) if sidecar.is_file() else _sha(path)


def _load_snapshots(path: Path = MEMBERSHIP) -> dict[date, set[str]]:
    raw = pl.read_parquet(path)
    required = {"query_date", "symbol"}
    if missing := required - set(raw.columns):
        raise ValueError(f"R381 membership missing columns: {sorted(missing)}")
    rows = raw.select("query_date", "symbol").with_columns(
        pl.col("query_date").cast(pl.Date),
        pl.col("symbol").cast(pl.Utf8),
    )
    if rows.select(["query_date", "symbol"]).is_duplicated().any():
        raise ValueError("R381 membership contains duplicate query_date/symbol rows")
    if rows.filter(pl.col("symbol").is_null() | (pl.col("symbol") == "")).height:
        raise ValueError("R381 membership contains empty symbol")
    grouped = rows.group_by("query_date").agg(pl.col("symbol"))
    snapshots = {query_date: set(symbols) for query_date, symbols in grouped.iter_rows()}
    if not snapshots:
        raise ValueError("R381 membership has no snapshots")
    return snapshots


def _load_union_symbols(
    snapshots: Mapping[date, set[str]], start: date = START, end: date = END
) -> set[str]:
    return set().union(*(symbols for day, symbols in snapshots.items() if start <= day <= end))


def _derive_events(
    snapshots: Mapping[date, set[str]],
    start: date = START,
    end: date = END,
) -> list[dict[str, Any]]:
    dates = sorted(snapshots)
    if len(dates) < 2:
        raise ValueError("at least two membership snapshots are required")
    events: list[dict[str, Any]] = []
    for previous_date, current_date in pairwise(dates):
        if current_date < start or current_date > end:
            continue
        previous = snapshots[previous_date]
        current = snapshots[current_date]
        additions = sorted(current - previous)
        removals = sorted(previous - current)
        for symbol in additions:
            events.append(
                {
                    "event_date": current_date,
                    "event_type": "addition",
                    "symbol": symbol,
                    "previous_members": tuple(sorted(previous)),
                }
            )
        for symbol in removals:
            events.append(
                {
                    "event_date": current_date,
                    "event_type": "removal",
                    "symbol": symbol,
                    "previous_members": tuple(sorted(previous)),
                }
            )
    identities = [(row["event_date"], row["symbol"], row["event_type"]) for row in events]
    if len(identities) != len(set(identities)):
        raise ValueError("duplicate reconstitution event identity")
    return events


def _clean_price_frame(frame: pl.DataFrame) -> pl.DataFrame:
    return (
        frame.select("date", "symbol", "open")
        .with_columns(pl.col("date").cast(pl.Date), pl.col("symbol").cast(pl.Utf8))
        .filter(pl.col("open").is_not_null() & pl.col("open").is_finite() & (pl.col("open") > 0))
    )


def _load_prices(symbols: set[str], start: date = START, end: date = END) -> pl.DataFrame:
    pattern = str(KLINE_DIR / "date=*" / "*.parquet")
    enriched = _clean_price_frame(
        pl.scan_parquet(pattern, extra_columns="ignore")
        .filter(
            (pl.col("date") >= pl.lit(start))
            & (pl.col("date") <= pl.lit(end))
            & pl.col("symbol").is_in(sorted(symbols))
        )
        .select("date", "symbol", "open")
        .collect()
    )
    if not SUPPLEMENT.is_file():
        raise FileNotFoundError(f"R797 membership price supplement missing: {SUPPLEMENT}")
    supplement = _clean_price_frame(
        pl.scan_parquet(str(SUPPLEMENT))
        .filter(
            (pl.col("date") >= pl.lit(start))
            & (pl.col("date") <= pl.lit(end))
            & pl.col("symbol").is_in(sorted(symbols))
        )
        .select("date", "symbol", "open")
        .collect()
    )
    # Symbol-level precedence: the supplement is a qfq-equivalent series anchored at
    # 2026-11-05, while enriched is anchored at its own latest date. Mixing anchors
    # inside one window would produce a spurious level shift, so a symbol present in
    # the supplement uses that series for the whole [start, end] window.
    supplement_symbols = sorted(set(supplement["symbol"].unique().to_list()))
    if supplement_symbols:
        enriched = enriched.filter(~pl.col("symbol").is_in(supplement_symbols))
    prices = pl.concat([enriched, supplement], how="vertical").sort(["date", "symbol"])
    if prices.select(["date", "symbol"]).is_duplicated().any():
        raise ValueError("merged local price panel contains duplicate date/symbol rows")
    return prices


def _price_maps(prices: pl.DataFrame) -> tuple[list[date], dict[tuple[str, date], float]]:
    calendar = sorted(prices["date"].unique().to_list())
    lookup = {
        (str(symbol), day): float(open_price)
        for day, symbol, open_price in prices.select("date", "symbol", "open").iter_rows()
    }
    return calendar, lookup


def _open_return(
    lookup: Mapping[tuple[str, date], float],
    symbol: str,
    entry_date: date,
    exit_date: date,
) -> float | None:
    entry = lookup.get((symbol, entry_date))
    exit_ = lookup.get((symbol, exit_date))
    if entry is None or exit_ is None or entry <= 0 or exit_ <= 0:
        return None
    value = exit_ / entry - 1.0
    return value if math.isfinite(value) else None


def _event_study(
    events: Sequence[Mapping[str, Any]],
    prices: pl.DataFrame,
    horizons: Sequence[int] = HORIZONS,
    min_benchmark_symbols: int = MIN_BENCHMARK_SYMBOLS,
) -> list[dict[str, Any]]:
    if not events:
        raise ValueError("event study requires events")
    calendar, lookup = _price_maps(prices)
    if len(calendar) < 2:
        raise ValueError("event study requires at least two trading sessions")
    rows: list[dict[str, Any]] = []
    for event in events:
        event_date = event["event_date"]
        symbol = str(event["symbol"])
        event_type = str(event["event_type"])
        previous_members = [str(item) for item in event["previous_members"]]
        entry_index = bisect.bisect_right(calendar, event_date)
        for horizon in horizons:
            exit_index = entry_index + int(horizon)
            base = {
                "event_date": str(event_date),
                "event_type": event_type,
                "symbol": symbol,
                "horizon": int(horizon),
            }
            if entry_index >= len(calendar) or exit_index >= len(calendar):
                rows.append({**base, "status": "calendar_insufficient"})
                continue
            entry_date = calendar[entry_index]
            exit_date = calendar[exit_index]
            stock_return = _open_return(lookup, symbol, entry_date, exit_date)
            if stock_return is None:
                rows.append({**base, "status": "stock_price_missing"})
                continue
            benchmark_returns = [
                result
                for peer in previous_members
                if peer != symbol
                for result in [_open_return(lookup, peer, entry_date, exit_date)]
                if result is not None
            ]
            if len(benchmark_returns) < min_benchmark_symbols:
                rows.append(
                    {
                        **base,
                        "status": "benchmark_insufficient",
                        "benchmark_n": len(benchmark_returns),
                    }
                )
                continue
            benchmark_return = statistics.fmean(benchmark_returns)
            rows.append(
                {
                    **base,
                    "status": "ok",
                    "entry_date": str(entry_date),
                    "exit_date": str(exit_date),
                    "stock_return": round(stock_return, 12),
                    "benchmark_return": round(benchmark_return, 12),
                    "abnormal_return": round(stock_return - benchmark_return, 12),
                    "benchmark_n": len(benchmark_returns),
                }
            )
    return rows


def _describe(values: Sequence[float]) -> dict[str, Any]:
    if not values:
        return {
            "n": 0,
            "mean": None,
            "median": None,
            "std": None,
            "t_stat": None,
            "positive_share": None,
            "p05": None,
            "p95": None,
        }
    ordered = sorted(float(value) for value in values)
    count = len(ordered)
    mean = statistics.fmean(ordered)
    std = statistics.stdev(ordered) if count > 1 else 0.0
    t_stat = mean / (std / math.sqrt(count)) if std > 0 else None

    def quantile(q: float) -> float:
        return ordered[min(count - 1, max(0, round(q * (count - 1))))]

    return {
        "n": count,
        "mean": round(mean, 12),
        "median": round(statistics.median(ordered), 12),
        "std": round(std, 12),
        "t_stat": round(t_stat, 10) if t_stat is not None else None,
        "positive_share": round(sum(value > 0 for value in ordered) / count, 10),
        "p05": round(quantile(0.05), 12),
        "p95": round(quantile(0.95), 12),
    }


def _summarize(event_rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    output: dict[str, Any] = {}
    for event_type in ("addition", "removal"):
        output[event_type] = {}
        for horizon in HORIZONS:
            selected = [
                row
                for row in event_rows
                if row["event_type"] == event_type and row["horizon"] == horizon
            ]
            valid = [row for row in selected if row["status"] == "ok"]
            event_values = [float(row["abnormal_return"]) for row in valid]
            by_date: dict[str, list[float]] = {}
            for row in valid:
                by_date.setdefault(str(row["event_date"]), []).append(float(row["abnormal_return"]))
            date_values = [statistics.fmean(values) for _, values in sorted(by_date.items())]
            output[event_type][str(horizon)] = {
                "event_level": _describe(event_values),
                "event_date_cluster": _describe(date_values),
                "event_dates": len(by_date),
                "invalid_status_counts": dict(
                    sorted(
                        Counter(row["status"] for row in selected if row["status"] != "ok").items()
                    )
                ),
                "event_count_total": len(selected),
            }
    return output


def _coverage(
    events: Sequence[Mapping[str, Any]], prices: pl.DataFrame, symbols: set[str]
) -> dict[str, Any]:
    covered = set(prices["symbol"].unique().to_list())
    event_types = Counter(str(event["event_type"]) for event in events)
    return {
        "membership_union_symbols": len(symbols),
        "price_symbols": len(covered),
        "missing_price_symbols": sorted(symbols - covered),
        "event_rows_by_type": dict(sorted(event_types.items())),
        "event_dates": len({event["event_date"] for event in events}),
        "price_dates": len(prices["date"].unique()),
        "price_rows": prices.height,
    }


def design_metrics() -> dict[str, Any]:
    snapshots = _load_snapshots()
    symbols = _load_union_symbols(snapshots)
    events = _derive_events(snapshots)
    prices = _load_prices(symbols)
    event_counts = Counter(str(event["event_type"]) for event in events)
    if any(event_counts[event_type] < MIN_EVENT_COUNT for event_type in ("addition", "removal")):
        raise ValueError(f"R800 event count too small: {dict(event_counts)}")
    return {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "cutoff": str(END),
        "event_counts": dict(sorted(event_counts.items())),
        "event_dates": len({event["event_date"] for event in events}),
        "coverage": _coverage(events, prices, symbols),
        "primary_horizon": PRIMARY_HORIZON,
        "horizons": list(HORIZONS),
        "standard_validation": {
            "suite_version": "v1",
            "schema_version": 1,
            "status": "not_applicable",
            "reason": "event study statistical screen, no parameter selection or portfolio backtest",
            "artifacts": [],
            "gbm": {"required": False, "status": "not_applicable", "reason": "no path selection"},
            "parameter_mc": {
                "required": False,
                "status": "not_applicable",
                "reason": "no resampling",
            },
        },
    }


def preregistration_payload(metrics: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": "HS300 历史成分快照的纳入与剔除转点之后，5/10/20 日相对历史成员等权基准是否表现出可区分的事件收益？",
        "hypothesis": "若存在指数纳入需求效应，纳入事件后异常收益偏高、剔除事件后偏低；方向不一致或事件日聚类不显著时只保留为混合/描述性结果。",
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": _sha(ROOT / RUNNER),
        "data_source": "local R381 reconstruction_proxy membership snapshots + kline_daily_enriched union R797 membership price supplement through 2026-11-05",
        "input_hashes": {
            "r381_membership_sha256": _sha(MEMBERSHIP),
            "r714_result_sha256": _verify_sidecar(R714_RESULT),
            "r793_result_sha256": _verify_sidecar(R793_RESULT),
            "r797_supplement_sha256": _hash_if_sidecar(SUPPLEMENT),
            "r797_manifest_sha256": _hash_if_sidecar(SUPPLEMENT_MANIFEST),
            "r800_runner_sha256": _sha(ROOT / RUNNER),
            "r800_test_sha256": _sha(ROOT / TEST_FILE),
            "r800_plan_sha256": _sha(ROOT / PLAN),
        },
        "parameters": {
            "plan": PLAN,
            "start": str(START),
            "end": str(END),
            "horizons": list(HORIZONS),
            "primary_horizon": PRIMARY_HORIZON,
            "entry": "open_t_plus_1",
            "exit": "open_after_h_sessions",
            "benchmark": "equal_weight_previous_members_excluding_event_symbol",
            "minimum_benchmark_symbols": MIN_BENCHMARK_SYMBOLS,
            "event_aggregation": "same_date_mean_then_event_date_distribution",
            "event_counts": metrics["event_counts"],
            "coverage": metrics["coverage"],
            "standard_validation": metrics["standard_validation"],
        },
        "sample": {
            "universe": "R381 historical membership union (reconstruction_proxy)",
            "cutoff": str(END),
            "strict_pit_claim": False,
            "reconstruction_proxy": True,
            "survivorship_bias": "historical union reduces but does not eliminate membership vintage uncertainty",
        },
        "execution": {
            "cost_multiplier": 1.0,
            "cost_stress_multiplier": 1.0,
            "cost_warning_multiplier": 1.0,
            "leverage": "none",
            "matching": "none_statistical_open_to_open",
            "max_exposure_pct": 1.0,
        },
        "gates": {
            "statistical_screen_only": True,
            "portfolio_backtest_executed": False,
            "orders_generated": False,
            "factor_promoted": False,
            "active_version": None,
            "known_limits": LIMITS,
        },
        "falsification_checks": [
            "相邻 membership 快照的集合差必须唯一且可复现；重复 event/symbol/type 即停止。",
            "事件日之后的下一交易会话才可进入；entry/exit 缺失不得前值填充。",
            "每个事件的基准成员数至少 30，且必须先排除事件股票本身。",
            "事件日均值和事件级明细必须分别报告，不能把同日股票当作独立试验。",
            "任何结果都只能是 statistical_screen，不得生成订单、纸面目标或 active 版本。",
        ],
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }


def _preflight() -> None:
    if not PREREG.is_file():
        raise FileNotFoundError(PREREG)
    prereg = ResearchPreregistration.model_validate_json(PREREG.read_bytes())
    _verify_sidecar(PREREG)
    if prereg.runner_sha256 != _sha(ROOT / RUNNER):
        raise ValueError("R800 runner hash changed")
    for key, path in {
        "r381_membership_sha256": MEMBERSHIP,
        "r714_result_sha256": R714_RESULT,
        "r793_result_sha256": R793_RESULT,
        "r797_supplement_sha256": SUPPLEMENT,
        "r797_manifest_sha256": SUPPLEMENT_MANIFEST,
        "r800_runner_sha256": ROOT / RUNNER,
        "r800_test_sha256": ROOT / TEST_FILE,
        "r800_plan_sha256": ROOT / PLAN,
    }.items():
        if key not in prereg.input_hashes or _hash_if_sidecar(path) != prereg.input_hashes[key]:
            raise ValueError(f"R800 input hash mismatch: {key}")


def execute() -> dict[str, Any]:
    snapshots = _load_snapshots()
    symbols = _load_union_symbols(snapshots)
    events = _derive_events(snapshots)
    prices = _load_prices(symbols)
    rows = _event_study(events, prices)
    summaries = _summarize(rows)
    primary = {
        event_type: summaries[event_type][str(PRIMARY_HORIZON)]["event_date_cluster"]
        for event_type in ("addition", "removal")
    }
    add_mean = primary["addition"]["mean"]
    remove_mean = primary["removal"]["mean"]
    directional = (
        add_mean is not None and remove_mean is not None and add_mean > 0 and remove_mean < 0
    )
    return {
        "design": design_metrics(),
        "coverage": _coverage(events, prices, symbols),
        "event_study": summaries,
        "primary_horizon": PRIMARY_HORIZON,
        "primary_event_date_cluster": primary,
        "directional_consistency": directional,
        "screen_status": "directional_evidence_descriptive"
        if directional
        else "mixed_or_insufficient",
        "event_rows": rows,
        "standard_validation": design_metrics()["standard_validation"],
    }


def render_markdown(metrics: Mapping[str, Any]) -> str:
    def fmt(value: Any, precision: int) -> str:
        return f"{value:.{precision}f}" if value is not None else "unknown"

    lines = [
        "# R800 HS300 历史成分重组事件统计筛选（R797 价格补齐后重开）",
        "",
        "**研究类型：statistical_screen；R381 是 reconstruction_proxy；不是组合回测、严格 PIT 或可交易 alpha。**",
        "",
        f"- 事件：{metrics['design']['event_counts']}；事件日 {metrics['design']['event_dates']}",
        f"- 主口径：H={metrics['primary_horizon']} 日，下一交易日开盘进入；事件日均值分布",
        f"- 方向一致性：{metrics['directional_consistency']}（{metrics['screen_status']}）",
        "",
        "## 事件日聚类结果",
        "",
        "| 事件 | H | 有效事件 | 事件日 | 异常收益均值 | 中位数 | t | 正收益比例 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for event_type in ("addition", "removal"):
        for horizon in HORIZONS:
            item = metrics["event_study"][event_type][str(horizon)]
            stats = item["event_date_cluster"]
            lines.append(
                f"|{event_type}|{horizon}|{stats['n']}|{item['event_dates']}|{fmt(stats['mean'], 6)}|{fmt(stats['median'], 6)}|{fmt(stats['t_stat'], 3)}|{fmt(stats['positive_share'], 3)}|"
            )
    lines.extend(
        [
            "",
            "## 限制",
            "",
            *["- " + item for item in LIMITS],
            "",
            "## 处置",
            "",
            "保留为统计筛选证据；若方向证据需要进一步研究，必须另立同条件正式历史组合预注册。",
        ]
    )
    return "\n".join(lines)


def run_study() -> dict[str, Any]:
    _preflight()
    metrics = execute()
    prereg = json.loads(PREREG.read_bytes())
    result = ResearchResultEnvelope(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        runner=RUNNER,
        runner_sha256=prereg["runner_sha256"],
        preregistration_sha256=_verify_sidecar(PREREG),
        generated_at=datetime.now().astimezone(),
        conclusion="diagnostic_only",
        gate_results={
            "statistical_screen_only": True,
            "portfolio_backtest_executed": False,
            "orders_generated": False,
            "factor_promoted": False,
            "active_version": None,
            "new_backtests_executed": 0,
            "new_run_ids_created": 0,
        },
        metrics=metrics,
        source_result_hashes=[_verify_sidecar(R714_RESULT), _sha(MEMBERSHIP)],
        known_limits=LIMITS,
        negative_knowledge=[
            "R800 只检验事件后的相对收益统计；不证明指数纳入/剔除信息的可交易性或前向 alpha。"
        ],
        output_policy={
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    )
    published = publish_research_artifacts(
        ROOT / "data",
        preregistration_path=PREREG,
        result=result,
        markdown=render_markdown(metrics),
        operation=PREFIX + "_published",
    )
    return {
        "ledger_record_id": published.ledger_record_id,
        "result_sha256": published.result_sha256,
        "markdown_sha256": published.markdown_sha256,
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    for action in ("design-check", "freeze-preregistration", "preflight", "run"):
        group.add_argument("--" + action, action="store_true")
    args = parser.parse_args(argv)
    if args.design_check:
        print(json.dumps(design_metrics(), ensure_ascii=False))
        return
    if args.freeze_preregistration:
        metrics = design_metrics()
        payload = preregistration_payload(metrics)
        ResearchPreregistration.model_validate(payload)
        raw = (json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
        if PREREG.exists():
            raise FileExistsError(PREREG)
        PREREG.write_bytes(raw)
        PREREG.with_name(PREREG.name + ".sha256").write_text(
            f"{_sha(PREREG)}  {PREREG.name}\n", encoding="ascii"
        )
        print(RESEARCH_ID, PREREG, _sha(PREREG))
        return
    if args.preflight:
        _preflight()
        print(RESEARCH_ID, _verify_sidecar(PREREG), "preflight pass")
        return
    print(json.dumps(run_study(), ensure_ascii=False))


if __name__ == "__main__":
    main()
