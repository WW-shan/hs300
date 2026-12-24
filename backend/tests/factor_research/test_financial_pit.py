from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import polars as pl
import pytest

from app.factor_research import financial_pit
from app.factor_research.financial_pit import (
    audit_financial_pit,
    promote_financial_taxonomy,
)
from app.factor_research.fingerprints import sha256_json
from app.hs300.current import CurrentMembersError


def _write_financial_fixture(root: Path) -> None:
    metrics = root / "financials" / "metrics"
    metrics.mkdir(parents=True)
    pl.DataFrame({
        "symbol": ["600000.SH"],
        "period_end": [date(2026, 3, 31)],
        "announce_date": [date(2026, 4, 5)],
        "bps": [4.0],
        "roe": [20.0],
        "gross_margin": [30.0],
        "net_margin": [12.0],
        "revenue_yoy": [8.0],
        "net_income_yoy": [6.0],
        "debt_to_asset_ratio": [40.0],
    }).write_parquet(metrics / "part.parquet")

    for day in range(1, 9):
        partition = root / "kline_daily_enriched" / f"date=2026-04-{day:02d}"
        partition.mkdir(parents=True)
        pl.DataFrame({
            "symbol": ["600000.SH"],
            "date": [date(2026, 4, day)],
            "close": [10.0],
        }).write_parquet(partition / "part.parquet")


def test_financial_pit_audit_verifies_announcement_gate(tmp_path: Path) -> None:
    _write_financial_fixture(tmp_path)

    result = audit_financial_pit(
        tmp_path,
        factor_ids=["roe_latest", "pb_latest"],
        symbols=["600000.SH"],
        start=date(2026, 4, 1),
        end=date(2026, 4, 8),
        include_dividend=False,
    )

    assert result["status"] == "verified"
    assert result["verified_factor_ids"] == ["pb_latest", "roe_latest"]
    assert result["factors"]["roe_latest"]["mismatch_count"] == 0
    assert result["factors"]["roe_latest"]["first_value_date"] == "2026-04-06"
    assert result["factors"]["pb_latest"]["mismatch_count"] == 0


def test_financial_pit_audit_detects_future_leak(
    tmp_path: Path, monkeypatch
) -> None:
    _write_financial_fixture(tmp_path)
    original = financial_pit.attach_fundamental_factors

    def leaking_attach(panel: pl.DataFrame, snapshot: pl.DataFrame, names):
        attached = original(panel, snapshot, names)
        return attached.with_columns(
            pl.when(pl.col("date") >= date(2026, 4, 5))
            .then(pl.lit(20.0))
            .otherwise(pl.col("roe_latest"))
            .alias("roe_latest")
        )

    monkeypatch.setattr(financial_pit, "attach_fundamental_factors", leaking_attach)
    result = audit_financial_pit(
        tmp_path,
        factor_ids=["roe_latest"],
        symbols=["600000.SH"],
        start=date(2026, 4, 1),
        end=date(2026, 4, 8),
        include_dividend=False,
    )

    assert result["factors"]["roe_latest"]["mismatch_count"] > 0
    assert result["status"] == "partial"
    assert result["verified_factor_ids"] == []


def test_taxonomy_promotion_requires_audit_membership() -> None:
    records = [
        {"factor_id": "roe_latest", "pit_hint": "declared"},
        {"factor_id": "accrual", "pit_hint": "declared"},
        {"factor_id": "ext_alt_hs300_dividend_yield", "pit_hint": "declared"},
    ]
    audit = {"verified_factor_ids": ["roe_latest", "ext_alt_hs300_dividend_yield"]}
    evidence = {"path": "factor_research/pit/runs/a.json", "sha256": "sha256:" + "a" * 64}

    promoted = promote_financial_taxonomy(records, audit, evidence)

    assert promoted[0]["pit_hint"] == "verified"
    assert promoted[0]["future_data_status"] == "clear"
    assert evidence in promoted[0]["evidence_refs"]
    assert promoted[1]["pit_hint"] == "declared"
    assert "future_data_status" not in promoted[1]
    assert promoted[2]["pit_hint"] == "verified"
    assert evidence in promoted[2]["evidence_refs"]


def _member_cache(root: Path, *, hours_old: int = 0, first: int = 600000) -> Path:
    cache = root / "hs300/current_members.json"
    cache.parent.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC) - timedelta(hours=hours_old)
    cache.write_text(
        json.dumps(
            {
                "fetched_at": stamp.isoformat(),
                "as_of": stamp.date().isoformat(),
                "source": "csindex",
                "members": [{"symbol": f"{first + i}.SH", "name": str(i)} for i in range(300)],
            }
        )
    )
    return cache


