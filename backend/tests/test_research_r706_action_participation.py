import sys
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import polars as pl
import pytest
from polars.testing import assert_frame_equal

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))


@pytest.fixture(scope="module")
def r():
    import research_r706_action_participation

    return research_r706_action_participation


def _day(i):
    return date(2022, 1, 1) + timedelta(days=2 * i)


def _quotes(n=24, width=31):
    # S00 has a pre-event median of 2 and post-event median of 6 in market units.
    # The raw market amount doubles after the event. A single extreme must not dominate.
    ratios = [1, 4, 2, 2, 3, 900, 4, 6, 500, 5, 7]
    return (
        pl.DataFrame(
            {
                "date": [_day(i) for i in range(n)],
                "market": [10.0 if i <= 5 else 20.0 for i in range(n)],
                "ratio": (ratios + [1] * n)[:n],
                "close": [float(i + 1) for i in range(n)],
            }
        )
        .join(pl.DataFrame({"symbol": [f"S{i:02}" for i in range(width)]}), how="cross")
        .select(
            "date",
            "symbol",
            "close",
            (
                pl.col("market")
                * pl.when(pl.col("symbol") == "S00").then(pl.col("ratio")).otherwise(1)
            ).alias("amount"),
        )
    )


def _actions(*days, ex=0.97, symbol="S00"):
    return pl.DataFrame(
        {"symbol": [symbol] * len(days), "trade_date": list(days), "ex_factor": [ex] * len(days)},
        schema={"symbol": pl.String, "trade_date": pl.Date, "ex_factor": pl.Float64},
    )


def _values(r, q, actions):
    return r.r706_feature_panel(q, actions).filter(pl.col("symbol") == "S00")["r706_raw"].to_list()


def _set_amount(q, day, value, symbol="S00"):
    return q.with_columns(
        pl.when((pl.col("symbol") == symbol) & (pl.col("date") == day))
        .then(value)
        .otherwise(pl.col("amount"))
        .alias("amount")
    )


def test_market_adjustment_median_event_day_exclusion_and_first_eligible_day(r):
    q = _quotes(width=30)
    out = r.r706_feature_panel(q.reverse(), _actions(_day(5)))
    assert_frame_equal(out.select("date", "symbol"), q.select("date", "symbol"))
    a = out.filter(pl.col("symbol") == "S00")
    assert a["r706_raw"].to_list() == [None] * 10 + [3.0] * 14
    assert a["_r706_mom20"][20] == pytest.approx(20.0)
    assert out["r706_raw"].count() == 14
    changed = _set_amount(q, _day(5), 0.1).with_columns(
        pl.lit(None, dtype=pl.Float64).alias("close")
    )
    assert _values(r, changed, _actions(_day(5), ex=2.0))[10] == 3.0


def test_prefix_needs_no_future_prices_actions_or_action_detail(r):
    q = _quotes()
    prefix = q.filter(pl.col("date") <= _day(10))
    expected = r.r706_feature_panel(prefix, _actions(_day(5)))
    later = _set_amount(q, _day(11), 1e9).with_columns(
        pl.lit(123.0).alias("r706_raw"), pl.lit(-99.0).alias("forward_return_5d")
    )
    actions = _actions(_day(12), _day(5), ex=1.01).with_columns(pl.lit(999.0).alias("dividend"))
    assert_frame_equal(expected, r.r706_feature_panel(later, actions).head(prefix.height))
    assert _values(r, q, _actions(_day(5), _day(12)))[10:18] == [
        3.0,
        3.0,
        None,
        None,
        None,
        None,
        None,
        pytest.approx(1 / 6),
    ]


def test_age_is_inclusive_through_251_and_calendar_gaps_count(r):
    q = _quotes(n=259)
    q = q.filter(~((pl.col("symbol") == "S00") & (pl.col("date") == _day(14))))
    out = r.r706_feature_panel(q, _actions(_day(5))).filter(pl.col("symbol") == "S00")
    assert _day(14) not in out["date"]
    assert out["r706_raw"].tail(3).to_list() == [3.0, None, None]


@pytest.mark.parametrize("bad", [None, float("inf"), float("nan"), -1.0, 0.0])
def test_current_and_event_amount_must_be_finite_positive(r, bad):
    q = _set_amount(_quotes(), _day(11), bad)
    assert _values(r, q, _actions(_day(5)))[10:13] == [3.0, None, 3.0]
    q = _set_amount(_quotes(), _day(13), bad)
    assert _values(r, q, _actions(_day(5), _day(13)))[12:] == [3.0] + [None] * 11


