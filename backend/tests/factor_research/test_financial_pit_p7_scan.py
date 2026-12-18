from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

from app.factor_research.fingerprints import sha256_json

ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / "data"
PIT = DATA / "factor_research" / "pit"
SCRIPT = ROOT / "scripts" / "audit_financial_pit_p7.py"


def _hash(paths: list[Path]) -> str:
    digest = hashlib.sha256()
    for path in paths:
        digest.update(path.read_bytes())
    return digest.hexdigest()


def test_published_p7_audit_is_verified_and_content_addressed() -> None:
    latest = json.loads((PIT / "latest.json").read_text(encoding="utf-8"))
    payload = json.loads((DATA / latest["run_json"]).read_text(encoding="utf-8"))

    assert payload["status"] == "verified"
    assert len(payload["verified_factor_ids"]) == 34
    assert set(payload["verified_factor_ids"]) == set(payload["factors"])
    assert {
        "inventory_turnover_ttm",
        "receivable_turnover_ttm",
        "inventory_turnover_improvement_yoy",
        "receivable_turnover_improvement_yoy",
        "receivable_growth_minus_revenue_growth",
        "inventory_growth_minus_cogs_growth",
        "net_margin_stability_8q_low",
        "cash_buffer_improvement_yoy",
        "net_debt_to_equity_improvement_yoy",
        "cash_to_liabilities_latest",
        "roa_ttm",
        "ep_latest",
        "operating_margin_ttm",
    } <= set(payload["verified_factor_ids"])
    assert latest["research_id"] == payload["research_id"]
    assert sha256_json({
        key: value
        for key, value in payload.items()
        if key not in {"research_id", "generated_at"}
    }) == payload["research_id"]


def test_p7_promotes_only_audited_financial_taxonomy_records() -> None:
    latest = json.loads((PIT / "latest.json").read_text(encoding="utf-8"))
    payload = json.loads((DATA / latest["run_json"]).read_text(encoding="utf-8"))
    taxonomy = json.loads(
        (DATA / "factor_research" / "catalog" / "field_taxonomy.json").read_text(
            encoding="utf-8"
        )
    )
    records = {item["factor_id"]: item for item in taxonomy["records"]}

    for factor_id in payload["verified_factor_ids"]:
        assert records[factor_id]["pit_hint"] == "verified"
        assert records[factor_id]["future_data_status"] == "clear"
    assert records["uf_cash_quality"]["pit_hint"] == "declared"


def test_p7_rerun_is_idempotent(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Exercise publishing against a private ledger, never rerun the real audit
    # or append evidence to the repository's runtime research directory.
    spec = importlib.util.spec_from_file_location("isolated_p7_audit", SCRIPT)
    assert spec is not None and spec.loader is not None
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    pit = tmp_path / "factor_research" / "pit"
    monkeypatch.setattr(runner, "DATA", tmp_path)
    monkeypatch.setattr(runner, "PIT_DIR", pit)
    monkeypatch.setattr(runner, "RUNS", pit / "runs")
    monkeypatch.setattr(runner, "LATEST", pit / "latest.json")
    audit_roots = []

    def stub_audit(data_dir):
        audit_roots.append(data_dir)
        assert data_dir == tmp_path
        return {
            "schema_version": 1,
            "period": {"start": "2026-04-01", "end": "2026-04-08"},
            "universe": {"symbol_count": 1},
            "inputs": {},
            "factors": {"roe_latest": {"status": "verified"}},
            "verified_factor_ids": ["roe_latest"],
            "status": "verified",
        }

    monkeypatch.setattr(runner, "audit_financial_pit", stub_audit)
    assert runner.main() == 0
    paths = sorted(path for path in tmp_path.rglob("*") if path.is_file())
    assert any(path.name == "head.json" for path in paths)
    assert any(path.name == "latest.json" for path in paths)
    before = _hash(paths)

    assert runner.main() == 0

    assert sorted(path for path in tmp_path.rglob("*") if path.is_file()) == paths
    assert _hash(paths) == before
    assert audit_roots == [tmp_path, tmp_path]


def _assert_sidecar(path: Path) -> None:
    sidecar = path.with_name(path.name + ".sha256")
    assert sidecar.is_file()
    parts = sidecar.read_text(encoding="ascii").strip().split()
    assert parts == [hashlib.sha256(path.read_bytes()).hexdigest(), path.name]


def test_p7_published_artifacts_have_matching_sidecars() -> None:
    latest = json.loads((PIT / "latest.json").read_text(encoding="utf-8"))
    _assert_sidecar(PIT / "latest.json")
    _assert_sidecar(DATA / latest["run_json"])
    _assert_sidecar(DATA / latest["run_markdown"])
