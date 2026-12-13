from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import sys
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
SCRIPTS = ROOT / "scripts"
for directory in (BACKEND, SCRIPTS):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from app.factor_research.research_contract import _result_targets  # noqa: E402

PATH = ROOT / "scripts/research_r685_dividend_ttm_cash_residual.py"
_SENTINEL = object()
runner: Any = None


def _load_runner() -> Any:
    name = f"_isolated_research_r685_dividend_ttm_cash_{uuid4().hex}"
    spec = importlib.util.spec_from_file_location(name, PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(autouse=True)
def isolate_r685_runner(request: pytest.FixtureRequest):
    """Lazy-load R685 and restore R676/R677/R677A/R682/R683/R684 parent state."""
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
    import research_r682_log_amount_residual as r682
    import research_r683_accrual_residual as r683
    import research_r684_ocf_ni_residual as r684

    r682_snapshot = dict(r682.__dict__)
    r683_snapshot = dict(r683.__dict__)
    r684_snapshot = dict(r684.__dict__)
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
        r682.__dict__.clear()
        r682.__dict__.update(r682_snapshot)
        r683.__dict__.clear()
        r683.__dict__.update(r683_snapshot)
        r684.__dict__.clear()
        r684.__dict__.update(r684_snapshot)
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
        sys.modules.pop("research_r682_log_amount_residual", None)
        sys.modules.pop("research_r683_accrual_residual", None)
        sys.modules.pop("research_r684_ocf_ni_residual", None)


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
        "candidate_binding": {
            "factor_id": runner.FACTOR_ID,
            "direction": "low",
            "mode": "rank-core-residual",
            "weight": 0.05,
        },
        "candidate_coverage": {
            "rank_core_residual": 0.945613,
            "minimum_window_candidate_coverage": 0.936547,
            "expected_minimum_window_candidate_coverage": 0.936547,
            "window_candidate_coverage": {
                "full": 0.945613,
                "train": 0.941057,
                "validation": 0.955720,
                "recent": 0.949789,
                "f1": 0.936547,
                "f2": 0.942417,
                "f3": 0.942769,
            },
            "coverage_limited": True,
            "coverage_limited_below_0p90": False,
            "coverage_limited_reason": (
                "candidate window coverage is below 1.0; missing candidates are skipped "
                "without zero fill and all candidate coverage windows are disclosed"
            ),
            "zero_fill": False,
            "missing_policy": "skip_candidate_numerator_and_denominator_no_zero_fill",
        },
        "residual_diagnostics_summary": {
            "algorithm": "daily_low_rank_on_rank_core_ols_then_high_rank",
            "control": "rank(core_score)",
            "status_counts": {"ok": 1900},
            "n_dates": 1900,
            "valid_dates": 1900,
        },
        "raw_residual_daily_rank_correlation": {
            "n_dates": 1900,
            "mean": 0.9791886726519529,
            "mean_abs": 0.9791886726519529,
            "max_abs": 0.99995244215573,
        },
    }


def test_paths_identity_and_contract_valid_prereg_suffix() -> None:
    assert runner.RESEARCH_ID == "R685"
    assert runner.RUNNER == "scripts/research_r685_dividend_ttm_cash_residual.py"
    assert runner.RESEARCH_PREREGISTRATION == (
        "data/factor_research/research/r685_dividend_ttm_cash_preregistration.json"
    )
    assert runner.PREREG_PATH.name.endswith("_preregistration.json")
    assert runner.RESULT_PATH.name == "r685_dividend_ttm_cash_result.json"
    assert runner.MARKDOWN_PATH.name == "r685_dividend_ttm_cash_result.md"
    assert runner.ATTEMPT_PATH.name == "r685_dividend_ttm_cash_attempt.json"
    assert runner.TEST_PATH.name == "test_research_r685_dividend_ttm_cash_residual.py"
    result_path, markdown_path = _result_targets(runner.PREREG_PATH)
    assert result_path == runner.RESULT_PATH
    assert markdown_path == runner.MARKDOWN_PATH


