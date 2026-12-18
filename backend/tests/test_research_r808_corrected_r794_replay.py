from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/research_r808_corrected_r794_replay.py"


def module() -> Any:
    spec = importlib.util.spec_from_file_location("r808_corrected_replay_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def test_configure_uses_a_disjoint_research_and_output_namespace() -> None:
    m = module()
    fake = SimpleNamespace(
        preregistration_payload=lambda *args: {},
        _report=lambda _: "",
        baseline=SimpleNamespace(r630=SimpleNamespace(load_current_members=lambda: {})),
    )
    m.configure(fake)
    assert fake.RESEARCH_ID == "R808"
    assert fake.PREFIX == "r808_corrected_r794_replay"
    assert fake.RUNNER == "scripts/research_r808_corrected_r794_replay.py"
    assert fake.PREREG.name == "r808_corrected_r794_replay_preregistration.json"
    assert (ROOT / fake.PLAN).is_file()


def test_r630_member_reconstruction_uses_frozen_300_member_table() -> None:
    m = module()
    table = [
        {"symbol": f"{i:06d}.SZ", "name": f"name-{i}", "selected": i < 283}
        for i in range(300)
    ]
    selected = sorted(row["symbol"] for row in table if row["selected"])
    excluded = [row for row in table if not row["selected"]]
    digest = hashlib.sha256(b"".join(item.encode() + b"\0" for item in selected)).hexdigest()
    prereg = {
        "research_id": "R630",
        "_verified_sha256": "frozen-prereg-sha",
        "input_hashes": {
            "fixed_pool_symbols": digest,
            "fixed_pool_coverage_table": m.canonical_sha256(table),
            "fixed_pool_exclusion_table": m.canonical_sha256(excluded),
        },
    }
    result = {
        "research_id": "R630",
        "preregistration_sha256": "frozen-prereg-sha",
        "metrics": {"universe": {
            "coverage_table": table,
            "selected_symbols": selected,
            "selected_symbols_sha256": digest,
            "coverage_table_sha256": m.canonical_sha256(table),
            "exclusion_table_sha256": m.canonical_sha256(excluded),
            "excluded": excluded,
            "current_members": {"count": 300, "source": "csindex"},
        }},
    }
    rebuilt = m.reconstruct_r630_members(prereg, result)
    assert rebuilt["symbols"] == sorted(row["symbol"] for row in table)
    assert rebuilt["names"]["000001.SZ"] == "name-1"


def test_r630_frozen_sidecars_are_verified_without_current_cache() -> None:
    m = module()
    members, prereg_sha, result_sha = m.load_frozen_r630_members()
    assert len(members["symbols"]) == 300
    assert len(members["names"]) == 300
    assert prereg_sha and result_sha


def test_r794_result_must_bind_to_its_verified_parent_preregistration(
    monkeypatch, tmp_path: Path
) -> None:
    m = module()
    prereg_path = tmp_path / "r794_prereg.json"
    result_path = tmp_path / "r794_result.json"
    prereg_path.write_text('{"research_id":"R794"}', encoding="utf-8")
    prereg_sha = m.sha256(prereg_path)
    result_path.write_text(
        json.dumps({"research_id": "R794", "preregistration_sha256": prereg_sha}),
        encoding="utf-8",
    )

    def write_sidecar(path: Path) -> None:
        path.with_name(path.name + ".sha256").write_text(
            f"{m.sha256(path)}  {path.name}\n", encoding="ascii"
        )

    write_sidecar(prereg_path)
    write_sidecar(result_path)
    monkeypatch.setattr(m, "R794_PREREG", prereg_path)
    monkeypatch.setattr(m, "R794_RESULT", result_path)
    assert m.verify_r794_parent_binding() == (prereg_sha, m.sha256(result_path))

    result_path.write_text(
        json.dumps({"research_id": "R794", "preregistration_sha256": "0" * 64}),
        encoding="utf-8",
    )
    write_sidecar(result_path)
    with pytest.raises(ValueError, match="does not bind"):
        m.verify_r794_parent_binding()


def test_output_guard_allows_new_and_rejects_existing_attempt(tmp_path: Path) -> None:
    m = module()
    prereg = tmp_path / "r808_corrected_r794_replay_preregistration.json"
    m.ensure_new_output(prereg)
    attempt = tmp_path / "r808_corrected_r794_replay_attempt.json"
    attempt.write_text("partial attempt", encoding="utf-8")
    with pytest.raises(FileExistsError, match="output already exists"):
        m.ensure_new_output(prereg)


def test_run_delegation_uses_the_shared_r794_formal_pipeline(monkeypatch) -> None:
    m = module()
    called: list[list[str] | None] = []
    monkeypatch.setattr(m.r794, "main", lambda argv=None: called.append(argv))
    monkeypatch.setattr(m, "ensure_new_output", lambda: None)
    m.main(["--run"])
    assert called == [["--run"]]
