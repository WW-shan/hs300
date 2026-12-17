#!/usr/bin/env python3
"""R799 simulation-readiness stress audit for the frozen R714/R775/R794 full 2x trades.

Derived statistics only: re-derives the frozen full/2x trades by deterministic
replay (curve and trade hash verified), then measures capacity/ADV
participation, limit-up/down executability, suspension gaps, ST names,
turnover and equal-weight concentration on local historical data.
"""

from __future__ import annotations

import argparse
import bisect
import hashlib
import json
import math
import sys
from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import research_r578_macro_gated_portfolio as r578  # noqa: E402
import research_r714_financial_correction_replay as r714  # noqa: E402
import research_r794_r775_asset_turnover_blend as r794  # noqa: E402

RESEARCH_ID = "R799"
RESEARCH_TYPE = "derived_analysis_only"
PREFIX = "r799_simulation_stress_audit"
RUNNER = "scripts/research_r799_simulation_stress_audit.py"
TEST_FILE = "backend/tests/test_research_r799_simulation_stress_audit.py"
PLAN = "docs/research-audits/2026-12-19-r799-simulation-stress-audit-plan.md"
RESEARCH_PREREGISTRATION = f"data/factor_research/research/{PREFIX}_preregistration.json"
PREREG = ROOT / RESEARCH_PREREGISTRATION

R714_RESULT = ROOT / "data/factor_research/research/r714_financial_correction_replay_result.json"
R775_RESULT = ROOT / "data/factor_research/research/r775_r769_r768_blend_result.json"
R794_RESULT = ROOT / "data/factor_research/research/r794_r775_asset_turnover_blend_result.json"
KLINE_DIR = ROOT / "data/kline_daily_enriched"
INSTRUMENTS = ROOT / "data/instruments/instruments.parquet"
INDUSTRY = ROOT / "data/research/r381_pit_industry/industry_history.parquet"

WINDOW = "full"
COST = "2x"
INITIAL_CAPITAL = 1_000_000.0
CAPITAL_MULTIPLES = (1.0, 10.0, 50.0, 100.0)
PARTICIPATION_THRESHOLDS = (0.01, 0.05, 0.10)
ADV_DAYS = 20
MAX_POSITIONS = 10
INDUSTRY_CAP = 3
LIMIT_TOLERANCE = 0.002

VARIANTS = {
    "r714_control": "static13_cq",
    "r775_candidate": "static13_cq_r769_r768_equal_blend",
    "r794_candidate": "r775_plus_asset_turnover_ttm_high_w0p05",
}
LIMITS = [
    "只读回放 R714/R775/R794 full 2x 的冻结成交，不做新参数选择、不新增候选、不改变训练/验证状态。",
    "固定 R630 的 283 只当期成员；历史 2018–2025 Kline 仅覆盖约 283 只，仍有幸存者偏差。",
    "容量用交易日成交额（amount）的 20 日均值近似 ADV；未建模盘口深度、冲击成本、部分成交或参与率限制后的路径变化。",
    "涨跌停按开盘价相对前收与板块涨跌幅近似，ST 名称取 2026-12-07 快照名称而非逐日 PIT 名称。",
    "停牌按交易日历中缺失 bar 统计；一次性停牌、复牌首日、临停和集合竞价细节未建模。",
    "集中度以等权持仓与当期行业映射近似；R714 实际仓位与现金路径以冻结曲线为准。",
    "仅做派生统计，不改变 R714 对照、R775/R794 候选状态或 active_version=null。",
]


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _verify_sidecar(path: Path) -> str:
    expected = path.with_name(path.name + ".sha256").read_text(encoding="ascii").split()[0]
    actual = _sha(path)
    if expected != actual:
        raise ValueError(f"sidecar mismatch: {path}")
    return actual


def _source_row(path: Path, variant: str) -> dict[str, Any]:
    result = json.loads(path.read_bytes())
    for row in result["metrics"]["runs"]:
        if row["variant"] == variant and row["window"] == WINDOW and row["cost"] == COST:
            return row
    raise ValueError(f"missing {WINDOW}/{COST} source row: {variant}")


