from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
SCRIPTS = ROOT / "scripts"
for directory in (BACKEND, SCRIPTS):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from app.factor_research.research_contract import _result_targets  # noqa: E402

PATH = ROOT / "scripts/research_r677a_turnover_z_recovery.py"
_SENTINEL = object()
runner: Any = None


def _load_runner() -> Any:
    name = f"_isolated_research_r677a_turnover_z_{uuid4().hex}"
    spec = importlib.util.spec_from_file_location(name, PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(autouse=True)
def isolate_r677a_runner(request: pytest.FixtureRequest):
    """Lazy-load R677A and restore every parent module/global it patches."""
    import research_r677_turnover_z_rank_residual as r677

    base = r677.V4_BASE
    private_runner = base.runner
    runtime = base.runtime_base
    r677_snapshot = dict(r677.__dict__)
    base_snapshot = dict(base.__dict__)
    private_runner_snapshot = dict(private_runner.__dict__)
    runtime_snapshot = {
        name: runtime.__dict__.get(name, _SENTINEL)
        for name in ("_cost_view", "_build_parameter_validation_artifacts")
    }
    module = _load_runner()
    request.module.runner = module
    try:
        yield module
    finally:
        private_runner.__dict__.clear()
        private_runner.__dict__.update(private_runner_snapshot)
        base.__dict__.clear()
        base.__dict__.update(base_snapshot)
        r677.__dict__.clear()
        r677.__dict__.update(r677_snapshot)
        for name, value in runtime_snapshot.items():
            if value is _SENTINEL:
                runtime.__dict__.pop(name, None)
            else:
                setattr(runtime, name, value)
        sys.modules.pop(module.__name__, None)


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _fake_r677_payload() -> dict[str, Any]:
    return {
        "research_id": "R677",
        "research_type": "diagnostic_simulation",
        "runner": "scripts/research_r677_turnover_z_rank_residual.py",
        "runner_sha256": "0" * 64,
        "created_at": "2026-12-13T00:00:00+08:00",
        "input_hashes": {
            "r677_runner_sha256": "1" * 64,
            "r677_test_sha256": "2" * 64,
            "r677_spec_sha256": "3" * 64,
            "r677_plan_sha256": "4" * 64,
            "r661a_result_sha256": "5" * 64,
        },
        "parameters": {
            "research_id": "R677",
            "portfolio_binding_required": True,
            "bound_research_helpers": {
                "scripts/research_r676_vol_price_corr_residual.py": {"sha256": "6" * 64},
                "scripts/research_r677_turnover_z_rank_residual.py": {"sha256": "7" * 64},
                "backend/tests/test_research_r677_turnover_z_rank_residual.py": {
                    "sha256": "8" * 64
                },
                "scripts/research_r675_vwap_bias_reverse.py": {"sha256": "9" * 64},
            },
            "prior_negative_binding": {"r676v5_result_sha256": "a" * 64},
        },
        "gates": {"selection_scope": "train_only"},
        "falsification_checks": ["base check"],
    }


def test_paths_identity_and_contract_valid_prereg_suffix() -> None:
    assert runner.RESEARCH_ID == "R677A"
    assert runner.RUNNER == "scripts/research_r677a_turnover_z_recovery.py"
    assert runner.RESEARCH_PREREGISTRATION == (
        "data/factor_research/research/r677a_turnover_z_preregistration.json"
    )
    assert runner.PREREG_PATH.name.endswith("_preregistration.json")
    assert runner.RESULT_PATH.name == "r677a_turnover_z_result.json"
    assert runner.MARKDOWN_PATH.name == "r677a_turnover_z_result.md"
    assert runner.ATTEMPT_PATH.name == "r677a_turnover_z_attempt.json"
    assert runner.TEST_PATH.name == "test_research_r677a_turnover_z_recovery.py"
    result_path, markdown_path = _result_targets(runner.PREREG_PATH)
    assert result_path == runner.RESULT_PATH
    assert markdown_path == runner.MARKDOWN_PATH


def test_prepare_candidate_bindings_adapter_is_patched_to_private_runner() -> None:
    assert runner.V4_BASE.prepare_candidate_bindings is (
        runner.V4_BASE.runner.prepare_candidate_bindings
    )
    assert callable(runner.V4_BASE.prepare_candidate_bindings)
    assert callable(runner.V4_BASE._load_candidate_prepared)
    assert callable(runner.V4_BASE._residual_preflight_checks)
    assert callable(runner.V4_BASE.recovery._replay_one)
    assert callable(runner.V4_BASE.runner.validation_confirmation)
    assert callable(runner.V4_BASE.runner.aggregate_fold_point)
    assert callable(runner.V4_BASE.runner.performance_analysis)
    assert callable(runner.V4_BASE.runner.result_conclusion)


def test_recovery_binding_captures_failed_preflight_without_formal_result() -> None:
    binding = runner.recovery_binding(ROOT)
    assert binding["scope"] == (
        "preflight_prepare_candidate_bindings_adapter_only_no_experiment_change"
    )
    assert binding["failed_r677_preflight_attempt_sha256"] == runner.verify_sidecar(
        runner.FAILED_R677_PREFLIGHT_ATTEMPT
    )
    assert binding["failed_r677_preflight_attempt_status"] == (
        "attempt_1_failed_before_result_publication"
    )
    assert binding["failed_r677_preflight_formal_runs_created"] == 0
    assert binding["failed_r677_preflight_result_published"] is False
    assert binding["attempt_is_formal_result"] is False
    assert binding["r677_preregistration_sha256"] == runner.verify_sidecar(
        runner.FAILED_R677_PREREGISTRATION
    )
    assert binding["r677_runner_sha256"] == _sha(runner.FAILED_R677_RUNNER)
    assert binding["r677_test_sha256"] == _sha(runner.FAILED_R677_TEST)
    assert binding["r677a_runner_sha256"] == _sha(Path(runner.__file__))
    assert binding["r677a_test_sha256"] == _sha(runner.TEST_PATH)
    prior = binding["r676v5_prior_negative_binding"]
    assert prior["r676v5_result_sha256"] == runner.verify_sidecar(
        ROOT / "data/factor_research/research/r676_vol_price_corr_residual_v5_result.json"
    )


def test_v677a_formal_run_calls_nonrecursive_r677_once_and_rewrites_label(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[Any, Any, Any]] = []

    def fake_formal_run(binding: Any, row: Any, prepared: Any) -> dict[str, Any]:
        calls.append((binding, row, prepared))
        return {"label": "r677_old_label", "source": "R677 old source"}

    monkeypatch.setattr(runner.V4_BASE.runner, "_formal_run", fake_formal_run)
    binding = {"root": runner.ROOT}
    row = {
        "variant": runner.base.CANDIDATE_VARIANT,
        "window": "full",
        "cost": "2x",
    }
    prepared = {"prepared_signature": "sig"}
    run = runner._formal_run(binding, row, prepared)
    assert calls == [(binding, row, prepared)]
    assert run["label"] == ("r677a_turnover_z_60d_rank_core_residual_w0p05_full_2x")
    assert run["source"].startswith("R677A recovered candidate formal")


def test_preregistration_payload_binds_recovery_and_prior_negative(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_payload = _fake_r677_payload()
    monkeypatch.setattr(
        runner,
        "_R677_PREREGISTRATION_PAYLOAD",
        lambda root: copy.deepcopy(fake_payload),
    )
    monkeypatch.setattr(
        runner.V4_BASE.runner.ResearchPreregistration,
        "model_validate",
        lambda payload: SimpleNamespace(model_dump=lambda mode: payload),
    )
    payload = runner._preregistration_payload(ROOT)
    recovery = runner.recovery_binding(ROOT)
    runner_sha = _sha(Path(runner.__file__))
    test_sha = _sha(runner.TEST_PATH)
    assert payload["research_id"] == "R677A"
    assert payload["runner"] == runner.RUNNER
    assert payload["runner_sha256"] == runner_sha
    assert payload["input_hashes"]["r677_runner_sha256"] == runner_sha
    assert payload["input_hashes"]["r677_test_sha256"] == test_sha
    assert payload["input_hashes"]["r677a_runner_sha256"] == runner_sha
    assert payload["input_hashes"]["r677a_test_sha256"] == test_sha
    assert payload["input_hashes"]["r677_spec_sha256"] == _sha(runner.FAILED_R677_SPEC)
    assert payload["input_hashes"]["r677_plan_sha256"] == _sha(runner.FAILED_R677_PLAN)
    assert payload["parameters"]["research_id"] == "R677A"
    assert payload["parameters"]["recovery_binding"] == recovery
    assert payload["parameters"]["recovery_binding_sha256"] == runner.canonical_sha256(recovery)
    helpers = payload["parameters"]["bound_research_helpers"]
    assert helpers[runner.RUNNER]["sha256"] == runner_sha
    assert helpers["backend/tests/test_research_r677a_turnover_z_recovery.py"]["sha256"] == test_sha
    assert (
        helpers["scripts/research_r677_turnover_z_rank_residual.py"]["sha256"]
        == recovery["r677_runner_sha256"]
    )
    assert (
        helpers["backend/tests/test_research_r677_turnover_z_rank_residual.py"]["sha256"]
        == recovery["r677_test_sha256"]
    )
    assert payload["gates"]["recovery_binding"] == recovery
    assert payload["gates"]["recovery_scope"] == (
        "preflight_prepare_candidate_bindings_adapter_only_no_experiment_change"
    )
    assert payload["gates"]["r677_preflight_attempt_is_formal_result"] is False
    assert runner.R677A_RECOVERY_FALSIFICATION in payload["falsification_checks"]


def test_binding_summary_exposes_r677a_recovery_binding(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        runner,
        "_R677_BINDING_SUMMARY",
        lambda root: {
            "research_id": "R677",
            "research_type": "diagnostic_simulation",
            "candidate": {"factor_id": "turnover_z_60d"},
            "output_policy": {"active_version": None},
        },
    )
    summary = runner.binding_summary(ROOT)
    assert summary["research_id"] == "R677A"
    assert summary["recovery_binding"]["scope"] == (
        "preflight_prepare_candidate_bindings_adapter_only_no_experiment_change"
    )


def test_publisher_operation_and_markdown_title_are_r677a(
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

    monkeypatch.setattr(runner.V4_BASE.runner, "publish_research_artifacts", fake_publish)
    identity = runner.base._result_identity(
        {"runner_sha256": "c" * 64}, {"preregistration_sha256": "d" * 64}
    )
    assert identity["research_id"] == "R677A"
    assert identity["runner"] == runner.RUNNER
    published = runner._publish_artifacts(
        data_dir=ROOT / "data",
        result=object(),
        markdown="# R677 K7 turnover residual\n",
        attachments=[("r677_turnover_z_parameter_paths.png", b"PNG")],
    )
    assert published.ledger_record_id == "ledger-record"
    assert captured["operation"] == "r677a_turnover_z_published"
    assert captured["preregistration_path"] == runner.PREREG_PATH
    assert captured["markdown"].startswith("# R677A ")
    with pytest.raises(RuntimeError, match="non-empty parameter artifacts"):
        runner._publish_artifacts(
            data_dir=ROOT / "data",
            result=object(),
            markdown="# R677\n",
            attachments=[],
        )


def test_artifact_prefix_remains_r677(tmp_path: Path) -> None:
    parameter_mc = {
        "grid": [
            {
                "parameter": "control",
                "train": {"stats": {"annual_return": 0.10, "max_drawdown": -0.20}},
                "validation": {"stats": {"annual_return": 0.05}},
            },
            {
                "parameter": "candidate",
                "train": {"stats": {"annual_return": 0.12, "max_drawdown": None}},
                "validation": {"stats": {"annual_return": 0.06}},
            },
        ],
        "bootstrap": {},
        "selected": None,
    }
    manifest, attachments = runner.base._parameter_artifacts(parameter_mc, tmp_path)
    assert len(manifest) == 3
    assert len(attachments) == 3
    assert all(row["path"].startswith("r677_turnover_z_") for row in manifest)
    assert all(data.startswith(b"\x89PNG\r\n\x1a\n") for _name, data in attachments)


def test_design_check_preserves_r677_bytes_and_creates_no_r677a_data(
    capsys: pytest.CaptureFixture[str],
) -> None:
    frozen_paths = [
        runner.FAILED_R677_RUNNER,
        runner.FAILED_R677_PREREGISTRATION,
        runner.FAILED_R677_PREREGISTRATION.with_name(
            runner.FAILED_R677_PREREGISTRATION.name + ".sha256"
        ),
        runner.FAILED_R677_PREFLIGHT_ATTEMPT,
        runner.FAILED_R677_PREFLIGHT_ATTEMPT.with_name(
            runner.FAILED_R677_PREFLIGHT_ATTEMPT.name + ".sha256"
        ),
        runner.FAILED_R677_TEST,
    ]
    before = {path: _sha(path) for path in frozen_paths}
    r677a_paths = [
        runner.PREREG_PATH,
        runner.RESULT_PATH,
        runner.MARKDOWN_PATH,
        runner.ATTEMPT_PATH,
    ]
    r677a_before = {path: path.exists() for path in r677a_paths}
    result = runner.main(["--design-check"])
    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert result == 0
    assert payload["research_id"] == "R677A"
    assert payload["candidate"]["factor_id"] == "turnover_z_60d"
    assert payload["factor"]["disposition"] == "weak_diagnostic"
    assert payload["factor"]["disposition_reason"] == "candidate_cap_reached"
    assert {path: _sha(path) for path in frozen_paths} == before
    assert {path: path.exists() for path in r677a_paths} == r677a_before


def test_recovery_does_not_reinterpret_r677_attempt_as_result() -> None:
    limits = " ".join(runner.known_limits())
    assert "preflight prepare_candidate_bindings adapter" in limits
    assert "created zero formal runs" in limits
    negative = runner.base._negative_knowledge()
    assert any("R676V5 vol_price_corr_20d is prior negative knowledge" in item for item in negative)
