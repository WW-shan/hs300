#!/usr/bin/env python3
"""R579A: read-only K-line partition integrity audit.

This runner never deletes, rewrites, or moves any data file. It inventories
``data/kline_daily`` and ``data/kline_daily_enriched`` partition by partition,
classifies every partition, and publishes a frozen attribution report.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Iterable

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

RESEARCH_TYPE = "attribution"
RESEARCH_ID = "R579A2"
RESEARCH_NAME = "r579_kline_integrity_audit_2026-12-04"
RUNNER = "scripts/research_r579_kline_integrity_audit.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r579_kline_integrity_audit_2026-12-04_preregistration.json"
)
# Dated republication: re-bind the same audit findings to fresh immutable bytes
# after the original publication was overwritten in place.  See REPUBLICATION_NOTE.
SUPERSEDES_RECORD_ID = "lr_408798470682604709fd103a"
SUPERSEDED_RESULT_SHA256 = (
    "ac38e21f38163aef954d2f155c3e8f5476296e1bd45acffe62713801d7554377"
)
OVERWRITTEN_RESULT_SHA256 = (
    "815a940be770c17cb56f06881da129f7db7100c0ac1abab1882d3abf4a5e7c8f"
)
REPUBLICATION_REASON = (
    "Republication R579A2 supersedes ledger record "
    "lr_408798470682604709fd103a (R579A). The original immutable publication was "
    "overwritten in place when the mandatory contract declarations were added; its "
    f"ledger-bound result sha256 {SUPERSEDED_RESULT_SHA256} is unrecoverable, and "
    f"the bytes currently at the old path hash {OVERWRITTEN_RESULT_SHA256}. This "
    "dated artifact re-binds the same audit findings; no metric value changed."
)


DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / f"{RESEARCH_NAME}_result.json"
MARKDOWN = RESEARCH / f"{RESEARCH_NAME}_result.md"
ATTACHMENT_NAME = "r579_kline_integrity_partition_inventory_2026-12-04.csv"

KLINE_DAILY = DATA / "kline_daily"
KLINE_ENRICHED = DATA / "kline_daily_enriched"
KLINE_INDEX = DATA / "kline_index_daily"
CURRENT_MEMBERS = DATA / "hs300" / "current_members.json"

# Frozen classification thresholds (see design doc §3).
FULL_MARKET_ROW_THRESHOLD = 400
PARTIAL_ROW_THRESHOLD = 200
CLASSIFICATION_RULES: dict[str, dict[str, Any]] = {
    "full_market_snapshot": {
        "predicate": f"rows > {FULL_MARKET_ROW_THRESHOLD}",
        "meaning": "partition contains the full market instead of the HS300 panel",
    },
    "non_trading_day": {
        "predicate": (
            "partition date is absent from data/kline_index_daily while still "
            "inside the index store's observed date range"
        ),
        "meaning": "partition date is not a trading day observed by the index store",
    },
    "suspicious_partial": {
        "predicate": f"rows < {PARTIAL_ROW_THRESHOLD}",
        "meaning": "partial partition with fewer rows than any plausible HS300 panel",
    },
    "calendar_coverage_gap": {
        "predicate": "partition date is later than the last date in data/kline_index_daily",
        "meaning": (
            "informational flag: the trading-calendar proxy is stale, so the date "
            "cannot be judged by it; it is not classified as a non-trading day"
        ),
    },
    "date_mismatch": {
        "predicate": "partition name does not match the values in its date column",
        "meaning": "partition metadata inconsistency",
    },
    "normal": {"predicate": "otherwise", "meaning": "rows in [200, 400] on a trading day"},
}
CLASSIFICATION_PRIORITY: tuple[str, ...] = (
    "full_market_snapshot",
    "non_trading_day",
    "suspicious_partial",
    "date_mismatch",
    "normal",
)

KNOWN_ISOLATED_PARTITIONS: tuple[str, ...] = (
    "2026-10-15",
    "2026-10-16",
    "2026-10-19",
    "2026-10-20",
    "2026-10-21",
    "2026-10-22",
)

SYMBOL_PROBE_WINDOW: tuple[str, ...] = tuple(
    f"2026-10-{day:02d}" for day in range(8, 17)
)
SYMBOL_PROBE_SYMBOLS: tuple[str, ...] = ("601059.SH", "002294.SZ")


@dataclass(frozen=True)
class PartitionRow:
    store: str
    date: str
    rows: int
    distinct_symbols: int
    date_unique: int
    date_min: str | None
    date_max: str | None
    date_matches_name: bool
    member_intersection: int
    non_member_symbols: int
    index_partition_exists: bool
    index_rows: int | None
    trading_calendar_status: str
    flags: tuple[str, ...]
    classification: str

    def as_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["flags"] = list(self.flags)
        return payload


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def inventory_digest(root: Path) -> tuple[str, int]:
    """Hash every parquet file path plus its bytes so the audit inputs are bound."""
    paths = sorted(root.glob("date=*/part.parquet"))
    if not paths:
        raise FileNotFoundError(f"no partitions under {root}")
    digest = hashlib.sha256()
    for path in paths:
        rel = path.relative_to(root).as_posix()
        digest.update(rel.encode("utf-8"))
        digest.update(b"\0")
        digest.update(bytes.fromhex(sha256_file(path)))
    return digest.hexdigest(), len(paths)


def partition_paths(root: Path) -> dict[str, Path]:
    return {path.parent.name.removeprefix("date="): path for path in sorted(root.glob("date=*/part.parquet"))}


def index_dates() -> dict[str, int]:
    out: dict[str, int] = {}
    for date, path in partition_paths(KLINE_INDEX).items():
        frame = pl.read_parquet(path, columns=["symbol"])
        out[date] = frame.height
    return out


def load_current_members() -> tuple[set[str], dict[str, Any]]:
    payload = json.loads(CURRENT_MEMBERS.read_text(encoding="utf-8"))
    members = payload.get("members")
    if not isinstance(members, list):
        raise RuntimeError("current_members.json has no members list")
    symbols = {str(item["symbol"]) for item in members}
    meta = {
        "as_of": payload.get("as_of"),
        "source": payload.get("source"),
        "count": payload.get("count"),
        "distinct_symbols": len(symbols),
    }
    return symbols, meta


def classify(
    rows: int,
    index_partition_exists: bool,
    beyond_index_max: bool,
    date_mismatch: bool,
) -> tuple[list[str], str, str]:
    flags: list[str] = []
    if rows > FULL_MARKET_ROW_THRESHOLD:
        flags.append("full_market_snapshot")
    if rows < PARTIAL_ROW_THRESHOLD:
        flags.append("suspicious_partial")
    if index_partition_exists:
        calendar_status = "index_partition_present"
    elif beyond_index_max:
        calendar_status = "beyond_index_max"
        flags.append("calendar_coverage_gap")
    else:
        calendar_status = "index_range_missing"
        flags.append("non_trading_day")
    if date_mismatch:
        flags.append("date_mismatch")
    for name in CLASSIFICATION_PRIORITY:
        if name in flags:
            return flags, name, calendar_status
    return flags, "normal", calendar_status


def inventory_store(
    store_name: str,
    root: Path,
    members: set[str],
    index_rows: dict[str, int],
) -> list[PartitionRow]:
    rows: list[PartitionRow] = []
    index_max = max(index_rows) if index_rows else ""
    for date, path in partition_paths(root).items():
        frame = pl.read_parquet(path, columns=["symbol", "date"])
        symbols = frame["symbol"].cast(pl.String)
        distinct = sorted(set(symbols.to_list()))
        dates = frame["date"].unique().to_list()
        date_min = min(dates).isoformat() if dates else None
        date_max = max(dates).isoformat() if dates else None
        date_matches = len(dates) == 1 and date_min == date
        non_members = sum(1 for symbol in distinct if symbol not in members)
        flags, classification, calendar_status = classify(
            rows=frame.height,
            index_partition_exists=date in index_rows,
            beyond_index_max=date > index_max,
            date_mismatch=not date_matches,
        )
        rows.append(
            PartitionRow(
                store=store_name,
                date=date,
                rows=frame.height,
                distinct_symbols=len(distinct),
                date_unique=len(dates),
                date_min=date_min,
                date_max=date_max,
                date_matches_name=date_matches,
                member_intersection=len(distinct) - non_members,
                non_member_symbols=non_members,
                index_partition_exists=date in index_rows,
                index_rows=index_rows.get(date),
                trading_calendar_status=calendar_status,
                flags=tuple(flags),
                classification=classification,
            )
        )
    return rows


def deep_diagnose(root: Path, date: str, members: set[str]) -> dict[str, Any]:
    path = root / f"date={date}" / "part.parquet"
    frame = pl.read_parquet(path)
    symbols = sorted(frame["symbol"].cast(pl.String).unique().to_list())
    non_members = [symbol for symbol in symbols if symbol not in members]
    payload = {
        "rows": frame.height,
        "distinct_symbols": len(symbols),
        "member_intersection": len(symbols) - len(non_members),
        "non_member_symbols": len(non_members),
        "columns": list(frame.columns),
        "symbol_sample_first10": symbols[:10],
        "non_member_sample_first10": non_members[:10],
        "date_values": sorted(value.isoformat() for value in frame["date"].unique().to_list()),
        "null_counts": {
            column: frame[column].null_count()
            for column in ("open", "high", "low", "close", "volume", "amount")
            if column in frame.columns
        },
    }
    if frame.height <= 5:
        payload["rows_payload"] = frame.to_dicts()
    return payload


def symbol_presence(root: Path, dates: Iterable[str], symbols: Iterable[str]) -> dict[str, Any]:
    wanted_dates = list(dates)
    wanted_symbols = list(symbols)
    out: dict[str, dict[str, Any]] = {
        symbol: {"present_on": [], "missing_on": [], "by_date": {}} for symbol in wanted_symbols
    }
    for date in wanted_dates:
        path = root / f"date={date}" / "part.parquet"
        if not path.is_file():
            for symbol in wanted_symbols:
                out[symbol]["by_date"][date] = {"partition_exists": False, "present": False}
                out[symbol]["missing_on"].append(date)
            continue
        frame = pl.read_parquet(path, columns=["symbol"])
        present = set(frame["symbol"].cast(pl.String).to_list())
        for symbol in wanted_symbols:
            exists = symbol in present
            out[symbol]["by_date"][date] = {"partition_exists": True, "present": exists}
            (out[symbol]["present_on"] if exists else out[symbol]["missing_on"]).append(date)
    return out


def cross_store_consistency(
    daily: list[PartitionRow], enriched: list[PartitionRow]
) -> dict[str, Any]:
    daily_by_date = {row.date: row for row in daily}
    enriched_by_date = {row.date: row for row in enriched}
    common = sorted(set(daily_by_date) & set(enriched_by_date))
    mismatches = [
        {
            "date": date,
            "kline_daily_rows": daily_by_date[date].rows,
            "kline_daily_enriched_rows": enriched_by_date[date].rows,
            "kline_daily_distinct": daily_by_date[date].distinct_symbols,
            "kline_daily_enriched_distinct": enriched_by_date[date].distinct_symbols,
        }
        for date in common
        if daily_by_date[date].rows != enriched_by_date[date].rows
        or daily_by_date[date].distinct_symbols != enriched_by_date[date].distinct_symbols
    ]
    return {
        "partitions_compared": len(common),
        "only_in_kline_daily": sorted(set(daily_by_date) - set(enriched_by_date)),
        "only_in_kline_daily_enriched": sorted(set(enriched_by_date) - set(daily_by_date)),
        "row_or_symbol_mismatches": mismatches,
        "consistent": not mismatches
        and set(daily_by_date) == set(enriched_by_date),
    }


def summarize(rows: list[PartitionRow]) -> dict[str, Any]:
    histogram = Counter(row.rows for row in rows)
    return {
        "partition_count": len(rows),
        "date_range": [rows[0].date, rows[-1].date] if rows else None,
        "row_histogram": {str(key): value for key, value in sorted(histogram.items())},
        "classification_counts": dict(sorted(Counter(row.classification for row in rows).items())),
        "anomalous_partitions": [
            row.as_dict() for row in rows if row.classification != "normal"
        ],
        "date_mismatches": [row.date for row in rows if not row.date_matches_name],
        "calendar_coverage_gap_dates": [
            row.date for row in rows if row.trading_calendar_status == "beyond_index_max"
        ],
        "index_max_date": max((row.date for row in rows if row.index_partition_exists), default=None),
        "max_rows": max((row.rows for row in rows), default=0),
        "min_rows": min((row.rows for row in rows), default=0),
    }


def build_payload() -> tuple[dict[str, Any], bytes]:
    members, member_meta = load_current_members()
    index_rows = index_dates()

    daily = inventory_store("kline_daily", KLINE_DAILY, members, index_rows)
    enriched = inventory_store("kline_daily_enriched", KLINE_ENRICHED, members, index_rows)

    daily_digest, daily_count = inventory_digest(KLINE_DAILY)
    enriched_digest, enriched_count = inventory_digest(KLINE_ENRICHED)
    index_digest, index_count = inventory_digest(KLINE_INDEX)

    anomaly_dates = sorted(
        {row.date for row in daily + enriched if row.classification != "normal"}
    )
    deep = {
        date: {
            "kline_daily": deep_diagnose(KLINE_DAILY, date, members),
            "kline_daily_enriched": deep_diagnose(KLINE_ENRICHED, date, members),
            "index_partition_exists": date in index_rows,
            "index_rows": index_rows.get(date),
        }
        for date in anomaly_dates
    }

    payload: dict[str, Any] = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "question": (
            "Do the kline_daily and kline_daily_enriched stores contain partitions "
            "that are not valid HS300 trading-day panels?"
        ),
        "conclusion": "data_gap" if anomaly_dates else "inconclusive",
        "classification_rules": CLASSIFICATION_RULES,
        "classification_priority": list(CLASSIFICATION_PRIORITY),
        "known_isolated_partitions": list(KNOWN_ISOLATED_PARTITIONS),
        "known_isolated_partitions_all_detected": all(
            date in anomaly_dates for date in KNOWN_ISOLATED_PARTITIONS
        ),
        "current_members": member_meta,
        "inputs": {
            "current_members_sha256": sha256_file(CURRENT_MEMBERS),
            "kline_daily_inventory_sha256": daily_digest,
            "kline_daily_inventory_partitions": daily_count,
            "kline_daily_enriched_inventory_sha256": enriched_digest,
            "kline_daily_enriched_inventory_partitions": enriched_count,
            "kline_index_daily_inventory_sha256": index_digest,
            "kline_index_daily_inventory_partitions": index_count,
        },
        "stores": {
            "kline_daily": summarize(daily),
            "kline_daily_enriched": summarize(enriched),
        },
        "cross_store_consistency": cross_store_consistency(daily, enriched),
        "anomaly_diagnostics": deep,
        "symbol_substitution_probe": {
            "window": list(SYMBOL_PROBE_WINDOW),
            "symbols": list(SYMBOL_PROBE_SYMBOLS),
            "kline_daily": symbol_presence(KLINE_DAILY, SYMBOL_PROBE_WINDOW, SYMBOL_PROBE_SYMBOLS),
            "kline_daily_enriched": symbol_presence(
                KLINE_ENRICHED, SYMBOL_PROBE_WINDOW, SYMBOL_PROBE_SYMBOLS
            ),
        },
        "data_mutation": {
            "performed": False,
            "statement": (
                "Read-only audit: no kline partition file was deleted, rewritten, "
                "moved, or truncated by this runner."
            ),
        },
        "known_limits": [
            "This audit classifies partitions; it does not repair or quarantine them.",
            "The non_trading_day rule relies on data/kline_index_daily as the trading calendar proxy.",
            "Deeper data lineage (who wrote the 2026-10-16..2026-10-22 full-market partitions) is not established here.",
            REPUBLICATION_REASON,
        ],
    }

    csv_lines = [
        "store,date,rows,distinct_symbols,date_unique,date_min,date_max,"
        "date_matches_name,member_intersection,non_member_symbols,"
        "index_partition_exists,index_rows,trading_calendar_status,flags,classification"
    ]
    for row in daily + enriched:
        csv_lines.append(
            ",".join(
                [
                    row.store,
                    row.date,
                    str(row.rows),
                    str(row.distinct_symbols),
                    str(row.date_unique),
                    row.date_min or "",
                    row.date_max or "",
                    str(row.date_matches_name).lower(),
                    str(row.member_intersection),
                    str(row.non_member_symbols),
                    str(row.index_partition_exists).lower(),
                    "" if row.index_rows is None else str(row.index_rows),
                    row.trading_calendar_status,
                    "|".join(row.flags),
                    row.classification,
                ]
            )
        )
    attachment = ("\n".join(csv_lines) + "\n").encode("utf-8")
    return payload, attachment


def verify_sidecar(path: Path) -> str:
    sidecar = path.with_name(path.name + ".sha256")
    if not sidecar.is_file():
        raise RuntimeError(f"missing sidecar: {sidecar}")
    parts = sidecar.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != path.name or parts[0] != sha256_file(path):
        raise RuntimeError(f"invalid sidecar: {sidecar}")
    return parts[0]


def write_immutable(path: Path, raw: bytes) -> None:
    """Create a research artifact once; never overwrite existing bytes."""
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        raise FileExistsError(f"immutable research artifact already exists: {path.name}")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    if tmp.exists():
        tmp.unlink()
    with tmp.open("xb") as stream:
        stream.write(raw)
        stream.flush()
    os.link(tmp, path)
    tmp.unlink()


def freeze_preregistration() -> Path:
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        raise FileExistsError(f"R579A preregistration already exists: {PREREG}")
    daily_digest, daily_count = inventory_digest(KLINE_DAILY)
    enriched_digest, enriched_count = inventory_digest(KLINE_ENRICHED)
    index_digest, index_count = inventory_digest(KLINE_INDEX)
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": (
            "Do the kline_daily and kline_daily_enriched stores contain partitions "
            "that are not valid HS300 trading-day panels?"
        ),
        "hypothesis": (
            "A row-count and trading-calendar audit will isolate every non-HS300 "
            "or non-trading-day partition without modifying any data file."
        ),
        "study_scope": "research_only",
        "runner": Path(__file__).resolve().relative_to(ROOT).as_posix(),
        "runner_sha256": sha256_file(Path(__file__).resolve()),
        "data_source": "project_kline_stores_and_csindex_current_members",
        "input_hashes": {
            "current_members": sha256_file(CURRENT_MEMBERS),
            "kline_daily_inventory": daily_digest,
            "kline_daily_enriched_inventory": enriched_digest,
            "kline_index_daily_inventory": index_digest,
        },
        "parameters": {
            "classification_rules": CLASSIFICATION_RULES,
            "classification_priority": list(CLASSIFICATION_PRIORITY),
            "inventory_partitions": {
                "kline_daily": daily_count,
                "kline_daily_enriched": enriched_count,
                "kline_index_daily": index_count,
            },
            "known_isolated_partitions": list(KNOWN_ISOLATED_PARTITIONS),
            "symbol_probe_window": list(SYMBOL_PROBE_WINDOW),
            "symbol_probe_symbols": list(SYMBOL_PROBE_SYMBOLS),
            "standard_validation": {
                "schema_version": 1,
                "suite_version": "v1",
                "gbm": {
                    "status": "not_applicable",
                    "reason": "Read-only data integrity audit; no portfolio return path.",
                },
                "parameter_mc": {
                    "status": "not_applicable",
                    "reason": "No parameter search or candidate selection is performed.",
                },
                "artifacts": [],
            },
        },
        "sample": {
            "stores": ["data/kline_daily", "data/kline_daily_enriched"],
            "trading_calendar_proxy": "data/kline_index_daily",
            "member_snapshot": "data/hs300/current_members.json",
        },
        "execution": {
            "matching": "not_applicable",
            "cost_multiplier": 1,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "gates": {
            "all_known_isolated_partitions_detected": True,
            "no_data_mutation": True,
            "cross_store_row_counts_consistent": True,
        },
        "falsification_checks": [
            "row_count_over_400_flagged",
            "row_count_under_200_flagged",
            "partition_date_absent_from_index_flagged",
            "partition_date_matches_column_date",
            "cross_store_row_counts_match",
        ],
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    PREREG.parent.mkdir(parents=True, exist_ok=True)
    PREREG.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    PREREG.with_name(PREREG.name + ".sha256").write_text(
        f"{sha256_file(PREREG)}  {PREREG.name}\n", encoding="ascii"
    )
    return PREREG


def render_markdown(payload: dict[str, Any]) -> str:
    lines = [
        f"# {RESEARCH_ID} K 线分区完整性审计（只读）",
        "",
        f"- 研究类型：`{payload['research_type']}`",
        f"- 生成时间：{payload['generated_at']}",
        f"- 结论：`{payload['conclusion']}`",
        "",
        "> **本审计未修改任何数据文件。** 只读取分区、统计行数与分类，不删除、不重写、不移动。",
        "",
        "## 1. 分类规则",
        "",
        "| 分类 | 判定 |",
        "| --- | --- |",
    ]
    for name, rule in payload["classification_rules"].items():
        lines.append(f"| `{name}` | {rule['predicate']} |")
    lines.extend([
        "",
        f"优先级：{' → '.join(f'`{item}`' for item in payload['classification_priority'])}。",
        "",
        "## 2. 汇总",
        "",
        "| 存储 | 分区数 | 日期范围 | 最小行数 | 最大行数 | 分类计数 |",
        "| --- | ---: | --- | ---: | ---: | --- |",
    ])
    for store in ("kline_daily", "kline_daily_enriched"):
        summary = payload["stores"][store]
        lines.append(
            f"| `{store}` | {summary['partition_count']} | "
            f"{summary['date_range'][0]} → {summary['date_range'][1]} | "
            f"{summary['min_rows']} | {summary['max_rows']} | "
            f"{summary['classification_counts']} |"
        )
    lines.extend([
        "",
        f"已知 6 个异常分区是否全部被检出：**{payload['known_isolated_partitions_all_detected']}**。",
        "",
        "日历覆盖缺口（index store 落后于股票 store，**不是**非交易日）：",
    ])
    for store in ("kline_daily", "kline_daily_enriched"):
        gaps = payload["stores"][store]["calendar_coverage_gap_dates"]
        lines.append(f"- `{store}`：{gaps if gaps else '无'}")
    lines.extend([
        "",
        "## 3. 异常分区诊断",
        "",
        "| 日期 | kline_daily 行数 | enriched 行数 | 成员交集 | 非成员数 | index 分区 |",
        "| --- | ---: | ---: | ---: | ---: | --- |",
    ])
    for date, item in sorted(payload["anomaly_diagnostics"].items()):
        daily = item["kline_daily"]
        enriched = item["kline_daily_enriched"]
        lines.append(
            f"| {date} | {daily['rows']} | {enriched['rows']} | "
            f"{daily['member_intersection']} | {daily['non_member_symbols']} | "
            f"{item['index_partition_exists']} ({item['index_rows']}) |"
        )
    lines.extend([
        "",
        "### 3.1 每分区 symbol 样例",
        "",
    ])
    for date, item in sorted(payload["anomaly_diagnostics"].items()):
        daily = item["kline_daily"]
        lines.append(
            f"- `{date}`：columns={len(daily['columns'])}，"
            f"symbol 样例 {daily['symbol_sample_first10']}，"
            f"非成员样例 {daily['non_member_sample_first10']}"
        )
    lines.extend([
        "",
        "## 4. 两库一致性",
        "",
        f"- 比较分区数：{payload['cross_store_consistency']['partitions_compared']}",
        f"- 行数/符号数不一致：{len(payload['cross_store_consistency']['row_or_symbol_mismatches'])}",
        f"- 仅 kline_daily 有：{payload['cross_store_consistency']['only_in_kline_daily']}",
        f"- 仅 enriched 有：{payload['cross_store_consistency']['only_in_kline_daily_enriched']}",
        "",
        "## 5. 代码替代探针（601059.SH / 002294.SZ）",
        "",
        "| 日期 | 601059.SH (daily) | 002294.SZ (daily) | 601059.SH (enriched) | 002294.SZ (enriched) |",
        "| --- | --- | --- | --- | --- |",
    ])
    probe = payload["symbol_substitution_probe"]
    for date in probe["window"]:
        cells = []
        for store in ("kline_daily", "kline_daily_enriched"):
            for symbol in probe["symbols"]:
                by_date = probe[store][symbol]["by_date"].get(date, {})
                cells.append("present" if by_date.get("present") else "missing")
        lines.append(f"| {date} | {' | '.join(cells)} |")
    lines.extend([
        "",
        "## 6. 输入绑定",
        "",
    ])
    for key, value in payload["inputs"].items():
        lines.append(f"- `{key}`：`{value}`")
    lines.extend([
        "",
        "## 7. 已知限制",
        "",
    ])
    lines.extend(f"- {item}" for item in payload["known_limits"])
    lines.extend([
        "",
        "## 8. 复现",
        "",
        "```bash",
        f"backend/.venv/bin/python {Path(__file__).resolve().relative_to(ROOT).as_posix()} --run",
        "```",
        "",
    ])
    return "\n".join(lines)


def publish(payload: dict[str, Any], attachment: bytes) -> dict[str, Any]:
    from app.factor_research.automation import bind_research_evidence
    from app.factor_research.research_contract import (
        ResearchPreregistration,
        ResearchResultEnvelope,
        validate_result_for_preregistration,
    )
    from app.factor_research.standard_validation import (
        build_standard_validation_receipt,
        check_standard_validation_constraints,
    )

    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError(f"R579A result already exists: {RESULT}")
    prereg_hash = verify_sidecar(PREREG)
    prereg = json.loads(PREREG.read_text(encoding="utf-8"))
    receipt = build_standard_validation_receipt(
        {
            "status": "not_applicable",
            "reason": "Read-only data integrity audit; no portfolio return path.",
        },
        {
            "status": "not_applicable",
            "reason": "No parameter search or candidate selection is performed.",
        },
        artifacts=[],
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"standard_validation failed: {checked['errors']}")
    result = ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": RESEARCH_ID,
            "research_type": RESEARCH_TYPE,
            "runner": prereg["runner"],
            "runner_sha256": prereg["runner_sha256"],
            "preregistration_sha256": prereg_hash,
            "generated_at": payload["generated_at"],
            "conclusion": payload["conclusion"],
            "gate_results": {
                "known_isolated_partitions_all_detected": payload[
                    "known_isolated_partitions_all_detected"
                ],
                "cross_store_consistent": payload["cross_store_consistency"]["consistent"],
                "data_mutation": payload["data_mutation"]["performed"],
            },
            "metrics": {
                "standard_validation": receipt,
                "stores": {
                    store: {
                        "partition_count": summary["partition_count"],
                        "min_rows": summary["min_rows"],
                        "max_rows": summary["max_rows"],
                        "classification_counts": summary["classification_counts"],
                        "anomalous_partitions": [
                            {key: row[key] for key in ("date", "rows", "classification", "flags")}
                            for row in summary["anomalous_partitions"]
                        ],
                    }
                    for store, summary in payload["stores"].items()
                },
                "inputs": payload["inputs"],
                "known_limits": payload["known_limits"],
            },
            "source_result_hashes": [
                payload["inputs"]["kline_daily_inventory_sha256"],
                payload["inputs"]["kline_daily_enriched_inventory_sha256"],
                payload["inputs"]["kline_index_daily_inventory_sha256"],
            ],
            "known_limits": payload["known_limits"],
            "negative_knowledge": [
                f"{store}:{row['date']}:{row['classification']}"
                for store, summary in payload["stores"].items()
                for row in summary["anomalous_partitions"]
            ],
            "output_policy": {
                "active_version": None,
                "orders_generated": False,
                "paper_target_generated": False,
                "production_enabled": False,
            },
        }
    )
    result_raw = (
        json.dumps(
            result.model_dump(mode="json"),
            ensure_ascii=False,
            sort_keys=True,
            indent=2,
        )
        + "\n"
    ).encode("utf-8")
    markdown_raw = render_markdown(payload).encode("utf-8")
    prereg_model = ResearchPreregistration.model_validate_json(
        PREREG.read_bytes()
    )
    errors = validate_result_for_preregistration(
        prereg_model, result, preregistration_sha256=prereg_hash
    )
    if errors:
        raise RuntimeError(f"result/preregistration mismatch: {errors}")
    runner_path = ROOT / prereg["runner"]
    if sha256_file(runner_path) != prereg["runner_sha256"]:
        raise RuntimeError("research runner hash no longer matches preregistration")
    attachment_path = RESEARCH / ATTACHMENT_NAME
    write_immutable(RESULT, result_raw)
    try:
        write_immutable(MARKDOWN, markdown_raw)
        write_immutable(attachment_path, attachment)
        record, _created = bind_research_evidence(
            DATA,
            operation="r579a_kline_integrity_audit_published",
            evidence_paths=[RESULT, MARKDOWN, attachment_path],
            research_id=RESEARCH_ID,
            payload={
                "verdict": result.conclusion,
                "reason": REPUBLICATION_REASON,
                "supersedes_record_id": SUPERSEDES_RECORD_ID,
                "input_fingerprints": {
                    "research_type": RESEARCH_TYPE,
                    "preregistration_sha256": prereg_hash,
                    "runner_sha256": prereg["runner_sha256"],
                    "result_sha256": hashlib.sha256(result_raw).hexdigest(),
                    "markdown_sha256": hashlib.sha256(markdown_raw).hexdigest(),
                    "attachments": {
                        ATTACHMENT_NAME: hashlib.sha256(attachment).hexdigest()
                    },
                },
                "metrics": result.metrics,
            },
        )
    except Exception:
        for created in (attachment_path, MARKDOWN, RESULT):
            if created.exists():
                created.unlink()
        raise
    return {
        "result": RESULT.relative_to(ROOT).as_posix(),
        "markdown": MARKDOWN.relative_to(ROOT).as_posix(),
        "result_sha256": hashlib.sha256(result_raw).hexdigest(),
        "markdown_sha256": hashlib.sha256(markdown_raw).hexdigest(),
        "ledger_record_id": record.record_id,
        "supersedes_record_id": SUPERSEDES_RECORD_ID,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args()
    if args.freeze_preregistration:
        path = freeze_preregistration()
        print(json.dumps({"preregistration": path.relative_to(ROOT).as_posix()}))
        return 0
    if args.run:
        payload, attachment = build_payload()
        print(json.dumps(publish(payload, attachment), ensure_ascii=False, indent=2))
        return 0
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
