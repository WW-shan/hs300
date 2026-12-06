from __future__ import annotations

import importlib.util
import json
import sys
from datetime import date
from pathlib import Path

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r608_forward_oos_shadow.py"


def _load_runner():
    spec = importlib.util.spec_from_file_location("research_r608_forward_oos_shadow", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_append_shadow_observation_is_idempotent_and_hash_chained(tmp_path: Path):
    module = _load_runner()
    record = {
        "schema_version": "r608.shadow.v1",
        "research_id": "R608",
        "date": "2026-12-02",
        "status": "data_gap",
        "metrics": {"2x": {"daily_return": 0.001}},
    }

    first = module.append_shadow_observation(tmp_path, record)
    second = module.append_shadow_observation(tmp_path, record)

    assert first["created"] is True
    assert second["created"] is False
    assert second["record"]["record_sha256"] == first["record"]["record_sha256"]
    assert second["head"]["last_record_hash"] == first["record"]["record_sha256"]

    verified = module.verify_shadow_ledger(tmp_path)
    assert verified["valid"] is True
    assert verified["record_count"] == 1
    ledger = tmp_path / module.SHADOW_LEDGER_RELATIVE
    assert len([line for line in ledger.read_text(encoding="utf-8").splitlines() if line]) == 1


def test_verify_shadow_ledger_rejects_tampering(tmp_path: Path):
    module = _load_runner()
    module.append_shadow_observation(
        tmp_path,
        {
            "schema_version": "r608.shadow.v1",
            "research_id": "R608",
            "date": "2026-12-02",
            "status": "data_gap",
        },
    )
    ledger = tmp_path / module.SHADOW_LEDGER_RELATIVE
    payload = json.loads(ledger.read_text(encoding="utf-8").splitlines()[0])
    payload["status"] = "ok"
    ledger.write_text(json.dumps(payload, ensure_ascii=False) + "\n", encoding="utf-8")

    with pytest.raises(ValueError, match=r"sidecar|record hash"):
        module.verify_shadow_ledger(tmp_path)


def test_select_top10_with_industry_cap_is_deterministic():
    module = _load_runner()
    industries = {
        "A": "银行",
        "B": "银行",
        "C": "银行",
        "D": "银行",
        "E": "电子",
        "F": "电子",
        "G": "电子",
        "H": "医药",
        "I": "医药",
        "J": "医药",
        "K": "汽车",
        "L": "汽车",
        "M": "汽车",
        "N": "机械",
        "O": "机械",
    }
    scores = pl.DataFrame(
        {
            "symbol": list(industries),
            "score": [99, 98, 97, 96, 95, 94, 93, 92, 91, 90, 89, 88, 87, 60, 59],
        }
    )

    selection, blocked = module.select_industry_capped_targets(
        scores,
        industries,
        max_positions=10,
        industry_cap=3,
    )

    assert [row["symbol"] for row in selection] == [
        "A",
        "B",
        "C",
        "E",
        "F",
        "G",
        "H",
        "I",
        "J",
        "K",
    ]
    assert all(row["industry_count"] <= 3 for row in selection)
    blocked_by_symbol = {row["symbol"]: row["reason"] for row in blocked}
    assert blocked_by_symbol["D"] == "industry_cap"
    assert blocked_by_symbol["N"] == "score_below_entry"


def test_macro_audit_fails_closed_on_missing_and_45d_stale():
    module = _load_runner()
    frame = pl.DataFrame(
        {
            "date": [date(2026, 10, 16), date(2026, 12, 1), date(2026, 12, 1), date(2026, 12, 2), date(2026, 12, 2)],
            "ah_premium_z": [0.5, None, None, None, None],
            "pmi": [50.0, 50.2, 50.2, None, None],
            "cpi_yoy": [1.0, 1.0, 1.0, 1.2, 1.2],
        }
    )

    audit = module.audit_macro_fields(
        frame,
        observation_date=date(2026, 12, 2),
        fields=("ah_premium_z", "pmi", "cpi_yoy"),
        max_age_days=45,
    )

    assert audit["pass"] is False
    assert set(audit["missing_fields"]) == {"ah_premium_z", "pmi"}
    assert "ah_premium_z" in audit["stale_fields"]
    assert audit["fields"]["ah_premium_z"]["last_valid_date"] == "2026-10-16"
    assert audit["fields"]["cpi_yoy"]["last_valid_date"] == "2026-12-02"
    assert audit["nonnull_field_ratio"] == pytest.approx(1 / 3)


def test_daily_integrity_requires_all_hard_checks():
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
    }

    result = module.evaluate_daily_integrity(checks)

    assert result["status"] == "data_gap"
    assert set(result["failed_checks"]) == {"membership_is_pit", "macro_all_fresh"}


