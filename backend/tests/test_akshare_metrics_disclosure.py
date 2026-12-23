import pandas as pd

from app.plugins.akshare.provider import (
    _debt_ratio_as_of,
    _DebtRatios,
    _record_balance_ratio,
)


def _balance(symbol="600000.SH", announce_date="2024-04-30", **values):
    return {
        "symbol": symbol,
        "period_end": "2023-12-31",
        "announce_date": announce_date,
        "debt_to_asset_ratio": values.get("ratio"),
        "total_assets": values.get("assets"),
        "total_liabilities": values.get("liabilities"),
    }


def _metrics(symbol="600000.SH", announce_date="2024-05-01"):
    return {
        "symbol": symbol,
        "period_end": "2023-12-31",
        "announce_date": announce_date,
    }


def test_metrics_use_only_disclosures_available_as_of_their_announcement():
    lookup: _DebtRatios = {}
    _record_balance_ratio(lookup, _balance(announce_date="2024-04-30", ratio=40.0))
    _record_balance_ratio(lookup, _balance(announce_date="2024-05-02", ratio=45.0))

    assert _debt_ratio_as_of(lookup, _metrics(announce_date="2024-04-30")) == 40.0
    assert _debt_ratio_as_of(lookup, _metrics(announce_date="2024-05-02")) == 45.0
    assert _debt_ratio_as_of(lookup, _metrics(announce_date="2024-05-01")) == 40.0


def test_unknown_dates_never_overwrite_and_cross_stock_versions_do_not_mix():
    lookup: _DebtRatios = {}
    _record_balance_ratio(lookup, _balance(announce_date="2024-04-30", ratio=20.0))
    _record_balance_ratio(lookup, _balance(announce_date=None, ratio=99.0))
    _record_balance_ratio(lookup, _balance(symbol="600001.SH", ratio=30.0))

    assert _debt_ratio_as_of(lookup, _metrics()) == 20.0
    assert _debt_ratio_as_of(lookup, _metrics(symbol="600001.SH")) == 30.0


def test_ratio_can_be_computed_from_assets_and_liabilities():
    lookup: _DebtRatios = {}
    _record_balance_ratio(lookup, _balance(ratio=None, assets=200.0, liabilities=50.0))

    assert _debt_ratio_as_of(lookup, _metrics()) == 25.0


def test_announcement_on_or_before_period_end_is_rejected():
    lookup: _DebtRatios = {}
    _record_balance_ratio(lookup, _balance(announce_date="2023-12-31", ratio=10.0))
    _record_balance_ratio(lookup, _balance(announce_date="2023-12-30", ratio=11.0))

    assert lookup == {}


def test_missing_metrics_date_does_not_accept_a_ratio():
    lookup: _DebtRatios = {}
    _record_balance_ratio(lookup, _balance(ratio=40))
    assert _debt_ratio_as_of(lookup, _metrics(announce_date=pd.NaT)) is None
