"""Verify research-only archival against a disposable workbench."""

import importlib
import json
import shutil

import pytest
import test_register_r706_research_factor_set as history

from app.factor_research.fingerprints import hash_token, sha256_file
from app.factor_research.ledger import ResearchLedger
from app.factor_research.locking import atomic_write_json, atomic_write_sidecar
from app.factor_research.scoring_adapter import factor_set_to_scoring
from app.factor_research.sets import FactorSetStore

reg = history.reg
seeded = history.seeded
SET_ID = history.SET_ID
V12 = history.SET_DIR / "versions/v0012.json"


@pytest.fixture
def archive(monkeypatch):
    monkeypatch.syspath_prepend(str(history.DATA.parent / "scripts"))
    return importlib.import_module("register_r711_research_factor_set")


@pytest.fixture
def data(seeded):
    ledger = ResearchLedger(seeded)
    for version, relative in ((11, history.TARGET), (12, V12)):
        path = seeded / relative
        shutil.copy2(history.DATA / relative, path)
        atomic_write_sidecar(path)
        item = json.loads(path.read_bytes())
        ledger.append(
            "set_version_created",
            payload={
                "set_id": SET_ID,
                "set_version": version,
                "catalog_snapshot_id": item["catalog_snapshot_id"],
                "input_fingerprints": {"content_sha256": item["content_sha256"]},
            },
        )
    return seeded


def _publish(data, archive, monkeypatch, batch="r711", *, confirmation=False):
    _, studies = archive.BATCHES[batch]
    (name,) = studies
    runner, plan = data.parent / f"{batch}.py", data.parent / f"{batch}.md"
    runner.write_text("# fixture")
    plan.write_text("synthetic plan")
    design = {
        "plan": str(plan),
        "control_variant": "static13_cq",
        "candidate_binding": {
            "factor_id": batch + "_raw",
            "factor_direction": "high",
            "candidate_weight": 0.05,
            "variant": "fixture_variant",
            "formula": "fixture",
        },
        "score_diagnostics": {"windows": {}, "full_window": {"candidate_coverage": 0.75}},
        "score_fingerprint": "fixture",
    }
    binding = {"research_id": batch.upper(), "runner_sha256": hash_token(sha256_file(runner))}
    source = data / f"factor_research/research/{name}_result.json"
    prereg = source.with_name(f"{name}_preregistration.json")
    atomic_write_json(
        prereg,
        {
            **binding,
            "runner": str(runner),
            "parameters": design,
            "input_hashes": {batch + "_plan_sha256": hash_token(sha256_file(plan))},
        },
    )
    atomic_write_sidecar(prereg)
    binding["preregistration_sha256"] = hash_token(sha256_file(prereg))
    atomic_write_json(
        source,
        {
            **binding,
            "runner": str(runner),
            "gate_results": {
                "not_run_as_confirmation": not confirmation,
                "validation_status": "fixture_status",
            },
            "metrics": {"design": design, "train_comparison": {"selected": confirmation}},
        },
    )
    atomic_write_sidecar(source)
    _record(data, source, name, binding)
    monkeypatch.setitem(studies, name, binding["result_sha256"])


def _record(data, source, name, binding):
    relative = source.relative_to(data).as_posix()
    binding["result_sha256"] = hash_token(sha256_file(source))
    binding["evidence_sha256"] = [{"path": relative, "sha256": sha256_file(source)}]
    ResearchLedger(data).append(
        name + "_published",
        payload={
            "evidence_refs": [{"kind": "research_evidence", "path": relative}],
            "input_fingerprints": binding,
        },
    )


def _check(data, archive, batch, target):
    store = FactorSetStore(data)
    head, parent = store.head(SET_ID), store.load_version(SET_ID, 4)
    before = history._snapshot(data)
    scope = archive.register(data, batch=batch)
    assert history._snapshot(data) == before
    assert archive.register(data, batch=batch, write=True) == scope
    version = store.load_version(SET_ID, target)
    assert (
        version.parent_version == 4 and version.members == parent.members and version.scope == scope
    )
    assert store.head(SET_ID) == head and head.watch_version == 4 and head.active_version is None
    assert (
        factor_set_to_scoring(version, research_only=True).scoring
        == factor_set_to_scoring(parent, research_only=True).scoring
    )
    assert "1p5" not in str(scope) and "0.05" in scope["weight_semantics"]
    records = [r for r in store.ledger.records() if r.set_version == target]
    assert [r.operation for r in records] == ["set_version_created"] + [
        "research_variant_archived"
    ] * len(archive.BATCHES[batch][1])
    for record in records[1:]:
        item = json.loads((data / record.evidence_refs[0]["path"]).read_bytes())
        key = item["research_id"].lower()
        assert item["status"] == scope[key + "_status"] == record.verdict
        assert item["source"]["result_sha256"] == record.input_fingerprints["source_result_sha256"]
        assert item["source"]["record_id"] == record.input_fingerprints["source_record_id"]
        assert record.evidence_refs[1]["path"].endswith(f"/v{target:04d}.json")
    saved = history._snapshot(data)
    assert (
        archive.register(data, batch=batch, write=True) == scope
        and history._snapshot(data) == saved
    )
    assert archive.r708.shared.VERSION == 12 and 12 not in archive.r708.shared.FROZEN_VERSIONS
    return scope


