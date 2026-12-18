"""R804A terminal-axis input binding preflight; no return execution."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from r804a_input_binding import ROOT, preregistration_payload, sha256_file

RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_PREREGISTRATION = "data/factor_research/research/r804a_t_r714_terminal_impact_preregistration.json"
RESEARCH_ID = "T-R714A"
RUNNER = "scripts/research_r804a_terminal_impact.py"
PREREG = ROOT / RESEARCH_PREREGISTRATION


def design(root: Path = ROOT) -> dict:
    return preregistration_payload(research_id=RESEARCH_ID, runner=RUNNER, runner_sha256=sha256_file(root / RUNNER), axis="terminal", artifact=None, artifact_sha256=None)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--design-check", action="store_true")
    args = parser.parse_args(argv)
    if not args.design_check:
        raise SystemExit("R804A terminal return execution is blocked; use --design-check")
    print(json.dumps({"research_id": RESEARCH_ID, "macro_applicability": "not_applicable", "execution_enabled": False}, ensure_ascii=False))


if __name__ == "__main__":
    main()

