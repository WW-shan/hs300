from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r659a_cash_quality_execution_budget.py"


def _runner() -> Any:
    assert RUNNER.is_file(), f"missing R659A runner: {RUNNER}"
    spec = importlib.util.spec_from_file_location(
        "research_r659a_cash_quality_execution_budget_test", RUNNER
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_r659a_identity_paths_and_plan() -> None:
    module = _runner()
    assert module.RESEARCH_ID == "R659A"
    assert module.RUNNER == "scripts/research_r659a_cash_quality_execution_budget.py"
    assert module.RESEARCH_PREREGISTRATION == (
        "data/factor_research/research/"
        "r659a_cash_quality_execution_budget_preregistration.json"
    )
    assert module.run_plan()["counts"] == {
        "new": 36,
        "reuse": 12,
        "total": 48,
        "per_variant": {
            "p10_c3": 12,
            "p15_c3": 12,
            "p10_c5": 12,
            "p15_c5": 12,
        },
    }
    assert module.score_contract()["K"] == 7
    assert module.score_contract()["cash_quality_weight"] == 0.25
    assert module.output_policy()["active_version"] is None
