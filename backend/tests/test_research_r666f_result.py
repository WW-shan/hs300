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
    assert path.with_name(path.name + ".sha256").read_text(encoding="ascii") == (
        f"{digest}  {path.name}\n"
    )
    return json.loads(path.read_text(encoding="utf-8")), digest


def test_r666f_result_binds_frozen_recovery_and_exact_replay() -> None:
    result, result_sha = _verified("r666f_etf_share_state_screen_result.json")
    prereg, prereg_sha = _verified("r666f_etf_share_state_screen_preregistration.json")
    assert result_sha == "5178cc311662a93e8e4fd269bb1f34bfe5ea2eba1a4230175986c9b0bfed53de"
    assert prereg_sha == "1e86aa8ce9abd0227534eccabd2296f941e306797dea75a935540430dc9abff8"
    assert result["research_id"] == "R666F"
    assert result["preregistration_sha256"] == prereg_sha
    assert result["runner_sha256"] == prereg["runner_sha256"]
    assert result["runner_sha256"] == hashlib.sha256(
        (ROOT / result["runner"]).read_bytes()
    ).hexdigest()
    replay = result["metrics"]["source"]["replay"]
    assert all(replay["checks"].values())
    assert replay["new_formal_runs"] == 0
    assert result["metrics"]["source"]["daily_excess_sessions"] == 1092
    assert result["output_policy"] == {
        "active_version": None,
        "orders_generated": False,
        "paper_target_generated": False,
        "production_enabled": False,
    }


def test_r666f_train_disposition_is_negative_without_recent_reselection() -> None:
    result, _ = _verified("r666f_etf_share_state_screen_result.json")
    metrics = result["metrics"]
    assert result["conclusion"] == "rejected"
    disposition = metrics["disposition"]
    assert disposition["train_supported_for_watch_only"] is False
    assert disposition["validation_recent_full_used_for_selection"] is False
    for horizon in ("20", "60"):
        assert disposition["details"][horizon]["condition_positive"] is False
        assert disposition["details"][horizon]["controlled_positive"] is False
        assert disposition["details"][horizon]["hac_computable"] is True
        assert disposition["details"][horizon]["permutation_computable"] is True
    assert disposition["details"]["20"]["condition_difference"] == -0.009284950827309317
    assert disposition["details"]["20"]["controlled_high_daily_coefficient"] == (
        -0.0004740036834297728
    )
    assert disposition["details"]["60"]["condition_difference"] == -0.03080048490572064
    assert disposition["details"]["60"]["controlled_high_daily_coefficient"] == (
        -0.0004995724711462216
    )
    coverage = metrics["coverage_and_staleness"]
    assert coverage["missing_by_field"] == {
        "etf_share": 0,
        "erp": 0,
        "turnover_hhi_z": 14,
        "hs300_turnover_z": 14,
    }
    assert coverage["persistence"]["distinct_value_count"] == 55
    assert coverage["persistence"]["monthly_carry_is_independent_sample"] is False


def test_r666f_ledger_record_matches_result_metrics_and_hashes() -> None:
    result, result_sha = _verified("r666f_etf_share_state_screen_result.json")
    ledger = ResearchLedger(ROOT / "data")
    ledger.verify()
    record = next(
        row
        for row in ledger.records()
        if row.record_id == "lr_5ed487770fbb68825c08eb54"
    )
    assert record.operation == "r666f_etf_share_state_screen_published"
    assert record.input_fingerprints["result_sha256"] == result_sha
    assert record.input_fingerprints["preregistration_sha256"] == result[
        "preregistration_sha256"
    ]
    assert record.metrics == result["metrics"]
    assert record.verdict == "rejected"
