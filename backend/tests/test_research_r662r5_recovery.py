from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest
import test_research_r662r4_recovery as r4_fixture

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r662r5_recovery.py"
R4_RUNNER = ROOT / "scripts/research_r662r4_recovery.py"
R4_PREREG = ROOT / "data/factor_research/research/r662r4_recovery_preregistration.json"
R4_RUNNER_SHA256 = "ec5434eb8d695a9157f846feef4e7a8273a45b07f5e573cf3c5927b5c9b6cd62"
R4_PREREG_SHA256 = "ceced82abbbbc138c2cc5bb10025bd6bf92552fdcf726c601564a0ab15a09148"


def _module():
    assert RUNNER.is_file(), f"missing R662R5 runner: {RUNNER}"
    spec = importlib.util.spec_from_file_location("research_r662r5_recovery_test", RUNNER)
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
        "original_experiment_run_budget": {
            **module.base.run_plan(),
            "semantics": "original_r662_design_only_not_recovery_execution_budget",
        },
        "run_budget_semantics": dict(module.RUN_BUDGET_SEMANTICS),
        "recovery_run_budget": dict(module.RECOVERY_RUN_BUDGET),
    }


def _has_key(value, key: str) -> bool:
    if isinstance(value, dict):
        return key in value or any(_has_key(item, key) for item in value.values())
    if isinstance(value, list):
        return any(_has_key(item, key) for item in value)
    return False


def test_r662r5_identity_paths_and_evidence_counts_are_recovery_round() -> None:
    module = _module()
    assert module.RESEARCH_ID == "R662R5"
    assert module.RESEARCH_TYPE == "diagnostic_simulation"
    assert module.RUNNER == "scripts/research_r662r5_recovery.py"
    assert module.PREDECESSOR_RESEARCH_ID == "R662R4"
    assert module.PREDECESSOR_RUNNER == "scripts/research_r662r4_recovery.py"
    assert module.RESEARCH_PREREGISTRATION.endswith("r662r5_recovery_preregistration.json")
    assert module.PREDECESSOR_PREREGISTRATION.endswith("r662r4_recovery_preregistration.json")
    assert module.PREDECESSOR_ATTEMPT_REL.endswith("r662r4_attempt1_failure.json")
    assert module.RESULT != module.PREDECESSOR_RESULT
    assert module.EVIDENCE_COUNTS == {
        "new_formal_run_count": 0,
        "reused_original_formal_run_count": 84,
        "reused_base_run_count": 12,
        "replay_count": 96,
        "new_return_runs_executed": 0,
    }
    budget = module.RECOVERY_RUN_BUDGET
    assert budget["scope"] == "recovery_replay_only"
    assert budget["original_r662_historical_manifest_count"] == 84
    assert budget["new_formal_run_count"] == 0
    assert budget["reused_original_formal_run_count"] == 84
    assert budget["reused_base_run_count"] == 12
    assert budget["replay_count"] == 96
    assert budget["new_return_runs_executed"] == 0


def test_r662r4_runner_and_preregistration_bytes_are_frozen() -> None:
    module = _module()
    assert module.base.sha256(R4_RUNNER) == R4_RUNNER_SHA256
    assert module.base.verify_sidecar(R4_PREREG) == R4_PREREG_SHA256


def test_r662r5_binds_base_r662b_r2_r3_and_r4_actual_runner_bytes() -> None:
    module = _module()
    dependency = module._runner_dependency_binding(ROOT)
    assert dependency["base_runner"] == module.base.RUNNER
    assert dependency["r662b_recovery_runner"] == module.recovery.RUNNER
    assert dependency["r662r2_recovery_runner"] == module.r662r2.RUNNER
    assert dependency["r662r3_recovery_runner"] == module.r662r3.RUNNER
    assert dependency["r662r4_recovery_runner"] == module.r4.RUNNER
    for name, relative in (
        ("base", module.base.RUNNER),
        ("r662b", module.recovery.RUNNER),
        ("r662r2", module.r662r2.RUNNER),
        ("r662r3", module.r662r3.RUNNER),
        ("r662r4", module.r4.RUNNER),
    ):
        entry = dependency["runner_dependencies"][name]
        assert entry == {
            "path": relative,
            "sha256": module.base.sha256(ROOT / relative),
        }
        binding = dependency["preregistration_binding"][name]
        assert binding["sha256"] == module.base.verify_sidecar(ROOT / binding["path"])
        if name == "r662b":
            # R662B failed against its own preregistration; the mismatch is
            # recorded explicitly instead of being rewritten away.
            assert binding["runner_hash_matches"] is False
        else:
            assert binding["runner_hash_matches"] is True


