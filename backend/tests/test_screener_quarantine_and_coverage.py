from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import polars as pl

from app.api import screener as screener_api
from app.services.screener import ScreenerService


class _Repo:
    def __init__(self, data_dir: Path) -> None:
        self.store = SimpleNamespace(data_dir=data_dir)

    def get_instruments_asset(self, _asset_type: str) -> pl.DataFrame:
        return pl.DataFrame()

    def get_historical_shares(self) -> pl.DataFrame:
        return pl.DataFrame()


def _row(symbol: str, day: date, close: float = 10.0) -> dict:
    return {
        "symbol": symbol,
        "date": day,
        "open": close,
        "high": close + 1,
        "low": close - 1,
        "close": close,
        "volume": 100_000.0,
        "amount": 1_000_000.0,
        "raw_close": close,
        "raw_high": close + 1,
        "raw_low": close - 1,
    }


def _write_rows(data_dir: Path, rows: list[dict]) -> None:
    root = data_dir / "kline_daily_enriched"
    by_date: dict[date, list[dict]] = {}
    for row in rows:
        by_date.setdefault(row["date"], []).append(row)
    for day, day_rows in by_date.items():
        partition = root / f"date={day.isoformat()}"
        partition.mkdir(parents=True, exist_ok=True)
        pl.DataFrame(day_rows).write_parquet(partition / "part.parquet")


def _history_rows(end: date, symbols: list[str], days: int = 65) -> list[dict]:
    rows = []
    for offset in range(days, 0, -1):
        day = end - timedelta(days=offset)
        rows.extend(_row(symbol, day, 10.0 + offset / 100) for symbol in symbols)
    return rows


def test_manual_snapshot_date_is_normalized_before_indicator_computation(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    normal_day = date(2026, 10, 14)
    snapshot_day = date(2026, 10, 16)
    rows = _history_rows(normal_day, ["A", "B"])
    rows.extend(
        [
            _row("A", normal_day),
            _row("B", normal_day),
            _row("RESIDUE", date(2026, 10, 15)),
            _row("A", snapshot_day),
            _row("B", snapshot_day),
            _row("SNAPSHOT_ONLY", snapshot_day),
        ]
    )
    _write_rows(data_dir, rows)
    captured = {}

    from app.indicators import pipeline

    original_compute = pipeline.compute_indicators

    def capture_input(frame):
        captured["frame"] = frame
        return original_compute(frame)

    monkeypatch.setattr(pipeline, "compute_indicators", capture_input)
    service = ScreenerService(_Repo(data_dir))
    target = pl.DataFrame([_row("A", snapshot_day), _row("B", snapshot_day), _row("SNAPSHOT_ONLY", snapshot_day)])

    result = service._compute_enriched_full(target, snapshot_day)

    assert set(result["symbol"].to_list()) == {"A", "B"}
    assert date(2026, 10, 15) not in captured["frame"]["date"].to_list()
    assert captured["frame"].filter(pl.col("date") == snapshot_day)["symbol"].to_list() == ["A", "B"]


def test_manual_post_cutoff_date_is_excluded(tmp_path):
    data_dir = tmp_path / "data"
    target_day = date(2026, 12, 2)
    _write_rows(data_dir, [_row("A", target_day), _row("B", target_day)])

    result = ScreenerService(_Repo(data_dir))._compute_enriched_full(
        pl.DataFrame([_row("A", target_day), _row("B", target_day)]),
        target_day,
    )

    assert result.is_empty()


def test_coverage_warnings_report_missing_and_short_history_pool_symbols(tmp_path):
    data_dir = tmp_path / "data"
    normal_day = date(2026, 10, 14)
    snapshot_day = date(2026, 10, 16)
    rows = _history_rows(normal_day, ["A", "B"])
    rows.extend(
        [
            _row("A", normal_day),
            _row("B", normal_day),
            _row("C", normal_day),
            _row("A", snapshot_day),
            _row("C", snapshot_day),
            _row("SNAPSHOT_ONLY", snapshot_day),
        ]
    )
    _write_rows(data_dir, rows)

    warnings = ScreenerService(_Repo(data_dir)).coverage_warnings(
        snapshot_day,
        scoped_pool=["A", "B", "C", "SNAPSHOT_ONLY"],
    )

    assert any("当前股票池有 2 只标的缺少 2026-10-16 日线数据" in warning for warning in warnings)
    assert any("当前股票池有 1 只标的近 150 天历史不足 60 根日线" in warning for warning in warnings)


def test_coverage_warnings_are_empty_for_complete_scoped_history(tmp_path):
    data_dir = tmp_path / "data"
    as_of = date(2026, 10, 14)
    rows = _history_rows(as_of, ["A", "B"], days=65)
    rows.extend([_row("A", as_of), _row("B", as_of)])
    _write_rows(data_dir, rows)

    warnings = ScreenerService(_Repo(data_dir)).coverage_warnings(
        as_of,
        scoped_pool=["A", "B"],
    )

    assert warnings == []


def test_api_coverage_helper_forwards_explicit_scoped_pool():
    class _CoverageService:
        def __init__(self) -> None:
            self.arguments = None

        def coverage_warnings(self, as_of, *, required_bars=None, scoped_pool=None):
            self.arguments = (as_of, required_bars, scoped_pool)
            return ["warning"]

    service = _CoverageService()
    as_of = date(2026, 10, 16)

    warnings = screener_api._coverage_warnings(
        service,
        as_of,
        scoped_pool=["000001.SZ"],
    )

    assert warnings == ["warning"]
    assert service.arguments == (as_of, None, ["000001.SZ"])
