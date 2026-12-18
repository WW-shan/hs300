from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/preflight_r808_r794_corrected_replay.py"


def mod():
    s = importlib.util.spec_from_file_location("r808", SCRIPT)
    m = importlib.util.module_from_spec(s)
    assert s.loader
    s.loader.exec_module(m)
    return m


def test_preflight_alias_never_delegates_run_or_freeze(monkeypatch):
    m = mod()
    calls = []
    monkeypatch.setattr(m.r808, "main", lambda argv=None: calls.append(argv))
    m.main(["--schema-preflight"])
    m.main(["--preflight"])
    assert calls == [["--schema-preflight"], ["--preflight"]]