@pytest.mark.parametrize("gap", [12, 14, 18])
def test_missing_pre_event_or_post_day_never_revives_an_older_event(r, gap):
    q = _quotes().filter(~((pl.col("symbol") == "S00") & (pl.col("date") == _day(gap))))
    out = r.r706_feature_panel(q, _actions(_day(5), _day(14))).filter(pl.col("symbol") == "S00")
    assert out["r706_raw"][10] == 3.0
    assert out.filter(pl.col("date") >= _day(14))["r706_raw"].count() == 0


def test_non_market_event_resets_until_next_observable_event(r):
    events = _actions(_day(5), _day(11) + timedelta(days=1), _day(18))
    vals = _values(r, _quotes(), events)
    assert vals[10:] == [3.0, 3.0] + [None] * 11 + [1.0]


def test_new_event_before_completion_prevents_delayed_signal(r):
    vals = _values(r, _quotes(), _actions(_day(5), _day(8)))
    assert vals[:13] == [None] * 13
    assert vals[13] == pytest.approx(1 / 4)


def test_invalid_or_unit_factors_do_not_reset_and_no_event_stays_missing(r):
    q = _quotes()
    events = pl.concat(
        [
            _actions(_day(5), ex=1.0 - 2e-10),
            *[
                _actions(_day(i), ex=value)
                for i, value in enumerate(
                    [None, -1.0, 0.0, float("nan"), float("inf"), 1.0, 1.0 + 5e-11], start=11
                )
            ],
        ]
    )
    assert _values(r, q, events)[10:] == [3.0] * 14
    assert _values(r, q, _actions()) == [None] * 24
    assert _values(r, q, _actions(_day(4))) == [None] * 24


def test_market_median_requires_30_valid_stocks_on_each_ratio_day(r):
    q = _quotes(width=30)
    for i in (0, 10):
        bad = _set_amount(q, _day(i), 0.0, "S01")
        assert _values(r, bad, _actions(_day(5))) == [None] * 24
    # Neither the event date nor a later holding day contributes a market ratio.
    q = _set_amount(_set_amount(q, _day(5), None, "S01"), _day(12), 0.0, "S01")
    assert _values(r, q, _actions(_day(5)))[12] == 3.0


def test_scoped_dates_non_trading_partition_and_duplicate_rejection(r):
    q = _quotes(1)
    days = [
        date(2018, 12, 31),
        date(2019, 1, 2),
        date(2026, 10, 15),
        date(2026, 11, 5),
        date(2026, 11, 6),
    ]
    q = pl.concat([q.with_columns(pl.lit(day).alias("date")) for day in days])
    out = r.r706_feature_panel(q, _actions(*days))
    assert out["date"].unique().sort().to_list() == [days[1], days[3]]
    with pytest.raises(ValueError, match="duplicate"):
        r.r706_feature_panel(q, _actions(days[3], days[3]))
    with pytest.raises(ValueError, match="duplicate"):
        r.r706_feature_panel(pl.concat([q, q.tail(32)]), _actions())
    with pytest.raises(ValueError, match="amount"):
        r.r706_feature_panel(q.drop("amount"), _actions())
    with pytest.raises(ValueError, match="ex_factor"):
        r.r706_feature_panel(q, _actions(days[1]).with_columns(pl.lit(True).alias("ex_factor")))


def test_source_hashes_cover_warmup_and_unusable_events_but_exclude_outside_data(r):
    start, end = r.runtime.OUTER_WINDOWS["full"]
    dates = [start - timedelta(days=i) for i in range(256, -1, -1)] + [end]
    q = _quotes(len(dates), width=1).with_columns(pl.Series("date", dates))
    a = _actions(dates[0], date(2026, 10, 15))
    source = r._source_binding(q, a)
    assert source["warmup_dates"] == 256 and source["first_required_date"] == str(dates[0])
    assert source["event_count"] == 2 and source["off_calendar_events"] == 1
    more = pl.concat(
        [a, _actions(dates[1], symbol="OTHER"), _actions(date(2018, 12, 31), date(2026, 11, 6))]
    )
    assert r._source_binding(q.reverse(), more.reverse()) == source
    assert (
        r._source_binding(_set_amount(q, dates[0], 55.0), a)["amount_sha256"]
        != source["amount_sha256"]
    )
    assert (
        r._source_binding(q, _actions(dates[0], ex=0.96))["actions_sha256"]
        != source["actions_sha256"]
    )
    assert (
        r._source_binding(q, pl.concat([a, _actions(start, ex=1.0)]))["actions_sha256"]
        != source["actions_sha256"]
    )
    with pytest.raises(RuntimeError, match="warmup"):
        r._source_binding(q.slice(1), a)


