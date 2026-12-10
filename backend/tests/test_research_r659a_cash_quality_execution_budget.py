from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r659a_cash_quality_execution_budget.py"


def _runner() -> Any:
    assert RUNNER.is_file(), f"missing R659A runner: {RUNNER}"
    spec = importlib.util.spec_from_file_location(
        "research_r659a_cash_quality_execution_budget_test", RUNNER
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_r659a_identity_paths_and_plan() -> None:
    module = _runner()
    assert module.RESEARCH_ID == "R659A"
    assert module.RUNNER == "scripts/research_r659a_cash_quality_execution_budget.py"
    assert module.RESEARCH_PREREGISTRATION == (
        "data/factor_research/research/"
        "r659a_cash_quality_execution_budget_preregistration.json"
    )
    assert module.run_plan()["counts"] == {
        "new": 36,
        "reuse": 12,
        "total": 48,
        "per_variant": {
            "p10_c3": 12,
            "p15_c3": 12,
            "p10_c5": 12,
            "p15_c5": 12,
        },
    }
    assert module.score_contract()["K"] == 7
    assert module.score_contract()["cash_quality_weight"] == 0.25
    assert module.output_policy()["active_version"] is None


def test_r659a_corrected_markdown_replaces_month_labels_only() -> None:
    research = ROOT / "data" / "factor_research" / "research"
    original = research / "r659a_cash_quality_execution_budget_result.md"
    corrected = research / "r659a_cash_quality_execution_budget_result_corrected_2026-12-10.md"
    amendment = research / "r659a_markdown_render_correction_2026-12-10.json"
    payload = json.loads(amendment.read_text(encoding="utf-8"))

    for path in (original, corrected, amendment):
        sidecar = path.with_name(path.name + ".sha256")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        assert sidecar.read_text(encoding="ascii").split()[0] == digest

    assert payload["original"]["markdown_sha256"] == hashlib.sha256(
        original.read_bytes()
    ).hexdigest()
    for key in ("result_path", "preregistration_path", "runner_path"):
        frozen_path = ROOT / payload["original"][key.replace("_path", "_path")]
        hash_key = {
            "result_path": "result_sha256",
            "preregistration_path": "preregistration_sha256",
            "runner_path": "runner_sha256",
        }[key]
        assert hashlib.sha256(frozen_path.read_bytes()).hexdigest() == payload[
            "original"
        ][hash_key]
    assert payload["corrected"]["labels_replaced"] == 16
    assert payload["corrected"]["provenance_lines_added"] == 2
    monthly = corrected.read_text(encoding="utf-8").split("## 月度诊断", 1)[1]
    monthly = monthly.split("\n## ", 1)[0]
    assert "| None |" not in monthly

    original_lines = original.read_text(encoding="utf-8").splitlines()
    corrected_lines = [
        line
        for line in corrected.read_text(encoding="utf-8").splitlines()
        if not line.startswith("> 派生修正：")
        and not line.startswith("> 机器可读修正记录")
    ]
    assert len(corrected_lines) == len(original_lines)
    differences = [
        (before, after)
        for before, after in zip(original_lines, corrected_lines, strict=True)
        if before != after
    ]
    assert len(differences) == 16
    result = json.loads(
        (research / "r659a_cash_quality_execution_budget_result.json").read_text(
            encoding="utf-8"
        )
    )
    profiles = result["metrics"]["risk_return"]["profiles"]
    for before, after in differences:
        before_parts = before.split("|")
        after_parts = after.split("|")
        assert len(before_parts) == len(after_parts) == 8
        assert before_parts[5].strip() == "None"
        variant = before_parts[1].strip().strip("`")
        window = before_parts[2].strip()
        period = profiles[variant][window]["2x"]["worst_month"]["period"]
        assert after_parts[5].strip() == period
        assert before_parts[:5] == after_parts[:5]
        assert before_parts[6:] == after_parts[6:]
