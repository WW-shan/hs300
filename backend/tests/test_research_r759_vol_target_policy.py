from __future__ import annotations

import importlib.util
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r759_vol_target_policy.py"


def _runner() -> Any:
    spec = importlib.util.spec_from_file_location("r759_synthetic", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@dataclass
class _Config:
    position_sizing: str = "equal"
    position_policy: str | None = None
    position_policy_params: dict[str, Any] | None = None
    max_exposure_pct: float = 1.0


def test_policy_config_is_fixed_and_does_not_enable_leverage() -> None:
    runner = _runner()
    config = runner.policy_config(_Config())
    assert config.position_sizing == "policy"
    assert config.position_policy == runner.POLICY_ID
    assert config.position_policy_params == runner.POLICY_PARAMS
    assert config.max_exposure_pct == 1.0


def test_policy_check_replaces_no_policy_gate_with_exact_binding() -> None:
    runner = _runner()
    config = runner.policy_config(_Config())
    checks = runner.policy_config_checks(
        {"position_sizing": False, "no_policy": False, "other": True}, config
    )
    assert checks == {"other": True, "policy_binding": True}
    wrong = runner.policy_config(_Config())
    wrong.position_policy_params = {"target": 0.1, "lookback": 60, "floor": 0.5}
    checks = runner.policy_config_checks(
        {"position_sizing": False, "no_policy": False, "other": True}, wrong
    )
    assert checks["policy_binding"] is False


def test_base_module_configures_score_neutral_candidate() -> None:
    runner = _runner()
    module = runner._base_module()
    module._module = runner._module_high(module)
    arm = module._module()
    assert arm.engine.FACTOR_DIRECTION == runner.DIRECTION
    assert arm.engine.candidate_spec()["candidate_weight"] == runner.WEIGHT
    assert runner.CANDIDATE != runner.CONTROL
