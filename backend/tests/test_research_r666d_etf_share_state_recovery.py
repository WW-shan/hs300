from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import research_r666d_etf_share_state_recovery as runner  # noqa: E402


@pytest.mark.skipif(
    not (ROOT / "data/backtest_runs/24ac4ccc15.json").is_file(),
    reason="requires local frozen R659A manifest absent from CI",
)
def test_frozen_roundtrip_retains_all_inputs_and_recovery_lineage() -> None:
    if not runner.PREREG_PATH.exists():
        pytest.skip("run after the supervisor freezes the reviewed R666D payload")
    binding = runner._verify_preregistration()
    payload = runner._preregistration_payload()
    assert binding["preregistration"].model_dump(mode="json")["input_hashes"] == (
        payload["input_hashes"]
    )
    assert binding["preregistration"].parameters == payload["parameters"]
    assert binding["preregistration"].research_id == "R666D"
    assert binding["preregistration"].runner_sha256 == runner.base.sha256(
        Path(runner.__file__).resolve()
    )
    assert payload["parameters"]["recovery_lineage"]["predecessor_research_id"] == "R666C"
    assert payload["parameters"]["recovery_lineage"]["r666_r666b_recovery"][
        "predecessor_research_id"
    ] == "R666B"
    assert payload["parameters"]["new_formal_runs"] == 0


@pytest.mark.skipif(
    not (ROOT / "data/backtest_runs/24ac4ccc15.json").is_file(),
    reason="requires local frozen R659A manifest absent from CI",
)
def test_changed_input_binding_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    if not runner.PREREG_PATH.exists():
        pytest.skip("run after the supervisor freezes the reviewed R666D payload")
    payload = runner._preregistration_payload()
    payload["input_hashes"]["fixture"] = "f" * 64
    monkeypatch.setattr(runner, "_preregistration_payload", lambda: payload)
    with pytest.raises(RuntimeError, match="input binding changed"):
        runner._verify_preregistration()


@pytest.mark.skipif(
    not (ROOT / "data/backtest_runs/24ac4ccc15.json").is_file(),
    reason="requires local frozen R659A manifest absent from CI",
)
def test_changed_helper_binding_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    if not runner.PREREG_PATH.exists():
        pytest.skip("run after the supervisor freezes the reviewed R666D payload")
    payload = runner._preregistration_payload()
    path = next(iter(payload["parameters"]["bound_research_helpers"]))
    payload["parameters"]["bound_research_helpers"][path]["sha256"] = "e" * 64
    monkeypatch.setattr(runner, "_preregistration_payload", lambda: payload)
    with pytest.raises(RuntimeError, match="frozen parameter changed"):
        runner._verify_preregistration()


def test_preflight_uses_typed_loader_before_any_statistics(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runner, "_load_failed_attempt", lambda: {})
    monkeypatch.setattr(
        runner, "_verify_preregistration", lambda: {"preregistration_sha256": "a" * 64}
    )
    monkeypatch.setattr(runner.base, "_replay_baseline", lambda: {"curve": [], "benchmark": {}})
    monkeypatch.setattr(runner.base, "_daily_excess", lambda *args: ([], []))
    monkeypatch.setattr(runner, "_load_macro", lambda dates: ([], {"checked": True}))
    monkeypatch.setattr(sys, "argv", [runner.__file__, "--preflight"])

    assert runner.main() == 0


def test_frozen_r666c_failure_is_not_replaced() -> None:
    attempt = runner._load_failed_attempt()
    assert attempt["impact"]["result_published"] is False
    assert attempt["impact"]["conditional_statistics_computed"] is False
    assert runner.base.verify_sidecar(runner.R666C_PREREG_PATH) == (
        runner.EXPECTED_R666C_PREREGISTRATION_SHA256
    )
    assert json.loads(runner.R666C_ATTEMPT_PATH.read_text(encoding="utf-8")) == attempt
