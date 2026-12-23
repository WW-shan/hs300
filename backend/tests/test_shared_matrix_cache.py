"""run_all 共享矩阵的进程级复用 (engine.build_shared_matrix 缓存)。

矩阵 = 纯函数(history 窗口, 字段并集), 数组构建后只读 — 同指纹直接复用免重建
(全市场矩阵构建数秒)。指纹含 enriched generation + 窗口范围, 数据/窗口变化
自动失效; generation 未知 (分钟/ETF/测试数据) 时 fail-closed 不缓存。
"""
from __future__ import annotations

from dataclasses import replace
from datetime import date
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from app.strategy.engine import (
    CompositeChild,
    CompositeSpec,
    StrategyDataContext,
    StrategyDef,
    StrategyEngine,
    scope_strategy_context,
)


class _FakeMatrixStrategy:
    """最小 matrix_strategy: 只暴露字段依赖接口。"""

    def __init__(self, fields: set[str]) -> None:
        self._fields = fields

    def required_fields(self) -> set[str]:
        return set(self._fields)

    def required_fields_for_params(self, params: dict | None = None) -> set[str]:
        return set()

    def required_warmup_bars(self, params: dict) -> int:
        return 2


def _matrix_def(sid: str, fields: set[str]) -> StrategyDef:
    return StrategyDef(
        meta={"id": sid, "name": sid, "timeframes": ["1d"], "asset_types": ["stock"]},
        basic_filter={},
        entry_signals=[],
        exit_signals=[],
        stop_loss=None,
        trailing_stop=None,
        trailing_take_profit_activate=None,
        trailing_take_profit_drawdown=None,
        max_hold_days=None,
        filter_fn=None,
        filter_history_fn=None,
        lookback_days=5,
        source="custom",
        execution_backend="matrix_native",
        matrix_strategy=_FakeMatrixStrategy(fields),
    )


def _history(days: int = 6) -> pl.DataFrame:
    syms = ["600000.SH", "000001.SZ"]
    rows = []
    for d in range(days):
        for s in syms:
            rows.append({
                "symbol": s, "name": s, "date": date(2026, 3, 2 + d),
                "open": 10.0, "high": 11.0, "low": 9.0,
                "close": 10.0 + d, "volume": 1000.0 + d,
            })
    return pl.DataFrame(rows)


def _engine_with(sid: str, fields: set[str]) -> StrategyEngine:
    engine = StrategyEngine(strategy_dirs=[Path("/nonexistent")])
    engine._strategies[sid] = _matrix_def(sid, fields)
    return engine


def _ctx(history: pl.DataFrame, generation: str | None) -> StrategyDataContext:
    return StrategyDataContext(
        asset_type="stock", timeframe="1d", as_of=date(2026, 3, 7),
        current=None, history=history, data_generation=generation,
    )


def test_same_fingerprint_returns_cached_matrix():
    engine = _engine_with("m1", {"close", "volume"})
    hist = _history()
    m1 = engine.build_shared_matrix(_ctx(hist, "g1"), [("m1", engine.get("m1"))])
    m2 = engine.build_shared_matrix(_ctx(hist, "g1"), [("m1", engine.get("m1"))])
    assert m1 is not None and m2 is not None
    assert m1 is m2, "同指纹应命中缓存返回同一对象"
    assert engine._shared_matrix_cache, "缓存应有一条记录"


def test_same_height_member_change_invalidates_shared_matrix_but_pool_order_does_not():
    engine = _engine_with("m1", {"close"})
    selected = [("m1", engine.get("m1"))]
    ctx = _ctx(_history(), "g1")
    old = scope_strategy_context(ctx, ["600000.SH", "600001.SH"])
    again = scope_strategy_context(ctx, ["600001.SH", "600000.SH", "600000.SH"])
    new = scope_strategy_context(ctx, ["000001.SZ", "600001.SH"])
    assert new.history.height == old.history.height
    first = engine.build_shared_matrix(old, selected)
    assert engine.build_shared_matrix(again, selected) is first
    second = engine.build_shared_matrix(new, selected)
    assert first.symbols == ("600000.SH",)
    assert second.symbols == ("000001.SZ",)
    assert engine.build_shared_matrix(new, selected) is second
    assert engine.build_shared_matrix(ctx, selected).symbols == ("000001.SZ", "600000.SH")


