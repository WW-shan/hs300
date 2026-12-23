from __future__ import annotations

import copy
import functools
import hashlib
import importlib.util
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r664_factor_reuse.py"
RESEARCH = ROOT / "data" / "factor_research" / "research"


@functools.cache
def _runner() -> Any:
    assert RUNNER.is_file(), f"missing R664 runner: {RUNNER}"
    spec = importlib.util.spec_from_file_location("research_r664_factor_reuse_test", RUNNER)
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


def _valid_typed_config(module: Any, score_field: str) -> SimpleNamespace:
    return SimpleNamespace(
        start=module.date(2025, 1, 1),
        end=module.date(2025, 10, 13),
        max_positions=module.BASE_MAX_POSITIONS,
        params={
            "max_industry_positions": module.BASE_INDUSTRY_CAP,
            "top_rank": 20,
            "scoring": {score_field: 1.0},
            "directions": {score_field: "high"},
        },
        overrides={"max_hold_days": 60, "stop_loss": -0.12, "trailing_stop": None},
        matching="open_t+1",
        max_exposure_pct=1.0,
        position_sizing="equal",
        position_policy=None,
        position_policy_params=None,
        fees_pct=0.0004,
        commission_pct=0.0004,
        stamp_tax_pct=0.0005,
        slippage_bps=10.0,
    )


class _FakeService:
    def __init__(self, expected_signature: str = "prepared-signature") -> None:
        self.expected_signature = expected_signature

    def _matrix_prepare_signature(self, config: Any) -> str:
        del config
        return self.expected_signature


class _FakePrepared:
    def __init__(self, signature: str = "prepared-signature") -> None:
        self.signature = signature


def _valid_manifest(module: Any, variant: str = "price_delay_raw_w0p05") -> dict[str, Any]:
    spec = next(item for item in module.variant_specs() if item["variant"] == variant)
    return {
        "run_id": "a" * 12,
        "config": {
            "start": "2025-01-01",
            "end": "2025-10-13",
            "max_positions": module.BASE_MAX_POSITIONS,
            "params": {
                "max_industry_positions": module.BASE_INDUSTRY_CAP,
                "top_rank": 20,
                "scoring": {spec["score_field"]: 1.0},
                "directions": {spec["score_field"]: "high"},
            },
            "overrides": {
                "max_hold_days": 60,
                "stop_loss": -0.12,
                "trailing_stop": None,
            },
            "matching": "open_t+1",
            "entry_fill": "open_t+1",
            "exit_fill": "open_t+1",
            "max_exposure_pct": 1.0,
            "position_sizing": "equal",
            "position_policy": None,
            "position_policy_params": None,
            "fees_pct": 0.0004,
            "commission_pct": 0.0004,
            "stamp_tax_pct": 0.0005,
            "slippage_bps": 10.0,
        },
    }


def _synthetic_grid(module: Any) -> dict[str, dict[str, Any]]:
    runs: dict[str, dict[str, Any]] = {}
    for order, variant in enumerate(module.VARIANT_ORDER):
        for fold in module.FOLDS:
            runs[f"{variant}|{fold['id']}|2x"] = {
                "variant": variant,
                "window": fold["id"],
                "cost": "2x",
                "run_id": f"{order:02d}{fold['id']}"[:12].ljust(12, "a"),
                "manifest_path": f"backtest_runs/{variant}_{fold['id']}_2x.json",
                "manifest_sha256": hashlib.sha256(
                    f"{variant}|{fold['id']}|2x".encode()
                ).hexdigest(),
                "formal_evidence": {
                    "persistence": "saved",
                    "lookahead": "passed",
                    "execution_timing": "passed",
                },
                "execution_checks": {"prepared_signature": True},
                "typed_config_checks": {"prepared_signature": True},
                "prepared_signature_match": True,
                "replay_checks": {"prepared_signature_match": True},
            }
        for window, costs in module._OUTER_COSTS.items():
            for cost in costs:
                runs[f"{variant}|{window}|{cost}"] = {
                    "variant": variant,
                    "window": window,
                    "cost": cost,
                    "run_id": hashlib.sha256(f"{variant}|{window}|{cost}".encode()).hexdigest()[
                        :12
                    ],
                    "manifest_path": f"backtest_runs/{variant}_{window}_{cost}.json",
                    "manifest_sha256": hashlib.sha256(
                        f"{variant}|{window}|{cost}".encode()
                    ).hexdigest(),
                    "formal_evidence": {
                        "persistence": "saved",
                        "lookahead": "passed",
                        "execution_timing": "passed",
                    },
                    "execution_checks": {"prepared_signature": True},
                    "typed_config_checks": {"prepared_signature": True},
                    "prepared_signature_match": True,
                    "replay_checks": {"prepared_signature_match": True},
                }
    return runs


