from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r562_industry_relative_expectation_regime.py"


def _runner():
    spec = importlib.util.spec_from_file_location(
        "r562_industry_relative_expectation_regime", RUNNER
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_r562_declares_frozen_contract() -> None:
    module = _runner()
    assert module.RESEARCH_TYPE == "statistical_screen"
    assert module.RESEARCH_ID == "R562"
    assert module.HORIZONS == (20, 60)
    assert module.EXPECTED_CANDIDATES == (
        "cf_r562_industry_relative_expectation",
        "cf_r562_expectation_cash_interaction",
        "cf_r562_regime_adaptive_expectation_cash",
    )
    assert module.EXPECTATION_WEIGHTS == {"change": 0.65, "level": 0.35}
    assert module.MINIMUM_INDUSTRY_SIZE == 3


def test_r562_loads_three_sidecar_bound_candidates() -> None:
    module = _runner()
    definitions = module.load_candidate_definitions(ROOT)
    assert set(definitions) == set(module.EXPECTED_CANDIDATES)
    assert tuple(definitions) == module.EXPECTED_CANDIDATES
    assert definitions["cf_r562_industry_relative_expectation"]["kind"] == "composite"
    assert definitions["cf_r562_expectation_cash_interaction"]["kind"] == "interaction"
    assert definitions["cf_r562_regime_adaptive_expectation_cash"]["kind"] == "regime"


def test_r562_uses_canonical_project_expectation_columns() -> None:
    module = _runner()
    frame = pl.DataFrame(
        {
            "date": [date(2024, 1, 2)] * 3,
            "industry_l1": ["large"] * 3,
            "ext_alt_hs300_analyst_rating_change_20d": [1.0, 2.0, 3.0],
            "ext_alt_hs300_analyst_rating_score_20d": [10.0, 20.0, 30.0],
        }
    )
    market = module.add_market_relative_expectation(frame)
    industry = module.add_industry_relative_expectation(frame)
    assert market["cf_r562_market_relative_expectation_control"].to_list() == [
        pytest.approx(1 / 3),
        pytest.approx(2 / 3),
        pytest.approx(1.0),
    ]
    assert industry["cf_r562_industry_relative_expectation"].to_list() == [
        pytest.approx(1 / 3),
        pytest.approx(2 / 3),
        pytest.approx(1.0),
    ]


def test_r562_industry_ranks_use_minimum_three_and_market_fallback() -> None:
    module = _runner()
    frame = pl.DataFrame(
        {
            "date": [date(2024, 1, 2)] * 6,
            "symbol": ["a", "b", "c", "d", "e", "f"],
            "industry_l1": ["large", "large", "large", "small", "small", "other"],
            "ext_alt_hs300_analyst_rating_change_20d": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
            "ext_alt_hs300_analyst_rating_score_20d": [10.0, 20.0, 30.0, 40.0, 50.0, 60.0],
        }
    )
    result = module.add_industry_relative_expectation(frame)
    score = result["cf_r562_industry_relative_expectation"].to_list()
    # Large industry uses within-industry percentiles: 1/3, 2/3, 1.
    assert score[0] == pytest.approx(0.65 * (1 / 3) + 0.35 * (1 / 3))
    assert score[1] == pytest.approx(0.65 * (2 / 3) + 0.35 * (2 / 3))
    assert score[2] == pytest.approx(1.0)
    # Small groups fall back to all-market percentiles: 4/6, 5/6, 1.
    assert score[3] == pytest.approx(0.65 * (4 / 6) + 0.35 * (4 / 6))
    assert score[4] == pytest.approx(0.65 * (5 / 6) + 0.35 * (5 / 6))
    assert score[5] == pytest.approx(1.0)
    assert result["_r562_industry_rank_used"].to_list() == [True, True, True, False, False, False]


def test_r562_industry_ranking_keeps_missing_legs_null() -> None:
    module = _runner()
    frame = pl.DataFrame(
        {
            "date": [date(2024, 1, 2)] * 3,
            "symbol": ["a", "b", "c"],
            "industry_l1": ["large"] * 3,
            "ext_alt_hs300_analyst_rating_change_20d": [1.0, None, 3.0],
            "ext_alt_hs300_analyst_rating_score_20d": [10.0, 20.0, None],
        }
    )
    result = module.add_industry_relative_expectation(frame)
    # Both legs have fewer than three valid names in the industry, so the
    # fallback uses all-market percentiles; missing legs remain null.
    assert result["cf_r562_industry_relative_expectation"].to_list() == [0.5, None, None]


def test_r562_market_control_uses_daily_percentiles_and_keeps_nulls() -> None:
    module = _runner()
    frame = pl.DataFrame(
        {
            "date": [date(2024, 1, 2)] * 4,
            "ext_alt_hs300_analyst_rating_change_20d": [1.0, 2.0, 3.0, None],
            "ext_alt_hs300_analyst_rating_score_20d": [10.0, 20.0, None, 40.0],
        }
    )
    result = module.add_market_relative_expectation(frame)
    values = result["cf_r562_market_relative_expectation_control"].to_list()
    assert values[0] == pytest.approx((1 / 3) * 0.65 + (1 / 3) * 0.35)
    assert values[1] == pytest.approx((2 / 3) * 0.65 + (2 / 3) * 0.35)
    assert values[2] is None
    assert values[3] is None


def test_r562_additive_control_is_equal_weight_percentile_blend() -> None:
    module = _runner()
    frame = pl.DataFrame(
        {
            "date": [date(2024, 1, 2)] * 4,
            "cf_r562_industry_relative_expectation": [1.0, 2.0, 3.0, None],
            "cf_r560_cash_quality_safety": [10.0, 20.0, None, 40.0],
        }
    )
    result = module.add_expectation_cash_additive(frame)
    values = result["cf_r562_expectation_cash_additive"].to_list()
    assert values[0] == pytest.approx(0.5 * (1 / 3) + 0.5 * (1 / 3))
    assert values[1] == pytest.approx(0.5 * (2 / 3) + 0.5 * (2 / 3))
    assert values[2] is None
    assert values[3] is None


def test_r562_expectation_diagnostics_report_fallback_ratio() -> None:
    module = _runner()
    frame = pl.DataFrame(
        {
            "date": [date(2024, 1, 2)] * 6,
            "symbol": ["a", "b", "c", "d", "e", "f"],
            "industry_l1": ["large", "large", "large", "small", "small", "other"],
            "ext_alt_hs300_analyst_rating_change_20d": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
            "ext_alt_hs300_analyst_rating_score_20d": [10.0, 20.0, 30.0, 40.0, 50.0, 60.0],
        }
    )
    result = module.add_industry_relative_expectation(frame)
    diagnostics = module.expectation_rank_diagnostics(result)
    assert diagnostics["industry_rank_ratio"] == pytest.approx(0.5)
    assert diagnostics["market_fallback_ratio"] == pytest.approx(0.5)
    assert diagnostics["valid_industry_groups"] == 1


def test_r562_interaction_is_rank_product_and_missing_leg_stays_null() -> None:
    module = _runner()
    frame = pl.DataFrame(
        {
            "date": [date(2024, 1, 2)] * 4,
            "cf_r562_industry_relative_expectation": [1.0, 2.0, 3.0, None],
            "cf_r560_cash_quality_safety": [10.0, 20.0, None, 40.0],
        }
    )
    result = module.add_expectation_cash_interaction(frame)
    values = result["cf_r562_expectation_cash_interaction"].to_list()
    assert values[0] == pytest.approx((1 / 3) * (1 / 3))
    assert values[1] == pytest.approx((2 / 3) * (2 / 3))
    assert values[2] is None
    assert values[3] is None


def test_r562_regime_weights_are_frozen() -> None:
    module = _runner()
    assert module.regime_weights("strong") == {"expectation": 0.75, "cash_safety": 0.25}
    assert module.regime_weights("lean_strong") == {"expectation": 0.75, "cash_safety": 0.25}
    assert module.regime_weights("range") == {"expectation": 0.60, "cash_safety": 0.40}
    assert module.regime_weights("weak") == {"expectation": 0.35, "cash_safety": 0.65}
    assert module.regime_weights("lean_weak") == {"expectation": 0.35, "cash_safety": 0.65}
    assert module.regime_weights("unknown") is None


def test_r562_regime_adaptation_uses_previous_trading_day_state() -> None:
    module = _runner()
    frame = pl.DataFrame(
        {
            "date": [date(2024, 1, 2), date(2024, 1, 3)],
            "symbol": ["a", "a"],
            "cf_r562_industry_relative_expectation": [0.2, 0.2],
            "cf_r560_cash_quality_safety": [0.8, 0.8],
        }
    )
    regime = pl.DataFrame(
        {
            "date": [date(2024, 1, 2), date(2024, 1, 3)],
            "state": ["strong", "weak"],
        }
    )
    result = module.add_regime_adaptive_expectation_cash(frame, regime)
    values = result["cf_r562_regime_adaptive_expectation_cash"].to_list()
    # 2024-01-02 has no prior state and must be null. 2024-01-03 uses 01-02 strong.
    assert values[0] is None
    assert values[1] == pytest.approx(0.75 * 0.2 + 0.25 * 0.8)


def test_r562_regime_missing_state_is_null_not_filled() -> None:
    module = _runner()
    frame = pl.DataFrame(
        {
            "date": [date(2024, 1, 2), date(2024, 1, 3), date(2024, 1, 4)],
            "symbol": ["a", "a", "a"],
            "cf_r562_industry_relative_expectation": [0.2, 0.2, None],
            "cf_r560_cash_quality_safety": [0.8, None, 0.8],
        }
    )
    regime = pl.DataFrame(
        {
            "date": [date(2024, 1, 2), date(2024, 1, 4)],
            "state": ["range", "strong"],
        }
    )
    result = module.add_regime_adaptive_expectation_cash(frame, regime)
    assert result["cf_r562_regime_adaptive_expectation_cash"].to_list() == [None, None, None]


def test_r562_declares_project_inputs_and_standard_validation_receipt() -> None:
    module = _runner()
    inputs = module._input_paths(ROOT)
    assert "membership" in inputs
    assert "industry" in inputs
    assert "regime" in inputs
    assert "metrics" in inputs
    assert "cash_flow" in inputs
    design = module.scientific_design()
    assert design["standard_validation"] == {
        "schema_version": 1,
        "suite_version": "v1",
        "gbm": {
            "required": False,
            "status": "not_applicable",
            "reason": "Statistical factor screen produces no portfolio path",
        },
        "parameter_mc": {
            "required": False,
            "status": "not_applicable",
            "reason": "Factor formulas are frozen before evaluation",
        },
    }
    assert design["execution"]["cost_multiplier"] == 2
    assert design["execution"]["leverage"] == "none"
    assert design["execution"]["max_exposure_pct"] == 1.0


def test_r562_discloses_pre_freeze_exploratory_exposure() -> None:
    module = _runner()
    design = module.scientific_design()
    assert design["pre_freeze_exploratory_ic_observed"] is True
    assert design["blindness_status"] == "not_fully_blind_pre_freeze_ic_observed"
    assert design["protocol_status"] == "confirmatory_with_disclosed_pre_freeze_exposure"


def test_r562_source_loader_does_not_materialize_empty_cash_placeholder() -> None:
    module = _runner()
    source = Path(module.__file__).read_text(encoding="utf-8")
    assert '{"id": CASH_SAFETY_ID, "members": {}}' not in source
    assert "load_cash_safety_frame" in source


def test_r562_control_candidates_are_not_eligible_for_selection() -> None:
    module = _runner()
    assert module.MARKET_CONTROL_ID not in module.EXPECTED_CANDIDATES
    assert module.ADDITIVE_ID not in module.EXPECTED_CANDIDATES


def test_r562_standard_gate_ignores_recent_and_requires_significance() -> None:
    module = _runner()
    passing = {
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
        "neutralized_ic": {"train": 0.01, "validation": 0.005},
    }
    gate = module._horizon_gate(passing, horizon=60)
    assert gate["pass"] is True
    assert gate["checks"]["recent_ic_positive"] is False
    assert gate["diagnostics"]["recent_is_diagnostic_only"] is True
    assert gate["checks"]["minimum_cross_section_ge_30"] is True

    failing = {
        **passing,
        "incremental": {"train": {"directional_delta": 0.004, "p_value": 0.21}},
    }
    assert module._horizon_gate(failing, horizon=60)["pass"] is False


def test_r562_standard_gate_requires_thirty_names_each_day() -> None:
    module = _runner()
    row = {
        "coverage": {
            "factor_non_null_ratio": 0.90,
            "valid_dates": 800,
            "minimum_cross_section": 10,
        },
        "train_ic": 0.02,
        "validation_ic": 0.01,
        "recent_ic": 0.01,
        "incremental": {"train": {"directional_delta": 0.004, "p_value": 0.10}},
        "q_value": 0.12,
        "correlation_to_stable7": 0.4,
        "neutralized_ic": {"train": 0.01, "validation": 0.005},
    }
    gate = module._horizon_gate(row, horizon=60)
    assert gate["checks"]["minimum_cross_section_ge_30"] is False
    assert gate["pass"] is False


def test_r562_frozen_preregistration_satisfies_project_contract(monkeypatch, tmp_path: Path) -> None:
    from app.factor_research.research_contract import ResearchPreregistration

    module = _runner()
    for _name, source in module._input_paths(module.ROOT).items():
        target = tmp_path / source.relative_to(module.ROOT)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"input")
    candidate_root = tmp_path / module.CANDIDATE_ROOT.relative_to(module.ROOT)
    candidate_root.mkdir(parents=True, exist_ok=True)
    for factor_id in module.EXPECTED_CANDIDATES:
        source = module.CANDIDATE_ROOT / f"{factor_id}.json"
        (candidate_root / source.name).write_bytes(source.read_bytes())
    alt_root = tmp_path / "data" / "ext_data" / "alt_hs300" / "timeseries"
    alt_root.mkdir(parents=True, exist_ok=True)
    (alt_root / "date=2024-01-02").mkdir()
    (alt_root / "date=2024-01-02" / "part.parquet").write_bytes(b"ext")
    monkeypatch.setattr(module, "PREREG", tmp_path / module.RESEARCH_PREREGISTRATION)
    monkeypatch.setattr(module, "DATA", tmp_path / "data")
    module.freeze_preregistration(tmp_path)
    parsed = ResearchPreregistration.model_validate_json(
        (tmp_path / module.RESEARCH_PREREGISTRATION).read_text(encoding="utf-8")
    )
    assert parsed.research_type == "statistical_screen"
    assert parsed.execution.matching == "signal_close_to_horizon_close_return"
    assert parsed.execution.cost_multiplier == 2
    assert parsed.execution.leverage == "none"
    assert parsed.execution.max_exposure_pct == 1.0
    assert parsed.parameters["regime_timing"] == "previous_trading_day_state"
    assert parsed.parameters["standard_validation"]["parameter_mc"]["status"] == "not_applicable"


