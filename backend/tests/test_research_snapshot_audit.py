from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import audit_research_snapshot as snapshot  # noqa: E402


def test_snapshot_contract_includes_all_distinct_recovery_manifests() -> None:
    files = snapshot.frozen_files()
    manifests = {
        name: digest for name, digest in files.items() if name.startswith("backtest_runs/")
    }
    assert len(manifests) == 84 + 4 + 24 + 12 + 12
    assert len(set(manifests.values())) == len(manifests)
    assert (
        manifests["backtest_runs/24ac4ccc15.json"]
        == "8bff69629e1e5f133cf1bf20a8eb1d8f5f437a41f3bc9525f410cbfde3ab3379"
    )
    assert files["research/r381_membership/daily_snapshots.parquet"] == (
        "3c7bee9c7dd8cb318cd1038a560dd3742a36f63f1ecb45a07d24e77c1d24781d"
    )
    assert {name.split("/")[1] for name in files if name.startswith("financials/")} == {
        "income",
        "balance_sheet",
        "cash_flow",
        "metrics",
    }


def test_snapshot_separates_absence_from_drift_without_writing(tmp_path: Path) -> None:
    files = snapshot.frozen_files()
    missing = snapshot.audit(tmp_path)
    assert set(missing["missing"]) == set(files) | {snapshot.NOTICES}
    assert missing["drift"] == {}
    assert not list(tmp_path.iterdir())
    path = tmp_path / "financials/income/part.parquet"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"altered")
    (tmp_path / snapshot.NOTICES).mkdir(parents=True)
    report = snapshot.audit(tmp_path)
    assert set(report["drift"]) == {"financials/income/part.parquet", snapshot.NOTICES}
    assert (
        report["drift"]["financials/income/part.parquet"]["actual"]
        == hashlib.sha256(b"altered").hexdigest()
    )
    assert snapshot.main(["--data-dir", str(tmp_path)]) == 1


def test_manifest_grid_fails_on_duplicates_or_unknown_ids() -> None:
    rows = snapshot.preregistration("r673a")["parameters"]["recovery_binding"]["manifest_records"]
    with pytest.raises(ValueError, match="grid"):
        snapshot.check_grid([rows[0], *rows[:-1]], 2)
    with pytest.raises(ValueError, match="manifest"):
        snapshot.check_grid([{**rows[0], "manifest_path": "../file.json"}, *rows[1:]], 2)
