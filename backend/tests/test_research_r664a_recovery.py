"""Focused tests for the R664A read-only recovery reader."""

from __future__ import annotations

import importlib.util
import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, ClassVar

import pytest

ROOT = Path(__file__).resolve().parents[2]
RECOVERY = ROOT / "scripts" / "research_r664a_recovery.py"
ATTEMPT = ROOT / "data" / "factor_research" / "research" / "r664_factor_reuse_attempt.json"
RUN_ID = "abcd123456"
RUN_KEY = "v1|f1|2x"
SUMMARY = {
    "annual_return": 0.1,
    "max_drawdown": -0.05,
    "n_trades": 2,
    "sharpe": 1.2,
    "total_return": 0.08,
    "win_rate": 0.55,
}


def _module() -> Any:
    spec = importlib.util.spec_from_file_location("research_r664a_recovery_test", RECOVERY)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _manifest_config_payload() -> dict[str, Any]:
    return {
        "strategy_id": "r664a_recovery_test",
        "symbols": ["000001"],
        "start": "2022-05-05",
        "end": "2022-12-31",
        "params": {
            "scoring": {"v1_score": 1.0},
            "directions": {"v1_score": "high"},
            "top_rank": 20,
            "max_industry_positions": 3,
        },
        "overrides": {"max_hold_days": 60, "stop_loss": -0.12, "trailing_stop": None},
        "matching": "open_t+1",
        "entry_fill": "open_t+1",
        "exit_fill": "open_t+1",
        "fees_pct": 0.0004,
        "commission_pct": 0.0004,
        "stamp_tax_pct": 0.0005,
        "slippage_bps": 10.0,
        "max_positions": 10,
        "max_exposure_pct": 1.0,
        "position_sizing": "equal",
        "position_policy": None,
        "position_policy_params": None,
    }


def _manifest() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "run_id": RUN_ID,
        "persistence": {"status": "saved"},
        "lookahead": {"status": "passed"},
        "execution_timing": {"status": "passed"},
        "config": _manifest_config_payload(),
        "result_summary": dict(SUMMARY),
    }


@dataclass
class _Prepared:
    signature: str = "sig"


class _Result:
    error = None

    def __init__(self) -> None:
        self.equity_curve = [
            {"date": "2022-05-06", "equity": 1.0},
            {"date": "2022-05-09", "equity": 1.01},
        ]
        self.trades = [{"symbol": "000001"}, {"symbol": "000002"}]
        self.stats = dict(SUMMARY)


class _Service:
    def __init__(self) -> None:
        self.calls: list[Any] = []

    def _matrix_prepare_signature(self, config: Any) -> str:
        return "sig"

    def run(self, config: Any, *, prepared: Any, result_policy: Any) -> _Result:
        self.calls.append({"config": config, "prepared": prepared, "result_policy": result_policy})
        return _Result()

    def _trade_to_dict(self, trade: Any) -> dict[str, Any]:
        return trade


class _P5:
    def _select_stats(self, stats: dict[str, Any]) -> dict[str, Any]:
        return dict(stats)


class _R630:
    def __init__(self) -> None:
        self.calls: list[Any] = []

    def _run_metrics(self, run: dict[str, Any], hs300: Any, equal_weight: Any) -> dict[str, Any]:
        self.calls.append((run, hs300, equal_weight))
        return {"excess_hs300_annual": 0.01}


class _R644:
    def __init__(self) -> None:
        self.r630 = _R630()

    def _r630(self) -> _R630:
        return self.r630


class _Policy:
    def __init__(self, include_monte_carlo: bool = True) -> None:
        self.include_monte_carlo = include_monte_carlo


