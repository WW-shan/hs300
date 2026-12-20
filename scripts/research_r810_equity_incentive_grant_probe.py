#!/usr/bin/env python3
"""R810 feasibility probe for draft-to-first-grant equity-incentive notices.

This runner is deliberately a metadata-only probe.  It reads the archived
announcement metadata, establishes a conservative notice-date PIT, and never
loads a price, event-return, IC, or backtest artifact.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.factor_research.research_contract import (  # noqa: E402
    ResearchOutputPolicy,
    ResearchPreregistration,
    ResearchResultEnvelope,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
)

RESEARCH_ID = "R810"
RESEARCH_TYPE = "feasibility_probe"
PREFIX = "r810_equity_incentive_grant_probe"
RUNNER = "scripts/research_r810_equity_incentive_grant_probe.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/"
    "r810_equity_incentive_grant_probe_preregistration.json"
)
PREREG = ROOT / RESEARCH_PREREGISTRATION
PLAN = "docs/research-audits/2026-12-20-r810-equity-incentive-grant-probe-plan.md"
TEST_FILE = "backend/tests/test_research_r810_equity_incentive_grant_probe.py"

R88_DIR = ROOT / "data/research/r88_equity_incentive"
R630_RESULT = ROOT / (
    "data/factor_research/research/"
    "r630_fixed_current_universe_evaluation_result.json"
)
MEMBERSHIP = ROOT / "data/research/r381_membership/daily_snapshots.parquet"
START = date(2022, 5, 5)
END = date(2026, 11, 5)
EXPECTED_COLUMNS = (
    "vendor_code",
    "vendor_name",
    "title",
    "notice_time",
    "url",
    "symbol",
    "notice_date",
)
SYMBOL_RE = re.compile(r"^[0-9]{6}\.(?:SH|SZ|BJ)\.parquet$")
SYMBOL_VALUE_RE = re.compile(r"^[0-9]{6}\.(?:SH|SZ|BJ)$")
ANNOUNCEMENT_ID_RE = re.compile(r"(?:^|[?&])announcementId=([^&#]+)", re.IGNORECASE)
YEAR_RE = re.compile(r"(20\d{2})\s*年")
PHASE_RE = re.compile(r"第\s*[一二三四五六七八九十百零\d]+\s*期")
FORBIDDEN_NAME_TOKENS = ("return", "ic", "backtest")
FORBIDDEN_NAME_RE = re.compile(
    r"(?:^|[_.-])(?:event_returns|returns?|rank_ic|ic|backtest)(?:[_.-]|$)",
    re.IGNORECASE,
)
EVENT_RETURNS_SENTINEL = "event_returns.parquet"
R630_PAIRED_MIN = 30
PAIRING_RATE_MIN = 0.70
INFORMATIVE_DAYS_MIN = 200
INFORMATIVE_SYMBOLS_PER_DAY_MIN = 5
EVENT_SPARSE_DAYS_MIN = 40


def _as_date(value: Any) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def _assert_safe_input(path: Path) -> None:
    """Reject forbidden artifacts before any filesystem read occurs."""
    name = path.name.lower()
    if name == EVENT_RETURNS_SENTINEL:
        raise AssertionError("event_returns.parquet must never be opened or imported")
    if FORBIDDEN_NAME_RE.search(name):
        raise ValueError(f"forbidden research input: {path.name}")


def _sha(path: Path) -> str:
    _assert_safe_input(path)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _jsonable(value: Any) -> Any:
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Path):
        return value.as_posix()
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_jsonable(item) for item in value]
    return value


def _safe_json_dump(payload: Any) -> str:
    return json.dumps(_jsonable(payload), ensure_ascii=False, indent=2, sort_keys=True)


def enumerate_symbol_files(data_dir: Path = R88_DIR) -> list[Path]:
    """Enumerate only the explicitly allowed per-symbol parquet files."""
    data_dir = Path(data_dir)
    if not data_dir.is_dir():
        return []
    files: list[Path] = []
    for child in sorted(data_dir.iterdir(), key=lambda item: item.name):
        if child.is_file() and SYMBOL_RE.fullmatch(child.name):
            _assert_safe_input(child)
            files.append(child)
    return files


def _manifest_path(data_dir: Path) -> Path:
    path = Path(data_dir) / "manifest.json"
    _assert_safe_input(path)
    return path


def load_manifest(data_dir: Path = R88_DIR) -> dict[str, Any]:
    path = _manifest_path(data_dir)
    if not path.is_file():
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid R88 manifest: {path}") from exc
    if not isinstance(value, dict):
        raise ValueError("R88 manifest must be a JSON object")
    return value


def extract_announcement_id(url: Any) -> str | None:
    match = ANNOUNCEMENT_ID_RE.search(str(url or ""))
    return match.group(1) if match else None


def extract_plan_tokens(title: Any) -> dict[str, Any]:
    text = re.sub(r"\s+", "", str(title or ""))
    years = YEAR_RE.findall(text)
    phases = PHASE_RE.findall(text)
    year = years[0] if years else None
    phase = phases[0] if phases else None
    if "股票期权" in text:
        instrument = "股票期权"
    elif "限制性股票" in text:
        instrument = "限制性股票"
    else:
        instrument = None
    parts = [
        f"year={year}" if year else "",
        f"phase={phase}" if phase else "",
        f"instrument={instrument}" if instrument else "",
    ]
    token = ";".join(part for part in parts if part) or None
    return {
        "year": year,
        "phase": phase,
        "instrument": instrument,
        "token": token,
        "distinctive": bool(year or phase),
    }


def extract_plan_token(title: Any) -> str | None:
    return extract_plan_tokens(title)["token"]


def _plan_tokens_match(left: Mapping[str, Any], right: Mapping[str, Any]) -> bool:
    shared = False
    for field in ("year", "phase", "instrument"):
        left_value = left.get(field)
        right_value = right.get(field)
        if left_value is not None and right_value is not None:
            shared = True
            if left_value != right_value:
                return False
    if shared:
        return True
    return not left.get("token") and not right.get("token")


def classify_title(title: Any) -> str:
    """Apply the frozen, ordered title-only classification rules."""
    text = re.sub(r"\s+", "", str(title or ""))
    if not text:
        return "other_or_ambiguous"

    cancellation = ("终止实施", "注销", "回购注销")
    if any(marker in text for marker in cancellation):
        return "cancellation_or_termination"
    if any(marker in text for marker in ("行权", "归属", "解除限售")):
        return "exercise_or_vesting"

    supporting = (
        "摘要",
        "法律意见",
        "独立财务顾问",
        "核查意见",
        "激励对象名单",
        "名单公示",
        "考核管理办法",
    )
    strong_support = ("法律意见", "独立财务顾问", "核查意见", "摘要", "考核管理办法")
    first_completion = (
        "首次授予结果",
        "首次授予登记完成",
        "首次授予完成",
        "首次授予公告",
        "授予完成",
    )
    general_completion = (
        "授予登记完成",
        "授予结果",
    )
    decision = ("决议", "议案", "审议")
    if any(marker in text for marker in strong_support):
        return "supporting_opinion_or_summary"

    if "预留部分授予" in text or "预留授予" in text:
        return "reserved_grant"
    first_grant = any(marker in text for marker in first_completion) or (
        "向激励对象首次授予" in text and not any(marker in text for marker in decision)
    )
    if first_grant:
        return "first_grant_completed"
    general_grant = any(marker in text for marker in general_completion) or (
        "向激励对象授予" in text and not any(marker in text for marker in decision)
    )
    if general_grant:
        return "single_or_general_grant_completed"

    if any(marker in text for marker in supporting):
        return "supporting_opinion_or_summary"
    if "草案修订稿" in text or "激励计划(草案)" in text or "激励计划（草案）" in text:
        return "draft_plan"
    if "草案" in text and "激励计划" in text:
        return "draft_plan"
    return "other_or_ambiguous"


classify_notice_title = classify_title


def _normalise_event(row: Mapping[str, Any], *, source_file: str | None = None) -> dict[str, Any]:
    title = str(row.get("title") or "")
    symbol = str(row.get("symbol") or "").strip()
    notice_date = _as_date(row.get("notice_date"))
    category = str(row.get("category") or classify_title(title))
    plan = extract_plan_tokens(title)
    return {
        "vendor_code": row.get("vendor_code"),
        "vendor_name": row.get("vendor_name"),
        "title": title,
        "notice_time": row.get("notice_time"),
        "url": str(row.get("url") or ""),
        "symbol": symbol,
        "notice_date": notice_date,
        "announcement_id": row.get("announcement_id") or extract_announcement_id(row.get("url")),
        "category": category,
        "plan_token": plan["token"],
        "plan_tokens": plan,
        "source_file": source_file or row.get("source_file"),
    }


def _duplicate_notice_stats(events: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    id_groups: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    same_day_groups: dict[tuple[str, date | None], list[Mapping[str, Any]]] = defaultdict(list)
    for event in events:
        announcement_id = event.get("announcement_id")
        if announcement_id:
            id_groups[str(announcement_id)].append(event)
        same_day_groups[(str(event.get("symbol") or ""), _as_date(event.get("notice_date")))].append(event)
    duplicate_ids = {
        key: len(value) for key, value in sorted(id_groups.items()) if len(value) > 1
    }
    same_day_distinct: dict[str, int] = {}
    for (symbol, notice_date), rows in sorted(
        same_day_groups.items(), key=lambda item: (item[0][0], str(item[0][1]))
    ):
        ids = {str(row.get("announcement_id")) for row in rows if row.get("announcement_id")}
        if len(ids) > 1:
            same_day_distinct[f"{symbol}|{notice_date}"] = len(ids)
    return {
        "duplicate_announcement_ids": duplicate_ids,
        "duplicate_announcement_id_count": len(duplicate_ids),
        "same_day_distinct_notice_groups": same_day_distinct,
        "same_day_distinct_notice_group_count": len(same_day_distinct),
    }


def schema_audit(data_dir: Path = R88_DIR, *, read_rows: bool = True) -> dict[str, Any]:
    """Validate every allowed R88 file and return deterministic metadata facts."""
    data_dir = Path(data_dir)
    manifest = load_manifest(data_dir)
    files = enumerate_symbol_files(data_dir)
    events: list[dict[str, Any]] = []
    empty_files: list[str] = []
    nonempty_files: list[str] = []
    invalid_files: list[dict[str, Any]] = []
    symbol_mismatch_files: list[str] = []
    row_count = 0
    for path in files:
        _assert_safe_input(path)
        if path.stat().st_size == 0:
            empty_files.append(path.name)
            continue
        try:
            schema = pl.read_parquet_schema(path)
        except (OSError, pl.exceptions.PolarsError, ValueError) as exc:  # pragma: no cover - depends on parquet engine diagnostics
            invalid_files.append({"file": path.name, "reason": f"read_schema:{type(exc).__name__}"})
            continue
        columns = tuple(schema.names())
        if not columns:
            empty_files.append(path.name)
            continue
        if set(columns) != set(EXPECTED_COLUMNS) or len(columns) != len(EXPECTED_COLUMNS):
            invalid_files.append(
                {"file": path.name, "reason": "schema_columns", "columns": list(columns)}
            )
            continue
        if not read_rows:
            nonempty_files.append(path.name)
            continue
        frame = pl.read_parquet(path, columns=list(EXPECTED_COLUMNS))
        row_count += frame.height
        if frame.height == 0:
            empty_files.append(path.name)
            continue
        observed_symbols = {
            str(value).strip()
            for value in frame.get_column("symbol").to_list()
            if value is not None and str(value).strip()
        }
        if observed_symbols - {path.stem}:
            symbol_mismatch_files.append(path.name)
            invalid_files.append(
                {
                    "file": path.name,
                    "reason": "symbol_mismatch",
                    "observed_symbols": sorted(observed_symbols),
                }
            )
        nonempty_files.append(path.name)
        events.extend(
            _normalise_event(row, source_file=path.name)
            for row in frame.to_dicts()
        )

    symbols = sorted({event["symbol"] for event in events if event.get("symbol")})
    missing_notice_dates = sum(event.get("notice_date") is None for event in events)
    missing_announcement_ids = sum(not event.get("announcement_id") for event in events)
    manifest_checks = {
        "declared_symbols": manifest.get("symbols"),
        "enumerated_symbol_files": len(files),
        "declared_success_symbols": manifest.get("success_symbols"),
        "declared_nonempty_symbols": manifest.get("nonempty_symbols"),
        "declared_rows": manifest.get("rows"),
        "observed_rows": row_count,
        "symbols_match": manifest.get("symbols") == len(files),
        "success_symbols_match": manifest.get("success_symbols") in (None, len(files)),
        "failure_count_zero": manifest.get("failure_count") in (None, 0),
        "rows_match": manifest.get("rows") == row_count,
    }
    return {
        "data_dir": data_dir.as_posix(),
        "manifest": manifest,
        "manifest_checks": manifest_checks,
        "files": [path.name for path in files],
        "file_count": len(files),
        "expected_columns": list(EXPECTED_COLUMNS),
        "empty_file_count": len(empty_files),
        "empty_files": empty_files,
        "nonempty_file_count": len(nonempty_files),
        "nonempty_files": nonempty_files,
        "invalid_file_count": len(invalid_files),
        "invalid_files": invalid_files,
        "symbol_mismatch_files": symbol_mismatch_files,
        "row_count": row_count,
        "symbols": symbols,
        "missing_notice_date_count": missing_notice_dates,
        "missing_announcement_id_count": missing_announcement_ids,
        "events": events,
        "announcement_id_stats": _duplicate_notice_stats(events),
        "schema_ok": bool(manifest)
        and not invalid_files
        and not symbol_mismatch_files
        and manifest_checks["symbols_match"]
        and manifest_checks["success_symbols_match"]
        and manifest_checks["failure_count_zero"]
        and manifest_checks["rows_match"],
    }


def _event_rows(events: Iterable[Mapping[str, Any]] | pl.DataFrame) -> list[dict[str, Any]]:
    rows = events.to_dicts() if isinstance(events, pl.DataFrame) else list(events)
    return [_normalise_event(row) for row in rows]


def pair_draft_to_first_grant_pit(
    events: Iterable[Mapping[str, Any]] | pl.DataFrame,
    *,
    as_of_date: date = END,
) -> list[dict[str, Any]]:
    """Pair grant completions to earlier drafts without future information."""
    as_of = _as_date(as_of_date)
    if as_of is None:
        raise ValueError("as_of_date must be a valid date")
    rows = [
        event
        for event in _event_rows(events)
        if event.get("notice_date") is not None and event["notice_date"] <= as_of
    ]
    drafts = [row for row in rows if row["category"] == "draft_plan"]
    grants = [
        row
        for row in rows
        if row["category"]
        in {"first_grant_completed", "single_or_general_grant_completed"}
    ]
    output: list[dict[str, Any]] = []
    for grant in sorted(
        grants,
        key=lambda row: (
            row["notice_date"],
            row.get("symbol") or "",
            row.get("announcement_id") or "",
            row.get("title") or "",
        ),
    ):
        grant_plan = grant["plan_tokens"]
        candidates = [
            draft
            for draft in drafts
            if draft.get("symbol") == grant.get("symbol")
            and draft.get("notice_date") <= grant.get("notice_date")
        ]
        if grant_plan["distinctive"] or grant_plan["instrument"]:
            candidates = [
                draft
                for draft in candidates
                if _plan_tokens_match(grant_plan, draft["plan_tokens"])
            ]
        unique_candidate_ids = {
            (draft.get("plan_token"), draft.get("symbol")) for draft in candidates
        }
        if not grant_plan["distinctive"] and len(candidates) > 1:
            status = "ambiguous_plan_identity"
            reason = "multiple active drafts lack a distinct year/phase token"
            draft = None
        elif len(unique_candidate_ids) > 1:
            status = "ambiguous_plan_identity"
            reason = "multiple plan tokens match the grant"
            draft = None
        elif not candidates:
            status = "unmatched"
            reason = "no earlier matching draft on or before grant date"
            draft = None
        else:
            status = "paired"
            reason = "unique strict-past plan identity"
            draft = max(
                candidates,
                key=lambda row: (
                    row.get("notice_date") or date.min,
                    row.get("announcement_id") or "",
                    row.get("title") or "",
                ),
            )
        pit_date = (
            grant["notice_date"] + timedelta(days=1)
            if grant.get("notice_date")
            else None
        )
        output.append(
            {
                "status": status,
                "reason": reason,
                "symbol": grant.get("symbol"),
                "plan_token": grant.get("plan_token"),
                "grant_category": grant.get("category"),
                "grant_date": grant.get("notice_date"),
                "pit_date": pit_date,
                "pit_effective_date": pit_date,
                "grant": grant,
                "draft": draft,
            }
        )
    return output


def _read_r630_symbols(path: Path = R630_RESULT) -> list[str]:
    if not path.is_file():
        return []
    _assert_safe_input(path)
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []
    selected = (
        payload.get("metrics", {}).get("universe", {}).get("selected_symbols")
        if isinstance(payload, Mapping)
        else None
    )
    if isinstance(selected, list) and selected:
        return sorted(
            {
                str(item).strip()
                for item in selected
                if isinstance(item, str) and SYMBOL_VALUE_RE.fullmatch(item.strip())
            }
        )
    return []


def _membership_rows(path: Path = MEMBERSHIP) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if not path.is_file():
        return [], {"available": False, "reason": "membership snapshot missing"}
    _assert_safe_input(path)
    schema = pl.read_parquet_schema(path)
    columns = set(schema.names())
    required = {"query_date", "symbol"}
    if not required.issubset(columns):
        return [], {
            "available": False,
            "reason": "membership schema missing query_date or symbol",
            "columns": sorted(columns),
        }
    frame = pl.read_parquet(path, columns=[column for column in ("query_date", "symbol") if column in columns])
    rows = [
        {"query_date": _as_date(row.get("query_date")), "symbol": str(row.get("symbol") or "")}
        for row in frame.to_dicts()
    ]
    rows = [
        row
        for row in rows
        if START <= row["query_date"] <= END and SYMBOL_VALUE_RE.fullmatch(row["symbol"])
    ]
    return rows, {"available": True, "columns": sorted(columns), "row_count": len(rows)}


def _breadth_for_universe(
    name: str,
    pairs: Sequence[Mapping[str, Any]],
    *,
    fixed_symbols: set[str] | None = None,
    membership_rows: Sequence[Mapping[str, Any]] = (),
    dynamic_daily_filter: bool = True,
    active_calendar_horizon_days: int = 365,
) -> dict[str, Any]:
    if membership_rows:
        members_by_date: dict[date, set[str]] = defaultdict(set)
        for row in membership_rows:
            query_date = _as_date(row.get("query_date"))
            symbol = str(row.get("symbol") or "")
            if query_date is not None and symbol:
                members_by_date[query_date].add(symbol)
        dates = sorted(members_by_date)
        if dynamic_daily_filter:
            universe_symbols = set().union(*members_by_date.values()) if members_by_date else set()
            if fixed_symbols:
                universe_symbols &= set(fixed_symbols)
                members_by_date = {
                    day: symbols & universe_symbols for day, symbols in members_by_date.items()
                }
        else:
            universe_symbols = set(fixed_symbols or set())
    else:
        members_by_date = {}
        dates = []
        universe_symbols = set(fixed_symbols or set())

    paired = [
        pair
        for pair in pairs
        if pair.get("status") == "paired"
        and pair.get("symbol") in universe_symbols
        and START <= (_as_date(pair.get("grant_date")) or date.min) <= END
        and _as_date(pair.get("pit_date")) is not None
    ]
    if not membership_rows and not dates:
        return {
            "universe": name,
            "available": bool(universe_symbols),
            "universe_symbol_count": len(universe_symbols),
            "trading_days": 0,
            "paired_first_grant_events": len(paired),
            "paired_symbols": len({pair["symbol"] for pair in paired}),
            "informative_trading_days_ge_5": None,
            "cumulative_informative_trading_days_ge_5": None,
            "active_state_windows": {"180": None, "252": None},
            "reason": "no trading-date source for fixed universe",
        }

    active_by_date: dict[date, set[str]] = {}
    cumulative_by_date: dict[date, set[str]] = {}
    for trading_date in dates:
        active = {
            str(pair["symbol"])
            for pair in paired
            if 0 <= (trading_date - _as_date(pair.get("pit_date"))).days <= active_calendar_horizon_days
        }
        cumulative = {
            str(pair["symbol"])
            for pair in paired
            if _as_date(pair.get("pit_date")) <= trading_date
        }
        if dynamic_daily_filter and membership_rows:
            active &= members_by_date[trading_date]
            cumulative &= members_by_date[trading_date]
        active_by_date[trading_date] = active
        cumulative_by_date[trading_date] = cumulative

    informative_days = sum(len(active) >= INFORMATIVE_SYMBOLS_PER_DAY_MIN for active in active_by_date.values())
    cumulative_informative_days = sum(
        len(active) >= INFORMATIVE_SYMBOLS_PER_DAY_MIN for active in cumulative_by_date.values()
    )
    window_results: dict[str, Any] = {}
    for horizon in (180, 252):
        checks: list[dict[str, Any]] = []
        for index, trading_date in enumerate(dates):
            window_dates = dates[max(0, index - horizon + 1) : index + 1]
            active_days = [active_by_date[item] for item in window_dates]
            days_ge_5 = sum(len(active) >= INFORMATIVE_SYMBOLS_PER_DAY_MIN for active in active_days)
            symbols_ge_5 = len(set().union(*[active for active in active_days])) if active_days else 0
            checks.append(
                {
                    "as_of": trading_date,
                    "window_trading_days": len(window_dates),
                    "informative_days_ge_5": days_ge_5,
                    "informative_symbols": symbols_ge_5,
                    "event_sparse_pass": days_ge_5 >= EVENT_SPARSE_DAYS_MIN
                    and symbols_ge_5 >= INFORMATIVE_SYMBOLS_PER_DAY_MIN,
                }
            )
        passing = [item for item in checks if item["event_sparse_pass"]]
        window_results[str(horizon)] = {
            "checks": checks,
            "passing_as_of_count": len(passing),
            "event_sparse_min_days": EVENT_SPARSE_DAYS_MIN,
            "event_sparse_min_symbols": INFORMATIVE_SYMBOLS_PER_DAY_MIN,
            "final_check": checks[-1] if checks else None,
        }
    return {
        "universe": name,
        "available": bool(dates),
        "universe_symbol_count": len(universe_symbols),
        "trading_days": len(dates),
        "paired_first_grant_events": len(paired),
        "paired_symbols": len({pair["symbol"] for pair in paired}),
        "informative_trading_days_ge_5": informative_days,
        "cumulative_informative_trading_days_ge_5": cumulative_informative_days,
        "active_calendar_horizon_days": active_calendar_horizon_days,
        "active_state_windows": window_results,
    }


def evaluate_universe_coverage(
    pairs: Sequence[Mapping[str, Any]],
    *,
    r630_result: Path = R630_RESULT,
    membership_path: Path = MEMBERSHIP,
) -> dict[str, Any]:
    fixed_symbols = set(_read_r630_symbols(r630_result))
    membership_rows, membership_meta = _membership_rows(membership_path)
    dynamic_symbols = {str(row["symbol"]) for row in membership_rows}
    considered = [
        pair
        for pair in pairs
        if pair.get("grant_category") in {"first_grant_completed", "single_or_general_grant_completed"}
        and START <= (_as_date(pair.get("grant_date")) or date.min) <= END
    ]
    paired_count = sum(pair.get("status") == "paired" for pair in considered)
    pairing_rate = paired_count / len(considered) if considered else None
    r630_breadth = _breadth_for_universe(
        "R630 frozen current 283",
        pairs,
        fixed_symbols=fixed_symbols,
        membership_rows=membership_rows if fixed_symbols else (),
        dynamic_daily_filter=False,
    )
    return {
        "pairing": {
            "grant_events_considered": len(considered),
            "paired_events": paired_count,
            "ambiguous_events": sum(pair.get("status") == "ambiguous_plan_identity" for pair in considered),
            "unmatched_events": sum(pair.get("status") == "unmatched" for pair in considered),
            "unambiguous_pairing_rate": pairing_rate,
        },
        "r630_283": r630_breadth,
        "r802_422_dynamic": _breadth_for_universe(
            "R802 dynamic historical membership",
            pairs,
            fixed_symbols=dynamic_symbols,
            membership_rows=membership_rows,
        ),
        "r630_symbols": {
            "available": bool(fixed_symbols),
            "count": len(fixed_symbols),
            "expected_count": 283,
            "count_matches_expected": len(fixed_symbols) == 283,
            "source": r630_result.as_posix(),
        },
        "r802_membership": membership_meta
        | {
            "expected_symbol_count": 422,
            "observed_symbol_count": len(dynamic_symbols),
            "count_matches_expected": len(dynamic_symbols) == 422,
        },
    }


def overlap_check(search_roots: Sequence[Path] = ()) -> dict[str, Any]:
    roots = tuple(search_roots) or (
        ROOT / "scripts",
        ROOT / "docs/research-audits",
        ROOT / "data/factor_research/catalog",
        ROOT / "data/factor_research/candidates",
    )
    terms = (
        "repurchase_event_60d",
        "equity_supply_ratio_180d_low",
        "insider_buy_20d",
    )
    excluded = {(ROOT / RUNNER).resolve(), (ROOT / PLAN).resolve()}
    matches: dict[str, list[str]] = {term: [] for term in terms}
    for root in roots:
        if not root.exists():
            continue
        for path in sorted(root.rglob("*")):
            if (
                not path.is_file()
                or path.resolve() in excluded
                or FORBIDDEN_NAME_RE.search(path.name.lower()) is not None
            ):
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            for term in terms:
                if term in text:
                    matches[term].append(path.relative_to(ROOT).as_posix())
    return {
        "terms": terms,
        "matches": {term: sorted(set(paths)) for term, paths in matches.items()},
        "conceptual_distinctness": {
            "r810": "draft-to-first-grant state transition with strict-past plan identity",
            "repurchase_event_60d": "repurchase announcement/event window",
            "equity_supply_ratio_180d_low": "equity supply ratio level/change",
            "insider_buy_20d": "insider purchase event window",
        },
        "empirical_distinctness": "catalog/runners are checked by literal name overlap only; no return or IC comparison is performed",
    }


def design_check(data_dir: Path = R88_DIR) -> dict[str, Any]:
    """Hash the frozen raw inventory without deriving pair or coverage metrics."""
    data_dir = Path(data_dir)
    manifest = _manifest_path(data_dir)
    files = enumerate_symbol_files(data_dir)
    return {
        "research_id": RESEARCH_ID,
        "manifest_sha256": _sha(manifest) if manifest.is_file() else None,
        "files": [{"name": path.name, "sha256": _sha(path)} for path in files],
        "file_count": len(files),
    }


def schema_preflight(data_dir: Path = R88_DIR) -> dict[str, Any]:
    """Run schema/empty-file checks only; pairing is reserved for ``--run``."""
    payload = schema_audit(data_dir, read_rows=True)
    payload.pop("events", None)
    payload["raw_hashes"] = design_check(data_dir)
    return payload


def deterministic_metadata_audit(
    *,
    data_dir: Path = R88_DIR,
    as_of_date: date = END,
    r630_result: Path = R630_RESULT,
    membership_path: Path = MEMBERSHIP,
) -> dict[str, Any]:
    audit = schema_audit(data_dir)
    pairs = pair_draft_to_first_grant_pit(audit["events"], as_of_date=as_of_date)
    coverage = evaluate_universe_coverage(
        pairs,
        r630_result=r630_result,
        membership_path=membership_path,
    )
    coverage["overlap"] = overlap_check()
    return {
        "research_id": RESEARCH_ID,
        "cutoff": str(as_of_date),
        "pit_effective_rule": "notice_date + 1 calendar day; trading-day matching is conservative and not inferred",
        "schema": {key: value for key, value in audit.items() if key != "events"},
        "classification_counts": dict(Counter(event["category"] for event in audit["events"])),
        "pairs": pairs,
        "coverage": coverage,
    }


def _gate_evaluation(coverage: Mapping[str, Any]) -> dict[str, Any]:
    pairing = coverage.get("pairing", {})
    fixed = coverage.get("r630_283", {})
    rate = pairing.get("unambiguous_pairing_rate")
    paired = int(fixed.get("paired_first_grant_events") or 0)
    informative = fixed.get("informative_trading_days_ge_5")
    checks = {
        "unambiguous_pairing_rate_ge_0_70": rate is not None and rate >= PAIRING_RATE_MIN,
        "r630_paired_first_grant_events_ge_30": paired >= R630_PAIRED_MIN,
        "r630_informative_trading_days_ge_200": informative is not None and informative >= INFORMATIVE_DAYS_MIN,
        "r630_informative_symbols_per_day_ge_5": INFORMATIVE_SYMBOLS_PER_DAY_MIN >= 5,
    }
    unknown = rate is None or informative is None or not fixed.get("available", False)
    if unknown:
        conclusion = "diagnostic_only"
    elif all(checks.values()):
        conclusion = "watch_only"
    else:
        conclusion = "rejected"
    return {
        "checks": checks,
        "thresholds": {
            "unambiguous_pairing_rate": PAIRING_RATE_MIN,
            "r630_paired_first_grant_events": R630_PAIRED_MIN,
            "informative_trading_days": INFORMATIVE_DAYS_MIN,
            "informative_symbols_per_day": INFORMATIVE_SYMBOLS_PER_DAY_MIN,
        },
        "conclusion": conclusion,
        "restart_conditions": [
            "restore the authenticated R88 per-symbol archive and manifest",
            "provide a frozen R630 283-symbol list and R802 daily membership snapshot",
            "rerun the same runner with cutoff 2026-11-05 after any input repair",
            "do not use future termination notices to resolve an earlier plan identity",
        ],
    }


def preregistration_payload(metrics: Mapping[str, Any] | None = None) -> dict[str, Any]:
    input_hashes: dict[str, str] = {}
    candidates = {
        "r810_runner_sha256": ROOT / RUNNER,
        "r810_test_sha256": ROOT / TEST_FILE,
        "r810_plan_sha256": ROOT / PLAN,
        "r88_manifest_sha256": _manifest_path(R88_DIR),
        "r630_result_sha256": R630_RESULT,
        "r802_membership_sha256": MEMBERSHIP,
    }
    for key, path in candidates.items():
        if path.is_file():
            input_hashes[key] = _sha(path)
    standard_validation = {
        "suite_version": "v1",
        "gbm": {
            "required": False,
            "status": "not_applicable",
            "reason": "Metadata feasibility probe without return simulation.",
        },
        "parameter_mc": {
            "status": "not_applicable",
            "reason": "No parameter optimization.",
        },
    }
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": "相较只有草案的股权激励计划，实际完成首次授予是否具备可审计的原始公告链、稳定计划身份与足够覆盖率以构造严格过去状态转换？",
        "hypothesis": "若原始公告链能在严格过去口径下稳定配对且覆盖达门槛，则后续统计研究可预注册；否则只能保留诊断结论并记录重启条件。",
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": _sha(ROOT / RUNNER),
        "data_source": "project",
        "input_hashes": input_hashes,
        "parameters": {
            "plan": PLAN,
            "cutoff": str(END),
            "start": str(START),
            "pit_effective_rule": "notice_date + 1 day",
            "classification": "frozen deterministic title rules",
            "standard_validation": standard_validation,
        },
        "sample": {
            "archive": "data/research/r88_equity_incentive",
            "expected_symbol_files": 459,
            "universes": ["R630 frozen current 283", "R802 dynamic historical 422"],
            "window": {"start": str(START), "end": str(END)},
        },
        "execution": {
            "matching": "not_applicable",
            "cost_multiplier": 1.0,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "gates": {
            "feasibility": {
                "unambiguous_pairing_rate_min": PAIRING_RATE_MIN,
                "r630_paired_first_grant_events_min": R630_PAIRED_MIN,
                "informative_trading_days_with_ge_5_active_granted_firms_min": INFORMATIVE_DAYS_MIN,
                "informative_symbols_per_day_min": INFORMATIVE_SYMBOLS_PER_DAY_MIN,
                "event_sparse_taxonomy": {
                    "min_informative_trading_days": EVENT_SPARSE_DAYS_MIN,
                    "min_informative_symbols_per_day": INFORMATIVE_SYMBOLS_PER_DAY_MIN,
                },
            },
            "known_limits": [
                "notice_time semantics are not treated as intraday publication time",
                "R802 daily membership is a reconstruction proxy when supplied",
                "title classification is metadata evidence, not proof of document contents",
            ],
        },
        "falsification_checks": [
            "future termination notices cannot alter a past pair",
            "legal opinions, summaries, decisions, reserved grants and vesting events cannot count as first-grant completion",
            "duplicate announcementId and same-day distinct notices remain separately reported",
            "forbidden return/IC/backtest inputs are rejected before reads",
        ],
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
        "created_at": "2026-12-20T00:00:00+00:00",
    }


def _verify_sidecar(path: Path) -> str:
    sidecar = path.with_name(path.name + ".sha256")
    _assert_safe_input(path)
    _assert_safe_input(sidecar)
    if not sidecar.is_file():
        raise RuntimeError(f"missing preregistration sidecar: {sidecar}")
    expected_parts = sidecar.read_text(encoding="ascii").strip().split()
    if not expected_parts or not re.fullmatch(r"[0-9a-f]{64}", expected_parts[0]):
        raise RuntimeError(f"invalid preregistration sidecar: {sidecar}")
    actual = _sha(path)
    if actual != expected_parts[0]:
        raise RuntimeError(f"preregistration sidecar mismatch: {path}")
    return actual


def _write_immutable(path: Path, payload: bytes) -> None:
    _assert_safe_input(path)
    if path.exists():
        raise RuntimeError(f"refusing to overwrite existing file: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)


def _verify_origin_main() -> None:
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    origin = subprocess.check_output(
        ["git", "rev-parse", "origin/main"], cwd=ROOT, text=True
    ).strip()
    if head != origin:
        raise RuntimeError("--run requires HEAD == origin/main")


def _render_markdown(audit: Mapping[str, Any], gates: Mapping[str, Any]) -> str:
    schema = audit.get("schema", {})
    coverage = audit.get("coverage", {})
    return "\n".join(
        [
            "# R810 Equity Incentive Grant Probe Result",
            "",
            f"- Cutoff: `{END}`; PIT effective rule: `notice_date + 1 day`.",
            f"- Archive files: `{schema.get('file_count', 0)}`; non-empty: `{schema.get('nonempty_file_count', 0)}`; rows: `{schema.get('row_count', 0)}`.",
            f"- Unambiguous pairing rate: `{coverage.get('pairing', {}).get('unambiguous_pairing_rate')}`.",
            f"- Conclusion: **{gates.get('conclusion')}**.",
            "",
            "This is a metadata feasibility probe only; it does not simulate prices, returns, or IC.",
            "",
        ]
    )


def freeze_preregistration() -> Path:
    payload = preregistration_payload()
    validated = ResearchPreregistration.model_validate(payload)
    raw = (_safe_json_dump(validated.model_dump(mode="json")) + "\n").encode("utf-8")
    _write_immutable(PREREG, raw)
    sidecar = PREREG.with_name(PREREG.name + ".sha256")
    _write_immutable(sidecar, f"{hashlib.sha256(raw).hexdigest()}  {PREREG.name}\n".encode("ascii"))
    return PREREG


def preflight() -> dict[str, Any]:
    prereg_hash = _verify_sidecar(PREREG)
    prereg = ResearchPreregistration.model_validate_json(PREREG.read_text(encoding="utf-8"))
    return {"preregistration_sha256": prereg_hash, "research_id": prereg.research_id}


def run_probe() -> dict[str, Any]:
    prereg_hash = _verify_sidecar(PREREG)
    _verify_origin_main()
    prereg = ResearchPreregistration.model_validate_json(PREREG.read_text(encoding="utf-8"))
    audit = deterministic_metadata_audit()
    gates = _gate_evaluation(audit["coverage"])
    receipt = build_standard_validation_receipt(
        {"status": "not_applicable", "required": False},
        {"status": "not_applicable", "reason": "No parameter optimization."},
        artifacts=[],
    )
    result = ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": RESEARCH_ID,
            "research_type": RESEARCH_TYPE,
            "runner": RUNNER,
            "runner_sha256": _sha(ROOT / RUNNER),
            "preregistration_sha256": prereg_hash,
            "generated_at": datetime.now(UTC).isoformat(),
            "conclusion": gates["conclusion"],
            "gate_results": gates,
            "metrics": {**audit["coverage"], "standard_validation": receipt},
            "source_result_hashes": [],
            "formal_evidence": None,
            "known_limits": list(prereg.gates.get("known_limits", [])),
            "negative_knowledge": [
                "No price, stock-return, IC, or backtest artifact was read.",
                "A title match does not establish that a grant legally completed.",
            ],
            "output_policy": ResearchOutputPolicy().model_dump(),
        }
    )
    from app.factor_research.research_contract import publish_research_artifacts

    published = publish_research_artifacts(
        ROOT / "data",
        preregistration_path=PREREG,
        result=result,
        markdown=_render_markdown(audit, gates),
        operation="R810 equity incentive grant feasibility probe",
    )
    return {"result": result.model_dump(mode="json"), "published": asdict(published)}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--design-check", action="store_true")
    parser.add_argument("--schema-preflight", action="store_true")
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args(argv)
    selected = sum(
        bool(getattr(args, name))
        for name in ("design_check", "schema_preflight", "freeze_preregistration", "preflight", "run")
    )
    if selected != 1:
        parser.error("select exactly one operation")
    if args.design_check:
        payload = design_check(R88_DIR)
    elif args.schema_preflight:
        payload = schema_preflight(R88_DIR)
    elif args.freeze_preregistration:
        payload = {"preregistration": freeze_preregistration().as_posix()}
    elif args.preflight:
        payload = preflight()
    else:
        payload = run_probe()
    print(_safe_json_dump(payload))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
