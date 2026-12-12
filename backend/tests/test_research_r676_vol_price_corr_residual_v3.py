from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

PATH = ROOT / "scripts/research_r676_vol_price_corr_residual_v3.py"


def _load_runner() -> Any:
    spec = importlib.util.spec_from_file_location("research_r676_v3_runner_test", PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


runner = _load_runner()


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _fake_base_payload() -> dict[str, Any]:
    return {
        "research_id": "R676",
        "research_type": "diagnostic_simulation",
        "runner": "scripts/research_r676_vol_price_corr_residual.py",
        "runner_sha256": "0" * 64,
        "created_at": "2026-12-13T00:00:00+08:00",
        "input_hashes": {
            "r676_runner_sha256": "1" * 64,
            "r676_test_sha256": "2" * 64,
            "r661a_result_sha256": "3" * 64,
        },
        "parameters": {
            "research_id": "R676",
            "bound_research_helpers": {
                "scripts/research_r676_vol_price_corr_residual.py": {
                    "owner_research_id": "R676V3",
                    "sha256": _sha(runner.FAILED_R676_RUNNER),
                },
                "backend/tests/test_research_r676_vol_price_corr_residual.py": {
                    "owner_research_id": "R676V3",
                    "sha256": "4" * 64,
                },
            },
        },
        "gates": {"selection_scope": "train_only"},
        "falsification_checks": ["base check"],
    }


def test_v3_paths_and_identity_are_separate_from_frozen_v2() -> None:
    assert runner.RESEARCH_ID == "R676V3"
    assert runner.RESEARCH_TYPE == "diagnostic_simulation"
    assert runner.RUNNER == "scripts/research_r676_vol_price_corr_residual_v3.py"
    assert runner.RESEARCH_PREREGISTRATION == (
        "data/factor_research/research/r676_vol_price_corr_residual_preregistration_v3.json"
    )
    assert runner.RESULT_PATH.name == "r676_vol_price_corr_residual_v3_result.json"
    assert runner.MARKDOWN_PATH.name == "r676_vol_price_corr_residual_v3_result.md"
    assert runner.ATTEMPT_PATH.name == "r676_vol_price_corr_residual_v3_attempt.json"
    assert runner.TEST_PATH.name == "test_research_r676_vol_price_corr_residual_v3.py"
    assert runner.v2.__file__ == str(Path(runner.__file__).resolve())


def test_cost_view_runtime_adapter_is_patched_to_existing_shared_helper() -> None:
    assert runner.v2.base.runtime_base._cost_view is runner.v2.base.shared._cost_view
    assert runner.v2.base.runtime_base._cost_view.__name__ == "_cost_view"


def test_recovery_binding_covers_both_runtime_failures_and_v2_v3_identity() -> None:
    binding = runner.recovery_binding(ROOT)
    assert binding["scope"] == ("runtime_recursion_and_cost_view_only_no_experiment_change")
    assert binding["parameters_windows_weights_unchanged"] is True
    assert binding["failed_r676_recursion_attempt_sha256"] == runner.verify_sidecar(
        runner.FAILED_R676_ATTEMPT
    )
    assert binding["failed_r676v2_cost_view_attempt_sha256"] == runner.verify_sidecar(
        runner.FAILED_R676V2_ATTEMPT
    )
    assert binding["r676v2_preregistration_sha256"] == runner.verify_sidecar(
        runner.FAILED_R676V2_PREREGISTRATION
    )
    assert binding["r676v2_runner_sha256"] == _sha(runner.FAILED_R676V2_RUNNER)
    assert binding["r676v2_test_sha256"] == _sha(runner.FAILED_R676V2_TEST)
    assert binding["v3_runner_sha256"] == _sha(Path(runner.__file__))
    assert binding["v3_test_sha256"] == _sha(runner.TEST_PATH)


def test_v3_formal_run_calls_nonrecursive_function_once_and_rewrites_label(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[Any, Any, Any]] = []

    def fake_formal_run(binding: Any, row: Any, prepared: Any) -> dict[str, Any]:
        calls.append((binding, row, prepared))
        return {"label": "r675_old_label", "source": "R675 old source"}

    monkeypatch.setattr(runner.v2.base.runner, "_formal_run", fake_formal_run)
    binding = {"root": runner.ROOT}
    row = {"variant": runner.v2.base.CANDIDATE_VARIANT, "window": "full", "cost": "2x"}
    prepared = {"prepared_signature": "sig"}
    run = runner._formal_run(binding, row, prepared)
    assert calls == [(binding, row, prepared)]
    assert run["label"] == ("r676_v3_vol_price_corr_20d_rank_core_residual_w0p05_full_2x")
    assert run["source"].startswith("R676V3 recovered candidate formal")


def test_preregistration_payload_overrides_v3_hashes_and_recovery_binding(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_payload = _fake_base_payload()
    monkeypatch.setattr(
        runner,
        "_BASE_PREREGISTRATION_PAYLOAD",
        lambda root: copy.deepcopy(fake_payload),
    )
    monkeypatch.setattr(
        runner.v2.base.runner.ResearchPreregistration,
        "model_validate",
        lambda payload: SimpleNamespace(model_dump=lambda mode: payload),
    )
    payload = runner._preregistration_payload(ROOT)
    recovery = runner.recovery_binding(ROOT)
    v3_sha = _sha(Path(runner.__file__))
    v3_test_sha = _sha(runner.TEST_PATH)
    assert payload["research_id"] == runner.RESEARCH_ID
    assert payload["runner"] == runner.RUNNER
    assert payload["runner_sha256"] == v3_sha
    assert payload["input_hashes"]["r676_runner_sha256"] == v3_sha
    assert payload["input_hashes"]["r676_test_sha256"] == v3_test_sha
    assert payload["input_hashes"]["r676_v3_runner_sha256"] == v3_sha
    assert payload["input_hashes"]["r676_v3_test_sha256"] == v3_test_sha
    assert payload["input_hashes"]["r676_v2_runner_sha256"] == recovery["r676v2_runner_sha256"]
    assert payload["input_hashes"]["r676_v2_test_sha256"] == recovery["r676v2_test_sha256"]
    assert (
        payload["input_hashes"]["r676_v2_preregistration_sha256"]
        == recovery["r676v2_preregistration_sha256"]
    )
    assert (
        payload["input_hashes"]["r676_v2_cost_view_attempt_sha256"]
        == recovery["failed_r676v2_cost_view_attempt_sha256"]
    )
    assert (
        payload["input_hashes"]["r676_recursion_attempt_sha256"]
        == recovery["failed_r676_recursion_attempt_sha256"]
    )
    assert payload["parameters"]["research_id"] == runner.RESEARCH_ID
    assert payload["parameters"]["recovery_binding"] == recovery
    assert payload["parameters"]["recovery_binding_sha256"] == runner.canonical_sha256(recovery)
    helpers = payload["parameters"]["bound_research_helpers"]
    assert helpers[runner.RUNNER]["sha256"] == v3_sha
    assert (
        helpers["backend/tests/test_research_r676_vol_price_corr_residual_v3.py"]["sha256"]
        == v3_test_sha
    )
    assert (
        helpers["scripts/research_r676_vol_price_corr_residual_v2.py"]["sha256"]
        == recovery["r676v2_runner_sha256"]
    )
    assert (
        helpers["backend/tests/test_research_r676_vol_price_corr_residual_v2.py"]["sha256"]
        == recovery["r676v2_test_sha256"]
    )
    assert helpers["backend/tests/test_research_r676_vol_price_corr_residual.py"]["sha256"] == _sha(
        runner.FROZEN_R676_TEST
    )
    assert payload["gates"]["recovery_binding"] == recovery
    assert payload["gates"]["recovery_scope"] == (
        "runtime_recursion_and_cost_view_only_no_experiment_change"
    )
    assert runner.V3_RECOVERY_FALSIFICATION in payload["falsification_checks"]


def test_verify_binding_uses_v3_runner_hash(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    prereg_path = tmp_path / "prereg.json"
    prereg_path.write_text("{}", encoding="utf-8")
    expected = {
        "input_hashes": {},
        "parameters": {},
        "sample": {},
        "execution": {},
        "gates": {},
        "falsification_checks": [],
    }

    class Frozen:
        def __init__(self, runner_sha256: str) -> None:
            self.runner_sha256 = runner_sha256

        def model_dump(self, mode: str) -> dict[str, Any]:
            assert mode == "json"
            return expected

    monkeypatch.setattr(runner, "PREREG_PATH", prereg_path)
    monkeypatch.setattr(runner, "verify_sidecar", lambda path: "a" * 64)
    monkeypatch.setattr(runner, "_preregistration_payload", lambda root: expected)
    monkeypatch.setattr(
        runner.v2.base.runner.ResearchPreregistration,
        "model_validate",
        lambda payload: Frozen(_sha(Path(runner.__file__))),
    )
    monkeypatch.setattr(
        runner.v2.base.runner.ResearchPreregistration,
        "model_validate_json",
        lambda raw: Frozen(_sha(Path(runner.__file__))),
    )
    result = runner._verify_binding(ROOT)
    assert result["preregistration_sha256"] == "a" * 64

    monkeypatch.setattr(
        runner.v2.base.runner.ResearchPreregistration,
        "model_validate_json",
        lambda raw: Frozen(_sha(runner.FAILED_R676V2_RUNNER)),
    )
    with pytest.raises(RuntimeError, match="R676V3 runner changed"):
        runner._verify_binding(ROOT)


def test_publisher_operation_and_markdown_title_are_v3(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    def fake_publish(*args: Any, **kwargs: Any) -> Any:
        captured.update(kwargs)
        return SimpleNamespace(
            result_path=runner.RESULT_PATH,
            result_sha256="a" * 64,
            markdown_path=runner.MARKDOWN_PATH,
            markdown_sha256="b" * 64,
            ledger_record_id="ledger-record",
        )

    monkeypatch.setattr(runner.v2.base.runner, "publish_research_artifacts", fake_publish)
    published = runner._publish_artifacts(
        data_dir=ROOT / "data",
        result=object(),
        markdown="# R676 K7 residual\n",
        attachments=[("parameter_path.png", b"PNG")],
    )
    assert published.ledger_record_id == "ledger-record"
    assert captured["operation"] == "r676_vol_price_corr_residual_v3_published"
    assert captured["preregistration_path"] == runner.PREREG_PATH
    assert captured["markdown"].startswith("# R676V3 ")
    with pytest.raises(RuntimeError, match="non-empty parameter artifacts"):
        runner._publish_artifacts(
            data_dir=ROOT / "data",
            result=object(),
            markdown="# R676 K7 residual\n",
            attachments=[],
        )


def test_design_check_preserves_frozen_bytes_and_creates_no_v3_data(
    capsys: pytest.CaptureFixture[str],
) -> None:
    frozen_paths = [
        runner.FAILED_R676_RUNNER,
        runner.FAILED_R676_PREREGISTRATION,
        runner.FAILED_R676_PREREGISTRATION.with_name(
            runner.FAILED_R676_PREREGISTRATION.name + ".sha256"
        ),
        runner.FAILED_R676_ATTEMPT,
        runner.FAILED_R676_ATTEMPT.with_name(runner.FAILED_R676_ATTEMPT.name + ".sha256"),
        runner.FAILED_R676V2_RUNNER,
        runner.FAILED_R676V2_PREREGISTRATION,
        runner.FAILED_R676V2_PREREGISTRATION.with_name(
            runner.FAILED_R676V2_PREREGISTRATION.name + ".sha256"
        ),
        runner.FAILED_R676V2_ATTEMPT,
        runner.FAILED_R676V2_ATTEMPT.with_name(runner.FAILED_R676V2_ATTEMPT.name + ".sha256"),
        runner.FAILED_R676V2_TEST,
    ]
    before = {path: _sha(path) for path in frozen_paths}
    v3_paths = [
        runner.PREREG_PATH,
        runner.RESULT_PATH,
        runner.MARKDOWN_PATH,
        runner.ATTEMPT_PATH,
    ]
    v3_before = {path: path.exists() for path in v3_paths}
    result = runner.main(["--design-check"])
    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert result == 0
    assert payload["research_id"] == runner.RESEARCH_ID
    assert payload["status"] == "design_only_no_portfolio_returns"
    assert payload["candidate"]["factor_id"] == "vol_price_corr_20d"
    assert payload["candidate"]["factor_mode"] == "rank-core-residual"
    assert payload["candidate_lineage"]["inherits_posthoc_state_label"] is False
    assert payload["runtime_cost_view"] == "_cost_view"
    assert payload["recovery_binding"]["v3_runner_sha256"] == _sha(Path(runner.__file__))
    assert {path: _sha(path) for path in frozen_paths} == before
    assert {path: path.exists() for path in v3_paths} == v3_before


def test_source_contains_only_the_two_runtime_recovery_patches() -> None:
    source = Path(runner.__file__).read_text(encoding="utf-8")
    assert "import research_r676_vol_price_corr_residual_v2 as v2" in source
    assert "v2.base.runtime_base._cost_view = v2.base.shared._cost_view" in source
    assert "v2.base.runner._formal_run" in source
    assert "r676_vol_price_corr_residual_v3_published" in source
    assert "--design-check" in source
    assert "--binding-check" in source
    assert "--freeze-preregistration" in source
    assert "--preflight" in source
    assert "--run" in source
