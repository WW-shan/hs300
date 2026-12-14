import multiprocessing
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest


@pytest.fixture
def capture_runner(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parent.parent.parent / "scripts"))
    import research_r701_entry_signal_retention as runner

    return runner


CAPTURE_DAYS = ("2024-01-04", "2024-01-05", "2024-01-08", "2024-01-09")


def _matrix(symbols=("A", "B"), source=0):
    # A skipped Friday. B has another signal on Monday despite Friday's entry.
    entry = np.array([[0, 0], [0, 1], [1, 1], [0, 0]], dtype=np.uint8)
    times = np.array([[-1, -1], [-1, 0], [source, 1], [-1, -1]], dtype=np.int32)
    entry.flags.writeable = times.flags.writeable = False
    return SimpleNamespace(
        timestamp_labels=tuple(day + " 00:00:00" for day in CAPTURE_DAYS),
        symbols=symbols,
        entry=entry,
        entry_signal_time=times,
    )


def test_entry_sources_use_execution_day_and_asset_specific_source(capture_runner):
    d0, d1, d2, d3 = CAPTURE_DAYS
    assert capture_runner._entry_sources(_matrix()) == {
        d0: {},
        d1: {"B": d0},
        d2: {"A": d0, "B": d1},
        d3: {},
    }


@pytest.mark.parametrize("source", [-1, 2, 3])
def test_reject_missing_same_day_or_future_source(capture_runner, source):
    with pytest.raises(RuntimeError, match="signal time"):
        capture_runner._entry_sources(_matrix(source=source))


@pytest.mark.parametrize("fault", ["duplicate day", "reversed", "symbols", "entry", "time"])
def test_reject_ambiguous_or_misaligned_axes(capture_runner, fault):
    matrix = _matrix()
    if fault == "duplicate day":
        matrix.timestamp_labels = (*CAPTURE_DAYS[:3], CAPTURE_DAYS[2] + " 15:00:00")
    elif fault == "reversed":
        matrix.timestamp_labels = CAPTURE_DAYS[::-1]
    elif fault == "symbols":
        matrix.symbols = ("A", "A")
    elif fault == "entry":
        matrix.entry = matrix.entry[:-1]
    else:
        matrix.entry_signal_time = matrix.entry_signal_time[:, :1]
    with pytest.raises(RuntimeError, match="axes"):
        capture_runner._entry_sources(matrix)


@pytest.fixture
def synthetic_replay(capture_runner, monkeypatch):
    import research_r693_trade_drag as drag

    from app.backtest.engine import BacktestEngine

    d0, d1, d2, _ = CAPTURE_DAYS
    trades = {
        "train": [dict(symbol="B", entry_date=d1, entry_signal_date=d0)],
        "f3": [dict(symbol="C", entry_date=d2, entry_signal_date=d0)],
    }
    matrices = [_matrix(), _matrix(("C", "B"))]
    engine = BacktestEngine(None)
    config = SimpleNamespace(entry_fill="open_t+1")
    result = object()
    calls = []

    def simulate(self, matrix, matcher, *args, **kwargs):
        assert self is engine and matrix is matrices[len(calls)] and matcher is config
        assert args == (None, None) and kwargs == {"options": "synthetic"}
        calls.append(matrix)
        return result

    def replay(rid, execute):
        assert rid == "synthetic" and execute is True
        for matrix in matrices:
            returned = engine.simulate_market_matrix(
                matrix, config, None, None, options="synthetic"
            )
            assert returned is result
        return {"A": "i", "B": "i", "C": "i"}, trades

    monkeypatch.setattr(BacktestEngine, "simulate_market_matrix", simulate)
    monkeypatch.setattr(multiprocessing, "parent_process", lambda: object())
    monkeypatch.setattr(drag, "replay", replay)
    yield SimpleNamespace(drag=drag, trades=trades, calls=calls, matrices=matrices, config=config)
    assert BacktestEngine.simulate_market_matrix is simulate


def test_capture_forwards_calls_and_preserves_unfilled_signals(capture_runner, synthetic_replay):
    trades, signals = capture_runner.capture("synthetic")
    assert trades == synthetic_replay.trades and len(synthetic_replay.calls) == 2
    d0, d1, d2, d3 = CAPTURE_DAYS
    assert signals == {
        "train": {d0: set(), d1: {"B"}, d2: {"A", "B"}, d3: set()},
        "f3": {d0: set(), d1: {"B"}, d2: {"C", "B"}, d3: set()},
    }


