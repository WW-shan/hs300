#!/usr/bin/env python3
"""R580-RP: executable plan for recovering historical HS300 constituents.

Read-only design study. It measures, from the frozen R526 bundle and the local
K-line / factor / instrument / share stores:

* how many historical constituents exist and how much clean K-line they lack;
* how many trading days a staged backfill would have to write (with warm-up);
* whether the adjustment-factor, instrument-master and share-history stores
  also have a coverage gap;
* which provider gates block historical constituents (static source lines);
* what the only known contaminated partitions contain.

It writes immutable preregistration/result artifacts and never touches the
K-line store, the factor store, or any frozen research result.
"""

from __future__ import annotations

import argparse
import bisect
import hashlib
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.factor_research.research_contract import (  # noqa: E402
    ResearchExecutionContext,
    ResearchOutputPolicy,
    ResearchPreregistration,
    ResearchResultEnvelope,
    validate_result_for_preregistration,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)

RESEARCH_ID = "R580-RP2"
RESEARCH_TYPE = "feasibility_probe"
RUNNER = "scripts/research_r580_historical_constituent_recovery_plan.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/"
    "r580_historical_constituent_recovery_plan_v2_2026-12-04_preregistration.json"
)
STEM = "r580_historical_constituent_recovery_plan_v2_2026-12-04"

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / f"{STEM}_result.json"
MARKDOWN = RESEARCH / f"{STEM}_result.md"

R526_BUNDLE = RESEARCH / "r526_unified_pit_bundle_window"
R526_SNAPSHOTS = R526_BUNDLE / "daily_snapshots.parquet"
CURRENT_MEMBERS = DATA / "hs300" / "current_members.json"
ENRICHED = DATA / "kline_daily_enriched"
DAILY = DATA / "kline_daily"
INDEX_DAILY = DATA / "kline_index_daily"
ADJ_FACTOR = DATA / "adj_factor" / "all.parquet"
INSTRUMENTS = DATA / "instruments" / "instruments.parquet"
SHARES = DATA / "financials" / "shares" / "part.parquet"
PROVIDER = ROOT / "backend" / "app" / "plugins" / "akshare" / "provider.py"
PIPELINE = ROOT / "backend" / "app" / "indicators" / "pipeline.py"
KLINE_SYNC = ROOT / "backend" / "app" / "services" / "kline_sync.py"
REPOSITORY = ROOT / "backend" / "app" / "tickflow" / "repository.py"

UPSTREAM_RF = RESEARCH / "r579_historical_constituent_recovery_feasibility_2026-12-04_result.json"
UPSTREAM_SB = RESEARCH / "r579_survivorship_disclosure_2026-12-04_result.json"

CONTAMINATED = (
    "2026-10-15",
    "2026-10-16",
    "2026-10-19",
    "2026-10-20",
    "2026-10-21",
    "2026-10-22",
)
WARMUP_SESSIONS = 60


