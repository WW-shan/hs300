import sys
from datetime import date, timedelta
from pathlib import Path

import polars as pl
import pytest
from polars.testing import assert_frame_equal

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))


@pytest.fixture(scope="module")
def r():
    import research_r705_capital_overhang

    return research_r705_capital_overhang


def _day(i):
    return date(2022, 1, 1) + timedelta(days=2 * i)


def _quotes(n=243, symbol="A", *, prices=None, rates=None, default=0.0):
    return pl.DataFrame(
        {
            "symbol": [symbol] * n,
            "date": [_day(i) for i in range(n)],
            "close": [(prices or {}).get(i, 20.0) for i in range(n)],
            "volume": [1.0] * n,
            "turnover_rate": [(rates or {}).get(i, default) for i in range(n)],
        }
    )


def test_first_valid_day_percent_units_and_oldest_observation_expiry(r):
    # At 240 the two weights are 0.5 * (1 - 0.2) and 0.2, giving cost 12.
    q = _quotes(prices={0: 10.0, 239: 16.0}, rates={0: 50.0, 239: 20.0})
    out = r.r705_feature_panel(q.reverse())
    assert_frame_equal(out.select("symbol", "date"), q.select("symbol", "date"))
    assert out["r705_raw"].head(240).null_count() == 240
    assert out["r705_raw"][240] == pytest.approx(0.4)
    assert out["r705_raw"][241] == pytest.approx(0.2)
    assert out["_r705_mom240"][240] == pytest.approx(1.0)
    assert out["_r705_high60"][239] == pytest.approx(-0.2)
    assert out["_r705_turn20"][240] == pytest.approx(1.0)


def test_sub_one_percent_is_never_inferred_to_be_a_fraction(r):
    # 0.5% of 10 survives 25% turnover at 20. No initial holders are imputed.
    q = _quotes(prices={238: 10.0}, rates={238: 0.5, 239: 25.0})
    assert r.r705_feature_panel(q)["r705_raw"][240] == pytest.approx(3 / 406)


def test_total_replacement_resets_cost_and_zero_weight_is_missing(r):
    q = _quotes(
        prices={50: 500.0, 210: 80.0, 238: 30.0, 239: 22.0},
        rates={50: 45.0, 210: 100.0, 238: 100.0, 239: 25.0},
    )
    out = r.r705_feature_panel(pl.concat([q, _quotes(symbol="B")]).reverse())
    assert out.filter(pl.col("symbol") == "A")["r705_raw"][240] == pytest.approx(-0.4)
    assert out.filter(pl.col("symbol") == "B")["r705_raw"].null_count() == q.height


def test_current_price_only_and_prefix_are_isolated_from_future_and_unused_fields(r):
    q = _quotes(prices={240: 25.0}, default=2.0)
    out = r.r705_feature_panel(q)
    assert out["r705_raw"][240] == pytest.approx(0.2)
    assert_frame_equal(out.head(241), r.r705_feature_panel(q.head(241)))
    shocked = q.with_columns(
        pl.when(pl.col("date") > _day(240)).then(300.0).otherwise(pl.col("close")).alias("close"),
        pl.when(pl.col("date") >= _day(240))
        .then(100.0)
        .otherwise(pl.col("turnover_rate"))
        .alias("turnover_rate"),
        pl.lit(123.0).alias("r705_raw"),
        pl.lit(-25.0).alias("raw_close"),
        pl.lit(999.0).alias("forward_return_5d"),
    )
    changed = r.r705_feature_panel(shocked)
    assert changed["r705_raw"][240] == pytest.approx(0.2)
    assert changed["r705_raw"][241] == pytest.approx(1 - 25 / 300)


