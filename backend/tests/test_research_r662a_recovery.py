from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r662a_incremental_factor_recovery.py"


def _module():
    spec = importlib.util.spec_from_file_location("research_r662a_recovery_test", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_r662a_binds_original_failure_without_rewriting_it() -> None:
    module = _module()
    assert module.RESEARCH_ID == "R662A"
    assert module.ORIGINAL_RESEARCH_ID == "R662"
    assert module.ORIGINAL_RUNNER_SHA256
    assert module.ORIGINAL_PREREGISTRATION_SHA256
    assert module._original_failure()["impact"] == {"result_published": False}
    assert module._original_failure()["failure"]["failed_stage"] == "markdown_render_before_publication"


def test_r662a_replay_rejects_original_stat_mismatch() -> None:
    module = _module()
    manifest = {"run_id": "a" * 10, "result_summary": {"annual_return": 0.1, "n_trades": 1}}
    result = SimpleNamespace(
        error=None,
        equity_curve=[],
        trades=[{"symbol": "600000.SH"}],
        stats={"annual_return": 0.2},
    )
    with pytest.raises(RuntimeError, match="stats mismatch"):
        module._compare_replay(manifest, result, trades=result.trades, stats=result.stats)


def test_r662a_recovery_manifest_is_exactly_the_84_run_grid() -> None:
    module = _module()
    records = module.recovery_manifest_records(ROOT)
    assert len(records) == 84
    assert len({row["run_id"] for row in records}) == 84
    assert {row["key"] for row in records} == {
        f"{variant}|{row['window']}|{row['cost']}"
        for variant in module.NEW_VARIANTS
        for row in module.run_plan()["runs"]
        if row["variant"] == variant
    }
    assert module.NON_EVIDENCE_DIAGNOSTIC_RUN_ID not in {row["run_id"] for row in records}
    assert all(row["formal_evidence"]["persistence"] == "saved" for row in records)
    assert all(row["formal_evidence"]["lookahead"] == "passed" for row in records)
    assert all(row["formal_evidence"]["execution_timing"] == "passed" for row in records)


def test_r662a_attempt_contract_is_recognized() -> None:
    module = _module()
    from audit_research_contract import _failed_attempt_errors

    matched, errors = _failed_attempt_errors(
        ROOT,
        module.ORIGINAL_RESEARCH_PREREGISTRATION,
        module.ORIGINAL_RUNNER_SHA256,
    )
    assert matched is True
    assert errors == []


def test_r662a_preregistration_preserves_frozen_design(
    use_committed_recovery_manifests,
) -> None:
    module = _module()
    use_committed_recovery_manifests(
        module,
        "data/factor_research/research/r662r_recovery_preregistration.json",
    )
    original = json.loads((ROOT / module.ORIGINAL_RESEARCH_PREREGISTRATION).read_text())
    updated = module._preregistration_payload(ROOT)
    assert updated["research_id"] == "R662A"
    for key in ("selection_protocol", "validation_policy", "coverage_policy", "score", "execution"):
        assert updated["parameters"][key] == original["parameters"][key]
    assert updated["parameters"]["recovery_binding"]["new_formal_runs_reused"] == 84
    assert updated["parameters"]["recovery_binding"]["new_return_runs_executed"] == 0


def test_r662b_restores_real_typed_config_and_matches_signature() -> None:
    import sys
    sys.path.insert(0, str(ROOT / "scripts"))
    import research_r662b_incremental_factor_recovery as module

    record = module.recovery_manifest_records(ROOT)[0]
    manifest = json.loads((ROOT / "data" / record["manifest_path"]).read_text())
    config = module._manifest_config(manifest["config"])
    assert config.price_basis == "qfq"
    assert config.start.isoformat() == module.spec_start(record)
    assert config.end.isoformat() == module.spec_end(record)
    assert config.matching == "open_t+1"
    loaded = module.base._verify_binding(ROOT, with_prepared=True)["prepared"]
    assert loaded["service"]._matrix_prepare_signature(config) == loaded[
        "prepared_by_window"
    ][record["window"]].signature
    restored = loaded["service"]._config_to_dict(config)
    for key, value in restored.items():
        assert manifest["config"].get(key) == value, key