# ---------------------------------------------------------------- io helpers
def sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def sha256(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def sidecar(path: Path) -> None:
    path.with_name(path.name + ".sha256").write_text(
        f"{sha256(path)}  {path.name}\n", encoding="ascii"
    )


def write_immutable(path: Path, raw: bytes) -> None:
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        raise FileExistsError(f"immutable research artifact already exists: {path.name}")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    if tmp.exists():
        tmp.unlink()
    with tmp.open("xb") as stream:
        stream.write(raw)
        stream.flush()
    tmp.replace(path)
    sidecar(path)


def input_hashes() -> dict[str, str]:
    return {
        "r526_daily_snapshots": sha256(R526_SNAPSHOTS),
        "current_members": sha256(CURRENT_MEMBERS),
        "adj_factor_all": sha256(ADJ_FACTOR),
        "instruments": sha256(INSTRUMENTS),
        "financials_shares": sha256(SHARES),
        "provider_source": sha256(PROVIDER),
        "pipeline_source": sha256(PIPELINE),
        "kline_sync_source": sha256(KLINE_SYNC),
        "repository_source": sha256(REPOSITORY),
        "upstream_r579_rf_result": sha256(UPSTREAM_RF),
        "upstream_r579_sb_result": sha256(UPSTREAM_SB),
    }


# ------------------------------------------------------------- measurements
def current_members() -> tuple[set[str], dict[str, Any]]:
    payload = json.loads(CURRENT_MEMBERS.read_text(encoding="utf-8"))
    rows = payload.get("members") or []
    symbols = {str(row["symbol"]) for row in rows if isinstance(row, dict) and row.get("symbol")}
    return symbols, {
        "source": "data/hs300/current_members.json",
        "count": len(symbols),
        "meta_keys": sorted(key for key in payload if key != "members"),
    }


def partition_dates(directory: Path) -> list[str]:
    return sorted(
        item.name.split("=", 1)[1] for item in directory.glob("date=*") if item.is_dir()
    )


def partition_rows(directory: Path, day: str) -> int:
    path = directory / f"date={day}" / "part.parquet"
    if not path.is_file():
        return 0
    return pl.read_parquet(path, glob=False).height


def partition_symbols(directory: Path, day: str) -> set[str]:
    path = directory / f"date={day}" / "part.parquet"
    if not path.is_file():
        return set()
    return set(pl.read_parquet(path, glob=False, columns=["symbol"])["symbol"].to_list())


def symbols_in_directory(directory: Path, dates: list[str]) -> set[str]:
    frames: list[pl.DataFrame] = []
    for day in dates:
        path = directory / f"date={day}" / "part.parquet"
        if path.is_file():
            frames.append(pl.read_parquet(path, glob=False, columns=["symbol"]))
    if not frames:
        return set()
    return set(pl.concat(frames)["symbol"].unique().to_list())


def line_of(source: Path, needle: str, *, after: int = 0) -> int | None:
    for number, line in enumerate(source.read_text(encoding="utf-8").splitlines(), start=1):
        if number > after and needle in line:
            return number
    return None


def static_provider_gates() -> dict[str, Any]:
    def locate(needle: str, source: Path = PROVIDER) -> dict[str, Any]:
        number = line_of(source, needle)
        return {"source": str(source.relative_to(ROOT)), "needle": needle, "line": number, "found": number is not None}

    def members_gate(anchor: str, block: str) -> dict[str, Any]:
        number = line_of(PROVIDER, anchor)
        if number is None:
            return {"source": "backend/app/plugins/akshare/provider.py", "anchor": anchor, "found": False}
        lines = PROVIDER.read_text(encoding="utf-8").splitlines()
        window = lines[max(0, number - 1) : number + 59]
        hits = [i + max(0, number - 1) + 1 for i, text in enumerate(window) if block in text]
        return {
            "source": "backend/app/plugins/akshare/provider.py",
            "anchor": anchor,
            "anchor_line": number,
            "gate_lines": hits,
            "found": bool(hits),
        }

    daily_start = line_of(PROVIDER, "def get_daily(")
    daily_block = (
        PROVIDER.read_text(encoding="utf-8").splitlines()[daily_start - 1 : daily_start + 70]
        if daily_start
        else []
    )
    daily_has_gate = any(
        token in text for text in daily_block for token in ("_current_hs300_symbols", "membership =")
    )
    return {
        "gates": [
            {
                **locate("def _current_hs300_symbols("),
                "blocks_historical_constituents": True,
                "detail": "returns set(load_current_members().symbols); raises AkShareProviderError on failure",
            },
            {
                **members_gate("def get_adj_factors(", "requested & membership"),
                "blocks_historical_constituents": True,
                "detail": "candidates = sorted(requested & membership)",
            },
            {
                **members_gate("def _get_share_history(", "set(requested) & hs300_universe"),
                "blocks_historical_constituents": True,
                "detail": "requested = sorted(set(requested) & hs300_universe)",
            },
            {
                "source": "backend/app/plugins/akshare/provider.py",
                "anchor": "def get_daily(",
                "anchor_line": daily_start,
                "gate_lines": [],
                "found": daily_start is not None,
                "blocks_historical_constituents": daily_has_gate,
                "detail": "no HS300 membership filter in get_daily(); not a gate",
            },
            {
                **locate("def _current_hs300_symbols() -> list[str]:", ROOT / "backend" / "app" / "backtest" / "factor.py"),
                "blocks_historical_constituents": False,
                "detail": "research-side universe limiter used only when config.hs300 and config.symbols is None",
            },
        ],
        "factor_conversion": {
            **locate("event_factor = previous / current"),
            "detail": "past qfq-factor series are already converted to per-event ex_factor",
        },
        "adj_factor_override_missing": {
            "source": "backend/app/services/kline_sync.py",
            "sync_adj_factor_line": line_of(KLINE_SYNC, "def sync_adj_factor("),
            "daily_batch_line": line_of(KLINE_SYNC, "def sync_and_persist_daily_batch("),
            "detail": "daily batch accepts provider_name override; adj_factor does not",
        },
    }


def degraded_paths() -> dict[str, Any]:
    return {
        "empty_factors_return_raw": {
            "line": line_of(PIPELINE, "if factors.is_empty():"),
            "source": "backend/app/indicators/pipeline.py",
        },
        "apply_only_when_non_empty": {
            "line": line_of(PIPELINE, "if factors is not None and not factors.is_empty():"),
            "source": "backend/app/indicators/pipeline.py",
        },
        "null_ratio_fills_one": {
            "line": line_of(PIPELINE, 'ratio = pl.col("cum_factor")'),
            "source": "backend/app/indicators/pipeline.py",
        },
        "turnover_null_branch": {
            "line": line_of(PIPELINE, 'elif "turnover_rate" in want and "turnover_rate" not in df.columns:'),
            "source": "backend/app/indicators/pipeline.py",
        },
        "quote_ts_snapshot_rule": {
            "source": "backend/app/services/data_integrity.py",
            "line": 199,
            "detail": "non-null quote_ts earlier than 15:00 marks a snapshot defect; null/absent is authoritative",
        },
        "partition_upsert_keep_last": {
            "source": "backend/app/tickflow/repository.py",
            "line": line_of(
                REPOSITORY,
                'subset=["symbol", "date"], keep="last"',
                after=line_of(REPOSITORY, "def _optimistic_upsert_partition(") or 0,
            ),
        },
        "adj_factor_merge_keep_last": {
            "source": "backend/app/services/kline_sync.py",
            "line": line_of(KLINE_SYNC, 'subset=["symbol", "trade_date"], keep="last"'),
        },
    }


def measure() -> dict[str, Any]:
    r526 = pl.read_parquet(R526_SNAPSHOTS, glob=False)
    members, member_meta = current_members()
    all_symbols = set(r526["symbol"].unique().to_list())
    historical = sorted(all_symbols - members)

    enriched_dates = partition_dates(ENRICHED)
    clean_dates = [day for day in enriched_dates if day not in CONTAMINATED]
    clean_symbols = symbols_in_directory(ENRICHED, clean_dates)
    contaminated_symbols = symbols_in_directory(ENRICHED, list(CONTAMINATED))

    with_clean = sorted(set(historical) & clean_symbols)
    without_clean = sorted(set(historical) - clean_symbols)
    without_any = sorted(set(historical) - contaminated_symbols - clean_symbols)
    contaminated_only = sorted((set(historical) & contaminated_symbols) - clean_symbols)

    hist_frame = r526.filter(~pl.col("symbol").is_in(sorted(members)))
    last_seen = hist_frame.group_by("symbol").agg(pl.col("query_date").max().alias("exit_date"))
    first_seen = hist_frame.group_by("symbol").agg(pl.col("query_date").min().alias("entry_date"))
    exit_histogram = {
        str(row[0]): int(row[1])
        for row in last_seen.group_by("exit_date").len().sort("exit_date").iter_rows()
    }
    membership_days = int(hist_frame.height)

    calendar = partition_dates(INDEX_DAILY)
    daily_dates = partition_dates(DAILY)
    exit_by_symbol = dict(zip(last_seen["symbol"].to_list(), last_seen["exit_date"].to_list()))
    entry_by_symbol = dict(zip(first_seen["symbol"].to_list(), first_seen["entry_date"].to_list()))

    def span_rows(warmup: int) -> int:
        total = 0
        for symbol, entry in entry_by_symbol.items():
            position = bisect.bisect_left(calendar, str(entry))
            start = max(0, position - warmup)
            stop = bisect.bisect_right(calendar, str(exit_by_symbol[symbol]))
            total += stop - start
        return total

    # membership gaps (exit then re-enter)
    position = {day: index for index, day in enumerate(sorted(r526["query_date"].unique().to_list()))}
    reentry: list[dict[str, Any]] = []
    for key, frame in hist_frame.group_by("symbol"):
        symbol = key[0] if isinstance(key, tuple) else key
        indexes = sorted(position[day] for day in frame["query_date"].to_list())
        if indexes and len(indexes) != indexes[-1] - indexes[0] + 1:
            reentry.append(
                {
                    "symbol": symbol,
                    "member_days": len(indexes),
                    "span_days": indexes[-1] - indexes[0] + 1,
                }
            )
    reentry.sort(key=lambda item: item["symbol"])

    adj = pl.read_parquet(ADJ_FACTOR, glob=False)
    adj_symbols = set(adj["symbol"].unique().to_list())
    instruments = pl.read_parquet(INSTRUMENTS, glob=False)
    instrument_symbols = set(instruments["symbol"].unique().to_list())
    shares = pl.read_parquet(SHARES, glob=False)
    share_symbols = set(shares["symbol"].unique().to_list())

    contaminated_detail = []
    for day in CONTAMINATED:
        pit = set(
            r526.filter(pl.col("query_date") == date.fromisoformat(day))["symbol"].to_list()
        )
        row_symbols = partition_symbols(ENRICHED, day)
        contaminated_detail.append(
            {
                "date": day,
                "enriched_rows": partition_rows(ENRICHED, day),
                "daily_rows": partition_rows(DAILY, day),
                "intersect_current_members": len(row_symbols & members),
                "intersect_r526_pit": len(row_symbols & pit),
                "r526_pit_members": len(pit),
                "missing_from_partition": sorted(pit - row_symbols),
                "in_index_calendar": day in calendar,
            }
        )

    # tail coverage from the upstream read-only probe (no network here)
    upstream = json.loads(UPSTREAM_RF.read_text(encoding="utf-8"))
    probe_rows = (upstream.get("metrics", {}).get("live_probe", {}) or {}).get("rows", [])
    tail_gaps = []
    for row in probe_rows:
        symbol = row.get("symbol")
        last = row.get("hist_last")
        exit_date = exit_by_symbol.get(symbol)
        if not symbol or not last or not exit_date:
            continue
        gap = max(0, bisect.bisect_right(calendar, str(exit_date)) - bisect.bisect_right(calendar, str(last)))
        tail_gaps.append(
            {
                "symbol": symbol,
                "last_hist_session": str(last),
                "exit_date": str(exit_date),
                "missing_sessions": gap,
            }
        )
    tail_gaps.sort(key=lambda item: item["symbol"])

    return {
        "r526": {
            "rows": int(r526.height),
            "symbols": len(all_symbols),
            "sessions": int(r526["query_date"].n_unique()),
            "first": str(r526["query_date"].min()),
            "last": str(r526["query_date"].max()),
            "sha256": sha256(R526_SNAPSHOTS),
        },
        "current_members": {
            "count": len(members),
            "meta": member_meta,
        },
        "historical_constituents": {
            "count": len(historical),
            "with_clean_kline": with_clean,
            "without_clean_kline": len(without_clean),
            "without_any_kline": without_any,
            "contaminated_only": len(contaminated_only),
        },
        "recovery_workload": {
            "membership_symbol_days": membership_days,
            "planned_rows_no_warmup": span_rows(0),
            "planned_rows_warmup_60": span_rows(60),
            "planned_rows_warmup_120": span_rows(120),
            "warmup_sessions_recommended": WARMUP_SESSIONS,
        },
        "exit_date_histogram": exit_histogram,
        "membership_reentry": reentry,
        "partition_counts": {
            "enriched_total": len(enriched_dates),
            "enriched_clean": len(clean_dates),
            "contaminated_known": len(CONTAMINATED),
            "clean_symbols": len(clean_symbols),
            "daily_total": len(daily_dates),
            "index_calendar": len(calendar),
            "index_first": calendar[0] if calendar else None,
            "index_last": calendar[-1] if calendar else None,
            "daily_first": daily_dates[0] if daily_dates else None,
            "daily_last": daily_dates[-1] if daily_dates else None,
        },
        "adj_factor": {
            "distinct_symbols": len(adj_symbols),
            "historical_with_factor": sorted(set(historical) & adj_symbols),
            "historical_without_factor": len(set(historical) - adj_symbols),
            "current_without_factor": sorted(members - adj_symbols),
        },
        "instruments": {
            "distinct_symbols": len(instrument_symbols),
            "historical_present": len(set(historical) & instrument_symbols),
            "historical_missing": len(set(historical) - instrument_symbols),
            "historical_missing_symbols": sorted(set(historical) - instrument_symbols),
        },
        "shares": {
            "distinct_symbols": len(share_symbols),
            "historical_present": sorted(set(historical) & share_symbols),
            "historical_missing": len(set(historical) - share_symbols),
        },
        "contaminated_partitions": contaminated_detail,
        "tail_coverage_gaps": tail_gaps,
        "static_provider_gates": static_provider_gates(),
        "degraded_paths": degraded_paths(),
        "upstream": {
            "r579_rf_result": {
                "path": str(UPSTREAM_RF.relative_to(ROOT)),
                "sha256": sha256(UPSTREAM_RF),
            },
            "r579_sb_result": {
                "path": str(UPSTREAM_SB.relative_to(ROOT)),
                "sha256": sha256(UPSTREAM_SB),
            },
        },
    }


# ------------------------------------------------------------- preregistration
def ensure_preregistration() -> None:
    hashes = input_hashes()
    if PREREG.exists():
        payload = json.loads(PREREG.read_text(encoding="utf-8"))
        if payload.get("runner_sha256") != sha256(Path(__file__).resolve()):
            raise RuntimeError("R580-RP runner hash no longer matches preregistration")
        for name, expected in hashes.items():
            if payload.get("input_hashes", {}).get(name) != expected:
                raise RuntimeError(f"R580-RP input changed: {name}")
        side = PREREG.with_name(PREREG.name + ".sha256")
        if not side.is_file() or side.read_text(encoding="ascii").split()[0] != sha256(PREREG):
            raise RuntimeError("R580-RP preregistration sidecar invalid")
        return

    prereg = ResearchPreregistration(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        question=(
            "What is the minimal, reversible execution plan that recovers the 160 "
            "historical HS300 constituents into the local K-line and adjustment-factor "
            "stores without rewriting any frozen research evidence?"
        ),
        hypothesis=(
            "Both chains are executable with a provider-level opt-in: the Sina history "
            "payload already carries OHLCV plus amount, the qfq-factor series is already "
            "converted into per-event ex_factor rows, and the only blockers are the two "
            "HS300 membership gates plus one missing provider override argument."
        ),
        study_scope="research_only",
        runner=RUNNER,
        runner_sha256=sha256(Path(__file__).resolve()),
        data_source="project_frozen_r526_bundle_local_stores_and_upstream_read_only_probe",
        input_hashes=hashes,
        parameters={
            "standard_validation": {
                "suite_version": "v1",
                "gbm": {
                    "required": False,
                    "reason": "design/feasibility study; no portfolio return path",
                },
                "parameter_mc": {
                    "required": False,
                    "reason": "no parameter grid is searched",
                },
            },
            "read_only": True,
            "writes_into_kline_store": False,
            "rewrites_frozen_result": False,
            "contaminated_partitions": list(CONTAMINATED),
            "warmup_sessions": WARMUP_SESSIONS,
            "metrics_are_disclosure_only": True,
            "ledger_registration": "deferred_to_supervisor",
        },
        sample={"start": "2018-01-02", "end": "2026-12-02", "sessions_expected": None},
        execution=ResearchExecutionContext(
            matching="not_applicable",
            cost_multiplier=1.0,
            leverage="none",
            max_exposure_pct=1.0,
        ),
        gates={
            "require_r526_membership_300_per_session": True,
            "require_clean_kline_manifest": True,
            "require_no_data_mutation": True,
            "require_static_gate_classification": True,
            "require_no_duplicate_plan_rows": True,
        },
        falsification_checks=[
            "historical_constituent_set_recomputed_from_r526_minus_current",
            "clean_kline_gap_recomputed_from_partitions",
            "adjustment_factor_gap_recomputed_from_disk",
            "instrument_and_share_gap_recomputed_from_disk",
            "planned_row_budget_recomputed_from_index_calendar",
            "provider_gate_lines_located_in_source",
            "degraded_adj_factor_path_located_in_source",
            "no_kline_partition_written",
            "no_frozen_bytes_rewritten",
        ],
        output_policy=ResearchOutputPolicy(),
        created_at=datetime.now().astimezone(),
    )
    raw = (
        json.dumps(prereg.model_dump(mode="json"), ensure_ascii=False, indent=2, sort_keys=True)
        + "\n"
    ).encode("utf-8")
    write_immutable(PREREG, raw)


# ------------------------------------------------------------------- markdown
def render_markdown(metrics: dict[str, Any]) -> str:
    hist = metrics["historical_constituents"]
    work = metrics["recovery_workload"]
    partitions = metrics["partition_counts"]
    adj = metrics["adj_factor"]
    instruments = metrics["instruments"]
    shares = metrics["shares"]
    lines = [
        "# R580-RP2 历史成分股恢复：可执行方案设计",
        "",
        "> 本证据为只读设计研究：**不抓取、不写入任何 K 线 / 复权因子数据，不修改任何冻结结果**。",
        "> 执行细则见 `docs/superpowers/specs/2026-12-04-historical-constituent-recovery-plan.md`。",
        "",
        "## 1. 缺失规模",
        "",
        "| 项 | 值 |",
        "| --- | ---: |",
        f"| R526 symbol / session / row | {metrics['r526']['symbols']} / {metrics['r526']['sessions']} / {metrics['r526']['rows']} |",
        f"| 当前 HS300 名单 | {metrics['current_members']['count']} |",
        f"| 历史成分 | {hist['count']} |",
        f"| 其中有干净 K 线 | {len(hist['with_clean_kline'])}（{', '.join(hist['with_clean_kline'])}） |",
        f"| 其中无干净 K 线 | {hist['without_clean_kline']} |",
        f"| 其中连污染分区也无数据 | {len(hist['without_any_kline'])} |",
        f"| 名单 member-days | {work['membership_symbol_days']:,} |",
        f"| 计划写入行（含 60 日预热） | {work['planned_rows_warmup_60']:,} |",
        "",
        "彻底无 K 线（连污染分区也无）：" + ", ".join(hist["without_any_kline"]),
        "",
        "## 2. 分区与污染",
        "",
        "| 项 | 值 |",
        "| --- | ---: |",
        f"| enriched 分区 / 干净 / 污染 | {partitions['enriched_total']} / {partitions['enriched_clean']} / {partitions['contaminated_known']} |",
        f"| daily 分区 | {partitions['daily_total']} |",
        f"| 指数日历 | {partitions['index_calendar']}（{partitions['index_first']} → {partitions['index_last']}） |",
        "",
        "| date | enriched 行数 | ∩ 当前名单 | ∩ R526 PIT | 在指数日历 |",
        "| --- | ---: | ---: | ---: | :---: |",
    ]
    for item in metrics["contaminated_partitions"]:
        lines.append(
            f"| {item['date']} | {item['enriched_rows']} | {item['intersect_current_members']} "
            f"| {item['intersect_r526_pit']}/{item['r526_pit_members']} | {item['in_index_calendar']} |"
        )
    lines += [
        "",
        "## 3. 第二条约束：复权因子",
        "",
        "| 项 | 值 |",
        "| --- | ---: |",
        f"| adj_factor distinct symbol | {adj['distinct_symbols']} |",
        f"| 历史成分已有因子 | {len(adj['historical_with_factor'])}（{', '.join(adj['historical_with_factor']) or '无'}） |",
        f"| 历史成分缺因子 | {adj['historical_without_factor']} |",
        f"| 当前名单缺因子 | {len(adj['current_without_factor'])}（{', '.join(adj['current_without_factor'])}） |",
        "",
        "## 4. 第三、第四条依赖",
        "",
        "| 依赖 | 覆盖 | 缺口 |",
        "| --- | ---: | ---: |",
        f"| instruments 维表 | {instruments['historical_present']}/{hist['count']} | {instruments['historical_missing']} |",
        f"| financials/shares | {len(shares['historical_present'])}/{hist['count']} | {shares['historical_missing']} |",
        "",
        "## 5. 名单缺口（退出后再入选）",
        "",
    ]
    if metrics["membership_reentry"]:
        lines += ["| symbol | member-days | span-days |", "| --- | ---: | ---: |"]
        for item in metrics["membership_reentry"]:
            lines.append(f"| {item['symbol']} | {item['member_days']} | {item['span_days']} |")
    else:
        lines.append("（无）")
    lines += [
        "",
        "## 6. 上游尾部覆盖缺口（来自 R579-RF 只读探针）",
        "",
    ]
    if metrics["tail_coverage_gaps"]:
        lines += ["| symbol | hist 最后一天 | exit_date | 缺交易日 |", "| --- | --- | --- | ---: |"]
        for item in metrics["tail_coverage_gaps"]:
            lines.append(
                f"| {item['symbol']} | {item['last_hist_session']} | {item['exit_date']} | {item['missing_sessions']} |"
            )
    else:
        lines.append("（探针无记录）")
    lines += [
        "",
        "## 7. 门禁（静态源码定位）",
        "",
        "| 门禁 | 位置 | 拦截历史成分 |",
        "| --- | --- | :---: |",
    ]
    for gate in metrics["static_provider_gates"]["gates"]:
        location = gate.get("gate_lines") or [gate.get("line") or gate.get("anchor_line")]
        rendered = ", ".join(str(value) for value in location if value)
        lines.append(
            f"| {gate.get('anchor') or gate.get('needle')} | {gate.get('source', 'backend/app/plugins/akshare/provider.py')}:{rendered} "
            f"| {gate['blocks_historical_constituents']} |"
        )
    lines += [
        "",
        "## 8. 结论",
        "",
        "`data_gap`：160 只历史成分中有 159 只缺干净 K 线、159 只缺复权因子，",
        "恢复需要新增 provider 级 opt-in（默认关闭）与一次用户批准的抓取/写入。",
        "",
        "## 9. 已知限制",
        "",
        "- 本 runner 不抓取、不写入 K 线或因子存储。",
        "- 上游探针是时点只读观察，不构成永久可用性保证。",
        "- Sina 历史载荷在部分标的上早于 exit_date 断流。",
        "- 缺维表 / 缺股本的标的，换手率与涨跌停类字段会静默为 null。",
        "- exit_date 仅为 R526 数据定义，不是交易所公告语义。",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="compute and print metrics without publishing")
    args = parser.parse_args()

    ensure_preregistration()
    metrics = measure()

    receipt = build_standard_validation_receipt(
        gbm={"status": "not_applicable"},
        parameter_mc={
            "status": "not_applicable",
            "reason": "read-only design study; no parameter search and no return path",
        },
        artifacts=[],
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"standard validation receipt invalid: {checked['errors']}")
    metrics["standard_validation"] = receipt

    hist = metrics["historical_constituents"]
    gates = metrics["static_provider_gates"]["gates"]
    checks = {
        "historical_constituents_160": hist["count"] == 160,
        "clean_kline_gap_159": hist["without_clean_kline"] == 159,
        "adjustment_factor_gap_159": metrics["adj_factor"]["historical_without_factor"] == 159,
        "membership_days_86533": metrics["recovery_workload"]["membership_symbol_days"] == 86533,
        "planned_rows_positive": metrics["recovery_workload"]["planned_rows_warmup_60"] > 0,
        "contaminated_partitions_6": metrics["partition_counts"]["contaminated_known"] == 6,
        "provider_gates_located": all(gate["found"] for gate in gates),
        "daily_is_not_a_gate": not next(
            gate for gate in gates if gate.get("anchor") == "def get_daily("
        )["blocks_historical_constituents"],
        "degraded_paths_located": all(
            item.get("line") for item in metrics["degraded_paths"].values()
        ),
        "upstream_result_hash_verified": metrics["upstream"]["r579_rf_result"]["sha256"]
        == sha256(UPSTREAM_RF),
    }

    result = ResearchResultEnvelope(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        runner=RUNNER,
        runner_sha256=sha256(Path(__file__).resolve()),
        preregistration_sha256=sha256(PREREG),
        generated_at=datetime.now().astimezone(),
        conclusion="data_gap",
        gate_results={"pass": all(checks.values()), "checks": checks},
        metrics=metrics,
        source_result_hashes=[sha256(UPSTREAM_RF), sha256(UPSTREAM_SB)],
        known_limits=[
            "this runner fetches nothing into the K-line or adjustment-factor store; execution requires a separate user approval",
            "clean partitions exclude 6 known contaminated partitions (1 non-trading day + 5 full-market snapshots), which must not be deleted",
            "upstream probe results are point-in-time read-only observations, not a permanent availability guarantee",
            "Sina history can stop before exit_date (observed on 3 of 10 probed symbols)",
            "81 of 160 historical constituents are absent from the instruments master and 159 are absent from the share history, so turnover and price-limit fields stay null for them",
            "5 historical constituents leave and re-enter the index, so a single contiguous membership interval is not valid",
            "a missing adjustment factor silently degrades that symbol to unadjusted prices",
            "ledger registration is deferred to the supervising agent",
        ],
        negative_knowledge=[
            "get_daily() is not an HS300 gate; the belief that it blocks historical constituents is false",
            "the Sina history payload already contains amount, so the null share-amount body does not make OHLCV+amount unrecoverable",
            "the qfq-factor to per-event ex_factor conversion already exists and does not need a new adapter",
            "recovering prices and factors is not sufficient for turnover or price-limit factors: the instrument master and share history are separate gaps",
        ],
        output_policy=ResearchOutputPolicy(),
    )
    errors = validate_result_for_preregistration(
        ResearchPreregistration.model_validate_json(PREREG.read_bytes()),
        result,
        preregistration_sha256=sha256(PREREG),
    )
    if errors:
        raise RuntimeError(f"result/preregistration mismatch: {errors}")

    if args.dry_run:
        print(json.dumps({"metrics": metrics, "gate": checks}, ensure_ascii=False, indent=2, default=str))
        return 0

    raw = (
        json.dumps(result.model_dump(mode="json"), ensure_ascii=False, indent=2, sort_keys=True)
        + "\n"
    ).encode("utf-8")
    write_immutable(RESULT, raw)
    write_immutable(MARKDOWN, render_markdown(metrics).encode("utf-8"))
    print(
        json.dumps(
            {
                "research_id": RESEARCH_ID,
                "result": str(RESULT.relative_to(ROOT)),
                "markdown": str(MARKDOWN.relative_to(ROOT)),
                "gate": {"pass": all(checks.values()), "checks": checks},
                "ledger_registration": "deferred_to_supervisor",
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
