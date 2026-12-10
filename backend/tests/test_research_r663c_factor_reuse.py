from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import math
from pathlib import Path
from typing import Any

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r663c_factor_reuse.py"


def _runner() -> Any:
    assert RUNNER.is_file(), f"missing R663C runner: {RUNNER}"
    spec = importlib.util.spec_from_file_location(
        "research_r663c_factor_reuse_test", RUNNER
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _point(
    variant: str,
    deltas: tuple[float, float, float],
    min_sharpe: float | None,
    compounded_incremental: float,
    order: int,
) -> dict[str, Any]:
    return {
        "parameter": variant,
        "variant": variant,
        "slot": variant,
        "order": order,
        "fold_incremental_excess_annual": {
            "f1": deltas[0],
            "f2": deltas[1],
            "f3": deltas[2],
        },
        "min_incremental_sharpe": min_sharpe,
        "mean_incremental_sharpe": min_sharpe,
        "total_incremental_return": compounded_incremental,
        "compounded_incremental_return": compounded_incremental,
        "worst_fold_max_drawdown": -0.1,
    }


def test_r663_identity_plan_and_candidate_contract() -> None:
    module = _runner()
    assert module.RESEARCH_ID == "R663C"
    assert module.RESEARCH_TYPE == "diagnostic_simulation"
    assert module.RUNNER == "scripts/research_r663c_factor_reuse.py"
    assert module.RESEARCH_PREREGISTRATION == (
        "data/factor_research/research/r663c_factor_reuse_preregistration.json"
    )
    assert module.FACTOR_SET_ID == "research_ep_gated_v1"
    assert module.FACTOR_SET_VERSION == 6
    assert module.FACTOR_SET_PARENT_VERSION == 4

    expected_variants = {
        module.BASE_VARIANT: 12,
        "volume_raw_w0p05": 12,
        "volume_residual_w0p05": 12,
        "beta_asymmetry_raw_w0p05": 12,
        "beta_asymmetry_residual_w0p05": 12,
        "holder_events_raw_w0p05": 12,
        "holder_events_residual_w0p05": 12,
        "blend_raw_w0p10": 12,
    }
    assert module.run_plan()["counts"] == {
        "new": 84,
        "reuse": 12,
        "total": 96,
        "per_variant": expected_variants,
    }
    assert {
        key: spec["direction"] for key, spec in module.CANDIDATES.items()
    } == {"volume": "low", "beta_asymmetry": "low", "holder_events": "low"}
    assert all(float(spec["weight"]) == 0.05 for spec in module.CANDIDATES.values())
    assert module.CANDIDATE_WEIGHT == 0.05
    assert module.BLEND_CANDIDATE_WEIGHT == 0.10
    assert module.CANDIDATES["holder_events"]["zero_ratio_full"] == pytest.approx(
        0.857595
    )
    assert (
        module.CANDIDATES["holder_events"]["zero_policy"]
        == "preserve_source_zero_no_extra_fill"
    )
    assert len(set(module.SCORE_FIELDS.values())) == 8
    assert module.SCORE_FIELDS[module.BASE_VARIANT] == "r657_k7_cq_w0p25_source_score"
    assert module.output_policy() == {
        "active_version": None,
        "orders_generated": False,
        "paper_target_generated": False,
        "production_enabled": False,
    }
    assert any(
        "R662R5" in item and "历史负知识" in item for item in module.known_limits()
    )


def test_r663_prior_negative_registry_excludes_r662_axes_and_blend() -> None:
    module = _runner()
    registry = {row["axis"]: row for row in module.PRIOR_NEGATIVE_EXCLUSIONS}
    assert set(registry) == {
        "margin_change",
        "industry_momentum",
        "inventory_efficiency",
        "available_candidate_blend",
        "short_term_risk_reversal",
        "merton_dd",
        "low_amount",
    }
    assert registry["margin_change"]["factor_ids"] == [
        "ext_alt_hs300_margin_chg_1m_low"
    ]
    assert registry["industry_momentum"]["factor_ids"] == [
        "ext_alt_hs300_industry_mom_20d"
    ]
    assert registry["inventory_efficiency"]["factor_ids"] == [
        "inventory_growth_minus_cogs_growth"
    ]
    assert registry["available_candidate_blend"]["variants"] == ["blend_raw_w0p10"]
    assert registry["margin_change"]["source_result_sha256"] == (
        "5deb3391190203df57fa8158e04b22ad1aac9ec8639c829ccb9094d2a05ebee3"
    )


def test_r663_selection_is_train_only_and_validation_is_confirm_only() -> None:
    module = _runner()
    design = module.scientific_design()
    selection = design["selection_protocol"]
    validation = design["validation_policy"]
    assert selection["selection_scope"] == "train_only"
    assert selection["selection_windows"] == ["f1", "f2", "f3"]
    assert selection["validation_used_for_selection"] is False
    assert selection["recent_used_for_selection"] is False
    assert selection["base_role"] == "reference_control_not_selection_candidate"
    assert selection["comparison"] == "new_variant_minus_base"
    assert selection["no_winner_reason"] == (
        "all_frontier_points_nonpositive_incremental_return_or_min_sharpe"
    )
    assert validation["reselect_on_validation"] is False
    assert validation["recent_used_for_selection"] is False
    assert validation["status_when_no_winner"] == "not_run"
    assert validation["not_run_as_confirmation_when_no_winner"] is True
    assert validation["grid_role_when_no_winner"] == "diagnostic_disclosure"
    assert design["coverage_policy"]["no_zero_fill"] is True
    assert design["coverage_policy"]["source_zero_policy"] == (
        "preserve_source_zero_no_extra_fill"
    )


def test_all_negative_frontier_has_no_winner() -> None:
    module = _runner()
    selection = module._select_incremental_three_fold(
        [_point("negative", (-0.04, -0.02, -0.01), -0.3, -0.069, 1)]
    )
    assert selection["selected_variant"] is None
    assert selection["selected_parameter"] is None
    assert selection["selected_point"] is None
    assert selection["no_winner_reason"] == (
        "all_frontier_points_nonpositive_incremental_return_or_min_sharpe"
    )
    assert selection["validation_confirmation"] == {
        "selected_variant": None,
        "validation_confirmed": False,
        "not_run_as_confirmation": True,
        "status": "not_run",
        "reselect_performed": False,
    }


def test_one_bad_point_does_not_exclude_positive_frontier_peer() -> None:
    module = _runner()
    bad = _point("bad", (0.04, -0.02, 0.04), -0.1, 0.059, 1)
    positive = _point("positive", (0.03, 0.03, -0.02), 0.2, 0.039, 2)
    selection = module._select_incremental_three_fold([bad, positive])
    assert set(selection["return_pareto_frontier"]) == {"bad", "positive"}
    assert selection["selected_variant"] == "positive"
    assert selection["selected_point"]["variant"] == "positive"


def test_direction_low_flips_rank_and_preserves_source_zero() -> None:
    module = _runner()
    values: list[float | None] = [0.0, *[float(i) for i in range(1, 33)], None]
    values.append(float("nan"))
    frame = pl.DataFrame(
        {
            "date": [ROOT.name] * len(values),
            "symbol": [f"S{i:03d}" for i in range(len(values))],
            "vol_trend_5_60": values,
        }
    )
    out = module._directional_candidate_rank_frame(frame, "volume")
    ranks = out[module.RANK_FIELDS["volume"]["raw"]].to_list()
    assert ranks[0] == pytest.approx(1.0)
    assert ranks[1] > ranks[32]
    assert ranks[33] is None
    assert ranks[34] is None


def test_available_blend_skips_nulls_but_keeps_source_zero() -> None:
    module = _runner()
    frame = pl.DataFrame(
        {
            "a": [0.0, None, 0.4],
            "b": [None, None, 0.2],
            "c": [0.5, None, float("nan")],
        }
    )
    out = frame.with_columns(
        module._available_blend_expr(["a", "b", "c"]).alias("blend")
    )
    assert out["blend"].to_list()[:2] == pytest.approx([0.25, None], nan_ok=True)
    assert out["blend"][2] == pytest.approx(0.3)


def test_composite_score_skips_missing_or_nan_without_zero_fill() -> None:
    module = _runner()
    frame = pl.DataFrame(
        {
            "numerator": [10.0, 10.0, 10.0],
            "denominator": [2.0, 2.0, 2.0],
            "rank": [0.5, None, float("nan")],
        }
    )
    out = frame.with_columns(
        module._composite_score_expr(
            numerator=pl.col("numerator"),
            denominator=pl.col("denominator"),
            candidate_rank=pl.col("rank"),
            candidate_weight=0.10,
        ).alias("score")
    )
    assert out["score"][0] == pytest.approx((10.0 + 0.05) / 2.10 * 100.0)
    assert out["score"][1] == pytest.approx(500.0)
    assert out["score"][2] == pytest.approx(500.0)


def test_candidate_binding_rejects_duplicate_prior_axis() -> None:
    module = _runner()
    duplicate_prior_axis = {
        "candidates": [
            {
                "candidate_key": "duplicate",
                "factor_id": "custom_new_field",
                "axis": "margin_change",
                "direction": "low",
            }
        ]
    }
    with pytest.raises(RuntimeError, match="novel"):
        module.validate_candidate_binding(duplicate_prior_axis)


def test_candidate_binding_rejects_raw_residual_axis_duplication() -> None:
    module = _runner()
    binding = {
        "candidates": [
            {
                "candidate_key": "volume_raw",
                "factor_id": "vol_trend_5_60",
                "axis": "volume_trend",
                "direction": "low",
                "mode": "raw",
            },
            {
                "candidate_key": "volume_residual",
                "factor_id": "vol_trend_5_60",
                "axis": "volume_trend",
                "direction": "low",
                "mode": "residual",
            },
        ]
    }
    with pytest.raises(RuntimeError, match="unique"):
        module.validate_candidate_binding(binding)


def test_r663_candidate_binding_matches_r661a_and_factor_set_v6(
    use_portable_v8_config,
) -> None:
    module = _runner()
    use_portable_v8_config(module._r661a())
    binding = module._candidate_binding(ROOT)
    assert binding["candidate_count"] == 3
    assert binding["validation_used_for_selection"] is False
    assert binding["recent_used_for_selection"] is False
    rows = {row["candidate_key"]: row for row in binding["candidates"]}
    assert rows["volume"]["r661a_disposition"] == "weak_diagnostic"
    assert rows["beta_asymmetry"]["r661a_disposition"] == "weak_diagnostic"
    assert rows["holder_events"]["r661a_disposition"] == "weak_diagnostic"
    assert all(row["direction"] == "low" for row in rows.values())
    assert all(row["factor_set_nominal_weight"] == 0.05 for row in rows.values())
    assert all(row["factor_set_member_fingerprint"] for row in rows.values())
    assert rows["volume"]["manifest_definition_fingerprint"] != rows["volume"][
        "resolver_definition_fingerprint"
    ]
    assert binding["factor_set_parent_version"] == 4


def test_r663_factor_set_v6_branches_from_v4_without_mutating_frozen_versions() -> None:
    from app.factor_research.sets import FactorSetStore

    data = ROOT / "data"
    store = FactorSetStore(data)
    v4 = store.load_version("research_ep_gated_v1", 4)
    v5 = store.load_version("research_ep_gated_v1", 5)
    v6 = store.load_version("research_ep_gated_v1", 6)
    assert v4.content_sha256 == (
        "sha256:217d942e8f646bc527451fa541a5aea1b8ca0b18c0a5d8cf0477b1642e6707f1"
    )
    assert v5.content_sha256 == (
        "sha256:91f4ce2561f181a76955144bc166249718f925558560e3f46ed0722371f2aab7"
    )
    assert v6.parent_version == 4
    assert v6.scope["research_only"] == "true"
    assert v6.scope["r663_missing_policy"] == "no_zero_fill"
    assert v6.scope["r663_candidate_weight_single"] == "0.05"
    assert v6.scope["r663_candidate_weight_blend_total"] == "0.10"
    assert v6.members[:2] == v4.members
    expected = {
        "vol_trend_5_60": "low",
        "ext_alt_hs300_beta_asymmetry_120d": "low",
        "ext_alt_hs300_holder_net_buy_count_90d": "low",
    }
    members = {item.factor_id: item for item in v6.members}
    for factor_id, direction in expected.items():
        member = members[factor_id]
        assert member.direction == direction
        assert member.weight == 0.05
        assert member.membership_status == "watch"
        assert member.research_only is True
        assert member.definition_fingerprint == store.resolver.resolve(
            factor_id
        ).definition_fingerprint
    head = store.head("research_ep_gated_v1")
    assert head is not None
    assert head.active_version is None
    assert head.watch_version == 4
    sidecar = (
        data
        / "factor_research"
        / "sets"
        / "research_ep_gated_v1"
        / "versions"
        / "v0006.json.sha256"
    )
    assert sidecar.is_file()
    assert sidecar.read_text(encoding="ascii").split()[0] == hashlib.sha256(
        sidecar.with_name("v0006.json").read_bytes()
    ).hexdigest()


def test_r663_prepared_matrix_is_unchanged_and_preregistration_is_binding_complete(
    use_portable_v8_config,
) -> None:
    module = _runner()
    use_portable_v8_config(module._r661a())
    loaded = module._load_prepared(ROOT)
    assert set(loaded["prepared_by_window"]) == set(module.ALL_WINDOWS)
    assert math.isfinite(loaded["materialization"]["base_score_reconstruction_max_abs_diff"])
    assert loaded["materialization"]["base_score_reconstruction_max_abs_diff"] <= 1e-9
    assert len(loaded["score_fingerprint"]) == 64
    assert set(loaded["candidate_coverage"]) == set(module.CANDIDATES)
    payload = module._preregistration_payload(ROOT)
    windows = payload["parameters"]["prepared_matrix_binding"]["windows"]
    assert set(windows) == set(module.ALL_WINDOWS)
    for window in module.ALL_WINDOWS:
        assert windows[window]["symbols"] == loaded["prepared_matrix"][window]["symbols"]
        assert windows[window]["dates"] == loaded["prepared_matrix"][window]["dates"]
        assert windows[window]["rows"] == loaded["prepared_matrix"][window]["rows"]
        assert windows[window]["close_sha256"] == loaded["prepared_matrix"][window][
            "close_sha256"
        ]
    assert payload["parameters"]["candidate_factor_binding"] == loaded[
        "candidate_binding"
    ]
    comparison = payload["parameters"]["input_hash_comparison"]
    assert (
        payload["input_hashes"]["r659a_input_current_members_sha256"]
        != payload["input_hashes"]["r661a_input_current_members_sha256"]
    )
    assert comparison["current_members"]["equal"] is False
    assert comparison["current_members"]["disclosed"] is True
    assert comparison["kline_daily_enriched_through_2026_11_05"]["equal"] is True
    assert payload["parameters"]["selection_protocol"]["no_winner_reason"] == (
        "all_frontier_points_nonpositive_incremental_return_or_min_sharpe"
    )
    assert payload["gates"]["validation_policy"]["status_when_no_winner"] == "not_run"


def test_r663_standard_validation_is_fixed_frozen() -> None:
    module = _runner()
    declaration = module.standard_validation_declaration()
    assert declaration["suite_version"] == "v1"
    assert declaration["gbm"]["required"] is False
    assert declaration["parameter_mc"]["status"] == "fixed_frozen"
    assert declaration["parameter_mc"]["reason"]
    receipt = module.build_standard_validation_receipt(
        declaration["gbm"],
        {
            "status": "fixed_frozen",
            "reason": declaration["parameter_mc"]["reason"],
        },
        artifacts=[],
    )
    checked = module.check_standard_validation_constraints(
        receipt, research_type=module.RESEARCH_TYPE
    )
    assert checked["pass"] is True


def _synthetic_runs(module: Any) -> dict[str, dict[str, Any]]:
    """Test-only typed runs for null-path propagation; never published as evidence."""
    runs: dict[str, dict[str, Any]] = {}
    for variant_order, variant in enumerate(module.VARIANT_ORDER):
        for window, costs in module._OUTER_COSTS.items():
            for cost in costs:
                runs[f"{variant}|{window}|{cost}"] = {
                    "variant": variant,
                    "window": window,
                    "cost": cost,
                    "curve": [1.0, 1.0 + 0.001 * (variant_order + 1), 1.01],
                    "stats": {
                        "annual_return": 0.10 + 0.001 * variant_order,
                        "total_return": 0.20 + 0.001 * variant_order,
                        "max_drawdown": -0.10,
                    },
                    "metrics": {
                        "excess_hs300_annual": 0.02 + 0.001 * variant_order,
                        "excess_sharpe": (
                            None
                            if window == "recent" and cost == "3x"
                            else 0.5 + 0.01 * variant_order
                        ),
                        "comparison": {"hs300_return": 0.05},
                    },
                    "trade_count": 20,
                    "run_id": f"{variant_order:02d}{window[:2]:0<2}"[:12].ljust(12, "0"),
                    "manifest_path": f"backtest_runs/{variant}_{window}_{cost}.json",
                    "manifest_sha256": "a" * 64,
                }
        for fold in module.FOLDS:
            runs[f"{variant}|{fold['id']}|2x"] = {
                "variant": variant,
                "window": fold["id"],
                "cost": "2x",
                "curve": [1.0, 1.002, 1.01],
                "stats": {
                    "annual_return": 0.10 + 0.001 * variant_order,
                    "total_return": 0.08,
                    "max_drawdown": -0.08,
                },
                "metrics": {
                    "excess_hs300_annual": 0.02 + 0.001 * variant_order,
                    "excess_sharpe": 0.6,
                    "comparison": {"hs300_return": 0.02},
                },
                "trade_count": 10,
                "run_id": f"{variant_order:02d}{fold['id']}"[:12].ljust(12, "a"),
                "manifest_path": f"backtest_runs/{variant}_{fold['id']}_2x.json",
                "manifest_sha256": "b" * 64,
            }
    return runs


def _synthetic_performance(module: Any) -> dict[str, Any]:
    """Test-only profile fixture for disposition/report rendering paths."""
    profiles: dict[str, Any] = {}
    relative_to_base: dict[str, Any] = {}
    cost_stress: dict[str, Any] = {}
    for order, variant in enumerate(module.VARIANT_ORDER):
        profiles[variant] = {}
        for window, (start, end) in module.OUTER_WINDOWS.items():
            del start, end
            profiles[variant][window] = {}
            for cost in module._OUTER_COSTS[window]:
                profiles[variant][window][cost] = {
                    "annualized_return": 0.10 + order * 0.001,
                    "annualized_excess": 0.02 + order * 0.001,
                    "sharpe": 0.8,
                    "excess_sharpe": 0.3 + order * 0.01,
                    "max_drawdown": -0.1,
                    "worst_drawdown_episode": {
                        "trading_days_to_recovery": 10,
                    },
                    "concentration": {
                        "symbol": {"top1_share": 0.05, "top5_share": 0.2, "hhi": 0.02},
                        "industry": {"top1_share": 0.2, "top5_share": 0.6, "hhi": 0.1},
                    },
                }
        relative_to_base[variant] = {
            window: {
                cost: {
                    "annualized_return": 0.001 * order,
                    "annualized_excess": 0.001 * order,
                    "excess_sharpe": 0.01 * order,
                }
                for cost in module._OUTER_COSTS[window]
            }
            for window in module.OUTER_WINDOWS
        }
        cost_stress[variant] = {
            cost: {
                "annualized_return": 0.1 - 0.001 * i,
                "annualized_excess": 0.01 - 0.0005 * i,
                "excess_sharpe": 0.3,
                "sharpe": 0.8,
                "max_drawdown": -0.1,
                "total_return": 0.2,
                "cumulative_excess": 0.02,
                "delta_annualized_return_vs_2x": -0.001 * i,
                "delta_annualized_excess_vs_2x": -0.0005 * i,
                "delta_max_drawdown_vs_2x": 0.0,
            }
            for i, cost in enumerate(module._OUTER_COSTS["full"])
        }
    return {
        "profiles": profiles,
        "relative_to_base": relative_to_base,
        "cost_stress": cost_stress,
    }


def _synthetic_score_diagnostics(module: Any) -> dict[str, Any]:
    return {
        "full_window": {
            variant: {
                "score_coverage": 1.0,
                "candidate_coverage": 1.0,
                "mean_effective_candidate_count": 1.0,
                "mean_effective_candidate_weight": 0.05,
                "mean_base_weight": 2.0,
            }
            for variant in module.VARIANT_ORDER
        }
    }


def test_no_winner_validation_confirmation_is_explicitly_not_run() -> None:
    module = _runner()
    selection = module._select_incremental_three_fold(
        [_point("negative", (-0.04, -0.02, -0.01), -0.3, -0.069, 1)]
    )
    confirmation = module.validation_confirmation(selection, {})
    assert confirmation == {
        "selected_variant": None,
        "validation_confirmed": False,
        "not_run_as_confirmation": True,
        "status": "not_run",
        "reselect_performed": False,
    }


def test_no_winner_standard_validation_does_not_bootstrap_a_variant(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Exercise null propagation with an in-memory fixture, not research evidence."""
    module = _runner()

    def unexpected_bootstrap(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("no-winner run must not bootstrap a selected variant")

    monkeypatch.setattr(module, "bootstrap_equity_curve", unexpected_bootstrap)
    runs = _synthetic_runs(module)
    selection = module._select_incremental_three_fold(
        [_point("negative", (-0.04, -0.02, -0.01), -0.3, -0.069, 1)]
    )
    validation = module.validation_confirmation(selection, runs)
    receipt = module.standard_validation_analysis(runs, selection, validation)
    parameter_mc = receipt["parameter_mc"]
    assert parameter_mc["selected"] is None
    assert parameter_mc["bootstrap"] == {
        "status": "not_run_as_confirmation",
        "selected_variant": None,
        "reason": "no_train_eligible_frontier_point",
    }
    assert [row["parameter"] for row in parameter_mc["grid"]] == list(
        module.VARIANT_ORDER
    )
    assert all(row["validation"] is not None for row in parameter_mc["grid"])
    assert all(row["validation_3x"] is not None for row in parameter_mc["grid"])
    assert all(row["recent"] is not None for row in parameter_mc["grid"])
    for row in parameter_mc["grid"]:
        assert row["recent_3x"]["metrics"]["excess_sharpe"] is None
        assert row["recent_3x"]["unknown_reasons"] == {
            "metrics.excess_sharpe": "missing_or_nonfinite"
        }
        assert row["recent_3x"]["metrics"]["excess_hs300_annual"] is not None
    assert parameter_mc["constraints"]["validation_confirmation_status"] == "not_run"
    assert parameter_mc["constraints"]["not_run_as_confirmation"] is True


def test_no_winner_dispositions_preserve_every_variant() -> None:
    module = _runner()
    selection = module._select_incremental_three_fold(
        [_point("negative", (-0.04, -0.02, -0.01), -0.3, -0.069, 1)]
    )
    validation = module.validation_confirmation(selection, {})
    rows = module.dispositions(
        selection,
        validation,
        _synthetic_performance(module),
        _synthetic_score_diagnostics(module),
    )
    assert [row["variant"] for row in rows] == list(module.VARIANT_ORDER)
    assert all(row["selected"] is False for row in rows)
    assert all(row["validation_confirmed"] is None for row in rows)
    assert rows[0]["status"] == "reference_control"
    assert all(row["deleted"] is False for row in rows)
    assert all(row["hard_gate"] is False for row in rows)


def test_no_winner_report_and_selection_gate_are_explicit() -> None:
    module = _runner()
    selection = module._select_incremental_three_fold(
        [_point("negative", (-0.04, -0.02, -0.01), -0.3, -0.069, 1)]
    )
    validation = module.validation_confirmation(selection, {})
    performance = _synthetic_performance(module)
    dispositions = module.dispositions(
        selection, validation, performance, _synthetic_score_diagnostics(module)
    )
    gate = module.selection_gate(selection, validation)
    assert gate["selected_variant"] is None
    assert gate["no_winner"] is True
    assert gate["no_winner_reason"] == (
        "all_frontier_points_nonpositive_incremental_return_or_min_sharpe"
    )
    assert gate["validation_confirmation_status"] == "not_run"
    assert gate["not_run_as_confirmation"] is True
    assert gate["all_variants_preserved"] is True

    payload = {
        "research_id": "R663",
        "generated_at": "2026-12-11T00:00:00+08:00",
        "metrics": {
            "selection": selection,
            "validation_confirmation": validation,
            "risk_return": performance,
            "dispositions": dispositions,
            "original_design_run_budget": module.run_plan()["counts"],
            "recovery_run_budget": dict(module.RECOVERY_RUN_BUDGET),
            "candidates": {"candidates": []},
        },
        "known_limits": ["diagnostic only"],
        "negative_knowledge": ["no winner is a valid result"],
    }
    report = module._render_markdown(payload)
    assert "无赢家" in report
    assert "`not_run`" in report
    assert "不是确认" in report


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_selection_rejects_nonfinite_fold_incremental_metric(bad: float) -> None:
    module = _runner()
    point = _point("bad", (0.02, 0.02, 0.02), 0.5, 0.06, 1)
    point["fold_incremental_excess_annual"]["f2"] = bad
    with pytest.raises(RuntimeError, match="non-finite"):
        module._select_incremental_three_fold([point])


@pytest.mark.parametrize(
    "field",
    [
        "min_incremental_sharpe",
        "mean_incremental_sharpe",
        "total_incremental_return",
        "compounded_incremental_return",
        "worst_fold_max_drawdown",
    ],
)
@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_selection_rejects_nonfinite_summary_metric(field: str, bad: float) -> None:
    module = _runner()
    point = _point("bad", (0.02, 0.02, 0.02), 0.5, 0.06, 1)
    point[field] = bad
    with pytest.raises(RuntimeError, match="non-finite"):
        module._select_incremental_three_fold([point])


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
@pytest.mark.parametrize("side", ["selected", "base"])
def test_validation_confirmation_rejects_nonfinite_metrics(
    side: str, bad: float
) -> None:
    module = _runner()
    selected_excess = 0.02 if side == "base" else bad
    base_excess = bad if side == "base" else 0.0
    runs = {
        "positive|validation|2x": {
            "metrics": {"excess_hs300_annual": selected_excess}
        },
        f"{module.BASE_VARIANT}|validation|2x": {
            "metrics": {"excess_hs300_annual": base_excess}
        },
    }
    with pytest.raises(RuntimeError, match="non-finite"):
        module.validation_confirmation(
            {"selected_variant": "positive"}, runs
        )


@pytest.mark.parametrize(
    ("factor_id", "axis"),
    [
        ("cf_short_term_risk_reversal", "renamed_short_risk"),
        ("uf_merton_dd", "merton_distance_to_default"),
        ("uf_merton_dd", "renamed_merton"),
        ("uf_low_amount", "renamed_amount"),
        ("uf_low_amount_20", "renamed_amount_20"),
        ("log_amount", "renamed_log_amount"),
    ],
)
def test_prior_negative_registry_rejects_exact_factor_ids_and_axes(
    factor_id: str, axis: str
) -> None:
    module = _runner()
    binding = {
        "candidates": [
            {
                "candidate_key": "bad",
                "factor_id": factor_id,
                "axis": axis,
                "direction": "low",
            }
        ]
    }
    with pytest.raises(RuntimeError, match="novel"):
        module.validate_candidate_binding(binding)


def test_prior_negative_registry_rejects_tested_variants_and_component_sets() -> None:
    module = _runner()
    module.validate_variant_novelty(module.variant_specs())

    old_single = {
        "variant": "merton_dd_residual_w0p10",
        "kind": "single",
        "component_factor_ids": ["uf_merton_dd"],
    }
    with pytest.raises(RuntimeError, match="novel"):
        module.validate_variant_novelty([old_single])

    old_blend = {
        "variant": "renamed_old_blend",
        "kind": "blend",
        "component_factor_ids": [
            "ext_alt_hs300_margin_chg_1m_low",
            "ext_alt_hs300_industry_mom_20d",
            "inventory_growth_minus_cogs_growth",
        ],
    }
    with pytest.raises(RuntimeError, match="novel"):
        module.validate_variant_novelty([old_blend])

    for variant in ("liq_breadth_low", "merton_qvix_high", "liq_merton_combo"):
        with pytest.raises(RuntimeError, match="novel"):
            module.validate_variant_novelty([{"variant": variant, "kind": "state"}])


def test_prior_negative_registry_verifies_each_source_result_sidecar() -> None:
    module = _runner()
    verified = module._verify_prior_negative_registry(ROOT)
    assert set(verified) == {
        "R652A",
        "R656A",
        "R662R5",
    }
    assert verified["R652A"]["sha256"] == (
        "1d08f9824a6dd51fc7cea25d11424516c80b6a4f8abf3397b85ecba7f717dd65"
    )
    assert verified["R656A"]["sha256"] == (
        "1aa214c80d8b616e02f4d135e2d6f12333955c9c1781ad93dd37d09793540f17"
    )
    assert verified["R662R5"]["sha256"] == (
        "5deb3391190203df57fa8158e04b22ad1aac9ec8639c829ccb9094d2a05ebee3"
    )


def test_r663_manifest_gate_binds_requested_window_and_real_cost_profile() -> None:
    module = _runner()
    source = module._r659a().source_binding(ROOT)
    for cost in ("2x", "3x", "5x"):
        row = source["public_runs"][f"p10_c3|full|{cost}"]
        manifest = json.loads(
            (ROOT / "data" / row["manifest_path"]).read_text(encoding="utf-8")
        )
        manifest["config"]["params"]["directions"][
            module.SCORE_FIELDS[module.BASE_VARIANT]
        ] = "high"
        checks = module._manifest_execution_gate(
            manifest,
            variant=module.BASE_VARIANT,
            window="full",
            cost=cost,
            label=f"test-full-{cost}",
        )
        assert checks["window_start"] is True
        assert checks["window_end"] is True
        assert checks["commission_pct"] is True
        assert checks["slippage_bps"] is True
        assert checks["fees_pct"] is True
        assert checks["stamp_tax_pct"] is True

    row = source["public_runs"]["p10_c3|full|2x"]
    manifest = json.loads(
        (ROOT / "data" / row["manifest_path"]).read_text(encoding="utf-8")
    )
    manifest["config"]["params"]["directions"][
        module.SCORE_FIELDS[module.BASE_VARIANT]
    ] = "high"
    wrong = copy.deepcopy(manifest)
    wrong["config"]["start"] = "2023-01-01"
    wrong["config"]["commission_pct"] = 0.001
    with pytest.raises(RuntimeError, match="execution manifest gate failed"):
        module._manifest_execution_gate(
            wrong,
            variant=module.BASE_VARIANT,
            window="full",
            cost="2x",
            label="test-wrong-cost-window",
        )


def test_input_hash_namespacing_keeps_both_current_members_and_rejects_conflict() -> None:
    module = _runner()
    r659a = {
        "current_members": "a" * 64,
        "kline_daily_enriched_through_2026_11_05": "b" * 64,
        "runtime_code_sha256": "c" * 64,
    }
    r661a = {
        "current_members": "d" * 64,
        "kline_daily_enriched_through_2026_11_05": "b" * 64,
        "factor_definitions": "e" * 64,
    }
    merged, comparison = module._merge_bound_input_hashes(r659a, r661a)
    assert merged["current_members"] == "a" * 64
    assert merged["r659a_input_current_members_sha256"] == "a" * 64
    assert merged["r661a_input_current_members_sha256"] == "d" * 64
    assert comparison["current_members"]["equal"] is False
    assert comparison["current_members"]["disclosed"] is True
    assert comparison["kline_daily_enriched_through_2026_11_05"]["equal"] is True
    assert merged["r661a_input_factor_definitions"] == "e" * 64

    conflicting = {
        **r661a,
        "kline_daily_enriched_through_2026_11_05": "f" * 64,
    }
    with pytest.raises(RuntimeError, match="input hash conflict"):
        module._merge_bound_input_hashes(r659a, conflicting)


def test_execution_sequence_requires_preflight_sample_replay_then_formal() -> None:
    module = _runner()
    calls: list[str] = []

    def preflight_fn() -> dict[str, str]:
        calls.append("preflight")
        return {"status": "pass"}

    def sample_fn() -> dict[str, object]:
        calls.append("sample")
        return {"status": "pass", "formal_evidence_saved": False}

    def replay_fn(binding: object) -> dict[str, object]:
        assert binding == "binding"
        calls.append("replay")
        return {"replay": True}

    def formal_fn(binding: object) -> dict[str, object]:
        assert binding == "binding"
        calls.append("formal")
        return {"formal": True}

    result = module._run_execution_sequence(
        "binding",
        preflight_fn=preflight_fn,
        sample_fn=sample_fn,
        replay_fn=replay_fn,
        formal_fn=formal_fn,
    )
    assert calls == ["preflight", "sample", "replay", "formal"]
    assert result == (
        {"status": "pass"},
        {"status": "pass", "formal_evidence_saved": False},
        {"replay": True},
        {"formal": True},
    )


def test_base_sample_is_explicitly_non_evidence_and_requires_exact_checks() -> None:
    module = _runner()
    source = {
        "curve_sha256": "a" * 64,
        "stats": {"total_return": 0.1},
        "trade_count": 12,
    }
    payload = module._validate_base_sample_result(
        source=source,
        metrics={"comparison": {"curve_sha256": "a" * 64}},
        stats={"total_return": 0.1},
        trade_count=12,
        prepared_signature_match=True,
    )
    assert payload["status"] == "pass"
    assert payload["formal_evidence_saved"] is False
    assert payload["result_published"] is False

    with pytest.raises(RuntimeError, match="sample replay mismatch"):
        module._validate_base_sample_result(
            source=source,
            metrics={"comparison": {"curve_sha256": "b" * 64}},
            stats={"total_return": 0.1},
            trade_count=12,
            prepared_signature_match=True,
        )


def test_attempt_payload_binds_runner_run_plan_and_observed_manifests(tmp_path: Path) -> None:
    module = _runner()
    observed = [
        {
            "kind": "new_formal",
            "variant": module.NEW_VARIANTS[0],
            "window": "validation",
            "cost": "2x",
            "manifest_path": "backtest_runs/abc123.json",
            "manifest_sha256": "a" * 64,
            "run_id": "abc123",
        }
    ]
    payload = module._attempt_payload(
        RuntimeError("boom"),
        preregistration_sha256="b" * 64,
        runner_sha256="c" * 64,
        run_plan_sha256="d" * 64,
        observed_manifests=observed,
        created_at="2026-12-11T00:00:00+08:00",
    )
    assert payload["status"] == "attempt_1_failed_before_result_publication"
    assert payload["attempted_preregistration_sha256"] == "b" * 64
    assert payload["attempted_runner_sha256"] == "c" * 64
    assert payload["run_plan_sha256"] == "d" * 64
    assert payload["observed_manifests"] == observed
    assert payload["impact"] == {"result_published": False}

    attempt = tmp_path / "r663c_factor_reuse_attempt.json"
    attempt.write_text("{}\n", encoding="utf-8")
    paths = {
        "result": tmp_path / "result.json",
        "markdown": tmp_path / "result.md",
        "attempt": attempt,
    }
    with pytest.raises(RuntimeError, match="new research id"):
        module._ensure_run_allowed(paths)


def test_result_source_hashes_cover_priors_audits_and_factor_set() -> None:
    module = _runner()
    hashes = module._result_source_hashes(ROOT)
    assert module.R662R5_RESULT_SHA256 in hashes
    assert module.R663_CANDIDATE_AUDIT_SHA256 in hashes
    assert module.R663_PRIOR_NEGATIVE_AUDIT_SHA256 in hashes
    v6 = ROOT / "data/factor_research/sets/research_ep_gated_v1/versions/v0006.json"
    assert hashlib.sha256(v6.read_bytes()).hexdigest() in hashes


def test_sample_only_real_replay_shape_includes_window_bounds() -> None:
    module = _runner()
    payload = module.sample_only(ROOT)
    assert payload["status"] == "pass"
    assert payload["start"] == "2025-01-01"
    assert payload["end"] == "2025-10-13"
    assert payload["formal_evidence_saved"] is False
    assert payload["manifest_created"] is False
    assert payload["result_published"] is False


def test_r663b_reuses_frozen_r663_design_hashes_without_direction_changes() -> None:
    module = _runner()
    frozen_path = ROOT / "data/factor_research/research/r663_factor_reuse_preregistration.json"
    frozen = json.loads(frozen_path.read_text(encoding="utf-8"))
    assert frozen["research_id"] == "R663"
    assert frozen["runner_sha256"] == module.R663_PREDECESSOR_RUNNER_SHA256
    assert hashlib.sha256(frozen_path.read_bytes()).hexdigest() == (
        module.R663_PREDECESSOR_PREREGISTRATION_SHA256
    )

    design = module.scientific_design()
    for key in (
        "candidates",
        "selection_protocol",
        "validation_policy",
        "diagnostic_policy",
        "coverage_policy",
        "run_budget",
        "score",
        "execution",
    ):
        assert design[key] == frozen["parameters"][key]
    assert module.run_plan()["counts"] == frozen["parameters"]["run_budget"]["counts"]
    assert module.score_contract() == frozen["parameters"]["score"]
    assert module.execution_contract() == frozen["parameters"]["execution"]
    assert module.FACTOR_SET_VERSION == 6


def test_predecessor_attempt_does_not_collide_with_preregistration_glob() -> None:
    module = _runner()
    assert module._research_paths(ROOT)["predecessor_attempt"].name == (
        "r663_preflight_attempt1_failure.json"
    )
    assert not Path(module.R663_PREDECESSOR_PREREGISTRATION).stem.removesuffix(
        "_preregistration"
    ).endswith("_preflight")


def test_cost_view_preserves_none_excess_sharpe_without_zero_fill() -> None:
    module = _runner()
    run = {
        "stats": {"annual_return": 0.12, "max_drawdown": -0.08},
        "metrics": {"excess_hs300_annual": 0.04, "excess_sharpe": None},
        "trade_count": 33,
    }
    view = module._cost_view(run, cost="3x")
    assert view["metrics"]["excess_sharpe"] is None
    assert view["metrics"]["excess_hs300_annual"] == pytest.approx(0.04)
    assert view["unknown_reasons"] == {
        "metrics.excess_sharpe": "missing_or_nonfinite"
    }


def test_recovery_binding_requires_84_formal_12_base_and_zero_new_runs() -> None:
    module = _runner()
    recovery = module._load_recovery_binding(ROOT)
    assert module.RECOVERY_RUN_BUDGET["new_formal_run_count"] == 0
    assert module.RECOVERY_RUN_BUDGET["replay_count"] == 96
    assert recovery["observed_entry_count"] == 97
    assert recovery["unique_manifest_count"] == 96
    assert len(recovery["manifest_records"]) == 96
    assert recovery["predecessor_research_id"] == "R663A"
    assert recovery["new_formal_run_count"] == 0


def test_recovery_main_flow_replays_saved_grid_without_new_formal_calls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _runner()
    replayed = {
        f"{row['variant']}|{row['window']}|{row['cost']}": {
            "replay_checks": {"stats_match": True}
        }
        for row in module.run_plan()["runs"]
    }
    calls = []
    monkeypatch.setattr(
        module,
        "run_new_formal_runs",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("recovery must not create formal runs")
        ),
    )
    monkeypatch.setattr(module._r644()._r554(), "_load_hs300_returns", lambda service: {})
    monkeypatch.setattr(
        module._r644()._r554(), "_load_equal_weight_returns", lambda panel: {}
    )
    monkeypatch.setattr(
        module,
        "_replay_saved_manifest",
        lambda binding, record, hs300, equal_weight: (
            calls.append(record["key"]) or replayed[record["key"]]
        ),
    )
    recovery = {"manifest_records": [dict(row, key=key) for row, key in zip(module.run_plan()["runs"], replayed, strict=True)]}
    assert module._replay_recovery_grid({"service": None, "candidate_panel": None}, recovery) is not None
    assert len(calls) == 96
    assert calls == list(replayed)
    assert len(set(calls)) == 96


def _minimal_recovery_record() -> dict[str, Any]:
    return {
        "key": "volume_raw_w0p05|f1|2x",
        "kind": "new_formal",
        "phase": "train_fold",
        "variant": "volume_raw_w0p05",
        "window": "f1",
        "cost": "2x",
        "run_id": "b1b9dcf40e",
        "manifest_path": "backtest_runs/b1b9dcf40e.json",
        "manifest_sha256": "fd90d899c53a38612c9055aa69396e3f7debeab0917c1ff4fd8deb89dfe6d362",
        "formal_evidence": {
            "run_id": "b1b9dcf40e",
            "manifest_path": "backtest_runs/b1b9dcf40e.json",
            "manifest_sha256": "fd90d899c53a38612c9055aa69396e3f7debeab0917c1ff4fd8deb89dfe6d362",
            "persistence": "saved",
            "lookahead": "passed",
            "execution_timing": "passed",
        },
    }


def test_replay_requires_prepared_signature_without_running_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _runner()
    prepared = type("Prepared", (), {"signature": "expected"})()
    binding = {
        "root": ROOT,
        "prepared_by_window": {"f1": prepared},
        "service": type(
            "Service",
            (),
            {"_matrix_prepare_signature": lambda self, config: "changed"},
        )(),
    }
    with pytest.raises(RuntimeError, match="prepared signature mismatch"):
        module._replay_saved_manifest(
            binding, _minimal_recovery_record(), {}, {}
        )


def test_replay_result_error_fails_closed_without_creating_evidence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _runner()
    prepared = type("Prepared", (), {"signature": "signature"})()
    result = type("Result", (), {"error": "engine rejected input"})()
    service = type(
        "Service",
        (),
        {
            "_matrix_prepare_signature": lambda self, config: "signature",
            "run": lambda self, *args, **kwargs: result,
            "run_with_evidence": lambda self, *args, **kwargs: (_ for _ in ()).throw(
                AssertionError("recovery must not create formal evidence")
            ),
        },
    )()
    binding = {
        "root": ROOT,
        "prepared_by_window": {"f1": prepared},
        "service": service,
    }
    with pytest.raises(RuntimeError, match="engine rejected input"):
        module._replay_saved_manifest(
            binding, _minimal_recovery_record(), {}, {}
        )


def test_recovery_report_uses_zero_new_formal_execution_budget() -> None:
    module = _runner()
    payload = module._preregistration_payload(ROOT)
    assert payload["parameters"]["recovery_run_budget"] == module.RECOVERY_RUN_BUDGET
    assert payload["parameters"]["recovery_binding"]["new_formal_run_count"] == 0
    assert payload["parameters"]["recovery_binding"]["replay_count"] == 96
    assert not any("新增 84 条正式" in line for line in module.known_limits())
    assert "metrics['run_budget']" not in module._render_markdown.__code__.co_consts


def test_frozen_predecessor_preregistration_paths_remain_immutable() -> None:
    expected = {
        "scripts/research_r663a_factor_reuse.py": "db7e3352beb1d8a224dd30ccf92a4c70c50a6471f794c0d369eda7eac4a2f888",
        "data/factor_research/research/r663a_factor_reuse_preregistration.json": "8c604fd0092b04648af6eb95c7058c44a8807c83a1b76e559455ecac353e91aa",
        "data/factor_research/research/r663a_factor_reuse_attempt.json": "92e462080573142da81a7ac55ff35555b4315d83bbc5f8bba9dabfe5c40d26cd",
    }
    for path, expected_sha256 in expected.items():
        assert hashlib.sha256((ROOT / path).read_bytes()).hexdigest() == expected_sha256
    module = _runner()
    recovery = module._load_recovery_binding(ROOT)
    assert recovery["predecessor_attempt_sha256"] == expected[
        "data/factor_research/research/r663a_factor_reuse_attempt.json"
    ]
    assert recovery["duplicate_sample_manifest"]["kinds"] == [
        "base_sample_source", "base_replay_source"
    ]


def test_recovery_binding_remains_verifiable_after_result_publication(
    tmp_path: Path,
) -> None:
    module = _runner()
    result = tmp_path / "data/factor_research/research/r663c_factor_reuse_result.json"
    result.parent.mkdir(parents=True)
    result.write_text("{}", encoding="utf-8")
    with pytest.raises(FileExistsError, match="refusing overwrite"):
        module._ensure_run_allowed(module._research_paths(tmp_path))
    # Only the writing path is forbidden; verification of the immutable result
    # remains available for the post-publication audit.


def test_replay_checks_accept_unavailable_original_candidate_curve_metadata() -> None:
    module = _runner()
    rows = {}
    for spec in module.run_plan()["runs"]:
        checks = {
            "stats_match": True,
            "trade_count_match": True,
            "prepared_signature_match": True,
            "original_curve_available": spec["variant"] == module.BASE_VARIANT,
        }
        if spec["variant"] == module.BASE_VARIANT:
            checks.update({
                "curve_sha_match": True,
                "expected_curve_sha256": "a" * 64,
                "actual_curve_sha256": "a" * 64,
            })
        key = f"{spec['variant']}|{spec['window']}|{spec['cost']}"
        rows[key] = {"variant": spec["variant"], "replay_checks": checks}
    assert module.all_replays_exact(rows) is True
    key = next(iter(rows))
    rows[key]["replay_checks"]["stats_match"] = False
    assert module.all_replays_exact(rows) is False


def test_base_replay_uses_source_alias_config_and_source_key() -> None:
    module = _runner()
    record = _minimal_recovery_record()
    record.update({
        "variant": module.BASE_VARIANT,
        "key": f"{module.BASE_VARIANT}|validation|2x",
        "window": "validation", "kind": "base_replay_source",
        "run_id": "232b7e1ca5", "manifest_path": "backtest_runs/232b7e1ca5.json",
        "manifest_sha256": "6e8d82fb32d49bdd1c299cf3a128ae719952cec0336c46afff1935da1e095617",
    })
    calls = []
    prepared = type("Prepared", (), {"signature": "signature"})()
    service = type("Service", (), {"_matrix_prepare_signature": lambda self, config: "signature"})()
    binding = {"root": ROOT, "prepared_by_window": {"validation": prepared}, "service": service}
    original = module._r659a()._build_replay_config
    def fail_before_run(*args, **kwargs):
        calls.append((args, kwargs))
        raise RuntimeError("expected test stop after source alias config")
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(module._r659a(), "_build_replay_config", fail_before_run)
    try:
        with pytest.raises(RuntimeError, match="expected test stop"):
            module._replay_saved_manifest(binding, record, {}, {})
    finally:
        monkeypatch.setattr(module._r659a(), "_build_replay_config", original)
    assert len(calls) == 1
    assert calls[0][1]["cost"] == "2x"
    assert calls[0][1]["start"].isoformat() == "2025-01-01"


def test_predecessor_score_arrays_are_explicitly_rebound() -> None:
    module = _runner()
    payload = module._preregistration_payload(ROOT)
    predecessor = json.loads((ROOT / module.R663A_PREREGISTRATION).read_text())
    expected = predecessor["parameters"]["prepared_matrix_binding"]
    assert payload["parameters"]["recovery_binding"]["score_binding"] == expected["score_binding"]
    assert payload["parameters"]["recovery_binding"]["score_fingerprint"] == expected["score_fingerprint"]
