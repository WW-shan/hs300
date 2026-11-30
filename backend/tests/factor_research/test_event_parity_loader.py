from __future__ import annotations

from datetime import date
from pathlib import Path

import polars as pl

from app.factor_research.extended_parameter_data import load_existing_ext_factors


def _write(root: Path, **columns) -> None:
    target = root / "date=2024-01-02" / "part.parquet"
    target.parent.mkdir(parents=True)
    pl.DataFrame({"symbol": ["A"], **columns}).write_parquet(target)


def test_versioned_full_table_precedes_event_overlay_and_original(tmp_path: Path) -> None:
    original = tmp_path / "ext_data" / "alt_hs300" / "timeseries"
    overlay = (
        tmp_path
        / "ext_data"
        / "alt_hs300_event_parity_2026_11_30"
        / "timeseries"
    )
    versioned = (
        tmp_path
        / "ext_data"
        / "alt_hs300_v2_2026_11_30"
        / "timeseries"
    )
    _write(original, lhb_net_buy_ratio_20d=[9.0], dividend_yield=[0.03])
    _write(overlay, lhb_net_buy_ratio_20d=[1.0], dividend_yield=[999.0])
    _write(versioned, lhb_net_buy_ratio_20d=[2.0], dividend_yield=[0.02])

    loaded = load_existing_ext_factors(
        tmp_path,
        {
            "ext_alt_hs300_lhb_net_buy_ratio_20d": "lhb_net_buy_ratio_20d",
            "ext_alt_hs300_dividend_yield": "dividend_yield",
        },
    )

    row = loaded.row(0, named=True)
    assert row["date"] == date(2024, 1, 2)
    assert row["ext_alt_hs300_lhb_net_buy_ratio_20d"] == 2.0
    assert row["ext_alt_hs300_dividend_yield"] == 0.02


def test_event_overlay_is_used_when_full_version_is_absent(tmp_path: Path) -> None:
    original = tmp_path / "ext_data" / "alt_hs300" / "timeseries"
    overlay = (
        tmp_path
        / "ext_data"
        / "alt_hs300_event_parity_2026_11_30"
        / "timeseries"
    )
    _write(original, lhb_net_buy_ratio_20d=[9.0], dividend_yield=[0.03])
    _write(overlay, lhb_net_buy_ratio_20d=[1.0], dividend_yield=[999.0])

    loaded = load_existing_ext_factors(
        tmp_path,
        {
            "ext_alt_hs300_lhb_net_buy_ratio_20d": "lhb_net_buy_ratio_20d",
            "ext_alt_hs300_dividend_yield": "dividend_yield",
        },
    )

    row = loaded.row(0, named=True)
    assert row["ext_alt_hs300_lhb_net_buy_ratio_20d"] == 1.0
    assert row["ext_alt_hs300_dividend_yield"] == 0.03
