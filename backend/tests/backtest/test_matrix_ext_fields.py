"""矩阵回测的扩展数据字段注入 — 对齐 / 缺失补空 / 模式拦截 / 叠加条件联动。

背景: enriched parquet 只落 14 个存储列 (扩展列按设计不落盘), 扩展时序数值
字段由引擎在矩阵加载后按 (日期, 标的) 骨架现场 join (attach_matrix_ext_fields),
与财务因子 attach_matrix_fundamental_fields 同构。设计对齐 docs/features.md
「第三方数据接入」与 strategy.py 叠加条件矩阵列的注入约定。
"""
from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import polars as pl
import pytest

from app.backtest.engine import BacktestEngine
from app.backtest.matrix import MatrixCacheProfile
from app.config import settings
from app.factors.ext_factors import (
    numeric_timeseries_ext_columns,
)
from app.tickflow.repository import DataStore, KlineRepository

SYMS = ["600001.SH", "600002.SH"]
DATES = [date(2026, 1, 5), date(2026, 1, 6), date(2026, 1, 7), date(2026, 1, 8)]
EXT_COL = "ext_ext_demo_rank"      # ext_column_name("ext_demo", "rank")
SNAP_COL = "ext_ext_snapdemo_heat"  # 快照模式数值列 — 必须被拒
STR_COL = "ext_ext_demo_sname"      # 字符串列 — 必须被拒


def _write_enriched(data_dir: Path) -> None:
    for offset, d in enumerate(DATES):
        rows = []
        for i, sym in enumerate(SYMS):
            close = 10.0 + i + offset
            rows.append({
                "symbol": sym, "date": d,
                "open": close, "high": close * 1.01, "low": close * 0.99, "close": close,
                "volume": 1000.0, "amount": close * 100000.0,
                "raw_close": close, "raw_high": close * 1.01, "raw_low": close * 0.99,
                "turnover_rate": 1.0 + i,
                "consecutive_limit_ups": 0, "consecutive_limit_downs": 0,
            })
        part = data_dir / "kline_daily_enriched" / f"date={d.isoformat()}"
        part.mkdir(parents=True)
        pl.DataFrame(rows).write_parquet(part / "part.parquet")
    inst = data_dir / "instruments"
    inst.mkdir(parents=True)
    pl.DataFrame({
        "symbol": SYMS, "name": ["甲", "乙"],
        "total_shares": [1e9, 1e9], "float_shares": [1e9, 1e9],
    }).write_parquet(inst / "part.parquet")


def _write_ext_config(data_dir: Path, config_id: str, mode: str, fields: list[dict]) -> None:
    cfg_dir = data_dir / "ext_data" / config_id
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "config.json").write_text(json.dumps({
        "id": config_id, "label": config_id, "mode": mode, "fields": fields,
        "symbol_map": {"type": "mapped", "col": "symbol"},
    }, ensure_ascii=False), encoding="utf-8")


def _write_ext_timeseries(data_dir: Path, rows: list[dict]) -> None:
    """rows: [{symbol, date, rank, sname}] — 缺行即缺失组合 (期望 NaN)。"""
    by_date: dict[str, list[dict]] = {}
    for r in rows:
        by_date.setdefault(r["date"], []).append(r)
    ts = data_dir / "ext_data" / "ext_demo" / "timeseries"
    ts.mkdir(parents=True)
    for d, day_rows in by_date.items():
        part = ts / f"date={d}"
        part.mkdir(parents=True)
        pl.DataFrame(day_rows).write_parquet(part / "part.parquet")


@pytest.fixture()
def data_dir(tmp_path: Path) -> Path:
    _write_enriched(tmp_path)
    _write_ext_config(tmp_path, "ext_demo", "timeseries", [
        {"name": "rank", "dtype": "int", "label": "排名"},
        {"name": "sname", "dtype": "string", "label": "名称"},
    ])
    _write_ext_config(tmp_path, "ext_snapdemo", "snapshot", [
        {"name": "heat", "dtype": "float", "label": "热度"},
    ])
    # 数据布局: 600001 全 4 天有排名; 600002 只有前 2 天 (后 2 天缺失 → NaN);
    # 1/5 顺带带字符串列验证只注入数值。
    rows = []
    for k, d in enumerate(DATES):
        # 600001: 首日 15 (区间外), 其余 50 (20<50<=100 命中叠加区间)
        rows.append({"symbol": SYMS[0], "date": d.isoformat(), "rank": 15 if k == 0 else 50, "sname": "甲"})
    for d in DATES[:2]:
        rows.append({"symbol": SYMS[1], "date": d.isoformat(), "rank": 150, "sname": "乙"})
    _write_ext_timeseries(tmp_path, rows)
    return tmp_path


