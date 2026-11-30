from __future__ import annotations

import importlib.util
import sys
from datetime import date
from pathlib import Path

import polars as pl

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "repair_alt_event_parity.py"
EVENT_FIELDS = (
    "lhb_net_buy_ratio_20d",
    "lhb_inst_net_buy_ratio_20d",
    "lhb_event_count_20d_low",
    "repurchase_event_60d",
    "block_trade_ratio_20d_low",
    "block_premium_20d",
)


def _module():
    spec = importlib.util.spec_from_file_location("repair_alt_event_parity_contract", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_dense_event_frame_zero_fills_every_declared_field_only() -> None:
    module = _module()
    dates = [date(2024, 1, 2), date(2024, 1, 3)]
    symbols = ["A", "B"]
    lhb = pl.DataFrame(
        {
            "symbol": ["A"],
            "date": [date(2024, 1, 3)],
            "lhb_net_buy_ratio_20d": [1.5],
            "lhb_inst_net_buy_ratio_20d": [0.25],
            "lhb_event_count_20d_low": [-0.5],
        }
    )
    repurchase = pl.DataFrame(
        {"symbol": ["B"], "date": [date(2024, 1, 2)], "repurchase_event_60d": [0.8]}
    )
    block = pl.DataFrame(
        {
            "symbol": ["A"],
            "date": [date(2024, 1, 2)],
            "block_trade_ratio_20d_low": [-0.02],
            "block_premium_20d": [0.03],
        }
    )

    dense = module.dense_event_frame(
        dates,
        symbols,
        {"lhb": lhb, "repurchase": repurchase, "block": block},
    )

    assert dense.columns == ["symbol", "date", *EVENT_FIELDS]
    assert dense.height == 4
    assert dense.select(EVENT_FIELDS).null_count().sum_horizontal().item() == 0
    assert dense.filter(
        (pl.col("symbol") == "B") & (pl.col("date") == date(2024, 1, 2))
    ).row(0, named=True)["repurchase_event_60d"] == 0.8


def test_parity_audit_reports_each_field_and_missing_calendar_dates() -> None:
    module = _module()
    expected = pl.DataFrame(
        {
            "symbol": ["A", "A"],
            "date": [date(2024, 1, 2), date(2024, 1, 3)],
            **{
                field: [1.0, 0.5]
                for field in EVENT_FIELDS
            },
        }
    )
    actual = expected.filter(pl.col("date") == date(2024, 1, 2)).with_columns(
        pl.lit(0.75).alias("block_premium_20d")
    )

    audit = module.audit_event_parity(
        actual,
        expected,
        required_dates=[date(2024, 1, 2), date(2024, 1, 3)],
        observed_dates=[date(2024, 1, 2)],
    )

    assert audit["missing_dates"] == ["2024-01-03"]
    assert set(audit["fields"]) == set(EVENT_FIELDS)
    assert audit["fields"]["lhb_net_buy_ratio_20d"]["mismatch_rows"] == 1
    assert audit["fields"]["block_premium_20d"]["mismatch_rows"] == 2
    assert audit["fields"]["repurchase_event_60d"]["checked_rows"] == 2
