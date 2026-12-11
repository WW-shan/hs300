from __future__ import annotations

import hashlib
import importlib.util
import math
import sys
import unittest.mock
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))
PATH = ROOT / "scripts/research_r670_k7_holding_period.py"


def _load_runner() -> Any:
    spec = importlib.util.spec_from_file_location("research_r670_runner_test", PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


runner = _load_runner()


def _config(days: int) -> Any:
    return SimpleNamespace(
        start=date(2025, 1, 1), end=date(2025, 10, 13), max_positions=10,
        params={
            "top_rank": 20, "max_industry_positions": 3,
            "scoring": {runner.SCORE_FIELD: 1.0},
            "directions": {runner.SCORE_FIELD: "high"},
        },
        overrides={"max_hold_days": days, "stop_loss": -0.12, "trailing_stop": None},
        matching="open_t+1", max_exposure_pct=1.0, position_sizing="equal",
        position_policy=None, position_policy_params=None, hs300=False,
        commission_pct=0.0004, slippage_bps=10.0, fees_pct=0.0004,
        stamp_tax_pct=0.0005,
    )


def _prepared() -> Any:
    return SimpleNamespace(signature="fixed")


def _manifest(days: int = 60) -> dict[str, Any]:
    config = _config(days)
    return {
        "run_id": "a" * 16,
        "persistence": {"status": "saved"},
        "lookahead": {"status": "passed"},
        "execution_timing": {"status": "passed"},
        "config": {
            "start": str(config.start), "end": str(config.end),
            "max_positions": config.max_positions, "params": config.params,
            "overrides": config.overrides, "matching": config.matching,
            "entry_fill": "open_t+1", "exit_fill": "open_t+1",
            "max_exposure_pct": 1.0, "position_sizing": "equal",
            "position_policy": None, "position_policy_params": None,
            "hs300": False, "commission_pct": 0.0004, "slippage_bps": 10.0,
            "fees_pct": 0.0004, "stamp_tax_pct": 0.0005,
        },
    }


def _point(
    variant: str,
    *,
    mean: Any = 0.1,
    compounded: Any = 0.1,
    minimum: Any = 0.2,
    average: Any = 0.4,
    mdd: Any = -0.3,
    order: int = 0,
) -> dict[str, Any]:
    return {
        "parameter": variant, "variant": variant, "order": order,
        "mean_incremental_excess_annual": mean,
        "compounded_incremental_return": compounded,
        "min_incremental_sharpe": minimum,
        "mean_incremental_sharpe": average,
        "worst_fold_max_drawdown": mdd,
    }


def _curve(days: int = 12) -> list[dict[str, Any]]:
    return [
        {"date": f"2024-01-{index + 1:02d}", "value": 1_000_000.0 + index * 100}
        for index in range(days)
    ]


def _fold_run(value: float, run_id: str) -> dict[str, Any]:
    return {
        "run_id": run_id, "manifest_path": f"backtest_runs/{run_id}.json",
        "manifest_sha256": "a" * 64, "trade_count": 10,
        "curve": [{"date": "2024-01-01", "value": 1_000_000.0},
                  {"date": "2024-01-02", "value": 1_000_000.0 * (1.0 + value)}],
        "stats": {"total_return": value, "max_drawdown": -0.1},
        "metrics": {"excess_hs300_annual": value},
    }


def test_only_one_axis_and_24_new_12_replay_are_frozen() -> None:
    assert runner.RESEARCH_TYPE == "diagnostic_simulation"
    assert runner.BASE_VARIANT == "p10_c3_h60"
    assert runner.NEW_VARIANTS == ("p10_c3_h40", "p10_c3_h80")
    assert runner.SCORE_FIELD == "r657_k7_cq_w0p25_source_score"
    assert [row["max_hold_days"] for row in runner.variant_specs()] == [60, 40, 80]
    assert all(row["score_field"] == runner.SCORE_FIELD for row in runner.variant_specs())
    assert all(row["max_positions"] == 10 and row["industry_cap"] == 3 for row in runner.variant_specs())
    assert all(row["stop_loss"] == -0.12 for row in runner.variant_specs())
    assert runner.run_plan()["counts"] == {
        "new": 24, "reuse": 12, "total": 36,
        "per_variant": {variant: 12 for variant in runner.VARIANT_ORDER},
    }
    assert {row["cost"] for row in runner.run_plan()["new_runs"] if row["window"] == "full"} == {"2x", "3x", "5x"}


def test_selection_protocol_is_r670_not_relabelled_r668() -> None:
    protocol = runner.selection_protocol()
    assert protocol["version"] == "r670_holding_period_canonical_v1"
    assert protocol["eligibility_before_frontier"] is True
    assert protocol["validation_used_for_selection"] is False
    assert protocol["recent_used_for_selection"] is False
    assert protocol["return_only_prefilter"] is False
    sections = runner.preregistration_selection_sections()
    assert sections["parameters"] == sections["gates"]
    assert sections["parameters"]["selection_protocol_sha256"] == runner.canonical_sha256(protocol)
    assert runner.selection_protocol() != runner._r668().selection_protocol()


@pytest.mark.parametrize("field", ["mean", "compounded", "minimum", "average", "mdd"])
@pytest.mark.parametrize("bad", [None, True, float("nan"), float("inf")])
def test_missing_boolean_or_nonfinite_metrics_fail_closed(field: str, bad: Any) -> None:
    selection = runner.select_incremental_risk_return([
        _point("p10_c3_h40"), _point("p10_c3_h80", **{field: bad}, order=1)
    ])
    assert selection["selected_variant"] == "p10_c3_h40"
    rejected = selection["points"][1]
    assert rejected["selection_eligible"] is False
    assert rejected["exclusion_reasons"]


def test_no_positive_train_increment_means_no_confirmation_or_winner() -> None:
    selection = runner.select_incremental_risk_return([
        _point("p10_c3_h40", mean=0.1, compounded=-0.01),
        _point("p10_c3_h80", mean=-0.1, compounded=0.2, minimum=2.0),
    ])
    assert selection["selected_variant"] is None
    assert selection["no_winner_reason"] == "no_point_passed_incremental_eligibility"
    assert selection["validation_confirmation"] == {
        "selected_variant": None, "validation_confirmed": False,
        "not_run_as_confirmation": True, "status": "not_run",
        "reselect_performed": False,
    }
    assert runner.selection_gate(selection)["not_run_as_confirmation"] is True


def test_high_mdd_does_not_replace_return_risk_pareto() -> None:
    high = _point("p10_c3_h40", mean=0.25, minimum=0.5, mdd=-0.35)
    defensive = _point("p10_c3_h80", mean=0.10, minimum=1.0, mdd=-0.1, order=1)
    selection = runner.select_incremental_risk_return([high, defensive])
    assert set(selection["risk_return_pareto_frontier"]) == set(runner.NEW_VARIANTS)
    assert selection["selected_variant"] == "p10_c3_h40"
    assert selection["points"][0]["exclusion_reasons"] == []


def test_typed_config_binds_actual_max_hold_and_prepared_signature() -> None:
    service = SimpleNamespace(_matrix_prepare_signature=lambda config: "fixed")
    checks = runner._typed_config_checks(
        _config(40), prepared=_prepared(), service=service,
        score_field=runner.SCORE_FIELD, start=date(2025, 1, 1),
        end=date(2025, 10, 13), cost="2x", max_positions=10,
        industry_cap=3, max_hold_days=40, label="test",
    )
    assert checks["typed_config_max_hold_days"] is True
    with pytest.raises(RuntimeError, match="max_hold_days"):
        runner._typed_config_checks(
            _config(60), prepared=_prepared(), service=service,
            score_field=runner.SCORE_FIELD, start=date(2025, 1, 1),
            end=date(2025, 10, 13), cost="2x", max_positions=10,
            industry_cap=3, max_hold_days=40, label="test",
        )


def test_config_builder_does_not_relabel_r659a_60_day_config() -> None:
    captured: dict[str, Any] = {}

    def build(*args: Any, **kwargs: Any) -> Any:
        captured.update(kwargs)
        return _config(int(kwargs["max_hold_days"]))

    binding = {"p5": object(), "runtime_fixed": {"industries": {"000001.SZ": "bank"}}}
    service = SimpleNamespace(_matrix_prepare_signature=lambda config: "fixed")
    config = runner._build_config(
        binding, _prepared(), service=service, start=date(2025, 1, 1),
        end=date(2025, 10, 13), cost="2x", max_hold_days=80,
        config_builder=build,
    )
    assert captured["max_hold_days"] == 80
    assert captured["score_field"] == runner.SCORE_FIELD
    assert config.overrides["max_hold_days"] == 80
    assert config.hs300 is False


def test_prepare_uses_project_preparer_for_changed_horizon() -> None:
    observed: dict[str, Any] = {}
    from app.backtest.matrix import MarketDataMatrix

    original_market = MarketDataMatrix(
        timestamps=np.asarray([1, 2], dtype=np.int64),
        timestamp_labels=("2025-01-02", "2025-01-03"),
        session_ids=np.asarray([1, 2], dtype=np.int64),
        symbols=tuple(f"S{index:03d}" for index in range(283)), names=("test",),
        open=np.ones((2, 283)), high=np.ones((2, 283)), low=np.ones((2, 283)),
        close=np.ones((2, 283)), volume=np.ones((2, 283)),
        tradable=np.ones((2, 283), dtype=bool),
        limit_up_locked=np.zeros((2, 283), dtype=bool),
        limit_down_locked=np.zeros((2, 283), dtype=bool),
        fields={runner.SCORE_FIELD: np.ones((2, 283))},
    )
    expected = SimpleNamespace(
        signature="h40", market_data=original_market, load_end=runner.CUTOFF,
    )

    def prepare(configs: list[Any], *, market_data_override: Any) -> Any:
        observed["configs"] = configs
        observed["market"] = market_data_override
        return expected

    service = SimpleNamespace(
        _matrix_prepare_signature=lambda config: "h40",
        prepare_matrix_optimization=prepare,
    )
    original = SimpleNamespace(signature="h60", market_data=original_market)

    class Preview:
        @staticmethod
        def _prepared_preview(prepared: Any) -> dict[str, Any]:
            market = prepared.market_data
            labels = [str(value) for value in market.timestamp_labels]
            return {
                "symbols": len(market.symbols), "dates": len(labels),
                "rows": len(labels) * len(market.symbols),
                "start": labels[0], "end": labels[-1],
            "close_sha256": "c" * 64,
                "symbols_sha256": "a" * 64, "dates_sha256": "b" * 64,
            }

        array_digest = staticmethod(lambda value: hashlib.sha256(value.tobytes()).hexdigest())

    class R644:
        @staticmethod
        def _r630() -> Any:
            return Preview

    with unittest.mock.patch.object(runner, "_r644", return_value=R644):
        result = runner._prepare_for_config(
            {"service": service}, original, SimpleNamespace()
        )
    assert result is expected
    assert observed["market"] is original.market_data
    assert len(observed["configs"]) == 1


def test_horizon_binding_requires_two_variants_and_all_windows() -> None:
    loaded = runner._load_prepared()
    binding = runner._horizon_prepared_bindings(loaded)
    assert set(binding["horizons"]) == set(runner.NEW_VARIANTS)
    for variant, windows in binding["horizons"].items():
        assert set(windows) == set(runner.ALL_WINDOWS)
        assert all(row["symbols"] == 283 for row in windows.values())
        assert all(row["end"] <= str(runner.CUTOFF) for row in windows.values())
        for window in windows:
            assert binding["signatures"][variant][window]["score_binding"] == {
                runner.SCORE_FIELD: loaded["score_binding"][window][runner.SCORE_FIELD]
            }


def test_manifest_gate_rejects_wrong_days_and_formal_evidence() -> None:
    manifest = _manifest(40)
    checks = runner._manifest_execution_gate(
        manifest, variant="p10_c3_h40", window="validation", cost="2x", label="test"
    )
    assert checks["max_hold_days"] is True
    for days in (60, 80, None):
        invalid = _manifest(40)
        invalid["config"]["overrides"]["max_hold_days"] = days
        with pytest.raises(RuntimeError, match="execution manifest"):
            runner._manifest_execution_gate(
                invalid, variant="p10_c3_h40", window="validation", cost="2x", label="test"
            )


def test_base_replay_must_have_nonempty_exact_checks() -> None:
    assert runner.all_base_replays_exact({}) is False
    assert runner.all_base_replays_exact({"base": {"replay_checks": {}}}) is False
    checks = {"prepared_signature_match": True, "curve_sha_match": True,
              "stats_match": True, "trade_count_match": True}
    with_hash = {**checks, "actual_curve_sha256": "a" * 64, "expected_curve_sha256": "a" * 64}
    assert runner.all_base_replays_exact({"base": {"replay_checks": with_hash}}) is True
    assert runner.all_base_replays_exact({"base": {"replay_checks": {**checks, "stats_match": False}}}) is False


def test_replay_variant_is_not_inferred_from_source_window() -> None:
    source = runner._load_prepared()["source_binding"]["public_runs"]["p10_c3|validation|2x"]
    assert source["variant"] == "p10_c3"
    assert runner.BASE_VARIANT == "p10_c3_h60"
    assert runner.run_plan()["reuse_runs"][0]["variant"] == runner.BASE_VARIANT


def test_fold_aggregation_uses_compounded_candidate_minus_compounded_base() -> None:
    runs: dict[str, dict[str, Any]] = {}
    for index, fold in enumerate(runner.FOLDS, start=1):
        candidate = _fold_run([0.1, -0.05, 0.2][index - 1], f"c{index}")
        base = _fold_run([0.05, 0.02, 0.1][index - 1], f"b{index}")
        runs[f"p10_c3_h40|{fold['id']}|2x"] = candidate
        runs[f"p10_c3_h60|{fold['id']}|2x"] = base
    point = runner._aggregate_fold_point("p10_c3_h40", runs)
    expected = math.prod([1.1, 0.95, 1.2]) - math.prod([1.05, 1.02, 1.1])
    assert point["compounded_incremental_return"] == pytest.approx(expected)
    assert point["params"] == {"variant": "p10_c3_h40", "max_hold_days": 40,
                               "max_positions": 10, "industry_cap": 3}
    assert len(point["fold_rows"]) == 3


def test_incremental_sharpe_rejects_short_or_constant_series() -> None:
    assert runner._r664()._incremental_sharpe(np.asarray([])) is None
    assert runner._r664()._incremental_sharpe(np.asarray([0.01])) is None
    assert runner._r664()._incremental_sharpe(np.asarray([0.01, 0.01])) is None


def test_no_new_run_or_attempt_can_overwrite_result() -> None:
    assert runner.output_policy() == {
        "active_version": None, "orders_generated": False,
        "paper_target_generated": False, "production_enabled": False,
    }
    assert runner.RESULT_PATH.name == "r670_k7_holding_period_result.json"
    payload = runner._attempt_payload(
        ValueError("stop"), preregistration_sha256="b" * 64,
        runner_sha256="c" * 64, run_plan_sha256="d" * 64,
        observed_manifests=[{"kind": "new_formal", "run_id": "a" * 16}],
    )
    assert payload["impact"]["new_formal_runs"] == 1
    assert payload["impact"]["result_published"] is False
    assert payload["status"] == "attempt_1_failed_before_result_publication"