def _engine(data_dir: Path) -> BacktestEngine:
    return BacktestEngine(KlineRepository(DataStore(data_dir)))


def _plan(matrix_extra: frozenset[str]) -> SimpleNamespace:
    return SimpleNamespace(
        execution_backend="matrix_native",
        base_columns=frozenset({"turnover_rate"}),
        instrument_columns=frozenset(),
        matrix_columns=matrix_extra,
        fundamental_columns=frozenset(),
    )


def test_numeric_timeseries_columns_filter(data_dir: Path):
    cols = numeric_timeseries_ext_columns(data_dir)
    assert EXT_COL in cols
    assert SNAP_COL not in cols   # 快照模式排除 (回看历史 = 未来函数)
    assert STR_COL not in cols    # 字符串列不进矩阵


def test_matrix_load_attaches_ext_fields_aligned(data_dir: Path):
    engine = _engine(data_dir)
    market = engine.load_market_data_matrix_for_backtest(
        None, DATES[0], DATES[-1], _plan(frozenset({EXT_COL})),
    )
    assert EXT_COL in market.fields
    arr = np.asarray(market.fields[EXT_COL])
    assert arr.shape == (len(DATES), len(SYMS))
    labels = list(market.timestamp_labels)
    syms = list(market.symbols)
    i0, j0 = labels.index(DATES[0].isoformat()), syms.index(SYMS[0])
    j1 = syms.index(SYMS[1])
    assert arr[i0, j0] == pytest.approx(15.0)          # 600001 首日排名 15
    assert arr[labels.index(DATES[-1].isoformat()), j1] != arr[labels.index(DATES[-1].isoformat()), j1]  # 600002 末日缺失 → NaN
    assert arr[labels.index(DATES[1].isoformat()), j1] == pytest.approx(150.0)
    # 基础列照常来自 parquet
    assert "turnover_rate" in market.fields
    # 数组只读 (frozen 副本约定, 同财务因子)
    with pytest.raises(ValueError):
        arr[0, 0] = 1.0


def test_matrix_load_rejects_snapshot_or_unknown_ext(data_dir: Path):
    engine = _engine(data_dir)
    with pytest.raises(ValueError, match=r"不可用于矩阵回测"):
        engine.load_market_data_matrix_for_backtest(
            None, DATES[0], DATES[-1], _plan(frozenset({SNAP_COL})),
        )
    with pytest.raises(ValueError, match=r"不可用于矩阵回测"):
        engine.load_market_data_matrix_for_backtest(
            None, DATES[0], DATES[-1], _plan(frozenset({"ext_ext_demo_ranks"})),  # 拼错的名
        )


def test_overlay_mask_on_ext_field(data_dir: Path):
    """端到端语义: 叠加条件在注入后的 ext 字段上评估, NaN 不命中。"""
    from app.backtest.strategy import StrategyBacktestService

    engine = _engine(data_dir)
    market = engine.load_market_data_matrix_for_backtest(
        None, DATES[0], DATES[-1], _plan(frozenset({EXT_COL})),
    )
    mask, err = StrategyBacktestService._overlay_matrix_mask(market, [
        {"left": EXT_COL, "op": ">", "right": "20", "leftDays": 0, "rightDays": 0},
        {"left": EXT_COL, "op": "<=", "right": "100", "leftDays": 0, "rightDays": 0},
    ])
    assert err is None and mask is not None
    arr = np.asarray(market.fields[EXT_COL])
    # 掩码与数组逐元素一致: 15 命中 (20<15? 不 — 15>20 为假!)
    np.testing.assert_array_equal(mask, (arr > 20) & (arr <= 100))
    # 正命中样本: 600001 第 2~4 天 (rank=50) 命中, 首日 15 与 600002 全部不命中
    assert mask[1, 0] and mask[2, 0] and mask[3, 0]
    assert not mask[0, 0] and not mask.all(axis=0)[1]


