from __future__ import annotations

import importlib.util
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r615_shadow_oos_day1.py"
CN_TZ = ZoneInfo("Asia/Shanghai")
OBSERVATION_DATE = date(2026, 12, 7)


def _load_runner():
    spec = importlib.util.spec_from_file_location(
        "research_r615_shadow_oos_day1", RUNNER
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_top_level_contract_declarations_are_explicit() -> None:
    text = RUNNER.read_text(encoding="utf-8")

    assert 'RESEARCH_TYPE = "non_return_research"' in text
    assert (
        'RESEARCH_PREREGISTRATION = (\n'
        '    "data/factor_research/research/r615_shadow_oos_day1_preregistration.json"\n'
        ")"
    ) in text


def test_daily_bar_finality_rejects_1420_and_accepts_after_close() -> None:
    module = _load_runner()

    before = module.evaluate_daily_bar_finality(
        datetime(2026, 12, 7, 14, 20, 54, tzinfo=CN_TZ), OBSERVATION_DATE
    )
    after = module.evaluate_daily_bar_finality(
        datetime(2026, 12, 7, 15, 1, 0, tzinfo=CN_TZ), OBSERVATION_DATE
    )

    assert before["available"] is False
    assert before["status"] == "market_not_closed"
    assert before["close_at"].endswith("15:00:00+08:00")
    assert after["available"] is True
    assert after["status"] == "market_closed"


def test_daily_bar_finality_accepts_prior_session_only() -> None:
    module = _load_runner()

    prior = module.evaluate_daily_bar_finality(
        datetime(2026, 12, 7, 14, 20, 54, tzinfo=CN_TZ), date(2026, 12, 4)
    )
    future = module.evaluate_daily_bar_finality(
        datetime(2026, 12, 7, 14, 20, 54, tzinfo=CN_TZ), date(2026, 12, 8)
    )

    assert prior["available"] is True
    assert prior["status"] == "prior_session"
    assert future["available"] is False
    assert future["status"] == "future_session"


def test_daily_probe_summary_detects_partial_and_missing_close() -> None:
    module = _load_runner()
    frame = pl.DataFrame(
        {
            "symbol": ["000001.SZ", "000001.SZ", "600000.SH"],
            "date": [OBSERVATION_DATE, OBSERVATION_DATE, OBSERVATION_DATE],
            "close": [10.1, None, 8.2],
        }
    )

    summary = module.summarize_daily_probe(
        frame,
        OBSERVATION_DATE,
        ("000001.SZ", "600000.SH", "000002.SZ"),
    )

    assert summary["row_count"] == 3
    assert summary["unique_symbols"] == 2
    assert summary["symbols_complete"] is False
    assert summary["close_nonnull"] == 2
    assert summary["current_date_seen"] is True


def test_membership_proxy_policy_marks_2026_12_04_as_non_pit_proxy() -> None:
    module = _load_runner()
    now = datetime(2026, 12, 7, 14, 21, tzinfo=CN_TZ)
    snapshot = {
        "as_of": "2026-12-04",
        "fetched_at": "2026-12-07T12:49:51+08:00",
        "count": 300,
        "source": "csindex",
        "members_sha256": "a" * 64,
    }

    gate = module.membership_proxy_gate(snapshot, now=now)

    assert gate["count_300"] is True
    assert gate["within_ttl"] is True
    assert gate["non_future_as_of"] is True
    assert gate["is_pit"] is False
    assert gate["proxy_acceptable"] is True


def test_v7_nonnull_summary_and_partition_gate_report_96_daily_fields() -> None:
    module = _load_runner()
    counts = {f"field_{index:02d}": 459 for index in range(95)}
    counts["field_95"] = 0

    summary = module.v7_daily_nonnull_summary(counts, row_count=459)
    gate = module.v7_partition_gate(
        {
            "rows": 459,
            "columns": 112,
            "daily_field_count": 96,
            "scan_field_count": 15,
            "new_tree_differs": True,
            "prefix_tree_matches_before": True,
        }
    )

    assert summary["daily_field_count"] == 96
    assert summary["total_cells"] == 459 * 96
    assert summary["zero_fields"] == ["field_95"]
    assert 0.989 < summary["nonnull_ratio"] < 0.99
    assert gate["pass"] is True


def test_data_gap_observation_is_complete_fail_closed_and_revision_one() -> None:
    module = _load_runner()
    membership = {
        "observation_date": "2026-12-07",
        "as_of": "2026-12-04",
        "fetched_at": "2026-12-07T12:49:51+08:00",
        "source": "csindex",
        "count": 300,
        "members_sha256": "a" * 64,
        "snapshot_path": None,
        "snapshot_sha256": None,
        "is_pit": False,
        "age_hours": 1.5,
        "ttl_hours": 6,
    }
    record = module.build_data_gap_observation(
        observation_date=OBSERVATION_DATE,
        reasons=["daily close has not completed"],
        finality={
            "available": False,
            "status": "market_not_closed",
            "checked_at": "2026-12-07T14:20:54+08:00",
            "close_at": "2026-12-07T15:00:00+08:00",
            "reason": "A-share daily bar is final only after 15:00 CST",
        },
        probe={"status": "probe_completed", "current_date_seen": False},
        membership=membership,
        v7_meta={
            "dataset_id": "alt_hs300_v7_daily_2026_12_07",
            "tree_sha256": "b" * 64,
            "config_sha256": "c" * 64,
            "last_date": "2026-12-04",
        },
        existing_records=[],
        preregistration_sha256="d" * 64,
        spec_sha256="e" * 64,
        runner_sha256="f" * 64,
    )

    assert record["date"] == "2026-12-07"
    assert record["status"] == "data_gap"
    assert record["counts_toward_forward_oos"] is False
    assert record["selection"]["target_count"] == 0
    assert record["metrics"]["2x"]["daily_excess"] is None
    assert record["metrics"]["2x"]["cumulative_excess"] is None
    assert record["metrics"]["2x"]["rolling_60d_excess"] is None
    assert record["stop"]["triggered"] is False
    assert record["side_effects"]["paper_path_unchanged"] is True
    assert module.observation_field_gate(record)["pass"] is True


def test_observed_integrity_accepts_only_known_ah_block_and_membership_proxy() -> None:
    module = _load_runner()
    checks = {
        "daily_panel_date_matches": True,
        "benchmark_partition_exists": True,
        "benchmark_symbol_exists": True,
        "membership_count_300": True,
        "membership_is_pit": False,
        "macro_all_fresh": False,
        "factor_coverage_at_least_90pct": True,
        "v5_tree_hash_matches": True,
        "requested_date_available": True,
        "sync_completed": True,
        "shadow_portfolio_computable": True,
    }

    integrity = module.evaluate_observed_integrity(
        checks,
        macro_known_blocked_only=True,
        membership_proxy_acceptable=True,
    )

    assert integrity["status"] == "observed"
    assert integrity["failed_checks"] == []
    assert integrity["checks"]["membership_proxy_acceptable"] is True


def test_one_observed_forward_session_has_cumulative_equal_daily_and_null_rolling() -> None:
    module = _load_runner()
    record = {
        "date": "2026-12-07",
        "status": "observed",
        "counts_toward_forward_oos": True,
        "benchmark": {"daily_return": 0.01, "symbol_exists": True},
        "portfolios": {
            "2x": {"daily_return": 0.02},
            "3x": {"daily_return": 0.015},
        },
        "metrics": {"2x": {}, "3x": {}},
    }

    updated = module._recompute_forward_metrics(record, [])

    assert updated["metrics"]["2x"]["daily_excess"] == pytest.approx(0.01)
    assert updated["metrics"]["3x"]["daily_excess"] == pytest.approx(0.005)
    assert updated["metrics"]["2x"]["cumulative_excess"] == pytest.approx(0.01)
    assert updated["metrics"]["2x"]["rolling_60d_excess"] is None
    assert updated["metrics"]["2x"]["effective_forward_oos_sessions"] == 1
    assert updated["stop"]["triggered"] is False
