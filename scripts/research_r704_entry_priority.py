#!/usr/bin/env python3
"""R704 observes purchase priority on R703's six frozen training paths."""

import argparse
import math
import multiprocessing
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import research_r703_slot_usage as slots
from tivelo_backtest.legacy import simulator

RESEARCH_ID = "R704"
RESEARCH_TYPE = "attribution"
RUNNER = "scripts/research_r704_entry_priority.py"
PLAN = "docs/research-audits/2026-12-14-r704-entry-priority-plan.md"
RESEARCH_PREREGISTRATION = "data/factor_research/research/r704_entry_priority_preregistration.json"
ROOT, prior, reader, drag = slots.ROOT, slots.prior, slots.reader, slots.drag
SOURCE = ROOT / drag.DIRECTORY / "r703_slot_usage_result.json"
PREREG = ROOT / RESEARCH_PREREGISTRATION
LABELS = {"strictly_higher": "全部严格更高", "tied_cutoff": "末位同分", "not_ranked": "未入排序池"}
LIMITS = [
    "仅解释 R703 当日补满交易。先处理日内止损等卖出，再处理开盘买入，卖后名额不代表开盘时可用仓位。",
    "信号日每行业最多三只候选。执行日同行业留仓和新买数仅描述持仓，不能据此推断行业拒单。",
    "选定前若干名后才检查资金、敞口和整手，未成交不递补。排序无法证明换股后能成交或获利。",
    "未入池仅指未观察到撮合器为该股读取评分。四组窗口重叠且共用 K7，不能加总为可追回收益。",
    *drag.LIMITS,
]


def design():
    plan = slots.design()
    frozen = reader._load(slots.PREREG)
    if {**plan, "created_at": frozen["created_at"]} != frozen:
        raise ValueError("R703 input drift")
    hashes = plan["input_hashes"]
    for path in (
        slots.RUNNER,
        PLAN,
        "backend/tests/test_research_r704_entry_priority.py",
        prior.recovery.base.SCORE_WEIGHT_IMPLEMENTATION,
    ):
        hashes[path] = prior.sha256_file(ROOT / path)
    hashes["R703"] = reader._sidecar(SOURCE)
    hashes["R703_preregistration"] = reader._sidecar(slots.PREREG)
    source = reader._load(SOURCE)
    if (
        source["preregistration_sha256"] != hashes["R703_preregistration"]
        or source["runner_sha256"] != hashes[slots.RUNNER]
        or source["research_id"] != slots.RESEARCH_ID
    ):
        raise ValueError("R703 source mismatch")
    params = plan["parameters"]
    params["source_result_hashes"].append(hashes["R703"])
    params.update(
        plan=PLAN,
        source_category="filled_today",
        categories=list(LABELS),
        ranking="Tivelo _matrix_entry_score calls, no score bounds, stable descending, asset-axis ties",
        test="Strictly higher scores for all opposite buys cover >50% of removed.filled_today profit in at least 3 of 4 groups. Zero denominator fails.",
    )
    plan["falsification_checks"][-1:] = [
        "Any R701 or R703 group mismatch or inconsistent purchase priority stops publication.",
        "Fewer than three strict majorities fails the hypothesis.",
    ]
    plan.update(
        research_id=RESEARCH_ID,
        runner=RUNNER,
        runner_sha256=prior.sha256_file(ROOT / RUNNER),
        data_source="R703 frozen groups and six source training paths",
        question="当日补满时，错过的 K7 盈利交易有多少进入候选组合的排序池且低于全部新买入股票？",
        hypothesis="四组中至少三组，此类交易贡献严格超过当日补满对应的 K7 独有盈利的一半。",
    )
    return prior.ResearchPreregistration.model_validate(plan).model_dump(mode="json")