def _synthetic_validation_runs(module: Any) -> dict[str, dict[str, Any]]:
    runs: dict[str, dict[str, Any]] = {}
    for order, variant in enumerate(module.VARIANT_ORDER):
        curve = [{"value": 1.0 * (1.0005**index)} for index in range(40)]
        for fold_index, fold in enumerate(module.FOLDS):
            fold_key = f"{variant}|{fold['id']}|2x"
            runs[fold_key] = {
                "run_id": hashlib.sha256(fold_key.encode()).hexdigest()[:12],
                "manifest_path": f"backtest_runs/{variant}_{fold['id']}_2x.json",
                "manifest_sha256": hashlib.sha256(fold_key.encode()).hexdigest(),
                "stats": {
                    "annual_return": 0.08 + order * 0.005 + fold_index * 0.002,
                    "max_drawdown": -0.07 - order * 0.001,
                    "total_return": 0.08 + order * 0.005 + fold_index * 0.002,
                },
                "metrics": {
                    "excess_hs300_annual": 0.015 + order * 0.001,
                    "excess_sharpe": 0.8 + order * 0.01,
                    "comparison": {"hs300_return": 0.05 + fold_index * 0.001},
                },
                "trade_count": 20 + order,
                "curve": curve,
            }
        for window, costs in module._OUTER_COSTS.items():
            for cost_index, cost in enumerate(costs):
                run_key = f"{variant}|{window}|{cost}"
                runs[run_key] = {
                    "run_id": hashlib.sha256(run_key.encode()).hexdigest()[:12],
                    "manifest_path": f"backtest_runs/{variant}_{window}_{cost}.json",
                    "manifest_sha256": hashlib.sha256(run_key.encode()).hexdigest(),
                    "stats": {
                        "annual_return": 0.07 + order * 0.004 - cost_index * 0.002,
                        "max_drawdown": -0.08 - order * 0.001 - cost_index * 0.001,
                        "total_return": 0.07 + order * 0.004 - cost_index * 0.002,
                    },
                    "metrics": {
                        "excess_hs300_annual": 0.014 + order * 0.001 - cost_index * 0.001,
                        "excess_sharpe": 0.7 + order * 0.01 - cost_index * 0.01,
                        "comparison": {
                            "hs300_return": 0.045 + order * 0.0005 - cost_index * 0.0005
                        },
                    },
                    "trade_count": 21 + order,
                    "curve": curve,
                }
    return runs


def _synthetic_parameter_grid(module: Any) -> list[dict[str, Any]]:
    rows = []
    for order, variant in enumerate(module.VARIANT_ORDER):
        rows.append(
            {
                "parameter": variant,
                "params": {"variant": variant},
                "train": {
                    "stats": {
                        "annual_return": 0.10 + order * 0.005,
                        "max_drawdown": -0.08 - order * 0.001,
                    },
                    "metrics": {
                        "excess_hs300_annual": 0.02 + order * 0.001,
                        "excess_sharpe": 1.0 + order * 0.01,
                    },
                    "trade_count": 30 + order,
                },
                "validation": {
                    "stats": {
                        "annual_return": 0.09 + order * 0.004,
                        "max_drawdown": -0.09 - order * 0.001,
                    },
                    "metrics": {
                        "excess_hs300_annual": 0.018 + order * 0.001,
                        "excess_sharpe": 0.9 + order * 0.01,
                    },
                    "trade_count": 31 + order,
                },
            }
        )
    return rows


def _synthetic_parameter_mc(
    module: Any, grid: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    return {
        "status": "fixed_frozen",
        "reason": "synthetic grid contract",
        "selection_policy": "fixed_frozen_train_pareto_disclosed",
        "recent_used_for_selection": False,
        "grid_size": len(module.VARIANT_ORDER),
        "grid": grid if grid is not None else _synthetic_parameter_grid(module),
        "selected": None,
        "bootstrap": {
            "status": "not_run_as_confirmation",
            "selected_variant": None,
            "reason": "no_train_eligible_frontier_point",
        },
        "artifacts": [],
    }


def test_r664_identity_plan_and_candidate_contract() -> None:
    module = _runner()
    assert module.RESEARCH_ID == "R664"
    assert module.RESEARCH_TYPE == "diagnostic_simulation"
    assert module.RUNNER == "scripts/research_r664_factor_reuse.py"
    assert module.RESEARCH_PREREGISTRATION == (
        "data/factor_research/research/r664_factor_reuse_preregistration.json"
    )
    assert module.FACTOR_SET_ID == "research_ep_gated_v1"
    assert module.FACTOR_SET_VERSION == 7
    assert module.FACTOR_SET_PARENT_VERSION == 4
    assert {key: spec["direction"] for key, spec in module.CANDIDATES.items()} == {
        "price_delay": "low",
        "core_earnings": "high",
        "payables": "low",
    }
    assert {spec["factor_id"] for spec in module.CANDIDATES.values()} == {
        "ext_alt_hs300_price_delay_60d",
        "core_earnings_ratio",
        "payables_to_cogs_ttm",
    }
    assert all(float(spec["weight"]) == 0.05 for spec in module.CANDIDATES.values())
    assert module.CANDIDATE_WEIGHT == 0.05
    assert module.BLEND_CANDIDATE_WEIGHT == 0.10
    assert len(module.SCORE_FIELDS) == 8
    assert module.SCORE_FIELDS[module.BASE_VARIANT] == "r657_k7_cq_w0p25_source_score"
    assert module.run_plan()["counts"] == {
        "new": 84,
        "reuse": 12,
        "total": 96,
        "per_variant": {variant: 12 for variant in module.VARIANT_ORDER},
    }
    assert module.output_policy() == {
        "active_version": None,
        "orders_generated": False,
        "paper_target_generated": False,
        "production_enabled": False,
    }
    assert any("R663C" in item and "负知识" in item for item in module.known_limits())
    assert any("R662R5" in item and "不继承" in item for item in module.known_limits())


def test_r664_selection_is_train_only_and_validation_is_confirm_only() -> None:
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
    assert design["coverage_policy"]["source_zero_policy"] == ("preserve_source_zero_no_extra_fill")
    assert design["coverage_policy"]["coverage_limited_is_disclosed"] is True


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


def test_selection_marks_unavailable_min_incremental_sharpe_without_zero_rank() -> None:
    module = _runner()
    selection = module._select_incremental_three_fold(
        [_point("unknown_sharpe", (0.04, 0.03, 0.02), None, 0.09, 1)]
    )
    assert selection["selected_variant"] is None
    point = selection["points"][0]
    assert point["eligibility_checks"]["min_incremental_sharpe_available"] is False
    assert "min_incremental_sharpe_available" in point["exclusion_reasons"]
    assert point["selection_rank"] is None


def test_direction_low_flips_rank_and_preserves_source_zero() -> None:
    module = _runner()
    values: list[float | None] = [0.0, *[float(i) for i in range(1, 33)], None]
    values.append(float("nan"))
    frame = pl.DataFrame(
        {
            "date": [ROOT.name] * len(values),
            "symbol": [f"S{i:03d}" for i in range(len(values))],
            "ext_alt_hs300_price_delay_60d": values,
        }
    )
    out = module._directional_candidate_rank_frame(frame, "price_delay")
    ranks = out[module.RANK_FIELDS["price_delay"]["raw"]].to_list()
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
    out = frame.with_columns(module._available_blend_expr(["a", "b", "c"]).alias("blend"))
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
                "candidate_key": "price_delay_raw",
                "factor_id": "ext_alt_hs300_price_delay_60d",
                "axis": "price_delay_60d",
                "direction": "low",
                "mode": "raw",
            },
            {
                "candidate_key": "price_delay_residual",
                "factor_id": "ext_alt_hs300_price_delay_60d",
                "axis": "price_delay_60d",
                "direction": "low",
                "mode": "residual",
            },
        ]
    }
    with pytest.raises(RuntimeError, match="unique"):
        module.validate_candidate_binding(binding)


