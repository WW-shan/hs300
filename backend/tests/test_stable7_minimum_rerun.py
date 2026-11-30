from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_stable7_minimum_rerun.py"


def _runner():
    spec = importlib.util.spec_from_file_location("stable7_minimum_rerun", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    __import__("sys").modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_runner_freezes_exact_r547_stable7_spec_and_control() -> None:
    module = _runner()
    assert module.RESEARCH_TYPE == "statistical_screen"
    assert module.RESEARCH_ID == "R547-STABLE7-5D-A4"
    assert module.RESEARCH_PREREGISTRATION.endswith(
        "stable7_minimum_5d_rerun_v4_preregistration.json"
    )
    assert module.STABLE7_SPEC == (
        {"family_id": "amount_level", "parameter": 120, "tier": "P2"},
        {"family_id": "bollinger_width", "parameter": 10, "tier": "P2"},
        {"family_id": "dividend_yield_quantile", "parameter": 0.7, "tier": "P4"},
        {"family_id": "fund_holding_ratio_absolute", "parameter": -0.05, "tier": "P3"},
        {"family_id": "max_return", "parameter": 60, "tier": "P2"},
        {"family_id": "turnover_level", "parameter": 120, "tier": "P2"},
        {"family_id": "vol_of_vol", "parameter": 20, "tier": "P1"},
    )
    assert module.CONTROL_FACTORS == ("dividend_yield_absolute", "atr_risk")


def test_screen_gate_never_uses_recent_for_selection() -> None:
    module = _runner()
    passing = module.screen_gate(
        stable7_raw={
            "coverage": {"factor_non_null_ratio": 0.9, "valid_dates": 700},
            "train": {"directional_ic": 0.02, "nw_p": 0.01, "ci_low": 0.005},
            "validation": {"directional_ic": 0.01},
            "recent": {"directional_ic": -0.5},
        },
        stable7_size_neutral={
            "coverage": {"factor_non_null_ratio": 0.9, "valid_dates": 700},
            "train": {"directional_ic": 0.018, "nw_p": 0.02, "ci_low": 0.004},
            "validation": {"directional_ic": 0.008},
        },
        incremental={
            "train": {"directional_delta": 0.006, "nw_p": 0.03, "ci_low": 0.002},
            "validation": {"directional_delta": 0.003},
        },
        q_values={
            "stable7_raw": 0.08,
            "stable7_size_neutral": 0.12,
            "stable7_incremental_vs_control": 0.16,
        },
    )
    assert passing["selection_pass"] is True
    assert passing["recent_is_diagnostic_only"] is True
    assert passing["recent_negative_ignored_for_selection"] is True

    failing = module.screen_gate(
        stable7_raw={
            "coverage": {"factor_non_null_ratio": 0.9, "valid_dates": 700},
            "train": {"directional_ic": 0.02, "nw_p": 0.01, "ci_low": 0.005},
            "validation": {"directional_ic": -0.001},
            "recent": {"directional_ic": 0.9},
        },
        stable7_size_neutral={
            "coverage": {"factor_non_null_ratio": 0.9, "valid_dates": 700},
            "train": {"directional_ic": 0.018, "nw_p": 0.02, "ci_low": 0.004},
            "validation": {"directional_ic": 0.008},
        },
        incremental={
            "train": {"directional_delta": 0.006, "nw_p": 0.03, "ci_low": 0.002},
            "validation": {"directional_delta": 0.003},
        },
        q_values={
            "stable7_raw": 0.08,
            "stable7_size_neutral": 0.12,
            "stable7_incremental_vs_control": 0.16,
        },
    )
    assert failing["selection_pass"] is False
    assert failing["conclusion"] == "rejected"


def test_standard_validation_explicitly_marks_this_as_statistical_only() -> None:
    module = _runner()
    receipt = module.standard_validation_receipt()
    assert receipt["gbm"]["status"] == "not_applicable"
    assert "statistical" in receipt["gbm"]["reason"]
    assert receipt["parameter_mc"]["status"] == "not_applicable"
    assert "frozen" in receipt["parameter_mc"]["reason"]
    design = module.scientific_design()
    assert design["standard_validation"]["suite_version"] == "v1"
    assert design["standard_validation"]["gbm"]["status"] == "not_applicable"
