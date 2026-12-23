#!/usr/bin/env python3
"""Audit that research-ledger fingerprints still match the bytes on disk.

This is read-only gate #4.  ``scripts/audit_research_contract.py`` verifies the
runner / preregistration / result triple and the ``*.sha256`` sidecars, but it
never compares a ledger record's recorded hashes against the current bytes on
disk.  Two ledger records (seq 200 and seq 202) were silently rewritten during
the 2026-12-04 session and all three existing audits plus the research test
suite stayed green.  This gate closes that blind spot.

Naming matters: the file is deliberately **not** named ``research_*.py`` so the
runner audits (``scripts/audit_research_contract.py`` runner_paths() and
``scripts/audit_research_conformance.py`` glob("research_*.py")) do not treat
it as a research runner that must ship a preregistration.

Exit code
---------
``0`` when every failure is either
  * superseded by a later ledger record (``supersedes_record_id`` points at it),
  * or listed in the dated ``KNOWN_HISTORICAL_GAPS`` table below with a reason;
``1`` when any stale / missing / drifted record is unresolved.

Usage
-----
    backend/.venv/bin/python scripts/audit_research_ledger_evidence.py --check
    backend/.venv/bin/python scripts/audit_research_ledger_evidence.py --strict
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections.abc import Iterable
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
SCRIPTS = ROOT / "scripts"
PREREG_ROOTS = (
    RESEARCH,
    DATA / "strategies" / "ai" / ".iterations" / "ai_hs300_multi_factor_rank" / "evidence",
    DATA / "research",
)

if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.factor_research.ledger import ResearchLedger
from audit_research_contract import (
    PYTHON311_RUNNER_COMPATIBILITY_ATTESTATION,
    _load_python311_runner_compatibility_attestation,
)

# --------------------------------------------------------------------------- #
# Dated, explicit exemptions.  Keep this table small and never key by sequence
# alone: the record id is the immutable identity, the sequence is only a hint.
# --------------------------------------------------------------------------- #
KNOWN_HISTORICAL_GAPS: dict[str, dict[str, Any]] = {
    # seq 264 -- r620a_regime_conditional_attribution_published (R620A)
    # R620A published a rejected result, then its runner was superseded by the
    # R620B..R620E correction chain (see
    # r620a_attempt1_failed_after_result_publication.json).  The abandoned
    # R620A/B/C/D runner drafts were removed from scripts/ during workspace
    # cleanup; the authoritative chain is R620E (seq 265) -> R620-T53B (seq 266).
    # Every R620A evidence fingerprint still matches on disk; only the
    # auxiliary runner link is broken, exactly like seq 133 and seq 219.
    "lr_b26b502bea480b5e32af37fd": {
        "sequence": 264,
        "kind": "runner_drift",
        "matches_statuses": {"auxiliary_drift"},
        "reason": (
            "R620A runner superseded by the R620E/T53B correction chain "
            "(seq 265/266) and the abandoned draft was removed; R620A evidence "
            "bytes still match every recorded fingerprint"
        ),
    },
    # seq 219 -- r583_financial_turnover_screen_published (R583)
    # The runner was evolved in place for the R583A windowed rerun (seq 220).
    # The R583 evidence bytes still match every recorded evidence fingerprint;
    # only the auxiliary runner link is broken, exactly like seq 133.
    "lr_da7a8af455402f0872004615": {
        "sequence": 219,
        "kind": "auxiliary_drift",
        "matches_statuses": {"auxiliary_drift"},
        "reason": (
            "runner evolved in place for R583A (seq 220); R583 evidence bytes "
            "still match every recorded fingerprint"
        ),
    },
    # seq 62 -- factor_research_automation_published
    # The automation run directory was purged before this audit existed; both
    # referenced artefacts and every recorded hash are unrecoverable.  The
    # record predates the current append-only convention and no successor
    # record supersedes it.  Verified as a pre-existing HEAD state on
    # 2026-12-04 (the record is present in git show HEAD:...records.jsonl).
    "lr_c878082a98a8b18007f80814": {
        "sequence": 62,
        "kind": "missing_evidence",
        "matches_statuses": {"missing"},
        "reason": (
            "automation run artefacts were purged before the audit existed; "
            "no recoverable bytes and no successor record"
        ),
    },
    # seq 133 -- stable7_minimum_5d_rerun_published (R547-STABLE7-5D-A3)
    # The runner was evolved in place for the A4 rerun (seq 142).  The A3
    # runner digest is no longer recoverable from disk, but the A3 evidence
    # bytes still match every recorded evidence fingerprint.  Only the
    # auxiliary runner link is broken.
    "lr_9046ffe4be410ff46df99723": {
        "sequence": 133,
        "kind": "runner_drift",
        "matches_statuses": {"auxiliary_drift"},
        "reason": (
            "runner evolved in place for the A4 rerun (seq 142); "
            "A3 runner bytes are not recoverable, evidence bytes still match"
        ),
    },
}

EVIDENCE_SUFFIXES = (".json", ".md", ".csv")

# Only the R560F parquet is gitignored. CI can still verify its named checksum.
CI_SIDECAR_ONLY = (
    "lr_50b7e6d326126c3a56ed4572",
    "factor_research/research/r560f_event_drift_confirmation_event_rows.parquet",
)

ATTESTED_RUNNER_RESEARCH_IDS = {
    "scripts/research_r629_coverage_irreparability_and_status.py": "R629",
    "scripts/research_r629b_coverage_irreparability_and_status.py": "R629B",
    "scripts/research_r629c_coverage_irreparability_and_status.py": "R629C",
}


def _normalize_digest(value: Any) -> str:
    """Return a bare lowercase hex digest, tolerating a ``sha256:`` prefix."""
    if not isinstance(value, str):
        raise ValueError(f"digest is not a string: {value!r}")
    text = value.strip()
    text = text.removeprefix("sha256:")
    if len(text) != 64 or any(ch not in "0123456789abcdefABCDEF" for ch in text):
        raise ValueError(f"not a sha256 hex digest: {value!r}")
    return text.lower()


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _iter_files(root: Path, pattern: str) -> Iterable[Path]:
    if not root.is_dir():
        return ()
    return sorted(p for p in root.rglob(pattern) if p.is_file())


def _build_digest_index(
    paths: Iterable[Path],
    *,
    root: Path = ROOT,
    canonical_data_prefix: bool = False,
) -> dict[str, list[str]]:
    index: dict[str, list[str]] = {}
    for path in paths:
        try:
            digest = _file_sha256(path)
        except OSError:
            continue
        relative = path.relative_to(root).as_posix()
        if canonical_data_prefix and not relative.startswith("data/"):
            relative = f"data/{relative}"
        index.setdefault(digest, []).append(relative)
    return index


def _build_attested_runner_index(root: Path = ROOT) -> dict[str, dict[str, str]]:
    """Index only exact previous runner digests in the verified compatibility record."""
    try:
        bindings = _load_python311_runner_compatibility_attestation(root)
    except (OSError, UnicodeDecodeError, ValueError):
        return {}
    return {
        historical_sha: {
            "runner": runner,
            "research_id": ATTESTED_RUNNER_RESEARCH_IDS[runner],
            "current_sha256": current_sha,
            "attestation": PYTHON311_RUNNER_COMPATIBILITY_ATTESTATION,
        }
        for runner, (historical_sha, current_sha) in bindings.items()
    }


def _resolve_evidence_path(raw: str, data_dir: Path = DATA) -> Path | None:
    """Resolve a ledger-relative path under ``data/`` and refuse escapes."""
    try:
        candidate = (data_dir / raw).resolve()
        candidate.relative_to(data_dir.resolve())
    except (OSError, RuntimeError, ValueError):
        return None
    return candidate


def _check_sidecar(path: Path, data_dir: Path = DATA, *, expected: str | None = None) -> dict[str, Any]:
    sidecar = path.with_name(path.name + ".sha256")
    if _resolve_evidence_path(str(sidecar), data_dir) is None:
        return {"status": "invalid", "path": sidecar.relative_to(data_dir).as_posix()}
    if not sidecar.is_file():
        return {"status": "missing", "path": sidecar.relative_to(data_dir).as_posix()}
    try:
        expected = expected or _file_sha256(path)
        recorded = sidecar.read_text(encoding="ascii").split()
    except (OSError, UnicodeDecodeError):
        return {"status": "unreadable", "path": sidecar.relative_to(data_dir).as_posix()}
    status = "match" if recorded == [expected, path.name] else "stale"
    return {"status": status, "path": sidecar.relative_to(data_dir).as_posix()}


def _pick_ref_by_suffix(refs: list[dict[str, Any]], suffix: str) -> str | None:
    for ref in refs:
        path = str(ref.get("path") or "")
        if path.endswith(suffix):
            return path
    return None


def _check_fingerprint(path_text: str, recorded: Any, data_dir: Path = DATA) -> dict[str, Any]:
    """Compare one ``{path, sha256}`` fingerprint against the bytes on disk."""
    try:
        expected = _normalize_digest(recorded)
    except ValueError as exc:
        return {"path": path_text, "status": "invalid", "reason": str(exc)}
    resolved = _resolve_evidence_path(path_text, data_dir)
    if resolved is None:
        return {"path": path_text, "status": "invalid", "reason": "path escapes data/"}
    if not resolved.is_file():
        return {"path": path_text, "status": "missing"}
    try:
        actual = _file_sha256(resolved)
    except OSError as exc:
        return {"path": path_text, "status": "unverifiable", "reason": str(exc)}
    if actual == expected:
        return {"path": path_text, "status": "match", "sha256": actual}
    return {
        "path": path_text,
        "status": "stale",
        "recorded_sha256": expected,
        "current_sha256": actual,
    }


def audit_record(
    record: Any,
    *,
    runner_index: dict[str, list[str]],
    prereg_index: dict[str, list[str]],
    superseded_ids: set[str],
    data_dir: Path = DATA,
    tracked_only: bool = False,
    attested_runner_index: dict[str, dict[str, str]] | None = None,
) -> dict[str, Any]:
    payload = record.model_dump(mode="json")
    seq = int(payload["sequence"])
    record_id = str(payload["record_id"])
    fingerprints = payload.get("input_fingerprints") or {}
    refs = payload.get("evidence_refs") or []
    ref_paths = [str(ref.get("path")) for ref in refs if ref.get("path")]
    hard_failures = [
        f"{path_text}:path_escapes_data_dir"
        for path_text in ref_paths
        if _resolve_evidence_path(path_text, data_dir) is None
    ]

    for ref in refs:
        if "sha256" in ref:
            try:
                _normalize_digest(ref["sha256"])
            except ValueError as exc:
                hard_failures.append(f"{ref.get('path')}:sha256:{exc}")

    evidence: list[dict[str, Any]] = []
    evidence_failures: list[str] = []
    pairs: list[tuple[str, Any]] = []
    entries = fingerprints.get("evidence_sha256", [])
    if not isinstance(entries, list):
        hard_failures.append("evidence_sha256:expected_list")
    elif entries:
        for index, item in enumerate(entries):
            raw = item.get("path") if isinstance(item, dict) else None
            if not isinstance(raw, str) or not raw.strip():
                hard_failures.append(f"evidence_sha256[{index}]:invalid_path")
                continue
            pairs.append((raw, item.get("sha256")))
    elif ref_paths:
        # Legacy records only bind hashes when they were explicitly recorded.
        json_ref = _pick_ref_by_suffix(refs, "_result.json") or ref_paths[0]
        md_ref = _pick_ref_by_suffix(refs, ".md")
        if "output_sha256" in fingerprints:
            pairs.append((json_ref, fingerprints["output_sha256"]))
        if "markdown_sha256" in fingerprints and md_ref:
            pairs.append((md_ref, fingerprints["markdown_sha256"]))
        if not pairs:
            evidence.append({"status": "unverifiable", "reason": "legacy record without any fingerprint"})

    for path_text, recorded in pairs:
        outcome = _check_fingerprint(path_text, recorded, data_dir)
        resolved = _resolve_evidence_path(path_text, data_dir)
        if outcome["status"] == "invalid":
            hard_failures.append(f"{path_text}:{outcome['reason']}")
        elif resolved is not None and outcome["status"] in {"match", "stale"}:
            actual = outcome.get("sha256") or outcome["current_sha256"]
            outcome["sidecar"] = _check_sidecar(resolved, data_dir, expected=actual)
        elif (
            tracked_only and (record_id, path_text) == CI_SIDECAR_ONLY
            and outcome["status"] == "missing" and resolved == data_dir / path_text
        ):
            outcome["sidecar"] = _check_sidecar(resolved, data_dir, expected=_normalize_digest(recorded))
            if outcome["sidecar"]["status"] == "match":
                outcome["status"] = "sidecar_only"
        sidecar_status = outcome.get("sidecar", {}).get("status", "match")
        if sidecar_status != "match":
            evidence_failures.append(f"{path_text}:sidecar_{sidecar_status}")
        if outcome["status"] not in {"match", "sidecar_only"}:
            evidence_failures.append(f"{path_text}:{outcome['status']}")
        evidence.append(outcome)

    # ---- auxiliary fingerprints -------------------------------------------
    runner: dict[str, Any] = {"status": "not_recorded"}
    runner_failures: list[str] = []
    if "runner_sha256" in fingerprints:
        try:
            digest = _normalize_digest(fingerprints["runner_sha256"])
        except ValueError as exc:
            runner = {"status": "invalid", "reason": str(exc)}
            hard_failures.append(f"runner_sha256:{exc}")
        else:
            locations = runner_index.get(digest, [])
            if locations:
                runner = {"status": "digest_located", "sha256": digest, "locations": locations}
            elif (
                attested_runner_index
                and digest in attested_runner_index
                and fingerprints.get("research_id")
                == attested_runner_index[digest]["research_id"]
            ):
                binding = attested_runner_index[digest]
                runner = {
                    "status": "attested_compatibility",
                    "sha256": digest,
                    "runner": binding["runner"],
                    "research_id": binding["research_id"],
                    "current_sha256": binding["current_sha256"],
                    "attestation": binding["attestation"],
                }
            else:
                runner = {"status": "drift", "sha256": digest}
                runner_failures.append("runner_sha256:drift")

    prereg: dict[str, Any] = {"status": "not_recorded"}
    prereg_failures: list[str] = []
    if "preregistration_sha256" in fingerprints:
        try:
            digest = _normalize_digest(fingerprints["preregistration_sha256"])
        except ValueError as exc:
            prereg = {"status": "invalid", "reason": str(exc)}
            hard_failures.append(f"preregistration_sha256:{exc}")
        else:
            locations = prereg_index.get(digest, [])
            if locations:
                prereg = {"status": "digest_located", "sha256": digest, "locations": locations}
            else:
                prereg = {"status": "drift", "sha256": digest}
                prereg_failures.append("preregistration_sha256:drift")

    # ---- in-record consistency -------------------------------------------
    consistency: list[str] = []
    evidence_by_path = {item.get("path"): item for item in evidence if item.get("path")}
    for key, suffix in (("result_sha256", "_result.json"), ("markdown_sha256", ".md"), ("output_sha256", None)):
        if key not in fingerprints:
            continue
        try:
            expected = _normalize_digest(fingerprints[key])
        except ValueError:
            consistency.append(f"{key}:invalid")
            hard_failures.append(f"{key}:invalid")
            continue
        if suffix is None:  # Legacy outputs do not have a uniform filename suffix.
            continue
        matching = [
            item
            for path_text, item in evidence_by_path.items()
            if isinstance(path_text, str)
            and path_text.endswith(suffix)
            and item.get("status") in {"match", "stale"}
        ]
        if not matching:
            # No readable evidence entry to bind against: skip instead of
            # inventing a mismatch when the file is simply gone.
            continue
        if any(item.get("actual_sha256") == expected or item.get("recorded_sha256") == expected
               or item.get("sha256") == expected for item in matching):
            continue
        consistency.append(f"{key}:mismatch")

    statuses = {item.get("status") for item in evidence}
    if hard_failures:
        status = "invalid"
    elif not ref_paths and not evidence:
        status = "no_evidence_recorded"
    elif "missing" in statuses:
        status = "missing"
    elif "stale" in statuses:
        status = "stale"
    elif (not evidence and ref_paths) or (evidence and statuses <= {"unverifiable"}):
        status = "unverifiable"
    elif runner_failures or prereg_failures:
        status = "auxiliary_drift"
    elif consistency or any(item.get("sidecar", {}).get("status", "match") != "match" for item in evidence):
        status = "inconsistent"
    elif "sidecar_only" in statuses:
        status = "sidecar_only"
    else:
        status = "ok"

    known_gap = KNOWN_HISTORICAL_GAPS.get(record_id)
    if status == "invalid":
        disposition = "unresolved"
    elif known_gap and status in (known_gap.get("matches_statuses") or set()):
        disposition = "known_historical_gap"
    elif status in {"stale", "missing", "auxiliary_drift", "inconsistent"} and record_id in superseded_ids:
        disposition = "superseded"
    elif status in {"stale", "missing", "auxiliary_drift", "inconsistent"}:
        disposition = "unresolved"
    else:
        disposition = status

    return {
        "sequence": seq,
        "record_id": record_id,
        "operation": payload.get("operation"),
        "research_id": fingerprints.get("research_id"),
        "recorded_at": payload.get("recorded_at"),
        "has_evidence_sha256": bool(fingerprints.get("evidence_sha256")),
        "supersedes_record_id": payload.get("supersedes_record_id"),
        "status": status,
        "disposition": disposition,
        "evidence": evidence,
        "evidence_failures": evidence_failures,
        "runner": runner,
        "preregistration": prereg,
        "consistency": consistency,
        "hard_failures": hard_failures,
    }


def audit(data_dir: Path = DATA, *, tracked_only: bool = False) -> dict[str, Any]:
    data_dir = data_dir.resolve()
    ledger = ResearchLedger(data_dir)
    ledger.verify()
    records = ledger.records()
    head = json.loads((data_dir / "factor_research/ledger/head.json").read_text(encoding="utf-8"))

    superseded_ids = {str(r.supersedes_record_id) for r in records if r.supersedes_record_id}
    runner_index = _build_digest_index(_iter_files(SCRIPTS, "*.py"))
    attested_runner_index = (
        _build_attested_runner_index(ROOT) if data_dir == DATA.resolve() else {}
    )
    prereg_index = _build_digest_index(
        (
            path for root in PREREG_ROOTS
            for path in _iter_files(data_dir / root.relative_to(DATA), "*preregistration*.json")
        ),
        root=data_dir,
        canonical_data_prefix=True,
    )

    rows = [
        audit_record(
            record,
            runner_index=runner_index,
            prereg_index=prereg_index,
            superseded_ids=superseded_ids,
            data_dir=data_dir,
            tracked_only=tracked_only,
            attested_runner_index=attested_runner_index,
        )
        for record in records
    ]

    def seqs(predicate) -> list[int]:
        return [row["sequence"] for row in rows if predicate(row)]

    ok = seqs(lambda row: row["status"] == "ok")
    no_evidence = seqs(lambda row: row["status"] == "no_evidence_recorded")
    superseded = seqs(lambda row: row["disposition"] == "superseded")
    known = seqs(lambda row: row["disposition"] == "known_historical_gap")
    unresolved = seqs(lambda row: row["disposition"] == "unresolved")
    unverifiable = seqs(lambda row: row["status"] == "unverifiable")

    legacy_verified = [
        row["sequence"]
        for row in rows
        if row["status"] in {"ok", "auxiliary_drift"}
        and not row.get("has_evidence_sha256")
    ]
    summary = {
        "records": len(rows),
        "fully_ok": len(ok),
        "legacy_verified": len(legacy_verified),
        "no_evidence_recorded": len(no_evidence),
        "superseded": superseded,
        "known_historical_gap": known,
        "unresolved": unresolved,
        "unverifiable": unverifiable,
        "by_status": {},
    }
    by_status: dict[str, int] = {}
    for row in rows:
        by_status[row["status"]] = by_status.get(row["status"], 0) + 1
    summary["by_status"] = dict(sorted(by_status.items()))

    return {
        "schema_version": 1,
        "generated_at": date.today().isoformat(),
        "method": (
            "Append-only ledger hash chain re-verified, then every recorded "
            "evidence fingerprint is compared against the current bytes on "
            "disk.  Legacy records without evidence_sha256 are pinned through "
            "output_sha256 / markdown_sha256 where a reference path exists; "
            "runner and preregistration digests are located through a digest "
            "index, with the exact Python 3.11 syntax-only compatibility "
            "attestation applied only to its three historical runner hashes.  "
            "Failures are separated into superseded, known historical, "
            "and unresolved; only unresolved failures fail the gate."
        ),
        "ledger": {
            "records": len(rows),
            "last_sequence": head.get("last_sequence"),
            "last_record_hash": head.get("last_record_hash"),
        },
        "summary": summary,
        "records": rows,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--strict",
        action="store_true",
        help="fail on known historical gaps and superseded records as well",
    )
    parser.add_argument("--data-dir", type=Path, default=DATA, help="local data directory to verify")
    parser.add_argument(
        "--tracked-only", action="store_true",
        help="in CI, verify the tracked R560F checksum if the gitignored parquet is absent",
    )
    destination = parser.add_mutually_exclusive_group()
    destination.add_argument("--output", type=Path, help="override the dated output path")
    destination.add_argument("--check", action="store_true", help="print findings without writing files")
    args = parser.parse_args(argv)
    if args.data_dir.resolve() != DATA and not (args.output or args.check):
        parser.error("use --check or --output when auditing another data directory")

    if args.tracked_only and not args.check:
        parser.error("--tracked-only requires --check")
    payload = audit(args.data_dir, tracked_only=args.tracked_only)
    output = None
    if not args.check:
        output = args.output or RESEARCH / f"research_ledger_evidence_audit_{payload['generated_at']}.json"
        output = output.resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
        sidecar = output.with_name(output.name + ".sha256")
        digest = hashlib.sha256(raw).hexdigest()
        files = {output: raw, sidecar: f"{digest}  {output.name}\n".encode()}
        for path, content in files.items():
            if path.exists() and path.read_bytes() != content:
                raise FileExistsError(f"refusing to overwrite existing audit: {path}")
        for path, content in files.items():
            if not path.exists():
                with path.open("xb") as stream:
                    stream.write(content)

    summary = payload["summary"]
    failed = bool(summary["unresolved"]) or (
        args.strict and bool(summary["known_historical_gap"] or summary["superseded"])
    )
    print(
        json.dumps(
            {
                "output": (output.relative_to(ROOT) if output.is_relative_to(ROOT) else output).as_posix()
                if output else None,
                "evidence_failures": [
                    failure for row in payload["records"] if row["disposition"] == "unresolved"
                    for failure in [*row["evidence_failures"], *row.get("hard_failures", [])]
                ],
                "records": summary["records"],
                "fully_ok": summary["fully_ok"],
                "legacy_verified": summary["legacy_verified"],
                "no_evidence_recorded": summary["no_evidence_recorded"],
                "superseded": summary["superseded"],
                "known_historical_gap": summary["known_historical_gap"],
                "unresolved": summary["unresolved"],
                "unverifiable": summary["unverifiable"],
                "by_status": summary["by_status"],
                "exit": 1 if failed else 0,
            },
            ensure_ascii=False,
        )
    )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
