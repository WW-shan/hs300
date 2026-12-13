import sys
from datetime import date
from pathlib import Path

import polars as pl
import pytest
from polars.testing import assert_frame_equal

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r690_peer_accrual_improvement as runner

r690_feature_panel = runner.r690_feature_panel

Q2, Q3, FY, Q1, H1 = map(
    date.fromisoformat,
    (
        "2022-06-30",
        "2022-09-30",
        "2022-12-31",
        "2023-03-31",
        "2023-06-30",
    ),
)
A, B, C, D = map(date.fromisoformat, ("2023-04-24", "2023-04-25", "2023-04-26", "2023-04-27"))


def _reports(rows):
    return pl.DataFrame(
        [(s, q, announced, value, announced, 10.0, 2.0) for s, q, announced, value in rows],
        schema={
            "symbol": pl.String,
            "period_end": pl.Date,
            "_announce_accrual": pl.Date,
            "accrual": pl.Float64,
            "_announce_metrics": pl.Date,
            "roe": pl.Float64,
            "bps": pl.Float64,
        },
        orient="row",
    )


def _prices(days=(A, B, C, D), groups=("tech",)):
    return pl.DataFrame(
        [(str(i), day, industry, 2.0, 200.0) for day in days for i, industry in enumerate(groups)],
        schema=["symbol", "date", "industry_l1", "raw_close", "close"],
        orient="row",
    )


@pytest.mark.parametrize("fy_date,q1_date", [(A, C), (C, A)])
def test_both_announcements_must_be_past_and_old_period_cannot_override(fy_date, q1_date):
    reports = _reports([("0", Q1, q1_date, 1), ("0", FY, fy_date, 4)])
    frame = r690_feature_panel(_prices().reverse(), reports)
    assert frame["_r690_improvement"].to_list() == [None, None, None, 3]
    assert frame["_r690_accrual"][-1] == 1
    perturbed = reports.with_columns(
        pl.when(pl.col("_announce_accrual") == C)
        .then(999)
        .otherwise(pl.col("accrual"))
        .alias("accrual")
    )
    assert_frame_equal(frame.head(3), r690_feature_panel(_prices(), perturbed).head(3))


def test_same_day_fy_and_q1_use_fy_lag_before_collapsing_dates():
    snapshot = _reports([("0", Q1, B, 1), ("0", Q3, A, 10), ("0", FY, B, 4)])
    frame = r690_feature_panel(_prices(), snapshot)
    assert frame["_r690_improvement"].to_list() == [None, None, 3, 3]
    assert frame["_r690_accrual"].to_list() == [None, 10, 1, 1]


def test_gap_supersedes_valid_pair_and_adjacent_next_report_recovers():
    snapshot = _reports([("0", Q2, Q3, 5), ("0", Q3, A, 4), ("0", Q1, B, 2), ("0", H1, C, 3)])
    assert r690_feature_panel(_prices(), snapshot)["_r690_improvement"].to_list() == [
        None,
        1,
        None,
        -1,
    ]


@pytest.mark.parametrize("bad", [None, float("nan"), float("inf")])
def test_missing_accrual_invalidates_current_and_next_pair(bad):
    snapshot = _reports([("0", Q3, FY, 5), ("0", FY, A, 4), ("0", Q1, B, bad), ("0", H1, C, 3)])
    assert r690_feature_panel(_prices(), snapshot)["_r690_improvement"].to_list() == [
        None,
        1,
        None,
        None,
    ]


def test_missing_announcement_on_either_leg_blocks_pair():
    reports = _reports([("0", FY, None, 4), ("0", Q1, B, 1), ("1", FY, A, 4), ("1", Q1, None, 1)])
    frame = r690_feature_panel(_prices([C], ["tech"] * 2), reports)
    assert frame["_r690_improvement"].to_list() == [None, None]


