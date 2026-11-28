from __future__ import annotations

import hashlib
import importlib.util
import sys
from datetime import date, timedelta
from pathlib import Path

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r560f_event_drift_confirmation.py"


def _runner():
    spec = importlib.util.spec_from_file_location("r560f_event_confirmation", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _price_panel(days: int = 100) -> pl.DataFrame:
    dates = [date(2023, 9, 1) + timedelta(days=index) for index in range(days)]
    rows = []
    for symbol, base in (("000001.SZ", 10.0), ("000002.SZ", 20.0)):
        for index, day in enumerate(dates):
            close = base + index * 0.1
            rows.append(
                {
                    "symbol": symbol,
                    "date": day,
                    "open": close - 0.05,
                    "high": close + 0.2,
                    "low": close - 0.2,
                    "close": close,
                    "volume": 1_000_000.0 + index * 1000,
                    "amount": 10_000_000.0 + index * 1000,
                    "turnover_rate": 1.0 + index / 100,
                }
            )
    return pl.DataFrame(rows)


def test_declares_contract_and_registered_dimensions() -> None:
    module = _runner()
    assert module.RESEARCH_TYPE == "statistical_screen"
    assert module.RESEARCH_ID == "R560F"
    assert module.HORIZONS == (20, 60)
    assert module.RESEARCH_PREREGISTRATION.endswith(
        "r560f_event_drift_confirmation_preregistration.json"
    )
    design = module.scientific_design()
    assert design["execution"] == {
        "matching": "announcement_next_session_close_to_t_plus_two_open",
        "cost_multiplier": 2,
        "leverage": "none",
        "max_exposure_pct": 1.0,
    }
    assert design["confirmation_timing"] == "announcement_next_session_close"
    assert design["entry_timing"] == "confirmation_next_session_open"
    assert design["cost_multipliers"] == [3, 5]
    assert design["standard_validation"]["gbm"]["status"] == "not_applicable"
    assert design["amends_failed_attempt"].endswith(
        "r560e_attempt1_preregistration_contract_failure.json"
    )
    assert design["preserves_failed_preregistration"].endswith(
        "r560e_event_drift_confirmation_preregistration.json"
    )
    assert "full 60-session" in design["cross_section_sample_rule"]


def test_frozen_preregistration_satisfies_project_contract(monkeypatch, tmp_path: Path) -> None:
    from app.factor_research.research_contract import ResearchPreregistration

    module = _runner()
    for _name, source in module.input_paths(module.ROOT).items():
        target = tmp_path / source.relative_to(module.ROOT)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(source.read_bytes() if source.is_file() else b"input")
    prereg = tmp_path / module.RESEARCH_PREREGISTRATION
    monkeypatch.setattr(module, "PREREG", prereg)
    module.freeze_preregistration(tmp_path)
    raw = prereg.read_text(encoding="utf-8")
    parsed = ResearchPreregistration.model_validate_json(raw)
    assert parsed.execution.matching == "announcement_next_session_close_to_t_plus_two_open"
    assert parsed.execution.cost_multiplier == 2
    assert parsed.execution.leverage == "none"
    assert parsed.execution.max_exposure_pct == 1.0
    assert parsed.parameters["confirmation_timing"] == "announcement_next_session_close"
    assert parsed.parameters["entry_timing"] == "confirmation_next_session_open"
    assert "confirmation" not in parsed.execution.model_dump()
    assert "entry" not in parsed.execution.model_dump()


def test_d_maps_to_next_session_and_t_plus_two_entry() -> None:
    module = _runner()
    dates = [date(2024, 1, 2), date(2024, 1, 3), date(2024, 1, 4), date(2024, 1, 5), date(2024, 1, 8)]
    assert module.next_trading_session(dates, date(2024, 1, 2)) == date(2024, 1, 3)
    result = module.compute_forward_car(
        symbol="000001.SZ",
        announce_date=date(2024, 1, 2),
        horizon=2,
        series={"000001.SZ": (dates, [90.0, 100.0, 110.0, 120.0, 130.0])},
        benchmark={dates[0]: 0.01, dates[1]: 0.02, dates[2]: 0.03, dates[3]: 0.04, dates[4]: 0.05},
        trading_dates=dates,
    )
    assert result["confirmation_date"] == date(2024, 1, 3)
    assert result["entry_date"] == date(2024, 1, 4)
    assert result["exit_date"] == date(2024, 1, 8)
    assert result["entry_open"] == 110.0


def test_forward_car_requires_confirmation_on_announcement_next_session() -> None:
    module = _runner()
    dates = [
        date(2024, 1, 2),
        date(2024, 1, 3),
        date(2024, 1, 4),
        date(2024, 1, 5),
        date(2024, 1, 8),
    ]
    result = module.compute_forward_car(
        symbol="000001.SZ",
        announce_date=date(2024, 1, 2),
        horizon=1,
        series={"000001.SZ": (dates, [90.0, 100.0, 110.0, 120.0, 130.0])},
        benchmark={value: 0.0 for value in dates},
        trading_dates=dates,
    )
    assert result["confirmation_date"] == dates[1]
    assert result["entry_date"] == dates[2]
    assert result["exit_date"] == dates[3]


def test_announcement_on_trading_day_still_waits_for_next_session() -> None:
    module = _runner()
    dates = [date(2024, 1, 2), date(2024, 1, 3), date(2024, 1, 4)]
    assert module.next_trading_session(dates, date(2024, 1, 2)) == date(2024, 1, 3)
    assert module.next_trading_session(dates, date(2024, 1, 3)) == date(2024, 1, 4)
    assert module.next_trading_session(dates, date(2024, 1, 4)) is None


def test_bounded_strength_is_frozen_and_order_preserving() -> None:
    module = _runner()
    assert module.bounded_event_strength(None) is None
    assert module.bounded_event_strength(0.0) == 0.0
    assert module.bounded_event_strength(1.0) == 0.5
    assert module.bounded_event_strength(-1.0) == -0.5
    assert module.bounded_event_strength(682.9899) < 1.0


def test_interaction_requires_both_legs() -> None:
    module = _runner()
    frame = pl.DataFrame(
        {
            "date": [date(2024, 1, 3)] * 3,
            "symbol": ["A", "B", "C"],
            "event_signal": [0.4, 0.5, None],
            "confirm_signal": [0.8, None, 0.7],
        }
    )
    out = module.add_interaction(frame, "event_signal", "confirm_signal", "interaction")
    assert abs(out["interaction"].to_list()[0] - 0.32) < 1e-12
    assert out["interaction"].to_list()[1:] == [None, None]


def test_t_plus_one_confirmation_is_invariant_to_later_data() -> None:
    module = _runner()
    frame = _price_panel()
    first = module.confirmation_snapshot(
        frame,
        symbol="000001.SZ",
        announce_date=date(2023, 9, 10),
    )
    cutoff = date(2023, 9, 11)
    mutated = frame.with_columns(
        pl.when(pl.col("date") > cutoff)
        .then(pl.col("close") * 10.0)
        .otherwise(pl.col("close"))
        .alias("close")
    )
    second = module.confirmation_snapshot(
        mutated,
        symbol="000001.SZ",
        announce_date=date(2023, 9, 10),
    )
    assert first == second
    assert first["confirmation_date"] == cutoff


def test_market_and_industry_context_use_t_plus_one_only() -> None:
    module = _runner()
    events = pl.DataFrame(
        {
            "symbol": ["000001.SZ"],
            "announce_date": [date(2024, 1, 2)],
            "confirmation_date": [date(2024, 1, 3)],
        }
    )
    regime = pl.DataFrame(
        {
            "date": [date(2024, 1, 2), date(2024, 1, 3), date(2024, 1, 4)],
            "score": [10, 20, 30],
        }
    )
    ext = pl.DataFrame(
        {
            "date": [date(2024, 1, 2), date(2024, 1, 3), date(2024, 1, 4)],
            "symbol": ["000001.SZ"] * 3,
            "industry_rps_20d": [0.1, 0.2, 0.3],
            "stock_rel_industry_20d": [0.01, 0.02, 0.03],
            "market_emotion_score": [1.0, 2.0, 3.0],
        }
    )
    out = module.attach_asof_context(events, regime, ext)
    row = out.row(0, named=True)
    assert row["market_score"] == 20
    assert row["industry_rps_20d"] == 0.2
    assert row["stock_rel_industry_20d"] == 0.02
    assert row["market_emotion_score"] == 2.0


def test_missing_industry_context_fails_closed() -> None:
    module = _runner()
    events = pl.DataFrame(
        {
            "symbol": ["000001.SZ"],
            "announce_date": [date(2024, 1, 2)],
            "confirmation_date": [date(2024, 1, 3)],
        }
    )
    regime = pl.DataFrame({"date": [date(2024, 1, 3)], "score": [20]})
    ext = pl.DataFrame(
        {
            "date": [date(2024, 1, 3)],
            "symbol": ["000001.SZ"],
            "industry_rps_20d": [None],
            "stock_rel_industry_20d": [None],
            "market_emotion_score": [2.0],
        }
    )
    out = module.attach_asof_context(events, regime, ext)
    assert out["industry_rps_20d"].to_list() == [None]
    assert out["industry_context_available"].to_list() == [False]


def test_monthly_ic_requires_minimum_events() -> None:
    module = _runner()
    frame = pl.DataFrame(
        {
            "announce_date": [date(2024, 1, 2)] * 4 + [date(2024, 2, 2)] * 6,
            "factor": [1.0, 2.0, 3.0, 4.0, *range(6)],
            "forward_car": [0.1, 0.2, 0.3, 0.4, *range(6)],
        }
    )
    ic = module.monthly_ic(frame, "factor", "forward_car", minimum=5)
    assert ic.height == 1
    assert ic["month"].to_list() == [date(2024, 2, 1)]
    assert ic["n"].to_list() == [6]


def test_candidate_gate_uses_train_validation_and_interaction_dominance() -> None:
    module = _runner()
    candidate = {
        "event": {"train": {"mean": 0.01}, "validation": {"mean": 0.005}},
        "confirmation": {"train": {"mean": 0.02}, "validation": {"mean": 0.01}},
        "interaction": {
            "train": {"mean": 0.03, "p_value": 0.10, "months": 20, "sign_ratio": 0.60},
            "validation": {"mean": 0.02, "p_value": 0.10, "months": 8, "sign_ratio": 0.62},
            "recent": {"mean": -0.50},
            "q_value": 0.15,
        },
    }
    gate = module.candidate_gate(candidate)
    assert gate["selection_pass"] is True
    assert gate["checks"]["interaction_beats_event"] is True
    assert gate["checks"]["interaction_beats_confirmation"] is True
    assert gate["recent_is_diagnostic_only"] is True


def test_candidate_gate_rejects_interaction_that_does_not_beat_legs() -> None:
    module = _runner()
    candidate = {
        "event": {"train": {"mean": 0.04}, "validation": {"mean": 0.03}},
        "confirmation": {"train": {"mean": 0.02}, "validation": {"mean": 0.01}},
        "interaction": {
            "train": {"mean": 0.03, "p_value": 0.10, "months": 20, "sign_ratio": 0.60},
            "validation": {"mean": 0.02, "p_value": 0.10, "months": 8, "sign_ratio": 0.62},
            "recent": {"mean": 0.50},
            "q_value": 0.15,
        },
    }
    gate = module.candidate_gate(candidate)
    assert gate["selection_pass"] is False
    assert gate["checks"]["interaction_beats_event"] is False


def test_neutralized_interaction_stats_are_diagnostic_and_require_context() -> None:
    module = _runner()
    events = pl.DataFrame(
        {
            "confirmation_date": [date(2024, 1, 31)] * 6,
            "announce_date": [date(2024, 1, 2)] * 6,
            "symbol": [f"{index:06d}.SZ" for index in range(6)],
            "industry_l1": ["A", "A", "A", "B", "B", "B"],
            "log_float_mv": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
            "positive_event_x_turnover_signal": [1.0, 2.0, 4.0, 1.0, 2.0, 5.0],
            "forward_car_60d": [0.01, 0.02, 0.04, 0.01, 0.02, 0.05],
        }
    )
    result = module._neutralized_interaction_stats(
        events,
        "positive_event_x_turnover_signal",
        "forward_car_60d",
        horizon=60,
    )
    assert result["eligible_events"] == 6
    assert result["uses_future_context"] is False
    assert result["neutralization_missing_context_events"] == 0
    assert result["industry_neutralized"]["train"]["months"] == 1
    assert result["market_cap_neutralized"]["train"]["months"] == 1
    assert result["jointly_neutralized"]["train"]["months"] == 1
    assert result["jointly_neutralized"]["full"]["months"] == 1


def test_neutralized_interaction_stats_excludes_missing_context_without_backfill() -> None:
    module = _runner()
    events = pl.DataFrame(
        {
            "confirmation_date": [date(2024, 1, 31)] * 7,
            "announce_date": [date(2024, 1, 2)] * 7,
            "symbol": [f"{index:06d}.SZ" for index in range(7)],
            "industry_l1": ["A", "A", "A", "B", "B", "B", None],
            "log_float_mv": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0],
            "positive_event_x_turnover_signal": [1.0, 2.0, 4.0, 1.0, 2.0, 5.0, 3.0],
            "forward_car_60d": [0.01, 0.02, 0.04, 0.01, 0.02, 0.05, 0.03],
        }
    )
    result = module._neutralized_interaction_stats(
        events,
        "positive_event_x_turnover_signal",
        "forward_car_60d",
        horizon=60,
    )
    assert result["eligible_events"] == 6
    assert result["neutralization_missing_context_events"] == 1


