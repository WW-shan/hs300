from __future__ import annotations

import sys
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import polars as pl
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))


@pytest.fixture(scope="module")
def r():
    import research_r707_macro_timing

    return research_r707_macro_timing


def _dates(n: int) -> list[date]:
    return [date(2020, 1, 1) + timedelta(days=i) for i in range(n)]


def test_rolling_threshold_uses_only_prior_finite_values_and_ties_are_low(r):
    # The first signal with 252 earlier finite values sees the 252-value median.
    raw = [float(value) for value in range(1, 252)] + [126.0, 10_000.0]
    states = r.trailing_t1_states(pl.DataFrame({"date": _dates(len(raw)), "m": raw}), "m")

    assert states["_high"][250] is None  # only 250 earlier observations
    assert states["_threshold"][252] == 126.0
    assert states["_state_value"][252] == 126.0
    assert states["_high"][252] == 0  # equality is the low state

    extended = r.trailing_t1_states(
        pl.DataFrame({"date": _dates(len(raw) + 1), "m": [*raw, float("nan")]}), "m"
    )
    assert states.head(253).equals(extended.head(253))
    assert extended["_state_value"][253] == 10_000.0
    assert extended["_threshold"][253] == 126.5  # first value has fallen out of the window


def test_rolling_threshold_skips_missing_observations_without_filling_them(r):
    values = [float(value) for value in range(1, 254)] + [None, 1e6]
    values[10] = None
    states = r.trailing_t1_states(pl.DataFrame({"date": _dates(len(values)), "m": values}), "m")

    assert states["_state_value"][253] == 253.0
    assert states["_threshold"][253] == 127.5
    assert states["_high"][253] == 1
    assert states["_high"][11] is None  # a missing prior observation stays missing
    assert states["_threshold"][254] == 127.5
    assert states["_high"][254] is None
    with pytest.raises(ValueError, match="date"):
        r.trailing_t1_states(pl.DataFrame({"date": [date(2020, 1, 1)] * 2, "m": [1, 2]}), "m")


def test_macro_votes_keep_fixed_denominator_missing_as_zero_and_fallback(r):
    dates = _dates(2)
    states = pl.DataFrame(
        {
            "date": dates,
            "_state_m1": [1, 0],
            "_state_m2": [None, None],
            "_state_m3": [1, 0],
        },
        schema={
            "date": pl.Date,
            "_state_m1": pl.Int8,
            "_state_m2": pl.Int8,
            "_state_m3": pl.Int8,
        },
    )
    pairs = [
        {"factor_id": "a", "macro_id": "m1", "direction": "high_state_better"},
        {"factor_id": "a", "macro_id": "m2", "direction": "low_state_better"},
        {"factor_id": "b", "macro_id": "m1", "direction": "low_state_better"},
        {"factor_id": "c", "macro_id": "m3", "direction": "high_state_better"},
    ]

    gate = r.build_gate_frame(states, pairs, ("a", "b", "c"))
    assert gate["_support_a"].to_list() == [0.5, 0.0]
    assert gate["_active_a"].to_list() == [1, 0]
    assert gate["_n_active"].to_list() == [2, 1]
    assert gate["_fallback"].to_list() == [False, True]
    assert gate["_ep_on"].to_list() == [False, False]


def test_k7_score_reconstruction_preserves_ep_and_fallback_semantics(r):
    days = _dates(2)
    factor_ids = tuple(f"f{i}" for i in range(7))
    panel = pl.DataFrame(
        {
            "date": days,
            "symbol": ["A", "A"],
            **{f"_r635_core_rank_{name}": [i / 10, i / 10] for i, name in enumerate(factor_ids, 1)},
            "_r657_rank_ep_raw": [0.5, 0.5],
            "_r657_rank_cash_quality_residual": [0.4, 0.4],
        }
    )
    gate = pl.DataFrame(
        {
            "date": days,
            **{f"_active_{name}": [1, int(i == 0)] for i, name in enumerate(factor_ids)},
            "_n_active": [7, 1],
            "_fallback": [False, True],
        }
    )

    scored = r.materialize_k7_score(panel, gate, factor_ids)
    assert scored["_score"].to_list() == pytest.approx([41.714285714285715, 40.0])


def test_daily_candidate_comparison_counts_unchanged_empty_sessions(r):
    dates = _dates(3)
    baseline = {dates[0]: frozenset({"A"}), dates[1]: frozenset(), dates[2]: frozenset({"C"})}
    candidate = {dates[0]: frozenset(), dates[1]: frozenset(), dates[2]: frozenset({"C"})}

    result = r.compare_signal_sets(dates, baseline, candidate)
    assert result["sessions"] == 3
    assert result["changed_sessions"] == 1
    assert result["changed_session_rate"] == pytest.approx(1 / 3)
    assert result["mean_intersection"] == pytest.approx(1 / 3)


