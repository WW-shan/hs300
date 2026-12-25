"""AkShare plugin contract tests; upstream responses are injected, never synthetic runtime data."""
from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import polars as pl
import pytest
import yaml


def _module():
    from app.plugins.akshare import provider

    return provider


def test_manifest_declares_only_implemented_datasets():
    provider_mod = _module()
    manifest_path = Path(provider_mod.__file__).with_name("plugin.yaml")
    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))

    assert manifest["name"] == "akshare"
    assert set(manifest["datasets"]) == {
        "daily", "adj_factor", "financial", "minute", "realtime",
    }
    assert set(provider_mod._AkShareConfig().datasets) == set(manifest["datasets"])


def test_trading_days_normalizes_akshare_calendar(monkeypatch):
    provider_mod = _module()

    class FakeAkShare:
        @staticmethod
        def tool_trade_date_hist_sina():
            return pd.DataFrame({
                "trade_date": ["2026-09-30", "2026-10-08"],
            })

    monkeypatch.setattr(provider_mod, "_akshare", lambda: FakeAkShare)
    monkeypatch.setattr(
        provider_mod, "_call_akshare", lambda function, **kwargs: function(**kwargs),
    )

    days = provider_mod.AkShareProvider().trading_days()

    assert days == {date(2026, 9, 30), date(2026, 10, 8)}


def test_trading_days_rejects_empty_or_invalid_calendar(monkeypatch):
    provider_mod = _module()

    class FakeAkShare:
        @staticmethod
        def tool_trade_date_hist_sina():
            return pl.DataFrame({"trade_date": [None, "not-a-date"]})

    monkeypatch.setattr(provider_mod, "_akshare", lambda: FakeAkShare)
    monkeypatch.setattr(
        provider_mod, "_call_akshare", lambda function, **kwargs: function(**kwargs),
    )

    with pytest.raises(provider_mod.AkShareProviderError, match="交易日历为空"):
        provider_mod.AkShareProvider().trading_days()


def test_qfq_cumulative_factors_become_single_event_factors(monkeypatch):
    provider_mod = _module()
    calls = []

    class FakeAkShare:
        @staticmethod
        def stock_zh_a_daily(**kwargs):
            calls.append(kwargs)
            return pd.DataFrame(
                {
                    "date": ["2023-07-01", "2023-07-03", "2023-08-01", "2023-09-01"],
                    "qfq_factor": [4.0, 4.0, 2.0, 1.0],
                }
            )

    monkeypatch.setattr(provider_mod, "_akshare", lambda: FakeAkShare)
    monkeypatch.setattr(
        provider_mod,
        "_current_hs300_symbols",
        lambda: {"600000.SH"},
    )
    progress = []

    frame = provider_mod.AkShareProvider().get_adj_factors(
        ["600000.SH", "000001.SZ"],
        datetime(2023, 7, 2),
        datetime(2023, 8, 31),
        on_chunk_done=lambda current, total: progress.append((current, total)),
    )

    assert calls == [
        {
            "symbol": "sh600000",
            "start_date": "20230702",
            "end_date": "20230831",
            "adjust": "qfq-factor",
        }
    ]
    assert frame.to_dicts() == [
        {"symbol": "600000.SH", "trade_date": date(2023, 8, 1), "ex_factor": 2.0},
    ]
    assert progress == [(1, 1)]


def test_factor_conversion_matches_forward_adjustment_contract(monkeypatch):
    provider_mod = _module()
    import app.indicators.pipeline as pipeline

    class FakeAkShare:
        @staticmethod
        def stock_zh_a_daily(**kwargs):
            return pd.DataFrame(
                {
                    "date": ["2023-07-01", "2023-08-01", "2023-09-01", "2023-10-01"],
                    "qfq_factor": [4.0, 2.0, 1.0, 1.0],
                }
            )

    monkeypatch.setattr(provider_mod, "_akshare", lambda: FakeAkShare)
    monkeypatch.setattr(
        provider_mod,
        "_current_hs300_symbols",
        lambda: {"600000.SH"},
    )
    factors = provider_mod.AkShareProvider().get_adj_factors(
        ["600000.SH"], date(2023, 7, 1), date(2023, 10, 1)
    )
    raw = pl.DataFrame(
        {
            "symbol": ["600000.SH"] * 5,
            "date": [
                date(2023, 7, 31),
                date(2023, 8, 1),
                date(2023, 8, 31),
                date(2023, 9, 1),
                date(2023, 9, 2),
            ],
            "close": [40.0, 20.0, 22.0, 10.0, 11.0],
        }
    ).sort(["symbol", "date"])

    adjusted = pipeline._apply_adj_factor(raw, factors)

    qfq_factor = {
        date(2023, 7, 31): 4.0,
        date(2023, 8, 1): 2.0,
        date(2023, 8, 31): 2.0,
        date(2023, 9, 1): 1.0,
        date(2023, 9, 2): 1.0,
    }
    expected = [
        close / qfq_factor[day]
        for day, close in zip(raw["date"].to_list(), raw["close"].to_list(), strict=True)
    ]
    assert adjusted["close"].to_list() == expected


def test_adj_factor_empty_or_invalid_payload_fails_closed(monkeypatch):
    provider_mod = _module()

    class FakeAkShare:
        @staticmethod
        def stock_zh_a_daily(**kwargs):
            return pd.DataFrame({"unexpected": [1]})

    monkeypatch.setattr(provider_mod, "_akshare", lambda: FakeAkShare)
    monkeypatch.setattr(
        provider_mod,
        "_current_hs300_symbols",
        lambda: {"600000.SH"},
    )

    with pytest.raises(provider_mod.AkShareProviderError, match="factor"):
        provider_mod.AkShareProvider().get_adj_factors(
            ["600000.SH"], datetime(2023, 7, 1), datetime(2023, 8, 1)
        )


def test_adj_factor_empty_payload_does_not_look_like_success(monkeypatch):
    provider_mod = _module()

    class FakeAkShare:
        @staticmethod
        def stock_zh_a_daily(**kwargs):
            return pd.DataFrame()

    monkeypatch.setattr(provider_mod, "_akshare", lambda: FakeAkShare)
    monkeypatch.setattr(
        provider_mod,
        "_current_hs300_symbols",
        lambda: {"600000.SH"},
    )

    with pytest.raises(provider_mod.AkShareProviderError, match="为空"):
        provider_mod.AkShareProvider().get_adj_factors(
            ["600000.SH"], datetime(2023, 7, 1), datetime(2023, 8, 1)
        )


def test_financial_metrics_use_report_and_announcement_dates(monkeypatch):
    provider_mod = _module()
    calls = []

    class FakeAkShare:
        @staticmethod
        def stock_yjbb_em(date):
            calls.append(("metrics", date))
            return pd.DataFrame(
                [
                    {
                        "股票代码": "600000",
                        "每股收益": 0.35,
                        "营业总收入-营业总收入": 1000.0,
                        "营业总收入-同比增长": 8.5,
                        "净利润-净利润": 120.0,
                        "净利润-同比增长": 12.0,
                        "每股净资产": 10.0,
                        "净资产收益率": 9.5,
                        "销售毛利率": 35.0,
                        "最新公告日期": "2026-08-25",
                    }
                ]
            )

        @staticmethod
        def stock_zcfz_em(date):
            calls.append(("balance", date))
            return pd.DataFrame(
                [
                    {
                        "股票代码": "600000",
                        "资产-总资产": 5000.0,
                        "负债-总负债": 3000.0,
                        "公告日期": "2026-08-24",
                    }
                ]
            )

    monkeypatch.setattr(provider_mod, "_akshare", lambda: FakeAkShare)
    monkeypatch.setattr(provider_mod, "_today_cn", lambda: date(2026, 9, 30))
    monkeypatch.setattr(
        provider_mod,
        "_current_hs300_symbols",
        lambda: {"600519.SH"},
    )

    frame = provider_mod.AkShareProvider().get_financials(
        "metrics", ["600000.SH", "000001.SZ"], latest_only=True
    )

    assert calls == [("metrics", "20260630"), ("balance", "20260630")]
    assert frame.select(
        "symbol",
        "period_end",
        "announce_date",
        "eps_basic",
        "bps",
        "roe",
        "gross_margin",
        "revenue_yoy",
        "net_income_yoy",
        "debt_to_asset_ratio",
    ).to_dicts() == [
        {
            "symbol": "600000.SH",
            "period_end": "2026-06-30",
            "announce_date": "2026-08-25",
            "eps_basic": 0.35,
            "bps": 10.0,
            "roe": 9.5,
            "gross_margin": 35.0,
            "revenue_yoy": 8.5,
            "net_income_yoy": 12.0,
            "debt_to_asset_ratio": 60.0,
        }
    ]


