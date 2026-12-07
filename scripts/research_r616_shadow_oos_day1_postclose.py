#!/usr/bin/env python3
"""R616: post-close retry of the first independent OOS day observation.

R615 ran before the 15:00 Asia/Shanghai close and fail-closed with a
revision-1 data_gap.  R616 runs after the close, reuses the published R615
probe/sync, v7 append, panel and record builders, and appends revision 2 only
when the final daily session is available.  The R608 ledger keeps both
revisions; no published runner or result is modified.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import signal
import sys
import tempfile
import time
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.factor_research.ledger import ResearchLedger  # noqa: E402
from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
    validate_result_for_preregistration,
)
from app.market_time import cn_now  # noqa: E402

RESEARCH_TYPE = "non_return_research"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/"
    "r616_shadow_oos_day1_postclose_preregistration.json"
)

RESEARCH_ID = "R616"
RUNNER = "scripts/research_r616_shadow_oos_day1_postclose.py"
DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r616_shadow_oos_day1_postclose_result.json"
MARKDOWN = RESEARCH / "r616_shadow_oos_day1_postclose_result.md"
SYNC_ARTIFACT = RESEARCH / "r616_shadow_oos_day1_postclose_sync_evidence.json"
V7_ARTIFACT = RESEARCH / "r616_shadow_oos_day1_postclose_v7_verification.json"
SNAPSHOT_DIR = RESEARCH / "r616_shadow_oos_day1_postclose_snapshots"

OBSERVATION_DATE = date(2026, 12, 7)
FORMAL_FORWARD_OOS_START = date(2026, 12, 7)
DAILY_CLOSE = "15:00 Asia/Shanghai"
EXPECTED_PARTITION_ROWS = 459
EXPECTED_PARTITION_COLUMNS = 112
EXPECTED_DAILY_FIELDS = 96
EXPECTED_SCAN_FIELDS = 15
SCAN_CAP_DAYS = 45
SYNC_MAX_ATTEMPTS = 3
SYNC_RETRY_INTERVAL_SECONDS = 60
SYNC_ATTEMPT_DEADLINE_SECONDS = 120

R615_RUNNER = ROOT / "scripts/research_r615_shadow_oos_day1.py"
R615_PREREG = RESEARCH / "r615_shadow_oos_day1_preregistration.json"
R615_RESULT = RESEARCH / "r615_shadow_oos_day1_result.json"
R615_SYNC = RESEARCH / "r615_shadow_oos_day1_sync_evidence.json"
R615_V7 = RESEARCH / "r615_shadow_oos_day1_v7_verification.json"
R615_MEMBERSHIP = (
    RESEARCH / "r615_shadow_oos_day1_inputs" / "current_members_2026-12-07_proxy.json"
)
R615_REVISION1_RECORD = (
    RESEARCH / "r608_forward_oos_shadow_v3" / "daily" / "2026-12-07.json"
)

EXPECTED_R615_RUNNER_SHA256 = (
    "7572a09a660486b6700688168c70c05f5e73158f1c55b7c631606e02444e294a"
)
EXPECTED_R615_PREREG_SHA256 = (
    "1a814cdd81cc70a6e3733eef08f5273b75844b28378a0f0669e36948e949f602"
)
EXPECTED_R615_RESULT_SHA256 = (
    "80e8ac05ec39df2ab76b8ad046ff9456f7feab97e1fe2ccc9487a59e792f491b"
)
EXPECTED_R615_SYNC_SHA256 = (
    "755ec428a8e5f5f315ce1263d3c5308e8227334e11bfccc95842230af964d181"
)
EXPECTED_R615_V7_SHA256 = (
    "8ca143aa16044612fe93c606499a240abd27b5d138078417f21d63e9d955424a"
)
EXPECTED_R615_MEMBERSHIP_SHA256 = (
    "7e9a507e11379f94c26a11b401c781d806e3d67d1bbd1888007b1b4c14a2c990"
)
EXPECTED_R615_REVISION1_RECORD_FILE_SHA256 = (
    "28691208d8cab4ad3d6aeaaf1fa23f75b3a8dcbbc07e71d6ff2451f75aa2bebd"
)
EXPECTED_R615_REVISION1_RECORD_HASH = (
    "100c7ca00a16124385d46ca7e63f79d2e58ac17ec5222b97ee3904b53fbed508"
)

EXPECTED_R608_RESULT_SHA256 = (
    "851bb1ec2e8da4c0129b74c9c18cb6e923699e2fe5db70072b66665cc2e7d163"
)
EXPECTED_R608_PREREG_SHA256 = (
    "eeab3fb9a65fb6a0500b526a8dd94b0eed96a45e4300c1288d7291e27e478d67"
)
EXPECTED_R608_RUNNER_SHA256 = (
    "716e57e7421fbb7cd364b05ca4fef65bc2be09e9feeb645cf9b3cfab829e1e9b"
)
EXPECTED_R608_SPEC_SHA256 = (
    "20a485fdb5a27c155527011108b2c030ac86c84dcb3fc3de28e774bae6270a50"
)
EXPECTED_R608_STOP_RULES_SHA256 = (
    "a53f1ca46a26fa9ebaac9852ab74529da5fd50d4bff8f8b4083040cc3c37e999"
)

EXPECTED_R611_RESULT_SHA256 = (
    "4927ff7c43079b5302aea2b9bb88e9255e04becd6bd51d70e32d611f6bc0cce9"
)
EXPECTED_R611_PREREG_SHA256 = (
    "63ae562de48588bf01078906c8574c7775ed8d1c3dc5f54257208e29f0652012"
)
EXPECTED_R611_RUNNER_SHA256 = (
    "1602be3b04752812edb495a64703a9a427db5d866e745b7fe1dfff9c50c50017"
)

EXPECTED_R610_RESULT_SHA256 = (
    "41bef3b6efbe8f139eb649da0b14b447a1a91569cdad13388c525c625b59b43c"
)
EXPECTED_R610_PREREG_SHA256 = (
    "0289dc3a7cf5f55fc1c60ef7df1f40489528cbd98bc1f0613347f1b04046f42e"
)
EXPECTED_R610_RUNNER_SHA256 = (
    "8f5c62f0dd3a06ee21569da8d9f984bca6668af1fe91c2d790a655f31532a4b8"
)

EXPECTED_V7_CONFIG_SHA256 = (
    "cfb9b88b1ca7fea1ec72986431b8b164cea5483c82ae2507ed5000a93a5d2bc9"
)
EXPECTED_V7_TREE_BEFORE_SHA256 = (
    "4a398d28ef4819f988ebc5bca01568b4bdd9e949414bead4c96ea3036ee7c408"
)
EXPECTED_V7_LAST_DATE_BEFORE = date(2026, 12, 4)
EXPECTED_V7_PARTITION_COUNT_BEFORE = 2164

EXPECTED_LEDGER_SHA256 = (
    "02a9060a99709ef7b32b9e7f8ed359d7e61045b6c4160545bf1fe2a6392a9def"
)
EXPECTED_LEDGER_HEAD_SHA256 = (
    "b6868fa50d7ccceffce4912844df99b72cdb3e544906efbc5d3bf006015e9ab9"
)
EXPECTED_LEDGER_RECORD_COUNT = 5
EXPECTED_LEDGER_LAST_RECORD_SHA256 = EXPECTED_R615_REVISION1_RECORD_HASH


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


R615 = _load_module("research_r615_shadow_oos_day1", "research_r615_shadow_oos_day1.py")
R608 = R615.R608
R610 = R615.R610
R611 = R615.R611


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


def _tree_hash_with_new_partition(
    root: Path, *, partition_date: date, partition_sha256: str
) -> str:
    digest = hashlib.sha256()
    for path in sorted(Path(root).glob("date=*/part.parquet")):
        digest.update(path.parent.name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(sha256(path).encode("ascii"))
        digest.update(b"\n")
    digest.update(f"date={partition_date.isoformat()}".encode())
    digest.update(b"\0")
    digest.update(partition_sha256.encode("ascii"))
    digest.update(b"\n")
    return digest.hexdigest()


def _v7_meta_through(max_date: date) -> dict[str, Any]:
    paths = sorted(
        path
        for path in R615.V7_TIMESERIES.glob("date=*/part.parquet")
        if date.fromisoformat(path.parent.name.removeprefix("date=")) <= max_date
    )
    if not paths:
        raise FileNotFoundError(R615.V7_TIMESERIES)
    digest = hashlib.sha256()
    for path in paths:
        digest.update(path.parent.name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(sha256(path).encode("ascii"))
        digest.update(b"\n")
    days = [
        date.fromisoformat(path.parent.name.removeprefix("date=")) for path in paths
    ]
    return {
        "dataset_id": R615.V7_ID,
        "root": R615.V7_ROOT.relative_to(ROOT).as_posix(),
        "config_sha256": sha256(R615.V7_CONFIG),
        "tree_sha256": digest.hexdigest(),
        "partition_count": len(paths),
        "first_date": days[0].isoformat(),
        "last_date": days[-1].isoformat(),
        "new_partition_dates": [day.isoformat() for day in days[-2:]],
    }


def _stable_input_hashes() -> dict[str, str]:
    return {
        "r608_result": sha256(R615.R608_RESULT),
        "r608_preregistration": sha256(R615.R608_PREREG),
        "r608_runner": sha256(R615.R608_RUNNER),
        "r608_spec": sha256(R615.R608_SPEC),
        "r610_result": sha256(R615.R610_RESULT),
        "r610_preregistration": sha256(R615.R610_PREREG),
        "r610_runner": sha256(R615.R610_RUNNER),
        "r611_result": sha256(R615.R611_RESULT),
        "r611_preregistration": sha256(R615.R611_PREREG),
        "r611_runner": sha256(R615.R611_RUNNER),
        "r615_result": sha256(R615_RESULT),
        "r615_preregistration": sha256(R615_PREREG),
        "r615_runner": sha256(R615_RUNNER),
        "r615_sync_evidence": sha256(R615_SYNC),
        "r615_v7_verification": sha256(R615_V7),
        "r615_revision1_record": sha256(R615_REVISION1_RECORD),
        "frozen_membership_proxy": sha256(R615_MEMBERSHIP),
        "v7_config": sha256(R615.V7_CONFIG),
        "stop_rules": _hash_json(R608.frozen_stop_rules()),
    }


def _verify_upstream_hashes() -> None:
    expected_files = {
        R615_RUNNER: EXPECTED_R615_RUNNER_SHA256,
        R615_PREREG: EXPECTED_R615_PREREG_SHA256,
        R615_RESULT: EXPECTED_R615_RESULT_SHA256,
        R615_SYNC: EXPECTED_R615_SYNC_SHA256,
        R615_V7: EXPECTED_R615_V7_SHA256,
        R615_MEMBERSHIP: EXPECTED_R615_MEMBERSHIP_SHA256,
        R615_REVISION1_RECORD: EXPECTED_R615_REVISION1_RECORD_FILE_SHA256,
        R615.R608_RESULT: EXPECTED_R608_RESULT_SHA256,
        R615.R608_PREREG: EXPECTED_R608_PREREG_SHA256,
        R615.R608_RUNNER: EXPECTED_R608_RUNNER_SHA256,
        R615.R608_SPEC: EXPECTED_R608_SPEC_SHA256,
        R615.R610_RESULT: EXPECTED_R610_RESULT_SHA256,
        R615.R610_PREREG: EXPECTED_R610_PREREG_SHA256,
        R615.R610_RUNNER: EXPECTED_R610_RUNNER_SHA256,
        R615.R611_RESULT: EXPECTED_R611_RESULT_SHA256,
        R615.R611_PREREG: EXPECTED_R611_PREREG_SHA256,
        R615.R611_RUNNER: EXPECTED_R611_RUNNER_SHA256,
        R615.V7_CONFIG: EXPECTED_V7_CONFIG_SHA256,
    }
    for path, expected in expected_files.items():
        if not path.is_file():
            raise FileNotFoundError(path)
        if sha256(path) != expected:
            raise RuntimeError(f"R616 frozen upstream hash changed: {path}")
        sidecar = path.with_name(path.name + ".sha256")
        if sidecar.is_file():
            R608.verify_sidecar(path)
    if _hash_json(R608.frozen_stop_rules()) != EXPECTED_R608_STOP_RULES_SHA256:
        raise RuntimeError("R616 frozen R608 stop rules changed")
    before = _v7_meta_through(EXPECTED_V7_LAST_DATE_BEFORE)
    if before["tree_sha256"] != EXPECTED_V7_TREE_BEFORE_SHA256:
        raise RuntimeError("R616 v7 prefix tree changed")
    if before["partition_count"] != EXPECTED_V7_PARTITION_COUNT_BEFORE:
        raise RuntimeError("R616 v7 prefix partition count changed")


def _verify_initial_ledger() -> tuple[dict[str, Any], list[dict[str, Any]]]:
    ledger = R608.verify_shadow_ledger(ROOT)
    records = R608._read_ledger(ROOT / R608.SHADOW_LEDGER_RELATIVE)
    if ledger["record_count"] != EXPECTED_LEDGER_RECORD_COUNT:
        raise RuntimeError("R616 must start from R608 ledger record count 5")
    if ledger["ledger_sha256"] != EXPECTED_LEDGER_SHA256:
        raise RuntimeError("R616 start ledger sidecar changed")
    if ledger["head_sha256"] != EXPECTED_LEDGER_HEAD_SHA256:
        raise RuntimeError("R616 start ledger head changed")
    if ledger["last_record_hash"] != EXPECTED_LEDGER_LAST_RECORD_SHA256:
        raise RuntimeError("R616 start ledger tail changed")
    if len(records) != EXPECTED_LEDGER_RECORD_COUNT:
        raise RuntimeError("R616 start ledger record length changed")
    revision1 = records[-1]
    if (
        revision1.get("date") != OBSERVATION_DATE.isoformat()
        or revision1.get("research_id") != "R615"
        or int(revision1.get("revision") or 0) != 1
        or revision1.get("status") != "data_gap"
        or revision1.get("counts_toward_forward_oos") is not False
    ):
        raise RuntimeError("R616 expected the R615 2026-12-07 revision-1 data_gap")
    return ledger, records


def _membership_gate() -> dict[str, Any]:
    payload = json.loads(R615_MEMBERSHIP.read_text(encoding="utf-8"))
    if int(payload.get("count") or 0) != 300:
        raise RuntimeError("R616 membership proxy must contain 300 names")
    gate = R615.membership_proxy_gate(payload, now=cn_now())
    if not gate["proxy_acceptable"]:
        raise RuntimeError(f"R616 membership proxy is not acceptable: {gate}")
    return gate


def _predict_v7_after_append() -> dict[str, Any]:
    before = _v7_meta_through(EXPECTED_V7_LAST_DATE_BEFORE)
    if before["tree_sha256"] != EXPECTED_V7_TREE_BEFORE_SHA256:
        raise RuntimeError("R616 v7 tree changed before post-close prediction")
    rows, row_validation, scan_status = R615._build_v7_rows_for_day(OBSERVATION_DATE)
    daily_fields, scan_fields = R611._classify_fields()
    if row_validation["daily_field_count"] != EXPECTED_DAILY_FIELDS:
        raise RuntimeError("R616 predicted daily field count changed")
    if row_validation["scan_field_count"] != EXPECTED_SCAN_FIELDS:
        raise RuntimeError("R616 predicted scan field count changed")
    partition = rows.filter(pl.col("date") == OBSERVATION_DATE).sort("symbol")
    if partition.height != EXPECTED_PARTITION_ROWS:
        raise RuntimeError(
            f"R616 predicted 12-07 partition has {partition.height} rows"
        )
    part = partition.drop("date")
    builder = R611._load_module("build_alt_factor_data", "build_alt_factor_data.py")
    with tempfile.TemporaryDirectory(prefix="r616-v7-predict-") as raw:
        tmp = Path(raw)
        paths = [
            tmp / "attempt-a" / "date=2026-12-07" / "part.parquet",
            tmp / "attempt-b" / "date=2026-12-07" / "part.parquet",
        ]
        for path in paths:
            path.parent.mkdir(parents=True, exist_ok=False)
            builder.atomic_write_parquet(part, path)
        hashes = [sha256(path) for path in paths]
        if hashes[0] != hashes[1]:
            raise RuntimeError("R616 prospective parquet bytes are not deterministic")
        frame = pl.read_parquet(paths[0])
        if frame.width != EXPECTED_PARTITION_COLUMNS:
            raise RuntimeError("R616 predicted partition width changed")
        expected_schema = pl.read_parquet(
            sorted(R615.V5_TIMESERIES.glob("date=*/part.parquet"))[-1]
        ).schema
        if frame.schema != expected_schema:
            raise RuntimeError("R616 predicted partition schema differs from v5")
        partition_sha256 = hashes[0]
    tree_after = _tree_hash_with_new_partition(
        R615.V7_TIMESERIES,
        partition_date=OBSERVATION_DATE,
        partition_sha256=partition_sha256,
    )
    daily_summary = R615.v7_daily_nonnull_summary(
        row_validation["daily_nonnull_counts"], row_count=EXPECTED_PARTITION_ROWS
    )
    fake_after = {
        "tree_sha256": tree_after,
        "last_date": OBSERVATION_DATE.isoformat(),
        "partition_count": EXPECTED_V7_PARTITION_COUNT_BEFORE + 1,
    }
    v7_validation = R611._v7_validation_record(
        {
            **fake_after,
            "new_partitions": [
                {
                    "date": OBSERVATION_DATE.isoformat(),
                    "sha256": partition_sha256,
                    "rows": EXPECTED_PARTITION_ROWS,
                    "columns": EXPECTED_PARTITION_COLUMNS,
                    "daily_field_count": len(daily_fields),
                    "scan_field_count": len(scan_fields),
                }
            ],
        },
        row_validation,
        scan_status,
    )
    return {
        "status": "predicted",
        "tree_before": before["tree_sha256"],
        "tree_after": tree_after,
        "partition_count_after": before["partition_count"] + 1,
        "partition_sha256": partition_sha256,
        "rows": EXPECTED_PARTITION_ROWS,
        "columns": EXPECTED_PARTITION_COLUMNS,
        "daily_field_count": len(daily_fields),
        "scan_field_count": len(scan_fields),
        "daily_nonnull": daily_summary,
        "scan_cap_rule_correct": bool(v7_validation["scan_cap_rule_correct"]),
        "scan_status": list(scan_status),
    }


def _daily_sync_ready(sync: Mapping[str, Any]) -> bool:
    required_steps = (
        "sync_kline_daily",
        "compute_enriched",
        "sync_index_daily",
        "sync_hs300_current",
    )
    steps = sync.get("steps") or {}
    steps_complete = all(
        (steps.get(name) or {}).get("status") == "completed"
        for name in required_steps
    )
    return bool(
        sync.get("requested_date_available")
        and (sync.get("local_daily_gate") or {}).get("pass")
        and steps_complete
    )


class _SyncAttemptDeadlineExceeded(BaseException):
    pass


def _failed_sync_evidence(
    observation_date: date, *, reason: str, phase: str
) -> dict[str, Any]:
    before = R610._source_snapshot(ROOT)
    gate = R615._local_daily_gate(observation_date)
    after = R610._source_snapshot(ROOT)
    return {
        "requested_date": observation_date.isoformat(),
        "resolved_observation_date": observation_date.isoformat(),
        "status": "failed",
        "errors": [reason],
        "steps": {},
        "before": before,
        "after": after,
        "requested_date_available": bool(gate.get("pass")),
        "fallback_used": False,
        "fallback_reason": None,
        "local_daily_gate": gate,
        "persist_sync_skipped": False,
        "sync_phase": phase,
        "sync_attempt_deadline_seconds": SYNC_ATTEMPT_DEADLINE_SECONDS,
        "completed_at": _now(),
    }


def _sync_attempt_with_deadline(
    observation_date: date, *, phase: str
) -> dict[str, Any]:
    def _raise_deadline(_signum, _frame):
        raise _SyncAttemptDeadlineExceeded(
            f"standard sync attempt exceeded {SYNC_ATTEMPT_DEADLINE_SECONDS}s"
        )

    old_handler = signal.signal(signal.SIGALRM, _raise_deadline)
    signal.alarm(SYNC_ATTEMPT_DEADLINE_SECONDS)
    try:
        return R615._sync_with_standard_pipeline(observation_date)
    except _SyncAttemptDeadlineExceeded as exc:
        return _failed_sync_evidence(
            observation_date, reason=str(exc), phase=phase
        )
    except Exception as exc:  # noqa: BLE001
        return _failed_sync_evidence(
            observation_date,
            reason=f"standard sync attempt failed: {exc}",
            phase=phase,
        )
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old_handler)


def _sync_with_postclose_retry(
    observation_date: date, *, phase: str
) -> dict[str, Any]:
    attempts: list[dict[str, Any]] = []
    final_sync: dict[str, Any] = {}
    for attempt in range(1, SYNC_MAX_ATTEMPTS + 1):
        print(
            f"R616 {phase}: standard daily sync attempt {attempt}/{SYNC_MAX_ATTEMPTS}",
            file=sys.stderr,
            flush=True,
        )
        try:
            sync = _sync_attempt_with_deadline(
                observation_date, phase=phase
            )
        except Exception as exc:  # noqa: BLE001
            sync = {
                "status": "failed",
                "requested_date": observation_date.isoformat(),
                "requested_date_available": False,
                "errors": [f"sync exception: {exc}"],
                "steps": {},
                "local_daily_gate": {"pass": False, "daily_rows": 0},
            }
        final_sync = dict(sync)
        gate = sync.get("local_daily_gate") or {}
        attempts.append(
            {
                "attempt": attempt,
                "status": sync.get("status"),
                "requested_date_available": bool(
                    sync.get("requested_date_available")
                ),
                "local_daily_gate_pass": bool(gate.get("pass")),
                "daily_rows": int(gate.get("daily_rows") or 0),
                "errors": list(sync.get("errors") or []),
            }
        )
        if _daily_sync_ready(sync):
            break
        if attempt < SYNC_MAX_ATTEMPTS:
            print(
                "R616: 2026-12-07 daily rows are not ready; retrying in "
                f"{SYNC_RETRY_INTERVAL_SECONDS}s",
                file=sys.stderr,
                flush=True,
            )
            time.sleep(SYNC_RETRY_INTERVAL_SECONDS)
    final_sync["r616_retry"] = {
        "phase": phase,
        "max_attempts": SYNC_MAX_ATTEMPTS,
        "interval_seconds": SYNC_RETRY_INTERVAL_SECONDS,
        "attempt_count": len(attempts),
        "ready": _daily_sync_ready(final_sync),
        "attempts": attempts,
    }
    return final_sync


def _freeze_data_readiness() -> dict[str, Any]:
    current = cn_now()
    finality = R615.evaluate_daily_bar_finality(current, OBSERVATION_DATE)
    local_gate = R615._local_daily_gate(OBSERVATION_DATE)
    out: dict[str, Any] = {
        "checked_at": current.isoformat(timespec="seconds"),
        "daily_bar_availability": finality,
        "local_daily_gate": local_gate,
        "probe": None,
        "standard_sync": None,
        "v7_prediction": None,
        "ready": False,
        "reason": None,
        "policy": "freeze is read-only; run performs the bounded standard sync",
    }
    if not finality["available"]:
        out["reason"] = str(finality["reason"])
        return out
    print("R616 freeze: probing the post-close daily session", file=sys.stderr, flush=True)
    out["probe"] = R615._probe_daily_kline_preclose(
        observation_date=OBSERVATION_DATE, now=current
    )
    if not local_gate["pass"]:
        out["reason"] = (
            "freeze observed no final 2026-12-07 local daily/enriched/index session; "
            "run will probe and attempt the bounded standard sync"
        )
        return out
    out["v7_prediction"] = _predict_v7_after_append()
    out["ready"] = bool(
        out["v7_prediction"]["daily_field_count"] == EXPECTED_DAILY_FIELDS
        and out["v7_prediction"]["scan_field_count"] == EXPECTED_SCAN_FIELDS
        and out["v7_prediction"]["scan_cap_rule_correct"]
    )
    if not out["ready"]:
        out["reason"] = "prospective v7 partition did not pass field/scan gates"
    return out

def _standard_validation_receipt() -> dict[str, Any]:
    return R615._standard_validation_receipt()


def freeze_preregistration() -> Path:
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        verify_preregistration()
        return PREREG
    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R616 result exists before preregistration")
    _verify_upstream_hashes()
    ledger, _records = _verify_initial_ledger()
    membership_gate = _membership_gate()
    readiness = _freeze_data_readiness()
    prediction = readiness.get("v7_prediction") or {}
    standard_validation = {
        "suite_version": "v1",
        "gbm": {
            "required": False,
            "status": "not_applicable",
            "reason": "Non-return independent post-close shadow observation.",
        },
        "parameter_mc": {
            "required": False,
            "status": "not_applicable",
            "reason": "Frozen R578/R577A parameters and cost axes; no search.",
        },
    }
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": (
            "After the 15:00 Asia/Shanghai close, does 2026-12-07 become a final "
            "daily session whose appended v7 partition supports the first independent "
            "forward-OOS shadow observation when R615 revision 1 was a data_gap?"
        ),
        "hypothesis": (
            "If final post-close daily data and the 459-row v7 partition pass the frozen "
            "row, field, scan-cap, membership-proxy and paper-unchanged gates, then R616 "
            "revision 2 is observed, counts toward the independent OOS window, and carries "
            "ten industry-capped targets without changing R615 history."
        ),
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "data_source": "project_local_hs300_v7_daily_incremental_postclose",
        "input_hashes": _stable_input_hashes(),
        "parameters": {
            "classification": "independent_forward_oos_shadow_day1_postclose_revision2",
            "source_research_id": "R615",
            "prior_revision": 1,
            "prior_revision_status": "data_gap",
            "prior_revision_record_sha256": EXPECTED_R615_REVISION1_RECORD_HASH,
            "daily_append_runner": "R610",
            "incremental_data_runner": "R611",
            "observation_date": OBSERVATION_DATE.isoformat(),
            "formal_forward_oos_start": FORMAL_FORWARD_OOS_START.isoformat(),
            "daily_close": DAILY_CLOSE,
            "expected_partition_rows": EXPECTED_PARTITION_ROWS,
            "expected_partition_columns": EXPECTED_PARTITION_COLUMNS,
            "expected_daily_fields": EXPECTED_DAILY_FIELDS,
            "expected_scan_fields": EXPECTED_SCAN_FIELDS,
            "scan_cap_days": SCAN_CAP_DAYS,
            "membership_policy": "frozen_current_official_snapshot_proxy_non_strict_pit",
            "membership_required_count": 300,
            "membership_ttl_hours": 6,
            "membership_gate": membership_gate,
            "industry_cap": R608.INDUSTRY_CAP,
            "max_positions": R608.MAX_POSITIONS,
            "entry_score": R608.ENTRY_SCORE,
            "top_rank": R608.TOP_RANK,
            "v7_dataset_id": R615.V7_ID,
            "v7_tree_before_append": EXPECTED_V7_TREE_BEFORE_SHA256,
            "v7_tree_after_append": prediction.get("tree_after"),
            "v7_partition_sha256_expected": prediction.get("partition_sha256"),
            "v7_partition_count_before": EXPECTED_V7_PARTITION_COUNT_BEFORE,
            "v7_last_date_before": EXPECTED_V7_LAST_DATE_BEFORE.isoformat(),
            "v7_last_date_after_append": (
                OBSERVATION_DATE.isoformat() if prediction else None
            ),
            "v7_prediction": prediction or None,
            "freeze_readiness": readiness,
            "r608_result_sha256": EXPECTED_R608_RESULT_SHA256,
            "r608_preregistration_sha256": EXPECTED_R608_PREREG_SHA256,
            "r608_runner_sha256": EXPECTED_R608_RUNNER_SHA256,
            "r608_spec_sha256": EXPECTED_R608_SPEC_SHA256,
            "r611_result_sha256": EXPECTED_R611_RESULT_SHA256,
            "r611_preregistration_sha256": EXPECTED_R611_PREREG_SHA256,
            "r611_runner_sha256": EXPECTED_R611_RUNNER_SHA256,
            "r615_result_sha256": EXPECTED_R615_RESULT_SHA256,
            "r615_preregistration_sha256": EXPECTED_R615_PREREG_SHA256,
            "r615_runner_sha256": EXPECTED_R615_RUNNER_SHA256,
            "stop_rules_sha256": EXPECTED_R608_STOP_RULES_SHA256,
            "stop_rules": R608.frozen_stop_rules(),
            "standard_validation": standard_validation,
            "ledger_start": {
                "record_count": ledger["record_count"],
                "last_record_hash": ledger["last_record_hash"],
                "ledger_sha256": ledger["ledger_sha256"],
                "head_sha256": ledger["head_sha256"],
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
            "revision_history_required": [1, 2],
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
            "postclose_15_00": True,
            "daily_bar_final": True,
            "v7_partition_459": True,
            "v7_daily_fields_96": True,
            "scan_cap_45d": True,
            "ledger_hash_chain_valid": True,
            "paper_path_unchanged": True,
            "revision_history_preserved": True,
            "independent_oos_start": FORMAL_FORWARD_OOS_START.isoformat(),
            "data_gap_is_fail_closed": True,
        },
        "falsification_checks": [
            "an intraday or non-final 2026-12-07 row is never promoted to observed",
            "daily sync failure appends revision 2 as data_gap with counts_toward_forward_oos=false",
            "revision 1 remains immutable and revision 2 is the latest same-day state",
            "the 2026-12-07 partition must contain 459 rows, 112 columns and 96 daily fields",
            "the v7 prefix through 2026-12-04 is never rewritten",
            "the committed post-close v7 tree must equal the runtime tree after append",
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
        raise RuntimeError("R616 runner hash no longer matches preregistration")
    expected_inputs = payload.get("input_hashes") or {}
    current = _stable_input_hashes()
    for name, digest in expected_inputs.items():
        if current.get(name) != digest:
            raise RuntimeError(f"R616 preregistration input hash mismatch: {name}")
    if payload["parameters"]["stop_rules"] != R608.frozen_stop_rules():
        raise RuntimeError("R616 frozen stop rules changed")
    return payload, prereg_hash


def verify_preregistration() -> dict[str, Any]:
    payload, digest = _load_preregistration()
    ledger, records = _verify_initial_ledger()
    return {
        "research_id": payload["research_id"],
        "research_type": payload["research_type"],
        "preregistration_sha256": digest,
        "runner_sha256": payload["runner_sha256"],
        "v7_tree_before_append": payload["parameters"]["v7_tree_before_append"],
        "v7_tree_after_append": payload["parameters"]["v7_tree_after_append"],
        "r615_stop_rules_sha256": payload["parameters"]["stop_rules_sha256"],
        "ledger": {
            "record_count": ledger["record_count"],
            "last_record_hash": ledger["last_record_hash"],
            "ledger_sha256": ledger["ledger_sha256"],
            "head_sha256": ledger["head_sha256"],
        },
        "prior_revision": records[-1].get("revision"),
        "prior_revision_status": records[-1].get("status"),
    }


def _known_limits(status: str) -> list[str]:
    limits = [
        "R616 是独立 OOS 第 1 日；单日记录不能确认收益、Sharpe 或可上线性。",
        "冻结确认门槛为 1,900-4,400 个有效会话；当前累计有效会话最多为 1。",
        "AH premium 仍 blocked，沿用最后有效 scan 后不再捏造或前向填充。",
        "2026-12-07 成分使用当前官方 300 名单的非严格 PIT 当前快照代理。",
        "行业分类是冻结的当前映射，不是历史 PIT 行业版本。",
        "ETF 份额变化和北向日度因子在无 v7 源时可为 null。",
        "不生成订单、纸面目标、active version 或生产配置。",
    ]
    if status == "data_gap":
        limits.insert(
            0,
            "2026-12-07 revision 2 仍为 data_gap，不推进独立 OOS 有效窗口。",
        )
    return limits


def _empty_metrics(reason: str) -> dict[str, Any]:
    return {
        "daily_return": None,
        "daily_excess": None,
        "cumulative_excess": None,
        "rolling_60d_excess": None,
        "rolling_60d_status": "not_computable",
        "reason": reason,
    }


def _empty_v7_verification(
    *, reason: str, v7_before: Mapping[str, Any]
) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "dataset_id": R615.V7_ID,
        "generated_at": _now(),
        "status": "not_attempted",
        "reason": reason,
        "before": dict(v7_before),
        "after": dict(v7_before),
        "new_partition": None,
        "daily_nonnull": None,
        "scan_cap": None,
        "gate": {
            "pass": False,
            "checks": {"daily_bar_final": False, "partition_written": False},
        },
    }


def _data_gap_record(
    *,
    prereg: Mapping[str, Any],
    prereg_hash: str,
    spec_hash: str,
    finality: Mapping[str, Any],
    probe: Mapping[str, Any],
    sync_evidence: Mapping[str, Any],
    v7_before: Mapping[str, Any],
    v7_verification: Mapping[str, Any],
    existing_records: Sequence[Mapping[str, Any]],
    reasons: Sequence[str],
) -> dict[str, Any]:
    record = R615.build_data_gap_observation(
        observation_date=OBSERVATION_DATE,
        reasons=reasons,
        finality=finality,
        probe=probe,
        membership=R615._membership_from_frozen(),
        v7_meta=v7_before,
        existing_records=existing_records,
        preregistration_sha256=prereg_hash,
        spec_sha256=spec_hash,
        runner_sha256=sha256(Path(__file__).resolve()),
    )
    record["research_id"] = RESEARCH_ID
    record["observation_basis"] = "v7_daily_independent_oos_postclose_revision2"
    record["counts_toward_forward_oos"] = False
    record["prior_revision"] = 1
    record["prior_revision_status"] = "data_gap"
    record["prior_record_sha256"] = EXPECTED_R615_REVISION1_RECORD_HASH
    record["data_integrity"]["checks"]["prior_revision_data_gap"] = True
    record["data_integrity"]["checks"]["revision2_required"] = True
    record["v7_incremental"] = {
        "dataset_id": R615.V7_ID,
        "status": str(v7_verification.get("status") or "not_attempted"),
        "reason": str(v7_verification.get("reason") or ""),
        "partition_verified": bool((v7_verification.get("gate") or {}).get("pass")),
        "tree_before": (v7_verification.get("before") or {}).get("tree_sha256"),
        "tree_after": (v7_verification.get("after") or {}).get("tree_sha256"),
        "new_partition": v7_verification.get("new_partition"),
        "daily_nonnull": v7_verification.get("daily_nonnull"),
        "scan_cap": v7_verification.get("scan_cap"),
    }
    record["macro"]["reason"] = str(
        v7_verification.get("reason") or "post-close v7 verification was not attempted"
    )
    record["known_limits"] = _known_limits("data_gap")
    record["created_at"] = _now()
    record["stop"] = R610.evaluate_stop_conditions(
        R610._latest_revision_records([*existing_records, record]), record
    )
    return record


def _normalize_v7_verification(
    verification: Mapping[str, Any], prereg: Mapping[str, Any]
) -> dict[str, Any]:
    out = dict(verification)
    out["research_id"] = RESEARCH_ID
    out["generated_at"] = _now()
    out["preregistration_tree_after_append"] = prereg["parameters"][
        "v7_tree_after_append"
    ]
    out["preregistration_partition_sha256"] = prereg["parameters"][
        "v7_partition_sha256_expected"
    ]
    if not (out.get("gate") or {}).get("pass"):
        return out
    actual_tree = str((out.get("after") or {}).get("tree_sha256"))
    expected_tree = prereg["parameters"]["v7_tree_after_append"]
    if expected_tree and actual_tree != expected_tree:
        raise RuntimeError(
            "R616 actual v7 tree after append differs from preregistration"
        )
    expected_partition = prereg["parameters"]["v7_partition_sha256_expected"]
    actual_partition = str((out.get("new_partition") or {}).get("sha256"))
    if expected_partition and actual_partition != expected_partition:
        raise RuntimeError(
            "R616 actual 12-07 v7 partition hash differs from preregistration"
        )
    return out


def _verify_existing_v7_partition(prereg: Mapping[str, Any]) -> dict[str, Any]:
    target = (
        R615.V7_TIMESERIES
        / f"date={OBSERVATION_DATE.isoformat()}"
        / "part.parquet"
    )
    if not target.is_file():
        raise FileNotFoundError(target)
    rows, row_validation, scan_status = R615._build_v7_rows_for_day(OBSERVATION_DATE)
    expected_part = rows.filter(pl.col("date") == OBSERVATION_DATE).sort("symbol").drop("date")
    actual_part = pl.read_parquet(target)
    if not actual_part.equals(expected_part):
        raise RuntimeError("R616 existing 12-07 partition differs from rebuilt data")
    before = _v7_meta_through(EXPECTED_V7_LAST_DATE_BEFORE)
    after = _v7_meta_through(OBSERVATION_DATE)
    daily_fields, scan_fields = R611._classify_fields()
    daily_summary = R615.v7_daily_nonnull_summary(
        row_validation["daily_nonnull_counts"], row_count=actual_part.height
    )
    v7_validation = R611._v7_validation_record(
        {
            **after,
            "new_partitions": [
                {
                    "date": OBSERVATION_DATE.isoformat(),
                    "sha256": sha256(target),
                    "rows": int(actual_part.height),
                    "columns": int(actual_part.width),
                    "daily_field_count": len(daily_fields),
                    "scan_field_count": len(scan_fields),
                }
            ],
        },
        row_validation,
        scan_status,
    )
    gate_checks = {
        "rows_459": actual_part.height == EXPECTED_PARTITION_ROWS,
        "columns_112": actual_part.width == EXPECTED_PARTITION_COLUMNS,
        "daily_fields_96": len(daily_fields) == EXPECTED_DAILY_FIELDS,
        "scan_fields_15": len(scan_fields) == EXPECTED_SCAN_FIELDS,
        "tree_changed_after_append": after["tree_sha256"] != before["tree_sha256"],
        "prefix_tree_matches_before": before["tree_sha256"] == EXPECTED_V7_TREE_BEFORE_SHA256,
        "scan_cap_rule_correct": bool(v7_validation["scan_cap_rule_correct"]),
    }
    gate = {
        "pass": all(gate_checks.values()),
        "checks": gate_checks,
        "scan_cap_rule_correct": bool(v7_validation["scan_cap_rule_correct"]),
        "daily_nonnull_summary": daily_summary,
        "scan_status": list(scan_status),
    }
    return _normalize_v7_verification(
        {
            "schema_version": 1,
            "research_id": RESEARCH_ID,
            "dataset_id": R615.V7_ID,
            "generated_at": _now(),
            "observation_date": OBSERVATION_DATE.isoformat(),
            "before": before,
            "after": after,
            "new_partition": {
                "date": OBSERVATION_DATE.isoformat(),
                "path": target.relative_to(ROOT).as_posix(),
                "sha256": sha256(target),
                "rows": int(actual_part.height),
                "columns": int(actual_part.width),
                "daily_field_count": len(daily_fields),
                "scan_field_count": len(scan_fields),
            },
            "daily_nonnull": daily_summary,
            "scan_cap": {
                "cap_days": SCAN_CAP_DAYS,
                "rule_correct": bool(v7_validation["scan_cap_rule_correct"]),
                "status": list(scan_status),
            },
            "gate": gate,
            "status": "appended_and_verified",
        },
        prereg,
    )


def _append_or_verify_v7_partition(prereg: Mapping[str, Any]) -> dict[str, Any]:
    target = (
        R615.V7_TIMESERIES
        / f"date={OBSERVATION_DATE.isoformat()}"
        / "part.parquet"
    )
    if target.is_file():
        return _verify_existing_v7_partition(prereg)
    before = _v7_meta_through(EXPECTED_V7_LAST_DATE_BEFORE)
    if before["tree_sha256"] != prereg["parameters"]["v7_tree_before_append"]:
        raise RuntimeError("R616 v7 prefix changed before append")
    print("R616: appending and verifying the 2026-12-07 v7 partition", file=sys.stderr, flush=True)
    verification = R615._append_v7_partition(OBSERVATION_DATE)
    verification["status"] = "appended_and_verified"
    return _normalize_v7_verification(verification, prereg)


def _observed_record(
    *,
    prereg: Mapping[str, Any],
    prereg_hash: str,
    spec_hash: str,
    sync_evidence: Mapping[str, Any],
    v7_verification: Mapping[str, Any],
    existing_records: Sequence[Mapping[str, Any]],
    paper_before: Mapping[str, Any],
) -> dict[str, Any]:
    v7_after = v7_verification["after"]
    v7_meta = {
        **v7_after,
        "dataset_id": R615.V7_ID,
        "tree_sha256": v7_after["tree_sha256"],
        "last_date": v7_after["last_date"],
        "daily_field_count": v7_verification["daily_nonnull"]["daily_field_count"],
        "scan_field_count": v7_verification["new_partition"]["scan_field_count"],
    }
    old_snapshot_dir = R615.SNAPSHOT_DIR
    R615.SNAPSHOT_DIR = SNAPSHOT_DIR
    try:
        record = R615._build_observed_observation(
            prereg=prereg,
            prereg_hash=prereg_hash,
            spec_hash=spec_hash,
            sync_evidence=sync_evidence,
            v7_meta=v7_meta,
            v7_verification=v7_verification,
            existing_records=existing_records,
            paper_before=paper_before,
        )
    finally:
        R615.SNAPSHOT_DIR = old_snapshot_dir
    record["research_id"] = RESEARCH_ID
    record["observation_basis"] = "v7_daily_independent_oos_postclose_revision2"
    record["preregistration_sha256"] = prereg_hash
    record["spec_sha256"] = spec_hash
    record["runner_sha256"] = sha256(Path(__file__).resolve())
    record["prior_revision"] = 1
    record["prior_revision_status"] = "data_gap"
    record["prior_record_sha256"] = EXPECTED_R615_REVISION1_RECORD_HASH
    record["data_integrity"]["checks"]["prior_revision_data_gap"] = True
    record["data_integrity"]["checks"]["revision2_required"] = True
    record["known_limits"] = _known_limits(str(record["status"]))
    record["created_at"] = _now()
    return record


def _record_path(record: Mapping[str, Any]) -> str:
    return R615._record_path(record)


def _paper_hash(fingerprint: Mapping[str, Any]) -> str:
    return _hash_json(dict(fingerprint))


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
        (record.get("data_integrity") or {})
        .get("checks", {})
        .get("daily_bar_final")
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
        "record_fields_complete": R615.observation_field_gate(record)["pass"],
        "stop_conditions_evaluated": bool(record["stop"].get("evaluations")),
        "standard_validation_explicit_not_applicable": True,
        "no_execution_outputs": True,
        "revision_history_preserved": int(record["revision"]) == 2,
        "target_count_10_if_observed": (
            observation_status != "observed"
            or int((record.get("selection") or {}).get("target_count") or 0) == 10
        ),
        "postclose_tree_bound": (
            v7_meta.get("tree_after") is not None
            and (
                not prereg["parameters"].get("v7_tree_after_append")
                or str(v7_meta.get("tree_after"))
                == str(prereg["parameters"]["v7_tree_after_append"])
            )
            and (
                observation_status != "observed"
                or (
                    v7_pass
                    and v7_meta.get("tree_after") != v7_meta.get("tree_before")
                )
            )
        ),
    }
    process_pass = all(checks.values())
    gate_pass = process_pass and availability_pass and v7_pass
    observation = {
        "date": record["date"],
        "status": observation_status,
        "counts_toward_forward_oos": bool(record.get("counts_toward_forward_oos")),
        "revision": record.get("revision"),
        "prior_revision": 1,
        "prior_revision_status": "data_gap",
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
        "failed_checks": list(
            (record.get("data_integrity") or {}).get("failed_checks") or []
        ),
    }
    sync_sha = hashlib.sha256(
        (_canonical_text(sync_evidence) + "\n").encode()
    ).hexdigest()
    v7_sha = hashlib.sha256(
        (_canonical_text(v7_verification) + "\n").encode()
    ).hexdigest()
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
            "blocked_reasons": list(
                (record.get("data_integrity") or {}).get("reasons") or []
            ),
            "observation_status": observation_status,
            "counts_toward_forward_oos": bool(
                record.get("counts_toward_forward_oos")
            ),
        },
        "metrics": {
            "standard_validation": _standard_validation_receipt(),
            "freeze": {
                "r608_result_sha256": EXPECTED_R608_RESULT_SHA256,
                "r608_preregistration_sha256": EXPECTED_R608_PREREG_SHA256,
                "r608_runner_sha256": EXPECTED_R608_RUNNER_SHA256,
                "r608_spec_sha256": EXPECTED_R608_SPEC_SHA256,
                "r611_result_sha256": EXPECTED_R611_RESULT_SHA256,
                "r611_preregistration_sha256": EXPECTED_R611_PREREG_SHA256,
                "r611_runner_sha256": EXPECTED_R611_RUNNER_SHA256,
                "r615_result_sha256": EXPECTED_R615_RESULT_SHA256,
                "r615_preregistration_sha256": EXPECTED_R615_PREREG_SHA256,
                "r615_runner_sha256": EXPECTED_R615_RUNNER_SHA256,
                "v7_tree_before_append": prereg["parameters"]["v7_tree_before_append"],
                "v7_tree_after_append": prereg["parameters"].get(
                    "v7_tree_after_append"
                ),
                "v7_config_sha256": EXPECTED_V7_CONFIG_SHA256,
                "stop_rules_sha256": EXPECTED_R608_STOP_RULES_SHA256,
                "preregistration_sha256": prereg_hash,
            },
            "daily_bar_availability": dict(finality),
            "sync": {
                **dict(sync_evidence),
                "attachment": SYNC_ARTIFACT.name,
                "attachment_sha256": sync_sha,
            },
            "v7": {
                **dict(v7_verification),
                "attachment": V7_ARTIFACT.name,
                "attachment_sha256": v7_sha,
            },
            "observation": observation,
            "independent_oos": {
                "start": FORMAL_FORWARD_OOS_START.isoformat(),
                "effective_sessions": int(
                    (record.get("stop") or {}).get(
                        "effective_forward_oos_sessions"
                    )
                    or 0
                ),
                "cumulative_excess_2x": observation["2x"].get(
                    "cumulative_excess"
                ),
                "cumulative_excess_3x": observation["3x"].get(
                    "cumulative_excess"
                ),
                "rolling_60d_excess_2x": observation["2x"].get(
                    "rolling_60d_excess"
                ),
                "rolling_60d_excess_3x": observation["3x"].get(
                    "rolling_60d_excess"
                ),
            },
            "revision_history": {
                "revision_1": {
                    "research_id": "R615",
                    "status": "data_gap",
                    "counts_toward_forward_oos": False,
                    "record_sha256": EXPECTED_R615_REVISION1_RECORD_HASH,
                },
                "revision_2": {
                    "research_id": RESEARCH_ID,
                    "status": observation_status,
                    "counts_toward_forward_oos": bool(
                        record.get("counts_toward_forward_oos")
                    ),
                    "record_sha256": record["record_sha256"],
                },
                "latest_revision": 2,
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
                "consecutive_data_gap_sessions": record["stop"][
                    "consecutive_data_gap_sessions"
                ],
                "effective_forward_oos_sessions": record["stop"][
                    "effective_forward_oos_sessions"
                ],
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
            EXPECTED_R611_RESULT_SHA256,
            EXPECTED_R615_RESULT_SHA256,
            EXPECTED_R615_REVISION1_RECORD_HASH,
            str(prereg["parameters"]["v7_tree_before_append"]),
            str(
                v7_meta.get("tree_after")
                or prereg["parameters"]["v7_tree_before_append"]
            ),
            sync_sha,
            v7_sha,
        ],
        "formal_evidence": None,
        "known_limits": list(record.get("known_limits") or []),
        "negative_knowledge": [
            "R615 revision 1 remains a data_gap and is not overwritten.",
            *(
                [str(finality.get("reason"))]
                if not finality.get("available")
                else []
            ),
            *(
                [
                    "The post-close observation is still data_gap and does not advance the effective OOS window.",
                    "No target, NAV or excess return is fabricated from an incomplete or failed gate.",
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
        "# R616 收盘后独立 OOS 首日复跑（revision 2）",
        "",
        "## 结论",
        "",
        "- 研究合同结论：`watch_only`。",
        f"- 2026-12-07 最新观察状态：`{observation['status']}`；计入独立 OOS：`{observation['counts_toward_forward_oos']}`。",
        f"- 流程门禁通过：`{payload['gate_results']['process_pass']}`；日K可得性：`{payload['gate_results']['availability_pass']}`；v7 门禁：`{payload['gate_results']['v7_pass']}`。",
        "- 未生成订单、纸面目标、active version 或生产配置。",
        "",
        "## 冻结哈希",
        "",
        f"- R615 runner / prereg / result：`{payload['metrics']['freeze']['r615_runner_sha256']}` / `{payload['metrics']['freeze']['r615_preregistration_sha256']}` / `{payload['metrics']['freeze']['r615_result_sha256']}`",
        f"- R611 runner / prereg / result：`{payload['metrics']['freeze']['r611_runner_sha256']}` / `{payload['metrics']['freeze']['r611_preregistration_sha256']}` / `{payload['metrics']['freeze']['r611_result_sha256']}`",
        f"- v7 tree before / after：`{payload['metrics']['freeze']['v7_tree_before_append']}` / `{_fmt(payload['metrics']['freeze']['v7_tree_after_append'])}`",
        f"- R616 preregistration：`{payload['metrics']['freeze']['preregistration_sha256']}`",
        f"- stop rules：`{payload['metrics']['freeze']['stop_rules_sha256']}`",
        "",
        "## 12-07 日K可得性",
        "",
        f"- 检查状态：`{finality.get('status')}`；可得：`{finality.get('available')}`。",
        f"- 检查时间 / 收盘边界：`{finality.get('checked_at')}` / `{finality.get('close_at')}`。",
        f"- 原因：{finality.get('reason')}。",
        f"- 标准同步状态：`{payload['metrics']['sync'].get('status')}`；请求日可得：`{payload['metrics']['sync'].get('requested_date_available')}`。",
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
            f"- record / revision：`{observation['record_sha256']}` / `{observation['revision']}`。",
            f"- 历史：revision 1=`data_gap`（R615），最新 revision=`{observation['revision']}`。",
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
            f"- 账本 records / head：{ledger['record_count']} / `{ledger['last_record_hash']}`。",
            f"- 停止状态：`{stop['state']}`；triggered={stop['triggered']}；连续 data_gap={stop['consecutive_data_gap_sessions']}。",
            f"- 有效独立 OOS 会话：{stop['effective_forward_oos_sessions']}。",
            "- 1 条观察不会触发累计、滚动 60 日、负 60 日块或终局确认条件。",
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
            "- 不能把首日 watch_only 当作策略超额有效或可上线证据。",
            "- 不能把 12-07 当前成分快照代理写成严格 PIT 成分。",
            "- 不能补齐、前向填充或伪造 AH premium 与缺失的日度字段。",
            "- 不能根据本轮生成订单或纸面目标。",
            "",
        ]
    )
    return "\n".join(lines)


def run_postclose_reobservation(now: datetime | None = None) -> dict[str, Any]:
    prereg, prereg_hash = _load_preregistration()
    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R616 result already published; use preflight")
    current = now or cn_now()
    spec_hash = EXPECTED_R608_SPEC_SHA256
    _verify_upstream_hashes()
    _, existing_records = _verify_initial_ledger()
    if any(
        str(row.get("date")) == OBSERVATION_DATE.isoformat()
        and row.get("research_id") == RESEARCH_ID
        for row in existing_records
    ):
        raise RuntimeError(
            "R616 revision 2 already exists; inspect with preflight before any retry"
        )
    paper_before = R608._paper_fingerprint()
    finality = R615.evaluate_daily_bar_finality(current, OBSERVATION_DATE)
    v7_before = _v7_meta_through(EXPECTED_V7_LAST_DATE_BEFORE)
    if v7_before["tree_sha256"] != prereg["parameters"]["v7_tree_before_append"]:
        raise RuntimeError("R616 v7 tree before runtime differs from preregistration")
    print("R616: probing the post-close 2026-12-07 daily session", file=sys.stderr, flush=True)
    probe = R615._probe_daily_kline_preclose(
        observation_date=OBSERVATION_DATE, now=current
    )
    v7_verification: dict[str, Any]
    if finality["available"]:
        print("R616: running the standard daily pipeline subset", file=sys.stderr, flush=True)
        sync_evidence = _sync_with_postclose_retry(OBSERVATION_DATE, phase="run")
        sync_evidence["r616_probe"] = dict(probe)
        sync_ready = _daily_sync_ready(sync_evidence)
        if not sync_ready:
            v7_verification = _empty_v7_verification(
                reason=(
                    "standard daily sync did not produce a final 2026-12-07 session; "
                    "v7 append and scoring were not attempted"
                ),
                v7_before=v7_before,
            )
            record = _data_gap_record(
                prereg=prereg,
                prereg_hash=prereg_hash,
                spec_hash=spec_hash,
                finality=finality,
                probe=probe,
                sync_evidence=sync_evidence,
                v7_before=v7_before,
                v7_verification=v7_verification,
                existing_records=existing_records,
                reasons=[
                    "standard daily sync failed closed after the 15:00 close",
                    *list(sync_evidence.get("errors") or []),
                ],
            )
        else:
            v7_verification = _append_or_verify_v7_partition(prereg)
            if not (v7_verification.get("gate") or {}).get("pass"):
                record = _data_gap_record(
                    prereg=prereg,
                    prereg_hash=prereg_hash,
                    spec_hash=spec_hash,
                    finality=finality,
                    probe=probe,
                    sync_evidence=sync_evidence,
                    v7_before=v7_verification["after"],
                    v7_verification=v7_verification,
                    existing_records=existing_records,
                    reasons=["v7 partition verification failed after append"],
                )
            else:
                print("R616: building the v7 panel and scoring the ten targets", file=sys.stderr, flush=True)
                try:
                    record = _observed_record(
                        prereg=prereg,
                        prereg_hash=prereg_hash,
                        spec_hash=spec_hash,
                        sync_evidence=sync_evidence,
                        v7_verification=v7_verification,
                        existing_records=existing_records,
                        paper_before=paper_before,
                    )
                except Exception as exc:  # noqa: BLE001
                    record = _data_gap_record(
                        prereg=prereg,
                        prereg_hash=prereg_hash,
                        spec_hash=spec_hash,
                        finality=finality,
                        probe={**dict(probe), "observed_error": str(exc)},
                        sync_evidence=sync_evidence,
                        v7_before=v7_verification["after"],
                        v7_verification=v7_verification,
                        existing_records=existing_records,
                        reasons=[f"post-close observed scoring failed: {exc}"],
                    )
    else:
        sync_evidence = R615._blocked_sync_evidence(
            observation_date=OBSERVATION_DATE,
            finality=finality,
            probe=probe,
            errors=[str(finality["reason"])],
        )
        v7_verification = _empty_v7_verification(
            reason=str(finality["reason"]),
            v7_before=v7_before,
        )
        record = _data_gap_record(
            prereg=prereg,
            prereg_hash=prereg_hash,
            spec_hash=spec_hash,
            finality=finality,
            probe=probe,
            sync_evidence=sync_evidence,
            v7_before=v7_before,
            v7_verification=v7_verification,
            existing_records=existing_records,
            reasons=[
                str(finality["reason"]),
                "post-close v7 append and scoring were not attempted",
            ],
        )

    if record["side_effects"]["paper_path_unchanged"] is not True:
        raise RuntimeError("R616 detected a paper side effect before append")
    appended = R608.append_shadow_observation(ROOT, record)
    stored = appended["record"]
    if stored["date"] != OBSERVATION_DATE.isoformat():
        raise RuntimeError("R616 appended a different date")
    if int(stored.get("revision") or 0) != 2:
        raise RuntimeError(f"R616 expected revision 2, got {stored.get('revision')}")
    if stored.get("prev_record_sha256") != EXPECTED_LEDGER_LAST_RECORD_SHA256:
        raise RuntimeError("R616 revision 2 does not chain to R615 revision 1")
    if stored["research_id"] != RESEARCH_ID:
        raise RuntimeError("R616 appended a differently identified record")
    field_gate = R615.observation_field_gate(stored)
    if not field_gate["pass"]:
        raise RuntimeError(f"R616 record fields incomplete: {field_gate['missing']}")
    if stored["stop"]["rules"] != R608.frozen_stop_rules():
        raise RuntimeError("R616 stop rules changed after append")
    paper_after = R608._paper_fingerprint()
    if dict(paper_before) != dict(paper_after):
        raise RuntimeError("R616 detected a paper side effect")
    ledger = R608.verify_shadow_ledger(ROOT)
    if int(ledger["record_count"]) != EXPECTED_LEDGER_RECORD_COUNT + 1:
        raise RuntimeError("R616 append did not add exactly one ledger record")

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
        failed = [
            name for name, passed in payload["gate_results"]["checks"].items() if not passed
        ]
        raise RuntimeError(f"R616 process gate failed: {failed}")
    envelope = ResearchResultEnvelope.model_validate(payload)
    published = publish_research_artifacts(
        DATA,
        preregistration_path=PREREG,
        result=envelope,
        markdown=_result_markdown(payload),
        operation="r616_shadow_oos_day1_postclose_published",
        attachments=[
            (SYNC_ARTIFACT.name, sync_bytes),
            (V7_ARTIFACT.name, v7_bytes),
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
    sync_hash = R608.verify_sidecar(SYNC_ARTIFACT)
    v7_hash = R608.verify_sidecar(V7_ARTIFACT)
    result = ResearchResultEnvelope.model_validate_json(RESULT.read_bytes())
    errors = validate_result_for_preregistration(
        ResearchPreregistration.model_validate(prereg),
        result,
        preregistration_sha256=prereg_hash,
    )
    observation = result.metrics["observation"]
    record_hash = str(observation["record_sha256"])
    records = R608._read_ledger(ROOT / R608.SHADOW_LEDGER_RELATIVE)
    same_date = [
        row
        for row in records
        if str(row.get("date")) == OBSERVATION_DATE.isoformat()
    ]
    if len(same_date) != 2:
        raise RuntimeError("R616 preflight expects exactly two 2026-12-07 revisions")
    revision1, stored = same_date
    if int(revision1.get("revision") or 0) != 1:
        raise RuntimeError("R616 preflight revision-1 order changed")
    if int(stored.get("revision") or 0) != 2:
        raise RuntimeError("R616 preflight revision-2 order changed")
    if stored.get("record_sha256") != record_hash:
        raise RuntimeError("R616 result observation is not the latest ledger revision")
    field_gate = R615.observation_field_gate(stored)
    current_v7 = _v7_meta_through(OBSERVATION_DATE)
    v7_now = _v7_meta_through(EXPECTED_V7_LAST_DATE_BEFORE)
    if stored.get("status") == "observed":
        expected_tree = str(result.metrics["v7"]["after"]["tree_sha256"])
    else:
        expected_tree = str(result.metrics["v7"]["after"].get("tree_sha256"))
    target = (
        R615.V7_TIMESERIES
        / f"date={OBSERVATION_DATE.isoformat()}"
        / "part.parquet"
    )
    prereg_tree_after = prereg["parameters"].get("v7_tree_after_append")
    if prereg_tree_after and expected_tree != prereg_tree_after:
        raise RuntimeError("R616 result v7 tree differs from preregistration")
    checks = {
        "preregistration_valid": not errors,
        "ledger_chain_valid": bool(ledger["valid"]),
        "result_sidecar_valid": result_hash == sha256(RESULT),
        "markdown_sidecar_valid": markdown_hash == sha256(MARKDOWN),
        "sync_sidecar_valid": sync_hash == sha256(SYNC_ARTIFACT),
        "v7_sidecar_valid": v7_hash == sha256(V7_ARTIFACT),
        "result_binds_preregistration": not errors,
        "observation_fields_complete": field_gate["pass"],
        "observation_revision_two": int(stored["revision"]) == 2,
        "revision_one_preserved_as_data_gap": (
            int(revision1["revision"]) == 1
            and revision1["research_id"] == "R615"
            and revision1["status"] == "data_gap"
        ),
        "revision_two_chains_to_revision_one": (
            stored["prev_record_sha256"] == revision1["record_sha256"]
        ),
        "stop_conditions_frozen": stored["stop"]["rules"] == R608.frozen_stop_rules(),
        "paper_path_unchanged": bool(stored["side_effects"]["paper_path_unchanged"]),
        "output_policy_disabled": (
            result.output_policy.active_version is None
            and result.output_policy.orders_generated is False
            and result.output_policy.paper_target_generated is False
            and result.output_policy.production_enabled is False
        ),
        "runner_hash_matches": (
            prereg["runner_sha256"] == sha256(Path(__file__).resolve())
        ),
        "source_hashes_match": prereg["input_hashes"] == _stable_input_hashes(),
        "v7_current_tree_matches_result": current_v7["tree_sha256"] == expected_tree,
        "v7_prefix_unchanged": v7_now["tree_sha256"] == EXPECTED_V7_TREE_BEFORE_SHA256,
        "v7_preregistered_tree_matches": (
            not prereg_tree_after or current_v7["tree_sha256"] == prereg_tree_after
        ),
        "v7_attachment_gate_recorded": bool(result.metrics["v7"].get("gate")),
        "independent_oos_judgment_correct": (
            stored["counts_toward_forward_oos"] is True
            if stored["status"] == "observed"
            else stored["counts_toward_forward_oos"] is False
        ),
        "result_observation_status_matches": (
            result.gate_results.get("observation_status") == stored["status"]
        ),
        "target_count_ten_if_observed": (
            stored["status"] != "observed"
            or int((stored.get("selection") or {}).get("target_count") or 0) == 10
        ),
        "conclusion_watch_only": result.conclusion == "watch_only",
    }
    if stored["status"] == "data_gap" and result.metrics["daily_bar_availability"]["available"]:
        checks["data_gap_has_explicit_reason"] = bool(
            stored["data_integrity"]["reasons"]
        )
    if not all(checks.values()):
        failed = [name for name, value in checks.items() if not value]
        raise RuntimeError(f"R616 preflight failed: {failed}")

    research_ledger = ResearchLedger(DATA)
    bindings = [
        row
        for row in research_ledger.records()
        if row.operation == "r616_shadow_oos_day1_postclose_published"
        and (row.input_fingerprints or {}).get("research_id") == RESEARCH_ID
    ]
    if len(bindings) != 1:
        raise RuntimeError("R616 preflight expects one research-ledger binding")
    binding = bindings[0]
    result_ref = RESULT.relative_to(DATA).as_posix()
    markdown_ref = MARKDOWN.relative_to(DATA).as_posix()
    if result_ref not in binding.evidence_refs or markdown_ref not in binding.evidence_refs:
        raise RuntimeError("R616 research-ledger binding misses result or markdown")
    return {
        "valid": True,
        "process_pass": True,
        "checks": checks,
        "preregistration_sha256": prereg_hash,
        "result_sha256": result_hash,
        "markdown_sha256": markdown_hash,
        "sync_evidence_sha256": sync_hash,
        "v7_verification_sha256": v7_hash,
        "daily_bar_available": bool(
            result.metrics["daily_bar_availability"]["available"]
        ),
        "v7_gate_pass": bool(result.metrics["v7"]["gate"]["pass"]),
        "ledger": {
            "record_count": ledger["record_count"],
            "last_record_hash": ledger["last_record_hash"],
            "ledger_sha256": ledger["ledger_sha256"],
            "head_sha256": ledger["head_sha256"],
        },
        "research_ledger_record_id": binding.record_id,
        "observation": {
            "date": stored["date"],
            "revision": stored["revision"],
            "status": stored["status"],
            "counts_toward_forward_oos": stored["counts_toward_forward_oos"],
            "record_sha256": stored["record_sha256"],
        },
        "v7_tree_sha256": current_v7["tree_sha256"],
        "v7_partition_exists": target.is_file(),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("freeze", help="freeze R616 preregistration")
    subparsers.add_parser("run", help="append the post-close revision 2 observation")
    subparsers.add_parser("preflight", help="verify frozen research, ledger and artifacts")
    args = parser.parse_args(argv)
    if args.command == "freeze":
        output = {
            "preregistration": freeze_preregistration()
            .relative_to(ROOT)
            .as_posix()
        }
        output.update(verify_preregistration())
    elif args.command == "run":
        output = run_postclose_reobservation()
    else:
        output = preflight()
    print(json.dumps(output, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
