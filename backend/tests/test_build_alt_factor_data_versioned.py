from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "build_alt_factor_data_versioned.py"


def _module():
    spec = importlib.util.spec_from_file_location("build_alt_factor_versioned_contract", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_configure_builder_redirects_data_and_config_id(tmp_path: Path) -> None:
    module = _module()
    builder = SimpleNamespace(DATA=None, CONFIG_ID=None)

    module.configure_builder(
        builder,
        source_root=tmp_path,
        config_id="alt_hs300_v2_2026_11_30",
    )

    expected_data = tmp_path.resolve() / "data"
    assert expected_data == builder.DATA
    assert builder.CONFIG_ID == "alt_hs300_v2_2026_11_30"


def test_mark_internal_marks_versioned_dataset(tmp_path: Path) -> None:
    module = _module()
    marker = module.mark_internal(tmp_path, "alt_hs300_v2_2026_11_30")
    assert marker == (
        tmp_path
        / "ext_data"
        / "alt_hs300_v2_2026_11_30"
        / ".research_internal"
    )
    assert marker.is_file()


def test_configure_builder_rejects_unsafe_config_id(tmp_path: Path) -> None:
    module = _module()
    with pytest.raises(ValueError, match="config_id"):
        module.configure_builder(
            SimpleNamespace(DATA=None, CONFIG_ID=None),
            source_root=tmp_path,
            config_id="../escape",
        )