def test_r562_twenty_day_confirmation_is_required_for_selection() -> None:
    module = _runner()
    candidate = {
        "horizons": {
            "20": {
                "coverage": {
                    "factor_non_null_ratio": 0.90,
                    "valid_dates": 800,
                    "minimum_cross_section": 30,
                },
                "train_ic": -0.01,
                "validation_ic": 0.01,
                "incremental": {"train": {"directional_delta": 0.001, "p_value": 0.10}},
                "q_value": 0.10,
                "correlation_to_stable7": 0.2,
            },
            "60": {
                "coverage": {
                    "factor_non_null_ratio": 0.90,
                    "valid_dates": 800,
                    "minimum_cross_section": 30,
                },
                "train_ic": 0.02,
                "validation_ic": 0.01,
                "incremental": {"train": {"directional_delta": 0.004, "p_value": 0.10}},
                "q_value": 0.10,
                "correlation_to_stable7": 0.2,
            },
        }
    }
    gate = module.candidate_gate(candidate)
    assert gate["horizon_checks"]["60"]["pass"] is True
    assert gate["horizon_checks"]["20"]["pass"] is False
    assert gate["diagnostics"]["twenty_day_confirmation"] is False
    assert gate["selection_pass"] is False


def test_r562_control_candidates_cannot_become_finalists() -> None:
    module = _runner()
    candidates = {
        "cf_r562_industry_relative_expectation": {
            "gate": {"selection_pass": True, "primary_horizon": 60}
        },
        module.MARKET_CONTROL_ID: {
            "gate": {"selection_pass": True, "primary_horizon": 60}
        },
        module.ADDITIVE_ID: {
            "gate": {"selection_pass": True, "primary_horizon": 60}
        },
    }
    assert module._select_finalists(candidates) == [
        {"factor_id": "cf_r562_industry_relative_expectation", "primary_horizon": 60}
    ]


