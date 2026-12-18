import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest


@pytest.fixture
def runner(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    import research_r802_dynamic_membership as m

    return m


def test_fixed_grid_rejects_duplicate_and_old_macro(runner):
    rows = json.loads(runner.FIXED.read_bytes())["metrics"]["runs"]
    matched = runner.grid(rows)
    assert len(matched) == 24
    assert {x["matcher_version"] for x in matched if x["variant"] == runner.FIELDS[1]} == {
        "past252"
    }
    with pytest.raises(ValueError, match="grid"):
        runner.grid([*matched, matched[-1]])
    with pytest.raises(ValueError, match="grid"):
        runner.grid([*matched[:-1], dict(matched[-1], matcher_version="current")])


def test_paired_increment_change(runner):
    def pair(a, b):
        return [
            dict(
                window="train",
                cost="2x",
                variant=f,
                run_id=str(v),
                profile=dict.fromkeys(runner.c.base.r710.PROFILE_FIELDS, v),
            )
            for f, v in zip(runner.FIELDS, (a, b), strict=True)
        ]

    (row,) = runner.comparisons(pair(3, 4), pair(5, 2))
    assert row["increment_change"]["annualized_return"] == -4
    assert row["candidate_change"]["max_drawdown"] == -2
    with pytest.raises(ValueError, match="incomplete"):
        runner.comparisons(pair(3, 4), pair(5, 2)[:1])


def test_real_entry_must_follow_member_signal_and_gap_report(runner):
    market = SimpleNamespace(
        timestamp_labels=["a", "b", "c", "d"],
        symbols=["x"],
        close=np.array([[2], [3], [np.nan], [1]]),
    )
    mask = np.array([[True], [True], [False], [False]])
    trade = dict(
        symbol="x",
        entry_signal_date="a",
        entry_date="b",
        exit_date="d",
        exit_signal_id=runner.dyn.MEMBER_REMOVED_SIGNAL,
        blocked_exit_days=1,
    )
    run = dict(trades=[trade], terminal_details={"terminal_valuations": []})
    d = runner.path_diagnostics(run, market, mask)
    assert d["held_missing_close"] == [dict(symbol="x", date="c", member=False)]
    assert d["removal_exits"] == d["blocked_exits"] == 1
    with pytest.raises(ValueError, match="invalid entry"):
        runner.path_diagnostics(run, market, ~mask)


def test_strategy_checks_prefix_and_restores_original(runner):
    market = SimpleNamespace(timestamp_labels=["a", "b", "c"], symbols=["x"])

    def original(data, params):
        from app.backtest.matrix import make_signal_matrix

        return make_signal_matrix(
            (2, 1), entry=np.ones((2, 1), dtype=np.uint8), exit=np.zeros((2, 1), dtype=np.uint8)
        )

    impl = SimpleNamespace(compute_signals=original)
    with runner.member_strategy(
        SimpleNamespace(matrix_strategy=impl), market, None, np.array([[True], [False], [False]])
    ):
        data = SimpleNamespace(timestamp_labels=["a", "b"], symbols=["x"])
        signals = impl.compute_signals(data, {})
        assert signals.entry[:, 0].tolist() == [1, 0]
        assert signals.exit[:, 0].tolist() == [0, 1]
        data.timestamp_labels = ["b", "c"]
        with pytest.raises(ValueError, match="axes"):
            impl.compute_signals(data, {})
    assert impl.compute_signals is original
