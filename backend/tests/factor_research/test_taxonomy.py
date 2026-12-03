from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import pytest

from app.factor_research.taxonomy import validate_field_taxonomy

ROOT = Path(__file__).resolve().parents[3]
SYNC_SCRIPT = ROOT / "scripts" / "sync_factor_taxonomy.py"


def _taxonomy_sync_module():
    spec = importlib.util.spec_from_file_location("sync_factor_taxonomy_contract", SYNC_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_alt_hs300_taxonomy_covers_every_extension_field() -> None:
    config_path = ROOT / "data" / "ext_data" / "alt_hs300" / "config.json"
    taxonomy_path = ROOT / "data" / "factor_research" / "catalog" / "field_taxonomy.json"
    if not config_path.exists():
        pytest.skip("optional local alt_hs300 extension data is not present")
    config = json.loads(config_path.read_text(encoding="utf-8"))
    taxonomy = json.loads(taxonomy_path.read_text(encoding="utf-8"))
    expected = {f"ext_alt_hs300_{field['name']}" for field in config["fields"]}

    errors = validate_field_taxonomy(taxonomy, expected_factor_ids=expected)

    assert errors == []
    assert len(expected) == 109
    for record in taxonomy["records"]:
        for evidence in record["evidence_refs"]:
            path = ROOT / evidence["path"]
            digest = "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
            assert evidence["sha256"] == digest


def test_taxonomy_rejects_missing_evidence_and_unknown_enums() -> None:
    payload = {
        "schema_version": 1,
        "records": [{
            "factor_id": "ext_demo_x",
            "data_class": "mystery",
            "cross_section_type": "sectorish",
            "pit_hint": "probably",
            "asset_types": ["stock"],
            "source_field": "x",
            "zero_is_missing": False,
            "classification_confidence": 0.5,
            "evidence_refs": [],
        }],
    }

    errors = validate_field_taxonomy(payload)

    assert any("data_class" in item for item in errors)
    assert any("cross_section_type" in item for item in errors)
    assert any("pit_hint" in item for item in errors)
    assert any("evidence_refs" in item for item in errors)


def test_extension_data_detection_skips_config_only_sources(tmp_path: Path) -> None:
    module = _taxonomy_sync_module()
    config_path = tmp_path / "ext_data" / "ext_empty" / "config.json"
    config_path.parent.mkdir(parents=True)
    config_path.write_text(
        json.dumps({"id": "ext_empty", "mode": "timeseries", "fields": []}),
        encoding="utf-8",
    )

    assert not module._has_collected_extension_data(
        {"id": "ext_empty", "mode": "timeseries"}, config_path
    )


def test_extension_data_detection_accepts_snapshot_partition(tmp_path: Path) -> None:
    module = _taxonomy_sync_module()
    config_path = tmp_path / "ext_data" / "ext_snapshot" / "config.json"
    config_path.parent.mkdir(parents=True)
    config_path.write_text("{}", encoding="utf-8")
    (config_path.parent / "part.parquet").write_bytes(b"snapshot")

    assert module._has_collected_extension_data({"mode": "snapshot"}, config_path)


def test_extension_data_detection_accepts_timeseries_partition(tmp_path: Path) -> None:
    module = _taxonomy_sync_module()
    config_path = tmp_path / "ext_data" / "ext_timeseries" / "config.json"
    config_path.parent.mkdir(parents=True)
    config_path.write_text("{}", encoding="utf-8")
    partition = config_path.parent / "timeseries" / "date=2026-11-28"
    partition.mkdir(parents=True)
    (partition / "part.parquet").write_bytes(b"timeseries")

    assert module._has_collected_extension_data({"mode": "timeseries"}, config_path)


def test_auction_taxonomy_covers_collected_numeric_fields() -> None:
    config_path = ROOT / "data" / "ext_data" / "ext_auction_scan" / "config.json"
    timeseries = config_path.parent / "timeseries"
    if not config_path.exists() or not any(timeseries.glob("date=*/part.parquet")):
        pytest.skip("optional local ext_auction_scan data is not present")

    config = json.loads(config_path.read_text(encoding="utf-8"))
    taxonomy = json.loads(
        (ROOT / "data" / "factor_research" / "catalog" / "field_taxonomy.json").read_text(
            encoding="utf-8"
        )
    )
    expected = {
        f"ext_ext_auction_scan_{field['name']}"
        for field in config["fields"]
        if field.get("dtype") in {"int", "float"}
    }

    errors = validate_field_taxonomy(taxonomy, expected_factor_ids=expected)
    assert errors == []

    records = {record["factor_id"]: record for record in taxonomy["records"]}
    for factor_id in expected:
        record = records[factor_id]
        assert record["cross_section_type"] == "event_sparse"
        assert record["pit_hint"] == "declared"
        assert record["future_data_status"] == "clear"
        assert record["minimum_informative_symbols_per_date"] == 3
