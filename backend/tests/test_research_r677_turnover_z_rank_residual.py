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

PATH = ROOT / "scripts/research_r677_turnover_z_rank_residual.py"
_SENTINEL = object()
runner: Any = None


def _load_runner() -> Any:
    name = f"_isolated_research_r677_turnover_z_{uuid4().hex}"
    spec = importlib.util.spec_from_file_location(name, PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(autouse=True)
def isolate_r677_runner(request: pytest.FixtureRequest):
    """Load R677 per test and restore every parent module global it patches."""
    import research_r676_vol_price_corr_residual_v5 as v5

    base = v5.V4_BASE
    private_runner = base.runner
    runtime = base.runtime_base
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
        for name, value in runtime_snapshot.items():
            if value is _SENTINEL:
                runtime.__dict__.pop(name, None)
            else:
                setattr(runtime, name, value)
        sys.modules.pop(module.__name__, None)


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _point(**updates: Any) -> dict[str, Any]:
    point = {
        "variant": runner.CANDIDATE_VARIANT,
        "mean_incremental_excess_annual": 0.02,
        "compounded_incremental_return": 0.03,
        "mean_incremental_sharpe": 0.1,
        "min_incremental_sharpe": -0.8,
        "worst_fold_max_drawdown": -0.2,
    }
    point.update(updates)
    return point


def _fake_v5_payload() -> dict[str, Any]:
    return {
        "research_id": "R676V5",
        "research_type": "diagnostic_simulation",
        "runner": "scripts/research_r676_vol_price_corr_residual_v5.py",
        "runner_sha256": "0" * 64,
        "created_at": "2026-12-13T00:00:00+08:00",
        "input_hashes": {
            "r676_recursion_attempt_sha256": "1" * 64,
            "r676_v2_cost_view_attempt_sha256": "2" * 64,
            "r676_v3_prereg_filename_attempt_sha256": "3" * 64,
            "r676_v4_artifact_collision_attempt_sha256": "4" * 64,
            "r676_v5_runner_sha256": "5" * 64,
            "r676_runner_sha256": "6" * 64,
            "r661a_result_sha256": "7" * 64,
        },
        "parameters": {
            "research_id": "R676V5",
            "portfolio_binding_required": True,
            "bound_research_helpers": {
                "scripts/research_r676_vol_price_corr_residual.py": {"sha256": "8" * 64},
                "scripts/research_r676_vol_price_corr_residual_v2.py": {"sha256": "9" * 64},
                "scripts/research_r676_vol_price_corr_residual_v3.py": {"sha256": "a" * 64},
                "scripts/research_r676_vol_price_corr_residual_v4.py": {"sha256": "b" * 64},
                "scripts/research_r676_vol_price_corr_residual_v5.py": {"sha256": "c" * 64},
                "backend/tests/test_research_r676_vol_price_corr_residual.py": {"sha256": "d" * 64},
                "backend/tests/test_research_r676_vol_price_corr_residual_v5.py": {
                    "sha256": "e" * 64
                },
                "scripts/research_r675_vwap_bias_reverse.py": {"sha256": "f" * 64},
                "scripts/research_r672_scoring.py": {"sha256": "1" * 64},
            },
            "recovery_binding": {"scope": "old-recovery"},
            "recovery_binding_sha256": "2" * 64,
        },
        "gates": {
            "selection_scope": "train_only",
            "recovery_binding": {"scope": "old-recovery"},
            "recovery_binding_sha256": "3" * 64,
            "recovery_scope": "old-recovery",
        },
        "falsification_checks": ["old recovery check"],
    }


def test_paths_identity_and_contract_valid_prereg_suffix() -> None:
    assert runner.RESEARCH_ID == "R677"
    assert runner.RUNNER == "scripts/research_r677_turnover_z_rank_residual.py"
    assert runner.RESEARCH_PREREGISTRATION == (
        "data/factor_research/research/r677_turnover_z_preregistration.json"
    )
    assert runner.PREREG_PATH.name.endswith("_preregistration.json")
    assert runner.RESULT_PATH.name == "r677_turnover_z_result.json"
    assert runner.MARKDOWN_PATH.name == "r677_turnover_z_result.md"
    assert runner.ATTEMPT_PATH.name == "r677_turnover_z_attempt.json"
    assert runner.TEST_PATH.name == "test_research_r677_turnover_z_rank_residual.py"
    result_path, markdown_path = _result_targets(runner.PREREG_PATH)
    assert result_path == runner.RESULT_PATH
    assert markdown_path == runner.MARKDOWN_PATH


def test_candidate_and_private_runner_globals_are_r677_fields() -> None:
    spec = runner.candidate_spec()
    assert spec["factor_id"] == "turnover_z_60d"
    assert spec["factor_direction"] == "low"
    assert spec["factor_mode"] == "rank-core-residual"
    assert spec["candidate_weight"] == 0.05
    assert spec["score_field"] == runner.SCORE_FIELD
    assert spec["raw_variant"] is False
    assert spec["high_direction"] is False
    assert spec["weight_grid"] is False
    assert spec["vol_trend_blend"] is False
    assert spec["state_gate"] is False
    private = runner.V4_BASE.runner
    assert private.FACTOR_ID == runner.FACTOR_ID
    assert private.FACTOR_DIRECTION == runner.FACTOR_DIRECTION
    assert private.FACTOR_MODE == runner.FACTOR_MODE
    assert private.CANDIDATE_VARIANT == runner.CANDIDATE_VARIANT
    assert private.CANDIDATE_WEIGHT == runner.CANDIDATE_WEIGHT
    assert private.SCORE_FIELD == runner.SCORE_FIELD
    assert private.RAW_RANK_FIELD == runner.RESIDUAL_RANK_FIELD
    assert runner.V4_BASE.RAW_RANK_FIELD == runner.RAW_RANK_FIELD


def test_candidate_factor_binding_is_weak_diagnostic_not_state_candidate() -> None:
    factor = runner.candidate_factor_binding(ROOT)
    assert factor["factor_id"] == "turnover_z_60d"
    assert factor["definition_fingerprint"] == runner.EXPECTED_FACTOR_DEFINITION
    assert factor["coverage_full"] == pytest.approx(1.0)
    assert factor["train_partial_nw_t"] == pytest.approx(1.110875)
    assert factor["full_partial_nw_t"] == pytest.approx(2.089234)
    assert factor["validation_partial_nw_t"] == pytest.approx(1.205985)
    assert factor["recent_partial_nw_t"] == pytest.approx(1.412696)
    assert factor["source_disposition"] == "weak_diagnostic"
    assert factor["source_disposition_reason"] == "candidate_cap_reached"
    assert factor["source_candidate_eligible"] is True
    assert factor["source_state_alpha_status"] is None
    assert factor["same_axis_peer"] is None
    assert factor["is_state_candidate"] is False
    assert factor["related_tested_factor"] == "vol_trend_5_60"
    assert factor["related_historical_correlation"] == pytest.approx(0.663606)
    assert factor["independent_confirmation_sample"] is False


def test_run_plan_is_twelve_new_plus_twelve_control_replays() -> None:
    plan = runner.run_plan()
    assert plan["counts"] == {
        "new": 12,
        "reuse": 12,
        "total": 24,
        "per_variant": {runner.CONTROL_VARIANT: 12, runner.CANDIDATE_VARIANT: 12},
    }
    assert all(row["variant"] == runner.CANDIDATE_VARIANT for row in plan["new_runs"])
    assert all(row["variant"] == runner.CONTROL_VARIANT for row in plan["reuse_runs"])
    assert {row["window"] for row in plan["new_runs"] if row["cost"] == "5x"} == {"full"}


def test_parameter_artifacts_use_r677_prefix_and_return_three_pngs(tmp_path: Path) -> None:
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
    manifest, attachments = runner._parameter_artifacts(parameter_mc, tmp_path)
    assert len(manifest) == 3
    assert len(attachments) == 3
    assert all(row["path"].startswith("r677_turnover_z_") for row in manifest)
    assert not any(row["path"].startswith(("r673_", "r676_")) for row in manifest)
    assert all(data.startswith(b"\x89PNG\r\n\x1a\n") for _name, data in attachments)


def test_selection_requires_two_positive_train_returns_and_ignores_risk() -> None:
    assert runner.select_candidate_increment(_point())["selected_variant"] == (
        runner.CANDIDATE_VARIANT
    )
    risk_missing = runner.select_candidate_increment(_point(mean_incremental_sharpe=None))
    assert risk_missing["selected_variant"] == runner.CANDIDATE_VARIANT
    assert "mean_incremental_sharpe" in risk_missing["risk_unknowns"]
    assert (
        runner.select_candidate_increment(_point(mean_incremental_excess_annual=-0.01))[
            "selected_variant"
        ]
        is None
    )
    assert (
        runner.select_candidate_increment(_point(compounded_incremental_return=-0.01))[
            "selected_variant"
        ]
        is None
    )
    assert risk_missing["selection_uses_validation"] is False
    assert risk_missing["selection_uses_recent"] is False


def test_no_winner_does_not_enter_validation_confirmation() -> None:
    selection = runner.select_candidate_increment(_point(mean_incremental_excess_annual=-0.01))
    validation = runner.V4_BASE.runner.validation_confirmation(selection, {})
    assert selection["selected_variant"] is None
    assert validation["status"] == "not_run"
    assert validation["not_run_as_confirmation"] is True
    assert selection["selection_uses_validation"] is False
    assert selection["selection_uses_recent"] is False


def test_preregistration_payload_binds_prior_negative_not_v5_recovery(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_payload = _fake_v5_payload()
    monkeypatch.setattr(runner, "V5_BASE_PAYLOAD", lambda root: copy.deepcopy(fake_payload))
    monkeypatch.setattr(
        runner.V4_BASE.runner.ResearchPreregistration,
        "model_validate",
        lambda payload: SimpleNamespace(model_dump=lambda mode: payload),
    )
    payload = runner._preregistration_payload(ROOT)
    prior = runner.prior_negative_binding(ROOT)
    assert payload["research_id"] == "R677"
    assert payload["runner"] == runner.RUNNER
    assert payload["runner_sha256"] == _sha(Path(runner.__file__))
    assert payload["input_hashes"]["r677_runner_sha256"] == _sha(Path(runner.__file__))
    assert payload["input_hashes"]["r677_test_sha256"] == _sha(runner.TEST_PATH)
    assert payload["input_hashes"]["r677_spec_sha256"] == _sha(runner.SPEC_PATH)
    assert payload["input_hashes"]["r677_plan_sha256"] == _sha(runner.PLAN_PATH)
    assert not any(
        key.startswith(("r676_", "r676_v2_", "r676_v3_", "r676_v4_", "r676_v5_"))
        for key in payload["input_hashes"]
    )
    assert "recovery_binding" not in payload["parameters"]
    assert "recovery_binding_sha256" not in payload["parameters"]
    assert payload["parameters"]["prior_negative_binding"] == prior
    assert payload["parameters"]["prior_negative_binding_sha256"] == runner.canonical_sha256(prior)
    assert payload["gates"]["prior_negative_binding"] == prior
    assert "recovery_binding" not in payload["gates"]
    assert "recovery_scope" not in payload["gates"]
    helpers = payload["parameters"]["bound_research_helpers"]
    assert runner.RUNNER in helpers
    assert "scripts/research_r676_vol_price_corr_residual.py" in helpers
    assert not any(
        "_v2.py" in key or "_v3.py" in key or "_v4.py" in key or "_v5.py" in key for key in helpers
    )
    assert not any("test_research_r676_vol_price_corr_residual_v" in key for key in helpers)
    assert any("R676V5 prior negative" in item for item in payload["falsification_checks"])


def test_publisher_and_result_identity_are_r677(monkeypatch: pytest.MonkeyPatch) -> None:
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
    identity = runner._result_identity(
        {"runner_sha256": "c" * 64}, {"preregistration_sha256": "d" * 64}
    )
    assert identity["research_id"] == "R677"
    assert identity["runner"] == runner.RUNNER
    published = runner._publish_artifacts(
        data_dir=ROOT / "data",
        result=object(),
        markdown="# R676V5 K7 residual\n",
        attachments=[("r677_turnover_z_parameter_paths.png", b"PNG")],
    )
    assert published.ledger_record_id == "ledger-record"
    assert captured["operation"] == "r677_turnover_z_published"
    assert captured["preregistration_path"] == runner.PREREG_PATH
    assert captured["markdown"].startswith("# R677 ")
    with pytest.raises(RuntimeError, match="non-empty parameter artifacts"):
        runner._publish_artifacts(
            data_dir=ROOT / "data",
            result=object(),
            markdown="# R677\n",
            attachments=[],
        )


def test_no_active_network_or_schedule_and_weak_lineage_limits() -> None:
    design = runner.scientific_design()
    assert design["data_policy"]["active_version"] is None
    assert design["data_policy"]["network"] is False
    assert design["data_policy"]["schedule"] is False
    assert design["data_policy"]["local_only"] is True
    assert design["candidate_lineage"]["is_state_candidate"] is False
    assert design["candidate_lineage"]["related_historical_correlation"] == pytest.approx(0.663606)
    limits = " ".join(runner.known_limits())
    assert "weak_diagnostic" in limits
    assert "candidate_cap_reached" in limits
    assert "not a state candidate" in limits
    assert "0.663606" in limits
    assert "No active version" in limits


def test_design_check_preserves_frozen_bytes_and_creates_no_r677_data(
    capsys: pytest.CaptureFixture[str],
) -> None:
    frozen_paths = [
        runner.V4_BASE.runner.ROOT / "scripts/research_r676_vol_price_corr_residual_v5.py",
        runner.V4_BASE.runner.ROOT
        / "data/factor_research/research/r676_vol_price_corr_residual_v5_preregistration.json",
        runner.V4_BASE.runner.ROOT
        / "data/factor_research/research/r676_vol_price_corr_residual_v5_result.json",
        runner.V4_BASE.runner.ROOT / "scripts/research_r676_vol_price_corr_residual.py",
        runner.V4_BASE.runner.ROOT
        / "data/factor_research/research/r676_vol_price_corr_residual_preregistration.json",
        runner.V4_BASE.runner.ROOT
        / "data/factor_research/research/r676_vol_price_corr_residual_attempt.json",
    ]
    before = {path: _sha(path) for path in frozen_paths}
    r677_paths = [runner.PREREG_PATH, runner.RESULT_PATH, runner.MARKDOWN_PATH, runner.ATTEMPT_PATH]
    r677_before = {path: path.exists() for path in r677_paths}
    result = runner.main(["--design-check"])
    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert result == 0
    assert payload["research_id"] == "R677"
    assert payload["candidate"]["factor_id"] == "turnover_z_60d"
    assert payload["candidate_lineage"]["is_state_candidate"] is False
    assert payload["factor"]["disposition"] == "weak_diagnostic"
    assert payload["factor"]["disposition_reason"] == "candidate_cap_reached"
    assert payload["prior_negative_binding"]["r676v5_result_conclusion"] == "diagnostic_only"
    assert {path: _sha(path) for path in frozen_paths} == before
    assert {path: path.exists() for path in r677_paths} == r677_before
