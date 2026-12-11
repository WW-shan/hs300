from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import research_r666f_etf_share_state_recovery as runner  # noqa: E402


@pytest.mark.skipif(
    not (ROOT / "data/backtest_runs/24ac4ccc15.json").is_file(),
    reason="requires local frozen R659A manifest absent from CI",
)
def test_result_assembly_reaches_manifest_before_publication(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runner, "_verify_preregistration", lambda: {
        "preregistration_sha256": "a" * 64,
        "preregistration": runner.base.ResearchPreregistration.model_validate(
            runner._preregistration_payload()
        ),
    })
    monkeypatch.setattr(runner.base, "_replay_baseline", lambda: {"curve": [], "benchmark": {}})
    monkeypatch.setattr(runner.base, "_daily_excess", lambda *args: ([], []))
    monkeypatch.setattr(runner, "_load_macro", lambda dates: ([], {"checked": True}))

    def statistics(*args, **kwargs):
        raise RuntimeError("stop_before_statistics")

    monkeypatch.setattr(runner.base, "evaluate_condition", statistics)
    with pytest.raises(RuntimeError, match="stop_before_statistics"):
        runner.run_and_publish()


@pytest.mark.skipif(
    not (ROOT / "data/backtest_runs/24ac4ccc15.json").is_file(),
    reason="requires local frozen R659A manifest absent from CI",
)
def test_frozen_payload_binds_all_recovery_and_preserves_design() -> None:
    payload = runner._preregistration_payload()
    lineage = payload["parameters"]["recovery_lineage"]
    assert lineage["predecessor_research_id"] == "R666E"
    assert lineage["r666_r666d_recovery"]["predecessor_research_id"] == "R666D"
    assert lineage["r666_r666d_recovery"]["r666_r666c_recovery"][
        "predecessor_research_id"
    ] == "R666C"
    assert payload["parameters"]["state"] == runner.r666.scientific_design()["state"]
    assert payload["parameters"]["labels"] == runner.r666.scientific_design()["labels"]
    assert payload["parameters"]["controls"] == runner.r666.scientific_design()["controls"]
    assert payload["parameters"]["new_formal_runs"] == 0
    assert payload["output_policy"]["active_version"] is None


@pytest.mark.skipif(
    not (ROOT / "data/backtest_runs/24ac4ccc15.json").is_file(),
    reason="requires local frozen R659A manifest absent from CI",
)
def test_frozen_roundtrip_and_predecessor_failure() -> None:
    if not runner.PREREG_PATH.exists():
        pytest.skip("run after supervisor freeze")
    binding = runner._verify_preregistration()
    payload = runner._preregistration_payload()
    assert binding["preregistration"].input_hashes == payload["input_hashes"]
    assert binding["preregistration"].parameters == payload["parameters"]
    attempt = runner._load_failed_attempt()
    assert attempt["impact"]["conditional_statistics_computed"] is True
    assert attempt["impact"]["result_envelope_constructed"] is False
    assert attempt["impact"]["result_published"] is False


def test_preflight_serializes_dates_and_source_manifest(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(runner, "_load_failed_attempt", lambda: {})
    monkeypatch.setattr(runner, "_verify_preregistration", lambda: {"preregistration_sha256": "a" * 64})
    monkeypatch.setattr(runner.base, "_replay_baseline", lambda: {"curve": [], "benchmark": {}})
    monkeypatch.setattr(runner.base, "_daily_excess", lambda *args: ([], []))
    monkeypatch.setattr(runner, "_load_macro", lambda dates: ([], {"last_observed_date": date(2026, 11, 5)}))
    monkeypatch.setattr(runner.base, "_manifest_record", lambda: {"run_id": "24ac4ccc15"})
    monkeypatch.setattr(sys, "argv", [runner.__file__, "--preflight"])
    assert runner.main() == 0
    output = capsys.readouterr().out
    assert '"last_observed_date": "2026-11-05"' in output
    assert '"run_id": "24ac4ccc15"' in output
