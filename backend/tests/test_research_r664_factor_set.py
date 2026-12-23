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
SCRIPT = ROOT / "scripts" / "register_r664_research_factor_set.py"
R661A_RESULT = (
    DATA / "factor_research" / "research" / "r661a_full_library_incremental_screen_result.json"
)
R661A_RESULT_SHA256 = "sha256:972e2e54ec2e716f4f969a3545b63174a60f18cbf2adfaabbdc38438160b74b6"
FROZEN_VERSION_FILE_SHA256 = {
    1: "7403fc541694c25a0d86d7125438608a4ffabab95a891e6f6522297a31f8322d",
    2: "64492af059ecc31a2ad80756e888d41d937303286256d70d2ec19b3752e01501",
    3: "2df54b700153662fc624df0bb30b07aac651c2ea1b1afe703660b02cda5b3c82",
    4: "99c9039b522ebf247102b9fa6359741032e424e0c78224423fc03aa60ed5bdd7",
    5: "896cd710e9272127b0c988cea9891a558dad82fc014cd0da60882855921685b8",
    6: "c782fb6ebf7c96d0c4ed6c820699e7e20fab625ad2de0d49b53511dfd17876de",
}


def _script_module() -> Any:
    assert SCRIPT.is_file(), f"missing R664 factor-set registration script: {SCRIPT}"
    spec = importlib.util.spec_from_file_location("register_r664_research_factor_set_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _member(version: Any, factor_id: str) -> Any:
    matches = [item for item in version.members if item.factor_id == factor_id]
    assert len(matches) == 1
    return matches[0]


def test_r664_registration_script_contract() -> None:
    module = _script_module()
    assert module.SET_ID == SET_ID
    assert module.VERSION == 7
    assert module.PARENT_VERSION == 4
    assert module.CANDIDATE_WEIGHT == 0.05
    assert module.BLEND_CANDIDATE_WEIGHT == 0.10
    assert [
        (candidate["factor_id"], candidate["direction"]) for candidate in module.CANDIDATES
    ] == [
        ("ext_alt_hs300_price_delay_60d", "low"),
        ("core_earnings_ratio", "high"),
        ("payables_to_cogs_ttm", "low"),
    ]
    assert all(candidate["weight"] == 0.05 for candidate in module.CANDIDATES)


def test_v1_to_v6_files_are_byte_frozen() -> None:
    versions = DATA / "factor_research" / "sets" / SET_ID / "versions"
    for version, expected in FROZEN_VERSION_FILE_SHA256.items():
        path = versions / f"v{version:04d}.json"
        assert hashlib.sha256(path.read_bytes()).hexdigest() == expected


def test_v7_registers_r664_candidates_without_rewriting_v4(frozen_factor_store) -> None:
    store = frozen_factor_store
    v4 = store.load_version(SET_ID, 4)
    v7 = store.load_version(SET_ID, 7)

    assert v4.content_sha256 == (
        "sha256:217d942e8f646bc527451fa541a5aea1b8ca0b18c0a5d8cf0477b1642e6707f1"
    )
    assert v7.parent_version == 4
    assert v7.members[:2] == v4.members
    assert len(v7.members) == 5
    expected = {
        "ext_alt_hs300_price_delay_60d": "low",
        "core_earnings_ratio": "high",
        "payables_to_cogs_ttm": "low",
    }
    for factor_id, direction in expected.items():
        member = _member(v7, factor_id)
        assert member.role == "alpha"
        assert member.membership_status == "watch"
        assert member.research_only is True
        assert member.direction == direction
        assert member.weight == pytest.approx(0.05)
        assert member.factor_version == 1
        assert member.definition_fingerprint == (
            store.resolver.resolve(factor_id).definition_fingerprint
        )
        assert any(
            ref.get("path")
            == "factor_research/research/r661a_full_library_incremental_screen_result.json"
            and ref.get("sha256") == R661A_RESULT_SHA256
            for ref in member.evidence_refs
        )

    store._validate_members(v7.members, active_head=False)
    assert store.stale_reasons(v7) == []
    head = store.head(SET_ID)
    assert head is not None
    assert head.active_version is None
    assert head.watch_version == 4


def test_r661a_dispositions_and_directions_match_frozen_panel() -> None:
    payload = json.loads(R661A_RESULT.read_text(encoding="utf-8"))
    actual_hash = "sha256:" + hashlib.sha256(R661A_RESULT.read_bytes()).hexdigest()
    assert actual_hash == R661A_RESULT_SHA256
    rows = {row["factor_id"]: row for row in payload["metrics"]["factor_table"]}
    details = payload["metrics"]["factors"]
    expected = {
        "ext_alt_hs300_price_delay_60d": ("state_candidate", "low", 1.0),
        "core_earnings_ratio": ("weak_diagnostic", "high", 0.934143),
        "payables_to_cogs_ttm": ("weak_diagnostic", "low", 0.836766),
    }
    for factor_id, (disposition, direction, coverage) in expected.items():
        assert rows[factor_id]["disposition"] == disposition
        assert rows[factor_id]["selected_direction"] == direction
        assert rows[factor_id]["declared_direction"] == direction
        assert rows[factor_id]["coverage_full"] == pytest.approx(coverage)
        assert details[factor_id]["future_data_status"] == "clear"
        assert details[factor_id]["lookahead_blocked"] is False


def test_v7_scope_freezes_missing_semantics_and_same_axis_disclosure() -> None:
    v7 = FactorSetStore(DATA).load_version(SET_ID, 7)
    assert v7.scope["research_only"] == "true"
    assert v7.scope["active_version"] == "null"
    assert v7.scope["r664_candidate_weight_single"] == "0.05"
    assert v7.scope["r664_candidate_weight_blend_total"] == "0.10"
    assert v7.scope["r664_missing_policy"] == "no_zero_fill"
    assert v7.scope["r664_source_zero_policy"] == "preserve_source_zero_no_extra_fill"
    core = _member(v7, "core_earnings_ratio")
    assert "same_axis_as=uf_core_earnings_quality" in core.rationale
    assert "R632B" in core.rationale
    assert "already_tested_component" in core.rationale
    assert any(
        ref.get("kind") == "same_axis_disclosure"
        and ref.get("same_axis_as") == "uf_core_earnings_quality"
        for ref in core.evidence_refs
    )


def test_v7_records_taxonomy_data_and_extension_config_hashes() -> None:
    v7 = FactorSetStore(DATA).load_version(SET_ID, 7)
    assert v7.scope["r664_source_panel_sha256"] == R661A_RESULT_SHA256
    assert v7.scope["r664_resolver_taxonomy_sha256"] == (
        "sha256:cef875a73d6303dfd78748d6cfe14acef79c33734c7fe70b497965ef021d6afb"
    )
    assert v7.scope["r664_resolver_manifest_sha256"] == (
        "sha256:3b6a63368dbf21db3a5e85a18e5f1fbd09f5c22ebb8bc55df04af83732e19ddc"
    )
    assert v7.scope["r664_price_delay_ext_config_sha256"] == (
        "sha256:6886dd09e3832c01709242087142cb374f3208507832e319785367c26c5db23f"
    )
    assert v7.scope["r664_r661a_kline_daily_enriched_tree_sha256"] == (
        "sha256:f2bdfb14cbd6e1e1a002d104b13717bd2ea84991acf197292d0ed28c806a7de3"
    )
    assert v7.scope["r664_r661a_ext_v8_cutoff_tree_sha256"] == (
        "sha256:fe414a92c5ed3aab806c46315bb27cfb6808e7266d963413869939c42d0ec59f"
    )
    assert v7.scope["r664_r661a_baseline_score_full_sha256"] == (
        "sha256:1ae2e09dd346f3a54fc42553d7a5f3abc3d522c8fea4a1384b59666ba9b57a06"
    )
    price_delay = _member(v7, "ext_alt_hs300_price_delay_60d")
    assert any(
        ref.get("kind") == "extension_config"
        and ref.get("path") == "ext_data/alt_hs300_v8_cutoff_2026_11_05/config.json"
        and ref.get("sha256") == v7.scope["r664_price_delay_ext_config_sha256"]
        and ref.get("field") == "price_delay_60d"
        for ref in price_delay.evidence_refs
    )


def test_independent_resolver_bindings_agree_for_all_three_candidates(frozen_factor_data: Path) -> None:
    module = _script_module()
    expected = {
        "ext_alt_hs300_price_delay_60d": (
            "sha256:516b5b34f0bc1d9e6ca5f9c3965fc4c5d172ec0c78cb1c9abb83008ddf190ab1"
        ),
        "core_earnings_ratio": (
            "sha256:7f33109b6b10a05c0e6bf12f921add5c200e80b43b00a9623df291ef43350df5"
        ),
        "payables_to_cogs_ttm": (
            "sha256:2fac641ba2bab922b479ccf74c7ab236d9de6417352bb94654b8e125929c0757"
        ),
    }
    assert module._independent_resolver_fingerprints(frozen_factor_data) == expected
    assert module._independent_resolver_fingerprints(frozen_factor_data / "factor_research") == expected


def test_build_version_accepts_factor_research_child_root(frozen_factor_data: Path) -> None:
    module = _script_module()
    audit = ROOT / "docs" / "research-audits" / "2026-12-11-r664-candidate-binding.md"
    normal = module.build_version(
        frozen_factor_data,
        created_at="2026-12-11T00:00:00Z",
        candidate_audit=audit,
    )
    nested = module.build_version(
        frozen_factor_data / "factor_research",
        created_at="2026-12-11T00:00:00Z",
        candidate_audit=audit,
    )
    assert nested.model_dump(mode="json") == normal.model_dump(mode="json")


def test_v7_binds_delivered_candidate_binding_audit() -> None:
    audit = ROOT / "docs" / "research-audits" / "2026-12-11-r664-candidate-binding.md"
    assert audit.is_file()
    digest = hashlib.sha256(audit.read_bytes()).hexdigest()
    sidecar = audit.with_name(audit.name + ".sha256")
    parts = sidecar.read_text(encoding="ascii").split()
    assert len(parts) == 2
    assert parts == [digest, audit.name]

    v7 = FactorSetStore(DATA).load_version(SET_ID, 7)
    assert v7.scope["r664_candidate_audit_sha256"] == f"sha256:{digest}"
    for factor_id in (
        "ext_alt_hs300_price_delay_60d",
        "core_earnings_ratio",
        "payables_to_cogs_ttm",
    ):
        member = _member(v7, factor_id)
        assert any(
            ref.get("kind") == "candidate_binding_audit"
            and ref.get("path") == "../docs/research-audits/2026-12-11-r664-candidate-binding.md"
            and ref.get("sha256") == f"sha256:{digest}"
            for ref in member.evidence_refs
        )


def test_v7_sidecar_matches_file() -> None:
    version_path = DATA / "factor_research" / "sets" / SET_ID / "versions" / "v0007.json"
    sidecar = version_path.with_name(version_path.name + ".sha256")
    parts = sidecar.read_text(encoding="ascii").split()
    assert len(parts) == 2
    assert parts[1] == "v0007.json"
    assert parts[0] == hashlib.sha256(version_path.read_bytes()).hexdigest()


def test_generator_reproduces_v7_with_bound_audit(frozen_factor_data: Path) -> None:
    audit = ROOT / "docs" / "research-audits" / "2026-12-11-r664-candidate-binding.md"
    v7 = FactorSetStore(DATA).load_version(SET_ID, 7)
    rebuilt = _script_module().build_version(
        frozen_factor_data,
        created_at=v7.created_at,
        candidate_audit=audit,
    )
    assert rebuilt.model_dump(mode="json") == v7.model_dump(mode="json")


def test_generator_builds_identical_versions_for_fixed_timestamp(frozen_factor_data: Path) -> None:
    module = _script_module()
    first = module.build_version(frozen_factor_data, created_at="2026-12-11T00:00:00Z")
    second = module.build_version(frozen_factor_data, created_at="2026-12-11T00:00:00Z")
    assert first.model_dump(mode="json") == second.model_dump(mode="json")
    assert first.content_sha256 == second.content_sha256
