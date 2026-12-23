"""Check committed evidence even when large raw inputs are absent from a checkout."""

from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path

import pytest

from app.factor_research.research_contract import _read_verified_sidecar

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from audit_research_snapshot import RESEARCH, preregistration  # noqa: E402


def test_r667_missing_preregistration_stops_before_statistics_or_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    import research_r667_financial_increment_screen as runner

    missing = tmp_path / "missing_preregistration.json"
    monkeypatch.setattr(runner, "PREREG_PATH", missing)
    monkeypatch.setattr(runner, "ATTEMPT_PATH", tmp_path / "attempt.json")
    monkeypatch.setattr(runner, "RESULT_PATH", tmp_path / "result.json")
    monkeypatch.setattr(runner, "_build_panel", lambda: pytest.fail("panel ran before preregistration"))
    monkeypatch.setattr(
        runner.stats, "analyze_panel", lambda panel: pytest.fail("statistics ran before preregistration")
    )
    with pytest.raises(FileNotFoundError) as error:
        runner.run_and_publish()
    assert error.value.args == (missing,)
    assert not runner.ATTEMPT_PATH.exists()
    assert not runner.RESULT_PATH.exists()


def test_r662r_recovery_grid_matches_the_original_plan() -> None:
    import research_r662a_incremental_factor_recovery as original

    rows = preregistration("r662r")["parameters"]["recovery_binding"]["manifest_records"]
    expected = {
        f"{row['variant']}|{row['window']}|{row['cost']}"
        for row in original.run_plan()["runs"]
        if row["variant"] in original.NEW_VARIANTS
    }
    assert len(expected) == len(rows) == 84
    assert {row["key"] for row in rows} == expected
    assert original.NON_EVIDENCE_DIAGNOSTIC_RUN_ID not in {row["run_id"] for row in rows}


@pytest.mark.parametrize("study", ["r673a", "r674a", "r675a"])
def test_recovery_candidate_grids_match_the_original_plan(study: str) -> None:
    prereg = preregistration(study)
    runner = importlib.import_module(Path(prereg["runner"]).stem)
    binding = prereg["parameters"]["recovery_binding"]
    rows = binding["manifest_records" if study == "r673a" else "candidate_manifest_records"]
    assert {row["key"] for row in rows} == set(runner._expected_specs())
    assert binding["new_formal_run_count"] == 0


@pytest.mark.parametrize("study", ["r674", "r674a", "r675", "r675a", "r676"])
def test_control_subset_is_bound_to_r673a_equal_weight_records(study: str) -> None:
    base = preregistration("r673a")["parameters"]
    expected = [
        {k: row[k] for k in ("key", "run_id", "manifest_path", "manifest_sha256")}
        for row in base["recovery_binding"]["manifest_records"]
        if row["key"].split("|")[0] == base["control_variant"]
    ]
    binding = preregistration(study)["parameters"]["control_manifest_reuse"]
    assert len(expected) == 12
    assert binding["records"] == expected
    assert binding["new_formal_run_count"] == 0
    assert (
        binding["subset_sha256"]
        == "0c895929cf4fa0813f6f1913ef0464d945f8f51f3d1d1fca1d8dcc94b191407d"
    )


def test_r669_source_artifacts_bind_four_real_r659a_manifest_records() -> None:
    prereg = preregistration("r669")
    digest, raw = _read_verified_sidecar(
        RESEARCH / "r659a_cash_quality_execution_budget_result.json"
    )
    assert prereg["input_hashes"]["r659a_result_sha256"] == digest
    source = {
        f"{row['variant']}|{row['window']}|{row['cost']}": row
        for row in json.loads(raw)["metrics"]["run_manifests"]
    }
    artifacts = prereg["parameters"]["source_artifacts"]
    assert len(artifacts) == 4
    for key, row in artifacts.items():
        for field in ("run_id", "manifest_path", "manifest_sha256"):
            assert row[field] == source[key][field]
        assert row["evidence_lineage"] == (
            "R652A_slot_E_via_R657A_R659A_reuse"
            if key.startswith("p10_c3|")
            else "R659A_formal_new"
        )


def test_r669_rejects_unrelated_score_alias_with_an_otherwise_valid_config() -> None:
    import research_r669_k7_trade_lifecycle_attribution as runner

    params = preregistration("r659a")["parameters"]
    upstream = params["reuse_binding"]
    upstream = {**upstream, "score_field": upstream["source_score_field"]}
    plan = runner.replay_plan()[0]
    execution = params["execution"]
    field = "r652a_cash_quality_residual_w0p25_score"
    # This minimal configuration exercises the gate only. The local integration
    # test also reads the complete saved manifest and its score-digest lineage.
    config = {
        **{k: plan[k] for k in ("start", "end", "max_positions")},
        "params": {
            "top_rank": execution["top_rank"],
            "max_industry_positions": 3,
            "scoring": {field: 1.0},
            "directions": {field: "high"},
        },
        "overrides": {k: execution[k] for k in ("max_hold_days", "stop_loss")},
        "matching": execution["matching"],
        "entry_fill": "open_t+1",
        "exit_fill": "open_t+1",
        "max_exposure_pct": execution["max_exposure_pct"],
        "commission_pct": 0.0004,
        "fees_pct": 0.0004,
        "stamp_tax_pct": 0.0005,
        "slippage_bps": 10.0,
    }
    assert all(
        runner._manifest_execution_gate({"config": config}, plan=plan, upstream=upstream).values()
    )
    config["params"]["directions"] = {"unrelated_score": "high"}
    with pytest.raises(RuntimeError, match=r"score_direction_high.*False"):
        runner._manifest_execution_gate({"config": config}, plan=plan, upstream=upstream)


@pytest.mark.parametrize("study", ["r779", "r779a", "r779b"])
def test_pead_recovers_the_same_frozen_notice_tree(study: str) -> None:
    inputs = preregistration(study)["input_hashes"]
    assert inputs["r80_file_count"] == "459"
    assert (
        inputs["r80_tree_sha256"]
        == "6a3f18c3d8a348c11889d9d2c5e2284ffa62013369765225244a34572e9c3214"
    )


@pytest.mark.parametrize("study", ["r793", "r800"])
def test_reconstitution_event_contract_is_stable(study: str) -> None:
    prereg = preregistration(study)
    assert prereg["research_type"] == "statistical_screen"
    params = prereg["parameters"]
    assert params["entry"] == "open_t_plus_1"
    assert (
        params["coverage"]["event_rows_by_type"]
        == params["event_counts"]
        == {"addition": 136, "removal": 136}
    )
    assert params["coverage"]["membership_union_symbols"] == 422
    if study == "r800":
        supplement = ROOT / "data/research/r797_membership_price_supplement/part.parquet"
        digest, _ = _read_verified_sidecar(supplement)
        assert digest == prereg["input_hashes"]["r797_supplement_sha256"]


def test_r801_has_no_valid_result_and_is_superseded_by_r801a() -> None:
    _, raw = _read_verified_sidecar(RESEARCH / "r801_process_invalidation.json")
    invalidation = json.loads(raw)
    assert invalidation["status"] == "process_invalidated_unpublished"
    assert invalidation["result_published"] is False
    assert invalidation["replacement"]["research_id"] == "R801A"
    assert not (RESEARCH / "r801_survivorship_audit_full_result.json").exists()
