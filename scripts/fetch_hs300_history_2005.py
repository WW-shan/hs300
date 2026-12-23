"""Explicit research export only. Raw A-share prices and volume in shares."""

import argparse
import csv
import io
import json
import re
import sys
import time
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

SOURCE = "akshare.stock_zh_a_daily"
START, END = "20050408", "20171229"
FIELDS = ["date", "code", "open", "high", "low", "close", "volume"]


def fetch_daily(**params):
    import akshare as ak

    return ak.stock_zh_a_daily(**params)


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


def cached(path, sidecar, params):
    if path.is_symlink() or sidecar.is_symlink():
        raise ValueError("拒绝缓存符号链接")
    if not path.exists() and not sidecar.exists():
        return False
    data = path.read_bytes()
    meta = json.loads(sidecar.read_bytes())
    stamp = datetime.fromisoformat(meta["fetched_at_utc"])
    if (
        stamp.utcoffset() != timedelta()
        or meta["source"] != SOURCE
        or meta["params"] != params
        or meta["sha256"] != sha256(data).hexdigest()
        or encode(path.stem, csv.DictReader(io.StringIO(data.decode()))) != data
    ):
        raise ValueError("缓存不一致")
    return True


def save(path, sidecar, data, params):
    meta = dict(
        source=SOURCE,
        params=params,
        sha256=sha256(data).hexdigest(),
        fetched_at_utc=datetime.now(UTC).isoformat(),
    )
    created = []
    try:
        for target, content in ((path, data), (sidecar, json.dumps(meta).encode())):
            with target.open("xb") as out:
                created.append(target)
                out.write(content)
    except BaseException:
        for target in created:
            target.unlink(missing_ok=True)
        raise


def main(argv=None, fetch=fetch_daily):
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
        symbol = ("sh" if code.startswith("6") else "sz") + code
        params = dict(symbol=symbol, start_date=START, end_date=END, adjust="")
        try:
            if cached(path, sidecar, params):
                continue
            if args.export is not None:
                raise ValueError("缓存缺失")
            if requested:
                time.sleep(1)
            requested = True
            try:
                records = fetch(**params).to_dict("records")
            except Exception as error:  # noqa: BLE001 - provider errors may include private request URLs
                # Provider exception messages can contain request URLs.
                raise ValueError(f"{SOURCE} {type(error).__name__}") from None
            save(path, sidecar, encode(code, records), params)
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