@pytest.mark.parametrize("cache_kind", ["missing", "invalid", "expired", "future", "short"])
def test_default_sample_requires_fresh_validated_members(tmp_path: Path, cache_kind: str) -> None:
    _write_financial_fixture(tmp_path)
    if cache_kind != "missing":
        path = _member_cache(tmp_path, hours_old={"expired": 7, "future": -1}.get(cache_kind, 0))
        if cache_kind == "invalid":
            path.write_text("bad json")
        if cache_kind == "short":
            payload = json.loads(path.read_bytes())
            payload["members"].pop()
            path.write_text(json.dumps(payload))
        before = path.read_bytes()
    with pytest.raises(CurrentMembersError):
        audit_financial_pit(tmp_path, factor_ids=["roe_latest"], include_dividend=False)
    if cache_kind == "missing":
        assert not (tmp_path / "hs300").exists()
    else:
        assert path.read_bytes() == before


def test_default_sample_cannot_expand_when_no_members_have_financials(tmp_path: Path) -> None:
    _write_financial_fixture(tmp_path)
    _member_cache(tmp_path, first=601000)
    with pytest.raises(ValueError, match="no financial"):
        audit_financial_pit(tmp_path, factor_ids=["roe_latest"], include_dividend=False)


@pytest.mark.parametrize("symbols", [[], [" "], [None], "600000.SH"])
def test_invalid_explicit_sample_is_rejected_before_financial_load(tmp_path: Path, symbols) -> None:
    _member_cache(tmp_path)
    with pytest.raises(ValueError, match="symbols"):
        audit_financial_pit(
            tmp_path, symbols=symbols, factor_ids=["roe_latest"], include_dividend=False
        )


@pytest.mark.parametrize("explicit", [True, False])
def test_sample_scopes_financial_load_and_identifies_its_origin(
    tmp_path: Path, explicit: bool
) -> None:
    _write_financial_fixture(tmp_path)
    if not explicit:
        _member_cache(tmp_path)
    metrics = tmp_path / "financials/metrics/part.parquet"
    in_scope = pl.read_parquet(metrics)
    outside = in_scope.with_columns(pl.lit("601000.SH").alias("symbol"))
    # The same version conflicts outside the sample. It must not abort this audit.
    pl.concat([in_scope, outside, outside.with_columns(pl.lit(100.0).alias("roe"))]).write_parquet(
        metrics
    )
    result = audit_financial_pit(
        tmp_path,
        symbols=["600000.SH", "600000.SH"] if explicit else None,
        factor_ids=["roe_latest"],
        include_dividend=False,
    )
    sample = result["universe"]
    assert sample["symbol_count"] == 1
    assert sample["symbols_sha256"] == sha256_json(["600000.SH"])
    assert sample["requested_symbol_count"] == (1 if explicit else 300)
    assert sample["name"] == (
        "explicit_financial_sample" if explicit else "current_hs300_financial_sample"
    )
    assert sample["source"] == ("explicit" if explicit else "csindex")
    assert sample["survivorship_bias"] is (None if explicit else True)
    if not explicit:
        assert (
            sample["as_of"]
            == json.loads((tmp_path / "hs300/current_members.json").read_bytes())["as_of"]
        )


def _restatement_fixture(
    root: Path, *, include_first: bool, trusted_first: date | None = None
) -> None:
    _write_financial_fixture(root)
    metrics = root / "financials/metrics/part.parquet"
    initial = pl.read_parquet(metrics).with_columns(
        pl.lit(date(2023, 12, 31)).alias("period_end"),
        pl.lit(date(2024, 4, 19)).alias("announce_date"),
        pl.lit(10.0).alias("roe"),
    )
    revision = initial.with_columns(
        pl.lit(date(2025, 4, 25)).alias("announce_date"), pl.lit(99.0).alias("roe")
    )
    reports = pl.concat([revision, initial]) if include_first else revision
    if trusted_first:
        reports = reports.with_columns(pl.lit(trusted_first).alias("first_announce_date"))
    reports.write_parquet(metrics)
    for day in (
        date(2024, 4, 19),
        date(2024, 4, 22),
        date(2024, 5, 6),
        date(2025, 4, 25),
        date(2025, 4, 28),
    ):
        partition = root / "kline_daily_enriched" / f"date={day}"
        partition.mkdir()
        pl.DataFrame({"symbol": ["600000.SH"], "date": [day], "close": [10.0]}).write_parquet(
            partition / "part.parquet"
        )


