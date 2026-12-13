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

PATH = ROOT / "scripts/research_r679_cash_flow_stability_residual.py"
_SENTINEL = object()
runner: Any = None


def _load_runner() -> Any:
    name = f"_isolated_research_r679_cash_flow_stability_{uuid4().hex}"
    spec = importlib.util.spec_from_file_location(name, PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(autouse=True)
def isolate_r679_runner(request: pytest.FixtureRequest):
    """Lazy-load R679 and restore R676/R677/R677A parent module state."""
    import research_r676_vol_price_corr_residual_v5 as v5

    base = v5.V4_BASE
    private_runner = base.runner
    runtime = base.runtime_base
    parent_base_snapshot = dict(base.__dict__)
    parent_private_runner_snapshot = dict(private_runner.__dict__)
    parent_runtime_snapshot = {
        name: runtime.__dict__.get(name, _SENTINEL)
        for name in ("_cost_view", "_build_parameter_validation_artifacts")
    }
    parent_identity_snapshot = {
        name: base.__dict__.get(name)
        for name in ("RESEARCH_ID", "RUNNER", "FACTOR_ID", "FACTOR_DIRECTION", "SCORE_FIELD")
    }
    import research_r677_turnover_z_rank_residual as r677
    import research_r677a_turnover_z_recovery as r677a

    r677_snapshot = dict(r677.__dict__)
    r677a_snapshot = dict(r677a.__dict__)
    module = _load_runner()
    request.module.runner = module
    try:
        yield module
    finally:
        private_runner.__dict__.clear()
        private_runner.__dict__.update(parent_private_runner_snapshot)
        base.__dict__.clear()
        base.__dict__.update(parent_base_snapshot)
        r677.__dict__.clear()
        r677.__dict__.update(r677_snapshot)
        r677a.__dict__.clear()
        r677a.__dict__.update(r677a_snapshot)
        for name, value in parent_runtime_snapshot.items():
            if value is _SENTINEL:
                runtime.__dict__.pop(name, None)
            else:
                setattr(runtime, name, value)
        assert {
            name: base.__dict__.get(name) for name in parent_identity_snapshot
        } == parent_identity_snapshot
        sys.modules.pop(module.__name__, None)
        sys.modules.pop("research_r677_turnover_z_rank_residual", None)
        sys.modules.pop("research_r677a_turnover_z_recovery", None)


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


def _fake_r677a_payload() -> dict[str, Any]:
    return {
        "research_id": "R677A",
        "research_type": "diagnostic_simulation",
        "runner": "scripts/research_r677a_turnover_z_recovery.py",
        "runner_sha256": "0" * 64,
        "created_at": "2026-12-13T00:00:00+08:00",
        "input_hashes": {
            "r677_runner_sha256": "1" * 64,
            "r677a_runner_sha256": "2" * 64,
            "r677a_test_sha256": "3" * 64,
            "r677a_recovery_binding_sha256": "4" * 64,
            "r661a_result_sha256": "5" * 64,
        },
        "parameters": {
            "research_id": "R677A",
            "portfolio_binding_required": True,
            "bound_research_helpers": {
                "scripts/research_r676_vol_price_corr_residual.py": {"sha256": "6" * 64},
                "scripts/research_r677_turnover_z_rank_residual.py": {"sha256": "7" * 64},
                "scripts/research_r677a_turnover_z_recovery.py": {"sha256": "8" * 64},
                "backend/tests/test_research_r677a_turnover_z_recovery.py": {"sha256": "9" * 64},
                "scripts/research_r675_vwap_bias_reverse.py": {"sha256": "a" * 64},
            },
            "recovery_binding": {"scope": "old-r677a-recovery"},
            "recovery_binding_sha256": "b" * 64,
        },
        "gates": {
            "selection_scope": "train_only",
            "recovery_binding": {"scope": "old-r677a-recovery"},
            "recovery_binding_sha256": "c" * 64,
            "recovery_scope": "old-r677a-recovery",
            "r677_preflight_attempt_is_formal_result": False,
        },
        "falsification_checks": ["base check"],
    }


def _fake_loaded() -> dict[str, Any]:
    return {
        "candidate_binding": {"factor_id": runner.FACTOR_ID},
        "candidate_coverage": {"rank_core_residual": 0.999165},
        "residual_diagnostics_summary": {
            "algorithm": "daily_low_rank_on_rank_core_ols_then_high_rank",
            "control": "rank(core_score)",
            "status_counts": {"ok": 1093, "insufficient_cross_section": 807},
            "n_dates": 1900,
            "valid_dates": 1093,
        },
        "raw_residual_daily_rank_correlation": {
            "n_dates": 1093,
            "mean": 0.9910955467321436,
            "mean_abs": 0.9910955467321436,
            "max_abs": 1.0,
        },
    }


def test_paths_identity_and_contract_valid_prereg_suffix() -> None:
    assert runner.RESEARCH_ID == "R679"
    assert runner.RUNNER == "scripts/research_r679_cash_flow_stability_residual.py"
    assert runner.RESEARCH_PREREGISTRATION == (
        "data/factor_research/research/r679_cash_flow_stability_preregistration.json"
    )
    assert runner.PREREG_PATH.name.endswith("_preregistration.json")
    assert runner.RESULT_PATH.name == "r679_cash_flow_stability_result.json"
    assert runner.MARKDOWN_PATH.name == "r679_cash_flow_stability_result.md"
    assert runner.ATTEMPT_PATH.name == "r679_cash_flow_stability_attempt.json"
    assert runner.TEST_PATH.name == "test_research_r679_cash_flow_stability_residual.py"
    result_path, markdown_path = _result_targets(runner.PREREG_PATH)
    assert result_path == runner.RESULT_PATH
    assert markdown_path == runner.MARKDOWN_PATH


def test_candidate_fields_private_runner_and_adapter_routing_are_r679() -> None:
    spec = runner.candidate_spec()
    assert spec["factor_id"] == "ext_alt_hs300_cash_flow_stability_4q_low"
    assert spec["factor_direction"] == "high"
    assert spec["factor_mode"] == "rank-core-residual"
    assert spec["candidate_weight"] == 0.05
    assert spec["score_field"] == runner.SCORE_FIELD
    assert runner.SCORE_FIELD == ("r679_cash_flow_stability_4q_high_rank_core_residual_w0p05_score")
    assert runner.RAW_RANK_FIELD.startswith("_r679_cash_flow_stability_4q_high_raw_rank")
    assert runner.RESIDUAL_RAW_FIELD.startswith(
        "_r679_cash_flow_stability_4q_rank_core_residual_raw"
    )
    assert runner.RESIDUAL_RANK_FIELD.startswith(
        "_r679_cash_flow_stability_4q_rank_core_residual_rank"
    )
    assert runner.BASE_NUMERATOR_FIELD.startswith("_r679_")
    assert runner.BASE_DENOMINATOR_FIELD.startswith("_r679_")
    assert runner.BASE_SCORE_CHECK_FIELD.startswith("_r679_")
    assert spec["raw_variant"] is False
    assert spec["low_direction"] is False
    assert spec["weight_grid"] is False
    assert spec["blend"] is False
    assert spec["state_gate"] is False
    private = runner.V4_BASE.runner
    assert private.FACTOR_ID == runner.FACTOR_ID
    assert private.FACTOR_DIRECTION == "high"
    assert private.CANDIDATE_VARIANT == runner.CANDIDATE_VARIANT
    assert private.SCORE_FIELD == runner.SCORE_FIELD
    assert private.RAW_RANK_FIELD == runner.RESIDUAL_RANK_FIELD
    assert runner.V4_BASE.RAW_RANK_FIELD == runner.RAW_RANK_FIELD
    assert runner.V4_BASE.prepare_candidate_bindings is (
        runner.V4_BASE.runner.prepare_candidate_bindings
    )


def test_candidate_factor_binding_is_new_mechanism_not_state_inheritance() -> None:
    factor = runner.candidate_factor_binding(ROOT)
    assert factor["factor_id"] == runner.FACTOR_ID
    assert factor["direction"] == "high"
    assert factor["mode"] == "rank-core-residual"
    assert factor["weight"] == 0.05
    assert factor["definition_fingerprint"] == runner.EXPECTED_FACTOR_DEFINITION
    assert factor["coverage_full"] == pytest.approx(0.999165)
    assert factor["train_partial_nw_t"] == pytest.approx(1.631208)
    assert factor["full_partial_nw_t"] == pytest.approx(2.214401)
    assert factor["validation_partial_nw_t"] == pytest.approx(-0.512136)
    assert factor["recent_partial_nw_t"] == pytest.approx(3.147188)
    assert factor["baseline_signed_mean_corr"] == pytest.approx(0.122746)
    assert factor["pit_status"] == "declared"
    assert factor["future_data_status"] == "clear"
    assert factor["source_disposition"] == "state_candidate"
    assert factor["source_disposition_reason"] == (
        "train_positive_validation_or_recent_negative_posthoc_only"
    )
    assert factor["source_candidate_eligible"] is False
    assert factor["source_ineligibility_reason"] == ("same_axis_prior_component:uf_cash_quality")
    assert factor["source_state_alpha_status"] == "not_validated"
    assert factor["axis"] == {"axis": "cash_quality", "peer_to": "uf_cash_quality"}
    assert factor["same_axis_peer"] == "uf_cash_quality"
    assert factor["source_is_state_candidate"] is True
    assert factor["is_state_candidate"] is False
    assert factor["posthoc_state_label_inherited"] is False


def test_candidate_binding_records_source_ineligibility_without_claiming_eligibility() -> None:
    factor = runner.candidate_factor_binding(ROOT)
    assert factor["source_candidate_eligible"] is False
    assert factor["source_ineligibility_reason"] == ("same_axis_prior_component:uf_cash_quality")
    assert factor["candidate_lineage"]["r661a_candidate_eligible"] is False
    assert factor["candidate_lineage"]["r661a_ineligibility_reason"] == (
        "same_axis_prior_component:uf_cash_quality"
    )
    assert factor["candidate_lineage"]["r679_role"] == ("new_predeclared_mechanism_hypothesis")
    assert "eligible is True" not in json.dumps(factor, ensure_ascii=False)


def test_parent_module_state_is_patched_then_restored_by_fixture() -> None:
    import research_r676_vol_price_corr_residual_v5 as v5

    base = v5.V4_BASE
    assert base.RESEARCH_ID == runner.RESEARCH_ID
    assert base.RUNNER == runner.RUNNER
    assert base.FACTOR_ID == runner.FACTOR_ID
    assert base.FACTOR_DIRECTION == runner.FACTOR_DIRECTION
    assert base.SCORE_FIELD == runner.SCORE_FIELD
    # isolate_r679_runner snapshots and restores the parent modules in teardown.
    assert runner.V4_BASE is base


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
    assert {(row["window"], row["cost"]) for row in plan["new_runs"]} == {
        ("f1", "2x"),
        ("f2", "2x"),
        ("f3", "2x"),
        ("full", "2x"),
        ("full", "3x"),
        ("full", "5x"),
        ("train", "2x"),
        ("train", "3x"),
        ("validation", "2x"),
        ("validation", "3x"),
        ("recent", "2x"),
        ("recent", "3x"),
    }


def test_parameter_artifacts_use_r679_prefix_and_return_three_pngs(tmp_path: Path) -> None:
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
    assert all(row["path"].startswith("r679_cash_flow_stability_") for row in manifest)
    assert not any(row["path"].startswith(("r673_", "r676_", "r677_")) for row in manifest)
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


def test_preregistration_payload_binds_r679_prior_negative_without_recovery(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_payload = _fake_r677a_payload()
    monkeypatch.setattr(
        runner,
        "_R677A_PREREGISTRATION_PAYLOAD",
        lambda root: copy.deepcopy(fake_payload),
    )
    monkeypatch.setattr(runner, "_load_candidate_prepared", lambda root: _fake_loaded())
    monkeypatch.setattr(
        runner.V4_BASE.runner.ResearchPreregistration,
        "model_validate",
        lambda payload: SimpleNamespace(model_dump=lambda mode: payload),
    )
    payload = runner._preregistration_payload(ROOT)
    prior = runner.prior_negative_binding(ROOT)
    assert payload["research_id"] == "R679"
    assert payload["runner"] == runner.RUNNER
    assert payload["runner_sha256"] == _sha(Path(runner.__file__))
    assert payload["input_hashes"]["r679_runner_sha256"] == _sha(Path(runner.__file__))
    assert payload["input_hashes"]["r679_test_sha256"] == _sha(runner.TEST_PATH)
    assert payload["input_hashes"]["r679_spec_sha256"] == _sha(runner.SPEC_PATH)
    assert payload["input_hashes"]["r679_plan_sha256"] == _sha(runner.PLAN_PATH)
    assert not any(
        key.startswith(("r677_", "r677a_", "recovery")) for key in payload["input_hashes"]
    )
    assert "recovery_binding" not in payload["parameters"]
    assert "recovery_binding_sha256" not in payload["parameters"]
    assert payload["parameters"]["prior_negative_binding"] == prior
    assert payload["parameters"]["prior_negative_binding_sha256"] == runner.canonical_sha256(prior)
    assert payload["parameters"]["residual_binding"]["candidate_direction"] == "high"
    assert payload["parameters"]["residual_binding"]["event_sparse_window_threshold"] == 0.98
    assert payload["parameters"]["residual_binding"]["score_coverage_threshold"] == 1.0
    assert payload["parameters"]["candidate_lineage"]["r679_role"] == (
        "new_predeclared_mechanism_hypothesis"
    )
    assert payload["parameters"]["candidate_lineage"]["inherits_posthoc_state_label"] is False
    disclosure = payload["parameters"]["related_tested_factor_disclosure"]
    assert disclosure["same_axis_peer"] == "uf_cash_quality"
    assert disclosure["independent_confirmation_sample"] is False
    assert disclosure["source_candidate_eligible"] is False
    assert "recovery_binding" not in payload["gates"]
    assert "recovery_scope" not in payload["gates"]
    assert "r677_preflight_attempt_is_formal_result" not in payload["gates"]
    helpers = payload["parameters"]["bound_research_helpers"]
    assert runner.RUNNER in helpers
    assert not any(
        "r677_turnover_z_rank_residual.py" in key or "r677a_turnover_z_recovery.py" in key
        for key in helpers
    )
    assert any(
        "R678 diagnostic_only and R677A/R676V5 prior negative" in item
        for item in payload["falsification_checks"]
    )


def test_prior_negative_binding_covers_r678_r677a_r676v5_r661a_r673a_r657a() -> None:
    prior = runner.prior_negative_binding(ROOT)
    for prefix in ("r678", "r677a", "r676v5"):
        assert prior[f"{prefix}_result_path"].endswith(".json")
        assert len(prior[f"{prefix}_result_sha256"]) == 64
        assert prior[f"{prefix}_preregistration_path"].endswith("_preregistration.json")
        assert len(prior[f"{prefix}_preregistration_sha256"]) == 64
        assert len(prior[f"{prefix}_runner_sha256"]) == 64
    assert prior["r678_result_conclusion"] == "diagnostic_only"
    for prefix in ("r661a", "r673a", "r657a"):
        assert len(prior[f"{prefix}_result_sha256"]) == 64
        assert len(prior[f"{prefix}_preregistration_sha256"]) == 64
        assert len(prior[f"{prefix}_runner_sha256"]) == 64


def test_publisher_and_result_identity_are_r679(monkeypatch: pytest.MonkeyPatch) -> None:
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
    assert identity["research_id"] == "R679"
    assert identity["runner"] == runner.RUNNER
    published = runner._publish_artifacts(
        data_dir=ROOT / "data",
        result=object(),
        markdown="# R677A K7 residual\n",
        attachments=[("r679_cash_flow_stability_parameter_paths.png", b"PNG")],
    )
    assert published.ledger_record_id == "ledger-record"
    assert captured["operation"] == "r679_cash_flow_stability_published"
    assert captured["preregistration_path"] == runner.PREREG_PATH
    assert captured["markdown"].startswith("# R679 ")
    with pytest.raises(RuntimeError, match="non-empty parameter artifacts"):
        runner._publish_artifacts(
            data_dir=ROOT / "data",
            result=object(),
            markdown="# R679\n",
            attachments=[],
        )


def test_no_active_network_or_schedule_and_state_label_not_inherited() -> None:
    design = runner.scientific_design()
    assert design["data_policy"]["active_version"] is None
    assert design["data_policy"]["network"] is False
    assert design["data_policy"]["schedule"] is False
    assert design["data_policy"]["local_only"] is True
    assert design["candidate_lineage"]["inherits_posthoc_state_label"] is False
    policy = runner.output_policy()
    assert policy["orders_generated"] is False
    assert policy["paper_target_generated"] is False
    assert policy["production_enabled"] is False
    limits = " ".join(runner.known_limits())
    assert "state_candidate" in limits
    assert "does not inherit, validate or promote" in limits
    assert "No active version" in limits


def test_design_check_preserves_frozen_bytes_and_creates_no_r679_data(
    capsys: pytest.CaptureFixture[str],
) -> None:
    frozen_paths = [
        runner.base_a.FAILED_R677_RUNNER,
        runner.base_a.FAILED_R677_PREREGISTRATION,
        runner.base_a.FAILED_R677_PREFLIGHT_ATTEMPT,
        ROOT / "scripts/research_r677a_turnover_z_recovery.py",
        ROOT / "data/factor_research/research/r677a_turnover_z_preregistration.json",
        ROOT / "data/factor_research/research/r677a_turnover_z_result.json",
        ROOT / "scripts/research_r676_vol_price_corr_residual.py",
        ROOT / "data/factor_research/research/r676_vol_price_corr_residual_preregistration.json",
        ROOT / "backend/tests/test_research_r676_vol_price_corr_residual.py",
        ROOT / "scripts/research_r677a_turnover_z_recovery.py",
        ROOT / "backend/tests/test_research_r677a_turnover_z_recovery.py",
        ROOT / "scripts/research_r678_analyst_rating_change_residual.py",
        ROOT / "backend/tests/test_research_r678_analyst_rating_change_residual.py",
        ROOT / "data/factor_research/research/r678_analyst_rating_preregistration.json",
        ROOT / "data/factor_research/research/r678_analyst_rating_result.json",
        ROOT / "scripts/research_r676_vol_price_corr_residual_v5.py",
        ROOT / "data/factor_research/research/r676_vol_price_corr_residual_v5_preregistration.json",
        ROOT / "data/factor_research/research/r676_vol_price_corr_residual_v5_result.json",
    ]
    before = {path: _sha(path) for path in frozen_paths}
    r679_paths = [runner.PREREG_PATH, runner.RESULT_PATH, runner.MARKDOWN_PATH, runner.ATTEMPT_PATH]
    r679_before = {path: path.exists() for path in r679_paths}
    result = runner.main(["--design-check"])
    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert result == 0
    assert payload["research_id"] == "R679"
    assert payload["candidate"]["factor_id"] == runner.FACTOR_ID
    assert payload["candidate"]["factor_direction"] == "high"
    assert payload["candidate_lineage"]["inherits_posthoc_state_label"] is False
    assert payload["factor"]["disposition"] == "state_candidate"
    assert payload["factor"]["candidate_eligible"] is False
    assert payload["factor"]["pit_status"] == "declared"
    assert payload["candidate_lineage"]["r661a_candidate_eligible"] is False
    assert payload["candidate_lineage"]["r661a_ineligibility_reason"] == (
        "same_axis_prior_component:uf_cash_quality"
    )
    assert {path: _sha(path) for path in frozen_paths} == before
    assert {path: path.exists() for path in r679_paths} == r679_before