def test_attach_requires_existing_data(data_dir: Path):
    """配置存在但数据全空 → 明确报错而非静默全 NaN (fail-closed)。"""
    empty_dir = data_dir / "ext_data" / "ext_empty"
    empty_dir.mkdir(parents=True)
    (empty_dir / "config.json").write_text(json.dumps({
        "id": "ext_empty", "label": "e", "mode": "timeseries",
        "fields": [{"name": "v", "dtype": "float"}],
        "symbol_map": {"type": "mapped", "col": "symbol"},
    }), encoding="utf-8")
    engine = _engine(data_dir)
    with pytest.raises(ValueError, match=r"扩展字段数据不可用"):
        engine.load_market_data_matrix_for_backtest(
            None, DATES[0], DATES[-1], _plan(frozenset({"ext_ext_empty_v"})),
        )


# ---------------------------------------------------------------
# 端到端: 矩阵策略 + 扩展叠加条件真实回测 (回归: SignalMatrix 只读修复)
# ---------------------------------------------------------------

_ALWAYS_ENTRY_STRATEGY = '''import numpy as np
from app.backtest.matrix import make_signal_matrix

META = {
    "id": "ext_overlay_probe",
    "name": "ext叠加探针",
    "asset_types": ["stock"],
    "timeframes": ["1d"],
    "params": [],
    "scoring": {},
    "required_features": ["open", "high", "low", "close", "volume"],
}
EXECUTION_BACKEND = "matrix_native"
ENTRY_SIGNALS = []
EXIT_SIGNALS = []
STOP_LOSS = None
MAX_HOLD_DAYS = 1

class AlwaysEntry:
    def required_fields(self):
        return frozenset({"open", "high", "low", "close", "volume"})
    def required_warmup_bars(self, params):
        return 1
    def compute_signals(self, market, params):
        entry = np.ones(market.shape, dtype=np.uint8)
        return make_signal_matrix(market.shape, entry=entry)

MATRIX_STRATEGY = AlwaysEntry()
'''


def _write_strategy(data_dir: Path) -> None:
    sd = data_dir / "strategies" / "custom"
    sd.mkdir(parents=True, exist_ok=True)
    (sd / "ext_overlay_probe.py").write_text(_ALWAYS_ENTRY_STRATEGY, encoding="utf-8")


def _service_for(data_dir: Path):
    from app.backtest.strategy import StrategyBacktestService, StrategyEngine

    _write_strategy(data_dir)
    engine = StrategyEngine(strategy_dirs=[data_dir / "strategies" / "custom"])
    return StrategyBacktestService(BacktestEngine(KlineRepository(DataStore(data_dir))), engine)


def _ext_overlay_conditions() -> list[dict]:
    return [{"left": EXT_COL, "op": "<=", "right": "100", "leftDays": 0, "rightDays": 0}]


def test_matrix_backtest_runs_with_ext_overlay(data_dir: Path):
    """扩展叠加条件端到端: 全命中版本正常出信号 (回归 SignalMatrix 只读修复)。"""
    from app.backtest.strategy import StrategyBacktestConfig

    service = _service_for(data_dir)
    res = service.run(StrategyBacktestConfig(
        strategy_id="ext_overlay_probe", symbols=None,
        start=DATES[0], end=DATES[-1],
        overrides={
            "basic_filter": {"enabled": False},   # 合成小盘股过不了默认市值过滤
            "overlay_filter": _ext_overlay_conditions(),
        },
        matching="close_t", fees_pct=0, slippage_bps=0, max_positions=2,
    ))
    assert res.error is None, res.error
    assert (res.stats.get("n_trades") or 0) > 0


def test_matrix_backtest_ext_overlay_can_block_all(data_data_dir=None):
    """反证过滤真实生效: 永不满足的叠加条件 → 无买入信号。"""
    import tempfile

    from app.backtest.strategy import StrategyBacktestConfig
    with tempfile.TemporaryDirectory() as td:
        data_dir = Path(td)
        _write_enriched(data_dir)
        _write_ext_config(data_dir, "ext_demo", "timeseries", [
            {"name": "rank", "dtype": "int", "label": "排名"},
            {"name": "sname", "dtype": "string", "label": "名称"},
        ])
        rows = [
            {"symbol": SYMS[0], "date": d.isoformat(), "rank": 15, "sname": "甲"}
            for d in DATES
        ] + [
            {"symbol": SYMS[1], "date": d.isoformat(), "rank": 150, "sname": "乙"}
            for d in DATES[:2]
        ]
        _write_ext_timeseries(data_dir, rows)
        service = _service_for(data_dir)
        res = service.run(StrategyBacktestConfig(
            strategy_id="ext_overlay_probe", symbols=None,
            start=DATES[0], end=DATES[-1],
            overrides={
                "basic_filter": {"enabled": False},
                "overlay_filter": [
                    {"left": EXT_COL, "op": ">", "right": "1000", "leftDays": 0, "rightDays": 0},
                ],
            },
            matching="close_t", fees_pct=0, slippage_bps=0, max_positions=2,
        ))
        assert res.error is not None and "未产生买入信号" in res.error


