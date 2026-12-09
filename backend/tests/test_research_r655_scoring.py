from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path

import polars as pl

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r655_state_conditioned_reuse.py"


def _runner():
    spec = importlib.util.spec_from_file_location(
        "research_r655_state_conditioned_reuse",
        RUNNER,
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_fixed_state_frame_uses_t_minus_one_and_missing_is_off() -> None:
    module = _runner()
    macro = pl.DataFrame(
        {
            "date": [
                date(2025, 1, 2),
                date(2025, 1, 3),
                date(2025, 1, 6),
                date(2025, 1, 7),
            ],
            "market_breadth_above_ma20": [0.40, 0.60, None, 0.49],
            "qvix_z_252": [-1.0, 1.0, None, 0.2],
        }
    )
    liq = module._fixed_state_frame(
        macro,
        "market_breadth_above_ma20",
        threshold=0.50,
        direction="low",
    )
    merton = module._fixed_state_frame(
        macro,
        "qvix_z_252",
        threshold=0.0,
        direction="high",
    )

    assert liq["_state_value"].to_list() == [None, 0.40, 0.60, None]
    assert liq["_state_on"].to_list() == [0, 1, 0, 0]
    assert merton["_state_value"].to_list() == [None, -1.0, 1.0, None]
    assert merton["_state_on"].to_list() == [0, 0, 1, 0]
    assert liq["_threshold"].unique().to_list() == [0.50]
    assert merton["_threshold"].unique().to_list() == [0.0]


def _score_frame(
    *,
    liq_on: int,
    merton_on: int,
    liq_rank: float | None = 0.9,
    merton_rank: float | None = 0.8,
) -> pl.DataFrame:
    return pl.DataFrame(
        {
            "date": [date(2025, 1, 3)],
            "symbol": ["s"],
            "_n_active": [7],
            "_fallback": [False],
            "_core_numerator": [1.0],
            "_core_denominator": [2.0],
            "_r654_rank_ep_raw": [0.5],
            "_r655_state_liq_on": [liq_on],
            "_r655_state_merton_on": [merton_on],
            "_r655_rank_liq_residual": [liq_rank],
            "_r655_rank_merton_residual": [merton_rank],
        }
    )


def test_state_off_or_missing_keeps_exact_base_score() -> None:
    module = _runner()
    out, diagnostics = module._materialize_state_variant_scores(
        _score_frame(liq_on=0, merton_on=0)
    )
    expected = (1.0 + 1.5 * 0.5) / (2.0 + 1.5) * 100.0
    for field in module._constants()["score_fields"].values():
        assert abs(out[field][0] - expected) < 1e-12
    assert out["r655_liq_breadth_low_score"][0] == out["r655_base_ref_score"][0]
    assert out["r655_merton_qvix_high_score"][0] == out["r655_base_ref_score"][0]
    assert out["r655_liq_merton_combo_score"][0] == out["r655_base_ref_score"][0]
    assert diagnostics["off_or_missing_weight_zero"] is True


def test_state_on_adds_nonnegative_w0p10_terms() -> None:
    module = _runner()
    out, _ = module._materialize_state_variant_scores(
        _score_frame(liq_on=1, merton_on=1)
    )
    base = (1.0 + 0.75) / 3.5 * 100.0
    liq = (1.0 + 0.75 + 0.1 * 0.9) / 3.6 * 100.0
    merton = (1.0 + 0.75 + 0.1 * 0.8) / 3.6 * 100.0
    combo = (1.0 + 0.75 + 0.09 + 0.08) / 3.7 * 100.0

    assert abs(out["r655_base_ref_score"][0] - base) < 1e-12
    assert abs(out["r655_liq_breadth_low_score"][0] - liq) < 1e-12
    assert abs(out["r655_merton_qvix_high_score"][0] - merton) < 1e-12
    assert abs(out["r655_liq_merton_combo_score"][0] - combo) < 1e-12


def test_state_on_with_null_rank_skips_term() -> None:
    module = _runner()
    out, _ = module._materialize_state_variant_scores(
        _score_frame(liq_on=1, merton_on=1, liq_rank=None, merton_rank=None)
    )
    base = out["r655_base_ref_score"][0]
    assert out["r655_liq_breadth_low_score"][0] == base
    assert out["r655_merton_qvix_high_score"][0] == base
    assert out["r655_liq_merton_combo_score"][0] == base


def test_state_overlap_is_diagnostic_only() -> None:
    module = _runner()
    frame = pl.DataFrame(
        {
            "date": [
                date(2022, 5, 5),
                date(2022, 5, 6),
                date(2022, 5, 9),
                date(2022, 5, 10),
            ],
            "_r655_state_liq_on": [1, 1, 0, 0],
            "_r655_state_merton_on": [1, 0, 1, 0],
        }
    )
    result = module._state_overlap_diagnostics(
        frame,
        start=date(2022, 5, 5),
        end=date(2022, 5, 10),
    )
    assert result["sessions"] == 4
    assert result["liquidity_on"] == 2
    assert result["merton_on"] == 2
    assert result["both_on"] == 1
    assert result["both_off"] == 1
    assert result["diagnostic_only"] is True
    assert result["hard_gate"] is False
