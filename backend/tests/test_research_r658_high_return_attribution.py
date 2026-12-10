from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r658_high_return_attribution.py"


def _runner() -> Any:
    assert RUNNER.is_file(), f"missing R658 runner: {RUNNER}"
    spec = importlib.util.spec_from_file_location(
        "research_r658_high_return_attribution_test", RUNNER
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_scope_is_derived_analysis_only_with_six_replays() -> None:
    module = _runner()

    assert module.RESEARCH_TYPE == "derived_analysis_only"
    assert module.RESEARCH_PREREGISTRATION == (
        "data/factor_research/research/"
        "r658_high_return_attribution_preregistration.json"
    )
    assert tuple(module.VARIANT_ORDER) == (
        "base_k6",
        "k6_cq_w0p25",
        "k7_cq_w0p25",
    )
    assert tuple(module.REPLAY_WINDOWS) == ("full", "validation")
    plan = module.replay_plan()
    assert len(plan) == 6
    assert {(row["variant"], row["window"], row["cost"]) for row in plan} == {
        (variant, window, "2x")
        for variant in module.VARIANT_ORDER
        for window in module.REPLAY_WINDOWS
    }
    assert module.output_policy() == {
        "active_version": None,
        "orders_generated": False,
        "paper_target_generated": False,
        "production_enabled": False,
    }


def test_period_summary_compounds_strategy_and_benchmark_by_month_and_quarter() -> None:
    module = _runner()
    strategy = {
        "2024-01-31": 0.10,
        "2024-02-01": -0.05,
        "2024-04-01": 0.20,
    }
    benchmark = {
        "2024-01-31": 0.02,
        "2024-02-01": -0.01,
        "2024-04-01": 0.05,
    }

    monthly = module.period_summary(strategy, benchmark, frequency="monthly")
    assert monthly == [
        {
            "period": "2024-01",
            "observations": 1,
            "benchmark_observations": 1,
            "strategy_return": 0.1,
            "benchmark_return": 0.02,
            "excess": 0.08,
            "strategy_mdd": 0.0,
            "benchmark_mdd": 0.0,
        },
        {
            "period": "2024-02",
            "observations": 1,
            "benchmark_observations": 1,
            "strategy_return": -0.05,
            "benchmark_return": -0.01,
            "excess": -0.04,
            "strategy_mdd": -0.05,
            "benchmark_mdd": -0.01,
        },
        {
            "period": "2024-04",
            "observations": 1,
            "benchmark_observations": 1,
            "strategy_return": 0.2,
            "benchmark_return": 0.05,
            "excess": 0.15,
            "strategy_mdd": 0.0,
            "benchmark_mdd": 0.0,
        },
    ]

    quarterly = module.period_summary(strategy, benchmark, frequency="quarterly")
    assert [row["period"] for row in quarterly] == ["2024Q1", "2024Q2"]
    assert quarterly[0]["observations"] == 2
    assert quarterly[0]["strategy_return"] == pytest.approx(0.045)
    assert quarterly[0]["benchmark_return"] == pytest.approx(0.0098)
    assert quarterly[0]["excess"] == pytest.approx(0.0352)
    assert quarterly[0]["strategy_mdd"] == pytest.approx(-0.05)
    assert quarterly[0]["benchmark_mdd"] == pytest.approx(-0.01)
    assert quarterly[1]["strategy_return"] == pytest.approx(0.2)
    assert quarterly[1]["benchmark_return"] == pytest.approx(0.05)
    assert quarterly[1]["excess"] == pytest.approx(0.15)


def test_drawdown_episodes_report_peak_trough_recovery_and_days() -> None:
    module = _runner()
    curve = [
        {"date": "2024-01-01", "value": 100.0},
        {"date": "2024-01-02", "value": 120.0},
        {"date": "2024-01-03", "value": 90.0},
        {"date": "2024-02-01", "value": 120.0},
        {"date": "2024-03-01", "value": 180.0},
        {"date": "2024-04-01", "value": 144.0},
        {"date": "2024-05-01", "value": 190.0},
    ]

    episodes = module.drawdown_episodes(curve)
    assert episodes[0]["peak_date"] == "2024-01-02"
    assert episodes[0]["trough_date"] == "2024-01-03"
    assert episodes[0]["recovery_date"] == "2024-02-01"
    assert episodes[0]["max_drawdown"] == pytest.approx(-0.25)
    assert episodes[0]["trading_days_to_trough"] == 1
    assert episodes[0]["trading_days_to_recovery"] == 1
    assert episodes[0]["recovered"] is True
    assert episodes[1]["peak_date"] == "2024-03-01"
    assert episodes[1]["trough_date"] == "2024-04-01"
    assert episodes[1]["recovery_date"] == "2024-05-01"
    assert episodes[1]["max_drawdown"] == pytest.approx(-0.20)


def test_contribution_concentration_uses_positive_net_contributions() -> None:
    module = _runner()
    result = module.concentration_metrics({"A": 50.0, "B": 30.0, "C": 20.0, "D": -100.0})

    assert result["positive_contributors"] == 3
    assert result["top1_share"] == pytest.approx(0.5)
    assert result["top5_share"] == pytest.approx(1.0)
    assert result["hhi"] == pytest.approx(0.38)
    assert result["total_positive_pnl"] == pytest.approx(100.0)


def test_replay_validation_fails_closed_on_curve_stats_or_trade_count() -> None:
    module = _runner()
    source = {
        "metrics": {"comparison": {"curve_sha256": "a" * 64}},
        "stats": {"annual_return": 0.2, "max_drawdown": -0.1, "n_trades": 3.0},
        "trade_count": 3,
    }
    stats = {"annual_return": 0.2, "max_drawdown": -0.1, "n_trades": 3.0}

    checks = module.validate_replay(
        source=source,
        curve_sha256="a" * 64,
        stats=stats,
        trade_count=3,
    )
    assert checks == {
        "curve_sha_match": True,
        "stats_match": True,
        "trade_count_match": True,
    }

    with pytest.raises(RuntimeError, match="curve_sha_match"):
        module.validate_replay(
            source=source,
            curve_sha256="b" * 64,
            stats=stats,
            trade_count=3,
        )
    with pytest.raises(RuntimeError, match="stats_match"):
        module.validate_replay(
            source=source,
            curve_sha256="a" * 64,
            stats={**stats, "annual_return": 0.19},
            trade_count=3,
        )
    with pytest.raises(RuntimeError, match="trade_count_match"):
        module.validate_replay(
            source=source,
            curve_sha256="a" * 64,
            stats=stats,
            trade_count=4,
        )


def test_profile_reports_monthly_mdd_drawdown_episode_and_trade_concentration() -> None:
    module = _runner()
    replay = {
        "variant": "k6_cq_w0p25",
        "window": "validation",
        "cost": "2x",
        "curve": [
            {"date": "2024-12-31", "value": 100.0},
            {"date": "2025-01-02", "value": 110.0},
            {"date": "2025-01-31", "value": 105.0},
            {"date": "2025-02-03", "value": 100.0},
            {"date": "2025-03-03", "value": 115.0},
            {"date": "2025-04-01", "value": 120.0},
        ],
        "stats": {"total_return": 0.2, "annual_return": 0.2, "max_drawdown": -0.0909},
        "trades": [
            {"symbol": "A", "name": "Alpha", "pnl_amount": 100.0, "pnl_pct": 0.1},
            {"symbol": "B", "name": "Beta", "pnl_amount": 50.0, "pnl_pct": 0.05},
            {"symbol": "A", "name": "Alpha", "pnl_amount": -10.0, "pnl_pct": -0.01},
            {"symbol": "C", "name": "Gamma", "pnl_amount": -20.0, "pnl_pct": -0.02},
        ],
    }
    benchmark = {
        "2024-12-31": 0.0,
        "2025-01-02": 0.01,
        "2025-01-31": 0.02,
        "2025-02-03": -0.01,
        "2025-03-03": 0.01,
        "2025-04-01": 0.02,
    }

    profile = module.build_profile(
        replay,
        benchmark_returns=benchmark,
        industry_by_symbol={"A": "Tech", "B": "Tech", "C": "Financials"},
    )
    january = next(row for row in profile["periods"]["monthly"] if row["period"] == "2025-01")
    assert january["strategy_return"] == pytest.approx(0.05)
    assert january["strategy_mdd"] == pytest.approx(-0.05 / 1.10)

    worst = profile["drawdowns"][0]
    assert worst["peak_date"] == "2025-01-02"
    assert worst["trough_date"] == "2025-02-03"
    assert worst["recovery_date"] == "2025-03-03"
    assert worst["max_drawdown"] == pytest.approx(100.0 / 110.0 - 1.0)
    assert worst["trading_days_to_recovery"] == 1

    symbol_concentration = profile["contributions"]["symbol"]["concentration"]
    assert symbol_concentration["top1_share"] == pytest.approx(90.0 / 140.0)
    assert symbol_concentration["top5_share"] == pytest.approx(1.0)
    assert symbol_concentration["hhi"] == pytest.approx((90.0 / 140.0) ** 2 + (50.0 / 140.0) ** 2)
    industry = profile["contributions"]["industry"]
    assert industry["concentration"]["top1_share"] == pytest.approx(1.0)
    assert industry["concentration"]["hhi"] == pytest.approx(1.0)
    assert industry["rows"][0]["key"] == "Tech"
    assert industry["rows"][0]["net_pnl"] == pytest.approx(140.0)


def test_yearly_reconciliation_requires_exact_r657a_yearly_values() -> None:
    module = _runner()
    strategy = {"2025-01-02": 0.10, "2025-02-03": -0.05}
    benchmark = {"2025-01-02": 0.02, "2025-02-03": 0.01}
    published = [
        {
            "year": "2025",
            "strategy_return": 0.045,
            "hs300_return": 0.0302,
            "excess_hs300": 0.0148,
        }
    ]
    module.reconcile_yearly(published, strategy, benchmark)
    with pytest.raises(RuntimeError, match="yearly reconciliation"):
        module.reconcile_yearly(
            [{**published[0], "strategy_return": 0.05}],
            strategy,
            benchmark,
        )


def test_source_binding_reads_and_verifies_exactly_six_r657a_runs() -> None:
    module = _runner()
    binding = module.load_source_binding(ROOT)

    assert len(binding["runs"]) == 6
    assert set(binding["runs"]) == {
        f"{variant}|{window}|2x"
        for variant in module.VARIANT_ORDER
        for window in module.REPLAY_WINDOWS
    }
    assert binding["r657a_result_sha256"] == (
        "c954fe7dba4b2f2ec150b7b8886d5c3e8edbaa838a4fd0e0648c6bb8c6507d3d"
    )
    for _key, row in binding["runs"].items():
        assert row["run_id"]
        assert len(row["manifest_sha256"]) == 64
        assert len(row["curve_sha256"]) == 64
        assert int(row["trade_count"]) > 0
        assert row["formal_evidence"]["persistence"] == "saved"
        assert row["formal_evidence"]["lookahead"] == "passed"
        assert row["formal_evidence"]["execution_timing"] == "passed"


def test_preregistration_payload_validates_for_derived_analysis_only() -> None:
    from app.factor_research.research_contract import ResearchPreregistration

    module = _runner()
    digest = "a" * 64
    source_binding = {
        "r657a_result_sha256": digest,
        "r657a_markdown_sha256": "b" * 64,
        "r657a_prereg_sha256": "c" * 64,
        "r657a_runner_sha256": "d" * 64,
        "r657a_result": {
            "metrics": {
                "prepared_binding": {
                    "score_fingerprint": "e" * 64,
                    "snapshot_binding": {
                        "kline_daily_enriched_full": {"sha256": "f" * 64},
                        "matrix_generation": {"file_sha256": "1" * 64},
                        "current_members": {"sha256": "2" * 64},
                        "selected_symbols_sha256": "3" * 64,
                        "industry_sha256": "4" * 64,
                        "membership_sha256": "5" * 64,
                        "confirmed_pairs_sha256": "6" * 64,
                        "kline_daily_enriched_windows": {
                            window: {"sha256": "7" * 64}
                            for window in ("full", "train", "validation", "recent")
                        },
                    },
                },
                "helper_binding": {"combined_sha256": "8" * 64},
                "source_artifact_binding": {
                    f"source_{index}": {
                        "result_sha256": "9" * 64,
                        "preregistration_sha256": "a" * 64,
                        "runner_sha256": "b" * 64,
                    }
                    for index in range(8)
                },
            }
        },
        "manifest_hashes": {
            f"variant|window_{index}|2x": "c" * 64 for index in range(6)
        },
    }
    payload = module.preregistration_payload(ROOT, source_binding=source_binding)
    prereg = ResearchPreregistration.model_validate(payload)

    assert prereg.research_id == "R658"
    assert prereg.research_type == "derived_analysis_only"
    assert prereg.parameters["replay_contract"]["replay_count"] == 6
    assert prereg.parameters["replay_contract"]["curve_sha256_required"] is True
    assert prereg.parameters["standard_validation"]["gbm"]["required"] is False
    assert prereg.gates["reselect_performed"] is False
    assert prereg.gates["factor_promoted"] is False
    assert prereg.output_policy.active_version is None
    assert prereg.output_policy.orders_generated is False
    assert len(prereg.input_hashes) >= 30
