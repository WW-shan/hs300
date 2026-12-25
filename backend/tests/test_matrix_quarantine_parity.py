from __future__ import annotations

from datetime import date
from pathlib import Path
from types import SimpleNamespace

import polars as pl

from app.backtest.engine import BacktestEngine, history_load_start
from app.backtest.matrix import load_market_data_matrix_from_parquet


def _write_partition(root: Path, day: date, symbols: list[str]) -> None:
    partition = root / f"date={day.isoformat()}"
    partition.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(
        {
            "symbol": symbols,
            "date": [day] * len(symbols),
            "open": [10.0] * len(symbols),
            "high": [11.0] * len(symbols),
            "low": [9.0] * len(symbols),
            "close": [10.0] * len(symbols),
            "volume": [100.0] * len(symbols),
        }
    ).write_parquet(partition / "part.parquet")


def _load(root: Path, start: date, end: date, **kwargs):
    return load_market_data_matrix_from_parquet(
        root,
        start,
        end,
        field_columns={"open", "high", "low", "close", "volume"},
        instruments=pl.DataFrame(),
        **kwargs,
    )


def test_default_matrix_filters_quarantined_dates_and_snapshot_universe(tmp_path):
    data_dir = tmp_path / "data"
    root = data_dir / "kline_daily_enriched"
    _write_partition(root, date(2026, 10, 14), ["A", "B"])
    _write_partition(root, date(2026, 10, 15), ["RESIDUE"])
    _write_partition(root, date(2026, 10, 16), ["A", "B", "SNAPSHOT_ONLY"])
    _write_partition(root, date(2026, 12, 2), ["POST_CUTOFF"])

    matrix = _load(root, date(2026, 10, 14), date(2026, 12, 2))

    assert matrix.timestamp_labels == ("2026-10-14", "2026-10-16")
    assert matrix.symbols == ("A", "B")
    assert matrix.close.shape == (2, 2)


def test_stock_warmup_excludes_non_trading_residue_but_etf_keeps_its_calendar(tmp_path):
    for directory in ("kline_daily_enriched", "kline_etf_enriched"):
        for day in (14, 15, 16):
            _write_partition(tmp_path / directory, date(2026, 10, day), ["A"])
    engine = BacktestEngine(SimpleNamespace(store=SimpleNamespace(data_dir=tmp_path)))
    start = date(2026, 10, 19)
    assert history_load_start(engine, start, "stock", 2, minimum_days=1) == date(2026, 10, 14)
    assert history_load_start(engine, start, "etf", 2, minimum_days=1) == date(2026, 10, 15)


def test_requested_symbols_are_intersected_with_snapshot_universe(tmp_path):
    root = tmp_path / "data" / "kline_daily"
    _write_partition(root, date(2026, 10, 14), ["A", "B"])
    _write_partition(root, date(2026, 10, 16), ["A", "B", "SNAPSHOT_ONLY"])

    matrix = _load(
        root,
        date(2026, 10, 14),
        date(2026, 10, 16),
        symbols=["A", "SNAPSHOT_ONLY"],
    )

    assert matrix.symbols == ("A",)
    assert matrix.timestamp_labels == ("2026-10-14", "2026-10-16")


def test_allow_quarantined_restores_registered_dates_and_full_snapshot(tmp_path):
    root = tmp_path / "data" / "kline_daily_enriched"
    _write_partition(root, date(2026, 10, 14), ["A", "B"])
    _write_partition(root, date(2026, 10, 15), ["RESIDUE"])
    _write_partition(root, date(2026, 10, 16), ["A", "B", "SNAPSHOT_ONLY"])
    _write_partition(root, date(2026, 12, 2), ["POST_CUTOFF"])

    matrix = _load(
        root,
        date(2026, 10, 14),
        date(2026, 12, 2),
        allow_quarantined=True,
    )

    assert matrix.timestamp_labels == (
        "2026-10-14",
        "2026-10-15",
        "2026-10-16",
        "2026-12-02",
    )
    assert matrix.symbols == ("A", "B", "POST_CUTOFF", "RESIDUE", "SNAPSHOT_ONLY")


