"""Explicit research export only. Raw A-share prices and volume in shares."""

import argparse
import csv
import errno
import io
import json
import os
import re
import stat
import sys
import time
import uuid
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

SOURCE = "akshare.stock_zh_a_daily"
FALLBACK_SOURCE = "akshare.stock_zh_a_hist"
RAW_SINA_SOURCE = "sina.stock_history_klc2"
RAW_SINA_ENDPOINT = (
    "https://finance.sina.com.cn/realstock/company/{symbol}/hisdata_klc2/klc_kl.js"
)
START, END = "20050408", "20171229"
FIELDS = ["date", "code", "open", "high", "low", "close", "volume"]


def fetch_daily(**params):
    import akshare as ak

    return ak.stock_zh_a_daily(**params)


def fetch_daily_fallback(**params):
    import akshare as ak

    return ak.stock_zh_a_hist(**params)


def fetch_raw_sina(**params):
    """Fetch and decode Sina's encrypted history without the fragile share endpoint."""
    import pandas as pd
    import py_mini_racer
    import requests
    from akshare.stock.cons import hk_js_decode

    symbol = params.get("symbol")
    endpoint = params.get("endpoint")
    if (
        not isinstance(symbol, str)
        or endpoint != RAW_SINA_ENDPOINT.format(symbol=symbol)
    ):
        raise ValueError("invalid raw Sina request parameters")
    response = requests.get(endpoint, timeout=30)
    response.raise_for_status()
    match = re.search(r'=\s*[\"\']([^\"\']+)[\"\']\s*;', response.text)
    if match is None:
        raise ValueError("raw Sina response has no encrypted payload")
    runtime = py_mini_racer.MiniRacer()
    runtime.eval(hk_js_decode)
    records = runtime.call("d", match.group(1))
    if not isinstance(records, list):
        raise TypeError("raw Sina decoder returned an invalid payload")
    return pd.DataFrame(records)


def request_params(code):
    return {"code": code, "start_date": START, "end_date": END, "adjust": ""}


def source_params(code, source):
    if source == SOURCE:
        symbol = ("sh" if code.startswith("6") else "sz") + code
        return {"symbol": symbol, "start_date": START, "end_date": END, "adjust": ""}
    if source == FALLBACK_SOURCE:
        return {
            "symbol": code, "period": "daily", "start_date": START,
            "end_date": END, "adjust": "",
        }
    if source == RAW_SINA_SOURCE:
        symbol = ("sh" if code.startswith("6") else "sz") + code
        return {"symbol": symbol, "endpoint": RAW_SINA_ENDPOINT.format(symbol=symbol)}
    raise ValueError("unknown history source")


def normalize_records(code, source, records):
    if source == SOURCE:
        return records
    if source == RAW_SINA_SOURCE:
        normalized = []
        for row in records:
            raw_day = str(row.get("date", ""))[:10]
            try:
                day = date.fromisoformat(raw_day)
            except ValueError as exc:
                raise ValueError("invalid raw Sina date") from exc
            if not START <= day.strftime("%Y%m%d") <= END:
                continue
            normalized.append({
                "date": day.isoformat(),
                "code": code,
                "open": row.get("open"),
                "high": row.get("high"),
                "low": row.get("low"),
                "close": row.get("close"),
                "volume": row.get("volume"),
            })
        return normalized
    if source != FALLBACK_SOURCE:
        raise ValueError("unknown history source")
    normalized = []
    for row in records:
        volume_lots = Decimal(str(row["成交量"]))
        if not volume_lots.is_finite() or volume_lots <= 0:
            raise ValueError("invalid Eastmoney lot volume")
        normalized.append({
            "date": row["日期"],
            "code": code,
            "open": row["开盘"],
            "high": row["最高"],
            "low": row["最低"],
            "close": row["收盘"],
            "volume": volume_lots * 100,
        })
    return normalized


def _pending_path(path):
    return path.with_suffix(path.suffix + ".pending")


def _transaction_paths(path, transaction_id):
    stem = path.stem
    return (
        path.parent / f".{stem}.{transaction_id}.csv.tmp",
        path.parent / f".{stem}.{transaction_id}.json.tmp",
        path.parent / f".{stem}.{transaction_id}.pending.tmp",
    )


