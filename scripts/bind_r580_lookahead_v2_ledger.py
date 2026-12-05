#!/usr/bin/env python3
"""Bind the R580-LA2 look-ahead audit (v2) into the ResearchLedger.

R580-LA2 writes immutable JSON/Markdown evidence and supersedes R580-LA
(seq 214) because the v1 runner lacked the top-level literal contract
declarations required by ``scripts/audit_research_contract.py``.  This script
registers v2 through the public ``bind_research_evidence`` API; it never writes
ledger JSON by hand and is idempotent (a re-run reuses the exact binding).
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.factor_research.automation import bind_research_evidence  # noqa: E402
from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    validate_result_for_preregistration,
)

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"

STEM = "r580_lookahead_audit_ext_fields_2026-12-04_v2"
OPERATION = "r580_lookahead_audit_ext_fields_v2_published"
RESEARCH_ID = "R580-LA2"
SUPERSEDES_RECORD_ID = "lr_ada1d2ebc38da9711d6d4e4d"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _verified_sidecar_hash(path: Path) -> str:
    sidecar = path.with_name(path.name + ".sha256")
    parts = sidecar.read_text(encoding="ascii").split()
    if len(parts) != 2 or parts[1] != path.name:
        raise ValueError(f"malformed sidecar: {sidecar}")
    actual = _sha256(path)
    if parts[0] != actual:
        raise ValueError(f"sidecar hash mismatch: {sidecar}")
    return actual


def bind() -> dict[str, object]:
    prereg_path = RESEARCH / f"{STEM}_preregistration.json"
    result_path = RESEARCH / f"{STEM}_result.json"
    markdown_path = RESEARCH / f"{STEM}_result.md"

    prereg_hash = _verified_sidecar_hash(prereg_path)
    prereg = ResearchPreregistration.model_validate_json(prereg_path.read_bytes())
    result_hash = _verified_sidecar_hash(result_path)
    result = ResearchResultEnvelope.model_validate_json(result_path.read_bytes())
    markdown_hash = _verified_sidecar_hash(markdown_path)

    errors = validate_result_for_preregistration(
        prereg, result, preregistration_sha256=prereg_hash
    )
    if errors:
        raise RuntimeError(f"{STEM}: result/preregistration mismatch: {errors}")
    if prereg.research_id != RESEARCH_ID:
        raise RuntimeError(
            f"{STEM}: preregistration research_id {prereg.research_id!r} "
            f"!= expected {RESEARCH_ID!r}"
        )

    record, created = bind_research_evidence(
        DATA,
        operation=OPERATION,
        evidence_paths=[result_path, markdown_path],
        research_id=RESEARCH_ID,
        payload={
            "supersedes_record_id": SUPERSEDES_RECORD_ID,
            "verdict": result.conclusion,
            "reason": "; ".join(result.known_limits or []),
            "input_fingerprints": {
                "research_type": prereg.research_type,
                "preregistration_sha256": prereg_hash,
                "runner_sha256": prereg.runner_sha256,
                "result_sha256": result_hash,
                "markdown_sha256": markdown_hash,
                "attachments": {},
                "formal_evidence_manifest_sha256": (
                    (result.formal_evidence or {}).get("manifest_sha256")
                ),
            },
            "metrics": result.metrics,
        },
    )
    return {
        "stem": STEM,
        "sequence": record.sequence,
        "record_id": record.record_id,
        "operation": record.operation,
        "research_id": RESEARCH_ID,
        "supersedes_record_id": SUPERSEDES_RECORD_ID,
        "created": created,
        "record_hash": record.record_hash,
    }


def main() -> int:
    print(json.dumps({"binding": bind()}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