def _market(symbols, dates, close, score):
    from app.backtest.matrix import MarketDataMatrix

    return MarketDataMatrix(
        timestamps=np.array(dates, dtype="datetime64[us]").astype(np.int64),
        timestamp_labels=tuple(f"{d}T00:00:00" for d in dates),
        session_ids=np.arange(len(dates), dtype=np.int32),
        symbols=symbols,
        names=symbols,
        open=close,
        high=close,
        low=close,
        close=close,
        volume=close,
        tradable=np.ones_like(close, dtype=bool),
        limit_up_locked=np.zeros_like(close, dtype=bool),
        limit_down_locked=np.zeros_like(close, dtype=bool),
        fields={"r657_k7_cq_w0p25_source_score": score},
    )


def _strategy(symbols):
    from app.strategy.research.factor_rank_research import MATRIX_STRATEGY, META

    industries = {symbol: f"I{i}" for i, symbol in enumerate(symbols)}
    industries.update(dict.fromkeys(symbols[1:5], "bank"))
    strategy = SimpleNamespace(
        basic_filter={"enabled": True, "price_min": 1.0},
        matrix_strategy=MATRIX_STRATEGY,
        meta=META,
    )
    params = {
        "scoring": {"r657_k7_cq_w0p25_source_score": 1.0},
        "directions": {"r657_k7_cq_w0p25_source_score": "high"},
        "entry_score": 70,
        "top_rank": 20,
        "industry_by_symbol": industries,
        "max_industry_positions": 3,
    }
    return strategy, params


def test_matrix_candidates_reuse_project_threshold_top20_basic_filter_and_industry_cap(r):
    symbols = tuple(f"S{i:02}" for i in range(30))
    close = np.ones((1, len(symbols)), dtype=np.float32)
    close[0, 0] = 0.5  # filtered after score ranking, as in the project pipeline
    score = np.asarray([[1.0] * 22 + [0.0] * 8], dtype=np.float32)
    strategy, params = _strategy(symbols)

    day = date(2024, 1, 2)
    market = _market(symbols, [day], close, score)
    config = SimpleNamespace(
        params=params, overrides={}, entry_filters=None, regime_filter=None, hs300=False
    )
    candidates = r.signal_sets(market, strategy, config, [day])
    assert candidates[day] == set(symbols[1:20]) - {"S04"}
    config.regime_filter = {"states": ["bear"]}
    with pytest.raises(ValueError):
        r.signal_sets(market, strategy, config, [day])


def test_preregistration_is_static_and_does_not_bind_observed_differences(r, monkeypatch):
    digest = "a" * 64
    monkeypatch.setattr(r, "static_input_hashes", lambda: {"fixture": digest})
    monkeypatch.setattr(r, "study", lambda *_: pytest.fail("prefreeze computation"))

    payload = r.design()
    assert payload["research_type"] == "statistical_screen"
    assert payload["input_hashes"] == {"fixture": digest}
    assert payload["parameters"]["method"] == "rolling_t1_macro_gate_signal_sensitivity"
    assert "observed_differences" not in payload["parameters"]
    assert payload["parameters"]["rolling_window"] == 252


def test_exact_tenth_does_not_count_and_incomplete_calendar_fails(r):
    dates = _dates(10)
    old = dict.fromkeys(dates, frozenset())
    new = old | {dates[-1]: frozenset({"a"})}
    assert not r.compare_signal_sets(dates, old, new)["above_ten_percent"]
    new[dates[0]] = frozenset({"b"})
    assert r.compare_signal_sets(dates, old, new)["above_ten_percent"]
    del new[dates[-1]]
    with pytest.raises(ValueError, match="dates"):
        r.compare_signal_sets(dates, old, new)


def test_metrics_count_each_macro_date_once_and_ep_in_both_directions(r):
    dates = _dates(3)
    a = pl.DataFrame({"date": dates, "_ep_on": [True, False, True]})
    b = pl.DataFrame({"date": dates, "_ep_on": [False, True, True]})
    changes = pl.DataFrame(
        {"date": dates, "threshold_changes": [2, 1, 0], "state_changes": [1, 1, 0]}
    )
    row = r.gate_stats(dates, a, b, changes)
    assert row["threshold_changes"] == 3
    assert row["state_changes"] == 2
    assert row["ep_switch_days"] == 2
    assert row["baseline_ep_days"] == row["rolling_ep_days"] == 2
    with pytest.raises(ValueError, match="calendar"):
        r.gate_stats(dates, a, b.reverse(), changes)


