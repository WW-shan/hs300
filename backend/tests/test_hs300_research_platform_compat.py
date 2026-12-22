"""HS300 研究成果全链路平台兼容集成测试 (R714 / R787 / R811A / R813A / R814A)。

覆盖：
1. 内置 PIT 财务因子 ``asset_turnover_ttm``：5季滞后均值口径、公告日门控无未来泄漏、银行/非银金融行业置空；
2. ``hs300_alt`` 后端扩展与 ``HS300AltCollector``：注册、空库跳过、非交易日防污染跳过、交易日增量落盘、原始两融转储清洗；
3. ``seed_hs300_research_pack``：6 项核心自定义/复合因子冒烟校验、5 项正式矩阵策略安全校验、策略池分组、研究候选幂等与模拟盘预览兼容；
4. ``StrategyEngine.run`` (/screener & /paper) 与 ``StrategyBacktestService.run`` (/backtest 法定印花税口径) 端到端一致性与单行业持仓上限执行。
"""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import numpy as np
import polars as pl
import pytest
from fastapi import FastAPI

from app.backtest.candidates import CandidateStore
from app.backtest.engine import BacktestEngine
from app.backtest.fundamentals import (
    attach_fundamental_factors,
    load_fundamental_snapshot,
)
from app.backtest.strategy import StrategyBacktestConfig, StrategyBacktestService
from app.custom.hs300_alt import COLLECTOR_ID, EXTENSION_ID, HS300AltCollector
from app.custom.hs300_alt.builder import (
    _sanitize_existing_margin_dir,
    alt_fields,
    ensure_hs300_alt_config,
    sync_hs300_alt_incremental,
)
from app.custom.hs300_alt.seeds import (
    RESEARCH_CUSTOM_FACTORS,
    RESEARCH_STRATEGIES,
    STRATEGY_GROUP_ID,
    seed_hs300_research_pack,
)
from app.custom.paper_execution.snapshot import make_snapshot
from app.definitions import smoke_definition
from app.extensions.contracts import BACKEND_EXTENSION_API_VERSION, ExtCollectorContext
from app.extensions.loader import configure_backend_extensions
from app.factors import ext_factors
from app.repository import DataStore, KlineRepository
from app.services.industry_map import industry_loader_for
from app.strategy import config as strategy_config
from app.strategy import paper
from app.strategy.ai_generator import AIStrategyGenerator
from app.strategy.engine import StrategyDataContext, StrategyEngine


@pytest.fixture(autouse=True)
def _isolate_global_factor_registry():
    """防止测试期间动态注册的 uf_/cf_/ext_ 因子跨模块污染全局注册表黄金断言。"""
    import sys

    from app.factors.registry import factor_columns_view, unregister_factor

    before_ids = {item["id"] for item in factor_columns_view()}
    yield
    current_ids = [item["id"] for item in factor_columns_view() if item["id"] not in before_ids]
    for fid in current_ids:
        unregister_factor(fid)
    ext_factors._frame_cache.clear()
    ext_factors._sync_state = None
    factor_mod = sys.modules.get("app.backtest.factor")
    if factor_mod is not None and hasattr(factor_mod, "FACTOR_COLUMNS"):
        factor_mod.FACTOR_COLUMNS[:] = factor_columns_view()


def _write_pit_financial_fixture(data_dir: Path) -> None:
    fin_root = data_dir / "financials"
    periods = [
        ("2024-03-31", "2024-04-25", 1),
        ("2024-06-30", "2024-08-20", 2),
        ("2024-09-30", "2024-10-25", 3),
        ("2024-12-31", "2025-03-28", 4),
        ("2025-03-31", "2025-04-26", 1),
    ]
    symbols = [
        ("000333.SZ", "电子"),
        ("600036.SH", "银行"),
        ("601318.SH", "非银金融"),
    ]
    metrics_rows, balance_rows, income_rows, cash_rows = [], [], [], []
    for sym, _ind in symbols:
        for idx, (pend, ann, q_num) in enumerate(periods):
            # YTD cumulative revenue: 100 per quarter -> TTM = 400
            ytd_rev = float(100.0 * q_num)
            ytd_ni = float(20.0 * q_num)
            ytd_ocf = float(24.0 * q_num)
            # Total assets: lag4 (idx=0) = 800, current (idx=4) = 1200 -> avg4 = 1000 -> turnover = 0.4
            tot_assets = 800.0 + idx * 100.0
            metrics_rows.append(
                {
                    "symbol": sym,
                    "period_end": pend,
                    "announce_date": ann,
                    "bps": 10.0,
                    "roe": 12.0,
                    "gross_margin": 30.0,
                    "net_margin": 20.0,
                    "revenue_yoy": 10.0,
                    "net_income_yoy": 10.0,
                    "debt_to_asset_ratio": 40.0,
                    "eps_basic": 1.0,
                    "revenue": ytd_rev,
                    "net_income": ytd_ni,
                }
            )
            balance_rows.append(
                {
                    "symbol": sym,
                    "period_end": pend,
                    "announce_date": ann,
                    "total_assets": tot_assets,
                    "total_liabilities": tot_assets * 0.4,
                    "total_equity": tot_assets * 0.6,
                    "inventory": 50.0,
                    "accounts_receivable": 40.0,
                    "accounts_payable": 30.0,
                    "cash_and_equivalents": 200.0,
                }
            )
            income_rows.append(
                {
                    "symbol": sym,
                    "period_end": pend,
                    "announce_date": ann,
                    "revenue": ytd_rev,
                    "operating_costs": ytd_rev * 0.7,
                    "operating_profit": ytd_ni * 1.2,
                    "total_profit": ytd_ni * 1.2,
                    "selling_expenses": 5.0,
                    "management_expenses": 5.0,
                }
            )
            cash_rows.append(
                {
                    "symbol": sym,
                    "period_end": pend,
                    "announce_date": ann,
                    "net_operating_cash_flow": ytd_ocf,
                    "net_investing_cash_flow": -10.0,
                }
            )

    for sub, rows in (
        ("metrics", metrics_rows),
        ("balance_sheet", balance_rows),
        ("income", income_rows),
        ("cash_flow", cash_rows),
    ):
        out = fin_root / sub / "part.parquet"
        out.parent.mkdir(parents=True, exist_ok=True)
        pl.DataFrame(rows).write_parquet(out)

    hy_dir = data_dir / "ext_data" / "ext_hy_ths"
    hy_dir.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(
        {
            "symbol": [s for s, _ in symbols],
            "所属同花顺行业": [ind for _, ind in symbols],
        }
    ).write_parquet(hy_dir / "part.parquet")


def test_asset_turnover_ttm_pit_gate_and_financial_sector_exclusion(tmp_path: Path) -> None:
    _write_pit_financial_fixture(tmp_path)
    snapshot = load_fundamental_snapshot(tmp_path)
    assert snapshot is not None
    assert "asset_turnover_ttm" in snapshot.columns

    panel = pl.DataFrame(
        {
            "symbol": ["000333.SZ", "000333.SZ", "600036.SH", "601318.SH"],
            "date": [
                date(2025, 4, 25),  # 2025Q1 announce_date is 2025-04-26 -> not yet visible!
                date(2025, 4, 28),  # next trading day after 2025-04-26 -> visible!
                date(2025, 4, 28),  # bank -> must be null
                date(2025, 4, 28),  # non-bank financial -> must be null
            ],
            "close": [50.0, 51.0, 35.0, 45.0],
            "raw_close": [50.0, 51.0, 35.0, 45.0],
        }
    )
    attached = attach_fundamental_factors(panel, snapshot, ["asset_turnover_ttm"]).sort(
        ["symbol", "date"]
    )
    rows = {(r["symbol"], r["date"]): r["asset_turnover_ttm"] for r in attached.iter_rows(named=True)}

    assert rows[("000333.SZ", date(2025, 4, 25))] is None
    assert rows[("000333.SZ", date(2025, 4, 28))] == pytest.approx(0.4, rel=1e-6)
    assert rows[("600036.SH", date(2025, 4, 28))] is None
    assert rows[("601318.SH", date(2025, 4, 28))] is None


