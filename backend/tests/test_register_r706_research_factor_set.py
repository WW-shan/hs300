"""Registration must leave existing production and historical research inputs alone."""

import importlib
import json
import shutil
from pathlib import Path

import pytest
from test_register_r683_research_factor_set import DATA, SET_ID, _seed_register_data

from app.factor_research.fingerprints import content_hash, sha256_file
from app.factor_research.ledger import ResearchLedger
from app.factor_research.locking import atomic_write_sidecar
from app.factor_research.scoring_adapter import factor_set_to_scoring
from app.factor_research.sets import FactorSetStore

SET_DIR = Path(f"factor_research/sets/{SET_ID}")
TARGET = SET_DIR / "versions/v0011.json"
CANDIDATE = Path("factor_research/candidates/r705/r705_raw.json")
SOURCE = Path("factor_research/research/r705_capital_overhang_result.json")


@pytest.fixture
def reg(monkeypatch):
    monkeypatch.syspath_prepend(str(DATA.parent / "scripts"))
    return importlib.import_module("register_r706_research_factor_set")


@pytest.fixture
def seeded(reg, tmp_path):
    data = _seed_register_data(tmp_path)
    ledger = ResearchLedger(data)
    version = SET_DIR / "versions/v0010.json"
    shutil.copy2(DATA / version, data / version)
    (data / SET_DIR / "head.json").write_text(FactorSetStore(data).head(SET_ID).model_dump_json())
    for path in (data / SET_DIR).rglob("*.json"):
        atomic_write_sidecar(path)
    for path in (data / "factor_research/catalog").rglob("*.json"):
        atomic_write_sidecar(path)
    v10 = json.loads((data / version).read_bytes())
    ledger.append(
        "set_version_created",
        payload={
            "set_id": SET_ID,
            "set_version": 10,
            "catalog_snapshot_id": v10["catalog_snapshot_id"],
            "input_fingerprints": {"content_sha256": v10["content_sha256"]},
        },
    )
    for name in reg.STUDIES:
        for ext in ("result", "preregistration"):
            path = Path(f"factor_research/research/{name}_{ext}.json")
            shutil.copy2(DATA / path, data / path)
            shutil.copy2(str(DATA / path) + ".sha256", str(data / path) + ".sha256")
        relative = f"factor_research/research/{name}_result.json"
        source = json.loads((data / relative).read_bytes())
        ledger.append(
            name + "_published",
            payload={
                "evidence_refs": [{"kind": "research_evidence", "path": relative}],
                "input_fingerprints": {
                    "evidence_sha256": [{"path": relative, "sha256": sha256_file(data / relative)}],
                    "research_id": source["research_id"],
                    "result_sha256": reg.STUDIES[name],
                    "runner_sha256": source["runner_sha256"],
                    "preregistration_sha256": source["preregistration_sha256"],
                },
            },
        )
    return data


def _snapshot(data):
    return {
        p.relative_to(data): sha256_file(p)
        for p in (data / "factor_research").rglob("*")
        if p.is_file() and p.suffix != ".lock"
    }


def _reject_without_writes(reg, data):
    before = _snapshot(data)
    for write in (False, True):
        with pytest.raises((ValueError, FileNotFoundError, FileExistsError)):
            reg.register(data, write=write)
        assert _snapshot(data) == before