def test_capture_rejects_main_process_before_replay(capture_runner, synthetic_replay, monkeypatch):
    monkeypatch.setattr(multiprocessing, "parent_process", lambda: None)
    with pytest.raises(RuntimeError, match="child process"):
        capture_runner.capture("synthetic")
    assert not synthetic_replay.calls


@pytest.mark.parametrize("fault", ["missing", "extra", "fill", "order", "date", "symbol"])
def test_capture_rejects_window_or_trade_drift(capture_runner, synthetic_replay, fault):
    replay = synthetic_replay
    if fault == "missing":
        replay.matrices.pop()
    elif fault == "extra":
        replay.matrices.append(_matrix())
    elif fault == "fill":
        replay.config.entry_fill = "close_t"
    elif fault == "order":
        replay.trades["train"] = replay.trades.pop("train")
    elif fault == "date":
        replay.trades["f3"][0]["entry_signal_date"] = CAPTURE_DAYS[1]
    else:
        replay.trades["f3"][0]["symbol"] = "A"
    with pytest.raises(RuntimeError, match=r"matcher call|window mismatch|entry mismatch"):
        capture_runner.capture("synthetic")


def test_capture_propagates_r693_failure_and_restores_matcher(
    capture_runner, synthetic_replay, monkeypatch
):
    original = synthetic_replay.drag.replay

    def fail(rid, execute):
        original(rid, execute)
        raise RuntimeError("synthetic R693 check failed")

    monkeypatch.setattr(synthetic_replay.drag, "replay", fail)
    with pytest.raises(RuntimeError, match="synthetic R693 check failed"):
        capture_runner.capture("synthetic")


def _sample():
    a, b, c, d = CAPTURE_DAYS

    def trade(symbol, start, end, pnl):
        return dict(symbol=symbol, entry_date=start, exit_date=end, pnl_amount=pnl)

    return (
        [trade("A", b, d, 2), trade("B", c, d, 3), trade("C", b, d, -2), trade("D", b, d, 5)],
        [trade("A", a, d, -1), trade("B", a, c, 1.55), trade("C", a, b, -1)],
        {a: {"B"}, b: {"A", "C", "D"}, c: {"B"}, d: set()},
        {a: {"A", "B", "C"}, b: {"A"}, c: {"B"}, d: set()},
    )


def test_strict_half_and_opposite_signals(capture_runner):
    result = capture_runner.analyze(*_sample())
    assert result["missed_cents"] == 1000 and result["retained_cents"] == 500
    assert not result["supported"]
    assert result["removed"]["held"]["profit"] == 200
    assert result["removed"]["exit_day"]["profit"] == 300
    assert result["removed"]["absent"] == dict(count=2, profit=500, loss=200, net=300)
    assert result["added"]["other"]["profit"] == 155
    assert result["added"]["absent"]["net"] == -200


def test_strict_majority_and_empty(capture_runner):
    a, b, x, y = _sample()
    y[CAPTURE_DAYS[1]].add("D")
    assert capture_runner.analyze(a, b, x, y)["supported"]
    assert not capture_runner.analyze([], b, x, y)["supported"]


def test_ambiguous_or_missing_calendar(capture_runner):
    a, b, x, y = _sample()
    with pytest.raises(ValueError):
        capture_runner.analyze(a + a, b, x, y)
    y.pop(CAPTURE_DAYS[3])
    with pytest.raises(ValueError):
        capture_runner.analyze(a, b, x, y)


def test_bridge_reconciliation(capture_runner):
    row = capture_runner.analyze(*_sample())
    expected = dict(
        groups=dict(removed_shared=[4, -800], added_shared=[3, -45]),
        drag=dict(missed_profit=1000, added_loss=200),
        offset=dict(avoided_loss=200, added_profit=155),
    )
    capture_runner.reconcile(row, expected)
    expected["offset"]["added_profit"] += 1
    with pytest.raises(RuntimeError):
        capture_runner.reconcile(row, expected)
