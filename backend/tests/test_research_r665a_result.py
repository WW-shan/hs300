from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RESEARCH = ROOT / "data/factor_research/research"


def _verified(name: str) -> tuple[dict, str]:
    path = RESEARCH / name
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    assert path.with_name(path.name + ".sha256").read_text(encoding="ascii") == (
        f"{digest}  {name}\n"
    )
    return json.loads(path.read_text(encoding="utf-8")), digest


def test_r665a_result_is_bound_to_frozen_recovery_and_exact_replay() -> None:
    result, result_sha = _verified("r665a_credit_state_screen_result.json")
    prereg, prereg_sha = _verified("r665a_credit_state_screen_preregistration.json")
    attempt, attempt_sha = _verified("r665_credit_state_screen_attempt.json")
    assert result_sha == "11dfcce4079f22cf14679e66534427ac92164bd10988cc95cd205fceaf56122a"
    assert result["preregistration_sha256"] == prereg_sha
    assert result["runner_sha256"] == prereg["runner_sha256"]
    assert result["metrics"]["recovery_lineage"]["failed_attempt_sha256"] == attempt_sha
    assert attempt["impact"]["conditional_statistics_computed"] is False
    replay = result["metrics"]["source"]["replay"]
    assert all(replay["checks"].values())
    assert replay["new_formal_runs"] == 0
    assert result["output_policy"]["active_version"] is None


def test_r665a_train_disposition_and_recent_nulls_follow_frozen_rules() -> None:
    result, _ = _verified("r665a_credit_state_screen_result.json")
    metrics = result["metrics"]
    assert result["conclusion"] == "rejected"
    disposition = metrics["disposition"]
    assert disposition["train_supported_for_watch_only"] is False
    assert disposition["details"]["20"]["condition_positive"] is True
    assert metrics["statistics"]["train"]["20"]["conditional"]["n_high"] == 296
    assert metrics["statistics"]["train"]["20"]["conditional"]["n_low"] == 79
    assert metrics["statistics"]["train"]["60"]["conditional"]["n_high"] == 296
    assert metrics["statistics"]["train"]["60"]["conditional"]["n_low"] == 39
    assert disposition["details"]["60"]["condition_positive"] is False
    assert disposition["details"]["60"]["controlled_positive"] is False
    assert disposition["validation_recent_full_used_for_selection"] is False
    for horizon in ("20", "60"):
        row = metrics["statistics"]["recent"][horizon]
        assert row["conditional"]["n_low"] == 27
        assert row["conditional"]["min_samples"] == 30
        assert row["conditional"]["raw_difference"] is None
        # Group summaries fail closed below 30 low-state observations, while
        # the separately frozen full ordered control regression remains valid.
        assert row["hac"]["p_value"] is None
        assert row["adjusted_hac"]["ok"] is True
        assert row["regression_complete_rows"] >= 60
