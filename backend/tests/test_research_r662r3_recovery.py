from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r662r3_recovery.py"


def _module():
    assert RUNNER.is_file(), f"missing R662R3 runner: {RUNNER}"
    spec = importlib.util.spec_from_file_location("research_r662r3_recovery_test", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _minimal_metrics(module) -> dict:
    counts = {"new": 84, "reuse": 12, "total": 96}
    return {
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


def test_r662r3_identity_and_paths_are_new_round() -> None:
    module = _module()
    assert module.RESEARCH_ID == "R662R3"
    assert module.RESEARCH_TYPE == "diagnostic_simulation"
    assert module.PREDECESSOR_RESEARCH_ID == "R662R2"
    assert module.RUNNER == "scripts/research_r662r3_recovery.py"
    assert module.PREDECESSOR_RUNNER == "scripts/research_r662r2_recovery.py"
    assert module.RESEARCH_PREREGISTRATION.endswith(
        "r662r3_recovery_preregistration.json"
    )
    assert module.PREDECESSOR_PREREGISTRATION.endswith(
        "r662r2_recovery_preregistration.json"
    )
    assert module.PREDECESSOR_ATTEMPT.is_file()
    assert module.RESULT != module.PREDECESSOR_RESULT


def test_r662r3_preregistration_binds_r662b_runtime_code_and_r662r2_attempt(
    use_committed_recovery_manifests,
) -> None:
    module = _module()
    use_committed_recovery_manifests(module, module.PREDECESSOR_PREREGISTRATION)
    payload = module._preregistration_payload(ROOT)
    binding = payload["parameters"]["recovery_binding"]
    assert payload["research_id"] == module.RESEARCH_ID
    assert payload["runner"] == module.RUNNER
    assert payload["runner_sha256"] == module.base.sha256(RUNNER)
    assert binding["manifest_records"] == module.recovery.recovery_manifest_records(ROOT)
    assert len(binding["manifest_records"]) == 84
    assert binding["predecessor_research_id"] == "R662R2"
    assert binding["predecessor_runner_sha256"] == module.base.sha256(
        ROOT / module.PREDECESSOR_RUNNER
    )
    assert binding["predecessor_attempt_sha256"] == module.base.canonical_sha256(
        module._predecessor_attempt(ROOT)
    )
    assert binding["r662b_recovery_runner_sha256"] == module.base.sha256(
        ROOT / module.recovery.RUNNER
    )
    assert (
        binding["r662b_recovery_preregistration_sha256"]
        == module.base.verify_sidecar(ROOT / module.recovery.RESEARCH_PREREGISTRATION)
    )
    assert binding["new_formal_run_count"] == 0
    assert binding["reused_original_formal_run_count"] == 84
    assert binding["reused_base_run_count"] == 12
    assert binding["replay_count"] == 96


def test_r662r3_hash_domain_check_does_not_compare_sidecar_to_runner(
    tmp_path: Path,
) -> None:
    module = _module()
    runner = tmp_path / "runner.py"
    runner.write_text("print('runner')\n", encoding="utf-8")
    prereg = tmp_path / "prereg.json"
    payload = {
        "research_id": module.RESEARCH_ID,
        "runner_sha256": module.base.sha256(runner),
    }
    module.recovery._write_immutable(prereg, payload)
    module._assert_hash_domains(prereg, runner, payload)

    bad_runner = tmp_path / "bad_runner.py"
    bad_runner.write_text("print('changed')\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="runner bytes"):
        module._assert_hash_domains(prereg, bad_runner, payload)


def test_r662r3_render_markdown_accepts_nested_and_flat_run_budget() -> None:
    module = _module()
    metrics = _minimal_metrics(module)
    nested = module.render_markdown(
        metrics,
        research_id=module.RESEARCH_ID,
        generated_at="2026-12-10T00:00:00+08:00",
        known_limits=[],
        negative_knowledge=[],
    )
    assert "# R662R3" in nested
    assert "新增 84 条，复用 12 条，总计 96 条" in nested

    flat = {**metrics, "run_budget": metrics["run_budget"]}
    flat_markdown = module.render_markdown(
        flat,
        research_id=module.RESEARCH_ID,
        generated_at="2026-12-10T00:00:00+08:00",
        known_limits=[],
        negative_knowledge=[],
    )
    assert "总计 96 条" in flat_markdown


def test_r662r3_replay_adds_metrics_without_running_a_real_backtest(monkeypatch) -> None:
    module = _module()
    replay = {
        "variant": "candidate",
        "window": "f1",
        "cost": "2x",
        "curve": [{"date": "2026-01-01", "equity": 1.0}],
        "trades": [],
    }
    monkeypatch.setattr(
        module.recovery, "_replay_one", lambda binding, record: dict(replay)
    )
    monkeypatch.setattr(
        module,
        "_computed_run_metrics",
        lambda run, hs300, equal_weight: {"computed": True},
    )

    recovered = module.replay_with_metrics({}, {"key": "candidate|f1|2x"}, {}, {})

    assert recovered["metrics"] == {"computed": True}
    assert recovered["curve"] == replay["curve"]


def test_r662r3_preflight_and_result_boundary_are_frozen() -> None:
    module = _module()
    payload = module.preflight(ROOT)
    assert payload["status"] == "pass"
    assert payload["research_id"] == module.RESEARCH_ID
    assert payload["saved_original_formal_runs"] == 84
    assert payload["base_reused_runs"] == 12
    assert payload["replay_runs"] == 96
    assert payload["new_formal_run_count"] == 0
    assert payload["reused_original_formal_run_count"] == 84
    assert payload["reused_base_run_count"] == 12
    assert payload["new_return_runs_executed"] == 0
    assert payload["r662r2_preflight_failure_bound"] is True
    assert payload["r662b_runner_sha256"] == module.base.sha256(
        ROOT / module.recovery.RUNNER
    )
    assert not module.RESULT.exists()
    assert not module.MARKDOWN.exists()


def test_r662r3_attempt_contract_records_traceback_and_bindings(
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
        raise RuntimeError("synthetic R662R3 replay failure")

    with pytest.raises(RuntimeError, match="synthetic R662R3 replay failure"):
        monkeypatch.setattr(module, "publish", fail_publish)
        module.run_with_attempt(tmp_path)

    attempt_path = module._paths(tmp_path)["attempt"]
    attempt = json.loads(attempt_path.read_text(encoding="utf-8"))
    assert attempt["status"] == "attempt_1_failed_before_result_publication"
    assert attempt["failed_stage"] == "typed_replay_analysis_or_publication"
    assert "synthetic R662R3 replay failure" in attempt["traceback"]
    assert attempt["attempted_preregistration"] == module.RESEARCH_PREREGISTRATION
    assert attempt["attempted_preregistration_sha256"] == module.base.verify_sidecar(
        prereg
    )
    assert attempt["attempted_runner_sha256"] == module.base.sha256(RUNNER)
    assert attempt["impact"] == {"result_published": False}
