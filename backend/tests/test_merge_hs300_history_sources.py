"""Regression tests for the isolated HS300 historical source merger."""

import csv
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/merge_hs300_history_sources.py"
SPEC = importlib.util.spec_from_file_location("merge_hs300_history_sources", SCRIPT)
assert SPEC and SPEC.loader
MERGER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MERGER)


def write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, object]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def test_baostock_null_volume_is_rejected_and_valid_halt_is_retained(tmp_path):
    path = tmp_path / "baostock.csv"
    write_csv(
        path,
        ["date", "code", "open", "high", "low", "close", "volume", "tradestatus"],
        [
            {"date": "2009-12-29", "code": "sh.600001", "volume": "", "tradestatus": 0},
            {"date": "2009-12-30", "code": "sh.600001", "volume": 0, "tradestatus": 0},
        ],
    )
    import polars as pl

    expected = pl.DataFrame(
        {"date": ["2009-12-29", "2009-12-30"], "code": ["600001", "600001"]}
    ).with_columns(pl.col("date").str.to_date())
    halts, rejected = MERGER.read_baostock_halts(path, expected)
    assert rejected == 1
    assert halts.to_dicts() == [{"date": __import__("datetime").date(2009, 12, 30), "code": "600001"}]


def test_yahoo_rows_require_positive_volume_and_valid_ohlc(tmp_path):
    path = tmp_path / "yahoo.csv"
    write_csv(
        path,
        ["date", "symbol", "open", "high", "low", "close", "volume"],
        [{"date": "2009-12-30", "symbol": "600001.SH", "open": 5, "high": 5, "low": 5, "close": 5, "volume": 0}],
    )
    with pytest.raises(ValueError, match="invalid OHLCV"):
        MERGER.read_yahoo_rows(path)