REMOVED_EXT_COL = "ext_ext_rq_ths_rank"


def _service_with_other_ext_strategy(data_dir: Path, field: str):
    from app.backtest.strategy import StrategyBacktestService, StrategyEngine

    _write_strategy(data_dir)
    source = _ALWAYS_ENTRY_STRATEGY.replace(
        '"id": "ext_overlay_probe"', '"id": "legacy_ext_scoring"',
    ).replace('"scoring": {}', f'"scoring": {{"{field}": 1.0}}')
    path = data_dir / "strategies" / "custom" / "legacy_ext_scoring.py"
    path.write_text(source, encoding="utf-8")
    strategies = StrategyEngine(strategy_dirs=[path.parent])
    assert strategies.has("legacy_ext_scoring"), strategies.load_errors()
    return StrategyBacktestService(_engine(data_dir), strategies)


@pytest.mark.parametrize("field", [EXT_COL, REMOVED_EXT_COL])
def test_shared_disk_profile_excludes_other_strategy_ext_columns(data_dir, monkeypatch, field):
    from app.backtest.strategy import build_matrix_cache_profile

    monkeypatch.setattr(settings, "data_dir", data_dir)
    service = _service_with_other_ext_strategy(data_dir, field)
    profile = build_matrix_cache_profile(service.strategy_engine, "stock")
    assert not any(name.startswith("ext_") for name in profile.field_columns)
    assert "close" in profile.field_columns


@pytest.mark.parametrize("field", [EXT_COL, REMOVED_EXT_COL])
@pytest.mark.parametrize("disk_cache", [True, False])
def test_other_strategy_ext_dependency_cannot_break_healthy_backtest(data_dir, monkeypatch, field, disk_cache):
    from app.backtest.strategy import StrategyBacktestConfig

    monkeypatch.setattr(settings, "data_dir", data_dir)
    monkeypatch.setattr(settings, "backtest_matrix_disk_cache_enabled", disk_cache)
    service = _service_with_other_ext_strategy(data_dir, field)
    source = data_dir / "strategies" / "custom" / "legacy_ext_scoring.py"
    before = source.read_bytes()
    result = service.run(StrategyBacktestConfig(
        strategy_id="ext_overlay_probe", symbols=None, start=DATES[0], end=DATES[-1],
        overrides={"basic_filter": {"enabled": False}},
        matching="close_t", fees_pct=0, slippage_bps=0, max_positions=2,
    ))
    assert result.error is None, result.error
    assert result.stats["n_trades"] > 0
    assert source.read_bytes() == before


def test_matrix_loader_filters_ext_columns_from_supplied_cache_profile(data_dir, monkeypatch):
    monkeypatch.setattr(settings, "backtest_matrix_disk_cache_enabled", True)
    profile = MatrixCacheProfile(
        field_columns=frozenset({"close", EXT_COL, REMOVED_EXT_COL}),
        warmup_bars=1, forward_bars=1, max_disk_bytes=1024 * 1024, generation="legacy-profile",
    )
    market = _engine(data_dir).load_market_data_matrix_for_backtest(
        None, DATES[0], DATES[-1], _plan(frozenset()), cache_profile=profile,
    )
    assert market.cache_status == "built"
    assert EXT_COL not in market.fields and REMOVED_EXT_COL not in market.fields


