from __future__ import annotations

from pathlib import Path

from app.factor_research.sets import FactorSetStore

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
SET_ID = "research_ep_gated_v1"
R661A_RESULT_SHA256 = "sha256:972e2e54ec2e716f4f969a3545b63174a60f18cbf2adfaabbdc38438160b74b6"
R468_RESULT_SHA256 = "sha256:d0dbaf93cde3873224ceef8dc535e6f0fd149ef1589bc6f075c800d883fea812"


def _member(version, factor_id: str):
    matches = [item for item in version.members if item.factor_id == factor_id]
    assert len(matches) == 1
    return matches[0]


def test_v5_registers_r662_candidates_without_rewriting_v4() -> None:
    store = FactorSetStore(DATA)
    v4 = store.load_version(SET_ID, 4)
    v5 = store.load_version(SET_ID, 5)

    assert v4.content_sha256 == "sha256:217d942e8f646bc527451fa541a5aea1b8ca0b18c0a5d8cf0477b1642e6707f1"
    assert v5.parent_version == 4
    assert v5.content_sha256 == "sha256:91f4ce2561f181a76955144bc166249718f925558560e3f46ed0722371f2aab7"
    assert v5.change_reason == "R662 登记 R661A 三个统计候选的 research-only watch v5；固定 0.10 权重，industry_mom 使用 train-only low 反向，不修改 v4、不激活。"
    assert v5.members[:2] == v4.members
    assert v5.scope["research_only"] == "true"
    assert v5.scope["r662_missing_policy"] == "no_zero_fill"
    assert v5.scope["weight_semantics"] == "research_overlay_weight_1p5_not_normalized_active_portfolio"

    expected = {
        "ext_alt_hs300_margin_chg_1m_low": "high",
        "ext_alt_hs300_industry_mom_20d": "low",
        "inventory_growth_minus_cogs_growth": "low",
    }
    for factor_id, direction in expected.items():
        member = _member(v5, factor_id)
        assert member.role == "alpha"
        assert member.membership_status == "watch"
        assert member.research_only is True
        assert member.direction == direction
        assert member.weight == 0.10
        assert member.factor_version == 1
        assert member.definition_fingerprint == store.resolver.resolve(factor_id).definition_fingerprint
        assert any(
            ref.get("path") == "factor_research/research/r661a_full_library_incremental_screen_result.json"
            and ref.get("sha256") == R661A_RESULT_SHA256
            for ref in member.evidence_refs
        )

    inventory = _member(v5, "inventory_growth_minus_cogs_growth")
    assert "coverage_limited" in inventory.rationale
    assert "no_zero_fill" in inventory.rationale
    assert any(
        ref.get("path") == "factor_research/research/r468_operating_efficiency_sleeve_2026-11-22.json"
        and ref.get("sha256") == R468_RESULT_SHA256
        for ref in inventory.evidence_refs
    )

    store._validate_members(v5.members, active_head=False)
    assert store.stale_reasons(v5) == []
    head = store.head(SET_ID)
    assert head is not None
    assert head.active_version is None
