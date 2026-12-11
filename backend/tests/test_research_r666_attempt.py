from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RESEARCH = ROOT / "data/factor_research/research"


def test_r666_attempt_binds_frozen_failure_and_no_published_result() -> None:
    path = RESEARCH / "r666_etf_share_state_screen_attempt.json"
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    assert path.with_name(path.name + ".sha256").read_text(encoding="ascii") == (
        f"{digest}  {path.name}\n"
    )
    attempt = json.loads(path.read_text(encoding="utf-8"))
    assert attempt["research_id"] == "R666"
    assert attempt["status"] == "attempt_1_failed_before_result_publication"
    assert attempt["attempted_runner_sha256"] == hashlib.sha256(
        (ROOT / "scripts/research_r666_etf_share_state_screen.py").read_bytes()
    ).hexdigest()
    assert attempt["attempted_preregistration_sha256"] == hashlib.sha256(
        (ROOT / attempt["attempted_preregistration"]).read_bytes()
    ).hexdigest()
    assert attempt["impact"]["conditional_statistics_computed"] is False
    assert attempt["impact"]["result_published"] is False
    assert attempt["impact"]["new_formal_runs"] == 0
    assert attempt["impact"]["active_version"] is None
    assert not (RESEARCH / "r666_etf_share_state_screen_result.json").exists()
    assert not (RESEARCH / "r666_etf_share_state_screen_result.md").exists()
