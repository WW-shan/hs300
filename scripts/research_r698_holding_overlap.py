#!/usr/bin/env python3
"""R698: measure holding overlap for the missed K7 winners in R693."""

import argparse
import multiprocessing
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from pathlib import Path

import research_r693_trade_drag as drag

RESEARCH_ID = "R698"
RESEARCH_TYPE = "attribution"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r698_holding_overlap_preregistration.json"
)
RUNNER = "scripts/research_r698_holding_overlap.py"
PLAN = "docs/research-audits/2026-12-14-r698-holding-overlap-plan.md"
ROOT, prior, reader = drag.ROOT, drag.prior, drag.industry.prior
PREREG = ROOT / RESEARCH_PREREGISTRATION
SOURCE = ROOT / drag.DIRECTORY / "r693_trade_drag_result.json"
LIMITS = [
    "持有交易日含建仓日、不含退出日。按整笔 K7 盈利分组，无法从重叠天数推断重叠日损益。",
    "交集候选整笔净额包含交集以外的损益，按候选建仓去重，不能从移除盈利中直接扣除。",
    *drag.LIMITS,
]


def analyze(control, candidate, days, expected_cents):
    matched = prior.r669.align_trade_sets(control, candidate)
    if matched["status"] != "aligned" or not days or list(days) != sorted(set(days)):
        raise ValueError("ambiguous entries or calendar")
    index = {d: i for i, d in enumerate(days)}

    def holding(t):
        start = index.get(t["entry_date"])
        end = index.get(t["exit_date"])
        if start is None or end is None or end <= start or end - start != t["duration"]:
            raise ValueError("inconsistent holding duration")
        return set(range(start, end))

    positions = [(t["symbol"], holding(t)) for t in candidate]
    for t, _ in matched["common"]:
        holding(t)
    buckets = {
        k: dict(count=0, profit_cents=0) for k in ["none", "partial", "majority"]
    }
    used = set()
    for trade in matched["removed"]:
        active = holding(trade)
        profit = drag.cents(trade["pnl_amount"])
        if profit <= 0:
            continue
        covered = set()
        for i, (symbol, sessions) in enumerate(positions):
            if symbol == trade["symbol"] and active & sessions:
                used.add(i)
                covered.update(active & sessions)
        group = (
            "none"
            if not covered
            else "majority"
            if 2 * len(covered) >= len(active)
            else "partial"
        )
        buckets[group]["count"] += 1
        buckets[group]["profit_cents"] += profit
    missed = sum(b["profit_cents"] for b in buckets.values())
    if missed != expected_cents:
        raise ValueError("R693 missed profit mismatch")
    amount = buckets["majority"]["profit_cents"]
    return dict(
        buckets=buckets,
        missed_cents=missed,
        covered_cents=amount,
        supported=2 * amount > missed,
        overlap_candidate_net_cents=sum(
            drag.cents(candidate[i]["pnl_amount"]) for i in used
        ),
    )


def design():
    plan = drag.design()
    frozen = reader._load(drag.PREREG)
    if {**plan, "created_at": frozen["created_at"]} != frozen:
        raise RuntimeError("R693 input drift")
    hashes = plan["input_hashes"]
    for file in [
        PLAN,
        drag.RUNNER,
        "backend/tests/test_research_r698_holding_overlap.py",
    ]:
        hashes[file] = prior.sha256_file(ROOT / file)
    hashes["R693"] = reader._sidecar(SOURCE)
    hashes["R693_preregistration"] = reader._sidecar(drag.PREREG)
    if reader._load(SOURCE)["preregistration_sha256"] != hashes["R693_preregistration"]:
        raise RuntimeError("R693 preregistration mismatch")
    params = plan["parameters"]
    params["source_result_hashes"].append(hashes["R693"])
    params.update(
        plan=PLAN,
        holding="[entry,exit) on K7 matrix, same-symbol union",
        minimum_share=0.5,
        test="strict majority of removed winner profit in at least three groups",
    )
    plan["falsification_checks"][-1] = (
        "Fewer than three groups above half fails the hypothesis. Reconcile every denominator to R693."
    )
    plan.update(
        research_id=RESEARCH_ID,
        runner=RUNNER,
        runner_sha256=prior.sha256_file(ROOT / RUNNER),
        data_source="R693 and its six frozen training paths",
        question="R693 移除盈利中有多少来自同股错日建仓且持有时段大幅重叠的交易？",
        hypothesis="四组中至少三组，持有日覆盖至少一半的交易贡献严格超过一半的移除盈利。",
    )
    return prior.ResearchPreregistration.model_validate(plan).model_dump(mode="json")


def compare():
    paths = {}
    for rid in ("R673A", *drag.industry.SEEN):
        with ProcessPoolExecutor(
            1, mp_context=multiprocessing.get_context("spawn")
        ) as pool:
            _, paths[rid] = pool.submit(drag.replay, rid, True).result()
        print(rid, "verified", flush=True)
    prepared = prior.recovery.base._load_prepared(ROOT)["prepared_by_window"]
    expected = {
        (r["id"], r["window"]): r["overall"]
        for r in reader._load(SOURCE)["metrics"]["rows"]
    }
    rows = []
    for rid in drag.industry.SEEN:
        for w in drag.WINDOWS:
            a, b = paths["R673A"][w], paths[rid][w]
            original = expected[rid, w]
            if drag.bridge(a, b) != original:
                raise RuntimeError("R693 attribution mismatch")
            days = [str(d)[:10] for d in prepared[w].market_data.timestamp_labels]
            result = analyze(a, b, days, original["drag"]["missed_profit"])
            rows.append(dict(id=rid, window=w, **result))
    return rows


def report(rows, n):
    lines = [
        "# R698 同股持仓时段重合",
        "",
        f"四组中 {n} 组的过半移除盈利来自覆盖至少一半持有日的交易。"
        + ("支持" if n >= 3 else "不支持")
        + "至少三组的假设。",
        "",
        "按 R693 未匹配到同股同日建仓的 K7 盈利交易分组。金额为元，比例按整笔盈利加权。",
        "",
        "| 研究 | 窗口 | 移除盈利 | 无交集 | 不足一半且有交集 | 至少一半 | 至少一半占比 | 交集候选整笔净额 |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for r in rows:
        total = r["missed_cents"]
        pct = f"{r['covered_cents'] / total:.2%}" if total else "无盈利"
        amounts = [
            total,
            *[r["buckets"][k]["profit_cents"] for k in ("none", "partial", "majority")],
        ]
        lines.append(
            "| "
            + " | ".join(
                [
                    r["id"],
                    r["window"],
                    *[f"{v / 100:,.2f}" for v in amounts],
                    pct,
                    f"{r['overlap_candidate_net_cents'] / 100:,.2f}",
                ]
            )
            + " |"
        )
    return "\n".join([*lines, "", *["- " + s for s in LIMITS], ""])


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
            raise RuntimeError("R698 design drift")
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
                "Holding overlap cannot identify profit captured during shared sessions."
            ],
        }
    )
    published = prior.publish_research_artifacts(
        ROOT / "data",
        preregistration_path=PREREG,
        result=result,
        markdown=report(rows, n),
        operation="r698_holding_overlap_published",
    )
    print(published.ledger_record_id, published.result_sha256)


if __name__ == "__main__":
    main()
