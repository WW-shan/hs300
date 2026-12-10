from __future__ import annotations

import functools
import importlib.util
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
ANALYSIS = ROOT / "scripts" / "research_r664a_analysis.py"


@functools.cache
def _analysis() -> Any:
    assert ANALYSIS.is_file(), f"missing R664A analysis module: {ANALYSIS}"
    spec = importlib.util.spec_from_file_location("research_r664a_analysis_test", ANALYSIS)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _base() -> Any:
    module = _analysis()
    return module.base


def _curve(rate: float = 0.001, days: int = 8) -> list[dict[str, Any]]:
    value = 1.0
    rows = [{"date": "2022-01-03", "value": value}]
    for index in range(1, days):
        value *= 1.0 + rate
        rows.append({"date": f"2022-01-{3 + index:02d}", "value": value})
    return rows


def _run(
    *,
    excess: Any,
    total: Any,
    excess_sharpe: Any,
    max_drawdown: Any,
    trade_count: Any,
    curve: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "stats": {
            "total_return": total,
            "max_drawdown": max_drawdown,
        },
        "metrics": {
            "excess_hs300_annual": excess,
            "excess_sharpe": excess_sharpe,
            "comparison": {"hs300_return": 0.01},
        },
        "trade_count": trade_count,
        "curve": curve or _curve(),
    }


def _point(
    name: str,
    deltas: tuple[float | None, float | None, float | None],
    *,
    min_sharpe: float | None,
    compounded: float | None,
    order: int,
    mean_sharpe: float | None = None,
    worst_mdd: float | None = -0.1,
) -> dict[str, Any]:
    return {
        "parameter": name,
        "variant": name,
        "slot": name,
        "label": name,
        "order": order,
        "fold_incremental_excess_annual": {
            "f1": deltas[0],
            "f2": deltas[1],
            "f3": deltas[2],
        },
        "min_incremental_sharpe": min_sharpe,
        "mean_incremental_sharpe": mean_sharpe,
        "total_incremental_return": compounded,
        "compounded_incremental_return": compounded,
        "worst_fold_max_drawdown": worst_mdd,
    }


def _fold_runs(module: Any, variant: str) -> dict[str, dict[str, Any]]:
    rows: dict[str, dict[str, Any]] = {}
    for index, fold_id in enumerate(("f1", "f2", "f3"), start=1):
        rows[f"{variant}|{fold_id}|2x"] = {
            "run_id": f"{variant}{fold_id}"[:12].ljust(12, "a"),
            "manifest_path": f"backtest_runs/{variant}_{fold_id}_2x.json",
            "manifest_sha256": f"{index:064x}"[-64:],
            "stats": {
                "total_return": 0.01 * index,
                "max_drawdown": -0.01 * index,
            },
            "metrics": {
                "excess_hs300_annual": 0.02 * index,
                "excess_sharpe": 0.5 * index,
                "comparison": {"hs300_return": 0.005 * index},
            },
            "trade_count": 10 * index,
            "curve": _curve(rate=0.001 * index),
        }
    return rows


def test_aggregate_fold_point_preserves_missing_and_bool_as_unknown() -> None:
    module = _analysis()
    base_variant = module.base.BASE_VARIANT
    runs = _fold_runs(module, base_variant)
    runs[f"{base_variant}|f2|2x"]["stats"]["total_return"] = None
    runs[f"{base_variant}|f2|2x"]["metrics"]["excess_hs300_annual"] = float("nan")
    runs[f"{base_variant}|f2|2x"]["metrics"]["excess_sharpe"] = True
    runs[f"{base_variant}|f2|2x"]["stats"]["max_drawdown"] = None
    runs[f"{base_variant}|f2|2x"]["trade_count"] = True

    point = module.aggregate_fold_point(base_variant, runs)

    assert point["fold_excess_hs300_annual"]["f2"] is None
    assert point["fold_excess_sharpe"]["f2"] is None
    assert point["total_strategy_return"] is None
    assert point["total_hs300_return"] == pytest.approx((1.005 * 1.01 * 1.015) - 1.0)
    assert point["total_excess_hs300"] is None
    assert point["worst_fold_max_drawdown"] is None
    assert point["trade_count"] is None
    assert point["mean_excess_hs300_annual"] is None
    assert point["min_excess_sharpe"] is None
    assert point["unknown_reasons"]["f2.stats.total_return"] == "missing_or_nonfinite"
    assert point["unknown_reasons"]["f2.metrics.excess_hs300_annual"] == "missing_or_nonfinite"
    assert point["unknown_reasons"]["f2.metrics.excess_sharpe"] == "missing_or_nonfinite"
    assert point["unknown_reasons"]["f2.stats.max_drawdown"] == "missing_or_nonfinite"
    assert point["unknown_reasons"]["f2.trade_count"] == "missing_or_nonfinite"


def test_aggregate_fold_point_marks_proxy_excess_sharpe() -> None:
    module = _analysis()
    point = module.aggregate_fold_point(
        module.base.BASE_VARIANT,
        _fold_runs(module, module.base.BASE_VARIANT),
    )
    assert point["excess_sharpe_is_proxy"] is True
    assert point["excess_sharpe_definition"] == (module.BASE_EXCESS_SHARPE_PROXY_DEFINITION)
    assert "R651" in point["excess_sharpe_note"]


