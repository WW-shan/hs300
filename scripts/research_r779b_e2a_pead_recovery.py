#!/usr/bin/env python3
"""R779B tests E2a first periodic-report abnormal reaction persistence on the R714 control."""

from __future__ import annotations

import argparse
import bisect
import hashlib
import importlib.util
import json
import math
import re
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

import research_r714_financial_correction_replay as baseline  # noqa: E402
import research_r715_core_factor_ablation as r715  # noqa: E402

RESEARCH_ID = "R779B"
RESEARCH_TYPE = "diagnostic_simulation"
PREFIX = "r779b_e2a_pead_recovery"
RUNNER = "scripts/research_r779b_e2a_pead_recovery.py"
TEST_FILE = "backend/tests/test_research_r779b_e2a_pead_recovery.py"
PLAN = "docs/research-audits/2026-12-17-r779b-e2a-pead-recovery-plan.md"
RESEARCH_PREREGISTRATION = f"data/factor_research/research/{PREFIX}_preregistration.json"
PREREG = ROOT / RESEARCH_PREREGISTRATION
CONTROL = "static13_cq"
FACTOR_ID = "e2a_first_report_abn20"
CANDIDATE = "static13_cq_e2a_first_report_abn20_high_w0p05"
DIRECTION = "high"
WEIGHT = 0.05
RAW_RANK_FIELD = "_r779_e2a_first_report_abn20_high_rank"
RESIDUAL_RAW_FIELD = "_r779_e2a_first_report_abn20_core_residual_raw"
RESIDUAL_RANK_FIELD = "_r779_e2a_first_report_abn20_core_residual_rank"
R80_ROOT = ROOT / "data/research/r80_financial_notices"
R80_FILE_COUNT = 459
CARRY = 20
MIN_EVENTS = 30
PERIODS: tuple[tuple[int, str], ...] = (
    (2022, "H1"),
    (2022, "Q3"),
    (2022, "A"),
    (2023, "Q1"),
    (2023, "H1"),
    (2023, "Q3"),
    (2023, "A"),
    (2024, "Q1"),
    (2024, "H1"),
    (2024, "Q3"),
    (2024, "A"),
    (2025, "Q1"),
    (2025, "H1"),
    (2025, "Q3"),
    (2025, "A"),
    (2026, "Q1"),
    (2026, "H1"),
)
PERIOD_SET = set(PERIODS)
PERIOD_ORDER = {"Q1": 1, "H1": 2, "Q3": 3, "A": 4}
FORMULA = (
    "首个标准定期报告公告日后首个交易日的个股相对沪深300异常收益（AR），"
    "在R至R+19携带20个交易日；当日横截面高向百分位；再对R714 core_score/100 "
    "做逐日带截距OLS残差并取高向百分位；权重0.05，缺失保持null。"
)
LIMITS = [
    "R80 的 notice_date 是公告发布日，不是交易所受理时间；年报首发日缺第二来源核对。",
    "R80 止于 2026-10-14；固定 R630 的 283 只当前成分，存在幸存者偏差。",
    "事件集中在 3–5 月、8–9 月、11 月，行业和规模暴露可能明显；只做本地历史诊断。",
    "E2b 因本地财务为最后修订快照、存在修订前视，不进入本轮；只测固定 20 日携带、0.05 残差高向，不扩权、不反向、不扩窗口网格。",
    "同日全文/摘要和年报+一季报已按固定规则去重，不允许事后改规则；缺失保持 null，不填零。",
    "只做本地历史研究，不联网、不采集新数据、不做定时任务、不加杠杆、不做空、不激活组合、不生成订单。",
]

_STANDARD_NOTICE_TYPES = {
    "年度报告全文": "A",
    "年度报告摘要": "A",
    "半年度报告全文": "H1",
    "半年度报告摘要": "H1",
    "一季度报告全文": "Q1",
    "一季度报告正文": "Q1",
    "三季度报告全文": "Q3",
    "三季度报告正文": "Q3",
}
_FULL_TEXT_TYPES = {
    "年度报告全文",
    "半年度报告全文",
    "一季度报告全文",
    "三季度报告全文",
}
_DIRTY_WORDS = ("更正", "补充", "更新", "修订", "英文")
_CN_DIGITS = {
    "〇": "0",
    "零": "0",
    "○": "0",
    "Ｏ": "0",
    "O": "0",
    "o": "0",
    "0": "0",
    "一": "1",
    "二": "2",
    "三": "3",
    "四": "4",
    "五": "5",
    "六": "6",
    "七": "7",
    "八": "8",
    "九": "9",
}
_CN_YEAR_RE = re.compile(r"(?<!\d)[〇零○ＯOo0一二三四五六七八九]{4}(?!\d)")
_ASCII_YEAR_RE = re.compile(r"(?<!\d)((?:19|20)\d{2})(?!\d)")
_REPORT_PERIOD_RE = re.compile(r"^(\d{4})(Q1|H1|Q3|A)$")
_EVENT_SCHEMA = {
    "date": pl.Date,
    "symbol": pl.String,
    "event_ar": pl.Float64,
    "event_raw_rank": pl.Float64,
    "event_age_days": pl.Int64,
}


def _as_frame(value: Any) -> pl.DataFrame:
    if isinstance(value, pl.DataFrame):
        return value
    if value is None:
        return pl.DataFrame()
    if isinstance(value, Mapping):
        return pl.DataFrame([dict(value)])
    rows = list(value)
    if not rows:
        return pl.DataFrame()
    if isinstance(rows[0], Mapping):
        return pl.DataFrame([dict(row) for row in rows])
    raise TypeError("records must be a Polars DataFrame, mapping, or sequence of mappings")


def _require_columns(frame: pl.DataFrame, columns: Sequence[str], name: str) -> None:
    missing = [column for column in columns if column not in frame.columns]
    if missing:
        raise ValueError(f"{name} missing columns: {missing}")


