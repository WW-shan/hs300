from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path
from typing import ClassVar

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r565_industry_relative_fundamentals.py"


def _runner():
    spec = importlib.util.spec_from_file_location("r565_industry_relative_fundamentals", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _industry_frame(columns: dict[str, list[float | None]]) -> pl.DataFrame:
    return pl.DataFrame(
        {
            "date": [date(2024, 1, 2)] * 6,
            "symbol": list("abcdef"),
            "industry_l1": ["A"] * 6,
            **columns,
        }
    )


def test_r565_declares_frozen_contract() -> None:
    module = _runner()
    assert module.RESEARCH_TYPE == "statistical_screen"
    assert module.RESEARCH_ID == "R565"
    assert module.HORIZONS == (20, 60)
    assert module.EXPECTED_CANDIDATES == (
        "cf_r565_industry_value",
        "cf_r565_industry_growth",
        "cf_r565_industry_quality",
        "cf_r565_industry_fundamental_additive",
        "cf_r565_industry_value_quality_interaction",
    )
    assert module.VALUE_WEIGHTS == {
        "pb": 0.45,
        "ocf_debt": 0.35,
        "debt": 0.20,
    }
    assert module.GROWTH_WEIGHTS == {
        "revenue": 0.35,
        "net_income": 0.35,
        "gross_margin": 0.30,
    }
    assert module.QUALITY_WEIGHTS == {
        "roe": 0.40,
        "ocf_ni": 0.35,
        "debt": 0.25,
    }


def test_r565_loads_five_sidecar_bound_candidates() -> None:
    module = _runner()
    definitions = module.load_candidate_definitions(ROOT)
    assert tuple(definitions) == module.EXPECTED_CANDIDATES
    assert definitions["cf_r565_industry_value"]["kind"] == "composite"
    assert definitions["cf_r565_industry_value_quality_interaction"]["kind"] == "interaction"


def test_r565_industry_rank_is_within_industry_and_handles_small_groups() -> None:
    module = _runner()
    frame = _industry_frame({"pb_latest": [1.0, 2.0, 3.0, 4.0, 5.0, None]})
    result = module._industry_rank_pct(frame, "pb_latest", "_rank", min_group=5)
    values = result["_rank"].to_list()
    assert values[0] == pytest.approx(1 / 5)
    assert values[4] == pytest.approx(1.0)
    assert values[5] is None
    small = _industry_frame({"pb_latest": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0]}).with_columns(
        pl.lit("B").alias("industry_l1")
    )
    small_rank = module._industry_rank_pct(small, "pb_latest", "_rank", min_group=7)
    assert small_rank["_rank"].to_list() == [None] * 6


def test_r565_industry_value_uses_direction_and_requires_all_legs() -> None:
    module = _runner()
    frame = _industry_frame(
        {
            "pb_latest": [1.0, 2.0, 3.0, 4.0, 5.0, None],
            "ocf_debt": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
            "debt_ratio_latest": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
        }
    )
    result = module.add_industry_value(frame)
    values = result["cf_r565_industry_value"].to_list()
    assert values[0] == pytest.approx(0.45 * (1 - 1 / 5) + 0.35 * (1 / 6) + 0.20 * (1 - 1 / 6))
    assert values[5] is None


def test_r565_growth_and_quality_are_high_good_and_missing_leg_remains_null() -> None:
    module = _runner()
    growth = module.add_industry_growth(
        _industry_frame(
            {
                "revenue_yoy_latest": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
                "net_income_yoy_latest": [1.0, 2.0, 3.0, 4.0, 5.0, None],
                "gross_margin_latest": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
            }
        )
    )
    quality = module.add_industry_quality(
        _industry_frame(
            {
                "roe_latest": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
                "ocf_ni": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
                "debt_ratio_latest": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
            }
        )
    )
    assert growth["cf_r565_industry_growth"].to_list()[5] is None
    assert quality["cf_r565_industry_quality"].to_list()[0] == pytest.approx(
        0.40 * (1 / 6) + 0.35 * (1 / 6) + 0.25 * (1 - 1 / 6)
    )