def test_snapshot_only_fixture_falls_back_without_normal_partition(tmp_path):
    root = tmp_path / "data" / "kline_daily_enriched"
    _write_partition(root, date(2026, 10, 16), ["A", "SNAPSHOT_ONLY"])
    _write_partition(root, date(2026, 10, 15), ["RESIDUE"])

    matrix = _load(root, date(2026, 10, 15), date(2026, 10, 16))

    assert matrix.timestamp_labels == ("2026-10-16",)
    assert matrix.symbols == ("A", "SNAPSHOT_ONLY")


def test_disk_matrix_cache_keys_separate_quarantine_policies(tmp_path):
    root = tmp_path / "data" / "kline_daily_enriched"
    cache = tmp_path / "matrix-cache"
    _write_partition(root, date(2026, 10, 14), ["A", "B"])
    _write_partition(root, date(2026, 10, 15), ["RESIDUE"])
    _write_partition(root, date(2026, 10, 16), ["A", "B", "SNAPSHOT_ONLY"])

    safe = _load(root, date(2026, 10, 14), date(2026, 10, 16), cache_root=cache)
    opted_in = _load(
        root,
        date(2026, 10, 14),
        date(2026, 10, 16),
        cache_root=cache,
        allow_quarantined=True,
    )
    safe_again = _load(root, date(2026, 10, 14), date(2026, 10, 16), cache_root=cache)

    assert safe.symbols == ("A", "B")
    assert opted_in.symbols == ("A", "B", "RESIDUE", "SNAPSHOT_ONLY")
    assert "2026-10-15" not in safe_again.timestamp_labels


def test_current_hs300_keeps_real_sessions_and_separates_cached_axes(tmp_path):
    root = tmp_path / "data" / "kline_daily_enriched"
    cache = tmp_path / "matrix-cache"
    start, end = date(2026, 10, 14), date(2026, 12, 7)
    _write_partition(root, start, ["A"])
    _write_partition(root, date(2026, 10, 15), ["A"])
    for day in (date(2026, 10, 16), *(date(2026, 12, d) for d in (2, 3, 4, 7))):
        _write_partition(root, day, ["A", "B", "OUTSIDE"])
    options = dict(cache_root=cache, symbols=["A", "B"])
    safe = _load(root, start, end, **options)
    for _ in range(2):
        current = _load(root, start, end, current_hs300=True, **options)
        assert current.symbols == ("A", "B")
        assert current.timestamp_labels == (
            "2026-10-14", "2026-10-16", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-07",
        )
    assert _load(root, start, end, **options).timestamp_labels == safe.timestamp_labels == (
        "2026-10-14", "2026-10-16",
    )
    assert safe.symbols == ("A",)


def test_current_hs300_cannot_read_an_unrestricted_matrix(tmp_path):
    import pytest

    root = tmp_path / "data" / "kline_daily_enriched"
    day = date(2026, 12, 2)
    _write_partition(root, day, ["OUTSIDE"])
    for kwargs in ({}, {"symbols": []}, {"symbols": ["A"], "allow_quarantined": True}):
        with pytest.raises(ValueError, match="HS300"):
            _load(root, day, day, current_hs300=True, **kwargs)


def test_cache_without_generation_cannot_restore_a_removed_trading_day(tmp_path):
    root = tmp_path / "data" / "kline_daily_enriched"
    days = [date(2026, 12, d) for d in (8, 9, 10, 11)]
    for day in days:
        _write_partition(root, day, ["A"])
    options = dict(cache_root=tmp_path / "cache", symbols=["A"], current_hs300=True)
    original = _load(root, days[0], days[-1], **options)
    assert original.timestamp_labels == tuple(map(str, days))

    (root / f"date={days[2]}").rename(tmp_path / "withdrawn")
    narrow = _load(root, days[1], days[-1], **options)
    assert narrow.timestamp_labels == (str(days[1]), str(days[3]))
    whole = _load(root, days[0], days[-1], **options)
    assert whole.timestamp_labels == (str(days[0]), str(days[1]), str(days[3]))
