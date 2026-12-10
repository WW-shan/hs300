"""R663C recovery smoke tests: one real saved-manifest replay, no new evidence.

Run the same single pre-publication replay manually with::

    cd backend && uv run python ../scripts/research_r663c_factor_reuse.py --smoke-replay
"""

from __future__ import annotations

import ast
import hashlib
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r663c_factor_reuse.py"
R663A_ATTEMPT = ROOT / "data/factor_research/research/r663a_factor_reuse_attempt.json"
R663A_PREREGISTRATION = (
    ROOT / "data/factor_research/research/r663a_factor_reuse_preregistration.json"
)
R663C_RESULT = ROOT / "data/factor_research/research/r663c_factor_reuse_result.json"
R663C_MARKDOWN = ROOT / "data/factor_research/research/r663c_factor_reuse_result.md"
R663A_RESULT = ROOT / "data/factor_research/research/r663a_factor_reuse_result.json"
R663A_MARKDOWN = ROOT / "data/factor_research/research/r663a_factor_reuse_result.md"

# The smoke replay rebuilds the real prepared matrix from the local research
# snapshot. These are the same snapshot roots used by backend/tests/conftest.py
# for local research audit tests; a clean checkout must skip, not fail.
_SNAPSHOT_INPUTS = (
    ROOT / "data" / "kline_daily",
    ROOT / "data" / "kline_daily_enriched",
    ROOT / "data" / "backtest_runs",
    ROOT / "data" / "research/r40_engine_data/kline_daily_enriched",
    ROOT / "data" / "ext_data/alt_hs300/timeseries",
    ROOT / "data" / "ext_data/alt_hs300_v4_2026_12_04/timeseries",
    ROOT / "data" / "ext_data/alt_hs300_v8_cutoff_2026_11_05/config.json",
    ROOT / "data" / "ext_data/ext_auction_scan/timeseries",
    ROOT / "data" / "ext_data/ext_hy_ths/part.parquet",
    ROOT / "data" / "research/macro/shibor.parquet",
    ROOT / "data" / "research/macro/money_supply.parquet",
    ROOT / "data" / "regime_history/part.parquet",
    ROOT / "data" / "research/r78_daily_membership/daily_snapshots.parquet",
    ROOT / "data" / "research/r157_membership/monthly_snapshots.parquet",
    ROOT / "data" / "instruments/instruments.parquet",
    ROOT / "data" / "research/r331_defensive_assets",
    ROOT / "data" / "research/r344_cache",
    ROOT / "data" / "research/r359_v2_cache",
    R663A_ATTEMPT,
    R663A_ATTEMPT.with_name(R663A_ATTEMPT.name + ".sha256"),
    R663A_PREREGISTRATION,
    R663A_PREREGISTRATION.with_name(R663A_PREREGISTRATION.name + ".sha256"),
)


def _missing_snapshot_inputs() -> list[Path]:
    missing: list[Path] = []
    for path in _SNAPSHOT_INPUTS:
        if not path.exists() or (path.is_dir() and not any(path.iterdir())):
            missing.append(path)
    return missing


_MISSING = _missing_snapshot_inputs()
_REQUIRES_SNAPSHOT = pytest.mark.skipif(
    bool(_MISSING),
    reason=(
        "完整研究快照不在当前检出中，跳过真实 R663C smoke replay: "
        + ", ".join(path.relative_to(ROOT).as_posix() for path in _MISSING[:3])
    ),
)
_PREPUBLICATION_SKIP = pytest.mark.skipif(
    any(path.exists() for path in (R663C_RESULT, R663C_MARKDOWN, R663A_RESULT, R663A_MARKDOWN)),
    reason="R663C/R663A result already exists; --smoke-replay is a pre-publication gate",
)