def test_shared_valid_sample_ties_and_minimum_industry_size_by_day():
    groups = ["tech"] * 11 + ["bank"] * 4 + [None] * 5 + ["  "] * 5
    prices = _prices([B, C], groups).with_columns(
        pl.when((pl.col("symbol") == "4") & (pl.col("date") == C))
        .then(pl.lit("bank"))
        .otherwise(pl.col("industry_l1"))
        .alias("industry_l1")
    )
    rows = []
    for i in range(len(groups)):
        delta = [0, 0, 2, 3, 4, None][i] if i < 6 else -2
        rows.extend([(str(i), FY, Q1, delta), (str(i), Q1, A, 0)])
    reports = _reports(rows).with_columns(
        pl.col("symbol")
        .replace_strict(
            {
                "0": 10.0,
                "1": 20.0,
                "2": 20.0,
                "3": 40.0,
                "4": 50.0,
                "6": 0.0,
                "7": -1.0,
                "8": float("nan"),
            },
            default=1.0,
        )
        .alias("roe"),
        pl.col("symbol").replace_strict({"9": 0.0, "10": None}, default=2.0).alias("bps"),
    )
    frame = r690_feature_panel(prices, reports)
    assert frame.height == prices.height
    assert "close" not in frame.columns
    today = frame.filter(pl.col("date") == B)
    valid = today.filter(pl.col("r690_raw").is_not_null())
    assert valid["symbol"].to_list() == list("01234")
    assert valid["_r690_peer_n"].to_list() == [5] * 5
    assert valid["_r690_ep"].to_list() == pytest.approx([0.1, 0.2, 0.2, 0.4, 0.5])
    assert valid["_r690_p_ep"].to_list() == pytest.approx([0.1, 0.4, 0.4, 0.7, 0.9])
    assert valid["_r690_p_improvement"].to_list() == pytest.approx([0.2, 0.2, 0.5, 0.7, 0.9])
    assert valid["r690_raw"].to_list() == pytest.approx([-0.06, -0.24, 0.0, 0.28, 0.72])
    later = frame.filter((pl.col("date") == C) & pl.col("r690_raw").is_not_null())
    assert set(later["symbol"]) == {"4", "11", "12", "13", "14"}


def test_metrics_use_independent_gate_and_future_report_cannot_change_prior_rows():
    prices = _prices(groups=["tech"] * 5)
    reports = _reports([(s, q, A, v) for s in "01234" for q, v in [(FY, 4), (Q1, 1)]]).with_columns(
        pl.lit(B).alias("_announce_metrics")
    )
    later = _reports([("0", H1, C, 999)])
    frame = r690_feature_panel(prices, pl.concat([reports, later]))
    assert frame.filter(pl.col("symbol") == "0")["_r690_ep"].to_list() == [
        None,
        None,
        0.1,
        0.1,
    ]
    assert_frame_equal(
        frame.filter(pl.col("date") <= C), r690_feature_panel(prices, reports).head(15)
    )


def test_raw_high_score_isolated_from_previous_rounds():
    import research_r686_distance_to_high_60d_residual as previous

    engine = runner.engine
    assert engine is not previous.engine
    assert previous.engine.FACTOR_DIRECTION == "low"
    assert engine.candidate_spec()["factor_direction"] == "high"
    assert engine.FACTOR_MODE == "raw"
    assert engine.CANDIDATE_WEIGHT == 0.05
    plan = engine.run_plan()
    assert plan["research_id"] == "R690"
    assert len(plan["new_runs"]) == len(plan["reuse_runs"]) == 12
    assert {r["variant"] for r in plan["new_runs"]} == {runner.CANDIDATE_VARIANT}
    numerator, denominator = 0.2 + 1.5 * 0.6 + 0.25 * 0.4, 1.5 + 1.5 + 0.25
    baseline = numerator / denominator * 100
    frame = pl.DataFrame(
        {
            "date": [A] * 32,
            "symbol": [f"S{i:02d}" for i in range(32)],
            "r690_raw": [*map(float, range(30)), None, float("nan")],
            "core_score": 50.0,
            "_core_numerator": 0.2,
            "_core_denominator": 1.5,
            "_r657_rank_ep_raw": 0.6,
            "_r657_rank_cash_quality_residual": 0.4,
            "_fallback": False,
            "_n_active": 13,
            engine.BASELINE_SCORE_FIELD: baseline,
        }
    )
    assert engine.candidate_rank_frame(frame.head(29))[engine.RAW_RANK_FIELD].null_count() == 29
    days = [
        date.fromisoformat(s)
        for s in ["2022-12-30", "2023-12-29", "2024-12-31", "2025-06-02", "2026-11-05"]
    ]
    panel = pl.concat([frame.with_columns(pl.lit(day).alias("date")) for day in days])
    scored, diag = engine._materialize_candidate_scores(panel)
    assert diag["base_score_reconstruction_max_abs_diff"] < 1e-9
    scores = scored.head(32)[engine.SCORE_FIELD].to_list()
    assert scores[0] == pytest.approx(numerator / (denominator + 0.05) * 100)
    assert scores[29] == pytest.approx((numerator + 0.05) / (denominator + 0.05) * 100)
    assert scores[30:] == pytest.approx([baseline, baseline])