class _FakeBase:
    NEW_VARIANTS = ("v1",)
    BASE_VARIANT = "base"
    SCORE_FIELDS: ClassVar[dict[str, str]] = {"base": "base_score", "v1": "v1_score"}
    BASE_MAX_POSITIONS = 10
    BASE_INDUSTRY_CAP = 3
    ALL_WINDOWS: ClassVar[dict[str, dict[str, date]]] = {
        "f1": {"start": date(2022, 5, 5), "end": date(2022, 12, 31)}
    }
    BacktestResultPolicy = _Policy

    def __init__(self, *, expected_payload: dict[str, Any] | None = None) -> None:
        self.expected_payload = expected_payload or _manifest_config_payload()
        self.r644 = _R644()

    def variant_specs(self) -> tuple[dict[str, Any], ...]:
        return (
            {"variant": "base", "score_field": "base_score"},
            {"variant": "v1", "score_field": "v1_score"},
        )

    def run_plan(self) -> dict[str, Any]:
        return {
            "new_runs": [{"phase": "train_fold", "variant": "v1", "window": "f1", "cost": "2x"}],
            "reuse_runs": [],
            "counts": {"new": 1, "reuse": 0, "total": 1},
        }

    def _manifest_execution_gate(
        self, manifest: dict[str, Any], *, variant: str, window: str, cost: str, label: str
    ) -> dict[str, bool]:
        return {"window": True, "score_direction": True}

    def _build_candidate_replay_config(
        self,
        binding: Any,
        prepared: Any,
        *,
        score_field: str,
        start: date,
        end: date,
        cost: str,
        max_positions: int,
        industry_cap: int,
    ) -> Any:
        return _module()._manifest_config(self.expected_payload)

    def _typed_config_checks(
        self,
        config: Any,
        *,
        prepared: Any,
        service: Any,
        score_field: str,
        start: date,
        end: date,
        cost: str,
        max_positions: int,
        industry_cap: int,
        label: str,
    ) -> dict[str, bool]:
        return {"prepared_signature": True, "typed_config_start": True}

    def _r644(self) -> _R644:
        return self.r644


def _binding(tmp_path: Path) -> dict[str, Any]:
    return {
        "root": tmp_path,
        "service": _Service(),
        "p5": _P5(),
        "prepared_by_window": {"f1": _Prepared()},
        "runtime_fixed": {"industries": {}},
    }


def _write_manifest(tmp_path: Path, manifest: dict[str, Any] | None = None) -> dict[str, Any]:
    manifest = manifest or _manifest()
    path = tmp_path / "data" / "backtest_runs" / f"{RUN_ID}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest), encoding="utf-8")
    import hashlib

    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return {
        "kind": "new_formal",
        "phase": "train_fold",
        "variant": "v1",
        "window": "f1",
        "cost": "2x",
        "run_id": RUN_ID,
        "manifest_path": f"backtest_runs/{RUN_ID}.json",
        "manifest_sha256": digest,
    }


def test_recovery_binding_is_deterministic_over_all_84_saved_records() -> None:
    module = _module()
    attempt = json.loads(ATTEMPT.read_text(encoding="utf-8"))
    records = [row for row in attempt["observed_manifests"] if row.get("kind") == "new_formal"]
    first = module.recovery_binding(records, ROOT)
    second = module.recovery_binding(records, ROOT)
    assert first == second
    assert first["original_research_id"] == "R664"
    assert first["record_count"] == 84
    assert len(first["records"]) == 84
    assert all(
        row["key"] == f"{row['variant']}|{row['window']}|{row['cost']}" for row in first["records"]
    )
    assert first["manifest_set_sha256"] == module._canonical_sha256(first["records"])
    assert first["score_fingerprint"]
    dumped = json.dumps(first, ensure_ascii=False)
    assert "/Users/" not in dumped
    assert "traceback" not in dumped


def test_recovery_binding_rejects_incomplete_grid() -> None:
    module = _module()
    attempt = json.loads(ATTEMPT.read_text(encoding="utf-8"))
    records = [row for row in attempt["observed_manifests"] if row.get("kind") == "new_formal"]
    with pytest.raises(RuntimeError, match="requires 84"):
        module.recovery_binding(records[:-1], ROOT)


def test_replay_saved_run_returns_real_replay_shape_without_formal_creation(tmp_path: Path) -> None:
    module = _module()
    base = _FakeBase()
    binding = _binding(tmp_path)
    record = _write_manifest(tmp_path)
    run = module.replay_saved_run(base, binding, record, {"2022-05-06": 0.0}, {"2022-05-06": 0.0})
    assert run["source"] == "r664_saved_manifest_deterministic_replay"
    assert run["run_id"] == RUN_ID
    assert run["manifest_sha256"] == record["manifest_sha256"]
    assert run["curve"] == [
        {"date": "2022-05-06", "equity": 1.0},
        {"date": "2022-05-09", "equity": 1.01},
    ]
    assert len(run["trades"]) == 2
    assert run["trade_count"] == SUMMARY["n_trades"]
    assert run["stats"] == SUMMARY
    assert run["metrics"] == {"excess_hs300_annual": 0.01}
    assert run["replay_checks"]["stats_match"] is True
    assert run["replay_checks"]["trade_count_match"] is True
    assert run["replay_checks"]["prepared_signature_match"] is True
    assert run["formal_evidence"]["persistence"] == "saved"
    assert run["formal_evidence"]["lookahead"] == "passed"
    assert run["formal_evidence"]["execution_timing"] == "passed"
    assert len(binding["service"].calls) == 1
    assert base.r644.r630.calls


