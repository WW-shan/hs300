"""Wave 2 regression coverage for the HS300 research and daily data paths."""
from __future__ import annotations

import json
import math
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path

import polars as pl
import pytest

from app.backtest.candidates import CandidateStore
from app.backtest.fundamentals import attach_fundamental_factors, load_fundamental_snapshot
from app.backtest.matrix import build_market_data_matrix
from app.custom.hs300_alt import seeds
from app.enriched_generation import EnrichedPublication
from app.factor_research.financial_pit import audit_financial_pit
from app.factors.dsl import FACTOR_COLUMN, compile_formula
from app.factors.py_expr import compile_python_expression
from app.hs300.current import CN_TZ
from app.indicators import pipeline
from app.jobs import daily_pipeline
from app.parquet import read_parquet_partition, scan_daily_parquet
from app.repository import DataStore, KlineRepository
from app.services import kline_sync
from app.services.screener import ScreenerService
from app.strategy.engine import StrategyDataContext, StrategyEngine
from app.strategy.research.factor_rank_research import FactorRankResearchMatrixStrategy

DATA = Path(__file__).resolve().parents[2] / "data"
DAY = date(2026, 10, 29)


def _evaluate(formula, columns):
    compiled = compile_python_expression(formula)
    assert compiled.ok, compiled.errors
    n = len(next(iter(columns.values())))
    frame = pl.DataFrame({
        key: pl.Series(columns.get(key, [None] * n), dtype=pl.Float64)
        for key in compiled.dependencies
    }).with_columns(pl.lit(DAY).alias("date"))
    return compiled.frame_transform(frame)[FACTOR_COLUMN].to_list()


def test_growth_trend_requires_only_growth_and_finite_risk_adjusted_momentum():
    formula = seeds.FORMULA_QUALITY_GROWTH_TREND
    assert compile_python_expression(formula).dependencies == {
        "net_income_yoy_latest", "revenue_yoy_latest", "annual_vol_20d", "momentum_60d",
    }
    inputs = {
        "momentum_60d": [0.01, 0.02, 0.03, 0.04, 0.05, 1],
        "annual_vol_20d": [0, 0.001, 0.1, 0.05, 0.05, math.inf],
    }
    assert _evaluate(formula, inputs) == [0, 50, 25, 75, 100, None]
    assert _evaluate(formula, {"revenue_yoy_latest": [1, 2, 3, 4, math.inf]}) == [None] * 5
    inputs["revenue_yoy_latest"] = [5, 4, 3, 2, 1, None]
    assert _evaluate(formula, inputs) == [50, 100, 0, 50, 50, None]


def test_core_penalizes_cash_burn_even_without_positive_net_income():
    inputs = {
        "ext_alt_hs300_idio_vol_60d_low": [1] * 6,
        "roe_latest": [1] * 6,
        "accrual": [5, 4, 3, 2, 1, None],
        "ocf_to_revenue_ttm": [-4, -3, -2, -1, 0, None],
        "uf_cash_quality": [None] * 6,
    }
    assert _evaluate(seeds.FORMULA_ALLWEATHER_CORE, inputs) == [0, 25, 50, 75, 100, None]
    inputs["uf_cash_quality"] = [5, 4, 3, 2, 1, None]
    assert _evaluate(seeds.FORMULA_ALLWEATHER_CORE, inputs) == [0, 25, 50, 75, 100, None]
    del inputs["accrual"], inputs["ocf_to_revenue_ttm"]
    assert _evaluate(seeds.FORMULA_ALLWEATHER_CORE, inputs) == [100, 75, 50, 25, 0, None]


def test_core_shrinks_sparse_pillars_before_final_percentile():
    # First symbol is best on three pillars (shrunk to .854). Second scores
    # .8 on those three and 1 on the remaining three (.90 overall).
    inputs = {
        key: [6, 5, 4, 3, 2, 1]
        for key in ("ext_alt_hs300_idio_vol_60d_low", "roe_latest", "uf_ep_roe_pb")
    }
    for key in ("ext_alt_hs300_short_ratio_low", "uf_cash_quality", "uf_hs300_quality_growth_trend"):
        inputs[key] = [None, 5, 4, 3, 2, 1]
    assert _evaluate(seeds.FORMULA_ALLWEATHER_CORE, inputs) == pytest.approx([80, 100, 60, 40, 20, 0])