def test_archive_preserves_watch_and_negative_evidence(data, archive, monkeypatch):
    _publish(data, archive, monkeypatch)
    ledger = ResearchLedger(data)
    original = ledger.path.read_bytes()
    monkeypatch.setattr(ResearchLedger, "segment_bytes", len(original))
    scope = _check(data, archive, "r711", 13)
    assert ledger.path.read_bytes() == original
    assert ledger.path.with_name("records.000002.jsonl").exists()
    assert scope["r711_control"] == "static13_cq" and scope["r711_status"] == "train_not_selected"
    assert all(
        key in scope["strategy_layer_rule"] for key in ("p10/c3", "EP off", "0.25", "corrected")
    )


@pytest.mark.parametrize("issue", ["unbound", "digest", "version", "candidate"])
def test_conflict_before_writes(data, archive, monkeypatch, issue):
    _publish(data, archive, monkeypatch)
    if issue in ("unbound", "digest"):
        studies = archive.BATCHES["r711"][1]
        monkeypatch.setitem(studies, next(iter(studies)), None if issue == "unbound" else "0" * 64)
    else:
        path = data / (
            V12 if issue == "version" else "factor_research/candidates/r711/r711_raw.json"
        )
        atomic_write_json(path, {})
        atomic_write_sidecar(path)
    before = history._snapshot(data)
    with pytest.raises(ValueError):
        archive.register(data, batch="r711", write=True)
    assert history._snapshot(data) == before


def _version_hash(data, target):
    return hash_token(sha256_file(data / history.SET_DIR / f"versions/v{target:04d}.json"))


def test_next_batch_needs_its_actual_predecessor(data, archive, monkeypatch):
    _publish(data, archive, monkeypatch)
    archive.register(data, batch="r711", write=True)
    _publish(data, archive, monkeypatch, "r712", confirmation=True)
    monkeypatch.setitem(archive.FROZEN, 13, "0" * 64)
    before = history._snapshot(data)
    with pytest.raises(ValueError, match="frozen v13"):
        archive.register(data, batch="r712", write=True)
    assert history._snapshot(data) == before
    monkeypatch.setitem(archive.FROZEN, 13, _version_hash(data, 13))
    scope = _check(data, archive, "r712", 14)
    assert scope["r712_control"] == "static13_cq" and scope["r712_status"] == "fixture_status"
    assert "r711_candidate" not in scope


def test_two_old_publications_are_separate_k7_trials(data, archive, monkeypatch):
    for target, batch in ((13, "r711"), (14, "r712")):
        _publish(data, archive, monkeypatch, batch)
        archive.register(data, batch=batch, write=True)
        monkeypatch.setitem(archive.FROZEN, target, _version_hash(data, target))
    for name in archive.BATCHES["r691_r694"][1]:
        source = data / f"factor_research/research/{name}_result.json"
        for path in (source, source.with_name(f"{name}_preregistration.json")):
            original = history.DATA / path.relative_to(data)
            shutil.copy2(original, path)
            shutil.copy2(str(original) + ".sha256", str(path) + ".sha256")
        result = json.loads(source.read_bytes())
        _record(
            data,
            source,
            name,
            {k: result[k] for k in ("research_id", "runner_sha256", "preregistration_sha256")},
        )
    scope = _check(data, archive, "r691_r694", 15)
    assert scope["r691_status"] == scope["r694_status"] == "train_not_selected"
    assert scope["r691_control"] == scope["r694_control"] != "static13_cq"
    assert "corrected" not in scope["strategy_layer_rule"]
    assert all(f"{rid}_raw high 0.05" in scope["weight_semantics"] for rid in ("r691", "r694"))