@pytest.mark.parametrize(
    ("initial", "trusted", "fallback", "first_value"),
    [
        (True, None, 0, "2024-04-22"),
        (True, date(2024, 4, 19), 0, "2024-04-22"),
        (False, None, 1, "2024-05-06"),
        (False, date(2024, 5, 3), 0, "2024-05-06"),
    ],
)
def test_audit_separates_estimates_from_late_versions_and_trusted_dates(
    tmp_path: Path,
    initial: bool,
    trusted: date | None,
    fallback: int,
    first_value: str,
) -> None:
    _restatement_fixture(tmp_path, include_first=initial, trusted_first=trusted)
    result = audit_financial_pit(
        tmp_path,
        factor_ids=["roe_latest"],
        symbols=["600000.SH"],
        end=date(2025, 4, 28),
        include_dividend=False,
    )
    row = result["factors"]["roe_latest"]
    assert row["verified"] and row["first_value_date"] == first_value
    assert row["announcement_fallback_rows"] == fallback
    assert row["audit_scope"] == "raw_metrics"


def test_wrong_loaded_revision_gate_cannot_verify_itself(tmp_path: Path, monkeypatch) -> None:
    _restatement_fixture(tmp_path, include_first=True)
    original = financial_pit.load_fundamental_snapshot

    def backdated(*args, **kwargs):
        return original(*args, **kwargs).with_columns(
            pl.when(pl.col("roe") == 99.0)
            .then(pl.lit(date(2024, 5, 3)))
            .otherwise(pl.col("_announce_metrics"))
            .alias("_announce_metrics")
        )

    monkeypatch.setattr(financial_pit, "load_fundamental_snapshot", backdated)
    result = audit_financial_pit(
        tmp_path,
        symbols=["600000.SH"],
        factor_ids=["roe_latest"],
        end=date(2025, 4, 28),
        include_dividend=False,
    )
    assert result["status"] == "partial"
    assert result["factors"]["roe_latest"]["mismatch_count"] == 2
    assert result["verified_factor_ids"] == []


def test_balance_source_does_not_inherit_unrelated_metrics_fallback(tmp_path: Path) -> None:
    _restatement_fixture(tmp_path, include_first=False)
    balance = tmp_path / "financials/balance_sheet"
    balance.mkdir()
    pl.DataFrame(
        {
            "symbol": ["600000.SH"],
            "period_end": [date(2023, 12, 31)],
            "announce_date": [date(2024, 4, 19)],
            "total_assets": [100.0],
            "total_liabilities": [18.0],
            "cash_and_equivalents": [3.0],
        }
    ).write_parquet(balance / "part.parquet")
    result = audit_financial_pit(
        tmp_path,
        symbols=["600000.SH"],
        factor_ids=["debt_ratio_latest", "cash_to_assets_latest"],
        end=date(2025, 4, 28),
        include_dividend=False,
    )
    debt = result["factors"]["debt_ratio_latest"]
    assert debt["verified"] and debt["first_value_date"] == "2024-04-22"
    assert debt["announcement_fallback_rows"] == 0
    assert debt["audit_scope"] == "raw_balance_sheet"
    derived = result["factors"]["cash_to_assets_latest"]
    assert derived["audit_scope"] == "snapshot_attachment"
    assert derived["announcement_fallback_rows"] is None


def test_later_revision_of_old_period_cannot_override_newer_null(tmp_path: Path) -> None:
    _restatement_fixture(tmp_path, include_first=True)
    metrics = tmp_path / "financials/metrics/part.parquet"
    versions = pl.read_parquet(metrics)
    newer = versions.head(1).with_columns(
        pl.lit(date(2024, 3, 31)).alias("period_end"),
        pl.lit(date(2024, 4, 22)).alias("announce_date"),
        pl.lit(None, dtype=pl.Float64).alias("roe"),
    )
    pl.concat([newer, versions]).write_parquet(metrics)
    result = audit_financial_pit(
        tmp_path,
        factor_ids=["roe_latest"],
        symbols=["600000.SH"],
        end=date(2025, 4, 28),
        include_dividend=False,
    )
    row = result["factors"]["roe_latest"]
    assert row["verified"] and row["non_null_rows"] == 1
    assert row["first_value_date"] == "2024-04-22"
    assert row["announcement_fallback_rows"] == 0


