from __future__ import annotations

import hashlib
import importlib.util
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r813_dynamic_half_neutral_and_turnover.py"
SPEC = importlib.util.spec_from_file_location("research_r813_half_neutral_test", RUNNER)
assert SPEC is not None and SPEC.loader is not None
r813 = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = r813
SPEC.loader.exec_module(r813)


def test_half_neutral_is_half_global_and_half_pit_industry_with_fallback() -> None:
    score_dates = [date(2024, 1, 2)] * 9
    scores = pl.DataFrame(
        {
            "symbol": list("ABCDEFGHI"),
            "date": score_dates,
            "static13_cq": [10.0, 20.0, 30.0, 40.0, 50.0, 60.0, 70.0, 80.0, 90.0],
        },
        schema={"symbol": pl.String, "date": pl.Date, "static13_cq": pl.Float64},
    )
    industries = pl.DataFrame(
        {
            "symbol": list("ABCDEFGHI"),
            "date": score_dates,
            "industry_pit": ["Growth"] * 3 + ["Defensive"] * 3 + ["Small"] * 2 + [None],
        },
        schema={"symbol": pl.String, "date": pl.Date, "industry_pit": pl.String},
    )

    ranked = r813.half_neutral_percentile_scores(scores, industries)
    actual = dict(ranked.select("symbol", "half_neutral_score").iter_rows())

    assert actual["A"] == 0.0
    assert actual["B"] == 31.25
    assert actual["C"] == 62.5
    assert actual["D"] == 18.75
    assert actual["E"] == 50.0
    assert actual["F"] == 81.25
    assert actual["G"] == 75.0
    assert actual["H"] == 87.5
    assert actual["I"] == 100.0


def test_asset_turnover_daily_rank_and_financial_sector_exclusion() -> None:
    day = date(2024, 1, 2)
    members = pl.DataFrame(
        {
            "symbol": ["BANK", "A", "B", "C"],
            "date": [day] * 4,
            "static13_cq": [40.0, 50.0, 60.0, 70.0],
        },
        schema={"symbol": pl.String, "date": pl.Date, "static13_cq": pl.Float64},
    )
    industries = pl.DataFrame(
        {
            "symbol": ["BANK", "A", "B", "C"],
            "date": [day] * 4,
            "industry_pit": ["银行", "Tech", "Tech", "Tech"],
        },
        schema={"symbol": pl.String, "date": pl.Date, "industry_pit": pl.String},
    )
    turnover = pl.DataFrame(
        {
            "symbol": ["BANK", "A", "B", "C"],
            "date": [day] * 4,
            "asset_turnover_ttm": [100.0, 1.0, 2.0, 3.0],
        },
        schema={"symbol": pl.String, "date": pl.Date, "asset_turnover_ttm": pl.Float64},
    )

    base = r813._asset_turnover_blended_base(members, industries, turnover)
    scores = dict(base.select("symbol", "static13_cq").iter_rows())

    assert scores["BANK"] == 40.0
    assert scores["A"] == (0.5 / 1.05) * 100.0
    assert scores["B"] == (0.6 + 0.05 * 0.5) / 1.05 * 100.0
    assert scores["C"] == (0.7 + 0.05) / 1.05 * 100.0


def test_single_available_turnover_rank_uses_midpoint_and_null_keeps_base_score() -> None:
    day = date(2024, 1, 3)
    members = pl.DataFrame(
        {"symbol": ["A", "B"], "date": [day, day], "static13_cq": [20.0, 40.0]},
        schema={"symbol": pl.String, "date": pl.Date, "static13_cq": pl.Float64},
    )
    industries = pl.DataFrame(
        {"symbol": ["A", "B"], "date": [day, day], "industry_pit": ["Tech", "Tech"]},
        schema={"symbol": pl.String, "date": pl.Date, "industry_pit": pl.String},
    )
    turnover = pl.DataFrame(
        {"symbol": ["A", "B"], "date": [day, day], "asset_turnover_ttm": [3.0, None]},
        schema={"symbol": pl.String, "date": pl.Date, "asset_turnover_ttm": pl.Float64},
    )

    base = r813._asset_turnover_blended_base(members, industries, turnover)
    scores = dict(base.select("symbol", "static13_cq").iter_rows())

    assert scores["A"] == (0.2 + 0.05 * 0.5) / 1.05 * 100.0
    assert scores["B"] == 40.0


