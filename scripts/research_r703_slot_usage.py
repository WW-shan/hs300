#!/usr/bin/env python3
"""R703: reconcile position counts for R701's remaining unmatched entries."""

import argparse
import multiprocessing
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import research_r701_entry_signal_retention as signals

RESEARCH_ID = "R703"
RESEARCH_TYPE = "attribution"
RUNNER = "scripts/research_r703_slot_usage.py"
PLAN = "docs/research-audits/2026-12-14-r703-slot-usage-plan.md"
RESEARCH_PREREGISTRATION = "data/factor_research/research/r703_slot_usage_preregistration.json"
ROOT, prior, reader, drag = signals.ROOT, signals.prior, signals.reader, signals.drag
SOURCE = ROOT / drag.DIRECTORY / "r701_entry_signal_retention_result.json"
LIMITS = [
    "仅拆分 R701 有信号、未持有且未当日退出的交易。按实际笔数判断仓位，不推断具体排序、资金或拒单原因。",
    "当日补满不表示放宽持仓上限会提高收益。各组共用基准且窗口重叠，不能合并为独立样本。",
    *drag.LIMITS,
]


def design():
    plan = signals.design()
    frozen = reader._load(signals.PREREG)
    if {**plan, "created_at": frozen["created_at"]} != frozen:
        raise ValueError("R701 input drift")
    hashes = plan["input_hashes"]
    for name in (signals.RUNNER, PLAN, "backend/tests/test_research_r703_slot_usage.py"):
        hashes[name] = prior.sha256_file(ROOT / name)
    hashes["R701"] = reader._sidecar(SOURCE)
    hashes["R701_preregistration"] = reader._sidecar(signals.PREREG)
    params = plan["parameters"]
    params["source_result_hashes"].append(hashes["R701"])
    params.update(
        plan=PLAN,
        source_category="other",
        categories=["full_before", "filled_today", "spare"],
        max_positions=10,
        test="strict majority of other missed profit at full capacity before buys in at least three groups",
    )
    plan.update(
        research_id=RESEARCH_ID,
        runner=RUNNER,
        runner_sha256=prior.sha256_file(ROOT / RUNNER),
        data_source="R701 frozen entry groups and six source training paths",
        question="R701 其余有信号的错过盈利有多少发生在当天卖出后、买入前已满仓时？",
        hypothesis="四组中至少三组，买入前已满仓对应的盈利严格超过其余有信号移除盈利的一半。",
    )
    return prior.ResearchPreregistration.model_validate(plan).model_dump(mode="json")


def capture(rid):
    original = prior._checked_trades

    def checked(result, source, select_stats):
        trades = original(result, source, select_stats)
        config = prior._manifest(ROOT, source)["config"]
        if config["max_positions"] != 10 or config["max_new_positions_per_day"] is not None:
            raise ValueError("R703 capacity drift")
        # Cross-check recorded exit dates against actual closing positions, including settlement.
        for row in result.equity_curve:
            day = str(row["date"])[:10]
            if row["positions"] != sum(t["entry_date"] <= day < t["exit_date"] for t in trades):
                raise ValueError("R703 end-of-day positions mismatch")
        return trades

    with patch.object(prior, "_checked_trades", checked):
        return signals.capture(rid)


def split(unmatched, opposite, flags, expected, limit=10):
    groups = {
        k: dict(count=0, profit=0, loss=0, net=0) for k in ("full_before", "filled_today", "spare")
    }
    for t in unmatched:
        day, symbol = t["entry_date"], t["symbol"]
        if symbol not in flags[day] or any(
            u["symbol"] == symbol and u["entry_date"] < day <= u["exit_date"] for u in opposite
        ):
            continue
        before = sum(u["entry_date"] < day < u["exit_date"] for u in opposite)
        after = before + sum(u["entry_date"] == day for u in opposite)
        if after > limit:
            raise ValueError("R703 position limit exceeded")
        g = groups[
            "full_before" if before == limit else "filled_today" if after == limit else "spare"
        ]
        pnl = drag.cents(t["pnl_amount"])
        g["count"] += 1
        g["net"] += pnl
        g["profit"] += max(pnl, 0)
        g["loss"] += max(-pnl, 0)
    if {k: sum(g[k] for g in groups.values()) for k in groups["spare"]} != expected:
        raise ValueError("R701 other mismatch")
    return groups


def majority(groups):
    return 2 * groups["full_before"]["profit"] > sum(g["profit"] for g in groups.values())


def compare():
    paths, flags = {}, {}
    for rid in ("R673A", *drag.industry.SEEN):
        with ProcessPoolExecutor(1, mp_context=multiprocessing.get_context("spawn")) as pool:
            paths[rid], flags[rid] = pool.submit(capture, rid).result()
    rows = []
    for row in reader._load(SOURCE)["metrics"]["rows"]:
        rid, w = row["id"], row["window"]
        a, b = paths["R673A"][w], paths[rid][w]
        x, y = flags["R673A"][w], flags[rid][w]
        if dict(id=rid, window=w, **signals.analyze(a, b, x, y)) != row:
            raise ValueError("R701 group mismatch")
        match = prior.r669.align_trade_sets(a, b)
        removed = split(match["removed"], b, y, row["removed"]["other"])
        added = split(match["added"], a, x, row["added"]["other"])
        rows.append(
            dict(id=rid, window=w, removed=removed, added=added, supported=majority(removed))
        )
    return rows


def report(rows, n):
    lines = [
        "# R703 卖出后与买入后的仓位使用",
        "",
        f"四组中 {n} 组的买入前已满仓金额严格过半。"
        + ("支持" if n >= 3 else "不支持")
        + "至少三组的假设。",
        "",
        "仅看 R701 其余有信号的 K7 独有盈利，金额为元。JSON 同时列出双向笔数、盈利、亏损绝对额和净额（分）。",
        "",
        "| 研究 | 窗口 | 买入前已满 | 当日补满 | 仍有空位 | 买入前已满占比 |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for r in rows:
        amounts = [r["removed"][k]["profit"] for k in ("full_before", "filled_today", "spare")]
        share = f"{amounts[0] / sum(amounts):.2%}" if sum(amounts) else "无盈利"
        lines.append(
            "| "
            + " | ".join([r["id"], r["window"], *[f"{v / 100:,.2f}" for v in amounts], share])
            + " |"
        )
    return "\n".join([*lines, "", *["- " + x for x in LIMITS], ""])


PREREG = ROOT / RESEARCH_PREREGISTRATION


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
            raise RuntimeError("R703 design drift")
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
                "Position counts cannot establish the effect of changing capacity or selection order."
            ],
        }
    )
    published = prior.publish_research_artifacts(
        ROOT / "data",
        preregistration_path=PREREG,
        result=result,
        markdown=report(rows, n),
        operation="r703_slot_usage_published",
    )
    print(published.ledger_record_id, published.result_sha256)


if __name__ == "__main__":
    main()