def test_audit_detects_adjusted_price_used_instead_of_raw_close(
    tmp_path: Path, monkeypatch
) -> None:
    _write_financial_fixture(tmp_path)
    for partition in (tmp_path / "kline_daily_enriched").glob("date=*/part.parquet"):
        pl.read_parquet(partition).with_columns(pl.lit(20.0).alias("raw_close")).write_parquet(
            partition
        )
    original = financial_pit.attach_fundamental_factors

    def adjusted_quote(panel: pl.DataFrame, snapshot: pl.DataFrame, names):
        return original(panel.drop("raw_close", strict=False), snapshot, names)

    monkeypatch.setattr(financial_pit, "attach_fundamental_factors", adjusted_quote)
    result = audit_financial_pit(
        tmp_path,
        factor_ids=["pb_latest"],
        symbols=["600000.SH"],
        include_dividend=False,
    )
    assert result["factors"]["pb_latest"]["mismatch_count"] == 3
    assert result["verified_factor_ids"] == []


@pytest.mark.parametrize("legacy_only", [True, False])
def test_legacy_announcement_revisions_are_visible_to_snapshot_and_raw_audit(tmp_path: Path, legacy_only: bool) -> None:
    from app.backtest.fundamentals import summarize_financial_pit_vintage

    _write_financial_fixture(tmp_path)
    reports = pl.DataFrame({
        "symbol": ["600000.SH"] * 3, "period_end": ["2026-03-31"] * 3,
        "announce_date": ["2026-04-05", None, "bad"], "ann_date": [20260403, 20260406, 20260407],
        "roe": [10.0, 22.0, 99.0], "debt_to_asset_ratio": [35.0, 37.0, 99.0],
    })
    if legacy_only:
        reports = reports.head(2).drop("announce_date")
    for table in ("metrics", "balance_sheet"):
        path = tmp_path / "financials" / table / "part.parquet"
        path.parent.mkdir(exist_ok=True)
        reports.write_parquet(path)

    names = ["roe_latest", "debt_ratio_latest"]
    panel = pl.DataFrame({"symbol": ["600000.SH"] * 5, "date": [date(2026, 4, d) for d in (3, 4, 6, 7, 8)]})
    snapshot = financial_pit.load_fundamental_snapshot(tmp_path)
    attached = financial_pit.attach_fundamental_factors(panel, snapshot, names)
    assert attached.select(names).rows() == [
        (None, None), (10.0, 35.0) if legacy_only else (None, None), (10.0, 35.0), (22.0, 37.0), (22.0, 37.0),
    ]
    summary = summarize_financial_pit_vintage(reports)
    assert summary["revision"] == 1 and summary["missing_or_invalid_clamped"] == int(not legacy_only)
    result = audit_financial_pit(tmp_path, symbols=["600000.SH"], factor_ids=names, include_dividend=False)
    for factor in result["factors"].values():
        assert factor["verified"] and factor["announcement_fallback_rows"] == 0
        assert factor["first_value_date"] == ("2026-04-04" if legacy_only else "2026-04-06")


def test_nonfinite_reports_cannot_verify_financial_ratios(tmp_path: Path) -> None:
    _write_financial_fixture(tmp_path)
    path = tmp_path / "financials/metrics/part.parquet"
    metrics = pl.read_parquet(path).with_columns(
        pl.lit(float("inf")).alias("bps"), pl.lit(float("nan")).alias("roe"),
    )
    metrics.write_parquet(path)
    balance = tmp_path / "financials/balance_sheet/part.parquet"
    balance.parent.mkdir()
    metrics.select(
        "symbol", "period_end", "announce_date",
        pl.lit(float("inf")).alias("total_assets"), pl.lit(2.0).alias("total_liabilities"),
    ).write_parquet(balance)
    missing = ["pb_latest", "debt_ratio_latest", "roe_latest"]
    result = audit_financial_pit(
        tmp_path, symbols=["600000.SH"], factor_ids=[*missing, "gross_margin_latest"], include_dividend=False,
    )
    assert result["verified_factor_ids"] == ["gross_margin_latest"]
    for name in missing:
        factor = result["factors"][name]
        assert factor["non_null_rows"] == factor["mismatch_count"] == 0, name


def test_audit_uses_partial_balance_ratio_and_its_own_publication_dates(tmp_path: Path) -> None:
    _write_financial_fixture(tmp_path)
    balance = tmp_path / "financials/balance_sheet"
    balance.mkdir()
    pl.DataFrame({
        "symbol": ["600000.SH"] * 2,
        "period_end": [date(2026, 3, 31)] * 2,
        "announce_date": [date(2026, 4, 7), date(2026, 4, 6)],
        "debt_to_asset_ratio": [32.0, 35.0],
    }).write_parquet(balance / "part.parquet")
    result = audit_financial_pit(
        tmp_path, symbols=["600000.SH"], factor_ids=["debt_ratio_latest"], include_dividend=False,
    )
    debt = result["factors"]["debt_ratio_latest"]
    assert debt["audit_scope"] == "raw_balance_sheet"
    assert debt["verified"] and debt["mismatch_count"] == 0
    assert debt["first_value_date"] == "2026-04-07" and debt["non_null_rows"] == 2


