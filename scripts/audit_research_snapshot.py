#!/usr/bin/env python3
"""Check local research inputs against the repository's frozen provenance, read only."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
RESEARCH = ROOT / "data/factor_research/research"
NOTICES = "research/r80_financial_notices"
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from app.factor_research.research_contract import (
    ResearchPreregistration,
    _read_verified_sidecar,
)


def preregistration(study: str) -> dict:
    matches = []
    for path in RESEARCH.glob(f"{study}_*_preregistration.json"):
        _, raw = _read_verified_sidecar(path)
        prereg = ResearchPreregistration.model_validate_json(raw)
        if prereg.research_id == study.upper():
            matches.append(json.loads(raw))
    if len(matches) != 1:
        raise ValueError(f"expected one {study} preregistration, found {len(matches)}")
    return matches[0]


def check_grid(rows: list[dict], variants: int) -> None:
    windows = {"f1|2x", "f2|2x", "f3|2x", "full|5x"} | {
        f"{window}|{cost}"
        for window in ("train", "validation", "full", "recent")
        for cost in ("2x", "3x")
    }
    labels = {row["key"].split("|", 1)[0] for row in rows}
    keys = {f"{variant}|{suffix}" for variant in labels for suffix in windows}
    if (
        len(labels) != variants
        or len(rows) != len(keys)
        or {row["key"] for row in rows} != keys
        or len({row["run_id"] for row in rows}) != len(rows)
    ):
        raise ValueError("incomplete or duplicate recovery grid")
    for row in rows:
        if row["manifest_path"] != f"backtest_runs/{row['run_id']}.json":
            raise ValueError(f"inconsistent manifest path: {row['key']}")
        evidence = row.get("formal_evidence")
        if evidence is not None and (
            any(row[k] != evidence[k] for k in ("run_id", "manifest_path", "manifest_sha256"))
            or evidence["persistence"] != "saved"
            or evidence["execution_timing"] != "passed"
            or evidence["lookahead"] != "passed"
        ):
            raise ValueError(f"manifest evidence mismatch: {row['key']}")


def frozen_files() -> dict[str, str]:
    files: dict[str, str] = {}

    def bind(name: str, digest: str) -> None:
        if (
            not re.fullmatch("[0-9a-f]{64}", digest)
            or Path(name).is_absolute()
            or ".." in Path(name).parts
            or files.setdefault(name, digest) != digest
        ):
            raise ValueError(f"invalid or conflicting input binding: {name}")

    for study, variants in (("r662r", 7), ("r673a", 2), ("r674a", 1), ("r675a", 1)):
        params = preregistration(study)["parameters"]
        recovery = params["recovery_binding"]
        groups = (
            [("manifest_records", "manifest_set_sha256")]
            if variants > 1
            else [
                ("candidate_manifest_records", "candidate_manifest_set_sha256"),
                ("control_manifest_records", "control_subset_sha256"),
            ]
        )
        for group, digest_key in groups:
            rows = recovery[group]
            check_grid(rows, variants)
            encoded = json.dumps(
                rows, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            ).encode()
            if hashlib.sha256(encoded).hexdigest() != recovery[digest_key]:
                raise ValueError(f"{study} {group} changed")
            if (
                group == "control_manifest_records"
                and rows != params["control_manifest_reuse"]["records"]
            ):
                raise ValueError(f"{study} control reuse mismatch")
            for row in rows:
                if group != "control_manifest_records" and not row.get("formal_evidence"):
                    raise ValueError(f"missing formal evidence for {row['key']}")
                bind(row["manifest_path"], row["manifest_sha256"])

    source = preregistration("r669")["parameters"]["source_artifacts"]
    if set(source) != {f"{v}|{w}|2x" for v in ("p10_c3", "p15_c3") for w in ("full", "validation")}:
        raise ValueError("R669 replay grid changed")
    for row in source.values():
        bind(row["manifest_path"], row["manifest_sha256"])
    for study in ("r790", "r793", "r800", "r801"):
        digest = preregistration(study)["input_hashes"]["r381_membership_sha256"]
        bind("research/r381_membership/daily_snapshots.parquet", digest)
    for study in ("r780", "r787"):
        inputs = preregistration(study)["input_hashes"]
        for table in ("income", "balance_sheet", "cash_flow", "metrics"):
            path = f"financials/{table}/part.parquet"
            bind(path, inputs[f"data/{path}"])
    return files


def audit(data_dir: Path) -> dict[str, Any]:
    files = frozen_files()
    missing = []
    drift = {}
    for name, expected in files.items():
        path = data_dir / name
        if not path.exists():
            missing.append(name)
            continue
        with path.open("rb") as stream:
            actual = hashlib.file_digest(stream, "sha256").hexdigest()
        if expected != actual:
            drift[name] = {"expected": expected, "actual": actual}
    notices = data_dir / NOTICES
    if not notices.exists():
        missing.append(NOTICES)
    else:
        from research_r779_e2a_pead import r80_tree_sha256

        expected = preregistration("r779")["input_hashes"]
        actual = {
            "r80_tree_sha256": r80_tree_sha256(notices),
            "r80_file_count": str(len(list(notices.glob("*.parquet")))),
        }
        if any(expected[k] != v for k, v in actual.items()):
            drift[NOTICES] = {"actual": actual, "expected": {k: expected[k] for k in actual}}
    return {
        "matched": len(files) + 1 - len(missing) - len(drift),
        "missing": sorted(missing),
        "drift": drift,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    report = audit(parser.parse_args(argv).data_dir)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return int(bool(report["missing"] or report["drift"]))


if __name__ == "__main__":
    raise SystemExit(main())
