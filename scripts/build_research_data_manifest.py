#!/usr/bin/env python3
"""Build an immutable, explicitly versioned research input inventory."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import date
from pathlib import Path

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.factor_research.ledger import ResearchLedger  # noqa: E402
from app.factor_research.research_data_manifest import (  # noqa: E402
    ResearchDataAsset,
    build_research_data_manifest,
    publish_research_data_manifest,
    verify_research_data_manifest,
)

BUNDLE = Path("data/factor_research/research/r526_unified_pit_bundle_window")
VERSIONED_ALT = Path("data/ext_data/alt_hs300_v3_2026_12_02")
MANIFEST_VERSION = "research-data-manifest-v1"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _date_range(path: Path, column: str) -> tuple[str | None, str | None]:
    values = pl.read_parquet(path, columns=[column])[column].drop_nulls()
    if values.dtype != pl.Date:
        values = values.cast(pl.String).str.to_date(strict=False).drop_nulls()
    values = values.sort()
    if values.is_empty():
        return None, None
    return str(values[0]), str(values[-1])


def _asset(
    *,
    dataset: str,
    path: str,
    source: str,
    provider: str,
    provider_version: str,
    effective_date: date | None,
    query_date: date | None,
    available_at: date | None,
    restated: bool | None,
    pit_class: str,
    notes: str,
    path_kind: str = "file",
) -> ResearchDataAsset:
    return ResearchDataAsset(
        dataset=dataset,
        path=path,
        source=source,
        provider=provider,
        provider_version=provider_version,
        query_date=query_date,
        effective_date=effective_date,
        available_at=available_at,
        restated=restated,
        pit_class=pit_class,
        path_kind=path_kind,
        notes=notes,
    )


def build_assets(source_root: Path) -> list[ResearchDataAsset]:
    source_root = source_root.resolve()
    membership = source_root / BUNDLE / "daily_snapshots.parquet"
    industry = source_root / BUNDLE / "industry_history.parquet"
    _, membership_query_end = _date_range(membership, "query_date")
    _, membership_update_end = _date_range(membership, "update_date")
    _, industry_end = _date_range(industry, "effective_date")
    build_sha = _sha256(source_root / "scripts" / "build_alt_factor_data.py")
    financial_assets = []
    for dataset, directory in (
        ("financial_metrics", "metrics"),
        ("financial_income", "income"),
        ("financial_balance_sheet", "balance_sheet"),
        ("financial_cash_flow", "cash_flow"),
        ("financial_shares", "shares"),
    ):
        path = source_root / "data" / "financials" / directory / "part.parquet"
        _, effective_end = _date_range(path, "announce_date")
        financial_assets.append(
            _asset(
                dataset=dataset,
                path=f"data/financials/{directory}/part.parquet",
                source="AkShare financial statements",
                provider="akshare",
                provider_version="1.19.1",
                effective_date=date.fromisoformat(effective_end) if effective_end else None,
                query_date=None,
                available_at=None,
                restated=None,
                pit_class="reconstruction_proxy",
                notes=(
                    "Announcement date plus the project statutory-deadline fallback and T+1 "
                    "gate is available; initial-disclosure and restatement vintages are absent."
                ),
            )
        )
    assets = [
        _asset(
            dataset="hs300_membership",
            path=(BUNDLE / "daily_snapshots.parquet").as_posix(),
            source=(
                "CSIndex index_stock_cons_csindex current constituents with Eastmoney "
                "fallback in the runtime provider"
            ),
            provider="akshare",
            provider_version="1.19.1",
            effective_date=date.fromisoformat(membership_query_end) if membership_query_end else None,
            query_date=date.fromisoformat(membership_query_end) if membership_query_end else None,
            available_at=None,
            restated=None,
            pit_class="reconstruction_proxy",
            notes=(
                f"Reconstructed daily snapshots use query_date/update_date; observed range ends "
                f"at query={membership_query_end}, update={membership_update_end}. This is not "
                "a provider publication-time snapshot."
            ),
        ),
        _asset(
            dataset="industry_history",
            path=(BUNDLE / "industry_history.parquet").as_posix(),
            source="Shenwan industry workbook effective-date history",
            provider="local workbook reconstruction",
            provider_version="R526-2026-11-23",
            effective_date=date.fromisoformat(industry_end) if industry_end else None,
            query_date=None,
            available_at=None,
            restated=None,
            pit_class="reconstruction_proxy",
            notes=(
                "Effective dates are present but publication vintage is missing; industry "
                "neutralization is a sensitivity analysis, not a strict-PIT primary control."
            ),
        ),
        *financial_assets,
        _asset(
            dataset="alt_hs300_timeseries",
            path="data/ext_data/alt_hs300/timeseries",
            source="project alt_hs300 local research build",
            provider="tick-stock-panel research",
            provider_version=build_sha[:16],
            effective_date=None,
            query_date=None,
            available_at=None,
            restated=None,
            pit_class="declared",
            notes=(
                "Partitioned extension table. LHB and repurchase event fields are zero-filled; "
                "non-null coverage is not real event coverage. Field-level timing follows the "
                "documented build rules and is not independently provider-vintaged."
            ),
            path_kind="directory",
        ),
        _asset(
            dataset="alt_hs300_required_fields",
            path=(BUNDLE / "alt_hs300_required_fields.parquet").as_posix(),
            source="R526 extraction from alt_hs300 timeseries",
            provider="tick-stock-panel research",
            provider_version=build_sha[:16],
            effective_date=None,
            query_date=None,
            available_at=None,
            restated=None,
            pit_class="reconstruction_proxy",
            notes="Frozen derived extension panel; no independent publication-vintage proof.",
        ),
        _asset(
            dataset="five_leg_required_fields",
            path=(BUNDLE / "five_leg_required_fields.parquet").as_posix(),
            source="R526 extraction from project financial and extension inputs",
            provider="tick-stock-panel research",
            provider_version="R526-2026-11-23",
            effective_date=None,
            query_date=None,
            available_at=None,
            restated=None,
            pit_class="reconstruction_proxy",
            notes="Frozen derived comparison panel; no new return or promotion claim.",
        ),
    ]
    current_membership = source_root / "data/hs300/current_members.json"
    if current_membership.is_file():
        current = json.loads(current_membership.read_text(encoding="utf-8"))
        as_of = date.fromisoformat(str(current.get("as_of"))) if current.get("as_of") else None
        fetched = str(current.get("fetched_at") or "")
        fetched_date = date.fromisoformat(fetched[:10]) if fetched[:10] else None
        assets.append(
            _asset(
                dataset="hs300_current_membership_snapshot",
                path="data/hs300/current_members.json",
                source="csindex current membership (EastMoney fallback)",
                provider="csindex/eastmoney",
                provider_version="live-v1",
                effective_date=as_of,
                query_date=as_of,
                available_at=fetched_date,
                restated=False,
                pit_class="declared",
                notes=(
                    "Current membership snapshot only; it is not a historical membership "
                    "vintage. Historical research uses the frozen reconstruction bundle."
                ),
            )
        )
    versioned_table = source_root / VERSIONED_ALT / "timeseries"
    if versioned_table.is_dir():
        assets.extend(
            [
                _asset(
                    dataset="alt_hs300_v3_timeseries",
                    path=(VERSIONED_ALT / "timeseries").as_posix(),
                    source="project alt_hs300 full parity rebuild",
                    provider="tick-stock-panel research",
                    provider_version=build_sha[:16],
                    effective_date=None,
                    query_date=None,
                    available_at=None,
                    restated=None,
                    pit_class="declared",
                    notes=(
                        "Primary current extension dataset used by the shared research loader. "
                        "All 25 registered P3 variants pass parity against the project builder."
                    ),
                    path_kind="directory",
                ),
                _asset(
                    dataset="alt_hs300_v3_config",
                    path=(VERSIONED_ALT / "config.json").as_posix(),
                    source="project alt_hs300 full parity rebuild",
                    provider="tick-stock-panel research",
                    provider_version=build_sha[:16],
                    effective_date=None,
                    query_date=None,
                    available_at=None,
                    restated=None,
                    pit_class="declared",
                    notes=(
                        "Internal research dataset marker keeps this versioned table out of "
                        "the public extension-factor namespace."
                    ),
                ),
            ]
        )
    auction_root = source_root / "data/ext_data/ext_auction_scan"
    auction_timeseries = auction_root / "timeseries"
    if auction_timeseries.is_dir() and any(auction_timeseries.glob("date=*/part.parquet")):
        auction_build_sha = _sha256(
            source_root / "backend" / "app" / "custom" / "auction_scan" / "__init__.py"
        )
        assets.extend([
            _asset(
                dataset="ext_auction_scan_config",
                path="data/ext_data/ext_auction_scan/config.json",
                source="project 09:25 auction scan collector",
                provider="tick-stock-panel research",
                provider_version=auction_build_sha[:16],
                effective_date=None,
                query_date=None,
                available_at=None,
                restated=None,
                pit_class="declared",
                notes=(
                    "Declarative config for the 09:25 auction terminal-state collector. "
                    "It is a filtered event table, not a full-market cross-section."
                ),
            ),
            _asset(
                dataset="ext_auction_scan_timeseries",
                path="data/ext_data/ext_auction_scan/timeseries",
                source="project 09:25 auction scan collector",
                provider="tick-stock-panel research",
                provider_version=auction_build_sha[:16],
                effective_date=None,
                query_date=None,
                available_at=None,
                restated=None,
                pit_class="declared",
                notes=(
                    "First data was collected on 2026-12-03 09:25; only scanned hit rows "
                    "are stored in this filtered table, so daily width is not the full A-share universe. No provider "
                    "publication vintage; strict PIT is not claimed."
                ),
                path_kind="directory",
            ),
        ])
    industry_extension_root = source_root / "data/ext_data/ext_hy_ths"
    industry_extension_data = industry_extension_root / "part.parquet"
    if industry_extension_data.is_file():
        industry_config = industry_extension_root / "config.json"
        industry_config_sha = _sha256(industry_config) if industry_config.is_file() else "missing"
        assets.extend([
            _asset(
                dataset="ext_hy_ths_industry_snapshot",
                path="data/ext_data/ext_hy_ths/part.parquet",
                source="Fuyao/THS industry snapshot",
                provider="fuyao",
                provider_version=industry_config_sha[:16],
                effective_date=None,
                query_date=None,
                available_at=None,
                restated=None,
                pit_class="reconstruction_proxy",
                notes=(
                    "Current THS industry classification snapshot. The file is dated "
                    "2026-10-16 in the local dataset and has no provider publication-vintage "
                    "history; it is a reconstruction proxy for historical industry sensitivity."
                ),
            ),
            _asset(
                dataset="ext_hy_ths_industry_config",
                path="data/ext_data/ext_hy_ths/config.json",
                source="Fuyao/THS industry snapshot config",
                provider="fuyao",
                provider_version=industry_config_sha[:16],
                effective_date=None,
                query_date=None,
                available_at=None,
                restated=None,
                pit_class="declared",
                notes="Declarative config for the current THS industry snapshot; no historical vintage claim.",
            ),
        ])
    return assets


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, default=ROOT)
    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="immutable, versioned manifest path; the target must not exist",
    )
    parser.add_argument("--generated-at", type=date.fromisoformat, default=date(2026, 11, 30))
    args = parser.parse_args()
    source_root = args.source_root.resolve()
    output = args.output.resolve()
    if output.exists() or output.with_name(output.name + ".sha256").exists():
        raise FileExistsError(f"data manifest already exists: {output}")
    manifest = build_research_data_manifest(
        source_root,
        scope="approved-plan-A-to-D-and-auction-first-collection",
        assets=build_assets(source_root),
        generated_at=args.generated_at,
    )
    published = publish_research_data_manifest(manifest, output)
    verify_research_data_manifest(output, source_root)
    record = ResearchLedger(ROOT / "data").append(
        "research_data_manifest_published",
        actor="research",
        payload={
            "evidence_refs": [
                {
                    "path": output.relative_to(ROOT).as_posix(),
                    "sha256": published["sha256"],
                }
            ],
            "input_fingerprints": {
                "manifest_sha256": published["sha256"],
                "asset_aggregate_sha256": manifest["aggregate_sha256"],
                "asset_count": manifest["asset_count"],
                "manifest_version": MANIFEST_VERSION,
            },
            "verdict": "recorded",
            "reason": "Approved-plan data admission inventory; no return or promotion claim.",
        },
    )
    print(
        json.dumps(
            {
                "path": output.relative_to(ROOT).as_posix(),
                "sha256": published["sha256"],
                "asset_count": manifest["asset_count"],
                "ledger_record_id": record.record_id,
            },
            ensure_ascii=False,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