def test_cached_matrix_attaches_current_ext_data_despite_other_removed_dependency(data_dir, monkeypatch):
    monkeypatch.setattr(settings, "backtest_matrix_disk_cache_enabled", True)
    profile = MatrixCacheProfile(
        field_columns=frozenset({"close", EXT_COL, REMOVED_EXT_COL}),
        warmup_bars=1, forward_bars=1, max_disk_bytes=1024 * 1024, generation="legacy-profile",
    )
    engine = _engine(data_dir)
    plan = _plan(frozenset({EXT_COL}))
    first = engine.load_market_data_matrix_for_backtest(
        None, DATES[0], DATES[-1], plan, cache_profile=profile,
    )
    assert first.cache_status == "built"
    row = list(first.timestamp_labels).index(DATES[0].isoformat())
    col = list(first.symbols).index(SYMS[0])
    assert first.fields[EXT_COL][row, col] == pytest.approx(15.0)

    pl.DataFrame([
        {"symbol": SYMS[0], "date": DATES[0].isoformat(), "rank": 35, "sname": "甲"},
        {"symbol": SYMS[1], "date": DATES[0].isoformat(), "rank": 150, "sname": "乙"},
    ]).write_parquet(
        data_dir / "ext_data" / "ext_demo" / "timeseries" / f"date={DATES[0]}" / "part.parquet"
    )
    cached = engine.load_market_data_matrix_for_backtest(
        None, DATES[0], DATES[-1], plan, cache_profile=profile,
    )
    assert cached.cache_status == "exact"
    assert cached.fields[EXT_COL][row, col] == pytest.approx(35.0)
    assert REMOVED_EXT_COL not in cached.fields
    missing_row = list(cached.timestamp_labels).index(DATES[-1].isoformat())
    missing_col = list(cached.symbols).index(SYMS[1])
    assert np.isnan(cached.fields[EXT_COL][missing_row, missing_col])


def test_matrix_prewarm_ignores_removed_ext_dependency(data_dir, monkeypatch):
    from app.backtest.strategy import prewarm_matrix_cache

    monkeypatch.setattr(settings, "data_dir", data_dir)
    monkeypatch.setattr(settings, "backtest_matrix_disk_cache_enabled", True)
    service = _service_with_other_ext_strategy(data_dir, REMOVED_EXT_COL)
    result = prewarm_matrix_cache(
        service.engine, service.strategy_engine, asset_type="stock", latest_date=DATES[-1], years=1,
    )
    assert result["cache_status"] == "built"
    assert result["bytes"] > 0


def test_strategy_that_really_needs_removed_ext_reports_how_to_fix(data_dir, monkeypatch):
    from app.backtest.strategy import StrategyBacktestConfig

    monkeypatch.setattr(settings, "data_dir", data_dir)
    monkeypatch.setattr(settings, "backtest_matrix_disk_cache_enabled", True)
    service = _service_with_other_ext_strategy(data_dir, REMOVED_EXT_COL)
    result = service.run(StrategyBacktestConfig(
        strategy_id="legacy_ext_scoring", symbols=None, start=DATES[0], end=DATES[-1],
        overrides={"basic_filter": {"enabled": False}},
        matching="close_t", fees_pct=0, slippage_bps=0, max_positions=2,
    ))
    assert result.error is not None and REMOVED_EXT_COL in result.error
    assert "策略设置" in result.error and "移除或替换" in result.error
    assert not result.trades


@pytest.mark.parametrize("scoring", [{}, {EXT_COL: 1.0}])
@pytest.mark.parametrize("optimized", [False, True])
def test_legacy_strategy_recovers_after_replacing_removed_scoring(data_dir, monkeypatch, scoring, optimized):
    from app.backtest.strategy import StrategyBacktestConfig
    from app.strategy.config import load_override, save_override

    monkeypatch.setattr(settings, "data_dir", data_dir)
    monkeypatch.setattr(settings, "backtest_matrix_disk_cache_enabled", True)
    service = _service_with_other_ext_strategy(data_dir, REMOVED_EXT_COL)
    source = data_dir / "strategies" / "custom" / "legacy_ext_scoring.py"
    before = source.read_bytes()
    save_override(data_dir, "legacy_ext_scoring", {
        "basic_filter": {"enabled": False}, "scoring": scoring, "scoring_replace": True,
    })
    config = StrategyBacktestConfig(
        strategy_id="legacy_ext_scoring", symbols=None, start=DATES[0], end=DATES[-1],
        overrides=load_override(data_dir, "legacy_ext_scoring"),
        matching="close_t", fees_pct=0, slippage_bps=0, max_positions=2,
    )
    prepared = service.prepare_matrix_optimization([config]) if optimized else None
    result = service.run(config, prepared=prepared)
    assert result.error is None, result.error
    assert result.stats["n_trades"] > 0
    assert source.read_bytes() == before


# ---------------------------------------------------------------
# EntryInputData: alt_hs300 -> alt_hs300_v9_live 重定向/回退 + 低内存列投影与孤儿清理
# ---------------------------------------------------------------


