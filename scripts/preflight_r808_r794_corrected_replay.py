#!/usr/bin/env python3
"""Design/preflight only for corrected R794 replay; never runs returns or publishes."""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for d in (ROOT / "scripts", ROOT / "backend"):
    if str(d) not in sys.path:
        sys.path.insert(0, str(d))
from app.backtest.evidence import runtime_version  # noqa: E402
from app.factor_research.research_contract import ResearchPreregistration  # noqa: E402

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
    old_path = ROOT / "data/factor_research/research/r794_r775_asset_turnover_blend_preregistration.json"
    old_sha = verify(old_path)
    old = json.loads(old_path.read_bytes())
    out = copy.deepcopy(old)
    current = runtime_version()
    out.update(
        research_id="R808",
        runner="scripts/preflight_r808_r794_corrected_replay.py",
        runner_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        created_at=datetime.now(UTC).isoformat(timespec="seconds"),
    )
    # Keep the original immutable R794 experiment definition, and explicitly
    # bind this corrected replay to all source artifacts plus current code.
    out["input_hashes"] = dict(old.get("input_hashes", {}))
    out["input_hashes"].update({k: verify(ROOT / v) for k, v in INPUTS.items()})
    out["parameters"]["standard_validation"] = {
        "suite_version": "v1",
        "gbm": {"required": False, "status": "not_applicable", "reason": "固定历史组合重放，不进行路径选择。"},
        "parameter_mc": {"required": False, "status": "not_applicable", "reason": "固定R794定义，不进行参数重采样。"},
        "status": "not_applicable",
        "reason": "本轮仅复测共享修复影响，不进行模型或参数选择。",
        "schema_version": 1, "artifacts": [],
    }
    out["parameters"]["runtime_code_binding"] = current
    out["parameters"]["source_r794_preregistration_sha256"] = old_sha
    out["gates"]["execution_enabled"] = False
    out["gates"]["active_version"] = None
    out["gates"]["new_runs"] = 24
    out["gates"]["run_status"] = "design_only_not_run"
    return ResearchPreregistration.model_validate(out).model_dump(mode="json")


def freeze() -> None:
    raw = (json.dumps(payload(), ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        raise FileExistsError(PREREG)
    from research_r714_financial_correction_replay import r710
    r710.source.engine._write_immutable(PREREG, raw)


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
                {"research_id": "R808", "planned_runs": payload()["gates"]["new_runs"], "execution_enabled": False}, indent=2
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
