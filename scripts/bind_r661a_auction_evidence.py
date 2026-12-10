#!/usr/bin/env python3
"""Bind the R661A auction-scan not-computable evidence into the ResearchLedger."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.factor_research.ledger import ResearchLedger  # noqa: E402
from app.factor_research.locking import atomic_write_json  # noqa: E402

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
RESULT = RESEARCH / "r661a_full_library_incremental_screen_result.json"
PREREG = RESEARCH / "r661a_full_library_incremental_screen_preregistration.json"
AUCTION = DATA / "ext_data" / "ext_auction_scan"
OUTPUT = RESEARCH / "r661a_auction_not_computable_evidence_2026-12-10.json"
OPERATION = "r661a_auction_not_computable_evidence_published"
CUTOFF = date(2026, 11, 5)
FACTOR_IDS = [
    "ext_ext_auction_scan_auction_vol_ratio",
    "ext_ext_auction_scan_auction_volume",
    "ext_ext_auction_scan_auction_price",
    "ext_ext_auction_scan_open_gap_pct",
    "ext_ext_auction_scan_prev_close",
]


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_sidecar(path: Path) -> str:
    side = path.with_name(path.name + ".sha256")
    if not side.is_file():
        raise FileNotFoundError(side)
    value = digest(path)
    if side.read_text(encoding="ascii").split()[0] != value:
        raise RuntimeError(f"sidecar mismatch: {path}")
    return value


def tree_hash(root: Path) -> tuple[str, int]:
    paths = sorted(root.glob("date=*/part.parquet"))
    payload = "\n".join(
        f"{path.relative_to(root).as_posix()}:{digest(path)}" for path in paths
    ).encode()
    return hashlib.sha256(payload).hexdigest(), len(paths)


def build_evidence() -> dict[str, Any]:
    paths = sorted((AUCTION / "timeseries").glob("date=*/part.parquet"))
    dates = [date.fromisoformat(path.parent.name.removeprefix("date=")) for path in paths]
    if dates != [date(2026, 12, 3)]:
        raise RuntimeError(f"auction evidence changed: {dates}")
    config = AUCTION / "config.json"
    tree, count = tree_hash(AUCTION / "timeseries")
    result = json.loads(RESULT.read_text(encoding="utf-8"))
    rows = {
        factor_id: result["metrics"]["factors"][factor_id]
        for factor_id in FACTOR_IDS
    }
    if any(row["disposition"] != "not_computable" for row in rows.values()):
        raise RuntimeError("R661A auction factors are no longer not_computable")
    return {
        "schema_version": 1,
        "amendment_id": "r661a_auction_not_computable_evidence_2026-12-10",
        "research_id": "R661A",
        "kind": "not_computable_input_binding",
        "generated_at": datetime.now(UTC).isoformat(),
        "result_path": RESULT.relative_to(ROOT).as_posix(),
        "result_sha256": verify_sidecar(RESULT),
        "preregistration_path": PREREG.relative_to(ROOT).as_posix(),
        "preregistration_sha256": verify_sidecar(PREREG),
        "research_cutoff": CUTOFF.isoformat(),
        "auction_config_path": config.relative_to(ROOT).as_posix(),
        "auction_config_sha256": digest(config),
        "auction_timeseries_tree_sha256": tree,
        "auction_partition_count": count,
        "auction_partition_dates": [day.isoformat() for day in dates],
        "auction_partition_sha256": digest(paths[0]),
        "reason": "only_post_cutoff_partition_no_historical_prefix",
        "factor_ids": FACTOR_IDS,
        "factor_reasons": {
            factor_id: rows[factor_id]["disposition_reason"] for factor_id in FACTOR_IDS
        },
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
    ledger = ResearchLedger(DATA)
    records = ledger.records()
    existing = [record for record in records if record.operation == OPERATION]
    if existing:
        if len(existing) != 1:
            raise RuntimeError("duplicate R661A auction evidence records")
        print(json.dumps({"status": "already_published", "ledger_record_id": existing[0].record_id}))
        return 0
    evidence = build_evidence()
    if not args.publish:
        print(json.dumps({"status": "preflight_pass", **evidence}, ensure_ascii=False))
        return 0
    if OUTPUT.exists():
        raise FileExistsError(f"R661A auction evidence amendment already exists: {OUTPUT}")
    atomic_write_json(OUTPUT, evidence)
    OUTPUT.with_name(OUTPUT.name + ".sha256").write_text(
        f"{digest(OUTPUT)}  {OUTPUT.name}\n", encoding="ascii"
    )
    record = ledger.append(
        OPERATION,
        payload={
            "verdict": "input_binding_only_no_result_change",
            "reason": "Bind the auction-scan source state used for R661A not_computable dispositions.",
            "evidence_refs": [
                {"kind": "research_evidence", "path": RESULT.relative_to(DATA).as_posix()},
                {"kind": "research_evidence_amendment", "path": OUTPUT.relative_to(DATA).as_posix()},
            ],
            "input_fingerprints": {
                "research_id": "R661A",
                "result_sha256": evidence["result_sha256"],
                "preregistration_sha256": evidence["preregistration_sha256"],
                "auction_config_sha256": evidence["auction_config_sha256"],
                "auction_timeseries_tree_sha256": evidence["auction_timeseries_tree_sha256"],
                "auction_partition_sha256": evidence["auction_partition_sha256"],
                "amendment_sha256": digest(OUTPUT),
            },
            "metrics": {
                "not_computable_factor_count": len(FACTOR_IDS),
                "auction_partition_count": evidence["auction_partition_count"],
                "latest_partition_after_cutoff": evidence["auction_partition_dates"][-1],
            },
            "negative_knowledge": (
                "No historical auction prefix exists on or before 2026-11-05; "
                "these factors cannot be admitted as statistical candidates yet."
            ),
        },
    )
    print(
        json.dumps(
            {
                "status": "published",
                "amendment": OUTPUT.relative_to(ROOT).as_posix(),
                "amendment_sha256": digest(OUTPUT),
                "ledger_record_id": record.record_id,
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
