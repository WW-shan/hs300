from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/r804_replay.py"


def module():
    spec = importlib.util.spec_from_file_location("r804_replay_test", SCRIPT)
    assert spec and spec.loader
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def _result(runner, *, error=None, stats=None, curve=None, trades=None):
    curve = curve or [{"date": "2026-01-02", "equity": 101.0}]
    trades = trades or [{"symbol": "000001.SZ", "entry_date": "2026-01-01", "exit_date": "2026-01-02"}]
    return SimpleNamespace(
        error=error,
        run_id="new-run-id",
        equity_curve=curve,
        trades=trades,
        stats=stats or {},
        evidence={
            "run_id": "new-run-id",
            "persistence": {"status": "saved", "path": "backtest_runs/new-run-id.json"},
            "reproducibility_sha256": "repro-hash",
        },
    )


def _formal_guard(monkeypatch, calls):
    from app.factor_research import evidence_guard

    def guard(result, *, label, data_dir):
        calls.append(("guard", label, data_dir))
        return {
            "formal_status": {
                "manifest_path": f"backtest_runs/{result.run_id}.json",
                "manifest_sha256": "new-manifest-sha",
            }
        }

    monkeypatch.setattr(evidence_guard, "require_formal_evidence", guard)


def _source_binding(runner, manifest_path, curve, trades, profile):
    import hashlib

    manifest_path.write_bytes(b'{"frozen":true}\n')
    return {
        "manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
        "curve_sha256": runner.canonical_sha256(curve),
        "trades_sha256": runner.canonical_sha256(trades),
        "profile": profile,
    }


def test_formal_replay_checks_exact_hashes_profile_and_terminal_details(tmp_path, monkeypatch) -> None:
    runner = module()
    result = _result(runner, stats={
        "terminal_settlement_count": 1,
        "unexecuted_exit_intent_count": 1,
        "unexecuted_exit_intents": [{"reason": "stop", "signal_date": "2026-01-01"}],
        "terminal_valuations": [{
            "symbol": "000001.SZ", "price_source_date": "2026-01-02",
            "pending_exit_reason": "signal",
            "unexecuted_exit_intents": [{"reason": "signal", "signal_date": "2026-01-02"}],
        }],
    })

    calls = []
    _formal_guard(monkeypatch, calls)

    class Service:
        def run_with_evidence(self, config, prepared):
            calls.append(("run",))
            assert config == "frozen-config" and prepared == "frozen-prepared"
            return result

    expected_profile = {"annualized_return": 0.01, "trade_count": 1}
    source = _source_binding(
        runner, tmp_path / "source.json", result.equity_curve, result.trades, expected_profile
    )
    replay = runner.run_with_evidence_replay(
        Service(), "frozen-config", "frozen-prepared", source_row=source,
        variant="static13_cq", matcher_version="old", label="synthetic", data_dir=tmp_path,
        source_manifest_path=tmp_path / "source.json", require_exact_match=True,
        expected_profile=expected_profile,
        profile_fn=lambda curve, trades: expected_profile,
    )
    assert replay["curve_sha256"] == source["curve_sha256"]
    assert replay["trades_sha256"] == source["trades_sha256"]
    assert replay["profile"] == expected_profile
    assert replay["manifest_sha256"] == "new-manifest-sha"
    assert calls[0] == ("run",) and calls[1][0] == "guard"
    assert replay["terminal_details"]["terminal_settlement_count"] is None
    assert replay["terminal_details"]["terminal_valuation_count"] == 1
    assert replay["terminal_details"]["legacy_forced_terminal_close_count"] == 1
    assert replay["terminal_details"]["unexecuted_exit_intents"] == [
        {"reason": "stop", "signal_date": "2026-01-01"}
    ]


def test_top_level_empty_intent_list_is_authoritative_over_nested_details(tmp_path, monkeypatch) -> None:
    runner = module()
    _formal_guard(monkeypatch, [])
    result = _result(runner, stats={
        "terminal_settlement_count": 1,
        "terminal_valuations": [{
            "unexecuted_exit_intents": [{"reason": "stale_nested_value"}],
        }],
        "unexecuted_exit_intents": [],
        "unexecuted_exit_intent_count": 9,
    })

    class Service:
        def run_with_evidence(self, config, prepared):
            return result

    source = _source_binding(
        runner, tmp_path / "source.json", result.equity_curve, result.trades, {"ok": True}
    )
    replay = runner.run_with_evidence_replay(
        Service(), None, None, source_row=source, variant="v", matcher_version="current",
        label="empty-intents", data_dir=tmp_path, source_manifest_path=tmp_path / "source.json",
        require_exact_match=False,
    )
    details = replay["terminal_details"]
    assert details["unexecuted_exit_intents"] == []
    assert details["unexecuted_exit_intent_count"] == 0
    assert details["pending_exit_details_status"] == "known"
    assert details["terminal_settlement_count"] == 1
    assert replay["stats"]["terminal_settlement_count"] == 1


