from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r773a_r769_p8c2_recovery.py"


def _runner() -> Any:
    spec = importlib.util.spec_from_file_location("r773a_synthetic", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_run_grid_has_two_budgets_and_twelve_paths_each() -> None:
    runner = _runner()
    rows = runner.run_rows()
    assert len(rows) == 24
    assert sum(row["variant"] == runner.BASE for row in rows) == 12
    assert sum(row["variant"] == runner.CANDIDATE for row in rows) == 12
    assert {row["window"] for row in rows} == {"f1", "f2", "f3", "full", "train", "validation", "recent"}


def test_base_module_identity() -> None:
    runner = _runner()
    module = runner._base_module()
    assert module.CONTROL == runner.BASE
    assert module.CANDIDATE == runner.CANDIDATE
    assert module.RESEARCH_ID == "R773A"
