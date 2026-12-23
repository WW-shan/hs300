from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import audit_research_ledger_evidence as ledger  # noqa: E402


def test_external_snapshot_binds_both_file_and_named_sidecar(tmp_path: Path) -> None:
    path = tmp_path / "factor_research/research/r560f_event_drift_confirmation_event_rows.parquet"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"fixture")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    sidecar = path.with_suffix(".parquet.sha256")
    relative = path.relative_to(tmp_path).as_posix()
    record = SimpleNamespace(
        model_dump=lambda **_: {
            "sequence": 106,
            "record_id": "fixture",
            "operation": "audit",
            "input_fingerprints": {"evidence_sha256": [{"path": relative, "sha256": digest}]},
            "evidence_refs": [{"path": relative}],
        }
    )

    def check(**options):
        return ledger.audit_record(
            record, data_dir=tmp_path, runner_index={}, prereg_index={}, superseded_ids=set(), **options
        )

    assert check()["disposition"] == "unresolved"
    sidecar.write_text(f"{digest}  wrong.parquet\n")
    assert check()["disposition"] == "unresolved"
    assert check()["evidence_failures"] == [f"{relative}:sidecar_stale"]
    sidecar.write_text(f"{digest}  {path.name}\n")
    assert check()["status"] == "ok"
    path.write_bytes(b"changed")
    assert check()["status"] == "stale"
    path.unlink()
    assert check()["status"] == "missing"
    assert check(tracked_only=True)["status"] == "missing"
    assert ledger._resolve_evidence_path("../outside", tmp_path) is None


def test_ci_only_accepts_the_named_runtime_artifact_with_its_exact_sidecar(tmp_path: Path) -> None:
    relative = "factor_research/research/r560f_event_drift_confirmation_event_rows.parquet"
    path = tmp_path / relative
    path.parent.mkdir(parents=True)
    sidecar = path.with_suffix(".parquet.sha256")
    digest = hashlib.sha256(b"fixture").hexdigest()
    record = SimpleNamespace(
        model_dump=lambda **_: {
            "sequence": 106,
            "record_id": "lr_50b7e6d326126c3a56ed4572",
            "input_fingerprints": {"evidence_sha256": [{"path": relative, "sha256": digest}]},
            "evidence_refs": [{"path": relative}],
        }
    )

    def check(tracked_only=True):
        return ledger.audit_record(
            record, data_dir=tmp_path, runner_index={}, prereg_index={}, superseded_ids=set(),
            tracked_only=tracked_only,
        )

    assert check()["disposition"] == "unresolved"
    sidecar.write_text(f"{digest}  wrong.parquet\n")
    assert check()["disposition"] == "unresolved"
    sidecar.write_text(f"{'0' * 64}  {path.name}\n")
    assert check()["disposition"] == "unresolved"
    sidecar.write_text(f"{digest}  {path.name}\n")
    assert check()["status"] == "sidecar_only"
    assert check(False)["status"] == "missing"
    path.write_bytes(b"drift")
    assert check()["status"] == "stale"


@pytest.fixture
def external_snapshot(tmp_path: Path, monkeypatch) -> Path:
    monkeypatch.setattr(ledger, "SCRIPTS", tmp_path / "scripts")
    root = tmp_path / "snapshot"
    root.mkdir()
    (root / "ok.json").write_bytes(b"ok")
    digest = hashlib.sha256(b"ok").hexdigest()
    (root / "ok.json.sha256").write_text(f"{digest}  ok.json\n")
    return root