def test_candidate_fields_private_runner_and_adapter_routing_are_r685() -> None:
    spec = runner.candidate_spec()
    assert spec["factor_id"] == "ext_alt_hs300_dividend_ttm_cash"
    assert spec["factor_direction"] == "low"
    assert spec["factor_mode"] == "rank-core-residual"
    assert spec["candidate_weight"] == 0.05
    assert spec["score_field"] == runner.SCORE_FIELD
    assert runner.SCORE_FIELD == ("r685_dividend_ttm_cash_low_rank_core_residual_w0p05_score")
    assert runner.RAW_RANK_FIELD.startswith("_r685_dividend_ttm_cash_low_raw_rank")
    assert runner.RESIDUAL_RAW_FIELD.startswith("_r685_dividend_ttm_cash_rank_core_residual_raw")
    assert runner.RESIDUAL_RANK_FIELD.startswith("_r685_dividend_ttm_cash_rank_core_residual_rank")
    assert runner.BASE_NUMERATOR_FIELD.startswith("_r685_")
    assert runner.BASE_DENOMINATOR_FIELD.startswith("_r685_")
    assert runner.BASE_SCORE_CHECK_FIELD.startswith("_r685_")
    assert spec["raw_variant"] is False
    assert spec["high_direction"] is False
    assert spec["low_direction"] is True
    assert spec["weight_grid"] is False
    assert spec["blend"] is False
    assert spec["state_gate"] is False
    private = runner.V4_BASE.runner
    assert private.FACTOR_ID == runner.FACTOR_ID
    assert private.FACTOR_DIRECTION == "low"
    assert private.CANDIDATE_VARIANT == runner.CANDIDATE_VARIANT
    assert private.SCORE_FIELD == runner.SCORE_FIELD
    assert private.RAW_RANK_FIELD == runner.RESIDUAL_RANK_FIELD
    assert runner.V4_BASE.RAW_RANK_FIELD == runner.RAW_RANK_FIELD
    assert runner.V4_BASE.BASELINE_SCORE_FIELD == "r657_k7_cq_w0p25_source_score"
    assert runner.V4_BASE.prepare_candidate_bindings is (
        runner.V4_BASE.runner.prepare_candidate_bindings
    )


def test_candidate_rank_frame_is_low_direction_and_preserves_nulls() -> None:
    frame = pl.DataFrame(
        {
            "date": [date(2022, 5, 5)] * 32,
            "symbol": [f"S{i:03d}" for i in range(32)],
            "core_score": [50.0] * 32,
            runner.FACTOR_ID: [
                0.0,
                *[float(i) for i in range(1, 30)],
                None,
                float("nan"),
            ],
        }
    )
    ranked = runner.candidate_rank_frame(frame).sort("symbol")
    rows = ranked.to_dicts()
    assert rows[0][runner.RAW_RANK_FIELD] == pytest.approx(1.0)
    assert rows[29][runner.RAW_RANK_FIELD] == pytest.approx(0.0)
    assert rows[30][runner.RAW_RANK_FIELD] is None
    assert rows[31][runner.RAW_RANK_FIELD] is None
    assert runner.RAW_RANK_FIELD == "_r685_dividend_ttm_cash_low_raw_rank"
    assert runner.RESIDUAL_RAW_FIELD == "_r685_dividend_ttm_cash_rank_core_residual_raw"
    assert runner.RESIDUAL_RANK_FIELD == "_r685_dividend_ttm_cash_rank_core_residual_rank"


def test_materialize_scores_records_low_residual_fields() -> None:
    dates = [
        date(2022, 5, 5),
        date(2022, 12, 30),
        date(2023, 12, 29),
        date(2024, 12, 31),
        date(2025, 6, 2),
        date(2025, 11, 3),
        date(2026, 11, 5),
    ]
    rows: list[dict[str, Any]] = []
    for day in dates:
        for index in range(30):
            rows.append(
                {
                    "date": day,
                    "symbol": f"S{index:03d}",
                    "core_score": 50.0,
                    runner.FACTOR_ID: float(index),
                    "_core_numerator": 0.2,
                    "_core_denominator": 1.5,
                    "_r657_rank_ep_raw": 0.6,
                    "_r657_rank_cash_quality_residual": 0.4,
                    "_fallback": False,
                    "_n_active": 13,
                }
            )
    frame = pl.DataFrame(rows)
    numerator = 0.2 + 1.5 * 0.6 + 0.25 * 0.4
    denominator = 1.5 + 1.5 + 0.25
    frame = frame.with_columns(
        pl.lit(numerator / denominator * 100.0).alias(runner.V4_BASE.BASELINE_SCORE_FIELD)
    )
    scored, diagnostics = runner._materialize_candidate_scores(frame)
    assert diagnostics["base_score_reconstruction_max_abs_diff"] <= 1e-9
    assert diagnostics["residual_summary"]["algorithm"] == (
        "daily_low_rank_on_rank_core_ols_then_high_rank"
    )
    assert diagnostics["residual_summary"]["control"] == "rank(core_score)"
    assert diagnostics["raw_residual_daily_rank_correlation"]["n_dates"] == len(dates)
    assert diagnostics["raw_residual_daily_rank_correlation"]["mean"] == pytest.approx(1.0)
    first = scored.filter((pl.col("date") == dates[0]) & (pl.col("symbol") == "S000")).row(
        0, named=True
    )
    expected = (numerator + 0.05 * 1.0) / (denominator + 0.05) * 100.0
    assert first[runner.SCORE_FIELD] == pytest.approx(expected, rel=1e-9)
    assert first[runner.RAW_RANK_FIELD] == pytest.approx(1.0)
    assert first[runner.RESIDUAL_RAW_FIELD] == pytest.approx(0.5)
    assert first[runner.RESIDUAL_RANK_FIELD] == pytest.approx(1.0)


