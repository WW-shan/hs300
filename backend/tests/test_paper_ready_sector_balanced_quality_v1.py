from __future__ import annotations

import importlib.util
import math
import os
import shutil
import tempfile
from datetime import date, timedelta
from pathlib import Path

import numba
import numba.core.caching as numba_caching
import polars as pl
import pytest
from polars.testing import assert_frame_equal

from app.strategy import paper
from app.strategy.engine import StrategyEngine

ROOT = Path(__file__).resolve().parents[2]
STRATEGY = ROOT / (
    "data/strategies/paper_ready/"
    "paper_ready_hs300_sector_balanced_quality_v1.py"
)
STRATEGY_ID = "paper_ready_hs300_sector_balanced_quality_v1"


class _TmpNumbaCacheLocator(numba_caching.UserWideCacheLocator):
    def __init__(self, py_func, py_file):
        self._py_file = py_file
        self._lineno = py_func.__code__.co_firstlineno
        self._cache_path = os.path.join(tempfile.gettempdir(), "paper-ready-numba-cache")


def _module():
    spec = importlib.util.spec_from_file_location("sector_balanced_quality_test", STRATEGY)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _frame(
    end: date = date(2026, 12, 20),
    future_bump: float = 0.0,
    symbols: list[str] | None = None,
) -> pl.DataFrame:
    module = _module()
    symbols = symbols or sorted(module.MEMBERS)[:3]
    rows = []
    start = date(2026, 9, 11)
    for offset in range((end - start).days + 1):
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


def _industry_frame() -> pl.DataFrame:
    module = _module()
    symbols = sorted(module.MEMBERS)[:8]
    end = date(2026, 12, 20)
    rows = []
    for offset in range(101):
        day = end - timedelta(days=100 - offset)
        for index, symbol in enumerate(symbols):
            amplitude = (index + 1) * 0.0008
            close = 100.0 * (
                1.0
                + 0.0008 * offset
                + amplitude * math.sin(offset * 0.73 + index * 0.31)
            )
            width = 0.002 + amplitude * 2.0
            turnover = 0.02 + amplitude * math.sin(offset * 0.41 + index)
            rows.append(
                {
                    "date": day,
                    "symbol": symbol,
                    "name": "正常",
                    "open": close,
                    "high": close * (1.0 + width),
                    "low": close * (1.0 - width),
                    "close": close,
                    "raw_close": close,
                    "volume": 20_000_000.0,
                    "amount": 100_000_000.0,
                    "turnover_rate": turnover,
                    "total_shares": 1_000_000_000.0,
                    "industry": "A" if index < 4 else "B",
                }
            )
    return pl.DataFrame(rows)


def test_strategy_has_online_paper_ready_contract():
    module = _module()
    assert module.META["id"] == STRATEGY_ID
    assert module.META["active_version"] is None
    assert module.META["research_only"] is False
    assert module.META["hs300_paper_ready"] is True
    assert module.META["backtest_chunk_keys_only"] is True
    assert module.META["accepts_current_members_snapshot"] is True
    assert module.META["order_by"] == "score"
    assert module.META["descending"] is True
    assert module.META["limit"] == 15
    assert module.EXECUTION_BACKEND == "python_history_legacy"
    assert module.STOP_LOSS == -0.12
    assert module.MAX_HOLD_DAYS == 60
    assert module.LOOKBACK_DAYS == 65
    assert module.MAX_INDUSTRY_POSITIONS == 2


def test_filter_history_uses_strict_backward_windows_and_no_lookahead():
    module = _module()
    baseline = _frame(end=date(2026, 12, 25))
    cutoff = date(2026, 12, 18)
    expected = (
        module.filter_history(baseline, {})
        .filter(pl.col("date") == cutoff)
        .sort("symbol")
    )
    truncated = (
        module.filter_history(baseline.filter(pl.col("date") <= cutoff), {})
        .filter(pl.col("date") == cutoff)
        .sort("symbol")
    )
    future_changed = module.filter_history(
        _frame(end=date(2026, 12, 25), future_bump=1000.0), {}
    )
    changed = future_changed.filter(pl.col("date") == cutoff).sort("symbol")

    assert not expected.is_empty()
    assert truncated["date"].n_unique() == 1
    assert truncated["date"][0] == cutoff
    for column in (
        "score",
        "raw_composite",
        "path_efficiency_60",
        "idio_vol_20",
        "idio_vol_60",
        "volatility_of_volatility",
        "turnover_stability",
        "range_friction",
        "amount_20",
    ):
        assert truncated[column].to_list() == pytest.approx(
            expected[column].to_list(), rel=1e-7, abs=1e-9
        )
        assert changed[column].to_list() == pytest.approx(
            expected[column].to_list(), rel=1e-7, abs=1e-9
        )
    assert expected["score"].min() >= 0.0
    assert expected["score"].max() <= 100.0
    assert expected["path_efficiency_60"].min() >= -1.0
    assert expected["path_efficiency_60"].max() <= 1.0


