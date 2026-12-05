#!/usr/bin/env python3
"""Bind the two deferred R579 research publications into the ResearchLedger.

Both runners intentionally wrote immutable JSON/Markdown evidence but deferred
ledger registration to the supervising agent.  This script performs that
registration through the public ``bind_research_evidence`` API; it never
writes ledger JSON by hand and is idempotent (a re-run reuses the exact
existing binding).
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

BINDINGS = (
    {
        "stem": "r579_survivorship_disclosure_2026-12-04",
        "operation": "r579_survivorship_disclosure_published",
        "research_id": "R579-SB",
    },
    {
        "stem": "r579_window_extension_probe_2026-12-04",
        "operation": "r579_window_extension_probe_published",
        "research_id": "R579-WX",
    },
)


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


def bind(spec: dict[str, str]) -> dict[str, object]:
    stem = spec["stem"]
    prereg_path = RESEARCH / f"{stem}_preregistration.json"
    result_path = RESEARCH / f"{stem}_result.json"
    markdown_path = RESEARCH / f"{stem}_result.md"

    prereg_hash = _verified_sidecar_hash(prereg_path)
    prereg = ResearchPreregistration.model_validate_json(prereg_path.read_bytes())
    result_hash = _verified_sidecar_hash(result_path)
    result = ResearchResultEnvelope.model_validate_json(result_path.read_bytes())
    markdown_hash = _verified_sidecar_hash(markdown_path)

    errors = validate_result_for_preregistration(
        prereg, result, preregistration_sha256=prereg_hash
    )
    if errors:
        raise RuntimeError(f"{stem}: result/preregistration mismatch: {errors}")
    if prereg.research_id != spec["research_id"]:
        raise RuntimeError(
            f"{stem}: preregistration research_id {prereg.research_id!r} "
            f"!= expected {spec['research_id']!r}"
        )

    record, created = bind_research_evidence(
        DATA,
        operation=spec["operation"],
        evidence_paths=[result_path, markdown_path],
        research_id=spec["research_id"],
        payload={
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
        "stem": stem,
        "sequence": record.sequence,
        "record_id": record.record_id,
        "operation": record.operation,
        "research_id": spec["research_id"],
        "created": created,
    }


def main() -> int:
    out = [bind(spec) for spec in BINDINGS]
    print(json.dumps({"bindings": out}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