def test_financial_history_covers_2017_q1_through_safe_current_report(monkeypatch):
    provider_mod = _module()
    periods = provider_mod._financial_report_periods(date(2026, 10, 1))

    assert periods[0] == date(2017, 3, 31)
    assert periods[-1] == date(2026, 9, 30)
    assert len(periods) == 39
    assert provider_mod._latest_closed_report_period(date(2026, 10, 1)) == date(2026, 6, 30)


def test_financials_use_notice_date_not_report_period_as_pit_date(monkeypatch):
    provider_mod = _module()

    class FakeAkShare:
        @staticmethod
        def stock_lrb_em(date):
            return pd.DataFrame(
                [
                    {
                        "股票代码": "000001",
                        "净利润": 200.0,
                        "净利润同比": 7.0,
                        "营业总收入": 1500.0,
                        "营业总收入同比": 5.0,
                        "营业利润": 240.0,
                        "利润总额": 250.0,
                        "公告日期": "2026-08-30",
                    }
                ]
            )

    monkeypatch.setattr(provider_mod, "_akshare", lambda: FakeAkShare)
    monkeypatch.setattr(
        provider_mod,
        "_financial_report_periods",
        lambda as_of: [date(2026, 6, 30)],
    )

    frame = provider_mod.AkShareProvider().get_financials(
        "income", ["000001.SZ"], latest_only=False
    )

    assert frame.select("symbol", "period_end", "announce_date", "net_income_yoy").to_dicts() == [
        {
            "symbol": "000001.SZ",
            "period_end": "2026-06-30",
            "announce_date": "2026-08-30",
            "net_income_yoy": 7.0,
        }
    ]


def test_financials_do_not_invent_missing_announcement_date(monkeypatch):
    provider_mod = _module()

    class FakeAkShare:
        @staticmethod
        def stock_lrb_em(date):
            return pd.DataFrame(
                [{
                    "股票代码": "000001",
                    "净利润": 200.0,
                    "净利润同比": 7.0,
                    "营业总收入": 1500.0,
                    "营业总收入同比": 5.0,
                    "公告日期": None,
                }]
            )

    monkeypatch.setattr(provider_mod, "_akshare", lambda: FakeAkShare)
    monkeypatch.setattr(
        provider_mod,
        "_financial_report_periods",
        lambda as_of: [date(2026, 6, 30)],
    )

    frame = provider_mod.AkShareProvider().get_financials(
        "income", ["000001.SZ"], latest_only=False
    )

    assert frame["period_end"].to_list() == ["2026-06-30"]
    assert frame["announce_date"].to_list() == [None]


def test_financials_reject_schema_without_an_announcement_date_field(monkeypatch):
    provider_mod = _module()

    class FakeAkShare:
        @staticmethod
        def stock_lrb_em(date):
            return pd.DataFrame([{"股票代码": "000001", "净利润": 200.0}])

    monkeypatch.setattr(provider_mod, "_akshare", lambda: FakeAkShare)
    monkeypatch.setattr(
        provider_mod,
        "_financial_report_periods",
        lambda as_of: [date(2026, 6, 30)],
    )

    with pytest.raises(provider_mod.AkShareProviderError, match="公告日期"):
        provider_mod.AkShareProvider().get_financials(
            "income", ["000001.SZ"], latest_only=False
        )


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (600000.0, "600000.SH"),
        ("000001", "000001.SZ"),
        ("430047.BJ", "430047.BJ"),
        ("600000.SZ", None),
    ],
)
def test_symbol_normalization_handles_numeric_codes_and_rejects_bad_suffix(raw, expected):
    assert _module()._normalize_symbol(raw) == expected


def test_daily_uses_raw_sina_bars_and_converts_share_volume_to_hands(monkeypatch):
    provider_mod = _module()
    calls = []

    class FakeAkShare:
        @staticmethod
        def stock_zh_a_daily(**kwargs):
            calls.append(kwargs)
            return pd.DataFrame(
                [{
                    "date": "2026-09-30",
                    "open": 100.0,
                    "high": 105.0,
                    "low": 99.0,
                    "close": 103.0,
                    "volume": 12345,
                    "amount": 1265000.0,
                }]
            )

    monkeypatch.setattr(provider_mod, "_akshare", lambda: FakeAkShare)
    frame = provider_mod.AkShareProvider().get_daily(
        ["600519.SH"], date(2026, 9, 30), date(2026, 9, 30)
    )

    assert calls == [{
        "symbol": "sh600519",
        "start_date": "20260930",
        "end_date": "20260930",
        "adjust": "",
    }]
    assert frame.to_dicts() == [{
        "symbol": "600519.SH",
        "date": date(2026, 9, 30),
        "open": 100.0,
        "high": 105.0,
        "low": 99.0,
        "close": 103.0,
        "volume": 123,
        "amount": 1265000.0,
    }]


def test_index_and_etf_daily_use_raw_asset_endpoints(monkeypatch):
    provider_mod = _module()
    calls = []

    class FakeAkShare:
        @staticmethod
        def stock_zh_index_daily(**kwargs):
            calls.append(("index", kwargs))
            return pd.DataFrame([{
                "date": "2026-09-30", "open": 4500, "high": 4510,
                "low": 4490, "close": 4505, "volume": 12000,
            }])

        @staticmethod
        def fund_etf_hist_sina(**kwargs):
            calls.append(("etf", kwargs))
            return pd.DataFrame([{
                "date": "2026-09-30", "open": 4.4, "high": 4.5,
                "low": 4.3, "close": 4.45, "volume": 12345,
                "amount": 55000,
            }])

    monkeypatch.setattr(provider_mod, "_akshare", lambda: FakeAkShare)
    provider = provider_mod.AkShareProvider()
    index_frame = provider.get_daily(
        ["000300.SH"], date(2026, 9, 30), date(2026, 9, 30), asset_type="index"
    )
    etf_frame = provider.get_daily(
        ["510300.SH"], date(2026, 9, 30), date(2026, 9, 30), asset_type="etf"
    )

    assert calls == [
        ("index", {"symbol": "sh000300"}),
        ("etf", {"symbol": "sh510300"}),
    ]
    assert index_frame["symbol"].to_list() == ["000300.SH"]
    assert index_frame["volume"].to_list() == [120]
    assert etf_frame["symbol"].to_list() == ["510300.SH"]
    assert etf_frame["volume"].to_list() == [123]


def test_instrument_lists_normalize_stock_index_and_etf_codes(monkeypatch):
    provider_mod = _module()

    class FakeAkShare:
        @staticmethod
        def stock_info_a_code_name():
            return pd.DataFrame([{"code": "600519", "name": "贵州茅台"}])

        @staticmethod
        def stock_zh_index_spot_sina():
            return pd.DataFrame([{"代码": "sh000300", "名称": "沪深300"}])

        @staticmethod
        def fund_etf_spot_ths():
            return pd.DataFrame([{"基金代码": "510300", "基金名称": "沪深300ETF"}])

    monkeypatch.setattr(provider_mod, "_akshare", lambda: FakeAkShare)
    provider = provider_mod.AkShareProvider()

    assert provider.get_instruments("stock")[0]["symbol"] == "600519.SH"
    assert provider.get_instruments("index")[0]["symbol"] == "000300.SH"
    assert provider.get_instruments("etf")[0]["symbol"] == "510300.SH"