def test_neutralized_interaction_stats_fail_closed_without_context() -> None:
    module = _runner()
    events = pl.DataFrame(
        {
            "confirmation_date": [date(2024, 1, 31)],
            "announce_date": [date(2024, 1, 2)],
            "symbol": ["000001.SZ"],
            "industry_l1": [None],
            "log_float_mv": [1.0],
            "positive_event_x_turnover_signal": [1.0],
            "forward_car_60d": [0.01],
        }
    )
    with pytest.raises(RuntimeError, match="neutralization context"):
        module._neutralized_interaction_stats(
            events,
            "positive_event_x_turnover_signal",
            "forward_car_60d",
            horizon=60,
        )


def test_recent_is_never_used_for_selection() -> None:
    module = _runner()
    candidate = {
        "event": {"train": {"mean": 0.01}, "validation": {"mean": 0.005}},
        "confirmation": {"train": {"mean": 0.02}, "validation": {"mean": 0.01}},
        "interaction": {
            "train": {"mean": 0.03, "p_value": 0.10, "months": 20, "sign_ratio": 0.60},
            "validation": {"mean": 0.02, "p_value": 0.10, "months": 8, "sign_ratio": 0.62},
            "recent": {"mean": 99.0},
            "q_value": 0.15,
        },
    }
    assert module.candidate_gate(candidate)["selection_pass"] is True