def _to_date(value: Any) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            return date.fromisoformat(text[:10])
        except ValueError:
            return None
    result = getattr(value, "date", None)
    if callable(result):
        converted = result()
        if isinstance(converted, datetime):
            return converted.date()
        if isinstance(converted, date):
            return converted
    return None


def _extract_years(title: str) -> list[int]:
    years = {int(match.group(1)) for match in _ASCII_YEAR_RE.finditer(title)}
    for match in _CN_YEAR_RE.finditer(title):
        converted = "".join(_CN_DIGITS[char] for char in match.group())
        if converted.startswith(("19", "20")):
            years.add(int(converted))
    return sorted(years)


def parse_report_period(title: Any, notice_type: Any) -> tuple[int, str] | None:
    """Parse a standard periodic-report carrier; ambiguous/non-standard titles are unknown."""
    text = "" if title is None else str(title)
    carrier = "" if notice_type is None else str(notice_type).strip()
    period = _STANDARD_NOTICE_TYPES.get(carrier)
    if period is None:
        return None
    if any(word in text for word in _DIRTY_WORDS):
        return None
    years = _extract_years(text)
    if len(years) != 1:
        return None
    return years[0], period


def _title_report_period(title: str) -> str | None:
    if "半年度" in title or "半年报" in title or "中期报告" in title:
        return "H1"
    if "一季度报告" in title or "第一季度报告" in title or "一季报" in title:
        return "Q1"
    if "三季度报告" in title or "第三季度报告" in title or "三季报" in title:
        return "Q3"
    if "年度报告" in title or "年度财务报告" in title or "年报" in title:
        return "A"
    return None


def _report_period_candidate(title: Any, notice_type: Any) -> tuple[int, str] | None:
    """Permissive report-like grouping used only to detect an earlier non-standard version."""
    text = "" if title is None else str(title)
    carrier = "" if notice_type is None else str(notice_type)
    if "报告" not in carrier:
        return None
    period = _title_report_period(text)
    if period is None:
        return None
    years = _extract_years(text)
    if len(years) != 1:
        return None
    return years[0], period


def _record_priority(record: Mapping[str, Any]) -> int:
    clean = parse_report_period(record.get("title"), record.get("notice_type")) is not None
    carrier = str(record.get("notice_type") or "")
    full = carrier in _FULL_TEXT_TYPES
    if clean:
        return 0 if full else 1
    if carrier in _STANDARD_NOTICE_TYPES:
        return 2 if full else 3
    return 4


def build_first_notice_events(records: Any) -> list[dict[str, Any]]:
    """Select the first clean periodic-report notice for each symbol x report period."""
    frame = _as_frame(records)
    if frame.height == 0:
        return []
    _require_columns(frame, ("symbol", "title", "notice_type", "notice_date"), "notice records")
    groups: dict[tuple[str, tuple[int, str]], list[dict[str, Any]]] = defaultdict(list)
    for row in frame.iter_rows(named=True):
        candidate = _report_period_candidate(row.get("title"), row.get("notice_type"))
        notice_date = _to_date(row.get("notice_date"))
        symbol = row.get("symbol")
        if candidate is None or notice_date is None or symbol is None:
            continue
        groups[(str(symbol), candidate)].append(
            {
                "symbol": str(symbol),
                "year": candidate[0],
                "period": candidate[1],
                "notice_date": notice_date,
                "title": "" if row.get("title") is None else str(row.get("title")),
                "notice_type": "" if row.get("notice_type") is None else str(row.get("notice_type")),
            }
        )

    output: list[dict[str, Any]] = []
    for (symbol, (year, period)), group in sorted(
        groups.items(), key=lambda item: (item[0][0], item[0][1][0], PERIOD_ORDER[item[0][1][1]])
    ):
        clean = [record for record in group if parse_report_period(record["title"], record["notice_type"]) is not None]
        earliest = min(record["notice_date"] for record in group)
        earliest_records = [record for record in group if record["notice_date"] == earliest]
        clean_at_earliest = [
            record for record in earliest_records if parse_report_period(record["title"], record["notice_type"]) is not None
        ]
        if not clean:
            status = "unknown_no_standard"
            canonical = min(earliest_records, key=_record_priority)
            notice_date = None
        elif clean_at_earliest:
            status = "first"
            canonical = min(clean_at_earliest, key=_record_priority)
            notice_date = earliest
        else:
            status = "unknown_earliest_version"
            canonical = min(earliest_records, key=_record_priority)
            notice_date = None
        output.append(
            {
                "symbol": symbol,
                "report_period": f"{year}{period}",
                "year": year,
                "period": period,
                "notice_date": notice_date,
                "status": status,
                "title": canonical["title"],
                "notice_type": canonical["notice_type"],
                "earliest_notice_date": earliest,
            }
        )
    return output


def assign_reaction_dates(events: Any, trading_days: Sequence[Any]) -> list[dict[str, Any]]:
    """Map notice date D to base B (last trading day <= D) and reaction R (first trading day > D)."""
    days = sorted({converted for value in trading_days if (converted := _to_date(value)) is not None})
    if not days:
        raise ValueError("trading_days must be non-empty")
    frame = _as_frame(events)
    if frame.height == 0:
        return []
    _require_columns(frame, ("notice_date",), "events")
    output: list[dict[str, Any]] = []
    for row in frame.iter_rows(named=True):
        event = dict(row)
        notice_date = _to_date(event.get("notice_date"))
        if notice_date is None:
            event.update(status="unknown_no_notice_date", base_date=None, reaction_date=None)
        else:
            base_index = bisect.bisect_right(days, notice_date) - 1
            reaction_index = bisect.bisect_right(days, notice_date)
            base_date = days[base_index] if base_index >= 0 else None
            reaction_date = days[reaction_index] if reaction_index < len(days) else None
            if base_date is None:
                status = "unknown_no_base_date"
            elif reaction_date is None:
                status = "unknown_no_reaction_date"
            else:
                status = "ok"
            event.update(status=status, base_date=base_date, reaction_date=reaction_date)
        output.append(event)
    return output


