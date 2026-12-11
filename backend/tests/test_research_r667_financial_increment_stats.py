from __future__ import annotations

import importlib.util
import inspect
import math
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
STATS = ROOT / "scripts" / "research_r667_financial_increment_stats.py"

MANAGEMENT = "management_expense_ratio_ttm_low"
REVENUE = "revenue_yoy_latest"


def _load_module() -> Any:
    assert STATS.is_file(), f"missing R667 stats helper: {STATS}"
    spec = importlib.util.spec_from_file_location(
        "research_r667_financial_increment_stats_test", STATS
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


module = _load_module()


def _business_days(start: date, count: int) -> list[date]:
    out: list[date] = []
    current = start
    while len(out) < count:
        if current.weekday() < 5:
            out.append(current)
        current += timedelta(days=1)
    return out


def _business_days_ending(end: date, count: int) -> list[date]:
    out: list[date] = []
    current = end
    while len(out) < count:
        if current.weekday() < 5:
            out.append(current)
        current -= timedelta(days=1)
    return list(reversed(out))


def _panel_segment(
    start: date,
    n_dates: int,
    n_symbols: int = 35,
) -> tuple[pl.DataFrame, list[date], list[str]]:
    dates = _business_days(start, n_dates)
    symbols = [f"S{index:03d}" for index in range(n_symbols)]
    rows: list[dict[str, Any]] = []
    for symbol_index, symbol in enumerate(symbols):
        price = 100.0 + symbol_index
        for date_index, session in enumerate(dates):
            drift = 0.0002 + 0.0005 * (symbol_index / max(n_symbols - 1, 1))
            cycle = 0.0002 * math.sin((date_index + symbol_index * 1.7) * 0.9)
            price *= 1.0 + drift + cycle
            factor = (symbol_index - (n_symbols - 1) / 2.0) * 0.01
            factor += 0.0002 * date_index
            core = ((symbol_index * 17) % n_symbols - (n_symbols - 1) / 2.0) * 0.013
            core += 0.01 * math.cos(date_index * 0.4 + symbol_index)
            rows.append(
                {
                    "date": session,
                    "symbol": symbol,
                    "close": price,
                    MANAGEMENT: factor,
                    REVENUE: -factor + 0.001 * math.sin(date_index + symbol_index),
                    "core_score": core,
                }
            )
    return pl.DataFrame(rows), dates, symbols


def _stats(mean: float, t_stat: float, n_dates: int = 80) -> dict[str, Any]:
    return {
        "directional_mean": mean,
        "nw_t_directional": t_stat,
        "n_dates": n_dates,
        "meets_min_valid_dates": n_dates >= 60,
    }


def _raw_stats(mean: float, t_stat: float, n_dates: int = 80) -> dict[str, Any]:
    return {
        "directional_mean": round(mean, 6),
        "directional_mean_raw": mean,
        "nw_t_directional": round(t_stat, 6),
        "nw_t_directional_raw": t_stat,
        "n_dates": n_dates,
        "meets_min_valid_dates": n_dates >= 60,
    }


def _factor_result(
    train_20: dict[str, Any],
    train_60: dict[str, Any],
    *,
    validation_mean: float = 0.0,
    recent_mean: float = 0.0,
) -> dict[str, Any]:
    def horizon(train: dict[str, Any], disclosure: float) -> dict[str, Any]:
        return {
            "partial_ic": {
                "windows": {
                    "train": train,
                    "validation": {"directional_mean": disclosure},
                    "recent": {"directional_mean": disclosure},
                    "full": {"directional_mean": disclosure},
                }
            }
        }

    return {
        "horizons": {
            "20": horizon(train_20, validation_mean),
            "60": horizon(train_60, recent_mean),
        }
    }


def test_identity_fixed_directions_and_no_direction_parameter() -> None:
    assert module.RESEARCH_ID == "R667"
    assert module.RESEARCH_TYPE == "statistical_screen"
    assert module.PORTFOLIO_CLAIM is False
    assert "no_portfolio_claim" in module.INFERENCE_SCOPE
    assert module.FACTOR_DIRECTIONS == {MANAGEMENT: "high", REVENUE: "low"}
    assert module.FACTOR_SIGNS == {MANAGEMENT: 1, REVENUE: -1}
    assert module.HORIZONS == (20, 60)
    assert module.MIN_CROSS_SECTION == 30
    assert module.MIN_VALID_DATES == 60
    assert {
        "full": (date(2022, 5, 5), date(2026, 11, 5)),
        "train": (date(2022, 5, 5), date(2024, 12, 31)),
        "validation": (date(2025, 1, 1), date(2025, 10, 13)),
        "recent": (date(2025, 10, 14), date(2026, 11, 5)),
    } == module.WINDOWS
    for function in (
        module.prepare_panel,
        module.daily_raw_ic,
        module.daily_partial_ic,
        module.evaluate_factor,
        module.analyze_panel,
    ):
        parameters = inspect.signature(function).parameters
        assert "sign" not in parameters
        assert "direction" not in parameters
    assert "sign" not in inspect.signature(module.train_disposition).parameters
    assert module.__doc__ is not None
    assert "no file io" in module.__doc__.lower()
    assert "not a portfolio return" in module.__doc__.lower()


def test_prepare_panel_builds_horizon_specific_close_to_close_labels_without_mutation() -> None:
    panel, dates, _ = _panel_segment(date(2022, 1, 3), 70, n_symbols=2)
    original = panel.clone()
    bogus = panel.with_columns(
        pl.lit(9.99).alias("forward_return_5d"),
        pl.lit(date(2099, 1, 1)).alias("label_end"),
    )

    prepared = module.prepare_panel(bogus)

    assert bogus.equals(
        original.with_columns(
            pl.lit(9.99).alias("forward_return_5d"),
            pl.lit(date(2099, 1, 1)).alias("label_end"),
        )
    )
    assert original.equals(panel)
    row0 = prepared.filter(pl.col("symbol") == "S000").sort("date").row(0, named=True)
    row20 = prepared.filter(pl.col("symbol") == "S000").sort("date").row(20, named=True)
    row60 = prepared.filter(pl.col("symbol") == "S000").sort("date").row(60, named=True)
    row50 = prepared.filter(pl.col("symbol") == "S000").sort("date").row(50, named=True)

    assert row0["forward_return_20d"] == pytest.approx(row20["close"] / row0["close"] - 1.0)
    assert row0["label_end_20d"] == dates[20]
    assert row0["forward_return_60d"] == pytest.approx(row60["close"] / row0["close"] - 1.0)
    assert row0["label_end_60d"] == dates[60]
    assert row50["forward_return_20d"] is None
    assert row50["label_end_20d"] is None
    assert prepared["forward_return_5d"].unique().to_list() == [9.99]
    assert prepared["label_end"].unique().to_list() == [date(2099, 1, 1)]


def test_prepare_panel_rejects_duplicates_missing_columns_and_nonfinite_prices() -> None:
    panel, _, _ = _panel_segment(date(2022, 1, 3), 5, n_symbols=2)
    duplicate = pl.concat([panel, panel.head(1)])
    with pytest.raises(ValueError, match="unique"):
        module.prepare_panel(duplicate)

    with pytest.raises(ValueError, match="missing"):
        module.prepare_panel(panel.drop(REVENUE))

    zero_close = panel.with_columns(
        pl.when(pl.col("symbol") == "S000").then(0.0).otherwise(pl.col("close")).alias("close")
    )
    prepared = module.prepare_panel(zero_close)
    assert prepared.filter(pl.col("symbol") == "S000")["forward_return_20d"].null_count() > 0
    assert (
        prepared.filter(pl.col("symbol") == "S000")
        .filter(pl.col("forward_return_20d").is_not_null())["forward_return_20d"]
        .is_finite()
        .all()
    )


def test_prefix_stability_and_future_close_isolation() -> None:
    panel, dates, _ = _panel_segment(date(2022, 1, 3), 100)
    full_prepared = module.prepare_panel(panel)
    prefix_prepared = module.prepare_panel(panel.filter(pl.col("date") <= dates[79]))

    full_raw = module.daily_raw_ic(full_prepared, MANAGEMENT, 20)
    prefix_raw = module.daily_raw_ic(prefix_prepared, MANAGEMENT, 20)
    full_partial = module.daily_partial_ic(full_prepared, MANAGEMENT, 20)
    prefix_partial = module.daily_partial_ic(prefix_prepared, MANAGEMENT, 20)

    cutoff = dates[59]
    assert full_raw.filter(pl.col("date") <= cutoff).equals(
        prefix_raw.filter(pl.col("date") <= cutoff)
    )
    assert full_partial.filter(pl.col("date") <= cutoff).equals(
        prefix_partial.filter(pl.col("date") <= cutoff)
    )

    changed = panel.with_columns(
        pl.when(pl.col("date") >= dates[70])
        .then(pl.col("close") * 100.0)
        .otherwise(pl.col("close"))
        .alias("close")
    )
    changed_prepared = module.prepare_panel(changed)
    changed_raw = module.daily_raw_ic(changed_prepared, MANAGEMENT, 20)
    changed_partial = module.daily_partial_ic(changed_prepared, MANAGEMENT, 20)
    early = dates[49]
    assert full_raw.filter(pl.col("date") <= early).equals(
        changed_raw.filter(pl.col("date") <= early)
    )
    assert full_partial.filter(pl.col("date") <= early).equals(
        changed_partial.filter(pl.col("date") <= early)
    )

    same_day = full_prepared.filter(
        (pl.col("date") == dates[0]) & (pl.col("symbol") == "S000")
    ).select(["date", "symbol", MANAGEMENT, "core_score"])
    changed_same_day = changed_prepared.filter(
        (pl.col("date") == dates[0]) & (pl.col("symbol") == "S000")
    ).select(["date", "symbol", MANAGEMENT, "core_score"])
    assert same_day.equals(changed_same_day)


def test_prepare_panel_uses_global_calendar_when_intermediate_symbol_rows_are_missing() -> None:
    panel, dates, _ = _panel_segment(date(2022, 1, 3), 65, n_symbols=2)
    gapped = panel.filter(
        ~((pl.col("symbol") == "S000") & (pl.col("date") == dates[5]))
    )
    prepared = module.prepare_panel(gapped)
    assert prepared.height == gapped.height
    row0 = prepared.filter(
        (pl.col("symbol") == "S000") & (pl.col("date") == dates[0])
    ).row(0, named=True)
    target20 = prepared.filter(
        (pl.col("symbol") == "S000") & (pl.col("date") == dates[20])
    ).row(0, named=True)
    target60 = prepared.filter(
        (pl.col("symbol") == "S000") & (pl.col("date") == dates[60])
    ).row(0, named=True)

    assert row0["label_end_20d"] == dates[20]
    assert row0["forward_return_20d"] == pytest.approx(
        target20["close"] / row0["close"] - 1.0
    )
    assert row0["label_end_60d"] == dates[60]
    assert row0["forward_return_60d"] == pytest.approx(
        target60["close"] / row0["close"] - 1.0
    )


def test_prepare_panel_missing_or_invalid_target_session_stays_unknown_without_shift() -> None:
    panel, dates, _ = _panel_segment(date(2022, 1, 3), 65, n_symbols=2)
    target_missing = panel.filter(
        ~(
            (pl.col("symbol") == "S000")
            & pl.col("date").is_in([dates[20], dates[60]])
        )
    )
    prepared = module.prepare_panel(target_missing)
    assert prepared.height == target_missing.height
    row0 = prepared.filter(
        (pl.col("symbol") == "S000") & (pl.col("date") == dates[0])
    ).row(0, named=True)
    row1 = prepared.filter(
        (pl.col("symbol") == "S000") & (pl.col("date") == dates[1])
    ).row(0, named=True)
    assert row0["forward_return_20d"] is None
    assert row0["label_end_20d"] is None
    assert row0["forward_return_60d"] is None
    assert row0["label_end_60d"] is None
    assert row1["label_end_20d"] == dates[21]
    assert row1["label_end_60d"] == dates[61]
    assert row1["forward_return_20d"] is not None
    assert row1["forward_return_60d"] is not None

    for invalid in (None, 0.0, -1.0, float("inf"), float("nan")):
        bad_target = panel.with_columns(
            pl.when(
                (pl.col("symbol") == "S000") & (pl.col("date") == dates[20])
            )
            .then(invalid)
            .otherwise(pl.col("close"))
            .alias("close")
        )
        row0 = module.prepare_panel(bad_target).filter(
            (pl.col("symbol") == "S000") & (pl.col("date") == dates[0])
        ).row(0, named=True)
        assert row0["forward_return_20d"] is None
        assert row0["label_end_20d"] is None


def test_prepare_panel_global_calendar_gap_is_counted_as_a_session_gap() -> None:
    panel, dates, _ = _panel_segment(date(2022, 1, 3), 65, n_symbols=2)
    global_gap = panel.filter(pl.col("date") != dates[5])
    prepared = module.prepare_panel(global_gap)
    assert prepared.height == global_gap.height
    row0 = prepared.filter(
        (pl.col("symbol") == "S000") & (pl.col("date") == dates[0])
    ).row(0, named=True)
    target20 = prepared.filter(
        (pl.col("symbol") == "S000") & (pl.col("date") == dates[21])
    ).row(0, named=True)
    target60 = prepared.filter(
        (pl.col("symbol") == "S000") & (pl.col("date") == dates[61])
    ).row(0, named=True)

    assert row0["label_end_20d"] == dates[21]
    assert row0["forward_return_20d"] == pytest.approx(
        target20["close"] / row0["close"] - 1.0
    )
    assert row0["label_end_60d"] == dates[61]
    assert row0["forward_return_60d"] == pytest.approx(
        target60["close"] / row0["close"] - 1.0
    )


def test_window_statistics_preserves_unrounded_gate_values(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dates = _business_days_ending(date(2024, 12, 30), 80)
    series = pl.DataFrame(
        {
            "date": dates,
            "label_end": [session + timedelta(days=1) for session in dates],
            "n": [40] * len(dates),
            "partial_ic": [1e-9] * len(dates),
        }
    )
    monkeypatch.setattr(
        module.stats_v2,
        "newey_west_t",
        lambda values, lag: (0.9999996, 1e-9, 1.0),
    )
    stats = module.window_statistics(
        series, MANAGEMENT, 20, "train", value_column="partial_ic"
    )
    assert stats is not None
    assert stats["directional_mean"] == 0.0
    assert stats["directional_mean_raw"] == pytest.approx(1e-9, abs=1e-15)
    assert stats["nw_t_directional"] == 1.0
    assert stats["nw_t_directional_raw"] == pytest.approx(0.9999996, abs=1e-12)


@pytest.mark.parametrize(
    ("raw_t", "expected_status"),
    [
        (0.9999994, "rejected"),
        (0.9999996, "rejected"),
        (1.0, "watch_candidate"),
    ],
)
def test_train_gate_uses_unrounded_nw_t(raw_t: float, expected_status: str) -> None:
    metrics = {
        MANAGEMENT: {
            "20": _raw_stats(0.02, raw_t),
            "60": _raw_stats(0.01, 1.0),
        },
        REVENUE: {
            "20": _raw_stats(0.02, 0.5),
            "60": _raw_stats(0.01, 0.5),
        },
    }
    result = module.train_disposition(metrics)
    assert result["status"] == expected_status
    management = next(
        row for row in result["evaluations"] if row["factor_id"] == MANAGEMENT
    )
    assert management["train_partial_nw_t_directional_20d"] == round(raw_t, 6)
    assert management["train_partial_nw_t_directional_20d_raw"] == pytest.approx(
        raw_t, abs=1e-12
    )


def test_train_gate_uses_tiny_positive_unrounded_mean() -> None:
    metrics = {
        MANAGEMENT: {
            "20": _raw_stats(1e-9, 1.0),
            "60": _raw_stats(1e-9, 1.0),
        },
        REVENUE: {
            "20": _raw_stats(1e-9, 0.5),
            "60": _raw_stats(1e-9, 0.5),
        },
    }
    result = module.train_disposition(metrics)
    assert result["status"] == "watch_candidate"
    management = next(
        row for row in result["evaluations"] if row["factor_id"] == MANAGEMENT
    )
    assert management["train_partial_directional_mean_20d"] == 0.0
    assert management["train_partial_directional_mean_20d_raw"] == pytest.approx(
        1e-9, abs=1e-15
    )


def test_train_order_uses_unrounded_nw_t_values() -> None:
    metrics = {
        MANAGEMENT: {
            "20": _raw_stats(0.02, 1.0000002),
            "60": _raw_stats(0.01, 1.0),
        },
        REVENUE: {
            "20": _raw_stats(0.02, 1.0000004),
            "60": _raw_stats(0.01, 1.0),
        },
    }
    result = module.train_disposition(metrics)
    assert result["status"] == "watch_candidate"
    assert result["candidate_count"] == 2
    assert result["watch_candidate"]["factor_id"] == REVENUE
    assert result["watch_candidate"]["train_partial_nw_t_directional_20d"] == 1.0
    assert result["watch_candidate"][
        "train_partial_nw_t_directional_20d_raw"
    ] == pytest.approx(1.0000004, abs=1e-12)


def test_window_statistics_purges_label_end_and_requires_both_dates_in_window() -> None:
    series = pl.DataFrame(
        {
            "date": [
                date(2024, 12, 19),
                date(2024, 12, 20),
                date(2024, 12, 27),
                date(2024, 12, 30),
            ],
            "label_end": [
                date(2024, 12, 24),
                date(2024, 12, 27),
                date(2025, 1, 3),
                date(2025, 1, 7),
            ],
            "n": [40, 40, 40, 40],
            "partial_ic": [0.3, 0.2, 0.1, 0.4],
        }
    )
    stats = module.window_statistics(series, MANAGEMENT, 20, "train", value_column="partial_ic")
    assert stats is not None
    assert stats["n_dates"] == 2
    assert stats["label_end_max"] == "2024-12-27"
    assert stats["directional_mean"] == pytest.approx(0.25)
    assert stats["window"] == "train"
    assert stats["newey_west_lag"] == 20

    validation = module.window_statistics(
        series, MANAGEMENT, 20, "validation", value_column="partial_ic"
    )
    assert validation is None

    boundary = pl.DataFrame(
        {
            "date": [date(2024, 12, 31), date(2025, 1, 2)],
            "label_end": [date(2025, 1, 7), date(2025, 1, 9)],
            "n": [40, 40],
            "partial_ic": [0.9, 0.1],
        }
    )
    boundary_stats = module.window_statistics(
        boundary, MANAGEMENT, 20, "validation", value_column="partial_ic"
    )
    assert boundary_stats is not None
    assert boundary_stats["n_dates"] == 1
    assert boundary_stats["directional_mean"] == pytest.approx(0.1)


def test_daily_ic_drops_short_cross_sections_and_does_not_zero_fill() -> None:
    panel, dates, symbols = _panel_segment(date(2022, 1, 3), 25)
    panel = (
        panel.with_columns(
            pl.when((pl.col("date") == dates[1]) & pl.col("symbol").is_in(symbols[:6]))
            .then(None)
            .otherwise(pl.col(MANAGEMENT))
            .alias(MANAGEMENT)
        )
        .with_columns(
            pl.when((pl.col("date") == dates[2]) & pl.col("symbol").is_in(symbols[:10]))
            .then(float("inf"))
            .otherwise(pl.col(MANAGEMENT))
            .alias(MANAGEMENT)
        )
        .with_columns(
            pl.when(pl.col("date") == dates[3])
            .then(1.0)
            .otherwise(pl.col(MANAGEMENT))
            .alias(MANAGEMENT)
        )
    )
    prepared = module.prepare_panel(panel)
    raw = module.daily_raw_ic(prepared, MANAGEMENT, 20)
    partial = module.daily_partial_ic(prepared, MANAGEMENT, 20)

    assert raw["date"].to_list() == [dates[0], dates[4]]
    assert partial["date"].to_list() == [dates[0], dates[4]]
    assert raw["n"].min() >= module.MIN_CROSS_SECTION
    assert partial["n"].min() >= module.MIN_CROSS_SECTION
    assert raw["raw_ic"].is_finite().all()
    assert partial["partial_ic"].is_finite().all()

    no_future_close = panel.with_columns(
        pl.when(pl.col("date") == dates[20]).then(None).otherwise(pl.col("close")).alias("close")
    )
    no_future_prepared = module.prepare_panel(no_future_close)
    no_future_raw = module.daily_raw_ic(no_future_prepared, MANAGEMENT, 20)
    assert dates[0] not in no_future_raw["date"].to_list()


def test_daily_partial_ic_matches_double_residual_formula() -> None:
    panel, dates, _ = _panel_segment(date(2022, 1, 3), 45, n_symbols=36)
    prepared = module.prepare_panel(panel)
    raw = module.daily_raw_ic(prepared, MANAGEMENT, 20)
    partial = module.daily_partial_ic(prepared, MANAGEMENT, 20)

    sub = prepared.filter(
        (pl.col("date") == dates[0])
        & pl.col(MANAGEMENT).is_not_null()
        & pl.col(MANAGEMENT).is_finite()
        & pl.col("core_score").is_not_null()
        & pl.col("core_score").is_finite()
        & pl.col("forward_return_20d").is_not_null()
        & pl.col("forward_return_20d").is_finite()
    ).sort("symbol")
    x = sub.select(pl.col(MANAGEMENT).rank("average")).to_numpy().ravel()
    c = sub.select(pl.col("core_score").rank("average")).to_numpy().ravel()
    y = sub.select(pl.col("forward_return_20d").rank("average")).to_numpy().ravel()
    r_xy = float(np.corrcoef(x, y)[0, 1])
    r_xc = float(np.corrcoef(x, c)[0, 1])
    r_yc = float(np.corrcoef(y, c)[0, 1])
    denominator = math.sqrt(max(0.0, 1.0 - r_xc**2) * max(0.0, 1.0 - r_yc**2))
    expected_partial = (r_xy - r_xc * r_yc) / denominator

    raw_row = raw.filter(pl.col("date") == dates[0]).row(0, named=True)
    partial_row = partial.filter(pl.col("date") == dates[0]).row(0, named=True)
    assert raw_row["raw_ic"] == pytest.approx(r_xy)
    assert partial_row["partial_ic"] == pytest.approx(expected_partial)


def test_fixed_direction_flips_directional_mean_and_newey_west_t() -> None:
    dates = _business_days_ending(date(2024, 12, 30), 80)
    series = pl.DataFrame(
        {
            "date": dates,
            "label_end": [session + timedelta(days=1) for session in dates],
            "n": [40] * len(dates),
            "partial_ic": [0.02 + 0.005 * (index % 3) for index in range(len(dates))],
        }
    )
    management = module.window_statistics(
        series, MANAGEMENT, 20, "train", value_column="partial_ic"
    )
    revenue = module.window_statistics(series, REVENUE, 20, "train", value_column="partial_ic")
    assert management is not None and revenue is not None
    assert management["directional_mean"] > 0
    assert management["nw_t_directional"] > 0
    assert revenue["directional_mean"] < 0
    assert revenue["nw_t_directional"] < 0
    assert management["raw_mean"] == pytest.approx(revenue["raw_mean"])
    assert management["directional_mean"] == pytest.approx(-revenue["directional_mean"])
    assert management["win_rate"] == pytest.approx(1.0)
    assert revenue["win_rate"] == pytest.approx(0.0)


def test_year_signs_and_series_sha_are_stable_and_sensitive() -> None:
    dates = _business_days(date(2022, 12, 1), 70)
    series = pl.DataFrame(
        {
            "date": dates,
            "label_end": [session + timedelta(days=1) for session in dates],
            "n": [40] * len(dates),
            "raw_ic": [0.01] * len(dates),
        }
    )
    yearly = module.yearly_signs(series, MANAGEMENT, "full", value_column="raw_ic")
    assert yearly["years"]
    assert all(row["sign"] == "+" for row in yearly["years"])
    assert yearly["sign_consistency"] == pytest.approx(1.0)
    digest = module.series_sha256(series, "raw_ic")
    assert len(digest) == 64
    assert digest == module.series_sha256(series, "raw_ic")
    changed = series.with_columns(
        pl.when(pl.col("date") == dates[-1]).then(0.02).otherwise(pl.col("raw_ic")).alias("raw_ic")
    )
    assert module.series_sha256(changed, "raw_ic") != digest


def test_train_disposition_requires_both_horizons_and_selects_one_candidate() -> None:
    both_eligible = {
        MANAGEMENT: {"20": _stats(0.02, 1.5), "60": _stats(0.01, 1.1)},
        REVENUE: {"20": _stats(0.02, 1.5), "60": _stats(0.01, 1.1)},
    }
    result = module.train_disposition(both_eligible)
    assert result["status"] == "watch_candidate"
    assert result["candidate_count"] == 2
    assert result["max_candidates"] == 1
    assert result["watch_candidate"]["factor_id"] == MANAGEMENT
    assert result["watch_candidate"]["sign"] == 1
    assert result["disposition_windows"] == ["train"]
    assert result["disclosure_only_windows"] == ["full", "validation", "recent"]

    rejected = {
        MANAGEMENT: {"20": _stats(0.02, 0.99), "60": _stats(0.01, 1.2)},
        REVENUE: {"20": _stats(0.02, 1.2), "60": _stats(-0.01, 1.2)},
    }
    result = module.train_disposition(rejected)
    assert result["status"] == "rejected"
    assert result["watch_candidate"] is None

    boundary = {
        MANAGEMENT: {"20": _stats(0.02, 1.0), "60": _stats(0.01, 1.0)},
        REVENUE: {"20": _stats(0.02, 1.4), "60": _stats(0.01, 1.4)},
    }
    result = module.train_disposition(boundary)
    assert result["status"] == "watch_candidate"
    assert result["watch_candidate"]["factor_id"] == REVENUE

    short = {
        MANAGEMENT: {"20": _stats(0.02, 2.0, n_dates=59), "60": _stats(0.01, 2.0)},
        REVENUE: {"20": _stats(0.02, 1.9), "60": _stats(0.01, 1.9)},
    }
    result = module.train_disposition(short)
    assert result["status"] == "watch_candidate"
    assert result["watch_candidate"]["factor_id"] == REVENUE


def test_train_disposition_is_deterministic_by_20d_then_60d_then_factor_id() -> None:
    metrics = {
        MANAGEMENT: {"20": _stats(0.02, 1.2), "60": _stats(0.01, 1.0)},
        REVENUE: {"20": _stats(0.02, 1.2), "60": _stats(0.01, 1.3)},
    }
    assert module.train_disposition(metrics)["watch_candidate"]["factor_id"] == REVENUE

    tie = {
        MANAGEMENT: {"20": _stats(0.02, 2.0), "60": _stats(0.01, 1.0)},
        REVENUE: {"20": _stats(0.02, 2.0), "60": _stats(0.01, 1.0)},
    }
    assert module.train_disposition(tie)["watch_candidate"]["factor_id"] == MANAGEMENT


def test_train_metrics_extract_only_train_and_ignore_validation_recent() -> None:
    left = {
        MANAGEMENT: _factor_result(
            _stats(0.03, 1.5), _stats(0.02, 1.2), validation_mean=0.5, recent_mean=0.4
        ),
        REVENUE: _factor_result(
            _stats(0.01, 1.1), _stats(0.01, 1.1), validation_mean=-0.5, recent_mean=-0.4
        ),
    }
    right = {
        MANAGEMENT: _factor_result(
            _stats(0.03, 1.5), _stats(0.02, 1.2), validation_mean=-0.9, recent_mean=-0.8
        ),
        REVENUE: _factor_result(
            _stats(0.01, 1.1), _stats(0.01, 1.1), validation_mean=0.9, recent_mean=0.8
        ),
    }
    left_train = module.train_metrics_from_factors(left)
    right_train = module.train_metrics_from_factors(right)
    assert left_train == right_train
    assert set(left_train) == {MANAGEMENT, REVENUE}
    assert set(left_train[MANAGEMENT]) == {"20", "60"}


def test_analyze_panel_payload_contains_coverage_series_hashes_and_year_signs() -> None:
    train, _, _ = _panel_segment(date(2024, 1, 2), 90)
    validation, _, _ = _panel_segment(date(2025, 1, 2), 90)
    recent, _, _ = _panel_segment(date(2025, 10, 14), 90)
    panel = pl.concat([train, validation, recent])
    original = panel.clone()

    payload = module.analyze_panel(panel)

    assert panel.equals(original)
    assert payload["research_id"] == "R667"
    assert payload["research_type"] == "statistical_screen"
    assert payload["portfolio_claim"] is False
    assert "no_portfolio_claim" in payload["inference_scope"]
    assert payload["panel"]["rows"] == panel.height
    assert payload["disposition"]["train_only"] is True
    assert payload["disclosure_only_windows"] == ["full", "validation", "recent"]
    for factor_id in (MANAGEMENT, REVENUE):
        factor = payload["factors"][factor_id]
        assert factor["direction"] == module.FACTOR_DIRECTIONS[factor_id]
        assert set(factor["coverage"]) == {"full", "train", "validation", "recent"}
        assert factor["coverage"]["full"]["panel_rows"] == panel.height
        assert factor["coverage"]["full"]["factor_coverage"] == pytest.approx(1.0)
        for horizon in ("20", "60"):
            horizon_payload = factor["horizons"][horizon]
            for kind in ("raw_ic", "partial_ic"):
                metric = horizon_payload[kind]
                assert len(metric["series_sha256"]) == 64
                assert set(metric["windows"]) == {"full", "train", "validation", "recent"}
                assert 0.0 < metric["windows"]["full"]["coverage_ratio"] <= 1.0
                assert metric["yearly"]["full"]["years"]
            assert horizon_payload["partial_ic"]["windows"]["train"] is not None
            assert horizon_payload["partial_ic"]["windows"]["validation"] is not None


def test_analyze_panel_uses_only_train_for_disposition(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    panel, _, _ = _panel_segment(date(2022, 1, 3), 10, n_symbols=35)
    base_train = {
        MANAGEMENT: {"20": _stats(0.03, 1.5), "60": _stats(0.02, 1.2)},
        REVENUE: {"20": _stats(-0.03, -1.5), "60": _stats(-0.02, -1.2)},
    }

    def fake_result(management_validation: float, revenue_validation: float) -> dict[str, Any]:
        return {
            MANAGEMENT: _factor_result(
                base_train[MANAGEMENT]["20"],
                base_train[MANAGEMENT]["60"],
                validation_mean=management_validation,
            ),
            REVENUE: _factor_result(
                base_train[REVENUE]["20"],
                base_train[REVENUE]["60"],
                validation_mean=revenue_validation,
            ),
        }

    calls = {"value": fake_result(0.9, -0.9)}
    monkeypatch.setattr(
        module, "evaluate_factor", lambda _panel, factor_id: calls["value"][factor_id]
    )
    first = module.analyze_panel(panel)["disposition"]
    calls["value"] = fake_result(-0.9, 0.9)
    second = module.analyze_panel(panel)["disposition"]
    assert first == second
    assert first["status"] == "watch_candidate"
    assert first["watch_candidate"]["factor_id"] == MANAGEMENT


def test_unknown_factor_and_horizon_are_rejected() -> None:
    panel, _, _ = _panel_segment(date(2022, 1, 3), 25)
    prepared = module.prepare_panel(panel)
    with pytest.raises(ValueError, match="factor"):
        module.daily_raw_ic(prepared, "not_a_factor", 20)
    with pytest.raises(ValueError, match="horizon"):
        module.daily_raw_ic(prepared, MANAGEMENT, 5)
    with pytest.raises(ValueError, match="window"):
        module.window_coverage(prepared, MANAGEMENT, "monthly")
