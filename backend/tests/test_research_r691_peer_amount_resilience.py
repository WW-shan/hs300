import sys
from datetime import date, timedelta
from pathlib import Path

import polars as pl
import pytest
from polars.testing import assert_frame_equal

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r691_peer_amount_resilience as runner

r691_feature_panel = runner.r691_feature_panel


def _day(t):
    return date(2020, 1, 1) + timedelta(days=2 * t)


def _panel(n=81, cycle=(8.0, 4.0, 1.0), symbols="ABCDE"):
    # Peers contract twice per cycle. A has slope 2 with a nonzero intercept on contractions.
    rows = []
    for t in range(n):
        v = cycle[t % len(cycle)]
        rows.append((_day(t), "A", "I", v**2 * 1.01 ** (t % len(cycle))))
        rows.extend((_day(t), s, "I", v) for s in symbols[1:])
    return pl.DataFrame(rows, schema=["date", "symbol", "industry_l1", "amount"], orient="row")


def _a(frame):
    return r691_feature_panel(frame).filter(pl.col("symbol") == "A")


def test_loo_contraction_only_intercept_share_and_order():
    panel = _panel()
    out = r691_feature_panel(panel)
    assert out.columns == [
        "date",
        "symbol",
        "r691_raw",
        "_r691_peers",
        "_r691_pairs",
        "_r691_contractions",
        "_r691_share",
    ]
    assert_frame_equal(out, r691_feature_panel(panel.reverse()), check_exact=True)
    assert_frame_equal(out.head(350), r691_feature_panel(panel.head(350)), check_exact=True)
    a = out.filter(pl.col("symbol") == "A")
    assert a["r691_raw"][44] is None
    assert a["r691_raw"][45] == pytest.approx(-2)
    assert a["_r691_peers"][-1] == 4
    assert a["_r691_pairs"][-1] == 60
    assert a["_r691_contractions"][-1] == 40
    assert a["_r691_share"][-1] == pytest.approx(1.01**2 / (1.01**2 + 4))
    assert a["r691_raw"][-1] == pytest.approx(-2)


def test_fifteen_contractions_required_and_constant_contractions_degenerate():
    a = _a(_panel(cycle=(8.0, 4.0, 4.0, 4.0, 8.0, 2.0, 2.0, 2.0)))
    assert a["_r691_contractions"][56:58].to_list() == [14, 15]
    assert a["r691_raw"][56] is None
    assert a["r691_raw"][57] == pytest.approx(-2)
    flat = _a(_panel(cycle=(8.0, 4.0)))
    assert flat["_r691_contractions"][-1] == 30
    assert flat["r691_raw"][-1] is None


@pytest.mark.parametrize("gap,pairs", [(14, 45), (15, 44)])
def test_missing_market_days_do_not_extend_or_bridge_window(gap, pairs):
    panel = _panel().filter(
        ~((pl.col("symbol") == "A") & pl.col("date").is_between(_day(30), _day(29 + gap)))
    )
    out = r691_feature_panel(panel)
    assert out.height == panel.height
    row = out.filter(pl.col("symbol") == "A").row(-1, named=True)
    assert row["_r691_pairs"] == pairs
    assert (row["r691_raw"] is not None) == (pairs == 45)


@pytest.mark.parametrize("invalid", [None, 0.0, -1.0, float("nan"), float("inf")])
def test_invalid_peer_removed_from_both_days_and_current_pair_required(invalid):
    panel = _panel().with_columns(
        pl.when((pl.col("symbol") == "E") & (pl.col("date") == _day(78)))
        .then(invalid)
        .otherwise(pl.col("amount"))
        .alias("amount")
    )
    a = _a(panel)
    assert a["_r691_peers"][-3:].to_list() == [3, 3, 4]
    assert a["r691_raw"][-3:-1].to_list() == [None, None]
    assert a["r691_raw"][-1] == pytest.approx(-2)
    assert a["_r691_pairs"][-1] == 58
    assert (
        _a(
            panel.rename({"symbol": "s"}).with_columns(
                pl.col("s").replace({"E": "A", "A": "E"}).alias("symbol")
            )
        )["r691_raw"][-2]
        is None
    )


