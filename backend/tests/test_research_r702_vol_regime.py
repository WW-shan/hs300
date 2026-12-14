import sys
from datetime import date, timedelta
from pathlib import Path
from statistics import stdev

import polars as pl
import pytest
from polars.testing import assert_frame_equal

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "scripts"))
import research_r702_vol_regime as r


def _quotes(n=124, symbol="A"):
    days = [date(2023, 1, 1) + timedelta(days=2 * i) for i in range(n)]
    prices = [100.0]
    for i in range(1, n):
        prices.append(prices[-1] * (1 + (0.01 if i % 3 else -0.015) * (1 + i / 200)))
    return pl.DataFrame({"symbol": [symbol] * n, "date": days, "close": prices})


def test_raw_definition_warmup_and_references():
    q = _quotes()
    prices = q["close"].to_list()
    changes = [prices[i] / prices[i - 1] - 1 for i in range(1, len(prices))]
    panel = r.r702_feature_panel(q.reverse())
    assert_frame_equal(panel.select("symbol", "date"), q.select("symbol", "date"))
    assert panel["vol_regime_5_60"].head(60).null_count() == 60
    assert panel["vol_regime_5_60"][60] == pytest.approx(
        stdev(changes[55:60]) / stdev(changes[:60])
    )
    assert panel["vol_regime_5_60"][-1] == pytest.approx(stdev(changes[-5:]) / stdev(changes[-60:]))
    for n in [5, 60]:
        assert panel[f"_r702_vol{n}"][-1] == pytest.approx(stdev(changes[-n:]) * 252**0.5)
    for n in [20, 120]:
        assert panel[f"_r702_mom{n}"][-1] == pytest.approx(prices[-1] / prices[-1 - n] - 1)


def test_r661a_shared_price_path_and_no_precomputed_column_override():
    from app.strategy.scoring import materialize_scoring_columns

    q = _quotes().filter(pl.col("date") != _quotes()["date"][70])
    source = materialize_scoring_columns(q, ["vol_regime_5_60"])
    out = r.r702_feature_panel(q.with_columns(pl.lit(999.0).alias("vol_regime_5_60")))
    assert_frame_equal(
        out.select("date", "symbol", "vol_regime_5_60"),
        source.select("date", "symbol", "vol_regime_5_60"),
    )


def test_symbols_future_and_flat_denominator():
    q = _quotes()
    before = q.head(76)
    flat = _quotes(symbol="B").with_columns(pl.lit(41.0).alias("close"))
    both = r.r702_feature_panel(pl.concat([q, flat]).reverse())
    assert both.filter(pl.col("symbol") == "B")["vol_regime_5_60"].null_count() == flat.height
    assert_frame_equal(both.filter(pl.col("symbol") == "A").head(76), r.r702_feature_panel(before))


def test_cutoff_and_nontrading_partitions_are_excluded():
    q = _quotes(3).with_columns(
        pl.Series("date", [date(2026, 10, 15), date(2026, 11, 5), date(2026, 11, 6)])
    )
    assert r.r702_feature_panel(q)["date"].to_list() == [date(2026, 11, 5)]


def test_duplicate_quote_key_rejected():
    q = _quotes()
    with pytest.raises(ValueError, match="duplicate"):
        r.r702_feature_panel(pl.concat([q, q.head(1)]))


def test_direction_is_applied_once_and_missing_has_no_candidate_weight():
    days = [
        *{start for start, _ in r.engine.OUTER_WINDOWS.values()},
        *[fold["start"] for fold in r.engine.FOLDS],
    ]
    panel = (
        pl.DataFrame({"date": sorted(set(days))})
        .join(
            pl.DataFrame(
                {
                    "symbol": [f"S{i:02}" for i in range(32)],
                    "vol_regime_5_60": [*map(float, range(30)), None, float("inf")],
                }
            ),
            how="cross",
        )
        .with_columns(
            pl.lit(50.0).alias("core_score"),
            pl.lit(0.5).alias("_core_numerator"),
            pl.lit(1.0).alias("_core_denominator"),
            pl.lit(True).alias("_fallback"),
            pl.lit(0).alias("_n_active"),
            pl.lit(None, dtype=pl.Float64).alias("_r657_rank_ep_raw"),
            pl.lit(None, dtype=pl.Float64).alias("_r657_rank_cash_quality_residual"),
            pl.lit(50.0).alias(r.runtime.SCORE_FIELD),
        )
    )
    scored, _ = r.engine._materialize_candidate_scores(panel)
    rank = scored[r.engine.RAW_RANK_FIELD]
    score = scored[r.engine.SCORE_FIELD]
    assert (rank[0], rank[29], rank[30], rank[31]) == (1.0, 0.0, None, None)
    assert score[0] == pytest.approx(55 / 1.05) and score[29] == pytest.approx(50 / 1.05)
    assert score[30] == score[31] == 50.0
    short = r.engine.candidate_rank_frame(panel.head(29))
    assert short[r.engine.RAW_RANK_FIELD].null_count() == 29


def test_only_training_rows_and_raw_factor_enter_correlations(monkeypatch):
    start, end = r.runtime.OUTER_WINDOWS["train"]
    data = pl.DataFrame({"date": [start - timedelta(days=1), start, end, end + timedelta(days=1)]})
    calls = []

    def read(frame, left, right):
        assert frame["date"].to_list() == [start, end]
        assert left == "vol_regime_5_60"
        calls.append(right)
        return {"n_dates": 2, "mean": None}

    monkeypatch.setattr(r.adapter, "_daily_correlation", read)
    assert len(r._train_correlations(data)) == 5
    assert set(calls) == {
        r.runtime.SCORE_FIELD,
        "_r702_vol5",
        "_r702_vol60",
        "_r702_mom20",
        "_r702_mom120",
    }


