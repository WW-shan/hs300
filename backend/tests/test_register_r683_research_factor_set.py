from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from app.factor_research.ledger import ResearchLedger
from app.factor_research.sets import FactorSetStore

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
SCRIPT = ROOT / "scripts" / "register_r683_research_factor_set.py"
SET_ID = "research_ep_gated_v1"
FACTOR_ID = "accrual"
RESOLVER_FINGERPRINT = "sha256:abdf936cafa87d85f0d7c11af33839ac89e0dd9275bab06848f70bc406ecf2a7"
CATALOG_FINGERPRINT = "sha256:22388ae5e82667f6b4e7c7747a0692209a779e85023a74cb066326830ea78623"
HEAD_TOKEN = "sha256:19b4ae3f1becf7666a5e17c62f607d52752c64b6a7b84c4d80030390d4762168"
R683_RESULT_SHA256 = "sha256:40f84164dc0d4b708d4b830688cb65cac98122c79111ad794e017a07bff3c133"
R683_PREREG_SHA256 = "sha256:e08523ee28bcdae0bb3bd27addbea066da30493bd0566448f7785a1eeea5b757"
R683_RUNNER_SHA256 = "6c5fc90968d6fd63e1d26f69db85f9932671af63485d634a4f2a53d52e5cccff"
V10_FILE_SHA256 = "810551ac5ea05fc699bacd3e348cd560e7c8d621e9532aa8c73e3fad1abcdb52"
V10_CONTENT_SHA256 = "sha256:2d52d9f192e02cb63e12df92eedd9b0ae73cb0c071fc19322162e2c2471bde9b"


