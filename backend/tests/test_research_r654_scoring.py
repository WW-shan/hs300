from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path

import numpy as np
import polars as pl

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r654_high_return_residual_composition.py"


def _runner():
    spec = importlib.util.spec_from_file_location(
        "research_r654_high_return_residual_composition",
        RUNNER,
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _score_frame() -> pl.DataFrame:
    return pl.DataFrame(
        {
            "date": [date(2023, 1, 3)] * 4,
            "symbol": ["a", "b", "c", "d"],
            "_n_active": [6, 6, 5, 6],
            "_fallback": [False, False, False, True],
            "_core_numerator": [1.0, 1.0, 1.0, 1.0],
            "_core_denominator": [2.0, 2.0, 2.0, 2.0],
            "_r654_rank_ep_raw": [0.2, None, 0.9, 0.4],
            "_r654_rank_ep_residual": [0.8, 0.7, 0.1, 0.6],
            "_r654_rank_cq_residual": [0.7, 0.5, 0.3, None],
        }
    )


def test_mix_is_convex_and_null_if_either_component_is_null() -> None:
    module = _runner()
    result, diagnostics = module._materialize_variant_scores(_score_frame(), "b6")
    fields = module._constants()["score_fields"]

    assert abs(result[fields["b6__ep_raw"]][0] - (1.0 + 1.5 * 0.2) / 3.5 * 100.0) < 1e-12
    assert abs(result[fields["b6__ep_residual"]][0] - (1.0 + 1.5 * 0.8) / 3.5 * 100.0) < 1e-12
    assert abs(result[fields["b6__ep_mix50"]][0] - (1.0 + 1.5 * 0.5) / 3.5 * 100.0) < 1e-12
    assert result[fields["b6__ep_mix50"]][1] == (1.0 / 2.0) * 100.0
    assert result[fields["b6__ep_mix50"]][2] == (1.0 / 2.0) * 100.0
    assert result[fields["b6__ep_mix50"]][3] == (1.0 / 2.0) * 100.0
    assert diagnostics["null_semantics"]["mix_null_if_either_component_null"] is True


def test_cash_quality_only_enters_the_frozen_w0p10_variant() -> None:
    module = _runner()
    result, _ = module._materialize_variant_scores(_score_frame(), "b6")
    fields = module._constants()["score_fields"]

    expected_mix = (1.0 + 1.5 * 0.5) / 3.5 * 100.0
    expected_cash = (1.0 + 1.5 * 0.5 + 0.1 * 0.7) / (3.5 + 0.1) * 100.0
    assert abs(result[fields["b6__ep_mix50"]][0] - expected_mix) < 1e-12
    assert abs(result[fields["b6__ep_mix50_cq_w0p10"]][0] - expected_cash) < 1e-12
    assert result[fields["b6__ep_mix50_cq_w0p10"]][3] == (1.0 / 2.0) * 100.0


def test_score_expression_returns_nan_when_every_component_is_missing() -> None:
    module = _runner()
    frame = pl.DataFrame(
        {
            "_core_numerator": [0.0],
            "_core_denominator": [0.0],
            "_ep_rank": [None],
        }
    )
    value = frame.with_columns(
        module._score_expr(
            numerator=pl.col("_core_numerator"),
            denominator=pl.col("_core_denominator"),
            ep_weight=pl.lit(1.5),
            ep_rank=pl.col("_ep_rank"),
            candidate_weight=0.10,
            candidate_rank=None,
        ).alias("score")
    )["score"][0]
    assert value is not None and np.isnan(value)


def _residual_fixture() -> pl.DataFrame:
    rng = np.random.default_rng(654)
    rows: list[dict[str, object]] = []
    for day in (date(2022, 5, 5), date(2022, 5, 6)):
        for index in range(40):
            dividend = (index + 1) / 40.0
            ep = 0.7 * dividend + 0.3 * float(rng.random())
            core = (index % 10 + 1) / 10.0
            cash = 0.5 * core + 0.5 * float(rng.random())
            rows.append(
                {
                    "date": day,
                    "symbol": f"s{index:03d}",
                    "_r654_rank_ep_raw": ep,
                    "_r654_rank_dividend_raw": dividend,
                    "_r654_rank_cash_quality_raw": cash,
                    "core_score": core * 100.0,
                }
            )
    return pl.DataFrame(rows)


def test_residual_helpers_reuse_daily_ols_and_are_orthogonal() -> None:
    module = _runner()
    frame = _residual_fixture()

    ep_frame, ep_diagnostics = module._residualize_ep_against_dividend(frame)
    ep_corr = ep_diagnostics["residual_raw_vs_dividend_rank"]["full"]
    ep_mean = ep_diagnostics["ols_by_window"]["full"]["residual_mean_abs_max"]
    assert ep_corr["max_abs"] is not None and ep_corr["max_abs"] <= 1e-8
    assert ep_mean is not None and ep_mean <= 1e-10

    cash_frame, cash_diagnostics = module._residualize_cash_quality_against_core(ep_frame)
    cash_corr = cash_diagnostics["residual_raw_vs_core_score"]["full"]
    cash_mean = cash_diagnostics["ols_by_window"]["full"]["residual_mean_abs_max"]
    assert cash_corr["max_abs"] is not None and cash_corr["max_abs"] <= 1e-8
    assert cash_mean is not None and cash_mean <= 1e-10
    assert cash_frame["_r654_rank_cq_residual"].is_not_null().all()
