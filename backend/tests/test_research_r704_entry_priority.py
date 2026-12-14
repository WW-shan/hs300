import multiprocessing
from datetime import date
from pathlib import Path

import polars as pl
import pytest
from tivelo_backtest.legacy import simulator

from app.backtest.engine import BacktestEngine, MatcherConfig, SimulationOptions
from app.backtest.matrix import build_market_matrix
from app.backtest.strategy import StrategyBacktestService


@pytest.fixture
def runner(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    import research_r704_entry_priority as runner

    return runner


def trade(symbol, start="2", end="4", pnl=1, score=80):
    return dict(symbol=symbol, entry_date=start, exit_date=end, pnl_amount=pnl, entry_score=score)


def sample():
    # Deliberately non-alphabetical axis. Z beats A on a tie, Y loses by < 0.01.
    scores = {"Z": 80.002, "Y": 80.001, "B": 90, "A": 80.002}
    trades = [trade("H", "1"), trade("S", "1", "2"), trade("B", score=90), trade("Z")]
    flags = {"2": {"Z", "Y", "A", "B", "H", "S", "X"}}
    industries = dict.fromkeys("ZHYSX", "one") | dict.fromkeys("AB", "two")
    return scores, trades, flags, industries


def test_filled_day_compares_every_purchase_in_opposite_portfolio(runner):
    scores, trades, flags, industries = sample()
    days = runner.filled_days(trades, flags, {"2": scores}, limit=3)
    target = [trade("Y", pnl=2.01), trade("A", pnl=-3), trade("X", pnl=2)]
    target += [trade("H"), trade("S"), trade("W"), trade("X", "3")]
    expected = dict(count=3, profit=401, loss=300, net=101)
    result = runner.split(target, days, expected, industries)
    assert result["groups"] == {
        "strictly_higher": dict(count=1, profit=201, loss=0, net=201),
        "tied_cutoff": dict(count=1, profit=0, loss=300, net=-300),
        "not_ranked": dict(count=1, profit=200, loss=0, net=200),
    }
    y, a, x = result["entries"]
    assert (y["slots"], y["pool_size"], y["rank"]) == (2, 4, 4)
    assert y["score"] == 80.001 and y["cutoff_score"] == 80.002
    assert (y["industry_held"], y["industry_bought"]) == (1, 1)
    assert (a["industry_held"], a["industry_bought"], a["rank"]) == (0, 1, 3)
    assert x["score"] is None and x["rank"] is None
    assert runner.majority(result)
    with pytest.raises(ValueError, match="R703"):
        runner.split(target, days, dict(expected, loss=301), industries)


def test_exact_half_zero_and_nonfilled_days_do_not_support(runner):
    scores, trades, flags, industries = sample()
    assert not runner.filled_days(trades, flags, {"2": scores}, limit=4)
    assert not runner.filled_days([trade("H", "1")], flags, {"2": scores}, limit=1)
    days = runner.filled_days(trades, flags, {"2": scores}, limit=3)
    for amount in (0, 1):
        total = dict(count=2, profit=200 * amount, loss=0, net=200 * amount)
        rows = [trade("Y", pnl=amount), trade("A", pnl=amount)]
        assert not runner.majority(runner.split(rows, days, total, industries))


def test_exactly_enough_candidates_does_not_imply_ranking_competition(runner):
    scores, trades, flags, industries = sample()
    scores = {k: scores[k] for k in ("Z", "B")}
    days = runner.filled_days(trades, flags, {"2": scores}, limit=3)
    total = dict(count=1, profit=100, loss=0, net=100)
    result = runner.split([trade("X")], days, total, industries)
    assert result["groups"]["not_ranked"] == total
    assert not runner.majority(result)


@pytest.mark.parametrize(
    "fault", ["implicit_tie", "missing", "wrong_score", "held", "sold", "absent"]
)
def test_reject_inconsistent_ranked_entries(runner, fault):
    scores, trades, flags, _ = sample()
    if fault == "implicit_tie":
        scores = {"A": 80.002, **scores}
    elif fault == "missing":
        scores.pop("B")
    elif fault == "wrong_score":
        trades[-1]["entry_score"] = 79.99
    else:
        scores[{"held": "H", "sold": "S", "absent": "M"}[fault]] = 50
    with pytest.raises(ValueError):
        runner.filled_days(trades, flags, {"2": scores}, limit=3)


def test_synthetic_matcher_observes_only_scored_entries_and_restores(runner, monkeypatch):
    days = [date(2024, 1, i) for i in (2, 3, 4, 5)]
    # A lacks the second session. The score used on the third session belongs to the first.
    frame = pl.DataFrame(
        [
            dict(
                symbol=s,
                date=d,
                open=10.0,
                high=10.0,
                low=10.0,
                close=10.0,
                volume=1000,
                score=87.25 if d == days[0] else 42.0,
                signal_limit_up=s == "B" and d == days[1],
            )
            for s in ("A", "B")
            for d in days
            if (s, d) != ("A", days[1])
        ]
    )
    matrix = build_market_matrix(frame, frame["date"] == days[0], None, entry_delay_bars=1)
    config = MatcherConfig(matching="open_t+1")
    original = simulator._matrix_entry_score
    engine = BacktestEngine(None)

    def fake_replay(rid, execute):
        trades = {}
        for w in ("train", "f3"):
            result = engine.simulate_market_matrix(
                matrix, config, options=SimulationOptions(include_monte_carlo=False)
            )
            trades[w] = [StrategyBacktestService._trade_to_dict(t) for t in result.trades]
        return {"A": "i", "B": "i"}, trades

    monkeypatch.setattr(multiprocessing, "parent_process", lambda: object())
    monkeypatch.setattr(runner.drag, "replay", fake_replay)
    trades, flags, pools = runner.capture("synthetic")
    assert trades["train"][0]["entry_signal_date"] == "2024-01-02"
    assert flags["train"]["2024-01-03"] == {"B"}
    assert pools["train"]["2024-01-03"] == {}
    assert pools["f3"]["2024-01-04"] == {"A": 87.25}
    assert simulator._matrix_entry_score is original
    config.score_min = 50
    with pytest.raises(ValueError, match="config"):
        runner.capture("synthetic")
    assert simulator._matrix_entry_score is original


def test_capture_refuses_main_process(runner):
    with pytest.raises(RuntimeError, match="child process"):
        runner.capture("synthetic")


def test_bidirectional_groups_use_the_other_pool_and_reconcile_both_sources(runner):
    common = [trade(str(i), "1") for i in range(9)]
    industries = dict.fromkeys("012345678AB", "one")
    flags = {"2": {"A", "B"}}
    control = [*common, trade("A", pnl=7)], flags, {"2": {"A": 80, "B": 80}}
    candidate = [*common, trade("B", pnl=-2, score=90)], flags, {"2": {"A": 80, "B": 90}}
    empty = dict(count=0, profit=0, loss=0, net=0)
    profit = dict(count=1, profit=700, loss=0, net=700)
    loss = dict(count=1, profit=0, loss=200, net=-200)
    signal = dict(
        id="sample",
        window="train",
        missed_cents=700,
        retained_cents=700,
        supported=True,
        removed=dict(absent=empty, held=empty, exit_day=empty, other=profit),
        added=dict(absent=empty, held=empty, exit_day=empty, other=loss),
    )
    source = dict(
        id="sample",
        window="train",
        supported=False,
        removed=dict(full_before=empty, filled_today=profit, spare=empty),
        added=dict(full_before=empty, filled_today=loss, spare=empty),
    )
    result = runner.analyze(control, candidate, industries, signal, source)
    assert result["supported"] is True
    assert result["removed"]["groups"]["strictly_higher"] == profit
    assert result["added"]["groups"]["tied_cutoff"] == loss
    assert result["added"]["entries"][0]["industry_held"] == 9
    with pytest.raises(ValueError, match="R701"):
        runner.analyze(control, candidate, industries, dict(signal, missed_cents=699), source)
    with pytest.raises(ValueError, match="R703"):
        runner.analyze(control, candidate, industries, signal, dict(source, supported=True))
    source["added"]["spare"] = profit
    with pytest.raises(ValueError, match="R703"):
        runner.analyze(control, candidate, industries, signal, source)