@pytest.mark.parametrize(
    "mean,compound,eligible",
    [
        (0.01, 0.03, True),
        (0.01, 0, False),
        (0, 0.01, False),
        (True, 0.01, False),
        (None, 0.01, False),
    ],
)
def test_train_selection_and_validation(mean, compound, eligible):
    point = {"mean_incremental_excess_annual": mean, "compounded_incremental_return": compound}
    selection = runner.round_adapter.select_candidate_increment(point)
    assert selection["selection_eligible"] is eligible
    assert selection["selection_policy"].startswith("r690_")
    assert "vwap" not in str(selection)
    if not eligible:
        assert runner.engine.validation_confirmation(selection, {})["not_run_as_confirmation"]
        return
    for candidate, control, expected in (
        (0.01, 0, True),
        (-0.01, -0.02, False),
        (0.02, 0.02, False),
    ):
        runs = {
            f"{v}|validation|2x": {"metrics": {"excess_hs300_annual": excess}}
            for v, excess in zip(runner.engine.VARIANTS, (control, candidate), strict=True)
        }
        assert (
            runner.engine.validation_confirmation(selection, runs)["validation_confirmed"]
            is expected
        )


def test_chart_adapter_forwards_real_values_and_new_prefix(monkeypatch, tmp_path):
    from app.factor_research import standard_parameter_mc

    plot = standard_parameter_mc.plot_parameter_artifacts

    def inspect(points, *args, **kwargs):
        assert points[0]["train_return"] == 0.04
        assert points[0]["validation_return"] == -0.02
        assert points[0]["mdd"] == -0.1
        return plot(points, *args, **kwargs)

    monkeypatch.setattr(standard_parameter_mc, "plot_parameter_artifacts", inspect)
    grid = [
        {
            "train": {"stats": {"annual_return": 0.04, "max_drawdown": -0.1}},
            "validation": {"stats": {"annual_return": -0.02}},
        }
    ]
    paths, _ = runner.round_adapter._parameter_artifacts({"grid": grid}, tmp_path)
    assert len(paths) == 3 and all(p["path"].startswith("r690_") for p in paths)


def test_train_correlations_exclude_later_days():
    panel = pl.DataFrame(
        {"date": [A] * 30 + [date(2025, 1, 2)] * 30, "r690_raw": list(range(30)) * 2}
    )
    panel = panel.with_columns(
        pl.Series(name, list(range(30)) + list(reversed(range(30))))
        for name in (
            "_r690_improvement",
            "_r690_accrual",
            "_r690_ep",
            runner.runtime.SCORE_FIELD,
            "_r657_rank_cash_quality_raw",
            "_r657_rank_cash_quality_residual",
        )
    )
    correlations = runner._train_correlations(panel)
    assert correlations["low_accrual"]["mean"] == pytest.approx(-1)
    assert correlations["ep"]["mean"] == pytest.approx(1)
    assert all(x["n_dates"] == 1 for x in correlations.values())


def test_train_disclosure_keeps_separate_fold_and_continuous_paths():
    point = {"mean_incremental_excess_annual": 0.03, "compounded_incremental_return": 0.04}
    runs = {
        f"{v}|train|2x": {
            "stats": {"total_return": total},
            "metrics": {"excess_hs300_annual": annual},
        }
        for v, total, annual in zip(runner.engine.VARIANTS, [0.10, 0.07], [0.04, 0.03], strict=True)
    }
    comparison = runner._train_comparison(runs, point)
    assert comparison["folds"]["total_return_delta"] == 0.04
    assert comparison["continuous"]["total_return_delta"] == pytest.approx(-0.03)
    assert comparison["continuous"]["annual_excess_delta"] == pytest.approx(-0.01)
    assert comparison["continuous"]["selection"] is False