def test_r664_candidate_binding_reads_real_lineage_and_coverage(
    frozen_factor_data: Path,
    use_portable_v8_config,
) -> None:
    module = _runner()
    use_portable_v8_config(module._r661a())
    binding = module._candidate_binding(frozen_factor_data.parent)
    assert binding["candidate_count"] == 3
    assert binding["validation_used_for_selection"] is False
    assert binding["recent_used_for_selection"] is False
    rows = {row["candidate_key"]: row for row in binding["candidates"]}
    assert rows["price_delay"]["r661a_disposition"] == "state_candidate"
    assert rows["core_earnings"]["r661a_disposition"] == "weak_diagnostic"
    assert rows["payables"]["r661a_disposition"] == "weak_diagnostic"
    assert rows["price_delay"]["coverage_full"] == pytest.approx(1.0)
    assert rows["core_earnings"]["coverage_full"] == pytest.approx(0.934143)
    assert rows["payables"]["coverage_full"] == pytest.approx(0.836766)
    assert rows["core_earnings"]["coverage_limited"] is False
    assert rows["payables"]["coverage_limited"] is False
    assert rows["price_delay"]["coverage_limited"] is False
    assert rows["core_earnings"]["binding_status"] == "same_axis_retest"
    assert rows["core_earnings"]["same_axis_as"] == "uf_core_earnings_quality"
    assert "R632B_weak" in rows["core_earnings"]["prior_negative"]
    assert "R661A_already_tested_component" in rows["core_earnings"]["prior_negative"]
    assert rows["price_delay"]["binding_status"] == "conditional_pass_reverse_reuse"
    assert rows["payables"]["binding_status"] == (
        "conditional_pass_prior_statistical_rejection_disclosed"
    )
    for row in rows.values():
        assert row["manifest_definition_fingerprint"].startswith("sha256:")
        assert row["resolver_definition_fingerprint"].startswith("sha256:")
    assert binding["factor_set_status"] == "verified"
    assert binding["factor_set_version"] == 7
    disclosures = binding["prior_negative_disclosures"]
    assert set(disclosures) == {"price_delay", "core_earnings", "payables"}
    assert all(item["kind"] == "nonblocking_disclosure" for item in disclosures.values())
    assert all(item["blocking"] is False for item in disclosures.values())
    assert disclosures["core_earnings"]["same_axis_as"] == "uf_core_earnings_quality"
    assert {source["research_id"] for source in disclosures["payables"]["sources"]} == {
        "R393",
        "R429",
        "R431",
    }


def test_price_delay_resolver_is_bound_from_explicit_extension_spec(frozen_factor_data: Path) -> None:
    from app.factor_research.references import ReferenceResolver, load_field_taxonomy
    from app.factors.ext_factors import ext_factor_specs

    module = _runner()
    data_dir = frozen_factor_data
    specs = [
        spec for spec in ext_factor_specs(data_dir) if spec.id == "ext_alt_hs300_price_delay_60d"
    ]
    assert len(specs) == 1
    taxonomy = load_field_taxonomy(data_dir)
    explicit = ReferenceResolver(
        specs=specs,
        taxonomy={specs[0].id: taxonomy.get(specs[0].id, {})},
    ).resolve(specs[0].id)
    fingerprints = module._factor_resolver_fingerprints(data_dir.parent, ["ext_alt_hs300_price_delay_60d"])
    assert explicit.definition_fingerprint == (
        "sha256:516b5b34f0bc1d9e6ca5f9c3965fc4c5d172ec0c78cb1c9abb83008ddf190ab1"
    )
    assert fingerprints["ext_alt_hs300_price_delay_60d"] == explicit.definition_fingerprint
    binding = module._verify_factor_set(data_dir.parent, required=True)
    member = binding["members"]["ext_alt_hs300_price_delay_60d"]
    assert member["definition_fingerprint"] == explicit.definition_fingerprint


def test_prior_negative_registry_includes_r663c_tested_axes() -> None:
    module = _runner()
    registry = {row["axis"]: row for row in module.PRIOR_NEGATIVE_EXCLUSIONS}
    entry = registry["r663c_tested_weak_factor_axes"]
    assert entry["source_result_sha256"] == module.R663C_RESULT_SHA256
    assert entry["variant_exclusion"] == "components"
    assert entry["variants"] == [
        "volume_raw_w0p05",
        "volume_residual_w0p05",
        "beta_asymmetry_raw_w0p05",
        "beta_asymmetry_residual_w0p05",
        "holder_events_raw_w0p05",
        "holder_events_residual_w0p05",
        "blend_raw_w0p10",
    ]
    assert set(entry["component_factor_ids"]) == {
        "vol_trend_5_60",
        "ext_alt_hs300_beta_asymmetry_120d",
        "ext_alt_hs300_holder_net_buy_count_90d",
    }


