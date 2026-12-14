import hashlib
import sys
from pathlib import Path

import pytest


@pytest.fixture
def retest(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    import research_r710_opening_retest

    return research_r710_opening_retest


def test_only_the_simulator_digest_can_change(retest):
    old = dict(python="3.12", score_weight_implementation=dict(path="file", sha256=retest.OLD_SHA))
    new = dict(old, score_weight_implementation=dict(path="file", sha256="a" * 64))
    retest.check_runtime(old, new)
    for bad in (
        old,
        dict(new, python="3.11"),
        dict(new, score_weight_implementation={"path": "file"}),
    ):
        with pytest.raises(ValueError, match="runtime"):
            retest.check_runtime(old, bad)


def test_frozen_module_is_checked_before_loading_and_isolated(retest, monkeypatch):
    from tivelo_backtest.legacy import simulator

    original = simulator.LegacySimulator
    code = b"from dataclasses import dataclass\n@dataclass\nclass LegacySimulator:\n    value: int = 42\n"
    monkeypatch.setattr(retest.subprocess, "check_output", lambda *a, **k: code)
    with pytest.raises(ValueError, match="frozen simulator"):
        retest.frozen_simulator()
    monkeypatch.setattr(retest, "OLD_SHA", hashlib.sha256(code).hexdigest())
    old = retest.frozen_simulator()
    assert old.LegacySimulator().value == 42
    assert old.__name__ not in sys.modules and simulator.LegacySimulator is original


def test_binding_check_does_not_replay_or_backtest(retest, monkeypatch):
    monkeypatch.setattr(retest, "prepare", lambda: {})
    monkeypatch.setattr(retest, "design", lambda _: {"parameters": {"score_fingerprint": "abc"}})
    monkeypatch.setattr(retest, "frozen_simulator", lambda: pytest.fail("premature replay"))
    monkeypatch.setattr(retest, "study", lambda *args: pytest.fail("premature study"))
    retest.main(["--binding-check"])


def test_trade_deltas_capture_resizing_additions_and_exits(retest):
    def trade(symbol, amount, shares=100):
        return dict(
            symbol=symbol,
            entry_date="2025-01-02",
            exit_date="2025-01-03",
            duration=1,
            entry_price=10,
            exit_price=11,
            entry_value=1000,
            exit_value=1000 + amount,
            exit_reason="signal",
            shares=shares,
            pnl_amount=amount,
        )

    row = dict(variant="control", window="train", cost="2x")
    before = [trade("A", 10), trade("B", -30), trade("C", 10)]
    after = [trade("A", 20, 200), trade("D", -15), trade("C", 10)]
    summary, changes = retest.trade_changes(row, before, after)
    assert summary["common"] == 2 and summary["changed"] == 1
    assert summary["added"] == summary["removed"] == 1
    assert summary["common_pnl_delta"] == 10 and summary["net_pnl_delta"] == 25
    assert {d["symbol"]: d["action"] for d in changes} == {
        "A": "changed",
        "B": "removed",
        "D": "added",
    }
    assert all(d["window"] == "train" for d in changes)
    with pytest.raises(ValueError, match="ambiguous"):
        retest.trade_changes(row, before + before, after)


def test_excluded_dates_are_not_silently_counted_as_deficits(retest):
    row = dict(variant="control", window="train", run_id="123")
    summary = dict(deficit_days=0, excluded_dates=["2025-01-02"], gaps=[])
    old = {**row, **summary}
    compared = retest.compare_capacity(row, old, summary, summary)
    assert compared["excluded_dates"] == summary["excluded_dates"]
    assert compared["deficit_days"] == 0
    with pytest.raises(ValueError, match="R709"):
        retest.compare_capacity(row, dict(old, excluded_dates=[]), summary, summary)


def test_synthetic_grid_compares_both_arms_with_no_publication(retest, monkeypatch):
    from types import SimpleNamespace

    source = retest.source
    days = ["2025-01-02", "2025-01-03", "2025-01-06"]
    index = {days[1]: 0.002, days[2]: -0.001}
    benchmark = retest.runtime.base._r644()._r554()
    monkeypatch.setattr(benchmark, "_load_hs300_returns", lambda service: index)
    monkeypatch.setattr(benchmark, "_load_equal_weight_returns", lambda panel: index)
    matrix = SimpleNamespace(timestamp_labels=days, symbols=["A"], entry_price=None)
    config = SimpleNamespace(
        entry_fill="open_t+1",
        exit_fill="open_t+1",
        stop_loss_pct=-0.12,
        max_hold_days=60,
        max_positions=10,
        minute_fill=False,
        initial_capital=1000,
    )
    trade = dict(
        symbol="A",
        entry_date=days[1],
        exit_date=days[2],
        entry_value=500,
        exit_value=499,
        shares=100,
        entry_price=5,
        exit_price=4.99,
        pnl_amount=-1,
        duration=1,
        exit_reason="signal",
    )
    curve = [
        dict(date=days[0], value=1000, cash=1000, positions=0),
        dict(date=days[1], value=1002, cash=500, positions=1),
        dict(date=days[2], value=999, cash=999, positions=0),
    ]
    result = SimpleNamespace(
        trades=[trade], equity_curve=curve, stats=dict(terminal_settlement_count=0)
    )
    simulator = SimpleNamespace(simulate_market_matrix=lambda *args, **kwargs: result)
    legacy = SimpleNamespace(LegacySimulator=lambda: simulator, SimulationOptions=SimpleNamespace)
    monkeypatch.setattr(retest, "frozen_simulator", lambda: legacy)
    service = SimpleNamespace(
        engine=SimpleNamespace(simulate_market_matrix=simulator.simulate_market_matrix),
        _trade_to_dict=dict,
    )
    profile = source.aligned_profile(dict(curve=curve, trades=[trade]), index)
    rows = [
        dict(
            **r,
            run_id=f"old-{i}",
            profile=profile,
            curve_sha256=retest.runtime.canonical_sha256(curve),
        )
        for i, r in enumerate(source.run_rows())
    ]
    expected = retest.capacity.attribute(matrix, curve, [trade], 1000, 0)
    previous = dict(
        runs=rows,
        selection=dict(
            points=[dict(mean_incremental_excess_annual=0, compounded_incremental_return=0)]
        ),
        train_comparison=dict(continuous=dict(annual_excess_delta=0)),
    )
    checks = [
        dict(**{k: r[k] for k in ("variant", "window", "run_id")}, **expected)
        for r in rows
        if r["cost"] == "2x"
    ]
    loaded = dict(
        service=service,
        candidate_panel=None,
        prepared_by_window={r["window"]: SimpleNamespace(market_data=matrix) for r in rows},
        sources={source.PREFIX: previous, "r709_opening_capacity": dict(rows=checks)},
    )
    monkeypatch.setattr(
        retest.prior,
        "_manifest",
        lambda *args: dict(config_sha256="same", data=dict(sha256="same")),
    )

    def formal(loaded, row, binding):
        sim = loaded["service"].engine.simulate_market_matrix(matrix, config)
        key = "-".join((row["variant"], row["window"], row["cost"]))
        return dict(
            stats={},
            curve=sim.equity_curve,
            trades=sim.trades,
            trade_count=1,
            run_id=key,
            manifest_sha256=key,
            manifest_path=key,
            formal_evidence={},
        )

    monkeypatch.setattr(
        source, "execution", lambda *args: (SimpleNamespace(_formal_run=formal), {})
    )
    monkeypatch.setattr(source.engine, "publish_research_artifacts", lambda *args, **kwargs: kwargs)
    plan = dict(runner_sha256="1" * 64, parameters=dict(source_results=retest.SOURCES))
    publication = retest.study(loaded, plan, "2" * 64)
    result = publication["result"]
    assert len(result.metrics["runs"]) == 24
    assert all(
        r["trades_sha256"] == retest.runtime.canonical_sha256([trade])
        for r in result.metrics["runs"]
    )
    assert len(result.metrics["increments"]) == 12
    assert all(r["delta"]["annualized_excess"] == 0 for r in result.metrics["increments"])
    assert result.gate_results["no_observed_deficits"]
    assert result.gate_results["selected_variant"] is None
    assert len(publication["attachments"]) == 4
    assert all(name.startswith(retest.PREFIX) for name, _ in publication["attachments"])
    assert publication["markdown"].startswith("# R710")
    assert not publication["markdown"].endswith("\n\n")
