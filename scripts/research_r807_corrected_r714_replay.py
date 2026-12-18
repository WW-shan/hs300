#!/usr/bin/env python3
"""Design-only binding for replaying R714 after shared execution fixes.

This runner intentionally does not run returns, write preregistrations, ledger,
PIT, accounts, or orders. It creates a validated payload for review only.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for d in (ROOT / "scripts", ROOT / "backend"):
    if str(d) not in sys.path:
        sys.path.insert(0, str(d))
import research_r714_financial_correction_replay as r714  # noqa: E402

OLD = ROOT / "data/factor_research/research/r714_financial_correction_replay_preregistration.json"
OLD_SHA = OLD.with_name(OLD.name + ".sha256")
RESEARCH_ID = "R807"
RUNNER = "scripts/research_r807_corrected_r714_replay.py"
PREREG = ROOT / "data/factor_research/research/r807_corrected_r714_replay_preregistration.json"


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def load_old() -> tuple[dict[str, Any], str]:
    digest = sha256(OLD)
    parts = OLD_SHA.read_text().split()
    if len(parts) < 1 or parts[0] != digest:
        raise ValueError("R714 prereg sidecar mismatch")
    payload = json.loads(OLD.read_bytes())
    r714.r710.prior.ResearchPreregistration.model_validate(payload)
    return payload, digest


def current_runtime() -> dict[str, Any]:
    runtime = r714.r710.runtime.runtime_version()
    return {
        "code_sha256": runtime["code_sha256"],
        "files": runtime.get("code_files", {}),
        "application": runtime.get("application"),
        "python": runtime.get("python"),
        "polars": runtime.get("polars"),
        "numpy": runtime.get("numpy"),
        "measured_before_any_return_run": True,
    }


def payload() -> dict[str, Any]:
    old, old_sha = load_old()
    out = copy.deepcopy(old)
    out.update(
        research_id=RESEARCH_ID,
        runner=RUNNER,
        runner_sha256=sha256(ROOT / RUNNER),
        created_at=datetime.now(UTC).isoformat(timespec="seconds"),
    )
    out["question"] = (
        "在共享市值过滤与执行路径修复后，按R714原冻结输入重新测量对照及四候选；本阶段仅冻结设计。"
    )
    out["hypothesis"] = "修复可能改变信号或收益，方向不预设。"
    out["parameters"]["standard_validation"] = {
        "suite_version": "v1",
        "gbm": {"required": False, "status": "not_applicable", "reason": "固定历史重放，不进行路径选择。"},
        "parameter_mc": {"required": False, "status": "not_applicable", "reason": "固定冻结候选，不进行参数重采样。"},
        "status": "not_applicable",
        "reason": "本轮仅复测共享修复影响，不进行模型或参数选择。",
    }
    out["parameters"]["runtime_code_binding"] = current_runtime()
    out["parameters"]["source_r714_preregistration_sha256"] = old_sha
    out["gates"]["execution_enabled"] = False
    out["gates"]["active_version"] = None
    out["gates"]["run_status"] = "design_only_not_run"
    return out


def design_check() -> dict[str, Any]:
    p = payload()
    r714.r710.prior.ResearchPreregistration.model_validate(p)
    return {
        "research_id": RESEARCH_ID,
        "schema_valid": True,
        "source_r714_preregistration_sha256": p["parameters"]["source_r714_preregistration_sha256"],
        "planned_runs": p["gates"]["formal_chain"]["new_runs"],
        "execution_enabled": False,
    }


def freeze() -> None:
    raw = (json.dumps(payload(), ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
    r714.r710.source.engine._write_immutable(PREREG, raw)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--design-check", action="store_true")
    ap.add_argument("--schema-preflight", action="store_true")
    ap.add_argument("--freeze-preregistration", action="store_true")
    args = ap.parse_args(argv)
    if args.freeze_preregistration:
        freeze()
        print(str(PREREG))
        return 0
    if not (args.design_check or args.schema_preflight):
        ap.error("design-only runner; choose --design-check or --schema-preflight")
    print(json.dumps(design_check(), ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
