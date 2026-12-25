"""标的维表同步: provider 不提供股本时不覆盖已有值。

回归背景: 部分行情源的 get_instruments 只返回代码/名称/市场/类型, 没有
股本与交易规则字段。旧实现整表覆盖后 float_shares/total_shares 变 null,
enriched 的 turnover_rate 随之全空, 依赖换手率与流通市值的策略 (起爆/5连阳)
直接筛出 0 只 —— 同一个策略换数据源结果就不同。
"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import polars as pl
import pytest

from app.services import instrument_sync as isync


def _write_existing(data_dir: Path) -> None:
    out = data_dir / "instruments"
    out.mkdir(parents=True, exist_ok=True)
    pl.DataFrame({
        "symbol": ["600000.SH", "000001.SZ"],
        "name": ["浦发银行", "平安银行"],
        "code": ["600000", "000001"],
        "exchange": ["SH", "SZ"],
        "region": ["CN", "CN"],
        "type": ["stock", "stock"],
        "listing_date": ["1999-11-10", "1991-04-03"],
        "total_shares": [2.9e10, 1.9e10],
        "float_shares": [2.9e10, 1.9e10],
        "tick_size": [0.01, 0.01],
        "limit_up": [11.0, 12.0],
        "limit_down": [9.0, 10.0],
    }).write_parquet(out / "instruments.parquet")


def _provider_rows(*symbols: str) -> list[dict]:
    """模拟只提供标识字段的行情源 (无股本/交易规则)。"""
    return [
        {
            "symbol": s, "name": s, "code": s.split(".")[0],
            "exchange": s.split(".")[1], "region": "CN", "type": "stock",
            "listing_date": None, "total_shares": None, "float_shares": None,
            "tick_size": None, "limit_up": None, "limit_down": None,
        }
        for s in symbols
    ]


def test_share_fields_restored_from_existing_table(tmp_path, monkeypatch) -> None:
    _write_existing(tmp_path)
    monkeypatch.setattr(
        isync, "_fetch_instruments_via_provider",
        lambda: _provider_rows("600000.SH", "000001.SZ"),
    )

    assert isync.sync_instruments(tmp_path) == 2

    df = pl.read_parquet(tmp_path / "instruments" / "instruments.parquet")
    by_symbol = {r["symbol"]: r for r in df.to_dicts()}
    assert by_symbol["600000.SH"]["float_shares"] == pytest.approx(2.9e10)
    assert by_symbol["600000.SH"]["total_shares"] == pytest.approx(2.9e10)
    assert by_symbol["600000.SH"]["tick_size"] == pytest.approx(0.01)
    assert by_symbol["000001.SZ"]["float_shares"] == pytest.approx(1.9e10)


def test_new_symbol_keeps_null_shares_instead_of_faking(tmp_path, monkeypatch) -> None:
    """新上市标的没有历史值 → 保持 null, 不伪造股本。"""
    _write_existing(tmp_path)
    monkeypatch.setattr(
        isync, "_fetch_instruments_via_provider",
        lambda: _provider_rows("600000.SH", "301999.SZ"),
    )

    isync.sync_instruments(tmp_path)

    df = pl.read_parquet(tmp_path / "instruments" / "instruments.parquet")
    new = df.filter(pl.col("symbol") == "301999.SZ")
    assert new.height == 1
    assert new["float_shares"][0] is None
    assert new["total_shares"][0] is None


def test_provider_fields_win_when_present(tmp_path, monkeypatch) -> None:
    """provider 自带股本时以 provider 为准 (不复用旧值)。"""
    _write_existing(tmp_path)
    rows = _provider_rows("600000.SH", "000001.SZ")
    rows[0]["float_shares"] = 1.0e9
    rows[0]["total_shares"] = 2.0e9
    monkeypatch.setattr(isync, "_fetch_instruments_via_provider", lambda: rows)

    isync.sync_instruments(tmp_path)

    df = pl.read_parquet(tmp_path / "instruments" / "instruments.parquet")
    assert df["float_shares"][0] == pytest.approx(1.0e9)
    assert df["total_shares"][0] == pytest.approx(2.0e9)


def test_stock_sync_accepts_tabular_provider_without_falling_back(tmp_path, monkeypatch):
    from app.data_providers import custom
    from app.services import preferences

    snapshot = pl.DataFrame({"symbol": ["600000.SH"], "name": ["浦发银行"], "asset_type": ["stock"],
                             "float_shares": [5.0e8]})
    monkeypatch.setattr(preferences, "get_daily_data_provider", lambda: "custom")
    monkeypatch.setattr(custom, "is_custom_provider", lambda _: True)
    monkeypatch.setattr(custom, "get_provider", lambda _: SimpleNamespace(get_instruments=lambda _: snapshot))
    monkeypatch.setattr(isync, "get_client", lambda: pytest.fail("不应回退"))
    assert isync.sync_instruments(tmp_path) == 1
    row = pl.read_parquet(tmp_path / "instruments/instruments.parquet").row(0, named=True)
    assert (row["name"], row["type"], row["float_shares"]) == ("浦发银行", "stock", 5.0e8)


def test_no_existing_table_is_tolerated(tmp_path, monkeypatch) -> None:
    """首次同步且无历史维表: 不报错, 字段保持 null。"""
    monkeypatch.setattr(
        isync, "_fetch_instruments_via_provider",
        lambda: _provider_rows("600000.SH"),
    )

    assert isync.sync_instruments(tmp_path) == 1

    df = pl.read_parquet(tmp_path / "instruments" / "instruments.parquet")
    assert df["float_shares"][0] is None


def test_partial_provider_fields_filled_per_row(tmp_path, monkeypatch) -> None:
    """provider 只给部分标的股本时, 也要逐行补全 (不能整列跳过)。"""
    _write_existing(tmp_path)
    rows = _provider_rows("600000.SH", "000001.SZ")
    rows[0]["float_shares"] = 5.0e8  # 第一只有值, 第二只仍为空
    rows[0]["total_shares"] = 6.0e8
    monkeypatch.setattr(isync, "_fetch_instruments_via_provider", lambda: rows)

    isync.sync_instruments(tmp_path)

    df = pl.read_parquet(tmp_path / "instruments" / "instruments.parquet")
    by_symbol = {r["symbol"]: r for r in df.to_dicts()}
    assert by_symbol["600000.SH"]["float_shares"] == pytest.approx(5.0e8)
    assert by_symbol["000001.SZ"]["float_shares"] == pytest.approx(1.9e10)


@pytest.mark.parametrize("missing_name", [None, "", "   ", "600000.SH"])
def test_sync_preserves_known_names_when_provider_has_blanks(tmp_path, monkeypatch, missing_name):
    _write_existing(tmp_path)
    rows = pl.read_parquet(tmp_path / "instruments/instruments.parquet").to_dicts()
    rows[0]["name"] = missing_name
    rows[1]["name"] = "更新后的名称"
    monkeypatch.setattr(isync, "_fetch_instruments_via_provider", lambda: rows)

    isync.sync_instruments(tmp_path)

    result = pl.read_parquet(tmp_path / "instruments/instruments.parquet")
    assert result["name"].to_list() == ["浦发银行", "更新后的名称"]


@pytest.mark.parametrize("placeholder", [0, -1, float("nan"), float("inf"), "--"])
def test_unusable_share_fields_cannot_erase_valid_metadata(tmp_path, monkeypatch, placeholder):
    _write_existing(tmp_path)
    rows = _provider_rows("600000.SH", "301999.SZ")
    for row in rows:
        row.update(total_shares=placeholder, float_shares=placeholder, tick_size=placeholder, listing_date="  ")
    monkeypatch.setattr(isync, "_fetch_instruments_via_provider", lambda: rows)

    assert isync.sync_instruments(tmp_path) == 2
    frame = pl.read_parquet(tmp_path / "instruments/instruments.parquet").sort("symbol", descending=True)
    for field in ("total_shares", "float_shares"):
        assert frame[field].to_list() == [2.9e10, None]
    assert frame["tick_size"].to_list() == [0.01, None]
    assert frame["listing_date"].to_list() == ["1999-11-10", None]


def test_daily_price_limits_are_not_inherited_from_old_metadata(tmp_path, monkeypatch):
    _write_existing(tmp_path)
    monkeypatch.setattr(isync, "_fetch_instruments_via_provider", lambda: _provider_rows("600000.SH", "000001.SZ"))

    isync.sync_instruments(tmp_path)
    row = pl.read_parquet(tmp_path / "instruments/instruments.parquet").row(0, named=True)
    assert row["float_shares"] == pytest.approx(2.9e10)
    assert row["limit_up"] is None
    assert row["limit_down"] is None


@pytest.mark.parametrize("invalid", [
    {"symbol": "600036.SH"}, {"symbol": None}, {"symbol": "bad.SZ"},
    {"symbol": "000001.SZ", "exchange": "SH"},
])
def test_invalid_provider_snapshot_preserves_previous_instruments(tmp_path, monkeypatch, invalid):
    _write_existing(tmp_path)
    target = tmp_path / "instruments/instruments.parquet"
    original = target.read_bytes()
    rows = _provider_rows("600036.SH", "000001.SZ")
    rows[1].update(invalid)
    monkeypatch.setattr(isync, "_fetch_instruments_via_provider", lambda: rows)

    with pytest.raises(RuntimeError, match="维表"):
        isync.sync_instruments(tmp_path)
    assert target.read_bytes() == original


def test_legacy_duplicates_supply_only_latest_metadata_per_symbol(tmp_path, monkeypatch):
    _write_existing(tmp_path)
    target = tmp_path / "instruments/instruments.parquet"
    previous = pl.read_parquet(target).head(1).with_columns(pl.lit("2026-03-02").alias("as_of"))
    stale = previous.head(1).with_columns(
        pl.lit("2026-01-02").alias("as_of"), pl.lit(1.0).alias("float_shares"),
    )
    pl.concat([previous, stale]).write_parquet(target)
    monkeypatch.setattr(isync, "_fetch_instruments_via_provider", lambda: _provider_rows("600000.SH"))

    assert isync.sync_instruments(tmp_path) == 1
    assert pl.read_parquet(target)["float_shares"].to_list() == [2.9e10]


@pytest.mark.parametrize("sparse", [False, True])
def test_provider_cannot_remove_an_entire_stock_market(tmp_path, monkeypatch, sparse):
    _write_existing(tmp_path)
    target = tmp_path / "instruments/instruments.parquet"
    original = target.read_bytes()
    rows = _provider_rows("000001.SZ") if sparse else pl.read_parquet(target).tail(1).to_dicts()
    monkeypatch.setattr(isync, "_fetch_instruments_via_provider", lambda: rows)
    with pytest.raises(RuntimeError, match="SH"):
        isync.sync_instruments(tmp_path)
    assert target.read_bytes() == original


def test_sparse_snapshot_cannot_erase_unreadable_metadata(tmp_path, monkeypatch):
    _write_existing(tmp_path)
    target = tmp_path / "instruments/instruments.parquet"
    original = target.read_bytes()
    monkeypatch.setattr(isync, "_fetch_instruments_via_provider", lambda: _provider_rows("600000.SH"))

    def unavailable(*args, **kwargs):
        raise PermissionError("temporarily unavailable")

    monkeypatch.setattr(pl, "read_parquet", unavailable)
    with pytest.raises(RuntimeError, match="维表"):
        isync.sync_instruments(tmp_path)
    assert target.read_bytes() == original


@pytest.mark.parametrize("existing", [True, False])
@pytest.mark.parametrize(("exchange", "failure"), [
    ("SH", "exception"), ("SZ", "empty"), ("BJ", "misrouted"), ("BJ", "duplicate"),
])
def test_incomplete_exchange_fetch_never_publishes_a_partial_table(
    tmp_path, monkeypatch, existing, exchange, failure,
):
    path = tmp_path / "instruments" / "instruments.parquet"
    if existing:
        _write_existing(tmp_path)
        previous = path.read_bytes()

    def fetch(market, *, instrument_type):
        symbols = {"SH": "600036.SH", "SZ": "000001.SZ", "BJ": "920001.BJ"}
        item = {"symbol": symbols[market], "name": "新名称"}
        if market != exchange:
            return [item]
        if failure == "exception":
            raise ConnectionError("503 Service Unavailable")
        if failure == "empty":
            return []
        if failure == "misrouted":
            return [{"symbol": "000002.SZ"}]
        return [item, item]

    monkeypatch.setattr(isync, "_fetch_instruments_via_provider", lambda: None)
    monkeypatch.setattr(isync.tf_client, "current_mode", lambda: "free")
    monkeypatch.setattr(isync, "get_client", lambda: SimpleNamespace(
        exchanges=SimpleNamespace(get_instruments=fetch),
    ))
    with pytest.raises(RuntimeError, match=exchange):
        isync.sync_instruments(tmp_path)
    if existing:
        assert path.read_bytes() == previous
    else:
        assert not path.exists()


@pytest.mark.parametrize(("mode", "current_limits"), [("none", False), ("free", False), ("api_key", True)])
def test_only_paid_metadata_can_supply_todays_price_limits(tmp_path, monkeypatch, mode, current_limits):
    from app.tickflow import client

    item = {"symbol": "002172.SZ", "name": "澳洋健康", "ext": {
        "limit_up": 6.50, "limit_down": 5.32, "float_shares": 765140730.0,
    }}
    def fetch(market, *, instrument_type):
        if market == "SZ":
            return [item]
        return [{"symbol": {"SH": "600036.SH", "BJ": "920001.BJ"}[market]}]

    monkeypatch.setattr(isync, "_fetch_instruments_via_provider", lambda: None)
    monkeypatch.setattr(isync, "get_client", lambda: SimpleNamespace(
        exchanges=SimpleNamespace(get_instruments=fetch),
    ))
    monkeypatch.setattr(client, "current_mode", lambda: mode)
    assert isync.sync_instruments(tmp_path) == 3
    table = pl.read_parquet(tmp_path / "instruments/instruments.parquet")
    assert set(table["symbol"]) == {"600036.SH", "002172.SZ", "920001.BJ"}
    row = table.filter(pl.col("symbol") == "002172.SZ").row(0, named=True)
    assert row["limit_up"] == (6.50 if current_limits else None)
    assert row["limit_down"] == (5.32 if current_limits else None)
    assert row["float_shares"] == 765140730.0