def test_frozen_factor_set_versions_v4_v5_v6_are_byte_unchanged() -> None:
    expected = {
        4: "99c9039b522ebf247102b9fa6359741032e424e0c78224423fc03aa60ed5bdd7",
        5: "896cd710e9272127b0c988cea9891a558dad82fc014cd0da60882855921685b8",
        6: "c782fb6ebf7c96d0c4ed6c820699e7e20fab625ad2de0d49b53511dfd17876de",
    }
    root = ROOT / "data/factor_research/sets/research_ep_gated_v1/versions"
    for version, digest in expected.items():
        path = root / f"v{version:04d}.json"
        assert hashlib.sha256(path.read_bytes()).hexdigest() == digest


def test_coverage_limited_threshold_is_075_not_any_shortfall_below_one() -> None:
    module = _runner()
    assert module.COVERAGE_LIMITED_THRESHOLD == 0.75
    assert module._coverage_limited(0.75) is False
    coverage = {
        "price_delay": {"coverage_full": 1.0, "coverage_limited": False},
        "core_earnings": {"coverage_full": 0.934143, "coverage_limited": False},
        "payables": {"coverage_full": 0.836766, "coverage_limited": False},
    }
    assert module._coverage_limited_flags_match(coverage) is True
    assert (
        module._coverage_limited_flags_match(
            {"payables": {"coverage_full": 0.749999, "coverage_limited": True}}
        )
        is True
    )
    assert (
        module._coverage_limited_flags_match(
            {"payables": {"coverage_full": 0.749999, "coverage_limited": False}}
        )
        is False
    )


def test_verify_candidate_coverage_marks_only_below_075_as_limited() -> None:
    module = _runner()
    panel = pl.DataFrame(
        {
            "ext_alt_hs300_price_delay_60d": [1.0, 2.0],
            "core_earnings_ratio": [1.0, None],
            "payables_to_cogs_ttm": [None, None],
        }
    )
    diagnostics = {
        "candidate_coverage_full": {
            "price_delay": {"raw": 1.0, "residual": 1.0},
            "core_earnings": {"raw": 0.934143, "residual": 0.9},
            "payables": {"raw": 0.70, "residual": 0.6},
        },
        "full_window": {variant: {"score_coverage": 0.995} for variant in module.VARIANT_ORDER},
    }
    coverage = module._verify_candidate_coverage(panel, diagnostics)
    assert coverage["price_delay"]["coverage_limited"] is False
    assert coverage["core_earnings"]["coverage_limited"] is False
    assert coverage["payables"]["coverage_limited"] is True


def test_prepared_matrix_coverage_and_score_fingerprint(
    use_portable_v8_config,
) -> None:
    module = _runner()
    use_portable_v8_config(module._r661a())
    loaded = module._load_prepared(ROOT)
    assert set(loaded["prepared_by_window"]) == set(module.ALL_WINDOWS)
    assert loaded["candidate_coverage"]["price_delay"]["coverage_full"] == pytest.approx(1.0)
    assert loaded["candidate_coverage"]["core_earnings"]["coverage_full"] == pytest.approx(0.934143)
    assert loaded["candidate_coverage"]["payables"]["coverage_full"] == pytest.approx(0.836766)
    assert all(item["coverage_limited"] is False for item in loaded["candidate_coverage"].values())
    assert all(
        item["zero_ratio_full"] == pytest.approx(0.0)
        for item in loaded["candidate_coverage"].values()
    )
    assert loaded["coverage_comparison"]["core_earnings"]["absolute_difference"] == pytest.approx(
        0.0
    )
    assert loaded["coverage_comparison"]["payables"]["absolute_difference"] == pytest.approx(0.0)
    assert len(loaded["score_fingerprint"]) == 64
    assert loaded["materialization"]["base_score_reconstruction_max_abs_diff"] <= 1e-9
    for variant in module.VARIANT_ORDER:
        assert loaded["score_diagnostics"]["full_window"][variant]["score_coverage"] >= 0.99


def test_r664_standard_validation_is_fixed_frozen() -> None:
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


def test_aggregate_fold_point_preserves_none_excess_sharpe_as_unknown() -> None:
    module = _runner()
    runs = _synthetic_validation_runs(module)
    runs[f"{module.BASE_VARIANT}|f2|2x"]["metrics"]["excess_sharpe"] = None
    point = module._aggregate_fold_point(module.BASE_VARIANT, runs)
    assert point["fold_excess_sharpe"]["f2"] is None
    assert point["min_excess_sharpe"] is None
    assert point["mean_excess_sharpe"] is None
    assert point["unknown_reasons"] == {"f2.metrics.excess_sharpe": "missing_or_nonfinite"}