def test_realtime_snapshots_convert_percent_and_volume_units(monkeypatch):
    provider_mod = _module()

    class FakeAkShare:
        @staticmethod
        def stock_zh_a_spot():
            return pd.DataFrame([{
                "代码": "sh600519", "名称": "贵州茅台", "最新价": 103.0,
                "昨收": 100.0, "今开": 101.0, "最高": 105.0, "最低": 99.0,
                "涨跌额": 3.0, "涨跌幅": 3.0, "成交量": 12345,
                "成交额": 1265000.0,
            }])

        @staticmethod
        def stock_zh_index_spot_sina():
            return pd.DataFrame([{
                "代码": "sh000001", "名称": "上证指数", "最新价": 3003.0,
                "昨收": 3000.0, "今开": 3001.0, "最高": 3005.0,
                "最低": 2999.0, "涨跌额": 3.0, "涨跌幅": 0.1,
                "成交量": 12345, "成交额": 1265000.0,
            }])

    monkeypatch.setattr(provider_mod, "_akshare", lambda: FakeAkShare)
    provider = provider_mod.AkShareProvider()
    stock = provider.get_realtime()[0]
    index = provider.get_realtime_indices(["000001.SH"])[0]

    assert stock["symbol"] == "600519.SH"
    assert stock["change_pct"] == 0.03
    assert stock["volume"] == 123
    assert index["symbol"] == "000001.SH"
    assert index["change_pct"] == 0.001
    assert index["volume"] == 123


def test_realtime_full_datetime_timestamp_is_preserved_as_epoch_ms(monkeypatch):
    provider_mod = _module()
    source_day = date(2026, 10, 4)
    source_time = f"{source_day.isoformat()} 15:00:02"
    expected_timestamp = int(
        datetime.fromisoformat(source_time)
        .replace(tzinfo=ZoneInfo("Asia/Shanghai"))
        .timestamp() * 1000
    )

    class FakeAkShare:
        @staticmethod
        def stock_zh_a_spot():
            return pd.DataFrame([{
                "代码": "sh600519", "最新价": 103.0, "昨收": 100.0,
                "今开": 101.0, "最高": 105.0, "最低": 99.0,
                "成交量": 12345, "成交额": 1265000.0, "时间戳": source_time,
            }])

    monkeypatch.setattr(provider_mod, "_akshare", lambda: FakeAkShare)

    row = provider_mod.AkShareProvider().get_realtime()[0]

    assert row["timestamp"] == expected_timestamp
    from app.services import quote_service

    monkeypatch.setattr(quote_service, "cn_today", lambda: source_day)
    monkeypatch.setattr(quote_service, "cn_now", lambda: datetime.fromtimestamp(
        expected_timestamp / 1000, tz=ZoneInfo("Asia/Shanghai"),
    ))
    daily = quote_service.QuoteService._build_daily([row])
    assert daily["quote_ts"].to_list() == [expected_timestamp]


def test_realtime_bare_sina_clock_time_does_not_invent_a_date(monkeypatch):
    """实测 Sina `时间戳` 只有 HH:MM:SS (无日期), 无法归属交易日, 不得臆造当日时间戳."""
    provider_mod = _module()

    class FakeAkShare:
        @staticmethod
        def stock_zh_a_spot():
            return pd.DataFrame([{
                "代码": "sh600519", "最新价": 103.0, "昨收": 100.0,
                "今开": 101.0, "最高": 105.0, "最低": 99.0,
                "成交量": 12345, "成交额": 1265000.0, "时间戳": "15:30:00",
            }])

    monkeypatch.setattr(provider_mod, "_akshare", lambda: FakeAkShare)

    row = provider_mod.AkShareProvider().get_realtime()[0]

    assert row["symbol"] == "600519.SH"
    assert row["timestamp"] is None


@pytest.mark.parametrize("value", ["093000", 150000, "20261225", 20261225, 1e25, pd.NaT])
def test_realtime_partial_clock_or_date_is_not_epoch_seconds(value):
    assert _module()._timestamp_ms(value) is None


