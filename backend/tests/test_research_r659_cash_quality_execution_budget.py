from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r659_cash_quality_execution_budget.py"


def _runner() -> Any:
    assert RUNNER.is_file(), f"missing R659 runner: {RUNNER}"
    spec = importlib.util.spec_from_file_location(
        "research_r659_cash_quality_execution_budget_test", RUNNER
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_plan_has_four_execution_variants_and_36_new_12_reuse() -> None:
    module = _runner()
    plan = module.run_plan()

    assert plan["base_variant"] == "p10_c3"
    assert set(plan["new_variants"]) == {"p15_c3", "p10_c5", "p15_c5"}
    assert plan["counts"] == {
        "new": 36,
        "reuse": 12,
        "total": 48,
        "per_variant": {
            "p10_c3": 12,
            "p15_c3": 12,
            "p10_c5": 12,
            "p15_c5": 12,
        },
    }
    for variant in module.VARIANT_ORDER:
        rows = [row for row in plan["runs"] if row["variant"] == variant]
        assert len(rows) == 12
        assert sum(row["phase"] == "train_fold" for row in rows) == 3
        assert sum(row["phase"] == "outer" for row in rows) == 9
        assert {row["cost"] for row in rows if row["window"] == "full"} == {
            "2x",
            "3x",
            "5x",
        }


def test_only_max_positions_and_industry_cap_vary() -> None:
    module = _runner()
    specs = {row["variant"]: row for row in module.variant_specs()}

    assert set(specs) == {"p10_c3", "p15_c3", "p10_c5", "p15_c5"}
    assert {
        variant: (row["max_positions"], row["industry_cap"])
        for variant, row in specs.items()
    } == {
        "p10_c3": (10, 3),
        "p15_c3": (15, 3),
        "p10_c5": (10, 5),
        "p15_c5": (15, 5),
    }
    assert specs["p10_c3"]["status"] == "reuse"
    assert all(specs[variant]["status"] == "new" for variant in module.NEW_VARIANTS)

    execution = module.execution_contract()
    assert execution["top_rank"] == 20
    assert execution["max_hold_days"] == 60
    assert execution["stop_loss"] == -0.12
    assert execution["position_sizing"] == "equal"
    assert execution["matching"] == "open_t+1"
    assert execution["leverage"] == "none"
    assert execution["max_exposure_pct"] == 1.0
    assert execution["varying_parameters"] == ["max_positions", "industry_cap"]


def test_score_is_frozen_k7_w1p5_cash_quality_residual_025() -> None:
    module = _runner()
    contract = module.score_contract()

    assert contract["K"] == 7
    assert contract["w_ep"] == 1.5
    assert contract["fallback_w"] == 0.0
    assert contract["cash_quality_weight"] == 0.25
    assert contract["residual_regressor"] == "core_score/100"
    assert contract["residual_min_cross_section"] == 30
    assert contract["source_research_id"] == "R657A"
    assert contract["source_variant"] == module._r657a().REUSE_VARIANT_IDS[1]
    assert contract["score_field"] == module._r657a().SCORE_FIELDS[
        contract["source_variant"]
    ]


def test_output_policy_is_active_null() -> None:
    module = _runner()
    assert module.output_policy() == {
        "active_version": None,
        "orders_generated": False,
        "paper_target_generated": False,
        "production_enabled": False,
    }
    assert module.RESEARCH_TYPE == "diagnostic_simulation"
    assert "R659A" in module.scientific_design()["reuse_policy"]["failure_mode"]


def test_run_window_patches_r578_constants_and_restores_them(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _runner()
    fake_r578 = SimpleNamespace(MAX_POSITIONS=10, INDUSTRY_CAP=3)
    observed: dict[str, Any] = {}

    def fake_run_window(runtime: Any, service: Any, prepared: Any, **kwargs: Any) -> dict[str, Any]:
        observed.update(
            {
                "max_positions": fake_r578.MAX_POSITIONS,
                "industry_cap": fake_r578.INDUSTRY_CAP,
                **kwargs,
            }
        )
        return {
            "formal_evidence": {
                "run_id": "1234567890",
                "manifest_sha256": "a" * 64,
                "persistence": "saved",
                "lookahead": "passed",
                "execution_timing": "passed",
            }
        }

    fake_r578._run_window = fake_run_window
    monkeypatch.setattr(module, "_r578", lambda: fake_r578)
    result = module._run_window(
        runtime={"runtime": True},
        service=object(),
        prepared=object(),
        start=date(2022, 5, 5),
        end=date(2022, 12, 31),
        cost_label="2x",
        label="r659_test",
        max_positions=15,
        industry_cap=5,
    )

    assert result["formal_evidence"]["persistence"] == "saved"
    assert observed["max_positions"] == 15
    assert observed["industry_cap"] == 5
    assert observed["score_field"] == module.score_field()
    assert observed["sizing"] == "equal"
    assert fake_r578.MAX_POSITIONS == 10
    assert fake_r578.INDUSTRY_CAP == 3


def test_run_window_rejects_out_of_grid_budget() -> None:
    module = _runner()
    with pytest.raises(ValueError, match="max_positions"):
        module._run_window(
            runtime={},
            service=object(),
            prepared=object(),
            start=date(2022, 5, 5),
            end=date(2022, 12, 31),
            cost_label="2x",
            label="r659_bad",
            max_positions=12,
            industry_cap=3,
        )
    with pytest.raises(ValueError, match="industry_cap"):
        module._run_window(
            runtime={},
            service=object(),
            prepared=object(),
            start=date(2022, 5, 5),
            end=date(2022, 12, 31),
            cost_label="2x",
            label="r659_bad",
            max_positions=10,
            industry_cap=4,
        )


def test_source_binding_verifies_twelve_r657a_reuse_records() -> None:
    module = _runner()
    binding = module.source_binding(ROOT)

    assert binding["source_research_id"] == "R657A"
    assert binding["source_variant"] == module._r657a().REUSE_VARIANT_IDS[1]
    assert binding["score_field"] == module._r657a().SCORE_FIELDS[
        binding["source_variant"]
    ]
    assert len(binding["manifest_records"]) == 12
    assert len(binding["public_runs"]) == 12
    assert sum(row["phase"] == "outer" for row in binding["manifest_records"]) == 9
    assert sum(row["phase"] == "train_fold" for row in binding["manifest_records"]) == 3
    assert set(binding["score_binding"]) == set(module.all_windows())
    assert all(
        set(row) == {binding["score_field"]}
        for row in binding["score_binding"].values()
    )


def _curve(days: int = 40, *, drift: float = 0.0004) -> list[dict[str, Any]]:
    values = [100.0]
    for index in range(days):
        daily = drift + 0.0007 * ((index % 7) - 3) / 3.0
        values.append(values[-1] * (1.0 + daily))
    return [
        {"date": f"2024-01-{index + 1:02d}", "value": round(value, 8)}
        for index, value in enumerate(values)
    ]


def _fold_run(
    variant: str,
    fold: str,
    *,
    excess: float,
    excess_sharpe: float,
) -> dict[str, Any]:
    curve = _curve()
    return {
        "variant": variant,
        "window": fold,
        "cost": "2x",
        "run_id": f"{variant}{fold}0123456"[-10:],
        "manifest_path": f"backtest_runs/{variant}{fold}0123456"[-10:] + ".json",
        "manifest_sha256": "a" * 64,
        "curve": curve,
        "trades": [],
        "trade_count": 10,
        "stats": {
            "total_return": 0.20,
            "annual_return": 0.20,
            "max_drawdown": -0.10,
        },
        "metrics": {
            "excess_hs300_annual": excess,
            "excess_sharpe": excess_sharpe,
            "comparison": {"hs300_return": 0.0},
        },
    }


def test_selection_uses_return_pareto_then_max_min_excess_sharpe(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _runner()
    fold_excess = {
        "p10_c3": (0.10, 0.001),
        "p15_c3": (0.11, 0.020),
        "p10_c5": (0.08, 0.000),
        "p15_c5": (0.13, -0.010),
    }
    fold_sharpe = {
        "p10_c3": (1.0, 1.0, 1.0),
        "p15_c3": (1.2, 1.3, 1.1),
        "p10_c5": (0.8, 0.8, 0.8),
        "p15_c5": (1.4, 1.0, 1.2),
    }
    all_runs: dict[str, dict[str, Any]] = {}
    for variant in module.VARIANT_ORDER:
        for index, fold in enumerate(module._folds()):
            all_runs[f"{variant}|{fold['id']}|2x"] = _fold_run(
                variant,
                fold["id"],
                excess=fold_excess[variant][0] + index * fold_excess[variant][1],
                excess_sharpe=fold_sharpe[variant][index],
            )
    hs300 = {
        f"2024-01-{index + 1:02d}": 0.0
        for index in range(40)
    }
    monkeypatch.setattr(
        module,
        "_r649c",
        lambda: SimpleNamespace(
            _boundary_aware_newey_west=lambda *args, **kwargs: {"p_value": 0.01}
        ),
    )
    selection, details = module.train_only_selection(all_runs, hs300)

    assert selection["selected_variant"] == "p15_c3"
    assert set(selection["return_pareto_frontier"]) == {"p15_c3", "p15_c5"}
    points = {row["parameter"]: row for row in details["points"]}
    assert points["p15_c3"]["selected"] is True
    assert points["p10_c5"]["three_fold_return_pareto_member"] is False
    assert details["bh_fdr"]["family_size"] == 4


def test_validation_confirmation_is_confirm_only_and_can_fail() -> None:
    module = _runner()
    all_runs = {
        "p10_c3|validation|2x": {
            "metrics": {"excess_hs300_annual": 0.00}
        },
        "p15_c5|validation|2x": {
            "metrics": {"excess_hs300_annual": -0.03}
        },
    }
    selected = {"selected_variant": "p15_c5"}
    failed = module.validation_confirmation(selected, all_runs)
    assert failed["validation_confirmed"] is False
    assert "validation_excess_below_-2pp" in failed["failure_reasons"]
    assert failed["reselect_performed"] is False

    all_runs["p15_c5|validation|2x"]["metrics"]["excess_hs300_annual"] = -0.01
    passed = module.validation_confirmation(selected, all_runs)
    assert passed["validation_confirmed"] is True
    assert passed["selected_minus_base"] == pytest.approx(-0.01)


def test_risk_profile_reports_concentration_and_drawdown_recovery() -> None:
    module = _runner()
    curve = [
        {"date": "2024-01-01", "value": 100.0},
        {"date": "2024-01-02", "value": 120.0},
        {"date": "2024-01-03", "value": 90.0},
        {"date": "2024-02-01", "value": 120.0},
        {"date": "2024-03-01", "value": 180.0},
        {"date": "2024-04-01", "value": 144.0},
        {"date": "2024-05-01", "value": 190.0},
    ]
    run = {
        "variant": "p15_c5",
        "window": "full",
        "cost": "2x",
        "curve": curve,
        "stats": {"total_return": 0.9, "annual_return": 0.9, "max_drawdown": -0.25},
        "trades": [
            {"symbol": "A", "pnl_amount": 50.0, "pnl_pct": 0.10},
            {"symbol": "B", "pnl_amount": 30.0, "pnl_pct": 0.06},
            {"symbol": "C", "pnl_amount": 20.0, "pnl_pct": 0.04},
            {"symbol": "D", "pnl_amount": -100.0, "pnl_pct": -0.20},
        ],
        "trade_count": 4,
    }
    hs300 = {
        "2024-01-01": 0.0,
        "2024-01-02": 0.01,
        "2024-01-03": -0.01,
        "2024-02-01": 0.005,
        "2024-03-01": 0.01,
        "2024-04-01": -0.005,
        "2024-05-01": 0.01,
    }
    profile = module.risk_profile(
        run,
        hs300=hs300,
        industries={"A": "银行", "B": "银行", "C": "非银金融", "D": "电子"},
        start=date(2024, 1, 1),
        end=date(2024, 5, 1),
    )

    assert profile["concentration"]["symbol"]["top1_share"] == pytest.approx(0.5)
    assert profile["concentration"]["symbol"]["top5_share"] == pytest.approx(1.0)
    assert profile["concentration"]["symbol"]["hhi"] == pytest.approx(0.38)
    assert profile["worst_drawdown_episode"]["peak_date"] == "2024-01-02"
    assert profile["worst_drawdown_episode"]["trough_date"] == "2024-01-03"
    assert profile["worst_drawdown_episode"]["recovered"] is True
    assert profile["unrecovered_episode_count"] == 0
    assert profile["monthly_count"] == 5
