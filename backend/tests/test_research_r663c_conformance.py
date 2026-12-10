from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RESEARCH = ROOT / "data" / "factor_research" / "research"
R663C_RUNNER = "scripts/research_r663c_factor_reuse.py"


def test_r663b_conformance_mapping_is_registered() -> None:
    source = (ROOT / "scripts" / "audit_research_conformance.py").read_text(
        encoding="utf-8"
    )
    assert (
        '"scripts/research_r663c_factor_reuse.py": "diagnostic_custom_simulation"'
        in source
    )
    payload = json.loads(
        (RESEARCH / "research_conformance_audit_2026-11-23.json").read_text(
            encoding="utf-8"
        )
    )
    rows = {row["runner"]: row for row in payload["runners"]}
    row = rows[R663C_RUNNER]
    if True:
        assert row["status"] == "diagnostic_custom_simulation"
        assert row["research_type"] == "diagnostic_custom_simulation"
        assert row["standard_research_type"] == "diagnostic_custom_simulation"
        assert row["formal_run_with_evidence"] is False
        assert row["sha256"] == hashlib.sha256(
            (ROOT / R663C_RUNNER).read_bytes()
        ).hexdigest()