def capture(rid):
    if multiprocessing.parent_process() is None:
        raise RuntimeError("R704 observation requires a dedicated child process")
    from app.backtest.engine import BacktestEngine

    original = BacktestEngine.simulate_market_matrix
    entry_score = simulator._matrix_entry_score
    observed = []

    def observe(self, matrix, config, *args, **kwargs):
        if (
            config.score_min is not None
            or config.score_max is not None
            or not config.score_descending
            or config.max_positions != 10
            or config.max_new_positions_per_day is not None
            or config.minute_fill
        ):
            raise ValueError("R704 matcher configuration drift")
        pools = {label[:10]: {} for label in matrix.timestamp_labels}
        last = (-1, -1)

        def record(market, time_id, asset_id):
            nonlocal last
            score = entry_score(market, time_id, asset_id)
            if market is not matrix or not math.isfinite(score) or (time_id, asset_id) <= last:
                raise ValueError("R704 invalid score or asset order")
            last = (time_id, asset_id)
            pools[matrix.timestamp_labels[time_id][:10]][matrix.symbols[asset_id]] = score
            return score

        # The matcher reads this score after _can_buy and just before the disabled score bounds.
        with patch.object(simulator, "_matrix_entry_score", record):
            result = original(self, matrix, config, *args, **kwargs)
        observed.append(pools)
        return result

    with patch.object(BacktestEngine, "simulate_market_matrix", observe):
        trades, flags = slots.capture(rid)
    return trades, flags, dict(zip(drag.WINDOWS, observed, strict=True))


def filled_days(trades, flags, pools, limit=10):
    """Check purchase membership even on days where sizing left slots empty."""
    filled = {}
    if flags.keys() != pools.keys():
        raise ValueError("R704 execution calendar drift")
    for day, scores in pools.items():
        held = {t["symbol"] for t in trades if t["entry_date"] < day < t["exit_date"]}
        sold = {t["symbol"] for t in trades if t["exit_date"] == day}
        buys = {t["symbol"]: t["entry_score"] for t in trades if t["entry_date"] == day}
        eligible = flags[day] - held - sold
        remaining = limit - len(held)
        # Insertion order is the observed asset axis. Trade records round scores to two places.
        ranked = sorted(scores, key=scores.get, reverse=True)
        if (
            remaining < 0
            or not scores.keys() <= eligible
            or not buys.keys() <= set(ranked[:remaining])
            or any(round(scores[s], 2) != value for s, value in buys.items())
        ):
            raise ValueError("R704 inconsistent purchase priority")
        if len(buys) == remaining > 0:
            filled[day] = (eligible - buys.keys(), held, buys, ranked, scores)
    return filled


def split(unmatched, days, expected, industries):
    groups = {k: dict(count=0, profit=0, loss=0, net=0) for k in LABELS}
    entries = []
    for trade in unmatched:
        day, symbol = trade["entry_date"], trade["symbol"]
        if day not in days:
            continue
        targets, held, buys, ranked, scores = days[day]
        if symbol not in targets:
            continue
        cutoff = scores[ranked[len(buys) - 1]]
        score = scores.get(symbol)
        if score is None:
            key = "not_ranked"
        elif score < cutoff:
            key = "strictly_higher"
        elif score == cutoff:
            key = "tied_cutoff"
        else:
            raise ValueError("R704 skipped stock above purchase cutoff")
        pnl = drag.cents(trade["pnl_amount"])
        group = groups[key]
        group["count"] += 1
        group["profit"] += max(pnl, 0)
        group["loss"] += max(-pnl, 0)
        group["net"] += pnl
        industry = industries[symbol]
        entries.append(
            dict(
                symbol=symbol,
                entry_date=day,
                category=key,
                pnl_cents=pnl,
                slots=len(buys),
                pool_size=len(ranked),
                rank=ranked.index(symbol) + 1 if score is not None else None,
                score=score,
                cutoff_score=cutoff,
                industry_held=sum(industries[s] == industry for s in held),
                industry_bought=sum(industries[s] == industry for s in buys),
            )
        )
    if {k: sum(g[k] for g in groups.values()) for k in groups["not_ranked"]} != expected:
        raise ValueError("R703 filled_today mismatch")
    return dict(groups=groups, entries=entries)


def majority(result):
    groups = result["groups"]
    return 2 * groups["strictly_higher"]["profit"] > sum(g["profit"] for g in groups.values())


