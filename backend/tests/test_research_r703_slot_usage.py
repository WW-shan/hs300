from pathlib import Path

import pytest


@pytest.fixture
def runner(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    import research_r703_slot_usage as runner

    return runner


def trade(name, day, end, amount=1):
    return dict(symbol=name, entry_date=day, exit_date=end, pnl_amount=amount)


def test_occupancy_uses_after_sales_and_separates_new_buys(runner):
    a = [
        trade("X", "2", "6", 5),
        trade("Y", "3", "6", 3),
        trade("Z", "4", "6", 2),
        trade("W", "4", "5", -1),
    ]
    b = [trade("A", "1", "6"), trade("B", "1", "3"), trade("C", "3", "4")]
    flags = {"2": {"X"}, "3": {"Y"}, "4": {"Z", "W"}}
    expected = dict(count=4, profit=1000, loss=100, net=900)
    result = runner.split(a, b, flags, expected, limit=2)
    assert result["full_before"]["profit"] == 500
    assert result["filled_today"]["profit"] == 300
    assert result["spare"]["net"] == 100
    with pytest.raises(ValueError):
        runner.split(a, b, flags, expected, limit=1)
    with pytest.raises(ValueError):
        runner.split(a, b, flags, dict(expected, net=899), limit=2)


def test_excludes_held_sold_and_missing(runner):
    a = [trade(k, "3", "5") for k in "ABC"]
    b = [trade("A", "1", "6"), trade("B", "1", "3")]
    expected = dict(count=0, profit=0, loss=0, net=0)
    groups = runner.split(a, b, {"3": {"A", "B"}}, expected)
    assert all(v == expected for v in groups.values())
    assert not runner.majority(groups)


def test_majority_only_strict_before_purchases(runner):
    assert not runner.majority({"full_before": dict(profit=3), "filled_today": dict(profit=3)})
    assert runner.majority({"full_before": dict(profit=4), "spare": dict(profit=3)})


def test_cross_check_against_end_of_day_positions(runner, monkeypatch):
    from types import SimpleNamespace

    trades = [trade("A", "1", "3")]
    curve = [dict(date="1", positions=1), dict(date="2", positions=1), dict(date="3", positions=0)]
    result = SimpleNamespace(equity_curve=curve)

    def original(*args):
        return trades

    monkeypatch.setattr(runner.prior, "_checked_trades", original)
    monkeypatch.setattr(
        runner.prior,
        "_manifest",
        lambda *args: dict(config=dict(max_positions=10, max_new_positions_per_day=None)),
    )
    monkeypatch.setattr(
        runner.signals, "capture", lambda rid: runner.prior._checked_trades(result, {}, None)
    )
    assert runner.capture("sample") == trades
    curve[2]["positions"] = 1
    with pytest.raises(ValueError, match="positions mismatch"):
        runner.capture("sample")
    assert runner.prior._checked_trades is original
