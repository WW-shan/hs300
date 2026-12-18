from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r673_runtime_score_weight.py"


def _runner() -> Any:
    assert RUNNER.is_file(), f"missing R673 runner: {RUNNER}"
    spec = importlib.util.spec_from_file_location("research_r673_runner_test", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _point(**updates: Any) -> dict[str, Any]:
    point = {
        "variant": "k7_score_weight_p10_c3_v044",
        "mean_incremental_excess_annual": 0.02,
        "compounded_incremental_return": 0.03,
        "mean_incremental_sharpe": 0.4,
        "min_incremental_sharpe": -0.8,
        "worst_fold_max_drawdown": -0.15,
    }
    point.update(updates)
    return point


def _synthetic_stats(step: float) -> dict[str, float]:
    returns = (step, step / (1.0 + step))
    mean = sum(returns) / len(returns)
    variance = sum((value - mean) ** 2 for value in returns) / (len(returns) - 1)
    sharpe = mean / (variance**0.5) * (252.0**0.5)
    total_return = step * 2.0
    return {
        "annual_return": (1.0 + total_return) ** (252.0 / 2.0) - 1.0,
        "max_drawdown": -0.05,
        "total_return": total_return,
        "sharpe": sharpe,
    }


def test_r673_has_exactly_two_fixed_variants_and_24_new_runs() -> None:
    runner = _runner()
    assert runner.RESEARCH_ID == "R673"
    assert runner.RESEARCH_TYPE == "diagnostic_simulation"
    assert runner.VARIANTS == (
        "k7_equal_p10_c3_v044",
        "k7_score_weight_p10_c3_v044",
    )
    specs = {row["variant"]: row for row in runner.variant_specs()}
    assert specs[runner.VARIANTS[0]]["position_sizing"] == "equal"
    assert specs[runner.VARIANTS[1]]["position_sizing"] == "score_weight"
    for row in specs.values():
        assert row["max_positions"] == 10
        assert row["industry_cap"] == 3
        assert row["top_rank"] == 20
        assert row["max_hold_days"] == 60
        assert row["stop_loss"] == pytest.approx(-0.12)
        assert row["max_exposure_pct"] == pytest.approx(1.0)
    plan = runner.run_plan()
    assert plan["counts"] == {
        "new": 24,
        "reuse": 0,
        "total": 24,
        "per_variant": {variant: 12 for variant in runner.VARIANTS},
    }
    assert {row["cost"] for row in plan["new_runs"] if row["window"] == "full"} == {"2x", "3x", "5x"}


def test_score_weight_selection_requires_positive_mean_and_compounded_only() -> None:
    runner = _runner()
    selection = runner.select_score_weight_increment(_point())
    assert selection["selected_variant"] == "k7_score_weight_p10_c3_v044"
    assert selection["selection_eligible"] is True
    assert selection["min_incremental_sharpe_role"] == "disclosure_only_no_veto"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("mean_incremental_excess_annual", 0.0),
        ("mean_incremental_excess_annual", -0.01),
        ("mean_incremental_excess_annual", None),
        ("compounded_incremental_return", 0.0),
        ("compounded_incremental_return", -0.01),
        ("compounded_incremental_return", float("nan")),
        ("mean_incremental_excess_annual", True),
    ],
)
def test_score_weight_negative_or_missing_income_is_no_winner(field: str, value: Any) -> None:
    runner = _runner()
    selection = runner.select_score_weight_increment(_point(**{field: value}))
    assert selection["selected_variant"] is None
    assert selection["selection_eligible"] is False


@pytest.mark.parametrize(
    "field",
    ["mean_incremental_sharpe", "min_incremental_sharpe", "worst_fold_max_drawdown"],
)
def test_missing_risk_dimensions_are_disclosed_not_vetoed(field: str) -> None:
    runner = _runner()
    selection = runner.select_score_weight_increment(_point(**{field: None}))
    assert selection["selected_variant"] == "k7_score_weight_p10_c3_v044"
    assert field in selection["risk_unknowns"]
    assert selection["points"][0]["risk_unknowns"] == [field]
    assert selection["points"][0]["exclusion_reasons"] == []


