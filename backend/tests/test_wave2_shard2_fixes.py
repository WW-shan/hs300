from collections import Counter
from datetime import date, datetime
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import polars as pl
import pytest

from app.backtest import candidates, mining_runtime
from app.backtest.etf_minute import _Portfolio
from app.backtest.etf_orders import Limit, OrderOptions
from app.backtest.factor import FactorBacktestService, FactorConfig
from app.backtest.matrix import (
    _build_basic_filter_mask_uncached,
    build_market_data_matrix,
    load_market_data_matrix_from_daily_panel,
    load_market_data_matrix_from_parquet,
)
from app.backtest.mining import CandidateEvaluation, MiningCandidate
from app.backtest.robust_optimizer import RobustOptimizeConfig, RobustOptimizeService
from app.custom.paper_execution.service import ExecutionService
from app.strategy import paper


def test_factor_weekly_period_uses_market_calendar_when_symbol_misses_rebalance_day() -> None:
    monday = date(2025, 1, 6)
    tuesday = date(2025, 1, 7)
    thursday = date(2025, 1, 9)
    panel = pl.DataFrame(
        {
            "symbol": ["A", "A"],
            "date": [tuesday, thursday],
            "close": [10.0, 11.0],
        }
    )

    result = FactorBacktestService._calc_period_return(
        panel, "weekly", trading_dates=[monday, tuesday, thursday]
    )

    # Monday is the market's first session of the week. A's missing Monday bar
    # must not move its rebalance to Tuesday and create a lookahead return.
    assert result.filter(pl.col("date") == tuesday)["_next_return"].item() is None


def test_factor_group_nav_keeps_suspended_constituent_weight_at_zero_return() -> None:
    rebalance_date = date(2025, 1, 6)
    panel = pl.DataFrame(
        {
            "symbol": ["A", "B", "C", "D"],
            "date": [rebalance_date] * 4,
            "_group": ["Q1", "Q1", "Q2", "Q2"],
            "_next_return": [None, 0.2, 0.0, 0.0],
            "_factor_strength": [1.0, 1.0, 1.0, 1.0],
        }
    )
    config = FactorConfig(
        factor_name="factor",
        symbols=None,
        start=rebalance_date,
        end=rebalance_date,
        n_groups=2,
        fees_pct=0.0,
        slippage_bps=0.0,
        commission_pct=0.0,
        stamp_tax_pct=0.0,
    )

    result = FactorBacktestService._calc_group_nav(panel, config)

    assert result == [{"date": "2025-01-06", "Q1": 1.1, "Q2": 1.0}]


DAYS = [date(2025, 3, day) for day in (3, 4, 5)]
SYMBOL = "000001.SZ"


def _daily_panel():
    return pl.DataFrame({
        "symbol": [SYMBOL] * 3, "date": DAYS, "volume": [100, 0, 100],
        **{name: [8.0] * 3 for name in ("open", "high", "low", "close")},
    })


def _instruments():
    return pl.DataFrame({"symbol": [SYMBOL], "float_shares": [9e6], "total_shares": [10e6]})


def _history(root, last=2e6):
    path = root / "financials/shares/part.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    pl.DataFrame({
        "symbol": [SYMBOL] * 2, "announce_date": [DAYS[0], DAYS[2]],
        "period_end": [date(2024, 9, 30), date(2024, 12, 31)],
        "float_shares": [1e6, last], "total_shares": [3e6, 4e6],
    }).write_parquet(path)


def test_mmap_shares_as_of_announcement_and_history_invalidates_cache(tmp_path):
    root = tmp_path / "kline_daily_enriched"
    for day in DAYS:
        partition = root / f"date={day}"
        partition.mkdir(parents=True)
        _daily_panel().filter(pl.col("date") == day).write_parquet(partition / "part.parquet")

    def read():
        return load_market_data_matrix_from_parquet(
            root, DAYS[0], DAYS[-1], cache_root=tmp_path / "matrix",
            field_columns={"turnover_rate", "float_shares", "total_shares", "raw_close"},
            instruments=_instruments(),
        )

    np.testing.assert_allclose(read().fields["float_shares"][:, 0], 9e6)
    _history(tmp_path)
    market = read()
    np.testing.assert_allclose(market.fields["float_shares"][:, 0], [1e6, 1e6, 2e6])
    np.testing.assert_allclose(market.fields["total_shares"][:, 0], [3e6, 3e6, 4e6])
    np.testing.assert_allclose(market.fields["turnover_rate"][:, 0], [1, 0, 0.5])
    assert market.tradable[:, 0].tolist() == [True, False, True]
    assert np.isnan(market.fields["raw_close"]).all()
    assert not _build_basic_filter_mask_uncached(market, {"float_cap_min": 0}).any()
    _history(tmp_path, 4e6)
    assert read().fields["turnover_rate"][2, 0] == pytest.approx(0.25)


