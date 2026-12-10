from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RESEARCH = ROOT / "data/factor_research/research"
RESULT = RESEARCH / "r663c_factor_reuse_result.json"
PREREG = RESEARCH / "r663c_factor_reuse_preregistration.json"


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _result() -> dict:
    return json.loads(RESULT.read_text(encoding="utf-8"))


def test_result_sidecars_and_frozen_identities() -> None:
    for path in (RESULT, RESULT.with_suffix(".md"), PREREG):
        sidecar = path.with_name(path.name + ".sha256")
        assert sidecar.read_text(encoding="ascii").split() == [
            _digest(path), path.name,
        ]
    payload = _result()
    assert payload["research_id"] == "R663C"
    assert payload["research_type"] == "diagnostic_simulation"
    assert payload["runner_sha256"] == _digest(ROOT / payload["runner"])
    assert payload["preregistration_sha256"] == _digest(PREREG)
    assert payload["conclusion"] == "diagnostic_only"


def test_all_96_replays_match_bound_original_evidence_without_new_formal_runs() -> None:
    payload = _result()
    gate = payload["gate_results"]
    assert gate["all_replays_exact"] is True
    assert gate["new_formal_run_count"] == 0
    assert gate["new_return_runs_executed"] == 0
    assert gate["replay_count"] == 96
    assert gate["original_summary_and_trade_count_checks"] is True
    assert gate["base_curve_sha_checks"] is True
    runs = payload["metrics"]["runs"]
    assert len(runs) == 96
    assert len({row["run_id"] for row in runs}) == 96
    assert sum(row["variant"] == "base_k7_cq_w0p25_p10_c3" for row in runs) == 12
    for row in runs:
        checks = row["replay_checks"]
        assert checks["stats_match"] is True
        assert checks["trade_count_match"] is True
        assert checks["prepared_signature_match"] is True
        if row["variant"] == "base_k7_cq_w0p25_p10_c3":
            assert checks["original_curve_available"] is True
            assert checks["curve_sha_match"] is True
        else:
            assert checks["original_curve_available"] is False
    original = json.loads((RESEARCH / "r663a_factor_reuse_attempt.json").read_text())
    original_manifests = {
        (row["run_id"], row["manifest_path"], row["manifest_sha256"])
        for row in original["observed_manifests"]
    }
    assert all(
        (row["run_id"], row["manifest_path"], row["manifest_sha256"])
        in original_manifests
        for row in runs
    )


def test_selection_and_null_disclosure_are_preserved() -> None:
    payload = _result()
    selection = payload["metrics"]["selection"]
    assert selection["selected_variant"] is None
    assert selection["eligible_points"] == []
    assert len(selection["points"]) == 7
    assert payload["gate_results"]["validation_confirmation_status"] == "not_run"
    assert payload["gate_results"]["not_run_as_confirmation"] is True
    assert payload["metrics"]["validation_confirmation"]["reselect_performed"] is False
    for point in selection["points"]:
        assert "positive_min_incremental_sharpe" in point["exclusion_reasons"]
        assert point["min_incremental_sharpe"] <= 0
    missing = [
        view
        for row in payload["metrics"]["standard_validation"]["parameter_mc"]["grid"]
        for view in (row["recent_3x"],)
        if view["metrics"]["excess_sharpe"] is None
    ]
    assert missing
    assert all(
        view["unknown_reasons"] == {
            "metrics.excess_sharpe": "missing_or_nonfinite"
        }
        for view in missing
    )
    assert len(payload["metrics"]["dispositions"]) == 8
    assert all(row["deleted"] is False for row in payload["metrics"]["dispositions"])
    assert payload["output_policy"] == {
        "active_version": None,
        "orders_generated": False,
        "paper_target_generated": False,
        "production_enabled": False,
    }