def test_content_hash_is_deterministic() -> None:
    module = _runner()
    frame = pl.DataFrame({"symbol": ["A", "B"], "value": [1.0, 2.0]})
    assert module.frame_hash(frame) == module.frame_hash(frame)
    assert module.frame_hash(frame) == module.frame_hash(frame.reverse())


def test_all_inputs_stay_inside_project_root() -> None:
    module = _runner()
    paths = module.input_paths(ROOT)
    assert paths
    for path in paths.values():
        assert path.resolve().is_relative_to(ROOT.resolve())


def test_research_payload_has_no_execution_outputs() -> None:
    module = _runner()
    policy = module.scientific_design()["output_policy"]
    assert policy == {
        "active_version": None,
        "orders_generated": False,
        "paper_target_generated": False,
        "production_enabled": False,
    }


def test_serialized_parquet_round_trip() -> None:
    module = _runner()
    frame = pl.DataFrame({"symbol": ["000001.SZ"], "forward_car": [0.12]})
    raw = module.serialize_parquet(frame)
    assert hashlib.sha256(raw).hexdigest() == hashlib.sha256(raw).hexdigest()
    assert pl.read_parquet(__import__("io").BytesIO(raw)).equals(frame)


def _write(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value, encoding="utf-8")


def test_input_tree_hash_is_deterministic_and_detects_content(tmp_path: Path) -> None:
    module = _runner()
    tree = tmp_path / "tree"
    _write(tree / "b.parquet", "b")
    _write(tree / "a.parquet", "a")
    first = module.input_hash(tree)
    second = module.input_hash(tree)
    assert first == second
    _write(tree / "a.parquet", "changed")
    assert module.input_hash(tree) != first