def test_realtime_matrix_scope_change_with_unchanged_live_symbols():
    engine = _engine_with("m1", {"close"})
    ctx = _ctx(_history(), "g1")
    ctx.current = ctx.history.filter((pl.col("date") == ctx.as_of) & (pl.col("symbol") == "600000.SH"))
    old = scope_strategy_context(ctx, ["600000.SH", "000001.SZ"])
    new = scope_strategy_context(ctx, ["600000.SH"])
    first = engine.prepare_realtime_matrix(old, ["m1"])
    second = engine.prepare_realtime_matrix(new, ["m1"])
    assert first.symbols == ("000001.SZ", "600000.SH")
    assert second.symbols == ("600000.SH",)


def test_cached_matrix_equals_freshly_built():
    """对拍: 缓存命中对象与绕过缓存现建的对象逐元素相等 (纯优化承诺)。"""
    engine = _engine_with("m1", {"close", "volume"})
    hist = _history()
    cached = engine.build_shared_matrix(_ctx(hist, "g1"), [("m1", engine.get("m1"))])
    with engine._realtime_matrix_lock:
        engine._shared_matrix_cache.clear()
    fresh = engine.build_shared_matrix(_ctx(hist, "g1"), [("m1", engine.get("m1"))])
    assert cached is not fresh
    np.testing.assert_array_equal(cached.close, fresh.close)
    np.testing.assert_array_equal(cached.volume, fresh.volume)
    assert cached.symbols == fresh.symbols
    assert cached.timestamp_labels == fresh.timestamp_labels


def test_shared_and_live_matrices_include_configured_composite_and_parameter_fields():
    engine = _engine_with("single", {"close"})
    engine._strategies["child"] = _matrix_def("child", {"turnover_rate"})
    engine._strategies["blend"] = replace(
        _matrix_def("blend", set()), execution_backend="composite", matrix_strategy=None,
        composite=CompositeSpec(children=(CompositeChild("single", 1.0),)),
    )
    engine.get("child").matrix_strategy.required_fields_for_params = lambda p: {p["by"]} if "by" in p else set()
    engine._override_loader = lambda sid: {"params": {"by": "amount"}} if sid == "child" else {}
    overrides = {"blend": {"children": [{"strategy_id": "child"}]}}
    history = _history().with_columns(turnover_rate=pl.lit(0.07), amount=pl.lit(50.0))
    ctx = _ctx(history, "g1")
    ctx.current = history.filter(pl.col("date") == ctx.as_of)
    ids = ["single", "blend"]
    shared = engine.build_shared_matrix(ctx, [(sid, engine.get(sid)) for sid in ids], overrides_map=overrides)
    live = engine.prepare_realtime_matrix(ctx, ids, overrides_map=overrides)
    for market in (shared, live):
        assert {"turnover_rate", "amount"} <= set(market.fields)
    direct = engine.build_shared_matrix(
        ctx, [("child", engine.get("child"))], overrides_map={"child": {"params": {"by": "amount"}}},
    )
    assert "amount" in direct.fields


def test_field_union_change_rebuilds():
    engine = _engine_with("m1", {"close"})
    engine._strategies["m2"] = _matrix_def("m2", {"momentum_20d"})
    hist = _history()
    small = engine.build_shared_matrix(
        _ctx(hist, "g1"), [("m1", engine.get("m1"))]
    )
    union = engine.build_shared_matrix(
        _ctx(hist, "g1"),
        [("m1", engine.get("m1")), ("m2", engine.get("m2"))],
    )
    assert small is not union, "字段并集变化必须重建"
    assert "momentum_20d" not in small.fields
    # 回到小子集: 指纹不同于并集 → 又一次重建 (缓存只保留最近一份)
    again = engine.build_shared_matrix(_ctx(hist, "g1"), [("m1", engine.get("m1"))])
    assert again is not union


def test_generation_change_rebuilds():
    engine = _engine_with("m1", {"close"})
    hist = _history()
    m1 = engine.build_shared_matrix(_ctx(hist, "g1"), [("m1", engine.get("m1"))])
    m2 = engine.build_shared_matrix(_ctx(hist, "g2"), [("m1", engine.get("m1"))])
    assert m1 is not m2, "enriched 换代后旧矩阵必须失效"


def test_window_change_rebuilds():
    """不同 lookback 的 history 窗口不可混用同一矩阵。"""
    engine = _engine_with("m1", {"close"})
    m1 = engine.build_shared_matrix(_ctx(_history(6), "g1"), [("m1", engine.get("m1"))])
    m2 = engine.build_shared_matrix(_ctx(_history(4), "g1"), [("m1", engine.get("m1"))])
    assert m1 is not m2
    assert len(m1.timestamp_labels) == 6
    assert len(m2.timestamp_labels) == 4