def test_research_archive_preserves_current_heads_and_scoring(reg, seeded):
    data = seeded
    store = FactorSetStore(data)
    parent = store.load_version(SET_ID, 4)
    base = data / "factor_research"
    before = _snapshot(data)
    preview = reg.register(data, write=False)
    assert _snapshot(data) == before
    assert not (base / "candidates").exists()
    reg.register(data, write=True)
    version = store.load_version(SET_ID, 11)
    assert version.parent_version == 4 and not store.stale_reasons(version)
    assert version.scope == preview
    assert version.scope["universe"] == "fixed_r661a_283"
    assert version.scope["historical_pit_claim"] == "false"
    assert version.scope["survivorship_bias"] == "acknowledged"
    assert "p10/c3" in version.scope["strategy_layer_rule"]
    assert "p15/c3" not in str(version.scope)
    assert version.members[:2] == parent.members
    low = version.members[2]
    assert low.factor_version == 1 and low.membership_status == "watch"
    assert low.evidence_refs[0]["sha256"] == sha256_file(
        data / "factor_research/research/r702_vol_regime_result.json"
    )
    assert (low.factor_id, low.direction, low.role, low.weight, low.research_only) == (
        "vol_regime_5_60",
        "low",
        "diagnostic",
        None,
        True,
    )
    assert (
        factor_set_to_scoring(version, research_only=True).scoring
        == factor_set_to_scoring(parent, research_only=True).scoring
    )
    with pytest.raises(ValueError, match="no active alpha"):
        factor_set_to_scoring(version)
    assert all(
        sha256_file(data / p) == digest for p, digest in before.items() if "ledger" not in p.parts
    )
    assert store.head(SET_ID).active_version is None
    records = [item for item in store.ledger.records() if item.set_version == 11]
    assert [item.factor_id for item in records[1:]] == [
        "r700_raw",
        "vol_regime_5_60",
        "r705_raw",
        "r706_raw",
    ]
    assert [item.operation for item in records] == ["set_version_created"] + [
        "research_variant_archived"
    ] * len(reg.STUDIES)
    assert records[0].input_fingerprints["content_sha256"] == version.content_sha256
    for record in records[1:]:
        ref, version_ref = record.input_fingerprints["evidence_sha256"]
        assert version_ref == {"path": TARGET.as_posix(), "sha256": sha256_file(data / TARGET)}
        assert record.evidence_refs[1]["path"] == TARGET.as_posix()
        path = data / ref["path"]
        assert sha256_file(path) == ref["sha256"]
        item = json.loads(path.read_bytes())
        assert item["id"] == record.factor_id and item["research_only"]
        assert record.input_fingerprints["source_record_id"] == item["source"]["record_id"]
        assert record.evidence_refs[0]["path"] == ref["path"]
        assert version.scope[item["research_id"].lower() + "_variant"] == item["variant"]
        assert item["construction"]["candidate_weight"] == 0.05
        assert item["coverage"]["full"] > 0
        if item["id"] == "r705_raw":
            assert item["coverage"]["full"] == 0.963004
            assert item["status"] == "train_not_selected"
        if item["id"] == "r706_raw":
            assert item["coverage"]["full"] == 0.878995
            assert item["construction"]["pit_status"] == "reconstruction_proxy"
            assert item["status"] == "train_not_selected"
        assert record.input_fingerprints["source_result_sha256"] in reg.STUDIES.values()
    published = _snapshot(data)
    assert reg.register(data, write=False) == reg.register(data, write=True) == preview
    assert _snapshot(data) == published
    assert [item for item in store.ledger.records() if item.set_version == 11] == records


def test_changed_source_is_rejected_before_any_write(reg, seeded):
    bad = seeded / "factor_research/research/r700_volume_response_result.json"
    bad.write_bytes(bad.read_bytes() + b" ")
    with pytest.raises(ValueError, match="r700"):
        reg.register(seeded, write=True)
    assert not (seeded / "factor_research/candidates").exists()
    assert not any(r.set_version == 11 for r in ResearchLedger(seeded).records())


def test_changed_resolver_cannot_rebind_frozen_catalog_entry(reg, seeded):
    taxonomy = seeded / "factor_research/catalog/field_taxonomy.json"
    payload = json.loads(taxonomy.read_bytes())
    payload["records"].append({"factor_id": "vol_regime_5_60", "data_class": "price"})
    taxonomy.write_text(json.dumps(payload))
    atomic_write_sidecar(taxonomy)
    _reject_without_writes(reg, seeded)


@pytest.mark.parametrize(
    "path",
    [
        SOURCE,
        SOURCE.with_name("r705_capital_overhang_preregistration.json"),
        SET_DIR / "versions/v0010.json",
        Path("factor_research/ledger/head.json"),
    ],
)
def test_rejects_bad_input_sidecars(reg, seeded, path):
    side = (seeded / path).with_suffix(path.suffix + ".sha256")
    side.write_text(side.read_text().split()[0] + "  wrong.json\n")
    _reject_without_writes(reg, seeded)


def test_missing_frozen_version_is_rejected(reg, seeded):
    (seeded / SET_DIR / "versions/v0009.json").unlink()
    _reject_without_writes(reg, seeded)


@pytest.mark.parametrize("path", [CANDIDATE, TARGET])
@pytest.mark.parametrize("only_sidecar", [True, False])
def test_preexisting_conflicts_do_not_leave_earlier_candidates(reg, seeded, path, only_sidecar):
    target = seeded / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("{}")
    atomic_write_sidecar(target)
    if only_sidecar:
        target.unlink()
    _reject_without_writes(reg, seeded)


@pytest.mark.parametrize("path", [CANDIDATE, TARGET])
def test_rejects_corrupt_output_sidecars_before_recovering_others(reg, seeded, path):
    reg.register(seeded, write=True)
    (seeded / "factor_research/candidates/r700/r700_raw.json.sha256").unlink()
    (seeded / path).with_suffix(".json.sha256").write_text("0" * 64 + "  " + path.name + "\n")
    _reject_without_writes(reg, seeded)


