from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import research_r666b_etf_share_state_recovery as runner  # noqa: E402


def test_replay_uses_r665_namespace_and_stops_before_statistics(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    replay = {"curve": [{"sentinel": True}], "benchmark": {}, "new_formal_runs": 0}
    monkeypatch.setattr(runner.base, "_replay_baseline", lambda: replay)
    monkeypatch.setattr(runner.base, "_daily_excess", lambda *args: ([], []))
    monkeypatch.setattr(
        runner,
        "_load_macro",
        lambda dates: ([{"etf_share": 0.12}], {"sentinel": True}),
    )
    monkeypatch.setattr(
        runner,
        "_verify_preregistration",
        lambda: {"preregistration_sha256": "a" * 64},
    )

    def stop(*args, **kwargs):
        raise RuntimeError("stop_before_statistics")

    monkeypatch.setattr(runner.base, "evaluate_condition", stop)
    with pytest.raises(RuntimeError, match="stop_before_statistics"):
        runner.run_and_publish()


def test_preflight_routes_replay_and_excess_through_r665(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runner, "_load_failed_attempt", lambda: {})
    monkeypatch.setattr(
        runner,
        "_verify_preregistration",
        lambda: {"preregistration_sha256": "a" * 64},
    )
    monkeypatch.setattr(runner.base, "_replay_baseline", lambda: {"curve": [], "benchmark": {}})
    monkeypatch.setattr(runner.base, "_daily_excess", lambda *args: ([], []))
    monkeypatch.setattr(sys, "argv", [runner.__file__, "--preflight"])
    assert runner.main() == 0


@pytest.mark.skipif(
    not (ROOT / "data/backtest_runs/24ac4ccc15.json").is_file(),
    reason="requires local frozen R659A manifest absent from CI",
)
def test_recovery_binds_both_predecessor_failures_without_new_outputs() -> None:
    payload = runner._preregistration_payload()
    lineage = payload["parameters"]["recovery_lineage"]
    frozen = json.loads(runner.R666A_PREREG_PATH.read_text(encoding="utf-8"))
    assert lineage["predecessor_research_id"] == "R666A"
    assert lineage["conditional_statistics_computed_by_predecessor"] is False
    assert lineage["readonly_replay_completed_by_predecessor"] is False
    assert lineage["correction"] == "resolve inherited replay and statistics entry points through the frozen R665 namespace"
    assert lineage["new_formal_runs"] == 0
    assert lineage["original_r666_recovery"] == frozen["parameters"]["recovery_lineage"]
    assert payload["parameters"]["new_formal_runs"] == 0
    assert payload["output_policy"]["active_version"] is None


@pytest.mark.skipif(
    not (ROOT / "data/backtest_runs/24ac4ccc15.json").is_file(),
    reason="requires local frozen R659A manifest absent from CI",
)
def test_recovery_preserves_frozen_design_inputs_and_helper_bytes() -> None:
    payload = runner._preregistration_payload()
    frozen = json.loads(runner.R666A_PREREG_PATH.read_text(encoding="utf-8"))
    for name, value in frozen["parameters"].items():
        if name not in {"bound_research_helpers", "recovery_lineage"}:
            assert payload["parameters"][name] == value
    for key, value in frozen["input_hashes"].items():
        assert payload["input_hashes"][key] == value
    assert payload["sample"] == frozen["sample"]
    assert payload["execution"] == frozen["execution"]
    assert payload["gates"] == frozen["gates"]
    assert payload["falsification_checks"] == frozen["falsification_checks"]
    helpers = payload["parameters"]["bound_research_helpers"]
    assert all(binding["owner_research_id"] == "R666B" for binding in helpers.values())
    for path, binding in frozen["parameters"]["bound_research_helpers"].items():
        assert helpers[path]["sha256"] == binding["sha256"]
        assert helpers[path]["role"] == binding["role"]


def test_no_r666b_results_created_during_design_tests() -> None:
    # The supervisor freezes only after the recovery implementation is ready.
    assert not runner.RESULT_PATH.exists()
    assert not runner.MARKDOWN_PATH.exists()