def test_candidate_factor_binding_is_new_mechanism_not_state_inheritance() -> None:
    factor = runner.candidate_factor_binding(ROOT)
    assert factor["factor_id"] == runner.FACTOR_ID
    assert factor["direction"] == "low"
    assert factor["mode"] == "rank-core-residual"
    assert factor["weight"] == 0.05
    assert factor["definition_fingerprint"] == runner.EXPECTED_FACTOR_DEFINITION
    assert factor["coverage_full"] == pytest.approx(0.945613)
    assert factor["coverage_windows"] == {
        "full": pytest.approx(0.945613),
        "train": pytest.approx(0.941057),
        "validation": pytest.approx(0.955720),
        "recent": pytest.approx(0.949789),
    }
    assert factor["coverage_limited"] is True
    assert factor["coverage_limited_below_0p90"] is False
    assert "below 1.0 in at least one research window" in factor["coverage_limited_reason"]
    assert factor["coverage_zero_fill"] is False
    assert factor["coverage_missing_policy"] == (
        "skip_candidate_numerator_and_denominator_no_zero_fill"
    )
    assert factor["original_train_partial_nw_t"] == pytest.approx(-1.669893)
    assert factor["train_partial_nw_t"] == pytest.approx(1.669893)
    assert factor["full_partial_nw_t"] == pytest.approx(1.080735)
    assert factor["validation_partial_nw_t"] == pytest.approx(0.600740)
    assert factor["recent_partial_nw_t"] == pytest.approx(-1.004750)
    assert factor["selected_sign"] == -1
    assert factor["selected_orientation"] == "reversed"
    assert factor["base_orientation_source"] == "declared_high"
    assert factor["selection_basis"] == "train_only_partial_nw_t"
    assert factor["validation_used_for_selection"] is False
    assert factor["recent_used_for_selection"] is False
    assert factor["declared_direction"] == "high"
    assert factor["baseline_signed_mean_corr"] == pytest.approx(0.153215)
    assert factor["baseline_abs_mean_corr"] == pytest.approx(0.153215)
    assert factor["max_abs_baseline_corr"] == pytest.approx(0.153215)
    assert factor["max_abs_candidate_corr"] == pytest.approx(0.018694)
    assert factor["pit_status"] == "verified"
    assert factor["future_data_status"] == "clear"
    assert factor["source_disposition"] == "state_candidate"
    assert factor["source_disposition_reason"] == (
        "train_positive_validation_or_recent_negative_posthoc_only"
    )
    assert factor["source_candidate_eligible"] is True
    assert factor["source_candidate_decision"] == "weak_diagnostic"
    assert factor["source_candidate_decision_reason"] == "candidate_cap_reached"
    assert factor["source_ineligibility_reason"] is None
    assert factor["source_state_alpha_status"] == "not_validated"
    assert factor["axis"] == {}
    assert factor["source_is_state_candidate"] is True
    assert factor["is_state_candidate"] is False
    assert factor["posthoc_state_label_inherited"] is False


def test_candidate_binding_records_weak_diagnostic_cap_reached_eligibility() -> None:
    factor = runner.candidate_factor_binding(ROOT)
    assert factor["source_candidate_eligible"] is True
    assert factor["source_candidate_decision"] == "weak_diagnostic"
    assert factor["source_candidate_decision_reason"] == "candidate_cap_reached"
    assert factor["source_ineligibility_reason"] is None
    assert factor["candidate_lineage"]["r661a_candidate_eligible"] is True
    assert factor["candidate_lineage"]["r661a_candidate_decision"] == "weak_diagnostic"
    assert factor["candidate_lineage"]["r661a_candidate_decision_reason"] == (
        "candidate_cap_reached"
    )
    assert factor["candidate_lineage"]["r661a_ineligibility_reason"] is None
    assert factor["candidate_lineage"]["r661a_axis"] == {}
    assert factor["candidate_lineage"]["r685_role"] == ("new_predeclared_mechanism_hypothesis")
    assert factor["candidate_lineage"]["r661a_max_abs_candidate_corr"] == pytest.approx(0.018694)
    assert factor["candidate_lineage"]["inherits_posthoc_state_label"] is False