@pytest.mark.parametrize(
    ("fingerprints", "refs"),
    [
        ({"evidence_sha256": [{"path": "bad.json", "sha256": "bad"}]}, []),
        ({"evidence_sha256": [{"path": "../outside", "sha256": "a" * 64}]}, []),
        ({"evidence_sha256": [{"sha256": "a" * 64}]}, []),
        ({"evidence_sha256": [None]}, []),
        ({"evidence_sha256": "wrong"}, []),
        ({"runner_sha256": ""}, []),
        ({"preregistration_sha256": "bad"}, []),
        ({"result_sha256": None}, []),
        ({"markdown_sha256": ""}, []),
        ({"output_sha256": "bad"}, []),
        ({}, [{"path": "../outside"}]),
        ({}, [{"path": "bad.json", "sha256": "malformed"}]),
    ],
)
def test_check_rejects_explicit_invalid_evidence_alongside_valid_sibling(
    external_snapshot: Path, capsys, fingerprints, refs
) -> None:
    valid = {"path": "ok.json", "sha256": hashlib.sha256(b"ok").hexdigest()}
    entries = fingerprints.setdefault("evidence_sha256", [])
    if isinstance(entries, list):
        entries.insert(0, valid)
    ledger.ResearchLedger(external_snapshot).append(
        "audit", payload={"input_fingerprints": fingerprints, "evidence_refs": [valid, *refs]}
    )
    assert ledger.main(["--data-dir", str(external_snapshot), "--check"]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["unresolved"] == [1]
    assert result["evidence_failures"]


def test_external_data_root_has_canonical_paths_and_legacy_absence_is_allowed(
    external_snapshot: Path, capsys
) -> None:
    prereg = external_snapshot / "factor_research/research/a_preregistration.json"
    prereg.parent.mkdir(parents=True)
    prereg.write_bytes(b"prereg")
    ledger.ResearchLedger(external_snapshot).append(
        "audit",
        payload={
            "input_fingerprints": {"preregistration_sha256": hashlib.sha256(b"prereg").hexdigest()},
            "evidence_refs": [{"path": "ok.json"}],
        },
    )
    assert ledger.main(["--check", "--data-dir", str(external_snapshot)]) == 0
    assert json.loads(capsys.readouterr().out)["unverifiable"] == [1]
    row = ledger.audit(external_snapshot)["records"][0]
    assert row["preregistration"]["locations"] == [
        "data/factor_research/research/a_preregistration.json"
    ]


def test_check_does_not_publish_or_overwrite_existing_files(
    tmp_path: Path, capsys, monkeypatch
) -> None:
    minimal = {
        "generated_at": "fixture",
        "records": [
            {
                "sequence": 106,
                "disposition": "unresolved",
                "evidence_failures": ["detail.parquet:missing"],
            }
        ],
        "summary": {
            "records": 1,
            "fully_ok": 0,
            "unresolved": [106],
            "legacy_verified": 0,
            "no_evidence_recorded": 0,
            "superseded": [],
            "known_historical_gap": [],
            "unverifiable": [],
            "by_status": {"missing": 1},
        },
    }
    monkeypatch.setattr(ledger, "audit", lambda data_dir, **kwargs: minimal)
    monkeypatch.setattr(ledger, "RESEARCH", tmp_path)
    assert ledger.main(["--check"]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["output"] is None and "detail.parquet:missing" in report["evidence_failures"]
    assert list(tmp_path.iterdir()) == []
    output = tmp_path / "out.json"
    assert ledger.main(["--output", str(output)]) == 1
    assert json.loads(output.read_bytes()) == minimal
    previous = output.read_bytes()
    minimal["generated_at"] = "changed"
    with pytest.raises(FileExistsError):
        ledger.main(["--output", str(output)])
    assert output.read_bytes() == previous


def test_r629_ledger_runner_hashes_use_only_exact_attested_compatibility() -> None:
    report = ledger.audit()
    by_sequence = {row["sequence"]: row for row in report["records"]}
    expected = {
        279: (
            "scripts/research_r629c_coverage_irreparability_and_status.py",
            "afb4490a180f10a24cc6401ae2b0e0ae9eaf7e5079a12e3595fc754c8dff8e85",
            "R629C",
        ),
        280: (
            "scripts/research_r629_coverage_irreparability_and_status.py",
            "947116febcf7a197d55acf78fdd5779a462ba08f1caffa6112561f17c1640be6",
            "R629",
        ),
    }
    for sequence, (runner_path, historical_sha256, research_id) in expected.items():
        row = by_sequence[sequence]
        assert row["research_id"] == research_id
        assert row["status"] == "ok"
        assert row["disposition"] == "ok"
        assert row["runner"] == {
            "status": "attested_compatibility",
            "sha256": historical_sha256,
            "runner": runner_path,
            "research_id": research_id,
            "current_sha256": hashlib.sha256((ROOT / runner_path).read_bytes()).hexdigest(),
            "attestation": ledger.PYTHON311_RUNNER_COMPATIBILITY_ATTESTATION,
        }

    records = ledger.ResearchLedger(ledger.DATA).records()
    record = next(item for item in records if item.sequence == 280)
    payload = record.model_dump(mode="json")
    payload["input_fingerprints"]["runner_sha256"] = "f" * 64
    arbitrary_drift = SimpleNamespace(model_dump=lambda **_: payload)
    runner_index = ledger._build_digest_index(ledger._iter_files(ledger.SCRIPTS, "*.py"))
    prereg_index = ledger._build_digest_index(
        (
            path
            for root in ledger.PREREG_ROOTS
            for path in ledger._iter_files(
                ledger.DATA / root.relative_to(ledger.DATA), "*preregistration*.json"
            )
        ),
        root=ledger.DATA,
        canonical_data_prefix=True,
    )
    superseded_ids = {str(item.supersedes_record_id) for item in records if item.supersedes_record_id}
    row = ledger.audit_record(
        arbitrary_drift,
        runner_index=runner_index,
        prereg_index=prereg_index,
        superseded_ids=superseded_ids,
        data_dir=ledger.DATA,
        attested_runner_index=ledger._build_attested_runner_index(),
    )
    assert row["runner"]["status"] == "drift"
    assert row["status"] == "auxiliary_drift"
    assert row["disposition"] == "unresolved"

    payload["input_fingerprints"]["runner_sha256"] = expected[280][1]
    payload["input_fingerprints"]["research_id"] = "R999"
    unrelated_record = SimpleNamespace(model_dump=lambda **_: payload)
    unrelated = ledger.audit_record(
        unrelated_record,
        runner_index=runner_index,
        prereg_index=prereg_index,
        superseded_ids=superseded_ids,
        data_dir=ledger.DATA,
        attested_runner_index=ledger._build_attested_runner_index(),
    )
    assert unrelated["runner"]["status"] == "drift"
    assert unrelated["status"] == "auxiliary_drift"
    assert unrelated["disposition"] == "unresolved"
