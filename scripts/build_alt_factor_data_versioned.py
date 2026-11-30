#!/usr/bin/env python3
"""Build alt_hs300 under an explicit versioned extension-data id."""

from __future__ import annotations

import argparse
import importlib.util
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.services.ext_data import INTERNAL_CONFIG_MARKER  # noqa: E402


def load_builder() -> Any:
    path = ROOT / "scripts" / "build_alt_factor_data.py"
    spec = importlib.util.spec_from_file_location("alt_factor_versioned_builder", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def configure_builder(module: Any, *, source_root: Path, config_id: str) -> None:
    if not config_id or not config_id.replace("_", "").isalnum() or config_id != config_id.lower():
        raise ValueError("config_id must be a lowercase alphanumeric/underscore id")
    module.DATA = Path(source_root).resolve() / "data"
    module.CONFIG_ID = config_id


def mark_internal(data_dir: Path, config_id: str) -> Path:
    marker = Path(data_dir) / "ext_data" / config_id / INTERNAL_CONFIG_MARKER
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text("internal versioned research dataset\n", encoding="utf-8")
    return marker


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, default=ROOT)
    parser.add_argument("--config-id", required=True)
    args = parser.parse_args()
    builder = load_builder()
    configure_builder(builder, source_root=args.source_root, config_id=args.config_id)
    status = int(builder.main())
    mark_internal(builder.DATA, args.config_id)
    return status


if __name__ == "__main__":
    raise SystemExit(main())
