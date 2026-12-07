#!/usr/bin/env python3
"""R610: daily append runner for the frozen R608 forward-OOS shadow ledger.

The runner is intentionally non-return research infrastructure.  It reuses the
published R608 ledger, membership/macro snapshot helpers, scoring/selection
helpers and stop rules; it never imports the paper order/account path.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any, Mapping, Sequence

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
    validate_result_for_preregistration,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)

RESEARCH_TYPE = "non_return_research"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r610_shadow_daily_append_preregistration.json"
)

RESEARCH_ID = "R610"
RUNNER = "scripts/research_r610_shadow_daily_append.py"
DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r610_shadow_daily_append_result.json"
MARKDOWN = RESEARCH / "r610_shadow_daily_append_result.md"
SYNC_ATTACHMENT = RESEARCH / "r610_shadow_daily_append_sync_evidence.json"
INPUT_DIR = RESEARCH / "r610_shadow_daily_append_inputs"
SNAPSHOT_DIR = RESEARCH / "r610_shadow_daily_append_snapshots"
FROZEN_MEMBERSHIP = INPUT_DIR / "current_members_2026-12-04.json"

R608_RUNNER = ROOT / "scripts/research_r608_forward_oos_shadow.py"
R608_RESULT = RESEARCH / "r608_forward_oos_shadow_v3_result.json"
R608_PREREG = RESEARCH / "r608_forward_oos_shadow_v3_preregistration.json"
R608_SPEC = RESEARCH / "r608_forward_oos_shadow_v3" / "spec" / "frozen_r578.json"
CURRENT_MEMBERS = DATA / "hs300" / "current_members.json"
KLINE_ENRICHED = DATA / "kline_daily_enriched"
KLINE_DAILY = DATA / "kline_daily"
INDEX_DAILY = DATA / "kline_index_daily"
INDEX_ENRICHED = DATA / "kline_index_enriched"

FORMAL_FORWARD_OOS_START = date(2026, 12, 7)
V5_STATIC_END = date(2026, 12, 2)
EXPECTED_R608_RESULT_SHA256 = "851bb1ec2e8da4c0129b74c9c18cb6e923699e2fe5db70072b66665cc2e7d163"
EXPECTED_R608_PREREG_SHA256 = "eeab3fb9a65fb6a0500b526a8dd94b0eed96a45e4300c1288d7291e27e478d67"
EXPECTED_R608_RUNNER_SHA256 = "716e57e7421fbb7cd364b05ca4fef65bc2be09e9feeb645cf9b3cfab829e1e9b"
EXPECTED_R608_SPEC_SHA256 = "20a485fdb5a27c155527011108b2c030ac86c84dcb3fc3de28e774bae6270a50"
EXPECTED_R608_STOP_RULES_SHA256 = "a53f1ca46a26fa9ebaac9852ab74529da5fd50d4bff8f8b4083040cc3c37e999"
EXPECTED_V5_TREE_SHA256 = "0b5132275f3ce72cb5ffb1da3e2863c46b0a9b6e1c7dec0b8daecf85157c3952"

R610_EXTRA_HARD_CHECKS = (
    "requested_date_available",
    "sync_completed",
    "shadow_portfolio_computable",
)


def _load_module(name: str, filename: str):
    path = ROOT / "scripts" / filename
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


R608 = _load_module("research_r608_forward_oos_shadow", "research_r608_forward_oos_shadow.py")


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _canonical_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _canonical_text(value: Any) -> str:
    return _canonical_bytes(value).decode("utf-8")


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _hash_json(value: Any) -> str:
    return hashlib.sha256(_canonical_bytes(value)).hexdigest()


def _write_immutable(path: Path, payload: Mapping[str, Any]) -> str:
    return R608._write_immutable(path, payload)


def _write_immutable_or_same(path: Path, payload: Mapping[str, Any]) -> str:
    return R608._write_immutable_or_same(path, payload)


def _write_parquet_immutable_or_same(path: Path, frame: pl.DataFrame) -> str:
    return R608._write_parquet_immutable_or_same(path, frame)


def _latest_partition_date(root: Path, relative: Path) -> date | None:
    paths = sorted((Path(root) / relative.relative_to(ROOT)).glob("date=*/part.parquet"))
    if not paths:
        return None
    return date.fromisoformat(paths[-1].parent.name.removeprefix("date="))


def default_observation_date(root: Path = ROOT) -> date:
    return R608._latest_daily_date(Path(root))


def requires_sync(requested: date, latest: date) -> bool:
    return requested > latest


def resolve_observation_date(
    *,
    requested: date,
    latest_available: date,
    sync_evidence: Mapping[str, Any],
) -> dict[str, Any]:
    requested_available = latest_available >= requested and str(sync_evidence.get("status")) != "failed"
    if requested_available:
        return {
            "observation_date": requested,
            "requested_date": requested,
            "fallback_used": False,
            "requested_date_available": True,
            "reason": None,
        }
    reason = (
        f"requested observation date {requested} is unavailable; "
        f"fell back to latest local enriched session {latest_available}"
    )
    errors = sync_evidence.get("errors") or []
    if errors:
        reason += f"; sync errors: {errors}"
    return {
        "observation_date": latest_available,
        "requested_date": requested,
        "fallback_used": True,
        "requested_date_available": False,
        "reason": reason,
    }


def counts_toward_forward_oos(observation_date: date, status: str) -> bool:
    return observation_date >= FORMAL_FORWARD_OOS_START and status == "ok"


def _latest_revision_records(records: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for record in records:
        day = str(record.get("date"))
        revision = int(record.get("revision") or 1)
        if day not in latest or revision >= int(latest[day].get("revision") or 1):
            latest[day] = dict(record)
    return [latest[day] for day in sorted(latest)]


def _numeric(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def ledger_excess_metrics(
    records: Sequence[Mapping[str, Any]], *, current_date: date
) -> dict[str, dict[str, Any]]:
    revisions = _latest_revision_records(records)
    valid = [
        row
        for row in revisions
        if bool(row.get("counts_toward_forward_oos"))
        and date.fromisoformat(str(row["date"])) >= FORMAL_FORWARD_OOS_START
    ]
    current = next((row for row in revisions if str(row.get("date")) == str(current_date)), None)
    output: dict[str, dict[str, Any]] = {}
    for cost in R608.COSTS:
        daily_values = [
            float(((row.get("metrics") or {}).get(cost) or {}).get("daily_excess"))
            for row in valid
            if _numeric(((row.get("metrics") or {}).get(cost) or {}).get("daily_excess"))
        ]
        current_daily = (
            ((current.get("metrics") or {}).get(cost) or {}).get("daily_excess")
            if current and bool(current.get("counts_toward_forward_oos"))
            else None
        )
        cumulative = round(sum(daily_values), 10) if daily_values else None
        rolling = round(sum(daily_values[-60:]), 10) if len(daily_values) >= 60 else None
        output[cost] = {
            "daily_excess": round(float(current_daily), 10) if _numeric(current_daily) else None,
            "cumulative_excess": cumulative,
            "rolling_60d_excess": rolling,
            "rolling_60d_status": (
                "available" if rolling is not None else "insufficient_forward_history"
            ),
            "effective_forward_oos_sessions": len(valid),
        }
    return output


def _trailing_count(records: Sequence[Mapping[str, Any]], predicate) -> int:
    count = 0
    for record in reversed(records):
        if predicate(record):
            count += 1
        else:
            break
    return count


def evaluate_stop_conditions(
    records: Sequence[Mapping[str, Any]], current_record: Mapping[str, Any]
) -> dict[str, Any]:
    revisions = _latest_revision_records(records)
    current_date = str(current_record.get("date"))
    revisions = [row for row in revisions if str(row.get("date")) != current_date]
    revisions.append(dict(current_record))
    revisions.sort(key=lambda row: str(row.get("date")))
    formal = [
        row
        for row in revisions
        if date.fromisoformat(str(row["date"])) >= FORMAL_FORWARD_OOS_START
    ]
    rules = R608.frozen_stop_rules()
    metrics = ledger_excess_metrics(revisions, current_date=date.fromisoformat(current_date))
    effective_sessions = int(metrics[R608.PRIMARY_COST]["effective_forward_oos_sessions"])
    data_gap_streak = _trailing_count(formal, lambda row: str(row.get("status")) == "data_gap")
    benchmark_missing_streak = _trailing_count(
        formal,
        lambda row: (row.get("benchmark") or {}).get("symbol_exists") is False
        or (row.get("benchmark") or {}).get("daily_return") is None,
    )

    cumulative_checks = {}
    for cost in R608.COSTS:
        threshold = float(rules["cost_axes"][cost]["cumulative_excess_stop"])
        value = metrics[cost]["cumulative_excess"]
        cumulative_checks[cost] = {
            "value": value,
            "threshold": threshold,
            "triggered": value is not None and float(value) <= threshold,
        }

    rolling_checks = {}
    for cost in R608.COSTS:
        threshold = float(rules["rolling_60d"]["2x" if cost == "2x" else "3x"]["threshold"])
        consecutive = int(rules["rolling_60d"]["consecutive_days"])
        series = [
            float(((row.get("metrics") or {}).get(cost) or {}).get("rolling_60d_excess"))
            for row in formal
            if bool(row.get("counts_toward_forward_oos"))
            and _numeric(((row.get("metrics") or {}).get(cost) or {}).get("rolling_60d_excess"))
        ]
        trailing = series[-consecutive:] if len(series) >= consecutive else []
        rolling_checks[cost] = {
            "threshold": threshold,
            "consecutive_days": consecutive,
            "observed_days": len(trailing),
            "triggered": len(trailing) == consecutive and all(value <= threshold for value in trailing),
        }

    negative_blocks = int(rules["negative_60d_blocks"]["consecutive_blocks"])
    block_size = int(rules["negative_60d_blocks"]["block_sessions"])
    block_checks = {}
    for cost in R608.COSTS:
        values = [
            float(((row.get("metrics") or {}).get(cost) or {}).get("daily_excess"))
            for row in formal
            if bool(row.get("counts_toward_forward_oos"))
            and _numeric(((row.get("metrics") or {}).get(cost) or {}).get("daily_excess"))
        ]
        blocks = [
            sum(values[index : index + block_size])
            for index in range(0, len(values) - block_size + 1, block_size)
        ][-negative_blocks:]
        block_checks[cost] = {
            "observed_blocks": len(blocks),
            "required_blocks": negative_blocks,
            "block_sums": [round(value, 10) for value in blocks],
            "triggered": len(blocks) == negative_blocks and all(value < 0 for value in blocks),
        }

    data_gap_check = {
        "consecutive_sessions": data_gap_streak,
        "suspended_threshold": int(rules["data_gap"]["suspended_after_consecutive_sessions"]),
        "terminated_threshold": int(rules["data_gap"]["terminated_after_consecutive_sessions"]),
        "suspended": data_gap_streak >= int(rules["data_gap"]["suspended_after_consecutive_sessions"]),
        "triggered": data_gap_streak >= int(rules["data_gap"]["terminated_after_consecutive_sessions"]),
    }
    benchmark_check = {
        "consecutive_missing_sessions": benchmark_missing_streak,
        "terminate_threshold": int(rules["benchmark"]["terminate_after_consecutive_missing_sessions"]),
        "triggered": benchmark_missing_streak >= int(rules["benchmark"]["terminate_after_consecutive_missing_sessions"]),
    }
    final_test = {
        "effective_sessions": effective_sessions,
        "minimum_operational_sessions": int(rules["minimum_operational_sessions"]),
        "confirmatory_min_sessions": int(rules["confirmatory_min_sessions"]),
        "triggered": False,
        "status": "not_reached",
    }
    integrity_check = {"chain_break_terminal": True, "triggered": False}
    triggered = any(
        check["triggered"]
        for check in (
            *cumulative_checks.values(),
            *rolling_checks.values(),
            *block_checks.values(),
            data_gap_check,
            benchmark_check,
            final_test,
            integrity_check,
        )
    )
    if benchmark_check["triggered"]:
        state = "terminated_benchmark_invalid"
    elif data_gap_check["triggered"]:
        state = "terminated_data_invalid"
    elif data_gap_check["suspended"]:
        state = "suspended_data_gap"
    elif triggered:
        state = "terminated_stop_rule"
    elif str(current_record.get("status")) == "data_gap":
        state = "observing_data_gap"
    else:
        state = "observing"
    return {
        "rules": rules,
        "rules_sha256": _hash_json(rules),
        "state": state,
        "triggered": triggered,
        "trigger": None if not triggered else state,
        "consecutive_data_gap_sessions": data_gap_streak,
        "effective_forward_oos_sessions": effective_sessions,
        "reason": (
            "no frozen stop condition triggered"
            if not triggered
            else "a frozen stop condition triggered"
        ),
        "evaluations": {
            "cumulative_excess": {
                "costs": cumulative_checks,
                "triggered": any(row["triggered"] for row in cumulative_checks.values()),
            },
            "rolling_60d_excess": {
                "costs": rolling_checks,
                "triggered": any(row["triggered"] for row in rolling_checks.values()),
            },
            "negative_60d_blocks": {
                "costs": block_checks,
                "triggered": any(row["triggered"] for row in block_checks.values()),
            },
            "data_gap": data_gap_check,
            "benchmark_missing": benchmark_check,
            "final_test": final_test,
            "integrity_chain": integrity_check,
        },
    }


def _empty_portfolio(reason: str) -> dict[str, Any]:
    return {
        "accounting_basis": "shadow_daily_append",
        "nav": None,
        "daily_return": None,
        "cash": None,
        "positions": None,
        "exposure": None,
        "curve_date": None,
        "baseline_date": None,
        "evidence": None,
        "status": "not_computable",
        "reason": reason,
    }


def _empty_metrics(reason: str) -> dict[str, Any]:
    return {
        "daily_return": None,
        "daily_excess": None,
        "cumulative_excess": None,
        "rolling_60d_excess": None,
        "rolling_60d_status": "not_computable",
        "reason": reason,
    }


def _empty_data_gap_observation(
    *,
    observation_date: date,
    status: str,
    reasons: Sequence[str],
    requested_date: date | None = None,
) -> dict[str, Any]:
    rules = R608.frozen_stop_rules()
    reason_list = list(reasons)
    return {
        "schema_version": "r608.shadow.v1",
        "research_id": RESEARCH_ID,
        "date": observation_date.isoformat(),
        "signal_date": observation_date.isoformat(),
        "fill_date": None,
        "fill_date_status": "next_session_not_yet_available",
        "observation_basis": "daily_forward_append",
        "counts_toward_forward_oos": False,
        "status": status,
        "preregistration_sha256": None,
        "spec_sha256": None,
        "runner_sha256": None,
        "membership": {
            "observation_date": observation_date.isoformat(),
            "as_of": None,
            "fetched_at": None,
            "source": None,
            "count": 0,
            "members_sha256": None,
            "snapshot_path": None,
            "snapshot_sha256": None,
            "is_pit": False,
            "age_hours": None,
            "ttl_hours": 6,
        },
        "macro": {
            "dataset_id": "alt_hs300_v5_2026_12_06",
            "data_asof": None,
            "tree_sha256": None,
            "snapshot_path": None,
            "snapshot_sha256": None,
            "fields": {},
            "missing_fields": [],
            "stale_fields": [],
            "nonnull_field_ratio": 0.0,
            "pass": False,
            "reason": "not_computed",
        },
        "scores": {
            "path": None,
            "sha256": None,
            "rows": 0,
            "score_non_null": 0,
            "active_factor_mean": None,
        },
        "selection": {
            "target_count": 0,
            "targets": [],
            "blocked": [],
            "industry_snapshot_sha256": None,
            "industry_policy": "frozen_current_mapping_non_pit_proxy",
        },
        "execution_constraints": {
            "signal_date": observation_date.isoformat(),
            "matching": "open_t+1",
            "shadow_fills": [],
            "target_constraints": {},
            "status": "not_computable",
            "reason": "not_computed",
        },
        "portfolios": {
            cost: _empty_portfolio("not_computed") for cost in R608.COSTS
        },
        "benchmark": {
            "symbol": R608.SYMBOL,
            "date": observation_date.isoformat(),
            "close": None,
            "baseline_date": None,
            "baseline_close": None,
            "daily_return": None,
            "source": "kline_index_daily",
            "partition_path": None,
            "partition_sha256": None,
            "anchor_window_coverage": {},
            "symbol_exists": False,
            "status": "not_computable",
        },
        "metrics": {
            cost: _empty_metrics("not_computed") for cost in R608.COSTS
        },
        "data_integrity": {
            "status": status,
            "failed_checks": [],
            "checks": {},
            "reasons": reason_list,
            "factor_coverage_ratio": 0.0,
            "factor_rows": 0,
            "benchmark_coverage_anchor_window": {},
        },
        "stop": {
            "rules": rules,
            "rules_sha256": _hash_json(rules),
            "state": "observing_data_gap" if status == "data_gap" else "observing",
            "triggered": False,
            "trigger": None,
            "consecutive_data_gap_sessions": 0,
            "effective_forward_oos_sessions": 0,
            "reason": "not_evaluated",
            "evaluations": {},
        },
        "historical_anchor_parity": {
            "all_match": False,
            "row_count": 0,
            "matched_r578_windows": [],
            "matched_r602_windows": [],
        },
        "side_effects": {
            "paper_path_unchanged": True,
            "orders_generated": False,
            "paper_target_generated": False,
            "active_version": None,
            "production_enabled": False,
        },
        "known_limits": [
            "R610 is non_return_research infrastructure; it does not confirm forward excess return.",
        ],
        "created_at": _now(),
    }


def _has_path(value: Any, path: Sequence[str]) -> bool:
    current = value
    for key in path:
        if not isinstance(current, Mapping) or key not in current:
            return False
        current = current[key]
    return True


def observation_field_gate(record: Mapping[str, Any]) -> dict[str, Any]:
    required_paths = {
        "date": ("date",),
        "membership.members_sha256": ("membership", "members_sha256"),
        "macro.fields": ("macro", "fields"),
        "selection.targets": ("selection", "targets"),
        "execution_constraints": ("execution_constraints",),
        "portfolio.2x.nav": ("portfolios", "2x", "nav"),
        "portfolio.3x.nav": ("portfolios", "3x", "nav"),
        "benchmark.daily_return": ("benchmark", "daily_return"),
        "metrics.2x.daily_excess": ("metrics", "2x", "daily_excess"),
        "metrics.3x.daily_excess": ("metrics", "3x", "daily_excess"),
        "metrics.2x.cumulative_excess": ("metrics", "2x", "cumulative_excess"),
        "metrics.3x.cumulative_excess": ("metrics", "3x", "cumulative_excess"),
        "metrics.2x.rolling_60d_excess": ("metrics", "2x", "rolling_60d_excess"),
        "metrics.3x.rolling_60d_excess": ("metrics", "3x", "rolling_60d_excess"),
        "data_integrity.checks": ("data_integrity", "checks"),
        "stop.rules": ("stop", "rules"),
    }
    missing = [name for name, path in required_paths.items() if not _has_path(record, path)]
    return {"pass": not missing, "missing": missing}


def _evaluate_integrity(checks: Mapping[str, bool]) -> dict[str, Any]:
    hard_checks = (*R608.HARD_DAILY_CHECKS, *R610_EXTRA_HARD_CHECKS)
    failed = [name for name in hard_checks if not bool(checks.get(name))]
    return {
        "status": "ok" if not failed else "data_gap",
        "failed_checks": failed,
        "checks": dict(checks),
    }


def _membership_snapshot(root: Path, observation_date: date) -> dict[str, Any]:
    root = Path(root)
    path = root / CURRENT_MEMBERS.relative_to(ROOT)
    if not path.is_file():
        raise FileNotFoundError(path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    members = payload.get("members") or []
    count = int(payload.get("count") or len(members))
    if count != len(members):
        raise ValueError("current_members count does not match members length")
    members_hash = _hash_json(members)
    fetched_at = datetime.fromisoformat(str(payload.get("fetched_at")).replace("Z", "+00:00"))
    now = datetime.now().astimezone()
    age_hours = (now - fetched_at.astimezone()).total_seconds() / 3600.0
    as_of = str(payload.get("as_of"))
    source = str(payload.get("source"))
    snapshot = {
        "schema_version": "r610.membership.v1",
        "observation_date": str(observation_date),
        "as_of": as_of,
        "fetched_at": str(payload.get("fetched_at")),
        "source": source,
        "count": count,
        "members_sha256": members_hash,
        "source_file": str(path.relative_to(root)),
        "source_file_sha256": sha256(path),
        "age_hours": round(age_hours, 4),
        "ttl_hours": 6,
        "is_pit": as_of == str(observation_date) and age_hours <= 6,
        "members": members,
    }
    snapshot_path = SNAPSHOT_DIR / "membership" / f"{observation_date.isoformat()}.json"
    snapshot_sha = _write_immutable_or_same(root / snapshot_path.relative_to(ROOT), snapshot)
    return {
        "observation_date": str(observation_date),
        "as_of": as_of,
        "fetched_at": str(payload.get("fetched_at")),
        "source": source,
        "count": count,
        "members_sha256": members_hash,
        "snapshot_path": snapshot_path.relative_to(ROOT).as_posix(),
        "snapshot_sha256": snapshot_sha,
        "is_pit": snapshot["is_pit"],
        "age_hours": snapshot["age_hours"],
        "ttl_hours": 6,
        "members": members,
    }


def _macro_snapshot(
    root: Path,
    frame: pl.DataFrame,
    observation_date: date,
    v5_metadata: Mapping[str, Any],
) -> dict[str, Any]:
    audit = R608.audit_macro_fields(
        frame,
        observation_date=observation_date,
        fields=R608.MACRO_FIELDS,
        max_age_days=R608.MACRO_MAX_AGE_DAYS,
    )
    partition = (
        Path(root)
        / R608.V5_TIMESERIES.relative_to(ROOT)
        / f"date={observation_date.isoformat()}"
        / "part.parquet"
    )
    partition_sha = sha256(partition) if partition.is_file() else None
    dataset_stale = observation_date > date.fromisoformat(str(v5_metadata["last_date"]))
    fields: dict[str, Any] = {}
    observed_at = _now()
    for field in R608.MACRO_FIELDS:
        item = dict(audit["fields"][field])
        if dataset_stale:
            item["current_missing"] = True
            item["stale"] = True
        item.update(
            {
                "observed_at": observed_at,
                "source_sha256": partition_sha or v5_metadata["tree_sha256"],
                "availability_basis": "partition_derived_reconstruction_proxy_not_strict_pit",
                "known_v5_stale": field in R608.KNOWN_V5_STALE_FIELDS,
            }
        )
        fields[field] = item
    stale_fields = sorted(set(audit["stale_fields"]) | (set(R608.MACRO_FIELDS) if dataset_stale else set()))
    missing_fields = sorted(set(audit["missing_fields"]) | (set(R608.MACRO_FIELDS) if dataset_stale else set()))
    snapshot = {
        "schema_version": "r610.macro.v1",
        "observation_date": str(observation_date),
        "dataset_id": "alt_hs300_v5_2026_12_06",
        "data_asof": v5_metadata.get("last_date"),
        "tree_sha256": v5_metadata["tree_sha256"],
        "verification_sha256": v5_metadata["verification_sha256"],
        "observation_partition_sha256": partition_sha,
        "fields": fields,
        "missing_fields": missing_fields,
        "stale_fields": stale_fields,
        "nonnull_field_ratio": audit["nonnull_field_ratio"],
        "max_age_days": R608.MACRO_MAX_AGE_DAYS,
        "pass": not missing_fields and not stale_fields,
        "dataset_stale": dataset_stale,
        "known_limitations": [
            "Provider collection/publication timestamps are not recorded; availability is inferred from dataset partitions.",
            "AH premium remained blocked after 2026-10-16 and must fail closed.",
            "The v5 macro dataset is static through 2026-12-02; later dates are stale, not forward-filled.",
        ],
    }
    snapshot_path = SNAPSHOT_DIR / "macro" / f"{observation_date.isoformat()}.json"
    snapshot_sha = _write_immutable_or_same(Path(root) / snapshot_path.relative_to(ROOT), snapshot)
    return {
        **snapshot,
        "snapshot_path": snapshot_path.relative_to(ROOT).as_posix(),
        "snapshot_sha256": snapshot_sha,
    }


def _score_snapshot(
    root: Path, panel: pl.DataFrame, observation_date: date
) -> tuple[pl.DataFrame, dict[str, Any]]:
    base = panel.filter(pl.col("date") == observation_date)
    if base.is_empty():
        scores = pl.DataFrame(
            schema={
                "symbol": pl.String,
                "score": pl.Float64,
                "core_score": pl.Float64,
                "active_factor_count": pl.Int64,
                "rank": pl.Int64,
            }
        )
    else:
        scores = (
            base.select("symbol", "score", "core_score", "active_factor_count")
            .with_columns(
                pl.col("score").fill_nan(None),
                pl.col("core_score").fill_nan(None),
            )
            .sort(["score", "symbol"], descending=[True, False], nulls_last=True)
            .with_columns(
                pl.int_range(1, pl.len() + 1, dtype=pl.Int64).alias("rank")
            )
        )
    path = SNAPSHOT_DIR / "scores" / f"{observation_date.isoformat()}.parquet"
    digest = _write_parquet_immutable_or_same(Path(root) / path.relative_to(ROOT), scores)
    return scores, {
        "path": path.relative_to(ROOT).as_posix(),
        "sha256": digest,
        "rows": int(scores.height),
        "score_non_null": int(scores["score"].drop_nulls().len()) if scores.height else 0,
        "active_factor_mean": (
            round(float(scores["active_factor_count"].drop_nulls().mean()), 6)
            if scores.height and scores["active_factor_count"].drop_nulls().len()
            else None
        ),
    }


def _anchor_parity() -> dict[str, Any]:
    if not R608_RESULT.is_file():
        return {
            "all_match": False,
            "row_count": 0,
            "matched_r578_windows": [],
            "matched_r602_windows": [],
        }
    payload = json.loads(R608_RESULT.read_text(encoding="utf-8"))
    parity = (payload.get("metrics") or {}).get("historical_anchor_parity") or {}
    return {
        "all_match": bool(parity.get("all_match")),
        "row_count": int(parity.get("row_count") or 0),
        "matched_r578_windows": list(parity.get("matched_r578_windows") or []),
        "matched_r602_windows": list(parity.get("matched_r602_windows") or []),
    }


def _frozen_extended_panel() -> dict[str, Any]:
    if not FROZEN_MEMBERSHIP.is_file() or not FROZEN_MEMBERSHIP.with_name(
        FROZEN_MEMBERSHIP.name + ".sha256"
    ).is_file():
        raise FileNotFoundError(
            "frozen 2026-12-04 membership input is missing; run freeze before run"
        )
    R608.verify_sidecar(FROZEN_MEMBERSHIP)
    frozen = json.loads(FROZEN_MEMBERSHIP.read_text(encoding="utf-8"))
    if frozen.get("as_of") != "2026-12-04" or int(frozen.get("count") or 0) != 300:
        raise RuntimeError("frozen membership input is not the R608 2026-12-04 proxy")
    r588 = R608._load_script_module("research_r588_r577a_window_extension_retest")
    previous = r588.CURRENT_MEMBERS
    r588.CURRENT_MEMBERS = FROZEN_MEMBERSHIP
    try:
        return R608.build_v5_extended_panel(ROOT)
    finally:
        r588.CURRENT_MEMBERS = previous


def _benchmark_snapshot(root: Path, observation_date: date) -> dict[str, Any]:
    sessions = R608._daily_sessions(Path(root), R608.R578_RECENT_START, observation_date)
    series = R608._benchmark_series(Path(root), R608.R578_RECENT_START, observation_date)
    coverage = R608._benchmark_coverage(Path(root), sessions, series)
    partition = (
        Path(root)
        / INDEX_DAILY.relative_to(ROOT)
        / f"date={observation_date.isoformat()}"
        / "part.parquet"
    )
    baseline = sessions[-2] if len(sessions) >= 2 and sessions[-1] == observation_date else None
    daily_return = None
    if baseline is not None and baseline in series and observation_date in series:
        daily_return = series[observation_date] / series[baseline] - 1.0
    return {
        "symbol": R608.SYMBOL,
        "date": observation_date.isoformat(),
        "close": round(series[observation_date], 6) if observation_date in series else None,
        "baseline_date": baseline.isoformat() if baseline else None,
        "baseline_close": round(series[baseline], 6) if baseline in series else None,
        "daily_return": round(daily_return, 10) if daily_return is not None else None,
        "source": "kline_index_daily",
        "partition_path": partition.relative_to(root).as_posix(),
        "partition_sha256": sha256(partition) if partition.is_file() else None,
        "anchor_window_coverage": coverage,
        "symbol_exists": observation_date in series,
        "status": "ok" if daily_return is not None else "data_gap",
    }


def _build_observation(
    *,
    prereg: Mapping[str, Any],
    prereg_hash: str,
    spec_hash: str,
    observation_date: date,
    requested_date: date,
    sync_evidence: Mapping[str, Any],
    paper_before: Mapping[str, Any],
    existing_records: Sequence[Mapping[str, Any]],
    extended: Mapping[str, Any],
    sync_required: bool,
) -> dict[str, Any]:
    reasons: list[str] = []
    record = _empty_data_gap_observation(
        observation_date=observation_date,
        status="data_gap",
        reasons=reasons,
        requested_date=requested_date,
    )
    record["preregistration_sha256"] = prereg_hash
    record["spec_sha256"] = spec_hash
    record["runner_sha256"] = sha256(Path(__file__).resolve())
    record["observation_basis"] = (
        "daily_forward_append"
        if observation_date >= FORMAL_FORWARD_OOS_START
        else "historical_anchor_backfill"
    )

    membership = None
    try:
        membership = _membership_snapshot(ROOT, observation_date)
        record["membership"] = {
            key: membership[key]
            for key in (
                "observation_date",
                "as_of",
                "fetched_at",
                "source",
                "count",
                "members_sha256",
                "snapshot_path",
                "snapshot_sha256",
                "is_pit",
                "age_hours",
                "ttl_hours",
            )
        }
    except Exception as exc:  # noqa: BLE001
        reasons.append(f"membership snapshot failed: {exc}")

    v5_metadata: dict[str, Any] | None = None
    macro: dict[str, Any] | None = None
    try:
        v5_metadata = R608._load_v5_metadata()
        macro = _macro_snapshot(ROOT, extended["macro"], observation_date, v5_metadata)
        record["macro"] = {
            key: macro[key]
            for key in (
                "dataset_id",
                "data_asof",
                "tree_sha256",
                "snapshot_path",
                "snapshot_sha256",
                "fields",
                "missing_fields",
                "stale_fields",
                "nonnull_field_ratio",
                "pass",
                "dataset_stale",
            )
        }
    except Exception as exc:  # noqa: BLE001
        reasons.append(f"macro snapshot failed: {exc}")

    panel = extended["panels"]["v5_null_as_zero"]
    scores, score_meta = _score_snapshot(ROOT, panel, observation_date)
    record["scores"] = score_meta
    runtime: dict[str, Any] | None = None
    selection: list[dict[str, Any]] = []
    blocked: list[dict[str, Any]] = []
    if scores.height and scores["score"].drop_nulls().len():
        r542 = R608._load_script_module("research_r542_recent_failure_attribution")
        runtime = r542.load_runtime(ROOT)
        selection, blocked = R608.select_industry_capped_targets(scores, runtime["industries"])
    record["selection"] = {
        "target_count": len(selection),
        "targets": selection,
        "blocked": blocked,
        "industry_snapshot_sha256": (
            _hash_json(dict(sorted(runtime["industries"].items()))) if runtime else None
        ),
        "industry_policy": "frozen_current_mapping_non_pit_proxy",
    }

    benchmark = _benchmark_snapshot(ROOT, observation_date)
    record["benchmark"] = benchmark

    reason = "factor/score panel does not cover the observation date"
    constraints = {
        "signal_date": observation_date.isoformat(),
        "matching": "open_t+1",
        "shadow_fills": [],
        "target_constraints": {},
        "status": "not_computable",
        "reason": reason,
    }
    portfolios = {cost: _empty_portfolio(reason) for cost in R608.COSTS}
    metrics = {cost: _empty_metrics(reason) for cost in R608.COSTS}
    portfolio_computable = False
    if selection and runtime is not None and benchmark["daily_return"] is not None:
        try:
            service = runtime["p5"].portfolio._service()
            recent = R608._run_window_set(
                runtime,
                service,
                panel,
                "daily_append",
                R608.R578_RECENT_START,
                observation_date,
            )
            symbols = [row["symbol"] for row in selection]
            constraints = {
                "signal_date": observation_date.isoformat(),
                "matching": "open_t+1",
                "shadow_fills": [],
                "target_constraints": R608._execution_constraints(
                    recent["prepared"], observation_date, symbols
                ),
                "status": "computed",
            }
            for cost, run in recent["runs"].items():
                portfolios[cost], metrics[cost] = R608._portfolio_observation(
                    run,
                    date.fromisoformat(str(benchmark["baseline_date"])),
                    observation_date,
                    float(benchmark["daily_return"]),
                )
            portfolio_computable = True
        except Exception as exc:  # noqa: BLE001
            reason = f"shadow portfolio replay failed: {exc}"
            portfolios = {cost: _empty_portfolio(reason) for cost in R608.COSTS}
            metrics = {cost: _empty_metrics(reason) for cost in R608.COSTS}
            constraints = {
                **constraints,
                "status": "not_computable",
                "reason": reason,
            }
    record["execution_constraints"] = constraints
    record["portfolios"] = portfolios

    observation_rows = panel.filter(pl.col("date") == observation_date)
    score_non_null = (
        int(observation_rows["score"].fill_nan(None).drop_nulls().len())
        if observation_rows.height
        else 0
    )
    factor_coverage_ratio = score_non_null / max(int(observation_rows.height), 1)
    latest_enriched = _latest_partition_date(ROOT, KLINE_ENRICHED)
    benchmark_partition = ROOT / INDEX_DAILY.relative_to(ROOT) / f"date={observation_date.isoformat()}" / "part.parquet"
    checks = {
        "daily_panel_date_matches": latest_enriched == observation_date,
        "benchmark_partition_exists": benchmark_partition.is_file(),
        "benchmark_symbol_exists": bool(benchmark["symbol_exists"]),
        "membership_count_300": bool(membership and int(membership["count"]) == 300),
        "membership_is_pit": bool(membership and membership["is_pit"]),
        "macro_all_fresh": bool(macro and macro["pass"]),
        "factor_coverage_at_least_90pct": (
            observation_rows.height >= R608.MIN_CROSS_SECTION
            and factor_coverage_ratio >= R608.MIN_FACTOR_COVERAGE
        ),
        "v5_tree_hash_matches": bool(
            v5_metadata and v5_metadata.get("tree_sha256") == EXPECTED_V5_TREE_SHA256
        ),
        "requested_date_available": observation_date == requested_date,
        "sync_completed": (
            str(sync_evidence.get("status")) in {"completed", "not_required"}
            if sync_required
            else str(sync_evidence.get("status")) == "not_required"
        ),
        "shadow_portfolio_computable": portfolio_computable,
    }
    integrity = _evaluate_integrity(checks)
    integrity["factor_coverage_ratio"] = round(factor_coverage_ratio, 8)
    integrity["factor_rows"] = int(observation_rows.height)
    integrity["benchmark_coverage_anchor_window"] = benchmark["anchor_window_coverage"]
    integrity["reasons"] = list(reasons)
    if not checks["membership_is_pit"]:
        integrity["reasons"].append(
            f"membership as_of={record['membership']['as_of']} does not provide a PIT snapshot for {observation_date}"
        )
    if not checks["macro_all_fresh"]:
        integrity["reasons"].append(
            "macro fail-closed: "
            f"missing={record['macro']['missing_fields']}, stale={record['macro']['stale_fields']}"
        )
    if not checks["factor_coverage_at_least_90pct"]:
        integrity["reasons"].append(
            f"factor coverage {factor_coverage_ratio:.4f} below {R608.MIN_FACTOR_COVERAGE:.2f}"
        )
    if not checks["benchmark_partition_exists"] or not checks["benchmark_symbol_exists"]:
        integrity["reasons"].append("official 000300.SH benchmark missing on observation date")
    if not checks["requested_date_available"]:
        integrity["reasons"].append(str(sync_evidence.get("fallback_reason") or "requested date unavailable"))
    if not checks["sync_completed"]:
        integrity["reasons"].append(f"standard sync pipeline status={sync_evidence.get('status')}")
    if not checks["shadow_portfolio_computable"]:
        integrity["reasons"].append("shadow portfolio is not computable from the available frozen factor panel")
    record["data_integrity"] = integrity
    record["status"] = integrity["status"]
    record["counts_toward_forward_oos"] = counts_toward_forward_oos(
        observation_date, integrity["status"]
    )

    provisional = {**record, "metrics": metrics}
    records_for_eval = _latest_revision_records([*existing_records, provisional])
    ledger_metrics = ledger_excess_metrics(
        records_for_eval, current_date=observation_date
    )
    for cost in R608.COSTS:
        record["metrics"][cost] = {
            **metrics[cost],
            "daily_excess": ledger_metrics[cost]["daily_excess"],
            "cumulative_excess": ledger_metrics[cost]["cumulative_excess"],
            "rolling_60d_excess": ledger_metrics[cost]["rolling_60d_excess"],
            "rolling_60d_status": ledger_metrics[cost]["rolling_60d_status"],
            "effective_forward_oos_sessions": ledger_metrics[cost]["effective_forward_oos_sessions"],
        }
    record["stop"] = evaluate_stop_conditions(records_for_eval, record)
    record["historical_anchor_parity"] = _anchor_parity()

    paper_after = R608._paper_fingerprint()
    if dict(paper_before) != dict(paper_after):
        raise RuntimeError("R610 detected a data/paper side effect")
    record["side_effects"] = {
        "paper_path_unchanged": True,
        "orders_generated": False,
        "paper_target_generated": False,
        "active_version": None,
        "production_enabled": False,
    }
    record["known_limits"] = [
        "R610 is non_return_research infrastructure, not an independent return confirmation.",
        "v5 macro is static through 2026-12-02; later observation dates are stale and fail closed.",
        "AH premium remains stale/missing after the R609 fail-closed repair attempt.",
        "The v5 factor panel is frozen through 2026-12-02; later dates cannot produce a complete shadow portfolio.",
        "Membership PIT depends on the current official snapshot and its fetched_at/as_of metadata.",
        "Industry classification remains a frozen current mapping, not a PIT industry vintage.",
        "No orders, paper target, active version or production configuration are produced.",
    ]
    record["created_at"] = _now()
    return record


def _source_snapshot(root: Path) -> dict[str, Any]:
    return {
        "kline_daily": str(_latest_partition_date(root, KLINE_DAILY) or ""),
        "kline_daily_enriched": str(_latest_partition_date(root, KLINE_ENRICHED) or ""),
        "kline_index_daily": str(_latest_partition_date(root, INDEX_DAILY) or ""),
        "kline_index_enriched": str(_latest_partition_date(root, INDEX_ENRICHED) or ""),
        "current_members_as_of": (
            json.loads((Path(root) / CURRENT_MEMBERS.relative_to(ROOT)).read_text(encoding="utf-8")).get("as_of")
            if (Path(root) / CURRENT_MEMBERS.relative_to(ROOT)).is_file()
            else None
        ),
    }


def _sync_observation_data(requested_date: date) -> dict[str, Any]:
    """Run the standard daily-pipeline data steps needed by one observation.

    This deliberately does not call daily_pipeline.run_now(): that function also
    settles paper accounts, which R610 must never touch.
    """
    evidence: dict[str, Any] = {
        "requested_date": str(requested_date),
        "status": "failed",
        "errors": [],
        "steps": {},
        "before": _source_snapshot(ROOT),
        "after": {},
    }
    try:
        from app.data_providers import custom as custom_sources
        from app.hs300.current import default_cache_path, load_current_members
        from app.indicators.pipeline import run_pipeline
        from app.jobs import daily_pipeline
        from app.market_time import cn_today
        from app.services import index_sync, instrument_sync, kline_sync
        from app.services.trading_day import trading_days_between
        from app.tickflow.policy import detect_capabilities
        from app.tickflow.repository import DataStore, KlineRepository

        if requested_date > cn_today():
            raise RuntimeError(f"requested date {requested_date} is in the future")
        calendar = trading_days_between(requested_date, requested_date)
        if calendar is not None and requested_date not in calendar:
            raise RuntimeError(f"requested date {requested_date} is not a confirmed trading day")

        custom_sources.load_all(include_plugins=True)
        capset = detect_capabilities(force=False)
        store = DataStore()
        repo = KlineRepository(store)
        try:
            def run_step(name: str, fn):
                try:
                    value = fn()
                    evidence["steps"][name] = {"status": "completed", "result": value}
                    return value
                except Exception as exc:  # noqa: BLE001
                    evidence["steps"][name] = {"status": "failed", "error": str(exc)}
                    evidence["errors"].append(f"{name}: {exc}")
                    return None

            run_step(
                "sync_instruments",
                lambda: instrument_sync.sync_instruments(repo.store.data_dir),
            )
            universe = daily_pipeline._resolve_universe(capset, repo)
            evidence["universe_size"] = len(universe)
            latest_daily = _latest_partition_date(ROOT, KLINE_DAILY)
            start_date = latest_daily or (requested_date - timedelta(days=30))
            failed_symbols: list[str] = []

            def daily_step():
                return kline_sync.sync_and_persist_daily_batch(
                    universe,
                    repo,
                    capset,
                    start_date=datetime.combine(start_date, time.min),
                    end_date=datetime.combine(requested_date, time.min),
                    failed_out=failed_symbols,
                )

            written_daily = run_step("sync_kline_daily", daily_step)
            if failed_symbols:
                evidence["errors"].append(
                    f"sync_kline_daily partial failures: {len(failed_symbols)} symbols"
                )
            affected: list[str] = []
            if universe:
                def adj_step():
                    nonlocal affected
                    written, affected = kline_sync.sync_adj_factor(
                        universe,
                        repo,
                        capset,
                        start_time=datetime.combine(start_date, time.min),
                        end_time=datetime.now(),
                    )
                    return written

                run_step("sync_adj_factor", adj_step)

            def enriched_step():
                daily_dir = repo.store.data_dir / "kline_daily"
                enriched_dir = repo.store.data_dir / "kline_daily_enriched"
                pruned = sorted(
                    set(daily_pipeline._prune_partial_enriched_partitions(daily_dir, enriched_dir))
                    | set(daily_pipeline._prune_stale_price_partitions(daily_dir, enriched_dir))
                )
                written = run_pipeline(
                    new_dates_only=True,
                    symbols=affected or None,
                )
                return {"written": int(written), "pruned_dates": pruned}

            if written_daily is not None:
                run_step("compute_enriched", enriched_step)

            def index_step():
                index_count = index_sync.sync_index_instruments(
                    repo, pull_index=True, pull_etf=False
                )
                index_start = _latest_partition_date(ROOT, INDEX_ENRICHED) or (
                    requested_date - timedelta(days=30)
                )
                written_index = index_sync.sync_and_persist_index_daily(
                    repo,
                    capset,
                    start_date=datetime.combine(index_start, time.min),
                    end_date=datetime.combine(requested_date, time.min),
                )
                repo.refresh_index_views()
                return {"index_instruments": index_count, "written_rows": int(written_index)}

            run_step("sync_index_daily", index_step)

            def membership_step():
                result = load_current_members(
                    refresh=True,
                    cache_path=default_cache_path(),
                    background_refresh=False,
                )
                return {
                    "as_of": result.as_of,
                    "source": result.source,
                    "fetched_at": result.fetched_at,
                    "count": len(result.members),
                }

            run_step("sync_hs300_current", membership_step)
        finally:
            repo.store.close()
    except Exception as exc:  # noqa: BLE001
        evidence["errors"].append(f"sync setup: {exc}")

    evidence["after"] = _source_snapshot(ROOT)
    latest = _latest_partition_date(ROOT, KLINE_ENRICHED)
    requested_available = latest is not None and latest >= requested_date
    required_steps = {
        "sync_kline_daily",
        "compute_enriched",
        "sync_index_daily",
        "sync_hs300_current",
    }
    completed_steps = {
        name
        for name, row in evidence["steps"].items()
        if row.get("status") == "completed"
    }
    if requested_available and required_steps <= completed_steps and not evidence["errors"]:
        evidence["status"] = "completed"
    elif requested_available:
        evidence["status"] = "partial"
    else:
        evidence["status"] = "failed"
    evidence["requested_date_available"] = requested_available
    evidence["completed_at"] = _now()
    return evidence


def _stable_input_hashes() -> dict[str, str]:
    stop_rules = R608.frozen_stop_rules()
    return {
        "r608_result": sha256(R608_RESULT),
        "r608_preregistration": sha256(R608_PREREG),
        "r608_runner": sha256(R608_RUNNER),
        "r608_spec": sha256(R608_SPEC),
        "v5_timeseries": R608._tree_hash_manifest(R608.V5_TIMESERIES),
        "stop_rules": _hash_json(stop_rules),
        "frozen_membership_2026_12_04": sha256(FROZEN_MEMBERSHIP),
    }


def _ensure_frozen_membership() -> Path:
    if FROZEN_MEMBERSHIP.exists() or FROZEN_MEMBERSHIP.with_name(
        FROZEN_MEMBERSHIP.name + ".sha256"
    ).exists():
        R608.verify_sidecar(FROZEN_MEMBERSHIP)
        payload = json.loads(FROZEN_MEMBERSHIP.read_text(encoding="utf-8"))
        if payload.get("as_of") != "2026-12-04" or int(payload.get("count") or 0) != 300:
            raise RuntimeError("frozen membership input does not match 2026-12-04 R608 proxy")
        return FROZEN_MEMBERSHIP
    payload = json.loads(CURRENT_MEMBERS.read_text(encoding="utf-8"))
    if payload.get("as_of") != "2026-12-04" or int(payload.get("count") or 0) != 300:
        raise RuntimeError(
            "current_members.json must be the frozen 2026-12-04 R608 proxy before R610 freeze"
        )
    _write_immutable(FROZEN_MEMBERSHIP, payload)
    return FROZEN_MEMBERSHIP


def _standard_validation_receipt() -> dict[str, Any]:
    receipt = build_standard_validation_receipt(
        {
            "status": "not_applicable",
            "reason": "Non-return daily shadow observation infrastructure; no GBM return claim.",
        },
        {
            "status": "not_applicable",
            "reason": "R578 rules, pairs, v5 data and cost axes are frozen; no parameter search.",
        },
        artifacts=[],
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"R610 standard validation receipt failed: {checked['errors']}")
    return receipt


def freeze_preregistration() -> Path:
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        verify_preregistration()
        return PREREG
    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R610 result exists before preregistration")
    for path in (R608_RESULT, R608_PREREG, R608_SPEC):
        R608.verify_sidecar(path)
    expected = {
        R608_RESULT: EXPECTED_R608_RESULT_SHA256,
        R608_PREREG: EXPECTED_R608_PREREG_SHA256,
        R608_RUNNER: EXPECTED_R608_RUNNER_SHA256,
        R608_SPEC: EXPECTED_R608_SPEC_SHA256,
    }
    for path, digest in expected.items():
        if sha256(path) != digest:
            raise RuntimeError(f"R608 frozen source changed: {path}")
    if R608._tree_hash_manifest(R608.V5_TIMESERIES) != EXPECTED_V5_TREE_SHA256:
        raise RuntimeError("R608 v5 tree hash changed")
    if _hash_json(R608.frozen_stop_rules()) != EXPECTED_R608_STOP_RULES_SHA256:
        raise RuntimeError("R608 stop rules changed")
    _ensure_frozen_membership()
    input_hashes = _stable_input_hashes()
    ledger = R608.verify_shadow_ledger(ROOT)
    standard_validation = {
        "schema_version": 1,
        "suite_version": "v1",
        "gbm": {
            "required": False,
            "status": "not_applicable",
            "reason": "Non-return daily shadow observation infrastructure; no claimed strategy return path.",
        },
        "parameter_mc": {
            "required": False,
            "status": "not_applicable",
            "reason": "R578/R577A/v5 parameters, pairs, thresholds and cost axes are frozen.",
        },
    }
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": (
            "Can the frozen R608 shadow ledger be extended daily with standard data sync, "
            "PIT/macro/factor freshness checks and append-only evidence without producing orders?"
        ),
        "hypothesis": (
            "A generic daily append runner can add deterministic, hash-chained observation records "
            "while preserving R608 source hashes and failing closed on stale or missing data."
        ),
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "data_source": "project_local_r608_v5_daily_pipeline",
        "input_hashes": input_hashes,
        "parameters": {
            "classification": "daily_shadow_append_infrastructure",
            "source_research_id": "R608",
            "source_research_version": "v3",
            "r608_result_sha256": EXPECTED_R608_RESULT_SHA256,
            "r608_preregistration_sha256": EXPECTED_R608_PREREG_SHA256,
            "r608_runner_sha256": EXPECTED_R608_RUNNER_SHA256,
            "r608_spec_sha256": EXPECTED_R608_SPEC_SHA256,
            "v5_tree_sha256": EXPECTED_V5_TREE_SHA256,
            "stop_rules_sha256": EXPECTED_R608_STOP_RULES_SHA256,
            "stop_rules": R608.frozen_stop_rules(),
            "standard_validation": standard_validation,
            "observation_policy": {
                "default_date": "latest_local_kline_daily_enriched",
                "sync_when_requested_date_after_local_latest": True,
                "sync_steps": [
                    "instrument_sync",
                    "kline_sync.sync_and_persist_daily_batch",
                    "kline_sync.sync_adj_factor",
                    "run_pipeline",
                    "index_sync.sync_index_instruments",
                    "index_sync.sync_and_persist_index_daily",
                    "hs300.current.load_current_members",
                ],
                "macro_policy": "v5_static_through_2026-12-02_stale_after_fail_closed",
                "membership_policy": "official_current_snapshot_with_as_of_and_fetched_at",
                "factor_policy": "v5_frozen_no_forward_fill",
                "formal_forward_oos_start": str(FORMAL_FORWARD_OOS_START),
                "counts_toward_forward_oos": "date_ge_start_and_all_hard_integrity_checks_pass",
                "ledger": R608.SHADOW_LEDGER_RELATIVE,
                "ledger_append_only": True,
                "paper_path_forbidden": True,
            },
            "ledger_start": {
                "record_count": ledger["record_count"],
                "last_record_hash": ledger["last_record_hash"],
                "ledger_sha256": ledger["ledger_sha256"],
            },
            "output_policy": {
                "active_version": None,
                "orders_generated": False,
                "paper_target_generated": False,
                "production_enabled": False,
            },
        },
        "sample": {
            "formal_forward_oos_start": str(FORMAL_FORWARD_OOS_START),
            "v5_static_end": str(V5_STATIC_END),
            "default_observation_date": "latest_local_kline_daily_enriched",
        },
        "execution": {
            "matching": "open_t+1",
            "cost_multiplier": 2,
            "cost_stress_multiplier": 3,
            "cost_warning_multiplier": 5,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "gates": {
            "infrastructure_only": True,
            "ledger_hash_chain_valid": True,
            "record_fields_complete": True,
            "paper_path_unchanged": True,
            "sync_uses_standard_pipeline": True,
            "stop_conditions_frozen": True,
        },
        "falsification_checks": [
            "R608 v3 result/preregistration/runner/spec hashes remain frozen",
            "v5 tree hash remains 0b5132275f3ce72cb5ffb1da3e2863c46b0a9b6e1c7dec0b8daecf85157c3952",
            "the R608 ledger hash chain remains valid after each append",
            "a requested date newer than local kline triggers the standard sync pipeline",
            "sync failure falls back to the latest local session and records data_gap",
            "v5 macro after 2026-12-02 is stale, never forward-filled or null-as-zero repaired",
            "paper paths, orders, paper targets, active_version and production remain untouched",
        ],
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
        "created_at": _now(),
    }
    ResearchPreregistration.model_validate(payload)
    _write_immutable(PREREG, payload)
    return PREREG


def _load_preregistration() -> tuple[dict[str, Any], str]:
    prereg_hash = R608.verify_sidecar(PREREG)
    payload = json.loads(PREREG.read_text(encoding="utf-8"))
    model = ResearchPreregistration.model_validate(payload)
    if model.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R610 runner hash no longer matches preregistration")
    current = _stable_input_hashes()
    for name, digest in payload.get("input_hashes", {}).items():
        if current.get(name) != digest:
            raise RuntimeError(f"R610 preregistration input hash mismatch: {name}")
    if payload["parameters"]["stop_rules"] != R608.frozen_stop_rules():
        raise RuntimeError("R610 stop rules changed")
    if payload["parameters"]["stop_rules_sha256"] != EXPECTED_R608_STOP_RULES_SHA256:
        raise RuntimeError("R610 stop rules hash is not the frozen R608 hash")
    return payload, prereg_hash


def verify_preregistration() -> dict[str, Any]:
    payload, prereg_hash = _load_preregistration()
    return {
        "research_id": payload["research_id"],
        "research_type": payload["research_type"],
        "preregistration_sha256": prereg_hash,
        "runner_sha256": payload["runner_sha256"],
        "r608_result_sha256": payload["parameters"]["r608_result_sha256"],
        "r608_preregistration_sha256": payload["parameters"]["r608_preregistration_sha256"],
        "r608_runner_sha256": payload["parameters"]["r608_runner_sha256"],
        "r608_spec_sha256": payload["parameters"]["r608_spec_sha256"],
        "v5_tree_sha256": payload["parameters"]["v5_tree_sha256"],
        "stop_rules_sha256": payload["parameters"]["stop_rules_sha256"],
    }


def _sync_attachment(sync_evidence: Mapping[str, Any]) -> bytes:
    return (_canonical_text(sync_evidence) + "\n").encode("utf-8")


def _result_markdown(payload: Mapping[str, Any]) -> str:
    observation = payload["metrics"]["observation"]
    sync = payload["metrics"]["sync"]
    stop = payload["metrics"]["stop_conditions"]
    lines = [
        "# R610 R608 影子账本每日追加基础设施",
        "",
        "## 结论",
        "",
        "- 合同结论：`watch_only`。R610 只验证每日追加、标准同步与 fail-closed 记录链，不是收益确认。",
        "- 未生成订单、纸面目标、active version 或生产配置。",
        "",
        "## 冻结绑定",
        "",
        f"- R608 v3 result：`{payload['metrics']['freeze']['r608_result_sha256']}`",
        f"- R608 v3 preregistration：`{payload['metrics']['freeze']['r608_preregistration_sha256']}`",
        f"- R608 runner：`{payload['metrics']['freeze']['r608_runner_sha256']}`",
        f"- R608 frozen spec：`{payload['metrics']['freeze']['r608_spec_sha256']}`",
        f"- v5 tree：`{payload['metrics']['freeze']['v5_tree_sha256']}`",
        f"- stop rules：`{payload['metrics']['freeze']['stop_rules_sha256']}`",
        f"- R610 preregistration：`{payload['preregistration_sha256']}`",
        "",
        "## 标准同步",
        "",
        f"- 请求观察日：`{sync['requested_date']}`；同步状态：`{sync['status']}`。",
        f"- kline_daily_enriched：`{sync['before'].get('kline_daily_enriched')}` → `{sync['after'].get('kline_daily_enriched')}`。",
        f"- kline_index_daily：`{sync['before'].get('kline_index_daily')}` → `{sync['after'].get('kline_index_daily')}`。",
        f"- current_members：`{sync['before'].get('current_members_as_of')}` → `{sync['after'].get('current_members_as_of')}`。",
        f"- 同步错误：{'; '.join(sync.get('errors') or []) or '无'}。",
        "",
        "## 观察记录",
        "",
        f"- 观察日：`{observation['date']}`；状态：`{observation['status']}`；计入独立 OOS：`{observation['counts_toward_forward_oos']}`。",
        f"- record hash：`{observation['record_sha256']}`。",
        f"- PIT 成分：as_of `{observation['membership_as_of']}`，count={observation['membership_count']}，is_pit={observation['membership_is_pit']}。",
        f"- 宏观缺失字段：{', '.join(observation['macro_missing_fields']) or '无'}。",
        f"- 宏观陈旧字段：{', '.join(observation['macro_stale_fields']) or '无'}。",
        f"- 选中目标数：{observation['target_count']}；行业上限：{R608.INDUSTRY_CAP}。",
        f"- 数据完整性失败项：{', '.join(observation['failed_checks']) or '无'}。",
        f"- 2x 日超额/累计/滚动60日：{observation['2x'].get('daily_excess')} / {observation['2x'].get('cumulative_excess')} / {observation['2x'].get('rolling_60d_excess')}。",
        f"- 3x 日超额/累计/滚动60日：{observation['3x'].get('daily_excess')} / {observation['3x'].get('cumulative_excess')} / {observation['3x'].get('rolling_60d_excess')}。",
        "",
        "## 账本与停止条件",
        "",
        f"- 账本 records/head：{payload['metrics']['ledger']['record_count']} / `{payload['metrics']['ledger']['last_record_hash']}`。",
        f"- 停止状态：`{stop['state']}`；triggered={stop['triggered']}；连续 data_gap={stop['consecutive_data_gap_sessions']}。",
        f"- 有效独立 OOS 记录数：{stop['effective_forward_oos_sessions']}。",
        "",
        "## 不能推出的结论",
        "",
        "- 不能把本轮 watch_only 当作未来超额有效或策略可上线的证据。",
        "- 不能把 2026-12-02 之后静态 v5 宏观/因子数据伪装成当日新鲜数据。",
        "- 不能忽略 AH premium 与 v5 静态截止造成的 data_gap。",
        "",
    ]
    return "\n".join(lines)


def run_daily_append(requested_date: date | None = None) -> dict[str, Any]:
    prereg, prereg_hash = _load_preregistration()
    spec_hash = prereg["parameters"]["r608_spec_sha256"]
    paper_before = R608._paper_fingerprint()
    requested = requested_date or default_observation_date(ROOT)
    latest_before = default_observation_date(ROOT)
    sync_required = requires_sync(requested, latest_before)
    print(
        f"R610: requested={requested} latest={latest_before} sync_required={sync_required}",
        file=sys.stderr,
        flush=True,
    )
    print("R610: building frozen v5 extended panel", file=sys.stderr, flush=True)
    extended = _frozen_extended_panel()
    if sync_required:
        print("R610: running standard daily sync subset", file=sys.stderr, flush=True)
        sync_evidence = _sync_observation_data(requested)
    else:
        sync_evidence = {
            "requested_date": str(requested),
            "status": "not_required",
            "errors": [],
            "steps": {},
            "before": _source_snapshot(ROOT),
            "after": _source_snapshot(ROOT),
            "requested_date_available": True,
            "completed_at": _now(),
        }
    latest_after = default_observation_date(ROOT)
    resolved = resolve_observation_date(
        requested=requested,
        latest_available=latest_after,
        sync_evidence=sync_evidence,
    )
    sync_evidence["fallback_used"] = resolved["fallback_used"]
    sync_evidence["fallback_reason"] = resolved["reason"]
    sync_evidence["resolved_observation_date"] = str(resolved["observation_date"])
    existing_records = R608._read_ledger(ROOT / R608.SHADOW_LEDGER_RELATIVE)
    print(
        f"R610: building observation {resolved['observation_date']} "
        f"(fallback={resolved['fallback_used']})",
        file=sys.stderr,
        flush=True,
    )
    record = _build_observation(
        prereg=prereg,
        prereg_hash=prereg_hash,
        spec_hash=spec_hash,
        observation_date=resolved["observation_date"],
        requested_date=requested,
        sync_evidence=sync_evidence,
        paper_before=paper_before,
        existing_records=existing_records,
        extended=extended,
        sync_required=sync_required,
    )
    appended = R608.append_shadow_observation(ROOT, record)
    stored = appended["record"]
    ledger = R608.verify_shadow_ledger(ROOT)
    field_gate = observation_field_gate(stored)
    if not field_gate["pass"]:
        raise RuntimeError(f"R610 observation fields incomplete: {field_gate['missing']}")
    if stored["stop"]["rules"] != R608.frozen_stop_rules():
        raise RuntimeError("R610 stored stop rules changed")
    if stored["side_effects"]["paper_path_unchanged"] is not True:
        raise RuntimeError("R610 paper path side effect detected")
    sync_bytes = _sync_attachment(sync_evidence)
    sync_sha = hashlib.sha256(sync_bytes).hexdigest()
    receipt = _standard_validation_receipt()
    checks = {
        "preregistration_and_spec_frozen": verify_preregistration()["preregistration_sha256"] == prereg_hash,
        "r608_sources_match": all(
            _stable_input_hashes()[name] == prereg["input_hashes"][name]
            for name in ("r608_result", "r608_preregistration", "r608_runner", "r608_spec", "v5_timeseries", "stop_rules")
        ),
        "ledger_hash_chain_valid": ledger["valid"] and ledger["record_count"] >= 1,
        "record_fields_complete": field_gate["pass"],
        "paper_path_unchanged": stored["side_effects"]["paper_path_unchanged"],
        "sync_pipeline_recorded": sync_evidence["status"] in {"completed", "partial", "failed", "not_required"},
        "stop_conditions_evaluated": bool(stored["stop"].get("evaluations")),
        "standard_validation_explicit_not_applicable": True,
        "no_execution_outputs": (
            prereg["output_policy"]["active_version"] is None
            and prereg["output_policy"]["orders_generated"] is False
            and prereg["output_policy"]["paper_target_generated"] is False
            and prereg["output_policy"]["production_enabled"] is False
        ),
    }
    gate_pass = all(checks.values())
    conclusion = "watch_only" if gate_pass else "rejected"
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "runner": RUNNER,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "preregistration_sha256": prereg_hash,
        "generated_at": _now(),
        "conclusion": conclusion,
        "gate_results": {
            "pass": gate_pass,
            "checks": checks,
            "infrastructure_only": True,
            "observation_status": stored["status"],
            "counts_toward_forward_oos": stored["counts_toward_forward_oos"],
        },
        "metrics": {
            "standard_validation": receipt,
            "freeze": {
                "r608_result_sha256": EXPECTED_R608_RESULT_SHA256,
                "r608_preregistration_sha256": EXPECTED_R608_PREREG_SHA256,
                "r608_runner_sha256": EXPECTED_R608_RUNNER_SHA256,
                "r608_spec_sha256": EXPECTED_R608_SPEC_SHA256,
                "v5_tree_sha256": EXPECTED_V5_TREE_SHA256,
                "stop_rules_sha256": EXPECTED_R608_STOP_RULES_SHA256,
            },
            "sync": {
                **sync_evidence,
                "attachment": SYNC_ATTACHMENT.name,
                "attachment_sha256": sync_sha,
            },
            "observation": {
                "date": stored["date"],
                "status": stored["status"],
                "counts_toward_forward_oos": stored["counts_toward_forward_oos"],
                "record_sha256": stored["record_sha256"],
                "record_path": R608._record_path(R608._shadow_paths(ROOT), stored).relative_to(ROOT).as_posix(),
                "membership_as_of": stored["membership"]["as_of"],
                "membership_count": stored["membership"]["count"],
                "membership_is_pit": stored["membership"]["is_pit"],
                "macro_missing_fields": stored["macro"]["missing_fields"],
                "macro_stale_fields": stored["macro"]["stale_fields"],
                "target_count": stored["selection"]["target_count"],
                "failed_checks": stored["data_integrity"]["failed_checks"],
                "2x": stored["metrics"]["2x"],
                "3x": stored["metrics"]["3x"],
            },
            "ledger": {
                "path": R608.SHADOW_LEDGER_RELATIVE,
                "head_path": R608.SHADOW_HEAD_RELATIVE,
                "record_count": ledger["record_count"],
                "last_record_hash": ledger["last_record_hash"],
                "ledger_sha256": ledger["ledger_sha256"],
                "head_sha256": ledger["head_sha256"],
                "append_only": True,
            },
            "stop_conditions": {
                "frozen": True,
                "rules_sha256": stored["stop"]["rules_sha256"],
                "state": stored["stop"]["state"],
                "triggered": stored["stop"]["triggered"],
                "consecutive_data_gap_sessions": stored["stop"]["consecutive_data_gap_sessions"],
                "effective_forward_oos_sessions": stored["stop"]["effective_forward_oos_sessions"],
                "evaluations": stored["stop"]["evaluations"],
            },
            "no_execution_outputs": {
                "active_version": None,
                "orders_generated": False,
                "paper_target_generated": False,
                "production_enabled": False,
            },
        },
        "source_result_hashes": [
            EXPECTED_R608_RESULT_SHA256,
            EXPECTED_R608_PREREG_SHA256,
            EXPECTED_R608_SPEC_SHA256,
            EXPECTED_V5_TREE_SHA256,
            sha256(FROZEN_MEMBERSHIP),
            sync_sha,
        ],
        "formal_evidence": None,
        "known_limits": [
            "R610 is non_return_research infrastructure, not an OOS return confirmation.",
            "v5 macro is static through 2026-12-02; later dates are stale and fail closed.",
            "AH premium remains stale/missing after R609 fail-closed repair.",
            "v5 factor data is frozen through 2026-12-02 and is never forward-filled.",
            "Membership PIT depends on the official snapshot as_of/fetched_at and may fail closed.",
            "Industry classification is a frozen current proxy, not a PIT industry vintage.",
            "No orders, paper target, active version or production configuration are produced.",
        ],
        "negative_knowledge": (
            [sync_evidence["fallback_reason"]]
            if sync_evidence.get("fallback_reason")
            else []
        )
        + (
            ["The observation is data_gap and does not advance the effective forward-OOS window."]
            if stored["status"] == "data_gap"
            else []
        ),
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }
    envelope = ResearchResultEnvelope.model_validate(payload)
    published = publish_research_artifacts(
        DATA,
        preregistration_path=PREREG,
        result=envelope,
        markdown=_result_markdown(payload),
        operation="r610_shadow_daily_append_published",
        attachments=[(SYNC_ATTACHMENT.name, sync_bytes)],
    )
    return {
        **payload,
        "published": {
            "result_path": published.result_path.relative_to(ROOT).as_posix(),
            "markdown_path": published.markdown_path.relative_to(ROOT).as_posix(),
            "result_sha256": published.result_sha256,
            "markdown_sha256": published.markdown_sha256,
            "ledger_record_id": published.ledger_record_id,
            "created": published.created,
        },
    }


def preflight() -> dict[str, Any]:
    prereg, prereg_hash = _load_preregistration()
    ledger = R608.verify_shadow_ledger(ROOT)
    result_hash = R608.verify_sidecar(RESULT)
    markdown_hash = R608.verify_sidecar(MARKDOWN)
    sync_hash = R608.verify_sidecar(SYNC_ATTACHMENT)
    result = ResearchResultEnvelope.model_validate_json(RESULT.read_bytes())
    prereg_model = ResearchPreregistration.model_validate(prereg)
    errors = validate_result_for_preregistration(
        prereg_model, result, preregistration_sha256=prereg_hash
    )
    observation = result.metrics["observation"]
    record_hash = str(observation["record_sha256"])
    records = R608._read_ledger(ROOT / R608.SHADOW_LEDGER_RELATIVE)
    stored = next((row for row in records if row.get("record_sha256") == record_hash), None)
    if stored is None:
        raise RuntimeError("R610 result observation is not present in the R608 ledger")
    field_gate = observation_field_gate(stored)
    checks = {
        "preregistration_valid": True,
        "ledger_chain_valid": ledger["valid"],
        "observation_fields_complete": field_gate["pass"],
        "result_sidecar_valid": result_hash == sha256(RESULT),
        "markdown_sidecar_valid": markdown_hash == sha256(MARKDOWN),
        "sync_sidecar_valid": sync_hash == sha256(SYNC_ATTACHMENT),
        "result_binds_preregistration": not errors,
        "stop_conditions_frozen": stored["stop"]["rules"] == R608.frozen_stop_rules(),
        "output_policy_disabled": (
            result.output_policy.active_version is None
            and result.output_policy.orders_generated is False
            and result.output_policy.paper_target_generated is False
            and result.output_policy.production_enabled is False
        ),
        "runner_hash_matches": prereg["runner_sha256"] == sha256(Path(__file__).resolve()),
        "source_hashes_match": prereg["input_hashes"] == _stable_input_hashes(),
    }
    if not all(checks.values()):
        raise RuntimeError(f"R610 preflight failed: {[key for key, value in checks.items() if not value]}")
    return {
        "valid": True,
        "checks": checks,
        "preregistration_sha256": prereg_hash,
        "result_sha256": result_hash,
        "markdown_sha256": markdown_hash,
        "sync_evidence_sha256": sync_hash,
        "ledger": ledger,
        "observation": {
            "date": stored["date"],
            "status": stored["status"],
            "record_sha256": stored["record_sha256"],
            "counts_toward_forward_oos": stored["counts_toward_forward_oos"],
        },
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("freeze", help="freeze R610 preregistration")
    run_parser = subparsers.add_parser("run", help="sync if needed and append one daily observation")
    run_parser.add_argument("--date", "--observation-date", dest="date", default=None)
    subparsers.add_parser("preflight", help="verify frozen research, ledger and published artifacts")
    args = parser.parse_args(argv)
    if args.command == "freeze":
        output = {"preregistration": freeze_preregistration().relative_to(ROOT).as_posix()}
        output.update(verify_preregistration())
    elif args.command == "run":
        output = run_daily_append(date.fromisoformat(args.date) if args.date else None)
    else:
        output = preflight()
    print(json.dumps(output, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