@pytest.mark.parametrize("stored", [None, "float_shares", "turnover_rate"])
def test_turnover_only_prefers_stored_fields_then_history(tmp_path, stored):
    _history(tmp_path)
    panel = _daily_panel()
    if stored:
        panel = panel.with_columns(pl.lit(8e6 if stored == "float_shares" else 7.0).alias(stored))
    market = load_market_data_matrix_from_daily_panel(
        panel, DAYS[0], DAYS[-1], field_columns={"turnover_rate"},
        instruments=_instruments(), data_dir=tmp_path,
    )
    expected = {None: 0.5, "float_shares": 0.125, "turnover_rate": 7.0}
    assert market.fields["turnover_rate"][2, 0] == pytest.approx(expected[stored])


def test_price_filter_nominal_only_and_synthetic_panel_compatibility():
    panel = _daily_panel().with_columns(pl.Series("raw_close", [12.0, 8.0, float("nan")]))
    market = build_market_data_matrix(panel, field_columns={"raw_close"})
    assert market.tradable[:, 0].tolist() == [True, False, True]
    mask = _build_basic_filter_mask_uncached(market, {"price_min": 10, "price_max": 15})
    assert mask[:, 0].tolist() == [True, False, False]
    # An invalid nominal quote must not fall back to the adjusted price of 8.
    assert not _build_basic_filter_mask_uncached(market, {"price_max": 9})[2, 0]
    synthetic = build_market_data_matrix(panel.drop("raw_close", "volume"))
    assert synthetic.tradable.all()
    assert _build_basic_filter_mask_uncached(synthetic, {"price_max": 9}).all()
    assert not _build_basic_filter_mask_uncached(synthetic, {"market_cap_min": 0}).any()


def test_candidate_utf8_limit_atomicity_and_scope_roundtrip(tmp_path, monkeypatch):
    store = candidates.CandidateStore(tmp_path)
    config = {"strategy_id": "s", "hs300": True, "hs300_scope": "current_official"}
    saved = store.create(kind="strategy", source_id="s", data_as_of=None, config=config, metrics={}, name="当前沪深300")
    assert "current-universe diagnostic" in saved["scope_label"]
    before = store.path.read_bytes()
    monkeypatch.setattr(candidates, "MAX_FILE_BYTES", len(before))
    store._write([saved])
    with pytest.raises(ValueError):
        store.create(kind="strategy", source_id="s", data_as_of=None, config=config, metrics={}, name="超限")
    assert store.path.read_bytes() == before
    assert store.list() == [saved]
    assert saved["config"] == config


def test_tencent_volume_units_use_unadjusted_close_and_quarantine_ambiguous_rows():
    source = Path(__file__).resolve().parents[2] / "scripts/fetch_r797_membership_price_supplement.py"
    spec = spec_from_file_location("membership_supplement", source)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    panel = _daily_panel().with_columns(
        pl.lit(1000.0).alias("close"), pl.lit(10.0).alias("raw_close"),
        pl.Series("volume", [10000, 100, 432]), pl.Series("amount", [99000, 101000, 0]),
    )
    assert module._normalise(panel, SYMBOL)["volume"].to_list() == [100, 100]
    assert module._normalise(panel, "600000.SH")["volume"].to_list() == [100, 100]


def test_zero_volume_paper_bar_is_postponed(tmp_path):
    root = tmp_path / "kline_daily"
    root.mkdir()
    _daily_panel().write_parquet(root / "part.parquet")
    assert paper.read_daily_bar(tmp_path, SYMBOL, "stock", str(DAYS[0]))["open"] == 8
    assert paper.read_daily_bar(tmp_path, SYMBOL, "stock", str(DAYS[1])) is None


@pytest.mark.parametrize("clock,late", [("09:24:59", False), ("09:25:00", True), ("09:29:59", True)])
@pytest.mark.parametrize("field", ["created_at", "queued_at"])
def test_next_open_auction_cutoff_includes_requeues(clock, late, field):
    order = {"order_type": "next_open", "created_at": "2025-03-02T16:00:00+08:00"}
    order[field] = f"2025-03-03T{clock}+08:00"
    assert paper._placed_after_price_time(order, "2025-03-03") is late