def test_reconstruction_detects_unchanged_score_but_wrong_core_denominator(r):
    panel = pl.DataFrame(
        {
            "date": _dates(1),
            "symbol": ["X"],
            "_core_numerator": [0.8],
            "_core_denominator": [1.0],
            "_n_active": [3],
            "_fallback": [False],
            r.R673.SCORE_FIELD: [80.0],
        }
    )
    rebuilt = panel.rename({r.R673.SCORE_FIELD: "_score"})
    assert r.check_control(panel, rebuilt) == 0.0
    with pytest.raises(ValueError, match="control"):
        r.check_control(panel, rebuilt.with_columns(pl.lit(2.0).alias("_core_denominator")))
    with pytest.raises(ValueError, match="control"):
        r.check_control(panel, rebuilt.with_columns(pl.lit(float("nan")).alias("_score")))


def test_missing_or_changed_preregistration_stops_before_inputs(r, monkeypatch, tmp_path):
    import json

    monkeypatch.setattr(r, "PREREG", tmp_path / "synthetic.json")
    monkeypatch.setattr(r, "study", lambda *_: pytest.fail("unverified input preparation"))
    monkeypatch.setattr(r, "static_input_hashes", lambda: {"fixture": "b" * 64})
    with pytest.raises(FileNotFoundError):
        r.main(["--run"])
    old = r.design()
    old["input_hashes"]["fixture"] = "a" * 64
    monkeypatch.setattr(r.prior, "_read_verified_sidecar", lambda _: ("a" * 64, json.dumps(old)))
    with pytest.raises(ValueError, match="drift"):
        r.main(["--run"])


def test_calendar_prefix_matches_lag_and_checks_full_history(r):
    start = date(2022, 5, 5)
    dates = [start + timedelta(days=i * 2) for i in range(-252, 110)]
    macro = pl.DataFrame({"date": dates, "a": range(len(dates)), "b": [7] * len(dates)})
    pairs = [{"macro_id": f, "factor_id": f, "direction": "high_state_better"} for f in "ab"]
    old, new, changes = r.daily_gates(macro, pairs, tuple("ab"))
    assert old.height == new.height == 110
    assert old["_active_a"][0] == 0 and new["_active_a"][0] == 1
    assert changes["threshold_changes"][0] == changes["state_changes"][0] == 1
    assert changes["state_changes"][-1] == 0
    with pytest.raises(ValueError, match="history"):
        r.daily_gates(macro.slice(1), pairs, tuple("ab"))


def test_synthetic_result_keeps_diagnostic_contract_only(r, monkeypatch):
    from app.factor_research.research_contract import validate_result_for_preregistration

    monkeypatch.setattr(r, "static_input_hashes", lambda: {f: "b" * 64 for f in r.SOURCES})
    plan = r.design()
    d = _dates(10)
    a = dict.fromkeys(d, frozenset())
    b = a | {d[2]: frozenset({"B"}), d[4]: frozenset({"A"})}
    rows = []
    for fold, other in (("f1", a), ("f2", b), ("f3", b)):
        rows.append(
            dict(
                fold=fold,
                **r.compare_signal_sets(d, a, other),
                threshold_changes=10,
                state_changes=2,
                ep_switch_days=1,
                baseline_ep_days=2,
                rolling_ep_days=3,
            )
        )
    result = r.envelope(plan, "a" * 64, rows, 0.0)
    assert result.conclusion == "diagnostic_only"
    assert result.metrics["supported"] and result.metrics["fold_count_above_threshold"] == 2
    assert result.gate_results["backtests"] == 0
    assert "F3" in r.report(result.metrics)
    assert not validate_result_for_preregistration(
        r.ResearchPreregistration.model_validate(plan), result, preregistration_sha256="a" * 64
    )


