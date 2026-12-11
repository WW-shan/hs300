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
SCRIPT = ROOT / "scripts/register_r672_research_factor_set.py"
FACTOR_ID = "ret_skew_20d"
RESOLVER_FINGERPRINT = "sha256:e6683ab1403751c7596791eaec53397a91826f44de4eb1d21c027917fa434534"
V9_FILE_SHA256 = "b35f4d885cacc1da49da54f8bbddb227e9824222335640129826d13cfbce3f40"
V9_CONTENT_SHA256 = "sha256:3bdf5ca71531ab2f4ff14e53159acb0e519b81b68ac5453ae1cb9778981943ef"


def _module() -> Any:
    spec = importlib.util.spec_from_file_location("register_r672_factor_set_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _version() -> Any:
    return FactorSetStore(DATA).load_version(SET_ID, 9)


def _member(version: Any) -> Any:
    rows = [row for row in version.members if row.factor_id == FACTOR_ID]
    assert len(rows) == 1
    return rows[0]


def test_r672_registration_contract() -> None:
    module = _module()
    assert module.VERSION == 9
    assert module.PARENT_VERSION == 4
    assert module.FACTOR_ID == FACTOR_ID
    assert module.DIRECTION == "low"
    assert pytest.approx(0.05) == module.WEIGHT
    assert module.EXPECTED_RESOLVER_FINGERPRINT == RESOLVER_FINGERPRINT


def test_v9_is_research_watch_fixed_283_and_does_not_move_head() -> None:
    version = _version()
    member = _member(version)
    assert version.parent_version == 4
    assert version.scope["universe"] == "fixed_r661a_283"
    assert version.scope["active_version"] == "null"
    assert member.direction == "low"
    assert member.weight == pytest.approx(0.05)
    assert member.membership_status == "watch"
    assert member.research_only is True
    assert member.definition_fingerprint == RESOLVER_FINGERPRINT
    head = json.loads((DATA / "factor_research/sets" / SET_ID / "head.json").read_text())
    assert head["watch_version"] == 4
    assert head["active_version"] is None


def test_v9_evidence_paths_are_relative_and_negative_lineage_is_bound() -> None:
    member = _member(_version())
    paths = [ref["path"] for ref in member.evidence_refs]
    assert paths
    assert not any(Path(path).is_absolute() for path in paths)
    assert "factor_research/research/r671a2_skew_reserve_lineage_result.json" in paths
    assert "strategies/ai/.iterations/ai_hs300_multi_factor_rank/evidence/r249_low_stock_skew.json" in paths
    assert "strategies/ai/.iterations/ai_hs300_multi_factor_rank/evidence/r261_quality_low_lottery.json" in paths
    assert "../docs/research-audits/2026-12-11-r663-candidate-review.md" in paths


def test_v9_sidecar_and_old_versions_are_frozen() -> None:
    path = DATA / "factor_research/sets" / SET_ID / "versions" / "v0009.json"
    assert hashlib.sha256(path.read_bytes()).hexdigest() == V9_FILE_SHA256
    sidecar = path.with_name(path.name + ".sha256")
    assert sidecar.read_text(encoding="ascii").split()[0] == V9_FILE_SHA256
    assert _version().content_sha256 == V9_CONTENT_SHA256
    module = _module()
    for version, expected in module.EXPECTED_OLD_VERSION_FILE_SHA256.items():
        old = path.with_name(f"v{version:04d}.json")
        assert hashlib.sha256(old.read_bytes()).hexdigest() == expected


def test_generator_reproduces_v9_with_fixed_timestamp() -> None:
    version = _version()
    rebuilt = _module().build_version(DATA, created_at=version.created_at)
    assert rebuilt.model_dump(mode="json") == version.model_dump(mode="json")


def test_resolver_or_direction_drift_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    module = _module()
    monkeypatch.setattr(module, "EXPECTED_RESOLVER_FINGERPRINT", "sha256:" + "0" * 64)
    with pytest.raises(RuntimeError, match="resolver fingerprint"):
        module.build_version(DATA, created_at="2026-12-12T00:00:00Z")
    monkeypatch.undo()
    module = _module()
    monkeypatch.setattr(module, "DIRECTION", "high")
    with pytest.raises(RuntimeError, match="R671A2 low-skew watch"):
        module.build_version(DATA, created_at="2026-12-12T00:00:00Z")
