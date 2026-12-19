from __future__ import annotations

from datetime import date, datetime
from types import SimpleNamespace

import polars as pl
import pytest

from app.custom.paper_execution.routes import BindingRequest, Source
from app.custom.paper_execution.service import ExecutionService
from app.market_time import CN_TZ
from app.strategy import paper
from app.strategy.engine import StrategyDataContext, StrategyEngine

DAY = date(2026, 12, 18)
NOW = datetime(2026, 12, 18, 16, tzinfo=CN_TZ)


def _service(tmp_path, monkeypatch):
    strategy_dir = tmp_path / "strategies" / "custom"
    strategy_dir.mkdir(parents=True)
    (strategy_dir / "shadow_demo.py").write_text(
        """import polars as pl
META = {"id": "shadow_demo", "name": "shadow", "asset_types": ["stock"], "timeframes": ["1d"], "limit": 10}
BASIC_FILTER = {"enabled": False}
ENTRY_SIGNALS = []
EXIT_SIGNALS = []
def filter(df, params):
    return pl.col("close") > 0
""",
        encoding="utf-8",
    )
    engine = StrategyEngine([strategy_dir])
    frame = pl.DataFrame(
        {
            "date": [DAY, DAY],
            "symbol": ["000001.SZ", "000002.SZ"],
            "close": [10.0, 11.0],
            "raw_close": [10.0, 11.0],
            "open": [10.0, 11.0],
            "name": ["正常", "正常"],
        }
    )

    class Screener:
        def latest_date(self):
            return DAY

        def build_strategy_context(self, *_args, **_kwargs):
            return StrategyDataContext("stock", "1d", DAY, current=frame)

    quotes = SimpleNamespace(status=lambda: {"final_sync_done": True, "final_sync_failed": None})
    paper.create_account(tmp_path, 100_000)
    monkeypatch.setattr(paper, "cn_now", lambda: NOW)
    return ExecutionService(tmp_path, engine, Screener(), quotes)


def test_shadow_tick_records_observation_without_orders_or_account_mutation(tmp_path, monkeypatch):
    service = _service(tmp_path, monkeypatch)
    source = {"strategy_id": "shadow_demo"}
    preview = service.preview(source)
    before = paper.get_account(tmp_path)
    service.bind("default", source, preview["revision"], execution_mode="shadow", now=NOW)

    def forbidden(*_args, **_kwargs):
        raise AssertionError("shadow mode reached a paper order path")

    monkeypatch.setattr(paper, "create_order", forbidden)
    monkeypatch.setattr(service, "_sell_intents", forbidden)
    monkeypatch.setattr(service, "_risk_tick", forbidden)
    monkeypatch.setattr(service, "_daily_orders", forbidden)
    service.tick(NOW)
    state = service.get("default")
    after = paper.get_account(tmp_path)

    assert state["execution_mode"] == "shadow"
    assert state["shadow_only"] is True
    assert state["status"] == "shadow_recorded"
    assert state["message"] == "当日无单影子信号已记录（0 委托）"
    assert len(state["shadow_observations"]) == 1
    observation = state["shadow_observations"][0]
    assert observation["date"] == DAY.isoformat()
    assert observation["candidate_count"] == 2
    assert observation["entry_symbols"] == ["000001.SZ", "000002.SZ"]
    assert paper.load_orders(tmp_path) == []
    assert after["cash"] == before["cash"]
    log = tmp_path / "user_data/extensions/paper_execution/shadow_logs/default.jsonl"
    assert len(log.read_text(encoding="utf-8").splitlines()) == 1

    service.tick(NOW)
    assert len(service.get("default")["shadow_observations"]) == 1


def test_shadow_submit_guard_and_route_alias():
    state = {"execution_mode": "shadow", "revision": "x"}
    service = object.__new__(ExecutionService)
    with pytest.raises(RuntimeError, match="shadow mode forbids order submission"):
        service._submit(state, [], "000001.SZ", "buy", "test", DAY.isoformat(), 10, qty=100)

    request = BindingRequest(
        source=Source(strategy_id="shadow_demo"),
        revision="a" * 64,
        shadow_only=True,
    )
    assert request.execution_mode == "shadow"


def test_shadow_waits_for_final_sync(tmp_path, monkeypatch):
    service = _service(tmp_path, monkeypatch)
    preview = service.preview({"strategy_id": "shadow_demo"})
    service.bind("default", {"strategy_id": "shadow_demo"}, preview["revision"], execution_mode="shadow", now=NOW)
    service.quotes = SimpleNamespace(status=lambda: {"final_sync_done": False, "final_sync_failed": None})
    service.tick(NOW)
    state = service.get("default")
    assert state["status"] == "waiting"
    assert state["shadow_observations"] == []


def test_shadow_mode_allows_custom_snapshot_fees_without_mutating_account(tmp_path, monkeypatch):
    service = _service(tmp_path, monkeypatch)
    source = {
        "config": {
            "strategy_id": "shadow_demo",
            "initial_capital": 100_000,
            "commission_pct": 0.0005,
            "stamp_tax_pct": 0.001,
            "slippage_bps": 25.0,
        },
        "label": "shadow custom fees",
    }
    before = paper.get_account(tmp_path)
    preview = service.preview(source)
    service.bind("default", source, preview["revision"], execution_mode="shadow", now=NOW)
    service.tick(NOW)
    state = service.get("default")
    after = paper.get_account(tmp_path)
    assert state["status"] == "shadow_recorded"
    assert len(state["shadow_observations"]) == 1
    assert after["slippage_bps"] == before["slippage_bps"]
    assert after["commission_pct"] == before["commission_pct"]


