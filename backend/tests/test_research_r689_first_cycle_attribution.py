from __future__ import annotations

import importlib.util
from datetime import date, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PATH = ROOT / "scripts/research_r689_first_cycle_attribution.py"


@pytest.fixture
def runner():
    assert PATH.is_file(), "missing first-cycle runner"
    spec = importlib.util.spec_from_file_location("r689_test", PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def sessions(year):
    # Leave deliberate gaps to distinguish the sixtieth session from day 60.
    return [(date(year, 1, 3) + timedelta(days=2 * i)).isoformat() for i in range(65)]


def trade(symbol, entry, exit_day, pnl):
    return dict(
        symbol=symbol,
        entry_date=entry,
        exit_date=exit_day,
        pnl_amount=pnl,
        entry_signal_date="2022-12-29",
        exit_reason="signal",
        duration=1,
        entry_value=100,
        exit_value=100 + pnl,
    )


def paths():
    days = sessions(2023)
    fold = [
        trade("A", days[59], days[61], 3),
        trade("B", days[0], days[1], 4),
        trade("C", days[60], days[62], 5),
        trade("D", days[61], days[62], -2),
    ]
    train = [
        trade("old", "2022-12-30", days[1], 12),
        trade("A", days[59], days[60], 4),
        trade("X", days[0], days[2], -8),
        trade("C", days[60], "2024-02-01", 80),
        trade("Y", days[61], days[62], 6),
    ]
    # Realized 14, mark changes from 2 to 5. Fold realizes 10.
    continuous = {
        "trades": train,
        "dates": days,
        "annual": {
            "2022": dict(mark_change=2),
            "2023": dict(opening=200, closing=217, realized=14, mark_change=3),
        },
    }
    separate = {
        "trades": fold,
        "dates": days,
        "annual": {"2023": dict(opening=100, closing=110, realized=10, mark_change=0)},
    }
    return continuous, separate


def test_realized_groups_carry_and_mark_reconcile_with_distinct_capitals(runner):
    row = runner.path_components(*paths(), "2023")
    assert row["session_60"] == sessions(2023)[59]
    assert row["components_pp"] == pytest.approx(
        {
            "first_common": -1,
            "first_unique": -8,
            "later_common": -5,
            "later_unique": 5,
            "closing_mark": 2.5,
            "carry": 5,
        }
    )
    assert row["groups"]["later_common"]["continuous"]["closed_count"] == 0
    assert row["groups"]["later_common"]["continuous"]["entry_count"] == 1
    assert row["groups"]["first_unique"]["fold"]["closed_pnl"] == 4
    assert row["fold_return_pp"] == pytest.approx(10)
    assert row["continuous_return_pp"] == pytest.approx(8.5)
    assert row["closing_mark"] == 5
    assert row["carry_net"] == 10


@pytest.mark.parametrize("case", ["calendar", "duplicate", "first_open", "old_open", "amount"])
def test_invalid_accounting_stops_attribution(runner, case):
    train, fold = paths()
    if case == "calendar":
        train["dates"] = train["dates"][1:]
    elif case == "duplicate":
        train["trades"].append(train["trades"][1])
    elif case == "first_open":
        train["trades"][1]["exit_date"] = "2024-01-02"
    elif case == "old_open":
        train["trades"][0]["exit_date"] = "2024-01-02"
    else:
        train["annual"]["2023"]["closing"] += 0.01
    with pytest.raises((RuntimeError, ValueError)):
        runner.path_components(train, fold, "2023")


@pytest.mark.parametrize(
    ("unique", "share", "passes"), [(-3, 1.5, True), (-1, 0.5, True), (0.5, -0.25, False)]
)
def test_signed_share_allows_offset_and_includes_half(runner, unique, share, passes):
    control = runner.path_components(*paths(), "2023")
    parts = control["components_pp"].copy()
    parts["first_unique"] += unique
    parts["later_common"] += -2 - unique
    parts["carry"] += 1
    candidate = {**control, "components_pp": parts, "continuous_return_pp": 7.5}
    row = runner.compare_year(control, candidate)
    assert row["new_entry_gap_pp"] == pytest.approx(-2)
    assert row["total_gap_pp"] == pytest.approx(-1)
    assert row["remaining_new_entry_pp"] == pytest.approx(-2 - unique)
    assert row["first_unique_share"] == pytest.approx(share)
    assert row["meets_hypothesis"] is passes
    with pytest.raises(RuntimeError, match="negative"):
        runner.compare_year(control, control)


def test_preregistration_required_before_any_worker(runner, tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "_isolated", lambda *_: pytest.fail("unexpected replay"))
    with pytest.raises(FileNotFoundError):
        runner.run_study(tmp_path)


def test_two_year_result_does_not_pool_or_reselect(runner, monkeypatch):
    def artificial(candidate):
        train = dict(dates=[], trades=[], annual={"2022": dict(mark_change=0)})
        out = {"train": train}
        opening = 100
        for year, window in [("2023", "f2"), ("2024", "f3")]:
            dates = sessions(int(year))
            pnl = -10 if candidate else 0
            start = 59 if year == "2023" else 60
            train["trades"].append(trade("A", dates[start], dates[63], pnl))
            train["dates"].extend(dates)
            train["annual"][year] = dict(
                opening=opening, closing=opening + pnl, realized=pnl, mark_change=0
            )
            opening += pnl
            out[window] = dict(
                dates=dates,
                trades=[trade("B", dates[2], dates[3], 0)],
                annual={year: dict(opening=100, closing=100, realized=0, mark_change=0)},
            )
        return out

    runs = {"R673A": artificial(False), "R683": artificial(True)}
    years = runner.attribute(runs)
    assert years["2023"]["meets_hypothesis"] is True
    assert years["2024"]["meets_hypothesis"] is False
    assert years["2024"]["components_pp"]["later_unique"] == pytest.approx(-100 / 9)
    pre = runner._declaration({"plan": "1" * 64}, {}, ["3" * 64])
    assert pre["gates"]["replay_count"] == 6
    assert pre["parameters"]["windows"] == ["train", "f2", "f3"]
    assert pre["parameters"]["selection"] is False
    result = runner._result("2" * 64, pre, years)
    assert result.gate_results["hypothesis_supported"] is False
    assert result.conclusion == "diagnostic_only"
    assert result.formal_evidence is None
    assert "entry_date" not in result.model_dump_json()
    assert "2024" in runner.render_markdown(years)
    runs["R683"]["train"]["dates"][0] = "2023-01-01"
    runs["R683"]["f2"]["dates"][0] = "2023-01-01"
    with pytest.raises(RuntimeError, match="calendar"):
        runner.attribute(runs)


def test_design_check_never_prepares_and_preflight_never_executes(runner, monkeypatch):
    calls = []
    monkeypatch.setattr(runner, "preregistration_payload", lambda *_: {})
    monkeypatch.setattr(runner, "_verify_binding", lambda *_: ("a" * 64, {}))
    monkeypatch.setattr(runner, "_isolated", lambda rid, execute: calls.append((rid, execute)))
    assert runner.main(["--design-check"]) == 0 and not calls
    assert runner.main(["--preflight"]) == 0
    assert calls == [("R673A", False), ("R683", False)]


def test_design_binds_plan_and_only_six_original_paths(runner, monkeypatch):
    records = {
        f"{rid}|{w}|2x": {"run_id": f"{i:010x}", "manifest_sha256": f"{i:064x}"}
        for i, (rid, w) in enumerate(
            (rid, w)
            for rid in ("R673A", "R683", "R684")
            for w in ("train", "f1", "f2", "f3", "full")
        )
    }
    original = {
        "parameters": {"source_runs": records},
        "runner_sha256": "2" * 64,
        "input_hashes": {"current_members": "3" * 64},
    }
    evidence = {"preregistration_sha256": "1" * 64, "metrics": {"source_runs": records}}
    monkeypatch.setattr(runner.prior, "_verify_binding", lambda _: ("1" * 64, original))
    monkeypatch.setattr(runner, "_r688", lambda _: ("4" * 64, evidence))
    monkeypatch.setattr(
        runner.prior, "sha256_file", lambda p: "5" * 64 if p == ROOT / runner.PLAN else "6" * 64
    )
    p = runner.preregistration_payload()
    assert p["input_hashes"]["plan"] == "5" * 64
    assert set(p["parameters"]["source_runs"]) == {
        f"{rid}|{window}|2x" for rid in ("R673A", "R683") for window in ("train", "f2", "f3")
    }
    records["R673A|f3|2x"]["run_id"] = records["R683|f3|2x"]["run_id"]
    with pytest.raises(RuntimeError, match="binding"):
        runner.preregistration_payload()
