"""除权价格因子不能代替账户权益；缺登记/到账证据时只追加待核验事件。

Pending 台账契约：kind=corp_action_pending，date 为事件日；details 保留五个
nullable 原始明细，非法明细另存字符串证据 invalid_details；reasons 说明缺失证据。
source_digest 对相同源事件去重，源明细变化可追加新观察，pending 本身不算处理完成。
所有账户、行情和台账均只位于 pytest 的 tmp_path。
"""
from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta
from pathlib import Path
from types import SimpleNamespace

import polars as pl
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.paper import router
from app.market_time import CN_TZ
from app.strategy import paper
from app.tickflow.repository import DataStore, KlineRepository

SYM = "600519.SH"
DAY = date(2026, 9, 24)
PREV = DAY - timedelta(days=1)
NEXT = DAY + timedelta(days=1)
PENDING = "corp_action_pending"
DETAIL_FIELDS = ("dividend", "bonus", "allot", "allot_price", "prev_close")
BONUS_DETAILS = {
    "dividend": 0.0, "bonus": 1.0, "allot": 0.0,
    "allot_price": 0.0, "prev_close": 10.0,
}
CASH_DETAILS = {
    "dividend": 1.0, "bonus": 0.0, "allot": 0.0,
    "allot_price": 0.0, "prev_close": 10.0,
}


def _freeze(monkeypatch, day: date, hour: int) -> None:
    now = datetime.combine(day, time(hour), tzinfo=CN_TZ)
    monkeypatch.setattr(paper, "cn_today", lambda: day)
    monkeypatch.setattr(paper, "cn_now", lambda: now)


def _settle(data_dir: Path, monkeypatch, day: date = DAY) -> dict:
    _freeze(monkeypatch, day, 16)
    return paper.settle_day(data_dir, day.isoformat())


def _prepare(data_dir: Path, monkeypatch, *, old_qty: int = 100, ex_price: float = 5.0) -> None:
    days = [DAY - timedelta(days=2), PREV, DAY, NEXT]
    prices = [10.0, 10.0, ex_price, ex_price]
    repo = KlineRepository(DataStore(data_dir))
    repo.append_daily(pl.DataFrame({
        "symbol": [SYM] * 4, "date": days,
        **{column: prices for column in ("open", "high", "low", "close")},
        "volume": [10000.0] * 4,
        "amount": [100000.0, 100000.0, ex_price * 10000, ex_price * 10000],
    }))
    instruments = data_dir / "instruments" / "instruments.parquet"
    instruments.parent.mkdir(parents=True, exist_ok=True)
    pl.DataFrame({"symbol": [SYM], "name": ["合成股票"]}).write_parquet(instruments)
    _freeze(monkeypatch, PREV, 8)
    paper.create_account(
        data_dir, 100000, commission_pct=0, stamp_tax_pct=0, slippage_bps=0,
    )
    if old_qty:
        _, error = paper.create_order(
            data_dir, SYM, "buy", qty=old_qty, order_type="close", ref_price=10.0,
        )
        assert error is None
        assert _settle(data_dir, monkeypatch, PREV)["filled"] == 1
    _freeze(monkeypatch, DAY, 8)


def _write_event(data_dir: Path, factor: float, details: dict | None) -> Path:
    path = data_dir / "adj_factor" / "all.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    row = {"symbol": SYM, "trade_date": DAY, "ex_factor": factor}
    if details is not None:
        row.update(details)
    pl.DataFrame([row]).write_parquet(path)
    return path


def _pending(data_dir: Path) -> list[dict]:
    return [row for row in paper.load_fills(data_dir) if row.get("kind") == PENDING]


def _notice(data_dir: Path) -> dict:
    rows = _pending(data_dir)
    assert rows, "缺登记/到账证据的除权事件必须在台账中保留 pending"
    row = rows[-1]
    assert row["symbol"] == SYM and row["asset_type"] == "stock"
    assert row["date"] == DAY.isoformat()
    assert isinstance(row["source_digest"], str) and row["source_digest"]
    assert row.get("eligible_qty") is None, "不得从价格因子或日末持仓猜权益基数"
    assert "missing_record_date" in row["reasons"]
    json.dumps(row, allow_nan=False)
    return row


