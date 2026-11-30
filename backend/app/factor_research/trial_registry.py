"""Append-only cross-run trial registry and family-level BH-FDR accounting."""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from app.backtest import stats_v2
from app.factor_research.fingerprints import utc_now
from app.factor_research.locking import FileLock, atomic_write_json, atomic_write_text

_ZERO_HASH = "sha256:" + ("0" * 64)


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _hash(value: Any) -> str:
    return "sha256:" + hashlib.sha256(_canonical(value)).hexdigest()


@dataclass(frozen=True)
class TrialRegistration:
    trial_id: str
    trial_family: str
    candidate: str
    horizon: int
    window: dict[str, Any]
    seed: int
    preregistration_sha256: str
    trial_binding_sha256: str


def _iso_value(value: Any) -> Any:
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Mapping):
        return {str(key): _iso_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_iso_value(item) for item in value]
    return value


class TrialRegistry:
    """One immutable registration and result record per research trial."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = Path(data_dir)
        self.root = self.data_dir / "factor_research" / "trials"
        self.path = self.root / "records.jsonl"
        self.head_path = self.root / "head.json"
        self.metadata_path = self.root / "registry.json"
        self.lock_path = self.root / ".write.lock"

    @staticmethod
    def _trial_binding(
        *,
        trial_family: str,
        candidate: str,
        horizon: int,
        window: Mapping[str, Any],
        seed: int,
        preregistration_sha256: str,
    ) -> dict[str, Any]:
        return {
            "trial_family": str(trial_family),
            "candidate": str(candidate),
            "horizon": int(horizon),
            "window": _iso_value(dict(window)),
            "seed": int(seed),
            "preregistration_sha256": str(preregistration_sha256),
        }

    def _read_records_unlocked(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        raw = self.path.read_text(encoding="utf-8")
        if raw and not raw.endswith("\n"):
            raise ValueError("trial registry has a non-terminated final record")
        records: list[dict[str, Any]] = []
        previous = _ZERO_HASH
        for line_number, line in enumerate(raw.splitlines(), start=1):
            if not line.strip():
                raise ValueError(f"trial registry blank line: {line_number}")
            record = json.loads(line)
            if record.get("previous_record_hash") != previous:
                raise ValueError(f"trial registry hash chain mismatch: {line_number}")
            stored = str(record.get("record_hash") or "")
            body = {key: value for key, value in record.items() if key != "record_hash"}
            if stored != _hash(body):
                raise ValueError(f"trial registry record hash mismatch: {line_number}")
            previous = stored
            records.append(record)
        return records

    def _records(self) -> list[dict[str, Any]]:
        with FileLock(self.lock_path):
            return self._read_records_unlocked()

    @staticmethod
    def _read_metadata_unlocked(path: Path) -> dict[str, Any]:
        if not path.is_file():
            raise ValueError("trial registry metadata is missing")
        sidecar = path.with_name(path.name + ".sha256")
        if not sidecar.is_file():
            raise ValueError("trial registry metadata sidecar is missing")
        raw = path.read_bytes()
        parts = sidecar.read_text(encoding="ascii").strip().split()
        if (
            len(parts) != 2
            or parts[1] != path.name
            or parts[0] != hashlib.sha256(raw).hexdigest()
        ):
            raise ValueError("trial registry metadata sidecar mismatch")
        payload = json.loads(raw)
        if payload.get("schema_version") != 1:
            raise ValueError("trial registry metadata schema is invalid")
        epoch = date.fromisoformat(str(payload.get("registry_epoch") or ""))
        if not payload.get("scope") or not payload.get("historical_policy"):
            raise ValueError("trial registry metadata policy is incomplete")
        payload["registry_epoch"] = epoch.isoformat()
        return payload

    def _ensure_metadata_unlocked(
        self,
        *,
        epoch: date | None = None,
        scope: str | None = None,
        historical_policy: str | None = None,
    ) -> dict[str, Any]:
        if self.metadata_path.is_file():
            existing = self._read_metadata_unlocked(self.metadata_path)
            if epoch is not None and existing["registry_epoch"] != epoch.isoformat():
                raise ValueError(
                    f"trial registry epoch mismatch: {existing['registry_epoch']}"
                )
            return existing
        payload = {
            "schema_version": 1,
            "registry_epoch": (epoch or date.today()).isoformat(),
            "scope": scope
            or "all trials registered from this epoch forward",
            "historical_policy": historical_policy
            or (
                "historical results published before the epoch remain exploratory "
                "and are excluded from current family FDR scopes"
            ),
            "created_at": utc_now(),
        }
        atomic_write_json(self.metadata_path, payload)
        raw = self.metadata_path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        atomic_write_text(
            self.metadata_path.with_name(self.metadata_path.name + ".sha256"),
            f"{digest}  {self.metadata_path.name}\n",
        )
        from app.factor_research.ledger import ResearchLedger

        ResearchLedger(self.data_dir).append(
            "trial_registry_initialized",
            payload={
                "evidence_refs": [
                    {
                        "path": self.metadata_path.relative_to(self.data_dir).as_posix(),
                        "sha256": digest,
                    }
                ],
                "input_fingerprints": {
                    "registry_epoch": payload["registry_epoch"],
                    "scope": payload["scope"],
                },
                "verdict": "initialized",
                "reason": payload["historical_policy"],
            },
        )
        return payload

    def initialize(
        self,
        *,
        epoch: date | None = None,
        scope: str | None = None,
        historical_policy: str | None = None,
    ) -> dict[str, Any]:
        with FileLock(self.lock_path):
            return self._ensure_metadata_unlocked(
                epoch=epoch,
                scope=scope,
                historical_policy=historical_policy,
            )

    def _append_unlocked(self, records: list[dict[str, Any]]) -> None:
        existing = self._read_records_unlocked()
        previous = str(existing[-1]["record_hash"]) if existing else _ZERO_HASH
        lines: list[str] = []
        for raw in records:
            record = {**raw, "previous_record_hash": previous}
            record["record_hash"] = _hash(record)
            previous = record["record_hash"]
            lines.append(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write("".join(lines))
            stream.flush()
            os.fsync(stream.fileno())
        all_records = self._read_records_unlocked()
        head = {
            "schema_version": 1,
            "record_count": len(all_records),
            "last_record_hash": previous,
            "updated_at": utc_now(),
        }
        atomic_write_json(self.head_path, head)
        for path in (self.path, self.head_path):
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            atomic_write_text(
                path.with_name(path.name + ".sha256"),
                f"{digest}  {path.name}\n",
            )

    def register(
        self,
        *,
        trial_family: str,
        candidate: str,
        horizon: int,
        window: Mapping[str, Any],
        seed: int,
        preregistration_sha256: str,
    ) -> TrialRegistration:
        binding = self._trial_binding(
            trial_family=trial_family,
            candidate=candidate,
            horizon=horizon,
            window=window,
            seed=seed,
            preregistration_sha256=preregistration_sha256,
        )
        binding_sha = hashlib.sha256(_canonical(binding)).hexdigest()
        trial_id = f"tr_{binding_sha[:24]}"
        record = {
            "schema_version": 1,
            "record_type": "registered",
            "trial_id": trial_id,
            "trial_binding_sha256": binding_sha,
            **binding,
            "registered_at": utc_now(),
        }
        with FileLock(self.lock_path):
            self._ensure_metadata_unlocked()
            existing = self._read_records_unlocked()
            if trial_family in self._closed_families(existing):
                raise ValueError(f"trial family is closed: {trial_family}")
            registered = [
                item
                for item in existing
                if item.get("record_type") == "registered"
                and item.get("trial_id") == trial_id
            ]
            if registered:
                first = registered[0]
                if first.get("trial_binding_sha256") != binding_sha:
                    raise ValueError("trial id collision")
                record = first
            else:
                self._append_unlocked([record])
        return TrialRegistration(
            trial_id=str(record["trial_id"]),
            trial_family=str(record["trial_family"]),
            candidate=str(record["candidate"]),
            horizon=int(record["horizon"]),
            window=dict(record["window"]),
            seed=int(record["seed"]),
            preregistration_sha256=str(record["preregistration_sha256"]),
            trial_binding_sha256=str(record["trial_binding_sha256"]),
        )

    def _registered(
        self,
        records: list[dict[str, Any]],
    ) -> dict[str, dict[str, Any]]:
        return {
            str(record["trial_id"]): record
            for record in records
            if record.get("record_type") == "registered"
        }

    def _completed(
        self,
        records: list[dict[str, Any]],
    ) -> dict[str, dict[str, Any]]:
        return {
            str(record["trial_id"]): record
            for record in records
            if record.get("record_type") == "result"
        }

    def _aborted(
        self,
        records: list[dict[str, Any]],
    ) -> dict[str, dict[str, Any]]:
        return {
            str(record["trial_id"]): record
            for record in records
            if record.get("record_type") == "aborted"
        }

    def _closed_families(
        self,
        records: list[dict[str, Any]],
    ) -> dict[str, dict[str, Any]]:
        return {
            str(record["trial_family"]): record
            for record in records
            if record.get("record_type") == "family_closed"
        }

    def abort(self, trial_ids: Iterable[str], *, reason: str) -> list[str]:
        """Close pre-data-run registrations without manufacturing a p-value."""
        if not reason.strip():
            raise ValueError("trial abort reason is required")
        ids = sorted({str(item) for item in trial_ids})
        if not ids:
            raise ValueError("at least one trial id is required")
        with FileLock(self.lock_path):
            records = self._read_records_unlocked()
            registered = self._registered(records)
            completed = self._completed(records)
            aborted = self._aborted(records)
            family = str(registered[ids[0]].get("trial_family") or "")
            if family in self._closed_families(records):
                raise ValueError(f"trial family is closed: {family}")
            now = utc_now()
            additions = []
            for trial_id in ids:
                if trial_id not in registered:
                    raise ValueError(f"trial is not registered: {trial_id}")
                if trial_id in completed:
                    raise ValueError(f"trial result already recorded: {trial_id}")
                if trial_id in aborted:
                    continue
                registration = registered[trial_id]
                additions.append({
                    "schema_version": 1,
                    "record_type": "aborted",
                    "trial_id": trial_id,
                    "trial_family": registration["trial_family"],
                    "candidate": registration["candidate"],
                    "preregistration_sha256": registration["preregistration_sha256"],
                    "reason": reason.strip(),
                    "aborted_at": now,
                })
            if additions:
                self._append_unlocked(additions)
        return ids

    def _preview_unlocked(
        self,
        records: list[dict[str, Any]],
        trial_family: str,
        entries: Iterable[Mapping[str, Any]],
    ) -> dict[str, Any]:
        registered = self._registered(records)
        completed = self._completed(records)
        aborted = self._aborted(records)
        family_results = [
            record
            for record in completed.values()
            if record.get("trial_family") == trial_family
        ]
        new_entries: list[dict[str, Any]] = []
        seen: set[str] = set()
        for entry in entries:
            trial_id = str(entry.get("trial_id") or "")
            if trial_id not in registered:
                raise ValueError(f"trial is not registered: {trial_id}")
            registration = registered[trial_id]
            if registration.get("trial_family") != trial_family:
                raise ValueError(f"trial family mismatch: {trial_id}")
            if trial_id in completed:
                raise ValueError(f"trial result already recorded: {trial_id}")
            if trial_id in aborted:
                raise ValueError(f"trial was aborted before data execution: {trial_id}")
            if trial_id in seen:
                raise ValueError(f"duplicate trial result: {trial_id}")
            seen.add(trial_id)
            p_value = float(entry.get("p_value"))
            if not 0.0 <= p_value <= 1.0:
                raise ValueError(f"p_value must be between 0 and 1: {trial_id}")
            new_entries.append({"trial_id": trial_id, "p_value": p_value})
        scope = [
            {"trial_id": item["trial_id"], "p_value": float(item["p_value"])}
            for item in family_results
        ] + new_entries
        if not scope:
            return {
                "trial_family": trial_family,
                "scope_size": 0,
                "q_values": {},
                "fdr_scope_sha256": _hash([]),
            }
        q_values = stats_v2.bh_fdr_qvalues([item["p_value"] for item in scope])
        q_by_id = {
            item["trial_id"]: round(float(q), 12)
            for item, q in zip(scope, q_values, strict=True)
            if q is not None
        }
        scope_sha = hashlib.sha256(
            _canonical(sorted(scope, key=lambda item: (item["trial_id"], item["p_value"])))
        ).hexdigest()
        return {
            "trial_family": trial_family,
            "scope_size": len(scope),
            "q_values": q_by_id,
            "fdr_scope_sha256": scope_sha,
        }

    def preview_fdr(
        self,
        trial_family: str,
        entries: Iterable[Mapping[str, Any]],
    ) -> dict[str, Any]:
        with FileLock(self.lock_path):
            return self._preview_unlocked(
                self._read_records_unlocked(), trial_family, entries
            )

    def record_results(
        self,
        entries: Iterable[Mapping[str, Any]],
        *,
        trial_family: str | None = None,
    ) -> dict[str, Any]:
        entries = [dict(entry) for entry in entries]
        if not entries:
            raise ValueError("at least one trial result is required")
        with FileLock(self.lock_path):
            records = self._read_records_unlocked()
            registered = self._registered(records)
            first_trial_id = str(entries[0].get("trial_id") or "")
            if first_trial_id not in registered:
                raise ValueError(f"trial is not registered: {first_trial_id}")
            family = trial_family or str(registered[first_trial_id].get("trial_family") or "")
            if not family:
                raise ValueError("trial family is unavailable")
            if family in self._closed_families(records):
                raise ValueError(f"trial family is closed: {family}")
            preview = self._preview_unlocked(records, family, entries)
            result_records: list[dict[str, Any]] = []
            now = utc_now()
            for entry in entries:
                trial_id = str(entry["trial_id"])
                registration = registered[trial_id]
                result_sha = str(entry.get("result_sha256") or "")
                if len(result_sha) != 64 or any(ch not in "0123456789abcdef" for ch in result_sha):
                    raise ValueError(f"result_sha256 must be a lowercase SHA-256: {trial_id}")
                result_records.append({
                    "schema_version": 1,
                    "record_type": "result",
                    "trial_id": trial_id,
                    "trial_family": family,
                    "candidate": registration["candidate"],
                    "horizon": registration["horizon"],
                    "window": registration["window"],
                    "seed": registration["seed"],
                    "preregistration_sha256": registration["preregistration_sha256"],
                    "result_sha256": result_sha,
                    "p_value": float(entry["p_value"]),
                    "q_value": preview["q_values"].get(trial_id),
                    "fdr_scope_size": preview["scope_size"],
                    "fdr_scope_sha256": preview["fdr_scope_sha256"],
                    "recorded_at": now,
                })
            self._append_unlocked(result_records)
        return preview


    def close_family(self, trial_family: str) -> dict[str, Any]:
        """Freeze one family's global FDR scope after every trial is resolved."""
        with FileLock(self.lock_path):
            records = self._read_records_unlocked()
            closed = self._closed_families(records)
            if trial_family in closed:
                record = closed[trial_family]
                return {
                    "trial_family": trial_family,
                    "closed": True,
                    "scope_size": int(record.get("scope_size") or 0),
                    "fdr_scope_sha256": record.get("fdr_scope_sha256"),
                    "q_values": dict(record.get("q_values") or {}),
                    "closed_at": record.get("closed_at"),
                }
            registered = {
                trial_id: record
                for trial_id, record in self._registered(records).items()
                if record.get("trial_family") == trial_family
            }
            if not registered:
                raise ValueError(f"trial family is not registered: {trial_family}")
            completed = self._completed(records)
            aborted = self._aborted(records)
            pending = sorted(
                trial_id
                for trial_id in registered
                if trial_id not in completed and trial_id not in aborted
            )
            if pending:
                raise ValueError(f"trial family has unresolved trials: {pending}")
            family_results = sorted(
                (
                    {
                        "trial_id": trial_id,
                        "p_value": float(record["p_value"]),
                    }
                    for trial_id, record in completed.items()
                    if record.get("trial_family") == trial_family
                ),
                key=lambda item: item["trial_id"],
            )
            q_values = stats_v2.bh_fdr_qvalues(
                [item["p_value"] for item in family_results]
            )
            q_by_id = {
                item["trial_id"]: round(float(q), 12)
                for item, q in zip(family_results, q_values, strict=True)
                if q is not None
            }
            scope_sha = hashlib.sha256(_canonical(family_results)).hexdigest()
            record = {
                "schema_version": 1,
                "record_type": "family_closed",
                "trial_family": trial_family,
                "trial_ids": sorted(registered),
                "result_ids": sorted(completed),
                "aborted_ids": sorted(aborted),
                "scope_size": len(family_results),
                "q_values": q_by_id,
                "fdr_scope_sha256": scope_sha,
                "closed_at": utc_now(),
            }
            self._append_unlocked([record])
            return {
                "trial_family": trial_family,
                "closed": True,
                "scope_size": len(family_results),
                "fdr_scope_sha256": scope_sha,
                "q_values": q_by_id,
                "closed_at": record["closed_at"],
            }


    def audit(self) -> dict[str, Any]:
        """Verify append-only bytes, family closure, result files, and FDR q values."""
        errors: list[str] = []
        try:
            metadata = self._read_metadata_unlocked(self.metadata_path)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            metadata = None
            errors.append(f"trial_registry_metadata_invalid:{exc}")
        if not self.path.exists():
            return {
                "pass": not errors,
                "errors": errors,
                "metadata": metadata,
                "families": {},
            }
        for path in (self.path, self.head_path):
            sidecar = path.with_name(path.name + ".sha256")
            if not sidecar.is_file() or sidecar.read_text(encoding="ascii").split()[0] != hashlib.sha256(path.read_bytes()).hexdigest():
                errors.append(f"trial_registry_sidecar_invalid:{path.name}")
        try:
            records = self._records()
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            return {
                "pass": False,
                "errors": [f"trial_registry_invalid:{exc}"],
                "metadata": metadata,
                "families": {},
            }
        if self.head_path.is_file():
            try:
                head = json.loads(self.head_path.read_text(encoding="utf-8"))
                if int(head.get("record_count") or 0) != len(records):
                    errors.append("trial_registry_head_count_mismatch")
                if records and head.get("last_record_hash") != records[-1]["record_hash"]:
                    errors.append("trial_registry_head_hash_mismatch")
            except (OSError, ValueError, json.JSONDecodeError, TypeError):
                errors.append("trial_registry_head_invalid")
        result_hashes = {
            hashlib.sha256(path.read_bytes()).hexdigest()
            for path in (self.data_dir / "factor_research" / "research").glob("*_result.json")
        }
        registered = self._registered(records)
        completed = self._completed(records)
        aborted = self._aborted(records)
        closed = self._closed_families(records)
        families = sorted({str(row["trial_family"]) for row in registered.values()})
        family_rows: dict[str, Any] = {}
        for family in families:
            family_registered = {
                trial_id for trial_id, row in registered.items()
                if row.get("trial_family") == family
            }
            family_completed = {
                trial_id: row for trial_id, row in completed.items()
                if row.get("trial_family") == family
            }
            family_aborted = {
                trial_id for trial_id, row in aborted.items()
                if row.get("trial_family") == family
            }
            pending = sorted(family_registered - set(family_completed) - family_aborted)
            closure = closed.get(family)
            if closure is None:
                errors.append(f"trial_family_open:{family}:{','.join(pending)}")
            elif pending:
                errors.append(f"trial_family_has_pending_after_closure:{family}:{','.join(pending)}")
            else:
                scope = sorted(
                    (
                        {"trial_id": trial_id, "p_value": float(row["p_value"])}
                        for trial_id, row in family_completed.items()
                    ),
                    key=lambda item: item["trial_id"],
                )
                q_values = stats_v2.bh_fdr_qvalues([item["p_value"] for item in scope])
                expected_q = {
                    item["trial_id"]: round(float(q), 12)
                    for item, q in zip(scope, q_values, strict=True)
                    if q is not None
                }
                scope_sha = hashlib.sha256(_canonical(scope)).hexdigest()
                if closure.get("fdr_scope_sha256") != scope_sha:
                    errors.append(f"trial_family_scope_mismatch:{family}")
                if closure.get("q_values") != expected_q:
                    errors.append(f"trial_family_q_mismatch:{family}")
                for row in family_completed.values():
                    if row.get("result_sha256") not in result_hashes:
                        errors.append(
                            f"trial_result_file_missing:{family}:{row['trial_id']}"
                        )
            family_rows[family] = {
                "registered": len(family_registered),
                "completed": len(family_completed),
                "aborted": len(family_aborted),
                "pending": pending,
                "closed": closure is not None,
                "fdr_scope_sha256": closure.get("fdr_scope_sha256") if closure else None,
            }
        return {
            "pass": not errors,
            "errors": errors,
            "metadata": metadata,
            "families": family_rows,
        }

    def family_summary(self, trial_family: str) -> dict[str, Any]:
        records = self._records()
        registered = [
            record for record in records
            if record.get("record_type") == "registered"
            and record.get("trial_family") == trial_family
        ]
        completed = [
            record for record in records
            if record.get("record_type") == "result"
            and record.get("trial_family") == trial_family
        ]
        aborted = [
            record for record in records
            if record.get("record_type") == "aborted"
            and record.get("trial_family") == trial_family
        ]
        closed = self._closed_families(records).get(trial_family)
        if not completed:
            return {
                "trial_family": trial_family,
                "trial_count": len(registered),
                "aborted_count": len(aborted),
                "result_count": 0,
                "fdr_scope_sha256": None,
                "closed": closed is not None,
                "closed_scope_sha256": closed.get("fdr_scope_sha256") if closed else None,
            }
        latest_scope = completed[-1]
        return {
            "trial_family": trial_family,
            "trial_count": len(registered),
            "aborted_count": len(aborted),
            "result_count": len(completed),
            "fdr_scope_size": int(latest_scope.get("fdr_scope_size") or 0),
            "fdr_scope_sha256": latest_scope.get("fdr_scope_sha256"),
            "closed": closed is not None,
            "closed_scope_sha256": closed.get("fdr_scope_sha256") if closed else None,
        }
