from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PATH = ROOT / "scripts/research_r667b_financial_increment_recovery.py"


def _runner():
    spec = importlib.util.spec_from_file_location("research_r667b_drift_binding_test", PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_retained_delivered_runner_matches_explicit_drift_disclosure() -> None:
    runner = _runner()
    drift = json.loads(
        (ROOT / "data/factor_research/research/r667b_financial_increment_recovery_runner_drift.json").read_text()
    )
    assert hashlib.sha256(PATH.read_bytes()).hexdigest() == drift["delivered_runner_sha256"]
    assert drift["attempted_runner_sha256"] != drift["delivered_runner_sha256"]
    lineage = runner._recovery_lineage()
    assert lineage["predecessor_research_id"] == "R667A"
    assert lineage["statistics_computed_by_predecessor"] is True
    assert lineage["result_published_by_predecessor"] is False

    successor_path = ROOT / "scripts/research_r667c_financial_increment_recovery.py"
    spec = importlib.util.spec_from_file_location("research_r667c_drift_binding_test", successor_path)
    assert spec is not None and spec.loader is not None
    successor = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = successor
    spec.loader.exec_module(successor)
    assert drift["attempted_runner_sha256"] == successor.R667B_EXPECTED_RUNNER_SHA256
    assert drift["delivered_runner_sha256"] == successor.R667B_DELIVERED_RUNNER_SHA256
    assert successor._recovery_lineage()["predecessor_delivered_runner_sha256"] == (
        drift["delivered_runner_sha256"]
    )