@pytest.mark.parametrize(
    "field,bad",
    [
        ("turnover_rate", None),
        ("turnover_rate", -0.01),
        ("turnover_rate", 100.01),
        ("turnover_rate", float("nan")),
        ("turnover_rate", float("inf")),
        ("volume", 0.0),
        ("volume", None),
        ("close", -1.0),
        ("close", float("inf")),
    ],
)
def test_invalid_history_is_not_skipped_even_before_a_total_replacement(r, field, bad):
    q = _quotes(default=2.0, rates={239: 100.0}, prices={239: 14.0}).with_columns(
        pl.when(pl.col("date") == _day(1)).then(bad).otherwise(pl.col(field)).alias(field)
    )
    out = r.r705_feature_panel(q)
    assert out["r705_raw"].slice(240, 2).to_list() == [None, None]
    # At 242 the old gap is outside the window. Day 239 replaced all stock,
    # so the denominator is 0.98² + 0.02 * 0.98 + 0.02 = 1.
    assert out["r705_raw"][242] == pytest.approx(0.3 * 0.98**2)


def test_finite_window_normalizes_partial_turnover_without_imputing_starting_cost(r):
    q = _quotes(default=2.0, prices={239: 14.0})
    # Only the trade at 239 has a gain. The 240-day window leaves some stock untraded.
    expected = 0.3 * 0.02 * 0.98**2 / (1 - 0.98**240)
    assert r.r705_feature_panel(q)["r705_raw"][242] == pytest.approx(expected)


def test_padded_market_day_counts_without_fabricating_a_quote(r):
    a = _quotes(default=2.0).filter(pl.col("date") != _day(1))
    b = _quotes(symbol="B", default=2.0)
    out = r.r705_feature_panel(pl.concat([b, a])).filter(pl.col("symbol") == "A")
    assert_frame_equal(out.select("symbol", "date"), a.select("symbol", "date"))
    assert out["r705_raw"].tail(3).to_list() == [None, None, pytest.approx(0.0)]


def test_today_needs_a_valid_quote_but_turnover_enters_tomorrow(r):
    q = _quotes(default=2.0, rates={240: None}, prices={240: 25.0})
    assert r.r705_feature_panel(q)["r705_raw"].tail(3).to_list() == [pytest.approx(0.2), None, None]
    for field in ["volume", "close"]:
        bad = q.with_columns(
            pl.when(pl.col("date") == _day(240)).then(0.0).otherwise(pl.col(field)).alias(field)
        )
        assert r.r705_feature_panel(bad)["r705_raw"][240] is None


def test_cutoff_exclusions_duplicate_rows_and_missing_field(r):
    q = _quotes(5).with_columns(
        pl.Series(
            "date",
            [
                date(2018, 12, 31),
                date(2019, 1, 2),
                date(2026, 10, 15),
                date(2026, 11, 5),
                date(2026, 11, 6),
            ],
        )
    )
    assert r.r705_feature_panel(q)["date"].to_list() == [date(2019, 1, 2), date(2026, 11, 5)]
    with pytest.raises(ValueError, match="duplicate"):
        r.r705_feature_panel(pl.concat([q, q.slice(1, 1)]))
    with pytest.raises(ValueError, match="turnover_rate"):
        r.r705_feature_panel(q.drop("turnover_rate"))
    with pytest.raises(ValueError, match="turnover_rate"):
        r.r705_feature_panel(q.with_columns(pl.lit(True).alias("turnover_rate")))


def test_shared_cli_describes_this_study(r, capsys):
    with pytest.raises(SystemExit) as exc:
        r.base.main(["--help"])
    assert exc.value.code == 0
    assert "R705 tests a single high raw tilt" in capsys.readouterr().out


def test_private_round_high_direction_and_strict_train_selection(r):
    import research_r700_volume_response as old

    assert old.engine.FACTOR_ID == "r700_raw"
    assert r.base.PREREG_PATH.name == "r705_capital_overhang_preregistration.json"
    assert r.base.RESULT_PATH.name == "r705_capital_overhang_result.json"
    assert r.base._run is r._run and r.base._preregistration_payload is r._preregistration_payload
    spec = r.engine.candidate_spec()
    assert (
        spec["factor_id"],
        spec["factor_direction"],
        spec["factor_mode"],
        spec["candidate_weight"],
    ) == ("r705_raw", "high", "raw", 0.05)
    plan = r.engine.run_plan()
    assert plan["research_id"] == "R705" and len(plan["new_runs"]) == len(plan["reuse_runs"]) == 12
    point = {
        "mean_incremental_excess_annual": 0.01,
        "compounded_incremental_return": 0.02,
        "min_incremental_sharpe": -1.0,
    }
    choose = r.adapter.select_candidate_increment
    assert choose(point)["selected_variant"] == "capital_overhang_high_raw_w0p05"
    assert choose(point)["selection_policy"].startswith("r705_")
    for field in ("mean_incremental_excess_annual", "compounded_incremental_return"):
        assert not choose({**point, field: 0.0})["selection_eligible"]


