from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path
from typing import Any

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r793_index_reconstitution_event_screen.py"


def _runner() -> Any:
    spec = importlib.util.spec_from_file_location("r793_synthetic", RUNNER)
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
        rows.extend({"date": day, "symbol": symbol, "open": value} for day, value in zip(dates, values, strict=True))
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
    events = [{
        "event_date": date(2025, 1, 2),
        "event_type": "addition",
        "symbol": "D",
        "previous_members": ("A", "B", "C"),
    }]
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
    events = [{
        "event_date": date(2025, 1, 2),
        "event_type": "removal",
        "symbol": "A",
        "previous_members": ("A", "B"),
    }]
    rows = runner._event_study(events, _synthetic_prices(), horizons=(1,), min_benchmark_symbols=3)
    assert rows[0]["status"] == "benchmark_insufficient"


def test_design_metrics_does_not_compute_event_returns(monkeypatch: pytest.MonkeyPatch) -> None:
    runner = _runner()
    monkeypatch.setattr(runner, "_event_study", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("returns called")))
    metrics = runner.design_metrics()
    assert metrics["event_counts"]["addition"] >= runner.MIN_EVENT_COUNT
    assert metrics["event_counts"]["removal"] >= runner.MIN_EVENT_COUNT
    assert metrics["coverage"]["membership_union_symbols"] > 0


def test_preregistration_payload_validates() -> None:
    from app.factor_research.research_contract import ResearchPreregistration

    runner = _runner()
    metrics = runner.design_metrics()
    payload = runner.preregistration_payload(metrics)
    validated = ResearchPreregistration.model_validate(payload)
    assert validated.research_id == "R793"
    assert validated.research_type == "statistical_screen"
    assert validated.parameters["entry"] == "open_t_plus_1"
