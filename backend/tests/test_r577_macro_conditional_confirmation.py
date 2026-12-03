"""R577 block-permutation confirmation unit tests."""

from __future__ import annotations

import importlib.util
import sys
from datetime import date
from pathlib import Path

import numpy as np
import polars as pl

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "research_r577_macro_conditional_confirmation.py"


def _load_runner():
    if "research_r577_macro_conditional_confirmation" in sys.modules:
        return sys.modules["research_r577_macro_conditional_confirmation"]
    spec = importlib.util.spec_from_file_location(
        "research_r577_macro_conditional_confirmation", SCRIPT
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_runner_declares_contract_and_scope():
    module = _load_runner()
    assert module.RESEARCH_ID == "R577"
    assert module.RESEARCH_TYPE == "statistical_screen"
    assert module.RESEARCH_PREREGISTRATION.endswith("_preregistration.json")
    assert module.PRIMARY_BLOCK_SIZE == 5
    assert module.PERMUTATIONS == 1000
    assert 20 in module.SENSITIVITY_BLOCK_SIZES
    assert 60 in module.SENSITIVITY_BLOCK_SIZES


def test_load_r576_finalists_returns_116_pairs():
    module = _load_runner()
    finalists = module.load_r576_finalists(module.R576_RESULT)
    assert len(finalists) == 116
    assert all("macro_id" in item for item in finalists)
    assert all("factor_id" in item for item in finalists)
    assert all("ic_diff" in item for item in finalists)


def test_make_blocks_splits_mask_into_contiguous_blocks():
    module = _load_runner()
    mask = np.array([0, 0, 1, 1, 1, 0, 0, 1, 0, 1, 1], dtype=bool)
    blocks = module._make_blocks(mask, 3)
    assert len(blocks) == 4
    # First three blocks of size 3, last block of size 2
    assert [len(block) for block in blocks] == [3, 3, 3, 2]
    # Concatenating back gives the original mask
    assert np.array_equal(np.concatenate(blocks), mask)
    # Blocks preserve within-block order
    assert np.array_equal(blocks[0], np.array([0, 0, 1], dtype=bool))
    assert np.array_equal(blocks[1], np.array([1, 1, 0], dtype=bool))
    assert np.array_equal(blocks[2], np.array([0, 1, 0], dtype=bool))
    assert np.array_equal(blocks[3], np.array([1, 1], dtype=bool))


def _synthetic_frame(n: int, *, effect: float, phi: float, seed: int = 7):
    """Build an IC series with AR(1) noise and a state indicator."""
    rng = np.random.default_rng(seed)
    # Persistent state: 3 regimes of roughly n/3 days
    regime_length = max(n // 3, 1)
    high = np.zeros(n, dtype=bool)
    high[regime_length : 2 * regime_length] = True
    # AR(1) noise
    noise = np.zeros(n)
    for i in range(1, n):
        noise[i] = phi * noise[i - 1] + rng.normal(0, 0.02)
    ic_values = effect * high.astype(float) + noise
    dates = pl.date_range(
        date(2022, 1, 3), date(2025, 12, 31), interval="1d", eager=True
    ).to_list()[:n]
    ic = pl.DataFrame({"date": dates, "ic": ic_values})
    states = pl.DataFrame(
        {"date": dates, "_high": high.astype(np.int8), "_threshold": [0.0] * n}
    )
    return ic, states


def test_block_permutation_detects_clear_effect():
    module = _load_runner()
    ic, states = _synthetic_frame(900, effect=0.10, phi=0.0)
    result = module.block_permutation_test(
        ic, states, block_size=5, permutations=500, seed=11
    )
    assert result["pass_sample"] is True
    assert result["ic_diff"] > 0.05
    assert result["block_perm_p"] is not None
    assert result["block_perm_p"] < 0.05


def test_block_permutation_returns_high_p_for_null_effect():
    module = _load_runner()
    ic, states = _synthetic_frame(900, effect=0.0, phi=0.0)
    result = module.block_permutation_test(
        ic, states, block_size=5, permutations=500, seed=13
    )
    assert result["pass_sample"] is True
    # With no true effect, p-value should not be tiny
    assert result["block_perm_p"] is not None
    assert result["block_perm_p"] > 0.10


def test_block_permutation_handles_thin_states():
    module = _load_runner()
    dates = pl.date_range(
        date(2022, 1, 3), date(2022, 3, 1), interval="1d", eager=True
    ).to_list()
    n = len(dates)
    ic = pl.DataFrame({"date": dates, "ic": [0.01] * n})
    high = np.zeros(n, dtype=np.int8)
    high[-3:] = 1
    states = pl.DataFrame(
        {"date": dates, "_high": high, "_threshold": [0.0] * n}
    )
    result = module.block_permutation_test(
        ic, states, block_size=5, permutations=20, seed=1
    )
    assert result["pass_sample"] is False
    assert result["n_high"] == 3


def test_confirmation_gate_requires_same_direction_and_fdr():
    module = _load_runner()
    assert (
        module.confirmation_gate(
            r576_direction="high_state_better",
            r577_ic_diff=0.02,
            block_pair_q=0.10,
            block_macro_q=0.10,
            coverage_ok=True,
            valid_dates_ok=True,
        )
        is True
    )
    # Direction flip is rejected
    assert (
        module.confirmation_gate(
            r576_direction="high_state_better",
            r577_ic_diff=-0.02,
            block_pair_q=0.10,
            block_macro_q=0.10,
            coverage_ok=True,
            valid_dates_ok=True,
        )
        is False
    )
    # Non-significant q is rejected
    assert (
        module.confirmation_gate(
            r576_direction="high_state_better",
            r577_ic_diff=0.02,
            block_pair_q=0.25,
            block_macro_q=0.10,
            coverage_ok=True,
            valid_dates_ok=True,
        )
        is False
    )
