#!/usr/bin/env python3
"""Archive frozen K7 variants in the existing candidate library and research set."""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import register_r683_research_factor_set as previous  # noqa: E402

from app.factor_research.catalog import load_latest_catalog  # noqa: E402
from app.factor_research.fingerprints import hash_token, sha256_file  # noqa: E402
from app.factor_research.locking import (  # noqa: E402
    FileLock,
    atomic_write_json,
    atomic_write_sidecar,
)
from app.factor_research.research_contract import _read_verified_sidecar  # noqa: E402
from app.factor_research.scoring_adapter import factor_set_to_scoring  # noqa: E402
from app.factor_research.sets import FactorSetStore  # noqa: E402

SET_ID = previous.SET_ID
VERSION = 11
VERSION_FILE = f"factor_research/sets/{SET_ID}/versions/v{VERSION:04d}.json"
FROZEN_VERSIONS = {
    **previous.FROZEN_VERSION_FILE_SHA256,
    10: "810551ac5ea05fc699bacd3e348cd560e7c8d621e9532aa8c73e3fad1abcdb52",
}
VOL_RESOLVER = "sha256:cf47640d5c21f1ed97ee3d970ef66130afaabe2a98cbc04bf9d2a0c4f00dd724"
ARCHIVE = "research_variant_archived"
STUDIES = {
    "r700_volume_response": "1773b8cb682b6a92a7a9bce76a60a12345cea42271fbc2154e2cebf4ca5d1e2d",
    "r702_vol_regime": "1a26e65125aee217c0c07945794bf198f59dc8a68f03e67c3b07545f37b8df69",
    "r705_capital_overhang": "476b753addf91ced8461c66f50db8e86f031d35f7b1ed5789d25639a8bce80fa",
    "r706_action_participation": "ddef525b7c179fe3dfefccd84aac2d946003878bfd89afa856129f22df3d5ffe",
}


def _asset(data, name, digest, records):
    root = data / "factor_research/research"
    path = root / f"{name}_result.json"
    prereg = root / f"{name}_preregistration.json"
    actual, raw = _read_verified_sidecar(path)
    if actual != digest:
        raise ValueError(f"{name} result changed")
    result = json.loads(raw)
    prereg_digest, prereg_raw = _read_verified_sidecar(prereg)
    plan = json.loads(prereg_raw)
    rid = result["research_id"]
    sources = [r for r in records if r.operation == name + "_published"]
    if len(sources) != 1:
        raise ValueError(f"{name} requires exactly one publication")
    source = sources[0]
    relative = path.relative_to(data).as_posix()
    binding = {
        "research_id": rid,
        "result_sha256": digest,
        "preregistration_sha256": prereg_digest,
        "runner_sha256": result["runner_sha256"],
    }
    owners = [
        r.record_id for r in records for ref in r.evidence_refs if ref.get("path") == relative
    ]
    if (
        any(source.input_fingerprints.get(k) != v for k, v in binding.items())
        or result["preregistration_sha256"] != prereg_digest
        or plan["runner"] != result["runner"]
        or plan["runner_sha256"] != result["runner_sha256"]
        or hash_token(sha256_file(ROOT / plan["runner"])) != result["runner_sha256"]
        or hash_token(sha256_file(ROOT / plan["parameters"]["plan"]))
        != plan["input_hashes"][rid.lower() + "_plan_sha256"]
        or owners != [source.record_id]
        or [
            ref.get("sha256")
            for ref in source.input_fingerprints.get("evidence_sha256", [])
            if ref.get("path") == relative
        ]
        != ["sha256:" + digest]
        or plan["research_id"] != rid
        or plan["parameters"] != result["metrics"]["design"]
    ):
        raise ValueError(f"{name} publication mismatch")
    design = plan["parameters"]
    spec, diag = design["candidate_binding"], design["score_diagnostics"]
    gates = result["gate_results"]
    status = (
        "train_not_selected" if gates["not_run_as_confirmation"] else gates["validation_status"]
    )
    return {
        "id": spec["factor_id"],
        "version": 1,
        "kind": "historical_definition",
        "label": rid + " " + spec["variant"],
        "group": "K7",
        "research_id": rid,
        "direction": spec["factor_direction"],
        "variant": spec["variant"],
        "description": spec["formula"],
        "status": status,
        "research_only": True,
        "construction": spec,
        "score_fingerprint": design["score_fingerprint"],
        "coverage": {
            **{w: row["candidate_coverage"] for w, row in diag["windows"].items()},
            "full": diag["full_window"]["candidate_coverage"],
        },
        "train_comparison": result["metrics"]["train_comparison"],
        "source": {
            **binding,
            "record_id": source.record_id,
            "runner": plan["runner"],
            "result": relative,
            "plan": design["plan"],
            "preregistration": prereg.relative_to(data).as_posix(),
        },
    }


