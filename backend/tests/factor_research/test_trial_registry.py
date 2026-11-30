from __future__ import annotations

import hashlib
import json
from datetime import date
from pathlib import Path

import pytest

from app.factor_research.trial_registry import TrialRegistry


def _digest(seed: str) -> str:
    return hashlib.sha256(seed.encode()).hexdigest()


def _registry(tmp_path: Path) -> TrialRegistry:
    return TrialRegistry(tmp_path)


def _register(registry: TrialRegistry, *, candidate: str, family: str = "stable7_5d") -> str:
    trial = registry.register(
        trial_family=family,
        candidate=candidate,
        horizon=5,
        window={
            "start": date(2022, 5, 5),
            "train_end": date(2024, 12, 31),
            "validation_end": date(2025, 10, 13),
            "recent_start": date(2025, 10, 14),
            "end": date(2026, 11, 5),
        },
        seed=547,
        preregistration_sha256=_digest(f"prereg:{candidate}"),
    )
    return trial.trial_id


def test_register_is_idempotent_only_for_identical_binding(tmp_path: Path) -> None:
    registry = _registry(tmp_path)

    first = registry.register(
        trial_family="stable7_5d",
        candidate="stable7_raw",
        horizon=5,
        window={"start": date(2022, 5, 5), "end": date(2026, 11, 5)},
        seed=547,
        preregistration_sha256=_digest("prereg:stable7_raw"),
    )
    second = registry.register(
        trial_family="stable7_5d",
        candidate="stable7_raw",
        horizon=5,
        window={"start": date(2022, 5, 5), "end": date(2026, 11, 5)},
        seed=547,
        preregistration_sha256=_digest("prereg:stable7_raw"),
    )
    assert first == second

    different_seed = registry.register(
        trial_family="stable7_5d",
        candidate="stable7_raw",
        horizon=5,
        window={"start": date(2022, 5, 5), "end": date(2026, 11, 5)},
        seed=548,
        preregistration_sha256=_digest("prereg:stable7_raw"),
    )
    assert different_seed.trial_id != first.trial_id


def test_batch_result_fdr_covers_existing_and_new_trials(tmp_path: Path) -> None:
    registry = _registry(tmp_path)
    existing = _register(registry, candidate="stable7_raw")
    registry.record_results(
        [
            {
                "trial_id": existing,
                "p_value": 0.01,
                "result_sha256": _digest("result:stable7_raw"),
            }
        ]
    )
    control = _register(registry, candidate="two_factor_control")
    incremental = _register(registry, candidate="stable7_incremental")

    preview = registry.preview_fdr(
        "stable7_5d",
        [
            {"trial_id": control, "p_value": 0.04},
            {"trial_id": incremental, "p_value": 0.20},
        ],
    )
    recorded = registry.record_results(
        [
            {
                "trial_id": control,
                "p_value": 0.04,
                "result_sha256": _digest("result:two_factor_control"),
            },
            {
                "trial_id": incremental,
                "p_value": 0.20,
                "result_sha256": _digest("result:stable7_incremental"),
            },
        ]
    )

    assert preview["scope_size"] == 3
    assert preview["q_values"][existing] == pytest.approx(0.03)
    assert preview["q_values"][control] == pytest.approx(0.06)
    assert preview["q_values"][incremental] == pytest.approx(0.20)
    assert recorded["q_values"] == preview["q_values"]
    assert recorded["fdr_scope_sha256"] == preview["fdr_scope_sha256"]
    assert registry.family_summary("stable7_5d")["trial_count"] == 3


def test_result_before_registration_or_duplicate_result_fails(tmp_path: Path) -> None:
    registry = _registry(tmp_path)
    with pytest.raises(ValueError, match="not registered"):
        registry.record_results(
            [
                {
                    "trial_id": "tr_missing",
                    "p_value": 0.1,
                    "result_sha256": _digest("result:missing"),
                }
            ]
        )

    trial_id = _register(registry, candidate="stable7_raw")
    entry = {
        "trial_id": trial_id,
        "p_value": 0.1,
        "result_sha256": _digest("result:stable7_raw"),
    }
    registry.record_results([entry])
    with pytest.raises(ValueError, match="already recorded"):
        registry.record_results([entry])


