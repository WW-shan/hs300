from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r660_execution_budget_attribution.py"
AMENDMENT = (
    ROOT
    / "data"
    / "factor_research"
    / "research"
    / "r659a_markdown_month_label_amendment_2026-12-10.json"
)


def _runner():
    assert RUNNER.is_file(), f"missing R660 runner: {RUNNER}"
    spec = importlib.util.spec_from_file_location(
        "research_r660_execution_budget_attribution_test", RUNNER
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_scope_is_read_only_derived_analysis() -> None:
    module = _runner()
    assert module.RESEARCH_ID == "R660"
    assert module.RESEARCH_TYPE == "derived_analysis_only"
    assert module.BASE_VARIANT == "p10_c3"
    assert module.CANDIDATE_VARIANT == "p15_c3"
    assert module.CONTROL_VARIANTS == ("p10_c5", "p15_c5")
    assert module.output_policy() == {
        "active_version": None,
        "orders_generated": False,
        "paper_target_generated": False,
        "production_enabled": False,
    }


def test_period_deltas_compound_published_monthly_rows() -> None:
    module = _runner()
    base = [
        {"period": "2024-01", "strategy_return": 0.10, "benchmark_return": 0.02},
        {"period": "2024-02", "strategy_return": -0.05, "benchmark_return": 0.01},
        {"period": "2025-01", "strategy_return": 0.20, "benchmark_return": 0.05},
    ]
    candidate = [
        {"period": "2024-01", "strategy_return": 0.08, "benchmark_return": 0.02},
        {"period": "2024-02", "strategy_return": -0.03, "benchmark_return": 0.01},
        {"period": "2025-01", "strategy_return": 0.12, "benchmark_return": 0.05},
    ]
    result = module.compare_period_rows(base, candidate)
    annual = {row["period"]: row for row in result["annual"]}
    quarterly = {row["period"]: row for row in result["quarterly"]}
    monthly = {row["period"]: row for row in result["monthly"]}
    assert annual["2024"]["base_return"] == pytest.approx(0.045)
    assert annual["2024"]["candidate_return"] == pytest.approx(0.0476)
    assert annual["2024"]["return_delta_pp"] == pytest.approx(0.26)
    assert quarterly["2024Q1"]["return_delta_pp"] == pytest.approx(0.26)
    assert monthly["2025-01"]["return_delta_pp"] == pytest.approx(-8.0)
    assert result["summary"]["annual"]["return"]["improved_periods"] == 1
    assert result["summary"]["annual"]["return"]["lost_periods"] == 1
    assert result["summary"]["annual"]["return"]["improved"] == ["2024"]
    assert result["summary"]["annual"]["return"]["lost"] == ["2025"]


def test_concentration_delta_reports_top_rows_and_hhi() -> None:
    module = _runner()
    base = {
        "top1_share": 0.20,
        "top5_share": 0.60,
        "hhi": 0.10,
        "rows": [
            {"key": "A", "display": "Alpha", "net_pnl": 100.0},
            {"key": "B", "display": "Beta", "net_pnl": 50.0},
        ],
    }
    candidate = {
        "top1_share": 0.12,
        "top5_share": 0.45,
        "hhi": 0.06,
        "rows": [
            {"key": "B", "display": "Beta", "net_pnl": 80.0},
            {"key": "C", "display": "Gamma", "net_pnl": 20.0},
        ],
    }
    result = module.compare_concentration(base, candidate)
    assert result["top1_share_delta"] == pytest.approx(-0.08)
    assert result["top5_share_delta"] == pytest.approx(-0.15)
    assert result["hhi_delta"] == pytest.approx(-0.04)
    assert [row["key"] for row in result["top_rows"]][:2] == ["A", "B"]
    assert next(row for row in result["top_rows"] if row["key"] == "C")["candidate_net_pnl"] == 20.0


def test_worst_drawdown_comparison_reports_recovery_delta() -> None:
    module = _runner()
    base = {
        "max_drawdown": -0.20,
        "trough_date": "2024-02-01",
        "recovery_date": None,
        "calendar_days_to_trough": 30,
        "calendar_days_to_recovery": None,
        "trading_days_to_recovery": None,
        "recovered": False,
    }
    candidate = {
        "max_drawdown": -0.15,
        "trough_date": "2024-02-05",
        "recovery_date": "2024-03-01",
        "calendar_days_to_trough": 20,
        "calendar_days_to_recovery": 25,
        "trading_days_to_recovery": 15,
        "recovered": True,
    }
    result = module.compare_worst_drawdown(base, candidate)
    assert result["mdd_delta_pp"] == pytest.approx(5.0)
    assert result["calendar_days_to_trough_delta"] == -10
    assert result["calendar_days_to_recovery_delta"] is None
    assert result["base"]["recovered"] is False
    assert result["candidate"]["recovered"] is True


def test_source_binding_uses_published_r659a_result_only() -> None:
    module = _runner()
    binding = module.load_source_binding(ROOT)
    assert binding["r659a_result_sha256"] == (
        "f0842b77f3d1646289da0653f3dc4305e14e94781d152f5dcf2cc7fb870cf6ef"
    )
    assert binding["payload"]["research_id"] == "R659A"
    assert binding["payload"]["research_type"] == "diagnostic_simulation"
    assert binding["payload"]["output_policy"]["active_version"] is None
    assert len(binding["manifest_hashes"]) == 48
    assert binding["payload"]["metrics"]["validation"]["reselect_performed"] is False


def test_attribution_reports_core_p15_vs_p10_deltas() -> None:
    module = _runner()
    result = module.build_attribution(module.load_source_binding(ROOT))
    full = result["windows"]["full"]
    validation = result["windows"]["validation"]
    assert full["cost_deltas"]["2x"]["annualized_return_delta_pp"] == pytest.approx(-1.85, abs=0.01)
    assert full["cost_deltas"]["2x"]["mdd_delta_pp"] == pytest.approx(0.85, abs=0.01)
    assert validation["cost_deltas"]["2x"]["annualized_excess_delta_pp"] == pytest.approx(3.94, abs=0.01)
    assert full["concentration"]["symbol"]["top5_share_delta"] < 0
    assert validation["concentration"]["symbol"]["top1_share_delta"] < 0
    assert full["drawdowns"]["worst"]["candidate"]["recovered"] is True
    assert result["verdict"]["active_version"] is None
    assert result["verdict"]["reselect_performed"] is False


def test_preregistration_payload_validates_for_derived_analysis_only() -> None:
    from app.factor_research.research_contract import ResearchPreregistration

    module = _runner()
    variants = (module.BASE_VARIANT, module.CANDIDATE_VARIANT, *module.CONTROL_VARIANTS)
    costs_by_window = {
        "full": ("2x", "3x", "5x"),
        "train": ("2x", "3x"),
        "validation": ("2x", "3x"),
        "recent": ("2x", "3x"),
        "f1": ("2x",),
        "f2": ("2x",),
        "f3": ("2x",),
    }
    keys = (
        f"{variant}|{window}|{cost}"
        for variant in variants
        for window, costs in costs_by_window.items()
        for cost in costs
    )
    manifest_hashes = {key: f"{index:064x}" for index, key in enumerate(keys)}
    assert len(manifest_hashes) == 48
    source_binding = {
        "r659a_result_sha256": "a" * 64,
        "r659a_markdown_sha256": "b" * 64,
        "r659a_prereg_sha256": "c" * 64,
        "r659a_runner_sha256": "d" * 64,
        "r658_runner_sha256": "e" * 64,
        "manifest_hashes": manifest_hashes,
    }
    payload = module.preregistration_payload(
        ROOT,
        source_binding=source_binding,
    )
    prereg = ResearchPreregistration.model_validate(payload)
    assert prereg.research_id == "R660"
    assert prereg.research_type == "derived_analysis_only"
    assert prereg.parameters["comparison"]["primary"] == ["p10_c3", "p15_c3"]
    assert prereg.parameters["standard_validation"]["gbm"]["required"] is False
    assert prereg.gates["reselect_performed"] is False
    assert prereg.gates["factor_promoted"] is False
    assert prereg.output_policy.active_version is None
    assert len(prereg.input_hashes) >= 50


def test_r659a_month_label_amendment_preserves_original_bytes() -> None:
    assert AMENDMENT.is_file(), f"missing amendment: {AMENDMENT}"
    sidecar = AMENDMENT.with_name(AMENDMENT.name + ".sha256")
    assert sidecar.is_file()
    parts = sidecar.read_text(encoding="ascii").strip().split()
    assert parts[1] == AMENDMENT.name
    import hashlib

    assert parts[0] == hashlib.sha256(AMENDMENT.read_bytes()).hexdigest()
    payload = json.loads(AMENDMENT.read_text(encoding="utf-8"))
    assert payload["kind"] == "research_markdown_month_label_amendment"
    assert payload["original"]["result_sha256"] == (
        "f0842b77f3d1646289da0653f3dc4305e14e94781d152f5dcf2cc7fb870cf6ef"
    )
    assert payload["defect"]["markdown_rendered_month_label"] is None
    assert payload["verification"]["json_month_periods_are_correct"] is True
    assert payload["disposition"] == "documentation_only_no_original_byte_change"
    assert payload["output_policy"]["active_version"] is None


def test_published_r660_result_and_ledger_are_bound() -> None:
    import hashlib

    from app.factor_research.ledger import ResearchLedger

    result = (
        ROOT
        / "data"
        / "factor_research"
        / "research"
        / "r660_execution_budget_attribution_result.json"
    )
    markdown = result.with_suffix(".md")
    assert result.is_file() and markdown.is_file()
    for path in (result, markdown):
        sidecar = path.with_name(path.name + ".sha256")
        parts = sidecar.read_text(encoding="ascii").strip().split()
        assert parts == [hashlib.sha256(path.read_bytes()).hexdigest(), path.name]
    payload = json.loads(result.read_text(encoding="utf-8"))
    assert payload["research_id"] == "R660"
    assert payload["research_type"] == "derived_analysis_only"
    assert payload["output_policy"]["active_version"] is None
    assert payload["gate_results"]["new_backtests_executed"] == 0
    assert payload["gate_results"]["source_manifest_count"] == 48
    ledger = ResearchLedger(ROOT / "data")
    ledger.verify()
    rows = [
        row
        for row in ledger.records()
        if row.operation == "r660_execution_budget_attribution_published"
    ]
    assert len(rows) == 1
    assert rows[0].verdict == "diagnostic_only"
    assert {
        ref["path"] for ref in rows[0].evidence_refs
    } == {
        "factor_research/research/r660_execution_budget_attribution_result.json",
        "factor_research/research/r660_execution_budget_attribution_result.md",
    }
