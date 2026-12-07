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
    backend/.venv/bin/python scripts/audit_research_ledger_evidence.py
    backend/.venv/bin/python scripts/audit_research_ledger_evidence.py --strict
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any, Iterable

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

from app.factor_research.ledger import ResearchLedger  # noqa: E402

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


def _normalize_digest(value: Any) -> str:
    """Return a bare lowercase hex digest, tolerating a ``sha256:`` prefix."""
    if not isinstance(value, str):
        raise ValueError(f"digest is not a string: {value!r}")
    text = value.strip()
    if text.startswith("sha256:"):
        text = text[len("sha256:"):]
    if len(text) != 64 or any(ch not in "0123456789abcdefABCDEF" for ch in text):
        raise ValueError(f"not a sha256 hex digest: {value!r}")
    return text.lower()


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _iter_files(root: Path, pattern: str) -> Iterable[Path]:
    if not root.is_dir():
        return ()
    return sorted(p for p in root.rglob(pattern) if p.is_file())


def _build_digest_index(paths: Iterable[Path]) -> dict[str, list[str]]:
    index: dict[str, list[str]] = {}
    for path in paths:
        try:
            digest = _file_sha256(path)
        except OSError:
            continue
        index.setdefault(digest, []).append(path.relative_to(ROOT).as_posix())
    return index


def _resolve_evidence_path(raw: str) -> Path | None:
    """Resolve a ledger-relative path under ``data/`` and refuse escapes."""
    candidate = (DATA / raw).resolve()
    try:
        candidate.relative_to(DATA.resolve())
    except ValueError:
        return None
    return candidate


def _check_sidecar(path: Path) -> dict[str, Any]:
    sidecar = path.with_name(path.name + ".sha256")
    if not sidecar.is_file():
        return {"status": "missing", "path": sidecar.relative_to(DATA).as_posix()}
    try:
        expected = _file_sha256(path)
        recorded = sidecar.read_text(encoding="ascii").split()[0]
    except (OSError, UnicodeDecodeError, IndexError):
        return {"status": "unreadable", "path": sidecar.relative_to(DATA).as_posix()}
    status = "match" if recorded.lower() == expected else "stale"
    return {"status": status, "path": sidecar.relative_to(DATA).as_posix()}


def _pick_ref_by_suffix(refs: list[dict[str, Any]], suffix: str) -> str | None:
    for ref in refs:
        path = str(ref.get("path") or "")
        if path.endswith(suffix):
            return path
    return None


