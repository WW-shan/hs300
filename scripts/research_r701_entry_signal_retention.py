#!/usr/bin/env python3
"""R701: trace delayed entry flags for unmatched trades in R693."""

import argparse
import multiprocessing
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import numpy as np
import research_r693_trade_drag as drag

RESEARCH_ID = "R701"
RESEARCH_TYPE = "attribution"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r701_entry_signal_retention_preregistration.json"
)
RUNNER = "scripts/research_r701_entry_signal_retention.py"
PLAN = "docs/research-audits/2026-12-14-r701-entry-signal-retention-plan.md"
ROOT, prior, reader = drag.ROOT, drag.prior, drag.industry.prior
PREREG = ROOT / RESEARCH_PREREGISTRATION
SOURCE = ROOT / drag.DIRECTORY / "r693_trade_drag_result.json"
LIMITS = [
    "信号按另一组合撮合前的执行日标志判断。保留信号不保证能成交，无法单独归因于仓位、资金或排序。",
    "已持有和当日退出按另一组合实际交易日期划分，不推断具体拒单原因。整笔金额不代表可追回利润。",
    *drag.LIMITS,
]


def _entry_sources(matrix):
    """Map execution day and symbol to original signal day, including empty days."""
    days = [label[:10] for label in matrix.timestamp_labels]
    symbols = matrix.symbols
    shape = (len(days), len(symbols))
    if (
        not days
        or days != sorted(set(days))
        or not symbols
        or len(set(symbols)) != len(symbols)
        or matrix.entry.shape != shape
        or matrix.entry_signal_time.shape != shape
    ):
        raise RuntimeError("R701 invalid daily matcher axes")
    sources = {day: {} for day in days}
    for i, day in enumerate(days):
        # The matcher examines this row before omitting held or just-sold names.
        for j in np.flatnonzero(matrix.entry[i]):
            source = int(matrix.entry_signal_time[i, j])
            if not 0 <= source < i:
                raise RuntimeError("R701 invalid open_t+1 signal time")
            sources[day][symbols[j]] = days[source]
    return sources


def capture(rid):
    """Return (trades[window], signals[window][execution_day]) from one worker."""
    if multiprocessing.parent_process() is None:
        raise RuntimeError("R701 capture requires a dedicated child process")

    from app.backtest.engine import BacktestEngine

    original = BacktestEngine.simulate_market_matrix
    observed = []

    def observe(self, matrix, config, *args, **kwargs):
        if config.entry_fill != "open_t+1" or len(observed) >= len(drag.WINDOWS):
            raise RuntimeError("R701 unexpected matcher call")
        observed.append(_entry_sources(matrix))
        return original(self, matrix, config, *args, **kwargs)

    # R693 executes once per window in WINDOWS order and checks each replay.
    with patch.object(BacktestEngine, "simulate_market_matrix", observe):
        industries, trades = drag.replay(rid, True)
    if tuple(trades) != drag.WINDOWS or len(observed) != len(drag.WINDOWS):
        raise RuntimeError("R701 replay window mismatch")
    signals = {}
    for window, sources in zip(drag.WINDOWS, observed, strict=True):
        for trade in trades[window]:
            day, symbol = trade["entry_date"], trade["symbol"]
            if (
                symbol not in industries
                or symbol not in sources.get(day, {})
                or sources[day][symbol] != trade["entry_signal_date"]
            ):
                raise RuntimeError(f"R701 entry mismatch {rid}/{window}/{day}/{symbol}")
        signals[window] = {day: frozenset(row) for day, row in sources.items()}
    return trades, signals


