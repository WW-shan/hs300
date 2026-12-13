import importlib.util
from pathlib import Path

import pytest


@pytest.fixture
def runner(monkeypatch):
    scripts = Path(__file__).resolve().parents[2] / "scripts"
    monkeypatch.syspath_prepend(str(scripts))
    spec = importlib.util.spec_from_file_location("r693", scripts / "research_r693_trade_drag.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def trade(s, pnl, day="02", end="12"):
    return dict(
        symbol=s,
        entry_date="2024-01-" + day,
        exit_date="2024-01-" + end,
        entry_value=100,
        exit_value=100 + pnl,
        pnl_amount=pnl,
        duration=1,
        exit_reason="end",
    )


def test_gross_and_offsets(runner):
    a = [trade("A", 5), trade("B", 4), trade("C", 7.01), trade("D", -2)]
    b = [trade("A", 1), trade("B", 6, end="15"), trade("A", -5, day="04"), trade("X", 3)]
    row = runner.bridge(a, b)
    assert row["drag"] == {"missed_profit": 701, "added_loss": 500, "common_loss": 400}
    assert row["offset"] == {"avoided_loss": 200, "added_profit": 300, "common_gain": 200}
    assert row["delta"] == -901 and row["missed_largest"]
    assert row["groups"]["common_same"] == [1, -400]
    assert row["groups"]["common_changed"] == [1, 200]
    assert row["groups"]["added_shared"] == [1, -500]
    assert row["groups"]["removed_unique"] == [2, -501]


def test_tie_zero_and_empty_side(runner):
    assert not runner.bridge([trade("A", 3)], [trade("B", -3)])["missed_largest"]
    assert not runner.bridge([], [trade("A", 0)])["missed_largest"]
    assert runner.bridge([trade("A", 0.01)], [])["delta"] == -1


def test_reject_ambiguous_or_inconsistent(runner):
    t = trade("A", 1)
    with pytest.raises(ValueError):
        runner.bridge([t, t], [t])
    with pytest.raises(ValueError):
        runner.bridge([t], [dict(t, exit_value=90)])


def test_group_check(runner):
    trades = [trade("A", 1.11), trade("B", -2)]
    groups = {"A": "one", "B": "one"}
    assert runner.totals(trades, groups) == {"one": -89}
    with pytest.raises(KeyError):
        runner.totals(trades, {})
