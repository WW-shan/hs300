from __future__ import annotations

import hashlib
from datetime import date
from pathlib import Path

import pytest

from app.factor_research.research_data_manifest import (
    ResearchDataAsset,
    build_research_data_manifest,
    publish_research_data_manifest,
    verify_research_data_manifest,
)


def _asset(path: str, *, pit_class: str = "strict_pit", available_at: date | None = date(2024, 1, 2)) -> ResearchDataAsset:
    return ResearchDataAsset(
        dataset="membership",
        path=path,
        source="csindex",
        provider="akshare",
        provider_version="1.19.1",
        query_date=date(2024, 1, 2),
        effective_date=date(2024, 1, 2),
        available_at=available_at,
        restated=False,
        pit_class=pit_class,
        notes="test asset",
    )


def test_manifest_hashes_files_and_marks_reconstruction_proxy(tmp_path: Path) -> None:
    path = tmp_path / "data" / "members.parquet"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"members-v1")

    manifest = build_research_data_manifest(
        tmp_path,
        scope="stable7-minimum-rerun",
        assets=[
            _asset("data/members.parquet"),
            _asset(
                "data/members.parquet",
                pit_class="reconstruction_proxy",
                available_at=None,
            ).model_copy(update={"dataset": "membership_reconstructed", "source": "csindex-history"}),
        ],
        generated_at=date(2024, 1, 3),
    )

    assert manifest["schema_version"] == 1
    assert manifest["assets"][0]["sha256"] == hashlib.sha256(b"members-v1").hexdigest()
    assert manifest["assets"][0]["pit_class"] == "strict_pit"
    assert manifest["assets"][1]["pit_class"] == "reconstruction_proxy"
    assert manifest["assets"][1]["available_at"] is None


def test_manifest_hashes_partition_directory_deterministically(tmp_path: Path) -> None:
    root = tmp_path / "data" / "timeseries"
    root.mkdir(parents=True)
    (root / "part-b.parquet").write_bytes(b"b")
    (root / "part-a.parquet").write_bytes(b"a")
    asset = ResearchDataAsset(
        dataset="extension",
        path="data/timeseries",
        source="local-build",
        provider="research",
        provider_version="1",
        query_date=None,
        effective_date=None,
        available_at=None,
        restated=None,
        pit_class="declared",
        notes="partitioned table",
    ).model_copy(update={"path_kind": "directory"})

    manifest = build_research_data_manifest(
        tmp_path,
        scope="test",
        assets=[asset],
        generated_at=date(2024, 1, 3),
    )

    row = manifest["assets"][0]
    assert row["bytes"] == 2
    assert len(row["sha256"]) == 64
    assert row["path_kind"] == "directory"


def test_strict_pit_requires_available_at_and_path_stays_inside_root(tmp_path: Path) -> None:
    path = tmp_path / "data" / "members.parquet"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"members")

    with pytest.raises(ValueError, match="available_at"):
        build_research_data_manifest(
            tmp_path,
            scope="test",
            assets=[_asset("data/members.parquet", available_at=None)],
            generated_at=date(2024, 1, 3),
        )
    with pytest.raises(ValueError, match="inside root"):
        build_research_data_manifest(
            tmp_path,
            scope="test",
            assets=[_asset("../outside.parquet")],
            generated_at=date(2024, 1, 3),
        )


def test_publish_is_immutable_and_verification_detects_file_drift(tmp_path: Path) -> None:
    path = tmp_path / "data" / "members.parquet"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"members")
    manifest = build_research_data_manifest(
        tmp_path,
        scope="test",
        assets=[_asset("data/members.parquet")],
        generated_at=date(2024, 1, 3),
    )
    target = tmp_path / "data" / "manifest.json"

    published = publish_research_data_manifest(manifest, target)
    assert published["sha256"] == hashlib.sha256(target.read_bytes()).hexdigest()
    with pytest.raises(FileExistsError):
        publish_research_data_manifest(manifest, target)

    path.write_bytes(b"members-drift")
    with pytest.raises(ValueError, match="hash mismatch"):
        verify_research_data_manifest(target, tmp_path)


def test_build_assets_uses_latest_membership_query_and_update_dates(tmp_path: Path) -> None:
    import importlib.util
    import sys

    import polars as pl

    root = Path(__file__).resolve().parents[3]
    script = root / "scripts" / "build_research_data_manifest.py"
    spec = importlib.util.spec_from_file_location("build_research_data_manifest_test", script)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)

    bundle = (
        tmp_path
        / "data"
        / "factor_research"
        / "research"
        / "r526_unified_pit_bundle_window"
    )
    bundle.mkdir(parents=True)
    pl.DataFrame(
        {
            "query_date": [date(2020, 12, 31), date(2026, 11, 5)],
            "update_date": [date(2020, 12, 28), date(2026, 11, 2)],
        }
    ).write_parquet(bundle / "daily_snapshots.parquet")
    pl.DataFrame(
        {"effective_date": [date(1990, 1, 1), date(2026, 10, 14)]}
    ).write_parquet(bundle / "industry_history.parquet")
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    (scripts / "build_alt_factor_data.py").write_text("# builder\n", encoding="utf-8")
    for directory in ("metrics", "income", "balance_sheet", "cash_flow", "shares"):
        target = tmp_path / "data" / "financials" / directory / "part.parquet"
        target.parent.mkdir(parents=True)
        pl.DataFrame({"announce_date": [date(2026, 10, 1)]}).write_parquet(target)

    auction_root = tmp_path / "data" / "ext_data" / "ext_auction_scan"
    auction_root.mkdir(parents=True)
    (auction_root / "config.json").write_text("{\"id\":\"ext_auction_scan\"}", encoding="utf-8")
    auction_partition = auction_root / "timeseries" / "date=2026-12-03"
    auction_partition.mkdir(parents=True)
    (auction_partition / "part.parquet").write_bytes(b"auction")
    auction_source = tmp_path / "backend" / "app" / "custom" / "auction_scan" / "__init__.py"
    auction_source.parent.mkdir(parents=True)
    auction_source.write_text("# auction collector\n", encoding="utf-8")
    industry_root = tmp_path / "data" / "ext_data" / "ext_hy_ths"
    industry_root.mkdir(parents=True)
    (industry_root / "config.json").write_text("{\"id\":\"ext_hy_ths\"}", encoding="utf-8")
    (industry_root / "part.parquet").write_bytes(b"industry")

    assets = module.build_assets(tmp_path)
    membership = next(item for item in assets if item.dataset == "hs300_membership")
    auction = next(item for item in assets if item.dataset == "ext_auction_scan_timeseries")
    industry = next(item for item in assets if item.dataset == "ext_hy_ths_industry_snapshot")

    assert membership.query_date == date(2026, 11, 5)
    assert membership.effective_date == date(2026, 11, 5)
    assert "update=2026-11-02" in membership.notes
    assert auction.path_kind == "directory"
    assert auction.pit_class == "declared"
    assert "filtered" in auction.notes
    assert industry.pit_class == "reconstruction_proxy"
    assert industry.available_at is None
    assert "no provider publication-vintage" in industry.notes
