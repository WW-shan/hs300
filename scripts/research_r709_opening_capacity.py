#!/usr/bin/env python3
"""R709 checks opening resources against R708's frozen trades and daily cash."""

import argparse
import json
import math
from collections import Counter, defaultdict
from datetime import datetime
from unittest.mock import patch

import research_r708_margin_flow as source

RESEARCH_ID = "R709"
RESEARCH_TYPE = "attribution"
RUNNER = "scripts/research_r709_opening_capacity.py"
PLAN = "docs/research-audits/2026-12-15-r709-opening-capacity-plan.md"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r709_opening_capacity_preregistration.json"
)
ROOT, prior = source.ROOT, source.timing.prior
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = source.PREREG.with_name("r708_margin_flow_result.json")
LIMITS = [
    "仅按原路径逐日检查。开盘退出可立即释放资源，递延或同日有计划卖出的止损日单列，末日不新买。",
    "各窗口重叠，无法累加为独立样本。资源缺口不能推断替代成交、净值或收益影响。",
    *source.LIMITS,
]


def stop_kind(trade, matrix, entry_i, exit_i, asset_i):
    if trade["blocked_exit_days"] > 0:
        return "deferred"
    entry = float(matrix.open[entry_i, asset_i])
    opening = float(matrix.open[exit_i, asset_i])
    if not all(math.isfinite(x) and x > 0 for x in (entry, opening)):
        raise ValueError("R709 missing open")
    threshold = entry * 0.88
    if opening <= threshold:
        return "gap"
    if not 0 < float(matrix.low[exit_i, asset_i]) <= threshold:
        raise ValueError("R709 stop not reached")
    if matrix.exit[exit_i, asset_i] or trade["duration"] >= 60:
        return "scheduled_overlap"
    return "intraday"


def cents(value):
    return round(value * 100)


def opening_gap(positions, cash_cents, open_exits, intraday_exits, buys, limit=10):
    slots = limit - positions + len(open_exits)
    available = cash_cents + sum(cents(t["exit_value"]) for t in open_exits)
    spend = sum(cents(t["entry_value"]) for t in buys)
    slot_gap = max(len(buys) - slots, 0)
    cash_gap = max(spend - available, 0)
    if slot_gap > len(intraday_exits) or cash_gap > sum(
        cents(t["exit_value"]) for t in intraday_exits
    ):
        raise ValueError("R709 fills exceed recorded resources")
    return dict(slot_deficit=slot_gap, cash_deficit_cents=cash_gap)


def attribute(matrix, curve, trades, capital, settlements):
    days = {str(d)[:10]: i for i, d in enumerate(matrix.timestamp_labels)}
    assets = {s: i for i, s in enumerate(matrix.symbols)}
    last = str(curve[-1]["date"])[:10]
    buys, exits = defaultdict(list), defaultdict(list)
    counts = Counter()
    for n, trade in enumerate(trades):
        buy, sell = trade["entry_date"], trade["exit_date"]
        buys[buy].append(trade)
        if n >= len(trades) - settlements:
            sell, kind = last, "settlement"
        elif trade["exit_reason"] == "stop_loss":
            kind = stop_kind(trade, matrix, days[buy], days[sell], assets[trade["symbol"]])
        elif trade["exit_reason"] in ("signal", "max_hold", "end"):
            kind = "scheduled"
        else:
            raise ValueError("R709 unknown exit")
        exits[sell].append((kind, trade))
        counts[kind] += 1
    positions, cash, gaps = 0, cents(capital), []
    excluded, conflicts = [], 0
    for point in curve:
        day = str(point["date"])[:10]
        fills, sold = buys[day], exits[day]
        if day == last and fills:
            raise ValueError("R709 terminal purchase")
        if any(k in ("scheduled_overlap", "deferred") for k, _ in sold):
            excluded.append(day)
        elif fills:
            later = [t for k, t in sold if k == "intraday"]
            early = [t for k, t in sold if k != "intraday"]
            conflicts += bool(later)
            gap = opening_gap(positions, cash, early, later, fills)
            if any(gap.values()):
                gaps.append(dict(date=day, buys=len(fills), intraday_stops=len(later), **gap))
        cash += sum(cents(t["exit_value"]) for _, t in sold) - sum(
            cents(t["entry_value"]) for t in fills
        )
        positions += len(fills) - len(sold)
        if (positions, cash) != (point["positions"], cents(point["cash"])):
            raise ValueError(f"R709 end-of-day mismatch {day}")
    if (
        positions
        or buys[last]
        or not (set(buys) | set(exits)) <= {str(x["date"])[:10] for x in curve}
    ):
        raise ValueError("R709 unreconciled trades")
    return dict(
        exit_counts=dict(counts),
        excluded_dates=excluded,
        joint_days=conflicts,
        deficit_days=len(gaps),
        slot_days=sum(x["slot_deficit"] > 0 for x in gaps),
        cash_days=sum(x["cash_deficit_cents"] > 0 for x in gaps),
        gaps=gaps,
    )


