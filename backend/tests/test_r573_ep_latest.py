from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r573_ep_latest.py"


def _runner():
    spec = importlib.util.spec_from_file_location("r573_ep_latest", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_r573_declares_frozen_contract() -> None:
    module = _runner()
    assert module.RESEARCH_TYPE == "statistical_screen"
    assert module.RESEARCH_ID == "R573"
    assert module.HORIZONS == (20, 60)
    assert module.EXPECTED_CANDIDATES == ("cf_r573_ep_latest",)
    assert module.CONTROL_IDS == ()


def _financial_metrics(*, eps: float = 2.0) -> pl.DataFrame:
    return pl.DataFrame(
        {
            "symbol": ["600000.SH"],
            "period_end": ["2022-03-31"],
            "announce_date": ["2022-04-30"],
            "eps_basic": [eps],
            "revenue": [100.0],
            "net_income": [20.0],
            "bps": [5.0],
            "roe": [10.0],
            "gross_margin": [30.0],
            "net_margin": [10.0],
            "revenue_yoy": [8.0],
            "net_income_yoy": [6.0],
            "debt_to_asset_ratio": [40.0],
        }
    )


def _write_metrics_root(tmp_path: Path, *, eps: float = 2.0) -> Path:
    path = tmp_path / "financials" / "metrics"
    path.mkdir(parents=True, exist_ok=True)
    _financial_metrics(eps=eps).write_parquet(path / "part.parquet")
    return tmp_path


def test_r573_uses_inverse_price_ratio_in_project_pipeline(tmp_path: Path) -> None:
    from app.backtest.fundamentals import (
        FUNDAMENTAL_FACTOR_NAMES,
        attach_fundamental_factors,
        load_fundamental_snapshot,
    )

    _write_metrics_root(tmp_path)
    assert "ep_latest" in FUNDAMENTAL_FACTOR_NAMES
    snapshot = load_fundamental_snapshot(tmp_path)
    assert snapshot is not None
    panel = pl.DataFrame(
        {
            "symbol": ["600000.SH", "600000.SH", "600000.SH"],
            "date": [date(2022, 4, 29), date(2022, 4, 30), date(2022, 5, 5)],
            "raw_close": [20.0, 20.0, 25.0],
        }
    )
    attached = attach_fundamental_factors(panel, snapshot, ["ep_latest"])
    assert attached["ep_latest"].to_list() == [
        None,
        None,
        pytest.approx(0.08),
    ]


def test_r573_negative_eps_is_preserved(tmp_path: Path) -> None:
    from app.backtest.fundamentals import attach_fundamental_factors, load_fundamental_snapshot

    _write_metrics_root(tmp_path, eps=-2.0)
    snapshot = load_fundamental_snapshot(tmp_path)
    assert snapshot is not None
    panel = pl.DataFrame(
        {
            "symbol": ["600000.SH"],
            "date": [date(2022, 5, 5)],
            "raw_close": [20.0],
        }
    )
    attached = attach_fundamental_factors(panel, snapshot, ["ep_latest"])
    assert attached["ep_latest"].item() == pytest.approx(-0.10)


def test_r573_non_positive_price_is_null(tmp_path: Path) -> None:
    from app.backtest.fundamentals import attach_fundamental_factors, load_fundamental_snapshot

    _write_metrics_root(tmp_path)
    snapshot = load_fundamental_snapshot(tmp_path)
    assert snapshot is not None
    panel = pl.DataFrame(
        {
            "symbol": ["600000.SH"],
            "date": [date(2022, 5, 5)],
            "raw_close": [0.0],
        }
    )
    attached = attach_fundamental_factors(panel, snapshot, ["ep_latest"])
    assert attached["ep_latest"].item() is None


def test_r573_factor_is_registered_as_stock_only_pit() -> None:
    from app.factors.registry import get_factor

    spec = get_factor("ep_latest")
    assert spec is not None
    assert spec.group == "财务"
    assert spec.pit is True
    assert spec.pit_source == "financial_announce"
    assert spec.asset_types == frozenset({"stock"})


def test_r573_candidate_definition_is_draft_and_sidecar_bound() -> None:
    module = _runner()
    definitions = module.load_candidate_definitions(ROOT)
    assert tuple(definitions) == module.EXPECTED_CANDIDATES
    candidate = definitions["cf_r573_ep_latest"]
    assert candidate["kind"] == "single"
    assert candidate["status"] == "draft"
    assert candidate["direction"] == "high"
    assert candidate["members"] == {"ep_latest": 1.0}


def test_r573_uses_strict_t_plus_one_attachment() -> None:
    module = _runner()
    frame = pl.DataFrame(
        {
            "symbol": ["A"],
            "period_end": [date(2022, 3, 31)],
            "ep_latest": [0.08],
            "_announce_ep_latest": [date(2022, 4, 15)],
        }
    )
    prepared = module.ep_latest(frame)
    daily = pl.DataFrame(
        {
            "symbol": ["A", "A", "A"],
            "date": [date(2022, 4, 14), date(2022, 4, 15), date(2022, 4, 18)],
        }
    )
    joined = module.attach_ep_latest(daily, prepared)
    assert joined[module.FACTOR_ID].to_list() == [None, None, pytest.approx(0.08)]


def test_r573_uses_usable_dates_not_single_warmup_day() -> None:
    module = _runner()
    row = {
        "horizon": 60,
        "coverage": {
            "factor_non_null_ratio": 0.95,
            "valid_dates": 600,
            "valid_dates_ge_30": 550,
            "minimum_cross_section": 1,
            "median_cross_section": 230.0,
        },
        "train_ic": 0.01,
        "validation_ic": 0.01,
        "recent_ic": 0.01,
        "incremental": {"train": {"directional_delta": 0.001, "p_value": 0.10}},
        "neutral_ic": {
            "industry_size": {
                "train": {"directional_ic": 0.01},
                "validation": {"directional_ic": 0.01},
            }
        },
        "q_value": 0.10,
        "correlation_to_stable7": 0.20,
    }
    gate = module._horizon_gate(row)
    checks = gate["selection_checks"]
    assert checks["usable_cross_section_dates_ge_500"] is True
    assert checks["median_cross_section_ge_30"] is True
    assert "minimum_cross_section_ge_30" not in checks
