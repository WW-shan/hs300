from __future__ import annotations

import builtins
import importlib.util
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/preflight_r803_macro_calibration.py"


def _module() -> Any:
    spec = importlib.util.spec_from_file_location("r803_preflight_test", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def runtime() -> dict:
    return _module()._runtime(ROOT)


def _macro(values: list[float | None]) -> pl.DataFrame:
    return pl.DataFrame({"date": [date(2022, 1, 1) + timedelta(days=i)
                                  for i in range(len(values))], "m": values})


def test_import_does_not_load_runner_or_read_data(monkeypatch: pytest.MonkeyPatch) -> None:
    original = builtins.__import__

    def guarded(name: str, *args: Any, **kwargs: Any) -> Any:
        if name.startswith(("research_", "preflight_r802", "app.")):
            raise AssertionError(name)
        return original(name, *args, **kwargs)

    def blocked(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("input I/O on import")

    monkeypatch.setattr(builtins, "__import__", guarded)
    monkeypatch.setattr(Path, "read_bytes", blocked)
    monkeypatch.setattr(Path, "read_text", blocked)
    monkeypatch.setattr(pl, "scan_parquet", blocked)
    assert date(2026, 11, 5) == _module().END


def test_adapter_targets_actual_r654_module_and_restores_after_success(runtime: dict) -> None:
    tool = _module()
    target = runtime["r654"]._r644()._r576()
    old = target.state_frame
    macro = _macro([float(i) for i in range(260)])
    expected = runtime["r707"].trailing_t1_states(macro, "m")
    with tool.patched_macro_calibration(runtime) as audit:
        assert target is runtime["r654"]._r644()._r576()
        assert target.state_frame is not old
        actual = target.state_frame(macro, "m", start=tool.START, train_end=tool.TRAIN_END)
        assert actual.equals(expected)
        assert actual.schema == {"date": pl.Date, "_state_value": pl.Float64,
                                  "_threshold": pl.Float64, "_high": pl.Int8}
        assert audit["calls"] == 1
        assert audit["macro_ids"] == ["m"]
    assert target.state_frame is old


def test_adapter_restores_after_caller_or_leaf_error(runtime: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    tool = _module()
    target = runtime["r654"]._r644()._r576()
    old = target.state_frame
    with pytest.raises(RuntimeError, match="caller"), tool.patched_macro_calibration(runtime):
        raise RuntimeError("caller")
    assert target.state_frame is old

    def broken(*args: Any, **kwargs: Any) -> pl.DataFrame:
        raise RuntimeError("leaf")

    monkeypatch.setattr(runtime["r707"], "trailing_t1_states", broken)
    with pytest.raises(RuntimeError, match="leaf"), tool.patched_macro_calibration(runtime):
        target.state_frame(_macro([1.0]), "m", start=tool.START, train_end=tool.TRAIN_END)
    assert target.state_frame is old


def test_252_prior_finite_observations_and_ties_low(runtime: dict) -> None:
    tool = _module()
    macro = _macro([float(i) for i in range(1, 252)] + [126.0, 10000.0])
    with tool.patched_macro_calibration(runtime):
        states = runtime["r654"]._r644()._r576().state_frame(
            macro, "m", start=tool.START, train_end=tool.TRAIN_END, minimum_dates=1)
    assert states["_threshold"][251] is None
    assert states["_threshold"][252] == 126.0
    assert states["_state_value"][252] == 126.0
    assert states["_high"][252] == 0


def test_future_observations_do_not_change_prefix(runtime: dict) -> None:
    tool = _module()
    macro = _macro([float(i) for i in range(270)])
    with tool.patched_macro_calibration(runtime):
        state = runtime["r654"]._r644()._r576().state_frame
        prefix = state(macro.head(260), "m", start=tool.START, train_end=tool.TRAIN_END)
        later = macro.with_columns(pl.when(pl.int_range(pl.len()) >= 260)
                                   .then(pl.lit(-1e9)).otherwise(pl.col("m")).alias("m"))
        full = state(later, "m", start=tool.START, train_end=tool.TRAIN_END)
    assert prefix.equals(full.head(260))


def test_missing_nonfinite_prior_observation_is_not_forward_filled(runtime: dict) -> None:
    tool = _module()
    values = [float(i) for i in range(270)]
    values[255:259] = [None, float("nan"), float("inf"), -float("inf")]
    macro = _macro(values)
    with tool.patched_macro_calibration(runtime):
        states = runtime["r654"]._r644()._r576().state_frame(
            macro, "m", start=tool.START, train_end=tool.TRAIN_END)
    for i in range(256, 260):
        assert states["_state_value"][i] is None
        assert states["_high"][i] is None
        assert states["_threshold"][i] == states["_threshold"][255]


def test_duplicate_dates_and_post_cutoff_input_are_rejected(runtime: dict) -> None:
    tool = _module()
    with tool.patched_macro_calibration(runtime):
        state = runtime["r654"]._r644()._r576().state_frame
        with pytest.raises(ValueError, match="date"):
            state(pl.DataFrame({"date": [tool.START] * 2, "m": [1.0, 2.0]}),
                  "m", start=tool.START, train_end=tool.TRAIN_END)
        with pytest.raises(ValueError, match="cutoff"):
            state(pl.DataFrame({"date": [tool.END + timedelta(days=1)], "m": [1.0]}),
                  "m", start=tool.START, train_end=tool.TRAIN_END)


def test_synthetic_leaf_preflight_avoids_high_level_loaders(runtime: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    tool = _module()

    def forbidden(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("high-level loader, labels or execution called")

    for name in ("r768", "r769", "r775", "r794"):
        monkeypatch.setattr(runtime[name], "build_scores", forbidden)
    monkeypatch.setattr(runtime["r768"].r715, "_base_frame", forbidden)
    monkeypatch.setattr(pl, "scan_parquet", forbidden)
    report = tool.build_synthetic_report(runtime)
    assert report["scope"] == "synthetic_only_macro_adapter_and_scoring_leaves"
    assert report["passed"]
    assert report["r714_unchanged"]
    assert report["calibration_prefix_pass"]
    assert report["score_prefix_pass"]
    assert report["score_change_exercised"]
    assert not report["historical_pit_pass"]
    assert not report["real_input_preflight_run"]
    assert not report["paper_migration_complete"]
    assert set(report["score_changes"]) == {runtime[k].CANDIDATE for k in ("r768", "r769", "r775", "r794")}
    assert all(item["changed_finite_values"] > 0 for item in report["score_changes"].values())
    assert report["adapter"]["calls"] > 0
    assert any("validation" in limit for limit in report["limitations"])


def test_output_refuses_non_tmp_or_existing_path(tmp_path: Path) -> None:
    tool = _module()
    with pytest.raises(ValueError, match="new direct /tmp"):
        tool.main(["--output", str(tmp_path / "r803.json")])


def test_cli_exits_nonzero_when_preflight_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    tool = _module()
    monkeypatch.setattr(tool, "_runtime", lambda root: {})
    monkeypatch.setattr(tool, "build_synthetic_report", lambda runtime: {
        "scope": "synthetic_only_macro_adapter_and_scoring_leaves", "passed": False,
        "historical_pit_pass": False, "real_input_preflight_run": False,
        "paper_migration_complete": False})
    with pytest.raises(SystemExit) as error:
        tool.main([])
    assert error.value.code == 1