def test_r662r5_known_limits_remove_stale_new_84_budget_sentence() -> None:
    module = _module()
    limits = module._known_limits()
    joined = "\n".join(limits)
    assert "新增 84 条正式回测" not in joined
    assert "新增84条正式回测" not in joined
    assert "新增 84 条" not in joined
    assert "原 R662 历史计划产生 84 条 manifest" in joined
    assert "R662R5 本轮正式回测新增 0 条" in joined
    assert "复用原 84 条 manifest 与 base 12 条" in joined
    assert "96 次确定性 replay" in joined
    # Genuine full-window cost, selection and validation-confirmation limits remain.
    assert any("5x 成本只在 full 窗" in item for item in limits)
    assert any("选择只用 F1/F2/F3 2x train" in item for item in limits)
    assert any("validation 只确认、不回选" in item for item in limits)
    assert any("固定当前 283 只 HS300 成分池" in item for item in limits)


def test_r662r5_preregistration_has_explicit_original_and_recovery_budget_semantics(
    use_committed_recovery_manifests,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    module = _module()
    use_committed_recovery_manifests(module, module.PREDECESSOR_PREREGISTRATION)
    frozen_root = r4_fixture._frozen_runtime_root(module.r4, monkeypatch, tmp_path)
    payload = module._preregistration_payload(frozen_root)
    original = json.loads((ROOT / module.base.RESEARCH_PREREGISTRATION).read_text())
    assert payload["research_id"] == module.RESEARCH_ID
    assert payload["research_type"] == module.RESEARCH_TYPE
    assert payload["runner"] == module.RUNNER
    assert payload["runner_sha256"] == module.base.sha256(RUNNER)
    assert payload["parameters"]["known_limits"] == module._known_limits()
    assert payload["gates"]["known_limits"] == module._known_limits()
    dumped = json.dumps(payload, ensure_ascii=False)
    assert "新增 84 条正式回测" not in dumped
    assert "/Users/" not in dumped
    assert not _has_key(payload, "traceback")

    # parameters.run_budget is the untouched original R662 design, not the
    # recovery execution budget.
    assert payload["parameters"]["run_budget"] == original["parameters"]["run_budget"]
    assert (
        payload["parameters"]["run_budget_semantics"]["parameters_run_budget"]
        == "original_r662_design_only_not_recovery_execution_budget"
    )
    assert payload["parameters"]["recovery_run_budget"] == module.RECOVERY_RUN_BUDGET

    # Factor definitions, directions, weights, windows, costs and selection
    # remain byte-for-byte the original R662 design.
    for key in (
        "candidates",
        "candidate_factor_binding",
        "candidate_source",
        "outer_windows",
        "windows",
        "reuse_binding",
        "score",
        "score_binding",
        "selection_protocol",
        "validation_policy",
        "coverage_policy",
        "execution",
        "run_budget",
        "standard_validation",
        "portfolio_binding_required",
        "prepared_matrix_binding",
        "runtime_code_binding",
    ):
        assert payload["parameters"][key] == original["parameters"][key]

    runtime = payload["parameters"]["runtime_binding_verification"]
    assert runtime == module.collect_binding_manifest(frozen_root)
    assert runtime["verified_before_freeze"] is True
    assert runtime["verified_every_preflight"] is True
    assert len(runtime["runtime_code_files"]) == 10
    assert len(runtime["helper_runner_files"]) == 9
    assert len(runtime["runtime_input_files"]) == 19

    recovery = payload["parameters"]["recovery_binding"]
    assert recovery["manifest_records"] == module.recovery.recovery_manifest_records(ROOT)
    assert len(recovery["manifest_records"]) == 84
    assert recovery["predecessor_research_id"] == "R662R4"
    assert recovery["predecessor_runner_sha256"] == R4_RUNNER_SHA256
    assert recovery["predecessor_preregistration_sha256"] == R4_PREREG_SHA256
    assert recovery["r662r4_recovery_runner_sha256"] == R4_RUNNER_SHA256
    assert recovery["r662r4_recovery_preregistration_sha256"] == R4_PREREG_SHA256
    assert recovery["predecessor_attempt_sha256"] == module.base.canonical_sha256(
        module._predecessor_attempt(ROOT)
    )
    for key, value in module.EVIDENCE_COUNTS.items():
        assert recovery[key] == value
    chain = payload["parameters"]["engineering_failure_chain"]
    assert "r662r4" in chain
    assert chain["r662r4"]["failed_stage"] == "prepublication_review_before_run"
    assert not _has_key(chain, "traceback")


def test_r662r4_attempt_records_only_prepublication_budget_p2() -> None:
    module = _module()
    attempt_path = ROOT / module.PREDECESSOR_ATTEMPT_REL
    sidecar = attempt_path.with_name(attempt_path.name + ".sha256")
    assert attempt_path.is_file()
    assert sidecar.read_text(encoding="ascii").split()[0] == module.base.sha256(attempt_path)
    attempt = module._predecessor_attempt(ROOT)
    assert attempt["research_id"] == "R662R4"
    assert attempt["round"] == "R662R4"
    assert attempt["status"] == "attempt_1_failed_before_result_publication"
    assert attempt["failed_stage"] == "prepublication_review_before_run"
    assert attempt["failure"]["error_type"] == "PrePublicationReviewError"
    assert "P2" in attempt["failure"]["error"]
    detail = attempt["failure"]["detail"]
    assert "known_limits" in detail
    assert "run_budget" in detail
    assert "84" in detail
    assert "0" in detail
    assert attempt["attempted_runner_sha256"] == R4_RUNNER_SHA256
    assert attempt["attempted_preregistration_sha256"] == R4_PREREG_SHA256
    assert attempt["r662r4_recovery_runner_sha256"] == R4_RUNNER_SHA256
    assert attempt["r662r4_recovery_preregistration_sha256"] == R4_PREREG_SHA256
    assert attempt["impact"] == {"result_published": False}
    assert attempt["run_started"] is False
    assert attempt["traceback"] is None
    assert attempt["not_started_explanation"]
    dumped = json.dumps(attempt, ensure_ascii=False)
    assert "/Users/" not in dumped
    assert not module.PREDECESSOR_RESULT.exists()
    assert not module.PREDECESSOR_MARKDOWN.exists()


def test_r662r5_render_markdown_renders_actual_known_limits_and_full_profiles() -> None:
    module = _module()
    metrics = _minimal_metrics(module)
    limits = module._known_limits()
    markdown = module.render_markdown(
        metrics,
        research_id=module.RESEARCH_ID,
        generated_at="2026-12-11T00:00:00+08:00",
        known_limits=limits,
        negative_knowledge=["negative knowledge"],
    )
    assert "# R662R5" in markdown
    assert "# R662R4" not in markdown
    assert "本轮新增正式0，复用原R662 manifest84，复用base12，确定性replay96" in markdown
    assert "新增 84 条" not in markdown
    assert "## 全窗 2x 画像" in markdown
    assert "## 成本压力（全窗）" in markdown
    assert "## 选择与确认" in markdown
    for item in limits:
        assert item in markdown
    assert "run_budget" not in metrics


def test_r662r5_hash_domain_check_separates_prereg_sidecar_and_runner(tmp_path: Path) -> None:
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


def test_r662r5_assemble_reuses_r4_replay_and_base_replay(monkeypatch) -> None:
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

    monkeypatch.setattr(module, "replay_with_metrics", fake_replay)
    monkeypatch.setattr(module.base, "replay_reused_curves", fake_base_replay)
    runs = module.assemble_replayed_runs({"recovery": {"manifest_records": records}}, {}, {})
    assert len(runs) == 96
    assert len(replay_calls) == 84
    summary = module._verification_summary(
        {record["key"]: runs[record["key"]] for record in records},
        {key: value for key, value in runs.items() if key.startswith("base|")},
    )
    assert all(summary.values())


def test_r662r5_publish_path_never_calls_run_with_evidence_or_r4_publish() -> None:
    source = RUNNER.read_text(encoding="utf-8")
    assert "run_with_evidence" not in source
    assert "r4.publish" not in source
    assert "r4.run_with_attempt" not in source
    assert "prior.publish" not in source


def test_r662r5_preflight_reports_recovery_counts_and_r4_binding(monkeypatch) -> None:
    module = _module()
    stub = {
        "r662r5_preregistration_sha256": "a" * 64,
        "dependency": {
            "base_runner_sha256": "1" * 64,
            "r662b_recovery_runner_sha256": "2" * 64,
            "r662r2_recovery_runner_sha256": "3" * 64,
            "r662r3_recovery_runner_sha256": "4" * 64,
            "r662r4_recovery_runner_sha256": "5" * 64,
            "r662r4_recovery_preregistration_sha256": "6" * 64,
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
    assert payload["r662r4_preflight_failure_bound"] is True
    assert payload["r662r4_runner_sha256"] == "5" * 64
    assert payload["runtime_code_files_verified"] == 1
    assert payload["helper_runner_files_verified"] == 1
    assert payload["runtime_input_files_verified"] == 1
    assert payload["recovery_run_budget"] == module.RECOVERY_RUN_BUDGET
    assert payload["run_budget_semantics"]["recovery_execution_budget"] == "recovery_run_budget"


def test_r662r5_declares_conformance_mapping_and_research_contract() -> None:
    source = RUNNER.read_text(encoding="utf-8")
    assert 'RESEARCH_TYPE = "diagnostic_simulation"' in source
    assert (
        'RESEARCH_PREREGISTRATION = "data/factor_research/research/r662r5_recovery_preregistration.json"'
        in source
    )
    audit_source = (ROOT / "scripts/audit_research_conformance.py").read_text(encoding="utf-8")
    assert '"scripts/research_r662r5_recovery.py": "diagnostic_custom_simulation"' in audit_source