def test_preflight_rejects_candidate_drift(monkeypatch):
    class Frozen:
        @staticmethod
        def read_bytes():
            return b'{"created_at":"original","parameters":{"score_fingerprint":"expected"}}'

    monkeypatch.setattr(runner, "PREREG_PATH", Frozen())
    monkeypatch.setattr(runner.runtime, "verify_sidecar", lambda path: "f" * 64)
    monkeypatch.setattr(
        runner,
        "_preregistration_payload",
        lambda loaded: {"created_at": "today", "parameters": {"score_fingerprint": "changed"}},
    )
    with pytest.raises(RuntimeError, match="drift"):
        runner.preflight({})


def test_absent_quarter_carries_last_disclosed_pair_until_next_update():
    # Q1 is entirely absent. The H1 release first becomes usable on September 1.
    release = date(2023, 8, 31)
    days = [B, date(2023, 6, 30), release, date(2023, 9, 1)]
    snapshot = _reports([("0", Q3, FY, 5), ("0", FY, A, 4), ("0", H1, release, 2)])
    frame = r690_feature_panel(_prices(days), snapshot)
    assert frame["_r690_improvement"].to_list() == [1, 1, 1, None]


@pytest.mark.parametrize("eligible", [True, False])
def test_report_covers_both_training_paths_cost_grid_and_confirmation(eligible):
    point = {
        "mean_incremental_excess_annual": 0.01 if eligible else -0.01,
        "compounded_incremental_return": 0.02,
    }
    selection = runner.round_adapter.select_candidate_increment(point)
    runs = {
        f"{v}|{window}|2x": {
            "metrics": {"excess_hs300_annual": excess},
            "stats": {"total_return": -excess},
        }
        for v, excess in zip(runner.engine.VARIANTS, [0.01, 0.04], strict=True)
        for window in ("validation", "train")
    }
    risk = {"profiles": {}, "fold_profiles": {}}
    for variant in runner.engine.VARIANTS:
        for row in runner.engine.run_plan()["new_runs"]:
            window = row["window"]
            section = "profiles" if window in runner.runtime.OUTER_WINDOWS else "fold_profiles"
            risk[section].setdefault(variant, {}).setdefault(window, {})[row["cost"]] = {
                "annualized_return": 0.12
            }
    report = runner._report(
        {
            "selection": selection,
            "validation_confirmation": runner.engine.validation_confirmation(selection, runs),
            "risk_return": risk,
            "train_comparison": runner._train_comparison(runs, point),
            "design": {
                "score_diagnostics": {"windows": {"full": {"candidate_coverage": 0.86}}},
                "train_daily_rank_correlations": {"improvement": {"n_dates": 32, "mean": 0.821}},
            },
        }
    )
    assert "R690" in report and "0.8210" in report and "86.00%" in report
    assert "连续训练" in report and "-3.0000" in report and "+2.0000" in report
    assert report.count("12.0000%") == 24
    assert report.count("| full | 5x |") == report.count("| f1 | 2x |") == 2
    assert ("验证确认" if eligible else "未入选") in report


def test_control_curve_drift_fails_closed(monkeypatch):
    record = {
        "key": "control|full|2x",
        "variant": runner.CONTROL_VARIANT,
        "window": "full",
        "cost": "2x",
    }
    expected = {**record, "metrics": {"comparison": {"curve_sha256": "original"}}}
    monkeypatch.setattr(runner.engine, "control_records", lambda root: [record])
    monkeypatch.setattr(
        runner.engine.recovery,
        "_replay_one",
        lambda loaded, row: {"metrics": {"comparison": {"curve_sha256": "changed"}}},
    )
    with pytest.raises(RuntimeError, match="R673A control curve"):
        runner._replay_controls({}, [expected])
