from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts" / "audit_legacy_formal_evidence.py"


def _module():
    spec = importlib.util.spec_from_file_location("audit_legacy_formal_evidence_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write_fixture(root: Path, *, with_manifest: bool = True) -> Path:
    research = root / "data" / "factor_research" / "research"
    research.mkdir(parents=True)
    result = research / "demo_result.json"
    result.write_text(
        json.dumps({
            "schema_version": 1,
            "research_id": "R-DEMO",
            "research_type": "project_formal",
            "formal_evidence": {
                "run_id": "abc123",
                "persistence": "saved",
                "lookahead": "passed",
                "execution_timing": "passed",
            },
        }),
        encoding="utf-8",
    )
    if with_manifest:
        runs = root / "data" / "backtest_runs"
        runs.mkdir(parents=True)
        (runs / "abc123.json").write_text(
            json.dumps({"run_id": "abc123", "strategy": "demo"}),
            encoding="utf-8",
        )
    return result


def test_build_amendment_binds_result_to_actual_manifest(tmp_path: Path) -> None:
    result = _write_fixture(tmp_path)
    amendment = _module().build_amendment(tmp_path)

    assert amendment["count"] == 1
    row = amendment["rows"][0]
    assert row["result"] == result.relative_to(tmp_path).as_posix()
    assert row["run_id"] == "abc123"
    assert row["manifest_path"] == "data/backtest_runs/abc123.json"
    assert row["manifest_sha256"] == hashlib.sha256(
        (tmp_path / "data" / "backtest_runs" / "abc123.json").read_bytes()
    ).hexdigest()


def test_build_amendment_fails_closed_when_manifest_is_missing(tmp_path: Path) -> None:
    _write_fixture(tmp_path, with_manifest=False)

    with pytest.raises(FileNotFoundError):
        _module().build_amendment(tmp_path)
