from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r662r4_recovery.py"


def _module():
    assert RUNNER.is_file(), f"missing R662R4 runner: {RUNNER}"
    spec = importlib.util.spec_from_file_location("research_r662r4_recovery_test", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _minimal_metrics(module) -> dict:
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
            "profiles": {"candidate": {"validation": {"2x": {"annualized_excess": 0.01}}}},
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
        "run_budget": module.base.run_plan(),
        "recovery_run_budget": dict(module.RECOVERY_RUN_BUDGET),
    }


def _has_key(value, key: str) -> bool:
    if isinstance(value, dict):
        return key in value or any(_has_key(item, key) for item in value.values())
    if isinstance(value, list):
        return any(_has_key(item, key) for item in value)
    return False


def _historical_bytes(relative: str, expected_sha256: str) -> bytes:
    """Load a digest-pinned source fixture instead of requiring Git history in CI."""
    fixture = ROOT / "backend/tests/fixtures" / (
        "r662_extended_parameter_data_284c3e3e.py"
        if relative.endswith("extended_parameter_data.py")
        else "r662_research_contract_284c3e3e.py"
    )
    raw = fixture.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == expected_sha256
    return raw


def _frozen_runtime_root(module, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Reproduce the historical byte-bound loader without changing live code."""
    root = tmp_path / "r662_frozen_runtime"
    relative = "backend/app/factor_research/extended_parameter_data.py"
    target = root / relative
    target.parent.mkdir(parents=True)
    historical = _historical_bytes(
        relative, "8e4d2f47a4b784e6b389c5629d9ab731df12e7138efa4e9f7bf2b8b39d95f205"
    )
    target.write_bytes(historical)
    for name in ("data", "scripts"):
        (root / name).symlink_to(ROOT / name, target_is_directory=True)
    shutil.copytree(ROOT / "backend/app", root / "backend/app", dirs_exist_ok=True)
    target.write_bytes(historical)
    contract_relative = "backend/app/factor_research/research_contract.py"
    declared_contract = json.loads(
        (ROOT / module.base.RESEARCH_PREREGISTRATION).read_text(encoding="utf-8")
    )["input_hashes"]["runtime.backend.app.factor_research.research_contract.py"]
    contract = _historical_bytes(contract_relative, declared_contract)
    assert hashlib.sha256(contract).hexdigest() == declared_contract
    (root / contract_relative).write_bytes(contract)
    monkeypatch.setattr(module, "ROOT", root)
    return root


def test_r662r4_identity_paths_and_evidence_counts_are_new_round() -> None:
    module = _module()
    assert module.RESEARCH_ID == "R662R4"
    assert module.RESEARCH_TYPE == "diagnostic_simulation"
    assert module.RUNNER == "scripts/research_r662r4_recovery.py"
    assert module.PREDECESSOR_RESEARCH_ID == "R662R3"
    assert module.PREDECESSOR_RUNNER == "scripts/research_r662r3_recovery.py"
    assert module.RESEARCH_PREREGISTRATION.endswith("r662r4_recovery_preregistration.json")
    assert module.PREDECESSOR_PREREGISTRATION.endswith("r662r3_recovery_preregistration.json")
    assert module.PREDECESSOR_ATTEMPT.is_file()
    assert module.RESULT != module.PREDECESSOR_RESULT
    assert module.EVIDENCE_COUNTS == {
        "new_formal_run_count": 0,
        "reused_original_formal_run_count": 84,
        "reused_base_run_count": 12,
        "replay_count": 96,
        "new_return_runs_executed": 0,
    }
    assert module.RECOVERY_RUN_BUDGET == {
        "original_planned_formal_runs": 84,
        "recovery_new_formal_runs": 0,
        "reused_original_formal_runs": 84,
        "reused_base_runs": 12,
        "replay": 96,
        "new_return_runs_executed": 0,
    }


def test_r662r4_binds_actual_runner_bytes_for_all_four_rounds() -> None:
    module = _module()
    dependency = module._runner_dependency_binding(ROOT)
    assert dependency["base_runner"] == module.base.RUNNER
    assert dependency["r662b_recovery_runner"] == module.recovery.RUNNER
    assert dependency["r662r2_recovery_runner"] == module.r662r2.RUNNER
    assert dependency["r662r3_recovery_runner"] == module.prior.RUNNER
    for name, relative in (
        ("base", module.base.RUNNER),
        ("r662b", module.recovery.RUNNER),
        ("r662r2", module.r662r2.RUNNER),
        ("r662r3", module.prior.RUNNER),
    ):
        entry = dependency["runner_dependencies"][name]
        assert entry == {
            "path": relative,
            "sha256": module.base.sha256(ROOT / relative),
        }


def test_r662r4_runtime_code_binding_matches_every_base_prereg_file(
    use_committed_recovery_manifests,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    module = _module()
    use_committed_recovery_manifests(module, module.PREDECESSOR_PREREGISTRATION)
    frozen_root = _frozen_runtime_root(module, monkeypatch, tmp_path)
    payload = module._preregistration_payload(frozen_root)
    original = json.loads((ROOT / module.base.RESEARCH_PREREGISTRATION).read_text())
    expected = original["parameters"]["runtime_code_binding"]["files"]
    actual = payload["parameters"]["runtime_binding_verification"]["runtime_code_files"]
    assert set(actual) == set(expected)
    assert len(actual) == 10
    for relative, declared in expected.items():
        assert actual[relative]["path"] == f"backend/app/{relative}"
        assert actual[relative]["sha256"] == declared
        assert actual[relative]["sha256"] == module.base.sha256(
            frozen_root / "backend" / "app" / relative
        )


def test_r662r4_helper_runner_and_runtime_input_bindings_match_actual_files(
    use_committed_recovery_manifests,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    module = _module()
    use_committed_recovery_manifests(module, module.PREDECESSOR_PREREGISTRATION)
    frozen_root = _frozen_runtime_root(module, monkeypatch, tmp_path)
    payload = module._preregistration_payload(frozen_root)
    original = json.loads((ROOT / module.base.RESEARCH_PREREGISTRATION).read_text())
    verification = payload["parameters"]["runtime_binding_verification"]

    helper = verification["helper_runner_files"]
    expected_helper = original["parameters"]["helper_binding"]["runner_sha256"]
    assert set(helper) == set(expected_helper)
    assert len(helper) == 9
    for key, declared in expected_helper.items():
        assert helper[key]["path"] == module.HELPER_RUNNER_PATHS[key]
        assert helper[key]["sha256"] == declared
        assert helper[key]["sha256"] == module.base.sha256(ROOT / module.HELPER_RUNNER_PATHS[key])

    runtime_inputs = verification["runtime_input_files"]
    expected_runtime = {
        key: digest
        for key, digest in original["input_hashes"].items()
        if key.startswith("runtime.")
    }
    assert set(runtime_inputs) == set(expected_runtime)
    assert len(runtime_inputs) == 19
    for key, declared in expected_runtime.items():
        relative = module._runtime_input_path(key)
        assert runtime_inputs[key]["path"] == str(relative)
        assert runtime_inputs[key]["sha256"] == declared
        assert runtime_inputs[key]["sha256"] == module.base.sha256(frozen_root / relative)

    actual_helper = module.actual_helper_binding()
    assert verification["helper_binding"] == actual_helper
    assert verification["helper_combined_sha256"] == actual_helper["combined_sha256"]
    assert actual_helper["combined_sha256"] == module.base.canonical_sha256(
        {key: value for key, value in actual_helper.items() if key != "combined_sha256"}
    )


def test_r662r4_preregistration_is_construction_only_and_scrubbed(
    use_committed_recovery_manifests,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    module = _module()
    use_committed_recovery_manifests(module, module.PREDECESSOR_PREREGISTRATION)
    frozen_root = _frozen_runtime_root(module, monkeypatch, tmp_path)
    payload = module._preregistration_payload(frozen_root)
    assert payload["research_id"] == module.RESEARCH_ID
    assert payload["research_type"] == module.RESEARCH_TYPE
    assert payload["runner"] == module.RUNNER
    assert payload["runner_sha256"] == module.base.sha256(RUNNER)
    assert payload["parameters"]["run_budget"]["counts"]["new"] == 84
    assert payload["parameters"]["recovery_run_budget"] == module.RECOVERY_RUN_BUDGET
    binding = payload["parameters"]["recovery_binding"]
    assert binding["manifest_records"] == module.recovery.recovery_manifest_records(ROOT)
    assert len(binding["manifest_records"]) == 84
    for key, value in module.EVIDENCE_COUNTS.items():
        assert binding[key] == value
    assert binding["predecessor_research_id"] == "R662R3"
    assert binding["predecessor_runner_sha256"] == module.base.sha256(
        ROOT / module.PREDECESSOR_RUNNER
    )
    assert binding["predecessor_preregistration_sha256"] == module.base.verify_sidecar(
        ROOT / module.PREDECESSOR_PREREGISTRATION
    )
    assert binding["predecessor_attempt_sha256"] == module.base.canonical_sha256(
        module._predecessor_attempt(ROOT)
    )
    chain = payload["parameters"]["engineering_failure_chain"]
    assert "r662r3" in chain
    assert not _has_key(chain, "traceback")
    dumped = json.dumps(payload, ensure_ascii=False)
    assert "/Users/" not in dumped
    assert not _has_key(payload, "traceback")
    assert not module.RESULT.exists()
    assert not module.MARKDOWN.exists()


def test_r662r4_render_markdown_states_recovery_budget_semantics() -> None:
    module = _module()
    metrics = _minimal_metrics(module)
    markdown = module.render_markdown(
        metrics,
        research_id=module.RESEARCH_ID,
        generated_at="2026-12-11T00:00:00+08:00",
        known_limits=[],
        negative_knowledge=[],
    )
    assert "# R662R4" in markdown
    assert ("本轮新增正式0，复用原R662 manifest84，复用base12，确定性replay96") in markdown
    assert "新增 84 条" not in markdown
    assert "# R662R3" not in markdown


def test_r662r4_hash_domain_check_separates_prereg_sidecar_and_runner(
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


def test_r662r4_rejects_tampered_runtime_code_file(tmp_path: Path) -> None:
    module = _module()
    target = tmp_path / "backend" / "app" / "backtest" / "engine.py"
    target.parent.mkdir(parents=True)
    target.write_text("engine-v1\n", encoding="utf-8")
    payload = {
        "parameters": {
            "runtime_code_binding": {"files": {"backtest/engine.py": module.base.sha256(target)}}
        }
    }
    collected = module.collect_runtime_code_binding(tmp_path, payload)
    assert collected["backtest/engine.py"]["path"] == "backend/app/backtest/engine.py"

    target.write_text("engine-v2\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="runtime code binding"):
        module.collect_runtime_code_binding(tmp_path, payload)


def test_r662r4_rejects_tampered_helper_runner(tmp_path: Path) -> None:
    module = _module()
    target = tmp_path / "scripts" / "research_r630_fixed_current_universe_evaluation.py"
    target.parent.mkdir(parents=True)
    target.write_text("helper-runner-v1\n", encoding="utf-8")
    payload = {
        "parameters": {"helper_binding": {"runner_sha256": {"r630": module.base.sha256(target)}}}
    }
    collected = module.collect_helper_runner_binding(tmp_path, payload)
    assert collected["r630"]["path"] == (
        "scripts/research_r630_fixed_current_universe_evaluation.py"
    )

    target.write_text("helper-runner-v2\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="helper runner binding"):
        module.collect_helper_runner_binding(tmp_path, payload)


def test_r662r4_rejects_tampered_runtime_input_file(tmp_path: Path) -> None:
    module = _module()
    target = tmp_path / "backend" / "app" / "factors" / "dsl.py"
    target.parent.mkdir(parents=True)
    target.write_text("dsl-v1\n", encoding="utf-8")
    key = "runtime.backend.app.factors.dsl.py"
    payload = {"input_hashes": {key: module.base.sha256(target)}}
    collected = module.collect_runtime_input_binding(tmp_path, payload)
    assert collected[key]["path"] == "backend/app/factors/dsl.py"

    target.write_text("dsl-v2\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="runtime input binding"):
        module.collect_runtime_input_binding(tmp_path, payload)


def test_r662r4_rejects_tampered_helper_binding_document() -> None:
    module = _module()
    actual = module.actual_helper_binding()
    recorded = json.loads(json.dumps(actual))
    recorded["helper_sha256"]["r578._run_window"] = "0" * 64
    with pytest.raises(RuntimeError, match="helper binding"):
        module.validate_helper_binding(recorded, actual)


def test_r662r4_predecessor_attempt_records_p2_without_running_r3() -> None:
    module = _module()
    attempt = module._predecessor_attempt(ROOT)
    assert attempt["research_id"] == "R662R3"
    assert attempt["round"] == "R662R3"
    assert attempt["status"] == "attempt_1_failed_before_result_publication"
    assert attempt["failed_stage"] == "prepublication_review_before_run"
    assert attempt["failure"]["error_type"] == "PrePublicationReviewError"
    assert "P2" in attempt["failure"]["error"]
    assert attempt["attempted_runner_sha256"] == module.base.sha256(
        ROOT / module.PREDECESSOR_RUNNER
    )
    assert attempt["attempted_preregistration_sha256"] == module.base.verify_sidecar(
        ROOT / module.PREDECESSOR_PREREGISTRATION
    )
    assert attempt["impact"] == {"result_published": False}
    assert attempt["run_started"] is False
    assert attempt["traceback"] is None
    assert attempt["not_started_explanation"]
    assert not module.PREDECESSOR_RESULT.exists()
    assert not module.PREDECESSOR_MARKDOWN.exists()


def test_r662r4_assemble_reuses_r662r3_replay_and_base_replay(monkeypatch) -> None:
    module = _module()
    records = [{"key": f"candidate|f{index}|2x"} for index in range(84)]
    replay_calls: list[str] = []

    def fake_replay(binding, record, hs300, equal_weight):
        replay_calls.append(record["key"])
        return {
            "variant": "candidate",
            "window": "f1",
            "cost": "2x",
            "curve": [{"date": "2026-01-01", "equity": 1.0}],
            "trades": [],
            "replay_checks": {"stats_match": True, "trade_count_match": True},
        }

    def fake_base_replay(binding):
        return {
            f"base|w{index}|2x": {
                "replay_checks": {
                    "curve_sha_match": True,
                    "stats_match": True,
                    "trade_count_match": True,
                }
            }
            for index in range(12)
        }

    monkeypatch.setattr(module.prior, "replay_with_metrics", fake_replay)
    monkeypatch.setattr(module.base, "replay_reused_curves", fake_base_replay)
    runs = module.assemble_replayed_runs({"recovery": {"manifest_records": records}}, {}, {})
    assert len(runs) == 96
    assert len(replay_calls) == 84
    summary = module._verification_summary(
        {record["key"]: runs[record["key"]] for record in records},
        {key: value for key, value in runs.items() if key.startswith("base|")},
    )
    assert all(summary.values())


def test_r662r4_publish_path_never_calls_run_with_evidence_or_prior_publish() -> None:
    source = RUNNER.read_text(encoding="utf-8")
    assert "run_with_evidence" not in source
    assert "prior.publish" not in source
    assert "prior.run_with_attempt" not in source


def test_r662r4_preflight_reports_recovery_counts(monkeypatch) -> None:
    module = _module()
    stub = {
        "r662r4_preregistration_sha256": "a" * 64,
        "dependency": {
            "base_runner_sha256": "1" * 64,
            "r662b_recovery_runner_sha256": "2" * 64,
            "r662r2_recovery_runner_sha256": "3" * 64,
            "r662r3_recovery_runner_sha256": "4" * 64,
            "preregistration_binding": {"r662b": {"runner_hash_matches": False}},
        },
        "prepared": {"score_fingerprint": "b" * 64},
        "runtime_binding": {
            "runtime_code_files": {"a": {}},
            "helper_runner_files": {"b": {}},
            "runtime_input_files": {"c": {}},
            "helper_combined_sha256": "d" * 64,
        },
    }
    monkeypatch.setattr(module, "_verify", lambda root=ROOT: stub)
    payload = module.preflight(ROOT)
    assert payload["status"] == "pass"
    assert payload["new_formal_run_count"] == 0
    assert payload["reused_original_formal_run_count"] == 84
    assert payload["reused_base_run_count"] == 12
    assert payload["replay_runs"] == 96
    assert payload["runtime_code_files_verified"] == 1
    assert payload["helper_runner_files_verified"] == 1
    assert payload["runtime_input_files_verified"] == 1
