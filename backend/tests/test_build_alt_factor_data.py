from __future__ import annotations

import importlib.util
import math
from datetime import date, timedelta
from pathlib import Path

import polars as pl
import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "build_alt_factor_data.py"
SPEC = importlib.util.spec_from_file_location("build_alt_factor_data", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
build_alt_factor_data = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(build_alt_factor_data)


def test_stock_code_map_supplements_sparse_instrument_exchange_rows() -> None:
    instruments = pl.DataFrame(
        {"symbol": ["000001.SZ"], "code": ["000001"]}
    )

    code_map = build_alt_factor_data._stock_code_map(
        instruments, ["000001.SZ", "600000.SH"]
    )

    assert set(code_map["symbol"].to_list()) == {"000001.SZ", "600000.SH"}
    assert dict(
        zip(code_map["_code6"].to_list(), code_map["symbol"].to_list(), strict=True)
    )["600000"] == "600000.SH"


def test_fund_holding_frame_respects_lag_and_computes_changes(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setattr(build_alt_factor_data, "DATA", tmp_path)
    raw = pl.DataFrame(
        {
            "symbol": ["000001.SZ", "000001.SZ"],
            "quarter_date": [date(2023, 3, 31), date(2023, 6, 30)],
            "fund_count": [10, 8],
            "holding_shares": [20.0, 10.0],
            "holding_value": [200.0, 120.0],
        }
    )
    instruments = pl.DataFrame(
        {"symbol": ["000001.SZ"], "float_shares": [100.0]}
    )
    dates = [
        date(2023, 5, 14),
        date(2023, 5, 15),
        date(2023, 8, 14),
        date(2023, 8, 15),
    ]

    out = build_alt_factor_data._fund_holding_frame(
        raw, dates, ["000001.SZ"], instruments
    ).sort("date")

    before = out.filter(pl.col("date") == date(2023, 5, 14)).row(0, named=True)
    q1 = out.filter(pl.col("date") == date(2023, 5, 15)).row(0, named=True)
    q2 = out.filter(pl.col("date") == date(2023, 8, 14)).row(0, named=True)

    assert before["fund_count_low"] is None
    assert q1["fund_count_low"] == -math.log1p(10)
    assert q1["fund_holding_ratio_low"] == -0.2
    assert q1["fund_count_chg_qoq_low"] is None
    assert q2["fund_count_low"] == -math.log1p(8)
    assert q2["fund_holding_ratio_low"] == -0.1
    assert q2["fund_count_chg_qoq_low"] == pytest.approx(0.2)
    assert q2["fund_holding_ratio_chg_qoq_low"] == pytest.approx(0.5)
    assert q2["fund_holding_value_chg_qoq_low"] == pytest.approx(0.4)


def test_decayed_event_score_starts_next_trading_day() -> None:
    dates = [date(2024, 1, 2), date(2024, 1, 3), date(2024, 1, 4)]
    scores = build_alt_factor_data._decayed_event_score(
        [date(2024, 1, 2)],
        [2.0],
        [day.toordinal() for day in dates],
        window=2,
    )

    assert scores == [0.0, 2.0, 1.0]


def test_analyst_daily_applies_rating_change_on_next_trading_day(
    tmp_path, monkeypatch
) -> None:
    dates = [date(2024, 1, 2), date(2024, 1, 3), date(2024, 1, 4)]
    analyst_root = tmp_path / "research" / "r47_analyst"
    analyst_root.mkdir(parents=True)
    pl.DataFrame(
        {
            "symbol": ["A"],
            "report_date": [dates[0]],
            "rating_score": [4.0],
            "rating_change_score": [1.5],
        }
    ).write_parquet(analyst_root / "2024.parquet")
    monkeypatch.setattr(build_alt_factor_data, "DATA", tmp_path)

    out = build_alt_factor_data._analyst_daily(dates, ["A"]).sort("date")

    assert out["analyst_rating_change_20d"].to_list()[1] == pytest.approx(1.5)
    assert out["analyst_rating_change_20d"].to_list()[0] is None


def test_price_parameter_variants_are_declared_as_extension_fields() -> None:
    fields = {field.name for field in build_alt_factor_data.FIELDS}

    assert {"idio_vol_20d_low", "idio_vol_40d_low", "vol_of_vol_20d_low"} <= fields


def test_financial_turnover_fields_are_declared_as_extension_fields() -> None:
    fields = {field.name for field in build_alt_factor_data.FIELDS}

    assert {"inventory_turnover_ttm", "receivable_turnover_ttm"} <= fields


def test_financial_turnover_daily_uses_complete_ttm_and_year_ago_average(
    tmp_path, monkeypatch
) -> None:
    balance = pl.DataFrame(
        {
            "symbol": ["A"] * 5,
            "period_end": [
                date(2023, 12, 31),
                date(2024, 3, 31),
                date(2024, 6, 30),
                date(2024, 9, 30),
                date(2024, 12, 31),
            ],
            "announce_date": [
                date(2024, 3, 20),
                date(2024, 4, 20),
                date(2024, 8, 20),
                date(2024, 10, 20),
                date(2025, 4, 29),
            ],
            "inventory": [100.0, 105.0, 110.0, 120.0, 130.0],
            "accounts_receivable": [160.0, 165.0, 180.0, 200.0, 220.0],
        }
    )
    income = pl.DataFrame(
        {
            "symbol": ["A"] * 5,
            "period_end": [
                date(2023, 12, 31),
                date(2024, 3, 31),
                date(2024, 6, 30),
                date(2024, 9, 30),
                date(2024, 12, 31),
            ],
            "announce_date": [
                date(2024, 3, 20),
                date(2024, 4, 20),
                date(2024, 8, 20),
                date(2024, 10, 20),
                date(2025, 4, 28),
            ],
            "revenue": [70.0, 100.0, 220.0, 360.0, 520.0],
            "operating_costs": [45.0, 60.0, 140.0, 220.0, 300.0],
        }
    )
    financial_root = tmp_path / "financials"
    balance_dir = financial_root / "balance_sheet"
    income_dir = financial_root / "income"
    balance_dir.mkdir(parents=True)
    income_dir.mkdir(parents=True)
    balance.write_parquet(balance_dir / "part.parquet")
    income.write_parquet(income_dir / "part.parquet")
    monkeypatch.setattr(build_alt_factor_data, "DATA", tmp_path)

    out = build_alt_factor_data._financial_turnover_daily(
        [date(2025, 4, 29), date(2025, 4, 30), date(2025, 5, 1)],
        ["A"],
    ).sort("date")

    assert out.columns == [
        "symbol",
        "date",
        "inventory_turnover_ttm",
        "receivable_turnover_ttm",
    ]
    before = out.filter(pl.col("date") == date(2025, 4, 29)).row(0, named=True)
    available = out.filter(pl.col("date") == date(2025, 4, 30)).row(0, named=True)
    next_day = out.filter(pl.col("date") == date(2025, 5, 1)).row(0, named=True)

    assert before["inventory_turnover_ttm"] is None
    assert before["receivable_turnover_ttm"] is None
    assert available["inventory_turnover_ttm"] == pytest.approx(300.0 / 115.0)
    assert available["receivable_turnover_ttm"] == pytest.approx(520.0 / 190.0)
    assert next_day["inventory_turnover_ttm"] == pytest.approx(300.0 / 115.0)
    assert next_day["receivable_turnover_ttm"] == pytest.approx(520.0 / 190.0)


def test_financial_turnover_daily_normalizes_stale_announce_dates(
    tmp_path, monkeypatch
) -> None:
    periods = [
        date(2023, 12, 31),
        date(2024, 3, 31),
        date(2024, 6, 30),
        date(2024, 9, 30),
        date(2024, 12, 31),
    ]
    balance = pl.DataFrame(
        {
            "symbol": ["A"] * 5,
            "period_end": periods,
            "announce_date": [
                date(2024, 3, 20),
                date(2024, 4, 20),
                date(2024, 8, 20),
                date(2024, 10, 20),
                date(2026, 4, 29),
            ],
            "inventory": [100.0, 105.0, 110.0, 120.0, 130.0],
            "accounts_receivable": [160.0, 165.0, 180.0, 200.0, 220.0],
        }
    )
    income = pl.DataFrame(
        {
            "symbol": ["A"] * 5,
            "period_end": periods,
            "announce_date": [
                date(2024, 3, 20),
                date(2024, 4, 20),
                date(2024, 8, 20),
                date(2024, 10, 20),
                date(2026, 4, 28),
            ],
            "revenue": [70.0, 100.0, 220.0, 360.0, 520.0],
            "operating_costs": [45.0, 60.0, 140.0, 220.0, 300.0],
        }
    )
    financial_root = tmp_path / "financials"
    balance_dir = financial_root / "balance_sheet"
    income_dir = financial_root / "income"
    balance_dir.mkdir(parents=True)
    income_dir.mkdir(parents=True)
    balance.write_parquet(balance_dir / "part.parquet")
    income.write_parquet(income_dir / "part.parquet")
    monkeypatch.setattr(build_alt_factor_data, "DATA", tmp_path)

    out = build_alt_factor_data._financial_turnover_daily(
        [date(2025, 4, 30), date(2025, 5, 3), date(2025, 5, 4)],
        ["A"],
    ).sort("date")

    before_fallback = out.filter(pl.col("date") == date(2025, 5, 3)).row(0, named=True)
    after_fallback = out.filter(pl.col("date") == date(2025, 5, 4)).row(0, named=True)

    assert before_fallback["inventory_turnover_ttm"] is None
    assert after_fallback["inventory_turnover_ttm"] == pytest.approx(300.0 / 115.0)
    assert after_fallback["receivable_turnover_ttm"] == pytest.approx(520.0 / 190.0)


def test_financial_turnover_daily_prefers_latest_period_on_same_effective_date(
    tmp_path, monkeypatch
) -> None:
    periods = [
        date(2023, 3, 31),
        date(2023, 6, 30),
        date(2023, 9, 30),
        date(2023, 12, 31),
        date(2024, 3, 31),
        date(2024, 6, 30),
        date(2024, 9, 30),
        date(2024, 12, 31),
        date(2025, 3, 31),
    ]
    announce_dates = [
        date(2023, 4, 20),
        date(2023, 8, 20),
        date(2023, 10, 20),
        date(2024, 4, 20),
        date(2024, 4, 20),
        date(2024, 8, 20),
        date(2024, 10, 20),
        date(2026, 4, 29),
        date(2026, 4, 29),
    ]
    balance = pl.DataFrame(
        {
            "symbol": ["A"] * len(periods),
            "period_end": periods,
            "announce_date": announce_dates,
            "inventory": [100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 200.0, 400.0],
            "accounts_receivable": [100.0] * len(periods),
        }
    )
    income = pl.DataFrame(
        {
            "symbol": ["A"] * len(periods),
            "period_end": periods,
            "announce_date": announce_dates,
            "revenue": [10.0, 20.0, 30.0, 40.0, 50.0, 60.0, 70.0, 80.0, 90.0],
            "operating_costs": [5.0, 10.0, 15.0, 20.0, 25.0, 30.0, 35.0, 40.0, 45.0],
        }
    )
    financial_root = tmp_path / "financials"
    balance_dir = financial_root / "balance_sheet"
    income_dir = financial_root / "income"
    balance_dir.mkdir(parents=True)
    income_dir.mkdir(parents=True)
    balance.write_parquet(balance_dir / "part.parquet")
    income.write_parquet(income_dir / "part.parquet")
    monkeypatch.setattr(build_alt_factor_data, "DATA", tmp_path)

    values = [
        build_alt_factor_data._financial_turnover_daily(
            [date(2025, 5, 4)],
            ["A"],
        )["inventory_turnover_ttm"][0]
        for _ in range(20)
    ]

    assert values == pytest.approx([0.24] * len(values))


def test_residual_volatility_frame_supports_parameterized_output_name() -> None:
    dates = [date(2024, 1, 1) + timedelta(days=index) for index in range(30)]
    market = pl.DataFrame({
        "date": dates,
        "close": [100.0 * (1.001 ** index) for index in range(len(dates))],
    })
    stocks = pl.DataFrame({
        "symbol": ["A"] * len(dates),
        "date": dates,
        "close": [50.0 * (1.0008 ** index) for index in range(len(dates))],
    })

    out = build_alt_factor_data._residual_volatility_frame(
        stocks, market, window_size=10, output_column="idio_vol_10d_low"
    )

    assert "idio_vol_10d_low" in out.columns
    assert "idio_vol_60d_low" not in out.columns


def test_hk_risk_daily_ignores_extra_index_columns(tmp_path, monkeypatch) -> None:
    dates = [date(2024, 1, 1) + timedelta(days=index) for index in range(25)]
    hk_root = tmp_path / "research" / "r195_hk"
    hk_root.mkdir(parents=True)
    for symbol in ("HSI", "HSCEI"):
        pl.DataFrame(
            {"date": dates, "close": [100.0 + index for index in range(len(dates))]}
        ).write_parquet(hk_root / f"{symbol}.parquet")
    index_root = tmp_path / "kline_index_daily"
    for index, day in enumerate(dates):
        partition = index_root / f"date={day.isoformat()}"
        partition.mkdir(parents=True)
        frame = pl.DataFrame(
            {
                "symbol": ["000300.SH"],
                "date": [day],
                "close": [1000.0 + index],
            }
        )
        if index % 2 == 0:
            frame = frame.with_columns(pl.lit(1_700_000_000_000).alias("quote_ts"))
        frame.write_parquet(partition / "part.parquet")

    monkeypatch.setattr(build_alt_factor_data, "DATA", tmp_path)
    out = build_alt_factor_data._hk_risk_daily(dates)

    assert out.height == len(dates)
    assert out["hsi_mom_20d"].null_count() == 20
    assert out["hsciei_mom_20d"].null_count() == 20
    assert out["hsi_rel_hs300_20d"].null_count() == 20


def test_scan_path_uses_legacy_path_by_default(monkeypatch) -> None:
    monkeypatch.delenv("ALT_SCAN_OVERRIDES", raising=False)
    expected = (
        build_alt_factor_data.DATA
        / "strategies"
        / "ai"
        / ".iterations"
        / "ai_hs300_multi_factor_rank"
        / "evidence"
        / "r201_turnover_scan.json"
    )
    assert build_alt_factor_data._scan_path("r201_turnover_scan.json") == expected


def test_scan_path_honors_override_file(tmp_path, monkeypatch) -> None:
    override = tmp_path / "r201_turnover_scan.json"
    override.write_text("{}", encoding="utf-8")
    mapping = tmp_path / "scan_overrides.json"
    mapping.write_text(
        '{"r201_turnover_scan.json": "' + str(override) + '"}',
        encoding="utf-8",
    )
    monkeypatch.setenv("ALT_SCAN_OVERRIDES", str(mapping))

    assert build_alt_factor_data._scan_path("r201_turnover_scan.json") == override


def test_hk_cache_override_enables_strict_freshness(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("ALT_HK_CACHE_DIR", str(tmp_path))
    assert build_alt_factor_data._hk_cache_dir() == tmp_path
    assert build_alt_factor_data._strict_hk_freshness() is True
