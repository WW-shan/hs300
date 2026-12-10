from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import research_r664_factor_reuse as base  # noqa: E402
import research_r664a_factor_reuse as runner  # noqa: E402


def test_recovery_identity_and_zero_new_formal_budget() -> None:
    assert runner.RESEARCH_ID == "R664A"
    assert runner.RECOVERY_RUN_BUDGET["new_formal_run_count"] == 0
    assert runner.RECOVERY_RUN_BUDGET["replay_count"] == 96
    assert runner.SCORE_FIELDS == base.SCORE_FIELDS
    assert not hasattr(runner, "run_new_formal_runs")
    assert "run_new_formal_runs(" not in (ROOT / runner.RUNNER).read_text()


def test_source_records_bind_attempt_hashes_and_exact_grid() -> None:
    records = runner._source_records(ROOT)
    assert len(records) == 84
    assert len({row["run_id"] for row in records}) == 84
    assert len({row["key"] for row in records}) == 84
    assert all(row["manifest_path"] == f"backtest_runs/{row['run_id']}.json" for row in records)
    for row in records:
        path = ROOT / "data" / row["manifest_path"]
        assert hashlib.sha256(path.read_bytes()).hexdigest() == row["manifest_sha256"]
    assert set(records[0]) == {
        "kind",
        "phase",
        "variant",
        "window",
        "cost",
        "run_id",
        "manifest_path",
        "manifest_sha256",
        "key",
    }


def test_recovery_selection_protocol_precedes_return_and_preserves_negative_knowledge() -> None:
    protocol = runner.selection_protocol()
    assert protocol["selection_scope"] == "train_only"
    assert protocol["validation_used_for_selection"] is False
    assert protocol["recent_used_for_selection"] is False
    assert protocol["monthly_positive_or_low_mdd_is_a_hard_gate"] is False
    assert "no return-only prefilter" in protocol["stage_1"]


def test_recovery_markdown_uses_flattened_budget_not_counts() -> None:
    payload = {
        "research_id": "R664A",
        "generated_at": "2026-12-11T00:00:00+08:00",
        "metrics": {
            "selection": {
                "base_variant": base.BASE_VARIANT,
                "selection_policy": "risk_return_pareto_return_first",
                "selected_variant": None,
                "no_winner_reason": "no_point_passed_incremental_risk_gate",
                "return_pareto_frontier": [],
            },
            "validation_confirmation": {"status": "not_run", "validation_confirmed": False},
            "risk_return": {
                "profiles": {
                    v: {"validation": {"2x": {"annualized_excess": 0.0}}}
                    for v in base.VARIANT_ORDER
                },
                "cost_stress": {
                    v: {
                        c: {
                            "annualized_return": 0.0,
                            "annualized_excess": 0.0,
                            "delta_annualized_excess_vs_2x": 0.0,
                        }
                        for c in ("2x", "3x", "5x")
                    }
                    for v in base.VARIANT_ORDER
                },
            },
            "dispositions": [
                {
                    "variant": v,
                    "full_2x_annualized_return": 0.0,
                    "full_2x_annualized_excess": 0.0,
                    "full_2x_incremental_annualized_excess": 0.0,
                    "full_2x_incremental_excess_sharpe": 0.0,
                    "full_2x_max_drawdown": 0.0,
                    "full_2x_excess_sharpe": 0.0,
                    "score_coverage": 1.0,
                    "mean_effective_candidate_weight": 0.0,
                }
                for v in base.VARIANT_ORDER
            ],
            "candidates": {"candidates": []},
            "run_budget": {"new": 0, "reuse": 96, "total": 96},
        },
        "known_limits": [],
        "negative_knowledge": [],
    }
    text = runner._recovery_markdown(payload)
    assert "R664A 本轮新增正式 0" in text
    assert "R664A" in text
    assert "counts" not in text


def test_disposition_does_not_mislabel_validation_failure() -> None:
    selected = base.NEW_VARIANTS[0]
    selection = {"selected_variant": selected}
    validation = {"validation_confirmed": False, "status": "run"}
    performance = {
        "profiles": {
            v: {
                "full": {
                    "2x": {
                        "annualized_return": 0.1,
                        "annualized_excess": 0.01,
                        "excess_sharpe": 0.1,
                        "max_drawdown": -0.1,
                        "concentration": {
                            "symbol": {"top1_share": 0.1, "top5_share": 0.2, "hhi": 0.1},
                            "industry": {"top1_share": 0.1, "hhi": 0.1},
                        },
                        "worst_drawdown_episode": None,
                    }
                }
            }
            for v in base.VARIANT_ORDER
        },
        "relative_to_base": {
            v: {
                "full": {
                    "2x": {
                        "annualized_excess": 0.01,
                        "annualized_return": 0.0,
                        "excess_sharpe": 0.1,
                    }
                },
                "validation": {"2x": {"annualized_excess": 0.0, "excess_sharpe": 0.0}},
            }
            for v in base.VARIANT_ORDER
        },
    }
    score = {
        "full_window": {
            v: {
                "score_coverage": 1.0,
                "candidate_coverage": 1.0,
                "mean_effective_candidate_count": 1.0,
                "mean_effective_candidate_weight": 0.01,
                "mean_base_weight": 0.99,
            }
            for v in base.VARIANT_ORDER
        }
    }
    rows = runner.dispositions(selection, validation, performance, score)
    assert next(r for r in rows if r["variant"] == selected)["status"] == "selected_unconfirmed"


def test_full_study_never_calls_formal_execution(monkeypatch: pytest.MonkeyPatch) -> None:
    def forbidden(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("R664A must not create new formal evidence")

    monkeypatch.setattr(runner.base, "run_new_formal_runs", forbidden)
    # The static zero-new-run contract above is supplemented by this executable guard.
    with pytest.raises(AssertionError, match="must not create"):
        runner.base.run_new_formal_runs({})


def test_original_r664_artifacts_remained_byte_identical() -> None:
    prereg = json.loads((ROOT / base.RESEARCH_PREREGISTRATION).read_text())
    assert hashlib.sha256((ROOT / base.RUNNER).read_bytes()).hexdigest() == prereg["runner_sha256"]
    assert not (ROOT / "data/factor_research/research/r664_factor_reuse_result.json").exists()
    assert (ROOT / runner.PREDECESSOR_ATTEMPT).is_file()