def test_standard_parameter_artifacts_are_three_pngs_and_match_manifest(
    tmp_path: Path,
) -> None:
    module = _runner()
    parameter_mc = _synthetic_parameter_mc(module)
    artifacts, attachments = module.build_parameter_validation_artifacts(parameter_mc, tmp_path)
    expected_names = [
        "r664_factor_reuse_parameter_paths.png",
        "r664_factor_reuse_parameter_pareto.png",
        "r664_factor_reuse_parameter_bootstrap.png",
    ]
    assert [row["kind"] for row in artifacts] == [
        "parameter_paths",
        "parameter_pareto",
        "parameter_bootstrap",
    ]
    assert [row["path"] for row in artifacts] == expected_names
    assert [name for name, _ in attachments] == expected_names
    expected_manifest = []
    for row, (name, content) in zip(artifacts, attachments, strict=True):
        assert name == row["path"]
        assert content.startswith(b"\x89PNG\r\n\x1a\n")
        assert content
        assert (tmp_path / name).read_bytes() == content
        assert row["sha256"] == hashlib.sha256(content).hexdigest()
        expected_manifest.append(
            {
                "kind": row["kind"],
                "path": name,
                "sha256": hashlib.sha256(content).hexdigest(),
            }
        )
    assert artifacts == expected_manifest


@pytest.mark.parametrize(
    ("metric_path", "bad_value"),
    (
        (("train", "stats", "annual_return"), None),
        (("train", "stats", "annual_return"), float("nan")),
        (("train", "stats", "annual_return"), True),
        (("train", "stats", "max_drawdown"), None),
        (("train", "stats", "max_drawdown"), float("nan")),
        (("validation", "stats", "annual_return"), None),
        (("validation", "stats", "annual_return"), float("nan")),
    ),
)
def test_parameter_artifacts_fail_closed_before_helper_on_bad_metrics(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    metric_path: tuple[str, str, str],
    bad_value: Any,
) -> None:
    module = _runner()
    grid = _synthetic_parameter_grid(module)
    point = grid[0]
    current: dict[str, Any] = point
    for key in metric_path[:-1]:
        current = current[key]
    current[metric_path[-1]] = bad_value
    calls: list[str] = []

    def forbidden_helper(*args: Any, **kwargs: Any) -> Any:
        calls.append("called")
        raise AssertionError("shared artifact helper must not be called")

    monkeypatch.setattr(module, "build_standard_parameter_artifacts", forbidden_helper)
    with pytest.raises(RuntimeError) as excinfo:
        module.build_parameter_validation_artifacts(_synthetic_parameter_mc(module, grid), tmp_path)
    message = str(excinfo.value)
    assert str(point["parameter"]) in message
    assert ".".join(metric_path) in message
    assert calls == []


def test_parameter_artifacts_accept_real_zero_metrics(tmp_path: Path) -> None:
    module = _runner()
    grid = _synthetic_parameter_grid(module)
    grid[0]["train"]["stats"]["annual_return"] = 0.0
    grid[0]["train"]["stats"]["max_drawdown"] = 0.0
    grid[0]["validation"]["stats"]["annual_return"] = 0.0
    artifacts, attachments = module.build_parameter_validation_artifacts(
        _synthetic_parameter_mc(module, grid), tmp_path
    )
    assert len(artifacts) == 3
    assert len(attachments) == 3


def test_standard_validation_analysis_attaches_real_grid_artifacts(
    tmp_path: Path,
) -> None:
    module = _runner()
    runs = _synthetic_validation_runs(module)
    selection = module._select_incremental_three_fold(
        [_point("negative", (-0.04, -0.02, -0.01), -0.3, -0.069, 1)]
    )
    validation = module.validation_confirmation(selection, runs)
    receipt, parameter_mc, attachments = module.standard_validation_analysis(
        runs, selection, validation, artifact_directory=tmp_path
    )
    assert parameter_mc["selected"] is None
    assert parameter_mc["chart_status"] == "no_selected_candidate"
    assert parameter_mc["bootstrap"] == {
        "status": "not_run_as_confirmation",
        "selected_variant": None,
        "reason": "no_train_eligible_frontier_point",
    }
    assert receipt["artifacts"] == parameter_mc["artifacts"]
    assert len(receipt["artifacts"]) == 3
    assert [name for name, _ in attachments] == [row["path"] for row in receipt["artifacts"]]
    for row, (name, content) in zip(receipt["artifacts"], attachments, strict=True):
        assert row["path"] == name
        assert content.startswith(b"\x89PNG\r\n\x1a\n")
        assert (tmp_path / name).read_bytes() == content
        assert row["sha256"] == hashlib.sha256(content).hexdigest()


def test_standard_validation_analysis_marks_none_fold_excess_sharpe_unknown(
    tmp_path: Path,
) -> None:
    module = _runner()
    runs = _synthetic_validation_runs(module)
    variant = module.NEW_VARIANTS[0]
    runs[f"{variant}|f2|2x"]["metrics"]["excess_sharpe"] = None
    selection = module._select_incremental_three_fold(
        [_point("negative", (-0.04, -0.02, -0.01), -0.3, -0.069, 1)]
    )
    validation = module.validation_confirmation(selection, runs)
    receipt, parameter_mc, attachments = module.standard_validation_analysis(
        runs, selection, validation, artifact_directory=tmp_path
    )
    point = next(row for row in parameter_mc["grid"] if row["parameter"] == variant)
    assert point["train"]["metrics"]["excess_sharpe"] is None
    assert point["train"]["unknown_reasons"] == {"f2.metrics.excess_sharpe": "missing_or_nonfinite"}
    assert point["train"]["metrics"]["excess_sharpe"] != 0.0
    assert parameter_mc["selected"] is None
    assert parameter_mc["bootstrap"] == {
        "status": "not_run_as_confirmation",
        "selected_variant": None,
        "reason": "no_train_eligible_frontier_point",
    }
    assert validation["status"] == "not_run"
    assert receipt["parameter_mc"]["bootstrap"]["status"] == "not_run_as_confirmation"
    assert len(attachments) == 3


