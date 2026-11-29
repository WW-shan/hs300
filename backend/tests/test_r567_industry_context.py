from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path
from typing import ClassVar

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r567_industry_context.py"


def _runner():
    spec = importlib.util.spec_from_file_location("r567_industry_context", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _frame(columns: dict[str, list[float | None]]) -> pl.DataFrame:
    height = len(next(iter(columns.values())))
    return pl.DataFrame(
        {
            "date": [date(2024, 1, 2)] * height,
            "symbol": [f"s{i}" for i in range(height)],
            "industry_l1": ["A"] * height,
            **columns,
        }
    )


def test_r567_declares_frozen_contract() -> None:
    module = _runner()
    assert module.RESEARCH_TYPE == "statistical_screen"
    assert module.RESEARCH_ID == "R567"
    assert module.RESEARCH_PREREGISTRATION == (
        "data/factor_research/research/r567_industry_context_preregistration.json"
    )
    assert module.HORIZONS == (20, 60)
    assert module.EXPECTED_CANDIDATES == (
        "cf_r567_industry_breadth",
        "cf_r567_stock_relative_strength",
        "cf_r567_industry_context_additive",
        "cf_r567_breadth_relative_interaction",
    )
    assert module.ADDITIVE_WEIGHTS == {
        "industry_breadth": 0.5,
        "stock_relative_strength": 0.5,
    }


def test_r567_loads_four_sidecar_bound_candidates() -> None:
    module = _runner()
    definitions = module.load_candidate_definitions(ROOT)
    assert tuple(definitions) == module.EXPECTED_CANDIDATES
    assert definitions["cf_r567_industry_context_additive"]["kind"] == "composite"
    assert definitions["cf_r567_breadth_relative_interaction"]["kind"] == "interaction"


def test_r567_additive_uses_direction_and_requires_every_leg() -> None:
    module = _runner()
    frame = _frame(
        {
            "_r567_industry_breadth_60d": [1.0, 2.0, 3.0, 4.0, 5.0, None],
            "_r567_stock_rel_industry_strength_60d": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
        }
    )
    result = module.add_industry_context_additive(frame, 60)
    values = result[module._factor_column(module.ADDITIVE_ID, 60)].to_list()
    expected = 0.5 * (1 / 5) + 0.5 * (1 / 6)
    assert values[0] == pytest.approx(expected)
    assert values[5] is None


def test_r567_interaction_requires_both_sides() -> None:
    module = _runner()
    frame = _frame(
        {
            "_r567_industry_breadth_60d": [1.0, 2.0, 3.0, 4.0, 5.0, None],
            "_r567_stock_rel_industry_strength_60d": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
        }
    )
    result = module.add_breadth_relative_interaction(frame, 60)
    values = result[module._factor_column(module.INTERACTION_ID, 60)].to_list()
    assert values[0] == pytest.approx((1 / 5) * (1 / 6))
    assert values[5] is None


def test_r567_pit_industry_mapping_does_not_use_future_effective_date() -> None:
    module = _runner()
    frame = pl.DataFrame(
        {
            "symbol": ["a", "a", "a"],
            "date": [date(2024, 1, 2), date(2024, 1, 3), date(2024, 1, 4)],
            "close": [1.0, 2.0, 3.0],
        }
    )
    industry = pl.DataFrame(
        {
            "symbol": ["a", "a"],
            "effective_date": [date(2024, 1, 2), date(2024, 1, 4)],
            "industry_pit": ["A", "B"],
        }
    )
    mapped = module.map_pit_industry(frame, industry)
    assert mapped["industry_l1"].to_list() == ["A", "A", "B"]


def test_r567_coverage_reports_minimum_cross_section() -> None:
    module = _runner()
    frame = pl.DataFrame(
        {
            "date": [date(2024, 1, 2)] * 3 + [date(2024, 1, 3)] * 2,
            "cf_r567_industry_breadth": [1.0, None, 3.0, 4.0, 5.0],
        }
    )
    coverage = module._coverage(frame, "cf_r567_industry_breadth")
    assert coverage["factor_non_null_ratio"] == pytest.approx(0.8)
    assert coverage["valid_dates"] == 2
    assert coverage["minimum_cross_section"] == 2


def test_r567_gate_ignores_recent_and_requires_dual_horizon_confirmation() -> None:
    module = _runner()
    row = {
        "coverage": {
            "factor_non_null_ratio": 0.90,
            "valid_dates": 800,
            "minimum_cross_section": 30,
        },
        "train_ic": 0.02,
        "validation_ic": 0.01,
        "recent_ic": -0.20,
        "incremental": {"train": {"directional_delta": 0.004, "p_value": 0.10}},
        "q_value": 0.12,
        "correlation_to_stable7": 0.4,
    }
    gate = module._horizon_gate(row, horizon=60)
    assert gate["pass"] is True
    assert gate["checks"]["recent_ic_positive"] is False
    assert gate["diagnostics"]["recent_is_diagnostic_only"] is True
    candidate = {"horizons": {"20": {**row, "train_ic": -0.01}, "60": row}}
    candidate_gate = module.candidate_gate(candidate)
    assert candidate_gate["horizon_checks"]["60"]["pass"] is True
    assert candidate_gate["horizon_checks"]["20"]["pass"] is False
    assert candidate_gate["selection_pass"] is False


def test_r567_fdr_assigns_only_formal_candidates() -> None:
    module = _runner()
    candidates = {
        factor_id: {
            "horizons": {
                "20": {"incremental": {"train": {"p_value": p}}},
                "60": {"incremental": {"train": {"p_value": p}}},
            }
        }
        for factor_id, p in zip(
            module.EXPECTED_CANDIDATES, [0.01, 0.02, 0.03, 0.04], strict=True
        )
    }
    candidates[module.MOMENTUM_CONTROL_ID] = {
        "horizons": {"20": {"incremental": {"train": {"p_value": 0.001}}}}
    }
    module._assign_fdr(candidates)
    assert all(
        row["q_value"] is not None
        for candidate in candidates.values()
        for row in candidate["horizons"].values()
        if candidate is not candidates[module.MOMENTUM_CONTROL_ID]
    )
    assert "q_value" not in candidates[module.MOMENTUM_CONTROL_ID]["horizons"]["20"]


def test_r567_construction_dominance_uses_primary_60d() -> None:
    module = _runner()
    candidates = {
        factor_id: {
            "horizons": {
                "20": {"train_ic": 0.01, "validation_ic": 0.01},
                "60": {"train_ic": 0.01, "validation_ic": 0.01},
            }
        }
        for factor_id in module.EXPECTED_CANDIDATES
    }
    candidates[module.ADDITIVE_ID]["horizons"]["60"] = {
        "train_ic": 0.05,
        "validation_ic": 0.05,
    }
    candidates[module.INTERACTION_ID]["horizons"]["60"] = {
        "train_ic": 0.06,
        "validation_ic": 0.06,
    }
    checks = module.construction_dominance_checks(candidates)
    assert checks[module.ADDITIVE_ID]["pass"] is True
    assert checks[module.INTERACTION_ID]["pass"] is True
    candidates[module.ADDITIVE_ID]["horizons"]["60"]["validation_ic"] = 0.07
    checks = module.construction_dominance_checks(candidates)
    assert checks[module.INTERACTION_ID]["pass"] is False


def test_r567_run_study_materializes_through_project_p3_evaluators(monkeypatch) -> None:
    module = _runner()
    evaluated: list[str] = []
    materialized: list[tuple[str, str]] = []

    def fake_factor_frame(candidate, _parameter, _context):
        materialized.append((candidate.family_id, candidate.source_tier))
        return pl.DataFrame(
            {
                "symbol": ["a"],
                "date": [date(2024, 1, 2)],
                "factor_value": [1.0],
            }
        )

    def fake_evaluate(factor_id, _base, _panel, _horizon):
        evaluated.append(factor_id)
        return {}

    monkeypatch.setattr(module, "_verify_binding", lambda _root: None)
    monkeypatch.setattr(module, "_add_sources", lambda _root, panel: panel)
    monkeypatch.setattr(module, "add_horizon_returns", lambda panel, _h: panel)
    monkeypatch.setattr(module, "_evaluate_horizon", fake_evaluate)
    monkeypatch.setattr(module, "build_payload", lambda **_kwargs: {"candidates": {}})

    class FakeContext:
        prices = None
        extended: ClassVar[dict[str, object]] = {}

    fake_r547 = type(
        "FakeR547",
        (),
        {
            "_load_membership": staticmethod(lambda _root: pl.DataFrame()),
            "_load_price_panel": staticmethod(lambda _root, _membership: pl.DataFrame()),
            "_stable_core": staticmethod(
                lambda _root, _context, _membership: pl.DataFrame(
                    {"symbol": [], "date": [], "factor_value": []}
                )
            ),
        },
    )
    fake_r530 = type(
        "FakeR530",
        (),
        {
            "_load_context": staticmethod(lambda _root, _membership: FakeContext()),
            "_factor_frame": staticmethod(fake_factor_frame),
            "Candidate": type(
                "Candidate",
                (),
                {
                    "__init__": lambda self, **kwargs: self.__dict__.update(kwargs),
                },
            ),
        },
    )
    monkeypatch.setattr(
        module,
        "_load_module",
        lambda name: fake_r547 if name == "research_r547_incremental_factor_screen" else fake_r530,
    )
    result = module.run_study(ROOT)
    assert result == {"candidates": {}}
    assert set(module.EXPECTED_CANDIDATES).issubset(evaluated)
    assert module.MOMENTUM_CONTROL_ID in evaluated
    assert module.RPS_CONTROL_ID in evaluated
    assert {
        ("industry_breadth", "P3"),
        ("stock_rel_industry_strength", "P3"),
        ("industry_momentum", "P3"),
        ("industry_rps", "P3"),
    } <= set(materialized)


def test_r567_controls_cannot_become_finalists() -> None:
    module = _runner()
    candidates = {
        factor_id: {
            "horizons": {"20": {}, "60": {}},
            "gate": {"selection_pass": True, "primary_horizon": 60},
        }
        for factor_id in (*module.EXPECTED_CANDIDATES, *module.CONTROL_IDS)
    }
    finalists = module._select_finalists(candidates)
    assert {row["factor_id"] for row in finalists} == set(module.EXPECTED_CANDIDATES)