def test_tracked_allweather_files_and_seeds_are_identical():
    for factor in seeds.RESEARCH_CUSTOM_FACTORS:
        if factor["id"].startswith("uf_hs300_"):
            path = DATA / "user_data/custom_factors" / (factor["id"] + ".json")
            assert factor["version"] == 2
            assert path.read_bytes() == json.dumps(factor, ensure_ascii=False, indent=2).encode()
    for sid, code in seeds.RESEARCH_STRATEGIES:
        if sid.startswith("hs300_allweather_"):
            assert (DATA / "strategies/paper_ready" / f"{sid}.py").read_bytes() == code.encode()


def test_preregistered_candidates_precede_exploratory_templates():
    ids = [s["source_id"] for s in seeds._candidate_specs(None)]
    assert ids[:2] == ["hs300_r813a_half_neutral_p15_c2", "hs300_r813a_global_pit_p15_c2"]
    assert max(ids.index(s) for s in ids if s.startswith("hs300_r814a_")) < min(
        ids.index(s) for s in ids if s.startswith("hs300_allweather_")
    )


@pytest.mark.parametrize("version", [1, 2])
def test_repair_marker_preserves_ids_and_user_edits(tmp_path, version):
    (tmp_path / "user_data").mkdir()
    seeds._seed_candidate_templates(tmp_path, "2026-12-10")
    store = CandidateStore(tmp_path)
    rows = store.list()
    for row in rows:
        if version == 1 and row["source_id"].startswith("hs300_allweather_"):
            store.delete(row["id"])
    edited = next(row for row in rows if row["source_id"].startswith("hs300_r811a_"))
    store.update(edited["id"], name="my custom name", status="pending")
    marker = tmp_path / seeds.SEED_MARKER_REL
    marker.write_text(json.dumps({"version": version}))
    assert seeds._seed_candidate_templates(tmp_path, "2026-12-18") == (2 if version == 1 else 0)
    healed = json.loads(marker.read_text())
    assert healed["available_through"] == "2026-12-18"
    assert healed["candidate_ids"] == {row["source_id"]: row["id"] for row in store.list()}
    assert set(healed["research_references"]) == set(seeds._RESEARCH_REFERENCES)
    for row in store.list():
        assert row["config"]["end"] == ("2026-12-10" if row["id"] == edited["id"] else "2026-12-18")
    assert seeds._seed_candidate_templates(tmp_path, "2026-12-18") == 0


def test_percentile_and_early_eligibility_are_opt_in():
    frame = pl.DataFrame({
        "symbol": [f"{i:06}.SZ" for i in range(5)], "date": [DAY] * 5,
        **{field: [10.0] * 4 + [1.0] for field in ("open", "close", "high", "low")},
        "quality": [1.0, 2.0, 3.0, 1000.0, 2000.0],
    })
    market = build_market_data_matrix(frame, field_columns={"quality"})
    params = {"top_rank": 1, "basic_filter": {"price_min": 2.0}}
    default = FactorRankResearchMatrixStrategy({"quality": 1.0}).compute_signals(market, params)
    assert default.entry.tolist() == [[0, 0, 0, 0, 1]]
    assert default.score[0, 1] < 1
    new = FactorRankResearchMatrixStrategy(
        {"quality": 1.0}, percentile_when_unblended=True, apply_basic_filter_in_universe=True,
    ).compute_signals(market, params)
    assert new.entry.tolist() == [[0, 0, 0, 1, 0]]
    assert new.score[0, :4].tolist() == pytest.approx([0, 100 / 3, 200 / 3, 100])


@pytest.mark.parametrize("fid", ["uf_small_mv", "uf_solvency_buffer", "uf_merton_dd", "uf_close_position_reversal"])
def test_draft_formulas_reject_invalid_ratios(fid):
    definition = json.loads((DATA / "user_data/custom_factors" / f"{fid}.json").read_text())
    compiler = compile_python_expression if definition.get("lang") == "python" else compile_formula
    compiled = compiler(definition["formula"])
    assert compiled.ok, compiled.errors
    frame = pl.DataFrame({
        "raw_close": [12.0, None, 11, 11, 11, 11], "close": [10.0] * 6,
        "volume": [100.0] * 6, "turnover_rate": [2.0, 2, 0, -1, 1e-9, math.nan],
        "high": [11.0, 11, 10, 9, 10 + 1e-9, math.inf], "low": [10.0] * 6,
        "pb_latest": [1.5] * 6, "debt_ratio_latest": [50.0, 50, 0, 100, 50, math.nan],
        "annual_vol_20d": [0.2, 0.2, 0.2, 0.2, 1e-9, math.inf],
    })
    values = compiled.frame_transform(frame)[FACTOR_COLUMN].to_list()
    assert all(math.isfinite(x) for x in values[:2])
    assert values[2:] == [None] * 4
    if fid == "uf_small_mv":
        assert values[:2] == pytest.approx([-math.log(600), -math.log(500)])


