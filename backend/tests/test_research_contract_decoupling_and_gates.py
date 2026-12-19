from __future__ import annotations

import importlib.util
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from app.factor_research import research_contract
from app.factor_research.research_contract import (
    PROSPECTIVE_FORMAL_GOVERNANCE_EFFECTIVE_AT,
    ResearchPreregistration,
    _resolve_repository_root,
)

ROOT = Path(__file__).resolve().parents[2]


def _preregistration(
    *,
    research_type: str = "project_formal",
    created_at: datetime = PROSPECTIVE_FORMAL_GOVERNANCE_EFFECTIVE_AT,
    parameters: dict[str, Any] | None = None,
    gates: dict[str, Any] | None = None,
    data_source: str = "project",
    input_hashes: dict[str, str] | None = None,
    runner: str = "scripts/research_contract_gate_test.py",
) -> ResearchPreregistration:
    standard_validation = {
        "suite_version": "v1",
        "gbm": {"required": True, "path_count": 100},
        "parameter_mc": {"required": False},
    }
    if parameters is None:
        parameters = {
            "standard_validation": standard_validation,
            "trial_family_id": "R-test-family",
        }
    else:
        parameters = {"standard_validation": standard_validation, **parameters}
        parameters["standard_validation"] = {
            **standard_validation,
            **parameters.get("standard_validation", {}),
        }
    if gates is None:
        gates = {}
    payload = {
        "schema_version": 1,
        "research_id": "R-CONTRACT-GATE-TEST",
        "research_type": research_type,
        "question": "Does the rule hold?",
        "hypothesis": "The rule can be tested.",
        "study_scope": "research_only",
        "runner": runner,
        "runner_sha256": "a" * 64,
        "data_source": data_source,
        "input_hashes": input_hashes or {},
        "parameters": parameters,
        "sample": {},
        "execution": {
            "matching": "open_t+1",
            "cost_multiplier": 2,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "synthetic_model": None,
        "gates": gates,
        "falsification_checks": [],
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
        "created_at": created_at,
    }
    return ResearchPreregistration.model_validate(payload)


def _audit_module():
    path = ROOT / "scripts/audit_research_contract.py"
    spec = importlib.util.spec_from_file_location("research_contract_audit_test", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("relative_path", [
    "data/factor_research/research/test_preregistration.json",
    "docs/research-audits/test_preregistration.json",
])
def test_repository_root_resolves_data_and_docs_preregistrations(
    tmp_path: Path, relative_path: str
) -> None:
    repository_root = tmp_path / "repository"
    preregistration = repository_root / relative_path
    runner = repository_root / "scripts/research_runner.py"
    preregistration.parent.mkdir(parents=True)
    runner.parent.mkdir(parents=True, exist_ok=True)
    preregistration.touch()
    runner.touch()

    assert _resolve_repository_root(repository_root / "data", preregistration, "scripts/research_runner.py") == repository_root


@pytest.mark.parametrize("runner", ["../outside.py", "/tmp/outside.py"])
def test_preregistration_rejects_non_repository_runner_paths(runner: str) -> None:
    with pytest.raises(ValueError, match="repository-relative path"):
        _preregistration(
            parameters={"trial_family_id": "family"}, gates={}, runner=runner
        )


def test_repository_root_rejects_runner_traversal(tmp_path: Path) -> None:
    preregistration = tmp_path / "docs/research-audits/preregistration.json"
    preregistration.parent.mkdir(parents=True)
    preregistration.touch()

    with pytest.raises(ValueError, match="repository-relative path"):
        _resolve_repository_root(tmp_path / "data", preregistration, "../outside.py")


def test_new_portfolio_diagnostic_cannot_claim_return_excess_gates() -> None:
    with pytest.raises(ValueError, match="must use research_type='project_formal'"):
        _preregistration(
            research_type="diagnostic_simulation",
            parameters={"non_promotable_mechanism_diagnostic": True},
            gates={
                "known_limits": ["mechanism-only"],
                "portfolio_excess_return": {"minimum": 0.0},
            },
            data_source="local_project_data",
        )


def test_pre_effective_historical_portfolio_diagnostic_remains_valid() -> None:
    prereg = _preregistration(
        research_type="diagnostic_simulation",
        created_at=datetime(2026, 12, 7, tzinfo=UTC),
        parameters={},
        gates={"known_limits": ["historical"], "portfolio_excess_return": 0.0},
        data_source="local_project_data",
    )

    assert prereg.research_type == "diagnostic_simulation"


def test_non_promotable_mechanism_diagnostic_is_allowed_without_excess_gate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(research_contract, "_kline_tree_binding_errors", lambda *_: [])
    monkeypatch.setattr(research_contract, "_prepared_matrix_binding_errors", lambda *_: [])
    monkeypatch.setattr(research_contract, "_runtime_code_binding_errors", lambda *_: [])

    prereg = _preregistration(
        research_type="diagnostic_simulation",
        parameters={
            "portfolio_binding_required": True,
            "non_promotable_mechanism_diagnostic": True,
        },
        gates={"known_limits": ["mechanism-only"]},
        data_source="local_project_data",
    )

    assert prereg.research_type == "diagnostic_simulation"


@pytest.mark.parametrize("research_type", ["project_formal", "statistical_screen"])
def test_new_formal_and_screen_research_requires_trial_family_or_exemption(
    research_type: str,
) -> None:
    parameters = {
        "standard_validation": {
            "gbm": {"required": True, "path_count": 100},
            "parameter_mc": {"required": False},
        }
    }
    input_hashes = {"source": "b" * 64} if research_type == "statistical_screen" else {}

    with pytest.raises(ValueError, match="trial_family_id or trial_registry_exempt_reason"):
        _preregistration(
            research_type=research_type,
            parameters=parameters,
            input_hashes=input_hashes,
        )

    exempt = _preregistration(
        research_type=research_type,
        parameters={**parameters, "trial_registry_exempt_reason": "fixed zero-search control replay"},
        input_hashes=input_hashes,
    )
    assert exempt.parameters["trial_registry_exempt_reason"]


def test_published_post_cutoff_runner_requires_registered_trial_family() -> None:
    prereg = _preregistration()
    audit = _audit_module()

    assert audit._published_trial_family_errors(
        prereg, {}, "scripts/research_test.py", published=True
    ) == ["trial_family_not_registered:scripts/research_test.py:R-test-family"]
    assert audit._published_trial_family_errors(
        prereg,
        {"R-test-family": {"registered": 1}},
        "scripts/research_test.py",
        published=True,
    ) == []
    assert audit._published_trial_family_errors(
        prereg, {}, "scripts/research_test.py", published=False
    ) == []
