#!/usr/bin/env python3
"""Archive R708's static fallback experiment in research v12, preserving v4 scoring."""

import argparse
import importlib.util
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULT_SHA256 = "e03f7bde30a9372cfae839e538c5573914b75b14d6da88b70cb2cd84bbe6343a"
VERSION = 12
STUDY = "r708_margin_flow"
CANDIDATE = "factor_research/candidates/r708/r708_raw.json"


def _archive_module():
    # R706's history and archive checks resolve version constants on their own module.
    path = Path(__file__).with_name("register_r706_research_factor_set.py")
    spec = importlib.util.spec_from_file_location("_r708_archive", path)
    module = importlib.util.module_from_spec(spec)
    original = sys.path[:]
    try:
        sys.path.insert(0, str(path.parent))
        spec.loader.exec_module(module)
    finally:
        sys.path[:] = original
    module.FROZEN_VERSIONS[11] = "adb1c51f0f21aa904c2da9684704b0f1116b2a99944197e95e70cbeac01f87a5"
    module.VERSION = VERSION
    module.VERSION_FILE = f"factor_research/sets/{module.SET_ID}/versions/v{VERSION:04d}.json"
    return module


shared = _archive_module()
SET_ID = shared.SET_ID


def register(data=ROOT / "data", *, write=False):
    if not RESULT_SHA256 or not re.fullmatch("[0-9a-f]{64}", RESULT_SHA256):
        raise ValueError("R708 requires a frozen result SHA-256")
    catalog = shared.load_latest_catalog(data)
    previous = shared.previous
    if not catalog or catalog.snapshot_id != previous.CATALOG_SNAPSHOT_ID:
        raise ValueError("expected frozen v4 catalog")
    store = shared.FactorSetStore(data, catalog=catalog)
    head = store.head(SET_ID)
    parent = store.load_version(SET_ID, 4)
    if (
        store._head_token(head) != previous.EXPECTED_HEAD_SHA256
        or parent.content_sha256 != previous.V4_CONTENT_SHA256
        or store.stale_reasons(parent)
        or json.loads(shared._read_verified_sidecar(store._head_path(SET_ID))[1])
        != head.model_dump(mode="json")
    ):
        raise ValueError("unexpected watch head or stale v4")
    ledger = store.ledger
    for path in (
        ledger.path,
        ledger.schema_path,
        store.root / "catalog/latest.json",
        store.root / "catalog/snapshots" / (shared.hash_token(catalog.snapshot_id) + ".json"),
    ):
        shared._read_verified_sidecar(path)
    records = ledger.records()
    tip = json.loads(shared._read_verified_sidecar(ledger.head_path)[1])
    if tip["last_sequence"] != len(records) or tip["last_record_hash"] != records[-1].record_hash:
        raise ValueError("ledger head mismatch")
    version = shared._versions(store, records)
    item = shared._asset(data, STUDY, RESULT_SHA256, records)
    if (
        item["research_id"] != "R708"
        or item["id"] != "r708_raw"
        or item["variant"] != "static13_cq_margin_flow_low_w0p05"
        or item["direction"] != "low"
        or item["construction"]["candidate_weight"] != 0.05
    ):
        raise ValueError("unexpected R708 candidate")
    scope = {
        **parent.scope,
        "universe": "fixed_r661a_283",
        "historical_pit_claim": "false",
        "survivorship_bias": "acknowledged",
        "strategy_layer_rule": "R659A p10/c3, K7 static 13-factor fallback, EP off, cash-quality residual 0.25",
        "weight_semantics": "r708_raw low 0.05, missing values retain the control score",
        "r708_control": "static13_cq",
        "r708_candidate": CANDIDATE,
        "r708_variant": item["variant"],
        "r708_result_sha256": RESULT_SHA256,
        "r708_status": item["status"],
    }
    if version is not None and (
        version.parent_version != 4 or version.members != parent.members or version.scope != scope
    ):
        raise ValueError("different research version")
    candidate = data / CANDIDATE
    shared._check_candidate(candidate, item)
    archived = shared._check_archives(data, records, version, {CANDIDATE: item})
    if not write:
        return scope

    with shared.FileLock(ledger.lock_path):
        shared._check_candidate(candidate, item)
        if not candidate.exists():
            shared.atomic_write_json(candidate, item)
        if not shared._side(candidate).exists():
            shared.atomic_write_sidecar(candidate)
    if version is None:
        version = store.create_version(
            SET_ID,
            parent.members,
            4,
            previous.EXPECTED_HEAD_SHA256,
            "归档 R708 静态回退对照的低向融资买入试验，沿用 v4 成员和观察版本。",
            scope=scope,
        )
    if version.version != VERSION or store.load_version(SET_ID, VERSION) != version:
        raise ValueError("different research version")
    version_path = data / shared.VERSION_FILE
    if not shared._side(version_path).exists():
        shared.atomic_write_sidecar(version_path)
    if not archived:
        ledger.append(shared.ARCHIVE, payload=shared._archive(data, version, CANDIDATE, item))
    if store.head(SET_ID) != head:
        raise RuntimeError("set head changed")
    return scope


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    print(json.dumps(register(write=parser.parse_args().write), ensure_ascii=False, indent=2))
