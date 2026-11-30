#!/usr/bin/env python3
"""Run a batch data audit against an extension table or local factor panel."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import polars as pl

from app.factor_research.audit import AuditService
from app.factor_research.fingerprints import hash_token
from app.factor_research.ledger import ResearchLedger
from app.factor_research.locking import atomic_write_json, atomic_write_text
from app.factor_research.policies import load_policy

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--panel", type=Path, help="parquet or csv panel with date/symbol columns")
    source.add_argument("--ext-data", help="extension config id; scans data/ext_data/<id>/timeseries partitions")
    parser.add_argument("--factor", action="append", dest="factors", help="factor id; repeatable")
    parser.add_argument("--factor-prefix", default=None, help="factor id prefix for versioned ext data")
    parser.add_argument("--timeseries-dir", default=None, help="relative versioned timeseries directory")
    parser.add_argument("--policy", default="default_v1")
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument(
        "--latest-summary",
        type=Path,
        default=None,
        help="publish a derived latest-summary pointer for this audit",
    )
    args = parser.parse_args()
    if args.panel is not None and not args.factors:
        parser.error("--factor is required with --panel")

    service = AuditService(DATA, load_policy(DATA, args.policy))
    if args.ext_data:
        result = service.audit_ext_data(
            args.ext_data,
            args.factors,
            factor_prefix=args.factor_prefix,
            timeseries_path=args.timeseries_dir,
        )
    else:
        if args.panel.suffix.lower() == ".csv":
            panel = pl.read_csv(args.panel, try_parse_dates=True)
        else:
            panel = pl.read_parquet(args.panel)
        result = service.audit_panel(
            panel,
            args.factors,
            input_fingerprints={"panel": str(args.panel)},
        )
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(result.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    if args.latest_summary:
        audit_root = DATA / "factor_research" / "audits" / hash_token(result.audit_id)
        manifest = json.loads((audit_root / "manifest.json").read_text(encoding="utf-8"))
        metrics = json.loads((audit_root / "metrics.json").read_text(encoding="utf-8"))
        summary = {
            "schema_version": 1,
            **manifest,
            "factors": metrics["factors"],
        }
        atomic_write_json(args.latest_summary, summary)
        raw = args.latest_summary.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        atomic_write_text(
            args.latest_summary.with_name(args.latest_summary.name + ".sha256"),
            f"{digest}  {args.latest_summary.name}\n",
        )
        ResearchLedger(DATA).append(
            "factor_audit_summary_published",
            payload={
                "evidence_refs": [
                    {
                        "path": args.latest_summary.relative_to(DATA).as_posix(),
                        "sha256": digest,
                    },
                    {
                        "path": (audit_root / "manifest.json").relative_to(DATA).as_posix(),
                        "sha256": hashlib.sha256(
                            (audit_root / "manifest.json").read_bytes()
                        ).hexdigest(),
                    },
                ],
                "input_fingerprints": {
                    "audit_id": result.audit_id,
                    "config_sha256": manifest["input_fingerprints"]["ext_data"][
                        "config_sha256"
                    ],
                    "timeseries_path": manifest["input_fingerprints"]["ext_data"][
                        "timeseries_path"
                    ],
                },
                "verdict": "audited",
                "reason": "Refresh latest extension audit pointer from immutable audit bundle.",
            },
        )
    counts: dict[str, int] = {}
    for finding in result.findings.values():
        key = str(finding["integrity"])
        counts[key] = counts.get(key, 0) + 1
    print(json.dumps({
        "audit_id": result.audit_id,
        "factor_count": len(result.factors),
        "integrity_counts": counts,
        "generated_at": result.generated_at,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
