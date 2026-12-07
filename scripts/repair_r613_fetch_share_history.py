#!/usr/bin/env python3
"""R613-D: fetch share-capital history for the 460 R526/R387 ever-members.

This is a research-only repair script.  It reads the frozen R387 daily
membership file, fetches Eastmoney's raw ``RPT_F10_EH_EQUITY`` share-structure
history for every distinct symbol, and writes a research cache under
``data/research/r613_share_history/``.  It never writes the product
``data/financials/shares`` table.

Field semantics (from the R613 feasibility note):

* ``END_DATE``       -> ``change_date``  (share change / record date)
* ``NOTICE_DATE``    -> ``notice_date``  (announcement date; 1900-01-01 -> null)
* ``LISTING_DATE``   -> ``listing_date`` (new-share listing date; fallback change_date)
* ``TOTAL_SHARES``   -> ``total_shares`` (actual shares)
* ``UNLIMITED_SHARES`` -> ``unlimited_shares`` (actual shares)
* ``float_shares``     = ``UNLIMITED_SHARES`` when present; otherwise
  ``LISTED_A_SHARES + B_FREE_SHARE + H_FREE_SHARE + OTHER_FREE_SHARES``
  (null components treated as zero only when at least one component exists).
  ``FREE_SHARES`` is deliberately never used.

The script also produces a fail-closed QA report.  A failed QA gate exits
non-zero so the caller does not start R613-S.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import polars as pl
import requests

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OUT_DIR = DATA / "research" / "r613_share_history"
SHARE_EVENTS = OUT_DIR / "share_events.parquet"
FETCH_REPORT = OUT_DIR / "fetch_report.json"
FAILURES = OUT_DIR / "fetch_failures.json"
QA_REPORT = OUT_DIR / "qa_report.json"

MEMBERSHIP = DATA / "research" / "r387_membership" / "daily_snapshots.parquet"
R526_MEMBERSHIP = (
    DATA
    / "factor_research"
    / "research"
    / "r526_unified_pit_bundle_window"
    / "daily_snapshots.parquet"
)
LOCAL_SHARES = DATA / "financials" / "shares" / "part.parquet"

API_URL = "https://datacenter.eastmoney.com/securities/api/data/v1/get"
REPORT_NAME = "RPT_F10_EH_EQUITY"
# A full response is useful for provenance even though only selected fields are parsed.
REQUEST_COLUMNS = "ALL"
PAGE_SIZE = 500
REQUEST_INTERVAL_SECONDS = 0.2
MAX_ATTEMPTS = 4
REQUEST_TIMEOUT_SECONDS = 30
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)

RECORD_COLUMNS = [
    "symbol",
    "change_date",
    "notice_date",
    "listing_date",
    "total_shares",
    "unlimited_shares",
    "float_shares",
    "float_shares_source",
    "change_reason",
    "source",
    "raw_sha256",
    "fetched_at",
]

def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _new_session() -> requests.Session:
    session = requests.Session()
    # The workstation proxy at 127.0.0.1:10808 is known to produce ProxyError
    # for this endpoint.  Research fetches must go direct and not mutate env.
    session.trust_env = False
    session.headers.update({"User-Agent": USER_AGENT, "Accept": "application/json, text/plain, */*"})
    return session


def _parse_date(value: Any) -> date | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.lower() in {"nan", "null", "none"}:
        return None
    text = text[:10]
    if text == "1900-01-01":
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _number(value: Any) -> float | None:
    if value is None:
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(result):
        return None
    return result


def _request_symbol(session: requests.Session, symbol: str) -> tuple[list[dict[str, Any]], int, str, str | None]:
    """Fetch all pages for one symbol.  Returns rows, page count, raw hash, error."""
    params_base = {
        "reportName": REPORT_NAME,
        "columns": REQUEST_COLUMNS,
        "quoteColumns": "",
        "filter": f'(SECUCODE="{symbol}")',
        "pageNumber": "1",
        "pageSize": str(PAGE_SIZE),
        "sortTypes": "-1",
        "sortColumns": "END_DATE",
        "source": "HSF10",
        "client": "PC",
    }
    hasher = hashlib.sha256()
    rows: list[dict[str, Any]] = []
    last_error: str | None = None
    first_response: dict[str, Any] | None = None
    pages = 1
    page = 1
    while page <= pages:
        params = dict(params_base)
        params["pageNumber"] = str(page)
        response = None
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                response = session.get(
                    API_URL,
                    params=params,
                    timeout=REQUEST_TIMEOUT_SECONDS,
                )
                response.raise_for_status()
                payload = response.json()
                if not payload.get("success", False):
                    raise RuntimeError(
                        f"Eastmoney success=false code={payload.get('code')} "
                        f"message={payload.get('message')}"
                    )
                result = payload.get("result") or {}
                page_data = result.get("data") or []
                if page == 1:
                    first_response = payload
                    pages = max(1, int(result.get("pages") or 1))
                hasher.update(response.content)
                hasher.update(b"\0")
                rows.extend(page_data)
                last_error = None
                break
            except Exception as exc:  # network/JSON/HTTP errors all retried
                last_error = f"{type(exc).__name__}: {exc}"
                if attempt < MAX_ATTEMPTS:
                    time.sleep(0.5 * (2 ** (attempt - 1)) + random.random() * 0.2)
                else:
                    return rows, page, hasher.hexdigest(), last_error
        time.sleep(REQUEST_INTERVAL_SECONDS + random.random() * 0.05)
        page += 1
    if first_response is None:
        return rows, pages, hasher.hexdigest(), last_error
    return rows, pages, hasher.hexdigest(), None


def _normalise_record(
    symbol: str,
    row: dict[str, Any],
    *,
    raw_sha256: str,
    fetched_at: str,
) -> dict[str, Any] | None:
    change_date = _parse_date(row.get("END_DATE"))
    if change_date is None:
        return None
    notice_date = _parse_date(row.get("NOTICE_DATE"))
    listing_date = _parse_date(row.get("LISTING_DATE"))
    total_shares = _number(row.get("TOTAL_SHARES"))
    unlimited_shares = _number(row.get("UNLIMITED_SHARES"))
    components = [
        _number(row.get("LISTED_A_SHARES")),
        _number(row.get("B_FREE_SHARE")),
        _number(row.get("H_FREE_SHARE")),
        _number(row.get("OTHER_FREE_SHARES")),
    ]
    non_null_components = [value for value in components if value is not None]
    if unlimited_shares is not None and unlimited_shares > 0:
        float_shares = unlimited_shares
        float_shares_source = "UNLIMITED_SHARES"
    elif non_null_components:
        computed = sum(value for value in non_null_components if value > 0)
        float_shares = computed if computed > 0 else None
        float_shares_source = "LISTED_A+B+H+OTHER" if float_shares is not None else None
    else:
        float_shares = None
        float_shares_source = None
    return {
        "symbol": symbol,
        "change_date": change_date,
        "notice_date": notice_date,
        "listing_date": listing_date,
        "total_shares": total_shares,
        "unlimited_shares": unlimited_shares,
        "float_shares": float_shares,
        "float_shares_source": float_shares_source,
        "change_reason": None if row.get("CHANGE_REASON") is None else str(row.get("CHANGE_REASON")),
        "source": "eastmoney_RPT_F10_EH_EQUITY",
        "raw_sha256": raw_sha256,
        "fetched_at": fetched_at,
    }


def fetch_all(symbols: list[str]) -> tuple[pl.DataFrame, dict[str, Any], dict[str, Any]]:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    session = _new_session()
    all_records: list[dict[str, Any]] = []
    per_symbol: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    started = datetime.now().astimezone().isoformat(timespec="seconds")

    for index, symbol in enumerate(symbols, start=1):
        fetched_at = datetime.now().astimezone().isoformat(timespec="seconds")
        rows, pages, raw_hash, error = _request_symbol(session, symbol)
        normalised = []
        invalid_reasons: dict[str, int] = {}
        for row in rows:
            record = _normalise_record(
                symbol, row, raw_sha256=raw_hash, fetched_at=fetched_at
            )
            if record is None:
                invalid_reasons["missing_or_invalid_change_date"] = (
                    invalid_reasons.get("missing_or_invalid_change_date", 0) + 1
                )
                continue
            normalised.append(record)

        # Deduplicate identical change dates deterministically.  Prefer a
        # non-null notice/listing date, then the later notice date, then a
        # larger total-share record; this is a raw-event dedupe only, not the
        # PIT as-of table.
        deduped: dict[date, dict[str, Any]] = {}
        for record in sorted(
            normalised,
            key=lambda item: (
                item["change_date"],
                item["notice_date"] or date.min,
                item["listing_date"] or date.min,
                item["total_shares"] or -1.0,
            ),
        ):
            deduped[record["change_date"]] = record
        kept = [deduped[key] for key in sorted(deduped)]
        all_records.extend(kept)

        status = "ok" if kept else ("empty" if error is None else "error")
        entry = {
            "symbol": symbol,
            "status": status,
            "pages": pages,
            "raw_rows": len(rows),
            "kept_rows": len(kept),
            "invalid_rows": len(rows) - len(normalised),
            "invalid_reasons": invalid_reasons,
            "duplicate_change_dates": len(normalised) - len(kept),
            "raw_sha256": raw_hash,
            "fetched_at": fetched_at,
            "error": error,
        }
        per_symbol.append(entry)
        if status != "ok":
            failures.append(
                {
                    "symbol": symbol,
                    "kind": "request_error" if error else "empty_result",
                    "attempts": MAX_ATTEMPTS if error else 0,
                    "error": error or "Eastmoney returned no records",
                    "fetched_at": fetched_at,
                }
            )
        if index % 25 == 0 or index == len(symbols):
            print(
                json.dumps(
                    {
                        "progress": f"{index}/{len(symbols)}",
                        "records": len(all_records),
                        "failures": len(failures),
                    },
                    ensure_ascii=False,
                ),
                flush=True,
            )

    frame = pl.DataFrame(all_records, schema_overrides={
        "symbol": pl.String,
        "change_date": pl.Date,
        "notice_date": pl.Date,
        "listing_date": pl.Date,
        "total_shares": pl.Float64,
        "unlimited_shares": pl.Float64,
        "float_shares": pl.Float64,
        "float_shares_source": pl.String,
        "change_reason": pl.String,
        "source": pl.String,
        "raw_sha256": pl.String,
        "fetched_at": pl.String,
    }) if all_records else pl.DataFrame(schema={
        "symbol": pl.String, "change_date": pl.Date, "notice_date": pl.Date,
        "listing_date": pl.Date, "total_shares": pl.Float64,
        "unlimited_shares": pl.Float64, "float_shares": pl.Float64,
        "float_shares_source": pl.String, "change_reason": pl.String,
        "source": pl.String, "raw_sha256": pl.String, "fetched_at": pl.String,
    })
    if frame.height:
        frame = frame.sort(["symbol", "change_date"])
    fetch_report = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "started_at": started,
        "api_url": API_URL,
        "report_name": REPORT_NAME,
        "request_columns": REQUEST_COLUMNS,
        "request_interval_seconds": REQUEST_INTERVAL_SECONDS,
        "max_attempts": MAX_ATTEMPTS,
        "trust_env": False,
        "symbols_total": len(symbols),
        "symbols_with_records": sum(1 for row in per_symbol if row["kept_rows"] > 0),
        "symbols_failed_or_empty": len(failures),
        "raw_rows": sum(row["raw_rows"] for row in per_symbol),
        "kept_rows": frame.height,
        "duplicate_change_dates_removed": sum(row["duplicate_change_dates"] for row in per_symbol),
        "per_symbol": per_symbol,
    }
    failure_payload = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "symbols_total": len(symbols),
        "failure_count": len(failures),
        "failures": failures,
    }
    return frame, fetch_report, failure_payload


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def build_pit_table(frame: pl.DataFrame) -> pl.DataFrame:
    """Build the deterministic PIT event table used by the QA audit and R613-S."""
    valid = frame.filter(
        pl.col("change_date").is_not_null()
        & pl.col("notice_date").is_not_null()
        & pl.col("total_shares").is_not_null()
        & (pl.col("total_shares") > 0)
        & pl.col("float_shares").is_not_null()
        & (pl.col("float_shares") > 0)
        & (pl.col("float_shares") <= pl.col("total_shares"))
    ).with_columns(
        pl.max_horizontal(
            "change_date",
            "notice_date",
            pl.col("listing_date").fill_null(pl.col("change_date")),
        ).alias("pit_date")
    )
    # Same (symbol, pit_date): keep the latest change_date; notice_date and
    # total/float are deterministic secondary tie-breakers.
    return (
        valid.sort(
            ["symbol", "pit_date", "change_date", "notice_date", "total_shares", "float_shares"]
        )
        .unique(subset=["symbol", "pit_date"], keep="last", maintain_order=True)
        .sort(["symbol", "pit_date"])
    )


def _asof_latest_pit(
    pit: pl.DataFrame, panel: pl.DataFrame
) -> pl.DataFrame:
    """Return selected PIT record per (symbol, date) with strict date > pit_date."""
    right = pit.select(
        "symbol",
        pl.col("pit_date").alias("_pit_date"),
        pl.col("change_date").alias("_pit_change_date"),
        pl.col("notice_date").alias("_pit_notice_date"),
    ).sort(["symbol", "_pit_date"])
    left = panel.select("symbol", pl.col("date").cast(pl.Date)).sort(["symbol", "date"])
    joined = left.join_asof(
        right,
        left_on="date",
        right_on="_pit_date",
        by="symbol",
        strategy="backward",
        check_sortedness=False,
    )
    return joined.with_columns(
        pl.when(pl.col("date") > pl.col("_pit_date"))
        .then(pl.col("_pit_date"))
        .otherwise(None)
        .alias("selected_pit_date")
    )


def _history_start_coverage(frame: pl.DataFrame, membership: pl.DataFrame) -> dict[str, Any]:
    """Diagnostic: is the first share record early enough for the membership span?

    A share-structure record is a state that remains valid until the next
    change, so the relevant depth check is whether the first observed record
    predates 2018-01-01 (for old listings) or appears within one year of the
    symbol's first R387 membership session (for later listings).
    """
    by_symbol = frame.filter(pl.col("change_date").is_not_null()).group_by("symbol").agg(
        pl.col("change_date").min().alias("first_change"),
        pl.col("change_date").max().alias("last_change"),
    )
    membership_bounds = membership.group_by("symbol").agg(
        pl.col("date").min().alias("first_member"),
        pl.col("date").max().alias("last_member"),
    )
    joined = membership_bounds.join(by_symbol, on="symbol", how="left")
    rows = []
    for row in joined.iter_rows(named=True):
        expected_start = max(row["first_member"], date(2018, 1, 1))
        first_change = row["first_change"]
        ok = first_change is not None and first_change <= expected_start + timedelta(days=365)
        rows.append(
            {
                "symbol": row["symbol"],
                "first_member": row["first_member"].isoformat(),
                "first_change": first_change.isoformat() if first_change else None,
                "expected_start": expected_start.isoformat(),
                "ok": ok,
            }
        )
    failures = [row for row in rows if not row["ok"]]
    return {
        "symbols": len(rows),
        "symbols_with_early_first_record": len(rows) - len(failures),
        "ratio": round((len(rows) - len(failures)) / len(rows), 6) if rows else 0.0,
        "failures": failures[:50],
    }


def _shares_overlap(frame: pl.DataFrame) -> dict[str, Any]:
    """Compare overlapping total-share records against the product shares table.

    CNINFO stores share counts in 万股, so an exact float comparison is too
    strict; a 0.1% relative tolerance captures the source rounding.  Larger
    discrepancies are classified as event-date offsets when the same value
    appears nearby in the other source, or listed as residual cross-source
    differences.
    """
    local = pl.read_parquet(LOCAL_SHARES).with_columns(
        pl.col("period_end").cast(pl.Utf8).str.slice(0, 10).str.to_date().alias("_local_date"),
        pl.col("total_shares").cast(pl.Float64),
        pl.col("float_shares").cast(pl.Float64),
    )
    em = frame.filter(
        pl.col("total_shares").is_not_null() & pl.col("change_date").is_not_null()
    ).select(
        "symbol",
        pl.col("change_date").alias("_local_date"),
        pl.col("total_shares").alias("_em_total"),
        pl.col("float_shares").alias("_em_float"),
    )
    common = local.join(em, on=["symbol", "_local_date"], how="inner")
    if common.height:
        common = common.with_columns(
            (
                (pl.col("total_shares") - pl.col("_em_total")).abs()
                / pl.max_horizontal(
                    pl.col("total_shares").abs(), pl.col("_em_total").abs(), pl.lit(1.0)
                )
            ).alias("_total_rel_diff")
        )
        exact = common.filter(pl.col("total_shares") == pl.col("_em_total")).height
        close_1e6 = common.filter(pl.col("_total_rel_diff") <= 1e-6).height
        close_1e3 = common.filter(pl.col("_total_rel_diff") <= 1e-3).height

        local_map: dict[str, list[tuple[date, float]]] = {}
        for row in local.select("symbol", "_local_date", "total_shares").iter_rows(named=True):
            local_map.setdefault(row["symbol"], []).append(
                (row["_local_date"], float(row["total_shares"]))
            )
        em_map: dict[str, list[tuple[date, float]]] = {}
        for row in em.select("symbol", "_local_date", "_em_total").iter_rows(named=True):
            em_map.setdefault(row["symbol"], []).append(
                (row["_local_date"], float(row["_em_total"]))
            )

        def relative(left: float, right: float) -> float:
            return abs(left - right) / max(abs(left), abs(right), 1.0)

        rounding = 0
        event_offset = 0
        unexplained: list[dict[str, Any]] = []
        for row in common.filter(pl.col("_total_rel_diff") > 1e-6).iter_rows(named=True):
            rel = float(row["_total_rel_diff"])
            if rel <= 1e-3:
                rounding += 1
                continue
            symbol = row["symbol"]
            when = row["_local_date"]
            local_total = float(row["total_shares"])
            em_total = float(row["_em_total"])
            nearby_local_matches_em = any(
                abs((other_date - when).days) <= 30 and relative(value, em_total) <= 1e-4
                for other_date, value in local_map.get(symbol, [])
            )
            nearby_em_matches_local = any(
                abs((other_date - when).days) <= 30 and relative(value, local_total) <= 1e-4
                for other_date, value in em_map.get(symbol, [])
            )
            if nearby_local_matches_em or nearby_em_matches_local:
                event_offset += 1
            else:
                unexplained.append(
                    {
                        "symbol": symbol,
                        "period_end": when.isoformat(),
                        "local_total": local_total,
                        "em_total": em_total,
                        "relative_diff": round(rel, 6),
                    }
                )
        mismatches = (
            common.filter(pl.col("_total_rel_diff") > 1e-3)
            .sort("_total_rel_diff", descending=True)
            .select(
                "symbol",
                pl.col("_local_date").cast(pl.Utf8).alias("period_end"),
                pl.col("total_shares").alias("local_total"),
                pl.col("_em_total").alias("em_total"),
                "_total_rel_diff",
            )
            .head(30)
            .to_dicts()
        )
    else:
        exact = close_1e6 = close_1e3 = 0
        rounding = event_offset = 0
        unexplained = []
        mismatches = []

    # Fair latest comparison: EM records only through the local table's last
    # period_end, so post-snapshot EM updates are not treated as mismatches.
    local_max_date = local["_local_date"].max()
    r526 = pl.read_parquet(R526_MEMBERSHIP, columns=["query_date", "symbol"])
    last_date = r526["query_date"].max()
    current = set(r526.filter(pl.col("query_date") == last_date)["symbol"].to_list())
    latest_em = (
        em.filter(
            pl.col("symbol").is_in(sorted(current))
            & (pl.col("_local_date") <= local_max_date)
        )
        .sort(["symbol", "_local_date"])
        .group_by("symbol")
        .agg(pl.col("_em_total").last().alias("em_latest_total"), pl.col("_local_date").last().alias("em_latest_date"))
    )
    latest_local = (
        local.filter(pl.col("symbol").is_in(sorted(current)))
        .sort(["symbol", "_local_date"])
        .group_by("symbol")
        .agg(pl.col("total_shares").last().alias("local_latest_total"), pl.col("_local_date").last().alias("local_latest_date"))
    )
    latest = latest_em.join(latest_local, on="symbol", how="inner")
    latest_match = 0
    latest_rows = []
    for row in latest.iter_rows(named=True):
        rel = abs(row["em_latest_total"] - row["local_latest_total"]) / max(
            abs(row["em_latest_total"]), abs(row["local_latest_total"]), 1.0
        )
        if rel <= 1e-6:
            latest_match += 1
        else:
            latest_rows.append(
                {
                    **row,
                    "em_latest_date": row["em_latest_date"].isoformat() if row["em_latest_date"] else None,
                    "local_latest_date": row["local_latest_date"].isoformat() if row["local_latest_date"] else None,
                    "rel_diff": round(rel, 8),
                }
            )

    return {
        "common_symbol_date_records": common.height,
        "total_exact_matches": exact,
        "total_exact_match_ratio": round(exact / common.height, 6) if common.height else 0.0,
        "total_close_matches_rel_1e_6": close_1e6,
        "total_match_ratio_rel_1e_6": round(close_1e6 / common.height, 6) if common.height else 0.0,
        "total_close_matches_rel_1e_3": close_1e3,
        "total_match_ratio_rel_1e_3": round(close_1e3 / common.height, 6) if common.height else 0.0,
        "mismatch_classification": {
            "rounding_le_0_1pct": rounding,
            "event_date_offset": event_offset,
            "residual_cross_source": len(unexplained),
            "unexplained_examples": unexplained[:30],
        },
        "mismatch_examples_gt_0_1pct": mismatches,
        "current_members": len(current),
        "local_shares_last_period_end": local_max_date.isoformat() if local_max_date else None,
        "latest_record_compared": latest.height,
        "latest_total_close_matches": latest_match,
        "latest_total_match_ratio": round(latest_match / latest.height, 6) if latest.height else 0.0,
        "latest_mismatch_examples": sorted(latest_rows, key=lambda item: -item["rel_diff"])[:30],
    }


def build_qa_report(frame: pl.DataFrame) -> dict[str, Any]:
    membership = pl.read_parquet(MEMBERSHIP, columns=["query_date", "symbol"]).select(
        pl.col("query_date").cast(pl.Date).alias("date"), pl.col("symbol").cast(pl.String)
    )
    symbols = sorted(membership["symbol"].unique().to_list())
    valid_numeric = frame.filter(
        pl.col("change_date").is_not_null()
        & pl.col("total_shares").is_not_null()
        & (pl.col("total_shares") > 0)
        & pl.col("float_shares").is_not_null()
        & (pl.col("float_shares") > 0)
    )
    valid_pit_numeric = valid_numeric.filter(pl.col("notice_date").is_not_null())
    symbols_with_records = sorted(frame["symbol"].unique().to_list())
    symbols_with_valid_history = sorted(valid_pit_numeric["symbol"].unique().to_list())
    missing_symbols = sorted(set(symbols) - set(symbols_with_valid_history))

    notice_coverage = (
        round(valid_numeric.filter(pl.col("notice_date").is_not_null()).height / valid_numeric.height, 6)
        if valid_numeric.height
        else 0.0
    )
    total_positive = valid_numeric.height
    float_gt_total = valid_numeric.filter(pl.col("float_shares") > pl.col("total_shares")).height
    unlimited_gt_total = frame.filter(
        pl.col("unlimited_shares").is_not_null()
        & pl.col("total_shares").is_not_null()
        & (pl.col("unlimited_shares") > pl.col("total_shares"))
    ).height
    float_null = frame.filter(pl.col("float_shares").is_null()).height
    total_null_or_nonpositive = frame.filter(
        pl.col("total_shares").is_null() | (pl.col("total_shares") <= 0)
    ).height
    float_nonpositive = frame.filter(
        pl.col("float_shares").is_not_null() & (pl.col("float_shares") <= 0)
    ).height

    pit = build_pit_table(frame)
    eval_membership = membership.filter(
        (pl.col("date") >= date(2022, 5, 5)) & (pl.col("date") <= date(2026, 11, 5))
    )
    selected = _asof_latest_pit(pit, eval_membership)
    pit_violations = selected.filter(
        pl.col("selected_pit_date").is_not_null()
        & ~(pl.col("date") > pl.col("selected_pit_date"))
    ).height
    missing_notice_used = selected.filter(
        pl.col("selected_pit_date").is_not_null() & pl.col("_pit_notice_date").is_null()
    ).height
    duplicate_symbol_pit = pit.group_by(["symbol", "pit_date"]).len().filter(pl.col("len") > 1).height
    duplicate_symbol_change = frame.group_by(["symbol", "change_date"]).len().filter(pl.col("len") > 1).height

    overlap = _shares_overlap(frame)
    history_start = _history_start_coverage(frame, membership)

    gates = {
        "symbol_coverage_ge_0_95": {
            "value": round(len(symbols_with_valid_history) / len(symbols), 6) if symbols else 0.0,
            "threshold": 0.95,
            "passed": len(symbols_with_valid_history) >= math.ceil(0.95 * len(symbols)),
            "valid_symbols": len(symbols_with_valid_history),
            "total_symbols": len(symbols),
        },
        "notice_date_coverage_ge_0_99": {
            "value": notice_coverage,
            "threshold": 0.99,
            "passed": notice_coverage >= 0.99,
        },
        "pit_violations_zero": {
            "value": pit_violations,
            "threshold": 0,
            "passed": pit_violations == 0 and missing_notice_used == 0,
            "missing_notice_used": missing_notice_used,
        },
        "unlimited_le_total": {
            "value": unlimited_gt_total,
            "threshold": 0,
            "passed": unlimited_gt_total == 0 and float_gt_total == 0,
            "float_gt_total": float_gt_total,
        },
        "shares_overlap_total_match_ge_0_99": {
            "value": overlap["total_match_ratio_rel_1e_3"],
            "threshold": 0.99,
            "passed": overlap["total_match_ratio_rel_1e_3"] >= 0.99,
            "tolerance": "0.1% relative difference (CNINFO 万股 rounding)",
            "common_records": overlap["common_symbol_date_records"],
            "exact_match_ratio": overlap["total_exact_match_ratio"],
            "rel_1e_6_match_ratio": overlap["total_match_ratio_rel_1e_6"],
        },
    }
    blocking = [name for name, value in gates.items() if not value["passed"]]
    return {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "status": "passed" if not blocking else "failed",
        "inputs": {
            "membership": {
                "path": MEMBERSHIP.relative_to(ROOT).as_posix(),
                "sha256": sha256(MEMBERSHIP),
                "symbols": len(symbols),
            },
            "r526_membership": {
                "path": R526_MEMBERSHIP.relative_to(ROOT).as_posix(),
                "sha256": sha256(R526_MEMBERSHIP),
            },
            "local_shares": {
                "path": LOCAL_SHARES.relative_to(ROOT).as_posix(),
                "sha256": sha256(LOCAL_SHARES),
            },
            "share_events": {
                "path": SHARE_EVENTS.relative_to(ROOT).as_posix(),
                "sha256": sha256(SHARE_EVENTS) if SHARE_EVENTS.exists() else None,
                "rows": frame.height,
                "symbols": len(symbols_with_records),
            },
        },
        "symbol_coverage": {
            "total_symbols": len(symbols),
            "symbols_with_any_records": len(symbols_with_records),
            "symbols_with_valid_history": len(symbols_with_valid_history),
            "coverage_ratio": round(len(symbols_with_valid_history) / len(symbols), 6) if symbols else 0.0,
            "missing_symbols": missing_symbols,
        },
        "record_validity": {
            "raw_rows": frame.height,
            "valid_numeric_records": valid_numeric.height,
            "records_with_notice_date": valid_numeric.filter(pl.col("notice_date").is_not_null()).height,
            "notice_date_coverage": notice_coverage,
            "total_null_or_nonpositive": total_null_or_nonpositive,
            "float_null": float_null,
            "float_nonpositive": float_nonpositive,
            "float_gt_total": float_gt_total,
            "unlimited_gt_total": unlimited_gt_total,
            "duplicate_symbol_change_date": duplicate_symbol_change,
        },
        "pit": {
            "pit_records": pit.height,
            "duplicate_symbol_pit_date": duplicate_symbol_pit,
            "eval_membership_rows": eval_membership.height,
            "eval_rows_with_selected_record": selected.filter(pl.col("selected_pit_date").is_not_null()).height,
            "pit_violations": pit_violations,
            "missing_notice_used": missing_notice_used,
        },
        "history_start_coverage_diagnostic": history_start,
        "shares_overlap": overlap,
        "gates": gates,
        "blocking_reasons": blocking,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--qa-only", action="store_true", help="Only rebuild qa_report.json from existing share_events.parquet")
    parser.add_argument("--limit", type=int, default=None, help="Debug limit on symbol count")
    args = parser.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    if args.qa_only:
        if not SHARE_EVENTS.exists():
            raise FileNotFoundError(SHARE_EVENTS)
        frame = pl.read_parquet(SHARE_EVENTS)
    else:
        membership = pl.read_parquet(MEMBERSHIP, columns=["symbol"])
        symbols = sorted(membership["symbol"].unique().to_list())
        if args.limit:
            symbols = symbols[: args.limit]
        frame, fetch_report, failure_payload = fetch_all(symbols)
        # Write immutable research cache files (refuse to overwrite).
        for path in (SHARE_EVENTS, FETCH_REPORT, FAILURES, QA_REPORT):
            if path.exists():
                raise FileExistsError(f"R613 research cache already exists: {path}")
        frame.write_parquet(SHARE_EVENTS, compression="zstd")
        _write_json(FETCH_REPORT, fetch_report)
        _write_json(FAILURES, failure_payload)

    qa = build_qa_report(frame)
    _write_json(QA_REPORT, qa)
    print(json.dumps({"status": qa["status"], "blocking_reasons": qa["blocking_reasons"], "qa_report": QA_REPORT.relative_to(ROOT).as_posix()}, ensure_ascii=False))
    return 0 if qa["status"] == "passed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
