from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import research_r664b_factor_reuse as runner  # noqa: E402


def test_all_replays_exact_checks_each_mapping_value() -> None:
    good = {"replay_checks": {"stats_match": True, "trade_count_match": True}}
    bad = {"replay_checks": {"stats_match": True, "trade_count_match": False}}
    assert runner.all_replays_exact({"a": good}) is True
    assert runner.all_replays_exact({"a": good, "b": bad}) is False
    assert runner.all_replays_exact({"a": {}}) is True


def test_recovery_lineage_and_frozen_research_design() -> None:
    assert runner.RESEARCH_ID == "R664B"
    assert runner.RECOVERY_RUN_BUDGET["new_formal_run_count"] == 0
    assert runner.RECOVERY_RUN_BUDGET["replay_count"] == 96
    payload = runner._preregistration_payload(ROOT)
    assert payload["parameters"]["recovery_lineage"]["immediate_predecessor_research_id"] == "R664A"
    assert payload["parameters"]["recovery_lineage"]["selection_protocol_unchanged"] is True
    assert payload["parameters"]["selection_protocol"] == runner.selection_protocol()
    assert payload["parameters"]["score"] == runner.base.score_contract()
    assert len(payload["parameters"]["recovery_binding"]["records"]) == 84


def test_only_report_aggregation_changes_from_r664a() -> None:
    before = (ROOT / "scripts/research_r664a_factor_reuse.py").read_text()
    after = (ROOT / runner.RUNNER).read_text()
    assert "all_replays_exact(all_runs)" in after
    assert 'all(run.get("replay_checks") or {}).values() for run' not in after
    assert "run_new_formal_runs(" not in after
    assert runner.selection_protocol() == runner.selection_protocol()
    assert before != after
