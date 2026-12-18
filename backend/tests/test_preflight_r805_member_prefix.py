from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]


def module():
    spec = importlib.util.spec_from_file_location(
        "r805_member_prefix_test", ROOT / "scripts/preflight_r805_member_prefix.py"
    )
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def difference(a, b):
    return {"exact": bool(np.array_equal(a, b, equal_nan=True))}


def panel():
    return pl.DataFrame(
        {
            "symbol": ["A", "B", "A"],
            "date": [date(2023, 1, 2), date(2023, 1, 2), date(2024, 1, 2)],
            "static13_cq": [10.0, None, 90.0],
        }
    )


def test_complete_prefix_includes_missing_member_scores():
    tool, frame = module(), panel()
    prefix = frame.head(2).reverse()
    result = tool.compare_prefix(
        frame, prefix, prefix.select(tool.KEYS), date(2023, 1, 2), [tool.CONTROL], difference
    )
    assert result["passed"] and result["member_days"] == 2
    assert result["members_on_cutoff"] == 2


@pytest.mark.parametrize("kind", ["missing_member", "null_to_zero", "finite_drift"])
def test_axis_null_mask_and_finite_drift_fail(kind):
    tool, frame = module(), panel().head(2)
    rebuilt = frame
    if kind == "missing_member":
        rebuilt = frame.head(1)
    elif kind == "null_to_zero":
        rebuilt = frame.fill_null(0.0)
    else:
        rebuilt = frame.with_columns((pl.col(tool.CONTROL) + 1).alias(tool.CONTROL))
    result = tool.compare_prefix(
        frame, rebuilt, frame.select(tool.KEYS), date(2023, 1, 2), [tool.CONTROL], difference
    )
    assert not result["passed"]


def test_duplicate_keys_and_labels_fail_closed():
    tool, frame = module(), panel().head(2)
    with pytest.raises(ValueError, match="duplicate"):
        tool.compare_prefix(
            frame,
            pl.concat([frame, frame]),
            frame.select(tool.KEYS),
            date(2023, 1, 2),
            [tool.CONTROL],
            difference,
        )
    with pytest.raises(ValueError, match="forward-return"):
        tool.compare_prefix(
            frame.with_columns(pl.lit(1).alias("forward_return_5d")),
            frame,
            frame.select(tool.KEYS),
            date(2023, 1, 2),
            [tool.CONTROL],
            difference,
        )


def test_full_window_cannot_masquerade_as_rebuilt_prefix():
    tool, frame = module(), panel()
    with pytest.raises(ValueError, match="future rows"):
        tool.compare_prefix(
            frame,
            frame,
            frame.head(2).select(tool.KEYS),
            date(2023, 1, 2),
            [tool.CONTROL],
            difference,
        )


def test_input_rebuild_bounds_sources_before_derivation_and_restores_patches(monkeypatch):
    tool = module()
    from app.backtest import fundamentals

    day, future = date(2023, 1, 2), date(2024, 1, 2)
    metrics = pl.DataFrame({"_announce_metrics": [day, future], "value": [1, 99]})
    optional = pl.DataFrame({"_announce_cash": [day, future], "value": [2, 99]})
    events = pl.DataFrame({"announce_date": [day, future], "value": [3, 99]})
    monkeypatch.setattr(fundamentals, "_load_metrics_snapshot", lambda *_: metrics)
    monkeypatch.setattr(fundamentals, "_load_optional_table", lambda *_: optional)
    monkeypatch.setattr(pl, "read_parquet", lambda *_: events)
    dynamic = SimpleNamespace(END=tool.END)

    def build(root):
        assert scores.END == dynamic.END == day
        assert fundamentals._load_metrics_snapshot(root)["value"].to_list() == [1]
        assert fundamentals._load_optional_table(root, "cash_flow", "cash")["value"].to_list() == [
            2
        ]
        assert pl.read_parquet(root / "r89_dividend_growth/a.parquet")["value"].to_list() == [3]
        assert pl.read_parquet(root / "r87_sina_holder_full/a.parquet")["value"].to_list() == [3]
        assert pl.read_parquet(root / "financials/a.parquet").height == 2
        raise RuntimeError("rebuild stopped")

    scores = SimpleNamespace(
        START=date(2022, 5, 5),
        END=tool.END,
        _modules=lambda _: (dynamic, None, None),
        build_inputs=build,
    )
    with pytest.raises(RuntimeError, match="rebuild stopped"):
        tool.rebuild_prefix(ROOT, day, scores)
    assert scores.END == dynamic.END == tool.END
    assert fundamentals._load_metrics_snapshot(ROOT).height == 2
    assert pl.read_parquet(ROOT / "r89_dividend_growth/a.parquet").height == 2


def test_invalid_cutoff_and_output_fail_before_loading(monkeypatch):
    tool = module()
    scores = SimpleNamespace(START=date(2022, 5, 5))
    with pytest.raises(ValueError, match="outside"):
        tool.rebuild_prefix(ROOT, date(2026, 11, 6), scores)
    monkeypatch.setattr(tool, "build_report", lambda: pytest.fail("must not build"))
    with pytest.raises(ValueError, match="new direct /tmp"):
        tool.main(["--output", str(ROOT / "result.json")])


def test_scoped_matrix_cache_redirects_writes_and_restores_on_failure(tmp_path):
    from app.backtest import engine

    tool = module()
    src = tmp_path / "src_cache"
    entry = src / "v7-entry"
    entry.mkdir(parents=True)
    (entry / "manifest.json").write_text("{}", encoding="utf-8")
    (src / ".axes-v1.json").write_text("{}", encoding="utf-8")
    original = engine.load_market_data_matrix_from_parquet
    seen = {}

    def fake_load(*args, cache_root=None, **kwargs):
        seen["cache_root"] = cache_root
        assert cache_root is not None and cache_root != src
        assert (cache_root / "v7-entry" / "manifest.json").is_symlink()
        assert (cache_root / ".axes-v1.json").is_symlink()
        (cache_root / "new_file.tmp").write_text("x", encoding="utf-8")
        return "ok"

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(engine, "load_market_data_matrix_from_parquet", fake_load)

        def fail():
            assert engine.load_market_data_matrix_from_parquet(cache_root=src) == "ok"
            raise RuntimeError("prepare stopped")

        with (
            pytest.raises(RuntimeError, match="prepare stopped"),
            tool.prepare_scoped(SimpleNamespace(prepare=fail), cache_src=src),
        ):
            pass
        assert engine.load_market_data_matrix_from_parquet is fake_load
    assert engine.load_market_data_matrix_from_parquet is original
    assert not (src / "new_file.tmp").exists()
    assert not seen["cache_root"].exists()


def test_invalid_comparison_or_repository_cannot_pass(tmp_path):
    tool, frame = module(), panel().head(2)
    with pytest.raises(ValueError, match="repository"):
        tool.build_report(tmp_path)
    for check in ({"exact": True, "infinite_values": 2}, {"same_shape": False}):
        assert not tool.compare_prefix(
            frame, frame, frame, date(2023, 1, 2), [tool.CONTROL], lambda a, b, current=check: current
        )["passed"]
