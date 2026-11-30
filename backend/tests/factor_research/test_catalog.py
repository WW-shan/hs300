from __future__ import annotations

import hashlib
import json
from pathlib import Path

from app.factor_research import catalog as catalog_module
from app.factor_research.catalog import (
    build_catalog,
    load_catalog,
    load_latest_catalog,
    save_catalog,
)


def test_catalog_contains_registry_and_physical_columns(tmp_path: Path, monkeypatch) -> None:
    from app import config as app_config

    monkeypatch.setattr(app_config.settings, "data_dir", tmp_path)
    snapshot = build_catalog(tmp_path, generated_at="2026-11-10T00:00:00Z")
    assert snapshot.factor_count >= 81
    assert any(item.factor_id == "momentum_20d" for item in snapshot.factors)
    assert any(column.column_id == "amount" for column in snapshot.physical_columns)
    assert any(column.column_id == "consecutive_limit_ups" for column in snapshot.physical_columns)
    assert snapshot.snapshot_id.startswith("sha256:")
    assert snapshot.source_completeness == "complete"


def test_catalog_snapshot_roundtrip(tmp_path: Path, monkeypatch) -> None:
    from app import config as app_config

    monkeypatch.setattr(app_config.settings, "data_dir", tmp_path)
    snapshot = build_catalog(tmp_path, generated_at="2026-11-10T00:00:00Z")
    path = save_catalog(tmp_path, snapshot)
    assert path.exists()
    assert load_catalog(tmp_path, snapshot.snapshot_id) == snapshot
    assert load_latest_catalog(tmp_path) == snapshot
    latest = tmp_path / "factor_research" / "catalog" / "latest.json"
    sidecar = latest.with_name(latest.name + ".sha256")
    assert sidecar.read_text(encoding="ascii").split()[0] == hashlib.sha256(
        latest.read_bytes()
    ).hexdigest()


def test_catalog_fingerprints_are_stable(tmp_path: Path, monkeypatch) -> None:
    from app import config as app_config

    monkeypatch.setattr(app_config.settings, "data_dir", tmp_path)
    first = build_catalog(tmp_path, generated_at="2026-11-10T00:00:00Z")
    second = build_catalog(tmp_path, generated_at="2026-11-11T00:00:00Z")
    assert first.snapshot_id == second.snapshot_id
    assert first.registry_fingerprint == second.registry_fingerprint


def test_latest_pointer_can_be_rebuilt_after_delete(tmp_path: Path, monkeypatch) -> None:
    from app import config as app_config

    monkeypatch.setattr(app_config.settings, "data_dir", tmp_path)
    snapshot = build_catalog(tmp_path, generated_at="2026-11-10T00:00:00Z")
    save_catalog(tmp_path, snapshot)
    latest = tmp_path / "factor_research" / "catalog" / "latest.json"
    latest.unlink()
    save_catalog(tmp_path, snapshot)
    assert latest.exists()
    sidecar = latest.with_name(latest.name + ".sha256")
    assert sidecar.read_text(encoding="ascii").split()[0] == hashlib.sha256(
        latest.read_bytes()
    ).hexdigest()


def test_catalog_applies_explicit_taxonomy_classification(tmp_path: Path, monkeypatch) -> None:
    from app import config as app_config

    monkeypatch.setattr(app_config.settings, "data_dir", tmp_path)
    taxonomy_path = tmp_path / "factor_research" / "catalog" / "field_taxonomy.json"
    taxonomy_path.parent.mkdir(parents=True)
    taxonomy_path.write_text(json.dumps({
        "schema_version": 1,
        "records": [{
            "factor_id": "momentum_20d",
            "data_class": "sentiment",
            "cross_section_type": "event_sparse",
            "pit_hint": "declared",
            "asset_types": ["stock"],
            "source_field": "momentum_20d",
            "zero_is_missing": True,
            "direction": "low",
            "classification_confidence": 0.8,
            "evidence_refs": [{"path": "test", "sha256": "sha256:" + "a" * 64}],
        }],
    }), encoding="utf-8")

    snapshot = build_catalog(tmp_path, generated_at="2026-11-10T00:00:00Z")
    factor = next(item for item in snapshot.factors if item.factor_id == "momentum_20d")

    assert factor.data_class == "sentiment"
    assert factor.cross_section_type == "event_sparse"
    assert factor.pit_status == "declared"
    assert factor.direction == "low"
    assert factor.classification_confidence == 0.8
    assert factor.classification_ref is not None


def test_successful_dynamic_factor_load_is_not_a_source_error(tmp_path: Path, monkeypatch) -> None:
    custom_dir = tmp_path / "user_data" / "custom_factors"
    custom_dir.mkdir(parents=True)
    (custom_dir / "uf_loaded.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(catalog_module, "all_factors", lambda asset_type=None: [])
    monkeypatch.setattr(
        catalog_module.store,
        "load_into_registry",
        lambda data_dir: ["uf_loaded"],
    )

    assert catalog_module._load_dynamic(tmp_path) == []