def _hs300_returns_map(hs300: Any) -> dict[date, float]:
    if isinstance(hs300, Mapping):
        items = hs300.items()
        output: dict[date, float] = {}
        for key, value in items:
            day = _to_date(key)
            if day is None or value is None:
                continue
            number = float(value)
            if math.isfinite(number):
                output[day] = number
        return output
    frame = _as_frame(hs300)
    _require_columns(frame, ("date", "return"), "hs300")
    output = {}
    for row in frame.iter_rows(named=True):
        day = _to_date(row["date"])
        value = row["return"]
        if day is None or value is None:
            continue
        number = float(value)
        if math.isfinite(number):
            output[day] = number
    return output


def announcement_reactions(prices: Any, hs300: Any, events: Any) -> list[dict[str, Any]]:
    """Compute AR = stock(B->R) - HS300(B->R) for assigned first notices."""
    price_frame = _as_frame(prices)
    _require_columns(price_frame, ("symbol", "date", "close"), "prices")
    price_map: dict[tuple[str, date], float] = {}
    for row in price_frame.iter_rows(named=True):
        day = _to_date(row["date"])
        value = row["close"]
        if day is None or value is None:
            continue
        number = float(value)
        if math.isfinite(number):
            price_map[(str(row["symbol"]), day)] = number
    benchmark = _hs300_returns_map(hs300)
    benchmark_days = sorted(benchmark)
    event_frame = _as_frame(events)
    if event_frame.height == 0:
        return []
    _require_columns(event_frame, ("symbol", "report_period", "notice_date", "reaction_date"), "events")
    output: list[dict[str, Any]] = []
    for row in event_frame.iter_rows(named=True):
        if row.get("status") not in (None, "ok"):
            continue
        base_date = _to_date(row.get("base_date"))
        reaction_date = _to_date(row.get("reaction_date"))
        notice_date = _to_date(row.get("notice_date"))
        symbol = str(row["symbol"])
        if base_date is None or reaction_date is None:
            continue
        start_close = price_map.get((symbol, base_date))
        end_close = price_map.get((symbol, reaction_date))
        left = bisect.bisect_right(benchmark_days, base_date)
        right = bisect.bisect_right(benchmark_days, reaction_date)
        benchmark_period = benchmark_days[left:right]
        if start_close is None or end_close is None or not benchmark_period:
            ar = None
        else:
            benchmark_growth = math.prod(1.0 + benchmark[day] for day in benchmark_period) - 1.0
            ar = end_close / start_close - 1.0 - benchmark_growth
            if not math.isfinite(ar):
                ar = None
        output.append(
            {
                "symbol": symbol,
                "report_period": str(row["report_period"]),
                "notice_date": notice_date,
                "reaction_date": reaction_date,
                "ar": ar,
            }
        )
    output.sort(key=lambda item: (item["reaction_date"], item["symbol"], item["report_period"]))
    return output


def _period_key(report_period: Any) -> tuple[int, int]:
    matched = _REPORT_PERIOD_RE.fullmatch(str(report_period or ""))
    if matched is None:
        return (0, 0)
    return int(matched.group(1)), PERIOD_ORDER[matched.group(2)]


def _percentile_ranks(values: Sequence[float]) -> list[float]:
    count = len(values)
    if count == 0:
        return []
    ordered = sorted(range(count), key=lambda index: values[index])
    ranks = [0.0] * count
    left = 0
    while left < count:
        right = left
        while right + 1 < count and values[ordered[right + 1]] == values[ordered[left]]:
            right += 1
        average_rank = (left + right) / 2.0 + 1.0
        for position in range(left, right + 1):
            ranks[ordered[position]] = average_rank
        left = right + 1
    denominator = max(count - 1, 1)
    return [min(1.0, max(0.0, (rank - 1.0) / denominator)) for rank in ranks]


def event_daily_rank(
    event_rows: Any,
    trading_days: Sequence[Any],
    carry: int = CARRY,
    min_events: int = MIN_EVENTS,
) -> pl.DataFrame:
    """Daily carry-window event rank with symbol/report-period de-duplication."""
    if carry <= 0:
        raise ValueError("carry must be positive")
    if min_events <= 0:
        raise ValueError("min_events must be positive")
    days = sorted({converted for value in trading_days if (converted := _to_date(value)) is not None})
    if not days:
        raise ValueError("trading_days must be non-empty")
    frame = _as_frame(event_rows)
    if frame.height == 0:
        return pl.DataFrame(schema=_EVENT_SCHEMA)
    _require_columns(frame, ("symbol", "report_period", "reaction_date", "ar"), "event rows")
    day_index = {day: index for index, day in enumerate(days)}
    buckets: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for row in frame.iter_rows(named=True):
        reaction_date = _to_date(row.get("reaction_date"))
        if reaction_date is None or reaction_date not in day_index:
            continue
        ar = row.get("ar")
        value = None if ar is None else float(ar)
        if value is not None and not math.isfinite(value):
            value = None
        year, period_order = _period_key(row.get("report_period"))
        buckets[day_index[reaction_date]].append(
            {
                "symbol": str(row["symbol"]),
                "report_period": str(row["report_period"]),
                "year": year,
                "period_order": period_order,
                "ar": value,
                "reaction_index": day_index[reaction_date],
            }
        )

    output: list[dict[str, Any]] = []
    for index, day in enumerate(days):
        candidates: list[dict[str, Any]] = []
        for reaction_index in range(max(0, index - carry + 1), index + 1):
            candidates.extend(buckets.get(reaction_index, ()))
        if not candidates:
            continue
        best_by_symbol: dict[str, dict[str, Any]] = {}
        for candidate in candidates:
            key = (
                candidate["reaction_index"],
                candidate["year"],
                candidate["period_order"],
            )
            current = best_by_symbol.get(candidate["symbol"])
            if current is None or key > current["_rank_key"]:
                best_by_symbol[candidate["symbol"]] = {**candidate, "_rank_key": key}
        chosen = [best_by_symbol[symbol] for symbol in sorted(best_by_symbol)]
        valid = [event for event in chosen if event["ar"] is not None]
        ranks = _percentile_ranks([event["ar"] for event in valid]) if len(valid) >= min_events else []
        if ranks:
            rank_by_id = {id(event): rank for event, rank in zip(valid, ranks, strict=True)}
        else:
            rank_by_id = {}
        for event in chosen:
            output.append(
                {
                    "date": day,
                    "symbol": event["symbol"],
                    "event_ar": event["ar"],
                    "event_raw_rank": rank_by_id.get(id(event)),
                    "event_age_days": index - event["reaction_index"],
                }
            )
    return pl.DataFrame(output, schema=_EVENT_SCHEMA).sort(["date", "symbol"])


