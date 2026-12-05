"""R576 macro conditional IC screen unit tests."""

from __future__ import annotations

import importlib.util
import sys
from datetime import date
from pathlib import Path

import numpy as np
import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "research_r576_macro_conditional_ic.py"


def _load_runner():
    if "research_r576_macro_conditional_ic" in sys.modules:
        return sys.modules["research_r576_macro_conditional_ic"]
    spec = importlib.util.spec_from_file_location(
        "research_r576_macro_conditional_ic", SCRIPT
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_runner_declares_contract_and_scope():
    module = _load_runner()
    assert module.RESEARCH_ID == "R576"
    assert module.RESEARCH_TYPE == "statistical_screen"
    assert module.RESEARCH_PREREGISTRATION.endswith("_preregistration.json")
    assert len(module.MACROS) == 27
    assert len(module.CANDIDATES) >= 10


def test_state_frame_uses_t_minus_one_and_training_median():
    module = _load_runner()
    dates = [date(2022, 1, 3), date(2022, 1, 4), date(2022, 1, 5), date(2022, 1, 6)]
    macro = pl.DataFrame(
        {
            "date": dates,
            "macro_x": [1.0, 2.0, 3.0, 4.0],
        }
    )
    start = date(2022, 1, 3)
    end = date(2022, 1, 6)
    states = module.state_frame(
        macro,
        "macro_x",
        start=start,
        train_end=end,
        minimum_dates=1,
    )
    values = states.sort("date")["_state_value"].to_list()
    # T-1 shift: first row is null, then 1, 2, 3
    assert values[0] is None
    assert values[1:] == [1.0, 2.0, 3.0]
    high = states.sort("date")["_high"].to_list()
    # training median over shifted values 1,2,3 is 2; > 2 => high
    assert high[0] is None
    assert high[1] == 0
    assert high[2] == 0
    assert high[3] == 1


def test_conditional_test_separates_states_and_returns_permutation_p():
    module = _load_runner()
    rng = np.random.default_rng(7)
    n = 600
    low_ic = rng.normal(0.00, 0.05, n // 2)
    high_ic = rng.normal(0.06, 0.05, n // 2)
    dates = pl.date_range(
        date(2022, 1, 3), date(2024, 6, 30), interval="1d", eager=True
    ).to_list()[:n]
    ic = pl.DataFrame(
        {
            "date": dates,
            "ic": np.concatenate([low_ic, high_ic]),
        }
    )
    state_values = [0] * (n // 2) + [1] * (n // 2)
    states = pl.DataFrame(
        {
            "date": dates,
            "_high": state_values,
            "_threshold": [0.0] * n,
        }
    )
    result = module.conditional_test(
        ic,
        states,
        minimum_dates=50,
        permutations=200,
        seed=11,
    )
    assert result["pass_sample"] is True
    assert result["n_low"] == n // 2
    assert result["n_high"] == n // 2
    assert result["mean_ic_high"] > result["mean_ic_low"]
    assert result["ic_diff"] > 0.03
    assert result["perm_p"] is not None
    assert result["perm_p"] < 0.05


def test_conditional_test_returns_data_gap_for_thin_states():
    module = _load_runner()
    dates = pl.date_range(
        date(2022, 1, 3), date(2022, 1, 12), interval="1d", eager=True
    ).to_list()
    ic = pl.DataFrame({"date": dates, "ic": [0.01] * len(dates)})
    states = pl.DataFrame(
        {
            "date": dates,
            "_high": [0] * 8 + [1] * 2,
            "_threshold": [0.0] * len(dates),
        }
    )
    result = module.conditional_test(
        ic,
        states,
        minimum_dates=5,
        permutations=20,
        seed=1,
    )
    assert result["pass_sample"] is False
    assert result["n_high"] == 2


def test_pair_gate_requires_diff_and_fdr():
    module = _load_runner()
    passing = module.pair_gate(
        n_low=300,
        n_high=300,
        ic_diff=0.02,
        pair_q=0.05,
        macro_q=0.10,
        coverage_ok=True,
        valid_dates_ok=True,
    )
    assert passing is True
    failing_q = module.pair_gate(
        n_low=300,
        n_high=300,
        ic_diff=0.02,
        pair_q=0.25,
        macro_q=0.10,
        coverage_ok=True,
        valid_dates_ok=True,
    )
    assert failing_q is False
    failing_diff = module.pair_gate(
        n_low=300,
        n_high=300,
        ic_diff=0.001,
        pair_q=0.05,
        macro_q=0.10,
        coverage_ok=True,
        valid_dates_ok=True,
    )
    assert failing_diff is False


def test_state_frame_rejects_symbol_level_panel():
    module = _load_runner()
    macro = pl.DataFrame(
        {
            "symbol": ["000001.SZ", "000002.SZ", "000001.SZ", "000002.SZ"],
            "date": [
                date(2022, 1, 3),
                date(2022, 1, 3),
                date(2022, 1, 4),
                date(2022, 1, 4),
            ],
            "macro_x": [1.0, 2.0, 3.0, 4.0],
        }
    )
    with pytest.raises(ValueError, match="symbol-level panel"):
        module.state_frame(
            macro,
            "macro_x",
            start=date(2022, 1, 3),
            train_end=date(2022, 1, 4),
            minimum_dates=1,
        )


def test_state_frame_rejects_duplicate_dates_without_symbol():
    module = _load_runner()
    macro = pl.DataFrame(
        {
            "date": [date(2022, 1, 3), date(2022, 1, 3)],
            "macro_x": [1.0, 2.0],
        }
    )
    with pytest.raises(ValueError, match="duplicate dates"):
        module.state_frame(
            macro,
            "macro_x",
            start=date(2022, 1, 3),
            train_end=date(2022, 1, 3),
            minimum_dates=1,
        )


def test_state_frame_accepts_unique_date_level_panel():
    module = _load_runner()
    macro = pl.DataFrame(
        {
            "date": [
                date(2022, 1, 3),
                date(2022, 1, 4),
                date(2022, 1, 5),
                date(2022, 1, 6),
            ],
            "macro_x": [1.0, 2.0, 3.0, 4.0],
        }
    )
    states = module.state_frame(
        macro,
        "macro_x",
        start=date(2022, 1, 3),
        train_end=date(2022, 1, 6),
        minimum_dates=1,
    )
    assert states.height == 4
    assert states["date"].n_unique() == states.height
    assert states["_threshold"].to_list() == [2.0] * states.height
