#!/usr/bin/env python3
"""Bind the immutable R661 invalidation amendment into the ResearchLedger."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.factor_research.ledger import ResearchLedger  # noqa: E402
from app.factor_research.locking import atomic_write_json  # noqa: E402

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
OUTPUT = RESEARCH / "r661_ledger_supersession_amendment_2026-12-10.json"
ORIGINAL_ID = "R661"
REPLACEMENT_ID = "R661A"
OPERATION = "r661_invalidation_supersedes_record"

PATHS: dict[str, dict[str, Path]] = {
    ORIGINAL_ID: {
        "runner": ROOT / "scripts" / "research_r661_full_library_incremental_screen.py",
        "prereg": RESEARCH / "r661_full_library_incremental_screen_preregistration.json",
        "result": RESEARCH / "r661_full_library_incremental_screen_result.json",
        "markdown": RESEARCH / "r661_full_library_incremental_screen_result.md",
    },
    REPLACEMENT_ID: {
        "runner": ROOT / "scripts" / "research_r661a_full_library_incremental_screen.py",
        "prereg": RESEARCH / "r661a_full_library_incremental_screen_preregistration.json",
        "result": RESEARCH / "r661a_full_library_incremental_screen_result.json",
        "markdown": RESEARCH / "r661a_full_library_incremental_screen_result.md",
    },
}
INVALIDATION_AMENDMENT = RESEARCH / "r661_invalidation_amendment_2026-12-10.json"

DEFECTS = [
    "limit_up_count_20d and limit_up_count_60d were incorrectly marked not_computable.",
    "coverage_limited was overwritten by later candidate/redundancy/state labelling.",
    "inventory_turnover_improvement_yoy was a statistical_pass prior component, not a new axis.",
    "five-day forward labels lacked label_end purge at train/validation and validation/recent boundaries.",
    "state_candidate used validation/recent posthoc without making its unvalidated status explicit.",
]


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_sidecar(path: Path) -> str:
    side = path.with_name(path.name + ".sha256")
    if not side.is_file():
        raise FileNotFoundError(side)
    actual = digest(path)
    if side.read_text(encoding="ascii").split()[0] != actual:
        raise RuntimeError(f"sidecar mismatch: {path}")
    return actual


def record_by_research_id(records: list[Any], research_id: str) -> Any:
    matches = [
        record
        for record in records
        if (record.input_fingerprints or {}).get("research_id") == research_id
        and record.operation.endswith("_published")
    ]
    if len(matches) != 1:
        raise RuntimeError(
            f"expected one published ledger record for {research_id}, got {len(matches)}"
        )
    return matches[0]


def build_amendment(original: Any, replacement: Any) -> dict[str, Any]:
    hashes = {
        research_id: {kind: digest(path) for kind, path in paths.items()}
        for research_id, paths in PATHS.items()
    }
    return {
        "schema_version": 1,
        "amendment_id": "r661_ledger_supersession_amendment_2026-12-10",
        "kind": "research_result_supersession",
        "generated_at": datetime.now(UTC).isoformat(),
        "original": {
            "research_id": ORIGINAL_ID,
            "ledger_record_id": original.record_id,
            "ledger_record_hash": original.record_hash,
            "usable_for_r662": False,
            "hashes": hashes[ORIGINAL_ID],
            "invalidation_amendment_path": INVALIDATION_AMENDMENT.relative_to(
                ROOT
            ).as_posix(),
            "invalidation_amendment_sha256": digest(INVALIDATION_AMENDMENT),
        },
        "replacement": {
            "research_id": REPLACEMENT_ID,
            "ledger_record_id": replacement.record_id,
            "ledger_record_hash": replacement.record_hash,
            "usable_for_r662": True,
            "hashes": hashes[REPLACEMENT_ID],
        },
        "scope": "r662_incremental_candidate_selection",
        "defects": DEFECTS,
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()

    for paths in PATHS.values():
        for kind, path in paths.items():
            if kind != "runner":
                verify_sidecar(path)
    verify_sidecar(INVALIDATION_AMENDMENT)

    ledger = ResearchLedger(DATA)
    records = ledger.records()
    original = record_by_research_id(records, ORIGINAL_ID)
    replacement = record_by_research_id(records, REPLACEMENT_ID)
    existing = [
        record
        for record in records
        if record.operation == OPERATION
        and record.supersedes_record_id == original.record_id
    ]
    if existing:
        if len(existing) != 1:
            raise RuntimeError("duplicate R661 supersession ledger records")
        print(
            json.dumps(
                {
                    "status": "already_bound",
                    "ledger_record_id": existing[0].record_id,
                    "supersedes_record_id": original.record_id,
                }
            )
        )
        return 0
    if not args.publish:
        print(
            json.dumps(
                {
                    "status": "preflight_pass",
                    "original_record_id": original.record_id,
                    "replacement_record_id": replacement.record_id,
                    "amendment_target": OUTPUT.relative_to(ROOT).as_posix(),
                }
            )
        )
        return 0
    if OUTPUT.exists():
        raise FileExistsError(f"R661 supersession amendment already exists: {OUTPUT}")

    amendment = build_amendment(original, replacement)
    atomic_write_json(OUTPUT, amendment)
    OUTPUT.with_name(OUTPUT.name + ".sha256").write_text(
        f"{digest(OUTPUT)}  {OUTPUT.name}\n", encoding="ascii"
    )
    amendment_hash = digest(OUTPUT)
    record = ledger.append(
        OPERATION,
        payload={
            "verdict": "invalidated_for_r662_use",
            "reason": (
                "R661 is invalidated for R662 incremental-axis use; R661A is the "
                "corrected replacement. Historical R661 bytes remain immutable."
            ),
            "supersedes_record_id": original.record_id,
            "evidence_refs": [
                {
                    "kind": "research_supersession_amendment",
                    "path": OUTPUT.relative_to(DATA).as_posix(),
                },
                {
                    "kind": "research_evidence",
                    "path": PATHS[REPLACEMENT_ID]["result"].relative_to(DATA).as_posix(),
                },
                {
                    "kind": "research_evidence",
                    "path": PATHS[REPLACEMENT_ID]["markdown"].relative_to(DATA).as_posix(),
                },
            ],
            "input_fingerprints": {
                "research_id": ORIGINAL_ID,
                "replacement_research_id": REPLACEMENT_ID,
                "original_record_id": original.record_id,
                "original_record_hash": original.record_hash,
                "replacement_record_id": replacement.record_id,
                "replacement_record_hash": replacement.record_hash,
                "amendment_sha256": amendment_hash,
                "r661_preregistration_sha256": digest(PATHS[ORIGINAL_ID]["prereg"]),
                "r661_result_sha256": digest(PATHS[ORIGINAL_ID]["result"]),
                "r661_markdown_sha256": digest(PATHS[ORIGINAL_ID]["markdown"]),
                "r661a_preregistration_sha256": digest(PATHS[REPLACEMENT_ID]["prereg"]),
                "r661a_result_sha256": digest(PATHS[REPLACEMENT_ID]["result"]),
                "r661a_markdown_sha256": digest(PATHS[REPLACEMENT_ID]["markdown"]),
            },
            "metrics": {
                "scope": "r662_incremental_candidate_selection",
                "original_usable_for_r662": False,
                "replacement_usable_for_r662": True,
                "defect_count": len(DEFECTS),
            },
            "negative_knowledge": (
                "The original R661 admitted_for_research record must not supply R662 "
                "candidates; use R661A only."
            ),
        },
    )
    print(
        json.dumps(
            {
                "status": "bound",
                "amendment": OUTPUT.relative_to(ROOT).as_posix(),
                "amendment_sha256": amendment_hash,
                "ledger_record_id": record.record_id,
                "supersedes_record_id": original.record_id,
                "replacement_record_id": replacement.record_id,
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
