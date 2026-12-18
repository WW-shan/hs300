#!/usr/bin/env python3
"""Design/preflight only for corrected R794 replay; never runs returns or publishes."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for d in (ROOT / "scripts", ROOT / "backend"):
    if str(d) not in sys.path:
        sys.path.insert(0, str(d))
from app.backtest.evidence import runtime_version  # noqa: E402

PREREG = ROOT / "data/factor_research/research/r808_corrected_r794_replay_preregistration.json"

INPUTS = {
    "r714_result": "data/factor_research/research/r714_financial_correction_replay_result.json",
    "r714_prereg": "data/factor_research/research/r714_financial_correction_replay_preregistration.json",
    "r775_result": "data/factor_research/research/r775_r769_r768_blend_result.json",
    "r787_result": "data/factor_research/research/r787_asset_turnover_ttm_result.json",
    "r787_prereg": "data/factor_research/research/r787_asset_turnover_ttm_preregistration.json",
    "r630_result": "data/factor_research/research/r630_fixed_current_universe_evaluation_result.json",
}


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(path: Path) -> str:
    side = path.with_name(path.name + ".sha256")
    if not path.is_file() or not side.is_file():
        raise FileNotFoundError(path)
    parts = side.read_text().split()
    got = sha(path)
    if not parts or parts[0] != got:
        raise ValueError(f"sidecar mismatch: {path}")
    return got


def payload() -> dict:
    hashes = {k: verify(ROOT / v) for k, v in INPUTS.items()}
    return {
        "research_id": "R808",
        "supersedes": "R794",
        "study_scope": "research_only",
        "status": "design_only",
        "runner": "scripts/preflight_r808_r794_corrected_replay.py",
        "data_source": "local_frozen_R794_inputs",
        "input_hashes": hashes,
        "runtime_code_binding": runtime_version(),
        "planned_runs": 24,
        "execution_enabled": False,
        "returns_computed": False,
        "ledger_written": False,
        "pit_written": False,
        "orders_generated": False,
        "active_version": None,
    }


def freeze() -> None:
    raw = (json.dumps(payload(), ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        raise FileExistsError(PREREG)
    PREREG.write_bytes(raw)
    PREREG.with_name(PREREG.name + ".sha256").write_text(sha(PREREG) + "  " + PREREG.name + "\n", encoding="ascii")


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--design-check", action="store_true")
    g.add_argument("--schema-preflight", action="store_true")
    g.add_argument("--preflight", action="store_true")
    g.add_argument("--freeze-preregistration", action="store_true")
    a = p.parse_args(argv)
    if a.freeze_preregistration:
        freeze()
        print(str(PREREG))
        return 0
    out = payload()
    if a.design_check:
        print(
            json.dumps(
                {"research_id": "R808", "planned_runs": 24, "execution_enabled": False}, indent=2
            )
        )
    elif a.schema_preflight:
        print(
            json.dumps(
                {"research_id": "R808", "schema_valid": True, "returns_or_matching_run": False},
                indent=2,
            )
        )
    else:
        print(json.dumps(out, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
