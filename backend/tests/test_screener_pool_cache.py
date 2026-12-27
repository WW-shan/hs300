"""pool 过滤的单跑不得污染全局策略缓存。

strategy_cache.json 的键只有 as_of + strategy_id, 没有 pool 维度。HS300 预设用
pool 收窄候选集后若照常写缓存, /cached 与策略卡片会把池内结果当成全市场结果展示。
"""
from __future__ import annotations

from datetime import date
from types import SimpleNamespace

from app.api import screener as screener_api
from app.services import strategy_cache


class _Svc:
    def latest_date(self):
        return date(2026, 9, 10)

    def coverage_warnings(self, as_of, *, required_bars=None):
        return []

    def build_strategy_context(self, engine, as_of, strategy_ids, **kwargs):
        from app.strategy.engine import StrategyDataContext

        return StrategyDataContext("stock", "1d", as_of)


class _Engine:
    def has(self, strategy_id):
        return strategy_id == "s1"

    def get(self, strategy_id):
        return SimpleNamespace(meta={"id": strategy_id})

    def run(self, strategy_id, context, **kwargs):
        from app.services.screener import ScreenerResult
        return ScreenerResult(as_of=context.as_of, strategy=strategy_id)


def _request(tmp_path):
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
        repo=SimpleNamespace(store=SimpleNamespace(data_dir=tmp_path)),
        strategy_engine=_Engine(),
    )))


def _prepare(monkeypatch, tmp_path):
    monkeypatch.setattr(screener_api, "ScreenerService", lambda *a, **k: _Svc())
    monkeypatch.setattr(screener_api, "_load_ext_value_maps", lambda *a, **k: {})
    monkeypatch.setattr(screener_api.strategy_config, "load_override", lambda *a: {})
    strategy_cache.write_cache(
        tmp_path, "2026-09-10",
        {"s1": {"total": 300, "as_of": "2026-09-10", "rows": [{"symbol": "600519.SH"}]}},
    )


def test_pool_filtered_run_preset_keeps_canonical_cache(monkeypatch, tmp_path):
    _prepare(monkeypatch, tmp_path)

    resp = screener_api.run_preset(
        screener_api.PresetRequest(
            strategy_id="s1", as_of=date(2026, 9, 10), pool=["600519.SH"],
        ),
        _request(tmp_path),
    )

    assert resp["total"] == 0  # 请求本身按 pool 计算
    cached = strategy_cache.read_cache(tmp_path)
    assert cached["results"]["s1"]["total"] == 300  # 全局缓存未被池内结果覆盖


def test_unfiltered_run_preset_still_updates_cache(monkeypatch, tmp_path):
    _prepare(monkeypatch, tmp_path)

    screener_api.run_preset(
        screener_api.PresetRequest(strategy_id="s1", as_of=date(2026, 9, 10)),
        _request(tmp_path),
    )

    cached = strategy_cache.read_cache(tmp_path)
    assert cached["results"]["s1"]["total"] == 0


def test_scoped_preset_and_batch_rank_inside_current_members_without_cache_leaks(monkeypatch, tmp_path):
    import polars as pl

    from app.hs300 import current
    from app.services.screener import ScreenerResult
    from app.strategy.engine import StrategyDataContext

    _prepare(monkeypatch, tmp_path)
    stocks = ["600519.SH", "600000.SH"]
    selected = stocks[:1]
    monkeypatch.setattr(current, "current_symbols", lambda: selected)
    panel = pl.DataFrame({"symbol": stocks, "amount": [1, 100]})
    ctx = StrategyDataContext("stock", "1d", date(2026, 9, 10), current=panel, history=panel)
    monkeypatch.setattr(_Svc, "build_strategy_context", lambda *a, **k: ctx)
    request = _request(tmp_path)
    engine = request.app.state.strategy_engine
    out = []

    def run(sid, context, **kwargs):
        top = context.history.sort("amount").tail(1).to_dicts()
        out.append(top[0]["symbol"])
        return ScreenerResult(as_of=context.as_of, strategy=sid, rows=top, total=1)

    engine.run = run
    engine.run_all = lambda context, **kw: {"s1": run("s1", context)}
    req = screener_api.PresetRequest(strategy_id="s1", as_of=ctx.as_of, hs300=True, ensure=True)
    for i, member in enumerate(stocks):
        selected[:] = [member]
        one = screener_api.run_preset(req, request)
        assert one["rows"][0]["symbol"] == member
        batch = screener_api.run_all(request, {
            "strategy_ids": ["s1"], "hs300": True, "as_of": str(ctx.as_of), "ensure": True,
        })
        assert batch["results"]["s1"]["rows"][0]["symbol"] == member
        assert len(out) == 2 * (i + 1)
        assert strategy_cache.read_cache(tmp_path)["results"]["s1"]["total"] == 300
    assert ctx.history.height == 2


def test_non_stock_pool_and_empty_intersection_are_rejected(monkeypatch):
    import pytest
    from fastapi import HTTPException

    from app.hs300 import current

    monkeypatch.setattr(current, "current_symbols", lambda: ["600519.SH"])
    for pool, asset_type in [(None, "etf"), (["000001.SZ"], "stock"), ([], "stock")]:
        with pytest.raises(HTTPException) as error:
            screener_api._scope_pool(pool, True, asset_type)
        assert error.value.status_code == 422


def test_cached_preset_rechecks_members_for_each_request(monkeypatch, tmp_path):
    import pytest
    from fastapi import HTTPException

    from app.hs300 import current

    _prepare(monkeypatch, tmp_path)
    request = _request(tmp_path)
    req = screener_api.PresetRequest(strategy_id="s1", hs300=True, ensure=True)
    original = ["600519.SH"]
    snapshots = iter([original, original, original, ["600000.SH"]])
    monkeypatch.setattr(current, "current_symbols", lambda: next(snapshots))
    assert screener_api.run_preset(req, request)["total"] == 0
    with pytest.raises(HTTPException) as error:
        screener_api.run_preset(req, request)
    assert error.value.status_code == 503
    assert strategy_cache.read_cache(tmp_path)["results"]["s1"]["total"] == 300