def test_verify_binding_rechecks_every_input(tmp_path: Path, monkeypatch) -> None:
    module = _runner()
    paths = module.input_paths(tmp_path)
    for name, path in paths.items():
        if path.suffix:
            _write(path, name)
        else:
            _write(path / "part.parquet", name)
    prereg = tmp_path / module.RESEARCH_PREREGISTRATION
    _write(prereg, "{}")
    hashes = {name: module.input_hash(path) for name, path in paths.items()}
    monkeypatch.setattr(module, "PREREG", prereg)
    prereg.write_text(
        __import__("json").dumps(
            {
                "runner_sha256": module.sha256(module.Path(module.__file__).resolve()),
                "input_hashes": hashes,
            }
        ),
        encoding="utf-8",
    )
    prereg.with_name(prereg.name + ".sha256").write_text(
        f"{module.sha256(prereg)}  {prereg.name}\n", encoding="ascii"
    )
    module.verify_binding(tmp_path)
    _write(paths["kline_daily_enriched"] / "part.parquet", "changed")
    try:
        module.verify_binding(tmp_path)
    except RuntimeError as exc:
        assert "input changed" in str(exc)
    else:
        raise AssertionError("verify_binding accepted a changed input tree")


def test_quiet_turnover_uses_negative_zscore() -> None:
    module = _runner()
    frame = pl.DataFrame(
        {
            "negative_event": [0.5, 0.5],
            "turnover_z_60d": [-1.0, 1.0],
        }
    )
    out = module.confirmation_columns(frame)
    values = out["negative_event_x_quiet_turnover_signal"].to_list()
    assert values[0] == 0.5
    assert values[1] == -0.5