def test_entry_input_data_alt_hs300_v9_live_redirect_and_fallback(data_dir: Path):
    from app.backtest.entry_inputs import EntryInputData
    from app.factors.ext_factors import attach_matrix_ext_fields

    _write_ext_config(data_dir, "alt_hs300", "timeseries", [
        {"name": "alpha", "dtype": "float", "label": "因子A"},
    ])
    base_part = data_dir / "ext_data" / "alt_hs300" / "timeseries" / f"date={DATES[0].isoformat()}"
    base_part.mkdir(parents=True)
    pl.DataFrame({"symbol": [SYMS[0]], "alpha": [1.25]}).write_parquet(base_part / "part.parquet")

    market = _engine(data_dir).load_market_data_matrix_for_backtest(
        None, DATES[0], DATES[-1], _plan(frozenset()),
    )
    col = "ext_alt_hs300_alpha"
    i0 = list(market.timestamp_labels).index(DATES[0].isoformat())
    j0 = list(market.symbols).index(SYMS[0])

    # 1) alt_hs300_v9_live 不存在 (生产现况): 正常回退读 alt_hs300/timeseries
    inputs_fallback = EntryInputData(data_dir)
    inputs_fallback.set_scope(DATES[0], DATES[-1], list(SYMS))
    m_fallback = attach_matrix_ext_fields(market, data_dir, [col], inputs=inputs_fallback)
    assert m_fallback.field(col)[i0, j0] == pytest.approx(1.25)
    assert not m_fallback.field(col).flags.writeable

    # 2) alt_hs300_v9_live/timeseries 空目录 (无分区文件): 仍回退读 alt_hs300/timeseries
    v9_ts = data_dir / "ext_data" / "alt_hs300_v9_live" / "timeseries"
    v9_ts.mkdir(parents=True)
    inputs_empty_v9 = EntryInputData(data_dir)
    inputs_empty_v9.set_scope(DATES[0], DATES[-1], list(SYMS))
    m_empty_v9 = attach_matrix_ext_fields(market, data_dir, [col], inputs=inputs_empty_v9)
    assert m_empty_v9.field(col)[i0, j0] == pytest.approx(1.25)

    # 3) alt_hs300_v9_live/timeseries 含有效分区: 自动重定向读取最新 v9_live 并支持版本固化回放
    v9_part = v9_ts / f"date={DATES[0].isoformat()}"
    v9_part.mkdir(parents=True)
    pl.DataFrame({"symbol": [SYMS[0]], "alpha": [9.75]}).write_parquet(v9_part / "part.parquet")

    inputs_live = EntryInputData(data_dir)
    inputs_live.set_scope(DATES[0], DATES[-1], list(SYMS))
    m_live = attach_matrix_ext_fields(market, data_dir, [col], inputs=inputs_live)
    assert m_live.field(col)[i0, j0] == pytest.approx(9.75)
    assert not m_live.field(col).flags.writeable

    version = inputs_live.freeze()
    assert version is not None
    # 修改底层分区后, 固定版本回放仍保持 9.75
    pl.DataFrame({"symbol": [SYMS[0]], "alpha": [-5.0]}).write_parquet(v9_part / "part.parquet")
    replay_inputs = EntryInputData(data_dir, version)
    replay_inputs.set_scope(DATES[0], DATES[-1], list(SYMS))
    m_replay = attach_matrix_ext_fields(market, data_dir, [col], inputs=replay_inputs)
    assert m_replay.field(col)[i0, j0] == pytest.approx(9.75)