def test_parent_module_state_is_patched_then_restored_by_fixture() -> None:
    import research_r676_vol_price_corr_residual_v5 as v5
    import research_r682_log_amount_residual as r682
    import research_r683_accrual_residual as r683
    import research_r684_ocf_ni_residual as r684

    base = v5.V4_BASE
    assert base.RESEARCH_ID == runner.RESEARCH_ID
    assert base.RUNNER == runner.RUNNER
    assert base.FACTOR_ID == runner.FACTOR_ID
    assert base.FACTOR_DIRECTION == runner.FACTOR_DIRECTION
    assert base.SCORE_FIELD == runner.SCORE_FIELD
    # R685 overrides the shared runtime, while prior runners keep their identities.
    assert r682.RESEARCH_ID == "R682"
    assert r682.FACTOR_ID == "log_amount"
    assert r683.RESEARCH_ID == "R683"
    assert r683.FACTOR_ID == "accrual"
    assert r683.FACTOR_DIRECTION == "low"
    assert r684.RESEARCH_ID == "R684"
    assert r684.FACTOR_ID == "ocf_ni"
    assert r684.FACTOR_DIRECTION == "high"
    # isolate_r685_runner snapshots and restores the parent modules in teardown.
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


def test_parameter_artifacts_use_r685_prefix_and_return_three_pngs(tmp_path: Path) -> None:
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
    assert all(row["path"].startswith("r685_dividend_ttm_cash_") for row in manifest)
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


def test_negative_knowledge_marks_r683_as_watch_candidate_not_negative() -> None:
    items = runner._negative_knowledge(
        selection={"selected_variant": runner.CANDIDATE_VARIANT},
        validation={"validation_confirmed": False, "status": "not_confirmed"},
    )
    text = " ".join(items)
    assert "R683 accrual low rank-core-residual 0.05 is a prior watch candidate" in text
    assert "selection_eligible=true" in text
    assert "train winner" in text
    assert "validation_status=not_confirmed" in text
    assert "not prior negative knowledge" in text
    assert "No winner" not in text
    assert "R682 log-amount" in text
    assert "prior negative knowledge" in text


def test_negative_knowledge_is_conditional_on_actual_selection_outcome() -> None:
    no_winner = runner._negative_knowledge(
        selection={"selected_variant": None}, validation={"status": "not_run"}
    )
    assert any("No winner stops the dividend_ttm_cash axis" in item for item in no_winner)

    not_confirmed = runner._negative_knowledge(
        selection={"selected_variant": runner.CANDIDATE_VARIANT},
        validation={"validation_confirmed": False, "status": "not_confirmed"},
    )
    text = " ".join(not_confirmed)
    assert "train winner but validation_status=not_confirmed" in text
    assert "watch candidate" in text
    assert "No winner" not in text

    confirmed = runner._negative_knowledge(
        selection={"selected_variant": runner.CANDIDATE_VARIANT},
        validation={"validation_confirmed": True, "status": "confirmed_positive"},
    )
    text = " ".join(confirmed)
    assert "train winner with validation_confirmed=true" in text
    assert "No winner" not in text