def _write(root, relative, frame):
    path = root / relative / "part.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.write_parquet(path)
    return path


def test_insolvent_roe_and_null_period_in_snapshot_and_audit(tmp_path):
    symbols = ["000908.SZ", "600001.SH", "600002.SH", "600003.SH"]
    period = date(2026, 3, 31)
    published = date(2026, 4, 15)
    _write(tmp_path, "financials/metrics", pl.DataFrame({
        "symbol": symbols, "period_end": [period, period, period, None],
        "announce_date": [published] * 4, "roe": [2684.86, 100.0, 50.0, 12.0],
        "bps": [-0.01, 0.0, None, None],
    }))
    _write(tmp_path, "financials/balance_sheet", pl.DataFrame({
        "symbol": [symbols[2]], "period_end": [period], "announce_date": [published],
        "total_equity": [-100.0], "total_assets": [1.0], "total_liabilities": [101.0],
    }))
    panel = pl.DataFrame({"symbol": symbols, "date": [DAY] * 4, "close": [10.0] * 4})
    _write(tmp_path, f"kline_daily_enriched/date={DAY}", panel)
    snapshot = load_fundamental_snapshot(tmp_path)
    result = attach_fundamental_factors(panel, snapshot, ["roe_latest"])
    assert result["roe_latest"].to_list() == [None, None, None, 12.0]
    row = audit_financial_pit(tmp_path, factor_ids=["roe_latest"], symbols=symbols, include_dividend=False)
    assert row["factors"]["roe_latest"]["verified"]
    assert row["factors"]["roe_latest"]["vintage_provenance"] == "observed_disclosure"


def test_comparative_proxy_is_labeled_without_changing_verified(tmp_path):
    _write(tmp_path, "financials/metrics", pl.DataFrame({
        "symbol": ["600000.SH"], "period_end": [date(2023, 12, 31)],
        "announce_date": [date(2025, 4, 25)], "roe": [12.0],
    }))
    _write(tmp_path, "kline_daily_enriched/date=2024-05-06", pl.DataFrame({
        "symbol": ["600000.SH"], "date": [date(2024, 5, 6)], "close": [10.0],
    }))
    row = audit_financial_pit(
        tmp_path, factor_ids=["roe_latest"], symbols=["600000.SH"], include_dividend=False,
    )["factors"]["roe_latest"]
    assert row["verified"] and row["announcement_fallback_rows"] == 1
    assert row["vintage_provenance"] == "comparative_reconstruction_proxy"


A, B = "600000.SH", "000001.SZ"


def _bar(symbol=A, day=DAY, price=10.0, *, raw=False):
    frame = pl.DataFrame({
        "symbol": [symbol], "date": [day], "volume": [1000.0], "amount": [1000 * price],
        **{field: [price] for field in ("open", "high", "low", "close")},
    })
    return frame if raw else frame.with_columns(
        pl.col(field).alias(f"raw_{field}") for field in ("close", "high", "low")
    )


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setattr("app.config.settings.data_dir", tmp_path)
    monkeypatch.setattr(pipeline, "_custom_signal_exprs", None)
    ScreenerService.clear_history_cache()
    with closing(DataStore(tmp_path)) as store:
        yield KlineRepository(store)
    ScreenerService.clear_history_cache()


def test_turnover_recomputes_when_share_capital_is_available():
    frame = pl.concat([_bar()] * 5).with_columns(
        pl.Series("turnover_rate", [7.25, 0.0, None, math.nan, math.inf])
    )
    inst = pl.DataFrame({"symbol": [A], "float_shares": [500_000.0]})
    result = pipeline.compute_limit_signals(frame, inst, needed={"turnover_rate"})
    # Valid share capital and volume are authoritative. Stored values remain a
    # fallback only when recomputation is impossible.
    assert result["turnover_rate"].to_list() == [20.0] * 5