def _assert_no_new_adjustment(data_dir: Path) -> None:
    assert not any(row.get("kind") == "corp_action" for row in paper.load_fills(data_dir))


def _assert_nav_blocked(summary: dict) -> None:
    assert summary["nav"] is None, "未核验权益不能发布完整定版净值"
    assert isinstance(summary.get("nav_blocked_reason"), str) and summary["nav_blocked_reason"]
    assert summary.get("nav_blocked_symbols") == [SYM]


@pytest.mark.parametrize("execution", ["settle", "intraday"])
def test_ex_date_new_buy_never_receives_bonus_from_price_factor(tmp_path, monkeypatch, execution):
    _prepare(tmp_path, monkeypatch, old_qty=0)
    _write_event(tmp_path, 2.0, BONUS_DETAILS)
    _freeze(monkeypatch, DAY, 10 if execution == "intraday" else 8)
    _, error = paper.create_order(
        tmp_path, SYM, "buy", qty=100, ref_price=5.0,
        order_type="market" if execution == "intraday" else "next_open",
    )
    assert error is None
    if execution == "intraday":
        assert len(paper.evaluate_intraday(tmp_path, {SYM: 5.0})) == 1
    summary = _settle(tmp_path, monkeypatch)
    if execution == "settle":
        assert summary["filled"] == 1
    pos = paper.load_positions(tmp_path)[SYM]
    assert pos["qty"] == 100
    assert pos["lots"] == [{"date": DAY.isoformat(), "qty": 100}]
    assert paper.get_account(tmp_path)["cash"] == 99495
    assert paper.sell_capacity(tmp_path, SYM) == (0, 0)
    _freeze(monkeypatch, NEXT, 8)
    assert paper.sell_capacity(tmp_path, SYM) == (100, 0)
    _assert_no_new_adjustment(tmp_path)


def test_pure_cash_dividend_does_not_create_shares_or_spendable_cash(tmp_path, monkeypatch):
    _prepare(tmp_path, monkeypatch, ex_price=9.0)
    _write_event(tmp_path, 10 / 9, CASH_DETAILS)
    summary = _settle(tmp_path, monkeypatch)
    assert paper.load_positions(tmp_path)[SYM]["qty"] == 100
    assert paper.get_account(tmp_path)["cash"] == 98995
    row = _notice(tmp_path)
    assert row["details"] == CASH_DETAILS
    assert "missing_cash_pay_date" in row["reasons"]
    _assert_nav_blocked(summary)
    _assert_no_new_adjustment(tmp_path)


def test_mixed_old_and_ex_date_buy_stay_unadjusted_until_entitlement_is_proven(tmp_path, monkeypatch):
    _prepare(tmp_path, monkeypatch, old_qty=200)
    _write_event(tmp_path, 2.0, BONUS_DETAILS)
    _, error = paper.create_order(
        tmp_path, SYM, "buy", qty=100, order_type="next_open", ref_price=5.0,
    )
    assert error is None
    assert _settle(tmp_path, monkeypatch)["filled"] == 1
    pos = paper.load_positions(tmp_path)[SYM]
    assert pos["qty"] == 300
    assert pos["lots"] == [
        {"date": PREV.isoformat(), "qty": 200},
        {"date": DAY.isoformat(), "qty": 100},
    ]
    assert paper.get_account(tmp_path)["cash"] == 97490
    assert paper.sell_capacity(tmp_path, SYM) == (200, 0)
    assert "missing_bonus_listing_date" in _notice(tmp_path)["reasons"]


