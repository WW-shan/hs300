from __future__ import annotations

import hashlib
import json
from pathlib import Path

from app.factor_research.ledger import ResearchLedger

ROOT = Path(__file__).resolve().parents[2]
RESEARCH = ROOT / "data/factor_research/research"


def _verified(name: str) -> tuple[dict, str]:
    path = RESEARCH / name
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    assert path.with_name(path.name + ".sha256").read_text(encoding="ascii") == f"{digest}  {path.name}\n"
    return json.loads(path.read_text(encoding="utf-8")), digest


def test_r667c_result_identity_and_no_portfolio_activation() -> None:
    result, digest = _verified("r667c_financial_increment_recovery_result.json")
    prereg, prereg_digest = _verified("r667c_financial_increment_recovery_preregistration.json")
    assert digest == "8b535e879b9c38f1a64ec1b6aad1ad4741c8726cbd658a5b243c2e62531824ec"
    assert prereg_digest == "3f93ac30cad1a39988de485db69bf549c48712f6a6acb1a0de667f492a6ded2d"
    assert result["preregistration_sha256"] == prereg_digest
    assert result["runner_sha256"] == prereg["runner_sha256"]
    assert result["runner_sha256"] == hashlib.sha256((ROOT / result["runner"]).read_bytes()).hexdigest()
    assert result["formal_evidence"] is None
    assert result["metrics"]["new_formal_runs"] == 0
    assert result["metrics"]["portfolio_backtests"] == 0
    assert result["output_policy"] == {"active_version": None, "orders_generated": False, "paper_target_generated": False, "production_enabled": False}


def test_r667c_train_only_watch_candidate_and_adverse_disclosure() -> None:
    result, _ = _verified("r667c_financial_increment_recovery_result.json")
    disposition = result["metrics"]["disposition"]
    assert result["conclusion"] == "watch_only"
    assert disposition["watch_candidate"]["factor_id"] == "revenue_yoy_latest"
    assert disposition["watch_candidate"]["direction"] == "low"
    assert disposition["train_only"] is True
    assert result["gate_results"]["validation_recent_full_used_for_selection"] is False
    factors = result["metrics"]["factors"]
    assert factors["management_expense_ratio_ttm_low"]["train_eligible"] is False
    assert factors["revenue_yoy_latest"]["train_eligible"] is True
    for horizon, train_mean, train_t, validation_mean in [("20", 0.046702, 2.925503, -0.112898), ("60", 0.107561, 4.576162, -0.132391)]:
        partial = factors["revenue_yoy_latest"]["horizons"][horizon]["partial_ic"]["windows"]
        assert partial["train"]["directional_mean"] == train_mean
        assert partial["train"]["nw_t_directional"] == train_t
        assert partial["validation"]["directional_mean"] == validation_mean
        assert partial["recent"]["directional_mean"] < 0


def test_r667c_ledger_matches_result_metrics() -> None:
    result, digest = _verified("r667c_financial_increment_recovery_result.json")
    ledger = ResearchLedger(ROOT / "data")
    ledger.verify()
    record = next(row for row in ledger.records() if row.record_id == "lr_c7585e065c25492faf1838e4")
    assert record.input_fingerprints["result_sha256"] == digest
    assert record.metrics == result["metrics"]
    assert record.verdict == "watch_only"
