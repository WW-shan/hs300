from __future__ import annotations

import importlib.util
import sys
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

# Test imports must never start the default HS300 background member refresh.
import app.hs300.current as hs300_current  # noqa: E402

_ORIGINAL_LOAD_CURRENT_MEMBERS = hs300_current.load_current_members


def _load_members_without_background_refresh(*args: Any, **kwargs: Any) -> Any:
    kwargs.setdefault("background_refresh", False)
    return _ORIGINAL_LOAD_CURRENT_MEMBERS(*args, **kwargs)


hs300_current.load_current_members = _load_members_without_background_refresh

PATH = ROOT / "scripts/research_r668_revenue_growth_increment.py"


def _load_runner() -> Any:
    spec = importlib.util.spec_from_file_location("research_r668_runner_test", PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


runner = _load_runner()


def _point(
    name: str,
    *,
    mean_excess: float | None,
    compounded: float | None = 0.1,
    min_sharpe: float | None = 0.5,
    mean_sharpe: float | None = 0.7,
    mdd: float | None = -0.2,
    order: int = 0,
) -> dict[str, Any]:
    return {
        "parameter": name,
        "variant": name,
        "order": order,
        "fold_incremental_excess_annual": {
            "f1": mean_excess,
            "f2": mean_excess,
            "f3": mean_excess,
        },
        "mean_incremental_excess_annual": mean_excess,
        "compounded_incremental_return": compounded,
        "min_incremental_sharpe": min_sharpe,
        "mean_incremental_sharpe": mean_sharpe,
        "worst_fold_max_drawdown": mdd,
    }


def test_r668_variants_and_run_budget_are_exactly_frozen() -> None:
    specs = runner.variant_specs()
    assert [row["variant"] for row in specs] == list(runner.VARIANT_ORDER)
    assert runner.NEW_VARIANTS == (
        "revenue_growth_raw_w0p05",
        "revenue_growth_residual_w0p05",
    )
    assert {row["variant"]: row["candidate_weight"] for row in specs} == {
        runner.BASE_VARIANT: 0.0,
        "revenue_growth_raw_w0p05": 0.05,
        "revenue_growth_residual_w0p05": 0.05,
    }
    plan = runner.run_plan()
    assert plan["counts"] == {
        "new": 24,
        "reuse": 12,
        "total": 36,
        "per_variant": {variant: 12 for variant in runner.VARIANT_ORDER},
    }
    assert len(plan["new_runs"]) == 24
    assert len(plan["reuse_runs"]) == 12
    assert {row["cost"] for row in plan["new_runs"] if row["window"] == "full"} == {
        "2x",
        "3x",
        "5x",
    }


def test_directional_low_rank_endpoints_zero_and_minimum_cross_section() -> None:
    values = list(range(30))
    ranked = runner.directional_rank(values, direction="low")
    assert ranked[0] == pytest.approx(1.0)
    assert ranked[-1] == pytest.approx(0.0)
    assert all(value is not None for value in ranked)
    assert runner.directional_rank([None] * 29 + [0.0], direction="low") == [None] * 30


def test_candidate_rank_preserves_source_zero_and_keeps_null_missing() -> None:
    frame = pl.DataFrame(
        {
            "date": [runner.START] * 32,
            "symbol": [f"S{i:03d}" for i in range(32)],
            runner.FACTOR_ID: [0.0, *[float(i) for i in range(1, 30)], None, float("nan")],
        }
    )
    ranked = runner.candidate_rank_frame(frame)
    rows = ranked.sort("symbol").to_dicts()
    assert rows[0][runner.RAW_RANK_FIELD] == pytest.approx(1.0)
    assert rows[30][runner.RAW_RANK_FIELD] is None
    assert rows[31][runner.RAW_RANK_FIELD] is None


def test_residual_is_daily_intercept_ols_against_core_then_ranked() -> None:
    n = 60
    frame = pl.DataFrame(
        {
            "date": [runner.START] * n,
            "symbol": [f"S{i:03d}" for i in range(n)],
            "core_score": [float(i) for i in range(n)],
            runner.RAW_RANK_FIELD: [float(i) / 59.0 for i in range(n)],
        }
    )
    ranked, diagnostics = runner.residualize_candidate_rank(frame)
    assert diagnostics["n_dates"] == 1
    assert diagnostics["minimum_cross_section"] == n
    assert ranked[runner.RESIDUAL_RAW_FIELD].null_count() == 0
    assert ranked[runner.RESIDUAL_RANK_FIELD].null_count() == 0
    residual = ranked[runner.RESIDUAL_RAW_FIELD].to_numpy()
    core = ranked["core_score"].to_numpy()
    assert abs(float(residual.mean())) < 1e-12
    assert abs(float((residual * core).sum())) < 1e-12


def test_residual_cross_section_below_30_stays_null() -> None:
    frame = pl.DataFrame(
        {
            "date": [runner.START] * 29,
            "symbol": [f"S{i:03d}" for i in range(29)],
            "core_score": [float(i) for i in range(29)],
            runner.RAW_RANK_FIELD: [float(i) for i in range(29)],
        }
    )
    ranked, _ = runner.residualize_candidate_rank(frame)
    assert ranked[runner.RESIDUAL_RAW_FIELD].null_count() == 29
    assert ranked[runner.RESIDUAL_RANK_FIELD].null_count() == 29


def test_missing_min_incremental_sharpe_is_ineligible_not_zero() -> None:
    selection = runner.select_incremental_risk_return(
        [_point("raw", mean_excess=0.1, min_sharpe=None)]
    )
    assert selection["selected_variant"] is None
    point = selection["points"][0]
    assert point["selection_eligible"] is False
    assert "min_incremental_sharpe_not_positive" in point["exclusion_reasons"]
    assert selection["validation_confirmation"]["status"] == "not_run"
    assert selection["validation_confirmation"]["not_run_as_confirmation"] is True


def test_ineligible_high_point_cannot_dominate_or_enter_frontier() -> None:
    good = _point("eligible", mean_excess=0.05, min_sharpe=0.2, mdd=-0.3, order=0)
    ineligible = _point("ineligible_high", mean_excess=9.0, min_sharpe=9.0, mdd=0.0, order=1)
    ineligible["compounded_incremental_return"] = -1.0
    selection = runner.select_incremental_risk_return([good, ineligible])
    assert selection["eligible_points"] == ["eligible"]
    assert selection["risk_return_pareto_frontier"] == ["eligible"]
    assert selection["selected_variant"] == "eligible"


def test_dominated_eligible_point_is_removed_but_frontier_high_point_survives() -> None:
    frontier = _point("frontier", mean_excess=0.20, min_sharpe=0.5, mdd=-0.30, order=0)
    dominated = _point("dominated", mean_excess=0.10, min_sharpe=0.4, mdd=-0.35, order=1)
    selection = runner.select_incremental_risk_return([frontier, dominated])
    assert set(selection["eligible_points"]) == {"frontier", "dominated"}
    assert selection["risk_return_pareto_frontier"] == ["frontier"]
    assert selection["selected_variant"] == "frontier"


def test_risk_return_pareto_then_frozen_ranking_order() -> None:
    high_mean = _point("high_mean", mean_excess=0.20, min_sharpe=0.5, mdd=-0.30, order=0)
    high_sharpe = _point("high_sharpe", mean_excess=0.10, min_sharpe=1.0, mdd=-0.20, order=1)
    selection = runner.select_incremental_risk_return([high_sharpe, high_mean])
    assert set(selection["risk_return_pareto_frontier"]) == {"high_mean", "high_sharpe"}
    # Ranking maximizes mean incremental excess first after the Pareto stage.
    assert selection["selected_variant"] == "high_mean"
    assert selection["ranking_within_frontier"][0]["variant"] == "high_mean"

    tied_a = _point("tie_a", mean_excess=0.1, min_sharpe=1.0, mdd=-0.2, order=0)
    tied_b = _point("tie_b", mean_excess=0.1, min_sharpe=1.0, mdd=-0.2, order=1)
    tied = runner.select_incremental_risk_return([tied_b, tied_a])
    assert tied["selected_variant"] == "tie_a"


def test_selection_protocol_is_canonical_in_parameters_and_gates() -> None:
    sections = runner.preregistration_selection_sections()
    assert sections["parameters"]["selection_protocol"] == sections["gates"]["selection_protocol"]
    assert sections["parameters"]["selection_protocol_sha256"] == sections["gates"][
        "selection_protocol_sha256"
    ]
    assert sections["parameters"]["selection_protocol_sha256"] == (
        runner.canonical_sha256(runner.selection_protocol())
    )
    assert "return_only" not in runner.selection_protocol()["pareto_dimensions"]
    assert runner.selection_protocol()["pareto_dimensions"] == [
        "mean_incremental_excess_annual",
        "min_incremental_sharpe",
        "worst_fold_max_drawdown",
    ]


def test_selection_gate_frontier_matches_metrics_selection() -> None:
    points = [
        _point("a", mean_excess=0.2, min_sharpe=0.5, mdd=-0.3, order=0),
        _point("b", mean_excess=0.1, min_sharpe=1.0, mdd=-0.2, order=1),
    ]
    selection = runner.select_incremental_risk_return(points)
    gate = runner.selection_gate(selection)
    assert gate["risk_return_pareto_frontier"] == selection["risk_return_pareto_frontier"]
    assert gate["selected_variant"] == selection["selected_variant"]
    assert gate["selection_protocol_sha256"] == runner.canonical_sha256(
        runner.selection_protocol()
    )
    assert gate["base_replay_checks_nonempty"] is True


def test_no_winner_is_not_rewritten_as_confirmation() -> None:
    selection = runner.select_incremental_risk_return(
        [
            _point("negative", mean_excess=-0.1, compounded=0.2, min_sharpe=1.0),
            _point("zero_min", mean_excess=0.1, compounded=0.2, min_sharpe=0.0),
        ]
    )
    assert selection["selected_variant"] is None
    assert selection["no_winner_reason"] == "no_point_passed_incremental_eligibility"
    assert selection["validation_confirmation"] == {
        "selected_variant": None,
        "validation_confirmed": False,
        "not_run_as_confirmation": True,
        "status": "not_run",
        "reselect_performed": False,
    }


def test_all_base_replays_exact_rejects_empty_and_requires_nonempty_checks() -> None:
    assert runner.all_base_replays_exact({}) is False
    assert runner.all_base_replays_exact(
        {"base|x|2x": {"replay_checks": {}}}
    ) is False
    checks = {
        "prepared_signature_match": True,
        "curve_sha_match": True,
        "stats_match": True,
        "trade_count_match": True,
        "expected_curve_sha256": "a" * 64,
        "actual_curve_sha256": "a" * 64,
    }
    assert runner.all_base_replays_exact({"base|x|2x": {"replay_checks": checks}}) is True
    assert runner.all_base_replays_exact(
        {"base|x|2x": {"replay_checks": {**checks, "stats_match": False}}}
    ) is False
    assert runner.all_base_replays_exact(
        {"base|x|2x": {"replay_checks": {key: value for key, value in checks.items() if key != "curve_sha_match"}}}
    ) is False


def test_r668_aggregation_does_not_read_r664_variant_registry(monkeypatch: pytest.MonkeyPatch) -> None:
    def old_registry() -> Any:
        raise AssertionError("R664 variant registry must not be consulted")

    monkeypatch.setattr(runner.base, "variant_specs", old_registry)
    curve = [
        {"date": "2022-05-05", "value": 1.0},
        {"date": "2022-05-06", "value": 1.04},
        {"date": "2022-05-09", "value": 1.01},
    ]
    all_runs = {}
    for fold in runner.FOLDS:
        for variant, excess, total, values in (
            (runner.BASE_VARIANT, 0.01, 0.01, (1.0, 1.01, 1.02)),
            (runner.NEW_VARIANTS[0], 0.03, 0.04, (1.0, 1.03, 1.06)),
        ):
            candidate_curve = [
                {"date": day["date"], "value": value}
                for day, value in zip(curve, values, strict=True)
            ]
            all_runs[f"{variant}|{fold['id']}|2x"] = {
                "run_id": "a" * 12,
                "manifest_path": "backtest_runs/example.json",
                "manifest_sha256": "b" * 64,
                "stats": {"total_return": total, "max_drawdown": -0.1},
                "metrics": {"excess_hs300_annual": excess},
                "trade_count": 3,
                "curve": candidate_curve,
            }
    point = runner._aggregate_fold_point(runner.NEW_VARIANTS[0], all_runs)
    assert point["variant"] == runner.NEW_VARIANTS[0]
    assert point["mean_incremental_excess_annual"] == pytest.approx(0.02)
    assert point["min_incremental_sharpe"] is not None
    assert point["params"]["candidate_weight"] == 0.05


def test_r668_analysis_and_dispositions_do_not_delegate_to_r664(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def old_analysis(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("R664 analysis implementation must not be consulted")

    monkeypatch.setattr(runner.base, "performance_analysis", old_analysis)
    monkeypatch.setattr(runner.base, "dispositions", old_analysis)
    monkeypatch.setattr(runner.base, "standard_validation_analysis", old_analysis)

    def profile(run: dict[str, Any], **kwargs: Any) -> dict[str, Any]:
        return {
            "annualized_return": run["return"],
            "annualized_excess": run["return"],
            "total_return": run["return"],
            "cumulative_excess": run["return"],
            "sharpe": 1.0,
            "excess_sharpe": 1.0,
            "sortino": 1.0,
            "calmar": 1.0,
            "max_drawdown": -0.1,
            "concentration": {
                "symbol": {"top1_share": 0.1, "top5_share": 0.5, "hhi": 0.1},
                "industry": {"top1_share": 0.2, "hhi": 0.2},
            },
        }

    monkeypatch.setattr(runner.base, "risk_profile", profile)
    monkeypatch.setattr(runner, "_r651", lambda: type("Relative", (), {
        "_relative_to_baseline": staticmethod(lambda candidate, baseline: {
            "annualized_return": candidate["annualized_return"] - baseline["annualized_return"],
            "annualized_excess": candidate["annualized_excess"] - baseline["annualized_excess"],
            "excess_sharpe": candidate["excess_sharpe"] - baseline["excess_sharpe"],
        })
    }))
    all_runs = {}
    for variant in runner.VARIANT_ORDER:
        for window, costs in runner._OUTER_COSTS.items():
            for cost in costs:
                all_runs[f"{variant}|{window}|{cost}"] = {"return": 0.1 if variant == runner.BASE_VARIANT else 0.12}
        for fold in runner.FOLDS:
            all_runs[f"{variant}|{fold['id']}|2x"] = {"return": 0.1}
    performance = runner.performance_analysis(all_runs, {}, {})
    assert set(performance["profiles"]) == set(runner.VARIANT_ORDER)
    assert performance["full_2x_ranking"][0]["variant"] == runner.NEW_VARIANTS[0]
    score_diagnostics = {"full_window": {variant: {
        "score_coverage": 1.0,
        "candidate_coverage": 1.0,
        "mean_effective_candidate_count": 200.0,
        "mean_effective_candidate_weight": 0.05,
        "mean_base_weight": 0.95,
    } for variant in runner.VARIANT_ORDER}}
    selection = runner._train_only_selection([
        _point(variant, mean_excess=0.02, order=index)
        for index, variant in enumerate(runner.NEW_VARIANTS)
    ])
    validation = {"validation_confirmed": False}
    rows = runner.dispositions(selection, validation, performance, score_diagnostics)
    assert {row["variant"] for row in rows} == set(runner.VARIANT_ORDER)
    assert len(rows) == 3


def test_r668_declaration_attempt_and_source_have_no_r664_identity() -> None:
    declaration = runner.standard_validation_declaration()
    assert "R664" not in str(declaration)
    assert "R668" in str(declaration)
    error = RuntimeError("test failure")
    payload = runner._attempt_payload(
        error,
        preregistration_sha256="a" * 64,
        runner_sha256="b" * 64,
        run_plan_sha256="c" * 64,
        observed_manifests=[],
        created_at="2026-12-11T00:00:00+08:00",
    )
    assert payload["research_id"] == "R668"
    assert payload["attempted_preregistration"] == runner.RESEARCH_PREREGISTRATION
    assert payload["impact"]["new_formal_runs"] == 0
    assert payload["impact"]["statistics_computed"] is False
    assert "R664" not in str(payload)


def test_r668_base_sample_uses_r668_prepared_binding(monkeypatch: pytest.MonkeyPatch) -> None:
    source = {
        "phase": "outer", "window": "validation", "cost": "2x", "run_id": "a" * 12,
        "manifest_path": "backtest_runs/source.json", "manifest_sha256": "b" * 64,
    }
    binding = {
        "source_binding": {"public_runs": {"p10_c3|validation|2x": source}},
        "prepared_by_window": {"validation": "R668 prepared"},
        "candidate_panel": "R668 candidate panel",
        "service": SimpleNamespace(run=lambda *args, **kwargs: SimpleNamespace(error=None, trades=[], stats={}, equity_curve=[])),
        "p5": SimpleNamespace(_select_stats=lambda stats: stats),
    }
    monkeypatch.setattr(runner, "_load_prepared", lambda root: binding)
    monkeypatch.setattr(runner.base, "sample_only", lambda *args, **kwargs: pytest.fail("must not use R664 sample"))

    def build_config(actual_binding: Any, prepared: Any, **kwargs: Any) -> Any:
        assert actual_binding is binding
        assert prepared == "R668 prepared"
        return SimpleNamespace(hs300=True)

    monkeypatch.setattr(runner, "_r659a", lambda: SimpleNamespace(_build_replay_config=build_config))
    monkeypatch.setattr(runner, "_typed_config_checks", lambda config, **kwargs: {
        "prepared_signature": True, "hs300_false": config.hs300 is False,
    })
    r630 = SimpleNamespace(_run_metrics=lambda *args: {"comparison": {"curve_sha256": "c" * 64}})
    r554 = SimpleNamespace(_load_hs300_returns=lambda service: {}, _load_equal_weight_returns=lambda panel: {})
    monkeypatch.setattr(runner, "_r644", lambda: SimpleNamespace(_r554=lambda: r554, _r630=lambda: r630))
    monkeypatch.setattr(runner.base, "_validate_base_sample_result", lambda **kwargs: {
        "status": "pass", "formal_evidence_saved": False, "manifest_created": False,
    })
    observed = []
    result = runner.sample_only(observed_manifests=observed)
    assert result["research_id"] == "R668"
    assert result["sample_key"] == "p10_c3|validation|2x"
    assert observed[0]["kind"] == "base_sample_source"


def test_r668_replay_and_formal_recording_do_not_delegate_to_r664(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runner.base, "replay_reused_curves", lambda *args: pytest.fail("must not use R664 replay"))
    monkeypatch.setattr(runner, "_replay_base", lambda binding: {})
    with pytest.raises(RuntimeError, match="base replay grid"):
        runner.replay_reused_curves({})

    monkeypatch.setattr(runner.base, "_record_formal_run", lambda *args, **kwargs: pytest.fail("must not use R664 manifest gate"))
    spec = next(row for row in runner.variant_specs() if row["variant"] == runner.NEW_VARIANTS[0])
    calls = []
    monkeypatch.setattr(runner, "_run_window", lambda **kwargs: {"curve": [], "stats": {}, "trade_count": 0})
    monkeypatch.setattr(runner, "_record_formal_run", lambda *args, **kwargs: calls.append((args, kwargs)) or {})
    monkeypatch.setattr(runner, "run_plan", lambda: {"new_runs": [{"phase": "outer", "variant": spec["variant"], "window": "validation", "cost": "2x"}]})
    binding = {
        "service": object(),
        "candidate_panel": "R668 candidate panel",
        "runtime_fixed": "R668 runtime",
        "prepared_by_window": {"validation": "R668 prepared"},
    }
    r554 = SimpleNamespace(_load_hs300_returns=lambda service: {}, _load_equal_weight_returns=lambda panel: {})
    monkeypatch.setattr(runner, "_r644", lambda: SimpleNamespace(_r554=lambda: r554))
    with pytest.raises(RuntimeError, match="count changed"):
        runner.run_new_formal_runs(binding)
    assert calls and calls[0][1]["spec"] == spec


def test_r668_publication_has_its_own_ledger_operation(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = {}

    def publish(*args: Any, **kwargs: Any) -> str:
        captured.update(kwargs)
        return "published"

    monkeypatch.setattr(runner, "publish_research_artifacts", publish)
    assert runner._publish_with_retry(
        data_dir=ROOT / "data",
        preregistration_path=ROOT / runner.RESEARCH_PREREGISTRATION,
        result=object(),
        markdown="R668",
        attachments=[("parameter_path.png", b"PNG")],
    ) == "published"
    assert captured["operation"] == "r668_revenue_growth_increment_published"


def test_r668_static_asset_classification_is_explicit() -> None:
    from audit_research_research_assets import runner_row

    row = runner_row(PATH)
    assert row["status"] == "diagnostic_custom_simulation"
    assert row["research_type"] == "diagnostic_simulation"
    assert row["formal_evidence"] is True


def test_current_runtime_bytes_must_match_frozen_binding(monkeypatch: pytest.MonkeyPatch) -> None:
    binding = runner._load_prepared()["source_binding"]["runtime_code_binding"]
    checked = runner.verify_current_runtime_code(binding)
    assert checked["exact_match"] is True
    observed = runner.runtime_version()
    changed = {**observed, "code_files": {**observed["code_files"], "backtest/engine.py": "0" * 64}}
    monkeypatch.setattr(runner, "runtime_version", lambda: changed)
    with pytest.raises(RuntimeError, match="runtime code differs"):
        runner.verify_current_runtime_code(binding)


def test_manifest_execution_gate_rejects_wrong_hs300_window_cost_and_scoring() -> None:
    variant = runner.NEW_VARIANTS[0]
    spec = next(row for row in runner.variant_specs() if row["variant"] == variant)
    config = {
        "start": str(runner.ALL_WINDOWS["validation"]["start"]),
        "end": str(runner.ALL_WINDOWS["validation"]["end"]),
        "max_positions": 10, "matching": "open_t+1", "entry_fill": "open_t+1", "exit_fill": "open_t+1",
        "max_exposure_pct": 1.0, "position_sizing": "equal", "position_policy": None,
        "position_policy_params": None, "hs300": False,
        **runner._COST_PROFILES["2x"],
        "params": {"max_industry_positions": 3, "top_rank": 20,
                   "scoring": {spec["score_field"]: 1.0}, "directions": {spec["score_field"]: "high"}},
        "overrides": {"max_hold_days": 60, "stop_loss": -0.12, "trailing_stop": None},
    }
    assert runner._manifest_execution_gate({"config": config}, variant=variant, window="validation", cost="2x", label="valid")
    mutations = (
        ("hs300", True), ("start", "2024-01-01"), ("commission_pct", 1.0),
        ("params", {**config["params"], "scoring": {"wrong_score": 1.0}}),
    )
    for key, value in mutations:
        with pytest.raises(RuntimeError, match="execution manifest gate failed"):
            runner._manifest_execution_gate({"config": {**config, key: value}}, variant=variant, window="validation", cost="2x", label="invalid")


def test_formal_chain_source_is_explicit_and_manifest_bound() -> None:
    source = Path(runner.__file__).read_text(encoding="utf-8")
    assert "run_with_evidence(" in source
    assert "require_formal_evidence(" in source
    assert "manifest_sha256" in source
    assert "run_id" in source
    assert "_typed_config_checks(" in source
    assert '"hs300_false": config.get("hs300") is False' in source


def test_factor_set_v8_and_watch_head_contract() -> None:
    binding = runner.verify_factor_set_v8(ROOT)
    assert binding["file_sha256"] == runner.V8_FILE_SHA256
    assert binding["parent_version"] == 4
    assert binding["version"] == 8
    assert binding["watch_head_version"] == 4
    assert binding["active_version"] is None
    assert binding["member"]["direction"] == "low"
    assert binding["member"]["membership_status"] == "watch"
    assert binding["member"]["research_only"] is True
    assert binding["scope"]["r668_candidate_weight"] == "0.05"


def test_output_policy_never_enables_active_or_orders() -> None:
    policy = runner.output_policy()
    assert policy == {
        "active_version": None,
        "orders_generated": False,
        "paper_target_generated": False,
        "production_enabled": False,
    }


def test_score_diagnostics_use_r668_variants_not_score_field_names() -> None:
    n = 30
    dates = [date(2022, 6, 1), date(2023, 6, 1), date(2024, 6, 1), date(2025, 6, 2), date(2025, 10, 15)]
    frame = pl.DataFrame({
        "date": [day for day in dates for _ in range(n)],
        "symbol": [f"S{i:03d}" for _ in dates for i in range(n)],
        "core_score": [float(i) for _ in dates for i in range(n)],
        runner.FACTOR_ID: [float(i) for _ in dates for i in range(n)],
        "_core_numerator": [1.0] * (n * len(dates)),
        "_core_denominator": [1.0] * (n * len(dates)),
        "_r657_rank_ep_raw": [0.5] * (n * len(dates)),
        "_r657_rank_cash_quality_residual": [0.5] * (n * len(dates)),
        runner.SCORE_FIELDS[runner.BASE_VARIANT]: [2.0] * (n * len(dates)),
    })
    # Keep this unit focused on diagnostics; base reconstruction is tested by the real panel check.
    diagnostics = runner._score_diagnostics(
        runner.candidate_rank_frame(frame)
        .pipe(lambda value: runner.residualize_candidate_rank(value)[0])
        .with_columns([
            pl.lit(1.0).alias(runner.base.BASE_NUMERATOR_FIELD),
            pl.lit(1.0).alias(runner.base.BASE_DENOMINATOR_FIELD),
            *[pl.lit(2.0).alias(runner.SCORE_FIELDS[variant]) for variant in runner.VARIANT_ORDER],
        ])
    )
    assert set(diagnostics["full_window"]) == set(runner.VARIANT_ORDER)
    assert diagnostics["candidate_coverage_full"]["revenue_growth"] == {"raw": 1.0, "residual": 1.0}
