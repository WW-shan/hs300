from __future__ import annotations

import builtins
import importlib.util
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/preflight_r806_share_filter.py"


def _module() -> Any:
    spec = importlib.util.spec_from_file_location("r806_share_filter_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _shares(rows: list[dict[str, Any]]) -> pl.DataFrame:
    return pl.DataFrame(
        rows,
        schema={
            "symbol": pl.String,
            "change_date": pl.Date,
            "notice_date": pl.Date,
            "listing_date": pl.Date,
            "total_shares": pl.Float64,
            "float_shares": pl.Float64,
        },
    )


def test_import_does_not_read_inputs_or_import_research_runtime(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original_import = builtins.__import__

    def guarded_import(name: str, *args: Any, **kwargs: Any) -> Any:
        if name.startswith(("app.", "research_", "preflight_r802_")):
            raise AssertionError(f"runtime import during module import: {name}")
        return original_import(name, *args, **kwargs)

    def blocked(*_args: Any, **_kwargs: Any) -> None:
        raise AssertionError("input I/O during module import")

    monkeypatch.setattr(builtins, "__import__", guarded_import)
    monkeypatch.setattr(Path, "read_bytes", blocked)
    monkeypatch.setattr(Path, "read_text", blocked)
    monkeypatch.setattr(pl, "read_parquet", blocked)
    assert _module().WINDOWS == ("f1", "f2", "f3", "train", "validation", "recent", "full")


def test_total_share_pit_uses_latest_known_change_and_ignores_late_stale_rows() -> None:
    module = _module()
    events = _shares(
        [
            {
                "symbol": "A",
                "change_date": date(2024, 1, 1),
                "notice_date": date(2024, 1, 1),
                "listing_date": date(2020, 1, 1),
                "total_shares": 100.0,
                "float_shares": None,
            },
            {
                "symbol": "A",
                "change_date": date(2024, 1, 5),
                "notice_date": date(2024, 1, 10),
                "listing_date": date(2020, 1, 1),
                "total_shares": 200.0,
                "float_shares": 150.0,
            },
            {
                "symbol": "A",
                "change_date": date(2024, 1, 3),
                "notice_date": date(2024, 1, 12),
                "listing_date": date(2020, 1, 1),
                "total_shares": 150.0,
                "float_shares": 120.0,
            },
            {
                "symbol": "B",
                "change_date": date(2024, 1, 1),
                "notice_date": None,
                "listing_date": date(2020, 1, 1),
                "total_shares": 999.0,
                "float_shares": 500.0,
            },
        ]
    ).reverse()
    members = pl.DataFrame(
        {
            "symbol": ["A", "A", "A", "A", "B"],
            "date": [
                date(2024, 1, 4),
                date(2024, 1, 10),
                date(2024, 1, 11),
                date(2024, 1, 13),
                date(2024, 1, 13),
            ],
        }
    )

    result = module.attach_total_shares(members, events)

    assert result["total_shares"].to_list() == [100.0, 100.0, 200.0, 200.0, None]
    assert result["share_pit_date"].to_list() == [
        date(2024, 1, 1),
        date(2024, 1, 1),
        date(2024, 1, 10),
        date(2024, 1, 10),
        None,
    ]


def test_total_share_attachment_rejects_duplicate_member_days() -> None:
    module = _module()
    members = pl.DataFrame(
        {"symbol": ["A", "A"], "date": [date(2024, 1, 2)] * 2}
    )
    with pytest.raises(ValueError, match="duplicate"):
        module.attach_total_shares(members, _shares([]))


def test_shared_filter_comparison_counts_member_day_cap_changes() -> None:
    module = _module()
    from app.backtest.matrix import build_market_data_matrix

    day = date(2024, 1, 2)
    base = build_market_data_matrix(
        pl.DataFrame(
            {
                "symbol": ["A", "B"],
                "date": [day, day],
                "open": [10.0, 10.0],
                "high": [10.0, 10.0],
                "low": [10.0, 10.0],
                "close": [10.0, 10.0],
                "raw_close": [10.0, 10.0],
                "total_shares": [None, None],
            }
        ),
        field_columns={"total_shares", "raw_close"},
    )
    populated = module.with_total_shares(
        base,
        np.asarray([[1_000_000_000.0, 50_000_000.0]], dtype=np.float64),
    )
    membership = np.asarray([[True, True]])

    report = module.compare_filters(
        base,
        populated,
        membership,
        {"enabled": True, "market_cap_min": 1_000_000_000.0},
    )

    assert report["member_days"] == 2
    # Missing shares now fail closed; adding PIT shares makes only the valid
    # above-threshold member eligible.
    assert report["base_eligible_member_days"] == 0
    assert report["share_eligible_member_days"] == 1
    assert report["excluded_by_share_filter_member_days"] == 0
    assert report["eligibility_widened_member_days"] == 1
    assert report["total_shares_valid_member_days"] == 2


def test_shared_filter_comparison_uses_actual_shares_without_vendor_unit_scaling() -> None:
    module = _module()
    from app.backtest.matrix import build_market_data_matrix

    market = build_market_data_matrix(
        pl.DataFrame(
            {
                "symbol": ["A"],
                "date": [date(2024, 1, 2)],
                "open": [10.0],
                "high": [10.0],
                "low": [10.0],
                "close": [10.0],
                "raw_close": [10.0],
                "total_shares": [None],
            }
        ),
        field_columns={"total_shares"},
    )
    populated = module.with_total_shares(market, np.asarray([[50_000_000.0]]))
    result = module.compare_filters(
        market,
        populated,
        np.asarray([[True]]),
        {"enabled": True, "market_cap_min": 1_000_000_000.0},
    )
    assert result["base_eligible_member_days"] == 0
    assert result["share_eligible_member_days"] == 0
    assert result["excluded_by_share_filter_member_days"] == 0


def test_all_r802_windows_are_required_for_summary() -> None:
    module = _module()
    data = {name: {} for name in module.WINDOWS[:-1]}
    with pytest.raises(ValueError, match="seven R802 windows"):
        module.validate_window_reports(data)


def test_conflicting_total_shares_on_identical_pit_key_fail_closed() -> None:
    module = _module()
    events = _shares(
        [
            {
                "symbol": "A",
                "change_date": date(2024, 1, 5),
                "notice_date": date(2024, 1, 10),
                "listing_date": date(2020, 1, 1),
                "total_shares": 100.0,
                "float_shares": 80.0,
            },
            {
                "symbol": "A",
                "change_date": date(2024, 1, 5),
                "notice_date": date(2024, 1, 10),
                "listing_date": date(2020, 1, 1),
                "total_shares": 120.0,
                "float_shares": 80.0,
            },
        ]
    )
    with pytest.raises(ValueError, match="conflicting total_shares"):
        module.build_total_share_pit(events)


def test_raw_close_vs_shared_close_cap_disagreement_is_reported() -> None:
    module = _module()
    from app.backtest.matrix import build_market_data_matrix

    # close (e.g. qfq) is 5.0 -> 5 * 1.5e8 = 7.5e8 (< 1e9); raw_close is 10.0 -> 1.5e9 (>= 1e9)
    market = build_market_data_matrix(
        pl.DataFrame(
            {
                "symbol": ["A"],
                "date": [date(2024, 1, 2)],
                "open": [5.0],
                "high": [5.0],
                "low": [5.0],
                "close": [5.0],
                "raw_close": [10.0],
                "total_shares": [None],
            }
        ),
        field_columns={"total_shares", "raw_close"},
    )
    populated = module.with_total_shares(market, np.asarray([[150_000_000.0]]))
    report = module.compare_filters(
        market,
        populated,
        np.asarray([[True]]),
        {"enabled": True, "market_cap_min": 1_000_000_000.0},
    )
    assert report["shared_close_basis"] == "raw_close"
    assert report["raw_cap_below_min_member_days"] == 0
    assert report["shared_cap_below_min_member_days"] == 0
    assert report["raw_vs_shared_cap_disagreements"] == 0
    assert report["excluded_by_share_filter_member_days"] == 0


def test_member_total_matrix_preserves_original_symbol_order() -> None:
    module = _module()
    from types import SimpleNamespace

    market = SimpleNamespace(
        timestamp_labels=["2024-01-03", "2024-01-02"],
        symbols=["Z", "A"],
    )
    panel = pl.DataFrame(
        {
            "date": [date(2024, 1, 2), date(2024, 1, 3)],
            "symbol": ["A", "Z"],
            "total_shares": [11.0, 22.0],
        }
    )
    mat = module._member_total_matrix(market, panel)
    assert mat.shape == (2, 2)
    assert mat[0, 0] == 22.0 and np.isnan(mat[0, 1])
    assert np.isnan(mat[1, 0]) and mat[1, 1] == 11.0


def test_invalid_output_path_rejected_before_running(monkeypatch: pytest.MonkeyPatch) -> None:
    module = _module()
    monkeypatch.setattr(module, "build_report", lambda: pytest.fail("must not run"))
    with pytest.raises(ValueError, match="new direct /tmp"):
        module.main(["--output", str(ROOT / "r806.json")])


def test_shared_market_cap_filter_uses_raw_close_without_replay_scale() -> None:
    from app.backtest.matrix import build_basic_filter_mask, build_market_data_matrix

    market = build_market_data_matrix(
        pl.DataFrame(
            {
                "symbol": ["A"],
                "date": [date(2024, 1, 2)],
                "open": [5.0],
                "high": [5.0],
                "low": [5.0],
                "close": [5.0],
                "raw_close": [10.0],
                "total_shares": [150_000_000.0],
            }
        ),
        field_columns={"total_shares", "raw_close"},
    )
    mask = build_basic_filter_mask(
        market, {"enabled": True, "market_cap_min": 1_000_000_000.0}
    )
    assert mask.tolist() == [[True]]


def test_cap_comparison_detects_a_broken_shared_filter() -> None:
    from app.backtest.matrix import build_market_data_matrix

    module = _module()
    market = build_market_data_matrix(
        pl.DataFrame({
            "symbol": ["A"], "date": [date(2024, 1, 2)],
            "open": [5.0], "high": [5.0], "low": [5.0], "close": [5.0],
            "raw_close": [10.0], "total_shares": [50_000_000.0],
        }),
        field_columns={"raw_close", "total_shares"},
    )
    report = module.compare_filters(
        market, market, np.asarray([[True]]),
        {"enabled": True, "market_cap_min": 1e9},
        build_basic_filter_mask=lambda *_: np.ones((1, 1), dtype=bool),
    )
    assert report["raw_vs_shared_cap_disagreements"] == 1
