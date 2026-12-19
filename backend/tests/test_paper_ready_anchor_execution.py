"""Offline execution-anchor check using synthetic bars and a temporary paper ledger."""

from __future__ import annotations

import json
from datetime import date, datetime, time
from pathlib import Path

import polars as pl
import pytest

from app.market_time import CN_TZ
from app.strategy import paper
from app.strategy.engine import StrategyDataContext, StrategyEngine

ROOT = Path(__file__).resolve().parents[2]
STRATEGY_ID = "paper_ready_hs300_liquidity_anchor_v1"
STRATEGY_DIR = ROOT / "data" / "strategies" / "paper_ready"
CONFIG_PATH = (
    ROOT
    / "data"
    / "factor_research"
    / "research"
    / f"{STRATEGY_ID}_config.json"
)


def _write_bars(data_dir: Path, rows: list[dict]) -> None:
    path = data_dir / "kline_daily" / "paper_ready_anchor.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(rows).write_parquet(path)


def test_anchor_ranks_ten_and_uses_next_open_with_execution_guards(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    assert config["strategy_id"] == STRATEGY_ID
    assert config["matching"] == config["entry_fill"] == config["exit_fill"] == "open_t+1"
    assert config["position_sizing"] == "equal"
    assert config["max_positions"] == 10
    assert config["initial_capital"] == 1_000_000.0

    engine = StrategyEngine(strategy_dirs=[STRATEGY_DIR])
    day = date(2026, 12, 18)
    next_day = date(2026, 12, 21)
    symbols = [
        "000001.SZ", "000002.SZ", "000063.SZ", "000100.SZ",
        "000157.SZ", "000166.SZ", "000301.SZ", "000333.SZ",
        "000338.SZ", "000408.SZ", "000425.SZ", "000538.SZ",
    ]
    amounts = {symbol: float((index + 1) * 10_000_000) for index, symbol in enumerate(symbols)}
    current = pl.DataFrame(
        {
            "date": [day] * len(symbols),
            "symbol": symbols,
            "name": ["合成正常标的"] * len(symbols),
            "open": [10.0] * len(symbols),
            "close": [10.0] * len(symbols),
            "raw_close": [10.0] * len(symbols),
            "total_shares": [500_000_000.0] * len(symbols),
            "float_shares": [500_000_000.0] * len(symbols),
            "amount": [amounts[symbol] for symbol in symbols],
            "volume": [1_000_000.0] * len(symbols),
            "ma20": [9.8] * len(symbols),
        },
    ).with_columns(pl.col("date").cast(pl.Date))
    result = engine.run(
        STRATEGY_ID,
        StrategyDataContext(asset_type="stock", timeframe="1d", as_of=day, current=current, history=current),
        params=config["params"],
        overrides=config["overrides"],
    )
    expected = sorted(symbols, key=amounts.__getitem__, reverse=True)[: config["max_positions"]]
    assert [row["symbol"] for row in result.rows] == expected
    assert len(result.rows) == 10
    assert result.rows[0]["symbol"] == symbols[-1]
    assert symbols[0] not in {row["symbol"] for row in result.rows}

    # The temporary ledger exercises the same paper order and settlement functions;
    # it never touches the repository's runtime account directory.
    normal, limit_blocked, suspended = expected[-1], expected[-2], expected[-3]
    monkeypatch.setattr(
        paper,
        "cn_now",
        lambda: datetime.combine(day, time(16, 0), tzinfo=CN_TZ),
    )
    monkeypatch.setattr(paper, "cn_today", lambda: day)
    fees = {
        "commission_pct": config["commission_pct"],
        "stamp_tax_pct": config["stamp_tax_pct"],
        "slippage_bps": config["slippage_bps"],
    }
    paper.create_account(tmp_path, config["initial_capital"], **fees)

    orders = {}
    for symbol in (normal, limit_blocked, suspended):
        order, error = paper.create_order(
            tmp_path,
            symbol,
            "buy",
            qty=100,
            # paper.create_order's execution enum for config open_t+1 is next_open.
            order_type="next_open",
            ref_price=10.0,
            source="paper-ready-anchor-test",
        )
        assert error is None
        assert order is not None
        orders[symbol] = order

    bars = [
        {"symbol": symbol, "date": day, "open": 10.0, "close": 10.0}
        for symbol in (normal, limit_blocked, suspended)
    ]
    bars.extend(
        [
            {"symbol": normal, "date": next_day, "open": 10.2, "close": 10.3},
            # All synthetic symbols are 000xxx.SZ main-board stocks: 11.00 is 10% up.
            {"symbol": limit_blocked, "date": next_day, "open": 11.0, "close": 11.0},
        ]
    )
    _write_bars(tmp_path, bars)

    assert paper.settle_day(tmp_path, day.isoformat())["filled"] == 0
    assert all(paper.get_order(tmp_path, order["id"])["status"] == "pending" for order in orders.values())

    monkeypatch.setattr(
        paper,
        "cn_now",
        lambda: datetime.combine(next_day, time(8, 0), tzinfo=CN_TZ),
    )
    monkeypatch.setattr(paper, "cn_today", lambda: next_day)
    settled = paper.settle_day(tmp_path, next_day.isoformat())
    assert settled["filled"] == 1
    assert paper.get_order(tmp_path, orders[normal]["id"])["fill_price"] == pytest.approx(
        paper.apply_slippage(10.2, "buy", config["slippage_bps"])
    )
    assert paper.get_order(tmp_path, orders[limit_blocked]["id"])["status"] == "expired"
    assert "涨停" in paper.get_order(tmp_path, orders[limit_blocked]["id"])["reason"]
    assert paper.get_order(tmp_path, orders[suspended]["id"])["status"] == "pending"
    assert paper.load_fills(tmp_path)[0]["date"] == next_day.isoformat()

    _, sell_error = paper.create_order(
        tmp_path,
        normal,
        "sell",
        qty=100,
        order_type="next_open",
        ref_price=10.2,
        source="paper-ready-anchor-test",
    )
    assert sell_error is not None and "T+1" in sell_error