@pytest.mark.parametrize("invalid_anchor", [None, 0.0, float("nan"), 5.0])
def test_etf_invalid_anchor_or_limit_does_not_consume_slot(invalid_anchor):
    cfg = SimpleNamespace(
        initial_capital=10000, max_positions=1, max_new_positions_per_day=1,
        max_exposure_pct=1, position_sizing="equal", score_descending=True,
    )
    orders = OrderOptions(buy=Limit(price=10.0))
    portfolio = _Portfolio(cfg, False, orders, 0.0, None, {}, Counter(), [], {})
    portfolio.day = DAYS[0]
    portfolio.submitted_buys = 0
    portfolio.marks = {"a": invalid_anchor, "b": 10.0}
    portfolio.current = {"a", "b"}
    hits = [SimpleNamespace(symbol="a", score=2), SimpleNamespace(symbol="b", score=1)]
    portfolio.submit(
        hits, datetime(2025, 3, 3, 9, 30), "09:30",
        {"a": (5.5, 4.5), "b": (11.0, 9.0)}, {}, None,
    )
    assert [order.hit.symbol for order in portfolio.buys] == ["b"]
    assert portfolio.submitted_buys == 1
    assert portfolio.counts["buy_invalid_limit" if invalid_anchor == 5 else "buy_missing_signal_bar"] == 1


@pytest.mark.parametrize("stage2_top_n", [0, 1])
def test_robust_optimizer_prepares_all_lookbacks_ranks_zero_and_releases_caches(stage2_top_n):
    strategy = SimpleNamespace(execution_backend="matrix_native", meta={"params": [
        {"id": "p", "type": "int", "default": 1, "min": 1, "max": 50, "step": 1},
    ]})
    views = []
    preparations = []

    def prepare(configs, **kwargs):
        preparations.append([c.params["p"] for c in configs])
        view = SimpleNamespace(market_data=object(), compute_cache=Mock())
        views.append(view)
        return view

    def run(config, *, prepared, **kwargs):
        assert prepared is not None and not prepared.compute_cache.close.called
        if stage2_top_n == 0:
            assert views[0].compute_cache.close.called
        score = -0.1 if config.params["p"] == 1 else 0.0
        return SimpleNamespace(error=None, stats={"sortino": score, "n_trades": 40})

    service = SimpleNamespace(prepare_matrix_optimization=prepare, run=run)
    optimizer = RobustOptimizeService(service, SimpleNamespace(get=lambda _: strategy))
    result = optimizer.robust_optimize(RobustOptimizeConfig(
        "s", None, date(2024, 1, 1), date(2024, 12, 31), {"p": [1, 50]},
        k_segments=3, stage2_top_n=stage2_top_n,
    ))
    assert preparations == [[1, 50]] * 4
    assert result["best_params"] == {"p": 50}
    assert result["best_score"] == 0.0
    assert result["stage2"]["evaluated"] == stage2_top_n
    for view in views:
        view.compute_cache.close.assert_called_once()


def test_refinement_only_reports_frozen_weights_on_outer_test():
    labels = tuple(map(str, DAYS))
    calls = []

    def evaluate(panel, definition):
        dates = tuple(map(str, panel["date"]))
        weight = definition["scoring"]["b"]
        calls.append((dates, weight))
        # The outer test would select the opposite weight if given a vote.
        if dates == labels[:2]:
            score = 5.0 if weight == 2.0 else 1.0
        elif dates == labels[2:]:
            score = -3.0 if weight == 2.0 else 6.0
        else:
            # A full panel containing outer-test dates would reject the frozen
            # variant. The training-only guard must never see this score.
            score = -10.0 if weight == 2.0 else 1.0
        return CandidateEvaluation(score=score, metrics={"sharpe": score, "n_trades": 10})

    rows, summary = mining_runtime._refine_champion_weights(
        panel=_daily_panel(),
        request=SimpleNamespace(profile="balanced", mining_request=SimpleNamespace(
            budget=SimpleNamespace(max_trials=96),
        )), result=SimpleNamespace(trials_used=1),
        ranked_candidates=[MiningCandidate("id", "factor_rank", ("a", "b"), (1, 1), (1, 1))],
        evaluator=SimpleNamespace(evaluate_test=evaluate),
        nested=[SimpleNamespace(outer=SimpleNamespace(train_labels=labels[:2], test_labels=labels[2:]))],
        cancel_check=None,
    )
    assert summary["robust_after"] == 5.0
    assert [ratio for dates, ratio in calls if dates == labels[2:]] == [2.0]
    assert rows[0]["oos_sharpe"] == -3.0