def test_replay_saved_run_rejects_manifest_hash_mismatch(tmp_path: Path) -> None:
    module = _module()
    base = _FakeBase()
    binding = _binding(tmp_path)
    record = _write_manifest(tmp_path)
    record["manifest_sha256"] = "0" * 64
    with pytest.raises(RuntimeError, match="manifest hash changed"):
        module.replay_saved_run(base, binding, record, {}, {})


def test_replay_saved_run_rejects_unpassed_lookahead(tmp_path: Path) -> None:
    module = _module()
    base = _FakeBase()
    binding = _binding(tmp_path)
    manifest = _manifest()
    manifest["lookahead"] = {"status": "failed"}
    record = _write_manifest(tmp_path, manifest)
    with pytest.raises(RuntimeError, match="lookahead is not passed"):
        module.replay_saved_run(base, binding, record, {}, {})


def test_replay_saved_run_rejects_typed_config_mismatch(tmp_path: Path) -> None:
    module = _module()
    payload = _manifest_config_payload()
    payload["max_positions"] = 99
    base = _FakeBase(expected_payload=payload)
    binding = _binding(tmp_path)
    record = _write_manifest(tmp_path)
    with pytest.raises(RuntimeError, match="typed config differs"):
        module.replay_saved_run(base, binding, record, {}, {})


def test_replay_saved_runs_reports_progress_and_duplicate_keys(tmp_path: Path) -> None:
    module = _module()
    base = _FakeBase()
    binding = _binding(tmp_path)
    record = _write_manifest(tmp_path)
    calls: list[tuple[int, int, str]] = []
    runs = module.replay_saved_runs(
        base,
        binding,
        [record],
        {},
        {},
        progress=lambda index, total, row: calls.append((index, total, row["key"])),
        require_complete=False,
    )
    assert list(runs) == [RUN_KEY]
    assert calls == [(1, 1, RUN_KEY)]
    with pytest.raises(RuntimeError, match="duplicate replay key"):
        module.replay_saved_runs(base, binding, [record, record], {}, {}, require_complete=False)


_SNAPSHOT_INPUTS = (
    ROOT / "data" / "kline_daily_enriched",
    ROOT / "data" / "backtest_runs",
    ROOT / "data" / "research/r40_engine_data/kline_daily_enriched",
    ROOT / "data" / "ext_data/alt_hs300/timeseries",
    ROOT / "data" / "research/macro/shibor.parquet",
)
_MISSING = [path for path in _SNAPSHOT_INPUTS if not path.exists()]


@pytest.mark.skipif(bool(_MISSING), reason="local research snapshot unavailable")
def test_real_saved_manifest_replay_smoke() -> None:
    """One real read-only replay proves curves/trades/stats come from the engine."""
    module = _module()
    base = module._load_base(ROOT)
    binding = base._load_prepared(ROOT)
    binding = {**binding, "root": ROOT}
    attempt = json.loads(ATTEMPT.read_text(encoding="utf-8"))
    record = next(row for row in attempt["observed_manifests"] if row.get("kind") == "new_formal")
    hs300 = base._r644()._r554()._load_hs300_returns(binding["service"])
    equal_weight = base._r644()._r554()._load_equal_weight_returns(binding["candidate_panel"])
    run = module.replay_saved_run(base, binding, record, hs300, equal_weight)
    assert run["source"] == "r664_saved_manifest_deterministic_replay"
    assert run["run_id"] == record["run_id"]
    assert run["manifest_sha256"] == record["manifest_sha256"]
    assert run["curve"]
    assert len(run["trades"]) == run["trade_count"] == run["stats"]["n_trades"]
    assert run["replay_checks"]["stats_match"] is True
    assert run["replay_checks"]["trade_count_match"] is True
    assert run["replay_checks"]["prepared_signature_match"] is True
    assert run["metrics"]
