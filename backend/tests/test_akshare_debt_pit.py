"""Follow debt ratios from AkShare through parquet to the actual factor readers."""

from datetime import date
from types import SimpleNamespace

import numpy as np
import polars as pl
import pytest

from app.backtest.fundamentals import (
    attach_fundamental_factors,
    build_fundamental_matrices,
    load_fundamental_snapshot,
)
from app.backtest.matrix import build_market_data_matrix
from app.plugins.akshare import provider
from tests.test_akshare_provider import _load_backfill_module
from tests.test_fundamental_factors import _daily_panel

SYMBOL = "600000.SH"


def _metrics(day):
    return pl.DataFrame(
        [
            {
                "股票代码": "600000",
                "每股净资产": 10.0,
                "营业总收入-营业总收入": 1000.0,
                "净利润-净利润": 120.0,
                "净资产收益率": 9.5,
                "营业总收入-同比增长": 8.5,
                "净利润-同比增长": 12.0,
                "销售毛利率": 35.0,
                "最新公告日期": day,
            }
        ]
    )


def _balance(day, ratio=None):
    return pl.DataFrame(
        [
            {
                "股票代码": "600000",
                "资产-总资产": 5000.0,
                "负债-总负债": 3000.0,
                "公告日期": day,
                "资产负债率": ratio,
            }
        ]
    )


@pytest.mark.parametrize("with_balance", [False, True])
@pytest.mark.parametrize("ratio", [None, 61.0])
def test_later_balance_does_not_leak_or_delay_roe(tmp_path, monkeypatch, with_balance, ratio):
    _write_reports(tmp_path, monkeypatch, "2026-08-25", _balance("2026-08-30", ratio), with_balance)

    snapshot = load_fundamental_snapshot(tmp_path)
    panel = _daily_panel(date(2026, 8, 25), 7, (SYMBOL,))
    names = ["roe_latest", "debt_ratio_latest"]
    factors = attach_fundamental_factors(panel, snapshot, names)
    assert factors["roe_latest"].to_list() == [None] + [9.5] * 6
    expected = [None] * 6 + [(ratio or 60.0) if with_balance else None]
    assert factors["debt_ratio_latest"].to_list() == expected
    matrices = build_fundamental_matrices(build_market_data_matrix(panel), snapshot, names)
    np.testing.assert_equal(matrices["debt_ratio_latest"][:, 0], np.array(expected, dtype=float))


@pytest.mark.parametrize("day,expected", [("2020-08-24", 60), ("2020-08-30", None), (None, None)])
def test_raw_and_reused_backfill_agree(tmp_path, monkeypatch, day, expected):
    backfill = _load_backfill_module()
    monkeypatch.setattr(backfill, "TABLE_ORDER", ("balance_sheet", "metrics"))
    monkeypatch.setattr(backfill, "BACKFILL_PERIODS", (date(2020, 6, 30),))
    monkeypatch.setattr(backfill, "BACKFILL_PERIOD_STRINGS", {"2020-06-30"})
    fetched = []

    def load(table, *args, **kwargs):
        fetched.append(table)
        return (_balance(day) if table == "balance_sheet" else _metrics("2020-08-25")), "cache"

    monkeypatch.setattr(backfill, "_load_raw_period_frame", load)
    path = tmp_path / "financials" / "metrics" / "part.parquet"
    backfill.backfill_financials(tmp_path, min_rows_per_period=1)
    assert pl.read_parquet(path)["debt_to_asset_ratio"].item() == expected
    if day is not None:
        path.unlink()
        fetched.clear()
        backfill.backfill_financials(tmp_path, min_rows_per_period=1)
        assert fetched == ["metrics"]
        assert pl.read_parquet(path)["debt_to_asset_ratio"].item() == expected


@pytest.mark.parametrize(
    "balance,expected",
    [
        pytest.param(_balance("2026-08-20", 0.0), 0.0, id="reported-zero"),
        pytest.param(
            _balance("2026-08-20").with_columns(pl.lit(0.0).alias("资产-总资产")),
            None,
            id="zero-assets",
        ),
        pytest.param(_balance(None, 60.0), None, id="unknown-date"),
        pytest.param(_balance("2026-08-20").head(0), None, id="no-balances"),
    ],
)
def test_zero_ratio_is_distinct_from_unavailable_data(tmp_path, monkeypatch, balance, expected):
    _write_reports(tmp_path, monkeypatch, "2026-08-25", balance)
    _assert_ratios(
        tmp_path,
        [date(2026, 8, d) for d in (20, 21, 26)],
        [None, expected, expected],
    )


