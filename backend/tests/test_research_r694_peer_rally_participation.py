import sys
from datetime import date, timedelta
from pathlib import Path

import polars as pl
import pytest
from polars.testing import assert_frame_equal

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r694_peer_rally_participation as runner


def _day(i):
    return date(2022, 5, 5) + timedelta(days=2 * i)


def _panel(n=141, rallies=None):
    if rallies is None:
        rallies = range(1, n, 2)
    # Four peers gain 2%, one outsider gains 1%. A's first rally is an outlier.
    rows = []
    for i in range(n):
        for s in "ABCDEF":
            price = 100.0
            if i in rallies:
                price = {"A": 118.0 if i == 1 else 103.0, "F": 101.0}.get(s, 102.0)
            rows.append((_day(i), s, "J" if s == "F" else "I", price, 1.0))
    return pl.DataFrame(
        rows, schema=["date", "symbol", "industry_l1", "close", "volume"], orient="row"
    )


def _a(panel):
    return runner.r694_feature_panel(panel).filter(pl.col("symbol") == "A")


def test_median_current_non_event_excluding_self_and_no_future_data():
    data = _panel()
    result = runner.r694_feature_panel(data)
    assert_frame_equal(result, runner.r694_feature_panel(data.reverse()), check_exact=True)
    assert_frame_equal(
        result.head(600), runner.r694_feature_panel(data.head(600)), check_exact=True
    )
    a = result.filter(pl.col("symbol") == "A")
    assert a["r694_raw"][89] is None
    assert a["r694_raw"][90] == pytest.approx(0.01)
    assert a["_r694_pairs"][-1] == 120
    assert a["_r694_events"][-1] == 60
    assert a["_r694_peers"][-1] == 4
    assert result.filter(pl.col("symbol") == "F")["r694_raw"].drop_nulls().is_empty()


def test_eight_events_boundary_and_expiry():
    a = _a(_panel(rallies=[1, 3, 5, 7, 9, 11, 13, 95]))
    assert a["_r694_events"][94:96].to_list() == [7, 8]
    assert a["r694_raw"][94] is None
    assert a["r694_raw"][95] == pytest.approx(0.01)
    assert a["r694_raw"][120] == pytest.approx(0.01)
    assert a["r694_raw"][121] is None


@pytest.mark.parametrize(
    "peer,outside,events", [(101.0, 100.5, 1), (100.99, 99.0, 0), (102.0, 101.51, 0)]
)
def test_both_thresholds_inclusive_and_industry_excluded(peer, outside, events):
    panel = _panel(2).with_columns(
        pl.when(pl.col("date") == _day(0))
        .then(100.0)
        .when(pl.col("symbol") == "F")
        .then(outside)
        .when(pl.col("symbol") == "A")
        .then(120.0)
        .otherwise(peer)
        .alias("close")
    )
    assert _a(panel)["_r694_events"][-1] == events


@pytest.mark.parametrize(
    "symbol,col,value",
    [
        ("E", "volume", 0.0),
        ("F", "volume", float("inf")),
        ("A", "close", None),
        ("E", "close", -1.0),
        ("F", "industry_l1", "K"),
        ("A", "industry_l1", " "),
        ("B", "industry_l1", None),
        ("F", "close", float("nan")),
    ],
)
def test_invalid_today_or_previous_leg_blocks_score_even_with_history(symbol, col, value):
    panel = _panel().with_columns(
        pl.when((pl.col("date") == _day(138)) & (pl.col("symbol") == symbol))
        .then(pl.lit(value))
        .otherwise(pl.col(col))
        .alias(col)
    )
    a = _a(panel)
    assert a["r694_raw"][-3:-1].to_list() == [None, None]
    assert a["_r694_pairs"][-1] == 118
    assert a["r694_raw"][-1] == pytest.approx(0.01)


@pytest.mark.parametrize("missing,expected", [(29, 90), (30, 89)])
def test_missing_market_days_do_not_extend_or_bridge(missing, expected):
    data = _panel().filter(
        ~((pl.col("symbol") == "A") & pl.col("date").is_between(_day(40), _day(39 + missing)))
    )
    out = runner.r694_feature_panel(data)
    assert out.height == data.height
    last = out.filter(pl.col("symbol") == "A").row(-1, named=True)
    assert last["_r694_pairs"] == expected
    assert (last["r694_raw"] is not None) == (expected == 90)


