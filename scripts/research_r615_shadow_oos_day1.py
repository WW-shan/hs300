#!/usr/bin/env python3
"""R615: first formal independent-OOS shadow observation from v7 daily data.

The runner is fail-closed.  It refuses to treat an intraday daily row as a final
close, appends a revision-1 data_gap observation when the close is unavailable,
and only enters the v7 append / R578 scoring path after the standard daily sync
has produced a final 2026-12-07 session.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from contextlib import contextmanager
from datetime import date, datetime, time as clock_time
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
from app.market_time import CN_TZ, cn_now  # noqa: E402

RESEARCH_TYPE = "non_return_research"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r615_shadow_oos_day1_preregistration.json"
)

RESEARCH_ID = "R615"
RUNNER = "scripts/research_r615_shadow_oos_day1.py"
DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r615_shadow_oos_day1_result.json"
MARKDOWN = RESEARCH / "r615_shadow_oos_day1_result.md"
SYNC_ATTACHMENT = RESEARCH / "r615_shadow_oos_day1_sync_evidence.json"
V7_ATTACHMENT = RESEARCH / "r615_shadow_oos_day1_v7_verification.json"
INPUT_DIR = RESEARCH / "r615_shadow_oos_day1_inputs"
SNAPSHOT_DIR = RESEARCH / "r615_shadow_oos_day1_snapshots"
FROZEN_MEMBERSHIP = INPUT_DIR / "current_members_2026-12-07_proxy.json"

OBSERVATION_DATE = date(2026, 12, 7)
FORMAL_FORWARD_OOS_START = date(2026, 12, 7)
DAILY_CLOSE = clock_time(15, 0)
PROBE_SYMBOL_LIMIT = 8

R608_RUNNER = ROOT / "scripts/research_r608_forward_oos_shadow.py"
R608_RESULT = RESEARCH / "r608_forward_oos_shadow_v3_result.json"
R608_PREREG = RESEARCH / "r608_forward_oos_shadow_v3_preregistration.json"
R608_SPEC = RESEARCH / "r608_forward_oos_shadow_v3" / "spec" / "frozen_r578.json"

R610_RUNNER = ROOT / "scripts/research_r610_shadow_daily_append.py"
R610_RESULT = RESEARCH / "r610_shadow_daily_append_result.json"
R610_PREREG = RESEARCH / "r610_shadow_daily_append_preregistration.json"

R611_RUNNER = ROOT / "scripts/research_r611_daily_ext_incremental.py"
R611_RESULT = RESEARCH / "r611_daily_ext_incremental_result.json"
R611_PREREG = RESEARCH / "r611_daily_ext_incremental_preregistration.json"

V7_ID = "alt_hs300_v7_daily_2026_12_07"
V7_ROOT = DATA / "ext_data" / V7_ID
V7_TIMESERIES = V7_ROOT / "timeseries"
V7_CONFIG = V7_ROOT / "config.json"
V5_ROOT = DATA / "ext_data" / "alt_hs300_v5_2026_12_06"
V5_TIMESERIES = V5_ROOT / "timeseries"
CURRENT_MEMBERS = DATA / "hs300" / "current_members.json"

EXPECTED_R608_RESULT_SHA256 = "851bb1ec2e8da4c0129b74c9c18cb6e923699e2fe5db70072b66665cc2e7d163"
EXPECTED_R608_PREREG_SHA256 = "eeab3fb9a65fb6a0500b526a8dd94b0eed96a45e4300c1288d7291e27e478d67"
EXPECTED_R608_RUNNER_SHA256 = "716e57e7421fbb7cd364b05ca4fef65bc2be09e9feeb645cf9b3cfab829e1e9b"
EXPECTED_R608_SPEC_SHA256 = "20a485fdb5a27c155527011108b2c030ac86c84dcb3fc3de28e774bae6270a50"
EXPECTED_R608_STOP_RULES_SHA256 = "a53f1ca46a26fa9ebaac9852ab74529da5fd50d4bff8f8b4083040cc3c37e999"

EXPECTED_R610_RESULT_SHA256 = "41bef3b6efbe8f139eb649da0b14b447a1a91569cdad13388c525c625b59b43c"
EXPECTED_R610_PREREG_SHA256 = "0289dc3a7cf5f55fc1c60ef7df1f40489528cbd98bc1f0613347f1b04046f42e"
EXPECTED_R610_RUNNER_SHA256 = "8f5c62f0dd3a06ee21569da8d9f984bca6668af1fe91c2d790a655f31532a4b8"

EXPECTED_R611_RESULT_SHA256 = "4927ff7c43079b5302aea2b9bb88e9255e04becd6bd51d70e32d611f6bc0cce9"
EXPECTED_R611_PREREG_SHA256 = "63ae562de48588bf01078906c8574c7775ed8d1c3dc5f54257208e29f0652012"
EXPECTED_R611_RUNNER_SHA256 = "1602be3b04752812edb495a64703a9a427db5d866e745b7fe1dfff9c50c50017"

EXPECTED_V7_TREE_BEFORE_SHA256 = "4a398d28ef4819f988ebc5bca01568b4bdd9e949414bead4c96ea3036ee7c408"
EXPECTED_V7_CONFIG_SHA256 = "cfb9b88b1ca7fea1ec72986431b8b164cea5483c82ae2507ed5000a93a5d2bc9"
EXPECTED_V7_LAST_DATE_BEFORE = date(2026, 12, 4)
EXPECTED_V7_PARTITION_COUNT_BEFORE = 2164
EXPECTED_PARTITION_ROWS = 459
EXPECTED_PARTITION_COLUMNS = 112
EXPECTED_DAILY_FIELDS = 96
EXPECTED_SCAN_FIELDS = 15
SCAN_CAP_DAYS = 45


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
R610 = _load_module("research_r610_shadow_daily_append", "research_r610_shadow_daily_append.py")
R611 = _load_module("research_r611_daily_ext_incremental", "research_r611_daily_ext_incremental.py")


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _canonical_bytes(value: Any) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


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


def _tree_hash_selected(root: Path, *, max_date: date) -> str:
    digest = hashlib.sha256()
    paths = sorted(Path(root).glob("date=*/part.parquet"))
    selected = [
        path
        for path in paths
        if date.fromisoformat(path.parent.name.removeprefix("date=")) <= max_date
    ]
    for path in selected:
        digest.update(path.parent.name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(sha256(path).encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest()


def _latest_partition_date(root: Path) -> date | None:
    paths = sorted(Path(root).glob("date=*/part.parquet"))
    if not paths:
        return None
    return date.fromisoformat(paths[-1].parent.name.removeprefix("date="))


def evaluate_daily_bar_finality(
    now: datetime, observation_date: date
) -> dict[str, Any]:
    """A daily bar is final only on prior sessions or after the 15:00 close."""
    current = now.astimezone(CN_TZ)
    close_at = datetime.combine(observation_date, DAILY_CLOSE, tzinfo=CN_TZ)
    if observation_date < current.date():
        status = "prior_session"
        available = True
        reason = "requested session predates today and is no longer intraday"
    elif observation_date > current.date():
        status = "future_session"
        available = False
        reason = "requested session is in the future"
    elif current >= close_at:
        status = "market_closed"
        available = True
        reason = "A-share continuous trading has closed"
    else:
        status = "market_not_closed"
        available = False
        reason = "A-share daily bar is final only after 15:00 Asia/Shanghai"
    return {
        "available": available,
        "status": status,
        "reason": reason,
        "checked_at": current.isoformat(timespec="seconds"),
        "close_at": close_at.isoformat(timespec="seconds"),
        "observation_date": observation_date.isoformat(),
    }


def summarize_daily_probe(
    frame: pl.DataFrame,
    observation_date: date,
    expected_symbols: Sequence[str],
) -> dict[str, Any]:
    expected = {str(symbol) for symbol in expected_symbols}
    if frame.is_empty():
        current = pl.DataFrame()
    elif "date" in frame.columns:
        current = frame.filter(pl.col("date") == observation_date)
    else:
        current = pl.DataFrame()
    symbols = set()
    close_nonnull = 0
    if not current.is_empty() and "symbol" in current.columns:
        symbols = {str(value) for value in current["symbol"].drop_nulls().to_list()}
    if not current.is_empty() and "close" in current.columns:
        close_nonnull = int(current["close"].drop_nulls().len())
    present = expected & symbols
    return {
        "row_count": int(current.height),
        "unique_symbols": len(symbols),
        "close_nonnull": close_nonnull,
        "current_date_seen": not current.is_empty(),
        "expected_symbol_count": len(expected),
        "symbols_complete": bool(expected) and expected <= symbols and close_nonnull > 0,
        "missing_symbols": sorted(expected - symbols)[:20],
        "present_symbol_count": len(present),
    }


def membership_proxy_gate(
    snapshot: Mapping[str, Any], *, now: datetime
) -> dict[str, Any]:
    current = now.astimezone(CN_TZ)
    as_of = date.fromisoformat(str(snapshot.get("as_of")))
    fetched_at = datetime.fromisoformat(
        str(snapshot.get("fetched_at")).replace("Z", "+00:00")
    ).astimezone(CN_TZ)
    age_hours = max(0.0, (current - fetched_at).total_seconds() / 3600.0)
    count_300 = int(snapshot.get("count") or 0) == 300
    within_ttl = age_hours <= 6.0
    non_future = as_of <= current.date()
    source = str(snapshot.get("source") or "")
    source_supported = source in {"csindex", "em"}
    is_pit = as_of == current.date() and within_ttl
    return {
        "as_of": as_of.isoformat(),
        "fetched_at": fetched_at.isoformat(timespec="seconds"),
        "age_hours": round(age_hours, 4),
        "ttl_hours": 6.0,
        "count_300": count_300,
        "within_ttl": within_ttl,
        "non_future_as_of": non_future,
        "source_supported": source_supported,
        "is_pit": is_pit,
        "proxy_acceptable": bool(count_300 and within_ttl and non_future and source_supported),
        "policy": "current_official_snapshot_proxy_non_strict_pit",
    }


def v7_daily_nonnull_summary(
    counts: Mapping[str, int], *, row_count: int
) -> dict[str, Any]:
    daily_field_count = len(counts)
    total_cells = int(row_count) * daily_field_count
    nonnull_cells = sum(max(0, int(value)) for value in counts.values())
    zero_fields = sorted(field for field, value in counts.items() if int(value) == 0)
    return {
        "daily_field_count": daily_field_count,
        "rows": int(row_count),
        "total_cells": total_cells,
        "nonnull_cells": nonnull_cells,
        "nonnull_ratio": round(nonnull_cells / max(total_cells, 1), 8),
        "zero_fields": zero_fields,
        "nonnull_counts": dict(sorted(counts.items())),
    }


def v7_partition_gate(meta: Mapping[str, Any]) -> dict[str, Any]:
    checks = {
        "rows_459": int(meta.get("rows") or 0) == EXPECTED_PARTITION_ROWS,
        "columns_112": int(meta.get("columns") or 0) == EXPECTED_PARTITION_COLUMNS,
        "daily_fields_96": int(meta.get("daily_field_count") or 0) == EXPECTED_DAILY_FIELDS,
        "scan_fields_15": int(meta.get("scan_field_count") or 0) == EXPECTED_SCAN_FIELDS,
        "tree_changed_after_append": bool(meta.get("new_tree_differs")),
        "prefix_tree_matches_before": bool(meta.get("prefix_tree_matches_before")),
    }
    return {"pass": all(checks.values()), "checks": checks}


def _membership_from_frozen(
    *, now: datetime | None = None
) -> dict[str, Any]:
    if not FROZEN_MEMBERSHIP.is_file():
        raise FileNotFoundError(
            "R615 frozen membership proxy is missing; run freeze before run"
        )
    R608.verify_sidecar(FROZEN_MEMBERSHIP)
    payload = json.loads(FROZEN_MEMBERSHIP.read_text(encoding="utf-8"))
    members = payload.get("members") or []
    if int(payload.get("count") or 0) != len(members) or len(members) != 300:
        raise RuntimeError("R615 frozen membership must contain exactly 300 members")
    gate = membership_proxy_gate(payload, now=now or cn_now())
    return {
        "observation_date": OBSERVATION_DATE.isoformat(),
        "as_of": str(payload.get("as_of")),
        "fetched_at": str(payload.get("fetched_at")),
        "source": str(payload.get("source")),
        "count": int(payload.get("count") or 0),
        "members_sha256": _hash_json(members),
        "snapshot_path": FROZEN_MEMBERSHIP.relative_to(ROOT).as_posix(),
        "snapshot_sha256": sha256(FROZEN_MEMBERSHIP),
        "is_pit": bool(gate["is_pit"]),
        "age_hours": gate["age_hours"],
        "ttl_hours": 6,
        "proxy_used": True,
        "proxy_acceptable": gate["proxy_acceptable"],
        "proxy_policy": gate["policy"],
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


def build_data_gap_observation(
    *,
    observation_date: date,
    reasons: Sequence[str],
    finality: Mapping[str, Any],
    probe: Mapping[str, Any],
    membership: Mapping[str, Any],
    v7_meta: Mapping[str, Any],
    existing_records: Sequence[Mapping[str, Any]],
    preregistration_sha256: str,
    spec_sha256: str,
    runner_sha256: str,
) -> dict[str, Any]:
    reason_list = list(reasons)
    record = R610._empty_data_gap_observation(
        observation_date=observation_date,
        status="data_gap",
        reasons=reason_list,
    )
    record["research_id"] = RESEARCH_ID
    record["observation_basis"] = "v7_daily_independent_oos"
    record["preregistration_sha256"] = preregistration_sha256
    record["spec_sha256"] = spec_sha256
    record["runner_sha256"] = runner_sha256
    record["membership"] = {**dict(membership)}
    record["macro"] = {
        **record["macro"],
        "dataset_id": v7_meta.get("dataset_id"),
        "data_asof": v7_meta.get("last_date"),
        "tree_sha256": v7_meta.get("tree_sha256"),
        "config_sha256": v7_meta.get("config_sha256"),
        "known_blocked_fields": sorted(R611.KNOWN_BLOCKED_MACRO_FIELDS),
        "pass_excluding_known_blocked": False,
        "reason": "not_computed_because_daily_bar_is_not_final",
    }
    record["daily_bar_availability"] = dict(finality)
    record["daily_probe"] = dict(probe)
    record["v7_incremental"] = {
        "dataset_id": v7_meta.get("dataset_id"),
        "status": "not_attempted",
        "reason": "daily K is not available as a final close",
        "tree_before": v7_meta.get("tree_sha256"),
        "tree_after": v7_meta.get("tree_sha256"),
        "partition_verified": False,
        "expected_observation_date": observation_date.isoformat(),
        "expected_rows": EXPECTED_PARTITION_ROWS,
        "expected_daily_field_count": EXPECTED_DAILY_FIELDS,
        "scan_cap_days": SCAN_CAP_DAYS,
    }
    checks = {
        "daily_bar_final": bool(finality.get("available")),
        "daily_probe_symbols_complete": bool(probe.get("summary", {}).get("symbols_complete")),
        "membership_proxy_acceptable": bool(membership.get("proxy_acceptable")),
        "v7_partition_459": False,
        "v7_prefix_unchanged": True,
        "ledger_chain_available": True,
    }
    record["data_integrity"] = {
        **record["data_integrity"],
        "status": "data_gap",
        "failed_checks": [name for name, passed in checks.items() if not passed],
        "checks": checks,
        "reasons": reason_list,
    }
    record["metrics"] = {
        cost: _empty_metrics("daily K is not available as a final close")
        for cost in R608.COSTS
    }
    record["known_limits"] = _known_limits(status="data_gap")
    record["stop"] = R610.evaluate_stop_conditions(
        R610._latest_revision_records([*existing_records, record]), record
    )
    record["created_at"] = _now()
    return record


def observation_field_gate(record: Mapping[str, Any]) -> dict[str, Any]:
    return R610.observation_field_gate(record)


def _stable_input_hashes() -> dict[str, str]:
    return {
        "r608_result": sha256(R608_RESULT),
        "r608_preregistration": sha256(R608_PREREG),
        "r608_runner": sha256(R608_RUNNER),
        "r608_spec": sha256(R608_SPEC),
        "r610_result": sha256(R610_RESULT),
        "r610_preregistration": sha256(R610_PREREG),
        "r610_runner": sha256(R610_RUNNER),
        "r611_result": sha256(R611_RESULT),
        "r611_preregistration": sha256(R611_PREREG),
        "r611_runner": sha256(R611_RUNNER),
        "v7_config": sha256(V7_CONFIG),
        "stop_rules": _hash_json(R608.frozen_stop_rules()),
        "frozen_membership_proxy": sha256(FROZEN_MEMBERSHIP),
    }


def _verify_upstream_hashes() -> None:
    expected = {
        R608_RESULT: EXPECTED_R608_RESULT_SHA256,
        R608_PREREG: EXPECTED_R608_PREREG_SHA256,
        R608_RUNNER: EXPECTED_R608_RUNNER_SHA256,
        R608_SPEC: EXPECTED_R608_SPEC_SHA256,
        R610_RESULT: EXPECTED_R610_RESULT_SHA256,
        R610_PREREG: EXPECTED_R610_PREREG_SHA256,
        R610_RUNNER: EXPECTED_R610_RUNNER_SHA256,
        R611_RESULT: EXPECTED_R611_RESULT_SHA256,
        R611_PREREG: EXPECTED_R611_PREREG_SHA256,
        R611_RUNNER: EXPECTED_R611_RUNNER_SHA256,
    }
    for path, digest in expected.items():
        if sha256(path) != digest:
            raise RuntimeError(f"R615 frozen upstream hash changed: {path}")
    if _hash_json(R608.frozen_stop_rules()) != EXPECTED_R608_STOP_RULES_SHA256:
        raise RuntimeError("R615 frozen R608 stop rules changed")


def _v7_meta_before_append() -> dict[str, Any]:
    if not V7_CONFIG.is_file() or not V7_TIMESERIES.is_dir():
        raise FileNotFoundError("R611 v7 dataset is incomplete")
    config = json.loads(V7_CONFIG.read_text(encoding="utf-8"))
    if config.get("id") != V7_ID:
        raise RuntimeError("R615 v7 config id mismatch")
    paths = sorted(V7_TIMESERIES.glob("date=*/part.parquet"))
    if not paths:
        raise FileNotFoundError(V7_TIMESERIES)
    days = [date.fromisoformat(path.parent.name.removeprefix("date=")) for path in paths]
    tree = R608._tree_hash_manifest(V7_TIMESERIES)
    last = days[-1]
    return {
        "dataset_id": V7_ID,
        "root": V7_ROOT.relative_to(ROOT).as_posix(),
        "config_sha256": sha256(V7_CONFIG),
        "tree_sha256": tree,
        "partition_count": len(paths),
        "first_date": days[0].isoformat(),
        "last_date": last.isoformat(),
        "new_partition_dates": [day.isoformat() for day in days[-2:]],
    }


def _ensure_membership_proxy_input() -> Path:
    if FROZEN_MEMBERSHIP.exists() or FROZEN_MEMBERSHIP.with_name(
        FROZEN_MEMBERSHIP.name + ".sha256"
    ).exists():
        R608.verify_sidecar(FROZEN_MEMBERSHIP)
        payload = json.loads(FROZEN_MEMBERSHIP.read_text(encoding="utf-8"))
        if int(payload.get("count") or 0) != 300:
            raise RuntimeError("R615 frozen membership proxy is not 300 names")
        return FROZEN_MEMBERSHIP
    payload = json.loads(CURRENT_MEMBERS.read_text(encoding="utf-8"))
    if int(payload.get("count") or 0) != 300:
        raise RuntimeError("current HS300 membership must contain 300 names")
    if str(payload.get("source")) not in {"csindex", "em"}:
        raise RuntimeError("current HS300 membership source is unsupported")
    _write_immutable(FROZEN_MEMBERSHIP, payload)
    return FROZEN_MEMBERSHIP


def _standard_validation_receipt() -> dict[str, Any]:
    receipt = build_standard_validation_receipt(
        {
            "status": "not_applicable",
            "reason": "Non-return independent shadow observation; no GBM return claim.",
        },
        {
            "status": "not_applicable",
            "reason": "R578/R577A rules, cost axes and v7 field definitions are frozen.",
        },
        artifacts=[],
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"R615 standard validation receipt failed: {checked['errors']}")
    return receipt


def freeze_preregistration() -> Path:
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        verify_preregistration()
        return PREREG
    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R615 result exists before preregistration")
    for path in (R608_RESULT, R608_PREREG, R608_SPEC, R610_RESULT, R610_PREREG, R611_RESULT, R611_PREREG):
        R608.verify_sidecar(path)
    _verify_upstream_hashes()
    _ensure_membership_proxy_input()
    v7 = _v7_meta_before_append()
    if v7["tree_sha256"] != EXPECTED_V7_TREE_BEFORE_SHA256:
        raise RuntimeError("R615 v7 tree before append changed")
    if v7["config_sha256"] != EXPECTED_V7_CONFIG_SHA256:
        raise RuntimeError("R615 v7 config changed")
    if v7["last_date"] != EXPECTED_V7_LAST_DATE_BEFORE.isoformat():
        raise RuntimeError("R615 v7 last date before append is not 2026-12-04")
    if v7["partition_count"] != EXPECTED_V7_PARTITION_COUNT_BEFORE:
        raise RuntimeError("R615 v7 partition count before append changed")
    ledger = R608.verify_shadow_ledger(ROOT)
    if ledger["record_count"] != 4:
        raise RuntimeError("R615 expects the R608 ledger to begin with exactly 4 records")
    standard_validation = {
        "suite_version": "v1",
        "gbm": {
            "required": False,
            "status": "not_applicable",
            "reason": "Non-return daily shadow observation infrastructure.",
        },
        "parameter_mc": {
            "required": False,
            "status": "not_applicable",
            "reason": "Frozen R578/R577A parameters and cost axes.",
        },
    }
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": (
            "Can the 2026-12-07 first independent forward-OOS shadow observation be "
            "computed from final daily data and the v7 incremental panel without "
            "look-ahead, paper side effects or silent data repair?"
        ),
        "hypothesis": (
            "If and only if 2026-12-07 is a final trading session and the appended v7 "
            "partition passes row, field and scan-cap gates, the frozen R578 score with "
            "the 10-name industry-capped selection yields one append-only OOS record."
        ),
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "data_source": "project_local_hs300_v7_daily_incremental",
        "input_hashes": _stable_input_hashes(),
        "parameters": {
            "classification": "independent_forward_oos_shadow_day1",
            "source_research_id": "R608",
            "daily_append_runner": "R610",
            "incremental_data_runner": "R611",
            "observation_date": OBSERVATION_DATE.isoformat(),
            "formal_forward_oos_start": FORMAL_FORWARD_OOS_START.isoformat(),
            "daily_close": "15:00 Asia/Shanghai",
            "v7_tree_before_append": v7["tree_sha256"],
            "v7_tree_after_append_policy": (
                "computed and bound in the R615 result after the append-only 2026-12-07 partition"
            ),
            "v7_config_sha256": v7["config_sha256"],
            "v7_partition_count_before": v7["partition_count"],
            "v7_last_date_before": v7["last_date"],
            "expected_partition_rows": EXPECTED_PARTITION_ROWS,
            "expected_partition_columns": EXPECTED_PARTITION_COLUMNS,
            "expected_daily_fields": EXPECTED_DAILY_FIELDS,
            "expected_scan_fields": EXPECTED_SCAN_FIELDS,
            "scan_cap_days": SCAN_CAP_DAYS,
            "membership_policy": "frozen_current_official_snapshot_proxy_non_strict_pit",
            "membership_required_count": 300,
            "membership_ttl_hours": 6,
            "industry_cap": R608.INDUSTRY_CAP,
            "max_positions": R608.MAX_POSITIONS,
            "entry_score": R608.ENTRY_SCORE,
            "top_rank": R608.TOP_RANK,
            "r608_result_sha256": EXPECTED_R608_RESULT_SHA256,
            "r608_preregistration_sha256": EXPECTED_R608_PREREG_SHA256,
            "r608_runner_sha256": EXPECTED_R608_RUNNER_SHA256,
            "r608_spec_sha256": EXPECTED_R608_SPEC_SHA256,
            "r610_result_sha256": EXPECTED_R610_RESULT_SHA256,
            "r610_preregistration_sha256": EXPECTED_R610_PREREG_SHA256,
            "r610_runner_sha256": EXPECTED_R610_RUNNER_SHA256,
            "r611_result_sha256": EXPECTED_R611_RESULT_SHA256,
            "r611_preregistration_sha256": EXPECTED_R611_PREREG_SHA256,
            "r611_runner_sha256": EXPECTED_R611_RUNNER_SHA256,
            "stop_rules_sha256": EXPECTED_R608_STOP_RULES_SHA256,
            "stop_rules": R608.frozen_stop_rules(),
            "standard_validation": standard_validation,
            "ledger_start": {
                "record_count": ledger["record_count"],
                "last_record_hash": ledger["last_record_hash"],
                "ledger_sha256": ledger["ledger_sha256"],
            },
        },
        "sample": {
            "observation_date": OBSERVATION_DATE.isoformat(),
            "expected_rows_per_v7_partition": EXPECTED_PARTITION_ROWS,
            "expected_daily_field_count": EXPECTED_DAILY_FIELDS,
            "target_count": R608.MAX_POSITIONS,
            "industry_cap": R608.INDUSTRY_CAP,
            "minimum_confirmatory_sessions": 1900,
            "maximum_confirmatory_sessions": 4400,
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
            "daily_bar_final": True,
            "v7_partition_459": True,
            "v7_daily_fields_96": True,
            "scan_cap_45d": True,
            "ledger_hash_chain_valid": True,
            "paper_path_unchanged": True,
            "independent_oos_start": str(FORMAL_FORWARD_OOS_START),
            "data_gap_is_fail_closed": True,
        },
        "falsification_checks": [
            "an intraday 2026-12-07 row is never treated as a final daily close",
            "daily sync failure produces data_gap and counts_toward_forward_oos=false",
            "v7 append only starts after a final local 2026-12-07 session exists",
            "v7 historical partitions are not rewritten; the 2026-12-04 prefix tree remains fixed",
            "the 2026-12-07 partition must contain 459 rows, 112 columns and 96 daily fields",
            "expired monthly scan fields are null except the existing zero gate flag",
            "AH premium remains blocked and is never forward-filled",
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
        raise RuntimeError("R615 runner hash no longer matches preregistration")
    expected_inputs = payload.get("input_hashes") or {}
    current = _stable_input_hashes()
    for name, digest in expected_inputs.items():
        if current.get(name) != digest:
            raise RuntimeError(f"R615 preregistration input hash mismatch: {name}")
    if payload["parameters"]["stop_rules"] != R608.frozen_stop_rules():
        raise RuntimeError("R615 stop rules changed")
    return payload, prereg_hash


def verify_preregistration() -> dict[str, Any]:
    payload, digest = _load_preregistration()
    return {
        "research_id": payload["research_id"],
        "research_type": payload["research_type"],
        "preregistration_sha256": digest,
        "runner_sha256": payload["runner_sha256"],
        "v7_tree_before_append": payload["parameters"]["v7_tree_before_append"],
        "r608_stop_rules_sha256": payload["parameters"]["stop_rules_sha256"],
    }


def _known_limits(*, status: str) -> list[str]:
    out = [
        "R615 is the first independent forward-OOS shadow day; one record cannot confirm returns.",
        "The frozen specification targets 1,900-4,400 effective sessions for statistical confirmation.",
        "AH premium fields remain blocked after their last valid scan and are never fabricated.",
        (
            "12-07 membership uses the current official 300-name snapshot as a non-strict-PIT "
            "proxy; it is not a historical PIT vintage."
        ),
        "Industry classification remains a frozen current mapping rather than a PIT history.",
        "ETF share-change and northbound daily factors may remain null when no v7 source exists.",
        "No orders, paper targets, active version or production configuration are produced.",
    ]
    if status == "data_gap":
        out.insert(
            0,
            "The 2026-12-07 shadow observation is data_gap and does not advance the OOS window.",
        )
    return out


def _probe_daily_kline_preclose(
    *, observation_date: date, now: datetime
) -> dict[str, Any]:
    from app.services import kline_sync

    scan_values = R611._latest_v5_scan_values()
    symbols = [str(value) for value in scan_values["symbol"].to_list()]
    sample = symbols[:PROBE_SYMBOL_LIMIT]
    failed: list[str] = []
    evidence: dict[str, Any] = {
        "status": "probe_started",
        "checked_at": now.astimezone(CN_TZ).isoformat(timespec="seconds"),
        "observation_date": observation_date.isoformat(),
        "provider_route": "standard_kline_sync_daily_batch_read_only",
        "expected_full_universe": len(symbols),
        "probe_symbol_count": len(sample),
        "probe_symbols": sample,
        "persisted": False,
        "errors": [],
    }
    try:
        frame = kline_sync.sync_daily_batch(
            sample,
            start_time=datetime.combine(observation_date, clock_time.min, tzinfo=CN_TZ),
            end_time=datetime.combine(observation_date, clock_time.max, tzinfo=CN_TZ),
            asset_type="stock",
            failed_out=failed,
        )
        summary = summarize_daily_probe(frame, observation_date, sample)
        evidence.update(
            {
                "status": "probe_completed",
                "frame_rows": int(frame.height),
                "summary": summary,
                "failed_symbols": failed,
            }
        )
    except Exception as exc:  # noqa: BLE001
        evidence.update(
            {
                "status": "probe_failed",
                "summary": summarize_daily_probe(pl.DataFrame(), observation_date, sample),
                "failed_symbols": failed,
                "errors": [str(exc)],
            }
        )
    return evidence


def _source_snapshot() -> dict[str, Any]:
    return R610._source_snapshot(ROOT)


def _blocked_sync_evidence(
    *,
    observation_date: date,
    finality: Mapping[str, Any],
    probe: Mapping[str, Any],
    errors: Sequence[str],
) -> dict[str, Any]:
    before = _source_snapshot()
    return {
        "requested_date": observation_date.isoformat(),
        "resolved_observation_date": observation_date.isoformat(),
        "status": "failed",
        "errors": list(errors),
        "steps": {},
        "before": before,
        "after": before,
        "requested_date_available": False,
        "fallback_used": False,
        "fallback_reason": None,
        "daily_bar_availability": dict(finality),
        "daily_probe": dict(probe),
        "persist_sync_skipped": True,
        "completed_at": _now(),
    }


def _local_daily_gate(observation_date: date) -> dict[str, Any]:
    daily = DATA / "kline_daily" / f"date={observation_date.isoformat()}" / "part.parquet"
    enriched = DATA / "kline_daily_enriched" / f"date={observation_date.isoformat()}" / "part.parquet"
    index = DATA / "kline_index_daily" / f"date={observation_date.isoformat()}" / "part.parquet"
    if not daily.is_file() or not enriched.is_file() or not index.is_file():
        return {
            "pass": False,
            "checks": {
                "daily_partition_exists": daily.is_file(),
                "enriched_partition_exists": enriched.is_file(),
                "index_partition_exists": index.is_file(),
            },
            "daily_rows": 0,
            "daily_close_nonnull": 0,
            "benchmark_present": False,
        }
    daily_frame = pl.read_parquet(daily, columns=["symbol", "close"])
    index_frame = pl.read_parquet(index)
    benchmark_present = (
        "symbol" in index_frame.columns
        and index_frame.filter(pl.col("symbol") == R608.SYMBOL).height > 0
    )
    checks = {
        "daily_partition_exists": True,
        "enriched_partition_exists": True,
        "index_partition_exists": True,
        "daily_rows_at_least_459": daily_frame.height >= EXPECTED_PARTITION_ROWS,
        "daily_close_complete": int(daily_frame["close"].drop_nulls().len()) >= EXPECTED_PARTITION_ROWS,
        "benchmark_present": benchmark_present,
    }
    return {
        "pass": all(checks.values()),
        "checks": checks,
        "daily_rows": int(daily_frame.height),
        "daily_close_nonnull": int(daily_frame["close"].drop_nulls().len()),
        "benchmark_present": benchmark_present,
    }


def _sync_with_standard_pipeline(observation_date: date) -> dict[str, Any]:
    evidence = R610._sync_observation_data(observation_date)
    evidence["daily_bar_availability"] = evaluate_daily_bar_finality(
        cn_now(), observation_date
    )
    evidence["local_daily_gate"] = _local_daily_gate(observation_date)
    evidence["persist_sync_skipped"] = False
    return evidence


def _build_v7_rows_for_day(day: date) -> tuple[pl.DataFrame, dict[str, Any], list[dict[str, Any]]]:
    old_dates = R611.INCREMENTAL_DATES
    old_last = R611.V7_LAST_DATE
    R611.INCREMENTAL_DATES = (day,)
    R611.V7_LAST_DATE = day
    try:
        return R611._build_v7_rows()
    finally:
        R611.INCREMENTAL_DATES = old_dates
        R611.V7_LAST_DATE = old_last


def _partition_meta(path: Path, *, daily_field_count: int, scan_field_count: int) -> dict[str, Any]:
    frame = pl.read_parquet(path)
    return {
        "date": date.fromisoformat(path.parent.name.removeprefix("date=")).isoformat(),
        "path": path.relative_to(ROOT).as_posix(),
        "sha256": sha256(path),
        "rows": int(frame.height),
        "columns": int(frame.width),
        "daily_field_count": daily_field_count,
        "scan_field_count": scan_field_count,
    }


def _append_v7_partition(day: date) -> dict[str, Any]:
    before = _v7_meta_before_append()
    if before["tree_sha256"] != EXPECTED_V7_TREE_BEFORE_SHA256:
        raise RuntimeError("R615 v7 tree changed before append")
    rows, row_validation, scan_status = _build_v7_rows_for_day(day)
    daily_fields, scan_fields = R611._classify_fields()
    if row_validation["daily_field_count"] != EXPECTED_DAILY_FIELDS:
        raise RuntimeError("R615 v7 daily field count changed")
    if row_validation["scan_field_count"] != EXPECTED_SCAN_FIELDS:
        raise RuntimeError("R615 v7 scan field count changed")
    partition = rows.filter(pl.col("date") == day).sort("symbol")
    if partition.height != EXPECTED_PARTITION_ROWS:
        raise RuntimeError(f"R615 v7 {day} partition has {partition.height} rows")
    builder = R611._load_module("build_alt_factor_data", "build_alt_factor_data.py")
    target = V7_TIMESERIES / f"date={day.isoformat()}" / "part.parquet"
    part = partition.drop("date")
    if target.is_file():
        existing = pl.read_parquet(target)
        if not existing.equals(part):
            raise ValueError("R615 existing 2026-12-07 v7 partition differs")
    else:
        target.parent.mkdir(parents=True, exist_ok=False)
        builder.atomic_write_parquet(part, target)
    after = _v7_meta_before_append()
    if after["partition_count"] != before["partition_count"] + 1:
        raise RuntimeError("R615 v7 append did not add exactly one partition")
    if after["last_date"] != day.isoformat():
        raise RuntimeError("R615 v7 append is not the latest partition")
    prefix = _tree_hash_selected(V7_TIMESERIES, max_date=EXPECTED_V7_LAST_DATE_BEFORE)
    if prefix != before["tree_sha256"]:
        raise RuntimeError("R615 v7 append rewrote historical partitions")
    new_partition = _partition_meta(
        target,
        daily_field_count=len(daily_fields),
        scan_field_count=len(scan_fields),
    )
    expected_schema = pl.read_parquet(
        sorted(V5_TIMESERIES.glob("date=*/part.parquet"))[-1]
    ).schema
    if pl.read_parquet(target).schema != expected_schema or new_partition["columns"] != EXPECTED_PARTITION_COLUMNS:
        raise RuntimeError("R615 v7 appended partition schema does not match v5")
    daily_summary = v7_daily_nonnull_summary(
        row_validation["daily_nonnull_counts"], row_count=new_partition["rows"]
    )
    fake_meta = {
        "rows": new_partition["rows"],
        "columns": new_partition["columns"],
        "daily_field_count": len(daily_fields),
        "scan_field_count": len(scan_fields),
        "new_tree_differs": after["tree_sha256"] != before["tree_sha256"],
        "prefix_tree_matches_before": prefix == before["tree_sha256"],
    }
    partition_gate = v7_partition_gate(fake_meta)
    v7_meta = {
        **after,
        "v7_prefix_tree_sha256": prefix,
        "new_partitions": [
            {**new_partition, "date": day.isoformat()}
        ],
    }
    scan_validation = R611._v7_validation_record(v7_meta, row_validation, scan_status)
    gate = {
        **partition_gate,
        "scan_cap_rule_correct": bool(scan_validation["scan_cap_rule_correct"]),
        "daily_nonnull_summary": daily_summary,
        "scan_status": list(scan_status),
    }
    gate["pass"] = bool(
        gate["pass"]
        and gate["scan_cap_rule_correct"]
        and daily_summary["daily_field_count"] == EXPECTED_DAILY_FIELDS
    )
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "dataset_id": V7_ID,
        "generated_at": _now(),
        "observation_date": day.isoformat(),
        "before": before,
        "after": after,
        "new_partition": new_partition,
        "daily_nonnull": daily_summary,
        "scan_cap": {
            "cap_days": SCAN_CAP_DAYS,
            "rule_correct": scan_validation["scan_cap_rule_correct"],
            "status": list(scan_status),
        },
        "gate": gate,
    }
    return payload


@contextmanager
def _v7_panel_patch(day: date):
    old_last = R611.V7_LAST_DATE
    old_membership = R611.R610_FROZEN_MEMBERSHIP
    old_expected = R611.EXPECTED_R610_FROZEN_MEMBERSHIP_SHA256
    R611.V7_LAST_DATE = day
    R611.R610_FROZEN_MEMBERSHIP = FROZEN_MEMBERSHIP
    R611.EXPECTED_R610_FROZEN_MEMBERSHIP_SHA256 = sha256(FROZEN_MEMBERSHIP)
    try:
        yield
    finally:
        R611.V7_LAST_DATE = old_last
        R611.R610_FROZEN_MEMBERSHIP = old_membership
        R611.EXPECTED_R610_FROZEN_MEMBERSHIP_SHA256 = old_expected


def _build_v7_panel_for_day(day: date) -> dict[str, Any]:
    with _v7_panel_patch(day):
        extended = R611._build_v7_panel()
    panel = extended["panels"]["v5_null_as_zero"]
    if panel.filter(pl.col("date") == day).height != 300:
        raise RuntimeError("R615 v7 panel does not contain 300 names for 2026-12-07")
    return extended


def _macro_known_blocked_only(extended: Mapping[str, Any]) -> bool:
    audit = R608.audit_macro_fields(
        extended["macro"],
        observation_date=OBSERVATION_DATE,
        fields=R608.MACRO_FIELDS,
        max_age_days=R608.MACRO_MAX_AGE_DAYS,
    )
    blocked = set(audit["missing_fields"] + audit["stale_fields"])
    return blocked == set(R611.KNOWN_BLOCKED_MACRO_FIELDS)


def evaluate_observed_integrity(
    checks: Mapping[str, bool],
    *,
    macro_known_blocked_only: bool,
    membership_proxy_acceptable: bool,
) -> dict[str, Any]:
    hard_checks = (*R608.HARD_DAILY_CHECKS, *R610.R610_EXTRA_HARD_CHECKS)
    failed = [name for name in hard_checks if not bool(checks.get(name))]
    if macro_known_blocked_only and "macro_all_fresh" in failed:
        failed.remove("macro_all_fresh")
    if membership_proxy_acceptable and "membership_is_pit" in failed:
        failed.remove("membership_is_pit")
    status = "observed" if not failed else "data_gap"
    return {
        "status": status,
        "failed_checks": failed,
        "checks": {
            **dict(checks),
            "macro_known_blocked_only": bool(macro_known_blocked_only),
            "membership_proxy_acceptable": bool(membership_proxy_acceptable),
        },
    }


@contextmanager
def _r615_r610_patch(
    *,
    v7_meta: Mapping[str, Any],
    proxy_gate: Mapping[str, Any],
    macro_known_blocked_only: bool,
):
    old_snapshot_dir = R610.SNAPSHOT_DIR
    old_load_metadata = R608._load_v5_metadata
    old_macro_snapshot = R610._macro_snapshot
    old_integrity = R610._evaluate_integrity
    old_expected_tree = R610.EXPECTED_V5_TREE_SHA256
    old_v5_timeseries = R608.V5_TIMESERIES
    old_current_members = R610.CURRENT_MEMBERS

    def _integrity(checks: Mapping[str, bool]) -> dict[str, Any]:
        return evaluate_observed_integrity(
            checks,
            macro_known_blocked_only=macro_known_blocked_only,
            membership_proxy_acceptable=bool(proxy_gate.get("proxy_acceptable")),
        )

    R610.SNAPSHOT_DIR = SNAPSHOT_DIR
    R608._load_v5_metadata = lambda: dict(v7_meta)
    R610._macro_snapshot = R611._macro_snapshot_v7
    R610._evaluate_integrity = _integrity
    R610.EXPECTED_V5_TREE_SHA256 = str(v7_meta["tree_sha256"])
    R608.V5_TIMESERIES = V7_TIMESERIES
    R610.CURRENT_MEMBERS = FROZEN_MEMBERSHIP
    try:
        yield
    finally:
        R610.SNAPSHOT_DIR = old_snapshot_dir
        R608._load_v5_metadata = old_load_metadata
        R610._macro_snapshot = old_macro_snapshot
        R610._evaluate_integrity = old_integrity
        R610.EXPECTED_V5_TREE_SHA256 = old_expected_tree
        R608.V5_TIMESERIES = old_v5_timeseries
        R610.CURRENT_MEMBERS = old_current_members


def _recompute_forward_metrics(
    record: dict[str, Any], existing_records: Sequence[Mapping[str, Any]]
) -> dict[str, Any]:
    benchmark_return = (record.get("benchmark") or {}).get("daily_return")
    for cost in R608.COSTS:
        portfolio_return = ((record.get("portfolios") or {}).get(cost) or {}).get("daily_return")
        daily_excess = (
            float(portfolio_return) - float(benchmark_return)
            if portfolio_return is not None and benchmark_return is not None
            else None
        )
        record["metrics"][cost]["daily_return"] = portfolio_return
        record["metrics"][cost]["daily_excess"] = (
            round(daily_excess, 10) if daily_excess is not None else None
        )
    latest = R610._latest_revision_records([*existing_records, record])
    ledger_metrics = R610.ledger_excess_metrics(latest, current_date=OBSERVATION_DATE)
    for cost in R608.COSTS:
        record["metrics"][cost].update(
            {
                "daily_excess": ledger_metrics[cost]["daily_excess"],
                "cumulative_excess": ledger_metrics[cost]["cumulative_excess"],
                "rolling_60d_excess": ledger_metrics[cost]["rolling_60d_excess"],
                "rolling_60d_status": ledger_metrics[cost]["rolling_60d_status"],
                "effective_forward_oos_sessions": ledger_metrics[cost]["effective_forward_oos_sessions"],
            }
        )
    record["stop"] = R610.evaluate_stop_conditions(latest, record)
    return record


def _build_observed_observation(
    *,
    prereg: Mapping[str, Any],
    prereg_hash: str,
    spec_hash: str,
    sync_evidence: Mapping[str, Any],
    v7_meta: Mapping[str, Any],
    v7_verification: Mapping[str, Any],
    existing_records: Sequence[Mapping[str, Any]],
    paper_before: Mapping[str, Any],
) -> dict[str, Any]:
    extended = _build_v7_panel_for_day(OBSERVATION_DATE)
    membership = _membership_from_frozen()
    proxy_gate = membership_proxy_gate(
        {
            "as_of": membership["as_of"],
            "fetched_at": membership["fetched_at"],
            "count": membership["count"],
            "source": membership["source"],
            "members_sha256": membership["members_sha256"],
        },
        now=cn_now(),
    )
    macro_known_blocked_only = _macro_known_blocked_only(extended)
    finality = sync_evidence["daily_bar_availability"]
    local_gate = sync_evidence["local_daily_gate"]
    if not finality["available"] or not local_gate["pass"]:
        raise RuntimeError("R615 final daily gate failed before observed observation")
    if not v7_verification["gate"]["pass"]:
        raise RuntimeError("R615 v7 gate failed before observed observation")
    with _r615_r610_patch(
        v7_meta=v7_meta,
        proxy_gate=proxy_gate,
        macro_known_blocked_only=macro_known_blocked_only,
    ):
        record = R610._build_observation(
            prereg=prereg,
            prereg_hash=prereg_hash,
            spec_hash=spec_hash,
            observation_date=OBSERVATION_DATE,
            requested_date=OBSERVATION_DATE,
            sync_evidence=sync_evidence,
            paper_before=paper_before,
            existing_records=existing_records,
            extended=extended,
            sync_required=True,
        )
    record["research_id"] = RESEARCH_ID
    record["observation_basis"] = "v7_daily_independent_oos"
    record["preregistration_sha256"] = prereg_hash
    record["spec_sha256"] = spec_hash
    record["runner_sha256"] = sha256(Path(__file__).resolve())
    record["membership"] = {
        **record.get("membership", {}),
        "proxy_used": True,
        "proxy_acceptable": bool(proxy_gate["proxy_acceptable"]),
        "proxy_policy": proxy_gate["policy"],
        "is_pit": bool(membership["is_pit"]),
    }
    record["macro"] = {
        **record.get("macro", {}),
        "dataset_id": V7_ID,
        "data_asof": v7_meta["last_date"],
        "tree_sha256": v7_meta["tree_sha256"],
        "config_sha256": v7_meta["config_sha256"],
        "known_blocked_fields": sorted(R611.KNOWN_BLOCKED_MACRO_FIELDS),
        "pass_excluding_known_blocked": macro_known_blocked_only,
    }
    record["daily_bar_availability"] = dict(finality)
    record["daily_probe"] = sync_evidence.get("daily_probe") or {
        "status": "local_partition_verified",
        "summary": v7_verification["daily_nonnull"],
    }
    record["v7_incremental"] = {
        "dataset_id": V7_ID,
        "status": "appended_and_verified",
        "tree_before": v7_verification["before"]["tree_sha256"],
        "tree_after": v7_verification["after"]["tree_sha256"],
        "partition_verified": bool(v7_verification["gate"]["pass"]),
        "new_partition": v7_verification["new_partition"],
        "daily_nonnull": v7_verification["daily_nonnull"],
        "scan_cap": v7_verification["scan_cap"],
    }
    checks = record["data_integrity"]["checks"]
    checks.update(
        {
            "daily_bar_final": bool(finality["available"]),
            "local_daily_partition_complete": bool(local_gate["pass"]),
            "v7_partition_459": bool(
                v7_verification["new_partition"]["rows"] == EXPECTED_PARTITION_ROWS
            ),
            "v7_prefix_unchanged": bool(
                v7_verification["after"]["tree_sha256"] != v7_verification["before"]["tree_sha256"]
                and v7_verification["gate"]["checks"]["prefix_tree_matches_before"]
            ),
            "v7_scan_cap_rule_correct": bool(v7_verification["gate"]["scan_cap_rule_correct"]),
        }
    )
    v7_failures = [
        name
        for name in (
            "daily_bar_final",
            "local_daily_partition_complete",
            "v7_partition_459",
            "v7_prefix_unchanged",
            "v7_scan_cap_rule_correct",
        )
        if not checks[name]
    ]
    record["data_integrity"]["failed_checks"] = sorted(
        set(record["data_integrity"].get("failed_checks", [])) | set(v7_failures)
    )
    record["status"] = "observed" if not record["data_integrity"]["failed_checks"] else "data_gap"
    record["counts_toward_forward_oos"] = (
        record["status"] == "observed" and OBSERVATION_DATE >= FORMAL_FORWARD_OOS_START
    )
    record["known_limits"] = _known_limits(status=record["status"])
    _recompute_forward_metrics(record, existing_records)
    return record


def _record_path(record: Mapping[str, Any]) -> str:
    return R608._record_path(R608._shadow_paths(ROOT), record).relative_to(ROOT).as_posix()


def _paper_hash(fingerprint: Mapping[str, Any]) -> str:
    return _hash_json(dict(fingerprint))


def _run_unavailable_path(
    *,
    prereg: Mapping[str, Any],
    prereg_hash: str,
    spec_hash: str,
    finality: Mapping[str, Any],
    probe: Mapping[str, Any],
    sync_evidence: Mapping[str, Any],
    existing_records: Sequence[Mapping[str, Any]],
    paper_before: Mapping[str, Any],
    v7_meta: Mapping[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    membership = _membership_from_frozen()
    reasons = [str(finality["reason"])]
    if probe.get("status") != "probe_completed":
        reasons.append(f"daily K probe status={probe.get('status')}")
    reasons.append("v7 append, R578 scoring and OOS attribution were not attempted")
    record = build_data_gap_observation(
        observation_date=OBSERVATION_DATE,
        reasons=reasons,
        finality=finality,
        probe=probe,
        membership=membership,
        v7_meta=v7_meta,
        existing_records=existing_records,
        preregistration_sha256=prereg_hash,
        spec_sha256=spec_hash,
        runner_sha256=sha256(Path(__file__).resolve()),
    )
    record["side_effects"]["paper_path_unchanged"] = R608._paper_fingerprint() == paper_before
    v7_verification = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "dataset_id": V7_ID,
        "generated_at": _now(),
        "status": "not_attempted",
        "reason": str(finality["reason"]),
        "before": dict(v7_meta),
        "after": dict(v7_meta),
        "new_partition": None,
        "daily_nonnull": None,
        "scan_cap": None,
        "gate": {
            "pass": False,
            "checks": {
                "daily_bar_final": False,
                "partition_written": False,
            },
        },
    }
    return record, v7_verification


def _result_payload(
    *,
    prereg: Mapping[str, Any],
    prereg_hash: str,
    record: Mapping[str, Any],
    ledger: Mapping[str, Any],
    sync_evidence: Mapping[str, Any],
    v7_verification: Mapping[str, Any],
    paper_before: Mapping[str, Any],
    paper_after: Mapping[str, Any],
) -> dict[str, Any]:
    finality = record.get("daily_bar_availability") or {}
    v7_meta = record.get("v7_incremental") or {}
    observation_status = str(record["status"])
    availability_pass = bool(finality.get("available")) and bool(
        (record.get("data_integrity") or {}).get("checks", {}).get("daily_bar_final")
    )
    v7_pass = bool((v7_verification.get("gate") or {}).get("pass"))
    oos_judgment_correct = (
        record.get("counts_toward_forward_oos") is True
        if observation_status == "observed"
        else record.get("counts_toward_forward_oos") is False
    )
    checks = {
        "daily_bar_availability_recorded": "daily_bar_availability" in record,
        "v7_gate_recorded": "gate" in v7_verification,
        "ledger_hash_chain_valid": bool(ledger["valid"]),
        "paper_path_unchanged": dict(paper_before) == dict(paper_after),
        "independent_oos_judgment_correct": oos_judgment_correct,
        "record_fields_complete": observation_field_gate(record)["pass"],
        "stop_conditions_evaluated": bool(record["stop"].get("evaluations")),
        "standard_validation_explicit_not_applicable": True,
        "no_execution_outputs": True,
    }
    process_pass = all(checks.values())
    gate_pass = process_pass and availability_pass and v7_pass
    observation = {
        "date": record["date"],
        "status": observation_status,
        "counts_toward_forward_oos": bool(record.get("counts_toward_forward_oos")),
        "revision": record.get("revision"),
        "record_sha256": record["record_sha256"],
        "record_path": _record_path(record),
        "membership_as_of": (record.get("membership") or {}).get("as_of"),
        "membership_count": (record.get("membership") or {}).get("count"),
        "membership_is_pit": (record.get("membership") or {}).get("is_pit"),
        "membership_proxy_used": (record.get("membership") or {}).get("proxy_used"),
        "target_count": (record.get("selection") or {}).get("target_count"),
        "targets": (record.get("selection") or {}).get("targets", []),
        "benchmark": dict(record.get("benchmark") or {}),
        "execution_constraints": dict(record.get("execution_constraints") or {}),
        "portfolios": dict(record.get("portfolios") or {}),
        "2x": dict((record.get("metrics") or {}).get("2x") or {}),
        "3x": dict((record.get("metrics") or {}).get("3x") or {}),
        "failed_checks": list((record.get("data_integrity") or {}).get("failed_checks") or []),
    }
    sync_sha = hashlib.sha256((_canonical_text(sync_evidence) + "\n").encode()).hexdigest()
    v7_sha = hashlib.sha256((_canonical_text(v7_verification) + "\n").encode()).hexdigest()
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "runner": RUNNER,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "preregistration_sha256": prereg_hash,
        "generated_at": _now(),
        "conclusion": "watch_only",
        "gate_results": {
            "pass": gate_pass,
            "process_pass": process_pass,
            "availability_pass": availability_pass,
            "v7_pass": v7_pass,
            "checks": checks,
            "blocked": observation_status == "data_gap",
            "blocked_reasons": list((record.get("data_integrity") or {}).get("reasons") or []),
            "observation_status": observation_status,
            "counts_toward_forward_oos": bool(record.get("counts_toward_forward_oos")),
        },
        "metrics": {
            "standard_validation": _standard_validation_receipt(),
            "freeze": {
                "r608_result_sha256": EXPECTED_R608_RESULT_SHA256,
                "r608_preregistration_sha256": EXPECTED_R608_PREREG_SHA256,
                "r608_runner_sha256": EXPECTED_R608_RUNNER_SHA256,
                "r608_spec_sha256": EXPECTED_R608_SPEC_SHA256,
                "r610_result_sha256": EXPECTED_R610_RESULT_SHA256,
                "r610_preregistration_sha256": EXPECTED_R610_PREREG_SHA256,
                "r610_runner_sha256": EXPECTED_R610_RUNNER_SHA256,
                "r611_result_sha256": EXPECTED_R611_RESULT_SHA256,
                "r611_preregistration_sha256": EXPECTED_R611_PREREG_SHA256,
                "r611_runner_sha256": EXPECTED_R611_RUNNER_SHA256,
                "v7_tree_before_append": prereg["parameters"]["v7_tree_before_append"],
                "v7_tree_after_append": v7_meta.get("tree_after"),
                "v7_config_sha256": EXPECTED_V7_CONFIG_SHA256,
                "stop_rules_sha256": EXPECTED_R608_STOP_RULES_SHA256,
                "preregistration_sha256": prereg_hash,
            },
            "daily_bar_availability": dict(finality),
            "sync": {
                **dict(sync_evidence),
                "attachment": SYNC_ATTACHMENT.name,
                "attachment_sha256": sync_sha,
            },
            "v7": {
                **dict(v7_verification),
                "attachment": V7_ATTACHMENT.name,
                "attachment_sha256": v7_sha,
            },
            "observation": observation,
            "independent_oos": {
                "start": FORMAL_FORWARD_OOS_START.isoformat(),
                "effective_sessions": int(record["stop"]["effective_forward_oos_sessions"]),
                "cumulative_excess_2x": observation["2x"].get("cumulative_excess"),
                "cumulative_excess_3x": observation["3x"].get("cumulative_excess"),
                "rolling_60d_excess_2x": observation["2x"].get("rolling_60d_excess"),
                "rolling_60d_excess_3x": observation["3x"].get("rolling_60d_excess"),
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
                "rules_sha256": record["stop"]["rules_sha256"],
                "state": record["stop"]["state"],
                "triggered": record["stop"]["triggered"],
                "trigger": record["stop"]["trigger"],
                "consecutive_data_gap_sessions": record["stop"]["consecutive_data_gap_sessions"],
                "effective_forward_oos_sessions": record["stop"]["effective_forward_oos_sessions"],
                "evaluations": record["stop"]["evaluations"],
            },
            "paper": {
                "before_sha256": _paper_hash(paper_before),
                "after_sha256": _paper_hash(paper_after),
                "unchanged": dict(paper_before) == dict(paper_after),
            },
        },
        "source_result_hashes": [
            EXPECTED_R608_RESULT_SHA256,
            EXPECTED_R610_RESULT_SHA256,
            EXPECTED_R611_RESULT_SHA256,
            prereg["parameters"]["v7_tree_before_append"],
            str(v7_meta.get("tree_after") or prereg["parameters"]["v7_tree_before_append"]),
            sync_sha,
            v7_sha,
        ],
        "formal_evidence": None,
        "known_limits": list(record.get("known_limits") or []),
        "negative_knowledge": [
            *(
                [str(finality.get("reason"))]
                if not finality.get("available")
                else []
            ),
            *(
                [
                    "The observation is data_gap and does not advance the effective OOS window.",
                    "No target, NAV or excess return is fabricated from an incomplete daily bar.",
                ]
                if observation_status == "data_gap"
                else []
            ),
        ],
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }


def _fmt(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, float):
        return f"{value:+.10f}"
    return str(value)


def _result_markdown(payload: Mapping[str, Any]) -> str:
    observation = payload["metrics"]["observation"]
    finality = payload["metrics"]["daily_bar_availability"]
    v7 = payload["metrics"]["v7"]
    stop = payload["metrics"]["stop_conditions"]
    ledger = payload["metrics"]["ledger"]
    e2 = observation["2x"]
    e3 = observation["3x"]
    nav2 = (observation.get("portfolios", {}).get("2x") or {}).get("nav")
    nav3 = (observation.get("portfolios", {}).get("3x") or {}).get("nav")
    targets = observation.get("targets") or []
    lines = [
        "# R615 影子监控首个正式独立 OOS 日观察",
        "",
        "## 结论",
        "",
        "- 研究合同结论：`watch_only`。",
        f"- 2026-12-07 观察状态：`{observation['status']}`；计入独立 OOS：`{observation['counts_toward_forward_oos']}`。",
        f"- 流程门禁通过：`{payload['gate_results']['process_pass']}`；日K可得性：`{payload['gate_results']['availability_pass']}`；v7 门禁：`{payload['gate_results']['v7_pass']}`。",
        "- 未生成订单、纸面目标、active version 或生产配置。",
        "",
        "## 冻结哈希",
        "",
        f"- R608 result：`{payload['metrics']['freeze']['r608_result_sha256']}`",
        f"- R608 preregistration：`{payload['metrics']['freeze']['r608_preregistration_sha256']}`",
        f"- R610 result/prereg/runner：`{payload['metrics']['freeze']['r610_result_sha256']}` / `{payload['metrics']['freeze']['r610_preregistration_sha256']}` / `{payload['metrics']['freeze']['r610_runner_sha256']}`",
        f"- R611 v7 tree：`{payload['metrics']['freeze']['v7_tree_before_append']}`",
        f"- R615 preregistration：`{payload['metrics']['freeze']['preregistration_sha256']}`",
        f"- stop rules：`{payload['metrics']['freeze']['stop_rules_sha256']}`",
        "",
        "## 12-07 日K可得性",
        "",
        f"- 检查状态：`{finality.get('status')}`；可得：`{finality.get('available')}`。",
        f"- 检查时间/收盘边界：`{finality.get('checked_at')}` / `{finality.get('close_at')}`。",
        f"- 原因：{finality.get('reason')}。",
        f"- 只读 kline_sync 探测：`{(payload['metrics']['sync'].get('daily_probe') or {}).get('status')}`；覆盖标的数 `{(payload['metrics']['sync'].get('daily_probe') or {}).get('probe_symbol_count')}`。",
        "",
        "## v7 分区验证",
        "",
        f"- 状态：`{v7.get('status')}`；gate：`{(v7.get('gate') or {}).get('pass')}`。",
    ]
    new_partition = v7.get("new_partition")
    if new_partition:
        lines.extend(
            [
                f"- 12-07 分区：{new_partition.get('rows')} 行 / {new_partition.get('columns')} 列；sha256 `{new_partition.get('sha256')}`。",
                f"- 日度字段非空：{v7['daily_nonnull']['nonnull_cells']} / {v7['daily_nonnull']['total_cells']}，比例 `{v7['daily_nonnull']['nonnull_ratio']}`。",
                f"- scan 45 天 cap：`{v7['scan_cap']['rule_correct']}`。",
            ]
        )
    else:
        lines.append(f"- {v7.get('reason') or '未尝试追加 12-07 分区'}。")
    lines.extend(
        [
            "",
            "## 观察结果",
            "",
            f"- record/revision：`{observation['record_sha256']}` / `{observation['revision']}`。",
            f"- 成分：as_of `{observation['membership_as_of']}`，count=`{observation['membership_count']}`，is_pit=`{observation['membership_is_pit']}`，proxy=`{observation['membership_proxy_used']}`。",
            f"- 目标数：{observation['target_count']} / 10；行业 cap={R608.INDUSTRY_CAP}。",
            f"- 目标：{', '.join(row['symbol'] for row in targets) or '无（data_gap，未评分）'}。",
            f"- 官方 000300.SH 日收益：`{_fmt((observation['benchmark'] or {}).get('daily_return'))}`。",
            f"- 2x NAV / 日超额 / 累计 / 滚动60日：`{_fmt(nav2)}` / `{_fmt(e2.get('daily_excess'))}` / `{_fmt(e2.get('cumulative_excess'))}` / `{_fmt(e2.get('rolling_60d_excess'))}`。",
            f"- 3x NAV / 日超额 / 累计 / 滚动60日：`{_fmt(nav3)}` / `{_fmt(e3.get('daily_excess'))}` / `{_fmt(e3.get('cumulative_excess'))}` / `{_fmt(e3.get('rolling_60d_excess'))}`。",
            f"- 数据失败项：{', '.join(observation['failed_checks']) or '无'}。",
            "",
            "## 账本与停止条件",
            "",
            f"- 账本 records/head：{ledger['record_count']} / `{ledger['last_record_hash']}`。",
            f"- 停止状态：`{stop['state']}`；triggered={stop['triggered']}；连续 data_gap={stop['consecutive_data_gap_sessions']}。",
            f"- 有效独立 OOS 会话：{stop['effective_forward_oos_sessions']}。",
            "- 1 条记录不会触发累计、滚动 60 日、负 60 日块或终局确认条件。",
            "",
            "## 已知限制",
            "",
        ]
    )
    lines.extend(f"- {item}" for item in payload.get("known_limits") or [])
    lines.extend(
        [
            "",
            "## 不能推出的结论",
            "",
            "- 不能把 data_gap 或首日 watch_only 当作策略超额有效或可上线证据。",
            "- 不能把 12-07 当前成分快照代理写成严格 PIT 成分。",
            "- 不能补齐、前向填充或伪造 AH premium 与缺失的日度字段。",
            "- 不能根据本轮生成订单或纸面目标。",
            "",
        ]
    )
    return "\n".join(lines)


def run_shadow_oos_day1(now: datetime | None = None) -> dict[str, Any]:
    prereg, prereg_hash = _load_preregistration()
    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R615 result already published; use preflight")
    current = now or cn_now()
    spec_hash = str(prereg["parameters"]["r608_spec_sha256"])
    paper_before = R608._paper_fingerprint()
    existing_records = R608._read_ledger(ROOT / R608.SHADOW_LEDGER_RELATIVE)
    if any(str(row.get("date")) == OBSERVATION_DATE.isoformat() for row in existing_records):
        raise RuntimeError("R615 2026-12-07 observation already exists before run")
    finality = evaluate_daily_bar_finality(current, OBSERVATION_DATE)
    v7_meta_before = _v7_meta_before_append()
    v7_meta = {**v7_meta_before, "tree_sha256": v7_meta_before["tree_sha256"]}
    if finality["available"]:
        print("R615: running standard daily sync subset", file=sys.stderr, flush=True)
        sync_evidence = _sync_with_standard_pipeline(OBSERVATION_DATE)
        if (
            sync_evidence.get("status") != "completed"
            or not sync_evidence.get("requested_date_available")
            or not sync_evidence.get("local_daily_gate", {}).get("pass")
        ):
            probe = {
                "status": "local_sync_failed",
                "probe_symbol_count": 0,
                "summary": sync_evidence.get("local_daily_gate", {}),
                "errors": list(sync_evidence.get("errors") or []),
            }
            record, v7_verification = _run_unavailable_path(
                prereg=prereg,
                prereg_hash=prereg_hash,
                spec_hash=spec_hash,
                finality=finality,
                probe=probe,
                sync_evidence=sync_evidence,
                existing_records=existing_records,
                paper_before=paper_before,
                v7_meta=v7_meta,
            )
        else:
            print("R615: appending and verifying 2026-12-07 v7 partition", file=sys.stderr, flush=True)
            v7_verification = _append_v7_partition(OBSERVATION_DATE)
            v7_meta = {
                **v7_verification["after"],
                "dataset_id": V7_ID,
                "tree_sha256": v7_verification["after"]["tree_sha256"],
                "last_date": v7_verification["after"]["last_date"],
                "daily_field_count": v7_verification["daily_nonnull"]["daily_field_count"],
                "scan_field_count": v7_verification["new_partition"]["scan_field_count"],
            }
            if not v7_verification["gate"]["pass"]:
                record, v7_verification = _run_unavailable_path(
                    prereg=prereg,
                    prereg_hash=prereg_hash,
                    spec_hash=spec_hash,
                    finality=finality,
                    probe={"status": "v7_gate_failed", "summary": v7_verification["gate"]},
                    sync_evidence=sync_evidence,
                    existing_records=existing_records,
                    paper_before=paper_before,
                    v7_meta=v7_meta,
                )
            else:
                print("R615: building v7 panel and scoring 2026-12-07", file=sys.stderr, flush=True)
                try:
                    record = _build_observed_observation(
                        prereg=prereg,
                        prereg_hash=prereg_hash,
                        spec_hash=spec_hash,
                        sync_evidence=sync_evidence,
                        v7_meta=v7_meta,
                        v7_verification=v7_verification,
                        existing_records=existing_records,
                        paper_before=paper_before,
                    )
                except Exception as exc:  # noqa: BLE001
                    record, v7_verification = _run_unavailable_path(
                        prereg=prereg,
                        prereg_hash=prereg_hash,
                        spec_hash=spec_hash,
                        finality=finality,
                        probe={"status": "observed_path_failed", "error": str(exc)},
                        sync_evidence=sync_evidence,
                        existing_records=existing_records,
                        paper_before=paper_before,
                        v7_meta=v7_meta,
                    )
    else:
        print(
            "R615: daily close is not final; running read-only kline probe",
            file=sys.stderr,
            flush=True,
        )
        probe = _probe_daily_kline_preclose(observation_date=OBSERVATION_DATE, now=current)
        sync_evidence = _blocked_sync_evidence(
            observation_date=OBSERVATION_DATE,
            finality=finality,
            probe=probe,
            errors=[str(finality["reason"])],
        )
        record, v7_verification = _run_unavailable_path(
            prereg=prereg,
            prereg_hash=prereg_hash,
            spec_hash=spec_hash,
            finality=finality,
            probe=probe,
            sync_evidence=sync_evidence,
            existing_records=existing_records,
            paper_before=paper_before,
            v7_meta=v7_meta,
        )

    if record["side_effects"]["paper_path_unchanged"] is not True:
        raise RuntimeError("R615 detected a paper side effect before append")
    appended = R608.append_shadow_observation(ROOT, record)
    stored = appended["record"]
    if stored["date"] != OBSERVATION_DATE.isoformat():
        raise RuntimeError("R615 appended a different date")
    if stored["revision"] != 1:
        raise RuntimeError(f"R615 expected revision 1, got {stored['revision']}")
    field_gate = observation_field_gate(stored)
    if not field_gate["pass"]:
        raise RuntimeError(f"R615 record fields incomplete: {field_gate['missing']}")
    if stored["stop"]["rules"] != R608.frozen_stop_rules():
        raise RuntimeError("R615 stop rules changed after append")
    paper_after = R608._paper_fingerprint()
    if dict(paper_before) != dict(paper_after):
        raise RuntimeError("R615 detected a paper side effect")
    ledger = R608.verify_shadow_ledger(ROOT)
    sync_bytes = (_canonical_text(sync_evidence) + "\n").encode("utf-8")
    v7_bytes = (_canonical_text(v7_verification) + "\n").encode("utf-8")
    payload = _result_payload(
        prereg=prereg,
        prereg_hash=prereg_hash,
        record=stored,
        ledger=ledger,
        sync_evidence=sync_evidence,
        v7_verification=v7_verification,
        paper_before=paper_before,
        paper_after=paper_after,
    )
    if not payload["gate_results"]["process_pass"]:
        raise RuntimeError(
            f"R615 process gate failed: {[k for k,v in payload['gate_results']['checks'].items() if not v]}"
        )
    envelope = ResearchResultEnvelope.model_validate(payload)
    published = publish_research_artifacts(
        DATA,
        preregistration_path=PREREG,
        result=envelope,
        markdown=_result_markdown(payload),
        operation="r615_shadow_oos_day1_published",
        attachments=[
            (SYNC_ATTACHMENT.name, sync_bytes),
            (V7_ATTACHMENT.name, v7_bytes),
        ],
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
    v7_hash = R608.verify_sidecar(V7_ATTACHMENT)
    result = ResearchResultEnvelope.model_validate_json(RESULT.read_bytes())
    errors = validate_result_for_preregistration(
        ResearchPreregistration.model_validate(prereg),
        result,
        preregistration_sha256=prereg_hash,
    )
    observation = result.metrics["observation"]
    record_hash = str(observation["record_sha256"])
    records = R608._read_ledger(ROOT / R608.SHADOW_LEDGER_RELATIVE)
    stored = next((row for row in records if row.get("record_sha256") == record_hash), None)
    if stored is None:
        raise RuntimeError("R615 result observation is not present in the R608 ledger")
    field_gate = observation_field_gate(stored)
    current_v7 = _v7_meta_before_append()
    v7_attachment = json.loads(V7_ATTACHMENT.read_text(encoding="utf-8"))
    if stored["status"] == "observed":
        expected_tree = str(result.metrics["v7"]["after"]["tree_sha256"])
        v7_partition_exists = (
            V7_TIMESERIES / f"date={OBSERVATION_DATE.isoformat()}" / "part.parquet"
        ).is_file()
    else:
        expected_tree = str(result.metrics["v7"]["after"].get("tree_sha256"))
        v7_partition_exists = (
            V7_TIMESERIES / f"date={OBSERVATION_DATE.isoformat()}" / "part.parquet"
        ).is_file()
    checks = {
        "preregistration_valid": not errors,
        "ledger_chain_valid": bool(ledger["valid"]),
        "result_sidecar_valid": result_hash == sha256(RESULT),
        "markdown_sidecar_valid": markdown_hash == sha256(MARKDOWN),
        "sync_sidecar_valid": sync_hash == sha256(SYNC_ATTACHMENT),
        "v7_sidecar_valid": v7_hash == sha256(V7_ATTACHMENT),
        "result_binds_preregistration": not errors,
        "observation_fields_complete": field_gate["pass"],
        "observation_revision_one": int(stored["revision"]) == 1,
        "stop_conditions_frozen": stored["stop"]["rules"] == R608.frozen_stop_rules(),
        "paper_path_unchanged": bool(stored["side_effects"]["paper_path_unchanged"]),
        "output_policy_disabled": (
            result.output_policy.active_version is None
            and result.output_policy.orders_generated is False
            and result.output_policy.paper_target_generated is False
            and result.output_policy.production_enabled is False
        ),
        "runner_hash_matches": prereg["runner_sha256"] == sha256(Path(__file__).resolve()),
        "source_hashes_match": prereg["input_hashes"] == _stable_input_hashes(),
        "v7_current_tree_matches_result": current_v7["tree_sha256"] == expected_tree,
        "v7_attachment_gate_recorded": bool(v7_attachment.get("gate")),
        "independent_oos_judgment_correct": (
            stored["counts_toward_forward_oos"] is True
            if stored["status"] == "observed"
            else stored["counts_toward_forward_oos"] is False
        ),
    }
    if stored["status"] == "data_gap" and result.metrics["daily_bar_availability"]["available"]:
        checks["data_gap_has_explicit_reason"] = bool(
            stored["data_integrity"]["reasons"]
        )
    if not all(checks.values()):
        raise RuntimeError(f"R615 preflight failed: {[k for k,v in checks.items() if not v]}")
    return {
        "valid": True,
        "process_pass": True,
        "checks": checks,
        "preregistration_sha256": prereg_hash,
        "result_sha256": result_hash,
        "markdown_sha256": markdown_hash,
        "sync_evidence_sha256": sync_hash,
        "v7_verification_sha256": v7_hash,
        "daily_bar_available": bool(result.metrics["daily_bar_availability"]["available"]),
        "v7_gate_pass": bool(result.metrics["v7"]["gate"]["pass"]),
        "ledger": {
            "record_count": ledger["record_count"],
            "last_record_hash": ledger["last_record_hash"],
            "ledger_sha256": ledger["ledger_sha256"],
            "head_sha256": ledger["head_sha256"],
        },
        "observation": {
            "date": stored["date"],
            "revision": stored["revision"],
            "status": stored["status"],
            "counts_toward_forward_oos": stored["counts_toward_forward_oos"],
            "record_sha256": stored["record_sha256"],
        },
        "v7_tree_sha256": expected_tree,
        "v7_partition_exists": v7_partition_exists,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("freeze", help="freeze R615 preregistration and membership proxy")
    subparsers.add_parser("run", help="append the 2026-12-07 shadow observation")
    subparsers.add_parser("preflight", help="verify frozen research, ledger and artifacts")
    args = parser.parse_args(argv)
    if args.command == "freeze":
        output = {"preregistration": freeze_preregistration().relative_to(ROOT).as_posix()}
        output.update(verify_preregistration())
    elif args.command == "run":
        output = run_shadow_oos_day1()
    else:
        output = preflight()
    print(json.dumps(output, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