@pytest.mark.parametrize("reverse", [False, True])
def test_balance_revisions_keep_their_own_values_and_dates(tmp_path, monkeypatch, reverse):
    versions = pl.concat([_balance("2026-08-20", 40.0), _balance("2026-08-28", 60.0)])
    _write_reports(tmp_path, monkeypatch, "2026-08-31", versions.reverse() if reverse else versions)
    _assert_ratios(tmp_path, [date(2026, 8, d) for d in (20, 21, 28, 31)], [None, 40, 40, 60])


def test_comparative_cutoff_does_not_backdate_a_balance_ratio(tmp_path, monkeypatch):
    _write_reports(tmp_path, monkeypatch, "2026-08-25", _balance("2027-03-01", 60.0))
    _assert_ratios(
        tmp_path, [date(2026, 9, 4), date(2027, 3, 1), date(2027, 3, 2)], [None, None, 60]
    )


def _write_reports(tmp_path, monkeypatch, metrics_day, balances, with_balance=True):
    source = SimpleNamespace(
        stock_yjbb_em=lambda date: _metrics(metrics_day),
        stock_zcfz_em=lambda date: balances,
    )
    monkeypatch.setattr(provider, "_akshare", lambda: source)
    monkeypatch.setattr(provider, "_financial_report_periods", lambda _: [date(2026, 6, 30)])
    for table in ["metrics", "balance_sheet"] if with_balance else ["metrics"]:
        frame = provider.AkShareProvider().get_financials(table, [SYMBOL], latest_only=False)
        path = tmp_path / "financials" / table / "part.parquet"
        path.parent.mkdir(parents=True)
        frame.write_parquet(path)


def _assert_ratios(tmp_path, days, expected):
    snapshot = load_fundamental_snapshot(tmp_path)
    panel = _daily_panel(days[0], len(days), (SYMBOL,)).with_columns(pl.Series("date", days))
    factors = attach_fundamental_factors(panel, snapshot, ["debt_ratio_latest"])
    assert factors["debt_ratio_latest"].to_list() == expected
    matrices = build_fundamental_matrices(
        build_market_data_matrix(panel), snapshot, ["debt_ratio_latest"]
    )
    np.testing.assert_equal(matrices["debt_ratio_latest"][:, 0], np.array(expected, dtype=float))


def test_backfill_keeps_each_disclosure_and_rejects_conflicts():
    backfill = _load_backfill_module()
    frames = [_balance("2020-08-28", 60.0), _balance("2020-08-20", 40.0)]

    def normalize(rows):
        return backfill._normalize_period_frame(
            pl.concat(rows),
            "balance_sheet",
            date(2020, 6, 30),
            allowed_symbols=None,
            strict_symbol_set=False,
        )

    balance, ratios = normalize(frames)
    assert balance["debt_to_asset_ratio"].to_list() == [40.0, 60.0]
    assert ratios[SYMBOL] == {"2020-08-20": 40.0, "2020-08-28": 60.0}
    with pytest.raises(provider.AkShareProviderError, match="conflicting"):
        normalize([*frames, _balance("2020-08-28", 61.0)])


@pytest.mark.parametrize("symbol", ["600000.SH", "600001.SH"])
def test_do_not_reuse_leaking_metrics_even_when_row_count_is_complete(
    tmp_path, monkeypatch, symbol
):
    backfill = _load_backfill_module()
    monkeypatch.setattr(backfill, "TABLE_ORDER", ("balance_sheet", "metrics"))
    monkeypatch.setattr(backfill, "BACKFILL_PERIODS", (date(2020, 6, 30),))
    monkeypatch.setattr(backfill, "BACKFILL_PERIOD_STRINGS", {"2020-06-30"})
    for table, code, day in (
        ("balance_sheet", symbol, "2020-08-28"),
        ("metrics", SYMBOL, "2020-08-25"),
    ):
        path = tmp_path / "financials" / table / "part.parquet"
        path.parent.mkdir(parents=True)
        pl.DataFrame(
            [
                dict(
                    symbol=code,
                    announce_date=day,
                    period_end="2020-06-30",
                    debt_to_asset_ratio=60.0,
                )
            ]
        ).write_parquet(path)
    before = path.read_bytes()
    with pytest.raises(ValueError, match="--force"):
        backfill.backfill_financials(tmp_path, min_rows_per_period=1)
    assert path.read_bytes() == before
