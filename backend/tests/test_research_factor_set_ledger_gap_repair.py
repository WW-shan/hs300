from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from app.factor_research.fingerprints import sha256_json
from app.factor_research.ledger import ResearchLedger
from app.factor_research.models import SetHead

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
SCRIPT = ROOT / "scripts" / "repair_research_factor_set_ledger_gap.py"
SET_ID = "research_ep_gated_v1"
REAL_VERSIONS = DATA / "factor_research" / "sets" / SET_ID / "versions"
REAL_HEAD = DATA / "factor_research" / "sets" / SET_ID / "head.json"
HEAD_TOKEN = "sha256:19b4ae3f1becf7666a5e17c62f607d52752c64b6a7b84c4d80030390d4762168"
EXPECTED_CONTENT_SHA256 = {
    5: "sha256:91f4ce2561f181a76955144bc166249718f925558560e3f46ed0722371f2aab7",
    6: "sha256:ffa1e405b722105ce3ddb3fe05414fc02e0eacad1006cac8d540fd027f3c788f",
    7: "sha256:b03b37c6b688c203c1bcf0e362e50a44f51b7c1e2d192b08e673d0f7cdcd6108",
    8: "sha256:b56186337c7ace29cd64efb97c5171b110b8d31ca1980657e42d3da00d79fd34",
    9: "sha256:3bdf5ca71531ab2f4ff14e53159acb0e519b81b68ac5453ae1cb9778981943ef",
}
EXPECTED_FILE_SHA256 = {
    5: "896cd710e9272127b0c988cea9891a558dad82fc014cd0da60882855921685b8",
    6: "c782fb6ebf7c96d0c4ed6c820699e7e20fab625ad2de0d49b53511dfd17876de",
    7: "e9a219988878aadfc5bc3428cb2d10d2f76b64e861a1ac2e1ee1bf9c036045c1",
    8: "6ef51e3fb49c0e2531c5a3d67ea293c5a1e0e7e155a786c92f318930f8e1403b",
    9: "b35f4d885cacc1da49da54f8bbddb227e9824222335640129826d13cfbce3f40",
}


