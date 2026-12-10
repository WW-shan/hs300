from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r662_incremental_factor_injection.py"


def _runner() -> Any:
    assert RUNNER.is_file(), f"missing R662 runner: {RUNNER}"
    spec = importlib.util.spec_from_file_location(
        "research_r662_incremental_factor_injection_test", RUNNER
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_r662_identity_plan_and_candidate_contract() -> None:
    module = _runner()
    assert module.RESEARCH_ID == "R662"
    assert module.RESEARCH_TYPE == "diagnostic_simulation"
    assert module.RUNNER == "scripts/research_r662_incremental_factor_injection.py"
    assert module.RESEARCH_PREREGISTRATION == (
        "data/factor_research/research/"
        "r662_incremental_factor_injection_preregistration.json"
    )
    assert module.run_plan()["counts"] == {
        "new": 84,
        "reuse": 12,
        "total": 96,
        "per_variant": {
            "base_k7_cq_w0p25_p10_c3": 12,
            "margin_raw_w0p10": 12,
            "margin_residual_w0p10": 12,
            "industry_raw_w0p10": 12,
            "industry_residual_w0p10": 12,
            "inventory_raw_w0p10": 12,
            "inventory_residual_w0p10": 12,
            "blend_raw_w0p10": 12,
        },
    }
    assert {
        key: spec["direction"] for key, spec in module.CANDIDATES.items()
    } == {"margin": "high", "industry": "low", "inventory": "low"}
    assert module.CANDIDATES["inventory"]["coverage_limited"] is True
    assert module.CANDIDATES["inventory"]["coverage_full"] < 0.75
    assert len(set(module.SCORE_FIELDS.values())) == 8
    assert module.SCORE_FIELDS[module.BASE_VARIANT] == "r657_k7_cq_w0p25_source_score"
    assert module.output_policy() == {
        "active_version": None,
        "orders_generated": False,
        "paper_target_generated": False,
        "production_enabled": False,
    }


def test_r662_selection_is_train_only_and_validation_is_confirm_only() -> None:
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
    assert validation["reselect_on_validation"] is False
    assert validation["recent_used_for_selection"] is False
    assert design["coverage_policy"]["no_zero_fill"] is True
    assert design["coverage_policy"]["inventory_disposition"] == "coverage_limited"


def test_r662_incremental_selection_excludes_base_and_uses_incremental_metrics() -> None:
    module = _runner()

    def point(
        variant: str,
        deltas: tuple[float, float, float],
        min_sharpe: float,
        total_incremental: float,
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
            "total_incremental_return": total_incremental,
            "compounded_incremental_return": total_incremental,
            "worst_fold_max_drawdown": -0.1,
        }

    selected = module._select_incremental_three_fold(
        [
            point("alpha", (0.02, 0.02, 0.02), 0.5, 0.06, 1),
            point("beta", (0.01, 0.05, 0.01), 0.2, 0.07, 2),
            point("gamma", (0.0, 0.0, 0.0), 1.0, 0.0, 3),
        ]
    )
    assert selected["selected_variant"] == "alpha"
    assert selected["base_role"] == "reference_control_not_selection_candidate"
    assert "gamma" not in selected["return_pareto_frontier"]

    with pytest.raises(RuntimeError, match="base variant must not enter"):
        module._select_incremental_three_fold(
            [point(module.BASE_VARIANT, (0.0, 0.0, 0.0), 0.0, 0.0, 0)]
        )


def test_r662_incremental_fold_point_uses_candidate_minus_base(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _runner()
    monkeypatch.setattr(module, "_curve_returns", lambda run: run["returns"])
    variant = "margin_raw_w0p10"
    all_runs: dict[str, dict[str, Any]] = {}
    for fold in module.FOLDS:
        for name, candidate in ((module.BASE_VARIANT, False), (variant, True)):
            all_runs[f"{name}|{fold['id']}|2x"] = {
                "run_id": ("b" if candidate else "a") * 12,
                "manifest_path": f"backtest_runs/{name}_{fold['id']}.json",
                "manifest_sha256": ("d" if candidate else "c") * 64,
                "stats": {
                    "total_return": 0.10 if candidate else 0.08,
                    "max_drawdown": -0.10,
                },
                "metrics": {
                    "excess_hs300_annual": 0.15 if candidate else 0.10,
                    "excess_sharpe": 1.2 if candidate else 1.0,
                    "comparison": {"hs300_return": 0.02},
                },
                "trade_count": 5,
                "returns": {
                    "2022-01-03": 0.001,
                    "2022-01-04": 0.002 if candidate else 0.001,
                    "2022-01-05": 0.001,
                },
            }

    point = module._aggregate_incremental_fold_point(variant, all_runs)
    assert point["fold_incremental_excess_annual"] == {
        "f1": 0.05,
        "f2": 0.05,
        "f3": 0.05,
    }
    assert point["total_incremental_return"] == pytest.approx(0.06)
    assert point["compounded_incremental_return"] == pytest.approx(
        (1.10**3 - 1.0) - (1.08**3 - 1.0)
    )
    assert point["min_incremental_sharpe"] is not None
    assert point["min_incremental_sharpe"] > 0.0


def test_r662_available_candidate_blend_skips_nulls() -> None:
    module = _runner()
    frame = pl.DataFrame(
        {
            "a": [0.2, None, 0.4, None],
            "b": [0.4, 0.2, None, None],
            "c": [0.6, 0.4, 0.8, None],
        }
    )
    out = frame.with_columns(
        module._available_blend_expr(["a", "b", "c"]).alias("blend")
    )
    assert out["blend"].to_list() == pytest.approx([0.4, 0.3, 0.6, None], nan_ok=True)


def test_r662_composite_score_skips_missing_candidate_without_zero_fill() -> None:
    module = _runner()
    frame = pl.DataFrame(
        {
            "numerator": [10.0, 10.0],
            "denominator": [2.0, 2.0],
            "rank": [0.5, None],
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


def test_r662_manifest_gate_uses_variant_score_field_direction() -> None:
    module = _runner()
    variant = "margin_raw_w0p10"
    score_field = module.SCORE_FIELDS[variant]
    manifest = {
        "config": {
            "max_positions": 10,
            "matching": "open_t+1",
            "entry_fill": "open_t+1",
            "exit_fill": "open_t+1",
            "max_exposure_pct": 1.0,
            "position_policy": None,
            "position_policy_params": None,
            "params": {
                "max_industry_positions": 3,
                "top_rank": 20,
                "directions": {score_field: "high"},
            },
            "overrides": {
                "max_hold_days": 60,
                "stop_loss": -0.12,
                "trailing_stop": None,
            },
        }
    }
    checks = module._manifest_execution_gate(manifest, variant=variant, label="test")
    assert checks["score_direction_high"] is True
    assert all(checks.values())
    manifest["config"]["params"]["directions"][score_field] = "low"
    with pytest.raises(RuntimeError, match="execution manifest gate failed"):
        module._manifest_execution_gate(manifest, variant=variant, label="test")


def test_r662_run_window_forwards_variant_score_field(monkeypatch: pytest.MonkeyPatch) -> None:
    module = _runner()
    captured: dict[str, Any] = {}

    class FakeR578:
        MAX_POSITIONS = 99
        INDUSTRY_CAP = 99

        def _run_window(self, runtime: Any, service: Any, prepared: Any, **kwargs: Any) -> dict[str, Any]:
            captured.update(kwargs)
            captured["max_positions"] = self.MAX_POSITIONS
            captured["industry_cap"] = self.INDUSTRY_CAP
            return {
                "formal_evidence": {
                    "run_id": "a" * 12,
                    "manifest_sha256": "b" * 64,
                    "persistence": "saved",
                    "lookahead": "passed",
                    "execution_timing": "passed",
                }
            }

    fake = FakeR578()
    monkeypatch.setattr(
        module, "_r659a", lambda: SimpleNamespace(_r578=lambda: fake)
    )

    score_field = module.SCORE_FIELDS["margin_raw_w0p10"]
    module._run_window(
        runtime={},
        service=object(),
        prepared=object(),
        score_field=score_field,
        start=date(2022, 5, 5),
        end=date(2022, 12, 31),
        cost_label="2x",
        label="test",
    )

    assert captured["score_field"] == score_field
    assert captured["sizing"] == "equal"
    assert captured["max_positions"] == module.BASE_MAX_POSITIONS
    assert captured["industry_cap"] == module.BASE_INDUSTRY_CAP
    assert fake.MAX_POSITIONS == 99
    assert fake.INDUSTRY_CAP == 99


def test_r662_standard_validation_is_fixed_frozen() -> None:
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


def test_r662_candidate_binding_matches_r661a_and_factor_set_v5(
    use_portable_v8_config,
) -> None:
    module = _runner()
    use_portable_v8_config(module._r661a())
    binding = module._candidate_binding(ROOT)
    assert binding["candidate_count"] == 3
    assert binding["validation_used_for_selection"] is False
    assert binding["recent_used_for_selection"] is False
    rows = {row["candidate_key"]: row for row in binding["candidates"]}
    assert rows["margin"]["direction"] == "high"
    assert rows["industry"]["direction"] == "low"
    assert rows["inventory"]["direction"] == "low"
    assert rows["inventory"]["coverage_limited"] is True
    assert all(row["factor_set_nominal_weight"] == 0.10 for row in rows.values())
    assert all(row["factor_set_member_fingerprint"] for row in rows.values())