def _publish(root, frame):
    day = frame["date"][0]
    publication = EnrichedPublication(root, "stock")
    publication.write_parquet(frame, root / "kline_daily_enriched" / f"date={day}" / "part.parquet")
    publication.commit()


@pytest.mark.parametrize("warming", [False, True])
def test_blocking_screen_rebuilds_generation_before_pending_overlay(repo, tmp_path, warming, monkeypatch):
    for offset in range(1, 5):
        prior = DAY - timedelta(days=offset)
        _publish(tmp_path, pl.concat([_bar(day=prior), _bar(B, prior, 20.0)]))
    _publish(tmp_path, pl.concat([_bar(), _bar(B)]))
    assert repo.get_enriched_latest()[0].height == 2
    pending = _bar(price=11.0).with_columns(pl.lit(10.2).alias("ma5"))
    repo.merge_live_enriched_asset("stock", pending, persist=False)
    _publish(tmp_path, pl.concat([_bar(), _bar(B, price=15.0)]))
    repo._enriched_warming = warming
    if warming:
        monkeypatch.setattr(repo, "_refresh_enriched", lambda: pytest.fail("预热期间不应同步重建仓库缓存"))
    quotes, day = repo.get_enriched_latest_asset("stock", refresh=False)
    assert day == DAY and quotes["symbol"].to_list() == [A]
    assert quotes["ma5"].item() == 10.2
    service = ScreenerService(repo, "stock")
    frame = service._load_enriched_for_date(DAY)
    assert dict(frame.select("symbol", "close").rows()) == {A: 11.0, B: 15.0}
    assert dict(frame.select("symbol", "ma5").rows()) == {A: 10.2, B: 19.0}
    assert [row["symbol"] for row in service.run(DAY, ["ma5 >= 19"]).rows] == [B]


def test_cached_history_and_latest_apply_stock_quarantine(repo, tmp_path):
    anchor, invalid, snapshot = (date(2026, 10, i) for i in [14, 15, 16])
    _write(tmp_path, f"kline_daily_enriched/date={anchor}", _bar(A, anchor))
    _write(tmp_path, f"kline_daily_enriched/date={invalid}", _bar(A, invalid))
    _write(tmp_path, f"kline_daily_enriched/date={snapshot}", pl.concat([_bar(A, snapshot), _bar(B, snapshot)]))
    with closing(DataStore(tmp_path)) as store:
        repo = KlineRepository(store)
        latest, day = repo.get_enriched_latest()
    assert day == anchor and latest["symbol"].to_list() == [A]
    assert set(repo._enriched_history_cache.select("date", "symbol").rows()) == {(anchor, A), (snapshot, A)}


def test_retired_shards_prefer_main_and_recover_on_identical_upsert(repo, tmp_path):
    current = pl.concat([_bar(raw=True), _bar(B, raw=True)])
    part = _write(tmp_path, f"kline_daily/date={DAY}", current)
    old = part.with_name("part-001.parquet")
    _bar(price=9.0, raw=True).write_parquet(old)
    for frame in [
        read_parquet_partition(part.parent),
        scan_daily_parquet([part, old], glob=False).collect(),
        scan_daily_parquet(str(part.parent / "*.parquet")).collect(),
    ]:
        assert frame.height == 2
        assert dict(frame.select("symbol", "close").rows()) == {A: 10.0, B: 10.0}
    repo.append_daily(current)
    assert list(part.parent.glob("*.parquet")) == [part]


def test_scoped_history_and_coverage_have_room_for_macro_warmup(repo, monkeypatch):
    dates = [DAY - timedelta(days=i) for i in range(600)]
    dates = [day for day in dates if day.weekday() < 5]
    frame = pl.concat([_bar(), _bar(B)]).drop("date").join(pl.DataFrame({"date": dates}), how="cross")
    monkeypatch.setattr("app.services.screener.scan_enriched_parquet", lambda *_: frame.lazy())
    monkeypatch.setattr("app.services.screener.enriched_version", lambda *_: "stable")
    service = ScreenerService(repo, "stock")
    for symbol in [A, B]:
        history = service._load_enriched_history(DAY, 254, symbols=[symbol])
        assert history["date"].n_unique() >= 254
        assert set(history["symbol"]) == {symbol}
    service._coverage_days[DAY] = len(dates)
    assert not service.coverage_warnings(DAY, required_bars=254, scoped_pool=[A])
    frame = frame.filter(pl.col("date") == DAY)
    warnings = service.coverage_warnings(DAY, required_bars=254, scoped_pool=[A])
    assert any("近 487 天历史不足 254 根" in warning for warning in warnings)


