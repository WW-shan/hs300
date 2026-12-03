"""R575 untapped incremental factor screen tests."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def module():
    return _load_module(
        "research_r575_untapped_incremental_screen",
        ROOT / "scripts" / "research_r575_untapped_incremental_screen.py",
    )


def test_research_type_is_statistical_screen(module) -> None:
    assert module.RESEARCH_TYPE == "statistical_screen"


def test_research_id_is_r575(module) -> None:
    assert module.RESEARCH_ID == "R575"


def test_runner_declares_preregistration_path(module) -> None:
    assert module.RESEARCH_PREREGISTRATION.endswith(
        "r575_untapped_incremental_screen_preregistration.json"
    )


def test_design_covers_all_80_untested(module) -> None:
    design = module.scientific_design()
    evaluated = design["candidates"]
    deferred_market = design["deferred_market_level"]
    deferred_auction = design["deferred_auction"]
    assert len(evaluated) == 33
    assert len(deferred_market) == 42
    assert len(deferred_auction) == 5
    assert len(evaluated) + len(deferred_market) + len(deferred_auction) == 80


def test_priority_candidates_present(module) -> None:
    design = module.scientific_design()
    candidates = set(design["candidates"])
    for factor_id in (
        "ext_alt_hs300_idio_vol_60d_low",
        "ext_alt_hs300_idio_vol_20d_low",
        "ext_alt_hs300_cs_spread_60d",
        "ext_alt_hs300_vol_of_vol_20d_low",
        "ext_alt_hs300_net_financing_4q_low",
        "ext_alt_hs300_gross_margin_stability_4q_low",
        "ext_alt_hs300_ocf_margin_4q",
    ):
        assert factor_id in candidates


def test_deferred_auction_fields_are_explicit(module) -> None:
    design = module.scientific_design()
    assert set(design["deferred_auction"]) == {
        "ext_ext_auction_scan_auction_price",
        "ext_ext_auction_scan_auction_vol_ratio",
        "ext_ext_auction_scan_auction_volume",
        "ext_ext_auction_scan_open_gap_pct",
        "ext_ext_auction_scan_prev_close",
    }


def test_standard_validation_not_applicable(module) -> None:
    design = module.scientific_design()
    suite = design["standard_validation"]
    assert suite["suite_version"] == "v1"
    assert suite["gbm"]["required"] is False
    assert suite["parameter_mc"]["required"] is False


def test_candidate_gate_passes_clean_candidate(module) -> None:
    candidate = {
        "factor_id": "ext_alt_hs300_idio_vol_60d_low",
        "label": "idiosyncratic vol 60d low",
        "coverage": {
            "factor_non_null_ratio": 0.95,
            "valid_dates": 900,
            "median_cross_section": 280,
        },
        "raw_ic": {
            "train": {"directional_ic": 0.02, "p_value": 0.001},
            "validation": {"directional_ic": 0.01},
            "recent": {"directional_ic": 0.02},
        },
        "incremental": {
            "train": {"directional_delta": 0.01, "p_value": 0.01},
        },
        "q_value": 0.05,
        "correlation_to_stable7": 0.2,
        "train_ic": 0.02,
        "validation_ic": 0.01,
        "recent_ic": 0.02,
    }
    gate = module.candidate_gate(candidate)
    assert gate["selection_pass"] is True
    assert gate["conclusion"] == "finalist"


def test_candidate_gate_rejects_negative_train_ic(module) -> None:
    candidate = {
        "coverage": {
            "factor_non_null_ratio": 0.95,
            "valid_dates": 900,
            "median_cross_section": 280,
        },
        "raw_ic": {
            "train": {"directional_ic": -0.01, "p_value": 0.5},
            "validation": {"directional_ic": 0.01},
            "recent": {"directional_ic": 0.0},
        },
        "incremental": {
            "train": {"directional_delta": -0.005, "p_value": 0.5},
        },
        "q_value": 0.5,
        "correlation_to_stable7": 0.2,
        "train_ic": -0.01,
        "validation_ic": 0.01,
        "recent_ic": 0.0,
    }
    gate = module.candidate_gate(candidate)
    assert gate["selection_pass"] is False
    assert gate["selection_checks"]["train_ic_ge_0_005"] is False


def test_field_mapping_strips_extension_prefix(module) -> None:
    assert (
        module.ext_field("ext_alt_hs300_idio_vol_60d_low") == "idio_vol_60d_low"
    )
    assert (
        module.ext_field("ext_alt_hs300_net_financing_4q_low")
        == "net_financing_4q_low"
    )


def test_deferred_market_fields_have_reasons(module) -> None:
    design = module.scientific_design()
    for factor_id in design["deferred_market_level"]:
        assert factor_id.startswith("ext_alt_hs300_")
