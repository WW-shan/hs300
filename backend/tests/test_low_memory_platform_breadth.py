"""Low-memory platform breadth regression tests.

Covers:
1. DuckDB memory_limit, threads, temp_directory spill, read-only dir fallback,
   and Screener SQL external_access lockdown ordering (DuckDB 1.5+).
2. HeavyJobLimiter low-memory serialization (no concurrent heavy jobs) and
   extended queue timeout (600s) without breaking explicit unit-test limiters.
3. PIT attach_fundamental_factors zero-leak column attachment & order invariance.
4. Low-memory FactorBacktestService.run & run_batch bit-identical equivalence
   across base, technical, virtual, PIT fundamental, ext_alt_hs300, custom
   (uf_r811a_static13_cq, uf_r814a_static13_cq_at, uf_r814a_strict_past_r775),
   and composite (cf_r814a_quality_dividend_at) factors with active date/symbol
   chunking, single-factor column residency, and cache release.
5. sync_hs300_alt_incremental heavy-job slot + cache cleanup and low-memory
   kline_sync batch persistence.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path

import duckdb
import numpy as np
import polars as pl
import pyarrow as pa
import pytest

from app.backtest.engine import BacktestEngine
from app.backtest.factor import (
    FactorBacktestService,
    FactorBatchConfig,
    FactorConfig,
)
from app.backtest.fundamentals import (
    attach_fundamental_factors,
    load_fundamental_snapshot,
)
from app.config import settings
from app.custom.hs300_alt.builder import alt_fields, sync_hs300_alt_incremental
from app.custom.hs300_alt.seeds import seed_hs300_research_pack
from app.factors import ext_factors, materialize_cache
from app.repository import DataStore, KlineRepository
from app.services import heavy_job_limiter as hjl
from app.services import memory_budget as mb
from app.services.screener import ScreenerService


@pytest.fixture(autouse=True)
def _isolate_factor_registry():
    from app.factors.registry import all_factors, unregister_factor

    before_ids = {spec.id for spec in all_factors()}
    yield
    for spec in list(all_factors()):
        if spec.id not in before_ids:
            unregister_factor(spec.id)
    ext_factors._frame_cache.clear()
    ext_factors._sync_state = None
    materialize_cache.clear_memory_cache()


def _force_low_memory(monkeypatch: pytest.MonkeyPatch, low: bool = True) -> None:
    gib = 1024**3
    budget = (
        mb.MemoryBudget(int(1.15 * gib), int(0.4 * gib))
        if low
        else mb.MemoryBudget(16 * gib, 12 * gib)
    )
    monkeypatch.setattr(mb, "memory_budget", lambda vm=None: budget)


def test_duckdb_low_memory_bounds_spill_and_readonly_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _force_low_memory(monkeypatch, True)

    store = DataStore(data_dir=tmp_path)
    try:
        mem_limit, threads, temp_dir = store.db.execute(
            "SELECT current_setting('memory_limit'), "
            "current_setting('threads'), "
            "current_setting('temp_directory')"
        ).fetchone()
        assert int(threads) == 2
        assert "MiB" in str(mem_limit) or "MB" in str(mem_limit)
        expected_tmp = tmp_path / ".duckdb_tmp"
        assert expected_tmp.is_dir()
        assert Path(str(temp_dir)).resolve() == expected_tmp.resolve()
    finally:
        store.close()

    # Read-only / blocked temp_directory creation must never fail connection open
    blocked_parent = tmp_path / "not_a_dir"
    blocked_parent.write_text("file-blocking-mkdir", encoding="utf-8")
    con = duckdb.connect(":memory:")
    try:
        mb.configure_duckdb_connection(
            con, data_dir=blocked_parent, disable_external_access=True
        )
        ext_access = con.execute("SELECT current_setting('enable_external_access')").fetchone()[0]
        assert ext_access is False
    finally:
        con.close()


def test_screener_duckdb_spills_under_tight_limit_while_blocking_external_io(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _force_low_memory(monkeypatch, True)
    monkeypatch.setattr(mb, "LOW_MEMORY_DUCKDB_LIMIT", "16MB")

    store = DataStore(data_dir=tmp_path)
    try:
        repo = KlineRepository(store)
        svc = ScreenerService(repo, asset_type="stock")
        # Construct a ~28 MB Arrow-backed DataFrame (> 16MB DuckDB memory_limit)
        n_rows = 400_000
        big_panel = pl.DataFrame(
            {
                "symbol": [f"{i % 5000:06d}.SZ" for i in range(n_rows)],
                "name": [f"StockNamePadding_{i:07d}_XYZ" for i in range(n_rows)],
                "close": np.linspace(5.0, 200.0, n_rows),
                "amount": np.linspace(1e6, 1e9, n_rows),
                "turnover_rate": np.linspace(0.5, 15.0, n_rows),
            }
        )
        monkeypatch.setattr(svc, "_assert_integrity", lambda *_a, **_kw: None)
        monkeypatch.setattr(svc, "_load_enriched_for_date", lambda _d: big_panel)

        res = svc.run(
            date(2026, 12, 21),
            ["close > 10.0", "turnover_rate >= 0.5"],
            order_by="name DESC, close DESC",
            limit=5,
        )
        assert res.total == 5
        assert res.rows[0]["close"] > 199.0

        # External file read injection MUST still fail closed despite temp_directory setup
        secret_parquet = tmp_path / "secret.parquet"
        pl.DataFrame(
            {
                "symbol": ["999999.SH"],
                "name": ["LEAK"],
                "close": [999.0],
                "amount": [999.0],
                "turnover_rate": [9.9],
            }
        ).write_parquet(secret_parquet)
        injected = svc.run(
            date(2026, 12, 21),
            [f"1=1) UNION SELECT * FROM read_parquet('{secret_parquet}') --"],
            limit=5,
        )
        assert injected.rows == []

        # Also verify direct DuckDB spill with configure_duckdb_connection
        con = duckdb.connect(":memory:")
        try:
            mb.configure_duckdb_connection(
                con, data_dir=tmp_path, disable_external_access=True
            )
            tbl = pa.table(
                {
                    "id": list(range(800_000)),
                    "payload": [f"item_{i % 20000:06d}_padding" for i in range(800_000)],
                }
            )
            con.register("t", tbl)
            top = con.execute("SELECT id FROM t ORDER BY payload DESC, id DESC LIMIT 1").fetchone()
            assert top == (799999,)
        finally:
            con.close()
    finally:
        store.close()


def test_heavy_job_limiter_serializes_and_extends_timeout_on_low_memory(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(hjl, "_HEAVY_MIN_AVAILABLE_BYTES", 0)
    limiter = hjl.HeavyJobLimiter(capacity=2, low_memory_serialize=True)

    # High-memory: 2 normal jobs run concurrently
    _force_low_memory(monkeypatch, False)
    assert limiter._effective_queue_timeout() == 120
    assert limiter.acquire("normal", timeout=0)
    assert limiter.in_use == 1
    assert limiter.acquire("normal", timeout=0)
    assert limiter.in_use == 2
    limiter.release("normal")
    limiter.release("normal")
    assert limiter.in_use == 0

    # Low-memory: 1st normal job reserves full capacity; nested exclusive/normal reuses cleanly
    _force_low_memory(monkeypatch, True)
    assert limiter._effective_queue_timeout() >= 600
    with limiter.slot("normal", timeout=0):
        assert limiter.in_use == 2
        assert limiter.available == 0
        # Nested exclusive inside normal on low-memory must reuse without upgrade failure
        with limiter.slot("exclusive", timeout=0), limiter.slot("normal", timeout=0):
            assert limiter.in_use == 2
    assert limiter.in_use == 0


def test_attach_fundamental_factors_drops_intermediate_snapshot_columns(
    tmp_path: Path,
) -> None:
    fin_root = tmp_path / "financials"
    periods = [
        ("2024-03-31", "2024-04-25", 1),
        ("2024-06-30", "2024-08-20", 2),
        ("2024-09-30", "2024-10-25", 3),
        ("2024-12-31", "2025-03-28", 4),
        ("2025-03-31", "2025-04-26", 1),
    ]
    m_rows, b_rows, i_rows, c_rows = [], [], [], []
    for sym in ("600000.SH", "000333.SZ"):
        for idx, (pend, ann, q_num) in enumerate(periods):
            rev = float(100.0 * q_num)
            ni = float(20.0 * q_num)
            ocf = float(25.0 * q_num)
            ta = 900.0 + idx * 50.0
            m_rows.append(
                {
                    "symbol": sym,
                    "period_end": pend,
                    "announce_date": ann,
                    "bps": 8.0,
                    "roe": 15.0,
                    "gross_margin": 30.0,
                    "net_margin": 20.0,
                    "revenue_yoy": 10.0,
                    "net_income_yoy": 12.0,
                    "debt_to_asset_ratio": 42.0,
                    "eps_basic": 1.2,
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
                    "total_liabilities": ta * 0.42,
                    "total_equity": ta * 0.58,
                }
            )
            i_rows.append(
                {
                    "symbol": sym,
                    "period_end": pend,
                    "announce_date": ann,
                    "revenue": rev,
                    "operating_costs": rev * 0.7,
                    "operating_profit": ni * 1.2,
                    "total_profit": ni * 1.2,
                }
            )
            c_rows.append(
                {
                    "symbol": sym,
                    "period_end": pend,
                    "announce_date": ann,
                    "net_operating_cash_flow": ocf,
                }
            )
    for name, rows in (
        ("metrics", m_rows),
        ("balance_sheet", b_rows),
        ("income", i_rows),
        ("cash_flow", c_rows),
    ):
        p = fin_root / name / "part.parquet"
        p.parent.mkdir(parents=True, exist_ok=True)
        pl.DataFrame(rows).write_parquet(p)

    snap = load_fundamental_snapshot(tmp_path)
    # Intentionally unsorted panel with extra pre-existing column
    panel = pl.DataFrame(
        {
            "symbol": ["000333.SZ", "600000.SH", "000333.SZ"],
            "date": [date(2025, 4, 28), date(2025, 4, 25), date(2025, 4, 25)],
            "close": [40.0, 16.0, 39.0],
            "raw_close": [40.0, 16.0, 39.0],
            "keep_me": [1, 2, 3],
        }
    )
    requested = ["roe_latest", "pb_latest", "ep_latest", "debt_ratio_latest", "asset_turnover_ttm"]
    out = attach_fundamental_factors(panel, snap, requested)

    assert out.columns == ["symbol", "date", "close", "raw_close", "keep_me", *requested]
    for leaked in ("roe", "bps", "eps_basic", "debt_to_asset_ratio", "_effective", "_announce_metrics"):
        assert leaked not in out.columns
    assert out["keep_me"].to_list() == [1, 2, 3]
    assert out["pb_latest"][0] == pytest.approx(40.0 / 8.0)
    assert out["ep_latest"][0] == pytest.approx(1.2 / 40.0)


def _seed_official_members(root: Path, symbols: list[str]) -> None:
    from app.hs300 import current

    members = symbols + [f"{600000+i}.SH" for i in range(300 - len(symbols))]
    current._write_cache(root / "hs300" / "current_members.json", current.CurrentMembers(
        as_of="2020-01-01", source="csindex", fetched_at=current._now_iso(),
        members=tuple({"symbol": s, "name": f"M{i}"} for i, s in enumerate(members)),
    ))


def _seed_factor_fixture(root: Path, n_days: int = 85, n_symbols: int = 8) -> tuple[list[str], list[date]]:
    symbols = [f"{i:06d}.SZ" for i in range(1, n_symbols + 1)]
    _seed_official_members(root, symbols[:6])

    # PIT financials (5 continuous quarters)
    periods = [
        ("2025-03-31", "2025-04-20", 1),
        ("2025-06-30", "2025-08-15", 2),
        ("2025-09-30", "2025-10-20", 3),
        ("2025-12-31", "2026-01-20", 4),
        ("2026-03-31", "2026-02-10", 1),
    ]
    m_rows, b_rows, i_rows, c_rows = [], [], [], []
    for s_idx, sym in enumerate(symbols):
        for p_idx, (pend, ann, q_num) in enumerate(periods):
            rev = float((90.0 + s_idx * 12.0) * q_num)
            ni = float((18.0 + s_idx * 2.5) * q_num)
            ocf = float((22.0 + s_idx * 3.0) * q_num)
            ta = 800.0 + s_idx * 60.0 + p_idx * 25.0
            m_rows.append(
                {
                    "symbol": sym,
                    "period_end": pend,
                    "announce_date": ann,
                    "bps": 10.0 + s_idx * 0.7,
                    "roe": 11.0 + s_idx * 1.1,
                    "gross_margin": 32.0,
                    "net_margin": 19.0,
                    "revenue_yoy": 9.0 + s_idx,
                    "net_income_yoy": 11.0 + s_idx,
                    "debt_to_asset_ratio": 35.0 + s_idx,
                    "eps_basic": 1.1 + s_idx * 0.1,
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
                    "total_liabilities": ta * 0.35,
                    "total_equity": ta * 0.65,
                }
            )
            i_rows.append(
                {
                    "symbol": sym,
                    "period_end": pend,
                    "announce_date": ann,
                    "revenue": rev,
                    "operating_costs": rev * 0.68,
                    "operating_profit": ni * 1.15,
                    "total_profit": ni * 1.15,
                }
            )
            c_rows.append(
                {
                    "symbol": sym,
                    "period_end": pend,
                    "announce_date": ann,
                    "net_operating_cash_flow": ocf,
                }
            )
    for sub, rows in (
        ("metrics", m_rows),
        ("balance_sheet", b_rows),
        ("income", i_rows),
        ("cash_flow", c_rows),
    ):
        out = root / "financials" / sub / "part.parquet"
        out.parent.mkdir(parents=True, exist_ok=True)
        pl.DataFrame(rows).write_parquet(out)

    trading_days: list[date] = []
    cur = date(2026, 2, 2)
    while len(trading_days) < n_days:
        if cur.weekday() < 5:
            trading_days.append(cur)
        cur += timedelta(days=1)

    fields = alt_fields()
    for d_idx, d in enumerate(trading_days):
        k_rows = []
        alt_rows = []
        for s_idx, sym in enumerate(symbols):
            px = (20.0 + s_idx * 4.0) * (
                1.0 + d_idx * (0.001 + s_idx * 0.0002) + 0.01 * np.sin(d_idx * 0.35 + s_idx)
            )
            k_rows.append(
                {
                    "symbol": sym,
                    "date": d,
                    "open": px * 0.995,
                    "high": px * 1.012,
                    "low": px * 0.988,
                    "close": px,
                    "raw_close": px,
                    "raw_high": px * 1.012,
                    "raw_low": px * 0.988,
                    "volume": 2_000_000.0 + s_idx * 150_000.0 + d_idx * 1_000.0,
                    "amount": 50_000_000.0 + s_idx * 5_000_000.0,
                    "turnover_rate": 1.1 + s_idx * 0.15 + 0.05 * np.cos(d_idx * 0.2),
                    "consecutive_limit_ups": 0,
                    "consecutive_limit_downs": 0,
                }
            )
            alt_row: dict[str, object] = {"symbol": sym}
            for f_idx, f in enumerate(fields):
                alt_row[f.name] = float(
                    (s_idx + 1) * 0.3 + np.sin(d_idx * 0.17 + f_idx * 0.1 + s_idx * 0.4)
                )
            alt_rows.append(alt_row)
        for tbl in ("kline_daily", "kline_daily_enriched"):
            kp = root / tbl / f"date={d.isoformat()}" / "part.parquet"
            kp.parent.mkdir(parents=True, exist_ok=True)
            pl.DataFrame(k_rows).write_parquet(kp)
        ap = root / "ext_data" / "alt_hs300" / "timeseries" / f"date={d.isoformat()}" / "part.parquet"
        ap.parent.mkdir(parents=True, exist_ok=True)
        pl.DataFrame(alt_rows).write_parquet(ap)

    seed_hs300_research_pack(root)
    ext_factors.invalidate_ext_caches(root)
    ext_factors.ensure_synced(root)
    return symbols, trading_days


def test_low_memory_factor_run_and_batch_match_full_memory_across_all_factor_families(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import app.backtest.factor as factor_mod
    import app.hs300.current as hs300_current

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(hjl, "_HEAVY_MIN_AVAILABLE_BYTES", 0)
    _symbols, trading_days = _seed_factor_fixture(tmp_path, n_days=85, n_symbols=8)
    monkeypatch.setattr(
        hs300_current,
        "default_cache_path",
        lambda: tmp_path / "hs300" / "current_members.json",
    )

    # Lower chunk thresholds so 85 days x 8 symbols = 680 rows actively exercises:
    # - Mode 1 date chunking (12 days/chunk)
    # - Mode 2 symbol chunking (3 symbols/chunk)
    # - Mode 3 topological stage-by-stage + date-chunked child materialization
    monkeypatch.setattr(factor_mod, "_LOW_MEMORY_DATE_CHUNK_MIN_ROWS", 20)
    monkeypatch.setattr(factor_mod, "_LOW_MEMORY_DATE_CHUNK_DAYS", 12)
    monkeypatch.setattr(factor_mod, "_LOW_MEMORY_SYMBOL_CHUNK_SIZE", 3)

    factor_list = [
        "turnover_rate",
        "ma20_bias",
        "rsi_14",
        "pb_latest",
        "asset_turnover_ttm",
        "ext_alt_hs300_dividend_yield",
        "uf_r811a_static13_cq",
        "uf_r814a_static13_cq_at",
        "uf_r814a_strict_past_r775",
        "cf_r814a_quality_dividend_at",
    ]
    start_d = trading_days[62]
    end_d = trading_days[-1]

    store = DataStore(data_dir=tmp_path)
    try:
        repo = KlineRepository(store)
        engine_hi = BacktestEngine(repo)
        svc_hi = FactorBacktestService(engine_hi)

        regime_map = {
            d.isoformat(): ("bull" if i % 2 == 0 else "bear", 68.0 if i % 2 == 0 else 32.0)
            for i, d in enumerate(trading_days)
        }
        _force_low_memory(monkeypatch, False)
        batch_hi = svc_hi.run_batch(
            FactorBatchConfig(
                factor_names=factor_list,
                symbols=None,
                start=start_d,
                end=end_d,
                n_groups=3,
                rebalance="daily",
                hs300=False,
            ),
            regime_by_date=regime_map,
        )
        single_r775_hi = svc_hi.run(
            FactorConfig(
                factor_name="uf_r814a_strict_past_r775",
                symbols=None,
                start=start_d,
                end=end_d,
                n_groups=3,
                rebalance="weekly",
                hs300=True,
            ),
            regime_by_date=regime_map,
        )

        # Now run in low-memory mode and spy on _evaluate_panel & load_panel calls
        engine_lo = BacktestEngine(repo)
        svc_lo = FactorBacktestService(engine_lo)
        _force_low_memory(monkeypatch, True)

        load_calls = 0
        orig_load = engine_lo.load_panel

        def _spy_load(*args, **kwargs):
            nonlocal load_calls
            load_calls += 1
            return orig_load(*args, **kwargs)

        eval_col_counts: list[int] = []
        orig_eval = svc_lo._evaluate_panel

        def _spy_eval(panel: pl.DataFrame, *args, **kwargs):
            eval_col_counts.append(len(panel.columns))
            return orig_eval(panel, *args, **kwargs)

        monkeypatch.setattr(engine_lo, "load_panel", _spy_load)
        monkeypatch.setattr(svc_lo, "_evaluate_panel", _spy_eval)

        batch_lo = svc_lo.run_batch(
            FactorBatchConfig(
                factor_names=factor_list,
                symbols=None,
                start=start_d,
                end=end_d,
                n_groups=3,
                rebalance="daily",
                hs300=False,
            ),
            regime_by_date=regime_map,
        )
        assert load_calls == 1, "low-memory run_batch must load backbone panel only once"
        # Every _evaluate_panel call receives at most: symbol, date, close, 4 returns, 1 factor = 8 cols!
        assert max(eval_col_counts) <= 8
        assert len(engine_lo._cache._cache) == 0
        assert len(ext_factors._frame_cache) == 0
        assert len(materialize_cache._lru) == 0

        assert batch_lo.error is None
        assert len(batch_lo.results) == len(factor_list)
        for hi_item, lo_item in zip(batch_hi.results, batch_lo.results, strict=True):
            assert lo_item.factor_name == hi_item.factor_name
            assert lo_item.error == hi_item.error, f"{lo_item.factor_name}: {lo_item.error}"
            assert lo_item.ic_mean == pytest.approx(hi_item.ic_mean)
            assert lo_item.ir == pytest.approx(hi_item.ir)
            assert lo_item.ic_win_rate == pytest.approx(hi_item.ic_win_rate)
            assert lo_item.coverage == pytest.approx(hi_item.coverage)
            assert lo_item.turnover == pytest.approx(hi_item.turnover)
            assert lo_item.long_short_return == pytest.approx(hi_item.long_short_return)
            assert lo_item.long_short_sharpe == pytest.approx(hi_item.long_short_sharpe)
            assert lo_item.ic_decay == hi_item.ic_decay
            assert lo_item.regime_stats == hi_item.regime_stats
            assert lo_item.q_value == pytest.approx(hi_item.q_value)

        single_r775_lo = svc_lo.run(
            FactorConfig(
                factor_name="uf_r814a_strict_past_r775",
                symbols=None,
                start=start_d,
                end=end_d,
                n_groups=3,
                rebalance="weekly",
                hs300=True,
            ),
            regime_by_date=regime_map,
        )
        assert single_r775_lo.error is None
        assert single_r775_lo.n_symbols == 6
        assert single_r775_lo.ic_mean == pytest.approx(single_r775_hi.ic_mean)
        assert single_r775_lo.turnover == pytest.approx(single_r775_hi.turnover)
        assert single_r775_lo.regime_stats == single_r775_hi.regime_stats
        assert single_r775_lo.long_short_stats == single_r775_hi.long_short_stats

        # Unknown factor & missing-fundamentals error isolation in low-memory mode
        err_single = svc_lo.run(
            FactorConfig(
                factor_name="nonexistent_factor_xyz",
                symbols=None,
                start=start_d,
                end=end_d,
            )
        )
        assert err_single.error is not None
        metrics_file = tmp_path / "financials" / "metrics" / "part.parquet"
        metrics_file.unlink()
        missing_fund_batch = svc_lo.run_batch(
            FactorBatchConfig(
                factor_names=["turnover_rate", "roe_latest"],
                symbols=None,
                start=start_d,
                end=end_d,
                n_groups=3,
                rebalance="daily",
                hs300=True,
            )
        )
        assert missing_fund_batch.error is None
        assert missing_fund_batch.results[0].error is None
        assert missing_fund_batch.results[0].n_symbols == 6
        assert missing_fund_batch.results[1].error is not None
        assert "财务数据" in missing_fund_batch.results[1].error
    finally:
        store.close()


def test_hs300_alt_incremental_clears_ext_cache_and_low_memory_kline_sync_chunks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.data_providers.capability_set import Cap, CapabilityLimits, CapabilitySet
    from app.services import kline_sync, preferences

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(hjl, "_HEAVY_MIN_AVAILABLE_BYTES", 0)
    _force_low_memory(monkeypatch, True)

    symbols = [f"{i:06d}.SZ" for i in range(1, 6)]
    _seed_official_members(tmp_path, symbols)
    inst_dir = tmp_path / "instruments"
    inst_dir.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(
        {
            "symbol": symbols,
            "code": [s[:6] for s in symbols],
            "name": [f"S{i}" for i in range(1, 6)],
            "total_shares": [1e9] * 5,
            "float_shares": [8e8] * 5,
        }
    ).write_parquet(inst_dir / "instruments.parquet")

    cur = date(2026, 9, 1)
    days: list[date] = []
    while len(days) < 65:
        if cur.weekday() < 5:
            days.append(cur)
        cur += timedelta(days=1)
    for idx, d in enumerate(days):
        p = tmp_path / "kline_daily_enriched" / f"date={d.isoformat()}" / "part.parquet"
        p.parent.mkdir(parents=True, exist_ok=True)
        pl.DataFrame(
            [
                {
                    "symbol": s,
                    "date": d,
                    "open": 10.0 + idx * 0.05,
                    "high": 10.2 + idx * 0.05,
                    "low": 9.8 + idx * 0.05,
                    "close": 10.1 + idx * 0.05,
                    "raw_close": 10.1 + idx * 0.05,
                    "volume": 1e6,
                    "amount": 1e7,
                    "turnover_rate": 1.0,
                }
                for s in symbols
            ]
        ).write_parquet(p)

    # Incremental refresh invalidates only the data directory that was written.
    active_key = (str(tmp_path), "alt_hs300", "timeseries", ("x",))
    unrelated_key = (str(tmp_path / "other"), *active_key[1:])
    for key in (active_key, unrelated_key):
        ext_factors._frame_cache[key] = ((), pl.DataFrame({"x": [1.0]}))
    summary = sync_hs300_alt_incremental(
        tmp_path, target_date=days[-1], force_target_date=True, refresh_online=False
    )
    assert summary["written_days"] > 0
    assert active_key not in ext_factors._frame_cache
    assert unrelated_key in ext_factors._frame_cache

    # Verify low-memory TickFlow sync_and_persist_daily_batch streams >500 symbols in <=500 batches
    store = DataStore(data_dir=tmp_path)
    try:
        repo = KlineRepository(store)
        monkeypatch.setattr(preferences, "get_daily_data_provider", lambda: "tickflow")
        batch_sizes: list[int] = []

        def _fake_sync_daily_batch(syms, **_kw):
            batch_sizes.append(len(syms))
            return pl.DataFrame(
                {
                    "symbol": syms,
                    "date": [date(2026, 12, 21)] * len(syms),
                    "open": [10.0] * len(syms),
                    "high": [10.5] * len(syms),
                    "low": [9.5] * len(syms),
                    "close": [10.2] * len(syms),
                    "volume": [1000.0] * len(syms),
                    "amount": [10200.0] * len(syms),
                }
            )

        monkeypatch.setattr(kline_sync, "sync_daily_batch", _fake_sync_daily_batch)
        big_syms = [f"{600000 + i:06d}.SH" for i in range(1205)]
        capset = CapabilitySet({Cap.KLINE_DAILY_BATCH: CapabilityLimits()})
        written = kline_sync.sync_and_persist_daily_batch(
            big_syms,
            repo,
            capset,
            start_date=datetime(2026, 12, 21),
            end_date=datetime(2026, 12, 21),
        )
        assert written == 1205
        assert batch_sizes == [500, 500, 205]
    finally:
        store.close()