def test_validation_requires_selected_absolute_and_incremental_positive() -> None:
    runner = _runner()
    selected = runner.VARIANTS[1]
    control = runner.VARIANTS[0]

    def runs(selected_excess: float, control_excess: float = 0.01) -> dict[str, dict[str, Any]]:
        return {
            f"{selected}|validation|2x": {"metrics": {"excess_hs300_annual": selected_excess}},
            f"{control}|validation|2x": {"metrics": {"excess_hs300_annual": control_excess}},
        }

    confirmed = runner.validation_confirmation({"selected_variant": selected}, runs(0.02))
    assert confirmed["status"] == "confirmed_positive"
    assert confirmed["validation_confirmed"] is True
    weak = runner.validation_confirmation({"selected_variant": selected}, runs(0.005))
    assert weak["status"] == "not_confirmed"
    assert weak["validation_confirmed"] is False
    negative = runner.validation_confirmation({"selected_variant": selected}, runs(-0.001, -0.05))
    assert negative["validation_confirmed"] is False
    no_winner = runner.validation_confirmation({"selected_variant": None}, {})
    assert no_winner["not_run_as_confirmation"] is True


def test_score_weight_protocol_states_engine_cap_and_no_min_fold_veto() -> None:
    runner = _runner()
    protocol = runner.selection_protocol()
    assert protocol["eligibility"] == {
        "mean_incremental_excess_annual": ">0",
        "compounded_incremental_return": ">0",
        "missing": "ineligible_not_zero",
    }
    assert protocol["min_incremental_sharpe_role"] == "disclosure_only_no_veto"
    assert protocol["risk_missing_policy"] == "disclosed_unknown_no_veto"
    assert protocol["score_weight_semantics"] == "normalized_score_tilt_with_per_position_cap"
    assert protocol["uses_old_runtime_manifest"] is False


def test_frozen_runtime_rejects_a_changed_tivelo_implementation() -> None:
    runner = _runner()
    frozen = json.loads(runner.PREREG_PATH.read_text())
    binding = frozen["parameters"]["runtime_code_binding"]
    assert binding["code_sha256"] == runner.EXPECTED_CURRENT_RUNTIME_CODE_SHA256
    assert binding["code_sha256"] == frozen["input_hashes"]["runtime_code_sha256"]
    implementation = binding["score_weight_implementation"]
    assert implementation["path"] == runner.SCORE_WEIGHT_IMPLEMENTATION
    assert implementation["sha256"] == runner.EXPECTED_SCORE_WEIGHT_IMPLEMENTATION_SHA256
    current = runner.sha256(runner.ROOT / runner.SCORE_WEIGHT_IMPLEMENTATION)
    if current != implementation["sha256"]:
        with pytest.raises(RuntimeError, match=r"current runtime code digest|Tivelo score_weight implementation"):
            runner.current_runtime_binding()
    else:
        assert runner.current_runtime_binding()["score_weight_implementation"] == implementation


def test_manifest_execution_checks_cover_sizing_matching_and_exit_controls() -> None:
    runner = _runner()
    spec = runner.variant_specs()[1]
    fold = runner.FOLDS[0]
    cost_profile = runner._COST_PROFILES["2x"]
    manifest = {
        "config": {
            "start": str(fold["start"]),
            "end": str(fold["end"]),
            "position_sizing": "score_weight",
            "position_policy": None,
            "position_policy_params": None,
            "matching": "open_t+1",
            "entry_fill": "open_t+1",
            "exit_fill": "open_t+1",
            "max_positions": 10,
            "max_exposure_pct": 1.0,
            "hs300": False,
            "params": {
                "scoring": {runner.SCORE_FIELD: 1.0},
                "directions": {runner.SCORE_FIELD: "high"},
                "top_rank": 20,
                "max_industry_positions": 3,
            },
            "overrides": {
                "max_hold_days": 60,
                "stop_loss": -0.12,
                "trailing_stop": None,
            },
            **cost_profile,
        }
    }
    assert all(runner._manifest_execution_checks(manifest, spec, fold["id"], "2x").values())
    manifest["config"]["position_sizing"] = "equal"
    assert runner._manifest_execution_checks(manifest, spec, fold["id"], "2x")["position_sizing"] is False
    manifest["config"]["position_sizing"] = "score_weight"
    manifest["config"]["matching"] = "close_t"
    assert runner._manifest_execution_checks(manifest, spec, fold["id"], "2x")["matching_open_t1"] is False