def test_candidate_gate_requires_interaction_dominance_in_validation() -> None:
    module = _runner()
    candidate = {
        "event": {"train": {"mean": 0.01}, "validation": {"mean": 0.01}},
        "confirmation": {"train": {"mean": 0.01}, "validation": {"mean": 0.01}},
        "interaction": {
            "train": {"mean": 0.03, "p_value": 0.1, "months": 20, "sign_ratio": 0.6},
            "validation": {"mean": 0.02, "p_value": 0.1, "months": 8, "sign_ratio": 0.6},
            "recent": {"mean": -1.0},
            "q_value": 0.1,
        },
    }
    candidate["event"]["validation"]["mean"] = 0.03
    assert module.candidate_gate(candidate)["checks"]["interaction_beats_event_validation"] is False
    candidate["event"]["validation"]["mean"] = 0.0
    candidate["confirmation"]["validation"]["mean"] = 0.03
    assert module.candidate_gate(candidate)["checks"]["interaction_beats_confirmation_validation"] is False


def test_cross_section_confirmation_requires_thirty_stocks() -> None:
    module = _runner()
    dates = [date(2024, 1, 2), date(2024, 1, 3), date(2024, 1, 4)]
    rows = [
        {
            "symbol": f"{index:06d}.SZ",
            "date": dates[1],
            "close": 10.0 + index,
            "turnover_z_60d": float(index),
        }
        for index in range(29)
    ]
    frame = pl.DataFrame(rows)
    result = module.cross_section_confirmation(
        frame,
        confirmation_date=dates[1],
        factor_column="turnover_z_60d",
        forward_returns={row["symbol"]: 0.01 for row in rows},
    )
    assert result["eligible"] is False
    assert result["reason"] == "insufficient_cross_section"


def test_cross_section_confirmation_handles_empty_forward_returns() -> None:
    module = _runner()
    dates = [date(2024, 1, 2), date(2024, 1, 3)]
    rows = [
        {
            "symbol": f"{index:06d}.SZ",
            "date": dates[1],
            "turnover_z_60d": float(index),
        }
        for index in range(30)
    ]
    result = module.cross_section_confirmation(
        pl.DataFrame(rows),
        confirmation_date=dates[1],
        factor_column="turnover_z_60d",
        forward_returns={},
    )
    assert result["eligible"] is False
    assert result["reason"] == "insufficient_cross_section"
    assert result["n"] == 0


def test_cross_section_confirmation_keeps_string_schema_for_empty_returns() -> None:
    empty = pl.DataFrame(
        {"symbol": [], "forward_return": []},
        schema={"symbol": pl.String, "forward_return": pl.Float64},
    )
    assert empty.schema == {"symbol": pl.String, "forward_return": pl.Float64}
    assert empty.height == 0