def design():
    pre_sha, raw = prior._read_verified_sidecar(source.PREREG)
    frozen = json.loads(raw)
    digest, raw = prior._read_verified_sidecar(RESULT)
    result = json.loads(raw)
    if (
        result["preregistration_sha256"] != pre_sha
        or result["metrics"]["design"] != frozen["parameters"]
        or result["runner_sha256"] != frozen["runner_sha256"]
        or prior.sha256_file(ROOT / source.RUNNER) != result["runner_sha256"]
    ):
        raise ValueError("R709 source drift")
    hashes = {"R708": digest, "R708_preregistration": pre_sha}
    for path in (
        PLAN,
        RUNNER,
        source.RUNNER,
        prior.RUNNER,
        prior.recovery.base.SCORE_WEIGHT_IMPLEMENTATION,
        "backend/tests/test_research_r709_opening_capacity.py",
    ):
        hashes[path] = prior.sha256_file(ROOT / path)
    records = {}
    rows = result["metrics"]["runs"]
    for row, spec, expected in zip(
        rows, source.run_rows(), frozen["parameters"]["execution_config_sha256"], strict=True
    ):
        if any(row[k] != value for k, value in spec.items()):
            raise ValueError("R709 grid drift")
        if row["cost"] != "2x":
            continue
        if prior._manifest(ROOT, row)["config_sha256"] != expected:
            raise ValueError("R709 config drift")
        key = row["variant"] + "|" + row["window"]
        hashes[key] = row["manifest_sha256"]
        records[key] = {k: row[k] for k in ("run_id", "curve_sha256", "manifest_sha256")}
    if len(records) != 14:
        raise ValueError("R709 incomplete sources")
    plan = prior._declaration(hashes, records, [digest])
    plan.update(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        runner=RUNNER,
        runner_sha256=hashes[RUNNER],
        data_source="R708 frozen 2x paths",
        question="开盘买入是否依赖同日盘中止损释放的资金或仓位？",
        hypothesis="两个连续训练组合各至少有一天缺少开盘可用资金或仓位。",
        gates={**plan["gates"], "replay_count": 14},
        parameters={
            **{
                k: plan["parameters"][k]
                for k in ("source_runs", "source_result_hashes", "standard_validation", "selection")
            },
            "plan": PLAN,
            "primary": "train",
            "disclosure_only": [w for w in source.runtime.ALL_WINDOWS if w != "train"],
            "excluded_stop_days": ["scheduled_overlap", "deferred"],
            "cash_unit": "CNY cents",
            "max_positions": 10,
        },
        falsification_checks=[
            "原路径或逐日现金、仓数无法复原则停止。",
            "任一连续训练组缺口日为零则假设不成立。",
        ],
    )
    return (
        prior.ResearchPreregistration.model_validate(plan).model_dump(mode="json"),
        frozen,
        [r for r in rows if r["cost"] == "2x"],
    )


def settlement_dates(trades, count, last):
    # A blocked terminal sale can use an earlier price date but free cash only at the end.
    if not 0 <= count <= len(trades):
        raise ValueError("R709 invalid settlement count")
    first = len(trades) - count
    return trades[:first] + [{**t, "exit_date": last} for t in trades[first:]]


