from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import polars as pl
import pytest
from fastapi import HTTPException

from app.api import strategy as strategy_api
from app.custom.paper_execution.snapshot import (
    requires_current_members as paper_requires_current_members,
)
from app.hs300.current import CurrentMembersError
from app.services import screener as screener_service
from app.strategy.engine import StrategyDataContext, StrategyEngine


def test_default_latest_strategy_api_requires_current_hs300_membership(tmp_path, monkeypatch):
    directory = tmp_path / "strategies" / "paper_ready"
    directory.mkdir(parents=True)
    (directory / "hs300_probe.py").write_text("""
import polars as pl
META = {
    'id': 'hs300_probe', 'name': 'HS300 probe', 'hs300_paper_ready': True,
    'accepts_current_members_snapshot': True, 'asset_types': ['stock'], 'timeframes': ['1d'],
    'basic_filter': {'enabled': False}, 'params': [], 'scoring': {}, 'limit': 10,
}
EXECUTION_BACKEND = 'polars_expr'
ENTRY_SIGNALS = []
EXIT_SIGNALS = []
REQUIRED_FEATURES = frozenset()
def filter(df, params):
    return pl.lit(True)
""", encoding="utf-8")
    engine = StrategyEngine(strategy_dirs=[directory])
    day = date.today() - timedelta(days=1)
    frame = pl.DataFrame({"symbol": ["000001.SZ"], "date": [day], "close": [10.0]})
    context = StrategyDataContext(
        asset_type="stock", timeframe="1d", as_of=day, current=frame, history=frame,
    )

    class FakeScreenerService:
        def __init__(self, _repo, *, asset_type):
            assert asset_type == "stock"

        def latest_date(self):
            return day

        def build_strategy_context(self, *_args, **_kwargs):
            return context

    monkeypatch.setattr(screener_service, "ScreenerService", FakeScreenerService)
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
        strategy_engine=engine,
        repo=SimpleNamespace(store=SimpleNamespace(data_dir=tmp_path)),
    )))
    payload = SimpleNamespace(
        strategy_id="hs300_probe", asset_type="stock", timeframe="1d",
        as_of=None, pool=None, params=None,
    )

    with pytest.raises(HTTPException) as exc:
        strategy_api.run_strategy(payload, request)

    assert exc.value.status_code == 503
    assert "当前沪深300成分不可用" in str(exc.value.detail)
    with pytest.raises(HTTPException) as run_all_exc:
        strategy_api.run_all(
            SimpleNamespace(as_of=None, asset_type="stock", timeframe="1d"),
            request,
        )
    assert run_all_exc.value.status_code == 503
    with pytest.raises(CurrentMembersError, match="当前沪深300成分不可用"):
        engine.run_all(context, strategy_ids=["hs300_probe"], require_current_members=True)


def test_current_members_requirement_matches_legacy_paper_contract(tmp_path):
    cases = [
        ("paper_ready_hs300_legacy", {}, None),
        ("legacy_id", {"accepts_current_members_snapshot": True}, None),
        ("legacy_param", {"params": [{"id": "accepts_current_members_snapshot"}]}, None),
        ("truthy_legacy_flag", {"hs300_paper_ready": 1}, None),
        ("ordinary", {}, None),
        ("paper_ready_path", {}, tmp_path / "strategies" / "paper_ready" / "legacy.py"),
    ]
    for strategy_id, meta, path in cases:
        strategy = SimpleNamespace(meta=meta, file_path=Path(path) if path else None)
        expected = strategy_id != "ordinary"
        assert StrategyEngine.definition_requires_current_members(strategy, strategy_id) is expected
        assert paper_requires_current_members(strategy, strategy_id) is expected


def test_composite_child_membership_requirement_fails_closed(tmp_path):
    directory = tmp_path / "strategies" / "custom"
    directory.mkdir(parents=True)
    (directory / "legacy_child.py").write_text("""
import polars as pl
META = {
    'id': 'legacy_child', 'name': 'Legacy child',
    'accepts_current_members_snapshot': True,
    'asset_types': ['stock'], 'timeframes': ['1d'],
    'basic_filter': {}, 'params': [], 'scoring': {}, 'limit': 10,
}
def filter(df, params):
    return pl.lit(True)
""", encoding="utf-8")
    (directory / "composite.py").write_text("""
META = {
    'id': 'composite', 'name': 'Composite',
    'asset_types': ['stock'], 'timeframes': ['1d'],
    'children': [{'strategy_id': 'legacy_child', 'weight': 1.0}],
}
EXECUTION_BACKEND = 'composite'
""", encoding="utf-8")
    engine = StrategyEngine(strategy_dirs=[directory])
    day = date.today() - timedelta(days=1)
    frame = pl.DataFrame({"symbol": ["000001.SZ"], "date": [day], "close": [10.0]})
    context = StrategyDataContext(
        asset_type="stock", timeframe="1d", as_of=day, current=frame, history=frame,
    )

    assert engine.requires_current_members("composite") is True
    with pytest.raises(CurrentMembersError, match="当前沪深300成分不可用"):
        engine.run("composite", context, require_current_members=True)


def test_current_universe_uses_official_cache_with_latest_prior_bar(tmp_path):
    from app.market_time import CN_TZ

    directory = tmp_path / "strategies" / "paper_ready"
    directory.mkdir(parents=True)
    (directory / "hs300_probe.py").write_text("""
import polars as pl
META = {
    'id': 'hs300_probe', 'name': 'HS300 probe',
    'accepts_current_members_snapshot': True,
    'asset_types': ['stock'], 'timeframes': ['1d'],
    'basic_filter': {'enabled': False}, 'params': [], 'scoring': {}, 'limit': 10,
}
def filter(df, params):
    return pl.lit(True)
""", encoding="utf-8")
    engine = StrategyEngine(strategy_dirs=[directory])
    now = datetime.now(CN_TZ)
    today = now.date()
    day = today - timedelta(days=1)
    a, b = "000001.SZ", "000002.SZ"
    frame = pl.DataFrame({"symbol": [a, b], "date": [day, day], "close": [10.0, 20.0]})
    context = StrategyDataContext(
        asset_type="stock", timeframe="1d", as_of=day, current=frame, history=frame,
    )
    members = [a, *[f"{600000 + i:06d}.SH" for i in range(299)]]
    cache = tmp_path / "hs300" / "current_members.json"
    cache.parent.mkdir(parents=True)
    cache.write_text(json.dumps({
        "as_of": today.isoformat(), "source": "csindex",
        "fetched_at": now.isoformat(), "count": 300,
        "members": [{"symbol": symbol} for symbol in members],
    }))

    result = engine.run("hs300_probe", context, pool=[a, b], require_current_members=True)

    assert [row["symbol"] for row in result.rows] == [a]
