from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_relative_gate_reaudit.py"


def _module():
    spec = importlib.util.spec_from_file_location(
        "relative_gate_reaudit_test", RUNNER
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _frozen_result_fixture() -> dict:
    return {
        "research_id": "R-TEST",
        "research_type": "project_formal",
        "conclusion": "rejected",
        "metrics": {
            "full": {
                "2x": {
                    "start": "2022-05-05",
                    "end": "2026-11-05",
                    "stats": {
                        "annual_return": 0.09,
                        "sharpe": 0.75,
                        "max_drawdown": -0.12,
                        "total_return": 0.44,
                    },
                    "comparison": {
                        "returns_observations": 1093,
                        "strategy_return": 0.44,
                        "hs300_return": 0.02,
                        "excess_hs300": 0.42,
                        "excess_equal_weight": 0.02,
                        "yearly": [
                            {"year": "2022", "hs300_return": -0.05, "strategy_return": 0.02},
                            {"year": "2023", "hs300_return": -0.10, "strategy_return": 0.10},
                            {"year": "2024", "hs300_return": 0.15, "strategy_return": 0.12},
                            {"year": "2025", "hs300_return": 0.18, "strategy_return": 0.10},
                            {"year": "2026", "hs300_return": -0.11, "strategy_return": 0.03},
                        ],
                    },
                }
            },
            "recent": {
                "2x": {
                    "start": "2025-10-14",
                    "end": "2026-11-05",
                    "stats": {"annual_return": 0.08, "sharpe": 0.60},
                    "comparison": {
                        "returns_observations": 258,
                        "strategy_return": 0.08,
                        "hs300_return": -0.09,
                        "excess_hs300": 0.17,
                        "excess_equal_weight": 0.10,
                        "yearly": [
                            {"year": "2025", "hs300_return": 0.18, "strategy_return": 0.04},
                            {"year": "2026", "hs300_return": -0.11, "strategy_return": 0.02},
                        ],
                    },
                }
            },
            "validation": {
                "2x": {
                    "start": "2025-01-01",
                    "end": "2025-10-13",
                    "stats": {"annual_return": 0.01, "sharpe": 0.20},
                    "comparison": {
                        "returns_observations": 186,
                        "strategy_return": 0.007,
                        "hs300_return": 0.17,
                        "excess_hs300": -0.163,
                        "excess_equal_weight": -0.20,
                    },
                }
            },
        },
    }


def test_runner_declares_derived_contract_and_sources() -> None:
    text = RUNNER.read_text(encoding="utf-8")
    assert 'RESEARCH_TYPE = "derived_analysis_only"' in text
    assert "r_gate_excess_001_preregistration.json" in text
    assert "r555b_neutralization_shrink_mc_result.json" in text
    assert "r557c_ready_cash_safety_confirmation_result.json" in text
    assert "r558_ready_parameter_mc_result.json" in text


def test_annualize_handles_compound_and_guards() -> None:
    module = _module()
    annual = module.annualize_total_return(0.38, 1093)
    assert annual is not None
    assert 0.07 < annual < 0.09
    assert module.annualize_total_return(-1.0, 252) is None
    assert module.annualize_total_return(0.10, 0) is None


def test_extract_metrics_uses_frozen_comparison_and_yearly_captures() -> None:
    module = _module()
    metrics = module.extract_relative_metrics(_frozen_result_fixture())
    assert metrics["excess_hs300_annual"] > 0.08
    assert metrics["excess_hs300_recent"] > 0
    assert metrics["excess_sharpe"] > 0.4
    assert metrics["downside_capture"] < 0
    assert 0 < metrics["upside_capture"] < 1
    assert metrics["capture_method"] == "yearly_frequency_proxy"
    assert metrics["validation_excess_hs300"] is not None
    assert metrics["validation_excess_hs300"] < 0


def test_core_excess_gate_passes_majority_of_gates() -> None:
    module = _module()
    metrics = module.extract_relative_metrics(_frozen_result_fixture())
    evaluation = module.evaluate_core_excess(metrics)
    assert evaluation["gates"]["excess_hs300_annual"] is True
    assert evaluation["gates"]["excess_hs300_recent"] is True
    assert evaluation["gates"]["excess_sharpe"] is True
    assert evaluation["status"] == "qualified_for_core_excess_review"


def test_strict_policy_rejects_defensive_capture_profile() -> None:
    module = _module()
    metrics = module.extract_relative_metrics(_frozen_result_fixture())
    strict = module.evaluate_strict_excess(metrics)
    assert strict["gates"]["downside_capture"] is True
    assert strict["gates"]["upside_capture"] is False
    assert strict["status"] == "rejected"
    assert "upside_capture" in strict["failed_reasons"]


def test_build_amendment_preserves_original_conclusion_and_hash() -> None:
    module = _module()
    source = _frozen_result_fixture()
    source_hash = "a" * 64
    metrics = module.extract_relative_metrics(source)
    amendment = module.build_amendment(
        "R-TEST",
        "data/factor_research/research/r_test_result.json",
        source_hash,
        source,
        metrics,
    )
    assert amendment["original"]["research_id"] == "R-TEST"
    assert amendment["original"]["sha256"] == source_hash
    assert amendment["original"]["conclusion"] == "rejected"
    assert amendment["relative_metrics"]["excess_hs300_annual"] > 0.08
    assert amendment["strict_evaluation"]["status"] == "rejected"
    assert amendment["core_evaluation"]["status"] == "qualified_for_core_excess_review"
    assert amendment["validation_diagnostic"]["validation_excess_positive"] is False
    assert amendment["recommended_conclusion"] == "watch_only"
    assert amendment["recommended_scope"] == "conditional_or_regime_only"


def test_render_markdown_includes_both_gate_profiles() -> None:
    module = _module()
    source = _frozen_result_fixture()
    metrics = module.extract_relative_metrics(source)
    amendment = module.build_amendment(
        "R-TEST",
        "data/factor_research/research/r_test_result.json",
        "b" * 64,
        source,
        metrics,
    )
    markdown = module.render_markdown(
        {
            "research_id": "R-GATE-EXCESS-001",
            "amendments": [amendment],
            "summary": {"strict_qualified": 0, "core_qualified": 1},
            "known_limits": ["frozen-result proxy"],
        }
    )
    assert "R-TEST" in markdown
    assert "严格" in markdown
    assert "核心" in markdown
    assert "上行" in markdown


def test_positive_validation_excess_changes_recommended_scope() -> None:
    module = _module()
    source = _frozen_result_fixture()
    source["metrics"]["validation"]["2x"]["comparison"]["excess_hs300"] = 0.05
    source["metrics"]["validation"]["2x"]["comparison"]["returns_observations"] = 186
    metrics = module.extract_relative_metrics(source)
    amendment = module.build_amendment(
        "R-TEST",
        "data/factor_research/research/r_test_result.json",
        "c" * 64,
        source,
        metrics,
    )
    assert amendment["validation_diagnostic"]["validation_excess_positive"] is True
    assert amendment["recommended_scope"] == "standalone_excess_review"


_PUBLISHED_DEFENSIVE_AMENDMENTS = (
    (
        "r555b",
        ROOT
        / "data/factor_research/research/r555b_excess_gate_amendment_2026-12-03.json",
    ),
    (
        "r557c",
        ROOT
        / "data/factor_research/research/r557c_excess_gate_amendment_2026-12-03.json",
    ),
    (
        "r558",
        ROOT
        / "data/factor_research/research/r558_excess_gate_amendment_2026-12-03.json",
    ),
)


def _load_amendment_relative_metrics(path: Path):
    payload = json.loads(path.read_text(encoding="utf-8"))
    return payload["amendment_id"], payload["relative_metrics"]


def test_published_defensive_amendments_pass_defensive_profile() -> None:
    from app.research.gate_policy_excess import evaluate_gate_policy_excess

    for label, path in _PUBLISHED_DEFENSIVE_AMENDMENTS:
        candidate_id, relative_metrics = _load_amendment_relative_metrics(path)
        result = evaluate_gate_policy_excess(
            {"id": candidate_id, "relative_metrics": relative_metrics},
            capture_profile="defensive",
        )
        assert result["capture_profile"] == "defensive", label
        assert result["hard_gates_pass"] is True, label
        assert result["status"] == "qualified_for_excess_review", label


def test_published_defensive_amendments_fail_symmetric_profile() -> None:
    from app.research.gate_policy_excess import evaluate_gate_policy_excess

    for label, path in _PUBLISHED_DEFENSIVE_AMENDMENTS:
        candidate_id, relative_metrics = _load_amendment_relative_metrics(path)
        result = evaluate_gate_policy_excess(
            {"id": candidate_id, "relative_metrics": relative_metrics},
            capture_profile="symmetric",
        )
        assert result["capture_profile"] == "symmetric", label
        assert result["gates"]["upside_capture"] is False, label
        assert result["status"] == "rejected", label
