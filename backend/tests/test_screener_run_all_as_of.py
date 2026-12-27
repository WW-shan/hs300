"""run_all 的 as_of 入参口径 — 与 /custom、/preset 的 `as_of: date` 契约对齐。

/api/screener/custom 与 /api/screener/preset 走 Pydantic 模型 (`as_of: Optional[date]`),
非法日期在入口被拦下; run_all 收的是无类型 dict, 同样的入参会漏进业务层。
本文件锁住三条: 非法字符串被拦、非日期类型被拦、合法日期照常放行。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from types import SimpleNamespace

import polars as pl
import pytest
from fastapi import HTTPException

from app.api import screener as screener_api
from app.hs300.current import CurrentMembersError
from app.services import strategy_cache
from app.strategy.engine import StrategyDataContext

AS_OF = "2026-09-04"


@dataclass
class _FakeResult:
    total: int = 1
    rows: list = field(default_factory=lambda: [{"symbol": "000001.SZ", "close": 1.0}])
    as_of: str = AS_OF


class _FakeEngine:
    def __init__(self):
        self.require_members = False
        self.received_require_current_members = False
        self.raise_on_required_members = True

    def has(self, sid: str) -> bool:
        return sid == "s1"

    def get(self, sid: str):
        return SimpleNamespace(meta={})

    def requires_current_members(self, sid: str, overrides=None) -> bool:
        return self.require_members and sid == "s1"

    def run_all(
        self, context, params_map=None, overrides_map=None, *, strategy_ids=None,
        parallel=True, require_current_members=False,
    ):
        self.received_require_current_members = require_current_members
        if require_current_members and self.raise_on_required_members:
            raise CurrentMembersError("当前沪深300成分不可用")
        return {sid: _FakeResult() for sid in (strategy_ids or [])}


class _FakeService:
    def __init__(self, repo, asset_type="stock"):
        self.repo = repo
        self.asset_type = asset_type

    def latest_date(self):
        return date.fromisoformat(AS_OF)

    def build_strategy_context(self, *args, **kwargs):
        as_of = args[1]
        frame = pl.DataFrame({"symbol": ["000001.SZ"], "date": [as_of], "close": [1.0]})
        return StrategyDataContext(
            asset_type=self.asset_type, timeframe=kwargs.get("timeframe", "1d"),
            as_of=as_of, current=frame, history=frame,
        )


def _request(tmp_path):
    repo = SimpleNamespace(store=SimpleNamespace(data_dir=tmp_path))
    state = SimpleNamespace(repo=repo, strategy_engine=_FakeEngine(), monitor_engine=None)
    return SimpleNamespace(app=SimpleNamespace(state=state))


def _body(as_of):
    return {
        "as_of": as_of,
        "strategy_ids": ["s1"],
        "asset_type": "stock",
        "timeframe": "1d",
    }


@pytest.fixture(autouse=True)
def _fake_service(monkeypatch):
    monkeypatch.setattr(screener_api, "ScreenerService", _FakeService)


@pytest.mark.parametrize("bad", ["not-a-date", "2026-13-01", "2026/09/04"])
def test_malformed_as_of_string_is_rejected(tmp_path, bad):
    with pytest.raises(HTTPException) as excinfo:
        screener_api.run_all(_request(tmp_path), _body(bad))
    assert excinfo.value.status_code == 400


@pytest.mark.parametrize("bad", [20260904, 2026, 1.5, True, False, 0, ["2026-09-04"]])
def test_non_string_as_of_is_rejected_and_never_reaches_cache(tmp_path, bad):
    """JSON 数字等非字符串 as_of 不得被当成日期用作缓存键。

    /preset 的 `as_of: date` 对 int 报 422 (date_from_datetime_inexact),
    run_all 必须同样拦下, 否则 str(as_of) 会把 "20260904" 之类写进 strategy_cache.json,
    与其它入口写的 "2026-09-04" 不是同一口径, 缓存按 as_of 比对时永远失配。
    """
    with pytest.raises(HTTPException) as excinfo:
        screener_api.run_all(_request(tmp_path), _body(bad))
    assert excinfo.value.status_code == 400
    assert strategy_cache.read_cache(tmp_path) in (None, {}) or not (
        strategy_cache.read_cache(tmp_path) or {}
    ).get("results")


def test_valid_as_of_still_runs_and_writes_iso_cache(tmp_path):
    resp = screener_api.run_all(_request(tmp_path), _body(AS_OF))
    assert resp["as_of"] == AS_OF
    assert resp["results"]["s1"]["total"] == 1
    assert (strategy_cache.read_cache(tmp_path) or {}).get("as_of") == AS_OF


def test_missing_as_of_falls_back_to_latest_date(tmp_path):
    resp = screener_api.run_all(_request(tmp_path), _body(None))
    assert resp["as_of"] == AS_OF


def test_empty_as_of_with_explicit_pool_still_requires_current_members(tmp_path, monkeypatch):
    request = _request(tmp_path)
    engine = request.app.state.strategy_engine
    engine.require_members = True
    monkeypatch.setattr(screener_api, "_scope_pool", lambda pool, *_args: pool)

    with pytest.raises(HTTPException) as excinfo:
        screener_api.run_all(
            request,
            {**_body(""), "pool": ["000001.SZ"]},
        )

    assert engine.received_require_current_members is True
    assert excinfo.value.status_code == 503


def test_current_members_change_during_screener_run_discards_result(tmp_path, monkeypatch):
    request = _request(tmp_path)
    engine = request.app.state.strategy_engine
    engine.require_members = True
    engine.raise_on_required_members = False
    snapshots = iter([["000001.SZ"], ["000002.SZ"]])

    def changing_scope(pool, hs300, _asset_type="stock"):
        return next(snapshots) if hs300 else pool

    monkeypatch.setattr(screener_api, "_scope_pool", changing_scope)

    with pytest.raises(HTTPException) as excinfo:
        screener_api.run_all(request, _body(None))

    assert excinfo.value.status_code == 503
    assert "成分已更新" in str(excinfo.value.detail)


@pytest.mark.parametrize("endpoint", ["custom", "batch"])
@pytest.mark.parametrize("pool", [None, ["000001.SZ"], ["000001.SZ", "000002.SZ"]])
def test_explicit_hs300_rechecks_original_pool_after_calculation(tmp_path, monkeypatch, endpoint, pool):
    from app.hs300 import current

    request = _request(tmp_path)
    members = ["000001.SZ"]
    monkeypatch.setattr(current, "current_symbols", lambda: list(members))

    def run(*args, **kwargs):
        # 既覆盖原成员全部调出，也覆盖只调入新成员、旧交集未减少。
        members[:] = ["000002.SZ"] if pool == ["000001.SZ"] else ["000001.SZ", "000002.SZ"]
        return _FakeResult() if endpoint == "custom" else {"s1": _FakeResult()}

    monkeypatch.setattr(_FakeService, "run", run, raising=False)
    monkeypatch.setattr(request.app.state.strategy_engine, "run_all", run)
    with pytest.raises(HTTPException) as error:
        if endpoint == "custom":
            req = screener_api.CustomRequest(conditions=["close > 0"], hs300=True, pool=pool)
            screener_api.run_custom(req, request)
        else:
            screener_api.run_all(request, {**_body(AS_OF), "hs300": True, "pool": pool})
    assert error.value.status_code == 503
    assert "成分已更新" in error.value.detail
    assert not (strategy_cache.read_cache(tmp_path) or {}).get("results")


def test_undated_minute_run_reports_the_minute_partition_it_actually_uses(tmp_path):
    req = _request(tmp_path)
    req.app.state.repo.latest_minute_date_global = lambda: date(2026, 9, 3)
    resp = screener_api.run_all(req, {**_body(None), "timeframe": "1m"})
    assert resp["as_of"] == "2026-09-03"
    assert resp["results"]["s1"]["as_of"] == resp["as_of"]
