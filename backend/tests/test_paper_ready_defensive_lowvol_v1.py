from __future__ import annotations

import importlib.util
import shutil
from datetime import date, timedelta
from pathlib import Path

import polars as pl
import pytest

from app.custom.paper_execution.snapshot import make_snapshot
from app.strategy import paper
from app.strategy.engine import StrategyEngine

ROOT = Path(__file__).resolve().parents[2]
STRATEGY = ROOT / "data/strategies/paper_ready/paper_ready_hs300_defensive_lowvol_v1.py"


def _module():
    spec = importlib.util.spec_from_file_location("defensive_lowvol_test", STRATEGY)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _frame(end: date = date(2026, 12, 20), future_bump: float = 0.0) -> pl.DataFrame:
    module = _module()
    symbols = sorted(module.MEMBERS)[:3]
    rows = []
    start = end - timedelta(days=100)
    for offset in range(101):
        day = start + timedelta(days=offset)
        for index, symbol in enumerate(symbols):
            close = 10.0 + index + offset * (0.01 + index * 0.002)
            if day > date(2026, 12, 20):
                close += future_bump
            rows.append(
                {
                    "date": day,
                    "symbol": symbol,
                    "name": "正常",
                    "open": close,
                    "high": close * 1.01,
                    "low": close * 0.99,
                    "close": close,
                    "raw_close": close,
                    "volume": 10_000_000.0,
                    "amount": 100_000_000.0,
                    "turnover_rate": 0.02 + index * 0.001,
                    "total_shares": 1_000_000_000.0,
                }
            )
    return pl.DataFrame(rows)


def test_strategy_has_online_paper_ready_contract():
    module = _module()
    assert module.META["id"] == "paper_ready_hs300_defensive_lowvol_v1"
    assert module.META["research_only"] is False
    assert module.META["active_version"] is None
    assert module.META["hs300_paper_ready"] is True
    assert module.META["limit"] == 10
    assert module.STOP_LOSS == -0.12
    assert module.MAX_HOLD_DAYS == 60
    assert module.LOOKBACK_DAYS == 65


def test_filter_history_scores_only_full_backward_windows_and_stays_bounded():
    module = _module()
    result = module.filter_history(_frame(), {})
    assert not result.is_empty()
    assert result["date"].max() == date(2026, 12, 20)
    assert result["score"].min() >= 0
    assert result["score"].max() <= 100
    assert result["idio_vol_20"].null_count() == 0
    assert result["idio_vol_60"].null_count() == 0
    assert result["range_friction"].null_count() == 0


def test_filter_history_has_no_lookahead_under_cutoff_and_future_perturbation():
    module = _module()
    baseline = _frame()
    cutoff = date(2026, 12, 18)
    truncated = baseline.filter(pl.col("date") <= cutoff)
    future_changed = _frame(future_bump=1000.0)
    expected = module.filter_history(baseline, {}).filter(pl.col("date") == cutoff).sort("symbol")
    actual = module.filter_history(truncated, {}).filter(pl.col("date") == cutoff).sort("symbol")
    changed = module.filter_history(future_changed, {}).filter(pl.col("date") == cutoff).sort("symbol")
    for column in ("score", "idio_vol_20", "idio_vol_60", "range_friction"):
        assert actual[column].to_list() == pytest.approx(expected[column].to_list(), rel=1e-6, abs=1e-7)
        assert changed[column].to_list() == pytest.approx(expected[column].to_list(), rel=1e-6, abs=1e-7)


def test_filter_history_fails_closed_for_market_cap_and_membership():
    module = _module()
    frame = _frame()
    with pytest.raises(ValueError, match="missing columns"):
        module.filter_history(frame.drop("total_shares"), {})
    snapshot = {
        "as_of": "2026-12-18",
        "source": "csindex",
        "count": 300,
        "members": [{"symbol": symbol} for symbol in sorted(module.MEMBERS)],
    }
    assert not module.filter_history(frame, {"current_members_snapshot": snapshot}).is_empty()
    snapshot["count"] = 299
    with pytest.raises(ValueError, match="300 unique"):
        module.filter_history(frame, {"current_members_snapshot": snapshot})


def test_make_snapshot_accepts_strategy_without_external_files(tmp_path):
    strategy_dir = tmp_path / "strategies" / "paper_ready"
    strategy_dir.mkdir(parents=True)
    shutil.copyfile(STRATEGY, strategy_dir / STRATEGY.name)
    engine = StrategyEngine([strategy_dir])
    paper.create_account(tmp_path, 100_000)
    snapshot = make_snapshot(tmp_path, engine, {"strategy_id": "paper_ready_hs300_defensive_lowvol_v1"}, paper.get_account(tmp_path))
    assert snapshot["snapshot"]["strategy_id"] == "paper_ready_hs300_defensive_lowvol_v1"
    assert snapshot["snapshot"]["entry_fill"] == "open_t+1"
    assert snapshot["snapshot"]["max_positions"] == 10


def test_filter_history_uses_adjusted_returns_for_split_invariance_and_raw_close_for_market_cap():
    module = _module()
    unsplit = _frame()
    target_symbol = sorted(module.MEMBERS)[0]
    split_day = date(2026, 12, 10)
    split_frame = unsplit.with_columns(
        [
            pl.when((pl.col("symbol") == target_symbol) & (pl.col("date") >= split_day))
            .then(pl.col("raw_close") * 0.5)
            .otherwise(pl.col("raw_close"))
            .alias("raw_close"),
            pl.when((pl.col("symbol") == target_symbol) & (pl.col("date") >= split_day))
            .then(pl.col("total_shares") * 2.0)
            .otherwise(pl.col("total_shares"))
            .alias("total_shares"),
        ]
    )
    unsplit_res = module.filter_history(unsplit, {}).filter(pl.col("date") == date(2026, 12, 20)).sort("symbol")
    split_res = module.filter_history(split_frame, {}).filter(pl.col("date") == date(2026, 12, 20)).sort("symbol")
    for column in ("idio_vol_20", "idio_vol_60", "volatility_of_volatility", "score", "market_cap"):
        assert split_res[column].to_list() == pytest.approx(unsplit_res[column].to_list(), rel=1e-6, abs=1e-7)

    tiny_raw_cap = split_frame.with_columns(
        pl.when((pl.col("symbol") == target_symbol) & (pl.col("date") == date(2026, 12, 20)))
        .then(pl.lit(10_000_000.0))
        .otherwise(pl.col("total_shares"))
        .alias("total_shares")
    )
    tiny_res = module.filter_history(tiny_raw_cap, {}).filter(pl.col("date") == date(2026, 12, 20))
    assert target_symbol not in set(tiny_res["symbol"].to_list())


