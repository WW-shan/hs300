#!/usr/bin/env python3
"""R718A recovery of the overlap audit after the result receipt contract failed."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import research_r718_industry_breadth_overlap as base  # noqa: E402

base.RESEARCH_ID = "R718A"
base.PREFIX = "r718a_industry_breadth_overlap"
base.RUNNER = "scripts/research_r718a_industry_breadth_overlap.py"
base.PLAN = "docs/research-audits/2026-12-15-r718a-industry-breadth-overlap-plan.md"
base.RESEARCH_PREREGISTRATION = "data/factor_research/research/r718a_industry_breadth_overlap_preregistration.json"
base.PREREG = ROOT / base.RESEARCH_PREREGISTRATION

original_overlap = base.overlap


def overlap():
    metrics = original_overlap()
    metrics["standard_validation"] = base.preregistration_payload()["parameters"]["standard_validation"]
    return metrics


base.overlap = overlap

if __name__ == "__main__":
    base.main()