def test_asset_turnover_ttm_uses_four_quarters_and_strict_past_effective_date() -> None:
    periods = [
        date(2023, 3, 31),
        date(2023, 6, 30),
        date(2023, 9, 30),
        date(2023, 12, 31),
        date(2024, 3, 31),
    ]
    income = pl.DataFrame(
        {
            "symbol": ["A"] * 5,
            "period_end": periods,
            "announce_date": [
                date(2023, 4, 20),
                date(2023, 8, 1),
                date(2023, 10, 20),
                date(2024, 4, 10),
                date(2024, 4, 15),
            ],
            "revenue": [100.0, 250.0, 420.0, 650.0, 200.0],
        },
        schema={
            "symbol": pl.String,
            "period_end": pl.Date,
            "announce_date": pl.Date,
            "revenue": pl.Float64,
        },
    )
    balance = pl.DataFrame(
        {
            "symbol": ["A"] * 5,
            "period_end": periods,
            "announce_date": [
                date(2023, 4, 21),
                date(2023, 8, 2),
                date(2023, 10, 21),
                date(2024, 4, 11),
                date(2024, 4, 16),
            ],
            "total_assets": [800.0, 900.0, 1000.0, 1200.0, 1400.0],
        },
        schema={
            "symbol": pl.String,
            "period_end": pl.Date,
            "announce_date": pl.Date,
            "total_assets": pl.Float64,
        },
    )

    events = r813.asset_turnover_ttm_events(income, balance)
    effective = date(2024, 4, 17)
    members = pl.DataFrame(
        {"symbol": ["A", "A", "A"], "date": [date(2024, 4, 16), effective, date(2024, 4, 18)]},
        schema={"symbol": pl.String, "date": pl.Date},
    )
    joined = r813.join_asset_turnover_ttm(members, events)

    assert events.height == 1
    assert events["asset_turnover_ttm"][0] == 750.0 / 1100.0
    assert events["effective_date"][0] == effective
    assert joined["asset_turnover_ttm"].to_list() == [None, 750.0 / 1100.0, 750.0 / 1100.0]
    assert joined.filter(
        pl.col("effective_date").is_not_null() & (pl.col("effective_date") > pl.col("date"))
    ).is_empty()


def test_run_plan_has_exactly_52_standard_and_statutory_runs() -> None:
    plan = r813.run_plan()
    standard = [row for row in plan if row["stamp_tax_schedule"] is None]
    statutory = [row for row in plan if row["stamp_tax_schedule"] == "ashare_statutory"]

    assert len(plan) == len({row["run_key"] for row in plan}) == 52
    assert len(standard) == 48
    assert len(statutory) == 4
    assert {row["variant"] for row in plan} == set(r813.VARIANTS)
    assert {row["variant"] for row in statutory} == set(r813.VARIANTS)
    assert all(
        row["max_positions"] == 15
        for row in plan
        if r813.VARIANTS[row["variant"]]["role"] == "candidate"
    )


def _valid_preregistration_inputs() -> tuple[dict[str, str], dict[str, object]]:
    digest = hashlib.sha256(b"r813-test-binding").hexdigest()
    input_hashes = {f"kline_tree_{window}": digest for window in r813.WINDOWS}
    input_hashes.update(
        {
            "data_financials_income_part.parquet": digest,
            "data_financials_balance_sheet_part.parquet": digest,
        }
    )
    prepared = {
        "windows": {
            window: {
                "symbols": 422,
                "dates": 2,
                "rows": 844,
                "close_sha256": digest,
                "symbols_sha256": digest,
                "dates_sha256": digest,
            }
            for window in r813.WINDOWS
        },
        "score_binding": {},
    }
    return input_hashes, prepared


def test_preregistration_payload_validates_52_run_project_formal_contract() -> None:
    input_hashes, prepared = _valid_preregistration_inputs()
    payload = r813.preregistration_payload(
        ROOT,
        input_hashes=input_hashes,
        prepared_matrix=prepared,
        created_at=datetime(2026, 12, 19, 12, 0, tzinfo=UTC),
    )

    preregistration = r813.validate_preregistration_payload(payload)

    assert preregistration.research_id == "R813"
    assert preregistration.research_type == "project_formal"
    assert preregistration.parameters["trial_family_id"] == r813.TRIAL_FAMILY_ID
    assert preregistration.parameters["planned_execution_count"] == 52
    assert len(preregistration.parameters["run_plan"]) == 52
    assert preregistration.parameters["standard_validation"]["gbm"]["path_count"] == 100
    assert "data_financials_income_part.parquet" in preregistration.input_hashes
    assert "data_financials_balance_sheet_part.parquet" in preregistration.input_hashes


def test_verify_current_design_round_trips_validated_preregistration(monkeypatch: pytest.MonkeyPatch) -> None:
    input_hashes, prepared = _valid_preregistration_inputs()
    monkeypatch.setattr(r813, "_input_hashes", lambda _root, _study: input_hashes)
    monkeypatch.setattr(r813, "_prepared_matrix_binding", lambda _study: prepared)
    monkeypatch.setattr(
        r813,
        "_runtime_code_binding",
        lambda _root: {
            "files": {
                name: hashlib.sha256(name.encode()).hexdigest()
                for name in (
                    "backtest/engine.py",
                    "backtest/strategy.py",
                    "backtest/matrix.py",
                    "strategy/engine.py",
                    "strategy/scoring.py",
                )
            },
            "code_sha256": hashlib.sha256(b"runtime").hexdigest(),
        },
    )
    payload = r813.preregistration_payload(
        ROOT,
        input_hashes=input_hashes,
        prepared_matrix=prepared,
        created_at=datetime(2026, 12, 19, 12, 0, tzinfo=UTC),
    )
    frozen = r813.validate_preregistration_payload(payload).model_dump(mode="json")

    r813._verify_current_design(SimpleNamespace(), frozen, root=ROOT)

    mutated = {**frozen, "runner_sha256": "0" * 64}
    try:
        r813._verify_current_design(SimpleNamespace(), mutated, root=ROOT)
    except ValueError:
        pass
    else:
        raise AssertionError("changed frozen payload must fail the exact round-trip check")
