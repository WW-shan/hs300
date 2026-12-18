#!/usr/bin/env python3
"""Design-only/preflight alias for the executable R808 runner."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))
import research_r808_corrected_r794_replay as r808  # noqa: E402


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--design-check", action="store_true")
    group.add_argument("--schema-preflight", action="store_true")
    group.add_argument("--preflight", action="store_true")
    args = parser.parse_args(argv)
    action = "--preflight" if args.preflight else (
        "--schema-preflight" if args.schema_preflight else "--design-check"
    )
    r808.main([action])


if __name__ == "__main__":
    main()
