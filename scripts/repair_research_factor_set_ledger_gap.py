#!/usr/bin/env python3
"""Backfill missing ``set_version_created`` records for immutable v5-v9 files.

The v5-v9 files are historical branch artifacts whose content hashes were
already frozen.  This repair only appends the missing ledger records in
version order after verifying every file; it never rewrites a version file,
the set head, or any existing ledger record.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any


def _project_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _ensure_backend_path() -> None:
    backend = str(_project_root() / "backend")
    if backend not in sys.path:
        sys.path.insert(0, backend)


_ensure_backend_path()

from app.factor_research.fingerprints import content_hash, sha256_json  # noqa: E402
from app.factor_research.ledger import ResearchLedger  # noqa: E402
from app.factor_research.models import FactorSetVersion, SetHead  # noqa: E402
from app.factor_research.sets import _version_hash_payload  # noqa: E402

SET_ID = "research_ep_gated_v1"
MISSING_VERSIONS = (5, 6, 7, 8, 9)
PARENT_VERSION = 4
CATALOG_SNAPSHOT_ID = "sha256:dbd6402def42df5d1ba6dba509e72493e54db401ea7acad6a13cc6edee418f83"
EXPECTED_CONTENT_SHA256 = {
    5: "sha256:91f4ce2561f181a76955144bc166249718f925558560e3f46ed0722371f2aab7",
    6: "sha256:ffa1e405b722105ce3ddb3fe05414fc02e0eacad1006cac8d540fd027f3c788f",
    7: "sha256:b03b37c6b688c203c1bcf0e362e50a44f51b7c1e2d192b08e673d0f7cdcd6108",
    8: "sha256:b56186337c7ace29cd64efb97c5171b110b8d31ca1980657e42d3da00d79fd34",
    9: "sha256:3bdf5ca71531ab2f4ff14e53159acb0e519b81b68ac5453ae1cb9778981943ef",
}


def _normalize_data_dir(data_dir: Path) -> Path:
    candidate = Path(data_dir).expanduser().resolve()
    if (candidate / "factor_research").is_dir():
        return candidate
    if candidate.name == "factor_research" and (candidate.parent / "ext_data").is_dir():
        return candidate.parent
    return candidate


def _version_path(data_dir: Path, version: int) -> Path:
    return data_dir / "factor_research" / "sets" / SET_ID / "versions" / f"v{version:04d}.json"


def _head_path(data_dir: Path) -> Path:
    return data_dir / "factor_research" / "sets" / SET_ID / "head.json"


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _head_token(head: SetHead) -> str:
    payload = head.model_dump(mode="json")
    payload.pop("updated_at", None)
    payload.pop("ledger_record_id", None)
    return sha256_json(payload)


def _load_and_verify_version(data_dir: Path, version: int) -> tuple[FactorSetVersion, str]:
    path = _version_path(data_dir, version)
    if not path.is_file():
        raise FileNotFoundError(f"missing immutable factor-set version: {path}")
    raw = path.read_bytes()
    file_sha256 = hashlib.sha256(raw).hexdigest()
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"invalid JSON in factor-set version: {path}") from exc
    try:
        item = FactorSetVersion.model_validate(payload)
    except Exception as exc:  # fail closed with the file identity
        raise RuntimeError(f"invalid factor-set version schema: {path}: {exc}") from exc
    recomputed = content_hash(
        _version_hash_payload(item.model_dump(mode="json")),
        "content_sha256",
    )
    if recomputed != item.content_sha256:
        raise RuntimeError(
            f"factor-set version content hash drift: {path}: "
            f"stored={item.content_sha256} recomputed={recomputed}"
        )
    expected = EXPECTED_CONTENT_SHA256[version]
    if item.content_sha256 != expected:
        raise RuntimeError(
            f"unexpected factor-set version content hash: v{version}: "
            f"{item.content_sha256} != {expected}"
        )
    if item.set_id != SET_ID or item.version != version:
        raise RuntimeError(
            f"factor-set version identity drift: {path}: "
            f"set_id={item.set_id!r} version={item.version!r}"
        )
    if item.parent_version != PARENT_VERSION:
        raise RuntimeError(
            f"factor-set parent drift: v{version}: {item.parent_version!r} != {PARENT_VERSION}"
        )
    if item.catalog_snapshot_id != CATALOG_SNAPSHOT_ID:
        raise RuntimeError(
            f"factor-set catalog drift: v{version}: {item.catalog_snapshot_id} "
            f"!= {CATALOG_SNAPSHOT_ID}"
        )
    return item, file_sha256


def _set_version_records(records, version: int):
    return [
        record
        for record in records
        if record.set_id == SET_ID
        and record.operation == "set_version_created"
        and record.set_version == version
    ]


def _validate_existing_record(record, item: FactorSetVersion) -> None:
    if record.catalog_snapshot_id != item.catalog_snapshot_id:
        raise RuntimeError(
            f"existing set_version_created v{item.version} catalog mismatch: "
            f"{record.catalog_snapshot_id!r} != {item.catalog_snapshot_id}"
        )
    linked = (record.input_fingerprints or {}).get("content_sha256")
    if linked != item.content_sha256:
        raise RuntimeError(
            f"existing set_version_created v{item.version} content mismatch: "
            f"{linked!r} != {item.content_sha256}"
        )


def repair(data_dir: Path | None = None, *, dry_run: bool = False) -> dict[str, Any]:
    data_dir = _normalize_data_dir(Path(data_dir or (_project_root() / "data")))
    versions: dict[int, FactorSetVersion] = {}
    file_sha256_before: dict[int, str] = {}
    for version in MISSING_VERSIONS:
        item, file_sha = _load_and_verify_version(data_dir, version)
        versions[version] = item
        file_sha256_before[version] = file_sha

    head_path = _head_path(data_dir)
    if not head_path.is_file():
        raise FileNotFoundError(f"missing set head: {head_path}")
    head_bytes_before = head_path.read_bytes()
    head_before = SetHead.model_validate(json.loads(head_bytes_before.decode("utf-8")))
    head_token_before = _head_token(head_before)

    ledger = ResearchLedger(data_dir)
    records_before = ledger.records()
    existing: dict[int, Any] = {}
    for version in MISSING_VERSIONS:
        matches = _set_version_records(records_before, version)
        if len(matches) > 1:
            raise RuntimeError(
                f"duplicate set_version_created records for v{version}: "
                f"{[record.record_id for record in matches]}"
            )
        if matches:
            _validate_existing_record(matches[0], versions[version])
            existing[version] = matches[0]

    appended: list[dict[str, Any]] = []
    if not dry_run:
        for version in MISSING_VERSIONS:
            if version in existing:
                continue
            item = versions[version]
            record = ledger.append(
                "set_version_created",
                actor="research",
                payload={
                    "set_id": SET_ID,
                    "set_version": version,
                    "catalog_snapshot_id": item.catalog_snapshot_id,
                    "reason": (
                        "backfill missing set_version_created from existing "
                        f"immutable v{version:04d} content"
                    ),
                    "input_fingerprints": {"content_sha256": item.content_sha256},
                },
            )
            appended.append(
                {
                    "version": version,
                    "sequence": record.sequence,
                    "record_id": record.record_id,
                    "record_hash": record.record_hash,
                }
            )

    head_bytes_after = head_path.read_bytes()
    if head_bytes_after != head_bytes_before:
        raise RuntimeError("set head.json changed during ledger repair")
    head_after = SetHead.model_validate(json.loads(head_bytes_after.decode("utf-8")))
    head_token_after = _head_token(head_after)
    if head_token_after != head_token_before:
        raise RuntimeError(
            f"set head token changed during ledger repair: "
            f"{head_token_before} != {head_token_after}"
        )

    file_sha256_after: dict[int, str] = {}
    for version in MISSING_VERSIONS:
        path = _version_path(data_dir, version)
        if not path.is_file():
            raise RuntimeError(f"factor-set version disappeared during repair: {path}")
        file_sha256_after[version] = _sha256_file(path)
        if file_sha256_after[version] != file_sha256_before[version]:
            raise RuntimeError(f"factor-set version bytes changed during repair: {path}")

    records_after = records_before if dry_run else ledger.records()
    verified_records: dict[int, dict[str, Any]] = {}
    for version in MISSING_VERSIONS:
        matches = _set_version_records(records_after, version)
        if dry_run and not matches:
            continue
        if len(matches) != 1:
            raise RuntimeError(
                f"expected exactly one set_version_created record for v{version}, "
                f"found {len(matches)}"
            )
        _validate_existing_record(matches[0], versions[version])
        verified_records[version] = {
            "sequence": matches[0].sequence,
            "record_id": matches[0].record_id,
        }

    return {
        "set_id": SET_ID,
        "versions": list(MISSING_VERSIONS),
        "appended": appended,
        "skipped": [version for version in MISSING_VERSIONS if version in existing],
        "head_token_before": head_token_before,
        "head_token_after": head_token_after,
        "head_unchanged": True,
        "version_files_unchanged": True,
        "version_file_sha256": {
            f"v{version:04d}": file_sha256_after[version] for version in MISSING_VERSIONS
        },
        "ledger_records": {
            f"v{version:04d}": verified_records.get(version) for version in MISSING_VERSIONS
        },
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=None)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    result = repair(args.data_dir, dry_run=args.dry_run)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