def _module() -> Any:
    assert SCRIPT.is_file(), f"missing ledger gap repair script: {SCRIPT}"
    spec = importlib.util.spec_from_file_location("repair_factor_set_ledger_gap_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _seed_data(
    tmp_path: Path,
    *,
    missing: tuple[int, ...] = (),
    invalid: tuple[int, ...] = (),
    corrupt: tuple[int, ...] = (),
    existing: tuple[int, ...] = (),
    existing_hash_override: dict[int, str] | None = None,
) -> Path:
    data = tmp_path / "data"
    versions_dir = data / "factor_research" / "sets" / SET_ID / "versions"
    versions_dir.mkdir(parents=True)
    for version in range(1, 10):
        shutil.copy2(
            REAL_VERSIONS / f"v{version:04d}.json",
            versions_dir / f"v{version:04d}.json",
        )
    head_path = data / "factor_research" / "sets" / SET_ID / "head.json"
    head_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(REAL_HEAD, head_path)

    ledger = ResearchLedger(data)
    for version in range(1, 5):
        item = json.loads((versions_dir / f"v{version:04d}.json").read_text(encoding="utf-8"))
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
    overrides = existing_hash_override or {}
    for version in existing:
        item = json.loads((versions_dir / f"v{version:04d}.json").read_text(encoding="utf-8"))
        ledger.append(
            "set_version_created",
            payload={
                "set_id": SET_ID,
                "set_version": version,
                "catalog_snapshot_id": item["catalog_snapshot_id"],
                "reason": f"pre-existing v{version}",
                "input_fingerprints": {
                    "content_sha256": overrides.get(version, item["content_sha256"])
                },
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

    for version in missing:
        (versions_dir / f"v{version:04d}.json").unlink()
    for version in invalid:
        (versions_dir / f"v{version:04d}.json").write_text("{broken\n", encoding="utf-8")
    for version in corrupt:
        path = versions_dir / f"v{version:04d}.json"
        payload = json.loads(path.read_text(encoding="utf-8"))
        payload["change_reason"] = str(payload.get("change_reason", "")) + " tampered"
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return data


def _created_records(data: Path) -> list[Any]:
    return [
        record
        for record in ResearchLedger(data).records()
        if record.set_id == SET_ID and record.operation == "set_version_created"
    ]


def _version_file_hashes(data: Path) -> dict[int, str]:
    versions = data / "factor_research" / "sets" / SET_ID / "versions"
    return {
        version: hashlib.sha256((versions / f"v{version:04d}.json").read_bytes()).hexdigest()
        for version in range(1, 10)
    }


def test_repair_contract_constants() -> None:
    module = _module()
    assert module.SET_ID == SET_ID
    assert module.MISSING_VERSIONS == (5, 6, 7, 8, 9)
    assert module.PARENT_VERSION == 4
    assert module.CATALOG_SNAPSHOT_ID == (
        "sha256:dbd6402def42df5d1ba6dba509e72493e54db401ea7acad6a13cc6edee418f83"
    )
    assert module.EXPECTED_CONTENT_SHA256 == EXPECTED_CONTENT_SHA256


def test_repair_appends_missing_v5_to_v9_in_order_and_preserves_head(tmp_path: Path) -> None:
    module = _module()
    data = _seed_data(tmp_path)
    head_path = data / "factor_research" / "sets" / SET_ID / "head.json"
    head_before = head_path.read_bytes()
    files_before = _version_file_hashes(data)
    records_before = len(_created_records(data))

    result = module.repair(data)

    assert [item["version"] for item in result["appended"]] == [5, 6, 7, 8, 9]
    assert [item["sequence"] for item in result["appended"]] == list(
        range(records_before + 2, records_before + 7)
    )
    assert result["head_token_before"] == HEAD_TOKEN
    assert result["head_token_after"] == HEAD_TOKEN
    assert result["head_unchanged"] is True
    assert result["version_files_unchanged"] is True

    records = ResearchLedger(data).records()
    created = [
        record
        for record in records
        if record.set_id == SET_ID and record.operation == "set_version_created"
    ]
    repaired = [record for record in created if record.set_version in (5, 6, 7, 8, 9)]
    assert [record.set_version for record in repaired] == [5, 6, 7, 8, 9]
    for record in repaired:
        version = int(record.set_version)
        assert record.catalog_snapshot_id == (
            "sha256:dbd6402def42df5d1ba6dba509e72493e54db401ea7acad6a13cc6edee418f83"
        )
        assert record.input_fingerprints["content_sha256"] == EXPECTED_CONTENT_SHA256[version]
        assert record.reason == (
            f"backfill missing set_version_created from existing immutable v{version:04d} content"
        )

    assert head_path.read_bytes() == head_before
    assert _version_file_hashes(data) == files_before
    for version, expected in EXPECTED_FILE_SHA256.items():
        assert files_before[version] == expected


def test_repair_is_idempotent(tmp_path: Path) -> None:
    module = _module()
    data = _seed_data(tmp_path)
    first = module.repair(data)
    second = module.repair(data)

    assert [item["version"] for item in first["appended"]] == [5, 6, 7, 8, 9]
    assert second["appended"] == []
    assert second["skipped"] == [5, 6, 7, 8, 9]
    assert len(_created_records(data)) == 9


def test_repair_skips_one_existing_valid_record(tmp_path: Path) -> None:
    module = _module()
    data = _seed_data(tmp_path, existing=(5,))
    result = module.repair(data)

    assert [item["version"] for item in result["appended"]] == [6, 7, 8, 9]
    assert result["skipped"] == [5]
    assert len(_created_records(data)) == 9


def test_repair_fails_closed_on_missing_version_file(tmp_path: Path) -> None:
    module = _module()
    data = _seed_data(tmp_path, missing=(7,))
    with pytest.raises(FileNotFoundError, match="missing immutable factor-set version"):
        module.repair(data)
    assert [record.set_version for record in _created_records(data)] == [1, 2, 3, 4]


def test_repair_fails_closed_on_invalid_json_before_appending(tmp_path: Path) -> None:
    module = _module()
    data = _seed_data(tmp_path, invalid=(6,))
    with pytest.raises(RuntimeError, match="invalid JSON"):
        module.repair(data)
    assert [record.set_version for record in _created_records(data)] == [1, 2, 3, 4]


def test_repair_fails_closed_on_content_hash_drift_before_appending(tmp_path: Path) -> None:
    module = _module()
    data = _seed_data(tmp_path, corrupt=(8,))
    with pytest.raises(RuntimeError, match="content hash drift"):
        module.repair(data)
    assert [record.set_version for record in _created_records(data)] == [1, 2, 3, 4]


def test_repair_fails_closed_on_existing_record_content_mismatch(tmp_path: Path) -> None:
    module = _module()
    data = _seed_data(
        tmp_path,
        existing=(5,),
        existing_hash_override={5: "sha256:" + "0" * 64},
    )
    with pytest.raises(RuntimeError, match="existing set_version_created v5 content mismatch"):
        module.repair(data)
    assert [record.set_version for record in _created_records(data)] == [1, 2, 3, 4, 5]


def test_actual_ledger_and_version_files_are_repaired() -> None:
    records = ResearchLedger(DATA).records()
    for version, content_sha in EXPECTED_CONTENT_SHA256.items():
        matches = [
            record
            for record in records
            if record.set_id == SET_ID
            and record.operation == "set_version_created"
            and record.set_version == version
        ]
        assert len(matches) == 1
        assert matches[0].input_fingerprints["content_sha256"] == content_sha
        path = REAL_VERSIONS / f"v{version:04d}.json"
        assert hashlib.sha256(path.read_bytes()).hexdigest() == EXPECTED_FILE_SHA256[version]

    head = SetHead.model_validate(json.loads(REAL_HEAD.read_text(encoding="utf-8")))
    payload = head.model_dump(mode="json")
    payload.pop("updated_at", None)
    payload.pop("ledger_record_id", None)
    assert sha256_json(payload) == HEAD_TOKEN