def test_fold_aggregation_consumes_formal_run_metrics() -> None:
    runner = _runner()
    runs: dict[str, dict[str, Any]] = {}
    for fold in runner.FOLDS:
        for variant, base_value, step in (
            (runner.CONTROL_VARIANT, 1.00, 0.010),
            (runner.CANDIDATE_VARIANT, 1.00, 0.012),
        ):
            runs[f"{variant}|{fold['id']}|2x"] = {
                "stats": {"annual_return": step, "max_drawdown": -0.05, "total_return": step * 2},
                "metrics": {"excess_hs300_annual": step},
                "curve": [
                    {"date": f"2022-01-0{index + 1}", "value": base_value + step * index}
                    for index in range(3)
                ],
                "trades": [],
                "trade_count": 1,
            }
    point = runner._aggregate_fold_point(runs)
    assert point["variant"] == runner.CANDIDATE_VARIANT
    assert point["mean_incremental_excess_annual"] == pytest.approx(0.002)
    assert point["compounded_incremental_return"] > 0.0


def test_independent_recalculation_recomputes_selection_and_metrics() -> None:
    runner = _runner()
    hs300 = {f"2022-01-0{index}": 0.0 for index in range(1, 4)}
    equal_weight = dict(hs300)
    runs: dict[str, dict[str, Any]] = {}
    for fold in runner.FOLDS:
        for variant, step in ((runner.CONTROL_VARIANT, 0.010), (runner.CANDIDATE_VARIANT, 0.012)):
            run = {
                "start": "2022-01-01",
                "end": "2022-01-03",
                "stats": _synthetic_stats(step),
                "curve": [
                    {"date": f"2022-01-0{index + 1}", "value": 1.0 + step * index}
                    for index in range(3)
                ],
                "trades": [],
                "trade_count": 1,
                "variant": variant,
                "window": fold["id"],
                "cost": "2x",
            }
            run["metrics"] = runner.base._r644()._r630()._run_metrics(run, hs300, equal_weight)
            runs[f"{variant}|{fold['id']}|2x"] = run
    runs[f"{runner.CANDIDATE_VARIANT}|validation|2x"] = dict(
        runs[f"{runner.CANDIDATE_VARIANT}|f1|2x"]
    )
    runs[f"{runner.CONTROL_VARIANT}|validation|2x"] = dict(
        runs[f"{runner.CONTROL_VARIANT}|f1|2x"]
    )
    point = runner._aggregate_fold_point(runs)
    selection = runner.select_score_weight_increment(point)
    validation = runner.validation_confirmation(selection, runs)
    receipt = runner.independent_recalculation_receipt(
        runs,
        point,
        selection,
        validation,
        hs300=hs300,
        equal_weight=equal_weight,
        require_manifest_spotchecks=False,
    )
    assert receipt["status"] == "pass", receipt["errors"]
    assert receipt["selection_recomputed"]["selected_variant"] == runner.CANDIDATE_VARIANT
    assert all(receipt["metrics_spotchecks"].values())
    assert receipt["reselect_performed"] is False


def test_confirmed_validation_never_claims_watch_or_admission() -> None:
    runner = _runner()
    assert runner.result_conclusion({"validation_confirmed": True}) == "diagnostic_only"
    assert runner.result_conclusion({"validation_confirmed": False}) == "diagnostic_only"


def test_independent_recalculation_fails_on_metric_tampering() -> None:
    runner = _runner()
    hs300 = {f"2022-01-0{index}": 0.0 for index in range(1, 4)}
    equal_weight = dict(hs300)
    runs: dict[str, dict[str, Any]] = {}
    for fold in runner.FOLDS:
        for variant, step in ((runner.CONTROL_VARIANT, 0.010), (runner.CANDIDATE_VARIANT, 0.012)):
            run = {
                "start": "2022-01-01",
                "end": "2022-01-03",
                "stats": _synthetic_stats(step),
                "curve": [{"date": f"2022-01-0{index + 1}", "value": 1.0 + step * index} for index in range(3)],
                "trades": [],
                "trade_count": 1,
            }
            run["metrics"] = runner.base._r644()._r630()._run_metrics(run, hs300, equal_weight)
            runs[f"{variant}|{fold['id']}|2x"] = run
    point = runner._aggregate_fold_point(runs)
    selection = runner.select_score_weight_increment(point)
    for variant in (runner.CONTROL_VARIANT, runner.CANDIDATE_VARIANT):
        runs[f"{variant}|validation|2x"] = dict(runs[f"{variant}|f1|2x"])
    validation = runner.validation_confirmation(selection, runs)
    runs[f"{runner.CANDIDATE_VARIANT}|f1|2x"]["metrics"]["excess_hs300_annual"] += 0.1
    receipt = runner.independent_recalculation_receipt(
        runs,
        point,
        selection,
        validation,
        hs300=hs300,
        equal_weight=equal_weight,
        require_manifest_spotchecks=False,
    )
    assert receipt["status"] == "fail"
    assert any("metrics spotcheck" in error for error in receipt["errors"])