def test_refinement_excludes_later_rolling_training_windows_and_respects_purge():
    dates = tuple(f"2025-03-{day:02d}" for day in range(1, 11))
    calls = []

    def evaluate(panel, definition):
        labels = tuple(panel["date"])
        weight = definition["scoring"]["b"]
        calls.append((labels, weight))
        return CandidateEvaluation(score=weight, metrics={"sharpe": weight})

    def fold(train, purge, test):
        return SimpleNamespace(outer=SimpleNamespace(
            train_labels=train, purge_labels=purge, test_labels=test,
        ))

    # Later rolling windows contain the first fold's purge and test dates.
    # A single frozen ratio must already be known before that first test.
    nested = [
        fold(dates[:2], dates[5:6], dates[6:7]),
        fold(dates[3:5], dates[6:7], dates[7:8]),
        fold(dates[4:6], dates[7:8], dates[8:9]),
        fold(dates[5:7], dates[8:9], dates[9:]),
    ]
    rows, summary = mining_runtime._refine_champion_weights(
        panel=pl.DataFrame({"date": dates}),
        request=SimpleNamespace(profile="balanced", mining_request=SimpleNamespace(
            budget=SimpleNamespace(max_trials=96),
        )), result=SimpleNamespace(trials_used=1),
        ranked_candidates=[MiningCandidate("id", "factor_rank", ("a", "b"), (1, 1), (1, 1))],
        evaluator=SimpleNamespace(evaluate_test=evaluate), nested=nested, cancel_check=None,
    )
    assert summary["refined_weights"] == (1.0, 2.0)
    assert rows[0]["valid_folds"] == 4
    assert calls[-4:] == [(fold.outer.test_labels, 2.0) for fold in nested]
    # The matcher uses date bounds. A guard spanning both separated training
    # intervals would include an unselected day between them.
    assert {labels for labels, _ in calls[:-4]} == {dates[:2], dates[3:5]}


@pytest.mark.parametrize("backend,descending,expected", [
    ("polars_expr", False, ["z", "b", "a"]),
    ("polars_expr", True, ["a", "z", "b"]),
    ("matrix_native", False, ["a", "z", "b"]),
])
def test_paper_order_direction_ties_and_stateful_industry_cap(
    tmp_path, monkeypatch, backend, descending, expected,
):
    strategy = SimpleNamespace(execution_backend=backend, meta={"descending": descending})
    service = ExecutionService(tmp_path, SimpleNamespace(get=lambda _: strategy), None)
    positions = {"hold": {"qty": 100}}
    account = {"cash": 100000.0, "commission_pct": 0, "slippage_bps": 0}
    # 前一交易日的挂单占用行业额度，但不消耗 3 月 3 日的新增名额。
    orders = [{"symbol": "pending", "side": "buy", "status": "pending",
               "created_at": "2025-02-28T15:35:00+08:00"}]
    industry = {
        "hold": "x", "h": "x", "pending": "y", "p": "y", "z": "z", "same": "z",
        "a": "a", "b": "b",
    }
    snapshot = {
        "strategy_id": "s", "params": {"industry_by_symbol": industry, "max_industry_positions": 1},
        "overrides": {"score_min": None, "score_max": None, "max_hold_days": None},
        "max_positions": 5, "max_new_positions_per_day": 3,
        "max_exposure_pct": 1.0, "position_sizing": "equal",
    }
    state = {"snapshot": snapshot, "exits": {}, "account": "paper"}
    rows = [{"symbol": s} for s in ["h", "p", "z", "same", "b", "a"]]
    result = SimpleNamespace(
        as_of=DAYS[0], rows=rows, entry_signal_hits=rows, exit_signal_hits=[],
        scores={"h": 0, "p": 3, "z": 1, "same": 1, "b": 1, "a": 2},
    )
    frame = pl.DataFrame({"symbol": list(industry), "raw_close": [10.0] * len(industry)})
    monkeypatch.setattr(paper, "load_positions", lambda *a, **kw: positions)
    monkeypatch.setattr(service, "_check_account", lambda _: (account, positions, orders))
    monkeypatch.setattr(service, "_reserved", lambda *_: 1000)
    monkeypatch.setattr(service, "_save", Mock())
    monkeypatch.setattr(service, "_sell_intents", Mock())
    submit = Mock(return_value=None)
    monkeypatch.setattr(service, "_submit", submit)
    service._daily_orders(state, result, frame, str(DAYS[0]))
    assert [call.args[2] for call in submit.call_args_list] == expected


def test_paper_outside_holdings_exit_without_reapplying_current_index(tmp_path, monkeypatch):
    strategy = SimpleNamespace(execution_backend="matrix_native")
    service = ExecutionService(tmp_path, SimpleNamespace(get=lambda _: strategy), None)
    snapshot = {"strategy_id": "s", "requires_current_members": True}
    params = {"current_members_snapshot": {"members": [{"symbol": "in"}]}, "p": 1}
    hits = [{"symbol": "out"}]
    run = Mock(return_value=SimpleNamespace(exit_signal_hits=hits))
    monkeypatch.setattr(service, "_run_scoped", run)
    context = object()
    assert service._outside_exits(snapshot, params, context, {"out"}) == hits
    run.assert_called_once_with(snapshot, {"p": 1}, context, ["out"], allow_nonmember_exits=True)
    assert "current_members_snapshot" in params
    assert service._outside_exits(snapshot, {}, context, {"out"}) == []
    assert run.call_count == 1
