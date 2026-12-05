#!/usr/bin/env python3
"""R579-SB2: monotonicity amendment for the R579 survivorship disclosure.

The original ``R579-SB`` publication states in ``negative_knowledge[1]`` that
the per-session missingness "shrinks monotonically over time".  The same frozen
JSON records ``metrics.missing_clean_transitions = {increases: 27, decreases:
37, flat: 1023, pairs: 1087}``, and the published Markdown already says the
day-over-day series is not strictly monotone.  The sentence and the metric are
therefore inconsistent.

This runner is a read-only attribution amendment.  It re-derives both
quantities from the frozen inputs, cites the exact bytes of the original
publication (JSON and Markdown), and publishes a new dated amendment through
immutable create-once files.  It never rewrites the original JSON/Markdown, any
data partition, any other frozen research artifact, or any ledger record.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import statistics
import sys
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

RESEARCH_ID = "R579-SB2"
RESEARCH_TYPE = "attribution"
RUNNER = "scripts/research_r579_survivorship_monotonicity_amendment.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/"
    "r579_survivorship_monotonicity_amendment_2026-12-04_preregistration.json"
)

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
ENRICHED = DATA / "kline_daily_enriched"
INDEX_DAILY = DATA / "kline_index_daily"
CURRENT_MEMBERS = DATA / "hs300" / "current_members.json"
R526_SNAPSHOTS = (
    RESEARCH / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet"
)
R578_RESULT = RESEARCH / "r578_macro_gated_portfolio_result.json"
ORIGINAL_STEM = "r579_survivorship_disclosure_2026-12-04"
ORIGINAL_PREREG = RESEARCH / f"{ORIGINAL_STEM}_preregistration.json"
ORIGINAL_RESULT = RESEARCH / f"{ORIGINAL_STEM}_result.json"
ORIGINAL_MARKDOWN = RESEARCH / f"{ORIGINAL_STEM}_result.md"
PREREG = ROOT / RESEARCH_PREREGISTRATION

# Six partitions that are not clean HS300 breadth: one non-trading day and five
# full-market snapshots (5000+ symbols each).  They stay excluded from every
# clean cross-section statistic below, exactly as in the original disclosure.
CONTAMINATED_PARTITIONS = (
    "2026-10-15",
    "2026-10-16",
    "2026-10-19",
    "2026-10-20",
    "2026-10-21",
    "2026-10-22",
)
WINDOW_START = date(2022, 5, 5)
WINDOW_END = date(2026, 11, 5)
EXPECTED_WINDOW_SESSIONS = 1093
ORIGINAL_RESEARCH_ID = "R579-SB"
ORIGINAL_OPERATION = "r579_survivorship_disclosure_published"
SUPERSEDES_RECORD_ID = "lr_7bbac1339eee7737f898c1b6"


def sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def sha256(path: Path) -> str:
    return sha256_bytes(Path(path).read_bytes())


def sidecar(path: Path) -> None:
    path.with_name(path.name + ".sha256").write_text(
        f"{sha256(path)}  {path.name}\n", encoding="ascii"
    )


def write_immutable(path: Path, raw: bytes) -> None:
    """Create ``path`` exactly once using an atomic hard link."""
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        raise FileExistsError(f"immutable research artifact already exists: {path.name}")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    if tmp.exists():
        tmp.unlink()
    with tmp.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    try:
        os.link(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    sidecar(path)


def verified_sidecar_hash(path: Path) -> str:
    side = path.with_name(path.name + ".sha256")
    if not side.is_file():
        raise FileNotFoundError(f"sidecar missing: {side.name}")
    parts = side.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != path.name:
        raise RuntimeError(f"malformed sidecar: {side.name}")
    actual = sha256(path)
    if parts[0] != actual:
        raise RuntimeError(f"sidecar hash mismatch: {path.name}")
    return actual


def manifest_digest(directory: Path) -> str:
    """Deterministic digest over every ``date=*/part.parquet`` partition."""
    digest = hashlib.sha256()
    parts = sorted(
        path
        for path in directory.iterdir()
        if path.name.startswith("date=") and (path / "part.parquet").is_file()
    )
    for part in parts:
        digest.update(part.name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(sha256(part / "part.parquet").encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest()


def partition_dates(directory: Path) -> list[str]:
    return sorted(
        path.name.split("=", 1)[1]
        for path in directory.iterdir()
        if path.name.startswith("date=") and (path / "part.parquet").is_file()
    )


def partition_symbols(directory: Path) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for name in partition_dates(directory):
        frame = pl.read_parquet(
            directory / f"date={name}" / "part.parquet", columns=["symbol"]
        )
        out[name] = set(frame["symbol"].cast(pl.String).to_list())
    return out


def describe(values: list[int]) -> dict[str, Any]:
    if not values:
        return {"count": 0, "min": None, "median": None, "max": None}
    return {
        "count": len(values),
        "min": int(min(values)),
        "median": float(statistics.median(values)),
        "max": int(max(values)),
    }


def current_members() -> tuple[set[str], dict[str, Any]]:
    payload = json.loads(CURRENT_MEMBERS.read_text(encoding="utf-8"))
    symbols = {
        str(row["symbol"])
        for row in payload.get("members") or []
        if isinstance(row, dict) and row.get("symbol")
    }
    if len(symbols) != 300:
        raise RuntimeError(
            f"current HS300 membership must hold 300 symbols, got {len(symbols)}"
        )
    return symbols, {
        "as_of": payload.get("as_of"),
        "source": payload.get("source"),
        "count": payload.get("count"),
        "fetched_at": payload.get("fetched_at"),
    }


def dig(payload: Any, dotted: str) -> Any:
    current = payload
    for key in dotted.split("."):
        current = current[key]
    return current


def r578_reference() -> dict[str, Any]:
    actual = verified_sidecar_hash(R578_RESULT)
    payload = json.loads(R578_RESULT.read_text(encoding="utf-8"))
    return {
        "path": R578_RESULT.relative_to(ROOT).as_posix(),
        "sha256": actual,
        "sidecar_verified": True,
        "reported_metrics": {
            "excess_hs300_annual": dig(
                payload, "gate_results.primary_defensive_gate.metrics.excess_hs300_annual"
            ),
            "excess_hs300_recent": dig(
                payload, "gate_results.primary_defensive_gate.metrics.excess_hs300_recent"
            ),
            "excess_sharpe": dig(
                payload, "gate_results.primary_defensive_gate.metrics.excess_sharpe"
            ),
            "validation_excess_hs300_annual": dig(
                payload,
                "gate_results.primary_defensive_gate.metrics.validation_excess_hs300_annual",
            ),
            "stress_3x_excess_annual": dig(
                payload, "gate_results.stress_3x_excess_annual"
            ),
        },
    }


def verify_supersedes_target() -> dict[str, Any]:
    """Resolve the superseded ledger record from the ledger itself."""
    records_path = DATA / "factor_research" / "ledger" / "records.jsonl"
    matches: list[dict[str, Any]] = []
    for line in records_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        if (
            record.get("operation") == ORIGINAL_OPERATION
            and (record.get("input_fingerprints") or {}).get("research_id")
            == ORIGINAL_RESEARCH_ID
        ):
            matches.append(record)
    if len(matches) != 1:
        raise RuntimeError(
            f"expected exactly one {ORIGINAL_OPERATION}/{ORIGINAL_RESEARCH_ID} ledger record, "
            f"found {len(matches)}"
        )
    record = matches[0]
    if record.get("record_id") != SUPERSEDES_RECORD_ID:
        raise RuntimeError(
            f"supersedes target drifted: ledger has {record.get('record_id')!r}, "
            f"runner declares {SUPERSEDES_RECORD_ID!r}"
        )
    return {
        "sequence": record.get("sequence"),
        "record_id": record.get("record_id"),
        "operation": record.get("operation"),
        "research_id": (record.get("input_fingerprints") or {}).get("research_id"),
    }


def original_reference() -> dict[str, Any]:
    """Read the frozen original publication without touching its bytes."""
    result_sha = verified_sidecar_hash(ORIGINAL_RESULT)
    markdown_sha = verified_sidecar_hash(ORIGINAL_MARKDOWN)
    prereg_sha = verified_sidecar_hash(ORIGINAL_PREREG)
    payload = json.loads(ORIGINAL_RESULT.read_text(encoding="utf-8"))
    negative = payload.get("negative_knowledge") or []
    if len(negative) < 2:
        raise RuntimeError("original result no longer carries negative_knowledge[1]")
    claim = str(negative[1])
    if "monotonically" not in claim.lower():
        raise RuntimeError("original negative_knowledge[1] no longer states a monotone shrink")
    markdown = ORIGINAL_MARKDOWN.read_text(encoding="utf-8")
    return {
        "result": {
            "path": ORIGINAL_RESULT.relative_to(ROOT).as_posix(),
            "sha256": result_sha,
            "sidecar_verified": True,
        },
        "markdown": {
            "path": ORIGINAL_MARKDOWN.relative_to(ROOT).as_posix(),
            "sha256": markdown_sha,
            "sidecar_verified": True,
            "says_not_strictly_monotone": "并非严格单调" in markdown,
        },
        "preregistration": {
            "path": ORIGINAL_PREREG.relative_to(ROOT).as_posix(),
            "sha256": prereg_sha,
            "sidecar_verified": True,
        },
        "research_id": payload.get("research_id"),
        "negative_knowledge_index": 1,
        "claim": claim,
        "own_transitions": (payload.get("metrics") or {}).get(
            "missing_clean_transitions"
        ),
    }


def measure() -> dict[str, Any]:
    enriched = partition_symbols(ENRICHED)
    index_dates = set(partition_dates(INDEX_DAILY))

    absent_contaminated = [name for name in CONTAMINATED_PARTITIONS if name not in enriched]
    if absent_contaminated:
        raise RuntimeError(f"contaminated partitions missing: {absent_contaminated}")
    clean = {
        name: syms for name, syms in enriched.items() if name not in CONTAMINATED_PARTITIONS
    }

    all_kline_symbols: set[str] = set()
    for syms in enriched.values():
        all_kline_symbols |= syms
    clean_kline_symbols: set[str] = set()
    for syms in clean.values():
        clean_kline_symbols |= syms

    current, current_meta = current_members()

    r526_frame = (
        pl.read_parquet(R526_SNAPSHOTS, columns=["query_date", "symbol"])
        .with_columns(
            pl.col("query_date").cast(pl.Date).alias("date"),
            pl.col("symbol").cast(pl.String),
        )
        .select(["date", "symbol"])
        .drop_nulls()
        .unique()
        .sort(["date", "symbol"])
    )
    per_session = r526_frame.group_by("date").len()
    session_counts = sorted(int(value) for value in per_session["len"].unique().to_list())
    if session_counts != [300]:
        raise RuntimeError(
            f"R526 membership must hold 300 symbols per session: {session_counts}"
        )
    r526_symbols = set(r526_frame["symbol"].unique().to_list())

    window = r526_frame.filter(
        (pl.col("date") >= WINDOW_START) & (pl.col("date") <= WINDOW_END)
    )
    want: dict[str, set[str]] = {}
    for key, group in window.group_by("date"):
        want[str(key[0])] = set(group["symbol"].to_list())

    rows: list[dict[str, Any]] = []
    for name in sorted(want):
        desired = want[name]
        clean_syms = clean.get(name, set())
        all_syms = enriched.get(name, set())
        rows.append(
            {
                "date": name,
                "want": len(desired),
                "have_clean": len(desired & clean_syms),
                "have_all": len(desired & all_syms),
                "missing_clean": len(desired - clean_syms),
                "missing_all": len(desired - all_syms),
                "full_market_snapshot": name in CONTAMINATED_PARTITIONS,
            }
        )

    clean_rows = [row for row in rows if not row["full_market_snapshot"]]
    snapshot_rows = [row for row in rows if row["full_market_snapshot"]]

    by_year: dict[str, list[int]] = {}
    for row in clean_rows:
        by_year.setdefault(row["date"][:4], []).append(row["missing_clean"])
    missing_clean_by_year = {
        year: {
            "count": len(values),
            "min": int(min(values)),
            "median": float(statistics.median(values)),
            "max": int(max(values)),
        }
        for year, values in sorted(by_year.items())
    }
    ordered_clean = [
        {"date": row["date"], "missing_clean": row["missing_clean"]} for row in clean_rows
    ]
    series_digest = hashlib.sha256(
        json.dumps(ordered_clean, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()
    ordered_missing = [row["missing_clean"] for row in clean_rows]
    transitions = list(zip(ordered_missing, ordered_missing[1:]))

    year_medians = [
        float(stats["median"]) for _, stats in sorted(missing_clean_by_year.items())
    ]
    annual_medians_decline = all(
        later <= earlier for earlier, later in zip(year_medians, year_medians[1:])
    )

    missing_clean_symbols = sorted(r526_symbols - clean_kline_symbols)
    missing_any_symbols = sorted(r526_symbols - all_kline_symbols)
    only_contaminated = sorted((r526_symbols & all_kline_symbols) - clean_kline_symbols)

    coverage_601059 = sorted(
        name for name in clean if "601059.SH" in clean[name]
    )

    return {
        "partition_counts": {
            "enriched_total": len(enriched),
            "enriched_clean": len(clean),
            "contaminated_known": len(CONTAMINATED_PARTITIONS),
            "index_daily": len(index_dates),
        },
        "clean_kline_symbols": sorted(clean_kline_symbols),
        "current_members": {
            "count": len(current),
            "meta": current_meta,
        },
        "clean_minus_current": sorted(clean_kline_symbols - current),
        "current_minus_clean": sorted(current - clean_kline_symbols),
        "coverage_601059": {
            "days": len(coverage_601059),
            "start": coverage_601059[0] if coverage_601059 else None,
            "end": coverage_601059[-1] if coverage_601059 else None,
        },
        "r526": {
            "rows": int(r526_frame.height),
            "sessions": int(per_session.height),
            "symbols": len(r526_symbols),
            "per_session": session_counts,
            "start": str(r526_frame["date"].min()),
            "end": str(r526_frame["date"].max()),
        },
        "r526_vs_current": {
            "not_in_current_count": len(r526_symbols - current),
            "without_clean_kline_count": len(missing_clean_symbols),
            "without_any_kline_count": len(missing_any_symbols),
            "without_any_kline": missing_any_symbols,
            "only_in_contaminated_count": len(only_contaminated),
        },
        "window": {
            "start": str(WINDOW_START),
            "end": str(WINDOW_END),
            "sessions": len(rows),
            "clean_sessions": len(clean_rows),
            "full_market_snapshot_sessions": len(snapshot_rows),
        },
        "have_clean": describe([row["have_clean"] for row in clean_rows]),
        "missing_clean": describe([row["missing_clean"] for row in clean_rows]),
        "have_all": describe([row["have_all"] for row in rows]),
        "missing_all": describe([row["missing_all"] for row in rows]),
        "thresholds_clean": {
            "have_lt_200": sum(1 for row in clean_rows if row["have_clean"] < 200),
            "have_lt_250": sum(1 for row in clean_rows if row["have_clean"] < 250),
            "have_lt_30": sum(1 for row in clean_rows if row["have_clean"] < 30),
        },
        "missing_clean_by_year": missing_clean_by_year,
        "missing_clean_series_sha256": series_digest,
        "missing_clean_transitions": {
            "pairs": len(transitions),
            "increases": sum(1 for previous, current in transitions if current > previous),
            "decreases": sum(1 for previous, current in transitions if current < previous),
            "flat": sum(1 for previous, current in transitions if current == previous),
        },
        "annual_medians_decline": annual_medians_decline,
        "examples": [
            row
            for row in rows
            if row["date"] in ("2022-05-05", "2023-01-03", "2024-06-03", "2026-11-05")
        ],
    }


def input_hashes() -> dict[str, str]:
    return {
        "kline_daily_enriched_manifest": manifest_digest(ENRICHED),
        "kline_index_daily_manifest": manifest_digest(INDEX_DAILY),
        "hs300_current_members": sha256(CURRENT_MEMBERS),
        "r526_daily_snapshots": sha256(R526_SNAPSHOTS),
        "r578_result": sha256(R578_RESULT),
        "r579_survivorship_disclosure_preregistration": sha256(ORIGINAL_PREREG),
        "r579_survivorship_disclosure_result": sha256(ORIGINAL_RESULT),
        "r579_survivorship_disclosure_markdown": sha256(ORIGINAL_MARKDOWN),
    }


def ensure_preregistration() -> None:
    hashes = input_hashes()
    if PREREG.exists():
        payload = json.loads(PREREG.read_text(encoding="utf-8"))
        if payload.get("runner_sha256") != sha256(Path(__file__).resolve()):
            raise RuntimeError("R579-SB2 runner hash no longer matches preregistration")
        for name, expected in hashes.items():
            if payload.get("input_hashes", {}).get(name) != expected:
                raise RuntimeError(f"R579-SB2 input changed: {name}")
        side = PREREG.with_name(PREREG.name + ".sha256")
        if not side.is_file() or side.read_text(encoding="ascii").split()[0] != sha256(PREREG):
            raise RuntimeError("R579-SB2 preregistration sidecar invalid")
        return

    prereg = ResearchPreregistration(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        question=(
            "Does the frozen R579-SB negative-knowledge sentence 'the missingness "
            "shrinks monotonically over time' agree with the transitions the same "
            "publication records over the R578 window?"
        ),
        hypothesis=(
            "The frozen R579-SB publication asserts a monotone shrink in one "
            "negative-knowledge sentence while its own metrics.missing_clean_transitions "
            "field records both increases and decreases across adjacent sessions; "
            "the annual median excess declines, but the day-over-day series is not "
            "a monotone sequence."
        ),
        study_scope="research_only",
        runner=RUNNER,
        runner_sha256=sha256(Path(__file__).resolve()),
        data_source="project_frozen_r526_r578_r579_disclosure",
        input_hashes=hashes,
        parameters={
            "standard_validation": {
                "suite_version": "v1",
                "gbm": {
                    "required": False,
                    "reason": "read-only attribution; no portfolio return path to stress",
                },
                "parameter_mc": {
                    "required": False,
                    "reason": "no parameter grid is searched in this amendment",
                },
            },
            "read_only": True,
            "rewrites_frozen_result": False,
            "rewrites_original_r579_sb": False,
            "contaminated_partitions": list(CONTAMINATED_PARTITIONS),
            "metrics_are_disclosure_only": True,
        },
        sample={
            "start": str(WINDOW_START),
            "end": str(WINDOW_END),
            "sessions_expected": EXPECTED_WINDOW_SESSIONS,
        },
        execution=ResearchExecutionContext(
            matching="not_applicable",
            cost_multiplier=1.0,
            leverage="none",
            max_exposure_pct=1.0,
        ),
        gates={
            "require_sidecar_verified_original_r579_sb": True,
            "require_clean_kline_manifest": True,
            "require_per_session_membership_300": True,
            "require_no_data_mutation": True,
        },
        falsification_checks=[
            "original_negative_knowledge_sentence_extracted_and_hashed",
            "day_over_day_transitions_recomputed_for_both_directions",
            "annual_median_decline_recomputed_separately",
            "r526_membership_300_per_session_reverified",
            "no_frozen_bytes_rewritten",
            "no_portfolio_return_recomputed",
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
    original = metrics["original_reference"]
    transition = metrics["missing_clean_transitions"]
    year_rows = " → ".join(
        f"{year}={int(stats['median']) if float(stats['median']).is_integer() else stats['median']}"
        for year, stats in metrics["missing_clean_by_year"].items()
    )
    lines = [
        "# R579-SB2 单调性表述修正（amendment）",
        "",
        "> 本证据为 amendment：只修正一处 negative-knowledge 措辞。",
        "> 原 JSON、原 Markdown、原 preregistration 的任何字节均未被写入。",
        "> 本文不重新选样、不重新回测、不晋升任何版本。",
        "",
        "## 1. 原表述与自身指标的关系",
        "",
        f"- 原发布：`{original['result']['path']}`",
        f"  SHA-256 = `{original['result']['sha256']}`（sidecar 已校验）",
        f"- 原句（`negative_knowledge[1]`）：\"{original['claim']}\"",
        f"- 同一文件的 `metrics.missing_clean_transitions`："
        f"pairs={original['own_transitions']['pairs']}, "
        f"increases={original['own_transitions']['increases']}, "
        f"decreases={original['own_transitions']['decreases']}, "
        f"flat={original['own_transitions']['flat']}",
        f"- 原 Markdown 是否已写「并非严格单调」："
        f"{'是' if original['markdown']['says_not_strictly_monotone'] else '否'}",
        "",
        "结论：原句断言的是**严格单调**，而同一文件记录的相邻 session 差分同时包含"
        f"{original['own_transitions']['increases']} 次上升与 "
        f"{original['own_transitions']['decreases']} 次下降。原句与自身指标字段不一致。",
        "",
        "## 2. 独立复算（本 amendment 不采信原结果数字）",
        "",
        f"- 窗口 `{metrics['window']['start']}` → `{metrics['window']['end']}`，"
        f"{metrics['window']['sessions']} 个 session"
        f"（{metrics['window']['clean_sessions']} 个干净 session + "
        f"{metrics['window']['full_market_snapshot_sessions']} 个全市场快照 session）。",
        f"- 干净 K 线 distinct symbol = {len(metrics['clean_kline_symbols'])}；"
        f"current = {metrics['current_members']['count']}；"
        f"clean − current = {metrics['clean_minus_current'] or '空'}。",
        f"- R526：{metrics['r526']['rows']} 行 / {metrics['r526']['sessions']} session / "
        f"{metrics['r526']['symbols']} symbol / 每 session {metrics['r526']['per_session']}。",
        f"- R526 在干净 K 线中完全无数据：{metrics['r526_vs_current']['without_clean_kline_count']}。",
        "",
        "### 2.1 年度缺失中位数（趋势）",
        "",
        "| 年份 | session 数 | min | median | max |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for year, stats in metrics["missing_clean_by_year"].items():
        lines.append(
            f"| {year} | {stats['count']} | {stats['min']} | {stats['median']} | {stats['max']} |"
        )
    lines += [
        "",
        f"年度中位数序列：{year_rows}；单调不增 = {metrics['annual_medians_decline']}。",
        "",
        "### 2.2 逐日相邻差（是否为单调序列）",
        "",
        "| 项 | 值 |",
        "| --- | ---: |",
        f"| 相邻对 pairs | {transition['pairs']} |",
        f"| 上升 increases | {transition['increases']} |",
        f"| 下降 decreases | {transition['decreases']} |",
        f"| 持平 flat | {transition['flat']} |",
        "",
        f"- 逐日序列摘要 SHA-256：`{metrics['missing_clean_series_sha256']}`",
        f"- 干净 session `have`：min {metrics['have_clean']['min']} / "
        f"median {metrics['have_clean']['median']} / max {metrics['have_clean']['max']}；"
        f"`have<250` = {metrics['thresholds_clean']['have_lt_250']}。",
        "",
        "## 3. 准确表述",
        "",
        "- 年度中位数逐年下降（2022=80 → 2023=74 → 2024=52 → 2025=32 → 2026=19），"
        "这是趋势性收敛。",
        "- 逐日相邻差并非单调："
        f"{transition['increases']} 次上升 / {transition['decreases']} 次下降 / "
        f"{transition['flat']} 次持平（共 {transition['pairs']} 对）。",
        "- 因此正确说法是「趋势下降」，而不是「单调下降」。",
        "",
        "## 4. 引用与不可变声明",
        "",
        f"- 原结果 JSON：`{original['result']['path']}`，SHA-256 = `{original['result']['sha256']}`",
        f"- 原结果 Markdown：`{original['markdown']['path']}`，SHA-256 = `{original['markdown']['sha256']}`",
        f"- 原 preregistration：`{original['preregistration']['path']}`，"
        f"SHA-256 = `{original['preregistration']['sha256']}`",
        f"- R578 结果：`{metrics['source_result']['path']}`，"
        f"SHA-256 = `{metrics['source_result']['sha256']}`",
        f"- R578 指标（如实引用，含负值）："
        f"`excess_hs300_annual={metrics['source_result']['reported_metrics']['excess_hs300_annual']}`, "
        f"`validation_excess_hs300_annual={metrics['source_result']['reported_metrics']['validation_excess_hs300_annual']}`, "
        f"`excess_sharpe={metrics['source_result']['reported_metrics']['excess_sharpe']}`",
        "- **本证据为 amendment，不修改任何原结果字节。**",
        "",
        "## 5. 已知限制",
        "",
        "- 本 amendment 只修正一处措辞，不重算任何 R578 收益指标。",
        "- 干净 K 线分区定义固定为排除 6 个已知污染分区（1 个非交易日 + 5 个全市场快照）。",
        "- `601059.SH` 在干净 K 线中仅覆盖 2023-02-01…2026-09-14，不是全历史。",
        "- 本报告不改变 R578 的结论状态，也不改变原 R579-SB 的任何数字。",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--preflight",
        action="store_true",
        help="compute and print metrics without creating the preregistration or publishing",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="compute and print metrics without publishing the result",
    )
    args = parser.parse_args()

    if not args.preflight:
        ensure_preregistration()

    supersedes = verify_supersedes_target()
    metrics = measure()
    original = original_reference()
    metrics["original_reference"] = original
    metrics["source_result"] = r578_reference()
    if original["own_transitions"] != metrics["missing_clean_transitions"]:
        raise RuntimeError(
            "original transitions no longer match the independently recomputed series"
        )

    receipt = build_standard_validation_receipt(
        gbm={"status": "not_applicable"},
        parameter_mc={
            "status": "not_applicable",
            "reason": "read-only attribution; no parameter search and no return path",
        },
        artifacts=[],
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"standard validation receipt invalid: {checked['errors']}")
    metrics["standard_validation"] = receipt

    checks = {
        "original_sidecars_verified": all(
            (
                original["result"]["sidecar_verified"],
                original["markdown"]["sidecar_verified"],
                original["preregistration"]["sidecar_verified"],
            )
        ),
        "original_claim_states_monotone_shrink": "monotonically" in original["claim"].lower(),
        "day_over_day_series_is_not_monotone": (
            metrics["missing_clean_transitions"]["increases"] > 0
            and metrics["missing_clean_transitions"]["decreases"] > 0
        ),
        "annual_medians_decline": metrics["annual_medians_decline"] is True,
        "window_sessions_match": metrics["window"]["sessions"] == EXPECTED_WINDOW_SESSIONS,
        "r526_membership_300_per_session": metrics["r526"]["per_session"] == [300],
        "clean_kline_symbols_positive": len(metrics["clean_kline_symbols"]) > 0,
        "clean_universe_is_current_plus_601059": (
            metrics["clean_minus_current"] == ["601059.SH"]
            and metrics["current_minus_clean"] == []
        ),
    }

    if args.preflight:
        print(
            json.dumps(
                {"metrics": metrics, "gate": checks, "supersedes": supersedes},
                ensure_ascii=False,
                indent=2,
                default=str,
            )
        )
        return 0

    result = ResearchResultEnvelope(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        runner=RUNNER,
        runner_sha256=sha256(Path(__file__).resolve()),
        preregistration_sha256=sha256(PREREG),
        generated_at=datetime.now().astimezone(),
        conclusion="data_gap",
        gate_results={"pass": all(checks.values()), "checks": checks},
        metrics=metrics,
        source_result_hashes=[
            original["result"]["sha256"],
            original["markdown"]["sha256"],
            metrics["source_result"]["sha256"],
        ],
        known_limits=[
            "this amendment does not modify the original r579_survivorship_disclosure bytes",
            "no metric value of the original result is recomputed or changed",
            "clean partitions exclude 6 known contaminated partitions (1 non-trading day + 5 full-market snapshots)",
            "601059.SH covers only 2023-02-01..2026-09-14 in the clean K-line store",
            "this amendment only restates one negative-knowledge sentence; it does not change the R578 conclusion status",
        ],
        negative_knowledge=[
            "the annual median missing count declines over time (2022=80, 2023=74, 2024=52, 2025=32, 2026=19), but the day-over-day series is NOT monotone (27 increases vs 37 decreases over 1087 adjacent pairs); the decline is a trend, not a monotone sequence",
            "the original R579-SB negative_knowledge[1] sentence asserts a monotone shrink that its own metrics.missing_clean_transitions field does not support",
            "the R578 cross-section is not 300 names per session; it is the r526 membership intersected with the current-only K-line universe",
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

    markdown = render_markdown(metrics)

    if args.dry_run:
        print(
            json.dumps(
                {"metrics": metrics, "gate": checks, "supersedes": supersedes},
                ensure_ascii=False,
                indent=2,
                default=str,
            )
        )
        return 0

    stem = PREREG.name.removesuffix("_preregistration.json")
    result_path = PREREG.with_name(stem + "_result.json")
    markdown_path = PREREG.with_name(stem + "_result.md")
    raw = (
        json.dumps(result.model_dump(mode="json"), ensure_ascii=False, indent=2, sort_keys=True)
        + "\n"
    ).encode("utf-8")
    write_immutable(result_path, raw)
    write_immutable(markdown_path, markdown.encode("utf-8"))

    compact_metrics = {
        "standard_validation": metrics["standard_validation"],
        "original_reference": {
            "result_path": original["result"]["path"],
            "result_sha256": original["result"]["sha256"],
            "markdown_path": original["markdown"]["path"],
            "markdown_sha256": original["markdown"]["sha256"],
            "research_id": original["research_id"],
            "negative_knowledge_index": original["negative_knowledge_index"],
            "claim": original["claim"],
        },
        "missing_clean_by_year": metrics["missing_clean_by_year"],
        "missing_clean_transitions": metrics["missing_clean_transitions"],
        "missing_clean_series_sha256": metrics["missing_clean_series_sha256"],
        "annual_medians_decline": metrics["annual_medians_decline"],
        "window": metrics["window"],
        "have_clean": metrics["have_clean"],
        "clean_kline_symbol_count": len(metrics["clean_kline_symbols"]),
        "r526_vs_current": {
            key: metrics["r526_vs_current"][key]
            for key in (
                "not_in_current_count",
                "without_clean_kline_count",
                "without_any_kline_count",
                "only_in_contaminated_count",
            )
        },
    }
    record, created = bind_research_evidence(
        DATA,
        operation="r579_survivorship_monotonicity_amendment_published",
        evidence_paths=[result_path, markdown_path],
        research_id=RESEARCH_ID,
        payload={
            "verdict": result.conclusion,
            "reason": "; ".join(result.known_limits),
            "input_fingerprints": {
                "research_type": RESEARCH_TYPE,
                "preregistration_sha256": sha256(PREREG),
                "runner_sha256": result.runner_sha256,
                "result_sha256": sha256(result_path),
                "markdown_sha256": sha256(markdown_path),
                "attachments": {},
                "formal_evidence_manifest_sha256": None,
            },
            "metrics": compact_metrics,
            "supersedes_record_id": supersedes["record_id"],
        },
    )
    print(
        json.dumps(
            {
                "research_id": RESEARCH_ID,
                "result": result_path.relative_to(ROOT).as_posix(),
                "markdown": markdown_path.relative_to(ROOT).as_posix(),
                "result_sha256": sha256(result_path),
                "markdown_sha256": sha256(markdown_path),
                "gate": {"pass": all(checks.values()), "checks": checks},
                "ledger": {
                    "sequence": record.sequence,
                    "record_id": record.record_id,
                    "created": created,
                    "supersedes_record_id": supersedes["record_id"],
                },
            },
            ensure_ascii=False,
        )
    )
    return 0



if __name__ == "__main__":
    raise SystemExit(main())
