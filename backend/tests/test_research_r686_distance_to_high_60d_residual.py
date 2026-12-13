"""Focused behaviour contract for the R686 distance-to-high residual runner.

The runner is a thin research wrapper.  These tests cover only the behaviour
needed for the fixed candidate: low-direction ordering on the real distance
formula, null-preserving residual materialisation, complete-coverage validation,
selection eligibility, engine confirmation for the no-winner path, and the
non-persistent design check.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any
from uuid import uuid4

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
SCRIPTS = ROOT / "scripts"
for directory in (BACKEND, SCRIPTS):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

PATH = ROOT / "scripts/research_r686_distance_to_high_60d_residual.py"


def _load_runner() -> Any:
    name = f"_isolated_research_r686_distance_to_high_60d_{uuid4().hex}"
    spec = importlib.util.spec_from_file_location(name, PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def r686_runner() -> Any:
    module = _load_runner()
    try:
        yield module
    finally:
        sys.modules.pop(module.__name__, None)


def _point(runner: Any, **updates: Any) -> dict[str, Any]:
    point = {
        "variant": runner.CANDIDATE_VARIANT,
        "mean_incremental_excess_annual": 0.02,
        "compounded_incremental_return": 0.03,
        "mean_incremental_sharpe": 0.1,
        "min_incremental_sharpe": -0.8,
        "worst_fold_max_drawdown": -0.2,
    }
    point.update(updates)
    return point


def _distance_frame(runner: Any, count: int = 30) -> pl.DataFrame:
    from app.strategy.scoring import scoring_value_expr

    prices = pl.DataFrame(
        {"close": [float(99 - i) for i in range(count)], "high_60d": [100.0] * count}
    )
    values = (
        prices.select(scoring_value_expr(prices.columns, runner.FACTOR_ID)).to_series().to_list()
    )
    return pl.DataFrame(
        {
            "date": [date(2022, 5, 5)] * (count + 2),
            "symbol": [f"S{index:03d}" for index in range(count)] + ["NULL", "NAN"],
            "core_score": [float(index % 7) for index in range(count)] + [50.0, 50.0],
            runner.FACTOR_ID: [*values, None, float("nan")],
        }
    )


def test_candidate_raw_rank_frame_uses_real_low_direction_and_keeps_nulls(
    r686_runner: Any,
) -> None:
    raw = r686_runner._candidate_raw_rank_frame(_distance_frame(r686_runner)).sort("symbol")
    rows = {row["symbol"]: row for row in raw.to_dicts()}

    # -0.20 is materially farther below the 60-day high than -0.01.
    assert rows["S019"][r686_runner.RAW_RANK_FIELD] > rows["S000"][r686_runner.RAW_RANK_FIELD]
    assert rows["S019"][r686_runner.RAW_RANK_FIELD] == pytest.approx(19 / 29)
    assert rows["S000"][r686_runner.RAW_RANK_FIELD] == pytest.approx(0.0)
    assert rows["NULL"][r686_runner.RAW_RANK_FIELD] is None
    assert rows["NAN"][r686_runner.RAW_RANK_FIELD] is None


def test_candidate_rank_frame_computes_residual_and_preserves_nulls(r686_runner: Any) -> None:
    ranked = r686_runner.candidate_rank_frame(_distance_frame(r686_runner)).sort("symbol")
    rows = {row["symbol"]: row for row in ranked.to_dicts()}

    assert rows["S019"][r686_runner.RESIDUAL_RAW_FIELD] is not None
    assert (
        rows["S019"][r686_runner.RESIDUAL_RANK_FIELD]
        > rows["S000"][r686_runner.RESIDUAL_RANK_FIELD]
    )
    assert rows["NULL"][r686_runner.RESIDUAL_RAW_FIELD] is None
    assert rows["NAN"][r686_runner.RESIDUAL_RANK_FIELD] is None


def test_materialize_candidate_scores_uses_low_direction_and_keeps_missing_values(
    r686_runner: Any,
) -> None:
    dates = (
        date(2022, 5, 5),
        date(2022, 12, 30),
        date(2023, 12, 29),
        date(2024, 12, 31),
        date(2025, 6, 2),
        date(2025, 11, 3),
        date(2026, 11, 5),
    )
    base_numerator = 0.2 + 1.5 * 0.6 + 0.25 * 0.4
    base_denominator = 1.5 + 1.5 + 0.25
    baseline = base_numerator / base_denominator * 100.0
    baseline_field = getattr(r686_runner, "BASELINE_SCORE_FIELD", "r657_k7_cq_w0p25_source_score")
    rows: list[dict[str, Any]] = []
    for day in dates:
        for index in range(31):
            rows.append(
                {
                    "date": day,
                    "symbol": f"S{index:03d}",
                    "core_score": 50.0,
                    r686_runner.FACTOR_ID: -(index + 1) / 100.0,
                    "_core_numerator": 0.2,
                    "_core_denominator": 1.5,
                    "_r657_rank_ep_raw": 0.6,
                    "_r657_rank_cash_quality_residual": 0.4,
                    "_fallback": False,
                    "_n_active": 13,
                    baseline_field: baseline,
                }
            )
        rows.append(
            {
                "date": day,
                "symbol": "MISSING",
                "core_score": 50.0,
                r686_runner.FACTOR_ID: None,
                "_core_numerator": 0.2,
                "_core_denominator": 1.5,
                "_r657_rank_ep_raw": 0.6,
                "_r657_rank_cash_quality_residual": 0.4,
                "_fallback": False,
                "_n_active": 13,
                baseline_field: baseline,
            }
        )
    scored, diagnostics = r686_runner._materialize_candidate_scores(pl.DataFrame(rows))
    day_rows = scored.filter(pl.col("date") == dates[0])
    by_symbol = {row["symbol"]: row for row in day_rows.to_dicts()}

    assert diagnostics["residual_summary"]["algorithm"] == (
        "daily_low_rank_on_rank_core_ols_then_high_rank"
    )
    assert by_symbol["S019"][r686_runner.SCORE_FIELD] > by_symbol["S000"][r686_runner.SCORE_FIELD]
    assert by_symbol["MISSING"][r686_runner.RAW_RANK_FIELD] is None
    assert by_symbol["MISSING"][r686_runner.RESIDUAL_RAW_FIELD] is None
    assert by_symbol["MISSING"][r686_runner.SCORE_FIELD] == pytest.approx(baseline)


def test_candidate_factor_binding_is_distance_low_with_complete_coverage(
    r686_runner: Any,
) -> None:
    factor = r686_runner.candidate_factor_binding(ROOT)
    assert factor["factor_id"] == "distance_to_high_60d"
    assert factor["direction"] == "low"
    assert factor["declared_direction"] == "none"
    assert factor["selected_sign"] == -1
    assert factor["original_train_partial_nw_t"] == pytest.approx(1.445161)
    assert factor["coverage_limited"] is False
    assert factor["coverage_limited_reason"] is None
    assert set(factor["coverage_windows"]) == {"full", "train", "validation", "recent"}


def test_selection_requires_both_positive_train_returns(r686_runner: Any) -> None:
    winner = r686_runner.select_candidate_increment(_point(r686_runner))
    assert winner["selection_eligible"] is True
    assert winner["selected_variant"] == r686_runner.CANDIDATE_VARIANT

    for updates in (
        {"mean_incremental_excess_annual": -0.01},
        {"compounded_incremental_return": -0.01},
        {"mean_incremental_excess_annual": None},
        {"mean_incremental_excess_annual": True},
        {"compounded_incremental_return": 0},
        {"compounded_incremental_return": float("nan")},
    ):
        result = r686_runner.select_candidate_increment(_point(r686_runner, **updates))
        assert result["selection_eligible"] is False
        assert result["selected_variant"] is None
        assert result["no_winner_reason"]


def test_engine_validation_does_not_run_without_a_winner(r686_runner: Any) -> None:
    selection = r686_runner.select_candidate_increment(
        _point(r686_runner, mean_incremental_excess_annual=-0.01)
    )
    validation = r686_runner.engine.validation_confirmation(selection, {})
    assert validation["status"] == "not_run"
    assert validation["validation_confirmed"] is False
    assert validation["not_run_as_confirmation"] is True


def _coverage() -> dict[str, Any]:
    return {
        "window_candidate_coverage": {
            "full": 1.0,
            "train": 1.0,
            "validation": 1.0,
            "recent": 1.0,
            "f1": 1.0,
            "f2": 1.0,
            "f3": 1.0,
        },
        "coverage_limited": False,
        "coverage_limited_reason": None,
        "zero_fill": False,
    }


def test_check_coverage_accepts_complete_coverage(r686_runner: Any) -> None:
    r686_runner.check_coverage(_coverage())


@pytest.mark.parametrize(
    "mutation",
    (
        {"coverage_limited": True},
        {"coverage_limited_reason": "coverage below 1.0"},
        {"zero_fill": True},
        {"window_candidate_coverage": {"full": 1.0}},
        {"window_candidate_coverage": {**_coverage()["window_candidate_coverage"], "f3": 0.99}},
    ),
)
def test_check_coverage_rejects_incomplete_or_limited_coverage(
    r686_runner: Any, mutation: dict[str, Any]
) -> None:
    coverage = _coverage()
    coverage.update(mutation)
    with pytest.raises(RuntimeError):
        r686_runner.check_coverage(coverage)


def test_parameter_artifacts_use_r686_prefix(r686_runner: Any, tmp_path: Path) -> None:
    parameter_mc = {
        "grid": [
            {
                "parameter": "control",
                "train": {"stats": {"annual_return": 0.10, "max_drawdown": -0.20}},
                "validation": {"stats": {"annual_return": 0.05}},
            },
            {
                "parameter": "candidate",
                "train": {"stats": {"annual_return": 0.12, "max_drawdown": None}},
                "validation": {"stats": {"annual_return": 0.06}},
            },
        ],
        "bootstrap": {},
        "selected": None,
    }
    manifest, attachments = r686_runner._parameter_artifacts(parameter_mc, tmp_path)
    assert len(manifest) == 3
    assert all(row["path"].startswith("r686_distance_to_high_60d_") for row in manifest)
    assert not any(row["path"].startswith(("r673_", "r676_", "r677_")) for row in manifest)
    assert all(data.startswith(b"\x89PNG\r\n\x1a\n") for _name, data in attachments)


def test_design_check_has_no_persistent_r686_artifacts(
    r686_runner: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    paths = (
        r686_runner.PREREG_PATH,
        r686_runner.RESULT_PATH,
        r686_runner.MARKDOWN_PATH,
        r686_runner.ATTEMPT_PATH,
    )
    before = {path: path.exists() for path in paths}
    if hasattr(r686_runner, "prior_negative_binding"):
        monkeypatch.setattr(r686_runner, "prior_negative_binding", lambda root=None: {})
    assert r686_runner.main(["--design-check"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["research_id"] == "R686"
    assert {path: path.exists() for path in paths} == before


def test_charts_receive_nonzero_metrics(r686_runner, tmp_path, monkeypatch):
    from app.factor_research import standard_parameter_mc as mc

    plot = mc.plot_parameter_artifacts

    def checked(points, *args, **kwargs):
        assert points[0]["train_return"] == 0.13
        assert points[0]["validation_return"] == -0.04
        assert points[0]["mdd"] == -0.16
        return plot(points, *args, **kwargs)

    monkeypatch.setattr(mc, "plot_parameter_artifacts", checked)
    point = {
        "parameter": "candidate",
        "train": {"stats": {"annual_return": 0.13, "max_drawdown": -0.16}},
        "validation": {"stats": {"annual_return": -0.04}},
    }
    r686_runner._parameter_artifacts({"grid": [point]}, tmp_path)
    point["train"]["stats"]["annual_return"] = None
    with pytest.raises(RuntimeError):
        r686_runner._parameter_artifacts({"grid": [point]}, tmp_path)


@pytest.mark.parametrize(
    "candidate,baseline,confirmed", [(0, -0.01, False), (0.02, 0.02, False), (0.02, 0.01, True)]
)
def test_validation_requires_both_positive(r686_runner, candidate, baseline, confirmed):
    runner = r686_runner
    selected = runner.select_candidate_increment(_point(runner))
    runs = {
        f"{variant}|validation|2x": {"metrics": {"excess_hs300_annual": value}}
        for variant, value in zip(runner.VARIANTS, (baseline, candidate), strict=True)
    }
    result = runner.engine.validation_confirmation(selected, runs)
    assert result["validation_confirmed"] is confirmed
    assert result["not_run_as_confirmation"] is False