def test_chunked_filter_history_matches_full_panel_columns_values_and_order(
    monkeypatch: pytest.MonkeyPatch,
):
    module = _module()
    frame = _industry_frame()
    # One symbol misses a bar near a chunk boundary: full-panel rolling features
    # must remain continuous and scoring blocks must retain each whole date cross-section.
    missing_symbol = sorted(module.MEMBERS)[0]
    missing_day = date(2026, 11, 8)
    frame = frame.filter(
        ~((pl.col("symbol") == missing_symbol) & (pl.col("date") == missing_day))
    )
    params = {"max_industry_positions": 4}

    monkeypatch.setattr(module, "_FILTER_HISTORY_CHUNK_DAYS", 500)
    full = module.filter_history(frame, params)
    monkeypatch.setattr(module, "_FILTER_HISTORY_CHUNK_DAYS", 7)
    chunked = module.filter_history(frame, params)
    assert_frame_equal(chunked, full)

    # Exercise a multi-block input with no eligible rows too; the empty return
    # must retain the same derived schema as the historical full pass.
    short = _frame(end=date(2026, 9, 30))
    monkeypatch.setattr(module, "_FILTER_HISTORY_CHUNK_DAYS", 100)
    empty_full = module.filter_history(short, {})
    monkeypatch.setattr(module, "_FILTER_HISTORY_CHUNK_DAYS", 3)
    empty_chunked = module.filter_history(short, {})
    assert_frame_equal(empty_chunked, empty_full)

    with_null_dates = pl.concat(
        [
            frame,
            frame.filter(pl.col("date") == date(2026, 12, 20)).with_columns(
                pl.lit(None, dtype=pl.Date).alias("date")
            ),
        ],
        how="vertical",
    )
    monkeypatch.setattr(module, "_FILTER_HISTORY_CHUNK_DAYS", 500)
    null_full = module.filter_history(with_null_dates, params)
    monkeypatch.setattr(module, "_FILTER_HISTORY_CHUNK_DAYS", 7)
    null_chunked = module.filter_history(with_null_dates, params)
    assert_frame_equal(null_chunked, null_full)


def test_chunked_filter_history_uses_full_panel_membership_guards(
    monkeypatch: pytest.MonkeyPatch,
):
    module = _module()
    members = sorted(module.MEMBERS)[:2]
    non_member = "999999.SZ"
    start = date(2026, 1, 1)
    rows = []
    for offset in range(80):
        day = start + timedelta(days=offset)
        for index, symbol in enumerate([*members, non_member]):
            close = 10.0 + index + offset * (0.01 + index * 0.001)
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
    # These symbols occur only in the first observed date. They make the full
    # panel cross the legacy >350-symbol threshold but are absent from later
    # cores and their per-symbol warmups.
    transient = []
    number = 900_000
    while len(transient) < 348:
        symbol = f"{number:06d}.SZ"
        number += 1
        if symbol in module.MEMBERS or symbol in {*members, non_member}:
            continue
        transient.append(
            {
                "date": start,
                "symbol": symbol,
                "name": "正常",
                "open": 10.0,
                "high": 10.1,
                "low": 9.9,
                "close": 10.0,
                "raw_close": 10.0,
                "volume": 10_000_000.0,
                "amount": 100_000_000.0,
                "turnover_rate": 0.02,
                "total_shares": 1_000_000_000.0,
            }
        )
    frame = pl.DataFrame([*rows, *transient])
    assert frame["symbol"].n_unique() == 351

    monkeypatch.setattr(module, "_FILTER_HISTORY_CHUNK_DAYS", 100)
    full = module.filter_history(frame, {})
    monkeypatch.setattr(module, "_FILTER_HISTORY_CHUNK_DAYS", 10)
    chunked = module.filter_history(frame, {})
    assert_frame_equal(chunked, full)
    assert non_member not in chunked["symbol"].unique().to_list()
    assert set(chunked["symbol"].unique().to_list()).issubset(set(members))


