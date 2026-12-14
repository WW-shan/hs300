#!/usr/bin/env python3
"""R712 tests analyst coverage retained across consecutive 60-session windows."""

import json
import sys
from collections import Counter, defaultdict
from datetime import date
from hashlib import sha256

import polars as pl
import research_r711_holder_retention as base

ROOT = base.ROOT
RESEARCH_ID = "R712"
RESEARCH_TYPE = "diagnostic_simulation"
PREFIX = "r712_analyst_retention"
RUNNER = "scripts/research_r712_analyst_retention.py"
PLAN = "docs/research-audits/2026-12-15-r712-analyst-retention-plan.md"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r712_analyst_retention_preregistration.json"
)
PREREG = ROOT / RESEARCH_PREREGISTRATION
FACTOR_ID = "r712_raw"
CANDIDATE = "static13_cq_analyst_retention_high_w0p05"
TITLE = "券商持续覆盖度"
FORMULA = "按交易日切分 [t−120,t−60) 和 [t−60,t)，以两窗共同机构数除以前窗机构数。t 收盘可见，次日开盘交易。高向 0.05。前窗为空或两市日档覆盖不可辨时保留对照分。"
QUESTION = "券商持续跟踪能否提高静态组合的成本后收益？"
HYPOTHESIS = "稳定跟踪可能反映基本面信息的持续流入。高向 0.05 提高训练三折平均年化超额和复合收益。"
NEGATIVE = "同一机构不必是同一分析师，机构更名和研报密度变化均会影响留存率。不得按结果反选方向、阈值或权重。"
LIMITS = [
    base.LIMITS[0],
    "R47 留存的是查询日期，缺少原始发布时间，属于 reconstruction_proxy。首版历史样本日档可核对沪深两市均有记录，无法证明供应商逐笔无遗漏。2026-10-14 后两市覆盖未确认。",
    *base.LIMITS[2:],
]


def _broker_panel(dates, symbols, calendar, source):
    # Check archived markets before filtering to the 283-stock observation pool.
    markets, reports = defaultdict(set), defaultdict(set)
    bad, pool = set(), set(symbols)
    duplicates = 0
    for announced, symbol, name, day in source.select(
        "report_date", "symbol", "institution", "partition"
    ).iter_rows():
        markets[day].add((symbol or "").split(".")[-1])
        broker = (name or "").strip()
        if announced != day or broker in {"", "-", "--", "无", "None", "null", "N/A"}:
            bad.add(day)
        elif symbol in pool:
            duplicates += int((symbol, broker) in reports[day])
            reports[day].add((symbol, broker))
    trusted = {d for d, exchanges in markets.items() if exchanges >= {"SH", "SZ"}} - bad
    rows = []
    requested = set(dates)
    usable = empty_denominator = 0
    for i, day in enumerate(calendar):
        if i < 120 or day not in requested or not trusted.issuperset(calendar[i - 120 : i]):
            continue
        usable += 1
        prior = set().union(*(reports[d] for d in calendar[i - 120 : i - 60]))
        recent = set().union(*(reports[d] for d in calendar[i - 60 : i]))
        total = Counter(s for s, _ in prior)
        retained = Counter(s for s, _ in prior & recent)
        empty_denominator += len(pool) - len(total)
        rows.extend((day, s, retained[s] / n) for s, n in total.items())
    frame = pl.DataFrame(
        rows, schema={"date": pl.Date, "symbol": pl.String, "raw": pl.Float64}, orient="row"
    )
    return frame.sort("date", "symbol"), {
        "source_rows": source.height,
        "source_symbols": source["symbol"].n_unique(),
        "both_market_days": sum(exchanges >= {"SH", "SZ"} for exchanges in markets.values()),
        "trusted_days": len(trusted),
        "bad_rows_days": len(bad),
        "incomplete_windows": len(dates) - usable,
        "empty_denominator": empty_denominator,
        "duplicate_symbol_broker_days": duplicates,
    }


def raw_factor(dates: list[date], symbols: list[str]) -> tuple[pl.DataFrame, dict]:
    pool = sha256(b"".join(s.encode() + b"\0" for s in sorted(symbols))).hexdigest()
    if (
        pool != base.POOL_SHA256
        or not dates
        or dates != sorted(set(dates))
        or dates[-1] > base.CUTOFF
    ):
        raise ValueError("Expected R708 pool and ordered historical signal dates")
    directory = ROOT / "data/research/r47_analyst"
    manifest = json.loads((directory / "manifest.json").read_text())
    # The R47 archive binds 1301 sessions. Later partitions lack both-market evidence.
    calendar = sorted(
        date.fromisoformat(p.name[5:])
        for p in (ROOT / "data/kline_index_daily").glob("date=*")
        if "date=2021-06-01" <= p.name <= "date=2026-11-05"
    )
    certified = [d for d in calendar if d <= date(2026, 10, 14)]
    if (
        len(certified) != 1301
        or not set(dates).issubset(calendar)
        or manifest["empty_days"]
        or manifest["failure_count"]
        or manifest["failures"]
        or any(
            manifest[key] != len(certified)
            for key in ("requested_dates", "cached_or_fetched", "nonempty_days")
        )
    ):
        raise ValueError("R712 source calendar does not match R47 manifest")
    paths = [
        directory / f"{d}.parquet" for d in certified if (directory / f"{d}.parquet").is_file()
    ]
    source = (
        pl.scan_parquet(paths, include_file_paths="file")
        .select(
            "report_date",
            "symbol",
            "institution",
            pl.col("file")
            .str.extract(r"(\d{4}-\d{2}-\d{2})\.parquet$")
            .str.to_date()
            .alias("partition"),
        )
        .collect()
    )
    frame, counts = _broker_panel(dates, symbols, calendar, source)
    counts["calendar_sha256"] = sha256(
        b"".join(str(d).encode() + b"\0" for d in calendar)
    ).hexdigest()
    digest = sha256()
    for path in paths:
        digest.update(path.name.encode() + b"\0" + sha256(path.read_bytes()).digest())
    return frame, {
        **counts,
        "source_files": len(paths),
        "source_sha256": digest.hexdigest(),
        "manifest_sha256": sha256((directory / "manifest.json").read_bytes()).hexdigest(),
        "available": frame.height,
        "stock_days": len(dates) * len(symbols),
        "missing_days": len(dates) - frame["date"].n_unique(),
    }


def main(argv=None):
    return base.run_round(sys.modules[__name__], argv)


if __name__ == "__main__":
    main()