def _side(path):
    return path.with_name(path.name + ".sha256")


def _check_candidate(path, item):
    if _side(path).exists():
        _read_verified_sidecar(path)
    if path.exists() and json.loads(path.read_bytes()) != item:
        raise ValueError(f"candidate conflict: {path.name}")


def _versions(store, records):
    created = [r for r in records if r.set_id == SET_ID and r.operation == "set_version_created"]
    path = store._version_path(SET_ID, VERSION)
    expected = [*FROZEN_VERSIONS]
    if path.exists():
        expected.append(VERSION)
    if [r.set_version for r in created] != expected or (not path.exists() and _side(path).exists()):
        raise ValueError("unexpected research version history")
    for record in created:
        n = record.set_version
        version_path = store._version_path(SET_ID, n)
        if n < VERSION:
            if _read_verified_sidecar(version_path)[0] != FROZEN_VERSIONS[n]:
                raise ValueError(f"frozen v{n} changed")
        elif _side(version_path).exists():
            _read_verified_sidecar(version_path)
        version = store.load_version(SET_ID, n)
        if (
            version.set_id != SET_ID
            or version.version != n
            or version.content_sha256 != record.input_fingerprints.get("content_sha256")
            or version.catalog_snapshot_id != record.catalog_snapshot_id
            or version.catalog_snapshot_id != previous.CATALOG_SNAPSHOT_ID
        ):
            raise ValueError(f"version v{n} ledger mismatch")
    return version if version.version == VERSION else None


def _archive(data, version, relative, item):
    source = item["source"]
    return {
        "set_id": SET_ID,
        "set_version": VERSION,
        "factor_id": item["id"],
        "factor_version": item["version"],
        "catalog_snapshot_id": version.catalog_snapshot_id,
        "evidence_refs": [
            {"kind": "research_candidate", "path": relative},
            {"kind": "factor_set_version", "path": VERSION_FILE},
        ],
        "input_fingerprints": {
            "evidence_sha256": [
                {"path": path, "sha256": sha256_file(data / path)}
                for path in (relative, VERSION_FILE)
            ],
            "content_sha256": version.content_sha256,
            "source_record_id": source["record_id"],
            "source_result_sha256": source["result_sha256"],
            "source_preregistration_sha256": source["preregistration_sha256"],
            "source_runner_sha256": source["runner_sha256"],
        },
        "metrics": item["train_comparison"],
        "verdict": item["status"],
        "reason": item["variant"],
        "negative_knowledge": "仅保存历史诊断。不得据此按全期或近期表现改向、调权或扩展网格。",
    }


def _check_archives(data, records, version, entries):
    paths = {item["id"]: path for path, item in entries.items()}
    seen = set()
    for record in records:
        if (
            record.operation == ARCHIVE
            and record.set_id == SET_ID
            and record.set_version == VERSION
        ):
            relative = paths.get(record.factor_id)
            if version is None or relative is None or relative in seen:
                raise ValueError("unexpected or duplicate variant archive")
            expected = _archive(data, version, relative, entries[relative])
            if any(getattr(record, k) != v for k, v in expected.items()):
                raise ValueError("variant archive conflict")
            seen.add(relative)
        elif any(ref.get("path") in entries for ref in record.evidence_refs):
            raise ValueError("candidate already bound elsewhere")
    return seen