def _raw_history(root, days):
    _write(root, "instruments", pl.DataFrame({"symbol": [A, B], "float_shares": [500_000.0] * 2}))
    for day, symbol, price in days:
        _write(root, f"kline_daily/date={day}", _bar(symbol, day, price, raw=True))


@pytest.mark.parametrize("gap", [61, 119])
def test_incremental_reopening_recovers_streak_across_long_suspension(tmp_path, repo, gap):
    first = date(2025, 1, 2)
    dates = [first + timedelta(days=i) for i in range(gap + 3)]
    rows = [(dates[0], A, 10.0), (dates[1], A, 11.0)]
    rows.extend((d, B, 20.0) for d in dates[2:-1])
    _raw_history(tmp_path, [*rows, (dates[-1], A, 12.1)])
    for day, symbol, price in rows:
        _write(tmp_path, f"kline_daily_enriched/date={day}", _bar(symbol, day, price))
    assert pipeline.run_pipeline(tmp_path, new_dates_only=True) == 1
    frame = read_parquet_partition(tmp_path / f"kline_daily_enriched/date={dates[-1]}")
    assert frame["consecutive_limit_ups"].item() == 2


def test_long_suffix_uses_staged_pipeline(tmp_path, repo, monkeypatch):
    days = [date(2025, 1, 2) + timedelta(days=i) for i in range(122)]
    _raw_history(tmp_path, [(day, A, 10.0) for day in days])
    _write(tmp_path, f"kline_daily_enriched/date={days[0]}", _bar(A, days[0], 9.0))
    monkeypatch.setattr(pipeline, "_load_recent_history", lambda *a, **kw: pytest.fail("unbounded append"))
    assert pipeline.run_pipeline(tmp_path, new_dates_only=True) == 121
    assert read_parquet_partition(tmp_path / f"kline_daily_enriched/date={days[0]}")["close"].item() == 9
    assert read_parquet_partition(tmp_path / f"kline_daily_enriched/date={days[-1]}")["close"].item() == 10


@pytest.mark.parametrize("incremental", [False, True])
def test_adjustments_ack_only_rebuilt_raw_symbols(tmp_path, repo, incremental):
    _raw_history(tmp_path, [(DAY, A, 10.0)])
    factors = pl.DataFrame({"symbol": [A, B], "trade_date": [DAY, DAY], "ex_factor": [1.0, 1.0]})
    path = tmp_path / "adj_factor" / "all.parquet"
    path.parent.mkdir(exist_ok=True)
    kline_sync._atomic_write_parquet(factors, path, metadata={
        "stock_adjustment_batch": "original", "stock_adjustment_symbols": json.dumps([A, B]),
        "source": "test",
    })
    rebuilt = set()
    pipeline.run_pipeline(data_dir=tmp_path, symbols=[A, B], new_dates_only=incremental, rebuilt_symbols=rebuilt)
    assert rebuilt == {A}
    daily_pipeline._acknowledge_adjustments(tmp_path, "original", [A, B], rebuilt)
    batch, pending = kline_sync.pending_stock_adjustments(tmp_path)
    assert batch and batch != "original" and pending == [B]
    assert pl.read_parquet_metadata(path)["source"] == "test"
    daily_pipeline._acknowledge_adjustments(tmp_path, "original", [A, B], {A, B})
    assert kline_sync.pending_stock_adjustments(tmp_path) == (batch, [B])
    daily_pipeline._acknowledge_adjustments(tmp_path, batch, [B], {B})
    assert kline_sync.pending_stock_adjustments(tmp_path) == ("", [])