def test_preregistration_payload_binds_r685_prior_negative_without_recovery(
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
    assert payload["research_id"] == "R685"
    assert payload["runner"] == runner.RUNNER
    assert payload["runner_sha256"] == _sha(Path(runner.__file__))
    assert payload["input_hashes"]["r685_runner_sha256"] == _sha(Path(runner.__file__))
    assert payload["input_hashes"]["r685_test_sha256"] == _sha(runner.TEST_PATH)
    assert payload["input_hashes"]["r685_spec_sha256"] == _sha(runner.SPEC_PATH)
    assert payload["input_hashes"]["r685_plan_sha256"] == _sha(runner.PLAN_PATH)
    assert not any(
        key.startswith(
            (
                "r677_",
                "r677a_",
                "recovery",
                "r679_",
                "r680_",
                "r681_",
                "r682_",
                "r683_",
                "r684_",
            )
        )
        for key in payload["input_hashes"]
    )
    assert "recovery_binding" not in payload["parameters"]
    assert "recovery_binding_sha256" not in payload["parameters"]
    assert payload["parameters"]["prior_negative_binding"] == prior
    assert payload["parameters"]["prior_negative_binding_sha256"] == runner.canonical_sha256(prior)
    assert (
        payload["parameters"]["raw_residual_daily_rank_correlation"]
        == (_fake_loaded()["raw_residual_daily_rank_correlation"])
    )
    assert payload["parameters"]["candidate_coverage"] == _fake_loaded()["candidate_coverage"]
    residual_binding = payload["parameters"]["residual_binding"]
    assert residual_binding["candidate_direction"] == "low"
    assert residual_binding["event_sparse_window_threshold"] == 0.936547
    assert residual_binding["score_coverage_threshold"] == 1.0
    assert residual_binding["minimum_window_candidate_coverage"] == 0.936547
    assert residual_binding["coverage_limited"] is True
    assert residual_binding["coverage_limited_below_0p90"] is False
    assert residual_binding["coverage_missing_policy"] == (
        "skip_candidate_numerator_and_denominator_no_zero_fill"
    )
    assert residual_binding["candidate_raw_rank_field"] == runner.RAW_RANK_FIELD
    assert residual_binding["residual_raw_field"] == runner.RESIDUAL_RAW_FIELD
    assert residual_binding["residual_rank_field"] == runner.RESIDUAL_RANK_FIELD
    assert residual_binding["min_cross_section"] == 30
    assert (
        residual_binding["raw_residual_daily_rank_correlation"]
        == (_fake_loaded()["raw_residual_daily_rank_correlation"])
    )
    assert residual_binding["helper_algorithm_id"] == (
        "daily_low_rank_on_rank_core_ols_then_high_rank"
    )
    assert payload["parameters"]["candidate_lineage"]["r685_role"] == (
        "new_predeclared_mechanism_hypothesis"
    )
    assert payload["parameters"]["candidate_lineage"]["r661a_candidate_eligible"] is True
    assert (
        payload["parameters"]["candidate_lineage"]["r661a_candidate_decision"] == "weak_diagnostic"
    )
    assert (
        payload["parameters"]["candidate_lineage"]["r661a_candidate_decision_reason"]
        == "candidate_cap_reached"
    )
    assert payload["parameters"]["candidate_lineage"]["r661a_ineligibility_reason"] is None
    assert payload["parameters"]["candidate_lineage"]["r661a_axis"] == {}
    assert (
        payload["parameters"]["candidate_lineage"]["r661a_selection_basis"]
        == "train_only_partial_nw_t"
    )
    assert payload["parameters"]["candidate_lineage"]["inherits_posthoc_state_label"] is False
    disclosure = payload["parameters"]["related_tested_factor_disclosure"]
    assert disclosure["dividend_family_prior_negative"] is True
    assert disclosure["r581_role"] == "untested_factor_screen_rejected"
    assert disclosure["r634a_role"] == "core_orthogonality_screen"
    assert disclosure["r663c_role"] == "candidate_review_reference"
    assert disclosure["dividend_yield_train_max_abs_corr"] == pytest.approx(0.559251)
    assert disclosure["r661a_max_abs_candidate_corr"] == pytest.approx(0.018694)
    assert disclosure["independent_confirmation_sample"] is False
    assert disclosure["source_candidate_eligible"] is True
    assert disclosure["source_candidate_decision"] == "weak_diagnostic"
    assert disclosure["source_candidate_decision_reason"] == "candidate_cap_reached"
    assert disclosure["source_ineligibility_reason"] is None
    assert disclosure["baseline_signed_mean_corr"] == pytest.approx(0.153215)
    assert disclosure["baseline_abs_mean_corr"] == pytest.approx(0.153215)
    assert disclosure["k7_cash_quality_baseline"] == (
        "R659A p10/c3 + R657A K7 cash-quality residual 0.25"
    )
    assert disclosure["raw_residual_daily_rank_correlation_disclosed"] is True
    assert "recovery_binding" not in payload["gates"]
    assert "recovery_scope" not in payload["gates"]
    assert "r677_preflight_attempt_is_formal_result" not in payload["gates"]
    helpers = payload["parameters"]["bound_research_helpers"]
    assert runner.RUNNER in helpers
    assert not any(
        "r677_turnover_z_rank_residual.py" in key or "r677a_turnover_z_recovery.py" in key
        for key in helpers
    )
    family_disclosure = payload["parameters"]["prior_negative_binding"][
        "dividend_family_prior_negative"
    ]
    assert family_disclosure["family"] == "dividend"
    assert family_disclosure["r581_role"] == "untested_factor_screen_rejected"
    assert family_disclosure["r634a_role"] == "core_orthogonality_screen"
    assert family_disclosure["r663c_role"] == "candidate_review_reference"
    assert family_disclosure["dividend_yield_train_max_abs_corr"] == pytest.approx(0.559251)
    assert family_disclosure["r661a_max_abs_candidate_corr"] == pytest.approx(0.018694)
    assert family_disclosure["independent_confirmation_sample"] is False
    assert family_disclosure["used_for_r685_selection"] is False
    checks = " ".join(payload["falsification_checks"])
    assert "candidate_eligible=true" in checks
    assert "candidate_decision=weak_diagnostic" in checks
    assert "candidate_decision_reason=candidate_cap_reached" in checks
    assert "0.559251" in checks
    assert "0.018694" in checks
    limits = " ".join(payload["parameters"]["known_limits"])
    assert "dividend-family" in limits
    assert "0.559251" in limits
    assert "0.018694" in limits
    assert "not an independent confirmation sample" in limits
    assert "coverage is not 1.0" in limits
    assert "0.936547" in limits
    assert "R683 accrual low rank-core-residual 0.05 is a prior watch candidate" in limits
    assert "validation not_confirmed" in limits


def test_prior_negative_binding_covers_all_required_prior_sources() -> None:
    prior = runner.prior_negative_binding(ROOT)
    for prefix in (
        "r684",
        "r683",
        "r682",
        "r681",
        "r680",
        "r679",
        "r678",
        "r677a",
        "r676v5",
        "r661a",
        "r673a",
        "r657a",
        "r581",
        "r634a",
        "r663c",
    ):
        assert prior[f"{prefix}_result_path"].endswith(".json")
        assert len(prior[f"{prefix}_result_sha256"]) == 64
        assert prior[f"{prefix}_preregistration_path"].endswith("_preregistration.json")
        assert len(prior[f"{prefix}_preregistration_sha256"]) == 64
        assert prior[f"{prefix}_runner_path"].endswith(".py")
        assert len(prior[f"{prefix}_runner_sha256"]) == 64
    assert prior["r684_result_conclusion"] == "diagnostic_only"
    assert prior["r682_result_conclusion"] == "diagnostic_only"
    assert prior["r681_result_conclusion"] == "diagnostic_only"
    assert prior["r680_result_conclusion"] == "diagnostic_only"
    assert prior["r679_result_conclusion"] == "diagnostic_only"
    assert prior["r678_result_conclusion"] == "diagnostic_only"
    assert prior["r581_result_conclusion"] == "rejected"
    assert prior["r634a_result_conclusion"] == "admitted_for_research"
    assert prior["r663c_result_conclusion"] == "diagnostic_only"
    assert prior["r683_role"] == "prior_watch_candidate"
    watch = prior["r683_gate_facts"]
    assert watch["selected_variant"] == "accrual_low_rank_core_residual_w0p05"
    assert watch["selection_eligible"] is True
    assert watch["validation_confirmed"] is False
    assert watch["validation_status"] == "not_confirmed"
    assert watch["stale_static_no_winner_text_present"] is True
    assert watch["not_reused"] is True
    family_disclosure = prior["dividend_family_prior_negative"]
    assert family_disclosure["family"] == "dividend"
    assert family_disclosure["r581_role"] == "untested_factor_screen_rejected"
    assert family_disclosure["r634a_role"] == "core_orthogonality_screen"
    assert family_disclosure["r663c_role"] == "candidate_review_reference"
    assert family_disclosure["dividend_yield_train_max_abs_corr"] == pytest.approx(0.559251)
    assert family_disclosure["r661a_max_abs_candidate_corr"] == pytest.approx(0.018694)
    assert family_disclosure["independent_confirmation_sample"] is False
    assert family_disclosure["does_not_validate_r685"] is True
    assert family_disclosure["does_not_falsify_r685"] is True
    assert family_disclosure["used_for_r685_selection"] is False


def test_validation_requires_absolute_and_incremental_positive() -> None:
    selected = runner.CANDIDATE_VARIANT
    control = runner.CONTROL_VARIANT

    def runs(candidate: float, base: float = 0.01) -> dict[str, dict[str, Any]]:
        return {
            f"{selected}|validation|2x": {"metrics": {"excess_hs300_annual": candidate}},
            f"{control}|validation|2x": {"metrics": {"excess_hs300_annual": base}},
        }

    assert (
        runner.V4_BASE.runner.validation_confirmation({"selected_variant": selected}, runs(0.02))[
            "validation_confirmed"
        ]
        is True
    )
    assert (
        runner.V4_BASE.runner.validation_confirmation({"selected_variant": selected}, runs(0.005))[
            "validation_confirmed"
        ]
        is False
    )
    assert (
        runner.V4_BASE.runner.validation_confirmation(
            {"selected_variant": selected}, runs(0.02, base=0.03)
        )["validation_confirmed"]
        is False
    )


def test_publisher_and_result_identity_are_r685(monkeypatch: pytest.MonkeyPatch) -> None:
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
    assert identity["research_id"] == "R685"
    assert identity["runner"] == runner.RUNNER
    published = runner._publish_artifacts(
        data_dir=ROOT / "data",
        result=object(),
        markdown="# R677A K7 residual\n",
        attachments=[("r685_dividend_ttm_cash_parameter_paths.png", b"PNG")],
    )
    assert published.ledger_record_id == "ledger-record"
    assert captured["operation"] == "r685_dividend_ttm_cash_published"
    assert captured["preregistration_path"] == runner.PREREG_PATH
    assert captured["markdown"].startswith("# R685 ")
    with pytest.raises(RuntimeError, match="non-empty parameter artifacts"):
        runner._publish_artifacts(
            data_dir=ROOT / "data",
            result=object(),
            markdown="# R685\n",
            attachments=[],
        )


def test_no_active_network_or_schedule_and_state_label_not_inherited() -> None:
    design = runner.scientific_design()
    assert design["data_policy"]["active_version"] is None
    assert design["data_policy"]["network"] is False
    assert design["data_policy"]["schedule"] is False
    assert design["data_policy"]["local_only"] is True
    assert design["data_policy"]["fixed_symbols"] == 283
    assert design["data_policy"]["hs300"] is False
    assert design["data_policy"]["cutoff"] == "2026-11-05"
    assert design["fixed_universe"]["count"] == 283
    assert design["candidate_lineage"]["inherits_posthoc_state_label"] is False
    policy = runner.output_policy()
    assert policy["orders_generated"] is False
    assert policy["paper_target_generated"] is False
    assert policy["production_enabled"] is False
    limits = " ".join(runner.known_limits())
    assert "state_candidate" in limits
    assert "candidate_eligible=true" in limits
    assert "weak_diagnostic" in limits
    assert "does not inherit, validate or promote" in limits
    assert "0.559251" in limits
    assert "0.018694" in limits
    assert "No active version" in limits


def test_design_check_preserves_frozen_bytes_and_creates_no_r685_data(
    capsys: pytest.CaptureFixture[str],
) -> None:
    frozen_paths = [
        ROOT / "scripts/research_r684_ocf_ni_residual.py",
        ROOT / "backend/tests/test_research_r684_ocf_ni_residual.py",
        ROOT / "data/factor_research/research/r684_ocf_ni_preregistration.json",
        ROOT / "data/factor_research/research/r684_ocf_ni_result.json",
        ROOT / "data/factor_research/research/r684_ocf_ni_result.md",
        ROOT / "scripts/research_r683_accrual_residual.py",
        ROOT / "backend/tests/test_research_r683_accrual_residual.py",
        ROOT / "data/factor_research/research/r683_accrual_preregistration.json",
        ROOT / "data/factor_research/research/r683_accrual_result.json",
        ROOT / "data/factor_research/research/r683_accrual_result.md",
        ROOT / "scripts/research_r682_log_amount_residual.py",
        ROOT / "backend/tests/test_research_r682_log_amount_residual.py",
        ROOT / "data/factor_research/research/r682_log_amount_preregistration.json",
        ROOT / "data/factor_research/research/r682_log_amount_result.json",
        ROOT / "data/factor_research/research/r682_log_amount_result.md",
        ROOT / "scripts/research_r681_net_debt_improvement_reverse.py",
        ROOT / "backend/tests/test_research_r681_net_debt_improvement_reverse.py",
        ROOT / "data/factor_research/research/r681_net_debt_improvement_preregistration.json",
        ROOT / "data/factor_research/research/r681_net_debt_improvement_result.json",
        ROOT / "data/factor_research/research/r681_net_debt_improvement_result.md",
        ROOT / "scripts/research_r680_momentum_20d_reverse.py",
        ROOT / "backend/tests/test_research_r680_momentum_20d_reverse.py",
        ROOT / "data/factor_research/research/r680_momentum_20d_preregistration.json",
        ROOT / "data/factor_research/research/r680_momentum_20d_result.json",
        ROOT / "scripts/research_r679_cash_flow_stability_residual.py",
        ROOT / "backend/tests/test_research_r679_cash_flow_stability_residual.py",
        ROOT / "data/factor_research/research/r679_cash_flow_stability_preregistration.json",
        ROOT / "data/factor_research/research/r679_cash_flow_stability_result.json",
        ROOT / "scripts/research_r678_analyst_rating_change_residual.py",
        ROOT / "backend/tests/test_research_r678_analyst_rating_change_residual.py",
        ROOT / "data/factor_research/research/r678_analyst_rating_preregistration.json",
        ROOT / "data/factor_research/research/r678_analyst_rating_result.json",
        ROOT / "scripts/research_r677a_turnover_z_recovery.py",
        ROOT / "backend/tests/test_research_r677a_turnover_z_recovery.py",
        ROOT / "data/factor_research/research/r677a_turnover_z_preregistration.json",
        ROOT / "data/factor_research/research/r677a_turnover_z_result.json",
        ROOT / "scripts/research_r676_vol_price_corr_residual_v5.py",
        ROOT / "data/factor_research/research/r676_vol_price_corr_residual_v5_preregistration.json",
        ROOT / "data/factor_research/research/r676_vol_price_corr_residual_v5_result.json",
    ]
    before = {path: _sha(path) for path in frozen_paths}
    r685_paths = [runner.PREREG_PATH, runner.RESULT_PATH, runner.MARKDOWN_PATH, runner.ATTEMPT_PATH]
    r685_before = {path: path.exists() for path in r685_paths}
    result = runner.main(["--design-check"])
    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert result == 0
    assert payload["research_id"] == "R685"
    assert payload["candidate"]["factor_id"] == runner.FACTOR_ID
    assert payload["candidate"]["factor_direction"] == "low"
    assert payload["candidate"]["factor_mode"] == "rank-core-residual"
    assert payload["candidate"]["high_direction"] is False
    assert payload["candidate_lineage"]["inherits_posthoc_state_label"] is False
    assert payload["candidate_lineage"]["r661a_candidate_eligible"] is True
    assert payload["candidate_lineage"]["r661a_candidate_decision"] == "weak_diagnostic"
    assert (
        payload["candidate_lineage"]["r661a_candidate_decision_reason"] == "candidate_cap_reached"
    )
    assert payload["candidate_lineage"]["r661a_ineligibility_reason"] is None
    assert payload["candidate_lineage"]["r661a_axis"] == {}
    assert payload["factor"]["disposition"] == "state_candidate"
    assert payload["factor"]["candidate_eligible"] is True
    assert payload["factor"]["candidate_decision"] == "weak_diagnostic"
    assert payload["factor"]["candidate_decision_reason"] == "candidate_cap_reached"
    assert payload["factor"]["candidate_ineligibility_reason"] is None
    assert payload["factor"]["pit_status"] == "verified"
    assert payload["factor"]["future_data_status"] == "clear"
    assert payload["factor"]["lookahead_blocked"] is False
    assert payload["factor"]["selected_sign"] == -1
    assert payload["factor"]["selected_orientation"] == "reversed"
    assert payload["factor"]["declared_direction"] == "high"
    assert payload["factor"]["coverage_full"] == pytest.approx(0.945613)
    assert payload["factor"]["coverage_windows"] == {
        "full": pytest.approx(0.945613),
        "train": pytest.approx(0.941057),
        "validation": pytest.approx(0.955720),
        "recent": pytest.approx(0.949789),
    }
    assert payload["factor"]["original_train_partial_nw_t"] == pytest.approx(-1.669893)
    assert payload["factor"]["train_partial_nw_t"] == pytest.approx(1.669893)
    assert payload["factor"]["baseline_signed_mean_corr"] == pytest.approx(0.153215)
    assert payload["factor"]["baseline_abs_mean_corr"] == pytest.approx(0.153215)
    assert payload["factor"]["max_abs_candidate_corr"] == pytest.approx(0.018694)
    assert payload["factor"]["axis"] == {}
    prior = payload["prior_negative_binding"]
    assert prior["r684_result_conclusion"] == "diagnostic_only"
    assert prior["r682_result_conclusion"] == "diagnostic_only"
    assert prior["r581_result_conclusion"] == "rejected"
    assert prior["r634a_result_conclusion"] == "admitted_for_research"
    assert prior["r663c_result_conclusion"] == "diagnostic_only"
    assert prior["r683_role"] == "prior_watch_candidate"
    assert prior["r683_gate_facts"]["selection_eligible"] is True
    assert prior["r683_gate_facts"]["validation_status"] == "not_confirmed"
    family = prior["dividend_family_prior_negative"]
    assert family["dividend_yield_train_max_abs_corr"] == pytest.approx(0.559251)
    assert family["r661a_max_abs_candidate_corr"] == pytest.approx(0.018694)
    assert family["independent_confirmation_sample"] is False
    assert {path: _sha(path) for path in frozen_paths} == before
    assert {path: path.exists() for path in r685_paths} == r685_before
