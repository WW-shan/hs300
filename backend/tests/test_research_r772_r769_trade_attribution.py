from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r772_r769_trade_attribution.py"


def _runner() -> Any:
    spec = importlib.util.spec_from_file_location("r772_synthetic", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_top_uses_pnl_amount_fallback() -> None:
    runner = _runner()
    trades = [
        {"symbol": "A", "pnl_amount": 100.0},
        {"symbol": "A", "pnl_amount": -20.0},
        {"symbol": "B", "pnl_amount": 50.0},
    ]
    rows = runner._top(trades, "pnl_amount", n=2)
    assert rows[0] == {"symbol": "A", "net_pnl": 80.0}
    assert rows[1] == {"symbol": "B", "net_pnl": 50.0}


def test_trade_path_counts_cross_year() -> None:
    runner = _runner()
    trades = [
        {"entry_date": "2023-12-01", "exit_date": "2024-01-05"},
        {"entry_date": "2024-02-01", "exit_date": "2024-03-01"},
    ]
    assert runner._trade_path(trades)["cross_year_trades"] == 1


def test_preregistration_payload_validates() -> None:
    from app.factor_research.research_contract import ResearchPreregistration

    runner = _runner()
    payload = {
        "standard_validation": {
            "suite_version": "v1",
            "schema_version": 1,
            "status": "not_applicable",
            "reason": "test",
            "artifacts": [],
            "gbm": {"required": False, "status": "not_applicable", "reason": "test"},
            "parameter_mc": {"required": False, "status": "not_applicable", "reason": "test"},
        }
    }
    prereg = runner.preregistration_payload({"standard_validation": payload["standard_validation"]})
    ResearchPreregistration.model_validate(prereg)