@pytest.mark.parametrize("version", [10, 11])
def test_duplicate_creation_record_is_rejected(reg, seeded, version):
    if version == 11:
        reg.register(seeded, write=True)
    ResearchLedger(seeded).append(
        "set_version_created",
        payload={
            "set_id": SET_ID,
            "set_version": version,
            "input_fingerprints": {"content_sha256": "wrong"},
        },
    )
    _reject_without_writes(reg, seeded)


def test_version_content_must_match_original_ledger_commitment(reg, seeded):
    reg.register(seeded, write=True)
    path = seeded / TARGET
    version = json.loads(path.read_bytes())
    version["created_at"] = "2000-01-01T00:00:00Z"
    version["content_sha256"] = content_hash(version, "content_sha256")
    path.write_text(json.dumps(version))
    atomic_write_sidecar(path)
    assert FactorSetStore(seeded).load_version(SET_ID, 11).created_at == version["created_at"]
    _reject_without_writes(reg, seeded)


@pytest.mark.parametrize("missing", [False, True])
def test_archived_candidate_bytes_must_match_ledger_even_with_valid_json(reg, seeded, missing):
    reg.register(seeded, write=True)
    path = seeded / CANDIDATE
    if missing:
        path.unlink()
        path.with_suffix(".json.sha256").unlink()
    else:
        path.write_bytes(path.read_bytes() + b" ")
        atomic_write_sidecar(path)
    _reject_without_writes(reg, seeded)


def test_multiple_publications_are_rejected(reg, seeded):
    ResearchLedger(seeded).append("r705_capital_overhang_published")
    _reject_without_writes(reg, seeded)


def test_unrelated_ledger_record_cannot_claim_same_source_result(reg, seeded):
    ResearchLedger(seeded).append(
        "other_publication",
        payload={"evidence_refs": [{"kind": "research_evidence", "path": SOURCE.as_posix()}]},
    )
    _reject_without_writes(reg, seeded)


def test_source_record_must_bind_the_result_path(reg, seeded):
    ledger = ResearchLedger(seeded)
    source = ledger.records()[-1]
    # Replace just the final synthetic publication with the same result digest but wrong evidence.
    ledger.path.write_bytes(b"".join(ledger.path.read_bytes().splitlines(keepends=True)[:-1]))
    # Discard the synthetic head too, so the replacement starts from a consistent prefix.
    ledger.head_path.unlink()
    ledger.refresh_sidecars()
    ledger.append(
        source.operation,
        payload={
            "input_fingerprints": source.input_fingerprints,
            "evidence_refs": [{"kind": "research_evidence", "path": "other.json"}],
        },
    )
    _reject_without_writes(reg, seeded)


def test_cannot_claim_candidate_already_bound_to_different_operation(reg, seeded):
    ResearchLedger(seeded).append(
        "other_publication",
        payload={
            "evidence_refs": [{"kind": "research_candidate", "path": CANDIDATE.as_posix()}],
        },
    )
    _reject_without_writes(reg, seeded)


def test_mismatched_existing_version_is_rejected_before_creating_files(reg, seeded):
    store = FactorSetStore(seeded)
    parent = store.load_version(SET_ID, 4)
    store.create_version(
        SET_ID, parent.members, 4, store._head_token(store.head(SET_ID)), "another study"
    )
    _reject_without_writes(reg, seeded)


@pytest.mark.parametrize("conflict", [False, True])
def test_interrupted_archive_only_resumes_matching_records(reg, seeded, monkeypatch, conflict):
    append = ResearchLedger.append

    def interrupt(ledger, operation, *, payload, **kwargs):
        if operation == "research_variant_archived" and payload["factor_id"] == "vol_regime_5_60":
            raise InterruptedError
        return append(ledger, operation, payload=payload, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(ResearchLedger, "append", interrupt)
        with pytest.raises(InterruptedError):
            reg.register(seeded, write=True)
    ledger = ResearchLedger(seeded)
    prior = ledger.records()
    assert [x.factor_id for x in prior if x.set_version == 11] == [None, "r700_raw"]
    if conflict:
        ledger.append(
            "research_variant_archived",
            payload={
                "set_id": SET_ID,
                "set_version": 11,
                "factor_id": "r705_raw",
                "reason": "conflict",
            },
        )
        _reject_without_writes(reg, seeded)
        return
    for path in (TARGET, CANDIDATE):
        (seeded / path).with_suffix(".json.sha256").unlink()
    before = _snapshot(seeded)
    reg.register(seeded, write=False)
    assert _snapshot(seeded) == before
    reg.register(seeded, write=True)
    assert ledger.records()[: len(prior)] == prior
    assert len([x for x in ledger.records() if x.set_version == 11]) == len(reg.STUDIES) + 1
    for path in (TARGET, CANDIDATE):
        assert (seeded / path).with_suffix(".json.sha256").read_text().split() == [
            sha256_file(seeded / path).removeprefix("sha256:"),
            path.name,
        ]
