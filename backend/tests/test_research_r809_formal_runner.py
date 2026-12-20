from __future__ import annotations

import importlib.util
from datetime import UTC, datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r809_strict_past_asset_turnover.py"


def _runner():
    spec = importlib.util.spec_from_file_location("research_r809_formal_runner_test", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_constants_and_grid_are_frozen() -> None:
    runner = _runner()
    assert runner.RESEARCH_ID == "R809"
    assert runner.RESEARCH_TYPE == "project_formal"
    assert runner.TRIAL_FAMILY_ID == "r809_strict_past_asset_turnover"
    assert runner.WINDOWS == ("f1", "f2", "f3", "train", "validation", "recent", "full")
    assert sum(len(costs) for costs in runner.COSTS_BY_WINDOW.values()) * 2 == 24


def test_current_payload_comparison_ignores_only_created_at() -> None:
    runner = _runner()
    frozen = {"created_at": "2026-12-20T00:00:00Z", "parameters": {"weight": 0.05}}
    current = {"created_at": datetime.now(UTC).isoformat(), "parameters": {"weight": 0.05}}
    runner.assert_current_payload_matches_frozen(current, frozen)
    current["parameters"]["weight"] = 0.06
    with pytest.raises(ValueError, match="differs"):
        runner.assert_current_payload_matches_frozen(current, frozen)


def test_verify_git_push_uses_head_and_origin(tmp_path: Path) -> None:
    runner = _runner()
    calls = []
    local_path = tmp_path / runner.RESEARCH_PREREGISTRATION
    local_path.parent.mkdir(parents=True, exist_ok=True)
    local_path.write_bytes(b"payload")
    local_path.with_name(local_path.name + ".sha256").write_bytes(b"payload")

    def fake_git(command, cwd):
        calls.append(command)
        if command[1] == "rev-parse":
            return b"abc123\n"
        if command[1] == "show":
            return b"payload"
        if command[1] == "ls-remote":
            return b"abc123\trefs/heads/main\n"
        raise AssertionError(command)

    assert runner.verify_git_push(fake_git, root=tmp_path) == "abc123"
    assert any(command[1] == "ls-remote" for command in calls)
    local_path.write_bytes(b"drifted")
    with pytest.raises(ValueError, match="local preregistration differs"):
        runner.verify_git_push(fake_git, root=tmp_path)


def test_verify_published_preregistration_refuses_missing_sidecar(tmp_path: Path) -> None:
    runner = _runner()
    root = tmp_path
    path = root / runner.RESEARCH_PREREGISTRATION
    path.parent.mkdir(parents=True)
    path.write_text("{}", encoding="utf-8")
    with pytest.raises(FileNotFoundError, match="sidecar"):
        runner.verify_published_preregistration({}, root=root, verify_git_push_fn=lambda **_: "head")

