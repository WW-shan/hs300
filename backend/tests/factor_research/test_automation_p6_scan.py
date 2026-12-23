from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
import sys
from pathlib import Path

import pytest

from app.factor_research.automation import (
    assert_portfolio_candidates_admitted,
    audit_research_bindings,
    automation_research_id,
)
from app.factor_research.ledger import ResearchLedger

ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / "data"
AUTOMATION = DATA / "factor_research" / "automation"
SCRIPT = ROOT / "scripts" / "research_factor_automation_p6.py"


def _latest() -> dict:
    return json.loads((AUTOMATION / "latest.json").read_text(encoding="utf-8"))


def _latest_payload() -> tuple[dict, dict]:
    latest = _latest()
    run = json.loads((DATA / latest["run_json"]).read_text(encoding="utf-8"))
    return latest, run


def _output_hashes(data_dir: Path) -> dict[Path, str]:
    root = data_dir / "factor_research"
    return {
        path.relative_to(root): hashlib.sha256(path.read_bytes()).hexdigest()
        for directory in ("automation", "ledger")
        for path in (root / directory).rglob("*")
        if path.is_file()
    }


def _p6_module():
    spec = importlib.util.spec_from_file_location("research_factor_automation_p6", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_latest_audit_uses_generated_at_not_directory_order(tmp_path: Path) -> None:
    audits = tmp_path / "factor_research" / "audits"
    newest_id = "sha256:" + "0" * 64
    older_id = "sha256:" + "f" * 64
    for directory, audit_id, generated_at in (
        (newest_id.removeprefix("sha256:"), newest_id, "2026-11-11T00:00:00Z"),
        (older_id.removeprefix("sha256:"), older_id, "2026-11-10T00:00:00Z"),
    ):
        root = audits / directory
        root.mkdir(parents=True)
        (root / "manifest.json").write_text(
            json.dumps({"audit_id": audit_id, "generated_at": generated_at}),
            encoding="utf-8",
        )
        (root / "findings.json").write_text("{}", encoding="utf-8")

    selected = _p6_module()._latest_audit(tmp_path)

    assert selected is not None
    assert selected["manifest"]["audit_id"] == newest_id


def _write_audit_fixture(
    root: Path, *, audit_id: str, generated_at: str, config_id: str
) -> None:
    directory = root / "factor_research" / "audits" / audit_id.removeprefix("sha256:")
    directory.mkdir(parents=True)
    manifest = {
        "schema_version": 1,
        "audit_id": audit_id,
        "generated_at": generated_at,
        "input_fingerprints": {
            "ext_data": {
                "config_path": f"ext_data/{config_id}/config.json",
                "config_sha256": "sha256:" + "a" * 64,
                "timeseries_path": f"ext_data/{config_id}/timeseries",
                "partition_count": 1,
                "last_partition": "date=2026-11-20",
            }
        },
    }
    (directory / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    (directory / "findings.json").write_text("{}", encoding="utf-8")


def test_latest_audits_are_selected_independently_by_config(tmp_path: Path) -> None:
    _write_audit_fixture(
        tmp_path,
        audit_id="sha256:" + "0" * 64,
        generated_at="2026-11-10T00:00:00Z",
        config_id="a",
    )
    _write_audit_fixture(
        tmp_path,
        audit_id="sha256:" + "1" * 64,
        generated_at="2026-11-11T00:00:00Z",
        config_id="a",
    )
    _write_audit_fixture(
        tmp_path,
        audit_id="sha256:" + "2" * 64,
        generated_at="2026-11-09T00:00:00Z",
        config_id="b",
    )

    audits = _p6_module()._latest_audits(tmp_path)

    assert set(audits) == {"a", "b"}
    assert audits["a"]["manifest"]["audit_id"] == "sha256:" + "1" * 64
    assert audits["b"]["manifest"]["audit_id"] == "sha256:" + "2" * 64


def test_published_p6_result_is_complete_and_watch_only() -> None:
    latest, payload = _latest_payload()

    assert latest["research_id"] == payload["research_id"]
    assert automation_research_id(payload) == payload["research_id"]
    assert payload["summary"]["active_version"] is None
    assert payload["summary"]["orders_generated"] is False
    assert payload["classification"]["unclassified_factor_ids"] == []
    assert [item["name"] for item in payload["ledger_bindings"]] == [
        "p1",
        "p2",
        "p3",
        "p4",
        "p5",
        "p8",
        "p9",
    ]
    p8 = next(item for item in payload["ledger_bindings"] if item["name"] == "p8")
    assert p8["research_id"] == "sha256:448cbd37b4faefc94025243be86b496779fcf649273d2e15b1a1835a42874038"
    p9 = next(item for item in payload["ledger_bindings"] if item["name"] == "p9")
    assert p9["research_id"] == "sha256:0dbe733ab7536387ef274964acca94238efd4ccc5acde3ef0909d2e2f6eda314"
    assert latest["ledger_record_id"].startswith("lr_")


def _isolated_runner(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    runner = _p6_module()
    # Route every write through the real runner under tmp_path. Preserve the
    # checkout's read-only input paths, including the original ledger bindings.
    runner.DATA = tmp_path
    runner.AUTOMATION_DIR = tmp_path / "factor_research" / "automation"
    runner.LATEST_PATH = runner.AUTOMATION_DIR / "latest.json"
    for name in (
        "load_latest_catalog",
        "load_parameter_registry",
        "load_threshold_registry",
        "audit_research_bindings",
        "_latest_audits",
        "_latest_audit",
        "_extension_config_sha256s",
    ):
        reader = getattr(runner, name)
        setattr(runner, name, lambda _, *args, read=reader: read(DATA, *args))
    extended_pit = Path("factor_research/research/r436_extended_financial_pit_2026-11-22.json")
    if (DATA / extended_pit).exists():
        (tmp_path / extended_pit).parent.mkdir(parents=True)
        shutil.copyfile(DATA / extended_pit, tmp_path / extended_pit)
    monkeypatch.setattr(sys, "argv", [str(SCRIPT)])
    runner.utc_now = iter(["2026-12-10T00:00:00Z", "2026-12-11T00:00:00Z"]).__next__
    return runner


def _assert_p6_replay(runner, first: dict, published: dict) -> None:
    for field in (
        "catalog",
        "catalog_delta",
        "registries",
        "classification",
        "ledger_bindings",
        "window_families",
        "threshold_families",
        "coverage",
    ):
        assert first[field] == published[field]

    # A checkout may lack live extension partitions. Only changes to the
    # extension inputs can explain a new ID for this frozen research chain.
    audits = runner._latest_audits(DATA)
    configs = runner._extension_config_sha256s(DATA, audits)
    historical = published["audit"]["audits"]
    assert audits.keys() == historical.keys()
    same_inputs = all(
        configs[name] == historical[name]["current_config_sha256"]
        and audit["dataset_state"]["partition_count"] == historical[name]["current_partition_count"]
        and audit["dataset_state"]["last_partition"] == historical[name]["current_last_partition"]
        and audit["dataset_state"]["expected_timeseries_path"]
        == historical[name]["expected_timeseries_path"]
        for name, audit in audits.items()
    )
    assert (first["research_id"] == published["research_id"]) is same_inputs


def test_p6_rerun_does_not_change_outputs_or_ledger(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = _isolated_runner(tmp_path, monkeypatch)
    latest, published = _latest_payload()
    assert automation_research_id(published) == latest["research_id"]

    # Verify the historical chain once. Each input binding otherwise decodes
    # the entire ledger twice. The temporary ledger must always read from disk.
    records = ResearchLedger.records
    frozen = ResearchLedger(DATA).records()
    monkeypatch.setattr(
        ResearchLedger,
        "records",
        lambda ledger: frozen if ledger.data_dir == DATA else records(ledger),
    )
    [binding] = audit_research_bindings(
        DATA,
        [
            {
                "name": "p6",
                "operation": runner.OPERATION,
                "research_id": latest["research_id"],
                "evidence_paths": [DATA / latest["run_json"], DATA / latest["run_markdown"]],
            }
        ],
    )
    assert binding["record_id"] == latest["ledger_record_id"]
    assert binding["record_hash"] == latest["ledger_record_hash"]

    # Seed historical evidence independently of local extension availability.
    _, run_json, run_md = runner._publish_run(published)
    runner._publish_latest(published, run_json, run_md, binding)
    assert runner.LATEST_PATH.read_bytes() == (AUTOMATION / "latest.json").read_bytes()

    assert runner.main() == 0
    first = runner._previous_payload(tmp_path)
    assert first is not None
    assert automation_research_id(first) == first["research_id"]
    assert run_json.read_bytes() == (DATA / latest["run_json"]).read_bytes()
    assert run_md.read_bytes() == (DATA / latest["run_markdown"]).read_bytes()
    _assert_p6_replay(runner, first, published)
    [record] = ResearchLedger(tmp_path).records()
    assert record.input_fingerprints["research_id"] == first["research_id"]
    pointer = runner._load_json(runner.LATEST_PATH)
    assert record.record_hash == pointer["ledger_record_hash"]
    assert record.record_id == pointer["ledger_record_id"]
    before = _output_hashes(tmp_path)

    assert runner.main() == 0
    assert _output_hashes(tmp_path) == before


def test_p6_admission_guard_accepts_ready_and_rejects_blocked_factor() -> None:
    _latest, payload = _latest_payload()
    ready = next(
        factor_id
        for factor_id, row in payload["admission"].items()
        if row["portfolio_ready"] is True
    )
    blocked = next(
        factor_id
        for factor_id, row in payload["admission"].items()
        if row["portfolio_ready"] is False
    )

    admitted = assert_portfolio_candidates_admitted(DATA, [ready])
    assert admitted["research_id"] == payload["research_id"]
    with pytest.raises(ValueError, match="portfolio admission rejected"):
        assert_portfolio_candidates_admitted(DATA, [blocked])


def test_optional_research_admission_rejects_non_r418_factor() -> None:
    from app.factor_research.automation import assert_portfolio_candidates_admitted

    _latest, payload = _latest_payload()
    blocked = next(
        factor_id
        for factor_id, row in payload["admission"].items()
        if row["portfolio_ready"] is True
    )
    with pytest.raises(ValueError, match="research admission rejected"):
        assert_portfolio_candidates_admitted(
            DATA,
            [blocked],
            require_research_admission=True,
        )


def test_optional_research_admission_accepts_r418_admitted_factor(tmp_path: Path) -> None:
    from app.factor_research.automation import assert_portfolio_candidates_admitted

    factor_id = "factor_research_admitted"
    payload = {
        "catalog": {"snapshot_id": "sha256:" + "a" * 64},
        "admission": {
            factor_id: {"portfolio_ready": True, "reasons": []},
        },
    }
    research_id = automation_research_id(payload)
    payload["research_id"] = research_id
    run_relative = (
        "factor_research/automation/runs/"
        f"{research_id.removeprefix('sha256:')}.json"
    )
    run_path = tmp_path / run_relative
    run_path.parent.mkdir(parents=True)
    run_path.write_text(json.dumps(payload), encoding="utf-8")
    latest_path = tmp_path / "factor_research" / "automation" / "latest.json"
    latest_path.parent.mkdir(parents=True, exist_ok=True)
    latest_path.write_text(
        json.dumps({"research_id": research_id, "run_json": run_relative}),
        encoding="utf-8",
    )
    audit_path = (
        tmp_path
        / "factor_research"
        / "research"
        / "r418_factor_admission_audit_2026-11-22.json"
    )
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    audit_path.write_text(json.dumps({"admitted": [factor_id]}), encoding="utf-8")

    result = assert_portfolio_candidates_admitted(
        tmp_path,
        [factor_id],
        require_research_admission=True,
    )
    assert result["research_admitted"] is True
    assert result["research_id"] == research_id