def test_live_snapshot_scope_expiry_historical_and_explicit_exit_pool(tmp_path, monkeypatch):
    strategy_id = "test_hs300_live_scope"
    directory = tmp_path / "strategies" / "paper_ready"
    directory.mkdir(parents=True)
    filename = f"{strategy_id}.py"
    (directory / filename).write_text("""
from __future__ import annotations
import polars as pl
META = {
    'id': 'test_hs300_live_scope', 'name': 'test', 'hs300_paper_ready': True,
    'accepts_current_members_snapshot': True, 'asset_types': ['stock'], 'timeframes': ['1d'],
    'basic_filter': {}, 'params': [], 'scoring': {}, 'limit': 10,
}
EXECUTION_BACKEND = 'python_history_legacy'
ENTRY_SIGNALS = []
EXIT_SIGNALS = []
REQUIRED_FEATURES = frozenset()
def filter_history(df, params):
    snapshot = params.get('current_members_snapshot')
    if snapshot:
        symbols = [item['symbol'] for item in snapshot['members']]
        return df.filter(pl.col('symbol').is_in(symbols))
    return df
""", encoding="utf-8")
    engine = StrategyEngine(strategy_dirs=[directory])
    now = datetime.now(CN_TZ)
    day = now.date() - timedelta(days=1)
    frame = pl.concat([_bar(A, day), _bar(B, day)]).with_columns(
        pl.lit("证券").alias("name"), pl.lit(11.0).alias("ma20"), pl.lit(1e8).alias("amount"),
        pl.lit(day - timedelta(days=100)).alias("listing_date"),
        pl.lit(1e9).alias("total_shares"), pl.lit(1e9).alias("float_shares"),
    )
    ctx = StrategyDataContext(asset_type="stock", timeframe="1d", as_of=day, current=frame, history=frame)
    path = tmp_path / "hs300" / "current_members.json"
    path.parent.mkdir()
    snapshot = {
        "as_of": day.isoformat(), "source": "csindex", "count": 300, "fetched_at": now.isoformat(),
        "members": [{"symbol": f"{600000 + i:06d}.SH"} for i in range(300)],
    }
    path.write_text(json.dumps(snapshot))
    assert [row["symbol"] for row in engine.run(strategy_id, ctx).rows] == [A]
    assert [row["symbol"] for row in engine.run(strategy_id, ctx, pool=[A, B]).rows] == [A]
    live_frame = frame.with_columns(pl.lit(now.date()).alias("date"))
    live_context = StrategyDataContext(
        asset_type="stock", timeframe="1d", as_of=now.date(),
        current=live_frame, history=live_frame,
    )
    live_snapshot = {**snapshot, "as_of": now.date().isoformat()}
    path.write_text(json.dumps(live_snapshot))
    assert [row["symbol"] for row in engine.run(
        strategy_id, live_context, pool=[A, B],
    ).rows] == [A]
    forged_snapshot = {
        "as_of": now.date().isoformat(), "source": "csindex", "count": 300,
        "fetched_at": now.isoformat(), "members": [{"symbol": B}],
    }
    assert [row["symbol"] for row in engine.run(
        strategy_id, live_context, pool=[A, B], params={"current_members_snapshot": forged_snapshot},
    ).rows] == [A]
    assert [row["symbol"] for row in engine.run(
        strategy_id, live_context, pool=[B], allow_nonmember_exits=True,
    ).rows] == [B]
    expired = {**snapshot, "fetched_at": (now - timedelta(hours=7)).isoformat()}
    path.write_text(json.dumps(expired))
    with pytest.raises(ValueError, match="过期"):
        engine.run(strategy_id, ctx)
    path.write_text("{}")
    with pytest.raises(ValueError, match="无效"):
        engine.run(strategy_id, ctx)
    assert engine.run(strategy_id, ctx, params={"current_members_snapshot": snapshot}).total == 1
    seen = []

    def capture(history, params):
        seen.append(params.get("current_members_snapshot"))
        return history

    monkeypatch.setattr(engine.get(strategy_id), "filter_history_fn", capture)
    assert [row["symbol"] for row in engine.run(
        strategy_id, ctx, pool=[B], allow_nonmember_exits=True,
    ).rows] == [B]
    path.write_text(json.dumps({**snapshot, "as_of": now.date().isoformat()}))
    engine.run(strategy_id, ctx)
    path.unlink()
    engine.run(strategy_id, ctx)
    with pytest.raises(ValueError, match="当前沪深300成分不可用"):
        engine.run(strategy_id, live_context)
    with pytest.raises(ValueError, match="当前沪深300成分不可用"):
        engine.run(strategy_id, live_context, require_current_members=False)
    with pytest.raises(ValueError, match="当前沪深300成分不可用"):
        engine.run(strategy_id, live_context, pool=[B])
    with pytest.raises(ValueError, match="当前沪深300成分不可用"):
        engine.run(strategy_id, ctx, require_current_members=True)
    assert seen == [None, None, None]
