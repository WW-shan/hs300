#!/usr/bin/env python3
"""R664A read-only recovery reader for the frozen R664 saved manifests.

This module intentionally creates no formal evidence and never calls
``run_with_evidence``.  It validates each predecessor record against the
frozen R664 grid, restores the saved typed configuration, replays the real
project backtest path with ``service.run`` and checks the replay stats and
trade count against the saved manifest summary before deriving metrics.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import sys
from collections.abc import Callable
from dataclasses import asdict, fields, is_dataclass
from datetime import date
from pathlib import Path
from typing import Any

# Bound component of R664A, not an independent research result runner.
RESEARCH_CONTRACT_HELPER_FOR = "data/factor_research/research/r664b_factor_reuse_preregistration.json"

ROOT = Path(__file__).resolve().parents[1]
for _path in (ROOT / "scripts", ROOT / "backend"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from app.backtest.entry_inputs import EntryFilters  # noqa: E402
from app.backtest.strategy import StrategyBacktestConfig  # noqa: E402

PREDECESSOR_RESEARCH_ID = "R664"
PREDECESSOR_RUNNER = "scripts/research_r664_factor_reuse.py"
PREDECESSOR_PREREGISTRATION = "data/factor_research/research/r664_factor_reuse_preregistration.json"
PREDECESSOR_ATTEMPT = "data/factor_research/research/r664_factor_reuse_attempt.json"
EXPECTED_NEW_FORMAL_RUNS = 84
REPLAY_SOURCE = "r664_saved_manifest_deterministic_replay"
_RUN_ID_RE = re.compile(r"[0-9a-f]{10,32}\Z")
_SHA_RE = re.compile(r"[0-9a-f]{64}\Z")
_SUMMARY_KEYS = (
    "annual_return",
    "max_drawdown",
    "n_trades",
    "sharpe",
    "total_return",
    "win_rate",
)
_REQUIRED_RECORD_KEYS = {
    "kind",
    "phase",
    "variant",
    "window",
    "cost",
    "run_id",
    "manifest_path",
    "manifest_sha256",
}


def _sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _canonical_sha256(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()


def _verify_sidecar(path: Path) -> str:
    path = Path(path)
    sidecar = path.with_name(path.name + ".sha256")
    if not sidecar.is_file():
        raise RuntimeError(f"R664A missing sidecar: {sidecar}")
    parts = sidecar.read_text(encoding="ascii").split()
    if len(parts) < 2 or not _SHA_RE.fullmatch(parts[0]):
        raise RuntimeError(f"R664A invalid sidecar: {sidecar}")
    if Path(parts[1]).name != path.name:
        raise RuntimeError(f"R664A sidecar filename mismatch: {sidecar}")
    actual = _sha256(path)
    if actual != parts[0]:
        raise RuntimeError(f"R664A sidecar hash mismatch: {path}")
    return actual


def _load_base(root: Path = ROOT) -> Any:
    path = Path(root) / PREDECESSOR_RUNNER
    name = "research_r664_factor_reuse"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"R664A cannot load base runner: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _record_key(record: dict[str, Any]) -> str:
    return f"{record['variant']}|{record['window']}|{record['cost']}"


def _plan_index(base: Any, *, require_complete: bool = True) -> dict[str, dict[str, Any]]:
    specs = {row["variant"]: row for row in base.variant_specs()}
    out: dict[str, dict[str, Any]] = {}
    for row in base.run_plan()["new_runs"]:
        key = f"{row['variant']}|{row['window']}|{row['cost']}"
        if key in out:
            raise RuntimeError(f"R664A duplicate run-plan key: {key}")
        spec = specs.get(row["variant"])
        if spec is None:
            raise RuntimeError(f"R664A run-plan variant missing spec: {row['variant']}")
        out[key] = {**row, "score_field": spec["score_field"]}
    if require_complete and len(out) != EXPECTED_NEW_FORMAL_RUNS:
        raise RuntimeError(f"R664A frozen new-run grid changed: {len(out)}")
    return out


def _normalize_records(base: Any, records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if len(records) != EXPECTED_NEW_FORMAL_RUNS:
        raise RuntimeError(
            f"R664A requires {EXPECTED_NEW_FORMAL_RUNS} new_formal records, got {len(records)}"
        )
    plan = _plan_index(base, require_complete=True)
    normalized: list[dict[str, Any]] = []
    seen: set[str] = set()
    for record in records:
        if not isinstance(record, dict):
            raise RuntimeError("R664A record must be a mapping")
        missing = _REQUIRED_RECORD_KEYS - set(record)
        if missing:
            raise RuntimeError(f"R664A record missing fields: {sorted(missing)}")
        if record.get("kind") != "new_formal":
            raise RuntimeError(f"R664A record kind changed: {record.get('kind')}")
        key = _record_key(record)
        if key not in plan:
            raise RuntimeError(f"R664A record is outside the frozen R664 grid: {key}")
        if key in seen:
            raise RuntimeError(f"R664A duplicate record key: {key}")
        if record.get("phase") != plan[key]["phase"]:
            raise RuntimeError(f"R664A record phase mismatch: {key}")
        existing_key = record.get("key")
        if existing_key is not None and existing_key != key:
            raise RuntimeError(f"R664A record key mismatch: {key} != {existing_key}")
        run_id = str(record.get("run_id") or "")
        if not _RUN_ID_RE.fullmatch(run_id):
            raise RuntimeError(f"R664A invalid run_id: {key}")
        if record.get("manifest_path") != f"backtest_runs/{run_id}.json":
            raise RuntimeError(f"R664A manifest_path/run_id mismatch: {key}")
        if not _SHA_RE.fullmatch(str(record.get("manifest_sha256") or "")):
            raise RuntimeError(f"R664A invalid manifest sha256: {key}")
        seen.add(key)
        normalized.append({**record, "key": key})
    if seen != set(plan):
        missing = sorted(set(plan) - seen)
        extra = sorted(seen - set(plan))
        raise RuntimeError(f"R664A recovery grid mismatch: missing={missing} extra={extra}")
    return normalized


def recovery_binding(records: list[dict[str, Any]], root: Path = ROOT) -> dict[str, Any]:
    """Return the deterministic, JSON-serializable R664A recovery binding.

    The binding is stored in the R664A preregistration and must be stable
    across freeze/preflight calls.  It contains only relative paths and
    content hashes, never machine-local absolute paths.
    """
    root = Path(root)
    base = _load_base(root)
    normalized = _normalize_records(base, records)
    prereg_path = root / PREDECESSOR_PREREGISTRATION
    attempt_path = root / PREDECESSOR_ATTEMPT
    prereg = json.loads(prereg_path.read_text(encoding="utf-8"))
    prepared = (prereg.get("parameters") or {}).get("prepared_matrix_binding") or {}
    return {
        "original_research_id": PREDECESSOR_RESEARCH_ID,
        "original_runner": base.RUNNER,
        "original_runner_sha256": _sha256(root / base.RUNNER),
        "original_preregistration": base.RESEARCH_PREREGISTRATION,
        "original_preregistration_sha256": _verify_sidecar(prereg_path),
        "original_attempt": PREDECESSOR_ATTEMPT,
        "original_attempt_sha256": _verify_sidecar(attempt_path),
        "record_count": len(normalized),
        "records": normalized,
        "manifest_set_sha256": _canonical_sha256(normalized),
        "run_plan_sha256": _canonical_sha256(base.run_plan()),
        "score_binding": prepared.get("score_binding"),
        "score_fingerprint": prepared.get("score_fingerprint"),
        "recovery_policy": (
            "same frozen experiment; deterministic read-only replay of saved manifests; "
            "no new formal run, reselection or parameter change"
        ),
    }


def _manifest_config(payload: dict[str, Any]) -> StrategyBacktestConfig:
    """Restore the project's typed config from a saved evidence dictionary."""
    known = {field.name for field in fields(StrategyBacktestConfig)}
    values = {key: value for key, value in payload.items() if key in known}
    if "start" not in values or "end" not in values:
        raise RuntimeError("R664A saved config is missing start/end")
    values["start"] = date.fromisoformat(str(values["start"]))
    values["end"] = date.fromisoformat(str(values["end"]))
    if values.get("entry_filters") is not None:
        values["entry_filters"] = EntryFilters.model_validate(values["entry_filters"])
    return StrategyBacktestConfig(**values)