def test_private_adapter_and_score_spec():
    import research_r691_peer_amount_resilience as prior

    assert prior.engine.FACTOR_ID == "r691_raw"
    assert runner.base.PREREG_PATH.name == "r694_peer_rally_participation_preregistration.json"
    assert runner.base._run == runner._run
    spec = runner.engine.candidate_spec()
    assert (
        spec["factor_id"],
        spec["factor_direction"],
        spec["factor_mode"],
        spec["candidate_weight"],
    ) == ("r694_raw", "high", "raw", 0.05)
    plan = runner.engine.run_plan()
    assert plan["research_id"] == "R694"
    assert len(plan["new_runs"]) == len(plan["reuse_runs"]) == 12
    point = {
        "mean_incremental_excess_annual": 0.01,
        "compounded_incremental_return": 0.02,
        "min_incremental_sharpe": -1.0,
    }
    choose = runner.adapter.select_candidate_increment
    assert choose(point)["selected_variant"] == runner.CANDIDATE_VARIANT
    assert choose(point)["selection_policy"].startswith("r694_")
    assert not choose({**point, "compounded_incremental_return": 0})["selection_eligible"]


def test_industry_disclosure_includes_zero_coverage():
    features = runner.r694_feature_panel(_panel())
    diag = runner._coverage(features)
    assert diag["industries"]["J"]["valid"] == 0
    assert diag["industries"]["J"]["rows"] == 141
    assert diag["industries"]["I"]["valid"] > 0
    assert diag["median_events"] >= 8


def test_missing_industry_categories_are_not_lost():
    data = _panel(2).with_columns(
        pl.when(pl.col("symbol") == "A")
        .then(pl.lit(None))
        .when(pl.col("symbol") == "B")
        .then(pl.lit(" "))
        .otherwise(pl.col("industry_l1"))
        .alias("industry_l1")
    )
    coverage = runner._coverage(runner.r694_feature_panel(data))
    assert coverage["industries"]["unknown"]["rows"] == 4
    assert sum(row["rows"] for row in coverage["industries"].values()) == data.height


def test_report_distinguishes_event_stock_days_and_training_paths():
    cover = runner._coverage(runner.r694_feature_panel(_panel()))
    metrics = {
        "design": {
            "score_diagnostics": {
                "windows": {"train": {"candidate_coverage": 0.4}},
                "rally_coverage": {"train": cover},
            },
            "train_daily_rank_correlations": {"K7": {"mean": None, "n_dates": 0}},
        },
        "validation_confirmation": {"not_run_as_confirmation": True},
        "train_comparison": {
            "folds": {"annual_excess_delta": -0.01, "total_return_delta": 0.01},
            "continuous": {"annual_excess_delta": 0.02, "total_return_delta": 0.02},
        },
        "risk_return": {
            "fold_profiles": {},
            "profiles": {runner.CANDIDATE_VARIANT: {"full": {"5x": {"annualized_return": 0.10}}}},
        },
    }
    text = runner._report(metrics)
    assert "训练未入选" in text and "连续训练" in text
    assert "事件股票日" in text and "| J | 0 | 141 | 0 |" in text
    assert "K7 unknown" in text and "full | 5x | K7 + R694 | 10.0000%" in text
    assert "R691" not in text and "成交额" not in text


def test_beta_binding_covers_keys_and_values_in_stable_order():
    frame = pl.DataFrame(
        {"date": [_day(0), _day(1)], "symbol": ["S", "S"], "beta_asymmetry_120d": [None, 0.2]}
    )
    digest = runner._beta_hash(frame)
    assert digest == runner._beta_hash(frame.reverse())
    for col, val in [("symbol", "T"), ("date", _day(2)), ("beta_asymmetry_120d", 0.3)]:
        assert digest != runner._beta_hash(frame.with_columns(pl.lit(val).alias(col)))