def _module() -> Any:
    assert SCRIPT.is_file(), f"missing R683 factor-set registration script: {SCRIPT}"
    spec = importlib.util.spec_from_file_location("register_r683_factor_set_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _version(version: int = 10) -> Any:
    return FactorSetStore(DATA).load_version(SET_ID, version)


def _member(version: Any, factor_id: str) -> Any:
    matches = [item for item in version.members if item.factor_id == factor_id]
    assert len(matches) == 1
    return matches[0]


def _seed_register_data(tmp_path: Path, catalog_data: Path = DATA) -> Path:
    data = tmp_path / "data"
    factor_research = data / "factor_research"
    catalog = factor_research / "catalog"
    snapshots = catalog / "snapshots"
    snapshots.mkdir(parents=True)
    shutil.copy2(DATA / "factor_research/catalog/latest.json", catalog / "latest.json")
    snapshot_id = "dbd6402def42df5d1ba6dba509e72493e54db401ea7acad6a13cc6edee418f83"
    shutil.copy2(
        DATA / "factor_research/catalog/snapshots" / f"{snapshot_id}.json",
        snapshots / f"{snapshot_id}.json",
    )
    for name in (
        "field_taxonomy.json",
        "historical_aliases.json",
        "library_manifest_2026-12-03_v2.json",
    ):
        source = catalog_data / "factor_research/catalog" / name
        if source.exists():
            shutil.copy2(source, catalog / name)
    source_set = DATA / "factor_research/sets" / SET_ID
    target_set = factor_research / "sets" / SET_ID
    (target_set / "versions").mkdir(parents=True)
    for version in range(1, 10):
        shutil.copy2(
            source_set / "versions" / f"v{version:04d}.json",
            target_set / "versions" / f"v{version:04d}.json",
        )
    shutil.copy2(source_set / "head.json", target_set / "head.json")
    research = factor_research / "research"
    research.mkdir()
    for name in (
        "r683_accrual_result.json",
        "r683_accrual_preregistration.json",
        "r683_accrual_result.md",
    ):
        shutil.copy2(DATA / "factor_research/research" / name, research / name)
    shutil.copytree(DATA / "user_data/custom_factors", data / "user_data/custom_factors")
    (data / "ext_data").mkdir()

    ledger = ResearchLedger(data)
    versions = factor_research / "sets" / SET_ID / "versions"
    for version in range(1, 10):
        item = json.loads((versions / f"v{version:04d}.json").read_text(encoding="utf-8"))
        ledger.append(
            "set_version_created",
            payload={
                "set_id": SET_ID,
                "set_version": version,
                "catalog_snapshot_id": item["catalog_snapshot_id"],
                "reason": f"seed v{version}",
                "input_fingerprints": {"content_sha256": item["content_sha256"]},
            },
        )
    ledger.append(
        "set_head_changed",
        payload={
            "set_id": SET_ID,
            "set_version": 4,
            "verdict": "watch",
            "reason": "seed head",
        },
    )
    return data


def test_r683_registration_contract() -> None:
    module = _module()
    assert module.SET_ID == SET_ID
    assert module.VERSION == 10
    assert module.PARENT_VERSION == 4
    assert module.EXPECTED_HEAD_SHA256 == HEAD_TOKEN
    assert module.FACTOR_ID == FACTOR_ID
    assert module.DIRECTION == "low"
    assert pytest.approx(0.05) == module.WEIGHT
    assert module.EXPECTED_RESOLVER_FINGERPRINT == RESOLVER_FINGERPRINT
    assert module.CATALOG_DEFINITION_FINGERPRINT == CATALOG_FINGERPRINT
    assert module.R683_RESULT_SHA256 == R683_RESULT_SHA256
    assert module.R683_PREREG_SHA256 == R683_PREREG_SHA256
    assert module.R683_RUNNER_SHA256 == R683_RUNNER_SHA256


def test_v1_to_v9_files_are_byte_frozen() -> None:
    module = _module()
    versions = DATA / "factor_research" / "sets" / SET_ID / "versions"
    for version, expected in module.FROZEN_VERSION_FILE_SHA256.items():
        path = versions / f"v{version:04d}.json"
        assert hashlib.sha256(path.read_bytes()).hexdigest() == expected


def test_v10_is_research_watch_and_preserves_v4_members(frozen_factor_store) -> None:
    store = frozen_factor_store
    v4 = store.load_version(SET_ID, 4)
    v10 = _version()
    assert v10.version == 10
    assert v10.parent_version == 4
    assert v10.members[:2] == v4.members
    assert len(v10.members) == 3

    member = _member(v10, FACTOR_ID)
    assert member.factor_version == 1
    assert member.reference_kind == "registered_factor"
    assert member.role == "alpha"
    assert member.membership_status == "watch"
    assert member.direction == "low"
    assert member.weight == pytest.approx(0.05)
    assert member.research_only is True
    assert member.definition_fingerprint == RESOLVER_FINGERPRINT
    assert member.definition_fingerprint != CATALOG_FINGERPRINT
    assert store.resolver.resolve(FACTOR_ID).definition_fingerprint == RESOLVER_FINGERPRINT

    store._validate_members(v10.members, active_head=False)
    assert store.stale_reasons(v10) == []


def test_v10_scope_binds_r683_limits_and_research_only() -> None:
    version = _version()
    scope = version.scope
    assert scope["research_only"] == "true"
    assert scope["universe"] == "fixed_r661a_283"
    assert scope["historical_pit_claim"] == "false"
    assert scope["survivorship_bias"] == "acknowledged"
    assert scope["active_version"] == "null"
    assert "R659A p10/c3" in scope["strategy_layer_rule"]
    assert "R657A K7 cash-quality 0.25" in scope["strategy_layer_rule"]
    assert "R683 accrual" in scope["strategy_layer_rule"]
    assert scope["r683_candidate_factor_id"] == FACTOR_ID
    assert scope["r683_candidate_direction"] == "low"
    assert scope["r683_candidate_weight"] == "0.05"
    assert scope["r683_candidate_catalog_definition_fingerprint"] == CATALOG_FINGERPRINT
    assert scope["r683_candidate_resolver_fingerprint"] == RESOLVER_FINGERPRINT
    assert scope["r683_validation_status"] == "not_confirmed"
    assert scope["r683_raw_residual_daily_rank_correlation"] == "0.996865"
    assert "not an independent confirmation sample" in scope["r683_same_axis_disclosure"]
    assert scope["r683_source_result_sha256"] == R683_RESULT_SHA256
    assert scope["r683_source_prereg_sha256"] == R683_PREREG_SHA256
    assert scope["r683_runner_sha256"] == f"sha256:{R683_RUNNER_SHA256}"


def test_v10_change_reason_binds_hashes_and_validation_disclosure() -> None:
    reason = _version().change_reason
    assert "R683" in reason
    assert R683_RESULT_SHA256.removeprefix("sha256:") in reason
    assert R683_PREREG_SHA256.removeprefix("sha256:") in reason
    assert R683_RUNNER_SHA256 in reason
    assert "train winner" in reason
    assert "not_confirmed" in reason
    assert "watch" in reason
    assert "同轴" in reason
    assert "0.996865" in reason
    assert "不是独立确认" in reason


def test_v10_evidence_refs_are_relative_and_bound() -> None:
    member = _member(_version(), FACTOR_ID)
    refs = member.evidence_refs
    assert refs
    assert not any(Path(ref["path"]).is_absolute() for ref in refs)
    by_path = {ref["path"]: ref for ref in refs}
    assert by_path["factor_research/research/r683_accrual_result.json"]["sha256"] == (
        R683_RESULT_SHA256
    )
    assert by_path["factor_research/research/r683_accrual_preregistration.json"]["sha256"] == (
        R683_PREREG_SHA256
    )
    assert by_path["../scripts/research_r683_accrual_residual.py"]["sha256"] == (
        f"sha256:{R683_RUNNER_SHA256}"
    )
    manifest = by_path["factor_research/catalog/library_manifest_2026-12-03_v2.json"]
    assert manifest["definition_fingerprint"] == CATALOG_FINGERPRINT
    assert manifest["factor_id"] == FACTOR_ID


def test_v10_head_is_watch_v4_without_head_change_record() -> None:
    store = FactorSetStore(DATA)
    head = store.head(SET_ID)
    assert head is not None
    assert head.state == "watch"
    assert head.watch_version == 4
    assert head.active_version is None
    assert store._head_token(head) == HEAD_TOKEN

    records = ResearchLedger(DATA).records()
    created = [
        record
        for record in records
        if record.set_id == SET_ID
        and record.operation == "set_version_created"
        and record.set_version == 10
    ]
    assert len(created) == 1
    head_changes = [
        record
        for record in records
        if record.set_id == SET_ID
        and record.operation == "set_head_changed"
        and record.set_version == 10
    ]
    assert head_changes == []


def test_v10_sidecar_matches_file() -> None:
    version_path = DATA / "factor_research" / "sets" / SET_ID / "versions" / "v0010.json"
    sidecar = version_path.with_name(version_path.name + ".sha256")
    parts = sidecar.read_text(encoding="ascii").split()
    assert len(parts) == 2
    assert parts[1] == "v0010.json"
    assert parts[0] == hashlib.sha256(version_path.read_bytes()).hexdigest()
    if V10_FILE_SHA256:
        assert parts[0] == V10_FILE_SHA256
    if V10_CONTENT_SHA256:
        assert _version().content_sha256 == V10_CONTENT_SHA256


def test_builder_reproduces_v10_members_and_scope(frozen_factor_data: Path) -> None:
    module = _module()
    version = _version()
    rebuilt_members = module.build_members(frozen_factor_data)
    assert [member.model_dump(mode="json") for member in rebuilt_members] == [
        member.model_dump(mode="json") for member in version.members
    ]
    assert module.build_scope(frozen_factor_data) == version.scope


def test_preflight_refuses_existing_v10() -> None:
    module = _module()
    with pytest.raises(RuntimeError, match="target version already exists"):
        module.preflight(DATA)


def test_register_end_to_end_creates_v10_without_moving_head(tmp_path: Path, frozen_factor_data: Path) -> None:
    module = _module()
    data = _seed_register_data(tmp_path, catalog_data=frozen_factor_data)
    head_path = data / "factor_research" / "sets" / SET_ID / "head.json"
    head_before = head_path.read_bytes()

    result = module.register(data)

    assert result["version"] == 10
    assert result["parent_version"] == 4
    assert result["head_token_before"] == HEAD_TOKEN
    assert result["head_token_after"] == HEAD_TOKEN
    assert result["head_unchanged"] is True
    assert head_path.read_bytes() == head_before

    store = FactorSetStore(data)
    version = store.load_version(SET_ID, 10)
    assert version.version == 10
    assert version.parent_version == 4
    assert [member.factor_id for member in version.members] == [
        "uf_ep_roe_pb",
        "uf_cash_quality",
        "accrual",
    ]
    assert version.members[2].definition_fingerprint == RESOLVER_FINGERPRINT
    assert version.scope == module.build_scope(data)
    head = store.head(SET_ID)
    assert head is not None
    assert head.watch_version == 4
    assert head.active_version is None
    assert store._head_token(head) == HEAD_TOKEN
