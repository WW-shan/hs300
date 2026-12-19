from __future__ import annotations

import importlib.util
import math
from datetime import date
from pathlib import Path

import polars as pl

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "build_alt_factor_data.py"
SPEC = importlib.util.spec_from_file_location("build_alt_factor_data_pit_test", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
build_alt_factor_data = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(build_alt_factor_data)


def _write_market_inputs(data_dir: Path) -> None:
    history_dir = data_dir / "financials" / "shares"
    history_dir.mkdir(parents=True)
    pl.DataFrame(
        {
            "symbol": ["HIST.SZ"],
            "announce_date": ["2024-01-10"],
            "period_end": ["2024-01-15"],
            "float_shares": [20_000_000.0],
        }
    ).write_parquet(history_dir / "part.parquet")

    market_dir = data_dir / "kline_daily_enriched" / "date=2024-01-02"
    market_dir.mkdir(parents=True)
    pl.DataFrame(
        {
            "symbol": ["600000.SH", "000001.SZ", "HIST.SZ"],
            "date": [date(2024, 1, 2)] * 3,
            "volume": [10_000.0, 1_000.0, 2_000.0],
            "turnover_rate": [2.0, 1.0, 4.0],
        }
    ).write_parquet(market_dir / "part.parquet")


def test_pit_float_shares_prefer_history_then_implied_then_static(
    tmp_path: Path, monkeypatch,
) -> None:
    data_dir = tmp_path / "data"
    _write_market_inputs(data_dir)
    monkeypatch.setattr(build_alt_factor_data, "DATA", data_dir)
    rows = pl.DataFrame(
        {
            "symbol": [
                "600000.SH",
                "000001.SZ",
                "HIST.SZ",
                "HIST.SZ",
                "STATIC.SZ",
            ],
            "query_date": [
                date(2024, 1, 3),
                date(2024, 1, 3),
                date(2024, 1, 12),
                date(2024, 1, 16),
                date(2024, 1, 3),
            ],
        }
    )
    instruments = pl.DataFrame(
        {
            "symbol": ["600000.SH", "000001.SZ", "HIST.SZ", "STATIC.SZ"],
            "float_shares": [0.0, 900_000_000.0, 500_000_000.0, 30_000_000.0],
        }
    )

    result = build_alt_factor_data._resolve_pit_float_shares(
        rows, instruments, date_column="query_date"
    )

    assert result["_pit_float_shares"].to_list() == [
        50_000_000.0,
        10_000_000.0,
        5_000_000.0,
        20_000_000.0,
        30_000_000.0,
    ]
    assert all(value > 0 and math.isfinite(value) for value in result["_pit_float_shares"])


def test_fund_holding_and_short_factors_consume_pit_float_shares(
    tmp_path: Path, monkeypatch,
) -> None:
    data_dir = tmp_path / "data"
    _write_market_inputs(data_dir)
    monkeypatch.setattr(build_alt_factor_data, "DATA", data_dir)
    symbols = ["600000.SH", "000001.SZ"]
    instruments = pl.DataFrame(
        {
            "symbol": symbols,
            "float_shares": [0.0, 900_000_000.0],
        }
    )
    available_date = date(2024, 2, 17)
    holdings = pl.DataFrame(
        {
            "symbol": symbols,
            "quarter_date": [date(2024, 1, 3)] * 2,
            "fund_count": [10.0, 10.0],
            "holding_shares": [500_000.0, 500_000.0],
            "holding_value": [1_000_000.0, 1_000_000.0],
        }
    )

    fund_frame = build_alt_factor_data._fund_holding_frame(
        holdings, [available_date], symbols, instruments
    )

    assert fund_frame.sort("symbol")["fund_holding_ratio_low"].to_list() == [
        -0.05,
        -0.01,
    ]

    margin_dir = data_dir / "research" / "r50_margin"
    margin_dir.mkdir(parents=True)
    pl.DataFrame(
        {
            "symbol": symbols,
            "snapshot_date": [date(2024, 1, 2)] * 2,
            "short_qty": [10_000.0, 10_000.0],
        }
    ).write_parquet(margin_dir / "part.parquet")
    instruments_dir = data_dir / "instruments"
    instruments_dir.mkdir()
    instruments.write_parquet(instruments_dir / "instruments.parquet")

    short_frame = build_alt_factor_data._short_ratio_daily(
        [date(2024, 1, 3)], symbols
    )

    assert short_frame.sort("symbol")["short_ratio_low"].to_list() == [
        -0.001,
        -0.0002,
    ]


def test_lhb_nulls_are_zero_only_for_rows_with_active_market_bars() -> None:
    frame = pl.DataFrame(
        {
            "symbol": ["ACTIVE.SH", "NO_BAR.SH", "INVALID_BAR.SH"],
            "close": [10.0, None, float("nan")],
            "lhb_event_count_20d_low": [None, None, None],
            "lhb_inst_net_buy_ratio_20d": [None, 0.25, None],
            "lhb_net_buy_ratio_20d": [None, None, None],
        }
    )

    result = build_alt_factor_data._fill_lhb_nulls_on_active_bars(frame)

    assert result["lhb_event_count_20d_low"].to_list() == [0.0, None, None]
    assert result["lhb_inst_net_buy_ratio_20d"].to_list() == [0.0, 0.25, None]
    assert result["lhb_net_buy_ratio_20d"].to_list() == [0.0, None, None]
