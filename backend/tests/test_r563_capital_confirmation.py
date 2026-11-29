from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path
from typing import ClassVar

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r563_capital_confirmation.py"


def _runner():
    spec = importlib.util.spec_from_file_location("r563_capital_confirmation", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_r563_declares_frozen_contract() -> None:
    module = _runner()
    assert module.RESEARCH_TYPE == "statistical_screen"
    assert module.RESEARCH_ID == "R563"
    assert module.HORIZONS == (20, 60)
    assert module.EXPECTED_CANDIDATES == (
        "cf_r563_lhb_institutional_net_buy",
        "cf_r563_repurchase_event",
        "cf_r563_capital_confirmation_additive",
        "cf_r563_capital_confirmation_interaction",
    )
    assert module.ADDITIVE_WEIGHTS == {
        "lhb": 0.40,
        "repurchase": 0.35,
        "fund_crowding": 0.25,
    }
    assert module.CONFIRMATION_CORE_WEIGHTS == {"lhb": 0.55, "repurchase": 0.45}


def test_r563_loads_four_sidecar_bound_candidates() -> None:
    module = _runner()
    definitions = module.load_candidate_definitions(ROOT)
    assert tuple(definitions) == module.EXPECTED_CANDIDATES
    assert definitions["cf_r563_lhb_institutional_net_buy"]["kind"] == "composite"
    assert definitions["cf_r563_repurchase_event"]["kind"] == "composite"
    assert definitions["cf_r563_capital_confirmation_additive"]["kind"] == "composite"
    assert definitions["cf_r563_capital_confirmation_interaction"]["kind"] == "interaction"


def test_r563_additive_uses_frozen_weights_and_requires_all_legs() -> None:
    module = _runner()
    frame = pl.DataFrame(
        {
            "date": [date(2024, 1, 2)] * 4,
            "symbol": ["a", "b", "c", "d"],
            "ext_alt_hs300_lhb_inst_net_buy_ratio_20d": [1.0, 2.0, 3.0, None],
            "ext_alt_hs300_repurchase_event_60d": [1.0, 2.0, None, 4.0],
            "ext_alt_hs300_fund_holding_ratio_low": [1.0, None, 3.0, 4.0],
        }
    )
    result = module.add_capital_confirmation_additive(frame)
    values = result["cf_r563_capital_confirmation_additive"].to_list()
    assert values[0] == pytest.approx(0.40 * 0.25 + 0.35 * 0.25 + 0.25 * 0.25)
    assert values[1] is None
    assert values[2] is None
    assert values[3] is None


def test_r563_interaction_is_rank_product_and_missing_leg_stays_null() -> None:
    module = _runner()
    frame = pl.DataFrame(
        {
            "date": [date(2024, 1, 2)] * 4,
            "symbol": ["a", "b", "c", "d"],
            "ext_alt_hs300_lhb_inst_net_buy_ratio_20d": [1.0, 2.0, 3.0, 4.0],
            "ext_alt_hs300_repurchase_event_60d": [1.0, 2.0, 3.0, 4.0],
            "ext_alt_hs300_fund_holding_ratio_low": [1.0, 2.0, None, 4.0],
        }
    )
    result = module.add_capital_confirmation_interaction(frame)
    values = result["cf_r563_capital_confirmation_interaction"].to_list()
    assert values[0] == pytest.approx(0.25 * 0.25)
    assert values[1] == pytest.approx((2 / 4) * (2 / 4))
    assert values[2] is None
    assert values[3] == pytest.approx(1.0 * (3 / 4))


def test_r563_event_diagnostics_separate_non_null_and_nonzero_event_rates() -> None:
    module = _runner()
    frame = pl.DataFrame(
        {
            "date": [date(2024, 1, 2)] * 5,
            "symbol": list("abcde"),
            "ext_alt_hs300_lhb_inst_net_buy_ratio_20d": [0.0, 0.0, 1.0, None, 2.0],
            "ext_alt_hs300_repurchase_event_60d": [0.0, 1.0, 0.0, 0.0, None],
            "ext_alt_hs300_fund_holding_ratio_low": [1.0, 2.0, None, 4.0, 5.0],
        }
    )
    diagnostics = module.load_event_diagnostics(frame)
    lhb = diagnostics["ext_alt_hs300_lhb_inst_net_buy_ratio_20d"]
    assert lhb["non_null_ratio"] == pytest.approx(0.8)
    assert lhb["nonzero_event_ratio"] == pytest.approx(0.5)
    assert lhb["nonzero_event_ratio_of_non_null"] == pytest.approx(0.5)
    fund = diagnostics["ext_alt_hs300_fund_holding_ratio_low"]
    assert fund["non_null_ratio"] == pytest.approx(0.8)
    assert fund["interpretation"] == "continuous_score_not_event_indicator"


def test_r563_coverage_reports_minimum_cross_section() -> None:
    module = _runner()
    frame = pl.DataFrame(
        {
            "date": [date(2024, 1, 2)] * 3 + [date(2024, 1, 3)] * 2,
            "cf_r563_repurchase_event": [1.0, None, 3.0, 4.0, 5.0],
        }
    )
    coverage = module._coverage(frame, "cf_r563_repurchase_event")
    assert coverage["factor_non_null_ratio"] == pytest.approx(0.8)
    assert coverage["valid_dates"] == 2
    assert coverage["minimum_cross_section"] == 2


def test_r563_gate_ignores_recent_and_requires_dual_horizon_confirmation() -> None:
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

    candidate = {
        "horizons": {
            "20": {**row, "train_ic": -0.01},
            "60": row,
        }
    }
    candidate_gate = module.candidate_gate(candidate)
    assert candidate_gate["horizon_checks"]["60"]["pass"] is True
    assert candidate_gate["horizon_checks"]["20"]["pass"] is False
    assert candidate_gate["selection_pass"] is False


def test_r563_fdr_assigns_only_formal_candidates() -> None:
    module = _runner()
    candidates = {
        factor_id: {
            "horizons": {
                "20": {"incremental": {"train": {"p_value": p}}},
                "60": {"incremental": {"train": {"p_value": p}}},
            }
        }
        for factor_id, p in zip(module.EXPECTED_CANDIDATES, [0.01, 0.02, 0.03, 0.04], strict=True)
    }
    candidates[module.LOW_FUND_CONTROL_ID] = {
        "horizons": {"20": {"incremental": {"train": {"p_value": 0.001}}}}
    }
    module._assign_fdr(candidates)
    assert all(
        row["q_value"] is not None
        for candidate in candidates.values()
        for row in candidate["horizons"].values()
        if candidate is not candidates[module.LOW_FUND_CONTROL_ID]
    )
    assert "q_value" not in candidates[module.LOW_FUND_CONTROL_ID]["horizons"]["20"]


def test_r563_construction_dominance_requires_train_and_validation() -> None:
    module = _runner()
    candidates = {
        "cf_r563_lhb_institutional_net_buy": {
            "horizons": {
                "20": {"train_ic": 0.02, "validation_ic": 0.02},
                "60": {"train_ic": 0.02, "validation_ic": 0.02},
            }
        },
        "cf_r563_repurchase_event": {
            "horizons": {
                "20": {"train_ic": 0.015, "validation_ic": 0.015},
                "60": {"train_ic": 0.015, "validation_ic": 0.015},
            }
        },
        "cf_r563_capital_confirmation_additive": {
            "horizons": {
                "20": {"train_ic": 0.03, "validation_ic": 0.03},
                "60": {"train_ic": 0.03, "validation_ic": 0.03},
            }
        },
        "cf_r563_capital_confirmation_interaction": {
            "horizons": {
                "20": {"train_ic": 0.04, "validation_ic": 0.04},
                "60": {"train_ic": 0.04, "validation_ic": 0.04},
            }
        },
        module.CORE_ID: {
            "horizons": {
                "20": {"train_ic": 0.025, "validation_ic": 0.025},
                "60": {"train_ic": 0.025, "validation_ic": 0.025},
            }
        },
    }
    checks = module.construction_dominance_checks(candidates)
    assert checks["cf_r563_capital_confirmation_additive"]["pass"] is True
    assert checks["cf_r563_capital_confirmation_interaction"]["pass"] is True

    candidates["cf_r563_capital_confirmation_additive"]["horizons"]["60"]["validation_ic"] = 0.05
    checks = module.construction_dominance_checks(candidates)
    assert checks["cf_r563_capital_confirmation_interaction"]["pass"] is False


def test_r563_formal_candidates_require_core_for_interaction_dominance() -> None:
    module = _runner()
    candidates = {
        factor_id: {
            "horizons": {
                "20": {"train_ic": 0.02, "validation_ic": 0.02},
                "60": {"train_ic": 0.02, "validation_ic": 0.02},
            }
        }
        for factor_id in module.EXPECTED_CANDIDATES
    }
    with pytest.raises(RuntimeError, match="capital-confirmation core"):
        module.construction_dominance_checks(candidates)


def test_r563_run_study_evaluates_core_as_diagnostic_only(monkeypatch) -> None:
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
            "_load_membership": staticmethod(lambda _root: pl.DataFrame({"symbol": ["a"]})),
            "_load_price_panel": staticmethod(
                lambda _root, _membership: pl.DataFrame({"symbol": ["a"]})
            ),
            "_stable_core": staticmethod(
                lambda _root, _context, _membership: pl.DataFrame(
                    {"symbol": ["a"], "date": [date(2024, 1, 2)], "factor_value": [1.0]}
                )
            ),
        },
    )
    fake_r530 = type(
        "FakeR530",
        (),
        {"_load_context": staticmethod(lambda _root, _membership: FakeContext())},
    )
    modules = {
        "research_r547_incremental_factor_screen": fake_r547,
        "research_r530_unified_factor_library_mc": fake_r530,
    }
    monkeypatch.setattr(module, "_load_module", lambda name: modules[name])

    module.run_study(ROOT)

    assert module.CORE_ID in evaluated
    assert module.CORE_ID not in module.EXPECTED_CANDIDATES
    assert module.CORE_ID not in module._select_finalists(
        {module.CORE_ID: {"gate": {"selection_pass": True, "primary_horizon": 60}}}
    )


