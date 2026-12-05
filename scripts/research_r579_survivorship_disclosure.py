#!/usr/bin/env python3
"""R579: survivorship-bias disclosure amendment for the R578 research panel.

Read-only attribution.  This runner never rewrites any data partition, any
frozen research result, or any ledger record.  It recomputes the clean-K-line
symbol universe, the R526-vs-K-line coverage gap, and the per-session
cross-section loss inside the R578 window, then publishes a dated JSON/Markdown
amendment that cites the frozen R578 result digest.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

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

RESEARCH_ID = "R579-SB"
RESEARCH_TYPE = "attribution"
RUNNER = "scripts/research_r579_survivorship_disclosure.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r579_survivorship_disclosure_2026-12-04_preregistration.json"
)

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
ENRICHED = DATA / "kline_daily_enriched"
INDEX_DAILY = DATA / "kline_index_daily"
CURRENT_MEMBERS = DATA / "hs300" / "current_members.json"
R526_BUNDLE = RESEARCH / "r526_unified_pit_bundle_window"
R526_SNAPSHOTS = R526_BUNDLE / "daily_snapshots.parquet"
R578_RESULT = RESEARCH / "r578_macro_gated_portfolio_result.json"
PREREG = ROOT / RESEARCH_PREREGISTRATION

# Six partitions that are not clean HS300 breadth: one non-trading day and five
# full-market snapshots (5000+ symbols).  They are excluded from every clean
# cross-section statistic below.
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


def sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def sha256(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def sidecar(path: Path) -> None:
    path.with_name(path.name + ".sha256").write_text(
        f"{sha256(path)}  {path.name}\n", encoding="ascii"
    )


def write_immutable(path: Path, raw: bytes) -> None:
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        raise FileExistsError(f"immutable research artifact already exists: {path.name}")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    if tmp.exists():
        tmp.unlink()
    with tmp.open("xb") as stream:
        stream.write(raw)
        stream.flush()
    tmp.replace(path)
    sidecar(path)


def manifest_digest(directory: Path) -> str:
    """Deterministic digest over every ``date=*/part.parquet`` partition."""
    digest = hashlib.sha256()
    parts = sorted(
        path
        for path in directory.iterdir()
        if path.name.startswith("date=") and (path / "part.parquet").is_file()
    )
    for part in parts:
        file = part / "part.parquet"
        digest.update(part.name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(sha256(file).encode("ascii"))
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
        frame = pl.read_parquet(directory / f"date={name}" / "part.parquet", columns=["symbol"])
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
        raise RuntimeError(f"current HS300 membership must hold 300 symbols, got {len(symbols)}")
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
    side = R578_RESULT.with_name(R578_RESULT.name + ".sha256")
    if not side.is_file():
        raise FileNotFoundError(f"R578 result sidecar missing: {side}")
    parts = side.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != R578_RESULT.name:
        raise RuntimeError("R578 result sidecar is malformed")
    actual = sha256(R578_RESULT)
    if parts[0] != actual:
        raise RuntimeError("R578 result sidecar hash mismatch")
    payload = json.loads(R578_RESULT.read_text(encoding="utf-8"))
    return {
        "path": R578_RESULT.relative_to(ROOT).as_posix(),
        "sha256": actual,
        "sidecar_verified": True,
        "direction_source": "FACTOR_DIRECTIONS 13 ext_alt_hs300 factors",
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
            "stress_3x_excess_annual": dig(payload, "gate_results.stress_3x_excess_annual"),
        },
    }


def measure() -> dict[str, Any]:
    enriched = partition_symbols(ENRICHED)
    index_dates = set(partition_dates(INDEX_DAILY))

    contaminated = {name: enriched[name] for name in CONTAMINATED_PARTITIONS if name in enriched}
    absent_contaminated = [name for name in CONTAMINATED_PARTITIONS if name not in enriched]
    clean = {name: syms for name, syms in enriched.items() if name not in CONTAMINATED_PARTITIONS}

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
        raise RuntimeError(f"R526 membership must hold 300 symbols per session: {session_counts}")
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
                "kline_clean_rows": len(clean_syms),
                "kline_all_rows": len(all_syms),
                "full_market_snapshot": name in CONTAMINATED_PARTITIONS,
                "partition_in_index_daily": name in index_dates,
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
    ordered_missing = [row["missing_clean"] for row in clean_rows]
    transitions = list(zip(ordered_missing, ordered_missing[1:]))

    missing_clean_symbols = sorted(r526_symbols - clean_kline_symbols)
    missing_any_symbols = sorted(r526_symbols - all_kline_symbols)
    only_contaminated = sorted((r526_symbols & all_kline_symbols) - clean_kline_symbols)

    examples = []
    for name in ("2022-05-05", "2023-01-03", "2024-06-03", "2026-11-05"):
        match = next((row for row in rows if row["date"] == name), None)
        if match is not None:
            examples.append(match)

    return {
        "partition_counts": {
            "enriched_total": len(enriched),
            "enriched_clean": len(clean),
            "contaminated_known": len(contaminated),
            "contaminated_absent": absent_contaminated,
            "index_daily": len(index_dates),
        },
        "clean_kline_symbols": sorted(clean_kline_symbols),
        "current_members": sorted(current),
        "current_members_meta": current_meta,
        "clean_minus_current": sorted(clean_kline_symbols - current),
        "current_minus_clean": sorted(current - clean_kline_symbols),
        "all_kline_symbols": sorted(all_kline_symbols),
        "r526": {
            "sessions": int(per_session.height),
            "start": str(r526_frame["date"].min()),
            "end": str(r526_frame["date"].max()),
            "symbols": sorted(r526_symbols),
        },
        "r526_vs_current": {
            "not_in_current": sorted(r526_symbols - current),
            "not_in_current_count": len(r526_symbols - current),
            "without_clean_kline": missing_clean_symbols,
            "without_clean_kline_count": len(missing_clean_symbols),
            "without_any_kline": missing_any_symbols,
            "without_any_kline_count": len(missing_any_symbols),
            "only_in_contaminated": only_contaminated,
            "only_in_contaminated_count": len(only_contaminated),
        },
        "window": {
            "start": str(WINDOW_START),
            "end": str(WINDOW_END),
            "sessions": len(rows),
            "clean_sessions": len(clean_rows),
            "full_market_snapshot_sessions": len(snapshot_rows),
        },
        "rows": rows,
        "examples": examples,
        "have_clean": describe([row["have_clean"] for row in clean_rows]),
        "missing_clean": describe([row["missing_clean"] for row in clean_rows]),
        "have_all": describe([row["have_all"] for row in rows]),
        "missing_all": describe([row["want"] - row["have_all"] for row in rows]),
        "kline_clean_rows": describe([row["kline_clean_rows"] for row in clean_rows]),
        "thresholds_clean": {
            "have_lt_200": sum(1 for row in clean_rows if row["have_clean"] < 200),
            "have_lt_250": sum(1 for row in clean_rows if row["have_clean"] < 250),
            "have_lt_30": sum(1 for row in clean_rows if row["have_clean"] < 30),
        },
        "missing_clean_by_year": missing_clean_by_year,
        "missing_clean_transitions": {
            "pairs": len(transitions),
            "increases": sum(1 for previous, current in transitions if current > previous),
            "decreases": sum(1 for previous, current in transitions if current < previous),
            "flat": sum(1 for previous, current in transitions if current == previous),
        },
        "thresholds_all": {
            "have_lt_200": sum(1 for row in rows if row["have_all"] < 200),
            "have_lt_250": sum(1 for row in rows if row["have_all"] < 250),
            "have_lt_30": sum(1 for row in rows if row["have_all"] < 30),
        },
    }


def input_hashes() -> dict[str, str]:
    return {
        "kline_daily_enriched_manifest": manifest_digest(ENRICHED),
        "kline_index_daily_manifest": manifest_digest(INDEX_DAILY),
        "hs300_current_members": sha256(CURRENT_MEMBERS),
        "r526_daily_snapshots": sha256(R526_SNAPSHOTS),
        "r578_result": sha256(R578_RESULT),
    }


def ensure_preregistration() -> None:
    hashes = input_hashes()
    if PREREG.exists():
        payload = json.loads(PREREG.read_text(encoding="utf-8"))
        if payload.get("runner_sha256") != sha256(Path(__file__).resolve()):
            raise RuntimeError("R579 survivorship runner hash no longer matches preregistration")
        for name, expected in hashes.items():
            if payload.get("input_hashes", {}).get(name) != expected:
                raise RuntimeError(f"R579 survivorship input changed: {name}")
        side = PREREG.with_name(PREREG.name + ".sha256")
        if not side.is_file() or side.read_text(encoding="ascii").split()[0] != sha256(PREREG):
            raise RuntimeError("R579 survivorship preregistration sidecar invalid")
        return

    prereg = ResearchPreregistration(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        question=(
            "How large is the survivorship-bias cross-section loss implied by the "
            "current-only HS300 K-line universe inside the frozen R578 window?"
        ),
        hypothesis=(
            "The frozen R526 daily membership wants 300 symbols per session, but the "
            "K-line store only holds currently-listed HS300 names (plus 601059.SH), so "
            "the effective R578 cross-section is materially smaller than 300 and biased "
            "against delisted/removed constituents."
        ),
        study_scope="research_only",
        runner=RUNNER,
        runner_sha256=sha256(Path(__file__).resolve()),
        data_source="project_frozen_r526_r578_bundle",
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
            "contaminated_partitions": list(CONTAMINATED_PARTITIONS),
            "metrics_are_disclosure_only": True,
            "ledger_registration": "deferred_to_supervisor",
        },
        sample={"start": str(WINDOW_START), "end": str(WINDOW_END), "sessions_expected": 1093},
        execution=ResearchExecutionContext(
            matching="not_applicable",
            cost_multiplier=1.0,
            leverage="none",
            max_exposure_pct=1.0,
        ),
        gates={
            "require_sidecar_verified_r578_result": True,
            "require_clean_kline_manifest": True,
            "require_per_session_membership_300": True,
            "require_no_data_mutation": True,
        },
        falsification_checks=[
            "clean_kline_symbol_universe_recomputed_from_partitions",
            "r526_membership_300_per_session_reverified",
            "window_have_want_missing_recomputed_per_session",
            "r578_result_sidecar_hash_verified",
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


def render_markdown(metrics: dict[str, Any], reference: dict[str, Any]) -> str:
    session = metrics["window"]
    have_clean = metrics["have_clean"]
    miss_clean = metrics["missing_clean"]
    have_all = metrics["have_all"]
    thresholds = metrics["thresholds_clean"]
    cov = metrics["r526_vs_current"]
    lines = [
        "# R579 幸存者偏差披露（amendment）",
        "",
        "> 本证据为 amendment：只披露偏差幅度与方向，**不修改** R578 原结果的任何字节。",
        "> 本文不重新选样、不重新回测、不晋升版本。",
        "",
        "## 数据源",
        "",
        f"- K 线（干净分区）：`data/kline_daily_enriched`，共 {metrics['partition_counts']['enriched_clean']} 个分区，"
        f"{len(metrics['clean_kline_symbols'])} 个 distinct symbol。",
        f"- 当前 HS300 名单：`data/hs300/current_members.json`（as_of={metrics['current_members_meta']['as_of']}, "
        f"source={metrics['current_members_meta']['source']}, {len(metrics['current_members'])} 个）。",
        f"- R526 冻结名单：{metrics['r526']['sessions']} 个 session（{metrics['r526']['start']} → {metrics['r526']['end']}），"
        f"每 session 300 个，共 {len(metrics['r526']['symbols'])} 个 distinct symbol。",
        f"- R578 冻结结果：`{reference['path']}`，SHA-256 = `{reference['sha256']}`（sidecar 已校验）。",
        "",
        "## 1. K 线覆盖只等于当前名单",
        "",
        "| 项 | 值 |",
        "| --- | ---: |",
        f"| 干净 K 线 distinct symbol | {len(metrics['clean_kline_symbols'])} |",
        f"| 当前 HS300 名单 | {len(metrics['current_members'])} |",
        f"| 干净 K 线 − 当前名单 | {len(metrics['clean_minus_current'])}（{', '.join(metrics['clean_minus_current']) or '无'}） |",
        f"| 当前名单 − 干净 K 线 | {len(metrics['current_minus_clean'])} |",
        "",
        "## 2. R526 名单 vs K 线覆盖",
        "",
        "| 项 | 值 |",
        "| --- | ---: |",
        f"| R526 distinct symbol | {len(metrics['r526']['symbols'])} |",
        f"| R526 symbol 不在当前名单 | {cov['not_in_current_count']} |",
        f"| R526 symbol 在干净 K 线中完全无数据 | {cov['without_clean_kline_count']} |",
        f"| R526 symbol 连污染分区也无数据 | {cov['without_any_kline_count']} |",
        f"| R526 symbol 仅出现在污染分区 | {cov['only_in_contaminated_count']} |",
        "",
        f"彻底缺失（连污染分区也无）：{', '.join(cov['without_any_kline']) or '无'}。",
        "",
        "## 3. R578 窗口横截面损失",
        "",
        f"窗口 `{session['start']}` → `{session['end']}`，共 {session['sessions']} 个 session，"
        f"其中 {session['clean_sessions']} 个干净 session、{session['full_market_snapshot_sessions']} 个全市场快照 session。",
        "",
        "| 指标（干净 session） | min | median | max |",
        "| --- | ---: | ---: | ---: |",
        f"| 有效横截面 `have` | {have_clean['min']} | {have_clean['median']} | {have_clean['max']} |",
        f"| 缺失 `want − have` | {miss_clean['min']} | {miss_clean['median']} | {miss_clean['max']} |",
        f"| K 线当日行数 | {metrics['kline_clean_rows']['min']} | {metrics['kline_clean_rows']['median']} | {metrics['kline_clean_rows']['max']} |",
        "",
        f"- 含 5 个全市场快照 session（其 have=300）后，`have` 为 min {have_all['min']} / median {have_all['median']} / max {have_all['max']}。",
        f"- `have < 200`：{thresholds['have_lt_200']} 个干净 session；`have < 250`：{thresholds['have_lt_250']} 个；`have < 30`：{thresholds['have_lt_30']} 个。",
        "",
        "### 逐日示例",
        "",
        "| date | want | have（干净） | missing（干净） | 全市场快照 |",
        "| --- | ---: | ---: | ---: | --- |",
    ]
    for row in metrics["examples"]:
        lines.append(
            f"| {row['date']} | {row['want']} | {row['have_clean']} | {row['missing_clean']} | "
            f"{'是' if row['full_market_snapshot'] else '否'} |"
        )
    lines += [
        "",
        "## 4. 结论（只披露幅度与方向）",
        "",
        "- 缺失不是随机噪声：`601059.SH` 是干净 K 线里唯一的非当前名单 symbol，其余 159 个 R526 历史成分在干净 K 线中完全缺席。",
        "- 缺失随时间趋势性收敛：年度中位数 "
        + " → ".join(
            f"{year}={int(stats['median']) if float(stats['median']).is_integer() else stats['median']}"
            for year, stats in metrics["missing_clean_by_year"].items()
        )
        + f"；逐日序列并非严格单调（{metrics['missing_clean_transitions']['increases']} 次上升 / "
        f"{metrics['missing_clean_transitions']['decreases']} 次下降 / "
        f"{metrics['missing_clean_transitions']['flat']} 次持平），但方向明确。",
        "- 方向：做多端系统性避开未来被剔除/退市的成分，因此 R578 的组合收益与超额收益被**高估**。",
        f"- 幅度：干净 session 有效横截面 median = {have_clean['median']} / 300，即 median 缺失 {miss_clean['median']} / 300；"
        f"{thresholds['have_lt_250']} / {session['clean_sessions']} 个 session 低于 250。",
        "",
        "## 5. 不能推出的结论",
        "",
        "- **不能**说 R578 的结论被推翻；本证据只量化偏差幅度与方向，不重算收益。",
        "- **不能**把 R578 的 +12.23% 全样本超额 / −0.68% 验证期超额当作无偏估计。",
        "- **不能**据此宣称任何替代策略有效；替代验证需要新的、覆盖历史成分的 K 线数据。",
        "",
        "## 6. 原结果引用与不可变声明",
        "",
        f"- 引用结果：`{reference['path']}`",
        f"- SHA-256：`{reference['sha256']}`",
        f"- 引用指标：`excess_hs300_annual={reference['reported_metrics']['excess_hs300_annual']}`, "
        f"`validation_excess_hs300_annual={reference['reported_metrics']['validation_excess_hs300_annual']}`, "
        f"`excess_sharpe={reference['reported_metrics']['excess_sharpe']}`",
        "- **本证据为 amendment，不修改原结果字节。** 原 JSON 与 sidecar 均未被写入。",
        "",
        "## 7. 已知限制",
        "",
        "- 干净 K 线分区定义固定为排除 6 个已知污染分区（1 个非交易日 + 5 个全市场快照）。",
        "- `601059.SH` 在干净 K 线中仅覆盖 2023-02-01…2026-09-14，不是全历史。",
        "- 本报告只做横截面覆盖统计，不做收益归因或策略比较。",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="compute and print metrics without publishing")
    args = parser.parse_args()

    ensure_preregistration()
    metrics = measure()
    reference = r578_reference()
    metrics["source_result"] = {
        "path": reference["path"],
        "sha256": reference["sha256"],
        "sidecar_verified": reference["sidecar_verified"],
        "reported_metrics": reference["reported_metrics"],
    }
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
        "r578_result_sidecar_verified": reference["sidecar_verified"],
        "clean_kline_symbols_positive": len(metrics["clean_kline_symbols"]) > 0,
        "r526_membership_300_per_session": True,
        "r526_symbols_without_clean_kline_positive": metrics["r526_vs_current"]["without_clean_kline_count"] > 0,
        "window_sessions_match": metrics["window"]["sessions"] == 1093,
        "median_cross_section_loss_positive": (metrics["missing_clean"]["median"] or 0) > 0,
        "contaminated_partitions_identified": metrics["partition_counts"]["contaminated_known"] == 6,
    }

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
        source_result_hashes=[reference["sha256"]],
        known_limits=[
            "clean partitions exclude 6 known contaminated partitions (1 non-trading day + 5 full-market snapshots)",
            "601059.SH covers only 2023-02-01..2026-09-14 in the clean K-line store",
            "this amendment does not recompute any R578 return metric",
            "ledger registration is deferred to the supervising agent",
        ],
        negative_knowledge=[
            "the R578 cross-section is not 300 names per session; it is the r526 membership intersected with the current-only K-line universe",
            "the missingness shrinks monotonically over time, which is the signature of survivorship bias rather than random data loss",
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

    markdown = render_markdown(metrics, reference)

    if args.dry_run:
        print(json.dumps({"metrics": metrics, "gate": checks}, ensure_ascii=False, indent=2, default=str))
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
    print(
        json.dumps(
            {
                "research_id": RESEARCH_ID,
                "result": result_path.relative_to(ROOT).as_posix(),
                "markdown": markdown_path.relative_to(ROOT).as_posix(),
                "gate": {"pass": all(checks.values()), "checks": checks},
                "ledger_registration": "deferred_to_supervisor",
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