def test_train_correlations_and_raw_fingerprint_use_their_own_windows(r):
    start, end = r.runtime.OUTER_WINDOWS["train"]
    days = [start, end, end + timedelta(days=2)]
    sample = pl.DataFrame({"date": days}).join(pl.DataFrame({"i": range(30)}), how="cross")
    direction = pl.when(pl.col("date") > end).then(-1).otherwise(1)
    sample = sample.with_columns(
        pl.col("i").cast(pl.Float64).alias("r706_raw"),
        *[(direction * pl.col("i")).alias(key) for key in r.REFERENCES.values()],
        pl.col("i").cast(pl.String).alias("symbol"),
    )
    for row in r._train_correlations(sample).values():
        assert row["n_dates"] == 2 and row["mean"] == pytest.approx(1.0)
    assert r._raw_factor_sha256(sample.reverse()) == r._raw_factor_sha256(sample)
    assert r._raw_factor_sha256(sample.head(60)) != r._raw_factor_sha256(sample)


def test_benchmark_binding_hashes_r554_input_without_computing_returns(r):
    start, end = date(2022, 5, 5), date(2026, 11, 5)
    frame = pl.DataFrame({"date": [end, start], "close": [2345.0, 1234.0]})

    def synthetic_index(symbol, first, last, *, columns):
        assert (symbol, first, last, columns) == ("000300.SH", start, end, ["date", "close"])
        return frame

    repo = SimpleNamespace(get_index_daily=synthetic_index)
    service = SimpleNamespace(engine=SimpleNamespace(repo=repo))
    binding = r._benchmark_binding(service)
    assert (
        binding["rows"] == 2
        and binding["first_date"] == str(start)
        and binding["last_date"] == str(end)
    )
    frame = frame.reverse()
    assert r._benchmark_binding(service) == binding
    frame = frame.with_columns((pl.col("close") * 2).alias("close"))
    assert r._benchmark_binding(service)["sha256"] != binding["sha256"]


def test_private_evidence_grid_selection_and_high_rank_fallback(r):
    import research_r705_capital_overhang as old

    assert old.engine.FACTOR_ID == "r705_raw"
    assert r.base.PREREG_PATH.name == "r706_action_participation_preregistration.json"
    assert r.base.RESULT_PATH.name == "r706_action_participation_result.json"
    assert r.base._run is r._run and r.base._preregistration_payload is r._preregistration_payload
    plan = r.engine.run_plan()
    assert plan["research_id"] == "R706" and len(plan["new_runs"]) == len(plan["reuse_runs"]) == 12
    point = {
        "mean_incremental_excess_annual": 0.01,
        "compounded_incremental_return": 0.02,
        "min_incremental_sharpe": -1.0,
    }
    choose = r.adapter.select_candidate_increment
    assert choose(point)["selected_variant"] == "action_participation_high_raw_w0p05"
    assert choose(point)["selection_policy"].startswith("r706_")
    for field in ("mean_incremental_excess_annual", "compounded_incremental_return"):
        assert not choose({**point, field: 0.0})["selection_eligible"]
    days = sorted(
        {s for s, _ in r.engine.OUTER_WINDOWS.values()} | {f["start"] for f in r.engine.FOLDS}
    )
    panel = (
        pl.DataFrame({"date": days})
        .join(
            pl.DataFrame(
                {"symbol": [f"S{i:02}" for i in range(31)], "r706_raw": [*range(30), None]}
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


@pytest.mark.parametrize("nested", [False, True], ids=["initial", "nested"])
def test_k7_load_uses_only_existing_core_and_restores_builder_on_exit(r, monkeypatch, nested):
    import research_r531_factor_library_core as r531
    import research_r532_factor_library_core_stability as r532

    original = r532.build_core
    membership = pl.DataFrame({"date": [_day(1)] * 2, "symbol": ["A", "B"]})
    inputs = {
        "r531": r531,
        "candidates": {
            "a": SimpleNamespace(candidate=SimpleNamespace(family={"direction": "high"}))
        },
        "frames": {"a": membership.with_columns(pl.Series("factor_value", [4.0, 3.0]))},
        "membership": membership,
        "context": None,
    }

    def forbidden(*_args):
        pytest.fail("unexpected IC calculation")

    def synthetic_loader(root):
        assert root == r.ROOT
        module = r.runtime.r533._load_script_module("research_r532_factor_library_core_stability")
        return module.build_core(inputs, [{"family_id": "a"}])

    monkeypatch.setattr(r531, "_core_ic", forbidden)
    monkeypatch.setattr(r.runtime, "_load_prepared", synthetic_loader)
    loader = (lambda: synthetic_loader(r.ROOT)) if nested else None
    core, stats, gate = r._load_k7_inputs(loader)
    assert core["factor_value"].to_list() == [1.0, 0.5] and stats is gate is None
    assert r532.build_core is original
    inputs["frames"] = {}
    with pytest.raises(KeyError):
        r._load_k7_inputs(loader)
    assert r532.build_core is original
