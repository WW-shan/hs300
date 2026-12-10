from __future__ import annotations

from pathlib import Path

from app.factor_research.sets import FactorSetStore

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
SET_ID = "research_ep_gated_v1"


def test_v1_hash_unchanged_and_v2_cash_quality_registered() -> None:
    store = FactorSetStore(DATA)
    v1 = store.load_version(SET_ID, 1)
    v2 = store.load_version(SET_ID, 2)
    v3 = store.load_version(SET_ID, 3)

    assert v1.content_sha256 == "sha256:fa25ba4dd63e7ca2a420950b6fb7997ae3397e6af1e65f00fd4761472878bd46"
    assert v2.parent_version == 1
    assert v2.content_sha256 == "sha256:4c7f5913ccf15efa6aa37d49521493e11e39df9185ee9002cc365580d1ab91fa"
    assert v3.parent_version == 2
    assert v3.content_sha256 == "sha256:de1b42d7d035091ab0e3826db71e2008c257b812ba10ae064c1814ac78c36256"
    cash = [m for m in v2.members if m.factor_id == "uf_cash_quality"]
    assert len(cash) == 1
    member = cash[0]
    assert member.membership_status == "watch"
    assert member.research_only is True
    assert member.direction == "high"
    assert member.weight == 0.25
    assert member.definition_fingerprint == "sha256:4c5ee6321450bddc1f797d483d730184bb483cd20831c5e2602e9b31f4795a5f"


def test_v4_preserves_v3_research_semantics_and_resolves_all_members() -> None:
    store = FactorSetStore(DATA)
    v3 = store.load_version(SET_ID, 3)
    v4 = store.load_version(SET_ID, 4)

    assert v4.parent_version == 3
    assert v4.content_sha256 == "sha256:217d942e8f646bc527451fa541a5aea1b8ca0b18c0a5d8cf0477b1642e6707f1"
    assert v4.change_reason == "resolver 注册合规修复，不改变研究结论"
    assert v4.scope == v3.scope
    assert v4.preflight.reference_status == "pass"
    assert v4.preflight.weight_status == "pass"
    assert [
        (
            item.factor_id,
            item.factor_version,
            item.role,
            item.membership_status,
            item.direction,
            item.weight,
            item.research_only,
            item.rationale,
            item.evidence_refs,
        )
        for item in v4.members
    ] == [
        (
            item.factor_id,
            item.factor_version,
            item.role,
            item.membership_status,
            item.direction,
            item.weight,
            item.research_only,
            item.rationale,
            item.evidence_refs,
        )
        for item in v3.members
    ]
    for item in v4.members:
        resolved = store.resolver.resolve(item.factor_id)
        assert resolved.reference_kind == "registered_factor"
        assert resolved.definition_fingerprint == item.definition_fingerprint
    store._validate_members(v4.members, active_head=False)


def test_v4_head_is_watch_only_and_v1_to_v3_still_loadable() -> None:
    store = FactorSetStore(DATA)
    head = store.head(SET_ID)
    assert head is not None
    assert head.state == "watch"
    assert head.watch_version == 4
    assert head.active_version is None
    assert store.load_version(SET_ID, 1).version == 1
    assert store.load_version(SET_ID, 2).version == 2
    assert store.load_version(SET_ID, 3).version == 3
