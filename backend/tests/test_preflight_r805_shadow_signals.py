from __future__ import annotations

import ast
import builtins
import importlib.util
from datetime import date
from pathlib import Path

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/preflight_r805_shadow_signals.py"


def _module():
    spec = importlib.util.spec_from_file_location("r805_shadow_signals_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_import_is_read_only_and_does_not_import_application(monkeypatch: pytest.MonkeyPatch):
    original_import = builtins.__import__

    def guarded_import(name, *args, **kwargs):
        if name.startswith(("app.", "research_", "preflight_r802_")):
            raise AssertionError(f"import on module load: {name}")
        return original_import(name, *args, **kwargs)

    def blocked(*_args, **_kwargs):
        raise AssertionError("input I/O on import")

    monkeypatch.setattr(builtins, "__import__", guarded_import)
    monkeypatch.setattr(Path, "read_bytes", blocked)
    monkeypatch.setattr(Path, "read_text", blocked)
    assert _module().CONTROL == "static13_cq"


def test_real_engine_result_becomes_ordered_account_free_shadow_intents(tmp_path: Path):
    from app.strategy.engine import StrategyDataContext, StrategyEngine

    module = _module()
    strategy_dir = tmp_path / "strategies"
    strategy_dir.mkdir()
    (strategy_dir / "shadow_signal_fixture.py").write_text(
        """import polars as pl
META = {"id": "shadow_signal_fixture", "name": "shadow fixture", "asset_types": ["stock"], "timeframes": ["1d"], "limit": 10, "order_by": "metric", "descending": True, "scoring": {}}
BASIC_FILTER = {"enabled": False}
ENTRY_SIGNALS = ["entry"]
EXIT_SIGNALS = ["exit"]
def filter(df, params):
    return pl.col("eligible")
""",
        encoding="utf-8",
    )
    day = date(2024, 12, 31)
    frame = pl.DataFrame(
        {
            "symbol": ["000001.SZ", "000002.SZ", "000003.SZ"],
            "date": [day] * 3,
            "metric": [10.0, 30.0, 20.0],
            "eligible": [True, False, True],
            "signal_entry": [True, False, False],
            "signal_exit": [False, True, True],
        }
    )
    result = StrategyEngine(strategy_dirs=[strategy_dir]).run(
        "shadow_signal_fixture",
        StrategyDataContext(asset_type="stock", timeframe="1d", as_of=day, current=frame),
    )

    observation = module.observation_from_result(result, next_open_session="2025-01-02")

    assert [row["symbol"] for row in observation["ordered_candidates"]] == [
        "000003.SZ",
        "000001.SZ",
    ]
    assert observation["ordered_candidates"][1]["entry_reasons"] == ["entry"]
    assert observation["exit_reasons"] == [
        {"symbol": "000002.SZ", "reasons": ["exit"]},
        {"symbol": "000003.SZ", "reasons": ["exit"]},
    ]
    assert [
        (item["side"], item["symbol"], item["target_session"])
        for item in observation["next_open_intents"]
    ] == [
        ("buy", "000001.SZ", "2025-01-02"),
        ("sell", "000002.SZ", "2025-01-02"),
        ("sell", "000003.SZ", "2025-01-02"),
    ]
    assert all(
        item["quantity"] is None and item["account_bound"] is False
        for item in observation["next_open_intents"]
    )
    assert all(item["conditional"] for item in observation["next_open_intents"])
    assert observation["next_open_intents"][0]["preconditions_unchecked"] == [
        "not_already_held",
        "cash",
        "position_slots",
    ]
    assert observation["intent_status"] == "conditional_signal_only_pending_no_portfolio_state"
    assert not (tmp_path / "paper").exists()
    assert not list(tmp_path.rglob("order_*.json"))
    assert not list(tmp_path.rglob("fills.jsonl"))


def test_shadow_summary_hash_is_stable_and_runner_has_no_execution_imports():
    module = _module()
    payload = {"as_of": "2024-12-31", "candidates": ["A", "B"]}
    assert module._canonical_sha256(payload) == (
        "1a44b50911523a3ce43b624d947809cb4289031ef6bab879f6dec5cb2f2b0023"
    )

    tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module or "")
    assert not any("paper" in name or "account" in name for name in imported)
    assert all(
        token not in SCRIPT.read_text(encoding="utf-8")
        for token in (".bind(", "create_order(", "schedule(")
    )