def analyze(control, candidate, control_flags, candidate_flags):
    matched = prior.r669.align_trade_sets(control, candidate)
    if (
        matched["status"] != "aligned"
        or not control_flags
        or control_flags.keys() != candidate_flags.keys()
    ):
        raise ValueError("R701 ambiguous entries or calendar")
    result = {}
    for side, flags, opposite in [
        ("removed", candidate_flags, candidate),
        ("added", control_flags, control),
    ]:
        buckets = {
            key: dict(count=0, profit=0, loss=0, net=0)
            for key in ("absent", "held", "exit_day", "other")
        }
        for trade in matched[side]:
            symbol, day = trade["symbol"], trade["entry_date"]
            if day not in flags:
                raise ValueError("R701 missing execution day")
            if symbol not in flags[day]:
                key = "absent"
            elif any(
                t["symbol"] == symbol and t["entry_date"] < day < t["exit_date"] for t in opposite
            ):
                key = "held"
            elif any(t["symbol"] == symbol and t["exit_date"] == day for t in opposite):
                key = "exit_day"
            else:
                key = "other"
            value = drag.cents(trade["pnl_amount"])
            group = buckets[key]
            group["count"] += 1
            group["net"] += value
            group["profit"] += max(value, 0)
            group["loss"] += max(-value, 0)
        result[side] = buckets
    removed = result["removed"]
    missed = sum(b["profit"] for b in removed.values())
    retained = missed - removed["absent"]["profit"]
    return dict(
        **result, missed_cents=missed, retained_cents=retained, supported=2 * retained > missed
    )


def reconcile(result, original):
    for side, profit, loss in [
        ("removed", "missed_profit", "avoided_loss"),
        ("added", "added_profit", "added_loss"),
    ]:
        groups = result[side].values()
        expected_count = sum(
            v[0] for k, v in original["groups"].items() if k.startswith(side + "_")
        )
        expected = {**original["drag"], **original["offset"]}
        if (
            sum(g["count"] for g in groups) != expected_count
            or sum(g["profit"] for g in groups) != expected.get(profit, 0)
            or sum(g["loss"] for g in groups) != expected.get(loss, 0)
        ):
            raise RuntimeError("R701 unmatched amounts or counts differ from R693")


def design():
    plan = drag.design()
    frozen = reader._load(drag.PREREG)
    if {**plan, "created_at": frozen["created_at"]} != frozen:
        raise RuntimeError("R693 input drift")
    hashes = plan["input_hashes"]
    for file in [
        PLAN,
        drag.RUNNER,
        "backend/tests/test_research_r701_entry_signal_retention.py",
    ]:
        hashes[file] = prior.sha256_file(ROOT / file)
    hashes["R693"] = reader._sidecar(SOURCE)
    hashes["R693_preregistration"] = reader._sidecar(drag.PREREG)
    if reader._load(SOURCE)["preregistration_sha256"] != hashes["R693_preregistration"]:
        raise RuntimeError("R693 preregistration mismatch")
    params = plan["parameters"]
    hashes["R698"] = reader._sidecar(ROOT / drag.DIRECTORY / "r698_holding_overlap_result.json")
    params["source_result_hashes"].extend([hashes["R693"], hashes["R698"]])
    params.update(
        plan=PLAN,
        signal="opposite delayed matrix.entry on actual entry date, before matching",
        categories=["absent", "held", "exit_day", "other"],
        minimum_share=0.5,
        test="strict majority of removed winner profit retaining the signal in at least three groups",
    )
    plan["falsification_checks"][-1] = (
        "Fewer than three groups above half fails the hypothesis. Reconcile every denominator to R693."
    )
    plan.update(
        research_id=RESEARCH_ID,
        runner=RUNNER,
        runner_sha256=prior.sha256_file(ROOT / RUNNER),
        data_source="R693 and its six frozen training paths",
        question="R693 错过的 K7 盈利交易中，多少在候选撮合前仍有同股同日入场信号？",
        hypothesis="四组中至少三组，仍有信号的交易贡献严格超过一半的移除盈利。",
    )
    return prior.ResearchPreregistration.model_validate(plan).model_dump(mode="json")


