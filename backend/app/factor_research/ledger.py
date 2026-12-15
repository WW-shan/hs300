"""Append-only research ledger with a deterministic hash chain."""
from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from app.factor_research.fingerprints import content_hash, hash_token, utc_now
from app.factor_research.locking import FileLock, atomic_write_json, atomic_write_text
from app.factor_research.models import LedgerHead, LedgerRecord


class LedgerCorruptError(RuntimeError):
    """The ledger cannot be trusted as a complete, ordered chain."""


_ZERO_HASH = "sha256:" + ("0" * 64)
_RESERVED = frozenset({
    "schema_version", "sequence", "recorded_at", "actor", "operation",
    "ledger_prev_hash", "record_id", "record_hash",
})


class ResearchLedger:
    segment_bytes = 64 * 1024 * 1024

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = Path(data_dir)
        self.root = self.data_dir / "factor_research"
        self.path = self.root / "ledger" / "records.jsonl"
        self.head_path = self.root / "ledger" / "head.json"
        self.schema_path = self.root / "ledger" / "schema.json"
        self.lock_path = self.root / ".write.lock"

    def _record_hash(self, payload: Mapping[str, Any]) -> str:
        return content_hash(payload, "record_id", "record_hash")

    def _make_id(self, record_hash: str) -> str:
        return f"lr_{hash_token(record_hash)[:24]}"

    def _segments(self) -> list[Path]:
        paths = [self.path] if self.path.exists() else []
        for number, path in enumerate(sorted(self.path.parent.glob("records.*.jsonl")), 2):
            if not paths or path.name != f"records.{number:06}.jsonl":
                raise LedgerCorruptError(f"missing or invalid ledger segment before {path.name}")
            paths.append(path)
        return paths

    @staticmethod
    def _checksum(path: Path) -> str:
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        return f"{digest}  {path.name}\n"

    def refresh_sidecars(self) -> None:
        """Recover metadata after a complete, verified append. Never repair record bytes."""
        with FileLock(self.lock_path):
            records = self._read_chain(recover=True)
            if records:
                atomic_write_json(self.head_path, self._head(records))
            self._refresh_sidecars_unlocked(*self._segments(), self.schema_path, self.head_path)

    def _refresh_sidecars_unlocked(self, *paths: Path) -> None:
        for path in paths:
            if path.is_file():
                atomic_write_text(path.with_name(path.name + ".sha256"), self._checksum(path))

    def records(self) -> list[LedgerRecord]:
        return self._read_chain()

    def verify(self) -> None:
        self._read_chain()

    def _read_chain(self, *, recover: bool = False) -> list[LedgerRecord]:
        records: list[LedgerRecord] = []
        previous = _ZERO_HASH
        paths = self._segments()
        for path in paths:
            if not path.stat().st_size:
                raise LedgerCorruptError(f"empty ledger segment {path.name}")
            if not recover and path != self.path:
                sidecar = path.with_name(path.name + ".sha256")
                if not sidecar.is_file() or sidecar.read_bytes() != self._checksum(path).encode():
                    raise LedgerCorruptError(f"invalid ledger segment checksum {path.name}")
            with path.open("rb") as stream:
                for line in stream:
                    line_number = expected_sequence = len(records) + 1
                    if not line.endswith(b"\n"):
                        raise LedgerCorruptError("ledger has a non-terminated final record")
                    if not line.strip():
                        raise LedgerCorruptError(f"ledger blank line at line {line_number}")
                    try:
                        payload = json.loads(line)
                        record = LedgerRecord.model_validate(payload)
                    except Exception as exc:
                        raise LedgerCorruptError(f"invalid ledger line {line_number}: {exc}") from exc
                    if record.sequence != expected_sequence:
                        raise LedgerCorruptError(
                            f"ledger sequence mismatch at line {line_number}: "
                            f"expected {expected_sequence}, got {record.sequence}"
                        )
                    if record.ledger_prev_hash != previous:
                        raise LedgerCorruptError(f"ledger prev hash mismatch at line {line_number}")
                    expected_hash = self._record_hash(record.model_dump(mode="json"))
                    if record.record_hash != expected_hash:
                        raise LedgerCorruptError(f"ledger record hash mismatch at line {line_number}")
                    if record.record_id != self._make_id(record.record_hash):
                        raise LedgerCorruptError(f"ledger record id mismatch at line {line_number}")
                    previous = record.record_hash
                    records.append(record)
        if self.head_path.exists():
            try:
                head = LedgerHead.model_validate_json(self.head_path.read_bytes())
            except ValueError as exc:
                raise LedgerCorruptError("invalid ledger head") from exc
            size = head.last_sequence
            if not 0 <= size <= len(records) or head != self._head(records[:size]):
                raise LedgerCorruptError("ledger head does not match chain")
            if size != len(records) and not (recover and size + 1 == len(records)):
                raise LedgerCorruptError("ledger head is stale")
        elif len(paths) > 1:
            raise LedgerCorruptError("missing ledger head")
        return records

    def append(
        self,
        operation: str,
        *,
        payload: Mapping[str, Any] | None = None,
        actor: str = "research",
    ) -> LedgerRecord:
        payload = dict(payload or {})
        reserved = sorted(set(payload).intersection(_RESERVED))
        if reserved:
            raise ValueError(f"ledger payload cannot override reserved fields: {reserved}")

        with FileLock(self.lock_path):
            existing = self.records()
            sequence = (existing[-1].sequence + 1) if existing else 1
            prev = existing[-1].record_hash if existing else _ZERO_HASH
            # Include every optional model default in the hashable payload.
            # Otherwise append hashes a sparse dict while verification hashes a
            # model dump with defaults, producing a false corruption alarm.
            base: dict[str, Any] = {
                "schema_version": 1,
                "sequence": sequence,
                "recorded_at": utc_now(),
                "actor": actor,
                "operation": operation,
                "set_id": None,
                "set_version": None,
                "pool_id": None,
                "pool_revision": None,
                "factor_id": None,
                "factor_version": None,
                "catalog_snapshot_id": None,
                "evidence_refs": [],
                "input_fingerprints": {},
                "metrics": {},
                "verdict": None,
                "reason": None,
                "negative_knowledge": None,
                "supersedes_record_id": None,
                **payload,
                "ledger_prev_hash": prev,
            }
            record_hash = self._record_hash(base)
            base["record_hash"] = record_hash
            base["record_id"] = self._make_id(record_hash)
            # Pydantic validates all optional fields and rejects unknown payload keys.
            record = LedgerRecord.model_validate(base)
            text = json.dumps(record.model_dump(mode="json"), ensure_ascii=False, separators=(",", ":")) + "\n"
            self._append_record(text.encode("utf-8"), record)
            return record

    def _append_record(self, raw: bytes, record: LedgerRecord) -> None:
        if len(raw) > self.segment_bytes:
            raise ValueError("single ledger record exceeds segment size")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        paths = self._segments()
        tail = paths[-1] if paths else self.path
        size = tail.stat().st_size if paths else 0
        if size + len(raw) > self.segment_bytes:
            tail = self.path.with_name(f"records.{len(paths) + 1:06}.jsonl")
            size = 0
        metadata = [self.schema_path, self.head_path]
        metadata.extend(p.with_name(p.name + ".sha256") for p in (tail, self.schema_path, self.head_path))
        original = {p: p.read_bytes() if p.exists() else None for p in metadata}
        try:
            with tail.open("ab") as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            if not self.schema_path.exists():
                atomic_write_json(self.schema_path, {
                    "schema_version": 1,
                    "description": "Append-only factor research ledger",
                })
            atomic_write_json(self.head_path, self._head([record]).model_dump(mode="json"))
            self._refresh_sidecars_unlocked(tail, self.schema_path, self.head_path)
        except BaseException:
            # The caller removes newly published evidence on failure. Undo only this append.
            if size:
                with tail.open("r+b") as stream:
                    stream.truncate(size)
                    os.fsync(stream.fileno())
            else:
                tail.unlink(missing_ok=True)
            for path, data in original.items():
                if data is None:
                    path.unlink(missing_ok=True)
                elif not path.exists() or path.read_bytes() != data:
                    atomic_write_text(path, data.decode("utf-8"))
            raise

    def head(self) -> LedgerHead:
        return self._head(self.records())

    @staticmethod
    def _head(records: list[LedgerRecord]) -> LedgerHead:
        if not records:
            return LedgerHead(last_sequence=0, last_record_hash=_ZERO_HASH)
        last = records[-1]
        return LedgerHead(
            last_sequence=last.sequence,
            last_record_hash=last.record_hash,
            updated_at=last.recorded_at,
        )