def test_independent_bootstrap_fails_on_distribution_tampering() -> None:
    runner = _runner()
    full_index = list(runner.OUTER_WINDOWS).index("full") + 1
    curve = [{"date": f"2022-01-{index + 1:02d}", "value": 1.0 + index * 0.002} for index in range(30)]
    expected = runner._independent_bootstrap(curve, block_size=20, bootstrap_paths=2000, seed=67300 + full_index)
    parameter_mc = {
        "selected": {"variant": runner.CANDIDATE_VARIANT},
        "bootstrap": {"windows": {"full_2x": dict(expected)}},
    }
    runs = {f"{runner.CANDIDATE_VARIANT}|full|2x": {"curve": curve}}
    passing = runner.independent_bootstrap_receipt(parameter_mc, runs)
    assert passing["status"] == "pass", passing
    parameter_mc["bootstrap"]["windows"]["full_2x"]["total_p50"] += 0.01
    failing = runner.independent_bootstrap_receipt(parameter_mc, runs)
    assert failing["status"] == "fail"


def test_missing_realized_mdd_is_unknown_not_zero_filled() -> None:
    runner = _runner()
    runs: dict[str, dict[str, Any]] = {}
    for fold in runner.FOLDS:
        for variant, step in ((runner.CONTROL_VARIANT, 0.010), (runner.CANDIDATE_VARIANT, 0.012)):
            runs[f"{variant}|{fold['id']}|2x"] = {
                "stats": {"annual_return": step, "total_return": step * 2, "max_drawdown": None},
                "metrics": {"excess_hs300_annual": step},
                "curve": [{"date": f"2022-01-0{index + 1}", "value": 1.0 + step * index} for index in range(3)],
                "trade_count": 1,
            }
    point = runner._aggregate_fold_point(runs)
    assert point["worst_fold_max_drawdown"] is None
    selection = runner.select_score_weight_increment(point)
    assert selection["selected_variant"] == runner.CANDIDATE_VARIANT
    assert "worst_fold_max_drawdown" in selection["risk_unknowns"]


def test_parameter_artifacts_mark_missing_mdd_as_unknown_placeholder(tmp_path: Path) -> None:
    runner = _runner()
    parameter_mc = {
        "grid": [
            {
                "parameter": runner.CANDIDATE_VARIANT,
                "train": {"stats": {"annual_return": 0.12, "max_drawdown": None}},
                "validation": {"stats": {"annual_return": 0.08}},
            }
        ],
        "bootstrap": {"status": "not_run_as_confirmation"},
        "selected": None,
    }
    manifest, attachments = runner._build_parameter_validation_artifacts(parameter_mc, tmp_path)
    assert len(manifest) == 3
    assert len(attachments) == 3
    assert parameter_mc["grid"][0]["train"]["stats"]["max_drawdown"] is None
    assert all(content.startswith(b"\x89PNG\r\n\x1a\n") for _, content in attachments)


def test_public_run_preserves_score_weight_implementation_binding() -> None:
    runner = _runner()
    payload = runner._public_run(
        {
            "label": "r673_x",
            "phase": "train_fold",
            "variant": runner.CANDIDATE_VARIANT,
            "window": "f1",
            "cost": "2x",
            "score_weight_implementation": {"path": runner.SCORE_WEIGHT_IMPLEMENTATION, "sha256": "a" * 64},
        }
    )
    assert payload["score_weight_implementation"]["sha256"] == "a" * 64
    assert payload["phase"] == "train_fold"


def test_manifest_uniqueness_gate_rejects_duplicate_or_old_manifest_reuse() -> None:
    runner = _runner()
    runs: dict[str, dict[str, Any]] = {}
    for index in range(24):
        runs[f"run-{index}"] = {
            "run_id": f"{index:010x}",
            "manifest_sha256": f"{index + 1:064x}",
            "manifest_path": f"backtest_runs/{index + 1:010x}.json",
        }
    loaded = {"reuse_binding": {"old": {"manifest_records": [{"run_id": "ffffffffff", "manifest_sha256": "f" * 64}]}}}
    assert runner.manifest_uniqueness_receipt(runs, loaded)["status"] == "pass"
    runs["run-1"]["manifest_sha256"] = runs["run-0"]["manifest_sha256"]
    receipt = runner.manifest_uniqueness_receipt(runs, loaded)
    assert receipt["status"] == "fail"
    assert receipt["checks"]["manifest_sha_unique_24"] is False