def analyze(control, candidate, industries, signal, source):
    a, x, _ = control
    b, y, _ = candidate
    identity = {k: source[k] for k in ("id", "window")}
    if {**identity, **slots.signals.analyze(a, b, x, y)} != signal:
        raise ValueError("R701 group mismatch")
    match = prior.r669.align_trade_sets(a, b)
    result = dict(identity)
    for side, opposite in (("removed", candidate), ("added", control)):
        unmatched = match[side]
        groups = slots.split(unmatched, *opposite[:2], signal[side]["other"])
        if groups != source[side] or (
            side == "removed" and slots.majority(groups) != source["supported"]
        ):
            raise ValueError("R703 group mismatch")
        result[side] = split(unmatched, filled_days(*opposite), groups["filled_today"], industries)
    result["supported"] = majority(result["removed"])
    return result


def compare():
    paths = {}
    industries = None
    for rid in ("R673A", *drag.industry.SEEN):
        _, runs = drag.sources(rid)
        for run in runs.values():
            params = prior._manifest(ROOT, run)["config"]["params"]
            mapping = params["industry_by_symbol"]
            if params["max_industry_positions"] != 3 or (
                industries is not None and mapping != industries
            ):
                raise ValueError("R704 industry configuration drift")
            industries = mapping
        with ProcessPoolExecutor(1, mp_context=multiprocessing.get_context("spawn")) as pool:
            trades, flags, pools = pool.submit(capture, rid).result()
        paths[rid] = {w: (trades[w], flags[w], pools[w]) for w in drag.WINDOWS}
    signals = reader._load(slots.SOURCE)["metrics"]["rows"]
    source = reader._load(SOURCE)["metrics"]["rows"]
    keys = [(rid, w) for rid in drag.industry.SEEN for w in drag.WINDOWS]
    rows = []
    for (rid, w), signal, row in zip(keys, signals, source, strict=True):
        if (row["id"], row["window"]) != (rid, w):
            raise ValueError("R704 group order drift")
        rows.append(analyze(paths["R673A"][w], paths[rid][w], industries, signal, row))
    return rows


def report(rows, n):
    lines = [
        "# R704 当日补满时的建仓优先级",
        "",
        f"四组中 {n} 组，进入排序池且评分低于全部新买股票的交易贡献了严格过半的移除盈利。"
        + ("支持" if n >= 3 else "不支持")
        + "至少三组的假设。",
        "",
        "仅分解 R703 当日补满部分。移除指 K7 独有交易，新增指候选独有交易。按另一组合当天实际买入股票的最低分比较，末位同分按资产轴顺序决定。金额为元。",
        "",
        "| 研究 | 窗口 | 方向 | 另一组合新买入评分 | 笔数 | 盈利 | 亏损绝对额 | 净额 | 盈利占比 |",
        "|---|---|---|---|---:|---:|---:|---:|---:|",
    ]
    for row in rows:
        for side, title in (("removed", "移除"), ("added", "新增")):
            groups = row[side]["groups"]
            profit = sum(g["profit"] for g in groups.values())
            for key, label in LABELS.items():
                g = groups[key]
                share = f"{g['profit'] / profit:.2%}" if profit else "无盈利"
                lines.append(
                    f"| {row['id']} | {row['window']} | {title} | {label} | {g['count']} | "
                    f"{g['profit'] / 100:,.2f} | {g['loss'] / 100:,.2f} | {g['net'] / 100:,.2f} | {share} |"
                )
    lines.extend(
        [
            "",
            "JSON 逐笔列示名额、排序池规模、目标名次和原分、入选最低分、同行业留仓数及新买数。金额为分。",
            "",
        ]
    )
    return "\n".join([*lines, *["- " + x for x in LIMITS], ""])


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
            raise RuntimeError("R704 design drift")
    if not args.run:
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
                "priority_checks_passed": True,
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
                "Observed priority cannot establish the effect of changing the order of purchases."
            ],
        }
    )
    published = prior.publish_research_artifacts(
        ROOT / "data",
        preregistration_path=PREREG,
        result=result,
        markdown=report(rows, n),
        operation="r704_entry_priority_published",
    )
    print(published.ledger_record_id, published.result_sha256)


if __name__ == "__main__":
    main()
