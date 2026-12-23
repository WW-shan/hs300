from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
from typing import Any

import pytest

from app.factor_research.sets import FactorSetStore

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
SET_ID = "research_ep_gated_v1"
SCRIPT = ROOT / "scripts" / "register_r668_research_factor_set.py"
FACTOR_ID = "revenue_yoy_latest"
CATALOG_DEFINITION_FINGERPRINT = (
    "sha256:d9e80feca5408579aedcdc064cb9773beca6fab4689b5f707a332352ad12d6cc"
)
RESOLVER_DEFINITION_FINGERPRINT = (
    "sha256:ce7853bd232849c9f8a04cbb26234c24067b4cb470e26e33ac131de61b4a36cb"
)
R661A_RESULT_SHA256 = (
    "sha256:972e2e54ec2e716f4f969a3545b63174a60f18cbf2adfaabbdc38438160b74b6"
)
R667C_RESULT_SHA256 = (
    "sha256:8b535e879b9c38f1a64ec1b6aad1ad4741c8726cbd658a5b243c2e62531824ec"
)
R667C_PREREGISTRATION_SHA256 = (
    "sha256:3f93ac30cad1a39988de485db69bf549c48712f6a6acb1a0de667f492a6ded2d"
)
V8_FILE_SHA256 = "6ef51e3fb49c0e2531c5a3d67ea293c5a1e0e7e155a786c92f318930f8e1403b"
V8_CONTENT_SHA256 = "sha256:b56186337c7ace29cd64efb97c5171b110b8d31ca1980657e42d3da00d79fd34"
FROZEN_VERSION_FILE_SHA256 = {
    1: "7403fc541694c25a0d86d7125438608a4ffabab95a891e6f6522297a31f8322d",
    2: "64492af059ecc31a2ad80756e888d41d937303286256d70d2ec19b3752e01501",
    3: "2df54b700153662fc624df0bb30b07aac651c2ea1b1afe703660b02cda5b3c82",
    4: "99c9039b522ebf247102b9fa6359741032e424e0c78224423fc03aa60ed5bdd7",
    5: "896cd710e9272127b0c988cea9891a558dad82fc014cd0da60882855921685b8",
    6: "c782fb6ebf7c96d0c4ed6c820699e7e20fab625ad2de0d49b53511dfd17876de",
    7: "e9a219988878aadfc5bc3428cb2d10d2f76b64e861a1ac2e1ee1bf9c036045c1",
}


