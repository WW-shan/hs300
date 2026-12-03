"""R577A pair-level gate amendment unit tests."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "research_r577a_pair_level_gate_amendment.py"


def _load_runner():
    if "research_r577a_pair_level_gate_amendment" in sys.modules:
        return sys.modules["research_r577a_pair_level_gate_amendment"]
    spec = importlib.util.spec_from_file_location(
        "research_r577a_pair_level_gate_amendment", SCRIPT
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_runner_declares_contract_and_scope():
    module = _load_runner()
    assert module.RESEARCH_ID == "R577A"
    assert module.RESEARCH_TYPE == "derived_analysis_only"
    assert module.RESEARCH_PREREGISTRATION.endswith("_preregistration.json")
    assert module.PAIR_FDR_Q_MAX == 0.20
    assert module.PROCEED_THRESHOLD == 30
    assert module.NARROW_THRESHOLD == 10


def test_load_r577_pairs_returns_116():
    module = _load_runner()
    pairs = module.load_r577_pairs(module.R577_RESULT)
    assert len(pairs) == 116
    assert all("block_perm_p" in row for row in pairs)


def test_direction_matches_high_and_low():
    module = _load_runner()
    assert module.direction_matches("high_state_better", 0.02) is True
    assert module.direction_matches("high_state_better", -0.02) is False
    assert module.direction_matches("low_state_better", -0.02) is True
    assert module.direction_matches("low_state_better", 0.02) is False
    assert module.direction_matches("unknown", 0.02) is False
    assert module.direction_matches("high_state_better", None) is False


def test_run_study_amends_r577_with_pair_level_gate():
    module = _load_runner()
    payload = module.run_study(module.ROOT)
    assert payload["research_id"] == "R577A"
    assert payload["research_type"] == "derived_analysis_only"
    assert payload["source_count"] == 116
    assert payload["confirmed_count"] == 73
    assert payload["conclusion"] == "admitted_for_research"
    assert payload["recommendation"] == "proceed_to_portfolio_construction"
    assert len(payload["confirmed_finalists"]) == 73
    assert len(payload["rejected_finalists"]) == 43