def test_study_compares_only_matched_sessions_and_rejects_matrix_drift(r, monkeypatch):
    import research_factor_increment_p5 as p5
    import research_r706_action_participation as r706

    @dataclass
    class Prepared:
        market_data: object
        entry_time_mask: np.ndarray

    symbols = ("A", "B")
    strategy, params = _strategy(symbols)
    service = SimpleNamespace(
        strategy_engine=SimpleNamespace(get=lambda _: strategy),
        _config_to_dict=lambda _: {},
        _normalize_params=r.StrategyBacktestService._normalize_params,
    )
    configs, prepared = {}, {}
    dates = [f["start"] + timedelta(days=3) for f in r.R673.FOLDS]
    for day, fold in zip(dates, r.R673.FOLDS, strict=True):
        key = fold["id"]
        configs[key] = SimpleNamespace(
            params=params,
            overrides={},
            entry_filters=None,
            regime_filter=None,
            hs300=False,
            strategy_id="factor_rank_research",
            start=fold["start"],
            end=fold["end"],
        )
        market = _market(
            symbols,
            [fold["start"] - timedelta(days=1), day],
            np.ones((2, 2), dtype=np.float32),
            np.array([[5, 9], [100, 0]], dtype=np.float32),
        )
        prepared[key] = Prepared(market, np.array([False, True]))
    panel = pl.DataFrame(
        {
            "date": [d for d in dates for _ in symbols],
            "symbol": list(symbols) * 3,
            "_r635_core_rank_a": [1.0, 0.0] * 3,
            "_r635_core_rank_b": [1.0, 0.0] * 3,
            "_r635_core_rank_c": [0.0, 1.0] * 3,
            "_r635_core_rank_d": [0.0, 1.0] * 3,
            "_r657_rank_ep_raw": [None] * 6,
            "_r657_rank_cash_quality_residual": [None] * 6,
            "_n_active": [2] * 6,
            "_fallback": [False] * 6,
            "_core_denominator": [2.0] * 6,
            "_core_numerator": [2.0, 0.0] * 3,
            r.R673.SCORE_FIELD: [100.0, 0.0] * 3,
        }
    )
    loaded = dict(service=service, p5=p5, prepared_by_window=prepared, panel=panel)
    pairs = [
        dict(
            factor_id=f, macro_id="m", direction=("low" if f in "ab" else "high") + "_state_better"
        )
        for f in "abcd"
    ]
    macro_dates = (
        [r.R673.FOLDS[0]["start"] - timedelta(days=i) for i in range(252, 0, -1)]
        + dates
        + [dates[-1] + timedelta(days=i) for i in range(1, 101)]
    )
    macro = pl.DataFrame({"date": macro_dates, "m": range(len(macro_dates))})
    monkeypatch.setattr(r706, "_load_k7_inputs", lambda: loaded)
    monkeypatch.setattr(r.prior, "_source", lambda *_: (None, {}, configs, None))
    monkeypatch.setattr(r.prior, "_check_prepared", lambda *_: None)
    monkeypatch.setattr(
        r.prior,
        "_manifest",
        lambda *_: {"config": {"params": service._normalize_params(params, strategy)}},
    )
    monkeypatch.setattr(r.R673, "_config_for", lambda _, variant, key, cost: configs[key])
    monkeypatch.setattr(r.R578, "load_confirmed_pairs", lambda _: pairs)
    monkeypatch.setattr(r.R578, "FACTOR_DIRECTIONS", dict.fromkeys("abcd", "high"))
    monkeypatch.setattr(r.R578, "_load_macro_frame", lambda _: macro)
    hashes = {"current_members": "dummy", "confirmed_pairs": r.R578.confirmed_pair_hash(pairs)}
    rows, error = r.study(hashes)
    assert error == 0 and len(rows) == 3
    assert all(row["changed_sessions"] == row["sessions"] == 1 for row in rows)
    assert all(row["mean_intersection"] == 0 for row in rows)
    prepared["f1"].market_data.fields[r.R673.SCORE_FIELD][1, 0] = 99
    with pytest.raises(ValueError, match="matrix"):
        r.study(hashes)


def test_static_binding_requires_same_full_and_cutoff_trees_as_k7(r, monkeypatch):
    import json

    r630 = r.R673.r657._r644()._r630()
    key = "kline_daily_enriched_full"
    digest = "e" * 64
    hashes = dict.fromkeys(
        [
            key,
            "kline_daily_enriched_through_2026_11_05",
            "v3_timeseries",
            "confirmed_pairs",
            "membership",
            "industry",
        ],
        digest,
    )
    pre = {"input_hashes": hashes, "parameters": {"prepared_matrix_binding": {}}}
    monkeypatch.setattr(r.prior, "_read_verified_sidecar", lambda _: (digest, json.dumps(pre)))
    monkeypatch.setattr(r.R673, "sha256", lambda _: digest)
    monkeypatch.setattr(r.R673, "verify_sidecar", lambda _: digest)
    monkeypatch.setattr(r.R578, "load_confirmed_pairs", lambda _: [])
    monkeypatch.setattr(r.R578, "confirmed_pair_hash", lambda _: digest)
    monkeypatch.setattr(r630, "tree_hash", lambda *args, **kwargs: {"sha256": digest})
    monkeypatch.setattr(r.R578, "_load_macro_frame", lambda _: pytest.fail("prefreeze macro load"))
    assert r.static_input_hashes()[key] == digest
    hashes[key] = "f" * 64
    with pytest.raises(ValueError, match=key):
        r.static_input_hashes()