def _load_runner() -> Any:
    assert RUNNER.is_file(), f"missing R663C runner: {RUNNER}"
    spec = importlib.util.spec_from_file_location(
        "research_r663b_recovery_smoke_test", RUNNER
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def runner() -> Any:
    return _load_runner()


@pytest.fixture(scope="module")
def recovery_binding(runner: Any) -> dict[str, Any]:
    return runner._load_recovery_binding(ROOT)


@pytest.fixture(scope="module")
def smoke_record(recovery_binding: dict[str, Any]) -> dict[str, Any]:
    records = [
        row for row in recovery_binding["manifest_records"] if row.get("kind") == "new_formal"
    ]
    assert records, "R663C recovery binding must contain new_formal saved manifests"
    return records[0]


@pytest.fixture(scope="module")
def real_prepared(runner: Any) -> dict[str, Any]:
    return runner._load_prepared(ROOT)


@pytest.fixture(scope="module")
def smoke_binding(real_prepared: dict[str, Any]) -> dict[str, Any]:
    return {**real_prepared, "root": ROOT}


def _forbidden_call(*args: Any, **kwargs: Any) -> Any:
    raise AssertionError("R663C smoke replay must not create formal evidence")


def test_smoke_replay_main_dependencies_precede_the_main_guard() -> None:
    """Execute-as-script needs every function used by main before the guard."""
    tree = ast.parse(RUNNER.read_text(encoding="utf-8"), filename=str(RUNNER))
    guard = next(
        node
        for node in tree.body
        if isinstance(node, ast.If)
        and isinstance(node.test, ast.Compare)
        and isinstance(node.test.left, ast.Name)
        and node.test.left.id == "__name__"
    )
    guard_index = tree.body.index(guard)
    late_functions = {
        node.name
        for node in tree.body[guard_index + 1 :]
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    main_function = next(
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == "main"
    )
    referenced_by_main = {
        node.id
        for node in ast.walk(main_function)
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)
    }
    missing_order = sorted(late_functions & referenced_by_main)
    assert not missing_order, (
        "functions referenced by main() are defined after the __main__ guard: "
        f"{missing_order}"
    )
    assert {"_load_recovery_binding", "_replay_saved_manifest"} <= referenced_by_main


@_REQUIRES_SNAPSHOT
@_PREPUBLICATION_SKIP
def test_smoke_replay_matches_original_manifest_summary_and_trade_count(
    runner: Any,
    smoke_binding: dict[str, Any],
    smoke_record: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    manifest_file = ROOT / "data" / smoke_record["manifest_path"]
    raw = manifest_file.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == smoke_record["manifest_sha256"]
    manifest = json.loads(raw)
    summary = manifest["result_summary"]
    assert manifest["run_id"] == smoke_record["run_id"]

    service = smoke_binding["service"]
    original_run = service.run
    run_calls: list[tuple[tuple[Any, ...], dict[str, Any]]] = []

    def recording_run(*args: Any, **kwargs: Any) -> Any:
        run_calls.append((args, kwargs))
        return original_run(*args, **kwargs)

    monkeypatch.setattr(service, "run", recording_run)
    monkeypatch.setattr(service, "run_with_evidence", _forbidden_call)
    monkeypatch.setattr(runner, "_record_formal_run", _forbidden_call)
    monkeypatch.setattr(runner, "run_new_formal_runs", _forbidden_call)

    hs300 = runner._r644()._r554()._load_hs300_returns(service)
    equal_weight = runner._r644()._r554()._load_equal_weight_returns(
        smoke_binding["candidate_panel"]
    )
    run = runner._replay_saved_manifest(smoke_binding, smoke_record, hs300, equal_weight)

    assert len(run_calls) == 1
    assert run["source"] == "r663a_saved_manifest_deterministic_replay"
    assert run["run_id"] == smoke_record["run_id"]
    assert run["manifest_path"] == smoke_record["manifest_path"]
    assert run["manifest_sha256"] == smoke_record["manifest_sha256"]
    assert run["formal_evidence"] == smoke_record["formal_evidence"]
    assert run["replay_checks"]["stats_match"] is True
    assert run["replay_checks"]["trade_count_match"] is True
    assert run["trade_count"] == summary["n_trades"]
    assert len(run["trades"]) == summary["n_trades"]
    for field in ("annual_return", "max_drawdown", "n_trades", "sharpe", "total_return", "win_rate"):
        assert run["stats"][field] == summary[field]


@_REQUIRES_SNAPSHOT
@_PREPUBLICATION_SKIP
def test_smoke_replay_main_route_runs_real_replay_without_formal_evidence(
    runner: Any,
    real_prepared: dict[str, Any],
    smoke_record: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    service = real_prepared["service"]
    original_run = service.run
    run_calls: list[tuple[tuple[Any, ...], dict[str, Any]]] = []

    def recording_run(*args: Any, **kwargs: Any) -> Any:
        run_calls.append((args, kwargs))
        return original_run(*args, **kwargs)

    monkeypatch.setattr(service, "run", recording_run)
    monkeypatch.setattr(service, "run_with_evidence", _forbidden_call)
    monkeypatch.setattr(runner, "_record_formal_run", _forbidden_call)
    monkeypatch.setattr(runner, "run_new_formal_runs", _forbidden_call)
    monkeypatch.setattr(runner, "_load_prepared", lambda root=None: real_prepared)
    monkeypatch.setattr(sys, "argv", [str(RUNNER), "--smoke-replay"])

    assert runner.main() == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "pass"
    assert payload["key"] == smoke_record["key"]
    assert payload["run_id"] == smoke_record["run_id"]
    assert payload["replay_checks"]["stats_match"] is True
    assert payload["replay_checks"]["trade_count_match"] is True
    assert payload["new_formal_run_count"] == 0
    assert len(run_calls) == 1
