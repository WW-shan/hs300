from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path
from typing import Any

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r800_index_reconstitution_event_screen_full.py"


def _runner() -> Any:
    spec = importlib.util.spec_from_file_location("r800_synthetic", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _synthetic_prices() -> pl.DataFrame:
    dates = [date(2025, 1, 2), date(2025, 1, 3), date(2025, 1, 6)]
    rows = []
    for symbol, values in {
        "A": [100.0, 100.0, 110.0],
        "B": [100.0, 100.0, 110.0],
        "C": [100.0, 100.0, 110.0],
        "D": [1.0, 10.0, 12.0],
    }.items():
        rows.extend(
            {"date": day, "symbol": symbol, "open": value}
            for day, value in zip(dates, values, strict=True)
        )
    return pl.DataFrame(rows)


def test_derive_events_identifies_addition_and_removal() -> None:
    runner = _runner()
    snapshots = {
        date(2025, 1, 2): {"A", "B"},
        date(2025, 1, 3): {"B", "C"},
    }
    events = runner._derive_events(snapshots, start=date(2025, 1, 2), end=date(2025, 1, 3))
    assert [(row["event_type"], row["symbol"]) for row in events] == [
        ("addition", "C"),
        ("removal", "A"),
    ]
    assert events[0]["previous_members"] == ("A", "B")


def test_event_study_starts_next_session_and_excludes_event_stock() -> None:
    runner = _runner()
    events = [
        {
            "event_date": date(2025, 1, 2),
            "event_type": "addition",
            "symbol": "D",
            "previous_members": ("A", "B", "C"),
        }
    ]
    rows = runner._event_study(events, _synthetic_prices(), horizons=(1,), min_benchmark_symbols=3)
    assert rows[0]["status"] == "ok"
    assert rows[0]["entry_date"] == "2025-01-03"
    assert rows[0]["exit_date"] == "2025-01-06"
    assert rows[0]["stock_return"] == pytest.approx(0.2)
    assert rows[0]["benchmark_return"] == pytest.approx(0.1)
    assert rows[0]["abnormal_return"] == pytest.approx(0.1)
    assert rows[0]["benchmark_n"] == 3


def test_event_study_marks_insufficient_benchmark() -> None:
    runner = _runner()
    events = [
        {
            "event_date": date(2025, 1, 2),
            "event_type": "removal",
            "symbol": "A",
            "previous_members": ("A", "B"),
        }
    ]
    rows = runner._event_study(events, _synthetic_prices(), horizons=(1,), min_benchmark_symbols=3)
    assert rows[0]["status"] == "benchmark_insufficient"


def test_merged_prices_prefer_supplement_symbols_and_keep_enriched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runner = _runner()
    day = date(2025, 1, 2)
    kline = tmp_path / "kline"
    (kline / "date=2025-01-02").mkdir(parents=True)
    pl.DataFrame(
        {
            "date": [day, day],
            "symbol": ["A", "C"],
            "open": [10.0, 30.0],
        }
    ).write_parquet(kline / "date=2025-01-02" / "part.parquet")
    supplement = tmp_path / "supplement.parquet"
    pl.DataFrame(
        {
            "date": [day, day],
            "symbol": ["A", "B"],
            "open": [11.0, 20.0],
        }
    ).write_parquet(supplement)
    monkeypatch.setattr(runner, "KLINE_DIR", kline)
    monkeypatch.setattr(runner, "SUPPLEMENT", supplement)

    merged = runner._load_prices({"A", "B", "C"}, start=date(2025, 1, 1), end=date(2025, 1, 10))
    by_symbol = {row["symbol"]: row["open"] for row in merged.iter_rows(named=True)}
    # A has both sources -> supplement series wins for the whole window.
    assert by_symbol == {"A": 11.0, "B": 20.0, "C": 30.0}


def test_merged_prices_fail_closed_on_duplicate_rows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runner = _runner()
    day = date(2025, 1, 2)
    kline = tmp_path / "kline"
    (kline / "date=2025-01-02").mkdir(parents=True)
    pl.DataFrame(
        {
            "date": [day, day],
            "symbol": ["A", "A"],
            "open": [10.0, 11.0],
        }
    ).write_parquet(kline / "date=2025-01-02" / "part.parquet")
    supplement = tmp_path / "supplement.parquet"
    pl.DataFrame({"date": [day], "symbol": ["B"], "open": [20.0]}).write_parquet(supplement)
    monkeypatch.setattr(runner, "KLINE_DIR", kline)
    monkeypatch.setattr(runner, "SUPPLEMENT", supplement)

    with pytest.raises(ValueError, match="duplicate"):
        runner._load_prices({"A", "B"}, start=date(2025, 1, 1), end=date(2025, 1, 10))


def test_design_metrics_does_not_compute_event_returns(monkeypatch: pytest.MonkeyPatch) -> None:
    runner = _runner()
    monkeypatch.setattr(
        runner,
        "_event_study",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("returns called")),
    )
    metrics = runner.design_metrics()
    assert metrics["event_counts"]["addition"] >= runner.MIN_EVENT_COUNT
    assert metrics["event_counts"]["removal"] >= runner.MIN_EVENT_COUNT
    assert metrics["coverage"]["membership_union_symbols"] > 0
    assert metrics["coverage"]["missing_price_symbols"] == []


def test_preregistration_payload_validates() -> None:
    from app.factor_research.research_contract import ResearchPreregistration

    runner = _runner()
    metrics = runner.design_metrics()
    payload = runner.preregistration_payload(metrics)
    validated = ResearchPreregistration.model_validate(payload)
    assert validated.research_id == "R800"
    assert validated.research_type == "statistical_screen"
    assert validated.parameters["entry"] == "open_t_plus_1"
    assert "r797_supplement_sha256" in validated.input_hashes
