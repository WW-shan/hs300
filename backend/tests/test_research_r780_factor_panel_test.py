from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r780_factor_panel_test.py"


def _runner() -> Any:
    spec = importlib.util.spec_from_file_location("r780_factor_panel_synthetic", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_module_direction_configures_fixed_candidate() -> None:
    runner = _runner()
    module = runner._base_module()
    module._module = runner._module_direction(
        module, "R780", "roe_latest", "static13_cq_roe_latest_low_w0p05", "low"
    )
    arm = module._module()
    assert arm.engine.FACTOR_ID == "roe_latest"
    assert arm.engine.FACTOR_DIRECTION == "low"
    assert pytest.approx(0.05) == arm.engine.CANDIDATE_WEIGHT
    assert arm.engine.VARIANTS == ("static13_cq", "static13_cq_roe_latest_low_w0p05")


def test_low_direction_rank_is_reversed() -> None:
    runner = _runner()
    frame = pl.DataFrame({
        "date": ["2025-01-02"] * 30,
        "symbol": [f"S{i:02d}" for i in range(30)],
        "factor": [float(i) for i in range(30)],
    })
    ranked = frame.with_columns(
        runner.r715.r652._directional_percentile_expr("factor", "low").alias("rank")
    )
    values = ranked.sort("symbol")["rank"].to_list()
    assert values[0] == pytest.approx(1.0)
    assert values[-1] == pytest.approx(0.0)
    assert all(v is not None for v in values)


def test_roe_latest_factor_panel_is_available_and_covered() -> None:
    runner = _runner()
    panel = runner.load_factor_panel("roe_latest")
    assert {"date", "symbol", "roe_latest"}.issubset(panel.columns)
    window = panel.filter(
        pl.col("date").is_between(pl.date(2022, 5, 5), pl.date(2026, 11, 5))
    )
    assert window["roe_latest"].is_not_null().mean() > 0.90


def test_preregistration_payload_does_not_recurse_and_validates() -> None:
    from copy import deepcopy

    from app.factor_research.research_contract import ResearchPreregistration

    runner = _runner()
    template = deepcopy(runner.baseline._verified_template())
    template.update(
        {
            "research_id": "R780",
            "research_type": "diagnostic_simulation",
            "runner": runner.RUNNER,
            "runner_sha256": runner._sha(runner.ROOT / runner.RUNNER),
        }
    )

    class Stub:
        RESEARCH_ID = "R780"
        CONTROL = "static13_cq"
        CANDIDATE = "static13_cq_roe_latest_low_w0p05"
        PLAN = "docs/research-audits/2026-12-17-r780-roe-latest-plan.md"
        PREREG = runner.ROOT / "data/factor_research/research/r780_roe_latest_preregistration.json"

        @staticmethod
        def preregistration_payload(loaded: Any, diagnostics: Any) -> dict[str, Any]:
            return deepcopy(template)

    loaded = {
        "panel": pl.DataFrame(
            {
                "date": [pl.date(2025, 1, 2)],
                "symbol": ["A"],
                "static13_cq": [50.0],
                "static13_cq_roe_latest_low_w0p05": [52.5],
            }
        ),
        "score_binding": {"full": {"static13_cq": "control", "static13_cq_roe_latest_low_w0p05": "candidate"}},
    }
    payload = runner.preregistration_payload(
        Stub(), loaded, {}, "roe_latest", "low", Stub.preregistration_payload
    )
    validated = ResearchPreregistration.model_validate(payload)
    assert validated.research_id == "R780"
    assert validated.parameters["candidate_binding"]["factor_id"] == "roe_latest"


def test_report_uses_research_id_and_candidate() -> None:
    runner = _runner()
    metrics = {
        "selection": {
            "points": [
                {
                    "mean_incremental_excess_annual": 0.01,
                    "compounded_incremental_return": 0.02,
                }
            ]
        },
        "runs": [
            {
                "variant": "static13_cq_roe_latest_low_w0p05",
                "window": "full",
                "cost": "2x",
                "profile": {
                    "annualized_return": 0.20,
                    "annualized_excess": 0.18,
                    "max_drawdown": -0.15,
                    "sharpe": 1.2,
                    "sortino": 1.8,
                    "calmar": 1.1,
                    "avg_win_loss_ratio": 1.9,
                    "profit_factor": 2.5,
                    "win_rate": 0.6,
                },
            }
        ],
    }
    text = runner._report(metrics, "R780A", "roe_latest", "low")
    assert "# R780A roe_latest low raw 0.05" in text
    assert "static13_cq_roe_latest_low_w0p05" in text