def compare():
    paths, flags = {}, {}
    for rid in ("R673A", *drag.industry.SEEN):
        with ProcessPoolExecutor(1, mp_context=multiprocessing.get_context("spawn")) as pool:
            paths[rid], flags[rid] = pool.submit(capture, rid).result()
        print(rid, "verified", flush=True)
    expected = {
        (r["id"], r["window"]): r["overall"] for r in reader._load(SOURCE)["metrics"]["rows"]
    }
    rows = []
    for rid in drag.industry.SEEN:
        for w in drag.WINDOWS:
            a, b = paths["R673A"][w], paths[rid][w]
            original = expected[rid, w]
            if drag.bridge(a, b) != original:
                raise RuntimeError("R693 attribution mismatch")
            result = analyze(a, b, flags["R673A"][w], flags[rid][w])
            reconcile(result, original)
            rows.append(dict(id=rid, window=w, **result))
    return rows


def report(rows, n):
    lines = [
        "# R701 错过的 K7 盈利交易是否仍有入场信号",
        "",
        f"四组中 {n} 组有严格过半的移除盈利在候选撮合前仍有信号。"
        + ("支持" if n >= 3 else "不支持")
        + "至少三组的假设。",
        "",
        "按实际建仓日与股票匹配。下表按 K7 整笔盈利加权，单位为元。后三个金额列均有信号。",
        "",
        "| 候选 | 窗口 | 移除盈利 | 无信号 | 已持有 | 当日退出 | 其余 | 信号保留占比 |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for row in rows:
        total = row["missed_cents"]
        pct = f"{row['retained_cents'] / total:.2%}" if total else "无盈利"
        amounts = [
            total,
            *[row["removed"][k]["profit"] for k in ("absent", "held", "exit_day", "other")],
        ]
        lines.append(
            "| "
            + " | ".join([row["id"], row["window"], *[f"{v / 100:,.2f}" for v in amounts], pct])
            + " |"
        )
    return "\n".join(
        [
            *lines,
            "",
            "JSON 对移除和新增交易分别列出笔数、盈利、亏损绝对额与净额（分）。",
            "",
            *["- " + x for x in LIMITS],
            "",
        ]
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group(required=True)
    for name in ("design-check", "freeze-preregistration", "run"):
        actions.add_argument("--" + name, action="store_true")
    args = parser.parse_args()
    plan = design()
    if args.freeze_preregistration:
        with prior.FileLock(ROOT / "data/factor_research/.write.lock"):
            if PREREG.exists() or Path(str(PREREG) + ".sha256").exists():
                raise FileExistsError(PREREG)
            prior.atomic_write_json(PREREG, plan)
            prior.atomic_write_sidecar(PREREG)
    if PREREG.exists() or args.run:
        digest = reader._sidecar(PREREG)
        frozen = reader._load(PREREG)
        if {**plan, "created_at": frozen["created_at"]} != frozen:
            raise RuntimeError("R701 design drift")
    if args.design_check or args.freeze_preregistration:
        print(plan["gates"])
        return
    rows = compare()
    n = sum(r["supported"] for r in rows)
    params = plan["parameters"]
    result = prior.ResearchResultEnvelope.model_validate(
        {
            **{
                k: plan[k]
                for k in (
                    "research_id",
                    "research_type",
                    "runner",
                    "runner_sha256",
                    "output_policy",
                )
            },
            "preregistration_sha256": digest,
            "generated_at": datetime.now().astimezone(),
            "conclusion": "diagnostic_only",
            "gate_results": {
                **plan["gates"],
                "all_replays_exact": True,
                "trade_reconciliations_passed": True,
            },
            "metrics": {
                "standard_validation": params["standard_validation"],
                "rows": rows,
                "majority_count": n,
                "supported": n >= 3,
            },
            "source_result_hashes": params["source_result_hashes"],
            "known_limits": LIMITS,
            "negative_knowledge": [
                "The delayed entry flag alone cannot identify why the opposite portfolio did not buy."
            ],
        }
    )
    published = prior.publish_research_artifacts(
        ROOT / "data",
        preregistration_path=PREREG,
        result=result,
        markdown=report(rows, n),
        operation="r701_entry_signal_retention_published",
    )
    print(published.ledger_record_id, published.result_sha256)


if __name__ == "__main__":
    main()
