from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from app.factor_research.ledger import LedgerCorruptError, ResearchLedger


def _assert_sidecar(path: Path) -> None:
    sidecar = path.with_name(path.name + ".sha256")
    assert sidecar.read_text(encoding="ascii") == (
        f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n"
    )


def test_ledger_append_hash_chain(tmp_path: Path) -> None:
    ledger = ResearchLedger(tmp_path)
    first = ledger.append("catalog_published", payload={"catalog_snapshot_id": "sha256:a"})
    second = ledger.append("audit_completed", payload={"set_id": "core_v1", "set_version": 1})
    assert second.ledger_prev_hash == first.record_hash
    ledger.verify()
    records = ledger.records()
    assert [item.sequence for item in records] == [1, 2]
    assert ledger.head().last_record_hash == second.record_hash


def test_ledger_append_keeps_all_sidecars_current(tmp_path: Path) -> None:
    ledger = ResearchLedger(tmp_path)
    ledger.append("catalog_published", payload={"catalog_snapshot_id": "sha256:a"})
    ledger.append("audit_completed", payload={"set_id": "core_v1", "set_version": 1})

    ledger_root = tmp_path / "factor_research" / "ledger"
    for name in ("records.jsonl", "schema.json", "head.json"):
        _assert_sidecar(ledger_root / name)


def test_ledger_refresh_sidecars_repairs_stale_checksums(tmp_path: Path) -> None:
    ledger = ResearchLedger(tmp_path)
    ledger.append("catalog_published", payload={"catalog_snapshot_id": "sha256:a"})
    ledger_root = tmp_path / "factor_research" / "ledger"
    for name in ("records.jsonl", "schema.json", "head.json"):
        (ledger_root / f"{name}.sha256").write_text("stale\n", encoding="ascii")

    ledger.refresh_sidecars()

    for name in ("records.jsonl", "schema.json", "head.json"):
        _assert_sidecar(ledger_root / name)


def test_ledger_rejects_corrupt_middle_line(tmp_path: Path) -> None:
    ledger = ResearchLedger(tmp_path)
    ledger.append("catalog_published", payload={"catalog_snapshot_id": "sha256:a"})
    path = tmp_path / "factor_research" / "ledger" / "records.jsonl"
    path.write_text(path.read_text(encoding="utf-8") + "{broken\n", encoding="utf-8")
    with pytest.raises(LedgerCorruptError):
        ledger.verify()


def test_ledger_rejects_reserved_fields_from_payload(tmp_path: Path) -> None:
    ledger = ResearchLedger(tmp_path)
    with pytest.raises(ValueError):
        ledger.append("audit_completed", payload={"sequence": 99})


def test_segmented_append_keeps_original_and_repairs_interrupted_metadata(tmp_path, monkeypatch):
    ledger = ResearchLedger(tmp_path)
    first = ledger.append("first")
    original = ledger.path.read_bytes()
    head = ledger.head_path.read_bytes()
    monkeypatch.setattr(ResearchLedger, "segment_bytes", len(original) + 8, raising=False)
    second = ledger.append("second")
    tail = ledger.path.with_name("records.000002.jsonl")
    assert tail.exists() and ledger.path.read_bytes() == original
    assert second.ledger_prev_hash == first.record_hash
    assert ResearchLedger(tmp_path).records() == [first, second]
    ledger.head_path.write_bytes(head)
    tail.with_suffix(".jsonl.sha256").unlink()
    ledger.refresh_sidecars()
    assert ledger.head().last_sequence == 2
    assert ledger.head().model_validate_json(ledger.head_path.read_bytes()) == ledger.head()
    for part in (tail, ledger.path, ledger.head_path):
        _assert_sidecar(part)


@pytest.mark.parametrize("damage", ["first", "middle", "last", "partial", "tamper"])
def test_segment_damage_fails_closed(tmp_path, monkeypatch, damage):
    ledger = ResearchLedger(tmp_path)
    monkeypatch.setattr(ResearchLedger, "segment_bytes", 1024, raising=False)
    for i in range(3):
        ledger.append(f"entry_{i}", payload={"reason": "x" * 200})
    parts = [ledger.path, *(ledger.path.with_name(f"records.{i:06}.jsonl") for i in (2, 3))]
    assert all(p.exists() for p in parts)
    if damage == "partial":
        parts[-1].write_bytes(parts[-1].read_bytes()[:-1])
    elif damage == "tamper":
        parts[1].write_bytes(parts[1].read_bytes().replace(b"entry_1", b"entry_9"))
    else:
        parts[["first", "middle", "last"].index(damage)].unlink()
    with pytest.raises(LedgerCorruptError):
        ledger.verify()
    with pytest.raises(LedgerCorruptError):
        ledger.append("another")


@pytest.mark.parametrize("rollover", [True, False])
def test_append_rolls_back_on_metadata_failure(tmp_path, monkeypatch, rollover):
    import app.factor_research.ledger as module

    ledger = ResearchLedger(tmp_path)
    first = ledger.append("first")
    before = {p.name: p.read_bytes() for p in ledger.path.parent.iterdir()}
    if rollover:
        monkeypatch.setattr(ResearchLedger, "segment_bytes", 1024, raising=False)
    with monkeypatch.context() as patch:
        def fail(*args):
            raise OSError("head write interrupted")

        patch.setattr(module, "atomic_write_json", fail)
        with pytest.raises(OSError):
            ledger.append("second", payload={"reason": "x" * 200})
    assert {p.name: p.read_bytes() for p in ledger.path.parent.iterdir()} == before
    assert ledger.records() == [first]
    assert ledger.append("retry").sequence == 2