def test_standard_validation_winner_uses_real_moving_block_bootstrap(
    tmp_path: Path,
) -> None:
    module = _runner()
    runs = _synthetic_validation_runs(module)
    selected_variant = module.NEW_VARIANTS[0]
    selection = module._select_incremental_three_fold(
        [_point(selected_variant, (0.04, 0.03, 0.02), 0.5, 0.09, 1)]
    )
    assert selection["selected_variant"] == selected_variant
    validation = module.validation_confirmation(selection, runs)
    receipt, parameter_mc, attachments = module.standard_validation_analysis(
        runs, selection, validation, artifact_directory=tmp_path / "winner"
    )
    assert parameter_mc["selected"] is not None
    assert parameter_mc["chart_status"] == "selected_candidate"
    assert parameter_mc["bootstrap"]["status"] == "complete"
    assert parameter_mc["bootstrap"]["method"] == "moving_block_bootstrap"
    assert set(parameter_mc["bootstrap"]["windows"]) == {
        f"{window}_2x" for window in module.OUTER_WINDOWS
    }
    assert all(
        distribution["observations"] > 0
        for distribution in parameter_mc["bootstrap"]["windows"].values()
    )
    assert receipt["artifacts"] == parameter_mc["artifacts"]
    assert len(attachments) == 3


def test_publish_requires_nonempty_parameter_attachments(tmp_path: Path) -> None:
    module = _runner()
    with pytest.raises(RuntimeError, match="non-empty parameter artifacts"):
        module._publish_with_retry(
            data_dir=tmp_path,
            preregistration_path=tmp_path / "preregistration.json",
            result=object(),
            markdown="report",
            attachments=[],
        )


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
    assert view["unknown_reasons"] == {"metrics.excess_sharpe": "missing_or_nonfinite"}


def test_typed_config_gate_rejects_missing_start_end_scoring_and_signature() -> None:
    module = _runner()
    score_field = module.SCORE_FIELDS["price_delay_raw_w0p05"]
    config = _valid_typed_config(module, score_field)
    service = _FakeService()
    prepared = _FakePrepared()
    checks = module._typed_config_checks(
        config,
        prepared=prepared,
        service=service,
        score_field=score_field,
        start=module.date(2025, 1, 1),
        end=module.date(2025, 10, 13),
        cost="2x",
        max_positions=module.BASE_MAX_POSITIONS,
        industry_cap=module.BASE_INDUSTRY_CAP,
        label="unit",
    )
    assert all(checks.values())

    broken = copy.deepcopy(config)
    del broken.start
    with pytest.raises(RuntimeError, match="typed config gate failed"):
        module._typed_config_checks(
            broken,
            prepared=prepared,
            service=service,
            score_field=score_field,
            start=module.date(2025, 1, 1),
            end=module.date(2025, 10, 13),
            cost="2x",
            max_positions=module.BASE_MAX_POSITIONS,
            industry_cap=module.BASE_INDUSTRY_CAP,
            label="unit",
        )

    wrong_scoring = copy.deepcopy(config)
    wrong_scoring.params["scoring"] = {score_field: 0.5}
    with pytest.raises(RuntimeError, match="typed config gate failed"):
        module._typed_config_checks(
            wrong_scoring,
            prepared=prepared,
            service=service,
            score_field=score_field,
            start=module.date(2025, 1, 1),
            end=module.date(2025, 10, 13),
            cost="2x",
            max_positions=module.BASE_MAX_POSITIONS,
            industry_cap=module.BASE_INDUSTRY_CAP,
            label="unit",
        )

    with pytest.raises(RuntimeError, match="typed config gate failed"):
        module._typed_config_checks(
            config,
            prepared=_FakePrepared("other-signature"),
            service=service,
            score_field=score_field,
            start=module.date(2025, 1, 1),
            end=module.date(2025, 10, 13),
            cost="2x",
            max_positions=module.BASE_MAX_POSITIONS,
            industry_cap=module.BASE_INDUSTRY_CAP,
            label="unit",
        )


def test_manifest_execution_gate_requires_single_scoring_and_direction() -> None:
    module = _runner()
    manifest = _valid_manifest(module)
    checks = module._manifest_execution_gate(
        manifest,
        variant="price_delay_raw_w0p05",
        window="validation",
        cost="2x",
        label="unit",
    )
    assert all(checks.values())

    wrong = copy.deepcopy(manifest)
    score_field = module.SCORE_FIELDS["price_delay_raw_w0p05"]
    wrong["config"]["params"]["scoring"] = {score_field: 0.5}
    with pytest.raises(RuntimeError, match="execution manifest gate failed"):
        module._manifest_execution_gate(
            wrong,
            variant="price_delay_raw_w0p05",
            window="validation",
            cost="2x",
            label="unit",
        )

    wrong_direction = copy.deepcopy(manifest)
    wrong_direction["config"]["params"]["directions"] = {score_field: "low"}
    with pytest.raises(RuntimeError, match="execution manifest gate failed"):
        module._manifest_execution_gate(
            wrong_direction,
            variant="price_delay_raw_w0p05",
            window="validation",
            cost="2x",
            label="unit",
        )


def test_execution_sequence_stops_before_sample_when_preflight_fails() -> None:
    module = _runner()
    calls: list[str] = []

    def preflight_fn() -> dict[str, str]:
        calls.append("preflight")
        return {"status": "fail"}

    def sample_fn() -> dict[str, Any]:
        calls.append("sample")
        return {"status": "pass", "formal_evidence_saved": False}

    def candidate_sample_fn() -> dict[str, Any]:
        calls.append("candidate")
        return {}

    with pytest.raises(RuntimeError, match="passing preflight"):
        module._run_execution_sequence(
            {},
            preflight_fn=preflight_fn,
            sample_fn=sample_fn,
            candidate_sample_fn=candidate_sample_fn,
            replay_fn=lambda binding: {},
            formal_fn=lambda binding: {},
        )
    assert calls == ["preflight"]


