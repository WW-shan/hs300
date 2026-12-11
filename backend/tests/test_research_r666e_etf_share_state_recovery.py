from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import research_r666e_etf_share_state_recovery as runner  # noqa: E402


@pytest.mark.skipif(
    not (ROOT / "data/backtest_runs/24ac4ccc15.json").is_file(),
    reason="requires local frozen R659A manifest absent from CI",
)
def test_frozen_roundtrip_binds_runner_helpers_and_full_recovery_chain() -> None:
    if not runner.PREREG_PATH.exists():
        pytest.skip("run after the supervisor freezes the reviewed R666E payload")
    binding = runner._verify_preregistration()
    payload = runner._preregistration_payload()
    assert binding["preregistration"].input_hashes == payload["input_hashes"]
    assert binding["preregistration"].parameters == payload["parameters"]
    assert binding["preregistration"].research_id == "R666E"
    assert binding["preregistration"].runner_sha256 == runner.base.sha256(
        Path(runner.__file__).resolve()
    )
    lineage = payload["parameters"]["recovery_lineage"]
    assert lineage["predecessor_research_id"] == "R666D"
    assert lineage["r666_r666c_recovery"]["predecessor_research_id"] == "R666C"
    assert lineage["r666_r666c_recovery"]["r666_r666b_recovery"][
        "predecessor_research_id"
    ] == "R666B"
    assert payload["parameters"]["new_formal_runs"] == 0


def test_date_serializing_preflight_reaches_typed_loader(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(runner, "_load_failed_attempt", lambda: {})
    monkeypatch.setattr(
        runner, "_verify_preregistration", lambda: {"preregistration_sha256": "a" * 64}
    )
    monkeypatch.setattr(runner.base, "_replay_baseline", lambda: {"curve": [], "benchmark": {}})
    monkeypatch.setattr(runner.base, "_daily_excess", lambda *args: ([], []))
    monkeypatch.setattr(
        runner,
        "_load_macro",
        lambda dates: ([], {"persistence": {"last_observed_date": date(2026, 11, 5)}}),
    )
    monkeypatch.setattr(sys, "argv", [runner.__file__, "--preflight"])

    assert runner.main() == 0
    assert '"last_observed_date": "2026-11-05"' in capsys.readouterr().out


def test_predecessor_remains_unpublished_and_failed_before_statistics() -> None:
    attempt = runner._load_failed_attempt()
    assert attempt["impact"]["result_published"] is False
    assert attempt["impact"]["conditional_statistics_computed"] is False
    assert attempt["impact"]["readonly_replay_completed"] is True
    assert runner.base.verify_sidecar(runner.R666D_PREREG_PATH) == (
        runner.EXPECTED_R666D_PREREGISTRATION_SHA256
    )
