from __future__ import annotations

import copy
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
R630_PREREG = (
    ROOT
    / "data/factor_research/research/"
    "r630_fixed_current_universe_evaluation_preregistration.json"
)
POST_EFFECTIVE_CREATED_AT = "2026-12-09T00:00:00Z"
PRE_EFFECTIVE_CREATED_AT = "2026-12-07T23:59:59Z"
REQUIRED_RUNTIME_FILES = (
    "backtest/engine.py",
    "backtest/strategy.py",
    "backtest/matrix.py",
    "strategy/engine.py",
    "strategy/scoring.py",
)


def _standard_validation() -> dict:
    """构造现代预注册必需的标准验证声明；本测试不执行 GBM。"""
    return {
        "suite_version": "v1",
        "gbm": {"required": False, "status": "not_applicable"},
        "parameter_mc": {"required": False, "status": "not_applicable"},
    }


def _base_payload(**updates) -> dict:
    payload = {
        "schema_version": 1,
        "research_id": "R631-BINDING-TEST",
        "research_type": "diagnostic_simulation",
        "question": "组合回测是否绑定可复现输入？",
        "hypothesis": "缺少绑定时应 fail-closed。",
        "study_scope": "research_only",
        "runner": "scripts/research_r631_binding_fixture.py",
        "runner_sha256": "a" * 64,
        "data_source": "project_historical_fixture",
        "input_hashes": {"input": "b" * 64},
        "parameters": {"standard_validation": _standard_validation()},
        "sample": {"start": "2022-01-01", "end": "2026-11-05"},
        "execution": {
            "matching": "open_t+1",
            "cost_multiplier": 2,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "gates": {"known_limits": ["fixture only"]},
        "falsification_checks": ["binding fixture"],
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
        "created_at": POST_EFFECTIVE_CREATED_AT,
    }
    payload.update(updates)
    return payload


def _portfolio_payload(**updates) -> dict:
    """构造 R630 风格的完整组合回测预注册。"""
    payload = _base_payload(
        research_id="R631-PORTFOLIO-TEST",
        gates={
            "excess_sharpe_min": 0.4,
            "full_beats_static_control": True,
            "known_limits": ["fixture only"],
        },
    )
    windows = ("full", "train")
    payload["parameters"] = {
        "standard_validation": _standard_validation(),
        "portfolio_binding_required": True,
        "windows": {
            "full": {"start": "2022-01-01", "end": "2026-11-05"},
            "train": {"start": "2022-01-01", "end": "2024-12-31"},
        },
        "prepared_matrix_binding": {
            "measured_before_any_return_run": True,
            "windows": {
                "full": {
                    "symbols": 3,
                    "dates": 10,
                    "rows": 30,
                    "close_sha256": "c" * 64,
                },
                "train": {
                    "symbols": 3,
                    "dates": 5,
                    "rows": 15,
                    "close_sha256": "d" * 64,
                },
            },
        },
        "runtime_code_binding": {
            "code_sha256": "e" * 64,
            "measured_before_any_return_run": True,
            "files": {path: "f" * 64 for path in REQUIRED_RUNTIME_FILES},
        },
    }
    payload["input_hashes"] = {
        "kline_daily_enriched_full": "1" * 64,
        **{
            f"kline_daily_enriched_window_{window}": f"{index + 2}" * 64
            for index, window in enumerate(windows)
        },
        "runtime_code_sha256": "e" * 64,
        **{
            "runtime_"
            + path.removesuffix(".py").replace("/", "_")
            + "_py": "f" * 64
            for path in REQUIRED_RUNTIME_FILES
        },
    }
    payload.update(updates)
    return payload


def _validate(payload: dict):
    from app.factor_research.research_contract import ResearchPreregistration

    return ResearchPreregistration.model_validate(payload)


def test_reproducibility_binding_effective_at_is_declared() -> None:
    from app.factor_research.research_contract import (
        REPRODUCIBILITY_BINDING_EFFECTIVE_AT,
    )

    assert datetime(2026, 12, 8, tzinfo=UTC) == REPRODUCIBILITY_BINDING_EFFECTIVE_AT


def test_complete_portfolio_preregistration_passes() -> None:
    _validate(_portfolio_payload())


def test_new_portfolio_preregistration_requires_kline_tree_binding() -> None:
    payload = _portfolio_payload()
    del payload["input_hashes"]["kline_daily_enriched_window_train"]

    with pytest.raises(ValueError, match="kline tree binding") as exc_info:
        _validate(payload)
    assert "train" in str(exc_info.value)


def test_new_portfolio_preregistration_requires_full_kline_tree_binding() -> None:
    payload = _portfolio_payload()
    del payload["input_hashes"]["kline_daily_enriched_full"]

    with pytest.raises(ValueError, match="kline tree binding") as exc_info:
        _validate(payload)
    assert "kline_tree_full" in str(exc_info.value)


def test_new_portfolio_preregistration_requires_prepared_matrix_binding() -> None:
    payload = _portfolio_payload()
    del payload["parameters"]["prepared_matrix_binding"]

    with pytest.raises(ValueError, match="prepared matrix binding"):
        _validate(payload)


def test_new_portfolio_preregistration_requires_runtime_code_binding() -> None:
    payload = _portfolio_payload()
    del payload["parameters"]["runtime_code_binding"]
    for key in [key for key in payload["input_hashes"] if key.startswith("runtime_")]:
        del payload["input_hashes"][key]

    with pytest.raises(ValueError, match="runtime code binding"):
        _validate(payload)


def test_missing_runtime_file_is_named_in_error() -> None:
    payload = _portfolio_payload()
    del payload["parameters"]["runtime_code_binding"]["files"]["strategy/scoring.py"]
    del payload["input_hashes"]["runtime_strategy_scoring_py"]

    with pytest.raises(ValueError, match="runtime code binding") as exc_info:
        _validate(payload)
    assert "strategy/scoring.py" in str(exc_info.value)


def test_missing_prepared_matrix_field_is_named_in_error() -> None:
    payload = _portfolio_payload()
    del payload["parameters"]["prepared_matrix_binding"]["windows"]["full"]["rows"]

    with pytest.raises(ValueError, match="prepared matrix binding") as exc_info:
        _validate(payload)
    assert "full.rows" in str(exc_info.value)


def test_excess_gate_alone_triggers_binding_validation() -> None:
    payload = _portfolio_payload()
    payload["parameters"].pop("portfolio_binding_required")
    for key in ("prepared_matrix_binding", "runtime_code_binding"):
        payload["parameters"].pop(key)
    payload["input_hashes"] = {"input": "b" * 64}

    with pytest.raises(ValueError, match="reproducibility_binding"):
        _validate(payload)


def test_explicit_portfolio_flag_alone_triggers_binding_validation() -> None:
    payload = _portfolio_payload()
    payload["gates"] = {"known_limits": ["fixture only"]}
    for key in ("prepared_matrix_binding", "runtime_code_binding"):
        payload["parameters"].pop(key)
    payload["input_hashes"] = {"input": "b" * 64}

    with pytest.raises(ValueError, match="reproducibility_binding"):
        _validate(payload)


def test_grandfather_pre_effective_preregistration_ignores_missing_bindings() -> None:
    payload = _portfolio_payload(created_at=PRE_EFFECTIVE_CREATED_AT)
    for key in ("prepared_matrix_binding", "runtime_code_binding"):
        payload["parameters"].pop(key)
    payload["input_hashes"] = {"input": "b" * 64}

    _validate(payload)


def test_effective_gate_is_exact_utc_boundary_across_timezones() -> None:
    def without_bindings(payload: dict) -> dict:
        for key in ("prepared_matrix_binding", "runtime_code_binding"):
            payload["parameters"].pop(key)
        payload["input_hashes"] = {"input": "b" * 64}
        return payload

    _validate(without_bindings(_portfolio_payload(created_at="2026-12-08T07:59:59+08:00")))

    payload = without_bindings(_portfolio_payload(created_at="2026-12-08T08:00:00+08:00"))
    with pytest.raises(ValueError, match="reproducibility_binding"):
        _validate(payload)


@pytest.mark.parametrize(
    "name",
    ["r578_macro_gated_portfolio", "r601_r578_parameter_grid"],
)
def test_historical_portfolio_preregistrations_still_parse(name: str) -> None:
    path = ROOT / f"data/factor_research/research/{name}_preregistration.json"
    payload = json.loads(path.read_text(encoding="utf-8"))

    _validate(payload)


def test_r630_preregistration_with_post_effective_created_at_passes() -> None:
    payload = json.loads(R630_PREREG.read_text(encoding="utf-8"))
    payload["created_at"] = POST_EFFECTIVE_CREATED_AT

    _validate(payload)


def test_r630_original_is_still_grandfathered() -> None:
    payload = json.loads(R630_PREREG.read_text(encoding="utf-8"))

    _validate(payload)


@pytest.mark.parametrize(
    "research_type",
    [
        "statistical_screen",
        "attribution",
        "feasibility_probe",
        "derived_analysis_only",
    ],
)
def test_non_portfolio_research_types_are_not_affected(research_type: str) -> None:
    payload = _base_payload(
        research_type=research_type,
        input_hashes={"input": "b" * 64},
        gates={"known_limits": ["fixture only"]},
    )

    _validate(copy.deepcopy(payload))


def test_diagnostic_simulation_without_portfolio_semantics_is_not_affected() -> None:
    payload = _base_payload()

    _validate(payload)
