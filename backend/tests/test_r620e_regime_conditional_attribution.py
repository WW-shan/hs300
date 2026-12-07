"""R620E 冻结结果重投影合同测试。"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r620e_regime_conditional_attribution.py"


def _module():
    spec = importlib.util.spec_from_file_location(
        "research_r620e_regime_conditional_attribution", RUNNER
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


MODULE = _module()


def test_identity_and_no_new_backtest() -> None:
    assert MODULE.RESEARCH_ID == "R620E"
    assert MODULE.RESEARCH_TYPE == "diagnostic_simulation"
    assert MODULE.RESEARCH_PREREGISTRATION.endswith(
        "r620e_regime_conditional_attribution_preregistration.json"
    )
    assert MODULE.RUNNER == "scripts/research_r620e_regime_conditional_attribution.py"
    source = RUNNER.read_text(encoding="utf-8")
    assert "run_with_evidence(" not in source
    assert "service.run(" not in source


def test_standard_validation_is_explicitly_not_applicable() -> None:
    receipt = MODULE._standard_validation_declaration()
    assert receipt["suite_version"] == "v1"
    assert receipt["gbm"]["status"] == "not_applicable"
    assert receipt["parameter_mc"]["status"] == "not_applicable"
    assert receipt["artifacts"] == []


def test_source_contract_and_manifest_reconciliation() -> None:
    source = MODULE._load_source(ROOT)
    assert source["payload"]["research_id"] == "R620A"
    assert source["payload"]["conclusion"] == "rejected"
    assert source["payload"]["gate_results"]["daily_observations"] == 1092
    assert source["payload"]["gate_results"]["checks"]["baseline_score_matches_r578"] is True
    assert source["payload"]["gate_results"]["checks"]["one_backtest_run_only"] is True
    full_stats = source["payload"]["metrics"]["full_window"]["stats"]
    assert source["d_summary"] == source["a_result_summary"]
    assert all(full_stats[key] == value for key, value in source["d_summary"].items())


def test_derived_tables_are_complete() -> None:
    source = MODULE._load_source(ROOT)
    daily = MODULE._daily_groups(source)
    _, rolling = MODULE._rolling_groups(source)
    monthly = MODULE._monthly(source)
    macro = MODULE._macro(source)
    active = MODULE._active(source)
    assert len(daily) == 4
    assert all(row["observations"] >= MODULE.MIN_GROUP_OBS for row in daily)
    assert len(rolling) == 5
    assert all(row["observations"] >= MODULE.MIN_GROUP_OBS for row in rolling)
    assert len(monthly) == 12
    assert all(row["observations"] >= MODULE.MIN_MONTH_OBS for row in monthly)
    assert macro["macro_count"] == 18
    assert len(macro["macro_ids"]) == 18
    assert active["factor_count"] == 13
    assert active["by_period"]["2025"]["mean"] < active["by_period"]["2024"]["mean"]


def test_index_paths_recompute_from_official_local_series() -> None:
    r578 = MODULE._load_module("research_r578_macro_gated_portfolio")
    service = r578._service()
    path_2024 = MODULE._index_path(service, 2024)
    path_2025 = MODULE._index_path(service, 2025)
    assert path_2024["observations"] == 242
    assert path_2025["observations"] == 243
    assert path_2024["annual_return"] == path_2024["annual_return"]
    assert len(path_2024["quarterly_returns"]) == 4
    assert len(path_2025["quarterly_returns"]) == 4