@pytest.mark.parametrize("scores", [[None], [float("inf")], [float("nan")], [12.0, 22.0]])
def test_reject_invalid_ranked_control_rows(scores):
    from app.strategy.engine import StrategyResult

    result = StrategyResult(
        date(2023, 12, 29),
        "factor_rank_research",
        rows=[dict(symbol=str(i), score=s) for i, s in enumerate(scores)],
        entry_signal_hits=[dict(symbol=str(i), signals=["entry"]) for i in range(len(scores))],
    )
    with pytest.raises(ValueError, match="score"):
        _module().observation_from_result(result, next_open_session="2024-01-02")


def test_reject_duplicate_exit_hits():
    from app.strategy.engine import StrategyResult

    result = StrategyResult(
        date(2023, 12, 29),
        "factor_rank_research",
        exit_signal_hits=[dict(symbol="X", signals=["exit"])] * 2,
    )
    with pytest.raises(ValueError, match="duplicate"):
        _module().observation_from_result(result, next_open_session=None)


def test_report_rejects_failed_source_before_output(monkeypatch):
    module = _module()
    monkeypatch.setattr(module, "capture_r802_control_runs", lambda root: ({"passed": False}, []))
    with pytest.raises(ValueError, match="R802"):
        module.build_report()


def test_missing_price_removal_signal_must_match_even_when_no_candidates():
    from types import SimpleNamespace

    import numpy as np

    from app.strategy.engine import StrategyResult

    result = StrategyResult(date(2023, 12, 29), "factor_rank_research")
    signals = SimpleNamespace(
        entry=np.array([[0]]),
        exit=np.array([[1]]),
        exit_signal_ids=["r802_member_removed"],
        exit_signal_code=np.array([[0]]),
    )
    module = _module()
    with pytest.raises(ValueError, match="exit"):
        module.check_batch(result, signals, ["X"], 0)
    result.exit_signal_hits.append({"symbol": "X", "signals": ["r802_member_removed"]})
    module.check_batch(result, signals, ["X"], 0)


def test_cli_refuses_existing_or_outside_output(tmp_path, monkeypatch):
    module = _module()
    monkeypatch.setattr(
        module, "build_report", lambda *_: pytest.fail("should fail before loading data")
    )
    for target in (tmp_path / "report.json", SCRIPT):
        with pytest.raises(ValueError, match="output"):
            module.main(["--output", str(target)])


def test_mixed_repository_rejected_before_reading_inputs(tmp_path, monkeypatch):
    module = _module()
    monkeypatch.setattr(module, "_load_r802", lambda: pytest.fail("mixed inputs"))
    with pytest.raises(ValueError, match="repository"):
        module.build_report(tmp_path)


def test_capture_restores_local_hooks_after_failure(monkeypatch):
    from types import SimpleNamespace

    module = _module()
    engine = SimpleNamespace(StrategyEngine=object, StrategyDataContext=object, __file__="fixture")

    def runtime(root):
        return {"engine": engine}

    def fail(root):
        assert source._runtime(root)["engine"] is not engine
        raise RuntimeError("source failed")

    source = SimpleNamespace(_runtime=runtime, signal_matrix=object, build_report=fail)
    monkeypatch.setattr(module, "_load_r802", lambda: source)
    with pytest.raises(RuntimeError, match="source failed"):
        module.capture_r802_control_runs()
    assert source._runtime is runtime
    assert source.signal_matrix is object
