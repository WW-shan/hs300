from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RESEARCH = ROOT / "data" / "factor_research" / "research"
RUNNER = "scripts/research_r662_incremental_factor_injection.py"


def _current_asset_ledger_path() -> Path:
    source = (ROOT / "scripts" / "audit_research_research_assets.py").read_text(
        encoding="utf-8"
    )
    match = re.search(r'OUTPUT = RESEARCH / "([^"]+)"', source)
    assert match is not None
    return RESEARCH / match.group(1)


def test_r662_conformance_registration_is_diagnostic_custom_simulation() -> None:
    payload = json.loads(
        (RESEARCH / "research_conformance_audit_2026-11-23.json").read_text(
            encoding="utf-8"
        )
    )
    rows = {row["runner"]: row for row in payload["runners"]}
    row = rows[RUNNER]
    assert row["status"] == "diagnostic_custom_simulation"
    assert row["research_type"] == "diagnostic_custom_simulation"
    assert row["standard_research_type"] == "diagnostic_custom_simulation"
    assert row["formal_run_with_evidence"] is False
    assert row["sha256"] == hashlib.sha256((ROOT / RUNNER).read_bytes()).hexdigest()
    assert payload["gates"]["non_project_backtest_or_custom_simulation"] == 0


def test_r662_asset_ledger_registers_negative_knowledge() -> None:
    payload = json.loads(_current_asset_ledger_path().read_text(encoding="utf-8"))
    rows = {
        row["path"]: row
        for row in payload["rows"]
        if row.get("kind") == "runner"
    }
    row = rows[RUNNER]
    assert row["status"] == "diagnostic_custom_simulation"
    assert row["research_type"] == "diagnostic_custom_simulation"
    assert row["formal_evidence"] is False
    assert row["disposition"] == "keep_as_negative_knowledge"
