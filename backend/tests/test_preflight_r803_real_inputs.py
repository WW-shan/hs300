from __future__ import annotations

import builtins
import importlib.util
from pathlib import Path
from typing import Any

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/preflight_r803_real_inputs.py"


def _module() -> Any:
    spec = importlib.util.spec_from_file_location("r803_real_inputs_test", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_import_does_not_load_historical_inputs(monkeypatch: pytest.MonkeyPatch) -> None:
    original = builtins.__import__

    def guarded(name: str, *args: Any, **kwargs: Any) -> Any:
        if name.startswith(("research_", "app.")):
            raise AssertionError(name)
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", guarded)
    assert _module().END.isoformat() == "2026-11-05"


def test_score_diff_reports_finite_changes() -> None:
    module = _module()
    result = module._score_diff(
        module.pl.DataFrame({"x": [1.0, 2.0, None]}),
        module.pl.DataFrame({"x": [1.0, 3.0, None]}),
        "x",
    )
    assert result["shape_equal"]
    assert result["changed_finite_values"] == 1
    assert result["finite_mask_changes"] == 0
    assert np.isclose(result["max_abs_difference"], 1.0)


def test_output_rejects_existing_or_non_tmp_path(tmp_path: Path) -> None:
    module = _module()
    with pytest.raises(ValueError, match="new direct /tmp"):
        module.main(["--output", str(tmp_path / "report.json")])
