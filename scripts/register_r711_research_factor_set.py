#!/usr/bin/env python3
"""Archive published candidates in the existing research set without changing v4 scoring."""

import argparse
import json
import re
from pathlib import Path

import register_r708_research_factor_set as r708

ROOT = Path(__file__).resolve().parents[1]
SET_ID = r708.SET_ID
FROZEN = {
    14: "d81c75d5c0ebf438b90b524aaeaadb0f29879482a55718d68388cfe7fe625179",
    13: "aabfa0991281734e811f752b2a0180f5e95c379c29a05b388056d0bf3f2bd6fd",
    12: "1ea81f036602139c59504805742a4df5ede5d4a2ca0cec459009bdc04c89ea8c",
}
BATCHES = {
    "r691_r694": (
        15,
        {
            "r691_peer_amount_resilience": "855d6369d7f8d42c5eb57132bbba2ad547be95816f008c3bee0216ec725a7b97",
            "r694_peer_rally_participation": "4f8ec51efdb9702012a6e0787472e024dd3a8e92ca79f6e3a6708f43619f896f",
        },
    ),
    "r712": (
        14,
        {
            "r712_analyst_retention": "9f4c925d439ad05ffabeca9dc4bea518121807c9697d9a2a405636a143498974"
        },
    ),
    "r711": (
        13,
        {
            "r711_holder_retention": "fa8aee784be252bd96b7145858d5906b63cf2da4714c21482eafb8da6e41e249"
        },
    ),
}


def register(data=ROOT / "data", *, batch, write=False):
    target, studies = BATCHES[batch]
    if not all(
        re.fullmatch("[0-9a-f]{64}", digest or "") for digest in studies.values()
    ):
        raise ValueError("expected frozen result SHA-256")
    shared = r708._archive_module()
    shared.FROZEN_VERSIONS.update({v: FROZEN[v] for v in range(12, target)})
    shared.VERSION = target
    shared.VERSION_FILE = f"factor_research/sets/{SET_ID}/versions/v{target:04d}.json"
    previous = shared.previous
    catalog = shared.load_latest_catalog(data)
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
        store.root
        / "catalog/snapshots"
        / (shared.hash_token(catalog.snapshot_id) + ".json"),
    ):
        shared._read_verified_sidecar(path)
    records = ledger.records()
    tip = json.loads(shared._read_verified_sidecar(ledger.head_path)[1])
    if (
        tip["last_sequence"] != len(records)
        or tip["last_record_hash"] != records[-1].record_hash
    ):
        raise ValueError("ledger head mismatch")
    version = shared._versions(store, records)
    scope = {
        **parent.scope,
        "universe": "fixed_r661a_283",
        "historical_pit_claim": "false",
        "survivorship_bias": "acknowledged",
        "strategy_layer_rule": "R659A p10/c3, K7 static 13-factor fallback, EP off, cash-quality residual 0.25, corrected opening capacity",
    }
    if batch == "r691_r694":
        scope["strategy_layer_rule"] = (
            "R659A p10/c3, equal K7, original historical execution"
        )
    entries = {}
    trials = []
    for name, digest in studies.items():
        key = name.partition("_")[0]
        item = shared._asset(data, name, digest, records)
        if item["research_id"] != key.upper() or item["id"] != key + "_raw":
            raise ValueError(f"unexpected {key} candidate")
        relative = f"factor_research/candidates/{key}/{item['id']}.json"
        shared._check_candidate(data / relative, item)
        entries[relative] = item
        plan = json.loads(
            shared._read_verified_sidecar(data / item["source"]["preregistration"])[1]
        )
        control = plan["parameters"]["control_variant"]
        if batch != "r691_r694" and control != "static13_cq":
            raise ValueError(f"unexpected {key} control")
        trials.append(
            f"{item['id']} {item['direction']} {item['construction']['candidate_weight']}"
        )
        scope.update(
            {
                key + "_control": control,
                key + "_candidate": relative,
                key + "_variant": item["variant"],
                key + "_result_sha256": digest,
                key + "_status": item["status"],
            }
        )
    scope["weight_semantics"] = (
        ", ".join(trials) + ", separate trials, missing values retain the control score"
    )
    if version is not None and (
        version.parent_version != 4
        or version.members != parent.members
        or version.scope != scope
    ):
        raise ValueError("different research version")
    archived = shared._check_archives(data, records, version, entries)
    if not write:
        return scope
    with shared.FileLock(ledger.lock_path):
        for relative, item in entries.items():
            path = data / relative
            shared._check_candidate(path, item)
            if not path.exists():
                shared.atomic_write_json(path, item)
            if not shared._side(path).exists():
                shared.atomic_write_sidecar(path)
    if version is None:
        version = store.create_version(
            SET_ID,
            parent.members,
            4,
            previous.EXPECTED_HEAD_SHA256,
            f"归档 {batch} 原始历史试验，沿用 v4 成员和观察版本。",
            scope=scope,
        )
    if version.version != target or store.load_version(SET_ID, target) != version:
        raise ValueError("different research version")
    path = data / shared.VERSION_FILE
    if not shared._side(path).exists():
        shared.atomic_write_sidecar(path)
    for relative, item in entries.items():
        if relative not in archived:
            ledger.append(
                shared.ARCHIVE, payload=shared._archive(data, version, relative, item)
            )
    if store.head(SET_ID) != head:
        raise RuntimeError("set head changed")
    return scope


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", choices=BATCHES, required=True)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    print(
        json.dumps(
            register(batch=args.batch, write=args.write), ensure_ascii=False, indent=2
        )
    )