def _config_identity(config: Any) -> Any:
    return asdict(config) if is_dataclass(config) else config


def _typed_config_gate(
    base: Any,
    *,
    binding: dict[str, Any],
    record: dict[str, Any],
    spec: dict[str, Any],
    manifest: dict[str, Any],
) -> tuple[Any, dict[str, Any]]:
    prepared = binding["prepared_by_window"][record["window"]]
    window = base.ALL_WINDOWS[record["window"]]
    actual = _manifest_config(manifest.get("config") or {})
    expected = base._build_candidate_replay_config(
        binding,
        prepared,
        score_field=spec["score_field"],
        start=window["start"],
        end=window["end"],
        cost=record["cost"],
        max_positions=base.BASE_MAX_POSITIONS,
        industry_cap=base.BASE_INDUSTRY_CAP,
    )
    if _config_identity(actual) != _config_identity(expected):
        left = _config_identity(actual)
        right = _config_identity(expected)
        diff = sorted(key for key in set(left) | set(right) if left.get(key) != right.get(key))
        raise RuntimeError(f"R664A typed config differs from frozen R664 design: {diff}")
    checks = base._typed_config_checks(
        actual,
        prepared=prepared,
        service=binding["service"],
        score_field=spec["score_field"],
        start=window["start"],
        end=window["end"],
        cost=record["cost"],
        max_positions=base.BASE_MAX_POSITIONS,
        industry_cap=base.BASE_INDUSTRY_CAP,
        label=f"R664A:{_record_key(record)}",
    )
    if not all(bool(value) for value in checks.values()):
        failed = sorted(key for key, value in checks.items() if not value)
        raise RuntimeError(f"R664A typed config gate failed: {failed}")
    return actual, checks


