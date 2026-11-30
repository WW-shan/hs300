from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "audit_research_research_assets.py"


def _module():
    spec = importlib.util.spec_from_file_location("research_asset_audit_contract", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_tracked_files_exclude_untracked_user_strategies(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    directory = repo / "data" / "strategies" / "custom"
    directory.mkdir(parents=True)
    tracked = directory / "tracked.py"
    untracked = directory / "local_user_file.py"
    tracked.write_text("META = {}\n", encoding="utf-8")
    untracked.write_text("META = {}\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "add", "data/strategies/custom/tracked.py"],
        check=True,
    )

    module = _module()
    files = module.tracked_files(repo, directory, "*.py", recursive=False)

    assert files == [tracked]
