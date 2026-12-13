from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.factor_research.locking import atomic_write_json, atomic_write_sidecar

ROOT = Path(__file__).resolve().parents[2]
PATH = ROOT / "scripts/research_r688_trade_attribution.py"


@pytest.fixture
def runner():
    spec = importlib.util.spec_from_file_location("r688_test", PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def trade(symbol, amount, reason="end", *, entry="2022-12-30", exit_date="2023-01-03"):
    return dict(
        symbol=symbol,
        entry_date=entry,
        exit_date=exit_date,
        duration=1,
        entry_value=100,
        exit_value=100 + amount,
        pnl_amount=amount,
        exit_reason=reason,
    )


def test_pair_accounts_for_sizing_removed_losses_and_cross_year_exits(runner):
    control = [trade("A", 10), trade("B", -3, "stop_loss")]
    candidate = [trade("A", 7, "max_hold"), trade("C", 2, entry="2023-01-02")]
    row = runner.attribute_pair(control, candidate)
    assert row["common"] == {
        "trade_count": 1,
        "control_net_pnl": 10,
        "candidate_net_pnl": 7,
        "net_pnl_delta": -3,
    }
    assert row["added"] == {"trade_count": 1, "net_pnl": 2}
    assert row["removed"] == {"trade_count": 1, "net_pnl": -3}
    assert row["net_pnl_delta"] == 2
    assert row["control"]["cross_year"] == {"trade_count": 2, "net_pnl": 7}
    assert row["candidate"]["cross_year"] == {"trade_count": 1, "net_pnl": 7}
    assert row["candidate"]["exits"]["end"]["net_pnl"] == 2
    assert row["candidate"]["exits"]["max_hold"]["trade_count"] == 1
    assert row["control"]["exits"]["stop_loss"]["net_pnl"] == -3
    assert row["control"]["exits"]["max_hold"]["trade_count"] == 0


def test_fail_closed_for_ambiguous_inconsistent_or_nonfinite_trades(runner):
    t = trade("A", 4)
    with pytest.raises(ValueError, match="ambiguous"):
        runner.attribute_pair([t, t], [t])
    for field, value in [
        ("pnl_amount", float("nan")),
        ("pnl_amount", True),
        ("exit_date", "2021-01-01"),
        ("exit_reason", ""),
        ("exit_value", 103),
    ]:
        with pytest.raises((ValueError, TypeError, RuntimeError)):
            runner.attribute_pair([t], [{**t, field: value}])


def test_design_binds_only_fifteen_published_records_without_replay(runner, monkeypatch):
    monkeypatch.setattr(runner, "_isolated", lambda *_: pytest.fail("unexpected replay"))
    if not (ROOT / "data/backtest_runs/23084f4905.json").exists():
        pytest.skip("requires the original local manifests")
    p = runner.preregistration_payload(ROOT)
    assert p["research_type"] == "attribution"
    assert p["parameters"]["windows"] == ["train", "f1", "f2", "f3", "full"]
    assert len(p["parameters"]["source_runs"]) == 15
    assert len(p["parameters"]["source_result_hashes"]) == 3
    assert (
        p["input_hashes"]["r683_amendment"]
        == "3778031a1bcff9b176092749f227659c5504c004bcb1617ba282f3a0a9192663"
    )
    assert p["sample"]["symbols"] == 283 and p["sample"]["hs300"] is False
    assert p["execution"]["cost_multiplier"] == 2
    assert p["gates"]["new_backtests"] == p["gates"]["new_run_ids"] == 0
    assert p["parameters"]["standard_validation"]["parameter_mc"]["status"] == "not_applicable"


def test_frozen_config_and_manifest_drift_fails_closed(runner, tmp_path):
    manifest = {
        "run_id": "a" * 10,
        "config": {"hs300": False},
        "persistence": {"status": "saved"},
        "lookahead": {"status": "passed"},
        "execution_timing": {"status": "passed"},
    }
    manifest["config_sha256"] = runner.json_digest(manifest["config"])
    path = tmp_path / "data/backtest_runs/aaaaaaaaaa.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(manifest))
    row = dict(
        run_id=manifest["run_id"],
        manifest_path="backtest_runs/aaaaaaaaaa.json",
        manifest_sha256=runner.sha256_file(path),
    )
    row["formal_evidence"] = {
        **row,
        "persistence": "saved",
        "lookahead": "passed",
        "execution_timing": "passed",
    }
    assert runner._manifest(tmp_path, row) == manifest
    path.write_text(json.dumps(manifest) + " ")
    with pytest.raises(RuntimeError, match="manifest"):
        runner._manifest(tmp_path, row)
    row["manifest_path"] = "../data/backtest_runs/aaaaaaaaaa.json"
    with pytest.raises(RuntimeError, match="manifest"):
        runner._manifest(tmp_path, row)


def test_replay_rejects_curve_stats_or_count_mismatch(runner):
    curve = [{"date": "2023-01-03", "value": 100}]
    stats = {"n_trades": 1, "total_return": 0.1}
    source = {
        "trade_count": 1,
        "stats": stats,
        "metrics": {"comparison": {"curve_sha256": runner.r658._curve_sha256(curve)}},
    }
    result = SimpleNamespace(error=None, trades=[trade("A", 7)], stats=stats, equity_curve=curve)
    assert runner._checked_trades(result, source, lambda x: x) == result.trades
    for field, value in [
        ("stats", {**stats, "total_return": 0.2}),
        ("trades", []),
        ("equity_curve", []),
        ("error", "broken"),
    ]:
        with pytest.raises(RuntimeError):
            runner._checked_trades(
                SimpleNamespace(**{**vars(result), field: value}), source, lambda x: x
            )


def test_no_preregistration_or_changed_input_stops_before_workers(runner, tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "_isolated", lambda *_: pytest.fail("unexpected replay"))
    with pytest.raises(FileNotFoundError):
        runner.run_study(tmp_path)
    p = runner._declaration({"test": "a" * 64}, {}, ["a" * 64] * 3)
    path = tmp_path / runner.RESEARCH_PREREGISTRATION
    path.parent.mkdir(parents=True)
    atomic_write_json(path, p)
    atomic_write_sidecar(path)
    monkeypatch.setattr(
        runner, "preregistration_payload", lambda root: {**p, "input_hashes": {"test": "b" * 64}}
    )
    with pytest.raises(RuntimeError, match="drift"):
        runner.run_study(tmp_path)


def test_synthetic_publication_binds_shared_ledger_without_curves(runner, tmp_path, monkeypatch):
    rows = {
        f"{rid}|{w}|2x": {"run_id": f"{i:010x}", "manifest_sha256": f"{i:064x}"}
        for i, (rid, w) in enumerate((rid, w) for rid in runner.SOURCES for w in runner.WINDOWS)
    }
    p = runner._declaration({"test": "a" * 64}, rows, [c * 64 for c in "abc"])
    path = tmp_path / runner.RESEARCH_PREREGISTRATION
    (tmp_path / "scripts").mkdir()
    (tmp_path / runner.RUNNER).write_bytes(PATH.read_bytes())
    path.parent.mkdir(parents=True)
    atomic_write_json(path, p)
    atomic_write_sidecar(path)
    monkeypatch.setattr(runner, "preregistration_payload", lambda root: p)
    calls = []

    def synthetic(rid, execute):
        calls.append((rid, execute))
        annual = {
            str(year): dict(realized_return=0.01, mark_return=0, carry_in={"trade_count": 0})
            for year in range(2022, 2025)
        }
        return {w: ([trade("A", 1 if rid == "R673A" else 2)], annual) for w in runner.WINDOWS}

    monkeypatch.setattr(runner, "_isolated", synthetic)
    result = runner.run_study(tmp_path)
    assert calls == [(rid, True) for rid in runner.SOURCES]
    assert result["published"]["ledger_record_id"]
    raw = path.with_name("r688_trade_attribution_result.json").read_text()
    assert "equity_curve" not in raw and '"trades"' not in raw
    payload = json.loads(raw)
    assert len(payload["metrics"]["attribution"]) == 10
    assert len(payload["metrics"]["year_boundaries"]) == 9
    assert payload["gate_results"]["replay_count"] == 15
    assert payload["conclusion"] == "diagnostic_only"
    assert payload["formal_evidence"] is None
    assert payload["output_policy"]["active_version"] is None
    assert "因果" in path.with_name("r688_trade_attribution_result.md").read_text()


def test_annual_bridge_separates_open_marks_from_whole_trade_pnl(runner):
    trades = [trade("A", 10), trade("B", -1, entry="2023-01-02")]
    curve = [
        dict(date="2022-12-29", value=100),
        dict(date="2022-12-30", value=104),
        dict(date="2023-01-03", value=109, positions=0),
    ]
    expected = [
        {"year": "2022", "strategy_return": 0.04},
        {"year": "2023", "strategy_return": round(5 / 104, 8)},
    ]
    annual = runner.annual_bridge(trades, curve, 100, expected)
    assert annual["2022"]["mark_change"] == 4
    assert annual["2023"]["mark_change"] == -4
    assert annual["2023"]["realized"] == 9
    assert annual["2023"]["carry_in"] == {"trade_count": 1, "net_pnl": 10}
    assert annual["2023"]["realized_return"] == pytest.approx(9 / 104)
    with pytest.raises(RuntimeError, match="terminal"):
        runner.annual_bridge([trade("A", 11), trades[1]], curve, 100, expected)


def test_path_entries_use_opening_year_and_compare_actual_exits(runner):
    continuous = [trade("A", 5), trade("B", 6, entry="2023-01-02")]
    separate = [trade("B", 4, "stop_loss", entry="2023-01-02"), trade("C", 6, entry="2023-01-02")]
    assert runner.entry_comparison(separate, continuous, "2023") == dict(
        common=1, fold_only=1, continuous_only=0, changed_exit=1
    )