def test_industry_changes_filter_both_dates_without_rewriting_history():
    panel = _panel(symbols="ABCDEF").with_columns(
        pl.when((pl.col("symbol") == "F") & (pl.col("date") < _day(80)))
        .then(pl.lit("J"))
        .otherwise(pl.col("industry_l1"))
        .alias("industry_l1")
    )
    a = _a(panel)
    assert a["_r691_peers"][-1] == 4
    assert a["_r691_share"][-1] == pytest.approx(1.01**2 / (1.01**2 + 4))
    assert a["r691_raw"][-1] == pytest.approx(-2)
    switched = _panel().with_columns(
        pl.when(pl.col("date") >= _day(79))
        .then(pl.lit("J"))
        .otherwise(pl.col("industry_l1"))
        .alias("industry_l1")
    )
    a = _a(switched)
    assert a["r691_raw"][-2] is None
    assert a["_r691_pairs"][-1] == 59
    assert a["r691_raw"][-1] == pytest.approx(-2)


def test_degenerate_after_last_distinct_contraction_rolls_out():
    panel = _panel(cycle=(8.0, 4.0)).with_columns(
        pl.when((pl.col("date") == _day(1)) & (pl.col("symbol") != "A"))
        .then(2.0)
        .otherwise(pl.col("amount"))
        .alias("amount")
    )
    a = _a(panel)
    assert a["r691_raw"][60] is not None
    assert a["r691_raw"][61:].null_count() == 20


def test_no_industry_does_not_create_a_peer_group():
    a = _a(_panel().with_columns(pl.lit(None).alias("industry_l1")))
    assert a["_r691_peers"].max() == 0
    assert a["r691_raw"].null_count() == a.height


def test_calendar_uses_fixed_pool_dates_only():
    data = _panel().filter(pl.col("date") != _day(50))
    result = _a(data)
    assert result["_r691_pairs"][-1] == 60
    assert result["_r691_share"][50] is not None


def test_isolated_amount_adapter_and_selection():
    import research_r690_peer_accrual_improvement as prior

    assert prior.engine.FACTOR_ID == "r690_raw"
    assert runner.engine.FACTOR_ID == "r691_raw"
    assert runner.engine.candidate_spec()["factor_direction"] == "high"
    assert runner.engine.candidate_spec()["candidate_weight"] == 0.05
    plan = runner.engine.run_plan()
    assert plan["research_id"] == "R691"
    assert len(plan["new_runs"]) == len(plan["reuse_runs"]) == 12
    point = {
        "mean_incremental_excess_annual": 0.01,
        "compounded_incremental_return": 0.02,
        "min_incremental_sharpe": -2.0,
    }
    choose = runner.adapter.select_candidate_increment
    assert choose(point)["selected_variant"] == runner.CANDIDATE_VARIANT
    assert choose(point)["selection_policy"].startswith("r691_")
    assert not choose({**point, "compounded_incremental_return": 0})["selection_eligible"]
    assert not choose({**point, "mean_incremental_excess_annual": -0.02})["selection_eligible"]
    assert prior.engine.FACTOR_ID == "r690_raw"


def test_report_distinguishes_training_paths_and_ineligible_validation():
    m = {
        "design": {
            "score_diagnostics": {
                "windows": {
                    "train": {"candidate_coverage": 0.92},
                    "full": {"candidate_coverage": 0.91},
                },
                "train_valid_medians": {
                    "_r691_peers": 7,
                    "_r691_pairs": 52,
                    "_r691_contractions": 28,
                },
            },
            "train_daily_rank_correlations": {"成交额": {"mean": 0.1, "n_dates": 60}},
        },
        "validation_confirmation": {"not_run_as_confirmation": True},
        "train_comparison": {
            "folds": {"annual_excess_delta": -0.01, "total_return_delta": 0.02},
            "continuous": {"annual_excess_delta": 0.03, "total_return_delta": 0.04},
        },
        "risk_return": {
            "fold_profiles": {},
            "profiles": {runner.CANDIDATE_VARIANT: {"full": {"5x": {"annualized_return": 0.12}}}},
        },
    }
    text = runner._report(m)
    assert "训练未入选" in text and "连续训练" in text
    assert "-1.0000" in text and "+3.0000" in text
    assert "full | 5x | K7 + R691 | 12.0000%" in text
    assert "R690" not in text