def replay(loaded, row, benchmark):
    service = loaded["service"]
    _, binding = source.execution(loaded, row)
    original = service.engine.simulate_market_matrix
    observed = []

    def record(matrix, config, *args, **kwargs):
        if (
            config.entry_fill != "open_t+1"
            or config.exit_fill != "open_t+1"
            or abs(config.stop_loss_pct) != 0.12
            or config.max_hold_days != 60
            or config.minute_fill
            or matrix.entry_price is not None
            or config.max_positions != 10
        ):
            raise ValueError("R709 matcher mismatch")
        result = original(matrix, config, *args, **kwargs)
        observed.append((matrix, result.stats["terminal_settlement_count"]))
        return result

    with patch.object(service.engine, "simulate_market_matrix", record):
        result = service.run(
            binding["config"],
            prepared=binding["prepared"],
            result_policy=prior.BacktestResultPolicy(include_monte_carlo=False),
        )
    curve, trades = result.equity_curve, result.trades
    if (
        result.error
        or result.evidence
        or len(observed) != 1
        or source.runtime.canonical_sha256(curve) != row["curve_sha256"]
        or len(trades) != row["profile"]["trade_count"]
        or source.aligned_profile(dict(curve=curve, trades=trades), benchmark) != row["profile"]
    ):
        raise ValueError(f"R709 replay mismatch {row['run_id']} {result.error}")
    matrix, settlements = observed[0]
    checks = settlement_dates(trades, settlements, str(curve[-1]["date"])[:10])
    prior.r669._validate_duration_calendar(
        checks, prepared=binding["prepared"], label=row["run_id"]
    )
    prior._profile(checks)
    summary = attribute(matrix, curve, trades, binding["config"].initial_capital, settlements)
    return dict(variant=row["variant"], window=row["window"], run_id=row["run_id"], **summary)


def report(rows, supported):
    decision = "支持" if supported else "不支持"
    lines = [
        "# R709 开盘买入的资金与仓位来源",
        "",
        f"连续训练结果{decision}两组均出现至少一个开盘资源不足日的假设。仅重放 R708 的 14 条两倍成本路径。",
        "",
        "同日指纯盘中止损与开盘新买同时出现，排除有递延止损或计划卖出重叠的日期。缺口日取仓位和资金不足的并集。",
        "",
        "| 组合 | 窗口 | 同日 | 仓位不足日 | 资金不足日 | 缺口日 | 排除日 |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for r in rows:
        name = "静态" if r["variant"] == source.CONTROL else "加融资流量"
        lines.append(
            f"| {name} | {r['window']} | {r['joint_days']} | {r['slot_days']} | {r['cash_days']} | {r['deficit_days']} | {len(r['excluded_dates'])} |"
        )
    return "\n".join([*lines, "", *["- " + x for x in LIMITS], ""])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    for option in ("design-check", "freeze-preregistration", "run"):
        action.add_argument("--" + option, action="store_true")
    args = parser.parse_args(argv)
    if args.run:
        digest, raw = prior._read_verified_sidecar(PREREG)
        frozen = json.loads(raw)
        if PREREG.with_name("r709_opening_capacity_result.json").exists():
            raise FileExistsError("R709 already published")
    plan, pre, sources = design()
    if args.run and {**plan, "created_at": frozen["created_at"]} != frozen:
        raise ValueError("R709 frozen input drift")
    loaded = source.prepare()
    if {**source.design(loaded), "created_at": pre["created_at"]} != pre:
        raise ValueError("R708 binding drift")
    if args.freeze_preregistration:
        source.engine._write_immutable(
            PREREG,
            (
                json.dumps(plan, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
                + "\n"
            ).encode(),
        )
    if not args.run:
        print(plan["gates"])
        return
    benchmark = source.runtime.base._r644()._r554()._load_hs300_returns(loaded["service"])
    rows = [replay(loaded, r, benchmark) for r in sources]
    supported = all(row["deficit_days"] > 0 for row in rows if row["window"] == "train")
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
            "metrics": dict(
                standard_validation=plan["parameters"]["standard_validation"],
                rows=rows,
                supported=supported,
            ),
            "source_result_hashes": [plan["input_hashes"]["R708"]],
            "known_limits": LIMITS,
            "negative_knowledge": ["逐日资源缺口不等于修正撮合后的收益差。"],
        }
    )
    publication = prior.publish_research_artifacts(
        ROOT / "data",
        preregistration_path=PREREG,
        result=result,
        markdown=report(rows, supported),
        operation="r709_opening_capacity_published",
    )
    print(publication.ledger_record_id, publication.result_sha256)


if __name__ == "__main__":
    main()