def test_hs300_alt_extension_collector_and_margin_sanitizer(tmp_path: Path) -> None:
    app = FastAPI()
    registry, errors = configure_backend_extensions(app)
    assert not errors
    assert EXTENSION_ID in registry.extension_ids()
    registered = registry.get_ext_collector(COLLECTOR_ID)
    assert registered is not None
    assert isinstance(registered.implementation, HS300AltCollector)

    # 1. Empty store skips cleanly without error
    empty_ctx = ExtCollectorContext(
        api_version=BACKEND_EXTENSION_API_VERSION,
        data_dir=tmp_path,
        target_date=date(2026, 12, 18),
        config_id="alt_hs300",
        is_test=True,
    )
    empty_res = registered.implementation.collect(empty_ctx)
    assert empty_res.skipped_reason is not None
    assert len(empty_res.rows) == 0

    # 2. Raw Chinese SZSE margin dump normalization
    margin_dir = tmp_path / "research" / "r50_margin"
    margin_dir.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(
        {
            "证券代码": ["000001", "000333"],
            "融资余额": [1_500_000_000.0, 2_300_000_000.0],
            "融资买入额": [80_000_000.0, 120_000_000.0],
            "融券余量": [120_000.0, 85_000.0],
        }
    ).write_parquet(margin_dir / "szse_2026-12-02.parquet")
    _sanitize_existing_margin_dir(
        margin_dir, {"000001": "000001.SZ", "000333": "000333.SZ"}
    )
    norm = pl.read_parquet(margin_dir / "szse_2026-12-02.parquet")
    assert {"symbol", "snapshot_date", "margin_balance", "short_qty"} <= set(norm.columns)
    assert norm["symbol"].to_list() == ["000001.SZ", "000333.SZ"]

    # 3. Seed 70 trading days of minimal enriched K-lines for 6 symbols and test incremental collector
    symbols = [f"00000{i}.SZ" for i in range(1, 7)]
    inst_dir = tmp_path / "instruments"
    inst_dir.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(
        {
            "symbol": symbols,
            "code": [s[:6] for s in symbols],
            "name": [f"样本{i}" for i in range(1, 7)],
            "total_shares": [1_000_000_000.0] * len(symbols),
            "float_shares": [800_000_000.0] * len(symbols),
        }
    ).write_parquet(inst_dir / "instruments.parquet")

    base_day = date(2026, 9, 1)
    trading_days: list[date] = []
    cur = base_day
    while len(trading_days) < 70:
        if cur.weekday() < 5:
            trading_days.append(cur)
        cur += timedelta(days=1)

    for d_idx, d in enumerate(trading_days):
        rows = []
        for s_idx, sym in enumerate(symbols):
            px = 20.0 + s_idx * 3.0 + d_idx * 0.08 + np.sin(d_idx * 0.3 + s_idx) * 0.4
            rows.append(
                {
                    "symbol": sym,
                    "name": f"样本{s_idx + 1}",
                    "date": d,
                    "open": px * 0.995,
                    "high": px * 1.012,
                    "low": px * 0.988,
                    "close": px,
                    "raw_close": px,
                    "volume": 5_000_000.0 + s_idx * 200_000.0,
                    "amount": 120_000_000.0 + s_idx * 10_000_000.0,
                    "turnover_rate": 1.2 + s_idx * 0.1,
                    "change_pct": 0.004,
                    "total_shares": 1_000_000_000.0,
                    "float_shares": 800_000_000.0,
                }
            )
        p = tmp_path / "kline_daily_enriched" / f"date={d.isoformat()}" / "part.parquet"
        p.parent.mkdir(parents=True, exist_ok=True)
        pl.DataFrame(rows).write_parquet(p)

    # Non-trading Sunday target_date catches up history but skips writing Sunday partition
    sunday = date(2026, 12, 20)
    assert sunday not in trading_days
    sun_res = registered.implementation.collect(
        ExtCollectorContext(
            api_version=BACKEND_EXTENSION_API_VERSION,
            data_dir=tmp_path,
            target_date=sunday,
            config_id="alt_hs300",
            is_test=True,
        )
    )
    assert sun_res.skipped_reason is not None
    assert not (
        tmp_path / "ext_data" / "alt_hs300" / "timeseries" / f"date={sunday.isoformat()}"
    ).exists()

    # Settled trading day target_date returns all 6 symbols & 109 fields
    last_td = trading_days[-1]
    td_res = registered.implementation.collect(
        ExtCollectorContext(
            api_version=BACKEND_EXTENSION_API_VERSION,
            data_dir=tmp_path,
            target_date=last_td,
            config_id="alt_hs300",
            is_test=True,
        )
    )
    assert td_res.skipped_reason is None
    assert len(td_res.rows) == len(symbols)
    expected_field_names = {f.name for f in alt_fields()}
    assert expected_field_names <= set(td_res.rows[0].keys())