def test_legacy_terminal_trade_count_is_not_reported_as_valuation_count(tmp_path, monkeypatch) -> None:
    runner = module()
    _formal_guard(monkeypatch, [])
    result = _result(runner, stats={
        "terminal_settlement_count": 4,
        "pending_exit_positions": 2,
    })

    class Service:
        def run_with_evidence(self, config, prepared):
            return result

    source = _source_binding(
        runner, tmp_path / "source.json", result.equity_curve, result.trades, {"ok": True}
    )
    replay = runner.run_with_evidence_replay(
        Service(), None, None, source_row=source, variant="v", matcher_version="legacy",
        label="legacy-terminal", data_dir=tmp_path,
        source_manifest_path=tmp_path / "source.json", require_exact_match=False,
    )
    details = replay["terminal_details"]
    assert details["terminal_settlement_count"] is None
    assert details["terminal_valuation_count"] is None
    assert details["legacy_forced_terminal_close_count"] == 4
    assert details["terminal_count_semantics"] == "legacy_forced_terminal_closures"
    assert details["unexecuted_exit_intents"] is None
    assert details["unexecuted_exit_intent_count"] is None
    assert replay["stats"]["legacy_forced_terminal_close_count"] == 4
    assert "terminal_settlement_count" not in replay["stats"]


def test_formal_replay_fails_closed_for_exact_hash_or_profile_drift(tmp_path, monkeypatch) -> None:
    runner = module()
    _formal_guard(monkeypatch, [])

    class Service:
        def __init__(self, result):
            self.result = result

        def run_with_evidence(self, config, prepared):
            return self.result

    good = _result(runner)
    result = _result(runner)
    source = _source_binding(
        runner, tmp_path / "source.json", result.equity_curve, result.trades, {"score": 1}
    )
    source["curve_sha256"] = "wrong"
    with pytest.raises(RuntimeError, match="exact replay mismatch"):
        runner.run_with_evidence_replay(
            Service(good), None, None, source_row=source, variant="v", matcher_version="old",
            label="test", data_dir=tmp_path, source_manifest_path=tmp_path / "source.json",
            require_exact_match=True, expected_profile={"score": 1},
        )
    with pytest.raises(RuntimeError, match="exact profile mismatch"):
        runner.run_with_evidence_replay(
            Service(good), None, None, source_row={
                **source,
                "curve_sha256": runner.canonical_sha256(good.equity_curve),
                "profile": {"score": 2},
            },
            variant="v", matcher_version="old", label="test", data_dir=tmp_path,
            source_manifest_path=tmp_path / "source.json", require_exact_match=True,
            expected_profile={"score": 2}, profile_fn=lambda *_: {"score": 1},
        )


def test_corrected_side_can_differ_and_unknown_terminal_fields_stay_unknown(tmp_path, monkeypatch) -> None:
    runner = module()
    _formal_guard(monkeypatch, [])
    result = _result(
        runner,
        curve=[{"date": "2026-01-02", "equity": 99.0}],
        trades=[],
        stats={},
    )

    class Service:
        def run_with_evidence(self, config, prepared):
            return result

    source = _source_binding(
        runner, tmp_path / "source.json", [{"old": "curve"}], [{"old": "trade"}], {"old": True}
    )
    replay = runner.run_with_evidence_replay(
        Service(), None, None, source_row=source, variant="static13_cq", matcher_version="corrected",
        label="corrected", data_dir=tmp_path, source_manifest_path=tmp_path / "source.json",
        require_exact_match=False, profile_fn=lambda *_: {"changed": True},
    )
    assert replay["curve_sha256"] != source["curve_sha256"]
    assert replay["trades_sha256"] != source["trades_sha256"]
    assert replay["terminal_details"]["status"] == "unknown"
    assert replay["terminal_details"]["terminal_valuations"] is None
    assert replay["terminal_details"]["unexecuted_exit_intents"] is None


def test_simulator_class_is_restored_even_when_replay_raises() -> None:
    runner = module()
    original = type("Original", (), {})
    replacement = type("Replacement", (), {})
    engine = SimpleNamespace(LegacySimulator=original)
    with pytest.raises(ValueError), runner.use_simulator_class(replacement, engine_module=engine):
        assert engine.LegacySimulator is replacement
        raise ValueError("synthetic interruption")
    assert engine.LegacySimulator is original


def test_frozen_manifest_sha_is_verified(tmp_path: Path) -> None:
    runner = module()
    manifest = tmp_path / "source.json"
    manifest.write_text('{"schema_version":1}\n', encoding="utf-8")
    import hashlib

    digest = hashlib.sha256(manifest.read_bytes()).hexdigest()
    assert runner.verify_frozen_manifest(manifest, digest) == digest
    with pytest.raises(RuntimeError, match="manifest SHA mismatch"):
        runner.verify_frozen_manifest(manifest, "0" * 64)