def test_r562_construction_dominance_requires_train_and_validation() -> None:
    module = _runner()
    candidates = {
        "cf_r562_industry_relative_expectation": {
            "horizons": {
                "20": {"train_ic": 0.02, "validation_ic": 0.02},
                "60": {"train_ic": 0.02, "validation_ic": 0.02},
            }
        },
        "cf_r562_market_relative_expectation_control": {
            "horizons": {
                "20": {"train_ic": 0.01, "validation_ic": 0.01},
                "60": {"train_ic": 0.01, "validation_ic": 0.01},
            }
        },
        "cf_r562_expectation_cash_interaction": {
            "horizons": {
                "20": {"train_ic": 0.03, "validation_ic": 0.03},
                "60": {"train_ic": 0.03, "validation_ic": 0.03},
            }
        },
        "cf_r562_expectation_cash_additive": {
            "horizons": {
                "20": {"train_ic": 0.02, "validation_ic": 0.02},
                "60": {"train_ic": 0.02, "validation_ic": 0.02},
            }
        },
        "cf_r562_regime_adaptive_expectation_cash": {
            "horizons": {
                "20": {"train_ic": 0.04, "validation_ic": 0.04},
                "60": {"train_ic": 0.04, "validation_ic": 0.04},
            }
        },
    }
    checks = module.construction_dominance_checks(candidates)
    assert checks["cf_r562_industry_relative_expectation"]["pass"] is True
    assert checks["cf_r562_expectation_cash_interaction"]["pass"] is True
    assert checks["cf_r562_regime_adaptive_expectation_cash"]["pass"] is True

    candidates["cf_r562_expectation_cash_additive"] = {
        "horizons": {
            "20": {"train_ic": 0.05, "validation_ic": 0.05},
            "60": {"train_ic": 0.05, "validation_ic": 0.05},
        }
    }
    checks = module.construction_dominance_checks(candidates)
    assert checks["cf_r562_regime_adaptive_expectation_cash"]["pass"] is False


