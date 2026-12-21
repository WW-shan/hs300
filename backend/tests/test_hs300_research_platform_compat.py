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
    assert seed1["written_factors"] == 8
    assert seed1["written_strategies"] == 5
    assert seed1["created_candidates"] == 8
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
    assert len(strat_cands) == 5
    for cand in strat_cands:
        assert cand["config"]["hs300"] is True
        assert cand["config"]["stamp_tax_schedule"] == "ashare_statutory"
        assert cand["config"]["end"] == "2026-12-18"
        snap = make_snapshot(tmp_path, engine, {"config": cand["config"], "label": cand["name"]}, acc)
        assert snap["snapshot"]["strategy_id"] == cand["source_id"]

    # Run StrategyEngine (/screener & /paper) on half-neutral & asset-turnover strategies
    history_df = pl.DataFrame(all_panel_rows)
    as_of = trading_days[-1]
    ctx = StrategyDataContext(
        asset_type="stock",
        timeframe="1d",
        as_of=as_of,
        current=history_df.filter(pl.col("date") == as_of),
        history=history_df,
    )
    for sid in ("hs300_r813a_half_neutral_p15_c2", "hs300_r814a_static13_cq_at_p15_c2"):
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
