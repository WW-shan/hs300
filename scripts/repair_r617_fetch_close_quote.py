#!/usr/bin/env python3
"""Fetch and validate the post-close Sina quote snapshot for R617.

The historical daily endpoints lag the cash close on 2026-12-07.  This repair
collector only persists a quote snapshot after the same-symbol quote proves the
requested session date and a post-15:00 timestamp.  It never treats an intraday
or prior-session quote as a daily close.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import date, datetime, time as clock_time
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.market_time import CN_TZ, cn_now  # noqa: E402

OBSERVATION_DATE = date(2026, 12, 7)
DAILY_CLOSE = clock_time(15, 0)
ENDPOINT = "https://hq.sinajs.cn/list={codes}"
REFERER = "https://finance.sina.com.cn"
USER_AGENT = "Mozilla/5.0"
HEADERS = {"Referer": REFERER, "User-Agent": USER_AGENT}
SOURCE = "sina_realtime_close_quote_provisional"
QUOTE_ROOT = ROOT / "data" / "research" / "r617_close_quote"
STOCK_QUOTE = QUOTE_ROOT / "2026-12-07.parquet"
INDEX_QUOTE = QUOTE_ROOT / "index_000300_2026-12-07.parquet"
FAILURES = QUOTE_ROOT / "2026-12-07_failures.json"
MANIFEST = QUOTE_ROOT / "2026-12-07_manifest.json"
EVER_MEMBERS = ROOT / "data" / "research" / "r387_membership" / "daily_snapshots.parquet"
CURRENT_MEMBERS = ROOT / "data" / "hs300" / "current_members.json"

BATCH_SIZE = 50
BATCH_ATTEMPTS = 3
SINGLE_ATTEMPTS = 5
REQUEST_TIMEOUT_SECONDS = 12
BATCH_PAUSE_SECONDS = 0.35
SINGLE_PAUSE_SECONDS = 0.08
EXPECTED_EVER_COUNT = 460
EXPECTED_V7_UNIVERSE_COUNT = 459

_QUOTE_RE = re.compile(r'var hq_str_([a-z]{2}\d{6})="([^"]*)";')


def _canonical_json(value: Any) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _hash_json(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value)).hexdigest()


def _sidecar(path: Path) -> None:
    path.with_name(path.name + ".sha256").write_text(
        f"{sha256(path)}  {path.name}\n", encoding="ascii"
    )


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        raise FileExistsError(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_bytes(_canonical_json(payload) + b"\n")
    os.link(tmp, path)
    tmp.unlink()
    _sidecar(path)


def _atomic_write_parquet(path: Path, frame: pl.DataFrame) -> None:
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        raise FileExistsError(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    frame.write_parquet(tmp)
    os.link(tmp, path)
    tmp.unlink()
    _sidecar(path)


def _sina_code(symbol: str) -> str:
    code, suffix = str(symbol).split(".", 1)
    prefix = {"SH": "sh", "SZ": "sz", "BJ": "bj"}.get(suffix)
    if prefix is None:
        raise ValueError(f"unsupported exchange suffix: {symbol}")
    return f"{prefix}{code}"


def _canonical_symbol(sina_code: str) -> str:
    prefix, code = sina_code[:2], sina_code[2:]
    return f"{code}.{prefix.upper()}"


def _fetch_text(codes: Sequence[str], *, attempts: int, pause: float) -> tuple[str | None, list[str]]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    url = ENDPOINT.format(codes=",".join(codes))
    errors: list[str] = []
    for attempt in range(1, attempts + 1):
        try:
            request = urllib.request.Request(url, headers=HEADERS)
            with opener.open(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
                raw = response.read()
            text = raw.decode("gbk", errors="strict")
            if 'hq_str_sys_auth="FAILED"' in text:
                raise RuntimeError("Sina quote authorization failed for the request batch")
            if not text.strip():
                raise RuntimeError("Sina quote returned an empty response")
            return text, errors
        except Exception as exc:  # noqa: BLE001 - every failure is retained
            errors.append(f"attempt {attempt}: {type(exc).__name__}: {exc}")
            if attempt < attempts:
                time.sleep(pause * attempt)
    return None, errors


def _validate_quote_fields(
    *,
    symbol: str,
    parts: Sequence[str],
    observation_date: date,
    volume_to_hands: bool,
    fetched_at: str,
) -> tuple[dict[str, Any] | None, str | None]:
    if len(parts) < 32:
        return None, f"field_count={len(parts)} below 32"
    quote_date, quote_time = parts[30], parts[31]
    try:
        quote_dt = datetime.strptime(
            f"{quote_date} {quote_time}", "%Y-%m-%d %H:%M:%S"
        )
    except ValueError as exc:
        return None, f"invalid quote timestamp {quote_date!r} {quote_time!r}: {exc}"
    if quote_date != observation_date.isoformat():
        return None, f"quote date mismatch: {quote_date} != {observation_date.isoformat()}"
    if quote_dt.time() < DAILY_CLOSE:
        return None, f"quote time before close: {quote_time} < {DAILY_CLOSE.isoformat()}"
    try:
        quote_open = float(parts[1])
        prev_close = float(parts[2])
        close = float(parts[3])
        high = float(parts[4])
        low = float(parts[5])
        source_volume = float(parts[8])
        amount = float(parts[9])
    except ValueError as exc:
        return None, f"invalid numeric quote field: {exc}"
    numeric = (quote_open, prev_close, close, high, low, source_volume, amount)
    if not all(math.isfinite(value) for value in numeric):
        return None, "non-finite quote numeric field"
    if min(quote_open, prev_close, close, high, low) <= 0:
        return None, "non-positive OHLC/previous-close value"
    if high < max(quote_open, close) or low > min(quote_open, close):
        return None, "inconsistent OHLC interval"
    if source_volume < 0 or amount < 0:
        return None, "negative volume or amount"
    volume = math.floor(source_volume / 100.0) if volume_to_hands else math.floor(source_volume)
    return {
        "symbol": symbol,
        "date": observation_date,
        "open": quote_open,
        "high": high,
        "low": low,
        "close": close,
        "prev_close": prev_close,
        "volume": volume,
        "volume_source": source_volume,
        "volume_source_unit": "shares",
        "amount": amount,
        "quote_name": parts[0],
        "quote_date": quote_date,
        "quote_time": quote_time,
        "quote_source": SOURCE,
        "quote_fetched_at": fetched_at,
    }, None


def _parse_stock_response(
    text: str,
    *,
    expected: Sequence[str],
    fetched_at: str,
    volume_to_hands: bool = True,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    expected_map = {_sina_code(symbol): symbol for symbol in expected}
    rows: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    seen: set[str] = set()
    for match in _QUOTE_RE.finditer(text):
        code, payload = match.group(1), match.group(2)
        symbol = expected_map.get(code)
        if symbol is None:
            continue
        seen.add(symbol)
        row, error = _validate_quote_fields(
            symbol=symbol,
            parts=payload.split(","),
            observation_date=OBSERVATION_DATE,
            volume_to_hands=volume_to_hands,
            fetched_at=fetched_at,
        )
        if row is not None:
            rows.append(row)
        else:
            failures.append({"symbol": symbol, "sina_code": code, "reason": error})
    for symbol in expected:
        if symbol not in seen:
            failures.append(
                {
                    "symbol": symbol,
                    "sina_code": _sina_code(symbol),
                    "reason": "quote response missing",
                }
            )
    return rows, failures


def _fetch_stock_batch(
    batch: Sequence[str], *, fetched_at: str
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    codes = [_sina_code(symbol) for symbol in batch]
    text, errors = _fetch_text(codes, attempts=BATCH_ATTEMPTS, pause=1.0)
    if text is not None:
        rows, failures = _parse_stock_response(
            text, expected=batch, fetched_at=fetched_at
        )
        if rows:
            return rows, failures, {
                "mode": "batch",
                "batch_size": len(batch),
                "errors": errors,
            }

    # The endpoint intermittently rejects comma-separated lists.  A single-code
    # request is the same source and keeps the collection fail-closed.
    rows: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    singles: list[dict[str, Any]] = []
    for index, symbol in enumerate(batch, start=1):
        code = _sina_code(symbol)
        single_text, single_errors = _fetch_text(
            [code], attempts=SINGLE_ATTEMPTS, pause=1.0
        )
        singles.append(
            {
                "symbol": symbol,
                "attempted": True,
                "errors": single_errors,
                "response": single_text is not None,
            }
        )
        if single_text is None:
            failures.append(
                {
                    "symbol": symbol,
                    "sina_code": code,
                    "reason": "single-code quote request failed",
                    "errors": single_errors,
                }
            )
        else:
            one_rows, one_failures = _parse_stock_response(
                single_text, expected=[symbol], fetched_at=fetched_at
            )
            rows.extend(one_rows)
            failures.extend(one_failures)
        if index < len(batch):
            time.sleep(SINGLE_PAUSE_SECONDS)
    return rows, failures, {
        "mode": "single_fallback",
        "batch_size": len(batch),
        "errors": errors,
        "single_requests": singles,
    }


def _fetch_index(fetched_at: str) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any]]:
    text, errors = _fetch_text(["sh000300"], attempts=SINGLE_ATTEMPTS, pause=1.0)
    if text is None:
        return {}, [
            {"symbol": "000300.SH", "sina_code": "sh000300", "reason": "quote request failed", "errors": errors}
        ], {"mode": "single", "errors": errors}
    rows, failures = _parse_stock_response(
        text,
        expected=["000300.SH"],
        fetched_at=fetched_at,
        volume_to_hands=False,
    )
    return (rows[0] if rows else {}), failures, {"mode": "single", "errors": errors}


def _load_ever_members() -> list[str]:
    frame = pl.read_parquet(EVER_MEMBERS, columns=["symbol"])
    symbols = sorted({str(value) for value in frame["symbol"].drop_nulls().unique().to_list()})
    if len(symbols) != EXPECTED_EVER_COUNT:
        raise RuntimeError(
            f"ever-member pool changed: expected {EXPECTED_EVER_COUNT}, got {len(symbols)}"
        )
    return symbols


def _v7_universe() -> list[str]:
    paths = sorted(
        (ROOT / "data" / "ext_data" / "alt_hs300_v5_2026_12_06" / "timeseries").glob(
            "date=*/part.parquet"
        )
    )
    if not paths:
        raise FileNotFoundError("v5 timeseries")
    symbols = sorted(
        {str(value) for value in pl.read_parquet(paths[-1], columns=["symbol"])["symbol"]}
    )
    if len(symbols) != EXPECTED_V7_UNIVERSE_COUNT:
        raise RuntimeError(
            f"v7 scan universe changed: expected {EXPECTED_V7_UNIVERSE_COUNT}, got {len(symbols)}"
        )
    return symbols


def _current_members() -> tuple[dict[str, Any], list[str]]:
    payload = json.loads(CURRENT_MEMBERS.read_text(encoding="utf-8"))
    members = payload.get("members") or []
    symbols = sorted(
        str(item["symbol"] if isinstance(item, Mapping) else item) for item in members
    )
    if len(symbols) != 300 or int(payload.get("count") or 0) != 300:
        raise RuntimeError(
            f"current HS300 membership changed: expected 300, got {len(symbols)}"
        )
    return payload, symbols


def _stable_frame(rows: Iterable[Mapping[str, Any]]) -> pl.DataFrame:
    schema = {
        "symbol": pl.String,
        "date": pl.Date,
        "open": pl.Float64,
        "high": pl.Float64,
        "low": pl.Float64,
        "close": pl.Float64,
        "prev_close": pl.Float64,
        "volume": pl.Int64,
        "volume_source": pl.Float64,
        "volume_source_unit": pl.String,
        "amount": pl.Float64,
        "quote_name": pl.String,
        "quote_date": pl.String,
        "quote_time": pl.String,
        "quote_source": pl.String,
        "quote_fetched_at": pl.String,
    }
    return pl.DataFrame(list(rows), schema=schema).sort("symbol")


def fetch() -> dict[str, Any]:
    if any(
        path.exists() or path.with_name(path.name + ".sha256").exists()
        for path in (STOCK_QUOTE, INDEX_QUOTE, FAILURES, MANIFEST)
    ):
        raise FileExistsError("R617 close-quote artifacts already exist; verify instead")
    fetched_at = cn_now().isoformat(timespec="seconds")
    ever = _load_ever_members()
    v7_universe = _v7_universe()
    current_payload, current_symbols = _current_members()
    stock_rows: list[dict[str, Any]] = []
    stock_failures: list[dict[str, Any]] = []
    request_batches: list[dict[str, Any]] = []
    for start in range(0, len(ever), BATCH_SIZE):
        batch = ever[start : start + BATCH_SIZE]
        rows, failures, request = _fetch_stock_batch(batch, fetched_at=fetched_at)
        stock_rows.extend(rows)
        stock_failures.extend(failures)
        request_batches.append(
            {
                "offset": start,
                "symbols": len(batch),
                "success": len(rows),
                "failure": len(failures),
                **request,
            }
        )
        print(
            f"R617 quote {min(start + BATCH_SIZE, len(ever))}/{len(ever)} "
            f"success={len(stock_rows)} failed={len(stock_failures)}",
            file=sys.stderr,
            flush=True,
        )
        time.sleep(BATCH_PAUSE_SECONDS)

    stock_frame = _stable_frame(stock_rows)
    successful_symbols = set(stock_frame["symbol"].to_list()) if not stock_frame.is_empty() else set()
    missing_v7 = sorted(set(v7_universe) - successful_symbols)
    missing_current = sorted(set(current_symbols) - successful_symbols)
    index_row, index_failures, index_request = _fetch_index(fetched_at)
    if index_row:
        index_frame = _stable_frame([index_row])
    else:
        index_frame = _stable_frame([])

    failure_payload = {
        "schema_version": 1,
        "research_id": "R617",
        "observation_date": OBSERVATION_DATE.isoformat(),
        "source": SOURCE,
        "requested_ever_members": len(ever),
        "success": int(stock_frame.height),
        "failure": len(stock_failures),
        "failures": sorted(stock_failures, key=lambda row: str(row["symbol"])),
        "missing_v7_universe": missing_v7,
        "missing_current_members": missing_current,
        "index_requested": 1,
        "index_success": int(index_frame.height),
        "index_failures": index_failures,
    }
    manifest = {
        "schema_version": 1,
        "research_id": "R617",
        "observation_date": OBSERVATION_DATE.isoformat(),
        "source": SOURCE,
        "source_endpoint": ENDPOINT.format(codes="<up to 50 canonical sh/sz codes>"),
        "referer": REFERER,
        "trust_env": False,
        "fetched_at": fetched_at,
        "daily_close": f"{OBSERVATION_DATE.isoformat()}T{DAILY_CLOSE.isoformat()}+08:00",
        "gates": {
            "quote_date_equals_observation_date": True,
            "quote_time_at_or_after_15_00": True,
            "positive_ohlc_and_prev_close": True,
            "finite_numeric_fields": True,
            "stock_volume_source_to_hands": "floor(source_volume / 100)",
            "index_volume_source_unit": "shares",
            "failed_symbols_excluded": True,
            "current_members_complete": not missing_current,
        },
        "universe": {
            "ever_member_source": EVER_MEMBERS.relative_to(ROOT).as_posix(),
            "ever_member_count": len(ever),
            "v5_scan_universe_source": "data/ext_data/alt_hs300_v5_2026_12_06/timeseries/date=2026-12-02/part.parquet",
            "v5_scan_universe_count": len(v7_universe),
            "v5_scan_universe_sha256": _hash_json(v7_universe),
            "current_members_source": CURRENT_MEMBERS.relative_to(ROOT).as_posix(),
            "current_members_as_of": current_payload.get("as_of"),
            "current_members_count": len(current_symbols),
            "current_members_sha256": _hash_json(current_payload.get("members") or []),
        },
        "requests": request_batches,
        "stock_quote": {
            "path": STOCK_QUOTE.relative_to(ROOT).as_posix(),
            "requested": len(ever),
            "success": int(stock_frame.height),
            "failure": len(stock_failures),
            "missing_v7_universe_count": len(missing_v7),
            "missing_current_members_count": len(missing_current),
            "success_symbols_sha256": _hash_json(sorted(successful_symbols)),
        },
        "index_quote": {
            "path": INDEX_QUOTE.relative_to(ROOT).as_posix(),
            "requested": ["000300.SH"],
            "success": int(index_frame.height),
            "failure": len(index_failures),
            "request": index_request,
        },
        "provisional": True,
        "requires_history_crosscheck": "R618",
    }

    _atomic_write_parquet(STOCK_QUOTE, stock_frame)
    _atomic_write_parquet(INDEX_QUOTE, index_frame)
    _write_json(FAILURES, failure_payload)
    manifest["stock_quote"]["parquet_sha256"] = sha256(STOCK_QUOTE)
    manifest["stock_quote"]["sidecar_sha256"] = sha256(STOCK_QUOTE.with_name(STOCK_QUOTE.name + ".sha256"))
    manifest["stock_quote"]["failures_sha256"] = sha256(FAILURES)
    manifest["index_quote"]["parquet_sha256"] = sha256(INDEX_QUOTE)
    manifest["index_quote"]["sidecar_sha256"] = sha256(INDEX_QUOTE.with_name(INDEX_QUOTE.name + ".sha256"))
    _write_json(MANIFEST, manifest)
    return manifest


def _verify_sidecar(path: Path) -> str:
    sidecar = path.with_name(path.name + ".sha256")
    if not path.is_file() or not sidecar.is_file():
        raise FileNotFoundError(f"missing artifact or sidecar: {path.name}")
    parts = sidecar.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != path.name:
        raise ValueError(f"malformed sidecar: {sidecar.name}")
    actual = sha256(path)
    if parts[0] != actual:
        raise ValueError(f"sidecar hash mismatch: {path.name}")
    return actual


def verify() -> dict[str, Any]:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    stock_hash = _verify_sidecar(STOCK_QUOTE)
    index_hash = _verify_sidecar(INDEX_QUOTE)
    failures_hash = _verify_sidecar(FAILURES)
    expected = {
        "stock": manifest["stock_quote"]["parquet_sha256"],
        "index": manifest["index_quote"]["parquet_sha256"],
        "failures": manifest["stock_quote"]["failures_sha256"],
    }
    actual = {"stock": stock_hash, "index": index_hash, "failures": failures_hash}
    if actual != expected:
        raise RuntimeError(f"R617 quote manifest hash mismatch: {actual} != {expected}")
    stock = pl.read_parquet(STOCK_QUOTE)
    index = pl.read_parquet(INDEX_QUOTE)
    gates = {
        "stock_rows_match_manifest": stock.height == int(manifest["stock_quote"]["success"]),
        "index_rows_match_manifest": index.height == int(manifest["index_quote"]["success"]),
        "stock_dates_match": (
            stock.is_empty()
            or set(stock["date"].to_list()) == {OBSERVATION_DATE}
        ),
        "index_dates_match": (
            index.is_empty()
            or set(index["date"].to_list()) == {OBSERVATION_DATE}
        ),
        "stock_times_after_close": (
            stock.is_empty()
            or all(
                datetime.strptime(value, "%H:%M:%S").time() >= DAILY_CLOSE
                for value in stock["quote_time"].to_list()
            )
        ),
        "index_times_after_close": (
            index.is_empty()
            or all(
                datetime.strptime(value, "%H:%M:%S").time() >= DAILY_CLOSE
                for value in index["quote_time"].to_list()
            )
        ),
        "current_members_complete": int(manifest["stock_quote"].get("missing_current_members_count", -1)) == 0,
        "index_present": index.height == 1,
        "provisional_flag": manifest.get("provisional") is True,
    }
    return {
        "valid": all(gates.values()),
        "gates": gates,
        "hashes": actual,
        "manifest_sha256": sha256(MANIFEST),
        "manifest_sidecar_sha256": _verify_sidecar(MANIFEST),
        "stock_success": stock.height,
        "stock_failure": int(manifest["stock_quote"]["failure"]),
        "index_success": index.height,
        "missing_v7_universe": manifest["stock_quote"]["missing_v7_universe_count"],
        "manifest": manifest,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("fetch", "verify"))
    args = parser.parse_args(argv)
    output = fetch() if args.command == "fetch" else verify()
    if args.command == "verify":
        output = {key: value for key, value in output.items() if key != "manifest"}
    print(json.dumps(output, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