def _formal_evidence(manifest: dict[str, Any], manifest_path: Path, digest: str) -> dict[str, Any]:
    return {
        "schema_version": manifest.get("schema_version"),
        "run_id": manifest.get("run_id"),
        "persistence": (manifest.get("persistence") or {}).get("status"),
        "lookahead": (manifest.get("lookahead") or {}).get("status"),
        "execution_timing": (manifest.get("execution_timing") or {}).get("status"),
        "manifest_path": f"backtest_runs/{manifest_path.name}",
        "manifest_sha256": digest,
    }


def _compare_manifest_summary(
    manifest: dict[str, Any],
    *,
    trades: list[dict[str, Any]],
    stats: dict[str, Any],
) -> dict[str, bool]:
    summary = manifest.get("result_summary") or {}
    mismatches = {
        key: {"manifest": summary.get(key), "replay": stats.get(key)}
        for key in _SUMMARY_KEYS
        if summary.get(key) != stats.get(key)
    }
    if mismatches:
        raise RuntimeError(f"R664A replay stats mismatch: {mismatches}")
    expected_trades = summary.get("n_trades")
    if expected_trades is None or int(expected_trades) != len(trades):
        raise RuntimeError(
            f"R664A replay trade count mismatch: manifest={expected_trades} replay={len(trades)}"
        )
    return {"stats_match": True, "trade_count_match": True}


