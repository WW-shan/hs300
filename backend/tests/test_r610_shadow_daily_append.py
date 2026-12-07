from __future__ import annotations

import importlib.util
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r610_shadow_daily_append.py"


def _load_runner():
    spec = importlib.util.spec_from_file_location("research_r610_shadow_daily_append", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_default_observation_date_uses_latest_enriched_partition(tmp_path: Path):
    module = _load_runner()
    for day in ("2026-12-01", "2026-12-02"):
        path = tmp_path / module.R608.KLINE.relative_to(module.R608.ROOT) / f"date={day}" / "part.parquet"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"fixture")

    assert module.default_observation_date(tmp_path) == date(2026, 12, 2)


def test_requested_date_after_latest_requires_sync():
    module = _load_runner()

    assert module.requires_sync(date(2026, 12, 7), date(2026, 12, 2)) is True
    assert module.requires_sync(date(2026, 12, 2), date(2026, 12, 2)) is False


def test_sync_failure_falls_back_to_latest_available_and_marks_gap():
    module = _load_runner()
    evidence = {
        "requested_date": "2026-12-07",
        "status": "failed",
        "errors": ["daily sync: timeout"],
        "before": {"kline_daily_enriched_latest": "2026-12-02"},
        "after": {"kline_daily_enriched_latest": "2026-12-02"},
    }

    resolved = module.resolve_observation_date(
        requested=date(2026, 12, 7),
        latest_available=date(2026, 12, 2),
        sync_evidence=evidence,
    )

    assert resolved["observation_date"] == date(2026, 12, 2)
    assert resolved["fallback_used"] is True
    assert resolved["requested_date_available"] is False
    assert "2026-12-07" in resolved["reason"]


def test_forward_oos_counts_only_after_start_and_when_integrity_passes():
    module = _load_runner()

    assert module.counts_toward_forward_oos(date(2026, 12, 4), "ok") is False
    assert module.counts_toward_forward_oos(date(2026, 12, 7), "data_gap") is False
    assert module.counts_toward_forward_oos(date(2026, 12, 7), "ok") is True


def test_ledger_metrics_use_latest_revision_and_valid_forward_records_only():
    module = _load_runner()
    records = [
        {
            "date": "2026-12-02",
            "revision": 2,
            "counts_toward_forward_oos": False,
            "metrics": {"2x": {"daily_excess": 0.9}, "3x": {"daily_excess": 0.9}},
        },
        {
            "date": "2026-12-07",
            "revision": 1,
            "counts_toward_forward_oos": False,
            "metrics": {"2x": {"daily_excess": None}, "3x": {"daily_excess": None}},
        },
        {
            "date": "2026-12-08",
            "revision": 1,
            "counts_toward_forward_oos": True,
            "metrics": {
                "2x": {"daily_excess": 0.01},
                "3x": {"daily_excess": -0.02},
            },
        },
        {
            "date": "2026-12-09",
            "revision": 1,
            "counts_toward_forward_oos": True,
            "metrics": {
                "2x": {"daily_excess": 0.03},
                "3x": {"daily_excess": 0.01},
            },
        },
    ]

    metrics = module.ledger_excess_metrics(records, current_date=date(2026, 12, 9))

    assert metrics["2x"]["daily_excess"] == pytest.approx(0.03)
    assert metrics["2x"]["cumulative_excess"] == pytest.approx(0.04)
    assert metrics["3x"]["cumulative_excess"] == pytest.approx(-0.01)
    assert metrics["2x"]["rolling_60d_excess"] is None
    assert metrics["2x"]["rolling_60d_status"] == "insufficient_forward_history"


def test_stop_evaluation_is_not_triggered_for_one_data_gap():
    module = _load_runner()
    record = {
        "date": "2026-12-07",
        "status": "data_gap",
        "counts_toward_forward_oos": False,
        "benchmark": {"symbol_exists": False},
        "metrics": {"2x": {"daily_excess": None}, "3x": {"daily_excess": None}},
    }

    stop = module.evaluate_stop_conditions([record], record)

    assert stop["triggered"] is False
    assert stop["state"] == "observing_data_gap"
    assert stop["consecutive_data_gap_sessions"] == 1
    assert stop["evaluations"]["cumulative_excess"]["triggered"] is False
    assert stop["evaluations"]["benchmark_missing"]["triggered"] is False


def test_observation_field_gate_accepts_explicit_null_data_gap_fields():
    module = _load_runner()
    record = module._empty_data_gap_observation(
        observation_date=date(2026, 12, 7),
        status="data_gap",
        reasons=["macro stale"],
    )

    gate = module.observation_field_gate(record)

    assert gate["pass"] is True
    assert gate["missing"] == []