def _distribution(values: Sequence[int | float]) -> dict[str, Any]:
    if not values:
        return {"count": 0, "min": None, "p10": None, "median": None, "p90": None, "max": None}
    ordered = sorted(float(value) for value in values)

    def quantile(probability: float) -> float:
        position = (len(ordered) - 1) * probability
        lower = math.floor(position)
        upper = min(lower + 1, len(ordered) - 1)
        return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)

    return {
        "count": len(ordered),
        "min": ordered[0],
        "p10": quantile(0.10),
        "median": quantile(0.50),
        "p90": quantile(0.90),
        "max": ordered[-1],
    }


def _daily_rank_correlation(
    frame: pl.DataFrame,
    left: str,
    right: str,
    *,
    min_pairs: int = MIN_EVENTS,
) -> dict[str, Any]:
    if left not in frame.columns or right not in frame.columns:
        return {"status": "unknown", "reason": "missing_column", "min_pairs": min_pairs}
    pairs = (
        frame.select(
            "date",
            pl.col(left).cast(pl.Float64).alias("_left"),
            pl.col(right).cast(pl.Float64).alias("_right"),
        )
        .filter(
            pl.col("_left").is_not_null()
            & pl.col("_right").is_not_null()
            & pl.col("_left").is_finite()
            & pl.col("_right").is_finite()
        )
    )
    if pairs.height < min_pairs:
        return {"status": "unknown", "reason": "insufficient_pairs", "min_pairs": min_pairs}
    daily = (
        pairs.group_by("date")
        .agg(pl.len().alias("n"), pl.corr("_left", "_right", method="spearman").alias("rho"))
        .filter((pl.col("n") >= min_pairs) & pl.col("rho").is_finite())
    )
    if daily.height == 0:
        return {"status": "unknown", "reason": "no_dates_with_min_pairs", "min_pairs": min_pairs}
    rho = daily["rho"]
    return {
        "status": "ok",
        "min_pairs": min_pairs,
        "n_dates": int(daily.height),
        "n_pairs": int(pairs.height),
        "mean": float(rho.mean()),
        "min": float(rho.min()),
        "max": float(rho.max()),
        "mean_abs": float(rho.abs().mean()),
        "max_abs": float(rho.abs().max()),
    }


def _event_ar_correlations(daily: pl.DataFrame, prices: pl.DataFrame) -> dict[str, Any]:
    if daily.height == 0:
        return {name: {"status": "unknown", "reason": "no_events"} for name in ("momentum_20d", "reversal_5d", "reversal_60d")}
    factors = (
        prices.select("symbol", "date", "close")
        .with_columns(pl.col("close").cast(pl.Float64))
        .sort(["symbol", "date"])
        .with_columns(
            (pl.col("close") / pl.col("close").shift(20).over("symbol") - 1.0).alias("momentum_20d"),
            (-(pl.col("close") / pl.col("close").shift(5).over("symbol") - 1.0)).alias("reversal_5d"),
            (-(pl.col("close") / pl.col("close").shift(60).over("symbol") - 1.0)).alias("reversal_60d"),
        )
        .select("date", "symbol", "momentum_20d", "reversal_5d", "reversal_60d")
    )
    joined = daily.join(factors, on=["date", "symbol"], how="left", validate="1:1")
    return {
        name: _daily_rank_correlation(joined, "event_ar", name)
        for name in ("momentum_20d", "reversal_5d", "reversal_60d")
    }


def _r80_paths(root: Path = R80_ROOT) -> list[Path]:
    return sorted(root.glob("*.parquet"))