def test_seed_pack_and_end_to_end_screener_paper_backtest_compat(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.config import settings

    monkeypatch.setattr(settings, "data_dir", tmp_path)

    # Build 80 trading days x 10 symbols across 4 industries with rich PIT fundamentals & alt_hs300
    symbols = [
        "000001.SZ",
        "000333.SZ",
        "000651.SZ",
        "000858.SZ",
        "002415.SZ",
        "300750.SZ",
        "600036.SH",
        "600276.SH",
        "600519.SH",
        "600900.SH",
    ]
    industries = {
        "000001.SZ": "银行",
        "600036.SH": "银行",
        "000333.SZ": "家用电器",
        "000651.SZ": "家用电器",
        "002415.SZ": "电子",
        "300750.SZ": "电力设备",
        "000858.SZ": "食品饮料",
        "600519.SH": "食品饮料",
        "600276.SH": "医药生物",
        "600900.SH": "公用事业",
    }
    inst_dir = tmp_path / "instruments"
    inst_dir.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(
        {
            "symbol": symbols,
            "code": [s[:6] for s in symbols],
            "name": [f"龙头{i}" for i in range(len(symbols))],
            "total_shares": [2_000_000_000.0] * len(symbols),
            "float_shares": [1_500_000_000.0] * len(symbols),
            "list_date": ["2015-01-01"] * len(symbols),
        }
    ).write_parquet(inst_dir / "instruments.parquet")

    hy_dir = tmp_path / "ext_data" / "ext_hy_ths"
    hy_dir.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(
        {
            "symbol": symbols,
            "所属同花顺行业": [industries[s] for s in symbols],
        }
    ).write_parquet(hy_dir / "part.parquet")

    # Write 5 quarters of PIT financials for all 10 symbols
    periods = [
        ("2025-03-31", "2025-04-20", 1),
        ("2025-06-30", "2025-08-15", 2),
        ("2025-09-30", "2025-10-20", 3),
        ("2025-12-31", "2026-03-20", 4),
        ("2026-03-31", "2026-04-20", 1),
    ]
    m_rows, b_rows, i_rows, c_rows = [], [], [], []
    for s_idx, sym in enumerate(symbols):
        for p_idx, (pend, ann, q_num) in enumerate(periods):
            rev = float((120.0 + s_idx * 15.0) * q_num)
            ni = float((25.0 + s_idx * 3.0) * q_num)
            ocf = float((30.0 + s_idx * 4.0) * q_num)
            ta = 1000.0 + s_idx * 80.0 + p_idx * 20.0
            m_rows.append(
                {
                    "symbol": sym,
                    "period_end": pend,
                    "announce_date": ann,
                    "bps": 15.0 + s_idx,
                    "roe": 14.0 + s_idx * 0.8,
                    "gross_margin": 35.0,
                    "net_margin": 20.0,
                    "revenue_yoy": 12.0,
                    "net_income_yoy": 14.0,
                    "debt_to_asset_ratio": 38.0,
                    "eps_basic": 1.5,
                    "revenue": rev,
                    "net_income": ni,
                }
            )
            b_rows.append(
                {
                    "symbol": sym,
                    "period_end": pend,
                    "announce_date": ann,
                    "total_assets": ta,
                    "total_liabilities": ta * 0.38,
                    "total_equity": ta * 0.62,
                    "inventory": 60.0,
                    "accounts_receivable": 50.0,
                    "accounts_payable": 40.0,
                    "cash_and_equivalents": 250.0,
                }
            )
            i_rows.append(
                {
                    "symbol": sym,
                    "period_end": pend,
                    "announce_date": ann,
                    "revenue": rev,
                    "operating_costs": rev * 0.65,
                    "operating_profit": ni * 1.2,
                    "total_profit": ni * 1.2,
                    "selling_expenses": 6.0,
                    "management_expenses": 6.0,
                }
            )
            c_rows.append(
                {
                    "symbol": sym,
                    "period_end": pend,
                    "announce_date": ann,
                    "net_operating_cash_flow": ocf,
                    "net_investing_cash_flow": -12.0,
                }
            )
    for sub, rows in (
        ("metrics", m_rows),
        ("balance_sheet", b_rows),
        ("income", i_rows),
        ("cash_flow", c_rows),
    ):
        out = tmp_path / "financials" / sub / "part.parquet"
        out.parent.mkdir(parents=True, exist_ok=True)
        pl.DataFrame(rows).write_parquet(out)

    # Write 80 trading days ending 2026-12-18 (including high-priced 600519.SH at ~1520 RMB!)
    trading_days: list[date] = []
    cur = date(2026, 8, 25)
    while cur <= date(2026, 12, 18):
        if cur.weekday() < 5:
            trading_days.append(cur)
        cur += timedelta(days=1)

    all_panel_rows = []
    for d_idx, d in enumerate(trading_days):
        day_rows = []
        for s_idx, sym in enumerate(symbols):
            base_px = 1520.0 if sym == "600519.SH" else (25.0 + s_idx * 8.0)
            px = base_px * (1.0 + d_idx * (0.0012 + s_idx * 0.00015) + 0.006 * np.sin(d_idx * 0.4 + s_idx))
            row = {
                "symbol": sym,
                "name": f"龙头{s_idx}",
                "date": d,
                "open": px * 0.997,
                "high": px * 1.008,
                "low": px * 0.992,
                "close": px,
                "raw_close": px,
                "raw_high": px * 1.008,
                "raw_low": px * 0.992,
                "prev_close": px * 0.996,
                "volume": 8_000_000.0,
                "amount": 200_000_000.0,
                "turnover_rate": 1.5,
                "change_pct": 0.004,
                "amplitude": 0.016,
                "ma5": px * 0.995,
                "ma10": px * 0.99,
                "ma20": px * 0.985,
                "ma30": px * 0.98,
                "ma60": px * 0.97,
                "total_shares": 2_000_000_000.0,
                "float_shares": 1_500_000_000.0,
                "signal_limit_up": False,
                "signal_limit_down": False,
            }
            day_rows.append(row)
            all_panel_rows.append(row)
        for tbl in ("kline_daily", "kline_daily_enriched"):
            out_p = tmp_path / tbl / f"date={d.isoformat()}" / "part.parquet"
            out_p.parent.mkdir(parents=True, exist_ok=True)
            pl.DataFrame(day_rows).write_parquet(out_p)

    # Build incremental v9 PIT alt_hs300 partitions and seed research pack
    alt_summary = sync_hs300_alt_incremental(tmp_path, refresh_online=False)
    assert alt_summary["written_days"] > 0
    assert alt_summary["latest_date"] == "2026-12-18"

    seed1 = seed_hs300_research_pack(tmp_path)
    assert seed1["written_factors"] == 10
    assert seed1["written_strategies"] == 7
    assert seed1["created_candidates"] == 10
    assert seed1["data_as_of"] == "2026-12-18"

    # Idempotency check
    seed2 = seed_hs300_research_pack(tmp_path)
    assert seed2["written_factors"] == 0
    assert seed2["written_strategies"] == 0
    assert seed2["created_candidates"] == 0

    ext_factors.ensure_synced(tmp_path)
    for definition in RESEARCH_CUSTOM_FACTORS:
        smk = smoke_definition("factor", definition)
        assert smk["ok"], f"{definition['id']} smoke failed: {smk['issues']}"

    validator = AIStrategyGenerator(data_dir=tmp_path)
    for sid, code in RESEARCH_STRATEGIES:
        val = validator.validate_code(code)
        assert val["valid"], f"{sid} failed validate_code: {val['error']}"

    # Verify strategy pool group & paper_execution candidate preview compatibility
    from app.services import strategy_pool

    pool_state = strategy_pool.load_snapshot()
    assert any(g["id"] == STRATEGY_GROUP_ID for g in pool_state["groups"])

    engine = StrategyEngine(
        strategy_dirs=[tmp_path / "strategies" / "paper_ready"],
        override_loader=lambda sid: strategy_config.load_override(tmp_path, sid),
        industry_loader=industry_loader_for(tmp_path),
    )
    paper.create_account(tmp_path, 1_000_000.0)
    acc = paper.get_account(tmp_path)
    cands = CandidateStore(tmp_path).list()
    strat_cands = [c for c in cands if c["kind"] == "strategy"]
    assert len(strat_cands) == 7
    for cand in strat_cands:
        assert cand["config"]["hs300"] is True
        assert cand["config"]["stamp_tax_schedule"] == "ashare_statutory"
        assert cand["config"]["end"] == "2026-12-18"
        snap = make_snapshot(tmp_path, engine, {"config": cand["config"], "label": cand["name"]}, acc)
        assert snap["snapshot"]["strategy_id"] == cand["source_id"]

    # Run StrategyEngine (/screener & /paper) on half-neutral, asset-turnover, and new all-weather strategies
    history_df = pl.DataFrame(all_panel_rows)
    as_of = trading_days[-1]
    ctx = StrategyDataContext(
        asset_type="stock",
        timeframe="1d",
        as_of=as_of,
        current=history_df.filter(pl.col("date") == as_of),
        history=history_df,
    )
    for sid in (
        "hs300_r813a_half_neutral_p15_c2",
        "hs300_r814a_static13_cq_at_p15_c2",
        "hs300_allweather_barbell_p15_c2",
        "hs300_allweather_global_p15_c2",
    ):
        res = engine.run(
            sid,
            ctx,
            params={"entry_score": 40.0, "exit_score": 20.0, "top_rank": 10, "max_industry_positions": 1},
        )
        assert res.total > 0
        # With max_industry_positions=1, no two selected stocks may share an industry
        picked_inds = [industries[row["symbol"]] for row in res.rows]
        assert len(picked_inds) == len(set(picked_inds))

    # Verify live current_members_snapshot freshness enforcement on matrix strategy
    stale_snap = {
        "as_of": "2026-10-01",
        "source": "csindex",
        "count": len(symbols),
        "members": [{"symbol": s} for s in symbols],
    }
    with pytest.raises(ValueError, match="freshness limit"):
        engine.run(
            "hs300_r813a_half_neutral_p15_c2",
            ctx,
            params={"current_members_snapshot": stale_snap},
        )

    # Run StrategyBacktestService (/backtest) with stamp_tax_schedule="ashare_statutory"
    datastore = DataStore()
    repo = KlineRepository(datastore)
    bt_service = StrategyBacktestService(BacktestEngine(repo), engine)
    bt_res = bt_service.run(
        StrategyBacktestConfig(
            strategy_id="hs300_r814a_static13_cq_at_p15_c2",
            symbols=symbols,
            start=trading_days[25],
            end=trading_days[-1],
            params={"entry_score": 45.0, "exit_score": 20.0, "top_rank": 10, "max_industry_positions": 2},
            matching="open_t+1",
            commission_pct=0.0002,
            stamp_tax_pct=0.0005,
            stamp_tax_schedule="ashare_statutory",
            slippage_bps=5.0,
            max_positions=5,
            audit_future_leak=False,
        )
    )
    assert bt_res.error is None
    assert bt_res.stats["n_trades"] >= 1
    assert len(bt_res.equity_curve) > 10


def test_docker_pid1_restart_orphan_publication_recovery_and_low_ram_merge_chunks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify container PID-1 restart orphan recovery and <4GiB merge chunking."""
    import json
    import os

    from app.enriched_generation import (
        enriched_publication_incomplete,
        get_enriched_generation,
        recover_stale_publications,
    )
    from app.indicators import pipeline as pipeline_mod

    # Simulate a previous container's PID == os.getpid() crashing mid-publish:
    # same numeric PID, fresh timestamp, but a different owner_instance UUID.
    marker_path = tmp_path / ".matrix_generation_stock.json"
    marker_path.write_text(
        json.dumps(
            {
                "state": "publishing",
                "generation": "dead-container-gen",
                "publication_id": "dead-container-pub",
                "owner_pid": os.getpid(),
                "owner_instance": "00000000000000000000000000000000",
                "updated_at_ns": 9_999_999_999_999_999_999,
            }
        ),
        encoding="utf-8",
    )
    assert recover_stale_publications(tmp_path) == ["stock"]
    assert enriched_publication_incomplete(tmp_path, "stock") is False
    recovered = json.loads(marker_path.read_text(encoding="utf-8"))
    assert recovered["state"] == "ready"
    assert recovered["generation"] != "dead-container-gen"
    assert get_enriched_generation(tmp_path, "stock") == recovered["generation"]

    # Verify <4GiB RAM shrinks full-rebuild merge date slices to <=20 dates/chunk
    monkeypatch.setattr(pipeline_mod, "_total_ram_bytes", lambda: int(1.6 * 1024**3))
    chunks_low = pipeline_mod._effective_merge_date_chunks(2176)
    assert chunks_low >= 108
    assert -(-2176 // chunks_low) <= 20

    monkeypatch.setattr(pipeline_mod, "_total_ram_bytes", lambda: 16 * 1024**3)
    assert pipeline_mod._effective_merge_date_chunks(2176) == pipeline_mod._MERGE_DATE_CHUNKS


def test_strategy_run_request_stamp_tax_schedule_and_candidate_rebalance_healing(
    tmp_path: Path,
) -> None:
    """Verify StrategyBacktestRequest honors stamp_tax_schedule and factor candidates pass Pydantic."""
    import json

    from app.api.backtest import FactorBacktestRequest, StrategyBacktestRequest
    from app.custom.hs300_alt.seeds import _candidate_specs, refresh_seeded_candidate_end_dates

    # 1. Every seeded factor candidate config must validate cleanly against FactorBacktestRequest
    for spec in _candidate_specs("2026-12-21"):
        if spec["kind"] == "factor":
            req = FactorBacktestRequest(**spec["config"])
            assert req.rebalance in ("daily", "weekly", "monthly")
            assert req.hs300 is True
        else:
            sreq = StrategyBacktestRequest(**spec["config"])
            assert sreq.stamp_tax_schedule == "ashare_statutory"
            assert sreq.hs300 is True

    # 2. Legacy integer rebalance (5 / 20) in research_candidates.json is healed on refresh
    cand_dir = tmp_path / "user_data"
    cand_dir.mkdir(parents=True, exist_ok=True)
    cand_path = cand_dir / "research_candidates.json"
    cand_path.write_text(
        json.dumps(
            [
                {
                    "id": "c1",
                    "kind": "factor",
                    "source_id": "uf_r811a_static13_cq",
                    "data_as_of": "2026-12-18",
                    "config": {
                        "factor_name": "uf_r811a_static13_cq",
                        "start": "2022-05-05",
                        "end": "2026-12-18",
                        "rebalance": 5,
                        "hs300": True,
                    },
                },
                {
                    "id": "c2",
                    "kind": "factor",
                    "source_id": "asset_turnover_ttm",
                    "data_as_of": "2026-12-18",
                    "config": {
                        "factor_name": "asset_turnover_ttm",
                        "start": "2022-05-05",
                        "end": "2026-12-18",
                        "rebalance": 20,
                        "hs300": True,
                    },
                },
            ]
        ),
        encoding="utf-8",
    )
    assert refresh_seeded_candidate_end_dates(tmp_path, "2026-12-21") == 2
    healed = json.loads(cand_path.read_text(encoding="utf-8"))
    assert healed[0]["config"]["rebalance"] == "weekly"
    assert healed[0]["config"]["end"] == "2026-12-21"
    assert healed[1]["config"]["rebalance"] == "monthly"
    for item in healed:
        FactorBacktestRequest(**item["config"])

    # 3. Pre-2023-08-28 backtest via StrategyBacktestRequest charges 0.001 under ashare_statutory vs 0.0005 flat
    strat_dir = tmp_path / "strategies"
    strat_dir.mkdir(parents=True, exist_ok=True)
    (strat_dir / "flip_strat.py").write_text(
        """
from app.strategy.research.factor_rank_research import FactorRankResearchMatrixStrategy
META = {
    "id": "flip_strat",
    "name": "Flip",
    "description": "test",
    "tags": [],
    "asset_types": ["stock"],
    "timeframes": ["1d"],
    "params": [
        {"id": "entry_score", "label": "in", "type": "float", "default": 50.0, "min": 0.0, "max": 100.0},
        {"id": "exit_score", "label": "out", "type": "float", "default": 10.0, "min": 0.0, "max": 100.0},
        {"id": "top_rank", "label": "top", "type": "int", "default": 1, "min": 1, "max": 10},
    ],
    "scoring": {},
    "order_by": "score",
    "descending": True,
    "limit": 1,
}
SCORING = {"change_pct": 1.0}
DIRECTIONS = {"change_pct": "high"}
EXECUTION_BACKEND = "matrix_native"
MATRIX_STRATEGY = FactorRankResearchMatrixStrategy(SCORING, DIRECTIONS)
ENTRY_SIGNALS = ["signal_factor_rank_entry"]
EXIT_SIGNALS = ["signal_factor_rank_exit"]
MAX_HOLD_DAYS = 2
""",
        encoding="utf-8",
    )
    cur = date(2023, 7, 3)
    d_idx = 0
    while cur <= date(2023, 8, 18):
        if cur.weekday() < 5:
            p = tmp_path / "kline_daily_enriched" / f"date={cur.isoformat()}" / "part.parquet"
            p.parent.mkdir(parents=True, exist_ok=True)
            pl.DataFrame(
                [
                    {
                        "symbol": s,
                        "name": s,
                        "date": cur,
                        "open": 10.0,
                        "high": 10.2,
                        "low": 9.9,
                        "close": 10.1,
                        "raw_close": 10.1,
                        "raw_high": 10.2,
                        "raw_low": 9.9,
                        "prev_close": 10.0,
                        "volume": 1_000_000.0,
                        "amount": 50_000_000.0,
                        "turnover_rate": 1.0,
                        "total_shares": 1_000_000_000.0,
                        "float_shares": 800_000_000.0,
                        "change_pct": (0.02 if (d_idx + s_idx) % 2 == 0 else -0.01),
                        "signal_limit_up": False,
                        "signal_limit_down": False,
                    }
                    for s_idx, s in enumerate(["000001.SZ", "000002.SZ"])
                ]
            ).write_parquet(p)
            d_idx += 1
        cur += timedelta(days=1)

    datastore = DataStore(data_dir=tmp_path)
    bt_svc = StrategyBacktestService(
        BacktestEngine(KlineRepository(datastore)),
        StrategyEngine(strategy_dirs=[strat_dir]),
    )
    base_payload = {
        "strategy_id": "flip_strat",
        "symbols": ["000001.SZ", "000002.SZ"],
        "start": "2023-07-03",
        "end": "2023-08-18",
        "params": {"entry_score": 50.0, "exit_score": 10.0, "top_rank": 1},
        "stamp_tax_pct": 0.0005,
        "commission_pct": 0.0,
        "slippage_bps": 0.0,
    }
    req_flat = StrategyBacktestRequest(**base_payload)
    req_stat = StrategyBacktestRequest(**base_payload, stamp_tax_schedule="ashare_statutory")
    res_flat = bt_svc.run(
        StrategyBacktestConfig(
            strategy_id=req_flat.strategy_id,
            symbols=req_flat.symbols,
            start=date.fromisoformat(str(req_flat.start)),
            end=date.fromisoformat(str(req_flat.end)),
            params=req_flat.params,
            commission_pct=req_flat.commission_pct,
            stamp_tax_pct=req_flat.stamp_tax_pct,
            stamp_tax_schedule=req_flat.stamp_tax_schedule,
            slippage_bps=req_flat.slippage_bps,
            audit_future_leak=False,
        )
    )
    res_stat = bt_svc.run(
        StrategyBacktestConfig(
            strategy_id=req_stat.strategy_id,
            symbols=req_stat.symbols,
            start=date.fromisoformat(str(req_stat.start)),
            end=date.fromisoformat(str(req_stat.end)),
            params=req_stat.params,
            commission_pct=req_stat.commission_pct,
            stamp_tax_pct=req_stat.stamp_tax_pct,
            stamp_tax_schedule=req_stat.stamp_tax_schedule,
            slippage_bps=req_stat.slippage_bps,
            audit_future_leak=False,
        )
    )
    assert res_flat.error is None, res_flat.error
    assert res_stat.error is None, res_stat.error
    assert res_flat.stats["n_trades"] >= 2
    assert res_stat.stats["total_return"] < res_flat.stats["total_return"]


def test_r813a_industry_percentile_blend_and_min_group_fallback() -> None:
    """Verify R813A 50% global + 50% within-industry percentile blend & <3 group fallback."""
    from app.backtest.matrix import build_market_data_matrix
    from app.strategy.research.factor_rank_research import FactorRankResearchMatrixStrategy

    # 9 stocks across 3 industries:
    # - 电子 (count=4 >= 3): raw [10, 20, 30, 50] -> 000004.SZ(50) is industry leader (within_pct = 100)
    # - 医药 (count=3 >= 3): raw [45, 55, 60] -> 000006.SZ(55) is #2 in industry (within_pct = 50)
    # - 综合 (count=2 < 3):  raw [15, 25] -> <3 stocks, must fall back to global percentile!
    symbols = [f"00000{i}.SZ" for i in range(1, 10)]
    ind_map = {
        "000001.SZ": "电子",
        "000002.SZ": "电子",
        "000003.SZ": "电子",
        "000004.SZ": "电子",
        "000005.SZ": "医药",
        "000006.SZ": "医药",
        "000007.SZ": "医药",
        "000008.SZ": "综合",
        "000009.SZ": "综合",
    }
    raw_scores = [10.0, 20.0, 30.0, 50.0, 45.0, 55.0, 60.0, 15.0, 25.0]
    panel = pl.DataFrame(
        {
            "symbol": symbols,
            "date": [date(2026, 12, 18)] * len(symbols),
            "open": [20.0] * len(symbols),
            "high": [20.5] * len(symbols),
            "low": [19.5] * len(symbols),
            "close": [20.0] * len(symbols),
            "volume": [1_000_000.0] * len(symbols),
            "f_test": raw_scores,
        }
    )
    market = build_market_data_matrix(panel, field_columns={"f_test"})
    strat_global = FactorRankResearchMatrixStrategy({"f_test": 1.0}, {"f_test": "high"})
    strat_half = FactorRankResearchMatrixStrategy(
        {"f_test": 1.0}, {"f_test": "high"}, industry_percentile_blend=0.5
    )
    out_g = strat_global.compute_signals(
        market,
        {"entry_score": 85.0, "exit_score": 40.0, "top_rank": 9, "industry_by_symbol": ind_map},
    )
    out_h = strat_half.compute_signals(
        market,
        {"entry_score": 85.0, "exit_score": 40.0, "top_rank": 9, "industry_by_symbol": ind_map},
    )
    idx_ind_a_leader = symbols.index("000004.SZ")  # raw 50
    idx_ind_b_second = symbols.index("000006.SZ")  # raw 55
    # Globally: 000006.SZ(55) > 000004.SZ(50) (87.5 vs 75.0)
    assert out_g.score[0, idx_ind_b_second] > out_g.score[0, idx_ind_a_leader]
    assert bool(out_g.entry[0, idx_ind_a_leader]) is False
    # Under R813A 50/50 blend: 000004.SZ (0.5*75 + 0.5*100 = 87.5) overtakes 000006.SZ (0.5*87.5 + 0.5*50 = 68.75)!
    assert out_h.score[0, idx_ind_a_leader] > out_h.score[0, idx_ind_b_second]
    assert bool(out_h.entry[0, idx_ind_a_leader]) is True
    assert bool(out_h.entry[0, idx_ind_b_second]) is False

    # Verify <3 group fallback: 000008.SZ(15) vs 000002.SZ(20) — if 2-stock group were ranked within-industry,
    # 000008.SZ would drop to 0% while 000009.SZ(25) would jump to 100% (> 000005.SZ(45)!);
    # with <3 fallback, 000009.SZ(25, global 37.5) stays strictly below 000003.SZ(30, global 50, within 2/3 -> 58.3)!
    assert out_h.score[0, symbols.index("000009.SZ")] < out_h.score[0, symbols.index("000003.SZ")]


def test_ext_cache_invalidation_nan_safety_sidecar_and_appledouble_immunity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify audited config.json preservation, AppleDouble immunity, NaN safety, and matrix cache bust."""
    import hashlib
    import json

    from app.config import settings
    from app.custom.hs300_alt.builder import ensure_hs300_alt_config
    from app.services.ext_data import ExtConfigStore

    monkeypatch.setattr(settings, "data_dir", tmp_path)

    # 1. Audited config.json without "pull" + factor_research/audits dir must keep exact bytes via pull_state.json
    audits_dir = tmp_path / "factor_research" / "audits"
    audits_dir.mkdir(parents=True, exist_ok=True)
    (audits_dir / "audit.json").write_text("{}", encoding="utf-8")

    alt_dir = tmp_path / "ext_data" / "alt_hs300"
    alt_dir.mkdir(parents=True, exist_ok=True)
    frozen_cfg = {
        "id": "alt_hs300",
        "label": "HS300另类因子",
        "mode": "timeseries",
        "fields": [{"name": f.name, "label": f.label, "dtype": f.dtype} for f in alt_fields()],
        "description": "audited",
    }
    cfg_bytes = (json.dumps(frozen_cfg, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    cfg_path = alt_dir / "config.json"
    cfg_path.write_bytes(cfg_bytes)
    orig_sha = hashlib.sha256(cfg_bytes).hexdigest()

    resolved = ensure_hs300_alt_config(tmp_path)
    assert resolved.pull is not None
    assert resolved.pull.collector == COLLECTOR_ID
    assert hashlib.sha256(cfg_path.read_bytes()).hexdigest() == orig_sha
    assert (alt_dir / "pull_state.json").is_file()
    assert ExtConfigStore(tmp_path).get("alt_hs300").pull.collector == COLLECTOR_ID

    # 2. AppleDouble ._* files in strategies, margin cache, and timeseries must not crash loaders
    seed_hs300_research_pack(tmp_path)
    strat_dir = tmp_path / "strategies" / "paper_ready"
    (strat_dir / "._hs300_r813a_half_neutral_p15_c2.py").write_bytes(b"\x00\x05\x16\x07macosx")
    margin_dir = tmp_path / "research" / "r50_margin"
    margin_dir.mkdir(parents=True, exist_ok=True)
    (margin_dir / "._szse_2026-12-01.parquet").write_bytes(b"\x00\x05\x16\x07macosx")
    _sanitize_existing_margin_dir(margin_dir, {})

    engine = StrategyEngine(strategy_dirs=[strat_dir])
    assert "hs300_r813a_half_neutral_p15_c2" in {s["id"] for s in engine.list_strategies()}

    # 3. IEEE float('nan') in alt_hs300 Parquet + cache bust on new alt_hs300 partition
    symbols = [f"00000{i}.SZ" for i in range(1, 7)]
    d1, d2 = date(2026, 12, 17), date(2026, 12, 18)
    panel_rows = []
    for d in (d1, d2):
        day_rows = [
            {
                "symbol": s,
                "name": s,
                "date": d,
                "open": 20.0,
                "high": 20.5,
                "low": 19.8,
                "close": 20.2,
                "raw_close": 20.2,
                "volume": 1_000_000.0,
                "amount": 100_000_000.0,
                "turnover_rate": 1.2,
            }
            for s in symbols
        ]
        panel_rows.extend(day_rows)
        kp = tmp_path / "kline_daily_enriched" / f"date={d.isoformat()}" / "part.parquet"
        kp.parent.mkdir(parents=True, exist_ok=True)
        pl.DataFrame(day_rows).write_parquet(kp)

    def _write_alt_day(d: date) -> None:
        rows = []
        for idx, s in enumerate(symbols):
            row: dict[str, object] = {"symbol": s}
            for f in alt_fields():
                # Inject IEEE float('nan') into dividend_yield while keeping other 12 core cols finite!
                row[f.name] = float("nan") if f.name == "dividend_yield" else float(idx + 1)
            rows.append(row)
        ap = alt_dir / "timeseries" / f"date={d.isoformat()}" / "part.parquet"
        ap.parent.mkdir(parents=True, exist_ok=True)
        pl.DataFrame(rows).write_parquet(ap)

    _write_alt_day(d1)
    ext_factors.invalidate_ext_caches()

    hist_df = pl.DataFrame(panel_rows)
    ctx = StrategyDataContext(
        asset_type="stock",
        timeframe="1d",
        as_of=d2,
        current=hist_df.filter(pl.col("date") == d2),
        history=hist_df.filter(pl.col("date") < d2),
        data_generation="fixed-enriched-gen",
        cache_key="stock:1d:test",
    )
    from app.backtest.matrix import matrix_feature

    mat1 = engine.prepare_realtime_matrix(ctx, ["hs300_r811a_static13_cq_p10_c3"])
    assert mat1 is not None
    f1 = matrix_feature(mat1, "uf_r811a_static13_cq")
    # On d1 (row 0), despite dividend_yield=NaN, other 12 core cols produce finite scores (not poisoned by NaN)!
    assert np.isfinite(f1[0]).all()
    # On d2 (row 1), alt_hs300 partition does not exist yet -> all NaN
    assert np.isnan(f1[1]).all()

    # Now write d2 to alt_hs300 WITHOUT changing data_generation, and invalidate ext caches
    _write_alt_day(d2)
    ext_factors.invalidate_ext_caches()
    mat2 = engine.prepare_realtime_matrix(ctx, ["hs300_r811a_static13_cq_p10_c3"])
    assert mat2 is not None
    f2 = matrix_feature(mat2, "uf_r811a_static13_cq")
    assert np.isfinite(f2[1]).all()


def test_current_members_snapshot_30_vs_31_day_boundary_across_backends(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify exact 30-day pass, 31-day reject, and future as_of reject on both polars & matrix strategies."""
    from pathlib import Path as _Path

    from app.config import settings

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    seed_hs300_research_pack(tmp_path)
    repo_paper_ready = _Path(__file__).resolve().parents[2] / "data" / "strategies" / "paper_ready"
    for fn in ("paper_ready_hs300_sector_balanced_quality_v1.py",):
        src = repo_paper_ready / fn
        if src.is_file():
            (tmp_path / "strategies" / "paper_ready" / fn).write_text(
                src.read_text(encoding="utf-8"), encoding="utf-8"
            )

    symbols = [f"00000{i}.SZ" for i in range(1, 7)]
    as_of = date(2026, 12, 18)
    hy_dir = tmp_path / "ext_data" / "ext_hy_ths"
    hy_dir.mkdir(parents=True, exist_ok=True)
    pl.DataFrame({"symbol": symbols, "所属同花顺行业": ["电子"] * len(symbols)}).write_parquet(
        hy_dir / "part.parquet"
    )
    alt_part = tmp_path / "ext_data" / "alt_hs300" / "timeseries" / f"date={as_of.isoformat()}" / "part.parquet"
    alt_part.parent.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(
        [{"symbol": s, **{f.name: float(i + 1) for f in alt_fields()}} for i, s in enumerate(symbols)]
    ).write_parquet(alt_part)
    ext_factors.invalidate_ext_caches()
    rows = []
    cur = date(2026, 9, 1)
    while cur <= as_of:
        if cur.weekday() < 5:
            for idx, s in enumerate(symbols):
                px = 30.0 + idx * 2.0
                rows.append(
                    {
                        "symbol": s,
                        "name": s,
                        "date": cur,
                        "open": px,
                        "high": px * 1.01,
                        "low": px * 0.99,
                        "close": px,
                        "raw_close": px,
                        "prev_close": px,
                        "volume": 5_000_000.0,
                        "amount": 150_000_000.0,
                        "turnover_rate": 1.5,
                        "total_shares": 1_000_000_000.0,
                        "float_shares": 800_000_000.0,
                        "change_pct": 0.002,
                        "amplitude": 0.02,
                        "ma5": px,
                        "ma10": px,
                        "ma20": px,
                        "ma30": px,
                        "ma60": px,
                        "signal_limit_up": False,
                        "signal_limit_down": False,
                    }
                )
        cur += timedelta(days=1)
    hist = pl.DataFrame(rows)
    ctx = StrategyDataContext(
        asset_type="stock",
        timeframe="1d",
        as_of=as_of,
        current=hist.filter(pl.col("date") == as_of),
        history=hist,
    )
    engine = StrategyEngine(strategy_dirs=[tmp_path / "strategies" / "paper_ready"])

    full_300 = symbols + [f"{601000 + i:06d}.SH" for i in range(300 - len(symbols))]

    def _snap(snap_date: str) -> dict[str, object]:
        return {
            "as_of": snap_date,
            "source": "csindex",
            "count": 300,
            "members": [{"symbol": s} for s in full_300],
        }

    for sid in (
        "hs300_r813a_half_neutral_p15_c2",
        "paper_ready_hs300_sector_balanced_quality_v1",
    ):
        # Exactly 30 days old (2026-11-18 vs 2026-12-18) -> allowed!
        engine.run(sid, ctx, params={"current_members_snapshot": _snap("2026-11-18")})
        # 31 days old (2026-11-17 vs 2026-12-18) -> rejected!
        with pytest.raises(ValueError, match="freshness limit"):
            engine.run(sid, ctx, params={"current_members_snapshot": _snap("2026-11-17")})
        # Future snapshot (2026-12-19 vs 2026-12-18) -> rejected!
        with pytest.raises(ValueError):
            engine.run(sid, ctx, params={"current_members_snapshot": _snap("2026-12-19")})


def test_multiyear_factor_backtest_projects_only_needed_ext_cols_and_dates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify >450d FactorBacktestService skips out-of-window partitions and unrequested ext cols."""
    from app.backtest.factor import FactorBacktestService, FactorConfig
    from app.config import settings

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    seed_hs300_research_pack(tmp_path)

    symbols = [f"00000{i}.SZ" for i in range(1, 7)]
    out_of_window = date(2019, 1, 4)
    in_window_start = date(2024, 1, 2)
    in_window_end = date(2026, 6, 15)  # > 890 calendar days (> old 450d limit!)
    sample_dates = [out_of_window, in_window_start, date(2025, 3, 3), in_window_end]

    for d_idx, d in enumerate(sample_dates):
        kp = tmp_path / "kline_daily_enriched" / f"date={d.isoformat()}" / "part.parquet"
        kp.parent.mkdir(parents=True, exist_ok=True)
        pl.DataFrame(
            [
                {
                    "symbol": s,
                    "name": s,
                    "date": d,
                    "open": 20.0 + d_idx + s_idx,
                    "high": 21.0 + d_idx + s_idx,
                    "low": 19.5 + d_idx + s_idx,
                    "close": 20.5 + d_idx * (1.0 + 0.1 * s_idx) + s_idx,
                    "raw_close": 20.5 + d_idx + s_idx,
                    "raw_high": 21.0 + d_idx + s_idx,
                    "raw_low": 19.5 + d_idx + s_idx,
                    "prev_close": 20.0 + d_idx + s_idx,
                    "volume": 1_000_000.0,
                    "amount": 50_000_000.0,
                    "turnover_rate": 1.2,
                    "change_pct": 0.01,
                    "total_shares": 1_000_000_000.0,
                    "float_shares": 800_000_000.0,
                    "signal_limit_up": False,
                    "signal_limit_down": False,
                }
                for s_idx, s in enumerate(symbols)
            ]
        ).write_parquet(kp)
        ap = tmp_path / "ext_data" / "alt_hs300" / "timeseries" / f"date={d.isoformat()}" / "part.parquet"
        ap.parent.mkdir(parents=True, exist_ok=True)
        pl.DataFrame(
            [{"symbol": s, **{f.name: float(s_idx + d_idx + 1) for f in alt_fields()}} for s_idx, s in enumerate(symbols)]
        ).write_parquet(ap)

    ext_factors.invalidate_ext_caches()
    read_calls: list[tuple[str, tuple[str, ...]]] = []
    orig_read = ext_factors._read_projected_parquet

    def _spy_read(part: Path, wanted_raw: tuple[str, ...]) -> pl.DataFrame:
        read_calls.append((part.parent.name, wanted_raw))
        return orig_read(part, wanted_raw)

    monkeypatch.setattr(ext_factors, "_read_projected_parquet", _spy_read)

    svc = FactorBacktestService(BacktestEngine(KlineRepository(DataStore(data_dir=tmp_path))))
    res = svc.run(
        FactorConfig(
            factor_name="uf_r811a_static13_core",
            symbols=symbols,
            start=in_window_start,
            end=in_window_end,
            n_groups=3,
            rebalance="daily",
        )
    )
    assert res.error is None
    scanned_dirs = {d_name for d_name, _ in read_calls}
    assert "date=2019-01-04" not in scanned_dirs
    for _, cols in read_calls:
        # Must project only symbol + 13 core columns (14 total), NEVER all 109 alt_hs300 columns!
        assert len(cols) == 14


def test_low_ram_panel_eviction_worker_slot_and_evidence_ext_projection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify PanelCache evicts BEFORE compute_fn, low-RAM worker slot is exclusive, and empty ext names fast-path."""
    from app.api import backtest as backtest_api
    from app.backtest.engine import PanelCache
    from app.factors import ext_factors
    from app.services import memory_budget as mb

    # 1. PanelCache(max_size=1) must evict previous frame BEFORE calling compute_fn on miss
    cache = PanelCache(max_size=1, ttl_seconds=600)
    evicted_before_second_compute = False

    def _compute_first(*_args):
        return pl.DataFrame({"symbol": ["000001.SZ"], "close": [10.0]})

    def _compute_second(*_args):
        nonlocal evicted_before_second_compute
        evicted_before_second_compute = len(cache._cache) == 0
        return pl.DataFrame({"symbol": ["000001.SZ"], "close": [11.0]})

    cache.get_or_compute(["000001.SZ"], date(2025, 1, 1), date(2025, 6, 1), ["close"], _compute_first)
    assert len(cache._cache) == 1
    cache.get_or_compute(["000001.SZ"], date(2024, 1, 1), date(2025, 6, 1), ["close"], _compute_second)
    assert evicted_before_second_compute is True
    assert len(cache._cache) == 1

    # 2. _strategy_worker_slot_kind switches to "exclusive" under <2.5 GiB cgroup/host budgets
    monkeypatch.setattr(
        mb, "memory_budget", lambda vm=None: mb.MemoryBudget(1024 * 1024**2, 512 * 1024**2)
    )
    assert backtest_api._strategy_worker_slot_kind() == "exclusive"

    monkeypatch.setattr(
        mb, "memory_budget", lambda vm=None: mb.MemoryBudget(8 * 1024**3, 6 * 1024**3)
    )
    assert backtest_api._strategy_worker_slot_kind() == "normal"

    # 3. attach_ext_columns with empty frozenset names returns input frame without disk scan
    base = pl.DataFrame({"symbol": ["000001.SZ"], "date": [date(2026, 12, 21)], "close": [12.3]})
    out = ext_factors.attach_ext_columns(base, include_snapshot=False, names=frozenset())
    assert out.columns == ["symbol", "date", "close"]


def test_panel_evidence_run_projects_empty_ext_columns_even_when_alt_configs_exist(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Formal panel runs with full_feature_fallback=False and no ext_columns must not load all ext_data."""
    from app.config import settings
    from tests.signal_seeds import install_pipeline_caches

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    install_pipeline_caches(monkeypatch)
    ensure_hs300_alt_config(tmp_path)

    symbols = ["000001.SZ", "600000.SH"]
    start = date(2024, 1, 2)
    for i in range(12):
        d = start + timedelta(days=i)
        kp = tmp_path / "kline_daily_enriched" / f"date={d.isoformat()}" / "part.parquet"
        kp.parent.mkdir(parents=True, exist_ok=True)
        pl.DataFrame(
            [
                {
                    "symbol": sym,
                    "date": d,
                    "open": 10.0 + i + s_idx,
                    "high": 11.0 + i + s_idx,
                    "low": 9.5 + i + s_idx,
                    "close": 10.5 + i + s_idx,
                    "raw_close": 10.5 + i + s_idx,
                    "raw_high": 11.0 + i + s_idx,
                    "raw_low": 9.5 + i + s_idx,
                    "volume": 100_000.0,
                    "amount": 1_000_000.0,
                    "turnover_rate": 1.0,
                    "consecutive_limit_ups": 0,
                    "consecutive_limit_downs": 0,
                }
                for s_idx, sym in enumerate(symbols)
            ]
        ).write_parquet(kp)
        ap = tmp_path / "ext_data" / "alt_hs300" / "timeseries" / f"date={d.isoformat()}" / "part.parquet"
        ap.parent.mkdir(parents=True, exist_ok=True)
        pl.DataFrame(
            [{"symbol": sym, **{f.name: float(i + 1) for f in alt_fields()}} for sym in symbols]
        ).write_parquet(ap)

    inst_path = tmp_path / "instruments" / "part.parquet"
    inst_path.parent.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(
        {
            "symbol": symbols,
            "name": ["PingAn", "SPDB"],
            "float_shares": [1e9, 2e9],
            "total_shares": [2e9, 3e9],
        }
    ).write_parquet(inst_path)

    strat_dir = tmp_path / "strategies" / "custom"
    strat_dir.mkdir(parents=True, exist_ok=True)
    (strat_dir / "panel_no_ext.py").write_text(
        """
import polars as pl
META = {"id": "panel_no_ext", "name": "panel_no_ext", "params": [], "scoring": {}}
EXECUTION_BACKEND = "python_history_legacy"
LOOKBACK_DAYS = 2
REQUIRED_FEATURES = frozenset({"symbol", "date", "close", "volume"})
def filter_history(df, params):
    return df.filter(pl.col("close") > 0).with_columns(pl.lit(1.0).alias("score"))
""",
        encoding="utf-8",
    )

    seen_names: list[frozenset[str] | None] = []
    orig_attach = ext_factors.attach_ext_columns

    def _spy_attach(frame: pl.DataFrame, **kwargs):
        seen_names.append(kwargs.get("names"))
        return orig_attach(frame, **kwargs)

    monkeypatch.setattr(ext_factors, "attach_ext_columns", _spy_attach)
    store = DataStore(tmp_path)
    try:
        repo = KlineRepository(store)
        service = StrategyBacktestService(BacktestEngine(repo), StrategyEngine(strategy_dirs=[strat_dir]))
        res = service.run_with_evidence(
            StrategyBacktestConfig(
                strategy_id="panel_no_ext",
                symbols=symbols,
                start=date(2024, 1, 5),
                end=date(2024, 1, 13),
                overrides={"basic_filter": {"enabled": False}},
            )
        )
        assert res.error is None
        assert res.evidence["lookahead"]["status"] == "passed"
        assert seen_names == [frozenset()]
        base_fields = res.evidence["data"]["datasets"]["daily_base"]["fields"]
        assert not any(f.startswith("ext_alt_hs300_") for f in base_fields)
    finally:
        store.db.close()


def test_v1_to_v2_seed_marker_upgrade_and_allweather_evidence_causality(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify v1->v2 marker upgrade seeds new All-Weather candidates without duplicating/overwriting v1, plus causal evidence."""
    import json

    from app.config import settings
    from app.custom.hs300_alt.seeds import SEED_MARKER_REL, SEED_MARKER_VERSION
    from tests.signal_seeds import install_pipeline_caches

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    install_pipeline_caches(monkeypatch)

    symbols = [
        "000001.SZ",
        "000333.SZ",
        "000651.SZ",
        "002415.SZ",
        "300750.SZ",
        "600036.SH",
        "600276.SH",
        "600519.SH",
    ]
    industries = {
        "000001.SZ": "银行",
        "600036.SH": "银行",
        "000333.SZ": "家用电器",
        "000651.SZ": "家用电器",
        "002415.SZ": "电子",
        "300750.SZ": "电力设备",
        "600276.SH": "医药生物",
        "600519.SH": "食品饮料",
    }
    inst_dir = tmp_path / "instruments"
    inst_dir.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(
        {
            "symbol": symbols,
            "code": [s[:6] for s in symbols],
            "name": [f"样本{i}" for i in range(len(symbols))],
            "total_shares": [2_000_000_000.0] * len(symbols),
            "float_shares": [1_500_000_000.0] * len(symbols),
            "list_date": ["2015-01-01"] * len(symbols),
        }
    ).write_parquet(inst_dir / "instruments.parquet")

    hy_dir = tmp_path / "ext_data" / "ext_hy_ths"
    hy_dir.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(
        {
            "symbol": symbols,
            "所属同花顺行业": [industries[s] for s in symbols],
        }
    ).write_parquet(hy_dir / "part.parquet")

    periods = [
        ("2025-03-31", "2025-04-20", 1),
        ("2025-06-30", "2025-08-15", 2),
        ("2025-09-30", "2025-10-20", 3),
        ("2025-12-31", "2026-03-20", 4),
        ("2026-03-31", "2026-04-20", 1),
    ]
    m_rows, b_rows, i_rows, c_rows = [], [], [], []
    for s_idx, sym in enumerate(symbols):
        for p_idx, (pend, ann, q_num) in enumerate(periods):
            rev = float((100.0 + s_idx * 18.0) * q_num)
            ni = float((22.0 + s_idx * 4.0) * q_num)
            ocf = float((26.0 + s_idx * 5.0) * q_num)
            ta = 900.0 + s_idx * 90.0 + p_idx * 25.0
            m_rows.append(
                {
                    "symbol": sym,
                    "period_end": pend,
                    "announce_date": ann,
                    "bps": 12.0 + s_idx,
                    "roe": 11.0 + s_idx * 1.2,
                    "gross_margin": 34.0,
                    "net_margin": 20.0,
                    "revenue_yoy": 10.0 + s_idx,
                    "net_income_yoy": 12.0 + s_idx * 1.5,
                    "debt_to_asset_ratio": 40.0,
                    "eps_basic": 1.4,
                    "revenue": rev,
                    "net_income": ni,
                }
            )
            b_rows.append(
                {
                    "symbol": sym,
                    "period_end": pend,
                    "announce_date": ann,
                    "total_assets": ta,
                    "total_liabilities": ta * 0.4,
                    "total_equity": ta * 0.6,
                    "inventory": 55.0,
                    "accounts_receivable": 45.0,
                    "accounts_payable": 35.0,
                    "cash_and_equivalents": 220.0,
                }
            )
            i_rows.append(
                {
                    "symbol": sym,
                    "period_end": pend,
                    "announce_date": ann,
                    "revenue": rev,
                    "operating_costs": rev * 0.66,
                    "operating_profit": ni * 1.2,
                    "total_profit": ni * 1.2,
                    "selling_expenses": 5.0,
                    "management_expenses": 5.0,
                }
            )
            c_rows.append(
                {
                    "symbol": sym,
                    "period_end": pend,
                    "announce_date": ann,
                    "net_operating_cash_flow": ocf,
                    "net_investing_cash_flow": -10.0,
                }
            )
    for sub, rows in (
        ("metrics", m_rows),
        ("balance_sheet", b_rows),
        ("income", i_rows),
        ("cash_flow", c_rows),
    ):
        out = tmp_path / "financials" / sub / "part.parquet"
        out.parent.mkdir(parents=True, exist_ok=True)
        pl.DataFrame(rows).write_parquet(out)

    trading_days: list[date] = []
    cur = date(2026, 8, 18)
    while cur <= date(2026, 12, 18):
        if cur.weekday() < 5:
            trading_days.append(cur)
        cur += timedelta(days=1)

    ensure_hs300_alt_config(tmp_path)
    for d_idx, d in enumerate(trading_days):
        day_rows = []
        alt_rows = []
        for s_idx, sym in enumerate(symbols):
            px = (30.0 + s_idx * 6.0) * (
                1.0 + d_idx * (0.001 + s_idx * 0.0002) + 0.005 * np.sin(d_idx * 0.35 + s_idx)
            )
            day_rows.append(
                {
                    "symbol": sym,
                    "name": f"样本{s_idx}",
                    "date": d,
                    "open": px * 0.997,
                    "high": px * 1.01,
                    "low": px * 0.99,
                    "close": px,
                    "raw_close": px,
                    "raw_high": px * 1.01,
                    "raw_low": px * 0.99,
                    "prev_close": px * 0.996,
                    "volume": 6_000_000.0,
                    "amount": 180_000_000.0,
                    "turnover_rate": 1.4,
                    "change_pct": 0.004,
                    "consecutive_limit_ups": 0,
                    "consecutive_limit_downs": 0,
                    "signal_limit_up": False,
                    "signal_limit_down": False,
                }
            )
            alt_rows.append(
                {
                    "symbol": sym,
                    **{f.name: float((s_idx + 1) * 0.5 + (d_idx % 5) * 0.1) for f in alt_fields()},
                }
            )
        for tbl in ("kline_daily", "kline_daily_enriched"):
            kp = tmp_path / tbl / f"date={d.isoformat()}" / "part.parquet"
            kp.parent.mkdir(parents=True, exist_ok=True)
            pl.DataFrame(day_rows).write_parquet(kp)
        ap = tmp_path / "ext_data" / "alt_hs300" / "timeseries" / f"date={d.isoformat()}" / "part.parquet"
        ap.parent.mkdir(parents=True, exist_ok=True)
        pl.DataFrame(alt_rows).write_parquet(ap)

    ext_factors.invalidate_ext_caches()

    # 1. Simulate a pre-existing v1 installation:
    #    First seed full pack, then remove v2 artifacts, customize one v1 candidate, delete another v1 candidate,
    #    and downgrade marker to version=1.
    initial = seed_hs300_research_pack(tmp_path)
    assert initial["created_candidates"] == 10

    for v2_fid in ("uf_hs300_quality_growth_trend", "uf_hs300_allweather_core"):
        (tmp_path / "user_data" / "custom_factors" / f"{v2_fid}.json").unlink()
    for v2_sid in ("hs300_allweather_barbell_p15_c2", "hs300_allweather_global_p15_c2"):
        (tmp_path / "strategies" / "paper_ready" / f"{v2_sid}.py").unlink()

    cstore = CandidateStore(tmp_path)
    for item in list(cstore.list()):
        if item["source_id"] in {
            "hs300_allweather_barbell_p15_c2",
            "hs300_allweather_global_p15_c2",
            "hs300_r814a_strict_past_r775_p10_c3",  # simulate user deleting one v1 candidate
        }:
            cstore.delete(item["id"])
        elif item["source_id"] == "hs300_r813a_half_neutral_p15_c2":
            cstore.update(item["id"], name="用户自定义备注名称_R813A", status="pending")

    marker_path = tmp_path / SEED_MARKER_REL
    marker_path.write_text(
        json.dumps({"version": 1, "seeded_at": "2026-12-20T00:00:00", "data_as_of": "2026-12-10"}),
        encoding="utf-8",
    )

    # 2. Run seed_hs300_research_pack on the v1 installation -> must upgrade cleanly to v2!
    upgraded = seed_hs300_research_pack(tmp_path)
    assert upgraded["written_factors"] == 2
    assert upgraded["written_strategies"] == 2
    assert upgraded["created_candidates"] == 2
    marker_after = json.loads(marker_path.read_text(encoding="utf-8"))
    assert marker_after["version"] == SEED_MARKER_VERSION == 2

    after_cands = cstore.list()
    by_source = {(c["kind"], c["source_id"]): c for c in after_cands}
    assert len(after_cands) == len(by_source) == 9  # 7 remaining v1 + 2 newly seeded v2 (zero duplicates!)
    assert ("strategy", "hs300_r814a_strict_past_r775_p10_c3") not in by_source  # deleted v1 stays deleted
    edited_v1 = by_source[("strategy", "hs300_r813a_half_neutral_p15_c2")]
    assert edited_v1["name"] == "用户自定义备注名称_R813A"
    assert edited_v1["status"] == "pending"
    assert edited_v1["config"]["end"] == "2026-12-18"
    for v2_sid in ("hs300_allweather_barbell_p15_c2", "hs300_allweather_global_p15_c2"):
        v2_cand = by_source[("strategy", v2_sid)]
        assert v2_cand["config"]["start"] == "2018-01-02"
        assert v2_cand["config"]["end"] == "2026-12-18"
        assert v2_cand["config"]["hs300"] is True
        assert v2_cand["config"]["stamp_tax_schedule"] == "ashare_statutory"

    # Second run after v2 upgrade (even after deleting a v2 candidate) must be strictly idempotent
    cstore.delete(by_source[("strategy", "hs300_allweather_global_p15_c2")]["id"])
    repeat = seed_hs300_research_pack(tmp_path)
    assert repeat["written_factors"] == 0
    assert repeat["written_strategies"] == 0
    assert repeat["created_candidates"] == 0

    # 3. Formal run_with_evidence causal audit on both new All-Weather strategies (with local hs300 cache)
    hs300_dir = tmp_path / "hs300"
    hs300_dir.mkdir(parents=True, exist_ok=True)
    padded_300 = symbols + [f"{601000 + i:06d}.SH" for i in range(300 - len(symbols))]
    (hs300_dir / "current_members.json").write_text(
        json.dumps(
            {
                "as_of": "2026-12-18",
                "fetched_at": "2026-12-18T15:30:00+08:00",
                "source": "csindex",
                "index_code": "000300",
                "count": 300,
                "members": [{"symbol": s, "code": s[:6], "name": s} for s in padded_300],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    store = DataStore(tmp_path)
    try:
        repo = KlineRepository(store)
        engine = StrategyEngine(
            strategy_dirs=[tmp_path / "strategies" / "paper_ready"],
            override_loader=lambda sid: strategy_config.load_override(tmp_path, sid),
            industry_loader=industry_loader_for(tmp_path),
        )
        bt_svc = StrategyBacktestService(BacktestEngine(repo), engine)
        for sid in ("hs300_allweather_barbell_p15_c2", "hs300_allweather_global_p15_c2"):
            res = bt_svc.run_with_evidence(
                StrategyBacktestConfig(
                    strategy_id=sid,
                    symbols=symbols,
                    start=trading_days[62],
                    end=trading_days[-1],
                    params={
                        "entry_score": 45.0,
                        "exit_score": 20.0,
                        "top_rank": 8,
                        "max_industry_positions": 2,
                    },
                    matching="open_t+1",
                    entry_fill="open_t+1",
                    exit_fill="open_t+1",
                    commission_pct=0.0002,
                    stamp_tax_pct=0.0005,
                    stamp_tax_schedule="ashare_statutory",
                    slippage_bps=5.0,
                    max_positions=4,
                    hs300=True,
                )
            )
            assert res.error is None, f"{sid} failed: {res.error}"
            assert res.evidence["persistence"]["status"] == "saved"
            assert res.evidence["lookahead"]["status"] == "passed"
            assert res.evidence["execution_timing"]["status"] == "passed"
            assert res.stats["n_trades"] >= 1
    finally:
        store.db.close()