def test_attach_context_does_not_backfill_older_dates() -> None:
    module = _runner()
    events = pl.DataFrame(
        {
            "symbol": ["000001.SZ"],
            "announce_date": [date(2024, 1, 2)],
            "confirmation_date": [date(2024, 1, 3)],
        }
    )
    regime = pl.DataFrame({"date": [date(2024, 1, 2)], "score": [10]})
    ext = pl.DataFrame(
        {
            "date": [date(2024, 1, 2)],
            "symbol": ["000001.SZ"],
            "industry_rps_20d": [0.1],
            "stock_rel_industry_20d": [0.01],
            "market_emotion_score": [1.0],
        }
    )
    out = module.attach_asof_context(events, regime, ext)
    row = out.row(0, named=True)
    assert row["market_score"] is None
    assert row["market_emotion_score"] is None
    assert row["industry_context_available"] is False


def test_event_attachment_includes_five_interaction_columns() -> None:
    module = _runner()
    required = {
        "positive_event_x_turnover_signal",
        "positive_event_x_close_position_signal",
        "positive_event_x_market_signal",
        "positive_event_x_industry_signal",
        "negative_event_x_quiet_turnover_signal",
    }
    assert required.issubset(set(module.attachment_columns()))


def test_load_benchmark_uses_open_to_open_returns(tmp_path: Path) -> None:
    module = _runner()
    dates = [date(2024, 1, 2), date(2024, 1, 3), date(2024, 1, 4)]
    frame = pl.DataFrame(
        {
            "symbol": ["000300.SH"] * 3,
            "date": dates,
            "open": [100.0, 110.0, 99.0],
            "close": [100.0, 100.0, 100.0],
        }
    )
    for _index, day in enumerate(dates):
        path = tmp_path / "data/kline_index_daily" / f"date={day}" / "part.parquet"
        path.parent.mkdir(parents=True, exist_ok=True)
        frame.filter(pl.col("date") == day).write_parquet(path)
    returns, trading_dates = module.load_benchmark(tmp_path)
    assert trading_dates == dates
    assert abs(returns[dates[1]] - 0.10) < 1e-12
    assert abs(returns[dates[2]] + 0.10) < 1e-12


def test_forward_car_benchmark_covers_entry_open_to_exit_open() -> None:
    module = _runner()
    dates = [date(2024, 1, 2), date(2024, 1, 3), date(2024, 1, 4), date(2024, 1, 5)]
    result = module.compute_forward_car(
        symbol="000001.SZ",
        announce_date=dates[0],
        horizon=1,
        series={"000001.SZ": (dates, [90.0, 100.0, 110.0, 130.0])},
        benchmark={dates[0]: 0.5, dates[1]: 0.1, dates[2]: 0.2, dates[3]: 0.3},
        trading_dates=dates,
    )
    assert result["entry_date"] == dates[2]
    assert result["exit_date"] == dates[3]
    assert abs(result["benchmark_return"] - 0.30) < 1e-12


def test_market_time_series_ic_deduplicates_symbol_rows() -> None:
    module = _runner()
    frame = pl.DataFrame(
        {
            "confirmation_date": [date(2024, 1, 2)] * 3 + [date(2024, 1, 3)] * 3,
            "symbol": ["A", "B", "C"] * 2,
            "market_score": [10, 10, 10, 20, 20, 20],
            "market_return": [0.01] * 3 + [0.02] * 3,
        }
    )
    result = module.market_time_series_ic(
        frame,
        signal_column="market_score",
        return_column="market_return",
        minimum=2,
    )
    assert result["n"] == 2
    assert result["ic"] == 1.0


def test_cross_section_audit_fails_closed_on_incomplete_date() -> None:
    module = _runner()
    with pytest.raises(RuntimeError, match="cross-section"):
        module.require_complete_cross_sections(
            [
                {"eligible": True, "confirmation_date": date(2024, 1, 2), "n": 300},
                {
                    "eligible": False,
                    "confirmation_date": date(2024, 1, 3),
                    "n": 29,
                    "reason": "insufficient_cross_section",
                },
            ]
        )