def _pctl(values: Sequence[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(float(value) for value in values)
    index = min(len(ordered) - 1, max(0, math.floor(q * (len(ordered) - 1))))
    return round(ordered[index], 10)


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _limit_ratio(symbol: str, name: str | None) -> float:
    """Board-level daily price limit; ST only tightens the 10% main-board limit."""
    code = str(symbol).split(".")[0]
    if code.startswith(("300", "301", "688", "689")):
        base = 0.20
    elif code.startswith(("8", "4")):
        base = 0.30
    else:
        base = 0.10
    if "ST" in str(name or "").upper() and base == 0.10:
        return 0.05
    return base


def _adv20(
    lookup: Mapping[str, tuple[list[str], list[float]]],
    symbol: str,
    day: str,
) -> float | None:
    item = lookup.get(symbol)
    if not item:
        return None
    days, amounts = item
    index = bisect.bisect_right(days, day)
    window = [
        value for value in amounts[max(0, index - ADV_DAYS) : index] if _finite(value) is not None
    ]
    if not window:
        return None
    return sum(float(value) for value in window) / len(window)


def participation_metrics(
    trades: Sequence[Mapping[str, Any]],
    adv_lookup: Mapping[str, tuple[list[str], list[float]]],
    *,
    base_capital: float = INITIAL_CAPITAL,
    multiples: Sequence[float] = CAPITAL_MULTIPLES,
    thresholds: Sequence[float] = PARTICIPATION_THRESHOLDS,
) -> dict[str, Any]:
    """Participation = entry notional / trailing 20-day mean amount."""
    values = []
    missing = 0
    for trade in trades:
        adv = _adv20(adv_lookup, str(trade.get("symbol")), str(trade.get("entry_date")))
        value = _finite(trade.get("entry_value"))
        if adv is None or adv <= 0 or value is None:
            missing += 1
            continue
        values.append(value / adv)
    rows = {}
    for multiple in multiples:
        scaled = [value * float(multiple) for value in values]
        key = f"{round(multiple)}x"
        rows[key] = {
            "capital": round(base_capital * float(multiple), 2),
            "median": _pctl(scaled, 0.50),
            "p95": _pctl(scaled, 0.95),
            "max": _pctl(scaled, 1.0),
            "counts_over": {
                f"{threshold:.0%}": sum(value > threshold for value in scaled)
                for threshold in thresholds
            },
        }
    return {
        "assumption": "entry_value / trailing 20 trading-day mean amount",
        "base_capital": base_capital,
        "trade_count": len(trades),
        "adv_available": len(values),
        "adv_missing": missing,
        "median": _pctl(values, 0.50),
        "p95": _pctl(values, 0.95),
        "max": _pctl(values, 1.0),
        "by_capital_multiple": rows,
    }


def limit_metrics(
    trades: Sequence[Mapping[str, Any]],
    kline_lookup: Mapping[tuple[str, str], Mapping[str, Any]],
    prev_raw_close: Mapping[tuple[str, str], float],
    name_lookup: Mapping[str, str],
) -> dict[str, Any]:
    """Approximate open-at-limit and limit-day counts for entries/exits."""
    entry_limit_up_days = entry_open_at_limit_up = 0
    exit_limit_down_days = exit_open_at_limit_down = 0
    entry_checked = exit_checked = 0
    blocked_exit_days = 0
    st_trades = 0
    for trade in trades:
        symbol = str(trade.get("symbol"))
        name = name_lookup.get(symbol) or str(trade.get("name") or "")
        limit = _limit_ratio(symbol, name)
        if "ST" in str(name).upper():
            st_trades += 1
        blocked_exit_days += int(trade.get("blocked_exit_days") or 0)

        entry_day = str(trade.get("entry_date"))
        row = kline_lookup.get((symbol, entry_day))
        previous = prev_raw_close.get((symbol, entry_day))
        if row is not None:
            entry_checked += 1
            if int(row.get("consecutive_limit_ups") or 0) > 0:
                entry_limit_up_days += 1
            if previous:
                raw_open = float(row["open"]) * float(row["raw_close"]) / float(row["close"])
                if raw_open / previous >= (1.0 + limit) - LIMIT_TOLERANCE:
                    entry_open_at_limit_up += 1

        exit_day = str(trade.get("exit_date"))
        row = kline_lookup.get((symbol, exit_day))
        previous = prev_raw_close.get((symbol, exit_day))
        if row is not None:
            exit_checked += 1
            if int(row.get("consecutive_limit_downs") or 0) > 0:
                exit_limit_down_days += 1
            if previous:
                raw_open = float(row["open"]) * float(row["raw_close"]) / float(row["close"])
                if raw_open / previous <= (1.0 - limit) + LIMIT_TOLERANCE:
                    exit_open_at_limit_down += 1

    return {
        "trade_count": len(trades),
        "entry_checked": entry_checked,
        "exit_checked": exit_checked,
        "entry_limit_up_days": entry_limit_up_days,
        "entry_open_at_limit_up": entry_open_at_limit_up,
        "exit_limit_down_days": exit_limit_down_days,
        "exit_open_at_limit_down": exit_open_at_limit_down,
        "sum_blocked_exit_days": blocked_exit_days,
        "st_trade_count": st_trades,
        "note": "limit match uses board limit and snapshot name; ST names are not point-in-time",
    }


def suspension_metrics(
    trades: Sequence[Mapping[str, Any]],
    market_dates: Sequence[str],
    symbol_dates: Mapping[str, set[str]],
) -> dict[str, Any]:
    """Count missing bars inside each trade's holding window on market days."""
    affected = 0
    total_missing = 0
    worst = 0
    for trade in trades:
        symbol = str(trade.get("symbol"))
        entry = str(trade.get("entry_date"))
        exit_ = str(trade.get("exit_date"))
        if exit_ < entry:
            continue
        start = bisect.bisect_left(market_dates, entry)
        stop = bisect.bisect_right(market_dates, exit_)
        expected = market_dates[start:stop]
        have = symbol_dates.get(symbol, set())
        missing = sum(1 for day in expected if day not in have)
        if missing:
            affected += 1
            total_missing += missing
            worst = max(worst, missing)
    return {
        "trade_count": len(trades),
        "trades_with_missing_bar": affected,
        "total_missing_symbol_days": total_missing,
        "max_missing_days_one_trade": worst,
        "market_days": len(market_dates),
    }


def turnover_metrics(
    trades: Sequence[Mapping[str, Any]],
    window_start: str,
    window_end: str,
) -> dict[str, Any]:
    start = date.fromisoformat(window_start)
    end = date.fromisoformat(window_end)
    years = max((end - start).days / 365.25, 1e-9)
    durations = [
        float(trade["duration"]) for trade in trades if _finite(trade.get("duration")) is not None
    ]
    return {
        "trade_count": len(trades),
        "window_start": window_start,
        "window_end": window_end,
        "window_years": round(years, 4),
        "trades_per_year": round(len(trades) / years, 4),
        "avg_holding_days": round(sum(durations) / len(durations), 2) if durations else None,
        "median_holding_days": _pctl(durations, 0.50),
    }


def _industry_at(
    industry_lookup: Mapping[str, tuple[list[str], list[str]]],
    symbol: str,
    day: str,
) -> str | None:
    item = industry_lookup.get(symbol)
    if not item:
        return None
    dates, values = item
    index = bisect.bisect_right(dates, day) - 1
    if index < 0:
        return None
    return values[index]


def concentration_metrics(
    trades: Sequence[Mapping[str, Any]],
    market_dates: Sequence[str],
    industry_lookup: Mapping[str, tuple[list[str], list[str]]],
    *,
    max_positions: int = MAX_POSITIONS,
) -> dict[str, Any]:
    """Equal-weight daily holdings approximations from replayed trades."""
    daily: dict[str, set[str]] = defaultdict(set)
    for trade in trades:
        symbol = str(trade.get("symbol"))
        entry = str(trade.get("entry_date"))
        exit_ = str(trade.get("exit_date"))
        start = bisect.bisect_left(market_dates, entry)
        stop = bisect.bisect_left(market_dates, exit_)
        for day in market_dates[start:stop]:
            daily[day].add(symbol)
    if not daily:
        return {"days": 0, "assumed_max_single_weight": round(1.0 / max_positions, 6)}
    counts = [len(symbols) for symbols in daily.values()]
    max_single_weight = max(1.0 / count for count in counts)
    hhi_values = []
    industry_names: set[str] = set()
    missing_industry = 0
    for day, symbols in daily.items():
        industries = []
        for symbol in symbols:
            industry = _industry_at(industry_lookup, symbol, day)
            if industry is None:
                missing_industry += 1
            else:
                industries.append(industry)
                industry_names.add(industry)
        if industries:
            n = len(industries)
            share: dict[str, int] = defaultdict(int)
            for name in industries:
                share[name] += 1
            hhi_values.append(sum((count / n) ** 2 for count in share.values()))
    return {
        "days": len(daily),
        "avg_positions": round(sum(counts) / len(counts), 2),
        "min_positions": min(counts),
        "max_positions_observed": max(counts),
        "assumed_max_single_weight": round(1.0 / max_positions, 6),
        "observed_max_single_weight": round(max_single_weight, 6),
        "industry_hhi_avg": round(sum(hhi_values) / len(hhi_values), 6) if hhi_values else None,
        "industry_hhi_max": round(max(hhi_values), 6) if hhi_values else None,
        "industry_names": len(industry_names),
        "missing_industry_symbol_days": missing_industry,
    }


def _replay(
    loaded: Mapping[str, Any],
    score_field: str,
    label: str,
    expected: Mapping[str, Any],
) -> dict[str, Any]:
    r578.MAX_POSITIONS, r578.INDUSTRY_CAP = MAX_POSITIONS, INDUSTRY_CAP
    start, end = r714.r710.runtime.OUTER_WINDOWS[WINDOW]
    run = r578._run_window(
        loaded["runtime_fixed"],
        loaded["service"],
        loaded["prepared_by_window"][WINDOW],
        score_field=score_field,
        sizing="equal",
        start=start,
        end=end,
        cost_label=COST,
        label=label,
    )
    curve = list(run["curve"])
    trades = list(run["trades"])
    curve_sha = r714.r710.runtime.canonical_sha256(curve)
    trades_sha = r714.r710.runtime.canonical_sha256(trades)
    if curve_sha != expected["curve_sha256"] or trades_sha != expected["trades_sha256"]:
        raise RuntimeError(f"R799 replay hash mismatch: {label}")
    return {
        "trades": trades,
        "curve": curve,
        "curve_sha256": curve_sha,
        "trades_sha256": trades_sha,
    }


def _load_market() -> tuple[pl.DataFrame, pl.DataFrame]:
    kline = (
        pl.scan_parquet(str(KLINE_DIR / "*/part.parquet"))
        .select(
            "symbol",
            "date",
            "open",
            "close",
            "raw_close",
            "volume",
            "amount",
            "consecutive_limit_ups",
            "consecutive_limit_downs",
        )
        .with_columns(pl.col("date").cast(pl.Date))
        .collect()
    )
    instruments = pl.read_parquet(INSTRUMENTS).select(["symbol", "name"])
    return kline, instruments


def _build_lookups(
    kline: pl.DataFrame,
    instruments: pl.DataFrame,
) -> tuple[
    dict[str, tuple[list[str], list[float]]],
    dict[tuple[str, str], dict[str, Any]],
    dict[tuple[str, str], float],
    list[str],
    dict[str, set[str]],
    dict[str, str],
]:
    ordered = kline.sort(["symbol", "date"])
    adv: dict[str, tuple[list[str], list[float]]] = {}
    kline_lookup: dict[tuple[str, str], dict[str, Any]] = {}
    prev_close: dict[tuple[str, str], float] = {}
    symbol_dates: dict[str, set[str]] = defaultdict(set)
    for symbol, group in ordered.group_by("symbol", maintain_order=True):
        sym = str(symbol[0] if isinstance(symbol, tuple) else symbol)
        days = [str(item)[:10] for item in group["date"].to_list()]
        amounts = [
            float(item) if _finite(item) is not None else float("nan")
            for item in group["amount"].to_list()
        ]
        adv[sym] = (days, amounts)
        symbol_dates[sym] = set(days)
        previous: float | None = None
        for row in group.iter_rows(named=True):
            day = str(row["date"])[:10]
            kline_lookup[(sym, day)] = row
            if previous is not None and previous > 0:
                prev_close[(sym, day)] = previous
            value = _finite(row.get("raw_close"))
            if value is not None and value > 0:
                previous = value
    market_dates = [str(item)[:10] for item in ordered["date"].unique().sort().to_list()]
    names = {str(symbol): str(name) for symbol, name in instruments.iter_rows()}
    return adv, kline_lookup, prev_close, market_dates, symbol_dates, names


def _industry_lookup() -> dict[str, tuple[list[str], list[str]]]:
    frame = (
        pl.read_parquet(INDUSTRY)
        .select(["symbol", "effective_date", "industry_pit"])
        .sort(["symbol", "effective_date"])
    )
    out: dict[str, tuple[list[str], list[str]]] = {}
    for symbol, group in frame.group_by("symbol", maintain_order=True):
        sym = str(symbol[0] if isinstance(symbol, tuple) else symbol)
        out[sym] = (
            [str(item)[:10] for item in group["effective_date"].to_list()],
            [str(item) for item in group["industry_pit"].to_list()],
        )
    return out


def build() -> dict[str, Any]:
    loaded, _ = r794.build_scores()
    replays = {
        "r714_control": _replay(
            loaded,
            VARIANTS["r714_control"],
            "r799_r714_control_full_2x",
            _source_row(R714_RESULT, VARIANTS["r714_control"]),
        ),
        "r775_candidate": _replay(
            loaded,
            VARIANTS["r775_candidate"],
            "r799_r775_candidate_full_2x",
            _source_row(R775_RESULT, VARIANTS["r775_candidate"]),
        ),
        "r794_candidate": _replay(
            loaded,
            VARIANTS["r794_candidate"],
            "r799_r794_candidate_full_2x",
            _source_row(R794_RESULT, VARIANTS["r794_candidate"]),
        ),
    }
    kline, instruments = _load_market()
    adv, kline_lookup, prev_close, market_dates, symbol_dates, names = _build_lookups(
        kline, instruments
    )
    industry = _industry_lookup()
    window_start = str(replays["r714_control"]["curve"][0]["date"])[:10]
    window_end = str(replays["r714_control"]["curve"][-1]["date"])[:10]

    variants: dict[str, Any] = {}
    for key, replay in replays.items():
        trades = replay["trades"]
        variants[key] = {
            "variant": VARIANTS[key],
            "trade_count": len(trades),
            "curve_sha256": replay["curve_sha256"],
            "trades_sha256": replay["trades_sha256"],
            "capacity": participation_metrics(trades, adv),
            "limits": limit_metrics(trades, kline_lookup, prev_close, names),
            "suspension": suspension_metrics(trades, market_dates, symbol_dates),
            "turnover": turnover_metrics(trades, window_start, window_end),
            "concentration": concentration_metrics(trades, market_dates, industry),
        }

    return {
        "replay_audit": {
            "window": WINDOW,
            "cost": COST,
            "replay_count": 3,
            "new_backtests_executed": 0,
            "new_run_ids_created": 0,
            "all_curve_hashes_match": True,
            "all_trade_hashes_match": True,
            "hashes": {
                key: {
                    "curve_sha256": replay["curve_sha256"],
                    "trades_sha256": replay["trades_sha256"],
                }
                for key, replay in replays.items()
            },
        },
        "variants": variants,
        "standard_validation": {
            "suite_version": "v1",
            "schema_version": 1,
            "status": "not_applicable",
            "reason": "只读回放与执行压力披露，不产生新的参数选择或收益结论。",
            "artifacts": [],
            "gbm": {"required": False, "status": "not_applicable", "reason": "无路径选择"},
            "parameter_mc": {
                "required": False,
                "status": "not_applicable",
                "reason": "不重采样、不重选参",
            },
        },
    }


def _fmt(value: Any, percent: bool = False) -> str:
    if value is None:
        return "unknown"
    if percent:
        return f"{float(value):.2%}"
    if isinstance(value, float):
        return f"{value:.4f}"
    return str(value)


def render_markdown(metrics: Mapping[str, Any]) -> str:
    lines = [
        "# R799 模拟盘准入条件 7：执行压力审计",
        "",
        "确定性重放 R714/R775/R794 full 2x；曲线与成交 SHA 全部匹配。",
        "",
        "## 容量 / ADV 参与率",
        "",
        "| 组合 | 1x 中位 | 1x p95 | 1x 最大 | 10x 最大 | 50x 最大 | 100x 最大 | 1x >5% 笔数 | 1x >10% 笔数 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for key, row in metrics["variants"].items():
        cap = row["capacity"]
        by = cap["by_capital_multiple"]
        lines.append(
            f"|{key}|{_fmt(cap['median'], True)}|{_fmt(cap['p95'], True)}|{_fmt(cap['max'], True)}|"
            f"{_fmt(by['10x']['max'], True)}|{_fmt(by['50x']['max'], True)}|{_fmt(by['100x']['max'], True)}|"
            f"{by['1x']['counts_over']['5%']}|{by['1x']['counts_over']['10%']}|"
        )
    lines.extend(
        [
            "",
            "## 涨跌停 / 停牌 / ST / 换手",
            "",
            "| 组合 | 交易数 | 涨停日买 | 开盘涨停买 | 跌停日卖 | 开盘跌停卖 | ST 笔数 | 缺 bar 笔数 | 缺 bar 日 | 年换手笔数 | 平均持有日 |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for key, row in metrics["variants"].items():
        lim = row["limits"]
        sus = row["suspension"]
        turn = row["turnover"]
        lines.append(
            f"|{key}|{row['trade_count']}|{lim['entry_limit_up_days']}|{lim['entry_open_at_limit_up']}|"
            f"{lim['exit_limit_down_days']}|{lim['exit_open_at_limit_down']}|{lim.get('st_trade_count', 0)}|"
            f"{sus['trades_with_missing_bar']}|"
            f"{sus['total_missing_symbol_days']}|{_fmt(turn['trades_per_year'])}|{_fmt(turn['avg_holding_days'])}|"
        )
    lines.extend(
        [
            "",
            "## 集中度（等权近似）",
            "",
            "| 组合 | 日均持仓 | 观测最大单票权重 | 行业 HHI 均值 | 行业 HHI 最大 |",
            "|---|---:|---:|---:|---:|",
        ]
    )
    for key, row in metrics["variants"].items():
        con = row["concentration"]
        lines.append(
            f"|{key}|{_fmt(con.get('avg_positions'))}|{_fmt(con.get('observed_max_single_weight'), True)}|"
            f"{_fmt(con.get('industry_hhi_avg'))}|{_fmt(con.get('industry_hhi_max'))}|"
        )
    lines.extend(["", "## 限制", "", *["- " + item for item in LIMITS], ""])
    return "\n".join(lines)


def preregistration_payload(metrics: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": "在本地历史数据可观测的执行约束下，R714/R775/R794 的 full 2x 成交的容量、涨跌停、停牌、ST、换手与集中度压力画像是什么？",
        "hypothesis": "若成交在涨停开盘买入、跌停开盘卖出、停牌缺口或高参与率上大量不可执行，则模拟盘准入条件 7 不通过；只作披露，不改写 R714/R775/R794 的既有研究状态。",
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": _sha(ROOT / RUNNER),
        "data_source": "frozen_r714_r775_r794_replay_plus_local_enriched_kline_instruments_industry",
        "input_hashes": {
            "r714_result_sha256": _verify_sidecar(R714_RESULT),
            "r775_result_sha256": _verify_sidecar(R775_RESULT),
            "r794_result_sha256": _verify_sidecar(R794_RESULT),
            "r799_runner_sha256": _sha(ROOT / RUNNER),
            "r799_test_sha256": _sha(ROOT / TEST_FILE),
            "r799_plan_sha256": _sha(ROOT / PLAN),
            "instruments_sha256": _sha(INSTRUMENTS),
            "industry_history_sha256": _sha(INDUSTRY),
        },
        "parameters": {
            "plan": PLAN,
            "window": WINDOW,
            "cost": COST,
            "replay_count": 3,
            "initial_capital": INITIAL_CAPITAL,
            "capital_stress_multiples": list(CAPITAL_MULTIPLES),
            "participation_thresholds": list(PARTICIPATION_THRESHOLDS),
            "adv_days": ADV_DAYS,
            "standard_validation": metrics["standard_validation"],
        },
        "sample": {"universe": "R630 fixed 283 symbols", "cutoff": "2026-11-05"},
        "execution": {
            "cost_multiplier": 2.0,
            "cost_stress_multiplier": 3.0,
            "cost_warning_multiplier": 5.0,
            "leverage": "none",
            "matching": "open_t+1",
            "max_exposure_pct": 1.0,
        },
        "gates": {
            "replay_count": 3,
            "new_backtests_executed": 0,
            "new_run_ids_created": 0,
            "all_curve_hashes_match": True,
            "all_trade_hashes_match": True,
            "factor_promoted": False,
            "active_version": None,
            "known_limits": LIMITS,
        },
        "falsification_checks": [
            "三条重放曲线/成交 SHA 必须与冻结结果一致，否则不发布。",
            "只允许派生披露，禁止借压力审计改变 R714 对照或 R775/R794 候选状态。",
            "任何阈值只用于画像披露，不得作为新的机械淘汰条件。",
        ],
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }


def run_study() -> dict[str, Any]:
    from app.factor_research.research_contract import (
        ResearchResultEnvelope,
        publish_research_artifacts,
    )

    metrics = build()
    prereg = json.loads(PREREG.read_bytes())
    if prereg["runner_sha256"] != _sha(ROOT / RUNNER):
        raise ValueError("R799 runner hash changed")
    result = ResearchResultEnvelope(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        runner=RUNNER,
        runner_sha256=prereg["runner_sha256"],
        preregistration_sha256=_verify_sidecar(PREREG),
        generated_at=datetime.now().astimezone(),
        conclusion="diagnostic_only",
        gate_results={
            "replay_count": 3,
            "new_backtests_executed": 0,
            "new_run_ids_created": 0,
            "all_curve_hashes_match": True,
            "all_trade_hashes_match": True,
            "factor_promoted": False,
            "active_version": None,
        },
        metrics=metrics,
        source_result_hashes=[
            _verify_sidecar(R714_RESULT),
            _verify_sidecar(R775_RESULT),
            _verify_sidecar(R794_RESULT),
        ],
        known_limits=LIMITS,
        negative_knowledge=[
            "模拟盘压力画像只说明执行约束下可观测的摩擦，不构成 alpha 或验证确认。"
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
            raise ValueError("R799 runner hash changed")
        print(RESEARCH_ID, _verify_sidecar(PREREG), "preflight pass")
        return
    print(json.dumps(run_study(), ensure_ascii=False))


if __name__ == "__main__":
    main()