def _check_fingerprint(path_text: str, recorded: Any) -> dict[str, Any]:
    """Compare one ``{path, sha256}`` fingerprint against the bytes on disk."""
    resolved = _resolve_evidence_path(path_text)
    if resolved is None:
        return {"path": path_text, "status": "unverifiable", "reason": "path escapes data/"}
    if not resolved.is_file():
        return {"path": path_text, "status": "missing"}
    try:
        actual = _file_sha256(resolved)
        expected = _normalize_digest(recorded)
    except (OSError, ValueError) as exc:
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
) -> dict[str, Any]:
    payload = record.model_dump(mode="json")
    seq = int(payload["sequence"])
    record_id = str(payload["record_id"])
    fingerprints = payload.get("input_fingerprints") or {}
    refs = payload.get("evidence_refs") or []
    ref_paths = [str(ref.get("path")) for ref in refs if ref.get("path")]

    evidence: list[dict[str, Any]] = []
    evidence_failures: list[str] = []
    if fingerprints.get("evidence_sha256"):
        for item in fingerprints["evidence_sha256"]:
            path_text = str(item.get("path") or "")
            outcome = _check_fingerprint(path_text, item.get("sha256"))
            resolved = _resolve_evidence_path(path_text)
            if resolved is not None and resolved.is_file():
                outcome["sidecar"] = _check_sidecar(resolved)
                if outcome["sidecar"]["status"] != "match":
                    evidence_failures.append(f"{path_text}:sidecar_{outcome['sidecar']['status']}")
            evidence.append(outcome)
            if outcome["status"] != "match":
                evidence_failures.append(f"{path_text}:{outcome['status']}")
    elif ref_paths:
        # Legacy records predate ``evidence_sha256``.  When the record still
        # carries ``output_sha256`` / ``markdown_sha256`` we can pin the first
        # JSON reference and the Markdown reference.  Everything else stays
        # explicitly unverifiable instead of being guessed.
        pairs: list[tuple[str, Any]] = []
        json_ref = _pick_ref_by_suffix(refs, "_result.json") or ref_paths[0]
        md_ref = _pick_ref_by_suffix(refs, ".md")
        if fingerprints.get("output_sha256"):
            pairs.append((json_ref, fingerprints["output_sha256"]))
        if fingerprints.get("markdown_sha256") and md_ref:
            pairs.append((md_ref, fingerprints["markdown_sha256"]))
        if pairs:
            for path_text, recorded in pairs:
                outcome = _check_fingerprint(path_text, recorded)
                resolved = _resolve_evidence_path(path_text)
                if resolved is not None and resolved.is_file():
                    outcome["sidecar"] = _check_sidecar(resolved)
                    if outcome["sidecar"]["status"] != "match":
                        evidence_failures.append(
                            f"{path_text}:sidecar_{outcome['sidecar']['status']}"
                        )
                evidence.append(outcome)
                if outcome["status"] != "match":
                    evidence_failures.append(f"{path_text}:{outcome['status']}")
        else:
            evidence.append({"status": "unverifiable", "reason": "legacy record without any fingerprint"})

    # ---- auxiliary fingerprints -------------------------------------------
    runner: dict[str, Any] = {"status": "not_recorded"}
    runner_failures: list[str] = []
    if fingerprints.get("runner_sha256"):
        try:
            digest = _normalize_digest(fingerprints["runner_sha256"])
        except ValueError as exc:
            runner = {"status": "unverifiable", "reason": str(exc)}
        else:
            locations = runner_index.get(digest, [])
            if locations:
                runner = {"status": "digest_located", "sha256": digest, "locations": locations}
            else:
                runner = {"status": "drift", "sha256": digest}
                runner_failures.append("runner_sha256:drift")

    prereg: dict[str, Any] = {"status": "not_recorded"}
    prereg_failures: list[str] = []
    if fingerprints.get("preregistration_sha256"):
        try:
            digest = _normalize_digest(fingerprints["preregistration_sha256"])
        except ValueError as exc:
            prereg = {"status": "unverifiable", "reason": str(exc)}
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
    for key, suffix in (("result_sha256", "_result.json"), ("markdown_sha256", ".md")):
        recorded = fingerprints.get(key)
        if not recorded:
            continue
        try:
            expected = _normalize_digest(recorded)
        except ValueError:
            consistency.append(f"{key}:invalid")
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
    if not ref_paths:
        status = "no_evidence_recorded"
    elif "missing" in statuses:
        status = "missing"
    elif "stale" in statuses:
        status = "stale"
    elif not evidence and ref_paths:
        status = "unverifiable"
    elif evidence and statuses <= {"unverifiable"}:
        status = "unverifiable"
    elif runner_failures or prereg_failures:
        status = "auxiliary_drift"
    elif consistency:
        status = "inconsistent"
    else:
        status = "ok"

    known_gap = KNOWN_HISTORICAL_GAPS.get(record_id)
    if known_gap and status in (known_gap.get("matches_statuses") or set()):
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
    }


def audit(data_dir: Path = DATA) -> dict[str, Any]:
    ledger = ResearchLedger(data_dir)
    ledger.verify()
    records = ledger.records()
    head = json.loads((data_dir / "factor_research/ledger/head.json").read_text(encoding="utf-8"))

    superseded_ids = {str(r.supersedes_record_id) for r in records if r.supersedes_record_id}
    runner_index = _build_digest_index(_iter_files(SCRIPTS, "*.py"))
    prereg_index = _build_digest_index(
        path for root in PREREG_ROOTS for path in _iter_files(root, "*preregistration*.json")
    )

    rows = [
        audit_record(
            record,
            runner_index=runner_index,
            prereg_index=prereg_index,
            superseded_ids=superseded_ids,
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
            "index.  Failures are separated into superseded, known historical, "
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
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="override the dated output path",
    )
    args = parser.parse_args(argv)

    payload = audit()
    output = args.output or RESEARCH / f"research_ledger_evidence_audit_{payload['generated_at']}.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    output.write_text(raw, encoding="utf-8")
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    sidecar = output.with_name(output.name + ".sha256")
    sidecar.write_text(f"{digest}  {output.name}\n", encoding="ascii")

    summary = payload["summary"]
    failed = bool(summary["unresolved"]) or (
        args.strict and bool(summary["known_historical_gap"] or summary["superseded"])
    )
    print(
        json.dumps(
            {
                "output": output.relative_to(ROOT).as_posix(),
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
