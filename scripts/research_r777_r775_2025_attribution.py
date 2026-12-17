#!/usr/bin/env python3
"""R777 attributes the frozen R775 blend's 2025 shortfall versus HS300."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from datetime import date, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import research_r578_macro_gated_portfolio as r578  # noqa: E402
import research_r714_financial_correction_replay as r714  # noqa: E402
import research_r775_r769_r768_blend as r775  # noqa: E402

RESEARCH_ID = "R777"
RESEARCH_TYPE = "derived_analysis_only"
PREFIX = "r777_r775_2025_attribution"
RUNNER = "scripts/research_r777_r775_2025_attribution.py"
TEST_FILE = "backend/tests/test_research_r777_r775_2025_attribution.py"
PLAN = "docs/research-audits/2026-12-17-r777-r775-2025-attribution-plan.md"
RESEARCH_PREREGISTRATION = f"data/factor_research/research/{PREFIX}_preregistration.json"
PREREG = ROOT / RESEARCH_PREREGISTRATION
R714_RESULT = ROOT / "data/factor_research/research/r714_financial_correction_replay_result.json"
R775_RESULT = ROOT / "data/factor_research/research/r775_r769_r768_blend_result.json"
R714_VARIANT = "static13_cq"
R775_VARIANT = "static13_cq_r769_r768_equal_blend"
WINDOW = "full"
COST = "2x"
YEAR = "2025"
LIMITS = [
    "只读确定性重放 R714/R775 的 full 2x 曲线与成交，不新增参数搜索、不新增回测、不创建 run_id。",
    "行业映射取自回测运行时同一 industries 字段，是当前行业分类而非严格 PIT 行业历史。",
    "交易级归因只解释 2025 年已实现退出交易，不解释未实现浮盈亏、跨年资本占用和 2026 年才实现的收益。",
    "固定 R630 的 283 只股票为当前幸存者名单，结果存在幸存者偏差，不能外推为全市场或可交易结论。",
    "不联网、不做定时任务、不加杠杆、不做空、不生成订单、不激活组合。",
]
STANDARD_VALIDATION = {
    "suite_version": "v1",
    "schema_version": 1,
    "status": "not_applicable",
    "reason": "只读确定性回放归因，不产生新的参数选择。",
    "artifacts": [],
    "gbm": {"required": False, "status": "not_applicable", "reason": "无新路径选择"},
    "parameter_mc": {"required": False, "status": "not_applicable", "reason": "不重采样、不重选参"},
}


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
    raise ValueError(f"missing full 2x source row: {variant}")


def _day(value: Any) -> str:
    return str(value)[:10]


def _number(value: Any, default: float = 0.0) -> float:
    if value is None or value == "":
        return default
    return float(value)


def _round(value: float | None, digits: int = 10) -> float | None:
    if value is None or not math.isfinite(float(value)):
        return None
    return round(float(value), digits)


def _curve_returns(curve: Sequence[Mapping[str, Any]]) -> dict[str, float]:
    output = {}
    for index in range(1, len(curve)):
        previous = float(curve[index - 1]["value"])
        current = float(curve[index]["value"])
        if previous > 0.0 and math.isfinite(previous) and math.isfinite(current):
            output[str(curve[index]["date"])[:10]] = current / previous - 1.0
    return output


def _compound(values: Sequence[float]) -> float:
    result = 1.0
    for value in values:
        result *= 1.0 + float(value)
    return result - 1.0


def _aligned_days(
    *series: Mapping[str, float],
    start: str | None = None,
    end: str | None = None,
) -> list[str]:
    if not series:
        return []
    days = set(series[0])
    for mapping in series[1:]:
        days &= set(mapping)
    if start is not None:
        days = {day for day in days if day >= start}
    if end is not None:
        days = {day for day in days if day <= end}
    return sorted(days)


def _period_return(returns: Mapping[str, float], start: str, end: str) -> float | None:
    days = _aligned_days(returns, start=start, end=end)
    if not days:
        return None
    return _compound([returns[day] for day in days])


def _window_stats(
    candidate_returns: Mapping[str, float],
    control_returns: Mapping[str, float],
    benchmark: Mapping[str, float],
) -> dict[str, Any]:
    days = _aligned_days(
        candidate_returns,
        control_returns,
        benchmark,
        start=f"{YEAR}-01-01",
        end=f"{YEAR}-12-31",
    )
    if not days:
        return {
            "candidate_return": None,
            "control_return": None,
            "hs300_return": None,
            "candidate_minus_hs300": None,
            "control_minus_hs300": None,
            "candidate_minus_control": None,
            "observations": 0,
        }
    candidate_return = _compound([candidate_returns[day] for day in days])
    control_return = _compound([control_returns[day] for day in days])
    benchmark_return = _compound([benchmark[day] for day in days])
    return {
        "candidate_return": _round(candidate_return),
        "control_return": _round(control_return),
        "hs300_return": _round(benchmark_return),
        "candidate_minus_hs300": _round(candidate_return - benchmark_return),
        "control_minus_hs300": _round(control_return - benchmark_return),
        "candidate_minus_control": _round(candidate_return - control_return),
        "observations": len(days),
    }


def _bucket_days(candidate_returns, control_returns, benchmark, months: set[str]) -> list[str]:
    candidate_days = {day for day in candidate_returns if day[:7] in months}
    control_days = {day for day in control_returns if day[:7] in months}
    benchmark_days = {day for day in benchmark if day[:7] in months}
    return sorted(candidate_days & control_days & benchmark_days)


def _monthly(
    candidate_returns: Mapping[str, float],
    control_returns: Mapping[str, float],
    benchmark: Mapping[str, float],
) -> list[dict[str, Any]]:
    rows = []
    for month in range(1, 13):
        label = f"{YEAR}-{month:02d}"
        days = _bucket_days(candidate_returns, control_returns, benchmark, {label})
        if not days:
            continue
        candidate_return = _compound([candidate_returns[day] for day in days])
        control_return = _compound([control_returns[day] for day in days])
        benchmark_return = _compound([benchmark[day] for day in days])
        rows.append(
            {
                "month": label,
                "candidate_return": _round(candidate_return),
                "control_return": _round(control_return),
                "hs300_return": _round(benchmark_return),
                "candidate_minus_hs300": _round(candidate_return - benchmark_return),
                "candidate_minus_control": _round(candidate_return - control_return),
                "observations": len(days),
            }
        )
    return rows


def _quarterly(
    candidate_returns: Mapping[str, float],
    control_returns: Mapping[str, float],
    benchmark: Mapping[str, float],
) -> list[dict[str, Any]]:
    rows = []
    for quarter, months in enumerate(({1, 2, 3}, {4, 5, 6}, {7, 8, 9}, {10, 11, 12}), start=1):
        labels = {f"{YEAR}-{month:02d}" for month in months}
        days = _bucket_days(candidate_returns, control_returns, benchmark, labels)
        if not days:
            continue
        candidate_return = _compound([candidate_returns[day] for day in days])
        control_return = _compound([control_returns[day] for day in days])
        benchmark_return = _compound([benchmark[day] for day in days])
        rows.append(
            {
                "quarter": f"{YEAR}Q{quarter}",
                "candidate_return": _round(candidate_return),
                "control_return": _round(control_return),
                "hs300_return": _round(benchmark_return),
                "candidate_minus_hs300": _round(candidate_return - benchmark_return),
                "candidate_minus_control": _round(candidate_return - control_return),
                "observations": len(days),
            }
        )
    return rows


def _quantile(ordered: Sequence[float], q: float) -> float:
    return ordered[min(len(ordered) - 1, max(0, round(q * (len(ordered) - 1))))]


def _daily_excess(
    candidate_returns: Mapping[str, float],
    benchmark: Mapping[str, float],
) -> dict[str, Any]:
    days = _aligned_days(
        candidate_returns,
        benchmark,
        start=f"{YEAR}-01-01",
        end=f"{YEAR}-12-31",
    )
    values = [
        {"date": day, "excess": round(candidate_returns[day] - benchmark[day], 10)}
        for day in days
    ]
    if not values:
        return {
            "observations": 0,
            "positive_share": None,
            "mean": None,
            "p05": None,
            "p50": None,
            "p95": None,
            "min": None,
            "max": None,
            "worst5": [],
            "best5": [],
        }
    ordered = sorted(value["excess"] for value in values)
    return {
        "observations": len(values),
        "positive_share": round(sum(value > 0 for value in ordered) / len(ordered), 10),
        "mean": round(sum(ordered) / len(ordered), 10),
        "p05": round(_quantile(ordered, 0.05), 10),
        "p50": round(_quantile(ordered, 0.50), 10),
        "p95": round(_quantile(ordered, 0.95), 10),
        "min": round(ordered[0], 10),
        "max": round(ordered[-1], 10),
        "worst5": sorted(values, key=lambda item: (item["excess"], item["date"]))[:5],
        "best5": sorted(values, key=lambda item: (item["excess"], item["date"]), reverse=True)[:5],
    }


def _pnl(trade: Mapping[str, Any]) -> float:
    return _number(trade.get("pnl_amount"))


def _trade_duration(trade: Mapping[str, Any]) -> int:
    value = trade.get("duration")
    if value is not None:
        return int(value)
    entry = _day(trade.get("entry_date"))
    exit_date = _day(trade.get("exit_date"))
    if not entry or not exit_date:
        return 0
    return (date.fromisoformat(exit_date) - date.fromisoformat(entry)).days


def _duration_bucket(duration: int) -> str:
    if duration <= 20:
        return "<=20"
    if duration <= 40:
        return "21-40"
    if duration <= 60:
        return "41-60"
    return ">60"


def _trade_row(trade: Mapping[str, Any], industries: Mapping[str, str]) -> dict[str, Any]:
    symbol = str(trade.get("symbol") or "")
    pnl_pct = trade.get("pnl_pct")
    return {
        "symbol": symbol,
        "entry_date": _day(trade.get("entry_date")),
        "exit_date": _day(trade.get("exit_date")),
        "pnl_pct": _round(float(pnl_pct), 10) if pnl_pct is not None else None,
        "pnl_amount": _round(_pnl(trade), 6),
        "industry": industries.get(symbol, "unknown"),
    }


def _group_summary(rows: Sequence[Mapping[str, Any]], key: Callable[[Mapping[str, Any]], str]) -> list[dict[str, Any]]:
    grouped: dict[str, list[Mapping[str, Any]]] = {}
    for trade in rows:
        grouped.setdefault(key(trade), []).append(trade)
    output = []
    for name, trades in grouped.items():
        pnls = [_pnl(trade) for trade in trades]
        wins = sum(value > 0 for value in pnls)
        losses = sum(value < 0 for value in pnls)
        total = sum(pnls)
        output.append(
            {
                "name": name,
                "trade_count": len(trades),
                "total_pnl_amount": round(total, 6),
                "win_count": wins,
                "loss_count": losses,
                "win_rate": round(wins / len(trades), 10) if trades else None,
                "avg_pnl_amount": round(total / len(trades), 6) if trades else None,
            }
        )
    return sorted(output, key=lambda item: (-item["total_pnl_amount"], item["name"]))


def _trade_attribution(trades: Sequence[Mapping[str, Any]], industries: Mapping[str, str]) -> dict[str, Any]:
    all_rows = list(trades)
    rows = [trade for trade in all_rows if _day(trade.get("exit_date"))[:4] == YEAR]
    pnls = [_pnl(trade) for trade in rows]
    winners = [trade for trade in rows if _pnl(trade) > 0]
    losers = [trade for trade in rows if _pnl(trade) < 0]
    positive_total = sum(_pnl(trade) for trade in winners)
    negative_total = sum(_pnl(trade) for trade in losers)
    top_winners = sorted(winners, key=lambda trade: _pnl(trade), reverse=True)[:5]
    top_losers = sorted(losers, key=lambda trade: _pnl(trade))[:5]
    top_winner_pnl = sum(_pnl(trade) for trade in top_winners)
    top_loser_pnl = sum(_pnl(trade) for trade in top_losers)
    entry_2025_exit_later = [
        trade
        for trade in all_rows
        if _day(trade.get("entry_date"))[:4] == YEAR
        and _day(trade.get("exit_date"))[:4] > YEAR
    ]
    duration_rows = {
        row["name"]: row
        for row in _group_summary(rows, lambda trade: _duration_bucket(_trade_duration(trade)))
    }
    by_duration = []
    for bucket in ("<=20", "21-40", "41-60", ">60"):
        by_duration.append(
            duration_rows.get(
                bucket,
                {
                    "name": bucket,
                    "trade_count": 0,
                    "total_pnl_amount": 0.0,
                    "win_count": 0,
                    "loss_count": 0,
                    "win_rate": None,
                    "avg_pnl_amount": None,
                },
            )
        )
    return {
        "trade_count": len(rows),
        "total_pnl_amount": round(sum(pnls), 6),
        "win_count": len(winners),
        "loss_count": len(losers),
        "win_rate": round(len(winners) / len(rows), 10) if rows else None,
        "avg_pnl_amount": round(sum(pnls) / len(rows), 6) if rows else None,
        "positive_pnl_amount": round(positive_total, 6),
        "negative_pnl_amount": round(negative_total, 6),
        "entry_2025_exit_later_count": len(entry_2025_exit_later),
        "by_industry": _group_summary(rows, lambda trade: industries.get(str(trade.get("symbol") or ""), "unknown")),
        "by_exit_reason": _group_summary(rows, lambda trade: str(trade.get("exit_reason") or "unknown")),
        "by_duration_bucket": by_duration,
        "top5_winners": [_trade_row(trade, industries) for trade in top_winners],
        "top5_losers": [_trade_row(trade, industries) for trade in top_losers],
        "top5_winners_pnl_share": round(top_winner_pnl / positive_total, 10) if positive_total > 0 else None,
        "top5_losers_pnl_share": round(abs(top_loser_pnl) / abs(negative_total), 10) if negative_total < 0 else None,
    }


def _exposure(
    trades: Sequence[Mapping[str, Any]],
    trading_days: Sequence[Any],
    industries: Mapping[str, str],
    max_positions: int = 10,
) -> dict[str, Any]:
    days = sorted({_day(day) for day in trading_days if _day(day)})
    daily = []
    for day in days:
        open_trades = [
            trade
            for trade in trades
            if _day(trade.get("entry_date")) <= day < _day(trade.get("exit_date"))
        ]
        symbols: dict[str, float] = {}
        for trade in open_trades:
            symbol = str(trade.get("symbol") or "")
            position_pct = _number(trade.get("position_pct"))
            symbols[symbol] = max(symbols.get(symbol, 0.0), position_pct)
        utilization = sum(
            weight if weight > 0 else 1.0 / max_positions for weight in symbols.values()
        )
        utilization = max(0.0, min(1.0, utilization))
        if symbols:
            counts = Counter(industries.get(symbol, "unknown") for symbol in symbols)
            total = len(symbols)
            hhi = sum((count / total) ** 2 for count in counts.values())
            top_share = max(counts.values()) / total
        else:
            hhi = None
            top_share = None
        daily.append(
            {
                "date": day,
                "open_positions": len(symbols),
                "utilization": round(utilization, 10),
                "industry_hhi": _round(hhi),
                "top_industry_share": _round(top_share),
            }
        )
    if not daily:
        return {
            "trading_days": 0,
            "avg_open_positions": None,
            "avg_utilization": None,
            "min_utilization": None,
            "max_utilization": None,
            "min_open_positions": None,
            "max_open_positions": None,
            "days_at_full": 0,
            "days_below_half": 0,
            "industry_hhi_mean": None,
            "top_industry_share_mean": None,
            "daily": [],
        }
    with_positions = [row for row in daily if row["open_positions"] > 0]
    return {
        "trading_days": len(daily),
        "avg_open_positions": round(sum(row["open_positions"] for row in daily) / len(daily), 10),
        "avg_utilization": round(sum(row["utilization"] for row in daily) / len(daily), 10),
        "min_utilization": round(min(row["utilization"] for row in daily), 10),
        "max_utilization": round(max(row["utilization"] for row in daily), 10),
        "min_open_positions": min(row["open_positions"] for row in daily),
        "max_open_positions": max(row["open_positions"] for row in daily),
        "days_at_full": sum(row["utilization"] >= 0.999 for row in daily),
        "days_below_half": sum(row["utilization"] < 0.5 for row in daily),
        "industry_hhi_mean": round(
            sum(row["industry_hhi"] for row in with_positions) / len(with_positions), 10
        )
        if with_positions
        else None,
        "top_industry_share_mean": round(
            sum(row["top_industry_share"] for row in with_positions) / len(with_positions), 10
        )
        if with_positions
        else None,
        "daily": daily,
    }


def _path_row(trade: Mapping[str, Any]) -> dict[str, Any]:
    pnl_pct = trade.get("pnl_pct")
    return {
        "symbol": str(trade.get("symbol") or ""),
        "entry_date": _day(trade.get("entry_date")),
        "exit_date": _day(trade.get("exit_date")),
        "pnl_pct": _round(float(pnl_pct), 10) if pnl_pct is not None else None,
        "pnl_amount": _round(_pnl(trade), 6),
    }


def _index_trades(trades: Sequence[Mapping[str, Any]]) -> dict[tuple[str, str], dict[str, Any]]:
    output: dict[tuple[str, str], dict[str, Any]] = {}
    for trade in trades:
        if _day(trade.get("exit_date"))[:4] != YEAR:
            continue
        key = (str(trade.get("symbol") or ""), _day(trade.get("entry_date")))
        if key in output:
            output[key]["pnl_amount"] = round(output[key]["pnl_amount"] + _pnl(trade), 6)
            output[key]["trade_count"] += 1
        else:
            output[key] = {**_path_row(trade), "trade_count": 1}
    return output


def _path_difference(
    candidate_trades: Sequence[Mapping[str, Any]],
    control_trades: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    candidate = _index_trades(candidate_trades)
    control = _index_trades(control_trades)
    candidate_keys = set(candidate)
    control_keys = set(control)
    common_keys = candidate_keys & control_keys
    candidate_only = [candidate[key] for key in candidate_keys - control_keys]
    control_only = [control[key] for key in control_keys - candidate_keys]
    common_candidate_pnl = sum(candidate[key]["pnl_amount"] for key in common_keys)
    common_control_pnl = sum(control[key]["pnl_amount"] for key in common_keys)
    candidate_only_pnl = sum(row["pnl_amount"] for row in candidate_only)
    control_only_pnl = sum(row["pnl_amount"] for row in control_only)
    net_difference = (
        sum(row["pnl_amount"] for row in candidate.values())
        - sum(row["pnl_amount"] for row in control.values())
    )
    residual = net_difference - (
        candidate_only_pnl - control_only_pnl + common_candidate_pnl - common_control_pnl
    )
    return {
        "common_count": len(common_keys),
        "candidate_only_count": len(candidate_only),
        "control_only_count": len(control_only),
        "candidate_only_pnl_sum": round(candidate_only_pnl, 6),
        "control_only_pnl_sum": round(control_only_pnl, 6),
        "common_candidate_pnl": round(common_candidate_pnl, 6),
        "common_control_pnl": round(common_control_pnl, 6),
        "net_pnl_difference": round(net_difference, 6),
        "identity_residual": round(residual, 6),
        "candidate_only_top5": sorted(
            candidate_only, key=lambda row: row["pnl_amount"], reverse=True
        )[:5],
        "control_only_top5": sorted(control_only, key=lambda row: row["pnl_amount"], reverse=True)[:5],
    }


def _drawdown_2025(curve: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    points = [(_day(item["date"]), float(item["value"])) for item in curve if _day(item["date"])[:4] == YEAR]
    if not points:
        return {
            "peak_date": None,
            "trough_date": None,
            "recovery_date": None,
            "depth": None,
            "trading_days": 0,
        }
    peak_value = -math.inf
    peak_day = points[0][0]
    best: dict[str, Any] | None = None
    for day, value in points:
        if value > peak_value:
            peak_value, peak_day = value, day
        if peak_value <= 0.0:
            continue
        depth = value / peak_value - 1.0
        if best is None or depth < best["depth"]:
            best = {
                "peak_date": peak_day,
                "peak_value": peak_value,
                "trough_date": day,
                "trough_value": value,
                "depth": depth,
            }
    if best is None:
        best = {
            "peak_date": points[0][0],
            "peak_value": points[0][1],
            "trough_date": points[0][0],
            "trough_value": points[0][1],
            "depth": 0.0,
        }
    recovery = None
    for day, value in points:
        if day > best["trough_date"] and value >= best["peak_value"]:
            recovery = day
            break
    trading_days = sum(1 for day, _ in points if best["peak_date"] < day <= best["trough_date"])
    return {
        "peak_date": best["peak_date"],
        "trough_date": best["trough_date"],
        "recovery_date": recovery,
        "depth": round(best["depth"], 10),
        "trading_days": trading_days,
    }


def _check_2025_alignment(
    candidate_returns: Mapping[str, float],
    control_returns: Mapping[str, float],
    benchmark: Mapping[str, float],
) -> None:
    candidate_days = {day for day in candidate_returns if day[:4] == YEAR}
    control_days = {day for day in control_returns if day[:4] == YEAR}
    benchmark_days = {day for day in benchmark if day[:4] == YEAR}
    if len(candidate_days) < 2:
        raise RuntimeError("R777 has no 2025 candidate returns")
    if candidate_days != benchmark_days or control_days != benchmark_days:
        missing = sorted(benchmark_days - candidate_days)
        extra = sorted(candidate_days - benchmark_days)
        raise RuntimeError(f"R777 2025 return calendar mismatch: missing={missing[:5]} extra={extra[:5]}")


def _replay(score_field: str, label: str, expected: Mapping[str, Any]) -> dict[str, Any]:
    loaded, diagnostics = r775.build_scores()
    benchmark = r714.r710.runtime.base._r644()._r554()
    hs300 = benchmark._load_hs300_returns(loaded["service"])
    r578.MAX_POSITIONS, r578.INDUSTRY_CAP = 10, 3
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
        raise RuntimeError(f"R777 replay hash mismatch: {label}")
    return {
        "curve": curve,
        "trades": trades,
        "hs300": hs300,
        "profile": r714.r708.aligned_profile({"curve": curve, "trades": trades}, hs300),
        "industries": loaded["runtime_fixed"]["industries"],
        "curve_sha256": curve_sha,
        "trades_sha256": trades_sha,
        "diagnostics": diagnostics,
    }


def _trading_days_2025(curve: Sequence[Mapping[str, Any]]) -> list[str]:
    return sorted({_day(item["date"]) for item in curve if _day(item["date"])[:4] == YEAR})


def build() -> dict[str, Any]:
    control = _replay(r775.CONTROL, "r777_control_full_2x", _source_row(R714_RESULT, R714_VARIANT))
    candidate = _replay(r775.CANDIDATE, "r777_blend_full_2x", _source_row(R775_RESULT, R775_VARIANT))
    if control["hs300"] != candidate["hs300"]:
        raise RuntimeError("R777 benchmark calendars differ between replays")
    control_returns = _curve_returns(control["curve"])
    candidate_returns = _curve_returns(candidate["curve"])
    benchmark = control["hs300"]
    _check_2025_alignment(candidate_returns, control_returns, benchmark)
    return {
        "replay_audit": {
            "control": {
                "variant": r775.CONTROL,
                "curve_sha256": control["curve_sha256"],
                "trades_sha256": control["trades_sha256"],
            },
            "candidate": {
                "variant": r775.CANDIDATE,
                "curve_sha256": candidate["curve_sha256"],
                "trades_sha256": candidate["trades_sha256"],
            },
            "all_hashes_match": True,
            "new_backtests_executed": 0,
            "new_run_ids_created": 0,
        },
        "profiles": {"control": control["profile"], "candidate": candidate["profile"]},
        "year_stats": _window_stats(candidate_returns, control_returns, benchmark),
        "monthly": _monthly(candidate_returns, control_returns, benchmark),
        "quarterly": _quarterly(candidate_returns, control_returns, benchmark),
        "daily_excess": _daily_excess(candidate_returns, benchmark),
        "trade_attribution": _trade_attribution(candidate["trades"], candidate["industries"]),
        "control_trade_attribution": _trade_attribution(control["trades"], control["industries"]),
        "exposure": _exposure(candidate["trades"], _trading_days_2025(candidate["curve"]), candidate["industries"]),
        "control_exposure": _exposure(control["trades"], _trading_days_2025(control["curve"]), control["industries"]),
        "path_difference": _path_difference(candidate["trades"], control["trades"]),
        "drawdown_2025": _drawdown_2025(candidate["curve"]),
        "control_drawdown_2025": _drawdown_2025(control["curve"]),
        "standard_validation": dict(STANDARD_VALIDATION),
    }


def preregistration_payload(metrics: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": "R775 full 2x 在 2025 年相对 HS300 落后 1.55pp，剩余差距由哪些月份、行业、个股、交易和仓位路径造成？R775 相对 R714 的改善来自哪里？",
        "hypothesis": "若 2025 年落后集中在少数月份、行业或交易，或 R775 相对 R714 的改善主要来自少数替换交易，则不能把混合视为广泛稳定的年度改善；若差异分散在多个维度和交易路径，才保留为下一批独立因子假设的依据。",
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": _sha(ROOT / RUNNER),
        "data_source": "frozen_r714_r775_deterministic_replay",
        "input_hashes": {
            "r714_result_sha256": _verify_sidecar(R714_RESULT),
            "r775_result_sha256": _verify_sidecar(R775_RESULT),
        },
        "parameters": {
            "plan": PLAN,
            "window": WINDOW,
            "cost": COST,
            "year": YEAR,
            "replay_count": 2,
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
            "replay_count": 2,
            "new_backtests_executed": 0,
            "new_run_ids_created": 0,
            "all_curve_hashes_match": True,
            "all_trade_hashes_match": True,
            "factor_promoted": False,
            "active_version": None,
            "known_limits": LIMITS,
        },
        "falsification_checks": [
            "两条重放的曲线 SHA 与成交 SHA 必须与 R714/R775 冻结结果逐字节一致。",
            "2025 年候选、对照与 HS300 的日收益日期必须完全对齐；无法对齐则保留为不可验证。",
            "交易级归因只解释已实现退出，若路径差不能闭合 PnL 差额必须披露剩余项。",
            "只读归因不得改变训练/验证状态，也不得据此调参、重选因子或激活组合。",
        ],
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }


def _pct(value: Any) -> str:
    if value is None:
        return "unknown"
    return f"{float(value):.2%}"


def _amt(value: Any) -> str:
    if value is None:
        return "unknown"
    return f"{float(value):,.2f}"


def render_markdown(metrics: dict[str, Any]) -> str:
    stats = metrics["year_stats"]
    daily = metrics["daily_excess"]
    trade = metrics["trade_attribution"]
    path = metrics["path_difference"]
    exposure = metrics["exposure"]
    drawdown = metrics["drawdown_2025"]
    control_drawdown = metrics["control_drawdown_2025"]
    monthly = metrics["monthly"]
    worst_month = min(monthly, key=lambda row: row["candidate_minus_hs300"]) if monthly else None
    top_winner = trade["top5_winners"][0] if trade["top5_winners"] else None
    top_loser = trade["top5_losers"][0] if trade["top5_losers"] else None
    lines = [
        "# R777 R775 2025 年相对落后归因",
        "",
        "确定性重放 R714 `static13_cq` 与 R775 `static13_cq_r769_r768_equal_blend` 的 full 2x 结果；曲线与成交 SHA 均与冻结结果一致。",
        "",
        "## 结论摘要",
        "",
        f"- 2025 年 R775 收益 {_pct(stats['candidate_return'])}，HS300 {_pct(stats['hs300_return'])}，相对 HS300 {_pct(stats['candidate_minus_hs300'])}。",
        f"- 2025 年 R714 对照收益 {_pct(stats['control_return'])}，相对 HS300 {_pct(stats['control_minus_hs300'])}；R775 相对 R714 {_pct(stats['candidate_minus_control'])}。",
        f"- 最差相对月份：{worst_month['month']}（R775 {_pct(worst_month['candidate_return'])}，HS300 {_pct(worst_month['hs300_return'])}，相对 {_pct(worst_month['candidate_minus_hs300'])}）。"
        if worst_month
        else "- 最差相对月份：无数据。",
        f"- 2025 年最大盈利交易：{top_winner['symbol']} {_amt(top_winner['pnl_amount'])}；最大亏损交易：{top_loser['symbol']} {_amt(top_loser['pnl_amount'])}。"
        if top_winner and top_loser
        else "- 2025 年交易归因：无已实现交易。",
        f"- R775 相对 R714 的 2025 已实现 PnL 差 {_amt(path['net_pnl_difference'])}：共同交易差 {_amt(path['common_candidate_pnl'] - path['common_control_pnl'])}，R775 新增 {_amt(path['candidate_only_pnl_sum'])}，R714 新增 {_amt(path['control_only_pnl_sum'])}。",
        f"- 2025 年 R775 最大回撤 {_pct(drawdown['depth'])}（{drawdown['peak_date']} → {drawdown['trough_date']}，恢复 {drawdown['recovery_date'] or '未恢复'}）；R714 对照 {_pct(control_drawdown['depth'])}。",
        "",
        "## 重放核对",
        "",
        "|项目|曲线 SHA|成交 SHA|",
        "|---|---|---|",
        f"|R714 `static13_cq`|`{metrics['replay_audit']['control']['curve_sha256']}`|`{metrics['replay_audit']['control']['trades_sha256']}`|",
        f"|R775 `static13_cq_r769_r768_equal_blend`|`{metrics['replay_audit']['candidate']['curve_sha256']}`|`{metrics['replay_audit']['candidate']['trades_sha256']}`|",
        "",
        f"全部哈希匹配：{metrics['replay_audit']['all_hashes_match']}；新回测 {metrics['replay_audit']['new_backtests_executed']}；新 run_id {metrics['replay_audit']['new_run_ids_created']}。",
        "",
        "## 2025 年度",
        "",
        "|组合|收益|相对 HS300|观测日|",
        "|---|---:|---:|---:|",
        f"|R775|{_pct(stats['candidate_return'])}|{_pct(stats['candidate_minus_hs300'])}|{stats['observations']}|",
        f"|R714|{_pct(stats['control_return'])}|{_pct(stats['control_minus_hs300'])}|{stats['observations']}|",
        f"|HS300|{_pct(stats['hs300_return'])}|—|{stats['observations']}|",
        f"|R775 - R714|{_pct(stats['candidate_minus_control'])}|—|—|",
        "",
        "## 月度表",
        "",
        "|月份|R775|R714|HS300|R775-HS300|R775-R714|观测日|",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for row in monthly:
        lines.append(
            f"|{row['month']}|{_pct(row['candidate_return'])}|{_pct(row['control_return'])}|{_pct(row['hs300_return'])}|{_pct(row['candidate_minus_hs300'])}|{_pct(row['candidate_minus_control'])}|{row['observations']}|"
        )
    lines.extend(
        [
            "",
            "## 季度表",
            "",
            "|季度|R775|R714|HS300|R775-HS300|R775-R714|观测日|",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for row in metrics["quarterly"]:
        lines.append(
            f"|{row['quarter']}|{_pct(row['candidate_return'])}|{_pct(row['control_return'])}|{_pct(row['hs300_return'])}|{_pct(row['candidate_minus_hs300'])}|{_pct(row['candidate_minus_control'])}|{row['observations']}|"
        )
    lines.extend(
        [
            "",
            "## 日度超额",
            "",
            f"- 观测日：{daily['observations']}",
            f"- 正比例：{_pct(daily['positive_share'])}",
            f"- 均值：{_pct(daily['mean'])}",
            f"- p05 / p50 / p95：{_pct(daily['p05'])} / {_pct(daily['p50'])} / {_pct(daily['p95'])}",
            f"- 最小 / 最大：{_pct(daily['min'])} / {_pct(daily['max'])}",
            "",
            "### 最差 5 日",
            "",
            "|日期|超额|",
            "|---|---:|",
        ]
    )
    lines.extend(f"|{row['date']}|{_pct(row['excess'])}|" for row in daily["worst5"])
    lines.extend(["", "### 最好 5 日", "", "|日期|超额|", "|---|---:|"])
    lines.extend(f"|{row['date']}|{_pct(row['excess'])}|" for row in daily["best5"])
    lines.extend(
        [
            "",
            "## 交易归因",
            "",
            f"- 2025 年已实现退出交易：{trade['trade_count']} 笔，PnL {_amt(trade['total_pnl_amount'])}",
            f"- 盈利 / 亏损：{trade['win_count']} / {trade['loss_count']}，胜率 {_pct(trade['win_rate'])}",
            f"- 2025 年内入场、之后年度退出：{trade['entry_2025_exit_later_count']} 笔（不计入上述已实现归因）",
            f"- Top5 盈利交易占全部正 PnL：{_pct(trade['top5_winners_pnl_share'])}",
            f"- Top5 亏损交易占全部负 PnL：{_pct(trade['top5_losers_pnl_share'])}",
            "",
            "### Top 5 盈利交易",
            "",
            "|股票|行业|入场|退出|收益率|PnL|",
            "|---|---|---|---|---:|---:|",
        ]
    )
    for row in trade["top5_winners"]:
        lines.append(
            f"|{row['symbol']}|{row['industry']}|{row['entry_date']}|{row['exit_date']}|{_pct(row['pnl_pct'])}|{_amt(row['pnl_amount'])}|"
        )
    lines.extend(["", "### Top 5 亏损交易", "", "|股票|行业|入场|退出|收益率|PnL|", "|---|---|---|---|---:|---:|"])
    for row in trade["top5_losers"]:
        lines.append(
            f"|{row['symbol']}|{row['industry']}|{row['entry_date']}|{row['exit_date']}|{_pct(row['pnl_pct'])}|{_amt(row['pnl_amount'])}|"
        )
    lines.extend(["", "### 行业汇总", "", "|行业|交易数|PnL|胜率|", "|---|---:|---:|---:|"])
    for row in trade["by_industry"]:
        lines.append(f"|{row['name']}|{row['trade_count']}|{_amt(row['total_pnl_amount'])}|{_pct(row['win_rate'])}|")
    lines.extend(["", "### 退出原因", "", "|原因|交易数|PnL|胜率|", "|---|---:|---:|---:|"])
    for row in trade["by_exit_reason"]:
        lines.append(f"|{row['name']}|{row['trade_count']}|{_amt(row['total_pnl_amount'])}|{_pct(row['win_rate'])}|")
    lines.extend(["", "### 持有期分桶", "", "|持有期|交易数|PnL|胜率|", "|---|---:|---:|---:|"])
    for row in trade["by_duration_bucket"]:
        lines.append(f"|{row['name']}|{row['trade_count']}|{_amt(row['total_pnl_amount'])}|{_pct(row['win_rate'])}|")
    lines.extend(
        [
            "",
            "## 仓位暴露",
            "",
            "|指标|R775|R714|",
            "|---|---:|---:|",
            f"|平均持仓数|{exposure['avg_open_positions']:.2f}|{metrics['control_exposure']['avg_open_positions']:.2f}|",
            f"|平均仓位利用率|{_pct(exposure['avg_utilization'])}|{_pct(metrics['control_exposure']['avg_utilization'])}|",
            f"|利用率最小 / 最大|{_pct(exposure['min_utilization'])} / {_pct(exposure['max_utilization'])}|{_pct(metrics['control_exposure']['min_utilization'])} / {_pct(metrics['control_exposure']['max_utilization'])}|",
            f"|满仓天数（≥99.9%）|{exposure['days_at_full']}|{metrics['control_exposure']['days_at_full']}|",
            f"|低于半仓天数（<50%）|{exposure['days_below_half']}|{metrics['control_exposure']['days_below_half']}|",
            f"|行业 HHI 均值（按持仓数）|{exposure['industry_hhi_mean']:.4f}|{metrics['control_exposure']['industry_hhi_mean']:.4f}|",
            f"|第一大行业占比均值|{_pct(exposure['top_industry_share_mean'])}|{_pct(metrics['control_exposure']['top_industry_share_mean'])}|",
            "",
            "## R775 vs R714 路径差异",
            "",
            f"- 共同交易：{path['common_count']} 笔；仅 R775：{path['candidate_only_count']} 笔；仅 R714：{path['control_only_count']} 笔。",
            f"- 共同交易 PnL：R775 {_amt(path['common_candidate_pnl'])}，R714 {_amt(path['common_control_pnl'])}。",
            f"- 仅 R775 PnL：{_amt(path['candidate_only_pnl_sum'])}；仅 R714 PnL：{_amt(path['control_only_pnl_sum'])}。",
            f"- 净 PnL 差：{_amt(path['net_pnl_difference'])}；恒等式残差：{_amt(path['identity_residual'])}。",
            "",
            "### 仅 R775 的 Top 5 交易",
            "",
            "|股票|入场|退出|收益率|PnL|",
            "|---|---|---|---:|---:|",
        ]
    )
    for row in path["candidate_only_top5"]:
        lines.append(
            f"|{row['symbol']}|{row['entry_date']}|{row['exit_date']}|{_pct(row['pnl_pct'])}|{_amt(row['pnl_amount'])}|"
        )
    lines.extend(["", "### 仅 R714 的 Top 5 交易", "", "|股票|入场|退出|收益率|PnL|", "|---|---|---|---:|---:|"])
    for row in path["control_only_top5"]:
        lines.append(
            f"|{row['symbol']}|{row['entry_date']}|{row['exit_date']}|{_pct(row['pnl_pct'])}|{_amt(row['pnl_amount'])}|"
        )
    lines.extend(
        [
            "",
            "## 2025 回撤",
            "",
            "|组合|峰值|谷值|恢复|深度|交易日|",
            "|---|---|---|---|---:|---:|",
            f"|R775|{drawdown['peak_date'] or '—'}|{drawdown['trough_date'] or '—'}|{drawdown['recovery_date'] or '未恢复'}|{_pct(drawdown['depth'])}|{drawdown['trading_days']}|",
            f"|R714|{control_drawdown['peak_date'] or '—'}|{control_drawdown['trough_date'] or '—'}|{control_drawdown['recovery_date'] or '未恢复'}|{_pct(control_drawdown['depth'])}|{control_drawdown['trading_days']}|",
            "",
            "## 限制",
            "",
            *["- " + item for item in LIMITS],
            "",
        ]
    )
    return "\n".join(lines)


def run_study() -> dict[str, Any]:
    from app.factor_research.research_contract import (
        ResearchResultEnvelope,
        publish_research_artifacts,
    )

    metrics = build()
    prereg = json.loads(PREREG.read_bytes())
    if prereg["runner_sha256"] != _sha(ROOT / RUNNER):
        raise ValueError("R777 runner hash changed")
    if prereg["input_hashes"] != {
        "r714_result_sha256": _verify_sidecar(R714_RESULT),
        "r775_result_sha256": _verify_sidecar(R775_RESULT),
    }:
        raise ValueError("R777 source hashes drifted")
    result = ResearchResultEnvelope(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        runner=RUNNER,
        runner_sha256=prereg["runner_sha256"],
        preregistration_sha256=_verify_sidecar(PREREG),
        generated_at=datetime.now().astimezone(),
        conclusion="diagnostic_only",
        gate_results={
            "replay_count": 2,
            "new_backtests_executed": 0,
            "new_run_ids_created": 0,
            "all_curve_hashes_match": True,
            "all_trade_hashes_match": True,
            "factor_promoted": False,
            "active_version": None,
        },
        metrics=metrics,
        source_result_hashes=[_verify_sidecar(R714_RESULT), _verify_sidecar(R775_RESULT)],
        known_limits=LIMITS,
        negative_knowledge=["2025 年归因只解释冻结路径的已实现交易和日度收益，不是独立验证，也不能据此晋升或调参。"],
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
            raise ValueError("R777 runner hash changed")
        print(RESEARCH_ID, _verify_sidecar(PREREG), "preflight pass")
        return
    print(json.dumps(run_study(), ensure_ascii=False))


if __name__ == "__main__":
    main()
