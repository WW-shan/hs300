from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path
from typing import ClassVar

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r564b_capital_allocation.py"


def _runner():
    spec = importlib.util.spec_from_file_location("r564b_capital_allocation", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_r564b_declares_frozen_contract() -> None:
    module = _runner()
    assert module.RESEARCH_TYPE == "statistical_screen"
    assert module.RESEARCH_ID == "R564B"
    assert module.HORIZONS == (20, 60)
    assert module.EXPECTED_CANDIDATES == (
        "cf_r564_capital_return",
        "cf_r564_supply_discipline",
        "cf_r564_shareholder_alignment",
        "cf_r564_capital_allocation_additive",
        "cf_r564_capital_allocation_interaction",
    )
    assert module.CAPITAL_RETURN_WEIGHTS == {
        "dividend_growth": 0.45,
        "repurchase": 0.35,
        "dividend_initiation": 0.20,
    }
    assert module.SUPPLY_WEIGHTS == {"equity_supply": 0.55, "net_financing": 0.45}
    assert module.SHAREHOLDER_WEIGHTS == {"holder_ratio": 0.60, "holder_count": 0.40}
    assert module.ADDITIVE_WEIGHTS == {
        "capital_return": 0.40,
        "supply_discipline": 0.35,
        "shareholder_alignment": 0.25,
    }


def test_r564b_loads_five_sidecar_bound_candidates() -> None:
    module = _runner()
    definitions = module.load_candidate_definitions(ROOT)
    assert tuple(definitions) == module.EXPECTED_CANDIDATES
    assert definitions["cf_r564_capital_return"]["kind"] == "composite"
    assert definitions["cf_r564_capital_allocation_interaction"]["kind"] == "interaction"


def test_r564b_capital_return_requires_all_legs_and_uses_rank_percentiles() -> None:
    module = _runner()
    frame = pl.DataFrame(
        {
            "date": [date(2024, 1, 2)] * 4,
            "symbol": ["a", "b", "c", "d"],
            "ext_alt_hs300_dividend_growth_ttm": [1.0, 2.0, 3.0, None],
            "ext_alt_hs300_repurchase_event_60d": [1.0, 2.0, None, 4.0],
            "ext_alt_hs300_dividend_initiation_flag": [1.0, 2.0, 3.0, 4.0],
        }
    )
    result = module.add_capital_return(frame)
    values = result["cf_r564_capital_return"].to_list()
    assert values[0] == pytest.approx(0.25 * (0.45 + 0.35 + 0.20))
    assert values[2] is None
    assert values[3] is None


def test_r564b_supply_discipline_and_shareholder_alignment_require_all_legs() -> None:
    module = _runner()
    supply_frame = pl.DataFrame(
        {
            "date": [date(2024, 1, 2)] * 4,
            "symbol": ["a", "b", "c", "d"],
            "ext_alt_hs300_equity_supply_ratio_180d_low": [1.0, 2.0, 3.0, 4.0],
            "ext_alt_hs300_net_financing_4q_low": [1.0, 2.0, None, 4.0],
        }
    )
    supply = module.add_supply_discipline(supply_frame)
    assert supply["cf_r564_supply_discipline"].to_list()[:2] == pytest.approx(
        [0.25 * (0.55 + 0.45), 0.5 * (0.55 + 0.45)]
    )
    assert supply["cf_r564_supply_discipline"].to_list()[2] is None

    shareholder_frame = pl.DataFrame(
        {
            "date": [date(2024, 1, 2)] * 4,
            "symbol": ["a", "b", "c", "d"],
            "ext_alt_hs300_holder_net_buy_ratio_90d": [1.0, 2.0, None, 4.0],
            "ext_alt_hs300_holder_net_buy_count_90d": [1.0, 2.0, 3.0, 4.0],
        }
    )
    shareholder = module.add_shareholder_alignment(shareholder_frame)
    assert shareholder["cf_r564_shareholder_alignment"].to_list()[:2] == pytest.approx(
        [0.25 * (0.60 + 0.40), 0.5 * (0.60 + 0.40)]
    )
    assert shareholder["cf_r564_shareholder_alignment"].to_list()[2] is None


def test_r564b_additive_uses_component_rank_scores_and_requires_all_legs() -> None:
    module = _runner()
    frame = pl.DataFrame(
        {
            "date": [date(2024, 1, 2)] * 4,
            "symbol": ["a", "b", "c", "d"],
            "cf_r564_capital_return": [1.0, 2.0, 3.0, 4.0],
            "cf_r564_supply_discipline": [1.0, 2.0, None, 4.0],
            "cf_r564_shareholder_alignment": [1.0, 2.0, 3.0, 4.0],
        }
    )
    result = module.add_capital_allocation_additive(frame)
    values = result["cf_r564_capital_allocation_additive"].to_list()
    assert values[0] == pytest.approx(0.25 * (0.40 + 0.35 + 0.25))
    assert values[1] == pytest.approx(0.5 * (0.40 + 0.35 + 0.25))
    assert values[2] is None


def test_r564b_interaction_is_rank_product_and_missing_leg_stays_null() -> None:
    module = _runner()
    frame = pl.DataFrame(
        {
            "date": [date(2024, 1, 2)] * 4,
            "symbol": ["a", "b", "c", "d"],
            "cf_r564_capital_return": [1.0, 2.0, 3.0, 4.0],
            "cf_r564_supply_discipline": [1.0, 2.0, None, 4.0],
        }
    )
    result = module.add_capital_allocation_interaction(frame)
    values = result["cf_r564_capital_allocation_interaction"].to_list()
    assert values[0] == pytest.approx(0.25 * 0.25)
    assert values[1] == pytest.approx(0.5 * 0.5)
    assert values[2] is None


def test_r564b_coverage_reports_minimum_cross_section() -> None:
    module = _runner()
    frame = pl.DataFrame(
        {
            "date": [date(2024, 1, 2)] * 3 + [date(2024, 1, 3)] * 2,
            "cf_r564_capital_return": [1.0, None, 3.0, 4.0, 5.0],
        }
    )
    coverage = module._coverage(frame, "cf_r564_capital_return")
    assert coverage["factor_non_null_ratio"] == pytest.approx(0.8)
    assert coverage["valid_dates"] == 2
    assert coverage["minimum_cross_section"] == 2


def test_r564b_gate_ignores_recent_and_requires_dual_horizon_confirmation() -> None:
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


def test_r564b_fdr_assigns_only_formal_candidates() -> None:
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
    candidates[module.DIVIDEND_GROWTH_CONTROL_ID] = {
        "horizons": {"20": {"incremental": {"train": {"p_value": 0.001}}}}
    }
    module._assign_fdr(candidates)
    assert all(
        row["q_value"] is not None
        for candidate in candidates.values()
        for row in candidate["horizons"].values()
        if candidate is not candidates[module.DIVIDEND_GROWTH_CONTROL_ID]
    )
    assert "q_value" not in candidates[module.DIVIDEND_GROWTH_CONTROL_ID]["horizons"]["20"]


def test_r564b_construction_dominance_uses_primary_60d() -> None:
    module = _runner()
    candidates = {
        "cf_r564_capital_return": {"horizons": {"20": {"train_ic": 0.01, "validation_ic": 0.01}, "60": {"train_ic": 0.01, "validation_ic": 0.01}}},
        "cf_r564_supply_discipline": {"horizons": {"20": {"train_ic": 0.01, "validation_ic": 0.01}, "60": {"train_ic": 0.01, "validation_ic": 0.01}}},
        "cf_r564_shareholder_alignment": {"horizons": {"20": {"train_ic": 0.01, "validation_ic": 0.01}, "60": {"train_ic": 0.01, "validation_ic": 0.01}}},
        "cf_r564_capital_allocation_additive": {"horizons": {"20": {"train_ic": 0.05, "validation_ic": 0.05}, "60": {"train_ic": 0.05, "validation_ic": 0.05}}},
        "cf_r564_capital_allocation_interaction": {"horizons": {"20": {"train_ic": 0.06, "validation_ic": 0.06}, "60": {"train_ic": 0.06, "validation_ic": 0.06}}},
    }
    checks = module.construction_dominance_checks(candidates)
    assert checks["cf_r564_capital_allocation_additive"]["pass"] is True
    assert checks["cf_r564_capital_allocation_interaction"]["pass"] is True
    candidates["cf_r564_capital_allocation_additive"]["horizons"]["60"]["validation_ic"] = 0.07
    checks = module.construction_dominance_checks(candidates)
    assert checks["cf_r564_capital_allocation_interaction"]["pass"] is False


def test_r564b_loads_both_holder_legs_from_the_two_leg_control() -> None:
    module = _runner()
    captured: dict[str, object] = {}

    class FakeR547:
        @staticmethod
        def _add_candidate_sources(panel, definitions):
            captured.update(definitions)
            return panel

    class FakeR530:
        @staticmethod
        def _load_context(_root, _membership):
            class Context:
                prices = None
                extended: ClassVar[dict[str, object]] = {}
            return Context()

    frame = pl.DataFrame(
        {
            "date": [date(2024, 1, 2)] * 2,
            "symbol": ["a", "b"],
            module.DIVIDEND_GROWTH_FIELD: [1.0, 2.0],
            module.REPURCHASE_FIELD: [1.0, 2.0],
            module.DIVIDEND_INITIATION_FIELD: [1.0, 2.0],
            module.EQUITY_SUPPLY_FIELD: [1.0, 2.0],
            module.NET_FINANCING_FIELD: [1.0, 2.0],
            module.HOLDER_RATIO_FIELD: [1.0, 2.0],
            module.HOLDER_COUNT_FIELD: [1.0, 2.0],
            module.BLOCK_TRADE_FIELD: [1.0, 2.0],
        }
    )
    original = module._load_module
    module._load_module = lambda name: FakeR547 if name == "research_r547_incremental_factor_screen" else FakeR530
    try:
        result = module._add_sources(ROOT, frame)
    finally:
        module._load_module = original
    holder_control = captured[module.HOLDER_ALIGNMENT_CONTROL_ID]
    assert set(holder_control["members"]) == {module.HOLDER_RATIO_FIELD, module.HOLDER_COUNT_FIELD}
    assert module.SHAREHOLDER_ID in result.columns


def test_r564b_run_study_evaluates_controls_and_core_as_diagnostic(monkeypatch) -> None:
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
    monkeypatch.setattr(module, "_load_module", lambda name: fake_r547 if name == "research_r547_incremental_factor_screen" else fake_r530)
    result = module.run_study(ROOT)
    assert result == {"candidates": {}}
    assert set(module.EXPECTED_CANDIDATES).issubset(evaluated)
    assert module.CAPITAL_RETURN_CONTROL_ID in evaluated
    assert module.BLOCK_TRADE_CONTROL_ID in evaluated