def test_execution_sequence_requires_base_sample_before_candidate() -> None:
    module = _runner()
    calls: list[str] = []

    def preflight_fn() -> dict[str, str]:
        calls.append("preflight")
        return {"status": "pass"}

    def failing_sample() -> dict[str, Any]:
        calls.append("sample")
        return {
            "status": "pass",
            "formal_evidence_saved": False,
            "manifest_created": False,
            "result_published": False,
            "typed_config_checks": {"prepared_signature": False},
        }

    def candidate_sample_fn() -> dict[str, Any]:
        calls.append("candidate")
        return {}

    with pytest.raises(RuntimeError, match="passing non-evidence base sample"):
        module._run_execution_sequence(
            {},
            preflight_fn=preflight_fn,
            sample_fn=failing_sample,
            candidate_sample_fn=candidate_sample_fn,
            replay_fn=lambda binding: {},
            formal_fn=lambda binding: {},
        )
    assert calls == ["preflight", "sample"]


def test_execution_sequence_requires_candidate_sample_before_replay() -> None:
    module = _runner()
    calls: list[str] = []

    def preflight_fn() -> dict[str, str]:
        calls.append("preflight")
        return {"status": "pass"}

    def passing_sample() -> dict[str, Any]:
        calls.append("sample")
        return {
            "status": "pass",
            "formal_evidence_saved": False,
            "manifest_created": False,
            "result_published": False,
            "typed_config_checks": {"prepared_signature": True},
        }

    def failing_candidate() -> dict[str, Any]:
        calls.append("candidate")
        return {
            "status": "pass",
            "formal_evidence_saved": False,
            "manifest_created": False,
            "result_published": False,
            "prepared_signature_match": False,
            "typed_config_checks": {"prepared_signature": True},
        }

    with pytest.raises(RuntimeError, match="passing non-evidence candidate sample"):
        module._run_execution_sequence(
            {},
            preflight_fn=preflight_fn,
            sample_fn=passing_sample,
            candidate_sample_fn=failing_candidate,
            replay_fn=lambda binding: {},
            formal_fn=lambda binding: {},
        )
    assert calls == ["preflight", "sample", "candidate"]


def test_execution_sequence_requires_replay_before_formal() -> None:
    module = _runner()
    calls: list[str] = []

    def preflight_fn() -> dict[str, str]:
        calls.append("preflight")
        return {"status": "pass"}

    def passing_sample() -> dict[str, Any]:
        calls.append("sample")
        return {
            "status": "pass",
            "formal_evidence_saved": False,
            "manifest_created": False,
            "result_published": False,
            "typed_config_checks": {"prepared_signature": True},
        }

    def passing_candidate() -> dict[str, Any]:
        calls.append("candidate")
        return {
            "status": "pass",
            "formal_evidence_saved": False,
            "manifest_created": False,
            "result_published": False,
            "prepared_signature_match": True,
            "typed_config_checks": {"prepared_signature": True},
        }

    def failing_replay(binding: dict[str, Any]) -> dict[str, Any]:
        del binding
        calls.append("replay")
        return {"x": {"replay_checks": {"prepared_signature_match": False}}}

    with pytest.raises(RuntimeError, match="base replay must produce exactly 12"):
        module._run_execution_sequence(
            {},
            preflight_fn=preflight_fn,
            sample_fn=passing_sample,
            candidate_sample_fn=passing_candidate,
            replay_fn=failing_replay,
            formal_fn=lambda binding: {},
        )
    assert calls == ["preflight", "sample", "candidate", "replay"]


def test_execution_sequence_returns_five_tuple_and_runs_formal_last() -> None:
    module = _runner()
    calls: list[str] = []

    def preflight_fn() -> dict[str, str]:
        calls.append("preflight")
        return {"status": "pass"}

    def passing_sample() -> dict[str, Any]:
        calls.append("sample")
        return {
            "status": "pass",
            "formal_evidence_saved": False,
            "manifest_created": False,
            "result_published": False,
            "typed_config_checks": {"prepared_signature": True},
        }

    def passing_candidate() -> dict[str, Any]:
        calls.append("candidate")
        return {
            "status": "pass",
            "formal_evidence_saved": False,
            "manifest_created": False,
            "result_published": False,
            "prepared_signature_match": True,
            "typed_config_checks": {"prepared_signature": True},
        }

    def passing_replay(binding: dict[str, Any]) -> dict[str, Any]:
        del binding
        calls.append("replay")
        return {
            f"base|{index}": {
                "replay_checks": {
                    "prepared_signature_match": True,
                    "curve_sha_match": True,
                    "stats_match": True,
                    "trade_count_match": True,
                }
            }
            for index in range(12)
        }

    def passing_formal(binding: dict[str, Any]) -> dict[str, Any]:
        del binding
        calls.append("formal")
        return {f"new|{index}": {} for index in range(84)}

    result = module._run_execution_sequence(
        {},
        preflight_fn=preflight_fn,
        sample_fn=passing_sample,
        candidate_sample_fn=passing_candidate,
        replay_fn=passing_replay,
        formal_fn=passing_formal,
    )
    assert len(result) == 5
    assert result[0]["status"] == "pass"
    assert result[2]["prepared_signature_match"] is True
    assert len(result[3]) == 12
    assert len(result[4]) == 84
    assert calls == ["preflight", "sample", "candidate", "replay", "formal"]