def test_chunked_filter_history_snapshot_gate_uses_full_panel_latest_and_private_keys(
    monkeypatch: pytest.MonkeyPatch,
):
    module = _module()
    frame = _frame(end=date(2026, 12, 25))
    snapshot = {
        "as_of": "2026-12-18",
        "source": "csindex",
        "count": 300,
        "members": [{"symbol": symbol} for symbol in sorted(module.MEMBERS)],
    }
    params = {"current_members_snapshot": snapshot}

    monkeypatch.setattr(module, "_FILTER_HISTORY_CHUNK_DAYS", 500)
    full = module.filter_history(frame, params)
    monkeypatch.setattr(module, "_FILTER_HISTORY_CHUNK_DAYS", 2)
    chunked = module.filter_history(frame, params)
    assert_frame_equal(chunked, full)
    assert full["date"].min() >= date(2026, 12, 18)
    assert {"score", "raw_composite", "_industry_position"}.issubset(
        set(full.columns)
    )

    # The internal worker hint may narrow the return payload, while direct calls
    # above continue to receive all score and strategy columns.
    keys_only = module.filter_history(
        frame, {**params, "_backtest_candidate_keys_only": True}
    )
    assert_frame_equal(keys_only, full.select(["symbol", "date"]))

    # These failures are checked against the complete visible panel before any
    # score block is evaluated, even when a tiny chunk size is forced.
    stale = _frame(end=date(2026, 12, 15))
    with pytest.raises(ValueError, match="refusing future membership"):
        module.filter_history(stale, params)
    expired = _frame(end=date(2027, 1, 3))
    old_snapshot = {**snapshot, "as_of": "2026-12-01"}
    with pytest.raises(ValueError, match="freshness limit"):
        module.filter_history(expired, {"current_members_snapshot": old_snapshot})


def test_split_invariance_and_market_cap_fail_closed():
    module = _module()
    frame = _frame()
    baseline = module.filter_history(frame, {}).sort(["date", "symbol"])
    split = frame.with_columns(
        (pl.col("raw_close") * 0.5).alias("raw_close"),
        (pl.col("total_shares") * 2.0).alias("total_shares"),
    )
    split_result = module.filter_history(split, {}).sort(["date", "symbol"])
    assert baseline["symbol"].to_list() == split_result["symbol"].to_list()
    for column in ("score", "path_efficiency_60", "idio_vol_20", "market_cap"):
        assert split_result[column].to_list() == pytest.approx(
            baseline[column].to_list(), rel=1e-7, abs=1e-9
        )

    tiny = frame.with_columns(
        pl.when(pl.col("symbol") == sorted(module.MEMBERS)[0])
        .then(1.0)
        .otherwise(pl.col("total_shares"))
        .alias("total_shares")
    )
    tiny_result = module.filter_history(tiny, {})
    assert sorted(module.MEMBERS)[0] not in tiny_result["symbol"].unique().to_list()


def test_half_neutral_industry_blend_and_sector_cap():
    module = _module()
    frame = _industry_frame()
    full = module.filter_history(frame, {"max_industry_positions": 4})
    capped = module.filter_history(frame, {})
    day = date(2026, 12, 20)
    full_day = full.filter(pl.col("date") == day)
    capped_day = capped.filter(pl.col("date") == day)

    assert full_day.height == 8
    assert (
        full_day.filter(pl.col("industry") == "A")["raw_composite"].min()
        > full_day.filter(pl.col("industry") == "B")["raw_composite"].max()
    )
    b_leader = (
        full_day.filter(pl.col("industry") == "B")
        .sort("score", descending=True)
        .row(0, named=True)
    )
    a_tail = (
        full_day.filter(pl.col("industry") == "A")
        .sort("raw_composite", descending=True)
        .tail(2)
    )
    assert b_leader["industry_pct"] > b_leader["global_pct"]
    assert b_leader["score"] > a_tail["score"].max()
    assert capped_day.filter(pl.col("industry") == "A").height <= 2
    assert capped_day.filter(pl.col("industry") == "B").height <= 2

    fallback = module.filter_history(frame.drop("industry"), {})
    fallback_day = fallback.filter(pl.col("date") == day)
    assert fallback_day.height == 8
    assert fallback_day["industry_pct"].to_list() == pytest.approx(
        fallback_day["global_pct"].to_list()
    )
    assert fallback_day["score"].to_list() == pytest.approx(
        fallback_day["global_pct"].to_list()
    )


