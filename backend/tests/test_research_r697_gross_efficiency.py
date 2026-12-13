import sys
from datetime import date, timedelta
from pathlib import Path

import polars as pl
import pytest
from polars.testing import assert_frame_equal

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r697_gross_efficiency as r

from app.backtest import fundamentals as financial

Q1, H1, NEW_Q1, NEW_H1 = map(
    date.fromisoformat, ("2022-03-31", "2022-06-30", "2023-03-31", "2023-06-30")
)
A = date(2023, 8, 21)
B, C, D = (A + timedelta(days=i) for i in range(1, 4))
FIELDS = ["r697_raw", "_r697_sales_growth", "_r697_margin_change"]


def _quotes(days=(A, B, C, D), industry="27"):
    return pl.DataFrame(
        {
            "symbol": ["X"] * len(days),
            "date": list(days),
            "industry_l1": [industry] * len(days),
        }
    )


@pytest.fixture
def tables(monkeypatch):
    # Q1 gross profits 20, 30 on 100 each. Q2 gross profits 40, 75 on 100, 125.
    income = pl.DataFrame(
        {
            "symbol": ["X"] * 4,
            "period_end": [Q1, H1, NEW_Q1, NEW_H1],
            "announce_date": [
                date(2022, 4, 21),
                date(2022, 8, 21),
                date(2023, 4, 21),
                A,
            ],
            "revenue": [100.0, 200.0, 100.0, 225.0],
            "operating_costs": [80.0, 140.0, 70.0, 120.0],
        }
    )
    balance = income.select("symbol", "period_end", "announce_date").with_columns(
        pl.Series("inventory", [12.0, 20.0, 12.0, 30.0]),
        pl.Series("accounts_receivable", [8.0, 20.0, 8.0, 20.0]),
    )
    data = {"income": income.reverse(), "balance_sheet": balance.reverse()}
    monkeypatch.setattr(financial, "_read_parquet", lambda path, table: data.get(table))
    return data


def _replace(frame, period, col, value):
    return frame.with_columns(
        pl.when(pl.col("period_end") == period)
        .then(pl.lit(value))
        .otherwise(pl.col(col))
        .alias(col)
    )


def test_quarterly_flow_exact_yoy_and_visible_date(tables):
    panel = r.r697_feature_panel(_quotes().reverse())
    assert panel.columns == ["date", "symbol", *FIELDS]
    assert panel["date"].to_list() == [A, B, C, D]
    assert panel.select(FIELDS).row(0) == pytest.approx((0.5, 0.0, 0.1))
    assert panel.select(FIELDS).row(1) == pytest.approx((0.5, 0.25, 0.2))
    tables["income"] = _replace(tables["income"], NEW_H1, "operating_costs", 230.0)
    changed = r.r697_feature_panel(_quotes())
    assert_frame_equal(changed.head(1), panel.head(1))
    assert changed["r697_raw"][1] == pytest.approx(-1.7)


def test_late_balance_supersedes_and_waits_without_leakage(tables):
    tables["balance_sheet"] = _replace(tables["balance_sheet"], NEW_H1, "announce_date", C)
    first = r.r697_feature_panel(_quotes())
    assert first["r697_raw"].to_list() == [0.5, None, None, 0.5]
    assert first.select(FIELDS).row(1) == (None, None, None)
    tables["balance_sheet"] = _replace(tables["balance_sheet"], NEW_H1, "inventory", 55.0)
    changed = r.r697_feature_panel(_quotes())
    assert_frame_equal(first.head(3), changed.head(3))
    assert changed["r697_raw"][-1] == pytest.approx(0.0)


@pytest.mark.parametrize(
    "table,period",
    [("income", Q1), ("income", H1), ("income", NEW_Q1), ("balance_sheet", H1)],
)
def test_delayed_dependency_even_if_report_period_is_older(tables, monkeypatch, table, period):
    # Inject reconstructed dates to exercise lags outside the ordinary deadline order.
    load = financial._load_optional_table

    def delayed(data_dir, name, short_name, value_columns):
        frame = load(data_dir, name, short_name, value_columns)
        return _replace(frame, period, "_announce_" + short_name, C) if name == table else frame

    monkeypatch.setattr(financial, "_load_optional_table", delayed)
    panel = r.r697_feature_panel(_quotes((B, C, D)))
    assert panel["r697_raw"].to_list() == [None, None, 0.5]


@pytest.mark.parametrize(
    "table,period",
    [
        ("income", Q1),
        ("income", H1),
        ("income", NEW_Q1),
        ("balance_sheet", NEW_H1),
        ("balance_sheet", H1),
    ],
)
def test_missing_dependency_never_bridges_a_quarter(tables, table, period):
    tables[table] = tables[table].filter(pl.col("period_end") != period)
    assert r.r697_feature_panel(_quotes((D,))).select(FIELDS).row(0) == (
        None,
        None,
        None,
    )