def replay_saved_run(
    base: Any,
    binding: dict[str, Any],
    record: dict[str, Any],
    hs300: dict[str, float],
    equal_weight: dict[str, float],
) -> dict[str, Any]:
    """Validate and deterministically replay one saved R664 new-formal manifest.

    The run contains the real ``equity_curve``, ``trades`` and ``stats`` from
    the project backtest service.  It never creates a formal manifest and is
    not eligible for promotion as new evidence.
    """
    plan = _plan_index(base, require_complete=False)
    key = _record_key(record)
    if key not in plan:
        raise RuntimeError(f"R664A record is outside the frozen R664 grid: {key}")
    expected = plan[key]
    if record.get("phase") != expected["phase"]:
        raise RuntimeError(f"R664A record phase mismatch: {key}")
    run_id = str(record.get("run_id") or "")
    if not _RUN_ID_RE.fullmatch(run_id):
        raise RuntimeError(f"R664A invalid run_id: {key}")
    if record.get("manifest_path") != f"backtest_runs/{run_id}.json":
        raise RuntimeError(f"R664A manifest_path/run_id mismatch: {key}")
    digest = str(record.get("manifest_sha256") or "")
    if not _SHA_RE.fullmatch(digest):
        raise RuntimeError(f"R664A invalid manifest sha256: {key}")
    manifest_file = Path(binding["root"]) / "data" / record["manifest_path"]
    if not manifest_file.is_file():
        raise RuntimeError(f"R664A saved manifest is missing: {record['manifest_path']}")
    actual_digest = _sha256(manifest_file)
    if actual_digest != digest:
        raise RuntimeError(f"R664A saved manifest hash changed: {key}")
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    if manifest.get("run_id") != run_id:
        raise RuntimeError(f"R664A saved manifest run_id changed: {key}")
    if (manifest.get("persistence") or {}).get("status") != "saved":
        raise RuntimeError(f"R664A saved manifest persistence is not saved: {key}")
    if (manifest.get("lookahead") or {}).get("status") != "passed":
        raise RuntimeError(f"R664A saved manifest lookahead is not passed: {key}")
    if (manifest.get("execution_timing") or {}).get("status") != "passed":
        raise RuntimeError(f"R664A saved manifest execution_timing is not passed: {key}")
    execution_checks = base._manifest_execution_gate(
        manifest,
        variant=record["variant"],
        window=record["window"],
        cost=record["cost"],
        label=f"R664A:{key}",
    )
    if not all(bool(value) for value in execution_checks.values()):
        failed = sorted(name for name, value in execution_checks.items() if not value)
        raise RuntimeError(f"R664A execution manifest gate failed: {failed}")
    spec = next(item for item in base.variant_specs() if item["variant"] == record["variant"])
    config, typed_checks = _typed_config_gate(
        base, binding=binding, record=record, spec=spec, manifest=manifest
    )
    prepared = binding["prepared_by_window"][record["window"]]
    result = binding["service"].run(
        config,
        prepared=prepared,
        result_policy=base.BacktestResultPolicy(include_monte_carlo=False),
    )
    if result.error:
        raise RuntimeError(f"R664A replay error: {key}: {result.error}")
    trades = [
        trade if isinstance(trade, dict) else binding["service"]._trade_to_dict(trade)
        for trade in result.trades
    ]
    stats = binding["p5"]._select_stats(result.stats)
    summary_checks = _compare_manifest_summary(manifest, trades=trades, stats=stats)
    window = base.ALL_WINDOWS[record["window"]]
    run = {
        "label": f"r664a_recovery_{record['variant']}_{record['window']}_{record['cost']}",
        "phase": record["phase"],
        "variant": record["variant"],
        "window": record["window"],
        "cost": record["cost"],
        "score_field": spec["score_field"],
        "start": str(window["start"]),
        "end": str(window["end"]),
        "curve": list(result.equity_curve),
        "stats": stats,
        "trades": trades,
        "trade_count": len(trades),
        "run_id": run_id,
        "manifest_path": record["manifest_path"],
        "manifest_sha256": actual_digest,
        "formal_evidence": _formal_evidence(manifest, manifest_file, actual_digest),
        "execution_checks": execution_checks,
        "typed_config_checks": typed_checks,
        "prepared_signature_match": bool(typed_checks.get("prepared_signature")),
        "replay_checks": {
            **summary_checks,
            "prepared_signature_match": bool(typed_checks.get("prepared_signature")),
            "typed_config_match": True,
            "manifest_sha256_match": True,
            "run_id_match": True,
            "formal_status_saved": True,
            "lookahead_passed": True,
            "execution_timing_passed": True,
        },
        "source": REPLAY_SOURCE,
    }
    run["metrics"] = base._r644()._r630()._run_metrics(run, hs300, equal_weight)
    return run


def replay_saved_runs(
    base: Any,
    binding: dict[str, Any],
    records: list[dict[str, Any]],
    hs300: dict[str, float],
    equal_weight: dict[str, float],
    progress: Callable[[int, int, dict[str, Any]], None] | None = None,
    *,
    require_complete: bool = True,
) -> dict[str, dict[str, Any]]:
    """Replay a batch of saved R664 manifests, keyed by variant|window|cost."""
    total = len(records)
    normalized: list[dict[str, Any]] = []
    for record in records:
        key = _record_key(record)
        existing = record.get("key")
        if existing is not None and existing != key:
            raise RuntimeError(f"R664A record key mismatch: {key} != {existing}")
        normalized.append({**record, "key": key})
    out: dict[str, dict[str, Any]] = {}
    for index, record in enumerate(normalized, start=1):
        key = record["key"]
        if key in out:
            raise RuntimeError(f"R664A duplicate replay key: {key}")
        if progress is not None:
            progress(index, total, record)
        out[key] = replay_saved_run(base, binding, record, hs300, equal_weight)
    if require_complete:
        expected = set(_plan_index(base, require_complete=True))
        if set(out) != expected:
            missing = sorted(expected - set(out))
            extra = sorted(set(out) - expected)
            raise RuntimeError(
                f"R664A replayed grid is incomplete: missing={missing[:3]} extra={extra[:3]}"
            )
    return out
