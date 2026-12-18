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
SCRIPT = ROOT / "scripts/preflight_r802_member_scores.py"


def _module() -> Any:
    spec = importlib.util.spec_from_file_location("r802_member_score_test", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_import_does_not_read_inputs_or_import_application(monkeypatch: pytest.MonkeyPatch) -> None:
    original = builtins.__import__

    def guarded(name: str, *args: Any, **kwargs: Any) -> Any:
        if name.startswith(("app.", "research_", "preflight_r802_")):
            raise AssertionError(name)
        return original(name, *args, **kwargs)

    def blocked(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("input access on import")

    monkeypatch.setattr(builtins, "__import__", guarded)
    monkeypatch.setattr(Path, "read_text", blocked)
    monkeypatch.setattr(Path, "read_bytes", blocked)
    assert date(2026, 11, 5) == _module().END


def test_only_date_members_reach_rank_and_missing_members_stay_on_axis() -> None:
    tool = _module()
    day = date(2024, 1, 2)
    members = pl.DataFrame({"symbol": ["A", "B", "C"], "date": [day] * 3})
    raw = pl.DataFrame(
        {"symbol": ["A", "B", "OUT"], "date": [day] * 3, "value": [1.0, 2.0, 10000.0]}
    )
    observed = {}

    class Signal:
        @staticmethod
        def materialize_scores(
            frame: pl.DataFrame, gate: pl.DataFrame, runtime: dict
        ) -> pl.DataFrame:
            observed["symbols"] = frame["symbol"].to_list()
            observed["values"] = frame["value"].to_list()
            return frame.with_columns(
                *[pl.col("value").alias(name) for name in tool.SCORES if name != tool.CANDIDATE],
                pl.lit(None, dtype=pl.Float64).alias(tool.CANDIDATE),
            )

    scores = tool.score_member_days(
        raw, pl.DataFrame({"date": [day], "_n_active": [0]}), members, {"signal": Signal}
    )
    assert observed == {"symbols": ["A", "B", "C"], "values": [1.0, 2.0, None]}
    assert scores.height == 3
    assert scores.filter(pl.col("symbol") == "C")[tool.CONTROL].null_count() == 1
    assert tool.coverage_report(members, scores)["missing_score_rows"] == 0


def test_duplicate_membership_or_forward_labels_fail_closed() -> None:
    tool = _module()
    day = date(2024, 1, 2)
    raw = pl.DataFrame({"symbol": ["A"], "date": [day], "value": [1.0]})
    gate = pl.DataFrame({"date": [day], "_n_active": [0]})
    members = pl.DataFrame({"symbol": ["A", "A"], "date": [day, day]})
    with pytest.raises(ValueError, match="duplicate"):
        tool.score_member_days(raw, gate, members, {})
    members = members.unique()
    raw = raw.with_columns(pl.lit(0.1).alias("forward_return_5d"))
    with pytest.raises(ValueError, match="forward-return"):
        tool.score_member_days(raw, gate, members, {})


def test_real_score_leaves_rank_only_the_daily_member_cross_section() -> None:
    tool = _module()
    _, signal, _ = tool._modules(ROOT)
    runtime = signal._runtime(ROOT)
    runtime["signal"] = signal
    days = [date(2024, 12, 30), date(2024, 12, 31)]
    factors = sorted(runtime["r578"].FACTOR_DIRECTIONS)
    rows = []
    for day in days:
        for i in range(35):
            rows.append(
                {
                    "date": day,
                    "symbol": f"{i:06}.SZ",
                    **{
                        factor: float((i * (j + 1)) % 43) if i else None
                        for j, factor in enumerate(factors)
                    },
                    "uf_ep_roe_pb": float((i * 3) % 41) if i else None,
                    "uf_cash_quality": float((i * 7) % 43) if i else None,
                    "raw": float(i % 4) if i else None,
                }
            )
    raw = pl.DataFrame(rows)
    gate = pl.DataFrame(
        {
            "date": days,
            "_n_active": [6, 7],
            "_fallback": [False, False],
            **{f"_active_{factor}": [int(i < 6), int(i < 7)] for i, factor in enumerate(factors)},
        }
    )
    members = raw.filter(pl.col("symbol") != "000034.SZ").select("symbol", "date")
    actual = tool.score_member_days(raw, gate, members, runtime)
    expected = signal.materialize_scores(
        raw.join(members, on=signal.KEYS, how="semi"), gate, runtime
    ).sort(signal.KEYS)
    assert actual.select(signal.KEYS).equals(expected.select(signal.KEYS))
    for field in (signal.CONTROL, signal.CANDIDATE, "_r657_rank_cash_quality_residual"):
        np.testing.assert_equal(actual[field].to_numpy(), expected[field].to_numpy())
    global_scores = signal.materialize_scores(raw, gate, runtime)
    member_symbol = "000033.SZ"
    assert (
        actual.filter(pl.col("symbol") == member_symbol)[signal.CONTROL].to_list()
        != global_scores.filter(pl.col("symbol") == member_symbol)[signal.CONTROL].to_list()
    )


def test_price_eligibility_counts_finite_scores_without_usable_prices() -> None:
    tool = _module()
    day = date(2024, 1, 2)
    members = pl.DataFrame({"symbol": ["A", "B"], "date": [day, day]})
    prices = pl.DataFrame(
        {
            "symbol": ["A", "B"],
            "date": [day, day],
            "open": [10.0, 10.0],
            "high": [11.0, 11.0],
            "low": [9.0, 9.0],
            "close": [10.0, 10.0],
            "raw_close": [10.0, None],
        }
    )
    scores = pl.DataFrame(
        {"symbol": ["A", "B"], "date": [day, day], **{field: [1.0, 1.0] for field in tool.SCORES}}
    )
    report = tool.pricing_eligibility(members, prices, scores)
    assert report["usable_price_member_days"] == 1
    assert report["unusable_or_missing_price_member_days"] == 1
    assert report["finite_score_without_usable_price"] == {field: 1 for field in tool.SCORES}


def test_all_six_scores_are_required_for_coverage_and_fingerprints() -> None:
    tool = _module()
    frame = pl.DataFrame({"symbol": ["A"], "date": [date(2024, 1, 2)], tool.CONTROL: [1.0]})
    with pytest.raises(ValueError, match="required fields"):
        tool.coverage_report(frame.select("symbol", "date"), frame)
    with pytest.raises(ValueError, match="required fields"):
        tool.score_fingerprints(frame)
