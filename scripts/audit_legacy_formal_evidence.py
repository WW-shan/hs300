#!/usr/bin/env python3
"""Bind legacy project_formal results to their persisted backtest manifests.

The original result files predate the manifest-hash contract and remain
immutable. This amendment records the actual run manifest hash so future
readers can verify the run_id reference without rewriting history.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
OUTPUT = RESEARCH / "legacy_formal_manifest_binding_amendment_2026-12-03.json"

if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.factor_research.automation import bind_research_evidence  # noqa: E402
from app.factor_research.fingerprints import sha256_json  # noqa: E402
from app.factor_research.locking import atomic_write_json, atomic_write_sidecar  # noqa: E402


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"expected JSON object: {path}")
    return payload


def build_amendment(root: Path = ROOT) -> dict[str, Any]:
    research = root / "data" / "factor_research" / "research"
    rows: list[dict[str, Any]] = []
    for result_path in sorted(research.glob("*result*.json")):
        result = _load(result_path)
        if result.get("research_type") != "project_formal":
            continue
        evidence = result.get("formal_evidence") or {}
        run_id = evidence.get("run_id")
        if not isinstance(run_id, str) or not run_id:
            raise ValueError(f"project_formal result lacks formal_evidence.run_id: {result_path}")
        manifest = root / "data" / "backtest_runs" / f"{run_id}.json"
        if not manifest.is_file():
            raise FileNotFoundError(manifest)
        manifest_payload = _load(manifest)
        if manifest_payload.get("run_id") != run_id:
            raise ValueError(f"run_id mismatch in manifest: {manifest}")
        rows.append(
            {
                "result": result_path.relative_to(root).as_posix(),
                "result_sha256": _sha256(result_path),
                "research_id": result.get("research_id"),
                "schema_version": result.get("schema_version"),
                "run_id": run_id,
                "manifest_path": manifest.relative_to(root).as_posix(),
                "manifest_sha256": _sha256(manifest),
                "formal_evidence": evidence,
                "status": "legacy_manifest_bound",
                "note": (
                    "Original result remains immutable and exploratory. This amendment "
                    "binds its declared run_id to the actual persisted manifest hash; it "
                    "does not relabel the result as a schema_version=2 contract result."
                ),
            }
        )
    if not rows:
        raise ValueError("no legacy project_formal results found")
    return {
        "schema_version": 1,
        "generated_at": "2026-12-03",
        "scope": "legacy_project_formal_manifest_binding",
        "count": len(rows),
        "rows": rows,
        "notes": [
            "Historical result bytes are not modified.",
            "Every run_id and manifest hash is checked against data/backtest_runs at generation time.",
            "This amendment does not promote any result or create an active version.",
        ],
    }


def main() -> int:
    amendment = build_amendment(ROOT)
    if OUTPUT.exists():
        existing = _load(OUTPUT)
        if existing != amendment:
            raise FileExistsError(f"legacy formal amendment already exists: {OUTPUT}")
    else:
        atomic_write_json(OUTPUT, amendment)
        atomic_write_sidecar(OUTPUT)
    research_id = sha256_json(amendment)
    record, _created = bind_research_evidence(
        DATA,
        operation="legacy_formal_manifest_binding_published",
        evidence_paths=[OUTPUT],
        research_id=research_id,
        payload={
            "input_fingerprints": {
                "amendment_path": OUTPUT.relative_to(ROOT).as_posix(),
                "amendment_sha256": _sha256(OUTPUT),
            },
            "metrics": {"result_count": amendment["count"]},
            "verdict": "recorded_not_promoted",
        },
    )
    print(json.dumps({
        "research_id": research_id,
        "count": amendment["count"],
        "output": OUTPUT.relative_to(ROOT).as_posix(),
        "ledger_record_id": record.record_id,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