def test_train_correlations_exclude_other_windows_and_use_raw_values(r):
    start, end = r.runtime.OUTER_WINDOWS["train"]
    train = pl.DataFrame({"date": [start, end, end + timedelta(days=1)]}).join(
        pl.DataFrame({"i": range(30)}), how="cross"
    )
    direction = pl.when(pl.col("date") > end).then(-1).otherwise(1)
    sample = train.with_columns(
        pl.col("i").alias("r705_raw"),
        *[(direction * pl.col("i")).alias(key) for key in r.REFERENCES.values()],
    )
    for row in r._train_correlations(sample).values():
        assert row["n_dates"] == 2 and row["mean"] == pytest.approx(1.0)


def test_source_binding_covers_warmup_dates_and_values_only_inside_frozen_scope(r):
    start, end = r.runtime.OUTER_WINDOWS["full"]
    dates = [start - timedelta(days=i) for i in range(240, -1, -1)] + [end]
    q = _quotes(len(dates), default=2.0).with_columns(pl.Series("date", dates))
    binding = r._source_binding(q)
    assert binding["warmup_dates"] == 240
    assert binding["first_date"] == str(dates[0]) and binding["last_date"] == str(end)
    outside = _quotes(3).with_columns(
        pl.Series("date", [date(2018, 12, 31), date(2026, 10, 15), date(2026, 11, 6)])
    )
    assert r._source_binding(pl.concat([q, outside]).reverse()) == binding
    changed = q.with_columns(
        pl.when(pl.col("date") == dates[0])
        .then(100.0)
        .otherwise(pl.col("turnover_rate"))
        .alias("turnover_rate")
    )
    assert r._source_binding(changed)["sha256"] != binding["sha256"]
    with pytest.raises(RuntimeError, match="warmup"):
        r._source_binding(q.slice(1))


def test_missing_values_and_small_cross_sections_keep_k7_unchanged(r):
    days = sorted(
        {s for s, _ in r.engine.OUTER_WINDOWS.values()} | {f["start"] for f in r.engine.FOLDS}
    )
    panel = (
        pl.DataFrame({"date": days})
        .join(
            pl.DataFrame(
                {"symbol": [f"S{i:02}" for i in range(31)], "r705_raw": [*range(30), None]}
            ),
            how="cross",
        )
        .with_columns(
            pl.lit(50.0).alias("core_score"),
            pl.lit(50.0).alias(r.runtime.SCORE_FIELD),
            pl.lit(0.5).alias("_core_numerator"),
            pl.lit(1.0).alias("_core_denominator"),
            pl.lit(True).alias("_fallback"),
            pl.lit(0).alias("_n_active"),
            pl.lit(None, dtype=pl.Float64).alias("_r657_rank_ep_raw"),
            pl.lit(None, dtype=pl.Float64).alias("_r657_rank_cash_quality_residual"),
        )
    )
    scored, diag = r.engine._materialize_candidate_scores(panel)
    score = scored[r.engine.SCORE_FIELD]
    assert diag["base_score_reconstruction_max_abs_diff"] == 0
    assert score[0] == pytest.approx(50 / 1.05)
    assert score[29] == pytest.approx(55 / 1.05)
    assert score[30] == 50.0
    short, _ = r.engine._materialize_candidate_scores(panel.filter(pl.col("symbol") != "S29"))
    assert short[r.engine.SCORE_FIELD].to_list() == [50.0] * short.height