def test_forward_oos_eligibility_excludes_pre_freeze_backfill():
    module = _load_runner()

    assert module.forward_oos_eligible(date(2026, 12, 2), date(2026, 12, 6)) is False
    assert module.forward_oos_eligible(date(2026, 12, 7), date(2026, 12, 6)) is True


def test_stop_conditions_are_frozen_exactly():
    module = _load_runner()
    rules = module.frozen_stop_rules()

    assert rules["minimum_operational_sessions"] == 250
    assert rules["confirmatory_min_sessions"] == 1900
    assert rules["confirmatory_max_sessions"] == 4400
    assert rules["cost_axes"]["2x"]["cumulative_excess_stop"] == -0.30
    assert rules["cost_axes"]["3x"]["cumulative_excess_stop"] == -0.35
    assert rules["rolling_60d"]["2x"]["threshold"] == -0.20
    assert rules["rolling_60d"]["3x"]["threshold"] == -0.25
    assert rules["rolling_60d"]["consecutive_days"] == 10
    assert rules["negative_60d_blocks"]["consecutive_blocks"] == 4
    assert rules["data_gap"]["suspended_after_consecutive_sessions"] == 5
    assert rules["data_gap"]["terminated_after_consecutive_sessions"] == 20
    assert rules["benchmark"]["terminate_after_consecutive_missing_sessions"] == 2
    assert rules["final_test"]["one_sided_newey_west_lag"] == 20
    assert rules["final_test"]["one_sided_t_max"] == 1.645


def test_spec_hash_is_canonical_content_not_file_sidecar_hash():
    module = _load_runner()
    spec = module._spec_payload({"fixture": "a" * 64})

    assert spec["spec_sha256"] == module._spec_content_hash(spec)


def test_anchor_comparison_normalizes_r602_flattened_stats():
    module = _load_runner()
    stats = {
        "annual_return": 0.1,
        "total_return": 0.2,
        "max_drawdown": -0.1,
        "sharpe": 0.8,
    }
    observed = {
        window: {
            cost: {"stats": dict(stats), "trade_count": 7}
            for cost in ("2x", "3x")
        }
        for window in ("train", "validation", "recent")
    }
    expected = {
        "r602": {"train": {"2x": {**stats, "trade_count": 7}}},
        "r578": {},
    }

    comparison = module._anchor_comparison(observed, expected)

    assert comparison["all_match"] is True
    assert comparison["row_count"] == 1
    assert comparison["rows"][0]["source"] == "r602"


def test_selection_treats_nan_score_as_missing():
    module = _load_runner()
    frame = pl.DataFrame(
        {
            "symbol": ["BAD", "A", "B"],
            "score": [float("nan"), 90.0, 80.0],
        }
    )

    selection, blocked = module.select_industry_capped_targets(
        frame,
        {"BAD": "银行", "A": "电子", "B": "医药"},
    )

    assert [row["symbol"] for row in selection] == ["A", "B"]
    assert {row["symbol"]: row["reason"] for row in blocked}["BAD"] == "score_missing"


def test_benchmark_series_ignores_partition_schema_extras(tmp_path: Path):
    module = _load_runner()
    root = tmp_path
    index_root = root / module.INDEX_KLINE.relative_to(module.ROOT)
    first = index_root / "date=2026-12-01" / "part.parquet"
    second = index_root / "date=2026-12-02" / "part.parquet"
    first.parent.mkdir(parents=True)
    second.parent.mkdir(parents=True)
    pl.DataFrame(
        {
            "symbol": ["000300.SH"],
            "date": [date(2026, 12, 1)],
            "close": [4000.0],
            "quote_ts": ["2026-12-01T15:00:00"],
        }
    ).write_parquet(first)
    pl.DataFrame(
        {
            "symbol": ["000300.SH"],
            "date": [date(2026, 12, 2)],
            "close": [4040.0],
        }
    ).write_parquet(second)

    series = module._benchmark_series(root, date(2026, 12, 1), date(2026, 12, 2))

    assert series == {date(2026, 12, 1): 4000.0, date(2026, 12, 2): 4040.0}


def test_record_path_resolves_attempt1_and_current_preregistration(tmp_path: Path):
    module = _load_runner()

    attempt1 = module._record_path_for_preregistration(
        tmp_path,
        {"date": "2026-12-02", "revision": 1, "preregistration_sha256": module.ATTEMPT1_PREREG_SHA256},
    )
    current = module._record_path_for_preregistration(
        tmp_path,
        {"date": "2026-12-02", "revision": 2, "preregistration_sha256": "a" * 64},
    )

    assert attempt1 == tmp_path / "data/factor_research/research/r608_forward_oos_shadow/daily/2026-12-02.json"
    assert current == tmp_path / module.SHADOW_DAILY_RELATIVE / "2026-12-02.r2.json"
