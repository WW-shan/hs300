"""纸面撮合边界使用临时价格/账户数据验证，不接行情或真实账户。"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta

import polars as pl
import pytest

from app.market_time import CN_TZ
from app.strategy import paper

SYM = "600519.SH"
DAY = date(2026, 9, 24)


@pytest.fixture
def clock(monkeypatch):
    monkeypatch.setattr(paper, "cn_today", lambda: DAY)
    monkeypatch.setattr(paper, "cn_now", lambda: datetime.combine(DAY, time(8), tzinfo=CN_TZ))


def _closes(tmp_path, rows):
    path = tmp_path / "kline_daily" / "guards.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(
        {"symbol": [SYM] * len(rows), "date": [r[0] for r in rows],
         "open": [r[1] for r in rows], "close": [r[1] for r in rows]},
        schema={"symbol": pl.String, "date": pl.Date, "open": pl.Float64, "close": pl.Float64},
    ).write_parquet(path)


@pytest.mark.parametrize("previous,expected", [
    (3.05, (3.36, 2.75)), (3.75, (4.13, 3.38)),
    (4.55, (5.01, 4.10)), (4.85, (5.34, 4.37)), (5.05, (5.56, 4.55)),
])
def test_stock_limits_use_exchange_half_up(previous, expected):
    assert paper.limit_prices(previous, SYM, "stock") == expected


def test_rounded_limit_down_sell_cannot_fill(tmp_path, monkeypatch, clock):
    _closes(tmp_path, [(DAY - timedelta(days=1), 5.05)])
    paper.create_account(tmp_path, 100_000)
    paper.create_order(tmp_path, SYM, "buy", qty=100, ref_price=5.05)
    assert len(paper.evaluate_intraday(tmp_path, {SYM: 5.05})) == 1
    monkeypatch.setattr(paper, "cn_today", lambda: DAY + timedelta(days=1))
    paper.rebuild_positions(tmp_path)
    sell, err = paper.create_order(tmp_path, SYM, "sell", qty=100)
    assert err is None
    cash = paper.get_account(tmp_path)["cash"]
    assert paper.evaluate_intraday(tmp_path, {SYM: 4.55}) == []
    assert "跌停 4.55" in paper.get_order(tmp_path, sell["id"])["reason"]
    assert paper.get_account(tmp_path)["cash"] == cash
    assert paper.load_positions(tmp_path)[SYM]["qty"] == 100


@pytest.mark.parametrize("field,value", [
    ("initial_cash", float("nan")), ("initial_cash", float("inf")),
    ("initial_cash", True), ("initial_cash", "1000"),
    ("commission_pct", -0.001), ("commission_pct", 0.02),
    ("stamp_tax_pct", 0.06), ("slippage_bps", -1), ("slippage_bps", 201),
    ("commission_pct", float("nan")), ("stamp_tax_pct", float("inf")),
    ("slippage_bps", True), ("commission_pct", "0.001"),
])
def test_invalid_account_numbers_leave_no_files(tmp_path, field, value):
    args = {"initial_cash": 100_000, field: value}
    with pytest.raises(ValueError):
        paper.create_account(tmp_path, **args)
    assert list(tmp_path.rglob("*")) == []


def test_existing_account_creation_is_idempotent_even_with_unused_invalid_values(tmp_path):
    expected = paper.create_account(tmp_path, 100_000)
    assert paper.create_account(tmp_path, float("nan"), commission_pct=-1) == expected


@pytest.mark.parametrize("commission,stamp,slippage", [(0, 0, 0), (0.01, 0.05, 200)])
def test_account_fee_boundaries_are_valid(tmp_path, commission, stamp, slippage):
    acc = paper.create_account(
        tmp_path, 100_000, commission_pct=commission, stamp_tax_pct=stamp, slippage_bps=slippage,
    )
    assert (acc["commission_pct"], acc["stamp_tax_pct"], acc["slippage_bps"]) == (commission, stamp, slippage)


@pytest.mark.parametrize("value", [True, "0.001", float("nan"), float("inf"), -1])
def test_settings_reject_invalid_numbers_without_partial_update(tmp_path, value):
    original = paper.create_account(tmp_path, 100_000)
    with pytest.raises(ValueError):
        paper.update_settings(tmp_path, queue_limit_orders=True, slippage_bps=10, commission_pct=value)
    assert paper.get_account(tmp_path) == original


@pytest.mark.parametrize("raw", [None, 0.0, -1.0, float("nan"), float("inf")])
def test_invalid_snapshot_does_not_change_cash_or_positions(tmp_path, clock, raw):
    _closes(tmp_path, [(DAY - timedelta(days=1), 10.0)])
    original = paper.create_account(tmp_path, 100_000)
    order, _ = paper.create_order(tmp_path, SYM, "buy", qty=100, ref_price=10)
    assert paper.evaluate_intraday(tmp_path, {SYM: raw}) == []
    got = paper.get_order(tmp_path, order["id"])
    assert got["status"] == "pending" and "价格" in got["reason"]
    assert paper.get_account(tmp_path)["cash"] == original["cash"]
    assert paper.load_fills(tmp_path) == []
    assert paper.load_positions(tmp_path) == {}


@pytest.mark.parametrize("field,stamp", [
    ("created_at", ""), ("created_at", None), ("created_at", "broken"),
    ("queued_at", ""), ("queued_at", None), ("queued_at", "broken"),
])
def test_invalid_order_timestamp_blocks_intraday(tmp_path, clock, field, stamp):
    _closes(tmp_path, [(DAY - timedelta(days=1), 10.0)])
    paper.create_account(tmp_path, 100_000)
    order, _ = paper.create_order(tmp_path, SYM, "buy", qty=100, ref_price=10)
    order[field] = stamp
    paper.save_order(tmp_path, order)

    assert paper.evaluate_intraday(tmp_path, {SYM: 10.0}) == []
    got = paper.get_order(tmp_path, order["id"])
    assert got["status"] == "pending" and got["postponed"] == 0
    assert "时间" in got["reason"]
    assert paper.get_account(tmp_path)["cash"] == 100_000
    assert paper.load_fills(tmp_path) == [] and paper.load_positions(tmp_path) == {}


@pytest.mark.parametrize("field", ["created_at", "queued_at"])
@pytest.mark.parametrize("delay", [timedelta(hours=1), timedelta(days=1)])
def test_future_order_timestamp_waits_for_intraday_clock(tmp_path, monkeypatch, clock, field, delay):
    _closes(tmp_path, [(DAY - timedelta(days=1), 10.0)])
    paper.create_account(tmp_path, 100_000)
    order, _ = paper.create_order(tmp_path, SYM, "buy", qty=100, ref_price=10)
    placed_at = paper.cn_now() + delay
    order[field] = placed_at.isoformat()
    if field == "created_at":
        order["queued_at"] = paper.cn_now().isoformat()
    paper.save_order(tmp_path, order)

    assert paper.evaluate_intraday(tmp_path, {SYM: 10.0}) == []
    got = paper.get_order(tmp_path, order["id"])
    assert got["status"] == "pending" and got["postponed"] == 0
    assert "时间" in got["reason"]
    assert paper.get_account(tmp_path)["cash"] == 100_000
    assert paper.load_fills(tmp_path) == [] and paper.load_positions(tmp_path) == {}

    monkeypatch.setattr(paper, "cn_now", lambda: placed_at)
    monkeypatch.setattr(paper, "cn_today", lambda: placed_at.date())
    assert len(paper.evaluate_intraday(tmp_path, {SYM: 10.0})) == 1


@pytest.mark.parametrize("stamp", ["2026-09-24T08:00:00", "2026-09-24T00:00:00+00:00"])
def test_intraday_timestamp_accepts_beijing_naive_and_aware_time(tmp_path, clock, stamp):
    _closes(tmp_path, [(DAY - timedelta(days=1), 10.0)])
    paper.create_account(tmp_path, 100_000)
    order, _ = paper.create_order(tmp_path, SYM, "buy", qty=100, ref_price=10)
    order["created_at"] = stamp
    paper.save_order(tmp_path, order)

    assert len(paper.evaluate_intraday(tmp_path, {SYM: 10.0})) == 1


@pytest.mark.parametrize("case", [
    "missing", "null", "future", "stale", "invalid", "suspended", "bad_volume", "duplicate",
])
def test_market_order_requires_fresh_per_symbol_quote_when_timestamps_supplied(tmp_path, monkeypatch, clock, case):
    _closes(tmp_path, [(DAY - timedelta(days=1), 10.0)])
    paper.create_account(tmp_path, 100_000)
    order, _ = paper.create_order(tmp_path, SYM, "buy", qty=100, ref_price=10)
    now = datetime.combine(DAY, time(10), CN_TZ)
    monkeypatch.setattr(paper, "cn_now", lambda: now)
    ms = int(now.timestamp() * 1000)
    stamp = {"null": None, "future": ms + 1, "stale": ms - 90_001, "invalid": "bad"}.get(case, ms)
    times = {} if case == "missing" else {SYM: stamp}
    volume = {"suspended": 0.0, "bad_volume": float("nan")}.get(case, 10.0)
    bars = pl.DataFrame({"symbol": [SYM], "quote_ts": [ms], "volume": [volume]})
    if case == "duplicate":
        bars = pl.concat([bars, bars.with_columns(pl.lit(0.0).alias("volume"))])
    assert not paper.evaluate_intraday(tmp_path, {SYM: 10.0}, quote_times=times, stock_bars=bars)
    assert paper.get_order(tmp_path, order["id"])["status"] == "pending"
    assert paper.get_account(tmp_path)["cash"] == 100_000
    assert not paper.load_fills(tmp_path)
    # 90 秒边界仍可交易，旧快照的停牌标记不能否决新一轮行情。
    stale_bars = bars.with_columns(pl.lit(ms - 90_001).alias("quote_ts"))
    assert paper.evaluate_intraday(tmp_path, {SYM: 10.0}, quote_times={SYM: ms - 90_000}, stock_bars=stale_bars)


def test_pending_order_priority_compares_instants_in_beijing(tmp_path, clock, monkeypatch):
    _closes(tmp_path, [(DAY - timedelta(days=1), 10.0)])
    paper.create_account(tmp_path, 1050)
    first, _ = paper.create_order(tmp_path, SYM, "buy", qty=100, ref_price=10)
    second, _ = paper.create_order(tmp_path, SYM, "buy", qty=100, ref_price=10)
    first["created_at"] = "2026-09-24T09:29:00"
    second["created_at"] = "2026-09-24T01:30:00+00:00"
    for order in (first, second):
        paper.save_order(tmp_path, order)
    monkeypatch.setattr(paper, "cn_now", lambda: datetime.combine(DAY, time(10), CN_TZ))
    assert len(paper.evaluate_intraday(tmp_path, {SYM: 10.0})) == 1
    assert paper.load_fills(tmp_path)[0]["order_id"] == first["id"]


@pytest.mark.parametrize("case", ["preclose", "wrong_day", "closed", "suspended", "bad_volume"])
def test_latest_unconfirmed_bar_blocks_reference_without_reusing_older_price(tmp_path, clock, monkeypatch, case):
    previous = DAY - timedelta(days=1)
    if case == "closed":
        monkeypatch.setattr(paper, "announced_weekday_closures", lambda: {previous})
    quote = datetime.combine(previous, time(15), CN_TZ)
    stamp = {"preclose": quote - timedelta(seconds=1), "wrong_day": quote - timedelta(days=1)}.get(case, quote)
    volume = {"suspended": 0.0, "bad_volume": float("nan")}.get(case, 100.0)
    path = tmp_path / "kline_daily" / "guards.parquet"
    path.parent.mkdir()
    pl.DataFrame({
        "symbol": [SYM, SYM], "date": [previous - timedelta(days=1), previous],
        "open": [10.0, 11.0], "close": [10.0, 11.0], "volume": [100.0, volume],
        "quote_ts": [None, int(stamp.timestamp() * 1000)],
    }).write_parquet(path)
    assert paper.read_daily_bar(tmp_path, SYM, "stock", previous.isoformat()) is None
    assert paper._prev_close(tmp_path, SYM, "stock", DAY.isoformat()) is None
    paper.create_account(tmp_path, 100_000)
    order, _ = paper.create_order(tmp_path, SYM, "buy", qty=100, ref_price=10)
    assert not paper.evaluate_intraday(tmp_path, {SYM: 10.0})
    assert paper.get_order(tmp_path, order["id"])["status"] == "pending"
    assert paper.evaluate_intraday(tmp_path, {SYM: 10.0}, reference_prices={SYM: 10.0})


@pytest.mark.parametrize("previous", [None, 0.0, -1.0, float("nan"), float("inf")])
def test_invalid_latest_reference_blocks_until_reference_is_available(tmp_path, clock, previous):
    if previous is not None:
        _closes(tmp_path, [(DAY - timedelta(days=2), 10.0), (DAY - timedelta(days=1), previous)])
    original = paper.create_account(tmp_path, 100_000)
    order, _ = paper.create_order(tmp_path, SYM, "buy", qty=100, ref_price=10)
    assert paper.evaluate_intraday(tmp_path, {SYM: 10.0}) == []
    got = paper.get_order(tmp_path, order["id"])
    assert got["status"] == "pending" and "参考" in got["reason"]
    assert paper.get_account(tmp_path)["cash"] == original["cash"]
    assert paper.load_fills(tmp_path) == []
    _closes(tmp_path, [(DAY - timedelta(days=1), 10.0)])
    assert len(paper.evaluate_intraday(tmp_path, {SYM: 10.0})) == 1


@pytest.mark.parametrize("raw", [None, 0.0, -1.0, float("nan"), float("inf")])
def test_invalid_daily_price_cannot_settle(tmp_path, clock, raw):
    _closes(tmp_path, [(DAY - timedelta(days=1), 10.0), (DAY, raw)])
    paper.create_account(tmp_path, 100_000)
    order, _ = paper.create_order(tmp_path, SYM, "buy", qty=100, order_type="next_open", ref_price=10)
    assert paper.settle_day(tmp_path, DAY.isoformat())["filled"] == 0
    assert paper.get_order(tmp_path, order["id"])["status"] == "pending"
    assert paper.get_account(tmp_path)["cash"] == 100_000
    assert paper.load_fills(tmp_path) == []


@pytest.mark.parametrize("as_of,raw,expected", [
    (DAY, 10.0, "filled"), (DAY, 11.0, "expired"),
    (DAY - timedelta(days=1), 10.0, "pending"), (None, 10.0, "pending"),
])
def test_only_dated_current_authoritative_limits_replace_missing_reference(tmp_path, clock, as_of, raw, expected):
    path = tmp_path / "instruments" / "instruments.parquet"
    path.parent.mkdir()
    pl.DataFrame(
        {"symbol": [SYM], "as_of": [as_of], "limit_up": [11.0], "limit_down": [9.0]},
        schema={"symbol": pl.String, "as_of": pl.Date, "limit_up": pl.Float64, "limit_down": pl.Float64},
    ).write_parquet(path)
    paper.create_account(tmp_path, 100_000)
    order, _ = paper.create_order(tmp_path, SYM, "buy", qty=100, ref_price=10)
    events = paper.evaluate_intraday(tmp_path, {SYM: raw})
    assert len(events) == (1 if expected == "filled" else 0)
    assert paper.get_order(tmp_path, order["id"])["status"] == expected


@pytest.mark.parametrize("as_of,listing,up,previous,expected", [
    (DAY, DAY, 100_000.0, None, "filled"),
    (DAY, DAY - timedelta(days=1), None, 10.0, "filled"),
    (DAY - timedelta(days=1), DAY - timedelta(days=1), None, 10.0, "filled"),
    (DAY, None, 100_000.0, None, "filled"),
    (DAY - timedelta(days=1), date(2020, 1, 2), 100_000.0, 10.0, "expired"),
    (DAY + timedelta(days=1), DAY, 100_000.0, 10.0, "expired"),
    (DAY, None, None, None, "pending"),
    (DAY, DAY + timedelta(days=1), None, None, "pending"),
])
def test_no_limit_authority_is_distinct_from_unknown_reference(
    tmp_path, clock, as_of, listing, up, previous, expected,
):
    if previous is not None:
        _closes(tmp_path, [(DAY - timedelta(days=1), previous)])
    path = tmp_path / "instruments" / "instruments.parquet"
    path.parent.mkdir()
    pl.DataFrame(
        {"symbol": [SYM], "as_of": [as_of], "listing_date": [listing],
         "limit_up": [up], "limit_down": [0.0 if up else None]},
        schema={"symbol": pl.String, "as_of": pl.Date, "listing_date": pl.Date,
                "limit_up": pl.Float64, "limit_down": pl.Float64},
    ).write_parquet(path)
    paper.create_account(tmp_path, 100_000, slippage_bps=0)
    order, error = paper.create_order(tmp_path, SYM, "buy", qty=100, ref_price=15)
    assert error is None
    events = paper.evaluate_intraday(tmp_path, {SYM: 15.0})
    assert len(events) == (1 if expected == "filled" else 0)
    assert paper.get_order(tmp_path, order["id"])["status"] == expected


def test_stock_ipo_metadata_does_not_remove_etf_limits(tmp_path, clock):
    path = tmp_path / "instruments_etf" / "part.parquet"
    path.parent.mkdir()
    pl.DataFrame({"symbol": [SYM], "as_of": [DAY], "listing_date": [DAY],
                  "limit_up": [100_000.0], "limit_down": [0.0]}).write_parquet(path)
    raw = tmp_path / "kline_etf_daily" / "part.parquet"
    raw.parent.mkdir()
    pl.DataFrame({"symbol": [SYM], "date": [DAY - timedelta(days=1)],
                  "open": [2.123], "close": [2.123]}).write_parquet(raw)
    assert paper._execution_limit_prices(tmp_path, SYM, "etf", DAY.isoformat()) == (2.335, 1.911)


def test_current_authoritative_limits_override_listing_date_approximation(tmp_path, clock):
    _closes(tmp_path, [(DAY - timedelta(days=1), 10.0)])
    path = tmp_path / "instruments" / "part.parquet"
    path.parent.mkdir()
    pl.DataFrame({
        "symbol": [SYM], "as_of": [DAY], "listing_date": [date(2026, 9, 16)],
        "limit_up": [11.0], "limit_down": [9.0],
    }).write_parquet(path)
    paper.create_account(tmp_path, 100_000, slippage_bps=0)
    order, error = paper.create_order(tmp_path, SYM, "buy", qty=100, ref_price=15)
    assert error is None
    assert paper.evaluate_intraday(tmp_path, {SYM: 15.0}) == []
    assert paper.get_order(tmp_path, order["id"])["status"] == "expired"
    assert paper.get_account(tmp_path)["cash"] == 100_000
    assert paper.load_fills(tmp_path) == []


def test_ex_date_limit_uses_existing_current_event_factor(tmp_path, clock):
    _closes(tmp_path, [(DAY - timedelta(days=1), 10.0)])
    path = tmp_path / "adj_factor" / "all.parquet"
    path.parent.mkdir()
    pl.DataFrame({"symbol": [SYM], "trade_date": [DAY], "ex_factor": [1.25]}).write_parquet(path)
    paper.create_account(tmp_path, 100_000)
    order, _ = paper.create_order(tmp_path, SYM, "buy", qty=100, ref_price=8)
    assert paper.evaluate_intraday(tmp_path, {SYM: 8.8}) == []
    assert "涨停 8.8" in paper.get_order(tmp_path, order["id"])["reason"]
    assert paper.load_fills(tmp_path) == []


@pytest.mark.parametrize("factor", [None, 0.0, -1.0, float("nan"), float("inf")])
def test_invalid_current_ex_event_cannot_fall_back_to_unadjusted_reference(tmp_path, clock, factor):
    _closes(tmp_path, [(DAY - timedelta(days=1), 10.0)])
    path = tmp_path / "adj_factor" / "all.parquet"
    path.parent.mkdir()
    pl.DataFrame(
        {"symbol": [SYM], "trade_date": [DAY], "ex_factor": [factor]},
        schema={"symbol": pl.String, "trade_date": pl.Date, "ex_factor": pl.Float64},
    ).write_parquet(path)
    paper.create_account(tmp_path, 100_000)
    order, _ = paper.create_order(tmp_path, SYM, "buy", qty=100, ref_price=10)
    assert paper.evaluate_intraday(tmp_path, {SYM: 10.0}) == []
    got = paper.get_order(tmp_path, order["id"])
    assert got["status"] == "pending" and "参考" in got["reason"]
    assert paper.get_account(tmp_path)["cash"] == 100_000
    assert paper.load_fills(tmp_path) == []
