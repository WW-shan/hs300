from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r561_dividend_cash_safety.py"


def _runner():
    spec = importlib.util.spec_from_file_location(
        "r561_dividend_cash_safety", RUNNER
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_r561_declares_frozen_contract() -> None:
    module = _runner()
    assert module.RESEARCH_TYPE == "statistical_screen"
    assert module.RESEARCH_ID == "R561B"
    assert module.HORIZONS == (20, 60)
    assert module.JOINT_GATE_QUANTILE == 0.70
    assert module.EXPECTED_CANDIDATES == (
        "cf_r561_cash_safety",
        "cf_r561_dividend",
        "cf_r561_dividend_cash_additive",
        "cf_r561_dividend_cash_gate",
        "cf_r561_dividend_cash_interaction",
    )


def test_r561_loads_five_sidecar_bound_candidates() -> None:
    module = _runner()
    definitions = module.load_candidate_definitions(ROOT)
    assert tuple(sorted(definitions)) == module.EXPECTED_CANDIDATES
    assert definitions["cf_r561_cash_safety"]["kind"] == "composite"
    assert definitions["cf_r561_dividend_cash_interaction"]["kind"] == "interaction"
    assert definitions["cf_r561_dividend_cash_gate"]["kind"] == "threshold"


def test_r561_interaction_is_rank_product_and_missing_leg_stays_null() -> None:
    module = _runner()
    frame = pl.DataFrame(
        {
            "date": [date(2024, 1, 2)] * 4,
            "dividend": [1.0, 2.0, 3.0, None],
            "cash": [10.0, 20.0, None, 40.0],
        }
    )
    result = module.add_interaction_score(
        frame, "dividend", "cash", output_column="interaction"
    )
    values = result["interaction"].to_list()
    # Ranks use only the non-null leg: dividend 1/2/3 -> 1/3, 2/3, 1;
    # cash 10/20/40 -> 1/3, 2/3, 1.
    assert values[0] == pytest.approx((1 / 3) * (1 / 3))
    assert values[1] == pytest.approx((2 / 3) * (2 / 3))
    assert values[2] is None
    assert values[3] is None


def test_r561_joint_gate_requires_both_legs_above_quantile() -> None:
    module = _runner()
    frame = pl.DataFrame(
        {
            "date": [date(2024, 1, 2)] * 10,
            "dividend": list(range(1, 11)),
            "cash": list(reversed(range(1, 11))),
            "additive": [float(i) for i in range(1, 11)],
        }
    )
    result = module.add_joint_gate_score(
        frame,
        additive_column="additive",
        dividend_column="dividend",
        cash_column="cash",
        threshold=0.70,
        output_column="gate",
    )
    # Only dividend=8..10 and cash=8..10 are eligible; those sets do not overlap.
    assert result["gate"].null_count() == 10


def test_r561_standard_gate_ignores_recent_and_requires_significance() -> None:
    module = _runner()
    passing = {
        "coverage": {"factor_non_null_ratio": 0.90, "valid_dates": 800},
        "train_ic": 0.02,
        "validation_ic": 0.01,
        "recent_ic": -0.20,
        "incremental": {
            "train": {"directional_delta": 0.004, "p_value": 0.10}
        },
        "q_value": 0.12,
        "correlation_to_stable7": 0.4,
        "neutralized_ic": {"train": 0.01, "validation": 0.005},
    }
    gate = module._horizon_gate(passing, horizon=60)
    assert gate["pass"] is True
    assert gate["checks"]["recent_ic_positive"] is False
    assert gate["diagnostics"]["recent_is_diagnostic_only"] is True

    failing = {**passing, "incremental": {"train": {"directional_delta": 0.004, "p_value": 0.21}}}
    assert module._horizon_gate(failing, horizon=60)["pass"] is False


def test_r561_interaction_must_beat_both_legs_on_train_and_validation() -> None:
    module = _runner()
    base = {
        "horizons": {
            "20": {"train_ic": 0.01, "validation_ic": 0.01},
            "60": {"train_ic": 0.01, "validation_ic": 0.01},
        }
    }
    candidates = {
        "cf_r561_dividend": base,
        "cf_r561_cash_safety": base,
        "cf_r561_dividend_cash_additive": base,
        "cf_r561_dividend_cash_interaction": {
            "horizons": {
                "20": {"train_ic": 0.02, "validation_ic": 0.02},
                "60": {"train_ic": 0.02, "validation_ic": 0.02},
            }
        },
        "cf_r561_dividend_cash_gate": {
            "horizons": {
                "20": {"train_ic": 0.02, "validation_ic": 0.02},
                "60": {"train_ic": 0.02, "validation_ic": 0.02},
            }
        },
    }
    checks = module.interaction_dominance_checks(candidates)
    assert checks["cf_r561_dividend_cash_interaction"]["pass"] is True
    assert checks["cf_r561_dividend_cash_gate"]["pass"] is True

    candidates["cf_r561_cash_safety"] = {
        "horizons": {
            "20": {"train_ic": 0.03, "validation_ic": 0.03},
            "60": {"train_ic": 0.03, "validation_ic": 0.03},
        }
    }
    checks = module.interaction_dominance_checks(candidates)
    assert checks["cf_r561_dividend_cash_interaction"]["pass"] is False