def test_private_round_and_budget():
    import research_r696_gap_recovery as high

    spec = r.engine.candidate_spec()
    assert (
        spec["factor_id"],
        spec["factor_direction"],
        spec["factor_mode"],
        spec["candidate_weight"],
    ) == ("vol_regime_5_60", "low", "raw", 0.05)
    assert high.engine.FACTOR_DIRECTION == "high" and high.engine.FACTOR_ID == "r696_raw"
    assert r.base._run is r._run and r.base._preregistration_payload is r._preregistration_payload
    assert r.base.PREREG_PATH.name == "r702_vol_regime_preregistration.json"
    assert r.base.RESULT_PATH.name == "r702_vol_regime_result.json"
    plan = r.engine.run_plan()
    assert plan["research_id"] == "R702" and len(plan["new_runs"]) == len(plan["reuse_runs"]) == 12
    point = {
        "mean_incremental_excess_annual": 0.01,
        "compounded_incremental_return": 0.02,
        "min_incremental_sharpe": -1.0,
    }
    decision = r.adapter.select_candidate_increment(point)
    assert decision["selected_variant"] == r.CANDIDATE_VARIANT and decision[
        "selection_policy"
    ].startswith("r702_")
    assert not r.adapter.select_candidate_increment({**point, "mean_incremental_excess_annual": 0})[
        "selection_eligible"
    ]


def test_private_report_discloses_low_direction_without_mutating_r696():
    import research_r696_gap_recovery as high

    metrics = {
        "design": {
            "run_plan": {"research_id": "R702"},
            "score_diagnostics": {"windows": {}},
            "train_daily_rank_correlations": {},
        },
        "validation_confirmation": {"not_run_as_confirmation": True},
        "train_comparison": {
            k: {"annual_excess_delta": 0.0, "total_return_delta": 0.0}
            for k in ("folds", "continuous")
        },
        "risk_return": {"fold_profiles": {}, "profiles": {}},
    }
    kwargs = {
        "title": r.TITLE,
        "formula": r.FORMULA,
        "hypothesis": r.HYPOTHESIS,
        "limits": r.LIMITS,
    }
    text = r.execution._report(metrics, **kwargs)
    assert "低向原始排名以 0.05" in text and "高向原始排名" not in text
    assert "R579" in text and "R661A" in text and "训练未入选" in text
    assert "高向原始排名以 0.05" in high._report(metrics, **kwargs)


@pytest.fixture
def source(monkeypatch):
    source = {
        "orientation": {
            "validation_used": False,
            "recent_used": False,
            "original_sign": -1,
            "selected_sign": -1,
            "selected_orientation": "train_raw_ic",
            "selection_basis": "train_only_partial_nw_t",
        },
        "disposition": "weak_diagnostic",
        "candidate_eligible": True,
        "candidate_decision_reason": "candidate_cap_reached",
        "dependencies": ["close"],
    }
    monkeypatch.setattr(r.engine, "_read_r661a_factor_row", lambda root: source)
    monkeypatch.setattr(
        r.engine,
        "candidate_factor_binding",
        lambda root: {
            "pit_basis": "legacy",
            "definition_fingerprint": r.engine.EXPECTED_FACTOR_DEFINITION,
        },
    )
    return source


@pytest.mark.parametrize(
    "key,value",
    [
        ("recent_used", True),
        ("validation_used", True),
        ("selected_sign", 1),
        ("original_sign", 1),
        ("selected_orientation", "reversed"),
        ("selection_basis", "validation"),
    ],
)
def test_direction_and_lineage_cannot_drift(source, key, value):
    source["orientation"][key] = value
    with pytest.raises(RuntimeError, match="R661A"):
        r.candidate_factor_binding()


def test_raw_digest_tracks_values_even_if_ranks_are_unchanged():
    start, end = r.runtime.OUTER_WINDOWS["full"]
    sample = pl.DataFrame(
        {
            "date": [start - timedelta(days=1), start, start, end, end + timedelta(days=1)],
            "symbol": ["A", "B", "A", "A", "A"],
            r.FACTOR_ID: [0.0, 1.0, 2.0, 3.0, 4.0],
        }
    )
    digest = r._raw_factor_sha256(sample)
    assert digest == r._raw_factor_sha256(sample.slice(1, 3).reverse())
    assert digest != r._raw_factor_sha256(sample.with_columns(pl.col(r.FACTOR_ID) * 2))


def test_frozen_factor_binding_requires_candidate_cap_and_weak_evidence(monkeypatch, source):
    spec = r.candidate_factor_binding()
    assert spec["factor_direction"] == "low" and spec["state_gate"] is False
    assert spec["pit_basis"].startswith("adjusted close only") and spec["warmup_bars"] == 61
    assert spec["candidate_decision_reason"] == "candidate_cap_reached"
    for key in ("candidate_eligible", "candidate_decision_reason", "disposition", "dependencies"):
        with monkeypatch.context() as patch:
            patch.setitem(source, key, None)
            with pytest.raises(RuntimeError, match="R661A"):
                r.candidate_factor_binding()