def _script_module() -> Any:
    assert SCRIPT.is_file(), f"missing R668 factor-set registration script: {SCRIPT}"
    spec = importlib.util.spec_from_file_location("register_r668_research_factor_set_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _member(version: Any, factor_id: str) -> Any:
    matches = [item for item in version.members if item.factor_id == factor_id]
    assert len(matches) == 1
    return matches[0]


def _refs(member: Any) -> list[dict[str, Any]]:
    return list(member.evidence_refs)


def test_r668_registration_script_contract() -> None:
    module = _script_module()
    assert module.SET_ID == SET_ID
    assert module.VERSION == 8
    assert module.PARENT_VERSION == 4
    assert module.FACTOR_ID == FACTOR_ID
    assert module.DIRECTION == "low"
    assert pytest.approx(0.05) == module.CANDIDATE_WEIGHT
    assert module.CATALOG_DEFINITION_FINGERPRINT == CATALOG_DEFINITION_FINGERPRINT
    assert module.EXPECTED_RESOLVER_FINGERPRINT == RESOLVER_DEFINITION_FINGERPRINT
    assert module.VARIANT_FAMILIES == (
        "raw_w0p05",
        "core_residual_w0p05",
    )


def test_v1_to_v7_files_are_byte_frozen() -> None:
    versions = DATA / "factor_research" / "sets" / SET_ID / "versions"
    for version, expected in FROZEN_VERSION_FILE_SHA256.items():
        path = versions / f"v{version:04d}.json"
        assert hashlib.sha256(path.read_bytes()).hexdigest() == expected


def test_v8_registers_one_research_only_revenue_candidate(frozen_factor_store) -> None:
    store = frozen_factor_store
    v4 = store.load_version(SET_ID, 4)
    v8 = store.load_version(SET_ID, 8)

    assert v4.content_sha256 == (
        "sha256:217d942e8f646bc527451fa541a5aea1b8ca0b18c0a5d8cf0477b1642e6707f1"
    )
    assert v8.parent_version == 4
    assert v8.content_sha256 == V8_CONTENT_SHA256
    assert v8.members[:2] == v4.members
    assert len(v8.members) == 3
    member = _member(v8, FACTOR_ID)
    assert member.role == "alpha"
    assert member.membership_status == "watch"
    assert member.research_only is True
    assert member.direction == "low"
    assert member.weight == pytest.approx(0.05)
    assert member.factor_version == 1
    assert member.definition_fingerprint == RESOLVER_DEFINITION_FINGERPRINT
    assert member.definition_fingerprint == (
        store.resolver.resolve(FACTOR_ID).definition_fingerprint
    )

    manifest_refs = [ref for ref in _refs(member) if ref.get("kind") == "manifest_definition"]
    assert len(manifest_refs) == 1
    assert manifest_refs[0]["definition_fingerprint"] == CATALOG_DEFINITION_FINGERPRINT
    assert manifest_refs[0]["path"] == (
        "factor_research/catalog/library_manifest_2026-12-03_v2.json"
    )

    store._validate_members(v8.members, active_head=False)
    assert store.stale_reasons(v8) == []
    head = store.head(SET_ID)
    assert head is not None
    assert head.active_version is None
    assert head.watch_version == 4


def test_v8_records_fixed_raw_and_residual_variants_without_zero_fill() -> None:
    v8 = FactorSetStore(DATA).load_version(SET_ID, 8)
    member = _member(v8, FACTOR_ID)
    assert v8.scope["r668_candidate_direction"] == "low"
    assert v8.scope["r668_candidate_weight"] == "0.05"
    assert v8.scope["r668_variant_families"] == (
        "raw_w0p05;core_residual_w0p05"
    )
    assert v8.scope["r668_missing_policy"] == "no_zero_fill"
    assert v8.scope["r668_source_zero_policy"] == "preserve_source_zero_no_extra_fill"
    assert "blend" not in v8.scope["r668_variant_families"]
    assert "no zero fill" in member.rationale.lower()
    assert "raw" in member.rationale.lower()
    assert "residual" in member.rationale.lower()


def test_v8_binds_r661a_and_r667c_lineage() -> None:
    v8 = FactorSetStore(DATA).load_version(SET_ID, 8)
    member = _member(v8, FACTOR_ID)
    refs = _refs(member)
    assert any(
        ref.get("kind") == "statistical_screen_result"
        and ref.get("path")
        == "factor_research/research/r661a_full_library_incremental_screen_result.json"
        and ref.get("sha256") == R661A_RESULT_SHA256
        for ref in refs
    )
    assert any(
        ref.get("kind") == "followup_statistical_screen_result"
        and ref.get("path") == "factor_research/research/r667c_financial_increment_recovery_result.json"
        and ref.get("sha256") == R667C_RESULT_SHA256
        for ref in refs
    )
    assert any(
        ref.get("kind") == "followup_statistical_screen_preregistration"
        and ref.get("path")
        == "factor_research/research/r667c_financial_increment_recovery_preregistration.json"
        and ref.get("sha256") == R667C_PREREGISTRATION_SHA256
        for ref in refs
    )


def test_r661a_lineage_matches_frozen_candidate_definition() -> None:
    path = DATA / "factor_research" / "research" / "r661a_full_library_incremental_screen_result.json"
    assert f"sha256:{hashlib.sha256(path.read_bytes()).hexdigest()}" == R661A_RESULT_SHA256
    payload = json.loads(path.read_text(encoding="utf-8"))
    rows = {row["factor_id"]: row for row in payload["metrics"]["factor_table"]}
    row = rows[FACTOR_ID]
    factor = payload["metrics"]["factors"][FACTOR_ID]
    assert factor["definition_fingerprint"] == CATALOG_DEFINITION_FINGERPRINT
    assert factor["pit_status"] == "verified"
    assert factor["future_data_status"] == "clear"
    assert factor["lookahead_blocked"] is False
    assert row["disposition"] == "state_candidate"
    assert row["selected_direction"] == "low"
    assert row["declared_direction"] == "high"
    assert row["coverage_full"] == pytest.approx(1.0)
    assert row["train_partial_ic"] == pytest.approx(0.016925)
    assert row["train_partial_nw_t"] == pytest.approx(1.664676)


def test_r667c_watch_only_stats_and_negative_disclosure() -> None:
    path = DATA / "factor_research" / "research" / "r667c_financial_increment_recovery_result.json"
    assert f"sha256:{hashlib.sha256(path.read_bytes()).hexdigest()}" == R667C_RESULT_SHA256
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["research_id"] == "R667C"
    assert payload["conclusion"] == "watch_only"
    assert payload["preregistration_sha256"] == R667C_PREREGISTRATION_SHA256.removeprefix("sha256:")
    assert payload["gate_results"]["new_formal_runs"] == 0
    assert payload["gate_results"]["portfolio_backtests"] == 0
    assert payload["gate_results"]["active_version"] is None
    assert payload["output_policy"] == {
        "active_version": None,
        "orders_generated": False,
        "paper_target_generated": False,
        "production_enabled": False,
    }
    watch = payload["gate_results"]["watch_candidate"]
    assert watch["factor_id"] == FACTOR_ID
    assert watch["direction"] == "low"
    assert watch["sign"] == -1
    assert watch["train_partial_nw_t_directional_20d"] == pytest.approx(2.925503)
    assert watch["train_partial_nw_t_directional_60d"] == pytest.approx(4.576162)

    design = payload["metrics"]["design"]["candidates"][FACTOR_ID]
    assert design["definition_fingerprint"] == CATALOG_DEFINITION_FINGERPRINT
    assert design["direction"] == "low"
    assert design["prior_negative"] == ["P8", "R412", "R422", "R547", "R548"]

    factor = payload["metrics"]["factors"][FACTOR_ID]
    assert factor["direction"] == "low"
    windows = {
        horizon: factor["horizons"][horizon]["partial_ic"]["windows"]
        for horizon in ("20", "60")
    }
    assert windows["20"]["train"]["nw_t_directional"] == pytest.approx(2.925503)
    assert windows["60"]["train"]["nw_t_directional"] == pytest.approx(4.576162)
    assert windows["20"]["validation"]["directional_mean"] == pytest.approx(-0.112898)
    assert windows["60"]["validation"]["directional_mean"] == pytest.approx(-0.132391)
    assert windows["20"]["recent"]["directional_mean"] == pytest.approx(-0.001573)
    assert windows["60"]["recent"]["directional_mean"] == pytest.approx(-0.039497)


def test_v8_binds_prior_negative_evidence_and_lineage_audits() -> None:
    member = _member(FactorSetStore(DATA).load_version(SET_ID, 8), FACTOR_ID)
    refs = _refs(member)
    expected = {
        "factor_research/research/p8_financial_increment_2026-11-12.json": (
            "sha256:455f47d61e0e708b917d3fe44a28d11896f8b5568c145b469729b1498a82fa9a"
        ),
        "factor_research/research/r412_financial_base_2026-11-22.json": (
            "sha256:d72b74c3e8c6830b1d6772e1526c24c3952e05fbfc0708817fb437b3887e90dd"
        ),
        "factor_research/research/r422_financial_multihorizon_neutral_2026-11-22.json": (
            "sha256:71ef3aa048fcf4d85f28ffe2955303a3510e6a4c18272a6d578d06883bd02d20"
        ),
        "factor_research/research/r547_incremental_factor_screen_result.json": (
            "sha256:16d8e02c680f8cd25d1d21cd701416d4dfd357f44172f7330ba1e4e138325195"
        ),
        "factor_research/research/r548_multi_horizon_incremental_screen_result.json": (
            "sha256:e04c9007eceefc6f4a2f59b9491a40a9de95c7234eb93ee1e71a415c9d017154"
        ),
    }
    for path, digest in expected.items():
        assert any(
            ref.get("kind") == "prior_negative_knowledge"
            and ref.get("path") == path
            and ref.get("sha256") == digest
            for ref in refs
        )
    assert any(
        ref.get("kind") == "candidate_lineage_audit"
        and ref.get("path") == "../docs/research-audits/2026-12-11-r667-prefreeze-review.md"
        for ref in refs
    )
    assert any(
        ref.get("kind") == "upstream_results_audit"
        and ref.get("path")
        == "../docs/research-audits/2026-12-11-r667c-results-and-recovery.md"
        for ref in refs
    )


def test_independent_resolver_bindings_agree_for_revenue_factor(frozen_factor_data: Path) -> None:
    module = _script_module()
    expected = {FACTOR_ID: RESOLVER_DEFINITION_FINGERPRINT}
    assert module._independent_resolver_fingerprints(frozen_factor_data) == expected
    assert module._independent_resolver_fingerprints(frozen_factor_data / "factor_research") == expected


def test_generator_reproduces_v8_with_fixed_timestamp(frozen_factor_data: Path) -> None:
    v8 = FactorSetStore(DATA).load_version(SET_ID, 8)
    rebuilt = _script_module().build_version(frozen_factor_data, created_at=v8.created_at)
    assert rebuilt.model_dump(mode="json") == v8.model_dump(mode="json")


def test_generator_build_accepts_factor_research_child_root(frozen_factor_data: Path) -> None:
    module = _script_module()
    normal = module.build_version(frozen_factor_data, created_at="2026-12-11T00:00:00Z")
    nested = module.build_version(frozen_factor_data / "factor_research", created_at="2026-12-11T00:00:00Z")
    assert nested.model_dump(mode="json") == normal.model_dump(mode="json")


def test_v8_sidecar_matches_file() -> None:
    version_path = DATA / "factor_research" / "sets" / SET_ID / "versions" / "v0008.json"
    sidecar = version_path.with_name(version_path.name + ".sha256")
    parts = sidecar.read_text(encoding="ascii").split()
    assert len(parts) == 2
    assert parts[1] == "v0008.json"
    assert parts[0] == V8_FILE_SHA256
    assert hashlib.sha256(version_path.read_bytes()).hexdigest() == V8_FILE_SHA256


def test_catalog_fingerprint_mismatch_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    module = _script_module()
    monkeypatch.setattr(module, "CATALOG_DEFINITION_FINGERPRINT", "sha256:" + "0" * 64)
    with pytest.raises(RuntimeError, match="catalog definition fingerprint"):
        module.build_version(DATA, created_at="2026-12-11T00:00:00Z")


def test_r667c_direction_mismatch_fails_closed(monkeypatch: pytest.MonkeyPatch, frozen_factor_data: Path) -> None:
    module = _script_module()
    monkeypatch.setattr(module, "DIRECTION", "high")
    with pytest.raises(RuntimeError, match="direction"):
        module.build_version(frozen_factor_data, created_at="2026-12-11T00:00:00Z")


def test_current_taxonomy_drift_is_rejected_for_v8_registration() -> None:
    taxonomy = DATA / "factor_research/catalog/field_taxonomy.json"
    digest = hashlib.sha256(taxonomy.read_bytes()).hexdigest()
    assert taxonomy.with_suffix(".json.sha256").read_text().split() == [digest, taxonomy.name]
    store = FactorSetStore(DATA)
    version = store.load_version(SET_ID, 8)
    assert version.scope["r668_resolver_taxonomy_sha256"] != f"sha256:{digest}"
    assert f"definition_changed:{FACTOR_ID}" in store.stale_reasons(version)
    with pytest.raises(RuntimeError, match="evidence hash changed: factor_research/catalog/field_taxonomy"):
        _script_module().build_version(DATA, created_at=version.created_at)
