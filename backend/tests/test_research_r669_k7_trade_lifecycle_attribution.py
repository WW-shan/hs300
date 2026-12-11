from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r669_k7_trade_lifecycle_attribution.py"


def _runner() -> Any:
    assert RUNNER.is_file(), f"missing R669 runner: {RUNNER}"
    spec = importlib.util.spec_from_file_location(
        "research_r669_trade_lifecycle_test", RUNNER
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _trade(
    symbol: str = "000001.SZ",
    *,
    pnl: float = 100.0,
    duration: int = 5,
    entry: str = "2024-01-02",
    exit_date: str = "2024-01-09",
    reason: str = "signal",
    entry_value: float = 1_000.0,
) -> dict[str, Any]:
    return {
        "symbol": symbol,
        "name": symbol,
        "entry_date": entry,
        "exit_date": exit_date,
        "pnl_amount": pnl,
        "pnl_pct": pnl / entry_value,
        "duration": duration,
        "exit_reason": reason,
        "entry_value": entry_value,
        "exit_value": entry_value + pnl + 2.0,
        "shares": 100,
    }


def test_scope_is_derived_analysis_with_exactly_four_replays() -> None:
    module = _runner()
    assert module.RESEARCH_ID == "R669"
    assert module.RESEARCH_TYPE == "derived_analysis_only"
    plan = module.replay_plan()
    assert [(row["variant"], row["window"], row["cost"]) for row in plan] == [
        ("p10_c3", "full", "2x"),
        ("p10_c3", "validation", "2x"),
        ("p15_c3", "full", "2x"),
        ("p15_c3", "validation", "2x"),
    ]
    assert module.output_policy() == {
        "active_version": None,
        "orders_generated": False,
        "paper_target_generated": False,
        "production_enabled": False,
    }


def test_source_binding_explicitly_distinguishes_p10_reuse_and_p15_formal() -> None:
    module = _runner()
    binding = module.load_source_binding(ROOT)
    assert binding["r658_result_sha256"] == (
        "7ae99fb23c18fd8b4cfa9f28b608c248589c30915c52478e82bf95521a356aa8"
    )
    assert binding["r659a_result_sha256"] == (
        "f0842b77f3d1646289da0653f3dc4305e14e94781d152f5dcf2cc7fb870cf6ef"
    )
    assert binding["r660_result_sha256"] == (
        "0fc8d2bec25868149a21a27c3e800c28634ded01465ae54a9f64b35a4554f276"
    )
    assert len(binding["runs"]) == 4
    for plan in module.replay_plan():
        key = "|".join((plan["variant"], plan["window"], plan["cost"]))
        source = binding["runs"][key]
        assert source["variant"] == plan["variant"]
        assert source["window"] == plan["window"]
        assert source["cost"] == "2x"
        assert source["formal_evidence"]["persistence"] == "saved"
        assert source["formal_evidence"]["lookahead"] == "passed"
        assert source["formal_evidence"]["execution_timing"] == "passed"
        assert source["max_positions"] == (10 if plan["variant"] == "p10_c3" else 15)
        assert source["industry_cap"] == 3
    assert binding["runs"]["p10_c3|full|2x"]["run_id"] == "24ac4ccc15"
    assert binding["runs"]["p15_c3|full|2x"]["run_id"] == "869517297e"
    assert binding["runs"]["p15_c3|validation|2x"]["run_id"] == "122d31ef5c"


def test_duration_bucket_uses_confirmed_engine_units_and_rejects_invalid_values() -> None:
    module = _runner()
    assert module.duration_bucket(1) == "1_5"
    assert module.duration_bucket(5) == "1_5"
    assert module.duration_bucket(6) == "6_20"
    assert module.duration_bucket(20) == "6_20"
    assert module.duration_bucket(21) == "21_60"
    assert module.duration_bucket(60) == "21_60"
    assert module.duration_bucket(61) == "over_60"
    assert module.DURATION_SEMANTICS["unit"] == "trading_days"
    assert module.DURATION_SEMANTICS["entry_counted"] is False
    assert module.DURATION_SEMANTICS["entry_day_value"] == 0
    for value in (0, -1, None, 1.5, True, "5"):
        with pytest.raises((TypeError, ValueError)):
            module.duration_bucket(value)


def test_trade_metrics_include_payoff_profit_factor_and_cost_reconciliation() -> None:
    module = _runner()
    result = module.summarize_trades([
        _trade(pnl=100.0, entry_value=1_000.0),
        _trade(pnl=-50.0, entry_value=1_000.0),
        _trade(pnl=50.0, entry_value=500.0),
    ])
    assert result["trade_count"] == 3
    assert result["win_count"] == 2
    assert result["loss_count"] == 1
    assert result["net_pnl"] == pytest.approx(100.0)
    assert result["gross_profit"] == pytest.approx(150.0)
    assert result["gross_loss"] == pytest.approx(-50.0)
    assert result["profit_factor"] == pytest.approx(3.0)
    assert result["avg_win"] == pytest.approx(75.0)
    assert result["avg_loss"] == pytest.approx(-50.0)
    assert result["avg_win_loss_ratio"] == pytest.approx(1.5)
    assert result["win_rate"] == pytest.approx(2 / 3)
    assert result["pnl_reconciliation"]["trade_count"] == 3
    assert result["pnl_reconciliation"]["price_minus_pnl_amount"] == pytest.approx(6.0)


def test_empty_trade_metrics_are_unknown_not_fabricated_zero_rates() -> None:
    module = _runner()
    result = module.summarize_trades([])
    assert result["trade_count"] == 0
    assert result["win_rate"] is None
    assert result["profit_factor"] is None
    assert result["avg_win_loss_ratio"] is None
    assert result["mean_duration"] is None


def test_invalid_or_missing_pnl_fails_closed() -> None:
    module = _runner()
    for value in (None, True, float("nan"), float("inf"), "100"):
        trade = _trade()
        trade["pnl_amount"] = value
        with pytest.raises((TypeError, ValueError)):
            module.summarize_trades([trade])


def test_duration_calendar_validates_global_matrix_session_distance() -> None:
    module = _runner()
    matrix = type(
        "Matrix", (), {
            "symbols": ("000001.SZ",),
            "timestamp_labels": ("2024-01-02", "2024-01-03", "2024-01-08"),
        }
    )()
    prepared = type("Prepared", (), {"market_data": matrix})()
    trade = _trade(entry="2024-01-02", exit_date="2024-01-08", duration=2)
    result = module._validate_duration_calendar(
        [trade], prepared=prepared, label="sample"
    )
    assert result["global_session_calendar"] is True
    assert result["all_trade_durations_exact"] is True
    with pytest.raises(RuntimeError, match="duration/calendar"):
        module._validate_duration_calendar(
            [{**trade, "duration": 7}], prepared=prepared, label="sample"
        )


def test_stable_trade_key_preserves_repeated_symbols_and_ambiguity() -> None:
    module = _runner()
    trade = _trade()
    key = module.trade_key(trade)
    assert key == module.trade_key(dict(trade))
    assert key != module.trade_key(_trade(entry="2024-02-01"))
    left = [_trade(), _trade()]
    right = [_trade(), _trade(), _trade(symbol="000002.SZ")]
    aligned = module.align_trade_sets(left, right)
    assert aligned["status"] == "ambiguous"
    assert aligned["ambiguity"]["p10"] == [key]
    with pytest.raises(ValueError, match="ambiguous"):
        module.added_trade_attribution(left, right)


def test_added_trade_attribution_separates_added_removed_and_common() -> None:
    module = _runner()
    common = _trade(pnl=100.0)
    removed = _trade("000002.SZ", pnl=50.0)
    added = _trade("000003.SZ", pnl=-20.0, entry_value=500.0)
    result = module.added_trade_attribution([common, removed], [common, added])
    assert result["status"] == "aligned"
    assert result["counts"] == {"p10": 2, "p15": 2, "common": 1, "added": 1, "removed": 1}
    assert result["added"]["net_pnl"] == -20.0
    assert result["removed"]["net_pnl"] == 50.0
    assert result["common"]["p10"]["net_pnl"] == 100.0
    assert result["common"]["p15"]["net_pnl"] == 100.0
    assert result["reconciliation"]["p10_total_matches"] is True
    assert result["reconciliation"]["p15_total_matches"] is True
    assert result["reconciliation"]["set_identity_matches"] is True


def test_trade_alignment_allows_common_entry_with_changed_exit_and_size() -> None:
    module = _runner()
    p10 = _trade(pnl=100.0, duration=5, exit_date="2024-01-09")
    p15 = _trade(pnl=90.0, duration=6, exit_date="2024-01-10", reason="max_hold")
    result = module.added_trade_attribution([p10], [p15])
    assert result["status"] == "aligned"
    assert result["counts"] == {"p10": 1, "p15": 1, "common": 1, "added": 0, "removed": 0}
    assert result["common"]["p10"]["net_pnl"] == 100.0
    assert result["common"]["p15"]["net_pnl"] == 90.0
    assert result["common"]["net_pnl_delta"] == -10.0
    assert result["reconciliation"]["set_identity_matches"] is True


def test_common_trade_drift_fails_set_reconciliation() -> None:
    module = _runner()
    common = _trade(pnl=100.0)
    aligned = {
        "status": "aligned",
        "common": [(common, common)],
        "p10": [_trade(pnl=100.0)],
        "p15": [_trade(pnl=100.0), _trade("000003.SZ", pnl=1.0)],
        "added": [],
        "removed": [],
    }
    with pytest.raises(ValueError, match="common"):
        module._check_aligned_trade_reconciliation(aligned)


def test_manifest_gate_rejects_unrelated_score_alias() -> None:
    module = _runner()
    source = module.load_source_binding(ROOT)
    plan = module.replay_plan()[0]
    row = source["runs"]["p10_c3|full|2x"]
    manifest = json.loads((ROOT / "data" / row["manifest_path"]).read_text())
    manifest["config"]["params"]["directions"] = {"unrelated_score": "high"}
    with pytest.raises(RuntimeError, match=r"score_direction_high.*False"):
        module._manifest_execution_gate(manifest, plan=plan, upstream=source["r659a_upstream"])


def test_repeated_symbol_effectiveness_does_not_collapse_round_trips() -> None:
    module = _runner()
    result = module.repeated_symbol_metrics([
        _trade(pnl=100.0),
        _trade(pnl=-25.0, entry="2024-03-01"),
        _trade("000002.SZ", pnl=20.0),
    ])
    assert result["symbol_count"] == 2
    assert result["repeated_symbol_count"] == 1
    assert result["repeat_trade_count"] == 2
    first = next(row for row in result["rows"] if row["symbol"] == "000001.SZ")
    assert first["trade_count"] == 2
    assert first["net_pnl"] == 75.0
    assert first["mean_pnl_per_trade"] == 37.5
    assert result["first_vs_subsequent"]["first"]["trade_count"] == 2
    assert result["first_vs_subsequent"]["subsequent"]["trade_count"] == 1


def test_reconcile_trade_partitions_recovers_every_trade_exactly_once() -> None:
    module = _runner()
    trades = [_trade(duration=5), _trade(duration=6), _trade(duration=21, pnl=-10)]
    buckets = {
        name: [trade for trade in trades if module.duration_bucket(trade["duration"]) == name]
        for name in ("1_5", "6_20", "21_60", "over_60")
    }
    result = module.reconcile_partitions(trades, {"duration": buckets})
    assert result["valid"] is True
    assert result["trade_count"] == 3
    assert result["net_pnl"] == pytest.approx(190.0)
    buckets["1_5"].append(trades[0])
    with pytest.raises(ValueError, match="duplicate"):
        module.reconcile_partitions(trades, {"duration": buckets})


def test_preregistration_payload_is_valid_and_freezes_no_selection_contract() -> None:
    from app.factor_research.research_contract import ResearchPreregistration

    module = _runner()
    binding = module.load_source_binding(ROOT)
    payload = module.preregistration_payload(ROOT, source_binding=binding)
    parsed = ResearchPreregistration.model_validate(payload)
    assert parsed.research_id == "R669"
    assert parsed.research_type == "derived_analysis_only"
    assert payload["parameters"]["replay_contract"]["replay_count"] == 4
    assert payload["parameters"]["replay_contract"]["new_backtests"] == 0
    assert payload["parameters"]["replay_contract"]["new_run_ids"] == 0
    assert payload["parameters"]["decision_policy"]["allow_reselection"] is False
    assert payload["parameters"]["decision_policy"]["no_single_window_or_month_veto"] is True
    assert payload["parameters"]["duration_semantics"] == module.DURATION_SEMANTICS
    assert len(payload["input_hashes"]) >= 15
    for window in ("f1", "f2", "f3", "full", "train", "validation", "recent"):
        assert f"kline_daily_enriched_window_{window}" in payload["input_hashes"]
        assert f"prepared_matrix_{window}_close_sha256" in payload["input_hashes"]
    assert payload["parameters"]["pre_preregistration_drift"]["current_member_cache"][
        "universe_semantics_exact"
    ] is True


def test_profile_retains_annual_strategy_and_benchmark_returns() -> None:
    module = _runner()
    replay = {
        "variant": "p10_c3",
        "window": "validation",
        "cost": "2x",
        "curve": [
            {"date": "2024-01-01", "value": 100.0},
            {"date": "2024-01-02", "value": 110.0},
        ],
        "curve_sha256": "a" * 64,
        "stats": {},
        "trades": [_trade()],
    }
    result = module.build_profile(
        replay,
        industry_by_symbol={"000001.SZ": "银行"},
        benchmark_returns={"2024-01-02": 0.03},
    )
    assert result["annual_curve_periods"] == [{
        "period": "2024",
        "observations": 1,
        "benchmark_observations": 1,
        "strategy_return": 0.1,
        "benchmark_return": 0.03,
        "excess": 0.07,
        "strategy_mdd": 0.0,
        "benchmark_mdd": 0.0,
    }]
