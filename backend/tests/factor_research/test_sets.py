from __future__ import annotations

from pathlib import Path

import pytest

from app.factor_research.sets import (
    AuditRequiredError,
    FactorSetStore,
    SetConflictError,
)


def test_set_version_cannot_be_overwritten(tmp_path: Path) -> None:
    store = FactorSetStore(tmp_path)
    version = store.create_version("core_v1", [], None, None, "初始化")
    assert version.version == 1
    with pytest.raises(SetConflictError):
        store.create_version("core_v1", [], None, None, "重复")


def test_active_requires_audit_checker(tmp_path: Path) -> None:
    store = FactorSetStore(tmp_path)
    store.create_version(
        "core_v1",
        [{
            "factor_id": "momentum_20d",
            "role": "alpha",
            "membership_status": "active",
            "direction": "high",
            "weight": 1.0,
        }],
        None,
        None,
        "初始化",
    )
    with pytest.raises(AuditRequiredError):
        store.set_head("core_v1", "active", 1, None, "直接激活")


def test_watch_head_is_allowed_without_audit(tmp_path: Path) -> None:
    store = FactorSetStore(tmp_path)
    store.create_version("core_v1", [], None, None, "初始化")
    head = store.set_head("core_v1", "watch", 1, None, "只看不激活")
    assert head.state == "watch"
    assert head.watch_version == 1
    assert head.active_version is None


def test_active_with_fake_audit_is_allowed_for_research_set(tmp_path: Path) -> None:
    store = FactorSetStore(tmp_path)
    store.create_version(
        "core_v1",
        [{
            "factor_id": "momentum_20d",
            "role": "alpha",
            "membership_status": "active",
            "direction": "high",
            "weight": 1.0,
        }],
        None,
        None,
        "初始化",
    )
    head = store.set_head(
        "core_v1",
        "active",
        1,
        None,
        "审计通过",
        audit_checker=lambda _set_id, _version: {
            "integrity": "pass",
            "incremental": "positive",
            "parameter_status": "pass",
            "investability": "paper_ready",
            "source_completeness": "complete",
        },
    )
    assert head.state == "active"
    assert head.active_version == 1


def test_research_only_watch_alpha_allows_explicit_research_weight(tmp_path: Path) -> None:
    store = FactorSetStore(tmp_path)
    version = store.create_version(
        "research_ep_gated_v1",
        [{
            "factor_id": "momentum_20d",
            "role": "alpha",
            "membership_status": "watch",
            "direction": "high",
            "weight": 1.5,
            "research_only": True,
        }],
        None,
        None,
        "登记 research-only EP 研究权重",
        scope={"asset_type": "stock", "research_only": "true"},
    )
    assert version.members[0].research_only is True
    assert version.members[0].weight == 1.5
    assert store.load_version("research_ep_gated_v1", 1).content_sha256 == version.content_sha256


def test_research_only_member_cannot_be_active(tmp_path: Path) -> None:
    store = FactorSetStore(tmp_path)
    with pytest.raises(ValueError, match="research-only"):
        store.create_version(
            "research_ep_gated_v1",
            [{
                "factor_id": "momentum_20d",
                "role": "alpha",
                "membership_status": "active",
                "direction": "high",
                "weight": 1.0,
                "research_only": True,
            }],
            None,
            None,
            "research-only 不得伪装 active",
        )


def test_default_research_only_does_not_change_version_hash(tmp_path: Path) -> None:
    store = FactorSetStore(tmp_path)
    version = store.create_version(
        "core_v1",
        [{
            "factor_id": "momentum_20d",
            "role": "alpha",
            "membership_status": "watch",
            "direction": "high",
            "weight": 1.0,
        }],
        None,
        None,
        "兼容旧 watch 版本",
    )
    assert "research_only" not in version.members[0].model_dump(exclude={"research_only"})
    assert store.load_version("core_v1", 1).content_sha256 == version.content_sha256


def test_parent_version_must_exist(tmp_path: Path) -> None:
    store = FactorSetStore(tmp_path)
    store.create_version("core_v1", [], None, None, "初始化")
    store.set_head("core_v1", "watch", 1, None, "watch")
    head = store.head("core_v1")
    token = store._head_token(head)
    with pytest.raises(ValueError):
        store.create_version("core_v1", [], 99, token, "坏父版本")