def register(data=ROOT / "data", *, write=False):
    catalog = load_latest_catalog(data)
    if not catalog or catalog.snapshot_id != previous.CATALOG_SNAPSHOT_ID:
        raise ValueError("expected frozen v4 catalog")
    store = FactorSetStore(data, catalog=catalog)
    head = store.head(SET_ID)
    parent = store.load_version(SET_ID, 4)
    if (
        store._head_token(head) != previous.EXPECTED_HEAD_SHA256
        or parent.content_sha256 != previous.V4_CONTENT_SHA256
        or store.stale_reasons(parent)
    ):
        raise ValueError("unexpected watch version or stale v4")
    root = store.root
    for path in (
        store.ledger.path,
        store.ledger.schema_path,
        root / "catalog/latest.json",
        root / "catalog/snapshots" / (hash_token(catalog.snapshot_id) + ".json"),
    ):
        _read_verified_sidecar(path)
    _, head_bytes = _read_verified_sidecar(store._head_path(SET_ID))
    if json.loads(head_bytes) != head.model_dump(mode="json"):
        raise ValueError("watch head disagrees with ledger")
    records = store.ledger.records()
    ledger_head = json.loads(_read_verified_sidecar(store.ledger.head_path)[1])
    if (
        ledger_head["last_sequence"] != len(records)
        or ledger_head["last_record_hash"] != records[-1].record_hash
    ):
        raise ValueError("ledger head mismatch")
    version = _versions(store, records)
    assets = [_asset(data, name, digest, records) for name, digest in STUDIES.items()]
    scope = {
        **parent.scope,
        "universe": "fixed_r661a_283",
        "historical_pit_claim": "false",
        "survivorship_bias": "acknowledged",
        "strategy_layer_rule": "R659A p10/c3, equal K7, 0.05 per historical trial only",
    }
    members = list(parent.members)
    entries = {}
    for item in assets:
        key = item["research_id"].lower()
        relative = f"factor_research/candidates/{key}/{item['id']}.json"
        scope.update(
            {
                key + "_variant": item["variant"],
                key + "_candidate": relative,
                key + "_result_sha256": item["source"]["result_sha256"],
                key + "_status": item["status"],
            }
        )
        # Only the pre-existing library definition can be resolved by the workbench.
        if key == "r702":
            (factor,) = [f for f in catalog.factors if f.factor_id == item["id"]]
            if factor.definition_fingerprint != item["construction"]["definition_fingerprint"]:
                raise ValueError("vol_regime_5_60 definition changed")
            members.append(
                store._normalise_member(
                    {
                        "factor_id": item["id"],
                        "factor_version": 1,
                        "definition_fingerprint": VOL_RESOLVER,
                        "direction": item["direction"],
                        "role": "diagnostic",
                        "research_only": True,
                        "membership_status": "watch",
                        "rationale": "R702 低向 0.05 仅为已试验权重，训练未入选。",
                        "evidence_refs": [
                            {
                                "kind": "source_result",
                                "path": item["source"]["result"],
                                "sha256": "sha256:" + item["source"]["result_sha256"],
                            }
                        ],
                    }
                )
            )
        _check_candidate(data / relative, item)
        entries[relative] = item
    if version is not None and (
        version.scope != scope or version.members != members or version.parent_version != 4
    ):
        raise ValueError("different research version")
    preview = parent.model_copy(update={"members": members})
    if (
        factor_set_to_scoring(preview, research_only=True).scoring
        != factor_set_to_scoring(parent, research_only=True).scoring
    ):
        raise ValueError("archive changes research scoring")
    existing = _check_archives(data, records, version, entries)
    if not write:
        return scope

    with FileLock(store.ledger.lock_path):
        for relative, item in entries.items():
            path = data / relative
            _check_candidate(path, item)
            if not path.exists():
                atomic_write_json(path, item)
            if not _side(path).exists():
                atomic_write_sidecar(path)
    if version is None:
        version = store.create_version(
            SET_ID,
            members,
            4,
            previous.EXPECTED_HEAD_SHA256,
            "归档 K7 历史试验。沿用 v4 研究评分与观察版本。",
            scope=scope,
        )
    version_path = store._version_path(SET_ID, VERSION)
    if version.version != VERSION or store.load_version(SET_ID, VERSION) != version:
        raise ValueError("different research version")
    if not _side(version_path).exists():
        atomic_write_sidecar(version_path)
    # create_version records the version hash. Only the archive records take evidence_refs.
    for relative, item in entries.items():
        if relative not in existing:
            payload = _archive(data, version, relative, item)
            store.ledger.append(ARCHIVE, payload=payload)
    if store.head(SET_ID) != head:
        raise RuntimeError("set head changed")
    return scope


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    print(json.dumps(register(write=parser.parse_args().write), ensure_ascii=False, indent=2))
