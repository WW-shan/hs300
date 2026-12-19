from __future__ import annotations

import builtins
import importlib.util
import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/preflight_r802_signal_equivalence.py"


def _module() -> Any:
    spec = importlib.util.spec_from_file_location("r802_signal_test", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def runtime() -> dict:
    return _module()._runtime(ROOT)


def test_import_has_no_input_io_or_runner_import(monkeypatch: pytest.MonkeyPatch) -> None:
    original = builtins.__import__

    def guarded(name: str, *args: Any, **kwargs: Any) -> Any:
        if name.startswith(("research_", "preflight_r802_dynamic", "app.")):
            raise AssertionError(name)
        return original(name, *args, **kwargs)

    def blocked(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("input I/O on import")

    monkeypatch.setattr(builtins, "__import__", guarded)
    for name in ("read_bytes", "read_text", "glob"):
        monkeypatch.setattr(Path, name, blocked)
    monkeypatch.setattr(pl, "scan_parquet", blocked)
    assert date(2026, 11, 5) == _module().END


def _synthetic(runtime: dict) -> tuple[pl.DataFrame, pl.DataFrame]:
    days = [date(2024, 12, day) for day in (27, 30, 31)]
    rows = []
    factors = sorted(runtime["r578"].FACTOR_DIRECTIONS)
    for day in days:
        for i in range(40):
            rows.append({"date": day, "symbol": f"{i:06}.SZ",
                         **{factor: float((i * (j + 1)) % 43) if i else None
                            for j, factor in enumerate(factors)},
                         "uf_cash_quality": float((i * 7) % 43) if i else None,
                         "uf_ep_roe_pb": float((i * 3) % 41) if i else None,
                         "raw": float((i * 11) % 43) if i else None})
    gate = pl.DataFrame({"date": days, "_n_active": [6, 7, 0],
                         "_fallback": [False, False, True],
                         **{f"_active_{factor}": [int(i < 6), int(i < 7), 0]
                            for i, factor in enumerate(factors)}})
    return pl.DataFrame(rows), gate


def test_original_leaf_scoring_preserves_full_axis_nulls_and_prefix(
    runtime: dict, monkeypatch: pytest.MonkeyPatch,
) -> None:
    tool = _module()
    import research_r714_financial_correction_replay as baseline

    def forbidden(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("high-level label/simulation loader called")

    for name in ("base", "_work_panel", "fixed_raw_signals", "_score_panel"):
        monkeypatch.setattr(baseline, name, forbidden)
    for name in ("r768", "r769", "r775"):
        monkeypatch.setattr(runtime[name], "build_scores", forbidden)
    raw, gate = _synthetic(runtime)
    scored = tool.materialize_scores(raw, gate, runtime)
    assert scored.height == raw.height == 120
    assert scored.select(tool.KEYS).equals(raw.select(tool.KEYS).sort(["date", "symbol"]))
    unavailable = scored.filter(pl.col("symbol") == "000000.SZ")
    assert unavailable["core_score"].null_count() == 3
    assert not np.isfinite(unavailable[tool.CONTROL].to_numpy()).any()
    assert not np.isfinite(unavailable[tool.CANDIDATE].to_numpy()).any()
    cutoff = date(2024, 12, 30)
    prefix = tool.materialize_scores(raw.filter(pl.col("date") <= cutoff),
                                     gate.filter(pl.col("date") <= cutoff), runtime)
    expected = scored.filter(pl.col("date") <= cutoff)
    for name in (tool.CONTROL, tool.CANDIDATE, "_r657_rank_cash_quality_residual"):
        assert tool._difference(expected[name].to_numpy(), prefix[name].to_numpy())["equivalent"]
    with pytest.raises(ValueError, match="forbidden"):
        tool.materialize_scores(raw.with_columns(pl.lit(0).alias("forward_return_5d")),
                                gate, runtime)


def test_signal_minmax_float32_ties_top20_then_industry_cap_without_backfill(runtime: dict) -> None:
    tool = _module()
    # 25 tied leaders; top20 is selected before c3. Stocks 20..24 must not backfill.
    symbols = [f"{i:06}.SZ" for i in range(30)]
    frame = pl.DataFrame({"date": [date(2024, 12, 31)] * 30, "symbol": symbols,
                          **{name: [10.0] * 30 for name in ("open", "high", "low", "close")},
                          "raw_close": [10.0] * 30,
                          "amount": [100_000_000.0] * 30,
                          "total_shares": [1_000_000_000.0] * 30,
                          tool.CONTROL: [90.0] * 25 + [50.0] * 5})
    market = runtime["matrix"].build_market_data_matrix(
        frame, field_columns={tool.CONTROL, "amount", "raw_close", "total_shares"})
    params = {"entry_score": 70.0, "exit_score": 40.0, "top_rank": 20,
              "industry_by_symbol": dict(zip(symbols, ["A"] * 20 + ["B"] * 10, strict=True)),
              "max_industry_positions": 3}
    strategy = runtime["engine"].StrategyEngine([ROOT / "backend/app/strategy/research"]).get(
        "factor_rank_research")
    signals = tool.signal_matrix(market, tool.CONTROL, params, runtime,
                                 strategy=strategy, overrides={})
    assert market.fields[tool.CONTROL].dtype == signals.score.dtype == np.dtype("float32")
    assert np.flatnonzero(signals.entry[0]).tolist() == [0, 1, 2]
    assert np.flatnonzero(signals.exit[0]).tolist() == list(range(25, 30))
    assert signals.score[0, :3].tolist() == [100.0] * 3
    assert signals.score[0, 3:].tolist() == [0.0] * 27
    assert signals.entry_signal_ids == ("signal_factor_rank_entry",)
    assert signals.exit_signal_ids == ("signal_factor_rank_exit",)


def test_raw_inputs_preserve_holder_values_on_prepared_warmup_dates(tmp_path: Path) -> None:
    tool = _module()
    days = [date(2022, 1, 5), tool.START, date(2022, 5, 6)]
    prices = pl.DataFrame({"date": days, "symbol": ["000001.SZ"] * 3})
    for name, formula in tool.FORMULAS.items():
        path = tmp_path / f"data/user_data/custom_factors/{name}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"formula": formula}))
    observed = []

    def holder(requested: list[date], symbols: list[str], source: Any) -> tuple:
        observed.extend(requested)
        return prices.with_columns(pl.lit(0.8).alias("raw")), {}

    runtime = {
        "financial": SimpleNamespace(attach_fundamental_factors=lambda panel, *args: panel),
        "dsl": SimpleNamespace(FACTOR_COLUMN="value", compile_formula_cached=lambda _: SimpleNamespace(
            ok=True, frame_transform=lambda panel: panel.with_columns(pl.lit(1.0).alias("value")))),
        "r711": SimpleNamespace(_holder_panel=holder),
    }
    raw = tool._raw_inputs(prices, prices, pl.DataFrame(), pl.DataFrame(), tmp_path, runtime)
    assert observed == days
    assert raw["raw"].to_list() == [0.8] * 3


def test_signal_batch_and_actual_engine_use_same_default_basic_filter(runtime: dict) -> None:
    tool = _module()
    day = date(2024, 12, 31)
    symbols = [f"{i:06}.SZ" for i in range(30)]
    frame = pl.DataFrame({"date": [day] * 30, "symbol": symbols,
        **{name: [2.0, 10.0] + [10.0] * 28 for name in ("open", "high", "low", "close")},
        "raw_close": [2.0, 10.0] + [10.0] * 28,
        "amount": [100_000_000.0, 1_000_000.0] + [100_000_000.0] * 28,
        "total_shares": [1_000_000_000.0] * 30,
        tool.CONTROL: [float(100 - i) for i in range(30)]})
    params = {"entry_score": 70.0, "exit_score": 40.0, "top_rank": 20,
              "industry_by_symbol": {symbol: str(i // 3) for i, symbol in enumerate(symbols)},
              "max_industry_positions": 3, "scoring": {tool.CONTROL: 1.0},
              "directions": {tool.CONTROL: "high"}}
    engine = runtime["engine"].StrategyEngine([ROOT / "backend/app/strategy/research"])
    strategy = engine.get("factor_rank_research")
    assert strategy.basic_filter["price_min"] == 3
    assert strategy.basic_filter["amount_min"] == 20_000_000.0
    market = runtime["matrix"].build_market_data_matrix(
        frame, field_columns=tool._signal_market_fields(
            runtime, strategy, params, {}, {tool.CONTROL}))
    full = tool.signal_matrix(market, tool.CONTROL, params, runtime,
                              strategy=strategy, overrides={})
    result = engine.run("factor_rank_research", runtime["engine"].StrategyDataContext(
        asset_type="stock", timeframe="1d", as_of=day, history=frame, current=frame), params=params)
    selected = [market.symbols[i] for i in np.flatnonzero(full.entry[0])]
    assert selected
    assert symbols[0] not in selected and symbols[1] not in selected
    assert selected == [hit["symbol"] for hit in result.entry_signal_hits]
    assert {symbol: float(full.score[0, market.symbols.index(symbol)]) for symbol in selected} == result.scores
    unfiltered = tool.signal_matrix(market, tool.CONTROL, params, runtime,
        strategy=strategy, overrides={"basic_filter": {"enabled": False}})
    assert unfiltered.entry[0, :2].tolist() == [True, True]


def test_difference_detects_missing_masks_instead_of_intersection_only() -> None:
    tool = _module()
    assert not tool._difference(np.array([1.0, np.nan]), np.array([1.0, 2.0]))["equivalent"]
    assert not tool._difference(np.ones((2, 3)), np.ones((2, 2)))["equivalent"]
    assert tool._difference(np.array([1.0, np.nan]), np.array([1.0, np.nan]))["exact"]


@pytest.mark.parametrize("right", [np.inf, -np.inf, np.nan, 1.0])
def test_difference_rejects_infinite_values(right: float) -> None:
    difference = _module()._difference(np.array([np.inf]), np.array([right]))
    assert difference["infinite_values"] >= 1
    assert not difference["equivalent"]


def test_frozen_digest_contract_matches_original_helper(runtime: dict) -> None:
    import research_r630_fixed_current_universe_evaluation as r630

    tool = _module()
    values = np.array([[np.nan, 1.0], [2.0, -0.0]], dtype=np.float32)
    assert tool.array_digest(values) == r630.array_digest(values)
    assert tool._labels_digest(["A", "B"]) == r630._text_list_sha256(["A", "B"])


def test_output_rejects_existing_or_non_tmp_path(tmp_path: Path) -> None:
    tool = _module()
    with pytest.raises(ValueError, match="new direct /tmp"):
        tool.main(["--output", str(tmp_path / "report.json")])