def test_realtime_uses_first_parseable_timestamp_instead_of_masking_complete_datetime():
    provider = _module()
    record = provider.AkShareProvider._realtime_row({
        "代码": "sh000300", "最新价": 4000., "时间戳": "15:00:00", "ticktime": "150000",
        "datetime": "2026-11-06T07:00:00+00:00",
    }, "index")
    expected = int(datetime(2026, 11, 6, 15, tzinfo=ZoneInfo("Asia/Shanghai")).timestamp() * 1000)
    assert record["timestamp"] == expected
    for value in [expected, expected // 1000, "20261106150000"]:
        assert provider._timestamp_ms(value) == expected


def test_minute_history_is_beijing_wallclock_with_volume_in_hands(monkeypatch):
    provider_mod = _module()
    calls = []

    class FakeAkShare:
        @staticmethod
        def stock_zh_a_minute(**kwargs):
            calls.append(kwargs)
            return pd.DataFrame([{
                "day": "2026-09-30 09:31:00", "open": "100.0",
                "high": "101.0", "low": "99.0", "close": "100.5",
                "volume": "12345", "amount": "1240000",
            }])

    monkeypatch.setattr(provider_mod, "_akshare", lambda: FakeAkShare)
    frame = provider_mod.AkShareProvider().get_minute(
        ["600519.SH"], datetime(2026, 9, 30, 9, 30),
        datetime(2026, 9, 30, 15), freq="1m",
    )

    assert calls == [{"symbol": "sh600519", "period": "1", "adjust": ""}]
    assert frame.to_dicts() == [{
        "symbol": "600519.SH",
        "datetime": datetime(2026, 9, 30, 9, 31),
        "open": 100.0,
        "high": 101.0,
        "low": 99.0,
        "close": 100.5,
        "volume": 123,
        "amount": 1240000.0,
    }]


def test_share_change_history_uses_effective_and_announcement_dates(monkeypatch):
    provider_mod = _module()
    calls = []

    class FakeAkShare:
        @staticmethod
        def stock_share_change_cninfo(**kwargs):
            calls.append(kwargs)
            return pd.DataFrame([{
                "证券代码": "600519",
                "变动日期": date(2020, 6, 30),
                "公告日期": date(2020, 7, 29),
                "总股本": 125619.78,
                "已流通股份": 125619.78,
            }])

    monkeypatch.setattr(provider_mod, "_akshare", lambda: FakeAkShare)
    monkeypatch.setattr(provider_mod, "_today_cn", lambda: date(2026, 10, 1))
    monkeypatch.setattr(
        provider_mod,
        "_current_hs300_symbols",
        lambda: {"600519.SH"},
    )
    frame = provider_mod.AkShareProvider().get_financials(
        "shares", ["600519.SH"], latest_only=False
    )

    assert calls == [{
        "symbol": "600519",
        "start_date": "20091227",
        "end_date": "20261001",
    }]
    assert frame.to_dicts() == [{
        "symbol": "600519.SH",
        "period_end": "2020-06-30",
        "announce_date": "2020-07-29",
        "total_shares": 1256197800.0,
        "float_shares": 1256197800.0,
    }]


def test_empty_cninfo_share_history_is_not_reported_as_a_provider_failure(monkeypatch):
    provider_mod = _module()

    class FakeAkShare:
        @staticmethod
        def stock_share_change_cninfo(**kwargs):
            # AkShare 1.19.1 raises this when CNINFO returns records=[] because
            # its adapter indexes the missing "公告日期" column unconditionally.
            raise KeyError("公告日期")

    monkeypatch.setattr(provider_mod, "_akshare", lambda: FakeAkShare)
    monkeypatch.setattr(
        provider_mod,
        "_current_hs300_symbols",
        lambda: {"600837.SH"},
    )

    frame = provider_mod.AkShareProvider().get_financials(
        "shares", ["600837.SH"], latest_only=False
    )

    assert frame.is_empty()
    assert frame.columns == [
        "symbol", "period_end", "announce_date", "total_shares", "float_shares",
    ]


@pytest.mark.parametrize("reverse", [False, True])
def test_restated_shares_remain_available_at_each_announcement(monkeypatch, reverse):
    from app.share_capital import apply_historical_float_shares

    provider = _module()
    rows = [
        {"证券代码": "600000", "变动日期": "2024-03-31", "公告日期": d,
         "总股本": 500.0, "已流通股份": value}
        for d, value in [("2024-04-15", 100.0), ("2024-06-20", 200.0)]
    ]

    class Fake:
        @staticmethod
        def stock_share_change_cninfo(**kwargs):
            ordered = rows[::-1] if reverse else rows
            return pl.DataFrame([*ordered, ordered[-1]])

    monkeypatch.setattr(provider, "_akshare", lambda: Fake)
    source = provider.AkShareProvider(hs300_only=False)
    shares = source.get_financials("shares", ["600000.SH"], latest_only=False)
    assert shares["announce_date"].to_list() == ["2024-04-15", "2024-06-20"]
    market = pl.DataFrame({
        "symbol": ["600000.SH"] * 3,
        "date": [date(2024, 3, 29), date(2024, 5, 6), date(2024, 7, 1)],
        "float_shares": [3e6] * 3,
    })
    resolved = apply_historical_float_shares(market, shares, today=date(2025, 1, 1))
    assert resolved["float_shares"].to_list() == [3e6, 1e6, 2e6]
    assert source.get_financials("shares", ["600000.SH"], latest_only=True).equals(shares.tail(1))
    rows.append({**rows[-1], "已流通股份": 250.0})
    latest = source.get_financials("shares", ["600000.SH"], latest_only=True)
    assert sorted(latest["float_shares"].to_list()) == [2e6, 2.5e6]


@pytest.mark.parametrize("day", ["2024-04-28junk", "2024-04-28T25:00:00", "2024-W12-1", "2024011"])
def test_partial_or_ambiguous_provider_dates_do_not_publish_a_financial_version(day):
    module = _module()
    row = module._canonical_financial_row({"公告日期": day}, "income", "600000.SH", date(2024, 3, 31))
    assert row["announce_date"] is None


@pytest.mark.parametrize("day", ["20240428", "2024-04-28", "2024-04-28T21:01:12.999+08:00", "2024-04-28 00:00"])
def test_complete_provider_dates_preserve_the_local_day(day):
    assert _module()._iso_date(day) == "2024-04-28"


def test_nat_is_not_an_announcement_date():
    provider = _module()
    assert provider._iso_date(pd.NaT) is None
    row = provider._canonical_financial_row(
        {"最新公告日期": pd.NaT, "公告日期": "2024-04-20"}, "metrics", "600000.SH", date(2024, 3, 31),
    )
    assert row["announce_date"] == "2024-04-20"


def _load_backfill_module():
    import importlib.util

    script_path = Path(__file__).resolve().parents[2] / "scripts" / "backfill_2017_2020_pit_financials.py"
    spec = importlib.util.spec_from_file_location("backfill_2017_2020_pit_financials", script_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_backfill_2017_2020_preserves_2021_plus_and_unlocks_pit_factors(tmp_path, monkeypatch):
    from app.backtest.fundamentals import attach_fundamental_factors, load_fundamental_snapshot

    backfill_mod = _load_backfill_module()
    data_dir = tmp_path / "data"
    r83_dir = data_dir / "research" / "r83_financials"
    r83_dir.mkdir(parents=True, exist_ok=True)

    # Seed existing 2021-03-31 rows with sentinel values to prove 100% bit-for-bit preservation.
    sentinel_2021 = {
        "metrics": pl.DataFrame(
            [{
                "symbol": "600519.SH",
                "period_end": "2021-03-31",
                "announce_date": "2021-04-28",
                "eps_basic": 11.11,
                "revenue": 28000.0,
                "revenue_yoy": 11.5,
                "revenue_qoq": 2.5,
                "net_income": 13954.0,
                "net_income_yoy": 6.57,
                "net_income_qoq": 1.2,
                "bps": 135.5,
                "roe": 8.42,
                "operating_cash_per_share": 3.5,
                "gross_margin": 91.5,
                "net_margin": 49.83571428571429,
                "debt_to_asset_ratio": 18.25,
            }],
            schema=backfill_mod.CANONICAL_SCHEMAS["metrics"],
        ),
        "income": pl.DataFrame(
            [{
                "symbol": "600519.SH",
                "period_end": "2021-03-31",
                "announce_date": "2021-04-28",
                "net_income": 13954.0,
                "net_income_yoy": 6.57,
                "revenue": 28000.0,
                "revenue_yoy": 11.5,
                "operating_costs": 2500.0,
                "selling_expenses": 700.0,
                "management_expenses": 1800.0,
                "financial_expenses": -200.0,
                "total_operating_costs": 9000.0,
                "operating_profit": 19000.0,
                "total_profit": 19100.0,
            }],
            schema=backfill_mod.CANONICAL_SCHEMAS["income"],
        ),
        "balance_sheet": pl.DataFrame(
            [{
                "symbol": "600519.SH",
                "period_end": "2021-03-31",
                "announce_date": "2021-04-28",
                "cash_and_equivalents": 40000.0,
                "accounts_receivable": 100.0,
                "inventory": 30000.0,
                "total_assets": 210000.0,
                "accounts_payable": 1500.0,
                "advance_receipts": 9000.0,
                "total_liabilities": 38325.0,
                "debt_to_asset_ratio": 18.25,
                "total_equity": 171675.0,
            }],
            schema=backfill_mod.CANONICAL_SCHEMAS["balance_sheet"],
        ),
        "cash_flow": pl.DataFrame(
            [{
                "symbol": "600519.SH",
                "period_end": "2021-03-31",
                "announce_date": "2021-04-28",
                "net_cash_change": 1200.0,
                "net_cash_change_yoy": 5.0,
                "net_operating_cash_flow": 4500.0,
                "operating_cash_flow_ratio": 375.0,
                "net_investing_cash_flow": -800.0,
                "investing_cash_flow_ratio": -66.67,
                "net_financing_cash_flow": -2500.0,
                "financing_cash_flow_ratio": -208.33,
            }],
            schema=backfill_mod.CANONICAL_SCHEMAS["cash_flow"],
        ),
    }
    for tbl, df in sentinel_2021.items():
        out_dir = data_dir / "financials" / tbl
        out_dir.mkdir(parents=True, exist_ok=True)
        df.write_parquet(out_dir / "part.parquet")

    # Populate r83_financials for balance/income/cash across all 16 quarters (2017Q1..2020Q4).
    for period in backfill_mod.BACKFILL_PERIODS:
        key = period.strftime("%Y%m%d")
        q = (period.month - 1) // 3 + 1
        ann = (
            date(period.year + 1, 4, 20)
            if q == 4
            else date(period.year, {1: 4, 2: 8, 3: 10}[q], 25)
        )
        pl.DataFrame([{
            "股票代码": "600519",
            "资产-货币资金": 30000.0,
            "资产-应收账款": 80.0,
            "资产-存货": 20000.0,
            "资产-总资产": 150000.0 + q * 1000.0,
            "负债-应付账款": 1200.0,
            "负债-预收账款": 8000.0,
            "负债-总负债": 30000.0,
            "资产负债率": 20.0,
            "股东权益合计": 120000.0 + q * 1000.0,
            "公告日期": ann,
        }]).write_parquet(r83_dir / f"balance_{key}.parquet")

        pl.DataFrame([{
            "股票代码": "600519",
            "净利润": 6000.0 * q,
            "净利润同比": 15.0,
            "营业总收入": 15000.0 * q,
            "营业总收入同比": 18.0,
            "营业总支出-营业支出": 1500.0 * q,
            "营业总支出-销售费用": 500.0 * q,
            "营业总支出-管理费用": 1000.0 * q,
            "营业总支出-财务费用": -100.0 * q,
            "营业总支出-营业总支出": 6000.0 * q,
            "营业利润": 9000.0 * q,
            "利润总额": 9100.0 * q,
            "公告日期": ann,
        }]).write_parquet(r83_dir / f"income_{key}.parquet")

        pl.DataFrame([{
            "股票代码": "600519",
            "净现金流-净现金流": 1000.0 * q,
            "净现金流-同比增长": 10.0,
            "经营性现金流-现金流量净额": 7000.0 * q,
            "经营性现金流-净现金流占比": 700.0,
            "投资性现金流-现金流量净额": -500.0 * q,
            "投资性现金流-净现金流占比": -50.0,
            "融资性现金流-现金流量净额": -5500.0 * q,
            "融资性现金流-净现金流占比": -550.0,
            "公告日期": ann,
        }]).write_parquet(r83_dir / f"cash_{key}.parquet")

    yjbb_calls: list[str] = []

    class FakeAkShare:
        @staticmethod
        def stock_yjbb_em(date):
            yjbb_calls.append(date)
            yr = int(date[:4])
            mo = int(date[4:6])
            q = (mo - 1) // 3 + 1
            ann = f"{yr + 1}-04-20" if q == 4 else f"{yr}-{({1: 4, 2: 8, 3: 10}[q]):02d}-25"
            return pd.DataFrame([{
                "股票代码": "600519",
                "每股收益": 4.5 * q,
                "营业总收入-营业总收入": 15000.0 * q,
                "营业总收入-同比增长": 18.0,
                "营业总收入-季度环比增长": 5.0,
                "净利润-净利润": 6000.0 * q,
                "净利润-同比增长": 15.0,
                "净利润-季度环比增长": 4.0,
                "每股净资产": 95.0 + q,
                "净资产收益率": 6.5 * q,
                "每股经营现金流量": 5.5 * q,
                "销售毛利率": 90.0,
                "最新公告日期": ann,
            }])

    monkeypatch.setattr(backfill_mod, "_akshare", lambda: FakeAkShare)
    monkeypatch.setattr(backfill_mod, "_call_akshare", lambda fn, **kw: fn(**kw))

    cache_dir = tmp_path / "cache"
    summary = backfill_mod.backfill_financials(data_dir, cache_dir=cache_dir, min_rows_per_period=1)
    assert len(yjbb_calls) == 16
    for tbl in backfill_mod.TABLE_ORDER:
        out = pl.read_parquet(data_dir / "financials" / tbl / "part.parquet")
        assert dict(out.schema) == backfill_mod.CANONICAL_SCHEMAS[tbl]
        assert out.height == 17  # 16 quarters (2017Q1..2020Q4) + 1 preserved 2021Q1
        preserved = out.filter(pl.col("period_end") >= "2021-03-31")
        assert preserved.equals(sentinel_2021[tbl], null_equal=True)
        assert summary["tables"][tbl]["preserved_2021_plus_exact"] is True

    # Verify metrics picked up debt_to_asset_ratio from r83 balance_sheet without extra network calls.
    metrics_2017 = pl.read_parquet(data_dir / "financials" / "metrics" / "part.parquet").filter(
        pl.col("period_end") == "2017-03-31"
    )
    assert metrics_2017["debt_to_asset_ratio"].to_list() == [20.0]

    # Verify load_fundamental_snapshot & attach_fundamental_factors across 2018-05 .. 2021-04.
    snapshot = load_fundamental_snapshot(data_dir)
    assert snapshot is not None
    assert snapshot.height == 17
    panel_days = [date(2018, 4, 19), date(2018, 4, 20), date(2018, 4, 23), date(2018, 5, 10), date(2020, 6, 15)]
    panel = pl.DataFrame({
        "symbol": ["600519.SH"] * len(panel_days),
        "date": panel_days,
        "open": [600.0] * len(panel_days),
        "high": [610.0] * len(panel_days),
        "low": [595.0] * len(panel_days),
        "close": [605.0] * len(panel_days),
        "raw_close": [605.0] * len(panel_days),
        "volume": [10000.0] * len(panel_days),
    })
    attached = attach_fundamental_factors(
        panel,
        snapshot,
        ["roe_latest", "pb_latest", "ocf_ni", "accrual", "asset_turnover_ttm"],
    ).sort("date")
    # 2017Q4 was announced on 2018-04-20 -> strictly gated until 2018-04-23 (T+1)!
    before_2017q4 = attached.filter(pl.col("date") <= date(2018, 4, 20))
    assert before_2017q4["ocf_ni"].to_list() == [None, None]
    after_2017q4 = attached.filter(pl.col("date") == date(2018, 4, 23))
    assert after_2017q4["roe_latest"].item() == 26.0
    assert after_2017q4["pb_latest"].item() is not None
    assert after_2017q4["ocf_ni"].item() is not None
    assert after_2017q4["accrual"].item() is not None
    # asset_turnover_ttm requires lag_4 total_assets (2017Q1 -> 2018Q1 announced 2018-04-25 -> active 2018-05-10)
    may_2018 = attached.filter(pl.col("date") == date(2018, 5, 10))
    assert may_2018["asset_turnover_ttm"].item() is not None

    # Re-run with cache_dir populated -> metrics hits cache with 0 AkShare calls!
    yjbb_calls.clear()
    summary_rerun = backfill_mod.backfill_financials(
        data_dir,
        r83_dir=r83_dir,
        cache_dir=cache_dir,
        force=True,
        min_rows_per_period=1,
    )
    assert yjbb_calls == []
    assert summary_rerun["tables"]["metrics"]["sources"] == {"cache": 16}


def test_backfill_2017_2020_akshare_fallback_and_retry_without_r83(tmp_path, monkeypatch):
    backfill_mod = _load_backfill_module()
    data_dir = tmp_path / "remote_data"
    calls: list[tuple[str, str]] = []
    flaky_attempts = {"count": 0}

    class FakeAkShare:
        @staticmethod
        def stock_zcfz_em(date):
            calls.append(("balance_sheet", date))
            return pd.DataFrame([{
                "股票代码": "000001",
                "资产-总资产": 10000.0,
                "负债-总负债": 8000.0,
                "公告日期": f"{int(date[:4]) + 1}-04-20",
            }])

        @staticmethod
        def stock_lrb_em(date):
            calls.append(("income", date))
            return pd.DataFrame([{
                "股票代码": "000001",
                "净利润": 500.0,
                "净利润同比": 10.0,
                "营业总收入": 2000.0,
                "营业利润": 600.0,
                "利润总额": 610.0,
                "公告日期": f"{int(date[:4]) + 1}-04-20",
            }])

        @staticmethod
        def stock_xjll_em(date):
            calls.append(("cash_flow", date))
            return pd.DataFrame([{
                "股票代码": "000001",
                "经营性现金流-现金流量净额": 700.0,
                "公告日期": f"{int(date[:4]) + 1}-04-20",
            }])

        @staticmethod
        def stock_yjbb_em(date):
            calls.append(("metrics", date))
            if date == "20170331" and flaky_attempts["count"] == 0:
                flaky_attempts["count"] += 1
                raise RuntimeError("simulated transient Eastmoney timeout")
            return pd.DataFrame([{
                "股票代码": "000001",
                "每股收益": 1.2,
                "营业总收入-营业总收入": 2000.0,
                "营业总收入-同比增长": 12.0,
                "净利润-净利润": 500.0,
                "净利润-同比增长": 10.0,
                "每股净资产": 15.0,
                "净资产收益率": 8.0,
                "销售毛利率": 30.0,
                "最新公告日期": f"{int(date[:4]) + 1}-04-20",
            }])

    monkeypatch.setattr(backfill_mod, "_akshare", lambda: FakeAkShare)
    monkeypatch.setattr(backfill_mod, "_call_akshare", lambda fn, **kw: fn(**kw))
    monkeypatch.setattr(backfill_mod.time, "sleep", lambda _: None)

    cache_dir = tmp_path / "remote_cache"
    summary = backfill_mod.backfill_financials(data_dir, cache_dir=cache_dir, min_rows_per_period=1)
    assert flaky_attempts["count"] == 1
    for tbl in backfill_mod.TABLE_ORDER:
        assert summary["tables"][tbl]["sources"] == {"akshare": 16}
        out = pl.read_parquet(data_dir / "financials" / tbl / "part.parquet")
        assert out.height == 16
        assert dict(out.schema) == backfill_mod.CANONICAL_SCHEMAS[tbl]

    # Computed fallback debt_to_asset_ratio = 8000 / 10000 * 100 = 80.0
    metrics_df = pl.read_parquet(data_dir / "financials" / "metrics" / "part.parquet")
    assert metrics_df["debt_to_asset_ratio"].to_list() == [80.0] * 16

    # Verify already-backfilled fast no-op path when threshold is satisfied.
    calls.clear()
    noop_summary = backfill_mod.backfill_financials(
        data_dir,
        cache_dir=cache_dir,
        force=False,
        min_rows_per_period=1,
    )
    assert calls == []
    for tbl in backfill_mod.TABLE_ORDER:
        assert noop_summary["tables"][tbl]["status"] == "already_backfilled_noop"


def test_backfill_noop_rejects_stale_cached_metrics_debt_ratio(tmp_path, monkeypatch):
    backfill_mod = _load_backfill_module()
    period = date(2020, 6, 30)
    monkeypatch.setattr(backfill_mod, "BACKFILL_PERIODS", (period,))
    monkeypatch.setattr(backfill_mod, "TABLE_ORDER", ("balance_sheet", "metrics"))
    data_dir = tmp_path / "cached_financials"
    balance_path = data_dir / "financials/balance_sheet/part.parquet"
    metrics_path = data_dir / "financials/metrics/part.parquet"
    balance_path.parent.mkdir(parents=True)
    metrics_path.parent.mkdir(parents=True)
    pl.DataFrame(
        [{
            "symbol": "600000.SH",
            "period_end": period.isoformat(),
            "announce_date": "2020-08-30",
            "debt_to_asset_ratio": 60.0,
            "total_assets": 5000.0,
            "total_liabilities": 3000.0,
        }]
    ).write_parquet(balance_path)
    pl.DataFrame(
        [{
            "symbol": "600000.SH",
            "period_end": period.isoformat(),
            "announce_date": "2020-08-25",
            "revenue": 100.0,
            # This cached value predates the balance disclosure and cannot be verified.
            "debt_to_asset_ratio": 60.0,
        }]
    ).write_parquet(metrics_path)

    with pytest.raises(RuntimeError, match="metrics 缓存中的负债率无法"):
        backfill_mod.backfill_financials(
            data_dir, cache_dir=None, force=False, min_rows_per_period=1,
        )

    # A no-op validation failure must leave the existing user data untouched.
    assert pl.read_parquet(metrics_path)["debt_to_asset_ratio"].item() == 60.0


def _quarterly_inputs(module, root, monkeypatch):
    from datetime import timedelta

    def load(table, period, **kwargs):
        raw = dict.fromkeys(module._FINANCIAL_REQUIRED_COLUMNS[table], 1.0)
        raw.update({"股票代码": "600000", "公告日期": (period + timedelta(days=22)).isoformat()})
        return pl.DataFrame([raw]), "fixture"

    monkeypatch.setattr(module, "_load_raw_period_frame", load)
    originals = {}
    for table in module.TABLE_ORDER:
        path = root / "financials" / table / "part.parquet"
        path.parent.mkdir(parents=True)
        pl.DataFrame([
            {"symbol": "600000.SH", "period_end": "2016-12-31", "announce_date": "2017-03-30"},
            {"symbol": "600000.SH", "period_end": "2017-03-31", "announce_date": "2017-04-04"},
            {"symbol": "600001.SH", "period_end": "2018-09-30", "announce_date": "2018-10-12"},
        ], schema=module.CANONICAL_SCHEMAS[table]).write_parquet(path)
        originals[path] = path.read_bytes()
    return originals, load


@pytest.mark.parametrize("problem", ["empty", "undated", "future", "low_coverage", "provider_error"])
def test_incomplete_last_table_leaves_every_financial_file_untouched(tmp_path, monkeypatch, problem):
    module = _load_backfill_module()
    originals, load = _quarterly_inputs(module, tmp_path, monkeypatch)

    def incomplete(table, period, **kwargs):
        frame, source = load(table, period, **kwargs)
        if table == "metrics" and period == date(2019, 6, 30):
            if problem == "provider_error":
                raise RuntimeError("provider unavailable")
            if problem == "empty":
                frame = frame.clear()
            if problem == "undated":
                frame = frame.with_columns(pl.lit(None).alias("公告日期"))
            if problem == "future":
                frame = frame.with_columns(pl.lit("2999-01-01").alias("公告日期"))
        elif problem == "low_coverage":
            frame = pl.concat([frame, frame.with_columns(pl.lit("600001").alias("股票代码"))])
        return frame, source

    monkeypatch.setattr(module, "_load_raw_period_frame", incomplete)
    with pytest.raises(RuntimeError, match=r"metrics.*2019-06-30|provider unavailable"):
        module.backfill_financials(tmp_path, min_rows_per_period=2 if problem == "low_coverage" else 1)
    assert {path: path.read_bytes() for path in originals} == originals


def test_backfill_keeps_out_of_range_missing_symbols_and_announcement_versions(tmp_path, monkeypatch):
    module = _load_backfill_module()
    originals, _ = _quarterly_inputs(module, tmp_path, monkeypatch)
    for _ in range(2):
        module.backfill_financials(tmp_path, min_rows_per_period=1, force=True)
        for path in originals:
            frame = pl.read_parquet(path)
            assert frame.height == 19
            assert frame.filter(pl.col("period_end") == "2017-03-31")["announce_date"].to_list() == [
                "2017-04-04", "2017-04-22",
            ]
            assert frame.filter(pl.col("symbol") == "600001.SH")["period_end"].item() == "2018-09-30"
            assert frame["period_end"].min() == "2016-12-31"


@pytest.mark.parametrize("ratio_column", [True, False])
def test_retained_balance_is_available_before_a_later_restatement(tmp_path, monkeypatch, ratio_column):
    module = _load_backfill_module()
    _, load = _quarterly_inputs(module, tmp_path, monkeypatch)
    path = tmp_path / "financials/balance_sheet/part.parquet"
    balance = pl.read_parquet(path).with_columns(
        pl.lit(100.0).alias("total_assets"), pl.lit(35.0).alias("total_liabilities"),
    )
    if not ratio_column:
        balance = balance.drop("debt_to_asset_ratio")
    balance.write_parquet(path)

    def between_disclosures(table, period, **kwargs):
        frame, source = load(table, period, **kwargs)
        if table == "metrics" and period == date(2017, 3, 31):
            frame = frame.with_columns(pl.lit("2017-04-15").alias("公告日期"))
        return frame, source

    monkeypatch.setattr(module, "_load_raw_period_frame", between_disclosures)
    module.backfill_financials(tmp_path, force=True, cache_dir=None, min_rows_per_period=1)
    metrics_path = tmp_path / "financials/metrics/part.parquet"
    first = pl.read_parquet(metrics_path)
    metrics_path.unlink()
    summary = module.backfill_financials(tmp_path, cache_dir=None, min_rows_per_period=1)
    assert summary["tables"]["balance_sheet"]["status"] == "already_backfilled_noop"
    for metrics in (first, pl.read_parquet(metrics_path)):
        assert metrics.filter(pl.col("announce_date") == "2017-04-15")["debt_to_asset_ratio"].item() == 35.0


@pytest.mark.parametrize("bad_day", ["NaT", "2017-04-31", "2999-01-01", "2017043", "2017-4-3"])
def test_invalid_backfill_disclosures_do_not_count_towards_coverage(tmp_path, bad_day):
    module = _load_backfill_module()
    path = tmp_path / "history.parquet"
    pl.DataFrame({
        "symbol": ["600000.SH"] * 16,
        "period_end": [p.isoformat() for p in module.BACKFILL_PERIODS],
        "announce_date": [bad_day, *(["2021-05-01"] * 15)],
        "net_income": [1.0] * 16,
    }).write_parquet(path)
    assert not module._already_backfilled_periods(path, min_rows_per_period=1)


@pytest.mark.parametrize("encoding", ["compact_period", "compact_announcement", "timestamp", "date", "integer"])
def test_backfill_compares_announcement_versions_by_calendar_day(tmp_path, monkeypatch, encoding):
    module = _load_backfill_module()
    originals, _ = _quarterly_inputs(module, tmp_path, monkeypatch)
    path = tmp_path / "financials/metrics/part.parquet"
    row = pl.read_parquet(path).slice(1, 1).with_columns(
        pl.lit("2017-04-22").alias("announce_date"), pl.lit(9.0).alias("roe"),
    )
    dates = pl.col("period_end", "announce_date")
    expression = {
        "compact_period": pl.col("period_end").str.replace_all("-", ""),
        "compact_announcement": pl.col("announce_date").str.replace_all("-", ""),
        "timestamp": pl.lit("2017-04-22T13:00:00+08:00").alias("announce_date"),
        "date": dates.str.to_date(),
        "integer": dates.str.replace_all("-", "").cast(pl.Int32),
    }[encoding]
    row.with_columns(expression).write_parquet(path)
    originals[path] = path.read_bytes()
    with pytest.raises(RuntimeError, match=r"metrics.*公告版本.*冲突"):
        module.backfill_financials(tmp_path, cache_dir=None, min_rows_per_period=1)
    assert {p: p.read_bytes() for p in originals} == originals


@pytest.mark.parametrize("encoding", ["compact", "integer", "date"])
def test_backfill_equivalent_legacy_days_are_idempotent(tmp_path, monkeypatch, encoding):
    module = _load_backfill_module()
    originals, _ = _quarterly_inputs(module, tmp_path, monkeypatch)
    module.backfill_financials(tmp_path, min_rows_per_period=1)
    for path in originals:
        dates = pl.col("period_end", "announce_date")
        compact = dates.str.replace_all("-", "")
        expr = {"compact": compact, "integer": compact.cast(pl.Int32), "date": dates.str.to_date()}[encoding]
        pl.read_parquet(path).with_columns(expr).write_parquet(path)
    paths = {p: p.read_bytes() for p in originals}
    summary = module.backfill_financials(tmp_path, min_rows_per_period=1)
    assert all(t["status"] == "already_backfilled_noop" for t in summary["tables"].values())
    assert all(t["rows_2017_2020"] == 18 for t in summary["tables"].values())
    assert {p: p.read_bytes() for p in originals} == paths
    # 只有重建指标表时仍须用旧日期格式的资产负债表，且不修改原表。
    metrics = tmp_path / "financials/metrics/part.parquet"
    metrics.unlink()
    module.backfill_financials(tmp_path, min_rows_per_period=1)
    assert pl.read_parquet(metrics)["debt_to_asset_ratio"].drop_nulls().to_list() == [100.0] * 16
    module.backfill_financials(tmp_path, min_rows_per_period=1, force=True)
    for p in originals:
        assert pl.read_parquet(p).height == (16 if p == metrics else 19)


def test_backfill_does_not_skip_conflicting_complete_history(tmp_path, monkeypatch):
    module = _load_backfill_module()
    originals, _ = _quarterly_inputs(module, tmp_path, monkeypatch)
    module.backfill_financials(tmp_path, min_rows_per_period=1)
    path = tmp_path / "financials/metrics/part.parquet"
    rows = pl.read_parquet(path)
    row = rows.filter(pl.col("announce_date") == "2017-04-22").with_columns(
        pl.lit("20170422").alias("announce_date"), pl.lit(9.0).alias("roe"),
    )
    pl.concat([rows, row]).write_parquet(path)
    before = {p: p.read_bytes() for p in originals}
    with pytest.raises(RuntimeError, match=r"metrics.*公告版本.*冲突"):
        module.backfill_financials(tmp_path, min_rows_per_period=1)
    assert {p: p.read_bytes() for p in originals} == before


@pytest.mark.parametrize("key, alias", [("symbol", "code"), ("period_end", "report_date"), ("announce_date", "ann_date")])
def test_backfill_never_shadows_unrecognized_legacy_keys(tmp_path, monkeypatch, key, alias):
    module = _load_backfill_module()
    originals, _ = _quarterly_inputs(module, tmp_path, monkeypatch)
    path = tmp_path / "financials/metrics/part.parquet"
    pl.read_parquet(path).rename({key: alias}).write_parquet(path)
    originals[path] = path.read_bytes()
    monkeypatch.setattr(module, "_load_raw_period_frame", lambda *a, **kw: pytest.fail("应先检查原表主键"))
    with pytest.raises(ValueError, match=f"metrics.*{key}"):
        module.backfill_financials(tmp_path, force=True, min_rows_per_period=1)
    assert {p: p.read_bytes() for p in originals} == originals


def test_backfill_grows_legacy_schema_without_losing_original_values(tmp_path, monkeypatch):
    module = _load_backfill_module()
    _quarterly_inputs(module, tmp_path, monkeypatch)
    path = tmp_path / "financials/metrics/part.parquet"
    before = pl.DataFrame({
        "symbol": ["600000.SH"], "period_end": ["20211231"], "announce_date": ["20220422"],
        "other_value": [2**60 + 1], "bps": [None],
    })
    before.write_parquet(path)
    summary = module.backfill_financials(tmp_path, min_rows_per_period=1)
    assert summary["tables"]["metrics"]["rows_2021_plus"] == 1
    after = pl.read_parquet(path)
    assert set(module.CANONICAL_SCHEMAS["metrics"]) <= set(after.columns)
    assert after.filter(pl.col("period_end") == "20211231").select(before.columns).to_dicts() == before.to_dicts()
    assert after["roe"].drop_nulls().to_list() == after["bps"].drop_nulls().to_list() == [1.0] * 16


@pytest.mark.parametrize("table_name", ["metrics", "income", "balance_sheet", "cash_flow"])
def test_backfill_requires_actual_report_values_for_coverage(tmp_path, monkeypatch, table_name):
    module = _load_backfill_module()
    originals, load = _quarterly_inputs(module, tmp_path, monkeypatch)

    def empty_report(table, period, **kwargs):
        frame, source = load(table, period, **kwargs)
        if table == table_name and period == date(2020, 12, 31):
            frame = frame.with_columns(pl.lit(None).alias(c) for c in module._FINANCIAL_REQUIRED_COLUMNS[table])
        return frame, source

    monkeypatch.setattr(module, "_load_raw_period_frame", empty_report)
    with pytest.raises(RuntimeError, match=f"{table_name}.*2020-12-31"):
        module.backfill_financials(tmp_path, min_rows_per_period=1)
    assert {p: p.read_bytes() for p in originals} == originals
    path = tmp_path / "financials" / table_name / "part.parquet"
    # 日期齐全、正文全空的存量表同样不能用作跳过依据。
    pl.DataFrame([{
        "symbol": "600000.SH", "period_end": p.isoformat(), "announce_date": "2021-05-01",
    } for p in module.BACKFILL_PERIODS], schema=module.CANONICAL_SCHEMAS[table_name]).write_parquet(path)
    assert not module._already_backfilled_periods(path, min_rows_per_period=1)


def test_backfill_refuses_to_publish_numeric_amounts_as_text(tmp_path, monkeypatch):
    module = _load_backfill_module()
    originals, _ = _quarterly_inputs(module, tmp_path, monkeypatch)
    path = tmp_path / "financials/income/part.parquet"
    pl.read_parquet(path).cast({"net_income": pl.String}).write_parquet(path)
    originals[path] = path.read_bytes()
    with pytest.raises(ValueError, match=r"income.*net_income"):
        module.backfill_financials(tmp_path, cache_dir=None, min_rows_per_period=1)
    assert {p: p.read_bytes() for p in originals} == originals


def test_lossy_backfill_cast_does_not_truncate_financial_values(tmp_path, monkeypatch):
    module = _load_backfill_module()
    originals, load = _quarterly_inputs(module, tmp_path, monkeypatch)
    path = tmp_path / "financials/income/part.parquet"
    pl.read_parquet(path).cast({"net_income": pl.Int64}).write_parquet(path)
    originals[path] = path.read_bytes()

    def fractional(table, period, **kwargs):
        frame, source = load(table, period, **kwargs)
        if table == "income":
            frame = frame.with_columns(pl.lit(1.5).alias("净利润"))
        return frame, source

    monkeypatch.setattr(module, "_load_raw_period_frame", fractional)
    with pytest.raises(RuntimeError, match=r"income.*精度"):
        module.backfill_financials(tmp_path, cache_dir=None, min_rows_per_period=1)
    assert {path: path.read_bytes() for path in originals} == originals


def test_late_publication_failure_restores_all_backfill_targets(tmp_path, monkeypatch):
    module = _load_backfill_module()
    originals, _ = _quarterly_inputs(module, tmp_path, monkeypatch)
    replace = Path.replace

    def fail_last(self, target):
        if target == tmp_path / "financials" / "metrics" / "part.parquet":
            raise OSError("publication error")
        return replace(self, target)

    monkeypatch.setattr(Path, "replace", fail_last)
    with pytest.raises(OSError, match="publication error"):
        module.backfill_financials(tmp_path, min_rows_per_period=1)
    assert {path: path.read_bytes() for path in originals} == originals


def test_backfill_does_not_replace_a_concurrent_sync(tmp_path, monkeypatch):
    module = _load_backfill_module()
    originals, load = _quarterly_inputs(module, tmp_path, monkeypatch)
    first = next(iter(originals))

    def concurrent(table, period, **kwargs):
        if table == "metrics" and period == date(2020, 12, 31):
            pl.read_parquet(first).head(1).write_parquet(first)
            originals[first] = first.read_bytes()
        return load(table, period, **kwargs)

    monkeypatch.setattr(module, "_load_raw_period_frame", concurrent)
    with pytest.raises(RuntimeError, match="变更"):
        module.backfill_financials(tmp_path, min_rows_per_period=1)
    assert {path: path.read_bytes() for path in originals} == originals


def test_backfill_registration_protects_staged_tables_against_clear(tmp_path, monkeypatch):
    from app.factor_research.locking import FileLock
    from app.services.financial_sync import FinancialTaskBusyError, financial_task

    module = _load_backfill_module()

    def prepare(root, stage, *_args):
        (stage / "metrics").write_bytes(b"staged")
        with FileLock(root / "financials/.write.lock"):
            pass
        with pytest.raises(FinancialTaskBusyError, match="回填"), financial_task(root, clearing=True):
            pytest.fail("清空不应删除准备中的回填结果")
        assert (stage / "metrics").exists()
        raise RuntimeError("prepare failed")

    monkeypatch.setattr(module, "_prepare_tables", prepare)
    with pytest.raises(RuntimeError, match="prepare failed"):
        module.backfill_financials(tmp_path, cache_dir=None)
    with financial_task(tmp_path, clearing=True), pytest.raises(FinancialTaskBusyError, match="清空"):
        module.backfill_financials(tmp_path, cache_dir=None)


@pytest.mark.parametrize("balance_date", [None, "2026-09-01"])
def test_financial_metrics_never_include_undisclosed_debt(monkeypatch, balance_date):
    provider = _module()

    class Fake:
        @staticmethod
        def stock_yjbb_em(**kwargs):
            row = dict.fromkeys(provider._FINANCIAL_REQUIRED_COLUMNS["metrics"], 1.0)
            return pl.DataFrame([{**row, "股票代码": "600000", "最新公告日期": d} for d in ("2026-07-14", "2026-08-15")])

        @staticmethod
        def stock_zcfz_em(**kwargs):
            return pl.DataFrame([{"股票代码": "600000", "资产-总资产": 100, "负债-总负债": 25, "公告日期": balance_date}])

    monkeypatch.setattr(provider, "_akshare", lambda: Fake)
    monkeypatch.setattr(provider, "_today_cn", lambda: date(2026, 9, 30))
    result = provider.AkShareProvider().get_financials("metrics", ["600000.SH"], latest_only=True)
    assert result["debt_to_asset_ratio"].to_list() == [None, None]
    assert result["announce_date"].to_list() == ["2026-07-14", "2026-08-15"]
    assert result.schema["net_income"] == pl.Float64


def test_withdrawn_debt_ratio_does_not_reuse_an_older_version(monkeypatch):
    provider = _module()
    metrics = dict.fromkeys(provider._FINANCIAL_REQUIRED_COLUMNS["metrics"], 1.0)
    raw_metrics = pl.DataFrame([
        {**metrics, "股票代码": "600000", "公告日期": day}
        for day in ("2026-07-15", "2026-08-25")
    ])
    raw_balance = pl.DataFrame([
        {"股票代码": "600000", "公告日期": "2026-08-15", "资产-总资产": None, "负债-总负债": None},
        {"股票代码": "600000", "公告日期": "2026-07-01", "资产-总资产": 100, "负债-总负债": 35},
    ])

    class Fake:
        stock_yjbb_em = staticmethod(lambda **kw: raw_metrics)
        stock_zcfz_em = staticmethod(lambda **kw: raw_balance)

    monkeypatch.setattr(provider, "_akshare", lambda: Fake)
    monkeypatch.setattr(provider, "_today_cn", lambda: date(2026, 9, 30))
    actual = provider.AkShareProvider().get_financials("metrics", ["600000.SH"], latest_only=True)
    assert actual["debt_to_asset_ratio"].to_list() == [35.0, None]
    backfill = _load_backfill_module()
    kwargs = {"allowed_symbols": None, "strict_symbol_set": False}
    period = date(2026, 6, 30)
    balance = backfill._normalize_period_frame(raw_balance, "balance_sheet", period, **kwargs)
    lookup = backfill._debt_ratios_by_period(balance)[period.isoformat()]
    history = backfill._normalize_period_frame(
        raw_metrics, "metrics", period, debt_ratio_lookup=lookup, **kwargs,
    )
    assert history["debt_to_asset_ratio"].to_list() == [35.0, None]


def test_annual_and_first_quarter_are_both_fetched_after_joint_deadline(monkeypatch):
    provider = _module()
    assert provider._latest_closed_report_period(date(2026, 1, 2)) == date(2025, 9, 30)
    assert provider._latest_closed_report_period(date(2026, 4, 30)) == date(2025, 9, 30)
    monkeypatch.setattr(provider, "_today_cn", lambda: date(2026, 5, 1))

    class Fake:
        @staticmethod
        def stock_xjll_em(**kwargs):
            return pl.DataFrame([{"股票代码": "600000", "经营性现金流-现金流量净额": 14, "公告日期": "2026-04-20"}])

    monkeypatch.setattr(provider, "_akshare", lambda: Fake)
    result = provider.AkShareProvider().get_financials("cash_flow", ["600000.SH"], latest_only=True)
    assert result["period_end"].to_list() == ["2025-12-31", "2026-03-31"]


@pytest.mark.parametrize("missing", ["metrics", "balance_sheet"])
def test_missing_market_quarter_cannot_publish_a_partial_financial_history(monkeypatch, missing):
    provider = _module()
    monkeypatch.setattr(provider, "_today_cn", lambda: date(2026, 5, 1))

    def response(table, quarter):
        if table == missing and quarter == "20260331":
            return pl.DataFrame()
        fields = dict.fromkeys(provider._FINANCIAL_REQUIRED_COLUMNS[table], 1.0)
        return pl.DataFrame([{**fields, "股票代码": "600000", "公告日期": "2026-04-20"}])

    class Fake:
        stock_yjbb_em = staticmethod(lambda date: response("metrics", date))
        stock_zcfz_em = staticmethod(lambda date: response("balance_sheet", date))

    monkeypatch.setattr(provider, "_akshare", lambda: Fake)
    source = provider.AkShareProvider()
    with pytest.raises(provider.AkShareProviderError, match=f"{missing} 2026-03-31"):
        source.get_financials("metrics", ["600000.SH"], latest_only=True)
    # A valid whole-market response with no reports for the requested symbol is legitimate.
    missing = None
    assert source.get_financials("metrics", ["600001.SH"], latest_only=True).is_empty()


def test_reject_same_day_debt_ratio_conflict_even_if_one_value_is_missing():
    provider = _module()
    disclosed = {
        "symbol": "600000.SH", "period_end": "2024-03-31", "announce_date": "2024-04-20",
        "debt_to_asset_ratio": 30.0,
    }
    lookup = {}
    provider._remember_debt_ratio(lookup, disclosed)
    with pytest.raises(provider.AkShareProviderError, match="版本冲突"):
        provider._remember_debt_ratio(lookup, {**disclosed, "debt_to_asset_ratio": None})