def test_r565_additive_and_interaction_require_all_components() -> None:
    module = _runner()
    frame = pl.DataFrame(
        {
            "date": [date(2024, 1, 2)] * 6,
            "symbol": list("abcdef"),
            "industry_l1": ["A"] * 6,
            "cf_r565_industry_value": [1.0, 2.0, 3.0, 4.0, 5.0, None],
            "cf_r565_industry_growth": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
            "cf_r565_industry_quality": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
        }
    )
    additive = module.add_industry_fundamental_additive(frame)
    values = additive["cf_r565_industry_fundamental_additive"].to_list()
    assert values[0] == pytest.approx(0.35 * (1 / 5) + 0.35 * (1 / 6) + 0.30 * (1 / 6))
    assert values[5] is None
    interaction = module.add_industry_value_quality_interaction(frame)
    assert interaction["cf_r565_industry_value_quality_interaction"].to_list()[5] is None


def test_r565_coverage_reports_minimum_cross_section() -> None:
    module = _runner()
    frame = pl.DataFrame(
        {
            "date": [date(2024, 1, 2)] * 3 + [date(2024, 1, 3)] * 2,
            "cf_r565_industry_value": [1.0, None, 3.0, 4.0, 5.0],
        }
    )
    coverage = module._coverage(frame, "cf_r565_industry_value")
    assert coverage["factor_non_null_ratio"] == pytest.approx(0.8)
    assert coverage["valid_dates"] == 2
    assert coverage["minimum_cross_section"] == 2


def test_r565_gate_ignores_recent_and_requires_dual_horizon_confirmation() -> None:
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


def test_r565_fdr_assigns_only_formal_candidates() -> None:
    module = _runner()
    candidates = {
        factor_id: {
            "horizons": {
                "20": {"incremental": {"train": {"p_value": p}}},
                "60": {"incremental": {"train": {"p_value": p}}},
            }
        }
        for factor_id, p in zip(
            module.EXPECTED_CANDIDATES, [0.01, 0.02, 0.03, 0.04, 0.05], strict=True
        )
    }
    candidates[module.PB_CONTROL_ID] = {
        "horizons": {"20": {"incremental": {"train": {"p_value": 0.001}}}}
    }
    module._assign_fdr(candidates)
    assert all(
        row["q_value"] is not None
        for candidate in candidates.values()
        for row in candidate["horizons"].values()
        if candidate is not candidates[module.PB_CONTROL_ID]
    )
    assert "q_value" not in candidates[module.PB_CONTROL_ID]["horizons"]["20"]


def test_r565_construction_dominance_uses_primary_60d() -> None:
    module = _runner()
    candidates = {
        "cf_r565_industry_value": {"horizons": {"20": {"train_ic": 0.01, "validation_ic": 0.01}, "60": {"train_ic": 0.01, "validation_ic": 0.01}}},
        "cf_r565_industry_growth": {"horizons": {"20": {"train_ic": 0.01, "validation_ic": 0.01}, "60": {"train_ic": 0.01, "validation_ic": 0.01}}},
        "cf_r565_industry_quality": {"horizons": {"20": {"train_ic": 0.01, "validation_ic": 0.01}, "60": {"train_ic": 0.01, "validation_ic": 0.01}}},
        "cf_r565_industry_fundamental_additive": {"horizons": {"20": {"train_ic": 0.05, "validation_ic": 0.05}, "60": {"train_ic": 0.05, "validation_ic": 0.05}}},
        "cf_r565_industry_value_quality_interaction": {"horizons": {"20": {"train_ic": 0.06, "validation_ic": 0.06}, "60": {"train_ic": 0.06, "validation_ic": 0.06}}},
    }
    checks = module.construction_dominance_checks(candidates)
    assert checks["cf_r565_industry_fundamental_additive"]["pass"] is True
    assert checks["cf_r565_industry_value_quality_interaction"]["pass"] is True
    candidates["cf_r565_industry_fundamental_additive"]["horizons"]["60"]["validation_ic"] = 0.07
    checks = module.construction_dominance_checks(candidates)
    assert checks["cf_r565_industry_value_quality_interaction"]["pass"] is False


def test_r565_run_study_evaluates_controls(monkeypatch) -> None:
    module = _runner()
    evaluated: list[str] = []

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
        {"_load_context": staticmethod(lambda _root, _membership: FakeContext())},
    )
    monkeypatch.setattr(
        module,
        "_load_module",
        lambda name: fake_r547 if name == "research_r547_incremental_factor_screen" else fake_r530,
    )
    result = module.run_study(ROOT)
    assert result == {"candidates": {}}
    assert set(module.EXPECTED_CANDIDATES).issubset(evaluated)
    assert module.PB_CONTROL_ID in evaluated