def test_r562_dominance_is_fail_closed_when_metrics_are_missing() -> None:
    module = _runner()
    candidates = {
        "cf_r562_industry_relative_expectation": {
            "horizons": {
                "20": {"train_ic": 0.02, "validation_ic": None},
                "60": {"train_ic": 0.02, "validation_ic": 0.02},
            }
        },
        "cf_r562_market_relative_expectation_control": {
            "horizons": {
                "20": {"train_ic": 0.01, "validation_ic": 0.01},
                "60": {"train_ic": 0.01, "validation_ic": 0.01},
            }
        },
        "cf_r562_expectation_cash_interaction": {
            "horizons": {
                "20": {"train_ic": 0.03, "validation_ic": 0.03},
                "60": {"train_ic": 0.03, "validation_ic": 0.03},
            }
        },
        "cf_r562_expectation_cash_additive": {
            "horizons": {
                "20": {"train_ic": 0.02, "validation_ic": 0.02},
                "60": {"train_ic": 0.02, "validation_ic": 0.02},
            }
        },
        "cf_r562_regime_adaptive_expectation_cash": {
            "horizons": {
                "20": {"train_ic": 0.04, "validation_ic": 0.04},
                "60": {"train_ic": 0.04, "validation_ic": 0.04},
            }
        },
    }
    checks = module.construction_dominance_checks(candidates)
    assert checks["cf_r562_industry_relative_expectation"]["pass"] is False


def test_r562_negative_knowledge_records_twenty_day_confirmation_failure() -> None:
    module = _runner()
    candidates = {
        "cf_r562_industry_relative_expectation": {
            "gate": {
                "selection_pass": False,
                "horizon_checks": {
                    "20": {"selection_checks": {"validation_ic_positive": False}},
                    "60": {"selection_checks": {}},
                },
            }
        }
    }
    messages = module._negative_knowledge(candidates, [])
    assert any("20-day confirmation" in message for message in messages)


def test_r562_data_gap_check_ignores_controls() -> None:
    module = _runner()
    control_id = module.MARKET_CONTROL_ID
    candidates = {
        "cf_r562_industry_relative_expectation": {
            "gate": {
                "horizon_checks": {
                    "60": {
                        "selection_checks": {
                            "coverage_ge_0_75": True,
                            "valid_dates_ge_500": True,
                        }
                    }
                }
            }
        },
        control_id: {
            "gate": {
                "horizon_checks": {
                    "60": {
                        "selection_checks": {
                            "coverage_ge_0_75": False,
                            "valid_dates_ge_500": False,
                        }
                    }
                }
            }
        },
    }
    assert module._data_gaps(candidates) == []
