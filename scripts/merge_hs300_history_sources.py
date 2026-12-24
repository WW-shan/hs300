"""Merge independently validated historical HS300 bars and halt evidence.

This research-only helper works on directories outside the repository. It never
writes the online data store or commits parquet output. Supplemental Yahoo rows
must already have passed split-factor overlap validation. BaoStock rows are used
only as explicit zero-volume tradestatus=0 halt evidence.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from datetime import UTC, datetime
from pathlib import Path

import polars as pl

FIELDS = ["date", "code", "open", "high", "low", "close", "volume"]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def copy_inputs(base: Path, output: Path) -> None:
    output.mkdir(parents=False, exist_ok=False)
    for name in ("initial.csv", "events.csv", "calendar.csv"):
        shutil.copy2(base / name, output / name)


def read_baostock_halts(
    path: Path, expected: pl.DataFrame | None = None
) -> tuple[pl.DataFrame, int]:
    frame = pl.read_csv(path, schema_overrides={"date": pl.Date, "code": pl.String})
    required = {"date", "code", "volume", "tradestatus"}
    if not required <= set(frame.columns):
        raise ValueError("BaoStock input must contain date, code, volume and tradestatus")
    frame = frame.with_columns(
        pl.col("code").str.extract(r"(\d{6})", 1).alias("code"),
        pl.col("volume").cast(pl.Float64),
        pl.col("tradestatus").cast(pl.Int8),
    )
    if expected is not None:
        frame = frame.join(expected, on=["date", "code"], how="inner")
    invalid = frame.filter(
        pl.col("tradestatus").is_null()
        | pl.col("volume").is_null()
        | (pl.col("tradestatus") != 0)
        | (pl.col("volume") != 0)
    )
    valid = frame.filter(
        (pl.col("tradestatus") == 0) & (pl.col("volume") == 0)
    )
    return valid.select("date", "code").unique().sort(["date", "code"]), invalid.height


def read_yahoo_rows(path: Path) -> pl.DataFrame:
    frame = pl.read_csv(path, schema_overrides={"date": pl.String, "code": pl.String})
    if "code" not in frame.columns and "symbol" in frame.columns:
        frame = frame.with_columns(pl.col("symbol").str.slice(0, 6).alias("code"))
    if not set(FIELDS) <= set(frame.columns):
        raise ValueError("Yahoo supplement must contain date, code and OHLCV fields")
    frame = frame.select(FIELDS).with_columns(
        pl.col("date").str.to_date(),
        pl.col("open", "high", "low", "close", "volume").cast(pl.Float64)
    )
    bad = frame.filter(
        (pl.col("volume") <= 0)
        | (pl.col("low") <= 0)
        | (pl.col("low") > pl.col("open"))
        | (pl.col("low") > pl.col("close"))
        | (pl.col("high") < pl.col("open"))
        | (pl.col("high") < pl.col("close"))
    )
    if bad.height:
        raise ValueError("Yahoo supplement contains invalid OHLCV rows")
    return frame.unique(["date", "code"]).sort(["date", "code"])


def merge(args: argparse.Namespace) -> dict[str, int | str]:
    base = args.base.resolve()
    output = args.output.resolve()
    copy_inputs(base, output)
    bars = pl.read_parquet(base / "bars.parquet").select(FIELDS)
    if bars.select("date", "code").is_duplicated().any():
        raise ValueError("base bars contain duplicate date/code keys")
    gaps = pl.read_csv(args.gaps, schema_overrides={"date": pl.Date, "symbol": pl.String})
    expected = gaps.select("date", pl.col("symbol").str.slice(0, 6).alias("code")).unique()
    halts, rejected_halts = read_baostock_halts(args.baostock, expected)
    yahoo = read_yahoo_rows(args.yahoo)
    yahoo = yahoo.join(expected, on=["date", "code"], how="inner")
    yahoo = yahoo.join(halts.select("date", "code"), on=["date", "code"], how="anti")
    base_keys = set(map(tuple, bars.select("date", "code").iter_rows()))
    halt_keys = set(map(tuple, halts.iter_rows()))
    yahoo_keys = set(map(tuple, yahoo.select("date", "code").iter_rows()))
    if base_keys & halt_keys or base_keys & yahoo_keys or halt_keys & yahoo_keys:
        raise ValueError("supplement overlaps an existing or another supplement key")
    all_bars = pl.concat([bars, yahoo], how="vertical_relaxed").sort(["date", "code"])
    all_bars.write_parquet(output / "bars.parquet")
    halts.write_csv(output / "halts.csv")
    sources = json.loads((base / "sources.json").read_text(encoding="utf-8"))
    now = datetime.now(UTC).isoformat()
    sources["sources"]["bars"].update(
        {
            "origin": "Sina/AkShare bars plus prevalidated Yahoo split reconstruction",
            "retrieved_at_utc": now,
            "request_params": {
                **sources["sources"]["bars"].get("request_params", {}),
                "supplement": {"source": "Yahoo Finance chart API", "validation": "raw Sina overlap"},
            },
            "input_sha256": {"bars.parquet": sha256(output / "bars.parquet")},
        }
    )
    sources["sources"]["halts"].update(
        {
            "origin": "BaoStock query_history_k_data_plus tradestatus=0 and zero volume",
            "retrieved_at_utc": now,
            "request_params": {"frequency": "d", "adjustflag": "3", "field": "tradestatus"},
            "rejected_rows": rejected_halts,
            "input_sha256": {"halts.csv": sha256(output / "halts.csv")},
        }
    )
    (output / "sources.json").write_text(json.dumps(sources, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "base_bars": bars.height,
        "supplement_bars": yahoo.height,
        "halts": halts.height,
        "bars_sha256": sha256(output / "bars.parquet"),
        "halts_sha256": sha256(output / "halts.csv"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--baostock", type=Path, required=True)
    parser.add_argument("--yahoo", type=Path, required=True)
    parser.add_argument("--gaps", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(merge(args), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