def test_no_generation_disables_cache():
    """generation 未知 (分钟/ETF/测试): fail-closed 不缓存, 保持旧行为。"""
    engine = _engine_with("m1", {"close"})
    hist = _history()
    m1 = engine.build_shared_matrix(_ctx(hist, None), [("m1", engine.get("m1"))])
    m2 = engine.build_shared_matrix(_ctx(hist, None), [("m1", engine.get("m1"))])
    assert m1 is not None and m2 is not None
    assert m1 is not m2
    assert not engine._shared_matrix_cache


def test_remove_strategy_clears_cache():
    engine = _engine_with("m1", {"close"})
    hist = _history()
    engine.build_shared_matrix(_ctx(hist, "g1"), [("m1", engine.get("m1"))])
    assert engine._shared_matrix_cache
    engine.unregister("m1")
    assert not engine._shared_matrix_cache, "删除策略应清空共享矩阵缓存"


def test_realtime_matrix_initial_build_and_refresh_agree_on_live_price():
    engine = _engine_with("m1", {"raw_close"})
    ctx = _ctx(_history(), "g1")
    ctx.current = ctx.history.filter(pl.col("date") == ctx.as_of)
    for _ in range(2):
        matrix = engine.prepare_realtime_matrix(ctx, ["m1"])
        assert np.isnan(matrix.fields["raw_close"][:-1]).all()
        np.testing.assert_array_equal(matrix.fields["raw_close"][-1], matrix.close[-1])
    assert "raw_close" not in ctx.current.columns


@pytest.mark.parametrize("warm", [False, True])
@pytest.mark.parametrize("days", [
    [date(2026, 3, 6)] * 2, [date(2026, 3, 8)] * 2,
    [date(2026, 3, 6), date(2026, 3, 7)], [None, date(2026, 3, 7)],
])
def test_realtime_rejects_off_day_or_mixed_snapshots_before_pricing_history(days, warm):
    engine = _engine_with("m1", {"raw_close"})
    ctx = _ctx(_history(), "g1")
    ctx.current = ctx.history.tail(2)
    if warm:
        engine.prepare_realtime_matrix(ctx, ["m1"])
    stats = engine.realtime_matrix_stats("stock:1d")
    broken = replace(ctx, current=ctx.current.with_columns(pl.Series("date", days)))
    with pytest.raises(ValueError, match="realtime matrix current"):
        engine.prepare_realtime_matrix(broken, ["m1"])
    assert engine.realtime_matrix_stats("stock:1d") == stats


def test_realtime_matrix_never_reads_future_history_or_reuses_yesterdays_live_prices():
    engine = _engine_with("m1", {"raw_close"})
    history = _history(7)
    ctx = _ctx(history, "g1")
    ctx.current = history.filter(pl.col("date") == ctx.as_of)
    first = engine.prepare_realtime_matrix(ctx, ["m1"])
    assert first.timestamp_labels[-1] == "2026-03-07"
    np.testing.assert_array_equal(first.field("raw_close")[-1], [15.0, 15.0])

    # 除权后重新投影完成态历史。昨天盘中的最后一笔不能充当今天的历史收盘。
    corrected = history.with_columns(close=pl.lit(8.0), raw_close=pl.lit(16.0))
    new = replace(ctx, as_of=date(2026, 3, 8), current=history.tail(2), history=corrected)
    for context in (new, replace(new, history=None)):
        market = engine.prepare_realtime_matrix(context, ["m1"])
        np.testing.assert_array_equal(market.close[-2], [8.0, 8.0])
        np.testing.assert_array_equal(market.field("raw_close")[-2], [16.0, 16.0])
        np.testing.assert_array_equal(market.field("raw_close")[-1], [16.0, 16.0])


def test_realtime_matrix_out_of_order_bar_cannot_rebuild_over_newer_snapshot():
    engine = _engine_with("m1", {"raw_close"})
    history = _history().with_columns(datetime=pl.col("date").cast(pl.Datetime).dt.offset_by("9h30m"))
    ctx = _ctx(history, "g1")
    ctx.current = history.tail(2).with_columns(datetime=pl.col("datetime").dt.offset_by("5m"))
    engine.prepare_realtime_matrix(ctx, ["m1"])
    with pytest.raises(ValueError, match="older"):
        engine.prepare_realtime_matrix(replace(ctx, current=history.tail(2)), ["m1"])
    assert engine.realtime_matrix_stats("stock:1d")["build_count"] == 1