def r80_tree_sha256(root: Path = R80_ROOT) -> str:
    """Deterministic aggregate hash over the R80 parquet names and bytes."""
    digest = hashlib.sha256()
    paths = _r80_paths(root)
    for path in paths:
        digest.update(path.relative_to(root).as_posix().encode("utf-8"))
        digest.update(b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def load_r80_records(symbols: Sequence[str], root: Path = R80_ROOT) -> pl.DataFrame:
    paths = _r80_paths(root)
    if len(paths) != R80_FILE_COUNT:
        raise RuntimeError(f"R80 parquet count changed: {len(paths)} != {R80_FILE_COUNT}")
    frames = [
        pl.read_parquet(path, columns=["symbol", "title", "notice_type", "notice_date"])
        for path in paths
    ]
    frame = pl.concat(frames)
    return frame.filter(pl.col("symbol").is_in(list(symbols)))


def _event_status_diagnostics(events: Sequence[Mapping[str, Any]], symbols: Sequence[str]) -> dict[str, Any]:
    status_counts: dict[str, int] = {"first": 0, "unknown_earliest_version": 0, "unknown_no_standard": 0}
    by_period: dict[str, dict[str, Any]] = {}
    for year, period in PERIODS:
        key = f"{year}{period}"
        period_events = [event for event in events if event["year"] == year and event["period"] == period]
        counts = {"first": 0, "unknown_earliest_version": 0, "unknown_no_standard": 0}
        observed_symbols = {event["symbol"] for event in period_events}
        counts["unknown_no_standard"] += len(symbols) - len(observed_symbols)
        for event in period_events:
            counts[event["status"]] = counts.get(event["status"], 0) + 1
        for status, count in counts.items():
            status_counts[status] = status_counts.get(status, 0) + count
        by_period[key] = {
            "symbols": len(symbols),
            "first": counts["first"],
            "coverage": counts["first"] / len(symbols) if symbols else None,
            "unknown_earliest_version": counts["unknown_earliest_version"],
            "unknown_no_standard": counts["unknown_no_standard"],
        }
    expected = len(symbols) * len(PERIODS)
    first = status_counts["first"]
    return {
        "expected_events": expected,
        "first_events": first,
        "event_coverage": first / expected if expected else None,
        "status_counts": status_counts,
        "by_period": by_period,
    }


def _daily_event_diagnostics(
    daily: pl.DataFrame,
    trading_days: Sequence[date],
) -> dict[str, Any]:
    start, end = baseline.r710.runtime.OUTER_WINDOWS["full"]
    window_days = [day for day in trading_days if start <= day <= end]
    if daily.height == 0:
        counts = [0 for _ in window_days]
    else:
        active = (
            daily.filter(pl.col("event_ar").is_not_null())
            .group_by("date")
            .agg(pl.len().alias("n"))
        )
        count_map = dict(zip(active["date"].to_list(), active["n"].to_list(), strict=True))
        counts = [int(count_map.get(day, 0)) for day in window_days]
    days_ge_30 = sum(count >= MIN_EVENTS for count in counts)
    return {
        "window_start": str(start),
        "window_end": str(end),
        "trading_days": len(window_days),
        **_distribution(counts),
        "days_ge_30": days_ge_30,
        "ratio_ge_30": days_ge_30 / len(window_days) if window_days else None,
    }


def _enforce_coverage_gates(event_diagnostics: Mapping[str, Any], daily_diagnostics: Mapping[str, Any]) -> None:
    reasons: list[str] = []
    coverage = event_diagnostics.get("event_coverage")
    if coverage is None or float(coverage) < 0.95:
        reasons.append(f"event_coverage={coverage}")
    valid_stocks = event_diagnostics.get("valid_stocks")
    if valid_stocks is None or int(valid_stocks) < 250:
        reasons.append(f"valid_stocks={valid_stocks}")
    ratio = daily_diagnostics.get("ratio_ge_30")
    if ratio is None or float(ratio) < 0.20:
        reasons.append(f"ratio_ge_30={ratio}")
    if reasons:
        raise RuntimeError("coverage_limited: " + "; ".join(reasons))


def _candidate_fields(loaded: Mapping[str, Any]) -> dict[str, Any]:
    windows: dict[str, Any] = {}
    for window, item in loaded["prepared_by_window"].items():
        fields = item.market_data.fields
        windows[window] = {
            "control_present": CONTROL in fields,
            "candidate_present": CANDIDATE in fields,
            "dates": len(item.market_data.timestamp_labels),
            "symbols": len(item.market_data.symbols),
            "candidate_sha256": loaded["score_binding"][window].get(CANDIDATE),
        }
    return {
        "variant_fields": [CONTROL, CANDIDATE],
        "windows": windows,
        "all_present": all(
            row["control_present"] and row["candidate_present"] for row in windows.values()
        ),
    }


def residualize_event_rank(
    frame: pl.DataFrame,
    raw_rank: str = RAW_RANK_FIELD,
    raw_output: str = RESIDUAL_RAW_FIELD,
    rank_output: str = RESIDUAL_RANK_FIELD,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    return r715.r652._residualize_rank_against_core(frame, raw_rank, raw_output, rank_output)


def candidate_score_expr(
    numerator: pl.Expr,
    denominator: pl.Expr,
    candidate_rank: pl.Expr | None = None,
    candidate_weight: float = WEIGHT,
) -> pl.Expr:
    return r715.r664._composite_score_expr(
        numerator=numerator,
        denominator=denominator,
        candidate_rank=candidate_rank,
        candidate_weight=candidate_weight,
    )


def build_scores() -> tuple[dict[str, Any], dict[str, Any]]:
    panel, base_scores, diagnostics = r715._base_frame()
    dates = sorted(panel["date"].unique().to_list())
    symbols = sorted(panel["symbol"].unique().to_list())
    data = baseline.base()
    prices = data["candidate_panel"].select("symbol", "date", "close")
    records = load_r80_records(symbols)
    events = build_first_notice_events(records)
    period_events = [
        event
        for event in events
        if (event["year"], event["period"]) in PERIOD_SET
    ]
    event_diagnostics = _event_status_diagnostics(period_events, symbols)
    first_events = [event for event in period_events if event["status"] == "first"]
    assigned = assign_reaction_dates(first_events, dates)
    benchmark = baseline.r710.runtime.base._r644()._r554()
    hs300 = benchmark._load_hs300_returns(data["service"])
    reactions = announcement_reactions(prices, hs300, assigned)
    reaction_frame = pl.DataFrame(
        reactions,
        schema={
            "symbol": pl.String,
            "report_period": pl.String,
            "notice_date": pl.Date,
            "reaction_date": pl.Date,
            "ar": pl.Float64,
        },
    ) if reactions else pl.DataFrame(
        schema={
            "symbol": pl.String,
            "report_period": pl.String,
            "notice_date": pl.Date,
            "reaction_date": pl.Date,
            "ar": pl.Float64,
        }
    )
    daily = event_daily_rank(reaction_frame, dates, carry=CARRY, min_events=MIN_EVENTS)
    daily_diagnostics = _daily_event_diagnostics(daily, dates)
    event_diagnostics.update(
        {
            "records_for_symbols": int(records.height),
            "valid_ar_events": int(reaction_frame.filter(pl.col("ar").is_not_null()).height),
            "valid_stocks": int(reaction_frame.filter(pl.col("ar").is_not_null())["symbol"].n_unique()),
        }
    )
    _enforce_coverage_gates(event_diagnostics, daily_diagnostics)

    panel = panel.join(
        base_scores.select("date", "symbol", CONTROL),
        on=["date", "symbol"],
        how="left",
        validate="1:1",
    ).join(
        daily.select("date", "symbol", pl.col("event_raw_rank").alias(RAW_RANK_FIELD)),
        on=["date", "symbol"],
        how="left",
        validate="1:1",
    )
    columns = r715._core_columns()
    numerator, denominator, core_score = r715._core_score(columns)
    cash_valid = pl.col("_r657_rank_cash_quality_residual").is_not_null()
    base_num = numerator + pl.when(cash_valid).then(
        0.25 * pl.col("_r657_rank_cash_quality_residual")
    ).otherwise(0.0)
    base_den = denominator + pl.when(cash_valid).then(0.25).otherwise(0.0)
    checked = panel.with_columns(
        base_num.alias("_r779_base_num"),
        base_den.alias("_r779_base_den"),
        core_score.alias("core_score"),
        (base_num / base_den * 100.0).alias("_r779_base_check"),
    )
    max_diff = float(
        checked.select((pl.col("_r779_base_check") - pl.col(CONTROL)).abs().max()).item() or 0.0
    )
    if max_diff > 1e-10:
        raise RuntimeError(f"R779B baseline reconstruction mismatch: {max_diff}")
    scored = checked.with_columns(pl.col(RAW_RANK_FIELD).cast(pl.Float64))
    scored, residual_diagnostics = residualize_event_rank(scored)
    scored = scored.with_columns(
        candidate_score_expr(
            numerator=pl.col("_r779_base_num"),
            denominator=pl.col("_r779_base_den"),
            candidate_rank=pl.col(RESIDUAL_RANK_FIELD),
        ).alias(CANDIDATE)
    )
    score_frame = scored.select("date", "symbol", CONTROL, CANDIDATE).sort(["date", "symbol"])
    loaded = baseline._prepare_loaded(base_scores)
    prepared: dict[str, Any] = {}
    bindings: dict[str, dict[str, str]] = {}
    for window, original in loaded["prepared_by_window"].items():
        item = loaded["p5"]._extend_prepared_with_panel(original, score_frame, [CANDIDATE])
        prepared[window] = item
        bindings[window] = {
            **loaded["score_binding"][window],
            CANDIDATE: baseline.r630.array_digest(item.market_data.fields[CANDIDATE]),
        }
    loaded["prepared_by_window"] = prepared
    loaded["score_binding"] = bindings
    loaded["panel"] = score_frame

    start, end = baseline.r710.runtime.OUTER_WINDOWS["full"]
    window = scored.filter(pl.col("date").is_between(start, end))
    raw_coverage = float(window.select(pl.col(RAW_RANK_FIELD).is_not_null().mean()).item() or 0.0)
    residual_coverage = float(
        window.select(pl.col(RESIDUAL_RANK_FIELD).is_not_null().mean()).item() or 0.0
    )
    candidate_coverage = float(window.select(pl.col(CANDIDATE).is_not_null().mean()).item() or 0.0)
    diagnostics.update(
        {
            "r80": {
                "root": str(R80_ROOT.relative_to(ROOT)),
                "file_count": len(_r80_paths()),
                "tree_sha256": r80_tree_sha256(),
            },
            "events": event_diagnostics,
            "daily_event_stock_counts": daily_diagnostics,
            "raw_residual_daily_rank_correlation": _daily_rank_correlation(
                window, RAW_RANK_FIELD, RESIDUAL_RANK_FIELD
            ),
            "event_ar_daily_rank_correlations": _event_ar_correlations(daily, prices),
            "residual_diagnostics": residual_diagnostics,
            "baseline_reconstruction_max_abs_diff": max_diff,
            "raw_rank_coverage_full": raw_coverage,
            "residual_rank_coverage_full": residual_coverage,
            "factor_coverage_full": candidate_coverage,
            "candidate_coverage_full": candidate_coverage,
            "quarterly_flags": {"not_applicable": True},
            "industry_breadth": {"not_applicable": True},
        }
    )
    return loaded, diagnostics


def _base_module() -> Any:
    path = ROOT / "scripts/research_r717_industry_profit_breadth.py"
    spec = importlib.util.spec_from_file_location("_r779_r717_base", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("R779B cannot load R717 base")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    module.RESEARCH_ID = RESEARCH_ID
    module.RESEARCH_TYPE = RESEARCH_TYPE
    module.PREFIX = PREFIX
    module.RUNNER = RUNNER
    module.TEST_FILE = TEST_FILE
    module.PLAN = PLAN
    module.RESEARCH_PREREGISTRATION = RESEARCH_PREREGISTRATION
    module.PREREG = PREREG
    module.CONTROL = CONTROL
    module.FACTOR_ID = FACTOR_ID
    module.CANDIDATE = CANDIDATE
    module.DIRECTION = DIRECTION
    module.WEIGHT = WEIGHT
    module.FORMULA = FORMULA
    module.RAW_RANK_FIELD = RAW_RANK_FIELD
    module.LIMITS = LIMITS
    return module


def _module_high(module: Any):
    original = module._module

    def build():
        m = original()
        m.engine.FACTOR_ID = FACTOR_ID
        m.engine.FACTOR_DIRECTION = DIRECTION
        m.engine.RAW_RANK_FIELD = RESIDUAL_RANK_FIELD
        m.engine.SCORE_FIELD = CANDIDATE
        m.engine.BASELINE_SCORE_FIELD = CONTROL
        m.engine.CANDIDATE_VARIANT = CANDIDATE
        m.engine.CANDIDATE_WEIGHT = WEIGHT
        m.engine.VARIANTS = (CONTROL, CANDIDATE)
        m.control_engine.CANDIDATE_VARIANT = m.control_engine.SCORE_FIELD = CONTROL
        return m

    return build


def _report(metrics: dict[str, Any]) -> str:
    point = metrics["selection"]["points"][0]
    lines = [
        "# R779B E2a 财务公告异常反应 20 日延续",
        "",
        FORMULA,
        "",
        f"训练平均年化超额差 {point['mean_incremental_excess_annual']:+.4%}，复合收益差 {point['compounded_incremental_return']:+.4%}。",
        "",
        "|组合|窗口|成本|年化收益|年化超额|最大回撤|Sharpe|Sortino|Calmar|盈亏比|利润因子|胜率|",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in metrics["runs"]:
        profile = row["profile"]

        def fmt(key: str, percent: bool = False, profile=profile) -> str:
            value = profile.get(key)
            if value is None:
                return "unknown"
            return f"{value:.2%}" if percent else f"{value:.2f}"

        lines.append(
            f"|{row['variant']}|{row['window']}|{row['cost']}|"
            f"{fmt('annualized_return', True)}|{fmt('annualized_excess', True)}|"
            f"{fmt('max_drawdown', True)}|{fmt('sharpe')}|{fmt('sortino')}|"
            f"{fmt('calmar')}|{fmt('avg_win_loss_ratio')}|"
            f"{fmt('profit_factor')}|{fmt('win_rate', True)}|"
        )
    lines.extend(["", "## 限制", "", *["- " + item for item in LIMITS], ""])
    return "\n".join(lines) + "\n"


def _study(
    module: Any,
    loaded: dict[str, Any],
    diagnostics: dict[str, Any],
    frozen: dict[str, Any],
    digest: str,
) -> Any:
    runs = module.formal_runs(loaded)
    metrics, attachments, _ = module.analyse(runs)
    metrics["design"] = frozen["parameters"]
    metrics["score_diagnostics"] = diagnostics
    selection = metrics["selection"]
    validation = metrics["validation_confirmation"]
    result = baseline.r708.engine.ResearchResultEnvelope(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        runner=RUNNER,
        runner_sha256=frozen["runner_sha256"],
        preregistration_sha256=digest,
        generated_at=datetime.now().astimezone(),
        conclusion="diagnostic_only",
        metrics=metrics,
        gate_results={
            "new_formal_run_count": 24,
            "active_version": None,
            "selected_variant": selection["selected_variant"],
            "validation_confirmed": validation["validation_confirmed"],
        },
        source_result_hashes=list(frozen["parameters"]["source_results"].values()),
        known_limits=LIMITS,
        negative_knowledge=[
            "E2a 若未通过训练、验证或 full 成本路径，保留为负知识并关闭 E2a/E2b 同族扩展；不扩权、不反向、不扩 20→60 日、不测试 raw↔residual 或行业中性变体。"
        ],
        output_policy=baseline.r710.runtime.output_policy(),
    )
    return baseline.r708.engine.publish_research_artifacts(
        ROOT / "data",
        preregistration_path=module.PREREG,
        result=result,
        markdown=_report(metrics),
        operation=PREFIX + "_published",
        attachments=attachments,
    )


def _diagnostics_summary(diagnostics: Mapping[str, Any]) -> dict[str, Any]:
    """Deterministic, float-stable diagnostics binding for the preregistration."""
    if not diagnostics or "events" not in diagnostics:
        return {}
    events = diagnostics["events"]
    daily = diagnostics["daily_event_stock_counts"]
    rho = diagnostics["raw_residual_daily_rank_correlation"]
    return {
        "event_coverage": events["event_coverage"],
        "first_events": events["first_events"],
        "expected_events": events["expected_events"],
        "valid_stocks": events["valid_stocks"],
        "status_counts": events["status_counts"],
        "days_ge_30": daily["days_ge_30"],
        "ratio_ge_30": daily["ratio_ge_30"],
        "baseline_reconstruction_max_abs_diff": diagnostics["baseline_reconstruction_max_abs_diff"],
        "raw_rank_coverage_full": diagnostics["raw_rank_coverage_full"],
        "residual_rank_coverage_full": diagnostics["residual_rank_coverage_full"],
        "candidate_coverage_full": diagnostics["candidate_coverage_full"],
        "raw_residual_daily_rank_correlation_mean": None
        if rho.get("status") != "ok"
        else round(float(rho["mean"]), 12),
        "r80_tree_sha256": diagnostics["r80"]["tree_sha256"],
        "r80_file_count": diagnostics["r80"]["file_count"],
    }


def preregistration_payload(
    module: Any,
    loaded: dict[str, Any],
    diagnostics: dict[str, Any],
    original_payload: Any,
) -> dict[str, Any]:
    result = original_payload(loaded, diagnostics)
    for key in (
        "r717_runner_sha256",
        "r717_test_sha256",
        "r717_plan_sha256",
        "income_part_sha256",
        "industry_history_sha256",
    ):
        result["input_hashes"].pop(key, None)
    result["input_hashes"].update(
        {
            "r80_tree_sha256": r80_tree_sha256(),
            "r80_file_count": str(len(_r80_paths())),
            "r779b_runner_sha256": baseline.sha256(ROOT / RUNNER),
            "r779b_test_sha256": baseline.sha256(ROOT / TEST_FILE),
            "r779b_plan_sha256": baseline.sha256(ROOT / PLAN),
        }
    )
    result["question"] = (
        "定期报告首发日后首个交易日的异常反应，能否在随后 20 个交易日内延续，"
        "并在 R714 static13_cq 上提供成本后收益增量或风险补偿？"
    )
    result["hypothesis"] = (
        "若盈余公告后漂移存在，首个标准定期报告公告后的异常反应高向 0.05 残差应改善训练三折平均年化超额和复合收益；"
        "若训练增量、validation 确认或 full 成本路径失败，则保留为负知识并关闭 E2a/E2b 同族扩展。"
    )
    result["parameters"]["plan"] = PLAN
    result["parameters"].pop("score_diagnostics", None)
    result["parameters"]["score_diagnostics_summary"] = _diagnostics_summary(diagnostics)
    result["parameters"]["candidate_binding"] = {
        "factor_id": FACTOR_ID,
        "variant": CANDIDATE,
        "direction": DIRECTION,
        "weight": WEIGHT,
        "formula": FORMULA,
    }
    result["falsification_checks"] = [
        "训练选择只看 train：f1/f2/f3 平均增量年化超额 > 0 且三折复合增量收益 > 0 才 selection_eligible；缺失或非有限值不转成零或正。",
        "训练入选后只做一次 validation 确认：validation 绝对超额 > 0 且候选减对照 > 0，否则记 train_selected_validation_unconfirmed 并关闭该 variant；不得用 recent/full 回选。",
        "full 2x 与 3x 相对对照年化超额均须 > 0；若 full Calmar < 对照 Calmar 且 full 2x 年化超额 < 2.0%，记 no_risk_compensation 并关闭；年化超额 ≥ 2.0% 时允许作为高收益/高回撤折中保留复核，不因 MDD 单独淘汰。",
        "硬数据门槛（非收益门禁）：17 期事件覆盖 <95%、有效股票 <250、或每日有效事件股票 ≥30 的交易日 <20%，记 coverage_limited，不发布收益结论。",
        "同族停止：失败后不测试 0.05→0.10、20→60 日携带、方向翻转、raw↔residual、行业中性变体、E2b 或窗口/持有期网格；只有新的数据 vintage 或新机制才重新预注册。",
        "不因单月亏损、单折落后或 IC 未达标增加机械淘汰条件；只做本地历史研究，不联网、不采集新数据、不做定时任务、不加杠杆、不做空、不激活组合、不生成订单。",
    ]
    result["gates"]["known_limits"] = LIMITS
    return baseline.r710.prior.ResearchPreregistration.model_validate(result).model_dump(mode="json")


def _run_main(module: Any, argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    for action in ("design-check", "freeze-preregistration", "preflight", "run"):
        group.add_argument("--" + action, action="store_true")
    args = parser.parse_args(argv)
    loaded, diagnostics = build_scores()
    if args.design_check:
        print(
            json.dumps(
                {
                    "research_id": RESEARCH_ID,
                    "runs": len(module.run_rows(module._module())),
                    "score_fingerprint": baseline.canonical_sha256(loaded["score_binding"]),
                    "event_coverage": diagnostics["events"]["event_coverage"],
                    "first_events": diagnostics["events"]["first_events"],
                    "expected_events": diagnostics["events"]["expected_events"],
                    "valid_stocks": diagnostics["events"]["valid_stocks"],
                    "daily_event_stock_counts": diagnostics["daily_event_stock_counts"],
                    "days_ge_30": diagnostics["daily_event_stock_counts"]["days_ge_30"],
                    "ratio_ge_30": diagnostics["daily_event_stock_counts"]["ratio_ge_30"],
                    "baseline_reconstruction_max_abs_diff": diagnostics[
                        "baseline_reconstruction_max_abs_diff"
                    ],
                    "events": diagnostics["events"],
                    "r80": diagnostics["r80"],
                    "raw_residual_daily_rank_correlation": diagnostics[
                        "raw_residual_daily_rank_correlation"
                    ],
                    "event_ar_daily_rank_correlations": diagnostics[
                        "event_ar_daily_rank_correlations"
                    ],
                    "raw_rank_coverage_full": diagnostics["raw_rank_coverage_full"],
                    "residual_rank_coverage_full": diagnostics["residual_rank_coverage_full"],
                    "candidate_coverage_full": diagnostics["candidate_coverage_full"],
                    "candidate_fields": _candidate_fields(loaded),
                },
                ensure_ascii=False,
            )
        )
        return
    if args.freeze_preregistration:
        raw = (
            json.dumps(
                module.preregistration_payload(loaded, diagnostics),
                ensure_ascii=False,
                sort_keys=True,
                indent=2,
            )
            + "\n"
        ).encode()
        baseline.r710.source.engine._write_immutable(PREREG, raw)
        print(RESEARCH_ID, PREREG)
        return
    frozen = json.loads(PREREG.read_bytes())
    digest = baseline.r710.runtime.verify_sidecar(PREREG)
    current = module.preregistration_payload(loaded, diagnostics)
    if {**current, "created_at": frozen["created_at"]} != frozen:
        raise ValueError("R779B binding drift")
    if args.preflight:
        print(RESEARCH_ID, digest, "preflight pass")
        return
    publication = module.study(loaded, diagnostics, frozen, digest)
    print(publication.ledger_record_id, publication.result_sha256)


def main(argv: list[str] | None = None) -> None:
    module = _base_module()
    module._module = _module_high(module)
    module.build_scores = build_scores
    original_payload = module.preregistration_payload
    module.preregistration_payload = lambda loaded, diagnostics: preregistration_payload(
        module, loaded, diagnostics, original_payload
    )
    module.study = lambda loaded, diagnostics, frozen, digest: _study(
        module, loaded, diagnostics, frozen, digest
    )
    module.report = _report

    def delegate(cli: list[str] | None = None) -> None:
        _run_main(module, cli)

    module.main = delegate
    module.main(argv)


if __name__ == "__main__":
    main()