def test_filter_history_fails_closed_for_required_columns_and_membership():
    module = _module()
    frame = _frame()
    with pytest.raises(ValueError, match="missing columns"):
        module.filter_history(frame.drop("total_shares"), {})
    with pytest.raises(ValueError, match="max_industry_positions"):
        module.filter_history(frame, {"max_industry_positions": 0})
    snapshot = {
        "as_of": "2026-12-18",
        "source": "csindex",
        "count": 300,
        "members": [{"symbol": symbol} for symbol in sorted(module.MEMBERS)],
    }
    assert not module.filter_history(
        frame, {"current_members_snapshot": snapshot}
    ).is_empty()
    snapshot["count"] = 299
    with pytest.raises(ValueError, match="300 unique"):
        module.filter_history(frame, {"current_members_snapshot": snapshot})


def test_make_snapshot_and_execution_service_support_shadow_mode_without_data_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(
        numba.config, "CACHE_LOCATOR_CLASSES", f"{__name__}._TmpNumbaCacheLocator"
    )
    from app.custom.paper_execution.service import ExecutionService
    from app.custom.paper_execution.snapshot import make_snapshot

    strategy_dir = tmp_path / "strategies" / "paper_ready"
    strategy_dir.mkdir(parents=True)
    shutil.copyfile(STRATEGY, strategy_dir / STRATEGY.name)
    engine = StrategyEngine([strategy_dir])
    paper.create_account(tmp_path, 100_000)
    account = paper.get_account(tmp_path)
    source = {"strategy_id": STRATEGY_ID}
    snapshot = make_snapshot(tmp_path, engine, source, account)
    assert snapshot["snapshot"]["strategy_id"] == STRATEGY_ID
    assert snapshot["snapshot"]["entry_fill"] == "open_t+1"
    assert snapshot["snapshot"]["max_positions"] == 10

    service = ExecutionService(tmp_path, engine, object())
    bound = service.bind(
        "default",
        source,
        snapshot["revision"],
        execution_mode="shadow",
        now=None,
    )
    assert bound["execution_mode"] == "shadow"
    assert bound["shadow_only"] is True
    assert bound["snapshot"]["strategy_id"] == STRATEGY_ID


def test_offline_multi_year_dates_work_without_snapshot_and_live_snapshot_enforces_expiry():
    module = _module()
    defensive_path = ROOT / "data/strategies/paper_ready/paper_ready_hs300_defensive_lowvol_v1.py"
    def_spec = importlib.util.spec_from_file_location("defensive_lowvol_test", defensive_path)
    assert def_spec and def_spec.loader
    def_module = importlib.util.module_from_spec(def_spec)
    def_spec.loader.exec_module(def_module)

    # Multi-year historical (2024) and future (2027) dates without current_members_snapshot
    symbols = sorted(module.MEMBERS)[:4]
    hist_rows = []
    for base_start in (date(2024, 3, 1), date(2027, 2, 1)):
        for offset in range(90):
            day = base_start + timedelta(days=offset)
            for idx, sym in enumerate(symbols):
                px = 12.0 + idx + offset * (0.015 + idx * 0.002)
                hist_rows.append(
                    {
                        "date": day,
                        "symbol": sym,
                        "name": "正常",
                        "open": px,
                        "high": px * 1.01,
                        "low": px * 0.99,
                        "close": px,
                        "raw_close": px,
                        "volume": 10_000_000.0,
                        "amount": 100_000_000.0,
                        "turnover_rate": 0.02 + idx * 0.001,
                        "total_shares": 1_000_000_000.0,
                    }
                )
    multi_year = pl.DataFrame(hist_rows)

    for m in (module, def_module):
        out = m.filter_history(multi_year, {})
        assert not out.filter(pl.col("date") <= date(2024, 5, 30)).is_empty()
        assert not out.filter(pl.col("date") >= date(2027, 4, 25)).is_empty()

        # When current_members_snapshot IS injected (/paper live execution), 30-day freshness is strictly enforced
        stale_snap = {
            "as_of": "2026-12-01",
            "source": "csindex",
            "count": 300,
            "members": [{"symbol": s} for s in sorted(m.MEMBERS)],
        }
        future_only = multi_year.filter(pl.col("date") >= date(2027, 2, 1))
        with pytest.raises(ValueError, match="freshness limit"):
            m.filter_history(future_only, {"current_members_snapshot": stale_snap})
        hist_only = multi_year.filter(pl.col("date") <= date(2024, 6, 1))
        with pytest.raises(ValueError, match="refusing future membership"):
            m.filter_history(hist_only, {"current_members_snapshot": stale_snap})
