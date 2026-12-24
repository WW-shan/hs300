from __future__ import annotations

import hashlib
import json
from pathlib import Path


def test_grandfather_manifest_matches_frozen_runner_hashes() -> None:
    root = Path(__file__).resolve().parents[2]
    path = root / "data/factor_research/research/research_contract_grandfather_2026-11-24.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["count"] == len(payload["rows"])
    assert payload["rows"]
    for row in payload["rows"]:
        runner = root / row["path"]
        assert runner.is_file(), row["path"]
        assert hashlib.sha256(runner.read_bytes()).hexdigest() == row["sha256"], row["path"]
        assert row["disposition"] == "legacy_grandfathered"
    sidecar = path.with_name(path.name + ".sha256")
    assert sidecar.read_text(encoding="ascii").split()[0] == hashlib.sha256(path.read_bytes()).hexdigest()


def _policy() -> dict:
    return {
        "active_version": None,
        "orders_generated": False,
        "paper_target_generated": False,
        "production_enabled": False,
    }


def _prereg(**updates):
    payload = {
        "schema_version": 1,
        "research_id": "R-GBM-TEST-001",
        "research_type": "synthetic_market_stress",
        "question": "Does the signal survive a synthetic market?",
        "hypothesis": "Signal performance is not only drift.",
        "study_scope": "research_only",
        "runner": "scripts/research_gbm_market_stress.py",
        "runner_sha256": "a" * 64,
        "data_source": "synthetic_gbm",
        "input_hashes": {},
        "parameters": {"paths": 4},
        "sample": {"start": "2022-01-01", "end": "2026-11-20"},
        "execution": {
            "matching": "open_t+1",
            "cost_multiplier": 2,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "synthetic_model": {
            "model": "geometric_brownian_motion",
            "parameters": {"annual_drift": 0.05, "annual_volatility": 0.2},
            "seed": 20261124,
            "path_count": 4,
            "benchmark": "same_path_equal_weight",
        },
        "gates": {"beat_equal_weight": True},
        "falsification_checks": ["seeded_path_replay"],
        "output_policy": _policy(),
        "created_at": "2026-11-24T00:00:00Z",
    }
    payload.update(updates)
    return payload


def _result(**updates):
    payload = {
        "schema_version": 1,
        "research_id": "R-GBM-TEST-001",
        "research_type": "synthetic_market_stress",
        "runner": "scripts/research_gbm_market_stress.py",
        "runner_sha256": "a" * 64,
        "preregistration_sha256": "b" * 64,
        "generated_at": "2026-11-24T01:00:00Z",
        "conclusion": "inconclusive",
        "gate_results": {"beat_equal_weight": True},
        "metrics": {"paths": 4},
        "source_result_hashes": [],
        "formal_evidence": None,
        "known_limits": ["synthetic paths do not establish live performance"],
        "negative_knowledge": [],
        "output_policy": _policy(),
    }
    payload.update(updates)
    return payload


def test_execution_context_accepts_optional_cost_stress_and_warning() -> None:
    from app.factor_research.research_contract import ResearchPreregistration

    payload = _prereg(
        execution={
            "matching": "open_t+1",
            "cost_multiplier": 2,
            "cost_stress_multiplier": 3,
            "cost_warning_multiplier": 5,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        }
    )
    prereg = ResearchPreregistration.model_validate(payload)
    assert prereg.execution.cost_stress_multiplier == 3
    assert prereg.execution.cost_warning_multiplier == 5


def test_execution_context_rejects_non_increasing_cost_multipliers() -> None:
    from app.factor_research.research_contract import ResearchPreregistration

    payload = _prereg(
        execution={
            "matching": "open_t+1",
            "cost_multiplier": 2,
            "cost_stress_multiplier": 1.5,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        }
    )
    try:
        ResearchPreregistration.model_validate(payload)
    except ValueError:
        return
    raise AssertionError("cost stress multiplier must be at least the baseline")


def test_research_preregistration_rejects_execution_outputs() -> None:
    from app.factor_research.research_contract import ResearchPreregistration

    payload = _prereg(output_policy={**_policy(), "active_version": 1})
    try:
        ResearchPreregistration.model_validate(payload)
    except ValueError:
        return
    raise AssertionError("active_version must be rejected")


def test_synthetic_market_stress_requires_seed_paths_and_benchmark() -> None:
    from app.factor_research.research_contract import ResearchPreregistration

    payload = _prereg()
    payload["synthetic_model"] = {
        "model": "geometric_brownian_motion",
        "parameters": {"annual_drift": 0.05},
        "seed": 1,
        "path_count": 1,
        "benchmark": "",
    }
    try:
        ResearchPreregistration.model_validate(payload)
    except ValueError:
        return
    raise AssertionError("synthetic market contract must require paths and benchmark")


def test_project_formal_rejects_leverage_and_excess_exposure() -> None:
    from app.factor_research.research_contract import ResearchPreregistration

    payload = _prereg(
        research_type="project_formal",
        data_source="project",
        synthetic_model=None,
        execution={
            "matching": "close_t",
            "cost_multiplier": 1,
            "leverage": "allowed",
            "max_exposure_pct": 1.5,
        },
    )
    try:
        ResearchPreregistration.model_validate(payload)
    except ValueError:
        return
    raise AssertionError("formal project execution must be unlevered open_t+1 at 2x cost")


def test_result_requires_matching_preregistration_hash() -> None:
    from app.factor_research.research_contract import (
        ResearchPreregistration,
        ResearchResultEnvelope,
        validate_result_for_preregistration,
    )

    prereg = ResearchPreregistration.model_validate(_prereg())
    result = ResearchResultEnvelope.model_validate(_result())
    errors = validate_result_for_preregistration(
        prereg, result, preregistration_sha256="c" * 64
    )
    assert "preregistration_sha256 mismatch" in errors


def test_project_formal_result_requires_all_formal_evidence() -> None:
    from app.factor_research.research_contract import ResearchResultEnvelope

    payload = _result(
        research_type="project_formal",
        formal_evidence={
            "persistence": "saved",
            "lookahead": "failed",
            "execution_timing": "passed",
        },
    )
    try:
        ResearchResultEnvelope.model_validate(payload)
    except ValueError:
        return
    raise AssertionError("project_formal evidence must pass all three audits")


def test_diagnostic_result_cannot_claim_formal_admission() -> None:
    from app.factor_research.research_contract import ResearchResultEnvelope

    payload = _result(
        research_type="diagnostic_simulation",
        conclusion="admitted_for_research",
        known_limits=["hand-written simulation"],
    )
    try:
        ResearchResultEnvelope.model_validate(payload)
    except ValueError:
        return
    raise AssertionError("diagnostic simulation must not be admitted")


def test_non_return_result_cannot_publish_return_metrics() -> None:
    from app.factor_research.research_contract import ResearchResultEnvelope

    payload = _result(
        research_type="non_return_research",
        metrics={"annual_return": 0.2},
    )
    try:
        ResearchResultEnvelope.model_validate(payload)
    except ValueError:
        return
    raise AssertionError("non-return research must reject return metrics")


def _write_prereg(tmp_path: Path):
    import hashlib
    import json

    from app.factor_research.research_contract import ResearchPreregistration

    runner = tmp_path / "scripts/research_gbm_market_stress.py"
    runner.parent.mkdir(parents=True, exist_ok=True)
    runner.write_text("# runner\n", encoding="utf-8")
    prereg_path = tmp_path / "data/factor_research/research/r-gbm-test-001_preregistration.json"
    prereg_path.parent.mkdir(parents=True, exist_ok=True)
    payload = _prereg()
    payload["runner"] = "scripts/research_gbm_market_stress.py"
    payload["runner_sha256"] = hashlib.sha256(runner.read_bytes()).hexdigest()
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    prereg_path.write_text(raw, encoding="utf-8")
    prereg_path.with_name(prereg_path.name + ".sha256").write_text(
        hashlib.sha256(raw.encode()).hexdigest() + "  " + prereg_path.name + "\n",
        encoding="ascii",
    )
    return prereg_path, ResearchPreregistration.model_validate(payload)


def _result_for_prereg(prereg_path: Path, **updates):
    from app.factor_research.research_contract import ResearchResultEnvelope

    prereg_payload = json.loads(prereg_path.read_text(encoding="utf-8"))
    result_payload = _result(**updates)
    result_payload["preregistration_sha256"] = hashlib.sha256(
        prereg_path.read_bytes()
    ).hexdigest()
    result_payload["runner_sha256"] = prereg_payload["runner_sha256"]
    return ResearchResultEnvelope.model_validate(result_payload)


def test_publish_rejects_cross_document_mismatch_without_artifacts(tmp_path: Path) -> None:
    from app.factor_research.research_contract import (
        ResearchResultEnvelope,
        publish_research_artifacts,
    )

    prereg_path, _ = _write_prereg(tmp_path)
    result = ResearchResultEnvelope.model_validate(_result(preregistration_sha256="b" * 64))
    target = tmp_path / "data/factor_research/research/r-gbm-test-001_result.json"
    try:
        publish_research_artifacts(
            tmp_path,
            preregistration_path=prereg_path,
            result=result,
            markdown="# result\n",
            operation="research_contract_test",
        )
    except ValueError as exc:
        assert "preregistration_sha256 mismatch" in str(exc)
    else:
        raise AssertionError("cross-document mismatch must fail closed")
    assert not target.exists()
    assert not target.with_name(target.name + ".sha256").exists()
    assert not target.with_name("r-gbm-test-001_result.md").exists()


def test_publish_refuses_existing_result(tmp_path: Path) -> None:
    from app.factor_research.research_contract import (
        publish_research_artifacts,
    )

    prereg_path, _prereg_model = _write_prereg(tmp_path)
    result = _result_for_prereg(prereg_path)
    target = tmp_path / "data/factor_research/research/r-gbm-test-001_result.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("{}\n", encoding="utf-8")
    try:
        publish_research_artifacts(
            tmp_path,
            preregistration_path=prereg_path,
            result=result,
            markdown="# result\n",
            operation="research_contract_test",
        )
    except FileExistsError:
        return
    raise AssertionError("publish must refuse an existing result")


def test_republish_same_bytes_is_idempotent(tmp_path: Path) -> None:

    from app.factor_research.research_contract import (
        publish_research_artifacts,
    )

    prereg_path, _prereg_model = _write_prereg(tmp_path)
    result = _result_for_prereg(prereg_path)
    first = publish_research_artifacts(
        tmp_path,
        preregistration_path=prereg_path,
        result=result,
        markdown="# result\n",
        operation="research_contract_test",
    )
    second = publish_research_artifacts(
        tmp_path,
        preregistration_path=prereg_path,
        result=result,
        markdown="# result\n",
        operation="research_contract_test",
    )
    assert first.result_sha256 == second.result_sha256
    assert first.ledger_record_id == second.ledger_record_id


def test_publish_uses_identical_json_metrics_for_result_and_ledger(
    tmp_path: Path,
) -> None:
    from datetime import date

    from app.factor_research.ledger import ResearchLedger
    from app.factor_research.research_contract import (
        publish_research_artifacts,
    )

    prereg_path, _ = _write_prereg(tmp_path)
    result = _result_for_prereg(
        prereg_path,
        metrics={"coverage": {"last_observed_date": date(2026, 11, 5)}},
    )

    published = publish_research_artifacts(
        tmp_path,
        preregistration_path=prereg_path,
        result=result,
        markdown="# result\n",
        operation="research_contract_date_metrics_test",
    )

    stored_result = json.loads(published.result_path.read_text(encoding="utf-8"))
    record = next(
        row
        for row in ResearchLedger(tmp_path).records()
        if row.record_id == published.ledger_record_id
    )
    assert stored_result["metrics"] == record.metrics
    assert record.metrics["coverage"]["last_observed_date"] == "2026-11-05"
    ResearchLedger(tmp_path).verify()


def test_replaced_result_bytes_fail_closed(tmp_path: Path) -> None:
    from app.factor_research.research_contract import (
        publish_research_artifacts,
    )

    prereg_path, _ = _write_prereg(tmp_path)
    result = _result_for_prereg(prereg_path)
    first = publish_research_artifacts(
        tmp_path,
        preregistration_path=prereg_path,
        result=result,
        markdown="# result\n",
        operation="research_contract_test",
    )
    first.result_path.write_text("{}\n", encoding="utf-8")
    try:
        publish_research_artifacts(
            tmp_path,
            preregistration_path=prereg_path,
            result=result,
            markdown="# result\n",
            operation="research_contract_test",
        )
    except ValueError:
        return
    raise AssertionError("immutable result drift must fail closed")


def _load_audit_module():
    import importlib.util
    import sys

    root = Path(__file__).resolve().parents[2]
    path = root / "scripts/audit_research_contract.py"
    spec = importlib.util.spec_from_file_location("audit_research_contract_contract", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _fixture_root(tmp_path: Path, runner_text: str) -> Path:
    runner = tmp_path / "scripts/research_contract_fixture.py"
    runner.parent.mkdir(parents=True, exist_ok=True)
    runner.write_text(runner_text, encoding="utf-8")
    research = tmp_path / "data/factor_research/research"
    research.mkdir(parents=True, exist_ok=True)
    manifest = {
        "schema_version": 1,
        "generated_at": "2026-11-24",
        "count": 0,
        "rows": [],
    }
    (research / "research_contract_grandfather_2026-11-24.json").write_text(
        json.dumps(manifest), encoding="utf-8"
    )
    trials = tmp_path / "data/factor_research/trials"
    trials.mkdir(parents=True, exist_ok=True)
    registry = {
        "schema_version": 1,
        "registry_epoch": "2026-11-30",
        "scope": "fixture",
        "historical_policy": "fixture",
        "created_at": "2026-11-30T00:00:00Z",
    }
    registry_raw = json.dumps(registry, sort_keys=True) + "\n"
    registry_path = trials / "registry.json"
    registry_path.write_text(registry_raw, encoding="utf-8")
    registry_path.with_name("registry.json.sha256").write_text(
        hashlib.sha256(registry_raw.encode()).hexdigest() + "  registry.json\n",
        encoding="ascii",
    )
    return runner


def test_contract_audit_rejects_new_undeclared_runner(tmp_path: Path) -> None:
    module = _load_audit_module()
    _fixture_root(tmp_path, "# fresh runner\n")
    payload = module.audit_repository(tmp_path)
    assert payload["errors"] == ["contract_declarations_missing:scripts/research_contract_fixture.py"]


def test_contract_audit_malformed_helper_reaches_retained_failed_attempt(
    tmp_path: Path,
) -> None:
    module = _load_audit_module()
    runner = _fixture_root(
        tmp_path,
        'RESEARCH_TYPE = "statistical_screen"\n'
        'RESEARCH_PREREGISTRATION = "data/factor_research/research/helper_failure_preregistration.json"\n',
    )
    research = tmp_path / "data/factor_research/research"
    runner_hash = hashlib.sha256(runner.read_bytes()).hexdigest()
    prereg = research / "helper_failure_preregistration.json"
    prereg_payload = _prereg(
        research_id="HELPER-FAILURE",
        research_type="statistical_screen",
        runner="scripts/research_contract_fixture.py",
        runner_sha256=runner_hash,
        data_source="project_fixture",
        input_hashes={"fixture": "0" * 64},
        parameters={
            "standard_validation": {
                "suite_version": "v1",
                "gbm": {"status": "not_applicable", "required": False},
                "parameter_mc": {"status": "not_applicable", "required": False},
            },
            "bound_research_helpers": {
                "scripts/research_contract_fixture.py": runner_hash,
            },
        },
    )
    # The owner retains its failed-attempt digest; the malformed helper can
    # share the same script path without replacing that digest with its own.
    prereg_payload["parameters"]["bound_research_helpers"][
        "scripts/research_contract_fixture.py"
    ] = "malformed-helper-metadata"
    prereg.write_text(json.dumps(prereg_payload), encoding="utf-8")
    prereg.with_name(prereg.name + ".sha256").write_text(
        hashlib.sha256(prereg.read_bytes()).hexdigest() + "  " + prereg.name + "\n",
        encoding="ascii",
    )
    attempt = research / "helper_failure_attempt.json"
    attempt.write_text(
        json.dumps(
            {
                "status": "attempt_1_failed_before_result_publication",
                "attempted_preregistration": (
                    "data/factor_research/research/helper_failure_preregistration.json"
                ),
                "attempted_preregistration_sha256": hashlib.sha256(
                    prereg.read_bytes()
                ).hexdigest(),
                "attempted_runner_sha256": runner_hash,
                "impact": {"result_published": False},
            }
        ),
        encoding="utf-8",
    )
    attempt.with_name(attempt.name + ".sha256").write_text(
        hashlib.sha256(attempt.read_bytes()).hexdigest() + "  " + attempt.name + "\n",
        encoding="ascii",
    )

    payload = module.audit_repository(tmp_path)

    assert payload["errors"] == []
    assert payload["gates"]["failed_attempt"] == 1


def test_malformed_helper_with_distinct_file_resolves_owner_attempt(
    tmp_path: Path,
) -> None:
    module = _load_audit_module()
    owner = _fixture_root(
        tmp_path,
        'RESEARCH_TYPE = "statistical_screen"\n'
        'RESEARCH_PREREGISTRATION = "data/factor_research/research/helper_failure_preregistration.json"\n',
    )
    helper = tmp_path / "scripts/research_distinct_helper.py"
    helper.write_text(
        'RESEARCH_CONTRACT_HELPER_FOR = "data/factor_research/research/helper_failure_preregistration.json"\n',
        encoding="utf-8",
    )
    owner_hash = hashlib.sha256(owner.read_bytes()).hexdigest()
    research = tmp_path / "data/factor_research/research"
    prereg = research / "helper_failure_preregistration.json"
    prereg.write_text(
        json.dumps(
            _prereg(
                research_id="HELPER-FAILURE",
                research_type="statistical_screen",
                runner="scripts/research_contract_fixture.py",
                runner_sha256=owner_hash,
                data_source="project_fixture",
                input_hashes={"fixture": "0" * 64},
                parameters={
                    "standard_validation": {
                        "suite_version": "v1",
                        "gbm": {"status": "not_applicable", "required": False},
                        "parameter_mc": {"status": "not_applicable", "required": False},
                    },
                    "bound_research_helpers": {module._relative(tmp_path, helper): "malformed"},
                },
            )
        ),
        encoding="utf-8",
    )
    attempt = research / "helper_failure_attempt.json"
    attempt.write_text(
        json.dumps(
            {
                "status": "attempt_1_failed_before_result_publication",
                "attempted_preregistration": (
                    "data/factor_research/research/helper_failure_preregistration.json"
                ),
                "attempted_preregistration_sha256": hashlib.sha256(prereg.read_bytes()).hexdigest(),
                "attempted_runner_sha256": owner_hash,
                "impact": {"result_published": False},
            }
        ),
        encoding="utf-8",
    )
    attempt.with_name(attempt.name + ".sha256").write_text(
        hashlib.sha256(attempt.read_bytes()).hexdigest() + "  " + attempt.name + "\n",
        encoding="ascii",
    )
    prereg.with_name(prereg.name + ".sha256").write_text(
        hashlib.sha256(prereg.read_bytes()).hexdigest() + "  " + prereg.name + "\n",
        encoding="ascii",
    )
    payload = module.audit_repository(tmp_path)
    assert payload["errors"] == []
    rows = {row["path"]: row for row in payload["runners"]}
    assert rows["scripts/research_contract_fixture.py"]["status"] == "failed_attempt"
    assert rows["scripts/research_distinct_helper.py"]["status"] == "failed_attempt"

    # Break only the retained attempt's owner hash. A fresh malformed helper
    # may not silently discard this other integrity error during fallback.
    attempt_payload = json.loads(attempt.read_text(encoding="utf-8"))
    attempt_payload["attempted_runner_sha256"] = "f" * 64
    attempt.write_text(json.dumps(attempt_payload), encoding="utf-8")
    attempt.with_name(attempt.name + ".sha256").write_text(
        hashlib.sha256(attempt.read_bytes()).hexdigest() + "  " + attempt.name + "\n",
        encoding="ascii",
    )
    drift = module.audit_repository(tmp_path)
    assert "failed_attempt_runner_hash_mismatch:" + module._relative(tmp_path, attempt) in drift["errors"]


def test_malformed_helper_without_retained_attempt_stays_invalid(
    tmp_path: Path,
) -> None:
    module = _load_audit_module()
    runner = _fixture_root(
        tmp_path,
        'RESEARCH_TYPE = "statistical_screen"\n'
        'RESEARCH_PREREGISTRATION = "data/factor_research/research/helper_failure_preregistration.json"\n',
    )
    research = tmp_path / "data/factor_research/research"
    prereg = research / "helper_failure_preregistration.json"
    prereg.write_text(
        json.dumps(
            _prereg(
                research_id="HELPER-FAILURE",
                research_type="statistical_screen",
                runner="scripts/research_contract_fixture.py",
                runner_sha256=hashlib.sha256(runner.read_bytes()).hexdigest(),
                data_source="project_fixture",
                input_hashes={"fixture": "0" * 64},
                parameters={
                    "standard_validation": {
                        "suite_version": "v1",
                        "gbm": {"status": "not_applicable", "required": False},
                        "parameter_mc": {"status": "not_applicable", "required": False},
                    },
                    "bound_research_helpers": {
                        "scripts/research_contract_fixture.py": "malformed-helper-metadata",
                    },
                },
            )
        ),
        encoding="utf-8",
    )
    prereg.with_name(prereg.name + ".sha256").write_text(
        hashlib.sha256(prereg.read_bytes()).hexdigest() + "  " + prereg.name + "\n",
        encoding="ascii",
    )

    payload = module.audit_repository(tmp_path)

    assert payload["errors"] == [
        "bound_helper_invalid:scripts/research_contract_fixture.py"
    ]
    assert payload["runners"][0]["status"] == "contract_invalid"


def test_r666_helper_amendment_preserves_statistical_screen_type() -> None:
    module = _load_audit_module()

    payload = module.audit_repository(Path(__file__).resolve().parents[2])

    rows = {row["path"]: row for row in payload["runners"]}
    helper = rows["scripts/research_r666_etf_share_state_stats.py"]
    assert helper["research_type"] == "statistical_screen"
    assert helper["preregistration"] == (
        "data/factor_research/research/r666_etf_share_state_screen_preregistration.json"
    )
    assert helper["status"] == "failed_attempt"
    r666_errors = [
        error
        for error in payload["errors"]
        if (
            "r666" in error
            and not error.startswith("preregistration_missing:")
            and not error.startswith("preregistration_runner_hash_mismatch:")
            and "r666b" not in error
        )
    ]
    assert r666_errors == []


def test_versioned_monthly_nav_replays_have_evidence_local_bindings() -> None:
    module = _load_audit_module()
    root = Path(__file__).resolve().parents[2]

    payload = module.audit_repository(root)

    rows = {row["path"]: row for row in payload["runners"]}
    expected = {
        "data/strategies/ai/.iterations/ai_hs300_multi_factor_rank/evidence/run_r343_gold_trend_proxy_v2.py",
        "data/strategies/ai/.iterations/ai_hs300_multi_factor_rank/evidence/run_r344_extended_window_v2.py",
        "data/strategies/ai/.iterations/ai_hs300_multi_factor_rank/evidence/run_r349_defensive_dual_momentum_v2.py",
    }
    assert payload["errors"] == []
    assert {path for path, row in rows.items() if row["status"] == "versioned_replay_helper"} >= expected
    assert all(rows[path]["contract_required"] is False for path in expected)


def test_descriptive_failed_attempt_does_not_scan_recovery_suffixes(
    tmp_path: Path,
) -> None:
    module = _load_audit_module()
    research = tmp_path / "research"
    research.mkdir()
    prereg = research / "r666_state_preregistration.json"
    runner = tmp_path / "scripts/r666_state_fixture.py"
    runner.parent.mkdir(parents=True, exist_ok=True)
    runner.write_text("RUNNER_VERSION = 1\n", encoding="utf-8")
    active_runner_hash = hashlib.sha256(runner.read_bytes()).hexdigest()
    prereg.write_text(
        json.dumps({"runner": module._relative(tmp_path, runner)}), encoding="utf-8"
    )
    prereg_hash = hashlib.sha256(prereg.read_bytes()).hexdigest()
    for name, attempted_runner_hash in (
        ("r666_state_attempt.json", active_runner_hash),
        ("r666b_attempt1_failure.json", "c" * 64),
    ):
        path = research / name
        path.write_text(
            json.dumps(
                {
                    "status": "attempt_1_failed_before_result_publication",
                    "attempted_preregistration": module._relative(tmp_path, prereg),
                    "attempted_preregistration_sha256": prereg_hash,
                    "attempted_runner_sha256": attempted_runner_hash,
                    "impact": {"result_published": False},
                }
            ),
            encoding="utf-8",
        )
        path.with_name(path.name + ".sha256").write_text(
            hashlib.sha256(path.read_bytes()).hexdigest() + "  " + name + "\n",
            encoding="ascii",
        )

    matched, errors = module._failed_attempt_errors(
        tmp_path, module._relative(tmp_path, prereg), active_runner_hash
    )

    assert matched is True
    assert errors == []
    successor = research / "r666b_state_preregistration.json"
    successor.write_text(json.dumps({"runner_sha256": "f" * 64}), encoding="utf-8")
    matched, errors = module._failed_attempt_errors(
        tmp_path, module._relative(tmp_path, successor), "f" * 64
    )
    assert matched is False
    assert errors == []


def test_failed_attempt_yields_to_same_frozen_runner_publication() -> None:
    module = _load_audit_module()

    payload = module.audit_repository(Path(__file__).resolve().parents[2])

    rows = {row["path"]: row for row in payload["runners"]}
    assert rows["scripts/research_r666f_etf_share_state_recovery.py"]["status"] == (
        "contract_valid"
    )
    event = json.loads(
        (
            Path(__file__).resolve().parents[2]
            / "data/factor_research/research/r666f_etf_share_state_screen_attempt.json"
        ).read_text(encoding="utf-8")
    )
    assert event["status"] == "attempt_ledger_rollback_before_same_frozen_runner_publication"
    assert event["impact"]["partial_artifacts_remaining"] is False
    assert event["published_result_sha256"] == hashlib.sha256(
        (
            Path(__file__).resolve().parents[2]
            / "data/factor_research/research/r666f_etf_share_state_screen_result.json"
        ).read_bytes()
    ).hexdigest()
    assert not any("r666f" in error for error in payload["errors"])


def test_contract_audit_accepts_exact_grandfather_and_rejects_drift(tmp_path: Path) -> None:
    module = _load_audit_module()
    runner = _fixture_root(tmp_path, "# frozen runner\n")
    research = tmp_path / "data/factor_research/research"
    manifest = {
        "schema_version": 1,
        "generated_at": "2026-11-24",
        "count": 1,
        "rows": [{
            "path": "scripts/research_contract_fixture.py",
            "sha256": hashlib.sha256(runner.read_bytes()).hexdigest(),
            "disposition": "legacy_grandfathered",
            "reason": "fixture",
        }],
    }
    (research / "research_contract_grandfather_2026-11-24.json").write_text(
        json.dumps(manifest), encoding="utf-8"
    )
    assert module.audit_repository(tmp_path)["errors"] == []
    runner.write_text("# changed runner\n", encoding="utf-8")
    assert module.audit_repository(tmp_path)["errors"] == [
        "grandfathered_runner_changed:scripts/research_contract_fixture.py",
        "contract_declarations_missing:scripts/research_contract_fixture.py",
    ]


def _write_declaration_amendment(
    tmp_path: Path,
    *,
    runner: Path,
    prereg_path: Path,
    with_sidecar: bool = True,
) -> Path:
    research = tmp_path / "data/factor_research/research"
    amendment = research / "research_contract_declaration_amendment.json"
    payload = {
        "schema_version": 1,
        "generated_at": "2026-11-29",
        "count": 1,
        "rows": [
            {
                "path": runner.relative_to(tmp_path).as_posix(),
                "sha256": hashlib.sha256(runner.read_bytes()).hexdigest(),
                "research_type": "statistical_screen",
                "preregistration": prereg_path.relative_to(tmp_path).as_posix(),
                "reason": "Declaration added after immutable publication; research logic unchanged.",
            }
        ],
    }
    raw = json.dumps(payload, sort_keys=True, indent=2) + "\n"
    amendment.write_text(raw, encoding="utf-8")
    side = amendment.with_name(amendment.name + ".sha256")
    if with_sidecar:
        side.write_text(
            hashlib.sha256(raw.encode()).hexdigest() + "  " + amendment.name + "\n",
            encoding="ascii",
        )
    else:
        side.unlink(missing_ok=True)
    return amendment


def _write_contract_result(
    research: Path,
    *,
    prereg_path: Path,
    runner: Path,
) -> None:
    result_path = research / "r-audit_result.json"
    markdown_path = research / "r-audit_result.md"
    result = _result(
        research_type="statistical_screen",
        preregistration_sha256=hashlib.sha256(prereg_path.read_bytes()).hexdigest(),
        runner=runner.relative_to(research.parents[2]).as_posix(),
        runner_sha256=hashlib.sha256(runner.read_bytes()).hexdigest(),
        metrics={"coverage": 1.0},
        conclusion="inconclusive",
    )
    result_raw = json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    result_path.write_text(result_raw, encoding="utf-8")
    result_path.with_name(result_path.name + ".sha256").write_text(
        hashlib.sha256(result_raw.encode()).hexdigest() + "  " + result_path.name + "\n",
        encoding="ascii",
    )
    markdown_path.write_text("result\n", encoding="utf-8")
    markdown_path.with_name(markdown_path.name + ".sha256").write_text(
        hashlib.sha256(b"result\n").hexdigest() + "  " + markdown_path.name + "\n",
        encoding="ascii",
    )


def _fixture_declaration_amendment(tmp_path: Path):
    module = _load_audit_module()
    runner = _fixture_root(tmp_path, "# immutable published runner\n")
    research = tmp_path / "data/factor_research/research"
    prereg_path = research / "r-audit_preregistration.json"
    payload = _prereg(
        research_type="statistical_screen",
        data_source="project",
        synthetic_model=None,
        input_hashes={"input": "a" * 64},
        runner=runner.relative_to(tmp_path).as_posix(),
        runner_sha256=hashlib.sha256(runner.read_bytes()).hexdigest(),
    )
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    prereg_path.write_text(raw, encoding="utf-8")
    prereg_path.with_name(prereg_path.name + ".sha256").write_text(
        hashlib.sha256(raw.encode()).hexdigest() + "  " + prereg_path.name + "\n",
        encoding="ascii",
    )
    _write_contract_result(research, prereg_path=prereg_path, runner=runner)
    amendment = _write_declaration_amendment(
        tmp_path, runner=runner, prereg_path=prereg_path
    )
    return module, runner, prereg_path, amendment


def test_contract_audit_accepts_sidecar_bound_declaration_amendment(tmp_path: Path) -> None:
    module, _runner, _prereg_path, _amendment = _fixture_declaration_amendment(tmp_path)
    payload = module.audit_repository(tmp_path)
    assert payload["errors"] == []
    assert payload["runners"][0]["status"] == "contract_valid"
    assert payload["runners"][0]["preregistration"].endswith("r-audit_preregistration.json")


def test_contract_audit_rejects_declaration_amendment_runner_drift(tmp_path: Path) -> None:
    module, runner, _prereg_path, _amendment = _fixture_declaration_amendment(tmp_path)
    runner.write_text("# changed after declaration\n", encoding="utf-8")
    payload = module.audit_repository(tmp_path)
    assert payload["errors"] == [
        "declaration_amendment_runner_hash_mismatch:scripts/research_contract_fixture.py",
        "contract_declarations_missing:scripts/research_contract_fixture.py",
    ]


def test_contract_audit_rejects_declaration_amendment_without_sidecar(tmp_path: Path) -> None:
    module, runner, prereg_path, _amendment = _fixture_declaration_amendment(tmp_path)
    _write_declaration_amendment(
        tmp_path, runner=runner, prereg_path=prereg_path, with_sidecar=False
    )
    payload = module.audit_repository(tmp_path)
    assert "declaration_amendment_sidecar_invalid:data/factor_research/research/research_contract_declaration_amendment.json" in payload["errors"]
    assert "contract_declarations_missing:scripts/research_contract_fixture.py" in payload["errors"]


def test_declaration_amendment_does_not_waive_other_new_runner(tmp_path: Path) -> None:
    module, _runner, _prereg_path, _amendment = _fixture_declaration_amendment(tmp_path)
    other = tmp_path / "scripts/research_other_fixture.py"
    other.write_text("# another undeclared runner\n", encoding="utf-8")
    payload = module.audit_repository(tmp_path)
    assert payload["errors"] == [
        "contract_declarations_missing:scripts/research_other_fixture.py"
    ]


def test_r566_declaration_amendment_matches_frozen_runner() -> None:
    from app.factor_research.research_contract import ResearchPreregistration

    root = Path(__file__).resolve().parents[2]
    amendment_path = (
        root
        / "data/factor_research/research/research_contract_declaration_amendment.json"
    )
    payload = json.loads(amendment_path.read_text(encoding="utf-8"))
    assert payload["schema_version"] == 1
    assert payload["count"] == len(payload["rows"])
    amendment_rows = {item["path"]: item for item in payload["rows"]}
    assert len(amendment_rows) == len(payload["rows"])
    # Later declarations may be appended without removing the original entries.
    original_paths = {
        "scripts/research_r566_intraday_overnight_structure.py",
        "scripts/research_r662_final_recovery.py",
        "scripts/research_r662a_incremental_factor_recovery.py",
        "scripts/research_r662b_incremental_factor_recovery.py",
        "scripts/research_r666_etf_share_state_stats.py",
        "scripts/research_r666b_etf_share_state_recovery.py",
        "scripts/research_r667_financial_increment_stats.py",
    }
    assert original_paths <= amendment_rows.keys()
    row = amendment_rows["scripts/research_r566_intraday_overnight_structure.py"]
    runner = root / row["path"]
    prereg = root / row["preregistration"]
    assert row["path"] == "scripts/research_r566_intraday_overnight_structure.py"
    assert row["sha256"] == hashlib.sha256(runner.read_bytes()).hexdigest()
    assert row["sha256"] == "42db761dfa89174e2eff143bf42f75e0cca208bbd9478e6dd5a3c69fe35d2e02"
    assert row["research_type"] == "statistical_screen"
    assert json.loads(prereg.read_text(encoding="utf-8"))["runner_sha256"] == row["sha256"]
    for runner_path, declaration in amendment_rows.items():
        for field in ("sha256", "research_type", "preregistration", "reason"):
            assert isinstance(declaration[field], str) and declaration[field], runner_path
        assert declaration["sha256"] == hashlib.sha256(
            (root / runner_path).read_bytes()
        ).hexdigest(), runner_path
        if runner_path not in original_paths:
            prereg_path = root / declaration["preregistration"]
            prereg_side = prereg_path.with_name(prereg_path.name + ".sha256")
            assert prereg_side.read_text(encoding="ascii").split()[0] == hashlib.sha256(
                prereg_path.read_bytes()
            ).hexdigest(), runner_path
            registered = ResearchPreregistration.model_validate_json(prereg_path.read_bytes())
            assert registered.runner == runner_path
            assert registered.runner_sha256 == declaration["sha256"]
            assert registered.research_type == declaration["research_type"]
    for runner_path in (
        "scripts/research_r662_final_recovery.py",
        "scripts/research_r662a_incremental_factor_recovery.py",
        "scripts/research_r662b_incremental_factor_recovery.py",
    ):
        row = amendment_rows[runner_path]
        assert row["research_type"] == "diagnostic_simulation"
        assert row["sha256"] == hashlib.sha256(
            (root / runner_path).read_bytes()
        ).hexdigest()
    side = amendment_path.with_name(amendment_path.name + ".sha256")
    assert side.read_text(encoding="ascii").split()[0] == hashlib.sha256(
        amendment_path.read_bytes()
    ).hexdigest()

    ledger_path = (
        root
        / "data/factor_research/research/research_asset_ledger_2026-11-30_v77.json"
    )
    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    amendment_rows = [
        item
        for item in ledger["rows"]
        if item.get("path") == amendment_path.relative_to(root).as_posix()
    ]
    assert amendment_rows == [
        {
            "kind": "research_contract_amendment",
            "path": "data/factor_research/research/research_contract_declaration_amendment.json",
            # This historical ledger remains bound to the pre-R662 amendment
            # bytes; publishing the new declaration must not rewrite it.
            "sha256": "3b94f50bbad9932f4ebce081a12b79657fa683403efa1521f5d7237e44752b48",
            "status": "valid",
            "disposition": "keep",
        }
    ]


def test_contract_audit_accepts_complete_new_contract(tmp_path: Path) -> None:
    module = _load_audit_module()
    runner = _fixture_root(
        tmp_path,
        'RESEARCH_TYPE = "non_return_research"\n'
        'RESEARCH_PREREGISTRATION = "data/factor_research/research/r-audit_preregistration.json"\n',
    )
    research = tmp_path / "data/factor_research/research"
    prereg_path = research / "r-audit_preregistration.json"
    payload = _prereg(
        research_type="non_return_research",
        data_source="project",
        synthetic_model=None,
        input_hashes={"input": "a" * 64},
        runner="scripts/research_contract_fixture.py",
        runner_sha256=hashlib.sha256(runner.read_bytes()).hexdigest(),
    )
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    prereg_path.write_text(raw, encoding="utf-8")
    prereg_path.with_name(prereg_path.name + ".sha256").write_text(
        hashlib.sha256(raw.encode()).hexdigest() + "  " + prereg_path.name + "\n",
        encoding="ascii",
    )
    result_path = research / "r-audit_result.json"
    markdown_path = research / "r-audit_result.md"
    result = _result(
        research_type="non_return_research",
        preregistration_sha256=hashlib.sha256(raw.encode()).hexdigest(),
        runner="scripts/research_contract_fixture.py",
        runner_sha256=hashlib.sha256(runner.read_bytes()).hexdigest(),
        metrics={"coverage": 1.0},
        conclusion="inconclusive",
    )
    result_raw = json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    result_path.write_text(result_raw, encoding="utf-8")
    result_path.with_name(result_path.name + ".sha256").write_text(
        hashlib.sha256(result_raw.encode()).hexdigest() + "  " + result_path.name + "\n",
        encoding="ascii",
    )
    markdown_path.write_text("result\n", encoding="utf-8")
    markdown_path.with_name(markdown_path.name + ".sha256").write_text(
        hashlib.sha256(b"result\n").hexdigest() + "  " + markdown_path.name + "\n",
        encoding="ascii",
    )
    payload = module.audit_repository(tmp_path)
    assert payload["errors"] == []
    assert payload["runners"][0]["status"] == "contract_valid"


_SCRIPT_HELPER_LOADER = '''
import importlib.util
import sys
from pathlib import Path


def _load_module(name: str):
    path = Path(__file__).resolve().parents[1] / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module
'''


def _fixture_standard_contract(
    tmp_path: Path,
    *,
    runner_source: str,
    helper_sources: dict[str, str] | None = None,
    bound_helpers: tuple[str, ...] = (),
):
    module = _load_audit_module()
    runner = _fixture_root(tmp_path, "")
    research = tmp_path / "data/factor_research/research"
    prereg_path = research / "r-audit_preregistration.json"
    helper_paths: dict[str, Path] = {}
    for name, source in (helper_sources or {}).items():
        helper_path = tmp_path / "scripts" / f"{name}.py"
        helper_path.write_text(source, encoding="utf-8")
        helper_paths[name] = helper_path
    runner.write_text(
        'RESEARCH_TYPE = "non_return_research"\n'
        f'RESEARCH_PREREGISTRATION = "{prereg_path.relative_to(tmp_path).as_posix()}"\n'
        + runner_source,
        encoding="utf-8",
    )
    parameters = {
        "standard_validation": _standard_validation_declaration(
            gbm={"required": False}
        )
    }
    if bound_helpers:
        parameters["source_artifact_binding"] = {
            name: {
                "runner_sha256": hashlib.sha256(helper_paths[name].read_bytes()).hexdigest()
            }
            for name in bound_helpers
        }
    payload = _prereg(
        research_type="non_return_research",
        data_source="project",
        synthetic_model=None,
        input_hashes={"input": "a" * 64},
        runner=runner.relative_to(tmp_path).as_posix(),
        runner_sha256=hashlib.sha256(runner.read_bytes()).hexdigest(),
        created_at="2026-11-29T00:00:00Z",
        parameters=parameters,
    )
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    prereg_path.write_text(raw, encoding="utf-8")
    prereg_path.with_name(prereg_path.name + ".sha256").write_text(
        hashlib.sha256(raw.encode()).hexdigest() + "  " + prereg_path.name + "\n",
        encoding="ascii",
    )
    result_path = research / "r-audit_result.json"
    markdown_path = research / "r-audit_result.md"
    result = _result(
        research_type="non_return_research",
        generated_at="2026-11-29T01:00:00Z",
        preregistration_sha256=hashlib.sha256(raw.encode()).hexdigest(),
        runner=runner.relative_to(tmp_path).as_posix(),
        runner_sha256=hashlib.sha256(runner.read_bytes()).hexdigest(),
        metrics={"coverage": 1.0, "standard_validation": _standard_validation_ok()},
        conclusion="inconclusive",
    )
    result_raw = json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    result_path.write_text(result_raw, encoding="utf-8")
    result_path.with_name(result_path.name + ".sha256").write_text(
        hashlib.sha256(result_raw.encode()).hexdigest() + "  " + result_path.name + "\n",
        encoding="ascii",
    )
    markdown_path.write_text("result\n", encoding="utf-8")
    markdown_path.with_name(markdown_path.name + ".sha256").write_text(
        hashlib.sha256(b"result\n").hexdigest() + "  " + markdown_path.name + "\n",
        encoding="ascii",
    )
    return module, helper_paths


def test_contract_audit_accepts_direct_standard_parameter_call(tmp_path: Path) -> None:
    module, _helper_paths = _fixture_standard_contract(
        tmp_path,
        runner_source='''
from app.factor_research.standard_parameter_mc import select_standard_parameter


def _parameter_mc_diagnostic(points):
    return select_standard_parameter(points, {})


_parameter_mc_diagnostic([])
''',
    )
    assert module.audit_repository(tmp_path)["errors"] == []


def test_contract_audit_accepts_declared_bound_helper_without_marker(
    tmp_path: Path,
) -> None:
    module, helper_paths = _fixture_standard_contract(
        tmp_path,
        runner_source=(
            "from app.factor_research.standard_parameter_mc import select_standard_parameter\n"
            "def _parameter_mc_diagnostic(points):\n"
            "    return select_standard_parameter(points, {})\n"
            "_parameter_mc_diagnostic([])\n"
        ),
        helper_sources={
            "research_contract_audit_config": (
                'RESEARCH_TYPE = "non_return_research"\n'
                'RESEARCH_PREREGISTRATION = "data/factor_research/research/r-audit_preregistration.json"\n'
                "VALUE = 2\n"
            )
        },
    )
    helper = helper_paths["research_contract_audit_config"]
    prereg_path = tmp_path / "data/factor_research/research/r-audit_preregistration.json"
    payload = json.loads(prereg_path.read_text(encoding="utf-8"))
    payload["parameters"]["bound_research_helpers"] = {
        helper.relative_to(tmp_path).as_posix(): {
            "owner_research_id": payload["research_id"],
            "role": "fixed study configuration",
            "sha256": hashlib.sha256(helper.read_bytes()).hexdigest(),
        }
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    prereg_path.write_text(raw, encoding="utf-8")
    prereg_path.with_name(prereg_path.name + ".sha256").write_text(
        hashlib.sha256(raw.encode()).hexdigest() + "  " + prereg_path.name + "\n",
        encoding="ascii",
    )
    result_path = tmp_path / "data/factor_research/research/r-audit_result.json"
    result_payload = json.loads(result_path.read_text(encoding="utf-8"))
    result_payload["preregistration_sha256"] = hashlib.sha256(raw.encode()).hexdigest()
    result_raw = json.dumps(result_payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    result_path.write_text(result_raw, encoding="utf-8")
    result_path.with_name(result_path.name + ".sha256").write_text(
        hashlib.sha256(result_raw.encode()).hexdigest() + "  " + result_path.name + "\n",
        encoding="ascii",
    )
    result = module.audit_repository(tmp_path)
    assert result["errors"] == []
    rows = {row["path"]: row for row in result["runners"]}
    assert rows["scripts/research_contract_audit_config.py"]["status"] == "contract_valid"


def test_contract_audit_accepts_hash_bound_script_helper_delegation(tmp_path: Path) -> None:
    module, _helper_paths = _fixture_standard_contract(
        tmp_path,
        runner_source=_SCRIPT_HELPER_LOADER
        + '''
def _r649c():
    return _load_module("contract_audit_helper")


def _run():
    return _r649c()._parameter_mc_diagnostic([])


_run()
''',
        helper_sources={
            "contract_audit_helper": '''
from app.factor_research.standard_parameter_mc import select_standard_parameter


def _select(points):
    return select_standard_parameter(points, {})


def _parameter_mc_diagnostic(points):
    return _select(points)
'''
        },
        bound_helpers=("contract_audit_helper",),
    )
    assert module.audit_repository(tmp_path)["errors"] == []


def test_contract_audit_rejects_unbound_script_helper_delegation(tmp_path: Path) -> None:
    module, _helper_paths = _fixture_standard_contract(
        tmp_path,
        runner_source=_SCRIPT_HELPER_LOADER
        + '''
def _r649c():
    return _load_module("contract_audit_helper")


def _run():
    return _r649c()._parameter_mc_diagnostic([])


_run()
''',
        helper_sources={
            "contract_audit_helper": '''
from app.factor_research.standard_parameter_mc import select_standard_parameter


def _parameter_mc_diagnostic(points):
    return select_standard_parameter(points, {})
'''
        },
    )
    payload = module.audit_repository(tmp_path)
    assert payload["errors"] == [
        "standard_parameter_mc_call_missing:scripts/research_contract_fixture.py"
    ]


def test_contract_audit_rejects_dynamic_helper_delegation(tmp_path: Path) -> None:
    module, _helper_paths = _fixture_standard_contract(
        tmp_path,
        runner_source=_SCRIPT_HELPER_LOADER
        + '''
def _r649c():
    return _load_module("contract_audit_helper")


def _run():
    return getattr(_r649c(), "_parameter_mc_diagnostic")([])


_run()
''',
        helper_sources={
            "contract_audit_helper": '''
from app.factor_research.standard_parameter_mc import select_standard_parameter


def _parameter_mc_diagnostic(points):
    return select_standard_parameter(points, {})
'''
        },
        bound_helpers=("contract_audit_helper",),
    )
    payload = module.audit_repository(tmp_path)
    assert payload["errors"] == [
        "standard_parameter_mc_call_missing:scripts/research_contract_fixture.py"
    ]


def test_contract_audit_rejects_text_only_standard_parameter_mention(tmp_path: Path) -> None:
    module, _helper_paths = _fixture_standard_contract(
        tmp_path,
        runner_source='''
NOTE = "select_standard_parameter("


def _run():
    return NOTE


_run()
''',
    )
    payload = module.audit_repository(tmp_path)
    assert payload["errors"] == [
        "standard_parameter_mc_call_missing:scripts/research_contract_fixture.py"
    ]


def test_contract_audit_handles_recursive_helper_cycle_without_accepting_it(
    tmp_path: Path,
) -> None:
    module, _helper_paths = _fixture_standard_contract(
        tmp_path,
        runner_source=_SCRIPT_HELPER_LOADER
        + '''
def _r649c():
    return _load_module("contract_audit_helper")


def _run():
    return _r649c()._parameter_mc_diagnostic([])


_run()
''',
        helper_sources={
            "contract_audit_helper": '''
def _parameter_mc_diagnostic(points):
    return _parameter_mc_diagnostic(points)
'''
        },
        bound_helpers=("contract_audit_helper",),
    )
    payload = module.audit_repository(tmp_path)
    assert payload["errors"] == [
        "standard_parameter_mc_call_missing:scripts/research_contract_fixture.py"
    ]


def _fixture_failed_attempt(
    tmp_path: Path,
    *,
    with_sidecar: bool = True,
    with_published_result: bool = False,
    attempted_preregistration: str | None = None,
):
    module = _load_audit_module()
    runner = _fixture_root(
        tmp_path,
        'RESEARCH_TYPE = "statistical_screen"\n'
        'RESEARCH_PREREGISTRATION = "data/factor_research/research/r-audit_event_drift_preregistration.json"\n',
    )
    research = tmp_path / "data/factor_research/research"
    prereg_path = research / "r-audit_event_drift_preregistration.json"
    prereg_raw = json.dumps(
        {
            "schema_version": 1,
            "runner": module._relative(tmp_path, runner),
            "runner_sha256": hashlib.sha256(runner.read_bytes()).hexdigest(),
        },
        sort_keys=True,
    ) + "\n"
    prereg_path.write_text(prereg_raw, encoding="utf-8")
    prereg_path.with_name(prereg_path.name + ".sha256").write_text(
        hashlib.sha256(prereg_raw.encode()).hexdigest() + "  " + prereg_path.name + "\n",
        encoding="ascii",
    )
    failure_path = research / "r-audit_attempt1_contract_failure.json"
    failure = {
        "status": "attempt_1_failed_before_result_publication",
        "attempted_preregistration": attempted_preregistration
        or "data/factor_research/research/r-audit_event_drift_preregistration.json",
        "attempted_preregistration_sha256": hashlib.sha256(prereg_raw.encode()).hexdigest(),
        "attempted_runner_sha256": hashlib.sha256(runner.read_bytes()).hexdigest(),
        "impact": {"result_published": False},
    }
    failure_raw = json.dumps(failure, sort_keys=True) + "\n"
    failure_path.write_text(failure_raw, encoding="utf-8")
    if with_sidecar:
        failure_path.with_name(failure_path.name + ".sha256").write_text(
            hashlib.sha256(failure_raw.encode()).hexdigest() + "  " + failure_path.name + "\n",
            encoding="ascii",
        )
    if with_published_result:
        (research / "r-audit_event_drift_result.json").write_text("{}\n", encoding="utf-8")
    return module, research


def test_contract_audit_accepts_bound_failed_attempt(tmp_path: Path) -> None:
    module, _research = _fixture_failed_attempt(tmp_path)
    payload = module.audit_repository(tmp_path)
    assert payload["errors"] == []
    assert payload["runners"][0]["status"] == "failed_attempt"
    assert payload["gates"]["failed_attempt"] == 1


def test_contract_audit_accepts_factor_reuse_attempt_suffix(tmp_path: Path) -> None:
    module, research = _fixture_failed_attempt(tmp_path)
    old = research / "r-audit_attempt1_contract_failure.json"
    new = research / "r-audit_event_drift_attempt.json"
    old.rename(new)
    old.with_name(old.name + ".sha256").rename(new.with_name(new.name + ".sha256"))
    sidecar = new.with_name(new.name + ".sha256")
    sidecar.write_text(sidecar.read_text().replace(old.name, new.name), encoding="ascii")
    payload = module.audit_repository(tmp_path)
    assert payload["errors"] == []
    assert payload["runners"][0]["status"] == "failed_attempt"


def test_contract_audit_rejects_failed_attempt_without_sidecar(tmp_path: Path) -> None:
    module, _research = _fixture_failed_attempt(tmp_path, with_sidecar=False)
    payload = module.audit_repository(tmp_path)
    assert payload["runners"][0]["status"] == "contract_invalid"
    assert "failed_attempt_sidecar_invalid:data/factor_research/research/r-audit_attempt1_contract_failure.json" in payload["errors"]


def test_contract_audit_accepts_bound_published_amendment(tmp_path: Path) -> None:
    module, research = _fixture_failed_attempt(tmp_path, with_sidecar=True)
    attempt_path = research / "r-audit_attempt1_contract_failure.json"
    attempt = json.loads(attempt_path.read_text(encoding="utf-8"))
    attempt["status"] = "attempt_results_published_then_runner_cleanup_failed_after_result_publication"
    attempt["amended_runner_sha256"] = attempt["attempted_runner_sha256"]
    attempt["published_result_sha256"] = hashlib.sha256(b"{}\n").hexdigest()
    attempt["superseded_by_research_id"] = "R999A"
    attempt_raw = json.dumps(attempt, sort_keys=True) + "\n"
    attempt_path.write_text(attempt_raw, encoding="utf-8")
    attempt_path.with_name(attempt_path.name + ".sha256").write_text(
        hashlib.sha256(attempt_raw.encode()).hexdigest() + "  " + attempt_path.name + "\n",
        encoding="ascii",
    )
    # The immutable result is present, unlike a failed-before-publication attempt.
    (research / "r-audit_event_drift_result.json").write_text("{}\n", encoding="utf-8")
    (research / "r-audit_event_drift_result.md").write_text("result\n", encoding="utf-8")
    for name in ("r-audit_event_drift_result.json", "r-audit_event_drift_result.md"):
        path = research / name
        path.with_name(path.name + ".sha256").write_text(
            hashlib.sha256(path.read_bytes()).hexdigest() + "  " + path.name + "\n",
            encoding="ascii",
        )
    payload = module.audit_repository(tmp_path)
    assert payload["runners"][0]["status"] == "published_amendment"
    assert payload["errors"] == []

def test_contract_audit_rejects_failed_attempt_with_published_result(tmp_path: Path) -> None:
    module, _research = _fixture_failed_attempt(tmp_path, with_published_result=True)
    payload = module.audit_repository(tmp_path)
    assert payload["runners"][0]["status"] == "contract_invalid"
    assert "failed_attempt_has_published_result:data/factor_research/research/r-audit_attempt1_contract_failure.json" in payload["errors"]


def test_contract_audit_rejects_failed_attempt_bound_to_wrong_preregistration(tmp_path: Path) -> None:
    module, _research = _fixture_failed_attempt(
        tmp_path,
        attempted_preregistration="data/factor_research/research/r-other_preregistration.json",
    )
    payload = module.audit_repository(tmp_path)
    assert payload["runners"][0]["status"] == "contract_invalid"
    assert payload["gates"]["failed_attempt"] == 0
    assert any(error.startswith("preregistration_invalid:") for error in payload["errors"])


def test_contract_audit_script_is_gated_in_ci() -> None:
    root = Path(__file__).resolve().parents[2]
    workflow = (root / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert "uv run --frozen python ../scripts/audit_research_contract.py" in workflow


def test_standard_rules_reference_machine_contract_and_synthetic_type() -> None:
    root = Path(__file__).resolve().parents[2]
    rules = json.loads(
        (root / "data/factor_research/research/research_standard_rules_2026-11-24.json").read_text(
            encoding="utf-8"
        )
    )
    assert rules["contract_spec"] == "docs/superpowers/specs/2026-11-24-research-contract-design.md"
    assert rules["grandfather_manifest"].endswith("research_contract_grandfather_2026-11-24.json")
    assert "synthetic_market_stress" in rules["research_types"]
    assert "synthetic_model" in rules["mandatory_fields"]["synthetic_market_stress"]


def _standard_validation_ok() -> dict:
    return {
        "schema_version": 1,
        "suite_version": "v1",
        "gbm": {
            "status": "complete",
            "path_count": 100,
            "scenarios": 4,
            "cost_multipliers": [2, 3, 5],
            "same_path_benchmark": True,
            "deterministic_replay": True,
            "no_leverage": True,
            "max_exposure": 0.99,
        },
        "parameter_mc": {
            "status": "fixed_frozen",
            "reason": "final parameters inherited from R550",
            "recent_used_for_selection": False,
        },
        "artifacts": [
            {"kind": "gbm_distribution", "path": "a.png", "sha256": "a" * 64},
            {"kind": "gbm_constraints", "path": "b.png", "sha256": "b" * 64},
        ],
    }


def test_new_project_formal_result_requires_standard_validation() -> None:
    from app.factor_research.research_contract import ResearchResultEnvelope

    payload = _result(
        research_type="project_formal",
        generated_at="2026-11-29T00:00:00Z",
        formal_evidence={
            "persistence": "saved",
            "lookahead": "passed",
            "execution_timing": "passed",
        },
        metrics={},
    )
    try:
        ResearchResultEnvelope.model_validate(payload)
    except ValueError:
        return
    raise AssertionError("new project_formal result must include standard_validation")


def test_new_project_formal_result_rejects_leveraged_standard_validation() -> None:
    from app.factor_research.research_contract import ResearchResultEnvelope

    receipt = _standard_validation_ok()
    receipt["gbm"]["max_exposure"] = 1.2
    payload = _result(
        research_type="project_formal",
        generated_at="2026-11-29T00:00:00Z",
        formal_evidence={
            "persistence": "saved",
            "lookahead": "passed",
            "execution_timing": "passed",
        },
        metrics={"standard_validation": receipt},
    )
    try:
        ResearchResultEnvelope.model_validate(payload)
    except ValueError:
        return
    raise AssertionError("standard_validation must enforce exposure constraints")


def test_new_non_formal_result_requires_explicit_standard_applicability() -> None:
    from app.factor_research.research_contract import ResearchResultEnvelope

    payload = _result(
        research_type="statistical_screen",
        generated_at="2026-11-29T00:00:00Z",
        metrics={"coverage": 0.9},
    )
    try:
        ResearchResultEnvelope.model_validate(payload)
    except ValueError:
        return
    raise AssertionError("new results must explicitly declare standard validation applicability")


def _standard_validation_declaration(**updates) -> dict:
    payload = {
        "suite_version": "v1",
        "gbm": {"required": True, "path_count": 100},
        "parameter_mc": {"required": True, "selection_policy": "train_select_validation_confirm"},
    }
    payload.update(updates)
    return payload


def test_new_project_formal_preregistration_requires_standard_suite_declaration() -> None:
    from app.factor_research.research_contract import ResearchPreregistration

    payload = _prereg(
        research_type="project_formal",
        data_source="project",
        synthetic_model=None,
        created_at="2026-11-29T00:00:00Z",
        execution={
            "matching": "open_t+1",
            "cost_multiplier": 2,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        parameters={},
    )
    try:
        ResearchPreregistration.model_validate(payload)
    except ValueError:
        return
    raise AssertionError("new project_formal preregistration must declare standard_validation")


def test_new_project_formal_preregistration_accepts_standard_suite_declaration() -> None:
    from app.factor_research.research_contract import ResearchPreregistration

    payload = _prereg(
        research_type="project_formal",
        data_source="project",
        synthetic_model=None,
        created_at="2026-11-29T00:00:00Z",
        execution={
            "matching": "open_t+1",
            "cost_multiplier": 2,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        parameters={"standard_validation": _standard_validation_declaration()},
    )
    ResearchPreregistration.model_validate(payload)


def test_publish_attachments_are_sidecar_bound(tmp_path: Path) -> None:
    from app.factor_research.research_contract import (
        publish_research_artifacts,
    )

    prereg_path, _ = _write_prereg(tmp_path)
    result = _result_for_prereg(prereg_path)
    published = publish_research_artifacts(
        tmp_path,
        preregistration_path=prereg_path,
        result=result,
        markdown="# result\n",
        operation="research_contract_attachments_test",
        attachments=[("standard_validation.png", b"\x89PNG\r\n\x1a\nfixture")],
    )
    attachment = published.result_path.with_name("standard_validation.png")
    sidecar = attachment.with_name(attachment.name + ".sha256")
    assert attachment.read_bytes() == b"\x89PNG\r\n\x1a\nfixture"
    assert sidecar.read_text().split()[0] == hashlib.sha256(attachment.read_bytes()).hexdigest()