def test_publish_gate_rejects_missing_formal_status() -> None:
    module = _runner()
    grid = _synthetic_grid(module)
    replayed = {key: grid[key] for key in grid if key.startswith(f"{module.BASE_VARIANT}|")}
    formal = {key: grid[key] for key in grid if key not in replayed}
    checks = module._assert_publish_gate(
        preflight_result={"status": "pass"},
        sample_result={
            "status": "pass",
            "formal_evidence_saved": False,
            "manifest_created": False,
            "result_published": False,
            "typed_config_checks": {"prepared_signature": True},
        },
        candidate_sample={
            "status": "pass",
            "formal_evidence_saved": False,
            "manifest_created": False,
            "result_published": False,
            "prepared_signature_match": True,
            "typed_config_checks": {"prepared_signature": True},
        },
        replayed=replayed,
        formal_new=formal,
        all_runs=grid,
    )
    assert all(checks.values())

    broken = copy.deepcopy(grid)
    first_key = next(key for key in broken if key not in replayed)
    broken[first_key]["formal_evidence"]["lookahead"] = "failed"
    with pytest.raises(RuntimeError, match="publish gate failed"):
        module._assert_publish_gate(
            preflight_result={"status": "pass"},
            sample_result={
                "status": "pass",
                "formal_evidence_saved": False,
                "manifest_created": False,
                "result_published": False,
                "typed_config_checks": {"prepared_signature": True},
            },
            candidate_sample={
                "status": "pass",
                "formal_evidence_saved": False,
                "manifest_created": False,
                "result_published": False,
                "prepared_signature_match": True,
                "typed_config_checks": {"prepared_signature": True},
            },
            replayed=replayed,
            formal_new={key: broken[key] for key in broken if key not in replayed},
            all_runs=broken,
        )


def test_preflight_fails_closed_when_precondition_missing(
    frozen_factor_data: Path,
) -> None:
    runner = _runner()

    # The metadata fixture has the original factor set and omits the later preregistration.
    root = frozen_factor_data.parent
    missing = runner._research_paths(root)["prereg"]
    assert not missing.exists()
    with pytest.raises(FileNotFoundError) as error:
        runner.preflight(root)
    assert error.value.filename == str(missing)


def test_sample_only_real_replay_shape_includes_window_bounds_and_typed_config() -> None:
    module = _runner()
    payload = module.sample_only(ROOT)
    assert payload["status"] == "pass"
    assert payload["start"] == "2025-01-01"
    assert payload["end"] == "2025-10-13"
    assert payload["formal_evidence_saved"] is False
    assert payload["manifest_created"] is False
    assert payload["result_published"] is False
    assert payload["checks"]["typed_config_match"] is True
    assert payload["checks"]["prepared_signature_match"] is True
    assert all(payload["typed_config_checks"].values())


def test_sample_candidate_real_replay_checks_typed_config_scoring_and_signature() -> None:
    module = _runner()
    payload = module.sample_candidate_only(
        ROOT, variant="price_delay_raw_w0p05", window="validation", cost="2x"
    )
    assert payload["status"] == "pass"
    assert payload["start"] == "2025-01-01"
    assert payload["end"] == "2025-10-13"
    assert payload["prepared_signature_match"] is True
    assert payload["typed_config_checks"]["typed_config_single_score"] is True
    assert payload["typed_config_checks"]["typed_config_direction_high"] is True
    assert payload["formal_evidence_saved"] is False
    assert payload["manifest_created"] is False
    assert payload["result_published"] is False


def test_attempt_payload_binds_runner_run_plan_and_observed_manifests() -> None:
    module = _runner()
    payload = module._attempt_payload(
        RuntimeError("boom"),
        preregistration_sha256="a" * 64,
        runner_sha256="b" * 64,
        run_plan_sha256=module.canonical_sha256(module.run_plan()),
        observed_manifests=[
            {
                "kind": "base_sample_source",
                "run_id": "232b7e1ca5",
                "manifest_path": "backtest_runs/232b7e1ca5.json",
                "manifest_sha256": "c" * 64,
            }
        ],
        created_at="2026-12-11T00:00:00+08:00",
    )
    assert payload["research_id"] == "R664"
    assert payload["status"] == "attempt_1_failed_before_result_publication"
    assert payload["error"] == "boom"
    assert payload["attempted_runner_sha256"] == "b" * 64
    assert payload["run_plan_sha256"] == module.canonical_sha256(module.run_plan())
    assert payload["observed_manifests"][0]["run_id"] == "232b7e1ca5"
    assert payload["impact"] == {"result_published": False}


def test_runner_uses_one_new_formal_path_without_recovery_functions() -> None:
    module = _runner()
    source = RUNNER.read_text(encoding="utf-8")
    assert "def _run_study_impl" in source
    assert "run_new_formal_runs(" in source
    assert "replay_reused_curves(" in source
    for name in (
        "_load_recovery_binding",
        "_replay_recovery_grid",
        "_replay_saved_manifest",
        "all_replays_exact",
    ):
        assert not hasattr(module, name)
    assert "new_formal_run_count=0" not in source
    assert "84 new formal" in source or "new: 84" in source or "84 条新正式回测" in source


def test_research_paths_bind_r663c_negative_and_expected_factor_set() -> None:
    module = _runner()
    paths = module._research_paths(ROOT)
    assert paths["r663c_result"].name == "r663c_factor_reuse_result.json"
    assert paths["factor_set"].name == "v0007.json"
    assert paths["result"].name == "r664_factor_reuse_result.json"
    assert paths["attempt"].name == "r664_factor_reuse_attempt.json"


def test_result_source_hashes_include_r663c_and_factor_set_when_frozen() -> None:
    module = _runner()
    paths = module._research_paths(ROOT)
    if not paths["factor_set"].is_file():
        pytest.skip("R664 factor set v7 is pending another integration task")
    hashes = module._result_source_hashes(ROOT)
    assert module.R663C_RESULT_SHA256 in hashes
    assert hashlib.sha256(paths["factor_set"].read_bytes()).hexdigest() in hashes