def test_r563_controls_cannot_become_finalists() -> None:
    module = _runner()
    candidates = {
        "cf_r563_repurchase_event": {"gate": {"selection_pass": True, "primary_horizon": 60}},
        module.LOW_FUND_CONTROL_ID: {"gate": {"selection_pass": True, "primary_horizon": 60}},
        module.LHB_EVENT_CONTROL_ID: {"gate": {"selection_pass": True, "primary_horizon": 60}},
    }
    assert module._select_finalists(candidates) == [
        {"factor_id": "cf_r563_repurchase_event", "primary_horizon": 60}
    ]


def test_r563_data_gaps_report_sub_threshold_fund_coverage() -> None:
    module = _runner()
    candidates = {
        "cf_r563_capital_confirmation_additive": {
            "gate": {
                "horizon_checks": {
                    "60": {
                        "selection_checks": {
                            "coverage_ge_0_75": False,
                            "valid_dates_ge_500": True,
                        }
                    }
                }
            }
        }
    }
    gaps = module._data_gaps(candidates, event_diagnostics={})
    assert any("coverage" in gap.lower() for gap in gaps)


def test_r563_discloses_pre_freeze_exploratory_exposure() -> None:
    module = _runner()
    design = module.scientific_design()
    assert design["pre_freeze_exploratory_ic_observed"] is True
    assert design["blindness_status"] == "not_fully_blind_pre_freeze_ic_observed"
    assert design["protocol_status"] == "confirmatory_with_disclosed_pre_freeze_exposure"
    assert design["execution"]["cost_multiplier"] == 2
    assert design["execution"]["leverage"] == "none"
    assert design["execution"]["max_exposure_pct"] == 1.0
    assert design["output_policy"]["active_version"] is None


def test_r563_declares_project_inputs_and_no_portfolio_claim() -> None:
    module = _runner()
    inputs = module._input_paths(ROOT)
    assert {"membership", "industry", "alt_config", "r547_result", "r543_result", "r530_result"} <= set(inputs)
    design = module.scientific_design()
    assert design["standard_validation"]["gbm"]["status"] == "not_applicable"
    assert design["standard_validation"]["parameter_mc"]["status"] == "not_applicable"
    assert design["output_policy"]["orders_generated"] is False
    assert design["output_policy"]["production_enabled"] is False
