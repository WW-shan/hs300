from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path
from typing import ClassVar

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r566_intraday_overnight_structure.py"


def _runner():
    spec = importlib.util.spec_from_file_location("r566_intraday_overnight_structure", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _frame(values: dict[str, list[float | None]]) -> pl.DataFrame:
    height = len(next(iter(values.values())))
    return pl.DataFrame(
        {
            "date": [date(2024, 1, 2)] * height,
            "symbol": [f"s{i}" for i in range(height)],
            "industry_l1": ["A"] * height,
            **values,
        }
    )


def test_r566_declares_frozen_contract() -> None:
    module = _runner()
    assert module.RESEARCH_TYPE == "statistical_screen"
    assert module.RESEARCH_ID == "R566"
    assert module.HORIZONS == (20, 60)
    assert module.EXPECTED_CANDIDATES == (
        "cf_r566_overnight_persistence",
        "cf_r566_intraday_reversal",
        "cf_r566_volume_price_confirmation",
        "cf_r566_return_structure_additive",
        "cf_r566_overnight_confirmation_interaction",
    )
    assert module.CONFIRMATION_WEIGHTS == {"obv_trend": 0.60, "volume_price_corr": 0.40}
    assert module.ADDITIVE_WEIGHTS == {
        "overnight_persistence": 0.35,
        "intraday_reversal": 0.30,
        "volume_price_confirmation": 0.35,
    }


def test_r566_loads_five_sidecar_bound_candidates() -> None:
    module = _runner()
    definitions = module.load_candidate_definitions(ROOT)
    assert tuple(definitions) == module.EXPECTED_CANDIDATES
    assert definitions["cf_r566_return_structure_additive"]["kind"] == "composite"
    assert definitions["cf_r566_overnight_confirmation_interaction"]["kind"] == "interaction"


def test_r566_composite_uses_direction_and_requires_every_leg() -> None:
    module = _runner()
    frame = _frame(
        {
            "overnight_ret_20d": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
            "intraday_ret_20d": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
            "obv_trend_20d": [1.0, 2.0, 3.0, 4.0, 5.0, None],
            "vol_price_corr_20d": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
        }
    )
    confirmation = module.add_volume_price_confirmation(frame)
    expected = 0.60 * (1 / 5) + 0.40 * (1 / 6)
    assert confirmation["cf_r566_volume_price_confirmation"].to_list()[0] == pytest.approx(expected)
    assert confirmation["cf_r566_volume_price_confirmation"].to_list()[5] is None

    additive = module.add_return_structure_additive(
        _frame(
            {
                "cf_r566_overnight_persistence": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
                "cf_r566_intraday_reversal": [1.0, 2.0, 3.0, 4.0, 5.0, None],
                "cf_r566_volume_price_confirmation": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
            }
        )
    )
    assert additive["cf_r566_return_structure_additive"].to_list()[5] is None


def test_r566_interaction_requires_both_sides() -> None:
    module = _runner()
    frame = _frame(
        {
            "cf_r566_overnight_persistence": [1.0, 2.0, 3.0, 4.0, 5.0, None],
            "cf_r566_volume_price_confirmation": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
        }
    )
    result = module.add_overnight_confirmation_interaction(frame)
    values = result["cf_r566_overnight_confirmation_interaction"].to_list()
    assert values[0] == pytest.approx((1 / 5) * (1 / 6))
    assert values[5] is None


def test_r566_coverage_reports_minimum_cross_section() -> None:
    module = _runner()
    frame = pl.DataFrame(
        {
            "date": [date(2024, 1, 2), date(2024, 1, 2), date(2024, 1, 3), date(2024, 1, 3), date(2024, 1, 3)],
            "cf_r566_overnight_persistence": [1.0, None, 3.0, 4.0, 5.0],
        }
    )
    coverage = module._coverage(frame, "cf_r566_overnight_persistence")
    assert coverage["valid_dates"] == 2
    assert coverage["minimum_cross_section"] == 1


def test_r566_event_diagnostics_reads_materialized_horizon_columns() -> None:
    module = _runner()
    frame = pl.DataFrame(
        {
            "date": [date(2024, 1, 2)] * 3,
            "symbol": ["a", "b", "c"],
            "_r566_overnight_return_20d": [0.1, None, 0.0],
            "_r566_overnight_return_60d": [0.1, 0.2, 0.3],
        }
    )
    diagnostics = module.load_event_diagnostics(frame)
    assert set(diagnostics) == {"overnight_return__20d", "overnight_return__60d"}
    assert diagnostics["overnight_return__20d"]["non_null_rows"] == 2
    assert diagnostics["overnight_return__20d"]["non_null_ratio"] == pytest.approx(2 / 3)
    gaps = module._data_gaps({}, diagnostics)
    assert "overnight_return 20d coverage is below the 75% selection threshold" in gaps
    assert "overnight_return 60d coverage is below the 75% selection threshold" not in gaps


def test_r566_gate_ignores_recent_and_requires_both_horizons() -> None:
    module = _runner()
    row = {
        "coverage": {"factor_non_null_ratio": 0.90, "valid_dates": 800, "minimum_cross_section": 30},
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


def test_r566_fdr_assigns_only_formal_candidates() -> None:
    module = _runner()
    candidates = {
        factor_id: {
            "horizons": {
                "20": {"incremental": {"train": {"p_value": p}}},
                "60": {"incremental": {"train": {"p_value": p}}},
            }
        }
        for factor_id, p in zip(module.EXPECTED_CANDIDATES, [0.01, 0.02, 0.03, 0.04, 0.05], strict=True)
    }
    candidates[module.OVERNIGHT_CONTROL_ID] = {
        "horizons": {"20": {"incremental": {"train": {"p_value": 0.001}}}}
    }
    module._assign_fdr(candidates)
    assert all(
        row["q_value"] is not None
        for factor_id, candidate in candidates.items()
        if factor_id != module.OVERNIGHT_CONTROL_ID
        for row in candidate["horizons"].values()
    )
    assert "q_value" not in candidates[module.OVERNIGHT_CONTROL_ID]["horizons"]["20"]


def test_r566_construction_dominance_uses_primary_60d() -> None:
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
    candidates[module.ADDITIVE_ID]["horizons"]["60"] = {"train_ic": 0.05, "validation_ic": 0.05}
    candidates[module.INTERACTION_ID]["horizons"]["60"] = {"train_ic": 0.06, "validation_ic": 0.06}
    checks = module.construction_dominance_checks(candidates)
    assert checks[module.ADDITIVE_ID]["pass"] is True
    assert checks[module.INTERACTION_ID]["pass"] is True
    candidates[module.ADDITIVE_ID]["horizons"]["60"]["validation_ic"] = 0.07
    checks = module.construction_dominance_checks(candidates)
    assert checks[module.INTERACTION_ID]["pass"] is False


def test_r566_run_study_materializes_through_project_evaluators(monkeypatch) -> None:
    module = _runner()
    evaluated: list[str] = []
    materialized: list[str] = []

    def fake_factor_frame(candidate, _parameter, _context):
        materialized.append(candidate.family_id)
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
    assert module.OVERNIGHT_CONTROL_ID in evaluated
    assert {"overnight_return", "intraday_return", "obv_trend", "volume_price_corr"} <= set(materialized)


def test_r566_adds_matching_factor_columns_for_each_horizon() -> None:
    module = _runner()
    columns: dict[str, list[float | None]] = {}
    for family in (
        "overnight_return",
        "intraday_return",
        "obv_trend",
        "volume_price_corr",
        "up_day_ratio",
        "max_return",
        "return_skew",
    ):
        for horizon in module.HORIZONS:
            columns[f"_r566_{family}_{horizon}d"] = [1.0, 2.0, 3.0]
    frame = pl.DataFrame(
        {
            "date": [date(2024, 1, 2)] * 3,
            "symbol": ["a", "b", "c"],
            "industry_l1": ["A"] * 3,
            "log_float_mv": [1.0, 2.0, 3.0],
            **columns,
        }
    )
    result = module._add_sources(ROOT, frame)
    for factor_id in (*module.EXPECTED_CANDIDATES, *module.CONTROL_IDS):
        for horizon in module.HORIZONS:
            assert f"{factor_id}__{horizon}d" in result.columns
