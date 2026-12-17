from __future__ import annotations

import importlib.util
from copy import deepcopy
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r778_ma60_bias.py"


def _runner() -> Any:
    spec = importlib.util.spec_from_file_location("r778_synthetic", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _prices(n: int = 70) -> pl.DataFrame:
    start = date(2020, 1, 1)
    return pl.DataFrame(
        {
            "symbol": ["A"] * n,
            "date": [start + timedelta(days=i) for i in range(n)],
            "close": [100.0 + i for i in range(n)],
        }
    )


def test_ma60_bias_uses_sixty_day_simple_mean_and_warmup_is_null() -> None:
    runner = _runner()
    prices = _prices()
    dates = prices["date"].to_list()
    closes = prices["close"].to_list()

    frame, diag = runner.ma60_bias_panel(prices, [dates[59]], ["A"])
    expected = closes[59] / (sum(closes[:60]) / 60.0) - 1.0
    assert frame["ma60_bias"].to_list() == [pytest.approx(expected)]
    assert diag["coverage"] == 1.0
    assert diag["window"] == 60

    warm, _ = runner.ma60_bias_panel(prices, [dates[58]], ["A"])
    assert warm["ma60_bias"].to_list() == [None]


def test_ma60_bias_missing_close_stays_null_and_is_not_zero_filled() -> None:
    runner = _runner()
    prices = _prices().with_columns(
        pl.when(pl.int_range(0, 70) == 10)
        .then(None)
        .otherwise(pl.col("close"))
        .alias("close")
    )
    frame, _ = runner.ma60_bias_panel(prices, [prices["date"][-1]], ["A"])
    assert frame["ma60_bias"].to_list() == [None]


def test_ma60_bias_missing_price_row_stays_null() -> None:
    runner = _runner()
    prices = _prices(60).head(59)
    signal_date = date(2020, 1, 1) + timedelta(days=59)
    frame, _ = runner.ma60_bias_panel(prices, [signal_date], ["A"])
    assert frame["ma60_bias"].to_list() == [None]


def test_ma60_bias_panel_requires_nonempty_unique_sorted_dates() -> None:
    runner = _runner()
    prices = _prices()
    dates = prices["date"].to_list()
    with pytest.raises(ValueError, match="non-empty, unique, and sorted"):
        runner.ma60_bias_panel(prices, [], ["A"])
    with pytest.raises(ValueError, match="non-empty, unique, and sorted"):
        runner.ma60_bias_panel(prices, [dates[1], dates[0]], ["A"])
    with pytest.raises(ValueError, match="non-empty, unique, and sorted"):
        runner.ma60_bias_panel(prices, [dates[0], dates[0]], ["A"])
    with pytest.raises(ValueError, match="window must be positive"):
        runner.ma60_bias_panel(prices, [dates[0]], ["A"], window=0)


def test_low_direction_percentile_ranks_lowest_value_highest() -> None:
    runner = _runner()
    frame = pl.DataFrame(
        {
            "date": [date(2024, 1, 2)] * 35,
            "symbol": [f"S{index:02d}" for index in range(1, 36)],
            "ma60_bias": [float(index) for index in range(1, 36)],
        }
    )
    scored = frame.with_columns(
        runner.r715.r652._directional_percentile_expr(
            runner.FACTOR_ID, "low"
        ).alias("rank")
    )
    ranks = dict(zip(scored["symbol"].to_list(), scored["rank"].to_list(), strict=True))
    assert ranks["S01"] == pytest.approx(1.0)
    assert ranks["S18"] == pytest.approx(0.5)
    assert ranks["S35"] == pytest.approx(0.0)

    small = frame.head(29).with_columns(
        runner.r715.r652._directional_percentile_expr(
            runner.FACTOR_ID, "low"
        ).alias("rank")
    )
    assert small["rank"].null_count() == 29


def test_composite_score_uses_point_zero_five_candidate_weight() -> None:
    runner = _runner()
    frame = pl.DataFrame(
        {
            "core_num": [13.0, 13.0, 13.0],
            "core_den": [13.0, 13.0, 13.0],
            "rank": [1.0, 0.0, None],
        },
        schema_overrides={"rank": pl.Float64},
    )
    scored = frame.with_columns(
        runner.r715.r664._composite_score_expr(
            numerator=pl.col("core_num"),
            denominator=pl.col("core_den"),
            candidate_rank=pl.col("rank"),
            candidate_weight=0.05,
        ).alias("score")
    )
    assert scored["score"][0] == pytest.approx((13.0 + 0.05) / (13.0 + 0.05) * 100.0)
    assert scored["score"][1] == pytest.approx(13.0 / (13.0 + 0.05) * 100.0)
    assert scored["score"][2] == pytest.approx(100.0)


def test_base_module_configures_fixed_low_direction() -> None:
    runner = _runner()
    module = runner._base_module()
    module._module = runner._module_low(module)
    arm = module._module()
    assert arm.engine.FACTOR_DIRECTION == runner.DIRECTION == "low"
    assert arm.engine.RAW_RANK_FIELD == runner.RAW_RANK_FIELD
    assert arm.engine.SCORE_FIELD == runner.CANDIDATE
    assert arm.engine.BASELINE_SCORE_FIELD == runner.CONTROL
    assert len(module.run_rows(arm)) == 24


def test_preregistration_payload_validates_contract() -> None:
    from app.factor_research.research_contract import ResearchPreregistration

    runner = _runner()
    template = deepcopy(runner.baseline._verified_template())
    template.update(
        {
            "research_id": "R778",
            "research_type": "diagnostic_simulation",
            "runner": runner.RUNNER,
            "runner_sha256": runner.baseline.sha256(runner.ROOT / runner.RUNNER),
            "created_at": datetime.now(UTC).isoformat(),
        }
    )
    payload = runner.preregistration_payload(
        None, {}, {}, lambda loaded, diagnostics: deepcopy(template)
    )
    validated = ResearchPreregistration.model_validate(payload)
    assert validated.research_id == "R778"
    assert validated.research_type == "diagnostic_simulation"
    assert validated.parameters["candidate_binding"] == {
        "factor_id": runner.FACTOR_ID,
        "variant": runner.CANDIDATE,
        "direction": "low",
        "weight": 0.05,
        "formula": runner.FORMULA,
    }
    assert validated.gates["known_limits"] == runner.LIMITS
    assert "r717_runner_sha256" not in validated.input_hashes
    for key in ("r778_runner_sha256", "r778_test_sha256", "r778_plan_sha256"):
        assert len(validated.input_hashes[key]) == 64
