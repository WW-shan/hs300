from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r801_survivorship_audit_full.py"


def _runner() -> Any:
    spec = importlib.util.spec_from_file_location("r801_synthetic", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_profile_compounds_returns_and_drawdown() -> None:
    runner = _runner()
    rows = [
        {"date": "2025-01-02", "ret": 0.10},
        {"date": "2025-01-03", "ret": -0.10},
        {"date": "2025-01-06", "ret": 0.20},
    ]
    profile = runner._profile(rows)
    assert profile["total_return"] == pytest.approx(0.188)
    assert profile["max_drawdown"] == pytest.approx(-0.10)
    assert profile["observations"] == 3
    assert profile["yearly"]["2025"] == pytest.approx(0.188)


def test_merge_close_prefers_supplement_whole_symbol_and_dedupes() -> None:
    runner = _runner()
    enriched = pl.DataFrame(
        {
            "symbol": ["A", "B", "B"],
            "date": ["2025-01-02", "2025-01-02", "2025-01-03"],
            "close": [10.0, 20.0, 20.5],
        }
    )
    supplement = pl.DataFrame(
        {
            "symbol": ["A", "A"],
            "date": ["2025-01-02", "2025-01-03"],
            "close": [11.0, 11.5],
        }
    )
    merged = runner.merge_close_frames(enriched, supplement).sort(["symbol", "date"])
    # Supplement symbol A replaces ALL enriched A rows (no anchor splicing) ...
    assert merged.filter(pl.col("symbol") == "A")["close"].to_list() == [11.0, 11.5]
    # ... while B keeps its enriched rows.
    assert merged.filter(pl.col("symbol") == "B")["close"].to_list() == [20.0, 20.5]
    assert merged.unique(subset=["symbol", "date"]).height == merged.height


def test_membership_summary_counts_overlap() -> None:
    runner = _runner()
    membership = pl.DataFrame(
        {
            "query_date": ["2025-01-02"] * 3,
            "symbol": ["A", "B", "C"],
        }
    )
    summary = runner.membership_summary(membership, ["A", "B", "D"])
    assert summary["historical_union_symbols"] == 3
    assert summary["current_symbols"] == 3
    assert summary["current_in_historical_union"] == 2
    assert summary["historical_only_symbols"] == 1


def test_preregistration_payload_validates() -> None:
    from app.factor_research.research_contract import ResearchPreregistration

    runner = _runner()
    metrics = {
        "standard_validation": {
            "suite_version": "v1",
            "schema_version": 1,
            "status": "not_applicable",
            "reason": "audit",
            "artifacts": [],
            "gbm": {"required": False, "status": "not_applicable", "reason": "none"},
            "parameter_mc": {"required": False, "status": "not_applicable", "reason": "none"},
        }
    }
    payload = runner.preregistration_payload(metrics)
    validated = ResearchPreregistration.model_validate(payload)
    assert validated.research_id == "R801"