@pytest.mark.parametrize("publication", [None, "2026-01-12T16:00:00+08:00", "invalid"])
def test_entry_input_data_captures_columns_added_in_later_partitions(tmp_path, publication):
    from app.backtest.entry_inputs import EntryInputData

    table = "evolving"
    _write_ext_config(tmp_path, table, "timeseries", [
        {"name": "rank", "dtype": "int"}, {"name": "label", "dtype": "string"},
    ])
    start = date(2026, 1, 5)
    end = start + timedelta(days=7)
    for offset in range(8):
        part = tmp_path / "ext_data" / table / "timeseries" / f"date={start + timedelta(days=offset)}"
        part.mkdir(parents=True)
        data = {"symbol": [SYMS[0]], "rank": [offset]}
        if offset == 7:
            data["label"] = ["新标签"]
            if publication is not None:
                data["available_at"] = [publication]
        pl.DataFrame(data).write_parquet(part / "part.parquet")

    inputs = EntryInputData(tmp_path)
    inputs.set_scope(start, end, [SYMS[0]])
    fields = frozenset({"rank", "label"})
    if publication == "invalid":
        with pytest.raises(ValueError, match="可知时间无效"):
            inputs.table(table, market=False, field_names=fields)
        return

    _, frame = inputs.table(table, market=False, field_names=fields)
    frame = frame.sort("_ext_date")
    assert frame["ext_evolving_label"].to_list() == [None] * 7 + ["新标签"]
    assert frame["ext_evolving_rank"].to_list() == list(map(float, range(8)))
    if publication is not None:
        assert frame["_available_at"].to_list() == [None] * 7 + [datetime(2026, 1, 12, 8, tzinfo=UTC)]
    version = inputs.freeze()
    assert version is not None
    replay = EntryInputData(tmp_path, version)
    replay.set_scope(start, end, [SYMS[0]])
    _, replayed = replay.table(table, market=False, field_names=fields)
    assert replayed.sort("_ext_date").equals(frame)


def test_entry_input_data_low_memory_spill_projects_columns_and_cleans_orphans(
    data_dir: Path, monkeypatch
):
    from app.backtest.entry_inputs import EntryInputData
    from app.services import memory_budget

    monkeypatch.setattr(memory_budget, "is_low_memory_budget", lambda *a, **kw: True)
    _write_ext_config(data_dir, "wide_ext", "timeseries", [
        {"name": "f1", "dtype": "float", "label": "F1"},
        {"name": "f2", "dtype": "float", "label": "F2"},
        {"name": "f3", "dtype": "float", "label": "F3"},
        {"name": "f4", "dtype": "float", "label": "F4"},
    ])
    # 构造 >2 MiB 表触发 _try_spill_frame 落盘 (>70k 行 x 4 float64 列 ≈ 3+ MiB)
    n_rows = 80_000
    part = data_dir / "ext_data" / "wide_ext" / "timeseries" / f"date={DATES[0].isoformat()}"
    part.mkdir(parents=True)
    pl.DataFrame({
        "symbol": [f"S{i:06d}.SH" for i in range(n_rows)],
        "f1": np.linspace(1.0, 2.0, n_rows),
        "f2": np.linspace(2.0, 3.0, n_rows),
        "f3": np.linspace(3.0, 4.0, n_rows),
        "f4": np.linspace(4.0, 5.0, n_rows),
    }).write_parquet(part / "part.parquet")

    # A) 未调用 freeze() 的运行 (如回测报错中止): cleanup 后不留孤儿 parquet
    aborted = EntryInputData(data_dir)
    aborted.set_scope(DATES[0], DATES[-1], None)
    cfg = next(c for c in aborted.configs() if c.id == "wide_ext")
    aborted.table("wide_ext", market=False)
    assert "ext:wide_ext" in aborted._spilled_files
    assert "ext:wide_ext" not in aborted._frames
    assert list(aborted.root.glob("*.parquet")) == []

    read_calls: list[list[str] | None] = []
    orig_read_parquet = pl.read_parquet

    def _spy_read_parquet(source, *args, **kwargs):
        read_calls.append(kwargs.get("columns"))
        return orig_read_parquet(source, *args, **kwargs)

    monkeypatch.setattr(pl, "read_parquet", _spy_read_parquet)
    narrow = aborted.legacy_frame(cfg, field_names=frozenset({"f1"}))
    assert narrow.columns == ["symbol", "_ext_date", "ext_wide_ext_f1"]
    assert read_calls[-1] == ["symbol", "_ext_date", "ext_wide_ext_f1"]

    aborted.cleanup()
    assert list(aborted.root.glob("*.parquet")) == []
    assert list(aborted.root.glob(".spill-*")) == []

    # B) 正常调用 freeze() 后晋升为正式版本文件, 回放读取同样只按列投影且不驻留大帧
    committed = EntryInputData(data_dir)
    committed.set_scope(DATES[0], DATES[-1], None)
    committed.table("wide_ext", market=False)
    version = committed.freeze()
    assert version is not None
    assert len(list(committed.root.glob("*.parquet"))) == 1
    assert list(committed.root.glob(".spill-*")) == []

    read_calls.clear()
    replayed = EntryInputData(data_dir, version)
    replayed.set_scope(DATES[0], DATES[-1], None)
    narrow_replay = replayed.legacy_frame(cfg, field_names=frozenset({"f2"}))
    assert narrow_replay.columns == ["symbol", "_ext_date", "ext_wide_ext_f2"]
    assert read_calls[-1] == ["symbol", "_ext_date", "ext_wide_ext_f2"]
    assert "ext:wide_ext" not in replayed._frames


