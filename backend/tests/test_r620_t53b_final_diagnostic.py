"""R620-T53B 最终只读诊断封装测试。"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r620_t53b_final_diagnostic.py"


def _module():
    spec = importlib.util.spec_from_file_location("research_r620_t53b_final_diagnostic", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


MODULE = _module()


def test_identity_and_no_execution_surface() -> None:
    assert MODULE.RESEARCH_ID == "R620-T53B"
    assert MODULE.RESEARCH_TYPE == "diagnostic_simulation"
    assert MODULE.RESEARCH_PREREGISTRATION.endswith("r620_t53b_final_diagnostic_preregistration.json")
    text = RUNNER.read_text(encoding="utf-8")
    assert "run_with_evidence(" not in text
    assert "service.run(" not in text
    assert "run_with_evidence" not in text


def test_source_e_is_valid_and_diagnostic_only() -> None:
    source = MODULE._load_r620e(ROOT)
    assert source["prereg"].research_id == "R620E"
    assert source["result"].research_id == "R620E"
    assert source["result"].conclusion == "diagnostic_only"
    assert source["result"].gate_results["pass"] is True
    assert source["result"].gate_results["checks"]["no_new_backtest"]["pass"] is True


def test_standard_validation_declares_not_applicable() -> None:
    receipt = MODULE._standard_validation()
    assert receipt["gbm"]["status"] == "not_applicable"
    assert receipt["parameter_mc"]["status"] == "not_applicable"
    assert receipt["artifacts"] == []


def test_input_manifest_contains_frozen_source_e() -> None:
    hashes = MODULE._input_hashes(ROOT)
    assert hashes["r620e_result"] == MODULE.sha256(MODULE.R620E_RESULT)
    assert hashes["r620e_preregistration"] == MODULE.sha256(MODULE.R620E_PREREG)
    assert hashes["r620e_markdown"] == MODULE.sha256(MODULE.R620E_MARKDOWN)