def test_aggregate_incremental_fold_point_preserves_missing_excess_and_total() -> None:
    module = _analysis()
    variant = module.base.NEW_VARIANTS[0]
    runs = _fold_runs(module, variant)
    base_runs = _fold_runs(module, module.base.BASE_VARIANT)
    runs.update(base_runs)

    runs[f"{variant}|f2|2x"]["metrics"]["excess_hs300_annual"] = float("nan")
    runs[f"{variant}|f2|2x"]["stats"]["total_return"] = None
    runs[f"{variant}|f2|2x"]["stats"]["max_drawdown"] = True
    runs[f"{variant}|f2|2x"]["trade_count"] = None

    point = module.aggregate_incremental_fold_point(variant, runs)

    assert point["fold_incremental_excess_annual"]["f2"] is None
    assert point["fold_incremental_total_return"]["f2"] is None
    assert point["mean_incremental_excess_annual"] is None
    assert point["total_incremental_return"] is None
    assert point["compounded_incremental_return"] is None
    assert point["worst_fold_max_drawdown"] is None
    assert point["trade_count"] is None
    assert point["unknown_reasons"]["f2.metrics.excess_hs300_annual"] == "missing_or_nonfinite"
    assert point["unknown_reasons"]["f2.stats.total_return"] == "missing_or_nonfinite"
    assert point["unknown_reasons"]["f2.stats.max_drawdown"] == "missing_or_nonfinite"
    assert point["unknown_reasons"]["f2.trade_count"] == "missing_or_nonfinite"
    assert "unknown_fold_incremental_excess_annual" in point["exclusion_reasons"]
    assert point["selection_eligible"] is False


def test_select_incremental_risk_return_keeps_risk_eligible_dominated_point() -> None:
    module = _analysis()
    risky_high_return = _point(
        "A",
        (0.04, 0.04, 0.04),
        min_sharpe=-0.1,
        compounded=0.12,
        order=1,
    )
    lower_return_risk_ok = _point(
        "B",
        (0.01, 0.01, 0.01),
        min_sharpe=0.5,
        compounded=0.03,
        order=2,
    )

    selection = module.select_incremental_risk_return([risky_high_return, lower_return_risk_ok])

    assert selection["return_only_frontier"] == ["A"]
    assert selection["return_pareto_frontier"] == selection["return_only_frontier"]
    assert selection["risk_return_pareto_frontier"] == ["B"]
    assert selection["eligible_points"] == ["B"]
    assert selection["selected_variant"] == "B"
    assert selection["selected_point"]["parameter"] == "B"
    by_name = {point["parameter"]: point for point in selection["points"]}
    assert by_name["A"]["selection_eligible"] is False
    assert "nonpositive_min_incremental_sharpe" in by_name["A"]["exclusion_reasons"]
    assert by_name["B"]["selection_eligible"] is True


def test_select_incremental_risk_return_is_return_first_among_frontier() -> None:
    module = _analysis()
    high_return = _point(
        "high_return",
        (0.06, 0.04, 0.03),
        min_sharpe=0.2,
        compounded=0.13,
        order=1,
    )
    high_sharpe = _point(
        "high_sharpe",
        (0.03, 0.03, 0.03),
        min_sharpe=0.8,
        compounded=0.09,
        order=2,
    )

    selection = module.select_incremental_risk_return([high_return, high_sharpe])

    assert set(selection["risk_return_pareto_frontier"]) == {"high_return", "high_sharpe"}
    assert selection["selected_variant"] == "high_return"


def test_select_incremental_risk_return_unknown_metrics_has_no_winner() -> None:
    module = _analysis()
    unknown = _point(
        "unknown",
        (0.04, None, 0.02),
        min_sharpe=0.5,
        compounded=0.08,
        order=1,
    )

    selection = module.select_incremental_risk_return([unknown])

    assert selection["selected_variant"] is None
    assert selection["no_winner_reason"] == "no_point_passed_incremental_risk_gate"
    point = selection["points"][0]
    assert point["selection_eligible"] is False
    assert "unknown_fold_incremental_excess_annual" in point["exclusion_reasons"]


def test_ranking_sort_key_treats_zero_as_real_and_none_as_last() -> None:
    module = _analysis()
    rows = [
        {"annualized_excess": 0.0, "excess_sharpe": 0.0, "calmar": 0.0, "grid_order": 0},
        {"annualized_excess": -0.05, "excess_sharpe": -0.1, "calmar": -0.2, "grid_order": 1},
        {"annualized_excess": None, "excess_sharpe": None, "calmar": None, "grid_order": 2},
    ]

    ranked = sorted(rows, key=module.ranking_sort_key)

    assert [row["grid_order"] for row in ranked] == [0, 1, 2]


def test_disposition_status_selected_but_validation_failed_is_selected_unconfirmed() -> None:
    module = _analysis()
    selected = module.base.NEW_VARIANTS[0]

    status = module.disposition_status(
        variant=selected,
        selected_variant=selected,
        validation_confirmed=False,
        incremental_excess=0.02,
        incremental_sharpe=0.5,
    )
    assert status == "selected_unconfirmed"

    confirmed = module.disposition_status(
        variant=selected,
        selected_variant=selected,
        validation_confirmed=True,
        incremental_excess=0.02,
        incremental_sharpe=0.5,
    )
    assert confirmed == "retain_incremental"

    base_status = module.disposition_status(
        variant=module.base.BASE_VARIANT,
        selected_variant=selected,
        validation_confirmed=False,
        incremental_excess=0.02,
        incremental_sharpe=0.5,
    )
    assert base_status == "reference_control"


def test_select_incremental_risk_return_rejects_duplicate_parameters() -> None:
    module = _analysis()
    point = _point("same", (0.02, 0.02, 0.02), min_sharpe=0.2, compounded=0.06, order=1)
    with pytest.raises(ValueError, match="duplicate"):
        module.select_incremental_risk_return([point, dict(point)])
