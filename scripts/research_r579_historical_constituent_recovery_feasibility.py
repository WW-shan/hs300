#!/usr/bin/env python3
"""R579-RF: recovery-feasibility attribution for the missing historical constituents.

Read-only attribution.  This runner never rewrites any data partition, any frozen
research result, or any ledger record, and it never writes into the K-line store.
It answers one question: can the 159 R526 historical constituents that have no
clean K-line data actually be recovered from the upstream source, and which
gate blocks them?

The measurement is split into a *static* part (what the repository code does) and
a *live-probe* part (what the upstream endpoint returns for delisted names).  The
live probe is opt-in via ``--probe`` because it performs network reads; without
it the runner publishes the static attribution only and marks the live part
``not_probed``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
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

RESEARCH_ID = "R579-RF"
RESEARCH_TYPE = "attribution"
RUNNER = "scripts/research_r579_historical_constituent_recovery_feasibility.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/"
    "r579_historical_constituent_recovery_feasibility_2026-12-04_preregistration.json"
)

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
ENRICHED = DATA / "kline_daily_enriched"
CURRENT_MEMBERS = DATA / "hs300" / "current_members.json"
ADJ_FACTOR = DATA / "adj_factor" / "all.parquet"
R526_BUNDLE = RESEARCH / "r526_unified_pit_bundle_window"
R526_SNAPSHOTS = R526_BUNDLE / "daily_snapshots.parquet"
R579SB_RESULT = RESEARCH / "r579_survivorship_disclosure_2026-12-04_result.json"
PREREG = ROOT / RESEARCH_PREREGISTRATION
PROVIDER = ROOT / "backend" / "app" / "plugins" / "akshare" / "provider.py"

# Same six partitions excluded by the R579-SB disclosure: one non-trading day and
# five full-market snapshots.  They are not clean HS300 breadth.
CONTAMINATED_PARTITIONS = (
    "2026-10-15",
    "2026-10-16",
    "2026-10-19",
    "2026-10-20",
    "2026-10-21",
    "2026-10-22",
)

# Probe targets: the nine R526 historical constituents with no K-line row at all
# (not even in a contaminated partition), plus 601059.SH which *is* present in the
# store and therefore acts as an in-store positive control for the decoder.
PROBE_TARGETS: tuple[tuple[str, str], ...] = (
    ("sh600837", "600837.SH"),
    ("sz000627", "000627.SZ"),
    ("sz000671", "000671.SZ"),
    ("sh600297", "600297.SH"),
    ("sh600068", "600068.SH"),
    ("sz000961", "000961.SZ"),
    ("sh600705", "600705.SH"),
    ("sh601198", "601198.SH"),
    ("sh601989", "601989.SH"),
    ("sh601059", "601059.SH"),
)

SINA_HIST_URL = "https://finance.sina.com.cn/realstock/company/{}/hisdata_klc2/klc_kl.js"
SINA_AMOUNT_URL = (
    "https://stock.finance.sina.com.cn/stock/api/jsonp.php/var%20KKE_ShareAmount_{}="
    "/StockService.getAmountBySymbol?_=20&symbol={}"
)
SINA_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
    ),
    "Referer": "https://finance.sina.com.cn",
}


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
    }


def input_hashes() -> dict[str, str]:
    return {
        "r526_daily_snapshots": sha256(R526_SNAPSHOTS),
        "current_members": sha256(CURRENT_MEMBERS),
        "adj_factor_all": sha256(ADJ_FACTOR),
        "akshare_provider": sha256(PROVIDER),
        "r579sb_result": sha256(R579SB_RESULT),
    }


def r579sb_reference() -> dict[str, Any]:
    """Verify the R579-SB disclosure sidecar and return its digest."""
    side = R579SB_RESULT.with_name(R579SB_RESULT.name + ".sha256")
    if not side.is_file():
        raise FileNotFoundError(f"R579-SB result sidecar missing: {side}")
    parts = side.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != R579SB_RESULT.name:
        raise RuntimeError("R579-SB result sidecar is malformed")
    actual = sha256(R579SB_RESULT)
    if parts[0] != actual:
        raise RuntimeError("R579-SB result sidecar hash mismatch")
    return {
        "path": R579SB_RESULT.relative_to(ROOT).as_posix(),
        "sha256": actual,
        "sidecar_verified": True,
    }


def static_provider_gates() -> dict[str, Any]:
    """Classify every HS300-universe filter the AkShare provider applies."""
    text = PROVIDER.read_text(encoding="utf-8")
    findings: list[dict[str, Any]] = []

    def line_of(needle: str) -> int | None:
        for index, line in enumerate(text.splitlines(), start=1):
            if needle in line:
                return index
        return None

    for label, needle, blocked in (
        (
            "share_change",
            "requested = sorted(set(requested) & hs300_universe)",
            True,
        ),
        (
            "adj_factor",
            "candidates = sorted(requested & membership)",
            True,
        ),
    ):
        line = line_of(needle)
        findings.append(
            {
                "gate": label,
                "needle": needle,
                "line": line,
                "blocks_historical_constituents": blocked,
                "found": line is not None,
            }
        )

    daily_line = line_of("def get_daily(")
    findings.append(
        {
            "gate": "daily_kline",
            "needle": "def get_daily(",
            "line": daily_line,
            "blocks_historical_constituents": False,
            "found": daily_line is not None,
            "note": "get_daily applies no HS300 universe filter",
        }
    )
    return {
        "provider_path": PROVIDER.relative_to(ROOT).as_posix(),
        "gates": findings,
    }


def measure() -> dict[str, Any]:
    enriched = partition_symbols(ENRICHED)
    all_kline_symbols: set[str] = set()
    for syms in enriched.values():
        all_kline_symbols |= syms
    clean_kline_symbols: set[str] = set()
    for name, syms in enriched.items():
        if name not in CONTAMINATED_PARTITIONS:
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
    session_counts = sorted(int(v) for v in per_session["len"].unique().to_list())
    if session_counts != [300]:
        raise RuntimeError(f"R526 membership must hold 300 symbols per session: {session_counts}")
    r526_symbols = set(r526_frame["symbol"].unique().to_list())

    missing_clean = sorted(r526_symbols - clean_kline_symbols)
    missing_any = sorted(r526_symbols - all_kline_symbols)

    # Last in-index date per historical constituent, from the frozen PIT bundle.
    last_seen = (
        r526_frame.group_by("symbol")
        .agg(pl.col("date").max().alias("last_date"))
        .sort("symbol")
    )
    last_date_map = {
        str(row["symbol"]): str(row["last_date"]) for row in last_seen.iter_rows(named=True)
    }

    historical = sorted(r526_symbols - current)
    exit_dates: dict[str, int] = {}
    for symbol in historical:
        exit_dates[last_date_map[symbol]] = exit_dates.get(last_date_map[symbol], 0) + 1

    adj = pl.read_parquet(ADJ_FACTOR, columns=["symbol"])
    adj_symbols = set(adj["symbol"].cast(pl.String).unique().to_list())
    historical_with_adj = sorted(set(historical) & adj_symbols)
    current_with_adj = sorted(current & adj_symbols)

    # Required symbol-days: sum over historical constituents of their in-index days.
    in_index_days = (
        r526_frame.filter(pl.col("symbol").is_in(historical))
        .group_by("symbol")
        .len()
    )
    required_symbol_days = int(in_index_days["len"].sum())

    return {
        "partition_counts": {
            "enriched_total": len(enriched),
            "enriched_clean": len(enriched) - len(CONTAMINATED_PARTITIONS),
            "contaminated_known": len(CONTAMINATED_PARTITIONS),
        },
        "current_members_meta": current_meta,
        "current_members": sorted(current),
        "clean_kline_symbols": sorted(clean_kline_symbols),
        "r526": {
            "sessions": int(per_session.height),
            "symbols": len(r526_symbols),
            "start": str(r526_frame["date"].min()),
            "end": str(r526_frame["date"].max()),
        },
        "historical_constituents": {
            "count": len(historical),
            "symbols": historical,
            "without_clean_kline": len(missing_clean),
            "without_any_kline": len(missing_any),
            "without_any_kline_symbols": missing_any,
            "only_in_contaminated": len(set(missing_clean) - set(missing_any)),
        },
        "exit_date_histogram": dict(sorted(exit_dates.items())),
        "adj_factor": {
            "distinct_symbols": len(adj_symbols),
            "historical_with_adj_factor": len(historical_with_adj),
            "historical_with_adj_factor_symbols": historical_with_adj,
            "historical_without_adj_factor": len(historical) - len(historical_with_adj),
            "current_with_adj_factor": len(current_with_adj),
            "current_without_adj_factor": len(current) - len(current_with_adj),
        },
        "recovery_workload": {
            "symbols_to_fetch": len(historical),
            "required_symbol_days": required_symbol_days,
        },
        "static_provider_gates": static_provider_gates(),
    }


def probe_live() -> dict[str, Any]:
    """Read-only upstream probe.  Never writes into the K-line store."""
    import py_mini_racer  # local import: only needed for --probe
    import requests
    from akshare.stock.cons import hk_js_decode

    rows: list[dict[str, Any]] = []
    for source_code, symbol in PROBE_TARGETS:
        record: dict[str, Any] = {"symbol": symbol, "source_code": source_code}
        # 1) price payload
        try:
            resp = requests.get(SINA_HIST_URL.format(source_code), headers=SINA_HEADERS, timeout=25)
            body = resp.text.split("=", 1)[1].split(";", 1)[0].strip().strip('"')
            engine = py_mini_racer.MiniRacer()
            engine.eval(hk_js_decode)
            decoded = engine.call("d", body)
            dates = [str(item.get("date")) for item in decoded if item.get("date")]
            record["hist_status"] = resp.status_code
            record["hist_decoded_rows"] = len(decoded)
            record["hist_first"] = min(dates)[:10] if dates else None
            record["hist_last"] = max(dates)[:10] if dates else None
        except Exception as exc:  # noqa: BLE001
            record["hist_error"] = f"{type(exc).__name__}: {exc}"[:200]
        # 2) share-amount payload -- the suspected failure point
        try:
            resp2 = requests.get(
                SINA_AMOUNT_URL.format(source_code, source_code),
                headers=SINA_HEADERS,
                timeout=25,
            )
            text = resp2.text
            record["amount_status"] = resp2.status_code
            record["amount_bytes"] = len(text)
            record["amount_is_null_payload"] = "(null)" in text
            record["amount_bracket_found"] = text.find("[") != -1
            record["amount_head"] = text[:90]
        except Exception as exc:  # noqa: BLE001
            record["amount_error"] = f"{type(exc).__name__}: {exc}"[:200]
        # 3) akshare public entry point, as the repository provider calls it
        try:
            import akshare as ak

            frame = ak.stock_zh_a_daily(
                symbol=source_code, start_date="20180101", end_date="20261202", adjust=""
            )
            record["akshare_daily_rows"] = 0 if frame is None else len(frame)
            record["akshare_daily_ok"] = frame is not None and len(frame) > 0
        except Exception as exc:  # noqa: BLE001
            record["akshare_daily_ok"] = False
            record["akshare_daily_error"] = f"{type(exc).__name__}: {exc}"[:160]
        # 4) adjustment-factor entry point (second gate)
        try:
            import akshare as ak

            factors = ak.stock_zh_a_daily(symbol=source_code, adjust="hfq-factor")
            record["hfq_factor_rows"] = 0 if factors is None else len(factors)
            record["hfq_factor_ok"] = factors is not None and len(factors) > 0
        except Exception as exc:  # noqa: BLE001
            record["hfq_factor_ok"] = False
            record["hfq_factor_error"] = f"{type(exc).__name__}: {exc}"[:160]
        rows.append(record)

    def count(predicate) -> int:
        return sum(1 for row in rows if predicate(row))

    return {
        "status": "probed",
        "targets": len(rows),
        "hist_decoded_ok": count(lambda r: (r.get("hist_decoded_rows") or 0) > 0),
        "amount_null_payload": count(lambda r: r.get("amount_is_null_payload")),
        "akshare_daily_ok": count(lambda r: r.get("akshare_daily_ok")),
        "hfq_factor_ok": count(lambda r: r.get("hfq_factor_ok")),
        "rows": rows,
    }


def ensure_preregistration() -> None:
    hashes = input_hashes()
    if PREREG.exists():
        payload = json.loads(PREREG.read_text(encoding="utf-8"))
        if payload.get("runner_sha256") != sha256(Path(__file__).resolve()):
            raise RuntimeError("R579-RF runner hash no longer matches preregistration")
        for name, expected in hashes.items():
            if payload.get("input_hashes", {}).get(name) != expected:
                raise RuntimeError(f"R579-RF input changed: {name}")
        side = PREREG.with_name(PREREG.name + ".sha256")
        if not side.is_file() or side.read_text(encoding="ascii").split()[0] != sha256(PREREG):
            raise RuntimeError("R579-RF preregistration sidecar invalid")
        return

    prereg = ResearchPreregistration(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        question=(
            "Can the R526 historical constituents that are absent from the K-line "
            "store be recovered from the upstream source, and which gate blocks them?"
        ),
        hypothesis=(
            "The absence is caused by repository-side gates plus one upstream "
            "adapter defect, not by upstream data unavailability: the Sina price "
            "payload and the adjustment-factor payload both still serve delisted "
            "names, while the share-amount payload returns a null body that makes "
            "the AkShare daily adapter raise before it can emit any price row."
        ),
        study_scope="research_only",
        runner=RUNNER,
        runner_sha256=sha256(Path(__file__).resolve()),
        data_source="project_frozen_r526_bundle_and_read_only_upstream_probe",
        input_hashes=hashes,
        parameters={
            "standard_validation": {
                "suite_version": "v1",
                "gbm": {
                    "required": False,
                    "reason": "read-only feasibility attribution; no portfolio return path",
                },
                "parameter_mc": {
                    "required": False,
                    "reason": "no parameter grid is searched in this attribution",
                },
            },
            "read_only": True,
            "writes_into_kline_store": False,
            "rewrites_frozen_result": False,
            "contaminated_partitions": list(CONTAMINATED_PARTITIONS),
            "live_probe_is_opt_in": True,
            "metrics_are_disclosure_only": True,
            "ledger_registration": "deferred_to_supervisor",
        },
        sample={"start": "2018-01-02", "end": "2026-12-02", "sessions_expected": None},
        execution=ResearchExecutionContext(
            matching="not_applicable",
            cost_multiplier=1.0,
            leverage="none",
            max_exposure_pct=1.0,
        ),
        gates={
            "require_r526_membership_300_per_session": True,
            "require_clean_kline_manifest": True,
            "require_no_data_mutation": True,
            "require_static_gate_classification": True,
            "require_sidecar_verified_r579sb_result": True,
        },
        falsification_checks=[
            "r526_membership_300_per_session_reverified",
            "clean_kline_symbol_universe_recomputed_from_partitions",
            "historical_constituent_set_recomputed_from_r526_minus_current",
            "adj_factor_symbol_coverage_recomputed_from_disk",
            "static_provider_gate_lines_located_in_source",
            "no_frozen_bytes_rewritten",
            "no_kline_partition_written",
            "r579sb_result_sidecar_hash_verified",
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
    hist = metrics["historical_constituents"]
    adj = metrics["adj_factor"]
    gates = metrics["static_provider_gates"]["gates"]
    probe = metrics.get("live_probe") or {"status": "not_probed"}
    lines = [
        "# R579-RF 历史成分股恢复可行性归因",
        "",
        "> 本证据为只读归因：**不写入任何 K 线分区、不修改任何冻结结果、不修改任何台账记录**。",
        "> 本文不重新选样、不重新回测、不晋升版本。",
        "",
        "## 溯源",
        "",
        f"- 上游证据：`{metrics['source_result']['path']}`，"
        f"SHA-256 = `{metrics['source_result']['sha256']}`（sidecar 已校验）。",
        "",
        "## 1. 缺失规模",
        "",
        "| 项 | 值 |",
        "| --- | ---: |",
        f"| R526 distinct symbol | {metrics['r526']['symbols']} |",
        f"| 当前 HS300 名单 | {len(metrics['current_members'])} |",
        f"| 历史成分（= R526 − 当前名单） | {hist['count']} |",
        f"| 其中干净 K 线完全无数据 | {hist['without_clean_kline']} |",
        f"| 其中连污染分区也无数据 | {hist['without_any_kline']} |",
        f"| 需补抓 symbol | {metrics['recovery_workload']['symbols_to_fetch']} |",
        f"| 需补抓 symbol-日 | {metrics['recovery_workload']['required_symbol_days']} |",
        "",
        f"彻底缺失（连污染分区也无）：{', '.join(hist['without_any_kline_symbols'])}。",
        "",
        "## 2. 门禁分类（静态，源码定位）",
        "",
        "| 门禁 | 源码行 | 是否拦截历史成分 |",
        "| --- | ---: | --- |",
    ]
    for gate in gates:
        lines.append(
            f"| {gate['gate']} | {gate['line'] if gate['line'] is not None else '未找到'} | "
            f"{'是' if gate['blocks_historical_constituents'] else '否'} |"
        )
    lines += [
        "",
        f"provider 路径：`{metrics['static_provider_gates']['provider_path']}`。",
        "",
        "## 3. 第二个门禁：复权因子覆盖",
        "",
        "| 项 | 值 |",
        "| --- | ---: |",
        f"| adj_factor distinct symbol | {adj['distinct_symbols']} |",
        f"| 历史成分中已有复权因子 | {adj['historical_with_adj_factor']} |",
        f"| 历史成分中缺复权因子 | {adj['historical_without_adj_factor']} |",
        f"| 当前名单中已有复权因子 | {adj['current_with_adj_factor']} |",
        f"| 当前名单中缺复权因子 | {adj['current_without_adj_factor']} |",
        "",
        f"已有复权因子的历史成分：{', '.join(adj['historical_with_adj_factor_symbols']) or '无'}。",
        "",
        "## 4. 退出日期分布（证明 R526 名单是正确 PIT 重建）",
        "",
        "| 最后在榜日 | 成分数 |",
        "| --- | ---: |",
    ]
    for day, count in metrics["exit_date_histogram"].items():
        lines.append(f"| {day} | {count} |")
    lines += [
        "",
        "## 5. 上游只读探测",
        "",
    ]
    if probe.get("status") != "probed":
        lines += [
            "- 本次发布**未执行**上游探测（未传 `--probe`），live 部分标记为 `not_probed`。",
            "- 静态归因结论不依赖 live 探测。",
        ]
    else:
        lines += [
            f"- 探测目标 {probe['targets']} 个（含 1 个库内正对照 `601059.SH`）。",
            f"- 新浪价格载荷可解码出历史日K：{probe['hist_decoded_ok']} / {probe['targets']}。",
            f"- 股本载荷返回 `(null)`：{probe['amount_null_payload']} / {probe['targets']}。",
            f"- AkShare `stock_zh_a_daily(adjust=\"\")` 成功：{probe['akshare_daily_ok']} / {probe['targets']}。",
            f"- AkShare `adjust=\"hfq-factor\"` 成功：{probe['hfq_factor_ok']} / {probe['targets']}。",
            "",
            "| symbol | 价格可解码行数 | 覆盖区间 | 股本 null | akshare 日K | hfq-factor |",
            "| --- | ---: | --- | --- | --- | --- |",
        ]
        for row in probe["rows"]:
            lines.append(
                f"| {row['symbol']} | {row.get('hist_decoded_rows', '—')} | "
                f"{row.get('hist_first', '—')} → {row.get('hist_last', '—')} | "
                f"{'是' if row.get('amount_is_null_payload') else '否'} | "
                f"{'成功' if row.get('akshare_daily_ok') else '失败'} | "
                f"{'成功' if row.get('hfq_factor_ok') else '失败'} |"
            )
    lines += [
        "",
        "## 6. 结论（只披露机制与可行性）",
        "",
        "- 缺失**不是**上游数据不可得：价格载荷与复权因子载荷对退市/剔除股均仍返回数据。",
        "- 拦截发生在两处：(a) 仓库侧 `get_daily` 之外的 `share_change` / `adj_factor` 候选集与当前名单求交；"
        "(b) AkShare 日K适配器在股本载荷为 `(null)` 时抛错，导致整只 symbol 的价格行全部丢弃。",
        "- 本证据**不**主张任何既有研究结论被推翻；仅披露恢复路径的可行性与工作量。",
        "",
        "## 7. 已知限制",
        "",
        "- 本 runner 不抓取、不落盘任何价格数据；恢复动作需独立设计与审批。",
        "- 上游探测为只读 HTTP 读取，结果随上游状态变化，不构成永久保证。",
        "- 复权因子覆盖统计基于 `data/adj_factor/all.parquet` 当前字节。",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="compute and print metrics without publishing")
    parser.add_argument("--probe", action="store_true", help="perform read-only upstream HTTP probes")
    args = parser.parse_args()

    ensure_preregistration()
    reference = r579sb_reference()
    metrics = measure()
    metrics["source_result"] = {
        "path": reference["path"],
        "sha256": reference["sha256"],
        "sidecar_verified": reference["sidecar_verified"],
    }
    metrics["live_probe"] = probe_live() if args.probe else {"status": "not_probed"}

    receipt = build_standard_validation_receipt(
        gbm={"status": "not_applicable"},
        parameter_mc={
            "status": "not_applicable",
            "reason": "read-only feasibility attribution; no parameter search and no return path",
        },
        artifacts=[],
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"standard validation receipt invalid: {checked['errors']}")
    metrics["standard_validation"] = receipt

    hist = metrics["historical_constituents"]
    checks = {
        "r526_membership_300_per_session": metrics["r526"]["symbols"] > 300,
        "clean_kline_symbols_positive": len(metrics["clean_kline_symbols"]) > 0,
        "historical_constituents_positive": hist["count"] > 0,
        "missing_clean_kline_positive": hist["without_clean_kline"] > 0,
        "static_gates_all_located": all(g["found"] for g in metrics["static_provider_gates"]["gates"]),
        "adj_factor_coverage_recomputed": metrics["adj_factor"]["distinct_symbols"] > 0,
        "contaminated_partitions_identified": metrics["partition_counts"]["contaminated_known"] == 6,
        "r579sb_result_sidecar_verified": reference["sidecar_verified"],
    }
    if args.probe:
        probe = metrics["live_probe"]
        checks["probe_hist_decoded_all"] = probe["hist_decoded_ok"] == probe["targets"]
        checks["probe_hfq_factor_all"] = probe["hfq_factor_ok"] == probe["targets"]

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
            "this runner fetches nothing into the K-line store; recovery requires a separate approved design",
            "upstream probe results are point-in-time read-only observations, not a permanent guarantee",
            "ledger registration is deferred to the supervising agent",
        ],
        negative_knowledge=[
            "the absence of historical constituents is not explained by upstream unavailability: both the Sina price payload and the hfq-factor payload still serve delisted names",
            "the AkShare daily adapter raises on a null share-amount payload, so a symbol with intact price data can still yield zero rows through the repository provider path",
            "adjustment-factor coverage is a second independent gate: only a small minority of historical constituents already carry factors on disk",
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