def _fsync_cache_directory(directory):
    if os.name != "posix":
        return
    fd = os.open(directory, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _require_regular_or_missing(path):
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError("拒绝操作非普通缓存文件")


@contextmanager
def symbol_lock(path):
    """Serialize cache recovery, fetch, and publication for one symbol."""
    lock_path = path.with_suffix(path.suffix + ".lock")
    _require_regular_or_missing(lock_path)
    flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(lock_path, flags, 0o600)
    try:
        opened = os.fstat(fd)
        try:
            current = os.lstat(lock_path)
        except FileNotFoundError as exc:
            raise ValueError("缓存锁文件在打开期间被移除") from exc
        if (
            not stat.S_ISREG(opened.st_mode)
            or not stat.S_ISREG(current.st_mode)
            or (opened.st_dev, opened.st_ino) != (current.st_dev, current.st_ino)
        ):
            raise ValueError("拒绝操作非普通缓存锁文件")

        if os.name == "nt":
            import msvcrt

            # Keep the inode stable for waiters. Windows releases the byte-range
            # lock on process exit, so a leftover lock file is reusable.
            while True:
                os.lseek(fd, 0, os.SEEK_SET)
                try:
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                    break
                except OSError as exc:
                    if exc.errno not in (errno.EACCES, errno.EDEADLK):
                        raise
                    time.sleep(0.05)
            try:
                yield
            finally:
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(fd, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


def _recover_pending(path, sidecar):
    pending = _pending_path(path)
    _require_regular_or_missing(pending)
    if not pending.exists():
        return
    try:
        record = json.loads(pending.read_bytes())
        transaction_id = record["transaction_id"]
        csv_digest = record["csv_sha256"]
        sidecar_digest = record["sidecar_sha256"]
    except (json.JSONDecodeError, KeyError, TypeError, UnicodeDecodeError) as exc:
        raise ValueError("缓存中断事务标记无效，已保留文件供检查") from exc
    if (
        not isinstance(transaction_id, str)
        or re.fullmatch(r"[0-9a-f]{32}", transaction_id) is None
        or not isinstance(csv_digest, str)
        or re.fullmatch(r"[0-9a-f]{64}", csv_digest) is None
        or not isinstance(sidecar_digest, str)
        or re.fullmatch(r"[0-9a-f]{64}", sidecar_digest) is None
        or set(record) != {"transaction_id", "csv_sha256", "sidecar_sha256"}
    ):
        raise ValueError("缓存中断事务标记无效，已保留文件供检查")

    temp_csv, temp_sidecar, temp_pending = _transaction_paths(path, transaction_id)
    for target in (path, sidecar, temp_csv, temp_sidecar, temp_pending):
        _require_regular_or_missing(target)
    expected_digests = (
        (path, csv_digest),
        (sidecar, sidecar_digest),
    )
    for target, expected in expected_digests:
        if target.exists() and sha256(target.read_bytes()).hexdigest() != expected:
            raise ValueError("缓存中断事务与现有文件不一致，已保留文件供检查")

    # The marker is written only after both final paths were confirmed absent.
    # Keep it until every owned artifact is removed so another interruption can retry.
    for target in (path, sidecar, temp_csv, temp_sidecar, temp_pending):
        target.unlink(missing_ok=True)
    _fsync_cache_directory(path.parent)
    pending.unlink()
    _fsync_cache_directory(path.parent)


def _valid_attempts(code, source, attempts):
    source_sequences = {
        SOURCE: [SOURCE],
        FALLBACK_SOURCE: [SOURCE, FALLBACK_SOURCE],
        RAW_SINA_SOURCE: [SOURCE, FALLBACK_SOURCE, RAW_SINA_SOURCE],
    }
    expected_sources = source_sequences.get(source)
    if expected_sources is None or not isinstance(attempts, list):
        return False
    if len(attempts) != len(expected_sources):
        return False
    for index, expected_source in enumerate(expected_sources):
        attempt = attempts[index]
        if not isinstance(attempt, dict):
            return False
        expected_params = source_params(code, expected_source)
        if attempt.get("source") != expected_source or attempt.get("params") != expected_params:
            return False
        is_success = index == len(expected_sources) - 1
        if is_success:
            if set(attempt) != {"source", "params", "status"} or attempt.get("status") != "success":
                return False
        elif (
            set(attempt) != {"source", "params", "status", "error_type"}
            or attempt.get("status") != "failed"
            or not isinstance(attempt.get("error_type"), str)
            or not attempt["error_type"]
        ):
            return False
    return True


def encode(code, records):
    rows = {}
    for row in records:
        day = row["date"]
        if isinstance(day, datetime):
            day = day.date()
        day = date.fromisoformat(str(day)).isoformat()
        if not START <= day.replace("-", "") <= END or day in rows:
            raise ValueError(f"日期越界或重复 {day}")
        if row.get("code", code) != code:
            raise ValueError("代码不一致")
        values = [str(row[key]) for key in FIELDS[2:]]
        if not all(re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", v) for v in values):
            raise ValueError(f"无效价格或股数 {day}")
        opening, high, low, close, volume = map(Decimal, values)
        if not (0 < low <= opening <= high and low <= close <= high):
            raise ValueError(f"无效 OHLC {day}")
        if volume <= 0 or volume != int(volume):
            raise ValueError(f"股数须为正整数 {day}")
        rows[day] = [day, code, *values[:4], int(volume)]
    if not rows:
        raise ValueError("无数据")
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(FIELDS)
    writer.writerows(rows[d] for d in sorted(rows))
    return buf.getvalue().encode()


def cached(path, sidecar, request):
    _recover_pending(path, sidecar)
    if path.is_symlink() or sidecar.is_symlink():
        raise ValueError("拒绝缓存符号链接")
    if not path.exists() and not sidecar.exists():
        return False
    data = path.read_bytes()
    meta = json.loads(sidecar.read_bytes())
    if not isinstance(meta, dict):
        raise ValueError("缓存不一致")
    stamp = datetime.fromisoformat(meta["fetched_at_utc"])
    source = meta.get("source")
    expected_params = (
        source_params(path.stem, source)
        if source in (SOURCE, FALLBACK_SOURCE, RAW_SINA_SOURCE)
        else None
    )
    legacy_sina = source == SOURCE and "request_params" not in meta
    valid_provenance = (
        meta.get("params") == expected_params
        and (
            (legacy_sina and request == request_params(path.stem))
            or (
                not legacy_sina
                and meta.get("request_params") == request
                and _valid_attempts(path.stem, source, meta.get("attempts"))
            )
        )
    )
    if (
        stamp.utcoffset() != timedelta()
        or not valid_provenance
        or meta["sha256"] != sha256(data).hexdigest()
        or encode(path.stem, csv.DictReader(io.StringIO(data.decode()))) != data
    ):
        raise ValueError("缓存不一致")
    return True


def save(path, sidecar, data, source, params, request, attempts):
    pending = _pending_path(path)
    for target in (path, sidecar, pending):
        _require_regular_or_missing(target)
        if target.exists():
            raise FileExistsError(target)
    transaction_id = uuid.uuid4().hex
    temp_csv, temp_sidecar, temp_pending = _transaction_paths(path, transaction_id)
    meta = {
        "source": source,
        "params": params,
        "request_params": request,
        "attempts": attempts,
        "sha256": sha256(data).hexdigest(),
        "fetched_at_utc": datetime.now(UTC).isoformat(),
    }
    sidecar_data = json.dumps(meta).encode()
    pending_data = json.dumps({
        "transaction_id": transaction_id,
        "csv_sha256": sha256(data).hexdigest(),
        "sidecar_sha256": sha256(sidecar_data).hexdigest(),
    }).encode()
    created = []
    owned_digests = {
        path: sha256(data).hexdigest(),
        sidecar: sha256(sidecar_data).hexdigest(),
        pending: sha256(pending_data).hexdigest(),
    }

    def write_new(target, content):
        with target.open("xb") as out:
            created.append(target)
            out.write(content)
            out.flush()
            os.fsync(out.fileno())

    try:
        write_new(temp_pending, pending_data)
        pending.hardlink_to(temp_pending)
        created.append(pending)
        temp_pending.unlink()
        created.remove(temp_pending)
        _fsync_cache_directory(path.parent)

        write_new(temp_csv, data)
        write_new(temp_sidecar, sidecar_data)
        path.hardlink_to(temp_csv)
        created.append(path)
        temp_csv.unlink()
        created.remove(temp_csv)
        sidecar.hardlink_to(temp_sidecar)
        created.append(sidecar)
        temp_sidecar.unlink()
        created.remove(temp_sidecar)
        _fsync_cache_directory(path.parent)
        pending.unlink()
        created.remove(pending)
        _fsync_cache_directory(path.parent)
    except BaseException:
        cleanup_failed = False
        for target in reversed(created):
            if target == pending:
                continue
            try:
                _require_regular_or_missing(target)
                if (
                    target in owned_digests
                    and target.exists()
                    and sha256(target.read_bytes()).hexdigest() != owned_digests[target]
                ):
                    cleanup_failed = True
                    continue
                target.unlink(missing_ok=True)
            except (OSError, ValueError):
                cleanup_failed = True
        if not cleanup_failed and pending in created:
            try:
                _require_regular_or_missing(pending)
                if (
                    pending.exists()
                    and sha256(pending.read_bytes()).hexdigest() == owned_digests[pending]
                ):
                    _fsync_cache_directory(path.parent)
                    pending.unlink()
                    _fsync_cache_directory(path.parent)
            except (OSError, ValueError):
                pass
        raise


def main(argv=None, fetch=None, fallback_fetch=None, raw_sina_fetch=None):
    allow_default_fallback = fetch is None
    if fetch is None:
        fetch = fetch_daily
    if fallback_fetch is None and allow_default_fallback:
        fallback_fetch = fetch_daily_fallback
    if raw_sina_fetch is None and allow_default_fallback:
        raw_sina_fetch = fetch_raw_sina
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbols", required=True, type=Path)
    parser.add_argument("--cache", required=True, type=Path)
    parser.add_argument(
        "--export", type=Path, help="validate existing CSVs and export bars.parquet offline"
    )
    args = parser.parse_args(argv)
    try:
        codes = args.symbols.read_text(encoding="utf-8-sig").splitlines()
        pattern = re.compile(r"(?:60[0135]|68[89]|00[0-3]|30[01])[0-9]{3}")
        if not codes or any(c == "000000" or not pattern.fullmatch(c) for c in codes):
            parser.error("每行须为一个六位沪深 A 股代码")
        if args.export is None:
            args.cache.mkdir(parents=True, exist_ok=True)
        elif args.export.exists() or args.export.is_symlink():
            parser.error("输出文件已存在")
    except (OSError, UnicodeError) as exc:
        parser.error(str(exc))

    failed = requested = False
    for code in dict.fromkeys(codes):
        path = args.cache / f"{code}.csv"
        sidecar = path.with_suffix(".csv.json")
        request = request_params(code)
        try:
            with symbol_lock(path):
                if cached(path, sidecar, request):
                    continue
                if args.export is not None:
                    raise ValueError("缓存缺失")
                source = params = None
                attempts = []
                source_plan = [(SOURCE, fetch)]
                if fallback_fetch is not None:
                    source_plan.append((FALLBACK_SOURCE, fallback_fetch))
                if raw_sina_fetch is not None:
                    source_plan.append((RAW_SINA_SOURCE, raw_sina_fetch))
                for source_name, source_fetch in source_plan:
                    params = source_params(code, source_name)
                    if requested:
                        time.sleep(1)
                    requested = True
                    try:
                        frame = source_fetch(**params)
                        records = normalize_records(code, source_name, frame.to_dict("records"))
                        data = encode(code, records)
                    except Exception as error:  # noqa: BLE001 - provider errors may include private request URLs
                        # Persist only the exception class, never provider text or request URLs.
                        attempts.append({
                            "source": source_name,
                            "params": params,
                            "status": "failed",
                            "error_type": type(error).__name__,
                        })
                        continue
                    attempts.append({"source": source_name, "params": params, "status": "success"})
                    source = source_name
                    break
                if source is None:
                    reasons = ", ".join(
                        f"{attempt['source']}:{attempt['error_type']}" for attempt in attempts
                    )
                    raise ValueError(reasons or "所有数据源均失败")
                save(path, sidecar, data, source, params, request, attempts)
        except (ValueError, KeyError, OSError, TypeError, csv.Error, ArithmeticError) as exc:
            failed = True
            reason = str(exc) if isinstance(exc, (ValueError, KeyError)) else type(exc).__name__
            print(
                f"{code} 失败 ({reason})，请检查数据源和缓存后重试，已有文件不会覆盖",
                file=sys.stderr,
            )
    if args.export is not None and not failed:
        from tempfile import NamedTemporaryFile

        import polars as pl

        paths = [args.cache / f"{code}.csv" for code in dict.fromkeys(codes)]
        # Resolve CSV types explicitly to retain leading zeroes and unadjusted prices.
        schema = {"date": pl.Date, "code": pl.String, **dict.fromkeys(FIELDS[2:], pl.Float64)}
        with NamedTemporaryFile(dir=args.export.parent, delete=False) as tmp:
            temp = Path(tmp.name)
        try:
            pl.scan_csv(paths, schema=schema, glob=False).sink_parquet(temp)
            args.export.hardlink_to(temp)
        finally:
            temp.unlink(missing_ok=True)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