@pytest.mark.parametrize("execution", ["settle", "intraday"])
def test_ex_date_full_sale_retains_pending_event_without_positive_end_position(tmp_path, monkeypatch, execution):
    _prepare(tmp_path, monkeypatch)
    _write_event(tmp_path, 2.0, BONUS_DETAILS)
    _freeze(monkeypatch, DAY, 10 if execution == "intraday" else 8)
    _, error = paper.create_order(
        tmp_path, SYM, "sell", qty=100,
        order_type="market" if execution == "intraday" else "next_open",
    )
    assert error is None
    if execution == "intraday":
        assert len(paper.evaluate_intraday(tmp_path, {SYM: 5.0})) == 1
        _notice(tmp_path)
    summary = _settle(tmp_path, monkeypatch)
    assert paper.load_positions(tmp_path)[SYM]["qty"] == 0
    assert paper.get_account(tmp_path)["cash"] == 99490
    assert len(_pending(tmp_path)) == 1
    _notice(tmp_path)
    _assert_nav_blocked(summary)


def test_day_open_holding_is_observed_even_without_orders(tmp_path, monkeypatch):
    _prepare(tmp_path, monkeypatch)
    _write_event(tmp_path, 2.0, BONUS_DETAILS)
    summary = _settle(tmp_path, monkeypatch)
    assert summary["filled"] == 0
    row = _notice(tmp_path)
    assert row["details"] == BONUS_DETAILS
    assert paper.load_positions(tmp_path)[SYM]["qty"] == 100
    assert paper.sell_capacity(tmp_path, SYM) == (100, 0)
    _assert_nav_blocked(summary)


def test_rights_issue_never_assumes_subscription_or_debits_cash(tmp_path, monkeypatch):
    _prepare(tmp_path, monkeypatch, ex_price=7.5)
    details = {**BONUS_DETAILS, "bonus": 0.0, "allot": 1.0, "allot_price": 5.0}
    _write_event(tmp_path, 4 / 3, details)
    _settle(tmp_path, monkeypatch)
    assert paper.load_positions(tmp_path)[SYM]["qty"] == 100
    assert paper.get_account(tmp_path)["cash"] == 98995
    assert "rights_subscription_unverified" in _notice(tmp_path)["reasons"]


def test_unit_price_factor_does_not_hide_bonus_and_rights_components(tmp_path, monkeypatch):
    _prepare(tmp_path, monkeypatch, ex_price=10.0)
    details = {**BONUS_DETAILS, "bonus": 0.1, "allot": 0.1, "allot_price": 20.0}
    _write_event(tmp_path, 1.0, details)
    summary = _settle(tmp_path, monkeypatch)
    row = _notice(tmp_path)
    assert row["details"] == details
    assert {"missing_bonus_listing_date", "rights_subscription_unverified"} <= set(row["reasons"])
    assert paper.load_positions(tmp_path)[SYM]["qty"] == 100
    assert paper.get_account(tmp_path)["cash"] == 98995
    _assert_nav_blocked(summary)


def test_three_column_event_preserves_unknown_components_instead_of_filling_zero(tmp_path, monkeypatch):
    _prepare(tmp_path, monkeypatch, ex_price=8.0)
    _write_event(tmp_path, 1.25, None)
    _settle(tmp_path, monkeypatch)
    row = _notice(tmp_path)
    assert row["details"] == dict.fromkeys(DETAIL_FIELDS)
    assert "missing_event_details" in row["reasons"]
    assert paper.load_positions(tmp_path)[SYM]["qty"] == 100
    assert paper.get_account(tmp_path)["cash"] == 98995
    _assert_no_new_adjustment(tmp_path)


def test_nullable_event_details_are_retained_as_unknown(tmp_path, monkeypatch):
    _prepare(tmp_path, monkeypatch)
    details = {**BONUS_DETAILS, "dividend": None, "allot": None, "allot_price": None}
    _write_event(tmp_path, 2.0, details)
    _settle(tmp_path, monkeypatch)
    row = _notice(tmp_path)
    assert row["details"] == details
    assert "missing_event_details" in row["reasons"]
    assert "missing_bonus_listing_date" in row["reasons"]