def test_aborted_registration_is_retained_but_excluded_from_fdr_scope(tmp_path: Path) -> None:
    registry = _registry(tmp_path)
    aborted = _register(registry, candidate="aborted_setup")
    completed = _register(registry, candidate="stable7_raw")

    registry.abort(
        [aborted],
        reason="runner dependency fixed before data execution",
    )
    registry.record_results(
        [
            {
                "trial_id": completed,
                "p_value": 0.01,
                "result_sha256": _digest("result:stable7_raw"),
            }
        ]
    )

    summary = registry.family_summary("stable7_5d")
    assert summary["trial_count"] == 2
    assert summary["aborted_count"] == 1
    assert summary["result_count"] == 1
    assert summary["fdr_scope_size"] == 1


def test_family_closure_freezes_fdr_scope_and_rejects_new_registrations(tmp_path: Path) -> None:
    registry = _registry(tmp_path)
    completed = _register(registry, candidate="stable7_raw")
    registry.record_results(
        [
            {
                "trial_id": completed,
                "p_value": 0.01,
                "result_sha256": _digest("result:stable7_raw"),
            }
        ]
    )

    first = registry.close_family("stable7_5d")
    second = registry.close_family("stable7_5d")
    assert first == second
    assert first["closed"] is True
    assert first["scope_size"] == 1
    assert registry.family_summary("stable7_5d")["closed"] is True
    with pytest.raises(ValueError, match="closed"):
        _register(registry, candidate="late_trial")


def test_registry_audit_requires_closed_consistent_family(tmp_path: Path) -> None:
    registry = _registry(tmp_path)
    trial_id = _register(registry, candidate="stable7_raw")
    result_path = tmp_path / "factor_research" / "research" / "stable7_result.json"
    result_path.parent.mkdir(parents=True)
    result_path.write_bytes(b"result:stable7_raw")
    registry.record_results(
        [
            {
                "trial_id": trial_id,
                "p_value": 0.01,
                "result_sha256": _digest("result:stable7_raw"),
            }
        ]
    )
    open_audit = registry.audit()
    assert open_audit["pass"] is False
    assert any("open" in error for error in open_audit["errors"])

    registry.close_family("stable7_5d")
    assert registry.audit()["pass"] is True


def test_registry_sidecar_and_append_only_bytes(tmp_path: Path) -> None:
    registry = _registry(tmp_path)
    trial_id = _register(registry, candidate="stable7_raw")
    before = registry.path.read_bytes()
    registry.record_results(
        [
            {
                "trial_id": trial_id,
                "p_value": 0.01,
                "result_sha256": _digest("result:stable7_raw"),
            }
        ]
    )
    after = registry.path.read_bytes()

    assert after.startswith(before)
    sidecar = registry.path.with_name(registry.path.name + ".sha256").read_text().split()
    assert sidecar[0] == hashlib.sha256(after).hexdigest()
    records = [json.loads(line) for line in after.decode().splitlines()]
    assert all(record["previous_record_hash"] for record in records)


def test_registry_initializes_and_exposes_epoch_metadata(tmp_path: Path) -> None:
    registry = _registry(tmp_path)
    metadata = registry.initialize(
        epoch=date(2026, 11, 30),
        scope="stable7 and later trials",
        historical_policy="pre-epoch evidence remains exploratory",
    )
    assert metadata["registry_epoch"] == "2026-11-30"
    assert registry.metadata_path.is_file()
    assert registry.metadata_path.with_name("registry.json.sha256").is_file()
    assert registry.audit()["metadata"]["registry_epoch"] == "2026-11-30"

    with pytest.raises(ValueError, match="epoch mismatch"):
        registry.initialize(epoch=date(2026, 12, 1))