def test_registered_matrix_feature_prunes_inputs_and_bounds_low_memory_cache(
    data_dir: Path, monkeypatch
):
    from datetime import timedelta

    from app.backtest import matrix as matrix_module
    from app.backtest.matrix import MatrixComputeCache, build_market_data_matrix, matrix_feature
    from app.factors.registry import isolated_registry
    from app.factors.store import register_definition
    from app.services import memory_budget
    from app.strategy.scoring import materialize_scoring_columns

    # 构造 25 天面板使 ma20_bias 有有效窗口值
    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(25)]
    syms = ["600001.SH", "600002.SH", "600003.SH"]
    rows = []
    for t_idx, d in enumerate(days):
        for s_idx, sym in enumerate(syms):
            close = 10.0 + 0.2 * t_idx + s_idx * (1.0 + 0.05 * t_idx)
            rows.append({
                "date": d,
                "symbol": sym,
                "open": close * 0.99,
                "high": close * 1.02,
                "low": close * 0.98,
                "close": close,
                "volume": 1000.0 + 10.0 * t_idx + s_idx * 50.0,
                "amount": close * 10000.0,
                "turnover_rate": 1.5 + 0.3 * s_idx + 0.02 * t_idx,
            })
    panel = (
        pl.DataFrame(rows)
        .sort(["symbol", "date"])
        .with_columns(pl.col("close").rolling_mean(20).over("symbol").alias("ma20"))
    )
    market = build_market_data_matrix(panel, field_columns={"turnover_rate", "amount"})
    assert "ma20" not in market.fields  # 证明传递依赖 ma20 被剪枝, 直接复用虚拟特征 ma20_bias

    with isolated_registry():
        register_definition({
            "id": "uf_bias_turn",
            "label": "偏离换手",
            "kind": "custom",
            "formula": "ma20_bias * 10 + turnover_rate",
        })
        register_definition({
            "id": "cf_lowmem_blend",
            "label": "低内存复合",
            "kind": "composite",
            "members": {"uf_bias_turn": 0.6, "turnover_rate": 0.4},
        })
        ref_frame = materialize_scoring_columns(panel, ["uf_bias_turn", "cf_lowmem_blend"])
        ref_market = build_market_data_matrix(
            ref_frame, field_columns={"uf_bias_turn", "cf_lowmem_blend"}
        )

        # 常态缓存路径
        normal_cache = MatrixComputeCache(max_bytes=16 * 1024 * 1024)
        with normal_cache.activate(market):
            uf_normal = matrix_feature(market, "uf_bias_turn")
            cf_normal = matrix_feature(market, "cf_lowmem_blend")
        assert not uf_normal.flags.writeable and not cf_normal.flags.writeable
        np.testing.assert_allclose(
            uf_normal, ref_market.field("uf_bias_turn"), rtol=1e-5, atol=1e-5, equal_nan=True
        )
        np.testing.assert_allclose(
            cf_normal, ref_market.field("cf_lowmem_blend"), rtol=1e-5, atol=1e-5, equal_nan=True
        )

        # 低内存大矩阵模式: 走逐成员流式复合计算且不在 MatrixComputeCache 中累积大矩阵
        monkeypatch.setattr(memory_budget, "is_low_memory_budget", lambda *a, **kw: True)
        monkeypatch.setattr(matrix_module, "_LOW_MEMORY_UNCACHED_ARRAY_BYTES", 1)
        low_cache = MatrixComputeCache(max_bytes=16 * 1024 * 1024)
        with low_cache.activate(market):
            uf_low = matrix_feature(market, "uf_bias_turn")
            cf_low = matrix_feature(market, "cf_lowmem_blend")
        assert low_cache.current_bytes == 0
        assert uf_low.dtype == np.float32 and cf_low.dtype == np.float32
        assert not uf_low.flags.writeable and not cf_low.flags.writeable
        np.testing.assert_allclose(uf_low, uf_normal, rtol=1e-5, atol=1e-5, equal_nan=True)
        np.testing.assert_allclose(cf_low, cf_normal, rtol=1e-5, atol=1e-5, equal_nan=True)