@pytest.mark.parametrize("field,value,evidence", [
    ("dividend", float("nan"), "nan"),
    ("bonus", float("inf"), "inf"),
    ("allot", -0.1, "-0.1"),
    ("allot_price", True, "True"),
    ("prev_close", "10", "10"),
])
def test_invalid_details_keep_string_evidence_without_nonfinite_json(tmp_path, monkeypatch, field, value, evidence):
    _prepare(tmp_path, monkeypatch)
    _write_event(tmp_path, 2.0, {**BONUS_DETAILS, field: value})
    summary = _settle(tmp_path, monkeypatch)
    row = _notice(tmp_path)
    assert row["details"][field] is None
    assert row["invalid_details"][field] == evidence
    assert "invalid_event_details" in row["reasons"]
    json.dumps(paper.load_fills(tmp_path), allow_nan=False)
    assert paper.load_positions(tmp_path)[SYM]["qty"] == 100
    assert paper.get_account(tmp_path)["cash"] == 98995
    _assert_nav_blocked(summary)


def test_pending_blocks_daily_nav_and_later_days_after_event_source_disappears(tmp_path, monkeypatch):
    _prepare(tmp_path, monkeypatch)
    source = _write_event(tmp_path, 2.0, BONUS_DETAILS)
    first = _settle(tmp_path, monkeypatch)
    _assert_nav_blocked(first)
    ledger = paper._fills_path(tmp_path).read_bytes()
    assert paper.daily_nav(tmp_path, DAY.isoformat()) is None
    assert [row["date"] for row in paper.load_nav(tmp_path)] == [PREV.isoformat()]
    source.unlink()
    later = _settle(tmp_path, monkeypatch, NEXT)
    _assert_nav_blocked(later)
    assert paper.daily_nav(tmp_path, NEXT.isoformat()) is None
    assert [row["date"] for row in paper.load_nav(tmp_path)] == [PREV.isoformat()]
    assert paper._fills_path(tmp_path).read_bytes() == ledger
    assert paper.daily_nav(tmp_path, PREV.isoformat())["nav"] == 99995


def test_repeated_settlement_and_rebuild_do_not_reappend_unchanged_pending(tmp_path, monkeypatch):
    _prepare(tmp_path, monkeypatch)
    _write_event(tmp_path, 2.0, BONUS_DETAILS)
    _settle(tmp_path, monkeypatch)
    assert len(_pending(tmp_path)) == 1
    ledger = paper._fills_path(tmp_path).read_bytes()
    for _ in range(2):
        paper.rebuild_positions(tmp_path)
        _assert_nav_blocked(_settle(tmp_path, monkeypatch))
        assert paper.load_positions(tmp_path)[SYM]["qty"] == 100
        assert paper.get_account(tmp_path)["cash"] == 98995
        assert paper._fills_path(tmp_path).read_bytes() == ledger
    _assert_nav_blocked(_settle(tmp_path, monkeypatch, NEXT))
    assert paper._fills_path(tmp_path).read_bytes() == ledger


def test_detail_backfill_appends_new_observation_without_marking_pending_complete(tmp_path, monkeypatch):
    _prepare(tmp_path, monkeypatch, ex_price=9.0)
    _write_event(tmp_path, 10 / 9, None)
    _settle(tmp_path, monkeypatch)
    old = _notice(tmp_path)
    original_ledger = paper._fills_path(tmp_path).read_bytes()
    _write_event(tmp_path, 10 / 9, CASH_DETAILS)
    _assert_nav_blocked(_settle(tmp_path, monkeypatch, NEXT))
    rows = _pending(tmp_path)
    assert len(rows) == 2
    assert rows[0] == old
    assert rows[1]["source_digest"] != rows[0]["source_digest"]
    assert rows[1]["details"] == CASH_DETAILS
    assert "missing_cash_pay_date" in rows[1]["reasons"]
    ledger = paper._fills_path(tmp_path).read_bytes()
    assert ledger.startswith(original_ledger)
    _assert_nav_blocked(_settle(tmp_path, monkeypatch, NEXT))
    assert paper._fills_path(tmp_path).read_bytes() == ledger
    assert paper.load_positions(tmp_path)[SYM]["qty"] == 100
    assert paper.get_account(tmp_path)["cash"] == 98995
    _assert_no_new_adjustment(tmp_path)


