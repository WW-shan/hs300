from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r662r2_recovery.py"


def _module():
    spec = importlib.util.spec_from_file_location("research_r662r2_recovery_test", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_r662r2_is_a_new_round_bound_to_the_failed_r662r_attempt() -> None:
    module = _module()
    assert module.RESEARCH_ID == "R662R2"
    assert module.PREDECESSOR_RESEARCH_ID == "R662R"
    assert module.RUNNER == "scripts/research_r662r2_recovery.py"
    assert module.RESEARCH_PREREGISTRATION.endswith(
        "r662r2_recovery_preregistration.json"
    )
    assert module.RESULT != module.PREDECESSOR_RESULT
    assert module.PREDECESSOR_ATTEMPT.is_file()
    assert not (ROOT / module.RESULT).exists()


def test_markdown_contract_uses_nested_run_budget_and_actual_renderer() -> None:
    module = _module()
    counts = {"new": 84, "reuse": 12, "total": 96}
    metrics = {
        "candidates": {
            "candidates": [
                {
                    "factor_id": "candidate",
                    "direction": "high",
                    "coverage_full": 1.0,
                    "pit_status": "declared",
                    "r661a_disposition": "direct_candidate",
                }
            ]
        },
        "selection": {
            "selected_variant": "candidate",
            "base_variant": "base_k7_cq_w0p25_p10_c3",
            "selection_policy": "train_only",
            "return_pareto_frontier": ["candidate"],
        },
        "validation_confirmation": {
            "validation_confirmed": True,
            "selected_validation_excess": 0.01,
            "base_validation_excess": 0.0,
            "selected_minus_base": 0.01,
        },
        "risk_return": {
            "profiles": {
                "candidate": {"validation": {"2x": {"annualized_excess": 0.01}}}
            },
            "cost_stress": {
                variant: {
                    "2x": {"annualized_return": 0.1},
                    "3x": {
                        "annualized_return": 0.09,
                        "delta_annualized_excess_vs_2x": -0.01,
                    },
                    "5x": {
                        "annualized_return": 0.08,
                        "delta_annualized_excess_vs_2x": -0.02,
                    },
                }
                for variant in module.base.VARIANT_ORDER
            },
        },
        "dispositions": [
            {
                "variant": "candidate",
                "full_2x_annualized_return": 0.1,
                "full_2x_annualized_excess": 0.02,
                "full_2x_incremental_annualized_excess": 0.01,
                "full_2x_incremental_excess_sharpe": 0.5,
                "full_2x_max_drawdown": -0.1,
                "full_2x_excess_sharpe": 1.0,
                "score_coverage": 1.0,
                "mean_effective_candidate_weight": 0.1,
            }
        ],
        "run_budget": counts,
    }

    markdown = module.render_markdown(
        metrics,
        research_id=module.RESEARCH_ID,
        generated_at="2026-12-10T00:00:00+08:00",
        known_limits=[],
        negative_knowledge=[],
    )

    assert "# R662R2" in markdown
    assert "新增 84 条，复用 12 条，总计 96 条" in markdown


def test_replay_metrics_are_computed_without_running_a_real_backtest(monkeypatch) -> None:
    module = _module()
    replay = {
        "variant": "candidate",
        "window": "f1",
        "cost": "2x",
        "curve": [{"date": "2026-01-01", "equity": 1.0}],
        "trades": [],
    }
    monkeypatch.setattr(module.recovery, "_replay_one", lambda binding, record: dict(replay))
    monkeypatch.setattr(
        module,
        "_computed_run_metrics",
        lambda run, hs300, equal_weight: {"computed": True},
    )

    recovered = module.replay_with_metrics({}, {"key": "candidate|f1|2x"}, {}, {})

    assert recovered["metrics"] == {"computed": True}
    assert recovered["curve"] == replay["curve"]


def test_attempt_contract_records_full_traceback_and_binding(
    tmp_path: Path, monkeypatch
) -> None:
    module = _module()
    predecessor_attempt = {"status": "attempt_1_failed_before_result_publication"}
    monkeypatch.setattr(
        module, "_predecessor_attempt", lambda root=ROOT: predecessor_attempt
    )
    prereg = tmp_path / module.RESEARCH_PREREGISTRATION
    prereg.parent.mkdir(parents=True)
    prereg.write_text(json.dumps({"research_id": module.RESEARCH_ID}), encoding="utf-8")
    module.write_sidecar(prereg)

    def fail_publish(root: Path) -> dict:
        raise RuntimeError("synthetic replay failure")

    with pytest.raises(RuntimeError, match="synthetic replay failure"):
        monkeypatch.setattr(module, "publish", fail_publish)
        module.run_with_attempt(tmp_path)

    attempt_path = module._paths(tmp_path)["attempt"]
    attempt = json.loads(attempt_path.read_text(encoding="utf-8"))
    assert attempt["status"] == "attempt_1_failed_before_result_publication"
    assert attempt["failed_stage"] == "typed_replay_analysis_or_publication"
    assert attempt["failure"]["error_type"] == "RuntimeError"
    assert "synthetic replay failure" in attempt["traceback"]
    assert attempt["attempted_preregistration"] == module.RESEARCH_PREREGISTRATION
    assert attempt["impact"] == {"result_published": False}
    assert attempt["attempted_preregistration_sha256"] == module.base.verify_sidecar(prereg)
    assert attempt["attempted_runner_sha256"] == module.base.sha256(RUNNER)


def test_frozen_failed_attempts_keep_their_runner_bytes() -> None:
    module = _module()
    for attempt_name, runner_name in (
        ("r662b_attempt1_failure.json", "research_r662b_incremental_factor_recovery.py"),
        ("r662r_attempt1_failure.json", "research_r662_final_recovery.py"),
    ):
        attempt = json.loads(
            (
                ROOT / "data/factor_research/research" / attempt_name
            ).read_text(encoding="utf-8")
        )
        assert attempt["attempted_runner_sha256"] == module.base.sha256(
            ROOT / "scripts" / runner_name
        )


def test_r662r2_preregistration_is_construction_only_and_preserves_design(
    use_committed_recovery_manifests,
) -> None:
    module = _module()
    use_committed_recovery_manifests(module, module.PREDECESSOR_PREREGISTRATION)
    payload = module._preregistration_payload(ROOT)
    original = json.loads((ROOT / module.base.RESEARCH_PREREGISTRATION).read_text())

    assert payload["research_id"] == module.RESEARCH_ID
    assert payload["research_type"] == module.RESEARCH_TYPE
    assert payload["parameters"]["research_id"] == module.RESEARCH_ID
    for key in (
        "selection_protocol",
        "validation_policy",
        "coverage_policy",
        "score",
        "execution",
    ):
        assert payload["parameters"][key] == original["parameters"][key]
    binding = payload["parameters"]["recovery_binding"]
    assert binding["new_formal_runs_reused"] == 84
    assert binding["base_formal_runs_reused"] == 12
    assert binding["new_return_runs_executed"] == 0
    assert binding["reuse_failed_run"] is False
    assert len(binding["manifest_records"]) == 84
    assert not module.RESULT.exists()


def test_r662r2_preflight_records_known_hash_domain_failure() -> None:
    module = _module()
    with pytest.raises(RuntimeError, match="sidecar differs from runner hash"):
        module.preflight(ROOT)

    attempt = json.loads(
        (
            ROOT
            / "data/factor_research/research/r662r2_attempt1_failure.json"
        ).read_text(encoding="utf-8")
    )
    assert attempt["status"] == "attempt_1_failed_before_result_publication"
    assert attempt["attempted_runner_sha256"] == module.base.sha256(RUNNER)
    assert attempt["impact"] == {"result_published": False}
