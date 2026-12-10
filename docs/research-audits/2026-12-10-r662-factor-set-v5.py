#!/usr/bin/env python3
"""Register the R662 candidate factor set version without changing the shared head."""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.factor_research.fingerprints import content_hash  # noqa: E402
from app.factor_research.models import FactorSetVersion  # noqa: E402
from app.factor_research.sets import FactorSetStore, _version_hash_payload  # noqa: E402

DATA = ROOT / "data"
SET_ID = "research_ep_gated_v1"
SET_ROOT = DATA / "factor_research" / "sets" / SET_ID
V4_PATH = SET_ROOT / "versions" / "v0004.json"
V5_PATH = SET_ROOT / "versions" / "v0005.json"
R661A_ROOT = DATA / "factor_research" / "research"
R661A_RESULT = R661A_ROOT / "r661a_full_library_incremental_screen_result.json"
R661A_PREREG = R661A_ROOT / "r661a_full_library_incremental_screen_preregistration.json"
R661A_MARKDOWN = R661A_ROOT / "r661a_full_library_incremental_screen_result.md"
R468_RESULT = R661A_ROOT / "r468_operating_efficiency_sleeve_2026-11-22.json"


def _file_sha256(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _sidecar(path: Path) -> None:
    path.with_name(path.name + ".sha256").write_text(
        f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n",
        encoding="ascii",
    )


def _evidence_refs(*, include_r468: bool = False) -> list[dict[str, str]]:
    refs = [
        {
            "kind": "statistical_screen_result",
            "path": str(R661A_RESULT.relative_to(DATA)),
            "sha256": _file_sha256(R661A_RESULT),
        },
        {
            "kind": "statistical_screen_preregistration",
            "path": str(R661A_PREREG.relative_to(DATA)),
            "sha256": _file_sha256(R661A_PREREG),
        },
        {
            "kind": "statistical_screen_markdown",
            "path": str(R661A_MARKDOWN.relative_to(DATA)),
            "sha256": _file_sha256(R661A_MARKDOWN),
        },
    ]
    if include_r468:
        refs.append(
            {
                "kind": "prior_negative_knowledge",
                "path": str(R468_RESULT.relative_to(DATA)),
                "sha256": _file_sha256(R468_RESULT),
            }
        )
    return refs


def main() -> int:
    if V5_PATH.exists():
        raise SystemExit(f"immutable v5 already exists: {V5_PATH}")

    v4_payload = json.loads(V4_PATH.read_text(encoding="utf-8"))
    v4_before = _file_sha256(V4_PATH)
    store = FactorSetStore(DATA)

    members = [dict(item) for item in v4_payload["members"]]
    candidates = (
        (
            "ext_alt_hs300_margin_chg_1m_low",
            "high",
            "R661A train-only direct candidate：partial NW t=2.3167、partial IC=0.0150、coverage=0.9863；validation/recent 负值仅披露。R662 以固定 0.10 原始/残差增量做 watch-only 检验，不激活。",
            False,
        ),
        (
            "ext_alt_hs300_industry_mom_20d",
            "low",
            "R661A train-only inverse candidate：registered high direction is intentionally overridden to low；partial NW t=2.0289、partial IC=0.0280、coverage=1.0000；validation/recent 仅披露。R662 固定 0.10 原始/残差增量，watch-only。",
            False,
        ),
        (
            "inventory_growth_minus_cogs_growth",
            "low",
            "R661A coverage_limited candidate：coverage=0.633902，no_zero_fill；direction=low，partial NW t=1.8883。R468 历史 operating-efficiency sleeve 负结论保留；R662 仅做固定 0.10 原始/残差增量，watch-only。",
            True,
        ),
    )
    for factor_id, direction, rationale, include_r468 in candidates:
        resolved = store.resolver.resolve(factor_id)
        if resolved.reference_kind != "registered_factor":
            raise RuntimeError(f"R662 candidate is not a registered factor: {factor_id}")
        if resolved.definition_fingerprint is None:
            raise RuntimeError(f"R662 candidate has no definition fingerprint: {factor_id}")
        members.append(
            {
                "factor_id": factor_id,
                "factor_version": resolved.factor_version,
                "definition_fingerprint": resolved.definition_fingerprint,
                "reference_kind": "registered_factor",
                "role": "alpha",
                "membership_status": "watch",
                "direction": direction,
                "weight": 0.10,
                "research_only": True,
                "rationale": rationale,
                "evidence_refs": _evidence_refs(include_r468=include_r468),
            }
        )

    scope = dict(v4_payload["scope"])
    scope["strategy_layer_rule"] = (
        "research_variants: K7 cash-quality 0.25 p10/c3 base; "
        "R662 fixed 0.10 candidate raw/residual and equal blend; watch only"
    )
    scope["r662_candidate_weight"] = "0.10"
    scope["r662_missing_policy"] = "no_zero_fill"
    scope["r662_candidate_directions"] = (
        "margin_chg_1m_low=high; industry_mom_20d=low_train_only_reverse; "
        "inventory_growth_minus_cogs_growth=low"
    )
    scope["r662_variant_families"] = (
        "three raw w0.10; three core-residual w0.10; one equal raw blend w0.10 total"
    )

    payload = {
        **{key: value for key, value in v4_payload.items() if key != "content_sha256"},
        "version": 5,
        "parent_version": 4,
        "created_at": datetime.now(UTC).isoformat(),
        "change_reason": (
            "R662 登记 R661A 三个统计候选的 research-only watch v5；固定 0.10 权重，"
            "industry_mom 使用 train-only low 反向，不修改 v4、不激活。"
        ),
        "members": members,
        "scope": scope,
    }
    payload["content_sha256"] = content_hash(_version_hash_payload(payload), "content_sha256")
    version = FactorSetVersion.model_validate(payload)
    store._validate_members(version.members, active_head=False)

    V5_PATH.parent.mkdir(parents=True, exist_ok=True)
    V5_PATH.write_text(
        json.dumps(version.model_dump(mode="json"), ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    _sidecar(V5_PATH)
    if _file_sha256(V4_PATH) != v4_before:
        raise RuntimeError("v4 bytes changed while registering v5")

    print(
        json.dumps(
            {
                "version": 5,
                "content_sha256": version.content_sha256,
                "members": [item.factor_id for item in version.members],
                "head_unchanged": True,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
