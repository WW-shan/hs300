#!/usr/bin/env python3
"""R579-WX2: amend the r387 window-extension probe with the survivorship limitation.

Read-only.  The original R579-WX probe established that the r387 daily
membership is a row-identical superset of the frozen r526 membership, that it
adds 11 sessions up to 2026-11-20, and that the real ``load_pit_membership``
300-per-session guard accepts it.  It also established the required-field and
industry-history cutoffs.

What the original probe did not state is that the extension still carries
survivorship bias.  The K-line store is a current-300-plus-residual panel, not
a point-in-time panel: 159 of the 460 historical r526 members have no data at
all in the clean K-line store.  Extending the window by 11 recent sessions
cannot reconstruct the missing historical cross-section.

This runner re-measures every number from source data, records the original
probe's fingerprint, and publishes a dated amendment that states all three
required limitations explicitly.  It never recomputes a return metric and
never rewrites a frozen artifact.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import statistics
import sys
import time
from contextlib import suppress
from datetime import date, datetime
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.factor_research.automation import bind_research_evidence  # noqa: E402
from app.factor_research.research_contract import (  # noqa: E402
    ResearchExecutionContext,
    ResearchOutputPolicy,
    ResearchPreregistration,
    ResearchResultEnvelope,
    validate_result_for_preregistration,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)

RESEARCH_ID = "R579-WX2"
RESEARCH_TYPE = "feasibility_probe"
RUNNER = "scripts/research_r579_window_extension_survivorship_amendment.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/"
    "r579_window_extension_survivorship_amendment_2026-12-04_preregistration.json"
)
OPERATION = "r579_window_extension_survivorship_amendment_published"
SUPERSEDED_RESEARCH_ID = "R579-WX"

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
R387_SNAPSHOTS = DATA / "research" / "r387_membership" / "daily_snapshots.parquet"
R526_BUNDLE = RESEARCH / "r526_unified_pit_bundle_window"
R526_SNAPSHOTS = R526_BUNDLE / "daily_snapshots.parquet"
ALT_REQUIRED = R526_BUNDLE / "alt_hs300_required_fields.parquet"
FIVE_LEG_REQUIRED = R526_BUNDLE / "five_leg_required_fields.parquet"
INDUSTRY_HISTORY = R526_BUNDLE / "industry_history.parquet"
ENRICHED = DATA / "kline_daily_enriched"
INDEX_DAILY = DATA / "kline_index_daily"
CURRENT_MEMBERS = DATA / "hs300" / "current_members.json"
LEDGER_RECORDS = DATA / "factor_research" / "ledger" / "records.jsonl"
R530_RUNNER = ROOT / "scripts" / "research_r530_unified_factor_library_mc.py"
PREREG = ROOT / RESEARCH_PREREGISTRATION

ORIGINAL_STEM = "r579_window_extension_probe_2026-12-04"
ORIGINAL_RESULT = RESEARCH / f"{ORIGINAL_STEM}_result.json"
EXPECTED_ORIGINAL_RESULT_SHA256 = (
    "c47b4991f90b05ad2cf833fefac1195c7cfd8a53a75352cafd5b124daf8f9671"
)

R526_END = date(2026, 11, 5)
R387_END = date(2026, 11, 20)
EXTENSION_START = date(2026, 11, 6)
EXTENSION_END = date(2026, 11, 20)
EXPECTED_EXTRA_SESSIONS = 11
EXPECTED_ALT_MAX = date(2026, 11, 5)
EXPECTED_FIVE_LEG_MAX = date(2026, 11, 5)
EXPECTED_INDUSTRY_MAX = date(2026, 10, 14)

R578_START = date(2022, 5, 5)
R578_END = date(2026, 11, 5)
EXPECTED_CLEAN_SYMBOLS = 301
EXPECTED_CURRENT_MEMBERS = 300
EXPECTED_R526_SYMBOLS = 460
EXPECTED_R526_MISSING_CLEAN = 159
EXPECTED_CURRENT_MISSING_CLEAN = 0

CONTAMINATED_PARTITIONS = frozenset(
    {
        "2026-10-15",
        "2026-10-16",
        "2026-10-19",
        "2026-10-20",
        "2026-10-21",
        "2026-10-22",
    }
)

REQUIRED_LIMIT_A = (
    "the r387 extension adds only 11 trading sessions, far below any independent "
    "OOS threshold"
)
REQUIRED_LIMIT_B = (
    "the extension is applicable only to price-volume-only factors, because "
    "alt_hs300_required_fields and five_leg_required_fields both stop at 2026-11-05 "
    "and industry_history stops at 2026-10-14"
)
REQUIRED_LIMIT_C = (
    "the extension does NOT remove survivorship bias: the K-line store is a "
    "current-300-plus-residual panel, not a point-in-time panel; 159 of the 460 "
    "historical r526 members have no data at all in the clean K-line store, so "
    "extending the window cannot reconstruct the missing historical cross-section"
)


def sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def sha256(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def sidecar(path: Path) -> None:
    path.with_name(path.name + ".sha256").write_text(
        f"{sha256(path)}  {path.name}\n", encoding="ascii"
    )


def write_immutable(path: Path, raw: bytes) -> None:
    """Create-once publication using a hard link; never replaces existing bytes."""
    side = path.with_name(path.name + ".sha256")
    if path.exists() or side.exists():
        raise FileExistsError(f"immutable research artifact already exists: {path.name}")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    with suppress(OSError):
        tmp.unlink()
    tmp.write_bytes(raw)
    try:
        os.link(tmp, path)
        side.write_text(f"{sha256_bytes(raw)}  {path.name}\n", encoding="ascii")
        if sha256(path) != sha256_bytes(raw):
            raise RuntimeError(f"published bytes changed underneath us: {path.name}")
    except Exception:
        for leftover in (path, side):
            with suppress(OSError):
                leftover.unlink()
        raise
    finally:
        with suppress(OSError):
            tmp.unlink()


def manifest_digest(directory: Path) -> str:
    digest = hashlib.sha256()
    parts = sorted(
        path
        for path in directory.glob("date=*")
        if (path / "part.parquet").is_file()
    )
    for part in parts:
        digest.update(part.name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(sha256(part / "part.parquet").encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest()


def verify_sidecar(path: Path) -> str:
    side = path.with_name(path.name + ".sha256")
    if not side.is_file():
        raise FileNotFoundError(f"sidecar missing: {side}")
    parts = side.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != path.name:
        raise RuntimeError(f"malformed sidecar: {side}")
    actual = sha256(path)
    if parts[0] != actual:
        raise RuntimeError(f"sidecar hash mismatch: {path.name}")
    return actual


def normalise(frame: pl.DataFrame) -> pl.DataFrame:
    return (
        frame.select(
            pl.col("query_date").cast(pl.Date).alias("date"),
            pl.col("symbol").cast(pl.String),
        )
        .drop_nulls()
        .unique()
        .sort(["date", "symbol"])
    )


def frame_profile(frame: pl.DataFrame) -> dict[str, Any]:
    counts = sorted(int(value) for value in frame.group_by("date").len()["len"].unique().to_list())
    return {
        "rows": int(frame.height),
        "sessions": int(frame["date"].n_unique()),
        "symbols": int(frame["symbol"].n_unique()),
        "session_symbol_counts": counts,
        "start": str(frame["date"].min()),
        "end": str(frame["date"].max()),
    }


def load_r530_module() -> Any:
    spec = importlib.util.spec_from_file_location("research_r530_unified_factor_library_mc", R530_RUNNER)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {R530_RUNNER}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def probe_load_pit_membership() -> dict[str, Any]:
    module = load_r530_module()
    original_bundle = module.PIT_BUNDLE

    unpatched = module.load_pit_membership(ROOT)
    unpatched_profile = frame_profile(unpatched)

    try:
        module.PIT_BUNDLE = R387_SNAPSHOTS.parent
        patched = module.load_pit_membership(ROOT)
        patched_profile = frame_profile(patched)
        patched_error = None
    except Exception as exc:  # noqa: BLE001 - recorded as evidence
        patched_profile = None
        patched_error = f"{type(exc).__name__}: {exc}"
    finally:
        module.PIT_BUNDLE = original_bundle

    return {
        "runner": R530_RUNNER.relative_to(ROOT).as_posix(),
        "function": "load_pit_membership",
        "r526_unpatched": unpatched_profile,
        "r387_patched_bundle": patched_profile,
        "r387_patched_error": patched_error,
        "r387_accepts_300_per_session_guard": patched_profile is not None
        and patched_profile["session_symbol_counts"] == [300],
        "note": (
            "load_pit_membership hardcodes the frozen PIT_BUNDLE constant; the probe "
            "patches only that module-level path constant and then calls the real "
            "function, so the 300-per-session guard is unmodified."
        ),
    }


def measure_membership() -> dict[str, Any]:
    r387_raw = pl.read_parquet(R387_SNAPSHOTS)
    r526_raw = pl.read_parquet(R526_SNAPSHOTS)
    r387 = normalise(r387_raw)
    r526 = normalise(r526_raw)

    common = sorted(set(r387["date"].to_list()) & set(r526["date"].to_list()))
    only_r526 = r526.filter(pl.col("date").is_in(common)).select(["date", "symbol"]).join(
        r387.filter(pl.col("date").is_in(common)).select(["date", "symbol"]),
        on=["date", "symbol"],
        how="anti",
    )
    only_r387 = r387.filter(pl.col("date").is_in(common)).select(["date", "symbol"]).join(
        r526.filter(pl.col("date").is_in(common)).select(["date", "symbol"]),
        on=["date", "symbol"],
        how="anti",
    )

    name_join = (
        r526_raw.select(
            pl.col("query_date").cast(pl.Date).alias("date"),
            pl.col("symbol").cast(pl.String),
            pl.col("name").cast(pl.String).alias("name_r526"),
        )
        .unique()
        .join(
            r387_raw.select(
                pl.col("query_date").cast(pl.Date).alias("date"),
                pl.col("symbol").cast(pl.String),
                pl.col("name").cast(pl.String).alias("name_r387"),
            ).unique(),
            on=["date", "symbol"],
            how="inner",
        )
    )
    name_diffs = name_join.filter(pl.col("name_r526") != pl.col("name_r387"))

    extra_sessions = sorted(set(r387["date"].to_list()) - set(r526["date"].to_list()))

    return {
        "r387_file": R387_SNAPSHOTS.relative_to(ROOT).as_posix(),
        "r387_columns": list(r387_raw.columns),
        "r387": frame_profile(r387),
        "r526_file": R526_SNAPSHOTS.relative_to(ROOT).as_posix(),
        "r526_columns": list(r526_raw.columns),
        "r526": frame_profile(r526),
        "common_sessions": len(common),
        "common_only_r526_rows": int(only_r526.height),
        "common_only_r387_rows": int(only_r387.height),
        "common_name_differences": int(name_diffs.height),
        "extra_sessions": [str(value) for value in extra_sessions],
        "extra_session_count": len(extra_sessions),
        "r387_is_row_identical_superset": bool(
            only_r526.height == 0 and name_diffs.height == 0
        ),
    }


def measure_hard_constraints() -> dict[str, Any]:
    alt = pl.read_parquet(ALT_REQUIRED, columns=["date"])
    five_leg = pl.read_parquet(FIVE_LEG_REQUIRED, columns=["date"])
    industry = pl.read_parquet(INDUSTRY_HISTORY, columns=["effective_date"])

    alt_max = alt["date"].max()
    five_leg_max = five_leg["date"].max()
    industry_max = industry["effective_date"].max()

    return {
        "alt_hs300_required_fields": {
            "path": ALT_REQUIRED.relative_to(ROOT).as_posix(),
            "rows": int(alt.height),
            "max_date": str(alt_max),
            "expected_max_date": str(EXPECTED_ALT_MAX),
            "matches_expected": alt_max == EXPECTED_ALT_MAX,
        },
        "five_leg_required_fields": {
            "path": FIVE_LEG_REQUIRED.relative_to(ROOT).as_posix(),
            "rows": int(five_leg.height),
            "max_date": str(five_leg_max),
            "expected_max_date": str(EXPECTED_FIVE_LEG_MAX),
            "matches_expected": five_leg_max == EXPECTED_FIVE_LEG_MAX,
        },
        "industry_history": {
            "path": INDUSTRY_HISTORY.relative_to(ROOT).as_posix(),
            "rows": int(industry.height),
            "max_effective_date": str(industry_max),
            "expected_max_effective_date": str(EXPECTED_INDUSTRY_MAX),
            "matches_expected": industry_max == EXPECTED_INDUSTRY_MAX,
        },
    }


def measure_extension_kline() -> dict[str, Any]:
    index_dates = {
        path.name.removeprefix("date=")
        for path in INDEX_DAILY.glob("date=*")
        if (path / "part.parquet").is_file()
    }
    parts = sorted(
        path
        for path in ENRICHED.glob("date=*")
        if (path / "part.parquet").is_file()
        and EXTENSION_START <= date.fromisoformat(path.name.removeprefix("date=")) <= EXTENSION_END
    )
    membership_r387 = normalise(pl.read_parquet(R387_SNAPSHOTS))
    want = {
        str(key[0]): set(group["symbol"].to_list())
        for key, group in membership_r387.group_by("date")
    }

    sessions: list[dict[str, Any]] = []
    for path in parts:
        name = path.name.removeprefix("date=")
        frame = pl.read_parquet(path / "part.parquet", columns=["symbol"])
        symbols = set(frame["symbol"].cast(pl.String).to_list())
        desired = want.get(name, set())
        sessions.append(
            {
                "date": name,
                "r387_want": len(desired),
                "kline_rows": int(frame.height),
                "kline_symbols": len(symbols),
                "members_with_price": len(desired & symbols),
                "members_missing_price": len(desired - symbols),
                "partition_in_index_daily": name in index_dates,
            }
        )

    return {
        "window": {"start": str(EXTENSION_START), "end": str(EXTENSION_END)},
        "kline_sessions_found": len(sessions),
        "sessions": sessions,
        "min_members_with_price": min((row["members_with_price"] for row in sessions), default=None),
        "max_members_missing_price": max((row["members_missing_price"] for row in sessions), default=None),
        "all_sessions_fully_covered": bool(sessions) and all(
            row["members_with_price"] == row["r387_want"] == 300
            and row["kline_rows"] == 300
            and row["kline_symbols"] == 300
            for row in sessions
        ),
    }


def _summary(values: list[int]) -> dict[str, Any]:
    if not values:
        return {"count": 0, "min": None, "median": None, "max": None}
    return {
        "count": len(values),
        "min": int(min(values)),
        "median": float(statistics.median(values)),
        "max": int(max(values)),
    }


def measure_survivorship() -> dict[str, Any]:
    """Measure the K-line universe and the R578-window cross-section coverage.

    A partition counts as clean when its date is not one of the six known
    contaminated partitions (one non-trading-day row plus five full-market
    snapshots).  ``have_clean`` is only defined on sessions that actually have a
    clean partition, matching the R579-SB convention.
    """

    by_date_all: dict[str, set[str]] = {}
    by_date_clean: dict[str, set[str]] = {}
    all_symbols: set[str] = set()
    clean_symbols: set[str] = set()
    contaminated_present: list[str] = []
    total_partitions = 0

    for path in sorted(ENRICHED.glob("date=*")):
        part = path / "part.parquet"
        if not part.is_file():
            continue
        name = path.name.removeprefix("date=")
        total_partitions += 1
        symbols = {str(value) for value in pl.read_parquet(part, columns=["symbol"])["symbol"].to_list()}
        by_date_all[name] = symbols
        all_symbols |= symbols
        if name in CONTAMINATED_PARTITIONS:
            contaminated_present.append(name)
        else:
            by_date_clean[name] = symbols
            clean_symbols |= symbols

    current_raw = json.loads(CURRENT_MEMBERS.read_text(encoding="utf-8"))
    current_symbols = {str(member["symbol"]) for member in current_raw["members"]}

    r526 = (
        pl.read_parquet(R526_SNAPSHOTS)
        .select(
            pl.col("query_date").cast(pl.Date).alias("date"),
            pl.col("symbol").cast(pl.String),
        )
        .drop_nulls()
        .unique()
    )
    r526_symbols = set(r526["symbol"].to_list())

    window = r526.filter(
        (pl.col("date") >= R578_START) & (pl.col("date") <= R578_END)
    )
    sessions = sorted(window["date"].unique().to_list())
    want = {
        str(key[0]): set(group["symbol"].to_list())
        for key, group in window.group_by("date")
    }

    have_all: list[int] = []
    have_clean: list[int] = []
    missing_clean: list[int] = []
    missing_clean_by_year: dict[str, list[int]] = {}
    clean_session_dates: list[date] = []
    for session in sessions:
        key = str(session)
        desired = want.get(key, set())
        have_all.append(len(desired & by_date_all.get(key, set())))
        if key in by_date_clean:
            clean_session_dates.append(session)
            have = len(desired & by_date_clean[key])
            have_clean.append(have)
            missing = len(desired - by_date_clean[key])
            missing_clean.append(missing)
            missing_clean_by_year.setdefault(key[:4], []).append(missing)

    transitions = {"increases": 0, "decreases": 0, "flat": 0}
    for previous, current in zip(missing_clean, missing_clean[1:]):
        if current > previous:
            transitions["increases"] += 1
        elif current < previous:
            transitions["decreases"] += 1
        else:
            transitions["flat"] += 1
    transitions["pairs"] = len(missing_clean) - 1 if missing_clean else 0

    return {
        "contaminated_partitions": sorted(CONTAMINATED_PARTITIONS),
        "contaminated_present": sorted(contaminated_present),
        "contaminated_absent": sorted(CONTAMINATED_PARTITIONS - set(contaminated_present)),
        "enriched_partitions_total": total_partitions,
        "enriched_partitions_clean": total_partitions - len(contaminated_present),
        "all_kline_symbol_count": len(all_symbols),
        "clean_kline_symbol_count": len(clean_symbols),
        "current_members_meta": {
            "as_of": current_raw.get("as_of"),
            "source": current_raw.get("source"),
            "count": len(current_symbols),
        },
        "current_members": sorted(current_symbols),
        "clean_minus_current": sorted(clean_symbols - current_symbols),
        "current_minus_clean": sorted(current_symbols - clean_symbols),
        "r526": {
            "sessions": int(r526["date"].n_unique()),
            "start": str(r526["date"].min()),
            "end": str(r526["date"].max()),
            "symbol_count": len(r526_symbols),
        },
        "r526_not_in_current": len(r526_symbols - current_symbols),
        "r526_without_clean_kline_data": sorted(r526_symbols - clean_symbols),
        "r526_without_any_kline_data": sorted(r526_symbols - all_symbols),
        "r526_only_in_contaminated_partitions": sorted(
            (r526_symbols - clean_symbols) & all_symbols
        ),
        "r578_window": {
            "start": str(R578_START),
            "end": str(R578_END),
            "sessions": len(sessions),
            "clean_sessions": len(clean_session_dates),
            "full_market_snapshot_sessions": len(sessions) - len(clean_session_dates),
            "have_all": _summary(have_all),
            "have_clean": _summary(have_clean),
            "missing_clean": _summary(missing_clean),
            "have_lt_200": sum(1 for value in have_clean if value < 200),
            "have_lt_250": sum(1 for value in have_clean if value < 250),
            "have_lt_30": sum(1 for value in have_clean if value < 30),
            "missing_clean_by_year": {
                year: _summary(values) for year, values in sorted(missing_clean_by_year.items())
            },
            "missing_clean_transitions": transitions,
        },
        "extension_window_fully_covered": None,  # filled in by compute() from the kline block
    }


def measure_original_result() -> dict[str, Any]:
    raw = ORIGINAL_RESULT.read_bytes()
    digest = sha256_bytes(raw)
    payload = json.loads(raw)
    known = [str(item) for item in (payload.get("known_limits") or [])]
    negative = [str(item) for item in (payload.get("negative_knowledge") or [])]
    text = " ".join(known + negative).lower()
    markers = ("survivor", "survivorship", "幸存", "bias", "偏差")
    return {
        "path": ORIGINAL_RESULT.relative_to(ROOT).as_posix(),
        "sha256": digest,
        "matches_expected_sha256": digest == EXPECTED_ORIGINAL_RESULT_SHA256,
        "research_id": payload.get("research_id"),
        "research_type": payload.get("research_type"),
        "conclusion": payload.get("conclusion"),
        "known_limits": known,
        "negative_knowledge": negative,
        "known_limits_count": len(known),
        "mentions_survivorship_or_bias": any(marker in text for marker in markers),
        "mentions_price_only_applicability": any(
            marker in text for marker in ("price-only", "price_only", "纯价量")
        ),
    }


def input_hashes() -> dict[str, str]:
    return {
        "r387_daily_snapshots": sha256(R387_SNAPSHOTS),
        "r526_daily_snapshots": sha256(R526_SNAPSHOTS),
        "alt_hs300_required_fields": sha256(ALT_REQUIRED),
        "five_leg_required_fields": sha256(FIVE_LEG_REQUIRED),
        "industry_history": sha256(INDUSTRY_HISTORY),
        "kline_daily_enriched_manifest": manifest_digest(ENRICHED),
        "kline_index_daily_manifest": manifest_digest(INDEX_DAILY),
        "r530_runner": sha256(R530_RUNNER),
        "current_members_json": sha256(CURRENT_MEMBERS),
        "original_window_extension_probe_result": sha256(ORIGINAL_RESULT),
    }


def _read_ledger_snapshot() -> list[dict[str, Any]]:
    """Read the append-only ledger, retrying while another writer is mid-line."""
    if not LEDGER_RECORDS.is_file():
        raise FileNotFoundError(f"ledger records missing: {LEDGER_RECORDS}")
    last_error: Exception | None = None
    for _ in range(60):
        raw = LEDGER_RECORDS.read_text(encoding="utf-8")
        if raw and not raw.endswith("\n"):
            last_error = RuntimeError("ledger has a partial trailing line")
        else:
            try:
                return [
                    json.loads(line) for line in raw.splitlines() if line.strip()
                ]
            except json.JSONDecodeError as exc:
                last_error = exc
        time.sleep(0.2)
    raise RuntimeError(f"cannot read a coherent ledger snapshot: {last_error}")


def resolve_superseded_record_id() -> str:
    matches = [
        record
        for record in _read_ledger_snapshot()
        if (record.get("input_fingerprints") or {}).get("research_id")
        == SUPERSEDED_RESEARCH_ID
    ]
    if len(matches) != 1:
        raise RuntimeError(
            f"expected exactly one ledger record for {SUPERSEDED_RESEARCH_ID}, "
            f"found {len(matches)}"
        )
    return str(matches[0]["record_id"])


def compute() -> tuple[dict[str, Any], dict[str, bool], dict[str, str]]:
    membership = measure_membership()
    guard = probe_load_pit_membership()
    constraints = measure_hard_constraints()
    extension = measure_extension_kline()
    survivorship = measure_survivorship()
    survivorship["extension_window_fully_covered"] = extension["all_sessions_fully_covered"]
    original = measure_original_result()
    hashes = input_hashes()

    metrics: dict[str, Any] = {
        "membership": membership,
        "guard": guard,
        "hard_constraints": constraints,
        "extension_kline": extension,
        "survivorship": survivorship,
        "original_probe": original,
        "standard_validation": None,  # filled below
    }
    receipt = build_standard_validation_receipt(
        gbm={"status": "not_applicable"},
        parameter_mc={
            "status": "not_applicable",
            "reason": "read-only feasibility amendment; no parameter search and no return path",
        },
        artifacts=[],
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"standard validation receipt rejected: {checked['errors']}")
    metrics["standard_validation"] = receipt

    checks = {
        "r387_anti_join_zero": membership["common_only_r526_rows"] == 0,
        "r387_reverse_anti_join_zero_common": membership["common_only_r387_rows"] == 0,
        "name_differences_zero": membership["common_name_differences"] == 0,
        "extra_sessions_expected": membership["extra_session_count"] == EXPECTED_EXTRA_SESSIONS,
        "load_pit_membership_accepts_r387": guard["r387_accepts_300_per_session_guard"],
        "alt_required_ends_r526_end": constraints["alt_hs300_required_fields"]["matches_expected"],
        "five_leg_required_ends_r526_end": constraints["five_leg_required_fields"]["matches_expected"],
        "industry_ends_2026_10_14": constraints["industry_history"]["matches_expected"],
        "extension_kline_sessions_present": extension["kline_sessions_found"] == EXPECTED_EXTRA_SESSIONS,
        "extension_kline_all_sessions_fully_covered": extension["all_sessions_fully_covered"],
        "clean_kline_universe_has_expected_symbols": (
            survivorship["clean_kline_symbol_count"] == EXPECTED_CLEAN_SYMBOLS
        ),
        "current_members_covered_by_clean_kline": (
            len(survivorship["current_minus_clean"]) == EXPECTED_CURRENT_MISSING_CLEAN
        ),
        "r526_symbols_expected": survivorship["r526"]["symbol_count"] == EXPECTED_R526_SYMBOLS,
        "r526_missing_clean_kline_matches": (
            len(survivorship["r526_without_clean_kline_data"]) == EXPECTED_R526_MISSING_CLEAN
        ),
        "original_probe_result_hash_matches": original["matches_expected_sha256"],
        "original_probe_lacks_survivorship_limitation": not original[
            "mentions_survivorship_or_bias"
        ],
        "original_probe_lacks_price_only_wording": not original[
            "mentions_price_only_applicability"
        ],
    }
    return metrics, checks, hashes


def ensure_preregistration(hashes: dict[str, str]) -> None:
    runner_digest = sha256(Path(__file__).resolve())
    if PREREG.exists():
        payload = json.loads(PREREG.read_text(encoding="utf-8"))
        if payload.get("runner_sha256") != runner_digest:
            raise RuntimeError(
                "R579-WX2 runner hash no longer matches the frozen preregistration"
            )
        for name, expected in hashes.items():
            if (payload.get("input_hashes") or {}).get(name) != expected:
                raise RuntimeError(f"R579-WX2 input changed: {name}")
        if verify_sidecar(PREREG) != sha256(PREREG):
            raise RuntimeError("R579-WX2 preregistration sidecar mismatch")
        return

    prereg = ResearchPreregistration(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        question=(
            "Does the r387 window extension remove the survivorship bias that limits the "
            "historical R578 cross-section, and which limitations must that extension "
            "disclose?"
        ),
        hypothesis=(
            "r387 is a row-identical superset of r526 that adds 11 fully covered sessions, "
            "but the K-line store is a current-300-plus-residual panel, not a point-in-time "
            "panel; 159 of the 460 historical r526 members have no data at all in the clean "
            "K-line store, so the extension still carries survivorship bias and must not be "
            "reported as forward OOS."
        ),
        study_scope="research_only",
        runner=RUNNER,
        runner_sha256=runner_digest,
        data_source="project_r387_r526_kline_bundle",
        input_hashes=hashes,
        parameters={
            "standard_validation": {
                "suite_version": "v1",
                "gbm": {
                    "required": False,
                    "reason": "read-only feasibility amendment; no return path to stress",
                },
                "parameter_mc": {
                    "required": False,
                    "reason": "no parameter grid is searched in this amendment",
                },
            },
            "read_only": True,
            "rewrites_frozen_result": False,
            "amends_research_id": SUPERSEDED_RESEARCH_ID,
            "extension_window": {"start": str(EXTENSION_START), "end": str(EXTENSION_END)},
            "required_limitations": [
                "a_only_eleven_sessions",
                "b_price_volume_only",
                "c_survivorship_persists",
            ],
        },
        sample={"r526_end": str(R526_END), "r387_end": str(R387_END)},
        execution=ResearchExecutionContext(
            matching="not_applicable",
            cost_multiplier=1.0,
            leverage="none",
            max_exposure_pct=1.0,
        ),
        gates={
            "require_anti_join_zero": True,
            "require_name_differences_zero": True,
            "require_load_pit_membership_accepts_r387": True,
            "require_extension_fully_covered": True,
            "require_survivorship_gap_present": True,
            "require_no_data_mutation": True,
        },
        falsification_checks=[
            "r387_and_r526_profiles_recomputed",
            "common_session_anti_join_both_directions",
            "name_columns_compared_on_common_sessions",
            "real_load_pit_membership_invoked_on_r526_and_patched_r387",
            "required_field_max_dates_measured",
            "industry_history_max_date_measured",
            "extension_kline_coverage_measured_per_session",
            "clean_kline_universe_intersected_with_current_members",
            "r526_members_counted_against_clean_kline_symbols",
            "r578_window_cross_section_coverage_recounted",
            "original_probe_known_limits_scanned_for_survivorship_wording",
        ],
        output_policy=ResearchOutputPolicy(),
        created_at=datetime.now().astimezone(),
    )
    raw = (
        json.dumps(prereg.model_dump(mode="json"), ensure_ascii=False, indent=2, sort_keys=True)
        + "\n"
    ).encode("utf-8")
    write_immutable(PREREG, raw)


def render_markdown(metrics: dict[str, Any]) -> str:
    membership = metrics["membership"]
    r387 = membership["r387"]
    r526 = membership["r526"]
    guard = metrics["guard"]
    constraints = metrics["hard_constraints"]
    extension = metrics["extension_kline"]
    survivorship = metrics["survivorship"]
    window = survivorship["r578_window"]
    original = metrics["original_probe"]

    lines = [
        "# R579-WX2：r387 窗口扩展的幸存者偏差 amendment",
        "",
        "> 本证据是 `feasibility_probe` 的带日期 amendment（`R579-WX2`），"
        "只用于补齐原 `R579-WX` 预检缺失的第 3 项限定。",
        "> 只读审计：不重跑、不改写任何冻结结果；不声明可交易性、收益或生产可用。",
        "",
        "## 1. 本 amendment 存在的原因",
        "",
        "原产物 `r579_window_extension_probe_2026-12-04_result.{json,md}` 覆盖了两项限定：",
        "",
        "- (a) `+11 交易日` 远低于任何独立 OOS 门槛 —— 原 JSON 已写明。",
        "- (b) 仅适用于纯价量因子 —— 原 MD 有，原 JSON 无显式措辞。",
        "",
        "但第 3 项限定完全缺失：",
        "",
        "- (c) **扩展后仍含幸存者偏差** —— 原 JSON 与 MD 全文均未出现。",
        "",
        "本 amendment **不修改原字节**，只新增带日期的新证据。",
        "",
        "## 2. 原结果指纹（只读引用）",
        "",
        "| 项 | 值 |",
        "| --- | --- |",
        f"| path | `{original['path']}` |",
        f"| sha256 | `{original['sha256']}` |",
        f"| 与预期指纹一致 | {'是' if original['matches_expected_sha256'] else '否'} |",
        f"| research_id | `{original['research_id']}` |",
        f"| known_limits 条数 | {original['known_limits_count']} |",
        f"| 是否提到 survivor/bias | {'是' if original['mentions_survivorship_or_bias'] else '否'} |",
        "",
        "## 3. r387 vs r526 名单复核",
        "",
        "| 项 | r387 | r526 |",
        "| --- | ---: | ---: |",
        f"| rows | {r387['rows']} | {r526['rows']} |",
        f"| sessions | {r387['sessions']} | {r526['sessions']} |",
        f"| distinct symbols | {r387['symbols']} | {r526['symbols']} |",
        f"| 每 session symbol 数 | {r387['session_symbol_counts']} | {r526['session_symbol_counts']} |",
        f"| 起始 | {r387['start']} | {r526['start']} |",
        f"| 结束 | {r387['end']} | {r526['end']} |",
        "",
        f"- 共同 session：{membership['common_sessions']}",
        f"- 仅在 r526：{membership['common_only_r526_rows']} 行",
        f"- 仅在 r387（共同 session 内）：{membership['common_only_r387_rows']} 行",
        f"- name 差异：{membership['common_name_differences']} 行",
        f"- r387 多出的 session（{membership['extra_session_count']} 个）："
        f"{', '.join(membership['extra_sessions'])}",
        "",
        "## 4. 真实 `load_pit_membership` 校验",
        "",
        f"- r526（未打补丁）：{guard['r526_unpatched']['sessions']} sessions，"
        f"每 session {guard['r526_unpatched']['session_symbol_counts']}。",
        f"- r387（仅替换模块级 `PIT_BUNDLE` 常量后调用真实函数）："
        f"{guard['r387_patched_bundle']['sessions'] if guard['r387_patched_bundle'] else '调用失败'} sessions，"
        f"每 session {guard['r387_patched_bundle']['session_symbol_counts'] if guard['r387_patched_bundle'] else guard['r387_patched_error']}。",
        f"- 是否通过 300-per-session 校验：**{'是' if guard['r387_accepts_300_per_session_guard'] else '否'}**。",
        "",
        "## 5. 扩展的硬约束",
        "",
        "| 数据 | 最大日期 | 期望 | 一致 |",
        "| --- | --- | --- | --- |",
        f"| `alt_hs300_required_fields` | {constraints['alt_hs300_required_fields']['max_date']} | "
        f"{constraints['alt_hs300_required_fields']['expected_max_date']} | "
        f"{'是' if constraints['alt_hs300_required_fields']['matches_expected'] else '否'} |",
        f"| `five_leg_required_fields` | {constraints['five_leg_required_fields']['max_date']} | "
        f"{constraints['five_leg_required_fields']['expected_max_date']} | "
        f"{'是' if constraints['five_leg_required_fields']['matches_expected'] else '否'} |",
        f"| `industry_history.effective_date` | {constraints['industry_history']['max_effective_date']} | "
        f"{constraints['industry_history']['expected_max_effective_date']} | "
        f"{'是' if constraints['industry_history']['matches_expected'] else '否'} |",
        "",
        "## 6. 扩展窗口 K 线覆盖（2026-11-06 → 2026-11-20）",
        "",
        f"- 找到 {extension['kline_sessions_found']} 个 K 线分区。",
        f"- 每 session 命中价格的 r387 成员数最小：{extension['min_members_with_price']}；"
        f"最大缺失：{extension['max_members_missing_price']}。",
        f"- 11 个 session 是否全部 300/300：**{'是' if extension['all_sessions_fully_covered'] else '否'}**。",
        "",
        "| date | r387 want | K 线行数 | K 线 symbol 数 | 有价格成员 | 缺失 |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in extension["sessions"]:
        lines.append(
            f"| {row['date']} | {row['r387_want']} | {row['kline_rows']} | "
            f"{row['kline_symbols']} | {row['members_with_price']} | "
            f"{row['members_missing_price']} |"
        )

    lines += [
        "",
        "## 7. 扩展不能消除幸存者偏差（本 amendment 的核心证据）",
        "",
        "### 7.1 K 线库的宇宙",
        "",
        "| 项 | 值 |",
        "| --- | ---: |",
        f"| enriched 分区总数 | {survivorship['enriched_partitions_total']} |",
        f"| 干净分区数 | {survivorship['enriched_partitions_clean']} |",
        f"| 实际存在的污染分区 | {survivorship['contaminated_present']} |",
        f"| 全部分区 distinct symbol | {survivorship['all_kline_symbol_count']} |",
        f"| 干净分区 distinct symbol | {survivorship['clean_kline_symbol_count']} |",
        f"| 当前名单（as_of={survivorship['current_members_meta']['as_of']}, "
        f"source={survivorship['current_members_meta']['source']}） | "
        f"{survivorship['current_members_meta']['count']} |",
        "",
        f"- 干净 K 线 − 当前名单：{survivorship['clean_minus_current']}",
        f"- 当前名单 − 干净 K 线：{survivorship['current_minus_clean']}",
        "",
        "### 7.2 r526 历史成员 vs 干净 K 线",
        "",
        "| 项 | 值 |",
        "| --- | ---: |",
        f"| r526 distinct symbol | {survivorship['r526']['symbol_count']} |",
        f"| 不在当前名单 | {survivorship['r526_not_in_current']} |",
        f"| 在干净 K 线中完全无数据 | {len(survivorship['r526_without_clean_kline_data'])} |",
        f"| 连污染分区也无数据 | {len(survivorship['r526_without_any_kline_data'])} |",
        f"| 仅出现在污染分区 | {len(survivorship['r526_only_in_contaminated_partitions'])} |",
        "",
        "彻底缺失的 symbol：",
        "",
        f"`{' '.join(survivorship['r526_without_any_kline_data']) or '(none)'}`",
        "",
        "### 7.3 R578 窗口的横截面损失（2022-05-05 → 2026-11-05）",
        "",
        f"- sessions：{window['sessions']}（其中全市场快照 {window['full_market_snapshot_sessions']} 个，"
        f"干净 session {window['clean_sessions']} 个）",
        f"- `have_all`：min {window['have_all']['min']} / median {window['have_all']['median']} / "
        f"max {window['have_all']['max']}",
        f"- `have_clean`：min {window['have_clean']['min']} / median {window['have_clean']['median']} / "
        f"max {window['have_clean']['max']}",
        f"- `missing_clean`：min {window['missing_clean']['min']} / median {window['missing_clean']['median']} / "
        f"max {window['missing_clean']['max']}",
        f"- `have_clean < 250`：{window['have_lt_250']} / {window['clean_sessions']}",
        f"- `have_clean < 200`：{window['have_lt_200']}；`have_clean < 30`：{window['have_lt_30']}",
        "",
        "| 年 | sessions | missing_clean min | median | max |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for year, summary in window["missing_clean_by_year"].items():
        lines.append(
            f"| {year} | {summary['count']} | {summary['min']} | {summary['median']} | {summary['max']} |"
        )

    transitions = window["missing_clean_transitions"]
    lines += [
        "",
        f"逐日相邻差（{transitions['pairs']} 对）：上升 {transitions['increases']}、"
        f"下降 {transitions['decreases']}、持平 {transitions['flat']}。",
        "",
        "### 7.4 对照：扩展窗口 300/300 vs 历史中位数 248/300",
        "",
        f"- 扩展 11 个 session：全部 300/300、缺失 0（`all_sessions_fully_covered="
        f"{survivorship['extension_window_fully_covered']}`）。",
        f"- R578 窗口干净 session 中位数：{window['have_clean']['median']}/300；"
        f"{window['have_lt_250']}/{window['clean_sessions']} 个 session 低于 250。",
        "- 这两组数字并列说明：扩展窗口的「完整」来自它位于最近 11 个交易日，"
        "**不是**历史横截面已经补齐。",
        "",
        "## 8. 三项限定（明示）",
        "",
        f"**(a)** {REQUIRED_LIMIT_A}",
        "",
        f"**(b)** {REQUIRED_LIMIT_B}",
        "",
        f"**(c)** {REQUIRED_LIMIT_C}",
        "",
        "## 9. 不能推出的结论",
        "",
        "- 不能把 r387 的 +11 交易日当作前向 OOS 证据。",
        "- 不能据此扩展 R578 的宏观门控组合。",
        "- 不能声明任何策略可交易或可上生产。",
        "- 本 amendment 不重算、不改写、也不重新评价 R578 的任何收益指标。",
        "",
        "## 10. 已知限制",
        "",
        "- `load_pit_membership` 硬编码 r526 bundle 路径；本预检只替换模块级 `PIT_BUNDLE` 常量，"
        "函数体与校验逻辑未改动。",
        f"- 本 amendment 不修改原 `{ORIGINAL_STEM}_result` 的任何字节"
        f"（sha256 `{EXPECTED_ORIGINAL_RESULT_SHA256}`）。",
        "- 本 amendment 不重算、不改变任何收益指标。",
        "- 本预检不做收益计算、不做因子 IC、不做组合回测。",
        "",
    ]
    return "\n".join(lines)


def _bind_with_retry(
    *,
    evidence_paths: list[Path],
    payload: dict[str, Any],
    superseded: str,
) -> tuple[Any, bool]:
    """Append the binding, retrying only while another writer owns the file lock."""
    for attempt in range(60):
        try:
            payload["supersedes_record_id"] = superseded
            return bind_research_evidence(
                DATA,
                operation=OPERATION,
                evidence_paths=evidence_paths,
                research_id=RESEARCH_ID,
                payload=payload,
            )
        except Exception as exc:  # narrow by class name to avoid importing platform details
            if type(exc).__name__ != "FileLockUnavailableError" or attempt == 59:
                raise
            time.sleep(0.5)
    raise RuntimeError("unreachable")


def publish(metrics: dict[str, Any], checks: dict[str, bool]) -> dict[str, Any]:
    result = ResearchResultEnvelope(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        runner=RUNNER,
        runner_sha256=sha256(Path(__file__).resolve()),
        preregistration_sha256=verify_sidecar(PREREG),
        generated_at=datetime.now().astimezone(),
        conclusion="data_gap",
        gate_results={"pass": all(checks.values()), "checks": checks},
        metrics=metrics,
        source_result_hashes=[
            EXPECTED_ORIGINAL_RESULT_SHA256,
            sha256(R387_SNAPSHOTS),
            sha256(R526_SNAPSHOTS),
        ],
        known_limits=[
            REQUIRED_LIMIT_A,
            REQUIRED_LIMIT_B,
            REQUIRED_LIMIT_C,
            "load_pit_membership hardcodes the r526 bundle path; the probe patches only "
            "that module-level constant",
            f"this amendment does not modify the original {ORIGINAL_STEM}_result bytes "
            f"(sha256 {EXPECTED_ORIGINAL_RESULT_SHA256})",
            "this amendment does not recompute or change any return metric",
        ],
        negative_knowledge=[
            "+11 trading days must not be reported as forward OOS",
            "the 300/300 coverage observed in the 11 extension sessions is a recency "
            "effect, not evidence that the historical cross-section is complete",
            "the r387 membership cannot extend the R578 macro-gated portfolio because "
            "its required fields stop at 2026-11-05",
            "the K-line store is a current-300-plus-residual panel, not a point-in-time panel",
        ],
        output_policy=ResearchOutputPolicy(),
    )
    errors = validate_result_for_preregistration(
        ResearchPreregistration.model_validate_json(PREREG.read_bytes()),
        result,
        preregistration_sha256=sha256(PREREG),
    )
    if errors:
        raise RuntimeError(f"result/preregistration mismatch: {errors}")

    stem = PREREG.name.removesuffix("_preregistration.json")
    result_path = PREREG.with_name(stem + "_result.json")
    markdown_path = PREREG.with_name(stem + "_result.md")
    fresh_metrics = json.loads(json.dumps(metrics, ensure_ascii=False, default=str))
    gate_payload = {"pass": all(checks.values()), "checks": checks}

    if result_path.exists() or markdown_path.exists():
        verify_sidecar(result_path)
        verify_sidecar(markdown_path)
        published = ResearchResultEnvelope.model_validate_json(result_path.read_bytes())
        if published.metrics != fresh_metrics:
            raise RuntimeError("published metrics differ from freshly recomputed metrics")
        if published.gate_results != gate_payload:
            raise RuntimeError("published gate results differ from freshly recomputed gates")
        markdown = markdown_path.read_text(encoding="utf-8")
    else:
        raw = (
            json.dumps(result.model_dump(mode="json"), ensure_ascii=False, indent=2, sort_keys=True)
            + "\n"
        ).encode("utf-8")
        markdown = render_markdown(metrics)
        write_immutable(result_path, raw)
        write_immutable(markdown_path, markdown.encode("utf-8"))

    superseded = resolve_superseded_record_id()
    record, created = _bind_with_retry(
        evidence_paths=[result_path, markdown_path],
        payload={
            "verdict": result.conclusion,
            "reason": "; ".join(result.known_limits),
            "supersedes_record_id": superseded,
            "input_fingerprints": {
                "research_type": RESEARCH_TYPE,
                "preregistration_sha256": sha256(PREREG),
                "runner_sha256": sha256(Path(__file__).resolve()),
                "result_sha256": sha256(result_path),
                "markdown_sha256": sha256(markdown_path),
                "attachments": {},
                "formal_evidence_manifest_sha256": None,
            },
            "metrics": result.metrics,
        },
        superseded=superseded,
    )
    return {
        "research_id": RESEARCH_ID,
        "result": result_path.relative_to(ROOT).as_posix(),
        "markdown": markdown_path.relative_to(ROOT).as_posix(),
        "result_sha256": sha256(result_path),
        "markdown_sha256": sha256(markdown_path),
        "gate": gate_payload,
        "supersedes_record_id": superseded,
        "ledger_sequence": record.sequence,
        "ledger_record_id": record.record_id,
        "ledger_created": created,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="compute and print metrics without writing the preregistration or publishing",
    )
    args = parser.parse_args()

    metrics, checks, hashes = compute()
    if args.dry_run:
        print(
            json.dumps(
                {"gate": {"pass": all(checks.values()), "checks": checks}, "metrics": metrics},
                ensure_ascii=False,
                indent=2,
                default=str,
            )
        )
        return 0

    if not all(checks.values()):
        failed = sorted(name for name, value in checks.items() if not value)
        raise RuntimeError(f"R579-WX2 gates failed: {failed}")

    # The preregistration is written last so a failed dry run never freezes a
    # runner hash that cannot be matched back to the final byte layout.
    ensure_preregistration(hashes)
    print(json.dumps(publish(metrics, checks), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
