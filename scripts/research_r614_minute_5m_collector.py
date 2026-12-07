#!/usr/bin/env python3
"""R614: append-only HS300 5-minute research collector.

This runner is non-return research infrastructure.  It collects raw 5-minute
bars into a dedicated research store and never writes the 1-minute product
store, financial data, orders, paper targets, or production settings.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import random
import sys
import tempfile
import time
from datetime import date, datetime, time as dtime, timedelta
from pathlib import Path
from typing import Any, Mapping, Sequence

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

import akshare as ak  # noqa: E402
from zoneinfo import ZoneInfo  # noqa: E402

from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
    validate_result_for_preregistration,
)
from app.factor_research.ledger import ResearchLedger  # noqa: E402
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)

# Mandatory literal top-level declarations for scripts/audit_research_contract.py.
RESEARCH_TYPE = "non_return_research"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r614_minute_5m_collector_v4_preregistration.json"
)

RESEARCH_ID = "R614"
RUNNER_RELATIVE = "scripts/research_r614_minute_5m_collector.py"
RUNNER = ROOT / RUNNER_RELATIVE
DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
PREDECESSOR_PREREG = RESEARCH / "r614_minute_5m_collector_v3_preregistration.json"
ORIGINAL_PREREG = RESEARCH / "r614_minute_5m_collector_preregistration.json"
ATTEMPT1_RECORD = RESEARCH / "r614_attempt1_membership_pit_source_gap.json"
ATTEMPT2_RECORD = RESEARCH / "r614_attempt2_membership_reuse_failure.json"
ATTEMPT3_RECORD = RESEARCH / "r614_attempt3_result_envelope_extra_field.json"
RESULT = RESEARCH / "r614_minute_5m_collector_v4_result.json"
MARKDOWN = RESEARCH / "r614_minute_5m_collector_v4_result.md"
COLLECT_ROOT = DATA / "research" / "r614_minute_5m"
MEMBERSHIP_DIR = COLLECT_ROOT / "membership"
QUALITY_DIR = COLLECT_ROOT / "quality"
LOG_PATH = COLLECT_ROOT / "collection_log.jsonl"
LOG_SIDECAR = COLLECT_ROOT / "collection_log.jsonl.sha256"
CURRENT_MEMBERS = DATA / "hs300" / "current_members.json"
R387_MEMBERS = DATA / "research" / "r387_membership" / "daily_snapshots.parquet"
R612_NOTES = (
    RESEARCH
    / "notes"
    / "r612_minute_data_feasibility_2026-12-07.md"
)
TIMEZONE = ZoneInfo("Asia/Shanghai")
SOURCE_NAME = "akshare_sina_stock_zh_a_minute"
SOURCE_FREQUENCY = "5m"
SOURCE_PERIOD = "5"
SOURCE_ADJUST = ""
PARTITION_SCHEMA: dict[str, Any] = {
    "symbol": pl.String,
    "date": pl.Date,
    "datetime": pl.Datetime("us"),
    "open": pl.Float64,
    "high": pl.Float64,
    "low": pl.Float64,
    "close": pl.Float64,
    "volume": pl.Int64,
    "amount": pl.Float64,
}
PARTITION_COLUMNS = list(PARTITION_SCHEMA)
PRICE_COLUMNS = ("open", "high", "low", "close")
MIN_BARS_FULL = 40
EXPECTED_BARS_FULL = 48
FAILURE_RATE_THRESHOLD = 0.10
RATE_SECONDS = 0.15
DEFAULT_RETRIES = 3
EXPECTED_FIRST_DATE = date(2026, 10, 9)

_SESSION_TIMES = tuple(
    [
        (datetime(2000, 1, 1, 9, 35) + timedelta(minutes=5 * i)).time()
        for i in range(24)
    ]
    + [
        (datetime(2000, 1, 1, 13, 5) + timedelta(minutes=5 * i)).time()
        for i in range(24)
    ]
)


class CollectorError(RuntimeError):
    """Raised when collection cannot satisfy the frozen data contract."""


class SourceFailure(CollectorError):
    """Raised for an individual source request failure."""


def _now() -> datetime:
    return datetime.now(TIMEZONE).replace(tzinfo=None)


def _now_iso() -> str:
    return datetime.now(TIMEZONE).isoformat(timespec="seconds")


def _sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _sha256_file(path: Path) -> str:
    return _sha256_bytes(path.read_bytes())


def _canonical_json_bytes(payload: Any) -> bytes:
    return (
        json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    ).encode("utf-8")


def _sidecar(path: Path) -> None:
    raw = f"{_sha256_file(path)}  {path.name}\n".encode("ascii")
    _atomic_replace(path.with_name(path.name + ".sha256"), raw)


def _atomic_replace(path: Path, raw: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    with tmp.open("wb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(tmp, path)


def _atomic_create(path: Path, raw: bytes) -> bool:
    if path.exists():
        if path.read_bytes() == raw:
            return False
        raise CollectorError(f"immutable artifact bytes changed: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    with tmp.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    try:
        os.link(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    return True


def _atomic_json(path: Path, payload: Mapping[str, Any]) -> bool:
    return _atomic_create(path, _canonical_json_bytes(payload))


def _frame_hash(frame: pl.DataFrame) -> str:
    if frame.is_empty():
        return _sha256_bytes(b"empty")
    hashes = frame.hash_rows(seed=614).sort()
    raw = "".join(f"{value:016x}\n" for value in hashes.to_list()).encode("ascii")
    return _sha256_bytes(raw)


def _tree_hash(paths: Sequence[Path], *, base: Path | None = None) -> str:
    rows: list[str] = []
    for path in sorted(paths):
        if not path.is_file():
            continue
        relative = path.relative_to(base or ROOT).as_posix()
        rows.append(f"{relative}\t{_sha256_file(path)}\n")
    return _sha256_bytes("".join(rows).encode("utf-8"))


def _parquet_is_zstd(path: Path) -> bool:
    import pyarrow.parquet as pq

    metadata = pq.ParquetFile(path).metadata
    if metadata.num_row_groups <= 0:
        return False
    for row_group in range(metadata.num_row_groups):
        for column in range(metadata.row_group(row_group).num_columns):
            if metadata.row_group(row_group).column(column).compression != "ZSTD":
                return False
    return True


def _schema_complete(frame: pl.DataFrame) -> bool:
    return (
        frame.columns == PARTITION_COLUMNS
        and frame.schema == pl.Schema(PARTITION_SCHEMA)
    )


def _normalize_frame(frame: pl.DataFrame) -> pl.DataFrame:
    if frame.is_empty():
        return pl.DataFrame(schema=PARTITION_SCHEMA)
    return (
        frame.select(PARTITION_COLUMNS)
        .unique(subset=["symbol", "datetime"], keep="last")
        .sort(["symbol", "datetime"])
    )


def _read_partition(path: Path) -> pl.DataFrame:
    if not path.is_file():
        raise CollectorError(f"partition missing: {path}")
    return _normalize_frame(pl.read_parquet(path))


def _write_partition(
    frame: pl.DataFrame,
    day: date,
    *,
    allow_intraday_extension: bool = False,
) -> dict[str, Any]:
    """Atomically write one date partition with hash-based idempotence."""
    normalized = _normalize_frame(frame)
    if normalized.is_empty():
        raise CollectorError(f"refuse to write empty partition: {day}")
    if not _schema_complete(normalized):
        raise CollectorError(f"partition schema mismatch: {day}")
    if set(normalized["date"].to_list()) != {day}:
        raise CollectorError(f"partition contains multiple dates: {day}")
    if not normalized.select(
        pl.col("symbol").is_not_null()
        & (pl.col("symbol").str.len_chars() > 0)
        & (pl.col("datetime").is_not_null())
        & (pl.col("open") > 0)
        & (pl.col("high") > 0)
        & (pl.col("low") > 0)
        & (pl.col("close") > 0)
        & (pl.col("volume") >= 0)
        & (pl.col("amount") >= 0)
    ).to_series().all():
        raise CollectorError(f"invalid price/volume values in partition: {day}")
    if not normalized.select(
        (pl.col("low") <= pl.min_horizontal("open", "close"))
        & (pl.col("high") >= pl.max_horizontal("open", "close"))
        & (pl.col("high") >= pl.col("low"))
    ).to_series().all():
        raise CollectorError(f"OHLC envelope invalid in partition: {day}")
    if normalized.height != normalized.unique(subset=["symbol", "datetime"]).height:
        raise CollectorError(f"duplicate (symbol, datetime) in partition: {day}")
    if normalized.select(
        ~pl.col("datetime").dt.datetime().is_in(
            [datetime.combine(day, value) for value in _SESSION_TIMES]
        )
    ).to_series().any():
        raise CollectorError(f"out-of-session bar in partition: {day}")

    out = COLLECT_ROOT / f"date={day.isoformat()}" / "part.parquet"
    incoming_hash = _frame_hash(normalized)
    file_sidecar = out.with_name(out.name + ".sha256")
    if out.exists():
        existing = _read_partition(out)
        existing_hash = _frame_hash(existing)
        if existing_hash == incoming_hash:
            if not file_sidecar.exists():
                _sidecar(out)
            return {
                "write_status": "skipped",
                "rows": existing.height,
                "data_sha256": existing_hash,
                "file_sha256": _sha256_file(out),
            }
        if not allow_intraday_extension:
            raise CollectorError(
                f"immutable daily partition changed: {day}: "
                f"{existing_hash} != {incoming_hash}"
            )
        overlap = normalized.join(
            existing.select(["symbol", "datetime", *PRICE_COLUMNS, "volume", "amount"]),
            on=["symbol", "datetime"],
            how="inner",
            suffix="_old",
        )
        for column in (*PRICE_COLUMNS, "volume", "amount"):
            if not overlap.select(
                (pl.col(column) - pl.col(f"{column}_old")).abs() <= 1e-12
            ).to_series().all():
                raise CollectorError(f"intraday overlap value changed: {day}/{column}")
        missing = normalized.join(
            existing.select(["symbol", "datetime"]),
            on=["symbol", "datetime"],
            how="anti",
        )
        if missing.is_empty():
            return {
                "write_status": "skipped",
                "rows": existing.height,
                "data_sha256": existing_hash,
                "file_sha256": _sha256_file(out),
            }
        merged = _normalize_frame(pl.concat([existing, missing], how="diagonal_relaxed"))
        mode = "intraday_extended"
    else:
        merged = normalized
        mode = "written"
    merged_hash = _frame_hash(merged)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(f".{out.name}.tmp-{os.getpid()}")
    merged.write_parquet(
        tmp,
        compression="zstd",
        compression_level=3,
        statistics=True,
        row_group_size=8192,
    )
    with tmp.open("rb") as stream:
        os.fsync(stream.fileno())
    os.replace(tmp, out)
    _sidecar(out)
    return {
        "write_status": mode,
        "rows": merged.height,
        "data_sha256": merged_hash,
        "file_sha256": _sha256_file(out),
    }


def _source_symbol(symbol: str) -> str:
    code, exchange = symbol.split(".", 1)
    if exchange not in {"SH", "SZ"}:
        raise CollectorError(f"unsupported exchange for Sina minute source: {symbol}")
    return f"{exchange.lower()}{code}"


def _parse_stamp(value: Any) -> datetime:
    stamp = datetime.fromisoformat(str(value).strip())
    if stamp.tzinfo is not None:
        stamp = stamp.astimezone(TIMEZONE).replace(tzinfo=None)
    if stamp.second != 0 or stamp.microsecond != 0:
        raise CollectorError(f"minute timestamp is not wall-clock aligned: {value}")
    return stamp


def _in_session(stamp: datetime) -> bool:
    return stamp.time() in _SESSION_TIMES


def _normalize_symbol_rows(
    symbol: str,
    records: Sequence[Mapping[str, Any]],
    *,
    start: date,
    end: date,
    fetched_at: datetime,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    seen: set[datetime] = set()
    for record in records:
        try:
            stamp = _parse_stamp(record.get("day"))
        except (TypeError, ValueError, CollectorError) as exc:
            raise CollectorError(f"malformed timestamp for {symbol}: {exc}") from exc
        if stamp.date() < start or stamp.date() > end:
            continue
        if stamp > fetched_at + timedelta(minutes=5):
            raise CollectorError(f"future timestamp for {symbol}: {stamp}")
        if not _in_session(stamp):
            raise CollectorError(f"out-of-session timestamp for {symbol}: {stamp}")
        if stamp in seen:
            raise CollectorError(f"duplicate source timestamp for {symbol}: {stamp}")
        seen.add(stamp)
        values: dict[str, float] = {}
        for column in PRICE_COLUMNS:
            value = record.get(column)
            try:
                parsed = float(value)
            except (TypeError, ValueError) as exc:
                raise CollectorError(f"non-numeric {column} for {symbol}") from exc
            if not math.isfinite(parsed) or parsed <= 0:
                raise CollectorError(f"non-positive {column} for {symbol}: {parsed}")
            values[column] = parsed
        if not (values["low"] <= min(values["open"], values["close"])):
            raise CollectorError(f"low above body for {symbol}: {stamp}")
        if not (values["high"] >= max(values["open"], values["close"])):
            raise CollectorError(f"high below body for {symbol}: {stamp}")
        if values["high"] < values["low"]:
            raise CollectorError(f"high below low for {symbol}: {stamp}")
        try:
            shares = float(record.get("volume"))
            amount = float(record.get("amount"))
        except (TypeError, ValueError) as exc:
            raise CollectorError(f"non-numeric volume/amount for {symbol}") from exc
        if not math.isfinite(shares) or shares < 0:
            raise CollectorError(f"negative/non-finite volume for {symbol}: {shares}")
        if not math.isfinite(amount) or amount < 0:
            raise CollectorError(f"negative/non-finite amount for {symbol}: {amount}")
        rows.append(
            {
                "symbol": symbol,
                "date": stamp.date(),
                "datetime": stamp,
                **values,
                "volume": math.floor(shares / 100.0),
                "amount": amount,
            }
        )
    return rows


def _fetch_symbol(
    symbol: str,
    *,
    start: date,
    end: date,
    fetched_at: datetime,
    retries: int,
    rate_seconds: float,
) -> tuple[list[dict[str, Any]], list[str]]:
    errors: list[str] = []
    source_symbol = _source_symbol(symbol)
    for attempt in range(1, retries + 1):
        try:
            raw = ak.stock_zh_a_minute(
                symbol=source_symbol, period=SOURCE_PERIOD, adjust=SOURCE_ADJUST
            )
            if raw is None or len(raw) == 0:
                raise SourceFailure("empty source frame")
            records = raw.to_dict(orient="records")
            rows = _normalize_symbol_rows(
                symbol, records, start=start, end=end, fetched_at=fetched_at
            )
            if not rows:
                raise SourceFailure("no bars inside requested range")
            return rows, errors
        except Exception as exc:  # noqa: BLE001 - fail closed with a typed list
            errors.append(f"attempt {attempt}: {type(exc).__name__}: {exc}")
            if attempt < retries:
                time.sleep(min(2.0, 0.4 * attempt))
        finally:
            time.sleep(random.uniform(max(0.10, rate_seconds - 0.03), rate_seconds + 0.03))
    return [], errors


def _load_symbols(pool: str) -> tuple[list[str], dict[str, Any]]:
    current = json.loads(CURRENT_MEMBERS.read_text(encoding="utf-8"))
    current_symbols = sorted({str(row["symbol"]) for row in current.get("members", [])})
    if pool == "current":
        return current_symbols, {
            "pool": "current",
            "source": "data/hs300/current_members.json",
            "count": len(current_symbols),
            "as_of": current.get("as_of"),
        }
    ever_frame = pl.read_parquet(R387_MEMBERS)
    ever_symbols = sorted(ever_frame["symbol"].unique().to_list())
    if len(ever_symbols) != 460:
        raise CollectorError(f"ever-member pool changed: expected 460, got {len(ever_symbols)}")
    return ever_symbols, {
        "pool": "ever",
        "source": "data/research/r387_membership/daily_snapshots.parquet",
        "count": len(ever_symbols),
        "as_of": str(ever_frame["query_date"].max()),
    }


def _expected_slots(day: date, collected_at: datetime) -> int:
    if day < collected_at.date():
        return EXPECTED_BARS_FULL
    if day > collected_at.date():
        return 0
    if collected_at.time() >= dtime(15, 0):
        return EXPECTED_BARS_FULL
    base = collected_at.replace(second=0, microsecond=0)
    remainder = (-base.minute) % 5
    cutoff = base + timedelta(minutes=remainder)
    return sum(slot <= cutoff.time() for slot in _SESSION_TIMES)


def _date_status(
    day: date,
    *,
    collected_at: datetime,
    failure_rate: float,
    first_source_date: date,
) -> str:
    if day == collected_at.date() and collected_at.time() < dtime(15, 0):
        return "partial_intraday"
    if day == first_source_date:
        return "partial_source_boundary"
    if failure_rate > FAILURE_RATE_THRESHOLD:
        return "partial"
    return "complete"


def _existing_quality_status(day: date) -> str | None:
    path = QUALITY_DIR / f"{day.isoformat()}.json"
    if not path.is_file():
        return None
    try:
        return str(json.loads(path.read_text(encoding="utf-8")).get("status") or "") or None
    except (OSError, json.JSONDecodeError):
        return None


def _write_quality(day: date, payload: dict[str, Any], *, replace_active: bool) -> Path:
    path = QUALITY_DIR / f"{day.isoformat()}.json"
    raw = _canonical_json_bytes(payload)
    if path.exists():
        if path.read_bytes() == raw:
            return path
        if not replace_active:
            raise CollectorError(f"quality report bytes changed for closed date: {day}")
    _atomic_replace(path, raw)
    _sidecar(path)
    return path


def _log_records() -> list[dict[str, Any]]:
    if not LOG_PATH.exists():
        return []
    records: list[dict[str, Any]] = []
    for line_number, line in enumerate(LOG_PATH.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            raise CollectorError(f"blank collection log line: {line_number}")
        records.append(json.loads(line))
    _verify_log_records(records)
    return records


def _verify_log_records(records: Sequence[Mapping[str, Any]]) -> None:
    previous = "0" * 64
    for offset, record in enumerate(records, 1):
        if int(record.get("sequence") or 0) != offset:
            raise CollectorError(f"collection log sequence mismatch at {offset}")
        if record.get("prev_record_hash") != previous:
            raise CollectorError(f"collection log prev hash mismatch at {offset}")
        core = {key: value for key, value in record.items() if key != "record_hash"}
        if _sha256_bytes(_canonical_json_bytes(core)) != record.get("record_hash"):
            raise CollectorError(f"collection log record hash mismatch at {offset}")
        previous = str(record["record_hash"])


def _append_log(record_core: Mapping[str, Any]) -> dict[str, Any]:
    records = _log_records()
    for existing in records:
        if all(
            existing.get(key) == record_core.get(key)
            for key in (
                "date",
                "symbols_requested",
                "rows",
                "failed",
                "status",
                "hash",
                "data_sha256",
            )
        ):
            return existing
    previous = str(records[-1]["record_hash"]) if records else "0" * 64
    payload = dict(record_core)
    payload["sequence"] = len(records) + 1
    payload["prev_record_hash"] = previous
    payload["record_hash"] = _sha256_bytes(_canonical_json_bytes(payload))
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with LOG_PATH.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    _atomic_replace(
        LOG_SIDECAR,
        f"{_sha256_file(LOG_PATH)}  {LOG_PATH.name}\n".encode("ascii"),
    )
    return payload


def _membership_payload_for_date(
    day: date,
    *,
    current: Mapping[str, Any],
    r387: pl.DataFrame,
    collected_at: datetime,
) -> dict[str, Any]:
    max_pit_date = r387["query_date"].max()
    if day <= max_pit_date:
        frame = r387.filter(pl.col("query_date") == day)
        if frame.height == 300:
            members = [
                {"symbol": row["symbol"], "name": row["name"]}
                for row in frame.select(["symbol", "name"]).sort("symbol").iter_rows(named=True)
            ]
            return {
                "snapshot_date": day.isoformat(),
                "as_of": day.isoformat(),
                "source": "data/research/r387_membership/daily_snapshots.parquet",
                "captured_at": collected_at.isoformat(timespec="seconds"),
                "count": len(members),
                "is_pit": True,
                "pit_status": "verified_daily_snapshot",
                "members": members,
            }
    as_of = date.fromisoformat(str(current.get("as_of")))
    members = [
        {"symbol": str(row["symbol"]), "name": str(row.get("name") or "")}
        for row in current.get("members", [])
    ]
    is_current_effective_date = day == as_of or day == collected_at.date()
    is_pit_source_gap = day <= max_pit_date
    return {
        "snapshot_date": day.isoformat(),
        "as_of": as_of.isoformat(),
        "source": "data/hs300/current_members.json",
        "captured_at": collected_at.isoformat(timespec="seconds"),
        "count": len(members),
        "is_pit": is_current_effective_date and not is_pit_source_gap,
        "pit_status": (
            "pit_source_gap_proxy_not_pit"
            if is_pit_source_gap
            else "captured_current_effective_snapshot"
            if is_current_effective_date
            else "retroactive_current_members_proxy_not_pit"
        ),
        "pit_source_gap": is_pit_source_gap,
        "expected_pit_count": 300,
        "actual_pit_count": int(frame.height) if day <= max_pit_date else None,
        "members": members,
    }


def _verify_existing_historical_membership(
    path: Path,
    day: date,
    *,
    current: Mapping[str, Any],
    r387: pl.DataFrame,
) -> dict[str, Any]:
    side = path.with_name(path.name + ".sha256")
    if not side.is_file() or side.read_text(encoding="ascii").split()[0] != _sha256_file(path):
        raise CollectorError(f"existing membership sidecar invalid: {path.name}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if int(payload.get("count") or 0) != 300:
        raise CollectorError(f"existing membership count mismatch: {path.name}")
    actual = sorted(
        (str(row.get("symbol")), str(row.get("name") or ""))
        for row in payload.get("members") or []
    )
    max_pit_date = r387["query_date"].max()
    if day <= max_pit_date:
        frame = r387.filter(pl.col("query_date") == day).sort("symbol")
        if frame.height == 300:
            expected = [(str(row["symbol"]), str(row["name"])) for row in frame.iter_rows(named=True)]
            if not bool(payload.get("is_pit")) or actual != expected:
                raise CollectorError(f"existing PIT membership does not match r387: {path.name}")
        else:
            expected = sorted(
                (str(row["symbol"]), str(row.get("name") or ""))
                for row in current.get("members", [])
            )
            if bool(payload.get("is_pit")) or actual != expected:
                raise CollectorError(f"existing source-gap proxy is invalid: {path.name}")
    else:
        expected = sorted(
            (str(row["symbol"]), str(row.get("name") or ""))
            for row in current.get("members", [])
        )
        if actual != expected:
            raise CollectorError(f"existing current-member proxy is invalid: {path.name}")
    return {
        "date": day.isoformat(),
        "path": path.relative_to(COLLECT_ROOT).as_posix(),
        "sha256": _sha256_file(path),
        "count": int(payload["count"]),
        "as_of": payload.get("as_of"),
        "is_pit": bool(payload.get("is_pit")),
        "pit_status": payload.get("pit_status"),
        "source": payload.get("source"),
    }


def _write_memberships(days: Sequence[date], collected_at: datetime) -> dict[str, Any]:
    current = json.loads(CURRENT_MEMBERS.read_text(encoding="utf-8"))
    r387 = pl.read_parquet(R387_MEMBERS)
    MEMBERSHIP_DIR.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, Any]] = []
    for day in sorted(days):
        path = MEMBERSHIP_DIR / f"{day.isoformat()}.json"
        if day == collected_at.date():
            raw = CURRENT_MEMBERS.read_bytes()
            if _atomic_create(path, raw):
                _sidecar(path)
            elif not path.with_name(path.name + ".sha256").exists():
                _sidecar(path)
            rows.append(
                {
                    "date": day.isoformat(),
                    "path": path.relative_to(COLLECT_ROOT).as_posix(),
                    "sha256": _sha256_file(path),
                    "count": int(current.get("count") or 0),
                    "as_of": current.get("as_of"),
                    "is_pit": True,
                    "pit_status": "captured_current_exact_copy",
                    "source": "data/hs300/current_members.json",
                }
            )
            continue
        if path.exists():
            rows.append(
                _verify_existing_historical_membership(
                    path, day, current=current, r387=r387
                )
            )
            continue
        payload = _membership_payload_for_date(
            day, current=current, r387=r387, collected_at=collected_at
        )
        _atomic_json(path, payload)
        _sidecar(path)
        rows.append(
            {
                "date": day.isoformat(),
                "path": path.relative_to(COLLECT_ROOT).as_posix(),
                "sha256": _sha256_file(path),
                "count": payload["count"],
                "as_of": payload["as_of"],
                "is_pit": payload["is_pit"],
                "pit_status": payload["pit_status"],
                "source": payload["source"],
            }
        )
    manifest = {
        "schema_version": 1,
        "generated_at": _now_iso(),
        "snapshot_count": len(rows),
        "pit_snapshot_count": sum(bool(row["is_pit"]) for row in rows),
        "non_pit_proxy_count": sum(not bool(row["is_pit"]) for row in rows),
        "rows": rows,
    }
    manifest_path = MEMBERSHIP_DIR / "manifest.json"
    _atomic_replace(manifest_path, _canonical_json_bytes(manifest))
    _sidecar(manifest_path)
    return manifest


def _runner_sha256() -> str:
    return _sha256_file(RUNNER)


def _input_hashes() -> dict[str, str]:
    return {
        "runner": _runner_sha256(),
        "r612_minute_feasibility_notes": _sha256_file(R612_NOTES),
        "hs300_current_members": _sha256_file(CURRENT_MEMBERS),
        "r387_daily_membership": _sha256_file(R387_MEMBERS),
        "akshare_plugin_requirements": _sha256_file(
            ROOT / "backend" / "app" / "plugins" / "akshare" / "requirements.txt"
        ),
        "predecessor_preregistration": _sha256_file(PREDECESSOR_PREREG),
        "original_preregistration": _sha256_file(ORIGINAL_PREREG),
        "attempt1_failure_record": _sha256_file(ATTEMPT1_RECORD),
        "attempt2_failure_record": _sha256_file(ATTEMPT2_RECORD),
        "attempt3_failure_record": _sha256_file(ATTEMPT3_RECORD),
    }


def _standard_validation_declaration() -> dict[str, Any]:
    return {
        "suite_version": "v1",
        "gbm": {
            "required": False,
            "status": "not_applicable",
            "reason": "non-return data collection; no strategy return path is executed",
        },
        "parameter_mc": {
            "required": False,
            "status": "not_applicable",
            "reason": "no parameter grid or strategy selection is performed",
        },
    }


def freeze_preregistration() -> dict[str, Any]:
    if PREREG.exists():
        raise CollectorError(
            "preregistration already frozen; refusing to rewrite it. "
            "Run `preflight` instead."
        )
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": (
            "Can an idempotent, append-only 5-minute research collector persist "
            "HS300 current/ever-member bars and daily PIT membership snapshots "
            "with fail-closed quality gates?"
        ),
        "hypothesis": (
            "A dedicated 5-minute research store can preserve raw Sina bars and "
            "daily membership evidence without contaminating the 1-minute product "
            "store, while marking intraday, source-boundary and non-PIT join gaps "
            "explicitly."
        ),
        "study_scope": "research_only",
        "runner": RUNNER_RELATIVE,
        "runner_sha256": _runner_sha256(),
        "data_source": "akshare_sina_stock_zh_a_minute_5m",
        "input_hashes": _input_hashes(),
        "parameters": {
            "classification": "minute_5m_research_infrastructure",
            "source_frequency": SOURCE_FREQUENCY,
            "source_period": SOURCE_PERIOD,
            "source_adjust": "raw",
            "timezone": "Asia/Shanghai_wall_clock_naive",
            "schema": PARTITION_COLUMNS,
            "volume_unit": "hands",
            "amount_unit": "CNY",
            "expected_bars_full_day": EXPECTED_BARS_FULL,
            "minimum_bars_full_day": MIN_BARS_FULL,
            "failure_rate_threshold": FAILURE_RATE_THRESHOLD,
            "storage_root": "data/research/r614_minute_5m",
            "partition": "date=YYYY-MM-DD/part.parquet",
            "compression": "ZSTD",
            "append_only": True,
            "same_day_idempotence": "canonical frame hash equal => skip",
            "intraday_extension": (
                "new keys only when the existing date remains partial_intraday; "
                "overlapping values must be byte-equivalent at row level"
            ),
            "request_interval_seconds": [0.10, 0.20],
            "retries": DEFAULT_RETRIES,
            "symbols_default": "current",
            "symbols_optional": "ever",
            "future_factor_candidates": [
                "rv5_resid",
                "open30_rev",
                "illiq5_intraday",
            ],
            "factor_testing_deferred": True,
            "amendment": {
                "original_preregistration": ORIGINAL_PREREG.relative_to(ROOT).as_posix(),
                "original_preregistration_sha256": _sha256_file(ORIGINAL_PREREG),
                "predecessor_preregistration": PREDECESSOR_PREREG.relative_to(ROOT).as_posix(),
                "predecessor_preregistration_sha256": _sha256_file(PREDECESSOR_PREREG),
                "failed_attempt_records": [
                    {
                        "path": ATTEMPT1_RECORD.relative_to(ROOT).as_posix(),
                        "sha256": _sha256_file(ATTEMPT1_RECORD),
                    },
                    {
                        "path": ATTEMPT2_RECORD.relative_to(ROOT).as_posix(),
                        "sha256": _sha256_file(ATTEMPT2_RECORD),
                    },
                    {
                        "path": ATTEMPT3_RECORD.relative_to(ROOT).as_posix(),
                        "sha256": _sha256_file(ATTEMPT3_RECORD),
                    },
                ],
                "change": (
                    "emit an explicit non-PIT current-member proxy for isolated r387 PIT "
                    "source gaps; verify-and-reuse existing immutable membership snapshots; "
                    "resume publication from immutable partitions without refetching"
                ),
            },
            "standard_validation": _standard_validation_declaration(),
        },
        "sample": {
            "history_start": EXPECTED_FIRST_DATE.isoformat(),
            "history_end": "2026-12-07",
            "default_symbols_pool": "current",
            "execution_symbols_pool": "ever_if_time_allows",
            "current_member_count": 300,
            "ever_member_count": 460,
            "source_bounded_history_days": 42,
        },
        "execution": {
            "matching": "not_applicable",
            "cost_multiplier": 1.0,
            "leverage": "none",
            "max_exposure_pct": 0.000001,
        },
        "gates": {
            "idempotent_partition_writes": True,
            "partition_schema_exact": True,
            "membership_snapshot_per_date": True,
            "fail_closed_symbol_quality": True,
            "append_only_collection_log": True,
            "no_product_store_writes": True,
        },
        "falsification_checks": [
            "same canonical frame written twice must skip the second write",
            "a differing closed-date partition must fail instead of overwrite",
            "an intraday extension may add keys but cannot change existing values",
            "duplicate (symbol, datetime) keys or out-of-session bars must fail",
            "prices must remain positive and OHLC envelopes must be valid",
            "a date failure rate above 10% must be marked partial",
            "membership files without a verified sidecar must fail preflight",
            "collection log sequence and SHA-256 hash chain must verify end to end",
            "data/kline_minute and data/financials must receive no writes",
            "no orders, paper targets, active version or production output is produced",
        ],
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
        "created_at": _now_iso(),
    }
    prereg = ResearchPreregistration.model_validate(payload)
    raw = _canonical_json_bytes(prereg.model_dump(mode="json"))
    _atomic_create(PREREG, raw)
    _sidecar(PREREG)
    return {
        "preregistration": PREREG.relative_to(ROOT).as_posix(),
        "preregistration_sha256": _sha256_file(PREREG),
        "runner_sha256": _runner_sha256(),
        "created_at": payload["created_at"],
    }


def _load_preregistration() -> tuple[ResearchPreregistration, str]:
    if not PREREG.is_file():
        raise CollectorError("preregistration missing; run `freeze` first")
    side = PREREG.with_name(PREREG.name + ".sha256")
    if not side.is_file() or side.read_text(encoding="ascii").split()[0] != _sha256_file(PREREG):
        raise CollectorError("preregistration sidecar invalid")
    prereg = ResearchPreregistration.model_validate_json(PREREG.read_bytes())
    if prereg.runner_sha256 != _runner_sha256():
        raise CollectorError("runner bytes changed after preregistration freeze")
    return prereg, _sha256_file(PREREG)


def _collect_frame(
    symbols: Sequence[str],
    *,
    start: date,
    end: date,
    retries: int,
    rate_seconds: float,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    fetched_at = _now()
    rows: list[dict[str, Any]] = []
    failures: dict[str, list[str]] = {}
    request_started = _now_iso()
    for index, symbol in enumerate(symbols, 1):
        symbol_rows, errors = _fetch_symbol(
            symbol,
            start=start,
            end=end,
            fetched_at=_now(),
            retries=retries,
            rate_seconds=rate_seconds,
        )
        rows.extend(symbol_rows)
        if not symbol_rows:
            failures[symbol] = errors or ["no bars"]
        if index % 25 == 0 or index == len(symbols):
            print(
                f"R614: fetched {index}/{len(symbols)} symbols, "
                f"rows={len(rows)}, failed={len(failures)}",
                file=sys.stderr,
                flush=True,
            )
    frame = _normalize_frame(pl.DataFrame(rows, schema=PARTITION_SCHEMA))
    return frame, {
        "fetched_at": fetched_at.isoformat(timespec="seconds"),
        "request_started_at": request_started,
        "failures": failures,
        "fetch_details": {
            "symbols_requested": len(symbols),
            "symbols_with_rows": len(set(frame["symbol"].to_list())) if not frame.is_empty() else 0,
            "rows_fetched": frame.height,
            "failed_symbols": len(failures),
            "rate_seconds": rate_seconds,
            "retries": retries,
        },
    }


def _validate_day(
    day: date,
    frame: pl.DataFrame,
    *,
    symbols_requested: Sequence[str],
    fetch_failures: Mapping[str, Sequence[str]],
    collected_at: datetime,
    first_source_date: date,
) -> tuple[dict[str, Any], dict[str, Any]]:
    if frame.is_empty():
        raise CollectorError(f"no rows for requested date: {day}")
    per_symbol = (
        frame.group_by("symbol")
        .agg(pl.len().alias("bars"))
        .sort("symbol")
    )
    counts = {row["symbol"]: int(row["bars"]) for row in per_symbol.iter_rows(named=True)}
    expected = _expected_slots(day, collected_at)
    if day == first_source_date:
        minimum = 1
    elif day == collected_at.date() and collected_at.time() < dtime(15, 0):
        minimum = max(1, expected - 2)
    else:
        minimum = MIN_BARS_FULL
    failed: list[dict[str, Any]] = []
    for symbol in symbols_requested:
        bars = counts.get(symbol, 0)
        if symbol in fetch_failures:
            failed.append(
                {
                    "symbol": symbol,
                    "bars": bars,
                    "reason": "source_failure",
                    "detail": list(fetch_failures[symbol]),
                }
            )
        elif bars == 0:
            failed.append({"symbol": symbol, "bars": 0, "reason": "zero_rows"})
        elif bars < minimum:
            failed.append(
                {
                    "symbol": symbol,
                    "bars": bars,
                    "reason": "insufficient_bars",
                    "minimum": minimum,
                }
            )
    failure_rate = len(failed) / len(symbols_requested) if symbols_requested else 1.0
    status = _date_status(
        day,
        collected_at=collected_at,
        failure_rate=failure_rate,
        first_source_date=first_source_date,
    )
    checks = {
        "nonempty": frame.height > 0,
        "schema_exact": _schema_complete(frame),
        "prices_positive": all(
            bool((frame[column] > 0).all()) for column in PRICE_COLUMNS
        ),
        "volume_nonnegative": bool((frame["volume"] >= 0).all()),
        "amount_nonnegative": bool((frame["amount"] >= 0).all()),
        "datetime_in_session": bool(
            frame.select(
                pl.col("datetime").dt.date() == day
            ).to_series().all()
        ),
        "no_duplicate_keys": frame.height
        == frame.unique(subset=["symbol", "datetime"]).height,
        "failure_rate_within_declared_threshold": failure_rate <= FAILURE_RATE_THRESHOLD,
    }
    quality = {
        "schema_version": 1,
        "date": day.isoformat(),
        "status": status,
        "collected_at": collected_at.isoformat(timespec="seconds"),
        "symbols_requested": len(symbols_requested),
        "symbols_with_rows": len(counts),
        "rows": frame.height,
        "failed": len(failed),
        "failure_rate": failure_rate,
        "failure_rate_threshold": FAILURE_RATE_THRESHOLD,
        "expected_bars": expected,
        "minimum_bars_required": minimum,
        "first_source_boundary": day == first_source_date,
        "intraday": day == collected_at.date() and collected_at.time() < dtime(15, 0),
        "checks": checks,
        "failed_symbols": failed,
    }
    return quality, {
        "date": day.isoformat(),
        "status": status,
        "symbols_requested": len(symbols_requested),
        "symbols_with_rows": len(counts),
        "rows": frame.height,
        "failed": len(failed),
        "failure_rate": failure_rate,
    }


def _build_result_payload(
    *,
    prereg: ResearchPreregistration,
    prereg_hash: str,
    pool_meta: dict[str, Any],
    fetch_meta: dict[str, Any],
    quality_rows: Sequence[dict[str, Any]],
    write_rows: Sequence[dict[str, Any]],
    membership_manifest: dict[str, Any],
    log_records: Sequence[dict[str, Any]],
    submitted_result: dict[str, Any],
    target_start: date,
    target_end: date,
) -> dict[str, Any]:
    partitions = sorted(COLLECT_ROOT.glob("date=*/part.parquet"))
    if not partitions:
        raise CollectorError("no partitions produced")
    dates = [path.parent.name.removeprefix("date=") for path in partitions]
    rows = int(sum(row["rows"] for row in quality_rows))
    failed = int(sum(row["failed"] for row in quality_rows))
    requested_observations = sum(int(row["symbols_requested"]) for row in quality_rows)
    max_failure_rate = max(float(row["failure_rate"]) for row in quality_rows)
    mean_failure_rate = (
        sum(float(row["failure_rate"]) for row in quality_rows) / len(quality_rows)
    )
    storage_bytes = sum(path.stat().st_size for path in partitions)
    storage_bytes += sum(
        path.stat().st_size
        for path in MEMBERSHIP_DIR.glob("*")
        if path.is_file()
    )
    storage_bytes += sum(
        path.stat().st_size
        for path in QUALITY_DIR.glob("*")
        if path.is_file()
    )
    storage_bytes += LOG_PATH.stat().st_size if LOG_PATH.exists() else 0
    dataset_hash = _tree_hash(partitions, base=COLLECT_ROOT)
    membership_hash = _tree_hash(
        [path for path in MEMBERSHIP_DIR.glob("*") if path.is_file()],
        base=COLLECT_ROOT,
    )
    quality_hash = _tree_hash(
        [path for path in QUALITY_DIR.glob("*") if path.is_file()],
        base=COLLECT_ROOT,
    )
    status_counts: dict[str, int] = {}
    for row in quality_rows:
        status_counts[row["status"]] = status_counts.get(row["status"], 0) + 1
    checks = {
        "idempotent_partition_writes": all(
            row["write_status"] in {"written", "skipped", "intraday_extended"}
            for row in write_rows
        ),
        "partition_schema_exact": all(
            _schema_complete(_read_partition(path)) for path in partitions
        ),
        "partition_zstd": all(_parquet_is_zstd(path) for path in partitions),
        "membership_snapshot_per_date": membership_manifest["snapshot_count"] == len(dates),
        "fail_closed_validation_effective": all(
            row["failure_rate"] <= FAILURE_RATE_THRESHOLD or row["status"] in {"partial", "partial_intraday"}
            for row in quality_rows
        ),
        "collection_log_chain_complete": len(log_records) >= len(dates),
        "no_empty_dates": all(int(row["rows"]) > 0 for row in quality_rows),
    }
    gates = {
        "checks": checks,
        "pass": all(checks.values()),
        "infrastructure_only": True,
        "observation_status": "collected",
        "standard_validation_not_applicable": True,
        "formal_return_conclusion_generated": False,
    }
    standard_validation = build_standard_validation_receipt(
        {
            "status": "not_applicable",
            "reason": "non-return data collection; GBM is not applicable",
        },
        {
            "status": "not_applicable",
            "reason": "no parameter grid or strategy selection",
        },
        artifacts=[],
    )
    quality_checks = check_standard_validation_constraints(
        standard_validation, research_type=RESEARCH_TYPE
    )
    if not quality_checks["pass"]:
        raise CollectorError(
            "standard_validation receipt invalid: " + ", ".join(quality_checks["errors"])
        )
    latest_quality = max(quality_rows, key=lambda row: row["date"])
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "runner": RUNNER_RELATIVE,
        "runner_sha256": prereg.runner_sha256,
        "preregistration_sha256": prereg_hash,
        "generated_at": _now_iso(),
        "conclusion": "watch_only",
        "gate_results": gates,
        "metrics": {
            "collection": {
                "collection_date": latest_quality["date"],
                "date_start": target_start.isoformat(),
                "date_end": target_end.isoformat(),
                "dates_collected": len(dates),
                "date_hashes": {
                    path.parent.name.removeprefix("date="): _sha256_file(path)
                    for path in partitions
                },
                "dataset_tree_sha256": dataset_hash,
                "membership_tree_sha256": membership_hash,
                "quality_tree_sha256": quality_hash,
                "symbols_pool": pool_meta,
                "symbols_requested_per_date": len(pool_meta.get("symbols", [])),
                "requests_sent": fetch_meta["fetch_details"]["symbols_requested"],
                "rows": rows,
                "failed": failed,
                "requested_observations": requested_observations,
                "weighted_failure_rate": failed / requested_observations if requested_observations else 1.0,
                "mean_daily_failure_rate": mean_failure_rate,
                "max_daily_failure_rate": max_failure_rate,
                "status_counts": status_counts,
                "row_counts_by_date": {
                    row["date"]: row["rows"] for row in quality_rows
                },
                "quality": list(quality_rows),
                "write_status": list(write_rows),
                "storage_bytes": storage_bytes,
                "storage_mib": storage_bytes / (1024**2),
                "volume_unit": "hands",
                "amount_unit": "CNY",
                "price_basis": "raw",
                "frequency": SOURCE_FREQUENCY,
                "compression": "ZSTD",
                "collection_run": {
                    "date_start": target_start.isoformat(),
                    "date_end": target_end.isoformat(),
                    "symbols_pool": pool_meta["pool"],
                    "request_interval_seconds": [0.10, 0.20],
                    "retries": DEFAULT_RETRIES,
                    "submitted_result": submitted_result,
                },
            },
            "membership": {
                "snapshot_count": membership_manifest["snapshot_count"],
                "pit_snapshot_count": membership_manifest["pit_snapshot_count"],
                "non_pit_proxy_count": membership_manifest["non_pit_proxy_count"],
                "manifest_sha256": _sha256_file(MEMBERSHIP_DIR / "manifest.json"),
                "rows": membership_manifest["rows"],
            },
            "collection_log": {
                "path": LOG_PATH.relative_to(ROOT).as_posix(),
                "record_count": len(log_records),
                "sha256": _sha256_file(LOG_PATH),
                "last_record_hash": log_records[-1]["record_hash"],
                "last_sequence": log_records[-1]["sequence"],
                "latest_submitted": submitted_result,
            },
            "source": {
                "name": SOURCE_NAME,
                "endpoint": "ak.stock_zh_a_minute",
                "period": SOURCE_PERIOD,
                "adjust": SOURCE_ADJUST,
                "fetched_at": fetch_meta["fetched_at"],
                "request_started_at": fetch_meta["request_started_at"],
                "load": fetch_meta["fetch_details"],
                "failures": fetch_meta["failures"],
                "source_is_free_non_sla": True,
            },
            "standard_validation": standard_validation,
        },
        "source_result_hashes": [
            prereg.input_hashes["r612_minute_feasibility_notes"],
            prereg.input_hashes["hs300_current_members"],
            prereg.input_hashes["r387_daily_membership"],
            dataset_hash,
            membership_hash,
            quality_hash,
            _sha256_file(LOG_PATH),
        ],
        "formal_evidence": None,
        "known_limits": [
            "The free Sina 5-minute source exposes only about 42 trading days.",
            "The 2026-10-09 boundary day is source-depth truncated and is not a full session.",
            "The 2026-12-07 collection occurred before 15:00 CST and is partial_intraday.",
            "The 42-day history base is insufficient for factor training or IC inference.",
            "At least 250 forward trading days must be accumulated before formal factor testing.",
            "5-minute OHLCV does not reveal true active buy/sell direction.",
            "Call-auction history requires a separate forward collector.",
            "r387 supplies daily PIT membership through 2026-11-20; isolated r387 source gaps and later backfill dates use explicitly non-PIT current-member proxies, never relabelled as PIT.",
            "Free upstream endpoints may change, throttle, or fail without SLA.",
            "R614 is non-return infrastructure and produces no factor, IC, return, Sharpe, drawdown or strategy admission conclusion.",
        ],
        "negative_knowledge": [
            "No 2022-2025 5-minute training window can be fabricated from the free source.",
            "No daily PIT membership snapshot is fabricated for dates without an available PIT source; those rows are marked non-PIT proxies.",
            "Missing bars are never filled with zero prices or zero volume.",
            "Today's intraday partition must not be used as a completed 48-bar session.",
            "R614 does not promote any factor candidate or trading strategy.",
        ],
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }
    return payload


def run_collection(
    *,
    target_date: date,
    backfill_start: date | None,
    symbols_pool: str,
    retries: int,
    rate_seconds: float,
) -> dict[str, Any]:
    prereg, prereg_hash = _load_preregistration()
    if RESULT.exists() or MARKDOWN.exists():
        raise CollectorError("R614 result artifacts already exist; refusing to rerun publication")
    if target_date < EXPECTED_FIRST_DATE:
        raise CollectorError(
            f"target date {target_date} predates the verified source floor {EXPECTED_FIRST_DATE}"
        )
    if target_date > _now().date():
        raise CollectorError("target date is in the future")
    if rate_seconds < 0.10 or rate_seconds > 0.20:
        raise CollectorError("rate_seconds must stay inside [0.10, 0.20]")
    target_start = backfill_start or target_date
    if target_start > target_date:
        raise CollectorError("backfill start is after target date")
    if target_start < EXPECTED_FIRST_DATE:
        raise CollectorError(
            f"backfill start {target_start} predates the verified source floor {EXPECTED_FIRST_DATE}"
        )
    symbols, pool_meta = _load_symbols(symbols_pool)
    pool_meta["symbols"] = symbols
    collected_at = _now()
    print(
        f"R614: collecting {len(symbols)} {symbols_pool} symbols "
        f"{target_start}..{target_date} from {SOURCE_NAME}",
        file=sys.stderr,
        flush=True,
    )
    frame, fetch_meta = _collect_frame(
        symbols,
        start=target_start,
        end=target_date,
        retries=retries,
        rate_seconds=rate_seconds,
    )
    if frame.is_empty():
        raise CollectorError("source produced no usable rows in the frozen window")
    observed_dates = sorted(set(frame["date"].to_list()))
    first_source_date = min(observed_dates)
    if first_source_date != EXPECTED_FIRST_DATE:
        raise CollectorError(
            f"source boundary changed: expected {EXPECTED_FIRST_DATE}, got {first_source_date}"
        )
    quality_rows: list[dict[str, Any]] = []
    write_rows: list[dict[str, Any]] = []
    for day in observed_dates:
        day_frame = _normalize_frame(frame.filter(pl.col("date") == day))
        extend_prior_intraday = _existing_quality_status(day) == "partial_intraday"
        extension_allowed = (
            day == collected_at.date() and collected_at.time() < dtime(15, 0)
        ) or extend_prior_intraday
        write_meta = _write_partition(
            day_frame,
            day,
            allow_intraday_extension=extension_allowed,
        )
        merged = _read_partition(COLLECT_ROOT / f"date={day.isoformat()}" / "part.parquet")
        quality, summary = _validate_day(
            day,
            merged,
            symbols_requested=symbols,
            fetch_failures=fetch_meta["failures"],
            collected_at=collected_at,
            first_source_date=first_source_date,
        )
        _write_quality(
            day,
            quality,
            replace_active=extension_allowed,
        )
        _append_log(
            {
                "logged_at": _now_iso(),
                "date": day.isoformat(),
                "symbols_requested": len(symbols),
                "rows": merged.height,
                "failed": len(quality["failed_symbols"]),
                "status": quality["status"],
                "hash": write_meta["file_sha256"],
                "data_sha256": write_meta["data_sha256"],
                "write_status": write_meta["write_status"],
                "failure_rate": quality["failure_rate"],
            }
        )
        quality_rows.append(summary)
        write_rows.append({"date": day.isoformat(), **write_meta})
        log_records = _log_records()
    membership_manifest = _write_memberships(observed_dates, collected_at)
    _log_records()
    log_records = _log_records()
    submitted_result = {
        "research_id": RESEARCH_ID,
        "conclusion": "watch_only",
        "verdict": "watch_only",
    }
    payload = _build_result_payload(
        prereg=prereg,
        prereg_hash=prereg_hash,
        pool_meta=pool_meta,
        fetch_meta=fetch_meta,
        quality_rows=quality_rows,
        write_rows=write_rows,
        membership_manifest=membership_manifest,
        log_records=log_records,
        submitted_result=submitted_result,
        target_start=target_start,
        target_end=target_date,
    )
    envelope = ResearchResultEnvelope.model_validate(payload)
    markdown = _result_markdown(payload)
    published = publish_research_artifacts(
        DATA,
        preregistration_path=PREREG,
        result=envelope,
        markdown=markdown,
        operation="r614_minute_5m_collector_published",
        attachments=[],
    )
    return {
        "research_id": RESEARCH_ID,
        "conclusion": payload["conclusion"],
        "gates": payload["gate_results"],
        "metrics": payload["metrics"],
        "published": {
            "result_path": published.result_path.relative_to(ROOT).as_posix(),
            "markdown_path": published.markdown_path.relative_to(ROOT).as_posix(),
            "result_sha256": published.result_sha256,
            "markdown_sha256": published.markdown_sha256,
            "ledger_record_id": published.ledger_record_id,
            "created": published.created,
        },
    }


def resuming_collection(
    *,
    target_date: date,
    symbols_pool: str,
) -> dict[str, Any]:
    """Resume evidence publication from already validated partitions.

    A source rolling-window truncates its own boundary while a long backfill is
    running.  The successful run phase above already froze the immutable
    partitions; this recovery path never refetches or rewrites them.
    """
    prereg, prereg_hash = _load_preregistration()
    if RESULT.exists() or MARKDOWN.exists():
        raise CollectorError("R614 result artifacts already exist; refusing to rerun publication")
    partitions = sorted(COLLECT_ROOT.glob("date=*/part.parquet"))
    if not partitions:
        raise CollectorError("no partitions available to resume")
    days = sorted(date.fromisoformat(path.parent.name.removeprefix("date=")) for path in partitions)
    if days[0] != EXPECTED_FIRST_DATE:
        raise CollectorError(f"resume boundary mismatch: {days[0]}")
    if days[-1] != target_date:
        raise CollectorError(f"resume latest date mismatch: {days[-1]} != {target_date}")
    quality_paths = sorted(QUALITY_DIR.glob("*.json"))
    quality_payloads = [json.loads(path.read_text(encoding="utf-8")) for path in quality_paths]
    if len(quality_payloads) != len(partitions):
        raise CollectorError("quality report count differs from partitions")
    quality_rows = [
        {
            "date": row["date"],
            "status": row["status"],
            "symbols_requested": row["symbols_requested"],
            "symbols_with_rows": row["symbols_with_rows"],
            "rows": row["rows"],
            "failed": row["failed"],
            "failure_rate": row["failure_rate"],
        }
        for row in quality_payloads
    ]
    logs = _log_records()
    if len(logs) < len(partitions):
        raise CollectorError("collection log is shorter than the partition set")
    write_rows = [
        {
            "date": row["date"],
            "write_status": row["write_status"],
            "rows": row["rows"],
            "data_sha256": row["data_sha256"],
            "file_sha256": row["hash"],
        }
        for row in logs
    ]
    failures = {
        item["symbol"]: item.get("detail") or ["source_failure"]
        for item in quality_payloads[-1]["failed_symbols"]
        if item.get("reason") == "source_failure"
    }
    symbols, pool_meta = _load_symbols(symbols_pool)
    pool_meta["symbols"] = symbols
    fetch_meta = {
        "fetched_at": logs[-1]["logged_at"],
        "request_started_at": logs[0]["logged_at"],
        "failures": failures,
        "fetch_details": {
            "symbols_requested": len(symbols),
            "symbols_with_rows": len(set(pl.read_parquet(partitions[-1])["symbol"].to_list())),
            "rows_fetched": sum(int(row["rows"]) for row in quality_rows),
            "failed_symbols": len(failures),
            "rate_seconds": 0.15,
            "retries": DEFAULT_RETRIES,
        },
    }
    membership_manifest = _write_memberships(days, _now())
    _log_records()
    logs = _log_records()
    submitted_result = {
        "research_id": RESEARCH_ID,
        "conclusion": "watch_only",
        "verdict": "watch_only",
    }
    payload = _build_result_payload(
        prereg=prereg,
        prereg_hash=prereg_hash,
        pool_meta=pool_meta,
        fetch_meta=fetch_meta,
        quality_rows=quality_rows,
        write_rows=write_rows,
        membership_manifest=membership_manifest,
        log_records=logs,
        submitted_result=submitted_result,
        target_start=days[0],
        target_end=target_date,
    )
    envelope = ResearchResultEnvelope.model_validate(payload)
    markdown = _result_markdown(payload)
    published = publish_research_artifacts(
        DATA,
        preregistration_path=PREREG,
        result=envelope,
        markdown=markdown,
        operation="r614_minute_5m_collector_published",
        attachments=[],
    )
    return {
        "research_id": RESEARCH_ID,
        "conclusion": payload["conclusion"],
        "gates": payload["gate_results"],
        "metrics": payload["metrics"],
        "published": {
            "result_path": published.result_path.relative_to(ROOT).as_posix(),
            "markdown_path": published.markdown_path.relative_to(ROOT).as_posix(),
            "result_sha256": published.result_sha256,
            "markdown_sha256": published.markdown_sha256,
            "ledger_record_id": published.ledger_record_id,
            "created": published.created,
        },
    }


def _result_markdown(payload: Mapping[str, Any]) -> str:
    collection = payload["metrics"]["collection"]
    membership = payload["metrics"]["membership"]
    log = payload["metrics"]["collection_log"]
    gates = payload["gate_results"]
    lines = [
        "# R614 前向 5 分钟数据采集基础设施",
        "",
        "## 结论",
        "",
        f"- 合同结论：`{payload['conclusion']}`。",
        "- 本轮只验证采集、标准化、原子分区、质量门禁、成员快照与日志链，不计算因子、IC、收益或策略准入。",
        "- 未生成订单、纸面目标、active version 或生产配置。",
        "",
        "## 采集结果",
        "",
        f"- 区间：`{collection['date_start']}` 至 `{collection['date_end']}`。",
        f"- 标的池：`{collection['symbols_pool']['pool']}`，{collection['symbols_requested_per_date']} 只。",
        f"- 采集日数：{collection['dates_collected']}；总行数：{collection['rows']:,}；失败观测：{collection['failed']}。",
        f"- 加权失败率：{collection['weighted_failure_rate']:.4%}；日均失败率：{collection['mean_daily_failure_rate']:.4%}；最大日失败率：{collection['max_daily_failure_rate']:.4%}。",
        f"- 存储量：{collection['storage_bytes']:,} B（{collection['storage_mib']:.4f} MiB）；压缩：`{collection['compression']}`。",
        f"- 数据集树 SHA-256：`{collection['dataset_tree_sha256']}`。",
        f"- 状态分布：{json.dumps(collection['status_counts'], ensure_ascii=False, sort_keys=True)}。",
        "",
        "## 每日质量摘要",
        "",
        "| 日期 | 行数 | 失败 | 失败率 | 状态 |",
        "| --- | ---: | ---: | ---: | --- |",
    ]
    for row in collection["quality"]:
        lines.append(
            f"| {row['date']} | {row['rows']:,} | {row['failed']} | "
            f"{row['failure_rate']:.2%} | `{row['status']}` |"
        )
    lines.extend(
        [
            "",
            "## 成员快照与日志",
            "",
            f"- 成员快照数：{membership['snapshot_count']}；PIT：{membership['pit_snapshot_count']}；非 PIT 代理：{membership['non_pit_proxy_count']}。",
            f"- 成员 manifest SHA-256：`{membership['manifest_sha256']}`。",
            f"- 采集日志：`{log['path']}`，{log['record_count']} 条，末尾 record hash `{log['last_record_hash']}`。",
            f"- 采集日志 SHA-256：`{log['sha256']}`。",
            "",
            "## 门禁",
            "",
            f"- 总体：`{'pass' if gates['pass'] else 'fail'}`。",
        ]
    )
    for key, value in sorted(gates["checks"].items()):
        lines.append(f"- `{key}`：`{'pass' if value else 'fail'}`。")
    lines.extend(
        [
            "",
            "## Known limits",
            "",
            *[f"- {item}" for item in payload["known_limits"]],
            "",
            "## Negative knowledge",
            "",
            *[f"- {item}" for item in payload["negative_knowledge"]],
            "",
        ]
    )
    return "\n".join(lines)


def _preflight_self_test() -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="r614_preflight_") as raw_dir:
        original_root = globals()["COLLECT_ROOT"]
        temp = Path(raw_dir)
        globals()["COLLECT_ROOT"] = temp
        try:
            day = date(2026, 12, 7)
            base = {
                "symbol": ["000001.SZ", "000001.SZ"],
                "date": [day, day],
                "datetime": [datetime(2026, 12, 7, 9, 35), datetime(2026, 12, 7, 9, 40)],
                "open": [10.0, 10.1],
                "high": [10.2, 10.2],
                "low": [9.9, 10.0],
                "close": [10.1, 10.0],
                "volume": [100, 200],
                "amount": [100000.0, 200000.0],
            }
            first = pl.DataFrame(base, schema=PARTITION_SCHEMA)
            one = _write_partition(first, day, allow_intraday_extension=True)
            two = _write_partition(first, day, allow_intraday_extension=True)
            assert one["write_status"] == "written"
            assert two["write_status"] == "skipped"
            extra = pl.DataFrame(
                {
                    "symbol": ["000001.SZ"],
                    "date": [day],
                    "datetime": [datetime(2026, 12, 7, 9, 45)],
                    "open": [10.0],
                    "high": [10.1],
                    "low": [9.9],
                    "close": [10.0],
                    "volume": [50],
                    "amount": [50000.0],
                },
                schema=PARTITION_SCHEMA,
            )
            three = _write_partition(extra, day, allow_intraday_extension=True)
            assert three["write_status"] == "intraday_extended"
            conflict = first.with_columns(pl.col("close") + 0.01)
            try:
                _write_partition(conflict, day, allow_intraday_extension=True)
            except CollectorError:
                pass
            else:
                raise CollectorError("preflight conflict overwrite was not rejected")
        finally:
            globals()["COLLECT_ROOT"] = original_root
    return {
        "idempotent_rewrite": True,
        "intraday_append_only": True,
        "overlap_conflict_fail_closed": True,
    }


def preflight() -> dict[str, Any]:
    prereg, prereg_hash = _load_preregistration()
    if not RESULT.is_file() or not MARKDOWN.is_file():
        raise CollectorError("result artifacts missing")
    for path in (RESULT, MARKDOWN):
        side = path.with_name(path.name + ".sha256")
        if not side.is_file() or side.read_text(encoding="ascii").split()[0] != _sha256_file(path):
            raise CollectorError(f"result sidecar invalid: {path.name}")
    result = ResearchResultEnvelope.model_validate_json(RESULT.read_bytes())
    cross_errors = validate_result_for_preregistration(
        prereg, result, preregistration_sha256=prereg_hash
    )
    if cross_errors:
        raise CollectorError("contract cross-check failed: " + "; ".join(cross_errors))
    if result.conclusion != "watch_only":
        raise CollectorError("R614 conclusion must remain watch_only")
    if not result.gate_results.get("pass"):
        raise CollectorError("published R614 gate_results did not pass")
    if not LOG_PATH.is_file() or not LOG_SIDECAR.is_file():
        raise CollectorError("collection log or sidecar missing")
    if LOG_SIDECAR.read_text(encoding="ascii").split()[0] != _sha256_file(LOG_PATH):
        raise CollectorError("collection log sidecar invalid")
    partitions = sorted(COLLECT_ROOT.glob("date=*/part.parquet"))
    if len(partitions) != result.metrics["collection"]["dates_collected"]:
        raise CollectorError("partition count differs from result")
    for path in partitions:
        frame = _read_partition(path)
        if not _schema_complete(frame):
            raise CollectorError(f"schema mismatch: {path}")
        if not _parquet_is_zstd(path):
            raise CollectorError(f"ZSTD compression missing: {path}")
        side = path.with_name(path.name + ".sha256")
        if not side.is_file() or side.read_text(encoding="ascii").split()[0] != _sha256_file(path):
            raise CollectorError(f"partition sidecar invalid: {path}")
    membership_files = sorted(MEMBERSHIP_DIR.glob("*.json"))
    snapshot_files = [path for path in membership_files if path.name != "manifest.json"]
    if len(snapshot_files) != len(partitions):
        raise CollectorError("membership snapshot count differs from partitions")
    for path in membership_files:
        side = path.with_name(path.name + ".sha256")
        if not side.is_file() or side.read_text(encoding="ascii").split()[0] != _sha256_file(path):
            raise CollectorError(f"membership sidecar invalid: {path.name}")
    log_records = _log_records()
    if len(log_records) < len(partitions):
        raise CollectorError("collection log is incomplete")
    latest_by_date = {str(record["date"]): record for record in log_records}
    for path in partitions:
        day = path.parent.name.removeprefix("date=")
        if latest_by_date.get(day, {}).get("hash") != _sha256_file(path):
            raise CollectorError(f"collection log hash does not match partition: {day}")
    try:
        ledger = ResearchLedger(DATA)
        ledger.verify()
        ledger_records = ledger.records()
    except Exception as exc:  # noqa: BLE001
        raise CollectorError(f"research ledger verification failed: {exc}") from exc
    ledger_binding = [
        record for record in ledger_records
        if record.operation == "r614_minute_5m_collector_published"
    ]
    if not ledger_binding:
        raise CollectorError("R614 ledger binding missing")
    published = result.metrics["collection_log"].get("latest_submitted") or {}
    if published.get("research_id") != RESEARCH_ID:
        raise CollectorError("published ledger binding is missing from result")
    forbidden = {
        "kline_minute_files": sum(1 for path in (DATA / "kline_minute").rglob("*") if path.is_file()),
        "kline_minute_bytes": sum(
            path.stat().st_size for path in (DATA / "kline_minute").rglob("*") if path.is_file()
        ),
    }
    if forbidden["kline_minute_files"] != 0 or forbidden["kline_minute_bytes"] != 0:
        raise CollectorError("forbidden 1-minute product store is not empty")
    self_test = _preflight_self_test()
    checks = {
        "preregistration_valid": True,
        "runner_hash_unchanged": prereg.runner_sha256 == _runner_sha256(),
        "result_contract_valid": True,
        "partition_count": len(partitions),
        "total_rows": int(result.metrics["collection"]["rows"]),
        "dataset_tree_sha256": _tree_hash(partitions, base=COLLECT_ROOT),
        "membership_snapshot_count": len(snapshot_files),
        "log_record_count": len(log_records),
        "ledger_verified": True,
        "ledger_record_id": ledger_binding[-1].record_id,
        "forbidden_product_store_empty": forbidden,
        "self_test": self_test,
    }
    if not all(
        checks[key]
        for key in (
            "preregistration_valid",
            "runner_hash_unchanged",
            "result_contract_valid",
            "ledger_verified",
        )
    ):
        raise CollectorError("preflight checks failed")
    return {"pass": True, "checks": checks}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("freeze", help="freeze the immutable preregistration")
    run_parser = subparsers.add_parser("run", help="collect bars and publish evidence")
    run_parser.add_argument("--date", default=_now().date().isoformat())
    run_parser.add_argument("--backfill-start", default=None)
    run_parser.add_argument("--symbols", choices=("current", "ever"), default="current")
    run_parser.add_argument("--retries", type=int, default=DEFAULT_RETRIES)
    run_parser.add_argument("--rate-seconds", type=float, default=RATE_SECONDS)
    resume_parser = subparsers.add_parser(
        "resume", help="publish evidence from immutable partitions after a source-gap failure"
    )
    resume_parser.add_argument("--date", default=_now().date().isoformat())
    resume_parser.add_argument("--symbols", choices=("current", "ever"), default="ever")
    subparsers.add_parser("preflight", help="verify the published collection evidence")
    args = parser.parse_args(argv)
    try:
        if args.command == "freeze":
            payload = freeze_preregistration()
        elif args.command == "run":
            payload = run_collection(
                target_date=date.fromisoformat(args.date),
                backfill_start=(
                    date.fromisoformat(args.backfill_start) if args.backfill_start else None
                ),
                symbols_pool=args.symbols,
                retries=args.retries,
                rate_seconds=args.rate_seconds,
            )
        elif args.command == "resume":
            payload = resuming_collection(
                target_date=date.fromisoformat(args.date),
                symbols_pool=args.symbols,
            )
        else:
            payload = preflight()
        print(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2))
        return 0
    except Exception as exc:  # noqa: BLE001 - command surface must fail closed
        print(
            json.dumps(
                {
                    "research_id": RESEARCH_ID,
                    "command": args.command,
                    "status": "failed",
                    "error": f"{type(exc).__name__}: {exc}",
                },
                ensure_ascii=False,
                sort_keys=True,
                indent=2,
            ),
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
