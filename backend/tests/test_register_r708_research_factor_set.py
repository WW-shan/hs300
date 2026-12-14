"""Exercise R708 registration against a temporary workbench and synthetic publication."""

import importlib
import json
import shutil
from pathlib import Path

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
TARGET = history.SET_DIR / "versions/v0012.json"
CANDIDATE = Path("factor_research/candidates/r708/r708_raw.json")
SOURCE = Path("factor_research/research/r708_margin_flow_result.json")


@pytest.fixture
def archive(monkeypatch):
    monkeypatch.syspath_prepend(str(history.DATA.parent / "scripts"))
    return importlib.import_module("register_r708_research_factor_set")


@pytest.fixture
def data(seeded, archive, monkeypatch):
    ledger = ResearchLedger(seeded)
    path = seeded / history.TARGET
    shutil.copy2(history.DATA / history.TARGET, path)
    atomic_write_sidecar(path)
    version = json.loads(path.read_bytes())
    ledger.append(
        "set_version_created",
        payload={
            "set_id": SET_ID,
            "set_version": 11,
            "catalog_snapshot_id": version["catalog_snapshot_id"],
            "input_fingerprints": {"content_sha256": version["content_sha256"]},
        },
    )
    runner, plan = seeded.parent / "runner.py", seeded.parent / "plan.md"
    runner.write_text("# fixture")
    plan.write_text("synthetic plan")
    design = {
        "plan": str(plan),
        "candidate_binding": {
            "factor_id": "r708_raw",
            "factor_direction": "low",
            "candidate_weight": 0.05,
            "variant": "static13_cq_margin_flow_low_w0p05",
            "formula": "margin purchases / turnover",
        },
        "score_diagnostics": {"windows": {}, "full_window": {"candidate_coverage": 0.75}},
        "score_fingerprint": "fixture",
    }
    binding = {"research_id": "R708", "runner_sha256": hash_token(sha256_file(runner))}
    source = seeded / SOURCE
    prereg = source.with_name("r708_margin_flow_preregistration.json")
    atomic_write_json(
        prereg,
        {
            **binding,
            "runner": str(runner),
            "parameters": design,
            "input_hashes": {"r708_plan_sha256": hash_token(sha256_file(plan))},
        },
    )
    atomic_write_sidecar(prereg)
    binding["preregistration_sha256"] = hash_token(sha256_file(prereg))
    atomic_write_json(
        source,
        {
            **binding,
            "runner": str(runner),
            "gate_results": {"not_run_as_confirmation": True},
            "metrics": {"design": design, "train_comparison": {"selected": False}},
        },
    )
    atomic_write_sidecar(source)
    binding["result_sha256"] = hash_token(sha256_file(source))
    binding["evidence_sha256"] = [{"path": SOURCE.as_posix(), "sha256": sha256_file(source)}]
    ledger.append(
        "r708_margin_flow_published",
        payload={
            "evidence_refs": [{"kind": "research_evidence", "path": SOURCE.as_posix()}],
            "input_fingerprints": binding,
        },
    )
    monkeypatch.setattr(archive, "RESULT_SHA256", binding["result_sha256"])
    return seeded


def test_v12_only_archives_static_candidate_and_keeps_watch_scoring(archive, data, reg):
    store = FactorSetStore(data)
    head, parent = store.head(SET_ID), store.load_version(SET_ID, 4)
    before = history._snapshot(data)
    scope = archive.register(data)
    assert history._snapshot(data) == before
    assert archive.register(data, write=True) == scope
    v12 = store.load_version(SET_ID, 12)
    assert v12.parent_version == 4 and v12.members == parent.members and v12.scope == scope
    assert store.head(SET_ID) == head and head.watch_version == 4 and head.active_version is None
    assert (
        factor_set_to_scoring(v12, research_only=True).scoring
        == factor_set_to_scoring(parent, research_only=True).scoring
    )
    assert scope["r708_candidate"] == CANDIDATE.as_posix()
    assert scope["r708_control"] == "static13_cq"
    assert all(key in scope["strategy_layer_rule"] for key in ("p10/c3", "EP off", "0.25"))
    assert "0.05" in scope["weight_semantics"] and "1p5" not in str(scope)
    item = json.loads((data / CANDIDATE).read_bytes())
    assert (item["id"], item["direction"], item["status"]) == (
        "r708_raw",
        "low",
        "train_not_selected",
    )
    created, record = [r for r in store.ledger.records() if r.set_version == 12]
    assert created.operation == "set_version_created"
    assert record.operation == "research_variant_archived" and record.factor_id == "r708_raw"
    assert record.evidence_refs[1]["path"] == TARGET.as_posix()
    assert record.input_fingerprints["source_result_sha256"] == archive.RESULT_SHA256
    assert reg.VERSION == 11 and 11 not in reg.FROZEN_VERSIONS
    saved = history._snapshot(data)
    assert archive.register(data, write=True) == scope and history._snapshot(data) == saved


@pytest.mark.parametrize("digest", [None, "0" * 64])
def test_unbound_result_cannot_write(data, archive, monkeypatch, digest):
    monkeypatch.setattr(archive, "RESULT_SHA256", digest)
    history._reject_without_writes(archive, data)


@pytest.mark.parametrize("relative", [history.TARGET, TARGET, CANDIDATE])
def test_conflict_before_write(data, archive, relative):
    atomic_write_json(data / relative, {})
    atomic_write_sidecar(data / relative)
    history._reject_without_writes(archive, data)


def test_partial_archive_recovers_missing_sidecars_then_rejects_tampering(
    data, archive, monkeypatch
):
    append = ResearchLedger.append

    def stop(ledger, operation, **kwargs):
        if operation == "research_variant_archived":
            raise InterruptedError
        return append(ledger, operation, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(ResearchLedger, "append", stop)
        with pytest.raises(InterruptedError):
            archive.register(data, write=True)
    for path in (TARGET, CANDIDATE):
        (data / path).with_suffix(".json.sha256").unlink()
    archive.register(data, write=True)
    assert len([r for r in ResearchLedger(data).records() if r.set_version == 12]) == 2
    for path in (TARGET, CANDIDATE):
        assert (data / path).with_suffix(".json.sha256").is_file()
    candidate = data / CANDIDATE
    candidate.write_bytes(candidate.read_bytes() + b" ")
    atomic_write_sidecar(candidate)
    history._reject_without_writes(archive, data)
