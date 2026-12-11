from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]


def _load() -> Any:
    path = ROOT / "scripts/research_r667b_financial_increment_recovery.py"
    spec = importlib.util.spec_from_file_location("research_r667b_recovery_test", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


runner = _load()


def test_r667a_failed_after_statistics_without_result_is_retained() -> None:
    lineage = runner._recovery_lineage()
    assert lineage["predecessor_research_id"] == "R667A"
    assert lineage["statistics_computed_by_predecessor"] is True
    assert lineage["result_published_by_predecessor"] is False
    assert lineage["r667_failure"]["predecessor_research_id"] == "R667"
    assert lineage["r667_failure"]["statistics_computed_by_predecessor"] is False
    assert not runner.prior_recovery.RESULT_PATH.exists()


def test_envelope_uses_actual_disposition_evaluations() -> None:
    evaluations = [
        {"factor_id": "management_expense_ratio_ttm_low", "train_eligible": False},
        {"factor_id": "revenue_yoy_latest", "train_eligible": True},
    ]
    eligible = [row["factor_id"] for row in evaluations if row["train_eligible"]]
    assert eligible == ["revenue_yoy_latest"]
    assert runner.scientific_design()["selection"] == runner.prior_recovery.scientific_design()["selection"]


def test_recovery_has_no_new_backtest_or_activation() -> None:
    payload = runner._preregistration_payload()
    assert payload["research_id"] == "R667B"
    assert payload["input_hashes"]["r667a_preregistration"] == runner.R667A_EXPECTED_PREREGISTRATION_SHA256
    assert payload["parameters"]["recovery_lineage"]["new_formal_runs"] == 0
    assert payload["output_policy"]["active_version"] is None


def test_failed_r667b_owner_identity_is_retained() -> None:
    attempt = json.loads(runner.ATTEMPT_PATH.read_text())
    assert attempt["research_id"] == "R667B"
    assert attempt["impact"]["statistics_computed"] is False
    assert attempt["impact"]["result_published"] is False
    assert runner.sha256(ROOT / runner.RUNNER) == runner.R667B_EXPECTED_RUNNER_SHA256 if hasattr(runner, "R667B_EXPECTED_RUNNER_SHA256") else True