def test_previous_balance_not_required_to_difference_income(tables):
    tables["balance_sheet"] = tables["balance_sheet"].filter(
        pl.col("period_end").is_in([H1, NEW_H1])
    )
    assert r.r697_feature_panel(_quotes((D,)))["r697_raw"][0] == pytest.approx(0.5)


@pytest.mark.parametrize(
    "table,period,col,bad",
    [
        ("income", NEW_H1, "revenue", 100.0),
        ("income", H1, "operating_costs", 79.0),
        ("income", NEW_Q1, "revenue", float("nan")),
        ("income", Q1, "operating_costs", None),
        ("balance_sheet", H1, "accounts_receivable", 0.0),
        ("balance_sheet", NEW_H1, "inventory", -1.0),
        ("balance_sheet", NEW_H1, "accounts_receivable", float("inf")),
        ("balance_sheet", H1, "inventory", None),
    ],
)
def test_finite_positive_inputs_required(tables, table, period, col, bad):
    tables[table] = _replace(tables[table], period, col, bad)
    assert r.r697_feature_panel(_quotes((D,)))["r697_raw"][0] is None


@pytest.mark.parametrize("industry", ["48", " 49 ", "UNKNOWN", " ", None])
def test_financial_or_unidentified_industry(tables, industry):
    assert r.r697_feature_panel(_quotes((D,), industry))["r697_raw"][0] is None


def test_fallback_and_same_day_fy_q1_use_latest_quarter(tables):
    for name, frame in tables.items():
        frame = _replace(frame, NEW_Q1, "announce_date", date(2024, 4, 21))
        fy = _replace(
            frame.filter(pl.col("period_end") == NEW_Q1),
            NEW_Q1,
            "period_end",
            date(2022, 12, 31),
        )
        tables[name] = pl.concat([frame, fy])
    panel = r.r697_feature_panel(_quotes((date(2023, 5, 3), date(2023, 5, 4))))
    assert panel["r697_raw"].to_list() == [None, 0.5]


def test_duplicate_reports_rejected(tables):
    tables["income"] = pl.concat([tables["income"], tables["income"].head(1)])
    with pytest.raises((RuntimeError, pl.exceptions.ComputeError)):
        r.r697_feature_panel(_quotes())


def test_symbols_do_not_share_quarter_or_event_state(tables):
    for table, frame in tables.items():
        y = frame.with_columns(pl.lit("Y").alias("symbol"))
        if table == "balance_sheet":
            y = _replace(y, NEW_H1, "inventory", 55.0)
        tables[table] = pl.concat([y, frame])
    day = _quotes((B,))
    quotes = pl.concat([day.with_columns(pl.lit(s).alias("symbol")) for s in "ZYX"])
    panel = r.r697_feature_panel(quotes)
    assert panel["symbol"].to_list() == ["X", "Y", "Z"]
    assert panel["r697_raw"].to_list() == [0.5, 0.0, None]


def test_missing_balance_announcement_keeps_new_period_null(tables):
    tables["balance_sheet"] = _replace(tables["balance_sheet"], NEW_H1, "announce_date", None)
    assert r.r697_feature_panel(_quotes())["r697_raw"].to_list() == [
        0.5,
        None,
        None,
        None,
    ]


def test_missing_required_file_fails_closed(tables):
    del tables["balance_sheet"]
    with pytest.raises(RuntimeError, match="balance_sheet"):
        r.r697_feature_panel(_quotes())


def test_private_adapter_and_score_spec():
    import research_r691_peer_amount_resilience as prior

    assert prior.engine.FACTOR_ID == "r691_raw"
    assert r.base.PREREG_PATH.name == "r697_gross_efficiency_preregistration.json"
    assert r.base._run == r._run
    spec = r.engine.candidate_spec()
    assert (
        spec["factor_id"],
        spec["factor_direction"],
        spec["factor_mode"],
        spec["candidate_weight"],
    ) == ("r697_raw", "high", "raw", 0.05)
    plan = r.engine.run_plan()
    assert plan["research_id"] == "R697"
    assert len(plan["new_runs"]) == len(plan["reuse_runs"]) == 12
    point = {
        "mean_incremental_excess_annual": 0.01,
        "compounded_incremental_return": 0.02,
        "min_incremental_sharpe": -1.0,
    }
    choose = r.adapter.select_candidate_increment
    assert choose(point)["selected_variant"] == r.CANDIDATE_VARIANT
    assert choose(point)["selection_policy"].startswith("r697_")
    assert not choose({**point, "compounded_incremental_return": 0})["selection_eligible"]