def test_partial_balance_without_debt_inputs_cannot_verify_metrics_ratio(tmp_path: Path) -> None:
    _write_financial_fixture(tmp_path)
    balance = tmp_path / "financials/balance_sheet"
    balance.mkdir()
    pl.DataFrame({
        "symbol": ["600000.SH"], "period_end": [date(2026, 3, 31)],
        "announce_date": [date(2026, 4, 6)], "inventory": [500.0],
    }).write_parquet(balance / "part.parquet")
    result = audit_financial_pit(
        tmp_path, symbols=["600000.SH"], factor_ids=["debt_ratio_latest"], include_dividend=False,
    )
    debt = result["factors"]["debt_ratio_latest"]
    assert debt["audit_scope"] == "raw_balance_sheet" and debt["mismatch_count"] == 0
    assert not debt["verified"] and debt["non_null_rows"] == 0


def test_mixed_first_disclosure_columns_cannot_backdate_a_late_filing(tmp_path: Path) -> None:
    from app.backtest.fundamentals import summarize_financial_pit_vintage
    from app.services.financial_sync import _merge_report_history

    _restatement_fixture(tmp_path, include_first=False)
    metrics = tmp_path / "financials/metrics/part.parquet"
    late = pl.read_parquet(metrics).with_columns(
        pl.lit(date(2024, 6, 28)).alias("initial_announce_date"),
    )
    other = late.drop("initial_announce_date").with_columns(
        pl.lit("000001.SZ").alias("symbol"), pl.lit(date(2024, 4, 15)).alias("first_announce_date"),
    )
    reports = _merge_report_history(other, late)
    reports.write_parquet(metrics)
    balance = tmp_path / "financials/balance_sheet"
    balance.mkdir()
    reports.select(
        "symbol", "period_end", "announce_date", "first_announce_date", "initial_announce_date",
        "debt_to_asset_ratio",
    ).write_parquet(balance / "part.parquet")
    for day in (date(2024, 6, 28), date(2024, 7, 1)):
        partition = tmp_path / "kline_daily_enriched" / f"date={day}"
        partition.mkdir()
        pl.DataFrame({"symbol": ["600000.SH"], "date": [day], "close": [10.0]}).write_parquet(
            partition / "part.parquet"
        )
    # 缺失首次公告日时会估算为 5 月 3 日，错误地将 6 月晚报提前到 5 月 6 日可见。
    result = audit_financial_pit(
        tmp_path, symbols=["600000.SH"], factor_ids=["roe_latest", "debt_ratio_latest"],
        end=date(2025, 4, 28), include_dividend=False,
    )
    for factor in result["factors"].values():
        assert factor["verified"] and factor["announcement_fallback_rows"] == 0
        assert factor["first_value_date"] == "2024-07-01"
    summary = summarize_financial_pit_vintage(reports, reject_clamped_restatements=True)
    assert summary["exact_within_deadline"] == summary["genuine_late_filing"] == 1


@pytest.mark.parametrize("layout", ["absent", "no_announce_column", "corrupt"])
def test_debt_audit_distinguishes_missing_and_unusable_balance_files(tmp_path: Path, layout: str) -> None:
    _write_financial_fixture(tmp_path)
    path = tmp_path / "financials/balance_sheet/part.parquet"
    if layout != "absent":
        path.parent.mkdir()
        if layout == "corrupt":
            path.write_bytes(b"invalid parquet")
        else:
            pl.DataFrame({
                "symbol": ["600000.SH"], "period_end": [date(2026, 3, 31)],
                "total_assets": [100.0], "total_liabilities": [40.0],
            }).write_parquet(path)
    result = audit_financial_pit(
        tmp_path, symbols=["600000.SH"], factor_ids=["debt_ratio_latest", "roe_latest"], include_dividend=False,
    )
    debt = result["factors"]["debt_ratio_latest"]
    assert result["factors"]["roe_latest"]["verified"]
    if layout == "absent":
        # A metrics-only snapshot cannot prove when the balance-sheet ratio was
        # disclosed.  The loader therefore hides the copied value and the PIT
        # audit must fail closed instead of treating metrics publication as the
        # debt-ratio disclosure date.
        assert not debt["verified"]
        assert debt["audit_scope"] == "raw_metrics"
        assert debt["non_null_rows"] == 0
        assert debt["mismatch_count"] == 3
    else:
        assert not debt["verified"] and debt["audit_scope"] == "raw_balance_sheet"
        assert debt["non_null_rows"] == debt["mismatch_count"] == 0
