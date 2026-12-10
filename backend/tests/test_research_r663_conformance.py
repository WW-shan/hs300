from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RESEARCH = ROOT / "data" / "factor_research" / "research"
R663_RUNNER = "scripts/research_r663_factor_reuse.py"


def test_r663_conformance_registration_maps_runner_as_diagnostic_custom() -> None:
    source = (ROOT / "scripts" / "audit_research_conformance.py").read_text(
        encoding="utf-8"
    )
    assert '"scripts/research_r663_factor_reuse.py": "diagnostic_custom_simulation"' in source

    payload = json.loads(
        (RESEARCH / "research_conformance_audit_2026-11-23.json").read_text(
            encoding="utf-8"
        )
    )
    rows = {row["runner"]: row for row in payload["runners"]}
    row = rows[R663_RUNNER]
    assert row["status"] == "diagnostic_custom_simulation"
    assert row["research_type"] == "diagnostic_custom_simulation"
    assert row["standard_research_type"] == "diagnostic_custom_simulation"
    assert row["formal_run_with_evidence"] is False
    assert row["sha256"] == hashlib.sha256(
        (ROOT / R663_RUNNER).read_bytes()
    ).hexdigest()
    assert payload["gates"] == {
        "project_chain_without_formal_evidence": 0,
        "non_project_backtest_or_custom_simulation": 0,
        "unguarded_formal_calls": 0,
    }