def test_persisted_pending_row_has_no_accounting_effect_in_replay_or_recovery(tmp_path, monkeypatch):
    _prepare(tmp_path, monkeypatch)
    pending = {
        "kind": PENDING, "date": DAY.isoformat(), "symbol": SYM,
        "asset_type": "stock", "order_id": None, "source_digest": "synthetic-source",
        "ex_factor": 2.0, "details": BONUS_DETAILS,
        "reasons": ["missing_record_date", "missing_bonus_listing_date"],
    }
    paper._append_fill(tmp_path, pending)
    ledger = paper._fills_path(tmp_path).read_bytes()
    positions, cash = paper.replay_positions(tmp_path)
    assert positions[SYM]["qty"] == 100
    assert positions[SYM]["avg_cost"] == 10.05
    assert cash == 98995
    assert paper.get_account(tmp_path)["cash"] == 98995
    assert paper.rebuild_positions(tmp_path)[SYM]["qty"] == 100
    assert paper._fills_path(tmp_path).read_bytes() == ledger
    assert paper.daily_nav(tmp_path, DAY.isoformat()) is None


def test_legacy_corporate_action_replay_remains_compatible(tmp_path, monkeypatch):
    _prepare(tmp_path, monkeypatch)
    paper._append_fill(tmp_path, {
        "kind": "corp_action", "side": "corp_action", "date": DAY.isoformat(),
        "symbol": SYM, "asset_type": "stock", "order_id": None,
        "factor": 2.0, "qty_before": 100, "cost_before": 10.05,
    })
    ledger = paper._fills_path(tmp_path).read_bytes()
    positions, cash = paper.replay_positions(tmp_path)
    assert positions[SYM]["qty"] == 200
    assert positions[SYM]["avg_cost"] == 5.025
    assert positions[SYM]["lots"] == [{"date": PREV.isoformat(), "qty": 200.0}]
    assert cash == 98995
    for _ in range(2):
        assert paper.rebuild_positions(tmp_path)[SYM]["qty"] == 200
        assert paper.get_account(tmp_path)["cash"] == 98995
    assert paper._fills_path(tmp_path).read_bytes() == ledger


def test_late_event_invalidates_finalized_nav_reads_without_rewriting_history(tmp_path, monkeypatch):
    _prepare(tmp_path, monkeypatch)
    assert _settle(tmp_path, monkeypatch)["nav"] is not None
    assert _settle(tmp_path, monkeypatch, NEXT)["nav"] is not None
    projection = paper._nav_dir(tmp_path) / "daily.jsonl"
    previous_bytes = projection.read_bytes()
    _write_event(tmp_path, 2.0, BONUS_DETAILS)
    _assert_nav_blocked(_settle(tmp_path, monkeypatch, NEXT))
    assert [row["date"] for row in paper.load_nav(tmp_path)] == [PREV.isoformat()]
    assert projection.read_bytes() == previous_bytes, "读投影失效不改历史冻结字节"
    assert paper.daily_nav(tmp_path, DAY.isoformat()) is None
    assert paper.daily_nav(tmp_path, NEXT.isoformat()) is None
    assert paper.list_accounts(tmp_path)[0]["latest_nav"] is None


def test_late_event_is_discovered_after_full_exit_even_if_never_pending_before(tmp_path, monkeypatch):
    _prepare(tmp_path, monkeypatch, ex_price=10.0)
    _freeze(monkeypatch, DAY, 8)
    _, error = paper.create_order(
        tmp_path, SYM, "sell", qty=100, order_type="next_open", ref_price=10.0,
    )
    assert error is None
    assert _settle(tmp_path, monkeypatch)["filled"] == 1
    assert not _pending(tmp_path)
    _write_event(tmp_path, 2.0, BONUS_DETAILS)
    _assert_nav_blocked(_settle(tmp_path, monkeypatch, NEXT))
    assert paper.load_positions(tmp_path)[SYM]["qty"] == 0
    assert _notice(tmp_path)["date"] == DAY.isoformat()