def test_independent_metrics_fail_closed_on_missing_stats() -> None:
    runner = _runner()
    hs300 = {"2022-01-02": 0.0}
    equal_weight = dict(hs300)
    run = {
        "start": "2022-01-01",
        "end": "2022-01-03",
        "curve": [{"date": "2022-01-01", "value": 1.0}, {"date": "2022-01-02", "value": 1.1}],
        "stats": {"annual_return": 0.1, "sharpe": 1.0},
    }
    with pytest.raises(RuntimeError, match="total_return"):
        runner._independent_run_metrics(run, hs300, equal_weight)


def test_parameter_display_only_replaces_unknown_mdd() -> None:
    runner = _runner()
    points = [
        {"train": {"stats": {"max_drawdown": -0.12}}},
        {"train": {"stats": {"max_drawdown": None}}},
    ]
    display, risk_unknown = runner._parameter_display_points(points)
    assert risk_unknown is True
    assert display[0]["train"]["stats"]["max_drawdown"] == -0.12
    assert display[1]["train"]["stats"]["max_drawdown"] == 0.0
    assert points[1]["train"]["stats"]["max_drawdown"] is None


def test_train_mdd_unknown_reasons_are_explicit() -> None:
    runner = _runner()
    runs = [{"stats": {"max_drawdown": -0.1 if index < 2 else None}} for index in range(3)]
    assert runner._train_mdd_unknown_reasons(runs) == {
        f"{runner.FOLDS[2]['id']}.stats.max_drawdown": "missing_or_nonfinite"
    }


def test_independent_metrics_reject_nonfinite_or_partial_benchmark() -> None:
    runner = _runner()
    run = {
        "start": "2022-01-01",
        "end": "2022-01-03",
        "stats": _synthetic_stats(0.01),
        "curve": [{"date": f"2022-01-0{index + 1}", "value": 1.0 + 0.01 * index} for index in range(3)],
    }
    with pytest.raises(RuntimeError, match="benchmark"):
        runner._independent_run_metrics(
            run,
            {"2022-01-02": bool(0), "2022-01-03": 0.0},
            {"2022-01-02": 0.0, "2022-01-03": 0.0},
        )
    with pytest.raises(RuntimeError, match="benchmark"):
        runner._independent_run_metrics(run, {"2022-01-02": float("nan"), "2022-01-03": 0.0}, {"2022-01-02": 0.0, "2022-01-03": 0.0})
    with pytest.raises(RuntimeError, match="benchmark observations"):
        runner._independent_run_metrics(run, {"2022-01-02": 0.0}, {"2022-01-02": 0.0, "2022-01-03": 0.0})


def test_independent_metrics_fail_closed_on_tampered_stats() -> None:
    runner = _runner()
    run = {
        "start": "2022-01-01",
        "end": "2022-01-03",
        "stats": _synthetic_stats(0.01),
        "curve": [{"date": f"2022-01-0{index + 1}", "value": 1.0 + 0.01 * index} for index in range(3)],
    }
    run["stats"]["total_return"] += 0.1
    with pytest.raises(RuntimeError, match="total_return"):
        runner._independent_run_metrics(run, {"2022-01-02": 0.0, "2022-01-03": 0.0}, {"2022-01-02": 0.0, "2022-01-03": 0.0})


def test_formal_stats_guard_rejects_zero_fill_inputs() -> None:
    runner = _runner()
    with pytest.raises(RuntimeError, match="annual_return"):
        runner._require_formal_stats({"total_return": 0.1, "sharpe": 1.0}, label="x")


def test_manifest_result_summary_must_match_run_stats() -> None:
    runner = _runner()
    stats = {"total_return": 0.2, "annual_return": 0.1, "max_drawdown": -0.12, "sharpe": 1.2, "win_rate": 0.6, "n_trades": 20}
    manifest = {"result_summary": {"total_return": 0.2, "annual_return": 0.1, "max_drawdown": -0.12, "sharpe": 1.2, "win_rate": 0.6, "n_trades": 20}}
    assert all(runner._manifest_result_checks(manifest, stats).values())
    manifest["result_summary"]["sharpe"] = 0.9
    assert runner._manifest_result_checks(manifest, stats)["result_summary_sharpe"] is False
