#!/usr/bin/env python3
"""Publish a label-only amendment for R661A prior-component provenance."""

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
RESULT = RESEARCH / "r661a_full_library_incremental_screen_result.json"
MARKDOWN = RESEARCH / "r661a_full_library_incremental_screen_result.md"
MANIFEST = DATA / "factor_research" / "catalog" / "library_manifest_2026-12-03_v2.json"
OUTPUT = RESEARCH / "r661a_prior_component_label_amendment_2026-12-10.json"
OPERATION = "r661a_prior_component_label_amendment_published"
RESEARCH_ID = "R661A"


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


def build_overlay() -> dict[str, Any]:
    result = json.loads(RESULT.read_text(encoding="utf-8"))
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    records = {row["factor_id"]: row for row in manifest["records"]}
    rows: list[dict[str, Any]] = []
    for factor_id, row in sorted(result["metrics"]["factors"].items()):
        if row.get("disposition") != "already_tested_component":
            continue
        reason = str(row.get("disposition_reason") or "")
        if "statistical_pass" not in reason:
            continue
        prior = row.get("prior_research") or {}
        r632b = prior.get("r632b") or {}
        tier = r632b.get("tier")
        library_status = (records[factor_id].get("research") or {}).get(
            "incremental_status"
        )
        if tier in {"candidate_for_portfolio", "weak", "reject"}:
            source = f"R632B:{tier}"
        else:
            source = "baseline_or_core_component"
        rows.append(
            {
                "factor_id": factor_id,
                "original_reason": reason,
                "corrected_reason": f"prior_component:{source}",
                "prior_component_source": source,
                "r632b_tier": tier,
                "manifest_incremental_status": library_status,
                "candidate_eligible": False,
            }
        )
    return {
        "schema_version": 1,
        "amendment_id": "r661a_prior_component_label_amendment_2026-12-10",
        "research_id": RESEARCH_ID,
        "kind": "label_only_prior_component_provenance_amendment",
        "generated_at": datetime.now(UTC).isoformat(),
        "result_path": RESULT.relative_to(ROOT).as_posix(),
        "result_sha256": verify_sidecar(RESULT),
        "markdown_path": MARKDOWN.relative_to(ROOT).as_posix(),
        "markdown_sha256": verify_sidecar(MARKDOWN),
        "scope": "Correct disposition_reason provenance labels only; candidate order, statistics, dispositions, envelope conclusion and output policy are unchanged.",
        "rows": rows,
        "counts": {
            "rows": len(rows),
            "r632b_prior_components": sum(
                row["prior_component_source"].startswith("R632B:") for row in rows
            ),
            "baseline_or_core_components": sum(
                row["prior_component_source"] == "baseline_or_core_component"
                for row in rows
            ),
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
    existing = [row for row in records if row.operation == OPERATION]
    if existing:
        if len(existing) != 1:
            raise RuntimeError("duplicate R661A label amendment records")
        print(json.dumps({"status": "already_published", "ledger_record_id": existing[0].record_id}))
        return 0
    amendment = build_overlay()
    if amendment["counts"] != {
        "rows": 35,
        "r632b_prior_components": 25,
        "baseline_or_core_components": 10,
    }:
        raise RuntimeError(f"unexpected overlay counts: {amendment['counts']}")
    if not args.publish:
        print(json.dumps({"status": "preflight_pass", "counts": amendment["counts"]}))
        return 0
    if OUTPUT.exists():
        raise FileExistsError(f"R661A label amendment already exists: {OUTPUT}")
    atomic_write_json(OUTPUT, amendment)
    OUTPUT.with_name(OUTPUT.name + ".sha256").write_text(
        f"{digest(OUTPUT)}  {OUTPUT.name}\n", encoding="ascii"
    )
    record = ledger.append(
        OPERATION,
        payload={
            "verdict": "label_only_no_result_change",
            "reason": "Correct prior-component provenance labels for R661A without changing statistics, candidates or conclusions.",
            "evidence_refs": [
                {
                    "kind": "research_evidence",
                    "path": RESULT.relative_to(DATA).as_posix(),
                },
                {
                    "kind": "research_evidence_amendment",
                    "path": OUTPUT.relative_to(DATA).as_posix(),
                },
            ],
            "input_fingerprints": {
                "research_id": RESEARCH_ID,
                "result_sha256": digest(RESULT),
                "markdown_sha256": digest(MARKDOWN),
                "amendment_sha256": digest(OUTPUT),
            },
            "metrics": amendment["counts"],
            "negative_knowledge": (
                "Prior-component labels do not replace the original result bytes; "
                "consumers must overlay this amendment when displaying provenance."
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