def test_pending_overview_is_explicitly_an_estimate_after_complete_exit(tmp_path, monkeypatch):
    _prepare(tmp_path, monkeypatch)
    _write_event(tmp_path, 2.0, BONUS_DETAILS)
    _, error = paper.create_order(tmp_path, SYM, "sell", qty=100, order_type="next_open")
    assert error is None
    _settle(tmp_path, monkeypatch)
    overview = paper.overview(tmp_path, {}, estimating=False)
    assert overview["holdings"] == []
    assert overview["estimating"] is True
    assert overview["nav_blocked_symbols"] == [SYM]
    assert overview["nav_blocked_reason"]


def test_pending_does_not_block_another_account(tmp_path, monkeypatch):
    _prepare(tmp_path, monkeypatch)
    paper.create_account(tmp_path, 200000, account_id="other")
    _write_event(tmp_path, 2.0, BONUS_DETAILS)
    _assert_nav_blocked(_settle(tmp_path, monkeypatch))
    other = paper.settle_day(tmp_path, DAY.isoformat(), account_id="other")
    assert other["nav"]["nav"] == 200000
    assert paper.load_nav(tmp_path, account_id="other")[0]["nav"] == 200000
    assert paper.overview(tmp_path, account_id="other", estimating=False)["estimating"] is False


def test_event_without_account_exposure_is_not_recorded(tmp_path, monkeypatch):
    _prepare(tmp_path, monkeypatch, old_qty=0)
    _write_event(tmp_path, 2.0, BONUS_DETAILS)
    assert _settle(tmp_path, monkeypatch)["nav"]["nav"] == 100000
    assert _pending(tmp_path) == []


def test_unchanged_intraday_evidence_does_not_rescan_ledger_but_backfill_is_observed(tmp_path, monkeypatch):
    _prepare(tmp_path, monkeypatch, ex_price=9.0)
    _write_event(tmp_path, 10 / 9, None)
    _freeze(monkeypatch, DAY, 10)
    assert paper.evaluate_intraday(tmp_path, {}) == []
    assert len(_pending(tmp_path)) == 1

    def unexpected_scan(*args, **kwargs):
        pytest.fail("未变更的除权证据不能让每次行情回调扫描台账")

    with monkeypatch.context() as unchanged:
        unchanged.setattr(paper, "load_fills", unexpected_scan)
        assert paper.evaluate_intraday(tmp_path, {}) == []
    _write_event(tmp_path, 10 / 9, CASH_DETAILS)
    assert paper.evaluate_intraday(tmp_path, {}) == []
    rows = _pending(tmp_path)
    assert len(rows) == 2
    assert rows[-1]["details"] == CASH_DETAILS
    assert paper.daily_nav(tmp_path, DAY.isoformat()) is None


def test_api_consumers_preserve_pending_status_and_exclude_stale_nav(tmp_path, monkeypatch):
    _prepare(tmp_path, monkeypatch, ex_price=10.0)
    assert _settle(tmp_path, monkeypatch)["nav"] is not None
    pending = {
        "kind": PENDING, "date": DAY.isoformat(), "symbol": SYM,
        "asset_type": "stock", "order_id": None, "source_digest": "api-source",
        "details": BONUS_DETAILS, "reasons": ["missing_record_date"],
    }
    paper._append_fill(tmp_path, pending)
    app = FastAPI()
    app.include_router(router)
    app.state.repo = SimpleNamespace(store=SimpleNamespace(data_dir=tmp_path))
    with TestClient(app) as client:
        for endpoint in ("overview", "compare"):
            response = client.get("/api/paper/" + endpoint)
            assert response.status_code == 200
            body = response.json()
            row = body if endpoint == "overview" else body["accounts"][0]
            assert row["estimating"] is True
            assert row["nav_blocked_reason"]
            assert row["nav_blocked_symbols"] == [SYM]
            assert row["total"] == 99995, "仅展示未结算的持仓估值"
        response = client.get("/api/paper/nav")
        assert response.status_code == 200
        assert [row["date"] for row in response.json()["nav"]] == [PREV.isoformat()]
        response = client.get("/api/paper/trades")
        assert response.status_code == 200
        trades = response.json()["fills"]
        assert len(trades) == 1, "待核验权益不计入成交笔数"
        assert trades[0]["kind"] == "fill"
        assert trades[0]["side"] == "buy"
